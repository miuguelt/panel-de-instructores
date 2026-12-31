"""Torre de Control (4 capas) para Subdirección y Coordinación Académica.

Capas:
1. Resumen ejecutivo (fichas, aprendices activos, instructores, cobertura).
2. Riesgo y Comité (alertas rojas/amarillas, remisiones activas y vencidas).
3. Cobertura operativa (instructores OPS/Planta, ambientes en mantenimiento, horas complementarias).
4. Trazabilidad de fuentes (fichas sin reporte SOFIA o con reporte > 15 días).
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from app.helpers import fecha_hoy_colombia
from app.models.alertas import Alerta
from app.models.ambiente import Ambiente
from app.models.aprendiz import Aprendiz, ESTADOS_ASISTENCIA_Y_SEGUIMIENTO
from app.models.archivo_ficha import ArchivoFichaVersion, TIPO_REPORTE_JUICIOS
from app.models.comite import ESTADOS_ACTIVOS, RemisionComite
from app.models.equipo import EquipoEjecutor
from app.models.ficha import Ficha
from app.models.instructor import (
    Instructor,
    VINCULACION_CONTRATISTA,
    VINCULACION_PLANTA,
)
from app.models.programacion import ActividadComplementariaInstructor, AsignacionProgramacion
from app.services.comite_coordinacion import semaforo_plazo


def construir_torre_control(hoy: date | None = None) -> dict[str, Any]:
    """Calcula en una sola pasada las 4 capas panorámicas del centro de formación."""
    fecha_ref = hoy or fecha_hoy_colombia()
    fichas = Ficha.query.all()
    fichas_activas = [f for f in fichas if not f.fecha_fin or f.fecha_fin >= fecha_ref]

    aprendices_activos = Aprendiz.query.filter(
        Aprendiz.activo.is_(True),
        Aprendiz.estado.in_(ESTADOS_ASISTENCIA_Y_SEGUIMIENTO),
    ).count()
    instructores_activos = Instructor.query.filter(Instructor.activo.is_(True)).all()
    equipos_activos = EquipoEjecutor.query.filter(EquipoEjecutor.activo.is_(True)).count()

    # Capa 2: Riesgo y Comité
    alertas_rojas = Alerta.query.filter_by(estado='activa', nivel='roja').count()
    alertas_amarillas = Alerta.query.filter_by(estado='activa', nivel='amarilla').count()
    remisiones_activas = RemisionComite.query.filter(RemisionComite.estado.in_(ESTADOS_ACTIVOS)).all()
    remisiones_vencidas = sum(1 for r in remisiones_activas if semaforo_plazo(r, fecha_ref)['nivel'] == 'danger')

    # Capa 3: Cobertura operativa
    ops_total = sum(1 for i in instructores_activos if i.tipo_vinculacion == VINCULACION_CONTRATISTA)
    planta_total = sum(1 for i in instructores_activos if i.tipo_vinculacion == VINCULACION_PLANTA)
    ops_por_vencer = sum(
        1 for i in instructores_activos
        if i.tipo_vinculacion == VINCULACION_CONTRATISTA
        and i.contrato_fin is not None
        and fecha_ref <= i.contrato_fin <= fecha_ref + timedelta(days=15)
    )
    ambientes_mantenimiento = Ambiente.query.filter_by(estado='mantenimiento').count()
    ambientes_disponibles = Ambiente.query.filter_by(estado='disponible').count()
    asignaciones_hoy = AsignacionProgramacion.query.filter(
        AsignacionProgramacion.fecha_inicio <= fecha_ref,
        AsignacionProgramacion.fecha_fin >= fecha_ref,
    ).count()
    complementarias_vigentes = ActividadComplementariaInstructor.query.filter(
        ActividadComplementariaInstructor.fecha_inicio <= fecha_ref,
        ActividadComplementariaInstructor.fecha_fin >= fecha_ref,
    ).count()

    # Capa 4: Trazabilidad SOFIA Plus
    sin_reporte = 0
    desactualizadas = 0
    for ficha in fichas_activas:
        ultima = (
            ArchivoFichaVersion.query.filter_by(
                ficha_id=ficha.id,
                tipo=TIPO_REPORTE_JUICIOS,
                estado='procesado',
            )
            .order_by(ArchivoFichaVersion.creado_en.desc())
            .first()
        )
        if ultima is None or ultima.creado_en is None:
            sin_reporte += 1
        elif (fecha_ref - fecha_hoy_colombia(ultima.creado_en)).days > 15:
            desactualizadas += 1

    # Distribución por modalidad
    por_modalidad: dict[str, int] = {}
    for ficha in fichas_activas:
        mod = (getattr(ficha, 'modalidad', None) or 'presencial').capitalize()
        por_modalidad[mod] = por_modalidad.get(mod, 0) + 1

    return {
        'fecha': fecha_ref,
        'capa_ejecutiva': {
            'fichas_totales': len(fichas),
            'fichas_activas': len(fichas_activas),
            'aprendices_activos': aprendices_activos,
            'instructores_activos': len(instructores_activos),
            'equipos_activos': equipos_activos,
            'por_modalidad': por_modalidad,
        },
        'capa_riesgo': {
            'alertas_rojas': alertas_rojas,
            'alertas_amarillas': alertas_amarillas,
            'remisiones_activas': len(remisiones_activas),
            'remisiones_vencidas': remisiones_vencidas,
        },
        'capa_operativa': {
            'ops_total': ops_total,
            'planta_total': planta_total,
            'ops_por_vencer': ops_por_vencer,
            'asignaciones_hoy': asignaciones_hoy,
            'ambientes_disponibles': ambientes_disponibles,
            'ambientes_mantenimiento': ambientes_mantenimiento,
            'complementarias_vigentes': complementarias_vigentes,
        },
        'capa_trazabilidad': {
            'fichas_sin_reporte': sin_reporte,
            'fichas_desactualizadas': desactualizadas,
            'fichas_al_dia': max(0, len(fichas_activas) - sin_reporte - desactualizadas),
        },
    }
