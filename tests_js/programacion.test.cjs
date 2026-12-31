const test = require('node:test');
const assert = require('node:assert/strict');
const S = require('../app/static/js/programacion_seleccion.js');
const P = require('../app/static/js/programacion.js');

class ClassListMock {
    constructor() { this.set = new Set(); }
    add(...clases) { clases.forEach(c => this.set.add(c)); }
    remove(...clases) { clases.forEach(c => this.set.delete(c)); }
    toggle(clase, forzar) {
        const activo = forzar !== undefined ? Boolean(forzar) : !this.set.has(clase);
        if (activo) this.set.add(clase);
        else this.set.delete(clase);
        return activo;
    }
    contains(clase) { return this.set.has(clase); }
}

class Nodo {
    constructor(datos = {}) {
        this.classList = new ClassListMock();
        this.attrs = {};
        Object.assign(this, {
            hidden: false,
            disabled: false,
            value: '',
            checked: false,
            required: false,
            textContent: '',
            dataset: {},
            listeners: {},
        }, datos);
    }
    addEventListener(nombre, callback) { (this.listeners[nombre] ??= []).push(callback); }
    emitir(nombre, evento = {}) {
        const ev = { preventDefault() { this.defaultPrevented = true; }, defaultPrevented: false, ...evento };
        for (const callback of this.listeners[nombre] ?? []) callback(ev);
        return ev;
    }
    setAttribute(nombre, valor) { this.attrs[nombre] = String(valor); }
    getAttribute(nombre) { return this.attrs[nombre] ?? null; }
}

function grupo(nombre, valores, marcados = []) {
    return valores.map(value => new Nodo({ name: nombre, value, checked: marcados.includes(value) }));
}

function crearSelect(nombre, opcionesBase = []) {
    const opciones = [new Nodo({ value: '', textContent: 'Elige' }), ...opcionesBase.map(o => new Nodo(o))];
    const select = new Nodo({ tagName: 'SELECT', name: nombre, options: opciones });
    return select;
}

function entorno({ conContenedor = true, conEliminar = true, completo = false } = {}) {
    const documento = {
        ids: {},
        listeners: {},
        celdas: [],
        getElementById(id) { return this.ids[id] ?? null; },
        createElement() { return new Nodo(); },
        addEventListener(nombre, callback) { (this.listeners[nombre] ??= []).push(callback); },
        querySelectorAll(selector) {
            if (selector === '[data-prg-seleccion-celda]') return this.celdas;
            return [];
        },
    };
    const datalist = new Nodo({ innerHTML: 'x', hijos: [], ownerDocument: documento });
    datalist.appendChild = hijo => datalist.hijos.push(hijo);
    const eliminar = new Nodo({ action: '' });
    documento.ids['prg-competencias'] = datalist;
    if (conEliminar) documento.ids['form-eliminar-asignacion'] = eliminar;

    const soloSemanas = [new Nodo(), new Nodo()];
    const etiqueta = new Nodo({ textContent: 'Desde' });
    const quitar = new Nodo({ hidden: true });
    const panelTramo = new Nodo({ hidden: true });
    const apoyoContenedor = new Nodo({ hidden: true });
    const alertaInline = new Nodo({ hidden: true, textContent: '' });
    const alertaHoras = new Nodo({ hidden: true, textContent: '' });
    const resumenDisp = new Nodo({ textContent: '' });
    const botonGuardar = new Nodo({ type: 'submit', disabled: false });
    const chipsSemana = [
        new Nodo({ dataset: { prgSemana: '', inicio: '2026-11-02', fin: '2026-11-07', dias: '0,1,2,3,4' } }),
        new Nodo({ dataset: { prgSemana: '', inicio: '2026-11-16', fin: '2026-11-21', dias: '0,1,2,3,4' } }),
    ];
    const contenedor = new Nodo({
        dataset: {
            urlCrear: '/programacion/asignaciones',
            urlCompetencias: '/programacion/fichas/0/competencias',
            urlDisponibilidad: '/programacion/disponibilidad',
            horasJornada: JSON.stringify({ manana: 6, tarde: 6, noche: 4 }),
        },
    });

    const elements = {
        csrf_token: new Nodo({ value: 'tok-123' }),
        vista: new Nodo({ value: 'mes' }),
        perspectiva: new Nodo({ value: 'equipos' }),
        fecha: new Nodo({ value: '2026-11-16' }),
        equipo: new Nodo({ value: '' }),
        programa: new Nodo({ value: '' }),
        jornada_filtro: new Nodo({ value: '' }),
        instructor_id: completo
            ? crearSelect('instructor_id', [
                { value: '1', textContent: 'Ana Sistemas · Sistemas' },
                { value: '2', textContent: 'Beto Agrícola · Agrícola' },
            ])
            : new Nodo({ tagName: 'SELECT' }),
        ficha_id: completo
            ? crearSelect('ficha_id', [
                { value: '10', textContent: '2900001 · ADSO · Sistemas' },
                { value: '20', textContent: '2900002 · Agropecuaria · Agrícola' },
            ])
            : new Nodo({ tagName: 'SELECT' }),
        competencia: new Nodo({ tagName: 'INPUT' }),
        fecha_inicio: new Nodo({ tagName: 'INPUT' }),
        fecha_fin: new Nodo({ tagName: 'INPUT' }),
        horas_sesion: new Nodo({ tagName: 'INPUT', placeholder: '' }),
        observacion: new Nodo({ tagName: 'INPUT' }),
        es_apoyo_transversal: new Nodo({ tagName: 'INPUT', type: 'checkbox', checked: false }),
        modo: grupo('modo', ['dia', 'semanas'], ['semanas']),
        dias_semana: grupo('dias_semana', ['0', '1', '2', '3', '4', '5'], ['0', '1', '2', '3', '4']),
        jornada: grupo('jornada', ['manana', 'tarde', 'noche'], ['manana']),
    };

    const filtroFicha = new Nodo({ value: '' });
    const tramoDesde = new Nodo({ value: '' });
    const tramoHasta = new Nodo({ value: '' });
    const reempInstructor = crearSelect('nuevo_instructor_id', [
        { value: '1', textContent: 'Ana Sistemas · Sistemas' },
        { value: '2', textContent: 'Beto Agrícola · Agrícola' },
    ]);
    const reempDesde = new Nodo({ value: '' });
    const reempHasta = new Nodo({ value: '' });
    const reempApoyo = new Nodo({ checked: false });

    if (completo) {
        documento.ids['prg-alerta-disponibilidad'] = alertaInline;
        documento.ids['prg-alerta-horas'] = alertaHoras;
        documento.ids['prg-disponibilidad-resumen'] = resumenDisp;
        documento.ids['prg-ficha-filtro'] = filtroFicha;
        documento.ids['prg-tramo-desde'] = tramoDesde;
        documento.ids['prg-tramo-hasta'] = tramoHasta;
        documento.ids['prg-reemplazo-instructor'] = reempInstructor;
        documento.ids['prg-reemplazo-desde'] = reempDesde;
        documento.ids['prg-reemplazo-hasta'] = reempHasta;
        documento.ids['prg-reemplazo-apoyo'] = reempApoyo;
    }

    const form = new Nodo({
        action: '/inicial',
        elements,
        ownerDocument: documento,
        reset() {
            this.resets = (this.resets || 0) + 1;
            for (const nombre of ['instructor_id', 'ficha_id', 'competencia', 'fecha_inicio', 'fecha_fin', 'horas_sesion', 'observacion']) {
                elements[nombre].value = '';
            }
            elements.es_apoyo_transversal.checked = false;
            elements.modo[0].checked = false;
            elements.modo[1].checked = true;
            filtroFicha.value = '';
        },
        querySelectorAll(selector) {
            if (selector === '[data-prg-solo-semanas]') return soloSemanas;
            if (completo && selector === '[data-prg-solo-editar]') return [quitar, panelTramo];
            if (completo && selector === '[data-prg-semana]') return chipsSemana;
            return [];
        },
        querySelector(selector) {
            const mapa = {
                '[data-prg-etiqueta-inicio]': etiqueta,
                '[data-prg-solo-editar]': quitar,
                '[data-url-crear]': conContenedor ? contenedor : null,
                '[data-url-competencias]': conContenedor ? contenedor : null,
                '[data-url-disponibilidad]': conContenedor && completo ? contenedor : null,
                '[data-horas-jornada]': conContenedor ? contenedor : null,
                '[data-prg-apoyo-transversal]': completo ? apoyoContenedor : null,
                '[data-prg-guardar], button[type="submit"]': completo ? botonGuardar : null,
            };
            return mapa[selector] ?? null;
        },
    });
    documento.ids['form-asignacion'] = form;
    return {
        documento, form, elements, soloSemanas, etiqueta, quitar, panelTramo,
        eliminar, datalist, apoyoContenedor, alertaInline, alertaHoras, resumenDisp, botonGuardar,
        chipsSemana, filtroFicha, tramoDesde, tramoHasta, reempInstructor, reempDesde,
        reempHasta, reempApoyo,
    };
}

