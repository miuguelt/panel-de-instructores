from datetime import datetime

from app import db
from app.models.alertas import PlanMejoramiento
from app.models.aprendiz import Aprendiz
from app.models.ficha import Ficha
from app.services.alertas_notificaciones import (
    _notificar_instructores,
    _url_panel_aprendiz,
    registrar_notificacion,
)


def crear_plan_mejoramiento(aprendiz_id, ficha_id, instructor_id, actividades,
                            fecha_limite=None, alerta_id=None, tarea_id=None, fase=None,
                            fecha_creacion=None):
    """Crea el plan solo si cumple el Art. 46 (máximo 20 días calendario).

    Lanza ``ValueError`` con los errores de ``validar_plan``; las advertencias
    se devuelven en ``plan.advertencias`` para que la ruta las muestre.
    """
    from app.services.debido_proceso import validar_plan
    ficha_plan = db.session.get(Ficha, ficha_id)
    creacion = fecha_creacion or datetime.utcnow()
    errores, advertencias = validar_plan(aprendiz_id, ficha_plan, creacion, fecha_limite, fase=fase)
    if errores:
        raise ValueError(' '.join(errores))
    plan = PlanMejoramiento(
        fase=fase,
        fecha_creacion=creacion,
        aprendiz_id=aprendiz_id,
        ficha_id=ficha_id,
        alerta_id=alerta_id,
        tarea_id=tarea_id,
        actividades=actividades,
        fecha_limite=fecha_limite,
        creado_por=instructor_id,
    )
    db.session.add(plan)
    db.session.flush()
    aprendiz = db.session.get(Aprendiz, aprendiz_id)
    ficha = db.session.get(Ficha, ficha_id)
    if aprendiz and ficha:
        mensaje = f'Se creó un plan de mejoramiento para {aprendiz.nombre_completo}. Revisa las actividades acordadas en el panel.'
        _notificar_instructores(
            ficha, mensaje, 'alerta',
            f'plan-creado:{plan.id}',
            f'/instructor/fichas/{ficha.id}/casos-seguimiento',
        )
        registrar_notificacion(
            'aprendiz', aprendiz_id,
            'Tu instructor creó un plan de mejoramiento para ti. Revisa las actividades y fechas acordadas.',
            'alerta', f'plan-creado:{plan.id}', ficha_id,
            _url_panel_aprendiz(ficha.id),
        )
    db.session.commit()
    plan.advertencias = advertencias
    return plan


def cumplir_plan_mejoramiento(plan_id):
    plan = db.session.get(PlanMejoramiento, plan_id)
    if not plan or plan.estado != 'pendiente':
        return None
    plan.estado = 'cumplido'
    plan.fecha_cumplimiento = datetime.utcnow()
    db.session.commit()
    return plan


def vencer_planes_pendientes(ahora=None, ficha_id=None):
    """Marca vencidos los planes sin evidencia o en ajustes cuya fecha límite ya pasó.

    Un plan pendiente con evidencia enviada espera la revisión del instructor: el
    aprendiz cumplió a tiempo y no se le puede tratar como incumplido. En cambio,
    si fue devuelto para ajustes y venció el plazo sin nueva entrega, sí vence.
    """
    ahora = ahora or datetime.utcnow()
    consulta = PlanMejoramiento.query.filter(
        PlanMejoramiento.estado.in_(('pendiente', 'requiere_ajustes')),
        PlanMejoramiento.anulado_en.is_(None),
        PlanMejoramiento.fecha_limite.isnot(None),
        PlanMejoramiento.fecha_limite < ahora,
    )
    if ficha_id is not None:
        consulta = consulta.filter(PlanMejoramiento.ficha_id == ficha_id)
    candidatos = consulta.all()
    vencidos = []
    for plan in candidatos:
        if plan.estado == 'pendiente' and plan.evidencia_enviada_en is not None:
            continue
        if (
            plan.estado == 'requiere_ajustes'
            and plan.evidencia_enviada_en is not None
            and plan.devuelto_en is not None
            and plan.evidencia_enviada_en > plan.devuelto_en
        ):
            continue
        plan.estado = 'vencido'
        vencidos.append(plan)
    if vencidos:
        db.session.commit()
    return len(vencidos)
