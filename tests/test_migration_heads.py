"""Comprueba la topología y el carácter no destructivo del merge Alembic."""

import importlib.util
import os
import unittest

from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, text


RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REVISION_MERGE = 'e025798e7b92'
REVISION_HEAD = 'z55ultimaconexion'
REVISION_ORDEN_FICHAS = 'z54ordenfichas'
REVISION_ACTAS_FICHA = 'z53actasficha'
REVISION_PROGRAMACION = 'z52programacionmensual'
REVISION_COMPETENCIAS_PROG = 's42competenciasprogramacion'
REVISION_EXPERIENCIA = 'r41experienciaaprendiz'
REVISION_PORTAFOLIO = 'p39portafolioaprendiz'
REVISION_DOCUMENTOS = 'o38persistirdocumentos'
REVISION_ACTIVO_APRENDICES = 'c8e3f2b1a950'
REVISION_TRABAJOS_GRUPALES = 'b7f2c1d9a640'
REVISION_INSIGNIAS_GRUPO = 'f016a2b9c421'
RAMA_GRUPOS = 'dfe8ae6bc6d3'
RAMA_RECUPERACION = 'n37passwordreset'


def _script_directory():
    config = Config()
    config.set_main_option(
        'script_location', os.path.join(RAIZ, 'migrations').replace('\\', '/')
    )
    return ScriptDirectory.from_config(config)


