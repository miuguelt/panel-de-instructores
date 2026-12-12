/* Filtros y modales de la bandeja Casos; delega las demás pestañas en seguimiento_pestanas.js. */
'use strict';

const pestanasNode = (typeof require === 'function' && typeof module !== 'undefined' && module.exports)
    ? require('./seguimiento_pestanas.js')
    : null;

function qsa(doc, selector) {
    return doc && typeof doc.querySelectorAll === 'function' ? Array.from(doc.querySelectorAll(selector)) : [];
}

function qs(doc, selector) {
    return doc && typeof doc.querySelector === 'function' ? doc.querySelector(selector) : null;
}

function normalizarTexto(value, win) {
    if (win && win.FiltroVista && typeof win.FiltroVista.normalizar === 'function') {
        return win.FiltroVista.normalizar(value);
    }
    return String(value || '').toLocaleLowerCase('es').normalize('NFD').replace(/[\u0300-\u036f]/g, '');
}

function envolverConAncla(toolbar, action, win) {
    if (win && win.FiltroVista && typeof win.FiltroVista.aplicar === 'function' && toolbar) {
        return win.FiltroVista.aplicar(toolbar, action);
    }
    return action();
}

function crearDebounce(fn, ms, win) {
    if (win && win.FiltroVista && typeof win.FiltroVista.debounce === 'function') {
        return win.FiltroVista.debounce(fn, ms);
    }
    return fn;
}

function initFollowupFilters(doc = document, win = window) {
    const list = qs(doc, '[data-followup-list]');
    if (!list || list.dataset.followupReady === 'true') return;

    const cards = Array.from(list.querySelectorAll('[data-followup-case]'));
    const searchInput = qs(doc, '[data-followup-search]');
    const prioritySelect = qs(doc, '[data-followup-priority]');
    const statusSelect = qs(doc, '[data-followup-status]');
    const count = qs(doc, '[data-followup-count]');
    const emptyState = qs(doc, '[data-followup-empty]');
    const toolbar = qs(doc, '.followup-toolbar') || qs(doc, '.followup-filters');
    if (!searchInput || !prioritySelect || !statusSelect || !count) return;

    const filterAction = function () {
        const searchTerm = normalizarTexto(searchInput.value, win);
        const priority = prioritySelect.value;
        const status = statusSelect.value;
        let visible = 0;
        cards.forEach(function (card) {
            const shouldShow = normalizarTexto(card.dataset.caseSearch, win).includes(searchTerm)
                && (!priority || card.dataset.casePriority === priority)
                && (!status || card.dataset.caseStatus === status);
            card.hidden = !shouldShow;
            if (shouldShow) visible += 1;
        });
        count.textContent = `${visible} caso${visible === 1 ? '' : 's'}`;
        if (emptyState) emptyState.hidden = visible !== 0;
    };

    const applyFilters = () => envolverConAncla(toolbar, filterAction, win);
    searchInput.addEventListener('input', crearDebounce(applyFilters, 180, win));
    [prioritySelect, statusSelect].forEach(control => control.addEventListener('change', applyFilters));
    list.dataset.followupReady = 'true';
    filterAction();
}

function abrirDialogo(dialog, win) {
    if (!dialog) return;
    if (win && win.ModalSystem && typeof win.ModalSystem.open === 'function') {
        win.ModalSystem.open(dialog);
    } else if (typeof dialog.showModal === 'function') {
        if (!dialog.open) dialog.showModal();
    } else {
        dialog.hidden = false;
    }
}

function cerrarDialogo(dialog, win) {
    if (!dialog) return;
    if (win && win.ModalSystem && typeof win.ModalSystem.close === 'function') {
        win.ModalSystem.close(dialog);
    } else if (typeof dialog.close === 'function') {
        if (dialog.open) dialog.close();
    } else {
        dialog.hidden = true;
    }
}

function poblarModalDesdeBoton(dialog, trigger) {
    if (!dialog || !trigger) return;
    const form = dialog.querySelector('form');
    if (form && trigger.dataset.modalAction) {
        form.action = trigger.dataset.modalAction;
    }
    const subtitle = dialog.querySelector('[data-modal-subtitle]');
    if (subtitle && (trigger.dataset.modalAprendiz || trigger.dataset.modalTitulo)) {
        subtitle.textContent = [trigger.dataset.modalAprendiz, trigger.dataset.modalTitulo].filter(Boolean).join(' · ');
    }
    if (dialog.id === 'modal-editar-plan' && form) {
        const actividades = form.querySelector('[name="actividades"]');
        const fecha = form.querySelector('[name="fecha_limite"]');
        const fase = form.querySelector('[name="fase"]');
        const criterios = form.querySelector('[name="criterios_evaluacion"]');
        const modalidad = form.querySelector('[name="modalidad_cierre"]');
        if (actividades) actividades.value = trigger.dataset.modalActividades || '';
        if (fecha) fecha.value = trigger.dataset.modalFecha || '';
        if (fase) fase.value = trigger.dataset.modalFase || '';
        if (criterios) criterios.value = trigger.dataset.modalCriterios || '';
        if (modalidad) modalidad.value = trigger.dataset.modalModalidad || 'evidencia_digital';
    }
    if (dialog.id === 'modal-radicar-comite' && form) {
        const informe = form.querySelector('[name="fecha_informe_comite"]');
        const citacion = form.querySelector('[name="fecha_citacion_comite"]');
        if (informe) informe.value = trigger.dataset.modalInforme || '';
        if (citacion) citacion.value = trigger.dataset.modalCitacion || '';
    }
}

