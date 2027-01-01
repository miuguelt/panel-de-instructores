"""Exportaciones Excel (.xlsx) para Plan ENI, EPC, encuesta anónima y bitácoras GFPI-F-147."""

from __future__ import annotations

from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Font

from app.models import Instructor
from app.models.fase3_institucional import ESTADOS_ENI, ESTADOS_EPC, EpcRegistro, PlanEni
from app.services.fase3_institucional import resumen_encuesta_docente
from app.services.fase3_productiva import resumen_etapa_productiva_ficha

MIMETYPE_XLSX = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'


def _construir_xlsx(titulo_hoja: str, encabezados: list[str], filas: list[list]) -> BytesIO:
    wb = Workbook()
    ws = wb.active
    ws.title = titulo_hoja[:31]
    ws.append(encabezados)
    for cell in ws[1]:
        cell.font = Font(bold=True)
    for fila in filas:
        ws.append(fila)
    buffer = BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    return buffer


def exportar_plan_eni_xlsx() -> BytesIO:
    """Exporta metas de formación docente ENI (Res. 309 de 2026, GOR-F-012)."""
    planes = PlanEni.query.order_by(PlanEni.vigencia.desc(), PlanEni.id.desc()).all()
    filas = [
        [
            p.vigencia,
            p.instructor.nombre if p.instructor else p.instructor_id,
            p.curso_titulo,
            p.horas_meta,
            p.horas_cumplidas,
            ESTADOS_ENI.get(p.estado, p.estado),
            p.evidencia_url or '',
        ]
        for p in planes
    ]
    return _construir_xlsx(
        'Plan ENI GOR-F-012',
        ['Vigencia', 'Instructor', 'Curso', 'Horas meta', 'Horas cumplidas', 'Estado', 'Evidencia'],
        filas,
    )


def exportar_epc_xlsx() -> BytesIO:
    """Exporta verificaciones de elementos de protección y calidad (Res. 184 de 2013)."""
    registros = EpcRegistro.query.order_by(EpcRegistro.creado_en.desc()).all()
    filas = [
        [
            r.ficha_id,
            r.elemento,
            r.cantidad,
            ESTADOS_EPC.get(r.estado, r.estado),
            r.responsable or '',
            r.fecha_verificacion.isoformat() if r.fecha_verificacion else '',
            r.observacion or '',
        ]
        for r in registros
    ]
    return _construir_xlsx(
        'Control EPC',
        ['Ficha', 'Elemento', 'Cantidad', 'Estado', 'Responsable', 'Fecha verificación', 'Observación'],
        filas,
    )


def exportar_encuesta_docente_xlsx(periodo: str | None = None) -> BytesIO:
    """Exporta únicamente promedios agregados y anónimos por instructor y periodo."""
    filas_resumen = resumen_encuesta_docente(periodo=periodo)
    instructores = {i.id: i.nombre for i in Instructor.query.all()}
    filas = [
        [
            instructores.get(f['instructor_id'], f['instructor_id']),
            f['periodo'],
            f['respuestas'],
            f['claridad'],
            f['puntualidad'],
            f['acompanamiento'],
            f['promedio_general'],
        ]
        for f in filas_resumen
    ]
    return _construir_xlsx(
        'Encuesta docente',
        ['Instructor', 'Periodo', 'Respuestas', 'Claridad', 'Puntualidad', 'Acompañamiento', 'Promedio'],
        filas,
    )


def exportar_bitacoras_productiva_xlsx(ficha_id: int) -> BytesIO:
    """Exporta resumen de bitácoras GFPI-F-147 y alertas de 18/24 meses por ficha."""
    resumen = resumen_etapa_productiva_ficha(ficha_id)
    filas = [
        [
            row['etapa'].id,
            row['etapa'].etiqueta_alternativa,
            row['aprobadas'],
            row['total_bitacoras'],
            row['alerta']['estado'],
            row['alerta']['mensaje'],
        ]
        for row in resumen
    ]
    return _construir_xlsx(
        'Bitácoras GFPI-F-147',
        ['Etapa ID', 'Alternativa', 'Aprobadas', 'Cargadas', 'Estado alerta', 'Detalle'],
        filas,
    )
