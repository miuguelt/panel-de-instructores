"""Migración z60: tablas de remisión a comité y vínculo alertas.remision_id."""

import importlib.util
import os

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect, text

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUTA = os.path.join(RAIZ, 'migrations', 'versions', 'z60_remisiones_comite.py')
TABLAS = {'lotes_remision_comite', 'remisiones_comite', 'remisiones_comite_causales',
          'remisiones_comite_evidencias', 'remisiones_comite_eventos'}


def _cargar():
    spec = importlib.util.spec_from_file_location('revision_z60', RUTA)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def _ejecutar(conexion, funcion):
    with Operations.context(MigrationContext.configure(conexion)):
        funcion()


def test_upgrade_downgrade_conserva_alertas():
    revision = _cargar()
    assert revision.revision == 'z60remisioncomite'
    assert revision.down_revision == 'z59indicesfluid'

    motor = create_engine('sqlite:///:memory:')
    with motor.connect() as conexion:
        for tabla in ('instructores', 'fichas', 'aprendices'):
            conexion.execute(text(f'CREATE TABLE {tabla} (id INTEGER PRIMARY KEY)'))
        conexion.execute(text('CREATE TABLE alertas (id INTEGER PRIMARY KEY, titulo VARCHAR(100))'))
        conexion.execute(text("INSERT INTO alertas VALUES (1, 'Tres fallas')"))
        conexion.commit()

        _ejecutar(conexion, revision.upgrade)
        inspector = inspect(conexion)
        assert TABLAS <= set(inspector.get_table_names())
        assert 'remision_id' in {c['name'] for c in inspector.get_columns('alertas')}
        assert 'ix_alertas_remision_id' in {i['name'] for i in inspector.get_indexes('alertas')}

        # Repetir el upgrade no falla: las tablas se crean solo si no existen.
        _ejecutar(conexion, revision.upgrade)

        _ejecutar(conexion, revision.downgrade)
        inspector = inspect(conexion)
        assert not TABLAS & set(inspector.get_table_names())
        assert 'remision_id' not in {c['name'] for c in inspector.get_columns('alertas')}
        assert conexion.execute(text('SELECT titulo FROM alertas')).scalar() == 'Tres fallas'
