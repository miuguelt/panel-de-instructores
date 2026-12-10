"""Pruebas unitarias del generador DOCX oficial GOR-F-084 V02."""

from __future__ import annotations

import io
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import docx
import pytest
from PIL import Image

from app.services.actas_docx import generar_docx_acta, ruta_plantilla_gor_f_084


def _crear_png(ruta: Path, tamano=(180, 60)) -> Path:
    Image.new('RGB', tamano, color=(30, 120, 45)).save(ruta)
    return ruta


def test_plantilla_oficial_existe():
    assert ruta_plantilla_gor_f_084().is_file()


def test_generar_docx_sin_instrucciones_con_clonado_e_imagenes(tmp_path):
    img_firma = _crear_png(tmp_path / 'firma.png')
    img_anexo = _crear_png(tmp_path / 'captura.png')
    archivo_corrupto = tmp_path / 'roto.png'
    archivo_corrupto.write_bytes(b'no-es-png')

    acta = SimpleNamespace(
        tipo='inicio',
        numero_acta='07',
        titulo_reunion='ALISTAMIENTO FICHA 2931558',
        ciudad='Vélez, Santander',
        fecha_reunion=date(2026, 12, 3),
        hora_inicio='08:00',
        hora_fin='10:00',
        lugar_enlace='Ambiente 201',
        direccion_regional_centro='Regional Santander / CGAO',
        agenda='1. Inducción\n2. Alistamiento',
        objetivos='1. Realizar alistamiento inicial',
        desarrollo='1. Cronograma\n2. Recursos',
        conclusiones='Ficha lista para iniciar.',
        anexos_texto='Listado oficial de aprendices.',
        datos_dict={
            'codigo_proyecto': '2795500',
            'modalidad': 'Presencial',
            'ambientes_equipos': 'Sala de software',
            'materiales_disponibles': 'Sí',
            'perfil_instructores': 'Ingeniero de sistemas',
        },
        compromisos=[
            {
                'actividad': f'Compromiso {i}',
                'fecha': '03/12/2026',
                'responsable': f'Responsable {i}',
                'firma_texto': 'Virtual',
                'firma_imagen_ruta': 'firma.png' if i == 0 else ('roto.png' if i == 1 else ''),
            }
            for i in range(6)
        ],
        asistentes=[
            {
                'nombre': f'Participante {i}',
                'dependencia': 'INSTRUCTOR',
                'aprueba': 'SI',
                'observacion': 'Conforme',
                'firma_texto': 'Firma digital',
                'firma_imagen_ruta': 'firma.png' if i == 0 else '',
            }
            for i in range(5)
        ],
        anexos_imagenes=[
            {'titulo': 'Evidencia reunión', 'ruta': 'captura.png', 'nombre_original': 'captura.png'},
            {'titulo': 'Faltante', 'ruta': 'no_existe.png', 'nombre_original': 'no_existe.png'},
        ],
    )

    rutas = {
        'firma.png': img_firma,
        'captura.png': img_anexo,
        'roto.png': archivo_corrupto,
    }
    contenido, sha256 = generar_docx_acta(
        acta,
        resolver_ruta_imagen=lambda rel: rutas.get(rel),
    )

    assert len(sha256) == 64
    doc = docx.Document(io.BytesIO(contenido))
    assert len(doc.tables) == 1
    tabla = doc.tables[0]
    # 24 filas base + 2 filas extra compromisos + 1 fila extra asistentes
    assert len(tabla.rows) == 27
    assert 'ACTA No. 07' in tabla.rows[0].cells[0].text
    assert 'ALISTAMIENTO FICHA 2931558' in tabla.rows[1].cells[0].text
    assert 'Vélez, Santander, 03/12/2026' in tabla.rows[2].cells[3].text
    assert '2795500' in tabla.rows[7].cells[0].text
    assert 'Compromiso 5' in tabla.rows[17].cells[0].text
    assert 'Participante 4' in tabla.rows[24].cells[0].text
    assert 'Evidencia reunión' in tabla.rows[26].cells[0].text
    assert all('Instrucciones' not in p.text for p in doc.paragraphs)
    # Verifica que se incrustaron las 3 imágenes válidas (2 firmas + 1 anexo)
    assert len(doc.inline_shapes) >= 3


