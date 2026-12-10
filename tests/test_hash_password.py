"""El hash barato de la suite nunca debe llegar a producción."""

import importlib
import os
from unittest.mock import patch

from app import create_app
from app.models.instructor import Instructor, metodo_hash_password


def _config_con(entorno):
    import config
    with patch.dict(os.environ, entorno, clear=False):
        recargado = importlib.reload(config)
        metodo = recargado.Config.PASSWORD_HASH_METHOD
    importlib.reload(config)
    return metodo


def test_produccion_ignora_el_metodo_de_hash_del_entorno():
    assert _config_con({'FLASK_ENV': 'production', 'PASSWORD_HASH_METHOD': 'pbkdf2:sha256:1'}) is None


def test_desarrollo_respeta_el_metodo_de_hash_del_entorno():
    assert _config_con({'FLASK_ENV': 'development', 'PASSWORD_HASH_METHOD': 'pbkdf2:sha256:1'}) == 'pbkdf2:sha256:1'


def test_sin_metodo_configurado_se_usa_scrypt():
    app = create_app({'TESTING': True, 'SQLALCHEMY_DATABASE_URI': 'sqlite:///:memory:',
                      'PASSWORD_HASH_METHOD': None})
    with app.app_context():
        assert metodo_hash_password() is None
        instructor = Instructor(nombre='Prueba', correo='hash@example.com')
        instructor.set_password('Clave-Segura-1')
        assert instructor.password_hash.startswith('scrypt:')
        assert instructor.check_password('Clave-Segura-1')


def test_metodo_configurado_se_aplica_y_verifica():
    app = create_app({'TESTING': True, 'SQLALCHEMY_DATABASE_URI': 'sqlite:///:memory:',
                      'PASSWORD_HASH_METHOD': 'pbkdf2:sha256:1'})
    with app.app_context():
        instructor = Instructor(nombre='Prueba', correo='hash2@example.com')
        instructor.set_password('Clave-Segura-1')
        assert instructor.password_hash.startswith('pbkdf2:sha256:1$')
        assert instructor.check_password('Clave-Segura-1')
        assert not instructor.check_password('otra')


def test_sin_contexto_de_aplicacion_usa_la_configuracion_del_modulo():
    from config import Config
    assert metodo_hash_password() == Config.PASSWORD_HASH_METHOD
