"""Pruebas de analítica, gráficos, enlaces cruzados y perfil unificado del aprendiz."""

import json
import re
import secrets
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

from app import create_app, db
from app.models import Aprendiz, Ficha, Instructor
from app.models.asistencia import RegistroAsistencia, SesionAsistencia
from app.models.grupo import Grupo
from app.models.juicio import JuicioEvaluativo
from app.models.observador import NotaObservador
from app.models.ranking import PuntajeHistorico
from app.models.tarea import Entrega, Tarea
from app.services.historial_aprendiz_datos import (
    calcular_promedios_ficha,
    construir_datos_graficos_historial,
    diagnostico_integral_aprendiz,
)


class HistorialDatosPurosTest(unittest.TestCase):
    def test_calcular_promedios_ficha_vacio_y_con_datos(self):
        vacio = calcular_promedios_ficha([])
        self.assertIsNone(vacio['puntaje_total'])
        promedios = calcular_promedios_ficha([
            {'puntaje_total': 80, 'porcentaje_aprobados': 90, 'porcentaje_asistencia': 100, 'porcentaje_evidencias': 70},
            {'puntaje_total': 60, 'porcentaje_aprobados': 50, 'porcentaje_asistencia': 80, 'porcentaje_evidencias': 50},
        ])
        self.assertEqual(promedios['puntaje_total'], 70.0)
        self.assertEqual(promedios['porcentaje_aprobados'], 70.0)
        self.assertEqual(promedios['porcentaje_asistencia'], 90.0)
        self.assertEqual(promedios['porcentaje_evidencias'], 60.0)

    def test_construir_datos_graficos_y_diagnostico(self):
        stats_juicios = {'pct_total': 55}
        tareas_resumen = {'total': 4, 'a_tiempo': 1, 'retrasos': 1, 'correcciones': 1, 'pendientes': 0, 'vencidas': 1, 'pct_a_tiempo': 25}
        resumen_tipos = {
            'tecnica': {'pct_raps': 60, 'aprobados_raps': 3, 'total_raps': 5},
            'transversal': {'pct_raps': 50, 'aprobados_raps': 1, 'total_raps': 2},
            'ingles': {'pct_raps': 0, 'aprobados_raps': 0, 'total_raps': 0},
        }
        curva = {
            'tiene_datos': True,
            'puntaje_actual': 62.0,
            'supera_meta': False,
            'tendencia': 'descendente',
            'tendencia_icono': '↘️',
            'puntos': [{'fecha_str': '01/10/2026', 'puntaje': 62.0, 'asistencia': 80.0, 'evidencias': 50.0, 'juicios': 55.0}],
        }
        graficos = construir_datos_graficos_historial(
            filas_ranking=[{'puntaje_total': 75, 'porcentaje_aprobados': 80, 'porcentaje_asistencia': 90, 'porcentaje_evidencias': 70}],
            ranking_propio={'puntaje_total': 62.0},
            stats_juicios=stats_juicios,
            pct_asistencia=80.0,
            tareas_resumen=tareas_resumen,
            resumen_tipos=resumen_tipos,
            asistencia_mensual=[('2026-10', {'asistio': 3, 'tardanzas': 1, 'justificadas': 0, 'faltas': 1})],
            curva_rendimiento=curva,
        )
        self.assertTrue(graficos['curva']['disponible'])
        self.assertEqual(graficos['curva']['promedio_ficha'], 75.0)
        self.assertEqual(graficos['pilares']['aprendiz'], [55.0, 80.0, 25.0, 62.0])
        self.assertEqual(graficos['asistencia']['etiquetas'], ['2026-10'])
        self.assertEqual(graficos['tareas']['valores'], [1, 1, 1, 0, 1])

        diag_alerta = diagnostico_integral_aprendiz(
            stats_juicios={'total': 5, 'pct_total': 40},
            pct_asistencia=55.0,
            tareas_resumen=tareas_resumen,
            seguimiento_resumen={'alertas_rojas': 1, 'planes_vencidos': 0},
            curva_rendimiento=curva,
            faltas_injustificadas=4,
        )
        self.assertEqual(diag_alerta['nivel'], 'danger')

        diag_ok = diagnostico_integral_aprendiz(
            stats_juicios={'total': 5, 'pct_total': 90},
            pct_asistencia=95.0,
            tareas_resumen={'vencidas': 0, 'correcciones': 0},
            seguimiento_resumen={'alertas_rojas': 0, 'planes_vencidos': 0},
            curva_rendimiento={'tiene_datos': True, 'supera_meta': True, 'tendencia': 'ascendente', 'tendencia_icono': '↗️'},
            faltas_injustificadas=0,
        )
        self.assertEqual(diag_ok['nivel'], 'success')


