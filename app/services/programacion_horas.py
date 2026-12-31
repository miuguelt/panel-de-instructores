"""Motor de cálculo y evaluación normativa de horas para planta y contratistas."""

from __future__ import annotations

from calendar import monthrange
from datetime import date, timedelta
from typing import Any, Iterable

from app.models.instructor import (
    HORAS_CONTRATISTA_DEFECTO_MES,
    HORAS_PLANTA_DIRECTAS_SEMANA,
    HORAS_PLANTA_JORNADA_SEMANA,
    VINCULACION_CONTRATISTA,
    VINCULACION_PLANTA,
    Instructor,
)
from app.models.programacion import HORAS_POR_JORNADA
from app.services.normativa_horas_instructores import (
    explicacion_riesgo_horas,
    norma_corta_para,
    sustento_normativo_horas,
)
from app.services.programacion_base import es_dia_laborable, fechas_de_asignacion, lunes_de

_EPS = 1e-6
_MESES_NOMBRES = (
    'enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio',
    'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre',
)

ESTADO_HORAS_CUMPLE = 'cumple'
ESTADO_HORAS_BAJO = 'bajo_horas'
ESTADO_HORAS_PASADO = 'pasado_horas'
ESTADO_HORAS_EXCESO_CRITICO = 'exceso_critico'
ESTADO_HORAS_SIN_DEFINIR = 'sin_definir'
ESTADO_HORAS_FUERA_VIGENCIA = 'fuera_vigencia'
ESTADO_HORAS_SIN_DIAS = 'sin_dias_habiles'

ESTADOS_EXCESO_HORAS = (ESTADO_HORAS_EXCESO_CRITICO, ESTADO_HORAS_PASADO)
ESTADOS_ALERTA_HORAS = (ESTADO_HORAS_EXCESO_CRITICO, ESTADO_HORAS_PASADO, ESTADO_HORAS_BAJO)

ETIQUETAS_ESTADO_HORAS = {
    ESTADO_HORAS_CUMPLE: 'Al día',
    ESTADO_HORAS_BAJO: 'Bajo de horas',
    ESTADO_HORAS_PASADO: 'Pasado de horas',
    ESTADO_HORAS_EXCESO_CRITICO: 'Exceso crítico',
    ESTADO_HORAS_SIN_DEFINIR: 'Sin definir',
    ESTADO_HORAS_FUERA_VIGENCIA: 'Fuera de vigencia',
    ESTADO_HORAS_SIN_DIAS: 'Sin días hábiles',
}

TONOS_ESTADO_HORAS = {
    ESTADO_HORAS_CUMPLE: 'success',
    ESTADO_HORAS_BAJO: 'warning',
    ESTADO_HORAS_PASADO: 'danger',
    ESTADO_HORAS_EXCESO_CRITICO: 'danger',
    ESTADO_HORAS_SIN_DEFINIR: 'neutral',
    ESTADO_HORAS_FUERA_VIGENCIA: 'neutral',
    ESTADO_HORAS_SIN_DIAS: 'neutral',
}

_PRIORIDAD_ESTADO = {
    ESTADO_HORAS_EXCESO_CRITICO: 0,
    ESTADO_HORAS_PASADO: 1,
    ESTADO_HORAS_BAJO: 2,
    ESTADO_HORAS_CUMPLE: 3,
    ESTADO_HORAS_FUERA_VIGENCIA: 4,
    ESTADO_HORAS_SIN_DIAS: 5,
    ESTADO_HORAS_SIN_DEFINIR: 6,
}


def formatear_horas(valor: float | int | None) -> str:
    """Formatea horas al estándar colombiano (coma decimal sin ceros sobrantes)."""
    if valor is None:
        return '—'
    redondeado = round(float(valor), 2)
    if abs(redondeado - round(redondeado)) < _EPS:
        return f'{int(round(redondeado))} h'
    texto = f'{redondeado:.2f}'.rstrip('0').rstrip('.').replace('.', ',')
    return f'{texto} h'


def _limites_mes(fecha_ref: date) -> tuple[date, date, int]:
    dias_mes = monthrange(fecha_ref.year, fecha_ref.month)[1]
    return fecha_ref.replace(day=1), fecha_ref.replace(day=dias_mes), dias_mes


