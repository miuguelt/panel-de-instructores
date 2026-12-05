"""Recopilación y normalización de fuentes para generar GFPI-F-134 V05."""

from __future__ import annotations

import re
from types import SimpleNamespace

from flask import current_app, has_app_context
from sqlalchemy import func

from app import db
from app.models.archivo_ficha import ArchivoFichaVersion, TIPO_PROGRAMA, TIPO_REPORTE_JUICIOS
from app.models.ficha import Ficha
from app.models.ficha_instructor import FichaInstructor
from app.models.instructor import Instructor
from app.models.juicio import JuicioEvaluativo
from app.models.planeacion_pedagogica import PlaneacionPedagogica, REGIONAL_CENTRO_DEFECTO
from app.models.programacion import AsignacionProgramacion
from app.services.archivos import resolver_archivo_subido
from app.services.importacion_ficha import clasificar_competencia, leer_metadata_archivo
from app.services.programa_formacion import parsear_programa
from app.services.versiones_archivos import ultima_version


def normalizar_regional_centro(regional: str = '', centro: str = '') -> str:
    """Convierte los rótulos de SOFIA Plus en el nombre oficial del centro."""
    reg_limpia = re.sub(r'^\s*\d+\s*[-–]\s*', '', str(regional or '')).strip()
    cen_limpio = re.sub(r'^\s*\d+\s*[-–]\s*', '', str(centro or '')).strip()
    if not reg_limpia and not cen_limpio:
        return REGIONAL_CENTRO_DEFECTO
    if 'AGROEMPRESARIAL DEL ORIENTE' in f'{reg_limpia} {cen_limpio}'.upper() and 'SANTANDER' in reg_limpia.upper():
        return REGIONAL_CENTRO_DEFECTO
    partes = [p.title() for p in (reg_limpia, cen_limpio) if p]
    return ', '.join(partes) if partes else REGIONAL_CENTRO_DEFECTO


def normalizar_modalidad(valor: str = '') -> str:
    """Normaliza la modalidad de formación declarada en SOFIA Plus o en la ficha."""
    texto = str(valor or '').strip().lower()
    if 'virtual' in texto:
        return 'Virtual'
    if 'distancia' in texto:
        return 'A distancia'
    if 'combinad' in texto or 'mixt' in texto:
        return 'Combinada'
    return 'Presencial'


def leer_metadatos_reporte_version(version_reporte: ArchivoFichaVersion | None) -> dict:
    """Lee la cabecera del último Reporte de Juicios desde metadata o archivo."""
    if not version_reporte:
        return {}
    meta = dict(version_reporte.metadata_dict or {})
    if (meta.get('modalidad_formacion') and meta.get('centro_formacion')) or not version_reporte.ruta_archivo:
        return meta
    try:
        raiz, relativa, _ = resolver_archivo_subido(version_reporte.ruta_archivo)
        ruta = raiz / relativa
        if ruta.is_file():
            with ruta.open('rb') as stream:
                leido = leer_metadata_archivo(SimpleNamespace(stream=stream, filename=ruta.name))
            meta.update({k: v for k, v in leido.items() if v})
    except Exception:
        pass
    return meta


