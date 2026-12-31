"""Reconciliación post-importación SOFIA Plus cuando un aprendiz pasa a estado de baja."""

from __future__ import annotations

from typing import Iterable

from app.helpers import utc_now
from app.models.alertas import Alerta
from app.models.aprendiz import Aprendiz
from app.models.grupo import Grupo, GrupoAprendiz

ESTADOS_BAJA_DEFINITIVA = ('CANCELADO', 'RETIRADO', 'RETIRO_VOLUNTARIO', 'DESERCION', 'TRASLADADO', 'NO_APTO')
ESTADOS_BAJA_RECONCILIACION = ESTADOS_BAJA_DEFINITIVA + ('APLAZADO', 'EN_APLAZAMIENTO', 'CERTIFICADO')


def reconciliar_aprendices_inactivos_post_importacion(
    ficha_id: int,
    aprendices_modificados: Iterable[Aprendiz],
) -> dict[str, int]:
    """Limpia rol administrativo, alertas abiertas y grupos para aprendices que pasan a baja.

    No modifica el módulo bloqueado de turnos de aseo.
    """
    lista = list(aprendices_modificados)
    if not lista:
        return {'roles_limpiados': 0, 'alertas_resueltas': 0, 'grupos_retirados': 0}

    roles_limpiados = 0
    ids_todos: list[int] = []
    ids_definitivos: list[int] = []
    for aprendiz in lista:
        estado = (getattr(aprendiz, 'estado_normalizado', None) or (aprendiz.estado or '')).upper()
        if estado not in ESTADOS_BAJA_RECONCILIACION:
            continue
        if aprendiz.id is None:
            continue
        ids_todos.append(aprendiz.id)
        if estado in ESTADOS_BAJA_DEFINITIVA:
            ids_definitivos.append(aprendiz.id)
        if getattr(aprendiz, 'rol_administrativo', False):
            aprendiz.rol_administrativo = False
            roles_limpiados += 1

    alertas_resueltas = 0
    if ids_todos:
        alertas = Alerta.query.filter(
            Alerta.ficha_id == ficha_id,
            Alerta.aprendiz_id.in_(ids_todos),
            Alerta.estado == 'activa',
        ).all()
        ahora = utc_now()
        for alerta in alertas:
            alerta.estado = 'resuelta'
            alerta.fecha_resuelta = ahora
            nota = 'Cerrada automáticamente por cambio de estado del aprendiz en SOFIA Plus.'
            alerta.observaciones = f'{alerta.observaciones}\n{nota}' if alerta.observaciones else nota
            alertas_resueltas += 1

    grupos_retirados = 0
    if ids_definitivos:
        grupos_ids = [g.id for g in Grupo.query.filter_by(ficha_id=ficha_id).all()]
        if grupos_ids:
            grupos_retirados = (
                GrupoAprendiz.query.filter(
                    GrupoAprendiz.grupo_id.in_(grupos_ids),
                    GrupoAprendiz.aprendiz_id.in_(ids_definitivos),
                ).delete(synchronize_session=False)
            )

    return {
        'roles_limpiados': roles_limpiados,
        'alertas_resueltas': alertas_resueltas,
        'grupos_retirados': int(grupos_retirados or 0),
    }
