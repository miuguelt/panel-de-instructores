"""Pruebas de modelos de ambientes y migración idempotente z67."""

from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

from app import create_app, db
from app.models import (
    Ambiente,
    AsignacionProgramacion,
    Ficha,
    Instructor,
    NovedadAmbiente,
    ReservaAmbiente,
    SesionAsistencia,
)


def _crear_app():
    return create_app({
        'TESTING': True,
        'SQLALCHEMY_DATABASE_URI': 'sqlite:///:memory:',
        'SQLALCHEMY_ENGINE_OPTIONS': {},
        'WTF_CSRF_ENABLED': False,
        'RATELIMIT_ENABLED': False,
    })


def _cargar_migracion_z67():
    ruta = Path(__file__).resolve().parent.parent / 'migrations' / 'versions' / 'z67_ambientes_y_control_jornada.py'
    spec = importlib.util.spec_from_file_location('z67_ambientes', ruta)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_modelos_ambiente_reserva_novedad_y_propiedades():
    app = _crear_app()
    with app.app_context():
        db.create_all()
        inst = Instructor(nombre='Coord Demo', correo='coord@sena.edu.co', rol='coordinacion')
        inst.set_password('ClaveSegura123!')
        db.session.add(inst)
        db.session.flush()

        amb = Ambiente(
            codigo='A-101',
            nombre='Sala de Sistemas 1',
            sede='Sede Principal',
            bloque='Bloque A',
            piso='Piso 2',
            tipo='sala_sistemas',
            capacidad=30,
            dotacion='30 computadores',
            estado='disponible',
            creado_por_id=inst.id,
        )
        amb_sin_cod = Ambiente(nombre='Auditorio', tipo='auditorio', estado='mantenimiento')
        db.session.add_all([amb, amb_sin_cod])
        db.session.flush()

        assert amb.tipo_etiqueta == 'Sala de sistemas'
        assert amb.estado_etiqueta == 'Disponible'
        assert amb.ubicacion_resumen == 'Sede Principal · Bloque A · Piso 2'
        assert amb.etiqueta_completa == 'A-101 - Sala de Sistemas 1'
        assert amb.esta_disponible is True
        assert 'A-101' in repr(amb)
        assert amb_sin_cod.etiqueta_completa == 'Auditorio'
        assert amb_sin_cod.esta_disponible is False

        ficha = Ficha(codigo='3001001', nombre_programa='ADSO', instructor_id=inst.id, ambiente_id=amb.id)
        db.session.add(ficha)
        db.session.flush()

        asig = AsignacionProgramacion(
            instructor_id=inst.id,
            ficha_id=ficha.id,
            fecha_inicio=date(2026, 12, 1),
            fecha_fin=date(2026, 12, 5),
            jornada='manana',
        )
        db.session.add(asig)
        db.session.flush()
        assert asig.ambiente_efectivo.id == amb.id
        assert asig.ambiente_efectivo_id == amb.id
        asig.ambiente_id = amb_sin_cod.id
        db.session.flush()
        assert asig.ambiente_efectivo.id == amb_sin_cod.id
        assert asig.ambiente_efectivo_id == amb_sin_cod.id

        sesion = SesionAsistencia(ficha_id=ficha.id, fecha=date(2026, 12, 1), ambiente_id=amb.id)
        db.session.add(sesion)
        db.session.flush()
        assert sesion.etiqueta_ambiente == 'A-101 - Sala de Sistemas 1'
        sesion.ambiente_id = None
        sesion.ambiente_texto = 'Biblioteca'
        db.session.flush()
        assert sesion.etiqueta_ambiente == 'Biblioteca'

        reserva = ReservaAmbiente(
            ambiente_id=amb.id,
            fecha=date(2026, 12, 2),
            jornada='tarde',
            tipo_actividad='comite',
            titulo='Comité de seguimiento',
            ficha_id=ficha.id,
            solicitante_id=inst.id,
        )
        db.session.add(reserva)
        db.session.flush()
        assert reserva.jornada_etiqueta == 'Tarde'
        assert reserva.tipo_etiqueta == 'Comité'
        assert reserva.esta_activa is True
        assert 'ReservaAmbiente' in repr(reserva)

        novedad = NovedadAmbiente(
            ambiente_id=amb.id,
            reportado_por_id=inst.id,
            categoria='red',
            severidad='alta',
            descripcion='Sin acceso a internet en 5 equipos',
        )
        db.session.add(novedad)
        db.session.commit()
        assert novedad.categoria_etiqueta == 'Conectividad / red'
        assert novedad.severidad_etiqueta == 'Alta'
        assert novedad.estado_etiqueta == 'Abierta'
        assert 'NovedadAmbiente' in repr(novedad)


def test_migracion_z67_upgrade_y_downgrade_idempotente():
    mig = _cargar_migracion_z67()
    engine = sa.create_engine('sqlite:///:memory:')
    with engine.begin() as conn:
        conn.execute(sa.text('CREATE TABLE instructores (id INTEGER PRIMARY KEY)'))
        conn.execute(sa.text('CREATE TABLE fichas (id INTEGER PRIMARY KEY, codigo VARCHAR(30))'))
        conn.execute(sa.text('CREATE TABLE asignaciones_programacion (id INTEGER PRIMARY KEY, ficha_id INTEGER, jornada VARCHAR(10), fecha_inicio DATE, fecha_fin DATE)'))
        conn.execute(sa.text('CREATE TABLE sesiones_asistencia (id INTEGER PRIMARY KEY, ficha_id INTEGER)'))

        ctx = MigrationContext.configure(conn)
        with Operations.context(ctx):
            mig.upgrade()
            mig.upgrade()  # Idempotencia

        insp = sa.inspect(conn)
        tablas = set(insp.get_table_names())
        assert {'ambientes', 'reservas_ambientes', 'novedades_ambientes'}.issubset(tablas)
        assert 'ambiente_id' in {c['name'] for c in insp.get_columns('fichas')}
        assert 'permitir_compartir_ambiente' in {c['name'] for c in insp.get_columns('asignaciones_programacion')}
        assert 'actualizada_en' in {c['name'] for c in insp.get_columns('sesiones_asistencia')}

        with Operations.context(ctx):
            mig.downgrade()

        insp_post = sa.inspect(conn)
        tablas_post = set(insp_post.get_table_names())
        assert 'ambientes' not in tablas_post
        assert 'reservas_ambientes' not in tablas_post
        assert 'novedades_ambientes' not in tablas_post
        assert 'ambiente_id' not in {c['name'] for c in insp_post.get_columns('fichas')}

        with Operations.context(ctx):
            mig.upgrade()
        assert 'ambientes' in set(sa.inspect(conn).get_table_names())
