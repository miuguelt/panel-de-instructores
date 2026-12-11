"""Infraestructura de arranque: Redis, uploads y caché de estáticos."""

from __future__ import annotations

import hashlib
import logging
import os
import re
import time
from urllib.parse import quote

from flask import request

log = logging.getLogger(__name__)
STATIC_MAX_AGE = 31536000  # 1 año: la URL cambia cuando cambia el archivo
COOKIE_DESCARGA = 'app_descarga'  # leída por static/js/loading-indicator.js


def encode_redis_url(redis_url: str) -> str:
    """URL-encodea el password en una redis:// URL para soportar caracteres especiales."""
    pattern = r'^(rediss?://)([^:@]*):([^@]+)@(.+)$'
    match = re.match(pattern, redis_url)
    if match:
        scheme_prefix, username, password, rest = match.groups()
        if any(c in password for c in '/@=+#?&'):
            encoded = quote(password, safe='')
            user_part = f'{username}:{encoded}' if username else f':{encoded}'
            return f'{scheme_prefix}{user_part}@{rest}'
    return redis_url


def sanitize_storage_uri(storage_uri: str) -> str:
    """Enmascara las credenciales de una URI de storage antes de exponerla."""
    if not storage_uri or '://' not in storage_uri:
        return storage_uri
    scheme, rest = storage_uri.split('://', 1)
    if '@' not in rest:
        return storage_uri
    host = rest.rsplit('@', 1)[1]
    return f'{scheme}://****@{host}'


def probe_redis(redis_url: str) -> str:
    """Verifica que Redis responde correctamente o devuelve memory://."""
    if not redis_url:
        log.info('REDIS_URL no configurada. Rate limiter usara memory://')
        return 'memory://'

    cleaned_url = redis_url.strip().strip('"').strip("'")
    if cleaned_url != redis_url:
        log.warning(
            'REDIS_URL traia comillas o espacios sobrantes (longitud original=%d, '
            'primeros 12 chars=%r). Se limpio automaticamente.',
            len(redis_url), redis_url[:12],
        )

    if not cleaned_url.startswith(('redis://', 'rediss://', 'unix://')):
        log.warning(
            'REDIS_URL no inicia con un scheme valido (redis://, rediss://, unix://). '
            'Primeros 12 caracteres recibidos (repr): %r. Rate limiter usara memory://.',
            cleaned_url[:12],
        )
        return 'memory://'

    safe_url = encode_redis_url(cleaned_url)
    try:
        import redis as _redis

        client = _redis.from_url(safe_url, socket_connect_timeout=3, socket_timeout=3)
        client.ping()
        client.close()
        endpoint_limpio = safe_url.split('@')[-1]
        log.info('Redis disponible en host/puerto: %s. Rate limiter activo.', endpoint_limpio)
        return safe_url
    except Exception as exc:
        endpoint_limpio = safe_url.split('@')[-1]
        log.warning(
            'Redis no disponible (%s: %s). Host/puerto intentados: %s. Rate limiter usara memory://',
            type(exc).__name__, exc, endpoint_limpio,
        )
        return 'memory://'


def preparar_uploads(app):
    """Crea la carpeta de subidas y comprueba que el proceso pueda escribir."""
    carpeta = app.config.get('UPLOAD_FOLDER')
    estado = {'ruta': carpeta, 'escribible': False, 'detalle': ''}
    try:
        os.makedirs(carpeta, exist_ok=True)
        testigo = os.path.join(carpeta, '.escritura')
        with open(testigo, 'wb') as handle:
            handle.write(b'ok')
        os.remove(testigo)
        estado['escribible'] = True
        log.info('Carpeta de subidas lista y escribible: %s', carpeta)
    except OSError as exc:
        estado['detalle'] = f'{type(exc).__name__}: {exc}'
        log.error(
            'La carpeta de subidas %s NO es escribible (%s). Las cargas de '
            'evidencias y materiales fallarán.',
            carpeta, estado['detalle'],
        )
    app.config['UPLOADS_ESTADO'] = estado


def inventario_uploads(carpeta, tope=5000):
    """Cuenta archivos del volumen y detecta los que quedaron en 0 bytes."""
    resumen = {'archivos': 0, 'vacios': 0, 'parciales': 0, 'bytes': 0, 'truncado': False}
    if not carpeta or not os.path.isdir(carpeta):
        return resumen
    try:
        for raiz, _dirs, nombres in os.walk(carpeta):
            for nombre in nombres:
                if resumen['archivos'] >= tope:
                    resumen['truncado'] = True
                    return resumen
                if nombre.endswith('.part'):
                    resumen['parciales'] += 1
                    continue
                try:
                    tamano = os.path.getsize(os.path.join(raiz, nombre))
                except OSError:
                    continue
                resumen['archivos'] += 1
                resumen['bytes'] += tamano
                if tamano == 0:
                    resumen['vacios'] += 1
    except OSError as exc:
        resumen['error'] = f'{type(exc).__name__}: {exc}'
    return resumen


def registrar_cache_estaticos(app):
    """Sirve /static/ con caducidad larga y cache-busting por contenido."""
    huellas = {}

    def _calcular_huella(ruta):
        digest = hashlib.sha256()
        with open(ruta, 'rb') as archivo:
            for bloque in iter(lambda: archivo.read(128 * 1024), b''):
                digest.update(bloque)
        return digest.hexdigest()[:16]

    def _version(filename):
        if not app.static_folder:
            return ''
        ruta = os.path.join(app.static_folder, filename)
        try:
            if app.debug:
                return _calcular_huella(ruta)
            estado = os.stat(ruta)
            clave = (filename, estado.st_mtime_ns, estado.st_size)
            huella = huellas.get(clave)
            if huella is None:
                huella = _calcular_huella(ruta)
                huellas[clave] = huella
            return huella
        except (OSError, ValueError):
            return ''

    @app.url_defaults
    def _agregar_version(endpoint, values):
        if endpoint != 'static' or 'v' in values:
            return
        filename = values.get('filename')
        if not filename:
            return
        version = _version(filename)
        if version:
            values['v'] = version

    @app.after_request
    def _marcar_descargas(response):
        # The loading overlay stays visible after a form or link that ends in a
        # file download, because the page never unloads. Every attachment
        # response sets a short-lived, script-readable cookie that tells
        # loading-indicator.js the download already started.
        disposicion = response.headers.get('Content-Disposition', '').lower()
        if response.status_code < 400 and disposicion.startswith('attachment'):
            response.set_cookie(
                COOKIE_DESCARGA,
                str(time.time_ns()),
                max_age=60,
                path='/',
                secure=bool(app.config.get('SESSION_COOKIE_SECURE')),
                httponly=False,
                samesite='Lax',
            )
        return response

    @app.after_request
    def _cachear_estaticos(response):
        if request.endpoint in ('static', 'favicon') and response.status_code < 400:
            response.headers['Cache-Control'] = f'public, max-age={STATIC_MAX_AGE}, immutable'
        elif request.endpoint not in ('static', 'favicon'):
            politica = response.headers.get('Cache-Control', '').lower()
            if 'no-store' not in politica:
                response.headers['Cache-Control'] = 'private, no-store, max-age=0'

        response.headers.setdefault('X-Content-Type-Options', 'nosniff')
        response.headers.setdefault('X-Frame-Options', 'SAMEORIGIN')
        response.headers.setdefault('Referrer-Policy', 'same-origin')
        response.headers.setdefault('Permissions-Policy', 'camera=(), microphone=(), geolocation=()')
        return response