class HistorialYPerfilIntegracionTest(unittest.TestCase):
    def setUp(self):
        self.temporal = tempfile.TemporaryDirectory()
        self.app = create_app({
            'TESTING': True,
            'SQLALCHEMY_DATABASE_URI': 'sqlite:///:memory:',
            'SQLALCHEMY_ENGINE_OPTIONS': {},
            'WTF_CSRF_ENABLED': False,
            'RATELIMIT_ENABLED': False,
            'SECRET_KEY': secrets.token_hex(16),
            'UPLOAD_FOLDER': self.temporal.name,
        })
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.create_all()

        self.instructor = Instructor(nombre='Instructor Guía', correo='guia@sena.edu.co')
        self.instructor.set_password(secrets.token_urlsafe(16))
        db.session.add(self.instructor)
        db.session.flush()

        self.ficha = Ficha(codigo='290011', nombre_programa='Análisis y Desarrollo de Software', instructor_id=self.instructor.id)
        db.session.add(self.ficha)
        db.session.flush()

        self.aprendiz = Aprendiz(
            documento='100200300', nombre='Camila', apellidos='Arias',
            correo='camila@soy.sena.edu.co', ficha_id=self.ficha.id,
        )
        self.aprendiz_2 = Aprendiz(
            documento='100200301', nombre='Mateo', apellidos='Becerra', ficha_id=self.ficha.id,
        )
        db.session.add_all([self.aprendiz, self.aprendiz_2])
        db.session.flush()

        self.grupo = Grupo(ficha_id=self.ficha.id, nombre='Escuadrón Alfa', activo=True)
        self.grupo.aprendices.extend([self.aprendiz, self.aprendiz_2])
        db.session.add(self.grupo)
        db.session.flush()

        self.tarea_ind = Tarea(
            ficha_id=self.ficha.id, instructor_id=self.instructor.id,
            titulo='API REST Flask', fecha_limite=datetime.utcnow() + timedelta(days=2),
        )
        self.tarea_grp = Tarea(
            ficha_id=self.ficha.id, instructor_id=self.instructor.id,
            titulo='Arquitectura Modular', es_grupal=True,
            fecha_limite=datetime.utcnow() + timedelta(days=3),
        )
        self.tarea_grp.grupos.append(self.grupo)
        db.session.add_all([self.tarea_ind, self.tarea_grp])
        db.session.flush()

        self.entrega = Entrega(
            tarea_id=self.tarea_ind.id, aprendiz_id=self.aprendiz.id,
            enlace_repositorio='https://github.com/camila/api-rest',
        )
        db.session.add(self.entrega)

        soporte_path = Path(self.temporal.name) / 'justificaciones' / 'soporte_test.txt'
        soporte_path.parent.mkdir(parents=True, exist_ok=True)
        soporte_path.write_text('Excusa médica de prueba', encoding='utf-8')

        sesion = SesionAsistencia(ficha_id=self.ficha.id, fecha=date(2026, 10, 5))
        db.session.add(sesion)
        db.session.flush()
        self.registro_soporte = RegistroAsistencia(
            sesion_id=sesion.id, aprendiz_id=self.aprendiz.id,
            estado='EXCUSA_MEDICA', causal_justificacion='CITA_MEDICA',
            soporte_url='justificaciones/soporte_test.txt',
        )
        db.session.add(self.registro_soporte)
        db.session.add(PuntajeHistorico(
            ficha_id=self.ficha.id, aprendiz_id=self.aprendiz.id,
            fecha_corte=date(2026, 10, 1), puntaje_total=82.5,
            puntaje_asistencia=90.0, puntaje_evidencias=80.0, puntaje_juicios=75.0, posicion=1,
        ))
        db.session.add(JuicioEvaluativo(
            ficha_id=self.ficha.id, aprendiz_id=self.aprendiz.id,
            competencia='Construir el sistema que cumpla con los requisitos',
            resultado_aprendizaje='Codificar módulos de software',
            juicio='APROBADO', tipo_competencia='tecnica',
            fecha_juicio=date(2026, 10, 2),
        ))
        db.session.commit()

        self.client_inst = self.app.test_client()
        with self.client_inst.session_transaction() as s:
            s['_user_id'] = str(self.instructor.id)
            s['_fresh'] = True

        self.client_ap = self.app.test_client()
        with self.client_ap.session_transaction() as s:
            s['aprendiz_documento'] = self.aprendiz.documento
            s['aprendiz_ficha_id'] = self.ficha.id

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        db.engine.dispose()
        self.ctx.pop()
        self.temporal.cleanup()

    def test_historial_incluye_graficos_accesos_tareas_grupales_y_soporte(self):
        resp = self.client_inst.get(f'/instructor/fichas/{self.ficha.id}/aprendices/{self.aprendiz.id}/historial')
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        for canvas_id in (
            'chart-curva-rendimiento', 'chart-pilares-radar',
            'chart-asistencia-mensual', 'chart-tareas-distribucion', 'chart-competencias-tipo',
        ):
            self.assertIn(canvas_id, html)
        match_json = re.search(r'<script type="application/json" id="historial-charts-data">(.*?)</script>', html, re.S)
        self.assertIsNotNone(match_json)
        datos = json.loads(match_json.group(1))
        self.assertTrue(datos['curva']['disponible'])
        self.assertIn('Escuadrón Alfa', html)
        self.assertIn('Arquitectura Modular', html)
        self.assertIn(f'/instructor/tareas/{self.tarea_ind.id}/entregas?aprendiz_id={self.aprendiz.id}#entrega-aprendiz-{self.aprendiz.id}', html)
        self.assertIn(f'/instructor/asistencia/{self.registro_soporte.id}/soporte', html)
        self.assertIn('report-learner-switcher', html)

        resp_soporte = self.client_inst.get(f'/instructor/asistencia/{self.registro_soporte.id}/soporte')
        self.assertEqual(resp_soporte.status_code, 200)
        self.assertIn(b'Excusa', resp_soporte.data)

    def test_entregas_enfoca_al_aprendiz_y_acciones_rapidas_vuelven_al_historial(self):
        resp_ent = self.client_inst.get(f'/instructor/tareas/{self.tarea_ind.id}/entregas?aprendiz_id={self.aprendiz.id}')
        self.assertEqual(resp_ent.status_code, 200)
        html_ent = resp_ent.get_data(as_text=True)
        self.assertIn(f'id="entrega-aprendiz-{self.aprendiz.id}"', html_ent)
        self.assertIn('is-focused-learner', html_ent)
        self.assertIn('Volver al historial del aprendiz', html_ent)

        url_hist = f'/instructor/fichas/{self.ficha.id}/aprendices/{self.aprendiz.id}/historial'
        resp_grade = self.client_inst.post(
            f'/instructor/entregas/{self.entrega.id}/calificar',
            data={'calificacion': '4.8', 'estado_revision': 'aprobada', 'feedback': 'Excelente trabajo', 'next': f'{url_hist}#report-tasks'},
            follow_redirects=False,
        )
        self.assertEqual(resp_grade.status_code, 302)
        self.assertTrue(resp_grade.location.endswith(f'{url_hist}#report-tasks'))
        self.assertEqual(db.session.get(Entrega, self.entrega.id).calificacion, '4.8')

        resp_obs = self.client_inst.post(
            f'/instructor/fichas/{self.ficha.id}/observador',
            data={
                'aprendiz_id': self.aprendiz.id, 'tipo': 'positiva',
                'categoria': 'academico', 'fecha': '2026-10-05',
                'descripcion': 'Sustentación clara de su módulo.', 'next': f'{url_hist}#report-followup',
            },
            follow_redirects=False,
        )
        self.assertEqual(resp_obs.status_code, 302)
        self.assertTrue(resp_obs.location.endswith(f'{url_hist}#report-followup'))
        self.assertEqual(NotaObservador.query.filter_by(aprendiz_id=self.aprendiz.id).count(), 1)

    # ---- Calificación múltiple desde el historial ----
    def _preparar_entregas_lote(self):
        entrega_grupo = Entrega(
            tarea_id=self.tarea_grp.id, aprendiz_id=self.aprendiz_2.id, grupo_id=self.grupo.id,
            enlace_repositorio='https://github.com/alfa/arquitectura',
        )
        entrega_ajena = Entrega(
            tarea_id=self.tarea_ind.id, aprendiz_id=self.aprendiz_2.id,
            enlace_repositorio='https://github.com/mateo/api-rest',
        )
        db.session.add_all([entrega_grupo, entrega_ajena])
        db.session.commit()
        return entrega_grupo, entrega_ajena

    def _url_lote(self):
        return f'/instructor/fichas/{self.ficha.id}/aprendices/{self.aprendiz.id}/evaluar-evidencias'

    def _url_historial(self):
        return f'/instructor/fichas/{self.ficha.id}/aprendices/{self.aprendiz.id}/historial'

    def test_historial_renderiza_controles_de_agrupacion_y_calificacion_multiple(self):
        entrega_grupo, _ = self._preparar_entregas_lote()
        html = self.client_inst.get(self._url_historial()).get_data(as_text=True)
        self.assertIn('id="form-evaluar-evidencias"', html)
        self.assertIn(f'action="{self._url_lote()}"', html)
        self.assertIn('data-task-group-by', html)
        self.assertIn('data-task-sort', html)
        self.assertIn('data-task-view="lista"', html)
        self.assertIn('js/historial_evidencias.js', html)
        self.assertIn(f'data-entrega-id="{self.entrega.id}"', html)
        self.assertIn(f'data-entrega-id="{entrega_grupo.id}"', html)
        self.assertIn(f'name="calificacion_{entrega_grupo.id}"', html)
        self.assertIn('La nota se aplica a todo el equipo «Escuadrón Alfa»', html)

    def test_califica_varias_evidencias_individual_y_grupal_en_un_envio(self):
        entrega_grupo, _ = self._preparar_entregas_lote()
        resp = self.client_inst.post(self._url_lote(), data={
            'entrega_ids': [str(self.entrega.id), str(entrega_grupo.id)],
            f'calificacion_{self.entrega.id}': '4.5',
            f'estado_revision_{self.entrega.id}': 'aprobada',
            f'feedback_{self.entrega.id}': 'Buen manejo de rutas',
            f'calificacion_{entrega_grupo.id}': '3.2',
            f'estado_revision_{entrega_grupo.id}': 'rechazada',
            f'feedback_{entrega_grupo.id}': 'Falta el diagrama',
        })
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(resp.location.endswith(f'{self._url_historial()}#report-tasks'))
        individual = db.session.get(Entrega, self.entrega.id)
        grupal = db.session.get(Entrega, entrega_grupo.id)
        self.assertEqual((individual.calificacion, individual.estado_revision, individual.feedback), ('4.5', 'aprobada', 'Buen manejo de rutas'))
        self.assertEqual((grupal.calificacion, grupal.estado_revision, grupal.feedback), ('3.2', 'rechazada', 'Falta el diagrama'))
        self.assertTrue(individual.calificada and grupal.calificada)
        self.assertEqual(individual.revisada_por_id, self.instructor.id)
        with self.client_inst.session_transaction() as s:
            mensajes = [m for _c, m in s.get('_flashes', [])]
        self.assertIn('Se calificaron 2 evidencia(s), 1 de ellas grupales.', mensajes)

    def test_lote_rechaza_entrega_de_otro_aprendiz_sin_guardar_nada(self):
        _, entrega_ajena = self._preparar_entregas_lote()
        resp = self.client_inst.post(self._url_lote(), data={
            'entrega_ids': [str(self.entrega.id), str(entrega_ajena.id)],
            f'calificacion_{self.entrega.id}': '5',
            f'calificacion_{entrega_ajena.id}': '5',
        })
        self.assertEqual(resp.status_code, 302)
        self.assertIsNone(db.session.get(Entrega, self.entrega.id).calificacion)
        self.assertIsNone(db.session.get(Entrega, entrega_ajena.id).calificacion)

    def test_lote_es_atomico_si_falta_una_nota(self):
        entrega_grupo, _ = self._preparar_entregas_lote()
        resp = self.client_inst.post(self._url_lote(), data={
            'entrega_ids': [str(self.entrega.id), str(entrega_grupo.id)],
            f'calificacion_{self.entrega.id}': '4.0',
            f'calificacion_{entrega_grupo.id}': '  ',
        })
        self.assertEqual(resp.status_code, 302)
        self.assertIsNone(db.session.get(Entrega, self.entrega.id).calificacion)
        with self.client_inst.session_transaction() as s:
            mensajes = ' '.join(m for _c, m in s.get('_flashes', []))
        self.assertIn('«Arquitectura Modular»: La nota es obligatoria.', mensajes)

    def test_lote_sin_seleccion_y_entrega_inexistente(self):
        resp = self.client_inst.post(self._url_lote(), data={})
        self.assertTrue(resp.location.endswith('#report-tasks'))
        with self.client_inst.session_transaction() as s:
            mensajes = [m for _c, m in s.pop('_flashes', [])]
        self.assertIn('Selecciona al menos una evidencia para calificar.', mensajes)
        self.client_inst.post(self._url_lote(), data={'entrega_ids': ['999999'], 'calificacion_999999': '5'})
        with self.client_inst.session_transaction() as s:
            mensajes = ' '.join(m for _c, m in s.get('_flashes', []))
        self.assertIn('No se guardó ningún cambio', mensajes)

    def test_lote_niega_a_instructor_sin_acceso_a_la_ficha(self):
        intruso = Instructor(nombre='Instructor Ajeno', correo='ajeno@sena.edu.co')
        intruso.set_password(secrets.token_urlsafe(16))
        db.session.add(intruso)
        db.session.commit()
        cliente = self.app.test_client()
        with cliente.session_transaction() as s:
            s['_user_id'] = str(intruso.id)
            s['_fresh'] = True
        resp = cliente.post(self._url_lote(), data={
            'entrega_ids': [str(self.entrega.id)], f'calificacion_{self.entrega.id}': '5',
        })
        self.assertEqual(resp.status_code, 302)
        self.assertNotIn('#report-tasks', resp.location)
        self.assertIsNone(db.session.get(Entrega, self.entrega.id).calificacion)

    def test_panel_aprendiz_mi_perfil_y_actualizacion_contacto(self):
        resp_panel = self.client_ap.get(f'/aprendiz/{self.ficha.id}/panel')
        self.assertEqual(resp_panel.status_code, 200)
        html = resp_panel.get_data(as_text=True)
        self.assertIn('id="seccion-mi-perfil"', html)
        self.assertIn('Mi perfil de aprendiz', html)
        # Regla inviolable: nunca exponer el documento en el panel del aprendiz.
        self.assertNotIn(self.aprendiz.documento, html)

        resp_post = self.client_ap.post(
            f'/aprendiz/{self.ficha.id}/perfil/contacto',
            data={'correo': 'camila.nueva@soy.sena.edu.co'},
            follow_redirects=False,
        )
        self.assertEqual(resp_post.status_code, 302)
        self.assertEqual(db.session.get(Aprendiz, self.aprendiz.id).correo, 'camila.nueva@soy.sena.edu.co')

        resp_bad = self.client_ap.post(
            f'/aprendiz/{self.ficha.id}/perfil/contacto',
            data={'correo': 'correo-invalido'},
            follow_redirects=False,
        )
        self.assertEqual(resp_bad.status_code, 302)
        self.assertEqual(db.session.get(Aprendiz, self.aprendiz.id).correo, 'camila.nueva@soy.sena.edu.co')


if __name__ == '__main__':
    unittest.main()
