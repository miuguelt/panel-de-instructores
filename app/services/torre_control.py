"""Torre de Control (4 capas + drill-down y alcance) para Subdirección, Coordinación y Líderes.

Capas:
1. Resumen ejecutivo (fichas, aprendices activos, instructores, equipos, estrategia).
2. Riesgo y Comité (alertas rojas/amarillas, remisiones activas y vencidas).
3. Cobertura operativa (instructores OPS/Planta, ambientes en mantenimiento, horas complementarias).
4. Trazabilidad de fuentes (fichas sin reporte SOFIA o con reporte > 15 días, sin N+1).
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from sqlalchemy import func

from app import db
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
from app.services.permisos import alcance_coordinador, fichas_en_alcance


def construir_torre_control(
    hoy: date | None = None,
    usuario: Instructor | None = None,
    filtros: dict[str, Any] | None = None,
    ver_todo: bool = False,
) -> dict[str, Any]:
    """Calcula las 4 capas panorámicas sin consultas N+1, respetando alcance si hay usuario."""
    fecha_ref = hoy or fecha_hoy_colombia()
    if usuario is not None:
        alcance = alcance_coordinador(usuario)
        fichas = fichas_en_alcance(usuario, ver_todo=ver_todo, filtros=filtros)
    else:
        alcance = {'restringido': False, 'equipos_ids': set(), 'sedes': set(), 'es_lider_solo': False}
        fichas = Ficha.query.all()

    fichas_activas = [f for f in fichas if not f.fecha_fin or f.fecha_fin >= fecha_ref]
    ficha_ids = [f.id for f in fichas]
    activas_ids = [f.id for f in fichas_activas]

    if ficha_ids:
        aprendices_activos = Aprendiz.query.filter(
            Aprendiz.ficha_id.in_(ficha_ids),
            Aprendiz.activo.is_(True),
            Aprendiz.estado.in_(ESTADOS_ASISTENCIA_Y_SEGUIMIENTO),
        ).count()
        alertas_rojas = Alerta.query.filter(
            Alerta.ficha_id.in_(ficha_ids), Alerta.estado == 'activa', Alerta.nivel == 'roja',
        ).count()
        alertas_amarillas = Alerta.query.filter(
            Alerta.ficha_id.in_(ficha_ids), Alerta.estado == 'activa', Alerta.nivel == 'amarilla',
        ).count()
        remisiones_activas = RemisionComite.query.filter(
            RemisionComite.ficha_id.in_(ficha_ids), RemisionComite.estado.in_(ESTADOS_ACTIVOS),
        ).all()
        asignaciones_hoy = AsignacionProgramacion.query.filter(
            AsignacionProgramacion.ficha_id.in_(ficha_ids),
            AsignacionProgramacion.fecha_inicio <= fecha_ref,
            AsignacionProgramacion.fecha_fin >= fecha_ref,
        ).count()
    else:
        aprendices_activos = alertas_rojas = alertas_amarillas = asignaciones_hoy = 0
        remisiones_activas = []

    remisiones_vencidas = sum(1 for r in remisiones_activas if semaforo_plazo(r, fecha_ref)['nivel'] == 'danger')

    if usuario is not None and alcance['restringido'] and not ver_todo:
        eq_ids = alcance['equipos_ids']
        instructores_activos = (
            Instructor.query.filter(Instructor.activo.is_(True), Instructor.equipo_id.in_(eq_ids)).all()
            if eq_ids else []
        )
        equipos_activos = len(eq_ids)
    else:
        instructores_activos = Instructor.query.filter(Instructor.activo.is_(True)).all()
        equipos_activos = EquipoEjecutor.query.filter(EquipoEjecutor.activo.is_(True)).count()

    ops_total = sum(1 for i in instructores_activos if i.tipo_vinculacion == VINCULACION_CONTRATISTA)
    planta_total = sum(1 for i in instructores_activos if i.tipo_vinculacion == VINCULACION_PLANTA)
    ops_por_vencer_lista = [
        i for i in instructores_activos
        if i.tipo_vinculacion == VINCULACION_CONTRATISTA
        and i.contrato_fin is not None
        and fecha_ref <= i.contrato_fin <= fecha_ref + timedelta(days=15)
    ]
    ambientes_mant_lista = Ambiente.query.filter_by(estado='mantenimiento').order_by(Ambiente.nombre.asc()).all()
    ambientes_disponibles = Ambiente.query.filter_by(estado='disponible').count()
    inst_ids = [i.id for i in instructores_activos]
    complementarias_vigentes = (
        ActividadComplementariaInstructor.query.filter(
            ActividadComplementariaInstructor.instructor_id.in_(inst_ids),
            ActividadComplementariaInstructor.fecha_inicio <= fecha_ref,
            ActividadComplementariaInstructor.fecha_fin >= fecha_ref,
        ).count()
        if inst_ids else 0
    )

    # Capa 4: Trazabilidad SOFIA Plus en una sola consulta agrupada (sin N+1)
    ultimas_map: dict[int, Any] = {}
    if activas_ids:
        for fid, ts in (
            db.session.query(ArchivoFichaVersion.ficha_id, func.max(ArchivoFichaVersion.creado_en))
            .filter(
                ArchivoFichaVersion.ficha_id.in_(activas_ids),
                ArchivoFichaVersion.tipo == TIPO_REPORTE_JUICIOS,
                ArchivoFichaVersion.estado == 'procesado',
            )
            .group_by(ArchivoFichaVersion.ficha_id)
            .all()
        ):
            if ts is not None:
                ultimas_map[int(fid)] = ts

    sin_reporte_lista: list[Ficha] = []
    desactualizadas_lista: list[dict[str, Any]] = []
    for ficha in fichas_activas:
        ultima_ts = ultimas_map.get(ficha.id)
        if ultima_ts is None:
            sin_reporte_lista.append(ficha)
        else:
            dias = (fecha_ref - fecha_hoy_colombia(ultima_ts)).days
            if dias > 15:
                desactualizadas_lista.append({'ficha': ficha, 'dias': dias})

    por_modalidad: dict[str, int] = {}
    por_estrategia: dict[str, int] = {}
    for ficha in fichas_activas:
        mod = (getattr(ficha, 'modalidad', None) or 'presencial').capitalize()
        por_modalidad[mod] = por_modalidad.get(mod, 0) + 1
        est = ficha.etiqueta_estrategia
        por_estrategia[est] = por_estrategia.get(est, 0) + 1

    return {
        'fecha': fecha_ref,
        'alcance': alcance,
        'capa_ejecutiva': {
            'fichas_totales': len(fichas),
            'fichas_activas': len(fichas_activas),
            'aprendices_activos': aprendices_activos,
            'instructores_activos': len(instructores_activos),
            'equipos_activos': equipos_activos,
            'por_modalidad': por_modalidad,
            'por_estrategia': por_estrategia,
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
            'ops_por_vencer': len(ops_por_vencer_lista),
            'asignaciones_hoy': asignaciones_hoy,
            'ambientes_disponibles': ambientes_disponibles,
            'ambientes_mantenimiento': len(ambientes_mant_lista),
            'complementarias_vigentes': complementarias_vigentes,
        },
        'capa_trazabilidad': {
            'fichas_sin_reporte': len(sin_reporte_lista),
            'fichas_desactualizadas': len(desactualizadas_lista),
            'fichas_al_dia': max(0, len(fichas_activas) - len(sin_reporte_lista) - len(desactualizadas_lista)),
        },
        'drilldown': {
            'ops_por_vencer': ops_por_vencer_lista,
            'ambientes_mantenimiento': ambientes_mant_lista,
            'fichas_sin_reporte': sin_reporte_lista,
            'fichas_desactualizadas': desactualizadas_lista,
        },
    }
