(function () {
    const indicador = document.getElementById('app-loading-overlay');
    if (!indicador) return;

    // Delays before the blocking overlay appears. Fast navigations (the common
    // case) only show the thin progress bar from base-runtime.js, so the page
    // never flashes a full-screen "loading" card for a 200 ms response.
    const RETARDO_NAVEGACION_MS = 1200;
    const RETARDO_FORMULARIO_MS = 600;
    const RETARDO_HTMX_MS = 600;
    // Watchdog: if the page is still here after this long, the action did not
    // navigate (cancelled "leave page?" dialog, blocked request...). Unblock.
    const TIEMPO_MAXIMO_MS = 30000;
    // Polling interval for the download cookie set by the server
    // (app/startup_infra.py, COOKIE_DESCARGA).
    const INTERVALO_DESCARGA_MS = 400;
    const COOKIE_DESCARGA = 'app_descarga';

    let solicitudesHtmxActivas = 0;
    let temporizador = null;
    let vigilancia = null;
    let sondeoDescarga = null;
    let marcaDescargaInicial = null;

    function leerMarcaDescarga() {
        let cookies = '';
        try {
            cookies = typeof document.cookie === 'string' ? document.cookie : '';
        } catch (error) {
            return '';
        }
        const prefijo = COOKIE_DESCARGA + '=';
        const par = cookies.split(';').map(function (parte) { return parte.trim(); })
            .find(function (parte) { return parte.startsWith(prefijo); });
        return par ? par.slice(prefijo.length) : '';
    }

    function descargaIniciada() {
        return marcaDescargaInicial !== null && leerMarcaDescarga() !== marcaDescargaInicial;
    }

    function cancelarTemporizador() {
        if (temporizador !== null) {
            clearTimeout(temporizador);
            temporizador = null;
        }
    }

    function detenerVigilancia() {
        if (vigilancia !== null) {
            clearTimeout(vigilancia);
            vigilancia = null;
        }
        if (sondeoDescarga !== null) {
            clearTimeout(sondeoDescarga);
            sondeoDescarga = null;
        }
    }

    function notificarDescarga() {
        if (typeof document.dispatchEvent !== 'function' || typeof CustomEvent !== 'function') return;
        document.dispatchEvent(new CustomEvent('app:descarga-iniciada'));
    }

    function revisarDescarga() {
        sondeoDescarga = null;
        if (indicador.hidden) return;
        if (descargaIniciada()) {
            notificarDescarga();
            ocultarIndicador();
            return;
        }
        sondeoDescarga = setTimeout(revisarDescarga, INTERVALO_DESCARGA_MS);
    }

    function alAgotarTiempo() {
        vigilancia = null;
        solicitudesHtmxActivas = 0;
        ocultarIndicador();
    }

    function mostrarIndicador() {
        temporizador = null;
        if (descargaIniciada()) {
            notificarDescarga();
            marcaDescargaInicial = null;
            return;
        }
        indicador.hidden = false;
        indicador.setAttribute('aria-hidden', 'false');
        document.body.setAttribute('aria-busy', 'true');
        detenerVigilancia();
        vigilancia = setTimeout(alAgotarTiempo, TIEMPO_MAXIMO_MS);
        if (marcaDescargaInicial !== null) {
            sondeoDescarga = setTimeout(revisarDescarga, INTERVALO_DESCARGA_MS);
        }
    }

    function ocultarIndicador() {
        cancelarTemporizador();
        detenerVigilancia();
        marcaDescargaInicial = null;
        indicador.hidden = true;
        indicador.setAttribute('aria-hidden', 'true');
        document.body.setAttribute('aria-busy', 'false');
    }

    function mostrarTrasRetardo(retardoMs, evento) {
        if (!indicador.hidden || temporizador !== null) return;
        if (retardoMs <= 0) {
            mostrarIndicador();
            return;
        }
        temporizador = setTimeout(function () {
            // A handler that ran after ours (for instance on window) may have
            // cancelled the event and handled it with fetch: nothing unloads.
            if (evento && evento.defaultPrevented) {
                temporizador = null;
                marcaDescargaInicial = null;
                return;
            }
            mostrarIndicador();
        }, retardoMs);
    }

    function retardoPara(elemento, retardoPorDefecto) {
        const valor = elemento && typeof elemento.getAttribute === 'function'
            ? elemento.getAttribute('data-loading')
            : null;
        return valor === 'inmediato' ? 0 : retardoPorDefecto;
    }

    function esDestinoInterno(url) {
        let destino;
        try {
            destino = new URL(url, window.location.href);
        } catch (error) {
            return false;
        }

        if (destino.origin !== window.location.origin) return false;
        if (destino.hash && destino.pathname === window.location.pathname
            && destino.search === window.location.search) return false;
        const ruta = destino.pathname;
        return !ruta.includes('/descargar')
            && !/\/archivo(?:\/|$)/.test(ruta)
            && !ruta.includes('/logout')
            && !ruta.includes('/exportar')
            && !ruta.includes('/plantilla');
    }

    function debeIndicarEnlace(evento, enlace) {
        if (!enlace || evento.defaultPrevented || evento.button !== 0) return false;
        if (evento.ctrlKey || evento.metaKey || evento.shiftKey || evento.altKey) return false;
        if (enlace.target && enlace.target !== '_self') return false;
        if (enlace.hasAttribute('download') || enlace.hasAttribute('data-no-loading')) return false;
        if (enlace.hasAttribute('data-descarga')) return false;
        if (enlace.getAttribute('hx-boost') === 'false') return false;

        const href = enlace.getAttribute('href');
        if (!href || href.startsWith('#') || /^(?:javascript|data|vbscript):/i.test(href)) return false;
        return esDestinoInterno(enlace.href);
    }

    function debeIndicarFormulario(evento, formulario) {
        if (!formulario || evento.defaultPrevented) return false;
        if (formulario.target && formulario.target !== '_self') return false;
        if (formulario.getAttribute('method')?.toLowerCase() === 'dialog') return false;
        if (formulario.hasAttribute('data-no-loading')) return false;
        if (formulario.hasAttribute('data-descarga')) return false;
        if (formulario.getAttribute('hx-boost') === 'false') return false;
        return esDestinoInterno(formulario.action || window.location.href);
    }

    function debeIndicarHtmx(evento) {
        if (!evento || evento.defaultPrevented) return false;
        const elemento = evento.detail?.elt || evento.target;
        if (!elemento || typeof elemento.getAttribute !== 'function') return true;

        if (elemento.hasAttribute('data-no-loading')) return false;
        if (elemento.getAttribute('hx-boost') === 'false') return false;
        if (elemento.hasAttribute('hx-indicator')) return false;
        const trigger = elemento.getAttribute('hx-trigger') || '';
        if (/\bevery\b/i.test(trigger)) return false;
        if (typeof elemento.closest === 'function') {
            const ancestroExcluido = elemento.closest('[data-no-loading], [hx-indicator], [hx-trigger*="every"]');
            if (ancestroExcluido) return false;
        }
        return true;
    }

    function programarIndicador(evento, elemento, retardoPorDefecto) {
        // Snapshot the download cookie now: the response may arrive (and set
        // it) before the overlay delay expires.
        const marca = leerMarcaDescarga();
        // Wait one microtask so later handlers can still cancel the event.
        queueMicrotask(function () {
            if (evento.defaultPrevented) return;
            if (indicador.hidden && temporizador === null) marcaDescargaInicial = marca;
            mostrarTrasRetardo(retardoPara(elemento, retardoPorDefecto), evento);
        });
    }

    function alHacerClic(evento) {
        const enlace = evento.target?.closest?.('a[href]');
        if (debeIndicarEnlace(evento, enlace)) programarIndicador(evento, enlace, RETARDO_NAVEGACION_MS);
    }

    function alEnviarFormulario(evento) {
        const formulario = evento.target?.closest?.('form');
        if (debeIndicarFormulario(evento, formulario)) {
            programarIndicador(evento, formulario, RETARDO_FORMULARIO_MS);
        }
    }

    function alIniciarSolicitudHtmx(evento) {
        queueMicrotask(function () {
            if (!debeIndicarHtmx(evento)) return;
            if (evento.detail && typeof evento.detail === 'object') {
                evento.detail._indicaCarga = true;
            }
            solicitudesHtmxActivas += 1;
            mostrarTrasRetardo(retardoPara(evento.detail?.elt, RETARDO_HTMX_MS), null);
        });
    }

    function alFinalizarSolicitudHtmx(evento) {
        if (evento && evento.detail && typeof evento.detail === 'object' && !evento.detail._indicaCarga) {
            return;
        }
        if (evento && evento.detail && typeof evento.detail === 'object') {
            // Count each request once even if several end events fire for it.
            evento.detail._indicaCarga = false;
        }
        solicitudesHtmxActivas = Math.max(0, solicitudesHtmxActivas - 1);
        if (solicitudesHtmxActivas === 0) ocultarIndicador();
    }

    function alVolverAPagina() {
        solicitudesHtmxActivas = 0;
        ocultarIndicador();
    }

    function alSalirDePagina() {
        cancelarTemporizador();
        detenerVigilancia();
    }

    window.ADSO_CARGA = { ocultar: alVolverAPagina };

    document.addEventListener('click', alHacerClic);
    document.addEventListener('submit', alEnviarFormulario);
    document.addEventListener('htmx:beforeRequest', alIniciarSolicitudHtmx);
    document.addEventListener('htmx:afterRequest', alFinalizarSolicitudHtmx);
    document.addEventListener('htmx:sendError', alFinalizarSolicitudHtmx);
    document.addEventListener('htmx:timeout', alFinalizarSolicitudHtmx);
    window.addEventListener('pageshow', alVolverAPagina);
    window.addEventListener('pagehide', alSalirDePagina);

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', ocultarIndicador, { once: true });
    } else {
        ocultarIndicador();
    }
})();
