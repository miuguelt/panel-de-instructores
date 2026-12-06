"""Tipografía y renderizado de párrafos jerárquicos para actas Word (.docx)."""

from __future__ import annotations

import re

from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches, Pt, RGBColor

_RE_TITULO_N1 = re.compile(r'^(\d+\.)\s+(.+)$')
_RE_SUBTITULO_N2 = re.compile(r'^(\d+\.\d+\.?)\s+(.+)$')
_RE_SUBINCISO = re.compile(r'^([a-z]\))\s+(.+)$')

COLOR_VERDE_SENA = RGBColor(0x14, 0x53, 0x2D)
COLOR_TITULO_OSCURO = RGBColor(0x1F, 0x29, 0x37)
COLOR_TEXTO_BASE = RGBColor(0x11, 0x18, 0x27)

# (alineación, indent_base, indent_seccion, primera_linea, before_prev, before_ini, after, keep_next)
_ESTILOS_LINEA: dict[str, tuple] = {
    'titulo': (WD_ALIGN_PARAGRAPH.LEFT, 0.0, 0.0, 0.0, 8.0, 1.5, 3.0, True),
    'subtitulo': (WD_ALIGN_PARAGRAPH.LEFT, 0.14, 0.14, 0.0, 5.5, 1.5, 2.5, True),
    'item_num': (WD_ALIGN_PARAGRAPH.JUSTIFY, 0.28, 0.28, -0.22, 2.0, 1.0, 3.0, False),
    'vineta': (WD_ALIGN_PARAGRAPH.JUSTIFY, 0.24, 0.32, -0.16, 1.5, 1.5, 2.5, False),
    'subnum': (WD_ALIGN_PARAGRAPH.JUSTIFY, 0.44, 0.54, -0.22, 1.0, 1.0, 2.0, False),
    'subinciso': (WD_ALIGN_PARAGRAPH.JUSTIFY, 0.40, 0.50, -0.18, 1.0, 1.0, 2.0, False),
    'subvineta': (WD_ALIGN_PARAGRAPH.JUSTIFY, 0.40, 0.50, -0.16, 1.0, 1.0, 2.0, False),
}


def _limpiar_celda(cell):
    """Elimina párrafos adicionales de una celda y limpia el primero."""
    primer_p = cell.paragraphs[0]
    for p in list(cell.paragraphs[1:]):
        el = p._element
        parent = el.getparent()
        if parent is not None:
            parent.remove(el)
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
    """Agrega un run Arial con tamaño, peso y color opcional."""
    run = p.add_run(texto)
    run.bold = negrita
    run.font.name = 'Arial'
    run.font.size = Pt(font_size_pt)
    if color is not None:
        run.font.color.rgb = color
    return run


def _set_cell_lines(
    cell,
    lineas: list[tuple[str, bool]],
    *,
    font_size_pt: float = 9.5,
    alignment: WD_ALIGN_PARAGRAPH | None = None,
) -> None:
    """Reemplaza los párrafos de una celda preservando tipografía y alineación limpias."""
    primer_p = _limpiar_celda(cell)
    if not lineas:
        return

    for idx, (texto, negrita) in enumerate(lineas):
        p = primer_p if idx == 0 else cell.add_paragraph()
        p.paragraph_format.space_before = Pt(1.5)
        p.paragraph_format.space_after = Pt(1.5)
        p.paragraph_format.line_spacing = 1.15
        if alignment is not None:
            p.alignment = alignment
        _escribir_run(p, texto, negrita=negrita, font_size_pt=font_size_pt)