const marcados = lista => lista.filter(o => o.checked).map(o => o.value);

// --- Pruebas puras de programacion_seleccion.js ---

test('normalizarRangoFechas ordena fechas y maneja entradas parciales o inválidas', () => {
    assert.deepEqual(S.normalizarRangoFechas('2026-11-20', '2026-11-16'), { inicio: '2026-11-16', fin: '2026-11-20' });
    assert.deepEqual(S.normalizarRangoFechas('2026-11-18', ''), { inicio: '2026-11-18', fin: '2026-11-18' });
    assert.deepEqual(S.normalizarRangoFechas('', '2026-11-19'), { inicio: '2026-11-19', fin: '2026-11-19' });
    assert.deepEqual(S.normalizarRangoFechas('2026-02-30', 'invalida'), { inicio: '', fin: '' });
});

test('calcularSemanasMes agrupa un mes en semanas consecutivas S1..S5', () => {
    // Noviembre 2026 inicia en domingo (1) -> S1 arranca lunes 2 al sábado 7; termina lunes 30 (S5).
    const nov = S.calcularSemanasMes(2026, 11);
    assert.equal(nov.length, 5);
    assert.equal(nov[0].clave, 'S1');
    assert.equal(nov[0].inicio_iso, '2026-11-02');
    assert.equal(nov[0].fin_iso, '2026-11-07');
    assert.equal(nov[4].clave, 'S5');
    assert.equal(nov[4].inicio_iso, '2026-11-30');
    assert.equal(nov[4].fin_iso, '2026-11-30');
    assert.deepEqual(S.calcularSemanasMes(2026, 13), []);
});

test('normalizarSeleccionCeldas y celdaEnRangoSeleccionado solo permiten rango del mismo instructor', () => {
    const sel = S.normalizarSeleccionCeldas(
        { instructor: '3', fecha: '2026-11-20' },
        { instructor: '3', fecha: '2026-11-17' },
    );
    assert.deepEqual(sel, { instructor: '3', inicio: '2026-11-17', fin: '2026-11-20', mismoInstructor: true });
    assert.equal(S.celdaEnRangoSeleccionado('3', '2026-11-18', sel), true);
    assert.equal(S.celdaEnRangoSeleccionado('3', '2026-11-21', sel), false);
    assert.equal(S.celdaEnRangoSeleccionado('4', '2026-11-18', sel), false);

    const cruzada = S.normalizarSeleccionCeldas(
        { instructor: '3', fecha: '2026-11-17' },
        { instructor: '4', fecha: '2026-11-20' },
    );
    assert.deepEqual(cruzada, { instructor: '3', inicio: '2026-11-17', fin: '2026-11-17', mismoInstructor: false });
    assert.equal(S.normalizarSeleccionCeldas(null, null), null);
});

test('diasSeleccionadosEnRango deduce días L-S para tramos cortos y L-V para varias semanas', () => {
    assert.deepEqual(S.diasSeleccionadosEnRango('2026-11-17', '2026-11-19'), ['1', '2', '3']);
    assert.deepEqual(S.diasSeleccionadosEnRango('2026-11-16', '2026-11-21'), ['0', '1', '2', '3', '4', '5']);
    assert.deepEqual(S.diasSeleccionadosEnRango('2026-11-02', '2026-11-20'), ['0', '1', '2', '3', '4']);
});

