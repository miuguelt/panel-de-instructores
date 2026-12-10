/**
 * Tareas y evidencias del historial del aprendiz (app/static/js/historial_evidencias.js).
 *
 * Cubre la agrupación, el orden, los filtros, las preferencias y el modo de
 * calificación múltiple sobre un DOM mínimo.
 *
 * Se ejecuta con `node --test tests_js/historial_evidencias.test.cjs`.
 */
const assert = require('node:assert/strict');
const test = require('node:test');
const {
    datosTarjeta,
    notaNumerica,
    claveGrupo,
    etiquetaGrupo,
    ordenarTarjetas,
    coincide,
    agrupar,
    valoresComunes,
    leerPreferencias,
    guardarPreferencias,
    initHistorialEvidencias,
    CLAVE_PREFERENCIAS,
} = require('../app/static/js/historial_evidencias.js');

function tarea(extra = {}) {
    return {
        estado: 'pendiente', grupal: false, titulo: 'Tarea', corte: '', corteNombre: '',
        limite: '', nota: '', calificada: false, calificable: false, orden: 0, ...extra,
    };
}

test('datosTarjeta convierte el dataset y notaNumerica acepta coma decimal', () => {
    const datos = datosTarjeta({
        taskEstado: 'entregada', taskGrupal: 'true', taskTitulo: 'API', taskCorte: '3',
        taskCorteNombre: 'Trimestre 2', taskLimite: '2026-10-05T23:59:00', taskNota: '4,5',
        taskCalificada: 'true', taskOrden: '4', entregaId: '9',
    });
    assert.deepEqual(datos, {
        estado: 'entregada', grupal: true, titulo: 'API', corte: '3', corteNombre: 'Trimestre 2',
        limite: '2026-10-05T23:59:00', nota: '4,5', calificada: true, calificable: true, orden: 4,
    });
    assert.equal(datosTarjeta({}).calificable, false);
    assert.equal(notaNumerica('4,5'), 4.5);
    assert.equal(notaNumerica('A'), null);
    assert.equal(notaNumerica(''), null);
});

test('claveGrupo y etiquetaGrupo cubren cada criterio', () => {
    assert.deepEqual(claveGrupo(tarea({ estado: 'vencida' }), 'estado'), { clave: 'vencida', orden: 0 });
    assert.equal(claveGrupo(tarea({ estado: 'raro' }), 'estado').orden, 5);
    assert.equal(etiquetaGrupo(tarea({ estado: 'retraso' }), 'estado'), 'Entregadas con retraso');
    assert.equal(etiquetaGrupo(tarea({ estado: 'raro' }), 'estado'), 'Otro estado');

    assert.deepEqual(claveGrupo(tarea({ corte: '7' }), 'corte'), { clave: 'corte-7', orden: 7 });
    assert.equal(claveGrupo(tarea(), 'corte').clave, 'sin-corte');
    assert.equal(etiquetaGrupo(tarea({ corte: '7', corteNombre: 'Trimestre 3' }), 'corte'), 'Trimestre 3');
    assert.equal(etiquetaGrupo(tarea({ corte: '7' }), 'corte'), 'Corte 7');
    assert.equal(etiquetaGrupo(tarea(), 'corte'), 'Sin trimestre o corte');

    assert.equal(claveGrupo(tarea({ grupal: true }), 'tipo').clave, 'grupal');
    assert.equal(etiquetaGrupo(tarea(), 'tipo'), 'Actividades individuales');
    assert.equal(etiquetaGrupo(tarea({ grupal: true }), 'tipo'), 'Trabajos grupales');

    assert.deepEqual(claveGrupo(tarea({ limite: '2026-03-14T10:00:00' }), 'mes'), { clave: '2026-03', orden: 202603 });
    assert.equal(etiquetaGrupo(tarea({ limite: '2026-03-14T10:00:00' }), 'mes'), 'Marzo de 2026');
    assert.equal(etiquetaGrupo(tarea(), 'mes'), 'Sin fecha límite');

    assert.equal(claveGrupo(tarea(), 'ninguno').clave, 'todas');
    assert.equal(etiquetaGrupo(tarea(), 'ninguno'), 'Todas las tareas');
});

