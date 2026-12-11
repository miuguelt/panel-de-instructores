from datetime import date, datetime, timedelta
from xml.sax.saxutils import escape
import io

from flask import Blueprint, current_app, flash, jsonify, redirect, render_template, request, send_file, url_for, make_response
from flask_login import current_user, login_required
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import joinedload

from app import db
from app.models.alertas import (
    Alerta,
    ConfiguracionAlertas,
    ConfiguracionAlertasComite,
    LlamadoAtencion,
    Notificacion,
    PlanMejoramiento,
    PushSubscription,
)
from app.models.aprendiz import Aprendiz
from app.models.ficha import Ficha
from app.models.observador import TIPO_NEGATIVA, TIPO_POSITIVA, NotaObservador
from app.models.tarea import Tarea
from app.routes.auth import _destino_interno
from app.services.alertas import (
    ContextoFicha,
    actualizar_alertas_ficha,
    asegurar_resumen_semanal,
    crear_plan_mejoramiento,
    cumplir_plan_mejoramiento,
    obtener_casos,
    obtener_config_comite,
    obtener_indicadores_caso,
    obtener_linea_tiempo,
    obtener_lineas_tiempo,
    registrar_notificacion,
    vencer_planes_pendientes,
)
from app.services.debido_proceso import ETIQUETAS_FASE, ReglaDebidoProceso
from app.services.importacion_jobs import refrescar_indicadores_en_lectura
from app.services.permisos import aprendiz_de_sesion, puede_gestionar_ficha
from app.services.seguimiento_casos import (
    DECISIONES_COMITE,
    NIVELES_CASO_MANUAL,
    TIPOS_CASO_MANUAL,
    abrir_caso_manual,
    cerrar_alerta_con_decision,
    obtener_casos_cerrados,
    plazos_estado_comite,
    radicar_informe_comite,
    reabrir_alerta,
    ruta_debido_proceso,
)
from app.services.seguimiento_planes import (
    ESTADOS_PLAN,
    anular_plan_mejoramiento,
    devolver_evidencia_plan,
    editar_plan_mejoramiento,
    remitir_plan_vencido_a_comite,
    resumen_planes,
)
from app.services.seguimiento_planes_pdf import generar_constancia_plan_pdf


seguimiento_bp = Blueprint('seguimiento', __name__, template_folder='../templates/instructor')
aprendiz_seguimiento_bp = Blueprint('aprendiz_seguimiento', __name__, template_folder='../templates/instructor')


def _ficha_autorizada(ficha_id):
    ficha = db.session.get(Ficha, ficha_id)
    if not puede_gestionar_ficha(ficha):
        return None
    return ficha


def _notificacion_destino(url_fallback=None):
    destino = request.form.get('redirect_url') or request.args.get('redirect_url')
    return _destino_interno(destino) or url_fallback


@seguimiento_bp.route('/notificaciones')
@login_required
def notificaciones_instructor():
    notificaciones = Notificacion.query.filter_by(
        destinatario_tipo='instructor', destinatario_id=current_user.id
    ).order_by(Notificacion.fecha_creada.desc()).limit(100).all()
    return render_template('notificaciones.html', notificaciones=notificaciones, aprendiz=False)


@seguimiento_bp.route('/notificaciones/<int:notificacion_id>/leer', methods=['POST'])
@login_required
def marcar_notificacion_instructor(notificacion_id):
    notificacion = db.session.get(Notificacion, notificacion_id)
    if not notificacion or not (
        notificacion.destinatario_tipo == 'instructor'
        and notificacion.destinatario_id == current_user.id
    ):
        flash('Notificación no encontrada.', 'error')
        return redirect(url_for('seguimiento.notificaciones_instructor'))
    notificacion.leida = True
    notificacion.leida_en = datetime.utcnow()
    db.session.commit()
    destino = _notificacion_destino(url_for('seguimiento.notificaciones_instructor'))
    return redirect(destino or url_for('seguimiento.notificaciones_instructor'))


@seguimiento_bp.route('/notificaciones/leer-todas', methods=['POST'])
@login_required
def marcar_todas_instructor():
    Notificacion.query.filter_by(
        destinatario_tipo='instructor', destinatario_id=current_user.id, leida=False
    ).update({'leida': True, 'leida_en': datetime.utcnow()}, synchronize_session=False)
    db.session.commit()
    return redirect(url_for('seguimiento.notificaciones_instructor'))


