"""Causales sugeridas según el historial del aprendiz, en tres niveles.

Motor puro sobre los mismos ``hechos`` de ``causales_comite.evaluar_causales``:

- ``configurada``: supera el umbral del reglamento o de la ficha; queda marcada.
- ``observador``: notas negativas o llamados de atención que apuntan a una causal;
  se ofrece con escenario y texto ya redactados con esas anotaciones.
- ``historial``: señales reales que aún no alcanzan el umbral; se muestran con
  su evidencia para que el instructor decida.

``cronologia_caso`` ordena los hechos en una línea de tiempo para el relato y
el formato.
"""

from app.services.causales_comite import (
    CATALOGO_CAUSALES, UMBRALES_POR_DEFECTO, _causal, evaluar_causales, fecha_texto, lista_fechas,
    madurez_debido_proceso, racha_mas_larga,
)
from app.services.causales_escenarios import (
    calificacion_con_escenarios, fecha_desde_texto, fundamentos_con_escenarios,
)

UMBRALES_EXTRA = {'aseo': 3, 'minimo_senal': 2}

# Categoría del observador -> (causal, escenario sugerido).
CAUSAL_POR_CATEGORIA = {
    'convivencia': ('convivencia', 'agresion_verbal'),
    'seguridad': ('seguridad_ambiente', 'normas_sst'),
    'puntualidad': ('impuntualidad_reiterada', 'llegadas_tarde'),
    'desempeno': ('incumplimiento_evidencias', 'sin_entrega'),
    'compromiso': ('incumplimiento_compromisos', 'acta_compromiso'),
    'trabajo_equipo': ('conducta_reiterada', 'irrespeto'),
    'comunicacion': ('conducta_reiterada', 'irrespeto'),
    'otra': ('conducta_reiterada', 'interrupciones'),
}
CAUSAL_POR_LLAMADO = {'disciplinario': ('conducta_reiterada', 'interrupciones'),
                      'academico': ('incumplimiento_evidencias', 'sin_entrega')}

SOLO_PRODUCTIVA = {'productiva_no_culminada', 'productiva_sin_seguimiento', 'productiva_abandonada',
                   'raps_no_aprobados'}
SOLO_LECTIVA = {'incumplimiento_aseo'}
ORDEN_NIVEL = {'configurada': 0, 'observador': 1, 'historial': 2}

__all__ = ['sugerir_causales', 'aplica_en_fase', 'cronologia_caso', 'CAUSAL_POR_CATEGORIA']


def aplica_en_fase(clave, fase):
    """Oculta causales que no corresponden a la etapa actual de la ficha."""
    if fase in ('productiva', 'finalizada'):
        return clave not in SOLO_LECTIVA
    if fase:
        return clave not in SOLO_PRODUCTIVA
    return True


def _con_nivel(causal, nivel, escenario=None, texto=None):
    causal = dict(causal)
    causal['nivel'] = nivel
    causal['recomendada'] = nivel == 'configurada'
    causal['escenario_sugerido'] = escenario
    causal['texto_sugerido'] = texto or ''
    if escenario:
        causal['calificacion_sugerida'] = calificacion_con_escenarios(causal['clave'], [escenario])
        causal['fundamentos'] = fundamentos_con_escenarios(causal['clave'], [escenario])
    return causal


def _configuradas_extra(hechos, umbrales, llamados, planes):
    """Reglas nuevas que el motor base no evalúa: aseo y retiro voluntario sin formalizar."""
    causales = []
    aseo = list(hechos.get('aseo_incumplidos') or [])
    if len(aseo) >= umbrales['aseo']:
        causales.append(_causal('incumplimiento_aseo', {'turnos': len(aseo), 'fechas': [fecha_texto(f) for f in aseo]},
                                f'{len(aseo)} turnos de aseo sin cumplir ({lista_fechas(aseo)}).', llamados, planes))
    retiro = hechos.get('retiro_solicitado')
    if retiro:
        faltas = [f for f, estado in hechos.get('registros') or [] if estado == 'FALTA' and f >= retiro]
        if faltas:
            causales.append(_causal(
                'retiro_no_formalizado', {'fecha_solicitud': fecha_texto(retiro), 'fechas': [fecha_texto(f) for f in faltas]},
                f'Solicitó retiro voluntario el {fecha_texto(retiro)} sin formalizarlo y registra {len(faltas)} '
                f'inasistencias desde entonces.', llamados, planes))
    return causales


