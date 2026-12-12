"""Construcción del contexto de la vista de planes de mejoramiento de una ficha."""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy.orm import joinedload

from app import db
from app.models.alertas import Alerta, PlanMejoramiento
from app.models.observador import TIPO_NEGATIVA, TIPO_POSITIVA, NotaObservador
from app.models.tarea import Tarea
from app.services.alertas import obtener_casos, vencer_planes_pendientes
from app.services.debido_proceso import ETIQUETAS_FASE
from app.services.estado_ficha import fecha_local
from app.services.planes_estrategia import (
    ETIQUETAS_SUBESTADO,
    MODALIDADES_CIERRE,
    TIPOS_PLAN,
    TONOS_SUBESTADO,
    diagnostico_debido_proceso_aprendiz,
    dias_restantes_plan,
    es_plan_abierto,
    subestado_operativo_plan,
)
from app.services.seguimiento_planes import ESTADOS_PLAN, resumen_planes


def construir_contexto_planes_ficha(ficha, args):
    """Prepara planes abiertos/cerrados, diagnóstico Art. 46 y gráficos para la plantilla."""
    vencer_planes_pendientes(ficha_id=ficha.id)
    planes = PlanMejoramiento.query.filter_by(ficha_id=ficha.id).order_by(
        PlanMejoramiento.fecha_creacion.desc(), PlanMejoramiento.id.desc()
    ).all()
    aprendices = sorted(
        (ap for ap in (ficha.aprendices if ficha else []) if ap.en_formacion),
        key=lambda ap: ap.nombre_completo.lower(),
    )
    casos_activos = [
        {'aprendiz': alertas[0].aprendiz, 'alertas': alertas}
        for alertas in obtener_casos(ficha.id)
        if alertas and alertas[0].aprendiz
    ]
    hoy_co = fecha_local(datetime.utcnow())
    fecha_limite_sugerida = (hoy_co + timedelta(days=15)).isoformat()
    tareas_ficha = Tarea.query.filter_by(ficha_id=ficha.id).order_by(Tarea.fecha_limite.desc()).all()

    aprendiz_preseleccionado = args.get('aprendiz_id', type=int)
    alerta_preseleccionada_id = args.get('alerta_id', type=int)
    tarea_preseleccionada_id = args.get('tarea_id', type=int)
    nota_id = args.get('nota_id', type=int)
    tarea_preseleccionada = Tarea.query.filter_by(
        id=tarea_preseleccionada_id, ficha_id=ficha.id,
    ).first() if tarea_preseleccionada_id else None

    tipo_sugerido = 'academico'
    if alerta_preseleccionada_id:
        alerta_origen = db.session.get(Alerta, alerta_preseleccionada_id)
        if alerta_origen and alerta_origen.ficha_id == ficha.id and alerta_origen.tipo == 'observador':
            tipo_sugerido = 'disciplinario'

    actividades_sugeridas = ''
    if tarea_preseleccionada:
        actividades_sugeridas = (
            f'Desarrollar y presentar la evidencia correspondiente a la actividad "{tarea_preseleccionada.titulo}". '
            'Demostrar el logro del resultado de aprendizaje asociado conforme a los criterios de evaluación.'
        )
    elif nota_id and aprendiz_preseleccionado:
        nota_origen = db.session.get(NotaObservador, nota_id)
        if nota_origen and nota_origen.ficha_id == ficha.id and nota_origen.aprendiz_id == aprendiz_preseleccionado:
            tipo_sugerido = 'disciplinario' if nota_origen.tipo == TIPO_NEGATIVA else 'academico'
            actividades_sugeridas = (
                f'Plan de mejoramiento derivado de la observación del {nota_origen.fecha:%d/%m/%Y} '
                f'({nota_origen.etiqueta_categoria}): {nota_origen.descripcion}'
            )

    notas_observador = []
    diagnostico_inicial = None
    if aprendiz_preseleccionado:
        notas_observador = (
            NotaObservador.query
            .options(joinedload(NotaObservador.autor))
            .filter_by(ficha_id=ficha.id, aprendiz_id=aprendiz_preseleccionado)
            .filter(NotaObservador.tipo.in_((TIPO_NEGATIVA, TIPO_POSITIVA)))
            .order_by(NotaObservador.fecha.desc(), NotaObservador.id.desc())
            .all()
        )
        diagnostico_inicial = diagnostico_debido_proceso_aprendiz(
            ficha, aprendiz_preseleccionado, tipo=tipo_sugerido,
        )

    planes_meta = {}
    planes_abiertos = []
    planes_cerrados = []
    for p in planes:
        sub = subestado_operativo_plan(p, hoy_co=hoy_co)
        abierto = es_plan_abierto(p)
        planes_meta[p.id] = {
            'subestado': sub,
            'etiqueta': ETIQUETAS_SUBESTADO[sub],
            'tono': TONOS_SUBESTADO[sub],
            'dias_restantes': dias_restantes_plan(p, hoy_co=hoy_co),
            'abierto': abierto,
            'tipo_etiqueta': TIPOS_PLAN.get(getattr(p, 'tipo', None) or 'academico', 'Académico'),
            'modalidad_etiqueta': MODALIDADES_CIERRE.get(
                getattr(p, 'modalidad_cierre', None) or 'evidencia_digital',
                'Evidencia digital del aprendiz',
            ),
        }
        (planes_abiertos if abierto else planes_cerrados).append(p)

    vista_planes = args.get('vista', 'abiertos')
    if vista_planes not in ('abiertos', 'cerrados', 'todos'):
        vista_planes = 'abiertos'
    resumen = resumen_planes(planes)
    return {
        'ficha': ficha, 'planes': planes, 'planes_abiertos': planes_abiertos,
        'planes_cerrados': planes_cerrados, 'planes_meta': planes_meta,
        'vista_planes': vista_planes, 'aprendices': aprendices,
        'casos_activos': casos_activos, 'tareas_ficha': tareas_ficha,
        'tarea_preseleccionada': tarea_preseleccionada,
        'actividades_sugeridas': actividades_sugeridas,
        'notas_observador': notas_observador,
        'aprendiz_preseleccionado': aprendiz_preseleccionado,
        'tipo_sugerido': tipo_sugerido, 'diagnostico_inicial': diagnostico_inicial,
        'fecha_limite_sugerida': fecha_limite_sugerida, 'resumen_planes': resumen,
        'graficos_planes': resumen['graficos'], 'estados_plan': ESTADOS_PLAN,
        'tipos_plan': TIPOS_PLAN, 'modalidades_cierre': MODALIDADES_CIERRE,
        'subestados_plan': ETIQUETAS_SUBESTADO, 'fases_proyecto': ETIQUETAS_FASE,
    }
