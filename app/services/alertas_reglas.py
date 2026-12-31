from app.helpers import fecha_hoy_colombia
import calendar
from datetime import date, timedelta

from app.services.alertas_contexto import _contexto
from app.services.alertas_notificaciones import _crear_alerta


def _con_fundamento(detalle, clave_principal, *claves_adicionales):
    """Agrega al detalle de la alerta la norma, artículo y página que la sustentan."""
    from app.services.normativa_sena import fundamentos_de
    fundamentos = fundamentos_de(clave_principal, *claves_adicionales)
    detalle = dict(detalle)
    detalle['fundamento'] = fundamentos[0]
    detalle['fundamentos'] = fundamentos
    detalle['reglamento'] = fundamentos[0]['referencia']
    return detalle


def _registros_consolidados(registros, hoy, dias_plazo, fechas_en_revision=None):
    """Registros cuyo plazo para justificar ya venció y no tienen revisión oportuna pendiente.

    Una falta solo cuenta como injustificada cuando el aprendiz ya no puede
    excusarla (Art. 28, par. 3, y Art. 29). Si hay una justificación oportuna
    en revisión del instructor, el debido proceso impide consolidarla mientras
    se decide.
    """
    from app.services.debido_proceso import fecha_limite_justificacion
    en_revision = fechas_en_revision or set()
    return [
        (fecha, estado) for fecha, estado in registros
        if fecha not in en_revision and fecha_limite_justificacion(fecha, dias_plazo) < hoy
    ]


def _consecutivas_injustificadas(aprendiz_id, ficha_id, contexto=None, registros=None):
    """Máximo de faltas seguidas, contadas en sesiones de formación programadas.

    «Días continuos» (Art. 30, num. 1, lit. a) se interpreta como sesiones
    programadas seguidas: un día sin sesión no interrumpe ni suma la racha.
    """
    ctx = _contexto(ficha_id, contexto)
    maximo = actual = 0
    for _fecha, estado in (registros if registros is not None else ctx.registros(aprendiz_id)):
        if estado == 'FALTA':
            actual += 1
            maximo = max(maximo, actual)
        else:
            actual = 0
    return maximo


def _incumplimientos_academicos(aprendiz_id, ficha_id, ahora, contexto=None):
    ctx = _contexto(ficha_id, contexto, ahora)
    tareas = ctx.tareas
    por_tarea = ctx.entregas_de(aprendiz_id)

    incumplidas = []
    for tarea in tareas:
        if (
            tarea.es_grupal
            and aprendiz_id not in ctx.destinatarios_grupales.get(tarea.id, set())
        ):
            continue
        entrega = por_tarea.get(tarea.id)
        prorroga = ctx.prorroga(aprendiz_id, tarea.id)
        limite_efectivo = prorroga.nueva_fecha_limite if prorroga and prorroga.nueva_fecha_limite else tarea.fecha_limite
        vencida = limite_efectivo and limite_efectivo < ahora
        rechazada = entrega and entrega.estado_revision == 'rechazada'
        tarde = entrega and entrega.fecha_entrega and limite_efectivo and entrega.fecha_entrega > limite_efectivo
        if rechazada or (vencida and (not entrega or tarde)):
            incumplidas.append(tarea)
    return incumplidas


def _porcentaje_asistencia(aprendiz_id, ficha_id, contexto=None):
    ctx = _contexto(ficha_id, contexto)
    total = ctx.total_sesiones
    if total == 0:
        return 100.0
    faltas = sum(1 for _fecha, estado in ctx.registros(aprendiz_id) if estado == 'FALTA')
    return round((total - faltas) / total * 100, 1)


def _fase_ficha(ficha, hoy=None):
    hoy = hoy or fecha_hoy_colombia()
    cronograma = _obtener_cronograma(ficha, hoy)
    return cronograma.get('fase', 'lectiva') if cronograma.get('configurado') else 'lectiva'


def _obtener_cronograma(ficha, hoy=None):
    hoy = hoy or fecha_hoy_colombia()
    inicio = ficha.fecha_inicio
    fin = ficha.fecha_fin
    if not inicio or not fin or fin < inicio:
        return {'configurado': False, 'fase': 'sin_fechas'}
    meses_productiva = max(int(ficha.duracion_productiva_meses or 6), 1)
    total = fin.year * 12 + fin.month - 1 - meses_productiva
    ano, mes0 = divmod(total, 12)
    mes = mes0 + 1
    dia_min = min(fin.day, calendar.monthrange(ano, mes)[1]) if hasattr(calendar, 'monthrange') else fin.day
    inicio_productiva = date(ano, mes, dia_min)
    if hoy < inicio:
        fase = 'por_iniciar'
    elif hoy < inicio_productiva:
        fase = 'lectiva'
    elif hoy <= fin:
        fase = 'productiva'
    else:
        fase = 'finalizada'
    return {'configurado': True, 'fase': fase, 'inicio_productiva': inicio_productiva, 'fin': fin}


