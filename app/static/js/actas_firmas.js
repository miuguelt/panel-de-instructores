/**
 * Vista previa de firmas en actas GOR-F-084.
 *
 * Replica en el navegador el mismo procesamiento del servidor
 * (app/services/actas_firmas.py): vuelve transparente el fondo claro, recorta
 * los márgenes vacíos y centra el trazo en un lienzo 3:1 de 900×300 px. Así el
 * instructor ve cómo quedará la firma antes de guardar el acta.
 */
(function (root, factory) {
    if (typeof module === 'object' && module.exports) {
        module.exports = factory();
    } else {
        root.ActasFirmas = factory();
    }
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
    'use strict';

    var FORMATOS = ['png', 'jpg', 'jpeg', 'webp', 'gif', 'bmp', 'tif', 'tiff'];
    var ACEPTA = '.png,.jpg,.jpeg,.webp,.gif,.bmp,.tif,.tiff,image/png,image/jpeg,image/webp,image/gif,image/bmp,image/tiff';
    var MAX_BYTES = 5 * 1024 * 1024;
    var LIENZO = { ancho: 900, alto: 300 };
    var MARGEN = 0.06;
    var UMBRAL_CLARO = 205;
    var UMBRAL_BLANCO = 240;
    var UMBRAL_TRAZO = 24;
    var FACTOR_TINTA = 0.72;
    var TEXTO_FORMATOS = 'PNG, JPG, WEBP, GIF, BMP o TIFF';

    function extension(nombre) {
        var texto = String(nombre || '').trim();
        var punto = texto.lastIndexOf('.');
        return punto >= 0 ? texto.slice(punto + 1).toLowerCase() : '';
    }

    /** Devuelve un mensaje de error en es-CO o cadena vacía si el archivo es aceptable. */
    function validarArchivoFirma(archivo) {
        if (!archivo) return 'No se seleccionó ninguna imagen de firma.';
        if (FORMATOS.indexOf(extension(archivo.name)) < 0) {
            return 'Formato de imagen no permitido. Usa ' + TEXTO_FORMATOS + '.';
        }
        if (!archivo.size) return 'La imagen de la firma está vacía.';
        if (archivo.size > MAX_BYTES) return 'La imagen de la firma supera el límite de 5 MB.';
        return '';
    }

    function rampaFondo(lum) {
        if (lum <= UMBRAL_CLARO) return 255;
        if (lum >= UMBRAL_BLANCO) return 0;
        return Math.round(255 * (UMBRAL_BLANCO - lum) / (UMBRAL_BLANCO - UMBRAL_CLARO));
    }

    /**
     * Procesa píxeles RGBA en sitio: fondo claro → transparente y tinta oscurecida.
     * Devuelve la caja del trazo {x, y, ancho, alto} o null si no hay trazo.
     */
    function procesarPixeles(datos, ancho, alto) {
        var minX = ancho, minY = alto, maxX = -1, maxY = -1;
        for (var y = 0; y < alto; y++) {
            for (var x = 0; x < ancho; x++) {
                var i = (y * ancho + x) * 4;
                var a = datos[i + 3] / 255;
                var r = datos[i] * a + 255 * (1 - a);
                var g = datos[i + 1] * a + 255 * (1 - a);
                var b = datos[i + 2] * a + 255 * (1 - a);
                var lum = Math.round(r * 0.299 + g * 0.587 + b * 0.114);
                var alfa = Math.min(datos[i + 3], rampaFondo(lum));
                datos[i] = Math.round(r * FACTOR_TINTA);
                datos[i + 1] = Math.round(g * FACTOR_TINTA);
                datos[i + 2] = Math.round(b * FACTOR_TINTA);
                datos[i + 3] = alfa;
                if (alfa > UMBRAL_TRAZO) {
                    if (x < minX) minX = x;
                    if (y < minY) minY = y;
                    if (x > maxX) maxX = x;
                    if (y > maxY) maxY = y;
                }
            }
        }
        if (maxX < 0) return null;
        return { x: minX, y: minY, ancho: maxX - minX + 1, alto: maxY - minY + 1 };
    }

    /** Calcula dónde dibujar el trazo recortado para centrarlo en el lienzo 3:1. */
    function calcularEncaje(caja) {
        var utilAncho = Math.round(LIENZO.ancho * (1 - 2 * MARGEN));
        var utilAlto = Math.round(LIENZO.alto * (1 - 2 * MARGEN));
        var escala = Math.min(utilAncho / caja.ancho, utilAlto / caja.alto);
        var ancho = Math.max(1, Math.round(caja.ancho * escala));
        var alto = Math.max(1, Math.round(caja.alto * escala));
        return {
            x: Math.floor((LIENZO.ancho - ancho) / 2),
            y: Math.floor((LIENZO.alto - alto) / 2),
            ancho: ancho,
            alto: alto,
        };
    }

    /** Dibuja la firma procesada en un canvas 900×300; lanza Error si no hay trazo. */
    function procesarFirmaEnCanvas(imagen, doc) {
        var d = doc || document;
        var fuente = d.createElement('canvas');
        fuente.width = imagen.naturalWidth || imagen.width;
        fuente.height = imagen.naturalHeight || imagen.height;
        var ctxFuente = fuente.getContext('2d');
        ctxFuente.drawImage(imagen, 0, 0);
        var pixeles = ctxFuente.getImageData(0, 0, fuente.width, fuente.height);
        var caja = procesarPixeles(pixeles.data, fuente.width, fuente.height);
        if (!caja) throw new Error('No se detectó ningún trazo de firma en la imagen.');
        ctxFuente.putImageData(pixeles, 0, 0);

        var destino = d.createElement('canvas');
        destino.width = LIENZO.ancho;
        destino.height = LIENZO.alto;
        var encaje = calcularEncaje(caja);
        var ctx = destino.getContext('2d');
        ctx.imageSmoothingQuality = 'high';
        ctx.drawImage(fuente, caja.x, caja.y, caja.ancho, caja.alto, encaje.x, encaje.y, encaje.ancho, encaje.alto);
        return destino;
    }

    function limpiar(contenedor) {
        while (contenedor.firstChild) contenedor.removeChild(contenedor.firstChild);
    }

    function mostrarError(contenedor, mensaje) {
        limpiar(contenedor);
        var aviso = document.createElement('p');
        aviso.className = 'firma-preview__error';
        aviso.setAttribute('role', 'alert');
        aviso.textContent = mensaje;
        contenedor.appendChild(aviso);
    }

    /** Conecta un input de archivo con su contenedor de vista previa. */
    function montarVistaPrevia(input, contenedor) {
        if (!input || !contenedor) return;
        input.accept = ACEPTA;
        input.addEventListener('change', function () {
            var archivo = input.files && input.files[0];
            if (!archivo) {
                limpiar(contenedor);
                return;
            }
            var error = validarArchivoFirma(archivo);
            if (error) {
                input.value = '';
                mostrarError(contenedor, error);
                return;
            }
            var url = URL.createObjectURL(archivo);
            var imagen = new Image();
            imagen.onload = function () {
                URL.revokeObjectURL(url);
                try {
                    var canvas = procesarFirmaEnCanvas(imagen);
                    canvas.className = 'firma-thumb';
                    canvas.setAttribute('role', 'img');
                    canvas.setAttribute('aria-label', 'Vista previa de la firma ajustada');
                    var nota = document.createElement('span');
                    nota.className = 'firma-preview__nota';
                    nota.textContent = 'Así se verá en el acta al guardar.';
                    limpiar(contenedor);
                    contenedor.append(canvas, nota);
                } catch (exc) {
                    input.value = '';
                    mostrarError(contenedor, exc.message);
                }
            };
            imagen.onerror = function () {
                URL.revokeObjectURL(url);
                // TIFF y algunos BMP no se previsualizan en todos los navegadores; el servidor sí los procesa.
                limpiar(contenedor);
                var nota = document.createElement('span');
                nota.className = 'firma-preview__nota';
                nota.textContent = 'Este navegador no puede previsualizar el archivo; se ajustará al guardar.';
                contenedor.appendChild(nota);
            };
            imagen.src = url;
        });
    }

    return {
        ACEPTA: ACEPTA,
        LIENZO: LIENZO,
        MAX_BYTES: MAX_BYTES,
        calcularEncaje: calcularEncaje,
        montarVistaPrevia: montarVistaPrevia,
        procesarFirmaEnCanvas: procesarFirmaEnCanvas,
        procesarPixeles: procesarPixeles,
        rampaFondo: rampaFondo,
        validarArchivoFirma: validarArchivoFirma,
    };
});
