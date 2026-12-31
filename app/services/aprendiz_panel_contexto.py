"""Construcción del contexto del panel principal del aprendiz."""

from __future__ import annotations
from app.helpers import fecha_hoy_colombia

import calendar as cal
from datetime import datetime, timedelta

from flask import current_app
from sqlalchemy.orm import joinedload

from app import db
from app.models.alertas import Alerta, ConfiguracionAlertas, LlamadoAtencion, Notificacion, PlanMejoramiento
from app.models.aseo import TurnoAseo
from app.models.asistencia import CAUSALES_JUSTIFICADAS, RegistroAsistencia, SesionAsistencia
from app.models.grupo import Grupo
from app.models.insignia import Insignia, InsigniaOtorgada
from app.models.juicio import JuicioEvaluativo
from app.models.observador import NotaObservador
from app.services.aseo import resumen_aprendiz
from app.services.asistencia import (
    conteo_asistencia_aprendiz,
    mapa_asistencia_por_fecha,
    nivel_por_faltas,
    resumen_asistencia_aprendiz,
)
from app.services.cronograma import obtener_cronograma
from app.services.evidencias_aprendiz import contar_evidencias_pendientes, saludo_por_hora, tareas_del_aprendiz
from app.services.juicios_aprendiz import analizar_juicios, deduplicar_juicios
from app.services.permisos import aprendiz_puede_escribir
from app.services.ranking import calcular_ranking, mensaje_motivacional
from app.services.trabajos_grupales import obtener_trabajos_grupales


def _cargar_insignias_aprendiz(ficha_id, aprendiz_id):
    otorgamientos = InsigniaOtorgada.query.join(Insignia).filter(
        InsigniaOtorgada.aprendiz_id == aprendiz_id,
        Insignia.ficha_id == ficha_id,
    ).order_by(InsigniaOtorgada.fecha_obtencion.desc()).all()
    ids_nuevas = {item.id for item in otorgamientos if not item.notificada}
    if ids_nuevas:
        for item in otorgamientos:
            if item.id in ids_nuevas:
                item.notificada = True
        db.session.commit()
        otorgamientos = InsigniaOtorgada.query.join(Insignia).options(
            joinedload(InsigniaOtorgada.insignia)
        ).filter(
            InsigniaOtorgada.aprendiz_id == aprendiz_id,
            Insignia.ficha_id == ficha_id,
        ).order_by(InsigniaOtorgada.fecha_obtencion.desc()).all()
    return otorgamientos, ids_nuevas


