"""Operaciones de ciclo de vida para planes de mejoramiento (Art. 46 Acuerdo 009 de 2024)."""

from app import db
from app.helpers import utc_now
from app.models.alertas import Alerta
from app.services.alertas import registrar_notificacion
from app.services.debido_proceso import ETIQUETAS_FASE, FASES_PROYECTO, MAX_DIAS_PLAN, ReglaDebidoProceso
from app.services.normativa_sena import fundamentos_de

ESTADOS_PLAN = {
    'pendiente': 'Pendiente',
    'requiere_ajustes': 'Requiere ajustes',
    'cumplido': 'Cumplido',
    'vencido': 'Vencido',
    'anulado': 'Anulado',
}


def devolver_evidencia_plan(plan, instructor_id, observaciones):
    """Devuelve la evidencia al aprendiz indicando los ajustes necesarios."""
    if not plan or plan.estado != 'pendiente':
        raise ReglaDebidoProceso('Solo los planes pendientes pueden devolverse para ajustes.')
    if not plan.evidencia_url:
        raise ReglaDebidoProceso('El aprendiz aún no ha enviado una evidencia para revisar.')
    observaciones = (observaciones or '').strip()
    if not observaciones:
        raise ReglaDebidoProceso('Indica al aprendiz qué debe ajustar en su evidencia.')

    ahora = utc_now()
    plan.estado = 'requiere_ajustes'
    plan.devuelto_en = ahora
    plan.actualizado_en = ahora
    plan.observaciones_instructor = observaciones
    registrar_notificacion(
        'aprendiz',
        plan.aprendiz_id,
        'Tu instructor revisó la evidencia de tu plan de mejoramiento y solicitó ajustes. Revisa las observaciones y vuelve a enviarla.',
        'plan_ajustes',
        f'plan-ajustes:{plan.id}:{int(ahora.timestamp())}',
        plan.ficha_id,
        f'/aprendiz/{plan.ficha_id}/panel#seccion-planes',
    )
    db.session.commit()
    return plan


def editar_plan_mejoramiento(plan, actividades, fecha_limite, fase=None):
    """Actualiza actividades, fecha límite (<= 20 días desde creación) y fase."""
    if not plan or plan.estado not in ('pendiente', 'requiere_ajustes'):
        raise ReglaDebidoProceso('Solo se pueden editar planes pendientes o en ajustes.')
    actividades = (actividades or '').strip()
    if not actividades:
        raise ReglaDebidoProceso('Describe las actividades acordadas en el plan.')
    if not fecha_limite:
        raise ReglaDebidoProceso('Indica la fecha límite del plan de mejoramiento.')
    if fase is not None and fase != '' and fase not in FASES_PROYECTO:
        raise ReglaDebidoProceso('La fase del proyecto formativo no es válida.')

    creacion = plan.fecha_creacion.date()
    limite = fecha_limite.date() if hasattr(fecha_limite, 'date') else fecha_limite
    if limite < creacion:
        raise ReglaDebidoProceso('La fecha límite no puede ser anterior a la fecha de creación.')
    dias = (limite - creacion).days
    if dias > MAX_DIAS_PLAN:
        raise ReglaDebidoProceso(
            f'El plan dura {dias} días y el máximo permitido es {MAX_DIAS_PLAN} días calendario '
            '(Acuerdo 009 de 2024, Art. 46, num. 1, lit. b, pág. 37).'
        )

    plan.actividades = actividades
    plan.fecha_limite = fecha_limite
    plan.fase = fase or None
    plan.actualizado_en = utc_now()
    registrar_notificacion(
        'aprendiz',
        plan.aprendiz_id,
        'Tu instructor actualizó las actividades o la fecha límite de tu plan de mejoramiento.',
        'alerta',
        f'plan-editado:{plan.id}:{int(plan.actualizado_en.timestamp())}',
        plan.ficha_id,
        f'/aprendiz/{plan.ficha_id}/panel#seccion-planes',
    )
    db.session.commit()
    return plan


