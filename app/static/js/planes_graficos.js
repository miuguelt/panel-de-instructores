/* Gráficos Chart.js y arranque modular de la vista de planes de mejoramiento. */
'use strict';

function _pgQs(doc, selector) {
    return doc && typeof doc.querySelector === 'function' ? doc.querySelector(selector) : null;
}

function _pgQsa(doc, selector) {
    return doc && typeof doc.querySelectorAll === 'function' ? Array.from(doc.querySelectorAll(selector)) : [];
}

function _obtenerPanelApi(win) {
    if (win && win.PlanesPanel) return win.PlanesPanel;
    if (typeof window !== 'undefined' && window.PlanesPanel) return window.PlanesPanel;
    if (typeof require === 'function') return require('./planes_panel.js');
    return {};
}

function _leerTokens(doc, win) {
    if (!win || typeof win.getComputedStyle !== 'function' || !doc || !doc.documentElement) {
        return {
            accent: '#15803d', success: '#16a34a', warning: '#d97706',
            danger: '#dc2626', info: '#0284c7', neutral: '#64748b',
            textStrong: '#0f172a', gridColor: 'rgba(148, 163, 184, 0.25)',
        };
    }
    const styles = win.getComputedStyle(doc.documentElement);
    const token = (name, fallback) => (styles.getPropertyValue(name) || '').trim() || fallback;
    return {
        accent: token('--accent-primary', '#15803d'),
        success: token('--success', '#16a34a'),
        warning: token('--warning', '#d97706'),
        danger: token('--danger', '#dc2626'),
        info: token('--info', '#0284c7'),
        neutral: token('--text-muted', '#64748b'),
        textStrong: token('--text-strong', '#0f172a'),
        gridColor: token('--border-divider', 'rgba(148, 163, 184, 0.25)'),
    };
}

function initPlanesGraficos(doc = document, win = window) {
    const dataEl = doc && typeof doc.getElementById === 'function' ? doc.getElementById('planes-charts-data') : null;
    if (!dataEl || typeof win.Chart !== 'function') return [];

    let data;
    try { data = JSON.parse(dataEl.textContent || '{}'); } catch (_) { return []; }
    if (!data.disponible) return [];

    const tokens = _leerTokens(doc, win);
    const tonoColor = {
        info: tokens.info, success: tokens.success, warning: tokens.warning,
        danger: tokens.danger, neutral: tokens.neutral,
    };
    const reduceMotion = Boolean(win.matchMedia && win.matchMedia('(prefers-reduced-motion: reduce)').matches);
    const animacion = reduceMotion ? false : { duration: 350 };
    const instancias = [];

    const estadosCanvas = doc.getElementById('chart-planes-estados');
    if (estadosCanvas && data.estados && Array.isArray(data.estados.valores) && data.estados.valores.length) {
        if (estadosCanvas._chartInstance && typeof estadosCanvas._chartInstance.destroy === 'function') {
            estadosCanvas._chartInstance.destroy();
        }
        const colores = (data.estados.tonos || []).map(t => tonoColor[t] || tokens.neutral);
        const dona = new win.Chart(estadosCanvas, {
            type: 'doughnut',
            data: {
                labels: data.estados.etiquetas || [],
                datasets: [{ data: data.estados.valores, backgroundColor: colores, borderWidth: 1 }],
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                animation: animacion,
                cutout: '62%',
                plugins: { legend: { position: 'bottom', labels: { boxWidth: 11, color: tokens.textStrong } } },
            },
        });
        estadosCanvas._chartInstance = dona;
        instancias.push(dona);
    }

    const dpCanvas = doc.getElementById('chart-planes-debido-proceso');
    if (dpCanvas && data.debido_proceso && Array.isArray(data.debido_proceso.valores)) {
        if (dpCanvas._chartInstance && typeof dpCanvas._chartInstance.destroy === 'function') {
            dpCanvas._chartInstance.destroy();
        }
        const barras = new win.Chart(dpCanvas, {
            type: 'bar',
            data: {
                labels: data.debido_proceso.etiquetas || [],
                datasets: [{
                    label: '% cumplimiento',
                    data: data.debido_proceso.valores,
                    backgroundColor: [tokens.accent, tokens.info, tokens.success, tokens.warning],
                    borderRadius: 6,
                }],
            },
            options: {
                indexAxis: 'y',
                responsive: true,
                maintainAspectRatio: false,
                animation: animacion,
                scales: {
                    x: { min: 0, max: 100, grid: { color: tokens.gridColor } },
                    y: { grid: { display: false }, ticks: { color: tokens.textStrong } },
                },
                plugins: { legend: { display: false } },
            },
        });
        dpCanvas._chartInstance = barras;
        instancias.push(barras);
    }

    _pgQsa(doc, '[data-planes-filter-trigger]').forEach(function (btn) {
        if (btn.dataset.filterTriggerBound === 'true') return;
        btn.addEventListener('click', function () {
            const subestado = btn.dataset.planesFilterTrigger || '';
            const statusSelect = _pgQs(doc, '[data-planes-status]') || _pgQs(doc, '[data-planes-abiertos-status]');
            if (!statusSelect) return;
            statusSelect.value = subestado;
            statusSelect.dispatchEvent(new win.Event('change', { bubbles: true }));
            const lista = _pgQs(doc, '[data-planes-list]') || _pgQs(doc, '[data-planes-abiertos-list]');
            if (lista && typeof lista.scrollIntoView === 'function') {
                lista.scrollIntoView({ behavior: reduceMotion ? 'auto' : 'smooth', block: 'start' });
            }
        });
        btn.dataset.filterTriggerBound = 'true';
    });

    return instancias;
}

function initPlanesModulo(doc = document, win = window) {
    const panelApi = _obtenerPanelApi(win);
    initPlanesGraficos(doc, win);
    if (typeof panelApi.initPlanesDiagnostico === 'function') panelApi.initPlanesDiagnostico(doc, win);
    if (typeof panelApi.initPlanesAbiertosFilters === 'function') panelApi.initPlanesAbiertosFilters(doc, win);
}

function registrarPlanesGraficos(doc = document, win = window) {
    const iniciar = () => initPlanesModulo(doc, win);
    doc.addEventListener('DOMContentLoaded', iniciar);
    if (doc.body) doc.body.addEventListener('htmx:afterSwap', iniciar);
    return iniciar;
}

if (typeof module !== 'undefined' && module.exports) {
    const panelApi = _obtenerPanelApi(typeof window !== 'undefined' ? window : null);
    module.exports = {
        initPlanesGraficos,
        aplicarDiagnosticoEnDom: panelApi.aplicarDiagnosticoEnDom,
        initPlanesDiagnostico: panelApi.initPlanesDiagnostico,
        initPlanesAbiertosFilters: panelApi.initPlanesAbiertosFilters,
        initPlanesModulo,
        registrarPlanesGraficos,
    };
}
if (typeof window !== 'undefined' && typeof document !== 'undefined') registrarPlanesGraficos(document, window);
