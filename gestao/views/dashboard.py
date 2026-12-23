import calendar
import csv
import io
import itertools
import os
import re
import urllib.parse
import uuid
from collections import defaultdict
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache

from gestao.models import Cartao, MetaMensal, Pessoa, Transacao
from gestao.services.cobranca import construir_mensagem_cobranca_whatsapp
from gestao.services.financeiro import (
    analisar_inteligencia_cartoes,
    calcular_datas_ciclo_cartao,
    calcular_indicadores_contabeis,
    determinar_competencia_inicial,
    garantir_titular_conta,
    get_mes_fatura,
    pagamento_corresponde_despesa,
)
from gestao.services.parcelamentos import (
    competencia_transacao,
    extrair_info_parcela_descricao,
    filtrar_serie_legada,
    nome_base_parcela,
    rotulo_parcela,
)
from gestao.services.parsers import (
    dividir_em_parcelas_exatas,
    fallback_rules,
    interpretar_comando_inteligente,
    normalizar_chave_coluna,
    parse_data_flexivel,
    parse_int_seguro,
    parse_moeda,
    parse_moeda_decimal,
    prever_categoria,
    sanitizar_texto_csv,
    validar_categoria,
    validar_tipo_transacao,
)
from gestao.services.seguranca import (
    is_email_confirmado,
    registrar_falha_ip,
    security_logger,
    verificar_bloqueio_ip,
)
from gestao.tutorial_data import FINPRO_APP_VERSION, obter_payload_tutorial


