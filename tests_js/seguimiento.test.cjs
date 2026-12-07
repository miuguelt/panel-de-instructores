/**
 * Filtros de casos de seguimiento (app/static/js/seguimiento.js).
 *
 * Al abrir la página el filtro se aplica sin mover la vista: antes llamaba a
 * FiltroVista.aplicar, que desplazaba la página hasta la barra de filtros y
 * dejaba fuera de pantalla el título y el resumen.
 *
 * Se ejecuta con `node --test tests_js/seguimiento.test.cjs`.
 */
const assert = require('node:assert/strict');
const test = require('node:test');
const {
    initFollowupFilters,
    initFollowupModals,
    initPlanesFilters,
    initNovedadesWorkspace,
    initObservadorWorkspace,
    registrar,
} = require('../app/static/js/seguimiento.js');

class Nodo {
    constructor(atributos = {}) {
        this.dataset = { ...atributos.dataset };
        this.value = atributos.value ?? '';
        this.textContent = '';
        this.hidden = false;
        this.listeners = {};
        this.hijos = atributos.hijos ?? [];
    }
    addEventListener(tipo, callback) { (this.listeners[tipo] ??= []).push(callback); }
    disparar(tipo) { (this.listeners[tipo] ?? []).forEach(callback => callback({ target: this })); }
    querySelectorAll() { return this.hijos; }
}

function entorno({ conFiltroVista = true, sinControles = false } = {}) {
    const casos = [
        new Nodo({ dataset: { caseSearch: 'Ana Ruiz falta', casePriority: 'alta', caseStatus: 'activa' } }),
        new Nodo({ dataset: { caseSearch: 'Luis Peña tareas', casePriority: 'media', caseStatus: 'cerrada' } }),
    ];
    const elementos = {
        '[data-followup-list]': new Nodo({ hijos: casos }),
        '[data-followup-search]': new Nodo(),
        '[data-followup-priority]': new Nodo(),
        '[data-followup-status]': new Nodo(),
        '[data-followup-count]': new Nodo(),
        '[data-followup-empty]': new Nodo(),
        '.followup-filters': new Nodo(),
    };
    if (sinControles) delete elementos['[data-followup-search]'];
    const doc = { querySelector: selector => elementos[selector] ?? null };
    const desplazamientos = [];
    const win = conFiltroVista ? {
        FiltroVista: {
            normalizar: texto => String(texto ?? '').toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, ''),
            aplicar(ancla, accion) { desplazamientos.push(ancla); return accion(); },
            debounce: fn => fn,
        },
    } : {};
    return { doc, win, casos, elementos, desplazamientos };
}

test('al cargar filtra y cuenta sin mover la vista', () => {
    const e = entorno();
    initFollowupFilters(e.doc, e.win);
    assert.equal(e.elementos['[data-followup-count]'].textContent, '2 casos');
    assert.deepEqual(e.desplazamientos, [], 'la carga inicial no debe desplazar la página');
    assert.equal(e.elementos['[data-followup-list]'].dataset.followupReady, 'true');
});

test('los cambios del usuario sí conservan la posición de lectura', () => {
    const e = entorno();
    initFollowupFilters(e.doc, e.win);
    e.elementos['[data-followup-search]'].value = 'PEÑA';
    e.elementos['[data-followup-search]'].disparar('input');
    assert.equal(e.elementos['[data-followup-count]'].textContent, '1 caso');
    assert.equal(e.casos[0].hidden, true);
    assert.equal(e.desplazamientos.length, 1);
    e.elementos['[data-followup-search]'].value = '';
    e.elementos['[data-followup-priority]'].value = 'baja';
    e.elementos['[data-followup-priority]'].disparar('change');
    assert.equal(e.elementos['[data-followup-empty]'].hidden, false);
    e.elementos['[data-followup-priority]'].value = '';
    e.elementos['[data-followup-status]'].value = 'cerrada';
    e.elementos['[data-followup-status]'].disparar('change');
    assert.equal(e.elementos['[data-followup-count]'].textContent, '1 caso');
});

test('sin FiltroVista filtra directamente y normaliza tildes', () => {
    const e = entorno({ conFiltroVista: false });
    initFollowupFilters(e.doc, e.win);
    e.elementos['[data-followup-search]'].value = 'pena';
    e.elementos['[data-followup-search]'].disparar('input');
    assert.equal(e.elementos['[data-followup-count]'].textContent, '1 caso');
});

test('no se inicializa dos veces ni sin sus controles', () => {
    const e = entorno();
    initFollowupFilters(e.doc, e.win);
    e.elementos['[data-followup-count]'].textContent = 'sin cambios';
    initFollowupFilters(e.doc, e.win);
    assert.equal(e.elementos['[data-followup-count]'].textContent, 'sin cambios');
    const incompleto = entorno({ sinControles: true });
    initFollowupFilters(incompleto.doc, incompleto.win);
    assert.equal(incompleto.elementos['[data-followup-count]'].textContent, '');
    assert.doesNotThrow(() => initFollowupFilters({ querySelector: () => null }, {}));
});

