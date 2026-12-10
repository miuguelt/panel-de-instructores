"""Generación fiel de actas SENA sobre la plantilla oficial GOR-F-084 V02."""

from __future__ import annotations

import hashlib
import io
from datetime import date, datetime
from pathlib import Path
from typing import Callable

import docx
from docx.enum.text import WD_ALIGN_PARAGRAPH

from app.models.acta import TIPO_ACTA_INICIO
from app.services.actas_bloques import planificar_bloques_desarrollo
from app.services.actas_firmas import ErrorFirma, normalizar_firma
from app.services.actas_docx_texto import (
    _agregar_bloque_rico,
    _agregar_texto,
    _limpiar_celda,
    _set_cell_lines,
    _set_cell_rich_lines,
)
from app.services.actas_docx_xml import (
    _agregar_tabla_embebida,
    _ajustar_altura_fila,
    _aplicar_margenes_celda,
    _clonar_filas_si_faltan,
    _eliminar_instrucciones,
    _insertar_imagen_en_celda,
    _mantener_fila_con_siguiente,
    _marcar_fila_sin_corte,
)


# Tamaño fijo de firma en el DOCX (proporción 3:1 del lienzo normalizado).
ANCHO_FIRMA_IN = 1.35
ALTO_FIRMA_IN = 0.45


def ruta_plantilla_gor_f_084() -> Path:
    """Ruta canónica a la plantilla oficial GOR-F-084FormatodeActaV02.docx."""
    raiz = Path(__file__).resolve().parents[2]
    return raiz / 'docs' / 'Formatos' / 'GOR-F-084FormatodeActaV02.docx'


def _fecha_legible(valor) -> str:
    if isinstance(valor, datetime):
        valor = valor.date()
    if isinstance(valor, date):
        return valor.strftime('%d/%m/%Y')
    return str(valor or '')


def _extras_inicio_legacy(acta, datos: dict) -> list[tuple[str, bool]]:
    """Mantiene soporte para borradores antiguos de inicio sin sección 2 integrada."""
    if getattr(acta, 'tipo', None) != TIPO_ACTA_INICIO:
        return []
    desarrollo_txt = getattr(acta, 'desarrollo', '') or ''
    ya_integrado = '2. Validación de criterios de inicio' in desarrollo_txt
    extras: list[tuple[str, bool]] = []
    if datos.get('codigo_proyecto') and datos['codigo_proyecto'] not in desarrollo_txt:
        extras.append((f'• Código proyecto formativo SOFIA Plus: {datos["codigo_proyecto"]}', False))
    if not ya_integrado:
        if datos.get('modalidad'):
            extras.append((f'• Modalidad de formación: {datos["modalidad"]}', False))
        if datos.get('ambientes_equipos'):
            extras.append((f'• Ambientes y equipos: {datos["ambientes_equipos"]}', False))
        if datos.get('materiales_disponibles'):
            extras.append((f'• Materiales de formación disponibles: {datos["materiales_disponibles"]}', False))
        if datos.get('perfil_instructores'):
            extras.append((f'• Perfil requerido de instructores: {datos["perfil_instructores"]}', False))
    if not extras:
        return []
    return [('Condiciones verificadas de alistamiento:', True), *extras]


def _renderizar_desarrollo(cell_desarrollo, acta, datos: dict) -> None:
    """Renderiza desarrollo intercalando cada subtabla debajo de su sección correspondiente."""
    _limpiar_celda(cell_desarrollo)
    extras = _extras_inicio_legacy(acta, datos)
    bloques = planificar_bloques_desarrollo(
        getattr(acta, 'tipo', '') or '',
        getattr(acta, 'desarrollo', '') or '',
        datos,
        extras_inicio=extras or None,
    )
    en_seccion = False
    primero_usado = False

    for bloque in bloques:
        tipo_b = bloque['tipo']
        if tipo_b == 'texto':
            en_seccion, primero_usado = _agregar_bloque_rico(
                cell_desarrollo,
                bloque['lineas'],
                modo='seccion',
                en_seccion=en_seccion,
                primero_usado=primero_usado,
            )
        elif tipo_b == 'extras':
            en_seccion, primero_usado = _agregar_bloque_rico(
                cell_desarrollo,
                [],
                extras=bloque['items'],
                modo='seccion',
                en_seccion=en_seccion,
                primero_usado=primero_usado,
            )
        elif tipo_b == 'subtabla':
            spec = bloque['spec']
            _agregar_tabla_embebida(
                cell_desarrollo,
                spec['titulo'],
                spec['encabezados'],
                bloque['filas'],
                spec['col_widths_in'],
                center_cols=spec['center_cols'],
                justify_cols=spec['justify_cols'],
                bold_cols=spec['bold_cols'],
                indent_titulo_in=0.14 if en_seccion else 0.0,
            )
            primero_usado = True