@seguimiento_bp.route('/fichas/<int:ficha_id>/casos-seguimiento')
@login_required
def casos_seguimiento(ficha_id):
    # Construye la bandeja de seguimiento desde alertas, planes, llamados y evidencias persistidas.
    ficha = _ficha_autorizada(ficha_id)
    if not ficha:
        flash('Ficha no encontrada.', 'error')
        return redirect(url_for('instructor.fichas'))
    refrescar_indicadores_en_lectura(
        ficha_id, ficha.instructor_id, calcular=lambda: actualizar_alertas_ficha(ficha_id)
    )
    vencer_planes_pendientes(ficha_id=ficha_id)
    asegurar_resumen_semanal(ficha)
    ahora = datetime.utcnow()
    hoy = ahora.date()
    planes = PlanMejoramiento.query.filter_by(ficha_id=ficha_id).all()
    casos = []
    contexto = ContextoFicha(ficha_id, ahora)
    casos_alertas = obtener_casos(ficha_id)
    lineas_tiempo = obtener_lineas_tiempo(
        ficha_id, {alertas[0].aprendiz_id for alertas in casos_alertas}
    )
    llamados_por_aprendiz = {}
    for llamado in LlamadoAtencion.query.filter_by(ficha_id=ficha_id).order_by(
        LlamadoAtencion.fecha.asc(), LlamadoAtencion.id.asc()
    ).all():
        llamados_por_aprendiz.setdefault(llamado.aprendiz_id, []).append(llamado)

    for alertas in casos_alertas:
        aprendiz = alertas[0].aprendiz
        indicadores = obtener_indicadores_caso(aprendiz.id, ficha_id, ahora, contexto)
        llamados_caso = llamados_por_aprendiz.get(aprendiz.id, [])
        llamados_vigentes = [llamado for llamado in llamados_caso if llamado.vigente]
        planes_aprendiz = [plan for plan in planes if plan.aprendiz_id == aprendiz.id]
        planes_vigentes = [plan for plan in planes_aprendiz if plan.vigente]
        plazos_por_alerta = {
            alerta.id: plazos_estado_comite(alerta, hoy)
            for alerta in alertas
            if alerta.estado == 'escalada_comite' and alerta.fecha_informe_comite
        }
        casos.append({
            'aprendiz': aprendiz,
            'alertas': alertas,
            'timeline': lineas_tiempo.get(aprendiz.id, []),
            'indicadores': indicadores,
            'planes': planes_aprendiz,
            'llamados': len(llamados_vigentes),
            'llamados_lista': llamados_caso,
            'ruta_proceso': ruta_debido_proceso(alertas, llamados_vigentes, planes_vigentes),
            'plazos_comite': plazos_por_alerta,
            'origen_manual': any(getattr(alerta, 'origen_manual', False) for alerta in alertas),
            'prioridad': 'roja' if any(alerta.nivel == 'roja' for alerta in alertas) else 'amarilla',
            'estado': 'escalada_comite' if any(
                alerta.estado == 'escalada_comite' for alerta in alertas
            ) else 'activa',
        })

    casos_cerrados = obtener_casos_cerrados(ficha_id)
    alertas_abiertas = [alerta for caso in casos for alerta in caso['alertas']]
    planes_vigentes_ficha = [plan for plan in planes if plan.vigente]
    resumen = {
        'casos': len(casos),
        'prioritarios': sum(caso['prioridad'] == 'roja' for caso in casos),
        'alertas_activas': sum(alerta.estado == 'activa' for alerta in alertas_abiertas),
        'escalados': sum(alerta.estado == 'escalada_comite' for alerta in alertas_abiertas),
        'planes_pendientes': sum(plan.estado in ('pendiente', 'requiere_ajustes') for plan in planes_vigentes_ficha),
        'planes_vencidos': sum(plan.estado == 'vencido' for plan in planes_vigentes_ficha),
        'cerrados': len(casos_cerrados),
    }

    aprendices_ficha = sorted(
        (ap for ap in (ficha.aprendices if ficha else []) if ap.en_formacion),
        key=lambda ap: ap.nombre_completo.lower(),
    )
    prefill = _prefill_desde_observador(ficha_id)
    vista_actual = 'cerrados' if request.args.get('vista') == 'cerrados' else 'abiertos'
    return render_template(
        'casos_seguimiento.html',
        ficha=ficha,
        casos=casos,
        casos_cerrados=casos_cerrados,
        vista_actual=vista_actual,
        aprendices_ficha=aprendices_ficha,
        config_comite=obtener_config_comite(ficha_id),
        resumen=resumen,
        ahora=ahora,
        hoy=hoy,
        ultima_evaluacion=ahora,
        decisiones_comite=DECISIONES_COMITE,
        tipos_caso_manual=TIPOS_CASO_MANUAL,
        niveles_caso_manual=NIVELES_CASO_MANUAL,
        fases_proyecto=ETIQUETAS_FASE,
        prefill=prefill,
    )


def _prefill_desde_observador(ficha_id):
    """Prepara apertura de modal cuando se llega desde una nota del observador."""
    aprendiz_id = request.args.get('aprendiz_id', type=int)
    nota_id = request.args.get('nota_id', type=int)
    accion = 'caso' if request.args.get('abrir_caso') == '1' else (
        'llamado' if request.args.get('abrir_llamado') == '1' else None
    )
    if not accion or not aprendiz_id:
        return None
    texto_nota = ''
    if nota_id:
        nota = db.session.get(NotaObservador, nota_id)
        if nota and nota.ficha_id == ficha_id and nota.aprendiz_id == aprendiz_id:
            texto_nota = f'{nota.fecha:%d/%m/%Y} ({nota.etiqueta_categoria}): {nota.descripcion}'
    return {
        'accion': accion,
        'aprendiz_id': aprendiz_id,
        'nota_id': nota_id,
        'texto': texto_nota,
    }


@seguimiento_bp.route('/fichas/<int:ficha_id>/alertas/config-comite', methods=['POST'])
@login_required
def configurar_alertas_comite(ficha_id):
    ficha = _ficha_autorizada(ficha_id)
    if not ficha:
        flash('Ficha no encontrada.', 'error')
        return redirect(url_for('instructor.fichas'))
    try:
        config = obtener_config_comite(ficha_id)
        config.umbral_fallas_consecutivas = max(1, int(request.form.get('umbral_fallas_consecutivas', 3)))
        config.umbral_fallas_acumuladas = max(1, int(request.form.get('umbral_fallas_acumuladas', 5)))
        config.umbral_tareas_incumplidas = max(1, int(request.form.get('umbral_tareas_incumplidas', 3)))
        # El Art. 28, par. 3, fija 5 días hábiles: el plazo puede ampliarse, no reducirse.
        config.dias_plazo_justificacion = max(5, int(request.form.get('dias_plazo_justificacion', 5)))
        config.porcentaje_minimo_asistencia = min(
            100, max(1, int(request.form.get('porcentaje_minimo_asistencia', 75)))
        )
        config.auto_escalar_dias = max(1, int(request.form.get('auto_escalar_dias', 15)))
        # El cero es válido: desactiva la regla de la bitácora sin borrar notas.
        config.umbral_notas_negativas = max(0, int(request.form.get('umbral_notas_negativas', 3)))
        config.periodo_dias_notas = max(1, int(request.form.get('periodo_dias_notas', 30)))
        maximos = {
            'umbral_fallas_consecutivas': 30, 'umbral_fallas_acumuladas': 100,
            'umbral_tareas_incumplidas': 100, 'dias_plazo_justificacion': 30,
            'auto_escalar_dias': 365, 'umbral_notas_negativas': 50,
            'periodo_dias_notas': 365,
        }
        if any(getattr(config, campo) > maximo for campo, maximo in maximos.items()):
            raise ValueError('Los umbrales superan los máximos definidos en el formulario.')
        config.correo_habilitado = 'correo_habilitado' in request.form
        db.session.commit()
    except (TypeError, ValueError):
        db.session.rollback()
        flash('Revisa los umbrales ingresados.', 'error')
        return redirect(url_for('seguimiento.casos_seguimiento', ficha_id=ficha_id))
    flash('Umbrales de seguimiento actualizados. Se mantienen como parámetros editables del Centro.', 'success')
    return redirect(url_for('seguimiento.casos_seguimiento', ficha_id=ficha_id))


