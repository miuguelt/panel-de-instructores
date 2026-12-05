const assert = require('node:assert/strict');
const test = require('node:test');

const {
    calcularDesplazamientoActivo,
    calcularPosicionPopover,
    necesitaAnclajeJs,
    actualizarIndicadoresDesplazamiento,
    crearControlador,
} = require('../app/static/js/menu-navegacion.js');

test('calcularDesplazamientoActivo devuelve null cuando no hay desbordamiento o el elemento ya es visible', () => {
    assert.equal(calcularDesplazamientoActivo({
        navLeft: 0, navWidth: 800, scrollLeft: 0, scrollWidth: 800,
        itemLeft: 40, itemWidth: 100, stickyRightWidth: 120,
    }), null);

    assert.equal(calcularDesplazamientoActivo({
        navLeft: 0, navWidth: 400, scrollLeft: 0, scrollWidth: 800,
        itemLeft: 40, itemWidth: 100, stickyRightWidth: 80,
    }), null);
});

test('calcularDesplazamientoActivo centra el módulo oculto descontando el botón sticky derecho', () => {
    const scroll = calcularDesplazamientoActivo({
        navLeft: 10, navWidth: 360, scrollLeft: 0, scrollWidth: 860,
        itemLeft: 420, itemWidth: 110, stickyRightWidth: 60,
    });
    assert.equal(scroll, 315);

    assert.equal(calcularDesplazamientoActivo({
        navLeft: 0, navWidth: 360, scrollLeft: 400, scrollWidth: 860,
        itemLeft: -350, itemWidth: 90, stickyRightWidth: 60,
    }), 0);
    assert.equal(calcularDesplazamientoActivo({
        navLeft: 0, navWidth: 360, scrollLeft: 0, scrollWidth: 860,
        itemLeft: 900, itemWidth: 100, stickyRightWidth: 60,
    }), 500);
});

test('calcularPosicionPopover alinea bajo el disparador y se mantiene dentro del viewport', () => {
    const posAbajo = calcularPosicionPopover({
        triggerRect: { top: 10, bottom: 54, right: 380 },
        popWidth: 280, popHeight: 180,
        viewportWidth: 390, viewportHeight: 800,
    });
    assert.deepEqual(posAbajo, { top: 62, left: 98 });

    const posArriba = calcularPosicionPopover({
        triggerRect: { top: 700, bottom: 744, right: 200 },
        popWidth: 260, popHeight: 160,
        viewportWidth: 1280, viewportHeight: 800,
    });
    assert.deepEqual(posArriba, { top: 532, left: 12 });

    const posClamped = calcularPosicionPopover({
        triggerRect: { top: 80, bottom: 124, right: 500 },
        popWidth: 240, popHeight: 300,
        viewportWidth: 1000, viewportHeight: 360,
    });
    assert.deepEqual(posClamped, { top: 48, left: 260 });
});

test('necesitaAnclajeJs distingue navegadores sin anchor-name y .acciones-mas-popover', () => {
    assert.equal(necesitaAnclajeJs({ classList: { contains: () => false } }, false), true);
    assert.equal(necesitaAnclajeJs({ classList: { contains: () => false } }, true), false);
    assert.equal(necesitaAnclajeJs({ classList: { contains: c => c === 'acciones-mas-popover' } }, true), true);
});

test('actualizarIndicadoresDesplazamiento marca izquierda y derecha según el scroll real', () => {
    const attrs = new Map();
    const el = {
        scrollLeft: 0,
        scrollWidth: 600,
        clientWidth: 300,
        setAttribute(k, v) { attrs.set(k, v); },
    };
    actualizarIndicadoresDesplazamiento(el);
    assert.equal(attrs.get('data-overflow-left'), 'false');
    assert.equal(attrs.get('data-overflow-right'), 'true');

    el.scrollLeft = 100;
    actualizarIndicadoresDesplazamiento(el);
    assert.equal(attrs.get('data-overflow-left'), 'true');
    assert.equal(attrs.get('data-overflow-right'), 'true');

    el.scrollLeft = 300;
    actualizarIndicadoresDesplazamiento(el);
    assert.equal(attrs.get('data-overflow-left'), 'true');
    assert.equal(attrs.get('data-overflow-right'), 'false');

    actualizarIndicadoresDesplazamiento(null);
});