def _historial(hechos, umbrales, presentes, llamados, planes):
    """Señales por debajo del umbral, con la proporción alcanzada."""
    minimo = umbrales['minimo_senal']
    candidatos = []
    registros = list(hechos.get('registros') or [])
    racha = racha_mas_larga(registros)
    faltas = [f for f, estado in registros if estado == 'FALTA']
    if minimo <= len(racha) < umbrales['consecutivas']:
        candidatos.append(('desercion_consecutivas', {'faltas_seguidas': len(racha), 'fechas': [fecha_texto(f) for f in racha]},
                           f'{len(racha)} de {umbrales["consecutivas"]} sesiones seguidas sin asistir '
                           f'({lista_fechas(racha)}); aún no alcanza el umbral.', None))
    if minimo <= len(faltas) < umbrales['acumuladas'] and len(faltas) > len(racha):
        candidatos.append(('desercion_acumuladas', {'faltas_acumuladas': len(faltas), 'fechas': [fecha_texto(f) for f in faltas]},
                           f'{len(faltas)} de {umbrales["acumuladas"]} inasistencias acumuladas; aún no alcanza el '
                           'umbral.', None))
    tareas = list(hechos.get('tareas_incumplidas') or [])
    if 1 <= len(tareas) < umbrales['tareas']:
        motivos = [t.get('motivo') or 'sin entrega' for t in tareas]
        escenario = ('rechazadas' if 'evidencia rechazada' in motivos
                     else 'entregas_tardias' if 'entrega fuera de plazo' in motivos else 'sin_entrega')
        candidatos.append(('incumplimiento_evidencias',
                           {'tareas_incumplidas': len(tareas), 'detalle': [f"{t['titulo']} ({m})" for t, m in zip(tareas, motivos)]},
                           f'{len(tareas)} de {umbrales["tareas"]} evidencias incumplidas; aún no alcanza el umbral.',
                           escenario))
    tardanzas = list(hechos.get('tardanzas') or [])
    if umbrales['tardanzas'] and minimo <= len(tardanzas) < umbrales['tardanzas']:
        candidatos.append(('impuntualidad_reiterada', {'tardanzas': len(tardanzas), 'fechas': [fecha_texto(f) for f in tardanzas]},
                           f'{len(tardanzas)} llegadas tarde ({lista_fechas(tardanzas)}); aún no alcanza el umbral.',
                           'llegadas_tarde'))
    aseo = list(hechos.get('aseo_incumplidos') or [])
    if 1 <= len(aseo) < umbrales['aseo']:
        candidatos.append(('incumplimiento_aseo', {'turnos': len(aseo), 'fechas': [fecha_texto(f) for f in aseo]},
                           f'{len(aseo)} turno{"s" if len(aseo) > 1 else ""} de aseo sin cumplir; aún no alcanza '
                           'el umbral.', 'turnos'))
    if hechos.get('retiro_solicitado') and 'retiro_no_formalizado' not in presentes:
        fecha = fecha_texto(hechos['retiro_solicitado'])
        candidatos.append(('retiro_no_formalizado', {'fecha_solicitud': fecha},
                           f'Solicitó retiro voluntario el {fecha} y la novedad sigue sin resolverse.',
                           'retiro_solicitado'))
    return [_con_nivel(_causal(clave, evidencia, resumen, llamados, planes), 'historial', escenario)
            for clave, evidencia, resumen, escenario in candidatos if clave not in presentes]


def _manual_prellenada(clave, escenario, lineas, llamados, planes, nivel_fuente):
    base = CATALOGO_CAUSALES[clave]
    texto = f'{nivel_fuente}: ' + '; '.join(lineas) + '.'
    return _con_nivel({
        'clave': clave, 'origen': 'auto' if base['automatica'] else 'manual', 'titulo': base['titulo'],
        'tipo_falta': base['tipo_falta'], 'calificacion_sugerida': base['calificacion'],
        'fundamentos': list(base['fundamentos']), 'evidencia': {'detalle': lineas}, 'resumen': texto,
        'madurez': madurez_debido_proceso(base['tipo_falta'], base['requiere_medidas'], llamados, planes),
    }, 'observador', escenario, texto)


