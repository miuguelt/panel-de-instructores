"""Rutas de acciones secundarias del aprendiz (asistencia delegada, turnos, portafolio, descargos, contacto)."""

from __future__ import annotations

import re

from flask import flash, jsonify, redirect, request, session, url_for
from sqlalchemy.exc import SQLAlchemyError

from app import limiter
from app.models.aprendiz import Aprendiz, normalizar_url_portafolio
from app.models.asistencia import RegistroAsistencia
from app.services.permisos import aprendiz_de_sesion, aprendiz_puede_escribir

_CORREO_RE = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')


def registrar_rutas_acciones(aprendiz_bp):
    @aprendiz_bp.route('/<int:ficha_id>/justificar/<int:registro_id>', methods=['POST'])
    @limiter.limit('10 per minute')
    def adjuntar_soporte_inasistencia(ficha_id, registro_id):
        from app.models.ficha import Ficha
        from app.routes import aprendiz as mod_aprendiz
        from app.services.justificaciones import radicar_justificacion
        from app.services.justificaciones_reglas import ErrorReglaJustificacion

        documento = mod_aprendiz._documento_aprendiz_para_ficha(ficha_id)
        ficha = mod_aprendiz.db.session.get(Ficha, ficha_id) if documento else None
        aprendiz = Aprendiz.query.filter_by(documento=documento, ficha_id=ficha_id).first() if documento else None
        registro = mod_aprendiz.db.session.get(RegistroAsistencia, registro_id)
        if not ficha or not aprendiz or not registro or registro.aprendiz_id != aprendiz.id or registro.sesion.ficha_id != ficha_id:
            flash('No encontramos esa inasistencia para tu ficha.', 'error')
            return redirect(url_for('aprendiz.vista_aprendiz', ficha_id=ficha_id))

        archivo = request.files.get('soporte')
        explicacion = (request.form.get('explicacion') or request.form.get('nota') or '').strip()
        causal = (request.form.get('causal') or 'OTRA').strip()
        if 'formulario_reglamento' in request.form or 'declara_veracidad' in request.form:
            declara_veracidad = request.form.get('declara_veracidad') in ('1', 'true', 'on', 'si', 'sí')
        else:
            declara_veracidad = True
        try:
            justificacion = radicar_justificacion(
                ficha=ficha,
                aprendiz=aprendiz,
                registro=registro,
                causal=causal,
                explicacion=explicacion,
                archivo=archivo,
                declara_veracidad=declara_veracidad,
            )
        except ErrorReglaJustificacion as exc:
            flash(str(exc), 'error')
            return redirect(url_for('aprendiz.panel', ficha_id=ficha_id) + '#seccion-justificaciones')

        if justificacion.es_extemporanea:
            flash(
                'Justificación extemporánea radicada. Tu instructor evaluará si concurre fuerza mayor; '
                'mientras tanto la falta sigue contando como vencida según el Art. 28, par. 3.',
                'warning',
            )
        else:
            flash('Justificación enviada. Tu instructor revisará tu solicitud y decidirá si la acepta o rechaza.', 'success')
        return redirect(url_for('aprendiz.panel', ficha_id=ficha_id) + '#seccion-justificaciones')

    @aprendiz_bp.route('/<int:ficha_id>/pedir-turno', methods=['POST'])
    @limiter.limit('10 per minute')
    def pedir_turno(ficha_id):
        documento = session.get('aprendiz_documento', '').strip()
        aprendiz = Aprendiz.query.filter_by(documento=documento, ficha_id=ficha_id).first() if documento else None
        if not aprendiz:
            return redirect(url_for('aprendiz.vista_aprendiz', ficha_id=ficha_id))
        from app.services.atencion_service import AtencionService
        if AtencionService.obtener_turno_actual_aprendiz(ficha_id, aprendiz.id):
            flash('Ya tienes un turno en la fila o el instructor te está atendiendo.', 'info')
            return redirect(url_for('aprendiz.panel', ficha_id=ficha_id))
        turno = AtencionService.solicitar_turno(ficha_id, aprendiz.id, motivo=request.form.get('motivo', '').strip())
        flash('Turno solicitado. Por favor espera a que el instructor te llame.' if turno.estado == 'esperando' else 'Ya estás en la fila o estás siendo atendido.', 'success' if turno.estado == 'esperando' else 'info')
        return redirect(url_for('aprendiz.panel', ficha_id=ficha_id))

    @aprendiz_bp.route('/<int:ficha_id>/cancelar-turno', methods=['POST'])
    @limiter.limit('10 per minute')
    def cancelar_turno(ficha_id):
        documento = session.get('aprendiz_documento', '').strip()
        aprendiz = Aprendiz.query.filter_by(documento=documento, ficha_id=ficha_id).first() if documento else None
        if not aprendiz:
            return redirect(url_for('aprendiz.vista_aprendiz', ficha_id=ficha_id))
        from app.services.atencion_service import AtencionService
        turno = AtencionService.obtener_turno_actual_aprendiz(ficha_id, aprendiz.id)
        if turno and turno.estado == 'esperando':
            AtencionService.cambiar_estado(turno.id, 'cancelado')
            flash('Turno cancelado.', 'success')
        return redirect(url_for('aprendiz.panel', ficha_id=ficha_id))

    @aprendiz_bp.route('/<int:ficha_id>/guardar-portafolio', methods=['POST'])
    @limiter.limit('20 per minute')
    def guardar_portafolio(ficha_id):
        from app.routes import aprendiz as mod_aprendiz

        documento = mod_aprendiz._documento_aprendiz_para_ficha(ficha_id)
        es_ajax = request.is_json or request.headers.get('X-Requested-With') == 'XMLHttpRequest' or 'application/json' in request.headers.get('Accept', '')
        if not documento:
            if es_ajax:
                return jsonify({'ok': False, 'error': 'Sesión no válida o expirada. Por favor ingresa de nuevo.'}), 401
            flash('Sesión no válida o expirada. Por favor ingresa de nuevo.', 'error')
            return redirect(url_for('aprendiz.vista_aprendiz', ficha_id=ficha_id))
        aprendiz = Aprendiz.query.filter_by(documento=documento, ficha_id=ficha_id).first()
        if not aprendiz:
            if es_ajax:
                return jsonify({'ok': False, 'error': 'Aprendiz no encontrado en esta ficha.'}), 404
            flash('Aprendiz no encontrado en esta ficha.', 'error')
            return redirect(url_for('aprendiz.vista_aprendiz', ficha_id=ficha_id))
        datos = request.get_json(silent=True) if request.is_json else request.form
        if request.is_json and not isinstance(datos, dict):
            return jsonify(ok=False, error='Envía los enlaces del portafolio en un objeto JSON válido.'), 400
        try:
            aprendiz.enlace_github = normalizar_url_portafolio(datos.get('enlace_github', ''), tipo='github')
            aprendiz.enlace_notion = normalizar_url_portafolio(datos.get('enlace_notion', ''), tipo='notion')
        except ValueError as error:
            mensaje_val = str(error) or 'Las direcciones web ingresadas no tienen un formato válido.'
            if es_ajax:
                return jsonify({'ok': False, 'error': mensaje_val}), 400
            flash(mensaje_val, 'error')
            return redirect(url_for('aprendiz.panel', ficha_id=ficha_id))
        try:
            mod_aprendiz.db.session.commit()
        except SQLAlchemyError:
            mod_aprendiz.db.session.rollback()
            msg = 'Ocurrió un error al guardar los enlaces. Por favor intenta de nuevo.'
            if es_ajax:
                return jsonify({'ok': False, 'error': msg}), 500
            flash(msg, 'error')
            return redirect(url_for('aprendiz.panel', ficha_id=ficha_id))
        msg_ok = 'Tus enlaces de GitHub y Notion se han actualizado correctamente.'
        if es_ajax:
            return jsonify({'ok': True, 'mensaje': msg_ok, 'enlace_github': aprendiz.enlace_github, 'enlace_notion': aprendiz.enlace_notion})
        flash(msg_ok, 'success')
        return redirect(url_for('aprendiz.panel', ficha_id=ficha_id))

    @aprendiz_bp.route('/<int:ficha_id>/llamados/<int:llamado_id>/descargos', methods=['POST'])
    @limiter.limit('10 per minute')
    def presentar_descargos(ficha_id, llamado_id):
        from app.models.alertas import LlamadoAtencion
        from app.routes import aprendiz as mod_aprendiz
        from app.services.debido_proceso import ReglaDebidoProceso, registrar_descargos
        aprendiz = aprendiz_de_sesion(ficha_id)
        llamado = mod_aprendiz.db.session.get(LlamadoAtencion, llamado_id)
        if not aprendiz or not llamado or llamado.aprendiz_id != aprendiz.id or llamado.ficha_id != ficha_id:
            flash('No encontramos ese llamado de atención en tu ficha.', 'error')
            return redirect(url_for('aprendiz.vista_aprendiz', ficha_id=ficha_id))
        try:
            registrar_descargos(llamado, request.form.get('descargos'))
        except ReglaDebidoProceso as error:
            mod_aprendiz.db.session.rollback()
            flash(str(error), 'error')
        else:
            flash('Tus descargos quedaron registrados. Tu instructor y el comité podrán leerlos.', 'success')
        return redirect(url_for('aprendiz.panel', ficha_id=ficha_id) + '#seccion-llamados')

    @aprendiz_bp.route('/<int:ficha_id>/planes/<int:plan_id>/acuse', methods=['POST'])
    @limiter.limit('15 per minute')
    def registrar_acuse_plan_aprendiz(ficha_id, plan_id):
        from app.models.alertas import PlanMejoramiento
        from app.routes import aprendiz as mod_aprendiz
        from app.services.debido_proceso import ReglaDebidoProceso
        from app.services.seguimiento_planes import registrar_acuse_plan

        aprendiz = aprendiz_de_sesion(ficha_id)
        plan = mod_aprendiz.db.session.get(PlanMejoramiento, plan_id)
        if not aprendiz or not plan or plan.aprendiz_id != aprendiz.id or plan.ficha_id != ficha_id:
            flash('No encontramos ese plan de mejoramiento en tu ficha.', 'error')
            return redirect(url_for('aprendiz.vista_aprendiz', ficha_id=ficha_id))
        if not aprendiz_puede_escribir(aprendiz):
            flash('Tu perfil está en modo de solo consulta en esta ficha.', 'warning')
            return redirect(url_for('aprendiz.panel', ficha_id=ficha_id) + '#seccion-planes')
        try:
            registrar_acuse_plan(plan, aprendiz.id, request.form.get('observacion_concertacion'))
        except ReglaDebidoProceso as error:
            mod_aprendiz.db.session.rollback()
            flash(str(error), 'error')
        else:
            flash('Confirmación de conocimiento registrada en el plan de mejoramiento.', 'success')
        return redirect(url_for('aprendiz.panel', ficha_id=ficha_id) + '#seccion-planes')

    @aprendiz_bp.route('/<int:ficha_id>/perfil/contacto', methods=['POST'])
    @limiter.limit('15 per minute')
    def actualizar_contacto(ficha_id):
        from app.routes import aprendiz as mod_aprendiz
        aprendiz = aprendiz_de_sesion(ficha_id)
        if not aprendiz:
            flash('Sesión no válida o expirada. Por favor ingresa de nuevo.', 'error')
            return redirect(url_for('aprendiz.vista_aprendiz', ficha_id=ficha_id))
        if not aprendiz_puede_escribir(aprendiz):
            flash('Tu perfil está en modo de solo consulta en esta ficha.', 'warning')
            return redirect(url_for('aprendiz.panel', ficha_id=ficha_id) + '#tab-perfil')
        correo = (request.form.get('correo') or '').strip()
        if correo:
            if len(correo) > 150 or not _CORREO_RE.match(correo):
                flash('Ingresa un correo electrónico válido de máximo 150 caracteres.', 'error')
                return redirect(url_for('aprendiz.panel', ficha_id=ficha_id) + '#tab-perfil')
            aprendiz.correo = correo
        else:
            aprendiz.correo = None
        try:
            mod_aprendiz.db.session.commit()
        except SQLAlchemyError:
            mod_aprendiz.db.session.rollback()
            flash('No fue posible actualizar tu correo de contacto. Intenta de nuevo.', 'error')
            return redirect(url_for('aprendiz.panel', ficha_id=ficha_id) + '#tab-perfil')
        flash('Tu correo de contacto se actualizó correctamente.', 'success')
        return redirect(url_for('aprendiz.panel', ficha_id=ficha_id) + '#tab-perfil')
