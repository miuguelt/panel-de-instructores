"""Tier 1: causales sugeridas según el historial del aprendiz y cronología del caso."""

from datetime import date, datetime

from app.services.causales_sugerencias import aplica_en_fase, cronologia_caso, sugerir_causales


def d(dia, mes=10):
    return date(2026, mes, dia)


def claves(resultado, nivel=None):
    return [c['clave'] for c in resultado if nivel is None or c['nivel'] == nivel]


def por_clave(resultado, clave):
    return next(c for c in resultado if c['clave'] == clave)


def test_sin_hechos_no_sugiere_nada():
    assert sugerir_causales({}) == []


def test_aplica_en_fase():
    assert aplica_en_fase('productiva_abandonada', None)
    assert not aplica_en_fase('productiva_abandonada', 'lectiva')
    assert aplica_en_fase('productiva_abandonada', 'productiva')
    assert not aplica_en_fase('incumplimiento_aseo', 'productiva')
    assert not aplica_en_fase('incumplimiento_aseo', 'finalizada')
    assert aplica_en_fase('incumplimiento_aseo', 'lectiva')


def test_configurada_supera_el_umbral_y_queda_recomendada():
    hechos = {'registros': [(d(1), 'FALTA'), (d(2), 'FALTA'), (d(3), 'FALTA')], 'fase': 'lectiva'}
    resultado = sugerir_causales(hechos)
    causal = por_clave(resultado, 'desercion_consecutivas')
    assert causal['nivel'] == 'configurada' and causal['recomendada'] is True
    assert causal['escenario_sugerido'] is None and causal['texto_sugerido'] == ''


def test_historial_bajo_el_umbral_no_queda_marcada():
    hechos = {'registros': [(d(1), 'FALTA'), (d(2), 'FALTA'), (d(3), 'ASISTIO'), (d(4), 'FALTA')]}
    resultado = sugerir_causales(hechos)
    consecutivas = por_clave(resultado, 'desercion_consecutivas')
    acumuladas = por_clave(resultado, 'desercion_acumuladas')
    assert consecutivas['nivel'] == acumuladas['nivel'] == 'historial'
    assert consecutivas['recomendada'] is False
    assert 'aún no alcanza el umbral' in consecutivas['resumen']
    assert '3 de 5' in acumuladas['resumen']


def test_una_sola_falta_no_es_senal():
    assert sugerir_causales({'registros': [(d(1), 'FALTA')]}) == []


def test_tareas_bajo_umbral_eligen_escenario_segun_motivo():
    base = {'titulo': 'Taller 1', 'fecha_limite': d(5)}
    for motivo, esperado in (('evidencia rechazada', 'rechazadas'), ('entrega fuera de plazo', 'entregas_tardias'),
                             (None, 'sin_entrega')):
        resultado = sugerir_causales({'tareas_incumplidas': [{**base, 'motivo': motivo}]})
        causal = por_clave(resultado, 'incumplimiento_evidencias')
        assert causal['nivel'] == 'historial' and causal['escenario_sugerido'] == esperado


def test_tardanzas_bajo_umbral_y_umbral_desactivado():
    hechos = {'tardanzas': [d(1), d(2)]}
    assert por_clave(sugerir_causales(hechos), 'impuntualidad_reiterada')['escenario_sugerido'] == 'llegadas_tarde'
    assert sugerir_causales(hechos, {'tardanzas': 0}) == []


def test_aseo_en_historial_y_configurado():
    uno = sugerir_causales({'aseo_incumplidos': [d(1)]})
    assert por_clave(uno, 'incumplimiento_aseo')['resumen'].startswith('1 turno de aseo')
    dos = sugerir_causales({'aseo_incumplidos': [d(1), d(2)]})
    assert '2 turnos de aseo' in por_clave(dos, 'incumplimiento_aseo')['resumen']
    tres = sugerir_causales({'aseo_incumplidos': [d(1), d(2), d(3)], 'fase': 'lectiva'})
    assert por_clave(tres, 'incumplimiento_aseo')['nivel'] == 'configurada'
    assert sugerir_causales({'aseo_incumplidos': [d(1), d(2), d(3)], 'fase': 'productiva'}) == []


def test_retiro_solicitado_con_faltas_posteriores_se_configura():
    hechos = {'retiro_solicitado': d(5), 'registros': [(d(4), 'FALTA'), (d(6), 'FALTA'), (d(7), 'ASISTIO')]}
    causal = por_clave(sugerir_causales(hechos), 'retiro_no_formalizado')
    assert causal['nivel'] == 'configurada'
    assert causal['evidencia']['fechas'] == ['06/10/2026']


def test_retiro_solicitado_sin_faltas_queda_en_historial():
    causal = por_clave(sugerir_causales({'retiro_solicitado': d(5)}), 'retiro_no_formalizado')
    assert causal['nivel'] == 'historial'
    assert causal['escenario_sugerido'] == 'retiro_solicitado'


