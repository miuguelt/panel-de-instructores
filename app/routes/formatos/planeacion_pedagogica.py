"""Rutas de generación, edición y exportación de GFPI-F-134 Versión 05."""

from __future__ import annotations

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
from app.routes.formatos.planeacion_form import (
    construir_datos_desde_formulario,
    entero_seguro,
    parsear_fecha_form,
)
from app.services.planeacion_comparador import (
    aplicar_datos_cargada_a_v05,
    cargar_info_planeacion_subida,
    combinar_ediciones_en_regeneracion,
    comparar_cargada_vs_v05,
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

    info_cargada = cargar_info_planeacion_subida(ficha.id)
    comparacion = comparar_cargada_vs_v05(info_cargada, datos)

    return render_template(
        'formatos/planeacion_v05.html',
        ficha=ficha,
        registro=registro,
        datos=datos,
        comparacion=comparacion,
        clasificaciones=CLASIFICACIONES_INFORMACION,
    )


@formatos_bp.route('/fichas/<int:ficha_id>/formatos/planeacion-v05/regenerar', methods=['POST'])
@login_required
def regenerar_planeacion_v05(ficha_id: int):
    """Regenera la propuesta GFPI-F-134 V05 desde PDF + Juicios conservando los parámetros."""
    ficha = _cargar_ficha_autorizada(ficha_id)
    if not ficha:
        abort(404)

    porcentaje_directo = min(max(entero_seguro(request.form.get('porcentaje_directo'), 80), 0), 100)
    incluir_practica = request.form.get('incluir_etapa_practica') in ('1', 'true', 'on', 'si')
    conservar = request.form.get('conservar_ediciones') in ('1', 'true', 'on', 'si')
    clasificacion = request.form.get('clasificacion_informacion') or 'publica'
    if clasificacion not in CLASIFICACIONES_INFORMACION:
        clasificacion = 'publica'

    datos = construir_propuesta_planeacion(
        ficha,
        fecha_elaboracion=parsear_fecha_form(request.form.get('fecha_elaboracion', '')),
        porcentaje_directo=porcentaje_directo,
        incluir_etapa_practica=incluir_practica,
        clasificacion_informacion=clasificacion,
        nombre_proyecto=(request.form.get('nombre_proyecto') or '').strip(),
        codigo_proyecto=(request.form.get('codigo_proyecto') or '').strip(),
        modalidad_override=(request.form.get('modalidad_formacion') or '').strip(),
    )
    vigente = obtener_planeacion_vigente(ficha.id)
    if conservar and vigente is not None:
        datos['filas'] = combinar_ediciones_en_regeneracion(datos['filas'], vigente.filas)

    guardar_planeacion_ficha(ficha, current_user.id, datos)
    db.session.commit()
    flash(
        'Propuesta pedagógica GFPI-F-134 V05 regenerada'
        + (' conservando tus ediciones previas.' if (conservar and vigente is not None) else ' desde cero.'),
        'success',
    )
    return redirect(url_for('formatos.editor_planeacion_v05', ficha_id=ficha.id))


@formatos_bp.route('/fichas/<int:ficha_id>/formatos/planeacion-v05/migrar-cargada', methods=['POST'])
@login_required
def migrar_cargada_planeacion_v05(ficha_id: int):
    """Traslada proyecto, instructores y trimestres de la planeación cargada hacia V05."""
    ficha = _cargar_ficha_autorizada(ficha_id)
    if not ficha:
        abort(404)

    info_cargada = cargar_info_planeacion_subida(ficha.id)
    if not info_cargada:
        flash('No hay ninguna planeación cargada en esta ficha para migrar.', 'warning')
        return redirect(url_for('formatos.editor_planeacion_v05', ficha_id=ficha.id))

    registro = obtener_planeacion_vigente(ficha.id)
    base = serializar_planeacion(registro) if registro is not None else construir_propuesta_planeacion(ficha)
    actualizado, total_rap = aplicar_datos_cargada_a_v05(info_cargada, base)
    guardar_planeacion_ficha(ficha, current_user.id, actualizado)
    db.session.commit()
    flash(
        f'Se migraron los datos del proyecto y {total_rap} resultado(s) emparejados desde la planeación cargada hacia GFPI-F-134 V05.',
        'success',
    )
    return redirect(url_for('formatos.editor_planeacion_v05', ficha_id=ficha.id))


@formatos_bp.route('/fichas/<int:ficha_id>/formatos/planeacion-v05/guardar', methods=['POST'])
@login_required
def guardar_planeacion_v05(ficha_id: int):
    """Guarda el borrador editado y, si se solicita, lo publica en la ficha."""
    ficha = _cargar_ficha_autorizada(ficha_id)
    if not ficha:
        abort(404)

    datos = construir_datos_desde_formulario(ficha)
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
