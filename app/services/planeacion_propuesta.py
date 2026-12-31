"""Construcción de la propuesta estructurada GFPI-F-134 Versión 05."""

from __future__ import annotations
from app.helpers import fecha_hoy_colombia

import re
from datetime import date

from app.models.planeacion_pedagogica import REGIONAL_CENTRO_DEFECTO
from app.services.planeacion_fuentes import recopilar_fuentes_ficha
from app.services.planeacion_pedagogia_texto import (
    inferir_fase_competencia,
    sintetizar_actividad_aprendizaje,
    sintetizar_ambiente,
    sintetizar_estrategias,
    sintetizar_evidencia,
    sintetizar_instructores,
    sintetizar_materiales,
)
from app.services.planeacion_temporal import (
    asignar_actividades_proyecto_y_tiempos,
    peso_complejidad_rap,
    repartir_horas_ponderadas,
)
from app.services.programa_formacion_detalle import segmentar_items_por_rap


_ORDEN_FASE = {'ANÁLISIS': 0, 'PLANEACIÓN': 1, 'EJECUCIÓN': 2, 'EVALUACIÓN': 3, 'No aplica': 4}


def repartir_horas_competencia(horas_totales: float | int, cantidad_raps: int, porcentaje_directo: int = 80) -> list[tuple[int, int]]:
    """Reparte las horas oficiales de una competencia en enteros exactos por RAP."""
    return repartir_horas_ponderadas(horas_totales, [1.0] * max(int(cantidad_raps or 1), 1), porcentaje_directo)


def _nombre_competencia_limpio(comp: dict) -> str:
    codigo = str(comp.get('codigo_norma') or '').strip()
    nombre = re.sub(r'\s+', ' ', str(comp.get('nombre') or '')).strip()
    norma = re.sub(r'\s+', ' ', str(comp.get('norma') or '')).strip()
    if comp.get('tipo') == 'productiva':
        return 'ETAPA PRÁCTICA (Resultados de Aprendizaje Etapa Productiva)'
    if not nombre or re.match(r'^4\.\d', nombre):
        nombre = norma or 'Competencia sin nombre'
    base = f'{nombre} — {norma}' if (norma and norma.lower() != nombre.lower() and len(nombre) < 40) else nombre
    return f'{codigo} - {base}' if codigo and codigo not in base else base


def _resultados_ordenados(comp: dict) -> list[dict]:
    resultados = list(comp.get('resultados') or [])
    if not resultados:
        texto = (
            'Aplicar en la resolución de problemas reales del sector productivo los conocimientos, '
            'habilidades y destrezas pertinentes a las competencias del programa de formación '
            'asumiendo estrategias y metodologías de autogestión.'
            if comp.get('tipo') == 'productiva'
            else (comp.get('norma') or comp.get('nombre') or 'Resultado de aprendizaje')
        )
        return [{'numero': '01', 'nombre': texto}]

    def _clave_orden(item: dict) -> tuple[int, str]:
        try:
            return (int(item.get('numero') or 99), str(item.get('nombre') or ''))
        except (TypeError, ValueError):
            return (99, str(item.get('nombre') or ''))

    return sorted(resultados, key=_clave_orden)


def _instructores_para_competencia(comp: dict, mapa_prog: dict[str, list[str]]) -> list[str]:
    if not mapa_prog:
        return []
    nombre = re.sub(r'\s+', ' ', str(comp.get('nombre') or '')).strip().lower()
    norma = re.sub(r'\s+', ' ', str(comp.get('norma') or '')).strip().lower()
    codigo = str(comp.get('codigo_norma') or '').strip()
    for clave, lista in mapa_prog.items():
        if (codigo and codigo in clave) or (nombre and nombre in clave) or (clave in nombre) or (norma and norma in clave):
            return lista
    return []


def _formatear_vinetas(items: list[str]) -> str:
    return '\n'.join(
        f'• {txt}'
        for txt in (re.sub(r'\s+', ' ', str(i or '')).strip() for i in (items or []))
        if txt and not txt.endswith(':')
    )


