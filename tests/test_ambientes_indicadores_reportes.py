"""Pruebas de indicadores, exportaciones Excel/PDF y notificaciones/push de la categoría ambientes."""

from __future__ import annotations

import io
from datetime import date, timedelta

import openpyxl
import pytest

from app import create_app, db
from app.models import (
    Ambiente,
    AsignacionProgramacion,
    Ficha,
    Instructor,
    Notificacion,
    NovedadAmbiente,
    RegistroAsistencia,
    ReservaAmbiente,
    SesionAsistencia,
)
from app.routes.notificaciones_panel import categoria_notificacion, filtrar_notificaciones_por_categoria
from app.services.notificaciones_panel_push import ruta_segura_notificacion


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
        coord = Instructor(nombre='Coord Rep', correo='coord@sena.edu.co', rol='coordinacion')
        coord.set_password('Clave123!')
        inst = Instructor(nombre='Inst Rep', correo='inst@sena.edu.co', rol='colaborador')
        inst.set_password('Clave123!')
        db.session.add_all([coord, inst])
        db.session.flush()

        amb = Ambiente(codigo='C-10', nombre='Lab Química', sede='Norte', tipo='laboratorio', capacidad=20)
        db.session.add(amb)
        db.session.flush()

        ficha = Ficha(codigo='R100', nombre_programa='Química', instructor_id=inst.id, ambiente_id=amb.id)
        db.session.add(ficha)
        db.session.flush()

        hoy = date.today()
        while hoy.weekday() == 6:
            hoy -= timedelta(days=1)
        db.session.add(AsignacionProgramacion(
            instructor_id=inst.id,
            ficha_id=ficha.id,
            ambiente_id=amb.id,
            fecha_inicio=hoy,
            fecha_fin=hoy,
            dias_semana=1 << hoy.weekday(),
            jornada='manana',
        ))
        db.session.add(ReservaAmbiente(
            ambiente_id=amb.id,
            fecha=hoy,
            jornada='tarde',
            tipo_actividad='evento',
            titulo='Feria técnica',
            solicitante_id=coord.id,
        ))
        db.session.add(NovedadAmbiente(
            ambiente_id=amb.id,
            reportado_por_id=inst.id,
            categoria='equipos',
            severidad='baja',
            descripcion='Silla suelta',
            estado='resuelta',
        ))
        ses = SesionAsistencia(ficha_id=ficha.id, fecha=hoy, jornada='manana', ambiente_id=amb.id, registrado_por_id=inst.id)
        db.session.add(ses)
        db.session.flush()
        from app.models import Aprendiz
        ap = Aprendiz(ficha_id=ficha.id, documento='99001', nombre='Uno', apellidos='Dos')
        db.session.add(ap)
        db.session.flush()
        db.session.add(RegistroAsistencia(sesion_id=ses.id, aprendiz_id=ap.id, estado='ASISTE'))
        db.session.commit()
        yield app, app.test_client(), coord, inst, hoy
        db.session.remove()
        db.drop_all()


def _login(cliente, usuario):
    with cliente.session_transaction() as sesion:
        sesion['_user_id'] = usuario.get_id()
        sesion['_fresh'] = True