@seguimiento_bp.route('/fichas/<int:ficha_id>/alertas/<int:alerta_id>/observacion', methods=['POST'])
@login_required
def guardar_observacion(ficha_id, alerta_id):
    ficha = _ficha_autorizada(ficha_id)
    alerta = db.session.get(Alerta, alerta_id)
    if not ficha or not alerta or alerta.ficha_id != ficha_id:
        flash('Caso no encontrado.', 'error')
        return redirect(url_for('instructor.fichas'))
    alerta.observaciones = request.form.get('observaciones', '').strip() or None
    db.session.commit()
    flash('Observación guardada en el expediente del caso.', 'success')
    return redirect(url_for('seguimiento.casos_seguimiento', ficha_id=ficha_id))


@seguimiento_bp.route('/fichas/<int:ficha_id>/casos/manual', methods=['POST'])
@login_required
def abrir_caso_manual_route(ficha_id):
    ficha = _ficha_autorizada(ficha_id)
    if not ficha:
        flash('Ficha no encontrada.', 'error')
        return redirect(url_for('instructor.fichas'))
    aprendiz_id = request.form.get('aprendiz_id', type=int)
    aprendiz = db.session.get(Aprendiz, aprendiz_id) if aprendiz_id else None
    if not aprendiz or aprendiz.ficha_id != ficha_id:
        flash('Selecciona un aprendiz válido de esta ficha.', 'error')
        return redirect(url_for('seguimiento.casos_seguimiento', ficha_id=ficha_id))
    try:
        abrir_caso_manual(
            ficha,
            aprendiz,
            request.form.get('tipo', 'academica'),
            request.form.get('nivel', 'amarilla'),
            request.form.get('titulo', ''),
            request.form.get('motivo', ''),
            current_user.id,
            nota_observador_id=request.form.get('nota_observador_id', type=int),
        )
    except ReglaDebidoProceso as error:
        db.session.rollback()
        flash(str(error), 'error')
        return redirect(url_for('seguimiento.casos_seguimiento', ficha_id=ficha_id))
    flash('Caso manual abierto en la bandeja de seguimiento.', 'success')
    return redirect(f"{url_for('seguimiento.casos_seguimiento', ficha_id=ficha_id)}#caso-{aprendiz.id}")


@seguimiento_bp.route('/fichas/<int:ficha_id>/alertas/<int:alerta_id>/comite-plazos', methods=['POST'])
@login_required
def registrar_plazos_comite(ficha_id, alerta_id):
    ficha = _ficha_autorizada(ficha_id)
    alerta = db.session.get(Alerta, alerta_id)
    if not ficha or not alerta or alerta.ficha_id != ficha_id:
        flash('Caso no encontrado.', 'error')
        return redirect(url_for('instructor.fichas'))
    try:
        f_inf_raw = (request.form.get('fecha_informe_comite') or '').strip()
        f_cit_raw = (request.form.get('fecha_citacion_comite') or '').strip()
        fecha_informe = date.fromisoformat(f_inf_raw) if f_inf_raw else None
        fecha_citacion = date.fromisoformat(f_cit_raw) if f_cit_raw else None
    except ValueError:
        flash('Las fechas de radicación o citación no tienen un formato válido.', 'error')
        return redirect(f"{url_for('seguimiento.casos_seguimiento', ficha_id=ficha_id)}#caso-{alerta.aprendiz_id}")
    try:
        radicar_informe_comite(
            alerta,
            fecha_informe,
            fecha_citacion=fecha_citacion,
            observaciones=request.form.get('observaciones'),
        )
    except ReglaDebidoProceso as error:
        db.session.rollback()
        flash(str(error), 'error')
    else:
        flash('Radicación de comité registrada. Los plazos del Art. 51 quedaron calculados.', 'success')
    return redirect(f"{url_for('seguimiento.casos_seguimiento', ficha_id=ficha_id)}#caso-{alerta.aprendiz_id}")


@seguimiento_bp.route('/fichas/<int:ficha_id>/alertas/<int:alerta_id>/resolver', methods=['POST'])
@login_required
def resolver_alerta(ficha_id, alerta_id):
    ficha = _ficha_autorizada(ficha_id)
    alerta = db.session.get(Alerta, alerta_id)
    if not ficha or not alerta or alerta.ficha_id != ficha_id:
        flash('Caso no encontrado.', 'error')
        return redirect(url_for('instructor.fichas'))
    era_escalada = alerta.estado == 'escalada_comite'
    try:
        cerrar_alerta_con_decision(
            alerta,
            current_user.id,
            acta_comite=request.form.get('acta_comite'),
            decision_comite=request.form.get('decision_comite'),
            nota_cierre=request.form.get('nota_cierre'),
        )
    except ReglaDebidoProceso as error:
        db.session.rollback()
        flash(str(error), 'error')
        return redirect(url_for('seguimiento.casos_seguimiento', ficha_id=ficha_id))
    mensaje = (
        'Caso escalado cerrado como revisado por el instructor.' if era_escalada else
        'Caso marcado como revisado y resuelto por el instructor.'
        if alerta.aprendiz
        else 'Alerta general de la ficha marcada como revisada.'
    )
    flash(mensaje, 'success')
    destino = url_for('seguimiento.casos_seguimiento', ficha_id=ficha_id)
    return redirect(f'{destino}#caso-{alerta.aprendiz_id}' if alerta.aprendiz_id else destino)


@seguimiento_bp.route('/fichas/<int:ficha_id>/alertas/<int:alerta_id>/reabrir', methods=['POST'])
@login_required
def reabrir_alerta_route(ficha_id, alerta_id):
    ficha = _ficha_autorizada(ficha_id)
    alerta = db.session.get(Alerta, alerta_id)
    if not ficha or not alerta or alerta.ficha_id != ficha_id:
        flash('Caso no encontrado.', 'error')
        return redirect(url_for('instructor.fichas'))
    try:
        reabrir_alerta(alerta, current_user.id, request.form.get('motivo'))
    except ReglaDebidoProceso as error:
        db.session.rollback()
        flash(str(error), 'error')
        return redirect(url_for('seguimiento.casos_seguimiento', ficha_id=ficha_id, vista='cerrados'))
    flash('Caso reabierto y devuelto a la bandeja activa.', 'success')
    return redirect(f"{url_for('seguimiento.casos_seguimiento', ficha_id=ficha_id)}#caso-{alerta.aprendiz_id}")