test('crearControlador sincroniza aria-expanded, ancla popovers y reacciona a resize', () => {
    const winListeners = new Map();
    const popListeners = new Map();
    const popAttrs = new Map();
    const triggerAttrs = new Map();
    const navAttrs = new Map();
    const popStyles = new Map();

    const trigger = {
        setAttribute(k, v) { triggerAttrs.set(k, v); },
        getBoundingClientRect() { return { top: 10, bottom: 54, right: 360, width: 44 }; },
    };
    let popoverAbierto = false;
    const popover = {
        id: 'acciones-prueba',
        dataset: {},
        classList: { contains: c => c === 'acciones-mas-popover' },
        style: {
            setProperty(k, v) { popStyles.set(k, v); },
            removeProperty(k) { popStyles.delete(k); },
            set top(v) { popStyles.set('top', v); },
            set left(v) { popStyles.set('left', v); },
        },
        matches() { return popoverAbierto; },
        setAttribute(k, v) { popAttrs.set(k, v); },
        removeAttribute(k) { popAttrs.delete(k); },
        getBoundingClientRect() { return { width: 220, height: 140 }; },
        addEventListener(name, cb) { popListeners.set(name, cb); },
    };
    const activo = {
        getBoundingClientRect() { return { left: 450, width: 100 }; },
    };
    const botonMas = {
        getBoundingClientRect() { return { width: 60 }; },
    };
    const navListeners = new Map();
    const fichaNav = {
        dataset: {},
        scrollLeft: 0,
        scrollWidth: 800,
        clientWidth: 360,
        querySelector(sel) {
            if (sel === 'a.is-active') return activo;
            if (sel === '.ficha-nav-more') return botonMas;
            return null;
        },
        getBoundingClientRect() { return { left: 0 }; },
        setAttribute(k, v) { navAttrs.set(k, v); },
        addEventListener(name, cb) { navListeners.set(name, cb); },
    };
    const doc = {
        querySelectorAll(sel) {
            if (sel === '[popover][id]') return [popover];
            if (sel === '[popover][data-popover-anchored="true"]') {
                return popAttrs.get('data-popover-anchored') === 'true' ? [popover] : [];
            }
            return [];
        },
        querySelector(sel) {
            if (sel === '[popovertarget="acciones-prueba"]') return trigger;
            if (sel === '.ficha-nav') return fichaNav;
            return null;
        },
    };
    const win = {
        innerWidth: 390,
        innerHeight: 800,
        CSS: { supports: () => true },
        addEventListener(name, cb) { winListeners.set(name, cb); },
    };

    const ctrl = crearControlador(doc, win);
    ctrl.sincronizar();

    assert.ok(fichaNav.scrollLeft > 0);
    assert.equal(navAttrs.get('data-overflow-left'), 'true');

    popoverAbierto = true;
    popListeners.get('toggle')({ newState: 'open' });
    assert.equal(triggerAttrs.get('aria-expanded'), 'true');
    assert.equal(popAttrs.get('data-popover-anchored'), 'true');
    assert.equal(popStyles.get('top'), '62px');

    win.innerWidth = 320;
    winListeners.get('resize')();
    assert.equal(popStyles.get('left'), '88px');

    fichaNav.scrollLeft = 440;
    navListeners.get('scroll')();
    assert.equal(navAttrs.get('data-overflow-right'), 'false');

    popoverAbierto = false;
    popListeners.get('toggle')({ newState: 'closed' });
    assert.equal(triggerAttrs.get('aria-expanded'), 'false');
    assert.equal(popAttrs.has('data-popover-anchored'), false);
});

test('beforetoggle posiciona popovers cerrados antes del primer pintado y usa scrollTo instantáneo', () => {
    const popListeners = new Map();
    const popAttrs = new Map();
    const triggerAttrs = new Map();
    const popStyles = new Map();
    const scrollCalls = [];

    const trigger = {
        setAttribute(k, v) { triggerAttrs.set(k, v); },
        getBoundingClientRect() { return { top: 20, bottom: 64, right: 370, width: 44 }; },
    };
    const popover = {
        id: 'acciones-antes-pintar',
        dataset: {},
        classList: { contains: c => c === 'acciones-mas-popover' },
        style: {
            setProperty(k, v) { popStyles.set(k, v); },
            removeProperty(k) { popStyles.delete(k); },
            set top(v) { popStyles.set('top', v); },
            set left(v) { popStyles.set('left', v); },
            set display(v) { popStyles.set('display', v); },
            get display() { return popStyles.get('display') || ''; },
            set visibility(v) { popStyles.set('visibility', v); },
            get visibility() { return popStyles.get('visibility') || ''; },
            set position(v) { popStyles.set('position', v); },
            get position() { return popStyles.get('position') || ''; },
            set inset(v) { popStyles.set('inset', v); },
            get inset() { return popStyles.get('inset') || ''; },
            set margin(v) { popStyles.set('margin', v); },
            get margin() { return popStyles.get('margin') || ''; },
        },
        matches() { return false; },
        setAttribute(k, v) { popAttrs.set(k, v); },
        removeAttribute(k) { popAttrs.delete(k); },
        getBoundingClientRect() {
            return popStyles.get('display') ? { width: 220, height: 140 } : { width: 0, height: 0 };
        },
        addEventListener(name, cb) { popListeners.set(name, cb); },
    };
    const fichaNav = {
        dataset: {},
        scrollLeft: 0,
        scrollWidth: 800,
        clientWidth: 360,
        scrollTo(opts) { scrollCalls.push(opts); this.scrollLeft = opts.left; },
        querySelector(sel) {
            if (sel === 'a.is-active') return { getBoundingClientRect: () => ({ left: 450, width: 100 }) };
            if (sel === '.ficha-nav-more') return { getBoundingClientRect: () => ({ width: 60 }) };
            return null;
        },
        getBoundingClientRect() { return { left: 0 }; },
        setAttribute() {},
        addEventListener() {},
    };
    const doc = {
        querySelectorAll(sel) { return sel === '[popover][id]' ? [popover] : []; },
        querySelector(sel) {
            if (sel === '[popovertarget="acciones-antes-pintar"]') return trigger;
            if (sel === '.ficha-nav') return fichaNav;
            return null;
        },
    };
    const win = {
        innerWidth: 390,
        innerHeight: 800,
        CSS: { supports: () => true },
        addEventListener() {},
    };

    const ctrl = crearControlador(doc, win);
    ctrl.sincronizar();

    assert.equal(scrollCalls.length, 1);
    assert.equal(scrollCalls[0].behavior, 'instant');

    popListeners.get('beforetoggle')({ newState: 'open' });
    assert.equal(triggerAttrs.get('aria-expanded'), 'true');
    assert.equal(popAttrs.get('data-popover-anchored'), 'true');
    assert.equal(popStyles.get('top'), '72px');
    assert.equal(popStyles.get('left'), '150px');
    assert.equal(popStyles.get('display'), '');
    assert.equal(popStyles.get('visibility'), '');
});
