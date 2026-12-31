"""Acciones atómicas del tablero interactivo: intercambio, duplicación, días libres y deshacer."""

from __future__ import annotations

from collections import OrderedDict
from datetime import date, timedelta
from typing import Any

from app import db
from app.models.ficha import Ficha
from app.models.instructor import Instructor
from app.models.programacion import MASCARA_LUNES_A_VIERNES, AsignacionProgramacion
from app.services import programacion_instructores as pi
from app.services.programacion_base import (
    ErrorProgramacion,
    _Rango,
    dias_desde_mascara,
    fechas_de_asignacion,
    mascara_desde_dias,
    parsear_booleano,
    parsear_fecha,
    validar_cruce_de_equipo,
)
from app.services.programacion_choques import (
    detalle_choques,
    detalle_choques_ficha,
    detectar_choques,
    detectar_choques_ficha,
    mensaje_choque,
    mensaje_choque_ficha,
)


def _datos_desde_asignacion(asig: AsignacionProgramacion, instructor_id: int, permitir_traslape: bool) -> dict[str, Any]:
    return {
        'instructor_id': instructor_id,
        'ficha_id': asig.ficha_id,
        'competencia': asig.competencia,
        'es_apoyo_transversal': bool(asig.es_apoyo_transversal),
        'permitir_traslape_ficha': bool(permitir_traslape),
        'ambiente_id': asig.ambiente_id,
        'permitir_compartir_ambiente': bool(getattr(asig, 'permitir_compartir_ambiente', False)),
        'motivo_ambiente_compartido': getattr(asig, 'motivo_ambiente_compartido', None),
        'fecha_inicio': asig.fecha_inicio,
        'fecha_fin': asig.fecha_fin,
        'dias_semana': asig.dias_semana,
        'jornada': asig.jornada,
        'horas_sesion': asig.horas_sesion,
        'observacion': asig.observacion,
    }


def intercambiar_asignaciones(
    asig_a: AsignacionProgramacion,
    asig_b: AsignacionProgramacion,
    *,
    permitir_traslape_ficha: Any = False,
) -> dict[str, Any]:
    """Intercambia los instructores de dos asignaciones de forma atómica."""
    if asig_a.id == asig_b.id:
        raise ErrorProgramacion('Elige dos asignaciones distintas para intercambiar.')
    if asig_a.instructor_id == asig_b.instructor_id:
        raise ErrorProgramacion('Las dos asignaciones ya pertenecen al mismo instructor.')

    inst_a = asig_a.instructor or db.session.get(Instructor, asig_a.instructor_id)
    inst_b = asig_b.instructor or db.session.get(Instructor, asig_b.instructor_id)
    ficha_a = asig_a.ficha or db.session.get(Ficha, asig_a.ficha_id)
    ficha_b = asig_b.ficha or db.session.get(Ficha, asig_b.ficha_id)
    for inst_id in sorted({inst_a.id, inst_b.id}):
        db.session.query(Instructor.id).filter_by(id=inst_id).with_for_update().first()

    validar_cruce_de_equipo(inst_b, ficha_a, asig_a.competencia, es_apoyo_transversal=bool(asig_a.es_apoyo_transversal))
    validar_cruce_de_equipo(inst_a, ficha_b, asig_b.competencia, es_apoyo_transversal=bool(asig_b.es_apoyo_transversal))

    permitir = parsear_booleano(permitir_traslape_ficha)
    excluir = {asig_a.id, asig_b.id}
    datos_a = _datos_desde_asignacion(asig_a, inst_b.id, permitir or asig_a.permitir_traslape_ficha)
    datos_b = _datos_desde_asignacion(asig_b, inst_a.id, permitir or asig_b.permitir_traslape_ficha)

    for datos_item in (datos_a, datos_b):
        choques = detectar_choques(datos_item, excluir_ids=excluir)
        if choques:
            det = detalle_choques(datos_item, choques)
            raise ErrorProgramacion(mensaje_choque(choques, det), codigo='choque', detalle=det)
        if not datos_item['permitir_traslape_ficha']:
            choques_f = detectar_choques_ficha(datos_item, excluir_ids=excluir)
            if choques_f:
                det_f = detalle_choques_ficha(datos_item, choques_f)
                raise ErrorProgramacion(mensaje_choque_ficha(choques_f), codigo='choque_ficha', detalle=det_f)

    asig_a.instructor_id = inst_b.id
    asig_b.instructor_id = inst_a.id
    if permitir:
        asig_a.permitir_traslape_ficha = True
        asig_b.permitir_traslape_ficha = True
    db.session.commit()
    pi.sincronizar_competencia(asig_a.ficha_id, asig_a.competencia)
    pi.sincronizar_competencia(asig_b.ficha_id, asig_b.competencia)
    return {'asignacion_a': asig_a, 'asignacion_b': asig_b}


