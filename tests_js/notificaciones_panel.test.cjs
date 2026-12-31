'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const { pathToFileURL } = require('node:url');

const N = require('../app/static/js/notificaciones_panel.js');
const SW = require('../app/static/js/panel-service-worker.js');

function crearNodo(tag = 'div', datos = {}) {
    const nodo = {
        tagName: tag.toUpperCase(),
        className: '',
        textContent: '',
        href: '',
        type: '',
        dataset: {},
        attrs: {},
        children: [],
        listeners: {},
        removed: false,
        appendChild(hijo) {
            this.children.push(hijo);
            return hijo;
        },
        remove() {
            this.removed = true;
        },
        setAttribute(k, v) {
            this.attrs[k] = String(v);
        },
        getAttribute(k) {
            return this.attrs[k] ?? null;
        },
        addEventListener(nombre, cb) {
            (this.listeners[nombre] ??= []).push(cb);
        },
        querySelector(sel) {
            if (sel === '.notification-count') return this.children.find(c => c.className === 'notification-count' && !c.removed) || null;
            if (sel === '.app-popover-count') return this.children.find(c => c.className === 'app-popover-count' && !c.removed) || null;
            if (sel === '[data-panel-toggle-browser]') return this._toggle || null;
            if (sel === '[data-panel-notif-status]') return this._status || null;
            return null;
        },
        ...datos,
    };
    return nodo;
}

function crearDoc({ root = null, bell = null, mobile = null, controls = null } = {}) {
    const listeners = {};
    return {
        listeners,
        createElement(tag) { return crearNodo(tag); },
        addEventListener(nombre, cb) { (listeners[nombre] ??= []).push(cb); },
        querySelector(sel) {
            if (sel === '[data-panel-notifications]') return root;
            if (sel === '[data-panel-notif-bell]') return bell;
            if (sel === '[data-panel-notif-mobile]') return mobile;
            if (sel === '[data-panel-notif-controls]') return controls;
            return null;
        },
    };
}

function crearWin(extra = {}) {
    const store = new Map();
    const intervalos = [];
    return {
        intervalos,
        store,
        atob: str => Buffer.from(str, 'base64').toString('binary'),
        setInterval: (cb, ms) => { intervalos.push({ cb, ms }); return intervalos.length; },
        clearInterval: id => { intervalos[id - 1] = null; },
        focus() {},
        location: { assign() {} },
        localStorage: {
            getItem: k => store.get(k) ?? null,
            setItem: (k, v) => store.set(k, v),
        },
        ...extra,
    };
}

test('utilidades: claveVapidBytes, rutaInternaValida y actualizarContadoresHeader', () => {
    const bytes = N.claveVapidBytes('AQID', crearWin());
    assert.deepEqual(Array.from(bytes), [1, 2, 3]);
    assert.equal(N.rutaInternaValida('/programacion/cambios?equipo=1'), '/programacion/cambios?equipo=1');
    assert.equal(N.rutaInternaValida('/coordinacion/'), '/coordinacion/');
    assert.equal(N.rutaInternaValida('/ambientes/hoy'), '/ambientes/hoy');
    assert.equal(N.rutaInternaValida('/ambientes/control-jornada'), '/ambientes/control-jornada');
    assert.equal(N.rutaInternaValida('https://evil.example'), null);

    const bell = crearNodo('a');
    const mobile = crearNodo('a');
    const doc = crearDoc({ bell, mobile });
    N.actualizarContadoresHeader(doc, 5);
    assert.equal(bell.children[0].textContent, '5');
    assert.equal(mobile.children[0].textContent, '5');
    N.actualizarContadoresHeader(doc, 120);
    assert.equal(bell.children[0].textContent, '99+');
    assert.equal(mobile.children[0].textContent, '99+');
    N.actualizarContadoresHeader(doc, 0);
    assert.equal(bell.children[0].removed, true);
    assert.equal(mobile.children[0].removed, true);
    assert.equal(bell.getAttribute('aria-label'), 'Notificaciones');
});

