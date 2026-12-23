"""
Dados do guia inicial e do histórico de versões exibidos no painel.

Ao lançar uma nova versão, atualize FINPRO_APP_VERSION e adicione o registro
correspondente no topo de NOVIDADES_VERSOES.
"""

FINPRO_APP_VERSION = "2.2.0"

TUTORIAL_PASSOS = [
    {
        "id": "competencia",
        "titulo": "1. Competência inteligente e ciclo do cartão",
        "resumo": "O FinPro organiza seus gastos pela fatura real, não apenas pelo calendário civil.",
        "detalhes": [
            "Quando seus cartões fecham e não há fatura anterior pendente de pagamento, o painel já abre automaticamente na fatura aberta do mês seguinte.",
            "Se existir uma fatura fechada aguardando pagamento até o vencimento, o painel permanece no mês dela para você não esquecer de pagar.",
            "Você pode navegar livremente com Anterior e Próximo e retornar a qualquer momento clicando em Voltar ao ciclo atual.",
        ],
        "alvo_seletor": ".month-selector-bar",
    },
    {
        "id": "saldo_meta",
        "titulo": "2. Saldo líquido, Meta mensal e Projeção realista",
        "resumo": "Acompanhe exatamente quanto ainda precisa pagar no mês e quanto resta do seu limite.",
        "detalhes": [
            "O Saldo a pagar já desconta automaticamente os pagamentos e abatimentos registrados na competência.",
            "Toque em Meta para definir seu teto mensal de gastos; a barra de progresso e o Limite/dia se recalculam na hora.",
            "A Projeção separa gastos fixos (contados uma vez) de gastos variáveis (projetados pelo ritmo diário), evitando sustos no início do mês.",
        ],
        "alvo_seletor": "#secResumoFinanceiro",
    },
    {
        "id": "lancamentos_parcelas",
        "titulo": "3. Lançamentos rápidos, Parcelas e Antecipação",
        "resumo": "Registre despesas em segundos e gerencie parcelamentos com controle total.",
        "detalhes": [
            "Use o campo Lançamento rápido para digitar naturalmente, como 'Uber 24,90 Nubank', 'Tênis 300 3x' ou 'Internet 120 fixo'.",
            "Ao excluir uma compra parcelada, você escolhe se deseja remover apenas a parcela atual, esta e as próximas ou todas as parcelas da compra.",
            "Em compras com parcelas futuras, clique em Antecipar para puxar as últimas ou próximas parcelas para a fatura atual — já aplicando o desconto do banco.",
        ],
        "alvo_seletor": "#secAcoesPrincipais",
    },
    {
        "id": "cartoes_csv",
        "titulo": "4. Cartões, Quitação rápida e Importação CSV",
        "resumo": "Saiba o melhor cartão para comprar hoje e importe sua fatura bancária sem digitar item por item.",
        "detalhes": [
            "Cadastre ou edite o dia de fechamento e vencimento em Cartões; o FinPro indica qual cartão dá o maior prazo de pagamento hoje.",
            "Na lista de Faturas e vencimentos, use Pagar fatura para abater o saldo aberto do cartão em um clique.",
            "Em Importar, envie o CSV do seu banco: o sistema detecta lançamentos já existentes para evitar duplicidade e sugere a categoria automaticamente.",
        ],
        "alvo_seletor": "#secAtalhosGestao",
    },
    {
        "id": "terceiros",
        "titulo": "5. Divisão com terceiros e cobrança no WhatsApp",
        "resumo": "Comprou algo dividido ou emprestou o cartão? O FinPro separa o que é seu do que é de terceiros.",
        "detalhes": [
            "Ative 'Dividir lançamento com outra pessoa' ao criar uma despesa para que apenas a sua parte entre na sua meta mensal.",
            "O valor de cada pessoa aparece em Valores a receber de terceiros com botão Cobrar (abre o WhatsApp com o resumo pronto) e Baixar para registrar o pagamento.",
        ],
        "alvo_seletor": "#secExtrato",
    },
    {
        "id": "seguranca_lgpd",
        "titulo": "6. Privacidade, Modo Escuro e LGPD",
        "resumo": "Seus dados financeiros são isolados por conta e você controla tudo.",
        "detalhes": [
            "Use o ícone de olho no topo para borrar todos os valores quando abrir o app perto de outras pessoas.",
            "Alterne entre tema claro e escuro pelo ícone de lua/sol — sua preferência é lembrada em todas as telas.",
            "No ícone de ajustes (LGPD), você exporta seus dados em JSON ou CSV, gerencia seu e-mail verificado ou exclui a conta mediante senha.",
        ],
        "alvo_seletor": "header.top-bar",
    },
]

NOVIDADES_VERSOES = [
    {
        "versao": "2.2.0",
        "data": "22/12/2026",
        "titulo": "Gestão completa de parcelamentos, ciclo inteligente e guia integrado",
        "itens": [
            {
                "rotulo": "Exclusão de compras parceladas por escopo",
                "descricao": "Ao excluir uma parcela, escolha entre remover apenas ela, esta e as próximas ou todas as parcelas da compra.",
            },
            {
                "rotulo": "Antecipação de parcelas com desconto",
                "descricao": "Puxe parcelas futuras (últimas ou próximas) para a fatura atual com cálculo em tempo real do desconto concedido pelo banco.",
            },
            {
                "rotulo": "Abertura automática pelo ciclo do cartão",
                "descricao": "Ao entrar no FinPro, o mês exibido acompanha o fechamento e o vencimento real dos seus cartões ativos.",
            },
            {
                "rotulo": "Projeção mensal mais realista e CSV fiel à fatura",
                "descricao": "A projeção agora separa gastos fixos de variáveis, e a exportação CSV mensal inclui compras pelo fechamento do cartão e despesas fixas.",
            },
            {
                "rotulo": "Edição de cartões e quitação rápida de fatura",
                "descricao": "Agora é possível editar fechamento/vencimento sem excluir o cartão e clicar em Pagar fatura direto no resumo de faturas.",
            },
            {
                "rotulo": "Central de Ajuda e Novidades (?)",
                "descricao": "Novo guia interativo para primeiros acessos e histórico de mudanças acessível a qualquer momento pelo botão '?' no topo.",
            },
        ],
    },
    {
        "versao": "2.1.0",
        "data": "25/11/2026",
        "titulo": "Segurança de conta, e-mails corporativos e bloqueio pós-logout",
        "itens": [
            {
                "rotulo": "Verificação obrigatória de e-mail",
                "descricao": "Contas novas exigem confirmação de e-mail antes do primeiro acesso, com opção de reenvio direto na tela de login.",
            },
            {
                "rotulo": "Recuperação de senha blindada",
                "descricao": "Redefinição restrita ao e-mail vinculado, link de 30 minutos, encerramento automático de sessões antigas e alerta de segurança.",
            },
            {
                "rotulo": "Proteção contra botão Voltar após sair",
                "descricao": "Cabeçalhos anti-cache e verificação de sessão impedem a reexibição da tela após encerrar a conta.",
            },
        ],
    },
]


def obter_payload_tutorial() -> dict:
    return {
        "versao_atual": FINPRO_APP_VERSION,
        "passos": TUTORIAL_PASSOS,
        "novidades": NOVIDADES_VERSOES,
    }
