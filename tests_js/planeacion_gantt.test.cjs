const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const { initPlaneacionGantt, normalizarTextoGantt } = require('../app/static/js/planeacion_gantt.js');

class Elemento {
    constructor(dataset = {}) {
        Object.assign(this, {
            dataset, hidden: false, listeners: {}, attrs: {}, textContent: '', value: '',
            children: [], style: {}, innerHTML: '',
        });
        this.clases = new Set();
        this.classList = {
            add: (...nombres) => nombres.forEach(n => this.clases.add(n)),
            remove: (...nombres) => nombres.forEach(n => this.clases.delete(n)),
            toggle: (nombre, activo) => {
                if (activo === undefined) {
                    if (this.clases.has(nombre)) this.clases.delete(nombre);
                    else this.clases.add(nombre);
                    return this.clases.has(nombre);
                }
                if (activo) this.clases.add(nombre);
                else this.clases.delete(nombre);
                return Boolean(activo);
            },
            contains: nombre => this.clases.has(nombre),
        };
    }
    addEventListener(nombre, callback) { (this.listeners[nombre] ??= []).push(callback); }
    dispatch(nombre, target = this, extra = {}) {
        for (const callback of this.listeners[nombre] ?? []) {
            callback({ target, preventDefault() {}, stopPropagation() {}, ...extra });
        }
    }
    click() { this.dispatch('click'); }
    setAttribute(nombre, valor) { this.attrs[nombre] = String(valor); }
    focus() { this.focused = true; }
    append(...nodos) { this.children.push(...nodos); }
    replaceChildren(...nodos) { this.children = [...nodos]; }
    closest(selector) {
        if (selector === '.pl-gantt-item') return this.filaRef || null;
        return null;
    }
    querySelector() { return null; }
    querySelectorAll() { return []; }
}

function entorno() {
    const ids = {};
    for (const id of [
        'seccion-gantt', 'pl-gantt-shell', 'pl-gantt-columnas', 'pl-gantt-fases-toggle',
        'pl-gantt-buscar', 'pl-gantt-evento', 'pl-gantt-evento-titulo', 'pl-gantt-evento-contexto',
        'pl-gantt-evento-cerrar', 'pl-gantt-prev', 'pl-gantt-next', 'pl-gantt-contador',
        'pl-gantt-vacio', 'pl-gantt-tooltip',
    ]) {
        ids[id] = new Elemento();
    }
    ids['pl-gantt-evento'].hidden = true;
    ids['pl-gantt-tooltip'].hidden = true;

    const paneles = [
        new Elemento({ nombre: '<img src=x> Inducción', contexto: 'ANÁLISIS · T1' }),
        new Elemento({ nombre: 'Competencia transversal', contexto: 'PLANEACIÓN · T2' }),
    ];
    paneles.forEach((panel, i) => {
        panel.id = 'evento-' + i;
        panel.hidden = true;
        panel.tabs = ['resumen', 'resultados', 'aprendices', 'ficha'].map(ganttTab => new Elemento({ ganttTab }));
        panel.panes = panel.tabs.map(tab => new Elemento({ ganttPane: tab.dataset.ganttTab }));
        panel.querySelectorAll = selector => selector === '[data-gantt-tab]' ? panel.tabs : panel.panes;
    });

    const filas = [
        new Elemento({ type: 'tecnicas', status: 'atrasadas', search: 'induccion sena juan perez' }),
        new Elemento({ type: 'flexibles', status: 'en_curso', search: 'ingles tecnico maria gomez' }),
    ];
    const abrir = paneles.map((panel, i) => {
        const btn = new Elemento({
            ganttTarget: panel.id,
            tipTitulo: panel.dataset.nombre,
            tipEstado: i === 0 ? 'Atrasado' : 'En curso',
            tipPlan: i === 0 ? 'T1' : 'T2',
        });
        btn.filaRef = filas[i];
        return btn;
    });

    const grupos = filas.map((fila, i) => {
        const grupo = new Elemento();
        const toggle = new Elemento();
        grupo.faseToggle = toggle;
        grupo.querySelector = sel => sel === '[data-fase-toggle]' ? toggle : null;
        grupo.querySelectorAll = sel => sel === '.pl-gantt-item' ? [fila] : [];
        return grupo;
    });

    const filtros = ['all', 'en_curso', 'atrasadas', 'tecnicas', 'flexibles'].map(filter => new Elemento({ filter }));
    const reset = new Elemento();

    ids['seccion-gantt'].querySelectorAll = selector => ({
        '[data-gantt-target]': abrir,
        '.pl-filter-btn': filtros,
        '.pl-gantt-item': filas,
        '.pl-gantt-grupo': grupos,
    })[selector] || [];
    ids['seccion-gantt'].querySelector = sel => sel === '[data-gantt-reset]' ? reset : null;
    const btnPed = new Elemento();
    ids['pl-gantt-evento'].querySelectorAll = sel => sel === '[data-pedagogico-target]' ? [btnPed] : paneles;

    const doc = new Elemento();
    doc.getElementById = id => ids[id] ?? null;
    doc.createElement = tag => new Elemento();
    doc.media = new Elemento();
    doc.media.matches = false;
    doc.defaultView = { matchMedia: () => doc.media, innerWidth: 1280 };

    return { ids, paneles, abrir, filas, grupos, filtros, reset, doc, btnPed };
}