def _clasificar_linea(raw: str, modo: str) -> tuple[str, str]:
    """Clasifica una línea cruda según jerarquía visual (sección vs. lista)."""
    tiene_sangria = len(raw) > len(raw.lstrip(' \t'))
    limpia = raw.strip()

    if modo == 'lista':
        if tiene_sangria and limpia.startswith(('- ', '• ', '◦ ')):
            return 'subvineta', '◦ ' + limpia[2:].strip()
        if limpia.startswith(('• ', '- ')):
            return 'vineta', '• ' + limpia[2:].strip()
        if _RE_TITULO_N1.match(limpia):
            return 'item_num', limpia
        return 'parrafo', limpia

    if not tiene_sangria:
        if _RE_SUBTITULO_N2.match(limpia) and len(limpia) <= 160:
            return 'subtitulo', limpia
        if _RE_TITULO_N1.match(limpia) and len(limpia) <= 160:
            return 'titulo', limpia
        if limpia.startswith(('• ', '- ')):
            return 'vineta', '• ' + limpia[2:].strip()
        if _RE_SUBINCISO.match(limpia):
            return 'subinciso', limpia
        if limpia.endswith(':') and len(limpia) <= 90:
            return 'subtitulo', limpia
        return 'parrafo', limpia

    if _RE_TITULO_N1.match(limpia):
        return 'subnum', limpia
    if _RE_SUBINCISO.match(limpia):
        return 'subinciso', limpia
    if limpia.startswith(('- ', '• ', '◦ ')):
        return 'subvineta', '◦ ' + limpia[2:].strip()
    return 'subvineta', '◦ ' + limpia


def _escribir_con_etiqueta_negrita(
    p,
    texto: str,
    *,
    font_size_pt: float,
    color_etiqueta: RGBColor = COLOR_TEXTO_BASE,
) -> None:
    """Resalta en negrita una etiqueta inicial antes de ':' o un nombre antes de ' — '."""
    idx_sep = texto.find(':')
    if 2 < idx_sep <= 65 and '://' not in texto[: idx_sep + 4]:
        _escribir_run(p, texto[: idx_sep + 1], negrita=True, font_size_pt=font_size_pt, color=color_etiqueta)
        _escribir_run(p, texto[idx_sep + 1 :], negrita=False, font_size_pt=font_size_pt)
        return

    if texto.startswith('◦ ') and ' — ' in texto:
        prefijo, resto = texto.split(' — ', 1)
        nombre = prefijo[2:]
        if 2 <= len(nombre) <= 75:
            _escribir_run(p, '◦ ', negrita=False, font_size_pt=font_size_pt)
            _escribir_run(p, nombre, negrita=True, font_size_pt=font_size_pt, color=color_etiqueta)
            _escribir_run(p, f' — {resto}', negrita=False, font_size_pt=font_size_pt)
            return

    _escribir_run(p, texto, negrita=False, font_size_pt=font_size_pt)


def _escribir_con_prefijo_negrita(
    p,
    texto: str,
    patron: re.Pattern[str],
    *,
    font_size_pt: float,
    color_prefijo: RGBColor = COLOR_TITULO_OSCURO,
) -> None:
    """Escribe un prefijo numerado o alfabético en negrita seguido del cuerpo normal."""
    m = patron.match(texto)
    if not m:
        _escribir_run(p, texto, negrita=False, font_size_pt=font_size_pt)
        return
    prefijo, cuerpo = m.group(1), m.group(2)
    _escribir_run(p, f'{prefijo} ', negrita=True, font_size_pt=font_size_pt, color=color_prefijo)
    _escribir_run(p, cuerpo, negrita=False, font_size_pt=font_size_pt)


def _renderizar_linea_rica(
    p,
    tipo: str,
    limpia: str,
    *,
    font_size_pt: float,
    en_seccion: bool,
    ya_habia: bool,
    modo: str,
) -> bool:
    """Aplica formato y runs a una línea clasificada; retorna el estado actualizado de sección."""
    p.paragraph_format.line_spacing = 1.15
    if tipo in _ESTILOS_LINEA:
        align, base_in, sec_in, first_in, sp_prev, sp_ini, sp_after, keep_next = _ESTILOS_LINEA[tipo]
        p.alignment = align
        p.paragraph_format.left_indent = Inches(sec_in if en_seccion else base_in)
        p.paragraph_format.first_line_indent = Inches(first_in)
        p.paragraph_format.space_before = Pt(sp_prev if ya_habia else sp_ini)
        p.paragraph_format.space_after = Pt(sp_after)
        if keep_next:
            p.paragraph_format.keep_with_next = True
    else:
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        es_cierre_formal = limpia.startswith('Siendo las ')
        indent = 0.14 if (en_seccion and modo == 'seccion' and not es_cierre_formal) else 0.0
        p.paragraph_format.left_indent = Inches(indent)
        p.paragraph_format.first_line_indent = Inches(0.0)
        p.paragraph_format.space_before = Pt(4 if es_cierre_formal and ya_habia else 1.5)
        p.paragraph_format.space_after = Pt(2 if es_cierre_formal else 3.5)

    if tipo in ('titulo', 'subtitulo'):
        color = COLOR_VERDE_SENA if tipo == 'titulo' else COLOR_TITULO_OSCURO
        _escribir_run(p, limpia, negrita=True, font_size_pt=font_size_pt, color=color)
        return True
    if tipo == 'item_num':
        _escribir_con_prefijo_negrita(p, limpia, _RE_TITULO_N1, font_size_pt=font_size_pt, color_prefijo=COLOR_VERDE_SENA)
    elif tipo == 'subnum':
        _escribir_con_prefijo_negrita(p, limpia, _RE_TITULO_N1, font_size_pt=font_size_pt)
    elif tipo == 'subinciso':
        _escribir_con_prefijo_negrita(p, limpia, _RE_SUBINCISO, font_size_pt=font_size_pt)
    elif tipo in ('vineta', 'subvineta'):
        _escribir_con_etiqueta_negrita(p, limpia, font_size_pt=font_size_pt)
    else:
        _escribir_run(p, limpia, negrita=False, font_size_pt=font_size_pt)
    return en_seccion


