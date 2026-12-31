"""Reporte mensual de ejecución OPS (pactadas vs programadas vs ejecutadas) y exportación Excel."""

from __future__ import annotations

import io
from calendar import monthrange
from datetime import date
from typing import Any

from openpyxl import Workbook
from sqlalchemy import exists
from sqlalchemy.orm import joinedload

from app.models.asistencia import RegistroAsistencia, SesionAsistencia
from app.models.instructor import VINCULACION_CONTRATISTA, Instructor
from app.models.programacion import HORAS_POR_JORNADA, AsignacionProgramacion
from app.services.programacion_horas import evaluar_mes_contratista, formatear_horas, horas_de_asignacion
from app.services.reporte_coordinacion import _hoja

_MESES = (
    'enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio',
    'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre',
)

COLUMNAS_REPORTE_OPS = (
    'Instructor', 'Equipo', 'Vigencia contrato', 'Horas pactadas', 'Horas programadas',
    'Horas ejecutadas', 'Saldo por ejecutar', 'Ejecución (%)', 'Estado',
)


def _vigencia_texto(instructor: Instructor) -> str:
    ini = instructor.contrato_inicio.strftime('%d/%m/%Y') if instructor.contrato_inicio else 'Sin inicio'
    fin = instructor.contrato_fin.strftime('%d/%m/%Y') if instructor.contrato_fin else 'Sin cierre'
    return f'{ini} – {fin}'


def _horas_ejecutadas_sesion(sesion: SesionAsistencia, asigs: list[AsignacionProgramacion]) -> float:
    for asig in asigs:
        if (
            asig.ficha_id == sesion.ficha_id
            and asig.fecha_inicio <= sesion.fecha <= asig.fecha_fin
            and (not sesion.jornada or asig.jornada == sesion.jornada)
        ):
            return horas_de_asignacion(asig)
    return float(HORAS_POR_JORNADA.get(sesion.jornada or 'manana', 6.0))


def construir_reporte_ops_mensual(
    anio: int,
    mes: int,
    equipo_id: int | None = None,
) -> dict[str, Any]:
    """Calcula el balance mensual OPS cruzando contrato, programación y sesiones con asistencia."""
    mes_seguro = min(max(int(mes), 1), 12)
    anio_seguro = int(anio)
    dias_mes = monthrange(anio_seguro, mes_seguro)[1]
    desde = date(anio_seguro, mes_seguro, 1)
    hasta = date(anio_seguro, mes_seguro, dias_mes)

    consulta = Instructor.query.options(joinedload(Instructor.equipo)).filter(
        Instructor.activo.is_(True),
        Instructor.tipo_vinculacion == VINCULACION_CONTRATISTA,
    )
    if equipo_id:
        consulta = consulta.filter(Instructor.equipo_id == equipo_id)
    instructores = consulta.order_by(Instructor.nombre).all()
    ids = [i.id for i in instructores]

    asigs_por_inst: dict[int, list[AsignacionProgramacion]] = {i: [] for i in ids}
    sesiones_por_inst: dict[int, list[SesionAsistencia]] = {i: [] for i in ids}
    if ids:
        for asig in (
            AsignacionProgramacion.query.filter(
                AsignacionProgramacion.instructor_id.in_(ids),
                AsignacionProgramacion.fecha_inicio <= hasta,
                AsignacionProgramacion.fecha_fin >= desde,
            ).all()
        ):
            asigs_por_inst[asig.instructor_id].append(asig)

        tiene_registro = exists().where(RegistroAsistencia.sesion_id == SesionAsistencia.id)
        for sesion in (
            SesionAsistencia.query.filter(
                SesionAsistencia.registrado_por_id.in_(ids),
                SesionAsistencia.fecha >= desde,
                SesionAsistencia.fecha <= hasta,
                tiene_registro,
            ).all()
        ):
            sesiones_por_inst[sesion.registrado_por_id].append(sesion)

    filas: list[dict[str, Any]] = []
    tot_pact = tot_prog = tot_ejec = 0.0
    for inst in instructores:
        asigs = asigs_por_inst[inst.id]
        ev = evaluar_mes_contratista(inst, asigs, desde)
        ejecutadas = round(sum(_horas_ejecutadas_sesion(s, asigs) for s in sesiones_por_inst[inst.id]), 2)
        pactadas = ev['horas_minimo']
        programadas = ev['horas_programadas']
        saldo = round(pactadas - ejecutadas, 2)
        pct = round(100 * ejecutadas / pactadas) if pactadas > 0 else (100 if ejecutadas > 0 else 0)
        tot_pact += pactadas
        tot_prog += programadas
        tot_ejec += ejecutadas
        filas.append({
            'instructor': inst,
            'equipo_nombre': inst.equipo.nombre if inst.equipo else 'Sin equipo',
            'vigencia_texto': _vigencia_texto(inst),
            'pactadas': pactadas,
            'pactadas_texto': formatear_horas(pactadas),
            'programadas': programadas,
            'programadas_texto': formatear_horas(programadas),
            'ejecutadas': ejecutadas,
            'ejecutadas_texto': formatear_horas(ejecutadas),
            'saldo': saldo,
            'saldo_texto': formatear_horas(saldo),
            'porcentaje_ejecucion': pct,
            'sesiones_con_registro': len(sesiones_por_inst[inst.id]),
            'estado': ev['estado'],
            'etiqueta': ev['etiqueta'],
            'tono': ev['tono'],
        })

    return {
        'anio': anio_seguro,
        'mes': mes_seguro,
        'mes_nombre': _MESES[mes_seguro - 1].capitalize(),
        'desde': desde,
        'hasta': hasta,
        'filas': filas,
        'resumen': {
            'contratistas': len(filas),
            'pactadas': round(tot_pact, 2),
            'pactadas_texto': formatear_horas(tot_pact),
            'programadas': round(tot_prog, 2),
            'programadas_texto': formatear_horas(tot_prog),
            'ejecutadas': round(tot_ejec, 2),
            'ejecutadas_texto': formatear_horas(tot_ejec),
            'saldo': round(tot_pact - tot_ejec, 2),
            'saldo_texto': formatear_horas(round(tot_pact - tot_ejec, 2)),
        },
    }


def exportar_reporte_ops_excel(reporte: dict[str, Any]) -> bytes:
    """Exporta el reporte mensual OPS en formato Excel (.xlsx)."""
    libro = Workbook()
    datos = [
        (
            f['instructor'].nombre,
            f['equipo_nombre'],
            f['vigencia_texto'],
            f['pactadas'],
            f['programadas'],
            f['ejecutadas'],
            f['saldo'],
            f"{f['porcentaje_ejecucion']}%",
            f['etiqueta'],
        )
        for f in reporte['filas']
    ]
    titulo = f"Ejecucion OPS {reporte['mes_nombre']} {reporte['anio']}"[:31]
    _hoja(libro, titulo, COLUMNAS_REPORTE_OPS, datos, primera=True)
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()
