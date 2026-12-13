"""Tier 1: pure catalogue rules (normalisation, area inference, allow-lists)."""

import json
import unittest

from app.domain import catalogo_formacion as d
from app.services.catalogo_formacion import RUTA_CATALOGO

PALABRAS = {
    'Sistemas': ['sistemas', 'informatica'],
    'Sistemas Integrados de Gestión (SIG)': ['sistemas integrados de gestion'],
    'Contable': ['contabilidad'],
    'Otra con vacío': ['', '  '],
}


class NormalizarTest(unittest.TestCase):
    def test_quita_tildes_mayusculas_y_signos(self):
        self.assertEqual(d.normalizar('  Ingeniería  de Sistemas!! '), 'ingenieria de sistemas')
        self.assertEqual(d.normalizar(None), '')
        self.assertEqual(d.normalizar(''), '')


class AreaPorTextoTest(unittest.TestCase):
    def test_gana_la_palabra_mas_larga(self):
        self.assertEqual(d.area_por_texto('Tecnólogo en Sistemas Integrados de Gestión', PALABRAS),
                         'Sistemas Integrados de Gestión (SIG)')
        self.assertEqual(d.area_por_texto('Técnico en Sistemas', PALABRAS), 'Sistemas')

    def test_coincide_por_palabra_completa(self):
        self.assertIsNone(d.area_por_texto('Ecosistemas', PALABRAS))

    def test_sin_texto_o_sin_coincidencia(self):
        self.assertIsNone(d.area_por_texto('', PALABRAS))
        self.assertIsNone(d.area_por_texto('Cocina', PALABRAS))


class AreaDeProgramaYCarreraTest(unittest.TestCase):
    def test_codigo_conocido_prevalece(self):
        self.assertEqual(d.area_de_programa(' 228118 ', 'Contabilidad', {'228118': 'Sistemas'}, PALABRAS),
                         'Sistemas')

    def test_sin_codigo_infiere_por_nombre(self):
        self.assertEqual(d.area_de_programa(None, 'Contabilidad y finanzas', {}, PALABRAS), 'Contable')
        self.assertEqual(d.area_de_programa('999', 'Contabilidad', {'1': 'Sistemas'}, PALABRAS), 'Contable')

    def test_carrera_exacta_y_libre(self):
        carreras = {'Contaduría Pública': 'Contable'}
        self.assertEqual(d.area_de_carrera('contaduria publica', carreras, PALABRAS), 'Contable')
        self.assertEqual(d.area_de_carrera('Ingeniero en informática', carreras, PALABRAS), 'Sistemas')
        self.assertIsNone(d.area_de_carrera('', carreras, PALABRAS))


class ListasTest(unittest.TestCase):
    def test_correos_lista(self):
        self.assertEqual(d.correos_lista(' A@x.co; b@y.co ,, '), {'a@x.co', 'b@y.co'})
        self.assertEqual(d.correos_lista(None), set())

    def test_dominio_permitido(self):
        self.assertTrue(d.dominio_permitido('a@gmail.com', set()))
        self.assertTrue(d.dominio_permitido('a@SENA.edu.co', {'@sena.edu.co'}))
        self.assertFalse(d.dominio_permitido('a@gmail.com', {'sena.edu.co'}))
        self.assertFalse(d.dominio_permitido('sin-arroba', {'sena.edu.co'}))


class CatalogoCgaoTest(unittest.TestCase):
    """The shipped catalogue must stay consistent with the 25-mar-2026 node meeting."""

    def setUp(self):
        self.datos = json.loads(RUTA_CATALOGO.read_text(encoding='utf-8'))
        self.palabras = {a['nombre']: a['palabras'] for n in self.datos['nodos'] for a in n['areas']}

    def test_cuatro_nodos_y_34_areas_unicas(self):
        self.assertEqual(len(self.datos['nodos']), 4)
        self.assertEqual(len(self.palabras), 34)

    def test_carreras_y_programas_apuntan_a_areas_existentes(self):
        for item in self.datos['carreras'] + self.datos['programas']:
            self.assertIn(item['area'], self.palabras, item['nombre'])

    def test_nombre_de_cada_programa_infiere_su_area_declarada(self):
        for programa in self.datos['programas']:
            self.assertEqual(d.area_por_texto(programa['nombre'], self.palabras), programa['area'],
                             programa['nombre'])

    def test_nombre_de_cada_carrera_infiere_su_area_declarada(self):
        for carrera in self.datos['carreras']:
            self.assertEqual(d.area_por_texto(carrera['nombre'], self.palabras), carrera['area'],
                             carrera['nombre'])
