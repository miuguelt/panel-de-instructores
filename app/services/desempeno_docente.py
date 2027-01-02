"""Productividad y cumplimiento docente integral (Planta + OPS) con resguardo de anonimato."""

from __future__ import annotations

import io
from calendar import monthrange
from collections import defaultdict
from datetime import date, timedelta
from typing import Any

from openpyxl import Workbook
from sqlalchemy import exists, func
from sqlalchemy.orm import joinedload

from app import db
from app.helpers import fecha_hoy_colombia
from app.models.archivo_ficha import ArchivoFichaVersion, TIPO_REPORTE_JUICIOS
from app.models.asistencia import RegistroAsistencia, SesionAsistencia
from app.models.fase3_institucional import PlanEni
from app.models.ficha import Ficha
from app.models.instructor import (
    HORAS_PLANTA_DIRECTAS_SEMANA,
    Instructor,
    VINCULACION_CONTRATISTA,
    VINCULACION_PLANTA,
)
from app.models.programacion import AsignacionProgramacion
from app.models.tarea import Entrega, Tarea
from app.services.fase3_institucional import resumen_encuesta_docente
from app.services.fase3_productiva import _sumar_dias_habiles
from app.services.festivos import es_festivo_colombia
from app.services.programacion_base import fechas_de_asignacion, lunes_de
from app.services.programacion_complementarias import (
    TOPE_COMPLEMENTARIAS_SEMANA,
    horas_complementarias_en_semana,
)
from app.services.programacion_horas import evaluar_mes_contratista, formatear_horas, horas_en_rango
from app.services.programacion_ops_reporte import _MESES, _horas_ejecutadas_sesion
from app.services.reporte_coordinacion import _hoja

MINIMO_RESPUESTAS_ENCUESTA = 5
COLUMNAS_DOCENTES = (
    'Instructor', 'Vinculación', 'Equipo', 'Horas pactadas', 'Horas programadas',
    'Horas ejecutadas', 'Complementarias', 'Puntualidad llamado (%)',
    'Entregas pendientes', 'Fuera SLA (2 d)', 'SOFIA al día (%)', 'Plan ENI (%)',
    'Encuesta anónima',
)


def _dias_habiles_mes(desde: date, hasta: date) -> int:
    total = 0
    cursor = desde
    while cursor <= hasta:
        if cursor.weekday() <= 5 and not es_festivo_colombia(cursor):
            total += 1
        cursor += timedelta(days=1)
    return total


def _meta_planta_mes(dias_habiles: int) -> tuple[float, float]:
    semanas = dias_habiles / 6.0 if dias_habiles > 0 else 0.0
    return (
        round(HORAS_PLANTA_DIRECTAS_SEMANA * semanas, 1),
        round(TOPE_COMPLEMENTARIAS_SEMANA * semanas, 1),
    )


def _encuestas_por_instructor(periodo: str | None) -> dict[int, dict[str, Any]]:
    """Agrupa encuesta docente por instructor garantizando mínimo 5 respuestas."""
    filas = resumen_encuesta_docente(periodo=periodo)
    agregado: dict[int, dict[str, Any]] = {}
    for item in filas:
        iid = int(item['instructor_id'])
        bucket = agregado.setdefault(iid, {'respuestas': 0, 'suma': 0.0})
        n = int(item['respuestas'])
        bucket['respuestas'] += n
        bucket['suma'] += float(item['promedio_general']) * n
    resultado: dict[int, dict[str, Any]] = {}
    for iid, b in agregado.items():
        n = b['respuestas']
        if n >= MINIMO_RESPUESTAS_ENCUESTA:
            resultado[iid] = {
                'respuestas': n,
                'promedio': round(b['suma'] / n, 2),
                'protegida': False,
            }
        else:
            resultado[iid] = {
                'respuestas': n,
                'promedio': None,
                'protegida': n > 0,
            }
    return resultado


