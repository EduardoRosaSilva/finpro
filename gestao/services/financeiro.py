import calendar
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from django.db.models import Q
from django.utils import timezone

from gestao.models import Cartao, Pessoa, Transacao


def garantir_titular_conta(username: str) -> Pessoa:
    titular = Pessoa.objects.filter(conta__iexact=username, is_titular=True).first()
    if titular:
        return titular

    primeira = Pessoa.objects.filter(conta__iexact=username).first()
    if primeira:
        primeira.is_titular = True
        primeira.conta = username
        primeira.save()
        return primeira

    return Pessoa.objects.create(
        nome=username.capitalize(),
        telefone='',
        is_titular=True,
        conta=username,
    )


def get_mes_fatura(data_compra: date, dia_fechamento: int, dia_vencimento=None) -> tuple[int, int]:
    mes = data_compra.month
    ano = data_compra.year
    if data_compra.day >= dia_fechamento:
        mes += 1
        if mes > 12:
            mes = 1
            ano += 1
    return mes, ano


def calcular_datas_ciclo_cartao(
    mes_competencia: int,
    ano_competencia: int,
    dia_fechamento: int,
    dia_vencimento: int,
) -> tuple[date, date]:
    ult_dia_fech = calendar.monthrange(ano_competencia, mes_competencia)[1]
    data_fechamento = date(ano_competencia, mes_competencia, min(max(1, dia_fechamento), ult_dia_fech))

    mes_venc = mes_competencia
    ano_venc = ano_competencia
    if dia_vencimento < dia_fechamento:
        mes_venc += 1
        if mes_venc > 12:
            mes_venc = 1
            ano_venc += 1

    ult_dia_venc = calendar.monthrange(ano_venc, mes_venc)[1]
    data_vencimento = date(ano_venc, mes_venc, min(max(1, dia_vencimento), ult_dia_venc))
    return data_fechamento, data_vencimento


def determinar_competencia_inicial(
    minha_conta: str,
    cartoes: list[Cartao],
    hoje: date | None = None,
) -> tuple[int, int, str]:
    hoje = hoje or timezone.localdate()
    if not cartoes:
        return hoje.month, hoje.year, 'calendario'

    if all(hoje.day < c.dia_fechamento for c in cartoes):
        return hoje.month, hoje.year, 'calendario'

    mes_atual, ano_atual = hoje.month, hoje.year
    mes_prox = mes_atual + 1 if mes_atual < 12 else 1
    ano_prox = ano_atual if mes_atual < 12 else ano_atual + 1

    limite_atividade = hoje - timedelta(days=90)
    ultimo_dia_mes = calendar.monthrange(ano_atual, mes_atual)[1]
    data_fim_mes = date(ano_atual, mes_atual, ultimo_dia_mes)

    trans_cartoes = list(
        Transacao.objects.filter(
            conta__iexact=minha_conta,
            cartao__isnull=False,
            data__lte=data_fim_mes,
        )
        .filter(Q(recorrente=True) | Q(data__gte=limite_atividade))
        .select_related('cartao')
    )

    ids_cartoes_ativos = set()
    despesas_mes_por_cartao = defaultdict(Decimal)
    pagamentos_mes_por_cartao = defaultdict(Decimal)

    for t in trans_cartoes:
        c = t.cartao
        if not c:
            continue

        if t.recorrente or t.data >= limite_atividade:
            ids_cartoes_ativos.add(c.id)

        m_fat, a_fat = get_mes_fatura(t.data, c.dia_fechamento, c.dia_vencimento)
        pertence_mes_atual = (
            (a_fat < ano_atual or (a_fat == ano_atual and m_fat <= mes_atual))
            if t.recorrente
            else (m_fat == mes_atual and a_fat == ano_atual)
        )

        if pertence_mes_atual:
            if t.tipo == 'DESPESA':
                despesas_mes_por_cartao[c.id] += t.valor
            elif t.tipo == 'PAGAMENTO':
                pagamentos_mes_por_cartao[c.id] += t.valor

    for c in cartoes:
        if hoje.day >= c.dia_fechamento:
            _, dt_venc_mes = calcular_datas_ciclo_cartao(
                mes_atual, ano_atual, c.dia_fechamento, c.dia_vencimento
            )
            saldo_aberto = despesas_mes_por_cartao[c.id] - pagamentos_mes_por_cartao[c.id]
            if hoje <= dt_venc_mes and saldo_aberto > Decimal('0.01'):
                return mes_atual, ano_atual, 'fatura_pendente'

    cartoes_relevantes = [c for c in cartoes if c.id in ids_cartoes_ativos] or cartoes
    if all(hoje.day >= c.dia_fechamento for c in cartoes_relevantes):
        return mes_prox, ano_prox, 'ciclo_aberto'

    return mes_atual, ano_atual, 'calendario'


