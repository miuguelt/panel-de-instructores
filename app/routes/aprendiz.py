from datetime import timedelta

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, session, url_for

from app import db, limiter
from app.models.alertas import ConfiguracionAlertas, PlanMejoramiento
from app.models.aprendiz import Aprendiz
from app.models.ficha import Ficha
from app.models.insignia import Insignia, InsigniaOtorgada
from app.models.juicio import JuicioEvaluativo
from app.models.tarea import Tarea
from app.routes.aprendiz_acciones import registrar_rutas_acciones
from app.routes.aprendiz_asistencia import registrar_ruta_asistencia_aprendiz
from app.routes.aprendiz_descargas import (
    _puede_descargar_archivo,  # noqa: F401 - reexportado para pruebas de acceso
    _resolver_archivo_subido,  # noqa: F401 - reexportado por compatibilidad
    registrar_rutas_descargas,
)
from app.routes.aprendiz_justificaciones import registrar_rutas_justificaciones
from app.services.alertas import (
    actualizar_alertas_ficha,
    crear_recordatorios_aprendiz,
    registrar_notificacion,  # noqa: F401 - usado dinámicamente por mod_aprendiz en procesar_subida_evidencia_plan
    vencer_planes_pendientes,
)
from app.services.aprendiz_entregas import (
    procesar_subida_evidencia,
    procesar_subida_evidencia_plan,
)
from app.services.aprendiz_panel_contexto import construir_contexto_panel_aprendiz
from app.services.aprendiz_reporte_pdf import generar_pdf_reporte_aprendiz
from app.services.asistencia import conteo_asistencia_aprendiz, nivel_por_faltas, resumen_asistencia_aprendiz
from app.services.evidencias_aprendiz import tareas_del_aprendiz
from app.services.juicios_aprendiz import analizar_juicios, deduplicar_juicios
from app.services.permisos import aprendiz_de_sesion, bloquear_escritura_aprendiz_inactivo
from app.services.ranking import actualizar_participacion_ficha  # noqa: F401 - usado por mod_aprendiz

aprendiz_bp = Blueprint('aprendiz', __name__, template_folder='../templates/aprendiz')
aprendiz_bp.before_request(bloquear_escritura_aprendiz_inactivo)

NIVEL_ALERTA_PDF = {'verde': 'Verde (Al Día)', 'amarillo': 'Amarillo (En Riesgo)', 'rojo': 'Rojo (Crítico)'}
ESTADO_EVIDENCIA_PDF = {
    'pendiente': 'Pendiente', 'vencida': 'Vencida', 'correccion': 'Corrección',
    'entregada': 'Entregada', 'retraso': 'Retraso',
}


def verificar_acceso(ficha_id):
    from app.services.aprendiz_auth import verificar_credenciales_aprendiz

    documento = request.form.get('documento') or ''
    pin = request.form.get('pin') or ''
    ficha, aprendiz, error, requiere_activacion = verificar_credenciales_aprendiz(
        ficha_id, documento, pin,
    )
    if error or requiere_activacion:
        return ficha, aprendiz if requiere_activacion else None, error
    session['aprendiz_documento'] = aprendiz.documento
    session['aprendiz_ficha_id'] = ficha_id
    return ficha, aprendiz, None


def _documento_aprendiz_para_ficha(ficha_id):
    """Obtiene la identidad de la sesión; un documento del formulario no la crea ni la cambia."""
    documento_formulario = (request.form.get('documento') or '').strip()
    documento_sesion = (session.get('aprendiz_documento') or '').strip()
    if session.get('aprendiz_ficha_id') != ficha_id or not documento_sesion:
        return None
    if documento_formulario and documento_formulario != documento_sesion:
        return None
    return documento_sesion


@aprendiz_bp.route('/<int:ficha_id>', methods=['GET', 'POST'])
@limiter.limit('30 per minute')
def vista_aprendiz(ficha_id):
    if request.method == 'POST':
        ficha, aprendiz, error = verificar_acceso(ficha_id)
        if error:
            flash(error, 'error')
            return render_template('acceso.html', ficha=ficha, ficha_id=ficha_id)
        if aprendiz and not aprendiz.tiene_pin:
            session.pop('aprendiz_documento', None)
            session.pop('aprendiz_ficha_id', None)
            session['aprendiz_activacion_id'] = aprendiz.id
            session['aprendiz_activacion_ficha_id'] = ficha_id
            return redirect(url_for('aprendiz.activar_acceso', ficha_id=ficha_id))
        return redirect(url_for('aprendiz.panel', ficha_id=ficha_id))

    session.pop('aprendiz_documento', None)
    session.pop('aprendiz_ficha_id', None)
    session.pop('aprendiz_activacion_id', None)
    session.pop('aprendiz_activacion_ficha_id', None)
    ficha = db.session.get(Ficha, ficha_id)
    return render_template('acceso.html', ficha=ficha, ficha_id=ficha_id)


