from collections import defaultdict
from datetime import datetime

from sqlalchemy.orm import joinedload

from app.models.alertas import Alerta, PlanMejoramiento
from app.models.asistencia import RegistroAsistencia, SesionAsistencia
from app.models.observador import NotaObservador
from app.models.tarea import Entrega, ProrrogaTarea, Tarea
from app.services.alertas_contexto import _contexto
from app.services.alertas_reglas import (
    _consecutivas_injustificadas,
    _incumplimientos_academicos,
    _porcentaje_asistencia,
)


def obtener_casos(ficha_id):
    # joinedload del aprendiz: la vista lee alertas[0].aprendiz de cada caso.
    alertas = Alerta.query.options(joinedload(Alerta.aprendiz)).filter(
        Alerta.ficha_id == ficha_id,
        Alerta.aprendiz_id.isnot(None),
        Alerta.estado.in_(['activa', 'escalada_comite']),
    ).order_by(Alerta.nivel.desc(), Alerta.fecha_generada.asc()).all()
    agrupados = defaultdict(list)
    for alerta in alertas:
        agrupados[alerta.aprendiz_id].append(alerta)
    nivel_prioridad = {'roja': 0, 'amarilla': 1, 'verde': 2}
    return sorted(
        agrupados.values(),
        key=lambda lista: (
            min(nivel_prioridad.get(a.nivel, 9) for a in lista),
            0 if any(a.estado == 'activa' for a in lista) else 1,
            lista[0].fecha_generada,
        ),
    )


def obtener_indicadores_caso(aprendiz_id, ficha_id, ahora=None, contexto=None):
    """Return decision-ready indicators for one learner's follow-up case.

    ``contexto`` permite reutilizar el indice de la ficha cuando la vista de
    casos recorre a varios aprendices seguidos.
    """
    ahora = ahora or datetime.utcnow()
    ctx = _contexto(ficha_id, contexto, ahora)
    registros = ctx.registros(aprendiz_id)
    tareas_incumplidas = _incumplimientos_academicos(aprendiz_id, ficha_id, ahora, ctx)
    return {
        'asistencia': _porcentaje_asistencia(aprendiz_id, ficha_id, ctx),
        'sesiones': ctx.total_sesiones,
        'faltas': sum(estado == 'FALTA' for _fecha, estado in registros),
        'justificadas': sum(
            estado in ('FALTA_JUSTIFICADA', 'EXCUSA_MEDICA')
            for _fecha, estado in registros
        ),
        'consecutivas': _consecutivas_injustificadas(aprendiz_id, ficha_id, ctx),
        'tareas_incumplidas': len(tareas_incumplidas),
    }


def obtener_lineas_tiempo(ficha_id, aprendiz_ids):
    """Linea de tiempo de varios aprendices con dos consultas para toda la ficha.

    La vista de casos la pedia aprendiz por aprendiz, dos consultas cada uno.
    """
    ids = list(aprendiz_ids)
    if not ids:
        return {}
    eventos = defaultdict(list)
    registros = (
        RegistroAsistencia.query
        .options(joinedload(RegistroAsistencia.sesion))
        .join(SesionAsistencia)
        .filter(
            SesionAsistencia.ficha_id == ficha_id,
            RegistroAsistencia.aprendiz_id.in_(ids),
        )
        .all()
    )
    for registro in registros:
        eventos[registro.aprendiz_id].append({
            'fecha': registro.sesion.fecha,
            'tipo': 'asistencia',
            'titulo': 'Asistencia',
            'detalle': registro.estado.replace('_', ' ').capitalize(),
            'nota': registro.nota,
            'soporte_url': registro.soporte_url,
        })
    entregas = (
        Entrega.query
        .options(joinedload(Entrega.tarea))
        .join(Tarea)
        .filter(
            Tarea.ficha_id == ficha_id,
            Entrega.aprendiz_id.in_(ids),
        )
        .all()
    )
    for entrega in entregas:
        eventos[entrega.aprendiz_id].append({
            'fecha': (entrega.fecha_entrega or datetime.utcnow()).date(),
            'tipo': 'academica',
            'titulo': entrega.tarea.titulo,
            'detalle': 'Entrega ' + (entrega.estado_revision or 'pendiente'),
            'nota': entrega.feedback,
        })
    notas = (
        NotaObservador.query
        .options(joinedload(NotaObservador.autor))
        .filter(
            NotaObservador.ficha_id == ficha_id,
            NotaObservador.aprendiz_id.in_(ids),
        )
        .all()
    )
    for nota in notas:
        eventos[nota.aprendiz_id].append({
            'fecha': nota.fecha,
            'tipo': 'observador',
            'titulo': f'{nota.etiqueta_tipo}: {nota.etiqueta_categoria}',
            'detalle': nota.descripcion,
            'nota': f'Registró {nota.autor.nombre}' if nota.autor else None,
        })
    return {
        aprendiz_id: sorted(lista, key=lambda evento: evento['fecha'], reverse=True)
        for aprendiz_id, lista in eventos.items()
    }


