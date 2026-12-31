const assert = require('node:assert/strict');
const test = require('node:test');

const amb = require('../app/static/js/ambientes.js');
const asis = require('../app/static/js/asistencia_ambiente.js');

function crearEl(valores = {}) {
    const listeners = new Map();
    return {
        value: valores.value || '',
        hidden: Boolean(valores.hidden),
        required: false,
        textContent: '',
        dataset: valores.dataset || {},
        addEventListener(nombre, cb) { listeners.set(nombre, cb); },
        disparar(nombre) { if (listeners.has(nombre)) listeners.get(nombre)(); },
    };
}

test('ambientes.js alterna modo de lote y verifica reservas en vivo', async () => {
    const selectLote = crearEl({ value: 'rango' });
    const bloquesRango = [crearEl({ hidden: true })];
    const bloquesLista = [crearEl({ hidden: false })];
    const formReserva = crearEl({ dataset: { verificarUrl: '/ambientes/api/verificar-ocupacion' } });
    const ambEl = crearEl({ value: '5' });
    const fechaEl = crearEl({ value: '2026-12-30' });
    const jornadaEl = crearEl({ value: 'manana' });
    const alertaEl = crearEl({ hidden: true });
    const mapa = new Map([
        ['amb-modo-lote', selectLote],
        ['amb-form-reserva', formReserva],
        ['res-ambiente', ambEl],
        ['res-fecha', fechaEl],
        ['res-jornada', jornadaEl],
        ['amb-reserva-alerta', alertaEl],
    ]);
    const doc = {
        readyState: 'complete',
        getElementById(id) { return mapa.get(id) || null; },
        querySelectorAll(sel) {
            if (sel === '[data-lote-modo="rango"]') return bloquesRango;
            if (sel === '[data-lote-modo="lista"]') return bloquesLista;
            return [];
        },
        addEventListener() {},
    };
    assert.equal(amb.actualizarModoLote(doc), 'rango');
    assert.equal(bloquesRango[0].hidden, false);
    assert.equal(bloquesLista[0].hidden, true);
    selectLote.value = 'lista';
    assert.equal(amb.actualizarModoLote(doc), 'lista');
    assert.equal(amb.actualizarModoLote({}), null);

    amb.pintarEstadoReserva(doc, { alerta_mantenimiento: 'En mantenimiento.', mensaje: 'Ocupado.' });
    assert.equal(alertaEl.hidden, false);
    assert.match(alertaEl.textContent, /Ocupado/);
    amb.pintarEstadoReserva(doc, null);
    assert.equal(alertaEl.hidden, true);

    const data = await amb.verificarReservaEnVivo(doc, async () => ({ ok: true, async json() { return { mensaje: 'Cruce detectado' }; } }));
    assert.equal(data.mensaje, 'Cruce detectado');
    assert.equal(alertaEl.hidden, false);
    assert.equal(await amb.verificarReservaEnVivo(doc, async () => { throw new Error('red'); }), null);
    ambEl.value = '';
    assert.equal(await amb.verificarReservaEnVivo(doc, async () => ({ ok: true, async json() { return {}; } })), null);
    assert.equal(await amb.verificarReservaEnVivo({}, null), null);

    ambEl.value = '5';
    let llamadasIniciales = 0;
    const win = {
        document: doc,
        fetch: async () => {
            llamadasIniciales += 1;
            return { ok: true, async json() { return {}; } };
        },
    };
    assert.equal(amb.arrancar(win), true);
    assert.equal(llamadasIniciales, 1);
    selectLote.disparar('change');
    ambEl.disparar('change');
    assert.equal(llamadasIniciales, 2);

    const docLoading = { readyState: 'loading', addEventListener() {} };
    assert.equal(amb.arrancar({ document: docLoading }), false);
});

test('asistencia_ambiente.js controla lugar libre, motivo de cambio y alerta no bloqueante', async () => {
    const sel = crearEl({ value: '__otro__', dataset: { ambienteProgramado: '1', fichaId: '10', verificarUrl: '/ambientes/api/verificar-ocupacion' } });
    const wrapOtro = crearEl({ hidden: true });
    const inpOtro = crearEl();
    const wrapMotivo = crearEl({ hidden: true });
    const alerta = crearEl({ hidden: true });
    const fechaEl = crearEl({ value: '2026-12-30' });
    const jornadaEl = crearEl({ value: 'manana' });
    const mapa = new Map([
        ['asistencia-ambiente-opcion', sel],
        ['asistencia-ambiente-otro-wrap', wrapOtro],
        ['asistencia-ambiente-texto', inpOtro],
        ['asistencia-motivo-cambio-wrap', wrapMotivo],
        ['asistencia-alerta-ambiente', alerta],
        ['fecha', fechaEl],
        ['asistencia-jornada', jornadaEl],
    ]);
    const doc = {
        readyState: 'complete',
        getElementById(id) { return mapa.get(id) || null; },
        addEventListener() {},
    };
    assert.deepEqual(asis.actualizarCamposAmbiente(doc), { esOtro: true, huboCambio: true });
    assert.equal(wrapOtro.hidden, false);
    assert.equal(inpOtro.required, true);
    assert.equal(wrapMotivo.hidden, false);

    assert.equal(await asis.verificarOcupacionEnVivo(doc, async () => ({ ok: true, async json() { return {}; } })), null);
    assert.equal(alerta.hidden, true);

    sel.value = '2';
    assert.deepEqual(asis.actualizarCamposAmbiente(doc), { esOtro: false, huboCambio: true });
    const res = await asis.verificarOcupacionEnVivo(doc, async () => ({ ok: true, async json() { return { alerta_mantenimiento: 'Mant', mensaje: 'Cruce con F2' }; } }));
    assert.equal(res.mensaje, 'Cruce con F2');
    assert.equal(alerta.hidden, false);
    assert.equal(await asis.verificarOcupacionEnVivo(doc, async () => { throw new Error('err'); }), null);
    assert.equal(await asis.verificarOcupacionEnVivo({}, null), null);
    assert.deepEqual(asis.actualizarCamposAmbiente({}), { esOtro: false, huboCambio: false });
    assert.equal(asis.pintarAlertaCruce({}, null), null);

    const win = { document: doc, fetch: async () => ({ ok: true, async json() { return {}; } }) };
    assert.equal(asis.arrancar(win), true);
    sel.disparar('change');
    const docLoading = { readyState: 'loading', addEventListener() {} };
    assert.equal(asis.arrancar({ document: docLoading }), false);
    assert.equal(asis.initAsistenciaAmbiente({}, win), null);
});
