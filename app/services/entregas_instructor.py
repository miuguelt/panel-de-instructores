"""Helpers de contexto y evaluación en bloque para entregas del instructor."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime

from flask import current_app

from app import db
from app.models.aprendiz import Aprendiz, ESTADOS_EN_FORMACION
from app.models.insignia import Insignia, InsigniaOtorgada
from app.models.tarea import Entrega, Tarea
from app.services.alertas import notificar_calificacion
from app.services.permisos import puede_gestionar_tarea
from app.services.tareas import obtener_planes_de_tarea, obtener_prorrogas_tarea


def construir_contexto_entregas(tarea, ficha, aprendiz_enfocado_id):
    """Arma el contexto completo para renderizar entregas.html."""
    entregas = (
        Entrega.query
        .join(Tarea, Entrega.tarea_id == Tarea.id)
        .join(Aprendiz, Entrega.aprendiz_id == Aprendiz.id)
        .filter(
            Entrega.tarea_id == tarea.id,
            Tarea.ficha_id == ficha.id,
            Aprendiz.ficha_id == ficha.id,
        )
        .order_by(Entrega.fecha_entrega.desc(), Entrega.id.desc())
        .all()
    )
    entregas_map = {}
    entregas_grupo_map = {}
    for entrega in entregas:
        entregas_map.setdefault(entrega.aprendiz_id, entrega)
        if entrega.grupo_id:
            entregas_grupo_map.setdefault(entrega.grupo_id, entrega)
    aprendices = Aprendiz.query_en_formacion(ficha.id).order_by(Aprendiz.apellidos).all()

    otorgamientos = InsigniaOtorgada.query.join(Insignia).filter(
        Insignia.ficha_id == ficha.id,
    ).order_by(InsigniaOtorgada.fecha_obtencion.desc()).all()
    insignias_map = defaultdict(list)
    for ot in otorgamientos:
        insignias_map[ot.aprendiz_id].append(ot.insignia)

    return {
        'tarea': tarea,
        'ficha': ficha,
        'aprendices': aprendices,
        'entregas_map': entregas_map,
        'entregas_grupo_map': entregas_grupo_map,
        'insignias_map': insignias_map,
        'prorrogas_map': obtener_prorrogas_tarea(tarea.id),
        'planes_map': obtener_planes_de_tarea(tarea.id),
        'aprendiz_enfocado_id': aprendiz_enfocado_id,
        'corte_actual': tarea.corte,
        'puede_editar_tarea': puede_gestionar_tarea(tarea),
    }


def aplicar_evaluacion_bloque(tarea, ficha, form, usuario_id, validar_calificacion_fn):
    """Valida y persiste la evaluación en bloque de varias entregas de una tarea."""
    entrega_ids = set()
    for valor in form.getlist('entrega_ids'):
        try:
            entrega_ids.add(int(valor))
        except (TypeError, ValueError):
            continue

    calificacion, error_calificacion = validar_calificacion_fn(
        form.get('calificacion_general'), obligatoria=True,
    )
    feedback = form.get('feedback_general', '').strip()
    estado_revision = form.get('estado_revision_general', 'aprobada')
    if estado_revision not in ('aprobada', 'rechazada'):
        estado_revision = 'aprobada'

    if not entrega_ids:
        return False, 'Selecciona al menos una entrega para evaluar.', 'error', 0
    if error_calificacion:
        return False, error_calificacion, 'error', 0

    entregas = (
        Entrega.query
        .join(Aprendiz, Entrega.aprendiz_id == Aprendiz.id)
        .filter(
            Entrega.tarea_id == tarea.id,
            Entrega.id.in_(entrega_ids),
            Aprendiz.ficha_id == ficha.id,
            Aprendiz.estado.in_(ESTADOS_EN_FORMACION),
        )
        .all()
    )
    if len(entregas) != len(entrega_ids):
        return False, 'Una o más entregas seleccionadas no pertenecen a esta tarea o ya no están disponibles.', 'error', 0

    ahora = datetime.utcnow()
    for entrega in entregas:
        entrega.calificacion = calificacion
        entrega.feedback = feedback or None
        entrega.estado_revision = estado_revision
        entrega.calificada = True
        entrega.revisada_en = ahora
        entrega.revisada_por_id = usuario_id
        notificar_calificacion(entrega, ficha.id, commit=False)

    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        current_app.logger.exception('No se pudieron guardar las evaluaciones masivas de la tarea %s.', tarea.id)
        return False, 'No se pudieron guardar las evaluaciones. Inténtalo de nuevo.', 'error', 0

    return True, f'Se evaluaron {len(entregas)} entrega(s) correctamente.', 'success', len(entregas)
