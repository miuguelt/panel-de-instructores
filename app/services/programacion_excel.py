"""Exportación en Excel (.xlsx) de la programación mensual o semanal de instructores."""

from __future__ import annotations

import io
from datetime import date
from typing import Any

from openpyxl import Workbook

from app.services.reporte_coordinacion import _hoja

COLUMNAS_ASIGNACIONES = (
    'Equipo instructor', 'Instructor', 'Ficha', 'Programa', 'Equipo ficha',
    'Competencia', 'Apoyo transversal', 'Ambiente', 'Jornada', 'Días', 'Inicio', 'Fin', 'Nota',
)
COLUMNAS_OCUPACION = (
    'Equipo', 'Instructor', 'Estado', 'Días programados', 'Días hábiles',
    'Días libres', 'Porcentaje ocupación',
    'Vinculación', 'Horas programadas', 'Meta horaria', 'Estado horario', 'Norma aplicable',
)
COLUMNAS_PROGRAMAS = (
    'Programa', 'Código programa', 'Ficha', 'Equipo ficha',
    'Días cubiertos', 'Días hábiles', 'Semanas sin cobertura', 'Cobertura (%)',
)


def _filas_asignaciones(filas: list[dict[str, Any]]) -> list[tuple[Any, ...]]:
    vistas: set[int] = set()
    resultado: list[tuple[Any, ...]] = []
    for fila in filas:
        inst = fila['instructor']
        eq_inst = inst.equipo.nombre if inst.equipo else 'Sin equipo asignado'
        for asig in fila.get('asignaciones', []):
            if asig.id in vistas:
                continue
            vistas.add(asig.id)
            ficha = asig.ficha
            eq_ficha = ficha.equipo.nombre if (ficha and ficha.equipo) else 'Sin equipo'
            amb_ef = asig.ambiente_efectivo
            resultado.append((
                eq_inst,
                inst.nombre,
                ficha.codigo if ficha else '',
                ficha.nombre_programa if ficha else '',
                eq_ficha,
                asig.etiqueta_competencia,
                'Sí' if asig.es_apoyo_transversal else 'No',
                amb_ef.etiqueta_completa if amb_ef else 'Sin asignar',
                asig.jornada_etiqueta,
                asig.dias_etiqueta,
                asig.fecha_inicio.strftime('%d/%m/%Y'),
                asig.fecha_fin.strftime('%d/%m/%Y'),
                asig.observacion or '',
            ))
    return resultado


def _filas_ocupacion(grupos: list[dict[str, Any]]) -> list[tuple[Any, ...]]:
    resultado: list[tuple[Any, ...]] = []
    for grupo in grupos:
        for fila in grupo.get('filas', []):
            pct = f"{fila['porcentaje']}%" if fila['porcentaje'] is not None else 'Sin datos'
            balance = fila.get('balance_horas') or {}
            inst = fila['instructor']
            meta_txt = (
                f"{balance.get('horas_minimo_texto', '—')} a {balance.get('horas_maximo_texto', '—')}"
                if balance.get('tipo_vinculacion') == 'planta'
                else (balance.get('horas_maximo_texto', '—') if balance.get('tipo_vinculacion') == 'contratista' else 'Sin definir')
            )
            resultado.append((
                grupo['nombre'],
                inst.nombre,
                fila['etiqueta_nivel'],
                fila['dias_programados'],
                fila['dias_laborables'],
                len(fila['dias_libres']),
                pct,
                balance.get('vinculacion_etiqueta') or getattr(inst, 'vinculacion_etiqueta', 'Sin definir'),
                balance.get('horas_programadas_texto', '—'),
                meta_txt,
                balance.get('etiqueta', 'Sin definir'),
                balance.get('norma_corta', '—'),
            ))
    return resultado


def _filas_programas(perspectiva_programas: dict[str, Any]) -> list[tuple[Any, ...]]:
    resultado: list[tuple[Any, ...]] = []
    for prog in perspectiva_programas.get('programas', []):
        for item in prog.get('fichas', []):
            ficha = item['ficha']
            descubiertas = ', '.join(s['etiqueta'] for s in item['semanas_descubiertas']) or 'Ninguna'
            pct = f"{item['cobertura_pct']}%" if item['cobertura_pct'] is not None else 'Sin datos'
            resultado.append((
                prog['programa'],
                prog.get('codigo_programa') or '',
                ficha.codigo,
                item['equipo'].nombre if item.get('equipo') else 'Sin equipo',
                item['dias_cubiertos'],
                item['dias_habiles'],
                descubiertas,
                pct,
            ))
    return resultado


def exportar_programacion_xlsx(
    titulo_rango: str,
    desde: date,
    hasta: date,
    filas: list[dict[str, Any]],
    grupos: list[dict[str, Any]],
    perspectiva_programas: dict[str, Any],
) -> bytes:
    """Genera un archivo Excel con las hojas de asignaciones, ocupación y cobertura."""
    libro = Workbook()
    _hoja(libro, 'Asignaciones', COLUMNAS_ASIGNACIONES, _filas_asignaciones(filas), primera=True)
    _hoja(libro, 'Ocupación por equipo', COLUMNAS_OCUPACION, _filas_ocupacion(grupos))
    _hoja(libro, 'Cobertura por programa', COLUMNAS_PROGRAMAS, _filas_programas(perspectiva_programas))
    libro.properties.title = f'Programación - {titulo_rango} ({desde:%d/%m/%Y} a {hasta:%d/%m/%Y})'
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()
