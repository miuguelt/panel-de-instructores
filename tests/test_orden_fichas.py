"""Pruebas de integración para el orden personalizado de fichas en «Mis fichas»."""

from datetime import date, timedelta

from app import create_app, db
from app.models.ficha import Ficha
from app.models.ficha_instructor import FichaInstructor, OrdenFichaInstructor
from app.models.instructor import Instructor


def _crear_app():
    app = create_app({
        'TESTING': True,
        'SQLALCHEMY_DATABASE_URI': 'sqlite:///:memory:',
        'SQLALCHEMY_ENGINE_OPTIONS': {},
        'WTF_CSRF_ENABLED': False,
    })
    with app.app_context():
        db.create_all()
    return app


def _login(client, instructor_id):
    with client.session_transaction() as sess:
        sess['_user_id'] = f'{instructor_id}:1'
        sess['_fresh'] = True


def test_guardar_y_aplicar_orden_personalizado_en_dashboard():
    app = _crear_app()
    with app.app_context():
        inst = Instructor(nombre='Ana Gómez', correo='ana@sena.edu.co', rol='colaborador')
        inst.set_password('ClaveSegura123!')
        db.session.add(inst)
        db.session.flush()

        hoy = date.today()
        f1 = Ficha(
            codigo='1001',
            nombre_programa='Programa Uno',
            instructor_id=inst.id,
            fecha_inicio=hoy - timedelta(days=30),
            fecha_fin=hoy + timedelta(days=300),
        )
        f2 = Ficha(
            codigo='1002',
            nombre_programa='Programa Dos',
            instructor_id=inst.id,
            fecha_inicio=hoy - timedelta(days=30),
            fecha_fin=hoy + timedelta(days=300),
        )
        f3 = Ficha(
            codigo='1003',
            nombre_programa='Programa Tres',
            instructor_id=inst.id,
            fecha_inicio=hoy - timedelta(days=30),
            fecha_fin=hoy + timedelta(days=300),
        )
        db.session.add_all([f1, f2, f3])
        db.session.commit()
        ids = [f3.id, f1.id, f2.id]
        inst_id = inst.id

    client = app.test_client()
    _login(client, inst_id)

    resp = client.post('/instructor/fichas/orden', json={'orden': ids})
    assert resp.status_code == 200
    data = resp.get_json()
    assert data == {'ok': True, 'orden': ids}

    html = client.get('/instructor/').get_data(as_text=True)
    pos_1003 = html.index('id="card-ficha-1003"')
    pos_1001 = html.index('id="card-ficha-1001"')
    pos_1002 = html.index('id="card-ficha-1002"')
    assert pos_1003 < pos_1001 < pos_1002

    # Restablecer orden vuelve al orden por código/urgencia (1001 < 1002 < 1003).
    resp_del = client.delete('/instructor/fichas/orden')
    assert resp_del.status_code == 200
    assert resp_del.get_json() == {'ok': True}

    html_reset = client.get('/instructor/').get_data(as_text=True)
    assert html_reset.index('id="card-ficha-1001"') < html_reset.index('id="card-ficha-1002"') < html_reset.index('id="card-ficha-1003"')


def test_orden_es_independiente_por_instructor_y_rechaza_fichas_ajenas():
    app = _crear_app()
    with app.app_context():
        inst_a = Instructor(nombre='Instructor A', correo='a@sena.edu.co', rol='colaborador')
        inst_a.set_password('ClaveSegura123!')
        inst_b = Instructor(nombre='Instructor B', correo='b@sena.edu.co', rol='colaborador')
        inst_b.set_password('ClaveSegura123!')
        db.session.add_all([inst_a, inst_b])
        db.session.flush()

        hoy = date.today()
        f1 = Ficha(codigo='2001', nombre_programa='Compartida 1', instructor_id=inst_a.id,
                   fecha_inicio=hoy - timedelta(days=10), fecha_fin=hoy + timedelta(days=200))
        f2 = Ficha(codigo='2002', nombre_programa='Compartida 2', instructor_id=inst_a.id,
                   fecha_inicio=hoy - timedelta(days=10), fecha_fin=hoy + timedelta(days=200))
        f_ajena = Ficha(codigo='9999', nombre_programa='Ajena', instructor_id=inst_a.id,
                        fecha_inicio=hoy - timedelta(days=10), fecha_fin=hoy + timedelta(days=200))
        db.session.add_all([f1, f2, f_ajena])
        db.session.flush()

        db.session.add(FichaInstructor(ficha_id=f1.id, instructor_id=inst_b.id))
        db.session.add(FichaInstructor(ficha_id=f2.id, instructor_id=inst_b.id))
        db.session.commit()
        id_a, id_b = inst_a.id, inst_b.id
        f1_id, f2_id, fajena_id = f1.id, f2.id, f_ajena.id

    client_b = app.test_client()
    _login(client_b, id_b)

    # Instructor B ordena sus dos fichas compartidas.
    resp_ok = client_b.post('/instructor/fichas/orden', json={'orden': [f2_id, f1_id]})
    assert resp_ok.status_code == 200

    # Instructor B no puede incluir la ficha ajena.
    resp_forbidden = client_b.post('/instructor/fichas/orden', json={'orden': [fajena_id, f1_id]})
    assert resp_forbidden.status_code == 403

    # Instructor A no tiene orden personalizado afectado por B.
    with app.app_context():
        assert OrdenFichaInstructor.query.filter_by(instructor_id=id_a).count() == 0
        assert OrdenFichaInstructor.query.filter_by(instructor_id=id_b).count() == 2


def test_guardar_orden_valida_entrada_invalida():
    app = _crear_app()
    with app.app_context():
        inst = Instructor(nombre='Validador', correo='v@sena.edu.co', rol='colaborador')
        inst.set_password('ClaveSegura123!')
        db.session.add(inst)
        db.session.commit()
        inst_id = inst.id

    client = app.test_client()
    _login(client, inst_id)

    assert client.post('/instructor/fichas/orden', json={}).status_code == 400
    assert client.post('/instructor/fichas/orden', json={'orden': []}).status_code == 400
    assert client.post('/instructor/fichas/orden', json={'orden': ['1']}).status_code == 400
    assert client.post('/instructor/fichas/orden', json={'orden': [True]}).status_code == 400
    assert client.post('/instructor/fichas/orden', json={'orden': [0]}).status_code == 400


def test_endpoints_orden_registran_guardar_y_restablecer_orden_fichas():
    from app.routes.instructor.dashboard import (
        guardar_orden_fichas,
        restablecer_orden_fichas,
    )

    app = _crear_app()
    assert app.view_functions['instructor.guardar_orden_fichas'] is guardar_orden_fichas
    assert app.view_functions['instructor.restablecer_orden_fichas'] is restablecer_orden_fichas
