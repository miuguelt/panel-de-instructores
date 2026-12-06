"""Comparador y migración entre planeación cargada y propuesta GFPI-F-134 V05."""

from __future__ import annotations

import re
import unicodedata

import openpyxl

from app.models.archivo_ficha import ArchivoFichaVersion, TIPO_PLANEACION
from app.services.archivos import resolver_archivo_subido
from app.services.planeacion import parsear_planeacion
from app.services.versiones_archivos import ultima_version


def _clave(texto: str) -> str:
    norm = unicodedata.normalize('NFKD', str(texto or ''))
    sin_tildes = ''.join(c for c in norm if not unicodedata.combining(c)).lower()
    return re.sub(r'[^a-z0-9]+', ' ', sin_tildes).strip()


def detectar_version_formato_xlsx(ruta) -> str:
    """Detecta si un .xlsx cargado corresponde a GFPI-F-134 V05, V04 u otro."""
    try:
        libro = openpyxl.load_workbook(ruta, read_only=True, data_only=True)
        try:
            hoja = libro['PLANEACION'] if 'PLANEACION' in libro.sheetnames else libro[libro.sheetnames[0]]
            texto = ' '.join(
                str(celda or '')
                for fila in hoja.iter_rows(max_row=6, max_col=18, values_only=True)
                for celda in fila
                if celda is not None
            ).lower()
            if 'versión: 05' in texto or 'version: 05' in texto or 'clasificación de la información' in texto or 'clasificacion de la informacion' in texto:
                return 'V05'
            if 'versión: 04' in texto or 'version: 04' in texto or 'gfpi-f-134' in texto:
                return 'V04'
        finally:
            libro.close()
    except Exception:
        pass
    return 'No identificada'


def cargar_info_planeacion_subida(ficha_id: int) -> dict | None:
    """Lee el contenido parseado y metadatos de la última planeación cargada en la ficha."""
    ver = ultima_version(ficha_id, TIPO_PLANEACION, solo_procesadas=True)
    if not ver:
        return None
    contenido = ver.contenido_extraido_json if isinstance(ver.contenido_extraido_json, dict) else None
    version_formato = 'V05' if (ver.detalle and 'versión 05' in ver.detalle.lower()) else 'V04'
    try:
        raiz, relativa, _ = resolver_archivo_subido(ver.ruta_archivo)
        ruta = raiz / relativa
        if ruta.is_file():
            version_formato = detectar_version_formato_xlsx(ruta)
            if not contenido:
                contenido = parsear_planeacion(ruta)
    except Exception:
        pass
    if not contenido:
        return None
    return {
        'version_archivo': ver,
        'version_formato': version_formato,
        'es_generada_panel': bool(ver.detalle and 'gfpi-f-134 versión 05' in ver.detalle.lower()),
        'contenido': contenido,
    }


def _indice_raps_cargada(unidades: list[dict]) -> dict[str, dict]:
    indice: dict[str, dict] = {}
    for u in unidades or []:
        c_rap = _clave(u.get('rap', ''))
        if c_rap:
            indice[c_rap] = u
    return indice


def _buscar_par_en_cargada(rap_v05: str, indice_cargada: dict[str, dict]) -> dict | None:
    c_rap = _clave(re.sub(r'^\s*\d{1,2}[\s.\-–:]+', '', str(rap_v05 or '')))
    if not c_rap:
        return None
    if c_rap in indice_cargada:
        return indice_cargada[c_rap]
    for clave_c, unidad in indice_cargada.items():
        if len(c_rap) > 12 and (c_rap in clave_c or clave_c in c_rap):
            return unidad
    return None