def obtener_linea_tiempo(aprendiz_id, ficha_id):
    eventos = []
    # joinedload de sesion y tarea: la linea de tiempo lee la fecha de cada
    # sesion y el titulo de cada tarea, un SELECT por evento sin esto.
    registros = (
        RegistroAsistencia.query
        .options(joinedload(RegistroAsistencia.sesion))
        .join(SesionAsistencia)
        .filter(
            SesionAsistencia.ficha_id == ficha_id,
            RegistroAsistencia.aprendiz_id == aprendiz_id,
        )
        .all()
    )
    for registro in registros:
        eventos.append({
            'fecha': registro.sesion.fecha,
            'tipo': 'asistencia',
            'titulo': 'Asistencia',
            'detalle': registro.estado.replace('_', ' ').capitalize(),
            'nota': registro.nota,
            'soporte_url': registro.soporte_url,
        })
    entregas = (
        Entrega.query
        .options(joinedload(Entrega.tarea))
        .join(Tarea)
        .filter(
            Tarea.ficha_id == ficha_id,
            Entrega.aprendiz_id == aprendiz_id,
        )
        .all()
    )
    for entrega in entregas:
        detalle_entrega = 'Entrega ' + (entrega.estado_revision or 'pendiente')
        if getattr(entrega, 'justificacion_retraso', None):
            detalle_entrega += f' (Extemporánea: {entrega.justificacion_retraso})'
        eventos.append({
            'fecha': (entrega.fecha_entrega or datetime.utcnow()).date(),
            'tipo': 'academica',
            'titulo': entrega.tarea.titulo,
            'detalle': detalle_entrega,
            'nota': entrega.feedback,
        })

    prorrogas = (
        ProrrogaTarea.query
        .options(joinedload(ProrrogaTarea.tarea))
        .join(Tarea)
        .filter(
            Tarea.ficha_id == ficha_id,
            ProrrogaTarea.aprendiz_id == aprendiz_id,
        )
        .all()
    )
    for prorroga in prorrogas:
        fecha_pr = prorroga.nueva_fecha_limite.strftime('%d/%m/%Y %H:%M') if prorroga.nueva_fecha_limite else '—'
        det = f'Prórroga concedida hasta {fecha_pr}'
        if prorroga.motivo:
            det += f' · Motivo: {prorroga.motivo}'
        eventos.append({
            'fecha': (prorroga.creada_en or datetime.utcnow()).date(),
            'tipo': 'academica',
            'titulo': f'Prórroga: {prorroga.tarea.titulo}',
            'detalle': det,
            'nota': prorroga.motivo,
        })

    planes_ap = (
        PlanMejoramiento.query
        .options(joinedload(PlanMejoramiento.tarea))
        .filter(
            PlanMejoramiento.ficha_id == ficha_id,
            PlanMejoramiento.aprendiz_id == aprendiz_id,
        )
        .all()
    )
    for plan_item in planes_ap:
        tit = 'Plan de mejoramiento'
        if plan_item.tarea:
            tit += f': {plan_item.tarea.titulo}'
        det_plan = f'Estado: {plan_item.estado} · Actividades: {plan_item.actividades}'
        if plan_item.fecha_limite:
            det_plan += f' (Límite: {plan_item.fecha_limite.strftime("%d/%m/%Y")})'
        eventos.append({
            'fecha': (plan_item.fecha_creacion or datetime.utcnow()).date(),
            'tipo': 'academica',
            'titulo': tit,
            'detalle': det_plan,
            'nota': plan_item.observaciones_instructor,
        })
    # Las notas del observador son la única traza de la dimensión integral
    # (puntualidad, convivencia, trabajo en equipo). Sin ellas el borrador del
    # comité solo puede argumentar con asistencia y evidencias.
    notas = (
        NotaObservador.query
        .options(joinedload(NotaObservador.autor))
        .filter_by(ficha_id=ficha_id, aprendiz_id=aprendiz_id)
        .all()
    )
    for nota in notas:
        eventos.append({
            'fecha': nota.fecha,
            'tipo': 'observador',
            'titulo': f'{nota.etiqueta_tipo}: {nota.etiqueta_categoria}',
            'detalle': nota.descripcion,
            'nota': f'Registró {nota.autor.nombre}' if nota.autor else None,
        })
    return sorted(eventos, key=lambda evento: evento['fecha'], reverse=True)
