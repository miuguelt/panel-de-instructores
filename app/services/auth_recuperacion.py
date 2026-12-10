"""Utilidades de recuperación de contraseña y validación de rutas internas."""

from __future__ import annotations

import hashlib
import hmac
import smtplib
import ssl
from datetime import timedelta
from email.message import EmailMessage
from urllib.parse import urlsplit

from flask import current_app, request

RESET_EXPIRACION = timedelta(minutes=30)
TOKEN_URLSAFE = frozenset('abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-')


def clave_limite_por_correo():
    correo = (request.form.get('correo') or '').strip().lower()
    secreto = str(current_app.config.get('SECRET_KEY') or '').encode('utf-8')
    digest = hmac.new(secreto, correo.encode('utf-8'), hashlib.sha256).hexdigest()
    return f'recuperacion:{digest}'


def url_publica_configurada():
    base_url = current_app.config.get('PUBLIC_BASE_URL') or ''
    try:
        partes = urlsplit(base_url)
    except ValueError:
        return None
    if (
        partes.scheme not in ('https', 'http')
        or not partes.netloc
        or partes.username
        or partes.password
        or not partes.hostname
        or any(caracter in partes.netloc for caracter in '<> \r\n\t')
        or partes.query
        or partes.fragment
        or partes.path not in ('', '/')
    ):
        return None
    try:
        partes.port
    except ValueError:
        return None
    if current_app.config.get('FLASK_ENV') == 'production' and partes.scheme != 'https':
        return None
    return f'{partes.scheme}://{partes.netloc}'


def enviar_correo_recuperacion(instructor, enlace, smtp_module=None):
    smtp_mod = smtp_module or smtplib
    host = current_app.config.get('SMTP_HOST')
    remitente = current_app.config.get('SMTP_FROM') or current_app.config.get('SMTP_USER')
    usuario = current_app.config.get('SMTP_USER')
    clave_smtp = current_app.config.get('SMTP_PASSWORD')
    if not host or not remitente or not url_publica_configurada():
        return False
    if bool(usuario) != bool(clave_smtp):
        return False

    cuerpo = (
        f'Hola {instructor.nombre},\n\n'
        'Recibimos una solicitud para cambiar la contraseña de tu cuenta. '
        'Usa este enlace en los próximos 30 minutos:\n\n'
        f'{enlace}\n\n'
        'Si no solicitaste el cambio, ignora este mensaje. Tu contraseña no cambiará.'
    )

    if current_app.config.get('IMPORTACIONES_ASINCRONAS'):
        from app.services.correos import encolar_correo

        return encolar_correo(
            instructor.correo,
            'Recuperación de contraseña - SENA Control Académico',
            cuerpo,
            origen='recuperacion',
            commit=True,
        )

    try:
        mensaje = EmailMessage()
        mensaje['Subject'] = 'Recuperación de contraseña - SENA Control Académico'
        mensaje['From'] = remitente
        mensaje['To'] = instructor.correo
        mensaje.set_content(cuerpo)

        puerto = int(current_app.config.get('SMTP_PORT') or 587)
        contexto_tls = ssl.create_default_context()
        if puerto == 465:
            servidor = smtp_mod.SMTP_SSL(
                host, puerto, timeout=8, context=contexto_tls
            )
        else:
            servidor = smtp_mod.SMTP(host, puerto, timeout=8)
        with servidor:
            if puerto != 465:
                servidor.starttls(context=contexto_tls)
            if usuario and clave_smtp:
                servidor.login(usuario, clave_smtp)
            servidor.send_message(mensaje)
        return True
    except Exception as error:
        current_app.logger.warning(
            'No se pudo enviar el correo de recuperación (%s).', type(error).__name__
        )
        return False


def destino_interno(destino):
    """Acepta únicamente rutas locales para evitar redirecciones fuera de la app."""
    if (
        not isinstance(destino, str)
        or not destino.startswith('/')
        or destino.startswith('//')
        or '\\' in destino
        or any(ord(caracter) < 32 or ord(caracter) == 127 for caracter in destino)
    ):
        return None
    try:
        partes = urlsplit(destino)
    except ValueError:
        return None
    if partes.scheme or partes.netloc or not partes.path.startswith('/') or partes.path.startswith('//'):
        return None
    return destino
