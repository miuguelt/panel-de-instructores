"""Pruebas de perspectivas mensuales de programación con SQLite real en memoria."""

from datetime import date
from types import SimpleNamespace
import unittest

from app import create_app, db
from app.models import AsignacionProgramacion, EquipoEjecutor, Ficha, Instructor
from app.services import programacion_instructores as pi
from app.services import programacion_perspectivas as pp


class BasePerspectivasTest(unittest.TestCase):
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

        self.sistemas = EquipoEjecutor(nombre='Sistemas')
        self.agricola = EquipoEjecutor(nombre='Agrícola')
        db.session.add_all([self.sistemas, self.agricola])
        db.session.flush()

        self.ana = self._instructor('Ana Sistemas', 'ana', self.sistemas)
        self.beto = self._instructor('Beto Agrícola', 'beto', self.agricola)
        self.ciro = self._instructor('Ciro Sin Equipo', 'ciro', None)

        self.ficha_adso_1 = Ficha(
            codigo='2900001', codigo_programa='228118', nombre_programa='ADSO',
            instructor_id=self.ana.id, equipo_id=self.sistemas.id,
        )
        self.ficha_adso_2 = Ficha(
            codigo='2900003', codigo_programa='228118', nombre_programa='ADSO',
            instructor_id=self.ana.id, equipo_id=self.sistemas.id,
        )
        self.ficha_agro = Ficha(
            codigo='2900002', codigo_programa='723100', nombre_programa='Agropecuaria',
            instructor_id=self.beto.id, equipo_id=self.agricola.id,
        )
        db.session.add_all([self.ficha_adso_1, self.ficha_adso_2, self.ficha_agro])
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def _instructor(self, nombre: str, usuario: str, equipo: EquipoEjecutor | None) -> Instructor:
        inst = Instructor(
            nombre=nombre,
            correo=f'{usuario}@sena.edu.co',
            rol='colaborador',
            equipo_id=equipo.id if equipo else None,
        )
        inst.set_password('Clave123!')
        db.session.add(inst)
        db.session.flush()
        return inst

    def _crear_asignacion(
        self,
        instructor: Instructor,
        ficha: Ficha,
        inicio: date,
        fin: date,
        competencia: str = 'Desarrollar software',
        dias_semana: int = 0b011111,
        jornada: str = 'manana',
    ) -> AsignacionProgramacion:
        asig = AsignacionProgramacion(
            instructor_id=instructor.id,
            ficha_id=ficha.id,
            competencia=competencia,
            fecha_inicio=inicio,
            fecha_fin=fin,
            dias_semana=dias_semana,
            jornada=jornada,
        )
        db.session.add(asig)
        db.session.commit()
        return asig


