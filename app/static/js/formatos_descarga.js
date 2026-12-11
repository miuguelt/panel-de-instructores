(function () {
    'use strict';

    const OVERLAY_ID = 'app-loading-overlay';
    const TIMEOUT_PREPARACION_MS = 90000;

    function obtenerTokenCsrf() {
        const meta = document.querySelector('meta[name="csrf-token"]');
        return meta ? meta.getAttribute('content') || '' : '';
    }

    function obtenerEstadoOverlay() {
        const overlay = document.getElementById(OVERLAY_ID);
        if (!overlay) return null;
        return {
            overlay,
            titulo: overlay.querySelector('.app-loading-title'),
            mensaje: overlay.querySelector('.app-loading-message'),
        };
    }

    function mostrarTestigo(tituloTexto, mensajeTexto) {
        const estado = obtenerEstadoOverlay();
        if (!estado) return null;

        const tituloPrevio = estado.titulo ? estado.titulo.textContent : '';
        const mensajePrevio = estado.mensaje ? estado.mensaje.textContent : '';

        if (estado.titulo) estado.titulo.textContent = tituloTexto;
        if (estado.mensaje) estado.mensaje.textContent = mensajeTexto;

        estado.overlay.hidden = false;
        estado.overlay.setAttribute('aria-hidden', 'false');
        document.body.setAttribute('aria-busy', 'true');

        return function restaurar() {
            estado.overlay.hidden = true;
            estado.overlay.setAttribute('aria-hidden', 'true');
            document.body.setAttribute('aria-busy', 'false');
            if (estado.titulo) estado.titulo.textContent = tituloPrevio;
            if (estado.mensaje) estado.mensaje.textContent = mensajePrevio;
        };
    }

    function activarBotonCargando(enlace) {
        if (!enlace.dataset.htmlOriginal) {
            enlace.dataset.htmlOriginal = enlace.innerHTML;
        }
        enlace.dataset.zipCargando = '1';
        enlace.setAttribute('aria-busy', 'true');
        enlace.classList.add('is-loading');
        enlace.innerHTML =
            '<span class="formato-btn-spinner" aria-hidden="true"></span>' +
            '<span>Preparando ZIP...</span>';
    }

    function restaurarBoton(enlace) {
        delete enlace.dataset.zipCargando;
        enlace.removeAttribute('aria-busy');
        enlace.classList.remove('is-loading');
        if (enlace.dataset.htmlOriginal) {
            enlace.innerHTML = enlace.dataset.htmlOriginal;
        }
        if (window.ADSO_ICONOS) {
            window.ADSO_ICONOS.dibujar();
        } else if (window.lucide && typeof window.lucide.createIcons === 'function') {
            window.lucide.createIcons();
        }
    }

    function limpiarAvisoEstado(enlace) {
        const contenedor =
            enlace.closest('.formato-card') ||
            enlace.closest('td') ||
            enlace.parentElement;
        if (!contenedor) return;
        const aviso = contenedor.querySelector('.formato-zip-aviso');
        if (aviso) aviso.remove();
    }

    function mostrarAvisoEstado(enlace, texto, esError) {
        const contenedor =
            enlace.closest('.formato-card') ||
            enlace.closest('td') ||
            enlace.parentElement;
        if (!contenedor) return;

        let aviso = contenedor.querySelector('.formato-zip-aviso');
        if (!aviso) {
            aviso = document.createElement('p');
            aviso.className = 'formato-zip-aviso';
            const acciones = enlace.closest('.formato-card-actions');
            if (acciones && acciones.parentElement === contenedor) {
                acciones.insertAdjacentElement('afterend', aviso);
            } else {
                contenedor.appendChild(aviso);
            }
        }
        aviso.setAttribute('role', esError ? 'alert' : 'status');
        aviso.classList.toggle('is-error', Boolean(esError));
        aviso.textContent = texto;
    }

    function iniciarDescargaArchivo(url) {
        const enlace = document.createElement('a');
        enlace.href = url;
        enlace.setAttribute('data-no-loading', '');
        enlace.style.display = 'none';
        document.body.appendChild(enlace);
        enlace.click();
        enlace.remove();
    }

    async function manejarClicDescargaZip(evento) {
        const enlace = evento.target && evento.target.closest
            ? evento.target.closest('a[data-zip-preparar-url]')
            : null;
        if (!enlace) return;
        if (evento.button !== 0 || evento.ctrlKey || evento.metaKey || evento.shiftKey || evento.altKey) {
            return;
        }

        evento.preventDefault();
        if (enlace.dataset.zipCargando === '1') return;

        const prepararUrl = enlace.getAttribute('data-zip-preparar-url');
        if (!prepararUrl) return;

        const nombreFicha = enlace.getAttribute('data-zip-ficha') || '';
        const tituloTestigo = nombreFicha
            ? 'Generando paquete ZIP · Ficha ' + nombreFicha
            : 'Generando paquete ZIP';
        const mensajeTestigo =
            'Estamos preparando las hojas de control. Por favor espera un momento con paciencia; ' +
            'la descarga iniciará automáticamente.';

        limpiarAvisoEstado(enlace);
        activarBotonCargando(enlace);
        const restaurarOverlay = mostrarTestigo(tituloTestigo, mensajeTestigo);
        const controlador = typeof AbortController === 'function' ? new AbortController() : null;
        const temporizador = controlador
            ? setTimeout(function () { controlador.abort(); }, TIMEOUT_PREPARACION_MS)
            : null;

        try {
            const opciones = {
                method: 'POST',
                credentials: 'same-origin',
                headers: {
                    'X-CSRFToken': obtenerTokenCsrf(),
                    'X-Requested-With': 'XMLHttpRequest',
                    'Accept': 'application/json',
                },
            };
            if (controlador) opciones.signal = controlador.signal;

            const respuesta = await fetch(prepararUrl, opciones);
            const tipoContenido = (respuesta.headers.get('content-type') || '').toLowerCase();

            if (respuesta.redirected || !tipoContenido.includes('application/json')) {
                throw new Error('Tu sesión expiró o el servidor no respondió correctamente. Recarga la página e inténtalo de nuevo.');
            }

            let datos = null;
            try {
                datos = await respuesta.json();
            } catch (_) {
                datos = null;
            }

            if (!respuesta.ok || !datos || !datos.ok || !datos.url_descarga) {
                const detalle = (datos && (datos.error || datos.message))
                    ? (datos.error || datos.message)
                    : 'No fue posible preparar el paquete ZIP. Intenta de nuevo.';
                throw new Error(detalle);
            }

            if (restaurarOverlay) restaurarOverlay();
            restaurarBoton(enlace);
            mostrarAvisoEstado(
                enlace,
                datos.desde_cache
                    ? 'Paquete listo desde caché. Iniciando descarga...'
                    : 'Paquete generado. Iniciando descarga...',
                false
            );
            iniciarDescargaArchivo(datos.url_descarga);
        } catch (error) {
            if (restaurarOverlay) restaurarOverlay();
            restaurarBoton(enlace);
            const mensaje = error && error.name === 'AbortError'
                ? 'La preparación del paquete ZIP tardó más de lo esperado. Intenta nuevamente.'
                : (error && error.message
                    ? error.message
                    : 'Ocurrió un error al generar el paquete ZIP.');
            mostrarAvisoEstado(enlace, mensaje, true);
        } finally {
            if (temporizador !== null) clearTimeout(temporizador);
        }
    }

    document.addEventListener('click', manejarClicDescargaZip);
})();
