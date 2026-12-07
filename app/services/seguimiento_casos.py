"""Lógica operativa de la pestaña Casos: ruta Acuerdo 009, caso manual, comité y reapertura."""

from collections import defaultdict
from datetime import date, datetime

from sqlalchemy.orm import joinedload

from app import db
from app.helpers import utc_now
from app.models.alertas import Alerta
from app.services.alertas import registrar_notificacion
from app.services.debido_proceso import ReglaDebidoProceso, plazos_comite
from app.services.normativa_sena import fundamentos_de

DECISIONES_COMITE = {
    'plan_concertado': 'Plan de mejoramiento concertado',
    'condicionamiento': 'Condicionamiento de matrícula',
    'cancelacion': 'Cancelación de matrícula',
    'sin_sancion': 'Cierre sin sanción / archivo',
    'otra': 'Otra decisión del comité',
}

TIPOS_CASO_MANUAL = {
    'academica': 'Académico',
    'observador': 'Disciplinario / convivencia',
    'asistencia': 'Asistencia',
}

NIVELES_CASO_MANUAL = {
    'amarilla': 'Preventivo (amarilla)',
    'roja': 'Prioritario (roja)',
}


def ruta_debido_proceso(alertas, llamados_vigentes, planes_vigentes):
    """Calcula el avance en los 5 pasos del Acuerdo 009 de 2024 y sugiere el paso siguiente."""
    hay_alerta = bool(alertas)
    total_llamados = len(llamados_vigentes or ())
    hay_plan = bool(planes_vigentes)
    en_comite = any(alerta.estado == 'escalada_comite' for alerta in (alertas or ()))

    completados = {
        'alerta': hay_alerta,
        'llamado_1': total_llamados >= 1 or hay_plan or en_comite,
        'llamado_2': total_llamados >= 2 or hay_plan or en_comite,
        'plan': hay_plan or en_comite,
        'comite': en_comite,
    }
    orden = (
        ('alerta', 'Alerta'),
        ('llamado_1', '1.º llamado'),
        ('llamado_2', '2.º llamado'),
        ('plan', 'Plan de mejora'),
        ('comite', 'Comité'),
    )
    actual_clave = next((clave for clave, _ in orden if not completados[clave]), 'comite')
    pasos = []
    for clave, etiqueta in orden:
        if completados[clave]:
            estado = 'completado'
        elif clave == actual_clave:
            estado = 'actual'
        else:
            estado = 'pendiente'
        pasos.append({'clave': clave, 'etiqueta': etiqueta, 'estado': estado})

    if en_comite:
        sin_radicar = any(
            alerta.estado == 'escalada_comite' and not alerta.fecha_informe_comite
            for alerta in alertas
        )
        siguiente = (
            'Radicar informe al comité (Art. 51)'
            if sin_radicar
            else 'Registrar acta y decisión del comité'
        )
    elif hay_plan:
        pendientes = [p for p in planes_vigentes if p.estado in ('pendiente', 'requiere_ajustes')]
        vencidos = [p for p in planes_vigentes if p.estado == 'vencido']
        if vencidos:
            siguiente = 'Plan vencido: evaluar remisión a comité'
        elif any(p.evidencia_url for p in pendientes):
            siguiente = 'Revisar evidencia del plan de mejoramiento'
        elif pendientes:
            siguiente = 'Hacer seguimiento al plan de mejoramiento'
        else:
            siguiente = 'Evaluar cierre del caso o remisión a comité'
    elif total_llamados >= 2:
        siguiente = 'Crear plan de mejoramiento (máx. 20 días)'
    elif total_llamados == 1:
        siguiente = 'Registrar 2.º llamado con orientaciones'
    else:
        siguiente = 'Registrar 1.º llamado escrito o plan de mejora'

    return {'pasos': pasos, 'siguiente_paso': siguiente}


