"""Causales para remitir un aprendiz al comité de evaluación y seguimiento.

Motor puro: recibe los hechos ya consultados de un aprendiz (fechas, conteos,
medidas previas) y devuelve las causales que se configuran según el Acuerdo 009
de 2024, con su fundamento normativo, la evidencia y la madurez del debido
proceso. No consulta la base de datos; ``causales_comite_datos`` arma los hechos.

Reglas del reglamento que se aplican aquí:
- Deserción (Art. 30, num. 1, 2 y 3; Art. 31): se remite directamente al comité.
- Faltas académicas y disciplinarias por incumplimiento (Art. 46): antes de ir a
  comité se agotan dos llamados de atención escritos y un plan de mejoramiento;
  el plan incumplido es el que lleva el caso a comité (Art. 46, par. 4).
- Faltas graves o gravísimas por prohibiciones (Art. 9, Art. 42, Art. 47, num. 2):
  pueden remitirse sin agotar medidas formativas, con su calificación provisional.
"""

from app.services.causales_comite_catalogo import (
    CATALOGO_CAUSALES,
    MEDIDAS_REQUERIDAS,
    ORDEN_CALIFICACION,
    UMBRALES_POR_DEFECTO,
)

__all__ = [
    'CATALOGO_CAUSALES', 'MEDIDAS_REQUERIDAS', 'ORDEN_CALIFICACION', 'UMBRALES_POR_DEFECTO',
    'fecha_texto', 'lista_fechas', 'racha_mas_larga', 'madurez_debido_proceso',
    'evaluar_causales', 'causal_manual', 'catalogo_manual', 'tipo_falta_combinado',
    'calificacion_sugerida', 'fundamentos_unicos', 'resumen_riesgo',
]


def fecha_texto(valor):
    """Fecha en formato dd/mm/aaaa; acepta date, datetime o texto ya formateado."""
    if valor is None:
        return ''
    if isinstance(valor, str):
        return valor
    return valor.strftime('%d/%m/%Y')


def lista_fechas(fechas, maximo=12):
    """Fechas legibles separadas por comas, recortadas con el total cuando son muchas."""
    textos = [fecha_texto(f) for f in fechas]
    if len(textos) <= maximo:
        return ', '.join(textos)
    return f"{', '.join(textos[:maximo])} y {len(textos) - maximo} más"


def racha_mas_larga(registros):
    """Fechas de la racha más larga de faltas seguidas en sesiones programadas.

    ``registros`` es una lista cronológica de (fecha, estado). Un registro
    distinto de FALTA corta la racha (Art. 30, num. 1, lit. a).
    """
    mejor, actual = [], []
    for fecha, estado in registros:
        if estado == 'FALTA':
            actual.append(fecha)
            if len(actual) > len(mejor):
                mejor = list(actual)
        else:
            actual = []
    return mejor


def madurez_debido_proceso(tipo_falta, requiere_medidas, llamados, planes):
    """Estado de las medidas formativas previas exigidas por el Art. 46.

    ``llamados``: lista de dicts con ``tipo`` (academico/disciplinario).
    ``planes``: lista de dicts con ``estado``.
    Devuelve {'estado', 'faltantes', 'mensaje'} donde estado es
    ``no_aplica`` (remisión directa), ``completo`` o ``incompleto``.
    """
    if not requiere_medidas or tipo_falta not in MEDIDAS_REQUERIDAS:
        return {
            'estado': 'no_aplica',
            'faltantes': [],
            'mensaje': (
                'Procede la remisión directa al comité: la causal no exige agotar llamados de '
                'atención ni plan de mejoramiento.'
            ),
        }
    regla = MEDIDAS_REQUERIDAS[tipo_falta]
    hechos = sum(1 for llamado in llamados if llamado.get('tipo') == regla['tipo_llamado'])
    incumplidos = sum(
        1 for plan in planes
        if plan.get('estado') == 'vencido'
        and (plan.get('tipo') is None or plan.get('tipo') == regla['tipo_llamado'])
    )
    faltantes = []
    if hechos < regla['llamados']:
        faltan = regla['llamados'] - hechos
        etiqueta = 'académico' if regla['tipo_llamado'] == 'academico' else 'disciplinario'
        faltantes.append(
            f'{faltan} llamado{"s" if faltan > 1 else ""} de atención {etiqueta} por escrito'
        )
    if not incumplidos:
        faltantes.append('un plan de mejoramiento vencido sin cumplir')
    if faltantes:
        return {
            'estado': 'incompleto',
            'faltantes': faltantes,
            'mensaje': (
                'Remisión prematura según el Art. 46: antes de citar al comité falta '
                + ' y '.join(faltantes)
                + '. Si la remite de todas formas, justifique en el relato por qué no se '
                'agotaron las medidas formativas.'
            ),
        }
    return {
        'estado': 'completo',
        'faltantes': [],
        'mensaje': (
            'Se agotaron las medidas formativas: dos llamados de atención escritos y un plan de '
            'mejoramiento incumplido (Art. 46, par. 4).'
        ),
    }


