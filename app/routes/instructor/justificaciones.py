"""Bandeja de revisión y decisión de justificaciones de inasistencia del instructor."""

from __future__ import annotations

from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app import db
from app.models.asistencia import ESTADOS_JUSTIFICACION, MOTIVOS_RECHAZO_SUGERIDOS, JustificacionInasistencia
from app.models.ficha import Ficha
from app.routes.auth import _destino_interno
from app.services.archivos import ArchivoService, nombre_original_desde_ruta, resolver_archivo_subido
from app.services.justificaciones import revisar_justificacion
from app.services.justificaciones_consultas import obtener_bandeja_justificaciones
from app.services.justificaciones_reglas import ErrorReglaJustificacion
from app.services.permisos import puede_gestionar_ficha

from . import instructor_bp


@instructor_bp.route('/fichas/<int:ficha_id>/justificaciones')
@login_required
def justificaciones(ficha_id):
    ficha = db.session.get(Ficha, ficha_id)
    if not puede_gestionar_ficha(ficha):
        flash('Ficha no encontrada.', 'error')
        return redirect(url_for('instructor.fichas'))

    filtro = (request.args.get('estado') or 'en_revision').strip()
    if filtro not in ('en_revision', 'aprobada', 'rechazadas', 'cerrada_vencida', 'todas'):
        filtro = 'en_revision'

    bandeja = obtener_bandeja_justificaciones(ficha_id, filtro_estado=filtro)
    return render_template(
        'justificaciones.html',
        ficha=ficha,
        estados_justificacion=ESTADOS_JUSTIFICACION,
        motivos_sugeridos=MOTIVOS_RECHAZO_SUGERIDOS,
        **bandeja,
    )


@instructor_bp.route('/fichas/<int:ficha_id>/justificaciones/<int:justificacion_id>/decidir', methods=['POST'])
@login_required
def decidir_justificacion(ficha_id, justificacion_id):
    ficha = db.session.get(Ficha, ficha_id)
    if not puede_gestionar_ficha(ficha):
        flash('Ficha no encontrada.', 'error')
        return redirect(url_for('instructor.fichas'))

    justificacion = db.session.get(JustificacionInasistencia, justificacion_id)
    if not justificacion or justificacion.ficha_id != ficha_id:
        flash('No encontramos esa solicitud de justificación en esta ficha.', 'error')
        return redirect(url_for('instructor.justificaciones', ficha_id=ficha_id))

    decision = (request.form.get('decision') or '').strip().lower()
    motivo = (request.form.get('motivo_respuesta') or '').strip()
    estado_asistencia = (request.form.get('estado_asistencia') or '').strip() or None

    try:
        resultado = revisar_justificacion(
            justificacion=justificacion,
            instructor_id=current_user.id,
            decision=decision,
            motivo_respuesta=motivo,
            estado_asistencia_elegido=estado_asistencia,
        )
    except ErrorReglaJustificacion as exc:
        db.session.rollback()
        flash(str(exc), 'error')
    else:
        if resultado.estado == 'aprobada':
            flash(
                f'Justificación de {justificacion.aprendiz.nombre_completo} aceptada. '
                'El registro de asistencia y las alertas fueron actualizados.',
                'success',
            )
        elif resultado.estado == 'rechazada':
            flash(
                f'Justificación de {justificacion.aprendiz.nombre_completo} rechazada. '
                'El aprendiz podrá subsanar dentro del plazo de 5 días hábiles.',
                'warning',
            )
        else:
            flash(
                f'Justificación de {justificacion.aprendiz.nombre_completo} rechazada y cerrada '
                'conforme al Reglamento del Aprendiz.',
                'warning',
            )

    destino = _destino_interno(request.form.get('next'))
    return redirect(destino or url_for('instructor.justificaciones', ficha_id=ficha_id))


@instructor_bp.route('/justificaciones/<int:justificacion_id>/soporte')
@login_required
def descargar_soporte_justificacion_instructor(justificacion_id):
    """Permite al instructor descargar el soporte adjuntado en una solicitud."""
    justificacion = db.session.get(JustificacionInasistencia, justificacion_id)
    if (
        not justificacion
        or not justificacion.soporte_url
        or not justificacion.ficha
        or not puede_gestionar_ficha(justificacion.ficha)
    ):
        abort(404)
    try:
        raiz, relativa, _ = resolver_archivo_subido(justificacion.soporte_url)
    except FileNotFoundError:
        abort(404)
    return ArchivoService.enviar(
        raiz,
        relativa,
        nombre_descarga=(
            f'{justificacion.aprendiz.documento}_justificacion_{justificacion.id}_'
            f'{nombre_original_desde_ruta(justificacion.soporte_url)}'
        ),
    )