class MigrationHeadsTestCase(unittest.TestCase):
    def test_todas_las_ramas_terminan_en_un_solo_head(self):
        scripts = _script_directory()

        heads = scripts.get_heads()
        self.assertEqual(len(heads), 1)
        self.assertEqual(
            set(scripts.get_revision(REVISION_MERGE).down_revision),
            {RAMA_GRUPOS, RAMA_RECUPERACION},
        )
        self.assertEqual(
            scripts.get_revision(REVISION_INSIGNIAS_GRUPO).down_revision,
            REVISION_MERGE,
        )
        self.assertEqual(
            scripts.get_revision(REVISION_TRABAJOS_GRUPALES).down_revision,
            REVISION_INSIGNIAS_GRUPO,
        )
        self.assertEqual(
            scripts.get_revision(REVISION_HEAD).down_revision,
            REVISION_ORDEN_FICHAS,
        )
        self.assertEqual(
            scripts.get_revision(REVISION_ORDEN_FICHAS).down_revision,
            REVISION_ACTAS_FICHA,
        )
        self.assertEqual(
            scripts.get_revision(REVISION_ACTAS_FICHA).down_revision,
            REVISION_PROGRAMACION,
        )
        self.assertEqual(
            scripts.get_revision(REVISION_PROGRAMACION).down_revision,
            'z51fichaequipo',
        )
        self.assertEqual(
            scripts.get_revision('z51fichaequipo').down_revision,
            'z50coordinacionequipos',
        )
        self.assertEqual(
            scripts.get_revision('y49auditoriasena').down_revision,
            'x48novedadesproductiva',
        )
        self.assertEqual(
            scripts.get_revision('x48novedadesproductiva').down_revision,
            'w47llamadosatencion',
        )
        self.assertEqual(
            scripts.get_revision('w47llamadosatencion').down_revision,
            'v46cambiopassword',
        )
        self.assertEqual(
            scripts.get_revision('v46cambiopassword').down_revision,
            'u45avisospush',
        )
        self.assertEqual(
            scripts.get_revision('u45avisospush').down_revision,
            'u44cargasreanudables',
        )
        self.assertEqual(
            scripts.get_revision('u44cargasreanudables').down_revision,
            't43optimizacionmodelos',
        )
        self.assertEqual(
            scripts.get_revision('t43optimizacionmodelos').down_revision,
            REVISION_COMPETENCIAS_PROG,
        )
        self.assertEqual(
            scripts.get_revision(REVISION_COMPETENCIAS_PROG).down_revision,
            REVISION_EXPERIENCIA,
        )
        self.assertEqual(
            scripts.get_revision(REVISION_EXPERIENCIA).down_revision,
            'q40personalizacionaprendiz',
        )
        self.assertEqual(
            scripts.get_revision('q40personalizacionaprendiz').down_revision,
            REVISION_PORTAFOLIO,
        )
        self.assertEqual(
            scripts.get_revision(REVISION_PORTAFOLIO).down_revision,
            REVISION_DOCUMENTOS,
        )
        self.assertEqual(
            scripts.get_revision(REVISION_DOCUMENTOS).down_revision,
            REVISION_ACTIVO_APRENDICES,
        )

    def test_merge_no_modifica_ni_el_esquema_ni_los_datos_existentes(self):
        ruta = os.path.join(
            RAIZ,
            'migrations',
            'versions',
            f'{REVISION_MERGE}_unificar_ramas_de_migracion.py',
        )
        spec = importlib.util.spec_from_file_location('revision_merge', ruta)
        revision = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(revision)

        motor = create_engine('sqlite:///:memory:')
        conexion = motor.connect()
        try:
            conexion.execute(text(
                'CREATE TABLE registro_existente (id INTEGER PRIMARY KEY, valor TEXT)'
            ))
            conexion.execute(
                text('INSERT INTO registro_existente (id, valor) VALUES (1, :valor)'),
                {'valor': 'dato que debe conservarse'},
            )
            conexion.commit()
            esquema_antes = conexion.execute(text(
                "SELECT sql FROM sqlite_master WHERE type = 'table' "
                "AND name = 'registro_existente'"
            )).fetchone()

            contexto = MigrationContext.configure(conexion)
            with Operations.context(contexto):
                revision.upgrade()
                revision.downgrade()

            esquema_despues = conexion.execute(text(
                "SELECT sql FROM sqlite_master WHERE type = 'table' "
                "AND name = 'registro_existente'"
            )).fetchone()
            datos = conexion.execute(text(
                'SELECT id, valor FROM registro_existente'
            )).fetchall()

            self.assertEqual(esquema_despues, esquema_antes)
            self.assertEqual(datos, [(1, 'dato que debe conservarse')])
        finally:
            conexion.close()
            motor.dispose()

    def test_head_unico_z68_y_migracion_idempotente(self):
        from sqlalchemy import inspect

        scripts = _script_directory()
        self.assertEqual(scripts.get_heads(), ['z73historicosmetas'])
        self.assertEqual(
            scripts.get_revision('z68fase0estabilizacion').down_revision,
            'z67ambientescontrol',
        )
        self.assertEqual(
            scripts.get_revision('z69fase1acohesion').down_revision,
            'z68fase0estabilizacion',
        )
        self.assertEqual(
            scripts.get_revision('z70fase1bcomiteriesgo').down_revision,
            'z69fase1acohesion',
        )
        self.assertEqual(
            scripts.get_revision('z71fase3pedagogica').down_revision,
            'z70fase1bcomiteriesgo',
        )
        self.assertEqual(
            scripts.get_revision('z72gobernanzacoord').down_revision,
            'z71fase3pedagogica',
        )
        self.assertEqual(
            scripts.get_revision('z73historicosmetas').down_revision,
            'z72gobernanzacoord',
        )

        ruta = os.path.join(
            RAIZ,
            'migrations',
            'versions',
            'z68_fase0_estabilizacion_y_seguridad.py',
        )
        spec = importlib.util.spec_from_file_location('z68_fase0_estabilizacion_y_seguridad', ruta)
        migracion = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(migracion)

        motor = create_engine('sqlite:///:memory:')
        with motor.begin() as conexion:
            conexion.execute(text(
                'CREATE TABLE fichas (id INTEGER PRIMARY KEY, nombre_programa VARCHAR(200))'
            ))
            conexion.execute(text(
                'CREATE TABLE aprendices (id INTEGER PRIMARY KEY, documento VARCHAR(30))'
            ))
            conexion.execute(text(
                'CREATE TABLE sesiones_asistencia ('
                'id INTEGER PRIMARY KEY, ficha_id INTEGER, corte_id INTEGER, '
                'fecha DATE, jornada VARCHAR(20), '
                'CONSTRAINT uq_sesion_corte_fecha UNIQUE (corte_id, fecha))'
            ))
            contexto = MigrationContext.configure(conexion)
            with Operations.context(contexto):
                migracion.upgrade()
                migracion.upgrade()
            cols_f = {c['name'] for c in inspect(conexion).get_columns('fichas')}
            cols_a = {c['name'] for c in inspect(conexion).get_columns('aprendices')}
            ucs_s = {u['name'] for u in inspect(conexion).get_unique_constraints('sesiones_asistencia')}
            self.assertTrue({'nivel_formacion', 'modalidad', 'estrategia', 'regimen_reglamento'}.issubset(cols_f))
            self.assertTrue({'pin_hash', 'acepto_habeas_data_en', 'acudiente_nombre'}.issubset(cols_a))
            self.assertIn('uq_sesion_ficha_corte_fecha_jornada', ucs_s)
            self.assertNotIn('uq_sesion_corte_fecha', ucs_s)
            with Operations.context(contexto):
                migracion.downgrade()
            cols_f2 = {c['name'] for c in inspect(conexion).get_columns('fichas')}
            cols_a2 = {c['name'] for c in inspect(conexion).get_columns('aprendices')}
            self.assertNotIn('nivel_formacion', cols_f2)
            self.assertNotIn('pin_hash', cols_a2)
        motor.dispose()

    def test_migracion_z69_idempotente_y_downgrade(self):
        from sqlalchemy import inspect

        ruta = os.path.join(
            RAIZ, 'migrations', 'versions', 'z69_fase1a_cohesion_operativa.py',
        )
        spec = importlib.util.spec_from_file_location('z69_fase1a_cohesion_operativa', ruta)
        migracion = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(migracion)

        motor = create_engine('sqlite:///:memory:')
        with motor.begin() as conexion:
            conexion.execute(text('CREATE TABLE instructores (id INTEGER PRIMARY KEY, nombre TEXT)'))
            conexion.execute(text('CREATE TABLE asignaciones_programacion (id INTEGER PRIMARY KEY, jornada TEXT)'))
            conexion.execute(text('CREATE TABLE fichas_competencias_programacion (id INTEGER PRIMARY KEY, competencia TEXT)'))
            contexto = MigrationContext.configure(conexion)
            with Operations.context(contexto):
                migracion.upgrade()
                migracion.upgrade()
            insp = inspect(conexion)
            self.assertIn('actividades_complementarias_instructor', insp.get_table_names())
            cols_asig = {c['name'] for c in insp.get_columns('asignaciones_programacion')}
            cols_comp = {c['name'] for c in insp.get_columns('fichas_competencias_programacion')}
            self.assertTrue({'excepcion_horas', 'motivo_excepcion_horas', 'excepcion_autorizada_por_id'}.issubset(cols_asig))
            self.assertIn('origen_programacion', cols_comp)
            with Operations.context(contexto):
                migracion.downgrade()
            insp2 = inspect(conexion)
            self.assertNotIn('actividades_complementarias_instructor', insp2.get_table_names())
            self.assertNotIn('excepcion_horas', {c['name'] for c in insp2.get_columns('asignaciones_programacion')})
            self.assertNotIn('origen_programacion', {c['name'] for c in insp2.get_columns('fichas_competencias_programacion')})
        motor.dispose()


if __name__ == '__main__':
    unittest.main()