def plazos_estado_comite(alerta, hoy=None):
    """Calcula fechas límite de citación (3 días) y sesión (10 días) según Art. 51."""
    if not alerta or not alerta.fecha_informe_comite:
        return None
    hoy = hoy or date.today()
    plazos = plazos_comite(alerta.fecha_informe_comite)
    dias_citacion = (plazos['citacion_limite'] - hoy).days
    dias_sesion = (plazos['sesion_limite'] - hoy).days
    citado = alerta.fecha_citacion_comite is not None
    if not citado and dias_citacion < 0:
        semaforo, resumen = 'vencido', 'Plazo de citación vencido'
    elif dias_sesion < 0:
        semaforo, resumen = 'vencido', 'Plazo de sesión vencido'
    elif (not citado and dias_citacion <= 1) or dias_sesion <= 2:
        semaforo, resumen = 'por_vencer', 'Plazo próximo a vencer'
    else:
        semaforo, resumen = 'al_dia', 'Dentro de los términos del Art. 51'
    return {
        'fecha_informe': plazos['fecha_informe'],
        'citacion_limite': plazos['citacion_limite'],
        'sesion_limite': plazos['sesion_limite'],
        'fecha_citacion': alerta.fecha_citacion_comite,
        'dias_citacion': dias_citacion,
        'dias_sesion': dias_sesion,
        'semaforo': semaforo,
        'resumen': resumen,
    }


def abrir_caso_manual(ficha, aprendiz, tipo, nivel, titulo, motivo, instructor_id, nota_observador_id=None):
    """Crea un caso manual protegido frente a la auto-resolución automática."""
    if tipo not in TIPOS_CASO_MANUAL:
        raise ReglaDebidoProceso('Selecciona un tipo de caso válido.')
    if nivel not in NIVELES_CASO_MANUAL:
        nivel = 'amarilla'
    titulo = (titulo or '').strip()
    motivo = (motivo or '').strip()
    if not titulo or not motivo:
        raise ReglaDebidoProceso('Indica un título breve y el motivo que origina el caso.')

    clave_norma = 'notas_observador' if tipo == 'observador' else 'debido_proceso'
    fundamentos = fundamentos_de(clave_norma)
    detalle = {
        'origen': 'manual',
        'nota_observador_id': nota_observador_id,
        'fundamento': fundamentos[0],
        'fundamentos': fundamentos,
        'reglamento': fundamentos[0]['referencia'],
    }
    alerta = Alerta(
        aprendiz_id=aprendiz.id,
        ficha_id=ficha.id,
        tipo=tipo,
        nivel=nivel,
        titulo=titulo[:180],
        mensaje=motivo,
        detalle_json=detalle,
        estado='activa',
        origen_manual=True,
    )
    db.session.add(alerta)
    db.session.flush()
    registrar_notificacion(
        'aprendiz',
        aprendiz.id,
        f'Tu instructor abrió un seguimiento ({titulo[:80]}). Revisa los detalles en tu panel.',
        'alerta',
        f'caso-manual:{alerta.id}',
        ficha.id,
        f'/aprendiz/{ficha.id}/panel',
    )
    db.session.commit()
    return alerta


def radicar_informe_comite(alerta, fecha_informe, fecha_citacion=None, observaciones=None):
    """Registra la fecha de radicación del informe (Art. 51) y citación opcional."""
    if not alerta or alerta.estado != 'escalada_comite':
        raise ReglaDebidoProceso('Solo los casos remitidos a comité pueden registrar radicación de informe.')
    if not fecha_informe:
        raise ReglaDebidoProceso('Indica la fecha de radicación del informe al comité.')
    if fecha_informe > date.today():
        raise ReglaDebidoProceso('La fecha de radicación del informe no puede ser futura.')
    if fecha_citacion and fecha_citacion < fecha_informe:
        raise ReglaDebidoProceso('La fecha de citación no puede ser anterior al informe.')

    alerta.fecha_informe_comite = fecha_informe
    if fecha_citacion:
        alerta.fecha_citacion_comite = fecha_citacion
    nota = (observaciones or '').strip()
    if nota:
        alerta.observaciones = f'{alerta.observaciones} {nota}'.strip() if alerta.observaciones else nota
    db.session.commit()
    return alerta