def _set_cell_rich_lines(
    cell,
    texto: str,
    *,
    font_size_pt: float = 9.5,
    encabezado: str | None = None,
    extras: list[tuple[str, bool]] | None = None,
    modo: str = 'seccion',
) -> None:
    """Renderiza texto estructurado con jerarquía de 3 niveles, sangrías limpias y justificación."""
    primer_p = _limpiar_celda(cell)
    primero_usado = False
    en_seccion = False

    def _nuevo_p():
        nonlocal primero_usado
        if not primero_usado:
            primero_usado = True
            return primer_p
        return cell.add_paragraph()

    if encabezado:
        p = _nuevo_p()
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        p.paragraph_format.space_before = Pt(1.5)
        p.paragraph_format.space_after = Pt(3.5)
        p.paragraph_format.line_spacing = 1.15
        p.paragraph_format.keep_with_next = True
        _escribir_run(p, encabezado, negrita=True, font_size_pt=font_size_pt, color=COLOR_TEXTO_BASE)

    lineas = [ln.rstrip() for ln in (texto or '').splitlines()]
    if not any(lineas) and not encabezado and not extras:
        return

    for raw in lineas:
        if not raw.strip():
            continue
        tipo, limpia = _clasificar_linea(raw, modo)
        ya_habia = primero_usado
        en_seccion = _renderizar_linea_rica(
            _nuevo_p(), tipo, limpia, font_size_pt=font_size_pt,
            en_seccion=en_seccion, ya_habia=ya_habia, modo=modo,
        )

    for txt_extra, negrita in extras or ():
        p = _nuevo_p()
        p.paragraph_format.line_spacing = 1.15
        if negrita:
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT
            p.paragraph_format.left_indent = Inches(0.14 if en_seccion else 0.0)
            p.paragraph_format.space_before = Pt(6 if primero_usado else 1.5)
            p.paragraph_format.space_after = Pt(2.5)
            p.paragraph_format.keep_with_next = True
            _escribir_run(p, txt_extra, negrita=True, font_size_pt=font_size_pt, color=COLOR_TITULO_OSCURO)
        else:
            p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
            p.paragraph_format.left_indent = Inches(0.32 if en_seccion else 0.24)
            p.paragraph_format.first_line_indent = Inches(-0.16)
            p.paragraph_format.space_before = Pt(1.5)
            p.paragraph_format.space_after = Pt(2.5)
            _escribir_con_etiqueta_negrita(p, txt_extra, font_size_pt=font_size_pt)


def _agregar_texto(
    cell,
    texto: str,
    *,
    negrita: bool = False,
    font_size_pt: float = 9.5,
    keep_with_next: bool = False,
) -> None:
    """Agrega un párrafo simple alineado a la izquierda al final de una celda."""
    p = cell.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p.paragraph_format.space_before = Pt(5 if negrita else 1.5)
    p.paragraph_format.space_after = Pt(2)
    p.paragraph_format.keep_with_next = keep_with_next
    _escribir_run(p, texto, negrita=negrita, font_size_pt=font_size_pt)
