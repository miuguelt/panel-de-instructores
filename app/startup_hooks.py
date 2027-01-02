"""Registro de blueprints, hooks de petición, filtros Jinja y context processors."""

from __future__ import annotations

import hashlib
import logging
import os
from datetime import datetime, timedelta

from flask import g, has_request_context, make_response, redirect, request, session, url_for
from flask_login import current_user

from app.startup_filtros import registrar_filtros_jinja

log = logging.getLogger(__name__)


def registrar_blueprints(app):
    app.config['STARTUP_ERRORS'] = []

    def _register(module_path, *blueprints, url_prefix=None):
        try:
            module = __import__(module_path, fromlist=blueprints)
            for name in blueprints:
                app.register_blueprint(getattr(module, name), url_prefix=url_prefix)
        except Exception as exc:
            detalle = f'{module_path}: {type(exc).__name__}: {exc}'
            app.config['STARTUP_ERRORS'].append(detalle)
            log.exception('Fallo al registrar blueprints de %s', module_path)

    _register('app.routes.auth', 'auth_bp')
    _register('app.routes.admin', 'admin_bp', url_prefix='/admin')
    _register('app.routes.cargas', 'cargas_bp')
    _register('app.routes.api', 'api_bp', url_prefix='/api')
    _register('app.routes.instructor', 'instructor_bp', url_prefix='/instructor')
    _register('app.routes.planeacion', 'planeacion_bp', url_prefix='/instructor')
    _register('app.routes.ranking', 'ranking_bp', url_prefix='/instructor')
    _register('app.routes.aseo', 'aseo_bp', url_prefix='/instructor')
    _register('app.routes.seguimiento', 'seguimiento_bp', url_prefix='/instructor')
    _register('app.routes.comite', 'comite_bp', url_prefix='/instructor')
    _register('app.routes.comite_remisiones', 'comite_remision_bp', url_prefix='/instructor')
    _register('app.routes.coordinacion_comite', 'coordinacion_comite_bp', url_prefix='/coordinacion')
    _register('app.routes.aprendiz', 'aprendiz_bp', url_prefix='/aprendiz')
    _register('app.routes.aprendiz_novedades', 'aprendiz_novedades_bp', url_prefix='/aprendiz')
    _register('app.features.personalizacion_aprendiz.routes', 'personalizacion_aprendiz_bp')
    _register('app.features.experiencia_aprendiz.routes', 'experiencia_aprendiz_bp')
    _register('app.routes.grupo_aprendiz', 'grupo_aprendiz_bp')
    _register('app.routes.aseo', 'aseo_aprendiz_bp', url_prefix='/aprendiz')
    _register('app.routes.seguimiento', 'aprendiz_seguimiento_bp', url_prefix='/aprendiz')
    _register('app.routes.grupos', 'grupos_bp', url_prefix='/instructor')
    _register('app.routes.atencion', 'atencion_bp', url_prefix='/instructor')
    _register('app.routes.formatos', 'formatos_bp', url_prefix='/instructor')
    _register('app.tyt.vistas', 'tyt_bp', url_prefix='/instructor')
    _register('app.routes.programacion', 'programacion_bp', url_prefix='/programacion')
    _register('app.routes.equipos', 'equipos_bp', url_prefix='/programacion/equipos')
    _register('app.routes.notificaciones_panel', 'notificaciones_panel_bp', url_prefix='/instructor')
    _register('app.routes.coordinacion_tablero', 'coordinacion_tablero_bp', url_prefix='/coordinacion')
    _register('app.routes.coordinacion_gestion', 'coordinacion_gestion_bp')
    _register('app.routes.torre_control', 'torre_control_bp')
    _register('app.routes.fase3_institucional', 'fase3_bp')
    _register('app.routes.fase3_exportaciones', 'fase3_exportaciones_bp')
    _register('app.routes.ambientes', 'ambientes_bp', url_prefix='/ambientes')

    from app.services.cargas_confirmacion import registrar_confirmaciones
    registrar_confirmaciones(app)

    if app.config['STARTUP_ERRORS']:
        log.critical(
            'La aplicacion arranco en modo DEGRADADO. Rutas no disponibles: %s',
            ' | '.join(app.config['STARTUP_ERRORS']),
        )


