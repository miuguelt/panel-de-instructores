"""Consultas de calendario, ocupación, alertas y visibilidad de instructores por equipo."""

from __future__ import annotations

from collections import OrderedDict
from datetime import date, timedelta
from typing import Any, Iterable

from sqlalchemy.orm import joinedload

from app import db
from app.models.ficha import Ficha
from app.models.instructor import Instructor
from app.models.juicio import FichaCompetenciaProgramacion, JuicioEvaluativo
from app.models.programacion import DIAS_SEMANA, JORNADAS, AsignacionProgramacion
from app.services.festivos import nombre_festivo_colombia
from app.services.programacion_base import (
    ETIQUETAS_NIVEL,
    NIVEL_COMPLETO,
    NIVEL_PARCIAL,
    NIVEL_SIN_DIAS_HABILES,
    NIVEL_SIN_PROGRAMACION,
    TIPOS_ENTRE_EQUIPOS,
    es_cruce_de_equipo,
    es_dia_laborable,
    es_transversal,
    fechas_de_asignacion,
    lunes_de,
    tipo_de_competencia,
)


def competencias_de_ficha(ficha_id: int) -> list[dict[str, Any]]:
    """Competencias conocidas de la ficha (juicios, planeación y asignaciones) con su tipo."""
    nombres = set()
    for modelo in (JuicioEvaluativo, FichaCompetenciaProgramacion, AsignacionProgramacion):
        filas = db.session.query(modelo.competencia).filter(modelo.ficha_id == ficha_id).distinct()
        nombres.update(c for (c,) in filas if c)
    resultado = []
    for nombre in sorted(nombres):
        tipo = tipo_de_competencia(ficha_id, nombre)
        resultado.append({'nombre': nombre, 'tipo': tipo, 'transversal': tipo in TIPOS_ENTRE_EQUIPOS})
    return resultado


def asignaciones_en_rango(instructor_ids: Iterable[int], desde: date, hasta: date) -> list[AsignacionProgramacion]:
    """Obtiene todas las asignaciones de los instructores que traslapan con [desde, hasta]."""
    ids = list(instructor_ids)
    if not ids:
        return []
    return (AsignacionProgramacion.query
            .options(joinedload(AsignacionProgramacion.ficha))
            .filter(AsignacionProgramacion.instructor_id.in_(ids),
                    AsignacionProgramacion.fecha_inicio <= hasta,
                    AsignacionProgramacion.fecha_fin >= desde)
            .order_by(AsignacionProgramacion.fecha_inicio, AsignacionProgramacion.jornada).all())


def dias_del_rango(desde: date, hasta: date, incluir_sabado: bool = True) -> list[dict[str, Any]]:
    """Lista los días L-V (y opcionalmente S) del rango marcando festivos y laborables."""
    dias = []
    actual = desde
    while actual <= hasta:
        if actual.weekday() < 5 or (incluir_sabado and actual.weekday() == 5):
            festivo = nombre_festivo_colombia(actual)
            dias.append({
                'fecha': actual, 'festivo': festivo,
                'laborable': es_dia_laborable(actual),
                'nombre': DIAS_SEMANA[actual.weekday()][2],
            })
        actual += timedelta(days=1)
    return dias


def nivel_ocupacion(dias_laborables: int, dias_programados: int) -> str:
    """Clasifica el nivel de ocupación mensual/semanal de un instructor."""
    if dias_laborables <= 0:
        return NIVEL_SIN_DIAS_HABILES
    if dias_programados <= 0:
        return NIVEL_SIN_PROGRAMACION
    if dias_programados < dias_laborables:
        return NIVEL_PARCIAL
    return NIVEL_COMPLETO


def porcentaje(parte: int, total: int) -> int | None:
    """Porcentaje entero; None cuando no hay base (se muestra «Sin datos», no 0 %)."""
    if total <= 0:
        return None
    return round(100 * min(parte, total) / total)


def ocupacion(instructores: Iterable[Instructor], desde: date, hasta: date) -> list[dict[str, Any]]:
    """Fila de calendario por instructor con sus asignaciones por día y su nivel de alerta."""
    instructores = list(instructores)
    por_instructor: dict[int, list[AsignacionProgramacion]] = {i.id: [] for i in instructores}
    for asignacion in asignaciones_en_rango(por_instructor, desde, hasta):
        por_instructor[asignacion.instructor_id].append(asignacion)

    laborables = [d['fecha'] for d in dias_del_rango(desde, hasta) if d['laborable']]
    filas = []
    for instructor in instructores:
        celdas: dict[date, list[AsignacionProgramacion]] = {}
        for asignacion in por_instructor[instructor.id]:
            for fecha in fechas_de_asignacion(asignacion, desde, hasta):
                celdas.setdefault(fecha, []).append(asignacion)
        for lista in celdas.values():
            lista.sort(key=lambda a: list(JORNADAS).index(a.jornada))
        programados = sum(1 for fecha in laborables if fecha in celdas)
        libres = [fecha for fecha in laborables if fecha not in celdas]
        nivel = nivel_ocupacion(len(laborables), programados)
        filas.append({
            'instructor': instructor,
            'celdas': celdas,
            'dias_laborables': len(laborables),
            'dias_programados': programados,
            'dias_libres': libres,
            'porcentaje': porcentaje(programados, len(laborables)),
            'nivel': nivel,
            'etiqueta_nivel': ETIQUETAS_NIVEL[nivel],
            'asignaciones': por_instructor[instructor.id],
        })
    return filas