def _filas_de_competencia(
    comp: dict, modalidad: str, tipo_formacion: str, regional_centro: str,
    ambientes_pdf: dict, materiales_pdf: list[str], mapa_prog: dict[str, list[str]],
    porcentaje_directo: int, nombre_proyecto: str = '',
) -> list[dict]:
    resultados = _resultados_ordenados(comp)
    tipo_comp = comp.get('tipo') or 'tecnica'
    comp_etiqueta = _nombre_competencia_limpio(comp)
    nombre_oficial = str(comp.get('nombre') or '').strip()
    instructores_prog = _instructores_para_competencia(comp, mapa_prog)

    saber_raw = list(comp.get('conocimientos_saber') or [])
    proceso_raw = list(comp.get('conocimientos_proceso') or [])
    criterios_raw = list(comp.get('criterios_evaluacion') or [])
    saber_seg = segmentar_items_por_rap(saber_raw, resultados)
    proceso_seg = segmentar_items_por_rap(proceso_raw, resultados)
    criterios_seg = segmentar_items_por_rap(criterios_raw, resultados)

    pesos = [
        peso_complejidad_rap(
            res.get('nombre', ''),
            saber_seg.get(idx) or saber_raw,
            proceso_seg.get(idx) or proceso_raw,
            criterios_seg.get(idx) or criterios_raw,
        )
        for idx, res in enumerate(resultados)
    ]
    horas_rap = (
        [(0, 0) for _ in resultados]
        if tipo_comp == 'productiva'
        else repartir_horas_ponderadas(comp.get('horas') or 0, pesos, porcentaje_directo)
    )

    filas: list[dict] = []
    for idx, res in enumerate(resultados):
        num = str(res.get('numero') or f'{idx + 1:02d}').strip()
        rap_nombre = re.sub(r'\s+', ' ', str(res.get('nombre') or '')).strip()
        rap_texto = f'{num} - {rap_nombre}' if num and not rap_nombre.startswith(num) else rap_nombre
        saberes_s = saber_seg.get(idx) or saber_raw
        saberes_p = proceso_seg.get(idx) or proceso_raw
        criterios_r = criterios_seg.get(idx) or criterios_raw
        fase, act_proyecto = inferir_fase_competencia(
            comp_etiqueta, tipo_comp, rap_nombre=rap_nombre, indice_rap=idx,
            total_raps=len(resultados), tipo_formacion=tipo_formacion, nombre_oficial=nombre_oficial,
        )
        directas, indep = horas_rap[idx]
        obs = f'Duración estimada etapa productiva: {int(round(comp.get("horas") or 0))} horas.' if tipo_comp == 'productiva' else ''

        filas.append({
            'fase': fase,
            'actividad_proyecto': act_proyecto,
            'competencia': comp_etiqueta,
            'competencia_codigo': str(comp.get('codigo_norma') or ''),
            'competencia_tipo': tipo_comp,
            'resultado_aprendizaje': rap_texto,
            'rap_numero': num,
            'saberes_conceptos': _formatear_vinetas(saberes_s),
            'saberes_proceso': _formatear_vinetas(saberes_p),
            'criterios_evaluacion': _formatear_vinetas(criterios_r),
            'actividad_aprendizaje': sintetizar_actividad_aprendizaje(rap_nombre, saberes_p, tipo_comp, nombre_proyecto),
            'horas_directas': directas,
            'horas_independientes': indep,
            'evidencia': sintetizar_evidencia(rap_nombre, saberes_s, saberes_p, criterios_r, tipo_comp, nombre_proyecto),
            'estrategias_didacticas': sintetizar_estrategias(tipo_comp, comp_etiqueta),
            'ambiente': sintetizar_ambiente(modalidad, ambientes_pdf, tipo_comp, regional_centro),
            'materiales': sintetizar_materiales(modalidad, materiales_pdf, tipo_comp, comp_etiqueta),
            'instructores_responsables': sintetizar_instructores(
                comp_etiqueta, tipo_comp, comp.get('perfil_instructor') or {}, instructores_prog,
            ),
            'observaciones': obs,
            'trimestre_mes': '',
            'trimestre_sugerido': '',
            'es_etapa_practica': tipo_comp == 'productiva',
        })
    return filas


