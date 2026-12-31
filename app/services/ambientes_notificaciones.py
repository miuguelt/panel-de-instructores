"""Notificaciones in-app y Web Push (sin SMTP) para ambientes, reservas y control de jornada."""

from __future__ import annotations

from datetime import date
from typing import Iterable
from uuid import uuid4

from app.models.ambiente import Ambiente, NovedadAmbiente, ReservaAmbiente
from app.models.ficha import Ficha
from app.models.instructor import Instructor
from app.services.coordinacion_notificaciones import (
    _lideres_equipos,
    _notificar,
    usuarios_coordinacion_activos,
)


def _clave_unica(prefijo: str) -> str:
    return f'{prefijo}:{uuid4().hex[:10]}'


def _nombre_ambiente(ambiente: Ambiente | None, texto_alterno: str = '') -> str:
    if ambiente is not None:
        return ambiente.etiqueta_completa
    return texto_alterno or 'Ambiente'


def _destinos_coordinacion_y_lideres(
    actor: Instructor | None,
    equipos: Iterable,
) -> list[Instructor]:
    actor_id = actor.id if actor else None
    vistos: set[int] = set()
    destinos: list[Instructor] = []
    for coord in usuarios_coordinacion_activos(excluir_id=actor_id):
        if coord.id not in vistos:
            vistos.add(coord.id)
            destinos.append(coord)
    for _eq, lider in _lideres_equipos(equipos):
        if lider.id != actor_id and lider.id not in vistos:
            vistos.add(lider.id)
            destinos.append(lider)
    return destinos


def notificar_cruce_ambiente(
    actor: Instructor | None,
    ambiente: Ambiente | None,
    fecha_texto: str,
    jornada_etiqueta: str,
    ficha_origen: Ficha | None,
    fichas_conflicto: Iterable[Ficha],
    *,
    origen: str = 'programacion',
    motivo: str | None = None,
    instructores_afectados: Iterable[Instructor | None] = (),
) -> int:
    """Alerta a coordinación, líderes e instructores involucrados por cruce de ambiente."""
    enviados: set[int] = set()
    total = 0
    actor_id = actor.id if actor else None
    actor_nombre = actor.nombre if actor else 'Sistema'
    amb_nombre = _nombre_ambiente(ambiente)
    ficha_cod = ficha_origen.codigo if ficha_origen else 'sin ficha'
    otros_cods = sorted({f.codigo for f in fichas_conflicto if f and f.codigo})
    detalle_otros = f" con {', '.join(otros_cods)}" if otros_cods else ''
    motivo_txt = f' Motivo indicado: {motivo}.' if motivo else ''
    prefijo = _clave_unica(f'amb-cruce:{origen}:{ambiente.id if ambiente else 0}')
    url_destino = '/ambientes/' if origen == 'asistencia' else '/ambientes/parrilla'
    ficha_id = ficha_origen.id if ficha_origen else None

    mensaje = (
        f'Cruce de ambiente en {amb_nombre} ({fecha_texto}, {jornada_etiqueta.lower()}): '
        f'ficha {ficha_cod}{detalle_otros}. Registrado por {actor_nombre}.{motivo_txt}'
    )
    equipos = [ficha_origen.equipo if ficha_origen else None]
    equipos.extend(f.equipo for f in fichas_conflicto if f)

    for destino in _destinos_coordinacion_y_lideres(actor, equipos):
        if _notificar(
            destino.id,
            mensaje,
            'ambientes',
            f'{prefijo}:dest:{destino.id}',
            url_destino,
            ficha_id=ficha_id,
            enviados=enviados,
            excluir_id=actor_id,
        ):
            total += 1

    for inst in instructores_afectados:
        if inst and _notificar(
            inst.id,
            mensaje,
            'ambientes',
            f'{prefijo}:inst:{inst.id}',
            url_destino,
            ficha_id=ficha_id,
            enviados=enviados,
            excluir_id=actor_id,
        ):
            total += 1
    return total


