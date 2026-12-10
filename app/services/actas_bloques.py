"""Planificador puro de bloques narrativos y subtablas dentro del desarrollo de actas."""

from __future__ import annotations

import re
from typing import Any

from app.services.actas_redaccion import pluralizar

_RE_SECCION_N1 = re.compile(r'^(\d+)\.\s+.+$')

ORDEN_SUBTABLAS = (
    'resumen_alistamiento',
    'resumen_indicadores',
    'resumen_cierre',
    'resumen_estados',
    'tabla_fases',
    'tabla_competencias',
    'aprendices_por_estado',
    'tabla_aprendices_cierre',
)

# Claves que se expanden en una subtabla por grupo (p. ej., un estado de aprendiz).
CLAVES_EXPANDIBLES = frozenset({'aprendices_por_estado'})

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
    'resumen_estados': {
        'titulo': 'Resumen de aprendices por estado:',
        'encabezados': ['Estado', 'Cantidad', '% del total'],
        'col_widths_in': [3.22, 1.40, 1.60],
        'center_cols': (1, 2),
        'justify_cols': (),
        'bold_cols': (0,),
    },
    'aprendices_por_estado': {
        'titulo': 'Aprendices por estado:',
        'encabezados': ['No.', 'Aprendiz', 'Documento', 'Observación'],
        'col_widths_in': [0.45, 2.30, 1.30, 2.17],
        'center_cols': (0, 2),
        'justify_cols': (3,),
        'bold_cols': (1,),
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
        '2': ('resumen_alistamiento', 'resumen_estados'),
        '3': ('tabla_fases',),
    },
    'avance': {
        '1': ('resumen_indicadores',),
        '2': ('resumen_estados', 'aprendices_por_estado'),
        '4': ('tabla_fases', 'tabla_competencias'),
    },
    'cierre': {
        '2': ('tabla_competencias',),
        '3': ('resumen_cierre', 'resumen_estados', 'aprendices_por_estado', 'tabla_aprendices_cierre'),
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
    if clave == 'resumen_estados':
        return [
            [
                str(item.get('estado') or ''),
                str(item.get('cantidad') or '0'),
                str(item.get('porcentaje') or ''),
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


def _bloques_de_clave(clave: str, datos: dict[str, Any]) -> list[dict[str, Any]]:
    """Genera los bloques de subtabla de una clave; las expandibles dan uno por grupo."""
    if clave not in CLAVES_EXPANDIBLES:
        filas = extraer_filas_subtabla(clave, datos)
        if not filas:
            return []
        return [{'tipo': 'subtabla', 'clave': clave, 'spec': ESPEC_SUBTABLAS[clave], 'filas': filas}]

    crudo = datos.get(clave) if isinstance(datos, dict) else None
    if not isinstance(crudo, list):
        return []
    bloques: list[dict[str, Any]] = []
    for grupo in crudo:
        if not isinstance(grupo, dict):
            continue
        miembros = grupo.get('aprendices')
        if not isinstance(miembros, list) or not miembros:
            continue
        estado = str(grupo.get('estado') or 'Sin estado registrado')
        spec = dict(ESPEC_SUBTABLAS[clave])
        spec['titulo'] = f'{estado} ({pluralizar(len(miembros), "aprendiz", "aprendices")}):'
        bloques.append({
            'tipo': 'subtabla',
            'clave': clave,
            'grupo': estado,
            'spec': spec,
            'filas': [
                [
                    str(idx),
                    str(m.get('nombre') or ''),
                    str(m.get('documento') or ''),
                    str(m.get('observacion') or ''),
                ]
                for idx, m in enumerate(miembros, 1)
                if isinstance(m, dict)
            ],
        })
    return bloques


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
    bloques_por_clave = {
        clave: _bloques_de_clave(clave, datos_dict)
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
                propios = bloques_por_clave.get(clave) or []
                if propios and clave not in usadas:
                    usadas.add(clave)
                    bloques.extend(propios)

    if extras_inicio:
        bloques.append({
            'tipo': 'extras',
            'items': list(extras_inicio),
        })

    for clave in ORDEN_SUBTABLAS:
        if clave in usadas:
            continue
        propios = bloques_por_clave.get(clave) or []
        if propios:
            usadas.add(clave)
            bloques.extend(propios)

    return bloques


__all__ = [
    'ANCLAJES_SUBTABLAS',
    'CLAVES_EXPANDIBLES',
    'ESPEC_SUBTABLAS',
    'ORDEN_SUBTABLAS',
    'extraer_filas_subtabla',
    'planificar_bloques_desarrollo',
]
