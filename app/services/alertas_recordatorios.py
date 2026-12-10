from datetime import datetime, timedelta

from app import db
from app.models.alertas import Alerta, Notificacion
from app.models.aprendiz import Aprendiz
from app.models.asistencia import RegistroAsistencia, SesionAsistencia
from app.models.tarea import Entrega, Tarea
from app.services.alertas_contexto import _instructores_ficha, obtener_config_comite
from app.services.alertas_notificaciones import (
    _notificar_instructores,
    _url_panel_aprendiz,
    registrar_notificacion,
)
from app.services.trabajos_grupales import obtener_destinatarios_y_entregas_grupales


def crear_recordatorios_aprendiz(ficha_id, aprendiz_id, ahora=None):
    ahora = ahora or datetime.utcnow()
    aprendiz = db.session.get(Aprendiz, aprendiz_id)
    if not aprendiz or aprendiz.ficha_id != ficha_id:
        return
    config = obtener_config_comite(ficha_id)
    tareas = Tarea.query.filter_by(ficha_id=ficha_id).all()
    # Las entregas del aprendiz se traen de una vez: una consulta por tarea
    # multiplicaba el costo del panel, que el grupo entero abre a la vez.
    entregas_aprendiz = {}
    for entrega in (
        Entrega.query
        .join(Tarea, Entrega.tarea_id == Tarea.id)
        .filter(Tarea.ficha_id == ficha_id, Entrega.aprendiz_id == aprendiz_id)
        .order_by(Entrega.fecha_entrega.desc(), Entrega.id.desc())
        .all()
    ):
        entregas_aprendiz.setdefault(entrega.tarea_id, entrega)

    destinatarios_grupales, entregas_grupales = (
        obtener_destinatarios_y_entregas_grupales(
            ficha_id, [tarea.id for tarea in tareas]
        )
    )
    for tarea in tareas:
        if tarea.es_grupal:
            entregas_aprendiz.pop(tarea.id, None)
    entregas_aprendiz.update({
        tarea_id: entrega
        for (tarea_id, destino_id), entrega in entregas_grupales.items()
        if destino_id == aprendiz_id
    })

    for tarea in tareas:
        if (
            tarea.es_grupal
            and aprendiz_id not in destinatarios_grupales.get(tarea.id, set())
        ):
            continue
        if not tarea.fecha_limite:
            continue
        entrega = entregas_aprendiz.get(tarea.id)
        if entrega and entrega.entregada_a_tiempo:
            continue
        horas = (tarea.fecha_limite - ahora).total_seconds() / 3600
        ventana = '24h' if 0 <= horas <= 24 else '48h' if 24 < horas <= 48 else None
        if not ventana:
            continue
        registrar_notificacion(
            'aprendiz', aprendiz_id,
            f'Recuerda tu evidencia "{tarea.titulo}": vence el '
            f'{tarea.fecha_limite.strftime("%d/%m/%Y %H:%M")}.',
            'tarea', f'tarea:{tarea.id}:{ventana}', ficha_id,
            _url_panel_aprendiz(ficha_id),
        )

    ultimo = RegistroAsistencia.query.join(SesionAsistencia).filter(
        SesionAsistencia.ficha_id == ficha_id,
        RegistroAsistencia.aprendiz_id == aprendiz_id,
        RegistroAsistencia.estado == 'FALTA',
    ).order_by(SesionAsistencia.fecha.desc()).first()
    if ultimo:
        from app.services.debido_proceso import fecha_limite_justificacion
        limite = fecha_limite_justificacion(ultimo.sesion.fecha, config.dias_plazo_justificacion)
        registrar_notificacion(
            'aprendiz', aprendiz_id,
            'Si tu inasistencia tiene una excusa médica, laboral excepcional o citación oficial, '
            f'preséntala a tu instructor a más tardar el {limite:%d/%m/%Y} '
            f'({config.dias_plazo_justificacion} días hábiles, Acuerdo 009 de 2024, Art. 28, '
            'parágrafo 3). Si no la justificas, cuenta como inasistencia injustificada.',
            'justificacion', f'justificacion:{ultimo.id}', ficha_id,
            _url_panel_aprendiz(ficha_id),
        )
    db.session.commit()


