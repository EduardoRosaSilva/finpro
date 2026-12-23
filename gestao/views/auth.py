from django.contrib import messages
from django.contrib.admin.sites import site as admin_site
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import SetPasswordForm
from django.contrib.auth.models import User
from django.contrib.auth.tokens import default_token_generator
from django.core import signing
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.encoding import force_bytes, force_str
from django.utils.http import url_has_allowed_host_and_scheme, urlsafe_base64_decode, urlsafe_base64_encode
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from gestao.emails import (
    construir_email_alerta_senha_alterada,
    construir_email_redefinicao_senha,
)
from gestao.forms import LoginUsuarioForm, RegistroUsuarioForm, VincularEmailForm
from gestao.services.financeiro import garantir_titular_conta
from gestao.services.seguranca import (
    EMAIL_CONFIRM_SALT,
    aplicar_headers_pagina_auth,
    disparar_email_confirmacao,
    encerrar_todas_sessoes_usuario,
    enviar_email_seguro,
    formatar_data_hora_seguranca,
    get_client_ip,
    is_email_confirmado,
    marcar_email_como_confirmado,
    obter_logo_email_url,
    registrar_falha_ip,
    security_logger,
    verificar_bloqueio_ip,
)


def _obter_email_pendente_sessao(request) -> str:
    uid = request.session.get('reenvio_pendente_uid')
    if not uid:
        return ''
    usuario = User.objects.filter(pk=uid).first()
    if usuario and usuario.email and not is_email_confirmado(usuario):
        return usuario.email
    request.session.pop('reenvio_pendente_uid', None)
    return ''


