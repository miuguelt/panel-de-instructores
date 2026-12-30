"""Bitácora de cambios en programación, revisión ligera y notificaciones por rol sin SMTP."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from app import create_app, db
from app.models import (
    AsignacionProgramacion,
    CambioProgramacion,
    ConfiguracionAlertasComite,
    CorreoPendiente,
    EquipoEjecutor,
    Ficha,
    Instructor,
    Notificacion,
)
from app.services.coordinacion_notificaciones import (
    notificar_cambio_programacion,
    usuarios_coordinacion_activos,
)
from app.services.programacion_historial import (
    contar_cambios_pendientes,
    ids_asignaciones_con_cambios_pendientes,
    limpiar_motivo,
    listar_cambios_programacion,
    marcar_cambio_revisado,
    marcar_cambios_revisados,
    rol_de_actor,
    snapshot_asignacion,
)

COMP_TEC = 'Desarrollar la solución de software'
COMP_TRANS = 'Ética y transformación del entorno'


class ProgramacionHistorialNotificacionesTest(unittest.TestCase):
    def setUp(self):
        self.app = create_app({
            'TESTING': True,
            'SQLALCHEMY_DATABASE_URI': 'sqlite:///:memory:',
            'SQLALCHEMY_ENGINE_OPTIONS': {},
            'WTF_CSRF_ENABLED': False,
            'RATELIMIT_ENABLED': False,
            'SMTP_HOST': 'smtp.example.com',
            'SMTP_PORT': 587,
            'SMTP_FROM': 'noreply@sena.edu.co',
        })
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.create_all()
        self.client = self.app.test_client()

        self.sistemas = EquipoEjecutor(nombre='Sistemas')
        self.agricola = EquipoEjecutor(nombre='Agrícola')
        db.session.add_all([self.sistemas, self.agricola])
        db.session.flush()

        self.coord = self._inst('Carla Coordinación', 'coord', None, 'coordinacion')
        self.coord2 = self._inst('Diego Coordinación', 'coord2', None, 'coordinacion')
        self.admin = self._inst('Andrés Admin', 'admin', None, 'admin')
        self.lider_sis = self._inst('Lina Líder', 'lider_sis', self.sistemas)
        self.lider_agr = self._inst('Mario Líder', 'lider_agr', self.agricola)
        self.ana = self._inst('Ana Sistemas', 'ana', self.sistemas)
        self.beto = self._inst('Beto Agrícola', 'beto', self.agricola)
        self.sistemas.lider_id = self.lider_sis.id
        self.agricola.lider_id = self.lider_agr.id

        self.ficha_sis = Ficha(
            codigo='2900001', codigo_programa='228118', nombre_programa='ADSO',
            instructor_id=self.ana.id, equipo_id=self.sistemas.id,
        )
        self.ficha_agr = Ficha(
            codigo='2900002', codigo_programa='723100', nombre_programa='Agropecuaria',
            instructor_id=self.beto.id, equipo_id=self.agricola.id,
        )
        db.session.add_all([self.ficha_sis, self.ficha_agr])
        db.session.flush()
        # Habilita correo en la ficha para comprobar que estos avisos NUNCA encolan SMTP.
        db.session.add(ConfiguracionAlertasComite(ficha_id=self.ficha_sis.id, correo_habilitado=True))
        db.session.add(ConfiguracionAlertasComite(ficha_id=self.ficha_agr.id, correo_habilitado=True))
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def _inst(self, nombre, usuario, equipo, rol='colaborador'):
        inst = Instructor(
            nombre=nombre, correo=f'{usuario}@sena.edu.co', rol=rol,
            equipo_id=equipo.id if equipo else None,
        )
        inst.set_password('Clave123!')
        db.session.add(inst)
        db.session.flush()
        return inst

    def _entrar(self, usuario):
        with self.client.session_transaction() as sess:
            sess['_user_id'] = f'{usuario.id}:1'
            sess['_fresh'] = True

    def _form(self, **cambios):
        datos = {
            'instructor_id': self.ana.id,
            'ficha_id': self.ficha_sis.id,
            'competencia': COMP_TEC,
            'modo': 'semanas',
            'fecha_inicio': '2026-11-17',
            'fecha_fin': '2026-11-20',
            'dias_semana': ['1', '2', '3', '4'],
            'jornada': 'manana',
            'vista': 'semana',
            'fecha': '2026-11-17',
            'equipo': '',
            'motivo': '  Ajuste   inicial  ',
        }
        datos.update(cambios)
        return datos

    def _destinatarios_de(self, prefijo):
        return {
            n.destinatario_id
            for n in Notificacion.query.filter(Notificacion.clave.like(f'{prefijo}%')).all()
        }

    def test_helpers_basicos_historial_y_roles(self):
        self.assertEqual(limpiar_motivo('   hola   mundo  '), 'hola mundo')
        self.assertIsNone(limpiar_motivo('   '))
        self.assertEqual(rol_de_actor(self.admin), 'admin')
        self.assertEqual(rol_de_actor(self.coord), 'coordinacion')
        self.assertEqual(rol_de_actor(self.lider_sis), 'lider')
        self.assertIsNone(snapshot_asignacion(None))
        self.assertEqual(ids_asignaciones_con_cambios_pendientes([]), set())
        self.assertEqual(contar_cambios_pendientes(None), 0)
        self.assertEqual(contar_cambios_pendientes(self.lider_sis), 0)
        # Colaborador sin equipo liderado no recibe cambios.
        self.assertEqual(listar_cambios_programacion(self.ana), [])
        self.assertEqual(
            [u.id for u in usuarios_coordinacion_activos()],
            [self.coord.id, self.coord2.id, self.admin.id],
        )
        from flask import Blueprint
        from app.routes.programacion_gestion import registrar_rutas_gestion

        bp_prueba = Blueprint('prg_gestion_test', __name__)
        registrar_rutas_gestion(bp_prueba)
        self.assertTrue(len(bp_prueba.deferred_functions) >= 5)

    def test_flujo_lider_crea_edita_libera_reemplaza_elimina_y_notifica_sin_smtp(self):
        with patch('app.services.correos.encolar_correo') as mock_correo:
            self._entrar(self.lider_sis)
            resp = self.client.post('/programacion/asignaciones', data=self._form())
            self.assertEqual(resp.status_code, 302)
            asig = AsignacionProgramacion.query.one()
            cambio_crear = CambioProgramacion.query.order_by(CambioProgramacion.id.desc()).first()
            self.assertEqual(cambio_crear.accion, 'crear')
            self.assertEqual(cambio_crear.accion_etiqueta, 'Creación')
            self.assertEqual(cambio_crear.actor_rol, 'lider')
            self.assertTrue(cambio_crear.pendiente_revision)
            self.assertEqual(cambio_crear.motivo, 'Ajuste inicial')
            self.assertIsNone(cambio_crear.antes_json)
            self.assertEqual(cambio_crear.despues_json['ficha_codigo'], '2900001')

            # Notifica instructor + coordinación/admin, nunca al líder actor.
            dest = self._destinatarios_de(f'prog-cambio:{cambio_crear.id}:')
            self.assertEqual(dest, {self.ana.id, self.coord.id, self.coord2.id, self.admin.id})
            self.assertNotIn(self.lider_sis.id, dest)

            # Líder crea apoyo transversal cruzado: notifica también al líder del otro equipo.
            resp_cruz = self.client.post(
                '/programacion/asignaciones',
                data=self._form(
                    instructor_id=self.beto.id,
                    competencia=COMP_TRANS,
                    es_apoyo_transversal='1',
                    fecha_inicio='2026-11-23',
                    fecha_fin='2026-11-27',
                    dias_semana=['0', '1', '2', '3', '4'],
                    jornada='tarde',
                ),
            )
            self.assertEqual(resp_cruz.status_code, 302)
            cambio_cruz = CambioProgramacion.query.order_by(CambioProgramacion.id.desc()).first()
            dest_cruz = self._destinatarios_de(f'prog-cambio:{cambio_cruz.id}:')
            self.assertIn(self.beto.id, dest_cruz)
            self.assertIn(self.lider_agr.id, dest_cruz)
            self.assertIn(self.coord.id, dest_cruz)
            self.assertNotIn(self.lider_sis.id, dest_cruz)

            # Coordinación ve marca visual de cambio pendiente del líder en el calendario.
            self._entrar(self.coord)
            html_cal = self.client.get('/programacion/?vista=semana&fecha=2026-11-18').get_data(as_text=True)
            self.assertIn('prg-chip--cambio-lider', html_cal)
            self.assertIn('Cambio reciente del líder', html_cal)

            # Líder edita cambiando de instructor (Ana -> Beto con apoyo transversal).
            self._entrar(self.lider_sis)
            resp_ed = self.client.post(
                f'/programacion/asignaciones/{asig.id}',
                data=self._form(
                    instructor_id=self.beto.id,
                    competencia=COMP_TRANS,
                    es_apoyo_transversal='1',
                    motivo='Cambio de apoyo',
                ),
            )
            self.assertEqual(resp_ed.status_code, 302)
            cambio_ed = CambioProgramacion.query.order_by(CambioProgramacion.id.desc()).first()
            self.assertEqual(cambio_ed.accion, 'editar')
            self.assertEqual(cambio_ed.instructor_anterior_id, self.ana.id)
            dest_ed = self._destinatarios_de(f'prog-cambio:{cambio_ed.id}:')
            self.assertTrue({self.ana.id, self.beto.id, self.lider_agr.id, self.coord.id}.issubset(dest_ed))

            # Liberar tramo parcial.
            resp_lib = self.client.post(
                f'/programacion/asignaciones/{asig.id}/liberar-tramo',
                data={
                    'fecha_desde': '2026-11-19',
                    'fecha_hasta': '2026-11-20',
                    'vista': 'semana',
                    'fecha': '2026-11-17',
                    'motivo': 'Permiso',
                },
            )
            self.assertEqual(resp_lib.status_code, 302)
            cambio_lib = CambioProgramacion.query.order_by(CambioProgramacion.id.desc()).first()
            self.assertEqual(cambio_lib.accion, 'liberar_tramo')
            self.assertIsNotNone(cambio_lib.antes_json)
            self.assertIsNotNone(cambio_lib.despues_json)

            # Reemplazar instructor de vuelta a Ana.
            resp_reemp = self.client.post(
                f'/programacion/asignaciones/{asig.id}/reemplazar',
                data={
                    'nuevo_instructor_id': self.ana.id,
                    'vista': 'semana',
                    'fecha': '2026-11-17',
                    'motivo': 'Retoma ficha',
                },
            )
            self.assertEqual(resp_reemp.status_code, 302)
            cambio_reemp = CambioProgramacion.query.order_by(CambioProgramacion.id.desc()).first()
            self.assertEqual(cambio_reemp.accion, 'reemplazar')
            self.assertEqual(cambio_reemp.instructor_anterior_id, self.beto.id)
            self.assertEqual(cambio_reemp.instructor_id, self.ana.id)

            # Eliminar asignación.
            asig_reemp = db.session.get(AsignacionProgramacion, cambio_reemp.asignacion_id)
            resp_del = self.client.post(
                f'/programacion/asignaciones/{asig_reemp.id}/eliminar',
                data={'vista': 'semana', 'fecha': '2026-11-17', 'motivo': 'Cierre'},
            )
            self.assertEqual(resp_del.status_code, 302)
            cambio_del = CambioProgramacion.query.order_by(CambioProgramacion.id.desc()).first()
            self.assertEqual(cambio_del.accion, 'eliminar')
            self.assertIsNone(cambio_del.asignacion_id)
            self.assertIsNone(cambio_del.despues_json)
            self.assertEqual(mock_correo.call_count, 0)
            self.assertEqual(CorreoPendiente.query.count(), 0)

    def test_coordinacion_y_admin_nacen_revisados_y_notifican_sin_autoaviso(self):
        self._entrar(self.coord)
        resp = self.client.post(
            '/programacion/asignaciones',
            data=self._form(motivo='Ajuste desde coordinación'),
        )
        self.assertEqual(resp.status_code, 302)
        cambio = CambioProgramacion.query.one()
        self.assertEqual(cambio.actor_rol, 'coordinacion')
        self.assertFalse(cambio.pendiente_revision)
        self.assertEqual(cambio.revisado_por_id, self.coord.id)
        dest = self._destinatarios_de(f'prog-cambio:{cambio.id}:')
        self.assertEqual(dest, {self.ana.id, self.lider_sis.id, self.coord2.id, self.admin.id})
        self.assertNotIn(self.coord.id, dest)

        # Admin también nace revisado y se marca actor_rol='admin'.
        self._entrar(self.admin)
        self.client.post(
            '/programacion/asignaciones',
            data=self._form(
                instructor_id=self.beto.id,
                ficha_id=self.ficha_agr.id,
                jornada='noche',
            ),
        )
        cambio_admin = CambioProgramacion.query.order_by(CambioProgramacion.id.desc()).first()
        self.assertEqual(cambio_admin.actor_rol, 'admin')
        self.assertFalse(cambio_admin.pendiente_revision)
        # Cobertura de caso equipo_anterior/equipo_instructor sin duplicar notificación en BD.
        antes_dup = Notificacion.query.count()
        notificar_cambio_programacion(
            cambio_admin, actor=self.admin, ficha=self.ficha_agr, instructor=self.beto,
            equipo_ficha=self.agricola, equipo_instructor=self.agricola,
        )
        self.assertEqual(Notificacion.query.count(), antes_dup)

    def test_vista_cambios_filtros_revision_individual_y_lote_no_notifica_lider(self):
        self._entrar(self.lider_sis)
        self.client.post('/programacion/asignaciones', data=self._form(jornada='manana'))
        self.client.post('/programacion/asignaciones', data=self._form(jornada='tarde'))
        cambios = CambioProgramacion.query.order_by(CambioProgramacion.id).all()
        self.assertEqual(contar_cambios_pendientes(self.coord), 2)

        # Colaborador sin liderazgo no accede.
        self._entrar(self.ana)
        self.assertEqual(self.client.get('/programacion/cambios').status_code, 403)

        # Líder ve su historial pero no puede marcar revisado.
        self._entrar(self.lider_sis)
        html_lider = self.client.get('/programacion/cambios?equipo=' + str(self.sistemas.id)).get_data(as_text=True)
        self.assertIn('Cambios recientes en programación', html_lider)
        self.assertEqual(self.client.post(f'/programacion/cambios/{cambios[0].id}/revisar').status_code, 403)
        self.assertEqual(self.client.post('/programacion/cambios/revisar-todos').status_code, 403)

        # Coordinación filtra, marca uno (volver=tablero), reintenta idempotente y 404.
        self._entrar(self.coord)
        html_coord = self.client.get(
            f'/programacion/cambios?equipo={self.sistemas.id}&solo_pendientes=1'
        ).get_data(as_text=True)
        self.assertIn('Marcar revisado', html_coord)
        self.assertEqual(self.client.post('/programacion/cambios/99999/revisar').status_code, 404)

        notifs_antes = Notificacion.query.filter_by(destinatario_id=self.lider_sis.id).count()
        resp_tab = self.client.post(
            f'/programacion/cambios/{cambios[0].id}/revisar',
            data={'volver': 'tablero'},
        )
        self.assertEqual(resp_tab.status_code, 302)
        self.assertTrue(resp_tab.headers['Location'].endswith('/coordinacion/'))
        # Re-revisar ya revisado no falla ni altera contador.
        self.assertIsNotNone(marcar_cambio_revisado(cambios[0].id, self.coord))
        self.assertEqual(contar_cambios_pendientes(self.coord), 1)

        # Revisión en lote filtrada por equipo y segunda llamada vacía.
        resp_lote = self.client.post(
            '/programacion/cambios/revisar-todos',
            data={'equipo': str(self.sistemas.id)},
        )
        self.assertEqual(resp_lote.status_code, 302)
        self.assertEqual(contar_cambios_pendientes(self.coord), 0)
        self.assertEqual(marcar_cambios_revisados(self.coord), 0)
        resp_vacio = self.client.post('/programacion/cambios/revisar-todos')
        self.assertEqual(resp_vacio.status_code, 302)

        notifs_despues = Notificacion.query.filter_by(destinatario_id=self.lider_sis.id).count()
        self.assertEqual(notifs_antes, notifs_despues)

        # Verificar vista /programacion/cambios con equipo inactivo/sin filtro.
        self.assertEqual(self.client.get('/programacion/cambios').status_code, 200)
