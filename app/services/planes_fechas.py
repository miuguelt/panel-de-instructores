"""Reglas de calendario Colombia, vigencia y clasificación operativa de planes de mejoramiento."""

from __future__ import annotations

from datetime import datetime, time
from zoneinfo import ZoneInfo

from app.helpers import utc_now
from app.services.estado_ficha import ZONA_BOGOTA, fecha_local

TIPOS_PLAN = {
    'academico': 'Académico',
    'disciplinario': 'Disciplinario',
}

MODALIDADES_CIERRE = {
    'evidencia_digital': 'Evidencia digital del aprendiz',
    'presencial': 'Verificación presencial / actitudinal',
}

DIAS_ALERTA_POR_VENCER = 3

SUBESTADOS_ORDEN = (
    'por_revisar',
    'vencido_sin_remitir',
    'por_vencer',
    'requiere_ajustes',
    'en_curso',
    'vencido_remitido',
    'cumplido',
    'anulado',
)

ETIQUETAS_SUBESTADO = {
    'por_revisar': 'Por revisar',
    'vencido_sin_remitir': 'Vencido sin remitir',
    'por_vencer': 'Por vencer',
    'requiere_ajustes': 'Requiere ajustes',
    'en_curso': 'En curso',
    'vencido_remitido': 'Remitido a comité',
    'cumplido': 'Cumplido',
    'anulado': 'Anulado',
}

TONOS_SUBESTADO = {
    'por_revisar': 'info',
    'vencido_sin_remitir': 'danger',
    'por_vencer': 'warning',
    'requiere_ajustes': 'warning',
    'en_curso': 'neutral',
    'vencido_remitido': 'danger',
    'cumplido': 'success',
    'anulado': 'neutral',
}

PRIORIDAD_ORDEN_SUBESTADO = {clave: idx for idx, clave in enumerate(SUBESTADOS_ORDEN)}
_UTC = ZoneInfo('UTC')


def normalizar_fecha_limite_colombia(fecha_valor):
    """Convierte una fecha calendario al cierre del día (23:59:59) en Colombia en UTC naive."""
    if fecha_valor is None:
        return None
    fecha_dia = fecha_valor.date() if isinstance(fecha_valor, datetime) else fecha_valor
    cierre_local = datetime.combine(fecha_dia, time(23, 59, 59), tzinfo=ZONA_BOGOTA)
    return cierre_local.astimezone(_UTC).replace(tzinfo=None)


def fecha_limite_calendario(fecha_limite):
    """Fecha calendario en Colombia para una fecha límite guardada (incluye legado 00:00:00)."""
    if fecha_limite is None:
        return None
    if not isinstance(fecha_limite, datetime):
        return fecha_limite
    if fecha_limite.hour == 0 and fecha_limite.minute == 0 and fecha_limite.second == 0:
        return fecha_limite.date()
    return fecha_local(fecha_limite)


def esta_vencido_en_colombia(plan, ahora=None):
    """Indica si un plan superó su fecha límite respetando el día completo en Colombia."""
    if not plan or not plan.fecha_limite:
        return False
    ahora = ahora or utc_now()
    if (
        isinstance(plan.fecha_limite, datetime)
        and plan.fecha_limite.hour == 0
        and plan.fecha_limite.minute == 0
        and plan.fecha_limite.second == 0
    ):
        return fecha_local(ahora) > plan.fecha_limite.date()
    return plan.fecha_limite < ahora


def es_plan_abierto(plan):
    """Un plan está abierto si sigue vigente y no se ha cumplido ni remitido a comité."""
    if not plan or not plan.vigente:
        return False
    if plan.estado in ('pendiente', 'requiere_ajustes'):
        return True
    return plan.estado == 'vencido' and getattr(plan, 'remision_id', None) is None


def subestado_operativo_plan(plan, hoy_co=None):
    """Clasifica un plan en una única categoría operativa para tarjetas, filtros y gráficos."""
    hoy_co = hoy_co or fecha_local(utc_now())
    if not plan.vigente or plan.estado == 'anulado':
        return 'anulado'
    if plan.estado == 'cumplido':
        return 'cumplido'
    if plan.estado == 'vencido':
        return 'vencido_remitido' if getattr(plan, 'remision_id', None) else 'vencido_sin_remitir'
    if plan.estado == 'requiere_ajustes':
        return 'requiere_ajustes'
    if plan.evidencia_url:
        return 'por_revisar'
    limite = fecha_limite_calendario(plan.fecha_limite)
    if limite is not None and (limite - hoy_co).days <= DIAS_ALERTA_POR_VENCER:
        return 'por_vencer'
    return 'en_curso'


def dias_restantes_plan(plan, hoy_co=None):
    """Días calendario hasta la fecha límite en hora Colombia (negativo si venció)."""
    limite = fecha_limite_calendario(plan.fecha_limite)
    if limite is None:
        return None
    hoy_co = hoy_co or fecha_local(utc_now())
    return (limite - hoy_co).days
