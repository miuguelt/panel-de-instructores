"""Rutas de descarga Excel (.xlsx) para módulos de Fase 3."""

from __future__ import annotations

from flask import Blueprint, request, send_file
from flask_login import login_required

from app import db
from app.models import Ficha
from app.services.fase3_exportaciones import (
    MIMETYPE_XLSX,
    exportar_bitacoras_productiva_xlsx,
    exportar_encuesta_docente_xlsx,
    exportar_epc_xlsx,
    exportar_plan_eni_xlsx,
)
from app.services.permisos import coordinacion_required

fase3_exportaciones_bp = Blueprint('fase3_exportaciones', __name__)


@fase3_exportaciones_bp.route('/coordinacion/plan-eni/exportar.xlsx')
@login_required
@coordinacion_required
def plan_eni_exportar():
    return send_file(
        exportar_plan_eni_xlsx(),
        mimetype=MIMETYPE_XLSX,
        as_attachment=True,
        download_name='plan_eni_gor_f_012.xlsx',
    )


@fase3_exportaciones_bp.route('/coordinacion/epc/exportar.xlsx')
@login_required
@coordinacion_required
def epc_exportar():
    return send_file(
        exportar_epc_xlsx(),
        mimetype=MIMETYPE_XLSX,
        as_attachment=True,
        download_name='control_epc_res_184.xlsx',
    )


@fase3_exportaciones_bp.route('/coordinacion/encuesta-docente/exportar.xlsx')
@login_required
@coordinacion_required
def encuesta_docente_exportar():
    periodo = (request.args.get('periodo') or '').strip() or None
    return send_file(
        exportar_encuesta_docente_xlsx(periodo=periodo),
        mimetype=MIMETYPE_XLSX,
        as_attachment=True,
        download_name='encuesta_docente_anonima.xlsx',
    )


@fase3_exportaciones_bp.route('/instructor/etapa-productiva/<int:ficha_id>/bitacoras/exportar.xlsx')
@login_required
def bitacoras_productiva_exportar(ficha_id: int):
    ficha = db.get_or_404(Ficha, ficha_id)
    return send_file(
        exportar_bitacoras_productiva_xlsx(ficha.id),
        mimetype=MIMETYPE_XLSX,
        as_attachment=True,
        download_name=f'bitacoras_gfpi_f147_{ficha.codigo}.xlsx',
    )
