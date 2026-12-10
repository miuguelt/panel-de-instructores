"""Cola durable (outbox) y envío SMTP de correos institucionales."""

from __future__ import annotations

from datetime import timedelta
from email.message import EmailMessage
import smtplib
import ssl

from flask import current_app

from app import db
from app.helpers import utc_now
from app.models.correo_pendiente import CorreoPendiente

_BACKOFF_MINUTOS = (1, 5, 15)


def smtp_configurado() -> bool:
    """Indica si el entorno tiene configuración SMTP coherente para enviar correos."""
    host = (current_app.config.get('SMTP_HOST') or '').strip()
    if not host:
        return False
    usuario = current_app.config.get('SMTP_USER')
    clave = current_app.config.get('SMTP_PASSWORD')
    if bool(usuario) != bool(clave):
        return False
    remitente = current_app.config.get('SMTP_FROM') or usuario or 'no-reply@sena.edu.co'
    return bool(remitente)


def enviar_smtp_directo(destinatario: str, asunto: str, cuerpo: str) -> bool:
    """Envía un correo electrónico por SMTP con STARTTLS o SSL según el puerto."""
    host = (current_app.config.get('SMTP_HOST') or '').strip()
    if not host:
        raise RuntimeError('SMTP_HOST no está configurado.')
    usuario = current_app.config.get('SMTP_USER')
    clave = current_app.config.get('SMTP_PASSWORD')
    if bool(usuario) != bool(clave):
        raise RuntimeError('Credenciales SMTP incompletas.')
    remitente = current_app.config.get('SMTP_FROM') or usuario or 'no-reply@sena.edu.co'

    mensaje = EmailMessage()
    mensaje['Subject'] = asunto
    mensaje['From'] = remitente
    mensaje['To'] = destinatario
    mensaje.set_content(cuerpo)

    puerto = int(current_app.config.get('SMTP_PORT') or 587)
    contexto_tls = ssl.create_default_context()
    if puerto == 465:
        servidor = smtplib.SMTP_SSL(host, puerto, timeout=8, context=contexto_tls)
    else:
        servidor = smtplib.SMTP(host, puerto, timeout=8)
    with servidor:
        if puerto != 465:
            servidor.starttls(context=contexto_tls)
        if usuario and clave:
            servidor.login(usuario, clave)
        servidor.send_message(mensaje)
    return True


def encolar_correo(
    destinatario: str,
    asunto: str,
    cuerpo: str,
    origen: str = 'sistema',
    commit: bool = False,
) -> bool:
    """Encola un correo en BD si hay procesamiento asíncrono o lo envía directo en local."""
    destino = (destinatario or '').strip()
    if not destino or not smtp_configurado():
        return False

    if current_app.config.get('IMPORTACIONES_ASINCRONAS'):
        registro = CorreoPendiente(
            destinatario=destino[:255],
            asunto=(asunto or 'SENA Control Académico')[:255],
            cuerpo=cuerpo or '',
            origen=(origen or 'sistema')[:40],
            estado='pendiente',
            proximo_intento=utc_now(),
        )
        db.session.add(registro)
        if commit:
            db.session.commit()
        return True

    try:
        return enviar_smtp_directo(destino, asunto, cuerpo)
    except Exception as error:
        current_app.logger.warning('No fue posible enviar correo opcional (%s): %s', origen, error)
        return False


def procesar_correos_pendientes(limite: int = 20) -> int:
    """Despacha correos pendientes vencidos con reintentos exponenciales."""
    if not smtp_configurado():
        return 0

    ahora = utc_now()
    pendientes = (
        CorreoPendiente.query.filter(
            CorreoPendiente.estado == 'pendiente',
            CorreoPendiente.proximo_intento <= ahora,
        )
        .order_by(CorreoPendiente.creado_en)
        .limit(limite)
        .all()
    )
    if not pendientes:
        return 0

    enviados = 0
    for correo in pendientes:
        try:
            enviar_smtp_directo(correo.destinatario, correo.asunto, correo.cuerpo)
            correo.estado = 'enviado'
            correo.enviado_en = utc_now()
            correo.ultimo_error = None
            enviados += 1
        except Exception as exc:
            correo.intentos += 1
            correo.ultimo_error = f'{type(exc).__name__}: {exc}'[:500]
            if correo.intentos >= correo.max_intentos:
                correo.estado = 'error'
            else:
                espera_min = _BACKOFF_MINUTOS[min(correo.intentos - 1, len(_BACKOFF_MINUTOS) - 1)]
                correo.proximo_intento = utc_now() + timedelta(minutes=espera_min)
            current_app.logger.warning(
                'Fallo al enviar correo pendiente #%s (%s, intento %s/%s): %s',
                correo.id, correo.origen, correo.intentos, correo.max_intentos, type(exc).__name__,
            )

    db.session.commit()
    return enviados
