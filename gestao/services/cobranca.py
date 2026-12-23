import re
from decimal import Decimal, ROUND_HALF_UP

from gestao.models import Transacao
from gestao.services.financeiro import calcular_datas_ciclo_cartao, pagamento_corresponde_despesa
from gestao.services.parsers import parse_moeda_decimal

NOMES_MESES_COMPLETOS = (
    '',
    'Janeiro', 'Fevereiro', 'Março', 'Abril', 'Maio', 'Junho',
    'Julho', 'Agosto', 'Setembro', 'Outubro', 'Novembro', 'Dezembro',
)


def formatar_moeda_brl(valor) -> str:
    dec = parse_moeda_decimal(valor)
    negativo = dec < Decimal('0.00')
    absoluto = abs(dec)
    texto = f'{absoluto:,.2f}'.replace(',', '_').replace('.', ',').replace('_', '.')
    return f'-R$ {texto}' if negativo else f'R$ {texto}'


def _limpar_descricao_para_terceiro(descricao: str) -> str:
    limpo = re.sub(r'\s*\(Parte de [^)]+\)\s*$', '', (descricao or '').strip())
    return limpo or (descricao or 'Despesa')


def construir_mensagem_cobranca_whatsapp(
    nome_pessoa: str,
    mes_sel: int,
    ano_sel: int,
    despesas_fam: list[Transacao],
    pagamentos_fam: list[Transacao],
) -> str:
    nome_mes = NOMES_MESES_COMPLETOS[mes_sel] if 1 <= mes_sel <= 12 else f'{mes_sel:02d}'
    competencia_legivel = f'{nome_mes}/{ano_sel}'

    total_despesas = sum((parse_moeda_decimal(d.valor) for d in despesas_fam), Decimal('0.00'))
    total_pagamentos = sum((parse_moeda_decimal(p.valor) for p in pagamentos_fam), Decimal('0.00'))
    saldo_liquido = (total_despesas - total_pagamentos).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

    despesas_ordenadas = sorted(
        despesas_fam,
        key=lambda x: (getattr(x, 'data_exibicao', x.data), x.id),
    )

    vencimentos_pendentes = []
    linhas_itens = []

    for desp in despesas_ordenadas:
        pago_vinculado = sum(
            (
                parse_moeda_decimal(p.valor)
                for p in pagamentos_fam
                if pagamento_corresponde_despesa(p.descricao, desp)
            ),
            Decimal('0.00'),
        )
        valor_item = parse_moeda_decimal(desp.valor)
        restante_item = max(Decimal('0.00'), valor_item - pago_vinculado)

        if restante_item > Decimal('0.01') and desp.cartao:
            _, dt_venc = calcular_datas_ciclo_cartao(
                mes_sel, ano_sel, desp.cartao.dia_fechamento, desp.cartao.dia_vencimento
            )
            vencimentos_pendentes.append(dt_venc)

        dt_item = getattr(desp, 'data_exibicao', desp.data)
        desc_limpa = _limpar_descricao_para_terceiro(desp.descricao)
        status_item = ' (quitado)' if restante_item <= Decimal('0.01') else ''
        linhas_itens.append(
            f"• {dt_item.strftime('%d/%m')} — {desc_limpa}: {formatar_moeda_brl(valor_item)}{status_item}"
        )

    linhas = [
        f'Olá, {nome_pessoa}! Tudo bem?',
        f'Segue o acerto referente a *{competencia_legivel}*:',
        '',
    ]

    if saldo_liquido < Decimal('-0.01'):
        linhas.append('*Resumo*')
        linhas.append(f'• Saldo a seu favor (crédito): *{formatar_moeda_brl(abs(saldo_liquido))}*')
    else:
        linhas.append('*Resumo*')
        linhas.append(f'• Total a pagar: *{formatar_moeda_brl(saldo_liquido)}*')
        if vencimentos_pendentes:
            prox_venc = min(vencimentos_pendentes)
            linhas.append(f"• Vencimento da fatura: {prox_venc.strftime('%d/%m/%Y')}")

    if linhas_itens:
        qtd = len(linhas_itens)
        rotulo_qtd = '1 item' if qtd == 1 else f'{qtd} itens'
        linhas.append('')
        linhas.append(f'*Detalhamento ({rotulo_qtd})*')
        linhas.extend(linhas_itens)

    if total_pagamentos > Decimal('0.00'):
        linhas.append('')
        linhas.append('*Fechamento*')
        linhas.append(f'• Total das compras: {formatar_moeda_brl(total_despesas)}')
        linhas.append(f'• Já pago / abatido: - {formatar_moeda_brl(total_pagamentos)}')
        if saldo_liquido < Decimal('-0.01'):
            linhas.append(f'• *Crédito a seu favor: {formatar_moeda_brl(abs(saldo_liquido))}*')
        else:
            linhas.append(f'• *Restante a pagar: {formatar_moeda_brl(saldo_liquido)}*')

    linhas.append('')
    linhas.append('Qualquer dúvida sobre algum item, é só me avisar.')
    return '\n'.join(linhas)