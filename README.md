# FinPro

Aplicacao web (PWA) de gestao financeira pessoal para controle de orcamento mensal, conciliacao de faturas de cartao de credito em CSV, gestao de compras parceladas e rateio de despesas com terceiros.

Producao: [https://finpro.app.br](https://finpro.app.br)

## Funcionalidades

- **Competencia por ciclo do cartao:** compras a partir do dia de fechamento sao alocadas automaticamente na fatura do mes seguinte. Na abertura do painel sem filtros, a competencia inicial acompanha o fechamento e o vencimento dos cartoes ativos, mantendo faturas fechadas pendentes em destaque ate a quitacao.
- **Parcelamentos e antecipacao:** compras parceladas recebem identificador de serie (`grupo\_parcela` UUID) com ajuste exato de centavos na primeira parcela, exclusao por escopo (parcela unica, esta e proximas, ou toda a compra) e antecipacao de parcelas futuras com desconto calculado em `Decimal`.
- **Importacao de faturas CSV:** leitura de arquivos exportados por bancos com deteccao de delimitador e codificacao, identificacao de lancamentos duplicados e sugestao de categoria com base no historico da conta.
- **Rateio de despesas e cobranca via WhatsApp:** separacao entre gastos do titular e de terceiros, registro de abatimentos parciais e geracao de resumo formatado em BRL com datas, vencimento da fatura e fechamento aritmetico.
- **Indicadores contabeis:** saldo liquido a pagar, acompanhamento da meta mensal, projecao separando despesas fixas de variaveis, proporcao 50-30-20, simulador de compras parceladas e historico de 6 meses.
- **Seguranca e LGPD:** senhas com Argon2id, verificacao obrigatoria de e-mail, redefinicao de senha com token de 30 minutos e revogacao de sessoes ativas, isolamento multi-tenant com Row-Level Security (PostgreSQL), protecao contra Open Redirect e CSV Formula Injection, portabilidade em JSON/CSV e exclusao definitiva de conta mediante senha.

## Stack

- **Backend:** Python 3.12, Django 6.1
- **Banco de dados:** PostgreSQL (Neon com RLS em producao) e SQLite em desenvolvimento e testes
- **Frontend:** HTML5, CSS3, Bootstrap 5.3 (tema claro/escuro nativo), Chart.js, PWA
- **E-mail transacional:** Resend API
- **Infraestrutura:** Render (Gunicorn + WhiteNoise) e Cloudflare (DNS, WAF, SSL Full Strict)

## Estrutura do projeto

```text

finpro/

├── core/                         # Configuracoes Django, WSGI/ASGI e URLs raiz

├── gestao/

│   ├── management/commands/      # Comandos de gerenciamento (ex.: popular\_cartoes)

│   ├── migrations/               # Migracoes de schema e politicas RLS

│   ├── services/                 # Regras de negocio desacopladas das views HTTP

│   │   ├── cobranca.py           # Formatacao BRL e resumo de cobranca para WhatsApp

│   │   ├── financeiro.py         # Competencia de fatura, cartoes e indicadores

│   │   ├── parcelamentos.py      # Series parceladas (UUID e legado) e datas de fatura

│   │   ├── parsers.py            # Sanitizacao, parse Decimal e lancamento rapido

│   │   └── seguranca.py          # Rate limiting, tokens, sessoes e envio de e-mail

│   ├── views/                    # Controladores HTTP separados por contexto

│   │   ├── auth.py               # Login, registro, verificacao de e-mail e senha

│   │   ├── dashboard.py          # Painel principal e processamento de formularios

│   │   ├── lgpd.py               # Exportacao CSV/JSON, limpeza e exclusao de conta

│   │   ├── parcelas.py           # Exclusao por escopo, antecipacao e cartoes

│   │   └── public.py             # Healthcheck, SEO e paginas legais

│   ├── static/

│   │   ├── css/dashboard.css     # Estilos do painel principal

│   │   ├── js/dashboard.js       # Interacoes, filtros, modais e graficos

│   │   ├── icone.png

│   │   └── manifest.json

│   ├── templates/gestao/         # Templates HTML (base de auth, painel e revisao)

│   ├── admin.py

│   ├── backends.py               # Backend de e-mail para Resend API

│   ├── emails.py                 # Templates HTML e texto de e-mails transacionais

│   ├── forms.py

│   ├── middleware.py             # Contexto RLS por conta e headers anti-cache

│   ├── models.py

│   ├── tests.py                  # Suite com 23 testes automatizados

│   ├── tutorial\_data.py          # Guia de primeiro acesso e changelog versionado

│   └── urls.py

├── build.sh

├── manage.py

└── requirements.txt

```

## Como executar localmente

1. Clone o repositorio e crie o ambiente virtual:

```bash

git clone <url-do-repositorio>

cd finpro

python -m venv venv

```

2. Ative o ambiente virtual e instale as dependencias:

```bash

\# Windows (PowerShell)

.\\venv\\Scripts\\Activate.ps1



\# Linux / macOS

source venv/bin/activate



pip install -r requirements.txt

```

3. Crie o arquivo `.env` a partir de `.env.example`:

```bash

cp .env.example .env

```

Sem `DATABASE\_URL` e `RESEND\_API\_KEY`, o projeto roda localmente com SQLite (`db.sqlite3`) e imprime os links de confirmacao e recuperacao de senha no terminal.

4. Aplique as migracoes e inicie o servidor:

```bash

python manage.py migrate

python manage.py runserver

```

## Testes

```bash

python manage.py check

python manage.py test gestao -v 2

```

A suite executa 23 testes cobrindo regras contabeis, parcelamentos, ciclo de cartoes, importacao CSV, isolamento entre contas, rate limiting, fluxos de autenticacao, cobranca WhatsApp e LGPD.

## Autor

Desenvolvido por **Eduardo Henrique Rosa Silva** — Engenharia da Computacao (UEMG).