test('El inspector lateral abre la competencia, navega entre visibles, cierra con Escape y devuelve el foco', () => {
    const e = entorno();
    initPlaneacionGantt(e.doc);
    assert.equal(e.ids['pl-gantt-evento'].hidden, true);

    e.abrir[0].dispatch('click');
    assert.equal(e.ids['pl-gantt-evento'].hidden, false);
    assert.equal(e.ids['pl-gantt-shell'].classList.contains('is-drawer-open'), true);
    assert.equal(e.filas[0].classList.contains('is-selected'), true);
    assert.equal(e.abrir[0].attrs['aria-expanded'], 'true');
    assert.equal(e.ids['pl-gantt-evento-titulo'].textContent, '<img src=x> Inducción');
    assert.equal(e.ids['pl-gantt-evento-contexto'].textContent, 'ANÁLISIS · T1');
    assert.deepEqual(e.paneles.map(p => p.hidden), [false, true]);
    assert.equal(e.ids['pl-gantt-prev'].disabled, true);
    assert.equal(e.ids['pl-gantt-next'].disabled, false);

    // Siguiente competencia
    e.ids['pl-gantt-next'].dispatch('click');
    assert.equal(e.ids['pl-gantt-evento-titulo'].textContent, 'Competencia transversal');
    assert.equal(e.filas[0].classList.contains('is-selected'), false);
    assert.equal(e.filas[1].classList.contains('is-selected'), true);
    assert.equal(e.ids['pl-gantt-prev'].disabled, false);
    assert.equal(e.ids['pl-gantt-next'].disabled, true);

    // Anterior competencia
    e.ids['pl-gantt-prev'].dispatch('click');
    assert.equal(e.ids['pl-gantt-evento-titulo'].textContent, '<img src=x> Inducción');

    // Cierre con Escape restaura el foco al botón origen
    e.doc.dispatch('keydown', e.doc, { key: 'Escape' });
    assert.equal(e.ids['pl-gantt-evento'].hidden, true);
    assert.equal(e.ids['pl-gantt-shell'].classList.contains('is-drawer-open'), false);
    assert.equal(e.abrir[0].focused, true);

    // Cierre con botón Cerrar
    e.abrir[1].dispatch('click');
    e.ids['pl-gantt-evento-cerrar'].dispatch('click');
    assert.equal(e.ids['pl-gantt-evento'].hidden, true);
    assert.equal(e.abrir[1].focused, true);
});

test('La columna se oculta en pantalla estrecha y conserva la preferencia del usuario', () => {
    const e = entorno();
    e.doc.media.matches = true;
    initPlaneacionGantt(e.doc);
    const control = e.ids['pl-gantt-columnas'];
    assert.equal(e.ids['seccion-gantt'].classList.contains('is-labels-hidden'), true);
    assert.equal(control.attrs['aria-expanded'], 'false');
    assert.equal(control.textContent, 'Mostrar columna');

    control.dispatch('click');
    assert.equal(e.ids['seccion-gantt'].classList.contains('is-labels-hidden'), false);
    assert.equal(control.attrs['aria-expanded'], 'true');
    assert.equal(control.textContent, 'Ocultar columna');

    e.doc.media.dispatch('change', e.doc.media, { matches: true });
    assert.equal(e.ids['seccion-gantt'].classList.contains('is-labels-hidden'), false);
});

