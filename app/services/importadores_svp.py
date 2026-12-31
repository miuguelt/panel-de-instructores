"""Utilidades idempotentes para importadores institucionales (SOFIA Plus, Zajuna, SGVA, SVP)."""

from __future__ import annotations

import hashlib
import json
from typing import Any, Iterable

FUENTES_IMPORTACION = {
    'sofia_plus': 'SOFIA Plus (Juicios y aprendices)',
    'zajuna': 'Zajuna (Actividad LMS / virtual)',
    'sgva': 'SGVA (Contratos de aprendizaje)',
    'svp': 'SVP (Seguimiento / vinculación)',
}


def huella_fila(fuente: str, fila: dict[str, Any]) -> str:
    """Genera una huella SHA-256 determinística por fila para evitar duplicados al reimportar."""
    payload = {'fuente': fuente, 'datos': {k: str(v).strip() for k, v in sorted(fila.items())}}
    crudo = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode('utf-8')
    return hashlib.sha256(crudo).hexdigest()


def deduplicar_lote(fuente: str, filas: Iterable[dict[str, Any]], huellas_existentes: set[str] | None = None) -> dict[str, Any]:
    """Separa filas nuevas de filas ya importadas usando sus huellas SHA-256."""
    if fuente not in FUENTES_IMPORTACION:
        raise ValueError(f'Fuente de importación no soportada: {fuente}')
    vistas = set(huellas_existentes or ())
    nuevas: list[dict[str, Any]] = []
    huellas_nuevas: list[str] = []
    omitidas = 0
    for fila in filas:
        huella = huella_fila(fuente, fila)
        if huella in vistas:
            omitidas += 1
            continue
        vistas.add(huella)
        nuevas.append(fila)
        huellas_nuevas.append(huella)
    return {
        'fuente': fuente,
        'nuevas': nuevas,
        'huellas_nuevas': huellas_nuevas,
        'omitidas': omitidas,
        'total_procesadas': len(nuevas) + omitidas,
    }
