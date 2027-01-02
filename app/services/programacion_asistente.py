"""Asistente interactivo de programación: brechas curriculares y sugerencias top-3 en 1 clic."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from typing import Any

from app.models.ambiente import Ambiente
from app.models.ficha import Ficha
from app.models.instructor import Instructor
from app.models.programacion import AsignacionProgramacion
from app.services.ambientes_horarios import detectar_choques_ambiente
from app.services.permisos import fichas_en_alcance
from app.services.programacion_base import (
    ErrorProgramacion,
    TIPOS_ENTRE_EQUIPOS,
    tipo_de_competencia,
)
from app.services.programacion_catalogo_comp import _clave_competencia, competencias_enriquecidas_de_ficha
from app.services.programacion_choques import detectar_choques
from app.services.programacion_cohesion import (
    validar_limites_horas_al_guardar,
    verificar_perfil_instructor_competencia,
)
from app.services.programacion_horas import horas_en_rango


def detectar_brechas_competencias_ficha(ficha: Ficha) -> list[dict[str, Any]]:
    """Cruza competencias curriculares contra horas ya programadas en AsignacionProgramacion."""
    catalogo = competencias_enriquecidas_de_ficha(ficha.id)
    asigs = AsignacionProgramacion.query.filter_by(ficha_id=ficha.id).all()
    horas_prog: dict[str, float] = defaultdict(float)
    for a in asigs:
        if not a.competencia:
            continue
        clave = _clave_competencia(a.competencia)
        horas_prog[clave] += horas_en_rango([a], a.fecha_inicio, a.fecha_fin)

    brechas: list[dict[str, Any]] = []
    for item in catalogo:
        clave = _clave_competencia(item['nombre'])
        prog = round(horas_prog.get(clave, 0.0), 1)
        meta = float(item['horas']) if item.get('horas') else None
        sin_fuente = meta is None
        faltantes = round(max(0.0, meta - prog), 1) if meta is not None else None
        if meta is not None and faltantes == 0:
            continue
        brechas.append({
            'nombre': item['nombre'],
            'tipo': item['tipo'],
            'transversal': bool(item['transversal']),
            'horas_meta': meta,
            'horas_programadas': prog,
            'horas_faltantes': faltantes,
            'sin_fuente_curricular': sin_fuente,
        })
    brechas.sort(key=lambda b: (1 if b['sin_fuente_curricular'] else 0, -(b['horas_faltantes'] or 0), b['nombre'].casefold()))
    return brechas


def _elegir_ambiente_libre(
    ficha: Ficha,
    desde: date,
    hasta: date,
    jornada: str,
    dias_semana: int,
) -> Ambiente | None:
    candidatos = Ambiente.query.filter_by(estado='disponible').order_by(Ambiente.nombre.asc()).all()
    if not candidatos:
        return None
    sede_ficha = ((ficha.ambiente.sede if ficha.ambiente else '') or '').strip().lower()

    def _prioridad(amb: Ambiente) -> tuple[int, int, str]:
        es_hab = 0 if amb.id == ficha.ambiente_id else 1
        misma_sede = 0 if (sede_ficha and (amb.sede or '').strip().lower() == sede_ficha) else 1
        return (es_hab, misma_sede, amb.nombre.casefold())

    for amb in sorted(candidatos, key=_prioridad):
        choque = detectar_choques_ambiente(amb.id, ficha.id, desde, hasta, dias_semana, jornada)
        if not choque['hay_choque']:
            return amb
    return None


def sugerir_asignaciones_para_brecha(
    ficha: Ficha,
    competencia: str,
    desde: date,
    hasta: date,
    jornada: str,
    dias_semana: int = 31,
    *,
    actor: Instructor | None = None,
    top_n: int = 3,
) -> list[dict[str, Any]]:
    """Retorna top-N instructores viables sin choques ni excesos OPS/Planta + ambiente libre."""
    tipo = tipo_de_competencia(ficha.id, competencia)
    es_transversal = tipo in TIPOS_ENTRE_EQUIPOS
    consulta = Instructor.query.filter(Instructor.activo.is_(True), Instructor.rol != 'admin')
    if not es_transversal and ficha.equipo_id:
        consulta = consulta.filter(Instructor.equipo_id == ficha.equipo_id)
    instructores = consulta.order_by(Instructor.nombre.asc()).all()

    ambiente = _elegir_ambiente_libre(ficha, desde, hasta, jornada, dias_semana)
    sugerencias: list[dict[str, Any]] = []
    for inst in instructores:
        datos = {
            'instructor_id': inst.id,
            'ficha_id': ficha.id,
            'fecha_inicio': desde,
            'fecha_fin': hasta,
            'dias_semana': dias_semana,
            'jornada': jornada,
            'horas_sesion': None,
            'excepcion_horas': False,
        }
        if detectar_choques(datos):
            continue
        try:
            validar_limites_horas_al_guardar(inst, datos, actor=actor)
        except ErrorProgramacion:
            continue
        perfil = verificar_perfil_instructor_competencia(inst, ficha, competencia)
        afinidad = 1 if perfil['coincide'] else 0
        horas_est = horas_en_rango(
            [type('_R', (), {'fecha_inicio': desde, 'fecha_fin': hasta, 'dias_semana': dias_semana, 'jornada': jornada, 'horas_sesion': None})()],
            desde, hasta,
        )
        sugerencias.append({
            'instructor': inst,
            'ambiente': ambiente,
            'afinidad_ok': bool(perfil['coincide']),
            'perfil_verificado': bool(perfil['verificado']),
            'mensaje_perfil': perfil.get('mensaje'),
            'horas_estimadas': horas_est,
            'es_transversal': es_transversal,
            'score': (afinidad, 1 if inst.equipo_id == ficha.equipo_id else 0, inst.nombre.casefold()),
        })

    sugerencias.sort(key=lambda s: (-s['score'][0], -s['score'][1], s['score'][2]))
    return sugerencias[:max(1, top_n)]


def construir_radar_brechas_asistente(
    usuario: Instructor,
    desde: date,
    hasta: date,
    *,
    equipo_id: int | None = None,
    ficha_id: int | None = None,
    competencia: str | None = None,
    jornada: str = 'manana',
) -> dict[str, Any]:
    """Construye el radar de brechas curriculares en el alcance del usuario y top-3 sugerencias."""
    filtros = {'equipo_id': equipo_id} if equipo_id else None
    fichas = fichas_en_alcance(usuario, ver_todo=False, filtros=filtros)
    radar = []
    for f in fichas:
        brechas = detectar_brechas_competencias_ficha(f)
        if brechas:
            radar.append({'ficha': f, 'brechas': brechas})

    ficha_sel = next((x['ficha'] for x in radar if x['ficha'].id == ficha_id), radar[0]['ficha'] if radar else None)
    brecha_sel = None
    sugerencias: list[dict[str, Any]] = []
    if ficha_sel is not None:
        brechas_sel = next(x['brechas'] for x in radar if x['ficha'].id == ficha_sel.id)
        brecha_sel = next((b['nombre'] for b in brechas_sel if b['nombre'] == competencia), brechas_sel[0]['nombre'])
        sugerencias = sugerir_asignaciones_para_brecha(
            ficha_sel, brecha_sel, desde, hasta, jornada, actor=usuario,
        )

    return {
        'desde': desde,
        'hasta': hasta,
        'jornada': jornada,
        'radar': radar,
        'ficha_sel': ficha_sel,
        'competencia_sel': brecha_sel,
        'sugerencias': sugerencias,
    }
