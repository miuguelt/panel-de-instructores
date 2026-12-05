(function (host) {
    'use strict';

    /**
     * Calcula el `scrollLeft` adecuado para centrar un enlace activo en el área
     * visible de la barra sin quedar cubierto por el botón sticky derecho.
     */
    function calcularDesplazamientoActivo(params) {
        const navLeft = params.navLeft;
        const navWidth = params.navWidth;
        const scrollLeft = params.scrollLeft;
        const scrollWidth = params.scrollWidth;
        const itemLeft = params.itemLeft;
        const itemWidth = params.itemWidth;
        const stickyRightWidth = params.stickyRightWidth || 0;

        if (!navWidth || scrollWidth <= navWidth) return null;

        const maxScroll = Math.max(0, scrollWidth - navWidth);
        const areaUtil = Math.max(itemWidth, navWidth - stickyRightWidth);
        const relLeft = itemLeft - navLeft;
        const relRight = relLeft + itemWidth;

        if (relLeft >= 8 && relRight <= areaUtil - 8) return null;

        const destino = scrollLeft + relLeft - Math.max(0, (areaUtil - itemWidth) / 2);
        return Math.max(0, Math.min(maxScroll, Math.round(destino)));
    }

    /**
     * Calcula coordenadas `top` y `left` dentro del viewport para posicionar
     * un popover bajo su botón disparador.
     */
    function calcularPosicionPopover(params) {
        const margin = params.margin ?? 12;
        const gap = params.gap ?? 8;
        const trigger = params.triggerRect;
        const vw = params.viewportWidth;
        const vh = params.viewportHeight;
        const pw = params.popWidth;
        const ph = params.popHeight;

        const maxLeft = Math.max(margin, vw - pw - margin);
        const left = Math.max(margin, Math.min(maxLeft, Math.round(trigger.right - pw)));

        let top = Math.round(trigger.bottom + gap);
        if (top + ph > vh - margin) {
            const arriba = Math.round(trigger.top - ph - gap);
            if (arriba >= margin) {
                top = arriba;
            } else {
                top = Math.max(margin, Math.round(vh - ph - margin));
            }
        }
        return { top, left };
    }

    /** Determina si el popover requiere posicionamiento de respaldo por JS. */
    function necesitaAnclajeJs(popover, cssSoportaAnchor) {
        if (!cssSoportaAnchor) return true;
        return Boolean(popover.classList && popover.classList.contains('acciones-mas-popover'));
    }

    /** Actualiza los atributos de desbordamiento horizontal en una barra. */
    function actualizarIndicadoresDesplazamiento(contenedor) {
        if (!contenedor) return;
        const maxScroll = contenedor.scrollWidth - contenedor.clientWidth;
        const tieneIzquierda = maxScroll > 2 && contenedor.scrollLeft > 2;
        const tieneDerecha = maxScroll > 2 && contenedor.scrollLeft < maxScroll - 2;
        contenedor.setAttribute('data-overflow-left', tieneIzquierda ? 'true' : 'false');
        contenedor.setAttribute('data-overflow-right', tieneDerecha ? 'true' : 'false');
    }

    function crearControlador(doc, win) {
        const soportaAnchor = Boolean(
            win && win.CSS && typeof win.CSS.supports === 'function'
            && win.CSS.supports('anchor-name', '--ficha-nav-mas')
        );

        function medirPopoverCerrado(popover) {
            const rectActual = popover.getBoundingClientRect();
            if (rectActual.width > 0 || rectActual.height > 0) {
                return rectActual;
            }
            const estilo = popover.style;
            const prevDisplay = estilo.display;
            const prevVisibility = estilo.visibility;
            const prevPosition = estilo.position;
            const prevInset = estilo.inset;
            const prevMargin = estilo.margin;
            estilo.position = 'fixed';
            estilo.inset = 'auto';
            estilo.margin = '0';
            estilo.visibility = 'hidden';
            estilo.display = popover.classList && popover.classList.contains('ficha-nav-popover')
                ? 'grid'
                : 'flex';
            const medido = popover.getBoundingClientRect();
            estilo.display = prevDisplay;
            estilo.visibility = prevVisibility;
            estilo.position = prevPosition;
            estilo.inset = prevInset;
            estilo.margin = prevMargin;
            return medido;
        }

        function posicionarPopover(popover, trigger, antesDeAbrir) {
            if (!popover || !trigger) return;
            if (!necesitaAnclajeJs(popover, soportaAnchor)) {
                popover.removeAttribute('data-popover-anchored');
                popover.style.removeProperty('top');
                popover.style.removeProperty('left');
                return;
            }
            const popRect = antesDeAbrir ? medirPopoverCerrado(popover) : popover.getBoundingClientRect();
            const pos = calcularPosicionPopover({
                triggerRect: trigger.getBoundingClientRect(),
                popWidth: popRect.width || 240,
                popHeight: popRect.height || 200,
                viewportWidth: win.innerWidth,
                viewportHeight: win.innerHeight,
            });
            popover.setAttribute('data-popover-anchored', 'true');
            popover.style.top = pos.top + 'px';
            popover.style.left = pos.left + 'px';
        }

        function centrarModuloActivoFicha(nav) {
            if (!nav) return;
            const activo = nav.querySelector('a.is-active');
            if (!activo) {
                actualizarIndicadoresDesplazamiento(nav);
                return;
            }
            const botonMas = nav.querySelector('.ficha-nav-more');
            const destino = calcularDesplazamientoActivo({
                navLeft: nav.getBoundingClientRect().left,
                navWidth: nav.clientWidth,
                scrollLeft: nav.scrollLeft,
                scrollWidth: nav.scrollWidth,
                itemLeft: activo.getBoundingClientRect().left,
                itemWidth: activo.getBoundingClientRect().width,
                stickyRightWidth: botonMas ? botonMas.getBoundingClientRect().width : 0,
            });
            if (destino !== null) {
                if (typeof nav.scrollTo === 'function') {
                    nav.scrollTo({ left: destino, behavior: 'instant' });
                } else {
                    nav.scrollLeft = destino;
                }
            }
            actualizarIndicadoresDesplazamiento(nav);
        }

        function vincularPopover(popover) {
            if (!popover || popover.dataset.menuPopoverInit === 'true') return;
            popover.dataset.menuPopoverInit = 'true';
            popover.addEventListener('beforetoggle', function (evento) {
                if (evento.newState !== 'open') return;
                const trigger = doc.querySelector('[popovertarget="' + popover.id + '"]');
                if (trigger) {
                    trigger.setAttribute('aria-expanded', 'true');
                    posicionarPopover(popover, trigger, true);
                }
            });
            popover.addEventListener('toggle', function (evento) {
                const trigger = doc.querySelector('[popovertarget="' + popover.id + '"]');
                const abierto = evento.newState === 'open'
                    || (typeof popover.matches === 'function' && popover.matches(':popover-open'));
                if (trigger) {
                    trigger.setAttribute('aria-expanded', abierto ? 'true' : 'false');
                }
                if (abierto && trigger) {
                    posicionarPopover(popover, trigger, false);
                } else {
                    popover.removeAttribute('data-popover-anchored');
                    popover.style.removeProperty('top');
                    popover.style.removeProperty('left');
                }
            });
        }

        function vincularBarra(barra, centrar) {
            if (!barra) return;
            if (barra.dataset.menuScrollInit !== 'true') {
                barra.dataset.menuScrollInit = 'true';
                barra.addEventListener('scroll', function () {
                    actualizarIndicadoresDesplazamiento(barra);
                }, { passive: true });
            }
            if (centrar) {
                centrarModuloActivoFicha(barra);
            } else {
                actualizarIndicadoresDesplazamiento(barra);
            }
        }

        function reposicionarAbiertos() {
            doc.querySelectorAll('[popover][data-popover-anchored="true"]').forEach(function (popover) {
                const abierto = typeof popover.matches === 'function' && popover.matches(':popover-open');
                if (!abierto) return;
                const trigger = doc.querySelector('[popovertarget="' + popover.id + '"]');
                if (trigger) posicionarPopover(popover, trigger);
            });
        }

        function sincronizar() {
            doc.querySelectorAll('[popover][id]').forEach(vincularPopover);
            vincularBarra(doc.querySelector('.ficha-nav'), true);
            vincularBarra(doc.querySelector('.nav-primary'), false);
        }

        if (win && typeof win.addEventListener === 'function') {
            win.addEventListener('resize', function () {
                actualizarIndicadoresDesplazamiento(doc.querySelector('.ficha-nav'));
                actualizarIndicadoresDesplazamiento(doc.querySelector('.nav-primary'));
                reposicionarAbiertos();
            }, { passive: true });
        }

        return {
            sincronizar,
            posicionarPopover,
            centrarModuloActivoFicha,
        };
    }

    if (typeof module !== 'undefined' && module.exports) {
        module.exports = {
            calcularDesplazamientoActivo,
            calcularPosicionPopover,
            necesitaAnclajeJs,
            actualizarIndicadoresDesplazamiento,
            crearControlador,
        };
    }

    if (host.document) {
        const controlador = crearControlador(host.document, host);
        host.ADSO_MENU = controlador;
        if (host.document.readyState === 'loading') {
            host.document.addEventListener('DOMContentLoaded', controlador.sincronizar, { once: true });
        } else {
            controlador.sincronizar();
        }
    }
})(globalThis);
