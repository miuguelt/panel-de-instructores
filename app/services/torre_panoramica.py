"""Servicios panorámicos de la Torre v2: filtros, salud académica, productiva/TyT y documental."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from typing import Any

from sqlalchemy import func

from app import db
from app.helpers import fecha_hoy_colombia
from app.models.acta import ActaFicha, ESTADO_ACTA_APROBADA
from app.models.alertas import Alerta
from app.models.aprendiz import (
    Aprendiz,
    ESTADOS_EN_FORMACION,
    normalizar_estado,
)
from app.models.archivo_ficha import (
    ArchivoFichaVersion,
    TIPO_PLANEACION,
    TIPO_PROGRAMA,
    TIPO_REPORTE_JUICIOS,
)
from app.models.asistencia import RegistroAsistencia, SesionAsistencia
from app.models.fase3_institucional import BitacoraProductiva, EpcRegistro, VoceroFicha
from app.models.ficha import (
    ESTRATEGIAS_FORMACION,
    Ficha,
    MODALIDADES_FORMACION,
    NIVELES_FORMACION,
)
from app.models.juicio import JuicioEvaluativo
from app.models.novedades import EtapaProductiva
from app.models.planeacion_pedagogica import ESTADO_PLANEACION_PUBLICADA, PlaneacionPedagogica
from app.models.tarea import Entrega, Tarea
from app.services.emparejamiento_juicios import condicion_aprobado_sql
from app.services.fase3_productiva import _sumar_dias_habiles, calcular_alerta_vencimiento_productiva
from app.services.periodo_formacion import obtener_periodo_formacion
from app.services.visualizacion import (
    BRECHA_CRITICA,
    BRECHA_TOLERADA,
    UMBRAL_AMARILLO,
    UMBRAL_VERDE,
)

ESTADOS_BAJA_DESERCION = {'DESERCION', 'CANCELADO', 'RETIRADO', 'RETIRO_VOLUNTARIO'}
ESTADOS_APLAZAMIENTO = {'APLAZADO', 'EN_APLAZAMIENTO'}
ESTADOS_TRASLADO = {'TRASLADADO'}
TABS_VALIDAS = ('operacion', 'academica', 'productiva', 'documental', 'docentes', 'metas')


def parsear_filtros_torre(args: Any) -> dict[str, Any]:
    """Extrae y sanitiza filtros globales de la Torre Panorámica v2."""
    hoy = fecha_hoy_colombia()
    tab = (args.get('tab') or 'operacion').strip().lower()
    if tab not in TABS_VALIDAS:
        tab = 'operacion'
    eq_raw = (args.get('equipo_id') or '').strip()
    anio_raw = (args.get('anio') or '').strip()
    mes_raw = (args.get('mes') or '').strip()
    trim_raw = (args.get('trimestre') or '').strip()
    return {
        'tab': tab,
        'equipo_id': int(eq_raw) if eq_raw.isdigit() else None,
        'sede': (args.get('sede') or '').strip() or None,
        'programa': (args.get('programa') or '').strip() or None,
        'nivel': (args.get('nivel') or '').strip() or None,
        'modalidad': (args.get('modalidad') or '').strip() or None,
        'estrategia': (args.get('estrategia') or '').strip() or None,
        'semaforo': (args.get('semaforo') or '').strip().lower() or None,
        'ver_todo': (args.get('ver_todo') or '').strip() in ('1', 'true', 'si'),
        'q': (args.get('q') or '').strip() or None,
        'anio': int(anio_raw) if anio_raw.isdigit() and 2020 <= int(anio_raw) <= 2100 else hoy.year,
        'mes': int(mes_raw) if mes_raw.isdigit() and 1 <= int(mes_raw) <= 12 else hoy.month,
        'trimestre': int(trim_raw) if trim_raw.isdigit() and 0 <= int(trim_raw) <= 4 else 0,
    }


def construir_opciones_filtros(fichas_base: list[Ficha]) -> dict[str, Any]:
    """Genera las opciones disponibles para los selectores globales de la Torre."""
    equipos = {}
    sedes = set()
    programas = set()
    for ficha in fichas_base:
        if ficha.equipo:
            equipos[ficha.equipo.id] = ficha.equipo.nombre
        if ficha.ambiente and ficha.ambiente.sede and ficha.ambiente.sede.strip():
            sedes.add(ficha.ambiente.sede.strip())
        if ficha.nombre_programa and ficha.nombre_programa.strip():
            programas.add(ficha.nombre_programa.strip())
    return {
        'equipos': [{'id': k, 'nombre': v} for k, v in sorted(equipos.items(), key=lambda par: par[1].casefold())],
        'sedes': sorted(sedes, key=str.casefold),
        'programas': sorted(programas, key=str.casefold),
        'niveles': NIVELES_FORMACION,
        'modalidades': MODALIDADES_FORMACION,
        'estrategias': ESTRATEGIAS_FORMACION,
    }


def _ultimos_archivos_por_ficha(ficha_ids: list[int], tipo: str) -> dict[int, Any]:
    if not ficha_ids:
        return {}
    filas = (
        db.session.query(ArchivoFichaVersion.ficha_id, func.max(ArchivoFichaVersion.creado_en))
        .filter(
            ArchivoFichaVersion.ficha_id.in_(ficha_ids),
            ArchivoFichaVersion.tipo == tipo,
            ArchivoFichaVersion.estado == 'procesado',
        )
        .group_by(ArchivoFichaVersion.ficha_id)
        .all()
    )
    return {int(fid): ts for fid, ts in filas if ts is not None}


def _clasificar_semaforo_ficha(
    alertas_rojas: int,
    pct_asistencia: float | None,
    brecha_pp: float | None,
    dias_sin_sofia: int | None,
    fuera_sla: int,
) -> tuple[str, str]:
    if (
        alertas_rojas > 0
        or (pct_asistencia is not None and pct_asistencia < UMBRAL_AMARILLO)
        or (brecha_pp is not None and brecha_pp > BRECHA_CRITICA)
    ):
        return 'rojo', 'Riesgo alto'
    if (
        (pct_asistencia is not None and pct_asistencia < UMBRAL_VERDE)
        or (brecha_pp is not None and brecha_pp > BRECHA_TOLERADA)
        or dias_sin_sofia is None
        or dias_sin_sofia > 15
        or fuera_sla > 0
    ):
        return 'amarillo', 'En seguimiento'
    return 'verde', 'Al día'


def _entregas_fuera_sla_por_ficha(ficha_ids: list[int], fecha_ref: date) -> dict[int, int]:
    if not ficha_ids:
        return {}
    tareas = (
        db.session.query(Tarea.id, Tarea.ficha_id, Tarea.sla_revision_dias_habiles)
        .filter(Tarea.ficha_id.in_(ficha_ids))
        .all()
    )
    if not tareas:
        return {}
    tarea_meta = {int(tid): (int(fid), int(sla or 2)) for tid, fid, sla in tareas}
    pendientes = (
        db.session.query(Entrega.tarea_id, Entrega.fecha_entrega)
        .filter(
            Entrega.tarea_id.in_(list(tarea_meta)),
            Entrega.calificada.is_(False),
        )
        .all()
    )
    conteo: dict[int, int] = defaultdict(int)
    for tarea_id, fecha_ent in pendientes:
        fid, sla = tarea_meta[int(tarea_id)]
        base = fecha_ent.date() if fecha_ent else fecha_ref
        if fecha_ref > _sumar_dias_habiles(base, sla):
            conteo[fid] += 1
    return dict(conteo)


def _estados_por_ficha(ficha_ids: list[int]) -> dict[int, dict[str, int]]:
    estados: dict[int, dict[str, int]] = defaultdict(lambda: {
        'matriculados': 0, 'activos': 0, 'bajas': 0, 'aplazados': 0, 'trasladados': 0,
    })
    filas = (
        db.session.query(Aprendiz.ficha_id, Aprendiz.estado, Aprendiz.activo)
        .filter(Aprendiz.ficha_id.in_(ficha_ids))
        .all()
    )
    for fid, est_raw, activo in filas:
        b = estados[int(fid)]
        est = normalizar_estado(est_raw)
        b['matriculados'] += 1
        if est in ESTADOS_EN_FORMACION and activo:
            b['activos'] += 1
        if est in ESTADOS_BAJA_DESERCION:
            b['bajas'] += 1
        elif est in ESTADOS_APLAZAMIENTO:
            b['aplazados'] += 1
        elif est in ESTADOS_TRASLADO:
            b['trasladados'] += 1
    return estados


def _asistencia_por_ficha(ficha_ids: list[int]) -> tuple[dict[int, int], dict[int, int]]:
    sesiones = {
        int(fid): int(n)
        for fid, n in (
            db.session.query(SesionAsistencia.ficha_id, func.count(func.distinct(SesionAsistencia.id)))
            .join(RegistroAsistencia)
            .filter(SesionAsistencia.ficha_id.in_(ficha_ids))
            .group_by(SesionAsistencia.ficha_id)
            .all()
        )
    }
    faltas = {
        int(fid): int(n)
        for fid, n in (
            db.session.query(SesionAsistencia.ficha_id, func.count(RegistroAsistencia.id))
            .join(RegistroAsistencia)
            .join(Aprendiz, RegistroAsistencia.aprendiz_id == Aprendiz.id)
            .filter(
                SesionAsistencia.ficha_id.in_(ficha_ids),
                RegistroAsistencia.estado == 'FALTA',
                Aprendiz.estado.in_(ESTADOS_EN_FORMACION),
                Aprendiz.activo.is_(True),
            )
            .group_by(SesionAsistencia.ficha_id)
            .all()
        )
    }
    return sesiones, faltas


def _juicios_por_ficha(ficha_ids: list[int]) -> dict[int, tuple[int, int]]:
    aprob_expr = func.sum(db.case((condicion_aprobado_sql(JuicioEvaluativo.juicio), 1), else_=0))
    filas = (
        db.session.query(JuicioEvaluativo.ficha_id, func.count(JuicioEvaluativo.id), aprob_expr)
        .join(Aprendiz, JuicioEvaluativo.aprendiz_id == Aprendiz.id)
        .filter(
            JuicioEvaluativo.ficha_id.in_(ficha_ids),
            Aprendiz.estado.in_(ESTADOS_EN_FORMACION),
            Aprendiz.activo.is_(True),
        )
        .group_by(JuicioEvaluativo.ficha_id)
        .all()
    )
    return {int(fid): (int(tot or 0), int(apr or 0)) for fid, tot, apr in filas}


def _alertas_por_ficha(ficha_ids: list[int]) -> dict[int, dict[str, int]]:
    mapa: dict[int, dict[str, int]] = defaultdict(lambda: {'roja': 0, 'amarilla': 0})
    filas = (
        db.session.query(Alerta.ficha_id, Alerta.nivel, func.count(Alerta.id))
        .filter(Alerta.ficha_id.in_(ficha_ids), Alerta.estado == 'activa')
        .group_by(Alerta.ficha_id, Alerta.nivel)
        .all()
    )
    for fid, nivel, total in filas:
        if nivel in ('roja', 'amarilla'):
            mapa[int(fid)][nivel] = int(total)
    return mapa


def construir_salud_academica(
    fichas: list[Ficha],
    hoy: date | None = None,
    semaforo_filtro: str | None = None,
) -> dict[str, Any]:
    """Calcula la matriz de salud académica agrupada sin N+1 para todas las fichas dadas."""
    fecha_ref = hoy or fecha_hoy_colombia()
    ficha_ids = [f.id for f in fichas]
    if not ficha_ids:
        return {
            'filas': [],
            'resumen': {
                'total_fichas': 0, 'rojas': 0, 'amarillas': 0, 'verdes': 0,
                'tasa_desercion': None, 'tasa_retencion': None,
                'pct_asistencia_global': None, 'pct_raps_global': None,
                'entregas_fuera_sla': 0, 'alertas_rojas': 0,
            },
            'por_estrategia': [],
            'por_modalidad': [],
        }

    estados_map = _estados_por_ficha(ficha_ids)
    sesiones_map, faltas_map = _asistencia_por_ficha(ficha_ids)
    juicios_map = _juicios_por_ficha(ficha_ids)
    alertas_map = _alertas_por_ficha(ficha_ids)
    sla_map = _entregas_fuera_sla_por_ficha(ficha_ids, fecha_ref)
    sofia_map = _ultimos_archivos_por_ficha(ficha_ids, TIPO_REPORTE_JUICIOS)

    filas = []
    tot_mat = tot_bajas = tot_tras = tot_pos_asist = tot_faltas = tot_j = tot_j_apr = 0
    tot_sla = tot_ar = 0
    por_est: dict[str, dict[str, int]] = defaultdict(lambda: {'fichas': 0, 'mat': 0, 'bajas': 0, 'tras': 0})
    por_mod: dict[str, dict[str, int]] = defaultdict(lambda: {'fichas': 0, 'mat': 0, 'bajas': 0, 'tras': 0})
    conteo_sem = {'rojo': 0, 'amarillo': 0, 'verde': 0}

    for ficha in fichas:
        est = estados_map[ficha.id]
        mat = est['matriculados']
        act = est['activos']
        bajas = est['bajas']
        apl = est['aplazados']
        tras = est['trasladados']
        base_ret = mat - tras
        pct_desercion = round(bajas / mat * 100, 1) if mat > 0 else None
        pct_retencion = round((base_ret - bajas) / base_ret * 100, 1) if base_ret > 0 else None

        posibles = sesiones_map.get(ficha.id, 0) * act
        faltas = faltas_map.get(ficha.id, 0)
        pct_asistencia = round((posibles - faltas) / posibles * 100, 1) if posibles > 0 else None

        j_tot, j_apr = juicios_map.get(ficha.id, (0, 0))
        pct_raps = round(j_apr / j_tot * 100, 1) if j_tot > 0 else None

        cron = obtener_periodo_formacion(ficha, fecha_ref)
        pct_tiempo = float(cron['porcentaje']) if cron.get('configurado') else None
        brecha_pp = round(pct_tiempo - pct_raps, 1) if (pct_tiempo is not None and pct_raps is not None) else None

        ts_sofia = sofia_map.get(ficha.id)
        dias_sofia = (fecha_ref - fecha_hoy_colombia(ts_sofia)).days if ts_sofia is not None else None
        a_rojas = alertas_map[ficha.id]['roja']
        a_amarillas = alertas_map[ficha.id]['amarilla']
        fuera_sla = sla_map.get(ficha.id, 0)

        sem_clave, sem_etiqueta = _clasificar_semaforo_ficha(a_rojas, pct_asistencia, brecha_pp, dias_sofia, fuera_sla)
        conteo_sem[sem_clave] += 1

        tot_mat += mat
        tot_bajas += bajas
        tot_tras += tras
        tot_pos_asist += posibles
        tot_faltas += faltas
        tot_j += j_tot
        tot_j_apr += j_apr
        tot_sla += fuera_sla
        tot_ar += a_rojas

        be = por_est[ficha.etiqueta_estrategia]
        be['fichas'] += 1
        be['mat'] += mat
        be['bajas'] += bajas
        be['tras'] += tras

        bm = por_mod[ficha.etiqueta_modalidad]
        bm['fichas'] += 1
        bm['mat'] += mat
        bm['bajas'] += bajas
        bm['tras'] += tras

        if semaforo_filtro and sem_clave != semaforo_filtro:
            continue
        filas.append({
            'ficha': ficha,
            'matriculados': mat,
            'activos': act,
            'bajas': bajas,
            'aplazados': apl,
            'trasladados': tras,
            'tasa_desercion': pct_desercion,
            'tasa_retencion': pct_retencion,
            'pct_asistencia': pct_asistencia,
            'pct_raps': pct_raps,
            'pct_tiempo': pct_tiempo,
            'brecha_pp': brecha_pp,
            'alertas_rojas': a_rojas,
            'alertas_amarillas': a_amarillas,
            'fuera_sla': fuera_sla,
            'dias_sin_sofia': dias_sofia,
            'semaforo': sem_clave,
            'semaforo_etiqueta': sem_etiqueta,
        })

    orden_sem = {'rojo': 0, 'amarillo': 1, 'verde': 2}
    filas.sort(key=lambda r: (orden_sem[r['semaforo']], -(r['brecha_pp'] or -999), r['ficha'].codigo))

    base_ret_tot = tot_mat - tot_tras
    return {
        'filas': filas,
        'resumen': {
            'total_fichas': len(fichas),
            'rojas': conteo_sem['rojo'],
            'amarillas': conteo_sem['amarillo'],
            'verdes': conteo_sem['verde'],
            'tasa_desercion': round(tot_bajas / tot_mat * 100, 1) if tot_mat > 0 else None,
            'tasa_retencion': round((base_ret_tot - tot_bajas) / base_ret_tot * 100, 1) if base_ret_tot > 0 else None,
            'pct_asistencia_global': round((tot_pos_asist - tot_faltas) / tot_pos_asist * 100, 1) if tot_pos_asist > 0 else None,
            'pct_raps_global': round(tot_j_apr / tot_j * 100, 1) if tot_j > 0 else None,
            'entregas_fuera_sla': tot_sla,
            'alertas_rojas': tot_ar,
        },
        'por_estrategia': [
            {
                'etiqueta': k,
                'fichas': v['fichas'],
                'matriculados': v['mat'],
                'tasa_retencion': round(((v['mat'] - v['tras']) - v['bajas']) / (v['mat'] - v['tras']) * 100, 1)
                if (v['mat'] - v['tras']) > 0 else None,
            }
            for k, v in sorted(por_est.items())
        ],
        'por_modalidad': [
            {
                'etiqueta': k,
                'fichas': v['fichas'],
                'matriculados': v['mat'],
                'tasa_retencion': round(((v['mat'] - v['tras']) - v['bajas']) / (v['mat'] - v['tras']) * 100, 1)
                if (v['mat'] - v['tras']) > 0 else None,
            }
            for k, v in sorted(por_mod.items())
        ],
    }


def construir_panorama_productiva_tyt(fichas: list[Ficha], hoy: date | None = None) -> dict[str, Any]:
    """Consolida embudo de etapa productiva (30/60/90 d, bitácoras, 18/24 m) y Saber TyT."""
    from app.tyt.consulta import obtener_seguimiento

    fecha_ref = hoy or fecha_hoy_colombia()
    ficha_ids = [f.id for f in fichas]
    if not ficha_ids:
        return {
            'proximas_lectiva': [],
            'resumen_productiva': {
                'total_etapas': 0, 'avaladas': 0, 'bitacoras_cargadas': 0,
                'bitacoras_aprobadas': 0, 'alertas_18m': 0, 'vencidas_24m': 0,
            },
            'alertas_vencimiento': [],
            'tyt_fichas': [],
            'tyt_resumen': {'tecnologos': 0, 'habilitados': 0, 'preventiva': 0, 'riesgo': 0},
        }

    fichas_map = {f.id: f for f in fichas}
    etapas = EtapaProductiva.query.filter(EtapaProductiva.ficha_id.in_(ficha_ids)).all()
    etapa_ids = [e.id for e in etapas]
    avaladas_por_ficha: dict[int, set[int]] = defaultdict(set)
    for e in etapas:
        if e.planeacion_avalada:
            avaladas_por_ficha[e.ficha_id].add(e.aprendiz_id)

    bit_cargadas = 0
    bit_aprobadas = 0
    if etapa_ids:
        bits = (
            db.session.query(BitacoraProductiva.estado, func.count(BitacoraProductiva.id))
            .filter(BitacoraProductiva.etapa_id.in_(etapa_ids))
            .group_by(BitacoraProductiva.estado)
            .all()
        )
        for estado, n in bits:
            bit_cargadas += int(n)
            if estado == 'aprobada':
                bit_aprobadas += int(n)

    alertas_18m = 0
    vencidas_24m = 0
    alertas_vencimiento = []
    for e in etapas:
        al = calcular_alerta_vencimiento_productiva(e.fecha_fin_lectiva, hoy=fecha_ref)
        if al['estado'] in ('alerta_18m', 'vencida_24m'):
            if al['estado'] == 'alerta_18m':
                alertas_18m += 1
            else:
                vencidas_24m += 1
            alertas_vencimiento.append({
                'etapa': e,
                'ficha': fichas_map[e.ficha_id],
                'estado': al['estado'],
                'meses': al['meses'],
                'mensaje': al['mensaje'],
            })
    alertas_vencimiento.sort(key=lambda x: -(x['meses'] or 0))

    activos_por_ficha: dict[int, set[int]] = defaultdict(set)
    for fid, ap_id in (
        db.session.query(Aprendiz.ficha_id, Aprendiz.id)
        .filter(
            Aprendiz.ficha_id.in_(ficha_ids),
            Aprendiz.estado.in_(ESTADOS_EN_FORMACION),
            Aprendiz.activo.is_(True),
        )
        .all()
    ):
        activos_por_ficha[int(fid)].add(int(ap_id))

    proximas_lectiva = []
    for ficha in fichas:
        cron = obtener_periodo_formacion(ficha, fecha_ref)
        fin_lec = cron.get('fin_lectiva')
        if not fin_lec:
            continue
        dias = (fin_lec - fecha_ref).days
        if 0 <= dias <= 90:
            ventana = '30 días' if dias <= 30 else ('60 días' if dias <= 60 else '90 días')
            activos = activos_por_ficha.get(ficha.id, set())
            sin_aval = len(activos - avaladas_por_ficha.get(ficha.id, set()))
            proximas_lectiva.append({
                'ficha': ficha,
                'fin_lectiva': fin_lec,
                'dias_restantes': dias,
                'ventana': ventana,
                'activos': len(activos),
                'sin_aval': sin_aval,
            })
    proximas_lectiva.sort(key=lambda r: (r['dias_restantes'], r['ficha'].codigo))

    tyt_fichas = []
    hab_tot = prev_tot = riesgo_tot = 0
    for ficha in fichas:
        if not ficha.es_tecnologo:
            continue
        try:
            seg = obtener_seguimiento(ficha)
        except Exception:
            continue
        if seg.get('aplica') is False:
            continue
        habilitados = preventiva = riesgo = 0
        for ap in seg.get('aprendices') or ():
            pct = ap.get('porcentaje')
            if pct is None:
                continue
            if pct >= 75:
                habilitados += 1
            elif pct >= 70:
                preventiva += 1
            else:
                riesgo += 1
        hab_tot += habilitados
        prev_tot += preventiva
        riesgo_tot += riesgo
        tyt_fichas.append({
            'ficha': ficha,
            'habilitados': habilitados,
            'preventiva': preventiva,
            'riesgo': riesgo,
            'total_aprendices': len(seg.get('aprendices') or ()),
        })

    return {
        'proximas_lectiva': proximas_lectiva,
        'resumen_productiva': {
            'total_etapas': len(etapas),
            'avaladas': sum(1 for e in etapas if e.planeacion_avalada),
            'bitacoras_cargadas': bit_cargadas,
            'bitacoras_aprobadas': bit_aprobadas,
            'alertas_18m': alertas_18m,
            'vencidas_24m': vencidas_24m,
        },
        'alertas_vencimiento': alertas_vencimiento,
        'tyt_fichas': tyt_fichas,
        'tyt_resumen': {
            'tecnologos': len(tyt_fichas),
            'habilitados': hab_tot,
            'preventiva': prev_tot,
            'riesgo': riesgo_tot,
        },
    }


def construir_cumplimiento_documental(fichas: list[Ficha], hoy: date | None = None) -> dict[str, Any]:
    """Evalúa checklist de 5 ítems universales (+ EPC si presencial) por ficha sin N+1."""
    fecha_ref = hoy or fecha_hoy_colombia()
    ficha_ids = [f.id for f in fichas]
    if not ficha_ids:
        return {
            'filas': [],
            'resumen': {'total_fichas': 0, 'al_dia': 0, 'con_faltantes': 0, 'promedio_pct': None},
        }

    sofia_map = _ultimos_archivos_por_ficha(ficha_ids, TIPO_REPORTE_JUICIOS)
    prog_ids = set(_ultimos_archivos_por_ficha(ficha_ids, TIPO_PROGRAMA))
    plan_arch_ids = set(_ultimos_archivos_por_ficha(ficha_ids, TIPO_PLANEACION))
    plan_pub_ids = {
        int(fid) for (fid,) in (
            db.session.query(PlaneacionPedagogica.ficha_id)
            .filter(
                PlaneacionPedagogica.ficha_id.in_(ficha_ids),
                PlaneacionPedagogica.estado == ESTADO_PLANEACION_PUBLICADA,
                PlaneacionPedagogica.es_vigente.is_(True),
            )
            .distinct()
            .all()
        )
    }
    limite_acta = fecha_ref - timedelta(days=90)
    actas_ok_ids = {
        int(fid) for (fid,) in (
            db.session.query(ActaFicha.ficha_id)
            .filter(
                ActaFicha.ficha_id.in_(ficha_ids),
                ActaFicha.estado == ESTADO_ACTA_APROBADA,
                ActaFicha.es_vigente.is_(True),
                ActaFicha.fecha_reunion >= limite_acta,
            )
            .distinct()
            .all()
        )
    }
    voceros_ok_ids = {
        int(fid) for (fid,) in (
            db.session.query(VoceroFicha.ficha_id)
            .filter(VoceroFicha.ficha_id.in_(ficha_ids), VoceroFicha.activo.is_(True))
            .distinct()
            .all()
        )
    }
    epc_ok_ids = {
        int(fid) for (fid,) in (
            db.session.query(EpcRegistro.ficha_id)
            .filter(EpcRegistro.ficha_id.in_(ficha_ids))
            .distinct()
            .all()
        )
    }

    filas = []
    al_dia = 0
    suma_pct = 0.0
    for ficha in fichas:
        ts_sofia = sofia_map.get(ficha.id)
        sofia_ok = ts_sofia is not None and (fecha_ref - fecha_hoy_colombia(ts_sofia)).days <= 15
        programa_ok = ficha.id in prog_ids
        planeacion_ok = (ficha.id in plan_arch_ids) or (ficha.id in plan_pub_ids)
        acta_ok = ficha.id in actas_ok_ids
        vocero_ok = ficha.id in voceros_ok_ids
        aplica_epc = (ficha.modalidad or 'presencial').strip().lower() == 'presencial'
        epc_ok = (ficha.id in epc_ok_ids) if aplica_epc else None

        items = [
            ('SOFIA <= 15 d', sofia_ok, f'/instructor/fichas/{ficha.id}/aprendices'),
            ('Programa PDF', programa_ok, f'/instructor/fichas/{ficha.id}/planeacion'),
            ('GPFI-F-134', planeacion_ok, f'/instructor/fichas/{ficha.id}/formatos/planeacion-v05'),
            ('Acta <= 90 d', acta_ok, f'/instructor/fichas/{ficha.id}/formatos'),
            ('Vocero activo', vocero_ok, '/coordinacion/bienestar-y-voceros'),
        ]
        if aplica_epc:
            items.append(('EPC', bool(epc_ok), '/coordinacion/epc'))

        cumplidos = sum(1 for _, ok, _ in items if ok)
        total = len(items)
        pct = round(cumplidos / total * 100, 1)
        suma_pct += pct
        if cumplidos == total:
            al_dia += 1
        faltantes = [{'nombre': nom, 'url': url} for nom, ok, url in items if not ok]
        filas.append({
            'ficha': ficha,
            'sofia_ok': sofia_ok,
            'programa_ok': programa_ok,
            'planeacion_ok': planeacion_ok,
            'acta_ok': acta_ok,
            'vocero_ok': vocero_ok,
            'aplica_epc': aplica_epc,
            'epc_ok': epc_ok,
            'cumplidos': cumplidos,
            'total': total,
            'porcentaje': pct,
            'faltantes': faltantes,
        })

    filas.sort(key=lambda r: (r['porcentaje'], r['ficha'].codigo))
    return {
        'filas': filas,
        'resumen': {
            'total_fichas': len(fichas),
            'al_dia': al_dia,
            'con_faltantes': len(fichas) - al_dia,
            'promedio_pct': round(suma_pct / len(fichas), 1),
        },
    }
