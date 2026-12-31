"""Vista «Mi Jornada Hoy»: resumen diario de un vistazo para el instructor."""

from __future__ import annotations

from datetime import date
from typing import Any

from app.helpers import fecha_hoy_colombia
from app.models.alertas import Alerta
from app.models.ficha import Ficha
from app.models.ficha_instructor import FichaInstructor
from app.models.programacion import AsignacionProgramacion
from app.models.tarea import Entrega, Tarea


def construir_mi_jornada(instructor, hoy: date | None = None) -> dict[str, Any]:
    """Reúne en una sola vista qué tiene programado, pendiente y urgente el instructor hoy."""
    fecha_ref = hoy or fecha_hoy_colombia()
    dia_semana = fecha_ref.weekday()

    asignaciones_rango = (
        AsignacionProgramacion.query.filter(
            AsignacionProgramacion.instructor_id == instructor.id,
            AsignacionProgramacion.fecha_inicio <= fecha_ref,
            AsignacionProgramacion.fecha_fin >= fecha_ref,
        )
        .order_by(AsignacionProgramacion.jornada)
        .all()
    )
    bloques_hoy = [a for a in asignaciones_rango if a.incluye_dia(dia_semana)]

    fichas_titular = {f.id for f in Ficha.query.filter_by(instructor_id=instructor.id).all()}
    fichas_colab = {v.ficha_id for v in FichaInstructor.query.filter_by(instructor_id=instructor.id).all()}
    fichas_ids = fichas_titular | fichas_colab | {a.ficha_id for a in bloques_hoy}

    alertas_rojas = []
    entregas_por_revisar = 0
    if fichas_ids:
        alertas_rojas = (
            Alerta.query.filter(
                Alerta.ficha_id.in_(list(fichas_ids)),
                Alerta.estado == 'activa',
                Alerta.nivel == 'roja',
            )
            .order_by(Alerta.fecha_generada.desc())
            .limit(8)
            .all()
        )
        tareas_ids = [t.id for t in Tarea.query.filter(Tarea.ficha_id.in_(list(fichas_ids))).all()]
        if tareas_ids:
            entregas_por_revisar = Entrega.query.filter(
                Entrega.tarea_id.in_(tareas_ids),
                Entrega.estado_revision == 'pendiente',
            ).count()

    return {
        'fecha': fecha_ref,
        'bloques_hoy': bloques_hoy,
        'total_fichas': len(fichas_ids),
        'alertas_rojas': alertas_rojas,
        'entregas_por_revisar': entregas_por_revisar,
    }
