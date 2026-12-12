'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function crearElemento(tag, attrs = {}) {
    const el = {
        tagName: tag.toUpperCase(),
        hidden: false,
        value: attrs.value || '',
        textContent: attrs.textContent || '',
        attributes: Object.assign({}, attrs),
        listeners: {},
        getAttribute(name) {
            return Object.prototype.hasOwnProperty.call(this.attributes, name) ? this.attributes[name] : null;
        },
        addEventListener(tipo, fn) {
            this.listeners[tipo] = this.listeners[tipo] || [];
            this.listeners[tipo].push(fn);
        },
        dispatchEvent(evento) {
            for (const fn of this.listeners[evento.type] || []) fn(evento);
        },
        querySelectorAll() {
            return this._children || [];
        },
    };
    return el;
}

test('reglamento_aprendiz filtra artículos y anuncia resultados en vivo', () => {
    const codigo = fs.readFileSync(
        path.join(__dirname, '..', 'app', 'static', 'js', 'reglamento_aprendiz.js'),
        'utf8',
    );
    const input = crearElemento('input');
    const status = crearElemento('span');
    const empty = crearElemento('div');
    const itemA = crearElemento('article', { 'data-reglamento-text': 'inasistencia plazo cinco días hábiles' });
    const itemB = crearElemento('article', { 'data-reglamento-text': 'plagio fraude prohibición' });
    const seccionA = crearElemento('section');
    seccionA._children = [itemA];
    const seccionB = crearElemento('section');
    seccionB._children = [itemB];

    const doc = {
        readyState: 'complete',
        getElementById(id) {
            if (id === 'reglamento-search-input') return input;
            if (id === 'reglamento-search-status') return status;
            if (id === 'reglamento-search-empty') return empty;
            return null;
        },
        querySelectorAll(sel) {
            if (sel === '[data-reglamento-item]') return [itemA, itemB];
            if (sel === '[data-reglamento-section]') return [seccionA, seccionB];
            return [];
        },
        addEventListener() {},
    };

    vm.runInNewContext(codigo, { document: doc });
    assert.equal(status.textContent, 'Mostrando 2 disposiciones del reglamento.');
    assert.equal(empty.hidden, true);

    input.value = 'días';
    input.dispatchEvent({ type: 'input' });
    assert.equal(itemA.hidden, false);
    assert.equal(itemB.hidden, true);
    assert.equal(seccionA.hidden, false);
    assert.equal(seccionB.hidden, true);
    assert.equal(status.textContent, '1 resultado para «días».');

    input.value = 'zzzz';
    input.dispatchEvent({ type: 'input' });
    assert.equal(empty.hidden, false);
    assert.equal(status.textContent, '0 resultados para «zzzz».');
});

test('justificaciones_instructor rellena el motivo al pulsar una sugerencia', () => {
    const codigo = fs.readFileSync(
        path.join(__dirname, '..', 'app', 'static', 'js', 'justificaciones_instructor.js'),
        'utf8',
    );
    const textarea = { value: '', focused: false, focus() { this.focused = true; } };
    const form = { querySelector() { return textarea; } };
    const boton = {
        getAttribute(name) { return name === 'data-motivo-chip' ? 'Soporte ilegible.' : null; },
        closest() { return form; },
    };
    let clickHandler = null;
    const doc = {
        readyState: 'complete',
        addEventListener(tipo, fn) {
            if (tipo === 'click') clickHandler = fn;
        },
    };
    vm.runInNewContext(codigo, { document: doc });
    clickHandler({ target: { closest: () => boton } });
    assert.equal(textarea.value, 'Soporte ilegible.');
    assert.equal(textarea.focused, true);
});