def obtener_programa_para_generacion(ficha) -> tuple[dict | None, ArchivoFichaVersion | None]:
    """Obtiene el programa parseado completo desde la ficha o una ficha hermana."""
    version_prog = ultima_version(ficha.id, TIPO_PROGRAMA, solo_procesadas=True)
    if not version_prog and ficha.codigo_programa:
        version_prog = (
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
    if not version_prog:
        return None, None
    try:
        raiz, relativa, _ = resolver_archivo_subido(version_prog.ruta_archivo)
        ruta = raiz / relativa
        if ruta.is_file():
            return parsear_programa(ruta), version_prog
    except Exception:
        if has_app_context():
            current_app.logger.exception('Error al leer Programa %s para GFPI-F-134', version_prog.id)
    if isinstance(version_prog.contenido_extraido_json, dict):
        return version_prog.contenido_extraido_json, version_prog
    return None, version_prog


def obtener_instructores_candidatos(ficha) -> list[dict]:
    """Reúne instructores vinculados, programados y responsables de la ficha."""
    vistos: set[str] = set()
    equipo: list[dict] = []

    def _agregar(nombre: str, rol: str):
        limpio = re.sub(r'\s+', ' ', str(nombre or '')).strip()
        if limpio and limpio.lower() not in vistos:
            vistos.add(limpio.lower())
            equipo.append({'nombre': limpio, 'rol': rol})

    responsable = db.session.get(Instructor, ficha.instructor_id) if ficha.instructor_id else None
    if responsable:
        _agregar(responsable.nombre, 'Líder de ficha')

    for modelo_rel, rol in ((FichaInstructor, 'Equipo ejecutor'), (AsignacionProgramacion, 'Programación')):
        filas = (
            db.session.query(Instructor)
            .join(modelo_rel, modelo_rel.instructor_id == Instructor.id)
            .filter(modelo_rel.ficha_id == ficha.id)
            .order_by(Instructor.nombre.asc())
            .all()
        )
        for inst in filas:
            _agregar(inst.nombre, rol)
    return equipo


def obtener_programacion_por_competencia(ficha_id: int) -> dict[str, list[str]]:
    """Mapa de nombres de instructores programados por clave de competencia."""
    filas = (
        db.session.query(AsignacionProgramacion.competencia, Instructor.nombre)
        .join(Instructor, Instructor.id == AsignacionProgramacion.instructor_id)
        .filter(AsignacionProgramacion.ficha_id == ficha_id, AsignacionProgramacion.competencia.isnot(None))
        .all()
    )
    mapa: dict[str, list[str]] = {}
    for comp, nombre in filas:
        clave = re.sub(r'\s+', ' ', str(comp or '')).strip().lower()
        if clave and nombre:
            lista = mapa.setdefault(clave, [])
            if nombre not in lista:
                lista.append(nombre)
    return mapa


def reconstruir_competencias_desde_juicios(ficha_id: int) -> list[dict]:
    """Respaldo mínimo cuando la ficha aún no tiene PDF de Programa cargado."""
    filas = (
        db.session.query(JuicioEvaluativo.competencia, JuicioEvaluativo.resultado_aprendizaje, func.count(JuicioEvaluativo.id))
        .filter(JuicioEvaluativo.ficha_id == ficha_id)
        .group_by(JuicioEvaluativo.competencia, JuicioEvaluativo.resultado_aprendizaje)
        .order_by(JuicioEvaluativo.competencia.asc(), JuicioEvaluativo.resultado_aprendizaje.asc())
        .all()
    )
    por_comp: dict[str, dict] = {}
    for comp_raw, rap_raw, _cnt in filas:
        comp_txt = re.sub(r'^\s*\d+\s*[-–]\s*', '', str(comp_raw or '')).strip()
        rap_txt = re.sub(r'^\s*\d+\s*[-–]\s*', '', str(rap_raw or '')).strip()
        if not comp_txt:
            continue
        item = por_comp.setdefault(comp_txt, {
            'nombre': comp_txt, 'norma': comp_txt, 'codigo_norma': '', 'horas': 0,
            'tipo': 'productiva' if 'etapa practica' in comp_txt.lower() else clasificar_competencia(comp_txt),
            'resultados': [], 'conocimientos_proceso': [], 'conocimientos_saber': [],
            'criterios_evaluacion': [], 'perfil_instructor': {},
        })
        if rap_txt:
            num_match = re.match(r'^(\d{1,2})[.\-\s]+(.+)$', rap_txt)
            numero = num_match.group(1).zfill(2) if num_match else str(len(item['resultados']) + 1).zfill(2)
            nombre_rap = num_match.group(2).strip() if num_match else rap_txt
            if not any(r['nombre'] == nombre_rap for r in item['resultados']):
                item['resultados'].append({'numero': numero, 'nombre': nombre_rap})
    return list(por_comp.values())


def buscar_planeacion_reutilizable(ficha_id: int, codigo_programa_base: str) -> PlaneacionPedagogica | None:
    """Busca la planeación V05 más reciente de otra ficha del mismo programa."""
    codigo = str(codigo_programa_base or '').strip()
    if not codigo:
        return None
    return (
        PlaneacionPedagogica.query
        .filter(
            PlaneacionPedagogica.ficha_id != ficha_id,
            PlaneacionPedagogica.codigo_programa_base == codigo,
            PlaneacionPedagogica.es_vigente.is_(True),
        )
        .order_by(PlaneacionPedagogica.actualizada_en.desc())
        .first()
    )


def recopilar_fuentes_ficha(ficha) -> dict:
    """Consolida todas las fuentes disponibles para proponer el GFPI-F-134 V05."""
    version_reporte = ultima_version(ficha.id, TIPO_REPORTE_JUICIOS, solo_procesadas=True)
    meta_reporte = leer_metadatos_reporte_version(version_reporte)
    programa, version_programa = obtener_programa_para_generacion(ficha)
    meta_prog = (programa or {}).get('metadata') or {}
    codigo_base = str(meta_prog.get('codigo_programa') or meta_reporte.get('codigo_programa') or ficha.codigo_programa or '').strip()
    version_prog = str(meta_prog.get('version_programa') or meta_reporte.get('version_programa') or '1').strip()

    return {
        'programa': programa,
        'version_programa': version_programa,
        'version_reporte': version_reporte,
        'meta_reporte': meta_reporte,
        'codigo_programa_base': codigo_base,
        'version_programa_str': version_prog,
        'denominacion_programa': (meta_prog.get('nombre_programa') or meta_reporte.get('nombre_programa') or ficha.nombre_programa or '').rstrip('.').strip(),
        'modalidad_formacion': normalizar_modalidad(meta_reporte.get('modalidad_formacion', '')),
        'tipo_formacion': meta_prog.get('tipo_programa') or 'Titulada',
        'regional_centro': normalizar_regional_centro(meta_reporte.get('regional', ''), meta_reporte.get('centro_formacion', '')),
        'instructores_candidatos': obtener_instructores_candidatos(ficha),
        'programacion_competencias': obtener_programacion_por_competencia(ficha.id),
        'respaldo_juicios': [] if programa else reconstruir_competencias_desde_juicios(ficha.id),
        'plantilla_reutilizable': buscar_planeacion_reutilizable(ficha.id, codigo_base),
    }
