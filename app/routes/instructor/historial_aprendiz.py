"""Historial del aprendiz visto por el instructor."""
from datetime import date, datetime

from flask import (
    flash,
    redirect,
    render_template,
    url_for,
)
from flask_login import login_required
from sqlalchemy import or_, select
from sqlalchemy.orm import joinedload

from app import db
from app.models.alertas import Alerta, PlanMejoramiento
from app.models.aprendiz import Aprendiz
from app.models.asistencia import RegistroAsistencia, SesionAsistencia
from app.models.ficha import Ficha
from app.models.grupo import GrupoAprendiz
from app.models.insignia import Insignia, InsigniaOtorgada
from app.models.juicio import JuicioEvaluativo
from app.models.observador import CATEGORIAS_NOTA, NotaObservador
from app.models.tarea import Tarea
from app.services.aseo import resumen_aprendiz
from app.services.asistencia import (
    conteo_asistencia_aprendiz,
    resumen_asistencia_aprendiz,
)
from app.services.curva_rendimiento import obtener_curva_rendimiento_aprendiz
from app.services.historial_aprendiz_datos import (
    construir_datos_graficos_historial,
    diagnostico_integral_aprendiz,
    grupos_del_aprendiz,
    navegacion_aprendices_ficha,
    tareas_completas_aprendiz,
)
from app.services.juicios_aprendiz import (
    analizar_juicios,
    competencias_por_tipo,
    deduplicar_juicios,
)
from app.services.permisos import (
    puede_gestionar_ficha,
    tareas_visibles,
)
from app.services.ranking import calcular_ranking
from app.services.reporte_aprendiz import (
    detalle_asistencia,
    resumir_seguimiento,
    ultima_actividad,
)

from . import instructor_bp