test('Las 4 pestañas muestran solo su contenido y admiten flechas, Inicio y Fin', () => {
    const e = entorno();
    initPlaneacionGantt(e.doc);
    e.abrir[0].dispatch('click');
    const { tabs, panes } = e.paneles[0];
    assert.deepEqual(panes.map(p => p.hidden), [false, true, true, true]);
    tabs[3].dispatch('click');
    assert.deepEqual(panes.map(p => p.hidden), [true, true, true, false]);
    assert.equal(tabs[3].attrs['aria-selected'], 'true');
    assert.equal(tabs[0].tabIndex, -1);

    for (const [desde, key, destino] of [[1, 'ArrowRight', 2], [3, 'ArrowRight', 0], [0, 'ArrowLeft', 3], [2, 'Home', 0], [0, 'End', 3]]) {
        tabs[desde].dispatch('keydown', tabs[desde], { key });
        assert.equal(tabs[destino].attrs['aria-selected'], 'true');
        assert.equal(tabs[destino].tabIndex, 0);
        assert.equal(tabs[destino].focused, true);
        assert.equal(panes[destino].hidden, false);
    }
});

test('Los filtros, la búsqueda por texto y el pliegue de fases funcionan coordinadamente', () => {
    const e = entorno();
    initPlaneacionGantt(e.doc);
    assert.equal(e.ids['pl-gantt-contador'].textContent, '2 de 2 competencias');

    // Filtro En curso
    e.filtros[1].dispatch('click');
    assert.equal(e.filas[0].hidden, true);
    assert.equal(e.filas[1].hidden, false);
    assert.equal(e.grupos[0].hidden, true);
    assert.equal(e.grupos[1].hidden, false);
    assert.equal(e.ids['pl-gantt-contador'].textContent, '1 de 2 competencias');

    // Reset y búsqueda por texto (instructor)
    e.reset.dispatch('click');
    assert.equal(e.ids['pl-gantt-contador'].textContent, '2 de 2 competencias');
    e.ids['pl-gantt-buscar'].value = 'María';
    e.ids['pl-gantt-buscar'].dispatch('input');
    assert.equal(e.filas[0].hidden, true);
    assert.equal(e.filas[1].hidden, false);
    assert.equal(e.ids['pl-gantt-contador'].textContent, '1 de 2 competencias');

    // Sin resultados muestra estado vacío y reset limpia búsqueda
    e.ids['pl-gantt-buscar'].value = 'inexistente';
    e.ids['pl-gantt-buscar'].dispatch('input');
    assert.equal(e.ids['pl-gantt-vacio'].hidden, false);
    e.reset.dispatch('click');
    assert.equal(e.ids['pl-gantt-buscar'].value, '');
    assert.equal(e.ids['pl-gantt-vacio'].hidden, true);

    // Plegado individual y global de fases
    e.grupos[0].faseToggle.dispatch('click');
    assert.equal(e.grupos[0].classList.contains('is-collapsed'), true);
    assert.equal(e.grupos[0].faseToggle.attrs['aria-expanded'], 'false');

    e.ids['pl-gantt-fases-toggle'].dispatch('click');
    assert.equal(e.grupos[0].classList.contains('is-collapsed'), true);
    assert.equal(e.grupos[1].classList.contains('is-collapsed'), true);
    assert.equal(e.ids['pl-gantt-fases-toggle'].textContent, 'Expandir fases');

    e.ids['pl-gantt-fases-toggle'].dispatch('click');
    assert.equal(e.grupos[0].classList.contains('is-collapsed'), false);
    assert.equal(e.grupos[1].classList.contains('is-collapsed'), false);
    assert.equal(e.ids['pl-gantt-fases-toggle'].textContent, 'Contraer fases');
});

test('El tooltip enriquecido aparece al enfocar/pasar el cursor y se oculta al salir', () => {
    const e = entorno();
    initPlaneacionGantt(e.doc);
    e.abrir[0].dispatch('mouseenter');
    assert.equal(e.ids['pl-gantt-tooltip'].hidden, false);
    assert.equal(e.ids['pl-gantt-tooltip'].children[0].textContent, '<img src=x> Inducción');
    e.abrir[0].dispatch('mouseleave');
    assert.equal(e.ids['pl-gantt-tooltip'].hidden, true);
    e.abrir[1].dispatch('focus');
    assert.equal(e.ids['pl-gantt-tooltip'].hidden, false);
    e.abrir[1].dispatch('blur');
    assert.equal(e.ids['pl-gantt-tooltip'].hidden, true);
    assert.equal(normalizarTextoGantt('  Árbol Ñ  '), 'arbol n');
});