def obter_transacoes_competencia_conta(
    minha_conta: str,
    mes_alvo: int,
    ano_alvo: int,
) -> list[Transacao]:
    ult_dia = calendar.monthrange(ano_alvo, mes_alvo)[1]
    data_fim = date(ano_alvo, mes_alvo, ult_dia)

    mes_ant = mes_alvo - 1 if mes_alvo > 1 else 12
    ano_ant = ano_alvo if mes_alvo > 1 else ano_alvo - 1
    data_ini = date(ano_ant, mes_ant, 1)

    trans_normais = Transacao.objects.filter(
        conta__iexact=minha_conta,
        recorrente=False,
        data__gte=data_ini,
        data__lte=data_fim,
    ).select_related('cartao', 'dono')

    trans_rec = Transacao.objects.filter(
        conta__iexact=minha_conta,
        recorrente=True,
        data__lte=data_fim,
    ).select_related('cartao', 'dono')

    itens = []
    for t in trans_normais:
        if t.cartao:
            m_fat, a_fat = get_mes_fatura(t.data, t.cartao.dia_fechamento, t.cartao.dia_vencimento)
            if m_fat == mes_alvo and a_fat == ano_alvo:
                itens.append(t)
        elif t.data.month == mes_alvo and t.data.year == ano_alvo:
            itens.append(t)

    for t in trans_rec:
        if t.cartao:
            m_fat_orig, a_fat_orig = get_mes_fatura(t.data, t.cartao.dia_fechamento, t.cartao.dia_vencimento)
            if a_fat_orig < ano_alvo or (a_fat_orig == ano_alvo and m_fat_orig <= mes_alvo):
                t.data_exibicao = date(ano_alvo, mes_alvo, min(t.data.day, ult_dia))
                itens.append(t)
        elif t.data.year < ano_alvo or (t.data.year == ano_alvo and t.data.month <= mes_alvo):
            t.data_exibicao = date(ano_alvo, mes_alvo, min(t.data.day, ult_dia))
            itens.append(t)

    itens.sort(key=lambda x: getattr(x, 'data_exibicao', x.data), reverse=True)
    return itens


