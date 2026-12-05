"""Extracción extendida del diseño curricular oficial (PDF SENA).

Complementa ``programa_formacion.py`` con metadatos institucionales (versión,
tipo de oferta, título), dotación mínima de ambientes (3.4), materiales (4.9)
y segmentación de saberes y criterios por resultado de aprendizaje.
"""

from __future__ import annotations

import re
import unicodedata


_TITULOS_BLOQUE_COMPETENCIA = (
    r'4\.\s*CONTENIDOS?\s+CURRICULARES?|'
    r'4\.1\s*NORMA|4\.6\s*CONOCIMIENTOS|4\.7\s*CRITERIOS|4\.8\s*PERFIL'
)


def _limpiar_linea(texto: str) -> str:
    limpio = re.sub(r'\bDE SOFTWARE\b', '', str(texto or ''), flags=re.I)
    return re.sub(r'\s+', ' ', limpio).strip()


def _clave(texto: str) -> str:
    norm = unicodedata.normalize('NFKD', str(texto or ''))
    sin_tildes = ''.join(c for c in norm if not unicodedata.combining(c)).lower()
    return re.sub(r'[^a-z0-9]+', ' ', sin_tildes).strip()


def extraer_metadatos_extendidos(texto: str) -> dict[str, str]:
    """Extrae versión, tipo de programa (Titulada/Complementaria) y título."""
    cabeza = (texto or '')[:5000]
    version = ''
    m_ver = re.search(
        r'1\.3\.?\s*Versi[óo]n\s*(?:del\s*)?Programa:?\s*(\d{1,2})\b(?![ \t]*\d)',
        cabeza,
        re.I,
    )
    if not m_ver:
        m_ver = re.search(r'el programa a[úu]n se encuentra vigente\s*\n\s*(\d{1,2})\b', cabeza, re.I)
    if not m_ver:
        m_ver = re.search(r'1\.3\.?\s*Versi[óo]n[^\n]*\n\s*(\d{1,2})\b', cabeza, re.I)
    if m_ver:
        version = m_ver.group(1).strip()

    tipo_programa = ''
    if re.search(r'1\.6\.?\s*Tipo\s+de\s+programa\s*:?\s*COMPLEMENTARI', cabeza, re.I) or re.search(
        r'FORMACI[ÓO]N\s+COMPLEMENTARIA', cabeza, re.I
    ):
        tipo_programa = 'Complementaria'
    elif re.search(r'TITULAD[OA]', cabeza, re.I):
        tipo_programa = 'Titulada'

    titulo = ''
    m_titulo = re.search(
        r'1\.7\.?\s*T[íi]tulo\s+o\s+certificado\s+que\s+obtendr[áa]\s*:?\s*([^\n]+)',
        cabeza,
        re.I,
    )
    if m_titulo:
        cand = _limpiar_linea(m_titulo.group(1))
        if cand and 'justificaci' not in cand.lower():
            titulo = cand

    return {
        'version_programa': version,
        'tipo_programa': tipo_programa or 'Titulada',
        'titulo_certificado': titulo,
    }


def extraer_dotacion_ambientes(texto: str) -> dict[str, list[str]]:
    """Extrae la sección 3.4 de dotación mínima de ambientes del diseño curricular."""
    inicio = re.search(r'3\.4\s*DOTACI[ÓO]N\s+M[ÍI]NIMA\s+DE\s+AMBIENTES[^\n]*', texto or '', re.I)
    if not inicio:
        return {}
    cuerpo = (texto or '')[inicio.end():]
    fin = re.search(r'4\.\s*CONTENIDOS?\s+CURRICULARES?', cuerpo, re.I)
    if fin:
        cuerpo = cuerpo[:fin.start()]

    secciones = [
        ('caracterizacion', r'3\.4\.1\s*Caracterizaci[óo]n\s+de\s+ambiente\s+m[íi]nimo:?'),
        ('maquinaria_equipo', r'3\.4\.2\s*Maquinaria\s+y\s+Equipo\s+Especializado:?'),
        ('software', r'3\.4\.3\s*Software\s+Especializado:?'),
        ('herramientas', r'3\.4\.4\s*Herramientas\s+Especializadas:?'),
        ('simuladores', r'3\.4\.5\s*Simuladores\s+espec[íi]ficos[^\n:]*:?'),
        ('muebles', r'3\.4\.6\s*Muebles\s+colaborativos:?'),
        ('tic', r'3\.4\.7\s*Tecnolog[íi]as\s+de\s+la\s+informaci[óo]n[^\n:]*:?'),
        ('seguridad', r'3\.4\.8\s*Elementos\s+y\s+condiciones[^\n:]*:?'),
    ]

    posiciones: list[tuple[int, int, str]] = []
    for clave, patron in secciones:
        m = re.search(patron, cuerpo, re.I)
        if m:
            posiciones.append((m.start(), m.end(), clave))
    posiciones.sort(key=lambda item: item[0])

    resultado: dict[str, list[str]] = {}
    for idx, (_ini, fin_titulo, clave) in enumerate(posiciones):
        siguiente = posiciones[idx + 1][0] if idx + 1 < len(posiciones) else len(cuerpo)
        fragmento = cuerpo[fin_titulo:siguiente]
        items = _extraer_items_lista(fragmento)
        if items:
            resultado[clave] = items
    return resultado


