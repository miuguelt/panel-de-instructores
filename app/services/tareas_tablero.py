"""Helpers de contexto y edición para las vistas de tareas del instructor."""

from __future__ import annotations

from datetime import datetime

from flask import current_app
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import joinedload, selectinload

from app import db
from app.models.corte import Corte
from app.models.ficha_instructor import FichaInstructor
from app.models.grupo import Grupo
from app.models.tarea import MODALIDAD_EVIDENCIA, Tarea
from app.services.archivos import ArchivoService, ErrorArchivo
from app.services.cortes import cortes_visibles
from app.services.metricas_tareas import resumir_panorama_tareas, resumir_plazos
from app.services.permisos import puede_crear_tarea_en_corte, tareas_visibles
from app.services.tareas import (
    DatosTareaInvalidos,
    agrupar_tareas_por_corte_e_instructor,
    agrupar_tareas_por_instructor,
    guardar_material_apoyo,
    leer_datos_tarea,
)
from app.services.trabajos_grupales import DatosAsignacionTareaInvalidos, validar_destinatarios_tarea


def construir_contexto_tablero_tareas(ficha, corte, corte_id, modo_todos, usuario_id, filtro_instructor):
    """Construye el contexto completo para renderizar tareas.html."""
    ficha_id = ficha.id
    instructor_filtro_id = None
    ver_todas = filtro_instructor == 'todas'
    if filtro_instructor not in ('mias', 'todas'):
        try:
            instructor_filtro_id = int(filtro_instructor)
        except ValueError:
            pass

    lista_tareas = tareas_visibles(
        ficha_id,
        corte_id=corte_id,
        ver_todas=ver_todas,
        instructor_id=instructor_filtro_id,
    ).options(
        joinedload(Tarea.creador), joinedload(Tarea.corte), selectinload(Tarea.grupos),
    ).order_by(Tarea.creada_en.desc()).all()

    instructores_ficha = [ficha.instructor]
    for fi in ficha.instructores_asociados.options(joinedload(FichaInstructor.instructor)).all():
        if fi.instructor and fi.instructor.id != ficha.instructor_id and fi.instructor not in instructores_ficha:
            instructores_ficha.append(fi.instructor)

    cortes_lista = cortes_visibles(ficha_id).order_by(Corte.fecha_inicio.desc(), Corte.id.desc()).all()
    now = datetime.utcnow()
    grupos_instructor = agrupar_tareas_por_instructor(lista_tareas, current_user_id=usuario_id, ahora=now)
    grupos = agrupar_tareas_por_corte_e_instructor(lista_tareas, cortes_lista, ahora=now) if (modo_todos or ver_todas) else None
    cortes_editables = [c for c in cortes_lista if puede_crear_tarea_en_corte(c, ficha)] if modo_todos else []

    from app.services.recomendaciones import CAT_TAREAS, obtener_recomendaciones_ficha
    recomendaciones_tareas = obtener_recomendaciones_ficha(ficha_id, instructor_id=usuario_id, categorias={CAT_TAREAS})

    panorama_tareas = resumir_panorama_tareas(ficha_id, lista_tareas)
    metricas_resumen = resumir_plazos(lista_tareas)
    metricas_resumen['por_calificar'] = sum(
        panorama_tareas[t.id]['pendientes']
        for t in lista_tareas
        if getattr(t, 'modalidad', MODALIDAD_EVIDENCIA) == MODALIDAD_EVIDENCIA
    )

    return {
        'ficha': ficha,
        'tareas': lista_tareas,
        'now': now,
        'cortes': cortes_lista,
        'corte_actual': corte,
        'modo_todos': modo_todos,
        'cortes_editables': cortes_editables,
        'grupos': grupos,
        'grupos_instructor': grupos_instructor,
        'metricas_resumen': metricas_resumen,
        'panorama_tareas': panorama_tareas,
        'puede_editar_corte': puede_crear_tarea_en_corte(corte, ficha),
        'filtro_instructor': filtro_instructor,
        'instructores_ficha': instructores_ficha,
        'recomendaciones_tareas': recomendaciones_tareas,
        'grupos_ficha': Grupo.query.filter_by(ficha_id=ficha_id, activo=True).order_by(Grupo.nombre).all(),
    }


def aplicar_edicion_tarea(ficha_id, tarea, form, files, usuario_id):
    """Valida y persiste la edición de una tarea. Devuelve lista de mensajes flash (texto, categoría) y ok."""
    mensajes = []
    try:
        datos = leer_datos_tarea(form)
        es_grupal, grupos_destino = validar_destinatarios_tarea(
            ficha_id,
            form.get('tipo_asignacion', 'individual'),
            datos['modalidad'],
            form.getlist('grupos_ids[]'),
        )
    except (DatosTareaInvalidos, DatosAsignacionTareaInvalidos) as exc:
        return False, [(str(exc), 'error')]

    tiene_entregas = tarea.entregas.count() > 0
    if tiene_entregas and (
        es_grupal != tarea.es_grupal
        or {grupo.id for grupo in grupos_destino} != {grupo.id for grupo in tarea.grupos}
    ):
        mensajes.append((
            'No se puede cambiar la asignación individual o grupal cuando ya hay entregas. '
            'El resto de los cambios sí se guardó.',
            'error',
        ))
        es_grupal = tarea.es_grupal
        grupos_destino = list(tarea.grupos)
    if tiene_entregas and datos['modalidad'] != tarea.modalidad:
        mensajes.append((
            'No se puede cambiar la modalidad de una tarea que ya tiene registros. '
            'El resto de los cambios sí se guardó.',
            'error',
        ))
        datos['modalidad'] = tarea.modalidad
        datos['requiere_archivo'] = tarea.modalidad == MODALIDAD_EVIDENCIA and 'requiere_archivo' in form

    material_anterior = tarea.material_apoyo_url
    material_nuevo = None
    archivo_material = files.get('material_apoyo')
    if archivo_material and archivo_material.filename:
        try:
            material_nuevo = guardar_material_apoyo(archivo_material, ficha_id, usuario_id)
        except ErrorArchivo as exc:
            return False, [(str(exc), 'error')]

    quitar_material = 'quitar_material' in form
    for campo, valor in datos.items():
        setattr(tarea, campo, valor)
    tarea.es_grupal = es_grupal
    tarea.grupos = grupos_destino
    if material_nuevo:
        tarea.material_apoyo_url = material_nuevo
    elif quitar_material:
        tarea.material_apoyo_url = None
    tarea.actualizada_en = datetime.utcnow()
    try:
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        if material_nuevo:
            ArchivoService.eliminar(material_nuevo)
        current_app.logger.exception('No se pudo actualizar la tarea con su material.')
        return False, [('No fue posible actualizar la tarea. El material anterior se conserva; vuelva a intentarlo.', 'error')]

    if material_anterior and (material_nuevo or quitar_material):
        ArchivoService.eliminar(material_anterior)
    mensajes.append((f'Tarea "{tarea.titulo}" actualizada.', 'success'))
    return True, mensajes