def analisar_inteligencia_cartoes(cartoes, transacoes_mes, mes_sel=None, ano_sel=None):
    hoje = timezone.localdate()
    m_ref = mes_sel or hoje.month
    a_ref = ano_sel or hoje.year
    resumo = []
    melhor_cartao = None
    maior_prazo_pagamento = -9999

    for c in cartoes:
        despesas_cartao = sum(float(t.valor) for t in transacoes_mes if t.cartao_id == c.id and t.tipo == 'DESPESA')
        pagamentos_cartao = sum(float(t.valor) for t in transacoes_mes if t.cartao_id == c.id and t.tipo == 'PAGAMENTO')
        saldo_fatura = max(0.0, despesas_cartao - pagamentos_cartao)

        dt_fech_mes, dt_venc_mes = calcular_datas_ciclo_cartao(m_ref, a_ref, c.dia_fechamento, c.dia_vencimento)

        m_comp_hoje, a_comp_hoje = get_mes_fatura(hoje, c.dia_fechamento, c.dia_vencimento)
        dt_fech_compra_hoje, dt_venc_compra_hoje = calcular_datas_ciclo_cartao(
            m_comp_hoje, a_comp_hoje, c.dia_fechamento, c.dia_vencimento
        )
        dias_prazo_compra_hoje = (dt_venc_compra_hoje - hoje).days
        dias_para_fechar = (dt_fech_compra_hoje - hoje).days
        ja_fechou_este_mes = hoje.day >= c.dia_fechamento

        if saldo_fatura <= 0.01 and despesas_cartao > 0:
            status_ciclo = f"Fatura quitada (vencia {dt_venc_mes.strftime('%d/%m')})"
            cor_badge = 'success'
        elif (a_ref, m_ref) == (hoje.year, hoje.month) and ja_fechou_este_mes and saldo_fatura > 0.01 and hoje <= dt_venc_mes:
            status_ciclo = (
                f"Fatura fechada: pague até {dt_venc_mes.strftime('%d/%m')} • "
                f"Compras hoje vão p/ {dt_venc_compra_hoje.strftime('%d/%m')}"
            )
            cor_badge = 'warning'
        elif ja_fechou_este_mes:
            status_ciclo = (
                f"Melhor período de compra • Compras hoje vencem em "
                f"{dt_venc_compra_hoje.strftime('%d/%m')} ({dias_prazo_compra_hoje}d)"
            )
            cor_badge = 'success'
        elif dias_para_fechar <= 3:
            status_ciclo = (
                f"Fecha em {dias_para_fechar} dia(s) ({dt_fech_compra_hoje.strftime('%d/%m')}) • "
                f"Vence {dt_venc_mes.strftime('%d/%m')}"
            )
            cor_badge = 'warning'
        else:
            status_ciclo = (
                f"Aberta: fecha {dt_fech_compra_hoje.strftime('%d/%m')} • "
                f"Vence {dt_venc_mes.strftime('%d/%m')} ({dias_prazo_compra_hoje}d de prazo)"
            )
            cor_badge = 'primary'

        item_cartao = {
            'id': c.id,
            'nome': c.nome,
            'dia_fechamento': c.dia_fechamento,
            'dia_vencimento': c.dia_vencimento,
            'total_fatura_bruto': despesas_cartao,
            'total_pago_cartao': pagamentos_cartao,
            'total_fatura': saldo_fatura,
            'data_fechamento_fmt': dt_fech_mes.strftime('%d/%m/%Y'),
            'data_vencimento_fmt': dt_venc_mes.strftime('%d/%m/%Y'),
            'vencimento_curto': dt_venc_mes.strftime('%d/%m'),
            'fatura_compra_hoje': f'{m_comp_hoje:02d}/{a_comp_hoje}',
            'vencimento_compra_hoje': dt_venc_compra_hoje.strftime('%d/%m/%Y'),
            'dias_prazo_hoje': dias_prazo_compra_hoje,
            'status_ciclo': status_ciclo,
            'cor_badge': cor_badge,
            'ja_fechou': ja_fechou_este_mes,
            'dias_para_fechar': dias_para_fechar,
        }
        resumo.append(item_cartao)

        if dias_prazo_compra_hoje > maior_prazo_pagamento:
            maior_prazo_pagamento = dias_prazo_compra_hoje
            melhor_cartao = item_cartao

    return resumo, melhor_cartao


