"""Pruebas de llamado a lista con ambiente, hora inmutable, Control de jornada, Aprendiz y Coordinación."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from app import create_app, db
from app.models import (
    Ambiente,
    Aprendiz,
    AsignacionProgramacion,
    EquipoEjecutor,
    Ficha,
    Instructor,
    Notificacion,
    SesionAsistencia,
)
from app.services.control_jornada import (
    construir_control_jornada,
    construir_historial_jornada,
    enviar_recordatorio_llamado_lista,
)


@pytest.fixture
def entorno():
    app = create_app({
        'TESTING': True,
        'SQLALCHEMY_DATABASE_URI': 'sqlite:///:memory:',
        'SQLALCHEMY_ENGINE_OPTIONS': {},
        'WTF_CSRF_ENABLED': False,
        'RATELIMIT_ENABLED': False,
    })
    with app.app_context():
        db.create_all()
        coord = Instructor(nombre='Coord J', correo='coord@sena.edu.co', rol='coordinacion')
        coord.set_password('Clave123!')
        lider = Instructor(nombre='Lider Eq1', correo='lider@sena.edu.co', rol='colaborador')
        lider.set_password('Clave123!')
        inst1 = Instructor(nombre='Inst Uno', correo='inst1@sena.edu.co', rol='colaborador')
        inst1.set_password('Clave123!')
        inst2 = Instructor(nombre='Inst Dos', correo='inst2@sena.edu.co', rol='colaborador')
        inst2.set_password('Clave123!')
        db.session.add_all([coord, lider, inst1, inst2])
        db.session.flush()

        eq1 = EquipoEjecutor(nombre='Equipo A', lider_id=lider.id, activo=True)
        eq2 = EquipoEjecutor(nombre='Equipo B', activo=True)
        db.session.add_all([eq1, eq2])
        db.session.flush()
        lider.equipo_id = eq1.id
        inst1.equipo_id = eq1.id
        inst2.equipo_id = eq2.id

        amb1 = Ambiente(codigo='B-1', nombre='Sala Sistemas', sede='Principal', tipo='sala_sistemas', capacidad=30)
        amb2 = Ambiente(codigo='B-2', nombre='Aula 2', sede='Principal', tipo='aula', capacidad=30)
        db.session.add_all([amb1, amb2])
        db.session.flush()

        ficha1 = Ficha(codigo='J100', nombre_programa='ADSO', instructor_id=inst1.id, equipo_id=eq1.id, ambiente_id=amb1.id)
        ficha2 = Ficha(codigo='J200', nombre_programa='Gestión', instructor_id=inst2.id, equipo_id=eq2.id, ambiente_id=amb2.id)
        db.session.add_all([ficha1, ficha2])
        db.session.flush()

        ap1 = Aprendiz(ficha_id=ficha1.id, documento='123456', nombre='Carlos', apellidos='Gómez', estado='EN_FORMACION', activo=True)
        ap2 = Aprendiz(ficha_id=ficha2.id, documento='654321', nombre='María', apellidos='Pérez', estado='EN_FORMACION', activo=True)
        db.session.add_all([ap1, ap2])
        db.session.commit()
        yield app, app.test_client(), coord, lider, inst1, inst2, eq1, eq2, amb1, amb2, ficha1, ficha2, ap1, ap2
        db.session.remove()
        db.drop_all()


def _login(cliente, usuario):
    with cliente.session_transaction() as sesion:
        sesion['_user_id'] = usuario.get_id()
        sesion['_fresh'] = True


def _habil_hoy_o_ayer():
    d = date.today()
    while d.weekday() == 6:
        d -= timedelta(days=1)
    return d


def test_asistencia_ambiente_hora_inmutable_control_jornada_y_aprendiz(entorno):
    _app, cliente, coord, lider, inst1, inst2, eq1, _eq2, amb1, amb2, ficha1, ficha2, ap1, ap2 = entorno
    dia = _habil_hoy_o_ayer()

    # Programar ambas fichas hoy en la mañana
    db.session.add_all([
        AsignacionProgramacion(
            instructor_id=inst1.id,
            ficha_id=ficha1.id,
            ambiente_id=amb1.id,
            fecha_inicio=dia,
            fecha_fin=dia,
            dias_semana=1 << dia.weekday(),
            jornada='manana',
        ),
        AsignacionProgramacion(
            instructor_id=inst2.id,
            ficha_id=ficha2.id,
            ambiente_id=amb2.id,
            fecha_inicio=dia,
            fecha_fin=dia,
            dias_semana=1 << dia.weekday(),
            jornada='manana',
        ),
    ])
    db.session.commit()

    # Inst1 llama a lista cambiando de amb1 a amb2 (provoca cruce con ficha2, pero NUNCA bloquea)
    _login(cliente, inst1)
    assert cliente.get(f'/instructor/fichas/{ficha1.id}/asistencia?fecha={dia.isoformat()}').status_code == 200
    r_post = cliente.post(f'/instructor/fichas/{ficha1.id}/asistencia', data={
        'fecha': dia.isoformat(),
        'jornada': 'manana',
        'ambiente_opcion': str(amb2.id),
        'motivo_cambio_ambiente': 'Aire dañado en Sala Sistemas',
        f'asistencia_{ap1.id}': 'ASISTE',
    })
    assert r_post.status_code == 302
    ses = SesionAsistencia.query.filter_by(ficha_id=ficha1.id, fecha=dia).one()
    hora_primera = ses.creada_en
    autor_primero = ses.registrado_por_id
    assert ses.cambio_ambiente is True
    assert ses.ambiente_id == amb2.id
    assert ses.ambiente_programado_id == amb1.id
    assert autor_primero == inst1.id
    assert Notificacion.query.filter_by(destinatario_id=coord.id, tipo='ambientes').count() >= 1

    # Editar la asistencia conserva inmutable creada_en y registrado_por_id y llena actualizada_en
    r_edit = cliente.post(f'/instructor/fichas/{ficha1.id}/asistencia', data={
        'fecha': dia.isoformat(),
        'jornada': 'manana',
        'ambiente_opcion': '__otro__',
        'ambiente_texto': 'Biblioteca Central',
        'motivo_cambio_ambiente': 'Traslado temporal',
        f'asistencia_{ap1.id}': 'TARDANZA',
    })
    assert r_edit.status_code == 302
    db.session.refresh(ses)
    assert ses.creada_en == hora_primera
    assert ses.registrado_por_id == autor_primero
    assert ses.actualizada_en is not None
    assert ses.actualizado_por_id == inst1.id
    assert ses.ambiente_texto == 'Biblioteca Central'

    # Aprendiz ve el cambio de ambiente en su panel
    with cliente.session_transaction() as sesion:
        sesion.clear()
        sesion['aprendiz_documento'] = ap1.documento
        sesion['aprendiz_ficha_id'] = ficha1.id
    r_ap = cliente.get(f'/aprendiz/{ficha1.id}/panel')
    assert r_ap.status_code == 200
    assert b'Biblioteca Central' in r_ap.data
    assert b'Cambio de ambiente hoy' in r_ap.data

    # Inst2 (colaborador sin equipo liderado) NO puede abrir Control de jornada
    _login(cliente, inst2)
    assert cliente.get('/ambientes/control-jornada').status_code == 403
    assert cliente.post('/ambientes/control-jornada/recordar', data={'ficha_id': ficha2.id, 'fecha': dia.isoformat(), 'jornada': 'manana'}).status_code == 403

    # Líder de eq1 ve solo ficha1 (no ficha2)
    _login(cliente, lider)
    panel_lider = construir_control_jornada(lider, dia)
    assert [f['ficha'].codigo for f in panel_lider['filas']] == ['J100']
    assert cliente.get('/ambientes/control-jornada').status_code == 200
    with pytest.raises(PermissionError):
        enviar_recordatorio_llamado_lista(lider, ficha2.id, dia, 'manana')

    # Coordinación ve ambas fichas: J100 Llamada y J200 Pendiente
    _login(cliente, coord)
    panel_coord = construir_control_jornada(coord, dia)
    assert panel_coord['resumen']['llamadas'] == 1
    assert panel_coord['resumen']['pendientes'] == 1
    assert cliente.get(f'/ambientes/control-jornada?fecha={dia.isoformat()}').status_code == 200
    assert cliente.get(f'/ambientes/control-jornada?modo=historial&desde={(dia - timedelta(days=2)).isoformat()}&hasta={dia.isoformat()}').status_code == 200
    hist = construir_historial_jornada(coord, dia - timedelta(days=2), dia)
    assert len(hist) == 1
    assert hist[0]['ambiente_real'] == 'Biblioteca Central'

    # Recordatorio manual a ficha2 pendiente
    r_rec = cliente.post('/ambientes/control-jornada/recordar', data={
        'ficha_id': ficha2.id,
        'fecha': dia.isoformat(),
        'jornada': 'manana',
    })
    assert r_rec.status_code == 302
    assert Notificacion.query.filter_by(destinatario_id=inst2.id, tipo='ambientes').count() >= 1

    # Tablero de coordinación, Visión general y Equipos renderizan sin error con KPIs nuevos
    assert cliente.get('/coordinacion/').status_code == 200
    assert cliente.get(f'/instructor/fichas/{ficha1.id}').status_code == 200
    assert cliente.get('/programacion/equipos/').status_code == 200
    assert cliente.get('/programacion/mia').status_code == 200

    # Líder recibe 403/redirect al intentar recordar ficha fuera de su equipo
    _login(cliente, lider)
    assert cliente.post('/ambientes/control-jornada/recordar', data={
        'ficha_id': ficha2.id, 'fecha': dia.isoformat(), 'jornada': 'manana',
    }).status_code == 302
    # Coordinación con datos faltantes en recordatorio
    _login(cliente, coord)
    assert cliente.post('/ambientes/control-jornada/recordar', data={'fecha': dia.isoformat()}).status_code == 302
    assert eq1.id > 0 and ap2.id > 0

    # Ficha2 programada solo en 'manana' preselecciona Mañana en el formulario de asistencia
    _login(cliente, inst2)
    r_asis2 = cliente.get(f'/instructor/fichas/{ficha2.id}/asistencia?fecha={dia.isoformat()}')
    assert r_asis2.status_code == 200
    assert b'value="manana" selected' in r_asis2.data

    # Control de jornada marca domingo y festivo correctamente
    cj_fest = construir_control_jornada(coord, date(2027, 5, 1))
    assert cj_fest['festivo_nombre'] == 'Día del Trabajo'
    assert cj_fest['es_domingo'] is False
    cj_dom = construir_control_jornada(coord, date(2027, 5, 2))
    assert cj_dom['es_domingo'] is True
    _login(cliente, coord)
    assert cliente.get('/ambientes/control-jornada?fecha=2027-05-01').status_code == 200
    assert cliente.get('/ambientes/control-jornada?fecha=2027-05-02').status_code == 200
