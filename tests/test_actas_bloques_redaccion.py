"""Pruebas unitarias Tier 1 para redacción es-CO y planificación de bloques de actas."""

from __future__ import annotations

from app.services.actas_bloques import (
    ESPEC_SUBTABLAS,
    extraer_filas_subtabla,
    planificar_bloques_desarrollo,
)
from app.services.actas_redaccion import concordar, pluralizar, unir_lista_es


def test_pluralizar_concordar_y_unir_lista_es():
    assert pluralizar(0, 'aprendiz', 'aprendices') == '0 aprendices'
    assert pluralizar(1, 'aprendiz', 'aprendices') == '1 aprendiz'
    assert pluralizar(5, 'aprendiz', 'aprendices') == '5 aprendices'

    assert concordar(1, 'permanece', 'permanecen') == 'permanece'
    assert concordar(0, 'permanece', 'permanecen') == 'permanecen'
    assert concordar(3, 'permanece', 'permanecen') == 'permanecen'

    assert unir_lista_es([]) == ''
    assert unir_lista_es(['  ']) == ''
    assert unir_lista_es(['Análisis']) == 'Análisis'
    assert unir_lista_es(['Análisis', 'Planeación']) == 'Análisis y Planeación'
    assert unir_lista_es(['Análisis', 'Planeación', 'Ejecución']) == 'Análisis, Planeación y Ejecución'


def test_extraer_filas_subtabla_todas_las_claves():
    assert extraer_filas_subtabla('desconocida', {}) == []
    assert extraer_filas_subtabla('desconocida', {'desconocida': [{'x': 1}]}) == []
    assert extraer_filas_subtabla('resumen_alistamiento', None) == []  # type: ignore[arg-type]

    datos = {
        'resumen_alistamiento': [{'aspecto': 'Ficha', 'detalle': '2931558'}],
        'resumen_indicadores': [{'indicador': 'Tiempo', 'valor': '50%', 'detalle': 'En curso'}],
        'resumen_cierre': [{'grupo': 'Activos', 'cantidad': '10', 'detalle': 'Al día'}],
        'tabla_fases': [{'fase': 'Inducción', 'fecha_inicio': '01/02', 'fecha_fin': '05/02', 'duracion': '48 h'}],
        'tabla_competencias': [{'numero': 2, 'competencia': 'Req', 'evaluados': 8, 'por_evaluar': 1, 'observaciones': 'OK'}],
        'tabla_aprendices_cierre': [{'nombre': 'Ana', 'documento': 'CC 123', 'estado': 'En formación', 'observacion': 'Al día'}],
        'resumen_estados': [{'estado': 'En formación', 'cantidad': '3', 'porcentaje': '100 %'}],
        'aprendices_por_estado': [],
    }

    assert extraer_filas_subtabla('resumen_alistamiento', datos) == [['Ficha', '2931558']]
    assert extraer_filas_subtabla('resumen_indicadores', datos) == [['Tiempo', '50%', 'En curso']]
    assert extraer_filas_subtabla('resumen_cierre', datos) == [['Activos', '10', 'Al día']]
    assert extraer_filas_subtabla('tabla_fases', datos) == [['Inducción', '01/02', '05/02', '48 h']]
    assert extraer_filas_subtabla('tabla_competencias', datos) == [['2. Req', '8', '1', 'OK']]
    assert extraer_filas_subtabla('tabla_aprendices_cierre', datos) == [['Ana', 'CC 123', 'En formación', 'Al día']]
    assert extraer_filas_subtabla('resumen_estados', datos) == [['En formación', '3', '100 %']]
    assert set(ESPEC_SUBTABLAS.keys()) == set(datos.keys())