test('polling, toast dedup, cierre, notificacion nativa y errores de almacenamiento', async () => {
    const root = crearNodo('div', {
        dataset: {
            notificationCursor: '10',
            pollUrl: '/instructor/notificaciones/nuevas',
            centroUrl: '/instructor/notificaciones',
        },
    });
    const bell = crearNodo('a');
    const doc = crearDoc({ root, bell });
    const creadas = [];
    const navegadas = [];
    let enfocada = false;

    function FakeNotification(titulo, opciones) {
        const inst = { titulo, opciones, onclick: null };
        creadas.push(inst);
        return inst;
    }
    FakeNotification.permission = 'granted';

    const win = crearWin({
        Notification: FakeNotification,
        focus: () => { enfocada = true; },
        location: { assign: u => navegadas.push(u) },
        localStorage: {
            getItem() { throw new Error('sin storage'); },
            setItem() { throw new Error('sin storage'); },
        },
        fetch: () => Promise.resolve({
            ok: true,
            json: () => Promise.resolve({
                cursor: 12,
                no_leidas: 1,
                notificaciones: [
                    { id: 0, categoria: 'programacion', mensaje: 'ignorar' },
                    { id: 12, categoria: 'programacion', mensaje: 'Cambio de sala', url: '/programacion/mia' },
                    { id: 12, categoria: 'programacion', mensaje: 'Duplicada', url: 'https://externa.example' },
                ],
            }),
        }),
    });

    const control = N.iniciarNotificacionesPanel(doc, win);
    await control.inicio;
    assert.equal(root.children.length, 1);
    assert.equal(creadas.length, 1);
    creadas[0].onclick();
    assert.equal(enfocada, true);
    assert.deepEqual(navegadas, ['/programacion/mia']);

    // Cerrar toast y ejecutar intervalo + respuestas no-ok / catch.
    const cerrarBtn = root.children[0].children[2].children[1];
    cerrarBtn.listeners.click[0]();
    assert.equal(root.children[0].removed, true);

    win.fetch = () => Promise.resolve({ ok: false });
    await win.intervalos[0].cb();
    win.fetch = () => Promise.reject(new Error('red'));
    await control.consultarNuevas();

    // Constructor Notification lanza excepción: el toast igual aparece.
    const BoomNotification = function () { throw new Error('boom'); };
    BoomNotification.permission = 'granted';
    win.Notification = BoomNotification;
    win.fetch = () => Promise.resolve({
        ok: true,
        json: () => Promise.resolve({
            cursor: 13,
            no_leidas: 2,
            notificaciones: [{ id: 13, categoria: 'desconocida', mensaje: '', url: 'javascript:alert(1)' }],
        }),
    });
    await control.consultarNuevas();
    assert.equal(root.children.length, 2);
    control.detener();
});

test('toggle de avisos del navegador y ciclo Web Push (suscribir, recuperar y retirar)', async () => {
    const toggle = crearNodo('button');
    const status = crearNodo('p');
    const controls = crearNodo('div', {
        _toggle: toggle,
        _status: status,
        dataset: {
            pushEnabled: 'true',
            vapidPublicKey: 'AQID',
            serviceWorkerUrl: '/instructor/service-worker.js',
            subscriptionUrl: '/instructor/notificaciones/suscripcion',
            csrfToken: 'tok',
        },
    });
    const root = crearNodo('div', { dataset: { notificationCursor: '0', pollUrl: '' } });
    const doc = crearDoc({ root, controls });

    let unsubscribed = false;
    const subFake = {
        endpoint: 'https://fcm.googleapis.com/fcm/send/1',
        toJSON: () => ({ endpoint: 'https://fcm.googleapis.com/fcm/send/1', keys: {} }),
        unsubscribe: async () => { unsubscribed = true; },
    };
    const regFake = {
        pushManager: {
            getSubscription: async () => null,
            subscribe: async () => subFake,
        },
    };
    function FakeNotification() {}
    FakeNotification.permission = 'default';
    FakeNotification.requestPermission = async () => {
        FakeNotification.permission = 'granted';
        return 'granted';
    };

    const fetchCalls = [];
    const win = crearWin({
        Notification: FakeNotification,
        PushManager: function () {},
        navigator: {
            serviceWorker: {
                register: async () => regFake,
                getRegistration: async () => ({ pushManager: { getSubscription: async () => subFake } }),
            },
        },
        fetch: async (url, opts) => {
            fetchCalls.push({ url, method: opts.method });
            return { ok: true, json: async () => ({}) };
        },
    });

    const control = N.crearControlNotificacionesPanel(root, win, doc);
    await control.inicio;

    // Activar via listener de botón.
    await toggle.listeners.click[0]();
    assert.equal(toggle.getAttribute('aria-pressed'), 'true');
    assert.match(status.textContent, /Web Push activados/i);
    assert.equal(fetchCalls[0].method, 'POST');

    // Desactivar retira la suscripción push.
    await control.alternarAvisosNavegador();
    assert.equal(unsubscribed, true);
    assert.equal(toggle.getAttribute('aria-pressed'), 'false');
    assert.equal(fetchCalls[1].method, 'DELETE');

    // Estado inicial cuando ya está concedido.
    FakeNotification.permission = 'granted';
    win.store.set('panel-notif-browser', 'on');
    const control2 = N.crearControlNotificacionesPanel(root, win, doc);
    await control2.inicio;
    assert.match(status.textContent, /activos en este equipo/i);

    // Permiso rechazado y navegador sin Notification y error en requestPermission.
    win.store.set('panel-notif-browser', 'off');
    FakeNotification.requestPermission = async () => 'denied';
    assert.equal(await control2.alternarAvisosNavegador(), false);
    assert.match(status.textContent, /Permiso no concedido/i);

    FakeNotification.requestPermission = async () => { throw new Error('err'); };
    assert.equal(await control2.alternarAvisosNavegador(), false);
    assert.match(status.textContent, /No se pudieron activar/i);

    // Push falla al suscribir -> igual activa avisos mientras esté abierto.
    FakeNotification.requestPermission = async () => 'granted';
    win.navigator.serviceWorker.register = async () => { throw new Error('sw fail'); };
    assert.equal(await control2.alternarAvisosNavegador(), true);
    assert.match(status.textContent, /mientras tengas el panel abierto/i);

    // Sin Notification en navegador.
    const docSin = crearDoc({ root, controls });
    const controlSin = N.crearControlNotificacionesPanel(root, crearWin({ fetch: () => Promise.resolve({ ok: false }) }), docSin);
    assert.equal(await controlSin.alternarAvisosNavegador(), false);
    assert.match(status.textContent, /no admite notificaciones nativas/i);

    // Sin contenedor devuelve null.
    assert.equal(N.iniciarNotificacionesPanel(crearDoc(), crearWin()), null);

    // Bootstrap en navegador con DOMContentLoaded.
    const ruta = require.resolve('../app/static/js/notificaciones_panel.js');
    const codigo = fs.readFileSync(ruta, 'utf8');
    const docBoot = crearDoc();
    const winBoot = { document: docBoot };
    winBoot.window = winBoot;
    vm.runInNewContext(codigo, winBoot, { filename: pathToFileURL(ruta).href });
    assert.equal(docBoot.listeners.DOMContentLoaded[0](), undefined);
});

