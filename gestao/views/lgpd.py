import csv
import json

from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import redirect
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from gestao.models import Cartao, MetaMensal, Pessoa, Transacao
from gestao.services.financeiro import get_mes_fatura, obter_transacoes_competencia_conta
from gestao.services.parcelamentos import competencia_transacao
from gestao.services.parsers import parse_int_seguro, sanitizar_texto_csv
from gestao.services.seguranca import (
    is_email_confirmado,
    registrar_falha_ip,
    security_logger,
    verificar_bloqueio_ip,
)


@login_required(login_url='login')
@require_POST
def limpar_dados_financeiros(request):
    minha_conta = request.user.username
    escopo = request.POST.get('escopo', 'tudo')
    mes = request.POST.get('mes')
    ano = request.POST.get('ano')

    with transaction.atomic():
        if escopo == 'mes' and mes and ano and str(mes).isdigit() and str(ano).isdigit():
            m_alvo = parse_int_seguro(mes, padrao=timezone.localdate().month, minimo=1, maximo=12)
            a_alvo = parse_int_seguro(ano, padrao=timezone.localdate().year, minimo=2000, maximo=2100)
            ids_para_apagar = []
            for t in Transacao.objects.filter(conta__iexact=minha_conta, recorrente=False).select_related('cartao'):
                if t.cartao:
                    m_fat, a_fat = get_mes_fatura(t.data, t.cartao.dia_fechamento, t.cartao.dia_vencimento)
                    if m_fat == m_alvo and a_fat == a_alvo:
                        ids_para_apagar.append(t.id)
                elif t.data.month == m_alvo and t.data.year == a_alvo:
                    ids_para_apagar.append(t.id)

            apagados, _ = Transacao.objects.filter(id__in=ids_para_apagar, conta__iexact=minha_conta).delete()
            messages.success(request, f'{apagados} lançamentos da competência {m_alvo:02d}/{a_alvo} foram removidos.')
            return redirect(f'/?mes={m_alvo}&ano={a_alvo}')

        apagados, _ = Transacao.objects.filter(conta__iexact=minha_conta).delete()
        if request.POST.get('zerar_cartoes') == '1':
            Cartao.objects.filter(conta__iexact=minha_conta).delete()
            Pessoa.objects.filter(conta__iexact=minha_conta, is_titular=False).delete()
            MetaMensal.objects.filter(conta__iexact=minha_conta).delete()
        messages.success(request, f'Histórico financeiro ({apagados} registros) reiniciado.')
        return redirect('dashboard')


@never_cache
@login_required(login_url='login')
def exportar_relatorio_csv(request):
    minha_conta = request.user.username
    mes = request.GET.get('mes')
    ano = request.GET.get('ano')

    if mes and ano and str(mes).isdigit() and str(ano).isdigit():
        m_alvo = parse_int_seguro(mes, padrao=timezone.localdate().month, minimo=1, maximo=12)
        a_alvo = parse_int_seguro(ano, padrao=timezone.localdate().year, minimo=2000, maximo=2100)
        itens = obter_transacoes_competencia_conta(minha_conta, m_alvo, a_alvo)
        sufixo = f'{m_alvo:02d}_{a_alvo}'
    else:
        itens = list(
            Transacao.objects.filter(conta__iexact=minha_conta)
            .select_related('dono', 'cartao')
            .order_by('-data')
        )
        sufixo = 'completo'

    response = HttpResponse(content_type='text/csv; charset=utf-8-sig')
    response['Content-Disposition'] = f'attachment; filename="finpro_relatorio_{sufixo}.csv"'

    writer = csv.writer(response, delimiter=';')
    writer.writerow([
        'Data', 'Competencia', 'Descricao', 'Categoria', 'Tipo',
        'Valor (R$)', 'Responsavel', 'Cartao/Forma', 'Recorrente',
    ])

    for t in itens:
        dt_ref = getattr(t, 'data_exibicao', t.data)
        a_comp, m_comp = competencia_transacao(t) if not t.recorrente else (dt_ref.year, dt_ref.month)
        writer.writerow([
            dt_ref.strftime('%d/%m/%Y'),
            f'{m_comp:02d}/{a_comp}',
            sanitizar_texto_csv(t.descricao),
            sanitizar_texto_csv(t.categoria or 'Outros'),
            t.tipo,
            f'{float(t.valor):.2f}'.replace('.', ','),
            sanitizar_texto_csv(t.dono.nome if t.dono else ''),
            sanitizar_texto_csv(t.cartao.nome if t.cartao else 'Pix/Dinheiro'),
            'Sim' if t.recorrente else 'Nao',
        ])

    return response