def _complementarias_mes(instructor_id: int, desde: date, hasta: date) -> float:
    cursor = lunes_de(desde)
    fin = lunes_de(hasta)
    total = 0.0
    while cursor <= fin:
        total += horas_complementarias_en_semana(instructor_id, cursor)['efectivas']
        cursor += timedelta(days=7)
    return round(total, 1)


def _avance_eni_por_instructor(inst_ids: list[int], vigencia: int) -> dict[int, float | None]:
    if not inst_ids:
        return {}
    meta_map: dict[int, int] = defaultdict(int)
    cump_map: dict[int, int] = defaultdict(int)
    for plan in PlanEni.query.filter(PlanEni.instructor_id.in_(inst_ids), PlanEni.vigencia == vigencia).all():
        meta_map[plan.instructor_id] += int(plan.horas_meta or 0)
        cump_map[plan.instructor_id] += int(plan.horas_cumplidas or 0)
    return {
        iid: (round(min(cump_map[iid] / meta_map[iid] * 100, 100.0), 1) if meta_map[iid] > 0 else None)
        for iid in meta_map
    }


def _sofia_por_instructor(inst_ids: list[int], fecha_ref: date) -> dict[int, float | None]:
    if not inst_ids:
        return {}
    fichas = Ficha.query.filter(Ficha.instructor_id.in_(inst_ids)).all()
    if not fichas:
        return {}
    ficha_ids = [f.id for f in fichas]
    ultimas = {
        int(fid): ts
        for fid, ts in (
            db.session.query(ArchivoFichaVersion.ficha_id, func.max(ArchivoFichaVersion.creado_en))
            .filter(
                ArchivoFichaVersion.ficha_id.in_(ficha_ids),
                ArchivoFichaVersion.tipo == TIPO_REPORTE_JUICIOS,
                ArchivoFichaVersion.estado == 'procesado',
            )
            .group_by(ArchivoFichaVersion.ficha_id)
            .all()
        )
        if ts is not None
    }
    tot_map: dict[int, int] = defaultdict(int)
    ok_map: dict[int, int] = defaultdict(int)
    for f in fichas:
        tot_map[f.instructor_id] += 1
        ts = ultimas.get(f.id)
        if ts is not None and (fecha_ref - fecha_hoy_colombia(ts)).days <= 15:
            ok_map[f.instructor_id] += 1
    return {iid: round(ok_map[iid] / tot * 100, 1) for iid, tot in tot_map.items() if tot > 0}


def _sla_por_instructor(inst_ids: list[int], fecha_ref: date) -> tuple[dict[int, int], dict[int, int]]:
    pendientes_map: dict[int, int] = defaultdict(int)
    fuera_map: dict[int, int] = defaultdict(int)
    if not inst_ids:
        return pendientes_map, fuera_map
    tareas = (
        db.session.query(Tarea.id, Tarea.instructor_id, Tarea.sla_revision_dias_habiles)
        .filter(Tarea.instructor_id.in_(inst_ids))
        .all()
    )
    if not tareas:
        return pendientes_map, fuera_map
    meta = {int(tid): (int(iid), int(sla or 2)) for tid, iid, sla in tareas}
    for tid, f_ent in (
        db.session.query(Entrega.tarea_id, Entrega.fecha_entrega)
        .filter(Entrega.tarea_id.in_(list(meta)), Entrega.calificada.is_(False))
        .all()
    ):
        iid, sla = meta[int(tid)]
        pendientes_map[iid] += 1
        base = f_ent.date() if f_ent else fecha_ref
        if fecha_ref > _sumar_dias_habiles(base, sla):
            fuera_map[iid] += 1
    return pendientes_map, fuera_map


