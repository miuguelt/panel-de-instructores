const test = require('node:test');
const assert = require('node:assert/strict');
const Motor = require('../app/static/js/programacion_tablero_motor.js');
const Render = require('../app/static/js/programacion_tablero_render.js');
const Paneles = require('../app/static/js/programacion_tablero_paneles.js');
const Gestos = require('../app/static/js/programacion_tablero_gestos.js');
const Tablero = require('../app/static/js/programacion_tablero.js');

class ClassListMock {
    constructor(inicial = '') {
        this.set = new Set(String(inicial).split(/\s+/).filter(Boolean));
    }
    add(...clases) { clases.forEach(c => this.set.add(c)); }
    remove(...clases) { clases.forEach(c => this.set.delete(c)); }
    toggle(clase, forzar) {
        const on = forzar !== undefined ? Boolean(forzar) : !this.set.has(clase);
        if (on) this.set.add(clase);
        else this.set.delete(clase);
        return on;
    }
    contains(clase) { return this.set.has(clase); }
}

function coincideSelector(el, sel) {
    if (!el || !sel) return false;
    return sel.split(',').some(parte => {
        const s = parte.trim();
        if (!s) return false;
        if (s.startsWith('#')) return el.id === s.slice(1);
        if (s.startsWith('.')) return el.classList && el.classList.contains(s.slice(1));
        const mAttrVal = s.match(/^\[([a-zA-Z0-9-]+)="([^"]*)"\]$/);
        if (mAttrVal) {
            const key = mAttrVal[1].replace(/^data-/, '').replace(/-([a-z])/g, (_, c) => c.toUpperCase());
            return el.dataset && String(el.dataset[key]) === mAttrVal[2];
        }
        const mAttr = s.match(/^\[([a-zA-Z0-9-]+)\]$/);
        if (mAttr) {
            const key = mAttr[1].replace(/^data-/, '').replace(/-([a-z])/g, (_, c) => c.toUpperCase());
            return Boolean(el.dataset && Object.prototype.hasOwnProperty.call(el.dataset, key));
        }
        return el.tagName === s.toUpperCase();
    });
}

class ElMock {
    constructor(tag, doc, props = {}) {
        this.tagName = String(tag || 'DIV').toUpperCase();
        this.ownerDocument = doc;
        this.children = [];
        this.parentNode = null;
        this.dataset = {};
        this.attrs = {};
        this.style = {};
        this.listeners = {};
        this._className = '';
        this.classList = new ClassListMock();
        this.hidden = false;
        this.checked = false;
        this.value = '';
        this.textContent = '';
        this.elements = [];
        Object.assign(this, props);
    }
    get className() { return this._className; }
    set className(v) {
        this._className = String(v || '');
        this.classList = new ClassListMock(this._className);
    }
    get firstChild() { return this.children[0] || null; }
    get childNodes() { return this.children; }
    appendChild(hijo) {
        hijo.parentNode = this;
        this.children.push(hijo);
        return hijo;
    }
    removeChild(hijo) {
        const idx = this.children.indexOf(hijo);
        if (idx >= 0) this.children.splice(idx, 1);
        return hijo;
    }
    setAttribute(k, v) { this.attrs[k] = String(v); }
    getAttribute(k) { return this.attrs[k] ?? null; }
    addEventListener(n, cb) { (this.listeners[n] ??= []).push(cb); }
    emitir(n, ev = {}) {
        const evento = {
            target: this,
            preventDefault() { this.defaultPrevented = true; },
            stopPropagation() { this.stopped = true; },
            ...ev,
        };
        for (const cb of this.listeners[n] || []) cb(evento);
        return evento;
    }
    closest(sel) {
        let cur = this;
        while (cur) {
            if (coincideSelector(cur, sel)) return cur;
            cur = cur.parentNode;
        }
        return null;
    }
    querySelectorAll(sel) {
        const out = [];
        const walk = node => {
            for (const c of node.children || []) {
                if (coincideSelector(c, sel)) out.push(c);
                walk(c);
            }
        };
        walk(this);
        return out;
    }
    querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
}