@never_cache
@login_required(login_url='login')
def exportar_dados_lgpd(request):
    minha_conta = request.user.username
    dados = {
        'titular_conta': {
            'username': request.user.username,
            'email': request.user.email,
            'email_confirmado': is_email_confirmado(request.user),
            'data_criacao': request.user.date_joined.isoformat() if request.user.date_joined else None,
            'ultimo_login': request.user.last_login.isoformat() if request.user.last_login else None,
            'exportado_em': timezone.now().isoformat(),
            'base_legal_lgpd': 'Lei 13.709/2018 - Art. 18 (Portabilidade de Dados Pessoais)',
        },
        'meta_mensal': [
            {'valor': float(m.valor)} for m in MetaMensal.objects.filter(conta__iexact=minha_conta)
        ],
        'pessoas_vinculadas': [
            {'nome': p.nome, 'telefone': p.telefone, 'is_titular': p.is_titular}
            for p in Pessoa.objects.filter(conta__iexact=minha_conta)
        ],
        'cartoes': [
            {'nome': c.nome, 'dia_fechamento': c.dia_fechamento, 'dia_vencimento': c.dia_vencimento}
            for c in Cartao.objects.filter(conta__iexact=minha_conta)
        ],
        'transacoes': [
            {
                'data': t.data.isoformat(),
                'descricao': t.descricao,
                'categoria': t.categoria,
                'valor': float(t.valor),
                'tipo': t.tipo,
                'dono': t.dono.nome if t.dono else None,
                'cartao': t.cartao.nome if t.cartao else 'Pix/Dinheiro',
                'recorrente': t.recorrente,
                'grupo_parcela': str(t.grupo_parcela) if t.grupo_parcela else None,
            }
            for t in Transacao.objects.filter(conta__iexact=minha_conta).select_related('dono', 'cartao')
        ],
    }
    response = HttpResponse(
        json.dumps(dados, ensure_ascii=False, indent=2),
        content_type='application/json; charset=utf-8',
    )
    response['Content-Disposition'] = f'attachment; filename="finpro_portabilidade_lgpd_{minha_conta}.json"'
    return response


@login_required(login_url='login')
@require_POST
def excluir_conta_lgpd(request):
    usuario = request.user
    bloqueado, ch_ip, ch_usr, t_bloq = verificar_bloqueio_ip(
        request, escopo='excluir_conta', identificador_extra=usuario.username, max_tentativas=5, tempo_bloqueio=600
    )
    if bloqueado:
        security_logger.warning('Bloqueio de rate limit na exclusao de conta para usuario=%s', usuario.username)
        messages.error(request, 'Muitas tentativas incorretas. Aguarde 10 minutos.')
        return redirect('dashboard')

    senha_confirmacao = request.POST.get('senha_confirmacao', '')
    if not senha_confirmacao or not usuario.check_password(senha_confirmacao):
        registrar_falha_ip(ch_ip, t_bloq, ch_usr)
        security_logger.warning('Tentativa falha de exclusao de conta (senha incorreta) para usuario=%s', usuario.username)
        messages.error(request, 'Senha incorreta. A exclusão da conta foi cancelada por segurança.')
        return redirect('dashboard')

    minha_conta = usuario.username
    with transaction.atomic():
        Transacao.objects.filter(conta__iexact=minha_conta).delete()
        Cartao.objects.filter(conta__iexact=minha_conta).delete()
        Pessoa.objects.filter(conta__iexact=minha_conta).delete()
        MetaMensal.objects.filter(conta__iexact=minha_conta).delete()
        logout(request)
        usuario.delete()

    return redirect('login')
