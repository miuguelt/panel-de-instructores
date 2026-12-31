"""Notificaciones en vivo, filtros por categoría, Web Push de personal y migración z64."""

from __future__ import annotations

import base64
import importlib.util
import os
import unittest
from datetime import timedelta

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect, text

from app import create_app, db
from app.helpers import utc_now
from app.models import (
    Instructor,
    InstructorPushDispatch,
    InstructorPushSubscription,
    Notificacion,
)
from app.routes.notificaciones_panel import categoria_notificacion, filtrar_notificaciones_por_categoria
from app.services.alertas_notificaciones import registrar_notificacion
from app.services.notificaciones_panel_push import (
    encolar_push_instructor,
    procesar_push_instructores_pendientes,
    registrar_suscripcion_instructor,
    retirar_suscripcion_instructor,
    ruta_segura_notificacion,
)

ENDPOINT_OK = 'https://fcm.googleapis.com/fcm/send/abc123token'
P256DH_OK = base64.urlsafe_b64encode(b'\x04' + b'x' * 64).decode('ascii').rstrip('=')
AUTH_OK = base64.urlsafe_b64encode(b'a' * 16).decode('ascii').rstrip('=')


def _payload_sub(endpoint=ENDPOINT_OK):
    return {'endpoint': endpoint, 'keys': {'p256dh': P256DH_OK, 'auth': AUTH_OK}}


class ErrorHttpFake(Exception):
    def __init__(self, status_code):
        super().__init__(f'HTTP {status_code}')
        self.response = type('Resp', (), {'status_code': status_code})()


