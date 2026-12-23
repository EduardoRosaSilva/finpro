import re
import unicodedata
from collections import defaultdict
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

CATEGORIAS_PERMITIDAS = {
    'Alimentação', 'Mercado', 'Transporte', 'Moradia',
    'Saúde', 'Lazer', 'Compras', 'Assinaturas', 'Outros',
}
TIPOS_PERMITIDOS = {'DESPESA', 'PAGAMENTO'}


def sanitizar_texto_csv(texto: str) -> str:
    if not texto:
        return ''
    limpo = str(texto).strip().replace('—', '-')
    if limpo and limpo[0] in ('=', '+', '-', '@', '\t', '\r'):
        limpo = "'" + limpo
    return limpo[:200]


def normalizar_chave_coluna(chave: str) -> str:
    if not chave:
        return ''
    return ''.join(
        c for c in unicodedata.normalize('NFD', str(chave).strip().lower())
        if unicodedata.category(c) != 'Mn'
    )


def parse_int_seguro(valor_raw, padrao=1, minimo=1, maximo=120) -> int:
    try:
        val = int(str(valor_raw).strip())
        return max(minimo, min(maximo, val))
    except (ValueError, TypeError):
        return padrao


def validar_categoria(cat_raw: str) -> str:
    cat = str(cat_raw or 'Outros').strip()
    return cat if cat in CATEGORIAS_PERMITIDAS else 'Outros'


def validar_tipo_transacao(tipo_raw: str) -> str:
    tipo = str(tipo_raw or 'DESPESA').strip().upper()
    return tipo if tipo in TIPOS_PERMITIDOS else 'DESPESA'


def parse_moeda_decimal(valor_raw) -> Decimal:
    if valor_raw is None or valor_raw == '':
        return Decimal('0.00')
    if isinstance(valor_raw, Decimal):
        return valor_raw.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

    s = str(valor_raw).replace('R$', '').replace('r$', '').replace(' ', '').strip()
    if not s:
        return Decimal('0.00')

    if ',' in s and '.' in s:
        if s.rfind(',') > s.rfind('.'):
            s = s.replace('.', '').replace(',', '.')
        else:
            s = s.replace(',', '')
    elif ',' in s:
        s = s.replace(',', '.')

    try:
        val = Decimal(s).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        if val > Decimal('9999999.99'):
            return Decimal('9999999.99')
        return val
    except (InvalidOperation, ValueError):
        return Decimal('0.00')


def parse_moeda(valor_raw) -> float:
    return float(parse_moeda_decimal(valor_raw))


