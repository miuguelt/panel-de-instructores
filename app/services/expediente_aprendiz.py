"""Identificación del expediente de un aprendiz en los formatos GD-F-003 y GD-F-004.

La línea del expediente describe el programa de formación, el número de ficha y
los datos del aprendiz dentro de la serie de historias académicas. La comparten
la hoja de control (GD-F-003) y el inventario documental (GD-F-004).
"""

from __future__ import annotations

import unicodedata
from typing import Iterable

ETIQUETAS_TIPO_DOCUMENTO = {'CC': 'C.C', 'TI': 'T.I', 'CE': 'C.E', 'PA': 'P.A'}


def sin_acentos(texto: str) -> str:
    """Quita tildes y diacríticos para ordenar y nombrar archivos."""
    descompuesto = unicodedata.normalize('NFKD', texto)
    return ''.join(
        caracter for caracter in descompuesto if not unicodedata.combining(caracter)
    ).casefold()


def clave_orden(valor) -> str:
    """Clave de ordenación insensible a mayúsculas, tildes y espacios repetidos."""
    return sin_acentos(' '.join(str(valor or '').split()))


def normalizar_programa(nombre: str | None) -> str:
    """Quita el punto final y los espacios sobrantes del nombre del programa."""
    return ' '.join(str(nombre or '').split()).rstrip('.').strip()


def etiqueta_tipo_documento(tipo: str | None) -> str:
    """Convierte el tipo técnico en la etiqueta del formato (CC -> C.C)."""
    clave = str(tipo or '').strip().upper()
    return ETIQUETAS_TIPO_DOCUMENTO.get(clave, clave or 'C.C')


def linea_expediente(ficha, aprendiz) -> str:
    """Texto que identifica la carpeta del aprendiz dentro de la serie documental."""
    programa = normalizar_programa(getattr(ficha, 'nombre_programa', None))
    codigo_ficha = str(
        getattr(ficha, 'codigo_ficha', None) or getattr(ficha, 'codigo', '') or ''
    ).strip()
    nombre = ' '.join(
        f'{getattr(aprendiz, "nombre", None) or ""} {getattr(aprendiz, "apellidos", None) or ""}'.split()
    )
    tipo = etiqueta_tipo_documento(getattr(aprendiz, 'tipo_documento', None))
    documento = str(getattr(aprendiz, 'documento', '') or '').strip()
    return f'{programa} / {codigo_ficha} - {nombre} - {tipo} - {documento}'


def ordenar_aprendices(aprendices: Iterable) -> list:
    """Ordena por apellidos, nombre y documento para que los formatos sean estables."""
    return sorted(
        list(aprendices or []),
        key=lambda aprendiz: (
            clave_orden(getattr(aprendiz, 'apellidos', None)),
            clave_orden(getattr(aprendiz, 'nombre', None)),
            clave_orden(getattr(aprendiz, 'documento', None)),
        ),
    )
