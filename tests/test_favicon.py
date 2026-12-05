"""Pruebas para el favicon institucional y su disponibilidad sin errores 404."""

from __future__ import annotations

import pytest

from app import create_app, db
from app.models.instructor import Instructor


@pytest.fixture
def app_favicon(tmp_path):
    app = create_app({
        'TESTING': True,
        'SQLALCHEMY_DATABASE_URI': 'sqlite:///:memory:',
        'SQLALCHEMY_ENGINE_OPTIONS': {},
        'WTF_CSRF_ENABLED': False,
        'RATELIMIT_ENABLED': False,
        'UPLOAD_FOLDER': str(tmp_path / 'uploads'),
    })
    with app.app_context():
        db.create_all()
        inst = Instructor(
            nombre='Instructor Prueba',
            correo='favicon@sena.edu.co',
            rol='colaborador',
            debe_cambiar_password=True,
        )
        inst.set_password('ClaveSegura123!')
        db.session.add(inst)
        db.session.commit()
    return app


def test_favicon_ico_y_svg_responden_200_y_cache_largo(app_favicon):
    client = app_favicon.test_client()

    resp_ico = client.get('/favicon.ico')
    assert resp_ico.status_code == 200
    assert resp_ico.data[:4] == b'\x00\x00\x01\x00'
    assert 'max-age=31536000' in resp_ico.headers.get('Cache-Control', '')

    resp_svg = client.get('/static/img/favicon.svg')
    assert resp_svg.status_code == 200
    assert b'<svg' in resp_svg.data
    assert '#39A900' in resp_svg.data.decode('utf-8')


def test_favicon_ico_no_redirige_si_debe_cambiar_password(app_favicon):
    with app_favicon.app_context():
        inst = Instructor.query.filter_by(correo='favicon@sena.edu.co').first()
        inst_id = inst.id

    client = app_favicon.test_client()
    with client.session_transaction() as sess:
        sess['_user_id'] = str(inst_id)
        sess['_fresh'] = True

    resp = client.get('/favicon.ico')
    assert resp.status_code == 200
    assert resp.data[:4] == b'\x00\x00\x01\x00'


def test_plantillas_raiz_declaran_enlaces_favicon(app_favicon):
    client = app_favicon.test_client()

    for ruta, codigo_esperado in (
        ('/login', 200),
        ('/recuperar-contrasena', 200),
        ('/ruta-inexistente-favicon-test', 404),
    ):
        resp = client.get(ruta)
        assert resp.status_code == codigo_esperado
        html = resp.get_data(as_text=True)
        assert 'rel="icon"' in html
        assert 'favicon.svg' in html
        assert 'favicon.ico' in html