test('evaluarDisponibilidadInstructor detecta choques, bloqueos técnicos y confirmación transversal', () => {
    const payload = {
        valido: true,
        instructores: {
            '1': {
                estado: 'bloqueado',
                choques: [{ fecha_texto: '18/11/2026', ficha_codigo: '2900001', jornada_etiqueta: 'Mañana' }],
                jornadas_libres: ['tarde', 'noche'],
            },
            '2': {
                estado: 'disponible',
                cruce_equipo: true,
                requiere_apoyo_transversal: true,
                bloqueo_equipo_tecnica: false,
                jornadas_libres: ['manana', 'tarde', 'noche'],
            },
            '3': {
                estado: 'disponible',
                cruce_equipo: true,
                bloqueo_equipo_tecnica: true,
            },
            '4': {
                estado: 'disponible',
                cruce_equipo: false,
            },
        },
    };

    const choque = S.evaluarDisponibilidadInstructor(payload, '1');
    assert.equal(choque.bloquearGuardar, true);
    assert.equal(choque.nivelAlerta, 'danger');
    assert.match(choque.mensaje, /18\/11\/2026/);
    assert.match(choque.mensaje, /Tarde, Noche/);

    const sinConfirmar = S.evaluarDisponibilidadInstructor(payload, '2', { esApoyoTransversal: false });
    assert.equal(sinConfirmar.bloquearGuardar, true);
    assert.equal(sinConfirmar.requiereApoyoTransversal, true);
    assert.equal(sinConfirmar.nivelAlerta, 'warning');

    const confirmado = S.evaluarDisponibilidadInstructor(payload, '2', { esApoyoTransversal: true });
    assert.equal(confirmado.bloquearGuardar, false);
    assert.equal(confirmado.nivelAlerta, 'info');

    const bloqueadoTecnica = S.evaluarDisponibilidadInstructor(payload, '3');
    assert.equal(bloqueadoTecnica.bloquearGuardar, true);
    assert.equal(bloqueadoTecnica.bloqueoEquipoTecnica, true);

    const libre = S.evaluarDisponibilidadInstructor(payload, '4');
    assert.equal(libre.bloquearGuardar, false);
    assert.equal(libre.nivelAlerta, null);

    assert.deepEqual(S.resumirDisponibilidad(payload), { disponibles: 2, bloqueados: 2, total: 4 });
});

test('etiquetaOpcionInstructor formatea y deshabilita instructores bloqueados', () => {
    const ocupado = S.etiquetaOpcionInstructor('Ana Sistemas · Sistemas', {
        estado: 'bloqueado',
        choques: [{ ficha_codigo: '2900001' }],
        jornadas_libres: ['tarde'],
    });
    assert.equal(ocupado.disabled, true);
    assert.match(ocupado.texto, /Ocupado · Ficha 2900001 · Libre: Tarde/);

    const disponible = S.etiquetaOpcionInstructor('Ana Sistemas · Sistemas', { estado: 'disponible' });
    assert.equal(disponible.disabled, false);
    assert.equal(disponible.texto, 'Ana Sistemas · Sistemas');
});

// --- Pruebas de compatibilidad y lógica de programacion.js ---

test('diasDesdeMascara convierte la máscara en días y tolera valores vacíos', () => {
    assert.deepEqual(P.diasDesdeMascara(0b100101), ['0', '2', '5']);
    assert.deepEqual(P.diasDesdeMascara('3'), ['0', '1']);
    assert.deepEqual(P.diasDesdeMascara(undefined), []);
});

test('aplicarModo oculta días y fecha final en «Un día» y los muestra en «Varias semanas»', () => {
    const { form, elements, soloSemanas, etiqueta } = entorno();
    assert.equal(P.aplicarModo(form), true);
    assert.equal(elements.fecha_fin.required, true);
    assert.equal(etiqueta.textContent, 'Desde');
    elements.modo[0].checked = true; elements.modo[1].checked = false;
    assert.equal(P.aplicarModo(form), false);
    assert.ok(soloSemanas.every(b => b.hidden));
    assert.equal(elements.fecha_fin.required, false);
    assert.equal(etiqueta.textContent, 'Fecha');
});

test('aplicarModo sin opciones de modo usa «Varias semanas»', () => {
    const { form, elements } = entorno();
    delete elements.modo;
    delete elements.fecha_fin;
    form.querySelector = () => null;
    assert.equal(P.aplicarModo(form), true);
});

test('prepararNuevo desde una celda: instructor y día preseleccionados, modo «Un día»', () => {
    const { form, elements, quitar } = entorno();
    elements.competencia.value = 'resto anterior';
    P.prepararNuevo(form, { instructor: '7', inicio: '2026-11-18' });
    assert.equal(form.action, '/programacion/asignaciones');
    assert.equal(elements.instructor_id.value, '7');
    assert.equal(elements.fecha_inicio.value, '2026-11-18');
    assert.equal(elements.fecha_fin.value, '2026-11-18');
    assert.equal(elements.competencia.value, '');
    assert.deepEqual(marcados(elements.modo), ['dia']);
    assert.equal(quitar.hidden, true);
});

test('prepararNuevo con rango multi-día o semana preselecciona «Varias semanas», ficha y jornada', () => {
    const { form, elements } = entorno({ completo: true });
    P.prepararNuevo(form, {
        ficha: '20', inicio: '2026-11-16', fin: '2026-11-20', dias: '0,1,2,3,4', jornada: 'tarde',
    });
    assert.equal(elements.ficha_id.value, '20');
    assert.equal(elements.fecha_inicio.value, '2026-11-16');
    assert.equal(elements.fecha_fin.value, '2026-11-20');
    assert.deepEqual(marcados(elements.modo), ['semanas']);
    assert.deepEqual(marcados(elements.jornada), ['tarde']);
});

test('prepararNuevo sin datos (botón principal) deja el formulario vacío en «Varias semanas»', () => {
    const { form, elements } = entorno({ conContenedor: false });
    P.prepararNuevo(form);
    assert.equal(form.action, '/inicial');
    assert.equal(elements.instructor_id.value, '');
    assert.deepEqual(marcados(elements.modo), ['semanas']);
});

