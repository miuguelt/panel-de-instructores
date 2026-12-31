"""Entregas, calificación, prórrogas y evidencias de planes de mejoramiento."""

from app.helpers import fecha_hoy_colombia
from datetime import datetime

from flask import abort, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app import db
from app.models.alertas import PlanMejoramiento
from app.models.aprendiz import Aprendiz
from app.models.observador import NotaObservador, TIPO_NEGATIVA
from app.models.tarea import Entrega, Tarea
from app.routes.auth import _destino_interno
from app.services.alertas import actualizar_alertas_ficha, notificar_calificacion
from app.services.archivos import ArchivoService, nombre_original_desde_ruta, resolver_archivo_subido
from app.services.entregas_instructor import (
    aplicar_evaluacion_bloque,
    construir_contexto_entregas,
)
from app.services.permisos import puede_gestionar_ficha, puede_gestionar_tarea, puede_ver_tarea
from app.services.tareas import conceder_prorroga_tarea, revocar_prorroga_tarea

from . import (  # noqa: E402
    _actualizar_resumenes_despues_de_evaluar,
    _validar_calificacion,
    instructor_bp,
)


@instructor_bp.route('/tareas/<int:tarea_id>/entregas')
@login_required
def ver_entregas(tarea_id):
    tarea = db.session.get(Tarea, tarea_id)
    if not tarea:
        flash('Tarea no encontrada.', 'error')
        return redirect(url_for('instructor.fichas'))
    ficha = tarea.ficha
    if not puede_gestionar_ficha(ficha) or not puede_ver_tarea(tarea):
        flash('No tienes permiso para ver esta tarea.', 'error')
        return redirect(url_for('instructor.fichas'))

    contexto = construir_contexto_entregas(tarea, ficha, request.args.get('aprendiz_id', type=int))
    return render_template('entregas.html', **contexto)


@instructor_bp.route('/tareas/<int:tarea_id>/aprendices/<int:aprendiz_id>/prorroga', methods=['POST'])
@login_required
def gestionar_prorroga_tarea(tarea_id, aprendiz_id):
    tarea = db.session.get(Tarea, tarea_id)
    aprendiz = db.session.get(Aprendiz, aprendiz_id)
    if not tarea or not aprendiz or aprendiz.ficha_id != tarea.ficha_id:
        flash('Tarea o aprendiz no válidos.', 'error')
        return redirect(url_for('instructor.fichas'))
    if not puede_gestionar_ficha(tarea.ficha) or not puede_gestionar_tarea(tarea):
        flash('No tienes permiso para gestionar prórrogas en esta tarea.', 'error')
        return redirect(url_for('instructor.ver_entregas', tarea_id=tarea_id))

    if request.form.get('accion', 'guardar') == 'revocar':
        revocar_prorroga_tarea(tarea.id, aprendiz.id)
        flash(f'Prórroga revocada para {aprendiz.nombre_completo}.', 'info')
        return redirect(url_for('instructor.ver_entregas', tarea_id=tarea_id))

    nueva_fecha_str = request.form.get('nueva_fecha_limite', '').strip()
    motivo = request.form.get('motivo', '').strip() or None
    if not nueva_fecha_str:
        flash('Debes indicar una nueva fecha límite para la prórroga.', 'error')
        return redirect(url_for('instructor.ver_entregas', tarea_id=tarea_id))
    try:
        fmt = '%Y-%m-%dT%H:%M' if 'T' in nueva_fecha_str else '%Y-%m-%d'
        nueva_fecha = datetime.strptime(nueva_fecha_str, fmt)
    except ValueError:
        flash('Formato de fecha inválido para la prórroga.', 'error')
        return redirect(url_for('instructor.ver_entregas', tarea_id=tarea_id))

    conceder_prorroga_tarea(
        tarea_id=tarea.id,
        aprendiz_id=aprendiz.id,
        instructor_id=current_user.id,
        nueva_fecha_limite=nueva_fecha,
        motivo=motivo,
    )
    flash(f'Prórroga concedida a {aprendiz.nombre_completo} hasta el {nueva_fecha.strftime("%d/%m/%Y %H:%M")}.', 'success')
    return redirect(url_for('instructor.ver_entregas', tarea_id=tarea_id))


