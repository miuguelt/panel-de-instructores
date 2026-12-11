"""Formato DOCX «Recepción de queja para citación a comité académico».

Parte de la plantilla institucional ``docs/Formatos/GFPI-Queja-Comite.docx``
(encabezado con logo y bloque de proceso) y agrega el cuerpo del informe según
el Art. 51 del Acuerdo 009 de 2024: aprendices, fundamento normativo,
circunstancias de tiempo, modo y lugar por causal, medidas formativas previas,
tipo y calificación provisional, soportes con anexos fotográficos y solicitud
al comité. Sirve para una remisión individual o para un informe masivo por ficha.
"""

from __future__ import annotations

import hashlib
import io
from pathlib import Path

import docx
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

from app.services.redaccion_queja import (
    GENERALIDADES, SOLICITUD_COMITE, encabezado_informe, fecha_larga,
)

RAIZ = Path(__file__).resolve().parent.parent.parent
COLOR_ENCABEZADO = 'E2EFD9'
VERDE_SENA = RGBColor(0x39, 0xA9, 0x00)
ANCHO_IMAGEN = 5.6
ALTO_IMAGEN = 3.8


class ErrorPlantillaQueja(RuntimeError):
    """La plantilla institucional del formato no está disponible."""


def ruta_plantilla_queja() -> Path:
    return RAIZ / 'docs' / 'Formatos' / 'GFPI-Queja-Comite.docx'


# ---------------------------------------------------------------- utilidades

def _sombrear(celda, color=COLOR_ENCABEZADO):
    propiedades = celda._tc.get_or_add_tcPr()
    sombra = OxmlElement('w:shd')
    sombra.set(qn('w:val'), 'clear')
    sombra.set(qn('w:color'), 'auto')
    sombra.set(qn('w:fill'), color)
    propiedades.append(sombra)


def _bordes(tabla):
    propiedades = tabla._tbl.tblPr
    bordes = OxmlElement('w:tblBorders')
    for lado in ('top', 'left', 'bottom', 'right', 'insideH', 'insideV'):
        borde = OxmlElement(f'w:{lado}')
        borde.set(qn('w:val'), 'single')
        borde.set(qn('w:sz'), '4')
        borde.set(qn('w:space'), '0')
        borde.set(qn('w:color'), '808080')
        bordes.append(borde)
    propiedades.append(bordes)


def _repetir_encabezado(fila):
    propiedades = fila._tr.get_or_add_trPr()
    encabezado = OxmlElement('w:tblHeader')
    encabezado.set(qn('w:val'), 'true')
    propiedades.append(encabezado)


def _parrafo(documento, texto='', *, negrita=False, tamano=10, alinear=None, cursiva=False,
             antes=0, despues=4, estilo=None, color=None):
    parrafo = documento.add_paragraph(style=estilo) if estilo else documento.add_paragraph()
    if texto:
        run = parrafo.add_run(texto)
        run.bold = negrita
        run.italic = cursiva
        run.font.size = Pt(tamano)
        if color:
            run.font.color.rgb = color
    formato = parrafo.paragraph_format
    formato.space_before = Pt(antes)
    formato.space_after = Pt(despues)
    if alinear is not None:
        parrafo.alignment = alinear
    else:
        parrafo.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    return parrafo


def _titulo(documento, texto):
    parrafo = _parrafo(documento, texto, negrita=True, tamano=11, antes=10, despues=4,
                       alinear=WD_ALIGN_PARAGRAPH.LEFT)
    parrafo.paragraph_format.keep_with_next = True
    return parrafo


def _subtitulo(documento, texto):
    parrafo = _parrafo(documento, texto, negrita=True, tamano=10, antes=6, despues=2,
                       alinear=WD_ALIGN_PARAGRAPH.LEFT, color=VERDE_SENA)
    parrafo.paragraph_format.keep_with_next = True
    return parrafo


def _vineta(documento, texto, nivel=0):
    parrafo = _parrafo(documento, f'• {texto}', tamano=10, despues=2)
    parrafo.paragraph_format.left_indent = Inches(0.25 + 0.25 * nivel)
    parrafo.paragraph_format.first_line_indent = Inches(-0.15)
    return parrafo


def _tabla(documento, encabezados, filas, anchos=None):
    tabla = documento.add_table(rows=1, cols=len(encabezados))
    tabla.alignment = WD_TABLE_ALIGNMENT.CENTER
    _bordes(tabla)
    for celda, texto in zip(tabla.rows[0].cells, encabezados):
        celda.text = ''
        run = celda.paragraphs[0].add_run(texto)
        run.bold = True
        run.font.size = Pt(9)
        _sombrear(celda)
    _repetir_encabezado(tabla.rows[0])
    for fila in filas:
        celdas = tabla.add_row().cells
        for celda, texto in zip(celdas, fila):
            celda.text = ''
            run = celda.paragraphs[0].add_run(str(texto or ''))
            run.font.size = Pt(9)
    if anchos:
        tabla.autofit = False
        for fila in tabla.rows:
            for celda, ancho in zip(fila.cells, anchos):
                celda.width = Inches(ancho)
    _parrafo(documento, despues=2)
    return tabla


