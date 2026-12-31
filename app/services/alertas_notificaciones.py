from flask import current_app

from app import db
from app.models.alertas import Alerta, ConfiguracionAlertasComite, Notificacion
from app.models.aprendiz import Aprendiz
from app.models.instructor import Instructor
from app.services.alertas_contexto import _instructores_ficha


def _url_panel_aprendiz(ficha_id):
    """Enlace al panel del aprendiz; nunca lleva la cédula (la sesión identifica)."""
    return f'/aprendiz/{ficha_id}/panel'


def registrar_notificacion(destinatario_tipo, destinatario_id, mensaje, tipo,
                           clave, ficha_id=None, url=None, contexto=None,
                           enviar_correo=True):
    """Crea la notificacion si no existe ya una con la misma clave.

    Con ``contexto`` la deteccion de duplicados se resuelve contra el indice de
    claves ya cargado (y devuelve None si la notificacion ya existia); sin el,
    consulta la BD como antes. El indice evita un SELECT por notificacion
    cuando se recorren todos los aprendices de una ficha.
    """
    if not destinatario_id:
        return None
    clave_recortada = clave[:180]
    if contexto is not None:
        if contexto.notificacion_existe(destinatario_tipo, destinatario_id, clave_recortada):
            return None
        contexto.anotar_notificacion(destinatario_tipo, destinatario_id, clave_recortada)
    else:
        existente = Notificacion.query.filter_by(
            destinatario_tipo=destinatario_tipo,
            destinatario_id=destinatario_id,
            clave=clave_recortada,
        ).first()
        if existente:
            return existente
    notificacion = Notificacion(
        destinatario_tipo=destinatario_tipo,
        destinatario_id=destinatario_id,
        ficha_id=ficha_id,
        mensaje=mensaje,
        tipo=tipo,
        clave=clave_recortada,
        url=url,
    )
    db.session.add(notificacion)
    if destinatario_tipo == 'aprendiz' and ficha_id and tipo in ('calificacion', 'juicio_evaluativo'):
        try:
            db.session.flush()
            with db.session.begin_nested():
                from app.services.notificaciones_push import encolar_push

                encolar_push(notificacion)
        except Exception:
            # El envío remoto se procesa después del commit. Si el buzón no
            # puede programarse, la calificación y su aviso en el panel siguen.
            current_app.logger.exception(
                'No se pudo programar Web Push para la notificación %s.',
                notificacion.id,
            )
    elif destinatario_tipo == 'instructor' and tipo in ('programacion', 'ambientes', 'equipos', 'remision_comite'):
        try:
            db.session.flush()
            with db.session.begin_nested():
                from app.services.notificaciones_panel_push import encolar_push_instructor

                encolar_push_instructor(notificacion)
        except Exception:
            current_app.logger.exception(
                'No se pudo programar Web Push de instructor para la notificación %s.',
                notificacion.id,
            )
    if enviar_correo:
        _enviar_correo_opcional(destinatario_tipo, destinatario_id, mensaje, ficha_id, contexto)
    return notificacion


def _notificar_instructores(ficha, mensaje, tipo, clave, url, contexto=None):
    destinatarios = (
        contexto.instructores(ficha) if contexto is not None else _instructores_ficha(ficha)
    )
    for instructor_id in destinatarios:
        registrar_notificacion('instructor', instructor_id, mensaje, tipo, clave,
                               ficha.id, url, contexto=contexto)


def _enviar_correo_opcional(destinatario_tipo, destinatario_id, mensaje, ficha_id,
                            contexto=None):
    from app.services.correos import encolar_correo, smtp_configurado

    if not ficha_id or not smtp_configurado():
        return
    if contexto is not None:
        config = contexto.config_correo()
    else:
        config = ConfiguracionAlertasComite.query.filter_by(ficha_id=ficha_id).first()
    if not config or not config.correo_habilitado:
        return
    if destinatario_tipo == 'aprendiz':
        aprendiz = db.session.get(Aprendiz, destinatario_id)
        correo = aprendiz.correo if aprendiz else None
    else:
        instructor = db.session.get(Instructor, destinatario_id)
        correo = instructor.correo if instructor else None
    if not correo:
        return
    encolar_correo(
        correo,
        'SENA Control Académico - aviso informativo',
        mensaje,
        origen='alerta',
        commit=False,
    )


def _crear_alerta(ficha, aprendiz, tipo, nivel, titulo, mensaje, detalle, ahora,
                  contexto=None):
    if contexto is not None:
        # alertas_de() viene ordenado por fecha_generada descendente, igual que
        # la consulta original, asi que la primera coincidencia es la vigente.
        abierta = next(
            (
                a for a in contexto.alertas_de(aprendiz.id)
                if a.tipo == tipo and a.estado in ('activa', 'escalada_comite')
            ),
            None,
        )
    else:
        abierta = Alerta.query.filter(
            Alerta.ficha_id == ficha.id,
            Alerta.aprendiz_id == aprendiz.id,
            Alerta.tipo == tipo,
            Alerta.estado.in_(['activa', 'escalada_comite']),
        ).order_by(Alerta.fecha_generada.desc()).first()
    if abierta:
        cambio_nivel = abierta.nivel != nivel
        abierta.nivel = nivel
        abierta.titulo = titulo
        abierta.mensaje = mensaje
        abierta.detalle_json = detalle
        abierta.fecha_ultima_evaluacion = ahora
        if abierta.estado == 'escalada_comite':
            return abierta, False
        if cambio_nivel:
            _notificar_instructores(
                ficha, f'{aprendiz.nombre_completo}: {titulo}.', 'alerta',
                f'alerta:{abierta.id}:{nivel}',
                f'/instructor/fichas/{ficha.id}/casos-seguimiento',
                contexto=contexto,
            )
            registrar_notificacion(
                'aprendiz', aprendiz.id,
                mensaje,
                'alerta', f'alerta:{abierta.id}:{nivel}', ficha.id,
                _url_panel_aprendiz(ficha.id),
                contexto=contexto,
            )
        return abierta, False

    alerta = Alerta(
        ficha_id=ficha.id,
        aprendiz_id=aprendiz.id,
        tipo=tipo,
        nivel=nivel,
        titulo=titulo,
        mensaje=mensaje,
        detalle_json=detalle,
        fecha_generada=ahora,
        fecha_ultima_evaluacion=ahora,
    )
    db.session.add(alerta)
    db.session.flush()
    if contexto is not None:
        contexto.registrar_alerta(alerta)
    _notificar_instructores(
        ficha, f'{aprendiz.nombre_completo}: {titulo}.', 'alerta',
        f'alerta:{alerta.id}:nueva',
        f'/instructor/fichas/{ficha.id}/casos-seguimiento',
        contexto=contexto,
    )
    registrar_notificacion(
        'aprendiz', aprendiz.id,
        mensaje,
        'alerta', f'alerta:{alerta.id}:nueva', ficha.id,
        _url_panel_aprendiz(ficha.id),
        contexto=contexto,
    )
    return alerta, True