def _causal(clave, evidencia, resumen, llamados, planes):
    base = CATALOGO_CAUSALES[clave]
    return {
        'clave': clave,
        'origen': 'auto',
        'titulo': base['titulo'],
        'tipo_falta': base['tipo_falta'],
        'calificacion_sugerida': base['calificacion'],
        'fundamentos': list(base['fundamentos']),
        'evidencia': evidencia,
        'resumen': resumen,
        'madurez': madurez_debido_proceso(base['tipo_falta'], base['requiere_medidas'], llamados, planes),
    }


def evaluar_causales(hechos, umbrales=None):
    """Causales que se configuran para un aprendiz con los hechos registrados.

    ``hechos`` (todas las claves son opcionales):
    - registros: [(fecha, estado)] consolidados (plazo de justificación vencido).
    - tardanzas: [fecha]
    - tareas_incumplidas: [{'titulo', 'fecha_limite', 'motivo'}]
    - llamados: [{'tipo', 'numero', 'fecha', 'descripcion'}] vigentes.
    - planes: [{'fecha_creacion', 'fecha_limite', 'estado', 'actividades'}] vigentes.
    - notas_negativas: [{'fecha', 'categoria', 'descripcion'}] del periodo.
    - productiva: {'motivo'} si el reglamento manda remitir por etapa productiva.
    - productiva_sin_seguimiento: {'dias', 'momentos_faltantes'}.
    - reintegro: {'motivo', 'nivel'}.
    - raps_pendientes: int; fase: 'lectiva' | 'productiva' | 'finalizada' | ...
    """
    umbrales = {**UMBRALES_POR_DEFECTO, **(umbrales or {})}
    llamados = list(hechos.get('llamados') or [])
    planes = list(hechos.get('planes') or [])
    causales = []

    registros = list(hechos.get('registros') or [])
    faltas = [fecha for fecha, estado in registros if estado == 'FALTA']
    racha = racha_mas_larga(registros)
    if len(racha) >= umbrales['consecutivas']:
        causales.append(_causal(
            'desercion_consecutivas',
            {'faltas_seguidas': len(racha), 'fechas': [fecha_texto(f) for f in racha],
             'umbral': umbrales['consecutivas']},
            f'{len(racha)} sesiones seguidas sin asistir y sin justificación dentro del plazo '
            f'({lista_fechas(racha)}).',
            llamados, planes,
        ))
    if len(faltas) >= umbrales['acumuladas'] and len(faltas) > len(racha):
        causales.append(_causal(
            'desercion_acumuladas',
            {'faltas_acumuladas': len(faltas), 'fechas': [fecha_texto(f) for f in faltas],
             'umbral': umbrales['acumuladas']},
            f'{len(faltas)} inasistencias injustificadas acumuladas en el proceso '
            f'({lista_fechas(faltas)}).',
            llamados, planes,
        ))

    tareas = list(hechos.get('tareas_incumplidas') or [])
    if len(tareas) >= umbrales['tareas']:
        detalle = [
            f"{t['titulo']} ({t.get('motivo') or 'sin entrega'}"
            + (f", vencía el {fecha_texto(t['fecha_limite'])}" if t.get('fecha_limite') else '')
            + ')'
            for t in tareas
        ]
        causales.append(_causal(
            'incumplimiento_evidencias',
            {'tareas_incumplidas': len(tareas), 'detalle': detalle, 'umbral': umbrales['tareas']},
            f'{len(tareas)} actividades o evidencias de aprendizaje incumplidas.',
            llamados, planes,
        ))

    vencidos = [plan for plan in planes if plan.get('estado') == 'vencido']
    if vencidos:
        detalle = [
            f"Plan del {fecha_texto(p.get('fecha_creacion'))} con límite "
            f"{fecha_texto(p.get('fecha_limite')) or 'sin fecha'}: {p.get('actividades') or ''}".strip()
            for p in vencidos
        ]
        causales.append(_causal(
            'plan_incumplido',
            {'planes_vencidos': len(vencidos), 'detalle': detalle},
            f'{len(vencidos)} plan{"es" if len(vencidos) > 1 else ""} de mejoramiento vencido'
            f'{"s" if len(vencidos) > 1 else ""} sin cumplir.',
            llamados, planes,
        ))

    pendientes = int(hechos.get('raps_pendientes') or 0)
    if pendientes and hechos.get('fase') in ('productiva', 'finalizada'):
        causales.append(_causal(
            'raps_no_aprobados',
            {'resultados_pendientes': pendientes},
            f'{pendientes} resultado{"s" if pendientes > 1 else ""} de aprendizaje sin juicio '
            'aprobado al terminar la etapa lectiva.',
            llamados, planes,
        ))

    notas = list(hechos.get('notas_negativas') or [])
    if umbrales['notas'] and len(notas) >= umbrales['notas']:
        detalle = [f"{fecha_texto(n.get('fecha'))}: {n.get('descripcion') or ''}".strip() for n in notas]
        causales.append(_causal(
            'conducta_reiterada',
            {'anotaciones': len(notas), 'detalle': detalle, 'umbral': umbrales['notas']},
            f'{len(notas)} anotaciones negativas en el observador del aprendiz.',
            llamados, planes,
        ))

    tardanzas = list(hechos.get('tardanzas') or [])
    if umbrales['tardanzas'] and len(tardanzas) >= umbrales['tardanzas']:
        causales.append(_causal(
            'impuntualidad_reiterada',
            {'tardanzas': len(tardanzas), 'fechas': [fecha_texto(f) for f in tardanzas],
             'umbral': umbrales['tardanzas']},
            f'{len(tardanzas)} llegadas tarde registradas ({lista_fechas(tardanzas)}).',
            llamados, planes,
        ))

    productiva = hechos.get('productiva')
    if productiva:
        causales.append(_causal(
            'productiva_no_culminada', {'motivo': productiva.get('motivo', '')},
            productiva.get('motivo', ''), llamados, planes,
        ))
    sin_seguimiento = hechos.get('productiva_sin_seguimiento')
    if sin_seguimiento and not productiva:
        faltantes = sin_seguimiento.get('momentos_faltantes') or []
        causales.append(_causal(
            'productiva_sin_seguimiento',
            {'dias_en_productiva': sin_seguimiento.get('dias'), 'momentos_faltantes': faltantes},
            f"{sin_seguimiento.get('dias')} días en etapa productiva sin "
            f"{', '.join(faltantes) or 'registros de seguimiento'}.",
            llamados, planes,
        ))
    reintegro = hechos.get('reintegro')
    if reintegro and reintegro.get('nivel') == 'roja':
        causales.append(_causal(
            'reintegro_no_gestionado', {'motivo': reintegro.get('motivo', '')},
            reintegro.get('motivo', ''), llamados, planes,
        ))
    return causales


