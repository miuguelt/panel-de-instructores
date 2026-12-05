"""Rutas de generación, edición y exportación de GFPI-F-134 Versión 05."""

from __future__ import annotations

import json
from datetime import date, datetime

from flask import abort, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app import db
from app.models.planeacion_pedagogica import CLASIFICACIONES_INFORMACION
from app.routes.formatos import (
    MIMETYPE_XLSX,
    _cargar_ficha_autorizada,
    _respuesta_archivo,
    formatos_bp,
)
from app.services.planeacion_fuentes import recopilar_fuentes_ficha
from app.services.planeacion_propuesta import construir_propuesta_planeacion
from app.services.planeacion_publicacion import (
    guardar_planeacion_ficha,
    nombre_descarga_planeacion_v05,
    obtener_planeacion_vigente,
    publicar_planeacion_en_ficha,
    serializar_planeacion,
)
from app.services.planeacion_xlsx import generar_excel_gfpi_f_134_v05


def _parsear_fecha_form(valor: str) -> date:
    texto = str(valor or '').strip()
    for fmt in ('%Y-%m-%d', '%d/%m/%Y'):
        try:
            return datetime.strptime(texto, fmt).date()
        except ValueError:
            continue
    return date.today()


def _entero_seguro(valor, defecto: int = 0) -> int:
    try:
        return max(int(float(str(valor or defecto).replace(',', '.'))), 0)
    except (TypeError, ValueError):
        return defecto


def _leer_json_lista(campo: str) -> list[dict]:
    crudo = request.form.get(campo) or '[]'
    try:
        parsed = json.loads(crudo)
        return [item for item in parsed if isinstance(item, dict)] if isinstance(parsed, list) else []
    except (ValueError, TypeError):
        return []


