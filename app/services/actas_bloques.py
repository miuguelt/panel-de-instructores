"""Planificador puro de bloques narrativos y subtablas dentro del desarrollo de actas."""

from __future__ import annotations

import re
from typing import Any

_RE_SECCION_N1 = re.compile(r'^(\d+)\.\s+.+$')

ORDEN_SUBTABLAS = (
    'resumen_alistamiento',
    'resumen_indicadores',
    'resumen_cierre',
    'tabla_fases',
    'tabla_competencias',
    'tabla_aprendices_cierre',
)

ESPEC_SUBTABLAS: dict[str, dict[str, Any]] = {
    'resumen_alistamiento': {
        'titulo': 'Resumen ejecutivo del alistamiento inicial:',
        'encabezados': ['Aspecto verificado', 'Detalle'],
        'col_widths_in': [1.95, 4.27],
        'center_cols': (),
        'justify_cols': (1,),
        'bold_cols': (0,),
    },
    'resumen_indicadores': {
        'titulo': 'Indicadores clave de seguimiento académico:',
        'encabezados': ['Indicador', 'Estado', 'Detalle'],
        'col_widths_in': [1.85, 1.22, 3.15],
        'center_cols': (1,),
        'justify_cols': (2,),
        'bold_cols': (0,),
    },
    'resumen_cierre': {
        'titulo': 'Resumen cuantitativo del estado de aprendices:',
        'encabezados': ['Grupo de aprendices', 'Cantidad', 'Observación'],
        'col_widths_in': [2.35, 0.82, 3.05],
        'center_cols': (1,),
        'justify_cols': (2,),
        'bold_cols': (0,),
    },
    'tabla_fases': {
        'titulo': 'Duraciones establecidas por fases del proyecto formativo:',
        'encabezados': ['Fases del proyecto formativo', 'Fecha de inicio', 'Fecha de finalización', 'Duración'],
        'col_widths_in': [1.97, 1.28, 1.37, 1.60],
        'center_cols': (1, 2, 3),
        'justify_cols': (),
        'bold_cols': (),
    },
    'tabla_competencias': {
        'titulo': 'Detalle de competencias, aprendices evaluados y resultados de aprendizaje (RAPs):',
        'encabezados': ['Nombre de la competencia', 'Evaluados', 'Por evaluar', 'Observaciones'],
        'col_widths_in': [2.15, 0.72, 0.80, 2.55],
        'center_cols': (1, 2),
        'justify_cols': (3,),
        'bold_cols': (),
    },
    'tabla_aprendices_cierre': {
        'titulo': 'Estado final detallado de aprendices de la ficha:',
        'encabezados': ['Aprendiz', 'Documento', 'Estado', 'Observación / Pendientes'],
        'col_widths_in': [2.10, 1.15, 1.25, 1.72],
        'center_cols': (1, 2),
        'justify_cols': (3,),
        'bold_cols': (0,),
    },
}

ANCLAJES_SUBTABLAS: dict[str, dict[str, tuple[str, ...]]] = {
    'inicio': {
        '2': ('resumen_alistamiento',),
        '3': ('tabla_fases',),
    },
    'avance': {
        '1': ('resumen_indicadores',),
        '4': ('tabla_fases', 'tabla_competencias'),
    },
    'cierre': {
        '2': ('tabla_competencias',),
        '3': ('resumen_cierre', 'tabla_aprendices_cierre'),
    },
}


