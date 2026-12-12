"""Pruebas unitarias y de integración para la agrupación por estado en entregas."""

import tempfile
import unittest
from datetime import date, timedelta

from app import create_app, db
from app.models import (
    Aprendiz,
    ConfiguracionAlertas,
    ConfiguracionAlertasComite,
    ConfiguracionAseo,
    ConfiguracionRanking,
    Entrega,
    Ficha,
    Grupo,
    Instructor,
    Tarea,
)
from app.models.tarea import MODALIDAD_CLASE, MODALIDAD_EVIDENCIA
from app.services.entregas_instructor import (
    clasificar_aprendices_clase,
    clasificar_aprendices_evaluacion,
)


class ClasificacionEntregasUnidadTest(unittest.TestCase):
    def _aprendiz(self, aid, apellidos):
        return Aprendiz(id=aid, documento=f'100{aid}', nombre='Aprendiz', apellidos=apellidos, ficha_id=1)

    def test_clasifica_en_tres_grupos_y_prioriza_ajustes_en_evaluados(self):
        ap_pendiente = self._aprendiz(1, 'Alvarez')
        ap_sin_entrega = self._aprendiz(2, 'Benitez')
        ap_aprobado = self._aprendiz(3, 'Castro')
        ap_ajustes = self._aprendiz(4, 'Diaz')
        ap_pendiente_estado = self._aprendiz(5, 'Esteban')

        entregas_map = {
            1: Entrega(id=10, tarea_id=1, aprendiz_id=1, calificada=False, estado_revision='pendiente'),
            3: Entrega(id=11, tarea_id=1, aprendiz_id=3, calificada=True, estado_revision='aprobada'),
            4: Entrega(id=12, tarea_id=1, aprendiz_id=4, calificada=True, estado_revision='rechazada'),
            5: Entrega(id=13, tarea_id=1, aprendiz_id=5, calificada=True, estado_revision='pendiente'),
        }

        grupos = clasificar_aprendices_evaluacion(
            [ap_pendiente, ap_sin_entrega, ap_aprobado, ap_ajustes, ap_pendiente_estado],
            entregas_map,
        )

        self.assertEqual([g['clave'] for g in grupos], ['por_evaluar', 'sin_entregar', 'evaluados'])
        self.assertEqual([a.id for a in grupos[0]['aprendices']], [1, 5])
        self.assertEqual([a.id for a in grupos[1]['aprendices']], [2])
        self.assertEqual([a.id for a in grupos[2]['aprendices']], [4, 3])
        self.assertEqual(grupos[2]['aprobadas'], 1)
        self.assertEqual(grupos[2]['ajustes'], 1)
        self.assertTrue(grupos[0]['abierto'])
        self.assertTrue(grupos[1]['abierto'])
        self.assertFalse(grupos[2]['abierto'])

    def test_evaluados_inicia_abierto_si_no_hay_pendientes_o_si_tiene_foco(self):
        ap_aprobado = self._aprendiz(3, 'Castro')
        ap_pendiente = self._aprendiz(1, 'Alvarez')
        entregas_solo_evaluados = {
            3: Entrega(id=11, tarea_id=1, aprendiz_id=3, calificada=True, estado_revision='aprobada'),
        }
        grupos_sin_pendientes = clasificar_aprendices_evaluacion([ap_aprobado], entregas_solo_evaluados)
        self.assertTrue(grupos_sin_pendientes[2]['abierto'])

        entregas_mixtas = {
            1: Entrega(id=10, tarea_id=1, aprendiz_id=1, calificada=False, estado_revision='pendiente'),
            3: Entrega(id=11, tarea_id=1, aprendiz_id=3, calificada=True, estado_revision='aprobada'),
        }
        grupos_con_foco = clasificar_aprendices_evaluacion(
            [ap_pendiente, ap_aprobado], entregas_mixtas, aprendiz_enfocado_id=3
        )
        self.assertTrue(grupos_con_foco[2]['abierto'])

    def test_clasifica_actividad_en_clase_y_respeta_foco(self):
        ap_sin = self._aprendiz(1, 'Alvarez')
        ap_ok = self._aprendiz(2, 'Benitez')
        ap_no_calif = self._aprendiz(3, 'Castro')
        entregas_map = {
            2: Entrega(id=20, tarea_id=2, aprendiz_id=2, calificada=True, estado_revision='aprobada'),
            3: Entrega(id=21, tarea_id=2, aprendiz_id=3, calificada=False, estado_revision='pendiente'),
        }

        grupos = clasificar_aprendices_clase([ap_sin, ap_ok, ap_no_calif], entregas_map)
        self.assertEqual([g['clave'] for g in grupos], ['pendientes_clase', 'aprobados_clase'])
        self.assertEqual([a.id for a in grupos[0]['aprendices']], [1, 3])
        self.assertEqual([a.id for a in grupos[1]['aprendices']], [2])
        self.assertTrue(grupos[0]['abierto'])
        self.assertFalse(grupos[1]['abierto'])

        grupos_foco = clasificar_aprendices_clase(
            [ap_sin, ap_ok], {2: entregas_map[2]}, aprendiz_enfocado_id=2
        )
        self.assertTrue(grupos_foco[1]['abierto'])

        grupos_todos_ok = clasificar_aprendices_clase([ap_ok], {2: entregas_map[2]})
        self.assertTrue(grupos_todos_ok[1]['abierto'])