test('ordenarTarjetas por fecha, título y nota sin mutar la lista', () => {
    const lista = [
        tarea({ titulo: 'b', limite: '2026-05-01', nota: '3', orden: 0 }),
        tarea({ titulo: 'A', limite: '', nota: '', orden: 1 }),
        tarea({ titulo: 'c', limite: '2026-01-01', nota: '4.8', orden: 2 }),
        tarea({ titulo: 'a2', limite: '2026-05-01', nota: 'B', orden: 3 }),
    ];
    const titulos = (l) => l.map((t) => t.titulo);
    assert.deepEqual(titulos(ordenarTarjetas(lista, 'limite-asc')), ['c', 'b', 'a2', 'A']);
    assert.deepEqual(titulos(ordenarTarjetas(lista, 'limite-desc')), ['b', 'a2', 'c', 'A']);
    assert.deepEqual(titulos(ordenarTarjetas(lista, 'titulo')), ['A', 'a2', 'b', 'c']);
    assert.deepEqual(titulos(ordenarTarjetas(lista, 'nota-desc')), ['c', 'b', 'A', 'a2']);
    assert.deepEqual(titulos(ordenarTarjetas(lista, 'nota-asc')), ['b', 'c', 'A', 'a2']);
    assert.deepEqual(titulos(ordenarTarjetas(lista, 'desconocido')), ['b', 'A', 'c', 'a2']);
    assert.equal(lista[0].titulo, 'b');
});

test('coincide aplica filtro de estado y búsqueda por título', () => {
    const pendiente = tarea({ titulo: 'Diseño de Base de Datos' });
    const entregada = tarea({ estado: 'retraso', calificable: true });
    const calificada = tarea({ estado: 'entregada', calificable: true, calificada: true, grupal: true });
    assert.ok(coincide(pendiente, 'todas', ''));
    assert.ok(coincide(pendiente, 'pendientes', 'base'));
    assert.ok(!coincide(pendiente, 'pendientes', 'flask'));
    assert.ok(coincide(entregada, 'entregadas'));
    assert.ok(!coincide(pendiente, 'entregadas'));
    assert.ok(coincide(calificada, 'grupales'));
    assert.ok(coincide(entregada, 'sin-calificar'));
    assert.ok(!coincide(calificada, 'sin-calificar'));
    assert.ok(!coincide(pendiente, 'sin-calificar'));
});

test('agrupar ordena grupos por prioridad y tarjetas dentro de cada grupo', () => {
    const lista = [
        { datos: tarea({ estado: 'entregada', titulo: 'z', orden: 0 }) },
        { datos: tarea({ estado: 'vencida', titulo: 'y', orden: 1 }) },
        { datos: tarea({ estado: 'entregada', titulo: 'a', orden: 2 }) },
    ];
    const grupos = agrupar(lista, 'estado', 'titulo');
    assert.deepEqual(grupos.map((g) => [g.clave, g.etiqueta, g.items.map((i) => i.datos.titulo)]), [
        ['vencida', 'Vencidas', ['y']],
        ['entregada', 'Entregadas a tiempo', ['a', 'z']],
    ]);
    const porMes = agrupar([
        { datos: tarea({ titulo: 'sin', orden: 0 }) },
        { datos: tarea({ titulo: 'feb', limite: '2026-02-02', orden: 1 }) },
    ], 'mes', 'limite-asc');
    assert.deepEqual(porMes.map((g) => g.etiqueta), ['Febrero de 2026', 'Sin fecha límite']);
});

test('valoresComunes omite campos vacíos y preferencias se sanean', () => {
    assert.deepEqual(valoresComunes({ calificacion: ' 4 ', estado_revision: '', feedback: '  ' }), { calificacion: '4' });

    const memoria = new Map();
    const storage = { getItem: (k) => memoria.get(k) ?? null, setItem: (k, v) => memoria.set(k, v) };
    assert.deepEqual(leerPreferencias(storage), { agrupar: 'estado', ordenar: 'limite-asc', vista: 'tarjetas' });
    guardarPreferencias(storage, { agrupar: 'mes', ordenar: 'titulo', vista: 'lista' });
    assert.deepEqual(leerPreferencias(storage), { agrupar: 'mes', ordenar: 'titulo', vista: 'lista' });
    memoria.set(CLAVE_PREFERENCIAS, JSON.stringify({ agrupar: 'x', ordenar: 'y', vista: 'z' }));
    assert.deepEqual(leerPreferencias(storage), { agrupar: 'estado', ordenar: 'limite-asc', vista: 'tarjetas' });
    memoria.set(CLAVE_PREFERENCIAS, '{roto');
    assert.equal(leerPreferencias(storage).agrupar, 'estado');
    assert.equal(leerPreferencias(null).vista, 'tarjetas');
    const fallido = { setItem: () => { throw new Error('lleno'); } };
    assert.doesNotThrow(() => guardarPreferencias(fallido, {}));
});

