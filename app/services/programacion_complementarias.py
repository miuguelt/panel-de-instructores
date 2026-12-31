"""Gestión de actividades complementarias (10,5 h Res. 0642/2004) y permisos sindicales."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from app import db
from app.models.instructor import HORAS_PLANTA_JORNADA_SEMANA, Instructor
from app.models.programacion import (
    ActividadComplementariaInstructor,
    TIPOS_ACTIVIDAD_COMPLEMENTARIA,
)
from app.services.programacion_base import ErrorProgramacion, lunes_de, parsear_fecha

TOPE_COMPLEMENTARIAS_SEMANA = 10.5
_EPS = 1e-6


def listar_complementarias(
    instructor_id: int | None = None,
    desde: date | None = None,
    hasta: date | None = None,
) -> list[ActividadComplementariaInstructor]:
    """Lista actividades complementarias y permisos sindicales filtrables por instructor y rango."""
    consulta = ActividadComplementariaInstructor.query
    if instructor_id is not None:
        consulta = consulta.filter_by(instructor_id=instructor_id)
    if desde is not None:
        consulta = consulta.filter(ActividadComplementariaInstructor.fecha_fin >= desde)
    if hasta is not None:
        consulta = consulta.filter(ActividadComplementariaInstructor.fecha_inicio <= hasta)
    return consulta.order_by(
        ActividadComplementariaInstructor.fecha_inicio.desc(),
        ActividadComplementariaInstructor.id.desc(),
    ).all()


def horas_complementarias_en_semana(
    instructor_id: int,
    lunes: date,
    *,
    excluir_id: int | None = None,
) -> dict[str, float]:
    """Suma las horas complementarias y permisos sindicales que se cruzan con la semana L–S."""
    inicio = lunes_de(lunes)
    fin = inicio + timedelta(days=5)
    consulta = ActividadComplementariaInstructor.query.filter(
        ActividadComplementariaInstructor.instructor_id == instructor_id,
        ActividadComplementariaInstructor.fecha_inicio <= fin,
        ActividadComplementariaInstructor.fecha_fin >= inicio,
    )
    if excluir_id is not None:
        consulta = consulta.filter(ActividadComplementariaInstructor.id != excluir_id)

    sindical = 0.0
    efectivas = 0.0
    for act in consulta.all():
        if act.tipo == 'permiso_sindical':
            sindical += float(act.horas_semana)
        else:
            efectivas += float(act.horas_semana)
    total = round(efectivas + sindical, 2)
    efectivas = round(efectivas, 2)
    sindical = round(sindical, 2)
    disponible = round(max(0.0, TOPE_COMPLEMENTARIAS_SEMANA - efectivas), 2)
    return {
        'total': total,
        'sindical': sindical,
        'efectivas': efectivas,
        'disponible_sobre_10_5': disponible,
    }


def _validar_horas_semana(raw: Any) -> float:
    try:
        valor = float(str(raw or '').strip().replace(',', '.'))
    except (TypeError, ValueError) as exc:
        raise ErrorProgramacion('Ingresa un número válido de horas semanales.') from exc
    if valor <= 0 or valor > HORAS_PLANTA_JORNADA_SEMANA:
        raise ErrorProgramacion(
            f'Las horas semanales deben estar entre 0,5 y {HORAS_PLANTA_JORNADA_SEMANA:g}.'.replace('.', ','),
        )
    return round(valor, 2)


def registrar_actividad_complementaria(
    instructor_id: int,
    datos: dict[str, Any],
    actor_id: int | None = None,
) -> ActividadComplementariaInstructor:
    """Registra una dedicación complementaria validando el tope semanal de 10,5 h (salvo permiso sindical)."""
    instructor = db.session.get(Instructor, instructor_id)
    if not instructor:
        raise ErrorProgramacion('Selecciona un instructor válido.')
    tipo = (datos.get('tipo') or '').strip()
    if tipo not in TIPOS_ACTIVIDAD_COMPLEMENTARIA:
        raise ErrorProgramacion('Selecciona un tipo de actividad complementaria válido.')
    fecha_inicio = parsear_fecha(datos.get('fecha_inicio'))
    fecha_fin = parsear_fecha(datos.get('fecha_fin'))
    if not fecha_inicio or not fecha_fin:
        raise ErrorProgramacion('Indica las fechas de inicio y finalización.')
    if fecha_fin < fecha_inicio:
        raise ErrorProgramacion('La fecha final no puede ser anterior a la inicial.')
    horas = _validar_horas_semana(datos.get('horas_semana'))
    descripcion = ' '.join(str(datos.get('descripcion') or '').split())[:300] or None

    if tipo != 'permiso_sindical':
        cursor = lunes_de(fecha_inicio)
        limite = lunes_de(fecha_fin)
        while cursor <= limite:
            resumen = horas_complementarias_en_semana(instructor_id, cursor)
            if resumen['efectivas'] + horas > TOPE_COMPLEMENTARIAS_SEMANA + _EPS:
                raise ErrorProgramacion(
                    f'En la semana del {cursor:%d/%m/%Y} ya hay {resumen["efectivas"]:g} h complementarias; '
                    'no se puede superar el tope de 10,5 h semanales (Res. 0642/2004).',
                )
            cursor += timedelta(days=7)

    actividad = ActividadComplementariaInstructor(
        instructor_id=instructor_id,
        fecha_inicio=fecha_inicio,
        fecha_fin=fecha_fin,
        tipo=tipo,
        horas_semana=horas,
        descripcion=descripcion,
        creado_por_id=actor_id,
    )
    db.session.add(actividad)
    db.session.commit()
    return actividad


def eliminar_actividad_complementaria(actividad_id: int) -> bool:
    """Elimina una actividad complementaria existente; devuelve False si no existe."""
    actividad = db.session.get(ActividadComplementariaInstructor, actividad_id)
    if not actividad:
        return False
    db.session.delete(actividad)
    db.session.commit()
    return True
