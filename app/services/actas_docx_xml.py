"""Primitivas XML, tipográficas, de subtablas e imágenes para actas Word (.docx)."""

from __future__ import annotations

import copy
import io
import re
from pathlib import Path

import docx
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from PIL import Image

_RE_TITULO_NUM = re.compile(r'^\d+(?:\.\d+)?\.\s+.+')
_RE_SUBINCISO = re.compile(r'^[a-z]\)\s+.+')


def _set_cell_lines(
    cell,
    lineas: list[tuple[str, bool]],
    *,
    font_size_pt: float = 9.5,
) -> None:
    """Reemplaza los párrafos de una celda preservando el estilo base."""
    primer_p = cell.paragraphs[0]
    for p in list(cell.paragraphs[1:]):
        el = p._element
        el.getparent().remove(el)

    primer_p.clear()
    if not lineas:
        return

    for idx, (texto, negrita) in enumerate(lineas):
        p = primer_p if idx == 0 else cell.add_paragraph()
        p.paragraph_format.space_before = Pt(2)
        p.paragraph_format.space_after = Pt(2.5)
        p.paragraph_format.line_spacing = 1.15
        run = p.add_run(texto)
        run.bold = negrita
        run.font.name = 'Arial'
        run.font.size = Pt(font_size_pt)


def _limpiar_celda(cell):
    primer_p = cell.paragraphs[0]
    for p in list(cell.paragraphs[1:]):
        el = p._element
        el.getparent().remove(el)
    primer_p.clear()
    return primer_p


def _escribir_run(
    p,
    texto: str,
    *,
    negrita: bool = False,
    font_size_pt: float = 9.5,
    color: RGBColor | None = None,
):
    run = p.add_run(texto)
    run.bold = negrita
    run.font.name = 'Arial'
    run.font.size = Pt(font_size_pt)
    if color is not None:
        run.font.color.rgb = color
    return run


def _set_cell_rich_lines(
    cell,
    texto: str,
    *,
    font_size_pt: float = 9.5,
    encabezado: str | None = None,
    extras: list[tuple[str, bool]] | None = None,
) -> None:
    """Renderiza texto estructurado con títulos en negrita, viñetas con sangría e interlineado legible."""
    primer_p = _limpiar_celda(cell)
    primero_usado = False

    def _nuevo_p():
        nonlocal primero_usado
        if not primero_usado:
            primero_usado = True
            return primer_p
        return cell.add_paragraph()

    if encabezado:
        p = _nuevo_p()
        p.paragraph_format.space_before = Pt(2)
        p.paragraph_format.space_after = Pt(4)
        p.paragraph_format.line_spacing = 1.15
        p.paragraph_format.keep_with_next = True
        _escribir_run(p, encabezado, negrita=True, font_size_pt=font_size_pt, color=RGBColor(0x11, 0x18, 0x27))

    lineas = [ln.rstrip() for ln in (texto or '').splitlines()]
    if not any(lineas) and not encabezado and not extras:
        return

    for raw in lineas:
        limpia = raw.strip()
        if not limpia:
            continue

        p = _nuevo_p()
        p.paragraph_format.line_spacing = 1.15

        if _RE_TITULO_NUM.match(limpia) and len(limpia) <= 130:
            p.paragraph_format.space_before = Pt(7 if primero_usado else 2)
            p.paragraph_format.space_after = Pt(3)
            p.paragraph_format.keep_with_next = True
            _escribir_run(p, limpia, negrita=True, font_size_pt=font_size_pt, color=RGBColor(0x11, 0x18, 0x27))
        elif raw.startswith('  - ') or raw.startswith('    -') or _RE_SUBINCISO.match(limpia):
            p.paragraph_format.left_indent = Inches(0.36)
            p.paragraph_format.first_line_indent = Inches(-0.14)
            p.paragraph_format.space_before = Pt(1)
            p.paragraph_format.space_after = Pt(2.5)
            _escribir_run(p, limpia, negrita=False, font_size_pt=font_size_pt)
        elif limpia.startswith('• ') or limpia.startswith('- '):
            p.paragraph_format.left_indent = Inches(0.22)
            p.paragraph_format.first_line_indent = Inches(-0.14)
            p.paragraph_format.space_before = Pt(1.5)
            p.paragraph_format.space_after = Pt(2.5)
            idx_sep = limpia.find(':')
            if 2 < idx_sep <= 55:
                _escribir_run(p, limpia[: idx_sep + 1], negrita=True, font_size_pt=font_size_pt)
                _escribir_run(p, limpia[idx_sep + 1 :], negrita=False, font_size_pt=font_size_pt)
            else:
                _escribir_run(p, limpia, negrita=False, font_size_pt=font_size_pt)
        else:
            p.paragraph_format.space_before = Pt(1.5)
            p.paragraph_format.space_after = Pt(4)
            _escribir_run(p, limpia, negrita=False, font_size_pt=font_size_pt)

    if extras:
        for txt_extra, negrita in extras:
            p = _nuevo_p()
            p.paragraph_format.line_spacing = 1.15
            p.paragraph_format.space_before = Pt(6 if negrita else 1.5)
            p.paragraph_format.space_after = Pt(2.5)
            if negrita:
                p.paragraph_format.keep_with_next = True
            _escribir_run(p, txt_extra, negrita=negrita, font_size_pt=font_size_pt)