def test_generar_docx_falla_si_no_hay_plantilla(tmp_path):
    acta = SimpleNamespace(
        tipo='cierre',
        numero_acta='01',
        titulo_reunion='CIERRE',
        ciudad='Vélez',
        fecha_reunion=date(2026, 12, 3),
        hora_inicio='08:00',
        hora_fin='10:00',
        lugar_enlace='Sede Vélez',
        direccion_regional_centro='Regional Santander',
        agenda='1.',
        objetivos='1.',
        desarrollo='1.',
        conclusiones='OK',
        anexos_texto='',
        datos_dict={},
        compromisos=[],
        asistentes=[],
        anexos_imagenes=[],
    )
    with pytest.raises(FileNotFoundError):
        generar_docx_acta(acta, plantilla_path=tmp_path / 'inexistente.docx')


def test_generar_docx_imagen_vertical_y_textos_vacios(tmp_path):
    img_alta = _crear_png(tmp_path / 'alta.png', tamano=(40, 240))
    acta = SimpleNamespace(
        tipo='avance',
        numero_acta='02',
        titulo_reunion='AVANCE',
        ciudad='Vélez',
        fecha_reunion=date(2026, 12, 3),
        hora_inicio='09:00',
        hora_fin='11:00',
        lugar_enlace='Virtual',
        direccion_regional_centro='CGAO',
        agenda='',
        objetivos='',
        desarrollo='',
        conclusiones='',
        anexos_texto='',
        datos_dict={},
        compromisos=[{'actividad': 'Seguir', 'fecha': '04/12/2026', 'responsable': 'Equipo', 'firma_texto': '', 'firma_imagen_ruta': 'alta.png'}],
        asistentes=[{'nombre': 'Ana', 'dependencia': 'SENA', 'aprueba': 'SI', 'observacion': '', 'firma_texto': '', 'firma_imagen_ruta': 'alta.png'}],
        anexos_imagenes=[],
    )
    contenido, _ = generar_docx_acta(acta, resolver_ruta_imagen=lambda rel: img_alta if rel == 'alta.png' else None)
    doc = docx.Document(io.BytesIO(contenido))
    assert len(doc.inline_shapes) == 2


def test_generar_docx_avance_con_subtablas_y_formato_enriquecido():
    acta = SimpleNamespace(
        tipo='avance',
        numero_acta='03',
        titulo_reunion='SEGUIMIENTO Y AVANCE DE FORMACIÓN — FICHA 2931558',
        ciudad='Vélez, Santander',
        fecha_reunion=date(2026, 12, 5),
        hora_inicio='08:00',
        hora_fin='10:00',
        lugar_enlace='Sede Vélez',
        direccion_regional_centro='Regional Santander / CGAO',
        agenda='1. Revisión de avance\n2. Competencias',
        objetivos='1. Evaluar avance académico',
        desarrollo=(
            '1. Revisión del avance cronológico:\n'
            'Resumen general del avance.\n'
            '• Modalidad de formación: Presencial\n'
            '  - Subdetalle de ambiente'
        ),
        conclusiones='1. Conclusión de prueba.',
        anexos_texto='Reporte de juicios.',
        datos_dict={
            'tabla_fases': [
                {'fase': 'Inducción', 'fecha_inicio': '01/02/2025', 'fecha_fin': '05/02/2025', 'duracion': '48 horas'},
                {'fase': 'Análisis', 'fecha_inicio': '06/02/2025', 'fecha_fin': '06/05/2025', 'duracion': '3 meses, 0 días'},
            ],
            'tabla_competencias': [
                {
                    'numero': 1,
                    'competencia': '220501092 - Especificación de requisitos',
                    'evaluados': 8,
                    'por_evaluar': 0,
                    'observaciones': 'Se evalúan los 2 RAPs.',
                },
            ],
        },
        compromisos=[],
        asistentes=[],
        anexos_imagenes=[],
    )
    contenido, _ = generar_docx_acta(acta)
    doc = docx.Document(io.BytesIO(contenido))
    assert len(doc.tables) == 1
    celda_desarrollo = doc.tables[0].rows[7].cells[0]
    assert len(celda_desarrollo.tables) == 2
    assert 'Fases del proyecto formativo' in celda_desarrollo.tables[0].rows[0].cells[0].text
    assert 'Inducción' in celda_desarrollo.tables[0].rows[1].cells[0].text
    assert 'Nombre de la competencia' in celda_desarrollo.tables[1].rows[0].cells[0].text
    assert '220501092 - Especificación de requisitos' in celda_desarrollo.tables[1].rows[1].cells[0].text
    # Título numerado en negrita y viñeta con etiqueta en negrita
    assert celda_desarrollo.paragraphs[0].runs[0].bold is True
    p_viñeta = next(p for p in celda_desarrollo.paragraphs if 'Modalidad de formación:' in p.text)
    assert p_viñeta.runs[0].bold is True