class NotificacionesPanelVivoTest(unittest.TestCase):
    def setUp(self):
        self.app = create_app({
            'TESTING': True,
            'SQLALCHEMY_DATABASE_URI': 'sqlite:///:memory:',
            'SQLALCHEMY_ENGINE_OPTIONS': {},
            'WTF_CSRF_ENABLED': False,
            'RATELIMIT_ENABLED': False,
            'SECRET_KEY': 'clave-secreta-fija-pruebas-push',
            'SECRET_KEY_IS_EPHEMERAL': False,
            'WEB_PUSH_ENABLED': True,
            'VAPID_PUBLIC_KEY': 'vapid-public-test',
            'VAPID_PRIVATE_KEY': 'vapid-private-test',
            'VAPID_SUBJECT': 'mailto:admin@sena.edu.co',
        })
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.create_all()
        self.client = self.app.test_client()

        self.inst = Instructor(nombre='Ana Instructor', correo='ana@sena.edu.co', rol='colaborador')
        self.otro = Instructor(nombre='Beto Instructor', correo='beto@sena.edu.co', rol='colaborador')
        self.inst.set_password('Clave123!')
        self.otro.set_password('Clave123!')
        db.session.add_all([self.inst, self.otro])
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def _entrar(self, usuario):
        with self.client.session_transaction() as sess:
            sess['_user_id'] = f'{usuario.id}:1'
            sess['_fresh'] = True

    def test_categorias_filtros_y_pagina_notificaciones(self):
        registrar_notificacion('instructor', self.inst.id, 'Cambio horario', 'programacion', 'k1',
                               url='/programacion/mia', enviar_correo=False)
        registrar_notificacion('instructor', self.inst.id, 'Cambio equipo', 'equipos', 'k2',
                               url='/programacion/equipos/', enviar_correo=False)
        registrar_notificacion('instructor', self.inst.id, 'Comité citado', 'remision_comite', 'k3',
                               url='/instructor/notificaciones', enviar_correo=False)
        registrar_notificacion('instructor', self.inst.id, 'Alerta general', 'alerta', 'k4',
                               url='/instructor/notificaciones', enviar_correo=False)
        db.session.commit()

        self.assertEqual(categoria_notificacion('programacion'), 'programacion')
        self.assertEqual(categoria_notificacion('equipos'), 'equipos')
        self.assertEqual(categoria_notificacion('remision_comite'), 'comite')
        self.assertEqual(categoria_notificacion('otra'), 'seguimiento')

        todas = Notificacion.query.filter_by(destinatario_id=self.inst.id).all()
        cat, items, conteos = filtrar_notificaciones_por_categoria(todas, 'invalida')
        self.assertEqual(cat, 'todas')
        self.assertEqual(len(items), 4)
        self.assertEqual(conteos['programacion'], 1)
        self.assertEqual(conteos['equipos'], 1)
        self.assertEqual(conteos['comite'], 1)
        self.assertEqual(conteos['seguimiento'], 1)

        self._entrar(self.inst)
        html_todas = self.client.get('/instructor/notificaciones').get_data(as_text=True)
        self.assertIn('data-panel-notif-controls', html_todas)
        self.assertIn('Cambio horario', html_todas)
        html_prog = self.client.get('/instructor/notificaciones?categoria=programacion').get_data(as_text=True)
        self.assertIn('Cambio horario', html_prog)
        self.assertNotIn('Alerta general', html_prog)

    def test_polling_nuevas_y_service_worker(self):
        n1 = registrar_notificacion('instructor', self.inst.id, 'Primera', 'programacion', 'p1',
                                    url='/programacion/mia', enviar_correo=False)
        n2 = registrar_notificacion('instructor', self.inst.id, 'Segunda', 'equipos', 'p2',
                                    url='/programacion/equipos/', enviar_correo=False)
        db.session.commit()

        self._entrar(self.inst)
        self.assertEqual(self.client.get('/instructor/notificaciones/nuevas?desde_id=abc').status_code, 400)
        self.assertEqual(self.client.get('/instructor/notificaciones/nuevas?desde_id=-1').status_code, 400)

        resp = self.client.get(f'/instructor/notificaciones/nuevas?desde_id={n1.id}')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.headers['Cache-Control'], 'private, no-store, max-age=0')
        datos = resp.get_json()
        self.assertEqual(datos['cursor'], n2.id)
        self.assertEqual(datos['no_leidas'], 2)
        self.assertEqual([i['id'] for i in datos['notificaciones']], [n2.id])

        resp_vacio = self.client.get(f'/instructor/notificaciones/nuevas?desde_id={n2.id}')
        self.assertEqual(resp_vacio.get_json()['notificaciones'], [])

        sw = self.client.get('/instructor/service-worker.js')
        self.assertEqual(sw.status_code, 200)
        self.assertEqual(sw.headers['Service-Worker-Allowed'], '/')
        self.assertIn('no-store', sw.headers['Cache-Control'])

    def test_suscripcion_modelo_cifrado_rutas_y_despacho_push(self):
        self.assertEqual(ruta_segura_notificacion('/programacion/cambios'), '/programacion/cambios')
        self.assertEqual(ruta_segura_notificacion('https://evil.example/x'), '/instructor/notificaciones')

        # Propiedades cifradas del modelo y error sin SECRET_KEY.
        sub = registrar_suscripcion_instructor(self.inst, _payload_sub())
        self.assertEqual(sub.endpoint, ENDPOINT_OK)
        self.assertEqual(sub.p256dh, P256DH_OK)
        self.assertEqual(sub.auth, AUTH_OK)
        self.assertNotIn('fcm.googleapis.com', sub.endpoint_cifrado)

        clave_orig = self.app.config['SECRET_KEY']
        try:
            self.app.config['SECRET_KEY'] = ''
            with self.assertRaises(RuntimeError):
                _ = sub.endpoint
        finally:
            self.app.config['SECRET_KEY'] = clave_orig

        # Rutas HTTP POST/DELETE (registro, actualización, 409, 400, 404, delete OK).
        self._entrar(self.inst)
        self.assertEqual(self.client.post('/instructor/notificaciones/suscripcion', json={}).status_code, 400)
        self.assertEqual(
            self.client.post('/instructor/notificaciones/suscripcion', json=_payload_sub()).status_code, 200
        )
        self._entrar(self.otro)
        self.assertEqual(
            self.client.post('/instructor/notificaciones/suscripcion', json=_payload_sub()).status_code, 409
        )
        self.assertEqual(
            self.client.delete('/instructor/notificaciones/suscripcion', json={'endpoint': ENDPOINT_OK}).status_code,
            404,
        )
        self.assertFalse(retirar_suscripcion_instructor(self.otro, 'http://invalido.local/x'))

        # Encolado automático via registrar_notificacion y caso no elegible.
        n_no = registrar_notificacion('instructor', self.inst.id, 'General', 'alerta', 'g1', enviar_correo=False)
        db.session.flush()
        self.assertIsNone(encolar_push_instructor(n_no))
        n_ok = registrar_notificacion(
            'instructor',
            self.inst.id,
            'Aprendiz Ana Pérez 1098765432 tiene causal de deserción',
            'programacion',
            'pr1',
            url='/programacion/mia',
            enviar_correo=False,
        )
        db.session.commit()
        self.assertEqual(InstructorPushDispatch.query.filter_by(notificacion_id=n_ok.id).count(), 1)

        # Despacho exitoso con payload genérico sin PII.
        enviados = []
        res_ok = procesar_push_instructores_pendientes(sender=lambda s, p, k, subj: enviados.append((s.endpoint, p)))
        self.assertEqual(res_ok['enviados'], 1)
        self.assertEqual(enviados[0][1]['title'], 'Cambio en programación')
        self.assertNotIn('Ana Pérez', enviados[0][1]['body'])
        self.assertNotIn('1098765432', enviados[0][1]['body'])
        self.assertNotIn('deserción', enviados[0][1]['body'])
        self.assertIn('SENA Control', enviados[0][1]['body'])

        # Fallo temporal -> reintento.
        n_temp = registrar_notificacion('instructor', self.inst.id, 'Temp', 'equipos', 'eq1', enviar_correo=False)
        db.session.commit()
        res_t = procesar_push_instructores_pendientes(
            sender=lambda *a: (_ for _ in ()).throw(ErrorHttpFake(500))
        )
        self.assertEqual(res_t['reintentados'], 1)
        disp_t = InstructorPushDispatch.query.filter_by(notificacion_id=n_temp.id).one()
        disp_t.disponible_en = utc_now() - timedelta(seconds=1)
        db.session.commit()
        # Fallo permanente (400).
        res_p = procesar_push_instructores_pendientes(
            sender=lambda *a: (_ for _ in ()).throw(ErrorHttpFake(400))
        )
        self.assertEqual(res_p['fallidos'], 1)

        # Despacho huérfano (sin suscripción).
        db.session.add(InstructorPushDispatch(
            notificacion_id=n_ok.id, instructor_id=self.inst.id, suscripcion_id=None, estado='pendiente',
        ))
        db.session.commit()
        res_h = procesar_push_instructores_pendientes(sender=lambda *a: None)
        self.assertEqual(res_h['enviados'], 0)

        # Suscripción vencida (410) se retira automáticamente.
        n_exp = registrar_notificacion('instructor', self.inst.id, 'Exp', 'remision_comite', 'rc1', enviar_correo=False)
        db.session.commit()
        self.assertIsNotNone(n_exp)
        res_exp = procesar_push_instructores_pendientes(
            sender=lambda *a: (_ for _ in ()).throw(ErrorHttpFake(410))
        )
        self.assertEqual(res_exp['retirados'], 1)
        self.assertEqual(InstructorPushSubscription.query.count(), 0)

        # Re-registrar y retirar por DELETE.
        self._entrar(self.inst)
        self.client.post('/instructor/notificaciones/suscripcion', json=_payload_sub())
        self.assertEqual(
            self.client.delete('/instructor/notificaciones/suscripcion', json={'endpoint': ENDPOINT_OK}).status_code,
            200,
        )

        # Con Web Push deshabilitado devuelve 503 y procesar no hace nada.
        self.app.config['WEB_PUSH_ENABLED'] = False
        self.assertEqual(
            self.client.post('/instructor/notificaciones/suscripcion', json=_payload_sub()).status_code, 503
        )
        with self.assertRaises(RuntimeError):
            registrar_suscripcion_instructor(self.inst, _payload_sub())
        self.assertEqual(procesar_push_instructores_pendientes()['enviados'], 0)

    def test_migracion_z64_upgrade_idempotente_y_downgrade(self):
        raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        ruta = os.path.join(raiz, 'migrations', 'versions', 'z64_coordinacion_historial_push.py')
        spec = importlib.util.spec_from_file_location('z64_coordinacion_historial_push', ruta)
        migracion = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(migracion)

        motor = create_engine('sqlite:///:memory:')
        with motor.begin() as conexion:
            for tabla in ('asignaciones_programacion', 'equipos_ejecutores', 'fichas', 'instructores', 'notificaciones'):
                conexion.execute(text(f'CREATE TABLE {tabla} (id INTEGER PRIMARY KEY)'))
            contexto = MigrationContext.configure(conexion)
            with Operations.context(contexto):
                migracion.upgrade()
                # Segunda ejecución valida idempotencia.
                migracion.upgrade()
            tablas = set(inspect(conexion).get_table_names())
            self.assertTrue({
                'cambios_programacion',
                'instructor_push_subscriptions',
                'instructor_push_dispatches',
            }.issubset(tablas))
            with Operations.context(contexto):
                migracion.downgrade()
            tablas_despues = set(inspect(conexion).get_table_names())
            self.assertFalse({
                'cambios_programacion',
                'instructor_push_subscriptions',
                'instructor_push_dispatches',
            } & tablas_despues)
        motor.dispose()
