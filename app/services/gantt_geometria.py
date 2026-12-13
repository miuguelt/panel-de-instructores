"""Cálculo de coordenadas horizontales y marcas de desfase para el cronograma Gantt."""

from __future__ import annotations


def calcular_posicion_linea(fecha, calendario):
    """Calcula la posición horizontal en porcentaje (0%..100%) sobre los bloques del calendario."""
    if not fecha or not calendario.get('bloques'):
        return 0.0
    bloques = calendario['bloques']
    total_bloques = len(bloques)
    if not total_bloques:
        return 0.0
    if fecha <= bloques[0]['inicio']:
        return 0.0
    if fecha >= bloques[-1]['fin']:
        return 100.0
    for indice, bloque in enumerate(bloques):
        if fecha < bloque['inicio']:
            return round(indice / total_bloques * 100, 2)
        if fecha <= bloque['fin']:
            dias = max((bloque['fin'] - bloque['inicio']).days + 1, 1)
            avance = (fecha - bloque['inicio']).days / dias
            return round((indice + min(max(avance, 0.0), 1.0)) / total_bloques * 100, 2)
    return 100.0


def asignar_rango_gantt(entidad, calendario, f_inicio, f_fin):
    """Calcula las coordenadas porcentuales de inicio y ancho para la barra del Gantt."""
    left_pct = calcular_posicion_linea(f_inicio, calendario)
    right_pct = calcular_posicion_linea(f_fin, calendario)
    entidad['gantt_left_pct'] = left_pct
    entidad['gantt_width_pct'] = max(round(right_pct - left_pct, 2), 1.2)


def asignar_desfase_gantt(comp, calendario, hoy):
    """Calcula la posición de cierre real o extensión por desfase sobre el mismo eje."""
    fin_plan_pct = round(min(comp.get('gantt_left_pct', 0.0) + comp.get('gantt_width_pct', 0.0), 100.0), 2)
    f_plan_fin = comp.get('fecha_plan_fin')
    f_cierre = comp.get('fecha_cierre_real')
    cierre_pct = calcular_posicion_linea(f_cierre, calendario) if f_cierre else None
    comp['gantt_cierre_pct'] = cierre_pct

    desfase_pct = 0.0
    if f_plan_fin:
        if f_cierre and f_cierre > f_plan_fin and cierre_pct is not None and cierre_pct > fin_plan_pct:
            desfase_pct = max(round(cierre_pct - fin_plan_pct, 2), 0.6)
        elif comp.get('dias_desfase', 0) > 0 and hoy > f_plan_fin:
            hoy_pct = calcular_posicion_linea(hoy, calendario)
            if hoy_pct > fin_plan_pct:
                desfase_pct = max(round(hoy_pct - fin_plan_pct, 2), 0.6)
    comp['gantt_desfase_left_pct'] = fin_plan_pct
    comp['gantt_desfase_width_pct'] = min(desfase_pct, round(max(100.0 - fin_plan_pct, 0.0), 2))


def aplicar_geometria_fase(fase, calendario, hoy):
    """Asigna marcas de cierre/desfase a cada competencia y la barra resumen de la fase."""
    competencias = fase.get('competencias') or []
    for comp in competencias:
        asignar_desfase_gantt(comp, calendario, hoy)
    fechas_ini = [c['fecha_plan_inicio'] for c in competencias if c.get('fecha_plan_inicio')]
    fechas_fin = [c['fecha_plan_fin'] for c in competencias if c.get('fecha_plan_fin')]
    if fechas_ini and fechas_fin:
        fase['fecha_plan_inicio'] = min(fechas_ini)
        fase['fecha_plan_fin'] = max(fechas_fin)
        asignar_rango_gantt(fase, calendario, fase['fecha_plan_inicio'], fase['fecha_plan_fin'])
