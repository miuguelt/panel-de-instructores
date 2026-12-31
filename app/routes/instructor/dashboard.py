"""Panel «Mis fichas» del instructor."""
from datetime import datetime

from flask import (
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import current_user, login_required

from app import db
from app.helpers import utc_now, fecha_hoy_colombia
from app.models.archivo_ficha import (
    TIPO_PLANEACION,
    TIPO_REPORTE_JUICIOS,
)
from app.models.ficha_instructor import OrdenFichaInstructor
from app.services.cronograma import obtener_cronograma
from app.services.estadisticas_fichas import calcular_estadisticas_fichas
from app.services.fases_dashboard import obtener_seguimiento_fases_dashboard
from app.services.prioridad_fichas import ordenar_por_urgencia, resumen_global
from app.services.versiones_archivos import (
    resumenes_ultima_carga_juicios,
    ultimas_versiones_por_fichas,
)

from . import instructor_bp, obtener_fichas


@instructor_bp.route('/')
@login_required
def dashboard():
    ficha_id = request.args.get('ficha_id', type=int)
    if ficha_id:
        return redirect(url_for('instructor.vision_general', ficha_id=ficha_id))
    try:
        return _dashboard_inner()
    except Exception:
        db.session.rollback()
        current_app.logger.exception('Error cargando el dashboard del instructor.')
        flash('Hubo un problema al cargar el panel. Intenta de nuevo.', 'error')
        return render_template('dashboard.html', fichas=[], cronogramas={},
                               estadisticas_fichas={}, estadisticas_extra={},
                               fases_fichas={}, tyt_fichas={},
                               recomendaciones_fichas={}, resumen_hoy=None,
                               ultimas_cargas_juicios={},
                               tiene_orden_personalizado=False)


def _dashboard_inner():
    fichas = obtener_fichas()
    cronogramas = {ficha.id: obtener_cronograma(ficha) for ficha in fichas}

    now = datetime.utcnow()
    # El administrador ve todas las tareas; el instructor, solo las suyas.
    estadisticas_fichas, estadisticas_extra = calcular_estadisticas_fichas(
        fichas, cronogramas, instructor_id=None if current_user.es_coordinacion else current_user.id, ahora=now,
    )

    cache_planeaciones_prog = {}
    versiones_lote = ultimas_versiones_por_fichas(
        [f.id for f in fichas],
        tipos=[TIPO_PLANEACION, TIPO_REPORTE_JUICIOS],
        solo_procesadas=True,
    ) if fichas else {}

    fases_fichas = {
        ficha.id: obtener_seguimiento_fases_dashboard(
            ficha,
            cronogramas[ficha.id],
            hoy=fecha_hoy_colombia(now),
            cache_programa=cache_planeaciones_prog,
            version_plan=versiones_lote.get((ficha.id, TIPO_PLANEACION)),
            version_reporte=versiones_lote.get((ficha.id, TIPO_REPORTE_JUICIOS)),
        )
        for ficha in fichas
    }

    orden_registros = (
        OrdenFichaInstructor.query
        .filter_by(instructor_id=current_user.id)
        .order_by(OrdenFichaInstructor.posicion.asc())
        .all()
    )
    orden_personalizado = {r.ficha_id: r.posicion for r in orden_registros}
    fichas = ordenar_por_urgencia(
        fichas,
        cronogramas,
        estadisticas_extra,
        fases_fichas,
        orden_personalizado=orden_personalizado,
    )
    resumen_hoy = resumen_global(fichas, cronogramas, estadisticas_extra)

    from app.services.recomendaciones import obtener_recomendaciones_ficha

    recomendaciones_fichas = {}
    for ficha in fichas:
        fid = ficha.id
        extra = estadisticas_extra.get(fid, {})
        ctx_recom = {
            'fases_data': fases_fichas.get(fid, {}),
            'cronograma': cronogramas.get(fid, {}),
            'extra': {'top_competencias': extra.get('top_competencias', [])},
        }
        recoms = obtener_recomendaciones_ficha(
            fid,
            instructor_id=current_user.id if getattr(current_user, 'is_authenticated', False) else None,
            ahora=now,
            contexto_precalculado=ctx_recom,
            categorias=['fases_cronograma', 'juicios_evaluativos'],
        )
        recomendaciones_fichas[fid] = recoms

    tyt_fichas = {}
    try:
        from flask import g

        from app.tyt.consulta import obtener_seguimiento_por_fichas
        tyt_fichas = obtener_seguimiento_por_fichas(fichas, hoy=fecha_hoy_colombia(now))
        if not hasattr(g, '_seguimientos_tyt') or g._seguimientos_tyt is None:
            g._seguimientos_tyt = {}
        g._seguimientos_tyt.update(tyt_fichas)
    except Exception:
        current_app.logger.exception('No se pudo precargar seguimiento TyT en dashboard.')

    ultimas_cargas_juicios = resumenes_ultima_carga_juicios(
        [f.id for f in fichas],
        versiones_lote=versiones_lote,
    )

    return render_template('dashboard.html', fichas=fichas, cronogramas=cronogramas,
                           estadisticas_fichas=estadisticas_fichas,
                           estadisticas_extra=estadisticas_extra,
                           fases_fichas=fases_fichas,
                           tyt_fichas=tyt_fichas,
                           recomendaciones_fichas=recomendaciones_fichas,
                           resumen_hoy=resumen_hoy,
                           ultimas_cargas_juicios=ultimas_cargas_juicios,
                           tiene_orden_personalizado=bool(orden_personalizado))


@instructor_bp.route('/fichas/orden', methods=['POST'])
@login_required
def guardar_orden_fichas():
    """Guarda el orden personalizado de las fichas del instructor actual."""
    datos = request.get_json(silent=True)
    if not isinstance(datos, dict) or not isinstance(datos.get('orden'), list):
        return jsonify({'ok': False, 'error': 'Envía una lista válida de fichas para ordenar.'}), 400

    orden_limpio = []
    vistos = set()
    for valor in datos['orden']:
        if isinstance(valor, bool) or not isinstance(valor, int) or valor <= 0:
            return jsonify({'ok': False, 'error': 'Los identificadores de ficha deben ser enteros positivos.'}), 400
        if valor not in vistos:
            vistos.add(valor)
            orden_limpio.append(valor)

    if not orden_limpio:
        return jsonify({'ok': False, 'error': 'La lista de orden no puede estar vacía.'}), 400

    fichas_permitidas = {f.id for f in obtener_fichas()}
    if not set(orden_limpio).issubset(fichas_permitidas):
        return jsonify({'ok': False, 'error': 'No tienes permisos para ordenar una o más fichas indicadas.'}), 403

    try:
        ahora = utc_now()
        OrdenFichaInstructor.query.filter_by(instructor_id=current_user.id).delete()
        for posicion, ficha_id in enumerate(orden_limpio):
            db.session.add(OrdenFichaInstructor(
                instructor_id=current_user.id,
                ficha_id=ficha_id,
                posicion=posicion,
                actualizado_en=ahora,
            ))
        db.session.commit()
    except Exception:
        db.session.rollback()
        current_app.logger.exception('Error guardando el orden personalizado de fichas.')
        return jsonify({'ok': False, 'error': 'No se pudo guardar el orden de las fichas.'}), 500

    return jsonify({'ok': True, 'orden': orden_limpio})


@instructor_bp.route('/fichas/orden', methods=['DELETE'])
@login_required
def restablecer_orden_fichas():
    """Elimina el orden personalizado para volver al orden automático por urgencia."""
    try:
        OrdenFichaInstructor.query.filter_by(instructor_id=current_user.id).delete()
        db.session.commit()
    except Exception:
        db.session.rollback()
        current_app.logger.exception('Error restableciendo el orden de fichas.')
        return jsonify({'ok': False, 'error': 'No se pudo restablecer el orden automático.'}), 500

    return jsonify({'ok': True})


@instructor_bp.route('/planes-mejoramiento')
@login_required
def planes_mejoramiento_abiertos():
    """Bandeja consolidada de planes de mejoramiento abiertos en todas las fichas del instructor."""
    from app.services.alertas_planes import vencer_planes_pendientes
    from app.services.debido_proceso import ETIQUETAS_FASE
    from app.services.estado_ficha import fecha_local
    from app.services.planes_estrategia import (
        ETIQUETAS_SUBESTADO,
        TIPOS_PLAN,
        obtener_planes_abiertos_instructor,
    )

    fichas = obtener_fichas()
    if fichas:
        vencer_planes_pendientes(ficha_ids=[f.id for f in fichas])
    hoy_co = fecha_local(utc_now())
    resultado = obtener_planes_abiertos_instructor(fichas, hoy_co=hoy_co)
    abiertos = resultado['abiertos']
    fichas_con_planes = sorted(
        {item['plan'].ficha for item in abiertos if item['plan'].ficha},
        key=lambda f: str(f.codigo),
    )
    subestados_filtro = {
        clave: ETIQUETAS_SUBESTADO[clave]
        for clave in ('por_revisar', 'vencido_sin_remitir', 'por_vencer', 'requiere_ajustes', 'en_curso')
    }
    return render_template(
        'planes_abiertos.html',
        planes_abiertos=abiertos,
        graficos_planes=resultado['graficos'],
        fichas_con_planes=fichas_con_planes,
        total_fichas=len(fichas),
        tipos_plan=TIPOS_PLAN,
        subestados_filtro=subestados_filtro,
        fases_proyecto=ETIQUETAS_FASE,
    )
