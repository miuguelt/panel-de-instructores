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
