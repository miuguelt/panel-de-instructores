"""Pruebas de horarios, detección de cruces, co-docencia, programación, liberaciones y parrillas."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import openpyxl
import pytest

from app import create_app, db
from app.models import (
    Ambiente,
    Ficha,
    Instructor,
    Notificacion,
    SesionAsistencia,
)
from app.services import programacion_instructores as pi
from app.services.ambientes_horarios import (
    ambiente_hoy_para_ficha,
    construir_parrilla_ambientes,
    construir_vista_hoy,
    contar_alertas_ambientes_hoy,
    detectar_choque_asistencia_en_fecha,
    detectar_choques_ambiente,
    jornada_actual_colombia,
)
from app.services.programacion_base import ErrorProgramacion
from app.services.programacion_copia import copiar_programacion_periodo
from app.services.programacion_excel import exportar_programacion_xlsx
from app.services.programacion_historial import snapshot_asignacion
from app.services.programacion_tablero import construir_estado_tablero
from app.services.programacion_tablero_acciones import duplicar_asignacion, intercambiar_asignaciones
from app.services.programacion_tramos import liberar_tramo_asignacion


@pytest.fixture
def escenario():
    app = create_app({
        'TESTING': True,
        'SQLALCHEMY_DATABASE_URI': 'sqlite:///:memory:',
        'SQLALCHEMY_ENGINE_OPTIONS': {},
        'WTF_CSRF_ENABLED': False,
        'RATELIMIT_ENABLED': False,
    })
    with app.app_context():
        db.create_all()
        coord = Instructor(nombre='Coord', correo='coord@sena.edu.co', rol='coordinacion')
        coord.set_password('Clave123!')
        inst1 = Instructor(nombre='Ana', correo='ana@sena.edu.co', rol='colaborador')
        inst1.set_password('Clave123!')
        inst2 = Instructor(nombre='Luis', correo='luis@sena.edu.co', rol='colaborador')
        inst2.set_password('Clave123!')
        db.session.add_all([coord, inst1, inst2])
        db.session.flush()

        amb1 = Ambiente(codigo='A-1', nombre='Aula 1', sede='Sede Centro', tipo='aula', capacidad=30)
        amb2 = Ambiente(codigo='A-2', nombre='Aula 2', sede='Sede Centro', tipo='aula', capacidad=25)
        amb_mant = Ambiente(codigo='A-M', nombre='Taller Mant', estado='mantenimiento', tipo='taller')
        db.session.add_all([amb1, amb2, amb_mant])
        db.session.flush()

        ficha1 = Ficha(codigo='F100', nombre_programa='ADSO', instructor_id=inst1.id, ambiente_id=amb1.id)
        ficha2 = Ficha(codigo='F200', nombre_programa='Redes', instructor_id=inst2.id, ambiente_id=amb2.id)
        db.session.add_all([ficha1, ficha2])
        db.session.commit()
        yield app, app.test_client(), coord, inst1, inst2, amb1, amb2, amb_mant, ficha1, ficha2
        db.session.remove()
        db.drop_all()


def _login(cliente, usuario):
    with cliente.session_transaction() as sesion:
        sesion['_user_id'] = usuario.get_id()
        sesion['_fresh'] = True


def _lunes_proximo():
    d = date.today() + timedelta(days=1)
    while d.weekday() != 0:
        d += timedelta(days=1)
    return d


def test_jornada_colombia_y_choques_ambiente_vs_codocencia(escenario):
    _app, cliente, coord, inst1, inst2, amb1, amb2, amb_mant, ficha1, ficha2 = escenario
    assert jornada_actual_colombia(datetime(2026, 5, 1, 14, 0, tzinfo=timezone.utc)) == 'manana'
    assert jornada_actual_colombia(datetime(2026, 5, 1, 19, 0, tzinfo=timezone.utc)) == 'tarde'
    assert jornada_actual_colombia(datetime(2026, 5, 2, 0, 0, tzinfo=timezone.utc)) == 'noche'

    lunes = _lunes_proximo()
    viernes = lunes + timedelta(days=4)

    # Programar ficha1 en amb1 (hereda habitual de ficha1)
    a1 = pi.guardar_asignacion({
        'instructor_id': inst1.id,
        'ficha_id': ficha1.id,
        'fecha_inicio': lunes.isoformat(),
        'fecha_fin': viernes.isoformat(),
        'dias_semana': ['0', '1', '2', '3', '4'],
        'jornada': 'manana',
    }, coord.id)
    assert a1.ambiente_efectivo_id == amb1.id

    # Co-docencia en la MISMA ficha1 y mismo ambiente NO es choque de ambiente
    a_codoc = pi.guardar_asignacion({
        'instructor_id': inst2.id,
        'ficha_id': ficha1.id,
        'permitir_traslape_ficha': True,
        'ambiente_id': amb1.id,
        'fecha_inicio': lunes.isoformat(),
        'fecha_fin': lunes.isoformat(),
        'modo': 'dia',
        'jornada': 'manana',
    }, coord.id)
    assert a_codoc.ambiente_id == amb1.id

    # Ambiente en mantenimiento se rechaza
    with pytest.raises(ErrorProgramacion):
        pi.guardar_asignacion({
            'instructor_id': inst2.id,
            'ficha_id': ficha2.id,
            'ambiente_id': amb_mant.id,
            'fecha_inicio': lunes.isoformat(),
            'fecha_fin': lunes.isoformat(),
            'modo': 'dia',
            'jornada': 'tarde',
        }, coord.id)

    # Ambiente inválido se rechaza
    with pytest.raises(ErrorProgramacion):
        pi.validar_datos({
            'instructor_id': inst2.id,
            'ficha_id': ficha2.id,
            'ambiente_id': 'abc',
            'fecha_inicio': lunes.isoformat(),
            'fecha_fin': lunes.isoformat(),
            'modo': 'dia',
            'jornada': 'tarde',
        })

    # Ficha2 intentando ocupar amb1 en la misma jornada -> 409 choque_ambiente
    with pytest.raises(ErrorProgramacion) as err:
        pi.guardar_asignacion({
            'instructor_id': inst2.id,
            'ficha_id': ficha2.id,
            'ambiente_id': amb1.id,
            'fecha_inicio': (lunes + timedelta(days=1)).isoformat(),
            'fecha_fin': (lunes + timedelta(days=1)).isoformat(),
            'modo': 'dia',
            'jornada': 'manana',
        }, coord.id)
    assert err.value.codigo == 'choque_ambiente'

    # Permitir compartir SIN motivo -> sigue exigiendo motivo
    with pytest.raises(ErrorProgramacion) as err_mot:
        pi.guardar_asignacion({
            'instructor_id': inst2.id,
            'ficha_id': ficha2.id,
            'ambiente_id': amb1.id,
            'permitir_compartir_ambiente': True,
            'fecha_inicio': (lunes + timedelta(days=1)).isoformat(),
            'fecha_fin': (lunes + timedelta(days=1)).isoformat(),
            'modo': 'dia',
            'jornada': 'manana',
        }, coord.id)
    assert err_mot.value.codigo == 'choque_ambiente'

    # Permitir compartir CON motivo -> guarda y notifica
    a_comp = pi.guardar_asignacion({
        'instructor_id': inst2.id,
        'ficha_id': ficha2.id,
        'ambiente_id': amb1.id,
        'permitir_compartir_ambiente': True,
        'motivo_ambiente_compartido': 'Actividad conjunta',
        'fecha_inicio': (lunes + timedelta(days=1)).isoformat(),
        'fecha_fin': (lunes + timedelta(days=1)).isoformat(),
        'modo': 'dia',
        'jornada': 'manana',
    }, coord.id)
    assert a_comp.permitir_compartir_ambiente is True
    assert Notificacion.query.filter_by(tipo='ambientes').count() >= 1

    # Preservar ambiente en snapshot, dividir tramo, duplicar, intercambiar, copiar y Excel
    snap = snapshot_asignacion(a_comp)
    assert snap['ambiente_id'] == amb1.id
    assert snap['motivo_ambiente_compartido'] == 'Actividad conjunta'

    a2 = pi.guardar_asignacion({
        'instructor_id': inst2.id,
        'ficha_id': ficha2.id,
        'ambiente_id': amb2.id,
        'fecha_inicio': lunes.isoformat(),
        'fecha_fin': viernes.isoformat(),
        'dias_semana': ['0', '1', '2', '3', '4'],
        'jornada': 'tarde',
    }, coord.id)
    res_lib = liberar_tramo_asignacion(a2, lunes + timedelta(days=2), lunes + timedelta(days=2), coord.id)
    assert res_lib['accion'] == 'dividida'
    a_dup = duplicar_asignacion(a1, lunes + timedelta(days=7), lunes + timedelta(days=9), instructor_id=inst1.id, creado_por_id=coord.id)
    assert a_dup.id != a1.id
    copiar_programacion_periodo(coord, modo='semana', origen_fecha=lunes, destino_fecha=lunes + timedelta(days=14))
    tablero_prg = construir_estado_tablero(coord, {'vista': 'semana', 'perspectiva': 'general', 'fecha': lunes, 'equipo': None, 'programa': None, 'jornada': None})
    assert any(amb['id'] == amb1.id for amb in tablero_prg['ambientes_selector'])

    # Intercambio rápido preserva ambiente (bloques limpios en semana futura)
    sem_swap = lunes + timedelta(days=21)
    a_sw1 = pi.guardar_asignacion({
        'instructor_id': inst1.id, 'ficha_id': ficha1.id, 'ambiente_id': amb1.id,
        'fecha_inicio': sem_swap.isoformat(), 'fecha_fin': sem_swap.isoformat(), 'modo': 'dia', 'jornada': 'noche',
    }, coord.id)
    a_sw2 = pi.guardar_asignacion({
        'instructor_id': inst2.id, 'ficha_id': ficha2.id, 'ambiente_id': amb2.id,
        'fecha_inicio': sem_swap.isoformat(), 'fecha_fin': sem_swap.isoformat(), 'modo': 'dia', 'jornada': 'noche',
    }, coord.id)
    intercambiar_asignaciones(a_sw1, a_sw2, permitir_traslape_ficha=True)
    assert a_sw1.instructor_id == inst2.id and a_sw1.ambiente_id == amb1.id
    assert a_sw2.instructor_id == inst1.id and a_sw2.ambiente_id == amb2.id

    xls_bytes = exportar_programacion_xlsx('semana', lunes, viernes, [], [], {})
    wb = openpyxl.load_workbook(filename=__import__('io').BytesIO(xls_bytes))
    assert 'Ambiente' in [c.value for c in wb.active[1]]

    # Antes del cambio de ambiente en lista, dia_prueba tiene cruce real entre ficha1 y ficha2 en amb1
    dia_prueba = lunes + timedelta(days=1)
    vista_antes = construir_vista_hoy(dia_prueba)
    assert vista_antes['resumen']['cruces'] >= 1
    assert contar_alertas_ambientes_hoy(dia_prueba) >= 1
    parrilla_sem = construir_parrilla_ambientes('semana', dia_prueba)
    assert parrilla_sem['total_cruces'] >= 1
    parrilla_mes = construir_parrilla_ambientes('mes', dia_prueba, solo_cruces=True)
    assert len(parrilla_mes['filas']) >= 1

    # Liberado hoy al cambiar de ambiente en llamado a lista (ficha1 libera amb1 y deja sin cruce a ficha2)
    ses = SesionAsistencia(
        ficha_id=ficha1.id,
        fecha=dia_prueba,
        jornada='manana',
        ambiente_id=amb2.id,
        ambiente_programado_id=amb1.id,
        cambio_ambiente=True,
        motivo_cambio_ambiente='Proyector dañado',
        registrado_por_id=inst1.id,
    )
    db.session.add(ses)
    db.session.commit()

    vista_hoy = construir_vista_hoy(dia_prueba)
    assert vista_hoy['resumen']['cambios_hoy'] >= 1
    assert vista_hoy['resumen']['cruces'] == 0

    # Detección en ambiente_hoy_para_ficha y endpoints HTTP
    info_f1 = ambiente_hoy_para_ficha(ficha1, dia_prueba, 'manana')
    assert info_f1['cambio_ambiente'] is True
    assert info_f1['ambiente_id'] == amb2.id
    assert ambiente_hoy_para_ficha(None)['tiene_ambiente'] is False
    assert detectar_choques_ambiente(None, ficha1.id, lunes, lunes, 1, 'manana')['hay_choque'] is False
    assert detectar_choque_asistencia_en_fecha(None, ficha1.id, dia_prueba, 'manana')['hay_choque'] is False
    assert contar_alertas_ambientes_hoy(dia_prueba) == 0

    _login(cliente, coord)
    assert cliente.get(f'/ambientes/?fecha={dia_prueba.isoformat()}').status_code == 200
    assert cliente.get(f'/ambientes/parrilla?vista=semana&fecha={dia_prueba.isoformat()}').status_code == 200
    assert cliente.get(f'/ambientes/parrilla?vista=mes&fecha={dia_prueba.isoformat()}&solo_libres=1').status_code == 200
    r_disp = cliente.get('/programacion/disponibilidad', query_string={
        'fecha_inicio': dia_prueba.isoformat(),
        'fecha_fin': dia_prueba.isoformat(),
        'dias_semana': str(dia_prueba.weekday()),
        'jornada': 'manana',
        'ficha_id': ficha2.id,
        'ambiente_id': amb1.id,
    })
    assert r_disp.status_code == 200
    assert r_disp.get_json()['valido'] is True

    r_api = cliente.get('/ambientes/api/verificar-ocupacion', query_string={
        'ambiente_id': amb1.id,
        'fecha': dia_prueba.isoformat(),
        'jornada': 'manana',
        'ficha_id': ficha2.id,
    })
    assert r_api.status_code == 200
    assert 'hay_choque' in r_api.get_json()
    r_api_sin = cliente.get('/ambientes/api/verificar-ocupacion')
    assert r_api_sin.get_json()['hay_choque'] is False
    r_api_res = cliente.get('/ambientes/api/verificar-ocupacion', query_string={
        'ambiente_id': amb1.id,
        'fecha': dia_prueba.isoformat(),
        'jornada': 'manana',
    })
    assert r_api_res.status_code == 200

    # Crear asignación por POST inline devolviendo 409 choque_ambiente
    r_409 = cliente.post('/programacion/asignaciones', json={
        'instructor_id': inst2.id,
        'ficha_id': ficha2.id,
        'ambiente_id': amb1.id,
        'fecha_inicio': (lunes + timedelta(days=3)).isoformat(),
        'fecha_fin': (lunes + timedelta(days=3)).isoformat(),
        'modo': 'dia',
        'jornada': 'manana',
    }, headers={'X-Prg-Inline': '1'})
    assert r_409.status_code == 409
    assert r_409.get_json()['codigo'] == 'choque_ambiente'

    # Sesión no programada con cambio_ambiente=False sí ocupa el ambiente y evita falsos libres
    dia_no_prog = lunes + timedelta(days=28)
    db.session.add(SesionAsistencia(
        ficha_id=ficha1.id,
        fecha=dia_no_prog,
        jornada='noche',
        ambiente_id=amb2.id,
        cambio_ambiente=False,
        registrado_por_id=inst1.id,
    ))
    db.session.commit()
    oc_np = construir_vista_hoy(dia_no_prog)
    assert not any(
        item['ambiente'].id == amb2.id and item['jornada'] == 'noche'
        for item in oc_np['libres_hoy']
    )
    assert detectar_choque_asistencia_en_fecha(amb2.id, ficha2.id, dia_no_prog, 'noche')['hay_choque'] is True

    # Navegación mensual en 31 de enero y 31 de marzo nunca salta ni repite febrero
    html_ene = cliente.get('/ambientes/parrilla?vista=mes&fecha=2026-01-31').get_data(as_text=True)
    assert 'fecha=2025-12-01' in html_ene
    assert 'fecha=2026-02-01' in html_ene
    html_mar = cliente.get('/ambientes/parrilla?vista=mes&fecha=2026-03-31').get_data(as_text=True)
    assert 'fecha=2026-02-01' in html_mar
    assert 'fecha=2026-04-01' in html_mar

    # Banderas de festivo y domingo en vista Hoy
    vista_fest = construir_vista_hoy(date(2027, 5, 1))
    assert vista_fest['festivo_nombre'] == 'Día del Trabajo'
    assert vista_fest['es_domingo'] is False
    vista_dom = construir_vista_hoy(date(2027, 5, 2))
    assert vista_dom['es_domingo'] is True
    assert cliente.get('/ambientes/?fecha=2027-05-01').status_code == 200
    assert cliente.get('/ambientes/?fecha=2027-05-02').status_code == 200


def test_contar_alertas_ambientes_con_catalogo_vacio():
    app = create_app({
        'TESTING': True,
        'SQLALCHEMY_DATABASE_URI': 'sqlite:///:memory:',
        'SQLALCHEMY_ENGINE_OPTIONS': {},
        'WTF_CSRF_ENABLED': False,
        'RATELIMIT_ENABLED': False,
    })
    with app.app_context():
        db.create_all()
        assert contar_alertas_ambientes_hoy(date(2026, 12, 30)) == 0
        db.session.remove()
        db.drop_all()