def horas_de_asignacion(asignacion: Any) -> float:
    """Duración por sesión de una asignación (puntual o estándar por jornada)."""
    puntual = getattr(asignacion, 'horas_sesion', None)
    if puntual is not None and float(puntual) > 0:
        return float(puntual)
    jornada = getattr(asignacion, 'jornada', 'manana')
    return float(HORAS_POR_JORNADA.get(jornada, 6.0))


def horas_en_rango(asignaciones: Iterable[Any], desde: date, hasta: date) -> float:
    """Suma las horas efectivas (incluidos sábados, sin domingos ni festivos) en [desde, hasta]."""
    total = 0.0
    for asignacion in asignaciones:
        fechas = fechas_de_asignacion(asignacion, desde, hasta)
        if fechas:
            total += len(fechas) * horas_de_asignacion(asignacion)
    return round(total, 2)


def rango_consulta_horas(instructores: Iterable[Instructor], desde: date, hasta: date) -> tuple[date, date]:
    """Expande [desde, hasta] para traer semanas completas de planta y meses de contratistas."""
    inicio, fin = desde, hasta
    lista = list(instructores)
    if any(i.tipo_vinculacion == VINCULACION_PLANTA for i in lista):
        inicio = min(inicio, lunes_de(desde))
        fin = max(fin, lunes_de(hasta) + timedelta(days=5))
    if any(i.tipo_vinculacion == VINCULACION_CONTRATISTA for i in lista):
        mes_ini, mes_fin, _ = _limites_mes(desde)
        inicio = min(inicio, mes_ini)
        fin = max(fin, mes_fin)
    return inicio, fin


def _porcentaje_horas(actual: float, referencia: float) -> int | None:
    if referencia <= _EPS:
        return 100 if actual > _EPS else None
    return round(100 * min(actual, referencia) / referencia)


def _texto_diferencia(diferencia: float) -> str:
    signo = '+' if diferencia > 0 else '-'
    return f'{signo}{formatear_horas(abs(diferencia))}'


def _armar_resultado(
    instructor: Instructor,
    *,
    estado: str,
    periodo_clave: str,
    periodo_texto: str,
    horas_programadas: float,
    horas_minimo: float,
    horas_maximo: float,
    diferencia: float,
    mensaje: str,
    nota_vigencia: str | None = None,
    semanas_evaluadas: list[dict[str, Any]] | None = None,
    semanas_con_alerta: list[dict[str, Any]] | None = None,
    fecha_accion: date | None = None,
    etiqueta_semana: str | None = None,
    inicio: date | None = None,
    fin: date | None = None,
) -> dict[str, Any]:
    tipo = instructor.tipo_vinculacion
    referencia = horas_maximo if estado in ESTADOS_EXCESO_HORAS else horas_minimo
    if referencia <= _EPS and horas_maximo > _EPS:
        referencia = horas_maximo
    return {
        'instructor_id': instructor.id,
        'tipo_vinculacion': tipo,
        'vinculacion_etiqueta': instructor.vinculacion_etiqueta,
        'estado': estado,
        'etiqueta': ETIQUETAS_ESTADO_HORAS[estado],
        'tono': TONOS_ESTADO_HORAS[estado],
        'tiene_alerta': estado in ESTADOS_ALERTA_HORAS,
        'es_exceso': estado in ESTADOS_EXCESO_HORAS,
        'es_bajo': estado == ESTADO_HORAS_BAJO,
        'periodo_clave': periodo_clave,
        'periodo_texto': periodo_texto,
        'etiqueta_semana': etiqueta_semana,
        'inicio_iso': inicio.isoformat() if inicio else None,
        'fin_iso': fin.isoformat() if fin else None,
        'horas_programadas': round(horas_programadas, 2),
        'horas_programadas_texto': formatear_horas(horas_programadas),
        'horas_minimo': round(horas_minimo, 2),
        'horas_minimo_texto': formatear_horas(horas_minimo),
        'horas_maximo': round(horas_maximo, 2),
        'horas_maximo_texto': formatear_horas(horas_maximo),
        'horas_referencia': round(referencia, 2),
        'horas_referencia_texto': formatear_horas(referencia),
        'diferencia': round(diferencia, 2),
        'diferencia_texto': _texto_diferencia(diferencia) if abs(diferencia) > _EPS else '0 h',
        'porcentaje': _porcentaje_horas(horas_programadas, referencia),
        'mensaje': mensaje,
        'nota_vigencia': nota_vigencia,
        'semanas_evaluadas': semanas_evaluadas or [],
        'semanas_con_alerta': semanas_con_alerta or [],
        'norma_corta': norma_corta_para(tipo, estado),
        'sustento_normativo': sustento_normativo_horas(tipo, estado),
        'explicacion_riesgo': explicacion_riesgo_horas(tipo, estado),
        'fecha_accion': (fecha_accion or inicio).isoformat() if (fecha_accion or inicio) else None,
    }


