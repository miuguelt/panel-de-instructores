"""Tablero inicial de coordinación, permisos de solo lectura, equipos y comité."""

from __future__ import annotations

import unittest
from datetime import date, timedelta
from unittest.mock import patch

from app import create_app, db
from app.models import (
    Aprendiz,
    Corte,
    EquipoEjecutor,
    Ficha,
    Instructor,
    Notificacion,
)
from app.models.comite import ESTADO_CUMPLIMIENTO
from app.services.comite_coordinacion import contar_pendientes_comite
from app.services.comite_coordinacion_acciones import avisar_cumplimientos_vencidos
from app.services.coordinacion_notificaciones import notificar_cambio_equipo
from app.services.permisos import (
    destino_inicio_usuario,
    es_solo_lectura_ficha,
    puede_consultar_ficha,
    puede_editar_ficha,
    puede_gestionar_ficha,
    tareas_visibles,
)
from app.services.remisiones_comite import (
    causales_desde_formulario,
    crear_borrador,
    radicar,
    registrar_citacion,
    registrar_decision,
)


class CoordinacionTableroPermisosTest(unittest.TestCase):
    def setUp(self):
        self.app = create_app({
            'TESTING': True,
            'SQLALCHEMY_DATABASE_URI': 'sqlite:///:memory:',
            'SQLALCHEMY_ENGINE_OPTIONS': {},
            'WTF_CSRF_ENABLED': False,
            'RATELIMIT_ENABLED': False,
            'GOOGLE_OAUTH_ENABLED': True,
            'GOOGLE_CLIENT_ID': 'client-id',
            'GOOGLE_CLIENT_SECRET': 'client-secret',
            'GOOGLE_DOMINIOS_PERMITIDOS': 'sena.edu.co',
        })
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.create_all()
        self.client = self.app.test_client()

        self.sistemas = EquipoEjecutor(nombre='Sistemas')
        self.sin_lider = EquipoEjecutor(nombre='Logística')
        db.session.add_all([self.sistemas, self.sin_lider])
        db.session.flush()

        self.coord = self._inst('Carla Coordinación', 'coord', None, 'coordinacion')
        self.coord2 = self._inst('Diego Coordinación', 'coord2', None, 'coordinacion')
        self.admin = self._inst('Andrés Admin', 'admin', None, 'admin')
        self.lider = self._inst('Lina Líder', 'lider', self.sistemas)
        self.ana = self._inst('Ana Sistemas', 'ana', self.sistemas)
        self.beto = self._inst('Beto Libre', 'beto', None)
        self.sistemas.lider_id = self.lider.id

        self.ficha = Ficha(
            codigo='2900100', codigo_ficha='2900100', codigo_programa='228118',
            nombre_programa='ADSO', instructor_id=self.ana.id, equipo_id=self.sistemas.id,
            fecha_inicio=date(2025, 1, 1), fecha_fin=date(2026, 1, 1), duracion_productiva_meses=6,
        )
        db.session.add(self.ficha)
        db.session.flush()
        self.corte = Corte(ficha_id=self.ficha.id, instructor_id=self.ana.id, nombre='Trimestre 1')
        db.session.add(self.corte)
        db.session.flush()
        self.aprendiz = Aprendiz(
            ficha_id=self.ficha.id, documento='1001112223', tipo_documento='CC',
            nombre='Laura', apellidos='Gómez', estado='EN_FORMACION',
        )
        db.session.add(self.aprendiz)
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def _inst(self, nombre, usuario, equipo, rol='colaborador'):
        inst = Instructor(
            nombre=nombre, correo=f'{usuario}@sena.edu.co', rol=rol,
            equipo_id=equipo.id if equipo else None,
            perfil_completo=True,
        )
        inst.set_password('Clave123!')
        db.session.add(inst)
        db.session.flush()
        return inst

    def _entrar(self, usuario):
        with self.client.session_transaction() as sess:
            sess['_user_id'] = f'{usuario.id}:1'
            sess['_fresh'] = True

    def test_tablero_coordinacion_permisos_y_kpis(self):
        for usuario in (self.ana, self.lider):
            self._entrar(usuario)
            self.assertEqual(self.client.get('/coordinacion/').status_code, 403)

        for usuario in (self.coord, self.admin):
            self._entrar(usuario)
            resp = self.client.get('/coordinacion/')
            self.assertEqual(resp.status_code, 200)
            html = resp.get_data(as_text=True)
            self.assertIn('Panel de coordinación', html)
            self.assertIn('Logística', html)
            self.assertIn('Coordinación', html)
            self.assertIn('Comité', html)

    def test_redirecciones_post_login_password_google_y_perfil(self):
        with self.app.test_request_context('/'):
            self.assertEqual(destino_inicio_usuario(self.coord), '/coordinacion/')
            self.assertEqual(destino_inicio_usuario(self.admin), '/coordinacion/')
            self.assertEqual(destino_inicio_usuario(self.ana), '/instructor/')

        # Login POST para coordinación y colaborador.
        resp_c = self.client.post('/login', data={'correo': self.coord.correo, 'password': 'Clave123!'})
        self.assertEqual(resp_c.status_code, 302)
        self.assertTrue(resp_c.headers['Location'].endswith('/coordinacion/'))
        # GET /login ya autenticado.
        resp_ya = self.client.get('/login')
        self.assertEqual(resp_ya.status_code, 302)
        self.assertTrue(resp_ya.headers['Location'].endswith('/coordinacion/'))
        # GET /cambiar-password-obligatorio cuando no aplica.
        resp_pw_no = self.client.get('/cambiar-password-obligatorio')
        self.assertTrue(resp_pw_no.headers['Location'].endswith('/coordinacion/'))
        # POST /cambiar-password-obligatorio cuando aplica.
        self.coord.debe_cambiar_password = True
        db.session.commit()
        resp_pw = self.client.post('/cambiar-password-obligatorio', data={
            'nueva_password': 'NuevaClave2026!', 'confirmacion': 'NuevaClave2026!',
        })
        self.assertEqual(resp_pw.status_code, 302)
        self.assertTrue(resp_pw.headers['Location'].endswith('/coordinacion/'))

        # Google OAuth iniciar autenticado y callback.
        resp_gi = self.client.get('/auth/google/iniciar')
        self.assertTrue(resp_gi.headers['Location'].endswith('/coordinacion/'))
        self.client.get('/logout')
        with self.client.session_transaction() as sess:
            sess['google_oauth'] = {
                'estado': 'st-1', 'verificador': 'v-1',
                'expira': 4_000_000_000, 'siguiente': '',
            }
        fake_ident = type('Ident', (), {'correo': self.admin.correo, 'nombre': self.admin.nombre, 'sub': 'g-1'})()
        fake_prov = type('Prov', (), {'intercambiar_codigo': lambda self, **kw: fake_ident})()
        with patch('app.routes.auth_google.proveedor_google', return_value=fake_prov), \
             patch('app.routes.auth_google.resolver_instructor', return_value=(self.admin, 'login')):
            resp_cb = self.client.get('/auth/google/callback?state=st-1&code=ok')
            self.assertEqual(resp_cb.status_code, 302)
            self.assertTrue(resp_cb.headers['Location'].endswith('/coordinacion/'))

        # /perfil/completar ya completo y recién completado.
        resp_pf_ya = self.client.get('/perfil/completar')
        self.assertTrue(resp_pf_ya.headers['Location'].endswith('/coordinacion/'))
        self.admin.perfil_completo = False
        db.session.commit()
        resp_pf = self.client.post('/perfil/completar', data={'nombre': 'Andrés Admin', 'carrera': 'Sistemas'})
        self.assertEqual(resp_pf.status_code, 302)
        self.assertTrue(resp_pf.headers['Location'].endswith('/coordinacion/'))

    def test_equipos_notificaciones_y_banner_sin_lider(self):
        self._entrar(self.coord)
        html = self.client.get('/programacion/equipos/').get_data(as_text=True)
        self.assertIn('Logística', html)
        self.assertIn('Sin líder', html)

        # Crear equipo con líder.
        resp_cr = self.client.post('/programacion/equipos/', data={
            'nombre': 'Bilingüismo', 'descripcion': 'Transversales', 'lider_id': self.beto.id,
        })
        self.assertEqual(resp_cr.status_code, 302)
        biling = EquipoEjecutor.query.filter_by(nombre='Bilingüismo').one()
        self.assertEqual(biling.lider_id, self.beto.id)
        avisos_cr = Notificacion.query.filter(Notificacion.clave.like('equipo:lider_actualizado:%')).all()
        self.assertIn(self.beto.id, {n.destinatario_id for n in avisos_cr})
        self.assertIn(self.coord2.id, {n.destinatario_id for n in avisos_cr})
        self.assertNotIn(self.coord.id, {n.destinatario_id for n in avisos_cr})

        # Editar equipo quitando líder.
        self.client.post(f'/programacion/equipos/{biling.id}', data={
            'nombre': 'Bilingüismo', 'descripcion': 'Transversales', 'lider_id': '',
        })
        # Mover miembro de Sistemas -> Bilingüismo.
        self.client.post('/programacion/equipos/miembros', data={
            'instructor_id': self.ana.id, 'equipo_id': biling.id,
        })
        avisos_mov = Notificacion.query.filter(Notificacion.clave.like('equipo:miembro_movido:%')).all()
        self.assertTrue({self.ana.id, self.lider.id, self.coord2.id}.issubset({n.destinatario_id for n in avisos_mov}))

        # Mover ficha de Sistemas -> Bilingüismo.
        self.client.post('/programacion/equipos/fichas', data={
            'ficha_id': self.ficha.id, 'equipo_id': biling.id,
        })
        avisos_fi = Notificacion.query.filter(Notificacion.clave.like('equipo:ficha_movida:%')).all()
        self.assertTrue({self.ana.id, self.coord2.id}.issubset({n.destinatario_id for n in avisos_fi}))

        # Evento desconocido devuelve 0.
        self.assertEqual(notificar_cambio_equipo(self.coord, 'desconocido', clave_evento='x'), 0)

    def test_comite_notifica_lider_equipo_sin_smtp_y_contador_menu(self):
        with patch('app.services.correos.encolar_correo') as mock_correo:
            causales = causales_desde_formulario(
                [], [], [('otra_causal', 'El aprendiz acumula inasistencias injustificadas en formación.')],
            )
            rem = crear_borrador(
                self.ficha, self.aprendiz, self.ana.id, causales,
                relato='El aprendiz faltó a varias sesiones consecutivas sin presentar excusa ni contactar al instructor.',
            )
            db.session.flush()
            radicar(rem, self.ana.id, hoy=date.today() - timedelta(days=5))
            db.session.commit()

            # Contador de menú incluye la remisión radicada.
            self.assertEqual(contar_pendientes_comite(), 1)
            avisos_rad = Notificacion.query.filter(Notificacion.clave.like(f'remision-radicada-lider:{rem.id}%')).all()
            self.assertEqual({n.destinatario_id for n in avisos_rad}, {self.lider.id})

            # Citación y decisión notifican también al líder.
            registrar_citacion(rem, date.today() + timedelta(days=2), 'Sala 1', self.coord.id)
            registrar_decision(
                rem, 'condicionamiento', 'ACTA-01', 'Compromiso académico.',
                'Asistir puntualmente a todas las sesiones programadas.',
                date.today() - timedelta(days=1), self.coord.id,
            )
            db.session.commit()
            self.assertEqual(
                Notificacion.query.filter(Notificacion.clave.like(f'remision-citada:{rem.id}:%:lider:%')).count(), 1
            )
            self.assertEqual(
                Notificacion.query.filter(Notificacion.clave.like(f'remision-decision:{rem.id}:%:lider:%')).count(), 1
            )

            # Cumplimiento vencido también avisa al líder.
            rem.estado = ESTADO_CUMPLIMIENTO
            rem.fecha_limite_cumplimiento = date.today() - timedelta(days=1)
            db.session.commit()
            self.assertEqual(avisar_cumplimientos_vencidos([rem], date.today()), 1)
            db.session.commit()
            self.assertEqual(
                Notificacion.query.filter(
                    Notificacion.clave.like(f'remision-cumplimiento-vencido:{rem.id}:%:lider:%')
                ).count(),
                1,
            )
            self.assertEqual(mock_correo.call_count, 0)

        self._entrar(self.coord)
        html = self.client.get('/coordinacion/').get_data(as_text=True)
        self.assertIn('pendientes de comité', html)

    def test_coordinacion_modo_solo_lectura_en_fichas_ajenas_y_excepcion_comite(self):
        with self.app.test_request_context(f'/instructor/fichas/{self.ficha.id}', method='GET'):
            self.assertFalse(puede_editar_ficha(self.ficha, self.coord))
            self.assertTrue(es_solo_lectura_ficha(self.ficha, self.coord))
            self.assertTrue(puede_consultar_ficha(self.ficha, self.coord))
            self.assertFalse(puede_editar_ficha(self.ficha, None))
            self.assertFalse(es_solo_lectura_ficha(None, self.coord))
            self.assertFalse(puede_consultar_ficha(None, self.coord))

        self._entrar(self.coord)
        # Coordinación ve todas las fichas en /instructor/ y en /instructor/comite/fichas-terminadas.
        html_dash = self.client.get('/instructor/').get_data(as_text=True)
        self.assertIn('2900100', html_dash)
        html_cert = self.client.get('/instructor/comite/fichas-terminadas').get_data(as_text=True)
        self.assertIn('2900100', html_cert)

        # GET de ficha ajena abre en solo lectura con banner.
        resp_get = self.client.get(f'/instructor/fichas/{self.ficha.id}')
        self.assertEqual(resp_get.status_code, 200)
        html_ficha = resp_get.get_data(as_text=True)
        self.assertIn('Modo consulta (Coordinación)', html_ficha)

        with self.app.test_request_context(f'/instructor/fichas/{self.ficha.id}', method='POST'):
            from flask_login import login_user
            login_user(self.coord)
            self.assertFalse(puede_gestionar_ficha(self.ficha))
            self.assertEqual(tareas_visibles(self.ficha.id).count(), 0)

        # POST en ficha ajena bloqueado por before_request (HTML redirect y JSON 403).
        resp_html = self.client.post(f'/instructor/fichas/{self.ficha.id}/tareas', data={'titulo': 'No'})
        self.assertEqual(resp_html.status_code, 302)
        self.assertIn(f'/instructor/fichas/{self.ficha.id}', resp_html.headers['Location'])

        resp_json = self.client.post(
            f'/instructor/fichas/{self.ficha.id}/tareas',
            json={'titulo': 'No'},
            headers={'Accept': 'application/json'},
        )
        self.assertEqual(resp_json.status_code, 403)
        self.assertIn('Modo consulta', resp_json.get_json()['error'])

        # Excepción: blueprint comite_remision NO es bloqueado por el hook.
        resp_comite = self.client.post(
            f'/instructor/fichas/{self.ficha.id}/comite/remitir',
            data={},
        )
        self.assertNotEqual(resp_comite.status_code, 403)