def extraer_materiales_programa(texto: str) -> list[str]:
    """Extrae la sección 4.9 de materiales de formación si el PDF la diligencia."""
    m = re.search(r'4\.9\s*MATERIALES\s+DE\s+FORMACI[ÓO]N(.*?)(?:4\.10|5\.|6\.\s*CONTROL|$)', texto or '', re.S | re.I)
    if not m:
        return []
    cuerpo = m.group(1)
    cuerpo = re.sub(
        r'Tipo\s+Material\s+Descripci[óo]n\s+del\s+Material\s+Codificaci[óo]n\s+ORIONS\s+Unidades\s+Cantidad',
        '',
        cuerpo,
        flags=re.I,
    )
    return _extraer_items_lista(cuerpo)


def _extraer_items_lista(texto: str) -> list[str]:
    if not texto:
        return []
    normalizado = re.sub(r'[\u2022\u2023\u25E6\u2043\u2219·]\s*', '* ', texto)
    items: list[str] = []
    for linea in normalizado.splitlines():
        linea = linea.strip()
        if not linea:
            continue
        partes = [p.strip() for p in linea.split('*') if p.strip()] if '*' in linea else [linea]
        for parte in partes:
            limpio = _limpiar_linea(parte)
            if len(limpio) > 2:
                items.append(limpio)
    return items


def _emparejar_encabezado(linea: str, resultados: list[dict]) -> int | None:
    """Detecta si una línea funciona como subtítulo de un resultado de aprendizaje."""
    limpia = linea.strip()
    if not limpia.endswith(':'):
        return None
    clave_linea = _clave(limpia.rstrip(':'))
    if len(clave_linea) < 12:
        return None
    for idx, res in enumerate(resultados):
        clave_rap = _clave(res.get('nombre', ''))
        if not clave_rap:
            continue
        if clave_linea == clave_rap or clave_linea in clave_rap or clave_rap in clave_linea:
            return idx
    return None


def _emparejar_sufijo_numerado(item: str, resultados: list[dict]) -> int | None:
    """Detecta sufijos tipo ``(1)`` o ``(2)`` que enlazan con el número de RAP."""
    m = re.search(r'\((\d{1,2})\)\s*\.?\s*$', item.strip())
    if not m:
        return None
    num = int(m.group(1))
    for idx, res in enumerate(resultados):
        try:
            if int(res.get('numero', '0')) == num:
                return idx
        except (TypeError, ValueError):
            continue
    return None


_STOPWORDS_RAP = {
    'de', 'la', 'el', 'los', 'las', 'del', 'al', 'en', 'con', 'por', 'para', 'y', 'o',
    'a', 'un', 'una', 'unos', 'unas', 'segun', 'acuerdo', 'contexto', 'productivo',
    'social', 'software', 'programa', 'formacion', 'proceso', 'procesos', 'actividades',
}


def _tokens_significativos(texto: str) -> set[str]:
    palabras = _clave(texto).split()
    return {p[:6] if len(p) > 6 else p for p in palabras if len(p) > 3 and p not in _STOPWORDS_RAP}


def _asignar_por_afinidad(items: list[str], resultados: list[dict]) -> dict[int, list[str]]:
    """Distribuye listas planas por afinidad léxica con cada RAP sin omitir ítems."""
    limpios = [it for it in items if _emparejar_encabezado(it, resultados) is None]
    if not limpios:
        return {}
    n = len(resultados)
    tokens_rap = [_tokens_significativos(r.get('nombre', '')) for r in resultados]
    asignados: dict[int, list[str]] = {i: [] for i in range(n)}
    pendientes: list[str] = []

    for item in limpios:
        tok_item = _tokens_significativos(item)
        puntajes = [len(tok_item & t_rap) for t_rap in tokens_rap]
        mejor = max(puntajes)
        if mejor > 0:
            idx_mejor = min(
                (i for i, p in enumerate(puntajes) if p == mejor),
                key=lambda i: len(asignados[i]),
            )
            asignados[idx_mejor].append(item)
        else:
            pendientes.append(item)

    for item in pendientes:
        idx_menor = min(range(n), key=lambda i: len(asignados[i]))
        asignados[idx_menor].append(item)
    return asignados


def segmentar_items_por_rap(items: list[str], resultados: list[dict]) -> dict[int, list[str]]:
    """Asocia saberes o criterios a cada índice de RAP por subtítulo o afinidad semántica."""
    if not items or not resultados:
        return {}
    if len(resultados) == 1:
        return {0: [it for it in items if _emparejar_encabezado(it, resultados) is None]}

    por_rap: dict[int, list[str]] = {}
    indice_activo: int | None = None
    hubo_encabezados = False

    for item in items:
        match_enc = _emparejar_encabezado(item, resultados)
        if match_enc is not None:
            indice_activo = match_enc
            hubo_encabezados = True
            continue
        match_num = _emparejar_sufijo_numerado(item, resultados)
        if match_num is not None:
            por_rap.setdefault(match_num, []).append(item)
            hubo_encabezados = True
            continue
        if indice_activo is not None:
            por_rap.setdefault(indice_activo, []).append(item)

    if hubo_encabezados and por_rap:
        return por_rap
    return _asignar_por_afinidad(items, resultados)