test('prepararEdicion rellena todos los campos y habilita acciones de edición y tramo', () => {
    const { form, elements, quitar, panelTramo, eliminar, tramoDesde, tramoHasta } = entorno({ completo: true });
    P.prepararEdicion(form, {
        id: '4', url: '/programacion/asignaciones/4', urlEliminar: '/programacion/asignaciones/4/eliminar',
        urlLiberar: '/programacion/asignaciones/4/liberar-tramo',
        urlReemplazar: '/programacion/asignaciones/4/reemplazar',
        instructor: '2', ficha: '10', competencia: 'Ética', apoyoTransversal: '1',
        inicio: '2026-11-16', fin: '2026-11-28', dias: '34', jornada: 'noche', observacion: 'Ambiente 2',
    });
    assert.equal(form.action, '/programacion/asignaciones/4');
    assert.equal(form.dataset.asignacionId, '4');
    assert.equal(elements.ficha_id.value, '10');
    assert.equal(elements.observacion.value, 'Ambiente 2');
    assert.equal(elements.es_apoyo_transversal.checked, true);
    assert.deepEqual(marcados(elements.modo), ['semanas']);
    assert.deepEqual(marcados(elements.dias_semana), ['1', '5']);
    assert.deepEqual(marcados(elements.jornada), ['noche']);
    assert.equal(quitar.hidden, false);
    assert.equal(panelTramo.hidden, false);
    assert.equal(eliminar.action, '/programacion/asignaciones/4/eliminar');
    assert.equal(tramoDesde.value, '2026-11-16');
    assert.equal(tramoHasta.value, '2026-11-28');
});

test('prepararEdicion de un solo día sin nota ni formulario de eliminación', () => {
    const { form, elements } = entorno({ conEliminar: false });
    P.prepararEdicion(form, { url: '/a/1', instructor: '1', ficha: '1', competencia: '', inicio: '2026-11-18', fin: '2026-11-18', dias: '4', jornada: 'tarde' });
    assert.deepEqual(marcados(elements.modo), ['dia']);
    assert.equal(elements.competencia.value, '');
    assert.equal(elements.observacion.value, '');
});

test('llenarCompetencias reemplaza las opciones del datalist', () => {
    const { datalist } = entorno();
    P.llenarCompetencias(datalist, ['Ética', 'Inglés']);
    assert.equal(datalist.innerHTML, '');
    assert.deepEqual(datalist.hijos.map(h => h.value), ['Ética', 'Inglés']);
    P.llenarCompetencias(datalist, null);
    assert.equal(datalist.hijos.length, 2);
});

test('llenarCompetencias marca las transversales que admiten instructores de otros equipos', () => {
    const { datalist } = entorno();
    P.llenarCompetencias(datalist, [
        { nombre: 'Desarrollar software', tipo: 'tecnica', transversal: false },
        { nombre: 'Ética', tipo: 'transversal', transversal: true },
    ]);
    assert.deepEqual(datalist.hijos.map(h => h.value), ['Desarrollar software', 'Ética']);
    assert.equal(datalist.hijos[0].label, undefined);
    assert.equal(datalist.hijos[1].label, 'Transversal: se puede programar a otros equipos');
});

test('cargarCompetencias consulta la ficha elegida y maneja errores sin inventar datos', async () => {
    const { form, elements, datalist } = entorno();
    const pedidas = [];
    elements.ficha_id.value = '12';
    const lista = await P.cargarCompetencias(form, url => { pedidas.push(url); return Promise.resolve({ ok: true, json: () => ['Ética'] }); });
    assert.deepEqual(pedidas, ['/programacion/fichas/12/competencias']);
    assert.deepEqual(lista, ['Ética']);
    assert.deepEqual(await P.cargarCompetencias(form, () => Promise.resolve({ ok: false })), []);
    assert.deepEqual(await P.cargarCompetencias(form, () => Promise.reject(new Error('red'))), []);
    elements.ficha_id.value = '';
    datalist.hijos = [];
    assert.deepEqual(await P.cargarCompetencias(form, () => assert.fail('no debe consultar')), []);
    const sinDatalist = entorno();
    sinDatalist.documento.ids['prg-competencias'] = null;
    assert.deepEqual(await P.cargarCompetencias(sinDatalist.form, () => assert.fail('no debe consultar')), []);
});

