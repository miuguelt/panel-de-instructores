"""Rutas de gestión, diagnóstico y constancias de planes de mejoramiento."""

from __future__ import annotations

from datetime import datetime

from flask import flash, jsonify, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required

from app import db
from app.models.alertas import Alerta, LlamadoAtencion, PlanMejoramiento
from app.models.aprendiz import Aprendiz
from app.models.tarea import Tarea
from app.routes.auth import _destino_interno
from app.services.alertas import crear_plan_mejoramiento, cumplir_plan_mejoramiento
from app.services.debido_proceso import ReglaDebidoProceso
from app.services.planes_contexto import construir_contexto_planes_ficha
from app.services.planes_estrategia import diagnostico_debido_proceso_aprendiz
from app.services.seguimiento_planes import (
    anular_plan_mejoramiento,
    devolver_evidencia_plan,
    editar_plan_mejoramiento,
    remitir_plan_vencido_a_comite,
)
from app.services.seguimiento_planes_pdf import generar_constancia_plan_pdf


def _redirigir_plan(ficha_id, plan_id=None, destino=None):
    base = url_for('seguimiento.gestionar_planes', ficha_id=ficha_id)
    return redirect(destino or (f'{base}#plan-{plan_id}' if plan_id else base))


def registrar_rutas_planes(seguimiento_bp, ficha_autorizada):
    """Registra sobre ``seguimiento_bp`` los endpoints de planes de mejoramiento."""

    @seguimiento_bp.route('/fichas/<int:ficha_id>/planes-mejoramiento', methods=['GET', 'POST'])
    @login_required
    def gestionar_planes(ficha_id):
        ficha = ficha_autorizada(ficha_id)
        if not ficha:
            flash('Ficha no encontrada.', 'error')
            return redirect(url_for('instructor.fichas'))
        if request.method == 'POST':
            destino_next = _destino_interno(request.form.get('next'))
            aprendiz_id = request.form.get('aprendiz_id', type=int)
            actividades = request.form.get('actividades', '').strip()
            fecha_limite_str = request.form.get('fecha_limite', '').strip()
            alerta_id = request.form.get('alerta_id', type=int)
            tarea_id = request.form.get('tarea_id', type=int)
            tipo = (request.form.get('tipo') or 'academico').strip()
            modalidad_cierre = (request.form.get('modalidad_cierre') or 'evidencia_digital').strip()
            criterios_evaluacion = request.form.get('criterios_evaluacion', '').strip() or None
            motivo_excepcion = request.form.get('motivo_excepcion_llamados', '').strip() or None
            if not aprendiz_id or not actividades:
                flash('Debes seleccionar un aprendiz y describir las actividades.', 'error')
                return _redirigir_plan(ficha_id, destino=destino_next)
            aprendiz = db.session.get(Aprendiz, aprendiz_id)
            if not aprendiz or aprendiz.ficha_id != ficha_id:
                flash('El aprendiz seleccionado no pertenece a esta ficha.', 'error')
                return _redirigir_plan(ficha_id, destino=destino_next)
            if alerta_id:
                alerta = db.session.get(Alerta, alerta_id)
                if not alerta or alerta.ficha_id != ficha_id or (alerta.aprendiz_id and alerta.aprendiz_id != aprendiz_id):
                    flash('La alerta seleccionada no pertenece al aprendiz ni a la ficha.', 'error')
                    return _redirigir_plan(ficha_id, destino=destino_next)
            if tarea_id:
                tarea = db.session.get(Tarea, tarea_id)
                if not tarea or tarea.ficha_id != ficha_id:
                    flash('La tarea seleccionada no pertenece a esta ficha.', 'error')
                    return _redirigir_plan(ficha_id, destino=destino_next)
            fecha_limite = None
            if fecha_limite_str:
                try:
                    fecha_limite = datetime.strptime(fecha_limite_str, '%Y-%m-%d')
                except ValueError:
                    flash('Fecha límite no válida.', 'error')
                    return _redirigir_plan(ficha_id, destino=destino_next)
            try:
                plan = crear_plan_mejoramiento(
                    aprendiz_id, ficha_id, current_user.id, actividades, fecha_limite, alerta_id,
                    tarea_id=tarea_id, fase=request.form.get('fase') or None,
                    tipo=tipo, modalidad_cierre=modalidad_cierre,
                    criterios_evaluacion=criterios_evaluacion,
                    motivo_excepcion_llamados=motivo_excepcion, exigir_motivo=True,
                )
            except ValueError as error:
                db.session.rollback()
                flash(str(error), 'error')
                return _redirigir_plan(ficha_id, destino=destino_next)
            for advertencia in getattr(plan, 'advertencias', []):
                flash(advertencia, 'warning')
            flash('Plan de mejoramiento creado. El aprendiz recibirá una notificación.', 'success')
            return _redirigir_plan(ficha_id, plan.id, destino=destino_next)

        return render_template('planes_mejoramiento.html', **construir_contexto_planes_ficha(ficha, request.args))

    @seguimiento_bp.route('/fichas/<int:ficha_id>/planes-mejoramiento/diagnostico')
    @login_required
    def diagnostico_plan_aprendiz(ficha_id):
        """Devuelve el semáforo del Art. 46 antes de registrar un nuevo plan."""
        ficha = ficha_autorizada(ficha_id)
        if not ficha:
            return jsonify({'error': 'Ficha no encontrada.'}), 404
        aprendiz_id = request.args.get('aprendiz_id', type=int)
        aprendiz = db.session.get(Aprendiz, aprendiz_id) if aprendiz_id else None
        if not aprendiz or aprendiz.ficha_id != ficha_id:
            return jsonify({'error': 'Aprendiz no encontrado en la ficha.'}), 404
        return jsonify(diagnostico_debido_proceso_aprendiz(
            ficha, aprendiz.id, tipo=request.args.get('tipo', 'academico'), fase=request.args.get('fase') or None,
        ))

    @seguimiento_bp.route('/fichas/<int:ficha_id>/planes/<int:plan_id>/cumplir', methods=['POST'])
    @login_required
    def cumplir_plan(ficha_id, plan_id):
        ficha = ficha_autorizada(ficha_id)
        if not ficha:
            flash('Ficha no encontrada.', 'error')
            return redirect(url_for('instructor.fichas'))
        plan_existente = db.session.get(PlanMejoramiento, plan_id)
        if not plan_existente or plan_existente.ficha_id != ficha_id:
            flash('Plan no encontrado para esta ficha.', 'error')
            return _redirigir_plan(ficha_id)
        destino_next = _destino_interno(request.form.get('next'))
        observacion = request.form.get('observaciones_instructor', '').strip() or None
        try:
            plan = cumplir_plan_mejoramiento(plan_id, observaciones_instructor=observacion, validar_cierre=True)
        except ValueError as error:
            flash(str(error), 'warning')
            return _redirigir_plan(ficha_id, plan_id, destino=destino_next)
        flash('Plan de mejoramiento marcado como cumplido.' if plan else 'Plan no encontrado o ya fue cerrado.',
              'success' if plan else 'error')
        return _redirigir_plan(ficha_id, plan_id, destino=destino_next)

    @seguimiento_bp.route('/fichas/<int:ficha_id>/planes/<int:plan_id>/devolver', methods=['POST'])
    @login_required
    def devolver_plan(ficha_id, plan_id):
        ficha = ficha_autorizada(ficha_id)
        plan = db.session.get(PlanMejoramiento, plan_id)
        if not ficha or not plan or plan.ficha_id != ficha_id:
            flash('Plan no encontrado para esta ficha.', 'error')
            return redirect(url_for('instructor.fichas'))
        try:
            devolver_evidencia_plan(plan, current_user.id, request.form.get('observaciones_instructor'))
        except ReglaDebidoProceso as error:
            db.session.rollback()
            flash(str(error), 'error')
        else:
            flash('Evidencia devuelta al aprendiz con tus observaciones para ajuste.', 'success')
        return _redirigir_plan(ficha_id, plan.id)

    @seguimiento_bp.route('/fichas/<int:ficha_id>/planes/<int:plan_id>/editar', methods=['POST'])
    @login_required
    def editar_plan(ficha_id, plan_id):
        ficha = ficha_autorizada(ficha_id)
        plan = db.session.get(PlanMejoramiento, plan_id)
        if not ficha or not plan or plan.ficha_id != ficha_id:
            flash('Plan no encontrado para esta ficha.', 'error')
            return redirect(url_for('instructor.fichas'))
        fecha_limite_str = (request.form.get('fecha_limite') or '').strip()
        try:
            fecha_limite = datetime.strptime(fecha_limite_str, '%Y-%m-%d') if fecha_limite_str else None
        except ValueError:
            flash('Fecha límite no válida.', 'error')
            return _redirigir_plan(ficha_id, plan.id)
        try:
            editar_plan_mejoramiento(
                plan, request.form.get('actividades'), fecha_limite,
                fase=request.form.get('fase') or None,
                criterios_evaluacion=request.form.get('criterios_evaluacion'),
                modalidad_cierre=request.form.get('modalidad_cierre') or None,
            )
        except ReglaDebidoProceso as error:
            db.session.rollback()
            flash(str(error), 'error')
        else:
            flash('Plan de mejoramiento actualizado.', 'success')
        return _redirigir_plan(ficha_id, plan.id)

    @seguimiento_bp.route('/fichas/<int:ficha_id>/planes/<int:plan_id>/anular', methods=['POST'])
    @login_required
    def anular_plan(ficha_id, plan_id):
        ficha = ficha_autorizada(ficha_id)
        plan = db.session.get(PlanMejoramiento, plan_id)
        if not ficha or not plan or plan.ficha_id != ficha_id:
            flash('Plan no encontrado para esta ficha.', 'error')
            return redirect(url_for('instructor.fichas'))
        try:
            anular_plan_mejoramiento(plan, current_user.id, request.form.get('motivo'))
        except ReglaDebidoProceso as error:
            db.session.rollback()
            flash(str(error), 'error')
        else:
            flash('Plan de mejoramiento anulado. Se conserva en el expediente fuera del tope.', 'success')
        return _redirigir_plan(ficha_id, plan.id)

    @seguimiento_bp.route('/fichas/<int:ficha_id>/planes/<int:plan_id>/remitir-comite', methods=['POST'])
    @login_required
    def remitir_plan_comite(ficha_id, plan_id):
        ficha = ficha_autorizada(ficha_id)
        plan = db.session.get(PlanMejoramiento, plan_id)
        if not ficha or not plan or plan.ficha_id != ficha_id:
            flash('Plan no encontrado para esta ficha.', 'error')
            return redirect(url_for('instructor.fichas'))
        try:
            remitir_plan_vencido_a_comite(plan, ficha, current_user.id)
        except ReglaDebidoProceso as error:
            db.session.rollback()
            flash(str(error), 'error')
            return _redirigir_plan(ficha_id, plan.id)
        from app.routes.comite_remisiones_expediente import abrir_expediente_comite
        return abrir_expediente_comite(ficha, plan.aprendiz, 'Incumplimiento del plan remitido a comité')

    @seguimiento_bp.route('/fichas/<int:ficha_id>/planes/<int:plan_id>/constancia.pdf')
    @login_required
    def descargar_constancia_plan(ficha_id, plan_id):
        ficha = ficha_autorizada(ficha_id)
        plan = db.session.get(PlanMejoramiento, plan_id)
        if not ficha or not plan or plan.ficha_id != ficha_id:
            flash('Plan no encontrado para esta ficha.', 'error')
            return redirect(url_for('instructor.fichas'))
        llamados_previos = LlamadoAtencion.query.filter_by(
            ficha_id=ficha_id, aprendiz_id=plan.aprendiz_id
        ).filter(LlamadoAtencion.anulado_en.is_(None)).all()
        pdf = generar_constancia_plan_pdf(ficha, plan, llamados_previos=llamados_previos)
        return send_file(
            pdf, mimetype='application/pdf', as_attachment=True,
            download_name=f'plan_mejoramiento_{ficha.codigo}_{plan.aprendiz.documento}_{plan.id}.pdf',
        )