def notificar_cambio_ambiente_asistencia(
    actor: Instructor | None,
    ficha: Ficha,
    fecha: date,
    jornada_etiqueta: str,
    ambiente_anterior_texto: str,
    ambiente_nuevo_texto: str,
    *,
    motivo: str | None = None,
    hay_cruce: bool = False,
) -> int:
    """Informa a coordinación y líder cuando el instructor cambia de ambiente en el llamado a lista."""
    enviados: set[int] = set()
    total = 0
    actor_id = actor.id if actor else None
    actor_nombre = actor.nombre if actor else 'Instructor'
    origen_txt = ambiente_anterior_texto or 'sin ambiente previo'
    motivo_txt = f' Motivo: {motivo}.' if motivo else ''
    cruce_txt = ' (Se detectó cruce en el ambiente destino).' if hay_cruce else ''
    mensaje = (
        f'Cambio de ambiente en llamado a lista: ficha {ficha.codigo} ({fecha:%d/%m/%Y}, '
        f'{jornada_etiqueta.lower()}) pasó de {origen_txt} a {ambiente_nuevo_texto} '
        f'por {actor_nombre}.{motivo_txt}{cruce_txt}'
    )
    prefijo = _clave_unica(f'amb-cambio-asis:{ficha.id}:{fecha.isoformat()}')
    url = f'/ambientes/control-jornada?fecha={fecha.isoformat()}'

    for destino in _destinos_coordinacion_y_lideres(actor, (ficha.equipo,)):
        if _notificar(
            destino.id,
            mensaje,
            'ambientes',
            f'{prefijo}:dest:{destino.id}',
            url,
            ficha_id=ficha.id,
            enviados=enviados,
            excluir_id=actor_id,
        ):
            total += 1
    return total


def notificar_reserva_ambiente(
    actor: Instructor | None,
    reserva: ReservaAmbiente,
    *,
    accion: str = 'creada',
    ambiente_anterior: Ambiente | None = None,
) -> int:
    """Notifica creación, cancelación o reubicación de una reserva puntual de ambiente."""
    enviados: set[int] = set()
    total = 0
    actor_id = actor.id if actor else None
    actor_nombre = actor.nombre if actor else 'Usuario'
    amb_nombre = _nombre_ambiente(reserva.ambiente)
    if accion == 'cancelada':
        motivo_txt = f' Motivo: {reserva.motivo_cancelacion}.' if reserva.motivo_cancelacion else ''
        mensaje = (
            f'{actor_nombre} canceló la reserva «{reserva.titulo}» en {amb_nombre} '
            f'({reserva.fecha:%d/%m/%Y}, {reserva.jornada_etiqueta.lower()}).{motivo_txt}'
        )
    elif accion == 'reubicada':
        prev = _nombre_ambiente(ambiente_anterior) if ambiente_anterior else 'ambiente anterior'
        mensaje = (
            f'{actor_nombre} reubicó la reserva «{reserva.titulo}» de {prev} a {amb_nombre} '
            f'({reserva.fecha:%d/%m/%Y}, {reserva.jornada_etiqueta.lower()}).'
        )
    else:
        mensaje = (
            f'{actor_nombre} reservó {amb_nombre} ({reserva.fecha:%d/%m/%Y}, '
            f'{reserva.jornada_etiqueta.lower()}) para «{reserva.titulo}» ({reserva.tipo_etiqueta}).'
        )
    prefijo = _clave_unica(f'amb-reserva:{reserva.id}:{accion}')
    url = f'/ambientes/reservas?fecha={reserva.fecha.isoformat()}'

    for coord in usuarios_coordinacion_activos(excluir_id=actor_id):
        if _notificar(
            coord.id,
            mensaje,
            'ambientes',
            f'{prefijo}:coord:{coord.id}',
            url,
            ficha_id=reserva.ficha_id,
            enviados=enviados,
            excluir_id=actor_id,
        ):
            total += 1
    if reserva.solicitante_id and reserva.solicitante_id != actor_id:
        if _notificar(
            reserva.solicitante_id,
            mensaje,
            'ambientes',
            f'{prefijo}:sol:{reserva.solicitante_id}',
            url,
            ficha_id=reserva.ficha_id,
            enviados=enviados,
            excluir_id=actor_id,
        ):
            total += 1
    return total