def _nota_planta(dias_habiles_lv: int, minimo: float, observacion: str | None) -> str | None:
    partes = []
    if dias_habiles_lv < 5:
        partes.append(
            f'Semana con festivo ({dias_habiles_lv} días hábiles L–V): mínimo prorrateado a {formatear_horas(minimo)}.'
        )
    if observacion:
        partes.append(observacion)
    return ' '.join(partes) if partes else None


def evaluar_semana_planta(
    instructor: Instructor,
    asignaciones: Iterable[Any],
    lunes: date,
    etiqueta_semana: str | None = None,
) -> dict[str, Any]:
    """Evalúa una semana L–S de un funcionario de planta contra 32 h directas / 42,5 h totales."""
    inicio = lunes_de(lunes)
    fin = inicio + timedelta(days=5)
    dias_habiles_lv = sum(1 for d in range(5) if es_dia_laborable(inicio + timedelta(days=d)))
    objetivo = float(instructor.horas_objetivo_efectivas or HORAS_PLANTA_DIRECTAS_SEMANA)
    tope_jornada = HORAS_PLANTA_JORNADA_SEMANA
    maximo = round(min(objetivo, tope_jornada), 2)
    minimo = round(objetivo * (dias_habiles_lv / 5.0), 2) if dias_habiles_lv > 0 else 0.0
    horas = horas_en_rango(asignaciones, inicio, fin)

    if horas > tope_jornada + _EPS:
        estado = ESTADO_HORAS_EXCESO_CRITICO
        diferencia = round(horas - maximo, 2)
        mensaje = (
            f'{formatear_horas(horas)} programadas; supera la jornada laboral máxima de '
            f'{formatear_horas(tope_jornada)} ({_texto_diferencia(horas - tope_jornada)} sobre jornada; '
            f'{_texto_diferencia(diferencia)} sobre meta directa de {formatear_horas(maximo)}).'
        )
    elif horas > maximo + _EPS:
        estado = ESTADO_HORAS_PASADO
        diferencia = round(horas - maximo, 2)
        mensaje = (
            f'{formatear_horas(horas)} de {formatear_horas(maximo)} directas semanales '
            f'({_texto_diferencia(diferencia)} de exceso).'
        )
    elif dias_habiles_lv <= 0:
        estado = ESTADO_HORAS_CUMPLE if horas > _EPS else ESTADO_HORAS_SIN_DIAS
        diferencia = 0.0
        mensaje = (
            f'{formatear_horas(horas)} programadas en semana sin días hábiles.'
            if horas > _EPS else 'Semana sin días hábiles L–V.'
        )
    elif horas < minimo - _EPS:
        estado = ESTADO_HORAS_BAJO
        diferencia = round(horas - minimo, 2)
        mensaje = (
            f'{formatear_horas(horas)} de {formatear_horas(minimo)} directas requeridas '
            f'(faltan {formatear_horas(abs(diferencia))}).'
        )
    else:
        estado = ESTADO_HORAS_CUMPLE
        diferencia = 0.0
        mensaje = f'{formatear_horas(horas)} programadas (meta {formatear_horas(minimo)} a {formatear_horas(maximo)}).'

    periodo_texto = f'Semana del {inicio:%d/%m} al {fin:%d/%m/%Y}'
    nota = _nota_planta(dias_habiles_lv, minimo, instructor.observacion_horas)
    return _armar_resultado(
        instructor,
        estado=estado,
        periodo_clave=f'sem-{inicio.isoformat()}',
        periodo_texto=periodo_texto,
        horas_programadas=horas,
        horas_minimo=minimo,
        horas_maximo=maximo,
        diferencia=diferencia,
        mensaje=mensaje,
        nota_vigencia=nota,
        fecha_accion=inicio,
        etiqueta_semana=etiqueta_semana,
        inicio=inicio,
        fin=fin,
    )


