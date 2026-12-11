"""Tier 1: redacción pura del formato de queja o informe al comité."""

from datetime import date

from app.services import redaccion_queja as redaccion
from app.services.causales_comite import CATALOGO_CAUSALES, causal_manual, evaluar_causales


def test_fecha_larga():
    assert redaccion.fecha_larga(date(2026, 11, 9)) == '9 de noviembre de 2026'


def test_encabezado_individual_y_masivo():
    individual = redaccion.encabezado_informe('Málaga', date(2026, 3, 2), 'Ana Díaz', ['ADSO'], ['2931558'], False)
    assert individual.startswith('En Málaga, a los 2 días del mes de marzo de 2026, yo, Ana Díaz')
    assert 'al grupo con ficha 2931558' in individual
    assert individual.endswith('de la persona que relaciono a continuación:')

    masivo = redaccion.encabezado_informe('', date(2026, 3, 2), 'Ana Díaz', ['ADSO', 'SST'],
                                          ['1', '2'], True)
    assert masivo.startswith('En el centro de formación')
    assert 'a los grupos con fichas 1 y 2' in masivo and 'ADSO y SST' in masivo
    assert masivo.endswith('de las personas que listo a continuación:')


def test_referencias_existentes():
    refs = redaccion.referencias(['debido_proceso'])
    assert len(refs) == 1 and refs[0]


def test_parrafo_causal_automatica_y_manual():
    causal = evaluar_causales({'registros': [(date(2026, 2, d), 'FALTA') for d in (2, 3, 4)]})[0]
    causal['descripcion_instructor'] = 'Se llamó al acudiente sin respuesta.'
    texto = redaccion.parrafo_causal(causal, numero=1)
    assert texto.startswith('1. Inasistencia injustificada continua')
    assert 'cinco días hábiles' in texto
    assert 'Hechos: 3 sesiones seguidas' in texto
    assert 'Precisión del instructor: Se llamó al acudiente sin respuesta.' in texto
    assert 'Normas presuntamente infringidas:' in texto

    manual = causal_manual('fraude_academico', 'Entregó como propio un trabajo copiado de internet.')
    manual['descripcion_instructor'] = manual['resumen']
    texto_manual = redaccion.parrafo_causal(manual)
    assert texto_manual.startswith('Fraude académico')
    assert 'Precisión del instructor' not in texto_manual

    minima = redaccion.parrafo_causal({'clave': 'x', 'titulo': 'Causal libre', 'fundamentos': []})
    assert minima == 'Causal libre.'


def test_toda_causal_automatica_tiene_introduccion():
    automaticas = {c for c, base in CATALOGO_CAUSALES.items() if base['automatica']}
    assert automaticas == set(redaccion.INTRO_CAUSAL)


def test_detalle_evidencia():
    assert redaccion.detalle_evidencia({}) == []
    lineas = redaccion.detalle_evidencia({'evidencia': {
        'fechas': ['01/02/2026', '02/02/2026'], 'detalle': ['Taller 1 (sin entrega)'],
        'momentos_faltantes': ['concertación', 'final'],
    }})
    assert lineas == [
        'Fechas registradas: 01/02/2026, 02/02/2026.',
        'Taller 1 (sin entrega)',
        'Momentos de seguimiento sin registrar: concertación, final.',
    ]


def test_parrafo_medidas():
    assert redaccion.parrafo_medidas([], []).startswith('No se registran')
    texto = redaccion.parrafo_medidas(
        [{'tipo': 'academico', 'numero': 1, 'fecha': date(2026, 1, 10), 'descripcion': 'Sin entregas',
          'descargos': 'Problemas de conectividad.'},
         {'tipo': 'disciplinario', 'numero': 2, 'fecha': date(2026, 1, 20), 'descripcion': None}],
        [{'fecha_creacion': date(2026, 2, 1), 'fecha_limite': None, 'estado': 'vencido', 'actividades': ''}],
    )
    lineas = texto.split('\n')
    assert lineas[0] == ('Llamado de atención académico n.º 1 del 10/01/2026: Sin entregas '
                         'Descargos del aprendiz: Problemas de conectividad.')
    assert lineas[1] == 'Llamado de atención disciplinario n.º 2 del 20/01/2026:'
    assert lineas[2] == 'Plan de mejoramiento del 01/02/2026 con límite sin fecha, estado «vencido»:'


def test_relato_sugerido():
    vacio = redaccion.relato_sugerido('Laura Gómez', [], 'ADSO', '2931558', None)
    assert 'etapa lectiva' in vacio and 'Laura Gómez' in vacio
    causales = evaluar_causales({'planes': [{'estado': 'vencido'}]})
    productiva = redaccion.relato_sugerido('Laura Gómez', causales, 'ADSO', '2931558', 'productiva')
    assert 'etapa productiva' in productiva and 'plan de mejoramiento vencido' in productiva
    assert 'cierre de la ficha' in redaccion.relato_sugerido('L', causales, 'P', 'F', 'finalizada')


def test_relato_comun_sugerido():
    plan = {'titulo': 'Plan vencido'}
    falta = {'titulo': 'Faltas'}
    texto = redaccion.relato_comun_sugerido('ADSO', ['ficha 1'], 3, [[plan, falta], [plan], []])
    assert '3 aprendices' in texto
    assert 'plan vencido (2 aprendices); faltas (1 aprendiz)' in texto
    assert 'situaciones descritas por el instructor' in redaccion.relato_comun_sugerido('ADSO', ['f'], 1, [])


def test_soportes_sugeridos():
    todas = [{'clave': c} for c in ('desercion_consecutivas', 'raps_no_aprobados', 'plan_incumplido',
                                    'conducta_reiterada', 'reintegro_no_gestionado')]
    evidencias = [
        {'tipo': 'enlace', 'url': 'https://drive.example/x', 'descripcion': 'Carpeta'},
        {'tipo': 'imagen', 'descripcion': ' Chat de WhatsApp '},
        {'tipo': 'imagen', 'descripcion': ''},
        {'tipo': 'enlace', 'url': None, 'descripcion': None},
    ]
    soportes = redaccion.soportes_sugeridos(todas, evidencias)
    assert len(soportes) == 8
    assert soportes[-2:] == ['Carpeta (https://drive.example/x)', 'Anexo: Chat de WhatsApp']
    assert redaccion.soportes_sugeridos([], []) == [
        'Llamados de atención escritos y descargos del aprendiz, cuando existan.']


def test_soportes_de_aseo_y_retiro_no_formalizado():
    soportes = redaccion.soportes_sugeridos(
        [{'clave': 'incumplimiento_aseo'}, {'clave': 'retiro_no_formalizado'}], [])
    assert 'Programación y registro de cumplimiento de los turnos de aseo.' in soportes
    assert any(s.startswith('Registro de asistencia de la ficha') for s in soportes)
