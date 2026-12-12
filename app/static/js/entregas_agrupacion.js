(function (root) {
    'use strict';

    function normalizarTexto(valor) {
        return String(valor || '')
            .normalize('NFD')
            .replace(/[\u0300-\u036f]/g, '')
            .toLowerCase()
            .trim();
    }

    function evaluarVisibilidadElemento(grupoElemento, textoElemento, filtroActivo, consultaNormalizada) {
        var coincideGrupo = filtroActivo === 'todos' || grupoElemento === filtroActivo;
        var coincideTexto = !consultaNormalizada || normalizarTexto(textoElemento).indexOf(consultaNormalizada) !== -1;
        return coincideGrupo && coincideTexto;
    }

    function filtrarTarjetasEntregas(params) {
        var filtro = (params && params.filtro) || 'todos';
        var consultaNormalizada = normalizarTexto(params && params.consulta);
        var items = (params && params.items) || [];
        var gruposConteo = {};
        var visibles = 0;

        items.forEach(function (item) {
            var visible = evaluarVisibilidadElemento(
                item.grupo,
                item.texto,
                filtro,
                consultaNormalizada
            );
            item.visible = visible;
            if (visible) {
                visibles += 1;
                gruposConteo[item.grupo] = (gruposConteo[item.grupo] || 0) + 1;
            }
        });

        return {
            totalVisibles: visibles,
            hayFiltroActivo: filtro !== 'todos' || consultaNormalizada.length > 0,
            conteoPorGrupo: gruposConteo
        };
    }

    function initEntregasAgrupacion(doc) {
        var documento = doc || (typeof document !== 'undefined' ? document : null);
        if (!documento) return;

        var toolbar = documento.querySelector('[data-entregas-toolbar]');
        var gruposLista = documento.querySelector('[data-entregas-grupos-lista]');
        if (!toolbar || !gruposLista) return;
        if (toolbar.dataset.entregasInit === 'true') return;
        toolbar.dataset.entregasInit = 'true';

        var chips = Array.prototype.slice.call(toolbar.querySelectorAll('[data-entregas-chip]'));
        var busqueda = toolbar.querySelector('[data-entregas-busqueda]');
        var botonReset = toolbar.querySelector('[data-entregas-reset]');
        var estadoVacio = documento.querySelector('[data-entregas-vacio]');
        var botonResetVacio = documento.querySelector('[data-entregas-reset-vacio]');
        var grupos = Array.prototype.slice.call(gruposLista.querySelectorAll('[data-entregas-grupo]'));
        var filtroActivo = 'todos';

        function actualizarVista() {
            var cards = Array.prototype.slice.call(gruposLista.querySelectorAll('[data-entrega-item]'));
            var modeloItems = cards.map(function (card) {
                return {
                    el: card,
                    grupo: card.getAttribute('data-grupo-estado') || '',
                    texto: card.getAttribute('data-aprendiz-texto') || '',
                    visible: true
                };
            });

            var resultado = filtrarTarjetasEntregas({
                filtro: filtroActivo,
                consulta: busqueda ? busqueda.value : '',
                items: modeloItems
            });

            modeloItems.forEach(function (item) {
                item.el.hidden = !item.visible;
            });

            grupos.forEach(function (grupoEl) {
                var clave = grupoEl.getAttribute('data-entregas-grupo') || '';
                var visiblesGrupo = resultado.conteoPorGrupo[clave] || 0;
                grupoEl.hidden = visiblesGrupo === 0;
                if (resultado.hayFiltroActivo && visiblesGrupo > 0) {
                    grupoEl.open = true;
                } else if (!resultado.hayFiltroActivo) {
                    grupoEl.open = grupoEl.getAttribute('data-abierto-inicial') === 'true';
                }
            });

            if (botonReset) {
                botonReset.hidden = !resultado.hayFiltroActivo;
            }
            if (estadoVacio) {
                estadoVacio.hidden = resultado.totalVisibles > 0;
            }
        }

        function seleccionarChip(clave) {
            filtroActivo = clave || 'todos';
            chips.forEach(function (chip) {
                var activo = (chip.getAttribute('data-entregas-chip') || '') === filtroActivo;
                chip.classList.toggle('is-active', activo);
                chip.setAttribute('aria-pressed', activo ? 'true' : 'false');
            });
            actualizarVista();
        }

        function restablecerFiltros() {
            if (busqueda) busqueda.value = '';
            seleccionarChip('todos');
        }

        chips.forEach(function (chip) {
            chip.addEventListener('click', function () {
                seleccionarChip(chip.getAttribute('data-entregas-chip') || 'todos');
            });
        });

        if (busqueda) {
            busqueda.addEventListener('input', actualizarVista);
        }
        if (botonReset) {
            botonReset.addEventListener('click', restablecerFiltros);
        }
        if (botonResetVacio) {
            botonResetVacio.addEventListener('click', restablecerFiltros);
        }

        Array.prototype.slice.call(
            gruposLista.querySelectorAll('[data-seleccionar-grupo]')
        ).forEach(function (boton) {
            boton.addEventListener('click', function (evento) {
                evento.preventDefault();
                evento.stopPropagation();
                var clave = boton.getAttribute('data-seleccionar-grupo');
                var seccion = gruposLista.querySelector('[data-entregas-grupo="' + clave + '"]');
                if (!seccion) return;
                seccion.open = true;
                var casillas = Array.prototype.slice.call(
                    seccion.querySelectorAll('[data-entrega-checkbox]')
                );
                casillas.forEach(function (casilla) {
                    if (!casilla.checked) {
                        casilla.checked = true;
                        casilla.dispatchEvent(new Event('change', { bubbles: true }));
                    }
                });
            });
        });

        Array.prototype.slice.call(
            gruposLista.querySelectorAll('[data-clase-grupo-accion]')
        ).forEach(function (boton) {
            boton.addEventListener('click', function (evento) {
                evento.preventDefault();
                evento.stopPropagation();
                var clave = boton.getAttribute('data-clase-grupo-clave');
                var marcar = boton.getAttribute('data-clase-grupo-accion') === 'marcar';
                var seccion = gruposLista.querySelector('[data-entregas-grupo="' + clave + '"]');
                if (!seccion) return;
                seccion.open = true;
                Array.prototype.slice.call(
                    seccion.querySelectorAll('[data-aprobado]')
                ).forEach(function (casilla) {
                    casilla.checked = marcar;
                });
            });
        });

        actualizarVista();
    }

    function registrarEntregasAgrupacion(doc) {
        if (!doc) return;
        if (doc.readyState === 'loading') {
            doc.addEventListener('DOMContentLoaded', function () {
                initEntregasAgrupacion(doc);
            });
        } else {
            initEntregasAgrupacion(doc);
        }
    }

    if (typeof document !== 'undefined') registrarEntregasAgrupacion(document);

    if (typeof module !== 'undefined' && module.exports) {
        module.exports = {
            normalizarTexto: normalizarTexto,
            evaluarVisibilidadElemento: evaluarVisibilidadElemento,
            filtrarTarjetasEntregas: filtrarTarjetasEntregas,
            initEntregasAgrupacion: initEntregasAgrupacion,
            registrarEntregasAgrupacion: registrarEntregasAgrupacion
        };
    }
})(typeof window !== 'undefined' ? window : globalThis);