def comparar_cargada_vs_v05(info_cargada: dict | None, datos_v05: dict) -> dict:
    """Contrasta la planeación cargada con la propuesta GFPI-F-134 V05 y emite recomendaciones."""
    if not info_cargada or not info_cargada.get('contenido'):
        return {'disponible': False, 'recomendaciones': []}

    contenido = info_cargada['contenido']
    meta_c = contenido.get('metadata') or {}
    resumen_c = contenido.get('resumen') or {}
    unidades_c = contenido.get('unidades') or []
    filas_v05 = datos_v05.get('filas') or []

    raps_cargada = len(unidades_c)
    raps_v05 = len(filas_v05)
    horas_c = round(float(resumen_c.get('horas_total') or 0), 1)
    horas_v05 = sum(int(f.get('horas_directas') or 0) + int(f.get('horas_independientes') or 0) for f in filas_v05)
    directas_c = round(float(resumen_c.get('horas_directas') or 0), 1)
    indep_c = round(float(resumen_c.get('horas_independientes') or 0), 1)
    version_fmt = info_cargada.get('version_formato', 'V04')

    indice_c = _indice_raps_cargada(unidades_c)
    faltantes = []
    for f in filas_v05:
        if f.get('es_etapa_practica'):
            continue
        if _buscar_par_en_cargada(f.get('resultado_aprendizaje', ''), indice_c) is None:
            faltantes.append(f'{f.get("competencia", "")} → {f.get("resultado_aprendizaje", "")}')

    sin_trimestre = sum(1 for u in unidades_c if not str(u.get('trimestre') or '').strip())
    recomendaciones: list[dict] = []

    if version_fmt != 'V05':
        recomendaciones.append({
            'tono': 'warning',
            'titulo': f'Archivo cargado en formato {version_fmt}',
            'detalle': 'El archivo vigente en la ficha no cumple con la estructura GFPI-F-134 Versión 05 (sin clasificación GOR-G-015 ni etiquetas actualizadas). Usa «Migrar proyecto desde cargada» y publica la V05.',
        })

    if faltantes:
        muestra = '; '.join(faltantes[:3]) + (f' (+{len(faltantes) - 3} más)' if len(faltantes) > 3 else '')
        recomendaciones.append({
            'tono': 'danger',
            'titulo': f'{len(faltantes)} resultado(s) de aprendizaje del programa no figuran en la planeación cargada',
            'detalle': f'Faltan en el archivo cargado: {muestra}. La propuesta V05 ya los incluye con sus saberes y criterios.',
        })

    diff_horas = round(horas_c - horas_v05, 1)
    if horas_v05 > 0 and abs(diff_horas) > max(horas_v05 * 0.03, 4):
        sentido = 'supera' if diff_horas > 0 else 'está por debajo de'
        recomendaciones.append({
            'tono': 'warning',
            'titulo': f'Desfase horario de {abs(diff_horas):g} h frente al Diseño Curricular',
            'detalle': f'La planeación cargada suma {horas_c:g} h y {sentido} las {horas_v05} h oficiales del PDF. La propuesta V05 cuadra exactamente las horas por competencia.',
        })

    if horas_c > 0 and indep_c == 0:
        recomendaciones.append({
            'tono': 'info',
            'titulo': 'Sin horas de trabajo independiente en la planeación cargada',
            'detalle': f'Todas las {directas_c:g} h figuran como trabajo directo. La V05 sugiere un reparto equilibrado (80 % directo / 20 % independiente).',
        })

    if unidades_c and sin_trimestre == len(unidades_c):
        recomendaciones.append({
            'tono': 'info',
            'titulo': 'La planeación cargada no especifica trimestre planeado',
            'detalle': 'El panel está estimando los trimestres por orden. La nueva V05 incluye la columna externa R con Trimestre y Mes calendario exacto.',
        })

    if not recomendaciones:
        recomendaciones.append({
            'tono': 'success',
            'titulo': 'La planeación cargada y la propuesta V05 están alineadas',
            'detalle': 'Las competencias, resultados de aprendizaje y horas coinciden con el Diseño Curricular oficial.',
        })

    return {
        'disponible': True,
        'version_formato': version_fmt,
        'es_generada_panel': info_cargada.get('es_generada_panel', False),
        'nombre_archivo': info_cargada['version_archivo'].nombre_archivo,
        'nombre_proyecto_cargado': meta_c.get('nombre_proyecto') or '',
        'codigo_proyecto_cargado': meta_c.get('codigo_proyecto') or '',
        'raps_cargada': raps_cargada,
        'raps_v05': raps_v05,
        'horas_cargada': horas_c,
        'horas_v05': horas_v05,
        'faltantes_count': len(faltantes),
        'recomendaciones': recomendaciones,
    }


def aplicar_datos_cargada_a_v05(info_cargada: dict | None, datos_v05: dict) -> tuple[dict, int]:
    """Traslada proyecto, instructores y trimestres de la planeación cargada al borrador V05."""
    if not info_cargada or not info_cargada.get('contenido'):
        return datos_v05, 0
    contenido = info_cargada['contenido']
    meta_c = contenido.get('metadata') or {}
    enc = dict(datos_v05.get('encabezado') or {})
    if meta_c.get('nombre_proyecto'):
        enc['nombre_proyecto'] = meta_c['nombre_proyecto']
    if meta_c.get('codigo_proyecto'):
        enc['codigo_proyecto'] = meta_c['codigo_proyecto']
    if meta_c.get('modalidad_formacion'):
        enc['modalidad_formacion'] = meta_c['modalidad_formacion']

    indice_c = _indice_raps_cargada(contenido.get('unidades') or [])
    actualizadas = 0
    filas_nuevas = []
    for f in datos_v05.get('filas') or []:
        copia = dict(f)
        par = _buscar_par_en_cargada(copia.get('resultado_aprendizaje', ''), indice_c)
        if par:
            if par.get('instructores'):
                copia['instructores_responsables'] = ', '.join(par['instructores'])
            if par.get('trimestre') and not str(copia.get('trimestre_mes') or '').strip():
                copia['trimestre_mes'] = par['trimestre']
                copia['trimestre_sugerido'] = par['trimestre']
            actualizadas += 1
        filas_nuevas.append(copia)

    return {**datos_v05, 'encabezado': enc, 'filas': filas_nuevas}, actualizadas


def combinar_ediciones_en_regeneracion(filas_nuevas: list[dict], filas_previas: list[dict]) -> list[dict]:
    """Conserva textos, horas y trimestre editados manualmente cuando coincide el RAP."""
    por_clave = {
        _clave(re.sub(r'^\s*\d{1,2}[\s.\-–:]+', '', str(f.get('resultado_aprendizaje') or ''))): f
        for f in (filas_previas or [])
        if f.get('resultado_aprendizaje')
    }
    campos_editables = (
        'fase', 'actividad_proyecto', 'actividad_aprendizaje', 'horas_directas',
        'horas_independientes', 'evidencia', 'estrategias_didacticas',
        'ambiente', 'materiales', 'instructores_responsables', 'observaciones', 'trimestre_mes',
    )
    resultado = []
    for f in filas_nuevas:
        clave = _clave(re.sub(r'^\s*\d{1,2}[\s.\-–:]+', '', str(f.get('resultado_aprendizaje') or '')))
        previa = por_clave.get(clave)
        if previa:
            combinada = dict(f)
            for campo in campos_editables:
                val = previa.get(campo)
                if val not in (None, ''):
                    combinada[campo] = val
            resultado.append(combinada)
        else:
            resultado.append(f)
    return resultado