function crearTableroFixture(overrides = {}) {
    return Object.assign({
        periodo: {
            vista: 'mes', perspectiva: 'equipos', eje: 'instructores',
            fecha: '2026-11-18', desde: '2026-11-01', hasta: '2026-11-30',
            anterior: '2026-10-01', siguiente: '2026-12-01',
            titulo: 'Noviembre de 2026', hoy: '2026-11-10',
        },
        filtros: { equipo: null, programa: '', jornada: '' },
        jornadas: [
            { clave: 'manana', etiqueta: 'Mañana', letra: 'M' },
            { clave: 'tarde', etiqueta: 'Tarde', letra: 'T' },
            { clave: 'noche', etiqueta: 'Noche', letra: 'N' },
        ],
        jornadas_visibles: ['manana', 'tarde', 'noche'],
        dias_semana: [
            { bit: 0, letra: 'L', nombre: 'Lunes' },
            { bit: 1, letra: 'M', nombre: 'Martes' },
            { bit: 2, letra: 'X', nombre: 'Miércoles' },
        ],
        columnas: [
            { clave: 's1', etiqueta: 'S1', rango_texto: '2 al 7 nov', inicio_iso: '2026-11-02', fin_iso: '2026-11-07', laborable: true, dias: [{ fecha_iso: '2026-11-03', laborable: true, festivo: null }, { fecha_iso: '2026-11-04', laborable: true, festivo: null }] },
            { clave: 's2', etiqueta: 'S2', rango_texto: '9 al 14 nov', inicio_iso: '2026-11-09', fin_iso: '2026-11-14', laborable: true, dias: [{ fecha_iso: '2026-11-09', laborable: true, festivo: null }, { fecha_iso: '2026-11-10', laborable: true, festivo: null }] },
        ],
        semanas: [
            { clave: 's1', etiqueta: 'S1', rango_texto: '2 al 7 nov', inicio_iso: '2026-11-02', fin_iso: '2026-11-07', laborables: 4 },
            { clave: 's2', etiqueta: 'S2', rango_texto: '9 al 14 nov', inicio_iso: '2026-11-09', fin_iso: '2026-11-14', laborables: 5 },
        ],
        resumen: { porcentaje_ocupacion: 50, sin_programacion: 1, con_dias_libres: 1, fichas_sin_cobertura: 1 },
        alertas: [
            { tipo: 'instructor', prioridad: 0, titulo: 'Beto Agrícola', etiqueta_nivel: 'Sin prog.', detalle: 'Sin asignar', instructor_id: 2, ficha_id: null },
            { tipo: 'ficha', prioridad: 1, titulo: 'Ficha 2900001', etiqueta_nivel: 'Parcial', detalle: '1 sem.', instructor_id: null, ficha_id: 10 },
        ],
        resumen_programas_semanas: [
            { programa: 'ADSO', porcentaje: 80 },
            { programa: 'Agro', porcentaje: null },
        ],
        equipos: [
            {
                equipo_id: 1, nombre: 'Sistemas', porcentaje: 50,
                instructores: [
                    { id: 1, nombre: 'Ana Sistemas', externo: false, dias_programados: 5, dias_laborables: 10, porcentaje: 50, nivel: 'parcial' },
                    { id: 2, nombre: 'Beto Agrícola', externo: false, dias_programados: 5, dias_laborables: 10, porcentaje: 50, nivel: 'parcial' },
                    { id: 3, nombre: 'Eva Externa', externo: true, dias_programados: 0, dias_laborables: 10, porcentaje: null, nivel: 'sin_programacion' },
                ],
            },
        ],
        programas: [
            {
                programa: 'ADSO', codigo_programa: '228118',
                fichas: [
                    { id: 10, codigo: '2900001', equipo_nombre: 'Sistemas', cantidad_descubiertas: 1, cobertura_pct: 50 },
                ],
            },
        ],
        fichas_bandeja: [
            { id: 10, codigo: '2900001', nombre_programa: 'ADSO', equipo_id: 1, equipo_nombre: 'Sistemas', cantidad_descubiertas: 1, url_competencias: '/programacion/fichas/10/competencias?detalle=1' },
            { id: 20, codigo: '2900002', nombre_programa: 'Agro', equipo_id: 2, equipo_nombre: 'Agrícola', cantidad_descubiertas: 0, url_competencias: '/programacion/fichas/20/competencias?detalle=1' },
        ],
        instructores_selector: [
            { id: 1, nombre: 'Ana Sistemas', equipo_id: 1, equipo_nombre: 'Sistemas' },
            { id: 2, nombre: 'Beto Agrícola', equipo_id: 2, equipo_nombre: 'Agrícola' },
        ],
        asignaciones: [
            {
                id: 100, instructor_id: 1, instructor_nombre: 'Ana Sistemas',
                ficha_id: 10, ficha_codigo: '2900001', competencia: 'Software', etiqueta_competencia: 'Software',
                es_transversal: false, es_apoyo_transversal: false, permitir_traslape_ficha: false, cambio_pendiente: true,
                es_lv_completo: false, dias_etiqueta: 'L M', dias_lista: [0, 1], jornada: 'manana',
                fecha_inicio: '2026-11-03', fecha_fin: '2026-11-04', col_inicio: 0, col_fin: 0, col_span: 1,
                fechas_activas: ['2026-11-03', '2026-11-04'], puede_editar: true, observacion: 'Sala 1',
                semanas_cubiertas: [{ clave: 's1', etiqueta: 'S1', inicio_iso: '2026-11-03', fin_iso: '2026-11-04' }],
            },
            {
                id: 101, instructor_id: 2, instructor_nombre: 'Beto Agrícola',
                ficha_id: 20, ficha_codigo: '2900002', competencia: 'Ética', etiqueta_competencia: 'Ética',
                es_transversal: true, es_apoyo_transversal: true, permitir_traslape_ficha: true, cambio_pendiente: false,
                es_lv_completo: true, dias_etiqueta: 'L M X J V', dias_lista: [0, 1, 2, 3, 4], jornada: 'manana',
                fecha_inicio: '2026-11-09', fecha_fin: '2026-11-10', col_inicio: 1, col_fin: 1, col_span: 1,
                fechas_activas: ['2026-11-09', '2026-11-10'], puede_editar: true, observacion: '',
                semanas_cubiertas: [{ clave: 's2', etiqueta: 'S2', inicio_iso: '2026-11-09', fin_iso: '2026-11-10' }],
            },
        ],
    }, overrides);
}

