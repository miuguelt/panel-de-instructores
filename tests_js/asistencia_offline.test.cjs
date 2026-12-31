'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const offline = require('../app/static/js/asistencia_offline.js');

function crearStorage() {
    const mapa = new Map();
    return {
        getItem: (k) => (mapa.has(k) ? mapa.get(k) : null),
        setItem: (k, v) => mapa.set(k, String(v)),
    };
}

test('asistencia_offline encola y sincroniza registros pendientes', async () => {
    const storage = crearStorage();
    assert.equal(offline.leerCola(storage).length, 0);
    assert.equal(offline.encolarAsistencia({ ficha_id: 1, registros: [{ id: 10, estado: 'ASISTE' }] }, storage), 1);
    assert.equal(offline.encolarAsistencia({ ficha_id: 1, registros: [{ id: 11, estado: 'FALTA' }] }, storage), 2);

    const recibidos = [];
    const res = await offline.sincronizarCola((payload) => {
        recibidos.push(payload);
        return recibidos.length === 1;
    }, storage);

    assert.equal(res.enviados, 1);
    assert.equal(res.pendientes, 1);
    assert.equal(offline.leerCola(storage).length, 1);
});
