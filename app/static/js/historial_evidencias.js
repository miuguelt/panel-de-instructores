/* Historial del aprendiz · Tareas y evidencias: controlador DOM y calificación múltiple. */
(function () {
'use strict';

const datosApi = (typeof require === 'function' && typeof module !== 'undefined')
    ? require('./historial_evidencias_datos.js')
    : (typeof window !== 'undefined' ? window.HistorialEvidenciasDatos : null);

function initHistorialEvidencias(doc, storage) {
    if (!datosApi) return null;
    const tablero = doc.querySelector('[data-task-board]');
    const lista = tablero && tablero.querySelector('[data-task-list]');
    if (!lista) return null;

    const tarjetas = Array.from(lista.querySelectorAll('[data-task-card]')).map(function (nodo) {
        return { nodo: nodo, datos: datosApi.datosTarjeta(nodo.dataset) };
    });
    const chips = Array.from(doc.querySelectorAll('[data-task-filter]'));
    const busqueda = tablero.querySelector('[data-task-search]');
    const selectGrupo = tablero.querySelector('[data-task-group-by]');
    const selectOrden = tablero.querySelector('[data-task-sort]');
    const botonesVista = Array.from(tablero.querySelectorAll('[data-task-view]'));
    const vacio = tablero.querySelector('[data-task-empty]');

    const prefs = datosApi.leerPreferencias(storage);
    const estado = { filtro: 'todas', texto: '', calificando: false };
    if (selectGrupo) selectGrupo.value = prefs.agrupar;
    if (selectOrden) selectOrden.value = prefs.ordenar;

    function aplicarVista() {
        lista.dataset.view = prefs.vista;
        botonesVista.forEach(function (boton) {
            const activo = boton.dataset.taskView === prefs.vista;
            boton.classList.toggle('is-active', activo);
            boton.setAttribute('aria-pressed', activo ? 'true' : 'false');
        });
    }

    function render() {
        const visibles = tarjetas.filter(function (t) { return datosApi.coincide(t.datos, estado.filtro, estado.texto); });
        tarjetas.forEach(function (t) { t.nodo.hidden = visibles.indexOf(t) === -1; });
        const grupos = datosApi.agrupar(visibles, prefs.agrupar, prefs.ordenar);
        while (lista.firstChild) lista.removeChild(lista.firstChild);
        grupos.forEach(function (grupo) {
            let destino = lista;
            if (prefs.agrupar !== 'ninguno') {
                const seccion = doc.createElement('details');
                seccion.className = 'report-task-group';
                seccion.open = true;
                seccion.dataset.taskGroup = grupo.clave;
                const resumen = doc.createElement('summary');
                resumen.className = 'report-task-group__head';
                resumen.textContent = grupo.etiqueta + ' · ' + grupo.items.length;
                seccion.appendChild(resumen);
                const contenedor = doc.createElement('div');
                contenedor.className = 'report-task-group__items';
                seccion.appendChild(contenedor);
                lista.appendChild(seccion);
                destino = contenedor;
            }
            grupo.items.forEach(function (t) { destino.appendChild(t.nodo); });
        });
        tarjetas.forEach(function (t) { if (t.nodo.hidden) lista.appendChild(t.nodo); });
        if (vacio) vacio.hidden = visibles.length > 0;
    }

    function guardarYRender() {
        datosApi.guardarPreferencias(storage, prefs);
        render();
    }

    chips.forEach(function (chip) {
        chip.addEventListener('click', function () {
            estado.filtro = chip.dataset.taskFilter || 'todas';
            chips.forEach(function (c) {
                const activo = c === chip;
                c.classList.toggle('is-active', activo);
                c.setAttribute('aria-pressed', activo ? 'true' : 'false');
            });
            render();
        });
    });
    if (busqueda) {
        busqueda.addEventListener('input', function () {
            estado.texto = busqueda.value;
            render();
        });
    }
    if (selectGrupo) selectGrupo.addEventListener('change', function () { prefs.agrupar = selectGrupo.value; guardarYRender(); });
    if (selectOrden) selectOrden.addEventListener('change', function () { prefs.ordenar = selectOrden.value; guardarYRender(); });
    botonesVista.forEach(function (boton) {
        boton.addEventListener('click', function () {
            prefs.vista = boton.dataset.taskView;
            datosApi.guardarPreferencias(storage, prefs);
            aplicarVista();
        });
    });

    const form = doc.getElementById('form-evaluar-evidencias');
    const toggle = tablero.querySelector('[data-grade-toggle]');
    const contador = form && form.querySelector('[data-grade-count]');
    const enviar = form && form.querySelector('[data-grade-submit]');
    const error = form && form.querySelector('[data-grade-error]');
    const calificables = tarjetas.filter(function (t) { return t.datos.calificable; });

    function check(t) { return t.nodo.querySelector('[data-grade-check]'); }
    function campos(t) { return Array.from(t.nodo.querySelectorAll('[data-grade-input]')); }
    function seleccionadas() { return calificables.filter(function (t) { const c = check(t); return c && c.checked; }); }

    function actualizarSeleccion() {
        const total = seleccionadas().length;
        calificables.forEach(function (t) {
            const marcada = Boolean(check(t) && check(t).checked);
            t.nodo.classList.toggle('is-selected', marcada);
            campos(t).forEach(function (campo) { campo.disabled = !marcada; });
            const bloque = t.nodo.querySelector('[data-grade-fields]');
            if (bloque) bloque.hidden = !marcada;
        });
        if (contador) contador.textContent = total === 1 ? '1 seleccionada' : total + ' seleccionadas';
        if (enviar) {
            enviar.disabled = total === 0;
            enviar.textContent = total ? 'Guardar ' + total + (total === 1 ? ' calificación' : ' calificaciones') : 'Guardar calificaciones';
        }
        if (error) error.hidden = true;
    }

    function modoCalificar(activo) {
        estado.calificando = activo;
        tablero.classList.toggle('is-grading', activo);
        if (toggle) {
            toggle.setAttribute('aria-pressed', activo ? 'true' : 'false');
            toggle.textContent = activo ? 'Salir de calificación' : 'Calificar varias';
        }
        if (form) form.hidden = !activo;
        calificables.forEach(function (t) {
            const selector = t.nodo.querySelector('.report-task-select');
            if (selector) selector.hidden = !activo;
            if (!activo && check(t)) check(t).checked = false;
        });
        actualizarSeleccion();
    }

    if (toggle) toggle.addEventListener('click', function () { modoCalificar(!estado.calificando); });
    calificables.forEach(function (t) {
        const c = check(t);
        if (c) c.addEventListener('change', actualizarSeleccion);
        const uno = t.nodo.querySelector('[data-grade-one]');
        if (uno) {
            uno.addEventListener('click', function () {
                if (!estado.calificando) modoCalificar(true);
                if (c) c.checked = true;
                actualizarSeleccion();
                const nota = t.nodo.querySelector('[data-grade-input="calificacion"]');
                if (nota && typeof nota.focus === 'function') nota.focus();
            });
        }
    });

    if (form) {
        const pendientes = form.querySelector('[data-grade-select-pending]');
        if (pendientes) {
            pendientes.addEventListener('click', function () {
                calificables.forEach(function (t) {
                    if (!t.nodo.hidden && !t.datos.calificada && check(t)) check(t).checked = true;
                });
                actualizarSeleccion();
            });
        }
        const limpiar = form.querySelector('[data-grade-clear]');
        if (limpiar) {
            limpiar.addEventListener('click', function () {
                calificables.forEach(function (t) { if (check(t)) check(t).checked = false; });
                actualizarSeleccion();
            });
        }
        const cancelar = form.querySelector('[data-grade-cancel]');
        if (cancelar) cancelar.addEventListener('click', function () { modoCalificar(false); });

        const aplicar = form.querySelector('[data-grade-apply]');
        if (aplicar) {
            aplicar.addEventListener('click', function () {
                const entradas = {};
                form.querySelectorAll('[data-grade-common]').forEach(function (campo) {
                    entradas[campo.dataset.gradeCommon] = campo.value;
                });
                const valores = datosApi.valoresComunes(entradas);
                seleccionadas().forEach(function (t) {
                    campos(t).forEach(function (campo) {
                        const nombre = campo.dataset.gradeInput;
                        if (Object.prototype.hasOwnProperty.call(valores, nombre)) campo.value = valores[nombre];
                    });
                });
            });
        }

        form.addEventListener('submit', function (evento) {
            const faltantes = seleccionadas().filter(function (t) {
                const nota = t.nodo.querySelector('[data-grade-input="calificacion"]');
                return !nota || !String(nota.value || '').trim();
            });
            if (seleccionadas().length === 0 || faltantes.length) {
                evento.preventDefault();
                if (error) {
                    error.textContent = faltantes.length
                        ? 'Falta la nota en: ' + faltantes.map(function (t) { return '«' + t.datos.titulo + '»'; }).join(', ') + '.'
                        : 'Selecciona al menos una evidencia.';
                    error.hidden = false;
                }
                return;
            }
            if (enviar) {
                enviar.disabled = true;
                enviar.textContent = 'Guardando…';
            }
        });
    }

    const panelComunes = form && form.querySelector('[data-grade-common-panel]');
    const amplia = typeof window !== 'undefined' && typeof window.matchMedia === 'function'
        ? window.matchMedia('(min-width: 761px)')
        : null;
    function ajustarPanelComunes() {
        if (panelComunes) panelComunes.open = !amplia || amplia.matches;
    }
    if (amplia && typeof amplia.addEventListener === 'function') amplia.addEventListener('change', ajustarPanelComunes);
    ajustarPanelComunes();

    if (form) form.hidden = true;
    actualizarSeleccion();
    aplicarVista();
    render();
    return { render: render, modoCalificar: modoCalificar, prefs: prefs, estado: estado };
}

if (typeof document !== 'undefined' && typeof module === 'undefined') {
    document.addEventListener('DOMContentLoaded', function () {
        let storage = null;
        try { storage = window.localStorage; } catch (_) { storage = null; }
        initHistorialEvidencias(document, storage);
    });
}

if (typeof module !== 'undefined' && module.exports) {
    module.exports = Object.assign({}, datosApi, { initHistorialEvidencias });
}
})();
