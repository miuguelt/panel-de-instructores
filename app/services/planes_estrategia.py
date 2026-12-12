"""Estrategia operativa, gráficos de estado y consulta global de planes de mejoramiento."""

from __future__ import annotations

from sqlalchemy.orm import joinedload

from app.helpers import utc_now
from app.models.alertas import PlanMejoramiento
from app.services.estado_ficha import fecha_local
from app.services.planes_diagnostico import diagnostico_debido_proceso_aprendiz  # noqa: F401
from app.services.planes_fechas import (  # noqa: F401
    DIAS_ALERTA_POR_VENCER,
    ETIQUETAS_SUBESTADO,
    MODALIDADES_CIERRE,
    PRIORIDAD_ORDEN_SUBESTADO,
    SUBESTADOS_ORDEN,
    TIPOS_PLAN,
    TONOS_SUBESTADO,
    dias_restantes_plan,
    es_plan_abierto,
    esta_vencido_en_colombia,
    fecha_limite_calendario,
    normalizar_fecha_limite_colombia,
    subestado_operativo_plan,
)


def _pct(parte, total):
    return round(parte / total * 100) if total else 0


def planes_resumen_ficha(ficha_id, hoy_co=None):
    """Carga planes abiertos y el resumen gráfico de una ficha para Visión general."""
    todos_planes = (
        PlanMejoramiento.query.options(joinedload(PlanMejoramiento.aprendiz))
        .filter_by(ficha_id=ficha_id)
        .order_by(PlanMejoramiento.fecha_creacion.desc())
        .all()
    )
    abiertos = [p for p in todos_planes if es_plan_abierto(p)]
    graficos = construir_resumen_graficos_planes(todos_planes, hoy_co=hoy_co)
    return abiertos, graficos


def construir_resumen_graficos_planes(planes, hoy_co=None):
    """Construye métricas, barras de debido proceso y series Chart.js para la tarjeta de estado."""
    hoy_co = hoy_co or fecha_local(utc_now())
    conteos = {clave: 0 for clave in SUBESTADOS_ORDEN}
    por_tipo = {'academico': 0, 'disciplinario': 0}
    vigentes = []

    for plan in planes:
        sub = subestado_operativo_plan(plan, hoy_co=hoy_co)
        conteos[sub] = conteos.get(sub, 0) + 1
        if plan.vigente:
            vigentes.append(plan)
            t = getattr(plan, 'tipo', None) or 'academico'
            por_tipo[t if t in por_tipo else 'academico'] += 1

    total_vigentes = len(vigentes)
    con_2_llamados_o_motivo = 0
    con_acuse = 0
    dentro_20_dias = 0
    atendidos_sin_vencer = 0

    for plan in vigentes:
        vinculados = getattr(plan, 'llamados_vinculados_json', None) or []
        if len(vinculados) >= 2 or bool((getattr(plan, 'motivo_excepcion_llamados', None) or '').strip()):
            con_2_llamados_o_motivo += 1
        if getattr(plan, 'acuse_aprendiz_en', None) is not None:
            con_acuse += 1
        creacion_d = fecha_local(plan.fecha_creacion)
        limite_d = fecha_limite_calendario(plan.fecha_limite)
        if creacion_d and limite_d and 0 <= (limite_d - creacion_d).days <= 20:
            dentro_20_dias += 1
        if plan.estado != 'vencido':
            atendidos_sin_vencer += 1

    abiertos = (
        conteos['por_revisar']
        + conteos['vencido_sin_remitir']
        + conteos['por_vencer']
        + conteos['requiere_ajustes']
        + conteos['en_curso']
    )
    urgentes = conteos['por_revisar'] + conteos['vencido_sin_remitir'] + conteos['por_vencer']

    claves_estados = (
        'por_revisar',
        'en_curso',
        'por_vencer',
        'requiere_ajustes',
        'vencido_sin_remitir',
        'cumplido',
        'vencido_remitido',
        'anulado',
    )
    estados_lista = [
        {
            'clave': c,
            'etiqueta': ETIQUETAS_SUBESTADO[c],
            'valor': conteos[c],
            'tono': TONOS_SUBESTADO[c],
        }
        for c in claves_estados
        if conteos[c] > 0
    ]

    debido_proceso_indicadores = [
        {
            'clave': 'llamados_o_motivo',
            'etiqueta': 'Trazabilidad previa (Art. 46)',
            'valor': _pct(con_2_llamados_o_motivo, total_vigentes),
            'conteo': f'{con_2_llamados_o_motivo}/{total_vigentes}',
        },
        {
            'clave': 'acuse_aprendiz',
            'etiqueta': 'Conocimiento del aprendiz',
            'valor': _pct(con_acuse, total_vigentes),
            'conteo': f'{con_acuse}/{total_vigentes}',
        },
        {
            'clave': 'plazo_20d',
            'etiqueta': 'Plazo <= 20 días calendario',
            'valor': _pct(dentro_20_dias, total_vigentes),
            'conteo': f'{dentro_20_dias}/{total_vigentes}',
        },
        {
            'clave': 'sin_vencimiento',
            'etiqueta': 'Gestionados sin vencer',
            'valor': _pct(atendidos_sin_vencer, total_vigentes),
            'conteo': f'{atendidos_sin_vencer}/{total_vigentes}',
        },
    ]

    return {
        'total': len(planes),
        'total_vigentes': total_vigentes,
        'abiertos': abiertos,
        'urgentes': urgentes,
        'conteos': conteos,
        'por_tipo': por_tipo,
        'estados_lista': estados_lista,
        'debido_proceso': debido_proceso_indicadores,
        'charts_json': {
            'disponible': len(planes) > 0,
            'estados': {
                'claves': [e['clave'] for e in estados_lista],
                'etiquetas': [e['etiqueta'] for e in estados_lista],
                'valores': [e['valor'] for e in estados_lista],
                'tonos': [e['tono'] for e in estados_lista],
            },
            'debido_proceso': {
                'etiquetas': [d['etiqueta'] for d in debido_proceso_indicadores],
                'valores': [d['valor'] for d in debido_proceso_indicadores],
                'conteos': [d['conteo'] for d in debido_proceso_indicadores],
            },
            'tipos': {
                'etiquetas': ['Académicos', 'Disciplinarios'],
                'valores': [por_tipo['academico'], por_tipo['disciplinario']],
            },
        },
    }


