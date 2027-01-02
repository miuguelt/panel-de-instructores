"""Paquete ejecutivo consolidado (Excel 5 hojas, PDF ReportLab offline y correo semanal)."""

from __future__ import annotations

import io
from datetime import date
from typing import Any

from openpyxl import Workbook
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app import db
from app.helpers import fecha_hoy_colombia
from app.models.alertas import Notificacion
from app.models.instructor import Instructor, ROLES_COORDINACION
from app.services.alertas_notificaciones import registrar_notificacion
from app.services.centro_historicos import evaluar_metas_centro
from app.services.correos import encolar_correo
from app.services.desempeno_docente import construir_reporte_docente_integral
from app.services.permisos import fichas_en_alcance
from app.services.reporte_coordinacion import _hoja
from app.services.torre_control import construir_torre_control
from app.services.torre_panoramica import (
    construir_cumplimiento_documental,
    construir_panorama_productiva_tyt,
    construir_salud_academica,
)


def _recopilar_datos_ejecutivos(usuario, hoy: date, filtros: dict | None, ver_todo: bool) -> dict[str, Any]:
    fichas = fichas_en_alcance(usuario, ver_todo=ver_todo, filtros=filtros)
    return {
        'fecha': hoy,
        'torre': construir_torre_control(hoy=hoy, usuario=usuario, filtros=filtros, ver_todo=ver_todo),
        'salud': construir_salud_academica(fichas, hoy=hoy),
        'productiva': construir_panorama_productiva_tyt(fichas, hoy=hoy),
        'documental': construir_cumplimiento_documental(fichas, hoy=hoy),
        'docentes': construir_reporte_docente_integral(hoy.year, hoy.month, hoy=hoy),
        'metas': evaluar_metas_centro(hoy.year, fichas=fichas, hoy=hoy, usuario=usuario),
    }


def construir_paquete_ejecutivo_xlsx(
    usuario,
    hoy: date | None = None,
    filtros: dict | None = None,
    ver_todo: bool = False,
) -> bytes:
    """Genera libro Excel consolidado con 5 hojas directivas."""
    fecha_ref = hoy or fecha_hoy_colombia()
    d = _recopilar_datos_ejecutivos(usuario, fecha_ref, filtros, ver_todo)
    libro = Workbook()

    # Hoja 1: Resumen y metas
    res_rows = [
        ('Fecha de corte', fecha_ref.strftime('%d/%m/%Y'), '—'),
        ('Fichas activas', d['torre']['capa_ejecutiva']['fichas_activas'], '—'),
        ('Aprendices activos', d['torre']['capa_ejecutiva']['aprendices_activos'], '—'),
        ('Alertas rojas', d['torre']['capa_riesgo']['alertas_rojas'], '—'),
        ('Remisiones vencidas', d['torre']['capa_riesgo']['remisiones_vencidas'], '—'),
    ] + [
        (m['etiqueta'], m['real'] if m['real'] is not None else 'Sin datos', m['meta'].valor_meta)
        for m in d['metas']
    ]
    _hoja(libro, 'Resumen y metas', ('Indicador', 'Valor actual', 'Meta'), res_rows, primera=True)

    # Hoja 2: Salud académica
    sal_rows = [
        (
            r['ficha'].codigo, r['ficha'].nombre_programa, r['semaforo_etiqueta'],
            r['pct_tiempo'] if r['pct_tiempo'] is not None else 'Sin datos',
            r['pct_raps'] if r['pct_raps'] is not None else 'Sin datos',
            r['pct_asistencia'] if r['pct_asistencia'] is not None else 'Sin datos',
            r['tasa_retencion'] if r['tasa_retencion'] is not None else 'Sin datos',
            r['tasa_desercion'] if r['tasa_desercion'] is not None else 'Sin datos',
        )
        for r in d['salud']['filas']
    ]
    _hoja(libro, 'Salud académica', ('Ficha', 'Programa', 'Semáforo', 'Tiempo %', 'RAPs %', 'Asistencia %', 'Retención %', 'Bajas %'), sal_rows)

    # Hoja 3: Productiva y TyT
    prod_rows = [
        (p['ficha'].codigo, p['fin_lectiva'].strftime('%d/%m/%Y'), p['ventana'], p['sin_aval'], p['activos'])
        for p in d['productiva']['proximas_lectiva']
    ]
    _hoja(libro, 'Productiva y TyT', ('Ficha', 'Fin lectivo', 'Ventana', 'Sin aval', 'Activos'), prod_rows)

    # Hoja 4: Documental
    doc_rows = [
        (r['ficha'].codigo, r['cumplidos'], r['total'], r['porcentaje'], ', '.join(x['nombre'] for x in r['faltantes']) or 'Completo')
        for r in d['documental']['filas']
    ]
    _hoja(libro, 'Cumplimiento documental', ('Ficha', 'Cumplidos', 'Total', 'Avance %', 'Faltantes'), doc_rows)

    # Hoja 5: Desempeño docente
    prof_rows = [
        (
            f['instructor'].nombre, f['instructor'].vinculacion_etiqueta,
            f['ejecutadas'], f['pactadas'], f['entregas_fuera_sla'],
            f['sofia_al_dia_pct'] if f['sofia_al_dia_pct'] is not None else 'Sin datos',
        )
        for f in d['docentes']['filas']
    ]
    _hoja(libro, 'Desempeño docente', ('Instructor', 'Vinculación', 'Ejecutadas h', 'Pactadas h', 'Fuera SLA', 'SOFIA %'), prof_rows)

    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()


