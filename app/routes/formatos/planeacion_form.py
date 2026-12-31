"""Lectura y saneamiento de formularios del editor GFPI-F-134 Versión 05."""

from __future__ import annotations
from app.helpers import fecha_hoy_colombia

import json
from datetime import date, datetime

from flask import request

from app.models.planeacion_pedagogica import CLASIFICACIONES_INFORMACION


def parsear_fecha_form(valor: str) -> date:
    """Convierte la fecha del formulario web en ``date``."""
    texto = str(valor or '').strip()
    for fmt in ('%Y-%m-%d', '%d/%m/%Y'):
        try:
            return datetime.strptime(texto, fmt).date()
        except ValueError:
            continue
    return fecha_hoy_colombia()


def entero_seguro(valor, defecto: int = 0) -> int:
    """Convierte un valor de formulario a entero no negativo."""
    try:
        return max(int(float(str(valor or defecto).replace(',', '.'))), 0)
    except (TypeError, ValueError):
        return defecto


def leer_json_lista(campo: str) -> list[dict]:
    """Deserializa una lista de diccionarios enviada en campo oculto."""
    crudo = request.form.get(campo) or '[]'
    try:
        parsed = json.loads(crudo)
        return [item for item in parsed if isinstance(item, dict)] if isinstance(parsed, list) else []
    except (ValueError, TypeError):
        return []


def construir_datos_desde_formulario(ficha) -> dict:
    """Construye el diccionario completo GFPI-F-134 V05 desde ``request.form``."""
    porcentaje_directo = min(max(entero_seguro(request.form.get('porcentaje_directo'), 80), 0), 100)
    incluir_practica = request.form.get('incluir_etapa_practica') in ('1', 'true', 'on', 'si')
    clasificacion = request.form.get('clasificacion_informacion') or 'publica'
    if clasificacion not in CLASIFICACIONES_INFORMACION:
        clasificacion = 'publica'

    encabezado = {
        'clasificacion_informacion': clasificacion,
        'fecha_elaboracion': parsear_fecha_form(request.form.get('fecha_elaboracion', '')).strftime('%Y-%m-%d'),
        'denominacion_programa': (request.form.get('denominacion_programa') or ficha.nombre_programa or '').strip(),
        'modalidad_formacion': (request.form.get('modalidad_formacion') or 'Presencial').strip(),
        'tipo_formacion': (request.form.get('tipo_formacion') or 'Titulada').strip(),
        'codigo_version_programa': (request.form.get('codigo_version_programa') or '').strip(),
        'codigo_programa_base': (request.form.get('codigo_programa_base') or ficha.codigo_programa or '').strip(),
        'nombre_proyecto': (request.form.get('nombre_proyecto') or '').strip(),
        'codigo_proyecto': (request.form.get('codigo_proyecto') or '').strip(),
        'regional_centro': (request.form.get('regional_centro') or '').strip(),
        'porcentaje_directo': porcentaje_directo,
        'incluir_etapa_practica': incluir_practica,
    }

    equipo = []
    for item in leer_json_lista('equipo_curricular_json'):
        nombre = str(item.get('nombre') or '').strip()
        centro = str(item.get('regional_centro') or encabezado['regional_centro']).strip()
        if nombre or centro:
            equipo.append({'nombre': nombre, 'regional_centro': centro})

    filas = []
    for item in leer_json_lista('filas_json'):
        filas.append({
            'fase': str(item.get('fase') or '').strip(),
            'actividad_proyecto': str(item.get('actividad_proyecto') or '').strip(),
            'competencia': str(item.get('competencia') or '').strip(),
            'competencia_codigo': str(item.get('competencia_codigo') or '').strip(),
            'competencia_tipo': str(item.get('competencia_tipo') or 'tecnica').strip(),
            'resultado_aprendizaje': str(item.get('resultado_aprendizaje') or '').strip(),
            'rap_numero': str(item.get('rap_numero') or '').strip(),
            'saberes_conceptos': str(item.get('saberes_conceptos') or '').strip(),
            'saberes_proceso': str(item.get('saberes_proceso') or '').strip(),
            'criterios_evaluacion': str(item.get('criterios_evaluacion') or '').strip(),
            'actividad_aprendizaje': str(item.get('actividad_aprendizaje') or '').strip(),
            'horas_directas': entero_seguro(item.get('horas_directas'), 0),
            'horas_independientes': entero_seguro(item.get('horas_independientes'), 0),
            'evidencia': str(item.get('evidencia') or '').strip(),
            'estrategias_didacticas': str(item.get('estrategias_didacticas') or '').strip(),
            'ambiente': str(item.get('ambiente') or '').strip(),
            'materiales': str(item.get('materiales') or '').strip(),
            'instructores_responsables': str(item.get('instructores_responsables') or '').strip(),
            'observaciones': str(item.get('observaciones') or '').strip(),
            'trimestre_mes': str(item.get('trimestre_mes') or '').strip(),
            'trimestre_sugerido': str(item.get('trimestre_sugerido') or '').strip(),
            'es_etapa_practica': bool(item.get('es_etapa_practica', False)),
        })

    return {'encabezado': encabezado, 'equipo_curricular': equipo, 'filas': filas}