def duplicar_asignacion(
    asignacion: AsignacionProgramacion,
    fecha_inicio: Any,
    fecha_fin: Any,
    *,
    instructor_id: Any = None,
    jornada: str | None = None,
    dias_semana: Any = None,
    permitir_traslape_ficha: Any = False,
    observacion: str | None = None,
    creado_por_id: int | None = None,
) -> AsignacionProgramacion:
    """Crea una copia de la asignación en el rango, instructor o jornada indicados."""
    datos = {
        'instructor_id': instructor_id or asignacion.instructor_id,
        'ficha_id': asignacion.ficha_id,
        'competencia': asignacion.competencia or '',
        'es_apoyo_transversal': bool(asignacion.es_apoyo_transversal),
        'permitir_traslape_ficha': parsear_booleano(permitir_traslape_ficha),
        'ambiente_id': asignacion.ambiente_id,
        'permitir_compartir_ambiente': bool(getattr(asignacion, 'permitir_compartir_ambiente', False)),
        'motivo_ambiente_compartido': getattr(asignacion, 'motivo_ambiente_compartido', None),
        'fecha_inicio': fecha_inicio,
        'fecha_fin': fecha_fin,
        'dias_semana': dias_semana if dias_semana not in (None, '', []) else asignacion.dias_semana,
        'jornada': jornada or asignacion.jornada,
        'horas_sesion': asignacion.horas_sesion,
        'observacion': asignacion.observacion if observacion is None else observacion,
        'modo': 'semanas',
    }
    return pi.guardar_asignacion(datos, creado_por_id=creado_por_id)


def guardar_solo_dias_libres(datos: dict[str, Any], creado_por_id: int | None) -> dict[str, Any]:
    """Crea asignaciones únicamente en los días hábiles sin conflicto del rango solicitado."""
    limpio = pi.validar_datos(datos)
    solicitadas = fechas_de_asignacion(_Rango(limpio))
    if not solicitadas:
        raise ErrorProgramacion('Las fechas y días elegidos no incluyen ningún día hábil.')
    choques = detectar_choques(limpio)
    choques_ficha = [] if limpio['permitir_traslape_ficha'] else detectar_choques_ficha(limpio)
    ocupadas = {f for f, _ in choques} | {f for f, _ in choques_ficha}
    libres = [f for f in solicitadas if f not in ocupadas]
    if not libres:
        raise ErrorProgramacion('No quedan días hábiles libres en ese tramo.', codigo='sin_dias_libres')

    por_semana: OrderedDict[date, list[date]] = OrderedDict()
    for dia in libres:
        lunes = dia - timedelta(days=dia.weekday())
        por_semana.setdefault(lunes, []).append(dia)

    creadas: list[AsignacionProgramacion] = []
    for dias_sem in por_semana.values():
        mascara = mascara_desde_dias([d.weekday() for d in dias_sem])
        payload = {
            **limpio,
            'fecha_inicio': min(dias_sem).isoformat(),
            'fecha_fin': max(dias_sem).isoformat(),
            'dias_semana': dias_desde_mascara(mascara),
            'modo': 'semanas',
        }
        creadas.append(pi.guardar_asignacion(payload, creado_por_id=creado_por_id))
    return {
        'asignaciones': creadas,
        'fechas_omitidas': [f.isoformat() for f in solicitadas if f in ocupadas],
    }


