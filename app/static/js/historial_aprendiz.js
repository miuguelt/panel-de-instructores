/* Historial del aprendiz: pestañas, saltos rápidos y filtros de juicios. */
'use strict';

document.addEventListener('DOMContentLoaded', function () {
    const tabs = Array.from(document.querySelectorAll('.report-tab'));
    const panels = Array.from(document.querySelectorAll('.report-panel'));

    function activateTab(targetId, scrollToTarget) {
        if (!targetId) return;
        const targetTab = tabs.find(function (t) { return t.dataset.tab === targetId; });
        if (!targetTab) return;
        tabs.forEach(function (item) {
            const active = item === targetTab;
            item.classList.toggle('is-active', active);
            item.setAttribute('aria-selected', active ? 'true' : 'false');
        });
        panels.forEach(function (panel) {
            const active = panel.id === targetId;
            panel.classList.toggle('is-active', active);
            panel.hidden = !active;
        });
        if (window.history && window.history.replaceState) {
            window.history.replaceState(null, '', '#' + targetId);
        }
        if (scrollToTarget) {
            const el = document.getElementById(scrollToTarget) || document.getElementById(targetId);
            if (el && typeof el.scrollIntoView === 'function') {
                el.scrollIntoView({ behavior: 'smooth', block: 'start' });
            }
        }
    }

    tabs.forEach(function (tab) {
        tab.addEventListener('click', function () {
            activateTab(tab.dataset.tab);
        });
    });

    document.querySelectorAll('[data-jump-tab]').forEach(function (trigger) {
        trigger.addEventListener('click', function (event) {
            const tabId = trigger.getAttribute('data-jump-tab');
            const scrollId = trigger.getAttribute('data-jump-target');
            if (tabId) {
                if (trigger.tagName === 'A') event.preventDefault();
                activateTab(tabId, scrollId || tabId);
            }
        });
    });

    const initialHash = (window.location.hash || '').replace('#', '');
    if (initialHash) {
        const panelMatch = panels.find(function (p) { return p.id === initialHash; });
        if (panelMatch) {
            activateTab(panelMatch.id);
        } else {
            const targetEl = document.getElementById(initialHash);
            const parentPanel = targetEl && targetEl.closest ? targetEl.closest('.report-panel') : null;
            if (parentPanel) activateTab(parentPanel.id, initialHash);
        }
    }

    const learnerSelect = document.getElementById('report-learner-switcher');
    if (learnerSelect) {
        learnerSelect.addEventListener('change', function () {
            if (learnerSelect.value) {
                window.location.assign(learnerSelect.value);
            }
        });
    }

    const search = document.getElementById('report-judgement-search');
    const type = document.getElementById('report-judgement-type');
    const statusSelect = document.getElementById('report-judgement-status');
    const rows = Array.from(document.querySelectorAll('#report-judgements-table tbody tr'));

    function filterJudgements() {
        const query = (search ? search.value : '').trim().toLowerCase();
        const selectedType = type ? type.value : '';
        const selectedStatus = statusSelect ? statusSelect.value : '';
        rows.forEach(function (row) {
            const matchesText = !query || row.innerText.toLowerCase().includes(query);
            const matchesType = !selectedType || row.dataset.tipo === selectedType;
            const matchesStatus = !selectedStatus || row.dataset.estado === selectedStatus;
            row.hidden = !(matchesText && matchesType && matchesStatus);
        });
    }
    const debouncedFilterJudgements = (window.FiltroVista && window.FiltroVista.debounce)
        ? window.FiltroVista.debounce(filterJudgements, 160)
        : filterJudgements;
    if (search) search.addEventListener('input', debouncedFilterJudgements);
    if (type) type.addEventListener('change', filterJudgements);
    if (statusSelect) statusSelect.addEventListener('change', filterJudgements);
});
