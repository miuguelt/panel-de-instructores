import logging
import os

from flask import Flask, g, has_request_context, make_response, redirect, render_template, request, send_from_directory, session, url_for
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, current_user
from flask_migrate import Migrate
from flask_wtf.csrf import CSRFError, CSRFProtect
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address

from config import Config, SECRET_KEY_IS_EPHEMERAL
from app.helpers import strip_document_id

log = logging.getLogger(__name__)

db = SQLAlchemy()
login_manager = LoginManager()
migrate = Migrate()
csrf = CSRFProtect()
# Se inicializa con memory:// hasta que _probe_redis() confirme que Redis
# responde correctamente (incluyendo autenticacion). Esto evita que un Redis
# caido o mal configurado tumbe cada request con AuthenticationError.
limiter = Limiter(
    key_func=get_remote_address,
    storage_uri='memory://',
)


def _encode_redis_url(redis_url: str) -> str:
    """URL-encodea el password en una redis:// URL para soportar caracteres especiales.

    urlparse falla si el password contiene '/' porque lo confunde con el path.
    Se usa regex para extraer y recodificar el password de forma segura antes
    de que cualquier parser de URL lo procese.
    """
    import re
    from urllib.parse import quote
    # Captura: scheme://[usuario:]password@host[:port][/db]
    # El password puede contener cualquier char antes del primer '@'
    pattern = r'^(rediss?://)([^:@]*):([^@]+)@(.+)$'
    match = re.match(pattern, redis_url)
    if match:
        scheme_prefix = match.group(1)
        username = match.group(2)
        password = match.group(3)
        rest = match.group(4)   # host:port/db
        if any(c in password for c in '/@=+#?&'):
            encoded = quote(password, safe='')
            user_part = f'{username}:{encoded}' if username else f':{encoded}'
            return f'{scheme_prefix}{user_part}@{rest}'
    return redis_url


def _sanitize_storage_uri(storage_uri: str) -> str:
    """Enmascara las credenciales de una URI de storage antes de exponerla.

    'LIMITER_BACKEND' se publica en /health, que responde sin autenticacion y
    queda accesible tras el proxy. Devolver la URI cruda filtraria la password
    de Redis a cualquiera que consulte el endpoint. Los valores sin credenciales
    ('memory://', 'deshabilitado') se devuelven intactos.
    """
    if not storage_uri or '://' not in storage_uri:
        return storage_uri
    scheme, rest = storage_uri.split('://', 1)
    if '@' not in rest:
        return storage_uri
    host = rest.rsplit('@', 1)[1]
    return f'{scheme}://****@{host}'


def _probe_redis(redis_url: str) -> str:
    """Verifica que Redis responde correctamente (incluyendo AUTH).

    Retorna la URL (con password codificado si aplica) si la conexión es exitosa,
    o 'memory://' si Redis no está disponible o las credenciales son inválidas.
    Nunca lanza excepciones al caller.
    """
    if not redis_url:
        log.info('REDIS_URL no configurada. Rate limiter usara memory://')
        return 'memory://'

    # Coolify/Compose a veces dejan comillas o espacios pegados al valor de la
    # variable (copy-paste, interpolacion de .env). Esto rompe el parseo del
    # scheme en redis-py con "Redis URL must specify one of the following
    # schemes" aunque la URL "se vea bien" a simple vista. Se limpia solo y se
    # deja constancia en el log en vez de tumbar el rate limiter en silencio.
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
            'Primeros 12 caracteres recibidos (repr): %r. Revisa el valor en Coolify '
            '(comillas extra, "$" sin escapar, o variable mal referenciada). '
            'Rate limiter usara memory://.',
            cleaned_url[:12],
        )
        return 'memory://'

    # Codifica chars especiales en el password antes de parsear la URL
    safe_url = _encode_redis_url(cleaned_url)
    try:
        import redis as _redis
        # Timeout corto: no bloquear el arranque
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

STATIC_MAX_AGE = 31536000  # 1 año: la URL cambia cuando cambia el archivo


def _preparar_uploads(app):
    """Crea la carpeta de subidas y comprueba que el proceso pueda escribir.

    En Coolify `uploads` es un volumen montado en /app/uploads. Si el volumen
    se monta con otro owner, el contenedor corre como `adso` y no puede
    escribir: cada subida fallaba con un error genérico y el diagnóstico
    requería entrar al contenedor. Aquí se detecta en el arranque y queda en
    el log y en /health.
    """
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
            'evidencias y materiales fallarán. Revisa el volumen en Coolify.',
            carpeta, estado['detalle'],
        )
    app.config['UPLOADS_ESTADO'] = estado