def _processar_lancamento_rapido(request, minha_conta, eu, todos_cartoes, hoje, mes_sel, ano_sel):
    comando = (request.POST.get('texto_rapido') or request.POST.get('comando_ia') or '').strip()
    if not comando:
        return redirect(f'/?mes={mes_sel}&ano={ano_sel}')

    dados_cmd = interpretar_comando_inteligente(comando, todos_cartoes)
    if dados_cmd['valor'] <= 0:
        messages.error(request, 'Informe a descrição e um valor maior que zero. Exemplo: Uber 24,90')
        return redirect(f'/?mes={mes_sel}&ano={ano_sel}')

    historico = list(Transacao.objects.filter(conta__iexact=minha_conta).exclude(categoria='Outros'))
    cat_prevista = prever_categoria(dados_cmd['descricao'], historico)
    parcelas = dados_cmd['parcelas']
    lista_parcelas_dec = dividir_em_parcelas_exatas(dados_cmd['valor'], parcelas)
    grupo_parcela_id = uuid.uuid4() if (parcelas > 1 and not dados_cmd['recorrente']) else None

    with transaction.atomic():
        for i, val_parc in enumerate(lista_parcelas_dec):
            mes_loop = hoje.month + i
            ano_loop = hoje.year + ((mes_loop - 1) // 12)
            mes_calc = ((mes_loop - 1) % 12) + 1
            ult_dia = calendar.monthrange(ano_loop, mes_calc)[1]
            nova_dt = date(ano_loop, mes_calc, min(hoje.day, ult_dia))
            desc_final = f"{dados_cmd['descricao']} ({i + 1}/{parcelas})" if parcelas > 1 else dados_cmd['descricao']

            Transacao.objects.create(
                descricao=desc_final,
                valor=val_parc,
                data=nova_dt,
                tipo='DESPESA',
                categoria=cat_prevista,
                dono=eu,
                cartao=dados_cmd['cartao'],
                conta=minha_conta,
                recorrente=dados_cmd['recorrente'],
                grupo_parcela=grupo_parcela_id,
            )

    if dados_cmd['cartao']:
        m_dest, a_dest = get_mes_fatura(hoje, dados_cmd['cartao'].dia_fechamento, dados_cmd['cartao'].dia_vencimento)
    else:
        m_dest, a_dest = hoje.month, hoje.year

    messages.success(
        request,
        f"Lançamento registrado: {dados_cmd['descricao']} (R$ {dados_cmd['valor']:.2f}) em {cat_prevista}.",
    )
    return redirect(f'/?mes={m_dest}&ano={a_dest}')


def _processar_upload_fatura(request, minha_conta, mes_sel, ano_sel):
    bloqueado_csv, ch_csv_ip, ch_csv_usr, t_bloq_csv = verificar_bloqueio_ip(
        request, escopo='upload_csv', identificador_extra=minha_conta, max_tentativas=15, tempo_bloqueio=300
    )
    if bloqueado_csv:
        security_logger.warning('Rate limit de upload CSV atingido para usuario=%s', minha_conta)
        messages.error(request, 'Muitos envios de arquivo em sequência. Aguarde alguns minutos.')
        return redirect(f'/?mes={mes_sel}&ano={ano_sel}')
    registrar_falha_ip(ch_csv_ip, t_bloq_csv, ch_csv_usr)

    arquivo_csv = request.FILES.get('arquivo_csv')
    if not arquivo_csv:
        messages.error(request, 'Selecione um arquivo CSV válido.')
        return redirect(f'/?mes={mes_sel}&ano={ano_sel}')

    if arquivo_csv.size > 5 * 1024 * 1024:
        messages.error(request, 'Arquivo excede o limite máximo de 5MB.')
        return redirect(f'/?mes={mes_sel}&ano={ano_sel}')

    raw_bytes = arquivo_csv.read()
    decoded_file = None
    for encoding in ('utf-8-sig', 'utf-8', 'cp1252', 'latin-1'):
        try:
            decoded_file = raw_bytes.decode(encoding)
            break
        except UnicodeDecodeError:
            continue

    if not decoded_file:
        messages.error(request, 'Formato de arquivo incompatível.')
        return redirect(f'/?mes={mes_sel}&ano={ano_sel}')

    linhas_nao_vazias = [ln for ln in decoded_file.splitlines() if ln.strip()]
    if not linhas_nao_vazias:
        messages.error(request, 'O arquivo CSV está vazio.')
        return redirect(f'/?mes={mes_sel}&ano={ano_sel}')

    primeira_linha = linhas_nao_vazias[0]
    if ';' in primeira_linha and primeira_linha.count(';') >= primeira_linha.count(','):
        delimitador = ';'
    elif '\t' in primeira_linha:
        delimitador = '\t'
    else:
        delimitador = ','

    reader = csv.DictReader(io.StringIO('\n'.join(linhas_nao_vazias)), delimiter=delimitador)
    historico = list(Transacao.objects.filter(conta__iexact=minha_conta).exclude(categoria='Outros'))
    existentes_set = {
        (t.data.strftime('%Y-%m-%d'), round(float(t.valor), 2), t.descricao.lower().strip())
        for t in Transacao.objects.filter(conta__iexact=minha_conta)
    }

    transacoes_fatura = []
    possiveis_datas = ('date', 'data', 'data da compra', 'dt', 'dia', 'lancamento data')
    possiveis_titulos = ('title', 'titulo', 'descricao', 'estabelecimento', 'historico', 'lancamento', 'nome', 'memo', 'detalhe')
    possiveis_valores = ('amount', 'valor', 'valor (r$)', 'valor r$', 'total', 'preco', 'debito')
    possiveis_categorias = ('category', 'categoria', 'tipo')

    for index, row in enumerate(itertools.islice(reader, 1000)):
        row_norm = {
            normalizar_chave_coluna(k): str(v).strip()
            for k, v in row.items()
            if k is not None and v is not None
        }
        if not row_norm:
            continue

        data_str = next((row_norm[k] for k in possiveis_datas if k in row_norm and row_norm[k]), '')
        titulo = next((row_norm[k] for k in possiveis_titulos if k in row_norm and row_norm[k]), '')
        valor_str = next((row_norm[k] for k in possiveis_valores if k in row_norm and row_norm[k]), '')
        cat_csv = next((row_norm[k] for k in possiveis_categorias if k in row_norm and row_norm[k]), '')

        valores_lista = list(row_norm.values())
        if not data_str and len(valores_lista) >= 3:
            data_str = valores_lista[0]
        if not titulo and len(valores_lista) >= 3:
            titulo = valores_lista[-2]
        if not valor_str and len(valores_lista) >= 3:
            valor_str = valores_lista[-1]

        data_parsed = parse_data_flexivel(data_str)
        if not data_parsed or not titulo:
            continue

        titulo_lower = titulo.lower()
        if any(ign in titulo_lower for ign in ('pagamento recebido', 'pagamento de fatura', 'pagamento da fatura', 'inclusao de pagamento')):
            continue

        valor = abs(parse_moeda(valor_str))
        if valor <= 0:
            continue

        titulo_seguro = sanitizar_texto_csv(titulo)
        categoria_prevista = prever_categoria(titulo_seguro, historico)
        if categoria_prevista == 'Outros' and cat_csv:
            categoria_prevista = fallback_rules(cat_csv)

        data_iso = data_parsed.strftime('%Y-%m-%d')
        transacoes_fatura.append({
            'id_temp': index,
            'data': data_iso,
            'descricao': titulo_seguro,
            'valor': round(valor, 2),
            'categoria': categoria_prevista,
            'duplicada': (data_iso, round(valor, 2), titulo_seguro.lower()) in existentes_set,
        })

    if not transacoes_fatura:
        messages.error(
            request,
            'Nenhum lançamento válido identificado no CSV. Verifique as colunas Data, Descrição e Valor.',
        )
        return redirect(f'/?mes={mes_sel}&ano={ano_sel}')

    return render(request, 'gestao/revisao_fatura.html', {
        'transacoes_fatura': transacoes_fatura,
        'total_fatura_importada': sum(t['valor'] for t in transacoes_fatura if not t['duplicada']),
        'pessoas': Pessoa.objects.filter(conta__iexact=minha_conta),
        'cartoes': Cartao.objects.filter(conta__iexact=minha_conta),
    })


def _processar_salvar_fatura_lote(request, minha_conta, eu, hoje, mes_sel, ano_sel):
    ids_marcados = request.POST.getlist('importar_chk')[:1000]
    cartao_id = request.POST.get('cartao_lote')
    novo_cartao_nome = request.POST.get('novo_cartao_lote_nome', '').strip()

    cartao_obj = None
    if cartao_id == 'NOVO_CARTAO' and novo_cartao_nome:
        cartao_obj = Cartao.objects.create(
            nome=sanitizar_texto_csv(novo_cartao_nome),
            dia_fechamento=parse_int_seguro(request.POST.get('novo_cartao_fechamento'), padrao=25, minimo=1, maximo=31),
            dia_vencimento=parse_int_seguro(request.POST.get('novo_cartao_vencimento'), padrao=5, minimo=1, maximo=31),
            conta=minha_conta,
        )
    elif cartao_id and cartao_id not in ('', 'SEM_CARTAO', 'NOVO_CARTAO') and str(cartao_id).isdigit():
        cartao_obj = Cartao.objects.filter(id=cartao_id, conta__iexact=minha_conta).first()

    novas_transacoes = []
    ultimo_mes, ultimo_ano = mes_sel, ano_sel

    with transaction.atomic():
        for t_id in ids_marcados:
            desc = sanitizar_texto_csv(request.POST.get(f'desc_{t_id}', 'Despesa importada'))
            valor_dec = parse_moeda_decimal(request.POST.get(f'valor_{t_id}', '0'))
            if valor_dec <= Decimal('0.00'):
                continue

            data_val = request.POST.get(f'data_{t_id}')
            dono_id = request.POST.get(f'dono_{t_id}')
            categoria = validar_categoria(request.POST.get(f'cat_{t_id}', 'Outros'))

            dono_obj = (
                Pessoa.objects.filter(id=dono_id, conta__iexact=minha_conta).first()
                if (dono_id and str(dono_id).isdigit())
                else None
            ) or eu

            data_parsed = parse_data_flexivel(data_val) or hoje
            novas_transacoes.append(Transacao(
                descricao=desc,
                valor=valor_dec,
                data=data_parsed,
                tipo='DESPESA',
                categoria=categoria,
                dono=dono_obj,
                cartao=cartao_obj,
                conta=minha_conta,
                recorrente=False,
            ))

            if cartao_obj:
                ultimo_mes, ultimo_ano = get_mes_fatura(data_parsed, cartao_obj.dia_fechamento, cartao_obj.dia_vencimento)
            else:
                ultimo_mes, ultimo_ano = data_parsed.month, data_parsed.year

        if novas_transacoes:
            Transacao.objects.bulk_create(novas_transacoes)

    messages.success(request, f'{len(novas_transacoes)} lançamentos importados para {ultimo_mes:02d}/{ultimo_ano}.')
    return redirect(f'/?mes={ultimo_mes}&ano={ultimo_ano}')


def _processar_nova_transacao(request, minha_conta, eu, hoje, mes_sel, ano_sel):
    descricao_digitada = sanitizar_texto_csv(request.POST.get('descricao', ''))
    valor_dec = parse_moeda_decimal(request.POST.get('valor', '0'))
    tipo_escolhido = validar_tipo_transacao(request.POST.get('tipo', 'DESPESA'))
    divida_vinc_id = request.POST.get('divida_vinculada_id', '').strip()

    if valor_dec <= Decimal('0.00'):
        messages.error(request, 'Informe um valor maior que zero.')
        return redirect(f'/?mes={mes_sel}&ano={ano_sel}')

    dono_id_escolhido = request.POST.get('dono_id')
    categoria_escolhida = validar_categoria(request.POST.get('categoria', 'Outros'))
    data_digitada = request.POST.get('data')
    cartao_id_escolhido = request.POST.get('cartao_id')

    dono_obj = (
        get_object_or_404(Pessoa, id=dono_id_escolhido, conta__iexact=minha_conta)
        if (dono_id_escolhido and str(dono_id_escolhido).isdigit())
        else eu
    )
    cartao_obj = (
        get_object_or_404(Cartao, id=cartao_id_escolhido, conta__iexact=minha_conta)
        if (cartao_id_escolhido and str(cartao_id_escolhido).isdigit())
        else None
    )
    data_base = parse_data_flexivel(data_digitada) or hoje

    if tipo_escolhido == 'PAGAMENTO':
        divida_alvo = None
        if divida_vinc_id and divida_vinc_id.isdigit():
            divida_alvo = Transacao.objects.filter(
                id=int(divida_vinc_id), conta__iexact=minha_conta, tipo='DESPESA'
            ).select_related('cartao', 'dono').first()

        if divida_alvo:
            dono_obj = divida_alvo.dono
            cartao_obj = cartao_obj or divida_alvo.cartao
            data_salvar = divida_alvo.data
            base_desc = descricao_digitada or f'Pagamento de {divida_alvo.descricao}'
            desc_final = sanitizar_texto_csv(f'{base_desc} (Ref: {divida_alvo.descricao}) [REF:{divida_alvo.id}]')
        else:
            data_salvar = data_base
            desc_final = sanitizar_texto_csv(descricao_digitada or f'Pagamento ({dono_obj.nome})')

        Transacao.objects.create(
            descricao=desc_final,
            valor=valor_dec,
            dono=dono_obj,
            tipo='PAGAMENTO',
            categoria=categoria_escolhida,
            data=data_salvar,
            cartao=cartao_obj,
            conta=minha_conta,
            recorrente=False,
        )
        if cartao_obj:
            mes_red, ano_red = get_mes_fatura(data_salvar, cartao_obj.dia_fechamento, cartao_obj.dia_vencimento)
        else:
            mes_red, ano_red = data_salvar.month, data_salvar.year
        messages.success(request, f'Pagamento de R$ {float(valor_dec):.2f} registrado e abatido com sucesso.')
        return redirect(f'/?mes={mes_red}&ano={ano_red}')

    if not descricao_digitada:
        messages.error(request, 'Informe uma descrição válida para o lançamento.')
        return redirect(f'/?mes={mes_sel}&ano={ano_sel}')

    recorrente = request.POST.get('recorrente') == '1'
    parcelas = 1 if recorrente else parse_int_seguro(request.POST.get('parcelas', 1), padrao=1, minimo=1, maximo=120)

    donos_extras = request.POST.getlist('dono_id_extra')
    valores_extras_str = request.POST.getlist('valor_extra')

    parcelas_totais_dec = dividir_em_parcelas_exatas(float(valor_dec), parcelas)
    matriz_extras_dec = [dividir_em_parcelas_exatas(max(0.0, parse_moeda(v)), parcelas) for v in valores_extras_str]
    grupo_dono_1 = uuid.uuid4() if (parcelas > 1 and not recorrente) else None
    grupos_extras = [uuid.uuid4() if (parcelas > 1 and not recorrente) else None for _ in donos_extras]

    with transaction.atomic():
        for i in range(parcelas):
            mes_atual = data_base.month + i
            ano_atual_loop = data_base.year + ((mes_atual - 1) // 12)
            mes_calculado = ((mes_atual - 1) % 12) + 1
            ultimo_dia_mes = calendar.monthrange(ano_atual_loop, mes_calculado)[1]
            nova_data = date(ano_atual_loop, mes_calculado, min(data_base.day, ultimo_dia_mes))

            desc_salvar = f'{descricao_digitada} ({i + 1}/{parcelas})' if parcelas > 1 else descricao_digitada
            soma_extras_i = sum((col[i] for col in matriz_extras_dec), Decimal('0.00'))
            valor_dono_1 = max(Decimal('0.00'), parcelas_totais_dec[i] - soma_extras_i)

            Transacao.objects.create(
                descricao=desc_salvar,
                valor=valor_dono_1,
                dono=dono_obj,
                tipo=tipo_escolhido,
                categoria=categoria_escolhida,
                data=nova_data,
                cartao=cartao_obj,
                conta=minha_conta,
                recorrente=recorrente,
                grupo_parcela=grupo_dono_1,
            )

            for idx, dono_extra_id in enumerate(donos_extras):
                valor_deste_amigo = matriz_extras_dec[idx][i] if idx < len(matriz_extras_dec) else Decimal('0.00')
                if dono_extra_id and str(dono_extra_id).isdigit() and valor_deste_amigo > Decimal('0.00'):
                    d_obj = get_object_or_404(Pessoa, id=dono_extra_id, conta__iexact=minha_conta)
                    Transacao.objects.create(
                        descricao=f'{desc_salvar} (Parte de {d_obj.nome})',
                        valor=valor_deste_amigo,
                        dono=d_obj,
                        tipo=tipo_escolhido,
                        categoria=categoria_escolhida,
                        data=nova_data,
                        cartao=cartao_obj,
                        conta=minha_conta,
                        recorrente=recorrente,
                        grupo_parcela=grupos_extras[idx],
                    )

    if cartao_obj:
        mes_red, ano_red = get_mes_fatura(data_base, cartao_obj.dia_fechamento, cartao_obj.dia_vencimento)
    else:
        mes_red, ano_red = data_base.month, data_base.year
    messages.success(request, 'Lançamento salvo com sucesso.')
    return redirect(f'/?mes={mes_red}&ano={ano_red}')


def _processar_editar_transacao(request, minha_conta, mes_sel, ano_sel):
    t_id = request.POST.get('transacao_id')
    transacao = get_object_or_404(Transacao, id=t_id, conta__iexact=minha_conta)

    descricao = sanitizar_texto_csv(request.POST.get('descricao', ''))
    valor_dec = parse_moeda_decimal(request.POST.get('valor', '0'))
    if not descricao or valor_dec <= Decimal('0.00'):
        messages.error(request, 'Informe uma descrição válida e um valor maior que zero.')
        return redirect(f'/?mes={mes_sel}&ano={ano_sel}')

    data_val = request.POST.get('data')
    tipo = validar_tipo_transacao(request.POST.get('tipo', 'DESPESA'))
    categoria = validar_categoria(request.POST.get('categoria', 'Outros'))
    recorrente = request.POST.get('recorrente') == '1'
    parcelas = 1 if recorrente else parse_int_seguro(request.POST.get('parcelas', 1), padrao=1, minimo=1, maximo=120)
    dono_id = request.POST.get('dono_id')
    cartao_id = request.POST.get('cartao_id')

    donos_extras = request.POST.getlist('dono_id_extra')
    valores_extras_str = request.POST.getlist('valor_extra')

    parcelas_totais_dec = dividir_em_parcelas_exatas(float(valor_dec), parcelas)
    valores_extras_dec = [
        (max(Decimal('0.00'), parse_moeda_decimal(v)) / Decimal(parcelas)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        for v in valores_extras_str
    ]
    soma_extras = sum(valores_extras_dec, Decimal('0.00'))
    valor_principal_1 = (
        parcelas_totais_dec[0] - soma_extras
        if (Decimal('0.00') < soma_extras < parcelas_totais_dec[0])
        else parcelas_totais_dec[0]
    )

    data_base = parse_data_flexivel(data_val) or transacao.data
    grupo_edit_id = (transacao.grupo_parcela or uuid.uuid4()) if (parcelas > 1 and not recorrente) else transacao.grupo_parcela

    with transaction.atomic():
        transacao.descricao = f'{descricao} (1/{parcelas})' if parcelas > 1 else descricao
        transacao.valor = valor_principal_1
        transacao.data = data_base
        transacao.tipo = tipo
        transacao.categoria = categoria
        transacao.recorrente = recorrente
        transacao.grupo_parcela = grupo_edit_id
        transacao.dono = get_object_or_404(Pessoa, id=dono_id, conta__iexact=minha_conta)
        transacao.cartao = (
            get_object_or_404(Cartao, id=cartao_id, conta__iexact=minha_conta)
            if (cartao_id and str(cartao_id).isdigit())
            else None
        )
        transacao.save()

        for i in range(1, parcelas):
            mes_atual = data_base.month + i
            ano_atual_loop = data_base.year + ((mes_atual - 1) // 12)
            mes_calculado = ((mes_atual - 1) % 12) + 1
            ultimo_dia_mes = calendar.monthrange(ano_atual_loop, mes_calculado)[1]
            nova_data = date(ano_atual_loop, mes_calculado, min(data_base.day, ultimo_dia_mes))
            val_parc_i = (
                parcelas_totais_dec[i] - soma_extras
                if (Decimal('0.00') < soma_extras < parcelas_totais_dec[i])
                else parcelas_totais_dec[i]
            )
            Transacao.objects.create(
                descricao=f'{descricao} ({i + 1}/{parcelas})',
                valor=val_parc_i,
                data=nova_data,
                tipo=tipo,
                categoria=categoria,
                dono=transacao.dono,
                cartao=transacao.cartao,
                conta=minha_conta,
                recorrente=False,
                grupo_parcela=grupo_edit_id,
            )

        if donos_extras and any(v > Decimal('0.00') for v in valores_extras_dec):
            for extra_id, extra_val in zip(donos_extras, valores_extras_dec):
                if extra_id and str(extra_id).isdigit() and extra_val > Decimal('0.00'):
                    amigo_obj = get_object_or_404(Pessoa, id=extra_id, conta__iexact=minha_conta)
                    Transacao.objects.create(
                        descricao=f'{descricao} (Parte de {amigo_obj.nome})',
                        valor=extra_val,
                        data=transacao.data,
                        tipo=tipo,
                        categoria=categoria,
                        dono=amigo_obj,
                        cartao=transacao.cartao,
                        conta=minha_conta,
                        recorrente=recorrente,
                    )

    messages.success(request, 'Lançamento atualizado.')
    return redirect(f'/?mes={mes_sel}&ano={ano_sel}')


def _processar_registrar_pagamento(request, minha_conta, eu, hoje, mes_sel, ano_sel):
    dono_id_pag = request.POST.get('dono_id')
    dono_obj = (
        get_object_or_404(Pessoa, id=dono_id_pag, conta__iexact=minha_conta)
        if (dono_id_pag and str(dono_id_pag).isdigit())
        else eu
    )
    valor_pag = parse_moeda_decimal(request.POST.get('valor'))

    if valor_pag <= Decimal('0.00'):
        messages.error(request, 'Informe um valor de pagamento maior que zero.')
        return redirect(f'/?mes={mes_sel}&ano={ano_sel}')

    divida_id = (request.POST.get('divida_id') or '').strip()
    referencia = sanitizar_texto_csv(request.POST.get('referencia_gasto', ''))
    descricao_custom = sanitizar_texto_csv(request.POST.get('descricao_pagamento', ''))
    cartao_id_pag = request.POST.get('cartao_id')
    cartao_pag_obj = (
        Cartao.objects.filter(id=cartao_id_pag, conta__iexact=minha_conta).first()
        if (cartao_id_pag and str(cartao_id_pag).isdigit())
        else None
    )

    divida_obj = None
    if divida_id and divida_id.isdigit():
        divida_obj = Transacao.objects.filter(
            id=int(divida_id), conta__iexact=minha_conta, tipo='DESPESA'
        ).select_related('cartao', 'dono').first()

    if divida_obj:
        dono_obj = divida_obj.dono
        cartao_pag_obj = cartao_pag_obj or divida_obj.cartao
        data_pag = divida_obj.data
        titulo_base = descricao_custom or f'Pagamento: {divida_obj.descricao}'
        descricao_pagamento = sanitizar_texto_csv(
            f'{titulo_base} (Ref: {divida_obj.descricao}) [REF:{divida_obj.id}]'
        )
    else:
        data_pag = parse_data_flexivel(request.POST.get('data')) or date(
            ano_sel, mes_sel, min(hoje.day, calendar.monthrange(ano_sel, mes_sel)[1])
        )
        if referencia:
            descricao_pagamento = sanitizar_texto_csv(f'Pagamento de {dono_obj.nome} (Ref: {referencia})')
        elif descricao_custom:
            descricao_pagamento = descricao_custom
        elif dono_obj.is_titular:
            descricao_pagamento = 'Pagamento / Abatimento avulso'
        else:
            descricao_pagamento = f'Pagamento de {dono_obj.nome}'

    Transacao.objects.create(
        descricao=descricao_pagamento,
        valor=valor_pag,
        dono=dono_obj,
        tipo='PAGAMENTO',
        categoria='Outros',
        data=data_pag,
        cartao=cartao_pag_obj,
        conta=minha_conta,
        recorrente=False,
    )
    messages.success(request, f'Pagamento de R$ {float(valor_pag):.2f} registrado e subtraído do saldo devedor.')
    return redirect(f'/?mes={mes_sel}&ano={ano_sel}')


def _processar_post_dashboard(request, minha_conta, eu, todos_cartoes, hoje, mes_sel, ano_sel):
    tipo_formulario = request.POST.get('form_type')

    if tipo_formulario in ('lancamento_inteligente', 'lancamento_rapido'):
        return _processar_lancamento_rapido(request, minha_conta, eu, todos_cartoes, hoje, mes_sel, ano_sel)
    if tipo_formulario == 'upload_fatura':
        return _processar_upload_fatura(request, minha_conta, mes_sel, ano_sel)
    if tipo_formulario == 'salvar_fatura_lote':
        return _processar_salvar_fatura_lote(request, minha_conta, eu, hoje, mes_sel, ano_sel)
    if tipo_formulario == 'nova_transacao':
        return _processar_nova_transacao(request, minha_conta, eu, hoje, mes_sel, ano_sel)
    if tipo_formulario == 'editar_transacao':
        return _processar_editar_transacao(request, minha_conta, mes_sel, ano_sel)
    if tipo_formulario == 'registrar_pagamento':
        return _processar_registrar_pagamento(request, minha_conta, eu, hoje, mes_sel, ano_sel)

    if tipo_formulario == 'atualizar_meta':
        novo_valor = max(Decimal('0.00'), parse_moeda_decimal(request.POST.get('valor_meta')))
        meta = MetaMensal.objects.filter(conta__iexact=minha_conta).first()
        if meta:
            meta.valor = novo_valor
            meta.save()
        else:
            MetaMensal.objects.create(valor=novo_valor, conta=minha_conta)
        messages.success(request, 'Meta mensal atualizada.')

    elif tipo_formulario == 'nova_pessoa':
        nome_p = sanitizar_texto_csv(request.POST.get('nome', ''))
        if nome_p:
            Pessoa.objects.create(
                nome=nome_p,
                telefone=re.sub(r'[^\d+]', '', request.POST.get('telefone', ''))[:20],
                is_titular=not Pessoa.objects.filter(conta__iexact=minha_conta, is_titular=True).exists(),
                conta=minha_conta,
            )
            messages.success(request, 'Pessoa cadastrada.')

    elif tipo_formulario == 'editar_pessoa':
        p = get_object_or_404(Pessoa, id=request.POST.get('pessoa_id'), conta__iexact=minha_conta)
        nome_p = sanitizar_texto_csv(request.POST.get('nome', ''))
        if nome_p:
            p.nome = nome_p
            p.telefone = re.sub(r'[^\d+]', '', request.POST.get('telefone', ''))[:20]
            p.save()
            messages.success(request, f'Cadastro de {p.nome} atualizado.')

    elif tipo_formulario == 'excluir_pessoa':
        p = get_object_or_404(Pessoa, id=request.POST.get('pessoa_id'), conta__iexact=minha_conta)
        if p.is_titular:
            messages.error(request, 'O titular da conta não pode ser removido.')
        else:
            p.delete()
            messages.success(request, 'Pessoa removida.')

    elif tipo_formulario == 'novo_cartao':
        nome_c = sanitizar_texto_csv(request.POST.get('nome', ''))
        if nome_c:
            Cartao.objects.create(
                nome=nome_c,
                dia_fechamento=parse_int_seguro(request.POST.get('dia_fechamento'), padrao=25, minimo=1, maximo=31),
                dia_vencimento=parse_int_seguro(request.POST.get('dia_vencimento'), padrao=5, minimo=1, maximo=31),
                conta=minha_conta,
            )
            messages.success(request, 'Cartão adicionado.')

    elif tipo_formulario == 'editar_cartao':
        cartao_edit = get_object_or_404(Cartao, id=request.POST.get('cartao_id'), conta__iexact=minha_conta)
        nome_c = sanitizar_texto_csv(request.POST.get('nome', ''))
        if nome_c:
            cartao_edit.nome = nome_c
            cartao_edit.dia_fechamento = parse_int_seguro(
                request.POST.get('dia_fechamento'), padrao=cartao_edit.dia_fechamento, minimo=1, maximo=31
            )
            cartao_edit.dia_vencimento = parse_int_seguro(
                request.POST.get('dia_vencimento'), padrao=cartao_edit.dia_vencimento, minimo=1, maximo=31
            )
            cartao_edit.save()
            messages.success(request, f"Cartão '{cartao_edit.nome}' atualizado.")

    return redirect(f'/?mes={mes_sel}&ano={ano_sel}')


def _anotar_parcelas_e_saldos(lista_transacoes_mes, minha_conta, eu, mes_sel, ano_sel):
    pagamentos_do_mes = [t for t in lista_transacoes_mes if t.tipo == 'PAGAMENTO']
    minhas_dividas_abertas = []

    grupos_presentes = {t.grupo_parcela for t in lista_transacoes_mes if t.grupo_parcela and not t.recorrente}
    series_por_grupo = defaultdict(list)
    if grupos_presentes:
        for p_item in (
            Transacao.objects.filter(conta__iexact=minha_conta, grupo_parcela__in=grupos_presentes)
            .select_related('cartao', 'dono')
            .order_by('data', 'id')
        ):
            series_por_grupo[(p_item.grupo_parcela, p_item.dono_id, p_item.tipo)].append(p_item)

    tem_parcelada_legada = any(
        not t.recorrente and t.grupo_parcela is None and extrair_info_parcela_descricao(t.descricao)
        for t in lista_transacoes_mes
    )
    candidatas_legadas = (
        list(
            Transacao.objects.filter(conta__iexact=minha_conta, recorrente=False, grupo_parcela__isnull=True)
            .select_related('cartao', 'dono')
            .order_by('data', 'id')
        )
        if tem_parcelada_legada
        else []
    )

    parcelamentos_js_meta = {}
    comp_atual_tupla = (ano_sel, mes_sel)

    for t in lista_transacoes_mes:
        t.eh_parcelada = False
        t.total_parcelas_serie = 1
        t.parcelas_restantes_incluindo_atual = 1
        t.parcelas_futuras_qtd = 0
        t.parcelas_futuras_total = 0.0

        if not t.recorrente:
            if t.grupo_parcela:
                serie_t = series_por_grupo.get((t.grupo_parcela, t.dono_id, t.tipo), [t])
            elif extrair_info_parcela_descricao(t.descricao):
                serie_t = filtrar_serie_legada(t, candidatas_legadas)
            else:
                serie_t = [t]

            if len(serie_t) > 1:
                t.eh_parcelada = True
                t.total_parcelas_serie = len(serie_t)
                t.parcelas_restantes_incluindo_atual = sum(
                    1 for p_s in serie_t if (p_s.data, p_s.id) >= (t.data, t.id)
                )

                if t.tipo == 'DESPESA':
                    futuras_lista = []
                    for p_s in serie_t:
                        if p_s.id == t.id or p_s.tipo != 'DESPESA':
                            continue
                        a_p, m_p = competencia_transacao(p_s)
                        if (a_p, m_p) > comp_atual_tupla:
                            futuras_lista.append({
                                'id': p_s.id,
                                'descricao': p_s.descricao,
                                'rotulo': rotulo_parcela(p_s.descricao) or f'{m_p:02d}/{a_p}',
                                'valor': round(float(p_s.valor), 2),
                                'competencia': f'{m_p:02d}/{a_p}',
                            })

                    if futuras_lista:
                        t.parcelas_futuras_qtd = len(futuras_lista)
                        t.parcelas_futuras_total = round(sum(item['valor'] for item in futuras_lista), 2)
                        parcelamentos_js_meta[str(t.id)] = {
                            'id': t.id,
                            'url': reverse('antecipar_parcelas', args=[t.id]),
                            'descricao': t.descricao,
                            'nome_base': nome_base_parcela(t.descricao),
                            'cartao': t.cartao.nome if t.cartao else 'Pix/Conta',
                            'competencia_destino': f'{mes_sel:02d}/{ano_sel}',
                            'futuras': futuras_lista,
                        }

        if t.tipo == 'DESPESA':
            pago_vinculado = sum(
                float(p.valor) for p in pagamentos_do_mes
                if p.dono_id == t.dono_id and pagamento_corresponde_despesa(p.descricao, t)
            )
            t.valor_pago = round(min(float(t.valor), pago_vinculado), 2)
            t.saldo_pendente = round(max(0.0, float(t.valor) - pago_vinculado), 2)
            t.quitado = t.saldo_pendente <= 0.01

            if t.cartao:
                _, dt_venc_item = calcular_datas_ciclo_cartao(
                    mes_sel, ano_sel, t.cartao.dia_fechamento, t.cartao.dia_vencimento
                )
                t.vencimento_fatura_str = dt_venc_item.strftime('%d/%m')
            else:
                t.vencimento_fatura_str = ''

            if eu and t.dono_id == eu.id and not t.quitado:
                minhas_dividas_abertas.append({
                    'id': t.id,
                    'descricao': t.descricao,
                    'valor_original': float(t.valor),
                    'valor_pago': t.valor_pago,
                    'saldo_pendente': t.saldo_pendente,
                    'cartao_id': t.cartao_id or '',
                    'cartao_nome': t.cartao.nome if t.cartao else 'Pix/Conta',
                })

    return minhas_dividas_abertas, parcelamentos_js_meta


def _montar_dividas_terceiros(minha_conta, lista_transacoes_mes, mes_sel, ano_sel):
    familiares = Pessoa.objects.filter(is_titular=False, conta__iexact=minha_conta)
    dividas_detalhadas = []

    for familiar in familiares:
        despesas_fam = [t for t in lista_transacoes_mes if t.dono_id == familiar.id and t.tipo == 'DESPESA']
        pagamentos_fam = [t for t in lista_transacoes_mes if t.dono_id == familiar.id and t.tipo == 'PAGAMENTO']
        saldo_pessoa = sum(float(t.valor) for t in despesas_fam) - sum(float(t.valor) for t in pagamentos_fam)

        if abs(saldo_pessoa) <= 0.01:
            continue

        despesas_pendentes = []
        for desp in despesas_fam:
            pago_nesta_despesa = sum(
                float(p.valor) for p in pagamentos_fam if pagamento_corresponde_despesa(p.descricao, desp)
            )
            if float(desp.valor) - pago_nesta_despesa > 0.01:
                despesas_pendentes.append({
                    'id': desp.id,
                    'descricao': desp.descricao,
                    'valor_original': float(desp.valor),
                    'saldo': float(desp.valor) - pago_nesta_despesa,
                })

        texto_zap = construir_mensagem_cobranca_whatsapp(
            nome_pessoa=familiar.nome,
            mes_sel=mes_sel,
            ano_sel=ano_sel,
            despesas_fam=despesas_fam,
            pagamentos_fam=pagamentos_fam,
        )

        digitos_tel = ''.join(filter(str.isdigit, familiar.telefone or ''))
        if digitos_tel and not digitos_tel.startswith('55'):
            digitos_tel = f'55{digitos_tel}'
        url_base = f'https://wa.me/{digitos_tel}' if digitos_tel else 'https://wa.me/'

        dividas_detalhadas.append({
            'id': familiar.id,
            'nome': familiar.nome,
            'saldo': saldo_pessoa,
            'saldo_abs': abs(saldo_pessoa),
            'texto_cobranca': texto_zap,
            'whatsapp_link': f'{url_base}?text={urllib.parse.quote(texto_zap)}',
            'tem_telefone': bool(familiar.telefone),
            'despesas': despesas_pendentes,
        })

    return dividas_detalhadas


@never_cache
@login_required(login_url='login')
def dashboard(request):
    minha_conta = request.user.username
    eu = garantir_titular_conta(minha_conta)

    hoje = timezone.localdate()
    todos_cartoes = list(Cartao.objects.filter(conta__iexact=minha_conta))
    mes_padrao, ano_padrao, motivo_competencia_padrao = determinar_competencia_inicial(
        minha_conta, todos_cartoes, hoje=hoje
    )

    if 'mes' in request.GET or 'ano' in request.GET:
        mes_selecionado = parse_int_seguro(request.GET.get('mes'), padrao=mes_padrao, minimo=1, maximo=12)
        ano_selecionado = parse_int_seguro(request.GET.get('ano'), padrao=ano_padrao, minimo=2000, maximo=2100)
    else:
        mes_selecionado, ano_selecionado = mes_padrao, ano_padrao

    if request.method == 'POST':
        return _processar_post_dashboard(
            request, minha_conta, eu, todos_cartoes, hoje, mes_selecionado, ano_selecionado
        )

    todas_pessoas = Pessoa.objects.filter(conta__iexact=minha_conta)
    filtra_pessoa_id = request.GET.get('pessoa')

    mes_anterior = mes_selecionado - 1 if mes_selecionado > 1 else 12
    ano_anterior = ano_selecionado if mes_selecionado > 1 else ano_selecionado - 1
    mes_proximo = mes_selecionado + 1 if mes_selecionado < 12 else 1
    ano_proximo = ano_selecionado if mes_selecionado < 12 else ano_selecionado + 1

    ultimo_dia_mes = calendar.monthrange(ano_selecionado, mes_selecionado)[1]

    mes_6_atras = mes_selecionado - 6
    ano_6_atras = ano_selecionado
    while mes_6_atras <= 0:
        mes_6_atras += 12
        ano_6_atras -= 1

    data_inicio_janela = date(ano_6_atras, mes_6_atras, 1)
    data_fim_janela = date(ano_selecionado, mes_selecionado, ultimo_dia_mes)

    trans_normais = list(Transacao.objects.filter(
        conta__iexact=minha_conta,
        recorrente=False,
        data__gte=data_inicio_janela,
        data__lte=data_fim_janela,
    ).select_related('cartao', 'dono'))

    trans_rec = list(Transacao.objects.filter(
        conta__iexact=minha_conta,
        recorrente=True,
        data__lte=data_fim_janela,
    ).select_related('cartao', 'dono'))

    def obter_transacoes_competencia(m_alvo, a_alvo):
        ult_dia = calendar.monthrange(a_alvo, m_alvo)[1]
        itens = []
        for t in trans_normais:
            if t.cartao:
                m_fat, a_fat = get_mes_fatura(t.data, t.cartao.dia_fechamento, t.cartao.dia_vencimento)
                if m_fat == m_alvo and a_fat == a_alvo:
                    itens.append(t)
            elif t.data.month == m_alvo and t.data.year == a_alvo:
                itens.append(t)

        for t in trans_rec:
            if t.cartao:
                m_fat_orig, a_fat_orig = get_mes_fatura(t.data, t.cartao.dia_fechamento, t.cartao.dia_vencimento)
                if a_fat_orig < a_alvo or (a_fat_orig == a_alvo and m_fat_orig <= m_alvo):
                    if m_alvo == mes_selecionado and a_alvo == ano_selecionado:
                        t.data_exibicao = date(a_alvo, m_alvo, min(t.data.day, ult_dia))
                    itens.append(t)
            elif t.data.year < a_alvo or (t.data.year == a_alvo and t.data.month <= m_alvo):
                if m_alvo == mes_selecionado and a_alvo == ano_selecionado:
                    t.data_exibicao = date(a_alvo, m_alvo, min(t.data.day, ult_dia))
                itens.append(t)
        return itens

    lista_transacoes_mes = obter_transacoes_competencia(mes_selecionado, ano_selecionado)
    lista_transacoes_mes.sort(key=lambda x: getattr(x, 'data_exibicao', x.data), reverse=True)

    minhas_dividas_abertas, parcelamentos_js_meta = _anotar_parcelas_e_saldos(
        lista_transacoes_mes, minha_conta, eu, mes_selecionado, ano_selecionado
    )

    nomes_meses = ['', 'Jan', 'Fev', 'Mar', 'Abr', 'Mai', 'Jun', 'Jul', 'Ago', 'Set', 'Out', 'Nov', 'Dez']
    labels_evolucao = []
    valores_evolucao = []
    for offset in range(5, -1, -1):
        m_hist = mes_selecionado - offset
        a_hist = ano_selecionado
        while m_hist <= 0:
            m_hist += 12
            a_hist -= 1
        itens_h = obter_transacoes_competencia(m_hist, a_hist)
        desp_h = sum(float(t.valor) for t in itens_h if eu and t.dono_id == eu.id and t.tipo == 'DESPESA')
        pag_h = sum(float(t.valor) for t in itens_h if eu and t.dono_id == eu.id and t.tipo == 'PAGAMENTO')
        labels_evolucao.append(f'{nomes_meses[m_hist]}/{str(a_hist)[2:]}')
        valores_evolucao.append(round(max(0.0, desp_h - pag_h), 2))

    gastos_mes_anterior = valores_evolucao[-2] if len(valores_evolucao) >= 2 else 0.0

    if filtra_pessoa_id and str(filtra_pessoa_id).isdigit():
        lista_transacoes_mes = [t for t in lista_transacoes_mes if str(t.dono.id) == str(filtra_pessoa_id)]

    meus_gastos_brutos = round(sum(
        float(t.valor) for t in lista_transacoes_mes if eu and t.dono_id == eu.id and t.tipo == 'DESPESA'
    ), 2)
    meus_pagamentos = round(sum(
        float(t.valor) for t in lista_transacoes_mes if eu and t.dono_id == eu.id and t.tipo == 'PAGAMENTO'
    ), 2)
    meus_gastos = round(max(0.0, meus_gastos_brutos - meus_pagamentos), 2)

    dividas_detalhadas = _montar_dividas_terceiros(
        minha_conta, lista_transacoes_mes, mes_selecionado, ano_selecionado
    )

    meta = MetaMensal.objects.filter(conta__iexact=minha_conta).first()
    valor_meta = float(meta.valor) if meta else 0.0
    saldo_restante = valor_meta - meus_gastos

    gastos_pessoais_dict = {}
    for t in lista_transacoes_mes:
        if eu and t.dono_id == eu.id and t.tipo == 'DESPESA':
            cat = t.categoria or 'Outros'
            gastos_pessoais_dict[cat] = gastos_pessoais_dict.get(cat, 0.0) + float(t.valor)

    maior_categoria = max(gastos_pessoais_dict, key=gastos_pessoais_dict.get) if gastos_pessoais_dict else 'Nenhuma'
    valor_maior_cat = gastos_pessoais_dict.get(maior_categoria, 0.0)
    percentual_gasto = (meus_gastos / valor_meta * 100) if valor_meta > 0 else 0.0

    resumo_cartoes, melhor_cartao_hoje = analisar_inteligencia_cartoes(
        todos_cartoes, lista_transacoes_mes, mes_selecionado, ano_selecionado
    )
    cartoes_js_meta = [
        {
            'id': c.id,
            'nome': c.nome,
            'fechamento': c.dia_fechamento,
            'vencimento': c.dia_vencimento,
        }
        for c in todos_cartoes
    ]

    indicadores = calcular_indicadores_contabeis(
        meus_gastos, gastos_mes_anterior, valor_meta, gastos_pessoais_dict,
        lista_transacoes_mes, eu, mes_selecionado, ano_selecionado,
    )
    ga_measurement_id = os.environ.get('GA_MEASUREMENT_ID', '')

    contexto = {
        'transacoes': lista_transacoes_mes,
        'pessoas': todas_pessoas,
        'titular_id': eu.id if eu else None,
        'cartoes': todos_cartoes,
        'cartoes_js_meta': cartoes_js_meta,
        'parcelamentos_js_meta': parcelamentos_js_meta,
        'resumo_cartoes': resumo_cartoes,
        'melhor_cartao_hoje': melhor_cartao_hoje,
        'meus_gastos': meus_gastos,
        'meus_gastos_brutos': meus_gastos_brutos,
        'meus_pagamentos': meus_pagamentos,
        'minhas_dividas_abertas': minhas_dividas_abertas,
        'valor_meta': valor_meta,
        'saldo_restante': saldo_restante,
        'mes_atual': mes_selecionado,
        'ano_atual': ano_selecionado,
        'mes_anterior': mes_anterior,
        'ano_anterior': ano_anterior,
        'mes_proximo': mes_proximo,
        'ano_proximo': ano_proximo,
        'dividas_detalhadas': dividas_detalhadas,
        'filtra_pessoa_id': int(filtra_pessoa_id) if (filtra_pessoa_id and str(filtra_pessoa_id).isdigit()) else None,
        'labels_grafico': list(gastos_pessoais_dict.keys()),
        'valores_grafico': list(gastos_pessoais_dict.values()),
        'labels_evolucao': labels_evolucao,
        'valores_evolucao': valores_evolucao,
        'maior_categoria': maior_categoria,
        'valor_maior_cat': valor_maior_cat,
        'percentual_gasto': percentual_gasto,
        'percentual_barra': min(100, int(percentual_gasto)),
        'indicadores': indicadores,
        'dashboard_config': {
            'ga_measurement_id': ga_measurement_id,
            'username': request.user.username,
            'saldo_restante': round(saldo_restante, 2),
            'valor_meta': round(valor_meta, 2),
        },
        'usuario': request.user,
        'tem_email': bool(request.user.email),
        'email_confirmado': is_email_confirmado(request.user),
        'app_version': FINPRO_APP_VERSION,
        'tutorial_payload': obter_payload_tutorial(),
        'competencia_eh_padrao': (mes_selecionado == mes_padrao and ano_selecionado == ano_padrao),
        'motivo_competencia': (
            motivo_competencia_padrao
            if (mes_selecionado == mes_padrao and ano_selecionado == ano_padrao)
            else 'manual'
        ),
    }
    return render(request, 'gestao/dashboard.html', contexto)