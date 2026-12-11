"""Tier 1: lectura del formulario de causales (escenarios, datos y matriz del lote)."""

from types import SimpleNamespace

import pytest

from app.services.causales_sugerencias import sugerir_causales
from app.services.remisiones_comite_formulario import (
    MINIMO_TEXTO, ErrorCausal, causales_seleccionadas, columnas_matriz, estado_guardado, lectores_con_respaldo,
)
from datetime import date


def formulario(campos):
    """Lectores equivalentes a request.form.get y request.form.getlist."""
    def leer(nombre):
        valor = campos.get(nombre)
        return valor[0] if isinstance(valor, list) else valor

    def leer_lista(nombre):
        valor = campos.get(nombre, [])
        return valor if isinstance(valor, list) else [valor]

    return leer, leer_lista


SUGERIDAS = sugerir_causales({
    'registros': [(date(2026, 10, d), 'FALTA') for d in (1, 2, 3)],
    'notas_negativas': [{'fecha': date(2026, 10, 5), 'categoria_clave': 'convivencia', 'descripcion': 'Insultó'}],
})


def test_sin_marcadas_devuelve_vacio():
    assert causales_seleccionadas(SUGERIDAS, [], *formulario({})) == []


def test_automatica_con_datos_conserva_su_resumen_y_admite_precision_vacia():
    resultado = causales_seleccionadas(SUGERIDAS, ['desercion_consecutivas'], *formulario({}))
    causal = resultado[0]
    assert causal['origen'] == 'auto'
    assert causal['descripcion_instructor'] == ''
    assert causal['resumen'].startswith('3 sesiones seguidas')
    assert causal['evidencia']['faltas_seguidas'] == 3
    assert causal['evidencia']['escenarios'] == [] and causal['evidencia']['fecha_hecho'] == ''


def test_automatica_con_escenario_redacta_la_precision():
    leer = formulario({'escenario_desercion_consecutivas': ['sin_contacto', 'no_existe']})
    causal = causales_seleccionadas(SUGERIDAS, ['desercion_consecutivas'], *leer)[0]
    assert causal['descripcion_instructor'].startswith('El aprendiz ')
    assert causal['evidencia']['escenarios'] == ['sin_contacto']
    assert causal['resumen'].startswith('3 sesiones seguidas')


def test_manual_desde_escenarios_con_datos_y_calificacion_elevada():
    leer = formulario({
        'escenario_convivencia': ['agresion_verbal', 'agresion_fisica'],
        'fecha_convivencia': '2026-10-05', 'lugar_convivencia': 'el ambiente 204',
        'testigos_convivencia': 'Ana Díaz',
    })
    causal = causales_seleccionadas(SUGERIDAS, ['convivencia'], *leer)[0]
    assert causal['origen'] == 'manual'
    assert causal['descripcion_instructor'].startswith('El 5 de octubre de 2026, en el ambiente 204, el aprendiz')
    assert causal['descripcion_instructor'].count('el aprendiz') + causal['descripcion_instructor'].count('El aprendiz') == 2
    assert causal['resumen'] == causal['descripcion_instructor']
    assert causal['calificacion_sugerida'] == 'gravisima'
    assert causal['evidencia']['fecha_hecho'] == '2026-10-05'
    assert causal['evidencia']['lugar_hecho'] == 'el ambiente 204'
    assert causal['evidencia']['testigos'] == 'Ana Díaz'
    assert causal['evidencia']['detalle'] == ['05/10/2026, Insultó']


def test_texto_del_instructor_tiene_prioridad_y_fecha_invalida_se_ignora():
    texto = 'El aprendiz empujó a un compañero en la fila del restaurante escolar.'
    leer = formulario({'texto_convivencia': texto, 'escenario_convivencia': ['agresion_fisica'],
                       'fecha_convivencia': '05/10/2026'})
    causal = causales_seleccionadas(SUGERIDAS, ['convivencia'], *leer)[0]
    assert causal['descripcion_instructor'] == texto
    assert causal['evidencia']['fecha_hecho'] == ''
    assert 'calificacion_faltas' in causal['fundamentos']


def test_causal_del_catalogo_no_sugerida_se_construye_con_madurez():
    causal = causales_seleccionadas([], ['danio_bienes'], *formulario({'escenario_danio_bienes': 'rayado'}),
                                    llamados=[{'tipo': 'disciplinario'}])[0]
    assert causal['titulo']
    assert causal['madurez']['estado']
    assert 'prohibicion_rayar_publicar' in causal['fundamentos']
    assert causal['descripcion_instructor'].startswith('El aprendiz ')