@instructor_bp.route('/tareas/<int:tarea_id>/aprendices/<int:aprendiz_id>/anotar-observador', methods=['POST'])
@login_required
def anotar_observador_tarea(tarea_id, aprendiz_id):
    tarea = db.session.get(Tarea, tarea_id)
    aprendiz = db.session.get(Aprendiz, aprendiz_id)
    if not tarea or not aprendiz or aprendiz.ficha_id != tarea.ficha_id:
        flash('Tarea o aprendiz no válidos.', 'error')
        return redirect(url_for('instructor.fichas'))
    ficha = tarea.ficha
    if not puede_gestionar_ficha(ficha) or not puede_gestionar_tarea(tarea):
        flash('No tienes permiso para registrar llamados de atención en esta ficha.', 'error')
        return redirect(url_for('instructor.ver_entregas', tarea_id=tarea_id))

    descripcion = request.form.get('descripcion', '').strip() or (
        f'Incumplimiento en la entrega oportuna de la evidencia "{tarea.titulo}". '
        'No se registra entrega ni justificación en la fecha límite acordada.'
    )
    nota = NotaObservador(
        ficha_id=ficha.id,
        aprendiz_id=aprendiz.id,
        instructor_id=current_user.id,
        tipo=TIPO_NEGATIVA,
        categoria=request.form.get('categoria', 'compromiso'),
        descripcion=descripcion,
        fecha=fecha_hoy_colombia(),
        creada_en=datetime.utcnow(),
    )
    db.session.add(nota)
    db.session.commit()
    if current_app.config.get('IMPORTACIONES_ASINCRONAS'):
        from app.services.importacion_jobs import encolar_indicadores_ficha
        encolar_indicadores_ficha(ficha.id, current_user.id)
    else:
        actualizar_alertas_ficha(ficha.id)
    flash(f'Se registró un llamado de atención en el Observador de {aprendiz.nombre_completo} por incumplimiento de evidencia.', 'warning')
    return redirect(url_for('instructor.ver_entregas', tarea_id=tarea_id))


@instructor_bp.route('/entregas/<int:entrega_id>/archivo')
@login_required
def descargar_archivo_entrega(entrega_id):
    """Descarga una evidencia vinculada al registro exacto de entrega."""
    entrega = db.session.get(Entrega, entrega_id)
    if (
        not entrega or not entrega.archivo_url or not entrega.tarea or not entrega.aprendiz
        or entrega.aprendiz.ficha_id != entrega.tarea.ficha_id
        or not puede_gestionar_ficha(entrega.tarea.ficha) or not puede_ver_tarea(entrega.tarea)
    ):
        abort(404)
    try:
        raiz, relativa, _ = resolver_archivo_subido(entrega.archivo_url)
    except FileNotFoundError:
        abort(404)
    return ArchivoService.enviar(
        raiz,
        relativa,
        nombre_descarga=f'{entrega.aprendiz.documento}_evidencia_{entrega.id}_{nombre_original_desde_ruta(entrega.archivo_url)}',
    )


