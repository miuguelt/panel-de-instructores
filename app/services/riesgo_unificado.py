"""Motor único de riesgo académico y disciplinario multi-modalidad (dos capas).

Capa 1 (Causal normativa): Acuerdo 009/2024 y Acuerdo 002/2026. Solo hechos
reglamentarios verificables habilitan remisión formal a comité.
Capa 2 (Indicador preventivo interno): alertas tempranas no sancionatorias
(porcentaje de asistencia, tareas vencidas, planes pendientes y llamados).
"""

from __future__ import annotations

from datetime import date
from typing import Any

from app.helpers import fecha_hoy_colombia

DIAS_INACTIVIDAD_VIRTUAL_DESERCION = 20
UMBRAL_CONSECUTIVAS_PRESENCIAL = 3
UMBRAL_ACUMULADAS_PRESENCIAL = 5
UMBRAL_ASISTENCIA_PREVENTIVO = 75.0


def evaluar_riesgo_dos_capas(
    *,
    modalidad: str = 'presencial',
    regimen: str = 'acuerdo_009_2024',
    faltas_consecutivas: int = 0,
    faltas_acumuladas: int = 0,
    dias_inactividad_virtual: int = 0,
    reintegro_vencido: bool = False,
    pct_asistencia: float | None = 100.0,
    tareas_incumplidas: int = 0,
    planes_vencidos: int = 0,
    llamados_recientes: int = 0,
    hoy: date | None = None,
) -> dict[str, Any]:
    """Evalúa un aprendiz en dos capas separadas: causal normativa vs. alertas preventivas."""
    _ = hoy or fecha_hoy_colombia()
    mod = (modalidad or 'presencial').strip().lower()
    es_virtual = mod in ('virtual', 'distancia')
    norma = 'Acuerdo 002/2026' if regimen == 'acuerdo_002_2026' else 'Acuerdo 009/2024'

    causales: list[dict[str, str]] = []
    if reintegro_vencido:
        causales.append({
            'codigo': 'reintegro_vencido',
            'titulo': 'No solicitó reintegro a tiempo',
            'norma': f'{norma}, Art. 30 num. 3',
        })
    if es_virtual:
        if dias_inactividad_virtual >= DIAS_INACTIVIDAD_VIRTUAL_DESERCION:
            causales.append({
                'codigo': 'inactividad_virtual_20d',
                'titulo': f'{dias_inactividad_virtual} días calendario sin ingreso ni evidencias',
                'norma': f'{norma}, Art. 30 num. 1 lit. b',
            })
    else:
        if faltas_consecutivas >= UMBRAL_CONSECUTIVAS_PRESENCIAL:
            causales.append({
                'codigo': 'consecutivas_3',
                'titulo': f'{faltas_consecutivas} sesiones continuas sin justificar',
                'norma': f'{norma}, Art. 30 num. 1 lit. a',
            })
        elif faltas_acumuladas >= UMBRAL_ACUMULADAS_PRESENCIAL:
            causales.append({
                'codigo': 'acumuladas_5',
                'titulo': f'{faltas_acumuladas} faltas injustificadas acumuladas',
                'norma': f'{norma}, Art. 30 num. 1 lit. a',
            })

    preventivas: list[str] = []
    if pct_asistencia is not None and pct_asistencia < UMBRAL_ASISTENCIA_PREVENTIVO:
        preventivas.append(f'Asistencia preventiva baja ({pct_asistencia:g}% < 75%).')
    if tareas_incumplidas > 0:
        preventivas.append(f'{tareas_incumplidas} actividad(es) académica(s) vencida(s) o rechazada(s).')
    if planes_vencidos > 0:
        preventivas.append(f'{planes_vencidos} plan(es) de mejoramiento vencido(s).')
    if llamados_recientes > 0:
        preventivas.append(f'{llamados_recientes} llamado(s) de atención reciente(s).')

    puntaje = (
        len(causales) * 50
        + (20 if pct_asistencia is not None and pct_asistencia < UMBRAL_ASISTENCIA_PREVENTIVO else 0)
        + min(tareas_incumplidas * 5, 15)
        + min(planes_vencidos * 15, 30)
        + min(llamados_recientes * 5, 10)
    )
    puntaje = min(puntaje, 100)

    if causales:
        nivel = 'rojo'
        resumen = f'Requiere revisión de comité: {causales[0]["titulo"]}.'
    elif preventivas:
        nivel = 'amarillo'
        resumen = f'Seguimiento preventivo (no sancionatorio): {preventivas[0]}'
    else:
        nivel = 'verde'
        resumen = 'Sin alertas normativas ni preventivas activas.'

    return {
        'nivel': nivel,
        'puntaje': puntaje,
        'modalidad': mod,
        'norma_corta': norma,
        'tiene_causal_normativa': bool(causales),
        'causales_normativas': causales,
        'alertas_preventivas': preventivas,
        'resumen_humano': resumen,
    }


def evaluar_riesgo_aprendiz(aprendiz, ficha, indicadores: dict[str, Any] | None = None, *, hoy: date | None = None) -> dict[str, Any]:
    """Evalúa el riesgo unificado leyendo modalidad y régimen directamente de la ficha."""
    ind = indicadores or {}
    return evaluar_riesgo_dos_capas(
        modalidad=getattr(ficha, 'modalidad', 'presencial'),
        regimen=getattr(ficha, 'regimen_reglamento', 'acuerdo_009_2024'),
        faltas_consecutivas=int(ind.get('consecutivas') or 0),
        faltas_acumuladas=int(ind.get('faltas') or 0),
        dias_inactividad_virtual=int(ind.get('dias_inactividad_virtual') or 0),
        reintegro_vencido=bool(ind.get('reintegro_vencido')),
        pct_asistencia=ind.get('asistencia'),
        tareas_incumplidas=int(ind.get('tareas_incumplidas') or 0),
        planes_vencidos=int(ind.get('planes_vencidos') or 0),
        llamados_recientes=int(ind.get('llamados') or 0),
        hoy=hoy,
    )
