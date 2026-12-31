"""Llamado a lista y modal de asistencia por aprendiz."""
from app.helpers import fecha_hoy_colombia
from datetime import date

from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

import app.routes.instructor as _pkg
from app import db
from app.models.alertas import ConfiguracionAlertas
from app.models.aprendiz import Aprendiz
from app.models.asistencia import (
    CAUSALES_JUSTIFICADAS,
    ESTADOS_ASISTENCIA,
    JustificacionInasistencia,
    RegistroAsistencia,
    SesionAsistencia,
)
from app.models.corte import Corte
from app.models.ficha import Ficha
from app.services.archivos import ArchivoService, nombre_original_desde_ruta, resolver_archivo_subido
from app.services.asistencia import serie_asistencia
from app.services.justificaciones_consultas import contar_justificaciones_pendientes
from app.services.asistencia_vistas import (
    construir_contexto_modal_asistencia,
    procesar_post_asistencia,
)
from app.services.cortes import corte_actual, cortes_visibles
from app.services.permisos import puede_gestionar_asistencia, puede_gestionar_ficha

from . import calcular_semaforo, instructor_bp


@instructor_bp.route('/fichas/<int:ficha_id>/asistencia', methods=['GET', 'POST'])
@login_required
def asistencia(ficha_id):
    ficha = db.session.get(Ficha, ficha_id)
    if not puede_gestionar_ficha(ficha):
        flash('Ficha no encontrada.', 'error')
        return redirect(url_for('instructor.fichas'))

    corte_id = request.values.get('corte_id', type=int)
    corte = corte_actual(ficha_id, corte_id=corte_id)
    if corte_id and not corte:
        flash('El corte no existe o no está compartido contigo.', 'error')
        return redirect(url_for('instructor.asistencia', ficha_id=ficha_id))
    corte_id = corte.id if corte else None
    parametros_corte = {'corte_id': corte_id} if corte_id else {}

    if request.method == 'POST':
        if corte and not puede_gestionar_asistencia(corte, ficha):
            flash('Puedes consultar este corte, pero no está habilitado para modificar la asistencia.', 'error')
            return redirect(url_for('instructor.asistencia', ficha_id=ficha_id, **parametros_corte))
        fecha, mensaje, categoria = procesar_post_asistencia(
            ficha_id, corte_id, request.form, _pkg, getattr(current_user, 'id', None),
        )
        flash(mensaje, categoria)
        if fecha is None:
            return redirect(url_for('instructor.asistencia', ficha_id=ficha_id, **parametros_corte))
        return redirect(url_for('instructor.asistencia', ficha_id=ficha_id, fecha=fecha.isoformat(), **parametros_corte))

    fecha_param = request.args.get('fecha', fecha_hoy_colombia().isoformat())
    jornada_param = (request.args.get('jornada') or '').strip() or None
    consulta_sesion = SesionAsistencia.query.filter_by(ficha_id=ficha_id, fecha=fecha_param)
    if corte_id is not None:
        consulta_sesion = consulta_sesion.filter(SesionAsistencia.corte_id == corte_id)
    if jornada_param:
        consulta_sesion = consulta_sesion.filter(SesionAsistencia.jornada == jornada_param)
    sesion = consulta_sesion.order_by(SesionAsistencia.id.desc()).first()

    registros_map = {r.aprendiz_id: r for r in sesion.registros} if sesion else {}

    consulta_sesiones = SesionAsistencia.query.join(RegistroAsistencia).filter(SesionAsistencia.ficha_id == ficha_id)
    if corte_id is not None:
        consulta_sesiones = consulta_sesiones.filter(SesionAsistencia.corte_id == corte_id)
    sesiones_recientes = consulta_sesiones.distinct().order_by(SesionAsistencia.fecha.desc()).limit(10).all()

    config = ConfiguracionAlertas.query.filter_by(ficha_id=ficha_id).first()
    if not config:
        config = ConfiguracionAlertas(ficha_id=ficha_id)
        db.session.add(config)
        db.session.commit()

    aprendices = Aprendiz.query_llamado_lista(ficha_id).order_by(Aprendiz.apellidos).all()
    stats_map, total_sesiones = calcular_semaforo(ficha_id, aprendices, config, corte_id=corte_id)
    serie = serie_asistencia(ficha_id, corte_id=corte_id)
    try:
        fecha_obj = date.fromisoformat(fecha_param)
    except ValueError:
        fecha_obj = fecha_hoy_colombia()
    justificaciones_sesion_map = {
        j.aprendiz_id: j
        for j in JustificacionInasistencia.query.filter_by(ficha_id=ficha_id, fecha_falta=fecha_obj).all()
    }
    justificaciones_pendientes_count = contar_justificaciones_pendientes(ficha_id)

    from app.models.programacion import JORNADAS
    from app.services.ambientes_catalogo import listar_ambientes
    from app.services.ambientes_horarios import (
        ambiente_hoy_para_ficha,
        detectar_choque_asistencia_en_fecha,
        jornada_actual_colombia,
    )

    ambientes_catalogo = listar_ambientes(incluir_inactivos=False)
    if sesion and sesion.ambiente_id and all(a.id != sesion.ambiente_id for a in ambientes_catalogo):
        from app.models.ambiente import Ambiente
        amb_sesion = db.session.get(Ambiente, sesion.ambiente_id)
        if amb_sesion:
            ambientes_catalogo.append(amb_sesion)
    jornada_sesion = sesion.jornada if (sesion and sesion.jornada) else None
    ambiente_hoy = ambiente_hoy_para_ficha(ficha, fecha_obj, jornada=jornada_sesion)
    jornada_actual = ambiente_hoy['jornada'] or jornada_actual_colombia()
    amb_eval_id = (
        sesion.ambiente_id if (sesion and sesion.ambiente_id)
        else ambiente_hoy.get('ambiente_id')
    )
    alerta_cruce_inicial = (
        detectar_choque_asistencia_en_fecha(amb_eval_id, ficha_id, fecha_obj, jornada_actual)
        if amb_eval_id else {'hay_choque': False, 'mensaje': '', 'alerta_mantenimiento': ''}
    )

    return render_template(
        'asistencia.html',
        ficha=ficha,
        serie_asistencia=serie,
        aprendices=aprendices,
        registros_map=registros_map,
        justificaciones_sesion_map=justificaciones_sesion_map,
        justificaciones_pendientes_count=justificaciones_pendientes_count,
        sesiones_recientes=sesiones_recientes,
        stats_map=stats_map,
        fecha_actual=fecha_param,
        estados_asistencia=ESTADOS_ASISTENCIA,
        causales_justificadas=CAUSALES_JUSTIFICADAS,
        config=config,
        sesion=sesion,
        total_sesiones=total_sesiones,
        cortes=cortes_visibles(ficha_id).order_by(Corte.fecha_inicio.desc(), Corte.id.desc()).all(),
        corte_actual=corte,
        puede_editar_corte=puede_gestionar_asistencia(corte, ficha),
        ambientes_catalogo=ambientes_catalogo,
        ambiente_hoy=ambiente_hoy,
        jornadas=JORNADAS,
        jornada_actual=jornada_actual,
        alerta_cruce_inicial=alerta_cruce_inicial,
    )