def notificar_novedad_ambiente(
    actor: Instructor | None,
    novedad: NovedadAmbiente,
    *,
    accion: str = 'reportada',
) -> int:
    """Notifica reportes o cierres de novedades de infraestructura en un ambiente."""
    enviados: set[int] = set()
    total = 0
    actor_id = actor.id if actor else None
    actor_nombre = actor.nombre if actor else 'Usuario'
    amb_nombre = _nombre_ambiente(novedad.ambiente)
    prefijo = _clave_unica(f'amb-novedad:{novedad.id}:{accion}')
    url = '/ambientes/catalogo#novedades-ambientes'

    if accion == 'actualizada':
        mensaje = (
            f'{actor_nombre} actualizó a «{novedad.estado_etiqueta}» la novedad en {amb_nombre} '
            f'({novedad.categoria_etiqueta}).'
        )
        if novedad.resolucion:
            mensaje += f' Nota: {novedad.resolucion}.'
        if novedad.reportado_por_id and novedad.reportado_por_id != actor_id:
            if _notificar(
                novedad.reportado_por_id,
                mensaje,
                'ambientes',
                f'{prefijo}:rep:{novedad.reportado_por_id}',
                url,
                enviados=enviados,
                excluir_id=actor_id,
            ):
                total += 1
    else:
        mensaje = (
            f'Nueva novedad ({novedad.severidad_etiqueta.lower()}) en {amb_nombre} '
            f'[{novedad.categoria_etiqueta}] reportada por {actor_nombre}: {novedad.descripcion}'
        )

    for coord in usuarios_coordinacion_activos(excluir_id=actor_id):
        if _notificar(
            coord.id,
            mensaje,
            'ambientes',
            f'{prefijo}:coord:{coord.id}',
            url,
            enviados=enviados,
            excluir_id=actor_id,
        ):
            total += 1
    return total


def notificar_mantenimiento_ambiente(
    actor: Instructor | None,
    ambiente: Ambiente,
    estado_nuevo: str,
    asignaciones_afectadas: Iterable,
    reservas_afectadas: Iterable[ReservaAmbiente],
) -> int:
    """Alerta de inmediato cuando un ambiente con programación o reservas pasa a mantenimiento o inactivo."""
    asigs = list(asignaciones_afectadas)
    reservas = list(reservas_afectadas)
    if not asigs and not reservas:
        return 0
    enviados: set[int] = set()
    total = 0
    actor_id = actor.id if actor else None
    estado_txt = 'en mantenimiento' if estado_nuevo == 'mantenimiento' else 'inactivo'
    fichas_cod = sorted({a.ficha.codigo for a in asigs if a.ficha})
    detalle_partes = []
    if fichas_cod:
        detalle_partes.append(f"fichas afectadas: {', '.join(fichas_cod)}")
    if reservas:
        detalle_partes.append(f'{len(reservas)} reserva(s) activa(s)')
    mensaje = (
        f'Atención: el ambiente {ambiente.etiqueta_completa} quedó {estado_txt} '
        f"({'; '.join(detalle_partes)}). Reubica las sesiones programadas."
    )
    prefijo = _clave_unica(f'amb-estado:{ambiente.id}:{estado_nuevo}')
    url = '/ambientes/'

    equipos = [a.ficha.equipo for a in asigs if a.ficha]
    for destino in _destinos_coordinacion_y_lideres(actor, equipos):
        if _notificar(
            destino.id,
            mensaje,
            'ambientes',
            f'{prefijo}:dest:{destino.id}',
            url,
            enviados=enviados,
            excluir_id=actor_id,
        ):
            total += 1
    for a in asigs:
        if a.instructor_id and _notificar(
            a.instructor_id,
            mensaje,
            'ambientes',
            f'{prefijo}:inst:{a.instructor_id}',
            url,
            ficha_id=a.ficha_id,
            enviados=enviados,
            excluir_id=actor_id,
        ):
            total += 1
    for r in reservas:
        if r.solicitante_id and _notificar(
            r.solicitante_id,
            mensaje,
            'ambientes',
            f'{prefijo}:res:{r.solicitante_id}',
            '/ambientes/reservas',
            ficha_id=r.ficha_id,
            enviados=enviados,
            excluir_id=actor_id,
        ):
            total += 1
    return total


def notificar_recordatorio_llamado_lista(
    actor: Instructor,
    ficha: Ficha,
    fecha: date,
    jornada_etiqueta: str,
    instructores_destino: Iterable[Instructor],
) -> int:
    """Envía recordatorio manual desde Control de jornada al instructor de una ficha pendiente."""
    enviados: set[int] = set()
    total = 0
    prefijo = _clave_unica(f'amb-recordatorio:{ficha.id}:{fecha.isoformat()}')
    url = f'/instructor/fichas/{ficha.id}/asistencia?fecha={fecha.isoformat()}'
    mensaje = (
        f'{actor.nombre} te envía un recordatorio para registrar el llamado a lista de la ficha '
        f'{ficha.codigo} ({fecha:%d/%m/%Y}, jornada {jornada_etiqueta.lower()}).'
    )
    for inst in instructores_destino:
        if inst and _notificar(
            inst.id,
            mensaje,
            'ambientes',
            f'{prefijo}:inst:{inst.id}',
            url,
            ficha_id=ficha.id,
            enviados=enviados,
            excluir_id=actor.id,
        ):
            total += 1
    return total
