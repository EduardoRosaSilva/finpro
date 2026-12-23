import hashlib
import logging
import os
import re
import uuid

import resend
from django.conf import settings
from django.contrib.auth.models import User
from django.contrib.sessions.models import Session
from django.core import signing
from django.core.cache import cache
from django.core.mail import EmailMultiAlternatives
from django.urls import reverse
from django.utils import timezone

from gestao.emails import construir_email_confirmacao

security_logger = logging.getLogger('finpro.security')
EMAIL_CONFIRM_SALT = 'finpro-email-confirmation-v1'


def _assinatura_email_verificado(email: str) -> str:
    limpo = (email or '').strip().lower()
    if not limpo:
        return ''
    digest = hashlib.sha256(limpo.encode('utf-8')).hexdigest()[:32]
    return f'VERIFIED:{digest}'


def is_email_confirmado(user: User) -> bool:
    if not user or not user.is_authenticated or not user.email:
        return False
    return user.last_name == _assinatura_email_verificado(user.email)


def marcar_email_como_confirmado(user: User, email: str):
    email_limpo = email.strip().lower()
    user.email = email_limpo
    user.last_name = _assinatura_email_verificado(email_limpo)
    user.save(update_fields=['email', 'last_name'])


def gerar_token_confirmacao_email(user: User, email: str) -> str:
    payload = {'uid': user.pk, 'u': user.username, 'email': email.strip().lower()}
    return signing.dumps(payload, salt=EMAIL_CONFIRM_SALT)


def obter_logo_email_url(request) -> str:
    return request.build_absolute_uri('/static/icone.png')


def formatar_data_hora_seguranca() -> str:
    return timezone.localtime(timezone.now()).strftime('%d/%m/%Y às %H:%M (Brasília)')


def encerrar_todas_sessoes_usuario(user_id: int):
    alvo = str(user_id)
    for sessao in Session.objects.filter(expire_date__gte=timezone.now()).iterator():
        try:
            dados = sessao.get_decoded()
            if str(dados.get('_auth_user_id', '')) == alvo:
                sessao.delete()
        except Exception:
            continue


def enviar_email_seguro(
    assunto: str,
    mensagem: str,
    destinatario: str,
    mensagem_html: str | None = None,
) -> bool:
    resend_api_key = os.environ.get('RESEND_API_KEY', '').strip()
    remetente = settings.DEFAULT_FROM_EMAIL
    destinatario_limpo = destinatario.strip()

    if resend_api_key and not getattr(settings, 'EM_TESTE', False):
        try:
            resend.api_key = resend_api_key
            params = {
                'from': remetente,
                'to': [destinatario_limpo],
                'subject': assunto,
                'text': mensagem,
                'headers': {'X-Entity-Ref-ID': str(uuid.uuid4())},
            }
            if mensagem_html:
                params['html'] = mensagem_html

            resposta = resend.Emails.send(params)
            security_logger.info('E-mail enviado via Resend para %s (ID: %s)', destinatario_limpo, resposta)
            return True
        except Exception as exc:
            security_logger.warning('Falha ao enviar e-mail via Resend API para %s: %s', destinatario_limpo, str(exc))
            return False

    try:
        email_msg = EmailMultiAlternatives(
            subject=assunto,
            body=mensagem,
            from_email=remetente,
            to=[destinatario_limpo],
            headers={'X-Entity-Ref-ID': str(uuid.uuid4())},
        )
        if mensagem_html:
            email_msg.attach_alternative(mensagem_html, 'text/html')
        email_msg.send(fail_silently=False)
        return True
    except Exception as exc:
        security_logger.warning('Falha ao enviar e-mail (fallback) para %s: %s', destinatario_limpo, type(exc).__name__)
        return False


def disparar_email_confirmacao(request, user: User, email_destino: str) -> bool:
    token = gerar_token_confirmacao_email(user, email_destino)
    link = request.build_absolute_uri(reverse('confirmar_email', args=[token]))
    assunto, corpo_texto, corpo_html = construir_email_confirmacao(
        username=user.username,
        link_confirmacao=link,
        logo_url=obter_logo_email_url(request),
    )
    return enviar_email_seguro(assunto, corpo_texto, email_destino, mensagem_html=corpo_html)


def get_client_ip(request) -> str:
    x_forwarded = request.META.get('HTTP_X_FORWARDED_FOR')
    if x_forwarded:
        ips = [ip.strip() for ip in x_forwarded.split(',') if ip.strip()]
        if ips:
            return ips[-1]
    return request.META.get('REMOTE_ADDR', '127.0.0.1')


def verificar_bloqueio_ip(request, escopo='login', identificador_extra='', max_tentativas=6, tempo_bloqueio=300):
    ip = get_client_ip(request)
    sufixo = re.sub(r'[^a-zA-Z0-9_-]', '', str(identificador_extra).lower())[:40]
    chave_ip = f'finpro_ratelimit_{escopo}_{ip}'
    chave_usr = f'finpro_ratelimit_{escopo}_usr_{sufixo}' if sufixo else None
    try:
        tentativas_ip = cache.get(chave_ip, 0)
        tentativas_usr = cache.get(chave_usr, 0) if chave_usr else 0
    except Exception:
        tentativas_ip, tentativas_usr = 0, 0

    bloqueado = (tentativas_ip >= max_tentativas) or (tentativas_usr >= max_tentativas)
    return bloqueado, chave_ip, chave_usr, tempo_bloqueio


def registrar_falha_ip(chave_ip: str, tempo_bloqueio=300, chave_usr: str | None = None):
    for ch in (chave_ip, chave_usr):
        if ch:
            try:
                if not cache.add(ch, 1, tempo_bloqueio):
                    cache.incr(ch)
            except Exception:
                pass


def aplicar_headers_pagina_auth(response):
    response['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0, private'
    response['Pragma'] = 'no-cache'
    response['Expires'] = '0'
    response['Referrer-Policy'] = 'same-origin'
    return response