test('flujo en vivo de disponibilidad: bloqueo inmediato, alerta inline, apoyo transversal y 4 estados del formulario', async () => {
    const {
        documento, form, elements, alertaInline, resumenDisp, apoyoContenedor,
        botonGuardar, chipsSemana, filtroFicha,
    } = entorno({ completo: true });
    const cuadros = [];
    const navegaciones = [];
    let siguienteRespuestaPost = null;

    const payloadDisponibilidad = {
        valido: true,
        instructores: {
            '1': {
                estado: 'bloqueado',
                choques: [{ fecha_texto: '18/11/2026', ficha_codigo: '2900001', jornada_etiqueta: 'Mañana' }],
                jornadas_libres: ['tarde'],
            },
            '2': {
                estado: 'disponible',
                cruce_equipo: true,
                requiere_apoyo_transversal: true,
                jornadas_libres: ['manana', 'tarde', 'noche'],
            },
        },
    };

    const ventana = {
        abrirModal: () => {},
        requestAnimationFrame: cb => cuadros.push(cb),
        location: { assign: url => navegaciones.push(url) },
        fetch: (url, opts) => {
            if (url.startsWith('/programacion/disponibilidad')) {
                return Promise.resolve({ ok: true, json: () => payloadDisponibilidad });
            }
            if (url.includes('/competencias')) {
                return Promise.resolve({ ok: true, json: () => [] });
            }
            if (opts && opts.method === 'POST') {
                return Promise.resolve(siguienteRespuestaPost);
            }
            return Promise.resolve({ ok: false });
        },
    };

    P.initProgramacion(documento, ventana);

    // 1. Selección rápida de semana S2
    documento.listeners.click[0]({ target: { closest: s => (s === '[data-prg-semana]' ? chipsSemana[1] : null) } });
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(elements.fecha_inicio.value, '2026-11-16');
    assert.equal(elements.fecha_fin.value, '2026-11-21');
    assert.match(resumenDisp.textContent, /1 disponible\(s\) · 1 ocupado\(s\)/);
    assert.equal(elements.instructor_id.options[1].disabled, true);
    assert.match(elements.instructor_id.options[1].textContent, /Ocupado · Ficha 2900001/);

    // 2. Estado INVÁLIDO (choque): al elegir instructor ocupado, alerta inline y botón Guardar bloqueado
    elements.instructor_id.value = '1';
    elements.instructor_id.emitir('change');
    assert.equal(alertaInline.hidden, false);
    assert.match(alertaInline.textContent, /18\/11\/2026/);
    assert.equal(botonGuardar.disabled, true);
    const evBloqueado = form.emitir('submit');
    assert.equal(evBloqueado.defaultPrevented, true);
    assert.equal(navegaciones.length, 0);

    // 3. Cruce entre equipos sin competencia: muestra checkbox y habilita al confirmar apoyo transversal
    elements.instructor_id.value = '2';
    elements.ficha_id.value = '10';
    elements.instructor_id.emitir('change');
    assert.equal(apoyoContenedor.hidden, false);
    assert.equal(botonGuardar.disabled, true);

    elements.es_apoyo_transversal.checked = true;
    elements.es_apoyo_transversal.emitir('change');
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(botonGuardar.disabled, false);

    // Filtro de fichas oculta las que no coinciden y deja la elegida
    filtroFicha.value = 'agro';
    filtroFicha.emitir('input');
    assert.equal(elements.ficha_id.options[2].hidden, false);

    // 4. Envío resiliente ante 409 conserva los datos del formulario
    elements.observacion.value = 'Ambiente 301';
    siguienteRespuestaPost = {
        ok: false,
        status: 409,
        headers: { get: () => 'application/json' },
        json: () => Promise.resolve({ ok: false, error: 'Choque concurrente detectado.' }),
    };
    form.emitir('submit');
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(alertaInline.hidden, false);
    assert.equal(alertaInline.textContent, 'Choque concurrente detectado.');
    assert.equal(elements.observacion.value, 'Ambiente 301');
    assert.equal(botonGuardar.disabled, false);

    // 5. Estado VÁLIDO: envío exitoso redirige al destino confirmado
    siguienteRespuestaPost = {
        ok: true,
        status: 200,
        headers: { get: () => 'application/json' },
        json: () => Promise.resolve({ ok: true, redirect: '/programacion/?vista=mes' }),
    };
    form.emitir('submit');
    await new Promise(resolve => setImmediate(resolve));
    assert.deepEqual(navegaciones, ['/programacion/?vista=mes']);

    // 6. Estado VACÍO + REINICIO: reset limpia alertas, opciones bloqueadas, filtro y vuelve a «Varias semanas»
    form.reset();
    form.emitir('reset');
    assert.equal(cuadros.length, 1);
    cuadros[0]();
    assert.equal(alertaInline.hidden, true);
    assert.equal(apoyoContenedor.hidden, true);
    assert.equal(botonGuardar.disabled, false);
    assert.equal(elements.instructor_id.options[1].disabled, false);
    assert.equal(elements.instructor_id.options[1].textContent, 'Ana Sistemas · Sistemas');
});

test('selección visual por arrastre en el calendario marca celdas y abre el modal con el rango', () => {
    const { documento, form, elements } = entorno({ completo: true });
    const celdas = [
        new Nodo({ dataset: { instructor: '2', fecha: '2026-11-16' } }),
        new Nodo({ dataset: { instructor: '2', fecha: '2026-11-17' } }),
        new Nodo({ dataset: { instructor: '2', fecha: '2026-11-18' } }),
    ];
    documento.celdas = celdas;
    const abiertos = [];
    P.initProgramacion(documento, {
        abrirModal: id => abiertos.push(id),
        requestAnimationFrame: () => {},
    });

    documento.listeners.mousedown[0]({ button: 0, target: { closest: s => (s === '[data-prg-seleccion-celda]' ? celdas[0] : null) } });
    assert.equal(celdas[0].classList.contains('prg-celda--seleccionada'), true);

    documento.listeners.mouseover[0]({ target: { closest: s => (s === '[data-prg-seleccion-celda]' ? celdas[2] : null) } });
    assert.equal(celdas[1].classList.contains('prg-celda--seleccionada'), true);
    assert.equal(celdas[2].classList.contains('prg-celda--seleccionada'), true);

    documento.listeners.mouseup[0]({ target: { closest: s => (s === '[data-prg-seleccion-celda]' ? celdas[2] : null) } });
    assert.equal(celdas[0].classList.contains('prg-celda--seleccionada'), false);
    assert.equal(elements.instructor_id.value, '2');
    assert.equal(elements.fecha_inicio.value, '2026-11-16');
    assert.equal(elements.fecha_fin.value, '2026-11-18');
    assert.deepEqual(marcados(elements.modo), ['semanas']);
    assert.deepEqual(marcados(elements.dias_semana), ['0', '1', '2']);
    assert.deepEqual(abiertos, ['modal-asignacion']);
});

test('acciones de tramo: liberar tramo y reemplazar instructor validan y gestionan errores 409', async () => {
    const { documento, form, alertaInline, reempInstructor, tramoDesde, tramoHasta } = entorno({ completo: true });
    const peticiones = [];
    const navegaciones = [];
    const ventana = {
        abrirModal: () => {},
        location: { assign: url => navegaciones.push(url) },
        fetch: (url, opts) => {
            peticiones.push({ url, body: opts.body.toString() });
            if (url.endsWith('/liberar-tramo')) {
                return Promise.resolve({
                    ok: true, status: 200, headers: { get: () => 'application/json' },
                    json: () => Promise.resolve({ ok: true, redirect: '/programacion/?liberado=1' }),
                });
            }
            return Promise.resolve({
                ok: false, status: 409, headers: { get: () => 'application/json' },
                json: () => Promise.resolve({ ok: false, error: 'El reemplazo tiene choque.' }),
            });
        },
    };
    P.prepararEdicion(form, {
        id: '9', url: '/programacion/asignaciones/9',
        urlEliminar: '/programacion/asignaciones/9/eliminar',
        urlLiberar: '/programacion/asignaciones/9/liberar-tramo',
        urlReemplazar: '/programacion/asignaciones/9/reemplazar',
        instructor: '1', ficha: '10', competencia: '', inicio: '2026-11-16', fin: '2026-11-27',
        dias: '31', jornada: 'manana',
    });

    form.elements.jornada_filtro.value = 'tarde';
    tramoDesde.value = '2026-11-23';
    tramoHasta.value = '2026-11-27';
    await P.ejecutarAccionTramo(form, 'liberar', ventana.fetch, ventana);
    assert.deepEqual(navegaciones, ['/programacion/?liberado=1']);
    assert.match(peticiones[0].body, /fecha_desde=2026-11-23/);
    assert.match(peticiones[0].body, /jornada_filtro=tarde/);

    // Sin nuevo instructor muestra aviso sin llamar fetch
    reempInstructor.value = '';
    await P.ejecutarAccionTramo(form, 'reemplazar', ventana.fetch, ventana);
    assert.equal(alertaInline.hidden, false);
    assert.match(alertaInline.textContent, /instructor de reemplazo/i);

    reempInstructor.value = '2';
    await P.ejecutarAccionTramo(form, 'reemplazar', ventana.fetch, ventana);
    assert.equal(alertaInline.textContent, 'El reemplazo tiene choque.');
});

