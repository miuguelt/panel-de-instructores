"""Migración z52: competencia opcional, apoyo transversal e índices compuestos."""

import importlib.util
import os
import unittest

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect, text

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUTA_Z52 = os.path.join(RAIZ, 'migrations', 'versions', 'z52_programacion_mensual_perspectivas.py')


def _cargar_z52():
    spec = importlib.util.spec_from_file_location('revision_z52', RUTA_Z52)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


class MigracionZ52ProgramacionTest(unittest.TestCase):
    def test_upgrade_y_downgrade_conservan_datos_y_rellenan_nulos(self):
        revision = _cargar_z52()
        self.assertEqual(revision.revision, 'z52programacionmensual')
        self.assertEqual(revision.down_revision, 'z51fichaequipo')

        motor = create_engine('sqlite:///:memory:')
        conexion = motor.connect()
        try:
            conexion.execute(text('CREATE TABLE instructores (id INTEGER PRIMARY KEY)'))
            conexion.execute(text('CREATE TABLE fichas (id INTEGER PRIMARY KEY)'))
            conexion.execute(text(
                'CREATE TABLE asignaciones_programacion ('
                'id INTEGER PRIMARY KEY, '
                'instructor_id INTEGER NOT NULL REFERENCES instructores(id), '
                'ficha_id INTEGER NOT NULL REFERENCES fichas(id), '
                'competencia VARCHAR(300) NOT NULL, '
                'fecha_inicio DATE NOT NULL, '
                'fecha_fin DATE NOT NULL, '
                'dias_semana INTEGER NOT NULL DEFAULT 31, '
                "jornada VARCHAR(10) NOT NULL DEFAULT 'manana', "
                'observacion VARCHAR(300), '
                'creado_por_id INTEGER REFERENCES instructores(id), '
                'creado_en DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, '
                'actualizado_en DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP)'
            ))
            conexion.execute(text('CREATE INDEX ix_asignaciones_programacion_instructor_id ON asignaciones_programacion (instructor_id)'))
            conexion.execute(text('INSERT INTO instructores VALUES (1), (2)'))
            conexion.execute(text('INSERT INTO fichas VALUES (10)'))
            conexion.execute(text(
                "INSERT INTO asignaciones_programacion "
                "(id, instructor_id, ficha_id, competencia, fecha_inicio, fecha_fin, dias_semana, jornada) "
                "VALUES (1, 1, 10, 'Arquitectura de software', '2026-11-17', '2026-11-20', 31, 'manana')"
            ))
            conexion.commit()

            with Operations.context(MigrationContext.configure(conexion)):
                revision.upgrade()

            inspector = inspect(conexion)
            columnas = {c['name']: c for c in inspector.get_columns('asignaciones_programacion')}
            self.assertTrue(columnas['competencia']['nullable'])
            self.assertIn('es_apoyo_transversal', columnas)
            self.assertFalse(columnas['es_apoyo_transversal']['nullable'])

            indices = {ix['name']: ix['column_names'] for ix in inspector.get_indexes('asignaciones_programacion')}
            self.assertEqual(
                indices['ix_asig_inst_jornada_fechas'],
                ['instructor_id', 'jornada', 'fecha_inicio', 'fecha_fin'],
            )
            self.assertEqual(
                indices['ix_asig_ficha_fechas'],
                ['ficha_id', 'fecha_inicio', 'fecha_fin'],
            )

            # Inserta asignaciones sin competencia (apoyo transversal y formación en ficha).
            conexion.execute(text(
                "INSERT INTO asignaciones_programacion "
                "(id, instructor_id, ficha_id, competencia, es_apoyo_transversal, fecha_inicio, fecha_fin, dias_semana, jornada) "
                "VALUES "
                "(2, 2, 10, NULL, 1, '2026-11-17', '2026-11-20', 31, 'tarde'), "
                "(3, 1, 10, NULL, 0, '2026-11-23', '2026-11-27', 31, 'noche'), "
                "(4, 1, 10, '   ', 0, '2026-11-30', '2026-12-04', 31, 'manana')"
            ))
            conexion.commit()

            with Operations.context(MigrationContext.configure(conexion)):
                revision.downgrade()

            inspector_down = inspect(conexion)
            columnas_down = {c['name']: c for c in inspector_down.get_columns('asignaciones_programacion')}
            self.assertFalse(columnas_down['competencia']['nullable'])
            self.assertNotIn('es_apoyo_transversal', columnas_down)
            indices_down = {ix['name'] for ix in inspector_down.get_indexes('asignaciones_programacion')}
            self.assertNotIn('ix_asig_inst_jornada_fechas', indices_down)
            self.assertNotIn('ix_asig_ficha_fechas', indices_down)
            self.assertIn('ix_asignaciones_programacion_instructor_id', indices_down)

            filas = conexion.execute(text(
                'SELECT id, competencia FROM asignaciones_programacion ORDER BY id'
            )).fetchall()
            self.assertEqual(filas, [
                (1, 'Arquitectura de software'),
                (2, 'Apoyo transversal'),
                (3, 'Formación en ficha'),
                (4, 'Formación en ficha'),
            ])
        finally:
            conexion.close()
            motor.dispose()


if __name__ == '__main__':
    unittest.main()
