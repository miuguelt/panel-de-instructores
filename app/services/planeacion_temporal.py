"""Cálculo temporal (Trimestre y Mes), ponderación horaria por RAP y AP secuenciales."""

from __future__ import annotations

import math
import re
import unicodedata
from datetime import date, timedelta

from app.services.calendario_formacion import construir_calendario


_MESES_CORTO = (
    'Ene', 'Feb', 'Mar', 'Abr', 'May', 'Jun',
    'Jul', 'Ago', 'Sep', 'Oct', 'Nov', 'Dic',
)

_VERBOS_PESO_ALTO = (
    'codificar', 'construir', 'desarrollar', 'implementar', 'estructurar',
    'modelar', 'disenar', 'desplegar', 'implantar', 'elaborar', 'crear', 'ejecutar',
)
_VERBOS_PESO_BAJO = (
    'planear', 'identificar', 'alistar', 'reconocer', 'verificar',
    'validar', 'documentar', 'evaluar', 'probar', 'optimizar',
)


def _clave(texto: str) -> str:
    norm = unicodedata.normalize('NFKD', str(texto or ''))
    sin_tildes = ''.join(c for c in norm if not unicodedata.combining(c)).lower()
    return re.sub(r'[^a-z0-9]+', ' ', sin_tildes).strip()


def peso_complejidad_rap(
    rap_nombre: str,
    saberes_s: list[str],
    saberes_p: list[str],
    criterios: list[str],
) -> float:
    """Calcula un peso relativo realista según verbo principal y carga de saberes."""
    limpio = _clave(re.sub(r'^\s*\d{1,2}[\s.\-–:]+', '', str(rap_nombre or '')))
    verbo = limpio.split()[0] if limpio else ''
    factor_verbo = 1.0
    if verbo in _VERBOS_PESO_ALTO:
        factor_verbo = 1.65
    elif verbo in _VERBOS_PESO_BAJO:
        factor_verbo = 0.8
    contenido = max(len(saberes_s) + len(saberes_p) + len(criterios), 1)
    return round(factor_verbo * (1.0 + min(contenido, 40) / 20.0), 3)


def repartir_horas_ponderadas(
    horas_totales: float | int,
    pesos_rap: list[float],
    porcentaje_directo: int = 80,
) -> list[tuple[int, int]]:
    """Reparte horas enteras por RAP proporcionalmente a su peso, cuadrando el total exacto."""
    n = max(len(pesos_rap or []), 1)
    total = max(int(round(float(horas_totales or 0))), 0)
    pct = min(max(int(porcentaje_directo), 0), 100)
    if total == 0:
        return [(0, 0) for _ in range(n)]

    pesos = [max(float(p), 0.1) for p in (pesos_rap or [1.0])]
    suma_pesos = sum(pesos)
    exactos = [total * p / suma_pesos for p in pesos]
    enteros = [int(math.floor(x)) for x in exactos]
    if total >= n:
        for i in range(n):
            if enteros[i] == 0:
                enteros[i] = 1
    while sum(enteros) > total:
        idx_max = max(range(n), key=lambda i: enteros[i])
        enteros[idx_max] -= 1
    faltante = total - sum(enteros)
    orden_residuo = sorted(range(n), key=lambda i: exactos[i] - enteros[i], reverse=True)
    for k in range(max(faltante, 0)):
        enteros[orden_residuo[k % n]] += 1

    resultado: list[tuple[int, int]] = []
    for subtotal in enteros:
        directas = int(round(subtotal * pct / 100.0))
        resultado.append((directas, subtotal - directas))
    return resultado


def _nombre_corto_hito(comp_texto: str) -> str:
    limpio = re.sub(r'^\s*\d{6,10}\s*[-–]\s*', '', str(comp_texto or '')).strip()
    limpio = re.split(r'\s+—\s+', limpio)[0].strip().rstrip('.')
    if not limpio:
        return 'Consolidar actividades del proyecto formativo'
    return limpio[0].upper() + limpio[1:].lower()


