"""Pruebas de catálogo, alta en lote, aforo, mantenimiento, reservas, novedades y permisos."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from app import create_app, db
from app.models import (
    Aprendiz,
    AsignacionProgramacion,
    EquipoEjecutor,
    Ficha,
    Instructor,
    Notificacion,
    NovedadAmbiente,
    ReservaAmbiente,
)
from app.services.ambientes_catalogo import (
    ErrorAmbiente,
    asignar_ambiente_a_ficha,
    crear_ambientes_en_lote,
    guardar_ambiente,
    listar_ambientes,
    reportar_novedad_ambiente,
    sedes_registradas,
)
from app.services.ambientes_reservas import cancelar_reserva, crear_reserva, reubicar_reserva
from app.services.festivos import nombre_festivo_colombia
from app.services.permisos import puede_administrar_ambientes, puede_gestionar_reserva, puede_ver_control_jornada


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
        coord = Instructor(nombre='Coord Uno', correo='coord@sena.edu.co', rol='coordinacion')
        coord.set_password('Clave123!')
        lider = Instructor(nombre='Lider Uno', correo='lider@sena.edu.co', rol='colaborador')
        lider.set_password('Clave123!')
        inst = Instructor(nombre='Instructor Uno', correo='inst@sena.edu.co', rol='colaborador')
        inst.set_password('Clave123!')
        db.session.add_all([coord, lider, inst])
        db.session.flush()

        equipo = EquipoEjecutor(nombre='Sistemas', lider_id=lider.id, activo=True)
        db.session.add(equipo)
        db.session.flush()
        lider.equipo_id = equipo.id
        inst.equipo_id = equipo.id

        ficha = Ficha(
            codigo='31001',
            nombre_programa='ADSO',
            instructor_id=inst.id,
            equipo_id=equipo.id,
        )
        otra_ficha = Ficha(
            codigo='31002',
            nombre_programa='Contabilidad',
            instructor_id=coord.id,
        )
        db.session.add_all([ficha, otra_ficha])
        db.session.flush()
        for idx in range(5):
            db.session.add(Aprendiz(
                ficha_id=ficha.id,
                documento=f'100{idx}',
                nombre=f'Ap{idx}',
                apellidos='Test',
                estado='EN_FORMACION',
                activo=True,
            ))
        db.session.commit()
        yield app, app.test_client(), coord, lider, inst, equipo, ficha, otra_ficha
        db.session.remove()
        db.drop_all()


def _login(cliente, usuario):
    with cliente.session_transaction() as sesion:
        sesion['_user_id'] = usuario.get_id()
        sesion['_fresh'] = True


def _proximo_habil(dias=1):
    d = date.today() + timedelta(days=dias)
    while d.weekday() == 6 or nombre_festivo_colombia(d):
        d += timedelta(days=1)
    return d


def test_catalogo_crud_lote_duplicados_y_aforo(entorno):
    _app, cliente, coord, lider, inst, _equipo, ficha, _otra = entorno
    assert puede_administrar_ambientes(coord) is True
    assert puede_administrar_ambientes(inst) is False
    assert puede_ver_control_jornada(lider) is True
    assert puede_ver_control_jornada(inst) is False

    amb, _ = guardar_ambiente({
        'codigo': 'S-1',
        'nombre': 'Sala 1',
        'sede': 'Vélez',
        'tipo': 'sala_sistemas',
        'capacidad': '3',
    }, coord)
    assert sedes_registradas() == ['Vélez']
    assert len(listar_ambientes(sede='Vélez', tipo='sala_sistemas', capacidad_min=2)) == 1
    assert len(listar_ambientes(capacidad_min=10)) == 0

    with pytest.raises(ErrorAmbiente):
        guardar_ambiente({'nombre': 'sala 1', 'sede': 'Vélez'}, coord)
    with pytest.raises(ErrorAmbiente):
        guardar_ambiente({'nombre': '', 'sede': 'Vélez'}, coord)
    with pytest.raises(ErrorAmbiente):
        guardar_ambiente({'nombre': 'Mal Cap', 'capacidad': '0'}, coord)
    with pytest.raises(ErrorAmbiente):
        guardar_ambiente({'nombre': 'Mal Cap 2', 'capacidad': 'abc'}, coord)
    with pytest.raises(ErrorAmbiente):
        guardar_ambiente({'nombre': 'Mal Tipo', 'tipo': 'desconocido'}, coord)
    with pytest.raises(ErrorAmbiente):
        guardar_ambiente({'nombre': 'Mal Estado', 'estado': 'cerrado'}, coord)

    res_lista = crear_ambientes_en_lote({
        'modo_lote': 'lista',
        'lista_ambientes': 'A-101|Aula 101\nA-102 - Aula 102\nSala 1\nAuditorio Norte\n',
        'sede': 'Vélez',
        'tipo': 'aula',
        'capacidad': '30',
    }, coord)
    assert res_lista == {'creados': 3, 'omitidos': 1}

    res_rango = crear_ambientes_en_lote({
        'modo_lote': 'rango',
        'prefijo': 'Lab ',
        'rango_desde': '1',
        'rango_hasta': '3',
        'sede': 'Vélez',
        'tipo': 'laboratorio',
    }, coord)
    assert res_rango == {'creados': 3, 'omitidos': 0}

    with pytest.raises(ErrorAmbiente):
        crear_ambientes_en_lote({'modo_lote': 'rango', 'rango_desde': '5', 'rango_hasta': '2'}, coord)
    with pytest.raises(ErrorAmbiente):
        crear_ambientes_en_lote({'modo_lote': 'rango', 'rango_desde': 'a', 'rango_hasta': 'b'}, coord)
    with pytest.raises(ErrorAmbiente):
        crear_ambientes_en_lote({'modo_lote': 'lista', 'lista_ambientes': ''}, coord)
    with pytest.raises(ErrorAmbiente):
        crear_ambientes_en_lote({'modo_lote': 'lista', 'lista_ambientes': '\n'.join(f'X{i}' for i in range(101))}, coord)
    with pytest.raises(ErrorAmbiente):
        crear_ambientes_en_lote({'modo_lote': 'lista', 'lista_ambientes': 'X', 'tipo': 'invalido'}, coord)

    # Aforo excedido: 5 aprendices activos vs capacidad 3
    asig_res = asignar_ambiente_a_ficha(ficha, amb.id, lider)
    assert asig_res['aforo']['excede'] is True
    assert '5 aprendices activos' in asig_res['aforo']['mensaje']
    with pytest.raises(ErrorAmbiente):
        asignar_ambiente_a_ficha(ficha, amb.id, inst)
    with pytest.raises(ErrorAmbiente):
        asignar_ambiente_a_ficha(ficha, 'no-num', coord)

    # Rutas HTTP de catálogo y lote
    _login(cliente, coord)
    r_get = cliente.get('/ambientes/catalogo')
    assert r_get.status_code == 200
    assert b'Sala 1' in r_get.data
    assert cliente.post('/ambientes/catalogo', data={'nombre': 'Nueva Sala', 'tipo': 'aula'}).status_code == 302
    assert cliente.post('/ambientes/catalogo', data={'nombre': ''}).status_code == 302
    assert cliente.post('/ambientes/catalogo/lote', data={'modo_lote': 'rango', 'prefijo': 'T', 'rango_desde': '1', 'rango_hasta': '2'}).status_code == 302
    assert cliente.post('/ambientes/catalogo/lote', data={'modo_lote': 'lista', 'lista_ambientes': ''}).status_code == 302
    assert cliente.post(f'/ambientes/catalogo/{amb.id}', data={'nombre': 'Sala 1 Editada', 'sede': 'Vélez', 'tipo': 'sala_sistemas', 'capacidad': '30'}).status_code == 302
    assert cliente.post(f'/ambientes/catalogo/{amb.id}', data={'nombre': ''}).status_code == 302
    assert cliente.post('/ambientes/catalogo/99999', data={'nombre': 'X'}).status_code == 404
    assert cliente.post('/ambientes/fichas/asignar', data={'ficha_id': ficha.id, 'ambiente_id': amb.id}).status_code == 302
    assert cliente.post('/ambientes/fichas/asignar', data={'ficha_id': 'bad'}).status_code == 302

    _login(cliente, inst)
    assert cliente.post('/ambientes/catalogo', data={'nombre': 'Bloqueada'}).status_code == 403
    assert cliente.post('/ambientes/fichas/asignar', data={'ficha_id': ficha.id, 'ambiente_id': ''}).status_code == 302


def test_reservas_novedades_y_mantenimiento_con_notificaciones(entorno):
    _app, cliente, coord, _lider, inst, _equipo, ficha, _otra = entorno
    amb1, _ = guardar_ambiente({'nombre': 'Auditorio A', 'tipo': 'auditorio', 'capacidad': '80'}, coord)
    amb2, _ = guardar_ambiente({'nombre': 'Sala B', 'tipo': 'sala_sistemas', 'capacidad': '30'}, coord)
    fecha = _proximo_habil(2)
    db.session.add(AsignacionProgramacion(
        instructor_id=inst.id,
        ficha_id=ficha.id,
        ambiente_id=amb1.id,
        fecha_inicio=fecha,
        fecha_fin=fecha,
        dias_semana=1 << fecha.weekday(),
        jornada='manana',
    ))
    db.session.commit()

    # Reserva directa en franja libre
    reserva = crear_reserva({
        'ambiente_id': amb1.id,
        'fecha': fecha.isoformat(),
        'jornada': 'tarde',
        'tipo_actividad': 'comite',
        'titulo': 'Comité Trimestral',
        'ficha_id': ficha.id,
    }, inst)
    assert reserva.esta_activa is True
    assert puede_gestionar_reserva(reserva, inst) is True
    assert puede_gestionar_reserva(reserva, coord) is True
    assert Notificacion.query.filter_by(destinatario_id=coord.id, tipo='ambientes').count() >= 1

    # Choque al reservar franja ocupada por ficha
    with pytest.raises(ErrorAmbiente) as err:
        crear_reserva({
            'ambiente_id': amb1.id,
            'fecha': fecha.isoformat(),
            'jornada': 'manana',
            'tipo_actividad': 'reunion',
            'titulo': 'Choque',
        }, inst)
    assert err.value.codigo == 'choque'

    # Validaciones de reserva
    with pytest.raises(ErrorAmbiente):
        crear_reserva({'ambiente_id': '', 'fecha': fecha.isoformat(), 'jornada': 'tarde', 'titulo': 'X'}, inst)
    with pytest.raises(ErrorAmbiente):
        crear_reserva({'ambiente_id': amb1.id, 'fecha': '', 'jornada': 'tarde', 'titulo': 'X'}, inst)
    domingo = fecha + timedelta(days=(6 - fecha.weekday()) % 7)
    with pytest.raises(ErrorAmbiente):
        crear_reserva({'ambiente_id': amb1.id, 'fecha': domingo.isoformat(), 'jornada': 'tarde', 'titulo': 'X'}, inst)
    with pytest.raises(ErrorAmbiente):
        crear_reserva({'ambiente_id': amb1.id, 'fecha': fecha.isoformat(), 'jornada': 'madrugada', 'titulo': 'X'}, inst)
    with pytest.raises(ErrorAmbiente):
        crear_reserva({'ambiente_id': amb1.id, 'fecha': fecha.isoformat(), 'jornada': 'tarde', 'tipo_actividad': 'x', 'titulo': 'X'}, inst)
    with pytest.raises(ErrorAmbiente):
        crear_reserva({'ambiente_id': amb1.id, 'fecha': fecha.isoformat(), 'jornada': 'tarde', 'titulo': ''}, inst)
    with pytest.raises(ErrorAmbiente):
        crear_reserva({'ambiente_id': amb1.id, 'fecha': fecha.isoformat(), 'jornada': 'tarde', 'titulo': 'X', 'ficha_id': '99999'}, inst)

    # Reubicar por coordinación y luego cancelar
    with pytest.raises(ErrorAmbiente):
        reubicar_reserva(reserva, amb2.id, fecha.isoformat(), 'noche', inst)
    reubicar_reserva(reserva, amb2.id, fecha.isoformat(), 'noche', coord, motivo='Cambio logístico')
    assert reserva.ambiente_id == amb2.id
    with pytest.raises(ErrorAmbiente):
        reubicar_reserva(reserva, amb1.id, fecha.isoformat(), 'manana', coord)
    cancelar_reserva(reserva, coord, motivo='Reprogramado')
    assert reserva.esta_activa is False
    with pytest.raises(ErrorAmbiente):
        cancelar_reserva(reserva, coord)
    with pytest.raises(ErrorAmbiente):
        reubicar_reserva(reserva, amb2.id, fecha.isoformat(), 'tarde', coord)

    # Poner amb1 en mantenimiento con programación activa dispara alerta
    amb1_edit, afectaciones = guardar_ambiente({
        'nombre': amb1.nombre,
        'tipo': amb1.tipo,
        'estado': 'mantenimiento',
    }, coord, ambiente=amb1)
    assert amb1_edit.estado == 'mantenimiento'
    assert afectaciones['asignaciones'] == 1
    assert Notificacion.query.filter_by(destinatario_id=inst.id, tipo='ambientes').count() >= 1

    # Novedad reportada por instructor y resuelta por coordinación
    with pytest.raises(ErrorAmbiente):
        reportar_novedad_ambiente(amb2, {'categoria': 'invalida', 'descripcion': 'x'}, inst)
    with pytest.raises(ErrorAmbiente):
        reportar_novedad_ambiente(amb2, {'severidad': 'critica', 'descripcion': 'x'}, inst)
    with pytest.raises(ErrorAmbiente):
        reportar_novedad_ambiente(amb2, {'descripcion': ''}, inst)

    _login(cliente, inst)
    assert cliente.get('/ambientes/reservas').status_code == 200
    assert cliente.get('/ambientes/reservas?historial=1').status_code == 200
    assert cliente.post('/ambientes/reservas', data={
        'ambiente_id': amb2.id, 'fecha': fecha.isoformat(), 'jornada': 'tarde',
        'tipo_actividad': 'tyt', 'titulo': 'Simulacro TyT',
    }).status_code == 302
    res_nueva = ReservaAmbiente.query.filter_by(titulo='Simulacro TyT').one()
    assert cliente.post(f'/ambientes/reservas/{res_nueva.id}/reubicar', data={'ambiente_id': amb2.id}).status_code == 403
    assert cliente.post('/ambientes/novedades', data={
        'ambiente_id': amb2.id, 'categoria': 'proyector', 'severidad': 'alta',
        'descripcion': 'Proyector sin imagen HDMI',
    }).status_code == 302
    assert cliente.post('/ambientes/novedades', data={'ambiente_id': 'bad'}).status_code == 302
    assert cliente.post('/ambientes/novedades', data={'ambiente_id': amb2.id, 'descripcion': ''}).status_code == 302
    nov = NovedadAmbiente.query.filter_by(ambiente_id=amb2.id).one()
    assert cliente.post(f'/ambientes/novedades/{nov.id}/actualizar', data={'estado': 'resuelta'}).status_code == 403

    _login(cliente, coord)
    assert cliente.post(f'/ambientes/reservas/{res_nueva.id}/reubicar', data={
        'ambiente_id': amb2.id, 'fecha': fecha.isoformat(), 'jornada': 'noche',
    }).status_code == 302
    assert cliente.post(f'/ambientes/reservas/{res_nueva.id}/cancelar', data={'motivo_cancelacion': 'OK'}).status_code == 302
    assert cliente.post(f'/ambientes/reservas/{res_nueva.id}/cancelar', data={}).status_code == 302
    assert cliente.post('/ambientes/reservas/99999/cancelar', data={}).status_code == 404
    assert cliente.post('/ambientes/reservas/99999/reubicar', data={}).status_code == 404
    assert cliente.post(f'/ambientes/catalogo/{amb2.id}/estado', data={'estado': 'mantenimiento'}).status_code == 302
    assert cliente.post(f'/ambientes/catalogo/{amb2.id}/estado', data={'estado': 'disponible'}).status_code == 302
    assert cliente.post(f'/ambientes/novedades/{nov.id}/actualizar', data={'estado': 'resuelta', 'resolucion': 'Cable cambiado'}).status_code == 302
    assert cliente.post(f'/ambientes/novedades/{nov.id}/actualizar', data={'estado': 'en_atencion'}).status_code == 302
    assert cliente.post(f'/ambientes/novedades/{nov.id}/actualizar', data={'estado': 'invalido'}).status_code == 302
    assert cliente.post('/ambientes/novedades/99999/actualizar', data={'estado': 'resuelta'}).status_code == 404

    # Festivo de Colombia: crear_reserva, reubicar_reserva y API en vivo rechazan domingo y festivo
    with pytest.raises(ErrorAmbiente, match='festivo'):
        crear_reserva({
            'ambiente_id': amb2.id,
            'fecha': '2027-05-01',
            'jornada': 'manana',
            'tipo_actividad': 'reunion',
            'titulo': 'No debe crearse',
        }, inst)
    fecha_reloc = _proximo_habil((fecha - date.today()).days + 7)
    res_reloc = crear_reserva({
        'ambiente_id': amb2.id,
        'fecha': fecha_reloc.isoformat(),
        'jornada': 'manana',
        'tipo_actividad': 'reunion',
        'titulo': 'Reubicable',
    }, inst)
    with pytest.raises(ErrorAmbiente, match='festivo'):
        reubicar_reserva(res_reloc, amb2.id, '2027-05-01', 'manana', coord)

    # Reubicar a otro ambiente actualiza inmediatamente la relación en memoria y la notificación/flash
    amb3, _ = guardar_ambiente({'nombre': 'Sala Nueva Reloc', 'tipo': 'aula', 'observaciones': 'Ventilador nuevo'}, coord)
    reubicar_reserva(res_reloc, amb3.id, fecha_reloc.isoformat(), 'tarde', coord, motivo='Aire')
    assert res_reloc.ambiente.id == amb3.id
    notif_reloc = Notificacion.query.filter_by(destinatario_id=inst.id, tipo='ambientes').order_by(Notificacion.id.desc()).first()
    assert 'Sala Nueva Reloc' in notif_reloc.mensaje

    amb3_dup, _ = guardar_ambiente({'nombre': 'Sala Nueva Reloc', 'tipo': 'aula', 'observaciones': 'Ventilador nuevo'}, coord, ambiente=amb3)
    assert amb3_dup.observaciones == 'Ventilador nuevo'

    # Flash HTTP de reubicación y preservación de observaciones via POST
    amb4, _ = guardar_ambiente({'nombre': 'Sala Flash Dest', 'tipo': 'aula', 'observaciones': 'Nota original'}, coord)
    resp_reloc = cliente.post(
        f'/ambientes/reservas/{res_reloc.id}/reubicar',
        data={'ambiente_id': amb4.id, 'fecha': fecha_reloc.isoformat(), 'jornada': 'noche', 'motivo': 'Logística'},
        follow_redirects=True,
    )
    assert resp_reloc.status_code == 200
    assert b'Sala Flash Dest' in resp_reloc.data

    cliente.post(f'/ambientes/catalogo/{amb4.id}', data={
        'nombre': amb4.nombre, 'tipo': amb4.tipo, 'estado': 'disponible', 'observaciones': 'Nota conservada',
    })
    db.session.refresh(amb4)
    assert amb4.observaciones == 'Nota conservada'

    # API verificar-ocupacion en domingo y festivo
    r_dom = cliente.get('/ambientes/api/verificar-ocupacion', query_string={
        'ambiente_id': amb4.id, 'fecha': '2027-05-02', 'jornada': 'manana',
    })
    assert r_dom.get_json()['hay_choque'] is True
    assert 'domingo' in r_dom.get_json()['mensaje'].lower()

    r_fest = cliente.get('/ambientes/api/verificar-ocupacion', query_string={
        'ambiente_id': amb4.id, 'fecha': '2027-05-01', 'jornada': 'manana',
    })
    assert r_fest.get_json()['hay_choque'] is True
    assert 'festivo' in r_fest.get_json()['mensaje'].lower()
