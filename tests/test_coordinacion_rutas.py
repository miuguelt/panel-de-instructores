"""Rutas de programación y equipos: perspectivas, disponibilidad, tramos, permisos y gestión de equipos."""

import unittest
from datetime import date

from werkzeug.datastructures import MultiDict

from app import create_app, db
from app.models import AsignacionProgramacion, EquipoEjecutor, Ficha, FichaCompetenciaProgramacion, Instructor
from app.services import programacion_instructores as pi

COMP = 'Desarrollar la solución de software'


class BaseRutas(unittest.TestCase):
    def setUp(self):
        self.app = create_app({
            'TESTING': True, 'SQLALCHEMY_DATABASE_URI': 'sqlite:///:memory:',
            'SQLALCHEMY_ENGINE_OPTIONS': {}, 'WTF_CSRF_ENABLED': False, 'RATELIMIT_ENABLED': False,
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
        self.admin = self._inst('Andrés Admin', 'admin', None, 'admin')
        self.lider = self._inst('Lina Líder', 'lider', self.sistemas)
        self.ana = self._inst('Ana Sistemas', 'ana', self.sistemas)
        self.beto = self._inst('Beto Agrícola', 'beto', self.agricola)
        self.sistemas.lider_id = self.lider.id
        self.ficha_sis = Ficha(codigo='2900001', codigo_programa='228118', nombre_programa='ADSO', instructor_id=self.ana.id)
        self.ficha_agr = Ficha(codigo='2900002', codigo_programa='723100', nombre_programa='Agropecuaria', instructor_id=self.beto.id)
        db.session.add_all([self.ficha_sis, self.ficha_agr])
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def _inst(self, nombre, usuario, equipo, rol='colaborador'):
        inst = Instructor(nombre=nombre, correo=f'{usuario}@sena.edu.co', rol=rol,
                          equipo_id=equipo.id if equipo else None)
        inst.set_password('Clave123!')
        db.session.add(inst)
        db.session.flush()
        return inst

    def entrar(self, instructor):
        with self.client.session_transaction() as sess:
            sess['_user_id'] = f'{instructor.id}:1'
            sess['_fresh'] = True

    def form(self, **cambios):
        datos = {
            'instructor_id': self.ana.id, 'ficha_id': self.ficha_sis.id, 'competencia': COMP,
            'modo': 'semanas', 'fecha_inicio': '2026-11-16', 'fecha_fin': '2026-11-21',
            'dias_semana': ['0', '1', '2', '3', '4'], 'jornada': 'manana',
            'vista': 'semana', 'fecha': '2026-11-16', 'equipo': '',
        }
        datos.update(cambios)
        return datos

    def texto(self, respuesta):
        return respuesta.get_data(as_text=True)


class CalendarioTest(BaseRutas):
    def test_anonimo_va_al_login(self):
        respuesta = self.client.get('/programacion/')
        self.assertEqual(respuesta.status_code, 302)
        self.assertIn('/login', respuesta.headers['Location'])

    def test_instructor_sin_equipo_liderado_ve_su_semana(self):
        self.entrar(self.ana)
        respuesta = self.client.get('/programacion/')
        self.assertEqual(respuesta.status_code, 302)
        self.assertIn('/programacion/mia', respuesta.headers['Location'])
        pi.guardar_asignacion(self.form(), None)
        html = self.texto(self.client.get('/programacion/mia?fecha=2026-11-18'))
        self.assertIn('Semana del 16 al 21 de noviembre de 2026', html)
        self.assertIn(COMP, html)
        self.assertNotIn('data-prg-programar', html)
        self.assertIn('Programado', html)

    def test_mi_semana_vacia(self):
        self.entrar(self.beto)
        html = self.texto(self.client.get('/programacion/mia?fecha=2026-11-18'))
        self.assertIn('No tienes asignaciones pendientes', html)
        self.assertIn('Sin programación', html)

    def test_coordinacion_ve_perspectiva_general_y_equipos_semanal(self):
        pi.guardar_asignacion(self.form(), None)
        self.entrar(self.coord)

        html_general = self.texto(self.client.get('/programacion/?fecha=2026-11-18'))
        for texto in (
            'Noviembre de 2026', 'Alertas de instructores del mes',
            'Fichas con semanas descubiertas', 'Resumen semanal por equipo ejecutor',
            'Resumen semanal por programa de formación', 'Programar instructor', 'Equipos',
        ):
            self.assertIn(texto, html_general)

        html_semana = self.texto(self.client.get('/programacion/?vista=semana&fecha=2026-11-18'))
        for texto in (
            'Sistemas', 'Agrícola', 'Sin equipo asignado', 'por programar',
            'Beto Agrícola', 'Festivo', 'role="progressbar"', 'Programar instructor', 'Equipos',
        ):
            self.assertIn(texto, html_semana)
        self.assertIn('data-prg-editar', html_semana)
        self.assertNotIn('De otro equipo', html_semana)

    def test_cuatro_perspectivas_y_filtros(self):
        # S2 completa (L-S) -> bloqueado; S3 parcial (L-X) -> parcial con días hábiles L-V libres (J-V: 3,4).
        pi.guardar_asignacion(self.form(
            fecha_inicio='2026-11-09', fecha_fin='2026-11-14',
            dias_semana=['0', '1', '2', '3', '4', '5'],
        ), None)
        pi.guardar_asignacion(self.form(dias_semana=['0', '1', '2']), None)
        self.entrar(self.coord)

        html_eq = self.texto(self.client.get(
            f'/programacion/?vista=mes&perspectiva=equipos&fecha=2026-11-18&equipo={self.agricola.id}',
        ))
        self.assertIn('Noviembre de 2026', html_eq)
        self.assertIn('Beto Agrícola', html_eq)
        self.assertNotIn('Ana Sistemas</span>', html_eq)
        self.assertIn('prg-tabla--mes', html_eq)
        self.assertIn('+ S1', html_eq)

        html_prog = self.texto(self.client.get(
            '/programacion/?vista=mes&perspectiva=programas&fecha=2026-11-18&programa=ADSO',
        ))
        self.assertIn('Ficha 2900001', html_prog)
        self.assertIn('Sin cubrir', html_prog)
        self.assertNotIn('Ficha 2900002', html_prog)
        self.assertIn('<option value="Agropecuaria"', html_prog)

        html_jor = self.texto(self.client.get(
            '/programacion/?vista=mes&perspectiva=jornadas&fecha=2026-11-18&jornada=manana',
        ))
        self.assertIn('Disponibilidad por jornada', html_jor)
        self.assertIn('Bloqueado · Ficha 2900001', html_jor)
        self.assertIn('prg-carril--parcial', html_jor)
        self.assertIn('Parcial · Ficha 2900001', html_jor)
        self.assertIn('Completar</button>', html_jor)
        self.assertIn('data-dias="3,4"', html_jor)
        self.assertIn('name="jornada_filtro" value="manana"', html_jor)
        self.assertIn('Mañana:', html_jor)
        self.assertNotIn('Tarde:', html_jor)

    def test_parametros_invalidos_usan_valores_por_defecto(self):
        self.entrar(self.coord)
        respuesta = self.client.get('/programacion/?vista=anio&perspectiva=otra&fecha=ayer&equipo=x&jornada=madrugada')
        self.assertEqual(respuesta.status_code, 200)
        html = self.texto(respuesta)
        self.assertIn(f'de {date.today().year}', html)
        self.assertIn('Alertas de instructores del mes', html)

    def test_sin_alertas_muestra_estado_vacio(self):
        self.entrar(self.lider)
        for inst in (self.ana, self.lider):
            pi.guardar_asignacion(self.form(instructor_id=inst.id), None)
        html = self.texto(self.client.get('/programacion/?vista=semana&perspectiva=general&fecha=2026-11-18'))
        self.assertIn('Todos tienen programación', html)
        html_eq = self.texto(self.client.get('/programacion/?vista=semana&perspectiva=equipos&fecha=2026-11-18'))
        self.assertNotIn('por programar</span>', html_eq)

    def test_lider_ve_su_equipo_externos_y_fichas_propias(self):
        pi.guardar_asignacion(self.form(instructor_id=self.beto.id, competencia='Ética'), None)
        pi.guardar_asignacion(self.form(instructor_id=self.beto.id, ficha_id=self.ficha_agr.id,
                                        competencia='Riego', jornada='tarde'), None)
        self.entrar(self.lider)
        html = self.texto(self.client.get('/programacion/?vista=semana&fecha=2026-11-18'))
        self.assertIn('Lina Líder', html)
        self.assertIn('De otro equipo', html)
        self.assertNotIn('Equipos</span>', html)
        self.assertEqual(html.count('data-prg-editar'), 4)
        self.assertIn('Riego', html)

        html_prog = self.texto(self.client.get('/programacion/?vista=mes&perspectiva=programas&fecha=2026-11-18'))
        self.assertIn('2900001', html_prog)
        self.assertNotIn('Ficha 2900002', html_prog)

        html_filtro = self.texto(self.client.get(
            f'/programacion/?vista=mes&perspectiva=programas&fecha=2026-11-18&equipo={self.sistemas.id}',
        ))
        self.assertIn('2900001', html_filtro)

        # Colaborador sin equipos liderados no tiene fichas visibles.
        from app.routes.programacion_soporte import fichas_visibles
        with self.app.test_request_context('/programacion/'):
            from flask_login import login_user
            login_user(self.ana)
            self.assertEqual(fichas_visibles(), [])

    def test_coordinacion_con_equipo_vacio_invita_a_ir_a_equipos(self):
        vacio = EquipoEjecutor(nombre='Contabilidad')
        db.session.add(vacio)
        db.session.commit()
        self.entrar(self.coord)
        html_eq = self.texto(self.client.get(f'/programacion/?perspectiva=equipos&equipo={vacio.id}'))
        self.assertIn('Aún no hay instructores para mostrar', html_eq)
        self.assertIn('Ir a equipos', html_eq)
        html_gen = self.texto(self.client.get(f'/programacion/?equipo={vacio.id}'))
        self.assertIn('Sin equipos para resumir', html_gen)

    def test_lider_de_equipo_vacio_ve_mensaje(self):
        vacio = EquipoEjecutor(nombre='Contabilidad', lider_id=self.beto.id)
        db.session.add(vacio)
        self.agricola.lider_id = None
        db.session.commit()
        self.beto.equipo_id = None
        db.session.commit()
        self.entrar(self.beto)
        html = self.texto(self.client.get('/programacion/?perspectiva=equipos'))
        self.assertIn('Tu equipo aún no tiene instructores', html)

    def test_mi_equipo_en_semana_y_mes_es_solo_lectura(self):
        pi.guardar_asignacion(self.form(), None)
        self.entrar(self.ana)
        html_sem = self.texto(self.client.get('/programacion/equipo?fecha=2026-11-18'))
        self.assertIn('Semana del 16 al 21 de noviembre de 2026', html_sem)
        self.assertIn(COMP, html_sem)
        self.assertNotIn('data-prg-programar', html_sem)

        html_mes = self.texto(self.client.get('/programacion/equipo?vista=mes&fecha=2026-11-18'))
        self.assertIn('Noviembre de 2026', html_mes)
        self.assertIn('prg-tabla--mes', html_mes)
        self.assertIn('S1', html_mes)
        self.assertNotIn('prg-perspectiva-tab', html_mes)
        self.assertNotIn('data-prg-programar', html_mes)
        self.assertNotIn('data-prg-editar', html_mes)

    def test_contador_de_alertas_en_el_menu(self):
        self.entrar(self.coord)
        html = self.texto(self.client.get('/programacion/'))
        self.assertIn('instructores con días sin programar', html)
        self.entrar(self.ana)
        html = self.texto(self.client.get('/programacion/mia'))
        self.assertNotIn('instructores con días sin programar', html)

    def test_competencias_de_ficha_json(self):
        pi.guardar_asignacion(self.form(), None)
        self.entrar(self.coord)
        self.assertEqual(self.client.get(f'/programacion/fichas/{self.ficha_sis.id}/competencias').get_json(),
                         [{'nombre': COMP, 'tipo': 'tecnica', 'transversal': False}])
        self.assertEqual(self.client.get('/programacion/fichas/999/competencias').status_code, 404)
        self.entrar(self.ana)
        self.assertEqual(self.client.get(f'/programacion/fichas/{self.ficha_sis.id}/competencias').status_code, 403)

    def test_disponibilidad_json_permisos_y_validaciones(self):
        self.assertEqual(self.client.get('/programacion/disponibilidad').status_code, 302)
        self.entrar(self.ana)
        self.assertEqual(self.client.get('/programacion/disponibilidad').status_code, 403)

        asig = pi.guardar_asignacion(self.form(), None)
        self.entrar(self.coord)

        # Lista de días separada por comas: detecta choque de Ana y apoyo requerido de Beto.
        resp = self.client.get(
            f'/programacion/disponibilidad?fecha_inicio=2026-11-16&fecha_fin=2026-11-21'
            f'&dias_semana=0,1,2,3,4&jornada=manana&ficha_id={self.ficha_sis.id}'
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(data['valido'])
        self.assertEqual(data['dias_habiles'], 4)
        self.assertEqual(data['instructores'][str(self.ana.id)]['estado'], 'bloqueado')
        self.assertFalse(data['instructores'][str(self.ana.id)]['bloqueo_equipo_tecnica'])
        self.assertIn('2900001', data['instructores'][str(self.ana.id)]['resumen'])
        self.assertTrue(data['instructores'][str(self.beto.id)]['requiere_apoyo_transversal'])
        self.assertIn(self.ana.id, data['bloqueados'])
        self.assertIn(self.beto.id, data['disponibles'])

        # Parámetros repetidos + competencia técnica + excluir_id.
        resp_tec = self.client.get(
            f'/programacion/disponibilidad?fecha_inicio=2026-11-16&fecha_fin=2026-11-21'
            f'&dias_semana=1&dias_semana=2&jornada=manana&ficha_id={self.ficha_sis.id}'
            f'&competencia={COMP}&excluir_id={asig.id}'
        )
        data_tec = resp_tec.get_json()
        self.assertEqual(data_tec['instructores'][str(self.ana.id)]['estado'], 'disponible')
        self.assertTrue(data_tec['instructores'][str(self.beto.id)]['bloqueo_equipo_tecnica'])

        # Parámetros inválidos devuelven valido=False con HTTP 200.
        resp_inv = self.client.get(
            '/programacion/disponibilidad?fecha_inicio=2026-11-21&fecha_fin=2026-11-16&dias_semana=&jornada=manana'
        )
        self.assertEqual(resp_inv.status_code, 200)
        inv = resp_inv.get_json()
        self.assertFalse(inv['valido'])
        self.assertEqual(inv['instructores'], {})
        self.assertIn('anterior a la de inicio', inv['error'])


class AsignacionesTest(BaseRutas):
    def test_coordinacion_crea_y_sincroniza_y_admite_competencia_vacia(self):
        self.entrar(self.coord)
        respuesta = self.client.post('/programacion/asignaciones', data=self.form(), follow_redirects=True)
        self.assertIn('Programaste a Ana Sistemas en la ficha 2900001', self.texto(respuesta))
        asig = AsignacionProgramacion.query.one()
        self.assertEqual(asig.creado_por_id, self.coord.id)
        self.assertEqual(FichaCompetenciaProgramacion.query.one().fecha_fin, date(2026, 11, 21))

        sin_comp = self.client.post(
            '/programacion/asignaciones',
            data=self.form(competencia='', jornada='tarde'),
            follow_redirects=True,
        )
        self.assertIn('Programaste a Ana Sistemas en la ficha 2900001', self.texto(sin_comp))
        self.assertEqual(AsignacionProgramacion.query.count(), 2)

    def test_redireccion_conserva_vista_perspectiva_equipo_programa_y_jornada_filtro(self):
        self.entrar(self.coord)
        respuesta = self.client.post(
            '/programacion/asignaciones',
            data=self.form(
                vista='mes', perspectiva='programas',
                equipo=str(self.sistemas.id), programa='ADSO',
            ),
        )
        loc = respuesta.headers['Location']
        self.assertIn('vista=mes', loc)
        self.assertIn('perspectiva=programas', loc)
        self.assertIn(f'equipo={self.sistemas.id}', loc)
        self.assertIn('programa=ADSO', loc)
        self.assertNotIn('jornada=manana', loc)

        resp_jf = self.client.post(
            '/programacion/asignaciones',
            data=self.form(jornada='tarde', jornada_filtro='noche'),
        )
        self.assertIn('jornada=noche', resp_jf.headers['Location'])

        asig = AsignacionProgramacion.query.filter_by(jornada='tarde').first()
        r_lib = self.client.post(
            f'/programacion/asignaciones/{asig.id}/liberar-tramo',
            data={'fecha_desde': '2026-11-17', 'fecha_hasta': '2026-11-17', 'vista': 'mes', 'jornada_filtro': 'noche'},
            headers={'Accept': 'application/json'},
        )
        self.assertIn('jornada=noche', r_lib.get_json()['redirect'])

        r_del = self.client.post(
            f'/programacion/asignaciones/{asig.id}/eliminar',
            data={'vista': 'mes', 'perspectiva': 'jornadas', 'jornada_filtro': 'noche'},
        )
        self.assertIn('jornada=noche', r_del.headers['Location'])

    def test_entrada_vacia_e_invalida_muestran_mensaje(self):
        self.entrar(self.coord)
        respuesta = self.client.post('/programacion/asignaciones', data=self.form(instructor_id=''), follow_redirects=True)
        self.assertIn('Elige el instructor', self.texto(respuesta))
        respuesta = self.client.post('/programacion/asignaciones', data=self.form(fecha_fin='2026-11-01'), follow_redirects=True)
        self.assertIn('anterior a la de inicio', self.texto(respuesta))
        self.assertEqual(AsignacionProgramacion.query.count(), 0)

    def test_choque_se_informa(self):
        self.entrar(self.coord)
        self.client.post('/programacion/asignaciones', data=self.form())
        respuesta = self.client.post('/programacion/asignaciones',
                                     data=self.form(ficha_id=self.ficha_agr.id, competencia='Ética'), follow_redirects=True)
        self.assertIn('ya está programado', self.texto(respuesta))

    def test_colaborador_no_programa(self):
        self.entrar(self.ana)
        self.assertEqual(self.client.post('/programacion/asignaciones', data=self.form()).status_code, 403)

    def test_lider_programa_su_equipo_en_otra_ficha_y_externo_en_su_ficha(self):
        self.entrar(self.lider)
        self.client.post('/programacion/asignaciones', data=self.form(ficha_id=self.ficha_agr.id, competencia='Ética'))
        self.client.post('/programacion/asignaciones',
                         data=self.form(instructor_id=self.beto.id, competencia='Ética', jornada='noche'))
        self.assertEqual(AsignacionProgramacion.query.count(), 2)

    def test_lider_no_programa_externo_en_ficha_ajena(self):
        self.entrar(self.lider)
        respuesta = self.client.post('/programacion/asignaciones', follow_redirects=True,
                                     data=self.form(instructor_id=self.beto.id, ficha_id=self.ficha_agr.id))
        self.assertIn('Solo puedes programar a instructores de tu equipo', self.texto(respuesta))
        self.assertEqual(AsignacionProgramacion.query.count(), 0)

    def test_editar_y_eliminar(self):
        asig = pi.guardar_asignacion(self.form(), None)
        self.entrar(self.coord)
        respuesta = self.client.post(f'/programacion/asignaciones/{asig.id}', follow_redirects=True,
                                     data=self.form(jornada='tarde'))
        self.assertIn('Guardaste los cambios', self.texto(respuesta))
        self.assertEqual(db.session.get(AsignacionProgramacion, asig.id).jornada, 'tarde')
        respuesta = self.client.post(f'/programacion/asignaciones/{asig.id}', follow_redirects=True,
                                     data=self.form(jornada='mediodia'))
        self.assertIn('Elige la jornada', self.texto(respuesta))
        respuesta = self.client.post(f'/programacion/asignaciones/{asig.id}/eliminar', data=self.form(), follow_redirects=True)
        self.assertIn('Quitaste la asignación de Ana Sistemas', self.texto(respuesta))
        self.assertEqual(AsignacionProgramacion.query.count(), 0)

    def test_editar_inexistente_o_sin_permiso(self):
        asig = pi.guardar_asignacion(self.form(instructor_id=self.beto.id, ficha_id=self.ficha_agr.id), None)
        self.entrar(self.coord)
        self.assertEqual(self.client.post('/programacion/asignaciones/999', data=self.form()).status_code, 404)
        self.entrar(self.lider)
        self.assertEqual(self.client.post(f'/programacion/asignaciones/{asig.id}/eliminar').status_code, 403)
        self.entrar(self.ana)
        self.assertEqual(self.client.post(f'/programacion/asignaciones/{asig.id}', data=self.form()).status_code, 403)

    def test_respuestas_json_en_crear_editar_y_eliminar(self):
        headers_json = {'Accept': 'application/json'}
        self.entrar(self.coord)

        # Creación exitosa -> 200 {ok: True, redirect} y flash en sesión.
        r_ok = self.client.post('/programacion/asignaciones', data=self.form(), headers=headers_json)
        self.assertEqual(r_ok.status_code, 200)
        d_ok = r_ok.get_json()
        self.assertTrue(d_ok['ok'])
        self.assertIn('/programacion/', d_ok['redirect'])
        with self.client.session_transaction() as sess:
            flashes = sess.get('_flashes', [])
            self.assertTrue(any('Programaste a Ana Sistemas' in msg for _, msg in flashes))

        # Choque -> 409 {ok: False, codigo: 'choque', detalle}.
        r_choque = self.client.post(
            '/programacion/asignaciones',
            data=self.form(ficha_id=self.ficha_agr.id, competencia='Ética'),
            headers=headers_json,
        )
        self.assertEqual(r_choque.status_code, 409)
        d_choque = r_choque.get_json()
        self.assertFalse(d_choque['ok'])
        self.assertEqual(d_choque['codigo'], 'choque')
        self.assertIn('2026-11-18', d_choque['detalle']['fechas_choque'])

        # Cruce sin competencia ni apoyo -> 422 requiere_confirmacion_transversal.
        r_apoyo = self.client.post(
            '/programacion/asignaciones',
            data=self.form(instructor_id=self.beto.id, competencia=''),
            headers=headers_json,
        )
        self.assertEqual(r_apoyo.status_code, 422)
        self.assertEqual(r_apoyo.get_json()['codigo'], 'requiere_confirmacion_transversal')

        # Con confirmación de apoyo transversal -> 200.
        r_apoyo_ok = self.client.post(
            '/programacion/asignaciones',
            data=self.form(instructor_id=self.beto.id, competencia='', es_apoyo_transversal='1', jornada='tarde'),
            headers=headers_json,
        )
        self.assertEqual(r_apoyo_ok.status_code, 200)

        asig = AsignacionProgramacion.query.filter_by(instructor_id=self.ana.id).one()
        r_edit_bad = self.client.post(
            f'/programacion/asignaciones/{asig.id}',
            data=self.form(jornada='mediodia'),
            headers=headers_json,
        )
        self.assertEqual(r_edit_bad.status_code, 422)

        r_edit_ok = self.client.post(
            f'/programacion/asignaciones/{asig.id}',
            data=self.form(jornada='noche'),
            headers=headers_json,
        )
        self.assertEqual(r_edit_ok.status_code, 200)
        self.assertTrue(r_edit_ok.get_json()['ok'])

        r_del = self.client.post(
            f'/programacion/asignaciones/{asig.id}/eliminar',
            data=self.form(),
            headers=headers_json,
        )
        self.assertEqual(r_del.status_code, 200)
        self.assertTrue(r_del.get_json()['ok'])

    def test_liberar_tramo_rutas_casos_permisos_y_json(self):
        headers_json = {'Accept': 'application/json'}
        asig_ajena = pi.guardar_asignacion(self.form(instructor_id=self.beto.id, ficha_id=self.ficha_agr.id), None)

        # Seguridad y 404.
        self.assertEqual(self.client.post(f'/programacion/asignaciones/{asig_ajena.id}/liberar-tramo').status_code, 302)
        self.entrar(self.ana)
        self.assertEqual(self.client.post(f'/programacion/asignaciones/{asig_ajena.id}/liberar-tramo').status_code, 403)
        self.entrar(self.lider)
        self.assertEqual(self.client.post(f'/programacion/asignaciones/{asig_ajena.id}/liberar-tramo').status_code, 403)
        self.entrar(self.coord)
        self.assertEqual(self.client.post('/programacion/asignaciones/999/liberar-tramo').status_code, 404)

        asig = pi.guardar_asignacion(self.form(fecha_inicio='2026-11-02', fecha_fin='2026-11-27'), None)

        # Error en JSON -> 422 y en HTML -> flash error.
        r_err_json = self.client.post(
            f'/programacion/asignaciones/{asig.id}/liberar-tramo',
            data={'fecha_desde': '2026-12-10', 'fecha_hasta': '2026-12-12', 'vista': 'mes'},
            headers=headers_json,
        )
        self.assertEqual(r_err_json.status_code, 422)
        r_err_html = self.client.post(
            f'/programacion/asignaciones/{asig.id}/liberar-tramo',
            data={'fecha_desde': '', 'fecha_hasta': '', 'vista': 'mes'},
            follow_redirects=True,
        )
        self.assertIn('Indica las fechas del tramo', self.texto(r_err_html))

        # Dividir tramo intermedio en JSON -> 200.
        r_div = self.client.post(
            f'/programacion/asignaciones/{asig.id}/liberar-tramo',
            data={'fecha_desde': '2026-11-09', 'fecha_hasta': '2026-11-13', 'vista': 'mes'},
            headers=headers_json,
        )
        self.assertEqual(r_div.status_code, 200)
        self.assertTrue(r_div.get_json()['ok'])
        tramos = AsignacionProgramacion.query.filter_by(instructor_id=self.ana.id).order_by(AsignacionProgramacion.fecha_inicio).all()
        self.assertEqual(len(tramos), 2)

        # Recortar fin y recortar inicio y eliminar en HTML.
        r_rec_fin = self.client.post(
            f'/programacion/asignaciones/{tramos[0].id}/liberar-tramo',
            data={'fecha_desde': '2026-11-05', 'fecha_hasta': '2026-11-08', 'vista': 'mes'},
            follow_redirects=True,
        )
        self.assertIn('Liberaste el tramo final', self.texto(r_rec_fin))

        r_rec_ini = self.client.post(
            f'/programacion/asignaciones/{tramos[1].id}/liberar-tramo',
            data={'fecha_desde': '2026-11-14', 'fecha_hasta': '2026-11-18', 'vista': 'mes'},
            follow_redirects=True,
        )
        self.assertIn('Liberaste el tramo inicial', self.texto(r_rec_ini))

        r_elim = self.client.post(
            f'/programacion/asignaciones/{tramos[0].id}/liberar-tramo',
            data={'fecha_desde': '2026-11-01', 'fecha_hasta': '2026-11-30', 'vista': 'mes'},
            follow_redirects=True,
        )
        self.assertIn('Liberaste todo el tramo', self.texto(r_elim))

    def test_reemplazar_instructor_rutas_permisos_choques_y_json(self):
        headers_json = {'Accept': 'application/json'}
        eva = self._inst('Eva Sistemas', 'eva', self.sistemas)
        db.session.commit()

        # Asignación en ficha_agr dictada por ana (miembro de Sistemas).
        asig_en_agr = pi.guardar_asignacion(
            self.form(instructor_id=self.ana.id, ficha_id=self.ficha_agr.id, competencia='Ética', jornada='tarde'),
            None,
        )
        asig_sis = pi.guardar_asignacion(
            self.form(fecha_inicio='2026-11-02', fecha_fin='2026-11-20', competencia=''),
            None,
        )
        # Choque para eva en 2026-11-10.
        pi.guardar_asignacion(
            self.form(instructor_id=eva.id, fecha_inicio='2026-11-10', fecha_fin='2026-11-10', modo='dia'),
            None,
        )

        # Permisos y 404.
        self.assertEqual(self.client.post(f'/programacion/asignaciones/{asig_sis.id}/reemplazar').status_code, 302)
        self.entrar(self.ana)
        self.assertEqual(self.client.post(f'/programacion/asignaciones/{asig_sis.id}/reemplazar').status_code, 403)
        self.entrar(self.coord)
        self.assertEqual(self.client.post('/programacion/asignaciones/999/reemplazar').status_code, 404)

        # Líder de Sistemas puede gestionar asig_en_agr (porque ana es de Sistemas),
        # pero NO puede reemplazarla por beto (externo en ficha ajena -> puede_programar falla).
        self.entrar(self.lider)
        r_perm = self.client.post(
            f'/programacion/asignaciones/{asig_en_agr.id}/reemplazar',
            data={'nuevo_instructor_id': str(self.beto.id), 'vista': 'mes'},
            headers=headers_json,
        )
        self.assertEqual(r_perm.status_code, 422)
        self.assertIn('Solo puedes programar a instructores de tu equipo', r_perm.get_json()['error'])
        self.assertEqual(db.session.get(AsignacionProgramacion, asig_en_agr.id).instructor_id, self.ana.id)

        # Coordinación: nuevo_instructor vacío -> 422; choque -> 409; cruce sin apoyo -> 422.
        self.entrar(self.coord)
        r_vacio = self.client.post(
            f'/programacion/asignaciones/{asig_sis.id}/reemplazar',
            data={'nuevo_instructor_id': '', 'vista': 'mes'},
            headers=headers_json,
        )
        self.assertEqual(r_vacio.status_code, 422)

        r_choque = self.client.post(
            f'/programacion/asignaciones/{asig_sis.id}/reemplazar',
            data={
                'nuevo_instructor_id': str(eva.id),
                'fecha_desde': '2026-11-09', 'fecha_hasta': '2026-11-13', 'vista': 'mes',
            },
            headers=headers_json,
        )
        self.assertEqual(r_choque.status_code, 409)
        self.assertEqual(r_choque.get_json()['codigo'], 'choque')

        r_sin_apoyo = self.client.post(
            f'/programacion/asignaciones/{asig_sis.id}/reemplazar',
            data={
                'nuevo_instructor_id': str(self.beto.id),
                'fecha_desde': '2026-11-16', 'fecha_hasta': '2026-11-20', 'vista': 'mes',
            },
            headers=headers_json,
        )
        self.assertEqual(r_sin_apoyo.status_code, 422)
        self.assertEqual(r_sin_apoyo.get_json()['codigo'], 'requiere_confirmacion_transversal')

        # Reemplazo parcial con apoyo transversal confirmado -> 200 JSON.
        r_ok_json = self.client.post(
            f'/programacion/asignaciones/{asig_sis.id}/reemplazar',
            data={
                'nuevo_instructor_id': str(self.beto.id),
                'fecha_desde': '2026-11-16', 'fecha_hasta': '2026-11-20',
                'es_apoyo_transversal': '1', 'vista': 'mes',
            },
            headers=headers_json,
        )
        self.assertEqual(r_ok_json.status_code, 200)
        self.assertTrue(r_ok_json.get_json()['ok'])

        # Reemplazo completo en HTML -> 302 + flash.
        r_ok_html = self.client.post(
            f'/programacion/asignaciones/{asig_en_agr.id}/reemplazar',
            data={'nuevo_instructor_id': str(eva.id), 'vista': 'semana'},
            follow_redirects=True,
        )
        self.assertIn('Reemplazaste el instructor por Eva Sistemas', self.texto(r_ok_html))
        self.assertEqual(db.session.get(AsignacionProgramacion, asig_en_agr.id).instructor_id, eva.id)


class UtilidadesRutasTest(BaseRutas):
    def test_rangos_y_titulos(self):
        from app.routes.programacion import _entero, rango_de_vista, titulo_de_rango
        self.assertEqual(rango_de_vista('semana', date(2026, 11, 18)),
                         (date(2026, 11, 16), date(2026, 11, 21), date(2026, 11, 9), date(2026, 11, 23)))
        self.assertEqual(rango_de_vista('mes', date(2026, 12, 10)),
                         (date(2026, 12, 1), date(2026, 12, 31), date(2026, 11, 1), date(2027, 1, 1)))
        self.assertEqual(titulo_de_rango('semana', date(2026, 11, 30), date(2026, 12, 5)),
                         'Semana del 30 de noviembre al 5 de diciembre de 2026')
        self.assertEqual(titulo_de_rango('mes', date(2026, 12, 1), date(2026, 12, 31)), 'Diciembre de 2026')
        self.assertEqual((_entero('4'), _entero(''), _entero('x'), _entero(None)), (4, None, None, None))

    def test_parametros_vista_y_url_calendario(self):
        from app.routes.programacion import _parametros_vista, url_calendario
        p_def = _parametros_vista(MultiDict())
        self.assertEqual(p_def['vista'], 'mes')
        self.assertEqual(p_def['perspectiva'], 'general')
        self.assertIsNone(p_def['programa'])
        self.assertIsNone(p_def['jornada'])

        p_sem = _parametros_vista(MultiDict([('vista', 'semana'), ('jornada', 'tarde'), ('programa', '  ADSO   TIC  ')]))
        self.assertEqual(p_sem['perspectiva'], 'equipos')
        self.assertEqual(p_sem['jornada'], 'tarde')
        self.assertEqual(p_sem['programa'], 'ADSO TIC')

        p_post_sin_filtro = _parametros_vista(MultiDict([('jornada', 'manana')]), desde_post=True)
        self.assertIsNone(p_post_sin_filtro['jornada'])

        p_post_con_filtro = _parametros_vista(
            MultiDict([('jornada', 'manana'), ('jornada_filtro', 'noche')]), desde_post=True,
        )
        self.assertEqual(p_post_con_filtro['jornada'], 'noche')

        p_post_filtro_vacio = _parametros_vista(
            MultiDict([('jornada', 'manana'), ('jornada_filtro', '')]),
        )
        self.assertIsNone(p_post_filtro_vacio['jornada'])

        with self.app.test_request_context('/'):
            url = url_calendario({
                'vista': 'mes', 'perspectiva': 'jornadas', 'fecha': date(2026, 11, 18),
                'equipo': self.sistemas.id, 'programa': 'ADSO', 'jornada': 'tarde',
            })
            self.assertIn('perspectiva=jornadas', url)
            self.assertIn('programa=ADSO', url)
            self.assertIn('jornada=tarde', url)


class EquiposTest(BaseRutas):
    def test_solo_coordinacion_entra(self):
        self.entrar(self.lider)
        self.assertEqual(self.client.get('/programacion/equipos/').status_code, 403)
        self.client.get('/logout')
        with self.client.session_transaction() as sess:
            sess.clear()
        self.assertEqual(self.client.get('/programacion/equipos/').status_code, 302)

    def test_listar_y_crear_con_lider(self):
        self.entrar(self.coord)
        html = self.texto(self.client.get('/programacion/equipos/'))
        self.assertIn('Equipos ejecutores', html)
        self.assertIn('sin equipo', html)
        respuesta = self.client.post('/programacion/equipos/', follow_redirects=True,
                                     data={'nombre': '  Contabilidad  ', 'descripcion': 'Área contable', 'lider_id': self.beto.id})
        self.assertIn('Creaste el equipo Contabilidad', self.texto(respuesta))
        equipo = EquipoEjecutor.query.filter_by(nombre='Contabilidad').one()
        self.assertEqual(equipo.lider_id, self.beto.id)
        self.assertEqual(db.session.get(Instructor, self.beto.id).equipo_id, equipo.id)

    def test_crear_validaciones(self):
        self.entrar(self.coord)
        casos = [({'nombre': ''}, 'Escribe el nombre'), ({'nombre': 'sistemas'}, 'Ya existe'),
                 ({'nombre': 'Nuevo', 'lider_id': '999'}, 'no existe o está inactivo')]
        for datos, mensaje in casos:
            with self.subTest(datos=datos):
                self.assertIn(mensaje, self.texto(self.client.post('/programacion/equipos/', data=datos, follow_redirects=True)))
        self.assertEqual(EquipoEjecutor.query.count(), 2)

    def test_editar_validaciones_y_quitar_lider(self):
        self.entrar(self.coord)
        url = f'/programacion/equipos/{self.sistemas.id}'
        self.assertIn('no puede quedar vacío', self.texto(self.client.post(url, data={'nombre': ''}, follow_redirects=True)))
        self.assertIn('Ya existe', self.texto(self.client.post(url, data={'nombre': 'Agrícola'}, follow_redirects=True)))
        self.assertIn('no existe', self.texto(self.client.post(url, data={'nombre': 'Sistemas', 'lider_id': 'x'}, follow_redirects=True)))
        respuesta = self.client.post(url, data={'nombre': 'Sistemas y TIC', 'lider_id': ''}, follow_redirects=True)
        self.assertIn('Guardaste los cambios del equipo Sistemas y TIC', self.texto(respuesta))
        self.assertIsNone(db.session.get(EquipoEjecutor, self.sistemas.id).lider_id)
        self.assertEqual(self.client.post('/programacion/equipos/999', data={'nombre': 'X'}).status_code, 404)

    def test_archivar_y_reactivar(self):
        self.entrar(self.coord)
        url = f'/programacion/equipos/{self.agricola.id}/estado'
        self.assertIn('quedó archivado', self.texto(self.client.post(url, follow_redirects=True)))
        self.assertIn('Archivado', self.texto(self.client.get('/programacion/equipos/')))
        self.assertIn('quedó activo', self.texto(self.client.post(url, follow_redirects=True)))

    def test_asignar_miembro(self):
        self.entrar(self.coord)
        url = '/programacion/equipos/miembros'
        self.assertIn('Elige un instructor activo', self.texto(self.client.post(url, data={}, follow_redirects=True)))
        self.assertIn('Elige un equipo activo', self.texto(self.client.post(
            url, data={'instructor_id': self.ana.id, 'equipo_id': 'x'}, follow_redirects=True)))
        respuesta = self.client.post(url, data={'instructor_id': self.ana.id, 'equipo_id': self.agricola.id}, follow_redirects=True)
        self.assertIn('Ana Sistemas quedó al equipo Agrícola', self.texto(respuesta))
        self.client.post(url, data={'instructor_id': self.lider.id, 'equipo_id': self.sistemas.id})
        self.assertEqual(db.session.get(EquipoEjecutor, self.sistemas.id).lider_id, self.lider.id)
        self.client.post(url, data={'instructor_id': self.lider.id, 'equipo_id': ''})
        self.assertIsNone(db.session.get(EquipoEjecutor, self.sistemas.id).lider_id)
        self.assertIsNone(db.session.get(Instructor, self.lider.id).equipo_id)


class AdminPerfilTest(BaseRutas):
    def test_admin_cambia_perfil(self):
        self.entrar(self.admin)
        html = self.texto(self.client.get('/admin/instructores'))
        self.assertIn('Coordinación', html)
        self.assertIn('Sistemas', html)
        url = f'/admin/instructores/{self.ana.id}/rol'
        self.assertIn('ahora tiene el perfil Coordinación',
                      self.texto(self.client.post(url, data={'rol': 'coordinacion'}, follow_redirects=True)))
        self.assertTrue(db.session.get(Instructor, self.ana.id).es_coordinacion)
        self.assertIn('Elige un perfil válido', self.texto(self.client.post(url, data={'rol': 'jefe'}, follow_redirects=True)))
        self.assertIn('No puedes quitarte', self.texto(self.client.post(
            f'/admin/instructores/{self.admin.id}/rol', data={'rol': 'colaborador'}, follow_redirects=True)))
        self.assertEqual(self.client.post('/admin/instructores/999/rol', data={'rol': 'admin'}).status_code, 404)

    def test_coordinacion_no_es_admin(self):
        self.entrar(self.coord)
        self.assertEqual(self.client.get('/admin/instructores').status_code, 200)
        self.assertEqual(self.client.get(f'/admin/instructores/{self.ana.id}').status_code, 200)
        self.assertEqual(self.client.post(f'/admin/instructores/{self.ana.id}/rol', data={'rol': 'admin'}).status_code, 403)
        self.assertEqual(self.client.post(f'/admin/instructores/{self.ana.id}/restablecer-clave').status_code, 403)
        html = self.texto(self.client.get('/programacion/'))
        self.assertIn('<small>Coordinación</small>', html)


if __name__ == '__main__':
    unittest.main()