def _obter_destino_pos_login(request) -> str:
    candidato = (request.POST.get('next') or request.GET.get('next') or '').strip()
    if not candidato:
        return reverse('dashboard')

    rotas_bloqueadas = {reverse('login'), reverse('logout'), reverse('registro')}
    if candidato in rotas_bloqueadas:
        return reverse('dashboard')

    if url_has_allowed_host_and_scheme(
        url=candidato,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return candidato
    return reverse('dashboard')


@never_cache
def admin_login_protegido(request, extra_context=None):
    if request.method == 'POST':
        usr_alvo = request.POST.get('username', '')
        bloqueado, chave_ip, chave_usr, tempo_bloq = verificar_bloqueio_ip(
            request, escopo='admin_login', identificador_extra=usr_alvo, max_tentativas=5, tempo_bloqueio=600
        )
        if bloqueado:
            security_logger.warning('Bloqueio de rate limit no Admin para IP=%s usuario=%s', get_client_ip(request), usr_alvo)
            return HttpResponse('Muitas tentativas falhas. Acesso temporariamente bloqueado.', status=429)
        registrar_falha_ip(chave_ip, tempo_bloq, chave_usr)
    return admin_site.login(request, extra_context=extra_context)


@never_cache
def registro_view(request):
    if request.user.is_authenticated:
        return redirect('dashboard')

    if request.method == 'POST':
        if request.POST.get('website_url_honeypot'):
            security_logger.warning('Honeypot acionado no registro pelo IP=%s', get_client_ip(request))
            return redirect('login')

        usr_tentativa = request.POST.get('username', '')
        bloqueado, chave_ip, chave_usr, tempo_bloq = verificar_bloqueio_ip(
            request, escopo='registro', identificador_extra=usr_tentativa, max_tentativas=10
        )
        if bloqueado:
            security_logger.warning('Bloqueio de rate limit em registro para IP=%s', get_client_ip(request))
            messages.error(request, 'Muitas tentativas realizadas. Aguarde alguns minutos.')
            resp_429 = render(
                request,
                'gestao/register.html',
                {'form': RegistroUsuarioForm(), 'rate_limited': True},
                status=429,
            )
            return aplicar_headers_pagina_auth(resp_429)

        form = RegistroUsuarioForm(request.POST)
        if form.is_valid():
            usuario = form.save()
            garantir_titular_conta(usuario.username)
            cache.delete(chave_ip)
            if chave_usr:
                cache.delete(chave_usr)

            request.session['reenvio_pendente_uid'] = usuario.pk
            enviado = disparar_email_confirmacao(request, usuario, usuario.email)
            if enviado:
                messages.success(
                    request,
                    f'Conta criada! Enviamos um link de confirmação para {usuario.email}. '
                    'Verifique sua caixa de entrada (ou spam) para liberar o login.',
                )
            else:
                messages.warning(
                    request,
                    f'Conta criada, mas não foi possível enviar o e-mail para {usuario.email} agora. '
                    'Use o botão abaixo para reenviar.',
                )
            return redirect('login')

        registrar_falha_ip(chave_ip, tempo_bloq, chave_usr)
        messages.error(request, 'Verifique os campos destacados no formulário abaixo.')
    else:
        form = RegistroUsuarioForm()

    response = render(request, 'gestao/register.html', {'form': form, 'rate_limited': False})
    return aplicar_headers_pagina_auth(response)


@never_cache
def login_view(request):
    if request.user.is_authenticated:
        return redirect('dashboard')

    next_raw = (request.POST.get('next') or request.GET.get('next') or '').strip()
    next_seguro = next_raw if (
        next_raw
        and url_has_allowed_host_and_scheme(
            url=next_raw,
            allowed_hosts={request.get_host()},
            require_https=request.is_secure(),
        )
    ) else ''

    if request.method == 'POST':
        if request.POST.get('website_url_honeypot'):
            security_logger.warning('Honeypot acionado no login pelo IP=%s', get_client_ip(request))
            return redirect('login')

        usr_tentativa = (request.POST.get('username') or '').strip()
        bloqueado, chave_ip, chave_usr, tempo_bloq = verificar_bloqueio_ip(
            request, escopo='login', identificador_extra=usr_tentativa, max_tentativas=6
        )
        if bloqueado:
            security_logger.warning(
                'Bloqueio de forca bruta no login para IP=%s usuario=%s', get_client_ip(request), usr_tentativa
            )
            messages.error(request, 'Muitas tentativas de acesso. Aguarde 5 minutos antes de tentar novamente.')
            resp_429 = render(
                request,
                'gestao/login.html',
                {
                    'form': LoginUsuarioForm(),
                    'email_pendente_confirmacao': _obter_email_pendente_sessao(request),
                    'next_url': next_seguro,
                    'rate_limited': True,
                },
                status=429,
            )
            return aplicar_headers_pagina_auth(resp_429)

        form = LoginUsuarioForm(request, data=request.POST)
        if form.is_valid():
            usuario = form.get_user()

            if not is_email_confirmado(usuario):
                security_logger.warning(
                    'Login bloqueado (e-mail nao verificado) para usuario=%s IP=%s',
                    usuario.username, get_client_ip(request),
                )
                if usuario.email:
                    request.session['reenvio_pendente_uid'] = usuario.pk
                    messages.warning(
                        request,
                        f'Seu e-mail ({usuario.email}) ainda não foi verificado. '
                        'Acesse o link enviado para sua caixa de entrada ou solicite um novo envio abaixo.',
                    )
                else:
                    messages.error(
                        request,
                        'Sua conta ainda não possui um e-mail verificado vinculado. '
                        'Entre em contato com o suporte para liberar o acesso.',
                    )
                return redirect('login')

            garantir_titular_conta(usuario.username)
            login(request, usuario)
            request.session.pop('reenvio_pendente_uid', None)
            cache.delete(chave_ip)
            if chave_usr:
                cache.delete(chave_usr)
            return redirect(_obter_destino_pos_login(request))

        registrar_falha_ip(chave_ip, tempo_bloq, chave_usr)
        security_logger.warning(
            'Falha de autenticacao para identificador=%s IP=%s', usr_tentativa, get_client_ip(request)
        )
        messages.error(request, 'E-mail, nome de usuário ou senha inválidos.')
    else:
        form = LoginUsuarioForm()

    response = render(request, 'gestao/login.html', {
        'form': form,
        'email_pendente_confirmacao': _obter_email_pendente_sessao(request),
        'next_url': next_seguro,
        'rate_limited': False,
    })
    return aplicar_headers_pagina_auth(response)


@require_POST
def logout_view(request):
    logout(request)
    return redirect('login')


@never_cache
@require_POST
def reenviar_confirmacao_publica_view(request):
    uid = request.session.get('reenvio_pendente_uid')
    if not uid:
        messages.error(request, 'Informe suas credenciais de login primeiro para solicitar um novo link de confirmação.')
        return redirect('login')

    usuario = User.objects.filter(pk=uid).first()
    if not usuario or not usuario.email:
        request.session.pop('reenvio_pendente_uid', None)
        messages.error(request, 'Nenhum e-mail pendente de confirmação encontrado nesta sessão.')
        return redirect('login')

    if is_email_confirmado(usuario):
        request.session.pop('reenvio_pendente_uid', None)
        messages.success(request, 'Seu e-mail já está confirmado! Faça login normalmente.')
        return redirect('login')

    bloqueado, ch_ip, ch_usr, t_bloq = verificar_bloqueio_ip(
        request, escopo='reenviar_email_pub', identificador_extra=usuario.username, max_tentativas=5, tempo_bloqueio=300
    )
    if bloqueado:
        messages.error(request, 'Aguarde 5 minutos antes de solicitar um novo reenvio.')
        return redirect('login')

    registrar_falha_ip(ch_ip, t_bloq, ch_usr)
    if disparar_email_confirmacao(request, usuario, usuario.email):
        messages.success(
            request,
            f'Novo link de confirmação enviado para {usuario.email}. Verifique sua caixa de entrada e spam.',
        )
    else:
        messages.error(request, 'Não foi possível enviar o e-mail no momento. Tente novamente em instantes.')
    return redirect('login')


@login_required(login_url='login')
@require_POST
def vincular_email_view(request):
    bloqueado, ch_ip, ch_usr, t_bloq = verificar_bloqueio_ip(
        request, escopo='vincular_email', identificador_extra=request.user.username, max_tentativas=8, tempo_bloqueio=300
    )
    if bloqueado:
        messages.error(request, 'Muitas solicitações seguidas. Aguarde alguns minutos.')
        return redirect('dashboard')

    form = VincularEmailForm(request.POST, user=request.user)
    if form.is_valid():
        novo_email = form.cleaned_data['email']
        usuario = request.user
        usuario.email = novo_email
        usuario.last_name = ''
        usuario.save(update_fields=['email', 'last_name'])

        registrar_falha_ip(ch_ip, t_bloq, ch_usr)
        if disparar_email_confirmacao(request, usuario, novo_email):
            messages.success(request, f'Enviamos um link de confirmação para {novo_email}. Verifique sua caixa de entrada.')
        else:
            messages.warning(
                request,
                f'E-mail {novo_email} salvo. Não foi possível enviar o link agora; tente reenviar pelo painel.',
            )
    else:
        for erro in form.errors.get('email', []):
            messages.error(request, erro)
    return redirect('dashboard')


@login_required(login_url='login')
@require_POST
def reenviar_confirmacao_email_view(request):
    usuario = request.user
    if not usuario.email:
        messages.error(request, 'Cadastre um endereço de e-mail primeiro.')
        return redirect('dashboard')

    bloqueado, ch_ip, ch_usr, t_bloq = verificar_bloqueio_ip(
        request, escopo='reenviar_email', identificador_extra=usuario.username, max_tentativas=5, tempo_bloqueio=300
    )
    if bloqueado:
        messages.error(request, 'Aguarde alguns minutos antes de solicitar um novo reenvio.')
        return redirect('dashboard')

    registrar_falha_ip(ch_ip, t_bloq, ch_usr)
    if disparar_email_confirmacao(request, usuario, usuario.email):
        messages.success(request, f'Novo link de confirmação enviado para {usuario.email}.')
    else:
        messages.error(request, 'Não foi possível enviar o e-mail no momento. Tente novamente em instantes.')
    return redirect('dashboard')


@never_cache
def confirmar_email_view(request, token):
    try:
        dados = signing.loads(token, salt=EMAIL_CONFIRM_SALT, max_age=60 * 60 * 24)
        user_id = dados.get('uid')
        email = (dados.get('email') or '').strip().lower()
        usuario = User.objects.filter(pk=user_id).first()
        if not usuario or not email:
            raise signing.BadSignature()

        if User.objects.filter(email__iexact=email).exclude(pk=usuario.pk).exists():
            messages.error(request, 'Este endereço de e-mail já foi vinculado a outra conta.')
            return redirect('dashboard' if request.user.is_authenticated else 'login')

        marcar_email_como_confirmado(usuario, email)
        request.session.pop('reenvio_pendente_uid', None)
        messages.success(request, f'E-mail ({email}) confirmado com sucesso! Agora você já pode entrar no FinPro.')
    except signing.SignatureExpired:
        messages.error(request, 'O link de confirmação expirou. Tente entrar na sua conta para solicitar um novo link.')
    except signing.BadSignature:
        messages.error(request, 'Link de confirmação inválido.')

    return redirect('dashboard' if request.user.is_authenticated else 'login')


@never_cache
def recuperar_senha_view(request):
    email_informado = ''
    if request.method == 'POST':
        if request.POST.get('website_url_honeypot'):
            security_logger.warning('Honeypot acionado em recuperar_senha pelo IP=%s', get_client_ip(request))
            return redirect('login')

        email_informado = (request.POST.get('email') or '').strip().lower()
        bloqueado, ch_ip, ch_usr, t_bloq = verificar_bloqueio_ip(
            request, escopo='recuperar_senha', identificador_extra=email_informado, max_tentativas=5, tempo_bloqueio=300
        )
        if bloqueado:
            security_logger.warning(
                'Bloqueio de rate limit em recuperar_senha IP=%s email=%s',
                get_client_ip(request), email_informado,
            )
            messages.error(request, 'Muitas solicitações realizadas. Aguarde 5 minutos.')
            resp_429 = render(
                request,
                'gestao/recuperar_senha.html',
                {'email_informado': email_informado, 'rate_limited': True},
                status=429,
            )
            return aplicar_headers_pagina_auth(resp_429)

        registrar_falha_ip(ch_ip, t_bloq, ch_usr)

        try:
            validate_email(email_informado)
        except ValidationError:
            messages.error(request, 'Informe um endereço de e-mail válido.')
            resp_err = render(
                request,
                'gestao/recuperar_senha.html',
                {'email_informado': email_informado, 'rate_limited': False},
            )
            return aplicar_headers_pagina_auth(resp_err)

        usuario = User.objects.filter(email__iexact=email_informado).first()
        if usuario and usuario.email:
            uidb64 = urlsafe_base64_encode(force_bytes(usuario.pk))
            token = default_token_generator.make_token(usuario)
            link = request.build_absolute_uri(
                reverse('redefinir_senha_confirmar', kwargs={'uidb64': uidb64, 'token': token})
            )
            assunto, corpo_texto, corpo_html = construir_email_redefinicao_senha(
                username=usuario.username,
                link_redefinicao=link,
                ip_origem=get_client_ip(request),
                data_hora_str=formatar_data_hora_seguranca(),
                logo_url=obter_logo_email_url(request),
            )
            enviar_email_seguro(assunto, corpo_texto, usuario.email, mensagem_html=corpo_html)

        messages.success(
            request,
            'Se houver uma conta vinculada a este e-mail, enviamos um link seguro de redefinição válido por 30 minutos.',
        )
        return redirect('login')

    response = render(
        request,
        'gestao/recuperar_senha.html',
        {'email_informado': email_informado, 'rate_limited': False},
    )
    return aplicar_headers_pagina_auth(response)


@never_cache
def redefinir_senha_confirmar_view(request, uidb64, token):
    try:
        uid = force_str(urlsafe_base64_decode(uidb64))
        usuario = User.objects.get(pk=uid)
    except (TypeError, ValueError, OverflowError, User.DoesNotExist):
        usuario = None

    token_valido = usuario is not None and default_token_generator.check_token(usuario, token)
    if not token_valido:
        messages.error(request, 'O link de redefinição de senha é inválido, expirou (limite de 30 min) ou já foi utilizado.')
        return redirect('recuperar_senha')

    if request.method == 'POST':
        if request.POST.get('website_url_honeypot'):
            security_logger.warning('Honeypot acionado em redefinir_senha pelo IP=%s', get_client_ip(request))
            return redirect('login')

        form = SetPasswordForm(usuario, request.POST)
        if form.is_valid():
            form.save()
            if usuario.email and not is_email_confirmado(usuario):
                marcar_email_como_confirmado(usuario, usuario.email)

            encerrar_todas_sessoes_usuario(usuario.pk)
            request.session.pop('reenvio_pendente_uid', None)

            if usuario.email:
                assunto_alerta, texto_alerta, html_alerta = construir_email_alerta_senha_alterada(
                    username=usuario.username,
                    ip_origem=get_client_ip(request),
                    data_hora_str=formatar_data_hora_seguranca(),
                    link_recuperacao=request.build_absolute_uri(reverse('recuperar_senha')),
                    logo_url=obter_logo_email_url(request),
                )
                enviar_email_seguro(assunto_alerta, texto_alerta, usuario.email, mensagem_html=html_alerta)

            security_logger.warning(
                'Senha redefinida com sucesso e sessoes encerradas para usuario=%s IP=%s',
                usuario.username, get_client_ip(request),
            )
            messages.success(request, 'Senha atualizada com sucesso! Por segurança, faça login novamente com a nova senha.')
            return redirect('login')
    else:
        form = SetPasswordForm(usuario)

    response = render(request, 'gestao/redefinir_senha.html', {'form': form, 'usuario_alvo': usuario})
    return aplicar_headers_pagina_auth(response)
