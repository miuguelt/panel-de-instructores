"""Vista «Mi Jornada Hoy»: resumen diario accionable para el instructor."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from sqlalchemy import exists

from app.helpers import fecha_hoy_colombia
from app.models.acta import ActaFicha, ESTADO_ACTA_APROBADA
from app.models.alertas import Alerta, PlanMejoramiento
from app.models.archivo_ficha import ArchivoFichaVersion, TIPO_REPORTE_JUICIOS
from app.models.asistencia import JustificacionInasistencia, RegistroAsistencia, SesionAsistencia
from app.models.ficha import Ficha
from app.models.ficha_instructor import FichaInstructor
from app.models.novedades import NovedadAprendiz
from app.models.programacion import AsignacionProgramacion
from app.models.tarea import Entrega, Tarea
from app.services.fase3_productiva import _sumar_dias_habiles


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

    titulares = Ficha.query.filter_by(instructor_id=instructor.id).all()
    fichas_titular = {f.id for f in titulares}
    fichas_colab = {v.ficha_id for v in FichaInstructor.query.filter_by(instructor_id=instructor.id).all()}
    fichas_ids = fichas_titular | fichas_colab | {a.ficha_id for a in bloques_hoy}

    llamados_pendientes = []
    if bloques_hoy:
        tiene_reg = exists().where(RegistroAsistencia.sesion_id == SesionAsistencia.id)
        ses_hoy = SesionAsistencia.query.filter(
            SesionAsistencia.ficha_id.in_([b.ficha_id for b in bloques_hoy]),
            SesionAsistencia.fecha == fecha_ref,
            tiene_reg,
        ).all()
        for b in bloques_hoy:
            if not any(s.ficha_id == b.ficha_id and (s.jornada == b.jornada or not s.jornada) for s in ses_hoy):
                llamados_pendientes.append(b)

    alertas_rojas = []
    entregas_por_revisar = 0
    entregas_fuera_sla = 0
    entregas_fuera_sla_lista: list[dict[str, Any]] = []
    justificaciones_pendientes = 0
    planes_por_revisar = 0
    novedades_pendientes = 0
    pendientes_documentales: list[dict[str, Any]] = []

    if fichas_ids:
        lista_ids = list(fichas_ids)
        alertas_rojas = (
            Alerta.query.filter(
                Alerta.ficha_id.in_(lista_ids),
                Alerta.estado == 'activa',
                Alerta.nivel == 'roja',
            )
            .order_by(Alerta.fecha_generada.desc())
            .limit(8)
            .all()
        )
        tareas = Tarea.query.filter(Tarea.ficha_id.in_(lista_ids)).all()
        tareas_map = {t.id: t for t in tareas}
        if tareas_map:
            pend_lista = Entrega.query.filter(
                Entrega.tarea_id.in_(list(tareas_map)),
                Entrega.estado_revision == 'pendiente',
            ).all()
            entregas_por_revisar = len(pend_lista)
            tareas_atrasadas: dict[int, int] = {}
            for ent in pend_lista:
                t = tareas_map[ent.tarea_id]
                base = ent.fecha_entrega.date() if ent.fecha_entrega else fecha_ref
                if fecha_ref > _sumar_dias_habiles(base, t.sla_revision_dias_habiles or 2):
                    entregas_fuera_sla += 1
                    tareas_atrasadas[t.id] = tareas_atrasadas.get(t.id, 0) + 1
            for tid, n in tareas_atrasadas.items():
                entregas_fuera_sla_lista.append({'tarea': tareas_map[tid], 'cantidad': n})

        justificaciones_pendientes = JustificacionInasistencia.query.filter(
            JustificacionInasistencia.ficha_id.in_(lista_ids),
            JustificacionInasistencia.estado == 'en_revision',
        ).count()
        planes_por_revisar = PlanMejoramiento.query.filter(
            PlanMejoramiento.ficha_id.in_(lista_ids),
            PlanMejoramiento.anulado_en.is_(None),
            PlanMejoramiento.estado == 'pendiente',
            PlanMejoramiento.evidencia_url.isnot(None),
        ).count()
        novedades_pendientes = NovedadAprendiz.query.filter(
            NovedadAprendiz.ficha_id.in_(lista_ids),
            NovedadAprendiz.estado == 'solicitada',
        ).count()

    limite_acta = fecha_ref - timedelta(days=90)
    for ficha in titulares:
        ultima = (
            ArchivoFichaVersion.query.filter_by(
                ficha_id=ficha.id, tipo=TIPO_REPORTE_JUICIOS, estado='procesado',
            )
            .order_by(ArchivoFichaVersion.creado_en.desc())
            .first()
        )
        if ultima is None or ultima.creado_en is None or (fecha_ref - fecha_hoy_colombia(ultima.creado_en)).days > 15:
            pendientes_documentales.append({
                'ficha': ficha,
                'motivo': 'Reporte SOFIA desactualizado (> 15 días)' if ultima else 'Sin reporte SOFIA cargado',
                'url': f'/instructor/fichas/{ficha.id}/aprendices',
            })
        acta_ok = ActaFicha.query.filter(
            ActaFicha.ficha_id == ficha.id,
            ActaFicha.estado == ESTADO_ACTA_APROBADA,
            ActaFicha.es_vigente.is_(True),
            ActaFicha.fecha_reunion >= limite_acta,
        ).first()
        if acta_ok is None:
            pendientes_documentales.append({
                'ficha': ficha,
                'motivo': 'Sin acta aprobada en los últimos 90 días',
                'url': f'/instructor/fichas/{ficha.id}/formatos',
            })

    return {
        'fecha': fecha_ref,
        'bloques_hoy': bloques_hoy,
        'llamados_pendientes': llamados_pendientes,
        'total_fichas': len(fichas_ids),
        'alertas_rojas': alertas_rojas,
        'entregas_por_revisar': entregas_por_revisar,
        'entregas_fuera_sla': entregas_fuera_sla,
        'entregas_fuera_sla_lista': entregas_fuera_sla_lista,
        'justificaciones_pendientes': justificaciones_pendientes,
        'planes_por_revisar': planes_por_revisar,
        'novedades_pendientes': novedades_pendientes,
        'pendientes_documentales': pendientes_documentales,
    }
