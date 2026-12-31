"""Rutas del portal del aprendiz para consultar y radicar solicitudes de novedad."""

from __future__ import annotations

from flask import Blueprint, flash, redirect, render_template, request, url_for

from app import db
from app.models.ficha import Ficha
from app.models.novedades import CAUSAS_APLAZAMIENTO, TIPOS_NOVEDAD
from app.services.permisos import aprendiz_de_sesion
from app.services.novedades import ErrorNovedad
from app.services.novedades_aprendiz_portal import (
    listar_novedades_aprendiz,
    radicar_novedad_por_aprendiz,
)

aprendiz_novedades_bp = Blueprint('aprendiz_novedades', __name__)


@aprendiz_novedades_bp.route('/<int:ficha_id>/novedades', methods=['GET', 'POST'])
def mis_novedades(ficha_id: int):
    ficha = db.session.get(Ficha, ficha_id)
    if not ficha:
        flash('Ficha no encontrada.', 'error')
        return redirect(url_for('aprendiz.vista_aprendiz', ficha_id=ficha_id))
    aprendiz = aprendiz_de_sesion(ficha_id)
    if not aprendiz:
        flash('Inicia sesión con tu documento y PIN para gestionar tus novedades.', 'error')
        return redirect(url_for('aprendiz.vista_aprendiz', ficha_id=ficha_id))

    if request.method == 'POST':
        try:
            radicar_novedad_por_aprendiz(aprendiz, ficha, request.form.to_dict())
            flash('Tu solicitud quedó radicada. Tu instructor la revisará pronto.', 'success')
            return redirect(url_for('aprendiz_novedades.mis_novedades', ficha_id=ficha_id))
        except ErrorNovedad as exc:
            db.session.rollback()
            flash(str(exc), 'error')

    novedades = listar_novedades_aprendiz(ficha_id, aprendiz.id)
    return render_template(
        'aprendiz/novedades.html',
        ficha=ficha,
        aprendiz=aprendiz,
        novedades=novedades,
        tipos=TIPOS_NOVEDAD,
        causas=CAUSAS_APLAZAMIENTO,
    )
