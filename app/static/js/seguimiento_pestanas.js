/* Interactividad de Planes, Novedades y Observador del módulo Seguimiento. */
'use strict';

function _qsa(doc, selector) { return doc && typeof doc.querySelectorAll === 'function' ? Array.from(doc.querySelectorAll(selector)) : []; }
function _qs(doc, selector) { return doc && typeof doc.querySelector === 'function' ? doc.querySelector(selector) : null; }
function _normalizar(value, win) {
    if (win && win.FiltroVista && typeof win.FiltroVista.normalizar === 'function') return win.FiltroVista.normalizar(value);
    return String(value || '').toLocaleLowerCase('es').normalize('NFD').replace(/[\u0300-\u036f]/g, '');
}
function _conAncla(toolbar, action, win) {
    return (win && win.FiltroVista && typeof win.FiltroVista.aplicar === 'function' && toolbar) ? win.FiltroVista.aplicar(toolbar, action) : action();
}
function _debounce(fn, ms, win) {
    return (win && win.FiltroVista && typeof win.FiltroVista.debounce === 'function') ? win.FiltroVista.debounce(fn, ms) : fn;
}

function initPlanesFilters(doc = document, win = window) {
    const list = _qs(doc, '[data-planes-list]');
    if (!list || list.dataset.planesReady === 'true') return;

    const cards = Array.from(list.querySelectorAll('[data-plan-card]'));
    const searchInput = _qs(doc, '[data-planes-search]');
    const statusSelect = _qs(doc, '[data-planes-status]');
    const faseSelect = _qs(doc, '[data-planes-fase]');
    const tipoSelect = _qs(doc, '[data-planes-tipo]');
    const count = _qs(doc, '[data-planes-count]');
    const emptyState = _qs(doc, '[data-planes-empty]');
    const toolbar = _qs(doc, '[data-filter-region="planes-filters"]');
    if (!searchInput || !statusSelect || !faseSelect || !count) return;

    const filterAction = function () {
        const term = _normalizar(searchInput.value, win);
        const status = statusSelect.value;
        const fase = faseSelect.value;
        const tipo = tipoSelect ? tipoSelect.value : '';
        let visible = 0;
        cards.forEach(function (card) {
            const matchesSearch = _normalizar(card.dataset.planSearch, win).includes(term);
            const matchesStatus = !status
                || (status === 'por_revisar' ? (card.dataset.planRevisar === '1' || card.dataset.planSubestado === 'por_revisar')
                    : (card.dataset.planStatus === status || card.dataset.planSubestado === status));
            const matchesFase = !fase || card.dataset.planFase === fase;
            const matchesTipo = !tipo || card.dataset.planTipo === tipo;
            const show = matchesSearch && matchesStatus && matchesFase && matchesTipo;
            card.hidden = !show;
            if (show) visible += 1;
        });
        count.textContent = `${visible} plan${visible === 1 ? '' : 'es'}`;
        if (emptyState) emptyState.hidden = visible !== 0;
    };

    const applyFilters = () => _conAncla(toolbar, filterAction, win);
    searchInput.addEventListener('input', _debounce(applyFilters, 180, win));
    [statusSelect, faseSelect, tipoSelect].filter(Boolean).forEach(control => control.addEventListener('change', applyFilters));
    list.dataset.planesReady = 'true';
    filterAction();
}

function sincronizarCamposAplazamiento(form) {
    if (!form) return;
    const select = form.querySelector('[data-novedad-tipo]');
    if (!select) return;
    const esAplazamiento = select.value === 'aplazamiento';
    Array.from(form.querySelectorAll('[data-aplazamiento-fields]')).forEach(function (bloque) {
        bloque.hidden = !esAplazamiento;
        Array.from(bloque.querySelectorAll('input, select')).forEach(function (campo) {
            if (campo.name === 'fecha_inicio' || campo.name === 'fecha_fin') {
                campo.required = esAplazamiento;
            }
        });
    });
}