class SemanasDelMesTest(unittest.TestCase):
    def test_mes_cuatro_cinco_y_seis_semanas_y_festivos(self):
        feb_desde, feb_hasta = date(2026, 2, 1), date(2026, 2, 28)
        semanas_feb = pp.semanas_del_mes(feb_desde, feb_hasta, pi.dias_del_rango(feb_desde, feb_hasta))
        self.assertEqual(len(semanas_feb), 4)
        self.assertEqual([s['etiqueta'] for s in semanas_feb], ['S1', 'S2', 'S3', 'S4'])
        self.assertEqual([s['clave'] for s in semanas_feb], ['s1', 's2', 's3', 's4'])
        self.assertEqual(semanas_feb[0]['inicio_iso'], '2026-02-02')
        self.assertEqual(semanas_feb[0]['fin_iso'], '2026-02-07')
        self.assertEqual(semanas_feb[0]['rango_texto'], '2 al 7 feb')
        self.assertTrue(all(s['laborables'] == 5 for s in semanas_feb))

        nov_desde, nov_hasta = date(2026, 11, 1), date(2026, 11, 30)
        semanas_nov = pp.semanas_del_mes(nov_desde, nov_hasta, None)
        self.assertEqual(len(semanas_nov), 5)
        self.assertEqual(semanas_nov[0]['laborables'], 4)  # 2 nov Todos los Santos
        self.assertEqual(semanas_nov[2]['laborables'], 4)  # 16 nov Independencia de Cartagena
        self.assertEqual(semanas_nov[4]['inicio'], date(2026, 11, 30))
        self.assertEqual(semanas_nov[4]['fin'], date(2026, 11, 30))
        self.assertEqual(semanas_nov[4]['rango_texto'], '30 nov')
        self.assertEqual(semanas_nov[4]['laborables'], 1)

        ago_desde, ago_hasta = date(2026, 8, 1), date(2026, 8, 31)
        semanas_ago = pp.semanas_del_mes(ago_desde, ago_hasta, pi.dias_del_rango(ago_desde, ago_hasta))
        self.assertEqual(len(semanas_ago), 6)
        self.assertEqual(semanas_ago[0]['laborables'], 0)  # Sábado 1 ago únicamente
        self.assertEqual(semanas_ago[1]['laborables'], 4)  # 7 ago Batalla de Boyacá
        self.assertEqual(semanas_ago[3]['laborables'], 4)  # 17 ago Asunción de la Virgen
        self.assertEqual(semanas_ago[5]['laborables'], 1)

    def test_rango_cruzado_de_mes_vacio_y_filtra_domingos(self):
        self.assertEqual(pp.PERSPECTIVAS, ('general', 'equipos', 'programas', 'jornadas'))
        self.assertEqual(pp.semanas_del_mes(date(2026, 11, 1), date(2026, 11, 30), []), [])
        cruce = pp.semanas_del_mes(
            date(2026, 9, 28),
            date(2026, 10, 4),
            [
                {'fecha': date(2026, 9, 27), 'festivo': None, 'laborable': False, 'nombre': 'Domingo'},
                {'fecha': date(2026, 9, 28), 'festivo': None, 'laborable': True, 'nombre': 'Lunes'},
                {'fecha': date(2026, 10, 3), 'festivo': None, 'laborable': False, 'nombre': 'Sábado'},
                {'fecha': date(2026, 10, 4), 'festivo': None, 'laborable': False, 'nombre': 'Domingo'},
            ],
        )
        self.assertEqual(len(cruce), 1)
        self.assertEqual(cruce[0]['rango_texto'], '28 sep al 3 oct')
        self.assertEqual([d['fecha'] for d in cruce[0]['dias']], [date(2026, 9, 28), date(2026, 10, 3)])


class PerspectivaEquiposTest(BasePerspectivasTest):
    def test_equipos_semanas_externos_sabado_sin_habiles_y_competencia_vacia(self):
        desde, hasta = date(2026, 8, 1), date(2026, 8, 31)
        semanas = pp.semanas_del_mes(desde, hasta, pi.dias_del_rango(desde, hasta))

        # Sábado 1 ago en S1 (0 días hábiles) + S2 completa para Ana con competencia vacía.
        self._crear_asignacion(self.ana, self.ficha_adso_1, date(2026, 8, 1), date(2026, 8, 1),
                               competencia='', dias_semana=0b100000, jornada='manana')
        self._crear_asignacion(self.ana, self.ficha_adso_1, date(2026, 8, 3), date(2026, 8, 8),
                               competencia='', dias_semana=0b011111, jornada='tarde')
        # Beto solo martes y miércoles en S3.
        self._crear_asignacion(self.beto, self.ficha_agro, date(2026, 8, 10), date(2026, 8, 15),
                               competencia='Riego técnico', dias_semana=0b000110, jornada='noche')

        filas = pi.ocupacion([self.ana, self.beto, self.ciro], desde, hasta)
        # Asignación en memoria sin guardar para cubrir etiqueta de apoyo transversal y competencia None.
        apoyo = AsignacionProgramacion(
            instructor_id=self.ciro.id, ficha_id=self.ficha_adso_1.id, competencia=None,
            fecha_inicio=date(2026, 8, 18), fecha_fin=date(2026, 8, 18),
            dias_semana=0b000010, jornada='manana',
        )
        apoyo.es_apoyo_transversal = True
        filas[2]['celdas'][date(2026, 8, 18)] = [apoyo]

        grupos = pp.construir_perspectiva_equipos(filas, semanas, equipos_visibles={self.sistemas.id})
        self.assertEqual([g['nombre'] for g in grupos], ['Agrícola', 'Sistemas', 'Sin equipo asignado'])

        grupo_sis = grupos[1]
        ana_fila = grupo_sis['filas'][0]
        self.assertFalse(ana_fila['externo'])
        self.assertEqual(len(ana_fila['semanas']), 6)

        s1_ana = ana_fila['semanas'][0]
        self.assertEqual(s1_ana['dias_habiles'], 0)
        self.assertEqual(s1_ana['dias_ocupados'], [date(2026, 8, 1)])
        self.assertIsNone(s1_ana['porcentaje'])
        self.assertEqual(s1_ana['nivel'], pi.NIVEL_SIN_DIAS_HABILES)
        self.assertEqual(s1_ana['etiquetas_competencia'], ['Formación en ficha'])

        s2_ana = ana_fila['semanas'][1]
        self.assertEqual(s2_ana['dias_habiles'], 4)
        self.assertEqual(s2_ana['dias_programados'], 4)
        self.assertEqual(s2_ana['porcentaje'], 100)
        self.assertEqual(s2_ana['nivel'], pi.NIVEL_COMPLETO)
        self.assertEqual(s2_ana['jornadas_ocupadas'], ['tarde'])

        self.assertTrue(grupos[0]['filas'][0]['externo'])
        ciro_s4 = grupos[2]['filas'][0]['semanas'][3]
        self.assertEqual(ciro_s4['etiquetas_competencia'], ['Apoyo transversal'])
        self.assertEqual(grupo_sis['semanas'][1]['instructores_programados'], 1)
        self.assertEqual(grupo_sis['semanas'][1]['instructores_con_huecos'], 0)
        self.assertEqual(grupo_sis['semanas'][2]['instructores_con_huecos'], 1)
        self.assertEqual(pp.construir_perspectiva_equipos([], semanas), [])