@instructor_bp.route('/entregas/<int:entrega_id>/calificar', methods=['POST'])
@login_required
def calificar_entrega(entrega_id):
    entrega = db.session.get(Entrega, entrega_id)
    if not entrega or not entrega.tarea or not entrega.aprendiz:
        flash('Entrega no encontrada.', 'error')
        return redirect(url_for('instructor.fichas'))
    if (
        entrega.aprendiz.ficha_id != entrega.tarea.ficha_id
        or not puede_gestionar_ficha(entrega.tarea.ficha)
        or not puede_gestionar_tarea(entrega.tarea)
    ):
        flash('No tienes permiso para calificar esta entrega.', 'error')
        return redirect(url_for('instructor.fichas'))

    calificacion, error_calificacion = _validar_calificacion(request.form.get('calificacion'))
    if error_calificacion:
        flash(error_calificacion, 'error')
        destino_error = _destino_interno(request.form.get('next'))
        return redirect(destino_error or url_for('instructor.ver_entregas', tarea_id=entrega.tarea_id))

    entrega.calificacion = calificacion or None
    entrega.feedback = request.form.get('feedback', '').strip() or None
    estado_revision = request.form.get('estado_revision', 'aprobada')
    entrega.estado_revision = estado_revision if estado_revision in ('aprobada', 'rechazada') else 'aprobada'
    entrega.calificada = True
    entrega.revisada_en = datetime.utcnow()
    entrega.revisada_por_id = current_user.id
    notificar_calificacion(entrega, entrega.tarea.ficha_id, commit=False)
    db.session.commit()
    errores_resumen = _actualizar_resumenes_despues_de_evaluar(entrega.tarea.ficha_id)
    flash('Calificación guardada.', 'success')
    if errores_resumen:
        flash('La calificación quedó guardada, pero no se pudieron actualizar: ' + ', '.join(errores_resumen) + '.', 'warning')
    destino = _destino_interno(request.form.get('next'))
    return redirect(destino or url_for('instructor.ver_entregas', tarea_id=entrega.tarea_id))


@instructor_bp.route('/tareas/<int:tarea_id>/entregas/evaluar-en-bloque', methods=['POST'])
@login_required
def evaluar_entregas_en_bloque(tarea_id):
    """Aplica una evaluación común a varias entregas de una misma tarea."""
    tarea = db.session.get(Tarea, tarea_id)
    if not tarea:
        flash('Tarea no encontrada.', 'error')
        return redirect(url_for('instructor.fichas'))
    ficha = tarea.ficha
    if not puede_gestionar_ficha(ficha) or not puede_gestionar_tarea(tarea):
        flash('No tienes permiso para evaluar estas entregas.', 'error')
        return redirect(url_for('instructor.fichas'))

    ok, mensaje, categoria, _ = aplicar_evaluacion_bloque(
        tarea, ficha, request.form, current_user.id, _validar_calificacion,
    )
    if not ok:
        flash(mensaje, categoria)
        return redirect(url_for('instructor.ver_entregas', tarea_id=tarea.id))

    errores_resumen = _actualizar_resumenes_despues_de_evaluar(ficha.id)
    flash(mensaje, 'warning' if errores_resumen else 'success')
    if errores_resumen:
        flash('Las evaluaciones quedaron guardadas, pero no se pudieron actualizar: ' + ', '.join(errores_resumen) + '.', 'warning')
    return redirect(url_for('instructor.ver_entregas', tarea_id=tarea.id))


@instructor_bp.route('/planes/<int:plan_id>/evidencia')
@login_required
def descargar_evidencia_plan(plan_id):
    """Descarga la evidencia de un plan solo para instructores autorizados."""
    plan = db.session.get(PlanMejoramiento, plan_id)
    if (
        not plan or not plan.evidencia_url or not plan.ficha
        or not plan.aprendiz or plan.aprendiz.ficha_id != plan.ficha_id
        or not puede_gestionar_ficha(plan.ficha)
    ):
        abort(404)
    try:
        raiz, relativa, _ = resolver_archivo_subido(plan.evidencia_url)
    except FileNotFoundError:
        abort(404)
    return ArchivoService.enviar(
        raiz,
        relativa,
        nombre_descarga=f'{plan.aprendiz.documento}_plan_{plan.id}_{nombre_original_desde_ruta(plan.evidencia_url)}',
    )