def registrar_before_teardown(app, db):
    from app.services.permisos import bloquear_escritura_coordinacion_en_ficha_ajena

    app.before_request(bloquear_escritura_coordinacion_en_ficha_ajena)

    @app.before_request
    def interceptar_cambio_password_obligatorio():
        nombre_remember = app.config.get('REMEMBER_COOKIE_NAME', 'remember_token')
        if not session.get('_user_id') and nombre_remember not in request.cookies:
            return None
        if not current_user.is_authenticated:
            return None
        if getattr(current_user, 'debe_cambiar_password', False):
            destino = 'auth.cambiar_password_obligatorio'
        elif getattr(current_user, 'perfil_completo', True) is False:
            destino = 'auth.completar_perfil'
        else:
            return None
        endpoint = request.endpoint or ''
        rutas_permitidas = {destino, 'auth.logout', 'static', 'health', 'favicon'}
        if (
            endpoint not in rutas_permitidas
            and not endpoint.startswith('static.')
            and not request.path.startswith('/static/')
        ):
            if request.headers.get('HX-Request'):
                resp = make_response('', 200)
                resp.headers['HX-Redirect'] = url_for(destino)
                return resp
            return redirect(url_for(destino))

    @app.before_request
    def registrar_ultima_conexion_activa():
        nombre_remember = app.config.get('REMEMBER_COOKIE_NAME', 'remember_token')
        if not session.get('_user_id') and nombre_remember not in request.cookies:
            return None
        endpoint = request.endpoint or ''
        if endpoint in ('static', 'health', 'favicon') or endpoint.startswith('static.') or request.path.startswith('/static/'):
            return None
        if not current_user.is_authenticated:
            return None
        from app.helpers import utc_now
        from app.models.instructor import Instructor

        if not isinstance(current_user, Instructor):
            return None
        ahora = utc_now()
        ultima = getattr(current_user, 'ultima_conexion', None)
        if ultima is None or (ahora - ultima) >= timedelta(minutes=5):
            try:
                db.session.execute(
                    db.update(Instructor)
                    .where(Instructor.id == current_user.id)
                    .values(ultima_conexion=ahora)
                )
                db.session.commit()
                current_user.ultima_conexion = ahora
            except Exception:
                db.session.rollback()

    @app.teardown_request
    def _limpiar_usuario_solicitud(exc=None):
        g.pop('_login_user', None)


