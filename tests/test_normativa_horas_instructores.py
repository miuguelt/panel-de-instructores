"""Pruebas del catálogo normativo de horas para planta y contratistas (OPS)."""

import unittest

from app.models.instructor import VINCULACION_CONTRATISTA, VINCULACION_PLANTA
from app.services.normativa_horas_instructores import (
    NORMAS_HORAS,
    explicacion_riesgo_horas,
    norma_corta_para,
    sustento_normativo_horas,
)


class NormativaHorasInstructoresTest(unittest.TestCase):
    def test_catalogo_completo_con_urls_oficiales_https(self):
        esperadas = {
            'res_0642_2004_directas',
            'res_0642_2004_complementarias',
            'decreto_249_2004_art24',
            'decretos_1014_1042_1978',
            'circular_074_2023_almuerzo',
            'concepto_43348_2026_sindical',
            'ley_80_1993_ops',
            'decreto_1082_2015_ops',
            'circular_sena_contratistas',
        }
        self.assertEqual(set(NORMAS_HORAS.keys()), esperadas)
        campos = {'id', 'titulo', 'referencia', 'referencia_corta', 'entidad', 'cita', 'url_oficial', 'etiqueta_enlace'}
        for clave, norma in NORMAS_HORAS.items():
            self.assertEqual(norma['id'], clave)
            self.assertTrue(campos.issubset(norma.keys()))
            self.assertTrue(norma['url_oficial'].startswith('https://'))
            self.assertTrue(norma['cita'].strip())

    def test_norma_corta_por_vinculacion_y_estado(self):
        self.assertIn('42,5 h/sem', norma_corta_para(VINCULACION_PLANTA, 'exceso_critico'))
        self.assertIn('0642/2004', norma_corta_para(VINCULACION_PLANTA, 'pasado_horas'))
        self.assertIn('0642/2004', norma_corta_para(VINCULACION_PLANTA, 'bajo_horas'))
        self.assertIn('Ley 80/1993', norma_corta_para(VINCULACION_CONTRATISTA, 'pasado_horas'))
        self.assertIn('Circular SENA 3-2026-000216', norma_corta_para(VINCULACION_CONTRATISTA, 'bajo_horas'))
        self.assertIn('Sin vinculación', norma_corta_para(None, 'sin_definir'))

    def test_sustento_normativo_orden_y_contenido(self):
        critico = sustento_normativo_horas(VINCULACION_PLANTA, 'exceso_critico')
        self.assertEqual(critico[0]['id'], 'decretos_1014_1042_1978')
        base = sustento_normativo_horas(VINCULACION_PLANTA, 'bajo_horas')
        self.assertEqual(base[0]['id'], 'res_0642_2004_directas')
        ops = sustento_normativo_horas(VINCULACION_CONTRATISTA, 'pasado_horas')
        self.assertEqual([n['id'] for n in ops], [
            'circular_sena_contratistas',
            'ley_80_1993_ops',
            'decreto_1082_2015_ops',
        ])
        self.assertEqual(sustento_normativo_horas(None, 'sin_definir'), [])

    def test_explicacion_riesgo_para_cada_caso(self):
        self.assertIn('42,5', explicacion_riesgo_horas(VINCULACION_PLANTA, 'exceso_critico'))
        self.assertIn('10,5', explicacion_riesgo_horas(VINCULACION_PLANTA, 'pasado_horas'))
        self.assertIn('subutilización', explicacion_riesgo_horas(VINCULACION_PLANTA, 'bajo_horas'))
        self.assertIn('Cumple', explicacion_riesgo_horas(VINCULACION_PLANTA, 'cumple'))

        self.assertIn('contrato realidad', explicacion_riesgo_horas(VINCULACION_CONTRATISTA, 'pasado_horas'))
        self.assertIn('subejecución', explicacion_riesgo_horas(VINCULACION_CONTRATISTA, 'bajo_horas'))
        self.assertIn('vigentes', explicacion_riesgo_horas(VINCULACION_CONTRATISTA, 'fuera_vigencia'))
        self.assertIn('pactadas', explicacion_riesgo_horas(VINCULACION_CONTRATISTA, 'cumple'))

        self.assertIn('Define', explicacion_riesgo_horas(None, 'sin_definir'))
