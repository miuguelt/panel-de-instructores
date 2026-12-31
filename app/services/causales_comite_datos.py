"""Consulta los hechos de cada aprendiz de una ficha para el motor de causales.

Reúne en pocas consultas por ficha lo que ``causales_sugerencias.sugerir_causales``
necesita: asistencia consolidada, tareas incumplidas, medidas formativas,
observador, turnos de aseo, etapa productiva, novedades y resultados pendientes.
"""

from collections import defaultdict
from datetime import datetime

from app.models.alertas import LlamadoAtencion, PlanMejoramiento
from app.models.novedades import MOMENTOS_SEGUIMIENTO
from app.models.observador import ETIQUETAS_CATEGORIA, NotaObservador, TIPO_NEGATIVA
from app.services.causales_sugerencias import sugerir_causales

DIAS_SIN_SEGUIMIENTO = 60


def _umbrales(config):
    return {
        'consecutivas': config.umbral_fallas_consecutivas,
        'acumuladas': config.umbral_fallas_acumuladas,
        'tareas': config.umbral_tareas_incumplidas,
        'notas': config.umbral_notas_negativas,
        'tardanzas': 3,
    }


def _a_fecha(valor):
    return valor.date() if isinstance(valor, datetime) else valor


def llamados_por_aprendiz(ficha_id, aprendiz_ids):
    resultado = defaultdict(list)
    if not aprendiz_ids:
        return resultado
    for llamado in (
        LlamadoAtencion.query.filter(
            LlamadoAtencion.ficha_id == ficha_id,
            LlamadoAtencion.aprendiz_id.in_(aprendiz_ids),
            LlamadoAtencion.anulado_en.is_(None),
        ).order_by(LlamadoAtencion.fecha.asc(), LlamadoAtencion.id.asc()).all()
    ):
        resultado[llamado.aprendiz_id].append({
            'tipo': llamado.tipo, 'numero': llamado.numero, 'fecha': llamado.fecha,
            'descripcion': llamado.descripcion, 'descargos': llamado.descargos,
        })
    return resultado


def planes_por_aprendiz(ficha_id, aprendiz_ids):
    resultado = defaultdict(list)
    if not aprendiz_ids:
        return resultado
    for plan in (
        PlanMejoramiento.query.filter(
            PlanMejoramiento.ficha_id == ficha_id,
            PlanMejoramiento.aprendiz_id.in_(aprendiz_ids),
        ).order_by(PlanMejoramiento.fecha_creacion.asc()).all()
    ):
        if not plan.vigente:
            continue
        resultado[plan.aprendiz_id].append({
            'fecha_creacion': _a_fecha(plan.fecha_creacion), 'fecha_limite': _a_fecha(plan.fecha_limite),
            'estado': plan.estado, 'actividades': plan.actividades,
            'tipo': getattr(plan, 'tipo', None) or 'academico',
        })
    return resultado


def notas_por_aprendiz(ficha_id, aprendiz_ids):
    resultado = defaultdict(list)
    if not aprendiz_ids:
        return resultado
    for nota in (
        NotaObservador.query.filter(
            NotaObservador.ficha_id == ficha_id,
            NotaObservador.aprendiz_id.in_(aprendiz_ids),
            NotaObservador.tipo == TIPO_NEGATIVA,
        ).order_by(NotaObservador.fecha.asc()).all()
    ):
        categoria = ETIQUETAS_CATEGORIA.get(nota.categoria, nota.categoria)
        resultado[nota.aprendiz_id].append({
            'fecha': nota.fecha, 'categoria': categoria, 'categoria_clave': nota.categoria,
            'descripcion': f'{categoria}: {nota.descripcion}',
        })
    return resultado


def aseo_por_aprendiz(ficha_id, aprendiz_ids):
    """Fechas de turnos de aseo no cumplidos por cada aprendiz de la ficha."""
    from app.models.aseo import TurnoAseo

    resultado = defaultdict(list)
    ids = set(aprendiz_ids)
    if not ids:
        return resultado
    for turno in (TurnoAseo.query.filter(TurnoAseo.ficha_id == ficha_id, TurnoAseo.estado == 'no_cumplido')
                  .order_by(TurnoAseo.fecha.asc()).all()):
        for aprendiz_id in {turno.aprendiz_1_id, turno.aprendiz_2_id} & ids:
            resultado[aprendiz_id].append(turno.fecha)
    return resultado


def retiro_pendiente(novedades_aprendiz):
    """Fecha de la solicitud de retiro voluntario que sigue sin resolverse, o None."""
    pendientes = [n.fecha_solicitud for n in novedades_aprendiz
                  if n.tipo == 'retiro_voluntario' and n.estado == 'solicitada']
    return pendientes[-1] if pendientes else None