test('se registra al cargar la página y tras cada intercambio de htmx', () => {
    const e = entorno();
    const cuerpo = new Nodo();
    const doc = { ...e.doc, body: cuerpo, listeners: {}, addEventListener(tipo, callback) { (this.listeners[tipo] ??= []).push(callback); } };
    registrar(doc, e.win);
    doc.listeners.DOMContentLoaded[0]();
    assert.equal(e.elementos['[data-followup-count]'].textContent, '2 casos');
    assert.equal(cuerpo.listeners['htmx:afterSwap'].length, 1);
    cuerpo.disparar('htmx:afterSwap');
});

test('initPlanesFilters filtra por búsqueda, por_revisar y fase', () => {
    const planes = [
        new Nodo({ dataset: { planSearch: 'ana taller api', planStatus: 'pendiente', planRevisar: '1', planFase: 'ejecucion' } }),
        new Nodo({ dataset: { planSearch: 'luis ensayo', planStatus: 'vencido', planRevisar: '0', planFase: 'analisis' } }),
    ];
    const elementos = {
        '[data-planes-list]': new Nodo({ hijos: planes }),
        '[data-planes-search]': new Nodo(),
        '[data-planes-status]': new Nodo(),
        '[data-planes-fase]': new Nodo(),
        '[data-planes-count]': new Nodo(),
        '[data-planes-empty]': new Nodo(),
    };
    const doc = { querySelector: s => elementos[s] ?? null };
    initPlanesFilters(doc, {});
    assert.equal(elementos['[data-planes-count]'].textContent, '2 planes');

    elementos['[data-planes-status]'].value = 'por_revisar';
    elementos['[data-planes-status]'].disparar('change');
    assert.equal(elementos['[data-planes-count]'].textContent, '1 plan');
    assert.equal(planes[0].hidden, false);
    assert.equal(planes[1].hidden, true);

    elementos['[data-planes-status]'].value = '';
    elementos['[data-planes-fase]'].value = 'analisis';
    elementos['[data-planes-fase]'].disparar('change');
    assert.equal(planes[0].hidden, true);
    assert.equal(planes[1].hidden, false);
});

test('initNovedadesWorkspace oculta campos de aplazamiento y filtra tarjetas', () => {
    const fechaInicio = { name: 'fecha_inicio', required: true };
    const fechaFin = { name: 'fecha_fin', required: true };
    const bloqueAplaz = {
        hidden: false,
        querySelectorAll: () => [fechaInicio, fechaFin],
    };
    const tipoSel = new Nodo({ value: 'traslado' });
    const formNov = {
        dataset: {},
        querySelector: s => (s === '[data-novedad-tipo]' ? tipoSel : null),
        querySelectorAll: s => (s === '[data-aplazamiento-fields]' ? [bloqueAplaz] : []),
    };
    const cards = [
        new Nodo({ dataset: { novedadSearch: 'ana empresa x', hasAlerta: '1', hasNovedad: '1', hasEtapa: '1', sinAval: '1' } }),
        new Nodo({ dataset: { novedadSearch: 'luis sena', hasAlerta: '0', hasNovedad: '0', hasEtapa: '0', sinAval: '0' } }),
    ];
    const elementos = {
        '[data-novedades-list]': new Nodo({ hijos: cards }),
        '[data-novedades-search]': new Nodo(),
        '[data-novedades-filter]': new Nodo(),
        '[data-novedades-count]': new Nodo(),
        '[data-novedades-empty]': new Nodo(),
    };
    const doc = {
        querySelector: s => elementos[s] ?? null,
        querySelectorAll: s => (s === '[data-novedad-form]' ? [formNov] : []),
    };
    initNovedadesWorkspace(doc, {});
    assert.equal(bloqueAplaz.hidden, true);
    assert.equal(fechaInicio.required, false);

    tipoSel.value = 'aplazamiento';
    tipoSel.disparar('change');
    assert.equal(bloqueAplaz.hidden, false);
    assert.equal(fechaFin.required, true);

    elementos['[data-novedades-filter]'].value = 'sin_aval';
    elementos['[data-novedades-filter]'].disparar('change');
    assert.equal(elementos['[data-novedades-count]'].textContent, '1 aprendiz');
    assert.equal(cards[1].hidden, true);
});