def dividir_em_parcelas_exatas(valor_total: float, qtd_parcelas: int) -> list[Decimal]:
    qtd = max(1, int(qtd_parcelas))
    total_dec = max(Decimal('0.00'), parse_moeda_decimal(valor_total))
    if qtd == 1:
        return [total_dec]

    parcela_base = (total_dec / Decimal(qtd)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    diferenca = total_dec - (parcela_base * Decimal(qtd))

    lista = [parcela_base for _ in range(qtd)]
    lista[0] = (lista[0] + diferenca).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    return lista


def parse_data_flexivel(data_raw: str):
    if not data_raw:
        return None
    s = str(data_raw).strip().split(' ')[0].split('T')[0]
    for fmt in ('%Y-%m-%d', '%d/%m/%Y', '%d/%m/%y', '%d-%m-%Y', '%Y/%m/%d'):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def interpretar_comando_inteligente(texto: str, cartoes_usuario) -> dict:
    texto_limpo = texto.strip()
    recorrente = bool(re.search(r'\b(fixo|fixa|mensal|recorrente|assinatura)\b', texto_limpo, re.IGNORECASE))
    texto_limpo = re.sub(r'\b(fixo|fixa|mensal|recorrente|assinatura)\b', '', texto_limpo, flags=re.IGNORECASE)

    parcelas = 1
    match_parc = re.search(r'\b(\d{1,2})\s*[xX]\b', texto_limpo)
    if match_parc and not recorrente:
        parcelas = max(1, min(120, int(match_parc.group(1))))
        texto_limpo = texto_limpo[:match_parc.start()] + texto_limpo[match_parc.end():]

    cartao_detectado = None
    for c in cartoes_usuario:
        nome_c = c.nome.strip()
        if nome_c and re.search(r'\b' + re.escape(nome_c) + r'\b', texto_limpo, re.IGNORECASE):
            cartao_detectado = c
            texto_limpo = re.sub(r'\b' + re.escape(nome_c) + r'\b', '', texto_limpo, flags=re.IGNORECASE)
            break

    matches_valor = list(re.finditer(r'(?:R\$\s*)?(\d+(?:[.,]\d{3})*(?:[.,]\d{1,2})|\d+)', texto_limpo))
    valor = 0.0
    if matches_valor:
        ultimo_match = matches_valor[-1]
        valor = parse_moeda(ultimo_match.group(1))
        texto_limpo = texto_limpo[:ultimo_match.start()] + texto_limpo[ultimo_match.end():]

    descricao = re.sub(r'\s+', ' ', texto_limpo).strip(' -/,;')
    descricao = re.sub(r'\b(no|na|em|de|do|da)\s*$', '', descricao, flags=re.IGNORECASE).strip()

    return {
        'descricao': sanitizar_texto_csv(descricao or 'Despesa'),
        'valor': valor,
        'parcelas': parcelas,
        'recorrente': recorrente,
        'cartao': cartao_detectado,
    }


def fallback_rules(descricao: str) -> str:
    cat_lower = descricao.lower()
    if any(k in cat_lower for k in ('restaurante', 'food', 'alimenta', 'ifd', 'ifood', 'lanch', 'padaria', 'burger', 'pizza', 'cafe', 'açaí', 'acai', 'bar ')):
        return 'Alimentação'
    if any(k in cat_lower for k in ('supermercado', 'grocery', 'mercado', 'conveniencia', 'atacad', 'mart', 'carrefour', 'assai', 'bahamas', 'hortifruti', 'açougue')):
        return 'Mercado'
    if any(k in cat_lower for k in ('transporte', 'auto', 'uber', 'posto', 'combustivel', '99app', '99*', 'gasolina', 'estacionamento', 'pedagio', 'ipva', 'oficina')):
        return 'Transporte'
    if any(k in cat_lower for k in ('saude', 'farm', 'medic', 'odonto', 'drogaria', 'droga', 'raia', 'pacheco', 'unimed', 'consulta', 'exame', 'academia')):
        return 'Saúde'
    if any(k in cat_lower for k in ('aluguel', 'condominio', 'energia', 'cemig', 'luz', 'agua', 'copasa', 'saneago', 'internet', 'claro', 'vivo', 'tim', 'iptu', 'gas')):
        return 'Moradia'
    if any(k in cat_lower for k in ('netflix', 'spotify', 'prime', 'assinatura', 'youtube', 'disney', 'hbo', 'icloud', 'google one', 'chatgpt', 'openai', 'steam')):
        return 'Assinaturas'
    if any(k in cat_lower for k in ('loja', 'shopee', 'mercado livre', 'mercadolivre', 'meli', 'pernambucanas', 'amazon', 'magalu', 'shein', 'aliexpress', 'renner', 'cea', 'roupa')):
        return 'Compras'
    if any(k in cat_lower for k in ('cinema', 'ingresso', 'show', 'viagem', 'hotel', 'airbnb', 'lazer', 'festa', 'clube')):
        return 'Lazer'
    return 'Outros'


def prever_categoria(descricao_nova: str, transacoes_historicas) -> str:
    regra_direta = fallback_rules(descricao_nova)
    if not transacoes_historicas:
        return regra_direta

    palavras_cat = defaultdict(lambda: defaultdict(int))
    total_cat = defaultdict(int)
    vocabulario = set()

    for t in transacoes_historicas:
        cat = t.categoria
        total_cat[cat] += 1
        for p in re.findall(r'\w+', t.descricao.lower()):
            palavras_cat[cat][p] += 1
            vocabulario.add(p)

    palavras_alvo = re.findall(r'\w+', descricao_nova.lower())
    if not palavras_alvo or not vocabulario or not any(p in vocabulario for p in palavras_alvo):
        return regra_direta

    melhor_cat = regra_direta
    maior_score = -1.0
    tamanho_vocab = len(vocabulario)

    for cat, total in total_cat.items():
        score = total
        for p in palavras_alvo:
            score *= (palavras_cat[cat][p] + 1) / (total + tamanho_vocab)
        if score > maior_score:
            maior_score = score
            melhor_cat = cat

    return melhor_cat