def agrupar_por_equipo(filas: list[dict[str, Any]], equipos_visibles: set[int] | None = None) -> list[dict[str, Any]]:
    """Agrupa las filas por equipo ejecutor con la ocupación media del equipo."""
    grupos: OrderedDict[Any, dict[str, Any]] = OrderedDict()
    for fila in sorted(filas, key=lambda f: ((f['instructor'].equipo.nombre if f['instructor'].equipo else '~'),
                                              f['instructor'].nombre)):
        equipo = fila['instructor'].equipo
        clave = equipo.id if equipo else None
        fila['externo'] = equipos_visibles is not None and clave not in equipos_visibles
        grupo = grupos.setdefault(clave, {
            'equipo': equipo, 'nombre': equipo.nombre if equipo else 'Sin equipo asignado',
            'filas': [], 'laborables': 0, 'programados': 0, 'alertas': 0,
        })
        grupo['filas'].append(fila)
        grupo['laborables'] += fila['dias_laborables']
        grupo['programados'] += fila['dias_programados']
        if fila['nivel'] in (NIVEL_SIN_PROGRAMACION, NIVEL_PARCIAL):
            grupo['alertas'] += 1
    resultado = list(grupos.values())
    for grupo in resultado:
        grupo['porcentaje'] = porcentaje(grupo['programados'], grupo['laborables'])
    return resultado


def alertas(filas: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Instructores sin programación primero, luego con días libres."""
    orden = {NIVEL_SIN_PROGRAMACION: 0, NIVEL_PARCIAL: 1}
    pendientes = [f for f in filas if f['nivel'] in orden]
    return sorted(pendientes, key=lambda f: (orden[f['nivel']], f['instructor'].nombre))


def resumen(filas: list[dict[str, Any]]) -> dict[str, Any]:
    """Consolida los totales de instructores por nivel de ocupación."""
    laborables = sum(f['dias_laborables'] for f in filas)
    programados = sum(f['dias_programados'] for f in filas)
    return {
        'instructores': len(filas),
        'sin_programacion': sum(1 for f in filas if f['nivel'] == NIVEL_SIN_PROGRAMACION),
        'con_dias_libres': sum(1 for f in filas if f['nivel'] == NIVEL_PARCIAL),
        'completos': sum(1 for f in filas if f['nivel'] == NIVEL_COMPLETO),
        'porcentaje': porcentaje(programados, laborables),
    }


def _con_externos(miembros: list[Instructor], equipos: set[int], desde: date, hasta: date) -> list[Instructor]:
    """Miembros más los instructores de otros equipos programados en fichas de `equipos`."""
    externos_ids = {
        instructor_id for (instructor_id,) in db.session.query(AsignacionProgramacion.instructor_id)
        .join(Ficha, Ficha.id == AsignacionProgramacion.ficha_id)
        .filter(Ficha.equipo_id.in_(equipos),
                AsignacionProgramacion.fecha_inicio <= hasta,
                AsignacionProgramacion.fecha_fin >= desde)
    } if equipos else set()
    ids_miembros = {i.id for i in miembros}
    externos = [i for i in (db.session.get(Instructor, x) for x in externos_ids - ids_miembros)
                if i and i.activo]
    return sorted(miembros + externos, key=lambda i: i.nombre)


def instructores_visibles(usuario, desde: date, hasta: date, equipo_id: int | None = None) -> tuple[list[Instructor], set[int] | None]:
    """Instructores visibles para el usuario y conjunto de equipos propios (None para coordinación)."""
    if not usuario or not getattr(usuario, 'is_authenticated', True):
        return [], set()
    activos = Instructor.query.options(joinedload(Instructor.equipo)).filter(
        Instructor.activo.is_(True), Instructor.rol != 'coordinacion',
    )
    if usuario.es_coordinacion:
        if equipo_id:
            activos = activos.filter(Instructor.equipo_id == equipo_id)
        return activos.order_by(Instructor.nombre).all(), None

    propios = {e.id for e in usuario.equipos_liderados}
    propios_filtro = {equipo_id} if (equipo_id and equipo_id in propios) else propios
    miembros = activos.filter(Instructor.equipo_id.in_(propios_filtro)).all() if propios_filtro else []
    return _con_externos(miembros, propios_filtro, desde, hasta), propios


def instructores_del_equipo(equipo_id: int, desde: date, hasta: date) -> list[Instructor]:
    """Vista del equipo en solo lectura: compañeros activos y externos en fichas del equipo."""
    miembros = (Instructor.query
                .filter(Instructor.activo.is_(True), Instructor.rol != 'coordinacion',
                        Instructor.equipo_id == equipo_id)
                .order_by(Instructor.nombre).all())
    return _con_externos(miembros, {equipo_id}, desde, hasta)


def asignaciones_fuera_de_equipo(instructor: Instructor, desde: date | None = None) -> list[AsignacionProgramacion]:
    """Asignaciones vigentes o futuras de competencias no transversales en fichas de otro equipo."""
    desde = desde or date.today()
    vigentes = (AsignacionProgramacion.query
                .options(joinedload(AsignacionProgramacion.ficha))
                .filter(AsignacionProgramacion.instructor_id == instructor.id,
                        AsignacionProgramacion.fecha_fin >= desde)
                .order_by(AsignacionProgramacion.fecha_inicio).all())
    return [
        a for a in vigentes
        if es_cruce_de_equipo(instructor, a.ficha)
        and not a.es_apoyo_transversal
        and not es_transversal(a.ficha_id, a.competencia)
    ]


def contar_alertas_semana(usuario, hoy: date | None = None) -> int:
    """Instructores visibles con días laborables sin programar en la semana actual."""
    lunes = lunes_de(hoy or date.today())
    sabado = lunes + timedelta(days=5)
    instructores, _ = instructores_visibles(usuario, lunes, sabado)
    return len(alertas(ocupacion(instructores, lunes, sabado)))
