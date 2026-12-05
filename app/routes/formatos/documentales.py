"""Formatos documentales GD-F-003 y GD-F-004 descargables por ficha.

GD-F-004 genera el inventario documental de la ficha completa; GD-F-003 genera
la hoja de control de un aprendiz o el paquete ZIP con todas las hojas.
"""

from __future__ import annotations

from flask import abort, flash, redirect, url_for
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
    generar_paquete_hojas_control,
    nombre_descarga_hoja_control,
    nombre_descarga_paquete,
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

    try:
        contenido = generar_hoja_control(ficha, aprendiz)
    except FileNotFoundError:
        return _plantilla_no_encontrada(ficha)

    return _respuesta_archivo(
        contenido, nombre_descarga_hoja_control(aprendiz), MIMETYPE_XLSX
    )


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
        contenido = generar_paquete_hojas_control(ficha, aprendices)
    except FileNotFoundError:
        return _plantilla_no_encontrada(ficha)

    return _respuesta_archivo(contenido, nombre_descarga_paquete(ficha), MIMETYPE_ZIP)