@seguimiento_bp.route('/fichas/<int:ficha_id>/alertas/<int:alerta_id>/escalar', methods=['POST'])
@login_required
def escalar_alerta(ficha_id, alerta_id):
    ficha = _ficha_autorizada(ficha_id)
    alerta = db.session.get(Alerta, alerta_id)
    if not ficha or not alerta or alerta.ficha_id != ficha_id:
        flash('Caso no encontrado.', 'error')
        return redirect(url_for('instructor.fichas'))
    if alerta.estado != 'activa':
        flash('Solo se pueden escalar casos que siguen activos.', 'warning')
        return redirect(url_for('seguimiento.casos_seguimiento', ficha_id=ficha_id))
    alerta.estado = 'escalada_comite'
    alerta.fecha_escalada = datetime.utcnow()
    alerta.escalada_por = current_user.id
    if not alerta.aprendiz_id:
        db.session.commit()
        flash('El caso quedó escalado al comité.', 'warning')
        return redirect(url_for('seguimiento.casos_seguimiento', ficha_id=ficha_id))
    return _abrir_expediente_comite(ficha, alerta.aprendiz, 'El caso quedó escalado')


def _abrir_expediente_comite(ficha, aprendiz, prefijo):
    """Lleva al expediente de comité del aprendiz (nuevo borrador o el que ya está en curso)."""
    from app.services.remisiones_comite_apertura import abrir_borrador_para

    try:
        remision, creada = abrir_borrador_para(ficha, aprendiz, current_user.id)
        db.session.commit()
    except ReglaDebidoProceso as error:
        db.session.rollback()
        flash(str(error), 'error')
        return redirect(url_for('seguimiento.casos_seguimiento', ficha_id=ficha.id))
    if creada:
        flash(f'{prefijo}. Se abrió el borrador del informe con las causales detectadas: revíselo y radíquelo.',
              'success')
    else:
        flash(f'{prefijo}. El aprendiz ya tenía una remisión en curso; se abre su expediente.', 'info')
    return redirect(url_for('comite_remision.remision', remision_id=remision.id))


@seguimiento_bp.route('/fichas/<int:ficha_id>/planes-mejoramiento', methods=['GET', 'POST'])
@login_required
def gestionar_planes(ficha_id):
    ficha = _ficha_autorizada(ficha_id)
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
        if not aprendiz_id or not actividades:
            flash('Debes seleccionar un aprendiz y describir las actividades.', 'error')
            return redirect(destino_next or url_for('seguimiento.gestionar_planes', ficha_id=ficha_id))
        aprendiz = db.session.get(Aprendiz, aprendiz_id)
        if not aprendiz or aprendiz.ficha_id != ficha_id:
            flash('El aprendiz seleccionado no pertenece a esta ficha.', 'error')
            return redirect(destino_next or url_for('seguimiento.gestionar_planes', ficha_id=ficha_id))
        if alerta_id:
            alerta = db.session.get(Alerta, alerta_id)
            if not alerta or alerta.ficha_id != ficha_id or (
                alerta.aprendiz_id and alerta.aprendiz_id != aprendiz_id
            ):
                flash('La alerta seleccionada no pertenece al aprendiz ni a la ficha.', 'error')
                return redirect(destino_next or url_for('seguimiento.gestionar_planes', ficha_id=ficha_id))
        if tarea_id:
            tarea = db.session.get(Tarea, tarea_id)
            if not tarea or tarea.ficha_id != ficha_id:
                flash('La tarea seleccionada no pertenece a esta ficha.', 'error')
                return redirect(destino_next or url_for('seguimiento.gestionar_planes', ficha_id=ficha_id))
        fecha_limite = None
        if fecha_limite_str:
            try:
                fecha_limite = datetime.strptime(fecha_limite_str, '%Y-%m-%d')
            except ValueError:
                flash('Fecha límite no válida.', 'error')
                return redirect(destino_next or url_for('seguimiento.gestionar_planes', ficha_id=ficha_id))
        try:
            plan = crear_plan_mejoramiento(
                aprendiz_id, ficha_id, current_user.id, actividades, fecha_limite, alerta_id,
                tarea_id=tarea_id, fase=request.form.get('fase') or None,
            )
        except ValueError as error:
            db.session.rollback()
            flash(str(error), 'error')
            return redirect(destino_next or url_for('seguimiento.gestionar_planes', ficha_id=ficha_id))
        for advertencia in getattr(plan, 'advertencias', []):
            flash(advertencia, 'warning')
        flash('Plan de mejoramiento creado. El aprendiz recibirá una notificación.', 'success')
        return redirect(destino_next or url_for('seguimiento.casos_seguimiento', ficha_id=ficha_id))
    vencer_planes_pendientes(ficha_id=ficha_id)
    planes = PlanMejoramiento.query.filter_by(ficha_id=ficha_id).order_by(
        PlanMejoramiento.fecha_creacion.desc()
    ).all()
    aprendices = sorted(
        (ap for ap in (ficha.aprendices if ficha else []) if ap.en_formacion),
        key=lambda ap: ap.nombre_completo.lower(),
    )
    casos_activos = [
        {'aprendiz': alertas[0].aprendiz, 'alertas': alertas}
        for alertas in obtener_casos(ficha_id)
        if alertas and alertas[0].aprendiz
    ]
    fecha_limite_sugerida = (datetime.utcnow().date() + timedelta(days=15)).isoformat()
    tareas_ficha = Tarea.query.filter_by(ficha_id=ficha_id).order_by(Tarea.fecha_limite.desc()).all()
    aprendiz_preseleccionado = request.args.get('aprendiz_id', type=int)
    tarea_preseleccionada_id = request.args.get('tarea_id', type=int)
    nota_id = request.args.get('nota_id', type=int)
    tarea_preseleccionada = Tarea.query.filter_by(
        id=tarea_preseleccionada_id, ficha_id=ficha_id,
    ).first() if tarea_preseleccionada_id else None
    actividades_sugeridas = ''
    if tarea_preseleccionada:
        actividades_sugeridas = (
            f'Desarrollar y presentar la evidencia correspondiente a la actividad "{tarea_preseleccionada.titulo}". '
            'Demostrar el logro del resultado de aprendizaje asociado conforme a los criterios de evaluación.'
        )
    elif nota_id and aprendiz_preseleccionado:
        nota_origen = db.session.get(NotaObservador, nota_id)
        if nota_origen and nota_origen.ficha_id == ficha_id and nota_origen.aprendiz_id == aprendiz_preseleccionado:
            actividades_sugeridas = (
                f'Plan de mejoramiento derivado de la observación del {nota_origen.fecha:%d/%m/%Y} '
                f'({nota_origen.etiqueta_categoria}): {nota_origen.descripcion}'
            )
    notas_observador = []
    if aprendiz_preseleccionado:
        notas_observador = (
            NotaObservador.query
            .options(joinedload(NotaObservador.autor))
            .filter_by(ficha_id=ficha_id, aprendiz_id=aprendiz_preseleccionado)
            .filter(NotaObservador.tipo.in_((TIPO_NEGATIVA, TIPO_POSITIVA)))
            .order_by(NotaObservador.fecha.desc(), NotaObservador.id.desc())
            .all()
        )
    return render_template('planes_mejoramiento.html', ficha=ficha, planes=planes,
                           aprendices=aprendices, casos_activos=casos_activos,
                           tareas_ficha=tareas_ficha,
                           tarea_preseleccionada=tarea_preseleccionada,
                           actividades_sugeridas=actividades_sugeridas,
                           notas_observador=notas_observador,
                           aprendiz_preseleccionado=aprendiz_preseleccionado,
                           fecha_limite_sugerida=fecha_limite_sugerida,
                           resumen_planes=resumen_planes(planes),
                           estados_plan=ESTADOS_PLAN,
                           fases_proyecto=ETIQUETAS_FASE)