def test_justificacion_jerarquia_tres_niveles_y_continuidad_sin_huecos():
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml.ns import qn

    acta = SimpleNamespace(
        tipo='inicio',
        numero_acta='08',
        titulo_reunion='ALISTAMIENTO FICHA 2931558',
        ciudad='Vélez, Santander',
        fecha_reunion=date(2026, 12, 5),
        hora_inicio='08:00',
        hora_fin='10:00',
        lugar_enlace='Sede Vélez',
        direccion_regional_centro='Regional Santander / CGAO',
        agenda=(
            '1. Punto corto de agenda.\n'
            '2. Punto suficientemente extenso de agenda que supera los ciento treinta caracteres '
            'para validar que no pierda su estilo ni su formato numerado uniforme.'
        ),
        objetivos='1. Objetivo general de verificación inicial.',
        desarrollo=(
            '1. Verificación inicial del programa:\n'
            'Párrafo narrativo completo del primer bloque para validar justificación e indentación.\n'
            '\n'
            '1.1 Equipo ejecutor:\n'
            '  - Miguel Tejedor — Instructor responsable\n'
            '2. Alistamiento de competencias:\n'
            '• Competencias del programa registradas (2):\n'
            '  1. 220501092 - Especificación de requisitos (144 h)\n'
            '  2. 220501096 - Construcción del software (288 h)\n'
            '• Fases del proyecto:\n'
            '  - ANÁLISIS — Especificar requisitos'
        ),
        conclusiones=(
            '1. Conclusión principal de verificación.\n'
            'Siendo las 10:00 del 05/12/2026, se da por terminada la reunión y se suscribe la presente acta.'
        ),
        anexos_texto='Listado oficial de aprendices matriculados.',
        datos_dict={
            'resumen_alistamiento': [
                {'aspecto': 'Programa y ficha', 'detalle': 'ADSO (Ficha 2931558)'},
                {'aspecto': 'Modalidad y lugar', 'detalle': 'Presencial — Sede Vélez'},
            ],
            'tabla_fases': [
                {'fase': 'Inducción', 'fecha_inicio': '01/02/2025', 'fecha_fin': '05/02/2025', 'duracion': '48 horas'},
            ],
        },
        compromisos=[
            {'actividad': 'Cargar planeación pedagógica.', 'fecha': '05/12/2026', 'responsable': 'Equipo', 'firma_texto': 'OK', 'firma_imagen_ruta': ''},
        ],
        asistentes=[
            {'nombre': 'Miguel Tejedor', 'dependencia': 'SENA', 'aprueba': 'SI', 'observacion': 'Conforme con el acta.', 'firma_texto': 'Virtual', 'firma_imagen_ruta': ''},
        ],
        anexos_imagenes=[],
    )

    contenido, _ = generar_docx_acta(acta)
    doc = docx.Document(io.BytesIO(contenido))
    # No quedan párrafos vacíos fuera de la tabla principal
    assert len(doc.paragraphs) == 0

    tabla = doc.tables[0]
    # Agenda: ambos ítems deben mantener prefijo en negrita y cuerpo justificado sin importar longitud
    agenda_ps = [p for p in tabla.rows[4].cells[0].paragraphs if p.text.strip()]
    assert len(agenda_ps) == 3
    for item_p in agenda_ps[1:]:
        assert item_p.alignment == WD_ALIGN_PARAGRAPH.JUSTIFY
        assert item_p.runs[0].bold is True
        assert item_p.runs[1].bold is False

    celda_des = tabla.rows[7].cells[0]
    # 2 subtablas: resumen_alistamiento + tabla_fases
    assert len(celda_des.tables) == 2
    p_titulo = next(p for p in celda_des.paragraphs if p.text.startswith('1. Verificación'))
    assert p_titulo.alignment == WD_ALIGN_PARAGRAPH.LEFT
    assert p_titulo.runs[0].bold is True
    assert p_titulo.paragraph_format.keep_with_next is not True

    p_titulo_2 = next(p for p in celda_des.paragraphs if p.text.startswith('2. Alistamiento'))
    assert p_titulo_2.paragraph_format.keep_with_next is True

    p_narr = next(p for p in celda_des.paragraphs if p.text.startswith('Párrafo narrativo'))
    assert p_narr.alignment == WD_ALIGN_PARAGRAPH.JUSTIFY
    assert p_narr.paragraph_format.left_indent > 0

    # '  1. 220501092...' debe ser sublista indentada y justificada, NO título principal en negrita completa
    p_comp1 = next(p for p in celda_des.paragraphs if '220501092' in p.text)
    assert p_comp1.alignment == WD_ALIGN_PARAGRAPH.JUSTIFY
    assert p_comp1.paragraph_format.left_indent > p_narr.paragraph_format.left_indent
    assert p_comp1.runs[0].bold is True
    assert p_comp1.runs[1].bold is False

    # Subviñeta de aprendiz/instructor resalta el nombre antes de ' — '
    p_inst = next(p for p in celda_des.paragraphs if 'Miguel Tejedor' in p.text)
    assert p_inst.text.startswith('◦ ')
    assert p_inst.alignment == WD_ALIGN_PARAGRAPH.JUSTIFY
    assert p_inst.runs[1].bold is True

    # Párrafo obligatorio tras la última subtabla es compacto (1 pt, sin texto) para evitar saltos en blanco
    ultimo_p = celda_des.paragraphs[-1]
    assert ultimo_p.text == ''
    assert ultimo_p.paragraph_format.space_after == 0

    # Compromisos y asistentes tienen cantSplit y alineación diferenciada
    fila_comp = tabla.rows[12]
    assert fila_comp._tr.xpath('.//w:cantSplit') != []
    assert fila_comp.cells[0].paragraphs[0].alignment == WD_ALIGN_PARAGRAPH.JUSTIFY
    assert fila_comp.cells[2].paragraphs[0].alignment == WD_ALIGN_PARAGRAPH.CENTER

    fila_asist = tabla.rows[18]
    assert fila_asist._tr.xpath('.//w:cantSplit') != []
    assert fila_asist.cells[4].paragraphs[0].alignment == WD_ALIGN_PARAGRAPH.CENTER
    assert fila_asist.cells[6].paragraphs[0].alignment == WD_ALIGN_PARAGRAPH.JUSTIFY

    # Barras de sección tienen keep_with_next para evitar títulos huérfanos
    assert tabla.rows[6].cells[0].paragraphs[0].paragraph_format.keep_with_next is True
    assert tabla.rows[8].cells[0].paragraphs[0].paragraph_format.keep_with_next is True
    assert tabla.rows[10].cells[0].paragraphs[0].paragraph_format.keep_with_next is True
    assert tabla.rows[16].cells[0].paragraphs[0].paragraph_format.keep_with_next is True
    # Primer párrafo (p[0]) de celdas multipárrafo NO tiene keep_with_next para evitar saltos de hoja
    for idx_celda in (4, 5, 7, 9, 23):
        p0 = tabla.rows[idx_celda].cells[0].paragraphs[0]
        assert p0.paragraph_format.keep_with_next is not True

    # Conserva exactamente 1 sección con encabezado SENA y pie oficial GOR-F-084 V02 (sin GD-F-007)
    assert len(doc.sections) == 1
    sec = doc.sections[0]
    assert sec.header._element.xpath('.//a:blip') or sec.header._element.xpath('.//v:imagedata')
    footer_txt = ''.join(sec.footer._element.itertext())
    assert 'GOR-F-084 V02' in footer_txt
    assert 'GD-F-007' not in footer_txt

    # Desarrollo NO tiene cantSplit directo para que fluya continuo entre páginas
    assert tabla.rows[7]._tr.xpath('./w:trPr/w:cantSplit') == []
    # Sin atributos de salto de página manual en párrafos
    assert all(not p._p.xpath('.//w:br[@w:type="page"]') for p in celda_des.paragraphs)
    assert qn('w:tc') is not None


