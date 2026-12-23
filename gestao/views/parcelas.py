import uuid
from decimal import Decimal, ROUND_HALF_UP

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from gestao.models import Cartao, Transacao
from gestao.services.parcelamentos import (
    competencia_transacao,
    nome_base_parcela,
    obter_data_para_competencia,
    obter_parcelas_relacionadas,
    rotulo_parcela,
)
from gestao.services.parsers import parse_int_seguro, parse_moeda_decimal, sanitizar_texto_csv
from gestao.services.seguranca import security_logger


@login_required(login_url='login')
@require_POST
def excluir_transacao(request, id):
    minha_conta = request.user.username
    transacao = Transacao.objects.filter(id=id, conta__iexact=minha_conta).select_related('cartao', 'dono').first()
    if not transacao:
        security_logger.warning(
            'Tentativa de exclusao de transacao inexistente ou de outra conta (id=%s) por usuario=%s',
            id, minha_conta,
        )
        return render(request, 'gestao/404.html', status=404)

    escopo = (request.POST.get('escopo_exclusao') or 'unica').strip().lower()
    if escopo not in ('unica', 'futuras', 'todas'):
        escopo = 'unica'

    nome_desc = transacao.descricao
    nome_base = nome_base_parcela(nome_desc)

    with transaction.atomic():
        if escopo == 'unica':
            transacao.delete()
            qtd_removida = 1
        else:
            relacionadas = obter_parcelas_relacionadas(transacao, minha_conta)
            if escopo == 'futuras':
                alvos = [p for p in relacionadas if (p.data, p.id) >= (transacao.data, transacao.id)]
            else:
                alvos = relacionadas
            ids_alvo = [p.id for p in alvos] or [transacao.id]
            qtd_removida, _ = Transacao.objects.filter(id__in=ids_alvo, conta__iexact=minha_conta).delete()

    if qtd_removida > 1:
        messages.success(request, f"{qtd_removida} parcelas de '{nome_base}' foram removidas.")
    else:
        messages.success(request, f"Lançamento '{nome_desc}' removido.")

    mes = request.POST.get('mes')
    ano = request.POST.get('ano')
    if mes and ano and str(mes).isdigit() and str(ano).isdigit():
        return redirect(f'/?mes={int(mes)}&ano={int(ano)}')
    return redirect('dashboard')