def _sin_seguimiento(etapa, cronograma, hoy):
    """Días en productiva sin registros de seguimiento, o None si no aplica."""
    if cronograma.get('fase') != 'productiva':
        return None
    dias = (hoy - cronograma['inicio_productiva']).days
    if dias < DIAS_SIN_SEGUIMIENTO:
        return None
    registrados = {s.momento for s in etapa.seguimientos} if etapa else set()
    if registrados:
        return None
    return {
        'dias': dias,
        'momentos_faltantes': [MOMENTOS_SEGUIMIENTO[m].lower() for m in ('concertacion', 'parcial')],
    }


def hechos_de_ficha(ficha, aprendices, ahora=None):
    """{aprendiz_id: hechos} y los umbrales de la ficha."""
    from app.services.alertas_contexto import (
        ContextoFicha, fecha_colombia, obtener_config_comite, plazo_justificacion_efectivo,
    )
    from app.services.alertas_reglas import (
        _incumplimientos_academicos, _obtener_cronograma, _registros_consolidados,
    )
    from app.services.cierre_lectivo import cargar_pendientes
    from app.services.comite_productiva import ACCION_COMITE, evaluar_aprendiz_productiva
    from app.services.novedades import cargar_datos_ficha, evaluar_reintegro

    ahora = ahora or datetime.utcnow()
    hoy = fecha_colombia(ahora)
    config = obtener_config_comite(ficha.id)
    plazo = plazo_justificacion_efectivo(config)
    ctx = ContextoFicha(ficha.id, ahora)
    ids = [a.id for a in aprendices]
    llamados = llamados_por_aprendiz(ficha.id, ids)
    planes = planes_por_aprendiz(ficha.id, ids)
    notas = notas_por_aprendiz(ficha.id, ids)
    aseo = aseo_por_aprendiz(ficha.id, ids)
    etapas, novedades = cargar_datos_ficha(ficha.id)
    pendientes = cargar_pendientes(ficha.id, ids)
    cronograma = _obtener_cronograma(ficha, hoy)

    hechos = {}
    for aprendiz in aprendices:
        registros = ctx.registros(aprendiz.id)
        en_revision = ctx.en_revision_oportuna_de(aprendiz.id)
        consolidados = _registros_consolidados(
            registros, hoy, plazo, fechas_en_revision=en_revision,
        )
        tareas = []
        entregas = ctx.entregas_de(aprendiz.id)
        for tarea in _incumplimientos_academicos(aprendiz.id, ficha.id, ahora, ctx):
            entrega = entregas.get(tarea.id)
            if entrega and entrega.estado_revision == 'rechazada':
                motivo = 'evidencia rechazada'
            elif entrega:
                motivo = 'entrega fuera de plazo'
            else:
                motivo = 'sin entrega'
            tareas.append({'titulo': tarea.titulo, 'fecha_limite': _a_fecha(tarea.fecha_limite),
                           'motivo': motivo})
        etapa = etapas.get(aprendiz.id)
        novedades_aprendiz = novedades.get(aprendiz.id, [])
        productiva = evaluar_aprendiz_productiva(aprendiz, ficha, hoy, etapa, novedades_aprendiz)
        reintegro = evaluar_reintegro(aprendiz, novedades_aprendiz, hoy)
        hechos[aprendiz.id] = {
            'registros': consolidados,
            'tardanzas': [fecha for fecha, estado in registros if estado == 'TARDANZA'],
            'tareas_incumplidas': tareas,
            'llamados': llamados.get(aprendiz.id, []),
            'planes': planes.get(aprendiz.id, []),
            'notas_negativas': notas.get(aprendiz.id, []),
            'aseo_incumplidos': aseo.get(aprendiz.id, []),
            'retiro_solicitado': retiro_pendiente(novedades_aprendiz),
            'productiva': productiva if productiva and productiva.get('accion') == ACCION_COMITE else None,
            'productiva_sin_seguimiento': _sin_seguimiento(etapa, cronograma, hoy),
            'reintegro': reintegro,
            'raps_pendientes': pendientes.get(aprendiz.id, 0),
            'fase': cronograma.get('fase'),
        }
    return hechos, _umbrales(config)


def causales_de_ficha(ficha, aprendices, ahora=None):
    """{aprendiz_id: [causales sugeridas]} con nivel, evaluadas con los umbrales de la ficha."""
    hechos, umbrales = hechos_de_ficha(ficha, aprendices, ahora)
    return {aprendiz_id: sugerir_causales(datos, umbrales) for aprendiz_id, datos in hechos.items()}, hechos


def configuradas(causales):
    """Solo las causales que superan el umbral: las que se marcan al crear el borrador."""
    return [c for c in causales if c.get('nivel', 'configurada') == 'configurada']
