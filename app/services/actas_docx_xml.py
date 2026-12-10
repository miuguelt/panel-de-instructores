"""Primitivas XML de tablas, subtablas, imágenes y plantilla para actas Word (.docx)."""

from __future__ import annotations

import copy
import io
from pathlib import Path

import docx
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt
from PIL import Image

from app.services.actas_docx_texto import (
    COLOR_TITULO_OSCURO,
    COLOR_VERDE_SENA,
    _escribir_run,
)


def _aplicar_sombreado_celda(cell, hex_color: str) -> None:
    """Aplica color de fondo OOXML a una celda."""
    tc_pr = cell._tc.get_or_add_tcPr()
    for prev in tc_pr.findall(qn('w:shd')):
        tc_pr.remove(prev)
    shd = OxmlElement('w:shd')
    shd.set(qn('w:val'), 'clear')
    shd.set(qn('w:color'), 'auto')
    shd.set(qn('w:fill'), hex_color)
    tc_pr.append(shd)


def _aplicar_margenes_celda(cell, *, top: int = 65, bottom: int = 65, left: int = 100, right: int = 100) -> None:
    """Define márgenes internos en dxa para una celda Word."""
    tc_pr = cell._tc.get_or_add_tcPr()
    for prev in tc_pr.findall(qn('w:tcMar')):
        tc_pr.remove(prev)
    mar = OxmlElement('w:tcMar')
    for lado, val in (('top', top), ('bottom', bottom), ('left', left), ('right', right)):
        el = OxmlElement(f'w:{lado}')
        el.set(qn('w:w'), str(val))
        el.set(qn('w:type'), 'dxa')
        mar.append(el)
    tc_pr.append(mar)


def _ajustar_altura_fila(row, val_dxa: int | None, rule: str = 'atLeast') -> None:
    """Normaliza ``w:trHeight`` de una fila; si ``val_dxa`` es ``None``, deja altura automática."""
    tr_pr = row._tr.get_or_add_trPr()
    for prev in tr_pr.findall(qn('w:trHeight')):
        tr_pr.remove(prev)
    if val_dxa is not None:
        h = OxmlElement('w:trHeight')
        h.set(qn('w:val'), str(val_dxa))
        h.set(qn('w:hRule'), rule)
        tr_pr.append(h)


def _fijar_ancho_celda_dxa(cell, width_dxa: int) -> None:
    """Fija ``w:tcW`` explícito en dxa para respetar el ancho de columna."""
    tc_pr = cell._tc.get_or_add_tcPr()
    for prev in tc_pr.findall(qn('w:tcW')):
        tc_pr.remove(prev)
    tc_w = OxmlElement('w:tcW')
    tc_w.set(qn('w:w'), str(width_dxa))
    tc_w.set(qn('w:type'), 'dxa')
    tc_pr.append(tc_w)


def _configurar_subtabla_fija(subtabla, col_widths_dxa: list[int]) -> None:
    """Configura bordes, ancho total en dxa y diseño fijo para una subtabla embebida."""
    tbl_pr = subtabla._tbl.tblPr
    for tag in ('w:tblW', 'w:tblLayout', 'w:tblBorders'):
        for prev in tbl_pr.findall(qn(tag)):
            tbl_pr.remove(prev)

    tbl_w = OxmlElement('w:tblW')
    tbl_w.set(qn('w:w'), str(sum(col_widths_dxa)))
    tbl_w.set(qn('w:type'), 'dxa')
    tbl_pr.append(tbl_w)

    layout = OxmlElement('w:tblLayout')
    layout.set(qn('w:type'), 'fixed')
    tbl_pr.append(layout)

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
    """Impide partir filas de subtabla y repite el encabezado si cambia de página."""
    tr_pr = row._tr.get_or_add_trPr()
    if not tr_pr.findall(qn('w:cantSplit')):
        tr_pr.append(OxmlElement('w:cantSplit'))
    if es_encabezado and not tr_pr.findall(qn('w:tblHeader')):
        tr_pr.append(OxmlElement('w:tblHeader'))


