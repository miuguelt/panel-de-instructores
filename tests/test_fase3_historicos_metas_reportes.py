"""Pruebas de Fase 3: históricos automáticos, metas de centro, reportes ejecutivos y z73."""

from __future__ import annotations

import importlib.util
import io
import os
import unittest
from datetime import date, timedelta
from unittest.mock import patch

from alembic.migration import MigrationContext
from alembic.operations import Operations
from openpyxl import load_workbook
from sqlalchemy import create_engine, inspect, text

from app import create_app, db
from app.models.aprendiz import Aprendiz
from app.models.centro_analitica import InstantaneaCentro, MetaCentro
from app.models.equipo import EquipoEjecutor
from app.models.ficha import Ficha
from app.models.instructor import Instructor, VINCULACION_PLANTA
from app.services.centro_historicos import (
    capturar_instantanea_centro,
    consultar_tendencias_centro,
    evaluar_metas_centro,
    guardar_meta_centro,
)
from app.services.reporte_ejecutivo_centro import (
    construir_paquete_ejecutivo_xlsx,
    construir_reporte_ejecutivo_pdf,
    enviar_resumen_ejecutivo_semanal,
)
from app.services.worker_barridos import ejecutar_barrido_normativo_diario


class Fase3HistoricosMetasReportesTest(unittest.TestCase):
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

        self.eq = EquipoEjecutor(nombre='Sistemas', activo=True)
        db.session.add(self.eq)
        db.session.flush()

        self.admin = self._inst('Admin Centro', 'adm3@sena.edu.co', 'admin')
        self.inst = self._inst('Ana Doc', 'ana3@sena.edu.co', 'colaborador', self.eq.id, VINCULACION_PLANTA)
        self.ficha = Ficha(
            codigo='3600100', nombre_programa='ADSO', estrategia='regular',
            instructor_id=self.inst.id, equipo_id=self.eq.id,
            fecha_inicio=date(2026, 6, 1), fecha_fin=date(2027, 12, 31),
        )
        self.ficha2 = Ficha(
            codigo='3600200', nombre_programa='CampeSENA Agro', estrategia='campesena',
            instructor_id=self.inst.id, equipo_id=self.eq.id,
            fecha_inicio=date(2026, 6, 1), fecha_fin=date(2027, 12, 31),
        )
        db.session.add_all([self.ficha, self.ficha2])
        db.session.flush()
        db.session.add(Aprendiz(documento='4001', nombre='Uno', apellidos='Test', ficha_id=self.ficha.id, estado='EN_FORMACION'))
        db.session.add(Aprendiz(documento='4002', nombre='Dos', apellidos='Test', ficha_id=self.ficha2.id, estado='CERTIFICADO'))
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def _inst(self, nombre, correo, rol, eq_id=None, vinc=None):
        i = Instructor(nombre=nombre, correo=correo, rol=rol, equipo_id=eq_id, tipo_vinculacion=vinc, activo=True, perfil_completo=True)
        i.set_password('Clave123!')
        db.session.add(i)
        db.session.flush()
        return i

    def _entrar(self, usuario):
        with self.client.session_transaction() as sess:
            sess['_user_id'] = f'{usuario.id}:1'
            sess['_fresh'] = True

    def test_instantaneas_tendencias_y_metas(self):
        lunes = date(2027, 1, 4)
        lunes_sig = lunes + timedelta(days=7)
        r1 = capturar_instantanea_centro(hoy=lunes, periodicidad='semanal')
        self.assertGreaterEqual(r1['instantaneas'], 3)
        cnt1 = InstantaneaCentro.query.count()
        # Idempotente mismo día
        capturar_instantanea_centro(hoy=lunes, periodicidad='semanal')
        self.assertEqual(InstantaneaCentro.query.count(), cnt1)
        capturar_instantanea_centro(hoy=lunes_sig, periodicidad='semanal')

        trend = consultar_tendencias_centro()
        self.assertEqual(len(trend['registros']), 2)
        self.assertIsNotNone(trend['sparklines']['retencion'])

        with self.assertRaises(ValueError):
            guardar_meta_centro(2027, 'invalido', 90)
        with self.assertRaises(ValueError):
            guardar_meta_centro(2027, 'retencion', 150)

        m = guardar_meta_centro(2027, 'retencion', 90.0, actor_id=self.admin.id)
        self.assertIn('retención', m.etiqueta_indicador.lower())
        guardar_meta_centro(2027, 'retencion', 85.0, actor_id=self.admin.id)
        guardar_meta_centro(2027, 'avance_raps', 70.0, estrategia='campesena', actor_id=self.admin.id)
        guardar_meta_centro(2027, 'asistencia', 80.0, estrategia='campesena', actor_id=self.admin.id)
        guardar_meta_centro(2027, 'certificacion', 50.0, estrategia='campesena', actor_id=self.admin.id)
        guardar_meta_centro(2027, 'documental', 75.0, estrategia='campesena', actor_id=self.admin.id)
        self.assertEqual(MetaCentro.query.count(), 5)

        ev = evaluar_metas_centro(2027, hoy=lunes)
        self.assertEqual(len(ev), 5)

    def test_reportes_ejecutivos_worker_y_rutas(self):
        lunes_1 = date(2027, 2, 1)  # Lunes y día 1 del mes
        guardar_meta_centro(2027, 'retencion', 85.0, actor_id=self.admin.id)

        xlsx = construir_paquete_ejecutivo_xlsx(self.admin, hoy=lunes_1)
        wb = load_workbook(io.BytesIO(xlsx))
        self.assertEqual(len(wb.sheetnames), 5)

        pdf = construir_reporte_ejecutivo_pdf(self.admin, hoy=lunes_1)
        self.assertTrue(pdf.startswith(b'%PDF-'))

        with patch('app.services.reporte_ejecutivo_centro.encolar_correo', return_value=True) as mock_mail:
            self.assertEqual(enviar_resumen_ejecutivo_semanal(hoy=lunes_1), 1)
            self.assertEqual(enviar_resumen_ejecutivo_semanal(hoy=lunes_1), 0)
            self.assertEqual(mock_mail.call_count, 1)

        with patch('app.services.reporte_ejecutivo_centro.encolar_correo', return_value=True):
            res = ejecutar_barrido_normativo_diario(self.app, hoy=lunes_1)
            self.assertIn('semanal', res['instantaneas_centro'])
            self.assertIn('mensual', res['instantaneas_centro'])

        self._entrar(self.admin)
        resp_tab = self.client.get('/coordinacion/?tab=metas')
        self.assertEqual(resp_tab.status_code, 200)
        self.assertIn('Paquete ejecutivo y tendencias', resp_tab.get_data(as_text=True))
        self.assertEqual(self.client.get('/coordinacion/torre-control?tab=metas').status_code, 200)

        self.assertEqual(
            self.client.post('/coordinacion/metas', data={'vigencia': '2027', 'indicador': 'documental', 'valor_meta': '90'}).status_code,
            302,
        )
        self.assertEqual(self.client.post('/coordinacion/instantaneas/capturar').status_code, 302)
        self.assertEqual(self.client.get('/coordinacion/reporte-ejecutivo.xlsx').status_code, 200)
        self.assertEqual(self.client.get('/coordinacion/reporte-ejecutivo.pdf').status_code, 200)

    def test_migracion_z73_idempotente_y_downgrade(self):
        raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        ruta = os.path.join(raiz, 'migrations', 'versions', 'z73_historicos_y_metas_centro.py')
        spec = importlib.util.spec_from_file_location('z73_historicos_y_metas_centro', ruta)
        migracion = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(migracion)

        motor = create_engine('sqlite:///:memory:')
        with motor.begin() as conn:
            conn.execute(text('CREATE TABLE instructores (id INTEGER PRIMARY KEY)'))
            conn.execute(text('CREATE TABLE equipos_ejecutores (id INTEGER PRIMARY KEY)'))
            ctx = MigrationContext.configure(conn)
            with Operations.context(ctx):
                migracion.upgrade()
                migracion.upgrade()
            tablas = set(inspect(conn).get_table_names())
            self.assertTrue({'instantaneas_centro', 'metas_centro'}.issubset(tablas))
            with Operations.context(ctx):
                migracion.downgrade()
            tablas2 = set(inspect(conn).get_table_names())
            self.assertFalse({'instantaneas_centro', 'metas_centro'} & tablas2)
        motor.dispose()