function crearEntorno(tableroInicial, fetchImpl) {
    const ids = {};
    const doc = {
        readyState: 'complete',
        listeners: {},
        createElement(tag) { return new ElMock(tag, doc); },
        getElementById(id) { return ids[id] || null; },
        addEventListener(n, cb) { (doc.listeners[n] ??= []).push(cb); },
        emitir(n, ev = {}) { for (const cb of doc.listeners[n] || []) cb(ev); },
        querySelector(sel) { return root.closest(sel) || root.querySelector(sel); },
        querySelectorAll(sel) { return root.querySelectorAll(sel); },
    };
    const root = new ElMock('DIV', doc, {
        dataset: {
            prgWorkspace: '', csrf: 'tok', urlTablero: '/programacion/tablero',
            urlCrear: '/programacion/asignaciones', urlSoloLibres: '/programacion/asignaciones/solo-libres',
            urlIntercambiar: '/programacion/asignaciones/intercambiar', urlDeshacer: '/programacion/deshacer',
            urlExportar: '/programacion/exportar.xlsx',
        },
    });
    const registrar = (id, tag = 'DIV', props = {}) => {
        const el = new ElMock(tag, doc, { id, ...props });
        ids[id] = el;
        root.appendChild(el);
        return el;
    };
    registrar('prg-tablero-datos', 'SCRIPT', { textContent: JSON.stringify(tableroInicial) });
    registrar('prg-titulo-rango', 'H2');
    registrar('prg-alertas-conteo', 'SPAN');
    registrar('prg-alertas-lista', 'DIV');
    registrar('prg-resumen-programas', 'DIV');
    registrar('prg-panel-resumen', 'DIV', { hidden: true });
    registrar('prg-bandeja', 'ASIDE');
    registrar('prg-bandeja-fichas', 'DIV');
    registrar('prg-bandeja-competencias', 'DIV');
    registrar('prg-bandeja-buscar-ficha', 'INPUT');
    registrar('prg-bandeja-solo-descubiertas', 'INPUT', { type: 'checkbox' });
    registrar('prg-bandeja-buscar-comp', 'INPUT');
    registrar('prg-bandeja-nueva-comp', 'DIV');
    registrar('prg-nueva-comp-input', 'INPUT', { value: 'Nueva comp' });
    registrar('prg-pincel-activo', 'DIV');
    registrar('prg-tablero-contenido', 'DIV');
    registrar('prg-inspector', 'ASIDE');
    registrar('prg-toast', 'DIV');
    const backdrop = registrar('prg-resolucion-backdrop', 'DIV', { hidden: true });
    const dialog = new ElMock('DIV', doc, { id: 'prg-resolucion-dialog' });
    ids['prg-resolucion-dialog'] = dialog;
    const dTit = new ElMock('H2', doc, { id: 'prg-dialog-titulo' }); ids['prg-dialog-titulo'] = dTit;
    const dMsg = new ElMock('P', doc, { id: 'prg-dialog-mensaje' }); ids['prg-dialog-mensaje'] = dMsg;
    const dAcc = new ElMock('DIV', doc, { id: 'prg-dialog-acciones' }); ids['prg-dialog-acciones'] = dAcc;
    dialog.appendChild(dTit); dialog.appendChild(dMsg); dialog.appendChild(dAcc); backdrop.appendChild(dialog);
    registrar('prg-enlace-exportar', 'A');
    registrar('prg-solo-huecos', 'INPUT', { type: 'checkbox' });
    registrar('prg-live-equipo', 'SELECT');
    registrar('prg-live-programa', 'SELECT');
    registrar('prg-live-jornada', 'SELECT');
    registrar('prg-toggle-resumen', 'BUTTON');
    registrar('prg-abrir-bandeja', 'BUTTON');
    registrar('prg-cerrar-bandeja', 'BUTTON');
    registrar('prg-nueva-comp-usar', 'BUTTON');
    ['ocupacion', 'sin_programacion', 'con_dias_libres', 'fichas_sin_cobertura'].forEach(k => {
        const kp = new ElMock('STRONG', doc, { dataset: { prgKpi: k } });
        root.appendChild(kp);
    });
    ['instructores', 'fichas'].forEach(eje => root.appendChild(new ElMock('BUTTON', doc, { dataset: { prgEje: eje } })));
    ['mes', 'semana'].forEach(v => root.appendChild(new ElMock('BUTTON', doc, { dataset: { prgVista: v } })));
    ['anterior', 'hoy', 'siguiente'].forEach(n => root.appendChild(new ElMock('BUTTON', doc, { dataset: { prgNav: n } })));

    const formBackup = registrar('form-asignacion', 'FORM');
    formBackup.elements = { competencia: new ElMock('INPUT', doc) };
    const llamadas = [];
    const defaultFetch = fetchImpl || (async (url, opts) => {
        llamadas.push([url, opts]);
        if (url.includes('/competencias')) {
            return {
                ok: true,
                json: async () => [
                    { nombre: 'Software', tipo: 'tecnica', transversal: false, horas: 40, programada: false },
                    { nombre: 'Ética', tipo: 'transversal', transversal: true, horas: 24, programada: true },
                    { nombre: 'Inglés B1', tipo: 'ingles', transversal: true, horas: 60, programada: false },
                ],
            };
        }
        if (url.includes('/tablero')) {
            return { ok: true, status: 200, json: async () => tableroInicial };
        }
        return { ok: true, status: 200, json: async () => ({ ok: true, mensaje: 'Guardado', undo: { tipo: 'eliminar_ids', ids: [99] }, tablero: tableroInicial }) };
    });
    let fetchActual = defaultFetch;
    const win = {
        document: doc,
        history: { replaceState() {} },
        lucide: { createIcons() {} },
        Programacion: { prepararNuevo(_f, datos) { llamadas.push(['modal', datos]); } },
        abrirModal(id) { llamadas.push(['abrirModal', id]); },
        fetch(url, opts) { return fetchActual(url, opts); },
    };
    return { doc, root, ids, win, llamadas, defaultFetch, setFetch(fn) { fetchActual = fn; } };
}

