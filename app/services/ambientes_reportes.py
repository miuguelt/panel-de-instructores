"""Exportación en Excel (.xlsx) y PDF de horarios de ambientes y Control de jornada."""

from __future__ import annotations

import io
from datetime import timezone
from typing import Any
from zoneinfo import ZoneInfo

from openpyxl import Workbook

from app.services.reporte_coordinacion import _hoja

_ZONA_BOGOTA = ZoneInfo('America/Bogota')


def _formatear_hora(dt) -> str:
    if dt is None:
        return '—'
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(_ZONA_BOGOTA).strftime('%d/%m/%Y %I:%M %p')


def generar_excel_horarios_ambientes(parrilla: dict[str, Any]) -> bytes:
    """Genera un archivo Excel con la matriz de ocupación, cruces y ambientes libres."""
    columnas = ['Ambiente', 'Sede / Ubicación', 'Tipo', 'Capacidad', 'Estado']
    for col in parrilla['columnas']:
        for _j, j_etiq in parrilla['jornadas_visibles']:
            columnas.append(f"{col['etiqueta']} · {j_etiq}")

    filas = []
    for fila in parrilla['filas']:
        amb = fila['ambiente']
        datos_fila = [
            amb.etiqueta_completa,
            amb.ubicacion_resumen or 'Sin sede',
            amb.tipo_etiqueta,
            amb.capacidad if amb.capacidad is not None else 'Sin definir',
            amb.estado_etiqueta,
        ]
        for celda in fila['celdas']:
            for sj in celda['jornadas']:
                if sj['en_cruce']:
                    texto = 'CRUCE: ' + ' / '.join(ev['etiqueta_corta'] for ev in sj['eventos'])
                elif sj['eventos']:
                    texto = ' / '.join(ev['etiqueta_corta'] for ev in sj['eventos'])
                elif sj['liberado']:
                    texto = 'LIBERADO HOY'
                elif sj['libre']:
                    texto = 'LIBRE'
                else:
                    texto = '—'
                datos_fila.append(texto)
        filas.append(tuple(datos_fila))

    libro = Workbook()
    _hoja(libro, 'Parrilla ambientes', tuple(columnas), filas, primera=True)
    filas_libres = [
        (item['ambiente'].etiqueta_completa, item['ambiente'].ubicacion_resumen or '', item['ambiente'].tipo_etiqueta,
         item['ambiente'].capacidad or '', item['espacios_libres'])
        for item in parrilla['libres_periodo']
    ]
    _hoja(libro, 'Ambientes libres', ('Ambiente', 'Ubicación', 'Tipo', 'Capacidad', 'Espacios libres'), filas_libres)
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()


