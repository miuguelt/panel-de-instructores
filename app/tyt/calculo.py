"""Pure progress calculation; result identity and thresholds never use rounded values."""

from datetime import timedelta
from functools import lru_cache
import unicodedata

from app.helpers import fecha_hoy_colombia

PORCENTAJE_META_OFICIAL_TYT = 75
PORCENTAJE_ALERTA_PREVENTIVA_TYT = 70


def _hoy_colombia(valor=None):
    return fecha_hoy_colombia(valor)


def _meta_porcentaje(total, porcentaje):
    return (total * porcentaje + 99) // 100


def _tiempo(inicio, fin, hoy):
    if not inicio or not fin or fin < inicio:
        return {'porcentaje': None, 'fecha_hito': None, 'dias_faltantes': None,
                'alcanzado': False, 'fecha_hito_70': None, 'dias_faltantes_70': None,
                'alcanzado_70': False}
    total = (fin - inicio).days + 1
    transcurridos = max(0, min((hoy - inicio).days + 1, total))
    meta = _meta_porcentaje(total, PORCENTAJE_META_OFICIAL_TYT)
    meta_70 = _meta_porcentaje(total, PORCENTAJE_ALERTA_PREVENTIVA_TYT)
    fecha = inicio + timedelta(days=meta - 1)
    fecha_70 = inicio + timedelta(days=meta_70 - 1)
    return {'porcentaje': round(transcurridos / total * 100, 1),
            'fecha_hito': fecha, 'dias_faltantes': max(0, (fecha - hoy).days),
            'alcanzado': transcurridos >= meta,
            'fecha_hito_70': fecha_70, 'dias_faltantes_70': max(0, (fecha_70 - hoy).days),
            'alcanzado_70': transcurridos >= meta_70}


def _texto(valor):
    return _normalizar_texto(str(valor or ''))


@lru_cache(maxsize=4096)
def _normalizar_texto(texto):
    texto = unicodedata.normalize('NFKD', texto)
    return ' '.join(''.join(c for c in texto if not unicodedata.combining(c)).upper().split())


def _individual(aprendiz, resultados, total, meta, meta_preventiva):
    estados = list(resultados.values())
    aprobados = sum(e in ('APROBADO', 'A') for e in estados)
    evaluados = sum(e in ('APROBADO', 'A', 'AUN NO APROBADO', 'NO APROBADO', 'NA')
                    for e in estados)
    cumple_aprobacion = bool(total and aprobados >= meta)
    cumple_preventiva_70 = bool(total and aprobados >= meta_preventiva)
    return {**aprendiz, 'total': total, 'meta': meta,
            'meta_preventiva': meta_preventiva,
            'aprobados': aprobados, 'evaluados': evaluados,
            'sin_registro': total - len(estados),
            'porcentaje_aprobados': round(aprobados / total * 100, 1) if total else None,
            'porcentaje_evaluados': round(evaluados / total * 100, 1) if total else None,
            'faltan_aprobar': max(0, meta - aprobados) if total else None,
            'faltan_evaluar': max(0, meta - evaluados) if total else None,
            'cumple_aprobacion': cumple_aprobacion,
            'cumple_evaluacion': bool(total and evaluados >= meta),
            'cumple_preventiva_70': cumple_preventiva_70,
            'en_alerta_temprana_tyt': bool(cumple_preventiva_70 and not cumple_aprobacion)}


def calcular_seguimiento(aprendices, juicios, inicio_lectiva, fin_lectiva, hoy=None):
    """Use the shared report catalog, including missing results as pending.

    Dates cover induction through the last teaching day, excluding practice.
    Official eligibility is 75% (Decreto 1075/2015); 70% is kept as early warning.
    """
    por_aprendiz = {a['id']: {} for a in aprendices}
    catalogo = set()
    for juicio in juicios:
        identidad = (_texto(juicio['competencia']), _texto(juicio['resultado_aprendizaje']))
        if juicio['aprendiz_id'] not in por_aprendiz or not identidad[1]:
            continue
        catalogo.add(identidad)
        por_aprendiz[juicio['aprendiz_id']][identidad] = _texto(juicio['juicio'])
    total = len(catalogo)
    meta = _meta_porcentaje(total, PORCENTAJE_META_OFICIAL_TYT)
    meta_preventiva = _meta_porcentaje(total, PORCENTAJE_ALERTA_PREVENTIVA_TYT)
    filas = [_individual(a, por_aprendiz[a['id']], total, meta, meta_preventiva) for a in aprendices]
    denominador = total * len(filas)
    promedio = lambda campo: (round(sum(a[campo] for a in filas) / denominador * 100, 1)
                              if denominador else None)
    return {'tiempo': _tiempo(inicio_lectiva, fin_lectiva, _hoy_colombia(hoy)),
            'aprendices': filas, 'total_aprendices': len(filas),
            'total_resultados': total, 'meta_resultados': meta,
            'meta_preventiva_70': meta_preventiva,
            'porcentaje_meta_oficial': PORCENTAJE_META_OFICIAL_TYT,
            'porcentaje_alerta_preventiva': PORCENTAJE_ALERTA_PREVENTIVA_TYT,
            'promedio_aprobados': promedio('aprobados'),
            'promedio_evaluados': promedio('evaluados'),
            'pendientes_evaluacion': sum(not a['cumple_evaluacion'] for a in filas),
            'pendientes_aprobacion': sum(not a['cumple_aprobacion'] for a in filas),
            'en_alerta_temprana_tyt': sum(a['en_alerta_temprana_tyt'] for a in filas),
            'faltan_evaluar': sum(a['faltan_evaluar'] or 0 for a in filas) if total else None,
            'faltan_aprobar': sum(a['faltan_aprobar'] or 0 for a in filas) if total else None}
