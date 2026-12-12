"""Revisión del instructor, vínculo de avisos anticipados y cierre reglamentario."""

from __future__ import annotations

from datetime import date

from flask import current_app

from app import db
from app.helpers import utc_now
from app.models.asistencia import JustificacionInasistencia, RegistroAsistencia, SesionAsistencia
from app.services.alertas_contexto import fecha_colombia, obtener_config_comite, plazo_justificacion_efectivo
from app.services.alertas_notificaciones import registrar_notificacion
from app.services.aseo import ajustar_turno_por_asistencia
from app.services.justificaciones_reglas import (
    debe_cerrar_por_vencimiento,
    estado_asistencia_por_causal,
    validar_decision_instructor,
)


def dias_plazo_ficha(ficha_id: int) -> int:
    """Días hábiles para justificar configurados en la ficha (mínimo 5, Art. 28 par. 3)."""
    config = obtener_config_comite(ficha_id, crear=False)
    if not config:
        return 5
    return plazo_justificacion_efectivo(config)


def recalcular_indicadores_justificacion(ficha_id: int, instructor_id: int | None = None) -> None:
    """Recalcula alertas y ranking de la ficha tras radicación o decisión."""
    try:
        if current_app.config.get('IMPORTACIONES_ASINCRONAS'):
            from app.services.importacion_jobs import encolar_indicadores_ficha
            encolar_indicadores_ficha(ficha_id, instructor_id)
            return
    except Exception:
        db.session.rollback()
        current_app.logger.exception('Falló el encolado de indicadores para ficha %s', ficha_id)
        return

    from app.services.alertas import actualizar_alertas_ficha
    from app.services.ranking import actualizar_participacion_ficha

    for nombre, fn in (
        ('alertas', lambda: actualizar_alertas_ficha(ficha_id)),
        ('ranking', lambda: actualizar_participacion_ficha(ficha_id)),
    ):
        try:
            fn()
        except Exception:
            db.session.rollback()
            current_app.logger.exception(
                'La justificación se guardó, pero falló la actualización de %s en ficha %s',
                nombre, ficha_id,
            )


def cerrar_justificaciones_vencidas(ficha_id: int | None = None, hoy: date | None = None) -> int:
    """Cierra solicitudes rechazadas cuyo plazo de 5 días hábiles ya venció."""
    hoy = hoy or fecha_colombia(utc_now())
    consulta = JustificacionInasistencia.query.filter(JustificacionInasistencia.estado == 'rechazada')
    if ficha_id is not None:
        consulta = consulta.filter(JustificacionInasistencia.ficha_id == ficha_id)

    cerradas = 0
    ahora = utc_now()
    for justificacion in consulta.all():
        if debe_cerrar_por_vencimiento(justificacion.fecha_limite, hoy, justificacion.estado):
            justificacion.estado = 'cerrada_vencida'
            justificacion.cerrada_en = ahora
            cerradas += 1
    if cerradas:
        db.session.commit()
    return cerradas


def revisar_justificacion(
    justificacion: JustificacionInasistencia,
    instructor_id: int,
    decision: str,
    motivo_respuesta: str | None = None,
    estado_asistencia_elegido: str | None = None,
    hoy: date | None = None,
) -> JustificacionInasistencia:
    """Acepta o rechaza una justificación dejando trazabilidad normativa (Art. 29)."""
    hoy = hoy or fecha_colombia(utc_now())
    en_plazo = hoy <= justificacion.fecha_limite
    resultado = validar_decision_instructor(
        justificacion.estado, decision, motivo_respuesta, en_plazo, justificacion.intento,
    )

    ahora = utc_now()
    justificacion.estado = resultado['nuevo_estado']
    justificacion.respuesta_instructor = resultado['motivo']
    justificacion.revisada_por = instructor_id
    justificacion.revisada_en = ahora
    if resultado['cierra']:
        justificacion.cerrada_en = ahora

    if resultado['nuevo_estado'] == 'aprobada':
        estado_final = (
            estado_asistencia_elegido
            if estado_asistencia_elegido in ('FALTA_JUSTIFICADA', 'EXCUSA_MEDICA')
            else estado_asistencia_por_causal(justificacion.causal)
        )
        justificacion.estado_asistencia_aplicado = estado_final
        if justificacion.registro:
            justificacion.registro.estado = estado_final
            justificacion.registro.causal_justificacion = justificacion.causal
            if justificacion.soporte_url:
                justificacion.registro.soporte_url = justificacion.soporte_url
            try:
                ajustar_turno_por_asistencia(justificacion.ficha_id, justificacion.fecha_falta)
            except Exception:
                current_app.logger.exception(
                    'No fue posible ajustar el turno de aseo al aprobar justificación %s',
                    justificacion.id,
                )
        mensaje_aprendiz = (
            f'Tu justificación para el {justificacion.fecha_falta.strftime("%d/%m/%Y")} '
            'fue aprobada por tu instructor.'
        )
    else:
        if justificacion.registro:
            justificacion.registro.estado = 'FALTA'
        sufijo_plazo = (
            ' Puedes enviar una corrección mientras siga vigente el plazo de 5 días hábiles.'
            if resultado['nuevo_estado'] == 'rechazada'
            else ' El trámite quedó cerrado como falta injustificada.'
        )
        mensaje_aprendiz = (
            f'Tu justificación del {justificacion.fecha_falta.strftime("%d/%m/%Y")} '
            f'fue rechazada: {resultado["motivo"]}.{sufijo_plazo}'
        )

    registrar_notificacion(
        'aprendiz',
        justificacion.aprendiz_id,
        mensaje_aprendiz,
        'asistencia_justificacion',
        f'justificacion-decision:{justificacion.id}:{justificacion.estado}:v{justificacion.intento}',
        justificacion.ficha_id,
        f'/aprendiz/{justificacion.ficha_id}/panel#seccion-justificaciones',
    )
    db.session.commit()
    recalcular_indicadores_justificacion(justificacion.ficha_id, instructor_id)
    return justificacion


def vincular_avisos_anticipados_en_sesion(ficha_id: int, sesion: SesionAsistencia) -> int:
    """Asocia avisos anticipados de una fecha con los registros recién guardados de la sesión."""
    avisos = JustificacionInasistencia.query.filter(
        JustificacionInasistencia.ficha_id == ficha_id,
        JustificacionInasistencia.fecha_falta == sesion.fecha,
        JustificacionInasistencia.registro_id.is_(None),
    ).all()
    if not avisos:
        return 0

    registros_por_aprendiz = {
        r.aprendiz_id: r
        for r in RegistroAsistencia.query.filter_by(sesion_id=sesion.id).all()
    }
    vinculados = 0
    for aviso in avisos:
        registro = registros_por_aprendiz.get(aviso.aprendiz_id)
        if not registro:
            continue
        aviso.registro_id = registro.id
        if aviso.soporte_url and not registro.soporte_url:
            registro.soporte_url = aviso.soporte_url
        if aviso.estado == 'aprobada' and registro.estado == 'FALTA':
            registro.estado = aviso.estado_asistencia_aplicado or estado_asistencia_por_causal(aviso.causal)
            registro.causal_justificacion = aviso.causal
        vinculados += 1
    if vinculados:
        db.session.commit()
    return vinculados