def test_observador_agrupa_notas_por_categoria_y_recomienda_con_dos_o_mas():
    notas = [
        {'fecha': d(1), 'categoria_clave': 'convivencia', 'descripcion': 'Insultó a un compañero'},
        {'fecha': d(2), 'categoria_clave': 'convivencia', 'descripcion': 'Gritó al instructor'},
        {'fecha': d(3), 'categoria_clave': 'seguridad', 'descripcion': ''},
        {'fecha': d(4), 'categoria_clave': 'categoria_nueva', 'descripcion': 'Otra cosa'},
    ]
    resultado = sugerir_causales({'notas_negativas': notas})
    convivencia = por_clave(resultado, 'convivencia')
    assert convivencia['nivel'] == 'observador' and convivencia['recomendada'] is True
    assert convivencia['escenario_sugerido'] == 'agresion_verbal'
    assert convivencia['texto_sugerido'].startswith('Registros del observador: 01/10/2026, Insultó')
    seguridad = por_clave(resultado, 'seguridad_ambiente')
    assert seguridad['recomendada'] is False
    assert seguridad['calificacion_sugerida'] == 'grave'
    assert seguridad['evidencia']['detalle'] == ['03/10/2026']
    # Cuatro notas superan el umbral de anotaciones: la conducta reiterada ya está configurada.
    assert por_clave(resultado, 'conducta_reiterada')['nivel'] == 'configurada'


def test_observador_no_repite_una_causal_ya_configurada():
    notas = [{'fecha': d(i), 'categoria_clave': 'otra', 'descripcion': f'Nota {i}'} for i in (1, 2, 3)]
    resultado = sugerir_causales({'notas_negativas': notas})
    assert claves(resultado) == ['conducta_reiterada']
    assert resultado[0]['nivel'] == 'configurada'


def test_llamados_sugieren_causal_si_no_la_cubre_el_observador():
    llamados = [
        {'tipo': 'academico', 'numero': 1, 'fecha': d(1), 'descripcion': 'No entregó el taller'},
        {'tipo': 'disciplinario', 'numero': 2, 'fecha': d(2), 'descripcion': ''},
        {'tipo': 'otro', 'numero': 3, 'fecha': d(3), 'descripcion': 'Sin tipo conocido'},
    ]
    resultado = sugerir_causales({'llamados': llamados})
    evidencias = por_clave(resultado, 'incumplimiento_evidencias')
    assert evidencias['texto_sugerido'].startswith('Llamados de atención previos: llamado n.º 1')
    conducta = por_clave(resultado, 'conducta_reiterada')
    assert conducta['evidencia']['detalle'][0] == 'llamado n.º 2 del 02/10/2026'
    assert conducta['recomendada'] is True


def test_llamado_no_duplica_la_causal_del_observador():
    hechos = {
        'notas_negativas': [{'fecha': d(1), 'categoria_clave': 'otra', 'descripcion': 'Interrumpe'}],
        'llamados': [{'tipo': 'disciplinario', 'numero': 1, 'fecha': d(2), 'descripcion': 'Interrumpe'}],
    }
    resultado = sugerir_causales(hechos)
    assert claves(resultado).count('conducta_reiterada') == 1


def test_orden_configuradas_observador_historial_y_por_evidencia():
    hechos = {
        'registros': [(d(1), 'FALTA'), (d(2), 'FALTA'), (d(3), 'FALTA')],
        'tardanzas': [d(4), d(5)],
        'aseo_incumplidos': [d(6)],
        'notas_negativas': [{'fecha': d(7), 'categoria_clave': 'convivencia', 'descripcion': 'x'}],
        'fase': 'lectiva',
    }
    resultado = sugerir_causales(hechos)
    assert [c['nivel'] for c in resultado] == ['configurada', 'observador', 'historial', 'historial']
    assert claves(resultado, 'historial') == ['impuntualidad_reiterada', 'incumplimiento_aseo']


def test_umbrales_propios_de_la_ficha():
    hechos = {'registros': [(d(1), 'FALTA'), (d(2), 'FALTA')]}
    assert por_clave(sugerir_causales(hechos, {'consecutivas': 2}), 'desercion_consecutivas')['nivel'] == 'configurada'


def test_cronologia_ordena_y_recorta():
    hechos = {
        'registros': [(d(3), 'FALTA'), (d(4), 'ASISTIO')],
        'tardanzas': [d(2)],
        'tareas_incumplidas': [{'titulo': 'Taller', 'fecha_limite': d(6), 'motivo': None},
                               {'titulo': 'Sin fecha', 'fecha_limite': None}],
        'llamados': [{'tipo': 'academico', 'numero': 1, 'fecha': datetime(2026, 10, 7, 9)},
                     {'tipo': 'disciplinario', 'numero': 2, 'fecha': d(8)}],
        'planes': [{'fecha_creacion': d(9), 'estado': 'vencido', 'fecha_limite': d(20)},
                   {'fecha_creacion': None, 'estado': 'pendiente'}],
        'notas_negativas': [{'fecha': d(1), 'descripcion': 'Interrumpió la clase'}],
        'aseo_incumplidos': [d(10)],
        'retiro_solicitado': d(11),
    }
    eventos = cronologia_caso(hechos)
    assert [f for f, _ in eventos] == sorted(f for f, _ in eventos)
    assert eventos[0] == (d(1), 'Observador: Interrumpió la clase')
    textos = [t for _, t in eventos]
    assert 'Venció la evidencia «Taller» (sin entrega).' in textos
    assert 'Llamado de atención académico n.º 1.' in textos
    assert 'Llamado de atención disciplinario n.º 2.' in textos
    assert textos[-1] == 'Venció el plan de mejoramiento sin cumplirse.'
    assert len(eventos) == 10
    assert cronologia_caso(hechos, maximo=2) == eventos[-2:]
    assert cronologia_caso({}) == []
