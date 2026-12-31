"""Flujo de remisión de aprendices al comité de evaluación y seguimiento.

Estados: borrador → radicada → citada → decidida | en_cumplimiento → cerrada.
Una remisión en borrador o radicada puede anularse por error. Cada cambio deja
un ``RemisionEvento`` con su autor: el expediente queda documentado de punta a
punta (Art. 51 del Acuerdo 009 de 2024).
"""


from app import db
from app.helpers import utc_now, fecha_hoy_colombia
from app.models.alertas import Alerta, PlanMejoramiento
from app.models.comite import (
    CALIFICACIONES, ESTADO_ANULADA, ESTADO_BORRADOR, ESTADO_CERRADA, ESTADO_CITADA,
    ESTADO_RADICADA, ESTADOS_ACTIVOS, TIPOS_CIERRE,
    TIPOS_FALTA, LoteRemision, RemisionCausal, RemisionComite,
)
from app.services.causales_comite import (
    CATALOGO_CAUSALES, calificacion_sugerida, causal_manual, tipo_falta_combinado,
)
from app.services.debido_proceso import ReglaDebidoProceso
from app.services.normativa_sena import fundamentos_de
from app.services.remisiones_comite_evidencias import (  # noqa: F401 - API pública del servicio
    MAX_BYTES_EVIDENCIA, MAX_EVIDENCIAS, agregar_enlace, agregar_imagen, eliminar_evidencia,
)
from app.services.remisiones_comite_reglas import (  # noqa: F401 - API pública del servicio
    CIERRES_POR_DECISION, CIERRES_SIN_DECISION, DECISIONES_CON_CUMPLIMIENTO, TRANSICIONES,
    cierres_permitidos, estado_tras_decision, registrar_evento, validar_cierre, validar_transicion,
)
from app.services.seguimiento_casos import DECISIONES_COMITE


# ---------------------------------------------------------------- permisos

def puede_ver_remision(usuario, remision):
    from app.services.permisos import puede_gestionar_ficha
    if not getattr(usuario, 'is_authenticated', False):
        return False
    return bool(getattr(usuario, 'es_coordinacion', False) or puede_gestionar_ficha(remision.ficha))


def puede_gestionar_decision_comite(usuario):
    """Solo Coordinación Académica o Dirección/Admin pueden citar, decidir o cerrar comité."""
    if not getattr(usuario, 'is_authenticated', False):
        return False
    return bool(getattr(usuario, 'es_coordinacion', False))


puede_gestionar_remision = puede_ver_remision


# ---------------------------------------------------------------- consultas

def remision_activa_de(aprendiz_id):
    return (RemisionComite.query
            .filter(RemisionComite.aprendiz_id == aprendiz_id,
                    RemisionComite.estado.in_(ESTADOS_ACTIVOS + (ESTADO_BORRADOR,)))
            .order_by(RemisionComite.id.desc()).first())


def remisiones_de_ficha(ficha_id, incluir_cerradas=True):
    consulta = RemisionComite.query.filter(RemisionComite.ficha_id == ficha_id)
    if not incluir_cerradas:
        consulta = consulta.filter(RemisionComite.estado.in_(ESTADOS_ACTIVOS + (ESTADO_BORRADOR,)))
    return consulta.order_by(RemisionComite.creada_en.desc()).all()


def mapa_remisiones_activas(ficha_id):
    """{aprendiz_id: remisión} de las remisiones en borrador o activas de la ficha."""
    resultado = {}
    for remision in remisiones_de_ficha(ficha_id, incluir_cerradas=False):
        resultado.setdefault(remision.aprendiz_id, remision)
    return resultado


# ---------------------------------------------------------------- borrador

def crear_borrador(ficha, aprendiz, actor_id, causales, lote=None, relato=None, lugar=None):
    """Crea la remisión en borrador con las causales detectadas seleccionadas."""
    if aprendiz.ficha_id != ficha.id:
        raise ReglaDebidoProceso('El aprendiz no pertenece a esta ficha.')
    existente = remision_activa_de(aprendiz.id)
    if existente:
        raise ReglaDebidoProceso(
            f'{aprendiz.nombre_completo} ya tiene una remisión {existente.etiqueta_estado.lower()}.'
        )
    remision = RemisionComite(
        ficha_id=ficha.id, aprendiz_id=aprendiz.id, lote=lote, creada_por=actor_id,
        estado=ESTADO_BORRADOR, relato_hechos=relato, lugar=lugar,
        tipo_falta=tipo_falta_combinado(causales),
        calificacion_provisional=calificacion_sugerida(causales),
    )
    db.session.add(remision)
    _reemplazar_causales(remision, causales)
    registrar_evento(remision, 'creada', actor_id, nota='Borrador del informe para comité.')
    return remision