class PerspectivaProgramasTest(BasePerspectivasTest):
    def test_cobertura_semanas_descubiertas_filtros_y_orden_alertas(self):
        desde, hasta = date(2026, 8, 1), date(2026, 8, 31)
        semanas = pp.semanas_del_mes(desde, hasta, pi.dias_del_rango(desde, hasta))

        # ADSO 1: cubierta en S2..S6 (100 % en días hábiles); ADSO 2: cubierta solo en S2; Agro: 0 %.
        self._crear_asignacion(self.ana, self.ficha_adso_1, date(2026, 8, 3), date(2026, 8, 31), competencia='')
        self._crear_asignacion(self.ana, self.ficha_adso_2, date(2026, 8, 3), date(2026, 8, 8),
                               competencia='Base de datos', jornada='tarde')

        fichas = [self.ficha_agro, self.ficha_adso_2, self.ficha_adso_1]
        res = pp.construir_perspectiva_programas(fichas, desde, hasta, semanas)

        self.assertEqual(res['programas_disponibles'], ['ADSO', 'Agropecuaria'])
        self.assertIsNone(res['programa_filtro'])
        self.assertEqual(res['fichas_total'], 3)
        self.assertEqual(res['fichas_sin_cobertura'], 2)
        # S1 tiene 0 laborables, así que no cuenta como descubierta.
        adso_1 = res['programas'][0]['fichas'][0]
        self.assertEqual(adso_1['ficha'].codigo, '2900001')
        self.assertEqual(adso_1['semanas_descubiertas'], [])
        self.assertEqual(adso_1['cobertura_pct'], 100)
        self.assertEqual(adso_1['semanas'][1]['etiquetas_competencia'], ['Formación en ficha'])
        self.assertEqual([i.nombre for i in adso_1['semanas'][1]['instructores']], ['Ana Sistemas'])

        # Alertas ordenadas por semanas descubiertas desc (Agro: 5, ADSO 2: 4).
        self.assertEqual([a['ficha'].codigo for a in res['alertas_fichas']], ['2900002', '2900003'])
        self.assertEqual(res['alertas_fichas'][0]['cantidad_descubiertas'], 5)
        self.assertEqual(res['alertas_fichas'][0]['cobertura_pct'], 0)
        self.assertEqual(res['alertas_fichas'][1]['cantidad_descubiertas'], 4)

        # Filtro por código de programa o nombre conserva todos los programas disponibles.
        filtrado_cod = pp.construir_perspectiva_programas(fichas, desde, hasta, semanas, programa_filtro=' 228118 ')
        self.assertEqual(filtrado_cod['programa_filtro'], '228118')
        self.assertEqual(len(filtrado_cod['programas']), 1)
        self.assertEqual(filtrado_cod['programas_disponibles'], ['ADSO', 'Agropecuaria'])

        vacio_filtro = pp.construir_perspectiva_programas(fichas, desde, hasta, semanas, programa_filtro='Inexistente')
        self.assertEqual(vacio_filtro['programas'], [])
        self.assertEqual(vacio_filtro['fichas_total'], 0)
        self.assertIsNone(vacio_filtro['porcentaje_cobertura'])
        self.assertEqual(vacio_filtro['programas_disponibles'], ['ADSO', 'Agropecuaria'])

        sin_fichas = pp.construir_perspectiva_programas([], desde, hasta, semanas)
        self.assertEqual(sin_fichas['programas_disponibles'], [])
        self.assertIsNone(sin_fichas['porcentaje_cobertura'])

    def test_cobertura_none_cuando_no_hay_dias_habiles(self):
        # 1 de enero de 2022 fue sábado y Año Nuevo: 0 días hábiles.
        dia = date(2022, 1, 1)
        semanas = pp.semanas_del_mes(dia, dia, pi.dias_del_rango(dia, dia))
        res = pp.construir_perspectiva_programas([self.ficha_adso_1], dia, dia, semanas)
        ficha_res = res['programas'][0]['fichas'][0]
        self.assertIsNone(ficha_res['cobertura_pct'])
        self.assertEqual(ficha_res['semanas_descubiertas'], [])


