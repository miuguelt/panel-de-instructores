const test = require('node:test');
const assert = require('node:assert/strict');

const {
    normalizarTexto,
    filtrarTarjetasEntregas,
    initEntregasAgrupacion,
    registrarEntregasAgrupacion,
} = require('../app/static/js/entregas_agrupacion.js');

function crearElemento(atributos = {}) {
    const clases = new Set();
    const listeners = {};
    const attrMap = { ...atributos };
    return {
        dataset: {},
        hidden: false,
        open: attrMap['data-abierto-inicial'] === 'true',
        checked: false,
        value: '',
        classList: {
            toggle(nombre, estado) {
                if (estado) clases.add(nombre);
                else clases.delete(nombre);
            },
            contains(nombre) {
                return clases.has(nombre);
            },
        },
        getAttribute(nombre) {
            return Object.prototype.hasOwnProperty.call(attrMap, nombre) ? attrMap[nombre] : null;
        },
        setAttribute(nombre, valor) {
            attrMap[nombre] = String(valor);
        },
        addEventListener(tipo, fn) {
            if (!listeners[tipo]) listeners[tipo] = [];
            listeners[tipo].push(fn);
        },
        dispatchEvent(evento) {
            const lista = listeners[evento.type] || [];
            lista.forEach((fn) => fn(evento));
        },
    };
}

test('normalizarTexto elimina tildes y espacios extremos', () => {
    assert.equal(normalizarTexto('  Martín ÁlvaRez '), 'martin alvarez');
    assert.equal(normalizarTexto(''), '');
});

test('filtrarTarjetasEntregas cubre los 4 estados: válido, sin coincidencias, vacío y reinicio', () => {
    const base = [
        { grupo: 'por_evaluar', texto: 'zulema zapata 2001' },
        { grupo: 'sin_entregar', texto: 'andrea acosta 2002' },
        { grupo: 'evaluados', texto: 'carlos becerra 2003' },
    ];

    // 1. Entrada válida por filtro y texto
    const valido = filtrarTarjetasEntregas({
        filtro: 'por_evaluar',
        consulta: 'Zuléma',
        items: base.map((x) => ({ ...x })),
    });
    assert.equal(valido.totalVisibles, 1);
    assert.equal(valido.hayFiltroActivo, true);
    assert.deepEqual(valido.conteoPorGrupo, { por_evaluar: 1 });

    // 2. Entrada sin coincidencias
    const sinCoincidencias = filtrarTarjetasEntregas({
        filtro: 'evaluados',
        consulta: 'no-existe',
        items: base.map((x) => ({ ...x })),
    });
    assert.equal(sinCoincidencias.totalVisibles, 0);
    assert.equal(sinCoincidencias.hayFiltroActivo, true);

    // 3. Entrada vacía
    const vacio = filtrarTarjetasEntregas({
        filtro: 'todos',
        consulta: '   ',
        items: base.map((x) => ({ ...x })),
    });
    assert.equal(vacio.totalVisibles, 3);
    assert.equal(vacio.hayFiltroActivo, false);

    // 4. Reinicio tras filtro activo
    const reinicio = filtrarTarjetasEntregas({
        filtro: 'todos',
        consulta: '',
        items: base.map((x) => ({ ...x })),
    });
    assert.equal(reinicio.totalVisibles, 3);
    assert.equal(reinicio.hayFiltroActivo, false);
});