def construir_propuesta_planeacion(
    ficha, *, fecha_elaboracion: date | None = None, porcentaje_directo: int = 80,
    incluir_etapa_practica: bool = True, clasificacion_informacion: str = 'publica',
    nombre_proyecto: str = '', codigo_proyecto: str = '', modalidad_override: str = '', hoy: date | None = None,
) -> dict:
    """Genera el diccionario completo listo para editar en UI o exportar a Excel V05."""
    fuentes = recopilar_fuentes_ficha(ficha)
    programa = fuentes['programa']
    tipo_formacion = fuentes['tipo_formacion']
    es_complementaria = str(tipo_formacion).lower().startswith('complement')
    modalidad = modalidad_override.strip() or fuentes['modalidad_formacion']
    regional_centro = fuentes['regional_centro'] or REGIONAL_CENTRO_DEFECTO

    plantilla = fuentes.get('plantilla_reutilizable')
    if not nombre_proyecto and not es_complementaria:
        nombre_proyecto = (
            plantilla.nombre_proyecto
            if (plantilla and plantilla.nombre_proyecto and plantilla.nombre_proyecto != 'No aplica')
            else f'Proyecto formativo — {fuentes["denominacion_programa"]}'
        )
    if not codigo_proyecto and not es_complementaria and plantilla and plantilla.codigo_proyecto:
        codigo_proyecto = plantilla.codigo_proyecto
    if es_complementaria:
        nombre_proyecto, codigo_proyecto = 'No aplica', 'No aplica'

    equipo = [{'nombre': i['nombre'], 'regional_centro': regional_centro} for i in fuentes['instructores_candidatos']]
    if not equipo:
        equipo = [{'nombre': '', 'regional_centro': regional_centro}]

    competencias = list((programa or {}).get('competencias') or fuentes['respaldo_juicios'])
    ambientes_pdf = (programa or {}).get('ambientes') or {}
    materiales_pdf = (programa or {}).get('materiales') or []

    filas: list[dict] = []
    for comp in competencias:
        if (comp.get('tipo') == 'productiva') and not incluir_etapa_practica:
            continue
        filas.extend(_filas_de_competencia(
            comp, modalidad=modalidad, tipo_formacion=tipo_formacion, regional_centro=regional_centro,
            ambientes_pdf=ambientes_pdf, materiales_pdf=materiales_pdf,
            mapa_prog=fuentes['programacion_competencias'], porcentaje_directo=porcentaje_directo,
            nombre_proyecto=nombre_proyecto,
        ))

    filas.sort(key=lambda f: (
        1 if f.get('es_etapa_practica') else 0,
        _ORDEN_FASE.get(f.get('fase', ''), 9),
        0 if 'induccion' in f.get('competencia', '').lower() else (1 if f.get('competencia_tipo') == 'tecnica' else 2),
        f.get('competencia', ''),
        f.get('rap_numero', ''),
    ))

    horas_lectivas_prog = ((programa or {}).get('metadata') or {}).get('horas_lectiva') or 0
    asignar_actividades_proyecto_y_tiempos(filas, ficha=ficha, horas_lectivas_totales=horas_lectivas_prog, tipo_formacion=tipo_formacion)
    cod_base, ver_str = fuentes['codigo_programa_base'], fuentes['version_programa_str']
    return {
        'encabezado': {
            'clasificacion_informacion': clasificacion_informacion,
            'fecha_elaboracion': (fecha_elaboracion or hoy or fecha_hoy_colombia()).strftime('%Y-%m-%d'),
            'denominacion_programa': fuentes['denominacion_programa'], 'modalidad_formacion': modalidad,
            'tipo_formacion': tipo_formacion,
            'codigo_version_programa': f'{cod_base} v {ver_str}'.strip() if cod_base else '',
            'codigo_programa_base': cod_base, 'nombre_proyecto': nombre_proyecto,
            'codigo_proyecto': codigo_proyecto, 'regional_centro': regional_centro,
            'porcentaje_directo': int(porcentaje_directo), 'incluir_etapa_practica': bool(incluir_etapa_practica),
        },
        'equipo_curricular': equipo,
        'filas': filas,
        'estado_fuentes': {
            'tiene_programa_pdf': programa is not None, 'tiene_reporte_juicios': fuentes['version_reporte'] is not None,
            'tiene_plantilla_hermana': plantilla is not None,
            'plantilla_hermana_ficha': plantilla.ficha.codigo if plantilla and plantilla.ficha else '',
            'total_competencias': len({f['competencia'] for f in filas}), 'total_raps': len(filas),
            'horas_directas': sum(int(f.get('horas_directas') or 0) for f in filas),
            'horas_independientes': sum(int(f.get('horas_independientes') or 0) for f in filas),
        },
    }
