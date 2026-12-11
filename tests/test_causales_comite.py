"""Tier 1: motor puro de causales para remitir aprendices al comité (Acuerdo 009 de 2024)."""

from datetime import date, datetime

import pytest

from app.services import causales_comite as motor
from app.services.debido_proceso import ReglaDebidoProceso
from app.services.normativa_sena import FUNDAMENTOS, validar_catalogo
from app.services.remisiones_comite import (
    TRANSICIONES, cierres_permitidos, estado_tras_decision, validar_cierre, validar_transicion,
)

D = date


def _claves(causales):
    return [c['clave'] for c in causales]


# ---------------------------------------------------------------- utilidades

def test_fecha_texto_acepta_varios_tipos():
    assert motor.fecha_texto(None) == ''
    assert motor.fecha_texto('ya formateada') == 'ya formateada'
    assert motor.fecha_texto(D(2026, 3, 9)) == '09/03/2026'
    assert motor.fecha_texto(datetime(2026, 3, 9, 10, 5)) == '09/03/2026'


def test_lista_fechas_recorta_con_total():
    fechas = [D(2026, 1, d) for d in range(1, 6)]
    assert motor.lista_fechas(fechas[:2]) == '01/01/2026, 02/01/2026'
    assert motor.lista_fechas(fechas, maximo=2) == '01/01/2026, 02/01/2026 y 3 más'


def test_racha_mas_larga_se_corta_con_otro_estado():
    registros = [(1, 'FALTA'), (2, 'FALTA'), (3, 'ASISTE'), (4, 'FALTA'), (5, 'FALTA'), (6, 'FALTA'),
                 (7, 'TARDANZA')]
    assert motor.racha_mas_larga(registros) == [4, 5, 6]
    assert motor.racha_mas_larga([]) == []


# ---------------------------------------------------------------- madurez del debido proceso

def test_madurez_no_aplica_para_remision_directa():
    assert motor.madurez_debido_proceso('desercion', False, [], [])['estado'] == 'no_aplica'
    # Un tipo sin medidas definidas también procede directo.
    assert motor.madurez_debido_proceso('desercion', True, [], [])['estado'] == 'no_aplica'


def test_madurez_incompleta_lista_lo_que_falta():
    sin_nada = motor.madurez_debido_proceso('academica', True, [], [])
    assert sin_nada['estado'] == 'incompleto'
    assert sin_nada['faltantes'][0].startswith('2 llamados de atención académico')
    assert 'plan de mejoramiento' in sin_nada['faltantes'][1]
    assert 'Art. 46' in sin_nada['mensaje']

    un_llamado = motor.madurez_debido_proceso(
        'disciplinaria', True, [{'tipo': 'disciplinario'}, {'tipo': 'academico'}], [{'estado': 'vencido'}])
    assert un_llamado['faltantes'] == ['1 llamado de atención disciplinario por escrito']


def test_madurez_completa():
    resultado = motor.madurez_debido_proceso(
        'academica', True, [{'tipo': 'academico'}, {'tipo': 'academico'}],
        [{'estado': 'cumplido'}, {'estado': 'vencido'}])
    assert resultado == {'estado': 'completo', 'faltantes': [], 'mensaje': resultado['mensaje']}
    assert 'par. 4' in resultado['mensaje']


# ---------------------------------------------------------------- evaluación

def test_sin_hechos_no_hay_causales():
    assert motor.evaluar_causales({}) == []


def test_desercion_consecutivas_y_acumuladas():
    registros = [(D(2026, 2, d), 'FALTA') for d in (2, 3, 4)] + [(D(2026, 2, 5), 'ASISTE')] + \
                [(D(2026, 2, d), 'FALTA') for d in (9, 10)]
    causales = motor.evaluar_causales({'registros': registros})
    assert _claves(causales) == ['desercion_consecutivas', 'desercion_acumuladas']
    consecutivas, acumuladas = causales
    assert consecutivas['evidencia']['faltas_seguidas'] == 3
    assert consecutivas['madurez']['estado'] == 'no_aplica'
    assert acumuladas['evidencia']['faltas_acumuladas'] == 5
    assert '5 inasistencias' in acumuladas['resumen']


def test_acumuladas_no_duplica_la_racha():
    registros = [(D(2026, 2, d), 'FALTA') for d in range(1, 6)]
    assert _claves(motor.evaluar_causales({'registros': registros})) == ['desercion_consecutivas']


def test_umbrales_personalizados():
    registros = [(D(2026, 2, 1), 'FALTA'), (D(2026, 2, 2), 'FALTA')]
    assert motor.evaluar_causales({'registros': registros}) == []
    assert _claves(motor.evaluar_causales({'registros': registros}, {'consecutivas': 2})) == [
        'desercion_consecutivas']