def notificar_calificacion(entrega, ficha_id, commit=True):
    """Notifica una calificación publicada.

    ``commit=False`` permite que las operaciones masivas agreguen todas las
    notificaciones a la misma transacción que las calificaciones.
    """
    if not entrega:
        return
    if entrega.grupo_id and entrega.tarea and entrega.tarea.es_grupal:
        _destinatarios, entregas_compartidas = obtener_destinatarios_y_entregas_grupales(
            ficha_id, [entrega.tarea_id]
        )
        ids_aprendices = {
            aprendiz_id
            for (tarea_id, aprendiz_id), entrega_grupal in entregas_compartidas.items()
            if tarea_id == entrega.tarea_id and entrega_grupal.id == entrega.id
        }
        aprendices = Aprendiz.query.filter(
            Aprendiz.id.in_(ids_aprendices)
        ).order_by(Aprendiz.id).all() if ids_aprendices else []
    else:
        aprendices = [entrega.aprendiz] if entrega.aprendiz else []

    for aprendiz in aprendices:
        registrar_notificacion(
            'aprendiz', aprendiz.id,
            'Tu instructor publicó una calificación o retroalimentación. Si no estás de acuerdo, '
            'puedes solicitar revisión dentro de los dos días hábiles siguientes a la publicación.',
            'calificacion', f'calificacion:{entrega.id}:{entrega.revisada_en}', ficha_id,
            f'/aprendiz/{ficha_id}/notificaciones',
        )
    if commit:
        db.session.commit()


def notificar_juicios_importados(resultado, commit=False):
    """Agrupa cambios evaluativos importados en un aviso por aprendiz y reporte."""
    if (not resultado or resultado.get('ficha_creada')
            or resultado.get('carga_inicial_juicios')):
        return 0
    ficha = resultado.get('ficha')
    importacion_id = resultado.get('importacion_id')
    if not ficha or not importacion_id:
        return 0
    ids_aprendices = sorted(set(resultado.get('aprendices_juicios_modificados') or ()))
    creadas = 0
    for aprendiz_id in ids_aprendices:
        aviso = registrar_notificacion(
            'aprendiz', aprendiz_id,
            'Tu reporte de resultados formativos fue actualizado. Entra al panel para consultar la información.',
            'juicio_evaluativo', f'juicio-importacion:{importacion_id}:{aprendiz_id}',
            ficha.id, f'/aprendiz/{ficha.id}/notificaciones',
        )
        creadas += aviso is not None
    if commit:
        db.session.commit()
    return creadas


def asegurar_resumen_semanal(ficha, ahora=None):
    ahora = ahora or datetime.utcnow()
    semana = ahora.isocalendar()
    clave = f'resumen:{semana.year}-{semana.week}'
    if all(Notificacion.query.filter_by(
        destinatario_tipo='instructor', destinatario_id=instructor_id, clave=clave
    ).first() for instructor_id in _instructores_ficha(ficha)):
        return
    activas = Alerta.query.filter_by(ficha_id=ficha.id, estado='activa').all()
    rojas = sum(1 for alerta in activas if alerta.nivel == 'roja')
    amarillas = sum(1 for alerta in activas if alerta.nivel == 'amarilla')
    proximas = sum(
        1 for tarea in Tarea.query.filter_by(ficha_id=ficha.id).all()
        if tarea.fecha_limite and ahora <= tarea.fecha_limite <= ahora + timedelta(days=7)
    )
    _notificar_instructores(
        ficha,
        f'Resumen semanal: {rojas} caso(s) en nivel rojo, {amarillas} en amarillo y '
        f'{proximas} tarea(s) próximas a vencer. Revisa los casos antes de tomar decisiones.',
        'resumen_semanal', clave,
        f'/instructor/fichas/{ficha.id}/casos-seguimiento',
    )
    db.session.commit()
