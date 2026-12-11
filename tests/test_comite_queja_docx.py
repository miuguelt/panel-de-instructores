"""Formato DOCX de queja o informe al comité: plantilla limpia, secciones y anexos."""

from __future__ import annotations

import hashlib
import io
from datetime import date

import docx
import pytest
from PIL import Image

from app.services.causales_comite import evaluar_causales
from app.services.comite_queja_docx import ErrorPlantillaQueja, generar_docx_queja, ruta_plantilla_queja
from app.services.debido_proceso import plazos_comite
from app.services.normativa_sena import fundamentos_de
from app.services.redaccion_queja import detalle_evidencia, parrafo_causal


def _texto(documento):
    parrafos = [p.text for p in documento.paragraphs]
    celdas = [c.text for t in documento.tables for f in t.rows for c in f.cells]
    return '\n'.join(parrafos + celdas)


def _aprendiz(nombre, documento, evidencias=()):
    causales = evaluar_causales({'registros': [(date(2026, 2, d), 'FALTA') for d in (2, 3, 4)]})
    return {
        'nombre': nombre, 'documento': documento, 'tipo_documento': 'CC', 'correo': '', 'celular': '',
        'ficha': '2931558', 'programa': 'ADSO', 'tipo_falta': 'Deserción', 'calificacion': 'Grave',
        'relato': 'Faltó tres sesiones seguidas sin excusa.\n\nNo respondió llamadas.',
        'causales': [{'titulo': c['titulo'], 'parrafo': parrafo_causal(c, 1), 'detalle': detalle_evidencia(c)}
                     for c in causales],
        'medidas': 'No se registran medidas.', 'madurez': 'Procede la remisión directa.',
        'soportes': ['Registro de asistencia.'], 'evidencias': list(evidencias),
    }


def _datos(aprendices, **extra):
    base = {
        'lugar': 'Málaga', 'fecha': date(2026, 3, 2), 'instructor': 'Ana Díaz', 'programas': ['ADSO'],
        'fichas': ['2931558'], 'aprendices': aprendices, 'relato_comun': None,
        'fundamentos': fundamentos_de('consecutivas_injustificadas', 'procedimiento_comite'),
        'plazos': plazos_comite(date(2026, 3, 2)), 'codigo': None,
    }
    base.update(extra)
    return base


def test_plantilla_versionada_no_tiene_datos_personales():
    plantilla = docx.Document(str(ruta_plantilla_queja()))
    texto = _texto(plantilla)
    assert 'RECEPCIÓN DE QUEJA' in texto.upper()
    assert '@' not in texto
    assert not any(ch.isdigit() and len(token) >= 7 for token in texto.split() for ch in token[:1])
    assert plantilla.core_properties.author == 'SENA'


def test_individual_con_anexo_y_hash(tmp_path):
    ruta = tmp_path / 'chat.png'
    Image.new('RGB', (60, 40), (10, 120, 200)).save(ruta)
    ilegible = tmp_path / 'roto.png'
    ilegible.write_bytes(b'no es imagen')
    evidencias = [
        {'tipo': 'imagen', 'ruta': 'comite/chat.png', 'descripcion': 'Chat sin respuesta'},
        {'tipo': 'imagen', 'ruta': 'comite/roto.png', 'descripcion': 'Captura dañada'},
        {'tipo': 'imagen', 'ruta': 'comite/no_existe.png', 'descripcion': 'Perdida'},
        {'tipo': 'enlace', 'url': 'https://drive.example/x', 'descripcion': 'Carpeta'},
    ]
    rutas = {'comite/chat.png': ruta, 'comite/roto.png': ilegible}
    contenido, sha = generar_docx_queja(_datos([_aprendiz('LAURA GÓMEZ', '1001234567', evidencias)]),
                                        resolver_imagen=rutas.get)
    assert sha == hashlib.sha256(contenido).hexdigest()
    documento = docx.Document(io.BytesIO(contenido))
    texto = _texto(documento)
    for seccion in ('FORMATO DE RECEPCIÓN DE QUEJA O INFORME', 'I. FUNDAMENTO NORMATIVO',
                    'II. CIRCUNSTANCIAS DE TIEMPO, MODO Y LUGAR', 'III. MEDIDAS FORMATIVAS PREVIAS',
                    'IV. TIPO Y CALIFICACIÓN PROVISIONAL', 'V. DOCUMENTACIÓN Y SOPORTES',
                    'VI. SOLICITUD AL COMITÉ'):
        assert seccion in texto, seccion
    assert 'LAURA GÓMEZ' in texto and 'CC 1001234567' in texto
    assert 'Resumen de causales por aprendiz' not in texto
    assert 'Anexo 1. Chat sin respuesta' in texto
    assert 'la imagen no se pudo leer' in texto
    assert len(documento.inline_shapes) == 1


def test_masivo_incluye_resumen_y_relato_comun():
    datos = _datos([_aprendiz('LAURA GÓMEZ', '1001234567'), _aprendiz('CARLOS PÉREZ', '1009876543')],
                   relato_comun='Ambos aprendices dejaron de asistir en la misma semana.', plazos=None)
    contenido, _ = generar_docx_queja(datos)
    texto = _texto(docx.Document(io.BytesIO(contenido)))
    assert 'Resumen de causales por aprendiz' in texto
    assert 'Ambos aprendices dejaron de asistir' in texto
    assert 'de las personas que listo a continuación' in texto


def test_plantilla_ausente(tmp_path):
    with pytest.raises(ErrorPlantillaQueja, match='plantilla institucional'):
        generar_docx_queja(_datos([_aprendiz('X', '1')]), plantilla_path=tmp_path / 'falta.docx')


def test_la_plantilla_institucional_se_versiona_y_se_empaqueta():
    """Sin la plantilla, el formato de queja falla en otros equipos y en producción."""
    from pathlib import Path

    plantilla = ruta_plantilla_queja()
    assert plantilla.is_file()
    raiz = Path(__file__).resolve().parent.parent
    excepcion = f'!docs/Formatos/{plantilla.name}'
    for nombre in ('.gitignore', '.dockerignore'):
        lineas = (raiz / nombre).read_text(encoding='utf-8').splitlines()
        assert excepcion in lineas, f'{nombre} debe incluir la plantilla de la queja'


def test_cada_plantilla_versionada_esta_autorizada_y_empaquetada():
    """Toda excepción de docs/Formatos en .gitignore debe estar en la lista de activos públicos y en .dockerignore.

    Sin la entrada en .devbrain/public-assets.allowlist, la compuerta de higiene del repositorio
    bloquea el push; sin la de .dockerignore, la plantilla no llega a producción.
    """
    from pathlib import Path

    raiz = Path(__file__).resolve().parent.parent

    def _lineas(nombre):
        return {linea.strip() for linea in (raiz / nombre).read_text(encoding='utf-8').splitlines()}

    excepciones = {linea for linea in _lineas('.gitignore') if linea.startswith('!docs/Formatos/')}
    assert excepciones, '.gitignore debe declarar las plantillas oficiales de docs/Formatos'
    autorizadas = _lineas('.devbrain/public-assets.allowlist')
    empaquetadas = _lineas('.dockerignore')
    for excepcion in sorted(excepciones):
        ruta = excepcion.removeprefix('!')
        assert (raiz / ruta).is_file(), f'{ruta} está exceptuada en .gitignore pero no existe'
        assert ruta in autorizadas, f'{ruta} falta en .devbrain/public-assets.allowlist'
        assert excepcion in empaquetadas, f'{ruta} falta en .dockerignore'
