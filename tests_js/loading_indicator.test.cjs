const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');

const setTimeoutOriginal = global.setTimeout;
const clearTimeoutOriginal = global.clearTimeout;
test.after(() => {
    global.setTimeout = setTimeoutOriginal;
    global.clearTimeout = clearTimeoutOriginal;
});

const loadingScriptPath = path.resolve(__dirname, '../app/static/js/loading-indicator.js');
const baseTemplatePath = path.resolve(__dirname, '../app/templates/base.html');
const loadingStylesPath = path.resolve(__dirname, '../app/static/css/loading-indicator.css');

function crearEntorno(readyState = 'interactive') {
    const listeners = new Map();
    const listenersVentana = new Map();
    const atributosCuerpo = new Map();
    const atributosIndicador = new Map([['aria-hidden', 'false']]);
    const indicador = {
        hidden: false,
        setAttribute(nombre, valor) { atributosIndicador.set(nombre, String(valor)); },
        getAttribute(nombre) { return atributosIndicador.get(nombre) ?? null; }
    };
    const body = {
        setAttribute(nombre, valor) { atributosCuerpo.set(nombre, String(valor)); },
        getAttribute(nombre) { return atributosCuerpo.get(nombre) ?? null; },
        removeAttribute(nombre) { atributosCuerpo.delete(nombre); }
    };
    const eventosDespachados = [];
    const document = {
        readyState,
        body,
        cookie: '',
        dispatchEvent(evento) { eventosDespachados.push(evento.type); return true; },
        getElementById(id) { return id === 'app-loading-overlay' ? indicador : null; },
        addEventListener(nombre, callback) {
            const callbacks = listeners.get(nombre) ?? [];
            callbacks.push(callback);
            listeners.set(nombre, callbacks);
        },
        emitir(nombre, evento = {}) {
            (listeners.get(nombre) ?? []).forEach((callback) => callback(evento));
        }
    };
    const window = {
        location: new URL('https://panel.example/instructor/dashboard'),
        addEventListener(nombre, callback) {
            const callbacks = listenersVentana.get(nombre) ?? [];
            callbacks.push(callback);
            listenersVentana.set(nombre, callbacks);
        },
        emitir(nombre, evento = {}) {
            (listenersVentana.get(nombre) ?? []).forEach((callback) => callback(evento));
        }
    };

    const temporizadores = new Map();
    let siguienteId = 1;
    let ahora = 0;
    const reloj = {
        pendientes() { return temporizadores.size; },
        avanzar(ms) {
            ahora += ms;
            for (const [id, temporizador] of [...temporizadores]) {
                if (temporizador.vence <= ahora && temporizadores.has(id)) {
                    temporizadores.delete(id);
                    temporizador.callback();
                }
            }
        }
    };

    global.document = document;
    global.window = window;
    global.URL = URL;
    global.queueMicrotask = queueMicrotask;
    global.setTimeout = (callback, ms) => {
        const id = siguienteId++;
        temporizadores.set(id, { callback, vence: ahora + ms });
        return id;
    };
    global.clearTimeout = (id) => { temporizadores.delete(id); };
    delete require.cache[require.resolve(loadingScriptPath)];
    require(loadingScriptPath);
    return { document, window, indicador, body, reloj, eventosDespachados };
}

function crearEnlace(href, opciones = {}) {
    const url = new URL(href, 'https://panel.example/instructor/dashboard');
    return {
        href: url.href,
        origin: url.origin,
        target: opciones.target ?? '',
        getAttribute(nombre) {
            if (nombre === 'href') return href;
            if (nombre === 'hx-boost') return opciones.hxBoost ?? null;
            return null;
        },
        hasAttribute(nombre) {
            if (nombre === 'download') return Boolean(opciones.descarga);
            if (nombre === 'data-no-loading') return Boolean(opciones.sinCarga);
            return false;
        }
    };
}

function objetivo(enlace = null, formulario = null) {
    return {
        closest(selector) {
            if (selector === 'a[href]') return enlace;
            if (selector === 'form') return formulario;
            return null;
        }
    };
}

async function vaciarMicrotareas() {
    await Promise.resolve();
}

