"""Generación fiel de actas SENA sobre la plantilla oficial GOR-F-084 V02."""

from __future__ import annotations

import hashlib
import io
from datetime import date, datetime
from pathlib import Path
from typing import Callable

import docx

from app.models.acta import TIPO_ACTA_INICIO
from app.services.actas_docx_xml import (
    _agregar_tabla_embebida,
    _agregar_texto,
    _clonar_filas_si_faltan,
    _eliminar_instrucciones,
    _insertar_imagen_en_celda,
    _set_cell_lines,
    _set_cell_rich_lines,
)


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
    _set_cell_rich_lines(cell_anexos, acta.anexos_texto, encabezado='ANEXOS')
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

    _set_cell_rich_lines(
        tabla.rows[4].cells[0],
        acta.agenda,
        encabezado='AGENDA O PUNTOS PARA DESARROLLAR:',
    )
    _set_cell_rich_lines(
        tabla.rows[5].cells[0],
        acta.objetivos,
        encabezado='OBJETIVO(S) DE LA REUNIÓN:',
    )

    extras_inicio: list[tuple[str, bool]] = []
    if acta.tipo == TIPO_ACTA_INICIO:
        desarrollo_txt = acta.desarrollo or ''
        ya_integrado = '2. Validación de criterios de inicio' in desarrollo_txt
        extras = []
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
        if extras:
            extras_inicio.append(('Condiciones verificadas de alistamiento:', True))
            extras_inicio.extend(extras)

    cell_desarrollo = tabla.rows[7].cells[0]
    _set_cell_rich_lines(cell_desarrollo, acta.desarrollo, extras=extras_inicio or None)

    tabla_fases = datos.get('tabla_fases') or []
    if isinstance(tabla_fases, list) and tabla_fases:
        filas_fases = [
            [
                str(f.get('fase') or ''),
                str(f.get('fecha_inicio') or ''),
                str(f.get('fecha_fin') or ''),
                str(f.get('duracion') or ''),
            ]
            for f in tabla_fases
        ]
        _agregar_tabla_embebida(
            cell_desarrollo,
            'Duraciones establecidas por fases del proyecto formativo:',
            ['Fases del proyecto formativo', 'Fecha de inicio', 'Fecha de finalización', 'Duración'],
            filas_fases,
            [1.8, 1.25, 1.35, 1.4],
            center_cols=(1, 2, 3),
        )

    tabla_comps = datos.get('tabla_competencias') or []
    if isinstance(tabla_comps, list) and tabla_comps:
        filas_comps = [
            [
                f"{c.get('numero', idx)}. {c.get('competencia', '')}",
                str(c.get('evaluados', 0)),
                str(c.get('por_evaluar', 0)),
                str(c.get('observaciones', '')),
            ]
            for idx, c in enumerate(tabla_comps, 1)
        ]
        _agregar_tabla_embebida(
            cell_desarrollo,
            'Detalle de competencias, aprendices evaluados y resultados de aprendizaje (RAPs):',
            ['Nombre de la competencia', 'Evaluados', 'Por evaluar', 'Observaciones'],
            filas_comps,
            [2.05, 0.75, 0.8, 2.2],
            center_cols=(1, 2),
        )

    _set_cell_rich_lines(tabla.rows[9].cells[0], acta.conclusiones)

    salida = io.BytesIO()
    doc.save(salida)
    contenido = salida.getvalue()
    sha256 = hashlib.sha256(contenido).hexdigest()
    return contenido, sha256