def _insertar_imagen(documento, ruta: Path, descripcion: str, numero: int):
    from PIL import Image

    try:
        with Image.open(ruta) as imagen:
            ancho, alto = imagen.size
    except (OSError, ValueError):
        _vineta(documento, f'Anexo {numero}: {descripcion} (la imagen no se pudo leer).')
        return
    proporcion = ancho / alto if alto else 1
    ancho_in = min(ANCHO_IMAGEN, ALTO_IMAGEN * proporcion)
    parrafo = documento.add_paragraph()
    parrafo.alignment = WD_ALIGN_PARAGRAPH.CENTER
    parrafo.paragraph_format.keep_with_next = True
    parrafo.add_run().add_picture(str(ruta), width=Inches(ancho_in))
    leyenda = _parrafo(documento, f'Anexo {numero}. {descripcion}', cursiva=True, tamano=9,
                       alinear=WD_ALIGN_PARAGRAPH.CENTER, despues=8)
    return leyenda


# ---------------------------------------------------------------- documento

def generar_docx_queja(datos: dict, *, resolver_imagen=None, plantilla_path: Path | None = None):
    """Devuelve (bytes, sha256) del formato con los datos ya preparados.

    ``datos`` lo arma ``formato_queja_datos.datos_formato``; ``resolver_imagen``
    recibe la ruta relativa de un anexo y devuelve un ``Path`` o None.
    """
    plantilla = Path(plantilla_path or ruta_plantilla_queja())
    if not plantilla.is_file():
        raise ErrorPlantillaQueja(f'No se encontró la plantilla institucional: {plantilla.name}')
    documento = docx.Document(str(plantilla))
    aprendices = datos['aprendices']
    masivo = datos.get('masivo', len(aprendices) > 1)

    _parrafo(documento, despues=2)
    _parrafo(documento, 'Generalidades:', negrita=True, alinear=WD_ALIGN_PARAGRAPH.LEFT)
    _parrafo(documento, GENERALIDADES)
    _parrafo(documento, 'FORMATO DE RECEPCIÓN DE QUEJA O INFORME', negrita=True, tamano=11,
             alinear=WD_ALIGN_PARAGRAPH.CENTER, antes=8, despues=6)
    _parrafo(documento, encabezado_informe(
        datos.get('lugar'), datos['fecha'], datos['instructor'], datos['programas'],
        datos['fichas'], plural=len(aprendices) > 1,
    ))
    _tabla(
        documento,
        ('Nombre', 'Número de documento de identidad', 'Correo electrónico', 'Número de celular', 'Ficha'),
        [(a['nombre'], f"{a.get('tipo_documento') or 'CC'} {a['documento']}", a.get('correo') or '',
          a.get('celular') or '', a['ficha']) for a in aprendices],
        anchos=(1.9, 1.3, 1.9, 1.0, 0.8),
    )

    _titulo(documento, 'I. FUNDAMENTO NORMATIVO')
    _parrafo(documento, (
        'La presente actuación se realiza con fundamento en el Acuerdo 009 de 2024 — Reglamento del '
        'Aprendiz SENA, en particular en las disposiciones que se citan a continuación, cuyo texto '
        'vinculante es el del documento oficial:'
    ))
    for fundamento in datos['fundamentos']:
        _vineta(documento, f"{fundamento['referencia']}: {fundamento['cita']}")

    if masivo:
        _subtitulo(documento, 'Resumen de causales por aprendiz')
        _tabla(
            documento, ('N.º', 'Aprendiz', 'Causales', 'Calificación provisional'),
            [(i, a['nombre'], '; '.join(c['titulo'] for c in a['causales']), a['calificacion'])
             for i, a in enumerate(aprendices, start=1)],
            anchos=(0.4, 1.8, 3.6, 1.1),
        )

    _titulo(documento, 'II. CIRCUNSTANCIAS DE TIEMPO, MODO Y LUGAR')
    if masivo and datos.get('relato_comun'):
        for bloque in _bloques(datos['relato_comun']):
            _parrafo(documento, bloque)
    for indice, aprendiz in enumerate(aprendices, start=1):
        if masivo:
            _subtitulo(documento, f"{indice}. {aprendiz['nombre']} — {aprendiz.get('tipo_documento') or 'CC'} "
                                  f"{aprendiz['documento']} (ficha {aprendiz['ficha']})")
        for bloque in _bloques(aprendiz.get('relato')):
            _parrafo(documento, bloque)
        for causal in aprendiz['causales']:
            _parrafo(documento, causal['parrafo'], despues=2)
            for linea in causal.get('detalle') or []:
                _vineta(documento, linea, nivel=1)
        if aprendiz.get('cronologia'):
            _parrafo(documento, 'Cronología registrada en la plataforma (hechos más recientes):', negrita=True,
                     alinear=WD_ALIGN_PARAGRAPH.LEFT, antes=4, despues=2)
            _tabla(documento, ('Fecha', 'Hecho'), aprendiz['cronologia'], anchos=(1.1, 5.8))

    _titulo(documento, 'III. MEDIDAS FORMATIVAS PREVIAS (Art. 46)')
    for aprendiz in aprendices:
        if masivo:
            _subtitulo(documento, aprendiz['nombre'])
        for linea in (aprendiz.get('medidas') or '').split('\n'):
            if linea.strip():
                _vineta(documento, linea.strip())
        madurez = aprendiz.get('madurez')
        if madurez:
            _parrafo(documento, madurez, cursiva=True, tamano=9)

    _titulo(documento, 'IV. TIPO Y CALIFICACIÓN PROVISIONAL DE LA FALTA')
    _tabla(
        documento, ('Aprendiz', 'Tipo de falta', 'Calificación provisional'),
        [(a['nombre'], a['tipo_falta'], a['calificacion']) for a in aprendices],
        anchos=(2.8, 2.2, 1.8),
    )
    _parrafo(documento, (
        'La calificación es provisional (Art. 51, num. 2, lit. e). La calificación definitiva '
        'corresponde al Comité de Evaluación y Seguimiento, considerando las causales de atenuación '
        'y agravación del Artículo 42 y los criterios de los Artículos 43 y 44.'
    ), cursiva=True, tamano=9)

    _titulo(documento, 'V. DOCUMENTACIÓN Y SOPORTES')
    _parrafo(documento, 'Para sustentar el presente informe se dispone de la siguiente documentación y soportes:')
    for aprendiz in aprendices:
        if masivo:
            _subtitulo(documento, aprendiz['nombre'])
        for soporte in aprendiz.get('soportes') or []:
            _vineta(documento, soporte)
    numero = 0
    imagenes = [(a, e) for a in aprendices for e in a.get('evidencias') or [] if e.get('tipo') == 'imagen']
    if imagenes:
        _subtitulo(documento, 'Anexos fotográficos')
        for aprendiz, evidencia in imagenes:
            ruta = resolver_imagen(evidencia['ruta']) if resolver_imagen else None
            numero += 1
            descripcion = evidencia['descripcion'] + (f" ({aprendiz['nombre']})" if masivo else '')
            if ruta and Path(ruta).is_file():
                _insertar_imagen(documento, Path(ruta), descripcion, numero)
            else:
                _vineta(documento, f'Anexo {numero}: {descripcion} (archivo no disponible).')

    _titulo(documento, 'VI. SOLICITUD AL COMITÉ')
    _parrafo(documento, SOLICITUD_COMITE)
    plazos = datos.get('plazos')
    if plazos:
        _parrafo(documento, (
            f"Fecha de radicación del informe: {fecha_larga(plazos['fecha_informe'])}. Citación a más "
            f"tardar el {fecha_larga(plazos['citacion_limite'])} y sesión del comité a más tardar el "
            f"{fecha_larga(plazos['sesion_limite'])} (días hábiles, Art. 51)."
        ), tamano=9)

    _parrafo(documento, despues=14)
    _parrafo(documento, 'Firma:', alinear=WD_ALIGN_PARAGRAPH.LEFT, despues=28)
    _parrafo(documento, '_______________________________________', alinear=WD_ALIGN_PARAGRAPH.LEFT, despues=0)
    _parrafo(documento, datos['instructor'].upper(), negrita=True, alinear=WD_ALIGN_PARAGRAPH.LEFT, despues=0)
    _parrafo(documento, 'Instructor(a) — quien presenta la queja o informe', alinear=WD_ALIGN_PARAGRAPH.LEFT,
             despues=0)
    if datos.get('codigo'):
        _parrafo(documento, f"Radicado interno: {datos['codigo']}", tamano=8,
                 alinear=WD_ALIGN_PARAGRAPH.LEFT, antes=10)

    salida = io.BytesIO()
    documento.save(salida)
    contenido = salida.getvalue()
    return contenido, hashlib.sha256(contenido).hexdigest()


def _bloques(texto):
    return [bloque.strip() for bloque in (texto or '').split('\n') if bloque.strip()]
