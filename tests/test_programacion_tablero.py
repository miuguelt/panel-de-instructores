"""Pruebas integrales del tablero unificado, choque de ficha, catálogo y API inline."""

from datetime import date
import unittest

from app import create_app, db
from app.models import (
    ArchivoFichaVersion,
    AsignacionProgramacion,
    CambioProgramacion,
    EquipoEjecutor,
    Ficha,
    FichaCompetenciaProgramacion,
    Instructor,
    JuicioEvaluativo,
    TIPO_PLANEACION,
    TIPO_PROGRAMA,
)
from app.services import programacion_instructores as pi
from app.services.programacion_catalogo_comp import (
    _clave_competencia,
    _leer_contenido_programa,
    _normalizar_nombre,
    _obtener_version_programa,
    _registrar,
    competencias_enriquecidas_de_ficha,
)
from app.services.programacion_choques import (
    choques_ficha_desde_existentes,
    detalle_choques_ficha,
    detectar_choques_ficha,
    mensaje_choque_ficha,
)
from app.services.programacion_tablero import construir_estado_tablero
from app.services.programacion_tablero_acciones import (
    duplicar_asignacion,
    ejecutar_deshacer,
    guardar_solo_dias_libres,
    intercambiar_asignaciones,
)

COMP_TEC = 'Desarrollar la solución de software'
COMP_TRANS = 'Aplicar prácticas de protección ambiental'


class TableroProgramacionBase(unittest.TestCase):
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

        self.sistemas = EquipoEjecutor(nombre='Sistemas')
        self.agricola = EquipoEjecutor(nombre='Agrícola')
        db.session.add_all([self.sistemas, self.agricola])
        db.session.flush()

        self.coord = self._crear_inst('Carla Coord', 'coord', None, rol='coordinacion')
        self.ana = self._crear_inst('Ana Sistemas', 'ana', self.sistemas)
        self.eva = self._crear_inst('Eva Sistemas', 'eva', self.sistemas)
        self.beto = self._crear_inst('Beto Agrícola', 'beto', self.agricola)
        self.sistemas.lider_id = self.ana.id

        self.ficha_1 = Ficha(
            codigo='2900001', codigo_programa='228118', nombre_programa='ADSO',
            instructor_id=self.ana.id, equipo_id=self.sistemas.id,
        )
        self.ficha_2 = Ficha(
            codigo='2900002', codigo_programa='228118', nombre_programa='ADSO',
            instructor_id=self.eva.id, equipo_id=self.sistemas.id,
        )
        self.ficha_agr = Ficha(
            codigo='2900003', codigo_programa='723100', nombre_programa='Agropecuaria',
            instructor_id=self.beto.id, equipo_id=self.agricola.id,
        )
        db.session.add_all([self.ficha_1, self.ficha_2, self.ficha_agr])
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def _crear_inst(self, nombre, usuario, equipo, rol='colaborador'):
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
            sess['_user_id'] = usuario.get_id()
            sess['_fresh'] = True

    def _datos(self, **extra):
        base = {
            'instructor_id': self.ana.id,
            'ficha_id': self.ficha_1.id,
            'competencia': COMP_TEC,
            'fecha_inicio': '2026-11-09',
            'fecha_fin': '2026-11-13',
            'dias_semana': ['0', '1', '2', '3', '4'],
            'jornada': 'manana',
            'modo': 'semanas',
        }
        base.update(extra)
        return base