@instructor_bp.route('/fichas/<int:ficha_id>/aprendices/<int:aprendiz_id>/historial')
@login_required
def historial_aprendiz(ficha_id, aprendiz_id):
    """Reporte integral del aprendiz con gráficos de rendimiento y accesos directos."""
    ficha = db.session.get(Ficha, ficha_id)
    aprendiz = db.session.get(Aprendiz, aprendiz_id)
    if not puede_gestionar_ficha(ficha) or not aprendiz or aprendiz.ficha_id != ficha_id:
        flash('Aprendiz no encontrado.', 'error')
        return redirect(url_for('instructor.aprendices', ficha_id=ficha_id))

    juicios = JuicioEvaluativo.query.filter_by(
        ficha_id=ficha_id, aprendiz_id=aprendiz.id
    ).order_by(JuicioEvaluativo.fecha_juicio.desc(), JuicioEvaluativo.importado_en.desc()).all()

    unicos = deduplicar_juicios(juicios)
    analisis = analizar_juicios(unicos)
    stats_juicios = analisis['stats_juicios']
    competencias_tipo, resumen_tipos = competencias_por_tipo(unicos)

    instructores = {ficha.instructor}
    instructores.update(v.instructor for v in ficha.instructores_asociados if v.instructor)
    instructores = sorted(instructores, key=lambda i: i.nombre)

    conteo = conteo_asistencia_aprendiz(ficha_id, aprendiz.id)
    pct_asistencia = resumen_asistencia_aprendiz(conteo['total_sesiones'], conteo['faltas_no_justificadas'])['pct']

    visibles = tareas_visibles(ficha_id).order_by(Tarea.fecha_limite).all()
    tareas_pack = tareas_completas_aprendiz(ficha_id, aprendiz, visibles)
    tareas_estado = tareas_pack['individuales']
    tareas_grupales = tareas_pack['grupales']
    tareas_resumen = tareas_pack['resumen']

    grupos_aprendiz = select(GrupoAprendiz.grupo_id).where(GrupoAprendiz.aprendiz_id == aprendiz.id)
    otorgamientos = InsigniaOtorgada.query.join(Insignia).filter(
        or_(InsigniaOtorgada.aprendiz_id == aprendiz.id, InsigniaOtorgada.grupo_id.in_(grupos_aprendiz)),
        Insignia.ficha_id == ficha_id,
    ).order_by(InsigniaOtorgada.fecha_obtencion.desc()).all()

    filas_ranking, _ = calcular_ranking(ficha_id)
    ranking = next((fila for fila in filas_ranking if fila['aprendiz'].id == aprendiz.id), None)
    curva_rendimiento = obtener_curva_rendimiento_aprendiz(ficha_id, aprendiz.id, fila_propia=ranking)
    aseo = resumen_aprendiz(ficha_id, aprendiz)

    registros = (
        RegistroAsistencia.query
        .join(SesionAsistencia)
        .options(joinedload(RegistroAsistencia.sesion))
        .filter(SesionAsistencia.ficha_id == ficha_id, RegistroAsistencia.aprendiz_id == aprendiz.id)
        .order_by(SesionAsistencia.fecha.desc())
        .all()
    )
    asistencia = detalle_asistencia(registros)
    registros_asistencia = [
        {
            **fila,
            'registro_id': reg.id,
            'sesion_id': reg.sesion_id,
            'corte_id': reg.sesion.corte_id if reg.sesion else None,
            'fecha_iso': reg.sesion.fecha.isoformat() if reg.sesion and reg.sesion.fecha else None,
        }
        for fila, reg in zip(asistencia['registros'], registros)
    ]

    alertas_aprendiz = Alerta.query.filter_by(ficha_id=ficha_id, aprendiz_id=aprendiz.id).order_by(Alerta.fecha_generada.desc()).all()
    planes_aprendiz = (
        PlanMejoramiento.query
        .options(joinedload(PlanMejoramiento.tarea))
        .filter_by(ficha_id=ficha_id, aprendiz_id=aprendiz.id)
        .order_by(PlanMejoramiento.fecha_creacion.desc())
        .all()
    )
    seguimiento_resumen = resumir_seguimiento(alertas_aprendiz, planes_aprendiz)

    ultima_asistencia = registros[0].sesion.fecha if registros and registros[0].sesion else None
    ultima_entrega = max((i['entrega'].fecha_entrega for i in tareas_estado if i['entrega'] and i['entrega'].fecha_entrega), default=None)
    resumen_reporte = {
        'generado_en': datetime.now(),
        'total_aprendices_ficha': Aprendiz.query_en_formacion(ficha_id).count(),
        'ultima_actividad': ultima_actividad(analisis['resumen']['ultima_evaluacion'], ultima_asistencia, ultima_entrega),
        'ultima_asistencia': ultima_asistencia,
        'ultima_entrega': ultima_entrega,
        'total_registros_asistencia': len(registros),
    }

    notas_observador = (
        NotaObservador.query
        .options(joinedload(NotaObservador.autor))
        .filter_by(ficha_id=ficha_id, aprendiz_id=aprendiz.id)
        .order_by(NotaObservador.fecha.desc(), NotaObservador.id.desc())
        .all()
    )

    graficos_historial = construir_datos_graficos_historial(
        filas_ranking=filas_ranking,
        ranking_propio=ranking,
        stats_juicios=stats_juicios,
        pct_asistencia=pct_asistencia,
        tareas_resumen=tareas_resumen,
        resumen_tipos=resumen_tipos,
        asistencia_mensual=asistencia['mensual'],
        curva_rendimiento=curva_rendimiento,
    )
    diagnostico_integral = diagnostico_integral_aprendiz(
        stats_juicios=stats_juicios,
        pct_asistencia=pct_asistencia,
        tareas_resumen=tareas_resumen,
        seguimiento_resumen=seguimiento_resumen,
        curva_rendimiento=curva_rendimiento,
        faltas_injustificadas=asistencia['faltas_injustificadas'],
    )
    navegacion_aprendices = navegacion_aprendices_ficha(ficha_id, aprendiz.id)
    grupos_detalle = grupos_del_aprendiz(ficha_id, aprendiz.id)

    return render_template(
        'instructor/historial_aprendiz.html',
        ficha=ficha,
        aprendiz=aprendiz,
        notas_observador=notas_observador,
        categorias_observador=CATEGORIAS_NOTA,
        hoy=date.today(),
        juicios=juicios,
        instructores=instructores,
        pct_asistencia=pct_asistencia,
        total_sesiones=conteo['total_sesiones'],
        total_faltas=conteo['total_faltas'],
        tareas_estado=tareas_estado,
        tareas_grupales=tareas_grupales,
        tareas_resumen_grupales=tareas_pack['resumen_grupales'],
        otorgamientos=otorgamientos,
        ranking=ranking,
        curva_rendimiento=curva_rendimiento,
        graficos_historial=graficos_historial,
        diagnostico_integral=diagnostico_integral,
        navegacion_aprendices=navegacion_aprendices,
        grupos_detalle=grupos_detalle,
        aseo=aseo,
        stats_juicios=stats_juicios,
        competencias_por_tipo=competencias_tipo,
        resumen_tipos=resumen_tipos,
        timeline_aprendiz_hist=analisis['timeline'],
        instructores_aprendiz_hist=analisis['instructores'],
        resumen_aprendiz_hist=analisis['resumen'],
        registros_asistencia=registros_asistencia,
        estados_asistencia=asistencia['estados'],
        asistencia_mensual=asistencia['mensual'],
        faltas_injustificadas=asistencia['faltas_injustificadas'],
        faltas_justificadas=asistencia['faltas_justificadas'],
        tareas_resumen=tareas_resumen,
        alertas_aprendiz=alertas_aprendiz,
        planes_aprendiz=planes_aprendiz,
        seguimiento_resumen=seguimiento_resumen,
        resumen_reporte=resumen_reporte,
    )
