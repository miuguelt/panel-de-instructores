const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');

const Comite = require(path.resolve(__dirname, '../app/static/js/comite_remision.js'));

test('primeraImagen toma la primera imagen del portapapeles o de los archivos', () => {
    const archivo = { type: 'image/png', name: 'a.png' };
    const item = { type: 'image/jpeg', getAsFile: () => archivo };
    assert.equal(Comite.primeraImagen([{ type: 'text/plain' }, item]), archivo);
    assert.equal(Comite.primeraImagen([archivo]), archivo);
    assert.equal(Comite.primeraImagen([{ type: 'text/html' }, null]), null);
    assert.equal(Comite.primeraImagen(undefined), null);
});

test('requiereCumplimiento solo para plan concertado y condicionamiento', () => {
    assert.equal(Comite.requiereCumplimiento('plan_concertado'), true);
    assert.equal(Comite.requiereCumplimiento('condicionamiento'), true);
    assert.equal(Comite.requiereCumplimiento('cancelacion'), false);
    assert.equal(Comite.requiereCumplimiento(null), false);
});

test('textoSeleccion describe la remisión individual o masiva', () => {
    assert.equal(Comite.textoSeleccion(0), 'Seleccione aprendices para un informe masivo');
    assert.equal(Comite.textoSeleccion(1), 'Enviar 1 aprendiz a comité');
    assert.equal(Comite.textoSeleccion(4), 'Enviar 4 aprendices a comité (informe masivo)');
});

test('nombrePantallazo usa la fecha y una extensión segura', () => {
    const fecha = new Date('2026-12-10T15:04:05Z');
    assert.equal(Comite.nombrePantallazo({ type: 'image/jpeg' }, fecha), 'pantallazo-2026-12-10-15-04-05.jpg');
    assert.equal(Comite.nombrePantallazo({ type: 'image/svg+xml' }, fecha), 'pantallazo-2026-12-10-15-04-05.svgxml');
    assert.equal(Comite.nombrePantallazo(null, fecha), 'pantallazo-2026-12-10-15-04-05.png');
    assert.match(Comite.nombrePantallazo({ type: 'image/png' }), /^pantallazo-\d{4}-\d{2}-\d{2}-.*\.png$/);
});
