"""Alta voluntaria y despacho Web Push para instructores, líderes y coordinación."""

from __future__ import annotations

import hashlib
import re
from datetime import timedelta

from flask import current_app

from app import db
from app.helpers import utc_now
from app.models.alertas import Notificacion
from app.models.push_instructor import InstructorPushDispatch, InstructorPushSubscription
from app.services.notificaciones_push import (
    _MAX_INTENTOS,
    _enviar_suscripcion,
    _estado_error_push,
    configuracion_push_disponible,
    validar_datos_suscripcion,
    validar_endpoint,
)

TIPOS_PUSH_INSTRUCTOR = frozenset({'programacion', 'ambientes', 'equipos', 'remision_comite'})
_RUTA_INTERNA_SEGURA = re.compile(r'^/(?:programacion|coordinacion|instructor|ambientes)(?:[/?#].*)?$')
_TITULOS_TIPO = {
    'programacion': 'Cambio en programación',
    'ambientes': 'Novedad en ambientes y jornada',
    'equipos': 'Cambio en equipos ejecutores',
    'remision_comite': 'Actualización de comité',
}
_MENSAJES_GENERICOS_TIPO = {
    'programacion': 'Hay una actualización en tu programación. Abre SENA Control para ver el detalle.',
    'ambientes': 'Se registró una novedad de ambiente o jornada. Abre SENA Control para consultarla.',
    'equipos': 'Hubo un cambio en tus equipos ejecutores. Abre SENA Control para revisarlo.',
    'remision_comite': 'Tienes una actualización de seguimiento en comité. Inicia sesión para verla.',
}


def ruta_segura_notificacion(url: str | None) -> str:
    """Devuelve solo rutas internas conocidas del panel; en otro caso, el centro de avisos."""
    texto = (url or '').strip()
    if _RUTA_INTERNA_SEGURA.fullmatch(texto):
        return texto
    return '/instructor/notificaciones'


def registrar_suscripcion_instructor(instructor, datos: dict) -> InstructorPushSubscription:
    """Vincula un endpoint Web Push validado a la cuenta del instructor autenticado."""
    if not configuracion_push_disponible():
        raise RuntimeError('Los avisos del navegador todavía no están habilitados.')
    endpoint, p256dh, auth = validar_datos_suscripcion(datos)
    huella = hashlib.sha256(endpoint.encode('utf-8')).hexdigest()
    existente = InstructorPushSubscription.query.filter_by(endpoint_hash=huella).first()
    if existente and existente.instructor_id != instructor.id:
        raise PermissionError('Esta suscripción ya está vinculada a otra cuenta.')
    if existente:
        existente.p256dh = p256dh
        existente.auth = auth
        existente.actualizada_en = utc_now()
        suscripcion = existente
    else:
        suscripcion = InstructorPushSubscription(
            instructor_id=instructor.id,
            endpoint=endpoint,
            p256dh=p256dh,
            auth=auth,
        )
        db.session.add(suscripcion)
    db.session.commit()
    return suscripcion


def retirar_suscripcion_instructor(instructor, endpoint: str | None) -> bool:
    """Elimina la suscripción Web Push si pertenece al instructor autenticado."""
    if not validar_endpoint(endpoint):
        return False
    huella = hashlib.sha256(endpoint.encode('utf-8')).hexdigest()
    suscripcion = InstructorPushSubscription.query.filter_by(
        endpoint_hash=huella,
        instructor_id=instructor.id,
    ).first()
    if not suscripcion:
        return False
    db.session.delete(suscripcion)
    db.session.commit()
    return True


def encolar_push_instructor(notificacion: Notificacion):
    """Programa un despacho Web Push para cada suscripción activa del destinatario."""
    if (
        notificacion.destinatario_tipo != 'instructor'
        or notificacion.tipo not in TIPOS_PUSH_INSTRUCTOR
        or not configuracion_push_disponible()
    ):
        return None
    suscripciones = InstructorPushSubscription.query.filter_by(
        instructor_id=notificacion.destinatario_id,
    ).all()
    if not suscripciones:
        return None
    despachos = []
    for suscripcion in suscripciones:
        despacho = InstructorPushDispatch(
            notificacion_id=notificacion.id,
            instructor_id=notificacion.destinatario_id,
            suscripcion_id=suscripcion.id,
            estado='pendiente',
            disponible_en=utc_now(),
        )
        db.session.add(despacho)
        despachos.append(despacho)
    return despachos


def _payload_push_instructor(notificacion: Notificacion) -> dict:
    return {
        'title': _TITULOS_TIPO.get(notificacion.tipo, 'Nueva notificación en SENA Control'),
        'body': _MENSAJES_GENERICOS_TIPO.get(
            notificacion.tipo,
            'Tienes una nueva notificación en SENA Control.',
        ),
        'url': ruta_segura_notificacion(notificacion.url),
        'tipo': notificacion.tipo,
    }


def procesar_push_instructores_pendientes(limit: int = 20, sender=None, ahora=None) -> dict[str, int]:
    """Despacha avisos Web Push pendientes del personal con reintentos exponenciales."""
    resumen = {'enviados': 0, 'reintentados': 0, 'retirados': 0, 'fallidos': 0}
    if not configuracion_push_disponible():
        return resumen
    ahora = ahora or utc_now()
    enviar = sender or _enviar_suscripcion
    pendientes = (
        InstructorPushDispatch.query.filter_by(estado='pendiente')
        .filter(InstructorPushDispatch.disponible_en <= ahora)
        .order_by(InstructorPushDispatch.id)
        .limit(max(1, min(int(limit), 100)))
        .all()
    )
    for despacho in pendientes:
        notificacion = db.session.get(Notificacion, despacho.notificacion_id)
        suscripcion = (
            db.session.get(InstructorPushSubscription, despacho.suscripcion_id)
            if despacho.suscripcion_id else None
        )
        if notificacion is None or not suscripcion:
            despacho.estado = 'enviado'
            despacho.enviado_en = ahora
            continue
        payload = _payload_push_instructor(notificacion)
        despacho.intentos += 1
        despacho.ultimo_error = None
        try:
            enviar(
                suscripcion,
                payload,
                current_app.config['VAPID_PRIVATE_KEY'],
                current_app.config['VAPID_SUBJECT'],
            )
            despacho.estado = 'enviado'
            despacho.enviado_en = ahora
            resumen['enviados'] += 1
        except Exception as error:
            clase = _estado_error_push(error)
            if clase == 'vencida':
                despacho.suscripcion_id = None
                despacho.estado = 'enviado'
                despacho.enviado_en = ahora
                db.session.delete(suscripcion)
                resumen['retirados'] += 1
            elif clase == 'temporal' and despacho.intentos < _MAX_INTENTOS:
                demora = min(30 * (2 ** (despacho.intentos - 1)), 3600)
                despacho.disponible_en = ahora + timedelta(seconds=demora)
                despacho.ultimo_error = 'fallo_temporal'
                resumen['reintentados'] += 1
            else:
                despacho.estado = 'fallido'
                despacho.ultimo_error = 'fallo_permanente' if clase == 'permanente' else 'reintentos_agotados'
                resumen['fallidos'] += 1
    db.session.commit()
    return resumen