test('la plantilla incluye el indicador bloqueante y sus estilos', () => {
    const plantilla = fs.readFileSync(baseTemplatePath, 'utf8');
    const estilos = fs.readFileSync(loadingStylesPath, 'utf8');

    assert.match(plantilla, /id="app-loading-overlay"/);
    assert.match(plantilla, /Cargando la aplicación/);
    assert.match(plantilla, /css\/loading-indicator\.css/);
    assert.match(plantilla, /js\/loading-indicator\.js/);
    assert.ok(
        plantilla.indexOf('js/loading-indicator.js') < plantilla.indexOf('vendor/htmx/htmx.min.js'),
        'el indicador debe ejecutarse antes de HTMX'
    );
    assert.match(estilos, /position: fixed/);
    assert.match(estilos, /inset: 0/);
    assert.match(estilos, /\.app-loading-overlay\[hidden\]/);
    assert.match(estilos, /prefers-reduced-motion/);
});

test('el HTML inicial permite usar la página aunque no terminen de cargar los scripts', () => {
    const plantilla = fs.readFileSync(baseTemplatePath, 'utf8');
    const indicador = plantilla.match(/<div[^>]+id="app-loading-overlay"[^>]*>/)[0];
    assert.match(indicador, /\shidden(?:\s|>)/);
    assert.match(indicador, /aria-hidden="true"/);
    assert.doesNotMatch(plantilla, /<script[^>]+src="https:\/\/unpkg/);
    const aprendices = fs.readFileSync(path.resolve(__dirname, '../app/templates/instructor/aprendices.html'), 'utf8');
    assert.doesNotMatch(aprendices, /<script[^>]+src="https:/);
    assert.match(aprendices, /vendor\/qrcodejs\/qrcode\.min\.js/);
});

test('el indicador se oculta cuando termina la carga inicial del documento', () => {
    const entorno = crearEntorno('loading');

    assert.equal(entorno.indicador.hidden, false);
    entorno.document.emitir('DOMContentLoaded');
    assert.equal(entorno.indicador.hidden, true);
    assert.equal(entorno.indicador.getAttribute('aria-hidden'), 'true');
    assert.equal(entorno.body.getAttribute('aria-busy'), 'false');
});

test('muestra y bloquea la interfaz solo si la ruta interna tarda en abrir', async () => {
    const entorno = crearEntorno();
    const evento = {
        target: objetivo(crearEnlace('/instructor/fichas')),
        button: 0,
        defaultPrevented: false
    };

    entorno.document.emitir('click', evento);
    await vaciarMicrotareas();

    assert.equal(entorno.indicador.hidden, true, 'una navegación rápida no debe bloquear la pantalla');
    entorno.reloj.avanzar(1199);
    assert.equal(entorno.indicador.hidden, true);
    entorno.reloj.avanzar(1);
    assert.equal(entorno.indicador.hidden, false);
    assert.equal(entorno.indicador.getAttribute('aria-hidden'), 'false');
    assert.equal(entorno.body.getAttribute('aria-busy'), 'true');
});

test('no bloquea interacciones que no navegan dentro de la aplicación', async () => {
    const enlaceInvalido = crearEnlace('/instructor/fichas');
    enlaceInvalido.href = 'http://[';
    const casos = [
        { enlace: crearEnlace('#contenido') },
        { enlace: crearEnlace('https://panel.example/instructor/dashboard#contenido') },
        { enlace: crearEnlace('https://externo.example/recurso') },
        { enlace: crearEnlace('/descargar/archivo') },
        { enlace: crearEnlace('/instructor/entregas/109/archivo') },
        { enlace: crearEnlace('/reporte/exportar') },
        { enlace: crearEnlace('/archivo/plantilla') },
        { enlace: crearEnlace('/auth/logout') },
        { enlace: enlaceInvalido },
        { enlace: crearEnlace('/instructor/fichas', { target: '_blank' }) },
        { enlace: crearEnlace('/archivo', { descarga: true }) },
        { enlace: crearEnlace('/instructor/fichas', { sinCarga: true }) },
        { enlace: crearEnlace('/instructor/fichas', { hxBoost: 'false' }) },
        { enlace: crearEnlace('/instructor/fichas'), button: 1 },
        { enlace: crearEnlace('/instructor/fichas'), ctrlKey: true },
        { enlace: crearEnlace('/instructor/fichas'), metaKey: true },
        { enlace: crearEnlace('/instructor/fichas'), shiftKey: true },
        { enlace: crearEnlace('/instructor/fichas'), altKey: true },
        { enlace: crearEnlace('/instructor/fichas'), defaultPrevented: true },
        { enlace: null }
    ];

    for (const caso of casos) {
        const entorno = crearEntorno();
        entorno.document.emitir('click', {
            target: objetivo(caso.enlace),
            button: caso.button ?? 0,
            ctrlKey: caso.ctrlKey ?? false,
            metaKey: caso.metaKey ?? false,
            shiftKey: caso.shiftKey ?? false,
            altKey: caso.altKey ?? false,
            defaultPrevented: caso.defaultPrevented ?? false
        });
        await vaciarMicrotareas();
        entorno.reloj.avanzar(5000);
        assert.equal(entorno.indicador.hidden, true);
    }
});

test('muestra el indicador al enviar formularios de la aplicación', async () => {
    const entorno = crearEntorno();
    const formulario = {
        target: '',
        getAttribute(nombre) { return nombre === 'method' ? 'post' : null; },
        hasAttribute() { return false; }
    };

    entorno.document.emitir('submit', { target: objetivo(null, formulario), defaultPrevented: false });
    await vaciarMicrotareas();

    assert.equal(entorno.indicador.hidden, true);
    entorno.reloj.avanzar(600);
    assert.equal(entorno.indicador.hidden, false);
    assert.equal(entorno.body.getAttribute('aria-busy'), 'true');
});

test('muestra el indicador de inmediato en formularios marcados como largos', async () => {
    const entorno = crearEntorno();
    const formulario = {
        target: '',
        getAttribute(nombre) {
            if (nombre === 'method') return 'post';
            if (nombre === 'data-loading') return 'inmediato';
            return null;
        },
        hasAttribute() { return false; }
    };

    entorno.document.emitir('submit', { target: objetivo(null, formulario), defaultPrevented: false });
    await vaciarMicrotareas();

    assert.equal(entorno.indicador.hidden, false);
});

test('cancela el indicador pendiente cuando la página se descarga antes del retardo', async () => {
    const entorno = crearEntorno();
    entorno.document.emitir('click', {
        target: objetivo(crearEnlace('/instructor/fichas')), button: 0, defaultPrevented: false
    });
    await vaciarMicrotareas();
    assert.equal(entorno.reloj.pendientes(), 1);

    entorno.window.emitir('pagehide');
    assert.equal(entorno.reloj.pendientes(), 0);
    entorno.reloj.avanzar(5000);
    assert.equal(entorno.indicador.hidden, true);
});

test('no duplica temporizadores con clics repetidos', async () => {
    const entorno = crearEntorno();
    const evento = () => ({
        target: objetivo(crearEnlace('/instructor/fichas')), button: 0, defaultPrevented: false
    });
    entorno.document.emitir('click', evento());
    entorno.document.emitir('click', evento());
    await vaciarMicrotareas();
    assert.equal(entorno.reloj.pendientes(), 1);
    entorno.reloj.avanzar(1200);
    assert.equal(entorno.indicador.hidden, false);
    const pendientesConIndicador = entorno.reloj.pendientes();
    entorno.document.emitir('click', evento());
    await vaciarMicrotareas();
    assert.equal(entorno.reloj.pendientes(), pendientesConIndicador, 'con el indicador visible no se programa otro');
});

test('ignora envíos cancelados, de diálogo y dirigidos a otra pestaña', async () => {
    const casos = [
        { defaultPrevented: true, target: '', method: 'post' },
        { defaultPrevented: false, target: '_blank', method: 'post' },
        { defaultPrevented: false, target: '', method: 'dialog' },
        { defaultPrevented: false, target: '', method: 'post', sinCarga: true },
        { defaultPrevented: false, target: '', method: 'post', hxBoost: 'false' }
    ];

    for (const caso of casos) {
        const entorno = crearEntorno();
        const formulario = {
            target: caso.target,
            getAttribute(nombre) {
                if (nombre === 'method') return caso.method;
                if (nombre === 'hx-boost') return caso.hxBoost ?? null;
                return null;
            },
            hasAttribute(nombre) {
                return nombre === 'data-no-loading' && Boolean(caso.sinCarga);
            }
        };

        entorno.document.emitir('submit', {
            target: objetivo(null, formulario),
            defaultPrevented: caso.defaultPrevented
        });
        await vaciarMicrotareas();
        entorno.reloj.avanzar(5000);
        assert.equal(entorno.indicador.hidden, true);
    }
});

test('omite la carga si otro controlador cancela el evento después del indicador', async () => {
    const entorno = crearEntorno();
    entorno.document.addEventListener('submit', (evento) => { evento.defaultPrevented = true; });
    const formulario = {
        target: '',
        getAttribute() { return 'post'; },
        hasAttribute() { return false; }
    };

    entorno.document.emitir('submit', { target: objetivo(null, formulario), defaultPrevented: false });
    await vaciarMicrotareas();

    assert.equal(entorno.indicador.hidden, true);
});

test('mantiene el indicador durante solicitudes simultáneas de HTMX', async () => {
    const entorno = crearEntorno();

    entorno.document.emitir('htmx:beforeRequest', { defaultPrevented: false });
    entorno.document.emitir('htmx:beforeRequest', { defaultPrevented: false });
    await vaciarMicrotareas();
    assert.equal(entorno.indicador.hidden, true);
    entorno.reloj.avanzar(600);
    assert.equal(entorno.indicador.hidden, false);

    entorno.document.emitir('htmx:afterRequest');
    assert.equal(entorno.indicador.hidden, false);
    entorno.document.emitir('htmx:afterRequest');
    assert.equal(entorno.indicador.hidden, true);
    entorno.document.emitir('htmx:afterRequest');
    assert.equal(entorno.indicador.hidden, true);
});

test('limpia la carga al cancelar HTMX y al volver a la página', async () => {
    const entorno = crearEntorno();

    entorno.document.emitir('htmx:beforeRequest', { defaultPrevented: true });
    await vaciarMicrotareas();
    assert.equal(entorno.indicador.hidden, true);

    entorno.document.emitir('click', {
        target: objetivo(crearEnlace('/instructor/fichas')), button: 0, defaultPrevented: false
    });
    await vaciarMicrotareas();
    entorno.reloj.avanzar(1200);
    assert.equal(entorno.indicador.hidden, false);
    entorno.window.emitir('pageshow');
    assert.equal(entorno.indicador.hidden, true);
    assert.equal(entorno.body.getAttribute('aria-busy'), 'false');
});

test('beforeunload de una descarga o navegación externa no bloquea la página', () => {
    const entorno = crearEntorno();
    entorno.window.emitir('beforeunload');
    assert.equal(entorno.indicador.hidden, true);
});

test('ignora solicitudes HTMX de sondeo periódico e indicadores propios', async () => {
    const entorno = crearEntorno();

    function crearElementoHtmx(atributos = {}) {
        return {
            hasAttribute(nombre) {
                return Object.prototype.hasOwnProperty.call(atributos, nombre);
            },
            getAttribute(nombre) {
                return atributos[nombre] ?? null;
            },
            closest() {
                return null;
            }
        };
    }

    const elSondeo = crearElementoHtmx({ 'hx-trigger': 'every 30s' });
    const detailSondeo = { elt: elSondeo };
    entorno.document.emitir('htmx:beforeRequest', { defaultPrevented: false, detail: detailSondeo });
    await vaciarMicrotareas();
    assert.equal(entorno.indicador.hidden, true, 'no debe bloquear con sondeo periódico');

    const elIndicadorPropio = crearElementoHtmx({ 'hx-indicator': '#ranking-loading' });
    const detailIndicador = { elt: elIndicadorPropio };
    entorno.document.emitir('htmx:beforeRequest', { defaultPrevented: false, detail: detailIndicador });
    await vaciarMicrotareas();
    assert.equal(entorno.indicador.hidden, true, 'no debe bloquear con indicador propio');

    const elSinCarga = crearElementoHtmx({ 'data-no-loading': '' });
    const detailSinCarga = { elt: elSinCarga };
    entorno.document.emitir('htmx:beforeRequest', { defaultPrevented: false, detail: detailSinCarga });
    await vaciarMicrotareas();
    assert.equal(entorno.indicador.hidden, true, 'no debe bloquear con data-no-loading');

    entorno.document.emitir('htmx:afterRequest', { detail: detailSondeo });
    assert.equal(entorno.indicador.hidden, true);
});


function crearFormulario(atributos = {}) {
    return {
        target: '',
        action: atributos.action ?? '/instructor/fichas/7/reporte-asistencia',
        getAttribute(nombre) {
            if (nombre === 'method') return atributos.method ?? 'get';
            return atributos[nombre] ?? null;
        },
        hasAttribute(nombre) { return Object.prototype.hasOwnProperty.call(atributos, nombre); }
    };
}

test('oculta el indicador cuando el formulario termina en una descarga', async () => {
    const entorno = crearEntorno();
    entorno.document.cookie = 'session=x; app_descarga=100';
    entorno.document.emitir('submit', { target: objetivo(null, crearFormulario()), defaultPrevented: false });
    await vaciarMicrotareas();
    entorno.reloj.avanzar(600);
    assert.equal(entorno.indicador.hidden, false);

    entorno.reloj.avanzar(400);
    assert.equal(entorno.indicador.hidden, false, 'sin descarga nueva sigue visible');

    entorno.document.cookie = 'session=x; app_descarga=200';
    entorno.reloj.avanzar(400);
    assert.equal(entorno.indicador.hidden, true);
    assert.equal(entorno.body.getAttribute('aria-busy'), 'false');
    assert.deepEqual(entorno.eventosDespachados, ['app:descarga-iniciada']);
    assert.equal(entorno.reloj.pendientes(), 0, 'no deja temporizadores vivos');
});

test('no muestra el indicador si la descarga llegó antes del retardo', async () => {
    const entorno = crearEntorno();
    entorno.document.emitir('submit', { target: objetivo(null, crearFormulario()), defaultPrevented: false });
    await vaciarMicrotareas();
    entorno.document.cookie = 'app_descarga=300';
    entorno.reloj.avanzar(600);
    assert.equal(entorno.indicador.hidden, true);
    assert.deepEqual(entorno.eventosDespachados, ['app:descarga-iniciada']);
});

test('libera la pantalla si la navegación nunca ocurre', async () => {
    const entorno = crearEntorno();
    entorno.document.emitir('click', {
        target: objetivo(crearEnlace('/instructor/fichas')), button: 0, defaultPrevented: false
    });
    await vaciarMicrotareas();
    entorno.reloj.avanzar(1200);
    assert.equal(entorno.indicador.hidden, false);
    entorno.reloj.avanzar(29999);
    assert.equal(entorno.indicador.hidden, false);
    entorno.reloj.avanzar(1);
    assert.equal(entorno.indicador.hidden, true);
});

test('respeta la cancelación hecha por un controlador posterior en window', async () => {
    const entorno = crearEntorno();
    const evento = { target: objetivo(null, crearFormulario({ method: 'post', action: '/instructor/fichas' })), defaultPrevented: false };
    entorno.document.emitir('submit', evento);
    await vaciarMicrotareas();
    evento.defaultPrevented = true;
    entorno.reloj.avanzar(5000);
    assert.equal(entorno.indicador.hidden, true);
    assert.equal(entorno.reloj.pendientes(), 0);
});

test('omite enlaces y formularios marcados como descarga', async () => {
    const entorno = crearEntorno();
    entorno.document.emitir('submit', {
        target: objetivo(null, crearFormulario({ 'data-descarga': '' })), defaultPrevented: false
    });
    const enlace = crearEnlace('/comite/reporte-coordinacion.xlsx');
    const hasAttribute = enlace.hasAttribute;
    enlace.hasAttribute = (nombre) => nombre === 'data-descarga' || hasAttribute(nombre);
    entorno.document.emitir('click', { target: objetivo(enlace), button: 0, defaultPrevented: false });
    await vaciarMicrotareas();
    entorno.reloj.avanzar(5000);
    assert.equal(entorno.indicador.hidden, true);
});

test('un error o tiempo agotado de HTMX libera el indicador una sola vez', async () => {
    const entorno = crearEntorno();
    const detalleA = {};
    const detalleB = {};
    entorno.document.emitir('htmx:beforeRequest', { defaultPrevented: false, detail: detalleA });
    entorno.document.emitir('htmx:beforeRequest', { defaultPrevented: false, detail: detalleB });
    await vaciarMicrotareas();
    entorno.reloj.avanzar(600);
    assert.equal(entorno.indicador.hidden, false);

    entorno.document.emitir('htmx:afterRequest', { detail: detalleA });
    entorno.document.emitir('htmx:sendError', { detail: detalleA });
    assert.equal(entorno.indicador.hidden, false, 'la misma solicitud no descuenta dos veces');
    entorno.document.emitir('htmx:timeout', { detail: detalleB });
    assert.equal(entorno.indicador.hidden, true);
});

test('el servidor marca toda descarga con la cookie que lee el indicador', () => {
    const script = fs.readFileSync(loadingScriptPath, 'utf8');
    const servidor = fs.readFileSync(path.resolve(__dirname, '../app/startup_infra.py'), 'utf8');
    const nombre = servidor.match(/COOKIE_DESCARGA = '([^']+)'/)[1];
    assert.match(script, new RegExp(`COOKIE_DESCARGA = '${nombre}'`));
});