def test_indicadores_reportes_excel_pdf_y_notificaciones(entorno):
    _app, cliente, coord, inst, hoy = entorno

    # Categoría y ruta segura de notificaciones para ambientes
    assert categoria_notificacion('ambientes') == 'ambientes'
    assert ruta_segura_notificacion('/ambientes/control-jornada?fecha=2026-12-30') == '/ambientes/control-jornada?fecha=2026-12-30'
    n1 = Notificacion(destinatario_tipo='instructor', destinatario_id=coord.id, mensaje='Aviso amb', tipo='ambientes', clave='amb-test-1')
    cat, lista, conteos = filtrar_notificaciones_por_categoria([n1], 'ambientes')
    assert cat == 'ambientes'
    assert len(lista) == 1
    assert conteos['ambientes'] == 1

    _login(cliente, inst)
    assert cliente.get('/ambientes/indicadores').status_code == 403
    assert cliente.get('/ambientes/exportar/control-jornada').status_code == 403

    _login(cliente, coord)
    r_ind = cliente.get(f'/ambientes/indicadores?desde={hoy.isoformat()}&hasta={hoy.isoformat()}')
    assert r_ind.status_code == 200
    assert b'Lab Qu' in r_ind.data

    # Exportar horarios Excel y PDF
    r_xls_h = cliente.get(f'/ambientes/exportar/horarios?formato=excel&vista=semana&fecha={hoy.isoformat()}')
    assert r_xls_h.status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(r_xls_h.data))
    assert 'Parrilla ambientes' in wb.sheetnames
    assert 'Ambientes libres' in wb.sheetnames

    r_pdf_h = cliente.get(f'/ambientes/exportar/horarios?formato=pdf&vista=semana&fecha={hoy.isoformat()}')
    assert r_pdf_h.status_code == 200
    assert r_pdf_h.data.startswith(b'%PDF')

    # Exportar control de jornada diario e historial Excel y PDF
    r_xls_c = cliente.get(f'/ambientes/exportar/control-jornada?formato=excel&modo=hoy&fecha={hoy.isoformat()}')
    assert r_xls_c.status_code == 200
    wb_c = openpyxl.load_workbook(io.BytesIO(r_xls_c.data))
    assert 'Control de jornada' in wb_c.sheetnames

    r_pdf_c = cliente.get(f'/ambientes/exportar/control-jornada?formato=pdf&modo=historial&desde={hoy.isoformat()}&hasta={hoy.isoformat()}')
    assert r_pdf_c.status_code == 200
    assert r_pdf_c.data.startswith(b'%PDF')

    # Verificar columna Fecha en Excel de control de jornada
    encabezados_c = [c.value for c in wb_c['Control de jornada'][1]]
    assert encabezados_c[0] == 'Fecha'

    # Verificar filtrado estricto por sede (incluye sede con otro ambiente y sede vacía)
    from app.services.ambientes_indicadores import construir_indicadores_ambientes

    amb_sur = Ambiente(codigo='S-1', nombre='Aula Sur', sede='Sur', tipo='aula', capacidad=20)
    db.session.add(amb_sur)
    db.session.flush()
    db.session.add(ReservaAmbiente(
        ambiente_id=amb_sur.id, fecha=hoy, jornada='manana', tipo_actividad='reunion',
        titulo='Reunión Sur', solicitante_id=coord.id,
    ))
    db.session.add(NovedadAmbiente(
        ambiente_id=amb_sur.id, reportado_por_id=inst.id, categoria='red',
        severidad='alta', descripcion='Sin wifi en Sur', estado='abierta',
    ))
    db.session.commit()

    ind_norte = construir_indicadores_ambientes(coord, hoy, hoy, sede='Norte')
    assert ind_norte['total_reservas'] == 1
    assert ind_norte['novedades_abiertas'] == 0
    assert ind_norte['novedades_resueltas'] == 1

    ind_sur = construir_indicadores_ambientes(coord, hoy, hoy, sede='Sur')
    assert ind_sur['total_reservas'] == 1
    assert ind_sur['novedades_abiertas'] == 1
    assert ind_sur['novedades_resueltas'] == 0

    ind_vacia = construir_indicadores_ambientes(coord, hoy, hoy, sede='Inexistente')
    assert ind_vacia['total_reservas'] == 0
    assert ind_vacia['novedades_abiertas'] == 0
    assert ind_vacia['novedades_resueltas'] == 0
    assert ind_vacia['total_cruces'] == 0
    assert ind_vacia['total_cambios_ambiente'] == 0

    # Filtrado de cambio de ambiente por sede
    ficha_c = Ficha.query.filter_by(codigo='R100').one()
    ses_c = SesionAsistencia.query.filter_by(ficha_id=ficha_c.id, fecha=hoy).one()
    ses_c.cambio_ambiente = True
    ses_c.ambiente_programado_id = ses_c.ambiente_id
    db.session.commit()
    assert construir_indicadores_ambientes(coord, hoy, hoy, sede='Norte')['total_cambios_ambiente'] == 1
    assert construir_indicadores_ambientes(coord, hoy, hoy, sede='Sur')['total_cambios_ambiente'] == 0
