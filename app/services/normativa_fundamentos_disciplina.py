"""Fundamentos de deberes, prohibiciones, faltas y decisiones del comité.

Parte del catálogo verificado de ``normativa_sena``: las páginas corresponden
al PDF oficial del Acuerdo 009 de 2024.
"""

from app.services.normativa_catalogo import ACUERDO_009

FUNDAMENTOS_DISCIPLINA = {
    'deber_puntualidad': {
        'norma_id': ACUERDO_009,
        'articulo': 'Artículo 8',
        'ubicacion': 'numeral 5 — deberes del aprendiz',
        'pagina': 12,
        'cita': 'Es deber del aprendiz asistir con puntualidad a todas las actividades propias del proceso de formación.',
        'verificado': True,
    },
    'deber_evidencias': {
        'norma_id': ACUERDO_009,
        'articulo': 'Artículo 8',
        'ubicacion': 'numeral 6 — deberes del aprendiz',
        'pagina': 12,
        'cita': (
            'Es deber del aprendiz cumplir con todas las actividades de su proceso formativo y presentar '
            'las evidencias según la planeación pedagógica, las guías de aprendizaje y el cronograma.'
        ),
        'verificado': True,
    },
    'deber_justificar': {
        'norma_id': ACUERDO_009,
        'articulo': 'Artículo 8',
        'ubicacion': 'numerales 7 y 8 — deberes del aprendiz',
        'pagina': 12,
        'cita': (
            'Es deber del aprendiz justificar debidamente las inasistencias o incumplimientos y reportar '
            'oportunamente al instructor las situaciones que afecten el desarrollo de la formación.'
        ),
        'verificado': True,
    },
    'deber_bienes': {
        'norma_id': ACUERDO_009,
        'articulo': 'Artículo 8',
        'ubicacion': 'numerales 11 y 14 — uso de ambientes y bienes',
        'pagina': 12,
        'cita': (
            'Es deber del aprendiz hacer uso apropiado de los ambientes de formación, sus equipos y '
            'recursos, y respetar los bienes de la entidad, asumiendo responsabilidad por daño o uso indebido.'
        ),
        'verificado': True,
    },
    'deber_autoria': {
        'norma_id': ACUERDO_009,
        'articulo': 'Artículo 8',
        'ubicacion': 'numerales 12 y 13 — autoría y derechos de autor',
        'pagina': 12,
        'cita': (
            'Es deber del aprendiz realizar personalmente evaluaciones, actividades y prácticas, '
            'absteniéndose de presentar como propios trabajos o resultados que no sean de su autoría.'
        ),
        'verificado': True,
    },
    'deber_productiva': {
        'norma_id': ACUERDO_009,
        'articulo': 'Artículo 8',
        'ubicacion': 'numeral 17 — etapa productiva',
        'pagina': 13,
        'cita': (
            'Es deber del aprendiz acatar las directrices para la etapa productiva, seleccionar su '
            'modalidad con la debida anticipación y presentar la evidencia correspondiente dentro del '
            'plazo máximo establecido.'
        ),
        'verificado': True,
    },
    'prohibicion_fraude': {
        'norma_id': ACUERDO_009,
        'articulo': 'Artículo 9',
        'ubicacion': 'numerales 1 a 4 — información falsa, suplantación, falsificación y plagio',
        'pagina': 14,
        'cita': (
            'Se prohíbe aportar información que difiera de la real, suplantar identidad, alterar o '
            'falsificar documentos y plagiar materiales, trabajos y documentos.'
        ),
        'verificado': True,
    },
    'prohibicion_tic': {
        'norma_id': ACUERDO_009,
        'articulo': 'Artículo 9',
        'ubicacion': 'numeral 5 — uso indebido de internet y TIC',
        'pagina': 14,
        'cita': (
            'Se prohíbe usar internet y las TIC del SENA para acceder, generar o enviar información '
            'inadecuada, violenta, ilegal, insultos o agresiones, o actividades que causen daño a terceros.'
        ),
        'verificado': True,
    },
    'prohibicion_sustancias_armas': {
        'norma_id': ACUERDO_009,
        'articulo': 'Artículo 9',
        'ubicacion': 'numerales 6 y 7 — sustancias psicoactivas y armas',
        'pagina': 14,
        'cita': (
            'Se prohíbe ingerir, ingresar o suministrar bebidas alcohólicas o sustancias psicoactivas, '
            'ingresar en estado de alteración, e ingresar o portar armas u objetos que representen riesgo.'
        ),
        'verificado': True,
    },
    'prohibicion_danos': {
        'norma_id': ACUERDO_009,
        'articulo': 'Artículo 9',
        'ubicacion': 'numerales 9 y 10 — delitos y daño a bienes',
        'pagina': 14,
        'cita': (
            'Se prohíbe cometer o ser cómplice de delitos contra la comunidad educativa o la institución, '
            'y destruir, sustraer o dañar instalaciones, equipos, software o dotación.'
        ),
        'verificado': True,
    },
    'prohibicion_convivencia': {
        'norma_id': ACUERDO_009,
        'articulo': 'Artículo 9',
        'ubicacion': 'numerales 12 a 14 — convivencia, hostigamiento y discriminación',
        'pagina': 15,
        'cita': (
            'Se prohíbe ingresar o salir por sitios no autorizados, publicar mensajes de hostigamiento '
            'o acoso y discriminar a cualquier integrante de la comunidad SENA.'
        ),
        'verificado': True,
    },
    'definicion_faltas': {
        'norma_id': ACUERDO_009,
        'articulo': 'Artículo 41',
        'ubicacion': 'numerales 1 y 2 — faltas académicas y disciplinarias',
        'pagina': 35,
        'cita': (
            'Son faltas las acciones u omisiones que alteran la formación o la convivencia e incumplen '
            'deberes o prohibiciones; las académicas se refieren a deberes académicos y las '
            'disciplinarias a factores comportamentales.'
        ),
        'verificado': True,
    },
    'calificacion_faltas': {
        'norma_id': ACUERDO_009,
        'articulo': 'Artículo 42',
        'ubicacion': 'numerales 1 a 3 y parágrafo 1 — leves, graves y gravísimas',
        'pagina': 35,
        'pagina_final': 36,
        'cita': (
            'Las faltas se califican, con debido proceso previo, como leves, graves (condicionamiento o '
            'cancelación de matrícula) o gravísimas (cancelación), con causales de atenuación y agravación.'
        ),
        'verificado': True,
    },
    'criterios_calificacion': {
        'norma_id': ACUERDO_009,
        'articulo': 'Artículos 43 y 44',
        'ubicacion': 'aspectos y criterios para calificar la falta',
        'pagina': 36,
        'cita': (
            'Para calificar la falta se consideran la reincidencia, el daño causado, el grado de '
            'participación, los antecedentes académicos y disciplinarios y el resarcimiento del daño.'
        ),
        'verificado': True,
    },
    'condicionamiento_matricula': {
        'norma_id': ACUERDO_009,
        'articulo': 'Artículo 47',
        'ubicacion': 'numeral 1, literales a y b, parágrafo 1 — condicionamiento de matrícula',
        'pagina': 39,
        'cita': (
            'El condicionamiento procede agotadas las medidas formativas; al vencer su término, el '
            'instructor presenta en tres días hábiles el informe final y el comité recomienda levantarlo '
            'o cancelar la matrícula. Se admiten hasta dos condicionamientos superados.'
        ),
        'verificado': True,
    },
    'cancelacion_matricula': {
        'norma_id': ACUERDO_009,
        'articulo': 'Artículo 47',
        'ubicacion': 'numeral 2 — cancelación de matrícula',
        'pagina': 39,
        'cita': (
            'La cancelación procede cuando persisten las causales del condicionamiento, por faltas '
            'graves o gravísimas, o por situaciones de deserción.'
        ),
        'verificado': True,
    },
    'equipo_ejecutor_remite': {
        'norma_id': ACUERDO_009,
        'articulo': 'Artículo 48',
        'ubicacion': 'numerales 1 y 2 — equipo ejecutor y comité de evaluación y seguimiento',
        'pagina': 40,
        'pagina_final': 41,
        'cita': (
            'El equipo ejecutor aplica las medidas formativas y remite al comité el caso por su '
            'incumplimiento; el comité recomienda por escrito a la Subdirección del Centro.'
        ),
        'verificado': True,
    },
    'instancias_decisorias': {
        'norma_id': ACUERDO_009,
        'articulo': 'Artículo 49',
        'ubicacion': 'instancias decisorias',
        'pagina': 41,
        'cita': (
            'La primera instancia es la Subdirección del Centro de Formación y la segunda, la '
            'Dirección Regional.'
        ),
        'verificado': True,
    },
    'sesion_comite': {
        'norma_id': ACUERDO_009,
        'articulo': 'Artículo 51',
        'ubicacion': 'numeral 3 — sesión del comité',
        'pagina': 44,
        'pagina_final': 45,
        'cita': (
            'En la sesión el aprendiz presenta descargos y controvierte pruebas; el comité debate los '
            'hechos, la existencia de la falta, su calificación y si recomienda una sanción.'
        ),
        'verificado': True,
    },
    'acto_administrativo': {
        'norma_id': ACUERDO_009,
        'articulo': 'Artículo 51',
        'ubicacion': 'numeral 4 — acto administrativo sancionatorio',
        'pagina': 46,
        'cita': (
            'La Subdirección decide mediante acto motivado dentro de los quince días hábiles '
            'siguientes a la recepción del expediente.'
        ),
        'verificado': True,
    },
    'recursos_decision': {
        'norma_id': ACUERDO_009,
        'articulo': 'Artículo 51',
        'ubicacion': 'numerales 5 a 7 — notificación, recursos y firmeza',
        'pagina': 47,
        'cita': (
            'El acto se notifica al aprendiz; contra él procede el recurso de reposición y, en '
            'subsidio, el de apelación ante el Director Regional.'
        ),
        'verificado': True,
    },
    'debido_proceso': {
        'norma_id': ACUERDO_009,
        'articulo': 'Artículo 50',
        'ubicacion': 'numerales 1 a 7 — criterios para aplicar sanciones',
        'pagina': 42,
        'cita': (
            'Toda actuación garantiza publicidad, contradicción, presunción de inocencia, '
            'valoración integral de pruebas, motivación y proporcionalidad.'
        ),
        'verificado': True,
    },
}
