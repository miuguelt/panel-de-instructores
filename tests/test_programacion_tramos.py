"""Pruebas del servicio modular de tramos: liberar tramo y reemplazar instructor."""

import unittest
from datetime import date

from app import create_app, db
from app.models import (
    AsignacionProgramacion, EquipoEjecutor, Ficha, FichaCompetenciaProgramacion, Instructor,
)
from app.services import programacion_instructores as pi
from app.services import programacion_tramos as pt

COMP = 'Desarrollar la solución de software'


class BaseTramosTest(unittest.TestCase):
    def setUp(self):
        self.app = create_app({
            'TESTING': True, 'SQLALCHEMY_DATABASE_URI': 'sqlite:///:memory:',
            'SQLALCHEMY_ENGINE_OPTIONS': {}, 'WTF_CSRF_ENABLED': False, 'RATELIMIT_ENABLED': False,
        })
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.create_all()
        self.sistemas = EquipoEjecutor(nombre='Sistemas')
        self.agricola = EquipoEjecutor(nombre='Agrícola')
        db.session.add_all([self.sistemas, self.agricola])
        db.session.flush()
        self.ana = self._instructor('Ana Sistemas', 'ana', self.sistemas)
        self.eva = self._instructor('Eva Sistemas', 'eva', self.sistemas)
        self.beto = self._instructor('Beto Agrícola', 'beto', self.agricola)
        self.ficha_sis = Ficha(codigo='2900001', nombre_programa='ADSO', instructor_id=self.ana.id)
        self.ficha_agr = Ficha(codigo='2900002', nombre_programa='Agropecuaria', instructor_id=self.beto.id)
        db.session.add_all([self.ficha_sis, self.ficha_agr])
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def _instructor(self, nombre, usuario, equipo, activo=True):
        inst = Instructor(
            nombre=nombre, correo=f'{usuario}@sena.edu.co', rol='colaborador',
            equipo_id=equipo.id if equipo else None, activo=activo,
        )
        inst.set_password('Clave123!')
        db.session.add(inst)
        db.session.flush()
        return inst

    def _crear(self, **cambios):
        datos = {
            'instructor_id': self.ana.id,
            'ficha_id': self.ficha_sis.id,
            'competencia': COMP,
            'modo': 'semanas',
            'fecha_inicio': '2026-11-02',
            'fecha_fin': '2026-11-20',
            'dias_semana': ['0', '1', '2', '3', '4'],
            'jornada': 'manana',
        }
        datos.update(cambios)
        return pi.guardar_asignacion(datos, creado_por_id=self.ana.id)