def causal_manual(clave, descripcion):
    """Causal registrada por el instructor; la descripción de los hechos es obligatoria."""
    if clave not in CATALOGO_CAUSALES:
        raise ValueError('La causal seleccionada no existe en el catálogo del reglamento.')
    descripcion = (descripcion or '').strip()
    if len(descripcion) < 20:
        raise ValueError('Describa los hechos de la causal con al menos 20 caracteres.')
    base = CATALOGO_CAUSALES[clave]
    return {
        'clave': clave,
        'origen': 'manual',
        'titulo': base['titulo'],
        'tipo_falta': base['tipo_falta'],
        'calificacion_sugerida': base['calificacion'],
        'fundamentos': list(base['fundamentos']),
        'evidencia': {},
        'resumen': descripcion,
        'madurez': madurez_debido_proceso(base['tipo_falta'], base['requiere_medidas'], [], []),
    }


def catalogo_manual():
    """Causales que el instructor puede agregar, en orden de presentación."""
    return [
        {'clave': clave, 'titulo': base['titulo'], 'tipo_falta': base['tipo_falta'],
         'calificacion': base['calificacion']}
        for clave, base in CATALOGO_CAUSALES.items() if not base['automatica']
    ]


def tipo_falta_combinado(causales):
    """Tipo de falta del informe (Art. 51, num. 2, lit. d) a partir de las causales."""
    tipos = {c['tipo_falta'] for c in causales}
    if not tipos:
        return 'academica'
    disciplinaria = 'disciplinaria' in tipos
    if disciplinaria and tipos - {'disciplinaria'}:
        return 'academica_disciplinaria'
    if disciplinaria:
        return 'disciplinaria'
    return 'desercion' if 'desercion' in tipos else 'academica'


def calificacion_sugerida(causales):
    """Calificación provisional más alta entre las causales (Art. 42; Art. 51, lit. e)."""
    nivel = 0
    for causal in causales:
        valor = causal.get('calificacion_sugerida', 'leve')
        nivel = max(nivel, ORDEN_CALIFICACION.index(valor) if valor in ORDEN_CALIFICACION else 0)
    return ORDEN_CALIFICACION[nivel]


def fundamentos_unicos(causales, adicionales=('procedimiento_comite', 'citacion_comite', 'debido_proceso')):
    """Claves de fundamentos sin repetir, en orden de aparición, más las del procedimiento."""
    vistas = []
    for causal in causales:
        for clave in causal.get('fundamentos') or []:
            if clave not in vistas:
                vistas.append(clave)
    for clave in adicionales:
        if clave not in vistas:
            vistas.append(clave)
    return vistas


def resumen_riesgo(causales):
    """Etiqueta corta para el botón y la bandeja: cuántas causales y si hay remisión prematura."""
    if not causales:
        return {'nivel': 'sin_causales', 'texto': 'Sin causales detectadas'}
    prematuras = sum(1 for c in causales if c['madurez']['estado'] == 'incompleto')
    total = len(causales)
    texto = f'{total} causal{"es" if total > 1 else ""} detectada{"s" if total > 1 else ""}'
    if prematuras == total:
        return {'nivel': 'medidas_pendientes', 'texto': f'{texto}; faltan medidas formativas'}
    return {'nivel': 'procede', 'texto': texto}