@aprendiz_bp.route('/<int:ficha_id>/activar', methods=['GET', 'POST'])
@limiter.limit('20 per minute')
def activar_acceso(ficha_id):
    from app.services.aprendiz_auth import activar_acceso_aprendiz

    aprendiz_id = session.get('aprendiz_activacion_id')
    if not aprendiz_id or session.get('aprendiz_activacion_ficha_id') != ficha_id:
        flash('Ingresa tu documento para iniciar la activación de tu acceso.', 'info')
        return redirect(url_for('aprendiz.vista_aprendiz', ficha_id=ficha_id))

    ficha = db.session.get(Ficha, ficha_id)
    aprendiz = db.session.get(Aprendiz, aprendiz_id)
    if not ficha or not aprendiz or aprendiz.ficha_id != ficha_id or aprendiz.tiene_pin:
        session.pop('aprendiz_activacion_id', None)
        session.pop('aprendiz_activacion_ficha_id', None)
        return redirect(url_for('aprendiz.vista_aprendiz', ficha_id=ficha_id))

    if request.method == 'POST':
        errores = activar_acceso_aprendiz(
            aprendiz,
            request.form.get('pin'),
            request.form.get('pin_confirmacion'),
            request.form.get('acepto_habeas_data') == '1',
            request.form.get('acudiente_nombre'),
            request.form.get('acudiente_documento'),
        )
        if errores:
            for err in errores:
                flash(err, 'error')
            return render_template('activar.html', ficha=ficha, aprendiz=aprendiz)
        db.session.commit()
        session.pop('aprendiz_activacion_id', None)
        session.pop('aprendiz_activacion_ficha_id', None)
        session['aprendiz_documento'] = aprendiz.documento
        session['aprendiz_ficha_id'] = ficha_id
        flash('Tu PIN personal quedó activo.', 'success')
        return redirect(url_for('aprendiz.panel', ficha_id=ficha_id))

    return render_template('activar.html', ficha=ficha, aprendiz=aprendiz)


@aprendiz_bp.route('/<int:ficha_id>/panel')
@limiter.limit('60 per minute')
def panel(ficha_id):
    if 'documento' in request.args:
        return redirect(url_for('aprendiz.panel', ficha_id=ficha_id))

    ficha = db.session.get(Ficha, ficha_id)
    if not ficha:
        flash('Ficha no encontrada.', 'error')
        return redirect(url_for('aprendiz.vista_aprendiz', ficha_id=ficha_id))

    aprendiz = aprendiz_de_sesion(ficha_id)
    if not aprendiz:
        flash('Documento no valido para esta ficha.', 'error')
        return redirect(url_for('aprendiz.vista_aprendiz', ficha_id=ficha_id))

    try:
        if current_app.config.get('IMPORTACIONES_ASINCRONAS'):
            from app.services.importacion_jobs import encolar_indicadores_ficha
            encolar_indicadores_ficha(ficha_id, ficha.instructor_id, intervalo_minimo=timedelta(minutes=10))
        else:
            actualizar_alertas_ficha(ficha_id)
            crear_recordatorios_aprendiz(ficha_id, aprendiz.id)
            vencer_planes_pendientes(ficha_id=ficha_id)
    except Exception:
        db.session.rollback()
        current_app.logger.exception('No fue posible actualizar las alertas del panel del aprendiz.')

    contexto = construir_contexto_panel_aprendiz(ficha, aprendiz)
    return render_template('panel.html', **contexto)


def _generar_pdf_reporte_aprendiz(*args, **kwargs):
    return generar_pdf_reporte_aprendiz(*args, **kwargs)