def crear_lote(ficha, actor_id, relato_comun=None):
    lote = LoteRemision(ficha_id=ficha.id, creado_por=actor_id, relato_comun=relato_comun)
    db.session.add(lote)
    return lote


def _reemplazar_causales(remision, causales):
    remision.causales.clear()
    for orden, causal in enumerate(causales, start=1):
        remision.causales.append(RemisionCausal(
            clave=causal['clave'], origen=causal.get('origen', 'auto'),
            titulo=causal['titulo'][:200], tipo_falta=causal['tipo_falta'],
            descripcion_instructor=(causal.get('descripcion_instructor') or None),
            redaccion=causal.get('resumen'), evidencia_json=causal.get('evidencia') or {},
            fundamentos_json=list(causal.get('fundamentos') or []), orden=orden,
        ))


def causales_desde_formulario(detectadas, seleccion_auto, manuales, precisiones=None):
    """Une causales automáticas marcadas y causales manuales del instructor.

    ``detectadas``: causales evaluadas para el aprendiz.
    ``seleccion_auto``: claves marcadas.
    ``manuales``: [(clave, descripción)].
    ``precisiones``: {clave: texto} que el instructor agrega a una causal detectada.
    """
    precisiones = precisiones or {}
    resultado = []
    for causal in detectadas:
        if causal['clave'] in seleccion_auto:
            elegida = dict(causal)
            elegida['descripcion_instructor'] = (precisiones.get(causal['clave']) or '').strip()
            resultado.append(elegida)
    claves = {c['clave'] for c in resultado}
    for clave, descripcion in manuales:
        if not clave:
            continue
        manual = causal_manual(clave, descripcion)
        manual['descripcion_instructor'] = manual['resumen']
        if clave in claves and CATALOGO_CAUSALES[clave]['automatica']:
            continue
        resultado.append(manual)
        claves.add(clave)
    return resultado


def actualizar_borrador(remision, actor_id, *, causales=None, relato=None, soportes=None,
                        tipo_falta=None, calificacion=None, lugar=None):
    validar_transicion(remision.estado, 'editar')
    if causales is not None:
        _reemplazar_causales(remision, causales)
        remision.tipo_falta = tipo_falta_combinado(causales)
        remision.calificacion_provisional = calificacion_sugerida(causales)
    if relato is not None:
        remision.relato_hechos = relato.strip()
    if soportes is not None:
        remision.soportes_texto = soportes.strip()
    if lugar is not None:
        remision.lugar = lugar.strip()[:120] or None
    if tipo_falta:
        if tipo_falta not in TIPOS_FALTA:
            raise ReglaDebidoProceso('El tipo de falta no es válido.')
        remision.tipo_falta = tipo_falta
    if calificacion:
        if calificacion not in CALIFICACIONES:
            raise ReglaDebidoProceso('La calificación provisional no es válida.')
        remision.calificacion_provisional = calificacion
    registrar_evento(remision, 'editada', actor_id)
    return remision


# ---------------------------------------------------------------- radicación

def validar_para_radicar(remision):
    problemas = []
    if not remision.causales:
        problemas.append('Seleccione o registre al menos una causal.')
    if len((remision.relato_hechos or '').strip()) < 40:
        problemas.append('Describa las circunstancias de tiempo, modo y lugar (al menos 40 caracteres).')
    return problemas


def radicar(remision, actor_id, hoy=None, documento=None):
    """Radica el informe: fija la fecha, vincula alertas y guarda el formato firmado por hash."""
    validar_transicion(remision.estado, 'radicar')
    problemas = validar_para_radicar(remision)
    if problemas:
        raise ReglaDebidoProceso(' '.join(problemas))
    db.session.flush()
    anterior = remision.estado
    remision.estado = ESTADO_RADICADA
    remision.fecha_informe = hoy or fecha_hoy_colombia()
    ahora = utc_now()
    for alerta in Alerta.query.filter(
        Alerta.aprendiz_id == remision.aprendiz_id, Alerta.ficha_id == remision.ficha_id,
        Alerta.estado.in_(('activa', 'escalada_comite')),
    ).all():
        alerta.remision_id = remision.id
        if alerta.estado == 'activa':
            alerta.estado = 'escalada_comite'
            alerta.fecha_escalada = ahora
            alerta.escalada_por = actor_id
        alerta.fecha_informe_comite = remision.fecha_informe
    for plan in PlanMejoramiento.query.filter(
        PlanMejoramiento.aprendiz_id == remision.aprendiz_id,
        PlanMejoramiento.ficha_id == remision.ficha_id,
        PlanMejoramiento.anulado_en.is_(None),
        PlanMejoramiento.estado == 'vencido',
        PlanMejoramiento.remision_id.is_(None),
    ).all():
        plan.remision_id = remision.id
    if documento:
        remision.documento_ruta, remision.documento_sha256 = documento
    registrar_evento(remision, 'radicada', actor_id, estado_anterior=anterior,
                     nota='Informe radicado ante coordinación académica para citación a comité.')
    _notificar_coordinacion(remision)
    return remision