@seguimiento_bp.route('/fichas/<int:ficha_id>/planes/<int:plan_id>/cumplir', methods=['POST'])
@login_required
def cumplir_plan(ficha_id, plan_id):
    ficha = _ficha_autorizada(ficha_id)
    if not ficha:
        flash('Ficha no encontrada.', 'error')
        return redirect(url_for('instructor.fichas'))
    plan_existente = db.session.get(PlanMejoramiento, plan_id)
    if not plan_existente or plan_existente.ficha_id != ficha_id:
        flash('Plan no encontrado para esta ficha.', 'error')
        return redirect(url_for('seguimiento.gestionar_planes', ficha_id=ficha_id))
    if plan_existente.estado == 'pendiente' and not plan_existente.evidencia_url:
        flash('El aprendiz aún no ha enviado evidencia. Revísala antes de marcar el plan como cumplido.', 'warning')
        return redirect(f"{url_for('seguimiento.gestionar_planes', ficha_id=ficha_id)}#plan-{plan_id}")
    if request.form.get('observaciones_instructor', '').strip():
        plan_existente.observaciones_instructor = request.form['observaciones_instructor'].strip()
        db.session.commit()
    plan = cumplir_plan_mejoramiento(plan_id)
    if plan:
        flash('Plan de mejoramiento marcado como cumplido.', 'success')
    else:
        flash('Plan no encontrado o ya fue cerrado.', 'error')
    return redirect(f"{url_for('seguimiento.gestionar_planes', ficha_id=ficha_id)}#plan-{plan_id}")


@seguimiento_bp.route('/fichas/<int:ficha_id>/planes/<int:plan_id>/devolver', methods=['POST'])
@login_required
def devolver_plan(ficha_id, plan_id):
    ficha = _ficha_autorizada(ficha_id)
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
    return redirect(f"{url_for('seguimiento.gestionar_planes', ficha_id=ficha_id)}#plan-{plan.id}")


@seguimiento_bp.route('/fichas/<int:ficha_id>/planes/<int:plan_id>/editar', methods=['POST'])
@login_required
def editar_plan(ficha_id, plan_id):
    ficha = _ficha_autorizada(ficha_id)
    plan = db.session.get(PlanMejoramiento, plan_id)
    if not ficha or not plan or plan.ficha_id != ficha_id:
        flash('Plan no encontrado para esta ficha.', 'error')
        return redirect(url_for('instructor.fichas'))
    fecha_limite_str = (request.form.get('fecha_limite') or '').strip()
    try:
        fecha_limite = datetime.strptime(fecha_limite_str, '%Y-%m-%d') if fecha_limite_str else None
    except ValueError:
        flash('Fecha límite no válida.', 'error')
        return redirect(f"{url_for('seguimiento.gestionar_planes', ficha_id=ficha_id)}#plan-{plan.id}")
    try:
        editar_plan_mejoramiento(
            plan,
            request.form.get('actividades'),
            fecha_limite,
            fase=request.form.get('fase') or None,
        )
    except ReglaDebidoProceso as error:
        db.session.rollback()
        flash(str(error), 'error')
    else:
        flash('Plan de mejoramiento actualizado.', 'success')
    return redirect(f"{url_for('seguimiento.gestionar_planes', ficha_id=ficha_id)}#plan-{plan.id}")


@seguimiento_bp.route('/fichas/<int:ficha_id>/planes/<int:plan_id>/anular', methods=['POST'])
@login_required
def anular_plan(ficha_id, plan_id):
    ficha = _ficha_autorizada(ficha_id)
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
    return redirect(f"{url_for('seguimiento.gestionar_planes', ficha_id=ficha_id)}#plan-{plan.id}")


@seguimiento_bp.route('/fichas/<int:ficha_id>/planes/<int:plan_id>/remitir-comite', methods=['POST'])
@login_required
def remitir_plan_comite(ficha_id, plan_id):
    ficha = _ficha_autorizada(ficha_id)
    plan = db.session.get(PlanMejoramiento, plan_id)
    if not ficha or not plan or plan.ficha_id != ficha_id:
        flash('Plan no encontrado para esta ficha.', 'error')
        return redirect(url_for('instructor.fichas'))
    try:
        remitir_plan_vencido_a_comite(plan, ficha, current_user.id)
    except ReglaDebidoProceso as error:
        db.session.rollback()
        flash(str(error), 'error')
        return redirect(f"{url_for('seguimiento.gestionar_planes', ficha_id=ficha_id)}#plan-{plan.id}")
    return _abrir_expediente_comite(ficha, plan.aprendiz, 'Incumplimiento del plan remitido a comité')


