"""Servicios de etapa productiva (GFPI-F-147, alertas 18/24 m) y SLA de revisión de tareas."""

from __future__ import annotations

from datetime import date, timedelta

from app import db
from app.helpers import fecha_hoy_colombia
from app.models.fase3_institucional import BitacoraProductiva, ESTADOS_BITACORA
from app.models.novedades import EtapaProductiva
from app.models.tarea import Entrega, Tarea


def registrar_bitacora_gfpi_f147(
    etapa_id: int,
    numero: int,
    *,
    estado: str = 'entregada',
    fecha_entrega: date | None = None,
    observacion: str | None = None,
    soporte_url: str | None = None,
) -> BitacoraProductiva:
    """Crea o actualiza una bitácora GFPI-F-147 (1 a 12) para una etapa productiva."""
    if not (1 <= int(numero) <= 12):
        raise ValueError('El número de bitácora debe estar entre 1 y 12.')
    estado_limpio = estado if estado in ESTADOS_BITACORA else 'entregada'
    bitacora = BitacoraProductiva.query.filter_by(etapa_id=etapa_id, numero=int(numero)).first()
    if bitacora is None:
        bitacora = BitacoraProductiva(etapa_id=etapa_id, numero=int(numero))
        db.session.add(bitacora)
    bitacora.estado = estado_limpio
    bitacora.fecha_entrega = fecha_entrega or fecha_hoy_colombia()
    bitacora.observacion = (observacion or '').strip() or None
    bitacora.soporte_url = (soporte_url or '').strip() or None
    db.session.commit()
    return bitacora


def calcular_alerta_vencimiento_productiva(
    fecha_fin_lectiva: date | None,
    hoy: date | None = None,
) -> dict:
    """Evalúa alertas normativas de 18 y 24 meses tras finalizar etapa lectiva."""
    if not fecha_fin_lectiva:
        return {'estado': 'sin_fecha', 'meses': None, 'mensaje': 'Sin fecha de fin lectivo registrada.'}
    referencia = hoy or fecha_hoy_colombia()
    dias = max(0, (referencia - fecha_fin_lectiva).days)
    meses = round(dias / 30.4375, 1)
    if meses >= 24:
        return {
            'estado': 'vencida_24m',
            'meses': meses,
            'mensaje': 'Superó los 24 meses reglamentarios para culminar etapa productiva.',
        }
    if meses >= 18:
        return {
            'estado': 'alerta_18m',
            'meses': meses,
            'mensaje': 'Alcanzó 18 meses desde fin lectivo: requiere seguimiento prioritario.',
        }
    return {
        'estado': 'vigente',
        'meses': meses,
        'mensaje': f'En plazo reglamentario ({meses} meses transcurridos).',
    }


def resumen_etapa_productiva_ficha(ficha_id: int, hoy: date | None = None) -> list[dict]:
    """Devuelve el panorama de etapas productivas, bitácoras y alertas de una ficha."""
    etapas = (
        EtapaProductiva.query.filter_by(ficha_id=ficha_id)
        .order_by(EtapaProductiva.id.asc())
        .all()
    )
    resultado = []
    for etapa in etapas:
        bitacoras = (
            BitacoraProductiva.query.filter_by(etapa_id=etapa.id)
            .order_by(BitacoraProductiva.numero.asc())
            .all()
        )
        aprobadas = sum(1 for b in bitacoras if b.estado == 'aprobada')
        alerta = calcular_alerta_vencimiento_productiva(etapa.fecha_fin_lectiva, hoy=hoy)
        resultado.append({
            'etapa': etapa,
            'bitacoras': bitacoras,
            'total_bitacoras': len(bitacoras),
            'aprobadas': aprobadas,
            'alerta': alerta,
        })
    return resultado


def _sumar_dias_habiles(fecha_base: date, dias_habiles: int) -> date:
    actual = fecha_base
    restantes = max(0, int(dias_habiles))
    while restantes > 0:
        actual += timedelta(days=1)
        if actual.weekday() < 5:
            restantes -= 1
    return actual


def resumen_sla_revision_tareas(ficha_id: int, hoy: date | None = None) -> dict:
    """Cuenta entregas pendientes que superan el SLA de 2 días hábiles."""
    referencia = hoy or fecha_hoy_colombia()
    tareas = Tarea.query.filter_by(ficha_id=ficha_id).all()
    por_id = {t.id: t for t in tareas}
    if not por_id:
        return {'pendientes': 0, 'fuera_sla': 0}
    pendientes = Entrega.query.filter(
        Entrega.tarea_id.in_(por_id.keys()),
        Entrega.calificada.is_(False),
    ).all()
    fuera_sla = 0
    for entrega in pendientes:
        tarea = por_id[entrega.tarea_id]
        base = entrega.fecha_entrega.date() if entrega.fecha_entrega else referencia
        limite = _sumar_dias_habiles(base, tarea.sla_revision_dias_habiles or 2)
        if referencia > limite:
            fuera_sla += 1
    return {'pendientes': len(pendientes), 'fuera_sla': fuera_sla}
