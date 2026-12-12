"""Generación de constancia PDF para un plan de mejoramiento (Acuerdo 009 de 2024)."""

import io
from xml.sax.saxutils import escape

from app.services.debido_proceso import ETIQUETAS_FASE
from app.services.seguimiento_planes import ESTADOS_PLAN


def generar_constancia_plan_pdf(ficha, plan, llamados_previos=None):
    """Genera un documento PDF con los compromisos, evidencias y firmas del plan."""
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    salida = io.BytesIO()
    doc = SimpleDocTemplate(salida, pagesize=letter, rightMargin=42, leftMargin=42, topMargin=40, bottomMargin=40)
    estilos = getSampleStyleSheet()
    estilos['Title'].alignment = TA_CENTER
    estilos['Normal'].alignment = TA_CENTER
    estilos['Italic'].alignment = TA_CENTER
    celda = ParagraphStyle('celda_plan', parent=estilos['Normal'], fontSize=9, leading=12)

    from app.services.planes_estrategia import (
        MODALIDADES_CIERRE,
        TIPOS_PLAN,
        fecha_limite_calendario,
    )

    aprendiz = plan.aprendiz
    fase_etiqueta = ETIQUETAS_FASE.get(plan.fase, 'No especificada') if plan.fase else 'No especificada'
    estado_etiqueta = ESTADOS_PLAN.get(plan.estado, plan.estado)
    tipo_clave = getattr(plan, 'tipo', None) or 'academico'
    tipo_etiqueta = TIPOS_PLAN.get(tipo_clave, 'Académico')
    modalidad_clave = getattr(plan, 'modalidad_cierre', None) or 'evidencia_digital'
    modalidad_etiqueta = MODALIDADES_CIERRE.get(modalidad_clave, 'Evidencia digital del aprendiz')
    limite_cal = fecha_limite_calendario(plan.fecha_limite)
    ancho = doc.width

    elementos = [
        Paragraph('Constancia de Plan de Mejoramiento', estilos['Title']),
        Paragraph(f'Ficha {escape(str(ficha.codigo))} · {escape(ficha.nombre_programa or "")}', estilos['Normal']),
        Spacer(1, 8),
        Paragraph(
            f'Acuerdo 009 de 2024 — Art. 46 ({escape(tipo_etiqueta)}, máximo 20 días calendario) y Art. 50 (debido proceso)',
            estilos['Italic'],
        ),
        Spacer(1, 14),
    ]

    datos = [
        ['Campo', 'Detalle'],
        ['Aprendiz', Paragraph(escape(f'{aprendiz.nombre_completo} ({aprendiz.tipo_documento} {aprendiz.documento})'), celda)],
        ['Tipo y verificación', Paragraph(escape(f'{tipo_etiqueta} · {modalidad_etiqueta}'), celda)],
        ['Estado actual', Paragraph(escape(estado_etiqueta), celda)],
        ['Fase del proyecto', Paragraph(escape(fase_etiqueta), celda)],
        ['Fecha de creación', plan.fecha_creacion.strftime('%d/%m/%Y')],
        ['Fecha límite', limite_cal.strftime('%d/%m/%Y') if limite_cal else 'Sin fecha límite'],
    ]
    if plan.tarea:
        datos.append(['Evidencia origen', Paragraph(escape(plan.tarea.titulo), celda)])
    if llamados_previos is not None:
        llamados_tipo = [ll for ll in llamados_previos if ll.tipo == tipo_clave]
        datos.append(['Llamados previos vigentes', f'{len(llamados_tipo)} ({tipo_etiqueta.lower()})'])
    if getattr(plan, 'acuse_aprendiz_en', None):
        datos.append(['Conocimiento del aprendiz', f"Confirmado el {plan.acuse_aprendiz_en.strftime('%d/%m/%Y %H:%M')}"])
    else:
        datos.append(['Conocimiento del aprendiz', 'Pendiente de confirmación en plataforma'])

    tabla = Table(datos, colWidths=[ancho * 0.32, ancho * 0.68], repeatRows=1)
    tabla.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#15803D')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#C4DEC9')),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#F6FBF7')]),
    ]))
    elementos.extend([tabla, Spacer(1, 14)])

    elementos.append(Paragraph('<b>Actividades y compromisos acordados</b>', celda))
    elementos.append(Spacer(1, 4))
    elementos.append(Paragraph(escape(plan.actividades).replace('\n', '<br/>'), celda))
    elementos.append(Spacer(1, 10))

    if getattr(plan, 'criterios_evaluacion', None):
        elementos.append(Paragraph('<b>Criterios de evaluación y evidencias esperadas</b>', celda))
        elementos.append(Paragraph(escape(plan.criterios_evaluacion).replace('\n', '<br/>'), celda))
        elementos.append(Spacer(1, 8))

    if getattr(plan, 'motivo_excepcion_llamados', None):
        elementos.append(Paragraph('<b>Motivo de excepción (sin dos llamados previos completos)</b>', celda))
        elementos.append(Paragraph(escape(plan.motivo_excepcion_llamados).replace('\n', '<br/>'), celda))
        elementos.append(Spacer(1, 8))

    if getattr(plan, 'observacion_concertacion_aprendiz', None):
        elementos.append(Paragraph('<b>Observaciones de concertación / descargos del aprendiz</b>', celda))
        elementos.append(Paragraph(escape(plan.observacion_concertacion_aprendiz).replace('\n', '<br/>'), celda))
        elementos.append(Spacer(1, 8))

    if plan.observaciones_aprendiz:
        elementos.append(Paragraph('<b>Observaciones de entrega del aprendiz</b>', celda))
        elementos.append(Paragraph(escape(plan.observaciones_aprendiz).replace('\n', '<br/>'), celda))
        elementos.append(Spacer(1, 8))

    if plan.observaciones_instructor:
        elementos.append(Paragraph('<b>Observaciones de seguimiento del instructor</b>', celda))
        elementos.append(Paragraph(escape(plan.observaciones_instructor).replace('\n', '<br/>'), celda))
        elementos.append(Spacer(1, 8))

    if plan.motivo_anulacion:
        elementos.append(Paragraph('<b>Motivo de anulación</b>', celda))
        elementos.append(Paragraph(escape(plan.motivo_anulacion), celda))
        elementos.append(Spacer(1, 8))

    elementos.append(Spacer(1, 24))
    firmas = Table(
        [
            ['______________________________', '______________________________'],
            ['Firma del instructor', 'Firma del aprendiz'],
        ],
        colWidths=[ancho * 0.5, ancho * 0.5],
        hAlign='CENTER',
    )
    firmas.setStyle(TableStyle([
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('TOPPADDING', (0, 0), (-1, -1), 6),
    ]))
    elementos.append(firmas)
    doc.build(elementos)
    salida.seek(0)
    return salida
