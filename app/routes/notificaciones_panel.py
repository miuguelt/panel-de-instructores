"""Rutas de notificaciones en vivo, filtros por categoría y Web Push para el personal."""

from __future__ import annotations

from flask import Blueprint, current_app, jsonify, make_response, request, send_from_directory
from flask_login import current_user, login_required
from sqlalchemy.exc import SQLAlchemyError

from app import db
from app.models.alertas import Notificacion
from app.services.notificaciones_panel_push import (
    registrar_suscripcion_instructor,
    retirar_suscripcion_instructor,
)
from app.services.notificaciones_push import configuracion_push_disponible

notificaciones_panel_bp = Blueprint('notificaciones_panel', __name__)

CATEGORIAS_NOTIFICACION = (
    ('todas', 'Todas'),
    ('programacion', 'Programación'),
    ('ambientes', 'Ambientes'),
    ('equipos', 'Equipos'),
    ('comite', 'Comité'),
    ('seguimiento', 'Seguimiento'),
)
_MAPA_TIPO_CATEGORIA = {
    'programacion': 'programacion',
    'ambientes': 'ambientes',
    'equipos': 'equipos',
    'remision_comite': 'comite',
}


def categoria_notificacion(tipo: str | None) -> str:
    """Agrupa un tipo interno de notificación en su categoría de consulta."""
    return _MAPA_TIPO_CATEGORIA.get(tipo or '', 'seguimiento')


def filtrar_notificaciones_por_categoria(
    notificaciones: list[Notificacion],
    categoria: str | None,
) -> tuple[str, list[Notificacion], dict[str, int]]:
    """Calcula conteos por categoría y devuelve la lista filtrada."""
    conteos = {clave: 0 for clave, _ in CATEGORIAS_NOTIFICACION}
    conteos['todas'] = len(notificaciones)
    for item in notificaciones:
        conteos[categoria_notificacion(item.tipo)] += 1
    elegida = categoria if categoria in conteos else 'todas'
    if elegida == 'todas':
        return elegida, notificaciones, conteos
    filtradas = [item for item in notificaciones if categoria_notificacion(item.tipo) == elegida]
    return elegida, filtradas, conteos


@notificaciones_panel_bp.route('/notificaciones/nuevas')
@login_required
def notificaciones_nuevas_instructor():
    """Entrega los avisos nuevos posteriores al cursor para polling en vivo."""
    try:
        cursor = int(request.args.get('desde_id', '0'))
    except (TypeError, ValueError):
        return jsonify({'error': 'El cursor de notificaciones no es válido.'}), 400
    if cursor < 0:
        return jsonify({'error': 'El cursor de notificaciones no es válido.'}), 400
    items = (
        Notificacion.query.filter(
            Notificacion.destinatario_tipo == 'instructor',
            Notificacion.destinatario_id == current_user.id,
            Notificacion.id > cursor,
        )
        .order_by(Notificacion.id.asc())
        .limit(50)
        .all()
    )
    no_leidas = Notificacion.query.filter_by(
        destinatario_tipo='instructor',
        destinatario_id=current_user.id,
        leida=False,
    ).count()
    nuevo_cursor = max((item.id for item in items), default=cursor)
    respuesta = jsonify({
        'notificaciones': [
            {
                'id': item.id,
                'tipo': item.tipo,
                'categoria': categoria_notificacion(item.tipo),
                'mensaje': item.mensaje,
                'url': item.url,
            }
            for item in items
        ],
        'no_leidas': no_leidas,
        'cursor': nuevo_cursor,
    })
    respuesta.headers['Cache-Control'] = 'private, no-store, max-age=0'
    return respuesta


@notificaciones_panel_bp.route('/notificaciones/suscripcion', methods=['POST', 'DELETE'])
@login_required
def gestionar_suscripcion_push_instructor():
    """Registra o retira una suscripción Web Push del usuario autenticado."""
    if not configuracion_push_disponible():
        return jsonify({'error': 'Los avisos Web Push todavía no están habilitados.'}), 503
    datos = request.get_json(silent=True)
    if not isinstance(datos, dict):
        datos = {}
    try:
        if request.method == 'POST':
            registrar_suscripcion_instructor(current_user, datos)
            return jsonify({'ok': True, 'mensaje': 'Los avisos del navegador quedaron activados.'})
        if not retirar_suscripcion_instructor(current_user, datos.get('endpoint')):
            return jsonify({'error': 'No se encontró una suscripción de esta cuenta.'}), 404
        return jsonify({'ok': True, 'mensaje': 'Los avisos del navegador quedaron desactivados.'})
    except PermissionError:
        db.session.rollback()
        return jsonify({'error': 'Esta suscripción ya está vinculada a otra cuenta.'}), 409
    except ValueError:
        db.session.rollback()
        return jsonify({'error': 'Los datos de la suscripción no son válidos.'}), 400
    except SQLAlchemyError:
        db.session.rollback()
        return jsonify({'error': 'No se pudo guardar la suscripción. Inténtalo de nuevo.'}), 500


@notificaciones_panel_bp.route('/service-worker.js')
def service_worker_panel():
    """Sirve el service worker del panel de instructores, líderes y coordinación."""
    respuesta = make_response(send_from_directory(
        current_app.static_folder, 'js/panel-service-worker.js',
        mimetype='application/javascript',
    ))
    respuesta.headers['Service-Worker-Allowed'] = '/'
    respuesta.headers['Cache-Control'] = 'no-cache'
    return respuesta