def calcular_indicadores_contabeis(
    meus_gastos,
    gastos_mes_anterior,
    valor_meta,
    gastos_por_cat,
    transacoes_mes,
    eu,
    mes_sel,
    ano_sel,
):
    hoje = timezone.localdate()
    dias_no_mes = calendar.monthrange(ano_sel, mes_sel)[1]
    if ano_sel == hoje.year and mes_sel == hoje.month:
        dias_decorridos = max(1, hoje.day)
        dias_restantes = max(1, dias_no_mes - hoje.day + 1)
    elif (ano_sel, mes_sel) < (hoje.year, hoje.month):
        dias_decorridos = dias_no_mes
        dias_restantes = 1
    else:
        dias_decorridos = 1
        dias_restantes = dias_no_mes

    minhas_despesas_lista = [
        t for t in transacoes_mes if eu and t.dono_id == eu.id and t.tipo == 'DESPESA'
    ]
    qtd_transacoes_pessoais = len(minhas_despesas_lista)
    ticket_medio = (meus_gastos / qtd_transacoes_pessoais) if qtd_transacoes_pessoais > 0 else 0.0

    gastos_fixos = sum(float(t.valor) for t in minhas_despesas_lista if t.recorrente)
    gastos_variaveis = max(0.0, meus_gastos - gastos_fixos)
    custo_fixo_anual = gastos_fixos * 12

    media_diaria = (gastos_variaveis / dias_decorridos) if gastos_variaveis > 0 else 0.0
    if ano_sel == hoje.year and mes_sel == hoje.month:
        projecao_mes = gastos_fixos + (media_diaria * dias_no_mes)
    else:
        projecao_mes = meus_gastos

    perc_fixos = (gastos_fixos / meus_gastos * 100) if meus_gastos > 0 else 0.0
    perc_variaveis = (gastos_variaveis / meus_gastos * 100) if meus_gastos > 0 else 0.0
    variacao_mom = ((meus_gastos - gastos_mes_anterior) / gastos_mes_anterior) * 100.0 if gastos_mes_anterior > 0 else 0.0

    cat_essenciais = {'Moradia', 'Mercado', 'Saúde', 'Transporte'}
    gastos_essenciais = sum(v for k, v in gastos_por_cat.items() if k in cat_essenciais)
    gastos_estilo_vida = sum(v for k, v in gastos_por_cat.items() if k not in cat_essenciais)

    base_calculo = valor_meta if valor_meta > 0 else (meus_gastos if meus_gastos > 0 else 1.0)
    perc_essenciais = min(100.0, (gastos_essenciais / base_calculo) * 100)
    perc_estilo_vida = min(100.0, (gastos_estilo_vida / base_calculo) * 100)
    economia_atual = max(0.0, valor_meta - meus_gastos) if valor_meta > 0 else 0.0
    perc_economia = min(100.0, (economia_atual / valor_meta) * 100) if valor_meta > 0 else 0.0

    if valor_meta <= 0:
        status_orcamento, cor_orcamento = 'Meta não definida', 'secondary'
    else:
        uso_meta = (meus_gastos / valor_meta) * 100
        if uso_meta <= 75:
            status_orcamento, cor_orcamento = 'Dentro do orçamento', 'success'
        elif uso_meta <= 100:
            status_orcamento, cor_orcamento = 'Próximo ao limite', 'warning'
        else:
            status_orcamento, cor_orcamento = 'Orçamento excedido', 'danger'

    orcamento_diario_seguro = max(0.0, (valor_meta - meus_gastos) / dias_restantes) if valor_meta > meus_gastos else 0.0

    insights = []
    if valor_meta > 0:
        if meus_gastos > valor_meta:
            insights.append({
                'tipo': 'danger',
                'icone': 'bi-exclamation-circle',
                'texto': f'Orçamento excedido em R$ {meus_gastos - valor_meta:.2f} neste período.',
            })
        elif projecao_mes > valor_meta and ano_sel == hoje.year and mes_sel == hoje.month:
            insights.append({
                'tipo': 'warning',
                'icone': 'bi-graph-up-arrow',
                'texto': (
                    f'Média de R$ {media_diaria:.2f}/dia projeta R$ {projecao_mes:.2f} no mês. '
                    f'Teto diário sugerido: R$ {orcamento_diario_seguro:.2f}.'
                ),
            })
        else:
            economia_proj = max(0.0, valor_meta - projecao_mes)
            insights.append({
                'tipo': 'success',
                'icone': 'bi-check-circle',
                'texto': f'Margem diária disponível de R$ {orcamento_diario_seguro:.2f}/dia (economia estimada de R$ {economia_proj:.2f}).',
            })

    if gastos_por_cat:
        cat_maior = max(gastos_por_cat, key=gastos_por_cat.get)
        val_maior = gastos_por_cat[cat_maior]
        peso_maior = (val_maior / meus_gastos * 100) if meus_gastos > 0 else 0
        if peso_maior >= 40:
            insights.append({
                'tipo': 'secondary',
                'icone': 'bi-pie-chart',
                'texto': f"A categoria '{cat_maior}' representa {peso_maior:.0f}% (R$ {val_maior:.2f}) das despesas pessoais.",
            })

    return {
        'media_diaria': media_diaria,
        'projecao_mes': projecao_mes,
        'orcamento_diario_seguro': orcamento_diario_seguro,
        'ticket_medio': ticket_medio,
        'qtd_transacoes_pessoais': qtd_transacoes_pessoais,
        'gastos_fixos': gastos_fixos,
        'gastos_variaveis': gastos_variaveis,
        'custo_fixo_anual': custo_fixo_anual,
        'perc_fixos': perc_fixos,
        'perc_variaveis': perc_variaveis,
        'variacao_mom': variacao_mom,
        'gastos_mes_anterior': gastos_mes_anterior,
        'gastos_essenciais': gastos_essenciais,
        'gastos_estilo_vida': gastos_estilo_vida,
        'perc_essenciais': perc_essenciais,
        'perc_estilo_vida': perc_estilo_vida,
        'perc_economia': perc_economia,
        'nivel_score': status_orcamento,
        'cor_score': cor_orcamento,
        'lista_insights': insights,
    }


def pagamento_corresponde_despesa(pagamento_desc: str, despesa_obj: Transacao) -> bool:
    if not pagamento_desc:
        return False
    if f'[REF:{despesa_obj.id}]' in pagamento_desc:
        return True
    if f'(Ref: {despesa_obj.descricao})' in pagamento_desc:
        return True
    return False