def evaluar_mes_contratista(
    instructor: Instructor,
    asignaciones: Iterable[Any],
    fecha_ref: date,
) -> dict[str, Any]:
    """Evalúa un mes calendario completo para un instructor contratista OPS."""
    mes_ini, mes_fin, dias_mes = _limites_mes(fecha_ref)
    periodo_texto = f'{_MESES_NOMBRES[mes_ini.month - 1].capitalize()} de {mes_ini.year}'
    objetivo = float(instructor.horas_objetivo_efectivas or HORAS_CONTRATISTA_DEFECTO_MES)
    horas = horas_en_rango(asignaciones, mes_ini, mes_fin)

    c_ini = instructor.contrato_inicio
    c_fin = instructor.contrato_fin
    vig_ini = max(mes_ini, c_ini) if c_ini else mes_ini
    vig_fin = min(mes_fin, c_fin) if c_fin else mes_fin

    notas = []
    if vig_fin < vig_ini:
        if horas > _EPS:
            estado = ESTADO_HORAS_PASADO
            meta = 0.0
            diferencia = round(horas, 2)
            mensaje = (
                f'{formatear_horas(horas)} programadas fuera de la vigencia del contrato OPS '
                f'({_texto_diferencia(diferencia)} sin cobertura contractual).'
            )
            notas.append('El contrato no está vigente en este mes.')
        else:
            estado = ESTADO_HORAS_FUERA_VIGENCIA
            meta = 0.0
            diferencia = 0.0
            mensaje = 'Fuera de vigencia contractual en este mes.'
            notas.append('Sin alerta horaria fuera del periodo del contrato.')
    else:
        dias_cubiertos = (vig_fin - vig_ini).days + 1
        if dias_cubiertos < dias_mes:
            meta = round(objetivo * dias_cubiertos / dias_mes, 1)
            notas.append(
                f'Mes parcial ({dias_cubiertos} de {dias_mes} días de contrato): '
                f'meta prorrateada de {formatear_horas(objetivo)} a {formatear_horas(meta)}.'
            )
        else:
            meta = round(objetivo, 2)

        if horas > meta + _EPS:
            estado = ESTADO_HORAS_PASADO
            diferencia = round(horas - meta, 2)
            mensaje = (
                f'{formatear_horas(horas)} de {formatear_horas(meta)} pactadas en el mes '
                f'({_texto_diferencia(diferencia)} de exceso).'
            )
        elif horas < meta - _EPS:
            estado = ESTADO_HORAS_BAJO
            diferencia = round(horas - meta, 2)
            mensaje = (
                f'{formatear_horas(horas)} de {formatear_horas(meta)} pactadas en el mes '
                f'(faltan {formatear_horas(abs(diferencia))}).'
            )
        else:
            estado = ESTADO_HORAS_CUMPLE
            diferencia = 0.0
            mensaje = f'{formatear_horas(horas)} de {formatear_horas(meta)} pactadas en el mes.'

    if instructor.observacion_horas:
        notas.append(instructor.observacion_horas)

    return _armar_resultado(
        instructor,
        estado=estado,
        periodo_clave=f'mes-{mes_ini:%Y-%m}',
        periodo_texto=periodo_texto,
        horas_programadas=horas,
        horas_minimo=meta,
        horas_maximo=meta,
        diferencia=diferencia,
        mensaje=mensaje,
        nota_vigencia=' '.join(notas) if notas else None,
        fecha_accion=vig_ini if vig_fin >= vig_ini else mes_ini,
        inicio=mes_ini,
        fin=mes_fin,
    )