def cerrar_alerta_con_decision(alerta, instructor_id, acta_comite=None, decision_comite=None, nota_cierre=None):
    """Cierra una alerta activa o escalada validando acta y decisión cuando viene de comité."""
    if not alerta or alerta.estado not in ('activa', 'escalada_comite'):
        raise ReglaDebidoProceso('Este caso ya fue cerrado.')
    era_escalada = alerta.estado == 'escalada_comite'
    acta = (acta_comite or '').strip()
    decision = (decision_comite or '').strip()

    if era_escalada:
        if not acta:
            raise ReglaDebidoProceso('Para cerrar un caso remitido a comité, registra el número del acta del comité.')
        if decision and decision not in DECISIONES_COMITE:
            raise ReglaDebidoProceso('La decisión del comité seleccionada no es válida.')
        if not decision:
            decision = 'otra'
        alerta.acta_comite = acta[:60]
        alerta.decision_comite = decision
        etiqueta_decision = DECISIONES_COMITE[decision]
        partes_nota = [f'Cerrado con acta del comité {acta} ({etiqueta_decision}).']
    else:
        partes_nota = []

    if nota_cierre and nota_cierre.strip():
        partes_nota.append(nota_cierre.strip())
    if partes_nota:
        anexo = ' '.join(partes_nota)
        alerta.observaciones = f'{alerta.observaciones} {anexo}'.strip() if alerta.observaciones else anexo

    alerta.estado = 'resuelta'
    alerta.fecha_resuelta = utc_now()
    alerta.resuelta_por = instructor_id
    if alerta.aprendiz:
        registrar_notificacion(
            'aprendiz',
            alerta.aprendiz_id,
            'Tu instructor registró que este caso quedó revisado. Si necesitas aclarar algo, puedes conversar con él o ella.',
            'caso_resuelto',
            f'caso-resuelto:{alerta.id}',
            alerta.ficha_id,
            f'/aprendiz/{alerta.ficha_id}/panel',
        )
    db.session.commit()
    return alerta


def reabrir_alerta(alerta, instructor_id, motivo):
    """Reabre un caso cerrado dejando trazabilidad del motivo."""
    if not alerta or alerta.estado != 'resuelta':
        raise ReglaDebidoProceso('Solo se pueden reabrir casos que ya estén cerrados.')
    motivo = (motivo or '').strip()
    if not motivo:
        raise ReglaDebidoProceso('Indica el motivo para reabrir el caso.')

    alerta.estado = 'activa'
    alerta.reabierta_en = utc_now()
    alerta.reabierta_por = instructor_id
    alerta.motivo_reapertura = motivo
    anexo = f'[Reabierto: {motivo}]'
    alerta.observaciones = f'{alerta.observaciones} {anexo}'.strip() if alerta.observaciones else anexo
    if alerta.aprendiz:
        registrar_notificacion(
            'aprendiz',
            alerta.aprendiz_id,
            'Tu instructor reabrió un caso de seguimiento para revisión adicional.',
            'alerta',
            f'caso-reabierto:{alerta.id}:{int(alerta.reabierta_en.timestamp())}',
            alerta.ficha_id,
            f'/aprendiz/{alerta.ficha_id}/panel',
        )
    db.session.commit()
    return alerta


def obtener_casos_cerrados(ficha_id, limite=60):
    """Devuelve alertas cerradas agrupadas por aprendiz en orden descendente de cierre."""
    alertas = (
        Alerta.query.options(joinedload(Alerta.aprendiz))
        .filter(
            Alerta.ficha_id == ficha_id,
            Alerta.aprendiz_id.isnot(None),
            Alerta.estado == 'resuelta',
        )
        .order_by(Alerta.fecha_resuelta.desc(), Alerta.id.desc())
        .limit(limite)
        .all()
    )
    agrupados = defaultdict(list)
    for alerta in alertas:
        agrupados[alerta.aprendiz_id].append(alerta)
    return [
        {
            'aprendiz': lista[0].aprendiz,
            'alertas': lista,
            'ultima_fecha': lista[0].fecha_resuelta or lista[0].fecha_generada,
        }
        for lista in agrupados.values()
        if lista and lista[0].aprendiz
    ]