test('motor puro: pistas, rangos, redimension, semana siguiente, filtros, exportar y semaforo', () => {
    const t = crearTableroFixture();
    const layout = Motor.calcularPistasCarril([
        { id: 1, col_inicio: 0, col_fin: 1, col_span: 2 },
        { id: 2, col_inicio: 0, col_fin: 0, col_span: 1 },
        { id: 3, col_inicio: 1, col_fin: 1, col_span: 1 },
    ]);
    assert.equal(layout.totalPistas, 2);

    const rMes = Motor.calcularRangoDesdeColumnas(t.columnas, 1, 0, false);
    assert.equal(rMes.fecha_inicio, '2026-11-02');
    assert.equal(Motor.calcularRangoDesdeColumnas([], 0, 0, false), null);
    const colsSem = [
        { fecha_iso: '2026-11-09', inicio_iso: '2026-11-09', fin_iso: '2026-11-09', laborable: true, festivo: null, dia_bit: 0 },
        { fecha_iso: '2026-11-10', inicio_iso: '2026-11-10', fin_iso: '2026-11-10', laborable: true, festivo: null, dia_bit: 1 },
    ];
    assert.deepEqual(Motor.calcularRangoDesdeColumnas(colsSem, 0, 1, true).dias_semana, [0, 1]);

    const rzDer = Motor.calcularRangoRedimension(t.asignaciones[0], 'der', 1, t.columnas, false);
    assert.equal(rzDer.fecha_fin, '2026-11-14');
    const rzIzq = Motor.calcularRangoRedimension(t.asignaciones[1], 'izq', 0, t.columnas, false);
    assert.equal(rzIzq.fecha_inicio, '2026-11-02');
    assert.equal(Motor.calcularRangoRedimension(null, 'izq', 0, t.columnas, false), null);

    assert.equal(Motor.calcularSemanaSiguiente(t.asignaciones[0], t.semanas).fecha_inicio, '2026-11-09');
    assert.equal(Motor.calcularSemanaSiguiente(t.asignaciones[1], []).fecha_inicio, '2026-11-16');
    assert.equal(Motor.calcularSemanaSiguiente(null, t.semanas), null);

    assert.equal(Motor.filtrarFichasBandeja(t.fichas_bandeja, 'adso', true).length, 1);
    assert.equal(Motor.filtrarCompetenciasBandeja([{ nombre: 'Ética', tipo: 'transversal' }], 'ética').length, 1);
    assert.equal(Motor.filtrarCompetenciasBandeja([{ nombre: 'Ética', tipo: 'transversal' }], '').length, 1);
    assert.match(Motor.construirUrlExportar('/programacion/exportar.xlsx', t), /vista=mes/);

    // Semáforo: festivo/sin días, verde, intercambio, cruce técnica, choque total, choque parcial, apoyo, choque ficha.
    assert.equal(Motor.evaluarDestinoDrop(t, {}, { fechas_habiles: [], fecha_inicio: '2026-11-01', fecha_fin: '2026-11-01' }).estado, 'rojo');
    assert.equal(Motor.evaluarDestinoDrop(t, { tipo: 'bandeja' }, { instructor_id: 1, ficha_id: 10, jornada: 'noche', fecha_inicio: '2026-11-03', fecha_fin: '2026-11-04', dias_semana: [1, 2] }).estado, 'verde');
    assert.equal(Motor.evaluarDestinoDrop(t, { tipo: 'barra', id: 100, instructor_id: 1 }, { instructor_id: 2, ficha_id: 10, jornada: 'manana', barraObjetivoId: 101, fecha_inicio: '2026-11-09', fecha_fin: '2026-11-10' }).accionSugerida, 'intercambiar');
    assert.equal(Motor.evaluarDestinoDrop(t, { tipo: 'bandeja' }, { instructor_id: 2, ficha_id: 10, competencia: 'Software', jornada: 'noche', fecha_inicio: '2026-11-03', fecha_fin: '2026-11-04' }).estado, 'rojo');
    assert.equal(Motor.evaluarDestinoDrop(t, { tipo: 'bandeja' }, { instructor_id: 1, ficha_id: 10, jornada: 'manana', fechas_habiles: ['2026-11-03'] }).accionSugerida, 'bloquear');
    assert.equal(Motor.evaluarDestinoDrop(t, { tipo: 'bandeja' }, { instructor_id: 1, ficha_id: 10, jornada: 'manana', fechas_habiles: ['2026-11-03', '2026-11-05'] }).accionSugerida, 'solo_libres');
    assert.equal(Motor.evaluarDestinoDrop(t, { tipo: 'bandeja' }, { instructor_id: 2, ficha_id: 10, competencia: '', jornada: 'noche', fechas_habiles: ['2026-11-05'] }).accionSugerida, 'confirmar_transversal');
    assert.equal(Motor.evaluarDestinoDrop(t, { tipo: 'bandeja' }, { instructor_id: 2, ficha_id: 10, competencia: 'Ética', es_transversal: true, jornada: 'manana', fechas_habiles: ['2026-11-03'] }).accionSugerida, 'permitir_traslape');
});

