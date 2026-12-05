const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');

const {
    initDashboardOrder,
    obtenerIdsEnContenedor,
    aplicarOrdenEnContenedor,
    arreglosIguales,
} = require(path.resolve(__dirname, '../app/static/js/dashboard_orden.js'));

function crearNodoSimulado(tag, attrs = {}) {
    const listeners = {};
    const clases = new Set((attrs.className || '').split(/\s+/).filter(Boolean));
    const attrMap = { ...attrs };
    delete attrMap.className;

    const nodo = {
        tagName: tag.toUpperCase(),
        children: [],
        parentNode: null,
        hidden: Boolean(attrs.hidden),
        disabled: false,
        textContent: '',
        focused: false,
        focus() { nodo.focused = true; },
        getAttribute(name) { return Object.prototype.hasOwnProperty.call(attrMap, name) ? String(attrMap[name]) : null; },
        setAttribute(name, val) { attrMap[name] = String(val); },
        addEventListener(tipo, fn) {
            if (!listeners[tipo]) listeners[tipo] = [];
            listeners[tipo].push(fn);
        },
        dispatchEvent(evento) {
            for (const fn of (listeners[evento.type] || [])) {
                fn(evento);
            }
        },
        appendChild(hijo) {
            if (hijo.parentNode && hijo.parentNode !== nodo) {
                hijo.parentNode.children = hijo.parentNode.children.filter(c => c !== hijo);
            } else if (hijo.parentNode === nodo) {
                nodo.children = nodo.children.filter(c => c !== hijo);
            }
            hijo.parentNode = nodo;
            nodo.children.push(hijo);
            return hijo;
        },
        insertBefore(nuevo, ref) {
            nodo.children = nodo.children.filter(c => c !== nuevo);
            nuevo.parentNode = nodo;
            if (!ref) {
                nodo.children.push(nuevo);
                return nuevo;
            }
            const idx = nodo.children.indexOf(ref);
            if (idx === -1) nodo.children.push(nuevo);
            else nodo.children.splice(idx, 0, nuevo);
            return nuevo;
        },
        get nextSibling() {
            if (!nodo.parentNode) return null;
            const idx = nodo.parentNode.children.indexOf(nodo);
            return idx >= 0 && idx + 1 < nodo.parentNode.children.length ? nodo.parentNode.children[idx + 1] : null;
        },
        classList: {
            add(c) { clases.add(c); },
            remove(c) { clases.delete(c); },
            contains(c) { return clases.has(c); },
        },
        closest(selector) {
            if (selector === '[data-ficha-drag-handle]' && attrMap['data-ficha-drag-handle'] !== undefined) return nodo;
            if (selector.includes('card-ficha') && clases.has('card-ficha')) return nodo;
            if (selector.includes('compact-ficha-row') && clases.has('compact-ficha-row')) return nodo;
            return nodo.parentNode ? nodo.parentNode.closest(selector) : null;
        },
        contains(otro) {
            let actual = otro;
            while (actual) {
                if (actual === nodo) return true;
                actual = actual.parentNode;
            }
            return false;
        },
        querySelectorAll(selector) {
            const res = [];
            const caminar = (actual) => {
                for (const h of actual.children) {
                    const esCard = selector.includes('card-ficha') && h.classList.contains('card-ficha') && h.getAttribute('data-ficha-id');
                    const esRow = selector.includes('compact-ficha-row') && h.classList.contains('compact-ficha-row') && h.getAttribute('data-ficha-id');
                    if (esCard || esRow) res.push(h);
                    caminar(h);
                }
            };
            caminar(nodo);
            return res;
        },
    };
    return nodo;
}

function crearEscenario(ids = [10, 20, 30]) {
    const grid = crearNodoSimulado('div', { id: 'dashboard-cards-grid', 'data-orden-url': '/fichas/orden' });
    const compactBody = crearNodoSimulado('tbody');
    const resetBtn = crearNodoSimulado('button', { id: 'dashboard-order-reset', hidden: true });
    const statusEl = crearNodoSimulado('p', { id: 'dashboard-order-status', className: 'dashboard-order-status sr-only' });
    const csrfMeta = crearNodoSimulado('meta', { name: 'csrf-token', content: 'token-prueba' });

    const handlesCards = {};
    for (const id of ids) {
        const card = crearNodoSimulado('article', {
            className: 'card card-ficha',
            'data-ficha-id': id,
            'data-ficha-codigo': `200${id}`,
        });
        const handle = crearNodoSimulado('button', {
            className: 'ficha-drag-handle',
            'data-ficha-drag-handle': '',
        });
        card.appendChild(handle);
        grid.appendChild(card);
        handlesCards[id] = handle;

        const row = crearNodoSimulado('tr', {
            className: 'compact-ficha-row',
            'data-ficha-id': id,
            'data-ficha-codigo': `200${id}`,
        });
        compactBody.appendChild(row);
    }

    const doc = {
        getElementById(id) {
            if (id === 'dashboard-cards-grid') return grid;
            if (id === 'dashboard-order-reset') return resetBtn;
            if (id === 'dashboard-order-status') return statusEl;
            return null;
        },
        querySelector(sel) {
            if (sel === '#dashboard-compact-view tbody') return compactBody;
            if (sel === 'meta[name="csrf-token"]') return csrfMeta;
            return null;
        },
    };

    return { doc, grid, compactBody, resetBtn, statusEl, handlesCards };
}

