"""Reservas puntuales de ambientes libres (comités, reuniones, pruebas TyT, nivelaciones, eventos)."""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy.orm import joinedload

from app import db
from app.helpers import utc_now
from app.models.ambiente import TIPOS_RESERVA_AMBIENTE, Ambiente, ReservaAmbiente
from app.models.ficha import Ficha
from app.models.programacion import JORNADAS
from app.services.ambientes_catalogo import ErrorAmbiente
from app.services.ambientes_horarios import detectar_choques_ambiente
from app.services.ambientes_notificaciones import notificar_reserva_ambiente
from app.services.festivos import nombre_festivo_colombia
from app.services.permisos import puede_gestionar_reserva
from app.services.programacion_base import parsear_fecha


def listar_reservas(
    *,
    desde: date | None = None,
    hasta: date | None = None,
    ambiente_id: int | None = None,
    incluir_canceladas: bool = False,
) -> list[ReservaAmbiente]:
    """Lista reservas puntuales ordenadas por fecha y jornada."""
    consulta = ReservaAmbiente.query.options(
        joinedload(ReservaAmbiente.ambiente),
        joinedload(ReservaAmbiente.ficha),
        joinedload(ReservaAmbiente.solicitante),
        joinedload(ReservaAmbiente.cancelada_por),
    )
    if not incluir_canceladas:
        consulta = consulta.filter(ReservaAmbiente.estado == 'activa')
    if desde:
        consulta = consulta.filter(ReservaAmbiente.fecha >= desde)
    if hasta:
        consulta = consulta.filter(ReservaAmbiente.fecha <= hasta)
    if ambiente_id:
        consulta = consulta.filter(ReservaAmbiente.ambiente_id == ambiente_id)
    return consulta.order_by(ReservaAmbiente.fecha.asc(), ReservaAmbiente.jornada.asc(), ReservaAmbiente.id.desc()).all()


def crear_reserva(datos: dict[str, Any], usuario) -> ReservaAmbiente:
    """Crea una reserva directa inmediata verificando disponibilidad del ambiente."""
    amb_raw = str(datos.get('ambiente_id') or '').strip()
    if not amb_raw.isdigit():
        raise ErrorAmbiente('Selecciona un ambiente para reservar.')
    ambiente = db.session.get(Ambiente, int(amb_raw))
    if not ambiente or not ambiente.esta_disponible:
        raise ErrorAmbiente('El ambiente seleccionado no está disponible para reservas.')

    fecha = parsear_fecha(datos.get('fecha'))
    if not fecha:
        raise ErrorAmbiente('Indica una fecha válida para la reserva.')
    if fecha.weekday() == 6:
        raise ErrorAmbiente('No se crean reservas para el día domingo.')
    festivo = nombre_festivo_colombia(fecha)
    if festivo:
        raise ErrorAmbiente(f'No se crean reservas en festivo de Colombia ({festivo}).')

    jornada = (datos.get('jornada') or '').strip()
    if jornada not in JORNADAS:
        raise ErrorAmbiente('Selecciona la jornada: mañana, tarde o noche.')

    tipo_actividad = (datos.get('tipo_actividad') or 'reunion').strip()
    if tipo_actividad not in TIPOS_RESERVA_AMBIENTE:
        raise ErrorAmbiente('Selecciona un tipo de actividad válido.')

    titulo = ' '.join(str(datos.get('titulo') or '').split())[:160]
    if not titulo:
        raise ErrorAmbiente('Escribe el título o actividad de la reserva.')
    motivo = ' '.join(str(datos.get('motivo') or '').split())[:300] or None

    ficha_id = None
    ficha_raw = str(datos.get('ficha_id') or '').strip()
    if ficha_raw:
        if ficha_raw.isdigit() and db.session.get(Ficha, int(ficha_raw)) is not None:
            ficha_id = int(ficha_raw)
        else:
            raise ErrorAmbiente('La ficha asociada no es válida.')

    choque = detectar_choques_ambiente(
        ambiente.id,
        None,
        fecha,
        fecha,
        1 << fecha.weekday(),
        jornada,
    )
    if choque['hay_choque']:
        raise ErrorAmbiente(
            f'El ambiente {ambiente.etiqueta_completa} ya está ocupado el {fecha:%d/%m/%Y} '
            f'({JORNADAS[jornada].lower()}). Elige otro ambiente libre o jornada.',
            codigo='choque',
            detalle=choque,
        )

    reserva = ReservaAmbiente(
        ambiente_id=ambiente.id,
        fecha=fecha,
        jornada=jornada,
        tipo_actividad=tipo_actividad,
        titulo=titulo,
        motivo=motivo,
        ficha_id=ficha_id,
        solicitante_id=getattr(usuario, 'id', None),
        estado='activa',
    )
    db.session.add(reserva)
    db.session.flush()
    notificar_reserva_ambiente(usuario, reserva, accion='creada')
    db.session.commit()
    return reserva


