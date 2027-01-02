"""Prueba de la migración z66horasvinculacion (esquema, idempotencia y rollback)."""

import importlib.util
import os
import unittest

from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUTA_MIGRACION = os.path.join(RAIZ, 'migrations', 'versions', 'z66_horas_vinculacion_instructores.py')


def _cargar_migracion():
    spec = importlib.util.spec_from_file_location('z66_horas_vinculacion', RUTA_MIGRACION)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def _script_directory():
    config = Config()
    config.set_main_option('script_location', os.path.join(RAIZ, 'migrations').replace('\\', '/'))
    return ScriptDirectory.from_config(config)


class MigracionZ66Test(unittest.TestCase):
    def test_head_unico_es_z66_sobre_z65(self):
        scripts = _script_directory()
        self.assertEqual(scripts.get_heads(), ['z73historicosmetas'])
        rev = scripts.get_revision('z66horasvinculacion')
        self.assertEqual(rev.down_revision, 'z65programaciontraslape')
        rev_z67 = scripts.get_revision('z67ambientescontrol')
        self.assertEqual(rev_z67.down_revision, 'z66horasvinculacion')
        rev_z68 = scripts.get_revision('z68fase0estabilizacion')
        self.assertEqual(rev_z68.down_revision, 'z67ambientescontrol')
        rev_z69 = scripts.get_revision('z69fase1acohesion')
        self.assertEqual(rev_z69.down_revision, 'z68fase0estabilizacion')
        rev_z70 = scripts.get_revision('z70fase1bcomiteriesgo')
        self.assertEqual(rev_z70.down_revision, 'z69fase1acohesion')
        rev_z71 = scripts.get_revision('z71fase3pedagogica')
        self.assertEqual(rev_z71.down_revision, 'z70fase1bcomiteriesgo')
        rev_z72 = scripts.get_revision('z72gobernanzacoord')
        self.assertEqual(rev_z72.down_revision, 'z71fase3pedagogica')
        rev_head = scripts.get_revision('z73historicosmetas')
        self.assertEqual(rev_head.down_revision, 'z72gobernanzacoord')

    def test_upgrade_idempotente_y_downgrade_conservan_datos(self):
        revision = _cargar_migracion()
        motor = create_engine('sqlite:///:memory:')
        conexion = motor.connect()
        try:
            conexion.execute(text(
                'CREATE TABLE instructores (id INTEGER PRIMARY KEY, nombre TEXT NOT NULL)'
            ))
            conexion.execute(text(
                'CREATE TABLE asignaciones_programacion (id INTEGER PRIMARY KEY, jornada TEXT NOT NULL)'
            ))
            conexion.execute(text("INSERT INTO instructores (id, nombre) VALUES (1, 'Ana')"))
            conexion.execute(text("INSERT INTO asignaciones_programacion (id, jornada) VALUES (1, 'manana')"))
            conexion.commit()

            contexto = MigrationContext.configure(conexion)
            with Operations.context(contexto):
                revision.upgrade()
                revision.upgrade()  # idempotente

            insp = inspect(conexion)
            cols_inst = {c['name'] for c in insp.get_columns('instructores')}
            cols_asig = {c['name'] for c in insp.get_columns('asignaciones_programacion')}
            self.assertTrue({
                'tipo_vinculacion', 'horas_objetivo', 'contrato_inicio', 'contrato_fin', 'observacion_horas',
            }.issubset(cols_inst))
            self.assertIn('horas_sesion', cols_asig)

            fila_inst = conexion.execute(text(
                'SELECT id, nombre, tipo_vinculacion, horas_objetivo FROM instructores WHERE id = 1'
            )).fetchone()
            self.assertEqual(fila_inst, (1, 'Ana', None, None))
            fila_asig = conexion.execute(text(
                'SELECT id, jornada, horas_sesion FROM asignaciones_programacion WHERE id = 1'
            )).fetchone()
            self.assertEqual(fila_asig, (1, 'manana', None))

            contexto = MigrationContext.configure(conexion)
            with Operations.context(contexto):
                revision.downgrade()

            insp = inspect(conexion)
            cols_inst_despues = {c['name'] for c in insp.get_columns('instructores')}
            cols_asig_despues = {c['name'] for c in insp.get_columns('asignaciones_programacion')}
            self.assertNotIn('tipo_vinculacion', cols_inst_despues)
            self.assertNotIn('horas_sesion', cols_asig_despues)
            self.assertEqual(
                conexion.execute(text('SELECT id, nombre FROM instructores')).fetchall(),
                [(1, 'Ana')],
            )
            self.assertEqual(
                conexion.execute(text('SELECT id, jornada FROM asignaciones_programacion')).fetchall(),
                [(1, 'manana')],
            )
        finally:
            conexion.close()
            motor.dispose()