class LiberarTramoTest(BaseTramosTest):
    def test_elimina_toda_la_asignacion_exacta_o_mas_amplia(self):
        asig = self._crear(fecha_inicio='2026-11-16', fecha_fin='2026-11-20')
        res = pt.liberar_tramo_asignacion(asig, date(2026, 11, 1), date(2026, 11, 30))
        self.assertEqual(res['accion'], 'eliminada')
        self.assertEqual(res['asignaciones'], [])
        self.assertEqual(AsignacionProgramacion.query.count(), 0)

    def test_elimina_si_solo_queda_dia_festivo_sin_habiles(self):
        asig = self._crear(fecha_inicio='2026-11-16', fecha_fin='2026-11-20')
        res = pt.liberar_tramo_asignacion(asig, '2026-11-17', '2026-11-20')
        self.assertEqual(res['accion'], 'eliminada')
        self.assertEqual(AsignacionProgramacion.query.count(), 0)

    def test_recorta_fin_y_resincroniza_planeacion(self):
        asig = self._crear()
        res = pt.liberar_tramo_asignacion(asig, '2026-11-16', '2026-11-20')
        self.assertEqual(res['accion'], 'recortada_fin')
        self.assertEqual(len(res['asignaciones']), 1)
        self.assertEqual(res['asignaciones'][0].fecha_inicio, date(2026, 11, 2))
        self.assertEqual(res['asignaciones'][0].fecha_fin, date(2026, 11, 15))
        prog = FichaCompetenciaProgramacion.query.filter_by(ficha_id=self.ficha_sis.id, competencia=COMP).one()
        self.assertEqual(prog.fecha_fin, date(2026, 11, 15))

    def test_recorta_inicio_y_resincroniza_planeacion(self):
        asig = self._crear()
        res = pt.liberar_tramo_asignacion(asig, '2026-11-02', '2026-11-08')
        self.assertEqual(res['accion'], 'recortada_inicio')
        self.assertEqual(res['asignaciones'][0].fecha_inicio, date(2026, 11, 9))
        self.assertEqual(res['asignaciones'][0].fecha_fin, date(2026, 11, 20))
        prog = FichaCompetenciaProgramacion.query.filter_by(ficha_id=self.ficha_sis.id, competencia=COMP).one()
        self.assertEqual(prog.fecha_inicio, date(2026, 11, 9))

    def test_divide_en_dos_asignaciones_si_libera_tramo_intermedio(self):
        asig = self._crear(competencia=None, observacion='Sede A')
        asig_id = asig.id
        res = pt.liberar_tramo_asignacion(asig, '2026-11-09', '2026-11-13', creado_por_id=self.eva.id)
        self.assertEqual(res['accion'], 'dividida')
        self.assertEqual(len(res['asignaciones']), 2)
        izq, der = res['asignaciones']
        self.assertEqual(izq.id, asig_id)
        self.assertEqual((izq.fecha_inicio, izq.fecha_fin), (date(2026, 11, 2), date(2026, 11, 8)))
        self.assertEqual((der.fecha_inicio, der.fecha_fin), (date(2026, 11, 14), date(2026, 11, 20)))
        self.assertEqual(der.observacion, 'Sede A')
        self.assertEqual(der.creado_por_id, self.eva.id)
        self.assertIsNone(der.competencia)
        self.assertEqual(FichaCompetenciaProgramacion.query.count(), 0)

    def test_validaciones_de_error_en_liberar(self):
        asig = self._crear()
        casos = [
            (None, '2026-11-02', '2026-11-06', 'asignación'),
            (asig, '', '2026-11-06', 'tramo'),
            (asig, '2026-11-02', 'invalida', 'tramo'),
            (asig, '2026-11-10', '2026-11-05', 'anterior'),
            (asig, '2026-10-01', '2026-10-15', 'fuera'),
            (asig, '2026-12-01', '2026-12-05', 'fuera'),
        ]
        for objetivo, desde, hasta, texto in casos:
            with self.subTest(objetivo=bool(objetivo), desde=desde, hasta=hasta):
                with self.assertRaises(pi.ErrorProgramacion) as err:
                    pt.liberar_tramo_asignacion(objetivo, desde, hasta)
                self.assertIn(texto, str(err.exception))


