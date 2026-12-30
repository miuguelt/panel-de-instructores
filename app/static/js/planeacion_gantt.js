/* Cronograma unificado: filtros, búsqueda, fases plegables, tooltip e inspector lateral. */
'use strict';

function normalizarTextoGantt(valor) {
    return String(valor ?? '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLocaleLowerCase('es-CO').trim();
}

function initPlaneacionGantt(doc = document) {
    const seccion = doc.getElementById('seccion-gantt');
    const drawer = doc.getElementById('pl-gantt-evento');
    if (!seccion || !drawer) return;

    const shell = doc.getElementById('pl-gantt-shell');
    const paneles = [...drawer.querySelectorAll('[data-gantt-detalle]')];
    const filas = [...seccion.querySelectorAll('.pl-gantt-item')];
    const grupos = [...seccion.querySelectorAll('.pl-gantt-grupo')];
    const filtros = [...seccion.querySelectorAll('.pl-filter-btn')];
    const buscador = doc.getElementById('pl-gantt-buscar');
    const botonFases = doc.getElementById('pl-gantt-fases-toggle');
    const columnas = doc.getElementById('pl-gantt-columnas');
    const tooltip = doc.getElementById('pl-gantt-tooltip');
    const botonPrev = doc.getElementById('pl-gantt-prev');
    const botonNext = doc.getElementById('pl-gantt-next');
    const botonCerrar = doc.getElementById('pl-gantt-evento-cerrar');
    const contador = doc.getElementById('pl-gantt-contador');
    const vacio = doc.getElementById('pl-gantt-vacio');
    const resetBtn = seccion.querySelector('[data-gantt-reset]');

    const win = doc.defaultView || (typeof window !== 'undefined' ? window : null);
    const inspector = (win && win.PlaneacionGanttInspector)
        || (typeof require === 'function' ? require('./planeacion_gantt_inspector.js') : null);
    const movil = win && win.matchMedia ? win.matchMedia('(max-width: 599px)') : { matches: false, addEventListener() {} };
    let columnaElegida = false;
    let filtroActivo = 'all';
    let origen = null;
    let panelActivo = null;

    function leerJson(id) {
        const nodo = doc.getElementById(id);
        if (!nodo || !nodo.textContent) return null;
        try { return JSON.parse(nodo.textContent); }
        catch (_) { return null; }
    }

    const evaluacionesCatalogo = leerJson('pl-evaluaciones-json') || {};
    const pedagogicoCatalogo = leerJson('pl-catalogo-json') || {};

    function mostrarColumna(oculta) {
        seccion.classList.toggle('is-labels-hidden', oculta);
        if (!columnas) return;
        columnas.setAttribute('aria-expanded', String(!oculta));
        columnas.setAttribute('aria-pressed', String(oculta));
        columnas.textContent = oculta ? 'Mostrar columna' : 'Ocultar columna';
    }
    mostrarColumna(Boolean(movil.matches));
    if (columnas) {
        columnas.addEventListener('click', function () {
            columnaElegida = true;
            mostrarColumna(!seccion.classList.contains('is-labels-hidden'));
        });
    }
    if (movil.addEventListener) {
        movil.addEventListener('change', function (evento) {
            if (!columnaElegida) mostrarColumna(evento.matches);
        });
    }

    function actualizarBotonFases() {
        if (!botonFases || !grupos.length) return;
        const todasColapsadas = grupos.every(g => g.classList.contains('is-collapsed'));
        botonFases.textContent = todasColapsadas ? 'Expandir fases' : 'Contraer fases';
        botonFases.setAttribute('aria-pressed', String(todasColapsadas));
    }

    function toggleGrupo(grupo, colapsar) {
        grupo.classList.toggle('is-collapsed', colapsar);
        const btn = grupo.querySelector ? grupo.querySelector('[data-fase-toggle]') : null;
        if (btn) btn.setAttribute('aria-expanded', String(!colapsar));
        actualizarBotonFases();
    }

    for (const grupo of grupos) {
        const btn = grupo.querySelector ? grupo.querySelector('[data-fase-toggle]') : null;
        if (btn) {
            btn.addEventListener('click', function () { toggleGrupo(grupo, !grupo.classList.contains('is-collapsed')); });
        }
    }
    if (botonFases) {
        botonFases.addEventListener('click', function () {
            const colapsar = !grupos.every(g => g.classList.contains('is-collapsed'));
            for (const grupo of grupos) toggleGrupo(grupo, colapsar);
        });
    }

    function aplicarFiltros(filtro = filtroActivo) {
        filtroActivo = filtro;
        const consulta = buscador ? normalizarTextoGantt(buscador.value) : '';
        let visibles = 0;

        for (const fila of filas) {
            const coincideTipoOEstado = filtro === 'all' || fila.dataset.type === filtro || fila.dataset.status === filtro;
            const textoFila = normalizarTextoGantt(fila.dataset.search || fila.textContent || '');
            fila.hidden = !(coincideTipoOEstado && (!consulta || textoFila.includes(consulta)));
            if (!fila.hidden) visibles++;
        }

        for (const grupo of grupos) {
            const tieneVisibles = [...grupo.querySelectorAll('.pl-gantt-item')].some(fila => !fila.hidden);
            grupo.hidden = !tieneVisibles;
            if (consulta && tieneVisibles && grupo.classList.contains('is-collapsed')) toggleGrupo(grupo, false);
        }

        for (const boton of filtros) {
            const activo = boton.dataset.filter === filtro;
            boton.classList.toggle('is-active', activo);
            boton.setAttribute('aria-pressed', String(activo));
        }
        if (contador) contador.textContent = `${visibles} de ${filas.length} competencias`;
        if (vacio) vacio.hidden = visibles > 0;
        actualizarNavegacionDrawer();
    }

    for (const boton of filtros) boton.addEventListener('click', function () { aplicarFiltros(boton.dataset.filter); });
    if (buscador) buscador.addEventListener('input', function () { aplicarFiltros(filtroActivo); });
    if (resetBtn) {
        resetBtn.addEventListener('click', function () {
            if (buscador) buscador.value = '';
            aplicarFiltros('all');
        });
    }
    aplicarFiltros('all');

    function activarPestana(panel, nombre, enfocar = false) {
        for (const tab of panel.querySelectorAll('[data-gantt-tab]')) {
            const activa = tab.dataset.ganttTab === nombre;
            tab.setAttribute('aria-selected', String(activa));
            tab.tabIndex = activa ? 0 : -1;
            if (activa && enfocar && tab.focus) tab.focus();
        }
        for (const contenido of panel.querySelectorAll('[data-gantt-pane]')) {
            contenido.hidden = contenido.dataset.ganttPane !== nombre;
        }
        if (inspector && nombre === 'aprendices') inspector.renderAprendicesInline(doc, panel, evaluacionesCatalogo);
        if (inspector && nombre === 'ficha') inspector.renderFichaInline(doc, panel, pedagogicoCatalogo, win);
    }

    for (const panel of paneles) {
        const tabs = [...panel.querySelectorAll('[data-gantt-tab]')];
        for (const [indice, tab] of tabs.entries()) {
            tab.addEventListener('click', function () { activarPestana(panel, tab.dataset.ganttTab); });
            tab.addEventListener('keydown', function (evento) {
                const destinos = { ArrowRight: (indice + 1) % tabs.length, ArrowLeft: (indice + tabs.length - 1) % tabs.length, Home: 0, End: tabs.length - 1 };
                if (!(evento.key in destinos)) return;
                evento.preventDefault();
                activarPestana(panel, tabs[destinos[evento.key]].dataset.ganttTab, true);
            });
        }
    }

    function botonesVisibles() {
        return [...seccion.querySelectorAll('[data-gantt-target]')].filter(btn => {
            const fila = btn.closest ? btn.closest('.pl-gantt-item') : null;
            return !fila || !fila.hidden;
        });
    }

    function actualizarNavegacionDrawer() {
        if (!botonPrev || !botonNext) return;
        if (!origen) { botonPrev.disabled = true; botonNext.disabled = true; return; }
        const lista = botonesVisibles();
        const idx = lista.indexOf(origen);
        botonPrev.disabled = idx <= 0;
        botonNext.disabled = idx < 0 || idx >= lista.length - 1;
    }

    function limpiarSeleccion() {
        for (const fila of filas) fila.classList.remove('is-selected');
        for (const btn of seccion.querySelectorAll('[data-gantt-target]')) btn.setAttribute('aria-expanded', 'false');
    }

    function abrirPanel(boton) {
        const panel = paneles.find(detalle => detalle.id === boton.dataset.ganttTarget);
        if (!panel) return;
        limpiarSeleccion();
        for (const detalle of paneles) detalle.hidden = detalle !== panel;
        const titulo = doc.getElementById('pl-gantt-evento-titulo');
        const contexto = doc.getElementById('pl-gantt-evento-contexto');
        if (titulo) titulo.textContent = panel.dataset.nombre || '';
        if (contexto) contexto.textContent = panel.dataset.contexto || '';
        activarPestana(panel, 'resumen');
        panelActivo = panel;
        origen = boton;
        const fila = boton.closest ? boton.closest('.pl-gantt-item') : null;
        if (fila) fila.classList.add('is-selected');
        boton.setAttribute('aria-expanded', 'true');
        drawer.hidden = false;
        if (shell) shell.classList.add('is-drawer-open');
        ocultarTooltip();
        actualizarNavegacionDrawer();
    }

    function cerrarDrawer() {
        if (drawer.hidden) return;
        drawer.hidden = true;
        if (shell) shell.classList.remove('is-drawer-open');
        limpiarSeleccion();
        if (panelActivo) panelActivo.hidden = true;
        panelActivo = null;
        if (origen && origen.focus) origen.focus();
        origen = null;
        actualizarNavegacionDrawer();
    }

    if (drawer.querySelectorAll) {
        for (const btnPed of drawer.querySelectorAll('[data-pedagogico-target]')) {
            btnPed.addEventListener('click', cerrarDrawer);
        }
    }
    for (const boton of seccion.querySelectorAll('[data-gantt-target]')) boton.addEventListener('click', function () { abrirPanel(boton); });
    if (botonCerrar) botonCerrar.addEventListener('click', cerrarDrawer);
    if (botonPrev) botonPrev.addEventListener('click', function () { const l = botonesVisibles(); const i = l.indexOf(origen); if (i > 0) abrirPanel(l[i - 1]); });
    if (botonNext) botonNext.addEventListener('click', function () { const l = botonesVisibles(); const i = l.indexOf(origen); if (i >= 0 && i < l.length - 1) abrirPanel(l[i + 1]); });
    doc.addEventListener('keydown', function (evento) {
        const modalAbierto = doc.querySelector && (doc.querySelector('dialog[open]') || doc.querySelector('#modal-pedagogico.is-open'));
        if (evento.key === 'Escape' && !drawer.hidden && !modalAbierto) cerrarDrawer();
    });

    function ocultarTooltip() { if (tooltip) tooltip.hidden = true; }

    function mostrarTooltip(boton) {
        if (!tooltip || !doc.createElement || !boton.dataset.tipTitulo) return;
        const crear = (tag, cls, txt) => { const n = doc.createElement(tag); if (cls) n.className = cls; if (txt !== undefined) n.textContent = txt; return n; };
        const filasTip = [
            ['Estado', boton.dataset.tipEstado], ['Planeado', boton.dataset.tipPlan],
            ['Ejecución real', boton.dataset.tipReal], ['Avance', boton.dataset.tipAvance],
            ['Carga', boton.dataset.tipHoras], ['Evaluación', boton.dataset.tipEvaluacion],
            ['Instructores', boton.dataset.tipInstructores],
        ].filter(([, valor]) => Boolean(valor));

        const dl = crear('dl', 'pl-gantt-tooltip-dl');
        for (const [clave, valor] of filasTip) {
            const filaEl = crear('div', '');
            filaEl.append(crear('dt', '', clave), crear('dd', '', valor));
            dl.append(filaEl);
        }
        tooltip.replaceChildren(crear('h4', '', boton.dataset.tipTitulo), dl);
        tooltip.hidden = false;
        if (boton.getBoundingClientRect && tooltip.getBoundingClientRect && win) {
            const r = boton.getBoundingClientRect();
            const tr = tooltip.getBoundingClientRect();
            tooltip.style.left = `${Math.round(Math.min(Math.max(r.left + r.width / 2 - tr.width / 2, 12), Math.max((win.innerWidth || 1024) - tr.width - 12, 12)))}px`;
            tooltip.style.top = `${Math.round(r.top - tr.height - 10 >= 12 ? r.top - tr.height - 10 : r.bottom + 10)}px`;
        }
    }

    if (tooltip) {
        for (const boton of seccion.querySelectorAll('[data-gantt-target]')) {
            boton.addEventListener('mouseenter', function () { mostrarTooltip(boton); });
            boton.addEventListener('mouseleave', ocultarTooltip);
            boton.addEventListener('focus', function () { mostrarTooltip(boton); });
            boton.addEventListener('blur', ocultarTooltip);
        }
    }
}

if (typeof module !== 'undefined' && module.exports) {
    module.exports = { initPlaneacionGantt, normalizarTextoGantt };
} else {
    initPlaneacionGantt();
}