def evaluar_balance_instructor(
    instructor: Instructor,
    asignaciones: Iterable[Any],
    desde: date,
    hasta: date,
) -> dict[str, Any]:
    """Evalúa el cumplimiento horario según la vinculación del instructor y el rango consultado."""
    lista_asigs = list(asignaciones)
    if instructor.tipo_vinculacion == VINCULACION_CONTRATISTA:
        if (desde.year, desde.month) == (hasta.year, hasta.month):
            return evaluar_mes_contratista(instructor, lista_asigs, desde)
        meses = []
        anio, mes = desde.year, desde.month
        while (anio, mes) <= (hasta.year, hasta.month):
            meses.append(evaluar_mes_contratista(instructor, lista_asigs, date(anio, mes, 1)))
            if mes == 12:
                anio, mes = anio + 1, 1
            else:
                mes += 1
        con_alerta = [m for m in meses if m['tiene_alerta']]
        estado = min((m['estado'] for m in meses), key=lambda e: _PRIORIDAD_ESTADO[e])
        horas_tot = round(sum(m['horas_programadas'] for m in meses), 2)
        min_tot = round(sum(m['horas_minimo'] for m in meses), 2)
        max_tot = round(sum(m['horas_maximo'] for m in meses), 2)
        if con_alerta:
            resumen_mes = '; '.join(f"{m['periodo_texto']} ({m['mensaje']})" for m in con_alerta)
            mensaje = f'{len(con_alerta)} mes(es) con alerta: {resumen_mes}'
            if estado in ESTADOS_EXCESO_HORAS:
                diferencia = round(sum(m['diferencia'] for m in con_alerta if m['es_exceso']), 2)
            else:
                diferencia = round(sum(m['diferencia'] for m in con_alerta if m['es_bajo']), 2)
            fecha_accion = date.fromisoformat(con_alerta[0]['fecha_accion'])
        else:
            diferencia = 0.0
            mensaje = f'{formatear_horas(horas_tot)} programadas en {len(meses)} mes(es); dentro de lo pactado.'
            fecha_accion = desde
        res = _armar_resultado(
            instructor,
            estado=estado,
            periodo_clave=f'rango-{desde:%Y%m}-{hasta:%Y%m}',
            periodo_texto=f'{desde:%m/%Y} – {hasta:%m/%Y}',
            horas_programadas=horas_tot,
            horas_minimo=min_tot,
            horas_maximo=max_tot,
            diferencia=diferencia,
            mensaje=mensaje,
            nota_vigencia=instructor.observacion_horas,
            fecha_accion=fecha_accion,
            inicio=desde,
            fin=hasta,
        )
        res['meses_evaluados'] = meses
        res['meses_con_alerta'] = con_alerta
        return res

    if instructor.tipo_vinculacion != VINCULACION_PLANTA:
        return _armar_resultado(
            instructor,
            estado=ESTADO_HORAS_SIN_DEFINIR,
            periodo_clave=f'sin-def-{desde.isoformat()}',
            periodo_texto='Vinculación pendiente',
            horas_programadas=horas_en_rango(lista_asigs, desde, hasta),
            horas_minimo=0.0,
            horas_maximo=0.0,
            diferencia=0.0,
            mensaje='Define si es funcionario de planta o contratista (OPS) para evaluar sus horas.',
            inicio=desde,
            fin=hasta,
        )

    lunes_act = lunes_de(desde)
    lunes_fin = lunes_de(hasta)
    semanas = []
    numero = 1
    while lunes_act <= lunes_fin:
        semanas.append(evaluar_semana_planta(instructor, lista_asigs, lunes_act, etiqueta_semana=f'S{numero}'))
        lunes_act += timedelta(days=7)
        numero += 1

    if len(semanas) == 1:
        unica = dict(semanas[0])
        unica['semanas_evaluadas'] = semanas
        unica['semanas_con_alerta'] = [semanas[0]] if semanas[0]['tiene_alerta'] else []
        return unica

    con_alerta = [s for s in semanas if s['tiene_alerta']]
    estado = min((s['estado'] for s in semanas), key=lambda e: _PRIORIDAD_ESTADO[e])
    horas_tot = round(sum(s['horas_programadas'] for s in semanas), 2)
    min_tot = round(sum(s['horas_minimo'] for s in semanas), 2)
    max_tot = round(sum(s['horas_maximo'] for s in semanas), 2)

    if con_alerta:
        resumen_sem = '; '.join(
            f"{s['etiqueta_semana']} ({s['horas_programadas_texto']}/"
            f"{s['horas_maximo_texto'] if s['es_exceso'] else s['horas_minimo_texto']}: "
            f"{s['diferencia_texto']})"
            for s in con_alerta
        )
        mensaje = f'{len(con_alerta)} semana(s) con alerta: {resumen_sem}.'
        # Diferencia representativa según severidad dominante (exceso total o déficit total).
        if estado in ESTADOS_EXCESO_HORAS:
            diferencia = round(sum(s['diferencia'] for s in con_alerta if s['es_exceso']), 2)
        else:
            diferencia = round(sum(s['diferencia'] for s in con_alerta if s['es_bajo']), 2)
        fecha_accion = date.fromisoformat(con_alerta[0]['fecha_accion'])
    else:
        diferencia = 0.0
        mensaje = f'{formatear_horas(horas_tot)} programadas en {len(semanas)} semana(s); todas dentro del límite legal.'
        fecha_accion = desde

    periodo_texto = f'{_MESES_NOMBRES[desde.month - 1].capitalize()} de {desde.year}'
    nota = instructor.observacion_horas or (
        'Evaluado semana a semana (L–S) conforme a la Resolución SENA 0642 de 2004.'
    )
    return _armar_resultado(
        instructor,
        estado=estado,
        periodo_clave=f'mes-{desde:%Y-%m}',
        periodo_texto=periodo_texto,
        horas_programadas=horas_tot,
        horas_minimo=min_tot,
        horas_maximo=max_tot,
        diferencia=diferencia,
        mensaje=mensaje,
        nota_vigencia=nota,
        semanas_evaluadas=semanas,
        semanas_con_alerta=con_alerta,
        fecha_accion=fecha_accion,
        inicio=desde,
        fin=hasta,
    )