def _notificar_coordinacion(remision):
    from app.models.instructor import Instructor, ROLES_COORDINACION
    from app.services.alertas_notificaciones import registrar_notificacion

    notificados = set()
    for usuario in Instructor.query.filter(Instructor.rol.in_(tuple(ROLES_COORDINACION)),
                                           Instructor.activo.is_(True)).all():
        notificados.add(usuario.id)
        registrar_notificacion(
            'instructor', usuario.id,
            f'Nueva remisión a comité: {remision.aprendiz.nombre_completo} '
            f'(ficha {remision.ficha.codigo}).',
            'remision_comite', f'remision-radicada:{remision.id}:{usuario.id}',
            remision.ficha_id, f'/coordinacion/comite/{remision.id}',
            enviar_correo=False,
        )
    if remision.creada_por:
        notificados.add(remision.creada_por)
    _notificar_lider_equipo(
        remision,
        f'Nueva remisión a comité en tu equipo: {remision.aprendiz.nombre_completo} '
        f'(ficha {remision.ficha.codigo}).',
        f'remision-radicada-lider:{remision.id}',
        excluir_ids=notificados,
    )


def _notificar_instructor(remision, mensaje, clave):
    from app.services.alertas_notificaciones import registrar_notificacion

    if remision.creada_por:
        registrar_notificacion(
            'instructor', remision.creada_por, mensaje, 'remision_comite', clave,
            remision.ficha_id, f'/instructor/fichas/{remision.ficha_id}/comite',
            enviar_correo=False,
        )


def _notificar_lider_equipo(remision, mensaje, clave, excluir_ids=()):
    """Avisa al líder activo del equipo ejecutor de la ficha si no fue notificado ya."""
    from app.services.alertas_notificaciones import registrar_notificacion

    equipo = remision.ficha.equipo if remision.ficha else None
    lider = equipo.lider if (equipo and equipo.lider_id) else None
    if not lider or not lider.activo or lider.id in excluir_ids:
        return
    registrar_notificacion(
        'instructor', lider.id, mensaje, 'remision_comite', f'{clave}:lider:{lider.id}',
        remision.ficha_id, f'/instructor/fichas/{remision.ficha_id}/comite',
        enviar_correo=False,
    )


# ---------------------------------------------------------------- comité

def registrar_citacion(remision, fecha_citacion, lugar_hora, actor_id):
    from app.services.debido_proceso import plazos_comite

    validar_transicion(remision.estado, 'citar')
    if not fecha_citacion:
        raise ReglaDebidoProceso('Indique la fecha de la sesión del comité.')
    if remision.fecha_informe and fecha_citacion < remision.fecha_informe:
        raise ReglaDebidoProceso('La sesión no puede ser anterior a la radicación del informe.')
    anterior = remision.estado
    remision.fecha_citacion = fecha_citacion
    remision.lugar_hora_sesion = (lugar_hora or '').strip()[:200] or None
    remision.estado = ESTADO_CITADA
    for alerta in remision_alertas(remision):
        alerta.fecha_citacion_comite = fecha_citacion
    nota = f'Sesión del comité el {fecha_citacion:%d/%m/%Y}.'
    if remision.fecha_informe and fecha_citacion > plazos_comite(remision.fecha_informe)['sesion_limite']:
        nota += ' Advertencia: supera los diez días hábiles del Art. 51.'
    registrar_evento(remision, 'citada', actor_id, nota=nota, estado_anterior=anterior)
    msg_citacion = (
        f'Comité programado para {remision.aprendiz.nombre_completo}: '
        f'{fecha_citacion:%d/%m/%Y}.'
    )
    clave_citacion = f'remision-citada:{remision.id}:{fecha_citacion}'
    _notificar_instructor(remision, msg_citacion, clave_citacion)
    _notificar_lider_equipo(
        remision, msg_citacion, clave_citacion,
        excluir_ids={x for x in (actor_id, remision.creada_por) if x},
    )
    return remision


