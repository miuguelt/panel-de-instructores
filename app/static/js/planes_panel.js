/* Diagnóstico de debido proceso (Art. 46) y filtros del panel global de planes. */
'use strict';

function _ppQs(doc, selector) {
    return doc && typeof doc.querySelector === 'function' ? doc.querySelector(selector) : null;
}

function _ppNormalizar(value, win) {
    if (win && win.FiltroVista && typeof win.FiltroVista.normalizar === 'function') {
        return win.FiltroVista.normalizar(value);
    }
    return String(value || '').toLocaleLowerCase('es').normalize('NFD').replace(/[\u0300-\u036f]/g, '');
}

function aplicarDiagnosticoEnDom(doc, diagnostico) {
    const panel = _ppQs(doc, '[data-dp-panel]');
    const resumenEl = _ppQs(doc, '[data-dp-resumen]');
    const badgeEl = _ppQs(doc, '[data-dp-badge]');
    const checksEl = _ppQs(doc, '[data-dp-checks]');
    const excBox = _ppQs(doc, '[data-dp-excepcion-box]');
    const excInput = _ppQs(doc, '[data-dp-excepcion-input]');
    if (!panel || !diagnostico) return;

    panel.hidden = false;
    panel.classList.remove('is-complete', 'is-warning', 'is-danger');
    if (diagnostico.semaforo === 'completo') {
        panel.classList.add('is-complete');
        if (badgeEl) {
            badgeEl.textContent = 'Listo (Art. 46)';
            badgeEl.className = 'seg-pill is-success';
        }
    } else if (diagnostico.semaforo === 'tope_alcanzado') {
        panel.classList.add('is-danger');
        if (badgeEl) {
            badgeEl.textContent = 'Tope reglamentario alcanzado';
            badgeEl.className = 'seg-pill is-danger';
        }
    } else {
        panel.classList.add('is-warning');
        if (badgeEl) {
            badgeEl.textContent = 'Requiere motivo previo';
            badgeEl.className = 'seg-pill is-warning';
        }
    }

    if (resumenEl) resumenEl.textContent = diagnostico.resumen || '';
    if (checksEl) {
        checksEl.innerHTML = '';
        const items = [
            `Llamados: ${diagnostico.llamados_count}/${diagnostico.llamados_requeridos}`,
            `Planes en alcance: ${diagnostico.planes_en_alcance}/${diagnostico.tope_planes}`,
            `Descargos del aprendiz: ${diagnostico.descargos_registrados || 0}`,
        ];
        if (diagnostico.planes_abiertos_simultaneos > 0) {
            items.push(`Planes abiertos ahora: ${diagnostico.planes_abiertos_simultaneos}`);
        }
        items.forEach(function (texto) {
            const span = doc.createElement('span');
            span.className = 'seg-pill';
            span.textContent = texto;
            checksEl.appendChild(span);
        });
    }

    const requiereMotivo = Boolean(diagnostico.requiere_motivo_excepcion);
    if (excBox) excBox.hidden = !requiereMotivo;
    if (excInput) excInput.required = requiereMotivo;
}

function initPlanesDiagnostico(doc = document, win = window) {
    const form = _ppQs(doc, '[data-plan-create-form]');
    if (!form || form.dataset.dpReady === 'true') return;

    const url = form.dataset.diagnosticoUrl;
    const aprendizSel = form.querySelector('[name="aprendiz_id"]');
    const tipoSel = form.querySelector('[name="tipo"]');
    const faseSel = form.querySelector('[name="fase"]');
    const modalidadSel = form.querySelector('[name="modalidad_cierre"]');
    if (!aprendizSel || !url) return;

    const sincronizarModalidad = function () {
        if (!tipoSel || !modalidadSel) return;
        if (tipoSel.value === 'disciplinario' && !modalidadSel.dataset.userEdited) {
            modalidadSel.value = 'presencial';
        }
    };

    if (modalidadSel) {
        modalidadSel.addEventListener('change', function () {
            modalidadSel.dataset.userEdited = 'true';
        });
    }

    const consultar = function () {
        const aprendizId = aprendizSel.value;
        const panel = _ppQs(doc, '[data-dp-panel]');
        const excBox = _ppQs(doc, '[data-dp-excepcion-box]');
        const excInput = _ppQs(doc, '[data-dp-excepcion-input]');
        if (!aprendizId) {
            if (panel) panel.hidden = true;
            if (excBox) excBox.hidden = true;
            if (excInput) excInput.required = false;
            return;
        }
        if (typeof win.fetch !== 'function') return;
        const params = new win.URLSearchParams({
            aprendiz_id: aprendizId,
            tipo: tipoSel ? tipoSel.value : 'academico',
            fase: faseSel ? faseSel.value : '',
        });
        win.fetch(`${url}?${params.toString()}`, { headers: { Accept: 'application/json' } })
            .then(resp => (resp.ok ? resp.json() : null))
            .then(data => { if (data) aplicarDiagnosticoEnDom(doc, data); })
            .catch(() => {});
    };

    aprendizSel.addEventListener('change', consultar);
    if (tipoSel) {
        tipoSel.addEventListener('change', function () {
            sincronizarModalidad();
            consultar();
        });
    }
    if (faseSel) faseSel.addEventListener('change', consultar);
    form.dataset.dpReady = 'true';
}

function initPlanesAbiertosFilters(doc = document, win = window) {
    const list = _ppQs(doc, '[data-planes-abiertos-list]');
    if (!list || list.dataset.planesAbiertosReady === 'true') return;

    const cards = Array.from(list.querySelectorAll('[data-plan-card]'));
    const searchInput = _ppQs(doc, '[data-planes-abiertos-search]');
    const fichaSelect = _ppQs(doc, '[data-planes-abiertos-ficha]');
    const statusSelect = _ppQs(doc, '[data-planes-abiertos-status]');
    const tipoSelect = _ppQs(doc, '[data-planes-abiertos-tipo]');
    const count = _ppQs(doc, '[data-planes-abiertos-count]');
    const emptyState = _ppQs(doc, '[data-planes-abiertos-empty]');
    if (!searchInput || !fichaSelect || !statusSelect || !tipoSelect || !count) return;

    const filterAction = function () {
        const term = _ppNormalizar(searchInput.value, win);
        const ficha = fichaSelect.value;
        const status = statusSelect.value;
        const tipo = tipoSelect.value;
        let visible = 0;
        cards.forEach(function (card) {
            const matchesText = _ppNormalizar(card.dataset.planSearch, win).includes(term);
            const matchesFicha = !ficha || card.dataset.planFicha === ficha;
            const matchesStatus = !status || card.dataset.planSubestado === status;
            const matchesTipo = !tipo || card.dataset.planTipo === tipo;
            const show = matchesText && matchesFicha && matchesStatus && matchesTipo;
            card.hidden = !show;
            if (show) visible += 1;
        });
        count.textContent = `${visible} plan${visible === 1 ? '' : 'es'} abierto${visible === 1 ? '' : 's'}`;
        if (emptyState) emptyState.hidden = visible !== 0;
    };

    searchInput.addEventListener('input', filterAction);
    [fichaSelect, statusSelect, tipoSelect].forEach(c => c.addEventListener('change', filterAction));
    list.dataset.planesAbiertosReady = 'true';
    filterAction();
}

const apiPlanesPanel = { aplicarDiagnosticoEnDom, initPlanesDiagnostico, initPlanesAbiertosFilters };
if (typeof module !== 'undefined' && module.exports) module.exports = apiPlanesPanel;
if (typeof window !== 'undefined') window.PlanesPanel = apiPlanesPanel;
