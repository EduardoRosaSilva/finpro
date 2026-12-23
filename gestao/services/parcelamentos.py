import calendar
import re
from datetime import date

from django.utils import timezone

from gestao.models import Cartao, Transacao
from gestao.services.financeiro import get_mes_fatura

REGEX_PARCELA_DESC = re.compile(
    r'^(?P<base>.+?)\s+\((?P<num>\d{1,3})/(?P<total>\d{1,3})\)(?P<sufixo>\s+\(Parte de .+\))?$'
)


def extrair_info_parcela_descricao(descricao: str):
    if not descricao:
        return None
    match = REGEX_PARCELA_DESC.match(descricao.strip())
    if not match:
        return None
    num = int(match.group('num'))
    total = int(match.group('total'))
    if total <= 1 or num < 1 or num > total or total > 120:
        return None
    return (
        match.group('base').strip(),
        num,
        total,
        (match.group('sufixo') or '').strip(),
    )


def nome_base_parcela(descricao: str) -> str:
    info = extrair_info_parcela_descricao(descricao)
    if info:
        return info[0]
    limpo = re.sub(r'\s*\((?:Antecipação|Parcela) .*$', '', (descricao or '').strip())
    return limpo or (descricao or 'Compra')


def rotulo_parcela(descricao: str) -> str:
    info = extrair_info_parcela_descricao(descricao)
    if info:
        return f'{info[1]}/{info[2]}'
    return ''


def competencia_transacao(t: Transacao) -> tuple[int, int]:
    if t.cartao:
        m_fat, a_fat = get_mes_fatura(t.data, t.cartao.dia_fechamento, t.cartao.dia_vencimento)
        return a_fat, m_fat
    return t.data.year, t.data.month


def obter_data_para_competencia(
    mes_alvo: int,
    ano_alvo: int,
    cartao: Cartao | None,
    hoje: date | None = None,
) -> date:
    hoje = hoje or timezone.localdate()
    if cartao:
        m_hoje, a_hoje = get_mes_fatura(hoje, cartao.dia_fechamento, cartao.dia_vencimento)
        if m_hoje == mes_alvo and a_hoje == ano_alvo:
            return hoje
        if cartao.dia_fechamento > 1:
            ult_dia = calendar.monthrange(ano_alvo, mes_alvo)[1]
            dia_seguro = min(cartao.dia_fechamento - 1, ult_dia)
            return date(ano_alvo, mes_alvo, max(1, dia_seguro))
        m_ant = mes_alvo - 1 if mes_alvo > 1 else 12
        a_ant = ano_alvo if mes_alvo > 1 else ano_alvo - 1
        return date(a_ant, m_ant, 1)

    if hoje.month == mes_alvo and hoje.year == ano_alvo:
        return hoje
    ult_dia = calendar.monthrange(ano_alvo, mes_alvo)[1]
    return date(ano_alvo, mes_alvo, min(hoje.day, ult_dia))


def filtrar_serie_legada(transacao: Transacao, candidatas: list[Transacao]) -> list[Transacao]:
    info_alvo = extrair_info_parcela_descricao(transacao.descricao)
    if not info_alvo:
        return [transacao]

    base_alvo, num_alvo, total_alvo, sufixo_alvo = info_alvo
    mes_idx_alvo = transacao.data.year * 12 + transacao.data.month

    serie = []
    vistos = set()
    for cand in candidatas:
        if cand.id in vistos:
            continue
        if (
            cand.dono_id != transacao.dono_id
            or cand.tipo != transacao.tipo
            or cand.cartao_id != transacao.cartao_id
            or cand.recorrente
            or cand.grupo_parcela is not None
        ):
            continue
        info_c = extrair_info_parcela_descricao(cand.descricao)
        if not info_c:
            continue
        base_c, num_c, total_c, sufixo_c = info_c
        if (
            base_c.lower() == base_alvo.lower()
            and total_c == total_alvo
            and sufixo_c.lower() == sufixo_alvo.lower()
        ):
            mes_idx_c = cand.data.year * 12 + cand.data.month
            if (mes_idx_c - mes_idx_alvo) == (num_c - num_alvo):
                serie.append(cand)
                vistos.add(cand.id)

    if transacao.id not in vistos:
        serie.append(transacao)
    serie.sort(key=lambda x: (x.data, x.id))
    return serie


def obter_parcelas_relacionadas(transacao: Transacao, minha_conta: str) -> list[Transacao]:
    if transacao.recorrente:
        return [transacao]

    if transacao.grupo_parcela:
        serie = list(
            Transacao.objects.filter(
                conta__iexact=minha_conta,
                grupo_parcela=transacao.grupo_parcela,
                dono_id=transacao.dono_id,
                tipo=transacao.tipo,
            )
            .select_related('cartao', 'dono')
            .order_by('data', 'id')
        )
        return serie or [transacao]

    info = extrair_info_parcela_descricao(transacao.descricao)
    if not info:
        return [transacao]

    base_nome = info[0]
    candidatas = list(
        Transacao.objects.filter(
            conta__iexact=minha_conta,
            dono_id=transacao.dono_id,
            tipo=transacao.tipo,
            cartao_id=transacao.cartao_id,
            recorrente=False,
            grupo_parcela__isnull=True,
            descricao__istartswith=base_nome,
        )
        .select_related('cartao', 'dono')
        .order_by('data', 'id')
    )
    return filtrar_serie_legada(transacao, candidatas)