class ChoquesFichaYCatalogoTest(TableroProgramacionBase):
    def test_choque_ficha_bloquea_y_permite_codocencia(self):
        a1 = pi.guardar_asignacion(self._datos(), creado_por_id=self.coord.id)
        datos_eva = self._datos(instructor_id=self.eva.id, fecha_inicio='2026-11-10', fecha_fin='2026-11-12')
        limpio_eva = pi.validar_datos(datos_eva)
        choques = detectar_choques_ficha(limpio_eva)
        self.assertEqual(len(choques), 3)
        det = detalle_choques_ficha(limpio_eva, choques)
        self.assertEqual(det['ocupado_por'][0]['instructor_nombre'], 'Ana Sistemas')
        self.assertIn('Permitir traslape / co-docencia', mensaje_choque_ficha(choques))
        self.assertEqual(choques_ficha_desde_existentes([a1], date(2026, 11, 9), date(2026, 11, 13), {date(2026, 11, 10)}, 'tarde'), [])
        self.assertEqual(choques_ficha_desde_existentes([a1], date(2026, 11, 9), date(2026, 11, 13), {date(2026, 11, 10)}, 'manana', instructor_id=self.ana.id), [])

        with self.assertRaises(pi.ErrorProgramacion) as err:
            pi.guardar_asignacion(datos_eva, creado_por_id=self.coord.id)
        self.assertEqual(err.exception.codigo, 'choque_ficha')

        # Disponibilidad informa choque de ficha pero mantiene disponible al instructor libre personalmente.
        disp = pi.disponibilidad_en_rango(
            self.coord, '2026-11-10', '2026-11-10', ['1'], 'manana', ficha_id=self.ficha_1.id,
        )
        self.assertEqual(disp['por_instructor'][self.eva.id]['estado'], 'disponible')
        self.assertTrue(disp['por_instructor'][self.eva.id]['requiere_confirmacion_traslape'])
        self.assertTrue(disp['por_instructor'][self.eva.id]['choque_ficha'])
        disp_ok = pi.disponibilidad_en_rango(
            self.coord, '2026-11-10', '2026-11-10', ['1'], 'manana',
            ficha_id=self.ficha_1.id, permitir_traslape_ficha='1',
        )
        self.assertFalse(disp_ok['por_instructor'][self.eva.id]['requiere_confirmacion_traslape'])

        a2 = pi.guardar_asignacion({**datos_eva, 'permitir_traslape_ficha': '1'}, creado_por_id=self.coord.id)
        self.assertTrue(a2.permitir_traslape_ficha)

        # Al editar a2 excluyendo su propio id, Eva sigue disponible personalmente con aviso de choque de ficha.
        disp_edit = pi.disponibilidad_en_rango(
            self.coord, '2026-11-10', '2026-11-10', ['1'], 'manana',
            ficha_id=self.ficha_1.id, excluir_id=a2.id,
        )
        self.assertEqual(disp_edit['por_instructor'][self.eva.id]['estado'], 'disponible')
        self.assertTrue(disp_edit['por_instructor'][self.eva.id]['requiere_confirmacion_traslape'])

    def test_catalogo_unificado_desde_pdf_planeacion_juicios_y_asignaciones(self):
        # Programa guardado en ficha hermana (2900002) con mismo codigo_programa 228118.
        ver_prog = ArchivoFichaVersion(
            ficha_id=self.ficha_2.id, tipo=TIPO_PROGRAMA, version=1,
            nombre_archivo='programa.pdf', ruta_archivo='', hash_sha256='h1',
            instructor_id=self.coord.id, estado='procesado',
            contenido_extraido_json={
                'competencias': [
                    {'nombre': f'220501 - {COMP_TEC}', 'horas': 120, 'tipo': 'tecnica'},
                    {'nombre': COMP_TRANS, 'horas': 48, 'tipo': 'transversal'},
                ],
            },
        )
        ver_plan = ArchivoFichaVersion(
            ficha_id=self.ficha_1.id, tipo=TIPO_PLANEACION, version=1,
            nombre_archivo='planeacion.xlsx', ruta_archivo='', hash_sha256='h2',
            instructor_id=self.coord.id, estado='procesado',
            contenido_extraido_json={
                'unidades': [
                    {'competencia': COMP_TEC, 'horas_total': 40},
                    {'competencia': 'Comprender textos en inglés', 'horas_total': 60},
                ],
            },
        )
        ver_sin_datos = ArchivoFichaVersion(
            ficha_id=self.ficha_agr.id, tipo=TIPO_PROGRAMA, version=1,
            nombre_archivo='vacio.pdf', ruta_archivo='', hash_sha256='h3',
            instructor_id=self.coord.id, estado='procesado',
            contenido_extraido_json={},
        )
        db.session.add_all([ver_prog, ver_plan, ver_sin_datos])
        db.session.flush()

        # Competencia de juicios y fecha programada manual.
        db.session.add(FichaCompetenciaProgramacion(
            ficha_id=self.ficha_1.id, competencia=COMP_TEC,
            fecha_inicio=date(2026, 11, 9), fecha_fin=date(2026, 11, 20), instructor_id=self.ana.id,
        ))
        db.session.add(JuicioEvaluativo(
            ficha_id=self.ficha_1.id, aprendiz_id=1, competencia='Razonar cuantitativamente',
            tipo_competencia='transversal', juicio='POR EVALUAR',
        ))
        pi.guardar_asignacion(self._datos(competencia=COMP_TRANS, jornada='tarde'), creado_por_id=self.coord.id)
        db.session.commit()

        # Pruebas directas de helpers internos.
        self.assertEqual(_normalizar_nombre('  Hola   mundo '), 'Hola mundo')
        self.assertEqual(_clave_competencia('220501 - Diseñar BD'), 'diseñar bd')
        self.assertEqual(_obtener_version_programa(self.ficha_1).id, ver_prog.id)
        self.assertIsNone(_leer_contenido_programa(None))
        self.assertIsNone(_leer_contenido_programa(ver_sin_datos))
        mapa_tmp = {}
        self.assertIsNone(_registrar(mapa_tmp, self.ficha_1.id, '   ', 'manual'))
        _registrar(mapa_tmp, self.ficha_1.id, 'Demo comp', 'manual', horas=12, tipo_hint='tecnica')
        _registrar(mapa_tmp, self.ficha_1.id, 'Demo comp', 'juicios', tipo_hint='transversal')
        self.assertTrue(mapa_tmp['demo comp']['transversal'])

        lista = competencias_enriquecidas_de_ficha(self.ficha_1.id)
        self.assertEqual(competencias_enriquecidas_de_ficha(9999), [])
        por_nombre = {_clave_competencia(c['nombre']): c for c in lista}
        self.assertEqual(por_nombre[_clave_competencia(COMP_TEC)]['horas'], 120.0)
        self.assertTrue(por_nombre[_clave_competencia(COMP_TEC)]['programada'])
        self.assertEqual(por_nombre[_clave_competencia(COMP_TRANS)]['asignaciones_count'], 1)
        self.assertEqual(por_nombre[_clave_competencia('Comprender textos en inglés')]['horas'], 60.0)
        self.assertIn('juicios', por_nombre[_clave_competencia('Razonar cuantitativamente')]['fuentes'])

        # Ruta JSON mantiene contrato clásico y soporta ?detalle=1.
        self._entrar(self.coord)
        clasico = self.client.get(f'/programacion/fichas/{self.ficha_1.id}/competencias').get_json()
        self.assertTrue(all(set(item.keys()) == {'nombre', 'tipo', 'transversal'} for item in clasico))
        detalle = self.client.get(f'/programacion/fichas/{self.ficha_1.id}/competencias?detalle=1').get_json()
        self.assertTrue(all('horas' in item and 'estado' in item for item in detalle))


