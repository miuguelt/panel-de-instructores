"""Seed and query the CGAO training catalogue (node -> area -> executing team)."""

from __future__ import annotations

import json
from pathlib import Path

from app import db
from app.domain import catalogo_formacion as dominio
from app.models.catalogo_formacion import AreaFormacion, Carrera, NodoFormacion, ProgramaFormacion
from app.models.equipo import EquipoEjecutor

RUTA_CATALOGO = Path(__file__).resolve().parent.parent / 'normativa' / 'catalogo_cgao_velez.json'


def cargar_datos(ruta: Path | None = None) -> dict:
    return json.loads(Path(ruta or RUTA_CATALOGO).read_text(encoding='utf-8'))


def _por_nombre(modelo, nombre):
    return modelo.query.filter_by(nombre=nombre).first()


def sembrar_catalogo(ruta: Path | None = None) -> dict[str, int]:
    """Idempotent upsert by natural key. Never overrides a team chosen by coordination."""
    datos = cargar_datos(ruta)
    creados = {'nodos': 0, 'areas': 0, 'equipos': 0, 'carreras': 0, 'programas': 0}
    areas: dict[str, AreaFormacion] = {}
    for orden, nodo_datos in enumerate(datos['nodos'], start=1):
        nodo = _por_nombre(NodoFormacion, nodo_datos['nombre'])
        if nodo is None:
            nodo = NodoFormacion(nombre=nodo_datos['nombre'], orden=orden)
            db.session.add(nodo)
            db.session.flush()
            creados['nodos'] += 1
        for area_datos in nodo_datos['areas']:
            area = _por_nombre(AreaFormacion, area_datos['nombre'])
            if area is None:
                area = AreaFormacion(nombre=area_datos['nombre'], nodo_id=nodo.id)
                db.session.add(area)
                creados['areas'] += 1
            area.palabras_clave = '|'.join(dominio.normalizar(p) for p in area_datos['palabras'])
            if area.equipo_id is None:
                equipo = _por_nombre(EquipoEjecutor, area_datos['nombre'])
                if equipo is None:
                    equipo = EquipoEjecutor(nombre=area_datos['nombre'],
                                            descripcion=f"Área de {nodo_datos['nombre']}")
                    db.session.add(equipo)
                    db.session.flush()
                    creados['equipos'] += 1
                area.equipo_id = equipo.id
            db.session.flush()
            areas[area.nombre] = area

    for carrera_datos in datos['carreras']:
        carrera = _por_nombre(Carrera, carrera_datos['nombre'])
        if carrera is None:
            carrera = Carrera(nombre=carrera_datos['nombre'])
            db.session.add(carrera)
            creados['carreras'] += 1
        carrera.area_id = areas[carrera_datos['area']].id

    for programa_datos in datos['programas']:
        programa = _por_nombre(ProgramaFormacion, programa_datos['nombre'])
        if programa is None:
            programa = ProgramaFormacion(nombre=programa_datos['nombre'])
            db.session.add(programa)
            creados['programas'] += 1
        programa.codigo = programa_datos.get('codigo') or programa.codigo
        programa.nivel = programa_datos.get('nivel')
        programa.area_id = areas[programa_datos['area']].id
    db.session.commit()
    return creados


def asegurar_catalogo() -> None:
    """Seed lazily when the catalogue tables are still empty."""
    if db.session.query(AreaFormacion.id).first() is None:
        sembrar_catalogo()


def palabras_por_area() -> dict[str, list[str]]:
    return {a.nombre: a.palabras for a in AreaFormacion.query.order_by(AreaFormacion.id).all()}


def area_para_carrera(carrera: Carrera | None, texto_libre: str | None) -> AreaFormacion | None:
    if carrera is not None and carrera.area is not None:
        return carrera.area
    nombre = dominio.area_por_texto(texto_libre, palabras_por_area())
    return _por_nombre(AreaFormacion, nombre) if nombre else None


def equipo_para_programa(connection, codigo: str | None, nombre: str | None) -> int | None:
    """Team id for a programme, resolved with the flush connection (usable in mapper events)."""
    filas = connection.execute(
        db.select(AreaFormacion.nombre, AreaFormacion.palabras_clave, AreaFormacion.equipo_id)
        .order_by(AreaFormacion.id)
    ).all()
    if not filas:
        return None
    por_codigo = dict(connection.execute(
        db.select(ProgramaFormacion.codigo, AreaFormacion.nombre)
        .join(AreaFormacion, ProgramaFormacion.area_id == AreaFormacion.id)
        .where(ProgramaFormacion.codigo.isnot(None))
    ).all())
    palabras = {f.nombre: [p for p in (f.palabras_clave or '').split('|') if p] for f in filas}
    area = dominio.area_de_programa(codigo, nombre, por_codigo, palabras)
    return next((f.equipo_id for f in filas if f.nombre == area), None)


def asignar_equipos_a_fichas_sin_equipo() -> int:
    """Backfill: fichas without team receive the team of their programme area."""
    from app.models.ficha import Ficha

    conexion = db.session.connection()
    total = 0
    for ficha in Ficha.query.filter(Ficha.equipo_id.is_(None)).all():
        equipo_id = equipo_para_programa(conexion, ficha.codigo_programa, ficha.nombre_programa)
        if equipo_id:
            ficha.equipo_id = equipo_id
            total += 1
    db.session.commit()
    return total
