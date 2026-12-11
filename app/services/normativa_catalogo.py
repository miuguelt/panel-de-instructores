"""Normas SENA disponibles en PDF oficial dentro de ``app/normativa``.

Se separa de ``normativa_sena`` para que los módulos de fundamentos puedan
citar la norma sin depender del catálogo de fundamentos completo.
"""

from pathlib import Path

DIRECTORIO_NORMATIVA = Path(__file__).resolve().parent.parent / 'normativa'

ACUERDO_009 = 'acuerdo-009-2024'

CATALOGO_NORMAS = {
    ACUERDO_009: {
        'id': ACUERDO_009,
        'titulo': 'Acuerdo 009 de 2024 — Reglamento del Aprendiz SENA',
        'entidad': 'Consejo Directivo Nacional del SENA',
        'fecha': '2024-11-20',
        'publicacion': 'Diario Oficial No. 52.947 del 21 de noviembre de 2024',
        'deroga': 'Acuerdos 07 de 2012, 02 de 2014, 06 de 2023 y 02 de 2024',
        'url_oficial': 'https://normograma.sena.edu.co/compilacion/docs/acuerdo_sena_0009_2024.htm',
        'archivo': 'acuerdo_009_2024_reglamento_aprendiz.pdf',
        'sha256': '9cac709d79f48e0d73e3cdace0f2b3738d0a7ecbf95c4f8dbea043bbe2cb605c',
        'paginas': 48,
    },
}