test('initProgramacion abre el formulario desde celdas y asignaciones, y reacciona a cambios y reinicio', async () => {
    const { documento, form, elements } = entorno();
    const campoMotivo = new Nodo({ value: '' });
    const eliminarMotivo = new Nodo({ value: '' });
    elements.motivo = campoMotivo;
    documento.ids['prg-eliminar-motivo'] = eliminarMotivo;
    const abiertos = [];
    const cuadros = [];
    const ventana = {
        abrirModal: id => abiertos.push(id),
        fetch: () => Promise.resolve({ ok: true, json: () => [] }),
        requestAnimationFrame: callback => cuadros.push(callback),
    };
    assert.equal(P.initProgramacion(documento, ventana), form);

    campoMotivo.value = 'Ajuste de horario';
    campoMotivo.emitir('input');
    assert.equal(eliminarMotivo.value, 'Ajuste de horario');

    const celda = { dataset: { instructor: '3', inicio: '2026-11-19' } };
    const clic = objetivo => documento.listeners.click[0]({ target: { closest: s => objetivo[s] ?? null } });
    clic({ '[data-prg-programar]': celda });
    assert.equal(elements.instructor_id.value, '3');
    clic({ '[data-prg-editar]': { dataset: { url: '/a/5', instructor: '4', ficha: '1', competencia: 'C', inicio: '2026-11-16', fin: '2026-11-20', dias: '31', jornada: 'manana' } } });
    assert.equal(form.action, '/a/5');
    clic({});
    documento.listeners.click[0]({ target: {} });
    assert.deepEqual(abiertos, ['modal-asignacion', 'modal-asignacion']);

    elements.modo[0].checked = true; elements.modo[1].checked = false;
    elements.modo[0].emitir('change');
    assert.equal(elements.fecha_fin.required, false);
    elements.ficha_id.emitir('change');
    elements.instructor_id.emitir('change');

    elements.modo[0].checked = false; elements.modo[1].checked = true;
    form.emitir('reset');
    assert.equal(cuadros.length, 1);
    cuadros[0]();
    assert.equal(elements.fecha_fin.required, true);
});

test('initProgramacion sin formulario ni fetch no falla', async () => {
    assert.equal(P.initProgramacion({ getElementById: () => null }, {}), null);
    const { documento, elements } = entorno();
    P.initProgramacion(documento, { requestAnimationFrame() {} });
    documento.listeners.click[0]({ target: { closest: s => (s === '[data-prg-programar]' ? { dataset: {} } : null) } });
    elements.ficha_id.value = '1';
    elements.ficha_id.emitir('change');
    await new Promise(resolve => setImmediate(resolve));
});

test('en el navegador se expone window.Programacion y se inicia según el estado del documento', async () => {
    const fs = require('node:fs');
    const vm = require('node:vm');
    const { pathToFileURL } = require('node:url');
    const rutaProgramacion = require.resolve('../app/static/js/programacion.js');
    const codigo = fs.readFileSync(rutaProgramacion, 'utf8');
    for (const readyState of ['loading', 'complete']) {
        const eventos = {};
        const documento = { readyState, getElementById: () => null, addEventListener: (n, c) => { eventos[n] = c; } };
        const ventana = { document: documento };
        ventana.window = ventana;
        vm.runInNewContext(codigo, ventana, { filename: pathToFileURL(rutaProgramacion).href });
        assert.equal(typeof ventana.Programacion.initProgramacion, 'function');
        assert.equal(await ventana.Programacion.cargarDisponibilidad(), null);
        assert.equal(ventana.Programacion.aplicarDisponibilidad(), null);
        assert.equal((await ventana.Programacion.enviarFormularioResiliente()).ok, false);
        assert.equal((await ventana.Programacion.ejecutarAccionTramo()).ok, false);
        if (readyState === 'loading') eventos.DOMContentLoaded();
        assert.equal(Boolean(eventos.DOMContentLoaded), readyState === 'loading');
    }
});

test('arrancar espera a DOMContentLoaded si el documento aún carga', () => {
    for (const readyState of ['loading', 'complete']) {
        const eventos = {};
        const documento = { readyState, getElementById: () => null, addEventListener: (n, c) => { eventos[n] = c; } };
        assert.equal(P.arrancar({ document: documento }), readyState !== 'loading');
        if (eventos.DOMContentLoaded) assert.equal(eventos.DOMContentLoaded(), null);
    }
});

