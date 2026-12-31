"""Persistencia, clonación y publicación de GFPI-F-134 V05 en la ficha."""

from __future__ import annotations
from app.helpers import fecha_hoy_colombia

import io
import re
from datetime import date, datetime
from pathlib import Path

from flask import current_app
from sqlalchemy import func
from werkzeug.datastructures import FileStorage
from werkzeug.utils import secure_filename

from app import db
from app.models.archivo_ficha import TIPO_PLANEACION
from app.models.planeacion_pedagogica import (
    ESTADO_PLANEACION_BORRADOR,
    ESTADO_PLANEACION_PUBLICADA,
    PlaneacionPedagogica,
    REGIONAL_CENTRO_DEFECTO,
)
from app.services.planeacion import parsear_planeacion
from app.services.planeacion_xlsx import generar_excel_gfpi_f_134_v05
from app.services.resultados_persistidos import (
    guardar_contenido_documento,
    invalidar_resultados_ficha,
)
from app.services.versiones_archivos import actualizar_estado, crear_version


def obtener_planeacion_vigente(ficha_id: int) -> PlaneacionPedagogica | None:
    """Devuelve el borrador o versión vigente más reciente de la ficha."""
    return (
        PlaneacionPedagogica.query
        .filter_by(ficha_id=ficha_id, es_vigente=True)
        .order_by(PlaneacionPedagogica.version.desc(), PlaneacionPedagogica.id.desc())
        .first()
    )


def serializar_planeacion(registro: PlaneacionPedagogica) -> dict:
    """Convierte el modelo ORM al diccionario estándar de generación/edición."""
    filas = registro.filas
    return {
        'id': registro.id,
        'version': registro.version,
        'estado': registro.estado,
        'encabezado': {
            'clasificacion_informacion': registro.clasificacion_informacion,
            'fecha_elaboracion': registro.fecha_elaboracion.strftime('%Y-%m-%d'),
            'denominacion_programa': registro.denominacion_programa,
            'modalidad_formacion': registro.modalidad_formacion,
            'tipo_formacion': registro.tipo_formacion,
            'codigo_version_programa': registro.codigo_version_programa,
            'codigo_programa_base': registro.codigo_programa_base or '',
            'nombre_proyecto': registro.nombre_proyecto,
            'codigo_proyecto': registro.codigo_proyecto,
            'regional_centro': registro.regional_centro,
            'porcentaje_directo': int(registro.porcentaje_directo or 80),
            'incluir_etapa_practica': bool(registro.incluir_etapa_practica),
        },
        'equipo_curricular': registro.equipo_curricular,
        'filas': filas,
        'estado_fuentes': {
            'total_competencias': len({f.get('competencia', '') for f in filas if f.get('competencia')}),
            'total_raps': len(filas),
            'horas_directas': sum(int(f.get('horas_directas') or 0) for f in filas),
            'horas_independientes': sum(int(f.get('horas_independientes') or 0) for f in filas),
        },
    }


def _parsear_fecha(valor) -> date:
    if isinstance(valor, date) and not isinstance(valor, datetime):
        return valor
    texto = str(valor or '').strip()
    for fmt in ('%Y-%m-%d', '%d/%m/%Y'):
        try:
            return datetime.strptime(texto, fmt).date()
        except ValueError:
            continue
    return fecha_hoy_colombia()


def guardar_planeacion_ficha(
    ficha,
    instructor_id: int,
    datos: dict,
    *,
    crear_nueva_version: bool = False,
) -> PlaneacionPedagogica:
    """Guarda o actualiza el borrador vigente de planeación pedagógica V05."""
    encabezado = datos.get('encabezado') or {}
    equipo = datos.get('equipo_curricular') or []
    filas = datos.get('filas') or []

    vigente = obtener_planeacion_vigente(ficha.id)
    if vigente is None or crear_nueva_version:
        siguiente_ver = (
            db.session.query(func.max(PlaneacionPedagogica.version))
            .filter_by(ficha_id=ficha.id)
            .scalar()
            or 0
        ) + 1
        if vigente is not None:
            vigente.es_vigente = False
        registro = PlaneacionPedagogica(
            ficha_id=ficha.id,
            creado_por_id=instructor_id,
            actualizado_por_id=instructor_id,
            version=int(siguiente_ver),
            es_vigente=True,
            estado=ESTADO_PLANEACION_BORRADOR,
            fecha_elaboracion=fecha_hoy_colombia(),
        )
        db.session.add(registro)
    else:
        registro = vigente
        registro.actualizado_por_id = instructor_id

    registro.clasificacion_informacion = encabezado.get('clasificacion_informacion') or 'publica'
    registro.fecha_elaboracion = _parsear_fecha(encabezado.get('fecha_elaboracion'))
    registro.denominacion_programa = str(encabezado.get('denominacion_programa') or '')[:250]
    registro.modalidad_formacion = str(encabezado.get('modalidad_formacion') or 'Presencial')[:60]
    registro.tipo_formacion = str(encabezado.get('tipo_formacion') or 'Titulada')[:40]
    registro.codigo_version_programa = str(encabezado.get('codigo_version_programa') or '')[:60]
    registro.codigo_programa_base = str(encabezado.get('codigo_programa_base') or '')[:30] or None
    registro.nombre_proyecto = str(encabezado.get('nombre_proyecto') or '')
    registro.codigo_proyecto = str(encabezado.get('codigo_proyecto') or '')[:60]
    registro.regional_centro = str(encabezado.get('regional_centro') or REGIONAL_CENTRO_DEFECTO)[:250]
    registro.porcentaje_directo = min(max(int(encabezado.get('porcentaje_directo') or 80), 0), 100)
    registro.incluir_etapa_practica = bool(encabezado.get('incluir_etapa_practica', True))
    registro.equipo_curricular_json = equipo
    registro.filas_json = filas
    db.session.flush()
    return registro


def nombre_descarga_planeacion_v05(ficha, registro: PlaneacionPedagogica | None = None) -> str:
    codigo = re.sub(r'[^A-Za-z0-9_-]+', '_', str(ficha.codigo or ficha.id)).strip('_')
    ver = f'_v{registro.version}' if registro else ''
    return f'GFPI-F-134_V05_Planeacion_Ficha_{codigo}{ver}.xlsx'


def publicar_planeacion_en_ficha(ficha, registro: PlaneacionPedagogica, instructor_id: int):
    """Genera el .xlsx V05 oficial y lo registra como la planeación vigente de la ficha."""
    datos = serializar_planeacion(registro)
    contenido_bytes = generar_excel_gfpi_f_134_v05(datos)
    nombre = secure_filename(nombre_descarga_planeacion_v05(ficha, registro))
    archivo = FileStorage(
        stream=io.BytesIO(contenido_bytes),
        filename=nombre,
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )
    version = crear_version(
        archivo,
        ficha.id,
        instructor_id,
        TIPO_PLANEACION,
        permitir_existente=True,
    )
    ruta = Path(current_app.config['UPLOAD_FOLDER']) / version.ruta_archivo
    contenido_parseado = parsear_planeacion(ruta)
    guardar_contenido_documento(version, contenido_parseado, parser_version='planeacion-v1')
    actualizar_estado(
        version,
        'procesado',
        detalle='Generada en el panel con formato oficial GFPI-F-134 Versión 05.',
        metadata=contenido_parseado['metadata'],
    )
    registro.estado = ESTADO_PLANEACION_PUBLICADA
    registro.version_archivo_publicada_id = version.id
    invalidar_resultados_ficha(ficha.id)
    db.session.flush()
    return version