test('render, paneles, gestos y controlador interactivo cubren el 100% de funciones', async () => {
    const t = crearTableroFixture();
    t.ambientes_selector = [{ id: 1, etiqueta: 'A-101 - Sala 1' }];
    t.asignaciones[0].ambiente_id = 1;
    t.asignaciones.push({
        id: 102, instructor_id: 3, instructor_nombre: 'Eva Externa',
        ficha_id: 20, ficha_codigo: '2900002', competencia: 'Lectura', etiqueta_competencia: 'Lectura',
        es_transversal: true, es_apoyo_transversal: false, permitir_traslape_ficha: false, cambio_pendiente: false,
        es_lv_completo: true, dias_etiqueta: 'L M X J V', dias_lista: [0, 1, 2, 3, 4], jornada: 'tarde',
        fecha_inicio: '2026-11-03', fecha_fin: '2026-11-04', col_inicio: 0, col_fin: 0, col_span: 1,
        fechas_activas: ['2026-11-03', '2026-11-04'], puede_editar: false, observacion: '',
        semanas_cubiertas: [],
    });
    const tFichas = crearTableroFixture({
        periodo: Object.assign({}, t.periodo, { eje: 'fichas', perspectiva: 'programas', vista: 'semana' }),
    });
    const env = crearEntorno(t);
    const ctrl = Tablero.initTablero(env.doc, env.win);
    assert.ok(ctrl);
    const envArr = crearEntorno(t);
    assert.equal(Tablero.arrancar(envArr.win), true);
    envArr.doc.readyState = 'loading';
    assert.equal(Tablero.arrancar(envArr.win), false);

    // Toggle resumen y drawer móvil (delegados en root).
    env.root.emitir('click', { target: env.ids['prg-toggle-resumen'] });
    assert.equal(env.ids['prg-panel-resumen'].hidden, false);
    env.root.emitir('click', { target: env.ids['prg-abrir-bandeja'] });
    assert.equal(env.ids['prg-bandeja'].classList.contains('is-open'), true);
    env.root.emitir('click', { target: env.ids['prg-cerrar-bandeja'] });
    assert.equal(env.ids['prg-bandeja'].classList.contains('is-open'), false);

    // Eje fichas, vista semana, clic en slot vacío abre modal prellenado con competencia.
    env.setFetch(async (url, opts) => {
        env.llamadas.push([url, opts]);
        if (url.includes('/tablero')) return { ok: true, status: 200, json: async () => tFichas };
        return env.defaultFetch(url, opts);
    });
    await ctrl.cargarTablero({ perspectiva: 'programas', vista: 'semana' });
    const slotFicha = env.ids['prg-tablero-contenido'].querySelector('[data-prg-slot]');
    assert.ok(slotFicha);
    ctrl.state.pincelActivo = { tipo: 'bandeja', ficha_id: 10, ficha_codigo: '2900001', competencia: 'Algoritmos', es_transversal: false };
    env.root.emitir('click', { target: slotFicha });
    assert.ok(env.llamadas.some(c => c[0] === 'abrirModal' && c[1] === 'modal-asignacion'));
    assert.equal(env.ids['form-asignacion'].elements.competencia.value, 'Algoritmos');
    ctrl.state.pincelActivo = null;

    // Restaurar eje instructores para gestos de arrastre, pintado e intercambio.
    env.setFetch(env.defaultFetch);
    await ctrl.cargarTablero({ perspectiva: 'equipos', vista: 'mes' });
    env.ids['prg-live-jornada'].value = 'tarde';
    env.ids['prg-live-jornada'].emitir('change');
    env.ids['prg-solo-huecos'].checked = true;
    env.ids['prg-solo-huecos'].emitir('change');
    env.ids['prg-solo-huecos'].checked = false;
    env.ids['prg-solo-huecos'].emitir('change');
    env.ids['prg-bandeja-buscar-ficha'].emitir('input');
    env.ids['prg-bandeja-solo-descubiertas'].checked = true;
    env.ids['prg-bandeja-solo-descubiertas'].emitir('change');

    // Bandeja 2 pasos, pincel activo, nueva competencia, alertas y navegación.
    env.ids['prg-bandeja-solo-descubiertas'].checked = false;
    await ctrl.seleccionarFichaBandeja('10');
    await ctrl.seleccionarFichaBandeja('10');
    env.ids['prg-bandeja-buscar-comp'].emitir('input');
    const compCard = env.ids['prg-bandeja-competencias'].querySelector('[data-prg-comp-card]');
    env.root.emitir('click', { target: compCard });
    env.root.emitir('click', { target: env.ids['prg-nueva-comp-usar'] });
    const alertaBtn = env.ids['prg-alertas-lista'].querySelector('[data-prg-alerta-tipo]');
    env.root.emitir('click', { target: alertaBtn });
    const alertaFicha = env.ids['prg-alertas-lista'].querySelectorAll('[data-prg-alerta-tipo]')[1];
    if (alertaFicha) env.root.emitir('click', { target: alertaFicha });
    env.root.emitir('click', { target: env.root.querySelector('[data-prg-nav="siguiente"]') });
    env.root.emitir('click', { target: env.root.querySelector('[data-prg-eje="fichas"]') });
    env.root.emitir('click', { target: env.root.querySelector('[data-prg-vista="mes"]') });

    // Gestos drag/drop (incl. barra no editable, intercambio entre barras), resize via elementsFromPoint y pintado.
    const slots = env.ids['prg-tablero-contenido'].querySelectorAll('[data-prg-slot]');
    const slotLibre = slots[0];
    const slotMismoCarril = slots.find(s => s.dataset.instructorId === slotLibre.dataset.instructorId && s.dataset.jornada === slotLibre.dataset.jornada && s.dataset.col !== slotLibre.dataset.col) || slotLibre;
    const barras = env.ids['prg-tablero-contenido'].querySelectorAll('[data-prg-barra]');
    const barra = barras.find(b => b.dataset.id === '100');
    const barraOtra = barras.find(b => b.dataset.id === '101');
    const barraBloq = barras.find(b => b.dataset.id === '102');
    assert.ok(barra && barraOtra && barraBloq);
    const handle = env.ids['prg-tablero-contenido'].querySelector('[data-prg-resize="der"]');
    env.root.emitir('dragstart', { target: compCard, dataTransfer: { setData() {} } });
    env.root.emitir('dragover', { target: slotLibre });
    env.root.emitir('drop', { target: slotLibre });
    env.root.emitir('dragstart', { target: barraBloq, dataTransfer: { setData() {} } });
    env.root.emitir('dragstart', { target: barra, dataTransfer: { setData() {} } });
    env.root.emitir('dragover', { target: slotLibre });
    env.root.emitir('drop', { target: barraOtra });
    const btnSwap = env.ids['prg-dialog-acciones'].querySelector('[data-prg-dialog-opcion="1"]');
    assert.ok(btnSwap);
    env.root.emitir('click', { target: btnSwap });
    await new Promise(resolve => setImmediate(resolve));
    assert.ok(env.llamadas.some(c => String(c[0]).includes('/intercambiar')));

    env.root.emitir('dragstart', { target: barra, dataTransfer: { setData() {} } });
    env.root.emitir('dragend', {});
    env.doc.elementsFromPoint = () => [slotMismoCarril];
    env.root.emitir('pointerdown', { target: handle, button: 0 });
    env.root.emitir('pointermove', { target: env.root, clientX: 10, clientY: 10 });
    env.doc.emitir('pointerup', {});
    env.root.emitir('pointerdown', { target: slotLibre, button: 0 });
    env.root.emitir('pointermove', { target: slotMismoCarril });
    env.doc.emitir('pointerup', {});
    Gestos.limpiarClasesSemaforo(env.doc);

    // Inspector: abrir, guardar (serializarInspector), duplicar, liberar, eliminar, modo mover y cerrar.
    const bodyBtn = env.ids['prg-tablero-contenido'].querySelector('[data-prg-abrir-inspector]');
    env.root.emitir('click', { target: bodyBtn });
    const insForm = env.ids['prg-inspector'].querySelector('#prg-inspector-form');
    insForm.elements = [
        new ElMock('INPUT', env.doc, { name: 'dias_semana', type: 'checkbox', value: '0', checked: true }),
        new ElMock('INPUT', env.doc, { name: 'permitir_traslape_ficha', type: 'checkbox', checked: true }),
        new ElMock('INPUT', env.doc, { name: 'competencia', value: 'Software' }),
    ];
    env.root.emitir('submit', { target: insForm });
    const btnDup = env.ids['prg-inspector'].querySelector('[data-prg-duplicar-siguiente]');
    if (btnDup) env.root.emitir('click', { target: btnDup });
    const btnLib = env.ids['prg-inspector'].querySelector('[data-prg-liberar-semana]');
    if (btnLib) env.root.emitir('click', { target: btnLib });
    const btnDel = env.ids['prg-inspector'].querySelector('[data-prg-eliminar-inline]');
    if (btnDel) env.root.emitir('click', { target: btnDel });
    const btnMov = env.ids['prg-inspector'].querySelector('[data-prg-iniciar-mover]');
    if (btnMov) env.root.emitir('click', { target: btnMov });
    env.root.emitir('click', { target: slotLibre });
    const btnLim = env.ids['prg-pincel-activo'].querySelector('[data-prg-limpiar-pincel]');
    if (btnLim) env.root.emitir('click', { target: btnLim });
    const btnCerrarIns = env.ids['prg-inspector'].querySelector('[data-prg-cerrar-inspector]');
    if (btnCerrarIns) env.root.emitir('click', { target: btnCerrarIns });

    // Toast + deshacer real + cierre + aviso sin destino.
    await new Promise(resolve => setImmediate(resolve));
    Paneles.renderizarToast(env.ids['prg-toast'], { mensaje: 'Listo', tipo: 'success', undo: { tipo: 'eliminar_ids', ids: [1] } });
    ctrl.state.ultimoUndo = { tipo: 'eliminar_ids', ids: [1] };
    env.root.emitir('click', { target: env.ids['prg-toast'].querySelector('[data-prg-deshacer]') });
    await new Promise(resolve => setImmediate(resolve));
    assert.ok(env.llamadas.some(c => String(c[0]).includes('/deshacer')));
    env.root.emitir('click', { target: env.ids['prg-toast'].querySelector('[data-prg-cerrar-toast]') });
    Paneles.renderizarToast(env.ids['prg-toast'], null);
    Paneles.renderizarDialogoResolucion(env.ids['prg-resolucion-backdrop'], env.ids['prg-resolucion-dialog'], {
        titulo: 'T', mensaje: 'M', botones: [{ etiqueta: 'Ok', clase: 'btn-primary', accion() {} }],
    });
    env.root.emitir('click', { target: env.ids['prg-dialog-acciones'].querySelector('[data-prg-dialog-opcion]') });
    Paneles.renderizarDialogoResolucion(env.ids['prg-resolucion-backdrop'], env.ids['prg-resolucion-dialog'], null);

    // Slot sin instructor ni ficha en confirmarYSoltar, clic en slot libre sin pincel, y destino rojo (cruce equipo técnica).
    ctrl.state.modoMover = null;
    ctrl.state.pincelActivo = null;
    env.root.emitir('click', { target: slotLibre });
    ctrl.state.pincelActivo = { tipo: 'bandeja', ficha_id: 0, competencia: '' };
    env.root.emitir('click', { target: slotLibre });
    ctrl.state.pincelActivo = { tipo: 'bandeja', ficha_id: 10, ficha_codigo: '2900001', competencia: 'Software', es_transversal: false };
    const slotBloq = slots.find(s => s.dataset.instructorId === '2' && s.dataset.jornada === 'noche');
    if (slotBloq) env.root.emitir('click', { target: slotBloq });
    ctrl.state.pincelActivo = null;

    // Sin fetch no falla al pedir competencias (cubre fallback sin fetch y catch).
    const envSinFetch = crearEntorno(t);
    delete envSinFetch.win.fetch;
    const ctrlSinFetch = Tablero.initTablero(envSinFetch.doc, envSinFetch.win);
    assert.deepEqual(await ctrlSinFetch.seleccionarFichaBandeja('10'), []);

    // Rutas de error y rechazo de fetch en postInline / cargarCompetencias.
    env.setFetch(async () => ({ ok: false, status: 409, json: async () => ({ ok: false, error: 'Conflicto real' }) }));
    if (btnDel) env.root.emitir('click', { target: btnDel });
    await new Promise(resolve => setImmediate(resolve));
    assert.match(env.ids['prg-toast'].children[0].textContent, /Conflicto real/);
    await ctrl.seleccionarFichaBandeja('20');
    env.setFetch(async () => { throw new Error('red caída'); });
    if (btnDel) env.root.emitir('click', { target: btnDel });
    await new Promise(resolve => setImmediate(resolve));
    assert.match(env.ids['prg-toast'].children[0].textContent, /conexión/);

    // Casos vacíos en render.
    const sinFilas = crearTableroFixture({ alertas: [], resumen_programas_semanas: [], equipos: [], programas: [], fichas_bandeja: [] });
    Render.renderizarResumenYAlertas({ doc: env.doc, kpis: {}, alertasLista: env.ids['prg-alertas-lista'], resumenProgramas: env.ids['prg-resumen-programas'] }, sinFilas);
    Render.renderizarBandejaFichas(env.ids['prg-bandeja-fichas'], [], null, '', false);
    Render.renderizarBandejaCompetencias(env.ids['prg-bandeja-competencias'], null, [], null, false, '');
    Render.renderizarBandejaCompetencias(env.ids['prg-bandeja-competencias'], t.fichas_bandeja[0], [], null, true, '');
    Render.renderizarTablero(env.ids['prg-tablero-contenido'], sinFilas, {});
    Render.renderizarPincelActivo(env.ids['prg-pincel-activo'], null, null);
    Render.renderizarPincelActivo(env.ids['prg-pincel-activo'], null, t.asignaciones[0]);
    Paneles.renderizarInspector(env.ids['prg-inspector'], null, sinFilas);
    assert.equal(env.ids['prg-pincel-activo'].hidden, false);
    assert.ok(env.llamadas.length >= 1);
});