def anular_plan_mejoramiento(plan, instructor_id, motivo):
    """Anula un plan mal registrado conservando su traza fuera del tope reglamentario."""
    if not plan or plan.estado in ('cumplido', 'anulado'):
        raise ReglaDebidoProceso('Este plan ya fue cerrado o anulado.')
    motivo = (motivo or '').strip()
    if not motivo:
        raise ReglaDebidoProceso('Indica el motivo para anular el plan de mejoramiento.')

    ahora = utc_now()
    plan.estado = 'anulado'
    plan.anulado_en = ahora
    plan.anulado_por = instructor_id
    plan.motivo_anulacion = motivo
    plan.actualizado_en = ahora
    registrar_notificacion(
        'aprendiz',
        plan.aprendiz_id,
        'Tu instructor anuló un plan de mejoramiento registrado por error. Ya no cuenta en tu proceso.',
        'alerta',
        f'plan-anulado:{plan.id}',
        plan.ficha_id,
        f'/aprendiz/{plan.ficha_id}/panel#seccion-planes',
    )
    db.session.commit()
    return plan


def remitir_plan_vencido_a_comite(plan, ficha, instructor_id):
    """Escala a comité la alerta vinculada o abre un caso escalado por incumplimiento del plan."""
    if not plan or plan.estado != 'vencido':
        raise ReglaDebidoProceso('Solo los planes vencidos se remiten por incumplimiento al comité.')

    ahora = utc_now()
    alerta = db.session.get(Alerta, plan.alerta_id) if plan.alerta_id else None
    if alerta and alerta.ficha_id == ficha.id and alerta.estado != 'resuelta':
        if alerta.estado == 'activa':
            alerta.estado = 'escalada_comite'
            alerta.fecha_escalada = ahora
            alerta.escalada_por = instructor_id
        nota = f'Remitido a comité por vencimiento del plan de mejoramiento #{plan.id}.'
        alerta.observaciones = f'{alerta.observaciones} {nota}'.strip() if alerta.observaciones else nota
    else:
        fundamentos = fundamentos_de('plan_academico', 'procedimiento_comite')
        alerta = Alerta(
            aprendiz_id=plan.aprendiz_id,
            ficha_id=ficha.id,
            tipo='academica',
            nivel='roja',
            titulo='Incumplimiento de plan de mejoramiento',
            mensaje=(
                f'El plan de mejoramiento acordado el {plan.fecha_creacion:%d/%m/%Y} venció sin cumplimiento '
                f'oportuno (Acuerdo 009 de 2024, Art. 46).'
            ),
            detalle_json={
                'plan_id': plan.id,
                'origen': 'plan_vencido',
                'fundamento': fundamentos[0],
                'fundamentos': fundamentos,
                'reglamento': fundamentos[0]['referencia'],
            },
            estado='escalada_comite',
            fecha_escalada=ahora,
            escalada_por=instructor_id,
            origen_manual=True,
        )
        db.session.add(alerta)
        db.session.flush()
        plan.alerta_id = alerta.id

    db.session.commit()
    return alerta


def resumen_planes(planes):
    """Calcula los KPIs operativos de la pestaña Planes de mejoramiento."""
    activos = [p for p in planes if p.estado in ('pendiente', 'requiere_ajustes', 'vencido')]
    return {
        'activos': len(activos),
        'por_revisar': sum(1 for p in planes if p.estado == 'pendiente' and bool(p.evidencia_url)),
        'requiere_ajustes': sum(1 for p in planes if p.estado == 'requiere_ajustes'),
        'vencidos': sum(1 for p in planes if p.estado == 'vencido'),
        'cumplidos': sum(1 for p in planes if p.estado == 'cumplido'),
        'anuladas': sum(1 for p in planes if p.estado == 'anulado'),
        'fases': ETIQUETAS_FASE,
    }
