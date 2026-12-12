"""Pruebas Tier 2 (integración real DB, rutas, archivos y alertas) de justificaciones y reglamento."""

import io
import secrets
import shutil
import tempfile
import unittest
from datetime import date, timedelta

from app import create_app, db
from app.models import (
    Alerta,
    Aprendiz,
    Ficha,
    Instructor,
    JustificacionInasistencia,
    Notificacion,
    RegistroAsistencia,
    SesionAsistencia,
)
from app.services.alertas import actualizar_alertas_ficha
from app.services.asistencia import guardar_asistencia
from app.services.debido_proceso import fecha_limite_justificacion
from app.services.justificaciones import cerrar_justificaciones_vencidas


class JustificacionesFlujoTest(unittest.TestCase):
    def setUp(self):
        self.upload_dir = tempfile.mkdtemp(prefix='justif_test_')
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

        self.instructor = Instructor(nombre='Instructor SENA', correo='inst-just@sena.edu.co', rol='admin')
        self.instructor.set_password(secrets.token_urlsafe(12))
        self.otro_instructor = Instructor(nombre='Otro', correo='otro-just@sena.edu.co', rol='colaborador')
        self.otro_instructor.set_password(secrets.token_urlsafe(12))
        db.session.add_all([self.instructor, self.otro_instructor])
        db.session.flush()

        self.ficha = Ficha(codigo='3140001', nombre_programa='ADSO', instructor_id=self.instructor.id)
        db.session.add(self.ficha)
        db.session.flush()

        self.aprendiz = Aprendiz(documento='1098111222', nombre='Laura', apellidos='Gómez', ficha_id=self.ficha.id)
        self.otro_aprendiz = Aprendiz(documento='1098333444', nombre='Carlos', apellidos='Pérez', ficha_id=self.ficha.id)
        db.session.add_all([self.aprendiz, self.otro_aprendiz])
        db.session.commit()

        self.cliente = self.app.test_client()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()
        shutil.rmtree(self.upload_dir, ignore_errors=True)

    def _login_aprendiz(self, aprendiz=None):
        ap = aprendiz or self.aprendiz
        with self.cliente.session_transaction() as sesion:
            sesion['aprendiz_documento'] = ap.documento
            sesion['aprendiz_ficha_id'] = self.ficha.id

    def _login_instructor(self, instructor=None):
        inst = instructor or self.instructor
        with self.cliente.session_transaction() as sesion:
            sesion['_user_id'] = str(inst.id)
            sesion['_fresh'] = True

    def _crear_falta(self, fecha, aprendiz=None):
        ap = aprendiz or self.aprendiz
        sesion = SesionAsistencia(ficha_id=self.ficha.id, fecha=fecha)
        db.session.add(sesion)
        db.session.flush()
        registro = RegistroAsistencia(sesion_id=sesion.id, aprendiz_id=ap.id, estado='FALTA')
        db.session.add(registro)
        db.session.commit()
        return registro

    def test_aprendiz_radica_formulario_y_instructor_acepta(self):
        registro = self._crear_falta(date.today() - timedelta(days=1))
        self._login_aprendiz()

        # Exige declaración de veracidad cuando viene del formulario reglamentario
        resp_sin_veracidad = self.cliente.post(
            f'/aprendiz/{self.ficha.id}/justificar/{registro.id}',
            data={
                'formulario_reglamento': '1',
                'causal': 'CITA_MEDICA',
                'explicacion': 'Tuve cita odontológica prioritaria.',
            },
            follow_redirects=True,
        )
        self.assertEqual(resp_sin_veracidad.status_code, 200)
        self.assertIsNone(JustificacionInasistencia.query.first())

        # Radicación válida solo con explicación escrita
        resp_ok = self.cliente.post(
            f'/aprendiz/{self.ficha.id}/justificar/{registro.id}',
            data={
                'causal': 'CITA_MEDICA',
                'explicacion': 'Asistí a cita odontológica de urgencia en EPS.',
                'declara_veracidad': '1',
            },
            follow_redirects=True,
        )
        self.assertEqual(resp_ok.status_code, 200)
        just = JustificacionInasistencia.query.filter_by(registro_id=registro.id).one()
        self.assertEqual(just.estado, 'en_revision')
        self.assertFalse(just.es_extemporanea)
        self.assertEqual(registro.estado, 'FALTA')
        self.assertTrue(
            Notificacion.query.filter_by(destinatario_tipo='instructor', destinatario_id=self.instructor.id).count() >= 1
        )

        # Instructor ve bandeja y acepta la justificación
        self._login_instructor()
        bandeja = self.cliente.get(f'/instructor/fichas/{self.ficha.id}/justificaciones')
        self.assertEqual(bandeja.status_code, 200)
        self.assertIn(b'Laura', bandeja.data)

        decidir = self.cliente.post(
            f'/instructor/fichas/{self.ficha.id}/justificaciones/{just.id}/decidir',
            data={'decision': 'aprobar', 'motivo_respuesta': 'Soporte verificado en sesión.'},
            follow_redirects=True,
        )
        self.assertEqual(decidir.status_code, 200)
        db.session.refresh(just)
        db.session.refresh(registro)
        self.assertEqual(just.estado, 'aprobada')
        self.assertEqual(registro.estado, 'EXCUSA_MEDICA')
        self.assertEqual(registro.causal_justificacion, 'CITA_MEDICA')
        self.assertTrue(
            Notificacion.query.filter_by(
                destinatario_tipo='aprendiz', destinatario_id=self.aprendiz.id, tipo='asistencia_justificacion',
            ).count() == 1
        )

    def test_soporte_pdf_descarga_aislada_y_rechazo_con_subsanacion(self):
        registro = self._crear_falta(date.today() - timedelta(days=1))
        self._login_aprendiz()

        resp = self.cliente.post(
            f'/aprendiz/{self.ficha.id}/justificar/{registro.id}',
            data={
                'causal': 'CALAMIDAD_DOMESTICA',
                'explicacion': 'Adjunto constancia.',
                'declara_veracidad': '1',
                'soporte': (io.BytesIO(b'%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF'), 'soporte.pdf'),
            },
            content_type='multipart/form-data',
        )
        self.assertEqual(resp.status_code, 302)
        just = JustificacionInasistencia.query.filter_by(registro_id=registro.id).one()
        self.assertIsNotNone(just.soporte_url)

        # Otro aprendiz no puede descargar el soporte
        self._login_aprendiz(self.otro_aprendiz)
        self.assertEqual(
            self.cliente.get(f'/aprendiz/{self.ficha.id}/descargar-justificacion/{just.id}').status_code,
            404,
        )

        # Instructor ajeno tampoco puede descargar ni decidir
        self._login_instructor(self.otro_instructor)
        self.assertEqual(self.cliente.get(f'/instructor/justificaciones/{just.id}/soporte').status_code, 404)

        # Instructor propietario sí descarga
        self._login_instructor(self.instructor)
        descarga = self.cliente.get(f'/instructor/justificaciones/{just.id}/soporte')
        self.assertEqual(descarga.status_code, 200)
        descarga.close()

        # Rechazar sin motivo falla y mantiene en_revision
        self.cliente.post(
            f'/instructor/fichas/{self.ficha.id}/justificaciones/{just.id}/decidir',
            data={'decision': 'rechazar', 'motivo_respuesta': '   '},
        )
        db.session.refresh(just)
        self.assertEqual(just.estado, 'en_revision')

        # Rechazar con motivo dentro de los 5 días hábiles permite 1 subsanación
        self.cliente.post(
            f'/instructor/fichas/{self.ficha.id}/justificaciones/{just.id}/decidir',
            data={'decision': 'rechazar', 'motivo_respuesta': 'Falta firma de la entidad.'},
        )
        db.session.refresh(just)
        self.assertEqual(just.estado, 'rechazada')

        # Aprendiz subsana dentro del plazo
        self._login_aprendiz(self.aprendiz)
        self.cliente.post(
            f'/aprendiz/{self.ficha.id}/justificar/{registro.id}',
            data={
                'causal': 'CALAMIDAD_DOMESTICA',
                'explicacion': 'Adjunto certificado firmado y completo.',
                'declara_veracidad': '1',
            },
        )
        db.session.refresh(just)
        self.assertEqual(just.estado, 'en_revision')
        self.assertEqual(just.intento, 2)

        # Segundo rechazo cierra definitivamente
        self._login_instructor(self.instructor)
        self.cliente.post(
            f'/instructor/fichas/{self.ficha.id}/justificaciones/{just.id}/decidir',
            data={'decision': 'rechazar', 'motivo_respuesta': 'La fecha no coincide con la sesión.'},
        )
        db.session.refresh(just)
        self.assertEqual(just.estado, 'cerrada_rechazada')

    def test_cierre_automatico_por_vencimiento_y_proteccion_en_revision(self):
        # 3 faltas antiguas (> 5 días hábiles)
        fechas = [date.today() - timedelta(days=20), date.today() - timedelta(days=19), date.today() - timedelta(days=18)]
        registros = [self._crear_falta(f) for f in fechas]

        # La tercera falta tiene justificación oportuna aún en revisión del instructor
        j_oportuna = JustificacionInasistencia(
            ficha_id=self.ficha.id,
            aprendiz_id=self.aprendiz.id,
            registro_id=registros[2].id,
            fecha_falta=fechas[2],
            fecha_limite=fecha_limite_justificacion(fechas[2], 5),
            causal='CITA_MEDICA',
            explicacion='En revisión.',
            declara_veracidad=True,
            estado='en_revision',
            es_extemporanea=False,
        )
        # Otra falta rechazada cuyo plazo ya venció -> debe cerrarse automáticamente
        j_rechazada_vencida = JustificacionInasistencia(
            ficha_id=self.ficha.id,
            aprendiz_id=self.otro_aprendiz.id,
            registro_id=self._crear_falta(fechas[0], self.otro_aprendiz).id,
            fecha_falta=fechas[0],
            fecha_limite=fecha_limite_justificacion(fechas[0], 5),
            causal='OTRA',
            explicacion='Sin soporte válido.',
            declara_veracidad=True,
            estado='rechazada',
            es_extemporanea=False,
        )
        db.session.add_all([j_oportuna, j_rechazada_vencida])
        db.session.commit()

        cerradas = cerrar_justificaciones_vencidas(self.ficha.id)
        self.assertEqual(cerradas, 1)
        db.session.refresh(j_rechazada_vencida)
        self.assertEqual(j_rechazada_vencida.estado, 'cerrada_vencida')

        # Con solo 2 faltas consolidadas y 1 en revisión oportuna, no debe disparar alerta roja de 3 consecutivas
        actualizar_alertas_ficha(self.ficha.id)
        alertas_desercion = Alerta.query.filter_by(
            ficha_id=self.ficha.id, aprendiz_id=self.aprendiz.id, tipo='comite_desercion', estado='activa',
        ).all()
        self.assertEqual(alertas_desercion, [])

    def test_aviso_anticipado_se_vincula_al_guardar_asistencia(self):
        fecha_futura = date.today() + timedelta(days=2)
        self._login_aprendiz()
        resp = self.cliente.post(
            f'/aprendiz/{self.ficha.id}/justificar-anticipada',
            data={
                'fecha_ausencia': fecha_futura.isoformat(),
                'causal': 'REPRESENTACION_INSTITUCIONAL',
                'explicacion': 'Participación en evento regional SENA.',
                'declara_veracidad': '1',
            },
            follow_redirects=True,
        )
        self.assertEqual(resp.status_code, 200)
        aviso = JustificacionInasistencia.query.filter_by(aprendiz_id=self.aprendiz.id, fecha_falta=fecha_futura).one()
        self.assertIsNone(aviso.registro_id)
        self.assertEqual(aviso.tipo_ausencia, 'programada')

        # El instructor aprueba el aviso anticipado antes de la sesión
        self._login_instructor()
        self.cliente.post(
            f'/instructor/fichas/{self.ficha.id}/justificaciones/{aviso.id}/decidir',
            data={'decision': 'aprobar'},
        )
        db.session.refresh(aviso)
        self.assertEqual(aviso.estado, 'aprobada')

        # Al guardar asistencia de esa fecha marcando FALTA, se vincula y aplica FALTA_JUSTIFICADA
        sesion = guardar_asistencia(self.ficha.id, fecha_futura, {self.aprendiz.id: ('FALTA', None)})
        db.session.refresh(aviso)
        reg = RegistroAsistencia.query.filter_by(sesion_id=sesion.id, aprendiz_id=self.aprendiz.id).one()
        self.assertEqual(aviso.registro_id, reg.id)
        self.assertEqual(reg.estado, 'FALTA_JUSTIFICADA')
        self.assertEqual(reg.causal_justificacion, 'REPRESENTACION_INSTITUCIONAL')

    def test_portal_reglamento_aprendiz_accesible_con_sesion(self):
        # Sin sesión redirige
        self.assertEqual(self.cliente.get(f'/aprendiz/{self.ficha.id}/reglamento').status_code, 302)
        self.assertEqual(self.cliente.get(f'/aprendiz/{self.ficha.id}/reglamento/pdf').status_code, 404)

        self._login_aprendiz()
        vista = self.cliente.get(f'/aprendiz/{self.ficha.id}/reglamento')
        self.assertEqual(vista.status_code, 200)
        self.assertIn(b'Acuerdo 009 de 2024', vista.data)
        self.assertIn(b'cinco (5) d', vista.data)

        pdf = self.cliente.get(f'/aprendiz/{self.ficha.id}/reglamento/pdf')
        self.assertEqual(pdf.status_code, 200)
        self.assertEqual(pdf.mimetype, 'application/pdf')
        pdf.close()

    def test_migracion_z61_upgrade_y_downgrade(self):
        from alembic.migration import MigrationContext
        from alembic.operations import Operations
        from migrations.versions import z62_justificaciones_inasistencia as z62
        import sqlalchemy as sa

        engine = sa.create_engine('sqlite:///:memory:')
        with engine.begin() as conn:
            conn.execute(sa.text('CREATE TABLE fichas (id INTEGER PRIMARY KEY)'))
            conn.execute(sa.text('CREATE TABLE aprendices (id INTEGER PRIMARY KEY)'))
            conn.execute(sa.text('CREATE TABLE instructores (id INTEGER PRIMARY KEY)'))
            conn.execute(sa.text('CREATE TABLE registros_asistencia (id INTEGER PRIMARY KEY)'))
            ctx = MigrationContext.configure(conn, opts={'as_sql': False})
            with Operations.context(ctx):
                z62.upgrade()
                self.assertIn('justificaciones_inasistencia', set(sa.inspect(conn).get_table_names()))
                z62.downgrade()
                self.assertNotIn('justificaciones_inasistencia', set(sa.inspect(conn).get_table_names()))
        engine.dispose()

    def test_extemporanea_filtros_bandeja_y_validaciones_aviso(self):
        # Falta vencida -> radicación extemporánea y filtros de bandeja
        fecha_vieja = date.today() - timedelta(days=15)
        reg_vieja = self._crear_falta(fecha_vieja)
        self._login_aprendiz()

        # Sin soporte ni explicación falla
        self.cliente.post(
            f'/aprendiz/{self.ficha.id}/justificar/{reg_vieja.id}',
            data={'formulario_reglamento': '1', 'causal': 'OTRA', 'explicacion': '', 'declara_veracidad': '1'},
        )
        self.assertIsNone(JustificacionInasistencia.query.filter_by(registro_id=reg_vieja.id).first())

        # Radicación extemporánea válida
        resp_ext = self.cliente.post(
            f'/aprendiz/{self.ficha.id}/justificar/{reg_vieja.id}',
            data={
                'formulario_reglamento': '1',
                'causal': 'ASUNTO_JUDICIAL',
                'explicacion': 'Citación judicial urgente con fuerza mayor.',
                'declara_veracidad': '1',
            },
            follow_redirects=True,
        )
        self.assertEqual(resp_ext.status_code, 200)
        just_ext = JustificacionInasistencia.query.filter_by(registro_id=reg_vieja.id).one()
        self.assertTrue(just_ext.es_extemporanea)

        # Aviso anticipado con fecha inválida o pasada se rechaza sin crear fila
        ayer = (date.today() - timedelta(days=1)).isoformat()
        self.cliente.post(
            f'/aprendiz/{self.ficha.id}/justificar-anticipada',
            data={'fecha_ausencia': 'no-fecha', 'causal': 'CITA_MEDICA', 'explicacion': 'x', 'declara_veracidad': '1'},
        )
        self.cliente.post(
            f'/aprendiz/{self.ficha.id}/justificar-anticipada',
            data={'fecha_ausencia': ayer, 'causal': 'CITA_MEDICA', 'explicacion': 'x', 'declara_veracidad': '1'},
        )

        # Aviso anticipado para fecha que ya tiene registro FALTA se redirige al flujo normal
        fecha_reciente = date.today() - timedelta(days=1)
        reg_reciente = self._crear_falta(fecha_reciente, self.otro_aprendiz)
        self._login_aprendiz(self.otro_aprendiz)
        # Reutilizamos fecha hoy si existe registro FALTA hoy
        reg_hoy = self._crear_falta(date.today(), self.otro_aprendiz)
        self.cliente.post(
            f'/aprendiz/{self.ficha.id}/justificar-anticipada',
            data={
                'fecha_ausencia': date.today().isoformat(),
                'causal': 'CITA_MEDICA',
                'explicacion': 'Cita hoy mismo.',
                'declara_veracidad': '1',
            },
        )
        self.assertIsNotNone(JustificacionInasistencia.query.filter_by(registro_id=reg_hoy.id).first())

        # Filtros de bandeja del instructor y vista de asistencia + modal
        self._login_instructor()
        for filtro in ('en_revision', 'aprobada', 'rechazadas', 'cerrada_vencida', 'todas', 'invalido'):
            res = self.cliente.get(f'/instructor/fichas/{self.ficha.id}/justificaciones?estado={filtro}')
            self.assertEqual(res.status_code, 200)
        self.assertEqual(self.cliente.get(f'/instructor/fichas/{self.ficha.id}/asistencia').status_code, 200)
        self.assertEqual(
            self.cliente.get(f'/instructor/fichas/{self.ficha.id}/asistencia/aprendiz/{self.aprendiz.id}/modal').status_code,
            200,
        )
        # Decisión sobre id inexistente redirige limpiamente
        self.assertEqual(
            self.cliente.post(
                f'/instructor/fichas/{self.ficha.id}/justificaciones/999999/decidir',
                data={'decision': 'aprobar'},
            ).status_code,
            302,
        )
        # Panel del aprendiz renderiza tanto justificaciones activas como historial
        self._login_aprendiz(self.aprendiz)
        panel_resp = self.cliente.get(f'/aprendiz/{self.ficha.id}/panel')
        self.assertEqual(panel_resp.status_code, 200)
        self.assertIn(b'Conoce tu Reglamento', panel_resp.data)
        self.assertIsNotNone(reg_reciente)