def test_incumplimiento_evidencias_con_y_sin_fecha():
    tareas = [
        {'titulo': 'Taller 1', 'fecha_limite': D(2026, 3, 1), 'motivo': 'evidencia rechazada'},
        {'titulo': 'Taller 2', 'fecha_limite': None},
        {'titulo': 'Taller 3', 'fecha_limite': D(2026, 3, 8), 'motivo': 'sin entrega'},
    ]
    causal = motor.evaluar_causales({'tareas_incumplidas': tareas})[0]
    assert causal['clave'] == 'incumplimiento_evidencias'
    assert causal['evidencia']['detalle'][0] == 'Taller 1 (evidencia rechazada, vencía el 01/03/2026)'
    assert causal['evidencia']['detalle'][1] == 'Taller 2 (sin entrega)'
    assert causal['madurez']['estado'] == 'incompleto'
    assert motor.evaluar_causales({'tareas_incumplidas': tareas[:2]}) == []


def test_plan_incumplido_singular_y_plural():
    uno = motor.evaluar_causales({'planes': [{'estado': 'vencido', 'fecha_creacion': D(2026, 1, 5),
                                              'fecha_limite': None, 'actividades': 'Taller'}]})[0]
    assert uno['resumen'] == '1 plan de mejoramiento vencido sin cumplir.'
    assert 'límite sin fecha: Taller' in uno['evidencia']['detalle'][0]
    dos = motor.evaluar_causales({'planes': [{'estado': 'vencido'}, {'estado': 'vencido'},
                                             {'estado': 'pendiente'}]})[0]
    assert dos['resumen'] == '2 planes de mejoramiento vencidos sin cumplir.'


def test_raps_solo_al_terminar_lectiva():
    assert motor.evaluar_causales({'raps_pendientes': 2, 'fase': 'lectiva'}) == []
    assert motor.evaluar_causales({'raps_pendientes': 0, 'fase': 'productiva'}) == []
    uno = motor.evaluar_causales({'raps_pendientes': 1, 'fase': 'finalizada'})[0]
    assert uno['resumen'].startswith('1 resultado de aprendizaje')
    varios = motor.evaluar_causales({'raps_pendientes': '3', 'fase': 'productiva'})[0]
    assert varios['resumen'].startswith('3 resultados')


def test_conducta_y_tardanzas_respetan_umbral_desactivado():
    notas = [{'fecha': D(2026, 4, d), 'descripcion': 'Uso del celular'} for d in (1, 2, 3)]
    tardanzas = [D(2026, 4, d) for d in (6, 7, 8)]
    causales = motor.evaluar_causales({'notas_negativas': notas, 'tardanzas': tardanzas})
    assert _claves(causales) == ['conducta_reiterada', 'impuntualidad_reiterada']
    assert causales[0]['evidencia']['detalle'][0] == '01/04/2026: Uso del celular'
    apagado = motor.evaluar_causales({'notas_negativas': notas, 'tardanzas': tardanzas},
                                     {'notas': 0, 'tardanzas': 0})
    assert apagado == []


def test_productiva_reintegro_y_seguimiento():
    productiva = motor.evaluar_causales({
        'productiva': {'motivo': 'Ficha terminada sin productiva'},
        'productiva_sin_seguimiento': {'dias': 90, 'momentos_faltantes': ['concertación']},
        'reintegro': {'motivo': 'Aplazamiento vencido', 'nivel': 'roja'},
    })
    # Con productiva no culminada no se repite la causal de falta de seguimiento.
    assert _claves(productiva) == ['productiva_no_culminada', 'reintegro_no_gestionado']
    assert productiva[0]['resumen'] == 'Ficha terminada sin productiva'

    sin_seguimiento = motor.evaluar_causales({
        'productiva_sin_seguimiento': {'dias': 75, 'momentos_faltantes': []},
        'reintegro': {'motivo': 'Por vencer', 'nivel': 'amarilla'},
    })
    assert _claves(sin_seguimiento) == ['productiva_sin_seguimiento']
    assert sin_seguimiento[0]['resumen'] == '75 días en etapa productiva sin registros de seguimiento.'
    con_momentos = motor.evaluar_causales({
        'productiva_sin_seguimiento': {'dias': 61, 'momentos_faltantes': ['concertación', 'parcial']}})
    assert con_momentos[0]['resumen'].endswith('sin concertación, parcial.')


# ---------------------------------------------------------------- causales manuales y resumen

def test_causal_manual_valida_clave_y_descripcion():
    with pytest.raises(ValueError, match='no existe'):
        motor.causal_manual('inventada', 'Una descripción suficientemente larga.')
    with pytest.raises(ValueError, match='20 caracteres'):
        motor.causal_manual('fraude_academico', '  corta ')
    with pytest.raises(ValueError):
        motor.causal_manual('fraude_academico', None)
    causal = motor.causal_manual('sustancias_armas', '  Ingresó un arma blanca al ambiente.  ')
    assert causal['origen'] == 'manual'
    assert causal['resumen'] == 'Ingresó un arma blanca al ambiente.'
    assert causal['calificacion_sugerida'] == 'gravisima'
    assert causal['madurez']['estado'] == 'no_aplica'


