"""Tier 1: escenarios de causales y su redacción objetiva (sin base de datos ni mocks)."""

import re
from datetime import date, datetime

import pytest

from app.services.causales_comite import CATALOGO_CAUSALES
from app.services.causales_escenarios import (
    ESCENARIOS, calificacion_con_escenarios, catalogo_completo, escenario, escenarios_de,
    fecha_desde_texto, fundamentos_con_escenarios, redactar_escenario,
)
from app.services.normativa_sena import FUNDAMENTOS, validar_catalogo


def test_catalogo_normativo_valido_con_fundamentos_nuevos():
    assert validar_catalogo() == []
    for clave in ('deber_novedades', 'deber_seguridad', 'deber_plataformas', 'deber_documentacion',
                  'prohibicion_evasion', 'prohibicion_rayar_publicar', 'prohibicion_discriminacion'):
        assert FUNDAMENTOS[clave]['verificado'] is True


def test_todo_escenario_pertenece_a_una_causal_y_cita_fundamentos_existentes():
    for clave, lista in ESCENARIOS.items():
        assert clave in CATALOGO_CAUSALES
        claves = [e['clave'] for e in lista]
        assert len(claves) == len(set(claves)), clave
        for item in lista:
            assert item['etiqueta'] and item['conducta']
            assert item['calificacion'] in (None, 'leve', 'grave', 'gravisima')
            for fundamento in item['fundamentos']:
                assert fundamento in FUNDAMENTOS, (clave, item['clave'], fundamento)


def test_todo_fundamento_del_catalogo_existe():
    for clave, causal in CATALOGO_CAUSALES.items():
        for fundamento in causal['fundamentos']:
            assert fundamento in FUNDAMENTOS, (clave, fundamento)


@pytest.mark.parametrize('clave,clave_escenario', [
    (clave, item['clave']) for clave, lista in ESCENARIOS.items() for item in lista
])
def test_cada_escenario_redacta_sin_marcadores(clave, clave_escenario):
    for datos in ({}, {'fecha': '2026-11-03', 'lugar': 'ambiente 204', 'testigos': 'Ana Díaz'}):
        texto = redactar_escenario(clave, clave_escenario, **datos)
        assert not re.search(r'[{}]', texto)
        assert texto.endswith('.')
        assert 'aprendiz' in texto


def test_escenarios_de_y_escenario():
    assert escenarios_de('clave_inexistente') == []
    assert escenarios_de('convivencia')[0]['clave'] == 'agresion_verbal'
    assert escenario('convivencia', 'agresion_fisica')['calificacion'] == 'gravisima'
    assert escenario('convivencia', 'no_existe') is None
    assert escenario('no_existe', 'agresion_fisica') is None


@pytest.mark.parametrize('valor,esperado', [
    (datetime(2026, 3, 4, 10, 30), date(2026, 3, 4)),
    (date(2026, 3, 4), date(2026, 3, 4)),
    ('2026-03-04', date(2026, 3, 4)),
    (' 2026-03-04 ', date(2026, 3, 4)),
    ('04/03/2026', None),
    ('', None),
    (None, None),
])
def test_fecha_desde_texto(valor, esperado):
    assert fecha_desde_texto(valor) == esperado


def test_redaccion_completa_con_fecha_lugar_detalle_y_testigos():
    texto = redactar_escenario('convivencia', 'agresion_verbal', fecha='2026-11-03', lugar='el ambiente 204',
                               testigos='Juan Díaz.', detalle='durante la socialización.')
    assert texto.startswith('El 3 de noviembre de 2026, en el ambiente 204, el aprendiz ')
    assert 'Durante la socialización.' in texto
    assert texto.endswith('Lo presenciaron: Juan Díaz.')


def test_redaccion_solo_con_lugar_y_sin_escenario():
    texto = redactar_escenario('otra_causal', None, lugar='la cafetería')
    assert texto == ('En la cafetería, el aprendiz incurrió en la situación descrita: '
                     f"{CATALOGO_CAUSALES['otra_causal']['titulo'].lower()}.")


def test_redaccion_solo_con_fecha_y_sin_datos():
    assert redactar_escenario('convivencia', 'amenaza', fecha=date(2026, 1, 15)).startswith('El 15 de enero de 2026, el aprendiz')
    assert redactar_escenario('convivencia', 'amenaza').startswith('El aprendiz ')


def test_calificacion_sube_con_el_escenario_mas_grave():
    base = CATALOGO_CAUSALES['convivencia']['calificacion']
    assert calificacion_con_escenarios('convivencia', []) == base
    assert calificacion_con_escenarios('convivencia', ['agresion_verbal', 'no_existe']) == base
    assert calificacion_con_escenarios('convivencia', ['agresion_verbal', 'agresion_fisica']) == 'gravisima'


def test_fundamentos_suman_los_del_escenario_sin_repetir():
    base = list(CATALOGO_CAUSALES['convivencia']['fundamentos'])
    assert fundamentos_con_escenarios('convivencia', []) == base
    con_extra = fundamentos_con_escenarios('convivencia', ['discriminacion', 'discriminacion', 'no_existe'])
    assert con_extra[:len(base)] == base
    assert con_extra.count('prohibicion_discriminacion') == 1


def test_catalogo_completo_incluye_todas_las_causales_con_escenarios():
    completo = catalogo_completo()
    assert [c['clave'] for c in completo] == list(CATALOGO_CAUSALES)
    convivencia = next(c for c in completo if c['clave'] == 'convivencia')
    assert convivencia['escenarios'] and convivencia['automatica'] is False
    assert next(c for c in completo if c['clave'] == 'otra_causal')['escenarios'] == []