def _aplicar_sombreado_celda(cell, hex_color: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement('w:shd')
    shd.set(qn('w:val'), 'clear')
    shd.set(qn('w:color'), 'auto')
    shd.set(qn('w:fill'), hex_color)
    tc_pr.append(shd)


def _aplicar_margenes_celda(cell, *, top: int = 65, bottom: int = 65, left: int = 100, right: int = 100) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    mar = OxmlElement('w:tcMar')
    for lado, val in (('top', top), ('bottom', bottom), ('left', left), ('right', right)):
        el = OxmlElement(f'w:{lado}')
        el.set(qn('w:w'), str(val))
        el.set(qn('w:type'), 'dxa')
        mar.append(el)
    tc_pr.append(mar)


def _aplicar_bordes_subtabla(subtabla) -> None:
    tbl_pr = subtabla._tbl.tblPr
    borders = OxmlElement('w:tblBorders')
    for lado in ('top', 'left', 'bottom', 'right', 'insideH', 'insideV'):
        el = OxmlElement(f'w:{lado}')
        el.set(qn('w:val'), 'single')
        el.set(qn('w:sz'), '4')
        el.set(qn('w:space'), '0')
        el.set(qn('w:color'), '9CA3AF')
        borders.append(el)
    tbl_pr.append(borders)


def _marcar_fila_subtabla(row, *, es_encabezado: bool = False) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    tr_pr.append(OxmlElement('w:cantSplit'))
    if es_encabezado:
        tr_pr.append(OxmlElement('w:tblHeader'))


def _agregar_tabla_embebida(
    cell,
    titulo: str,
    encabezados: list[str],
    filas: list[list[str]],
    col_widths_in: list[float],
    *,
    center_cols: tuple[int, ...] = (),
) -> None:
    """Inserta una subtabla formateada con encabezado SENA y filas legibles dentro de una celda."""
    if not filas:
        return

    p_tit = cell.add_paragraph()
    p_tit.paragraph_format.space_before = Pt(8)
    p_tit.paragraph_format.space_after = Pt(3)
    p_tit.paragraph_format.keep_with_next = True
    _escribir_run(p_tit, titulo, negrita=True, font_size_pt=9.5, color=RGBColor(0x11, 0x18, 0x27))

    sub = cell.add_table(rows=1 + len(filas), cols=len(encabezados))
    sub.alignment = WD_TABLE_ALIGNMENT.CENTER
    sub.autofit = False
    _aplicar_bordes_subtabla(sub)

    hdr_row = sub.rows[0]
    _marcar_fila_subtabla(hdr_row, es_encabezado=True)
    for col_idx, texto_hdr in enumerate(encabezados):
        c = hdr_row.cells[col_idx]
        c.width = Inches(col_widths_in[col_idx])
        _aplicar_sombreado_celda(c, 'E8F3EA')
        _aplicar_margenes_celda(c, top=75, bottom=75, left=90, right=90)
        p = c.paragraphs[0]
        p.paragraph_format.space_before = Pt(1)
        p.paragraph_format.space_after = Pt(1)
        p.paragraph_format.line_spacing = 1.1
        if col_idx in center_cols:
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _escribir_run(p, texto_hdr, negrita=True, font_size_pt=8.5, color=RGBColor(0x14, 0x53, 0x2D))

    for row_idx, valores in enumerate(filas):
        row = sub.rows[row_idx + 1]
        _marcar_fila_subtabla(row, es_encabezado=False)
        fondo = 'F9FAFB' if row_idx % 2 == 1 else 'FFFFFF'
        for col_idx, val in enumerate(valores):
            c = row.cells[col_idx]
            c.width = Inches(col_widths_in[col_idx])
            _aplicar_sombreado_celda(c, fondo)
            _aplicar_margenes_celda(c, top=60, bottom=60, left=90, right=90)
            p = c.paragraphs[0]
            p.paragraph_format.space_before = Pt(1)
            p.paragraph_format.space_after = Pt(1)
            p.paragraph_format.line_spacing = 1.15
            if col_idx in center_cols:
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            _escribir_run(p, str(val or ''), negrita=False, font_size_pt=8.5)

    p_fin = cell.add_paragraph()
    p_fin.paragraph_format.space_before = Pt(2)
    p_fin.paragraph_format.space_after = Pt(2)


def _agregar_texto(cell, texto: str, *, negrita: bool = False, font_size_pt: float = 9.5) -> None:
    p = cell.add_paragraph()
    p.paragraph_format.space_before = Pt(1)
    p.paragraph_format.space_after = Pt(2)
    run = p.add_run(texto)
    run.bold = negrita
    run.font.name = 'Arial'
    run.font.size = Pt(font_size_pt)


def _insertar_imagen_en_celda(
    cell,
    ruta_imagen: Path,
    *,
    max_width_in: float,
    max_height_in: float | None = None,
) -> bool:
    """Inserta una imagen PNG/JPG en una celda respetando dimensiones seguras."""
    if not ruta_imagen or not ruta_imagen.is_file():
        return False
    try:
        with Image.open(ruta_imagen) as img:
            ancho_px, alto_px = img.size
            if ancho_px <= 0 or alto_px <= 0:
                return False
            buffer = io.BytesIO()
            fmt = 'PNG' if img.format not in ('JPEG', 'PNG') else img.format
            img.convert('RGBA' if fmt == 'PNG' else 'RGB').save(buffer, format=fmt)
            buffer.seek(0)
    except Exception:
        return False

    ancho_in = max_width_in
    if max_height_in:
        ratio = alto_px / ancho_px
        if ancho_in * ratio > max_height_in:
            ancho_in = max(0.35, max_height_in / ratio)

    p = cell.add_paragraph()
    p.paragraph_format.space_before = Pt(2)
    p.paragraph_format.space_after = Pt(2)
    p.add_run().add_picture(buffer, width=Inches(ancho_in))
    return True


def _eliminar_instrucciones(doc: docx.Document) -> None:
    """Elimina los párrafos y la tabla final de instrucciones del formato GOR-F-084."""
    if len(doc.tables) > 1:
        tbl_instr = doc.tables[1]._element
        tbl_instr.getparent().remove(tbl_instr)

    eliminar = False
    for idx, p in enumerate(list(doc.paragraphs)):
        txt = (p.text or '').strip()
        if txt.startswith('Instrucciones'):
            eliminar = True
        if eliminar or (not txt and idx >= 2):
            el = p._element
            parent = el.getparent()
            if parent is not None:
                parent.remove(el)


def _clonar_filas_si_faltan(tabla, indice_plantilla: int, cantidad_necesaria: int, cantidad_base: int) -> None:
    """Clona la fila plantilla en XML conservando bordes, anchos y celdas combinadas."""
    if cantidad_necesaria <= cantidad_base:
        return
    tr_plantilla = tabla.rows[indice_plantilla]._tr
    ultimo_tr = tr_plantilla
    for _ in range(cantidad_necesaria - cantidad_base):
        nuevo_tr = copy.deepcopy(tr_plantilla)
        ultimo_tr.addnext(nuevo_tr)
        ultimo_tr = nuevo_tr