@aprendiz_bp.route('/<int:ficha_id>/descargar-reporte')
@limiter.limit('10 per minute')
def descargar_reporte(ficha_id):
    ficha = db.session.get(Ficha, ficha_id)
    if not ficha:
        abort(404)
    aprendiz = aprendiz_de_sesion(ficha_id)
    if not aprendiz:
        abort(404)

    conteo = conteo_asistencia_aprendiz(ficha_id, aprendiz.id)
    total_sesiones, total_faltas = conteo['total_sesiones'], conteo['total_faltas']
    faltas_no_justificadas, faltas_justificadas = conteo['faltas_no_justificadas'], conteo['faltas_justificadas']
    pct_asistencia = resumen_asistencia_aprendiz(total_sesiones, faltas_no_justificadas)['pct'] or 0
    config = ConfiguracionAlertas.query.filter_by(ficha_id=ficha_id).first()
    nivel_alerta = NIVEL_ALERTA_PDF[nivel_por_faltas(faltas_no_justificadas, config)]

    tareas_estado = [
        {'tarea': item['tarea'].titulo, 'estado': ESTADO_EVIDENCIA_PDF[item['estado']],
         'calificacion': item['entrega'].calificacion if item['entrega'] and item['entrega'].calificacion else 'N/A'}
        for item in tareas_del_aprendiz(ficha_id, aprendiz.id)
    ]
    analisis = analizar_juicios(deduplicar_juicios(
        JuicioEvaluativo.query.filter_by(ficha_id=ficha_id, aprendiz_id=aprendiz.id).all()
    ))
    otorgamientos = InsigniaOtorgada.query.join(Insignia).filter(
        InsigniaOtorgada.aprendiz_id == aprendiz.id, Insignia.ficha_id == ficha_id,
    ).order_by(InsigniaOtorgada.fecha_obtencion.desc()).all()

    return _generar_pdf_reporte_aprendiz(
        ficha, aprendiz, total_sesiones, total_faltas, faltas_justificadas,
        faltas_no_justificadas, pct_asistencia, nivel_alerta, tareas_estado,
        analisis['stats_juicios'], analisis['competencias'], otorgamientos,
    )


@aprendiz_bp.route('/<int:ficha_id>/subir-evidencia/<int:tarea_id>', methods=['POST'])
@limiter.limit('10 per minute')
def subir_evidencia(ficha_id, tarea_id):
    import sys
    mod_aprendiz = sys.modules[__name__]
    documento = _documento_aprendiz_para_ficha(ficha_id)
    ficha = db.session.get(Ficha, ficha_id)
    if not ficha:
        flash('Ficha no encontrada.', 'error')
        return redirect(url_for('aprendiz.vista_aprendiz', ficha_id=ficha_id))
    if not documento:
        flash('La identidad del aprendiz no es válida para esta sesión.', 'error')
        return redirect(url_for('aprendiz.vista_aprendiz', ficha_id=ficha_id))
    aprendiz = Aprendiz.query.filter_by(documento=documento, ficha_id=ficha_id).first()
    if not aprendiz:
        flash('Documento no valido.', 'error')
        return redirect(url_for('aprendiz.vista_aprendiz', ficha_id=ficha_id))
    tarea = db.session.get(Tarea, tarea_id)
    if not tarea or tarea.ficha_id != ficha_id:
        flash('Tarea no encontrada.', 'error')
        return redirect(url_for('aprendiz.panel', ficha_id=ficha_id))

    mensaje, categoria = procesar_subida_evidencia(ficha, aprendiz, tarea, request.form, request.files, mod_aprendiz)
    flash(mensaje, categoria)
    return redirect(url_for('aprendiz.panel', ficha_id=ficha_id))


@aprendiz_bp.route('/<int:ficha_id>/subir-evidencia-plan/<int:plan_id>', methods=['POST'])
@limiter.limit('10 per minute')
def subir_evidencia_plan(ficha_id, plan_id):
    import sys
    mod_aprendiz = sys.modules[__name__]
    documento = _documento_aprendiz_para_ficha(ficha_id)
    ficha = db.session.get(Ficha, ficha_id)
    aprendiz = Aprendiz.query.filter_by(documento=documento, ficha_id=ficha_id).first() if documento else None
    plan = db.session.get(PlanMejoramiento, plan_id)
    if not ficha or not aprendiz or not plan or plan.ficha_id != ficha_id or plan.aprendiz_id != aprendiz.id:
        flash('No encontramos ese plan para tu ficha.', 'error')
        return redirect(url_for('aprendiz.vista_aprendiz', ficha_id=ficha_id))

    mensaje, categoria = procesar_subida_evidencia_plan(ficha, aprendiz, plan, request.form, request.files, mod_aprendiz)
    flash(mensaje, categoria)
    return redirect(url_for('aprendiz.panel', ficha_id=ficha_id))


registrar_rutas_descargas(aprendiz_bp)
registrar_rutas_acciones(aprendiz_bp)
registrar_ruta_asistencia_aprendiz(aprendiz_bp)
registrar_rutas_justificaciones(aprendiz_bp)
