"""Pruebas de Fase 1B: Comité 360° (Acuerdo 002/2026), motor único de riesgo y autogestión de novedades."""

from __future__ import annotations

import importlib.util
import os
import unittest
from datetime import date

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect, text

from app import create_app, db
from app.models.alertas import Notificacion
from app.models.aprendiz import Aprendiz
from app.models.comite import ESTADO_DECIDIDA, ESTADO_RADICADA, RemisionComite
from app.models.ficha import Ficha
from app.models.instructor import Instructor
from app.models.novedades import NovedadAprendiz
from app.services.comite_acuerdo_002 import (
    registrar_quorum_y_descargos,
    registrar_recurso_reposicion,
    resumen_acuerdo_002,
    sumar_dias_habiles,
)
from app.services.debido_proceso import ReglaDebidoProceso
from app.services.novedades import ErrorNovedad
from app.services.novedades_aprendiz_portal import (
    listar_novedades_aprendiz,
    radicar_novedad_por_aprendiz,
)
from app.services.riesgo_unificado import evaluar_riesgo_aprendiz, evaluar_riesgo_dos_capas


class Fase1BComiteRiesgoNovedadesTest(unittest.TestCase):
    def setUp(self):
        self.app = create_app({
            'TESTING': True,
            'SQLALCHEMY_DATABASE_URI': 'sqlite:///:memory:',
            'SQLALCHEMY_ENGINE_OPTIONS': {},
            'WTF_CSRF_ENABLED': False,
            'RATELIMIT_ENABLED': False,
        })
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.create_all()
        self.client = self.app.test_client()

        self.coord = Instructor(nombre='Coord', correo='coord1b@sena.edu.co', rol='coordinacion', activo=True)
        self.coord.set_password('Clave123!')
        self.inst = Instructor(nombre='Profe', correo='profe1b@sena.edu.co', rol='colaborador', activo=True)
        self.inst.set_password('Clave123!')
        db.session.add_all([self.coord, self.inst])
        db.session.flush()

        self.ficha = Ficha(
            codigo='3300100', nombre_programa='Técnico en Sistemas',
            nivel_formacion='tecnico', modalidad='presencial',
            regimen_reglamento='acuerdo_002_2026',
            instructor_id=self.inst.id,
        )
        self.ficha_virtual = Ficha(
            codigo='3300200', nombre_programa='Virtual Marketing',
            nivel_formacion='tecnologo', modalidad='virtual',
            regimen_reglamento='acuerdo_009_2024',
            instructor_id=self.inst.id,
        )
        db.session.add_all([self.ficha, self.ficha_virtual])
        db.session.flush()

        self.aprendiz = Aprendiz(
            documento='1001234', tipo_documento='CC', nombre='Lucía', apellidos='Rojas',
            ficha_id=self.ficha.id, estado='EN_FORMACION',
        )
        self.aprendiz.set_pin('1234')
        db.session.add(self.aprendiz)
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def _login_coord(self):
        self.client.post('/logout')
        self.client.post('/login', data={'correo': 'coord1b@sena.edu.co', 'password': 'Clave123!'})

    def _sesion_aprendiz(self):
        with self.client.session_transaction() as sess:
            sess['aprendiz_ficha_id'] = self.ficha.id
            sess['aprendiz_documento'] = self.aprendiz.documento

    def test_motor_riesgo_dos_capas_multimodalidad(self):
        # Verde sin alertas
        verde = evaluar_riesgo_dos_capas(modalidad='presencial', pct_asistencia=95.0)
        self.assertEqual(verde['nivel'], 'verde')
        self.assertFalse(verde['tiene_causal_normativa'])

        # Amarillo solo por indicadores preventivos (no sancionatorio)
        amarillo = evaluar_riesgo_dos_capas(
            modalidad='presencial', pct_asistencia=70.0, tareas_incumplidas=2,
            planes_vencidos=1, llamados_recientes=1,
        )
        self.assertEqual(amarillo['nivel'], 'amarillo')
        self.assertFalse(amarillo['tiene_causal_normativa'])
        self.assertEqual(len(amarillo['alertas_preventivas']), 4)

        # Rojo presencial: 3 consecutivas / 5 acumuladas
        rojo_consec = evaluar_riesgo_aprendiz(
            self.aprendiz, self.ficha, {'consecutivas': 3, 'asistencia': 80.0},
        )
        self.assertEqual(rojo_consec['nivel'], 'rojo')
        self.assertEqual(rojo_consec['norma_corta'], 'Acuerdo 002/2026')
        self.assertEqual(rojo_consec['causales_normativas'][0]['codigo'], 'consecutivas_3')

        rojo_acum = evaluar_riesgo_dos_capas(modalidad='presencial', faltas_acumuladas=5)
        self.assertEqual(rojo_acum['causales_normativas'][0]['codigo'], 'acumuladas_5')

        # Rojo virtual: >= 20 días inactividad; 3 consecutivas presenciales no aplica
        no_virtual = evaluar_riesgo_aprendiz(self.aprendiz, self.ficha_virtual, {'consecutivas': 3})
        self.assertEqual(no_virtual['nivel'], 'verde')
        rojo_virt = evaluar_riesgo_aprendiz(
            self.aprendiz, self.ficha_virtual,
            {'dias_inactividad_virtual': 22, 'reintegro_vencido': True},
        )
        self.assertEqual(rojo_virt['nivel'], 'rojo')
        self.assertEqual(len(rojo_virt['causales_normativas']), 2)

    def test_comite_acuerdo_002_servicio_y_rutas(self):
        self.assertEqual(sumar_dias_habiles(date(2026, 11, 6), 2), date(2026, 11, 10))  # salta fin de semana
        rem = RemisionComite(
            ficha_id=self.ficha.id, aprendiz_id=self.aprendiz.id,
            creada_por=self.inst.id, estado=ESTADO_RADICADA, fecha_informe=date(2026, 11, 2),
        )
        db.session.add(rem)
        db.session.commit()

        # Sin fecha de decisión no admite recurso
        with self.assertRaises(ReglaDebidoProceso):
            registrar_recurso_reposicion(rem, date(2026, 11, 10), 'Motivo suficiente para recurrir')

        registrar_quorum_y_descargos(
            rem, quorum=True, representante='Sofía Rep', vocero='Mateo Vocero',
            descargos_texto='Presento descargos por incapacidad médica.', actor_id=self.coord.id,
        )
        info = resumen_acuerdo_002(rem, hoy=date(2026, 11, 10))
        self.assertTrue(info['quorum_verificado'])
        self.assertTrue(info['tiene_representante'])
        self.assertTrue(info['tiene_vocero'])
        self.assertTrue(info['tiene_descargos'])

        # Con decisión: valida plazo y longitud del recurso
        rem.estado = ESTADO_DECIDIDA
        rem.fecha_decision = date(2026, 11, 6)
        db.session.commit()
        with self.assertRaises(ReglaDebidoProceso):
            registrar_recurso_reposicion(rem, date(2026, 11, 20), 'Extemporáneo por fecha')
        with self.assertRaises(ReglaDebidoProceso):
            registrar_recurso_reposicion(rem, date(2026, 11, 9), 'corto')
        registrar_recurso_reposicion(
            rem, date(2026, 11, 10), 'Solicito revisión de soportes médicos.', actor_id=self.coord.id,
        )
        self.assertIsNotNone(rem.fecha_firmeza)

        # Rutas HTTP de coordinación
        self._login_coord()
        r_det = self.client.get(f'/coordinacion/comite/{rem.id}')
        self.assertEqual(r_det.status_code, 200)
        self.assertIn('Acuerdo 002/2026', r_det.get_data(as_text=True))

        r_q = self.client.post(f'/coordinacion/comite/{rem.id}/quorum-acuerdo', data={
            'acta_comite_quorum': '1', 'representante_aprendices': 'Sofía Rep',
            'vocero_aprendices': 'Mateo Vocero', 'descargos_texto': 'Actualizado',
        })
        self.assertEqual(r_q.status_code, 302)
        r_rec = self.client.post(f'/coordinacion/comite/{rem.id}/recurso', data={
            'fecha_recurso_reposicion': '2026-11-11',
            'recurso_reposicion_texto': 'Complemento de soportes médicos del caso.',
        })
        self.assertEqual(r_rec.status_code, 302)

    def test_autogestion_novedades_aprendiz_y_migracion_z70(self):
        # Validaciones de entrada
        for bad in (
            {'tipo': 'invalido', 'motivo': 'Motivo válido largo'},
            {'tipo': 'traslado', 'motivo': 'corto'},
            {'tipo': 'aplazamiento', 'motivo': 'Motivo válido largo'},
            {'tipo': 'traslado', 'motivo': 'Motivo válido largo', 'soporte_url': 'ftp://no'},
            {'tipo': 'traslado', 'motivo': 'Motivo válido largo', 'fecha_inicio': 'bad-date'},
        ):
            with self.assertRaises(ErrorNovedad):
                radicar_novedad_por_aprendiz(self.aprendiz, self.ficha, bad)

        nov = radicar_novedad_por_aprendiz(self.aprendiz, self.ficha, {
            'tipo': 'aplazamiento',
            'causa': 'calamidad',
            'fecha_inicio': '2026-11-10',
            'fecha_fin': '2026-12-10',
            'motivo': 'Calamidad doméstica debidamente soportada.',
            'soporte_url': 'https://drive.google.com/soporte',
        })
        self.assertTrue(nov.solicitada_por_aprendiz)
        self.assertEqual(len(listar_novedades_aprendiz(self.ficha.id, self.aprendiz.id)), 1)
        self.assertGreaterEqual(Notificacion.query.filter_by(destinatario_id=self.inst.id).count(), 1)

        # Ruta sin sesión redirige
        self.assertEqual(self.client.get(f'/aprendiz/{self.ficha.id}/novedades').status_code, 302)
        self._sesion_aprendiz()
        self.assertEqual(self.client.get(f'/aprendiz/{self.ficha.id}/novedades').status_code, 200)
        r_post = self.client.post(f'/aprendiz/{self.ficha.id}/novedades', data={
            'tipo': 'traslado', 'motivo': 'Cambio de ciudad por trabajo familiar.',
        })
        self.assertEqual(r_post.status_code, 302)
        self.assertEqual(NovedadAprendiz.query.filter_by(aprendiz_id=self.aprendiz.id).count(), 2)

        # Migración z70 idempotente + downgrade en SQLite en memoria
        ruta = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            'migrations', 'versions', 'z70_fase1b_comite_riesgo_novedades.py',
        )
        spec = importlib.util.spec_from_file_location('z70_fase1b_comite_riesgo_novedades', ruta)
        migracion = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(migracion)

        motor = create_engine('sqlite:///:memory:')
        with motor.begin() as con:
            con.execute(text('CREATE TABLE remisiones_comite (id INTEGER PRIMARY KEY, estado TEXT)'))
            con.execute(text('CREATE TABLE novedades_aprendiz (id INTEGER PRIMARY KEY, tipo TEXT)'))
            ctx = MigrationContext.configure(con)
            with Operations.context(ctx):
                migracion.upgrade()
                migracion.upgrade()
            insp = inspect(con)
            self.assertIn('acta_comite_quorum', {c['name'] for c in insp.get_columns('remisiones_comite')})
            self.assertIn('solicitada_por_aprendiz', {c['name'] for c in insp.get_columns('novedades_aprendiz')})
            with Operations.context(ctx):
                migracion.downgrade()
            insp2 = inspect(con)
            self.assertNotIn('acta_comite_quorum', {c['name'] for c in insp2.get_columns('remisiones_comite')})
            self.assertNotIn('solicitada_por_aprendiz', {c['name'] for c in insp2.get_columns('novedades_aprendiz')})
        motor.dispose()
