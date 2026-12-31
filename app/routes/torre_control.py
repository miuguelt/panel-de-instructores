"""Rutas de Torre de Control (4 capas) y vista diaria «Mi jornada hoy»."""

from __future__ import annotations

from flask import Blueprint, render_template
from flask_login import current_user, login_required

from app.services.mi_jornada import construir_mi_jornada
from app.services.permisos import coordinacion_required
from app.services.torre_control import construir_torre_control

torre_control_bp = Blueprint('torre_control', __name__, template_folder='../templates')


@torre_control_bp.route('/coordinacion/torre-control')
@login_required
@coordinacion_required
def torre():
    """Vista panorámica de 4 capas del centro de formación."""
    return render_template('coordinacion/torre_control.html', data=construir_torre_control())


@torre_control_bp.route('/instructor/mi-jornada-hoy')
@login_required
def mi_jornada():
    """Resumen diario de un vistazo para el instructor."""
    return render_template('instructor/mi_jornada.html', jornada=construir_mi_jornada(current_user))
