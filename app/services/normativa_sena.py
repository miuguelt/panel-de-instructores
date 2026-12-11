"""Catálogo verificado de normas SENA que sustentan las remisiones a comité.

Cada fundamento indica norma, artículo, numeral, literal o parágrafo y la página
del PDF oficial donde el instructor puede leer el texto. Las páginas se
comprobaron sobre el escaneo oficial del Acuerdo 009 de 2024 (48 páginas), cuya
numeración impresa coincide con la página del PDF.

Las citas son resúmenes fieles y breves, no transcripciones completas: el texto
vinculante es siempre el del PDF.
"""

import hashlib

from app.services.normativa_catalogo import ACUERDO_009, CATALOGO_NORMAS, DIRECTORIO_NORMATIVA
from app.services.normativa_fundamentos_deberes import FUNDAMENTOS_DEBERES
from app.services.normativa_fundamentos_desercion import FUNDAMENTOS_DESERCION
from app.services.normativa_fundamentos_disciplina import FUNDAMENTOS_DISCIPLINA

__all__ = [
    'ACUERDO_009', 'CATALOGO_NORMAS', 'DIRECTORIO_NORMATIVA', 'FUNDAMENTOS',
    'obtener_norma', 'ruta_archivo', 'url_descarga', 'obtener_fundamento',
    'formatear_referencia', 'fundamentos_de', 'sha256_archivo', 'validar_catalogo',
]

FUNDAMENTOS = {**FUNDAMENTOS_DESERCION, **FUNDAMENTOS_DISCIPLINA, **FUNDAMENTOS_DEBERES}


def obtener_norma(norma_id):
    """Devuelve la ficha de una norma del catálogo o None si no existe."""
    return CATALOGO_NORMAS.get(norma_id)


def ruta_archivo(norma_id):
    """Ruta local del PDF de la norma, o None si la norma no existe."""
    norma = obtener_norma(norma_id)
    if not norma:
        return None
    return DIRECTORIO_NORMATIVA / norma['archivo']


def url_descarga(norma_id, pagina=None):
    """URL interna para abrir el PDF, posicionada en la página indicada."""
    if not obtener_norma(norma_id):
        return None
    base = f'/instructor/normativa/{norma_id}'
    return f'{base}#page={int(pagina)}' if pagina else base


def obtener_fundamento(clave):
    """Fundamento listo para guardar en una alerta y mostrar al instructor.

    Lanza KeyError si la clave no existe: una regla sin fundamento es un error
    de programación que no debe llegar silenciosamente a la interfaz.
    """
    base = FUNDAMENTOS[clave]
    norma = obtener_norma(base['norma_id']) if base['norma_id'] else None
    fundamento = dict(base)
    fundamento['clave'] = clave
    fundamento['norma'] = norma['titulo'] if norma else None
    fundamento['url'] = url_descarga(base['norma_id'], base['pagina']) if norma else None
    fundamento['referencia'] = formatear_referencia(fundamento)
    return fundamento


def formatear_referencia(fundamento):
    """Texto corto: 'Acuerdo 009 de 2024 — Artículo 30, numeral 2 (pág. 31)'."""
    if not fundamento.get('norma_id'):
        return f"{fundamento['articulo']} (sin respaldo normativo explícito)"
    norma = obtener_norma(fundamento['norma_id'])
    corto = norma['titulo'].split(' — ')[0]
    pagina = fundamento['pagina']
    if fundamento.get('pagina_final'):
        paginas = f"págs. {pagina}-{fundamento['pagina_final']}"
    else:
        paginas = f'pág. {pagina}'
    return f"{corto} — {fundamento['articulo']}, {fundamento['ubicacion']} ({paginas})"


def fundamentos_de(*claves):
    """Lista de fundamentos para varias claves, en el orden recibido."""
    return [obtener_fundamento(clave) for clave in claves]


def sha256_archivo(ruta):
    digest = hashlib.sha256()
    with open(ruta, 'rb') as archivo:
        for bloque in iter(lambda: archivo.read(65536), b''):
            digest.update(bloque)
    return digest.hexdigest()


def validar_catalogo():
    """Lista de problemas del catálogo; vacía cuando todo es consistente."""
    problemas = []
    for norma_id, norma in CATALOGO_NORMAS.items():
        ruta = ruta_archivo(norma_id)
        if not ruta.is_file():
            problemas.append(f'{norma_id}: falta el archivo {norma["archivo"]}')
        elif sha256_archivo(ruta) != norma['sha256']:
            problemas.append(f'{norma_id}: el hash SHA-256 no coincide')
    for clave, fundamento in FUNDAMENTOS.items():
        norma_id = fundamento['norma_id']
        if norma_id is None:
            if fundamento['verificado']:
                problemas.append(f'{clave}: sin norma no puede marcarse como verificado')
            continue
        norma = obtener_norma(norma_id)
        if not norma:
            problemas.append(f'{clave}: norma desconocida {norma_id}')
            continue
        ultima = fundamento.get('pagina_final', fundamento['pagina'])
        if not (1 <= fundamento['pagina'] <= ultima <= norma['paginas']):
            problemas.append(f'{clave}: página fuera del documento')
    return problemas
