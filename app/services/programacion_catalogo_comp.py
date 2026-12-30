"""Catálogo unificado de competencias de una ficha desde todas las fuentes disponibles."""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy.orm import joinedload

from app import db
from app.models.archivo_ficha import ArchivoFichaVersion, TIPO_PLANEACION, TIPO_PROGRAMA
from app.models.ficha import Ficha
from app.models.juicio import FichaCompetenciaProgramacion, JuicioEvaluativo
from app.models.programacion import AsignacionProgramacion
from app.services.archivos import resolver_archivo_subido
from app.services.programa_formacion import parsear_programa
from app.services.programacion_base import (
    TIPOS_ENTRE_EQUIPOS,
    TIPO_INGLES,
    TIPO_TECNICA,
    TIPO_TRANSVERSAL,
    tipo_de_competencia,
)
from app.services.versiones_archivos import ultima_version

_ORDEN_TIPO = {TIPO_TECNICA: 0, TIPO_TRANSVERSAL: 1, TIPO_INGLES: 2}
_PREFIJO_CODIGO_RE = re.compile(r'^\s*\d+\s*[-–:]\s*')


def _normalizar_nombre(texto: Any) -> str:
    return ' '.join(str(texto or '').split())


def _clave_competencia(nombre: str) -> str:
    sin_prefijo = _PREFIJO_CODIGO_RE.sub('', nombre)
    limpio = ' '.join((sin_prefijo or nombre).split()).lower()
    return limpio


def _obtener_version_programa(ficha: Ficha) -> ArchivoFichaVersion | None:
    version = ultima_version(ficha.id, TIPO_PROGRAMA, solo_procesadas=True)
    if version or not ficha.codigo_programa:
        return version
    return (
        ArchivoFichaVersion.query
        .join(Ficha, ArchivoFichaVersion.ficha_id == Ficha.id)
        .filter(
            Ficha.codigo_programa == ficha.codigo_programa,
            ArchivoFichaVersion.tipo == TIPO_PROGRAMA,
            ArchivoFichaVersion.estado == 'procesado',
        )
        .order_by(ArchivoFichaVersion.version.desc())
        .first()
    )


def _leer_contenido_programa(version: ArchivoFichaVersion | None) -> dict[str, Any] | None:
    if not version:
        return None
    if isinstance(version.contenido_extraido_json, dict) and version.contenido_extraido_json.get('competencias'):
        return version.contenido_extraido_json
    if not version.ruta_archivo:
        return None
    try:
        raiz, relativa, _ = resolver_archivo_subido(version.ruta_archivo)
        ruta = raiz / relativa
        if ruta.is_file():
            return parsear_programa(ruta)
    except Exception:
        return None
    return None


def _registrar(
    mapa: dict[str, dict[str, Any]],
    ficha_id: int,
    nombre_raw: Any,
    fuente: str,
    *,
    horas: float | None = None,
    tipo_hint: str | None = None,
) -> dict[str, Any] | None:
    nombre = _normalizar_nombre(nombre_raw)
    if not nombre:
        return None
    clave = _clave_competencia(nombre)
    item = mapa.get(clave)
    if item is None:
        tipo = tipo_hint if tipo_hint in _ORDEN_TIPO else tipo_de_competencia(ficha_id, nombre)
        item = {
            'nombre': nombre,
            'tipo': tipo,
            'transversal': tipo in TIPOS_ENTRE_EQUIPOS,
            'horas': None,
            'estado': 'pendiente',
            'programada': False,
            'asignaciones_count': 0,
            'fecha_inicio': None,
            'fecha_fin': None,
            'instructores': [],
            'fuentes': [],
        }
        mapa[clave] = item
    elif len(nombre) > len(item['nombre']) and not _PREFIJO_CODIGO_RE.match(nombre):
        item['nombre'] = nombre
    if fuente not in item['fuentes']:
        item['fuentes'].append(fuente)
    if horas and horas > 0 and (item['horas'] is None or fuente == 'programa'):
        item['horas'] = round(float(horas), 1)
    if tipo_hint in _ORDEN_TIPO and item['tipo'] == TIPO_TECNICA and tipo_hint != TIPO_TECNICA:
        item['tipo'] = tipo_hint
        item['transversal'] = tipo_hint in TIPOS_ENTRE_EQUIPOS
    return item


