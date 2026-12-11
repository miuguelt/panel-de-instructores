"""Fundamentos de deserción, novedades, inasistencia y procedimiento de comité.

Parte del catálogo verificado de ``normativa_sena``: las páginas corresponden
al PDF oficial del Acuerdo 009 de 2024.
"""

from app.services.normativa_catalogo import ACUERDO_009

FUNDAMENTOS_DESERCION = {
    'productiva_vencida': {
        'norma_id': ACUERDO_009,
        'articulo': 'Artículo 30',
        'ubicacion': 'numeral 2 — Deserción por incumplimiento de la etapa productiva',
        'pagina': 31,
        'cita': (
            'Hay deserción cuando, terminada la etapa lectiva y con plazo límite la '
            'finalización por fecha del grupo, el aprendiz no ha presentado la planeación '
            'de su etapa productiva avalada por el instructor de seguimiento.'
        ),
        'verificado': True,
    },
    'procedimiento_desercion_productiva': {
        'norma_id': ACUERDO_009,
        'articulo': 'Artículo 31',
        'ubicacion': 'numeral 2 y parágrafo 1',
        'pagina': 31,
        'cita': (
            'Si el aprendiz no informa el motivo del incumplimiento o abandona el proceso, '
            'el instructor de etapa productiva reporta la situación al comité de evaluación '
            'y seguimiento, que revisa el caso para confirmar la deserción.'
        ),
        'verificado': True,
    },
    'cancelacion_un_anio': {
        'norma_id': ACUERDO_009,
        'articulo': 'Artículo 47',
        'ubicacion': 'numeral 2 (Cancelación de matrícula), parágrafo 1',
        'pagina': 39,
        'cita': (
            'Los aprendices que no se hayan certificado luego de transcurrido un año de la '
            'fecha fin programada para el grupo pasarán a estado cancelado por vía administrativa.'
        ),
        'verificado': True,
    },
    'aplazamiento': {
        'norma_id': ACUERDO_009,
        'articulo': 'Artículo 18',
        'ubicacion': 'numeral 2 — Aplazamiento',
        'pagina': 22,
        'cita': (
            'El aplazamiento se autoriza hasta por tres meses calendario; el comité puede '
            'recomendar ampliarlo hasta por tres meses más previa solicitud del aprendiz.'
        ),
        'verificado': True,
    },
    'traslado': {
        'norma_id': ACUERDO_009,
        'articulo': 'Artículo 18',
        'ubicacion': 'numeral 1 — Traslado',
        'pagina': 21,
        'cita': (
            'El traslado es la solicitud formal para continuar la formación en otro centro, '
            'jornada o modalidad; la coordinación académica analiza su viabilidad y recomienda '
            'a la subdirección.'
        ),
        'verificado': True,
    },
    'reintegro_solicitud': {
        'norma_id': ACUERDO_009,
        'articulo': 'Artículo 18',
        'ubicacion': 'numeral 3 — Reintegro',
        'pagina': 23,
        'cita': (
            'El aprendiz debe solicitar el reintegro dentro de los cinco días hábiles previos al '
            'vencimiento del aplazamiento; si no lo solicita o no se reintegra en el plazo, se '
            'entiende como causal de deserción.'
        ),
        'verificado': True,
    },
    'retiro_voluntario': {
        'norma_id': ACUERDO_009,
        'articulo': 'Artículo 18',
        'ubicacion': 'numeral 4 — Retiro voluntario',
        'pagina': 24,
        'cita': (
            'El retiro voluntario sin causa justificable (incapacidad, licencia, calamidad, '
            'asuntos judiciales o servicio militar) constituye falta grave y se registra como '
            'cancelación de la matrícula.'
        ),
        'verificado': True,
    },
    'aplazamiento_vencido': {
        'norma_id': ACUERDO_009,
        'articulo': 'Artículo 30',
        'ubicacion': 'numeral 3 — Deserción por falta de gestión oportuna de novedades',
        'pagina': 31,
        'cita': (
            'Hay deserción cuando el aprendiz no gestiona el reintegro por lo menos tres '
            'días hábiles antes de la fecha fin del aplazamiento.'
        ),
        'verificado': True,
    },
    'consecutivas_injustificadas': {
        'norma_id': ACUERDO_009,
        'articulo': 'Artículo 30',
        'ubicacion': 'numeral 1, literal a',
        'pagina': 30,
        'cita': (
            'En formación presencial hay deserción al tener tres días continuos de '
            'inasistencia injustificada o acumular cinco días no continuos de inasistencia '
            'injustificada durante todo el proceso.'
        ),
        'verificado': True,
    },
    'acumuladas_proceso': {
        'norma_id': ACUERDO_009,
        'articulo': 'Artículo 30',
        'ubicacion': 'numeral 1, literal a',
        'pagina': 30,
        'cita': (
            'Acumular cinco días no continuos de inasistencia injustificada durante todo '
            'el proceso de formación configura deserción en formación presencial.'
        ),
        'verificado': True,
    },
    'inasistencia_injustificada': {
        'norma_id': ACUERDO_009,
        'articulo': 'Artículo 28 (parágrafo 3) y Artículo 29',
        'ubicacion': 'plazo de cinco días hábiles para justificar',
        'pagina': 30,
        'cita': (
            'La inasistencia no programada debe informarse dentro de los cinco días hábiles '
            'siguientes con soportes; si no se reporta o los soportes no corresponden, es '
            'incumplimiento injustificado.'
        ),
        'verificado': True,
    },
    'procedimiento_desercion_inasistencia': {
        'norma_id': ACUERDO_009,
        'articulo': 'Artículo 31',
        'ubicacion': 'numeral 1',
        'pagina': 31,
        'cita': (
            'Si el aprendiz no justifica la inasistencia, el instructor y el equipo ejecutor '
            'reportan la situación al comité de evaluación y seguimiento.'
        ),
        'verificado': True,
    },
    'tareas_incumplidas': {
        'norma_id': ACUERDO_009,
        'articulo': 'Artículo 46',
        'ubicacion': 'numeral 1, literales a y b; parágrafo 4',
        'pagina': 37,
        'pagina_final': 38,
        'cita': (
            'Ante incumplimiento académico proceden hasta dos llamados de atención escritos y '
            'luego un plan de mejoramiento de máximo 20 días calendario; si el aprendiz no lo '
            'cumple, el caso se lleva a comité de evaluación y seguimiento.'
        ),
        'verificado': True,
    },
    'notas_observador': {
        'norma_id': ACUERDO_009,
        'articulo': 'Artículo 46',
        'ubicacion': 'numeral 2, literales a y b; parágrafo 4',
        'pagina': 38,
        'cita': (
            'Las medidas formativas disciplinarias son hasta dos llamados de atención escritos '
            'y un plan de mejoramiento disciplinario; si no se cumple, el caso va a comité.'
        ),
        'verificado': True,
    },
    'porcentaje_asistencia': {
        'norma_id': None,
        'articulo': 'Umbral configurado en el panel',
        'ubicacion': 'Configuración de alertas de la ficha',
        'pagina': None,
        'cita': (
            'El Acuerdo 009 de 2024 no fija un porcentaje mínimo de asistencia para la '
            'formación titulada. Este indicador es preventivo; para remitir a comité use '
            'las causales del Artículo 30, numeral 1, literal a (página 30).'
        ),
        'verificado': False,
    },
    'procedimiento_comite': {
        'norma_id': ACUERDO_009,
        'articulo': 'Artículo 51',
        'ubicacion': 'numerales 1 y 2 — informe o queja y citación al aprendiz',
        'pagina': 43,
        'cita': (
            'El procedimiento inicia con un informe que contenga fecha, descripción detallada '
            'de los hechos y firma; la citación al comité se hace dentro de los tres días '
            'hábiles siguientes al recibo del informe.'
        ),
        'verificado': True,
    },
    'plazo_justificacion': {
        'norma_id': ACUERDO_009,
        'articulo': 'Artículo 28',
        'ubicacion': 'parágrafo 3 — inasistencias no programadas',
        'pagina': 30,
        'cita': (
            'Las inasistencias no programadas deben informarse al instructor a más tardar '
            'dentro de los cinco días hábiles siguientes a su ocurrencia, con los soportes.'
        ),
        'verificado': True,
    },
    'llamado_academico': {
        'norma_id': ACUERDO_009,
        'articulo': 'Artículo 46',
        'ubicacion': 'numeral 1, literal a — llamado de atención académico',
        'pagina': 37,
        'cita': (
            'Los llamados de atención académicos son por escrito; el aprendiz puede recibir '
            'hasta dos por fase del proyecto formativo, y el segundo va acompañado de '
            'orientaciones académicas escritas.'
        ),
        'verificado': True,
    },
    'plan_academico': {
        'norma_id': ACUERDO_009,
        'articulo': 'Artículo 46',
        'ubicacion': 'numeral 1, literal b y parágrafo 1 — plan de mejoramiento académico',
        'pagina': 37,
        'cita': (
            'Agotados los dos llamados de atención se establece un plan de mejoramiento que no '
            'puede superar 20 días calendario; máximo dos por fase o módulo de la etapa lectiva '
            'y uno por etapa productiva.'
        ),
        'verificado': True,
    },
    'llamado_disciplinario': {
        'norma_id': ACUERDO_009,
        'articulo': 'Artículo 46',
        'ubicacion': 'numeral 2, literal a — llamado de atención disciplinario',
        'pagina': 38,
        'cita': (
            'El aprendiz puede recibir hasta dos llamados de atención disciplinarios escritos '
            'durante la duración del programa; el segundo se acompaña de recomendaciones de '
            'mejoramiento.'
        ),
        'verificado': True,
    },
    'citacion_comite': {
        'norma_id': ACUERDO_009,
        'articulo': 'Artículo 51',
        'ubicacion': 'numeral 2, literales a a g — contenido de la citación',
        'pagina': 44,
        'cita': (
            'La citación incluye relación del informe y pruebas, identificación del aprendiz, '
            'normas presuntamente infringidas, tipo y calificación provisional de la falta, '
            'derecho a descargos, y lugar, fecha y hora de la sesión, que debe realizarse '
            'dentro de los diez días hábiles siguientes al recibo del informe.'
        ),
        'verificado': True,
    },
}
