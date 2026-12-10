"""Rutas base (/health, /favicon.ico, /) y manejadores de errores HTTP."""

from __future__ import annotations

import logging

from flask import flash, jsonify, redirect, render_template, request, send_from_directory, url_for
from flask_login import current_user
from flask_wtf.csrf import CSRFError
from werkzeug.exceptions import HTTPException

log = logging.getLogger(__name__)


def registrar_rutas_base_y_errores(app, db, inventario_uploads_fn, secret_key_ephemeral):
    @app.route('/health')
    def health():
        """Health check de Coolify y del HEALTHCHECK de Docker."""
        uploads_raw = app.config.get('UPLOADS_ESTADO') or {}
        uploads = {'escribible': bool(uploads_raw.get('escribible'))}
        startup_errors = app.config.get('STARTUP_ERRORS', [])
        estado = {
            'status': 'ok',
            'database': 'connected',
            'database_engine': db.engine.dialect.name,
            'rate_limiter': app.config.get('LIMITER_BACKEND'),
            'secret_key': 'efimera (revisar SECRET_KEY)' if secret_key_ephemeral else 'ok',
            'uploads': uploads,
            'startup_errors_count': len(startup_errors),
        }
        try:
            with db.engine.connect():
                pass
        except Exception as exc:
            estado['status'] = 'degraded'
            estado['database'] = 'unavailable'
            estado['database_error'] = type(exc).__name__
            log.error('Health check: sin conexión a la base de datos (%s).', type(exc).__name__)

        if request.args.get('uploads') == '1':
            inv = inventario_uploads_fn(app.config.get('UPLOAD_FOLDER'))
            inv.pop('error', None)
            uploads.update(inv)
            estado['uploads'] = uploads

        if startup_errors or secret_key_ephemeral or not uploads.get('escribible'):
            estado['status'] = 'degraded'
        return jsonify(estado), 200

    @app.route('/favicon.ico')
    def favicon():
        """Sirve el ícono institucional en la ruta estándar /favicon.ico."""
        return send_from_directory(app.static_folder, 'favicon.ico', mimetype='image/x-icon')

    @app.route('/')
    def index():
        return redirect(url_for('auth.login'))

    @app.errorhandler(404)
    def pagina_no_encontrada(_error):
        return render_template(
            'errors/error.html',
            codigo=404,
            titulo='Página no encontrada',
            mensaje='El enlace puede estar incompleto o el recurso ya no está disponible.',
        ), 404

    @app.errorhandler(CSRFError)
    def token_csrf_invalido(error):
        """Token expirado o sesión perdida: reintentar, no un 500."""
        from app.services.cargas_http import es_carga_xhr

        if request.blueprint == 'cargas':
            from app.services.cargas_errores import ErrorCarga, respuesta_error
            return respuesta_error(ErrorCarga(
                'csrf_vencido',
                'La sesión del formulario venció. Recargue la página para continuar; el avance confirmado se conserva.',
                400,
                'recargar_formulario',
            ))
        if es_carga_xhr():
            return jsonify(
                ok=False,
                reload=True,
                message='La sesión del formulario expiró. Recarga la página, selecciona el archivo y vuelve a intentarlo.',
            ), 400
        es_peticion_json = (
            request.headers.get('X-Requested-With') == 'XMLHttpRequest'
            or request.is_json
            or request.accept_mimetypes.best == 'application/json'
        )
        if es_peticion_json:
            mensaje_csrf = 'Tu sesión expiró. Recarga la página e inténtalo de nuevo.'
            return jsonify(ok=False, reload=True, error=mensaje_csrf, message=mensaje_csrf), 400
        log.info('CSRF rechazado en %s: %s', request.path, error.description)
        flash('La sesión del formulario expiró. Vuelve a intentarlo.', 'error')
        if request.method == 'POST':
            if (
                request.endpoint in {
                    'aprendiz.pedir_turno',
                    'aprendiz.cancelar_turno',
                    'aprendiz.subir_evidencia',
                    'aprendiz.subir_evidencia_plan',
                    'aprendiz.adjuntar_soporte_inasistencia',
                }
                and request.view_args
                and 'ficha_id' in request.view_args
            ):
                return redirect(url_for('aprendiz.panel', ficha_id=request.view_args['ficha_id']))
            destino = url_for('instructor.dashboard') if current_user.is_authenticated else url_for('auth.login')
            return redirect(destino)
        return render_template(
            'errors/error.html',
            codigo=400,
            titulo='Sesión expirada',
            mensaje='Vuelve a cargar la página e inténtalo de nuevo.',
        ), 400

    @app.errorhandler(413)
    def archivo_demasiado_grande(_error):
        limite_bytes = app.config.get('MAX_UPLOAD_BYTES') or app.config['MAX_CONTENT_LENGTH']
        limite_mb = limite_bytes / (1024 * 1024)
        limite_texto = f'{limite_mb:.1f}'.rstrip('0').rstrip('.')
        from app.services.cargas_http import es_carga_xhr

        if es_carga_xhr():
            return jsonify(
                ok=False,
                message=f'La carga supera el límite de {limite_texto} MiB. Reduce el tamaño del archivo o carga los documentos por separado.',
            ), 413
        if request.endpoint == 'aprendiz.subir_evidencia' and request.view_args and 'ficha_id' in request.view_args:
            flash(
                f'No se pudo cargar la evidencia: la subida supera el límite de {limite_texto} MiB. '
                'Reduce el tamaño del ZIP y vuelve a intentarlo.',
                'error',
            )
            return redirect(url_for('aprendiz.panel', ficha_id=request.view_args['ficha_id']))
        return render_template(
            'errors/error.html',
            codigo=413,
            titulo='El archivo es demasiado grande',
            mensaje=f'El tamaño máximo permitido es de {limite_texto} MiB.',
        ), 413

    @app.errorhandler(500)
    @app.errorhandler(Exception)
    def error_interno_servidor(error):
        if isinstance(error, HTTPException):
            return error
        db.session.rollback()
        log.exception('Error interno no controlado en %s: %s', request.path, error)
        if request.is_json or request.path.startswith('/api/') or request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'error': 'Error interno del servidor.', 'detalle': str(error) if app.debug else None}), 500
        return render_template(
            'errors/error.html',
            codigo=500,
            titulo='Error interno del servidor',
            mensaje='Ocurrió un problema inesperado al procesar la solicitud.',
        ), 500