def _renderizar_fila_firma(cell_firma, firma_txt: str, ruta_firma: str, resolver_ruta_imagen) -> None:
    """Rellena la celda de firma con texto y/o imagen escalada."""
    _set_cell_lines(
        cell_firma,
        [(firma_txt, False)] if firma_txt else [],
        font_size_pt=8.5,
        alignment=WD_ALIGN_PARAGRAPH.CENTER,
    )
    if resolver_ruta_imagen and ruta_firma:
        ruta_abs = resolver_ruta_imagen(ruta_firma)
        if ruta_abs:
            firma_uniforme = _firma_normalizada(ruta_abs)
            if firma_uniforme is not None:
                _insertar_imagen_en_celda(
                    cell_firma,
                    firma_uniforme,
                    max_width_in=ANCHO_FIRMA_IN,
                    max_height_in=ALTO_FIRMA_IN,
                )
            else:
                _insertar_imagen_en_celda(cell_firma, ruta_abs, max_width_in=1.15, max_height_in=0.55)


def _firma_normalizada(ruta_abs: Path) -> io.BytesIO | None:
    """Recorta y centra firmas antiguas en el lienzo 3:1 para que todas midan igual."""
    try:
        return io.BytesIO(normalizar_firma(Path(ruta_abs).read_bytes()))
    except (ErrorFirma, OSError):
        return None


