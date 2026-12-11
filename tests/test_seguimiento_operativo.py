"""Pruebas operativas del módulo Seguimiento: migración, contadores, Casos, Planes, Novedades y Observador."""

import importlib.util
import os
import secrets
import tempfile
import unittest
from datetime import date, datetime, timedelta
from io import BytesIO
from unittest.mock import patch

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect, text

from app import create_app, db
from app.models import (
    Alerta,
    Aprendiz,
    Ficha,
    Instructor,
    LlamadoAtencion,
    NotaObservador,
    Notificacion,
    PlanMejoramiento,
)
from app.models.novedades import EtapaProductiva, NovedadAprendiz, SeguimientoProductiva
from app.services.alertas import actualizar_alertas_ficha, vencer_planes_pendientes
from app.services.debido_proceso import registrar_llamado, validar_plan
from app.services.seguimiento_casos import (
    abrir_caso_manual,
    cerrar_alerta_con_decision,
    plazos_estado_comite,
    radicar_informe_comite,
    reabrir_alerta,
    ruta_debido_proceso,
)
from app.services.seguimiento_contadores import contadores_seguimiento

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class SeguimientoOperativoTest(unittest.TestCase):
    def setUp(self):
        self.upload_dir = tempfile.mkdtemp(prefix='seg_uploads_')
        self.app = create_app({
            'TESTING': True,
            'SQLALCHEMY_DATABASE_URI': 'sqlite:///:memory:',
            'SQLALCHEMY_ENGINE_OPTIONS': {},
            'WTF_CSRF_ENABLED': False,
            'RATELIMIT_ENABLED': False,
            'SECRET_KEY': secrets.token_hex(16),
            'UPLOAD_FOLDER': self.upload_dir,
        })
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.create_all()

        self.instructor = Instructor(nombre='Instructor SENA', correo='seg-op@example.com')
        self.instructor.set_password(secrets.token_urlsafe(16))
        db.session.add(self.instructor)
        db.session.flush()

        self.ficha = Ficha(
            codigo='282828',
            nombre_programa='Análisis y Desarrollo de Software',
            instructor_id=self.instructor.id,
        )
        db.session.add(self.ficha)
        db.session.flush()

        self.aprendiz_1 = Aprendiz(
            documento='1001', nombre='Camila', apellidos='Gómez', ficha_id=self.ficha.id
        )
        self.aprendiz_2 = Aprendiz(
            documento='1002', nombre='Mateo', apellidos='Rojas', ficha_id=self.ficha.id
        )
        db.session.add_all([self.aprendiz_1, self.aprendiz_2])
        db.session.commit()

        self.cliente = self.app.test_client()
        with self.cliente.session_transaction() as sesion:
            sesion['_user_id'] = str(self.instructor.id)
            sesion['_fresh'] = True

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def test_migracion_z57_upgrade_downgrade_idempotente(self):
        ruta = os.path.join(RAIZ, 'migrations', 'versions', 'z57_seguimiento_operativo.py')
        spec = importlib.util.spec_from_file_location('z57_seg', ruta)
        modulo = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(modulo)

        motor = create_engine('sqlite:///:memory:')
        conn = motor.connect()
        try:
            conn.execute(text('CREATE TABLE alertas (id INTEGER PRIMARY KEY, estado TEXT)'))
            conn.execute(text('CREATE TABLE planes_mejoramiento (id INTEGER PRIMARY KEY, estado TEXT)'))
            conn.commit()
            ctx = MigrationContext.configure(conn)
            with Operations.context(ctx):
                modulo.upgrade()
                modulo.upgrade()
            cols_alertas = {c['name'] for c in inspect(conn).get_columns('alertas')}
            cols_planes = {c['name'] for c in inspect(conn).get_columns('planes_mejoramiento')}
            self.assertIn('origen_manual', cols_alertas)
            self.assertIn('fecha_informe_comite', cols_alertas)
            self.assertIn('decision_comite', cols_alertas)
            self.assertIn('devuelto_en', cols_planes)
            self.assertIn('anulado_en', cols_planes)
            with Operations.context(ctx):
                modulo.downgrade()
            cols_alertas_despues = {c['name'] for c in inspect(conn).get_columns('alertas')}
            self.assertNotIn('origen_manual', cols_alertas_despues)
        finally:
            conn.close()
            motor.dispose()

    def test_contadores_y_badges_en_pestanas(self):
        self.assertEqual(
            contadores_seguimiento(self.ficha.id),
            {'casos': 0, 'planes': 0, 'novedades': 0, 'observador': 0, 'comite': 0},
        )
        abrir_caso_manual(
            self.ficha, self.aprendiz_1, 'academica', 'amarilla',
            'Seguimiento de entregas', 'Faltan dos evidencias clave.', self.instructor.id,
        )
        db.session.add(PlanMejoramiento(
            aprendiz_id=self.aprendiz_1.id, ficha_id=self.ficha.id,
            actividades='Entregar taller', estado='pendiente', creado_por=self.instructor.id,
        ))
        db.session.add(NovedadAprendiz(
            aprendiz_id=self.aprendiz_2.id, ficha_id=self.ficha.id,
            tipo='traslado', estado='solicitada', fecha_solicitud=date.today(),
        ))
        db.session.add(NotaObservador(
            aprendiz_id=self.aprendiz_1.id, ficha_id=self.ficha.id,
            instructor_id=self.instructor.id, tipo='negativa',
            categoria='puntualidad', descripcion='Llegó 30 min tarde.', fecha=date.today(),
        ))
        db.session.commit()

        self.assertEqual(
            contadores_seguimiento(self.ficha.id),
            {'casos': 1, 'planes': 1, 'novedades': 1, 'observador': 1, 'comite': 0},
        )
        with patch('app.routes.seguimiento.actualizar_alertas_ficha', create=True):
            html = self.cliente.get(
                f'/instructor/fichas/{self.ficha.id}/casos-seguimiento'
            ).get_data(as_text=True)
        self.assertIn('seguimiento-pestana-badge', html)

    def test_casos_manual_comite_plazos_cierre_y_reapertura(self):
        resp = self.cliente.post(
            f'/instructor/fichas/{self.ficha.id}/casos/manual',
            data={
                'aprendiz_id': self.aprendiz_1.id,
                'tipo': 'academica',
                'nivel': 'roja',
                'titulo': 'Incumplimiento reiterado de talleres',
                'motivo': 'No entregó los entregables acordados en la semana.',
            },
            follow_redirects=False,
        )
        self.assertEqual(resp.status_code, 302)
        self.assertIn(f'#caso-{self.aprendiz_1.id}', resp.location)

        alerta = Alerta.query.filter_by(ficha_id=self.ficha.id, aprendiz_id=self.aprendiz_1.id).one()
        self.assertTrue(alerta.origen_manual)

        # La revisión automática NO debe cerrar un caso abierto manualmente.
        actualizar_alertas_ficha(self.ficha.id)
        db.session.refresh(alerta)
        self.assertEqual(alerta.estado, 'activa')

        # Ruta del debido proceso avanza según llamados y planes.
        ruta_0 = ruta_debido_proceso([alerta], [], [])
        self.assertEqual(ruta_0['pasos'][0]['estado'], 'completado')
        registrar_llamado(
            self.aprendiz_1, self.ficha, 'academico', 'Primer llamado',
            instructor_id=self.instructor.id, fase='analisis',
        )
        llamados = LlamadoAtencion.query.filter_by(aprendiz_id=self.aprendiz_1.id).all()
        ruta_1 = ruta_debido_proceso([alerta], llamados, [])
        self.assertIn('2.º llamado', ruta_1['siguiente_paso'])

        # Escalar, radicar informe Art. 51, cerrar con acta y decisión, consultar cerrados y reabrir.
        self.cliente.post(f'/instructor/fichas/{self.ficha.id}/alertas/{alerta.id}/escalar')
        fecha_inf = date.today() - timedelta(days=2)
        resp_plazos = self.cliente.post(
            f'/instructor/fichas/{self.ficha.id}/alertas/{alerta.id}/comite-plazos',
            data={'fecha_informe_comite': fecha_inf.isoformat(), 'observaciones': 'Radicado en coordinación.'},
        )
        self.assertEqual(resp_plazos.status_code, 302)
        db.session.refresh(alerta)
        info_plazos = plazos_estado_comite(alerta, hoy=date.today())
        self.assertIsNotNone(info_plazos)
        self.assertEqual(info_plazos['fecha_informe'], fecha_inf)

        resp_cierre = self.cliente.post(
            f'/instructor/fichas/{self.ficha.id}/alertas/{alerta.id}/resolver',
            data={'acta_comite': 'ACTA-024-2026', 'decision_comite': 'condicionamiento'},
        )
        self.assertEqual(resp_cierre.status_code, 302)
        db.session.refresh(alerta)
        self.assertEqual(alerta.estado, 'resuelta')
        self.assertEqual(alerta.acta_comite, 'ACTA-024-2026')
        self.assertEqual(alerta.decision_comite, 'condicionamiento')

        html_cerrados = self.cliente.get(
            f'/instructor/fichas/{self.ficha.id}/casos-seguimiento?vista=cerrados'
        ).get_data(as_text=True)
        self.assertIn('ACTA-024-2026', html_cerrados)
        self.assertIn('Condicionamiento de matrícula', html_cerrados)

        resp_reabrir = self.cliente.post(
            f'/instructor/fichas/{self.ficha.id}/alertas/{alerta.id}/reabrir',
            data={'motivo': 'Nuevas evidencias adjuntadas por el aprendiz.'},
        )
        self.assertEqual(resp_reabrir.status_code, 302)
        db.session.refresh(alerta)
        self.assertEqual(alerta.estado, 'activa')
        self.assertIsNotNone(alerta.reabierta_en)

        # La revisión automática tampoco debe cerrar un caso reabierto.
        actualizar_alertas_ficha(self.ficha.id)
        db.session.refresh(alerta)
        self.assertEqual(alerta.estado, 'activa')

    def test_planes_devolver_reenvio_editar_anular_comite_y_pdf(self):
        plan = PlanMejoramiento(
            aprendiz_id=self.aprendiz_1.id,
            ficha_id=self.ficha.id,
            actividades='Presentar diagrama de clases corregido.',
            fecha_creacion=datetime.utcnow() - timedelta(days=2),
            fecha_limite=datetime.utcnow() + timedelta(days=10),
            fase='analisis',
            estado='pendiente',
            evidencia_url='planes_mejoramiento/ficha/demo.pdf',
            evidencia_enviada_en=datetime.utcnow() - timedelta(hours=4),
            creado_por=self.instructor.id,
        )
        db.session.add(plan)
        db.session.commit()

        # 1. Devolver evidencia con observaciones -> requiere_ajustes
        resp_dev = self.cliente.post(
            f'/instructor/fichas/{self.ficha.id}/planes/{plan.id}/devolver',
            data={'observaciones_instructor': 'Faltan las relaciones de herencia.'},
        )
        self.assertEqual(resp_dev.status_code, 302)
        db.session.refresh(plan)
        self.assertEqual(plan.estado, 'requiere_ajustes')
        self.assertIsNotNone(plan.devuelto_en)

        # 2. Aprendiz reenvía evidencia -> vuelve a pendiente
        with self.cliente.session_transaction() as sesion:
            sesion['aprendiz_documento'] = self.aprendiz_1.documento
            sesion['aprendiz_ficha_id'] = self.ficha.id
        resp_subir = self.cliente.post(
            f'/aprendiz/{self.ficha.id}/subir-evidencia-plan/{plan.id}',
            data={
                'archivo_evidencia_plan': (BytesIO(b'%PDF-1.4\n evidencia corregida\n%%EOF'), 'correccion.pdf'),
                'observaciones_aprendiz': 'Corregido con herencia.',
            },
            content_type='multipart/form-data',
        )
        self.assertEqual(resp_subir.status_code, 302)
        db.session.refresh(plan)
        self.assertEqual(plan.estado, 'pendiente')

        # 3. Editar plan respetando máximo 20 días desde creación
        nueva_fecha = (plan.fecha_creacion + timedelta(days=15)).date().isoformat()
        resp_edit = self.cliente.post(
            f'/instructor/fichas/{self.ficha.id}/planes/{plan.id}/editar',
            data={
                'actividades': 'Presentar diagrama de clases y secuencia.',
                'fecha_limite': nueva_fecha,
                'fase': 'planeacion',
            },
        )
        self.assertEqual(resp_edit.status_code, 302)
        db.session.refresh(plan)
        self.assertEqual(plan.fase, 'planeacion')
        self.assertIn('secuencia', plan.actividades)

        # 4. Constancia PDF
        resp_pdf = self.cliente.get(
            f'/instructor/fichas/{self.ficha.id}/planes/{plan.id}/constancia.pdf'
        )
        self.assertEqual(resp_pdf.status_code, 200)
        self.assertEqual(resp_pdf.mimetype, 'application/pdf')
        self.assertTrue(resp_pdf.data.startswith(b'%PDF'))

        # 5. Anular plan deja fuera del tope en validar_plan
        resp_anular = self.cliente.post(
            f'/instructor/fichas/{self.ficha.id}/planes/{plan.id}/anular',
            data={'motivo': 'Registrado por error en fase incorrecta.'},
        )
        self.assertEqual(resp_anular.status_code, 302)
        db.session.refresh(plan)
        self.assertEqual(plan.estado, 'anulado')
        _err, advertencias = validar_plan(
            self.aprendiz_1.id, self.ficha, date.today(), date.today() + timedelta(days=10), fase='planeacion'
        )
        self.assertFalse(any('Ya hay' in adv for adv in advertencias))

        # 6. Plan en requiere_ajustes vencido pasa a vencido y puede remitirse a comité
        plan_vencido = PlanMejoramiento(
            aprendiz_id=self.aprendiz_2.id,
            ficha_id=self.ficha.id,
            actividades='Sustentar módulo API.',
            fecha_creacion=datetime.utcnow() - timedelta(days=10),
            fecha_limite=datetime.utcnow() - timedelta(days=1),
            estado='requiere_ajustes',
            devuelto_en=datetime.utcnow() - timedelta(days=2),
            evidencia_enviada_en=datetime.utcnow() - timedelta(days=3),
            creado_por=self.instructor.id,
        )
        db.session.add(plan_vencido)
        db.session.commit()
        self.assertEqual(vencer_planes_pendientes(ficha_id=self.ficha.id), 1)
        db.session.refresh(plan_vencido)
        self.assertEqual(plan_vencido.estado, 'vencido')

        resp_remitir = self.cliente.post(
            f'/instructor/fichas/{self.ficha.id}/planes/{plan_vencido.id}/remitir-comite'
        )
        self.assertEqual(resp_remitir.status_code, 302)
        alerta_comite = Alerta.query.filter_by(
            ficha_id=self.ficha.id, aprendiz_id=self.aprendiz_2.id, estado='escalada_comite'
        ).first()
        self.assertIsNotNone(alerta_comite)

    def test_novedades_kpis_y_momentos(self):
        etapa = EtapaProductiva(
            aprendiz_id=self.aprendiz_1.id,
            ficha_id=self.ficha.id,
            alternativa='contrato_aprendizaje',
            empresa='Tech Vélez SAS',
            planeacion_avalada=False,
        )
        db.session.add(etapa)
        db.session.flush()
        db.session.add(SeguimientoProductiva(
            etapa_id=etapa.id, momento='concertacion', fecha=date.today()
        ))
        db.session.commit()

        html = self.cliente.get(
            f'/instructor/fichas/{self.ficha.id}/novedades-productiva'
        ).get_data(as_text=True)
        self.assertIn('Con etapa registrada', html)
        self.assertIn('Tech Vélez SAS', html)
        self.assertIn('(1/3)', html)

    def test_observador_registro_multiple_y_puente(self):
        resp = self.cliente.post(
            f'/instructor/fichas/{self.ficha.id}/observador',
            data={
                'modo_registro': 'multiple',
                'aprendiz_ids': [str(self.aprendiz_1.id), str(self.aprendiz_2.id)],
                'tipo': 'negativa',
                'categoria': 'puntualidad',
                'descripcion': 'Ingreso tardío al ambiente sin justificación.',
                'fecha': date.today().isoformat(),
            },
        )
        self.assertEqual(resp.status_code, 302)
        notas = NotaObservador.query.filter_by(ficha_id=self.ficha.id).all()
        self.assertEqual(len(notas), 2)
        notifs = Notificacion.query.filter_by(ficha_id=self.ficha.id, tipo='observador').all()
        self.assertEqual(len(notifs), 2)

        nota = notas[0]
        html_obs = self.cliente.get(f'/instructor/fichas/{self.ficha.id}/observador').get_data(as_text=True)
        self.assertIn('Abrir caso', html_obs)
        self.assertIn('Registrar llamado escrito', html_obs)

        html_prefill = self.cliente.get(
            f'/instructor/fichas/{self.ficha.id}/casos-seguimiento?abrir_caso=1&aprendiz_id={nota.aprendiz_id}&nota_id={nota.id}'
        ).get_data(as_text=True)
        self.assertIn('data-seg-prefill-accion="caso"', html_prefill)
        self.assertIn('Ingreso tardío al ambiente', html_prefill)


if __name__ == '__main__':
    unittest.main()
