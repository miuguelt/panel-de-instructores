"""Utilidades puras de redacción natural y concordancia en español de Colombia."""

from __future__ import annotations


def pluralizar(cantidad: int, singular: str, plural: str) -> str:
    """Retorna la cantidad seguida del sustantivo concordado en singular o plural."""
    forma = singular if cantidad == 1 else plural
    return f'{cantidad} {forma}'


def concordar(cantidad: int, singular: str, plural: str) -> str:
    """Retorna únicamente la forma singular o plural según la cantidad indicada."""
    return singular if cantidad == 1 else plural


def unir_lista_es(elementos: list[str]) -> str:
    """Une una secuencia de textos con comas y conjunción «y» en español."""
    limpios = [str(item).strip() for item in elementos if str(item or '').strip()]
    if not limpios:
        return ''
    if len(limpios) == 1:
        return limpios[0]
    if len(limpios) == 2:
        return f'{limpios[0]} y {limpios[1]}'
    return f'{", ".join(limpios[:-1])} y {limpios[-1]}'


__all__ = ['concordar', 'pluralizar', 'unir_lista_es']