def _normalizar_alturas_fijas(tabla) -> None:
    """Elimina alturas muertas heredadas en filas flexibles y compacta las barras fijas."""
    for idx in (1, 4, 5, 7, 9):
        _ajustar_altura_fila(tabla.rows[idx], None)
    for idx, val in ((0, 300), (2, 460), (3, 460), (6, 280), (8, 280), (10, 280), (11, 280)):
        _ajustar_altura_fila(tabla.rows[idx], val)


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
    _ajustar_altura_fila(tabla.rows[22], None)
    _ajustar_altura_fila(tabla.rows[23], None)
    cell_anexos = tabla.rows[23].cells[0]
    _aplicar_margenes_celda(cell_anexos, top=65, bottom=65, left=115, right=115)
    _set_cell_rich_lines(cell_anexos, acta.anexos_texto, encabezado='ANEXOS', modo='seccion')
    if resolver_ruta_imagen:
        for img_meta in anexos_imgs:
            ruta_rel = img_meta.get('ruta') or ''
            ruta_abs = resolver_ruta_imagen(ruta_rel)
            if ruta_abs:
                titulo = (img_meta.get('titulo') or img_meta.get('nombre_original') or 'Soporte gráfico').strip()
                _agregar_texto(cell_anexos, titulo, negrita=True, font_size_pt=8.5, keep_with_next=True)
                _insertar_imagen_en_celda(cell_anexos, ruta_abs, max_width_in=5.2, max_height_in=3.4)

    # 2. R18..R21: ASISTENTES Y APROBACIÓN DECISIONES (mínimo 4 filas oficiales GOR-F-084)
    _ajustar_altura_fila(tabla.rows[16], 280)
    _ajustar_altura_fila(tabla.rows[17], 320)
    _mantener_fila_con_siguiente(tabla.rows[16])
    _mantener_fila_con_siguiente(tabla.rows[17])
    _clonar_filas_si_faltan(tabla, 21, len(asistentes), 4)
    total_filas_asist = max(4, len(asistentes))
    for i in range(total_filas_asist):
        row = tabla.rows[18 + i]
        _marcar_fila_sin_corte(row)
        _ajustar_altura_fila(row, 420)
        if i < len(asistentes):
            item = asistentes[i]
            _set_cell_lines(row.cells[0], [(item.get('nombre', ''), False)], font_size_pt=9)
            _set_cell_lines(row.cells[1], [(item.get('dependencia', ''), False)], font_size_pt=9)
            _set_cell_lines(
                row.cells[4],
                [(item.get('aprueba', ''), True)],
                font_size_pt=9,
                alignment=WD_ALIGN_PARAGRAPH.CENTER,
            )
            _set_cell_lines(
                row.cells[6],
                [(item.get('observacion', ''), False)],
                font_size_pt=9,
                alignment=WD_ALIGN_PARAGRAPH.JUSTIFY,
            )
            _renderizar_fila_firma(
                row.cells[9],
                (item.get('firma_texto') or '').strip(),
                item.get('firma_imagen_ruta') or '',
                resolver_ruta_imagen,
            )
        else:
            for col_idx in (0, 1, 4, 6, 9):
                _set_cell_lines(row.cells[col_idx], [])

    # 3. R12..R15: ESTABLECIMIENTO Y ACEPTACIÓN DE COMPROMISOS (mínimo 4 filas oficiales)
    _mantener_fila_con_siguiente(tabla.rows[10])
    _mantener_fila_con_siguiente(tabla.rows[11])
    _clonar_filas_si_faltan(tabla, 15, len(compromisos), 4)
    total_filas_comp = max(4, len(compromisos))
    for i in range(total_filas_comp):
        row = tabla.rows[12 + i]
        _marcar_fila_sin_corte(row)
        _ajustar_altura_fila(row, 320)
        if i < len(compromisos):
            item = compromisos[i]
            _set_cell_lines(
                row.cells[0],
                [(item.get('actividad', ''), False)],
                font_size_pt=9,
                alignment=WD_ALIGN_PARAGRAPH.JUSTIFY,
            )
            _set_cell_lines(
                row.cells[2],
                [(item.get('fecha', ''), False)],
                font_size_pt=9,
                alignment=WD_ALIGN_PARAGRAPH.CENTER,
            )
            _set_cell_lines(row.cells[5], [(item.get('responsable', ''), False)], font_size_pt=9)
            _renderizar_fila_firma(
                row.cells[8],
                (item.get('firma_texto') or '').strip(),
                item.get('firma_imagen_ruta') or '',
                resolver_ruta_imagen,
            )
        else:
            for col_idx in (0, 2, 5, 8):
                _set_cell_lines(row.cells[col_idx], [])

    # 4. Cabecera y bloques narrativos (R00..R09)
    _normalizar_alturas_fijas(tabla)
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

    cell_agenda = tabla.rows[4].cells[0]
    _aplicar_margenes_celda(cell_agenda, top=65, bottom=65, left=115, right=115)
    _set_cell_rich_lines(
        cell_agenda,
        acta.agenda,
        encabezado='AGENDA O PUNTOS PARA DESARROLLAR:',
        modo='lista',
    )

    cell_objetivos = tabla.rows[5].cells[0]
    _aplicar_margenes_celda(cell_objetivos, top=65, bottom=65, left=115, right=115)
    _set_cell_rich_lines(
        cell_objetivos,
        acta.objetivos,
        encabezado='OBJETIVO(S) DE LA REUNIÓN:',
        modo='lista',
    )

    _mantener_fila_con_siguiente(tabla.rows[6])
    cell_desarrollo = tabla.rows[7].cells[0]
    _aplicar_margenes_celda(cell_desarrollo, top=75, bottom=75, left=115, right=115)
    _renderizar_desarrollo(cell_desarrollo, acta, datos)

    _mantener_fila_con_siguiente(tabla.rows[8])
    cell_conclusiones = tabla.rows[9].cells[0]
    _aplicar_margenes_celda(cell_conclusiones, top=65, bottom=65, left=115, right=115)
    _set_cell_rich_lines(cell_conclusiones, acta.conclusiones, modo='lista')

    salida = io.BytesIO()
    doc.save(salida)
    contenido = salida.getvalue()
    sha256 = hashlib.sha256(contenido).hexdigest()
    return contenido, sha256