def remision_alertas(remision):
    return Alerta.query.filter_by(remision_id=remision.id).all()


def registrar_decision(remision, decision, acta, detalle, condiciones, fecha_limite, actor_id,
                       fecha_decision=None):
    validar_transicion(remision.estado, 'decidir')
    if decision not in DECISIONES_COMITE:
        raise ReglaDebidoProceso('Seleccione la decisión o recomendación del comité.')
    acta = (acta or '').strip()
    if not acta:
        raise ReglaDebidoProceso('Registre el número del acta del comité.')
    if decision in DECISIONES_CON_CUMPLIMIENTO:
        if len((condiciones or '').strip()) < 15:
            raise ReglaDebidoProceso('Describa las condiciones que el aprendiz debe cumplir para salir del comité.')
        if not fecha_limite:
            raise ReglaDebidoProceso('Indique la fecha límite de cumplimiento.')
    anterior = remision.estado
    remision.decision = decision
    remision.acta_numero = acta[:60]
    remision.decision_detalle = (detalle or '').strip() or None
    remision.condiciones_salida = (condiciones or '').strip() or None
    remision.fecha_limite_cumplimiento = fecha_limite
    remision.fecha_decision = fecha_decision or fecha_hoy_colombia()
    remision.decidida_por = actor_id
    remision.estado = estado_tras_decision(decision)
    for alerta in remision_alertas(remision):
        alerta.acta_comite = remision.acta_numero
        alerta.decision_comite = decision
    registrar_evento(remision, 'decision', actor_id, estado_anterior=anterior,
                     nota=f'{DECISIONES_COMITE[decision]} (acta {remision.acta_numero}).')
    msg_decision = (
        f'Decisión del comité para {remision.aprendiz.nombre_completo}: '
        f'{DECISIONES_COMITE[decision]}.'
    )
    clave_decision = f'remision-decision:{remision.id}:{decision}'
    _notificar_instructor(remision, msg_decision, clave_decision)
    _notificar_lider_equipo(
        remision, msg_decision, clave_decision,
        excluir_ids={x for x in (actor_id, remision.creada_por) if x},
    )
    return remision


def sacar_del_comite(remision, tipo_cierre, motivo, actor_id):
    """Saca al aprendiz del comité dejando constancia de cómo y por qué."""
    validar_transicion(remision.estado, 'cerrar')
    validar_cierre(remision.decision, tipo_cierre, motivo)
    anterior = remision.estado
    remision.estado = ESTADO_CERRADA
    remision.tipo_cierre = tipo_cierre
    remision.motivo_cierre = motivo.strip()
    remision.fecha_cierre = utc_now()
    remision.cerrada_por = actor_id
    for alerta in remision_alertas(remision):
        if alerta.estado in ('activa', 'escalada_comite'):
            alerta.estado = 'resuelta'
            alerta.fecha_resuelta = remision.fecha_cierre
            alerta.resuelta_por = actor_id
            alerta.acta_comite = alerta.acta_comite or remision.acta_numero
            alerta.decision_comite = alerta.decision_comite or remision.decision or 'sin_sancion'
            nota = f'Salida del comité: {TIPOS_CIERRE[tipo_cierre]}.'
            alerta.observaciones = f'{alerta.observaciones} {nota}'.strip() if alerta.observaciones else nota
    registrar_evento(remision, 'cerrada', actor_id, estado_anterior=anterior,
                     nota=f'{TIPOS_CIERRE[tipo_cierre]}. {remision.motivo_cierre}')
    return remision


def anular(remision, motivo, actor_id):
    validar_transicion(remision.estado, 'anular')
    if len((motivo or '').strip()) < 10:
        raise ReglaDebidoProceso('Explique por qué se anula la remisión (al menos 10 caracteres).')
    anterior = remision.estado
    remision.estado = ESTADO_ANULADA
    remision.motivo_cierre = motivo.strip()
    remision.fecha_cierre = utc_now()
    remision.cerrada_por = actor_id
    for alerta in remision_alertas(remision):
        alerta.remision_id = None
    registrar_evento(remision, 'anulada', actor_id, nota=remision.motivo_cierre, estado_anterior=anterior)
    return remision


def fundamentos_remision(remision):
    """Fundamentos completos (con referencia y URL al PDF) sin repetir."""
    from app.services.causales_comite import fundamentos_unicos
    causales = [{'fundamentos': c.fundamentos_json or []} for c in remision.causales]
    return fundamentos_de(*fundamentos_unicos(causales))
