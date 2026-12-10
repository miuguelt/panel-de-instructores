"""Normalización pura de firmas y anexos gráficos de actas.

Toda firma termina como PNG transparente de 900×300 px (proporción 3:1), con el
trazo recortado y centrado. Así se ve igual de elegante en la vista previa y en
el DOCX, sin importar si llegó como foto JPG, captura WEBP o escaneo TIFF.
"""

from __future__ import annotations

import io
import warnings

from PIL import Image, ImageChops, ImageOps, UnidentifiedImageError

from app.services.archivos_validacion import ErrorArchivo

FORMATOS_IMAGEN_ACTA = frozenset({'png', 'jpg', 'jpeg', 'webp', 'gif', 'bmp', 'tif', 'tiff'})
# Formatos que Pillow reporta tras decodificar (MPO es el JPEG de varias cámaras).
_FORMATOS_PIL = frozenset({'PNG', 'JPEG', 'MPO', 'WEBP', 'GIF', 'BMP', 'TIFF'})
_FORMATOS_DIRECTOS = frozenset({'PNG', 'JPEG'})

LIENZO_FIRMA = (900, 300)
MARGEN_FIRMA = 0.06
MAX_BYTES_FIRMA = 5 * 1024 * 1024
MAX_PIXELES_FIRMA = 40_000_000
UMBRAL_FONDO = (205, 240)
_UMBRAL_TRAZO = 24
_FACTOR_TINTA = 0.72

TEXTO_FORMATOS = 'PNG, JPG, WEBP, GIF, BMP o TIFF'


class ErrorFirma(ErrorArchivo):
    """La imagen de firma o anexo no se puede usar en el acta."""


def extension_de(nombre: str) -> str:
    """Devuelve la extensión en minúsculas de un nombre de archivo, o cadena vacía."""
    nombre = (nombre or '').strip()
    return nombre.rsplit('.', 1)[-1].lower() if '.' in nombre else ''


def validar_nombre_imagen(nombre: str) -> str:
    """Valida la extensión declarada para dar un mensaje claro antes de decodificar."""
    ext = extension_de(nombre)
    if ext not in FORMATOS_IMAGEN_ACTA:
        raise ErrorFirma(f'Formato de imagen no permitido. Usa {TEXTO_FORMATOS}.')
    return ext


def _abrir_imagen(contenido: bytes, *, de: str) -> Image.Image:
    """Decodifica la imagen con Pillow y rechaza contenido falso, vacío o desmesurado."""
    if not contenido:
        raise ErrorFirma(f'No se recibió ninguna imagen {de}.')
    if len(contenido) > MAX_BYTES_FIRMA:
        raise ErrorFirma(f'La imagen {de} supera el límite de 5 MB.')
    mensaje_invalida = f'El archivo {de} no es una imagen válida. Usa {TEXTO_FORMATOS}.'
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(contenido)) as prueba:
                prueba.verify()
            img = Image.open(io.BytesIO(contenido))
            if img.format not in _FORMATOS_PIL:
                raise ErrorFirma(mensaje_invalida)
            ancho, alto = img.size
            if ancho <= 0 or alto <= 0 or ancho * alto > MAX_PIXELES_FIRMA:
                raise ErrorFirma(f'La imagen {de} tiene dimensiones no admitidas.')
            img.seek(0)
            img.load()
    except ErrorFirma:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError, Image.DecompressionBombWarning, OSError, ValueError, SyntaxError) as exc:
        raise ErrorFirma(mensaje_invalida) from exc
    return img


def _rampa_fondo(valor: int) -> int:
    """Alfa por luminancia: blanco → transparente, tinta → opaco, borde suavizado."""
    claro, blanco = UMBRAL_FONDO[0], UMBRAL_FONDO[1]
    if valor <= claro:
        return 255
    if valor >= blanco:
        return 0
    return round(255 * (blanco - valor) / (blanco - claro))


_TABLA_RAMPA = [_rampa_fondo(v) for v in range(256)]
_TABLA_TRAZO = [255 if v > _UMBRAL_TRAZO else 0 for v in range(256)]
_TABLA_TINTA = [round(v * _FACTOR_TINTA) for v in range(256)]


def normalizar_firma(contenido: bytes) -> bytes:
    """Convierte cualquier imagen de firma admitida en un PNG transparente 900×300 centrado."""
    img = _abrir_imagen(contenido, de='de la firma')
    try:
        img = ImageOps.exif_transpose(img) or img
        rgba = img.convert('RGBA')
    finally:
        img.close()

    fondo_blanco = Image.new('RGBA', rgba.size, (255, 255, 255, 255))
    compuesta = Image.alpha_composite(fondo_blanco, rgba)
    luminancia = compuesta.convert('L')
    alfa = ImageChops.darker(rgba.getchannel('A'), luminancia.point(_TABLA_RAMPA))

    caja = alfa.point(_TABLA_TRAZO).getbbox()
    if not caja:
        raise ErrorFirma('No se detectó ningún trazo de firma en la imagen.')

    tinta = compuesta.convert('RGB').point(_TABLA_TINTA * 3)
    trazo = tinta.convert('RGBA')
    trazo.putalpha(alfa)
    trazo = trazo.crop(caja)

    ancho_lienzo, alto_lienzo = LIENZO_FIRMA
    util = (
        round(ancho_lienzo * (1 - 2 * MARGEN_FIRMA)),
        round(alto_lienzo * (1 - 2 * MARGEN_FIRMA)),
    )
    ajustada = ImageOps.contain(trazo, util, Image.Resampling.LANCZOS)
    lienzo = Image.new('RGBA', LIENZO_FIRMA, (255, 255, 255, 0))
    lienzo.alpha_composite(
        ajustada,
        ((ancho_lienzo - ajustada.width) // 2, (alto_lienzo - ajustada.height) // 2),
    )

    salida = io.BytesIO()
    lienzo.save(salida, format='PNG', optimize=True)
    return salida.getvalue()


def normalizar_imagen_anexo(contenido: bytes) -> tuple[bytes, str]:
    """Valida un anexo gráfico; PNG/JPG se conservan y el resto se convierte a PNG."""
    img = _abrir_imagen(contenido, de='del anexo')
    try:
        if img.format in _FORMATOS_DIRECTOS:
            return contenido, 'png' if img.format == 'PNG' else 'jpg'
        img = ImageOps.exif_transpose(img) or img
        convertida = img.convert('RGBA')
    finally:
        img.close()
    salida = io.BytesIO()
    convertida.save(salida, format='PNG', optimize=True)
    return salida.getvalue(), 'png'


__all__ = [
    'ErrorFirma',
    'FORMATOS_IMAGEN_ACTA',
    'LIENZO_FIRMA',
    'MAX_BYTES_FIRMA',
    'extension_de',
    'normalizar_firma',
    'normalizar_imagen_anexo',
    'validar_nombre_imagen',
]
