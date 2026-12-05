/**
 * Reordenamiento por arrastre y teclado en «Mis fichas».
 *
 * Permite al instructor arrastrar tarjetas (o filas en vista compacta) para
 * ubicar cualquier ficha al principio o en la posición deseada, sincroniza ambas
 * vistas y persiste el orden en el servidor por instructor.
 */
(function (root, factory) {
    if (typeof module === 'object' && module.exports) {
        module.exports = factory();
    } else {
        var api = factory();
        root.DashboardOrden = api;
        if (typeof document !== 'undefined') {
            document.addEventListener('DOMContentLoaded', function () {
                api.initDashboardOrder(document);
            });
        }
    }
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
    'use strict';

    var SELECTOR_INTERACTIVO = 'a, button:not([data-ficha-drag-handle]), input, select, textarea, summary, details, [role="menuitem"]';

    function obtenerIdsEnContenedor(contenedor, selectorItem) {
        if (!contenedor) return [];
        var nodos = contenedor.querySelectorAll(selectorItem);
        var ids = [];
        for (var i = 0; i < nodos.length; i++) {
            var id = parseInt(nodos[i].getAttribute('data-ficha-id'), 10);
            if (!isNaN(id) && id > 0) ids.push(id);
        }
        return ids;
    }

    function arreglosIguales(a, b) {
        if (a.length !== b.length) return false;
        for (var i = 0; i < a.length; i++) {
            if (a[i] !== b[i]) return false;
        }
        return true;
    }

    function aplicarOrdenEnContenedor(contenedor, selectorItem, ordenIds) {
        if (!contenedor || !ordenIds || !ordenIds.length) return;
        var mapa = {};
        var nodos = contenedor.querySelectorAll(selectorItem);
        for (var i = 0; i < nodos.length; i++) {
            var id = parseInt(nodos[i].getAttribute('data-ficha-id'), 10);
            if (!isNaN(id)) mapa[id] = nodos[i];
        }
        for (var j = 0; j < ordenIds.length; j++) {
            var nodo = mapa[ordenIds[j]];
            if (nodo) contenedor.appendChild(nodo);
        }
    }

    function obtenerCsrfToken(doc) {
        var meta = doc.querySelector('meta[name="csrf-token"]');
        return meta ? (meta.getAttribute('content') || '') : '';
    }

    function calcularInsercionAntes(elementoDestino, clientX, clientY, esGrid) {
        var rect = elementoDestino.getBoundingClientRect();
        if (esGrid) {
            var centroY = rect.top + rect.height / 2;
            var centroX = rect.left + rect.width / 2;
            if (Math.abs(clientY - centroY) > rect.height * 0.25) {
                return clientY < centroY;
            }
            return clientX < centroX;
        }
        return clientY < rect.top + rect.height / 2;
    }

    function initDashboardOrder(doc, opciones) {
        doc = doc || (typeof document !== 'undefined' ? document : null);
        if (!doc) return null;
        opciones = opciones || {};

        var grid = doc.getElementById('dashboard-cards-grid');
        if (!grid) return null;

        var compactBody = doc.querySelector('#dashboard-compact-view tbody');
        var resetBtn = doc.getElementById('dashboard-order-reset');
        var statusEl = doc.getElementById('dashboard-order-status');
        var ordenUrl = grid.getAttribute('data-orden-url') || '/fichas/orden';
        var fetchImpl = opciones.fetchImpl || (typeof fetch === 'function' ? fetch.bind(globalThis) : null);
        var reloadImpl = opciones.reloadImpl || function () {
            if (typeof window !== 'undefined' && window.location && typeof window.location.reload === 'function') {
                window.location.reload();
            }
        };

        var ultimoOrdenConfirmado = obtenerIdsEnContenedor(grid, '.card-ficha[data-ficha-id]');
        var elementoArrastrado = null;
        var contenedorActivo = null;
        var ordenAntesDeArrastrar = null;

        function anunciar(mensaje, esError) {
            if (!statusEl) return;
            statusEl.textContent = mensaje || '';
            if (esError) {
                statusEl.classList.remove('sr-only');
                statusEl.classList.add('is-error');
            } else {
                statusEl.classList.add('sr-only');
                statusEl.classList.remove('is-error');
            }
        }

        function sincronizarVistas(desdeContenedor, ordenIds) {
            if (desdeContenedor !== grid) {
                aplicarOrdenEnContenedor(grid, '.card-ficha[data-ficha-id]', ordenIds);
            }
            if (compactBody && desdeContenedor !== compactBody) {
                aplicarOrdenEnContenedor(compactBody, '.compact-ficha-row[data-ficha-id]', ordenIds);
            }
        }

        function guardarOrden(nuevoOrden, codigoMovido) {
            if (!fetchImpl || !nuevoOrden.length) return Promise.resolve(false);
            if (resetBtn) resetBtn.hidden = false;

            return fetchImpl(ordenUrl, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'Accept': 'application/json',
                    'X-CSRFToken': obtenerCsrfToken(doc),
                },
                body: JSON.stringify({ orden: nuevoOrden }),
            })
                .then(function (resp) {
                    if (!resp || !resp.ok) {
                        throw new Error('HTTP ' + (resp ? resp.status : 'error'));
                    }
                    return resp.json();
                })
                .then(function (data) {
                    if (!data || data.ok !== true) {
                        throw new Error((data && data.error) || 'Respuesta inesperada');
                    }
                    ultimoOrdenConfirmado = nuevoOrden.slice();
                    if (codigoMovido) {
                        var pos = nuevoOrden.indexOf(parseInt(codigoMovido.id, 10)) + 1;
                        anunciar('Ficha ' + codigoMovido.codigo + ' movida a la posición ' + pos + ' de ' + nuevoOrden.length + '. Orden guardado.', false);
                    } else {
                        anunciar('Orden de fichas guardado.', false);
                    }
                    return true;
                })
                .catch(function () {
                    // Revertir al último orden confirmado para no mostrar un estado falso.
                    aplicarOrdenEnContenedor(grid, '.card-ficha[data-ficha-id]', ultimoOrdenConfirmado);
                    if (compactBody) {
                        aplicarOrdenEnContenedor(compactBody, '.compact-ficha-row[data-ficha-id]', ultimoOrdenConfirmado);
                    }
                    anunciar('No se pudo guardar el nuevo orden de fichas. Intenta de nuevo.', true);
                    return false;
                });
        }

        function configurarContenedor(contenedor, selectorItem, esGrid) {
            if (!contenedor) return;

            contenedor.addEventListener('dragstart', function (e) {
                var item = e.target && e.target.closest ? e.target.closest(selectorItem) : null;
                if (!item || !contenedor.contains(item)) return;

                if (e.target && e.target.closest && e.target.closest(SELECTOR_INTERACTIVO)) {
                    e.preventDefault();
                    return;
                }

                elementoArrastrado = item;
                contenedorActivo = contenedor;
                ordenAntesDeArrastrar = obtenerIdsEnContenedor(contenedor, selectorItem);
                item.classList.add('is-dragging');
                if (e.dataTransfer) {
                    e.dataTransfer.effectAllowed = 'move';
                    e.dataTransfer.setData('text/plain', item.getAttribute('data-ficha-id') || '');
                }
            });

            contenedor.addEventListener('dragover', function (e) {
                if (!elementoArrastrado || contenedorActivo !== contenedor) return;
                var destino = e.target && e.target.closest ? e.target.closest(selectorItem) : null;
                if (!destino || destino === elementoArrastrado || !contenedor.contains(destino)) return;

                e.preventDefault();
                if (e.dataTransfer) e.dataTransfer.dropEffect = 'move';

                var antes = calcularInsercionAntes(destino, e.clientX || 0, e.clientY || 0, esGrid);
                if (antes) {
                    contenedor.insertBefore(elementoArrastrado, destino);
                } else {
                    contenedor.insertBefore(elementoArrastrado, destino.nextSibling);
                }
            });

            contenedor.addEventListener('drop', function (e) {
                if (!elementoArrastrado || contenedorActivo !== contenedor) return;
                e.preventDefault();
            });

            contenedor.addEventListener('dragend', function () {
                if (!elementoArrastrado || contenedorActivo !== contenedor) return;
                var movido = elementoArrastrado;
                movido.classList.remove('is-dragging');

                var nuevoOrden = obtenerIdsEnContenedor(contenedor, selectorItem);
                var cambio = ordenAntesDeArrastrar && !arreglosIguales(ordenAntesDeArrastrar, nuevoOrden);

                elementoArrastrado = null;
                contenedorActivo = null;
                ordenAntesDeArrastrar = null;

                if (cambio) {
                    sincronizarVistas(contenedor, nuevoOrden);
                    guardarOrden(nuevoOrden, {
                        id: movido.getAttribute('data-ficha-id'),
                        codigo: movido.getAttribute('data-ficha-codigo') || '',
                    });
                }
            });

            // Soporte de teclado sobre el asa de reordenamiento.
            contenedor.addEventListener('keydown', function (e) {
                var handle = e.target && e.target.closest ? e.target.closest('[data-ficha-drag-handle]') : null;
                if (!handle) return;
                var item = handle.closest(selectorItem);
                if (!item || !contenedor.contains(item)) return;

                var items = Array.prototype.slice.call(contenedor.querySelectorAll(selectorItem));
                var idx = items.indexOf(item);
                if (idx === -1) return;

                var nuevoIdx = idx;
                if (e.key === 'ArrowUp' || e.key === 'ArrowLeft') {
                    nuevoIdx = Math.max(0, idx - 1);
                } else if (e.key === 'ArrowDown' || e.key === 'ArrowRight') {
                    nuevoIdx = Math.min(items.length - 1, idx + 1);
                } else if (e.key === 'Home') {
                    nuevoIdx = 0;
                } else if (e.key === 'End') {
                    nuevoIdx = items.length - 1;
                } else {
                    return;
                }

                e.preventDefault();
                if (nuevoIdx === idx) return;

                if (nuevoIdx < idx) {
                    contenedor.insertBefore(item, items[nuevoIdx]);
                } else {
                    contenedor.insertBefore(item, items[nuevoIdx].nextSibling);
                }
                handle.focus();

                var nuevoOrden = obtenerIdsEnContenedor(contenedor, selectorItem);
                sincronizarVistas(contenedor, nuevoOrden);
                guardarOrden(nuevoOrden, {
                    id: item.getAttribute('data-ficha-id'),
                    codigo: item.getAttribute('data-ficha-codigo') || '',
                });
            });
        }

        configurarContenedor(grid, '.card-ficha[data-ficha-id]', true);
        if (compactBody) {
            configurarContenedor(compactBody, '.compact-ficha-row[data-ficha-id]', false);
        }

        if (resetBtn) {
            resetBtn.addEventListener('click', function () {
                if (!fetchImpl) return;
                resetBtn.disabled = true;
                fetchImpl(ordenUrl, {
                    method: 'DELETE',
                    headers: {
                        'Accept': 'application/json',
                        'X-CSRFToken': obtenerCsrfToken(doc),
                    },
                })
                    .then(function (resp) {
                        if (!resp || !resp.ok) throw new Error('HTTP ' + (resp ? resp.status : 'error'));
                        return resp.json();
                    })
                    .then(function (data) {
                        if (!data || data.ok !== true) throw new Error('Error');
                        anunciar('Orden automático restablecido.', false);
                        reloadImpl();
                    })
                    .catch(function () {
                        resetBtn.disabled = false;
                        anunciar('No se pudo restablecer el orden automático.', true);
                    });
            });
        }

        return {
            obtenerOrdenActual: function () {
                return obtenerIdsEnContenedor(grid, '.card-ficha[data-ficha-id]');
            },
            guardarOrden: guardarOrden,
        };
    }

    return {
        initDashboardOrder: initDashboardOrder,
        obtenerIdsEnContenedor: obtenerIdsEnContenedor,
        aplicarOrdenEnContenedor: aplicarOrdenEnContenedor,
        arreglosIguales: arreglosIguales,
    };
});