def _aplicar_rango(item: dict[str, Any], inicio, fin, instructor_nombre: str | None = None) -> None:
    if inicio:
        iso_ini = inicio.isoformat()
        if item['fecha_inicio'] is None or iso_ini < item['fecha_inicio']:
            item['fecha_inicio'] = iso_ini
    if fin:
        iso_fin = fin.isoformat()
        if item['fecha_fin'] is None or iso_fin > item['fecha_fin']:
            item['fecha_fin'] = iso_fin
    if instructor_nombre and instructor_nombre not in item['instructores']:
        item['instructores'].append(instructor_nombre)


def competencias_enriquecidas_de_ficha(ficha_id: int) -> list[dict[str, Any]]:
    """Unifica competencias desde Programa PDF, Planeación GPFI-F-134, Juicios y programación."""
    ficha = db.session.get(Ficha, ficha_id)
    if not ficha:
        return []
    mapa: dict[str, dict[str, Any]] = {}

    contenido_prog = _leer_contenido_programa(_obtener_version_programa(ficha))
    if contenido_prog:
        for comp in contenido_prog.get('competencias') or ():
            nombre = comp.get('nombre') or comp.get('norma')
            horas = float(comp.get('horas') or 0) or None
            _registrar(mapa, ficha_id, nombre, 'programa', horas=horas, tipo_hint=comp.get('tipo'))

    version_plan = ultima_version(ficha_id, TIPO_PLANEACION, solo_procesadas=True)
    if version_plan and isinstance(version_plan.contenido_extraido_json, dict):
        horas_plan: dict[str, float] = {}
        nombres_plan: dict[str, str] = {}
        for unidad in (version_plan.contenido_extraido_json.get('unidades') or version_plan.contenido_extraido_json.get('items') or ()):
            nombre = _normalizar_nombre(unidad.get('competencia'))
            if not nombre:
                continue
            clave = _clave_competencia(nombre)
            nombres_plan.setdefault(clave, nombre)
            horas_plan[clave] = horas_plan.get(clave, 0.0) + float(unidad.get('horas_total') or 0)
        for clave, nombre in nombres_plan.items():
            _registrar(mapa, ficha_id, nombre, 'planeacion', horas=horas_plan.get(clave) or None)

    juicios = (
        db.session.query(JuicioEvaluativo.competencia, JuicioEvaluativo.tipo_competencia)
        .filter(JuicioEvaluativo.ficha_id == ficha_id, JuicioEvaluativo.competencia.isnot(None))
        .distinct()
        .all()
    )
    for comp, tipo_comp in juicios:
        _registrar(mapa, ficha_id, comp, 'juicios', tipo_hint=tipo_comp)

    programaciones = (
        FichaCompetenciaProgramacion.query
        .options(joinedload(FichaCompetenciaProgramacion.instructor))
        .filter_by(ficha_id=ficha_id)
        .all()
    )
    for prog in programaciones:
        item = _registrar(mapa, ficha_id, prog.competencia, 'planeacion_fechas')
        if item:
            inst_nombre = prog.instructor.nombre if prog.instructor else None
            _aplicar_rango(item, prog.fecha_inicio, prog.fecha_fin, inst_nombre)
            if prog.fecha_inicio and prog.fecha_fin:
                item['programada'] = True
                item['estado'] = 'programada'

    asignaciones = (
        AsignacionProgramacion.query
        .options(joinedload(AsignacionProgramacion.instructor))
        .filter(AsignacionProgramacion.ficha_id == ficha_id, AsignacionProgramacion.competencia.isnot(None))
        .all()
    )
    for asig in asignaciones:
        item = _registrar(mapa, ficha_id, asig.competencia, 'asignaciones')
        if item:
            item['asignaciones_count'] += 1
            item['programada'] = True
            item['estado'] = 'programada'
            _aplicar_rango(item, asig.fecha_inicio, asig.fecha_fin, asig.instructor.nombre if asig.instructor else None)

    return sorted(
        mapa.values(),
        key=lambda c: (1 if c['programada'] else 0, _ORDEN_TIPO.get(c['tipo'], 9), c['nombre'].casefold()),
    )