test('initObservadorWorkspace alterna modo múltiple y filtra bitácora', () => {
    const modeInput = { value: 'individual' };
    const singleBox = { hidden: false };
    const multiBox = { hidden: true };
    const singleSelect = { required: true };
    const multiCount = { textContent: '' };
    const cb1 = new Nodo();
    cb1.checked = false;
    const cb2 = new Nodo();
    cb2.checked = false;
    const multiItem1 = new Nodo({ dataset: { multiName: 'camila gomez' } });
    multiItem1.querySelector = () => cb1;
    const multiItem2 = new Nodo({ dataset: { multiName: 'mateo rojas' } });
    multiItem2.querySelector = () => cb2;
    const btnSingle = new Nodo({ dataset: { observadorMode: 'individual' } });
    btnSingle.classList = { toggle() {} };
    btnSingle.setAttribute = () => {};
    const btnMulti = new Nodo({ dataset: { observadorMode: 'multiple' } });
    btnMulti.classList = { toggle() {} };
    btnMulti.setAttribute = () => {};
    const selectAllBtn = new Nodo();
    const clearAllBtn = new Nodo();
    const multiSearch = new Nodo();

    const obsForm = {
        dataset: {},
        querySelector: s => ({
            '[data-observador-mode-input]': modeInput,
            '[data-observador-individual]': singleBox,
            '[data-observador-multiple]': multiBox,
            '#aprendiz_id': singleSelect,
            '[data-observador-multi-search]': multiSearch,
            '[data-observador-multi-count]': multiCount,
            '[data-observador-select-all]': selectAllBtn,
            '[data-observador-clear-all]': clearAllBtn,
        }[s] ?? null),
        querySelectorAll: s => ({
            '[data-observador-mode]': [btnSingle, btnMulti],
            '[data-multi-name]': [multiItem1, multiItem2],
            '[data-observador-multi-checkbox]': [cb1, cb2],
        }[s] ?? []),
    };

    const notas = [
        new Nodo({ dataset: { obsSearch: 'camila puntualidad', obsAprendiz: '1', obsTipo: 'negativa', obsCategoria: 'puntualidad' } }),
        new Nodo({ dataset: { obsSearch: 'mateo liderazgo', obsAprendiz: '2', obsTipo: 'positiva', obsCategoria: 'liderazgo' } }),
    ];
    const elementos = {
        '[data-observador-form]': obsForm,
        '[data-observador-list]': new Nodo({ hijos: notas }),
        '[data-observador-search]': new Nodo(),
        '[data-observador-aprendiz]': new Nodo(),
        '[data-observador-tipo]': new Nodo(),
        '[data-observador-categoria]': new Nodo(),
        '[data-observador-count]': new Nodo(),
        '[data-observador-empty]': new Nodo(),
    };
    const doc = { querySelector: s => elementos[s] ?? null };
    initObservadorWorkspace(doc, {});

    btnMulti.disparar('click');
    assert.equal(modeInput.value, 'multiple');
    assert.equal(singleBox.hidden, true);
    assert.equal(multiBox.hidden, false);
    assert.equal(singleSelect.required, false);

    selectAllBtn.disparar('click');
    assert.equal(multiCount.textContent, '2 seleccionados');
    clearAllBtn.disparar('click');
    assert.equal(multiCount.textContent, '0 seleccionados');

    elementos['[data-observador-tipo]'].value = 'negativa';
    elementos['[data-observador-tipo]'].disparar('change');
    assert.equal(elementos['[data-observador-count]'].textContent, '1 registro');
    assert.equal(notas[1].hidden, true);
});

test('initFollowupModals rellena la acción y abre el diálogo nativo', () => {
    const form = { action: '', querySelector: () => null };
    const subtitle = { textContent: '' };
    const modal = {
        id: 'modal-reabrir-caso',
        open: false,
        showModal() { this.open = true; },
        close() { this.open = false; },
        querySelector: s => (s === 'form' ? form : (s === '[data-modal-subtitle]' ? subtitle : null)),
    };
    const trigger = new Nodo({
        dataset: {
            segModal: 'modal-reabrir-caso',
            modalAction: '/fichas/1/alertas/9/reabrir',
            modalAprendiz: 'Camila Gómez',
            modalTitulo: 'Faltas',
        },
    });
    const closer = new Nodo({ dataset: { segClose: 'modal-reabrir-caso' } });
    const doc = {
        getElementById: id => (id === 'modal-reabrir-caso' ? modal : null),
        querySelector: () => null,
        querySelectorAll: s => (s === '[data-seg-modal]' ? [trigger] : (s === '[data-seg-close]' ? [closer] : [])),
    };
    initFollowupModals(doc, {});
    trigger.disparar('click');
    assert.equal(modal.open, true);
    assert.equal(form.action, '/fichas/1/alertas/9/reabrir');
    assert.equal(subtitle.textContent, 'Camila Gómez · Faltas');
    closer.disparar('click');
    assert.equal(modal.open, false);
});