def test_microtablas_avance_cierre_y_subincisos_lista():
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml.ns import qn

    acta = SimpleNamespace(
        tipo='cierre',
        numero_acta='09',
        titulo_reunion='CIERRE FICHA 2931558',
        ciudad='Vélez, Santander',
        fecha_reunion=date(2026, 12, 5),
        hora_inicio='08:00',
        hora_fin='10:00',
        lugar_enlace='Sede Vélez',
        direccion_regional_centro='Regional Santander / CGAO',
        agenda='• Verificación general\n  - Subdetalle en lista',
        objetivos='1. Evaluar cierre lectivo.',
        desarrollo=(
            '2. Consolidado de competencias desarrolladas:\n'
            'a) Subinciso sin sangría inicial.\n'
            '  b) Subinciso con sangría inicial.\n'
            '3. Estado final de aprendices:\n'
            'Resumen de estado de aprendices.'
        ),
        conclusiones='1. Cierre validado.',
        anexos_texto='Reporte de juicios.',
        datos_dict={
            'resumen_cierre': [
                {'grupo': 'Sin RAPs pendientes', 'cantidad': '10', 'detalle': 'Listos para etapa productiva.'},
            ],
            'tabla_competencias': [
                {'numero': 1, 'competencia': '220501092 - Requisitos', 'evaluados': 10, 'por_evaluar': 0, 'observaciones': 'Aprobada.'},
            ],
            'tabla_aprendices_cierre': [
                {'nombre': 'Laura Gómez', 'documento': 'CC 1001234567', 'estado': 'En formación', 'observacion': 'Al día.'},
            ],
        },
        compromisos=[],
        asistentes=[],
        anexos_imagenes=[],
    )

    contenido, _ = generar_docx_acta(acta)
    doc = docx.Document(io.BytesIO(contenido))
    tabla = doc.tables[0]
    # Compromisos y asistentes mantienen mínimo 4 filas oficiales GOR-F-084
    assert len(tabla.rows) == 24
    celda_des = tabla.rows[7].cells[0]
    assert len(celda_des.tables) == 3
    assert 'Detalle de competencias' in celda_des.text
    assert 'Resumen cuantitativo del estado de aprendices' in celda_des.text
    assert 'Estado final detallado de aprendices' in celda_des.text
    assert 'Laura Gómez' in celda_des.tables[2].rows[1].cells[0].text

    # Verifica orden intercalado XML: tabla_competencias aparece antes de "3. Estado final"
    hijos_orden = [
        'tbl' if el.tag.endswith('}tbl') else ''.join(el.itertext()).strip()
        for el in celda_des._tc
        if el.tag.endswith('}tbl') or ''.join(el.itertext()).strip()
    ]
    idx_tbl_comp = hijos_orden.index('tbl')
    idx_tit_3 = next(i for i, val in enumerate(hijos_orden) if val.startswith('3. Estado final'))
    assert idx_tbl_comp < idx_tit_3

    # Verifica encabezado repetible, keep_with_next y tblLayout fixed en subtabla
    sub_comp = celda_des.tables[0]
    assert sub_comp._tbl.tblPr.xpath('./w:tblLayout[@w:type="fixed"]') != []
    assert sub_comp.rows[0]._tr.xpath('./w:trPr/w:tblHeader') != []
    assert sub_comp.rows[0].cells[0].paragraphs[0].paragraph_format.keep_with_next is True
    assert sub_comp.rows[1]._tr.xpath('./w:trPr/w:cantSplit') != []

    p_sub_a = next(p for p in celda_des.paragraphs if p.text.startswith('a) '))
    assert p_sub_a.alignment == WD_ALIGN_PARAGRAPH.JUSTIFY
    assert p_sub_a.runs[0].bold is True
    p_sub_b = next(p for p in celda_des.paragraphs if p.text.startswith('b) '))
    assert p_sub_b.alignment == WD_ALIGN_PARAGRAPH.JUSTIFY
    agenda_ps = [p for p in tabla.rows[4].cells[0].paragraphs if p.text.strip()]
    assert any(p.text.startswith('◦ ') for p in agenda_ps)


