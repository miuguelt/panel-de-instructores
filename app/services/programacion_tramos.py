"""Operaciones atómicas por tramos sobre asignaciones: liberar tramo o reemplazar instructor."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from app import db
from app.models.ficha import Ficha
from app.models.instructor import Instructor
from app.models.programacion import AsignacionProgramacion
from app.services.programacion_base import (
    ErrorProgramacion,
    _Rango,
    fechas_de_asignacion,
    parsear_booleano,
    parsear_fecha,
    validar_cruce_de_equipo,
)
from app.services.programacion_choques import detalle_choques, detectar_choques, mensaje_choque
from app.services.programacion_instructores import sincronizar_competencia


def _tiene_dias_activos(fecha_inicio: date, fecha_fin: date, dias_semana: int) -> bool:
    if fecha_fin < fecha_inicio:
        return False
    return bool(fechas_de_asignacion(_Rango({
        'fecha_inicio': fecha_inicio, 'fecha_fin': fecha_fin, 'dias_semana': dias_semana,
    })))


def _clonar_tramo(
    asignacion: AsignacionProgramacion,
    fecha_inicio: date,
    fecha_fin: date,
    instructor_id: int,
    es_apoyo_transversal: bool,
    creado_por_id: int | None,
) -> AsignacionProgramacion:
    return AsignacionProgramacion(
        instructor_id=instructor_id,
        ficha_id=asignacion.ficha_id,
        competencia=asignacion.competencia,
        es_apoyo_transversal=es_apoyo_transversal,
        permitir_traslape_ficha=bool(getattr(asignacion, 'permitir_traslape_ficha', False)),
        ambiente_id=asignacion.ambiente_id,
        permitir_compartir_ambiente=bool(getattr(asignacion, 'permitir_compartir_ambiente', False)),
        motivo_ambiente_compartido=getattr(asignacion, 'motivo_ambiente_compartido', None),
        fecha_inicio=fecha_inicio,
        fecha_fin=fecha_fin,
        dias_semana=asignacion.dias_semana,
        jornada=asignacion.jornada,
        horas_sesion=asignacion.horas_sesion,
        observacion=asignacion.observacion,
        creado_por_id=creado_por_id if creado_por_id is not None else asignacion.creado_por_id,
    )


def _limites_tramo(
    asignacion: AsignacionProgramacion,
    fecha_desde: Any,
    fecha_hasta: Any,
) -> tuple[date, date]:
    f_desde = parsear_fecha(fecha_desde)
    f_hasta = parsear_fecha(fecha_hasta)
    if not f_desde or not f_hasta:
        raise ErrorProgramacion('Indica las fechas del tramo que vas a modificar.')
    if f_hasta < f_desde:
        raise ErrorProgramacion('La fecha final del tramo no puede ser anterior a la inicial.')
    if f_hasta < asignacion.fecha_inicio or f_desde > asignacion.fecha_fin:
        raise ErrorProgramacion('El tramo elegido está fuera de las fechas de la asignación.')
    return max(f_desde, asignacion.fecha_inicio), min(f_hasta, asignacion.fecha_fin)


def _limites_reemplazo(
    asignacion: AsignacionProgramacion,
    fecha_desde: Any,
    fecha_hasta: Any,
) -> tuple[date, date]:
    if fecha_desde in (None, '') and fecha_hasta in (None, ''):
        return asignacion.fecha_inicio, asignacion.fecha_fin
    f_desde = asignacion.fecha_inicio if fecha_desde in (None, '') else parsear_fecha(fecha_desde)
    f_hasta = asignacion.fecha_fin if fecha_hasta in (None, '') else parsear_fecha(fecha_hasta)
    if not f_desde or not f_hasta:
        raise ErrorProgramacion('Indica fechas válidas para el tramo de reemplazo.')
    corte_desde, corte_hasta = _limites_tramo(asignacion, f_desde, f_hasta)
    if not _tiene_dias_activos(corte_desde, corte_hasta, asignacion.dias_semana):
        raise ErrorProgramacion('El tramo elegido no incluye ningún día hábil de esta asignación.')
    return corte_desde, corte_hasta


def _bloquear_instructores(*instructor_ids: int) -> None:
    for inst_id in sorted(set(instructor_ids)):
        db.session.query(Instructor.id).filter_by(id=inst_id).with_for_update().first()


def liberar_tramo_asignacion(
    asignacion: AsignacionProgramacion | None,
    fecha_desde: Any,
    fecha_hasta: Any,
    creado_por_id: int | None = None,
) -> dict[str, Any]:
    """Libera un tramo de la asignación (elimina, recorta inicio/fin o divide en dos)."""
    if asignacion is None:
        raise ErrorProgramacion('No encontramos la asignación que quieres modificar.')
    corte_desde, corte_hasta = _limites_tramo(asignacion, fecha_desde, fecha_hasta)
    _bloquear_instructores(asignacion.instructor_id)

    ficha_id, competencia = asignacion.ficha_id, asignacion.competencia
    izq_fin = corte_desde - timedelta(days=1)
    der_ini = corte_hasta + timedelta(days=1)
    tiene_izq = _tiene_dias_activos(asignacion.fecha_inicio, izq_fin, asignacion.dias_semana)
    tiene_der = _tiene_dias_activos(der_ini, asignacion.fecha_fin, asignacion.dias_semana)

    if not tiene_izq and not tiene_der:
        db.session.delete(asignacion)
        accion, restantes = 'eliminada', []
    elif tiene_izq and not tiene_der:
        asignacion.fecha_fin = izq_fin
        accion, restantes = 'recortada_fin', [asignacion]
    elif not tiene_izq and tiene_der:
        asignacion.fecha_inicio = der_ini
        accion, restantes = 'recortada_inicio', [asignacion]
    else:
        fin_original = asignacion.fecha_fin
        asignacion.fecha_fin = izq_fin
        segunda = _clonar_tramo(
            asignacion, der_ini, fin_original, asignacion.instructor_id,
            asignacion.es_apoyo_transversal, creado_por_id,
        )
        db.session.add(segunda)
        accion, restantes = 'dividida', [asignacion, segunda]

    db.session.commit()
    sincronizar_competencia(ficha_id, competencia)
    return {'accion': accion, 'asignaciones': restantes}


def _resolver_reemplazo(asignacion: AsignacionProgramacion, nuevo_instructor_id: Any) -> Instructor:
    try:
        nuevo_id = int(nuevo_instructor_id or 0)
    except (TypeError, ValueError):
        nuevo_id = 0
    nuevo = db.session.get(Instructor, nuevo_id) if nuevo_id else None
    if not nuevo or not nuevo.activo:
        raise ErrorProgramacion('Elige un instructor activo para el reemplazo.')
    if nuevo.id == asignacion.instructor_id:
        raise ErrorProgramacion('Elige un instructor distinto al actual para hacer el reemplazo.')
    return nuevo


def _aplicar_reemplazo(
    asignacion: AsignacionProgramacion,
    nuevo: Instructor,
    corte_desde: date,
    corte_hasta: date,
    apoyo: bool,
    creado_por_id: int | None,
) -> tuple[str, AsignacionProgramacion, list[AsignacionProgramacion]]:
    izq_fin = corte_desde - timedelta(days=1)
    der_ini = corte_hasta + timedelta(days=1)
    tiene_izq = _tiene_dias_activos(asignacion.fecha_inicio, izq_fin, asignacion.dias_semana)
    tiene_der = _tiene_dias_activos(der_ini, asignacion.fecha_fin, asignacion.dias_semana)

    if not tiene_izq and not tiene_der:
        asignacion.instructor_id = nuevo.id
        asignacion.es_apoyo_transversal = apoyo
        return 'reemplazada', asignacion, []
    if tiene_izq and not tiene_der:
        fin_original = asignacion.fecha_fin
        asignacion.fecha_fin = izq_fin
        reemplazo = _clonar_tramo(asignacion, corte_desde, fin_original, nuevo.id, apoyo, creado_por_id)
        db.session.add(reemplazo)
        return 'recortada_fin', reemplazo, [asignacion]
    if not tiene_izq and tiene_der:
        inicio_original = asignacion.fecha_inicio
        asignacion.fecha_inicio = der_ini
        reemplazo = _clonar_tramo(asignacion, inicio_original, corte_hasta, nuevo.id, apoyo, creado_por_id)
        db.session.add(reemplazo)
        return 'recortada_inicio', reemplazo, [asignacion]

    fin_original = asignacion.fecha_fin
    orig_inst_id = asignacion.instructor_id
    orig_apoyo = asignacion.es_apoyo_transversal
    asignacion.fecha_fin = izq_fin
    reemplazo = _clonar_tramo(asignacion, corte_desde, corte_hasta, nuevo.id, apoyo, creado_por_id)
    derecha = _clonar_tramo(asignacion, der_ini, fin_original, orig_inst_id, orig_apoyo, creado_por_id)
    db.session.add_all([reemplazo, derecha])
    return 'dividida', reemplazo, [asignacion, derecha]


def reemplazar_instructor_asignacion(
    asignacion: AsignacionProgramacion | None,
    nuevo_instructor_id: Any,
    fecha_desde: Any = None,
    fecha_hasta: Any = None,
    es_apoyo_transversal: Any = False,
    creado_por_id: int | None = None,
) -> dict[str, Any]:
    """Reemplaza al instructor en toda la asignación o en un tramo, validando choques y equipo."""
    if asignacion is None:
        raise ErrorProgramacion('No encontramos la asignación que quieres modificar.')
    nuevo = _resolver_reemplazo(asignacion, nuevo_instructor_id)
    apoyo = parsear_booleano(es_apoyo_transversal)
    corte_desde, corte_hasta = _limites_reemplazo(asignacion, fecha_desde, fecha_hasta)

    _bloquear_instructores(asignacion.instructor_id, nuevo.id)
    ficha = asignacion.ficha or db.session.get(Ficha, asignacion.ficha_id)
    validar_cruce_de_equipo(nuevo, ficha, asignacion.competencia, es_apoyo_transversal=apoyo)

    datos_reemplazo = {
        'instructor_id': nuevo.id,
        'ficha_id': asignacion.ficha_id,
        'competencia': asignacion.competencia,
        'fecha_inicio': corte_desde,
        'fecha_fin': corte_hasta,
        'dias_semana': asignacion.dias_semana,
        'jornada': asignacion.jornada,
        'horas_sesion': asignacion.horas_sesion,
        'observacion': asignacion.observacion,
        'es_apoyo_transversal': apoyo,
    }
    choques = detectar_choques(datos_reemplazo)
    if choques:
        detalle = detalle_choques(datos_reemplazo, choques)
        raise ErrorProgramacion(mensaje_choque(choques, detalle), codigo='choque', detalle=detalle)
    from app.services.programacion_cohesion import (
        sincronizar_vinculo_ficha_instructor,
        validar_limites_horas_al_guardar,
    )

    actor = db.session.get(Instructor, creado_por_id) if creado_por_id else None
    validar_limites_horas_al_guardar(nuevo, datos_reemplazo, actor=actor)

    ficha_id, competencia = asignacion.ficha_id, asignacion.competencia
    accion, reemplazo, restantes = _aplicar_reemplazo(
        asignacion, nuevo, corte_desde, corte_hasta, apoyo, creado_por_id,
    )
    db.session.commit()
    sincronizar_vinculo_ficha_instructor(ficha_id, nuevo.id)
    sincronizar_competencia(ficha_id, competencia)
    return {'accion': accion, 'reemplazo': reemplazo, 'restantes': restantes}
