"""Reglas de estado de una remisión a comité y registro de su bitácora.

Define qué acción procede en cada estado, cómo queda la remisión tras la
decisión del comité y qué salidas admite (Acuerdo 009 de 2024, Art. 51 a 53).
"""

from app import db
from app.models.comite import (
    ESTADO_BORRADOR, ESTADO_CITADA, ESTADO_CUMPLIMIENTO, ESTADO_DECIDIDA, ESTADO_RADICADA,
    ESTADOS_ACTIVOS, TIPOS_CIERRE, RemisionEvento,
)
from app.services.debido_proceso import ReglaDebidoProceso

# Acción -> estados desde los que se permite.
TRANSICIONES = {
    'editar': (ESTADO_BORRADOR,),
    'radicar': (ESTADO_BORRADOR,),
    'citar': (ESTADO_RADICADA, ESTADO_CITADA),
    'decidir': (ESTADO_RADICADA, ESTADO_CITADA, ESTADO_DECIDIDA),
    'cerrar': ESTADOS_ACTIVOS,
    'anular': (ESTADO_BORRADOR, ESTADO_RADICADA),
}

# Decisiones que dejan al aprendiz con condiciones por cumplir antes de salir del comité.
DECISIONES_CON_CUMPLIMIENTO = {'plan_concertado', 'condicionamiento'}

# Tipos de cierre admitidos según la situación de la remisión.
CIERRES_SIN_DECISION = {'archivo', 'sin_merito'}
CIERRES_POR_DECISION = {
    'plan_concertado': {'cumplio', 'archivo'},
    'condicionamiento': {'levantamiento', 'cumplio'},
    'cancelacion': {'cancelacion'},
    'sin_sancion': {'sin_merito', 'archivo'},
    'otra': {'cumplio', 'archivo', 'sin_merito', 'levantamiento'},
}


def validar_transicion(estado, accion):
    """Lanza ReglaDebidoProceso si la acción no procede en el estado actual."""
    permitidos = TRANSICIONES.get(accion)
    if permitidos is None:
        raise ReglaDebidoProceso('Acción no reconocida para la remisión.')
    if estado not in permitidos:
        raise ReglaDebidoProceso(
            'Esta acción no procede en el estado actual de la remisión.'
        )


def estado_tras_decision(decision):
    return ESTADO_CUMPLIMIENTO if decision in DECISIONES_CON_CUMPLIMIENTO else ESTADO_DECIDIDA


def cierres_permitidos(decision):
    """Tipos de cierre válidos: sin decisión solo archivo o sin mérito."""
    if not decision:
        return set(CIERRES_SIN_DECISION)
    return set(CIERRES_POR_DECISION.get(decision, CIERRES_SIN_DECISION))


def validar_cierre(decision, tipo_cierre, motivo):
    if tipo_cierre not in TIPOS_CIERRE:
        raise ReglaDebidoProceso('Seleccione cómo sale el aprendiz del comité.')
    if tipo_cierre not in cierres_permitidos(decision):
        raise ReglaDebidoProceso(
            'Ese tipo de salida no corresponde a la decisión registrada del comité.'
        )
    if len((motivo or '').strip()) < 15:
        raise ReglaDebidoProceso('Explique con al menos 15 caracteres por qué el aprendiz sale del comité.')


def registrar_evento(remision, accion, actor_id, nota=None, estado_anterior=None):
    evento = RemisionEvento(
        remision=remision, accion=accion, actor_id=actor_id, nota=nota,
        estado_anterior=estado_anterior, estado_nuevo=remision.estado,
    )
    db.session.add(evento)
    return evento