test('permitir_traslape_ficha muestra advertencia, desbloquea al confirmar y reacciona a 409 choque_ficha', async () => {
    const D = require('../app/static/js/programacion_disponibilidad.js');
    const bloqueTraslape = new Nodo({ hidden: true });
    const alertaInline = new Nodo({ hidden: true, textContent: '' });
    const checkTraslape = new Nodo({ tagName: 'INPUT', type: 'checkbox', name: 'permitir_traslape_ficha', checked: false, value: '1' });
    const form = new Nodo({
        elements: {
            instructor_id: crearSelect('instructor_id', [{ value: '2', textContent: 'Eva Sistemas' }]),
            ficha_id: crearSelect('ficha_id', [{ value: '10', textContent: '2900001' }]),
            competencia: new Nodo({ tagName: 'INPUT', value: 'Ética' }),
            fecha_inicio: new Nodo({ tagName: 'INPUT', value: '2026-11-10' }),
            fecha_fin: new Nodo({ tagName: 'INPUT', value: '2026-11-10' }),
            modo: grupo('modo', ['dia', 'semanas'], ['semanas']),
            dias_semana: grupo('dias_semana', ['1'], ['1']),
            jornada: grupo('jornada', ['manana'], ['manana']),
            permitir_traslape_ficha: checkTraslape,
        },
        querySelector(sel) {
            if (sel === '[data-prg-traslape-ficha]') return bloqueTraslape;
            if (sel === '[data-prg-alerta]') return alertaInline;
            return null;
        },
    });
    form.elements.instructor_id.value = '2';
    form.elements.ficha_id.value = '10';
    const payload = {
        valido: true,
        instructores: {
            2: {
                estado: 'disponible',
                motivos_bloqueo: [],
                choque_ficha: true,
                requiere_confirmacion_traslape: true,
                mensaje_choque_ficha: 'La ficha ya está cubierta por Ana.',
            },
        },
    };
    const ev1 = D.aplicarDisponibilidad(form, payload, {});
    assert.equal(ev1.requiereTraslapeFicha, true);
    assert.equal(bloqueTraslape.hidden, false);
    assert.match(alertaInline.textContent, /Ana/);

    checkTraslape.checked = true;
    const ev2 = D.aplicarDisponibilidad(form, payload, {});
    assert.equal(ev2.bloquearGuardar, false);
    assert.equal(ev2.estado, 'disponible');
    assert.equal(ev2.nivelAlerta, 'info');
    assert.equal(ev2.requiereTraslapeFicha, true);
    let urlConsultada = '';
    const prevQuery = form.querySelector.bind(form);
    form.querySelector = sel => (sel === '[data-url-disponibilidad]' ? { dataset: { urlDisponibilidad: '/programacion/disponibilidad' } } : prevQuery(sel));
    form.action = '/programacion/asignaciones';
    await D.cargarDisponibilidad(form, async url => {
        urlConsultada = url;
        return { ok: true, json: async () => payload };
    }, {}, {});
    assert.match(urlConsultada, /permitir_traslape_ficha=1/);

    bloqueTraslape.hidden = true;
    checkTraslape.checked = false;
    await D.enviarFormularioResiliente(form, async () => ({
        ok: false,
        status: 409,
        headers: { get: () => 'application/json' },
        json: async () => ({ ok: false, codigo: 'choque_ficha', error: 'Choque de ficha.' }),
    }), {});
    assert.equal(bloqueTraslape.hidden, false);
});

test('evaluarAlertaHoras y etiquetaOpcionInstructor exponen avisos de horas sin bloquear guardado', () => {
    assert.equal(S.evaluarAlertaHoras(null), null);
    assert.equal(S.evaluarAlertaHoras({ alerta_horas: { tiene_alerta: false } }), null);

    const exceso = S.evaluarAlertaHoras({
        alerta_horas: {
            tiene_alerta: true,
            es_exceso: true,
            etiqueta: 'Pasado de horas',
            mensaje: '35 h de 32 h directas semanales.',
            norma_corta: 'Res. SENA 0642/2004, art. 1°',
        },
    });
    assert.equal(exceso.nivel, 'danger');
    assert.equal(exceso.esExceso, true);
    assert.match(exceso.texto, /Pasado de horas: 35 h/);
    assert.match(exceso.texto, /0642\/2004/);

    const bajo = S.evaluarAlertaHoras({
        alerta_horas: {
            tiene_alerta: true,
            es_exceso: false,
            etiqueta: 'Bajo de horas',
            mensaje: '24 h de 32 h.',
            norma_corta: 'Res. SENA 0642/2004',
        },
    });
    assert.equal(bajo.nivel, 'warning');
    assert.equal(bajo.esExceso, false);

    const opcion = S.etiquetaOpcionInstructor('Ana Sistemas', {
        estado: 'disponible',
        alerta_horas: { tiene_alerta: true, es_exceso: true, etiqueta: 'Pasado de horas' },
    });
    assert.equal(opcion.disabled, false);
    assert.equal(opcion.texto, 'Ana Sistemas · Pasado de horas');

    const opcionCruce = S.etiquetaOpcionInstructor('Beto Agrícola', {
        estado: 'disponible',
        requiere_apoyo_transversal: true,
        alerta_horas: { tiene_alerta: true, es_exceso: false, etiqueta: 'Bajo de horas' },
    });
    assert.equal(opcionCruce.disabled, false);
    assert.equal(opcionCruce.texto, 'Beto Agrícola · Otro equipo (apoyo transversal) · Bajo de horas');
});

test('aplicarDisponibilidad muestra aviso no bloqueante de horas y enviar horas_sesion en la consulta', async () => {
    const D = require('../app/static/js/programacion_disponibilidad.js');
    const { form, elements, alertaHoras, botonGuardar } = entorno({ completo: true });
    elements.instructor_id.value = '1';
    elements.fecha_inicio.value = '2026-11-09';
    elements.fecha_fin.value = '2026-11-13';
    elements.horas_sesion.value = '7';

    const payload = {
        valido: true,
        instructores: {
            '1': {
                estado: 'disponible',
                choques: [],
                alerta_horas: {
                    tiene_alerta: true,
                    es_exceso: true,
                    etiqueta: 'Pasado de horas',
                    mensaje: '35 h de 32 h directas semanales.',
                    norma_corta: 'Res. SENA 0642/2004, art. 1°',
                },
            },
        },
    };
    const ev = D.aplicarDisponibilidad(form, payload, {});
    assert.equal(ev.bloquearGuardar, false);
    assert.equal(botonGuardar.disabled, false);
    assert.equal(alertaHoras.hidden, false);
    assert.ok(alertaHoras.classList.contains('alert-error'));
    assert.match(alertaHoras.textContent, /Pasado de horas/);

    D.mostrarAlertaHorasInline(form, null);
    assert.equal(alertaHoras.hidden, true);
    assert.equal(alertaHoras.textContent, '');

    let urlConsultada = '';
    const fetchMock = url => {
        urlConsultada = url;
        return Promise.resolve({ ok: true, json: () => Promise.resolve(payload) });
    };
    await D.cargarDisponibilidad(form, fetchMock, {}, { actual: null });
    assert.match(urlConsultada, /horas_sesion=7/);
});