def construir_reporte_docente_integral(
    anio: int,
    mes: int,
    *,
    instructores: list[Instructor] | None = None,
    hoy: date | None = None,
    incluir_encuesta: bool = True,
) -> dict[str, Any]:
    """Consolida productividad mensual Planta + OPS sin ranking ni exposición de n < 5."""
    fecha_ref = hoy or fecha_hoy_colombia()
    mes_ok = min(max(int(mes), 1), 12)
    anio_ok = int(anio)
    desde = date(anio_ok, mes_ok, 1)
    hasta = date(anio_ok, mes_ok, monthrange(anio_ok, mes_ok)[1])
    dias_hab = _dias_habiles_mes(desde, hasta)
    meta_planta_dir, meta_planta_comp = _meta_planta_mes(dias_hab)

    if instructores is None:
        lista_inst = (
            Instructor.query.options(joinedload(Instructor.equipo))
            .filter(Instructor.activo.is_(True))
            .order_by(Instructor.nombre.asc())
            .all()
        )
    else:
        lista_inst = sorted(instructores, key=lambda i: (i.nombre or '').casefold())

    inst_ids = [i.id for i in lista_inst]
    asigs_map: dict[int, list[AsignacionProgramacion]] = defaultdict(list)
    ses_map: dict[int, list[SesionAsistencia]] = defaultdict(list)
    if inst_ids:
        for a in AsignacionProgramacion.query.filter(
            AsignacionProgramacion.instructor_id.in_(inst_ids),
            AsignacionProgramacion.fecha_inicio <= hasta,
            AsignacionProgramacion.fecha_fin >= desde,
        ).all():
            asigs_map[a.instructor_id].append(a)
        tiene_reg = exists().where(RegistroAsistencia.sesion_id == SesionAsistencia.id)
        for s in SesionAsistencia.query.filter(
            SesionAsistencia.registrado_por_id.in_(inst_ids),
            SesionAsistencia.fecha >= desde,
            SesionAsistencia.fecha <= hasta,
            tiene_reg,
        ).all():
            ses_map[s.registrado_por_id].append(s)

    pend_sla, fuera_sla = _sla_por_instructor(inst_ids, fecha_ref)
    sofia_map = _sofia_por_instructor(inst_ids, fecha_ref)
    eni_map = _avance_eni_por_instructor(inst_ids, anio_ok)
    encuesta_map = _encuestas_por_instructor(None) if incluir_encuesta else {}

    filas: list[dict[str, Any]] = []
    tot_ejec = tot_pact = 0.0
    for inst in lista_inst:
        asigs = asigs_map[inst.id]
        sesiones = ses_map[inst.id]
        ejecutadas = round(sum(_horas_ejecutadas_sesion(s, asigs) for s in sesiones), 2)
        comp = _complementarias_mes(inst.id, desde, hasta) if inst.tipo_vinculacion == VINCULACION_PLANTA else 0.0

        if inst.tipo_vinculacion == VINCULACION_CONTRATISTA:
            ev = evaluar_mes_contratista(inst, asigs, desde)
            pactadas = float(ev['horas_minimo'])
            programadas = float(ev['horas_programadas'])
            meta_comp = 0.0
        elif inst.tipo_vinculacion == VINCULACION_PLANTA:
            pactadas = meta_planta_dir
            programadas = horas_en_rango(asigs, desde, hasta)
            meta_comp = meta_planta_comp
        else:
            pactadas = 0.0
            programadas = horas_en_rango(asigs, desde, hasta)
            meta_comp = 0.0

        # Puntualidad llamado a lista en el mes
        bloques_prog: set[tuple[int, date, str]] = set()
        for a in asigs:
            for d_prog in fechas_de_asignacion(a, desde, min(hasta, fecha_ref)):
                bloques_prog.add((a.ficha_id, d_prog, a.jornada))
        cubiertos = sum(
            1 for fid, d_p, j_p in bloques_prog
            if any(s.ficha_id == fid and s.fecha == d_p and (s.jornada == j_p or not s.jornada) for s in sesiones)
        )
        pct_llamado = round(cubiertos / len(bloques_prog) * 100, 1) if bloques_prog else None
        enc = encuesta_map.get(inst.id, {'respuestas': 0, 'promedio': None, 'protegida': False})

        tot_pact += pactadas
        tot_ejec += ejecutadas
        filas.append({
            'instructor': inst,
            'equipo_nombre': inst.equipo.nombre if inst.equipo else 'Sin equipo',
            'pactadas': pactadas,
            'pactadas_texto': formatear_horas(pactadas) if pactadas > 0 else 'Sin meta',
            'programadas': programadas,
            'programadas_texto': formatear_horas(programadas),
            'ejecutadas': ejecutadas,
            'ejecutadas_texto': formatear_horas(ejecutadas),
            'complementarias': comp,
            'meta_complementarias': meta_comp,
            'porcentaje_ejecucion': round(ejecutadas / pactadas * 100, 1) if pactadas > 0 else None,
            'puntualidad_llamado': pct_llamado,
            'entregas_pendientes': pend_sla.get(inst.id, 0),
            'entregas_fuera_sla': fuera_sla.get(inst.id, 0),
            'sofia_al_dia_pct': sofia_map.get(inst.id),
            'plan_eni_pct': eni_map.get(inst.id),
            'encuesta_respuestas': enc['respuestas'],
            'encuesta_promedio': enc['promedio'],
            'encuesta_protegida': enc['protegida'],
        })

    return {
        'anio': anio_ok,
        'mes': mes_ok,
        'mes_nombre': _MESES[mes_ok - 1].capitalize(),
        'dias_habiles': dias_hab,
        'filas': filas,
        'resumen': {
            'instructores': len(filas),
            'planta': sum(1 for i in lista_inst if i.tipo_vinculacion == VINCULACION_PLANTA),
            'ops': sum(1 for i in lista_inst if i.tipo_vinculacion == VINCULACION_CONTRATISTA),
            'pactadas_texto': formatear_horas(tot_pact),
            'ejecutadas_texto': formatear_horas(tot_ejec),
            'porcentaje_ejecucion': round(tot_ejec / tot_pact * 100, 1) if tot_pact > 0 else None,
            'fuera_sla_total': sum(f['entregas_fuera_sla'] for f in filas),
        },
    }