class TableroServiciosYApiTest(TableroProgramacionBase):
    def test_construir_estado_intercambiar_duplicar_solo_libres_y_deshacer(self):
        a_ana = pi.guardar_asignacion(self._datos(instructor_id=self.ana.id, ficha_id=self.ficha_1.id), self.coord.id)
        a_eva = pi.guardar_asignacion(
            self._datos(instructor_id=self.eva.id, ficha_id=self.ficha_2.id, jornada='tarde'),
            self.coord.id,
        )

        estado_mes = construir_estado_tablero(
            self.coord,
            {'vista': 'mes', 'perspectiva': 'equipos', 'fecha': date(2026, 11, 18), 'equipo': None, 'programa': None, 'jornada': None},
        )
        self.assertEqual(estado_mes['periodo']['eje'], 'instructores')
        self.assertEqual(len(estado_mes['asignaciones']), 2)
        estado_sem = construir_estado_tablero(
            self.coord,
            {'vista': 'semana', 'perspectiva': 'programas', 'fecha': date(2026, 11, 11), 'equipo': None, 'programa': None, 'jornada': 'manana'},
        )
        self.assertEqual(estado_sem['periodo']['eje'], 'fichas')
        self.assertEqual(len(estado_sem['columnas']), 6)

        # Intercambio validado.
        with self.assertRaises(pi.ErrorProgramacion):
            intercambiar_asignaciones(a_ana, a_ana)
        intercambiar_asignaciones(a_ana, a_eva)
        db.session.refresh(a_ana)
        db.session.refresh(a_eva)
        self.assertEqual((a_ana.instructor_id, a_eva.instructor_id), (self.eva.id, self.ana.id))

        # Duplicar a la semana siguiente.
        dup = duplicar_asignacion(a_ana, '2026-11-17', '2026-11-20', dias_semana=['1', '2', '3', '4'], creado_por_id=self.coord.id)
        self.assertEqual(dup.ficha_id, self.ficha_1.id)

        # Guardar solo días libres cuando miércoles está ocupado.
        pi.guardar_asignacion(self._datos(instructor_id=self.beto.id, ficha_id=self.ficha_agr.id, fecha_inicio='2026-11-11', fecha_fin='2026-11-11', modo='dia'), self.coord.id)
        res_lib = guardar_solo_dias_libres(
            self._datos(instructor_id=self.beto.id, ficha_id=self.ficha_agr.id, competencia='Suelos'),
            self.coord.id,
        )
        self.assertEqual(res_lib['fechas_omitidas'], ['2026-11-11'])
        self.assertTrue(res_lib['asignaciones'])
        with self.assertRaises(pi.ErrorProgramacion):
            guardar_solo_dias_libres(
                self._datos(instructor_id=self.beto.id, ficha_id=self.ficha_agr.id, fecha_inicio='2026-11-11', fecha_fin='2026-11-11', modo='dia'),
                self.coord.id,
            )

        # Deshacer en sus 4 variantes + error inválido.
        auth_a = lambda _a: None
        auth_d = lambda _d: None
        ejecutar_deshacer({'tipo': 'eliminar_ids', 'ids': [dup.id]}, self.coord.id, autorizar_asig_fn=auth_a, autorizar_datos_fn=auth_d)
        self.assertIsNone(db.session.get(AsignacionProgramacion, dup.id))

        snap_eva = {
            'instructor_id': a_eva.instructor_id, 'ficha_id': a_eva.ficha_id, 'competencia': a_eva.competencia,
            'fecha_inicio': a_eva.fecha_inicio.isoformat(), 'fecha_fin': a_eva.fecha_fin.isoformat(),
            'dias_semana': a_eva.dias_semana, 'jornada': a_eva.jornada, 'observacion': 'Restaurada',
        }
        ejecutar_deshacer(
            {'tipo': 'restaurar_snapshot', 'asignacion_id': a_eva.id, 'snapshot': snap_eva, 'eliminar_ids': []},
            self.coord.id, autorizar_asig_fn=auth_a, autorizar_datos_fn=auth_d,
        )
        self.assertEqual(db.session.get(AsignacionProgramacion, a_eva.id).observacion, 'Restaurada')

        pi.eliminar_asignacion(db.session.get(AsignacionProgramacion, a_eva.id))
        ejecutar_deshacer({'tipo': 'recrear_snapshots', 'snapshots': [snap_eva]}, self.coord.id, autorizar_asig_fn=auth_a, autorizar_datos_fn=auth_d)
        nuevo_eva = AsignacionProgramacion.query.filter_by(ficha_id=self.ficha_2.id).first()
        self.assertIsNotNone(nuevo_eva)

        ejecutar_deshacer({'tipo': 'deshacer_intercambio', 'asignacion_a_id': a_ana.id, 'asignacion_b_id': nuevo_eva.id}, self.coord.id, autorizar_asig_fn=auth_a, autorizar_datos_fn=auth_d)
        with self.assertRaises(pi.ErrorProgramacion):
            ejecutar_deshacer({'tipo': 'desconocido'}, self.coord.id, autorizar_asig_fn=auth_a, autorizar_datos_fn=auth_d)

    def test_rutas_tablero_inline_json_sin_flash_y_permisos(self):
        self.assertEqual(self.client.get('/programacion/tablero').status_code, 302)
        self._entrar(self.eva)
        self.assertEqual(self.client.get('/programacion/tablero').status_code, 403)
        self.assertEqual(self.client.post('/programacion/asignaciones/intercambiar', json={}).status_code, 403)
        self.assertEqual(self.client.post('/programacion/asignaciones/solo-libres', json={}).status_code, 403)
        self.assertEqual(self.client.post('/programacion/deshacer', json={}).status_code, 403)

        self._entrar(self.coord)
        with self.client.session_transaction() as sess:
            sess.pop('_flashes', None)
        headers = {'X-Prg-Inline': '1', 'Accept': 'application/json'}
        r_tab = self.client.get('/programacion/tablero?vista=mes&fecha=2026-11-18')
        self.assertEqual(r_tab.status_code, 200)
        self.assertIn('fichas_bandeja', r_tab.get_json())

        # Crear inline no debe dejar flash en sesión y devuelve undo + tablero.
        r_cr = self.client.post('/programacion/asignaciones', json={**self._datos(), 'inline': '1'}, headers=headers)
        self.assertEqual(r_cr.status_code, 200)
        d_cr = r_cr.get_json()
        self.assertTrue(d_cr['ok'])
        self.assertEqual(d_cr['undo']['tipo'], 'eliminar_ids')
        with self.client.session_transaction() as sess:
            self.assertFalse(sess.get('_flashes'))
        id_1 = d_cr['asignacion_id']

        # Choque de ficha devuelve 409 JSON.
        r_409 = self.client.post('/programacion/asignaciones', json={**self._datos(instructor_id=self.eva.id), 'inline': '1'}, headers=headers)
        self.assertEqual(r_409.status_code, 409)
        self.assertEqual(r_409.get_json()['codigo'], 'choque_ficha')

        # Crear segundo bloque, intercambiar, duplicar, editar, liberar, reemplazar, eliminar y deshacer.
        id_2 = self.client.post(
            '/programacion/asignaciones',
            json={**self._datos(instructor_id=self.eva.id, ficha_id=self.ficha_2.id, jornada='tarde'), 'inline': '1'},
            headers=headers,
        ).get_json()['asignacion_id']
        r_swap = self.client.post(
            '/programacion/asignaciones/intercambiar',
            json={'asignacion_a_id': id_1, 'asignacion_b_id': id_2, 'vista': 'mes', 'fecha': '2026-11-18'},
            headers=headers,
        )
        self.assertEqual(r_swap.status_code, 200)
        self.assertTrue(CambioProgramacion.query.filter_by(accion='intercambiar').first())

        r_dup = self.client.post(
            f'/programacion/asignaciones/{id_1}/duplicar',
            json={'fecha_inicio': '2026-11-17', 'fecha_fin': '2026-11-20', 'dias_semana': ['1', '2', '3', '4']},
            headers=headers,
        )
        self.assertEqual(r_dup.status_code, 200)
        dup_id = r_dup.get_json()['asignacion_id']
        r_undo = self.client.post('/programacion/deshacer', json={'undo': r_dup.get_json()['undo']}, headers=headers)
        self.assertEqual(r_undo.status_code, 200)
        self.assertIsNone(db.session.get(AsignacionProgramacion, dup_id))

        r_edit = self.client.post(f'/programacion/asignaciones/{id_1}', json={**self._datos(instructor_id=self.eva.id, observacion='Sala 101')}, headers=headers)
        self.assertEqual(r_edit.status_code, 200)
        r_lib = self.client.post(f'/programacion/asignaciones/{id_1}/liberar-tramo', json={'fecha_desde': '2026-11-09', 'fecha_hasta': '2026-11-09'}, headers=headers)
        self.assertEqual(r_lib.status_code, 200)
        r_reemp = self.client.post(f'/programacion/asignaciones/{id_1}/reemplazar', json={'nuevo_instructor_id': self.ana.id}, headers=headers)
        self.assertEqual(r_reemp.status_code, 200)
        r_del = self.client.post(f'/programacion/asignaciones/{id_1}/eliminar', json={}, headers=headers)
        self.assertEqual(r_del.status_code, 200)

        # Solo días libres por API.
        r_libres = self.client.post(
            '/programacion/asignaciones/solo-libres',
            json=self._datos(instructor_id=self.beto.id, ficha_id=self.ficha_agr.id),
            headers=headers,
        )
        self.assertEqual(r_libres.status_code, 200)
        self.assertTrue(r_libres.get_json()['ok'])
        self.assertEqual(self.client.post('/programacion/asignaciones/999/duplicar', json={}).status_code, 404)

    def test_registrar_rutas_tablero_en_blueprint_nuevo(self):
        from flask import Blueprint
        from app.routes.programacion_tablero_api import registrar_rutas_tablero

        bp_prueba = Blueprint('programacion_tablero_test', __name__)
        registrar_rutas_tablero(bp_prueba, lambda *args, **kwargs: None)
        self.assertGreaterEqual(len(bp_prueba.deferred_functions), 5)