test('actualizarPlaceholderHoras, prepararEdicion con horasSesion y listeners de jornada/horas', () => {
    const { documento, form, elements } = entorno({ completo: true });
    P.actualizarPlaceholderHoras(form);
    assert.match(elements.horas_sesion.placeholder, /6 h/);

    P.prepararEdicion(form, {
        url: '/programacion/asignaciones/12',
        instructor: '1',
        ficha: '10',
        inicio: '2026-11-09',
        fin: '2026-11-13',
        dias: '31',
        jornada: 'noche',
        horasSesion: '3.5',
    });
    assert.equal(elements.horas_sesion.value, '3.5');
    assert.match(elements.horas_sesion.placeholder, /4 h/);

    let llamadas = 0;
    const ventana = {
        fetch: () => {
            llamadas += 1;
            return Promise.resolve({ ok: true, json: () => Promise.resolve({ valido: true, instructores: {} }) });
        },
        requestAnimationFrame(cb) { cb(); },
    };
    P.initProgramacion(documento, ventana);
    elements.jornada[0].checked = true;
    elements.jornada[2].checked = false;
    elements.jornada[0].emitir('change');
    assert.match(elements.horas_sesion.placeholder, /6 h/);
    elements.horas_sesion.value = '8';
    elements.horas_sesion.emitir('input');
    elements.horas_sesion.emitir('change');
    assert.ok(llamadas >= 2);
});

test('mostrarAlertaAmbienteInline, actualizarBloqueCompartirAmbiente y choque_ambiente 409 en disponibilidad', async () => {
    const D = require('../app/static/js/programacion_disponibilidad.js');
    const alertaAmbiente = new Nodo({ hidden: true, textContent: '' });
    const bloqueCompartir = new Nodo({ hidden: true });
    const checkCompartir = new Nodo({ tagName: 'INPUT', type: 'checkbox', name: 'permitir_compartir_ambiente', checked: false, value: '1' });
    const selectAmbiente = crearSelect('ambiente_id', [{ value: '5', textContent: 'A-101' }]);
    selectAmbiente.value = '5';
    const form = new Nodo({
        action: '/programacion/asignaciones',
        elements: {
            instructor_id: crearSelect('instructor_id', [{ value: '2', textContent: 'Eva' }]),
            ficha_id: crearSelect('ficha_id', [{ value: '10', textContent: '2900001' }]),
            ambiente_id: selectAmbiente,
            fecha_inicio: new Nodo({ tagName: 'INPUT', value: '2026-11-10' }),
            fecha_fin: new Nodo({ tagName: 'INPUT', value: '2026-11-10' }),
            modo: grupo('modo', ['dia', 'semanas'], ['dia']),
            dias_semana: grupo('dias_semana', ['1'], ['1']),
            jornada: grupo('jornada', ['manana'], ['manana']),
            permitir_compartir_ambiente: checkCompartir,
        },
        querySelector(sel) {
            if (sel === '[data-prg-alerta-ambiente]') return alertaAmbiente;
            if (sel === '[data-prg-compartir-ambiente]') return bloqueCompartir;
            if (sel === '[data-url-disponibilidad]') return { dataset: { urlDisponibilidad: '/programacion/disponibilidad' } };
            return null;
        },
    });
    form.elements.instructor_id.value = '2';
    form.elements.ficha_id.value = '10';

    D.mostrarAlertaAmbienteInline(form, {
        alerta_mantenimiento: 'Ambiente en mantenimiento.',
        mensaje_choque_ambiente: 'Ocupado por ficha 2900002.',
        alerta_aforo: { mensaje: 'Capacidad superada.' },
    });
    assert.equal(alertaAmbiente.hidden, false);
    assert.ok(alertaAmbiente.classList.contains('alert-error'));
    assert.match(alertaAmbiente.textContent, /mantenimiento/);
    assert.match(alertaAmbiente.textContent, /2900002/);
    assert.match(alertaAmbiente.textContent, /Capacidad/);

    D.mostrarAlertaAmbienteInline(form, null);
    assert.equal(alertaAmbiente.hidden, true);
    assert.equal(alertaAmbiente.textContent, '');

    D.actualizarBloqueCompartirAmbiente(form, true, false);
    assert.equal(bloqueCompartir.hidden, false);
    D.actualizarBloqueCompartirAmbiente(form, false, false);
    assert.equal(bloqueCompartir.hidden, true);

    checkCompartir.checked = true;
    let urlConsultada = '';
    await D.cargarDisponibilidad(form, async url => {
        urlConsultada = url;
        return { ok: true, json: async () => ({ valido: true, instructores: {} }) };
    }, { ProgramacionSeleccion: S }, {});
    assert.match(urlConsultada, /permitir_compartir_ambiente=1/);
    assert.match(urlConsultada, /dias_semana=1/);

    checkCompartir.checked = false;
    bloqueCompartir.hidden = true;
    const res409 = await D.enviarFormularioResiliente(form, async () => ({
        ok: false,
        status: 409,
        headers: { get: () => 'application/json' },
        json: async () => ({ ok: false, codigo: 'choque_ambiente', error: 'Choque de ambiente.' }),
    }), {});
    assert.equal(res409.codigo, 'choque_ambiente');
    assert.equal(bloqueCompartir.hidden, false);

    // Ramas de error y redirección de enviarPeticionPost
    const resVacia = await D.enviarFormularioResiliente(form, async () => null, {});
    assert.equal(resVacia.ok, false);
    const resRedir = await D.enviarFormularioResiliente(
        form,
        async () => ({ redirected: true, url: '/programacion/', ok: true }),
        { location: { assign() {} } },
    );
    assert.equal(resRedir.ok, true);
    const resHtml = await D.enviarFormularioResiliente(
        form,
        async () => ({ ok: true, headers: { get: () => 'text/html' } }),
        { location: { reload() {} } },
    );
    assert.equal(resHtml.ok, true);
    const resJsonMal = await D.enviarFormularioResiliente(
        form,
        async () => ({ ok: false, headers: { get: () => 'application/json' }, json: async () => { throw new Error('bad'); } }),
        {},
    );
    assert.equal(resJsonMal.ok, false);
    const resRed = await D.enviarFormularioResiliente(form, async () => { throw new Error('net'); }, {});
    assert.equal(resRed.ok, false);
});

