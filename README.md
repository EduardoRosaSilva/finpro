# FinPro

![CI](https://github.com/EduardoRosaSilva/finpro/actions/workflows/ci.yml/badge.svg)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![Django](https://img.shields.io/badge/Django-6.1-092E20?logo=django&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Neon-4169E1?logo=postgresql&logoColor=white)

Aplicação web (PWA) de gestão financeira pessoal para controle de orçamento mensal, conciliação de faturas de cartão de crédito em CSV, gestão de compras parceladas e rateio de despesas com terceiros.

- **Aplicação em produção:** [finpro.app.br](https://finpro.app.br)
- **Versão atual:** v2.2.0

---

## Contexto

O FinPro nasceu de um problema real do dia a dia: organizar compras feitas por familiares e amigos no mesmo cartão de crédito sem fazer contas manuais toda vez que a fatura fecha. A partir dessa necessidade, o sistema evoluiu para cobrir regras contábeis reais, isolamento multi-tenant, segurança em produção e testes automatizados.

---

## Funcionalidades

- **Competência por ciclo do cartão:** compras a partir do dia de fechamento são alocadas automaticamente na fatura do mês seguinte. Na abertura do painel sem filtros, a competência inicial acompanha o fechamento e o vencimento dos cartões ativos, mantendo faturas fechadas pendentes em destaque até a quitação.
- **Parcelamentos e antecipação:** compras parceladas recebem identificador de série (`grupo_parcela` UUID) com ajuste exato de centavos na primeira parcela, exclusão por escopo (parcela única, esta e próximas, ou toda a compra) e antecipação de parcelas futuras com desconto calculado em `Decimal`.
- **Importação de faturas CSV:** leitura de arquivos exportados por bancos com detecção de delimitador e codificação, identificação de lançamentos duplicados e sugestão de categoria com base no histórico da conta.
- **Rateio de despesas e cobrança via WhatsApp:** separação entre gastos do titular e de terceiros, registro de abatimentos parciais e geração de resumo formatado em BRL com datas, vencimento da fatura e fechamento aritmético.
- **Indicadores contábeis:** saldo líquido a pagar, acompanhamento da meta mensal, projeção separando despesas fixas de variáveis, proporção 50-30-20, simulador de compras parceladas e histórico de 6 meses.
- **Segurança e LGPD:** senhas com Argon2id, verificação obrigatória de e-mail, redefinição de senha com token de 30 minutos e revogação de sessões ativas, isolamento multi-tenant com Row-Level Security (PostgreSQL), proteção contra Open Redirect e CSV Formula Injection, portabilidade em JSON/CSV e exclusão definitiva de conta mediante senha.

---

## Stack tecnológica

| Camada | Tecnologias |
| :--- | :--- |
| **Back-end** | Python 3.12, Django 6.1 |
| **Banco de dados** | PostgreSQL (Neon com RLS em produção) e SQLite em desenvolvimento e testes |
| **Front-end** | HTML5, CSS3, JavaScript, Bootstrap 5.3 (tema claro/escuro nativo), Chart.js, PWA |
| **E-mail transacional** | Resend API |
| **Infraestrutura e CI** | Render (Gunicorn + WhiteNoise), Cloudflare (DNS, WAF, SSL Full Strict), GitHub Actions |

---

## Estrutura do projeto

```text
finpro/
├── .github/
│   └── workflows/
│       └── ci.yml                # Pipeline de CI (check, collectstatic e 23 testes)
├── core/                         # Configurações Django, WSGI/ASGI e URLs raiz
├── gestao/
│   ├── management/commands/      # Comandos de gerenciamento (ex.: popular_cartoes)
│   ├── migrations/               # Migrações de schema e políticas RLS
│   ├── services/                 # Regras de negócio desacopladas das views HTTP
│   │   ├── cobranca.py           # Formatação BRL e resumo de cobrança para WhatsApp
│   │   ├── financeiro.py         # Competência de fatura, cartões e indicadores
│   │   ├── parcelamentos.py      # Séries parceladas (UUID e legado) e datas de fatura
│   │   ├── parsers.py            # Sanitização, parse Decimal e lançamento rápido
│   │   └── seguranca.py          # Rate limiting, tokens, sessões e envio de e-mail
│   ├── views/                    # Controladores HTTP separados por contexto
│   │   ├── auth.py               # Login, registro, verificação de e-mail e senha
│   │   ├── dashboard.py          # Painel principal e processamento de formulários
│   │   ├── lgpd.py               # Exportação CSV/JSON, limpeza e exclusão de conta
│   │   ├── parcelas.py           # Exclusão por escopo, antecipação e cartões
│   │   └── public.py             # Healthcheck, SEO e páginas legais
│   ├── static/
│   │   ├── css/dashboard.css     # Estilos do painel principal
│   │   ├── js/dashboard.js       # Interações, filtros, modais e gráficos
│   │   ├── icone.png
│   │   └── manifest.json
│   ├── templates/gestao/         # Templates HTML (base de auth, painel e revisão)
│   ├── admin.py
│   ├── backends.py               # Backend de e-mail para Resend API
│   ├── emails.py                 # Templates HTML e texto de e-mails transacionais
│   ├── forms.py
│   ├── middleware.py             # Contexto RLS por conta e headers anti-cache
│   ├── models.py
│   ├── tests.py                  # Suíte com 23 testes automatizados
│   ├── tutorial_data.py          # Guia de primeiro acesso e changelog versionado
│   └── urls.py
├── build.sh
├── manage.py
├── requirements.txt
└── .env.example
```

---

## Como executar localmente

1. Clone o repositório e crie o ambiente virtual:

```bash
git clone https://github.com/EduardoRosaSilva/finpro.git
cd finpro
python -m venv venv
```

2. Ative o ambiente virtual e instale as dependências:

```bash
# Windows (PowerShell)
.\venv\Scripts\Activate.ps1

# Linux / macOS
source venv/bin/activate

pip install -r requirements.txt
```

3. Crie o arquivo `.env` a partir de `.env.example`:

```bash
cp .env.example .env
```

> Sem `DATABASE_URL` e `RESEND_API_KEY`, o projeto roda localmente com SQLite (`db.sqlite3`) e imprime os links de confirmação e recuperação de senha no terminal.

4. Aplique as migrações e inicie o servidor:

```bash
python manage.py migrate
python manage.py runserver
```

Acesse `http://127.0.0.1:8000` no navegador.

---

## Testes automatizados

```bash
python manage.py check
python manage.py test gestao -v 2
```

A suíte executa **23 testes** cobrindo regras contábeis, parcelamentos em `Decimal`, ciclo de cartões, importação CSV, isolamento entre contas, rate limiting, fluxos de autenticação, cobrança WhatsApp e LGPD.

---

## Autor

**Eduardo Henrique Rosa Silva** — Engenharia de Computação (UEMG)

- **LinkedIn:** [linkedin.com/in/eduardo-henrique-rosa](https://www.linkedin.com/in/eduardo-henrique-rosa)
- **E-mail:** eduardoohenrique668@outlook.com
