"""Indicadores de ocupación de ambientes y cumplimiento de llamados a lista."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from app.models.ambiente import NovedadAmbiente
from app.models.asistencia import SesionAsistencia
from app.models.programacion import JORNADAS
from app.services.ambientes_catalogo import listar_ambientes
from app.services.ambientes_horarios import (
    ORDEN_JORNADAS,
    asignaciones_efectivas_en_rango,
    construir_ocupacion_dia,
    reservas_activas_en_rango,
    sesiones_con_ambiente_en_rango,
)
from app.services.control_jornada import fichas_alcance_control_jornada
from app.services.festivos import es_festivo_colombia
from app.services.programacion_base import fechas_de_asignacion


def _orden_ocupacion(item: dict[str, Any]) -> tuple[float, str]:
    return (-(item['porcentaje'] or 0.0), item['ambiente'].nombre)


def _clasificar_uso(porcentaje: float | None) -> tuple[str, str]:
    if porcentaje is None:
        return 'sin_datos', 'Sin datos'
    if porcentaje >= 85.0:
        return 'saturado', 'Saturado'
    if porcentaje >= 40.0:
        return 'optimo', 'Uso óptimo'
    return 'subutilizado', 'Subutilizado'


def construir_indicadores_ambientes(
    usuario,
    fecha_desde: date,
    fecha_hasta: date,
    *,
    sede: str | None = None,
) -> dict[str, Any]:
    """Calcula métricas de ocupación por ambiente/jornada/sede y cumplimiento de llamado a lista."""
    ambientes = listar_ambientes(sede=sede, incluir_inactivos=False)
    dias_habiles = []
    cursor = fecha_desde
    while cursor <= fecha_hasta:
        if cursor.weekday() <= 5 and not es_festivo_colombia(cursor):
            dias_habiles.append(cursor)
        cursor += timedelta(days=1)

    asigs = asignaciones_efectivas_en_rango(fecha_desde, fecha_hasta)
    reservas = reservas_activas_en_rango(fecha_desde, fecha_hasta)
    sesiones = sesiones_con_ambiente_en_rango(fecha_desde, fecha_hasta)

    amb_ids = {a.id for a in ambientes}
    sesiones_por_id = {s.id: s for s in sesiones}
    franjas_posibles_por_amb = len(dias_habiles) * len(ORDEN_JORNADAS)
    ocupadas_amb: dict[int, int] = {a.id: 0 for a in ambientes}
    ocupadas_jornada: dict[str, int] = {j: 0 for j in ORDEN_JORNADAS}
    total_cruces = 0
    total_cambios = 0

    for d_habil in dias_habiles:
        oc = construir_ocupacion_dia(
            d_habil,
            asigs_rango=asigs,
            reservas_rango=reservas,
            sesiones_rango=sesiones,
        )
        total_cruces += sum(1 for c in oc['cruces'] if not sede or c['ambiente_id'] in amb_ids)
        if not sede:
            total_cambios += len(oc['cambios_hoy'])
        else:
            for cambio in oc['cambios_hoy']:
                ses_c = sesiones_por_id.get(cambio['sesion_id'])
                if ses_c and (ses_c.ambiente_id in amb_ids or ses_c.ambiente_programado_id in amb_ids):
                    total_cambios += 1
        for amb in ambientes:
            for j in ORDEN_JORNADAS:
                if oc['celdas'].get((amb.id, j)):
                    ocupadas_amb[amb.id] += 1
                    ocupadas_jornada[j] += 1

    detalle_ambientes = []
    por_sede: dict[str, dict[str, int]] = {}
    for amb in ambientes:
        ocup = ocupadas_amb[amb.id]
        pct = round((ocup / franjas_posibles_por_amb) * 100, 1) if franjas_posibles_por_amb > 0 else None
        estado_uso, etiqueta_uso = _clasificar_uso(pct)
        detalle_ambientes.append({
            'ambiente': amb,
            'ocupadas': ocup,
            'posibles': franjas_posibles_por_amb,
            'porcentaje': pct,
            'estado_uso': estado_uso,
            'etiqueta_uso': etiqueta_uso,
        })
        clave_sede = amb.sede or 'Sin sede'
        bucket = por_sede.setdefault(clave_sede, {'ocupadas': 0, 'posibles': 0, 'ambientes': 0})
        bucket['ocupadas'] += ocup
        bucket['posibles'] += franjas_posibles_por_amb
        bucket['ambientes'] += 1

    detalle_ambientes.sort(key=_orden_ocupacion)
    resumen_sedes = [
        {
            'sede': nombre,
            'ambientes': datos['ambientes'],
            'ocupadas': datos['ocupadas'],
            'posibles': datos['posibles'],
            'porcentaje': round((datos['ocupadas'] / datos['posibles']) * 100, 1) if datos['posibles'] > 0 else None,
        }
        for nombre, datos in sorted(por_sede.items())
    ]
    total_jornada_posible = len(ambientes) * len(dias_habiles)
    resumen_jornadas = [
        {
            'jornada': j,
            'etiqueta': JORNADAS[j],
            'ocupadas': ocupadas_jornada[j],
            'posibles': total_jornada_posible,
            'porcentaje': round((ocupadas_jornada[j] / total_jornada_posible) * 100, 1) if total_jornada_posible > 0 else None,
        }
        for j in ORDEN_JORNADAS
    ]

    fichas_alcance = {f.id for f in fichas_alcance_control_jornada(usuario)}
    bloques_prog: set[tuple[int, date, str]] = set()
    for a in asigs:
        if a.ficha_id not in fichas_alcance:
            continue
        if sede:
            amb_ef = a.ambiente_efectivo
            if not amb_ef or amb_ef.id not in amb_ids:
                continue
        for f_d in fechas_de_asignacion(a, fecha_desde, fecha_hasta):
            bloques_prog.add((a.ficha_id, f_d, a.jornada))
    if fichas_alcance:
        from app.models.asistencia import RegistroAsistencia
        from app import db
        sesiones_alcance = SesionAsistencia.query.filter(
            SesionAsistencia.ficha_id.in_(fichas_alcance),
            SesionAsistencia.fecha >= fecha_desde,
            SesionAsistencia.fecha <= fecha_hasta,
            db.exists().where(RegistroAsistencia.sesion_id == SesionAsistencia.id),
        ).all()
    else:
        sesiones_alcance = []
    cubiertos = 0
    for fid, f_d, j in bloques_prog:
        if any(s.ficha_id == fid and s.fecha == f_d and (s.jornada == j or not s.jornada) for s in sesiones_alcance):
            cubiertos += 1
    pct_llamado = round((cubiertos / len(bloques_prog)) * 100, 1) if bloques_prog else None

    total_ocup = sum(ocupadas_amb.values())
    total_posible = franjas_posibles_por_amb * len(ambientes)
    reservas_alcance = [r for r in reservas if not sede or r.ambiente_id in amb_ids]
    if sede:
        if amb_ids:
            novedades_abiertas = NovedadAmbiente.query.filter(
                NovedadAmbiente.ambiente_id.in_(amb_ids),
                NovedadAmbiente.estado != 'resuelta',
            ).count()
            novedades_resueltas = NovedadAmbiente.query.filter(
                NovedadAmbiente.ambiente_id.in_(amb_ids),
                NovedadAmbiente.estado == 'resuelta',
            ).count()
        else:
            novedades_abiertas = 0
            novedades_resueltas = 0
    else:
        novedades_abiertas = NovedadAmbiente.query.filter(NovedadAmbiente.estado != 'resuelta').count()
        novedades_resueltas = NovedadAmbiente.query.filter(NovedadAmbiente.estado == 'resuelta').count()

    return {
        'desde': fecha_desde,
        'hasta': fecha_hasta,
        'dias_habiles': len(dias_habiles),
        'ocupacion_global': round((total_ocup / total_posible) * 100, 1) if total_posible > 0 else None,
        'detalle_ambientes': detalle_ambientes,
        'resumen_sedes': resumen_sedes,
        'resumen_jornadas': resumen_jornadas,
        'total_cruces': total_cruces,
        'total_reservas': len(reservas_alcance),
        'total_cambios_ambiente': total_cambios,
        'novedades_abiertas': novedades_abiertas,
        'novedades_resueltas': novedades_resueltas,
        'llamado_lista': {
            'programados': len(bloques_prog),
            'llamados': cubiertos,
            'pendientes': len(bloques_prog) - cubiertos,
            'porcentaje': pct_llamado,
        },
    }