def _evaluar_aprendiz(ficha, aprendiz, config, contexto, ahora, hoy, dias_plazo):
    """Evalúa las reglas del reglamento para un aprendiz y actualiza sus alertas."""
    en_revision = (
        contexto.en_revision_oportuna_de(aprendiz.id)
        if hasattr(contexto, 'en_revision_oportuna_de') else set()
    )
    consolidados = _registros_consolidados(
        contexto.registros(aprendiz.id), hoy, dias_plazo, fechas_en_revision=en_revision,
    )
    consecutivas = _consecutivas_injustificadas(
        aprendiz.id, ficha.id, contexto, registros=consolidados
    )
    acumuladas = sum(1 for _fecha, estado in consolidados if estado == 'FALTA')
    incumplidas = _incumplimientos_academicos(aprendiz.id, ficha.id, ahora, contexto)
    pct_asistencia = _porcentaje_asistencia(aprendiz.id, ficha.id, contexto)
    reglas = []

    # ── R1: 3 sesiones consecutivas injustificadas → COMITÉ (Acuerdo 009, Art. 30 num. 1 lit. a) ──
    umbral_consec = config.umbral_fallas_consecutivas
    if consecutivas >= umbral_consec:
        reglas.append((
            'comite_desercion', 'roja',
            f'Riesgo de deserción: {consecutivas} sesiones seguidas sin justificar',
            f'{aprendiz.nombre}: registra {consecutivas} inasistencias consecutivas sin '
            'justificación. El Acuerdo 009 de 2024, Art. 30, num. 1, lit. a (pág. 30), '
            'lo define como deserción y el Art. 31 ordena reportarlo al comité.',
            _con_fundamento({
                'motivo': 'consecutivas_injustificadas',
                'fallas_consecutivas': consecutivas,
                'umbral': umbral_consec,
            }, 'consecutivas_injustificadas', 'inasistencia_injustificada',
                'procedimiento_desercion_inasistencia'),
        ))
    # ── R3: 5 fallas no continuas en todo el proceso → COMITÉ (Art. 30) ──
    elif acumuladas >= config.umbral_fallas_acumuladas:
        reglas.append((
            'comite_desercion', 'roja',
            f'Riesgo de deserción: {acumuladas} faltas injustificadas en el proceso',
            f'{aprendiz.nombre}: registra {acumuladas} inasistencias injustificadas '
            'durante el proceso. El Acuerdo 009 de 2024, Art. 30, num. 1, lit. a '
            '(pág. 30), define como deserción acumular cinco días no continuos.',
            _con_fundamento(
                {'fallas_acumuladas': acumuladas, 'motivo': 'acumuladas_proceso',
                 'umbral': config.umbral_fallas_acumuladas},
                'acumuladas_proceso', 'inasistencia_injustificada',
                'procedimiento_desercion_inasistencia',
            ),
        ))
    # ── R5: % asistencia < umbral preventivo del panel (sin respaldo normativo) ──
    if pct_asistencia < config.porcentaje_minimo_asistencia:
        reglas.append((
            'asistencia', 'amarilla',
            f'Asistencia baja: {pct_asistencia}%',
            f'{aprendiz.nombre}: tu asistencia es del {pct_asistencia}%. '
            'Es un umbral preventivo configurado en el panel: el Acuerdo 009 de 2024 '
            'no fija un porcentaje mínimo. Para remitir a comité verifique las causales '
            'del Art. 30, num. 1, lit. a (pág. 30).',
            _con_fundamento({
                'motivo': 'porcentaje_asistencia',
                'pct_asistencia': pct_asistencia,
                'umbral': config.porcentaje_minimo_asistencia,
            }, 'porcentaje_asistencia', 'consecutivas_injustificadas'),
        ))

    # ── R4/R6: Tareas incumplidas → plan de mejoramiento / comité ──
    if len(incumplidas) >= config.umbral_tareas_incumplidas:
        reglas.append((
            'academica', 'roja',
            'Incumplimiento académico requiere plan de mejoramiento',
            f'{aprendiz.nombre}: hay {len(incumplidas)} actividades vencidas, tardías '
            'o rechazadas. Según el Acuerdo 009 de 2024, Art. 46, num. 1 (págs. 37-38), '
            'proceden llamados de atención y plan de mejoramiento; si no se cumple, '
            'el caso va a comité (parágrafo 4).',
            _con_fundamento({
                'tareas_incumplidas': len(incumplidas),
                'tareas': [t.id for t in incumplidas],
                'requiere_plan': True,
            }, 'tareas_incumplidas'),
        ))

    # ── R7: llamados de atención del observador → SEGUIMIENTO integral ──
    if config.umbral_notas_negativas > 0:
        desde = hoy - timedelta(days=config.periodo_dias_notas)
        llamados = sum(
            1 for fecha in contexto.notas_negativas_de(aprendiz.id) if fecha >= desde
        )
        if llamados >= config.umbral_notas_negativas:
            reglas.append((
                'observador', 'amarilla',
                f'Formación integral: {llamados} llamados de atención en la bitácora',
                f'{aprendiz.nombre}: el observador registra {llamados} llamados de '
                f'atención en los últimos {config.periodo_dias_notas} días. '
                'Revisa la bitácora y acuerda un plan de mejoramiento antes de que el '
                'caso escale a comité.',
                _con_fundamento({
                    'motivo': 'notas_observador',
                    'notas_negativas': llamados,
                    'umbral': config.umbral_notas_negativas,
                    'periodo_dias': config.periodo_dias_notas,
                    'requiere_plan': True,
                }, 'notas_observador'),
            ))

    tipos_activos = set()
    for tipo, nivel, titulo, mensaje, detalle in reglas:
        tipos_activos.add(tipo)
        _crear_alerta(ficha, aprendiz, tipo, nivel, titulo, mensaje, detalle, ahora,
                      contexto=contexto)

    activas = [a for a in contexto.alertas_de(aprendiz.id) if a.estado == 'activa']
    for alerta in activas:
        if getattr(alerta, 'origen_manual', False) or getattr(alerta, 'reabierta_en', None) is not None:
            continue
        if alerta.tipo in (
            'asistencia', 'academica', 'comite_desercion', 'observador'
        ) and alerta.tipo not in tipos_activos:
            alerta.estado = 'resuelta'
            alerta.fecha_resuelta = ahora
    return reglas
