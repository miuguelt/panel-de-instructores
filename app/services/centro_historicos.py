"""Instantáneas históricas automáticas, curvas SVG y metas institucionales del centro."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from app import db
from app.helpers import fecha_hoy_colombia
from app.models.aprendiz import Aprendiz
from app.models.centro_analitica import (
    ETIQUETAS_INDICADOR_META,
    INDICADORES_META,
    InstantaneaCentro,
    MetaCentro,
)
from app.models.equipo import EquipoEjecutor
from app.models.ficha import Ficha
from app.models.instructor import Instructor
from app.services.ambientes_indicadores import construir_indicadores_ambientes
from app.services.desempeno_docente import construir_reporte_docente_integral
from app.services.torre_panoramica import construir_cumplimiento_documental, construir_salud_academica
from app.services.visualizacion import estado_por_umbral, puntos_sparkline


def _porcentaje_certificacion(fichas: list[Ficha]) -> float | None:
    ficha_ids = [f.id for f in fichas]
    if not ficha_ids:
        return None
    total = Aprendiz.query.filter(Aprendiz.ficha_id.in_(ficha_ids)).count()
    if total == 0:
        return None
    certificados = Aprendiz.query.filter(
        Aprendiz.ficha_id.in_(ficha_ids),
        Aprendiz.estado.in_(('CERTIFICADO', 'POR_CERTIFICAR')),
    ).count()
    return round(certificados / total * 100, 1)


def _porcentaje_sofia_al_dia(salud_filas: list[dict[str, Any]]) -> float | None:
    if not salud_filas:
        return None
    al_dia = sum(1 for r in salud_filas if r['dias_sin_sofia'] is not None and r['dias_sin_sofia'] <= 15)
    return round(al_dia / len(salud_filas) * 100, 1)


def _upsert_instantanea(
    fecha_corte: date,
    periodicidad: str,
    fichas: list[Ficha],
    *,
    equipo_id: int | None = None,
    sede: str | None = None,
    estrategia: str | None = None,
    ocupacion_amb: float | None = None,
    ejecucion_horas: float | None = None,
) -> InstantaneaCentro:
    salud = construir_salud_academica(fichas, hoy=fecha_corte)
    doc = construir_cumplimiento_documental(fichas, hoy=fecha_corte)
    res_s = salud['resumen']
    fichas_activas = [f for f in fichas if not f.fecha_fin or f.fecha_fin >= fecha_corte]
    aprendices_activos = sum(r['activos'] for r in salud['filas'])

    snap = InstantaneaCentro.query.filter_by(
        fecha_corte=fecha_corte,
        periodicidad=periodicidad,
        equipo_id=equipo_id,
        sede=sede,
        estrategia=estrategia,
    ).first()
    if snap is None:
        snap = InstantaneaCentro(
            fecha_corte=fecha_corte,
            periodicidad=periodicidad,
            equipo_id=equipo_id,
            sede=sede,
            estrategia=estrategia,
        )
        db.session.add(snap)

    snap.fichas_activas = len(fichas_activas)
    snap.aprendices_activos = aprendices_activos
    snap.tasa_retencion = res_s['tasa_retencion']
    snap.tasa_desercion = res_s['tasa_desercion']
    snap.avance_raps_pct = res_s['pct_raps_global']
    snap.asistencia_pct = res_s['pct_asistencia_global']
    snap.ocupacion_ambientes_pct = ocupacion_amb
    snap.ejecucion_horas_pct = ejecucion_horas
    snap.alertas_rojas = res_s['alertas_rojas']
    snap.fichas_sofia_al_dia_pct = _porcentaje_sofia_al_dia(salud['filas'])
    snap.cumplimiento_documental_pct = doc['resumen']['promedio_pct']
    return snap


def capturar_instantanea_centro(hoy: date | None = None, periodicidad: str = 'semanal') -> dict[str, int]:
    """Captura de forma idempotente instantáneas global, por estrategia y por equipo activo."""
    fecha_ref = hoy or fecha_hoy_colombia()
    fichas_todas = Ficha.query.all()
    actor = Instructor.query.filter(Instructor.activo.is_(True), Instructor.rol.in_(('admin', 'subdireccion', 'coordinacion'))).first()
    ocup_amb = None
    if actor is not None:
        ind_amb = construir_indicadores_ambientes(actor, fecha_ref - timedelta(days=6), fecha_ref)
        ocup_amb = ind_amb['ocupacion_global']
    rep_doc = construir_reporte_docente_integral(fecha_ref.year, fecha_ref.month, hoy=fecha_ref, incluir_encuesta=False)
    ejec_horas = rep_doc['resumen']['porcentaje_ejecucion']

    _upsert_instantanea(
        fecha_ref, periodicidad, fichas_todas,
        ocupacion_amb=ocup_amb, ejecucion_horas=ejec_horas,
    )
    total = 1

    estrategias = sorted({f.estrategia or 'regular' for f in fichas_todas})
    for est in estrategias:
        grupo = [f for f in fichas_todas if (f.estrategia or 'regular') == est]
        _upsert_instantanea(fecha_ref, periodicidad, grupo, estrategia=est)
        total += 1

    for eq in EquipoEjecutor.query.filter_by(activo=True).all():
        grupo_eq = [f for f in fichas_todas if f.equipo_id == eq.id]
        _upsert_instantanea(fecha_ref, periodicidad, grupo_eq, equipo_id=eq.id)
        total += 1

    db.session.commit()
    return {'fecha_corte': fecha_ref.isoformat(), 'periodicidad': periodicidad, 'instantaneas': total}


def consultar_tendencias_centro(
    *,
    equipo_id: int | None = None,
    sede: str | None = None,
    estrategia: str | None = None,
    limite: int = 12,
) -> dict[str, Any]:
    """Devuelve la serie histórica cronológica y polilíneas SVG locales."""
    consulta = InstantaneaCentro.query.filter(
        InstantaneaCentro.equipo_id == equipo_id,
        InstantaneaCentro.sede == sede,
        InstantaneaCentro.estrategia == estrategia,
    ).order_by(InstantaneaCentro.fecha_corte.desc(), InstantaneaCentro.id.desc())
    registros = list(reversed(consulta.limit(limite).all()))
    return {
        'registros': registros,
        'etiquetas_fecha': [r.fecha_corte.strftime('%d/%m') for r in registros],
        'sparklines': {
            'retencion': puntos_sparkline([r.tasa_retencion for r in registros]),
            'avance_raps': puntos_sparkline([r.avance_raps_pct for r in registros]),
            'asistencia': puntos_sparkline([r.asistencia_pct for r in registros]),
            'documental': puntos_sparkline([r.cumplimiento_documental_pct for r in registros]),
            'ocupacion_ambientes': puntos_sparkline([r.ocupacion_ambientes_pct for r in registros]),
            'ejecucion_horas': puntos_sparkline([r.ejecucion_horas_pct for r in registros]),
        },
    }


def guardar_meta_centro(
    vigencia: int,
    indicador: str,
    valor_meta: float,
    *,
    trimestre: int = 0,
    estrategia: str = 'todas',
    equipo_id: int | None = None,
    sede: str | None = None,
    unidad: str = '%',
    observacion: str = '',
    actor_id: int | None = None,
) -> MetaCentro:
    """Crea o actualiza una meta institucional."""
    if indicador not in INDICADORES_META:
        raise ValueError('Indicador de meta no válido.')
    valor = float(valor_meta)
    if valor <= 0 or (unidad == '%' and valor > 100):
        raise ValueError('El valor de la meta debe ser mayor que 0 (y hasta 100 para porcentajes).')
    est = (estrategia or 'todas').strip()
    sede_limpia = (sede or '').strip() or None
    trim = min(max(int(trimestre), 0), 4)

    meta = MetaCentro.query.filter_by(
        vigencia=int(vigencia),
        trimestre=trim,
        estrategia=est,
        equipo_id=equipo_id,
        sede=sede_limpia,
        indicador=indicador,
    ).first()
    if meta is None:
        meta = MetaCentro(
            vigencia=int(vigencia),
            trimestre=trim,
            estrategia=est,
            equipo_id=equipo_id,
            sede=sede_limpia,
            indicador=indicador,
        )
        db.session.add(meta)
    meta.valor_meta = valor
    meta.unidad = (unidad or '%').strip()[:20]
    meta.observacion = (observacion or '').strip()[:300] or None
    meta.actualizado_por_id = actor_id
    db.session.commit()
    return meta


def evaluar_metas_centro(
    vigencia: int,
    *,
    trimestre: int = 0,
    fichas: list[Ficha] | None = None,
    hoy: date | None = None,
    equipo_id: int | None = None,
    sede: str | None = None,
    usuario: Instructor | None = None,
) -> list[dict[str, Any]]:
    """Cruza las metas registradas con el desempeño real actual del centro."""
    fecha_ref = hoy or fecha_hoy_colombia()
    consulta = MetaCentro.query.filter_by(vigencia=int(vigencia), trimestre=int(trimestre))
    if equipo_id is not None:
        consulta = consulta.filter_by(equipo_id=equipo_id)
    if sede is not None:
        consulta = consulta.filter_by(sede=sede)
    metas = consulta.order_by(MetaCentro.indicador.asc()).all()
    if not metas:
        return []

    universo = fichas if fichas is not None else Ficha.query.all()
    salud_global = construir_salud_academica(universo, hoy=fecha_ref)
    doc_global = construir_cumplimiento_documental(universo, hoy=fecha_ref)
    rep_doc = construir_reporte_docente_integral(fecha_ref.year, fecha_ref.month, hoy=fecha_ref, incluir_encuesta=False)
    actor = usuario or Instructor.query.filter(Instructor.activo.is_(True), Instructor.rol.in_(('admin', 'subdireccion', 'coordinacion'))).first()
    ocup_amb = (
        construir_indicadores_ambientes(actor, fecha_ref - timedelta(days=6), fecha_ref, sede=sede)['ocupacion_global']
        if actor is not None else None
    )
    reales = {
        'retencion': salud_global['resumen']['tasa_retencion'],
        'avance_raps': salud_global['resumen']['pct_raps_global'],
        'asistencia': salud_global['resumen']['pct_asistencia_global'],
        'ocupacion_ambientes': ocup_amb,
        'ejecucion_horas': rep_doc['resumen']['porcentaje_ejecucion'],
        'certificacion': _porcentaje_certificacion(universo),
        'documental': doc_global['resumen']['promedio_pct'],
    }

    evaluadas = []
    for meta in metas:
        if meta.estrategia and meta.estrategia != 'todas':
            sub = [f for f in universo if (f.estrategia or 'regular') == meta.estrategia]
            salud_sub = construir_salud_academica(sub, hoy=fecha_ref)
            if meta.indicador == 'retencion':
                real = salud_sub['resumen']['tasa_retencion']
            elif meta.indicador == 'avance_raps':
                real = salud_sub['resumen']['pct_raps_global']
            elif meta.indicador == 'asistencia':
                real = salud_sub['resumen']['pct_asistencia_global']
            elif meta.indicador == 'certificacion':
                real = _porcentaje_certificacion(sub)
            elif meta.indicador == 'documental':
                real = construir_cumplimiento_documental(sub, hoy=fecha_ref)['resumen']['promedio_pct']
            else:
                real = reales.get(meta.indicador)
        else:
            real = reales.get(meta.indicador)

        pct_cump = round(real / meta.valor_meta * 100, 1) if (real is not None and meta.valor_meta > 0) else None
        evaluadas.append({
            'meta': meta,
            'etiqueta': ETIQUETAS_INDICADOR_META.get(meta.indicador, meta.indicador),
            'real': real,
            'porcentaje_cumplimiento': pct_cump,
            'estado': estado_por_umbral(pct_cump),
        })
    return evaluadas