def _marcar_fila_sin_corte(row) -> None:
    """Evita que una fila de tabla principal se divida entre dos páginas."""
    tr_pr = row._tr.get_or_add_trPr()
    if not tr_pr.findall(qn('w:cantSplit')):
        tr_pr.append(OxmlElement('w:cantSplit'))


def _mantener_fila_con_siguiente(row) -> None:
    """Mantiene los párrafos de una fila de título/encabezado unidos a la fila siguiente."""
    for cell in row.cells:
        for p in cell.paragraphs:
            p.paragraph_format.keep_with_next = True


def _limpiar_ultimo_parrafo_vacio_si_existe(cell) -> None:
    """Elimina un párrafo espaciador mínimo previo cuando se encadena otra subtabla."""
    children = list(cell._tc)
    if len(children) >= 2 and children[-1].tag.endswith('}p') and children[-2].tag.endswith('}tbl'):
        p_el = children[-1]
        if not ''.join(p_el.itertext()).strip():
            cell._tc.remove(p_el)


def _agregar_parrafo_cierre_minimo(cell) -> None:
    """Añade el <w:p> obligatorio tras una tabla embebida sin generar espacio visual en blanco."""
    p_fin = cell.add_paragraph()
    p_fin.paragraph_format.space_before = Pt(0)
    p_fin.paragraph_format.space_after = Pt(0)
    p_fin.paragraph_format.line_spacing = 1.0
    run = p_fin.add_run('')
    run.font.size = Pt(1)


def _agregar_tabla_embebida(
    cell,
    titulo: str,
    encabezados: list[str],
    filas: list[list[str]],
    col_widths_in: list[float],
    *,
    center_cols: tuple[int, ...] = (),
    justify_cols: tuple[int, ...] = (),
    bold_cols: tuple[int, ...] = (),
    indent_titulo_in: float = 0.0,
) -> None:
    """Inserta una subtabla formateada con encabezado SENA y filas legibles dentro de una celda."""
    if not filas:
        return

    _limpiar_ultimo_parrafo_vacio_si_existe(cell)

    children = list(cell._tc)
    reutilizar_primero = (
        len(children) == 1
        and children[0].tag.endswith('}p')
        and not ''.join(children[0].itertext()).strip()
    )
    if reutilizar_primero:
        p_tit = cell.paragraphs[0]
        p_tit.clear()
    else:
        p_tit = cell.add_paragraph()

    p_tit.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p_tit.paragraph_format.left_indent = Inches(indent_titulo_in)
    p_tit.paragraph_format.space_before = Pt(1.5 if reutilizar_primero else 5.0)
    p_tit.paragraph_format.space_after = Pt(2.5)
    # Solo mantener unido si NO es el primer párrafo de la celda (evita encadenar filas padre).
    p_tit.paragraph_format.keep_with_next = not reutilizar_primero
    _escribir_run(p_tit, titulo, negrita=True, font_size_pt=9.5, color=COLOR_TITULO_OSCURO)

    col_widths_dxa = [round(w * 1440) for w in col_widths_in]
    sub = cell.add_table(rows=1 + len(filas), cols=len(encabezados))
    sub.alignment = WD_TABLE_ALIGNMENT.CENTER
    sub.autofit = False
    _configurar_subtabla_fija(sub, col_widths_dxa)

    hdr_row = sub.rows[0]
    _marcar_fila_subtabla(hdr_row, es_encabezado=True)
    for col_idx, texto_hdr in enumerate(encabezados):
        c = hdr_row.cells[col_idx]
        c.width = Inches(col_widths_in[col_idx])
        _fijar_ancho_celda_dxa(c, col_widths_dxa[col_idx])
        _aplicar_sombreado_celda(c, 'E8F3EA')
        _aplicar_margenes_celda(c, top=55, bottom=55, left=75, right=75)
        p = c.paragraphs[0]
        p.paragraph_format.space_before = Pt(1)
        p.paragraph_format.space_after = Pt(1)
        p.paragraph_format.line_spacing = 1.1
        p.paragraph_format.keep_with_next = True
        if col_idx in center_cols:
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _escribir_run(p, texto_hdr, negrita=True, font_size_pt=8.5, color=COLOR_VERDE_SENA)

    for row_idx, valores in enumerate(filas):
        row = sub.rows[row_idx + 1]
        _marcar_fila_subtabla(row, es_encabezado=False)
        fondo = 'F9FAFB' if row_idx % 2 == 1 else 'FFFFFF'
        for col_idx, val in enumerate(valores):
            c = row.cells[col_idx]
            c.width = Inches(col_widths_in[col_idx])
            _fijar_ancho_celda_dxa(c, col_widths_dxa[col_idx])
            _aplicar_sombreado_celda(c, fondo)
            _aplicar_margenes_celda(c, top=45, bottom=45, left=75, right=75)
            p = c.paragraphs[0]
            p.paragraph_format.space_before = Pt(1)
            p.paragraph_format.space_after = Pt(1)
            p.paragraph_format.line_spacing = 1.12
            if col_idx in center_cols:
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            elif col_idx in justify_cols:
                p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
            _escribir_run(p, str(val or ''), negrita=(col_idx in bold_cols), font_size_pt=8.5)

    # OOXML exige que una celda termine con <w:p>; lo dejamos compacto para evitar saltos vacíos.
    _agregar_parrafo_cierre_minimo(cell)