@seguimiento_bp.route('/fichas/<int:ficha_id>/planes/<int:plan_id>/constancia.pdf')
@login_required
def descargar_constancia_plan(ficha_id, plan_id):
    ficha = _ficha_autorizada(ficha_id)
    plan = db.session.get(PlanMejoramiento, plan_id)
    if not ficha or not plan or plan.ficha_id != ficha_id:
        flash('Plan no encontrado para esta ficha.', 'error')
        return redirect(url_for('instructor.fichas'))
    llamados_previos = LlamadoAtencion.query.filter_by(
        ficha_id=ficha_id, aprendiz_id=plan.aprendiz_id
    ).filter(LlamadoAtencion.anulado_en.is_(None)).all()
    pdf = generar_constancia_plan_pdf(ficha, plan, llamados_previos=llamados_previos)
    return send_file(
        pdf,
        mimetype='application/pdf',
        as_attachment=True,
        download_name=f'plan_mejoramiento_{ficha.codigo}_{plan.aprendiz.documento}_{plan.id}.pdf',
    )


@seguimiento_bp.route('/fichas/<int:ficha_id>/alertas/auto-evaluar', methods=['POST'])
@login_required
def auto_evaluar_ficha(ficha_id):
    ficha = _ficha_autorizada(ficha_id)
    if not ficha:
        flash('Ficha no encontrada.', 'error')
        return redirect(url_for('instructor.fichas'))
    actualizar_alertas_ficha(ficha_id)
    flash('Revisión automática ejecutada. Alertas y casos actualizados según el Acuerdo 009 de 2024.', 'success')
    return redirect(url_for('seguimiento.casos_seguimiento', ficha_id=ficha_id))


@seguimiento_bp.route('/fichas/<int:ficha_id>/casos/<int:aprendiz_id>/reporte-comite')
@login_required
def reporte_comite(ficha_id, aprendiz_id):
    ficha = _ficha_autorizada(ficha_id)
    aprendiz = db.session.get(Aprendiz, aprendiz_id)
    if not ficha or not aprendiz or aprendiz.ficha_id != ficha_id:
        flash('Caso no encontrado.', 'error')
        return redirect(url_for('instructor.fichas'))
    alertas = Alerta.query.filter_by(ficha_id=ficha_id, aprendiz_id=aprendiz_id).order_by(
        Alerta.fecha_generada.asc()
    ).all()
    timeline = obtener_linea_tiempo(aprendiz_id, ficha_id)
    return _generar_reporte_comite(ficha, aprendiz, alertas, timeline)


def _secciones_debido_proceso(ficha, aprendiz, alertas, estilos, estilo_celda, ancho_util):
    """Normas, medidas previas, plazos y citación del Art. 51 del Acuerdo 009 de 2024."""
    from reportlab.lib import colors
    from reportlab.platypus import Paragraph, Spacer, Table, TableStyle

    from app.services.debido_proceso import TIPOS_LLAMADO, armar_expediente

    exp = armar_expediente(ficha, aprendiz, alertas)
    estilo_tabla = TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#2d8600')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 8),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#dddddd')),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
    ])
    elementos = [Spacer(1, 12), Paragraph('Normas del reglamento que sustentan el caso', estilos['Heading2'])]
    filas = [['Referencia y página', 'Qué establece']]
    for f in exp['fundamentos']:
        filas.append([Paragraph(escape(f['referencia']), estilo_celda), Paragraph(escape(f['cita']), estilo_celda)])
    tabla = Table(filas, colWidths=[ancho_util * 0.4, ancho_util * 0.6], repeatRows=1)
    tabla.setStyle(estilo_tabla)
    elementos += [tabla, Spacer(1, 12), Paragraph('Medidas formativas previas', estilos['Heading2'])]
    filas = [['Fecha', 'Medida', 'Descripción']]
    for llamado in exp['llamados']:
        filas.append([
            llamado.fecha.strftime('%d/%m/%Y'),
            f'Llamado {TIPOS_LLAMADO[llamado.tipo].lower()} {llamado.numero}',
            Paragraph(escape(llamado.descripcion), estilo_celda),
        ])
    for plan in exp['planes']:
        filas.append([
            plan.fecha_creacion.strftime('%d/%m/%Y'), f'Plan de mejoramiento ({plan.estado})',
            Paragraph(escape(plan.actividades), estilo_celda),
        ])
    if len(filas) == 1:
        filas.append(['—', 'Sin registros', Paragraph('No hay llamados de atención ni planes registrados.', estilo_celda)])
    tabla = Table(filas, colWidths=[ancho_util * 0.15, ancho_util * 0.25, ancho_util * 0.6], repeatRows=1)
    tabla.setStyle(estilo_tabla)
    plazos = exp['plazos']
    elementos += [
        tabla, Spacer(1, 12),
        Paragraph('Plazos del procedimiento (Art. 51, págs. 43-44)', estilos['Heading2']),
        Paragraph(
            f"Tipo de falta: <b>{exp['tipo_falta']}</b>. Si el informe se radica el "
            f"{plazos['fecha_informe']:%d/%m/%Y}, la citación debe hacerse a más tardar el "
            f"{plazos['citacion_limite']:%d/%m/%Y} (3 días hábiles) y la sesión del comité a más "
            f"tardar el {plazos['sesion_limite']:%d/%m/%Y} (10 días hábiles).",
            estilo_celda,
        ),
        Spacer(1, 8),
        Paragraph('Contenido mínimo de la citación (Art. 51, num. 2, pág. 44)', estilos['Heading2']),
    ]
    elementos += [Paragraph(escape(item), estilo_celda) for item in exp['contenido_citacion']]
    return elementos