def cancelar_reserva(reserva: ReservaAmbiente, usuario, motivo: Any = None) -> ReservaAmbiente:
    """Cancela una reserva activa si el usuario es su solicitante, coordinación o admin."""
    if not puede_gestionar_reserva(reserva, usuario):
        raise ErrorAmbiente('No tienes permiso para cancelar esta reserva.', codigo='permiso')
    if not reserva.esta_activa:
        raise ErrorAmbiente('Esta reserva ya estaba cancelada.')
    reserva.estado = 'cancelada'
    reserva.cancelada_por_id = getattr(usuario, 'id', None)
    reserva.cancelada_en = utc_now()
    reserva.motivo_cancelacion = ' '.join(str(motivo or '').split())[:300] or None
    db.session.flush()
    notificar_reserva_ambiente(usuario, reserva, accion='cancelada')
    db.session.commit()
    return reserva


def reubicar_reserva(
    reserva: ReservaAmbiente,
    nuevo_ambiente_id: Any,
    nueva_fecha_raw: Any,
    nueva_jornada: str,
    usuario,
    motivo: Any = None,
) -> ReservaAmbiente:
    """Permite a coordinación o admin mover una reserva a otro ambiente, fecha o jornada libre."""
    if not getattr(usuario, 'es_coordinacion', False):
        raise ErrorAmbiente('Solo coordinación o administración pueden reubicar reservas.', codigo='permiso')
    if not reserva.esta_activa:
        raise ErrorAmbiente('No se puede reubicar una reserva cancelada.')
    if not str(nuevo_ambiente_id or '').isdigit():
        raise ErrorAmbiente('Selecciona el nuevo ambiente.')
    ambiente_dest = db.session.get(Ambiente, int(nuevo_ambiente_id))
    if not ambiente_dest or not ambiente_dest.esta_disponible:
        raise ErrorAmbiente('El ambiente destino no está disponible.')
    nueva_fecha = parsear_fecha(nueva_fecha_raw) or reserva.fecha
    if nueva_fecha.weekday() == 6:
        raise ErrorAmbiente('No se puede reubicar una reserva al día domingo.')
    festivo = nombre_festivo_colombia(nueva_fecha)
    if festivo:
        raise ErrorAmbiente(f'No se puede reubicar una reserva a un festivo de Colombia ({festivo}).')
    jornada_dest = (nueva_jornada or reserva.jornada).strip()
    if jornada_dest not in JORNADAS:
        raise ErrorAmbiente('Selecciona una jornada válida.')

    choque = detectar_choques_ambiente(
        ambiente_dest.id,
        None,
        nueva_fecha,
        nueva_fecha,
        1 << nueva_fecha.weekday(),
        jornada_dest,
        excluir_reserva_id=reserva.id,
    )
    if choque['hay_choque']:
        raise ErrorAmbiente(
            f'El ambiente destino {ambiente_dest.etiqueta_completa} ya está ocupado en esa fecha y jornada.',
            codigo='choque',
            detalle=choque,
        )

    ambiente_anterior = reserva.ambiente
    reserva.ambiente = ambiente_dest
    reserva.ambiente_id = ambiente_dest.id
    reserva.fecha = nueva_fecha
    reserva.jornada = jornada_dest
    nota = ' '.join(str(motivo or '').split())[:300]
    if nota:
        reserva.motivo = nota
    db.session.flush()
    notificar_reserva_ambiente(usuario, reserva, accion='reubicada', ambiente_anterior=ambiente_anterior)
    db.session.commit()
    return reserva
