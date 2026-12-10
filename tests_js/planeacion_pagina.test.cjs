// Planeación: el script de la página vive en static/js/planeacion.js, no en línea.
// La URL del estado de importación llega por data-estado-url y el script la usa tal cual.
const assert = require('node:assert/strict');
const test = require('node:test');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const RAIZ = path.join(__dirname, '..');
const SCRIPT_CARGA = fs.readFileSync(path.join(RAIZ, 'app/static/js/planeacion_carga.js'), 'utf8');
const SCRIPT = fs.readFileSync(path.join(RAIZ, 'app/static/js/planeacion.js'), 'utf8');
const PLANTILLA = fs.readFileSync(path.join(RAIZ, 'app/templates/instructor/planeacion.html'), 'utf8');

// Elemento mínimo: la página real siempre trae los contenedores que el script busca por id.
function elemento() {
    return {
        dataset: {}, style: {}, hidden: false, textContent: '', value: '',
        classList: { add() {}, remove() {}, toggle() {}, contains: () => false },
        addEventListener() {}, setAttribute() {}, getAttribute: () => null, removeAttribute() {},
        querySelector: () => null, querySelectorAll: () => [], appendChild() {}, closest: () => null,
    };
}

function entorno(pendiente) {
    const llamadas = { fetch: [], timeouts: [] };
    const vacio = () => elemento();
    const documento = {
        body: { addEventListener() {}, classList: { add() {}, remove() {}, toggle() {} } },
        addEventListener() {},
        getElementById: vacio,
        querySelector: (selector) => (selector === '[data-importacion-id]' ? pendiente : null),
        querySelectorAll: () => [],
    };
    const ventana = {
        location: { href: 'http://localhost/instructor/fichas/7/planeacion?importacion_id=3', replace() {} },
        setTimeout: (fn, ms) => { llamadas.timeouts.push(ms); llamadas.pendiente = fn; return 1; },
        abrirModal() {}, cerrarModal() {}, print() {},
    };
    const contexto = {
        document: documento, window: ventana, console, URL,
        fetch: (url) => { llamadas.fetch.push(url); return Promise.resolve({ ok: false }); },
    };
    vm.createContext(contexto);
    vm.runInContext(SCRIPT_CARGA, contexto);
    vm.runInContext(SCRIPT, contexto);
    return { llamadas, ventana };
}

