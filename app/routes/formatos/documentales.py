"""Formatos documentales GD-F-003 y GD-F-004 descargables por ficha.

GD-F-004 genera el inventario documental de la ficha completa; GD-F-003 genera
la hoja de control de un aprendiz o el paquete ZIP con todas las hojas.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from flask import abort, current_app, flash, jsonify, redirect, request, send_file, url_for
from flask_login import login_required

from app import db
from app.models.aprendiz import Aprendiz
from app.routes.formatos import (
    MIMETYPE_XLSX,
    MIMETYPE_ZIP,
    _cargar_ficha_autorizada,
    _plantilla_no_encontrada,
    _respuesta_archivo,
    formatos_bp,
)
from app.services.hoja_control import (
    generar_hoja_control,
    generar_hoja_control_completa,
    nombre_descarga_hoja_control,
    nombre_descarga_paquete,
    obtener_o_generar_paquete_hojas_control,
)
from app.services.inventario_documental import (
    generar_inventario_documental,
    nombre_descarga_inventario,
)


@formatos_bp.route('/fichas/<int:ficha_id>/formatos/inventario/descargar')
@login_required
def descargar_inventario(ficha_id: int):
    """Descarga el inventario documental GD-F-004 diligenciado con la ficha."""
    ficha = _cargar_ficha_autorizada(ficha_id)
    if not ficha:
        abort(404)

    aprendices = Aprendiz.query.filter_by(ficha_id=ficha.id).all()
    try:
        contenido = generar_inventario_documental(ficha, aprendices)
    except FileNotFoundError:
        return _plantilla_no_encontrada(ficha)

    return _respuesta_archivo(
        contenido, nombre_descarga_inventario(ficha), MIMETYPE_XLSX
    )


@formatos_bp.route('/fichas/<int:ficha_id>/formatos/hoja-control/<int:aprendiz_id>/descargar')
@login_required
def descargar_hoja_control(ficha_id: int, aprendiz_id: int):
    """Descarga la hoja de control GD-F-003 del expediente de un aprendiz."""
    ficha = _cargar_ficha_autorizada(ficha_id)
    if not ficha:
        abort(404)

    aprendiz = db.session.get(Aprendiz, aprendiz_id)
    if not aprendiz or aprendiz.ficha_id != ficha.id:
        abort(404)

    con_documentos = request.args.get('con_documentos') == '1'
    try:
        contenido = (
            generar_hoja_control_completa(ficha, aprendiz)
            if con_documentos else generar_hoja_control(ficha, aprendiz)
        )
    except FileNotFoundError:
        return _plantilla_no_encontrada(ficha)

    return _respuesta_archivo(
        contenido, nombre_descarga_hoja_control(aprendiz), MIMETYPE_XLSX
    )


def _es_directorio_escribible(ruta: Path) -> bool:
    """Crea la ruta si no existe y verifica escritura real en disco."""
    try:
        ruta.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=str(ruta), prefix='.probe_', delete=True):
            pass
        return True
    except OSError:
        return False


def _directorio_cache_formatos() -> Path:
    """Resuelve un directorio escribible para cachear los paquetes ZIP generados."""
    candidatos: list[Path] = [Path(current_app.instance_path) / 'cache' / 'formatos']
    upload_folder = current_app.config.get('UPLOAD_FOLDER')
    if upload_folder:
        candidatos.append(Path(upload_folder) / '.cache' / 'formatos')
    candidatos.append(Path(tempfile.gettempdir()) / 'sena_control_cache' / 'formatos')

    for indice, candidato in enumerate(candidatos):
        if _es_directorio_escribible(candidato):
            if indice > 0:
                current_app.logger.warning(
                    'Directorio primario de caché no disponible; usando respaldo: %s',
                    candidato,
                )
            return candidato

    return candidatos[0]


@formatos_bp.route('/fichas/<int:ficha_id>/formatos/hoja-control/paquete/preparar', methods=['POST'])
@login_required
def preparar_paquete_hojas_control(ficha_id: int):
    """Prepara y cachea en disco el paquete ZIP antes de iniciar la descarga."""
    ficha = _cargar_ficha_autorizada(ficha_id)
    if not ficha:
        abort(404)

    aprendices = Aprendiz.query.filter_by(ficha_id=ficha.id).all()
    if not aprendices:
        return jsonify({
            'ok': False,
            'error': 'La ficha no tiene aprendices: no hay hojas de control para generar.',
        }), 400

    try:
        _, desde_cache = obtener_o_generar_paquete_hojas_control(
            ficha, aprendices, _directorio_cache_formatos()
        )
    except FileNotFoundError:
        current_app.logger.exception(
            'No se encontró la plantilla del formato documental para la ficha %s.', ficha.id
        )
        return jsonify({
            'ok': False,
            'error': 'No se encontró la plantilla del formato. Contacta al administrador.',
        }), 404
    except Exception:
        current_app.logger.exception(
            'Error al generar el paquete ZIP de hojas de control para la ficha %s.',
            ficha.id,
        )
        return jsonify({
            'ok': False,
            'error': (
                'No fue posible generar el paquete ZIP en este momento. '
                'Intenta de nuevo o descarga las hojas individuales.'
            ),
        }), 500

    return jsonify({
        'ok': True,
        'desde_cache': desde_cache,
        'url_descarga': url_for('formatos.descargar_paquete_hojas_control', ficha_id=ficha.id),
    })


@formatos_bp.route('/fichas/<int:ficha_id>/formatos/hoja-control/paquete/descargar')
@login_required
def descargar_paquete_hojas_control(ficha_id: int):
    """Descarga en un ZIP la hoja de control GD-F-003 de cada aprendiz de la ficha."""
    ficha = _cargar_ficha_autorizada(ficha_id)
    if not ficha:
        abort(404)

    aprendices = Aprendiz.query.filter_by(ficha_id=ficha.id).all()
    if not aprendices:
        flash('La ficha no tiene aprendices: no hay hojas de control para generar.', 'error')
        return redirect(url_for('formatos.ficha_formatos', ficha_id=ficha.id))

    try:
        ruta_zip, _ = obtener_o_generar_paquete_hojas_control(
            ficha, aprendices, _directorio_cache_formatos()
        )
    except FileNotFoundError:
        return _plantilla_no_encontrada(ficha)

    return send_file(
        ruta_zip,
        as_attachment=True,
        download_name=nombre_descarga_paquete(ficha),
        mimetype=MIMETYPE_ZIP,
        conditional=True,
    )