class MatrizJornadasTest(BasePerspectivasTest):
    def test_estados_disponible_bloqueado_festivo_y_filtro_jornada(self):
        desde, hasta = date(2026, 11, 1), date(2026, 11, 30)
        semanas = pp.semanas_del_mes(desde, hasta, pi.dias_del_rango(desde, hasta))

        # S1 (2-7 nov): 2 nov es festivo. Ana bloqueada en mañana mar-sáb (toda la semana no festiva).
        asig_ana = self._crear_asignacion(
            self.ana, self.ficha_adso_1, date(2026, 11, 3), date(2026, 11, 7),
            competencia='', dias_semana=0b111110, jornada='manana',
        )
        # Beto bloqueado solo miércoles en tarde (bloqueo parcial en S1).
        self._crear_asignacion(
            self.beto, self.ficha_agro, date(2026, 11, 4), date(2026, 11, 4),
            competencia='Suelos', dias_semana=0b000100, jornada='tarde',
        )

        # Objeto en memoria sin relación ficha cargada ni competencia para cubrir rama defensiva y etiqueta_competencia.
        asig_mem = SimpleNamespace(
            id=None, instructor_id=self.ciro.id, ficha_id=self.ficha_adso_1.id, ficha=None,
            competencia=None, etiqueta_competencia='Seminario SENA',
            fecha_inicio=date(2026, 11, 3), fecha_fin=date(2026, 11, 3),
            dias_semana=0b000010, jornada='noche',
        )

        filas = pi.ocupacion([self.ana, self.beto, self.ciro], desde, hasta)
        filas[2]['celdas'][date(2026, 11, 3)] = [asig_mem]

        matriz = pp.construir_matriz_jornadas(filas, semanas)
        self.assertIsNone(matriz['jornada_filtro'])
        self.assertEqual(matriz['jornadas_visibles'], ['manana', 'tarde', 'noche'])

        ana_s1 = matriz['filas'][0]['semanas'][0]
        self.assertEqual(ana_s1['dias'][0]['jornadas']['manana']['estado'], 'festivo')
        self.assertEqual(ana_s1['dias'][1]['jornadas']['manana']['estado'], 'bloqueado')
        self.assertEqual(ana_s1['dias'][1]['jornadas']['manana']['asignacion_id'], asig_ana.id)
        self.assertEqual(ana_s1['dias'][1]['jornadas']['manana']['ficha_codigo'], '2900001')
        self.assertEqual(ana_s1['dias'][1]['jornadas']['manana']['competencia'], 'Formación en ficha')
        self.assertEqual(ana_s1['dias'][1]['jornadas']['tarde']['estado'], 'disponible')
        self.assertEqual(ana_s1['jornadas']['manana']['estado'], 'bloqueado')
        self.assertFalse(ana_s1['jornadas']['manana']['parcial'])
        self.assertEqual(ana_s1['jornadas']['manana']['dias_disponibles'], [])

        beto_s1_tarde = matriz['filas'][1]['semanas'][0]['jornadas']['tarde']
        self.assertEqual(beto_s1_tarde['estado'], 'bloqueado')
        self.assertTrue(beto_s1_tarde['parcial'])
        self.assertEqual(len(beto_s1_tarde['dias_disponibles']), 4)

        ciro_s1_noche = matriz['filas'][2]['semanas'][0]['jornadas']['noche']
        self.assertEqual(ciro_s1_noche['competencia'], 'Seminario SENA')
        self.assertIsNone(ciro_s1_noche['ficha_codigo'])

        # Filtro válido por jornada e inválido vuelve a None.
        filtrada = pp.construir_matriz_jornadas(filas, semanas, jornada_filtro='tarde')
        self.assertEqual(filtrada['jornada_filtro'], 'tarde')
        self.assertEqual(filtrada['jornadas_visibles'], ['tarde'])
        self.assertEqual(list(filtrada['resumen_semanas'][0]['jornadas'].keys()), ['tarde'])
        self.assertEqual(filtrada['resumen_semanas'][0]['jornadas']['tarde']['disponibles'], 2)
        self.assertIsNone(pp.construir_matriz_jornadas(filas, semanas, jornada_filtro='madrugada')['jornada_filtro'])

        # Semana exclusivamente festiva (1 de enero de 2022, sábado Año Nuevo).
        festivo_unico = date(2022, 1, 1)
        semanas_festivo = pp.semanas_del_mes(festivo_unico, festivo_unico)
        matriz_festiva = pp.construir_matriz_jornadas(pi.ocupacion([self.ana], festivo_unico, festivo_unico), semanas_festivo)
        self.assertEqual(matriz_festiva['filas'][0]['semanas'][0]['jornadas']['manana']['estado'], 'festivo')
        self.assertEqual(matriz_festiva['resumen_semanas'][0]['jornadas']['manana']['festivos'], 1)
        self.assertEqual(pp.construir_matriz_jornadas([], semanas_festivo)['filas'], [])


