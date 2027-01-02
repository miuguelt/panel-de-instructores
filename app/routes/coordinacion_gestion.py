"""Rutas de gestión directiva (Fase 2): desempeño docente, recordatorios en lote y novedades."""

from __future__ import annotations

import io
from flask import Blueprint, abort, flash, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required

from app.helpers import fecha_hoy_colombia
from app.models.instructor import Instructor
from app.services.coordinacion_acciones import (
    decidir_novedad_coordinacion,
    enviar_recordatorios_masivos,
    listar_novedades_pendientes_alcance,
)
from app.services.desempeno_docente import (
    construir_autodiagnostico_instructor,
    construir_reporte_docente_integral,
    exportar_reporte_docente_xlsx,
)
from app.services.novedades import ErrorNovedad
from app.services.permisos import alcance_coordinador, coordinacion_required, fichas_en_alcance

coordinacion_gestion_bp = Blueprint('coordinacion_gestion', __name__, template_folder='../templates')

MIMETYPE_XLSX = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'


@coordinacion_gestion_bp.route('/coordinacion/desempeno-docente/exportar.xlsx')
@login_required
@coordinacion_required
def exportar_docentes():
    """Descarga Excel del cumplimiento docente integral Planta + OPS."""
    hoy = fecha_hoy_colombia()
    anio = request.args.get('anio', type=int) or hoy.year
    mes = request.args.get('mes', type=int) or hoy.month
    alcance = alcance_coordinador(current_user)
    if alcance['restringido'] and not request.args.get('ver_todo') == '1':
        eq_ids = alcance['equipos_ids']
        instructores = (
            Instructor.query.filter(Instructor.activo.is_(True), Instructor.equipo_id.in_(eq_ids))
            .order_by(Instructor.nombre.asc()).all()
            if eq_ids else []
        )
    else:
        instructores = None
    reporte = construir_reporte_docente_integral(anio, mes, instructores=instructores, hoy=hoy)
    data = exportar_reporte_docente_xlsx(reporte)
    return send_file(
        io.BytesIO(data),
        as_attachment=True,
        mimetype=MIMETYPE_XLSX,
        download_name=f'Desempeno_docente_{reporte["anio"]}_{reporte["mes"]:02d}.xlsx',
    )


@coordinacion_gestion_bp.route('/instructor/mi-desempeno')
@login_required
def mi_desempeno():
    """Autodiagnóstico propio del instructor sin comparativa con pares."""
    hoy = fecha_hoy_colombia()
    anio = request.args.get('anio', type=int) or hoy.year
    mes = request.args.get('mes', type=int) or hoy.month
    diagnostico = construir_autodiagnostico_instructor(current_user, anio=anio, mes=mes, hoy=hoy)
    return render_template('instructor/mi_desempeno.html', diag=diagnostico)


@coordinacion_gestion_bp.route('/coordinacion/acciones/recordar-lote', methods=['POST'])
@login_required
@coordinacion_required
def recordar_lote():
    """Dispara recordatorios masivos idempotentes sobre las fichas en alcance."""
    if request.form.get('ver_todo') == '1' and alcance_coordinador(current_user)['restringido']:
        abort(403)
    tipo = (request.form.get('tipo') or '').strip()
    destino = request.form.get('volver') or url_for('coordinacion_tablero.inicio')
    try:
        res = enviar_recordatorios_masivos(current_user, tipo, fichas=fichas_en_alcance(current_user))
        flash(
            f"Recordatorios procesados ({res['fichas']} ficha(s), {res['notificados']} aviso(s) enviado(s)).",
            'success',
        )
    except ValueError as exc:
        flash(str(exc), 'error')
    return redirect(destino)


@coordinacion_gestion_bp.route('/coordinacion/novedades')
@login_required
@coordinacion_required
def bandeja_novedades():
    """Bandeja centralizada de novedades académicas solicitadas por aprendices."""
    estado = (request.args.get('estado') or 'solicitada').strip()
    ver_todo = request.args.get('ver_todo') == '1'
    novedades = listar_novedades_pendientes_alcance(current_user, ver_todo=ver_todo, estado=estado)
    return render_template(
        'coordinacion/novedades_bandeja.html',
        novedades=novedades,
        estado_filtro=estado,
        ver_todo=ver_todo,
        alcance=alcance_coordinador(current_user),
    )


@coordinacion_gestion_bp.route('/coordinacion/novedades/<int:novedad_id>/decidir', methods=['POST'])
@login_required
@coordinacion_required
def decidir_novedad(novedad_id: int):
    """Autoriza o niega una novedad dentro del alcance del coordinador."""
    nuevo_estado = (request.form.get('estado') or '').strip()
    observacion = request.form.get('observacion') or ''
    acta_comite = request.form.get('acta_comite') or ''
    try:
        decidir_novedad_coordinacion(
            current_user, novedad_id, nuevo_estado,
            observacion=observacion, acta_comite=acta_comite,
        )
        flash('Decisión de novedad registrada y notificada.', 'success')
    except LookupError:
        abort(404)
    except PermissionError:
        abort(403)
    except ErrorNovedad as exc:
        flash(str(exc), 'error')
    return redirect(url_for('coordinacion_gestion.bandeja_novedades'))
