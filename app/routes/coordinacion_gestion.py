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


@coordinacion_gestion_bp.route('/coordinacion/metas', methods=['POST'])
@login_required
@coordinacion_required
def guardar_meta():
    """Crea o actualiza una meta institucional del centro."""
    from app.services.centro_historicos import guardar_meta_centro

    if not getattr(current_user, 'puede_autorizar_excepciones_horas', False) and alcance_coordinador(current_user)['restringido']:
        abort(403)
    hoy = fecha_hoy_colombia()
    try:
        vigencia = int(request.form.get('vigencia') or hoy.year)
        trimestre = int(request.form.get('trimestre') or 0)
        valor_meta = float((request.form.get('valor_meta') or '0').replace(',', '.'))
        eq_raw = (request.form.get('equipo_id') or '').strip()
        guardar_meta_centro(
            vigencia=vigencia,
            indicador=(request.form.get('indicador') or '').strip(),
            valor_meta=valor_meta,
            trimestre=trimestre,
            estrategia=(request.form.get('estrategia') or 'todas').strip(),
            equipo_id=int(eq_raw) if eq_raw.isdigit() else None,
            sede=(request.form.get('sede') or '').strip() or None,
            observacion=request.form.get('observacion') or '',
            actor_id=current_user.id,
        )
        flash('Meta institucional guardada.', 'success')
    except (TypeError, ValueError) as exc:
        flash(str(exc), 'error')
    return redirect(url_for('coordinacion_tablero.inicio', tab='metas'))


@coordinacion_gestion_bp.route('/coordinacion/instantaneas/capturar', methods=['POST'])
@login_required
@coordinacion_required
def capturar_instantanea():
    """Captura bajo demanda una instantánea histórica del centro."""
    from app.services.centro_historicos import capturar_instantanea_centro

    res = capturar_instantanea_centro(periodicidad='manual')
    flash(f"Instantánea registrada ({res['instantaneas']} corte(s) guardados).", 'success')
    return redirect(url_for('coordinacion_tablero.inicio', tab='metas'))


@coordinacion_gestion_bp.route('/coordinacion/reporte-ejecutivo.xlsx')
@login_required
@coordinacion_required
def exportar_ejecutivo_xlsx():
    """Descarga paquete ejecutivo consolidado en Excel (5 hojas)."""
    from app.services.reporte_ejecutivo_centro import construir_paquete_ejecutivo_xlsx
    from app.services.torre_panoramica import parsear_filtros_torre

    filtros = parsear_filtros_torre(request.args)
    data = construir_paquete_ejecutivo_xlsx(
        current_user, filtros=filtros, ver_todo=filtros['ver_todo'],
    )
    return send_file(
        io.BytesIO(data),
        as_attachment=True,
        mimetype=MIMETYPE_XLSX,
        download_name=f'Informe_ejecutivo_centro_{fecha_hoy_colombia():%Y%m%d}.xlsx',
    )


@coordinacion_gestion_bp.route('/coordinacion/reporte-ejecutivo.pdf')
@login_required
@coordinacion_required
def exportar_ejecutivo_pdf():
    """Descarga informe ejecutivo PDF offline generado con ReportLab."""
    from app.services.reporte_ejecutivo_centro import construir_reporte_ejecutivo_pdf
    from app.services.torre_panoramica import parsear_filtros_torre

    filtros = parsear_filtros_torre(request.args)
    data = construir_reporte_ejecutivo_pdf(
        current_user, filtros=filtros, ver_todo=filtros['ver_todo'],
    )
    return send_file(
        io.BytesIO(data),
        as_attachment=True,
        mimetype='application/pdf',
        download_name=f'Informe_ejecutivo_centro_{fecha_hoy_colombia():%Y%m%d}.pdf',
    )


@coordinacion_gestion_bp.route('/coordinacion/importacion-masiva-sofia', methods=['GET', 'POST'])
@login_required
@coordinacion_required
def importacion_masiva_sofia():
    """Carga múltiple o en archivo ZIP de reportes SOFIA Plus con resumen aislado."""
    from flask import current_app
    from app.services.importacion_masiva_sofia import procesar_lote_sofia

    resumen = None
    if request.method == 'POST':
        archivos = request.files.getlist('archivos')
        if not archivos or not any(getattr(a, 'filename', '') for a in archivos):
            flash('Selecciona al menos un archivo .xls, .xlsx o .zip de SOFIA Plus.', 'error')
        else:
            asincrono = bool(current_app.config.get('IMPORTACIONES_ASINCRONAS'))
            queue_name = current_app.config.get('IMPORT_QUEUE_NAME') if asincrono else None
            resumen = procesar_lote_sofia(archivos, current_user.id, asincrono=asincrono, queue_name=queue_name)
            flash(
                f"Lote procesado: {resumen['exitosos']} correcto(s), {resumen['errores']} error(es), {resumen['omitidos']} omitido(s).",
                'success' if resumen['errores'] == 0 else 'warning',
            )
    return render_template('coordinacion/importacion_masiva_sofia.html', resumen=resumen)


