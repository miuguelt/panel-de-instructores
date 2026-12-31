"""Bitácora de cambios en programación y revisión ligera por coordinación."""

from __future__ import annotations

from typing import Any, Iterable

from sqlalchemy import or_
from sqlalchemy.orm import joinedload

from app import db
from app.helpers import utc_now
from app.models.instructor import Instructor
from app.models.programacion import AsignacionProgramacion, CambioProgramacion
from app.services.permisos import ids_equipos_liderados


def limpiar_motivo(valor: Any) -> str | None:
    """Normaliza el motivo opcional de un cambio hasta 300 caracteres."""
    texto = ' '.join(str(valor or '').split())[:300]
    return texto or None


def rol_de_actor(actor: Instructor) -> str:
    """Clasifica el rol efectivo con el que se registra un cambio en la bitácora."""
    if actor.rol == 'admin':
        return 'admin'
    if actor.rol == 'coordinacion':
        return 'coordinacion'
    return 'lider'


def snapshot_asignacion(asignacion: AsignacionProgramacion | None) -> dict[str, Any] | None:
    """Captura el estado serializable de una asignación para auditoría antes/después."""
    if asignacion is None:
        return None
    return {
        'id': asignacion.id,
        'instructor_id': asignacion.instructor_id,
        'instructor_nombre': asignacion.instructor.nombre if asignacion.instructor else None,
        'ficha_id': asignacion.ficha_id,
        'ficha_codigo': asignacion.ficha.codigo if asignacion.ficha else None,
        'competencia': asignacion.competencia,
        'es_apoyo_transversal': bool(asignacion.es_apoyo_transversal),
        'permitir_traslape_ficha': bool(getattr(asignacion, 'permitir_traslape_ficha', False)),
        'ambiente_id': asignacion.ambiente_id,
        'ambiente_nombre': asignacion.ambiente_efectivo.etiqueta_completa if asignacion.ambiente_efectivo else None,
        'permitir_compartir_ambiente': bool(getattr(asignacion, 'permitir_compartir_ambiente', False)),
        'motivo_ambiente_compartido': getattr(asignacion, 'motivo_ambiente_compartido', None),
        'fecha_inicio': asignacion.fecha_inicio.isoformat() if asignacion.fecha_inicio else None,
        'fecha_fin': asignacion.fecha_fin.isoformat() if asignacion.fecha_fin else None,
        'dias_semana': asignacion.dias_semana,
        'dias_etiqueta': asignacion.dias_etiqueta,
        'jornada': asignacion.jornada,
        'jornada_etiqueta': asignacion.jornada_etiqueta,
        'horas_sesion': asignacion.horas_sesion,
        'horas_sesion_efectivas': asignacion.horas_sesion_efectivas,
        'observacion': asignacion.observacion,
    }


def registrar_cambio_programacion(
    actor: Instructor,
    accion: str,
    *,
    resumen: str,
    asignacion: AsignacionProgramacion | None = None,
    ficha_id: int | None = None,
    instructor_id: int | None = None,
    instructor_anterior_id: int | None = None,
    equipo_id: int | None = None,
    antes: dict[str, Any] | None = None,
    despues: dict[str, Any] | None = None,
    motivo: Any = None,
) -> CambioProgramacion:
    """Crea el registro de bitácora; los cambios de coordinación nacen revisados."""
    es_coord = bool(actor.es_coordinacion)
    ahora = utc_now()
    cambio = CambioProgramacion(
        asignacion_id=asignacion.id if (asignacion and accion != 'eliminar') else None,
        equipo_id=equipo_id,
        ficha_id=ficha_id,
        instructor_id=instructor_id,
        instructor_anterior_id=instructor_anterior_id,
        accion=accion,
        actor_id=actor.id,
        actor_rol=rol_de_actor(actor),
        resumen=' '.join(str(resumen).split())[:300],
        motivo=limpiar_motivo(motivo),
        antes_json=antes,
        despues_json=despues,
        creado_en=ahora,
        revisado_en=ahora if es_coord else None,
        revisado_por_id=actor.id if es_coord else None,
    )
    db.session.add(cambio)
    db.session.flush()
    return cambio