class EntregasAgrupacionWebTest(unittest.TestCase):
    def setUp(self):
        self.uploads = tempfile.TemporaryDirectory()
        self.app = create_app({
            'TESTING': True,
            'SQLALCHEMY_DATABASE_URI': 'sqlite:///:memory:',
            'SQLALCHEMY_ENGINE_OPTIONS': {},
            'UPLOAD_FOLDER': self.uploads.name,
            'WTF_CSRF_ENABLED': False,
            'RATELIMIT_ENABLED': False,
        })
        self.contexto = self.app.app_context()
        self.contexto.push()
        db.create_all()
        self.cliente = self.app.test_client()

        self.instructor = Instructor(
            nombre='Instructor Prueba',
            correo='instructor@sena.edu.co',
            rol='admin',
        )
        self.instructor.set_password('clave-segura')
        db.session.add(self.instructor)
        db.session.flush()

        self.ficha = Ficha(
            codigo='3100001',
            codigo_ficha='3100001',
            nombre_programa='ADSO',
            instructor_id=self.instructor.id,
            fecha_inicio=date.today() - timedelta(days=10),
            fecha_fin=date.today() + timedelta(days=200),
        )
        db.session.add(self.ficha)
        db.session.flush()
        db.session.add_all([
            ConfiguracionAlertas(ficha_id=self.ficha.id),
            ConfiguracionAlertasComite(ficha_id=self.ficha.id),
            ConfiguracionRanking(ficha_id=self.ficha.id),
            ConfiguracionAseo(ficha_id=self.ficha.id),
        ])

        self.ap_por_evaluar = Aprendiz(
            ficha_id=self.ficha.id, documento='2001', nombre='Zulema', apellidos='Zapata',
        )
        self.ap_sin_entregar = Aprendiz(
            ficha_id=self.ficha.id, documento='2002', nombre='Andrea', apellidos='Acosta',
        )
        self.ap_evaluado = Aprendiz(
            ficha_id=self.ficha.id, documento='2003', nombre='Carlos', apellidos='Becerra',
        )
        db.session.add_all([self.ap_por_evaluar, self.ap_sin_entregar, self.ap_evaluado])
        db.session.flush()

        self.tarea_evidencia = Tarea(
            ficha_id=self.ficha.id,
            instructor_id=self.instructor.id,
            titulo='Taller de modelado',
            modalidad=MODALIDAD_EVIDENCIA,
        )
        self.tarea_clase = Tarea(
            ficha_id=self.ficha.id,
            instructor_id=self.instructor.id,
            titulo='Sustentación en aula',
            modalidad=MODALIDAD_CLASE,
        )
        db.session.add_all([self.tarea_evidencia, self.tarea_clase])
        db.session.flush()

        db.session.add_all([
            Entrega(
                tarea_id=self.tarea_evidencia.id,
                aprendiz_id=self.ap_por_evaluar.id,
                enlace_repositorio='https://example.com/zulema',
                calificada=False,
                estado_revision='pendiente',
            ),
            Entrega(
                tarea_id=self.tarea_evidencia.id,
                aprendiz_id=self.ap_evaluado.id,
                enlace_repositorio='https://example.com/carlos',
                calificada=True,
                calificacion='4.8',
                estado_revision='aprobada',
            ),
            Entrega(
                tarea_id=self.tarea_clase.id,
                aprendiz_id=self.ap_evaluado.id,
                calificada=True,
                estado_revision='aprobada',
                registrada_por_instructor=True,
            ),
        ])
        db.session.commit()

        with self.cliente.session_transaction() as sesion:
            sesion['_user_id'] = str(self.instructor.id)
            sesion['_fresh'] = True

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.contexto.pop()
        self.uploads.cleanup()

    def test_vista_entregas_evidencia_agrupa_en_tres_secciones_ordenadas(self):
        resp = self.cliente.get(f'/instructor/tareas/{self.tarea_evidencia.id}/entregas')
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)

        idx_por_evaluar = html.index('data-entregas-grupo="por_evaluar"')
        idx_sin_entregar = html.index('data-entregas-grupo="sin_entregar"')
        idx_evaluados = html.index('data-entregas-grupo="evaluados"')
        self.assertLess(idx_por_evaluar, idx_sin_entregar)
        self.assertLess(idx_sin_entregar, idx_evaluados)

        idx_card_por_evaluar = html.index(f'id="entrega-aprendiz-{self.ap_por_evaluar.id}"')
        idx_card_sin_entregar = html.index(f'id="entrega-aprendiz-{self.ap_sin_entregar.id}"')
        idx_card_evaluado = html.index(f'id="entrega-aprendiz-{self.ap_evaluado.id}"')
        self.assertTrue(idx_por_evaluar < idx_card_por_evaluar < idx_sin_entregar)
        self.assertTrue(idx_sin_entregar < idx_card_sin_entregar < idx_evaluados)
        self.assertGreater(idx_card_evaluado, idx_evaluados)

        self.assertIn('data-seleccionar-grupo="por_evaluar"', html)
        self.assertIn('data-entregas-chip="por_evaluar"', html)
        self.assertIn('data-entregas-busqueda', html)

    def test_vista_entregas_abre_evaluados_si_aprendiz_enfocado_esta_alli(self):
        resp = self.cliente.get(
            f'/instructor/tareas/{self.tarea_evidencia.id}/entregas?aprendiz_id={self.ap_evaluado.id}'
        )
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        inicio = html.index('data-entregas-grupo="evaluados"')
        etiqueta = html[html.rfind('<details', 0, inicio):html.index('>', inicio) + 1]
        self.assertIn('open', etiqueta)

    def test_vista_actividad_clase_separa_pendientes_y_aprobados(self):
        resp = self.cliente.get(f'/instructor/tareas/{self.tarea_clase.id}/entregas')
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)

        idx_pendientes = html.index('data-entregas-grupo="pendientes_clase"')
        idx_aprobados = html.index('data-entregas-grupo="aprobados_clase"')
        self.assertLess(idx_pendientes, idx_aprobados)

        idx_zulema = html.index('Zulema Zapata')
        idx_carlos = html.index('Carlos Becerra')
        self.assertTrue(idx_pendientes < idx_zulema < idx_aprobados)
        self.assertGreater(idx_carlos, idx_aprobados)

    def test_vista_grupal_no_se_altera(self):
        grupo = Grupo(ficha_id=self.ficha.id, nombre='Equipo Uno', activo=True)
        db.session.add(grupo)
        db.session.flush()
        grupo.aprendices.append(self.ap_por_evaluar)
        tarea_grupal = Tarea(
            ficha_id=self.ficha.id,
            instructor_id=self.instructor.id,
            titulo='Trabajo colaborativo',
            modalidad=MODALIDAD_EVIDENCIA,
            es_grupal=True,
            grupos=[grupo],
        )
        db.session.add(tarea_grupal)
        db.session.commit()

        resp = self.cliente.get(f'/instructor/tareas/{tarea_grupal.id}/entregas')
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn('Equipo Uno', html)
        self.assertNotIn('data-entregas-grupo="por_evaluar"', html)
