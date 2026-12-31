"""Reglas operativas del Comité de Evaluación y Seguimiento (Acuerdo 002/2026).

Incluye:
- Participación estudiantil: Vocero (voz sin voto) y Representante (voz y voto).
- Verificación de quórum deliberatorio y registro de descargos del aprendiz.
- Plazo de recurso de reposición (5 días hábiles) y cálculo de firmeza del acto.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from app import db
from app.helpers import fecha_hoy_colombia, utc_now
from app.models.comite import RemisionComite, RemisionEvento
from app.services.debido_proceso import ReglaDebidoProceso

DIAS_HABILES_RECURSO_REPOSICION = 5


def sumar_dias_habiles(fecha_base: date, dias: int) -> date:
    """Avanza `dias` hábiles (lunes a viernes) desde `fecha_base`."""
    actual = fecha_base
    restantes = max(int(dias), 0)
    while restantes > 0:
        actual += timedelta(days=1)
        if actual.weekday() < 5:
            restantes -= 1
    return actual


def resumen_acuerdo_002(remision: RemisionComite, hoy: date | None = None) -> dict[str, Any]:
    """Resume quórum, representación estudiantil, descargos, recurso y firmeza."""
    fecha_ref = hoy or fecha_hoy_colombia()
    limite_recurso = (
        sumar_dias_habiles(remision.fecha_decision, DIAS_HABILES_RECURSO_REPOSICION)
        if remision.fecha_decision else None
    )
    en_firme = bool(
        remision.fecha_firmeza and remision.fecha_firmeza <= fecha_ref
    ) or bool(
        limite_recurso and not remision.fecha_recurso_reposicion and fecha_ref > limite_recurso
    )
    return {
        'quorum_verificado': remision.acta_comite_quorum is True,
        'tiene_representante': bool((remision.representante_aprendices or '').strip()),
        'tiene_vocero': bool((remision.vocero_aprendices or '').strip()),
        'tiene_descargos': bool((remision.descargos_texto or '').strip()),
        'limite_recurso': limite_recurso,
        'tiene_recurso': bool(remision.fecha_recurso_reposicion),
        'en_firme': en_firme,
        'regla_participacion': (
            'Vocero: voz sin voto · Representante de aprendices: voz y voto (Acuerdo 002/2026).'
        ),
    }


def registrar_quorum_y_descargos(
    remision: RemisionComite,
    *,
    quorum: bool,
    representante: str | None = None,
    vocero: str | None = None,
    descargos_texto: str | None = None,
    origen_normativo: str = 'acuerdo_002_2026',
    actor_id: int | None = None,
) -> RemisionComite:
    """Guarda la constancia de quórum, participación estudiantil y descargos del aprendiz."""
    remision.acta_comite_quorum = bool(quorum)
    remision.representante_aprendices = ' '.join(str(representante or '').split())[:150] or None
    remision.vocero_aprendices = ' '.join(str(vocero or '').split())[:150] or None
    descargos = (descargos_texto or '').strip()
    if descargos:
        remision.descargos_texto = descargos
        remision.descargos_en = remision.descargos_en or utc_now()
    remision.origen_normativo = (origen_normativo or 'acuerdo_002_2026')[:40]
    nota = (
        f'Quórum {"verificado" if quorum else "pendiente"} · '
        f'Representante (voz y voto): {remision.representante_aprendices or "N/R"} · '
        f'Vocero (voz sin voto): {remision.vocero_aprendices or "N/R"}.'
    )
    db.session.add(RemisionEvento(
        remision_id=remision.id, accion='quorum_acuerdo_002',
        estado_anterior=remision.estado, estado_nuevo=remision.estado,
        nota=nota, actor_id=actor_id,
    ))
    db.session.commit()
    return remision


def registrar_recurso_reposicion(
    remision: RemisionComite,
    fecha_recurso: date | None,
    texto_recurso: str,
    *,
    fecha_firmeza: date | None = None,
    actor_id: int | None = None,
) -> RemisionComite:
    """Registra el recurso de reposición y actualiza la fecha de firmeza de la decisión."""
    if not remision.fecha_decision:
        raise ReglaDebidoProceso('Registra primero la decisión del comité antes de cargar un recurso.')
    fecha_rec = fecha_recurso or fecha_hoy_colombia()
    limite = sumar_dias_habiles(remision.fecha_decision, DIAS_HABILES_RECURSO_REPOSICION)
    if fecha_rec > limite:
        raise ReglaDebidoProceso(
            f'El plazo de {DIAS_HABILES_RECURSO_REPOSICION} días hábiles para recurso venció el {limite:%d/%m/%Y}.'
        )
    texto = (texto_recurso or '').strip()
    if len(texto) < 10:
        raise ReglaDebidoProceso('Describe brevemente los motivos del recurso (mínimo 10 caracteres).')
    remision.fecha_recurso_reposicion = fecha_rec
    remision.recurso_reposicion_texto = texto
    remision.fecha_firmeza = fecha_firmeza or sumar_dias_habiles(fecha_rec, DIAS_HABILES_RECURSO_REPOSICION)
    db.session.add(RemisionEvento(
        remision_id=remision.id, accion='recurso_reposicion',
        estado_anterior=remision.estado, estado_nuevo=remision.estado,
        nota=f'Recurso radicado el {fecha_rec:%d/%m/%Y}. Firmeza estimada: {remision.fecha_firmeza:%d/%m/%Y}.',
        actor_id=actor_id,
    ))
    db.session.commit()
    return remision
