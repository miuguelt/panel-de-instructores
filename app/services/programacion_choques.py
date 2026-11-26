"""Detección detallada de choques, jornadas libres y construcción de mensajes."""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy.orm import joinedload

from app.models.programacion import JORNADAS, AsignacionProgramacion
from app.services.programacion_base import _Rango, fechas_de_asignacion


def _asignaciones_solapadas_instructor(
    instructor_id: int,
    fecha_inicio: date,
    fecha_fin: date,
    excluir_id: int | None = None,
) -> list[AsignacionProgramacion]:
    consulta = (
        AsignacionProgramacion.query
        .options(joinedload(AsignacionProgramacion.ficha))
        .filter(
            AsignacionProgramacion.instructor_id == instructor_id,
            AsignacionProgramacion.fecha_inicio <= fecha_fin,
            AsignacionProgramacion.fecha_fin >= fecha_inicio,
        )
    )
    if excluir_id:
        consulta = consulta.filter(AsignacionProgramacion.id != excluir_id)
    return consulta.order_by(AsignacionProgramacion.fecha_inicio, AsignacionProgramacion.id).all()


def choques_desde_existentes(
    existentes: list[AsignacionProgramacion],
    fecha_inicio: date,
    fecha_fin: date,
    fechas_solicitadas: set[date],
    jornada: str,
) -> list[tuple[date, AsignacionProgramacion]]:
    """Filtra en memoria los choques exactos de fechas en la jornada dada."""
    choques: list[tuple[date, AsignacionProgramacion]] = []
    for otra in existentes:
        if otra.jornada != jornada:
            continue
        for fecha in fechas_de_asignacion(otra, fecha_inicio, fecha_fin):
            if fecha in fechas_solicitadas:
                choques.append((fecha, otra))
    return sorted(choques, key=lambda par: (par[0], par[1].id or 0))


def detectar_choques(datos: dict[str, Any], excluir_id: int | None = None) -> list[tuple[date, AsignacionProgramacion]]:
    """Fechas en que el instructor ya tiene otra asignación en la misma jornada."""
    consulta = AsignacionProgramacion.query.filter(
        AsignacionProgramacion.instructor_id == datos['instructor_id'],
        AsignacionProgramacion.jornada == datos['jornada'],
        AsignacionProgramacion.fecha_inicio <= datos['fecha_fin'],
        AsignacionProgramacion.fecha_fin >= datos['fecha_inicio'],
    )
    if excluir_id:
        consulta = consulta.filter(AsignacionProgramacion.id != excluir_id)
    existentes = consulta.options(joinedload(AsignacionProgramacion.ficha)).all()
    if not existentes:
        return []
    nuevas = set(fechas_de_asignacion(_Rango(datos)))
    return choques_desde_existentes(
        existentes, datos['fecha_inicio'], datos['fecha_fin'], nuevas, datos['jornada'],
    )


def jornadas_libres_en_rango(
    instructor_id: int,
    fecha_inicio: date,
    fecha_fin: date,
    dias_semana: int,
    excluir_id: int | None = None,
    existentes: list[AsignacionProgramacion] | None = None,
) -> list[str]:
    """Jornadas sin ningún choque en todo el rango solicitado."""
    fechas_set = set(fechas_de_asignacion(_Rango({
        'fecha_inicio': fecha_inicio, 'fecha_fin': fecha_fin, 'dias_semana': dias_semana,
    })))
    registros = existentes if existentes is not None else _asignaciones_solapadas_instructor(
        instructor_id, fecha_inicio, fecha_fin, excluir_id=excluir_id,
    )
    ocupadas = set()
    for otra in registros:
        if otra.jornada in ocupadas:
            continue
        if any(f in fechas_set for f in fechas_de_asignacion(otra, fecha_inicio, fecha_fin)):
            ocupadas.add(otra.jornada)
    return [clave for clave in JORNADAS if clave not in ocupadas]


def _serializar_choque(fecha: date, otra: AsignacionProgramacion) -> dict[str, Any]:
    return {
        'fecha': fecha.isoformat(),
        'fecha_texto': fecha.strftime('%d/%m/%Y'),
        'asignacion_id': otra.id,
        'ficha_id': otra.ficha_id,
        'ficha_codigo': otra.ficha.codigo if otra.ficha else None,
        'programa': otra.ficha.nombre_programa if otra.ficha else None,
        'competencia': otra.competencia,
        'etiqueta_competencia': otra.etiqueta_competencia,
        'jornada': otra.jornada,
        'jornada_etiqueta': otra.jornada_etiqueta,
    }


def detalle_choques(
    datos: dict[str, Any],
    choques: list[tuple[date, AsignacionProgramacion]],
    excluir_id: int | None = None,
    existentes: list[AsignacionProgramacion] | None = None,
) -> dict[str, Any]:
    """Estructura serializable con fechas en choque, fechas libres, ocupantes y jornadas libres."""
    fechas_solicitadas = fechas_de_asignacion(_Rango(datos))
    fechas_choque = sorted({fecha for fecha, _ in choques})
    choque_set = set(fechas_choque)
    fechas_libres = [fecha for fecha in fechas_solicitadas if fecha not in choque_set]
    jornadas_libres = jornadas_libres_en_rango(
        datos['instructor_id'], datos['fecha_inicio'], datos['fecha_fin'], datos['dias_semana'],
        excluir_id=excluir_id, existentes=existentes,
    )
    choques_lista = [_serializar_choque(fecha, otra) for fecha, otra in choques]
    ocupantes = list({
        item['asignacion_id']: {
            'asignacion_id': item['asignacion_id'],
            'ficha_id': item['ficha_id'],
            'ficha_codigo': item['ficha_codigo'],
            'competencia': item['competencia'],
            'etiqueta_competencia': item['etiqueta_competencia'],
        }
        for item in choques_lista
    }.values())
    return {
        'fechas_choque': [f.isoformat() for f in fechas_choque],
        'fechas_choque_texto': [f.strftime('%d/%m/%Y') for f in fechas_choque],
        'fechas_libres': [f.isoformat() for f in fechas_libres],
        'fechas_libres_texto': [f.strftime('%d/%m/%Y') for f in fechas_libres],
        'fechas_solicitadas': [f.isoformat() for f in fechas_solicitadas],
        'jornadas_libres': jornadas_libres,
        'jornadas_libres_etiquetas': [JORNADAS[j] for j in jornadas_libres],
        'choques': choques_lista,
        'ocupado_por': ocupantes,
    }


def mensaje_choque(choques: list[tuple[date, AsignacionProgramacion]], detalle: dict[str, Any] | None = None) -> str:
    """Construye el mensaje legible de conflicto para el usuario."""
    fecha, otra = choques[0]
    ficha = otra.ficha.codigo if otra.ficha else 'otra ficha'
    extra = f' y {len(choques) - 1} día(s) más' if len(choques) > 1 else ''
    partes = [
        f'El instructor ya está programado el {fecha.strftime("%d/%m/%Y")} en la jornada de la '
        f'{otra.jornada_etiqueta.lower()} (ficha {ficha}, {otra.etiqueta_competencia[:60]}){extra}.'
    ]
    if detalle is not None:
        etiquetas = detalle.get('jornadas_libres_etiquetas') or []
        if etiquetas:
            partes.append(f"Jornadas libres en esas fechas: {', '.join(etiquetas)}.")
        else:
            partes.append('No tiene jornadas libres en esas fechas.')
    partes.append('Cambia la jornada, los días o las fechas.')
    return ' '.join(partes)
