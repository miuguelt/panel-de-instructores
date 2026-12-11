"""Register independent route groups while preserving startup diagnostics."""

from importlib import import_module


def registrar_rutas(app):
    rutas = (
        ('auth', 'auth_bp', None), ('admin', 'admin_bp', '/admin'), ('api', 'api_bp', '/api'),
        ('instructor', 'instructor_bp', '/instructor'),
        ('planeacion', 'planeacion_bp', '/instructor'),
        ('ranking', 'ranking_bp', '/instructor'), ('aseo', 'aseo_bp', '/instructor'),
        ('grupos', 'grupos_bp', '/instructor'),
        ('atencion', 'atencion_bp', '/instructor'),
        ('seguimiento', 'seguimiento_bp', '/instructor'),
        ('comite', 'comite_bp', '/instructor'),
        ('comite_remisiones', 'comite_remision_bp', '/instructor'),
        ('coordinacion_comite', 'coordinacion_comite_bp', '/coordinacion'),
        ('aprendiz', 'aprendiz_bp', '/aprendiz'),
        ('aseo', 'aseo_aprendiz_bp', '/aprendiz'),
        ('seguimiento', 'aprendiz_seguimiento_bp', '/aprendiz'),
        ('app.tyt.vistas', 'tyt_bp', '/instructor'),
        ('programacion', 'programacion_bp', '/programacion'),
        ('equipos', 'equipos_bp', '/programacion/equipos'),
    )
    for modulo, nombre, prefijo in rutas:
        ruta = modulo if modulo.startswith('app.') else f'app.routes.{modulo}'
        try:
            app.register_blueprint(getattr(import_module(ruta), nombre), url_prefix=prefijo)
        except Exception as exc:
            app.config['STARTUP_ERRORS'].append(f'{ruta}: {type(exc).__name__}: {exc}')
            app.logger.exception('Fallo al registrar blueprints de %s', ruta)
