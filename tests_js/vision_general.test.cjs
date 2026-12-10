/**
 * Selector de corte de la visión general (app/static/js/vision_general.js).
 *
 * Con JavaScript, el botón "Aplicar" se oculta y el formulario se envía al
 * cambiar el corte; sin el selector no se registra nada.
 *
 * Se ejecuta con `node --test tests_js/vision_general.test.cjs`.
 */
const assert = require('node:assert/strict');
const test = require('node:test');
const { iniciarSelectorCorte } = require('../app/static/js/vision_general.js');

class Nodo {
    constructor() {
        this.hidden = false;
        this.atributos = {};
        this.listeners = {};
    }
    addEventListener(tipo, callback) { (this.listeners[tipo] ??= []).push(callback); }
    emitir(tipo) { (this.listeners[tipo] || []).forEach((cb) => cb({ type: tipo })); }
    setAttribute(nombre, valor) { this.atributos[nombre] = valor; }
}

function crearFormulario({ conSelector = true, conBoton = true, conRequestSubmit = true } = {}) {
    const selector = conSelector ? new Nodo() : null;
    const boton = conBoton ? new Nodo() : null;
    const formulario = {
        envios: [],
        querySelector(consulta) {
            if (consulta === 'select[data-autosubmit]') return selector;
            if (consulta === '[data-autosubmit-boton]') return boton;
            return null;
        },
        submit() { this.envios.push('submit'); },
    };
    if (conRequestSubmit) {
        formulario.requestSubmit = function () { this.envios.push('requestSubmit'); };
    }
    return { formulario, selector, boton };
}

function raizCon(formularios) {
    return {
        querySelectorAll(consulta) {
            assert.equal(consulta, 'form[data-vision-corte]');
            return formularios;
        },
    };
}

test('oculta el botón Aplicar y envía con requestSubmit al cambiar el corte', () => {
    const { formulario, selector, boton } = crearFormulario();
    assert.equal(iniciarSelectorCorte(raizCon([formulario])), 1);
    assert.equal(boton.hidden, true);
    selector.emitir('change');
    assert.deepEqual(formulario.envios, ['requestSubmit']);
    assert.equal(selector.atributos['aria-busy'], 'true');
});

test('usa submit cuando el navegador no ofrece requestSubmit', () => {
    const { formulario, selector } = crearFormulario({ conRequestSubmit: false });
    iniciarSelectorCorte(raizCon([formulario]));
    selector.emitir('change');
    assert.deepEqual(formulario.envios, ['submit']);
});

test('funciona sin botón Aplicar', () => {
    const { formulario, selector } = crearFormulario({ conBoton: false });
    iniciarSelectorCorte(raizCon([formulario]));
    selector.emitir('change');
    assert.deepEqual(formulario.envios, ['requestSubmit']);
});

test('sin selector no oculta el botón ni registra envíos', () => {
    const { formulario, boton } = crearFormulario({ conSelector: false });
    iniciarSelectorCorte(raizCon([formulario]));
    assert.equal(boton.hidden, false);
    assert.deepEqual(formulario.envios, []);
});

test('sin formularios devuelve cero', () => {
    assert.equal(iniciarSelectorCorte(raizCon([])), 0);
});

const { iniciarAbrirModal } = require('../app/static/js/vision_general.js');

function raizConBotones(botones, dialogo) {
    return {
        querySelectorAll(consulta) {
            assert.equal(consulta, '[data-abrir-modal]');
            return botones;
        },
        getElementById(id) { return id === 'modal-raps-vencidos' ? dialogo : null; },
    };
}

function botonModal(id) {
    const boton = new Nodo();
    boton.getAttribute = (nombre) => (nombre === 'data-abrir-modal' ? id : null);
    return boton;
}

test('la tarjeta abre el diálogo con la función global abrirModal', () => {
    const boton = botonModal('modal-raps-vencidos');
    const abiertos = [];
    const total = iniciarAbrirModal(raizConBotones([boton], null), { abrirModal: (id) => abiertos.push(id) });
    assert.equal(total, 1);
    boton.emitir('click');
    assert.deepEqual(abiertos, ['modal-raps-vencidos']);
});

test('sin abrirModal usa showModal del diálogo nativo', () => {
    const boton = botonModal('modal-raps-vencidos');
    const dialogo = { abierto: false, showModal() { this.abierto = true; } };
    iniciarAbrirModal(raizConBotones([boton], dialogo), {});
    boton.emitir('click');
    assert.equal(dialogo.abierto, true);
});

test('un id sin diálogo no falla y sin botones no registra nada', () => {
    const boton = botonModal('otro');
    iniciarAbrirModal(raizConBotones([boton], null), null);
    assert.doesNotThrow(() => boton.emitir('click'));
    assert.equal(iniciarAbrirModal(raizConBotones([], null), null), 0);
});
