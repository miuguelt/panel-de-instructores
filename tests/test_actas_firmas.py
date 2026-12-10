"""Tier 1: normalización pura de firmas y anexos gráficos de actas (sin mocks)."""

from __future__ import annotations

import io

import pytest
from PIL import Image, ImageDraw

from app.services.actas_firmas import (
    FORMATOS_IMAGEN_ACTA,
    LIENZO_FIRMA,
    MAX_BYTES_FIRMA,
    ErrorFirma,
    extension_de,
    normalizar_firma,
    normalizar_imagen_anexo,
    validar_nombre_imagen,
)
from app.services.archivos_validacion import ErrorArchivo


def _firma(formato: str, *, tamano=(640, 480), exif_orientacion: int | None = None) -> bytes:
    img = Image.new('RGB', tamano, 'white')
    ImageDraw.Draw(img).line((60, tamano[1] // 2 + 30, tamano[0] - 80, tamano[1] // 2 - 10), fill=(15, 25, 90), width=9)
    buf = io.BytesIO()
    kwargs = {}
    if exif_orientacion:
        exif = Image.Exif()
        exif[0x0112] = exif_orientacion
        kwargs['exif'] = exif
    img.save(buf, format=formato, **kwargs)
    return buf.getvalue()


def _abrir(contenido: bytes) -> Image.Image:
    return Image.open(io.BytesIO(contenido))


@pytest.mark.parametrize('formato', ['PNG', 'JPEG', 'WEBP', 'GIF', 'BMP', 'TIFF'])
def test_todos_los_formatos_terminan_en_lienzo_png_transparente(formato):
    salida = normalizar_firma(_firma(formato))
    img = _abrir(salida)
    assert img.format == 'PNG'
    assert img.size == LIENZO_FIRMA
    assert img.mode == 'RGBA'
    for esquina in ((0, 0), (899, 0), (0, 299), (899, 299)):
        assert img.getpixel(esquina)[3] == 0
    izquierda, arriba, derecha, abajo = img.getchannel('A').getbbox()
    # El trazo ocupa el ancho útil (márgenes del 6 %) y queda centrado.
    assert izquierda == pytest.approx(54, abs=3)
    assert derecha == pytest.approx(846, abs=3)
    assert abs((arriba + abajo) / 2 - 150) <= 3


def test_trazo_pequeno_se_amplia_y_trazo_alto_se_ajusta_por_alto():
    chica = Image.new('RGB', (60, 30), 'white')
    ImageDraw.Draw(chica).line((5, 20, 55, 10), fill='black', width=3)
    buf_chica = io.BytesIO()
    chica.save(buf_chica, 'PNG')
    izquierda, _, derecha, _ = _abrir(normalizar_firma(buf_chica.getvalue())).getchannel('A').getbbox()
    assert derecha - izquierda > 700

    img = Image.new('RGB', (200, 800), 'white')
    ImageDraw.Draw(img).line((100, 50, 100, 750), fill='black', width=12)
    buf = io.BytesIO()
    img.save(buf, 'PNG')
    alta = _abrir(normalizar_firma(buf.getvalue()))
    _, arriba, _, abajo = alta.getchannel('A').getbbox()
    assert arriba == pytest.approx(18, abs=2)
    assert abajo == pytest.approx(282, abs=2)


def test_conserva_transparencia_original_y_oscurece_tinta():
    img = Image.new('RGBA', (300, 100), (0, 0, 0, 0))
    ImageDraw.Draw(img).rectangle((50, 40, 250, 60), fill=(100, 100, 100, 255))
    buf = io.BytesIO()
    img.save(buf, 'PNG')
    salida = _abrir(normalizar_firma(buf.getvalue()))
    r, g, b, a = salida.getpixel((450, 150))
    assert a == 255
    assert r == round(100 * 0.72) and g == r and b == r
    assert salida.getpixel((5, 5))[3] == 0


def test_rampa_suaviza_grises_claros_entre_umbrales():
    img = Image.new('RGB', (300, 100), 'white')
    ImageDraw.Draw(img).rectangle((20, 20, 280, 80), fill=(222, 222, 222))
    buf = io.BytesIO()
    img.save(buf, 'PNG')
    alfa = _abrir(normalizar_firma(buf.getvalue())).getpixel((450, 150))[3]
    assert 0 < alfa < 255


def test_orientacion_exif_se_aplica_antes_de_recortar():
    salida = _abrir(normalizar_firma(_firma('JPEG', tamano=(200, 600), exif_orientacion=6)))
    assert salida.size == LIENZO_FIRMA
    assert salida.getchannel('A').getbbox() is not None


def test_imagen_paleta_y_gris_se_procesan():
    gris = Image.new('L', (300, 100), 255)
    ImageDraw.Draw(gris).line((10, 50, 290, 50), fill=0, width=8)
    buf_gris = io.BytesIO()
    gris.save(buf_gris, 'PNG')
    assert _abrir(normalizar_firma(buf_gris.getvalue())).size == LIENZO_FIRMA
    paleta = Image.new('RGB', (300, 100), 'white')
    ImageDraw.Draw(paleta).line((10, 50, 290, 50), fill='black', width=8)
    buf = io.BytesIO()
    paleta.convert('P').save(buf, 'PNG')
    assert _abrir(normalizar_firma(buf.getvalue())).size == LIENZO_FIRMA


@pytest.mark.parametrize(
    ('contenido', 'mensaje'),
    [
        (b'', 'No se recibió ninguna imagen de la firma.'),
        (b'no soy una imagen', 'no es una imagen válida'),
        (b'<svg xmlns="http://www.w3.org/2000/svg"><path d="M0 0L10 10"/></svg>', 'no es una imagen válida'),
        (b'\x89PNG\r\n\x1a\n' + b'0' * 40, 'no es una imagen válida'),
    ],
)
def test_contenido_invalido_se_rechaza_con_mensaje_claro(contenido, mensaje):
    with pytest.raises(ErrorFirma, match=mensaje):
        normalizar_firma(contenido)


def test_imagen_toda_blanca_no_tiene_trazo():
    with pytest.raises(ErrorFirma, match='No se detectó ningún trazo de firma'):
        normalizar_firma(_blanca())


def _blanca() -> bytes:
    buf = io.BytesIO()
    Image.new('RGB', (120, 60), 'white').save(buf, 'PNG')
    return buf.getvalue()


def test_archivo_que_supera_5_mb_se_rechaza():
    with pytest.raises(ErrorFirma, match='supera el límite de 5 MB'):
        normalizar_firma(b'0' * (MAX_BYTES_FIRMA + 1))


def test_formato_decodificable_no_admitido_se_rechaza():
    buf = io.BytesIO()
    Image.new('RGB', (40, 40), 'black').save(buf, 'ICO')
    with pytest.raises(ErrorFirma, match='no es una imagen válida'):
        normalizar_firma(buf.getvalue())


def test_dimensiones_desmesuradas_se_rechazan():
    buf = io.BytesIO()
    Image.new('1', (8000, 6000), 1).save(buf, 'PNG')
    with pytest.raises(ErrorFirma, match='dimensiones no admitidas'):
        normalizar_firma(buf.getvalue())


def test_error_firma_es_error_archivo():
    assert issubclass(ErrorFirma, ErrorArchivo)


def test_extension_y_validacion_de_nombre():
    assert extension_de('Firma.Final.WEBP') == 'webp'
    assert extension_de('sin_extension') == ''
    assert extension_de(None) == ''  # type: ignore[arg-type]
    assert validar_nombre_imagen('firma.TIFF') == 'tiff'
    assert FORMATOS_IMAGEN_ACTA >= {'png', 'jpg', 'jpeg', 'webp', 'gif', 'bmp', 'tif', 'tiff'}
    for prohibido in ('firma.svg', 'firma.heic', 'firma', 'firma.pdf'):
        with pytest.raises(ErrorFirma, match='Formato de imagen no permitido'):
            validar_nombre_imagen(prohibido)


@pytest.mark.parametrize(('formato', 'ext'), [('PNG', 'png'), ('JPEG', 'jpg')])
def test_anexo_png_y_jpg_se_conservan_sin_cambios(formato, ext):
    original = _firma(formato)
    contenido, extension = normalizar_imagen_anexo(original)
    assert contenido == original
    assert extension == ext


@pytest.mark.parametrize('formato', ['WEBP', 'GIF', 'BMP', 'TIFF'])
def test_anexo_otros_formatos_se_convierten_a_png(formato):
    contenido, extension = normalizar_imagen_anexo(_firma(formato, tamano=(320, 200)))
    img = _abrir(contenido)
    assert extension == 'png'
    assert img.format == 'PNG'
    assert img.size == (320, 200)


def test_anexo_invalido_menciona_el_anexo():
    with pytest.raises(ErrorFirma, match='El archivo del anexo no es una imagen válida'):
        normalizar_imagen_anexo(b'texto')