def extraer_filas_subtabla(clave: str, datos: dict[str, Any]) -> list[list[str]]:
    """Convierte los registros estructurados de ``datos`` en filas tabulares listas para renderizar."""
    crudo = datos.get(clave) if isinstance(datos, dict) else None
    if not isinstance(crudo, list) or not crudo:
        return []

    if clave == 'resumen_alistamiento':
        return [
            [str(item.get('aspecto') or ''), str(item.get('detalle') or '')]
            for item in crudo
        ]
    if clave == 'resumen_indicadores':
        return [
            [
                str(item.get('indicador') or ''),
                str(item.get('valor') or ''),
                str(item.get('detalle') or ''),
            ]
            for item in crudo
        ]
    if clave == 'resumen_cierre':
        return [
            [
                str(item.get('grupo') or ''),
                str(item.get('cantidad') or '0'),
                str(item.get('detalle') or ''),
            ]
            for item in crudo
        ]
    if clave == 'tabla_fases':
        return [
            [
                str(f.get('fase') or ''),
                str(f.get('fecha_inicio') or ''),
                str(f.get('fecha_fin') or ''),
                str(f.get('duracion') or ''),
            ]
            for f in crudo
        ]
    if clave == 'tabla_competencias':
        return [
            [
                f"{c.get('numero', idx)}. {c.get('competencia', '')}",
                str(c.get('evaluados', 0)),
                str(c.get('por_evaluar', 0)),
                str(c.get('observaciones', '')),
            ]
            for idx, c in enumerate(crudo, 1)
        ]
    if clave == 'tabla_aprendices_cierre':
        return [
            [
                str(a.get('nombre') or ''),
                str(a.get('documento') or ''),
                str(a.get('estado') or ''),
                str(a.get('observacion') or ''),
            ]
            for a in crudo
        ]
    return []


def _dividir_secciones(texto_desarrollo: str) -> list[tuple[str | None, list[str]]]:
    """Agrupa las líneas no vacías del desarrollo por encabezado numerado de nivel 1."""
    secciones: list[tuple[str | None, list[str]]] = []
    sec_actual: str | None = None
    buffer: list[str] = []

    for raw in (texto_desarrollo or '').splitlines():
        limpia = raw.rstrip()
        if not limpia.strip():
            continue
        tiene_sangria = len(limpia) > len(limpia.lstrip(' \t'))
        m = _RE_SECCION_N1.match(limpia.strip()) if not tiene_sangria else None
        if m and len(limpia.strip()) <= 160:
            if buffer:
                secciones.append((sec_actual, buffer))
            sec_actual = m.group(1)
            buffer = [limpia]
        else:
            buffer.append(limpia)

    if buffer:
        secciones.append((sec_actual, buffer))
    return secciones


def planificar_bloques_desarrollo(
    tipo: str,
    texto_desarrollo: str,
    datos: dict[str, Any] | None,
    extras_inicio: list[tuple[str, bool]] | None = None,
) -> list[dict[str, Any]]:
    """Planifica la secuencia ordenada de bloques de texto, extras y subtablas para DOCX y HTML."""
    datos_dict = datos if isinstance(datos, dict) else {}
    filas_por_clave = {
        clave: extraer_filas_subtabla(clave, datos_dict)
        for clave in ORDEN_SUBTABLAS
    }
    anclajes = ANCLAJES_SUBTABLAS.get(tipo, {})
    usadas: set[str] = set()
    bloques: list[dict[str, Any]] = []

    for sec_id, lineas in _dividir_secciones(texto_desarrollo):
        bloques.append({
            'tipo': 'texto',
            'seccion': sec_id,
            'lineas': lineas,
            'texto': '\n'.join(lineas),
        })
        if sec_id and sec_id in anclajes:
            for clave in anclajes[sec_id]:
                filas = filas_por_clave.get(clave) or []
                if filas and clave not in usadas:
                    usadas.add(clave)
                    bloques.append({
                        'tipo': 'subtabla',
                        'clave': clave,
                        'spec': ESPEC_SUBTABLAS[clave],
                        'filas': filas,
                    })

    if extras_inicio:
        bloques.append({
            'tipo': 'extras',
            'items': list(extras_inicio),
        })

    for clave in ORDEN_SUBTABLAS:
        if clave in usadas:
            continue
        filas = filas_por_clave.get(clave) or []
        if filas:
            usadas.add(clave)
            bloques.append({
                'tipo': 'subtabla',
                'clave': clave,
                'spec': ESPEC_SUBTABLAS[clave],
                'filas': filas,
            })

    return bloques


__all__ = [
    'ANCLAJES_SUBTABLAS',
    'ESPEC_SUBTABLAS',
    'ORDEN_SUBTABLAS',
    'extraer_filas_subtabla',
    'planificar_bloques_desarrollo',
]