def listar_cambios_programacion(
    usuario: Instructor,
    equipo_id: int | None = None,
    solo_pendientes: bool = False,
    limite: int = 100,
) -> list[CambioProgramacion]:
    """Devuelve los cambios visibles para coordinación o el líder de equipo."""
    consulta = CambioProgramacion.query.options(
        joinedload(CambioProgramacion.actor),
        joinedload(CambioProgramacion.equipo),
        joinedload(CambioProgramacion.ficha),
        joinedload(CambioProgramacion.instructor),
        joinedload(CambioProgramacion.instructor_anterior),
        joinedload(CambioProgramacion.revisado_por),
    )
    if usuario.es_coordinacion:
        if equipo_id:
            consulta = consulta.filter(CambioProgramacion.equipo_id == equipo_id)
    else:
        propios = ids_equipos_liderados(usuario)
        if not propios:
            return []
        equipos_filtro = {equipo_id} if (equipo_id and equipo_id in propios) else propios
        consulta = consulta.filter(
            or_(
                CambioProgramacion.equipo_id.in_(equipos_filtro),
                CambioProgramacion.actor_id == usuario.id,
            )
        )
    if solo_pendientes:
        consulta = consulta.filter(
            CambioProgramacion.revisado_en.is_(None),
            CambioProgramacion.actor_rol == 'lider',
        )
    return (
        consulta.order_by(CambioProgramacion.creado_en.desc(), CambioProgramacion.id.desc())
        .limit(limite)
        .all()
    )


def ids_asignaciones_con_cambios_pendientes(asignacion_ids: Iterable[int]) -> set[int]:
    """Identificadores de asignaciones con cambios recientes de un líder sin revisar."""
    ids = [int(i) for i in asignacion_ids if i]
    if not ids:
        return set()
    filas = (
        db.session.query(CambioProgramacion.asignacion_id)
        .filter(
            CambioProgramacion.asignacion_id.in_(ids),
            CambioProgramacion.revisado_en.is_(None),
            CambioProgramacion.actor_rol == 'lider',
        )
        .distinct()
        .all()
    )
    return {aid for (aid,) in filas if aid}


def contar_cambios_pendientes(usuario: Instructor | None) -> int:
    """Cantidad de cambios de líderes pendientes de revisión para coordinación."""
    if not usuario or not getattr(usuario, 'es_coordinacion', False):
        return 0
    return CambioProgramacion.query.filter(
        CambioProgramacion.revisado_en.is_(None),
        CambioProgramacion.actor_rol == 'lider',
    ).count()


def marcar_cambio_revisado(cambio_id: int, actor: Instructor) -> CambioProgramacion | None:
    """Marca un cambio como revisado por coordinación (interno, sin notificar al líder)."""
    cambio = db.session.get(CambioProgramacion, cambio_id)
    if cambio is None:
        return None
    if cambio.revisado_en is None:
        cambio.revisado_en = utc_now()
        cambio.revisado_por_id = actor.id
        db.session.commit()
    return cambio


def marcar_cambios_revisados(actor: Instructor, equipo_id: int | None = None) -> int:
    """Marca en lote los cambios pendientes de líderes como revisados."""
    consulta = CambioProgramacion.query.filter(
        CambioProgramacion.revisado_en.is_(None),
        CambioProgramacion.actor_rol == 'lider',
    )
    if equipo_id:
        consulta = consulta.filter(CambioProgramacion.equipo_id == equipo_id)
    ahora = utc_now()
    actualizados = consulta.update(
        {'revisado_en': ahora, 'revisado_por_id': actor.id},
        synchronize_session='fetch',
    )
    db.session.commit()
    return int(actualizados or 0)
