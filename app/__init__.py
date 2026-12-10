import logging
import os

from flask import Flask
from flask_limiter import Limiter
from jinja2 import BytecodeCache
from flask_limiter.util import get_remote_address
from flask_login import LoginManager
from flask_migrate import Migrate
from flask_sqlalchemy import SQLAlchemy
from flask_wtf.csrf import CSRFProtect
from werkzeug.middleware.proxy_fix import ProxyFix

from app.helpers import strip_document_id
from app.startup_errors import registrar_rutas_base_y_errores
from app.startup_hooks import (
    registrar_before_teardown,
    registrar_blueprints,
    registrar_filtros_y_contexto,
)
from app.startup_infra import (
    STATIC_MAX_AGE,
    encode_redis_url as _encode_redis_url,
    inventario_uploads as _inventario_uploads,
    preparar_uploads as _preparar_uploads,
    probe_redis as _probe_redis,
    registrar_cache_estaticos as _registrar_cache_estaticos,
    sanitize_storage_uri as _sanitize_storage_uri,
)
from config import Config, SECRET_KEY_IS_EPHEMERAL

log = logging.getLogger(__name__)


class CachePlantillasMemoria(BytecodeCache):
    """Comparte el bytecode de Jinja entre apps de prueba del mismo proceso."""

    def __init__(self):
        self.datos = {}

    def load_bytecode(self, bucket):
        codigo = self.datos.get(bucket.key)
        if codigo is not None:
            bucket.bytecode_from_string(codigo)

    def dump_bytecode(self, bucket):
        self.datos[bucket.key] = bucket.bytecode_to_string()


_CACHE_PLANTILLAS_PRUEBAS = CachePlantillasMemoria()

db = SQLAlchemy()
login_manager = LoginManager()
migrate = Migrate()
csrf = CSRFProtect()
limiter = Limiter(
    key_func=get_remote_address,
    storage_uri='memory://',
)


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)
    if app.config.get('TESTING'):
        # Cada prueba crea su propia app; sin caché compartida, Jinja recompila
        # cada plantilla (100-180 ms por página). La caché vive solo en memoria.
        app.jinja_options = {**app.jinja_options, 'bytecode_cache': _CACHE_PLANTILLAS_PRUEBAS}

    app.add_template_filter(strip_document_id, 'strip_document_id')

    db_uri = str(app.config.get('SQLALCHEMY_DATABASE_URI') or '')
    if not db_uri.strip():
        raise RuntimeError('DATABASE_URL debe configurarse antes de iniciar el panel. Defina la conexión en el entorno protegido.')
    if db_uri.startswith('sqlite'):
        engine_opts = dict(app.config.get('SQLALCHEMY_ENGINE_OPTIONS') or {})
        for invalid_key in ('pool_size', 'max_overflow', 'pool_timeout'):
            engine_opts.pop(invalid_key, None)
        app.config['SQLALCHEMY_ENGINE_OPTIONS'] = engine_opts

    db.init_app(app)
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

    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)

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

    _registrar_cache_estaticos(app)
    _preparar_uploads(app)

    _storage_uri = _probe_redis(os.getenv('REDIS_URL', ''))
    app.config['LIMITER_BACKEND'] = _sanitize_storage_uri(_storage_uri)
    limiter._storage_uri = _storage_uri
    try:
        limiter.init_app(app)
        import redis.exceptions as _redis_exc

        @app.errorhandler(_redis_exc.RedisError)
        def _handle_limiter_runtime_error(exc):
            log.warning('Redis fallo en runtime (%s). Deshabilitando rate-limit y continuando.', type(exc).__name__)
            limiter.enabled = False
            app.config['LIMITER_BACKEND'] = 'deshabilitado (fallo en runtime)'
            from flask import request as _req
            return app.view_functions[_req.endpoint](**_req.view_args or {})
    except Exception:
        log.exception('Rate limiter no pudo inicializarse correctamente. Operando con fallback sin rate-limit.')
        limiter.enabled = False
        app.config['LIMITER_BACKEND'] = 'deshabilitado'

    registrar_blueprints(app)
    registrar_before_teardown(app, db)
    registrar_filtros_y_contexto(app, db)
    registrar_rutas_base_y_errores(app, db, _inventario_uploads, SECRET_KEY_IS_EPHEMERAL)
    return app