function initNovedadesWorkspace(doc = document, win = window) {
    _qsa(doc, '[data-novedad-form]').forEach(function (form) {
        if (form.dataset.novedadFormReady === 'true') return;
        const select = form.querySelector('[data-novedad-tipo]');
        if (select) {
            select.addEventListener('change', () => sincronizarCamposAplazamiento(form));
            sincronizarCamposAplazamiento(form);
        }
        form.dataset.novedadFormReady = 'true';
    });

    const list = _qs(doc, '[data-novedades-list]');
    if (!list || list.dataset.novedadesReady === 'true') return;

    const cards = Array.from(list.querySelectorAll('[data-novedad-card]'));
    const searchInput = _qs(doc, '[data-novedades-search]');
    const filterSelect = _qs(doc, '[data-novedades-filter]');
    const count = _qs(doc, '[data-novedades-count]');
    const emptyState = _qs(doc, '[data-novedades-empty]');
    const toolbar = _qs(doc, '[data-filter-region="novedades-filters"]');
    if (!searchInput || !filterSelect || !count) return;

    const filterAction = function () {
        const term = _normalizar(searchInput.value, win);
        const criterio = filterSelect.value;
        let visible = 0;
        cards.forEach(function (card) {
            const matchesText = _normalizar(card.dataset.novedadSearch, win).includes(term);
            let matchesCriterion = true;
            if (criterio === 'alerta') matchesCriterion = card.dataset.hasAlerta === '1';
            else if (criterio === 'con_novedad') matchesCriterion = card.dataset.hasNovedad === '1';
            else if (criterio === 'con_etapa') matchesCriterion = card.dataset.hasEtapa === '1';
            else if (criterio === 'sin_etapa') matchesCriterion = card.dataset.hasEtapa === '0';
            else if (criterio === 'sin_aval') matchesCriterion = card.dataset.sinAval === '1';
            const show = matchesText && matchesCriterion;
            card.hidden = !show;
            if (show) visible += 1;
        });
        count.textContent = `${visible} aprendiz${visible === 1 ? '' : 'ces'}`;
        if (emptyState) emptyState.hidden = visible !== 0;
    };

    const applyFilters = () => _conAncla(toolbar, filterAction, win);
    searchInput.addEventListener('input', _debounce(applyFilters, 180, win));
    filterSelect.addEventListener('change', applyFilters);
    list.dataset.novedadesReady = 'true';
    filterAction();
}