test('La vista vacía y un evento ausente no fallan ni abren datos incorrectos', () => {
    assert.equal(initPlaneacionGantt({ getElementById: () => null }), undefined);
    const e = entorno();
    e.abrir[0].dataset.ganttTarget = 'inexistente';
    initPlaneacionGantt(e.doc);
    e.abrir[0].dispatch('click');
    assert.equal(e.ids['pl-gantt-evento'].hidden, true);
    assert.ok(e.paneles.every(panel => panel.hidden));
});

test('El inspector renderiza en línea aprendices y ficha pedagógica cuando existen catálogos', () => {
    const { renderAprendicesInline, renderFichaInline } = require('../app/static/js/planeacion_gantt_inspector.js');
    const aprendicesSlot = new Elemento({ seguimientoId: 'tramo-1' });
    const fichaSlot = new Elemento({ competenciaNombre: 'Construcción' });
    const panel = new Elemento({ nombre: 'Construcción' });
    panel.querySelector = sel => sel === '[data-gantt-aprendices-inline]' ? aprendicesSlot : (sel === '[data-gantt-ficha-inline]' ? fichaSlot : null);
    const doc = { createElement: () => new Elemento() };
    const evalCat = {
        'tramo-1': {
            resultados: [{ id: 'r1', codigo: '220501', nombre: 'Implementar módulos' }],
            aprendices: [
                { nombre: 'Ana Pérez', documento: '123', estado: 'pendiente', evaluados: 0, total: 1 },
                { nombre: 'Luis Gómez', documento: '456', estado: 'evaluado', evaluados: 1, total: 1 },
            ],
        },
    };
    renderAprendicesInline(doc, panel, evalCat);
    assert.equal(aprendicesSlot.dataset.montado, '1');
    assert.equal(aprendicesSlot.children.length, 2);

    const pedCat = { Construccion: { nombre: 'Construcción' } };
    const fakeWin = {
        PlaneacionCatalogo: {
            buscarEnCatalogo: (cat, n) => cat.Construccion,
            renderVistaIntegral: (dato, q) => `<p>${dato.nombre}:${q}</p>`,
        },
    };
    renderFichaInline(doc, panel, pedCat, fakeWin);
    assert.equal(fichaSlot.dataset.montado, '1');
    assert.equal(fichaSlot.children[1].innerHTML, '<p>Construcción:</p>');
});

test('Cubre fallback sin matchMedia, JSON válido/inválido, tooltip posicionado, Escape con modal y botón pedagógico', () => {
    const e = entorno();
    const evalJson = new Elemento();
    evalJson.textContent = '{"tramo-1":{"aprendices":[]}}';
    const catJson = new Elemento();
    catJson.textContent = '{malformed';
    const origGet = e.doc.getElementById;
    e.doc.getElementById = id => id === 'pl-evaluaciones-json' ? evalJson : (id === 'pl-catalogo-json' ? catJson : origGet(id));
    e.doc.defaultView = { innerWidth: 800 };
    e.abrir[0].getBoundingClientRect = () => ({ left: 400, width: 100, top: 20, bottom: 60 });
    e.ids['pl-gantt-tooltip'].getBoundingClientRect = () => ({ width: 200, height: 80 });
    e.abrir[1].getBoundingClientRect = () => ({ left: 50, width: 100, top: 300, bottom: 340 });

    initPlaneacionGantt(e.doc);
    e.abrir[0].dispatch('mouseenter');
    assert.equal(e.ids['pl-gantt-tooltip'].style.top, '70px');
    e.abrir[1].dispatch('focus');
    assert.equal(e.ids['pl-gantt-tooltip'].style.top, '210px');

    // Con dialog[open] abierto, Escape NO cierra el inspector.
    e.abrir[0].click();
    assert.equal(e.ids['pl-gantt-evento'].hidden, false);
    e.doc.querySelector = sel => sel === 'dialog[open]' ? {} : null;
    e.doc.dispatch('keydown', e.doc, { key: 'Escape' });
    assert.equal(e.ids['pl-gantt-evento'].hidden, false);

    // Clic en [data-pedagogico-target] dentro del inspector lo cierra y devuelve foco.
    e.btnPed.click();
    assert.equal(e.ids['pl-gantt-evento'].hidden, true);
    assert.equal(e.abrir[0].focused, true);
});

test('El cronograma se inicializa al cargarlo en el navegador', () => {
    const e = entorno();
    vm.runInNewContext(fs.readFileSync(require.resolve('../app/static/js/planeacion_gantt.js'), 'utf8'), { document: e.doc });
    e.abrir[0].dispatch('click');
    assert.equal(e.ids['pl-gantt-evento'].hidden, false);
});
