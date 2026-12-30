"""Pruebas de upgrade y downgrade de la migración z65 (permitir_traslape_ficha)."""

import importlib.util
from pathlib import Path
import sqlite3
import unittest

from alembic.migration import MigrationContext
from alembic.operations import Operations
import sqlalchemy as sa


def _cargar_migracion():
    ruta = Path(__file__).resolve().parents[1] / 'migrations' / 'versions' / 'z65_programacion_traslape_ficha.py'
    spec = importlib.util.spec_from_file_location('z65_programacion_traslape_ficha', ruta)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


class MigracionZ65ProgramacionTest(unittest.TestCase):
    def test_upgrade_y_downgrade_idempotentes_conservan_datos(self):
        modulo = _cargar_migracion()
        engine = sa.create_engine('sqlite:///:memory:')
        with engine.begin() as conn:
            conn.execute(sa.text(
                'CREATE TABLE asignaciones_programacion ('
                'id INTEGER PRIMARY KEY, instructor_id INTEGER NOT NULL, ficha_id INTEGER NOT NULL)'
            ))
            conn.execute(sa.text(
                'INSERT INTO asignaciones_programacion (id, instructor_id, ficha_id) VALUES (1, 10, 20)'
            ))
            op_orig = modulo.modulo_op if hasattr(modulo, 'modulo_op') else None
            _ = op_orig
            ctx = MigrationContext.configure(conn)
            modulo.op = Operations(ctx)

            modulo.upgrade()
            cols = {c['name'] for c in sa.inspect(conn).get_columns('asignaciones_programacion')}
            self.assertIn('permitir_traslape_ficha', cols)
            fila = conn.execute(sa.text('SELECT id, permitir_traslape_ficha FROM asignaciones_programacion')).fetchone()
            self.assertEqual((fila[0], bool(fila[1])), (1, False))

            # Idempotente en segunda ejecución.
            modulo.upgrade()
            self.assertIn('permitir_traslape_ficha', {c['name'] for c in sa.inspect(conn).get_columns('asignaciones_programacion')})

            modulo.downgrade()
            cols_despues = {c['name'] for c in sa.inspect(conn).get_columns('asignaciones_programacion')}
            self.assertNotIn('permitir_traslape_ficha', cols_despues)
            self.assertEqual(conn.execute(sa.text('SELECT COUNT(*) FROM asignaciones_programacion')).scalar(), 1)

            # Downgrade idempotente.
            modulo.downgrade()
        engine.dispose()
        self.assertIsNotNone(sqlite3)