def _insertar_imagen_en_celda(
    cell,
    ruta_imagen: Path | io.BytesIO,
    *,
    max_width_in: float,
    max_height_in: float | None = None,
) -> bool:
    """Inserta una imagen (ruta o bytes en memoria) en una celda respetando dimensiones seguras."""
    if not ruta_imagen:
        return False
    if isinstance(ruta_imagen, Path) and not ruta_imagen.is_file():
        return False
    try:
        if isinstance(ruta_imagen, io.BytesIO):
            ruta_imagen.seek(0)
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
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(2)
    p.paragraph_format.space_after = Pt(2)
    p.add_run().add_picture(buffer, width=Inches(ancho_in))
    return True


def _preservar_seccion_oficial(body) -> None:
    """Conserva el encabezado SENA y pie GOR-F-084 V02 de la primera sección tras quitar instrucciones."""
    sect_oficial = None
    for sp in body.xpath('.//w:sectPr'):
        if sp.findall(qn('w:headerReference')) or sp.findall(qn('w:footerReference')):
            sect_oficial = sp
            break
    if sect_oficial is None:
        return

    copia = copy.deepcopy(sect_oficial)
    for tag in ('w:headerReference', 'w:footerReference'):
        for ref in list(copia.findall(qn(tag))):
            if ref.get(qn('w:type')) == 'first':
                copia.remove(ref)
    for tp in list(copia.findall(qn('w:titlePg'))):
        copia.remove(tp)

    sect_final = body.find(qn('w:sectPr'))
    if sect_final is not None:
        body.replace(sect_final, copia)
    else:
        body.append(copia)


def _eliminar_instrucciones(doc: docx.Document) -> None:
    """Elimina las instrucciones finales preservando el encabezado y pie oficiales GOR-F-084 V02."""
    _preservar_seccion_oficial(doc.element.body)

    if len(doc.tables) > 1:
        tbl_instr = doc.tables[1]._element
        tbl_instr.getparent().remove(tbl_instr)

    eliminar = False
    for p in list(doc.paragraphs):
        txt = (p.text or '').strip()
        if txt.startswith('Instrucciones'):
            eliminar = True
        if eliminar or not txt:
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
