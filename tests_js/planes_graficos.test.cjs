/**
 * Pruebas Tier 4 para gráficos de planes, semáforo de debido proceso y filtros globales.
 */
const assert = require('node:assert/strict');
const test = require('node:test');
const {
    initPlanesGraficos,
    aplicarDiagnosticoEnDom,
    initPlanesDiagnostico,
    initPlanesAbiertosFilters,
    initPlanesModulo,
    registrarPlanesGraficos,
} = require('../app/static/js/planes_graficos.js');

class Nodo {
    constructor(attrs = {}) {
        this.dataset = { ...(attrs.dataset || {}) };
        this.value = attrs.value ?? '';
        this.textContent = attrs.textContent ?? '';
        this.hidden = Boolean(attrs.hidden);
        this.required = Boolean(attrs.required);
        this.children = attrs.children ?? [];
        this.listeners = {};
        this.className = '';
        this._classes = new Set();
        this.classList = {
            add: (...c) => c.forEach(x => this._classes.add(x)),
            remove: (...c) => c.forEach(x => this._classes.delete(x)),
            has: c => this._classes.has(c),
        };
    }
    set innerHTML(v) { if (v === '') this.children = []; }
    appendChild(child) { this.children.push(child); return child; }
    addEventListener(tipo, fn) { (this.listeners[tipo] ??= []).push(fn); }
    disparar(tipo) { (this.listeners[tipo] ?? []).forEach(fn => fn({ target: this })); }
    dispatchEvent(evt) { this.disparar(evt.type); }
    querySelectorAll() { return this.children; }
}

test('initPlanesGraficos crea dona y barras respetando prefers-reduced-motion y destruye previos', () => {
    const previa = { destruida: false, destroy() { this.destruida = true; } };
    const canvasEstados = new Nodo();
    canvasEstados._chartInstance = previa;
    const canvasDp = new Nodo();
    const dataEl = new Nodo({
        textContent: JSON.stringify({
            disponible: true,
            estados: { etiquetas: ['Por revisar', 'Cumplido'], valores: [2, 3], tonos: ['info', 'success'] },
            debido_proceso: { etiquetas: ['Trazabilidad', 'Acuse'], valores: [100, 50] },
        }),
    });
    const statusSelect = new Nodo();
    const triggerBtn = new Nodo({ dataset: { planesFilterTrigger: 'por_revisar' } });
    const listEl = new Nodo({ children: [] });
    const byId = {
        'planes-charts-data': dataEl,
        'chart-planes-estados': canvasEstados,
        'chart-planes-debido-proceso': canvasDp,
    };
    const qsMap = {
        '[data-planes-status]': statusSelect,
        '[data-planes-list]': listEl,
    };
    const doc = {
        documentElement: {},
        getElementById: id => byId[id] ?? null,
        querySelector: s => qsMap[s] ?? null,
        querySelectorAll: s => (s === '[data-planes-filter-trigger]' ? [triggerBtn] : []),
    };
    const creadas = [];
    function FakeChart(canvas, config) {
        creadas.push({ canvas, config });
        return { config };
    }
    const win = {
        getComputedStyle: () => ({ getPropertyValue: () => '#15803d' }),
        Chart: FakeChart,
        Event: class { constructor(t) { this.type = t; } },
        matchMedia: () => ({ matches: true }),
    };

    const instancias = initPlanesGraficos(doc, win);
    assert.equal(instancias.length, 2);
    assert.equal(previa.destruida, true);
    assert.equal(creadas[0].config.type, 'doughnut');
    assert.equal(creadas[0].config.options.animation, false);
    assert.equal(creadas[1].config.type, 'bar');

    let cambioDisparado = false;
    statusSelect.addEventListener('change', () => { cambioDisparado = true; });
    triggerBtn.disparar('click');
    assert.equal(statusSelect.value, 'por_revisar');
    assert.equal(cambioDisparado, true);
});

test('aplicarDiagnosticoEnDom exige motivo cuando faltan llamados previos', () => {
    const panel = new Nodo({ hidden: true });
    const resumen = new Nodo();
    const badge = new Nodo();
    const checks = new Nodo();
    const excBox = new Nodo({ hidden: true });
    const excInput = new Nodo({ required: false });
    const map = {
        '[data-dp-panel]': panel,
        '[data-dp-resumen]': resumen,
        '[data-dp-badge]': badge,
        '[data-dp-checks]': checks,
        '[data-dp-excepcion-box]': excBox,
        '[data-dp-excepcion-input]': excInput,
    };
    const doc = {
        querySelector: s => map[s] ?? null,
        createElement: () => new Nodo(),
    };

    aplicarDiagnosticoEnDom(doc, {
        semaforo: 'requiere_motivo',
        resumen: 'Faltan llamados previos.',
        llamados_count: 1,
        llamados_requeridos: 2,
        planes_en_alcance: 0,
        tope_planes: 2,
        descargos_registrados: 1,
        planes_abiertos_simultaneos: 0,
        requiere_motivo_excepcion: true,
    });
    assert.equal(panel.hidden, false);
    assert.equal(panel.classList.has('is-warning'), true);
    assert.equal(excBox.hidden, false);
    assert.equal(excInput.required, true);
    assert.equal(checks.children.length, 3);
});