def _recrear_desde_snapshot(snap: dict[str, Any], creado_por_id: int | None) -> AsignacionProgramacion:
    datos = {
        'instructor_id': snap.get('instructor_id'),
        'ficha_id': snap.get('ficha_id'),
        'competencia': snap.get('competencia') or '',
        'es_apoyo_transversal': bool(snap.get('es_apoyo_transversal')),
        'permitir_traslape_ficha': bool(snap.get('permitir_traslape_ficha')),
        'ambiente_id': snap.get('ambiente_id'),
        'permitir_compartir_ambiente': bool(snap.get('permitir_compartir_ambiente')),
        'motivo_ambiente_compartido': snap.get('motivo_ambiente_compartido'),
        'fecha_inicio': snap.get('fecha_inicio'),
        'fecha_fin': snap.get('fecha_fin'),
        'dias_semana': snap.get('dias_semana') or MASCARA_LUNES_A_VIERNES,
        'jornada': snap.get('jornada') or 'manana',
        'horas_sesion': snap.get('horas_sesion'),
        'observacion': snap.get('observacion') or '',
        'modo': 'semanas',
    }
    return pi.guardar_asignacion(datos, creado_por_id=creado_por_id)


def _limpiar_ids(ids: list[Any], autorizar_asig_fn) -> None:
    for aid in ids:
        asig = db.session.get(AsignacionProgramacion, int(aid))
        if asig is None:
            continue
        autorizar_asig_fn(asig)
        pi.eliminar_asignacion(asig)


def ejecutar_deshacer(
    operacion: dict[str, Any],
    creado_por_id: int | None,
    *,
    autorizar_asig_fn,
    autorizar_datos_fn,
) -> dict[str, Any]:
    """Revierte una operación reciente del tablero con validación y autorización completas."""
    tipo = (operacion or {}).get('tipo')
    if tipo == 'eliminar_ids':
        _limpiar_ids(operacion.get('ids') or [], autorizar_asig_fn)
        return {'mensaje': 'Deshiciste la última programación.', 'asignacion': None}

    if tipo == 'restaurar_snapshot':
        snap = operacion.get('snapshot') or {}
        if not parsear_fecha(snap.get('fecha_inicio')) or not parsear_fecha(snap.get('fecha_fin')):
            raise ErrorProgramacion('No fue posible restaurar el estado anterior.')
        _limpiar_ids(operacion.get('eliminar_ids') or [], autorizar_asig_fn)
        autorizar_datos_fn(snap)
        asig = db.session.get(AsignacionProgramacion, int(operacion.get('asignacion_id') or 0))
        if asig is not None:
            autorizar_asig_fn(asig)
            restaurada = pi.guardar_asignacion(
                {**snap, 'modo': 'semanas', 'competencia': snap.get('competencia') or ''},
                creado_por_id=creado_por_id,
                asignacion=asig,
            )
        else:
            restaurada = _recrear_desde_snapshot(snap, creado_por_id)
        return {'mensaje': 'Restauraste el estado anterior de la asignación.', 'asignacion': restaurada}

    if tipo == 'recrear_snapshots':
        snapshots = operacion.get('snapshots') or []
        if not snapshots:
            raise ErrorProgramacion('No hay datos para deshacer la eliminación.')
        creadas = []
        for snap in snapshots:
            autorizar_datos_fn(snap)
            creadas.append(_recrear_desde_snapshot(snap, creado_por_id))
        return {'mensaje': 'Restauraste la asignación eliminada.', 'asignacion': creadas[0]}

    if tipo == 'deshacer_intercambio':
        asig_a = db.session.get(AsignacionProgramacion, int(operacion.get('asignacion_a_id') or 0))
        asig_b = db.session.get(AsignacionProgramacion, int(operacion.get('asignacion_b_id') or 0))
        if not asig_a or not asig_b:
            raise ErrorProgramacion('No se encontraron las asignaciones para revertir el intercambio.')
        autorizar_asig_fn(asig_a)
        autorizar_asig_fn(asig_b)
        intercambiar_asignaciones(
            asig_a, asig_b,
            permitir_traslape_ficha=operacion.get('permitir_traslape_ficha', False),
        )
        return {'mensaje': 'Revertiste el intercambio de instructores.', 'asignacion': asig_a}

    raise ErrorProgramacion('No hay ninguna acción reciente compatible para deshacer.')