class ReemplazarInstructorTest(BaseTramosTest):
    def test_reemplazo_completo_con_orden_ascendente_y_descendente_de_ids(self):
        asig = self._crear(fecha_inicio='2026-11-17', fecha_fin='2026-11-20')
        res = pt.reemplazar_instructor_asignacion(asig, self.eva.id)
        self.assertEqual(res['accion'], 'reemplazada')
        self.assertEqual(res['reemplazo'].instructor_id, self.eva.id)
        self.assertEqual(res['restantes'], [])
        prog = FichaCompetenciaProgramacion.query.filter_by(ficha_id=self.ficha_sis.id, competencia=COMP).one()
        self.assertEqual(prog.instructor_id, self.eva.id)

        # Orden inverso (nuevo_id < actual_id): eva.id -> ana.id
        res_inv = pt.reemplazar_instructor_asignacion(res['reemplazo'], self.ana.id)
        self.assertEqual(res_inv['reemplazo'].instructor_id, self.ana.id)

    def test_reemplazo_recorta_fin_y_recorta_inicio(self):
        asig = self._crear()
        res_fin = pt.reemplazar_instructor_asignacion(asig, self.eva.id, fecha_desde='2026-11-16')
        self.assertEqual(res_fin['accion'], 'recortada_fin')
        self.assertEqual(res_fin['restantes'][0].fecha_fin, date(2026, 11, 15))
        self.assertEqual((res_fin['reemplazo'].fecha_inicio, res_fin['reemplazo'].fecha_fin),
                         (date(2026, 11, 16), date(2026, 11, 20)))
        self.assertEqual(res_fin['reemplazo'].instructor_id, self.eva.id)

        res_ini = pt.reemplazar_instructor_asignacion(res_fin['restantes'][0], self.eva.id, fecha_hasta='2026-11-06')
        self.assertEqual(res_ini['accion'], 'recortada_inicio')
        self.assertEqual(res_ini['restantes'][0].fecha_inicio, date(2026, 11, 7))
        self.assertEqual((res_ini['reemplazo'].fecha_inicio, res_ini['reemplazo'].fecha_fin),
                         (date(2026, 11, 2), date(2026, 11, 6)))

    def test_reemplazo_divide_tramo_intermedio_y_mantiene_atributos(self):
        asig = self._crear(competencia=None, observacion='Lab 2')
        res = pt.reemplazar_instructor_asignacion(
            asig, self.beto.id, fecha_desde='2026-11-09', fecha_hasta='2026-11-13',
            es_apoyo_transversal='si', creado_por_id=self.eva.id,
        )
        self.assertEqual(res['accion'], 'dividida')
        izq, der = res['restantes']
        rep = res['reemplazo']
        self.assertEqual((izq.instructor_id, izq.fecha_inicio, izq.fecha_fin, izq.es_apoyo_transversal),
                         (self.ana.id, date(2026, 11, 2), date(2026, 11, 8), False))
        self.assertEqual((rep.instructor_id, rep.fecha_inicio, rep.fecha_fin, rep.es_apoyo_transversal),
                         (self.beto.id, date(2026, 11, 9), date(2026, 11, 13), True))
        self.assertEqual((der.instructor_id, der.fecha_inicio, der.fecha_fin, der.es_apoyo_transversal),
                         (self.ana.id, date(2026, 11, 14), date(2026, 11, 20), False))
        self.assertEqual(rep.creado_por_id, self.eva.id)
        self.assertEqual(rep.etiqueta_competencia, 'Apoyo transversal')

    def test_reemplazo_valida_cruce_de_equipo_y_choques(self):
        asig_tecnica = self._crear()
        with self.assertRaises(pi.ErrorProgramacion) as err_tec:
            pt.reemplazar_instructor_asignacion(asig_tecnica, self.beto.id)
        self.assertEqual(err_tec.exception.codigo, 'cruce_equipo_tecnica')

        asig_sin_comp = self._crear(competencia=None, jornada='tarde')
        with self.assertRaises(pi.ErrorProgramacion) as err_apoyo:
            pt.reemplazar_instructor_asignacion(asig_sin_comp, self.beto.id, es_apoyo_transversal=False)
        self.assertEqual(err_apoyo.exception.codigo, 'requiere_confirmacion_transversal')
        self.assertEqual(err_apoyo.exception.detalle['equipo_instructor'], 'Agrícola')
        self.assertEqual(err_apoyo.exception.detalle['equipo_ficha'], 'Sistemas')

        # Choque del instructor de reemplazo en la misma jornada.
        self._crear(instructor_id=self.eva.id, fecha_inicio='2026-11-10', fecha_fin='2026-11-11',
                    ficha_id=self.ficha_sis.id, competencia='Ética', permitir_traslape_ficha=True)
        with self.assertRaises(pi.ErrorProgramacion) as err_choque:
            pt.reemplazar_instructor_asignacion(asig_tecnica, self.eva.id, fecha_desde='2026-11-09', fecha_hasta='2026-11-13')
        self.assertEqual(err_choque.exception.codigo, 'choque')
        self.assertEqual(err_choque.exception.detalle['fechas_choque'], ['2026-11-10', '2026-11-11'])
        self.assertEqual(
            AsignacionProgramacion.query.filter_by(instructor_id=self.ana.id, jornada='manana').count(),
            1,
        )

    def test_reemplazo_rechaza_entradas_invalidas_inactivo_y_tramo_sin_habiles(self):
        inactivo = self._instructor('Inactivo', 'inac', self.sistemas, activo=False)
        db.session.commit()
        asig = self._crear(fecha_inicio='2026-11-16', fecha_fin='2026-11-20')

        with self.assertRaises(pi.ErrorProgramacion):
            pt.reemplazar_instructor_asignacion(None, self.eva.id)
        for inst_id, desde, hasta, texto in [
            ('', None, None, 'activo'),
            ('abc', None, None, 'activo'),
            (999, None, None, 'activo'),
            (inactivo.id, None, None, 'activo'),
            (self.ana.id, None, None, 'distinto'),
            (self.eva.id, 'invalida', None, 'válidas'),
            (self.eva.id, None, 'invalida', 'válidas'),
            (self.eva.id, '2026-11-16', '2026-11-16', 'ningún día hábil'),
        ]:
            with self.subTest(inst_id=inst_id, desde=desde, hasta=hasta):
                with self.assertRaises(pi.ErrorProgramacion) as err:
                    pt.reemplazar_instructor_asignacion(asig, inst_id, fecha_desde=desde, fecha_hasta=hasta)
                self.assertIn(texto, str(err.exception))


if __name__ == '__main__':
    unittest.main()