def test_planificar_bloques_intercalados_y_respaldo_final():
    datos_avance = {
        'resumen_indicadores': [{'indicador': 'Avance', 'valor': '60%', 'detalle': 'Bien'}],
        'tabla_fases': [{'fase': 'Análisis', 'fecha_inicio': '01/02', 'fecha_fin': '01/05', 'duracion': '3 m'}],
        'tabla_competencias': [{'numero': 1, 'competencia': 'Diseño', 'evaluados': 10, 'por_evaluar': 0, 'observaciones': 'OK'}],
    }
    texto_avance = (
        'Intro sin número.\n'
        '1. Avance cronológico:\n'
        'Detalle punto 1.\n'
        '2. Aprendices:\n'
        'Detalle punto 2.\n'
        '4. Juicios:\n'
        'Detalle punto 4.'
    )
    bloques = planificar_bloques_desarrollo('avance', texto_avance, datos_avance)
    resumen = [
        (b['tipo'], b.get('seccion') or b.get('clave'))
        for b in bloques
    ]
    assert resumen == [
        ('texto', None),
        ('texto', '1'),
        ('subtabla', 'resumen_indicadores'),
        ('texto', '2'),
        ('texto', '4'),
        ('subtabla', 'tabla_fases'),
        ('subtabla', 'tabla_competencias'),
    ]

    # Sin encabezados numerados, emite las subtablas como respaldo al final y conserva extras_inicio
    bloques_fallback = planificar_bloques_desarrollo(
        'inicio',
        'Texto plano sin numeración.',
        {'resumen_alistamiento': [{'aspecto': 'A', 'detalle': 'B'}]},
        extras_inicio=[('Condiciones:', True), ('• Modalidad: Presencial', False)],
    )
    assert [b['tipo'] for b in bloques_fallback] == ['texto', 'extras', 'subtabla']
    assert bloques_fallback[2]['clave'] == 'resumen_alistamiento'


def test_aprendices_por_estado_genera_una_subtabla_por_estado():
    datos = {
        'resumen_estados': [
            {'estado': 'En formación', 'cantidad': '2', 'porcentaje': '67 %'},
            {'estado': 'Retirado', 'cantidad': '1', 'porcentaje': '33 %'},
        ],
        'aprendices_por_estado': [
            {'estado': 'En formación', 'cantidad': 2, 'aprendices': [
                {'nombre': 'Ana', 'documento': 'CC 1', 'observacion': 'Al día'},
                {'nombre': 'Beto', 'documento': 'TI 2', 'observacion': '1 RAP pendiente'},
            ]},
            {'estado': 'Retirado', 'cantidad': 1, 'aprendices': [
                {'nombre': 'Carla', 'documento': 'CC 3', 'observacion': 'Novedad'},
            ]},
            {'estado': 'Vacío', 'cantidad': 0, 'aprendices': []},
            'basura',
        ],
    }
    texto = '1. Avance:\nx\n2. Aprendices:\ny\n3. Ambientes:\nz'
    bloques = planificar_bloques_desarrollo('avance', texto, datos)
    resumen = [(b['tipo'], b.get('seccion') or b.get('clave'), b.get('grupo')) for b in bloques]
    assert resumen == [
        ('texto', '1', None),
        ('texto', '2', None),
        ('subtabla', 'resumen_estados', None),
        ('subtabla', 'aprendices_por_estado', 'En formación'),
        ('subtabla', 'aprendices_por_estado', 'Retirado'),
        ('texto', '3', None),
    ]
    en_formacion, retirado = bloques[3], bloques[4]
    assert en_formacion['spec']['titulo'] == 'En formación (2 aprendices):'
    assert retirado['spec']['titulo'] == 'Retirado (1 aprendiz):'
    assert en_formacion['filas'] == [['1', 'Ana', 'CC 1', 'Al día'], ['2', 'Beto', 'TI 2', '1 RAP pendiente']]
    # La spec base no se altera al personalizar títulos por grupo.
    assert ESPEC_SUBTABLAS['aprendices_por_estado']['titulo'] == 'Aprendices por estado:'

    assert planificar_bloques_desarrollo('avance', texto, {'aprendices_por_estado': 'no-lista'})[-1]['tipo'] == 'texto'


def test_cierre_ancla_resumen_y_grupos_en_seccion_tres_e_inicio_solo_resumen():
    grupos = [{'estado': 'Cancelado', 'cantidad': 1, 'aprendices': [{'nombre': 'Dani', 'documento': 'CC 9', 'observacion': ''}]}]
    resumen = [{'estado': 'Cancelado', 'cantidad': '1', 'porcentaje': '100 %'}]
    cierre = planificar_bloques_desarrollo(
        'cierre', '3. Estado final:\nTexto', {'resumen_estados': resumen, 'aprendices_por_estado': grupos}
    )
    assert [b.get('clave') for b in cierre] == [None, 'resumen_estados', 'aprendices_por_estado']

    inicio = planificar_bloques_desarrollo('inicio', '2. Alistamiento:\nTexto', {'resumen_estados': resumen})
    assert [b.get('clave') for b in inicio] == [None, 'resumen_estados']