def test_automatica_no_sugerida_exige_descripcion():
    with pytest.raises(ErrorCausal, match=str(MINIMO_TEXTO)):
        causales_seleccionadas([], ['incumplimiento_aseo'], *formulario({'texto_incumplimiento_aseo': 'corto'}))
    # Sin escenario ni texto se redacta con el título de la causal, que alcanza el mínimo.
    causal = causales_seleccionadas([], ['incumplimiento_aseo'], *formulario({}))[0]
    assert causal['origen'] == 'auto' and 'situación descrita' in causal['descripcion_instructor']


def test_otra_causal_exige_descripcion_propia():
    with pytest.raises(ErrorCausal):
        causales_seleccionadas([], ['otra_causal'], *formulario({}))
    texto = 'El aprendiz vendió productos sin autorización dentro del ambiente de formación.'
    causal = causales_seleccionadas([], ['otra_causal'], *formulario({'texto_otra_causal': texto}))[0]
    assert causal['resumen'] == texto


def test_orden_de_pantalla_sugeridas_primero_y_clave_desconocida_se_ignora():
    leer = formulario({'escenario_danio_bienes': 'rayado'})
    resultado = causales_seleccionadas(SUGERIDAS, ['danio_bienes', 'no_existe', 'desercion_consecutivas'], *leer)
    assert [c['clave'] for c in resultado] == ['desercion_consecutivas', 'danio_bienes']


def _guardada(clave, origen='manual', evidencia=None, descripcion=None, redaccion=None):
    return SimpleNamespace(clave=clave, origen=origen, evidencia_json=evidencia,
                           descripcion_instructor=descripcion, redaccion=redaccion)


def test_estado_guardado():
    estado = estado_guardado([
        _guardada('convivencia', evidencia={'escenarios': ['amenaza'], 'fecha_hecho': '2026-10-05',
                                            'lugar_hecho': 'patio', 'testigos': 'Ana'}, descripcion='Texto propio'),
        _guardada('otra_causal', redaccion='Redacción anterior'),
        _guardada('desercion_consecutivas', origen='auto', redaccion='Resumen automático'),
    ])
    assert estado['convivencia'] == {'escenarios': ['amenaza'], 'fecha': '2026-10-05', 'lugar': 'patio',
                                     'testigos': 'Ana', 'texto': 'Texto propio'}
    assert estado['otra_causal']['texto'] == 'Redacción anterior'
    assert estado['desercion_consecutivas'] == {'escenarios': [], 'fecha': '', 'lugar': '', 'testigos': '', 'texto': ''}


def test_lectores_con_respaldo_usan_lo_guardado_si_el_campo_comun_esta_vacio():
    guardado = {'convivencia': {'escenarios': ['amenaza'], 'fecha': '2026-10-05', 'lugar': 'patio',
                                'testigos': '', 'texto': 'Texto propio'}}
    leer, leer_lista = lectores_con_respaldo(*formulario({'lugar_convivencia': 'ambiente 3',
                                                           'escenario_danio_bienes': ['rayado', '']}), guardado)
    assert leer('lugar_convivencia') == 'ambiente 3'
    assert leer('fecha_convivencia') == '2026-10-05'
    assert leer('texto_convivencia') == 'Texto propio'
    assert leer('texto_danio_bienes') == ''
    assert leer_lista('escenario_convivencia') == ['amenaza']
    assert leer_lista('escenario_danio_bienes') == ['rayado']
    assert leer_lista('escenario_fraude_academico') == []


def test_columnas_matriz_ordena_por_peso_y_acepta_extras_validos():
    sugeridas = {
        1: [{'clave': 'desercion_consecutivas', 'nivel': 'configurada'}, {'clave': 'convivencia', 'nivel': 'observador'}],
        2: [{'clave': 'convivencia', 'nivel': 'historial'}],
    }
    columnas = columnas_matriz(sugeridas, {1: ['danio_bienes']}, extra=['fraude_academico', 'no_existe', 'convivencia'])
    # Las tres pesan 2; el empate se resuelve por el orden del catálogo.
    assert set(columnas[:3]) == {'desercion_consecutivas', 'convivencia', 'danio_bienes'}
    assert columnas.index('desercion_consecutivas') < columnas.index('convivencia')
    assert columnas[-1] == 'fraude_academico'
    assert 'no_existe' not in columnas
    assert columnas_matriz({}, {}) == []
