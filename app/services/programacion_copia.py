"""Copia de programación desde una semana o mes anterior omitiendo festivos y choques."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any
from uuid import uuid4

from sqlalchemy import or_
from sqlalchemy.orm import joinedload

from app import db
from app.models.equipo import EquipoEjecutor
from app.models.ficha import Ficha
from app.models.instructor import Instructor
from app.models.programacion import AsignacionProgramacion
from app.routes.programacion_soporte import rango_de_vista
from app.services.coordinacion_notificaciones import (
    capturar_estados_horas,
    notificar_copia_programacion,
    notificar_desbalance_horas,
)
from app.services.permisos import ids_equipos_liderados, puede_programar
from app.services.programacion_base import (
    ErrorProgramacion,
    _Rango,
    fechas_de_asignacion,
    lunes_de,
    parsear_fecha,
)
from app.services.programacion_choques import detectar_choques
from app.services.programacion_historial import limpiar_motivo, registrar_cambio_programacion
from app.services.programacion_instructores import sincronizar_competencia


def _proyectar_rango(
    asignacion: AsignacionProgramacion,
    modo: str,
    origen_desde: date,
    origen_hasta: date,
    destino_desde: date,
    destino_hasta: date,
) -> tuple[date, date]:
    if modo == 'semana':
        desplazamiento = destino_desde - origen_desde
        return (
            max(asignacion.fecha_inicio, origen_desde) + desplazamiento,
            min(asignacion.fecha_fin, origen_hasta) + desplazamiento,
        )
    if asignacion.fecha_inicio <= origen_desde and asignacion.fecha_fin >= origen_hasta:
        return destino_desde, destino_hasta
    desplazamiento = lunes_de(destino_desde) - lunes_de(origen_desde)
    inicio = max(asignacion.fecha_inicio, origen_desde) + desplazamiento
    fin = min(asignacion.fecha_fin, origen_hasta) + desplazamiento
    return max(inicio, destino_desde), min(fin, destino_hasta)


def _equipos_objetivo(usuario: Instructor, equipo_id: int | None) -> tuple[EquipoEjecutor | None, set[int] | None]:
    if usuario.es_coordinacion:
        if equipo_id:
            equipo = db.session.get(EquipoEjecutor, equipo_id)
            if not equipo:
                raise ErrorProgramacion('El equipo seleccionado no existe.')
            return equipo, {equipo.id}
        return None, None
    propios = ids_equipos_liderados(usuario)
    if not propios:
        raise ErrorProgramacion('No tienes equipos asignados para copiar programación.')
    if equipo_id:
        if equipo_id not in propios:
            raise ErrorProgramacion('Solo puedes copiar la programación de tu equipo ejecutor.')
        return db.session.get(EquipoEjecutor, equipo_id), {equipo_id}
    primero = db.session.get(EquipoEjecutor, sorted(propios)[0]) if len(propios) == 1 else None
    return primero, propios


def _asignaciones_origen(
    origen_desde: date,
    origen_hasta: date,
    equipos_filtro: set[int] | None,
) -> list[AsignacionProgramacion]:
    consulta = (
        AsignacionProgramacion.query.options(
            joinedload(AsignacionProgramacion.instructor).joinedload(Instructor.equipo),
            joinedload(AsignacionProgramacion.ficha).joinedload(Ficha.equipo),
        )
        .filter(
            AsignacionProgramacion.fecha_inicio <= origen_hasta,
            AsignacionProgramacion.fecha_fin >= origen_desde,
        )
    )
    if equipos_filtro:
        consulta = (
            consulta.join(Instructor, Instructor.id == AsignacionProgramacion.instructor_id)
            .join(Ficha, Ficha.id == AsignacionProgramacion.ficha_id)
            .filter(or_(Instructor.equipo_id.in_(equipos_filtro), Ficha.equipo_id.in_(equipos_filtro)))
        )
    return consulta.order_by(AsignacionProgramacion.fecha_inicio, AsignacionProgramacion.id).all()


def _registrar_lideres_cruzados(
    asignacion: AsignacionProgramacion,
    equipo_base_id: int | None,
    acumulador: dict[int, tuple[EquipoEjecutor, Instructor]],
) -> None:
    for eq in (asignacion.instructor.equipo, asignacion.ficha.equipo):
        if eq and eq.id != equipo_base_id and eq.lider_id and eq.lider and eq.lider.activo:
            acumulador[eq.lider.id] = (eq, eq.lider)


def copiar_programacion_periodo(
    usuario: Instructor,
    *,
    modo: str,
    origen_fecha: Any,
    destino_fecha: Any,
    equipo_id: int | None = None,
    motivo: Any = None,
) -> dict[str, Any]:
    """Copia asignaciones autorizadas del periodo origen al destino, omitiendo choques y festivos."""
    if modo not in ('semana', 'mes'):
        raise ErrorProgramacion('Elige si deseas copiar una semana o un mes.')
    f_origen = parsear_fecha(origen_fecha)
    f_destino = parsear_fecha(destino_fecha)
    if not f_origen or not f_destino:
        raise ErrorProgramacion('Indica fechas válidas de origen y destino.')

    origen_desde, origen_hasta, _, _ = rango_de_vista(modo, f_origen)
    destino_desde, destino_hasta, _, _ = rango_de_vista(modo, f_destino)
    if origen_desde == destino_desde:
        raise ErrorProgramacion('El periodo de destino debe ser distinto al periodo de origen.')

    equipo_obj, equipos_filtro = _equipos_objetivo(usuario, equipo_id)
    origenes = _asignaciones_origen(origen_desde, origen_hasta, equipos_filtro)
    if not origenes:
        raise ErrorProgramacion('No hay asignaciones en el periodo de origen para copiar.')

    creadas = 0
    omitidas: list[dict[str, str]] = []
    instructores_conteo: dict[int, int] = {}
    instructores_afectados: dict[int, Instructor] = {}
    competencias_sync: set[tuple[int, str | None]] = set()
    lideres_cruzados: dict[int, tuple[EquipoEjecutor, Instructor]] = {}
    motivo_limpio = limpiar_motivo(motivo)
    estados_previos = capturar_estados_horas(
        (orig.instructor for orig in origenes), destino_desde, destino_hasta,
    )

    for orig in origenes:
        if not orig.instructor or not orig.instructor.activo or not orig.ficha:
            continue
        if not puede_programar(orig.instructor, orig.ficha, usuario):
            continue
        n_ini, n_fin = _proyectar_rango(orig, modo, origen_desde, origen_hasta, destino_desde, destino_hasta)
        if n_fin < n_ini or not fechas_de_asignacion(_Rango({
            'fecha_inicio': n_ini, 'fecha_fin': n_fin, 'dias_semana': orig.dias_semana,
        })):
            omitidas.append({
                'instructor': orig.instructor.nombre,
                'ficha': orig.ficha.codigo,
                'motivo': 'Sin días hábiles en destino (festivos o fuera de rango).',
            })
            continue
        db.session.query(Instructor.id).filter_by(id=orig.instructor_id).with_for_update().first()
        datos_nueva = {
            'instructor_id': orig.instructor_id,
            'ficha_id': orig.ficha_id,
            'competencia': orig.competencia,
            'es_apoyo_transversal': orig.es_apoyo_transversal,
            'ambiente_id': orig.ambiente_id,
            'permitir_compartir_ambiente': bool(getattr(orig, 'permitir_compartir_ambiente', False)),
            'motivo_ambiente_compartido': getattr(orig, 'motivo_ambiente_compartido', None),
            'fecha_inicio': n_ini,
            'fecha_fin': n_fin,
            'dias_semana': orig.dias_semana,
            'jornada': orig.jornada,
            'horas_sesion': orig.horas_sesion,
            'observacion': orig.observacion,
        }
        if detectar_choques(datos_nueva):
            omitidas.append({
                'instructor': orig.instructor.nombre,
                'ficha': orig.ficha.codigo,
                'motivo': f'Choque en jornada {orig.jornada_etiqueta.lower()} ({n_ini:%d/%m} al {n_fin:%d/%m}).',
            })
            continue
        db.session.add(AsignacionProgramacion(creado_por_id=usuario.id, **datos_nueva))
        creadas += 1
        instructores_conteo[orig.instructor_id] = instructores_conteo.get(orig.instructor_id, 0) + 1
        instructores_afectados[orig.instructor_id] = orig.instructor
        competencias_sync.add((orig.ficha_id, orig.competencia))
        _registrar_lideres_cruzados(orig, equipo_obj.id if equipo_obj else None, lideres_cruzados)

    cambio = None
    if creadas:
        resumen = (
            f'Copió programación ({modo}) de {origen_desde:%d/%m/%Y} a {destino_desde:%d/%m/%Y}: '
            f'{creadas} creada(s), {len(omitidas)} omitida(s).'
        )
        cambio = registrar_cambio_programacion(
            usuario,
            'copiar_bloque',
            equipo_id=equipo_obj.id if equipo_obj else None,
            antes={'periodo': modo, 'fecha_inicio': origen_desde.isoformat(), 'fecha_fin': origen_hasta.isoformat()},
            despues={'periodo': modo, 'fecha_inicio': destino_desde.isoformat(), 'fecha_fin': destino_hasta.isoformat(),
                     'creadas': creadas, 'omitidas': len(omitidas)},
            resumen=resumen,
            motivo=motivo_limpio,
        )
        notificar_copia_programacion(
            usuario,
            equipo=equipo_obj,
            destino_inicio=destino_desde,
            destino_fin=destino_hasta,
            creadas=creadas,
            omitidas=len(omitidas),
            instructores_conteo=instructores_conteo,
            lideres_cruzados=lideres_cruzados.values(),
            clave_lote=f'{cambio.id}-{uuid4().hex[:8]}',
        )
        db.session.commit()
        notificar_desbalance_horas(
            usuario,
            instructores_afectados.values(),
            destino_desde,
            destino_hasta,
            accion='copiar_bloque',
            estados_previos=estados_previos,
        )
        db.session.commit()
        for fid, comp in competencias_sync:
            sincronizar_competencia(fid, comp)
    else:
        db.session.rollback()

    return {
        'creadas': creadas,
        'omitidas': len(omitidas),
        'detalle_omitidas': omitidas,
        'origen_desde': origen_desde,
        'origen_hasta': origen_hasta,
        'destino_desde': destino_desde,
        'destino_hasta': destino_hasta,
        'cambio': cambio,
    }


def sugerir_origen_periodo(modo: str, destino_fecha: date) -> date:
    """Devuelve el inicio de la semana o mes inmediatamente anterior al destino."""
    if modo == 'mes':
        primero = destino_fecha.replace(day=1)
        return (primero - timedelta(days=1)).replace(day=1)
    return lunes_de(destino_fecha) - timedelta(days=7)
