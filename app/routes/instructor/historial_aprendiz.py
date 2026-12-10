"""Historial del aprendiz visto por el instructor."""
from datetime import datetime

from flask import current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import select
from sqlalchemy.orm import joinedload

from app import db
from app.models.aprendiz import Aprendiz
from app.models.ficha import Ficha
from app.models.grupo import GrupoAprendiz
from app.models.tarea import Entrega, Tarea
from app.services.alertas import notificar_calificacion
from app.services.evaluacion_evidencias import entrega_pertenece_al_aprendiz, leer_evaluaciones
from app.services.historial_aprendiz_contexto import construir_contexto_historial_aprendiz
from app.services.permisos import puede_gestionar_ficha, puede_gestionar_tarea

from . import _actualizar_resumenes_despues_de_evaluar, instructor_bp


@instructor_bp.route('/fichas/<int:ficha_id>/aprendices/<int:aprendiz_id>/historial')
@login_required
def historial_aprendiz(ficha_id, aprendiz_id):
    """Reporte integral del aprendiz con gráficos de rendimiento y accesos directos."""
    ficha = db.session.get(Ficha, ficha_id)
    aprendiz = db.session.get(Aprendiz, aprendiz_id)
    if not puede_gestionar_ficha(ficha) or not aprendiz or aprendiz.ficha_id != ficha_id:
        flash('Aprendiz no encontrado.', 'error')
        return redirect(url_for('instructor.aprendices', ficha_id=ficha_id))

    contexto = construir_contexto_historial_aprendiz(ficha, aprendiz)
    return render_template('instructor/historial_aprendiz.html', **contexto)


@instructor_bp.route('/fichas/<int:ficha_id>/aprendices/<int:aprendiz_id>/evaluar-evidencias', methods=['POST'])
@login_required
def evaluar_evidencias_aprendiz(ficha_id, aprendiz_id):
    """Guarda en un solo envío la calificación de varias evidencias (individuales o grupales) del aprendiz."""
    ficha = db.session.get(Ficha, ficha_id)
    aprendiz = db.session.get(Aprendiz, aprendiz_id)
    if not puede_gestionar_ficha(ficha) or not aprendiz or aprendiz.ficha_id != ficha_id:
        flash('Aprendiz no encontrado.', 'error')
        return redirect(url_for('instructor.aprendices', ficha_id=ficha_id))

    destino = url_for('instructor.historial_aprendiz', ficha_id=ficha_id, aprendiz_id=aprendiz.id) + '#report-tasks'
    evaluaciones, errores = leer_evaluaciones(request.form)
    if not evaluaciones and not errores:
        flash('Selecciona al menos una evidencia para calificar.', 'error')
        return redirect(destino)

    ids = [e['entrega_id'] for e in evaluaciones] + list(errores)
    entregas = {
        entrega.id: entrega
        for entrega in (
            Entrega.query
            .join(Tarea, Entrega.tarea_id == Tarea.id)
            .options(joinedload(Entrega.tarea))
            .filter(Entrega.id.in_(ids), Tarea.ficha_id == ficha_id)
            .all()
        )
    }
    grupos_ids = set(db.session.scalars(
        select(GrupoAprendiz.grupo_id).where(GrupoAprendiz.aprendiz_id == aprendiz.id)
    ))
    validas = all(
        entrega_id in entregas
        and entrega_pertenece_al_aprendiz(entregas[entrega_id], aprendiz.id, grupos_ids)
        and puede_gestionar_tarea(entregas[entrega_id].tarea)
        for entrega_id in ids
    )
    if not validas:
        flash('Una o más evidencias seleccionadas no pertenecen a este aprendiz o no tienes permiso para calificarlas. No se guardó ningún cambio.', 'error')
        return redirect(destino)

    if errores:
        detalle = '; '.join(
            f'«{entregas[entrega_id].tarea.titulo}»: {mensaje}' for entrega_id, mensaje in errores.items()
        )
        flash(f'No se guardó ningún cambio. Revisa las notas: {detalle}', 'error')
        return redirect(destino)

    ahora = datetime.utcnow()
    for evaluacion in evaluaciones:
        entrega = entregas[evaluacion['entrega_id']]
        entrega.calificacion = evaluacion['calificacion']
        entrega.feedback = evaluacion['feedback']
        entrega.estado_revision = evaluacion['estado_revision']
        entrega.calificada = True
        entrega.revisada_en = ahora
        entrega.revisada_por_id = current_user.id
        notificar_calificacion(entrega, ficha_id, commit=False)

    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        current_app.logger.exception('No se pudieron guardar las calificaciones del aprendiz %s.', aprendiz.id)
        flash('No se pudieron guardar las calificaciones. Inténtalo de nuevo.', 'error')
        return redirect(destino)

    grupales = sum(1 for e in evaluaciones if entregas[e['entrega_id']].grupo_id)
    errores_resumen = _actualizar_resumenes_despues_de_evaluar(ficha_id)
    mensaje = f'Se calificaron {len(evaluaciones)} evidencia(s)'
    mensaje += f', {grupales} de ellas grupales.' if grupales else '.'
    flash(mensaje, 'warning' if errores_resumen else 'success')
    if errores_resumen:
        flash(
            'Las calificaciones quedaron guardadas, pero no se pudieron actualizar: '
            + ', '.join(errores_resumen) + '.',
            'warning',
        )
    return redirect(destino)