@instructor_bp.route('/fichas/<int:ficha_id>/asistencia/aprendiz/<int:aprendiz_id>/modal')
@login_required
def asistencia_aprendiz_modal(ficha_id, aprendiz_id):
    ficha = db.session.get(Ficha, ficha_id)
    aprendiz = db.session.get(Aprendiz, aprendiz_id)
    if not puede_gestionar_ficha(ficha) or not aprendiz or aprendiz.ficha_id != ficha_id:
        return 'Aprendiz no encontrado', 404

    corte_id = request.args.get('corte_id', type=int)
    corte = corte_actual(ficha_id, corte_id=corte_id)
    if corte_id and not corte:
        return 'Corte no encontrado', 404
    corte_id = corte.id if corte else None

    contexto = construir_contexto_modal_asistencia(ficha, aprendiz, corte_id)
    return render_template('instructor/asistencia_modal_aprendiz.html', **contexto)


@instructor_bp.route('/asistencia/<int:registro_id>/soporte')
@login_required
def descargar_soporte_asistencia(registro_id):
    """Permite al instructor descargar el soporte de justificación de un aprendiz."""
    registro = db.session.get(RegistroAsistencia, registro_id)
    if (
        not registro
        or not registro.soporte_url
        or not registro.sesion
        or not registro.aprendiz
        or registro.aprendiz.ficha_id != registro.sesion.ficha_id
        or not puede_gestionar_ficha(registro.sesion.ficha)
    ):
        abort(404)

    try:
        raiz, relativa, _ = resolver_archivo_subido(registro.soporte_url)
    except FileNotFoundError:
        abort(404)

    return ArchivoService.enviar(
        raiz,
        relativa,
        nombre_descarga=(
            f'{registro.aprendiz.documento}_soporte_{registro.id}_'
            f'{nombre_original_desde_ruta(registro.soporte_url)}'
        ),
    )