def _inventario_uploads(carpeta, tope=5000):
    """Cuenta archivos del volumen y detecta los que quedaron en 0 bytes.

    Un archivo de 0 bytes significa que la subida se cortó y la BD guardó una
    referencia inservible: aparece en la interfaz pero se descarga vacío.
    """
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


def _registrar_cache_estaticos(app):
    """Sirve /static/ con caducidad larga y cache-busting por contenido.

    El fingerprint se vuelve a calcular en cada URL para que el cache-busting
    también detecte cambios cuando se conserva la fecha de modificación y el
    tamaño del archivo.
    """

    def _version(filename):
        if not app.static_folder:
            return ''
        ruta = os.path.join(app.static_folder, filename)
        try:
            import hashlib

            digest = hashlib.sha256()
            with open(ruta, 'rb') as archivo:
                for bloque in iter(lambda: archivo.read(128 * 1024), b''):
                    digest.update(bloque)
            return digest.hexdigest()[:16]
        except (OSError, ValueError):
            # Nombre inexistente o path traversal: se devuelve la URL sin ?v=
            # en vez de romper el render de la plantilla.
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
    def _cachear_estaticos(response):
        # Los archivos estaticos versionados se pueden cachear por largo tiempo.
        # El resto de las respuestas puede contener datos personales o variar
        # por sesion, por eso se marca como privado y no almacenable.
        if request.endpoint in ('static', 'favicon') and response.status_code < 400:
            response.headers['Cache-Control'] = (
                f'public, max-age={STATIC_MAX_AGE}, immutable'
            )
        elif request.endpoint not in ('static', 'favicon'):
            # Las vistas pueden incluir datos de instructor, aprendiz o una
            # sesión temporal. Evita cachearlas sin disparar la carga de usuario.
            politica = response.headers.get('Cache-Control', '').lower()
            if 'no-store' not in politica:
                response.headers['Cache-Control'] = 'private, no-store, max-age=0'

        response.headers.setdefault('X-Content-Type-Options', 'nosniff')
        response.headers.setdefault('X-Frame-Options', 'SAMEORIGIN')
        response.headers.setdefault('Referrer-Policy', 'same-origin')
        response.headers.setdefault('Permissions-Policy', 'camera=(), microphone=(), geolocation=()')
        return response


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)

    # Register filters before importing blueprints so every template compilation
    # sees the complete Jinja environment, including during app initialization.
    app.add_template_filter(strip_document_id, 'strip_document_id')

    # SQLite (ej. SQLiteDialect_pysqlite/StaticPool en tests) no acepta pool_size,
    # max_overflow ni pool_timeout en create_engine().
    db_uri = str(app.config.get('SQLALCHEMY_DATABASE_URI') or '')
    if not db_uri.strip():
        raise RuntimeError('DATABASE_URL debe configurarse antes de iniciar el panel. Defina la conexión en el entorno protegido.')
    if db_uri.startswith('sqlite'):
        engine_opts = dict(app.config.get('SQLALCHEMY_ENGINE_OPTIONS') or {})
        for invalid_key in ('pool_size', 'max_overflow', 'pool_timeout'):
            engine_opts.pop(invalid_key, None)
        app.config['SQLALCHEMY_ENGINE_OPTIONS'] = engine_opts

    db.init_app(app)
    # Registra la revisión automática de snapshots cuando cambian los datos fuente.
    from . import events as _events  # noqa: F401
    from app.http_timing import registrar_tiempos_http
    registrar_tiempos_http(app, db)
    login_manager.init_app(app)
    login_manager.login_view = 'auth.login'
    login_manager.login_message = 'Debes iniciar sesion para acceder a esta pagina.'
    migrate.init_app(app, db)
    from app.services.cargas_http import registrar_respuestas_carga
    registrar_respuestas_carga(app)
    csrf.init_app(app)

    # --- Soporte para proxy inverso (Traefik / Coolify) ---
    # Procesa cabeceras X-Forwarded-* para que scheme (https) y host se resuelvan
    # correctamente en redirecciones, cookies de sesion y url_for().
    from werkzeug.middleware.proxy_fix import ProxyFix
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)

    # --- Compresion de respuestas ---
    # Varias vistas de instructor renderizan HTML de cientos de KB (juicios
    # supera 1 MB), que viaja sin comprimir en cada peticion. gzip lo reduce
    # ~20x y libera al worker mucho antes. Si el paquete falta, la app sigue.
    try:
        from flask_compress import Compress
        app.config.setdefault('COMPRESS_MIMETYPES', [
            'text/html', 'text/css', 'text/javascript',
            'application/javascript', 'application/json',
        ])
        app.config.setdefault('COMPRESS_LEVEL', 6)
        app.config.setdefault('COMPRESS_MIN_SIZE', 1024)
        Compress(app)
    except Exception:
        log.warning('Flask-Compress no disponible. Respuestas sin comprimir.')

    # --- Cache de archivos estaticos ---
    # Cada navegacion volvia a descargar styles.css (150 KB) y table-filters.js
    # porque SEND_FILE_MAX_AGE_DEFAULT=0 emite `Cache-Control: no-cache`: el
    # navegador revalida en cada clic y el worker gasta I/O en devolver bytes
    # identicos. Se sirve con caducidad larga y se invalida por contenido: cada
    # url_for('static') lleva ?v=<sha256>, que cambia al cambiar el contenido.
    _registrar_cache_estaticos(app)

    # --- Almacenamiento de archivos ---
    _preparar_uploads(app)

    # --- Rate limiting con fallback graceful a memoria ---
    # Sondea Redis antes de configurarlo: si la AUTH falla, el limiter opera
    # en memoria y ningun request devuelve 500 por culpa de Redis.
    _redis_url = os.getenv('REDIS_URL', '')
    _storage_uri = _probe_redis(_redis_url)
    # Solo la version enmascarada llega a la config: /health la publica sin auth.
    app.config['LIMITER_BACKEND'] = _sanitize_storage_uri(_storage_uri)
    limiter._storage_uri = _storage_uri
    try:
        limiter.init_app(app)
        # Captura errores de Redis en runtime (auth rotada, timeout, etc.)
        # Deshabilita el limiter y deja pasar el request en vez de devolver 500.
        # Se registra sobre RedisError y NO sobre Exception: un handler generico
        # se aplica tambien a las HTTPException (404, 400, CSRFError...), y el
        # `raise exc` final las convertia en 500.
        import redis.exceptions as _redis_exc

        @app.errorhandler(_redis_exc.RedisError)
        def _handle_limiter_runtime_error(exc):
            log.warning(
                'Redis fallo en runtime (%s). Deshabilitando rate-limit y continuando.',
                type(exc).__name__,
            )
            limiter.enabled = False
            app.config['LIMITER_BACKEND'] = 'deshabilitado (fallo en runtime)'
            # Re-ejecuta el request sin rate limiting
            from flask import request as _req
            return app.view_functions[_req.endpoint](**_req.view_args or {})

    except Exception:
        log.exception(
            'Rate limiter no pudo inicializarse correctamente. Operando con fallback sin rate-limit.',
        )
        limiter.enabled = False
        app.config['LIMITER_BACKEND'] = 'deshabilitado'

    # Registro tolerante a fallos: un import roto en un modulo de rutas no debe
    # impedir que el proceso arranque. Sin esto gunicorn muere en el boot y el
    # traceback se pierde entre reinicios del contenedor.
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
    _register('app.routes.aprendiz', 'aprendiz_bp', url_prefix='/aprendiz')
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
    from app.services.cargas_confirmacion import registrar_confirmaciones
    registrar_confirmaciones(app)

    @app.before_request
    def interceptar_cambio_password_obligatorio():
        nombre_remember = app.config.get('REMEMBER_COOKIE_NAME', 'remember_token')
        if not session.get('_user_id') and nombre_remember not in request.cookies:
            return None
        if current_user.is_authenticated and getattr(current_user, 'debe_cambiar_password', False):
            endpoint = request.endpoint or ''
            rutas_permitidas = {'auth.cambiar_password_obligatorio', 'auth.logout', 'static', 'health', 'favicon'}
            if (
                endpoint not in rutas_permitidas
                and not endpoint.startswith('static.')
                and not request.path.startswith('/static/')
            ):
                if request.headers.get('HX-Request'):
                    resp = make_response('', 200)
                    resp.headers['HX-Redirect'] = url_for('auth.cambiar_password_obligatorio')
                    return resp
                return redirect(url_for('auth.cambiar_password_obligatorio'))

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
        from datetime import timedelta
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

    if app.config['STARTUP_ERRORS']:
        log.critical(
            'La aplicacion arranco en modo DEGRADADO. Rutas no disponibles: %s',
            ' | '.join(app.config['STARTUP_ERRORS']),
        )

    def _alertas_modulo(ficha_id, categoria):
        if not current_user.is_authenticated or not ficha_id:
            return []
        cache_key = f'_alertas_modulo_{ficha_id}_{categoria}'
        from flask import g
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
        from flask import g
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

    app.jinja_env.globals['alertas_modulo'] = _alertas_modulo
    app.jinja_env.globals['alertas_aprendiz'] = _alertas_aprendiz

    def _contador_compacto(valor, tope=99):
        """Texto de un distintivo numérico: la cifra exacta hasta `tope` y «tope+» después."""
        try:
            cantidad = max(int(valor), 0)
        except (TypeError, ValueError):
            cantidad = 0
        return f'{tope}+' if cantidad > tope else str(cantidad)

    app.jinja_env.filters['contador_compacto'] = _contador_compacto

    from app.navegacion import registrar as registrar_navegacion
    registrar_navegacion(app)

    _static_v_cache = {}

    @app.context_processor
    def inyectar_alertas_programacion():
        """Cuenta instructores con días sin programar esta semana (coordinación y líderes)."""
        if not has_request_context():
            return {'alertas_programacion': 0}
        if 'panel.alertas_programacion' in request.environ:
            return {'alertas_programacion': request.environ['panel.alertas_programacion']}
        total = 0
        try:
            from app.services.permisos import puede_entrar_a_coordinacion
            if current_user.is_authenticated and puede_entrar_a_coordinacion():
                from app.services.programacion_instructores import contar_alertas_semana
                total = contar_alertas_semana(current_user)
        except Exception:
            log.warning('No se pudieron contar las alertas de programación; se muestra 0.', exc_info=True)
            db.session.rollback()
        request.environ['panel.alertas_programacion'] = total
        return {'alertas_programacion': total}

    @app.context_processor
    def inyectar_notificaciones():
        from datetime import datetime
        from flask import g
        no_leidas = 0
        if current_user.is_authenticated:
            if hasattr(g, '_notificaciones_no_leidas'):
                no_leidas = g._notificaciones_no_leidas
            else:
                try:
                    from app.models.alertas import Notificacion
                    no_leidas = Notificacion.query.filter_by(
                        destinatario_tipo='instructor',
                        destinatario_id=current_user.id,
                        leida=False,
                    ).count()
                    g._notificaciones_no_leidas = no_leidas
                except Exception:
                    log.warning('No se pudo contar notificaciones; se muestra 0.', exc_info=True)
                    db.session.rollback()

        # Evita leer el CSS en cada render de plantilla
        static_v = _static_v_cache.get('v')
        if static_v is None or app.debug:
            try:
                import hashlib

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

    @app.template_filter('juicio_aprobado')
    def filtro_juicio_aprobado(texto):
        # Misma regla que los servicios: solo «APROBADO» explícito cuenta.
        from app.services.emparejamiento_juicios import es_aprobado
        return bool(texto) and es_aprobado(texto)

    @app.template_filter('tipo_competencia')
    def filtro_tipo_competencia(nombre):
        from app.services.importacion_ficha import clasificar_competencia
        return clasificar_competencia(nombre)

    @app.template_filter('etiqueta_estado')
    def filtro_etiqueta_estado(estado):
        from app.models.aprendiz import etiqueta_estado
        return etiqueta_estado(estado)

    @app.template_filter('tono_estado')
    def filtro_tono_estado(estado):
        from app.models.aprendiz import tono_estado
        return tono_estado(estado)

    @app.template_filter('format_size')
    def format_size_filter(bytes_val):
        if not bytes_val or bytes_val < 0:
            return '0 B'
        units = ['B', 'KB', 'MB', 'GB', 'TB']
        i = 0
        val = float(bytes_val)
        while val >= 1024 and i < len(units) - 1:
            val /= 1024
            i += 1
        return f'{val:.1f} {units[i]}'

    @app.template_filter('fecha_hora_colombia')
    def fecha_hora_colombia_filter(dt):
        if dt is None:
            return ''
        from datetime import timezone
        from zoneinfo import ZoneInfo

        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        local_dt = dt.astimezone(ZoneInfo('America/Bogota'))
        return local_dt.strftime('%d/%m/%Y %I:%M %p')

    @app.route('/health')
    def health():
        """Health check de Coolify y del HEALTHCHECK de Docker.

        Siempre responde 200 mientras el proceso viva: si devolviera 503 con la
        BD caida, Coolify mataria el contenedor y el diagnostico se perderia.
        El detalle del fallo va en el cuerpo.
        """
        from flask import jsonify
        uploads_raw = app.config.get('UPLOADS_ESTADO') or {}
        uploads = {'escribible': bool(uploads_raw.get('escribible'))}
        startup_errors = app.config.get('STARTUP_ERRORS', [])
        estado = {
            'status': 'ok',
            'database': 'connected',
            'database_engine': db.engine.dialect.name,
            'rate_limiter': app.config.get('LIMITER_BACKEND'),
            'secret_key': 'efimera (revisar SECRET_KEY)' if SECRET_KEY_IS_EPHEMERAL else 'ok',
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

        # Inventario bajo demanda: recorrer el volumen en cada latido del
        # healthcheck de Docker seria I/O gratuito cada 30 s.
        if request.args.get('uploads') == '1':
            inv = _inventario_uploads(app.config.get('UPLOAD_FOLDER'))
            inv.pop('error', None)
            uploads.update(inv)
            estado['uploads'] = uploads

        if startup_errors or SECRET_KEY_IS_EPHEMERAL or not uploads.get('escribible'):
            estado['status'] = 'degraded'
        return jsonify(estado), 200

    @app.route('/favicon.ico')
    def favicon():
        """Sirve el ícono institucional en la ruta estándar /favicon.ico."""
        return send_from_directory(
            app.static_folder,
            'favicon.ico',
            mimetype='image/x-icon',
        )

    @app.route('/')
    def index():
        from flask import redirect, url_for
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
        """Token expirado o sesion perdida: reintentar, no un 500.

        Se devuelve al formulario original con un GET, que emite un token nuevo,
        en vez de mostrar un error tecnico al aprendiz.
        """
        from flask import flash, redirect, request, url_for
        from app.services.cargas_http import es_carga_xhr
        if request.blueprint == 'cargas':
            from app.services.cargas_errores import ErrorCarga, respuesta_error
            return respuesta_error(ErrorCarga('csrf_vencido',
                'La sesión del formulario venció. Recargue la página para continuar; el avance confirmado se conserva.',
                400, 'recargar_formulario'))
        if es_carga_xhr():
            from flask import jsonify
            return jsonify(ok=False, reload=True, message=
                'La sesión del formulario expiró. Recarga la página, selecciona el archivo y vuelve a intentarlo.'), 400
        es_peticion_json = (
            request.headers.get('X-Requested-With') == 'XMLHttpRequest'
            or request.is_json
            or request.accept_mimetypes.best == 'application/json'
        )
        if es_peticion_json:
            from flask import jsonify
            mensaje_csrf = 'Tu sesión expiró. Recarga la página e inténtalo de nuevo.'
            return jsonify(ok=False, reload=True, error=mensaje_csrf, message=mensaje_csrf), 400
        log.info('CSRF rechazado en %s: %s', request.path, error.description)
        flash(
            'La sesión del formulario expiró. Vuelve a intentarlo.',
            'error',
        )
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
                return redirect(url_for(
                    'aprendiz.panel',
                    ficha_id=request.view_args['ficha_id'],
                ))
            # No redirigir una solicitud POST a su misma ruta: el navegador
            # haría un GET y mostraría un 405 porque el endpoint no admite GET.
            # Para formularios generales se usa un destino local y confiable.
            destino = (
                url_for('instructor.dashboard')
                if current_user.is_authenticated
                else url_for('auth.login')
            )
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
            from flask import jsonify
            return jsonify(ok=False, message=(
                f'La carga supera el límite de {limite_texto} MiB. '
                'Reduce el tamaño del archivo o carga los documentos por separado.'
            )), 413
        if (
            request.endpoint == 'aprendiz.subir_evidencia'
            and request.view_args
            and 'ficha_id' in request.view_args
        ):
            from flask import flash, redirect, url_for
            flash(
                f'No se pudo cargar la evidencia: la subida supera el límite '
                f'de {limite_texto} MiB. Reduce el tamaño del ZIP y vuelve a intentarlo.',
                'error',
            )
            return redirect(url_for(
                'aprendiz.panel', ficha_id=request.view_args['ficha_id']
            ))
        return render_template(
            'errors/error.html',
            codigo=413,
            titulo='El archivo es demasiado grande',
            mensaje=f'El tamaño máximo permitido es de {limite_texto} MiB.',
        ), 413

    @app.errorhandler(500)
    @app.errorhandler(Exception)
    def error_interno_servidor(error):
        """Maneja excepciones no capturadas, asegura rollback y renderiza vista amigable."""
        from werkzeug.exceptions import HTTPException
        if isinstance(error, HTTPException):
            return error

        db.session.rollback()
        log.exception('Error interno no controlado en %s: %s', request.path, error)
        if request.is_json or request.path.startswith('/api/') or request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            from flask import jsonify
            return jsonify({
                'error': 'Error interno del servidor.',
                'detalle': str(error) if app.debug else None,
            }), 500

        return render_template(
            'errors/error.html',
            codigo=500,
            titulo='Error interno del servidor',
            mensaje='Ocurrió un problema inesperado al procesar la solicitud.',
        ), 500

    return app