def obtener_planes_abiertos_instructor(fichas, hoy_co=None):
    """Carga en bloque los planes de mejoramiento de las fichas del instructor, priorizando abiertos."""
    if not fichas:
        return {'abiertos': [], 'todos': [], 'graficos': construir_resumen_graficos_planes([])}

    hoy_co = hoy_co or fecha_local(utc_now())
    ids_fichas = [f.id for f in fichas]
    planes = (
        PlanMejoramiento.query
        .options(
            joinedload(PlanMejoramiento.aprendiz),
            joinedload(PlanMejoramiento.ficha),
            joinedload(PlanMejoramiento.tarea),
        )
        .filter(PlanMejoramiento.ficha_id.in_(ids_fichas))
        .all()
    )

    abiertos = []
    for plan in planes:
        if not es_plan_abierto(plan):
            continue
        sub = subestado_operativo_plan(plan, hoy_co=hoy_co)
        dias = dias_restantes_plan(plan, hoy_co=hoy_co)
        abiertos.append({
            'plan': plan,
            'subestado': sub,
            'etiqueta_subestado': ETIQUETAS_SUBESTADO[sub],
            'tono_subestado': TONOS_SUBESTADO[sub],
            'dias_restantes': dias,
            'tipo_etiqueta': TIPOS_PLAN.get(getattr(plan, 'tipo', 'academico') or 'academico', 'Académico'),
            'modalidad_etiqueta': MODALIDADES_CIERRE.get(
                getattr(plan, 'modalidad_cierre', 'evidencia_digital') or 'evidencia_digital',
                'Evidencia digital del aprendiz',
            ),
        })

    abiertos.sort(key=lambda item: (
        PRIORIDAD_ORDEN_SUBESTADO.get(item['subestado'], 99),
        item['dias_restantes'] if item['dias_restantes'] is not None else 9999,
        -item['plan'].id,
    ))
    return {
        'abiertos': abiertos,
        'todos': planes,
        'graficos': construir_resumen_graficos_planes(planes, hoy_co=hoy_co),
    }