def _generar_reporte_comite(ficha, aprendiz, alertas, timeline):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    from reportlab.lib.enums import TA_CENTER

    salida = io.BytesIO()
    doc = SimpleDocTemplate(salida, pagesize=letter, rightMargin=40, leftMargin=40, topMargin=40, bottomMargin=40)
    estilos = getSampleStyleSheet()
    estilos['Title'].alignment = TA_CENTER
    estilos['Normal'].alignment = TA_CENTER
    estilos['Italic'].alignment = TA_CENTER
    estilos['Heading2'].alignment = TA_CENTER
    elementos = [
        Paragraph(f'Borrador para Comité de Evaluación y Seguimiento', estilos['Title']),
        Paragraph(f'Ficha {ficha.codigo} · {ficha.nombre_programa}', estilos['Normal']),
        Spacer(1, 8),
        Paragraph(f'<b>Aprendiz:</b> {aprendiz.nombre_completo}<br/><b>Documento:</b> {aprendiz.documento}', estilos['Normal']),
        Spacer(1, 10),
        Paragraph('Este documento organiza evidencia para revisión humana. No constituye una sanción ni declara deserción.', estilos['Italic']),
        Spacer(1, 12),
        Paragraph('Alertas y decisiones registradas', estilos['Heading2']),
    ]
    datos_alertas = [['Fecha', 'Tipo / nivel', 'Estado', 'Detalle', 'Observaciones']]
    for alerta in alertas:
        detalle_obs = alerta.observaciones or 'Sin observaciones'
        if getattr(alerta, 'fecha_informe_comite', None):
            detalle_obs = f'Informe radicado: {alerta.fecha_informe_comite:%d/%m/%Y}. {detalle_obs}'
        if getattr(alerta, 'acta_comite', None):
            decision = DECISIONES_COMITE.get(alerta.decision_comite or '', alerta.decision_comite or '')
            detalle_obs = f'Acta {alerta.acta_comite} ({decision}). {detalle_obs}'
        datos_alertas.append([
            alerta.fecha_generada.strftime('%d/%m/%Y'),
            f'{alerta.tipo} · {alerta.nivel}',
            alerta.estado,
            alerta.mensaje,
            detalle_obs,
        ])
    ancho_util = doc.width
    tabla_alertas = Table(datos_alertas, colWidths=[ancho_util*0.15, ancho_util*0.15, ancho_util*0.15, ancho_util*0.35, ancho_util*0.20], repeatRows=1, hAlign='CENTER')
    tabla_alertas.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#39A900')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 8),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#dddddd')),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#f9f9f9')]),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
    ]))
    elementos.append(tabla_alertas)
    elementos.append(Spacer(1, 12))
    elementos.append(Paragraph('Línea de tiempo relevante', estilos['Heading2']))
    # Las notas del observador son texto libre y largo. En una celda de tabla
    # una cadena suelta no se parte y se desborda de la columna: cada detalle
    # va como Paragraph para que reportlab lo ajuste al ancho disponible.
    estilo_celda = ParagraphStyle(
        'celda_timeline', parent=estilos['Normal'], fontSize=8, leading=9.5
    )
    datos_timeline = [['Fecha', 'Tipo', 'Evento', 'Detalle']]
    for evento in timeline:
        detalle = evento['detalle'] + (f" · {evento['nota']}" if evento.get('nota') else '')
        datos_timeline.append([
            evento['fecha'].strftime('%d/%m/%Y'),
            evento['tipo'],
            Paragraph(escape(evento['titulo']), estilo_celda),
            Paragraph(escape(detalle), estilo_celda),
        ])
    tabla_timeline = Table(datos_timeline, colWidths=[ancho_util*0.15, ancho_util*0.15, ancho_util*0.35, ancho_util*0.35], repeatRows=1, hAlign='CENTER')
    tabla_timeline.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#2d8600')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 8),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#dddddd')),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#f9f9f9')]),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
    ]))
    elementos.append(tabla_timeline)
    elementos.extend(_secciones_debido_proceso(ficha, aprendiz, alertas, estilos, estilo_celda, ancho_util))
    doc.build(elementos)
    salida.seek(0)
    return send_file(
        salida, mimetype='application/pdf', as_attachment=True,
        download_name=f'borrador_comite_{ficha.codigo}_{aprendiz.documento}.pdf',
    )


@aprendiz_seguimiento_bp.route('/<int:ficha_id>/notificaciones')
def notificaciones_aprendiz(ficha_id):
    from app.features.experiencia_aprendiz.notifications import organizar_notificaciones
    from app.features.experiencia_aprendiz.service import leer_experiencia

    aprendiz = aprendiz_de_sesion(ficha_id)
    ficha = db.session.get(Ficha, ficha_id)
    if not ficha or not aprendiz or not aprendiz.activo:
        flash('Inicia sesión en tu ficha para consultar las notificaciones.', 'error')
        return redirect(url_for('aprendiz.vista_aprendiz', ficha_id=ficha_id))
    notificaciones = Notificacion.query.filter_by(
        destinatario_tipo='aprendiz', destinatario_id=aprendiz.id, ficha_id=ficha_id
    ).order_by(Notificacion.fecha_creada.desc(), Notificacion.id.desc()).all()
    modo = leer_experiencia(aprendiz.id)['preferences']['notificationMode']
    respuesta = make_response(render_template(
        'notificaciones.html', notificaciones=notificaciones, aprendiz=aprendiz,
        ficha=ficha, centro_avisos=organizar_notificaciones(notificaciones, modo, ficha_id),
        notification_cursor=max((item.id for item in notificaciones), default=0),
        push_habilitado=_push_habilitado(),
        vapid_public_key=current_app.config.get('VAPID_PUBLIC_KEY', ''),
    ))
    respuesta.headers['Cache-Control'] = 'private, no-store, max-age=0'
    return respuesta


def _push_habilitado():
    """Expone la clave pública solo cuando el envío está activado con VAPID completo."""
    from app.services.notificaciones_push import configuracion_push_disponible

    return bool(configuracion_push_disponible())


def _aprendiz_activo(ficha_id):
    """Resuelve la identidad del aprendiz exclusivamente desde la sesión."""
    aprendiz = aprendiz_de_sesion(ficha_id)
    if not aprendiz or not aprendiz.activo:
        return None
    return aprendiz