@login_required(login_url='login')
@require_POST
def antecipar_parcelas(request, id):
    minha_conta = request.user.username
    transacao = (
        Transacao.objects.filter(id=id, conta__iexact=minha_conta, tipo='DESPESA')
        .select_related('cartao', 'dono')
        .first()
    )
    if not transacao:
        security_logger.warning(
            'Tentativa de antecipacao de parcela inexistente ou de outra conta (id=%s) por usuario=%s',
            id, minha_conta,
        )
        return render(request, 'gestao/404.html', status=404)

    hoje = timezone.localdate()
    ano_tx, mes_tx = competencia_transacao(transacao)
    mes_destino = parse_int_seguro(request.POST.get('mes'), padrao=mes_tx, minimo=1, maximo=12)
    ano_destino = parse_int_seguro(request.POST.get('ano'), padrao=ano_tx, minimo=2000, maximo=2100)

    quantidade = parse_int_seguro(request.POST.get('quantidade'), padrao=1, minimo=1, maximo=120)
    ordem = (request.POST.get('ordem') or 'ultimas').strip().lower()
    if ordem not in ('ultimas', 'proximas'):
        ordem = 'ultimas'

    desconto = max(Decimal('0.00'), parse_moeda_decimal(request.POST.get('desconto', '0')))

    relacionadas = obter_parcelas_relacionadas(transacao, minha_conta)
    comp_destino = (ano_destino, mes_destino)
    futuras = [
        p for p in relacionadas
        if p.id != transacao.id and p.tipo == 'DESPESA' and competencia_transacao(p) > comp_destino
    ]
    futuras.sort(key=lambda p: (p.data, p.id))

    if not futuras:
        messages.error(request, 'Não há parcelas futuras disponíveis para antecipar nesta compra.')
        return redirect(f'/?mes={mes_destino}&ano={ano_destino}')

    qtd_real = min(quantidade, len(futuras))
    escolhidas = futuras[-qtd_real:] if ordem == 'ultimas' else futuras[:qtd_real]

    valor_bruto = sum((p.valor for p in escolhidas), Decimal('0.00')).quantize(
        Decimal('0.01'), rounding=ROUND_HALF_UP
    )
    if desconto >= valor_bruto:
        messages.error(
            request,
            'O desconto informado não pode ser maior ou igual ao valor total das parcelas antecipadas.',
        )
        return redirect(f'/?mes={mes_destino}&ano={ano_destino}')

    valor_liquido = (valor_bruto - desconto).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    data_destino = obter_data_para_competencia(mes_destino, ano_destino, transacao.cartao, hoje=hoje)
    nome_base = nome_base_parcela(transacao.descricao)

    rotulo_ini = rotulo_parcela(escolhidas[0].descricao)
    rotulo_fim = rotulo_parcela(escolhidas[-1].descricao)
    if qtd_real == 1:
        desc_antecipacao = (
            f'{nome_base} (Parcela {rotulo_ini} antecipada)'
            if rotulo_ini
            else f'{nome_base} (1 parcela antecipada)'
        )
    elif rotulo_ini and rotulo_fim:
        desc_antecipacao = f'{nome_base} (Antecipação {qtd_real}x: {rotulo_ini} a {rotulo_fim})'
    else:
        desc_antecipacao = f'{nome_base} (Antecipação de {qtd_real} parcelas)'

    if desconto > Decimal('0.00'):
        desc_fmt = f'{float(desconto):.2f}'.replace('.', ',')
        desc_antecipacao = f'{desc_antecipacao} [desc. R$ {desc_fmt}]'

    desc_antecipacao = sanitizar_texto_csv(desc_antecipacao)

    with transaction.atomic():
        grupo_id = transacao.grupo_parcela or uuid.uuid4()
        ids_restantes = [p.id for p in relacionadas if p.id not in {e.id for e in escolhidas}]
        if ids_restantes and transacao.grupo_parcela is None:
            Transacao.objects.filter(id__in=ids_restantes, conta__iexact=minha_conta).update(
                grupo_parcela=grupo_id
            )

        Transacao.objects.filter(
            id__in=[p.id for p in escolhidas],
            conta__iexact=minha_conta,
        ).delete()

        Transacao.objects.create(
            descricao=desc_antecipacao,
            valor=valor_liquido,
            data=data_destino,
            tipo='DESPESA',
            categoria=transacao.categoria,
            dono=transacao.dono,
            cartao=transacao.cartao,
            conta=minha_conta,
            recorrente=False,
            grupo_parcela=grupo_id,
        )

    if desconto > Decimal('0.00'):
        messages.success(
            request,
            f"{qtd_real} parcela(s) de '{nome_base}' antecipada(s) para {mes_destino:02d}/{ano_destino}: "
            f'R$ {float(valor_liquido):.2f} (economia de R$ {float(desconto):.2f}).',
        )
    else:
        messages.success(
            request,
            f"{qtd_real} parcela(s) de '{nome_base}' antecipada(s) para {mes_destino:02d}/{ano_destino} "
            f'(R$ {float(valor_liquido):.2f}).',
        )

    return redirect(f'/?mes={mes_destino}&ano={ano_destino}')


@login_required(login_url='login')
@require_POST
def excluir_cartao(request, id):
    cartao = get_object_or_404(Cartao, id=id, conta__iexact=request.user.username)
    nome = cartao.nome
    cartao.delete()
    messages.success(request, f"Cartão '{nome}' removido.")
    return redirect('dashboard')
