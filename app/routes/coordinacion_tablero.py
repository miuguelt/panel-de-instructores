"""Tablero de inicio para coordinación académica y administración."""

from __future__ import annotations

from flask import Blueprint, render_template
from flask_login import current_user, login_required

from app.services.coordinacion_tablero import construir_tablero_coordinacion
from app.services.permisos import coordinacion_required

coordinacion_tablero_bp = Blueprint('coordinacion_tablero', __name__, template_folder='../templates')


@coordinacion_tablero_bp.route('/')
@login_required
@coordinacion_required
def inicio():
    """Vista resumen con prioridades de programación, equipos, comité y fichas por certificar."""
    tablero = construir_tablero_coordinacion(current_user)
    return render_template('coordinacion/tablero.html', tablero=tablero)
