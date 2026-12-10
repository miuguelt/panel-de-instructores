"""Creación, edición y eliminación de tareas de la ficha."""

from flask import current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy.exc import SQLAlchemyError

from app import db
from app.models.ficha import Ficha
from app.models.tarea import Tarea
from app.services.alertas import actualizar_alertas_ficha
from app.services.archivos import ArchivoService, ErrorArchivo
from app.services.cortes import corte_actual
from app.services.permisos import puede_crear_tarea_en_corte, puede_gestionar_ficha
from app.services.ranking import actualizar_participacion_ficha
from app.services.tareas import (
    DatosTareaInvalidos,
    eliminar_tarea_con_archivos,
    guardar_material_apoyo,
    leer_datos_tarea,
    obtener_tarea_gestionable,
)
from app.services.tareas_tablero import (
    aplicar_edicion_tarea,
    construir_contexto_tablero_tareas,
)
from app.services.trabajos_grupales import DatosAsignacionTareaInvalidos, validar_destinatarios_tarea

from . import _actualizar_indicadores_carga, instructor_bp


@instructor_bp.route('/fichas/<int:ficha_id>/tareas', methods=['GET', 'POST'])
@login_required
def tareas(ficha_id):
    ficha = db.session.get(Ficha, ficha_id)
    if not puede_gestionar_ficha(ficha):
        flash('Ficha no encontrada.', 'error')
        return redirect(url_for('instructor.fichas'))

    corte_param = request.values.get('corte_id')
    modo_todos = request.method == 'GET' and corte_param == 'todos'
    if modo_todos:
        corte = None
        corte_id = None
    else:
        corte_id = request.values.get('corte_id', type=int)
        if corte_id == 0:
            corte = None
            corte_id = None
        else:
            corte = corte_actual(ficha_id, corte_id=corte_id)
            if corte_id and not corte:
                flash('El corte no existe o no está compartido contigo.', 'error')
                return redirect(url_for('instructor.tareas', ficha_id=ficha_id))
            corte_id = corte.id if corte else None

    if request.method == 'POST':
        if corte and not puede_crear_tarea_en_corte(corte, ficha):
            flash(
                'Este corte es de solo lectura: está cerrado, archivado o no tienes permisos en esta ficha.',
                'error',
            )
            return redirect(url_for('instructor.tareas', ficha_id=ficha_id, corte_id=corte_id))
        try:
            datos = leer_datos_tarea(request.form)
            es_grupal, grupos_destino = validar_destinatarios_tarea(
                ficha_id,
                request.form.get('tipo_asignacion', 'individual'),
                datos['modalidad'],
                request.form.getlist('grupos_ids[]'),
            )
        except (DatosTareaInvalidos, DatosAsignacionTareaInvalidos) as exc:
            flash(str(exc), 'error')
            return redirect(url_for('instructor.tareas', ficha_id=ficha_id))

        material_url = None
        archivo_material = request.files.get('material_apoyo')
        if archivo_material and archivo_material.filename:
            try:
                material_url = guardar_material_apoyo(archivo_material, ficha_id, current_user.id)
            except ErrorArchivo as exc:
                flash(str(exc), 'error')
                return redirect(url_for('instructor.tareas', ficha_id=ficha_id))

        tarea = Tarea(
            ficha_id=ficha_id,
            instructor_id=current_user.id,
            corte_id=corte_id,
            material_apoyo_url=material_url,
            es_grupal=es_grupal,
            grupos=grupos_destino,
            **datos,
        )
        db.session.add(tarea)
        try:
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            if material_url:
                ArchivoService.eliminar(material_url)
            current_app.logger.exception('No se pudo registrar la tarea con su material.')
            flash('No fue posible registrar la tarea. Vuelva a intentarlo; el material no quedó guardado.', 'error')
            return redirect(url_for('instructor.tareas', ficha_id=ficha_id))
        _actualizar_indicadores_carga(ficha_id, corte_id=corte_id)
        flash(f'Tarea "{datos["titulo"]}" creada correctamente.', 'success')
        return redirect(url_for('instructor.tareas', ficha_id=ficha_id))

    filtro_instructor = request.args.get('filtro_instructor', 'mias')
    contexto = construir_contexto_tablero_tareas(
        ficha, corte, corte_id, modo_todos, current_user.id, filtro_instructor,
    )
    return render_template('tareas.html', **contexto)


@instructor_bp.route('/fichas/<int:ficha_id>/tareas/<int:tarea_id>/editar', methods=['POST'])
@login_required
def editar_tarea(ficha_id, tarea_id):
    """Actualiza una tarea existente conservando entregas y evaluaciones."""
    ficha, tarea = obtener_tarea_gestionable(ficha_id, tarea_id)
    if not ficha:
        flash('Ficha no encontrada.', 'error')
        return redirect(url_for('instructor.fichas'))
    if not tarea:
        flash('No tienes permiso para editar esta tarea.', 'error')
        return redirect(url_for('instructor.tareas', ficha_id=ficha_id))

    ok, mensajes = aplicar_edicion_tarea(
        ficha_id, tarea, request.form, request.files, current_user.id,
    )
    for texto, categoria in mensajes:
        flash(texto, categoria)
    if ok:
        _actualizar_indicadores_carga(ficha_id)
    return redirect(url_for('instructor.tareas', ficha_id=ficha_id))


@instructor_bp.route('/fichas/<int:ficha_id>/tareas/<int:tarea_id>/eliminar', methods=['POST'])
@login_required
def eliminar_tarea(ficha_id, tarea_id):
    """Elimina la tarea con sus entregas y los archivos asociados en disco."""
    ficha, tarea = obtener_tarea_gestionable(ficha_id, tarea_id)
    if not ficha:
        flash('Ficha no encontrada.', 'error')
        return redirect(url_for('instructor.fichas'))
    if not tarea:
        flash('No tienes permiso para eliminar esta tarea.', 'error')
        return redirect(url_for('instructor.tareas', ficha_id=ficha_id))

    titulo = eliminar_tarea_con_archivos(tarea)
    if current_app.config.get('IMPORTACIONES_ASINCRONAS'):
        from app.services.importacion_jobs import encolar_indicadores_ficha
        encolar_indicadores_ficha(ficha_id, current_user.id)
    else:
        actualizar_alertas_ficha(ficha_id)
        actualizar_participacion_ficha(ficha_id)
    flash(f'Tarea "{titulo}" eliminada junto con sus registros.', 'success')
    return redirect(url_for('instructor.tareas', ficha_id=ficha_id))
