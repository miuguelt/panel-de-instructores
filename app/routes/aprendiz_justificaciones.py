"""Rutas de avisos anticipados de inasistencia y portal del Reglamento para el aprendiz."""

from __future__ import annotations

from datetime import date

from flask import abort, flash, redirect, render_template, request, send_file, url_for

from app import db, limiter
from app.models.asistencia import JustificacionInasistencia
from app.models.ficha import Ficha
from app.services.archivos import ArchivoService, nombre_original_desde_ruta, resolver_archivo_subido
from app.services.justificaciones import radicar_aviso_anticipado
from app.services.justificaciones_reglas import ErrorReglaJustificacion
from app.services.normativa_sena import ACUERDO_009, CATALOGO_NORMAS, ruta_archivo
from app.services.permisos import aprendiz_de_sesion
from app.services.reglamento_aprendiz import obtener_guia_reglamento_aprendiz


def registrar_rutas_justificaciones(aprendiz_bp):
    @aprendiz_bp.route('/<int:ficha_id>/justificar-anticipada', methods=['POST'])
    @limiter.limit('10 per minute')
    def avisar_inasistencia_programada(ficha_id):
        ficha = db.session.get(Ficha, ficha_id)
        aprendiz = aprendiz_de_sesion(ficha_id)
        if not ficha or not aprendiz:
            flash('Tu sesión no es válida para esta ficha. Ingresa de nuevo.', 'error')
            return redirect(url_for('aprendiz.vista_aprendiz', ficha_id=ficha_id))

        fecha_str = (request.form.get('fecha_ausencia') or '').strip()
        try:
            fecha_ausencia = date.fromisoformat(fecha_str)
        except ValueError:
            flash('Indica una fecha válida para la inasistencia programada.', 'error')
            return redirect(url_for('aprendiz.panel', ficha_id=ficha_id) + '#seccion-justificaciones')

        archivo = request.files.get('soporte')
        explicacion = (request.form.get('explicacion') or '').strip()
        causal = (request.form.get('causal') or '').strip()
        declara_veracidad = request.form.get('declara_veracidad') in ('1', 'true', 'on', 'si', 'sí')
        try:
            radicar_aviso_anticipado(
                ficha=ficha,
                aprendiz=aprendiz,
                fecha_ausencia=fecha_ausencia,
                causal=causal,
                explicacion=explicacion,
                archivo=archivo,
                declara_veracidad=declara_veracidad,
            )
        except ErrorReglaJustificacion as exc:
            flash(str(exc), 'error')
        else:
            flash(
                'Aviso anticipado registrado. Tu instructor lo revisará y quedará asociado a esa sesión.',
                'success',
            )
        return redirect(url_for('aprendiz.panel', ficha_id=ficha_id) + '#seccion-justificaciones')

    @aprendiz_bp.route('/<int:ficha_id>/descargar-justificacion/<int:justificacion_id>')
    @limiter.limit('60 per minute')
    def descargar_soporte_justificacion(ficha_id, justificacion_id):
        aprendiz = aprendiz_de_sesion(ficha_id)
        justificacion = db.session.get(JustificacionInasistencia, justificacion_id)
        if (
            not aprendiz
            or not justificacion
            or not justificacion.soporte_url
            or justificacion.ficha_id != ficha_id
            or justificacion.aprendiz_id != aprendiz.id
        ):
            abort(404)
        try:
            raiz, relativa, _ = resolver_archivo_subido(justificacion.soporte_url)
        except FileNotFoundError:
            abort(404)
        return ArchivoService.enviar(
            raiz,
            relativa,
            nombre_descarga=(
                f'{aprendiz.documento}_justificacion_{justificacion.id}_'
                f'{nombre_original_desde_ruta(justificacion.soporte_url)}'
            ),
        )

    @aprendiz_bp.route('/<int:ficha_id>/reglamento')
    @limiter.limit('60 per minute')
    def reglamento_aprendiz(ficha_id):
        ficha = db.session.get(Ficha, ficha_id)
        aprendiz = aprendiz_de_sesion(ficha_id)
        if not ficha or not aprendiz:
            flash('Ingresa con tu documento para consultar el Reglamento del Aprendiz.', 'error')
            return redirect(url_for('aprendiz.vista_aprendiz', ficha_id=ficha_id))
        guia = obtener_guia_reglamento_aprendiz(ficha_id)
        return render_template('aprendiz/reglamento.html', ficha=ficha, aprendiz=aprendiz, **guia)

    @aprendiz_bp.route('/<int:ficha_id>/reglamento/pdf')
    @limiter.limit('30 per minute')
    def descargar_reglamento_aprendiz(ficha_id):
        aprendiz = aprendiz_de_sesion(ficha_id)
        if not aprendiz:
            abort(404)
        ruta = ruta_archivo(ACUERDO_009)
        if ruta is None or not ruta.is_file():
            abort(404)
        descargar = request.args.get('descargar') == '1'
        return send_file(
            ruta,
            mimetype='application/pdf',
            as_attachment=descargar,
            download_name=CATALOGO_NORMAS[ACUERDO_009]['archivo'],
        )