test('la plantilla carga el script externo y no trae JavaScript en línea', () => {
    assert.match(PLANTILLA, /<script src="\{\{ url_for\('static', filename='js\/planeacion\.js'\) \}\}" defer><\/script>/);
    assert.equal(/<script>\s*\(function \(\) \{/.test(PLANTILLA), false);
    assert.match(PLANTILLA, /data-estado-url="\{\{ url_for\('instructor\.estado_importacion'/);
});

test('sin importación pendiente no consulta el servidor', () => {
    const { llamadas } = entorno(null);
    assert.deepEqual(llamadas.fetch, []);
    assert.deepEqual(llamadas.timeouts, []);
});

test('con importación pendiente consulta la URL que llega en data-estado-url', () => {
    const pendiente = { dataset: { importacionId: '3', estadoUrl: '/instructor/fichas/7/importaciones/' } };
    const { llamadas } = entorno(pendiente);
    assert.deepEqual(llamadas.timeouts, [1200]);
    llamadas.pendiente();
    assert.deepEqual(llamadas.fetch, ['/instructor/fichas/7/importaciones/3']);
});

test('el script no contiene expresiones de Jinja', () => {
    assert.equal(/\{\{|\{%/.test(SCRIPT), false);
});

test('cuando el estado es error muestra el mensaje en el banner sin recargar', async () => {
    const titulo = { textContent: 'Reporte en procesamiento' };
    const cuerpo = { textContent: 'Esperando...' };
    const clases = new Set(['pl-verdict', 'pl-tone-info']);
    const attrs = new Map();
    const pendiente = {
        dataset: { importacionId: '9', estadoUrl: '/instructor/fichas/7/importaciones/' },
        classList: {
            add: (c) => clases.add(c),
            remove: (...cs) => cs.forEach((c) => clases.delete(c)),
            contains: (c) => clases.has(c),
        },
        setAttribute: (k, v) => attrs.set(k, v),
        querySelector: (sel) => (sel === 'strong' ? titulo : sel === 'p' ? cuerpo : null),
    };
    let reemplazos = 0;
    const timeouts = [];
    let revisarFn = null;
    const contexto = {
        document: {
            body: { addEventListener() {}, classList: { add() {}, remove() {}, toggle() {} } },
            addEventListener() {},
            getElementById: () => elemento(),
            querySelector: (sel) => (sel === '[data-importacion-id]' ? pendiente : null),
            querySelectorAll: () => [],
        },
        window: {
            location: { href: 'http://localhost/instructor/fichas/7/planeacion?importacion_id=9', replace() { reemplazos += 1; } },
            setTimeout: (fn, ms) => { timeouts.push(ms); revisarFn = fn; return 1; },
            abrirModal() {}, cerrarModal() {}, print() {},
        },
        console, URL,
        fetch: () => Promise.resolve({
            ok: true,
            json: () => Promise.resolve({ estado: 'error', error: 'El reporte pertenece a otra ficha.' }),
        }),
    };
    vm.createContext(contexto);
    vm.runInContext(SCRIPT_CARGA, contexto);
    vm.runInContext(SCRIPT, contexto);
    await revisarFn();
    await new Promise((r) => setTimeout(r, 0));
    assert.equal(reemplazos, 0);
    assert.equal(clases.has('pl-tone-danger'), true);
    assert.equal(attrs.get('role'), 'alert');
    assert.equal(titulo.textContent, 'No se pudo procesar el reporte');
    assert.equal(cuerpo.textContent, 'El reporte pertenece a otra ficha.');
});

test('ante HTTP no-OK reintenta el polling en vez de detenerse', async () => {
    const timeouts = [];
    let revisarFn = null;
    const pendiente = { dataset: { importacionId: '4', estadoUrl: '/instructor/fichas/7/importaciones/' } };
    const contexto = {
        document: {
            body: { addEventListener() {}, classList: { add() {}, remove() {}, toggle() {} } },
            addEventListener() {},
            getElementById: () => elemento(),
            querySelector: (sel) => (sel === '[data-importacion-id]' ? pendiente : null),
            querySelectorAll: () => [],
        },
        window: {
            location: { href: 'http://localhost/instructor/fichas/7/planeacion?importacion_id=4', replace() {} },
            setTimeout: (fn, ms) => { timeouts.push(ms); revisarFn = fn; return 1; },
            abrirModal() {}, cerrarModal() {}, print() {},
        },
        console, URL,
        fetch: () => Promise.resolve({ ok: false, status: 503 }),
    };
    vm.createContext(contexto);
    vm.runInContext(SCRIPT_CARGA, contexto);
    vm.runInContext(SCRIPT, contexto);
    assert.deepEqual(timeouts, [1200]);
    await revisarFn();
    await new Promise((r) => setTimeout(r, 0));
    assert.deepEqual(timeouts, [1200, 5000]);
});

test('dropzone valida extensión y permite quitar archivo seleccionado', () => {
    function nodo(tag = 'div') {
        const listeners = new Map();
        const clases = new Set();
        const attrs = new Map();
        const el = {
            tagName: tag.toUpperCase(),
            children: [],
            style: {},
            dataset: {},
            files: [],
            value: '',
            textContent: '',
            className: '',
            classList: {
                add: (c) => clases.add(c),
                remove: (...cs) => cs.forEach((c) => clases.delete(c)),
                contains: (c) => clases.has(c),
                toggle: (c, f) => (f ? clases.add(c) : clases.delete(c)),
            },
            setAttribute: (k, v) => attrs.set(k, v),
            getAttribute: (k) => attrs.get(k) ?? null,
            removeAttribute: (k) => attrs.delete(k),
            addEventListener: (ev, fn) => listeners.set(ev, fn),
            emit: (ev, data) => listeners.get(ev)?.call(el, data),
            appendChild(c) { this.children.push(c); return c; },
            querySelector: () => null,
            querySelectorAll: () => [],
            closest: () => null,
        };
        return el;
    }
    const input = nodo('input');
    input.id = 'input-juicios';
    input.setAttribute('accept', '.xls,.xlsx');
    let _val = '';
    Object.defineProperty(input, 'value', {
        get: () => _val,
        set: (v) => { _val = v; if (v === '') input.files = []; },
    });
    const preview = nodo('div');
    const textSpan = nodo('span');
    const dz = nodo('div');
    dz.setAttribute('data-input-target', 'input-juicios');
    dz.querySelector = (s) => (s === '.pl-file-preview' ? preview : s === '.pl-dropzone-text' ? textSpan : null);
    const feedback = nodo('span');
    const banner = nodo('div');
    const bannerCount = nodo('span');
    const form = nodo('form');
    form.querySelectorAll = () => [input];
    const mapaIds = {
        'form-carga-unificada': form,
        'input-juicios': input,
        'pl-carga-feedback': feedback,
        'pl-banner-seleccionados': banner,
        'pl-banner-seleccionados-count': bannerCount,
    };
    const contexto = {
        document: {
            body: nodo('body'),
            createElement: (t) => nodo(t),
            addEventListener() {},
            getElementById: (id) => mapaIds[id] || nodo(),
            querySelector: () => null,
            querySelectorAll: (s) => (s === '.pl-dropzone' ? [dz] : []),
        },
        window: { location: { href: 'http://localhost/' }, setTimeout() {}, abrirModal() {}, cerrarModal() {}, print() {} },
        console, URL, fetch: () => Promise.resolve({ ok: false }),
    };
    vm.createContext(contexto);
    vm.runInContext(SCRIPT_CARGA, contexto);
    vm.runInContext(SCRIPT, contexto);

    // Archivo con extensión inválida
    input.files = [{ name: 'programa.pdf', size: 1024, type: 'application/pdf' }];
    input.emit('change');
    assert.equal(dz.classList.contains('has-file'), false);
    assert.match(feedback.textContent, /formato esperado/);

    // Archivo válido y clic en Quitar
    input.files = [{ name: 'juicios.xls', size: 2048, type: 'application/vnd.ms-excel' }];
    input.emit('change');
    assert.equal(dz.classList.contains('has-file'), true);
    assert.equal(bannerCount.textContent, '1 archivo listo');
    const btnQuitar = preview.children.find((c) => c.tagName === 'BUTTON');
    assert.ok(btnQuitar);
    btnQuitar.emit('click', { stopPropagation() {} });
    assert.equal(dz.classList.contains('has-file'), false);
    assert.equal(banner.style.display, 'none');
});