// ---------- DOM mínimo ----------
function camel(nombre) {
    return nombre.replace(/^data-/, '').replace(/-([a-z])/g, (_m, l) => l.toUpperCase());
}

class Nodo {
    constructor(tag = 'div', attrs = {}) {
        this.tagName = tag.toUpperCase();
        this.attrs = new Map();
        this.dataset = {};
        this.children = [];
        this.parent = null;
        this.listeners = {};
        this.hidden = false;
        this.disabled = false;
        this.checked = false;
        this.value = '';
        this.textContent = '';
        this.clases = new Set();
        const nodo = this;
        this.classList = {
            toggle(c, f) { if (f ?? !nodo.clases.has(c)) nodo.clases.add(c); else nodo.clases.delete(c); },
            contains(c) { return nodo.clases.has(c); },
        };
        Object.entries(attrs).forEach(([k, v]) => this.setAttribute(k, v));
    }
    set className(v) { this.clases = new Set(String(v).split(/\s+/).filter(Boolean)); }
    get className() { return Array.from(this.clases).join(' '); }
    setAttribute(k, v) {
        this.attrs.set(k, String(v));
        if (k.startsWith('data-')) this.dataset[camel(k)] = String(v);
        if (k === 'class') this.className = v;
        if (k === 'id') this.id = String(v);
    }
    getAttribute(k) { return this.attrs.get(k) ?? null; }
    get firstChild() { return this.children[0] ?? null; }
    appendChild(hijo) {
        if (hijo.parent) hijo.parent.removeChild(hijo);
        hijo.parent = this;
        this.children.push(hijo);
        return hijo;
    }
    removeChild(hijo) { this.children = this.children.filter((h) => h !== hijo); hijo.parent = null; return hijo; }
    addEventListener(tipo, fn) { (this.listeners[tipo] ??= []).push(fn); }
    emitir(tipo, evento = {}) {
        const e = { defaultPrevented: false, preventDefault() { this.defaultPrevented = true; }, ...evento };
        (this.listeners[tipo] ?? []).forEach((fn) => fn(e));
        return e;
    }
    click() { return this.emitir('click'); }
    focus() { this.enfocado = true; }
    coincide(selector) {
        if (selector.startsWith('.')) return this.clases.has(selector.slice(1));
        const m = selector.match(/^\[([\w-]+)(?:="([^"]*)")?\]$/);
        if (!m) throw new Error('Selector no soportado: ' + selector);
        return this.attrs.has(m[1]) && (m[2] === undefined || this.attrs.get(m[1]) === m[2]);
    }
    querySelectorAll(selector) {
        const out = [];
        const visitar = (n) => n.children.forEach((h) => { if (h.coincide(selector)) out.push(h); visitar(h); });
        visitar(this);
        return out;
    }
    querySelector(selector) { return this.querySelectorAll(selector)[0] ?? null; }
}

function construirDocumento() {
    const raiz = new Nodo('body');
    const doc = {
        raiz,
        createElement: (tag) => new Nodo(tag),
        querySelector: (s) => raiz.querySelector(s),
        querySelectorAll: (s) => raiz.querySelectorAll(s),
        getElementById: (id) => raiz.querySelectorAll('[id]').find((n) => n.id === id) ?? null,
    };
    const chips = ['todas', 'pendientes', 'entregadas', 'sin-calificar', 'grupales'].map((f) => raiz.appendChild(new Nodo('button', { 'data-task-filter': f })));
    const tablero = raiz.appendChild(new Nodo('section', { 'data-task-board': '' }));
    const busqueda = tablero.appendChild(new Nodo('input', { 'data-task-search': '' }));
    const grupo = tablero.appendChild(new Nodo('select', { 'data-task-group-by': '' }));
    const orden = tablero.appendChild(new Nodo('select', { 'data-task-sort': '' }));
    const vistas = ['tarjetas', 'lista'].map((v) => tablero.appendChild(new Nodo('button', { 'data-task-view': v })));
    const toggle = tablero.appendChild(new Nodo('button', { 'data-grade-toggle': '' }));
    const lista = tablero.appendChild(new Nodo('div', { 'data-task-list': '' }));
    const vacio = tablero.appendChild(new Nodo('div', { 'data-task-empty': '' }));

    function tarjeta(attrs, entregaId) {
        const card = lista.appendChild(new Nodo('article', { 'data-task-card': '', ...attrs, ...(entregaId ? { 'data-entrega-id': entregaId } : {}) }));
        if (entregaId) {
            const sel = card.appendChild(new Nodo('label', { class: 'report-task-select' }));
            sel.appendChild(new Nodo('input', { 'data-grade-check': '', value: entregaId }));
            card.appendChild(new Nodo('button', { 'data-grade-one': '' }));
            const campos = card.appendChild(new Nodo('fieldset', { 'data-grade-fields': '' }));
            ['calificacion', 'estado_revision', 'feedback'].forEach((c) => {
                const campo = campos.appendChild(new Nodo('input', { 'data-grade-input': c }));
                campo.disabled = true;
            });
        }
        return card;
    }
    const a = tarjeta({ 'data-task-estado': 'entregada', 'data-task-titulo': 'API REST', 'data-task-limite': '2026-02-01', 'data-task-orden': '0', 'data-task-calificada': 'true', 'data-task-nota': '4' }, '11');
    const b = tarjeta({ 'data-task-estado': 'retraso', 'data-task-titulo': 'Arquitectura', 'data-task-grupal': 'true', 'data-task-limite': '2026-03-01', 'data-task-orden': '1' }, '12');
    const c = tarjeta({ 'data-task-estado': 'vencida', 'data-task-titulo': 'Diagrama', 'data-task-orden': '2' });

    const form = raiz.appendChild(new Nodo('form', { id: 'form-evaluar-evidencias' }));
    const crear = (attr) => form.appendChild(new Nodo('button', { [attr]: '' }));
    const ui = {
        count: form.appendChild(new Nodo('strong', { 'data-grade-count': '' })),
        submit: crear('data-grade-submit'),
        error: form.appendChild(new Nodo('p', { 'data-grade-error': '' })),
        pendientes: crear('data-grade-select-pending'),
        limpiar: crear('data-grade-clear'),
        cancelar: crear('data-grade-cancel'),
        aplicar: crear('data-grade-apply'),
        panel: form.appendChild(new Nodo('details', { 'data-grade-common-panel': '' })),
        comunes: ['calificacion', 'estado_revision', 'feedback'].map((c) => form.appendChild(new Nodo('input', { 'data-grade-common': c }))),
    };
    return { doc, chips, busqueda, grupo, orden, vistas, toggle, lista, vacio, form, ui, tarjetas: [a, b, c] };
}

const campo = (card, nombre) => card.querySelector(`[data-grade-input="${nombre}"]`);
const check = (card) => card.querySelector('[data-grade-check]');

test('initHistorialEvidencias sin tablero no hace nada', () => {
    const doc = { querySelector: () => null };
    assert.equal(initHistorialEvidencias(doc, null), null);
});

test('agrupa, filtra, busca, cambia vista y persiste preferencias', () => {
    const memoria = new Map();
    const storage = { getItem: (k) => memoria.get(k) ?? null, setItem: (k, v) => memoria.set(k, v) };
    const e = construirDocumento();
    initHistorialEvidencias(e.doc, storage);

    const grupos = e.lista.children.filter((n) => n.clases.has('report-task-group'));
    assert.deepEqual(grupos.map((g) => g.dataset.taskGroup), ['vencida', 'retraso', 'entregada']);
    assert.equal(grupos[0].children[0].textContent, 'Vencidas · 1');
    assert.equal(e.lista.dataset.view, 'tarjetas');

    e.grupo.value = 'ninguno';
    e.grupo.emitir('change');
    assert.deepEqual(e.lista.children.map((n) => n.dataset.taskTitulo), ['API REST', 'Arquitectura', 'Diagrama']);
    assert.equal(JSON.parse(memoria.get(CLAVE_PREFERENCIAS)).agrupar, 'ninguno');

    e.orden.value = 'titulo';
    e.orden.emitir('change');
    e.chips[1].click();
    assert.deepEqual(e.tarjetas.map((t) => t.hidden), [true, true, false]);
    assert.equal(e.chips[1].getAttribute('aria-pressed'), 'true');
    assert.equal(e.vacio.hidden, true);

    e.busqueda.value = 'zzz';
    e.busqueda.emitir('input');
    assert.equal(e.vacio.hidden, false);

    e.vistas[1].click();
    assert.equal(e.lista.dataset.view, 'lista');
    assert.equal(e.vistas[1].getAttribute('aria-pressed'), 'true');
    assert.equal(JSON.parse(memoria.get(CLAVE_PREFERENCIAS)).vista, 'lista');
});

test('modo de calificación: seleccionar, aplicar comunes, validar y enviar', () => {
    const e = construirDocumento();
    const [a, b, c] = e.tarjetas;
    initHistorialEvidencias(e.doc, null);
    assert.equal(e.form.hidden, true);
    assert.equal(e.ui.panel.open, true, 'sin matchMedia los valores comunes quedan abiertos');

    e.toggle.click();
    assert.equal(e.form.hidden, false);
    assert.equal(e.toggle.textContent, 'Salir de calificación');
    assert.equal(e.ui.submit.disabled, true);

    e.ui.pendientes.click();
    assert.equal(check(a).checked, false, 'la ya calificada no se marca');
    assert.equal(check(b).checked, true);
    assert.equal(campo(b, 'calificacion').disabled, false);
    assert.equal(campo(a, 'calificacion').disabled, true);
    assert.equal(e.ui.count.textContent, '1 seleccionada');
    assert.equal(e.ui.submit.textContent, 'Guardar 1 calificación');

    check(a).checked = true;
    check(a).emitir('change');
    assert.equal(e.ui.count.textContent, '2 seleccionadas');
    assert.ok(a.classList.contains('is-selected'));

    e.ui.comunes[0].value = '4.2';
    e.ui.comunes[2].value = 'Buen trabajo';
    campo(a, 'estado_revision').value = 'rechazada';
    e.ui.aplicar.click();
    assert.equal(campo(a, 'calificacion').value, '4.2');
    assert.equal(campo(b, 'feedback').value, 'Buen trabajo');
    assert.equal(campo(a, 'estado_revision').value, 'rechazada', 'estado vacío no sobrescribe');

    campo(b, 'calificacion').value = ' ';
    const bloqueado = e.form.emitir('submit');
    assert.equal(bloqueado.defaultPrevented, true);
    assert.equal(e.ui.error.hidden, false);
    assert.match(e.ui.error.textContent, /«Arquitectura»/);

    campo(b, 'calificacion').value = '3';
    const enviado = e.form.emitir('submit');
    assert.equal(enviado.defaultPrevented, false);
    assert.equal(e.ui.submit.disabled, true);
    assert.equal(e.ui.submit.textContent, 'Guardando…');

    e.ui.limpiar.click();
    assert.equal(e.ui.count.textContent, '0 seleccionadas');
    const vacio = e.form.emitir('submit');
    assert.equal(vacio.defaultPrevented, true);
    assert.equal(e.ui.error.textContent, 'Selecciona al menos una evidencia.');

    e.ui.cancelar.click();
    assert.equal(e.form.hidden, true);
    assert.equal(c.querySelector('[data-grade-check]'), null, 'sin entrega no es calificable');
});

test('el botón Calificar de una tarjeta activa el modo y enfoca la nota', () => {
    const e = construirDocumento();
    const [, b] = e.tarjetas;
    initHistorialEvidencias(e.doc, null);
    b.querySelector('[data-grade-one]').click();
    assert.equal(e.form.hidden, false);
    assert.equal(check(b).checked, true);
    assert.equal(campo(b, 'calificacion').enfocado, true);
    e.toggle.click();
    assert.equal(check(b).checked, false);
    assert.equal(e.form.hidden, true);
});