def generar_pdf_horarios_ambientes(parrilla: dict[str, Any]) -> bytes:
    """Genera un PDF horizontal con el resumen de ocupación, cruces y ambientes libres."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import landscape, letter
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=landscape(letter), rightMargin=28, leftMargin=28, topMargin=32, bottomMargin=32)
    estilos = getSampleStyleSheet()
    elementos = [
        Paragraph(
            f"Ocupación de ambientes ({parrilla['desde']:%d/%m/%Y} al {parrilla['hasta']:%d/%m/%Y})",
            estilos['Title'],
        ),
        Paragraph(
            f"Cruces detectados: {parrilla['total_cruces']} · Ambientes con espacios libres: {len(parrilla['libres_periodo'])}",
            estilos['Normal'],
        ),
        Spacer(1, 12),
    ]
    encabezado = ['Ambiente', 'Ubicación', 'Capacidad'] + [col['etiqueta'] for col in parrilla['columnas']]
    datos_tabla = [encabezado]
    for fila in parrilla['filas']:
        amb = fila['ambiente']
        linea = [amb.etiqueta_completa[:28], (amb.ubicacion_resumen or '—')[:22], str(amb.capacidad or '—')]
        for celda in fila['celdas']:
            resumen_col = []
            for sj in celda['jornadas']:
                if sj['en_cruce']:
                    resumen_col.append(f"{sj['jornada_sigla']}: CRUCE")
                elif sj['eventos']:
                    resumen_col.append(f"{sj['jornada_sigla']}: {sj['eventos'][0]['etiqueta_corta'][:22]}")
                elif sj['libre']:
                    resumen_col.append(f"{sj['jornada_sigla']}: Libre")
            linea.append('\n'.join(resumen_col) or '—')
        datos_tabla.append(linea)

    num_cols = len(encabezado)
    ancho_restante = doc.width - 230
    col_widths = [110, 75, 45] + [ancho_restante / max(num_cols - 3, 1)] * max(num_cols - 3, 0)
    tabla = Table(datos_tabla, colWidths=col_widths, repeatRows=1)
    tabla.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#39A900')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 7),
        ('GRID', (0, 0), (-1, -1), 0.4, colors.HexColor('#CBD5E1')),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#F8FAFC')]),
    ]))
    elementos.append(tabla)
    doc.build(elementos)
    return buffer.getvalue()


def generar_excel_control_jornada(filas: list[dict[str, Any]], resumen: dict[str, Any], titulo_periodo: str) -> bytes:
    """Exporta a Excel el control de jornada con horas exactas de llamado a lista."""
    columnas = (
        'Fecha', 'Ficha', 'Programa', 'Jornada', 'Instructor(es)', 'Ambiente programado',
        'Ambiente real', 'Cambio ambiente', 'Motivo cambio', 'Estado',
        'Hora primer llamado (Colombia)', 'Registrado por', 'Última edición', 'Actualizado por',
        'Asiste', 'Falta', 'Justificadas', 'Tardanza',
    )
    datos = []
    for f in filas:
        conteo = f['conteo'] or {}
        insts = ', '.join(i.nombre for i in f.get('instructores', [])) if 'instructores' in f else (f.get('registrado_por') or '')
        fecha_txt = f['fecha'].strftime('%d/%m/%Y') if f.get('fecha') else titulo_periodo
        datos.append((
            fecha_txt,
            f['ficha'].codigo,
            f['ficha'].nombre_programa,
            f['jornada_etiqueta'],
            insts,
            f['ambiente_programado'],
            f['ambiente_real'],
            'Sí' if f['cambio_ambiente'] else 'No',
            f.get('motivo_cambio') or '',
            f.get('estado_etiqueta', 'Llamada'),
            _formatear_hora(f.get('hora_primer_llamado')),
            f.get('registrado_por') or '',
            _formatear_hora(f.get('hora_ultima_edicion')),
            f.get('actualizado_por') or '',
            conteo.get('asiste', 0),
            conteo.get('falta', 0),
            conteo.get('justificada', 0),
            conteo.get('tardanza', 0),
        ))
    libro = Workbook()
    _hoja(libro, 'Control de jornada', columnas, datos, primera=True)
    resumen_filas = [
        ('Periodo', titulo_periodo),
        ('Total fichas / sesiones', resumen.get('total', len(filas))),
        ('Llamadas registradas', resumen.get('llamadas', len(filas))),
        ('Pendientes', resumen.get('pendientes', 0)),
        ('Cambios de ambiente', resumen.get('cambios_ambiente', 0)),
        ('Cruces detectados', resumen.get('cruces', 0)),
    ]
    _hoja(libro, 'Resumen', ('Indicador', 'Valor'), resumen_filas)
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()


def generar_pdf_control_jornada(filas: list[dict[str, Any]], resumen: dict[str, Any], titulo_periodo: str) -> bytes:
    """Exporta a PDF el control de jornada con horas exactas de llamado a lista."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import landscape, letter
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=landscape(letter), rightMargin=28, leftMargin=28, topMargin=32, bottomMargin=32)
    estilos = getSampleStyleSheet()
    elementos = [
        Paragraph(f'Control de jornada — {titulo_periodo}', estilos['Title']),
        Paragraph(
            f"Total: {resumen.get('total', len(filas))} · Llamadas: {resumen.get('llamadas', len(filas))} · "
            f"Pendientes: {resumen.get('pendientes', 0)} · Cambios de ambiente: {resumen.get('cambios_ambiente', 0)}",
            estilos['Normal'],
        ),
        Spacer(1, 12),
    ]
    datos_tabla = [[
        'Fecha', 'Ficha', 'Jornada', 'Estado', 'Hora primer llamado', 'Registrado por', 'Ambiente programado', 'Ambiente real',
    ]]
    for f in filas:
        fecha_txt = f['fecha'].strftime('%d/%m/%Y') if f.get('fecha') else titulo_periodo
        datos_tabla.append([
            fecha_txt,
            f['ficha'].codigo,
            f['jornada_etiqueta'],
            f.get('estado_etiqueta', 'Llamada'),
            _formatear_hora(f.get('hora_primer_llamado')),
            (f.get('registrado_por') or '—')[:28],
            (f['ambiente_programado'] or '')[:28],
            (f['ambiente_real'] + (' (Cambio)' if f['cambio_ambiente'] else ''))[:28],
        ])
    anchos = [doc.width * p for p in (0.09, 0.09, 0.09, 0.09, 0.16, 0.15, 0.16, 0.17)]
    tabla = Table(datos_tabla, colWidths=anchos, repeatRows=1)
    tabla.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#39A900')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 8),
        ('GRID', (0, 0), (-1, -1), 0.4, colors.HexColor('#CBD5E1')),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#F8FAFC')]),
    ]))
    elementos.append(tabla)
    doc.build(elementos)
    return buffer.getvalue()