def registrar_filtros_y_contexto(app, db):
    def _alertas_modulo(ficha_id, categoria):
        if not current_user.is_authenticated or not ficha_id:
            return []
        cache_key = f'_alertas_modulo_{ficha_id}_{categoria}'
        if hasattr(g, cache_key):
            todas = getattr(g, cache_key)
        else:
            try:
                from app.services.recomendaciones import obtener_recomendaciones_ficha
                todas = obtener_recomendaciones_ficha(ficha_id, categorias={categoria})
                setattr(g, cache_key, todas)
            except Exception:
                log.warning('No se pudieron cargar alertas de módulo (ficha_id=%s, categoria=%s).', ficha_id, categoria, exc_info=True)
                todas = []
                setattr(g, cache_key, todas)
        return [r for r in todas if r.categoria == categoria]

    def _alertas_aprendiz(ficha_id, aprendiz_id):
        if not current_user.is_authenticated or not ficha_id or not aprendiz_id:
            return []
        cache_key = f'_alertas_aprendiz_{aprendiz_id}'
        if hasattr(g, cache_key):
            return getattr(g, cache_key)
        try:
            from app.services.recomendaciones import obtener_recomendaciones_aprendiz
            todas = obtener_recomendaciones_aprendiz(ficha_id, aprendiz_id)
            setattr(g, cache_key, todas)
            return todas
        except Exception:
            log.warning('No se pudieron cargar alertas de aprendiz (ficha_id=%s, aprendiz_id=%s).', ficha_id, aprendiz_id, exc_info=True)
            return []

    from app.services.permisos import es_solo_lectura_ficha

    app.jinja_env.globals['alertas_modulo'] = _alertas_modulo
    app.jinja_env.globals['alertas_aprendiz'] = _alertas_aprendiz
    app.jinja_env.globals['es_solo_lectura_ficha'] = es_solo_lectura_ficha
    registrar_filtros_jinja(app)

    from app.navegacion import registrar as registrar_navegacion
    registrar_navegacion(app)

    _static_v_cache = {}
    _alertas_coord_cache = {}
    app.extensions['limpiar_cache_alertas_coordinacion'] = _alertas_coord_cache.clear

    @app.context_processor
    def inyectar_alertas_programacion():
        if not has_request_context():
            return {
                'alertas_programacion': 0,
                'cambios_programacion_pendientes': 0,
                'pendientes_comite': 0,
                'alertas_ambientes': 0,
            }
        if 'panel.alertas_coordinacion' in request.environ:
            return request.environ['panel.alertas_coordinacion']
        usar_cache = bool(current_user.is_authenticated and not app.config.get('TESTING'))
        clave_cache = None
        if usar_cache:
            import time
            from app.helpers import fecha_hoy_colombia

            clave_cache = (current_user.id, current_user.rol, fecha_hoy_colombia())
            guardado = _alertas_coord_cache.get(clave_cache)
            if guardado and time.monotonic() - guardado[0] < 30.0:
                request.environ['panel.alertas_coordinacion'] = guardado[1]
                return guardado[1]
        total = 0
        cambios_pend = 0
        pend_comite = 0
        alertas_amb = 0
        try:
            from app.services.permisos import puede_entrar_a_coordinacion
            if current_user.is_authenticated and puede_entrar_a_coordinacion():
                from app.services.programacion_instructores import contar_alertas_semana
                total = contar_alertas_semana(current_user)
            if current_user.is_authenticated and getattr(current_user, 'es_coordinacion', False):
                from app.services.comite_coordinacion import contar_pendientes_comite
                from app.services.programacion_historial import contar_cambios_pendientes
                cambios_pend = contar_cambios_pendientes(current_user)
                pend_comite = contar_pendientes_comite()
            if current_user.is_authenticated:
                from app.services.ambientes_horarios import contar_alertas_ambientes_hoy
                alertas_amb = contar_alertas_ambientes_hoy()
        except Exception:
            log.warning('No se pudieron contar los indicadores de coordinación; se muestra 0.', exc_info=True)
            db.session.rollback()
        datos = {
            'alertas_programacion': total,
            'cambios_programacion_pendientes': cambios_pend,
            'pendientes_comite': pend_comite,
            'alertas_ambientes': alertas_amb,
        }
        if usar_cache and clave_cache is not None:
            import time

            _alertas_coord_cache[clave_cache] = (time.monotonic(), datos)
        request.environ['panel.alertas_coordinacion'] = datos
        return datos

    @app.context_processor
    def inyectar_notificaciones():
        no_leidas = 0
        cursor_inicial = 0
        push_habilitado = False
        vapid_public_key = ''
        if current_user.is_authenticated:
            if hasattr(g, '_notificaciones_resumen'):
                no_leidas, cursor_inicial = g._notificaciones_resumen
            else:
                try:
                    from app.models.alertas import Notificacion
                    no_leidas = Notificacion.query.filter_by(
                        destinatario_tipo='instructor',
                        destinatario_id=current_user.id,
                        leida=False,
                    ).count()
                    cursor_inicial = (
                        db.session.query(db.func.max(Notificacion.id))
                        .filter_by(destinatario_tipo='instructor', destinatario_id=current_user.id)
                        .scalar()
                        or 0
                    )
                    g._notificaciones_resumen = (no_leidas, cursor_inicial)
                except Exception:
                    log.warning('No se pudo contar notificaciones; se muestra 0.', exc_info=True)
                    db.session.rollback()
            try:
                from app.services.notificaciones_push import configuracion_push_disponible
                push_habilitado = bool(configuracion_push_disponible())
                vapid_public_key = app.config.get('VAPID_PUBLIC_KEY', '') if push_habilitado else ''
            except Exception:
                push_habilitado = False

        static_v = _static_v_cache.get('v')
        if static_v is None or app.debug:
            try:
                css_file = os.path.join(app.root_path, 'static', 'css', 'styles.css')
                if os.path.isfile(css_file):
                    with open(css_file, 'rb') as archivo:
                        static_v = hashlib.sha256(archivo.read()).hexdigest()[:16]
                    _static_v_cache['v'] = static_v
                else:
                    static_v = '1.0'
            except Exception:
                log.warning('No se pudo calcular el hash de styles.css; usando fallback 1.0.', exc_info=True)
                static_v = '1.0'

        return {
            'notificaciones_no_leidas': no_leidas,
            'notificaciones_cursor_inicial': cursor_inicial,
            'push_habilitado': push_habilitado,
            'vapid_public_key': vapid_public_key,
            'datetime': datetime,
            'max_upload_bytes': (app.config.get('MAX_RESUMABLE_UPLOAD_BYTES')
                                 if app.config.get('CARGAS_REANUDABLES_ENABLED')
                                 else app.config.get('MAX_UPLOAD_BYTES')) or 0,
            'max_legacy_upload_bytes': app.config.get('MAX_UPLOAD_BYTES') or 0,
            'max_request_bytes': app.config.get('MAX_CONTENT_LENGTH') or 0,
            'resumable_upload': {
                'enabled': app.config.get('CARGAS_REANUDABLES_ENABLED', False),
                'maxBytes': app.config.get('MAX_RESUMABLE_UPLOAD_BYTES', 2 * 1024**3),
                'chunkBytes': app.config.get('CARGAS_BLOQUE_BYTES', 4 * 1024**2),
                'url': '/cargas',
            },
            'extensiones_carga': ','.join('.' + ext for ext in sorted(app.config['ALLOWED_EXTENSIONS'])),
            'static_v': static_v,
            'alertas_modulo': _alertas_modulo,
            'alertas_aprendiz': _alertas_aprendiz,
        }
