"""Pure mapping rules for the training catalogue (node -> area -> executing team).

No database access: callers pass plain dictionaries so the rules stay deterministic
and testable (Tier 1).
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping

_NO_ALFANUMERICO = re.compile(r'[^a-z0-9]+')


def normalizar(texto: str | None) -> str:
    """Lowercase, strip accents and collapse punctuation into single spaces."""
    if not texto:
        return ''
    sin_tildes = unicodedata.normalize('NFKD', str(texto))
    sin_tildes = ''.join(c for c in sin_tildes if not unicodedata.combining(c))
    return _NO_ALFANUMERICO.sub(' ', sin_tildes.lower()).strip()


def _contiene(texto: str, clave: str) -> bool:
    return f' {clave} ' in f' {texto} '


def area_por_texto(texto: str | None, palabras_por_area: Mapping[str, Iterable[str]]) -> str | None:
    """Return the area whose keyword best matches ``texto`` (longest keyword wins).

    Ties keep the first area in mapping order, so the catalogue file decides priority.
    """
    objetivo = normalizar(texto)
    if not objetivo:
        return None
    mejor_area, mejor_largo = None, 0
    for area, palabras in palabras_por_area.items():
        for palabra in palabras:
            clave = normalizar(palabra)
            if clave and len(clave) > mejor_largo and _contiene(objetivo, clave):
                mejor_area, mejor_largo = area, len(clave)
    return mejor_area


def area_de_programa(codigo: str | None, nombre: str | None,
                     area_por_codigo: Mapping[str, str],
                     palabras_por_area: Mapping[str, Iterable[str]]) -> str | None:
    """Known programme code wins; otherwise infer the area from the programme name."""
    codigo_limpio = (codigo or '').strip()
    if codigo_limpio and codigo_limpio in area_por_codigo:
        return area_por_codigo[codigo_limpio]
    return area_por_texto(nombre, palabras_por_area)


def area_de_carrera(carrera: str | None, area_por_carrera: Mapping[str, str],
                    palabras_por_area: Mapping[str, Iterable[str]]) -> str | None:
    """Exact catalogue career first; free text falls back to keyword inference."""
    clave = normalizar(carrera)
    if not clave:
        return None
    exactas = {normalizar(nombre): area for nombre, area in area_por_carrera.items()}
    if clave in exactas:
        return exactas[clave]
    return area_por_texto(carrera, palabras_por_area)


def correos_lista(valor: str | None) -> set[str]:
    """Parse a comma/semicolon separated list of e-mails or domains into a lowercase set."""
    return {parte.strip().lower() for parte in re.split(r'[,;\s]+', valor or '') if parte.strip()}


def dominio_permitido(correo: str, dominios: set[str]) -> bool:
    """Empty allow-list means any verified account is accepted."""
    if not dominios:
        return True
    dominio = correo.rsplit('@', 1)[-1].lower() if '@' in correo else ''
    return dominio in {d.lstrip('@') for d in dominios}