def test_catalogo_manual_excluye_automaticas():
    claves = [c['clave'] for c in motor.catalogo_manual()]
    assert 'fraude_academico' in claves and 'otra_causal' in claves
    assert 'desercion_consecutivas' not in claves


@pytest.mark.parametrize('tipos, esperado', [
    ([], 'academica'),
    (['disciplinaria'], 'disciplinaria'),
    (['disciplinaria', 'academica'], 'academica_disciplinaria'),
    (['desercion', 'disciplinaria'], 'academica_disciplinaria'),
    (['desercion', 'academica'], 'desercion'),
    (['academica'], 'academica'),
])
def test_tipo_falta_combinado(tipos, esperado):
    assert motor.tipo_falta_combinado([{'tipo_falta': t} for t in tipos]) == esperado


def test_calificacion_sugerida_toma_la_mas_alta():
    assert motor.calificacion_sugerida([]) == 'leve'
    assert motor.calificacion_sugerida([{'calificacion_sugerida': 'grave'}, {}]) == 'grave'
    assert motor.calificacion_sugerida([{'calificacion_sugerida': 'desconocida'},
                                        {'calificacion_sugerida': 'gravisima'}]) == 'gravisima'


def test_fundamentos_unicos_conserva_orden():
    causales = [{'fundamentos': ['a', 'b']}, {'fundamentos': ['b', 'c']}, {}]
    assert motor.fundamentos_unicos(causales, adicionales=('c', 'd')) == ['a', 'b', 'c', 'd']
    assert motor.fundamentos_unicos([])[-1] == 'debido_proceso'


def test_resumen_riesgo():
    assert motor.resumen_riesgo([])['nivel'] == 'sin_causales'
    prematura = {'madurez': {'estado': 'incompleto'}}
    directa = {'madurez': {'estado': 'no_aplica'}}
    assert motor.resumen_riesgo([prematura]) == {
        'nivel': 'medidas_pendientes', 'texto': '1 causal detectada; faltan medidas formativas'}
    assert motor.resumen_riesgo([prematura, directa]) == {'nivel': 'procede', 'texto': '2 causales detectadas'}


def test_catalogo_cita_fundamentos_verificados():
    assert validar_catalogo() == []
    for clave, base in motor.CATALOGO_CAUSALES.items():
        for fundamento in base['fundamentos']:
            assert fundamento in FUNDAMENTOS, f'{clave} cita {fundamento} inexistente'
            assert FUNDAMENTOS[fundamento]['verificado'], f'{fundamento} sin verificar'
        assert base['calificacion'] in motor.ORDEN_CALIFICACION
    for clave in ('procedimiento_comite', 'citacion_comite', 'debido_proceso'):
        assert clave in FUNDAMENTOS


# ---------------------------------------------------------------- transiciones de la remisión

def test_validar_transicion():
    validar_transicion('borrador', 'radicar')
    for estado in TRANSICIONES['cerrar']:
        validar_transicion(estado, 'cerrar')
    with pytest.raises(ReglaDebidoProceso, match='no reconocida'):
        validar_transicion('borrador', 'volar')
    with pytest.raises(ReglaDebidoProceso, match='no procede'):
        validar_transicion('cerrada', 'citar')


def test_estado_tras_decision():
    assert estado_tras_decision('plan_concertado') == 'en_cumplimiento'
    assert estado_tras_decision('condicionamiento') == 'en_cumplimiento'
    assert estado_tras_decision('cancelacion') == 'decidida'


def test_cierres_permitidos_y_validar_cierre():
    assert cierres_permitidos(None) == {'archivo', 'sin_merito'}
    assert cierres_permitidos('cancelacion') == {'cancelacion'}
    assert cierres_permitidos('decision_rara') == {'archivo', 'sin_merito'}
    validar_cierre('plan_concertado', 'cumplio', 'Cumplió todas las actividades del plan.')
    with pytest.raises(ReglaDebidoProceso, match='Seleccione'):
        validar_cierre(None, 'inventado', 'Motivo suficientemente largo.')
    with pytest.raises(ReglaDebidoProceso, match='no corresponde'):
        validar_cierre(None, 'cumplio', 'Motivo suficientemente largo.')
    with pytest.raises(ReglaDebidoProceso, match='15 caracteres'):
        validar_cierre('sin_sancion', 'archivo', 'corto')
    with pytest.raises(ReglaDebidoProceso):
        validar_cierre('sin_sancion', 'archivo', None)