test('utilidades de orden extraen y reordenan nodos correctamente', () => {
    const { grid } = crearEscenario([1, 2, 3]);
    assert.deepEqual(obtenerIdsEnContenedor(grid, '.card-ficha[data-ficha-id]'), [1, 2, 3]);
    aplicarOrdenEnContenedor(grid, '.card-ficha[data-ficha-id]', [3, 1, 2]);
    assert.deepEqual(obtenerIdsEnContenedor(grid, '.card-ficha[data-ficha-id]'), [3, 1, 2]);
    assert.equal(arreglosIguales([3, 1, 2], [3, 1, 2]), true);
    assert.equal(arreglosIguales([3, 1, 2], [1, 3, 2]), false);
});

test('teclado Home mueve la ficha al principio, sincroniza vista compacta y guarda con CSRF', async () => {
    const { doc, grid, compactBody, resetBtn, statusEl, handlesCards } = crearEscenario([10, 20, 30]);
    const llamadas = [];
    const fetchImpl = async (url, opts) => {
        llamadas.push({ url, opts });
        return { ok: true, status: 200, json: async () => ({ ok: true }) };
    };

    const api = initDashboardOrder(doc, { fetchImpl });
    assert.deepEqual(api.obtenerOrdenActual(), [10, 20, 30]);

    let prevented = false;
    grid.dispatchEvent({
        type: 'keydown',
        key: 'Home',
        target: handlesCards[30],
        preventDefault() { prevented = true; },
    });

    await new Promise(resolve => setTimeout(resolve, 0));

    assert.equal(prevented, true);
    assert.deepEqual(obtenerIdsEnContenedor(grid, '.card-ficha[data-ficha-id]'), [30, 10, 20]);
    assert.deepEqual(obtenerIdsEnContenedor(compactBody, '.compact-ficha-row[data-ficha-id]'), [30, 10, 20]);
    assert.equal(handlesCards[30].focused, true);
    assert.equal(resetBtn.hidden, false);
    assert.equal(llamadas.length, 1);
    assert.equal(llamadas[0].url, '/fichas/orden');
    assert.equal(llamadas[0].opts.method, 'POST');
    assert.equal(llamadas[0].opts.headers['X-CSRFToken'], 'token-prueba');
    assert.deepEqual(JSON.parse(llamadas[0].opts.body), { orden: [30, 10, 20] });
    assert.match(statusEl.textContent, /posición 1 de 3/);
});

test('si el servidor falla al guardar revierte el orden en ambas vistas y muestra error', async () => {
    const { doc, grid, compactBody, statusEl, handlesCards } = crearEscenario([10, 20, 30]);
    const fetchImpl = async () => ({ ok: false, status: 500, json: async () => ({ ok: false }) });

    initDashboardOrder(doc, { fetchImpl });

    grid.dispatchEvent({
        type: 'keydown',
        key: 'ArrowUp',
        target: handlesCards[20],
        preventDefault() {},
    });

    await new Promise(resolve => setTimeout(resolve, 0));

    assert.deepEqual(obtenerIdsEnContenedor(grid, '.card-ficha[data-ficha-id]'), [10, 20, 30]);
    assert.deepEqual(obtenerIdsEnContenedor(compactBody, '.compact-ficha-row[data-ficha-id]'), [10, 20, 30]);
    assert.equal(statusEl.classList.contains('is-error'), true);
    assert.match(statusEl.textContent, /No se pudo guardar/);
});

test('botón orden automático envía DELETE y recarga la página', async () => {
    const { doc, resetBtn } = crearEscenario([10, 20]);
    resetBtn.hidden = false;
    let recargado = false;
    const llamadas = [];
    const fetchImpl = async (url, opts) => {
        llamadas.push({ url, opts });
        return { ok: true, status: 200, json: async () => ({ ok: true }) };
    };

    initDashboardOrder(doc, { fetchImpl, reloadImpl: () => { recargado = true; } });
    resetBtn.dispatchEvent({ type: 'click' });

    await new Promise(resolve => setTimeout(resolve, 0));

    assert.equal(llamadas.length, 1);
    assert.equal(llamadas[0].opts.method, 'DELETE');
    assert.equal(llamadas[0].opts.headers['X-CSRFToken'], 'token-prueba');
    assert.equal(recargado, true);
});
