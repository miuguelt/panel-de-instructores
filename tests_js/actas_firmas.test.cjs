const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');

const ActasFirmas = require(path.resolve(__dirname, '../app/static/js/actas_firmas.js'));

function pixeles(ancho, alto, pintar) {
    const datos = new Uint8ClampedArray(ancho * alto * 4);
    for (let y = 0; y < alto; y++) {
        for (let x = 0; x < ancho; x++) {
            const [r, g, b, a] = pintar(x, y);
            const i = (y * ancho + x) * 4;
            datos[i] = r; datos[i + 1] = g; datos[i + 2] = b; datos[i + 3] = a;
        }
    }
    return datos;
}

test('validarArchivoFirma acepta formatos de imagen y rechaza otros con mensajes es-CO', () => {
    for (const nombre of ['f.png', 'f.JPG', 'f.jpeg', 'f.webp', 'f.gif', 'f.bmp', 'f.tif', 'f.tiff']) {
        assert.equal(ActasFirmas.validarArchivoFirma({ name: nombre, size: 1024 }), '');
    }
    assert.match(ActasFirmas.validarArchivoFirma({ name: 'f.svg', size: 10 }), /Formato de imagen no permitido/);
    assert.match(ActasFirmas.validarArchivoFirma({ name: 'sin_extension', size: 10 }), /Formato de imagen no permitido/);
    assert.match(ActasFirmas.validarArchivoFirma({ name: 'f.png', size: 0 }), /está vacía/);
    assert.match(ActasFirmas.validarArchivoFirma({ name: 'f.png', size: ActasFirmas.MAX_BYTES + 1 }), /5 MB/);
    assert.match(ActasFirmas.validarArchivoFirma(null), /No se seleccionó/);
});

test('rampaFondo vuelve transparente el blanco, opaca la tinta y suaviza el borde', () => {
    assert.equal(ActasFirmas.rampaFondo(255), 0);
    assert.equal(ActasFirmas.rampaFondo(240), 0);
    assert.equal(ActasFirmas.rampaFondo(205), 255);
    assert.equal(ActasFirmas.rampaFondo(30), 255);
    const medio = ActasFirmas.rampaFondo(222);
    assert.ok(medio > 0 && medio < 255);
});

test('procesarPixeles detecta la caja del trazo y quita el fondo blanco', () => {
    const ancho = 20, alto = 10;
    const datos = pixeles(ancho, alto, (x, y) => (x >= 4 && x <= 15 && y >= 3 && y <= 5 ? [20, 20, 80, 255] : [255, 255, 255, 255]));
    const caja = ActasFirmas.procesarPixeles(datos, ancho, alto);
    assert.deepEqual(caja, { x: 4, y: 3, ancho: 12, alto: 3 });
    assert.equal(datos[3], 0, 'el fondo queda transparente');
    const i = (4 * ancho + 6) * 4;
    assert.equal(datos[i + 3], 255, 'el trazo queda opaco');
    assert.equal(datos[i], Math.round(20 * 0.72), 'la tinta se oscurece');
});

test('procesarPixeles respeta la transparencia original y devuelve null sin trazo', () => {
    const transparente = pixeles(5, 5, () => [0, 0, 0, 0]);
    assert.equal(ActasFirmas.procesarPixeles(transparente, 5, 5), null);
    const blanco = pixeles(5, 5, () => [255, 255, 255, 255]);
    assert.equal(ActasFirmas.procesarPixeles(blanco, 5, 5), null);
});

test('calcularEncaje centra el trazo en el lienzo 3:1 con márgenes del 6 %', () => {
    const ancha = ActasFirmas.calcularEncaje({ x: 0, y: 0, ancho: 1000, alto: 100 });
    assert.equal(ancha.ancho, 792);
    assert.equal(ancha.x, 54);
    assert.equal(ancha.y, Math.floor((300 - ancha.alto) / 2));

    const alta = ActasFirmas.calcularEncaje({ x: 0, y: 0, ancho: 50, alto: 500 });
    assert.equal(alta.alto, 264);
    assert.equal(alta.y, 18);
    assert.equal(alta.x, Math.floor((900 - alta.ancho) / 2));
    assert.deepEqual(ActasFirmas.LIENZO, { ancho: 900, alto: 300 });
});

test('procesarFirmaEnCanvas dibuja en un lienzo 900×300 y falla sin trazo', () => {
    function crearCanvas() {
        const llamadas = [];
        let datos = null;
        return {
            width: 0,
            height: 0,
            llamadas,
            getContext() {
                const canvas = this;
                return {
                    drawImage(...args) { llamadas.push(args); },
                    getImageData(x, y, w, h) {
                        datos = pixeles(w, h, (px, py) => (canvas.vacio || px < 2 || py < 2 ? [255, 255, 255, 255] : [0, 0, 0, 255]));
                        return { data: datos };
                    },
                    putImageData() {},
                };
            },
        };
    }
    const creados = [];
    const doc = { createElement() { const c = crearCanvas(); creados.push(c); return c; } };
    const destino = ActasFirmas.procesarFirmaEnCanvas({ naturalWidth: 10, naturalHeight: 6 }, doc);
    assert.equal(destino.width, 900);
    assert.equal(destino.height, 300);
    const [, sx, sy, sw, sh] = destino.llamadas[0];
    assert.deepEqual([sx, sy, sw, sh], [2, 2, 8, 4]);

    const docVacio = { createElement() { const c = crearCanvas(); c.vacio = true; return c; } };
    assert.throws(() => ActasFirmas.procesarFirmaEnCanvas({ width: 4, height: 4 }, docVacio), /No se detectó ningún trazo/);
});

test('ACEPTA lista los formatos admitidos para el input de archivo', () => {
    for (const ext of ['.png', '.jpg', '.jpeg', '.webp', '.gif', '.bmp', '.tif', '.tiff']) {
        assert.ok(ActasFirmas.ACEPTA.includes(ext), ext);
    }
    assert.ok(!ActasFirmas.ACEPTA.includes('svg'));
});