test('renderiza KPIs de horas, sustento normativo desplegable y exceso_horas en filas de instructores', () => {
    const t = crearTableroFixture({
        resumen: {
            porcentaje_ocupacion: 80,
            sin_programacion: 0,
            con_dias_libres: 0,
            fichas_sin_cobertura: 0,
            pasados_de_horas: 1,
            bajos_de_horas: 1,
        },
        alertas: [
            {
                tipo: 'instructor',
                prioridad: 0,
                titulo: 'Paula Planta',
                etiqueta_nivel: 'Pasado de horas',
                detalle: 'Tiene 35 h frente al tope de 32 h semanales.',
                norma_corta: 'Res. SENA 0642/2004',
                explicacion_riesgo: 'Supera la dedicación directa máxima semanal.',
                nota_vigencia: 'Semana normal L–V.',
                sustento_normativo: [
                    {
                        titulo: 'Resolución SENA 0642 de 2004',
                        cita: 'Dedicación de 32 horas semanales en formación directa.',
                        url_oficial: 'https://normograma.sena.edu.co/',
                        etiqueta_enlace: 'Ver resolución',
                    },
                ],
                instructor_id: 1,
                ficha_id: null,
            },
        ],
        equipos: [
            {
                equipo_id: 1,
                nombre: 'Sistemas',
                porcentaje: 80,
                instructores: [
                    {
                        id: 1,
                        nombre: 'Paula Planta',
                        externo: false,
                        dias_programados: 5,
                        dias_laborables: 5,
                        porcentaje: 100,
                        nivel: 'exceso_horas',
                        etiqueta_nivel: 'Pasado de horas',
                        tipo_vinculacion: 'planta',
                        vinculacion_etiqueta: 'Funcionario de planta',
                        horas_programadas_texto: '35 h',
                        horas_referencia_texto: '32 h',
                    },
                ],
            },
        ],
    });
    const env = crearEntorno(t);
    const pillPasados = new ElMock('DIV', env.doc, { className: 'prg-kpi-pill' });
    const kpiPasados = new ElMock('STRONG', env.doc);
    pillPasados.appendChild(kpiPasados);
    const pillBajos = new ElMock('DIV', env.doc, { className: 'prg-kpi-pill' });
    const kpiBajos = new ElMock('STRONG', env.doc);
    pillBajos.appendChild(kpiBajos);

    Render.renderizarResumenYAlertas({
        doc: env.doc,
        kpis: { pasados_de_horas: kpiPasados, bajos_de_horas: kpiBajos },
        alertasConteo: env.ids['prg-alertas-conteo'],
        alertasLista: env.ids['prg-alertas-lista'],
        resumenProgramas: env.ids['prg-resumen-programas'],
    }, t);

    assert.equal(kpiPasados.textContent, '1');
    assert.equal(kpiBajos.textContent, '1');
    assert.equal(pillPasados.classList.contains('is-danger'), true);
    assert.equal(pillBajos.classList.contains('is-warning'), true);
    const detalles = env.ids['prg-alertas-lista'].querySelector('details');
    assert.ok(detalles);
    assert.equal(detalles.querySelector('summary').textContent, 'Ver sustento normativo');
    const enlace = detalles.querySelector('a');
    assert.equal(enlace.href, 'https://normograma.sena.edu.co/');
    assert.equal(enlace.target, '_blank');
    assert.equal(enlace.rel, 'noopener noreferrer');

    Render.renderizarTablero(env.ids['prg-tablero-contenido'], t, { soloHuecos: true });
    const sub = env.ids['prg-tablero-contenido'].querySelector('.prg-gantt-fila-sub');
    assert.equal(sub.textContent, 'Funcionario de planta · 35 h / 32 h');
    const badge = env.ids['prg-tablero-contenido'].querySelector('.badge-danger');
    assert.ok(badge);
    assert.equal(badge.textContent, 'Pasado de horas');
});