def _observador(hechos, presentes, llamados, planes):
    por_causal = {}
    for nota in hechos.get('notas_negativas') or []:
        clave, escenario = CAUSAL_POR_CATEGORIA.get(nota.get('categoria_clave') or 'otra', CAUSAL_POR_CATEGORIA['otra'])
        por_causal.setdefault((clave, escenario), []).append(
            f"{fecha_texto(nota.get('fecha'))}, {nota.get('descripcion') or ''}".strip(', '))
    sugeridas = [
        _manual_prellenada(clave, escenario, lineas, llamados, planes, 'Registros del observador')
        for (clave, escenario), lineas in por_causal.items() if clave not in presentes
    ]
    vistas = presentes | {c['clave'] for c in sugeridas}
    por_llamado = {}
    for llamado in llamados:
        clave, escenario = CAUSAL_POR_LLAMADO.get(llamado.get('tipo'), CAUSAL_POR_LLAMADO['disciplinario'])
        por_llamado.setdefault((clave, escenario), []).append(
            f"llamado n.º {llamado.get('numero')} del {fecha_texto(llamado.get('fecha'))}: "
            f"{llamado.get('descripcion') or ''}".strip(': '))
    sugeridas += [
        _manual_prellenada(clave, escenario, lineas, llamados, planes, 'Llamados de atención previos')
        for (clave, escenario), lineas in por_llamado.items() if clave not in vistas
    ]
    return sugeridas


def sugerir_causales(hechos, umbrales=None):
    """Causales del aprendiz en orden: configuradas, del observador e historial."""
    umbrales = {**UMBRALES_POR_DEFECTO, **UMBRALES_EXTRA, **(umbrales or {})}
    llamados = list(hechos.get('llamados') or [])
    planes = list(hechos.get('planes') or [])
    configuradas = evaluar_causales(hechos, umbrales) + _configuradas_extra(hechos, umbrales, llamados, planes)
    resultado = [_con_nivel(c, 'configurada') for c in configuradas]
    presentes = {c['clave'] for c in resultado}
    resultado += _observador(hechos, presentes, llamados, planes)
    presentes = {c['clave'] for c in resultado}
    resultado += _historial(hechos, umbrales, presentes, llamados, planes)
    fase = hechos.get('fase')
    resultado = [c for c in resultado if aplica_en_fase(c['clave'], fase)]
    for causal in resultado:
        if causal['nivel'] == 'observador' and len(causal['evidencia']['detalle']) >= umbrales['minimo_senal']:
            causal['recomendada'] = True
    return sorted(resultado, key=lambda c: (ORDEN_NIVEL[c['nivel']], -len(_evidencias(c))))


def _evidencias(causal):
    evidencia = causal.get('evidencia') or {}
    return evidencia.get('fechas') or evidencia.get('detalle') or []


def cronologia_caso(hechos, maximo=None):
    """[(fecha, texto)] ordenados: inasistencias, retardos, evidencias, medidas y observador."""
    eventos = []
    for fecha, estado in hechos.get('registros') or []:
        if estado == 'FALTA':
            eventos.append((fecha, 'Inasistencia sin justificación dentro del plazo.'))
    for fecha in hechos.get('tardanzas') or []:
        eventos.append((fecha, 'Llegada tarde a la sesión.'))
    for tarea in hechos.get('tareas_incumplidas') or []:
        if tarea.get('fecha_limite'):
            eventos.append((tarea['fecha_limite'], f"Venció la evidencia «{tarea['titulo']}» ({tarea.get('motivo') or 'sin entrega'})."))
    for llamado in hechos.get('llamados') or []:
        tipo = 'académico' if llamado.get('tipo') == 'academico' else 'disciplinario'
        eventos.append((llamado['fecha'], f"Llamado de atención {tipo} n.º {llamado.get('numero')}."))
    for plan in hechos.get('planes') or []:
        if plan.get('fecha_creacion'):
            eventos.append((plan['fecha_creacion'], 'Se concertó un plan de mejoramiento.'))
        if plan.get('estado') == 'vencido' and plan.get('fecha_limite'):
            eventos.append((plan['fecha_limite'], 'Venció el plan de mejoramiento sin cumplirse.'))
    for nota in hechos.get('notas_negativas') or []:
        eventos.append((nota['fecha'], f"Observador: {nota.get('descripcion') or ''}".strip()))
    for fecha in hechos.get('aseo_incumplidos') or []:
        eventos.append((fecha, 'Turno de aseo sin cumplir.'))
    if hechos.get('retiro_solicitado'):
        eventos.append((hechos['retiro_solicitado'], 'Solicitó retiro voluntario.'))
    eventos = [(fecha_desde_texto(fecha), texto) for fecha, texto in eventos]
    eventos = sorted((par for par in eventos if par[0]), key=lambda par: par[0])
    return eventos[-maximo:] if maximo else eventos
