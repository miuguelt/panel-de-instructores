"""Generación fiel de actas SENA sobre la plantilla oficial GOR-F-084 V02."""

from __future__ import annotations

import copy
import hashlib
import io
import os
from datetime import date, datetime
from pathlib import Path
from typing import Callable

import docx
from docx.shared import Inches, Pt
from PIL import Image

from app.models.acta import TIPO_ACTA_INICIO


def ruta_plantilla_gor_f_084() -> Path:
    """Ruta canónica a la plantilla oficial GOR-F-084FormatodeActaV02.docx."""
    raiz = Path(__file__).resolve().parents[2]
    return raiz / 'docs' / 'Formatos' / 'GOR-F-084FormatodeActaV02.docx'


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
        p.paragraph_format.space_before = Pt(1)
        p.paragraph_format.space_after = Pt(2)
        run = p.add_run(texto)
        run.bold = negrita
        run.font.name = 'Arial'
        run.font.size = Pt(font_size_pt)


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


def _bloques_texto(texto: str) -> list[tuple[str, bool]]:
    lineas = [ln.rstrip() for ln in (texto or '').splitlines()]
    return [(ln, False) for ln in lineas] if any(lineas) else [('', False)]


def _fecha_legible(valor) -> str:
    if isinstance(valor, datetime):
        valor = valor.date()
    if isinstance(valor, date):
        return valor.strftime('%d/%m/%Y')
    return str(valor or '')