function initFollowupModals(doc = document, win = window) {
    qsa(doc, '[data-seg-modal]').forEach(function (btn) {
        if (btn.dataset.segModalBound === 'true') return;
        btn.addEventListener('click', function () {
            const modalId = btn.dataset.segModal;
            const dialog = modalId && typeof doc.getElementById === 'function' ? doc.getElementById(modalId) : null;
            poblarModalDesdeBoton(dialog, btn);
            abrirDialogo(dialog, win);
        });
        btn.dataset.segModalBound = 'true';
    });

    qsa(doc, '[data-seg-close]').forEach(function (btn) {
        if (btn.dataset.segCloseBound === 'true') return;
        btn.addEventListener('click', function () {
            const modalId = btn.dataset.segClose;
            const dialog = modalId && typeof doc.getElementById === 'function' ? doc.getElementById(modalId) : null;
            cerrarDialogo(dialog, win);
        });
        btn.dataset.segCloseBound = 'true';
    });

    const prefill = qs(doc, '[data-seg-prefill-accion]');
    if (prefill && prefill.dataset.segPrefillHandled !== 'true' && typeof doc.getElementById === 'function') {
        prefill.dataset.segPrefillHandled = 'true';
        const accion = prefill.dataset.segPrefillAccion;
        const aprendizId = prefill.dataset.segPrefillAprendiz || '';
        const notaId = prefill.dataset.segPrefillNota || '';
        const texto = prefill.dataset.segPrefillTexto || '';
        if (accion === 'caso') {
            const modal = doc.getElementById('modal-caso-manual');
            if (modal) {
                const sel = modal.querySelector('[name="aprendiz_id"]');
                const notaInput = modal.querySelector('[name="nota_observador_id"]');
                const motivoInput = modal.querySelector('[name="motivo"]');
                if (sel && aprendizId) sel.value = aprendizId;
                if (notaInput) notaInput.value = notaId;
                if (motivoInput && texto) motivoInput.value = texto;
                abrirDialogo(modal, win);
            }
        } else if (accion === 'llamado' && aprendizId) {
            const card = doc.getElementById(`caso-${aprendizId}`);
            const btn = card ? card.querySelector('[data-seg-modal="modal-llamado"]') : null;
            const modal = doc.getElementById('modal-llamado');
            if (modal && btn) {
                poblarModalDesdeBoton(modal, btn);
                const desc = modal.querySelector('[name="descripcion"]');
                if (desc && texto) desc.value = texto;
                abrirDialogo(modal, win);
            }
        }
    }

    const hash = win && win.location ? win.location.hash : '';
    if (hash && hash.length > 1 && typeof doc.getElementById === 'function') {
        const target = doc.getElementById(hash.slice(1));
        const expand = target ? target.querySelector('details.seg-expand') : null;
        if (expand) expand.open = true;
    }
}

function initSeguimientoWorkspace(doc = document, win = window) {
    initFollowupFilters(doc, win);
    initFollowupModals(doc, win);
    const modulo = (win && win.SeguimientoPestanas) || pestanasNode;
    if (modulo && typeof modulo.init === 'function') modulo.init(doc, win);
}

/** Inicializa al cargar y tras cada intercambio de htmx. */
function registrar(doc, win) {
    const iniciar = () => initSeguimientoWorkspace(doc, win);
    doc.addEventListener('DOMContentLoaded', iniciar);
    doc.body.addEventListener('htmx:afterSwap', iniciar);
    return iniciar;
}

if (typeof module !== 'undefined' && module.exports) {
    const extra = pestanasNode || {};
    module.exports = {
        initFollowupFilters,
        initFollowupModals,
        initPlanesFilters: extra.initPlanesFilters,
        initNovedadesWorkspace: extra.initNovedadesWorkspace,
        initObservadorWorkspace: extra.initObservadorWorkspace,
        initSeguimientoWorkspace,
        registrar,
    };
}
if (typeof window !== 'undefined' && typeof document !== 'undefined') registrar(document, window);