def _acta_con_firmas(rutas_firma: list[str]) -> SimpleNamespace:
    return SimpleNamespace(
        tipo='avance',
        numero_acta='09',
        titulo_reunion='SEGUIMIENTO',
        ciudad='Vélez, Santander',
        fecha_reunion=date(2026, 12, 3),
        hora_inicio='08:00',
        hora_fin='10:00',
        lugar_enlace='Ambiente 201',
        direccion_regional_centro='Regional Santander / CGAO',
        agenda='1. Seguimiento',
        objetivos='1. Revisar',
        desarrollo='1. Avance:\nTexto\n2. Aprendices:\nTexto',
        conclusiones='Listo.',
        anexos_texto='',
        datos_dict={
            'resumen_estados': [{'estado': 'En formación', 'cantidad': '1', 'porcentaje': '100 %'}],
            'aprendices_por_estado': [
                {'estado': 'En formación', 'cantidad': 1, 'aprendices': [
                    {'nombre': 'Laura Gómez', 'documento': 'CC 1', 'observacion': 'Al día.'},
                ]},
            ],
        },
        compromisos=[],
        asistentes=[
            {'nombre': f'P{i}', 'dependencia': 'SENA', 'aprueba': 'SI', 'observacion': '', 'firma_texto': '',
             'firma_imagen_ruta': ruta}
            for i, ruta in enumerate(rutas_firma)
        ],
        anexos_imagenes=[],
    )