test('initEntregasAgrupacion controla chips, búsqueda, reinicio y selección por grupo', () => {
    const chipTodos = crearElemento({ 'data-entregas-chip': 'todos' });
    chipTodos.classList.toggle('is-active', true);
    const chipPorEvaluar = crearElemento({ 'data-entregas-chip': 'por_evaluar' });
    const busqueda = crearElemento();
    const botonReset = crearElemento();
    const botonResetVacio = crearElemento();
    const estadoVacio = crearElemento();

    const card1 = crearElemento({
        'data-grupo-estado': 'por_evaluar',
        'data-aprendiz-texto': 'zulema zapata 2001',
    });
    const card2 = crearElemento({
        'data-grupo-estado': 'evaluados',
        'data-aprendiz-texto': 'carlos becerra 2003',
    });

    const check1 = crearElemento();
    let cambiosCheck1 = 0;
    check1.addEventListener('change', () => {
        cambiosCheck1 += 1;
    });

    const checkAprobado = crearElemento();
    const botonMarcarAprobados = crearElemento({
        'data-clase-grupo-accion': 'marcar',
        'data-clase-grupo-clave': 'por_evaluar',
    });
    const botonSeleccionarPorEvaluar = crearElemento({ 'data-seleccionar-grupo': 'por_evaluar' });
    const grupoPorEvaluar = crearElemento({
        'data-entregas-grupo': 'por_evaluar',
        'data-abierto-inicial': 'true',
    });
    grupoPorEvaluar.querySelectorAll = (sel) => {
        if (sel === '[data-entrega-checkbox]') return [check1];
        if (sel === '[data-aprobado]') return [checkAprobado];
        return [];
    };

    const grupoEvaluados = crearElemento({
        'data-entregas-grupo': 'evaluados',
        'data-abierto-inicial': 'false',
    });
    grupoEvaluados.querySelectorAll = () => [];

    const toolbar = {
        dataset: {},
        querySelector(sel) {
            if (sel === '[data-entregas-busqueda]') return busqueda;
            if (sel === '[data-entregas-reset]') return botonReset;
            return null;
        },
        querySelectorAll(sel) {
            if (sel === '[data-entregas-chip]') return [chipTodos, chipPorEvaluar];
            return [];
        },
    };

    const gruposLista = {
        querySelector(sel) {
            if (sel === '[data-entregas-grupo="por_evaluar"]') return grupoPorEvaluar;
            if (sel === '[data-entregas-grupo="evaluados"]') return grupoEvaluados;
            return null;
        },
        querySelectorAll(sel) {
            if (sel === '[data-entregas-grupo]') return [grupoPorEvaluar, grupoEvaluados];
            if (sel === '[data-entrega-item]') return [card1, card2];
            if (sel === '[data-seleccionar-grupo]') return [botonSeleccionarPorEvaluar];
            if (sel === '[data-clase-grupo-accion]') return [botonMarcarAprobados];
            return [];
        },
    };

    const fakeDoc = {
        querySelector(sel) {
            if (sel === '[data-entregas-toolbar]') return toolbar;
            if (sel === '[data-entregas-grupos-lista]') return gruposLista;
            if (sel === '[data-entregas-vacio]') return estadoVacio;
            if (sel === '[data-entregas-reset-vacio]') return botonResetVacio;
            return null;
        },
    };

    global.Event = class FakeEvent {
        constructor(type) {
            this.type = type;
        }
    };

    initEntregasAgrupacion(fakeDoc);

    // Estado inicial: evaluados cerrado, ambos grupos visibles
    assert.equal(grupoEvaluados.open, false);
    assert.equal(estadoVacio.hidden, true);
    assert.equal(botonReset.hidden, true);

    // Filtrar por "por_evaluar"
    chipPorEvaluar.dispatchEvent({ type: 'click' });
    assert.equal(card1.hidden, false);
    assert.equal(card2.hidden, true);
    assert.equal(grupoEvaluados.hidden, true);
    assert.equal(botonReset.hidden, false);

    // Búsqueda sin resultados -> muestra estado vacío
    busqueda.value = 'inexistente';
    busqueda.dispatchEvent({ type: 'input' });
    assert.equal(estadoVacio.hidden, false);

    // Reinicio desde estado vacío
    botonResetVacio.dispatchEvent({ type: 'click' });
    assert.equal(busqueda.value, '');
    assert.equal(card1.hidden, false);
    assert.equal(card2.hidden, false);
    assert.equal(grupoEvaluados.open, false);
    assert.equal(estadoVacio.hidden, true);

    // Seleccionar grupo marca la casilla y notifica cambio
    botonSeleccionarPorEvaluar.dispatchEvent({
        type: 'click',
        preventDefault() {},
        stopPropagation() {},
    });
    assert.equal(check1.checked, true);
    assert.equal(cambiosCheck1, 1);

    // Marcar aprobados de la clase en bloque
    botonMarcarAprobados.dispatchEvent({
        type: 'click',
        preventDefault() {},
        stopPropagation() {},
    });
    assert.equal(checkAprobado.checked, true);

    const docLoading = crearElemento();
    docLoading.readyState = 'loading';
    docLoading.querySelector = () => null;
    registrarEntregasAgrupacion(docLoading);
    docLoading.dispatchEvent({ type: 'DOMContentLoaded' });
});
