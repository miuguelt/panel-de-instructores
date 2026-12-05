"""Métricas de la cabecera del módulo de tareas.

Separa los plazos en grupos exclusivos para dibujarlos en una sola barra
apilada y cuenta las entregas que esperan calificación, que es la acción
principal del instructor en este módulo.
"""

from sqlalchemy import case, func, or_

from app import db
from app.models.aprendiz import ESTADOS_EN_FORMACION, Aprendiz
from app.models.tarea import MODALIDAD_CLASE, MODALIDAD_EVIDENCIA, Entrega, Tarea

GRUPOS_PLAZO = (
    ('en_plazo', 'En plazo', 'success', ('normal', 'atencion')),
    ('por_vencer', 'Vencen en menos de 24 h', 'warning', ('urgente',)),
    ('vencidas', 'Vencidas', 'danger', ('vencida',)),
    ('sin_limite', 'Sin fecha límite', 'neutral', ('sin_limite',)),
)


def resumir_plazos(tareas):
    """Conteo exclusivo por plazo y segmentos ``(etiqueta, valor, tono)``."""
    conteo = {clave: 0 for clave, *_ in GRUPOS_PLAZO}
    for tarea in tareas:
        estado = tarea.progreso_tiempo['estado']
        for clave, _, _, estados in GRUPOS_PLAZO:
            if estado in estados:
                conteo[clave] += 1
                break
    segmentos = [(etiqueta, conteo[clave], tono) for clave, etiqueta, tono, _ in GRUPOS_PLAZO]
    return {'total': len(tareas), 'conteo': conteo, 'segmentos': segmentos}


def contar_por_calificar(tarea_ids):
    """Entregas de evidencias sin calificar de aprendices en formación."""
    if not tarea_ids:
        return 0
    return (
        db.session.query(func.count(Entrega.id))
        .join(Tarea, Entrega.tarea_id == Tarea.id)
        .join(Aprendiz, Entrega.aprendiz_id == Aprendiz.id)
        .filter(
            Tarea.id.in_(list(tarea_ids)),
            Tarea.modalidad == MODALIDAD_EVIDENCIA,
            or_(Entrega.calificada.is_(False), Entrega.estado_revision == 'pendiente'),
            Aprendiz.estado.in_(ESTADOS_EN_FORMACION),
        )
        .scalar()
    ) or 0


def _contar_estados_entregas_lote(tarea_ids):
    """Agrega en una sola consulta los estados de entrega por tarea."""
    if not tarea_ids:
        return {}
    es_pendiente = or_(Entrega.calificada.is_(False), Entrega.estado_revision == 'pendiente')
    es_aprobada = (~es_pendiente) & (Entrega.estado_revision == 'aprobada')
    es_rechazada = (~es_pendiente) & (Entrega.estado_revision == 'rechazada')

    filas = (
        db.session.query(
            Entrega.tarea_id,
            func.sum(case((es_aprobada, 1), else_=0)).label('aprobadas'),
            func.sum(case((es_pendiente, 1), else_=0)).label('pendientes'),
            func.sum(case((es_rechazada, 1), else_=0)).label('rechazadas'),
        )
        .join(Aprendiz, Entrega.aprendiz_id == Aprendiz.id)
        .filter(
            Entrega.tarea_id.in_(list(tarea_ids)),
            Aprendiz.estado.in_(ESTADOS_EN_FORMACION),
        )
        .group_by(Entrega.tarea_id)
        .all()
    )
    return {
        fila.tarea_id: {
            'aprobadas': int(fila.aprobadas or 0),
            'pendientes': int(fila.pendientes or 0),
            'rechazadas': int(fila.rechazadas or 0),
        }
        for fila in filas
    }


def resumir_panorama_tareas(ficha_id, tareas):
    """Calcula métricas panorámicas por lote para las tarjetas de tareas.

    Devuelve un dict ``{tarea_id: {...}}`` con conteos de aprobadas, pendientes,
    rechazadas, sin_entregar, esperados y porcentajes para los gráficos.
    """
    lista = list(tareas or [])
    if not lista:
        return {}

    aprendices_activos = (
        db.session.query(func.count(Aprendiz.id))
        .filter(
            Aprendiz.ficha_id == ficha_id,
            Aprendiz.estado.in_(ESTADOS_EN_FORMACION),
        )
        .scalar()
    ) or 0

    conteos = _contar_estados_entregas_lote([t.id for t in lista])
    panorama = {}

    for tarea in lista:
        es_grupal = bool(getattr(tarea, 'es_grupal', False))
        es_clase = getattr(tarea, 'modalidad', MODALIDAD_EVIDENCIA) == MODALIDAD_CLASE
        esperados = len(tarea.grupos) if es_grupal else aprendices_activos

        datos = conteos.get(tarea.id, {})
        aprobadas = datos.get('aprobadas', 0)
        pendientes = datos.get('pendientes', 0)
        rechazadas = datos.get('rechazadas', 0)

        entregadas = aprobadas + pendientes + rechazadas
        sin_entregar = max(0, esperados - entregadas)

        if esperados > 0:
            porcentaje_entrega = min(100, round((entregadas / esperados) * 100))
            porcentaje_aprobacion = min(100, round((aprobadas / esperados) * 100))
        else:
            porcentaje_entrega = 0
            porcentaje_aprobacion = 0

        panorama[tarea.id] = {
            'esperados': esperados,
            'entregadas': entregadas,
            'aprobadas': aprobadas,
            'pendientes': pendientes,
            'rechazadas': rechazadas,
            'sin_entregar': sin_entregar,
            'porcentaje_entrega': porcentaje_entrega,
            'porcentaje_aprobacion': porcentaje_aprobacion,
            'es_grupal': es_grupal,
            'es_clase': es_clase,
        }

    return panorama