test('panel-service-worker normaliza rutas, muestra push en segundo plano y enfoca o abre pestaña', async () => {
    assert.equal(SW.normalizarRutaPanel('/programacion/cambios'), '/programacion/cambios');
    assert.equal(SW.normalizarRutaPanel('/ambientes/hoy'), '/ambientes/hoy');
    assert.equal(SW.normalizarRutaPanel('/ambientes/control-jornada?fecha=2026-12-31'), '/ambientes/control-jornada?fecha=2026-12-31');
    assert.equal(SW.normalizarRutaPanel('https://evil.example/x'), '/instructor/notificaciones');

    const listeners = {};
    const mostradas = [];
    const acciones = [];
    let clientes = [];
    const fakeSelf = {
        location: { origin: 'https://panel.local' },
        addEventListener: (n, cb) => { listeners[n] = cb; },
        clients: {
            matchAll: async () => clientes,
            openWindow: async url => { acciones.push(['open', url]); },
        },
        registration: {
            showNotification: async (title, opts) => { mostradas.push({ title, opts }); },
        },
    };
    SW.registrarServiceWorkerPanel(fakeSelf);

    const esperar = fn => new Promise(resolve => {
        const promesas = [];
        fn({ waitUntil: p => promesas.push(p) });
        Promise.all(promesas).then(resolve);
    });

    // Ventana visible -> no duplica notificación.
    clientes = [{ visibilityState: 'visible', url: 'https://panel.local/programacion/' }];
    await esperar(ev => listeners.push({ ...ev, data: { json: () => ({ title: 'T', body: 'B', url: '/programacion/' }) } }));
    assert.equal(mostradas.length, 0);

    // Segundo plano con payload válido y con JSON inválido.
    clientes = [{ visibilityState: 'hidden', url: 'https://panel.local/programacion/' }];
    await esperar(ev => listeners.push({ ...ev, data: { json: () => ({ title: 'Aviso', body: 'Detalle', url: '/coordinacion/', tipo: 'programacion' }) } }));
    assert.equal(mostradas[0].title, 'Aviso');
    assert.equal(mostradas[0].opts.data.ruta, '/coordinacion/');
    await esperar(ev => listeners.push({ ...ev, data: { json: () => { throw new Error('bad'); } } }));
    assert.equal(mostradas[1].title, 'Actualización en SENA Control');

    // Click enfoca pestaña existente del panel.
    const existente = {
        url: 'https://panel.local/instructor/notificaciones',
        navigate: async url => acciones.push(['nav', url]),
        focus: async () => acciones.push(['focus']),
    };
    clientes = [existente];
    await new Promise(resolve => {
        const promesas = [];
        listeners.notificationclick({
            notification: { data: { ruta: '/programacion/cambios' }, close: () => acciones.push(['close']) },
            waitUntil: p => promesas.push(p),
        });
        Promise.all(promesas).then(resolve);
    });
    assert.deepEqual(acciones, [
        ['close'],
        ['nav', 'https://panel.local/programacion/cambios'],
        ['focus'],
    ]);

    // Click sin pestaña existente abre una nueva.
    clientes = [];
    acciones.length = 0;
    await new Promise(resolve => {
        const promesas = [];
        listeners.notificationclick({
            notification: { data: {}, close: () => acciones.push(['close']) },
            waitUntil: p => promesas.push(p),
        });
        Promise.all(promesas).then(resolve);
    });
    assert.deepEqual(acciones, [
        ['close'],
        ['open', 'https://panel.local/instructor/notificaciones'],
    ]);
});
