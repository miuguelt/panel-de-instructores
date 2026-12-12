"""Diagnóstico de debido proceso (Art. 46) previo a la creación de un plan de mejoramiento."""

from __future__ import annotations

from app.helpers import utc_now
from app.models.alertas import LlamadoAtencion, PlanMejoramiento
from app.services.planes_fechas import TIPOS_PLAN, es_plan_abierto


def diagnostico_debido_proceso_aprendiz(ficha, aprendiz_id, tipo='academico', fase=None, fecha_creacion=None):
    """Evalúa llamados previos, descargos, orientaciones y topes del Art. 46 antes de crear el plan."""
    from app.services.debido_proceso import (
        ETIQUETAS_FASE,
        FASES_PROYECTO,
        MAX_LLAMADOS,
        MAX_PLANES_POR_ETAPA,
        etapa_en,
    )

    tipo = tipo if tipo in TIPOS_PLAN else 'academico'
    fase = fase if fase in FASES_PROYECTO else None
    creacion = fecha_creacion or utc_now()
    etapa = etapa_en(ficha, creacion) if ficha else 'lectiva'
    por_fase = tipo == 'academico' and fase is not None and etapa == 'lectiva'

    consulta_llamados = LlamadoAtencion.query.filter_by(
        aprendiz_id=aprendiz_id,
        tipo=tipo,
    ).filter(LlamadoAtencion.anulado_en.is_(None))
    if tipo == 'academico':
        consulta_llamados = consulta_llamados.filter_by(etapa=etapa)
        if por_fase:
            consulta_llamados = consulta_llamados.filter_by(fase=fase)
    llamados = consulta_llamados.order_by(LlamadoAtencion.fecha.asc(), LlamadoAtencion.id.asc()).all()

    planes_ficha = PlanMejoramiento.query.filter_by(aprendiz_id=aprendiz_id, ficha_id=ficha.id).all()
    planes_previos = [
        p for p in planes_ficha
        if p.vigente
        and (getattr(p, 'tipo', 'academico') or 'academico') == tipo
        and etapa_en(ficha, p.fecha_creacion) == etapa
        and (not por_fase or p.fase == fase)
    ]
    planes_abiertos = [p for p in planes_ficha if es_plan_abierto(p)]

    tope = MAX_PLANES_POR_ETAPA[etapa]
    tiene_segundo_con_orientaciones = any(
        ll.numero >= MAX_LLAMADOS and bool((ll.orientaciones or '').strip())
        for ll in llamados
    )
    descargos_registrados = sum(1 for ll in llamados if bool((ll.descargos or '').strip()))
    llamados_completos = len(llamados) >= MAX_LLAMADOS
    tope_alcanzado = len(planes_previos) >= tope

    alcance = (
        f'la fase de {ETIQUETAS_FASE[fase].lower()}' if por_fase
        else ('el programa' if tipo == 'disciplinario' else f'la etapa {etapa}')
    )
    if not llamados_completos:
        semaforo = 'requiere_motivo'
        resumen = (
            f'Tiene {len(llamados)} de {MAX_LLAMADOS} llamados {TIPOS_PLAN[tipo].lower()}s en {alcance}. '
            'El Art. 46 prevé 2 llamados escritos previos; registra el motivo si necesitas iniciar el plan antes.'
        )
    elif tope_alcanzado:
        semaforo = 'tope_alcanzado'
        resumen = (
            f'Cumple los {MAX_LLAMADOS} llamados previos, pero ya registra {len(planes_previos)} plan(es) en {alcance} '
            f'(tope {tope}, Art. 46 par. 1).'
        )
    else:
        semaforo = 'completo'
        resumen = (
            f'Debido proceso completo: {len(llamados)} llamados vigentes en {alcance} y dentro del tope reglamentario.'
        )

    return {
        'tipo': tipo,
        'etapa': etapa,
        'fase': fase,
        'alcance': alcance,
        'llamados_count': len(llamados),
        'llamados_requeridos': MAX_LLAMADOS,
        'llamados_completos': llamados_completos,
        'segundo_con_orientaciones': tiene_segundo_con_orientaciones,
        'descargos_registrados': descargos_registrados,
        'planes_en_alcance': len(planes_previos),
        'tope_planes': tope,
        'tope_alcanzado': tope_alcanzado,
        'planes_abiertos_simultaneos': len(planes_abiertos),
        'requiere_motivo_excepcion': not llamados_completos,
        'semaforo': semaforo,
        'resumen': resumen,
        'llamados': [
            {
                'id': ll.id,
                'numero': ll.numero,
                'tipo': ll.tipo,
                'fecha': ll.fecha.strftime('%d/%m/%Y'),
                'tiene_orientaciones': bool((ll.orientaciones or '').strip()),
                'tiene_descargos': bool((ll.descargos or '').strip()),
            }
            for ll in llamados
        ],
    }