class PerspectivaGeneralTest(BasePerspectivasTest):
    def test_consolida_kpis_resumenes_semanales_y_alertas_unificadas(self):
        desde, hasta = date(2026, 2, 1), date(2026, 2, 28)
        semanas = pp.semanas_del_mes(desde, hasta, pi.dias_del_rango(desde, hasta))

        # Ana programa todo febrero en ficha_adso_1; Beto solo S1 en ficha_adso_2; Ciro y ficha_agro quedan en 0 %.
        self._crear_asignacion(self.ana, self.ficha_adso_1, desde, hasta, competencia='Arquitectura')
        self._crear_asignacion(self.beto, self.ficha_adso_2, date(2026, 2, 2), date(2026, 2, 7),
                               competencia='Ética', jornada='tarde')

        filas = pi.ocupacion([self.ana, self.beto, self.ciro], desde, hasta)
        grupos = pp.construir_perspectiva_equipos(filas, semanas)
        prog = pp.construir_perspectiva_programas([self.ficha_adso_1, self.ficha_adso_2, self.ficha_agro], desde, hasta, semanas)
        general = pp.construir_perspectiva_general(filas, grupos, prog, semanas)

        res = general['resumen']
        self.assertEqual(res['instructores'], 3)
        self.assertEqual(res['sin_programacion'], 1)
        self.assertEqual(res['con_dias_libres'], 1)
        self.assertEqual(res['fichas_total'], 3)
        self.assertEqual(res['fichas_sin_cobertura'], 2)
        self.assertEqual(res['porcentaje_ocupacion'], round(100 * 25 / 60))
        self.assertEqual(res['porcentaje_cobertura'], round(100 * 25 / 60))

        self.assertEqual(len(general['resumen_equipos_semanas']), 3)
        self.assertEqual(len(general['resumen_programas_semanas']), 2)
        self.assertEqual(general['resumen_programas_semanas'][0]['semanas'][0]['fichas_cubiertas'], 2)
        self.assertEqual(general['resumen_programas_semanas'][0]['semanas'][1]['fichas_descubiertas'], 1)

        # Orden de alertas: prioridad 0 primero (Ciro y ficha 2900002), luego prioridad 1 (Beto y ficha 2900003).
        self.assertEqual(
            [(a['tipo'], a['titulo'], a['prioridad']) for a in general['alertas']],
            [
                ('instructor', 'Ciro Sin Equipo', 0),
                ('ficha', 'Ficha 2900002', 0),
                ('instructor', 'Beto Agrícola', 1),
                ('ficha', 'Ficha 2900003', 1),
            ],
        )

        # Compatibilidad al pasar grupos sin semanas precalculadas (salida directa de agrupar_por_equipo).
        grupos_basicos = pi.agrupar_por_equipo(pi.ocupacion([self.ana], desde, hasta))
        general_basico = pp.construir_perspectiva_general(filas, grupos_basicos, {'programas': [], 'alertas_fichas': []}, semanas)
        self.assertEqual(len(general_basico['resumen_equipos_semanas'][0]['semanas']), 4)
        self.assertIsNone(general_basico['resumen']['porcentaje_cobertura'])


if __name__ == '__main__':
    unittest.main()
