"""Tablero de inicio unificado (Torre Panorámica v2) para coordinación y subdirección."""

from __future__ import annotations

from flask import Blueprint, render_template, request
from flask_login import current_user, login_required

from app.routes.torre_control import armar_contexto_panoramico
from app.services.coordinacion_tablero import construir_tablero_coordinacion
from app.services.permisos import coordinacion_required
from app.services.torre_control import construir_torre_control

coordinacion_tablero_bp = Blueprint('coordinacion_tablero', __name__, template_folder='../templates')


@coordinacion_tablero_bp.route('/')
@login_required
@coordinacion_required
def inicio():
    """Inicio directivo unificado con operación diaria y pestañas panorámicas."""
    ctx = armar_contexto_panoramico(current_user, request.args, permitir_privados=True)
    tablero = construir_tablero_coordinacion(
        current_user,
        filtros=ctx['filtros'],
        ver_todo=ctx['ver_todo'],
    )
    torre_data = construir_torre_control(
        usuario=current_user,
        filtros=ctx['filtros'],
        ver_todo=ctx['ver_todo'],
    )
    return render_template(
        'coordinacion/tablero.html',
        tablero=tablero,
        torre_data=torre_data,
        **ctx,
    )