test('initPlanesAbiertosFilters filtra por ficha, subestado y tipo', () => {
    const cards = [
        new Nodo({ dataset: { planSearch: 'ana 290001', planFicha: '10', planSubestado: 'por_revisar', planTipo: 'academico' } }),
        new Nodo({ dataset: { planSearch: 'luis 290002', planFicha: '20', planSubestado: 'vencido_sin_remitir', planTipo: 'disciplinario' } }),
    ];
    const map = {
        '[data-planes-abiertos-list]': new Nodo({ children: cards }),
        '[data-planes-abiertos-search]': new Nodo(),
        '[data-planes-abiertos-ficha]': new Nodo(),
        '[data-planes-abiertos-status]': new Nodo(),
        '[data-planes-abiertos-tipo]': new Nodo(),
        '[data-planes-abiertos-count]': new Nodo(),
        '[data-planes-abiertos-empty]': new Nodo(),
    };
    const doc = { querySelector: s => map[s] ?? null };
    initPlanesAbiertosFilters(doc, { FiltroVista: { normalizar: v => String(v || '').toLowerCase() } });
    assert.equal(map['[data-planes-abiertos-count]'].textContent, '2 planes abiertos');

    map['[data-planes-abiertos-tipo]'].value = 'disciplinario';
    map['[data-planes-abiertos-tipo]'].disparar('change');
    assert.equal(map['[data-planes-abiertos-count]'].textContent, '1 plan abierto');
    assert.equal(cards[0].hidden, true);
    assert.equal(cards[1].hidden, false);
});

test('initPlanesDiagnostico consulta al servidor, sincroniza modalidad y cubre completo y tope', async () => {
    const aprendizSel = new Nodo({ value: '7' });
    const tipoSel = new Nodo({ value: 'disciplinario' });
    const faseSel = new Nodo({ value: 'analisis' });
    const modalidadSel = new Nodo({ value: 'evidencia_digital' });
    const panel = new Nodo({ hidden: true });
    const badge = new Nodo();
    const resumen = new Nodo();
    const checks = new Nodo();
    const excBox = new Nodo({ hidden: true });
    const excInput = new Nodo();
    const form = new Nodo({ dataset: { diagnosticoUrl: '/diagnostico' } });
    form.querySelector = (sel) => ({
        '[name="aprendiz_id"]': aprendizSel,
        '[name="tipo"]': tipoSel,
        '[name="fase"]': faseSel,
        '[name="modalidad_cierre"]': modalidadSel,
    }[sel] ?? null);
    const map = {
        '[data-plan-create-form]': form,
        '[data-dp-panel]': panel,
        '[data-dp-badge]': badge,
        '[data-dp-resumen]': resumen,
        '[data-dp-checks]': checks,
        '[data-dp-excepcion-box]': excBox,
        '[data-dp-excepcion-input]': excInput,
    };
    const doc = {
        querySelector: s => map[s] ?? null,
        querySelectorAll: () => [],
        getElementById: () => null,
        createElement: () => new Nodo(),
        body: new Nodo(),
        addEventListener: (t, fn) => doc.body.addEventListener(t, fn),
    };
    const respuesta = {
        semaforo: 'completo',
        resumen: 'OK',
        llamados_count: 2,
        llamados_requeridos: 2,
        planes_en_alcance: 0,
        tope_planes: 2,
        planes_abiertos_simultaneos: 1,
        requiere_motivo_excepcion: false,
    };
    const win = {
        URLSearchParams,
        fetch: async () => ({ ok: true, json: async () => respuesta }),
    };

    initPlanesDiagnostico(doc, win);
    tipoSel.disparar('change');
    await new Promise(r => setTimeout(r, 0));
    assert.equal(modalidadSel.value, 'presencial');
    assert.equal(badge.textContent, 'Listo (Art. 46)');
    assert.equal(checks.children.length, 4);

    respuesta.semaforo = 'tope_alcanzado';
    faseSel.disparar('change');
    await new Promise(r => setTimeout(r, 0));
    assert.equal(badge.textContent, 'Tope reglamentario alcanzado');

    modalidadSel.disparar('change');
    assert.equal(modalidadSel.dataset.userEdited, 'true');

    aprendizSel.value = '';
    aprendizSel.disparar('change');
    assert.equal(panel.hidden, true);

    aprendizSel.value = '8';
    win.fetch = async () => { throw new Error('sin red'); };
    aprendizSel.disparar('change');
    await new Promise(r => setTimeout(r, 0));

    initPlanesModulo(doc, win);
    const iniciar = registrarPlanesGraficos(doc, win);
    iniciar();
});