@aprendiz_seguimiento_bp.route('/<int:ficha_id>/notificaciones/nuevas')
def notificaciones_nuevas_aprendiz(ficha_id):
    """Entrega avisos posteriores al cursor sin aceptar una identidad del navegador."""
    aprendiz = _aprendiz_activo(ficha_id)
    if not aprendiz:
        return jsonify({'notificaciones': []}), 401
    try:
        cursor = int(request.args.get('desde_id', '0'))
    except (TypeError, ValueError):
        return jsonify({'error': 'El cursor de notificaciones no es válido.'}), 400
    if cursor < 0:
        return jsonify({'error': 'El cursor de notificaciones no es válido.'}), 400
    items = Notificacion.query.filter(
        Notificacion.destinatario_tipo == 'aprendiz',
        Notificacion.destinatario_id == aprendiz.id,
        Notificacion.ficha_id == ficha_id,
        Notificacion.id > cursor,
    ).order_by(Notificacion.id).limit(100).all()
    respuesta = jsonify({'notificaciones': [
        {'id': item.id, 'tipo': item.tipo, 'mensaje': item.mensaje, 'url': item.url}
        for item in items
    ]})
    respuesta.headers['Cache-Control'] = 'private, no-store, max-age=0'
    return respuesta


@aprendiz_seguimiento_bp.route('/<int:ficha_id>/notificaciones/suscripcion', methods=['POST', 'DELETE'])
def gestionar_suscripcion_push_aprendiz(ficha_id):
    """Registra o retira la suscripción del aprendiz autenticado por su sesión."""
    aprendiz = _aprendiz_activo(ficha_id)
    if not aprendiz:
        return jsonify({'error': 'Inicia sesión en tu ficha para gestionar los avisos.'}), 401
    if not _push_habilitado():
        return jsonify({'error': 'Los avisos del navegador todavía no están habilitados.'}), 503
    from app.services.notificaciones_push import (
        registrar_suscripcion,
        retirar_suscripcion,
    )

    datos = request.get_json(silent=True)
    if not isinstance(datos, dict):
        datos = {}
    try:
        if request.method == 'POST':
            registrar_suscripcion(aprendiz, ficha_id, datos)
            return jsonify({'ok': True, 'mensaje': 'Los avisos del navegador quedaron activados.'})
        endpoint = datos.get('endpoint')
        if not retirar_suscripcion(aprendiz, ficha_id, endpoint):
            return jsonify({'error': 'No se encontró una suscripción de esta sesión.'}), 404
        return jsonify({'ok': True, 'mensaje': 'Los avisos del navegador quedaron desactivados.'})
    except PermissionError as error:
        db.session.rollback()
        return jsonify({'error': 'Esta suscripción ya está vinculada a otra sesión.'}), 409
    except ValueError as error:
        db.session.rollback()
        return jsonify({'error': 'Los datos de la suscripción no son válidos.'}), 400
    except RuntimeError as error:
        db.session.rollback()
        return jsonify({'error': 'Los avisos del navegador todavía no están habilitados.'}), 503
    except SQLAlchemyError:
        db.session.rollback()
        return jsonify({'error': 'No se pudo guardar la suscripción. Inténtalo de nuevo.'}), 500


@aprendiz_seguimiento_bp.route('/service-worker.js')
def service_worker_aprendiz():
    """Sirve el worker con alcance limitado a las páginas de aprendices."""
    from flask import send_from_directory

    respuesta = make_response(send_from_directory(
        current_app.static_folder, 'js/aprendiz-service-worker.js',
        mimetype='application/javascript',
    ))
    respuesta.headers['Service-Worker-Allowed'] = '/aprendiz/'
    respuesta.headers['Cache-Control'] = 'no-cache'
    return respuesta


@aprendiz_seguimiento_bp.route('/<int:ficha_id>/notificaciones/<int:notificacion_id>/leer', methods=['POST'])
def marcar_notificacion_aprendiz(ficha_id, notificacion_id):
    aprendiz = aprendiz_de_sesion(ficha_id)
    if not aprendiz or not aprendiz.activo:
        return redirect(url_for('aprendiz.vista_aprendiz', ficha_id=ficha_id))
    if request.form.getlist('learner_context') != [str(aprendiz.id)]:
        flash('La sesión cambió de aprendiz. Recarga tus notificaciones antes de continuar.', 'error')
        return redirect(url_for('aprendiz_seguimiento.notificaciones_aprendiz', ficha_id=ficha_id))
    notificacion = Notificacion.query.filter_by(
        id=notificacion_id, destinatario_tipo='aprendiz', destinatario_id=aprendiz.id,
        ficha_id=ficha_id,
    ).first()
    if not notificacion:
        flash('Notificación no encontrada.', 'error')
        return redirect(url_for('aprendiz.vista_aprendiz', ficha_id=ficha_id))
    try:
        if not notificacion.leida:
            notificacion.leida = True
            notificacion.leida_en = datetime.utcnow()
            db.session.commit()
        flash('Notificación marcada como leída.', 'success')
    except SQLAlchemyError:
        db.session.rollback()
        flash('No se pudo guardar la lectura. Vuelve a intentarlo.', 'error')
    return redirect(url_for('aprendiz_seguimiento.notificaciones_aprendiz', ficha_id=ficha_id))


@aprendiz_seguimiento_bp.route('/<int:ficha_id>/notificaciones/leer-todas', methods=['POST'])
def marcar_todas_aprendiz(ficha_id):
    aprendiz = aprendiz_de_sesion(ficha_id)
    if not aprendiz or not aprendiz.activo:
        return redirect(url_for('aprendiz.vista_aprendiz', ficha_id=ficha_id))
    if request.form.getlist('learner_context') != [str(aprendiz.id)]:
        flash('La sesión cambió de aprendiz. Recarga tus notificaciones antes de continuar.', 'error')
        return redirect(url_for('aprendiz_seguimiento.notificaciones_aprendiz', ficha_id=ficha_id))
    try:
        Notificacion.query.filter_by(
            destinatario_tipo='aprendiz', destinatario_id=aprendiz.id,
            ficha_id=ficha_id, leida=False,
        ).update({'leida': True, 'leida_en': datetime.utcnow()}, synchronize_session='fetch')
        db.session.commit()
        flash('Tus notificaciones quedaron marcadas como leídas.', 'success')
    except SQLAlchemyError:
        db.session.rollback()
        flash('No se pudo guardar la lectura. Vuelve a intentarlo.', 'error')
    return redirect(url_for('aprendiz_seguimiento.notificaciones_aprendiz', ficha_id=ficha_id))
