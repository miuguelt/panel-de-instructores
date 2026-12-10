"""Pruebas Tier 1 de la lectura y validación de calificaciones en lote."""

import unittest
from types import SimpleNamespace

from werkzeug.datastructures import MultiDict

from app.services.evaluacion_evidencias import (
    MAX_LONGITUD_CALIFICACION,
    MAX_LONGITUD_FEEDBACK,
    entrega_pertenece_al_aprendiz,
    leer_evaluaciones,
    leer_ids,
    normalizar_estado_revision,
    validar_calificacion,
)


class ValidarCalificacionTest(unittest.TestCase):
    def test_normaliza_y_valida(self):
        self.assertEqual(validar_calificacion('  4.5 '), ('4.5', None))
        self.assertEqual(validar_calificacion(''), (None, None))
        self.assertEqual(validar_calificacion(None), (None, None))
        self.assertEqual(validar_calificacion('  ', obligatoria=True), (None, 'La nota es obligatoria.'))
        larga = 'x' * (MAX_LONGITUD_CALIFICACION + 1)
        self.assertEqual(
            validar_calificacion(larga),
            (None, f'La nota no puede superar {MAX_LONGITUD_CALIFICACION} caracteres.'),
        )

    def test_estado_revision(self):
        self.assertEqual(normalizar_estado_revision('rechazada'), 'rechazada')
        self.assertEqual(normalizar_estado_revision(' aprobada '), 'aprobada')
        self.assertEqual(normalizar_estado_revision('borrada'), 'aprobada')
        self.assertEqual(normalizar_estado_revision(None), 'aprobada')

    def test_leer_ids_descarta_invalidos_y_duplicados(self):
        self.assertEqual(leer_ids(['3', ' 1 ', 'x', None, '3', '0', '-2', 7]), [3, 1, 7])


class LeerEvaluacionesTest(unittest.TestCase):
    def test_lee_cada_entrega_con_sus_campos(self):
        form = MultiDict([
            ('entrega_ids', '10'), ('entrega_ids', '11'), ('entrega_ids', '10'), ('entrega_ids', 'abc'),
            ('calificacion_10', ' 4.8 '), ('estado_revision_10', 'rechazada'), ('feedback_10', '  Mejorar pruebas  '),
            ('calificacion_11', 'A'), ('estado_revision_11', 'inventado'), ('feedback_11', '   '),
        ])
        evaluaciones, errores = leer_evaluaciones(form)
        self.assertEqual(errores, {})
        self.assertEqual(evaluaciones, [
            {'entrega_id': 10, 'calificacion': '4.8', 'estado_revision': 'rechazada', 'feedback': 'Mejorar pruebas'},
            {'entrega_id': 11, 'calificacion': 'A', 'estado_revision': 'aprobada', 'feedback': None},
        ])

    def test_reporta_errores_por_entrega_y_recorta_feedback(self):
        form = MultiDict([
            ('entrega_ids', '1'), ('entrega_ids', '2'), ('entrega_ids', '3'),
            ('calificacion_1', ''),
            ('calificacion_2', '12345678901'),
            ('calificacion_3', '5'), ('feedback_3', 'y' * (MAX_LONGITUD_FEEDBACK + 40)),
        ])
        evaluaciones, errores = leer_evaluaciones(form)
        self.assertEqual(set(errores), {1, 2})
        self.assertEqual(errores[1], 'La nota es obligatoria.')
        self.assertEqual(len(evaluaciones), 1)
        self.assertEqual(len(evaluaciones[0]['feedback']), MAX_LONGITUD_FEEDBACK)

    def test_sin_seleccion(self):
        self.assertEqual(leer_evaluaciones(MultiDict()), ([], {}))


class PertenenciaTest(unittest.TestCase):
    def test_individual_grupal_y_ajena(self):
        propia = SimpleNamespace(aprendiz_id=5, grupo_id=None)
        ajena = SimpleNamespace(aprendiz_id=6, grupo_id=None)
        de_su_grupo = SimpleNamespace(aprendiz_id=6, grupo_id=20)
        de_otro_grupo = SimpleNamespace(aprendiz_id=5, grupo_id=21)
        self.assertTrue(entrega_pertenece_al_aprendiz(propia, 5, [20]))
        self.assertFalse(entrega_pertenece_al_aprendiz(ajena, 5, [20]))
        self.assertTrue(entrega_pertenece_al_aprendiz(de_su_grupo, 5, {20}))
        self.assertFalse(entrega_pertenece_al_aprendiz(de_otro_grupo, 5, [20]))


if __name__ == '__main__':
    unittest.main()
