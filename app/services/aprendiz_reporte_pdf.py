"""Generación del reporte académico en PDF para el aprendiz."""

from __future__ import annotations

import io

from flask import send_file
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.helpers import strip_document_id


def _tabla_estilo(header_bg, header_fg=colors.white, alt_bg='#f9f9f9', font_size=10, left_col0=False):
    reglas = [
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor(header_bg)),
        ('TEXTCOLOR', (0, 0), (-1, 0), header_fg),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), font_size),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#dddddd')),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor(alt_bg)]),
    ]
    if left_col0:
        reglas.append(('ALIGN', (0, 1), (0, -1), 'LEFT'))
    return TableStyle(reglas)


def generar_pdf_reporte_aprendiz(
    ficha, aprendiz, total_sesiones, total_faltas,
    faltas_justificadas, faltas_no_justificadas, pct_asistencia,
    nivel_alerta, tareas_estado, stats_juicios=None,
    competencias_lista=None, otorgamientos=None,
):
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=letter, rightMargin=40, leftMargin=40, topMargin=40, bottomMargin=40)
    styles = getSampleStyleSheet()
    styles['Title'].alignment = TA_CENTER
    styles['Normal'].alignment = TA_CENTER
    styles['Heading2'].alignment = TA_CENTER
    style_rap = ParagraphStyle('RAP', parent=styles['Normal'], alignment=TA_LEFT, fontSize=9, spaceAfter=4, leftIndent=10)
    style_comp_label = ParagraphStyle('CompLabel', parent=styles['Normal'], alignment=TA_LEFT, fontSize=10, spaceAfter=2, spaceBefore=8)
    elements = [
        Paragraph(f'Reporte Académico - {aprendiz.nombre} {aprendiz.apellidos}', styles['Title']),
        Paragraph(f'Ficha: {ficha.codigo} - {ficha.nombre_programa}', styles['Normal']),
        Spacer(1, 12),
        Paragraph('Resumen de Asistencia', styles['Heading2']),
    ]

    ancho_util = doc.width
    t_asistencia = Table(
        [
            ['Total Sesiones', 'Faltas Injustificadas', 'Faltas Justificadas', '% Asistencia', 'Alerta'],
            [str(total_sesiones), str(faltas_no_justificadas), str(faltas_justificadas), f'{pct_asistencia:.1f}%', nivel_alerta],
        ],
        colWidths=[ancho_util * 0.2] * 5,
        hAlign='CENTER',
    )
    t_asistencia.setStyle(_tabla_estilo('#39A900'))
    elements.extend([t_asistencia, Spacer(1, 20), Paragraph('Estado de Tareas', styles['Heading2'])])

    if tareas_estado:
        datos_tareas = [['Tarea', 'Estado', 'Calificación']] + [
            [t['tarea'], t['estado'], str(t['calificacion'])] for t in tareas_estado
        ]
        t_tareas = Table(datos_tareas, colWidths=[ancho_util * 0.5, ancho_util * 0.25, ancho_util * 0.25], hAlign='CENTER')
        t_tareas.setStyle(_tabla_estilo('#39A900'))
        elements.append(t_tareas)
    else:
        elements.append(Paragraph('No hay tareas registradas.', styles['Normal']))
    elements.append(Spacer(1, 20))

    if stats_juicios and stats_juicios['total'] > 0:
        elements.append(Paragraph('Juicios Evaluativos', styles['Heading2']))
        t_juicios = Table(
            [['Total Juicios', 'Aprobados', '% Global'],
             [str(stats_juicios['total']), str(stats_juicios['aprobados']), f"{stats_juicios['pct_total']}%"]],
            colWidths=[ancho_util * 0.33] * 3,
            hAlign='CENTER',
        )
        t_juicios.setStyle(_tabla_estilo('#4f46e5'))
        elements.extend([t_juicios, Spacer(1, 8)])

        datos_desglose = [['Tipo', 'Aprobados', 'Total', '%']]
        for label, key in (('Técnica', 'tecnica'), ('Transversal', 'transversal'), ('Inglés', 'ingles')):
            total = stats_juicios.get(key, 0)
            if total > 0:
                datos_desglose.append([label, str(stats_juicios.get(f'{key}_aprobada', 0)), str(total), f"{stats_juicios.get(f'pct_{key}', 0)}%"])
        if len(datos_desglose) > 1:
            t_desglose = Table(datos_desglose, colWidths=[ancho_util * 0.25] * 4, hAlign='CENTER')
            t_desglose.setStyle(_tabla_estilo('#e0e7ff', header_fg=colors.HexColor('#3730a3'), alt_bg='#f8faff', font_size=9))
            elements.append(t_desglose)
        elements.append(Spacer(1, 16))

        if competencias_lista:
            elements.append(Paragraph('Detalle por Competencia', styles['Heading2']))
            for comp in competencias_lista:
                pct_comp = round(comp['aprobados'] / comp['total'] * 100) if comp['total'] > 0 else 0
                estado_label = 'Completada' if pct_comp == 100 else ('En Progreso' if pct_comp > 0 else 'Pendiente')
                tipo_tag = {'tecnica': 'Técnica', 'transversal': 'Transversal', 'ingles': 'Inglés'}.get(comp['tipo'], comp['tipo'])
                elements.append(Paragraph(
                    f'<b>{comp["nombre"]}</b>  |  {tipo_tag}  |  {comp["aprobados"]}/{comp["total"]} RAPs ({pct_comp}%)  |  {estado_label}',
                    style_comp_label,
                ))
                rap_data = [['Resultado de Aprendizaje', 'Juicio', 'Fecha', 'Evaluador']] + [
                    [Paragraph(rap['rap'], style_rap), rap['juicio'], rap['fecha'], strip_document_id(rap['evaluador'])]
                    for rap in comp['raps']
                ]
                t_rap = Table(rap_data, colWidths=[ancho_util * 0.30, ancho_util * 0.20, ancho_util * 0.15, ancho_util * 0.35], hAlign='CENTER')
                t_rap.setStyle(_tabla_estilo('#f0fdf4', header_fg=colors.HexColor('#166534'), alt_bg='#fafafa', font_size=8, left_col0=True))
                elements.extend([t_rap, Spacer(1, 8)])

    if otorgamientos:
        elements.append(Paragraph('Logros y Reconocimientos', styles['Heading2']))
        logros_data = [['Insignia', 'Descripción', 'Fecha']] + [
            [f'{o.insignia.icono} {o.insignia.nombre}', o.insignia.descripcion,
             o.fecha_obtencion.strftime('%d/%m/%Y') if o.fecha_obtencion else '-']
            for o in otorgamientos
        ]
        t_logros = Table(logros_data, colWidths=[ancho_util * 0.25, ancho_util * 0.50, ancho_util * 0.25], hAlign='CENTER')
        t_logros.setStyle(_tabla_estilo('#fef3c7', header_fg=colors.HexColor('#92400e'), alt_bg='#fffbeb', font_size=9))
        elements.append(t_logros)

    doc.build(elements)
    buffer.seek(0)
    return send_file(buffer, mimetype='application/pdf', as_attachment=True, download_name=f'reporte_{ficha.codigo}.pdf')