test('mover una barra conserva ambiente_id, compartir ambiente y horas_sesion en el POST inline', async () => {
    const t = crearTableroFixture();
    t.asignaciones[0].ambiente_id = 7;
    t.asignaciones[0].permitir_compartir_ambiente = true;
    t.asignaciones[0].motivo_ambiente_compartido = 'Actividad conjunta';
    t.asignaciones[0].horas_sesion = 4;
    const env = crearEntorno(t);
    const ctrl = Tablero.initTablero(env.doc, env.win);
    const slotDestino = env.ids['prg-tablero-contenido']
        .querySelectorAll('[data-prg-slot]')
        .find(s => s.dataset.instructorId === '1' && s.dataset.jornada === 'noche');
    assert.ok(slotDestino);
    ctrl.state.modoMover = Object.assign({ tipo: 'barra' }, t.asignaciones[0]);
    env.root.emitir('click', { target: slotDestino });
    await new Promise(resolve => setImmediate(resolve));
    const llamada = env.llamadas.find(c => String(c[0]).includes('/programacion/asignaciones/100'));
    assert.ok(llamada);
    const body = JSON.parse(llamada[1].body);
    assert.equal(body.ambiente_id, '7');
    assert.equal(body.permitir_compartir_ambiente, '1');
    assert.equal(body.motivo_ambiente_compartido, 'Actividad conjunta');
    assert.equal(body.horas_sesion, '4');
});