def test_firmas_de_cualquier_tamano_se_insertan_con_el_mismo_ancho_fijo(tmp_path):
    from docx.shared import Inches

    from app.services.actas_docx import ALTO_FIRMA_IN, ANCHO_FIRMA_IN

    ancha = tmp_path / 'ancha.png'
    Image.new('RGB', (1600, 200), 'white').save(ancha)
    with Image.open(ancha) as img:
        img.paste((10, 10, 60), (100, 80, 1500, 120))
        img.save(ancha)
    cuadrada = _crear_png(tmp_path / 'cuadrada.png', tamano=(400, 400))
    blanca = tmp_path / 'blanca.png'
    Image.new('RGB', (200, 100), 'white').save(blanca)

    rutas = {'ancha.png': ancha, 'cuadrada.png': cuadrada, 'blanca.png': blanca}
    contenido, _ = generar_docx_acta(
        _acta_con_firmas(list(rutas)),
        resolver_ruta_imagen=lambda rel: rutas.get(rel),
    )
    doc = docx.Document(io.BytesIO(contenido))
    anchos = [shape.width for shape in doc.inline_shapes]
    altos = [shape.height for shape in doc.inline_shapes]
    assert ANCHO_FIRMA_IN / ALTO_FIRMA_IN == pytest.approx(3)
    # Firmas normalizadas: mismo ancho y proporción 3:1.
    assert anchos[:2] == [Inches(ANCHO_FIRMA_IN), Inches(ANCHO_FIRMA_IN)]
    assert altos[0] == pytest.approx(Inches(ALTO_FIRMA_IN), rel=0.01)
    # Una imagen sin trazo no se puede normalizar: se conserva el respaldo histórico.
    assert len(anchos) == 3
    assert anchos[2] <= Inches(1.15)

    celda = doc.tables[0].rows[7].cells[0]
    assert 'Resumen de aprendices por estado:' in celda.text
    assert 'En formación (1 aprendiz):' in celda.text
    assert len(celda.tables) == 2
    assert celda.tables[1].rows[0].cells[0].text == 'No.'
    assert celda.tables[1].rows[1].cells[1].text == 'Laura Gómez'
