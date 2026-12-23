from datetime import date
from decimal import Decimal
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, Client
from django.urls import reverse
from django.contrib.auth.models import User
from django.core.cache import cache
from .models import Pessoa, Cartao, Transacao, MetaMensal


class FinProSystemTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = Client()

    def test_1_registro_cria_titular_e_permite_relogin_case_insensitive(self):
        from .views import gerar_token_confirmacao_email

        res = self.client.post(reverse('registro'), {
            'username': '  EduardoRosa ',
            'email': 'eduardo@finpro.app.br',
            'password1': 'FinPro@2026Seguro',
            'password2': 'FinPro@2026Seguro',
        })
        self.assertEqual(res.status_code, 302)
        self.assertEqual(res.url, reverse('login'))
        self.assertNotIn('_auth_user_id', self.client.session)

        user = User.objects.filter(username='eduardorosa').first()
        self.assertIsNotNone(user)

        titular = Pessoa.objects.filter(conta='eduardorosa', is_titular=True).first()
        self.assertIsNotNone(titular)

        token = gerar_token_confirmacao_email(user, user.email)
        self.client.get(reverse('confirmar_email', args=[token]))

        novo_client = Client()
        res_login = novo_client.post(reverse('login'), {
            'username': 'EDUARDOROSA ',
            'password': 'FinPro@2026Seguro',
        })
        self.assertEqual(res_login.status_code, 302)
        self.assertEqual(res_login.url, reverse('dashboard'))

    def test_2_persistencia_de_dados_apos_logout_e_novo_login(self):
        from .views import gerar_token_confirmacao_email

        self.client.post(reverse('registro'), {
            'username': 'teste_persistencia',
            'email': 'persistencia@finpro.app.br',
            'password1': 'SenhaForte@2026',
            'password2': 'SenhaForte@2026',
        })
        user = User.objects.get(username='teste_persistencia')
        token = gerar_token_confirmacao_email(user, user.email)
        self.client.get(reverse('confirmar_email', args=[token]))

        self.client.post(reverse('login'), {
            'username': 'teste_persistencia',
            'password': 'SenhaForte@2026',
        })

        titular = Pessoa.objects.get(conta='teste_persistencia', is_titular=True)
        hoje = date.today()

        self.client.post(reverse('dashboard'), {
            'form_type': 'atualizar_meta',
            'valor_meta': '3500,00'
        })
        self.client.post(reverse('dashboard'), {
            'form_type': 'nova_transacao',
            'descricao': 'Supermercado Mensal',
            'valor': '450,75',
            'data': hoje.strftime('%Y-%m-%d'),
            'categoria': 'Mercado',
            'tipo': 'DESPESA',
            'dono_id': titular.id,
            'parcelas': '1'
        })

        self.client.logout()
        sessao_dia_seguinte = Client()
        sessao_dia_seguinte.post(reverse('login'), {
            'username': 'teste_persistencia',
            'password': 'SenhaForte@2026',
        })

        res_dash = sessao_dia_seguinte.get(f"/?mes={hoje.month}&ano={hoje.year}")
        self.assertEqual(res_dash.status_code, 200)
        self.assertContains(res_dash, 'Supermercado Mensal')
        self.assertEqual(float(res_dash.context['meus_gastos']), 450.75)
        self.assertEqual(float(res_dash.context['valor_meta']), 3500.0)

    def test_3_divisao_de_despesa_com_amigos_e_cobranca_whatsapp(self):
        user = User.objects.create_user(username='lider', password='123')
        self.client.force_login(user)
        titular = Pessoa.objects.create(nome='Lider', conta='lider', is_titular=True)
        amigo = Pessoa.objects.create(nome='Henrique', telefone='34999999999', conta='lider', is_titular=False)

        hoje = date.today()
        self.client.post(reverse('dashboard'), {
            'form_type': 'nova_transacao',
            'descricao': 'Churrasco',
            'valor': '200,00',
            'data': hoje.strftime('%Y-%m-%d'),
            'categoria': 'Alimentação',
            'tipo': 'DESPESA',
            'dono_id': titular.id,
            'parcelas': '1',
            'dono_id_extra': [str(amigo.id)],
            'valor_extra': ['80,00']
        })

        res = self.client.get(f"/?mes={hoje.month}&ano={hoje.year}")
        self.assertEqual(float(res.context['meus_gastos']), 120.00)
        self.assertEqual(len(res.context['dividas_detalhadas']), 1)
        self.assertEqual(float(res.context['dividas_detalhadas'][0]['saldo']), 80.00)

    def test_4_isolamento_total_entre_contas(self):
        u1 = User.objects.create_user(username='usuario1', password='123')
        u2 = User.objects.create_user(username='usuario2', password='123')
        p1 = Pessoa.objects.create(nome='U1', conta='usuario1', is_titular=True)
        t1 = Transacao.objects.create(
            descricao='Segredo U1', valor=999, data=date.today(),
            tipo='DESPESA', dono=p1, conta='usuario1'
        )

        self.client.force_login(u2)
        res = self.client.get(reverse('dashboard'))
        self.assertNotContains(res, 'Segredo U1')

        res_del = self.client.post(reverse('excluir_transacao', args=[t1.id]))
        self.assertEqual(res_del.status_code, 404)

    def test_5_importacao_fatura_csv_e_virada_de_fechamento_cartao(self):
        u = User.objects.create_user(username='importador', password='123')
        self.client.force_login(u)
        titular = Pessoa.objects.create(nome='Importador', conta='importador', is_titular=True)

        csv_conteudo = (
            "Data;Descrição;Valor\n"
            "10/10/2026;Uber Viagem;29,90\n"
            "28/10/2026;Supermercado Mart Minas;310,00\n"
            "29/10/2026;Pagamento recebido;-500,00\n"
        ).encode('latin-1')

        arquivo = SimpleUploadedFile("fatura_outubro.csv", csv_conteudo, content_type="text/csv")
        res_upload = self.client.post(reverse('dashboard'), {
            'form_type': 'upload_fatura',
            'arquivo_csv': arquivo,
        })
        self.assertEqual(res_upload.status_code, 200)
        itens_lidos = res_upload.context['transacoes_fatura']
        self.assertEqual(len(itens_lidos), 2)

        res_salvar = self.client.post(reverse('dashboard'), {
            'form_type': 'salvar_fatura_lote',
            'cartao_lote': 'NOVO_CARTAO',
            'novo_cartao_lote_nome': 'Nubank',
            'novo_cartao_fechamento': '25',
            'novo_cartao_vencimento': '5',
            'importar_chk': ['0', '1'],
            'desc_0': 'Uber Viagem', 'valor_0': '29,90', 'data_0': '2026-10-10', 'dono_0': titular.id, 'cat_0': 'Transporte',
            'desc_1': 'Supermercado Mart Minas', 'valor_1': '310,00', 'data_1': '2026-10-28', 'dono_1': titular.id, 'cat_1': 'Mercado',
        })
        self.assertEqual(res_salvar.status_code, 302)

        res_out = self.client.get('/?mes=10&ano=2026')
        self.assertContains(res_out, 'Uber Viagem')

        res_nov = self.client.get('/?mes=11&ano=2026')
        self.assertContains(res_nov, 'Supermercado Mart Minas')

    def test_6_protecao_csrf_require_post_e_lgpd_com_senha(self):
        u = User.objects.create_user(username='titular_lgpd', password='MinhaSenhaForte!2026')
        self.client.force_login(u)
        p = Pessoa.objects.create(nome='Titular', conta='titular_lgpd', is_titular=True)
        t1 = Transacao.objects.create(descricao='Item 1', valor=50, data=date.today(), tipo='DESPESA', dono=p, conta='titular_lgpd')
        Transacao.objects.create(descricao='Item 2', valor=80, data=date.today(), tipo='DESPESA', dono=p, conta='titular_lgpd')

        res_get = self.client.get(reverse('excluir_transacao', args=[t1.id]))
        self.assertEqual(res_get.status_code, 405)
        self.assertEqual(Transacao.objects.filter(conta='titular_lgpd').count(), 2)

        res_logout_get = self.client.get(reverse('logout'))
        self.assertEqual(res_logout_get.status_code, 405)

        self.client.post(reverse('excluir_transacao', args=[t1.id]))
        self.assertEqual(Transacao.objects.filter(conta='titular_lgpd').count(), 1)

        self.client.post(reverse('excluir_conta_lgpd'), {'senha_confirmacao': 'EXCLUIR'})
        self.assertTrue(User.objects.filter(username='titular_lgpd').exists())

        res_del_ok = self.client.post(reverse('excluir_conta_lgpd'), {'senha_confirmacao': 'MinhaSenhaForte!2026'})
        self.assertEqual(res_del_ok.status_code, 302)
        self.assertFalse(User.objects.filter(username='titular_lgpd').exists())

    def test_7_lancamento_inteligente_nlp_e_health_check(self):
        res_health = self.client.get(reverse('health_check'))
        self.assertEqual(res_health.status_code, 200)

        u = User.objects.create_user(username='ia_user', password='123')
        self.client.force_login(u)
        Pessoa.objects.create(nome='IA User', conta='ia_user', is_titular=True)
        Cartao.objects.create(nome='Nubank', dia_fechamento=28, dia_vencimento=5, conta='ia_user')

        res = self.client.post(reverse('dashboard'), {
            'form_type': 'lancamento_inteligente',
            'comando_ia': 'Uber Viagem 34,90 Nubank',
        })
        self.assertEqual(res.status_code, 302)
        t = Transacao.objects.filter(conta='ia_user').first()
        self.assertIsNotNone(t)
        self.assertEqual(float(t.valor), 34.90)
        self.assertEqual(t.categoria, 'Transporte')

    def test_8_regra_contabil_parcelamento_sem_perda_de_centavos(self):
        u = User.objects.create_user(username='contabil', password='123')
        self.client.force_login(u)
        Pessoa.objects.create(nome='Contabil', conta='contabil', is_titular=True)

        self.client.post(reverse('dashboard'), {
            'form_type': 'lancamento_inteligente',
            'comando_ia': 'Tenis Corrida 100,00 3x',
        })
        parcelas = list(Transacao.objects.filter(conta='contabil').order_by('data'))
        self.assertEqual(len(parcelas), 3)
        soma_exata = sum((p.valor for p in parcelas), Decimal('0.00'))
        self.assertEqual(soma_exata, Decimal('100.00'))
        self.assertEqual(parcelas[0].valor, Decimal('33.34'))
        self.assertEqual(parcelas[1].valor, Decimal('33.33'))
        self.assertEqual(parcelas[2].valor, Decimal('33.33'))

    def test_9_rate_limiting_anti_spoofing_bloqueia_forca_bruta_no_login(self):
        User.objects.create_user(username='alvo', password='SenhaCorreta!123')
        for i in range(6):
            self.client.post(
                reverse('login'),
                {'username': 'alvo', 'password': 'errada'},
                HTTP_X_FORWARDED_FOR=f"10.0.0.{i}, 200.100.50.25"
            )

        res_bloq = self.client.post(
            reverse('login'),
            {'username': 'alvo', 'password': 'SenhaCorreta!123'},
            HTTP_X_FORWARDED_FOR="192.168.1.99, 200.100.50.25"
        )
        self.assertEqual(res_bloq.status_code, 429)

    def test_10_validacao_inputs_negativos_seo_e_paginas_legais(self):
        u = User.objects.create_user(username='validador', password='123')
        self.client.force_login(u)
        titular = Pessoa.objects.create(nome='Validador', conta='validador', is_titular=True)

        self.client.post(reverse('dashboard'), {
            'form_type': 'nova_transacao',
            'descricao': 'Fraude Negativa',
            'valor': '-500,00',
            'data': date.today().strftime('%Y-%m-%d'),
            'dono_id': titular.id,
            'parcelas': 'abc'
        })
        self.assertEqual(Transacao.objects.filter(conta='validador').count(), 0)

        res_robots = self.client.get(reverse('robots_txt'))
        self.assertEqual(res_robots.status_code, 200)
        from core.urls import ADMIN_URL_PATH
        self.assertNotIn(ADMIN_URL_PATH, res_robots.content.decode('utf-8'))

        res_sitemap = self.client.get(reverse('sitemap_xml'))
        self.assertEqual(res_sitemap.status_code, 200)

        res_priv = self.client.get(reverse('politica_privacidade'))
        self.assertEqual(res_priv.status_code, 200)

        res_termos = self.client.get(reverse('termos_uso'))
        self.assertEqual(res_termos.status_code, 200)

    def test_11_fluxo_conta_antiga_email_confirmacao_e_redefinicao_senha(self):
        from django.contrib.auth.tokens import default_token_generator
        from django.utils.encoding import force_bytes
        from django.utils.http import urlsafe_base64_encode
        from .views import gerar_token_confirmacao_email, is_email_confirmado

        u_antigo = User.objects.create_user(username='cliente_antigo', password='SenhaAntiga!123')
        p_antigo = Pessoa.objects.create(nome='Cliente Antigo', conta='cliente_antigo', is_titular=True)
        Transacao.objects.create(
            descricao='Compra Antiga Preservada', valor=250, data=date.today(),
            tipo='DESPESA', dono=p_antigo, conta='cliente_antigo'
        )

        self.client.force_login(u_antigo)
        res_dash = self.client.get(reverse('dashboard'))
        self.assertContains(res_dash, 'Compra Antiga Preservada')
        self.assertContains(res_dash, 'Cadastre seu e-mail para proteger sua conta')

        self.client.post(reverse('vincular_email'), {'email': 'antigo@finpro.com'})
        u_antigo.refresh_from_db()
        self.assertEqual(u_antigo.email, 'antigo@finpro.com')
        self.assertFalse(is_email_confirmado(u_antigo))

        token_conf = gerar_token_confirmacao_email(u_antigo, 'antigo@finpro.com')
        self.client.get(reverse('confirmar_email', args=[token_conf]))
        u_antigo.refresh_from_db()
        self.assertTrue(is_email_confirmado(u_antigo))

        self.client.logout()
        res_login_email = self.client.post(reverse('login'), {
            'username': 'ANTIGO@FINPRO.COM',
            'password': 'SenhaAntiga!123'
        })
        self.assertEqual(res_login_email.status_code, 302)
        res_dash_pos = self.client.get(reverse('dashboard'))
        self.assertContains(res_dash_pos, 'Compra Antiga Preservada')

        self.client.logout()
        self.client.post(reverse('recuperar_senha'), {'email': 'antigo@finpro.com'})
        u_antigo.refresh_from_db()
        uidb64 = urlsafe_base64_encode(force_bytes(u_antigo.pk))
        token_reset = default_token_generator.make_token(u_antigo)

        res_reset = self.client.post(
            reverse('redefinir_senha_confirmar', kwargs={'uidb64': uidb64, 'token': token_reset}),
            {'new_password1': 'NovaSenhaForte@2026', 'new_password2': 'NovaSenhaForte@2026'}
        )
        self.assertEqual(res_reset.status_code, 302)
        self.assertEqual(res_reset.url, reverse('login'))

        res_login_nova = self.client.post(reverse('login'), {
            'username': 'antigo@finpro.com',
            'password': 'NovaSenhaForte@2026'
        })
        self.assertEqual(res_login_nova.status_code, 302)
        self.assertEqual(res_login_nova.url, reverse('dashboard'))

    def test_12_abatimento_divida_vinculada_e_avulsa_e_datas_cartao(self):
        u = User.objects.create_user(username='pagador', password='123')
        self.client.force_login(u)
        titular = Pessoa.objects.create(nome='Pagador', conta='pagador', is_titular=True)
        cartao = Cartao.objects.create(nome='Inter', dia_fechamento=25, dia_vencimento=5, conta='pagador')

        hoje = date(2026, 10, 10)
        d1 = Transacao.objects.create(
            descricao='Notebook', valor=Decimal('500.00'), data=hoje,
            tipo='DESPESA', dono=titular, cartao=cartao, conta='pagador'
        )
        Transacao.objects.create(
            descricao='Internet', valor=Decimal('300.00'), data=hoje,
            tipo='DESPESA', dono=titular, conta='pagador'
        )

        res1 = self.client.get('/?mes=10&ano=2026')
        self.assertEqual(float(res1.context['meus_gastos']), 800.00)

        self.client.post('/?mes=10&ano=2026', {
            'form_type': 'registrar_pagamento',
            'divida_id': str(d1.id),
            'valor': '200,00',
            'dono_id': str(titular.id),
        })
        res2 = self.client.get('/?mes=10&ano=2026')
        self.assertEqual(float(res2.context['meus_gastos']), 600.00)
        self.assertEqual(float(res2.context['resumo_cartoes'][0]['total_fatura']), 300.00)

        self.client.post('/?mes=10&ano=2026', {
            'form_type': 'registrar_pagamento',
            'divida_id': '',
            'valor': '150,00',
            'data': '2026-10-15',
            'dono_id': str(titular.id),
        })
        res3 = self.client.get('/?mes=10&ano=2026')
        self.assertEqual(float(res3.context['meus_gastos']), 450.00)
        self.assertEqual(float(res3.context['meus_pagamentos']), 350.00)

    def test_13_bloqueia_login_sem_email_verificado_e_permite_reenvio(self):
        from .views import gerar_token_confirmacao_email, is_email_confirmado

        # 1. Registro sem e-mail deve ser recusado
        res_sem_email = self.client.post(reverse('registro'), {
            'username': 'sem_email',
            'password1': 'SenhaForte@2026',
            'password2': 'SenhaForte@2026',
        })
        self.assertEqual(res_sem_email.status_code, 200)
        self.assertFalse(User.objects.filter(username='sem_email').exists())

        # 2. Registro com e-mail envia link e não autentica automaticamente
        mail.outbox.clear()
        res_reg = self.client.post(reverse('registro'), {
            'username': 'pendente_user',
            'email': 'pendente@finpro.app.br',
            'password1': 'SenhaForte@2026',
            'password2': 'SenhaForte@2026',
        })
        self.assertEqual(res_reg.status_code, 302)
        self.assertEqual(res_reg.url, reverse('login'))
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertEqual(len(mail.outbox), 1)

        user = User.objects.get(username='pendente_user')
        self.assertFalse(is_email_confirmado(user))

        # 3. Tentativa de login antes da confirmação é bloqueada
        novo_client = Client()
        res_bloq = novo_client.post(reverse('login'), {
            'username': 'pendente@finpro.app.br',
            'password': 'SenhaForte@2026',
        })
        self.assertEqual(res_bloq.status_code, 302)
        self.assertEqual(res_bloq.url, reverse('login'))
        self.assertNotIn('_auth_user_id', novo_client.session)

        # 4. Reenvio público dispara um novo e-mail
        res_reenvio = novo_client.post(reverse('reenviar_confirmacao_publica'))
        self.assertEqual(res_reenvio.status_code, 302)
        self.assertEqual(len(mail.outbox), 2)

        # 5. Após confirmar pelo link, o login é liberado normalmente
        token = gerar_token_confirmacao_email(user, user.email)
        novo_client.get(reverse('confirmar_email', args=[token]))
        user.refresh_from_db()
        self.assertTrue(is_email_confirmado(user))

        res_ok = novo_client.post(reverse('login'), {
            'username': 'pendente@finpro.app.br',
            'password': 'SenhaForte@2026',
        })
        self.assertEqual(res_ok.status_code, 302)
        self.assertEqual(res_ok.url, reverse('dashboard'))

    def test_14_emails_profissionais_distintos_e_redefinicao_encerra_sessoes(self):
        from django.contrib.auth.tokens import default_token_generator
        from django.utils.encoding import force_bytes
        from django.utils.http import urlsafe_base64_encode
        from .views import marcar_email_como_confirmado

        # 1. Cadastro envia e-mail HTML de confirmação
        mail.outbox.clear()
        self.client.post(reverse('registro'), {
            'username': 'executivo',
            'email': 'executivo@finpro.app.br',
            'password1': 'SenhaInicial@2026',
            'password2': 'SenhaInicial@2026',
        })
        self.assertEqual(len(mail.outbox), 1)
        email_conf = mail.outbox[0]
        self.assertIn('Confirme seu e-mail', email_conf.subject)
        self.assertIn('/confirmar-email/', email_conf.body)
        self.assertEqual(len(email_conf.alternatives), 1)
        self.assertEqual(email_conf.alternatives[0][1], 'text/html')

        user = User.objects.get(username='executivo')
        marcar_email_como_confirmado(user, user.email)

        # 2. Dispositivo A mantém sessão autenticada ativa
        dispositivo_a = Client()
        dispositivo_a.post(reverse('login'), {
            'username': 'executivo@finpro.app.br',
            'password': 'SenhaInicial@2026',
        })
        self.assertEqual(dispositivo_a.get(reverse('dashboard')).status_code, 200)

        # 3. Tentar recuperar usando apenas username não dispara e-mail
        mail.outbox.clear()
        res_user_bloq = self.client.post(reverse('recuperar_senha'), {'email': 'executivo'})
        self.assertEqual(res_user_bloq.status_code, 200)
        self.assertEqual(len(mail.outbox), 0)

        # Solicitação com o e-mail vinculado envia e-mail distinto (HTML + link /redefinir-senha/)
        self.client.post(reverse('recuperar_senha'), {'email': 'executivo@finpro.app.br'})
        self.assertEqual(len(mail.outbox), 1)
        email_reset = mail.outbox[0]
        self.assertIn('redefinição de senha', email_reset.subject.lower())
        self.assertIn('/redefinir-senha/', email_reset.body)
        self.assertEqual(len(email_reset.alternatives), 1)

        # 4. Concluir redefinição encerra sessão do Dispositivo A e envia alerta de segurança
        user.refresh_from_db()
        uidb64 = urlsafe_base64_encode(force_bytes(user.pk))
        token_reset = default_token_generator.make_token(user)

        mail.outbox.clear()
        res_get = self.client.get(reverse('redefinir_senha_confirmar', kwargs={'uidb64': uidb64, 'token': token_reset}))
        self.assertEqual(res_get['Referrer-Policy'], 'same-origin')

        res_post = self.client.post(
            reverse('redefinir_senha_confirmar', kwargs={'uidb64': uidb64, 'token': token_reset}),
            {'new_password1': 'NovaSenhaUltra@2026', 'new_password2': 'NovaSenhaUltra@2026'}
        )
        self.assertEqual(res_post.status_code, 302)
        self.assertEqual(res_post.url, reverse('login'))

        # Sessão do Dispositivo A foi derrubada (redireciona para /login/)
        self.assertEqual(dispositivo_a.get(reverse('dashboard')).status_code, 302)

        # E-mail de alerta de senha alterada foi disparado
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('senha foi alterada', mail.outbox[0].subject.lower())
        self.assertEqual(len(mail.outbox[0].alternatives), 1)

    def test_15_logout_invalida_sessao_e_bloqueia_cache_do_navegador(self):
        user = User.objects.create_user(username='usuario_cache', password='SenhaForte@2026')
        self.client.force_login(user)

        res_dash = self.client.get(reverse('dashboard'))
        self.assertEqual(res_dash.status_code, 200)
        cache_control = res_dash.get('Cache-Control', '').lower()
        self.assertIn('no-store', cache_control)
        self.assertIn('no-cache', cache_control)
        self.assertIn('private', cache_control)
        self.assertEqual(res_dash.get('Pragma'), 'no-cache')
        self.assertEqual(res_dash.get('Expires'), '0')

        res_logout = self.client.post(reverse('logout'))
        self.assertEqual(res_logout.status_code, 302)
        self.assertEqual(res_logout.url, reverse('login'))

        res_pos_logout = self.client.get(reverse('dashboard'))
        self.assertEqual(res_pos_logout.status_code, 302)
        self.assertTrue(res_pos_logout.url.startswith(reverse('login')))

    def test_16_competencia_inicial_respeita_ciclo_fechamento_e_pagamento(self):
        from unittest.mock import patch
        from .views import determinar_competencia_inicial

        u = User.objects.create_user(username='ciclo_user', password='SenhaForte@2026')
        titular = Pessoa.objects.create(nome='Ciclo', conta='ciclo_user', is_titular=True)

        # 1. Sem cartões -> mês-calendário atual
        m, a, motivo = determinar_competencia_inicial('ciclo_user', [], hoje=date(2026, 12, 22))
        self.assertEqual((m, a, motivo), (12, 2026, 'calendario'))

        nubank = Cartao.objects.create(nome='Nubank', dia_fechamento=9, dia_vencimento=16, conta='ciclo_user')

        # 2. Antes do fechamento (05/12 < 09/12) -> mês-calendário atual
        m, a, motivo = determinar_competencia_inicial('ciclo_user', [nubank], hoje=date(2026, 12, 5))
        self.assertEqual((m, a, motivo), (12, 2026, 'calendario'))

        # Compra em 02/12 entra na fatura 12/2026 (vence 16/12)
        d_dez = Transacao.objects.create(
            descricao='Supermercado Dezembro', valor=Decimal('400.00'), data=date(2026, 12, 2),
            tipo='DESPESA', dono=titular, cartao=nubank, conta='ciclo_user'
        )

        # 3. Fechou (12/12 >= 09/12), ainda não venceu (12/12 <= 16/12) e tem saldo em aberto -> mantém 12/2026
        m, a, motivo = determinar_competencia_inicial('ciclo_user', [nubank], hoje=date(2026, 12, 12))
        self.assertEqual((m, a, motivo), (12, 2026, 'fatura_pendente'))

        # 4. Já passou do vencimento (22/12 > 16/12) -> avança automaticamente para 01/2027
        m, a, motivo = determinar_competencia_inicial('ciclo_user', [nubank], hoje=date(2026, 12, 22))
        self.assertEqual((m, a, motivo), (1, 2027, 'ciclo_aberto'))

        # 5. Cartão secundário inativo (sem uso há mais de 90 dias) não bloqueia a virada do Nubank
        inter_parado = Cartao.objects.create(nome='Inter Parado', dia_fechamento=28, dia_vencimento=5, conta='ciclo_user')
        m, a, motivo = determinar_competencia_inicial('ciclo_user', [nubank, inter_parado], hoje=date(2026, 12, 22))
        self.assertEqual((m, a, motivo), (1, 2027, 'ciclo_aberto'))

        # 6. Se a fatura de 12/2026 for quitada antes do vencimento (12/12), já avança para 01/2027
        Transacao.objects.create(
            descricao=f'Pagamento (Ref: {d_dez.descricao}) [REF:{d_dez.id}]',
            valor=Decimal('400.00'), data=date(2026, 12, 2),
            tipo='PAGAMENTO', dono=titular, cartao=nubank, conta='ciclo_user'
        )
        m, a, motivo = determinar_competencia_inicial('ciclo_user', [nubank, inter_parado], hoje=date(2026, 12, 12))
        self.assertEqual((m, a, motivo), (1, 2027, 'ciclo_aberto'))

        # 7. Integração real no GET '/' vs. navegação manual '/?mes=12&ano=2026'
        self.client.force_login(u)
        with patch('gestao.views.timezone.localdate', return_value=date(2026, 12, 22)):
            res_auto = self.client.get(reverse('dashboard'))
            self.assertEqual(res_auto.status_code, 200)
            self.assertEqual(res_auto.context['mes_atual'], 1)
            self.assertEqual(res_auto.context['ano_atual'], 2027)
            self.assertEqual(res_auto.context['motivo_competencia'], 'ciclo_aberto')
            self.assertContains(res_auto, 'Fatura aberta')

            res_manual = self.client.get('/?mes=12&ano=2026')
            self.assertEqual(res_manual.status_code, 200)
            self.assertEqual(res_manual.context['mes_atual'], 12)
            self.assertFalse(res_manual.context['competencia_eh_padrao'])
            self.assertContains(res_manual, 'Voltar ao ciclo atual')

    def test_17_exclusao_compra_parcelada_por_escopo_unica_futuras_todas(self):
        u = User.objects.create_user(username='parc_del', password='SenhaForte@2026')
        u_outro = User.objects.create_user(username='intruso_parc', password='SenhaForte@2026')
        self.client.force_login(u)
        titular = Pessoa.objects.create(nome='Titular', conta='parc_del', is_titular=True)
        amigo = Pessoa.objects.create(nome='Amigo', conta='parc_del', is_titular=False)

        # 1. Cria compra parcelada em 4x dividida com amigo (grupos separados por dono)
        self.client.post(reverse('dashboard'), {
            'form_type': 'nova_transacao',
            'descricao': 'Celular Novo',
            'valor': '800,00',
            'data': '2026-08-10',
            'categoria': 'Compras',
            'tipo': 'DESPESA',
            'dono_id': titular.id,
            'parcelas': '4',
            'dono_id_extra': [str(amigo.id)],
            'valor_extra': ['200,00'],
        })
        parcs_titular = list(
            Transacao.objects.filter(conta='parc_del', dono=titular).order_by('data')
        )
        parcs_amigo = list(
            Transacao.objects.filter(conta='parc_del', dono=amigo).order_by('data')
        )
        self.assertEqual(len(parcs_titular), 4)
        self.assertEqual(len(parcs_amigo), 4)
        self.assertIsNotNone(parcs_titular[0].grupo_parcela)
        self.assertEqual(len({p.grupo_parcela for p in parcs_titular}), 1)
        self.assertNotEqual(parcs_titular[0].grupo_parcela, parcs_amigo[0].grupo_parcela)

        # 2. Intruso não pode excluir série de outro usuário
        client_intruso = Client()
        client_intruso.force_login(u_outro)
        res_404 = client_intruso.post(
            reverse('excluir_transacao', args=[parcs_titular[0].id]),
            {'escopo_exclusao': 'todas'},
        )
        self.assertEqual(res_404.status_code, 404)
        self.assertEqual(Transacao.objects.filter(conta='parc_del', dono=titular).count(), 4)

        # 3. Escopo 'unica' remove apenas a 1ª parcela
        self.client.post(
            reverse('excluir_transacao', args=[parcs_titular[0].id]),
            {'escopo_exclusao': 'unica', 'mes': '8', 'ano': '2026'},
        )
        self.assertEqual(Transacao.objects.filter(conta='parc_del', dono=titular).count(), 3)

        # 4. Escopo 'futuras' a partir da parcela 3/4 remove 3/4 e 4/4, preservando 2/4 e amigo intacto
        self.client.post(
            reverse('excluir_transacao', args=[parcs_titular[2].id]),
            {'escopo_exclusao': 'futuras', 'mes': '10', 'ano': '2026'},
        )
        restantes_titular = list(Transacao.objects.filter(conta='parc_del', dono=titular))
        self.assertEqual(len(restantes_titular), 1)
        self.assertEqual(restantes_titular[0].id, parcs_titular[1].id)
        self.assertEqual(Transacao.objects.filter(conta='parc_del', dono=amigo).count(), 4)

        # 5. Escopo 'todas' remove toda a série do amigo
        self.client.post(
            reverse('excluir_transacao', args=[parcs_amigo[1].id]),
            {'escopo_exclusao': 'todas', 'mes': '9', 'ano': '2026'},
        )
        self.assertEqual(Transacao.objects.filter(conta='parc_del', dono=amigo).count(), 0)

        # 6. Compatibilidade retroativa: compra legada (grupo_parcela=None) também exclui todas
        leg1 = Transacao.objects.create(
            descricao='Sofa Antigo (1/3)', valor=Decimal('300.00'), data=date(2026, 9, 5),
            tipo='DESPESA', dono=titular, conta='parc_del', grupo_parcela=None,
        )
        Transacao.objects.create(
            descricao='Sofa Antigo (2/3)', valor=Decimal('300.00'), data=date(2026, 10, 5),
            tipo='DESPESA', dono=titular, conta='parc_del', grupo_parcela=None,
        )
        Transacao.objects.create(
            descricao='Sofa Antigo (3/3)', valor=Decimal('300.00'), data=date(2026, 11, 5),
            tipo='DESPESA', dono=titular, conta='parc_del', grupo_parcela=None,
        )
        self.client.post(
            reverse('excluir_transacao', args=[leg1.id]),
            {'escopo_exclusao': 'todas', 'mes': '9', 'ano': '2026'},
        )
        self.assertEqual(Transacao.objects.filter(conta='parc_del', descricao__startswith='Sofa Antigo').count(), 0)

    def test_18_antecipacao_parcelas_ultimas_proximas_desconto_e_fechamento(self):
        from unittest.mock import patch

        u = User.objects.create_user(username='antecipador', password='SenhaForte@2026')
        u_outro = User.objects.create_user(username='outro_ant', password='SenhaForte@2026')
        self.client.force_login(u)
        titular = Pessoa.objects.create(nome='Antecipador', conta='antecipador', is_titular=True)
        nubank = Cartao.objects.create(nome='Nubank', dia_fechamento=9, dia_vencimento=16, conta='antecipador')

        # Cria compra em 5x de R$ 100,00 em 05/12/2026 (entra em 12/2026, 01/2027, 02/2027, 03/2027, 04/2027)
        self.client.post(reverse('dashboard'), {
            'form_type': 'nova_transacao',
            'descricao': 'Monitor 4K',
            'valor': '500,00',
            'data': '2026-12-05',
            'categoria': 'Compras',
            'tipo': 'DESPESA',
            'dono_id': titular.id,
            'cartao_id': nubank.id,
            'parcelas': '5',
        })
        parcs = list(Transacao.objects.filter(conta='antecipador').order_by('data'))
        self.assertEqual(len(parcs), 5)

        # 1. GET deve ser bloqueado (405) e outro usuário recebe 404
        self.assertEqual(self.client.get(reverse('antecipar_parcelas', args=[parcs[0].id])).status_code, 405)
        client_outro = Client()
        client_outro.force_login(u_outro)
        self.assertEqual(
            client_outro.post(reverse('antecipar_parcelas', args=[parcs[0].id]), {'quantidade': '1'}).status_code,
            404,
        )

        # 2. Dashboard em 12/2026 identifica 4 parcelas futuras antecipáveis
        res_dash = self.client.get('/?mes=12&ano=2026')
        self.assertEqual(res_dash.status_code, 200)
        self.assertContains(res_dash, 'Antecipar')
        self.assertEqual(len(res_dash.context['parcelamentos_js_meta'][str(parcs[0].id)]['futuras']), 4)

        # 3. Desconto >= valor bruto é rejeitado sem apagar nada
        self.client.post(reverse('antecipar_parcelas', args=[parcs[0].id]), {
            'mes': '12', 'ano': '2026', 'quantidade': '2', 'ordem': 'ultimas', 'desconto': '200,00',
        })
        self.assertEqual(Transacao.objects.filter(conta='antecipador').count(), 5)

        # 4. Antecipar 2 ÚLTIMAS parcelas (4/5 e 5/5 = R$ 200,00) com R$ 15,50 de desconto para 12/2026
        # Mesmo com hoje=22/12 (> dia_fechamento 9), deve gravar data compatível com a fatura 12/2026
        with patch('gestao.views.timezone.localdate', return_value=date(2026, 12, 22)):
            res_ant = self.client.post(reverse('antecipar_parcelas', args=[parcs[0].id]), {
                'mes': '12', 'ano': '2026', 'quantidade': '2', 'ordem': 'ultimas', 'desconto': '15,50',
            })
        self.assertEqual(res_ant.status_code, 302)

        # Parcelas 4/5 e 5/5 sumiram de 03/2027 e 04/2027
        self.assertFalse(Transacao.objects.filter(id=parcs[3].id).exists())
        self.assertFalse(Transacao.objects.filter(id=parcs[4].id).exists())
        # Parcelas 2/5 e 3/5 permanecem intactas
        self.assertTrue(Transacao.objects.filter(id=parcs[1].id).exists())
        self.assertTrue(Transacao.objects.filter(id=parcs[2].id).exists())

        # Fatura de 12/2026 agora soma 100,00 (1/5) + 184,50 (antecipação 4/5 e 5/5 com desconto) = 284,50
        res_dez = self.client.get('/?mes=12&ano=2026')
        self.assertEqual(float(res_dez.context['meus_gastos']), 284.50)

        # 5. Antecipar 1 PRÓXIMA parcela (2/5) sem desconto para 12/2026
        with patch('gestao.views.timezone.localdate', return_value=date(2026, 12, 22)):
            self.client.post(reverse('antecipar_parcelas', args=[parcs[0].id]), {
                'mes': '12', 'ano': '2026', 'quantidade': '1', 'ordem': 'proximas', 'desconto': '0',
            })
        self.assertFalse(Transacao.objects.filter(id=parcs[1].id).exists())
        self.assertTrue(Transacao.objects.filter(id=parcs[2].id).exists())

        res_dez_2 = self.client.get('/?mes=12&ano=2026')
        self.assertEqual(float(res_dez_2.context['meus_gastos']), 384.50)

    def test_19_projecao_economica_fixos_variaveis_editar_cartao_e_csv_competencia(self):
        from unittest.mock import patch

        u = User.objects.create_user(username='economista', password='SenhaForte@2026')
        u_outro = User.objects.create_user(username='intruso_econ', password='SenhaForte@2026')
        self.client.force_login(u)
        titular = Pessoa.objects.create(nome='Economista', conta='economista', is_titular=True)
        cartao = Cartao.objects.create(nome='Nubank', dia_fechamento=20, dia_vencimento=27, conta='economista')

        # 1. Aluguel fixo de R$ 1.500 (iniciado em mês anterior) + gasto variável de R$ 100 em 02/12
        Transacao.objects.create(
            descricao='Aluguel Fixo', valor=Decimal('1500.00'), data=date(2026, 11, 5),
            tipo='DESPESA', categoria='Moradia', dono=titular, conta='economista', recorrente=True,
        )
        Transacao.objects.create(
            descricao='=Mercado Formula', valor=Decimal('100.00'), data=date(2026, 12, 2),
            tipo='DESPESA', categoria='Mercado', dono=titular, conta='economista', recorrente=False,
        )
        # Compra feita em 25/11 no cartão (fecha dia 20) -> entra na fatura de 12/2026!
        Transacao.objects.create(
            descricao='Compra Pos Fechamento', valor=Decimal('200.00'), data=date(2026, 11, 25),
            tipo='DESPESA', categoria='Compras', dono=titular, cartao=cartao, conta='economista',
        )

        # No dia 02/12 (31 dias no mês): fixos=1500, variaveis=300 -> média var=150/dia -> projeção = 1500 + 150*31 = 6150 (não 1800/2*31 = 27900!)
        with patch('gestao.views.timezone.localdate', return_value=date(2026, 12, 2)):
            res_dash = self.client.get('/?mes=12&ano=2026')
            self.assertEqual(res_dash.status_code, 200)
            ind = res_dash.context['indicadores']
            self.assertEqual(round(ind['gastos_fixos'], 2), 1500.00)
            self.assertEqual(round(ind['gastos_variaveis'], 2), 300.00)
            self.assertEqual(round(ind['projecao_mes'], 2), 6150.00)

        # 2. Exportação CSV da competência 12/2026 inclui Aluguel Fixo, Compra Pos Fechamento e sanitiza '=Mercado Formula'
        res_csv = self.client.get(reverse('exportar_relatorio_csv') + '?mes=12&ano=2026')
        self.assertEqual(res_csv.status_code, 200)
        csv_texto = res_csv.content.decode('utf-8-sig')
        self.assertIn('Aluguel Fixo', csv_texto)
        self.assertIn('Compra Pos Fechamento', csv_texto)
        self.assertIn("'=Mercado Formula", csv_texto)

        # 3. Edição de cartão preserva vínculo e bloqueia acesso de outro usuário
        res_edit = self.client.post(reverse('dashboard'), {
            'form_type': 'editar_cartao',
            'cartao_id': str(cartao.id),
            'nome': 'Nubank Ultravioleta',
            'dia_fechamento': '10',
            'dia_vencimento': '17',
        })
        self.assertEqual(res_edit.status_code, 302)
        cartao.refresh_from_db()
        self.assertEqual(cartao.nome, 'Nubank Ultravioleta')
        self.assertEqual(cartao.dia_fechamento, 10)
        self.assertEqual(cartao.dia_vencimento, 17)

        client_intruso = Client()
        client_intruso.force_login(u_outro)
        res_404 = client_intruso.post(reverse('dashboard'), {
            'form_type': 'editar_cartao',
            'cartao_id': str(cartao.id),
            'nome': 'Hack',
            'dia_fechamento': '1',
            'dia_vencimento': '2',
        })
        self.assertEqual(res_404.status_code, 404)

    def test_20_tutorial_onboarding_e_changelog_versionado_no_dashboard(self):
        from .tutorial_data import FINPRO_APP_VERSION, NOVIDADES_VERSOES, TUTORIAL_PASSOS

        self.assertTrue(bool(FINPRO_APP_VERSION))
        self.assertGreaterEqual(len(TUTORIAL_PASSOS), 5)
        self.assertEqual(NOVIDADES_VERSOES[0]['versao'], FINPRO_APP_VERSION)

        u = User.objects.create_user(username='novo_usuario', password='SenhaForte@2026')
        self.client.force_login(u)
        res = self.client.get(reverse('dashboard'))
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.context['app_version'], FINPRO_APP_VERSION)
        self.assertEqual(res.context['tutorial_payload']['versao_atual'], FINPRO_APP_VERSION)
        self.assertContains(res, 'modalCentralAjuda')
        self.assertContains(res, 'btnAbrirAjuda')
        self.assertContains(res, 'tutorial-payload-data')

    def test_21_login_seguranca_avancada_next_open_redirect_honeypot_e_headers(self):
        from .views import marcar_email_como_confirmado

        # 1. GET /login/ aplica headers anti-cache, referrer same-origin e semântica acessível
        res_get = self.client.get(reverse('login'))
        self.assertEqual(res_get.status_code, 200)
        self.assertIn('no-store', res_get.get('Cache-Control', '').lower())
        self.assertEqual(res_get.get('Pragma'), 'no-cache')
        self.assertEqual(res_get.get('Referrer-Policy'), 'same-origin')
        self.assertContains(res_get, 'autocomplete="username"')
        self.assertContains(res_get, 'autocomplete="current-password"')
        self.assertContains(res_get, 'id="btnToggleSenha"')
        self.assertContains(res_get, 'id="avisoCapsLock"')

        u = User.objects.create_user(username='usuario_seguro', email='seguro@finpro.app.br', password='SenhaForte@2026')
        marcar_email_como_confirmado(u, u.email)

        # 2. Honeypot preenchido bloqueia autenticação silenciosamente
        res_bot = self.client.post(reverse('login'), {
            'username': 'seguro@finpro.app.br',
            'password': 'SenhaForte@2026',
            'website_url_honeypot': 'http://spam.example',
        })
        self.assertEqual(res_bot.status_code, 302)
        self.assertEqual(res_bot.url, reverse('login'))
        self.assertNotIn('_auth_user_id', self.client.session)

        # 3. Parâmetro next externo malicioso é bloqueado (proteção contra Open Redirect OWASP)
        res_evil = self.client.post(reverse('login'), {
            'username': 'seguro@finpro.app.br',
            'password': 'SenhaForte@2026',
            'next': 'https://evil.example.com/roubar',
        })
        self.assertEqual(res_evil.status_code, 302)
        self.assertEqual(res_evil.url, reverse('dashboard'))

        # 4. Parâmetro next interno legítimo é preservado após login
        self.client.logout()
        res_ok = self.client.post(reverse('login'), {
            'username': 'seguro@finpro.app.br',
            'password': 'SenhaForte@2026',
            'next': '/?mes=10&ano=2026',
        })
        self.assertEqual(res_ok.status_code, 302)
        self.assertEqual(res_ok.url, '/?mes=10&ano=2026')

    def test_22_mensagem_cobranca_whatsapp_clara_com_datas_vencimento_e_conciliacao(self):
        from .views import construir_mensagem_cobranca_whatsapp, formatar_moeda_brl

        # 1. Formatação BRL correta sem corromper pontos em descrições
        self.assertEqual(formatar_moeda_brl(Decimal('1250.50')), 'R$ 1.250,50')

        u = User.objects.create_user(username='cobrador', password='SenhaForte@2026')
        Pessoa.objects.create(nome='Cobrador', conta='cobrador', is_titular=True)
        amigo = Pessoa.objects.create(nome='Henrique', telefone='34999999999', conta='cobrador', is_titular=False)
        cartao = Cartao.objects.create(nome='Nubank', dia_fechamento=9, dia_vencimento=16, conta='cobrador')

        d1 = Transacao.objects.create(
            descricao='Mercado S.A. (Parte de Henrique)', valor=Decimal('1250.50'), data=date(2026, 12, 5),
            tipo='DESPESA', dono=amigo, cartao=cartao, conta='cobrador'
        )
        d2 = Transacao.objects.create(
            descricao='Uber Viagem (1/2) (Parte de Henrique)', valor=Decimal('50.00'), data=date(2026, 12, 2),
            tipo='DESPESA', dono=amigo, cartao=cartao, conta='cobrador'
        )
        p1 = Transacao.objects.create(
            descricao='Pagamento parcial', valor=Decimal('300.50'), data=date(2026, 12, 6),
            tipo='PAGAMENTO', dono=amigo, cartao=cartao, conta='cobrador'
        )

        msg = construir_mensagem_cobranca_whatsapp('Henrique', 12, 2026, [d1, d2], [p1])
        # Mês por extenso, valor principal no topo (Pirâmide Invertida) e vencimento real do cartão
        self.assertIn('Dezembro/2026', msg)
        self.assertIn('Total a pagar: *R$ 1.000,00*', msg)
        self.assertIn('Vencimento da fatura: 16/12/2026', msg)
        # Descrição preservada sem corromper 'S.A.' e sem o sufixo interno '(Parte de Henrique)'
        self.assertIn('05/12 — Mercado S.A.: R$ 1.250,50', msg)
        self.assertIn('02/12 — Uber Viagem (1/2): R$ 50,00', msg)
        self.assertNotIn('(Parte de Henrique)', msg)
        # Ordem cronológica: 02/12 aparece antes de 05/12
        self.assertLess(msg.index('02/12'), msg.index('05/12'))
        # Fechamento aritmético exato
        self.assertIn('Total das compras: R$ 1.300,50', msg)
        self.assertIn('Já pago / abatido: - R$ 300,50', msg)
        self.assertIn('*Restante a pagar: R$ 1.000,00*', msg)

        # 2. Cenário de pagamento excedente -> mensagem informa crédito a favor do terceiro
        p_extra = Transacao.objects.create(
            descricao='Pagamento a maior', valor=Decimal('1100.00'), data=date(2026, 12, 7),
            tipo='PAGAMENTO', dono=amigo, cartao=cartao, conta='cobrador'
        )
        msg_cred = construir_mensagem_cobranca_whatsapp('Henrique', 12, 2026, [d1, d2], [p1, p_extra])
        self.assertIn('Saldo a seu favor (crédito): *R$ 100,00*', msg_cred)
        self.assertNotIn('R$ -100', msg_cred)

    def test_23_fluxo_auth_unificado_headers_acessibilidade_e_validacao(self):
        from django.contrib.auth.tokens import default_token_generator
        from django.utils.encoding import force_bytes
        from django.utils.http import urlsafe_base64_encode

        # 1. GET /registro/ usa base unificada, anti-cache, referrer same-origin e semântica acessível
        res_reg = self.client.get(reverse('registro'))
        self.assertEqual(res_reg.status_code, 200)
        self.assertIn('no-store', res_reg.get('Cache-Control', '').lower())
        self.assertEqual(res_reg.get('Referrer-Policy'), 'same-origin')
        self.assertContains(res_reg, 'autocomplete="new-password"')
        self.assertContains(res_reg, 'id="btnToggleSenha1"')
        self.assertContains(res_reg, 'id="regrasSenha"')

        # 2. Erro no registro preserva username/email, mas nunca devolve senha no HTML (render_value=False)
        res_reg_err = self.client.post(reverse('registro'), {
            'username': 'novo_teste_auth',
            'email': 'novo_auth@finpro.app.br',
            'password1': 'SenhaForte@2026',
            'password2': 'SenhaDiferente@2026',
        })
        self.assertEqual(res_reg_err.status_code, 200)
        self.assertIn('no-store', res_reg_err.get('Cache-Control', '').lower())
        self.assertContains(res_reg_err, 'novo_teste_auth')
        self.assertContains(res_reg_err, 'novo_auth@finpro.app.br')
        self.assertNotContains(res_reg_err, 'SenhaForte@2026')

        # 3. GET /recuperar-senha/ e erro de e-mail inválido preservam input + headers anti-cache
        res_rec = self.client.get(reverse('recuperar_senha'))
        self.assertEqual(res_rec.status_code, 200)
        self.assertIn('no-store', res_rec.get('Cache-Control', '').lower())
        self.assertEqual(res_rec.get('Referrer-Policy'), 'same-origin')
        self.assertContains(res_rec, 'autocomplete="email"')

        res_rec_inv = self.client.post(reverse('recuperar_senha'), {'email': 'invalido_sem_arroba'})
        self.assertEqual(res_rec_inv.status_code, 200)
        self.assertIn('no-store', res_rec_inv.get('Cache-Control', '').lower())
        self.assertContains(res_rec_inv, 'invalido_sem_arroba')

        # 4. GET /redefinir-senha/<uid>/<token>/ aplica no-store, same-origin e toggles acessíveis
        u = User.objects.create_user(username='reset_ux', email='reset_ux@finpro.app.br', password='SenhaInicial@2026')
        uidb64 = urlsafe_base64_encode(force_bytes(u.pk))
        token = default_token_generator.make_token(u)
        url_reset = reverse('redefinir_senha_confirmar', kwargs={'uidb64': uidb64, 'token': token})

        res_reset_get = self.client.get(url_reset)
        self.assertEqual(res_reset_get.status_code, 200)
        self.assertIn('no-store', res_reset_get.get('Cache-Control', '').lower())
        self.assertEqual(res_reset_get.get('Referrer-Policy'), 'same-origin')
        self.assertContains(res_reset_get, 'id="btnToggleNova1"')
        self.assertContains(res_reset_get, 'id="regrasNovaSenha"')

        # Honeypot na redefinição bloqueia alteração
        res_reset_bot = self.client.post(url_reset, {
            'new_password1': 'NovaSenhaBot@2026',
            'new_password2': 'NovaSenhaBot@2026',
            'website_url_honeypot': 'bot',
        })
        self.assertEqual(res_reset_bot.status_code, 302)
        self.assertEqual(res_reset_bot.url, reverse('login'))
        u.refresh_from_db()
        self.assertTrue(u.check_password('SenhaInicial@2026'))