def _construir_datos_desde_formulario(ficha) -> dict:
    porcentaje_directo = min(max(_entero_seguro(request.form.get('porcentaje_directo'), 80), 0), 100)
    incluir_practica = request.form.get('incluir_etapa_practica') in ('1', 'true', 'on', 'si')
    clasificacion = request.form.get('clasificacion_informacion') or 'publica'
    if clasificacion not in CLASIFICACIONES_INFORMACION:
        clasificacion = 'publica'

    encabezado = {
        'clasificacion_informacion': clasificacion,
        'fecha_elaboracion': _parsear_fecha_form(request.form.get('fecha_elaboracion', '')).strftime('%Y-%m-%d'),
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
    for item in _leer_json_lista('equipo_curricular_json'):
        nombre = str(item.get('nombre') or '').strip()
        centro = str(item.get('regional_centro') or encabezado['regional_centro']).strip()
        if nombre or centro:
            equipo.append({'nombre': nombre, 'regional_centro': centro})

    filas = []
    for item in _leer_json_lista('filas_json'):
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
            'horas_directas': _entero_seguro(item.get('horas_directas'), 0),
            'horas_independientes': _entero_seguro(item.get('horas_independientes'), 0),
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

    return {
        'encabezado': encabezado,
        'equipo_curricular': equipo,
        'filas': filas,
    }


@formatos_bp.route('/fichas/<int:ficha_id>/formatos/planeacion-v05', methods=['GET'])
@login_required
def editor_planeacion_v05(ficha_id: int):
    """Muestra el editor híbrido del formato oficial GFPI-F-134 Versión 05."""
    ficha = _cargar_ficha_autorizada(ficha_id)
    if not ficha:
        abort(404)

    registro = obtener_planeacion_vigente(ficha.id)
    fuentes = recopilar_fuentes_ficha(ficha)
    if registro is not None:
        datos = serializar_planeacion(registro)
        datos['estado_fuentes'].update({
            'tiene_programa_pdf': fuentes['programa'] is not None,
            'tiene_reporte_juicios': fuentes['version_reporte'] is not None,
            'tiene_plantilla_hermana': fuentes.get('plantilla_reutilizable') is not None,
        })
    else:
        datos = construir_propuesta_planeacion(ficha)

    return render_template(
        'formatos/planeacion_v05.html',
        ficha=ficha,
        registro=registro,
        datos=datos,
        clasificaciones=CLASIFICACIONES_INFORMACION,
    )


@formatos_bp.route('/fichas/<int:ficha_id>/formatos/planeacion-v05/regenerar', methods=['POST'])
@login_required
def regenerar_planeacion_v05(ficha_id: int):
    """Regenera la propuesta GFPI-F-134 V05 desde PDF + Juicios conservando los parámetros."""
    ficha = _cargar_ficha_autorizada(ficha_id)
    if not ficha:
        abort(404)

    porcentaje_directo = min(max(_entero_seguro(request.form.get('porcentaje_directo'), 80), 0), 100)
    incluir_practica = request.form.get('incluir_etapa_practica') in ('1', 'true', 'on', 'si')
    clasificacion = request.form.get('clasificacion_informacion') or 'publica'
    if clasificacion not in CLASIFICACIONES_INFORMACION:
        clasificacion = 'publica'

    datos = construir_propuesta_planeacion(
        ficha,
        fecha_elaboracion=_parsear_fecha_form(request.form.get('fecha_elaboracion', '')),
        porcentaje_directo=porcentaje_directo,
        incluir_etapa_practica=incluir_practica,
        clasificacion_informacion=clasificacion,
        nombre_proyecto=(request.form.get('nombre_proyecto') or '').strip(),
        codigo_proyecto=(request.form.get('codigo_proyecto') or '').strip(),
        modalidad_override=(request.form.get('modalidad_formacion') or '').strip(),
    )
    guardar_planeacion_ficha(ficha, current_user.id, datos)
    db.session.commit()
    flash('Propuesta pedagógica GFPI-F-134 V05 regenerada a partir de las fuentes de la ficha.', 'success')
    return redirect(url_for('formatos.editor_planeacion_v05', ficha_id=ficha.id))


@formatos_bp.route('/fichas/<int:ficha_id>/formatos/planeacion-v05/guardar', methods=['POST'])
@login_required
def guardar_planeacion_v05(ficha_id: int):
    """Guarda el borrador editado y, si se solicita, lo publica en la ficha."""
    ficha = _cargar_ficha_autorizada(ficha_id)
    if not ficha:
        abort(404)

    datos = _construir_datos_desde_formulario(ficha)
    accion = (request.form.get('accion') or 'guardar').strip()
    crear_nueva = accion == 'nueva_version'
    registro = guardar_planeacion_ficha(
        ficha,
        current_user.id,
        datos,
        crear_nueva_version=crear_nueva,
    )

    if accion == 'publicar':
        try:
            version_archivo = publicar_planeacion_en_ficha(ficha, registro, current_user.id)
            db.session.commit()
            flash(
                f'Planeación GFPI-F-134 V05 guardada y publicada como versión {version_archivo.version} en el módulo de Planeación.',
                'success',
            )
        except Exception:
            db.session.rollback()
            current_app.logger.exception('Error al publicar GFPI-F-134 V05 en la ficha %s', ficha.id)
            flash('No fue posible publicar la planeación en la ficha. Revisa los datos e intenta nuevamente.', 'error')
    else:
        db.session.commit()
        etiqueta = 'Nueva versión creada y guardada.' if crear_nueva else 'Borrador de GFPI-F-134 V05 guardado.'
        flash(etiqueta, 'success')

    return redirect(url_for('formatos.editor_planeacion_v05', ficha_id=ficha.id))


@formatos_bp.route('/fichas/<int:ficha_id>/formatos/planeacion-v05/descargar', methods=['GET'])
@login_required
def descargar_planeacion_v05(ficha_id: int):
    """Genera y descarga el libro Excel oficial GFPI-F-134 Versión 05."""
    ficha = _cargar_ficha_autorizada(ficha_id)
    if not ficha:
        abort(404)

    registro = obtener_planeacion_vigente(ficha.id)
    datos = serializar_planeacion(registro) if registro is not None else construir_propuesta_planeacion(ficha)
    contenido = generar_excel_gfpi_f_134_v05(datos)
    return _respuesta_archivo(
        contenido,
        nombre_descarga_planeacion_v05(ficha, registro),
        MIMETYPE_XLSX,
    )