def _asignar_ap_por_fase(filas: list[dict], tipo_formacion: str) -> None:
    """Asigna AP01..APnn secuenciales dentro de cada fase, agrupando transversales e inglés."""
    if str(tipo_formacion or '').lower().startswith('complement'):
        for f in filas:
            f['actividad_proyecto'] = 'No aplica'
        return

    contador_ap = 0
    ap_por_fase: dict[str, list[tuple[str, str]]] = {}

    # 1. Crear hitos AP a partir de Inducción y competencias técnicas de cada fase.
    vistos_hito: set[tuple[str, str]] = set()
    for f in filas:
        if f.get('es_etapa_practica'):
            continue
        fase = f.get('fase') or 'EJECUCIÓN'
        tipo = f.get('competencia_tipo') or 'tecnica'
        comp = f.get('competencia') or ''
        if tipo != 'tecnica' and 'induccion' not in _clave(comp):
            continue
        clave_hito = (fase, comp)
        if clave_hito in vistos_hito:
            continue
        vistos_hito.add(clave_hito)
        contador_ap += 1
        etiqueta_ap = (
            f'AP{contador_ap:02d}. Contextualizar en la política, filosofía y metodología institucional del SENA.'
            if 'induccion' in _clave(comp)
            else f'AP{contador_ap:02d}. Desarrollar {_nombre_corto_hito(comp)}.'
        )
        ap_por_fase.setdefault(fase, []).append((comp, etiqueta_ap))

    # Asegurar que toda fase presente tenga al menos un AP si solo tuviera transversales.
    for f in filas:
        if f.get('es_etapa_practica'):
            continue
        fase = f.get('fase') or 'EJECUCIÓN'
        if fase not in ap_por_fase:
            contador_ap += 1
            ap_por_fase[fase] = [('', f'AP{contador_ap:02d}. Integrar competencias transversales y básicas de fase {fase.lower()}.')]

    # 2. Asignar cada fila a su AP dentro de la fase.
    for f in filas:
        if f.get('es_etapa_practica'):
            contador_ap += 1
            f['actividad_proyecto'] = f'AP{contador_ap:02d}. Demostrar las competencias adquiridas en etapa productiva.'
            continue
        fase = f.get('fase') or 'EJECUCIÓN'
        comp = f.get('competencia') or ''
        hitos = ap_por_fase[fase]
        match = next((ap for c_hito, ap in hitos if c_hito == comp), None)
        if match:
            f['actividad_proyecto'] = match
        else:
            # Asignar toda transversal/inglés de la fase de forma uniforme sin alternar por RAP.
            idx = sum(ord(ch) for ch in comp) % len(hitos)
            f['actividad_proyecto'] = hitos[idx][1]


def _formatear_rango_meses(fecha_ini: date, fecha_fin: date, inicio_ficha: date) -> str:
    m_ini = (fecha_ini.year - inicio_ficha.year) * 12 + (fecha_ini.month - inicio_ficha.month) + 1
    m_fin = (fecha_fin.year - inicio_ficha.year) * 12 + (fecha_fin.month - inicio_ficha.month) + 1
    m_ini = max(m_ini, 1)
    m_fin = max(m_fin, m_ini)
    etiq_mes = f'Mes {m_ini}' if m_ini == m_fin else f'Mes {m_ini}-{m_fin}'
    cal_ini = f'{_MESES_CORTO[fecha_ini.month - 1]} {fecha_ini.year}'
    cal_fin = f'{_MESES_CORTO[fecha_fin.month - 1]} {fecha_fin.year}'
    rango_cal = cal_ini if cal_ini == cal_fin else f'{cal_ini} - {cal_fin}'
    return f'{etiq_mes} ({rango_cal})'


def _trimestre_de_fecha(fecha_ref: date, bloques_lectivos: list[dict]) -> int:
    for b in bloques_lectivos:
        if b['inicio'] <= fecha_ref <= b['fin']:
            return int(b['numero'])
    if bloques_lectivos and fecha_ref > bloques_lectivos[-1]['fin']:
        return int(bloques_lectivos[-1]['numero'])
    return 1


