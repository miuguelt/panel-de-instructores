"""Auxiliares de parámetros, contexto, permisos y respuestas para rutas de programación."""

from __future__ import annotations
from app.helpers import fecha_hoy_colombia

from calendar import monthrange
from datetime import date, timedelta
from typing import Any

from flask import flash, jsonify, redirect, request, url_for
from flask_login import current_user
from sqlalchemy.orm import joinedload

from app import db
from app.models.equipo import EquipoEjecutor
from app.models.ficha import Ficha
from app.models.instructor import Instructor
from app.models.programacion import JORNADAS
from app.services import programacion_instructores as pi
from app.services.permisos import ids_equipos_liderados, puede_programar
from app.services.programacion_perspectivas import PERSPECTIVAS

VISTAS = ('semana', 'mes')
NOMBRES_MES = (
    'enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio',
    'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre',
)


def rango_de_vista(vista: str, fecha: date) -> tuple[date, date, date, date]:
    """(desde, hasta, anterior, siguiente) para la semana (lunes a sábado) o el mes."""
    if vista == 'mes':
        desde = fecha.replace(day=1)
        hasta = fecha.replace(day=monthrange(fecha.year, fecha.month)[1])
        anterior = (desde - timedelta(days=1)).replace(day=1)
        siguiente = hasta + timedelta(days=1)
        return desde, hasta, anterior, siguiente
    lunes = pi.lunes_de(fecha)
    return lunes, lunes + timedelta(days=5), lunes - timedelta(days=7), lunes + timedelta(days=7)


def titulo_de_rango(vista: str, desde: date, hasta: date) -> str:
    """Genera el encabezado legible del mes o de la semana."""
    if vista == 'mes':
        return f'{NOMBRES_MES[desde.month - 1].capitalize()} de {desde.year}'
    if desde.month == hasta.month:
        return f'Semana del {desde.day} al {hasta.day} de {NOMBRES_MES[hasta.month - 1]} de {hasta.year}'
    return (
        f'Semana del {desde.day} de {NOMBRES_MES[desde.month - 1]} '
        f'al {hasta.day} de {NOMBRES_MES[hasta.month - 1]} de {hasta.year}'
    )


def _entero(valor) -> int | None:
    try:
        return int(valor) if valor not in (None, '') else None
    except (TypeError, ValueError):
        return None


def parametros_vista(fuente, vista_defecto: str = 'mes', desde_post: bool = False) -> dict[str, Any]:
    """Normaliza vista, perspectiva, fecha y filtros desde GET o POST."""
    vista = fuente.get('vista') if fuente.get('vista') in VISTAS else vista_defecto
    perspectiva_defecto = 'equipos' if vista == 'semana' else 'general'
    perspectiva = fuente.get('perspectiva') if fuente.get('perspectiva') in PERSPECTIVAS else perspectiva_defecto
    fecha = pi.parsear_fecha(fuente.get('fecha')) or fecha_hoy_colombia()
    programa = ' '.join(str(fuente.get('programa') or '').split()) or None
    if 'jornada_filtro' in fuente:
        jornada_raw = fuente.get('jornada_filtro')
    elif desde_post:
        jornada_raw = None
    else:
        jornada_raw = fuente.get('jornada')
    jornada = jornada_raw if jornada_raw in JORNADAS else None
    return {
        'vista': vista,
        'perspectiva': perspectiva,
        'fecha': fecha,
        'equipo': _entero(fuente.get('equipo')),
        'programa': programa,
        'jornada': jornada,
    }


def url_calendario(params: dict[str, Any], fecha: date | None = None) -> str:
    """Construye la URL del calendario conservando perspectiva y filtros activos."""
    return url_for(
        'programacion.calendario',
        vista=params['vista'],
        perspectiva=params['perspectiva'],
        fecha=(fecha or params['fecha']).isoformat(),
        equipo=params['equipo'] or None,
        programa=params['programa'] or None,
        jornada=params['jornada'] or None,
    )


def quiere_json() -> bool:
    """Indica si el cliente prefiere JSON frente a HTML según la cabecera Accept."""
    return request.accept_mimetypes['application/json'] > request.accept_mimetypes['text/html']


def es_peticion_inline() -> bool:
    """Indica si la solicitud proviene del tablero interactivo sin recarga de página."""
    return request.headers.get('X-Prg-Inline') == '1' or request.form.get('inline') == '1'