def generar_docx_acta(
    acta,
    *,
    resolver_ruta_imagen: Callable[[str], Path | None] | None = None,
    plantilla_path: Path | None = None,
) -> tuple[bytes, str]:
    """Construye el archivo Word (.docx) oficial GOR-F-084 V02 y retorna (bytes, sha256)."""
    ruta_tpl = plantilla_path or ruta_plantilla_gor_f_084()
    if not ruta_tpl.is_file():
        raise FileNotFoundError(f'No se encontró la plantilla oficial en {ruta_tpl}')

    doc = docx.Document(str(ruta_tpl))
    _eliminar_instrucciones(doc)

    tabla = doc.tables[0]
    datos = acta.datos_dict
    compromisos = acta.compromisos
    asistentes = acta.asistentes
    anexos_imgs = acta.anexos_imagenes

    # 1. R23: ANEXOS (se diligencia antes de clonar filas arriba para no alterar índices)
    cell_anexos = tabla.rows[23].cells[0]
    lineas_anexos = [('ANEXOS', True)]
    for ln, _ in _bloques_texto(acta.anexos_texto):
        if ln.strip():
            lineas_anexos.append((ln, False))
    _set_cell_lines(cell_anexos, lineas_anexos)
    if resolver_ruta_imagen:
        for img_meta in anexos_imgs:
            ruta_rel = img_meta.get('ruta') or ''
            ruta_abs = resolver_ruta_imagen(ruta_rel)
            if ruta_abs:
                titulo = (img_meta.get('titulo') or img_meta.get('nombre_original') or 'Soporte gráfico').strip()
                _agregar_texto(cell_anexos, titulo, negrita=True, font_size_pt=8.5)
                _insertar_imagen_en_celda(cell_anexos, ruta_abs, max_width_in=5.2, max_height_in=3.4)

    # 2. R18..R21: ASISTENTES Y APROBACIÓN DECISIONES (de abajo hacia arriba)
    _clonar_filas_si_faltan(tabla, 21, len(asistentes), 4)
    total_filas_asist = max(4, len(asistentes))
    for i in range(total_filas_asist):
        row = tabla.rows[18 + i]
        if i < len(asistentes):
            item = asistentes[i]
            _set_cell_lines(row.cells[0], [(item.get('nombre', ''), False)], font_size_pt=9)
            _set_cell_lines(row.cells[1], [(item.get('dependencia', ''), False)], font_size_pt=9)
            _set_cell_lines(row.cells[4], [(item.get('aprueba', ''), False)], font_size_pt=9)
            _set_cell_lines(row.cells[6], [(item.get('observacion', ''), False)], font_size_pt=9)
            cell_firma = row.cells[9]
            firma_txt = (item.get('firma_texto') or '').strip()
            _set_cell_lines(cell_firma, [(firma_txt, False)] if firma_txt else [], font_size_pt=8.5)
            ruta_firma = item.get('firma_imagen_ruta') or ''
            if resolver_ruta_imagen and ruta_firma:
                ruta_abs = resolver_ruta_imagen(ruta_firma)
                if ruta_abs:
                    _insertar_imagen_en_celda(cell_firma, ruta_abs, max_width_in=1.15, max_height_in=0.55)
        else:
            for col_idx in (0, 1, 4, 6, 9):
                _set_cell_lines(row.cells[col_idx], [])

    # 3. R12..R15: ESTABLECIMIENTO Y ACEPTACIÓN DE COMPROMISOS
    _clonar_filas_si_faltan(tabla, 15, len(compromisos), 4)
    total_filas_comp = max(4, len(compromisos))
    for i in range(total_filas_comp):
        row = tabla.rows[12 + i]
        if i < len(compromisos):
            item = compromisos[i]
            _set_cell_lines(row.cells[0], [(item.get('actividad', ''), False)], font_size_pt=9)
            _set_cell_lines(row.cells[2], [(item.get('fecha', ''), False)], font_size_pt=9)
            _set_cell_lines(row.cells[5], [(item.get('responsable', ''), False)], font_size_pt=9)
            cell_firma = row.cells[8]
            firma_txt = (item.get('firma_texto') or '').strip()
            _set_cell_lines(cell_firma, [(firma_txt, False)] if firma_txt else [], font_size_pt=8.5)
            ruta_firma = item.get('firma_imagen_ruta') or ''
            if resolver_ruta_imagen and ruta_firma:
                ruta_abs = resolver_ruta_imagen(ruta_firma)
                if ruta_abs:
                    _insertar_imagen_en_celda(cell_firma, ruta_abs, max_width_in=1.15, max_height_in=0.55)
        else:
            for col_idx in (0, 2, 5, 8):
                _set_cell_lines(row.cells[col_idx], [])

    # 4. Cabecera y bloques narrativos (R00..R09)
    _set_cell_lines(tabla.rows[0].cells[0], [(f'ACTA No. {acta.numero_acta}', True)], font_size_pt=10.5)
    _set_cell_lines(
        tabla.rows[1].cells[0],
        [('NOMBRE DEL COMITÉ O DE LA REUNIÓN:', True), (acta.titulo_reunion or '', False)],
    )

    _set_cell_lines(tabla.rows[2].cells[0], [('CIUDAD Y FECHA:', True)])
    _set_cell_lines(
        tabla.rows[2].cells[3],
        [(f'{acta.ciudad}, {_fecha_legible(acta.fecha_reunion)}', False)],
    )
    _set_cell_lines(
        tabla.rows[2].cells[7],
        [('HORA INICIO:', True), (acta.hora_inicio or '', False)],
    )
    _set_cell_lines(
        tabla.rows[2].cells[10],
        [('HORA FIN:', True), (acta.hora_fin or '', False)],
    )

    _set_cell_lines(tabla.rows[3].cells[0], [('LUGAR Y/O ENLACE:', True)])
    _set_cell_lines(tabla.rows[3].cells[3], [(acta.lugar_enlace or '', False)])
    _set_cell_lines(
        tabla.rows[3].cells[7],
        [('DIRECCIÓN / REGIONAL / CENTRO:', True), (acta.direccion_regional_centro or '', False)],
    )

    _set_cell_lines(
        tabla.rows[4].cells[0],
        [('AGENDA O PUNTOS PARA DESARROLLAR:', True)] + _bloques_texto(acta.agenda),
    )
    _set_cell_lines(
        tabla.rows[5].cells[0],
        [('OBJETIVO(S) DE LA REUNIÓN:', True)] + _bloques_texto(acta.objetivos),
    )

    lineas_desarrollo = _bloques_texto(acta.desarrollo)
    if acta.tipo == TIPO_ACTA_INICIO:
        desarrollo_txt = acta.desarrollo or ''
        ya_integrado = '2. Validación de criterios de inicio' in desarrollo_txt
        extras = []
        if datos.get('codigo_proyecto') and datos['codigo_proyecto'] not in desarrollo_txt:
            extras.append((f'Código proyecto formativo SOFIA Plus: {datos["codigo_proyecto"]}', False))
        if not ya_integrado:
            if datos.get('modalidad'):
                extras.append((f'Modalidad de formación: {datos["modalidad"]}', False))
            if datos.get('ambientes_equipos'):
                extras.append((f'Ambientes y equipos: {datos["ambientes_equipos"]}', False))
            if datos.get('materiales_disponibles'):
                extras.append((f'Materiales de formación disponibles: {datos["materiales_disponibles"]}', False))
            if datos.get('perfil_instructores'):
                extras.append((f'Perfil requerido de instructores: {datos["perfil_instructores"]}', False))
        if extras:
            lineas_desarrollo.append(('', False))
            lineas_desarrollo.append(('Condiciones verificadas de alistamiento:', True))
            lineas_desarrollo.extend(extras)

    _set_cell_lines(tabla.rows[7].cells[0], lineas_desarrollo)
    _set_cell_lines(tabla.rows[9].cells[0], _bloques_texto(acta.conclusiones))

    salida = io.BytesIO()
    doc.save(salida)
    contenido = salida.getvalue()
    sha256 = hashlib.sha256(contenido).hexdigest()
    return contenido, sha256
