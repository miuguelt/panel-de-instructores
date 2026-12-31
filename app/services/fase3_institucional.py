"""Servicios de encuesta anónima docente, Plan ENI (Res. 309/2026) y EPC (Res. 184/2013)."""

from __future__ import annotations

import hashlib
from datetime import date

from flask import current_app

from app import db
from app.models.fase3_institucional import (
    ESTADOS_ENI,
    ESTADOS_EPC,
    EncuestaDocenteRespuesta,
    EpcRegistro,
    PlanEni,
)


def _hash_participacion_anonima(documento: str, ficha_id: int, instructor_id: int, periodo: str) -> str:
    """Genera un hash no reversible para evitar respuestas duplicadas sin guardar identidad."""
    sal = current_app.config.get('SECRET_KEY') or 'sena-control-anon'
    semilla = f'{sal}:{ficha_id}:{instructor_id}:{periodo}:{documento}'.encode('utf-8')
    return hashlib.sha256(semilla).hexdigest()


def registrar_respuesta_encuesta_docente(
    *,
    ficha_id: int,
    instructor_id: int,
    periodo: str,
    documento_aprendiz: str,
    claridad: int,
    puntualidad: int,
    acompanamiento: int,
    comentario: str | None = None,
) -> tuple[EncuestaDocenteRespuesta, bool]:
    """Registra una respuesta anónima; devuelve (respuesta, es_nueva)."""
    for valor in (claridad, puntualidad, acompanamiento):
        if not (1 <= int(valor) <= 5):
            raise ValueError('Las calificaciones deben estar entre 1 y 5.')
    periodo_limpio = (periodo or '').strip()[:20]
    if not periodo_limpio:
        raise ValueError('El periodo es obligatorio.')
    h = _hash_participacion_anonima(documento_aprendiz, ficha_id, instructor_id, periodo_limpio)
    existente = EncuestaDocenteRespuesta.query.filter_by(
        ficha_id=ficha_id,
        instructor_id=instructor_id,
        periodo=periodo_limpio,
        hash_participacion=h,
    ).first()
    if existente is not None:
        return existente, False
    respuesta = EncuestaDocenteRespuesta(
        ficha_id=ficha_id,
        instructor_id=instructor_id,
        periodo=periodo_limpio,
        hash_participacion=h,
        claridad=int(claridad),
        puntualidad=int(puntualidad),
        acompanamiento=int(acompanamiento),
        comentario=(comentario or '').strip() or None,
    )
    db.session.add(respuesta)
    db.session.commit()
    return respuesta, True


def resumen_encuesta_docente(periodo: str | None = None) -> list[dict]:
    """Devuelve promedios agregados y anónimos por instructor y periodo."""
    query = EncuestaDocenteRespuesta.query
    if periodo:
        query = query.filter_by(periodo=periodo)
    filas = query.all()
    grupos: dict[tuple[int, str], list[EncuestaDocenteRespuesta]] = {}
    for fila in filas:
        grupos.setdefault((fila.instructor_id, fila.periodo), []).append(fila)
    resumen = []
    for (instructor_id, per), items in sorted(grupos.items()):
        n = len(items)
        resumen.append({
            'instructor_id': instructor_id,
            'periodo': per,
            'respuestas': n,
            'claridad': round(sum(i.claridad for i in items) / n, 2),
            'puntualidad': round(sum(i.puntualidad for i in items) / n, 2),
            'acompanamiento': round(sum(i.acompanamiento for i in items) / n, 2),
            'promedio_general': round(
                sum((i.claridad + i.puntualidad + i.acompanamiento) / 3 for i in items) / n, 2
            ),
        })
    return resumen


def registrar_plan_eni(
    *,
    instructor_id: int,
    vigencia: int,
    curso_titulo: str,
    horas_meta: int = 40,
    horas_cumplidas: int = 0,
    estado: str = 'planeado',
    evidencia_url: str | None = None,
) -> PlanEni:
    """Registra una meta de formación pedagógica ENI (GOR-F-012)."""
    titulo = (curso_titulo or '').strip()
    if not titulo:
        raise ValueError('El título del curso es obligatorio.')
    estado_limpio = estado if estado in ESTADOS_ENI else 'planeado'
    plan = PlanEni(
        instructor_id=instructor_id,
        vigencia=int(vigencia),
        curso_titulo=titulo[:200],
        horas_meta=max(1, int(horas_meta)),
        horas_cumplidas=max(0, int(horas_cumplidas)),
        estado=estado_limpio,
        evidencia_url=(evidencia_url or '').strip() or None,
    )
    db.session.add(plan)
    db.session.commit()
    return plan


def registrar_epc(
    *,
    ficha_id: int,
    elemento: str,
    cantidad: int = 1,
    estado: str = 'operativo',
    responsable: str | None = None,
    fecha_verificacion: date | None = None,
    observacion: str | None = None,
) -> EpcRegistro:
    """Registra un elemento de protección y calidad (Res. 184/2013)."""
    nombre = (elemento or '').strip()
    if not nombre:
        raise ValueError('El nombre del elemento es obligatorio.')
    estado_limpio = estado if estado in ESTADOS_EPC else 'operativo'
    registro = EpcRegistro(
        ficha_id=ficha_id,
        elemento=nombre[:160],
        cantidad=max(1, int(cantidad)),
        estado=estado_limpio,
        responsable=(responsable or '').strip() or None,
        fecha_verificacion=fecha_verificacion,
        observacion=(observacion or '').strip() or None,
    )
    db.session.add(registro)
    db.session.commit()
    return registro