def responder_exito(params: dict[str, Any], mensaje: str, fecha: date | None = None):
    """Guarda el mensaje flash y responde JSON 200 o redirección HTML."""
    flash(mensaje, 'success')
    destino = url_calendario(params, fecha)
    if quiere_json():
        return jsonify(ok=True, redirect=destino), 200
    return redirect(destino)


def responder_error(params: dict[str, Any], error: pi.ErrorProgramacion):
    """Revierte la sesión y responde JSON 409/422 o redirección con flash de error."""
    db.session.rollback()
    if quiere_json() or es_peticion_inline():
        codigo = getattr(error, 'codigo', 'validacion')
        estado = 409 if codigo in ('choque', 'choque_ficha', 'choque_ambiente') else 422
        return jsonify(
            ok=False,
            error=str(error),
            codigo=codigo,
            detalle=getattr(error, 'detalle', None),
        ), estado
    flash(str(error), 'error')
    return redirect(url_calendario(params))


def equipos_del_usuario(usuario=None) -> list[EquipoEjecutor]:
    """Lista los equipos visibles en el filtro para coordinación o líder."""
    actor = usuario or current_user
    if getattr(actor, 'es_coordinacion', False):
        return EquipoEjecutor.query.filter_by(activo=True).order_by(EquipoEjecutor.nombre).all()
    return actor.equipos_liderados


def fichas_visibles(equipo_id: int | None = None, usuario=None) -> list[Ficha]:
    """Fichas que el usuario puede consultar en las perspectivas del calendario."""
    actor = usuario or current_user
    consulta = Ficha.query.options(joinedload(Ficha.equipo))
    if getattr(actor, 'es_coordinacion', False):
        if equipo_id:
            consulta = consulta.filter(Ficha.equipo_id == equipo_id)
        return consulta.order_by(Ficha.codigo).all()
    equipos = ids_equipos_liderados(actor)
    if not equipos:
        return []
    equipos_filtro = {equipo_id} if (equipo_id and equipo_id in equipos) else equipos
    return consulta.filter(Ficha.equipo_id.in_(equipos_filtro)).order_by(Ficha.codigo).all()


def autorizar_par(instructor: Instructor | None, ficha: Ficha | None) -> None:
    """Valida que el usuario pueda programar a `instructor` en `ficha`."""
    if instructor and ficha and not puede_programar(instructor, ficha):
        raise pi.ErrorProgramacion(
            'Solo puedes programar a instructores de tu equipo, o a instructores de otros '
            'equipos en competencias transversales de las fichas de tu equipo. Pide a '
            'coordinación esta asignación.'
        )


def autorizar_datos(datos: dict[str, Any]) -> None:
    """Resuelve instructor y ficha del formulario y verifica permisos de programación."""
    instructor = db.session.get(Instructor, _entero(datos.get('instructor_id')) or 0)
    ficha = db.session.get(Ficha, _entero(datos.get('ficha_id')) or 0)
    autorizar_par(instructor, ficha)


def normalizar_disponibilidad(res: dict[str, Any]) -> dict[str, Any]:
    """Adapta el resultado de `disponibilidad_en_rango` al contrato JSON del frontend."""
    instructores_map = {
        str(it['instructor_id']): {
            **it,
            'id': it['instructor_id'],
            'bloqueo_equipo_tecnica': 'cruce_equipo_tecnica' in it.get('motivos_bloqueo', []),
            'resumen': it.get('mensaje') or '',
        }
        for it in res['instructores']
    }
    return {
        'valido': True,
        'error': None,
        'dias_habiles': len(res['fechas_solicitadas']),
        'fecha_inicio': res['fecha_inicio'],
        'fecha_fin': res['fecha_fin'],
        'jornada': res['jornada'],
        'permitir_traslape_ficha': bool(res.get('permitir_traslape_ficha', False)),
        'choques_ficha': res.get('choques_ficha', []),
        'ambiente_efectivo': res.get('ambiente_efectivo'),
        'choque_ambiente': bool(res.get('choque_ambiente', False)),
        'requiere_compartir_ambiente': bool(res.get('requiere_compartir_ambiente', False)),
        'mensaje_choque_ambiente': res.get('mensaje_choque_ambiente') or '',
        'alerta_mantenimiento': res.get('alerta_mantenimiento') or '',
        'alerta_aforo': res.get('alerta_aforo'),
        'horas_sesion': res.get('horas_sesion'),
        'instructores': instructores_map,
        'lista_instructores': res['instructores'],
        'disponibles': res['disponibles'],
        'bloqueados': res['bloqueados'],
    }
