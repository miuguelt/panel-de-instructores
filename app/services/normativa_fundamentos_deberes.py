"""Deberes y prohibiciones adicionales del Acuerdo 009 de 2024 para causales de comité.

Páginas comprobadas sobre el escaneo oficial: Art. 8 (págs. 12 y 13) y Art. 9
(pág. 15). Las citas resumen el texto; el vinculante es el del PDF.
"""

from app.services.normativa_catalogo import ACUERDO_009

FUNDAMENTOS_DEBERES = {
    'deber_novedades': {
        'norma_id': ACUERDO_009,
        'articulo': 'Artículo 8',
        'ubicacion': 'numeral 10 — deberes del aprendiz',
        'pagina': 12,
        'cita': (
            'Cumplir el procedimiento establecido para gestionar las novedades (traslado, '
            'aplazamiento, retiro voluntario, reintegro) que presente durante su proceso formativo.'
        ),
        'verificado': True,
    },
    'deber_seguridad': {
        'norma_id': ACUERDO_009,
        'articulo': 'Artículo 8',
        'ubicacion': 'numerales 15 y 16 — deberes del aprendiz',
        'pagina': 12,
        'cita': (
            'Usar los elementos de protección personal, aplicar las buenas prácticas de seguridad '
            'y salud en el trabajo y cumplir los protocolos de bioseguridad para prevenir riesgos.'
        ),
        'verificado': True,
    },
    'deber_plataformas': {
        'norma_id': ACUERDO_009,
        'articulo': 'Artículo 8',
        'ubicacion': 'numeral 21 — deberes del aprendiz',
        'pagina': 13,
        'cita': (
            'Ingresar debidamente identificado a las plataformas virtuales; el usuario y la '
            'contraseña son personales e intransferibles y su mal uso es responsabilidad del aprendiz.'
        ),
        'verificado': True,
    },
    'deber_documentacion': {
        'norma_id': ACUERDO_009,
        'articulo': 'Artículo 8',
        'ubicacion': 'numeral 23 — deberes del aprendiz',
        'pagina': 13,
        'cita': (
            'Entregar oportunamente la documentación requerida en el proceso formativo; debe ser '
            'veraz y el aprendiz responde por la veracidad de la información que aporta.'
        ),
        'verificado': True,
    },
    'prohibicion_evasion': {
        'norma_id': ACUERDO_009,
        'articulo': 'Artículo 9',
        'ubicacion': 'numeral 12 — prohibiciones',
        'pagina': 15,
        'cita': (
            'Ingresar o salir de las instalaciones del centro por sitios diferentes a la portería, '
            'saltando muros, cercas o violentando puertas, ventanas y cerraduras.'
        ),
        'verificado': True,
    },
    'prohibicion_rayar_publicar': {
        'norma_id': ACUERDO_009,
        'articulo': 'Artículo 9',
        'ubicacion': 'numeral 13 — prohibiciones',
        'pagina': 15,
        'cita': (
            'Rayar o escribir sobre objetos o muebles de las instalaciones, o publicar avisos en '
            'sitios no autorizados; tampoco mensajes de hostigamiento, acoso o burla.'
        ),
        'verificado': True,
    },
    'prohibicion_discriminacion': {
        'norma_id': ACUERDO_009,
        'articulo': 'Artículo 9',
        'ubicacion': 'numeral 14 — prohibiciones',
        'pagina': 15,
        'cita': (
            'Discriminar a cualquier integrante de la comunidad SENA por raza, nacionalidad, '
            'origen, lengua, religión, identidad de género, orientación sexual, discapacidad u '
            'opinión política.'
        ),
        'verificado': True,
    },
}