def construir_reporte_ejecutivo_pdf(
    usuario,
    hoy: date | None = None,
    filtros: dict | None = None,
    ver_todo: bool = False,
) -> bytes:
    """Genera informe ejecutivo PDF 100 % offline con ReportLab."""
    fecha_ref = hoy or fecha_hoy_colombia()
    d = _recopilar_datos_ejecutivos(usuario, fecha_ref, filtros, ver_todo)
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=letter, rightMargin=36, leftMargin=36, topMargin=36, bottomMargin=36)
    styles = getSampleStyleSheet()
    elementos = [
        Paragraph('SENA Control - Informe Ejecutivo del Centro', styles['Title']),
        Paragraph(f'Fecha de corte: {fecha_ref:%d/%m/%Y}', styles['Normal']),
        Spacer(1, 14),
        Paragraph('1. Resumen panorámico', styles['Heading2']),
    ]
    tabla_res = Table([
        ['Indicador', 'Valor'],
        ['Fichas activas', str(d['torre']['capa_ejecutiva']['fichas_activas'])],
        ['Aprendices activos', str(d['torre']['capa_ejecutiva']['aprendices_activos'])],
        ['Alertas rojas', str(d['torre']['capa_riesgo']['alertas_rojas'])],
        ['Remisiones vencidas', str(d['torre']['capa_riesgo']['remisiones_vencidas'])],
        ['Cumplimiento documental promedio', f"{d['documental']['resumen']['promedio_pct']}%" if d['documental']['resumen']['promedio_pct'] is not None else 'Sin datos'],
        ['Retención global', f"{d['salud']['resumen']['tasa_retencion']}%" if d['salud']['resumen']['tasa_retencion'] is not None else 'Sin datos'],
    ], colWidths=[280, 180])
    tabla_res.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#10522B')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
        ('FONTSIZE', (0, 0), (-1, -1), 9),
    ]))
    elementos.extend([tabla_res, Spacer(1, 14)])

    if d['metas']:
        elementos.append(Paragraph('2. Metas institucionales vs. Real', styles['Heading2']))
        filas_m = [['Indicador', 'Real', 'Meta', 'Cumplimiento']] + [
            [
                m['etiqueta'],
                f"{m['real']}%" if m['real'] is not None else 'Sin datos',
                f"{m['meta'].valor_meta}%",
                f"{m['porcentaje_cumplimiento']}%" if m['porcentaje_cumplimiento'] is not None else 'Sin datos',
            ]
            for m in d['metas']
        ]
        t_m = Table(filas_m, colWidths=[200, 90, 80, 90])
        t_m.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#39A900')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
            ('FONTSIZE', (0, 0), (-1, -1), 9),
        ]))
        elementos.append(t_m)

    doc.build(elementos)
    return buffer.getvalue()


def enviar_resumen_ejecutivo_semanal(hoy: date | None = None) -> int:
    """Genera notificación idempotente semanal y encola correo ejecutivo para directivos."""
    fecha_ref = hoy or fecha_hoy_colombia()
    iso = fecha_ref.isocalendar()
    clave = f'resumen-semanal:{iso.year}-S{iso.week:02d}'
    directivos = Instructor.query.filter(
        Instructor.activo.is_(True),
        Instructor.rol.in_(ROLES_COORDINACION),
    ).all()
    enviados = 0
    for user in directivos:
        existe = Notificacion.query.filter_by(
            destinatario_tipo='instructor', destinatario_id=user.id, clave=clave,
        ).first()
        if existe is not None:
            continue
        torre = construir_torre_control(hoy=fecha_ref, usuario=user)
        cuerpo = (
            f"Resumen ejecutivo semanal ({fecha_ref:%d/%m/%Y}): "
            f"{torre['capa_ejecutiva']['fichas_activas']} fichas activas, "
            f"{torre['capa_riesgo']['alertas_rojas']} alertas rojas, "
            f"{torre['capa_riesgo']['remisiones_vencidas']} remisiones vencidas, "
            f"{torre['capa_trazabilidad']['fichas_desactualizadas']} fichas con SOFIA > 15 d."
        )
        registrar_notificacion(
            'instructor', user.id, cuerpo, 'general', clave,
            url='/coordinacion/?tab=metas', enviar_correo=False,
        )
        encolar_correo(user.correo, f'Resumen ejecutivo semanal SENA Control ({iso.year}-S{iso.week:02d})', cuerpo, origen='resumen_semanal')
        enviados += 1
    if enviados:
        db.session.commit()
    return enviados
