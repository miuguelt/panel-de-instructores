"""Agrupación pura de aprendices por estado para las actas GOR-F-084.

Las actas de avance y cierre presentan una subtabla por estado (En formación,
Condicionado, Retirado, etc.) y todas las actas incluyen un resumen con la
cantidad y el porcentaje de aprendices en cada estado.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

from app.models.aprendiz import etiqueta_estado, normalizar_estado

# Orden institucional: primero quienes siguen en formación, al final las bajas.
ORDEN_ESTADOS: tuple[str, ...] = (
    'EN_FORMACION',
    'INDUCCION',
    'CONDICIONADO',
    'APLAZADO',
    'EN_APLAZAMIENTO',
    'POR_CERTIFICAR',
    'CERTIFICADO',
    'RETIRO_VOLUNTARIO',
    'RETIRADO',
    'CANCELADO',
    'ABANDONO',
    'DESERCION',
    'TRASLADADO',
    'NO_APTO',
)
_ALIAS_ESTADO = {'EN': 'EN_FORMACION'}
_SIN_ESTADO = 'SIN_ESTADO'
_ETIQUETA_SIN_ESTADO = 'Sin estado registrado'


def clave_estado(estado: Any) -> str:
    """Normaliza el estado técnico y unifica alias (EN → EN_FORMACION)."""
    normalizado = normalizar_estado(estado)
    if not normalizado:
        return _SIN_ESTADO
    return _ALIAS_ESTADO.get(normalizado, normalizado)


def _etiqueta(clave: str) -> str:
    return _ETIQUETA_SIN_ESTADO if clave == _SIN_ESTADO else etiqueta_estado(clave)


def _orden_grupo(clave: str) -> tuple[int, str]:
    if clave in ORDEN_ESTADOS:
        return (ORDEN_ESTADOS.index(clave), '')
    if clave == _SIN_ESTADO:
        return (len(ORDEN_ESTADOS) + 1, '')
    return (len(ORDEN_ESTADOS), _etiqueta(clave).casefold())


def _documento(aprendiz: Any) -> str:
    tipo = getattr(aprendiz, 'tipo_documento', None) or 'CC'
    numero = getattr(aprendiz, 'documento', None) or ''
    return f'{tipo} {numero}'.strip()


def agrupar_por_estado(
    aprendices: Iterable[Any],
    observacion: Callable[[Any], str] | None = None,
) -> list[dict[str, Any]]:
    """Agrupa aprendices por estado en orden institucional, con aprendices ordenados por nombre."""
    grupos: dict[str, list[Any]] = {}
    for aprendiz in aprendices:
        grupos.setdefault(clave_estado(getattr(aprendiz, 'estado', None)), []).append(aprendiz)

    resultado: list[dict[str, Any]] = []
    for clave in sorted(grupos, key=_orden_grupo):
        miembros = sorted(
            grupos[clave],
            key=lambda a: str(getattr(a, 'nombre_completo', '') or '').casefold(),
        )
        resultado.append({
            'estado': _etiqueta(clave),
            'cantidad': len(miembros),
            'aprendices': [
                {
                    'nombre': str(getattr(a, 'nombre_completo', '') or ''),
                    'documento': _documento(a),
                    'observacion': (observacion(a) if observacion else '') or '',
                }
                for a in miembros
            ],
        })
    return resultado


def resumen_por_estado(grupos: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Filas de resumen (estado, cantidad, porcentaje) con porcentajes que suman 100 %."""
    total = sum(int(g.get('cantidad') or 0) for g in grupos)
    if not total:
        return []
    # Método del mayor residuo para que los porcentajes enteros sumen exactamente 100.
    exactos = [int(g.get('cantidad') or 0) * 100 / total for g in grupos]
    enteros = [int(v) for v in exactos]
    faltante = 100 - sum(enteros)
    por_residuo = sorted(range(len(grupos)), key=lambda i: (-(exactos[i] - enteros[i]), i))
    for i in por_residuo[:faltante]:
        enteros[i] += 1

    filas = [
        {
            'estado': str(g.get('estado') or ''),
            'cantidad': str(int(g.get('cantidad') or 0)),
            'porcentaje': f'{enteros[i]} %',
        }
        for i, g in enumerate(grupos)
    ]
    filas.append({'estado': 'Total', 'cantidad': str(total), 'porcentaje': '100 %'})
    return filas


__all__ = [
    'ORDEN_ESTADOS',
    'agrupar_por_estado',
    'clave_estado',
    'resumen_por_estado',
]
