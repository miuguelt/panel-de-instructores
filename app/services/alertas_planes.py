from datetime import date, datetime

from app import db
from app.helpers import utc_now
from app.models.alertas import LlamadoAtencion, PlanMejoramiento
from app.models.aprendiz import Aprendiz
from app.models.ficha import Ficha
from app.services.alertas_notificaciones import (
    _notificar_instructores,
    _url_panel_aprendiz,
    registrar_notificacion,
)
from app.services.planes_estrategia import (
    MODALIDADES_CIERRE,
    TIPOS_PLAN,
    esta_vencido_en_colombia,
    normalizar_fecha_limite_colombia,
)


def crear_plan_mejoramiento(aprendiz_id, ficha_id, instructor_id, actividades,
                            fecha_limite=None, alerta_id=None, tarea_id=None, fase=None,
                            fecha_creacion=None, tipo='academico',
                            modalidad_cierre='evidencia_digital', criterios_evaluacion=None,
                            motivo_excepcion_llamados=None, exigir_motivo=False):
    """Crea el plan solo si cumple el Art. 46 (máximo 20 días calendario y debido proceso).

    Lanza ``ValueError`` con los errores de ``validar_plan``; las advertencias
    se devuelven en ``plan.advertencias`` para que la ruta las muestre.
    """
    from app.services.debido_proceso import etapa_en, validar_plan

    tipo = (tipo or 'academico').strip()
    modalidad_cierre = (modalidad_cierre or 'evidencia_digital').strip()
    if modalidad_cierre not in MODALIDADES_CIERRE:
        raise ValueError('La modalidad de verificación del plan no es válida.')

    ficha_plan = db.session.get(Ficha, ficha_id)
    creacion = fecha_creacion or utc_now()
    motivo_limpio = (motivo_excepcion_llamados or '').strip() or None
    criterios_limpios = (criterios_evaluacion or '').strip() or None

    errores, advertencias = validar_plan(
        aprendiz_id,
        ficha_plan,
        creacion,
        fecha_limite,
        fase=fase,
        tipo=tipo,
        motivo_excepcion=motivo_limpio,
        exigir_motivo=exigir_motivo,
    )
    if errores:
        raise ValueError(' '.join(errores))

    if isinstance(fecha_limite, date) and not isinstance(fecha_limite, datetime):
        fecha_limite_norm = normalizar_fecha_limite_colombia(fecha_limite)
    elif isinstance(fecha_limite, datetime) and (
        fecha_limite.hour == 0 and fecha_limite.minute == 0 and fecha_limite.second == 0
    ):
        fecha_limite_norm = normalizar_fecha_limite_colombia(fecha_limite.date())
    else:
        fecha_limite_norm = fecha_limite

    etapa = etapa_en(ficha_plan, creacion) if ficha_plan else 'lectiva'
    consulta_ll = LlamadoAtencion.query.filter_by(aprendiz_id=aprendiz_id, tipo=tipo).filter(
        LlamadoAtencion.anulado_en.is_(None)
    )
    if tipo == 'academico':
        consulta_ll = consulta_ll.filter_by(etapa=etapa)
        if fase and etapa == 'lectiva':
            consulta_ll = consulta_ll.filter_by(fase=fase)
    llamados_vigentes = consulta_ll.order_by(LlamadoAtencion.fecha.asc(), LlamadoAtencion.id.asc()).all()
    llamados_snapshot = [
        {'id': ll.id, 'numero': ll.numero, 'tipo': ll.tipo, 'fecha': ll.fecha.isoformat()}
        for ll in llamados_vigentes
    ]

    plan = PlanMejoramiento(
        fase=fase,
        tipo=tipo,
        modalidad_cierre=modalidad_cierre,
        criterios_evaluacion=criterios_limpios,
        motivo_excepcion_llamados=motivo_limpio,
        llamados_vinculados_json=llamados_snapshot,
        fecha_creacion=creacion,
        aprendiz_id=aprendiz_id,
        ficha_id=ficha_id,
        alerta_id=alerta_id,
        tarea_id=tarea_id,
        actividades=actividades,
        fecha_limite=fecha_limite_norm,
        creado_por=instructor_id,
    )
    db.session.add(plan)
    db.session.flush()
    aprendiz = db.session.get(Aprendiz, aprendiz_id)
    ficha = db.session.get(Ficha, ficha_id)
    if aprendiz and ficha:
        etiqueta_tipo = TIPOS_PLAN.get(tipo, 'Académico').lower()
        mensaje = f'Se creó un plan de mejoramiento {etiqueta_tipo} para {aprendiz.nombre_completo}. Revisa las actividades acordadas en el panel.'
        _notificar_instructores(
            ficha, mensaje, 'alerta',
            f'plan-creado:{plan.id}',
            f'/instructor/fichas/{ficha.id}/planes-mejoramiento#plan-{plan.id}',
        )
        registrar_notificacion(
            'aprendiz', aprendiz_id,
            f'Tu instructor registró un plan de mejoramiento {etiqueta_tipo} para ti. Revísalo, confirma lectura y consulta las fechas acordadas.',
            'alerta', f'plan-creado:{plan.id}', ficha_id,
            f'{_url_panel_aprendiz(ficha.id)}#seccion-planes',
        )
    db.session.commit()
    plan.advertencias = advertencias
    return plan


def cumplir_plan_mejoramiento(plan_id, observaciones_instructor=None, validar_cierre=False):
    plan = db.session.get(PlanMejoramiento, plan_id)
    if not plan or plan.estado not in ('pendiente', 'requiere_ajustes'):
        return None
    modalidad = getattr(plan, 'modalidad_cierre', 'evidencia_digital') or 'evidencia_digital'
    nota = (observaciones_instructor or '').strip()
    if validar_cierre:
        if modalidad == 'evidencia_digital' and not plan.evidencia_url:
            raise ValueError('El aprendiz aún no ha enviado evidencia digital. Revísala antes de marcar el plan como cumplido.')
        if modalidad == 'presencial' and not nota and not (plan.observaciones_instructor or '').strip():
            raise ValueError('Registra la observación de verificación presencial para cerrar este plan.')
    if nota:
        plan.observaciones_instructor = nota
    ahora = utc_now()
    plan.estado = 'cumplido'
    plan.fecha_cumplimiento = ahora
    plan.actualizado_en = ahora
    db.session.commit()
    return plan


def vencer_planes_pendientes(ahora=None, ficha_id=None, ficha_ids=None):
    """Marca vencidos los planes sin evidencia o en ajustes cuya fecha límite ya pasó en Colombia.

    Un plan pendiente con evidencia enviada espera la revisión del instructor: el
    aprendiz cumplió a tiempo y no se le puede tratar como incumplido. En cambio,
    si fue devuelto para ajustes y venció el plazo sin nueva entrega, sí vence.
    """
    ahora = ahora or utc_now()
    consulta = PlanMejoramiento.query.filter(
        PlanMejoramiento.estado.in_(('pendiente', 'requiere_ajustes')),
        PlanMejoramiento.anulado_en.is_(None),
        PlanMejoramiento.fecha_limite.isnot(None),
    )
    if ficha_id is not None:
        consulta = consulta.filter(PlanMejoramiento.ficha_id == ficha_id)
    elif ficha_ids is not None:
        if not ficha_ids:
            return 0
        consulta = consulta.filter(PlanMejoramiento.ficha_id.in_(list(ficha_ids)))
    candidatos = consulta.all()
    vencidos = []
    for plan in candidatos:
        if not esta_vencido_en_colombia(plan, ahora=ahora):
            continue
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