def asignar_actividades_proyecto_y_tiempos(
    filas: list[dict],
    ficha=None,
    horas_lectivas_totales: float = 0,
    tipo_formacion: str = 'Titulada',
) -> None:
    """Asigna AP secuenciales y calcula Trimestre y Mes real (o relativo) por fila."""
    if not filas:
        return
    _asignar_ap_por_fase(filas, tipo_formacion)
    if not str(tipo_formacion or '').lower().startswith('complement'):
        orden_fase = {'ANÁLISIS': 0, 'PLANEACIÓN': 1, 'EJECUCIÓN': 2, 'EVALUACIÓN': 3, 'No aplica': 4}
        filas.sort(key=lambda f: (
            1 if f.get('es_etapa_practica') else 0,
            orden_fase.get(f.get('fase', ''), 9),
            f.get('actividad_proyecto', ''),
            f.get('competencia', ''),
            f.get('rap_numero', ''),
        ))

    calendario = construir_calendario(ficha) if ficha is not None else {'configurado': False}
    lectivas = [f for f in filas if not f.get('es_etapa_practica')]
    total_horas = sum(int(f.get('horas_directas') or 0) + int(f.get('horas_independientes') or 0) for f in lectivas)
    total_horas = max(total_horas, int(round(horas_lectivas_totales or 0)), 1)

    if calendario.get('configurado') and calendario.get('inicio') and calendario.get('fin_lectiva'):
        inicio = calendario['inicio']
        fin_lectiva = calendario['fin_lectiva']
        dias_lectivos = max((fin_lectiva - inicio).days + 1, 1)
        bloques_lectivos = [b for b in calendario.get('bloques', []) if b.get('etapa') == 'lectiva']
        bloque_prod = next((b for b in calendario.get('bloques', []) if b.get('etapa') == 'productiva'), None)

        acumulado = 0.0
        for f in lectivas:
            horas_f = max(int(f.get('horas_directas') or 0) + int(f.get('horas_independientes') or 0), 1)
            off_ini = min(int(math.floor(acumulado / total_horas * dias_lectivos)), dias_lectivos - 1)
            acumulado += horas_f
            off_fin = max(off_ini, min(int(math.floor(acumulado / total_horas * dias_lectivos)) - 1, dias_lectivos - 1))
            f_ini = inicio + timedelta(days=off_ini)
            f_fin = inicio + timedelta(days=off_fin)
            t_ini = _trimestre_de_fecha(f_ini, bloques_lectivos)
            t_fin = _trimestre_de_fecha(f_fin, bloques_lectivos)
            t_txt = f'Trimestre {t_ini}' if t_ini == t_fin else f'Trimestre {t_ini}-{t_fin}'
            f['trimestre_mes'] = f'{t_txt} · {_formatear_rango_meses(f_ini, f_fin, inicio)}'
            f['trimestre_sugerido'] = f'Trimestre {t_ini}'

        for f in filas:
            if f.get('es_etapa_practica'):
                if bloque_prod:
                    f['trimestre_mes'] = f'Etapa Productiva · {_formatear_rango_meses(bloque_prod["inicio"], bloque_prod["fin"], inicio)}'
                else:
                    f['trimestre_mes'] = 'Etapa Productiva · 6 meses finales'
                f['trimestre_sugerido'] = 'Etapa productiva'
        return

    # Respaldo relativo cuando la ficha aún no tiene fechas configuradas.
    meses_est = max(round(total_horas / 148), 1)
    acumulado = 0.0
    for f in lectivas:
        horas_f = max(int(f.get('horas_directas') or 0) + int(f.get('horas_independientes') or 0), 1)
        m_ini = min(int(math.floor(acumulado / total_horas * meses_est)) + 1, meses_est)
        acumulado += horas_f
        m_fin = max(m_ini, min(int(math.ceil(acumulado / total_horas * meses_est)), meses_est))
        t_ini = (m_ini - 1) // 3 + 1
        t_fin = (m_fin - 1) // 3 + 1
        t_txt = f'Trimestre {t_ini}' if t_ini == t_fin else f'Trimestre {t_ini}-{t_fin}'
        m_txt = f'Mes {m_ini}' if m_ini == m_fin else f'Mes {m_ini}-{m_fin}'
        f['trimestre_mes'] = f'{t_txt} · {m_txt}'
        f['trimestre_sugerido'] = f'Trimestre {t_ini}'

    for f in filas:
        if f.get('es_etapa_practica'):
            m_prod_ini = meses_est + 1
            f['trimestre_mes'] = f'Etapa Productiva · Mes {m_prod_ini}-{m_prod_ini + 5}'
            f['trimestre_sugerido'] = 'Etapa productiva'