def construir_contexto_panel_aprendiz(ficha, aprendiz):
    """Arma el diccionario de contexto para renderizar panel.html."""
    ficha_id = ficha.id
    conteo = conteo_asistencia_aprendiz(ficha_id, aprendiz.id)
    total_sesiones, total_faltas = conteo['total_sesiones'], conteo['total_faltas']
    faltas_no_justificadas, faltas_justificadas = conteo['faltas_no_justificadas'], conteo['faltas_justificadas']
    config = ConfiguracionAlertas.query.filter_by(ficha_id=ficha_id).first()
    nivel_alerta = nivel_por_faltas(faltas_no_justificadas, config)
    asistencia_resumen = resumen_asistencia_aprendiz(total_sesiones, faltas_no_justificadas)
    pct_asistencia = asistencia_resumen['pct']

    otorgamientos, ids_nuevas = _cargar_insignias_aprendiz(ficha_id, aprendiz.id)
    ids_obtenidas = {item.insignia_id for item in otorgamientos}
    nuevas_insignias = [item for item in otorgamientos if item.id in ids_nuevas]
    catalogo_insignias = Insignia.query.filter_by(ficha_id=ficha_id, activa=True).order_by(Insignia.nombre).all()

    ahora_utc = datetime.utcnow()
    tareas_estado = tareas_del_aprendiz(ficha_id, aprendiz.id, ahora_utc)

    filas_ranking, config_ranking = calcular_ranking(ficha_id)
    fila_propia = next((fila for fila in filas_ranking if fila['aprendiz'].id == aprendiz.id), None)
    ranking_visible = list(filas_ranking[:3])
    if fila_propia and fila_propia not in ranking_visible:
        ranking_visible.append(fila_propia)

    punto_siguiente = None
    if fila_propia and fila_propia['posicion'] > 1:
        anterior = filas_ranking[fila_propia['posicion'] - 2]
        punto_siguiente = max(round(anterior['puntaje_total'] - fila_propia['puntaje_total'] + 0.01, 2), 0.01)

    alertas_activas = Alerta.query.filter_by(
        ficha_id=ficha_id, aprendiz_id=aprendiz.id, estado='activa',
    ).order_by(Alerta.nivel.desc(), Alerta.fecha_generada.desc()).all()
    notificaciones_aprendiz = Notificacion.query.filter_by(
        destinatario_tipo='aprendiz', destinatario_id=aprendiz.id, ficha_id=ficha_id, leida=False,
    ).order_by(Notificacion.fecha_creada.desc()).all()
    notificacion_mas_reciente = Notificacion.query.filter_by(
        destinatario_tipo='aprendiz', destinatario_id=aprendiz.id, ficha_id=ficha_id,
    ).order_by(Notificacion.id.desc()).with_entities(Notificacion.id).first()

    from app.services.notificaciones_push import configuracion_push_disponible
    from app.services.justificaciones_consultas import obtener_contexto_justificaciones_aprendiz
    push_habilitado = configuracion_push_disponible()
    justificaciones_ctx = obtener_contexto_justificaciones_aprendiz(ficha_id, aprendiz.id)
    inasistencias_pendientes = [item['registro'] for item in justificaciones_ctx['justificaciones_por_radicar']]
    notas_observador = (
        NotaObservador.query.options(joinedload(NotaObservador.autor))
        .filter_by(ficha_id=ficha_id, aprendiz_id=aprendiz.id)
        .order_by(NotaObservador.fecha.desc(), NotaObservador.id.desc()).all()
    )
    llamados_atencion = (
        LlamadoAtencion.query.filter_by(ficha_id=ficha_id, aprendiz_id=aprendiz.id)
        .order_by(LlamadoAtencion.fecha.desc(), LlamadoAtencion.id.desc()).all()
    )
    planes_mejoramiento = (
        PlanMejoramiento.query.filter_by(ficha_id=ficha_id, aprendiz_id=aprendiz.id)
        .order_by(PlanMejoramiento.fecha_creacion.desc(), PlanMejoramiento.id.desc()).all()
    )
    aseo = resumen_aprendiz(ficha_id, aprendiz)
    grupo_actual = aprendiz.grupos_asignados.filter(Grupo.activo.is_(True), Grupo.ficha_id == ficha_id).first()
    trabajos_grupo = obtener_trabajos_grupales(aprendiz)

    from app.services.liga_grupos import obtener_liga_grupos, obtener_resumen_escuadron
    liga_grupos = obtener_liga_grupos(ficha_id, aprendiz_id=aprendiz.id)
    mi_escuadron = obtener_resumen_escuadron(ficha_id, aprendiz.id)
    otorgamientos_grupo = []
    if grupo_actual:
        otorgamientos_grupo = (
            InsigniaOtorgada.query.join(Insignia).options(joinedload(InsigniaOtorgada.insignia))
            .filter(InsigniaOtorgada.grupo_id == grupo_actual.id, Insignia.ficha_id == ficha_id)
            .order_by(InsigniaOtorgada.fecha_obtencion.desc()).all()
        )
        for og in otorgamientos_grupo:
            ids_obtenidas.add(og.insignia_id)

    turno_hoy = TurnoAseo.query.filter_by(ficha_id=ficha_id, fecha=fecha_hoy_colombia()).first()
    fecha_inicio_default = fecha_hoy_colombia()
    ultimo_dia_mes = cal.monthrange(fecha_inicio_default.year, fecha_inicio_default.month)[1]
    fecha_fin_default = fecha_inicio_default.replace(day=ultimo_dia_mes)

    registros_calendario = RegistroAsistencia.query.join(SesionAsistencia).filter(
        SesionAsistencia.ficha_id == ficha_id, RegistroAsistencia.aprendiz_id == aprendiz.id,
    ).order_by(SesionAsistencia.fecha.asc(), RegistroAsistencia.id.asc()).all()
    asistencia_calendario = mapa_asistencia_por_fecha(registros_calendario)
    causales = dict(CAUSALES_JUSTIFICADAS)
    for evento in asistencia_calendario.values():
        evento['causal'] = causales.get(evento.pop('causal_justificacion', ''), '')

    juicios_raw = JuicioEvaluativo.query.filter_by(ficha_id=ficha_id, aprendiz_id=aprendiz.id).all()
    juicios = deduplicar_juicios(juicios_raw)
    analisis_juicios = analizar_juicios(juicios)
    stats_juicios = analisis_juicios['stats_juicios']
    competencias_aprendiz_orden = analisis_juicios['competencias']
    cronograma = obtener_cronograma(ficha)

    from app.services.curva_rendimiento import obtener_curva_rendimiento_aprendiz
    from app.services.recomendaciones import (
        es_desempeno_excelente,
        obtener_logros_aprendiz,
        obtener_recomendaciones_aprendiz,
        separar_recomendaciones,
    )
    curva_rendimiento = obtener_curva_rendimiento_aprendiz(ficha_id=ficha_id, aprendiz_id=aprendiz.id, fila_propia=fila_propia)
    recomendaciones_aprendiz = obtener_recomendaciones_aprendiz(ficha_id, aprendiz.id, curva_rendimiento=curva_rendimiento)
    advertencias_rendimiento, recomendaciones_mejora = separar_recomendaciones(recomendaciones_aprendiz)
    resumen_logros = obtener_logros_aprendiz(ficha_id, aprendiz.id)

    saludo_tiempo = saludo_por_hora((datetime.utcnow() - timedelta(hours=5)).hour)
    tareas_pendientes = [t for t in tareas_estado if t['estado'] in ('pendiente', 'correccion', 'vencida')]
    tareas_entregadas = [t for t in tareas_estado if t['estado'] in ('entregada', 'retraso')]
    tareas_pendientes.extend(t for t in trabajos_grupo if t['estado'] in ('pendiente', 'correccion', 'vencida'))
    tareas_entregadas.extend(t for t in trabajos_grupo if t['estado'] in ('entregada', 'retraso'))
    pendientes_futuras = sorted(
        (t for t in tareas_pendientes if t.get('limite_efectivo') and t['limite_efectivo'] >= ahora_utc),
        key=lambda x: x['limite_efectivo'],
    )
    proxima_tarea_urgente = pendientes_futuras[0] if pendientes_futuras else (tareas_pendientes[0] if tareas_pendientes else None)
    dias_proximo_aseo = (aseo['turno_propio'].fecha - fecha_hoy_colombia()).days if (aseo and aseo.get('turno_propio') and aseo['turno_propio'].fecha) else None

    evidencias_pendientes = contar_evidencias_pendientes(tareas_estado, trabajos_grupo)
    desempeno_excelente = es_desempeno_excelente(
        nivel_alerta,
        vencidas=sum(1 for t in tareas_estado if t['estado'] == 'vencida'),
        alertas=len(alertas_activas),
        planes=sum(1 for p in planes_mejoramiento if p.estado in ('pendiente', 'requiere_ajustes', 'vencido')),
    )
    resumen_rapido = {
        'saludo': saludo_tiempo,
        'tareas_pendientes_count': evidencias_pendientes['total'],
        'tareas_entregadas_count': len(tareas_entregadas),
        'proxima_tarea': proxima_tarea_urgente,
        'dias_proximo_aseo': dias_proximo_aseo,
        'estado_academico': 'Excelente' if desempeno_excelente else ('En seguimiento' if nivel_alerta == 'amarillo' else ('Riesgo alto' if nivel_alerta == 'rojo' else 'Al día')),
        'estado_badge_class': 'badge-success' if nivel_alerta == 'verde' else ('badge-warning' if nivel_alerta == 'amarillo' else 'badge-danger'),
    }

    from app.services.atencion_service import AtencionService
    from app.features.experiencia_aprendiz.context import construir_experiencia, estado_evidencia
    from app.features.experiencia_aprendiz.service import leer_experiencia, registrar_hitos
    turno_actual = AtencionService.obtener_turno_actual_aprendiz(ficha_id, aprendiz.id)
    for item in tareas_estado:
        item['experience_status'] = estado_evidencia(item)
    total_digitales = sum(
        bool(item['entrega'] and not item['tarea'].es_actividad_clase and not item['entrega'].registrada_por_instructor)
        for item in tareas_estado
    )
    hitos = registrar_hitos(aprendiz.id, total_digitales)
    experiencia = leer_experiencia(aprendiz.id)
    experiencia_data = construir_experiencia(
        tareas_estado, trabajos_grupo, stats_juicios, competencias_aprendiz_orden,
        grupo_actual, experiencia['preferences'], experiencia['revision'], hitos,
    )

    from app.services.ambientes_horarios import ambiente_hoy_para_ficha
    ambiente_hoy = ambiente_hoy_para_ficha(ficha)

    return {
        'ficha': ficha, 'ficha_id': ficha_id, 'aprendiz': aprendiz,
        'ambiente_hoy': ambiente_hoy,
        'experiencia_data': experiencia_data, 'turno_actual': turno_actual,
        'resumen_rapido': resumen_rapido, 'recomendaciones_aprendiz': recomendaciones_aprendiz,
        'resumen_logros': resumen_logros, 'total_sesiones': total_sesiones,
        'total_faltas': total_faltas, 'faltas_no_justificadas': faltas_no_justificadas,
        'faltas_justificadas': faltas_justificadas, 'pct_asistencia': pct_asistencia,
        'sesiones_cumplidas': asistencia_resumen['sesiones_cumplidas'],
        'nivel_alerta': nivel_alerta, 'config_alertas': config,
        'tareas_estado': tareas_estado, 'fila_propia': fila_propia,
        'ranking_visible': ranking_visible, 'total_ranking': len(filas_ranking),
        'punto_siguiente': punto_siguiente, 'config_ranking': config_ranking,
        'mensaje_ranking': mensaje_motivacional(fila_propia) if fila_propia else '',
        'catalogo_insignias': catalogo_insignias, 'ids_obtenidas': ids_obtenidas,
        'nuevas_insignias': nuevas_insignias, 'otorgamientos': otorgamientos,
        'alertas_activas': alertas_activas, 'notas_observador': notas_observador,
        'llamados_atencion': llamados_atencion, 'solo_lectura': not aprendiz_puede_escribir(aprendiz),
        'planes_mejoramiento': planes_mejoramiento, 'notificaciones': notificaciones_aprendiz,
        'notification_cursor': notificacion_mas_reciente[0] if notificacion_mas_reciente else 0,
        'push_habilitado': push_habilitado, 'vapid_public_key': current_app.config.get('VAPID_PUBLIC_KEY', ''),
        'inasistencias_pendientes': inasistencias_pendientes,
        'causales_justificadas': CAUSALES_JUSTIFICADAS,
        'justificaciones_por_radicar': justificaciones_ctx['justificaciones_por_radicar'],
        'justificaciones_historial': justificaciones_ctx['justificaciones_historial'],
        'avisos_anticipados': justificaciones_ctx['avisos_anticipados'],
        'semaforo_desercion': justificaciones_ctx['semaforo_desercion'],
        'dias_plazo_justificacion': justificaciones_ctx['dias_plazo_justificacion'],
        'asistencia_calendario': asistencia_calendario, 'cronograma': cronograma,
        'aseo': aseo, 'turno_hoy': turno_hoy,
        'fecha_inicio_default': fecha_inicio_default, 'fecha_fin_default': fecha_fin_default,
        'stats_juicios': stats_juicios,
        'juicios_pendientes': analisis_juicios['juicios_pendientes'],
        'juicios_aprobados': analisis_juicios['juicios_aprobados'],
        'competencias_aprendiz': competencias_aprendiz_orden, 'juicios': juicios,
        'evaluadores': analisis_juicios['evaluadores'], 'timeline_aprendiz': analisis_juicios['timeline'],
        'instructores_aprendiz': analisis_juicios['instructores'], 'resumen_aprendiz': analisis_juicios['resumen'],
        'grupo_actual': grupo_actual, 'liga_grupos': liga_grupos, 'mi_escuadron': mi_escuadron,
        'otorgamientos_grupo': otorgamientos_grupo, 'trabajos_grupo': trabajos_grupo,
        'curva_rendimiento': curva_rendimiento, 'advertencias_rendimiento': advertencias_rendimiento,
        'recomendaciones_mejora': recomendaciones_mejora, 'evidencias_pendientes': evidencias_pendientes,
        'desempeno_excelente': desempeno_excelente,
    }