def construir_autodiagnostico_instructor(
    instructor: Instructor,
    anio: int | None = None,
    mes: int | None = None,
    hoy: date | None = None,
) -> dict[str, Any]:
    """Devuelve únicamente el autodiagnóstico propio del instructor autenticado."""
    fecha_ref = hoy or fecha_hoy_colombia()
    reporte = construir_reporte_docente_integral(
        anio or fecha_ref.year,
        mes or fecha_ref.month,
        instructores=[instructor],
        hoy=fecha_ref,
        incluir_encuesta=True,
    )
    return {
        'anio': reporte['anio'],
        'mes': reporte['mes'],
        'mes_nombre': reporte['mes_nombre'],
        'fila': reporte['filas'][0],
    }


def exportar_reporte_docente_xlsx(reporte: dict[str, Any]) -> bytes:
    """Exporta el reporte integral Planta + OPS a Excel respetando n >= 5."""
    libro = Workbook()
    datos = [
        (
            f['instructor'].nombre,
            f['instructor'].vinculacion_etiqueta,
            f['equipo_nombre'],
            f['pactadas'],
            f['programadas'],
            f['ejecutadas'],
            f['complementarias'],
            f['puntualidad_llamado'] if f['puntualidad_llamado'] is not None else 'Sin datos',
            f['entregas_pendientes'],
            f['entregas_fuera_sla'],
            f['sofia_al_dia_pct'] if f['sofia_al_dia_pct'] is not None else 'Sin datos',
            f['plan_eni_pct'] if f['plan_eni_pct'] is not None else 'Sin datos',
            (
                f"{f['encuesta_promedio']} ({f['encuesta_respuestas']} resp.)"
                if f['encuesta_promedio'] is not None
                else ('Protegida (<5 resp.)' if f['encuesta_protegida'] else 'Sin datos')
            ),
        )
        for f in reporte['filas']
    ]
    titulo = f"Docentes {reporte['mes_nombre']} {reporte['anio']}"[:31]
    _hoja(libro, titulo, COLUMNAS_DOCENTES, datos, primera=True)
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()