function initObservadorWorkspace(doc = document, win = window) {
    const form = _qs(doc, '[data-observador-form]');
    if (form && form.dataset.observadorFormReady !== 'true') {
        const modeInput = form.querySelector('[data-observador-mode-input]');
        const modeBtns = Array.from(form.querySelectorAll('[data-observador-mode]'));
        const singleBox = form.querySelector('[data-observador-individual]');
        const multiBox = form.querySelector('[data-observador-multiple]');
        const singleSelect = form.querySelector('#aprendiz_id');
        const multiSearch = form.querySelector('[data-observador-multi-search]');
        const multiItems = Array.from(form.querySelectorAll('[data-multi-name]'));
        const checkboxes = Array.from(form.querySelectorAll('[data-observador-multi-checkbox]'));
        const multiCount = form.querySelector('[data-observador-multi-count]');
        const selectAllBtn = form.querySelector('[data-observador-select-all]');
        const clearAllBtn = form.querySelector('[data-observador-clear-all]');

        const actualizarConteo = function () {
            if (!multiCount) return;
            const total = checkboxes.filter(cb => cb.checked).length;
            multiCount.textContent = `${total} seleccionado${total === 1 ? '' : 's'}`;
        };
        const cambiarModo = function (modo) {
            const esMultiple = modo === 'multiple';
            if (modeInput) modeInput.value = esMultiple ? 'multiple' : 'individual';
            if (singleBox) singleBox.hidden = esMultiple;
            if (multiBox) multiBox.hidden = !esMultiple;
            if (singleSelect) singleSelect.required = !esMultiple;
            modeBtns.forEach(function (btn) {
                const activo = btn.dataset.observadorMode === (esMultiple ? 'multiple' : 'individual');
                btn.classList.toggle('is-active', activo);
                btn.setAttribute('aria-selected', activo ? 'true' : 'false');
            });
        };

        modeBtns.forEach(btn => btn.addEventListener('click', () => cambiarModo(btn.dataset.observadorMode)));
        checkboxes.forEach(cb => cb.addEventListener('change', actualizarConteo));
        if (multiSearch) {
            multiSearch.addEventListener('input', function () {
                const term = _normalizar(multiSearch.value, win);
                multiItems.forEach(item => { item.hidden = !_normalizar(item.dataset.multiName, win).includes(term); });
            });
        }
        if (selectAllBtn) {
            selectAllBtn.addEventListener('click', function () {
                multiItems.forEach(item => {
                    if (!item.hidden) {
                        const cb = item.querySelector('[data-observador-multi-checkbox]');
                        if (cb) cb.checked = true;
                    }
                });
                actualizarConteo();
            });
        }
        if (clearAllBtn) {
            clearAllBtn.addEventListener('click', function () {
                checkboxes.forEach(cb => { cb.checked = false; });
                actualizarConteo();
            });
        }
        actualizarConteo();
        form.dataset.observadorFormReady = 'true';
    }

    const resumenSearch = _qs(doc, '[data-observador-resumen-search]');
    const resumenBody = _qs(doc, '[data-observador-resumen-body]');
    if (resumenSearch && resumenBody && resumenSearch.dataset.resumenReady !== 'true') {
        const rows = Array.from(resumenBody.querySelectorAll('[data-resumen-row]'));
        resumenSearch.addEventListener('input', function () {
            const term = _normalizar(resumenSearch.value, win);
            rows.forEach(row => { row.hidden = !_normalizar(row.dataset.resumenSearch, win).includes(term); });
        });
        resumenSearch.dataset.resumenReady = 'true';
    }

    const list = _qs(doc, '[data-observador-list]');
    if (!list || list.dataset.observadorReady === 'true') return;

    const cards = Array.from(list.querySelectorAll('[data-observador-card]'));
    const searchInput = _qs(doc, '[data-observador-search]');
    const aprendizSelect = _qs(doc, '[data-observador-aprendiz]');
    const tipoSelect = _qs(doc, '[data-observador-tipo]');
    const categoriaSelect = _qs(doc, '[data-observador-categoria]');
    const count = _qs(doc, '[data-observador-count]');
    const emptyState = _qs(doc, '[data-observador-empty]');
    const toolbar = _qs(doc, '[data-filter-region="observador-bitacora-filtros"]');
    if (!searchInput || !aprendizSelect || !tipoSelect || !categoriaSelect || !count) return;

    const filterAction = function () {
        const term = _normalizar(searchInput.value, win);
        const aprendiz = aprendizSelect.value;
        const tipo = tipoSelect.value;
        const categoria = categoriaSelect.value;
        let visible = 0;
        cards.forEach(function (card) {
            const show = _normalizar(card.dataset.obsSearch, win).includes(term)
                && (!aprendiz || card.dataset.obsAprendiz === aprendiz)
                && (!tipo || card.dataset.obsTipo === tipo)
                && (!categoria || card.dataset.obsCategoria === categoria);
            card.hidden = !show;
            if (show) visible += 1;
        });
        count.textContent = `${visible} registro${visible === 1 ? '' : 's'}`;
        if (emptyState) emptyState.hidden = visible !== 0;
    };

    const applyFilters = () => _conAncla(toolbar, filterAction, win);
    searchInput.addEventListener('input', _debounce(applyFilters, 180, win));
    [aprendizSelect, tipoSelect, categoriaSelect].forEach(c => c.addEventListener('change', applyFilters));
    list.dataset.observadorReady = 'true';
    filterAction();
}

function initPestanas(doc = document, win = window) {
    initPlanesFilters(doc, win);
    initNovedadesWorkspace(doc, win);
    initObservadorWorkspace(doc, win);
}

const apiPestanas = { initPlanesFilters, sincronizarCamposAplazamiento, initNovedadesWorkspace, initObservadorWorkspace, init: initPestanas };
if (typeof module !== 'undefined' && module.exports) module.exports = apiPestanas;
if (typeof window !== 'undefined') window.SeguimientoPestanas = apiPestanas;