def periodos_afectados_por_rango(
    instructor: Instructor,
    fecha_inicio: date,
    fecha_fin: date,
) -> list[tuple[date, date]]:
    """Lista los periodos normativos (semanas L–S o meses) afectados por un rango de fechas."""
    if instructor.tipo_vinculacion == VINCULACION_PLANTA:
        periodos = []
        lunes = lunes_de(fecha_inicio)
        fin = lunes_de(fecha_fin)
        while lunes <= fin:
            periodos.append((lunes, lunes + timedelta(days=5)))
            lunes += timedelta(days=7)
        return periodos
    if instructor.tipo_vinculacion == VINCULACION_CONTRATISTA:
        periodos = []
        actual = fecha_inicio.replace(day=1)
        limite = fecha_fin.replace(day=1)
        while actual <= limite:
            mes_ini, mes_fin, _ = _limites_mes(actual)
            periodos.append((mes_ini, mes_fin))
            actual = mes_fin + timedelta(days=1)
        return periodos
    return []


def proyectar_cambio_horas(
    instructor: Instructor,
    asignaciones_existentes: Iterable[Any],
    asignacion_propuesta: Any,
    excluir_id: int | None = None,
) -> dict[str, Any] | None:
    """Proyecta el balance horario al agregar o editar `asignacion_propuesta`."""
    if instructor.tipo_vinculacion not in (VINCULACION_PLANTA, VINCULACION_CONTRATISTA):
        return None
    filtradas = [
        a for a in asignaciones_existentes
        if excluir_id is None or getattr(a, 'id', None) != excluir_id
    ]
    simuladas = [*filtradas, asignacion_propuesta]
    periodos = periodos_afectados_por_rango(
        instructor, asignacion_propuesta.fecha_inicio, asignacion_propuesta.fecha_fin,
    )
    if not periodos:
        return None

    evaluaciones = [
        evaluar_balance_instructor(instructor, simuladas, p_ini, p_fin)
        for p_ini, p_fin in periodos
    ]
    elegida = min(evaluaciones, key=lambda e: (_PRIORIDAD_ESTADO[e['estado']], e['periodo_clave']))
    horas_nuevas = horas_en_rango(
        [asignacion_propuesta], asignacion_propuesta.fecha_inicio, asignacion_propuesta.fecha_fin,
    )
    resultado = dict(elegida)
    resultado['horas_nuevas'] = horas_nuevas
    resultado['horas_nuevas_texto'] = formatear_horas(horas_nuevas)
    resultado['total_periodos_alerta'] = sum(1 for e in evaluaciones if e['tiene_alerta'])
    return resultado
