/* Renderizado bajo demanda de aprendices y ficha pedagógica en el inspector del Gantt. */
(function (root) {
    'use strict';

    function normalizarTextoGantt(valor) {
        return String(valor ?? '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLocaleLowerCase('es-CO').trim();
    }

    function crearNodo(doc, tag, clase, texto) {
        const el = doc.createElement ? doc.createElement(tag) : null;
        if (!el) return null;
        if (clase) el.className = clase;
        if (texto !== undefined) el.textContent = texto;
        return el;
    }

    function renderAprendicesInline(doc, panel, evaluacionesCatalogo) {
        const contenedor = panel.querySelector ? panel.querySelector('[data-gantt-aprendices-inline]') : null;
        if (!contenedor || contenedor.dataset.montado === '1') return;
        const segId = contenedor.dataset.seguimientoId;
        const tramo = segId && evaluacionesCatalogo ? evaluacionesCatalogo[segId] : null;
        contenedor.dataset.montado = '1';

        if (!tramo || !tramo.aprendices || !doc.createElement) {
            const aviso = crearNodo(doc, 'p', 'pl-gantt-texto', 'Cargue el reporte de juicios evaluativos para consultar el listado de aprendices aquí.');
            if (aviso && contenedor.replaceChildren) contenedor.replaceChildren(aviso);
            return;
        }

        let estadoFiltro = 'pendiente';
        let rapFiltro = '';
        let textoFiltro = '';

        const controles = crearNodo(doc, 'div', 'pl-drawer-aprendices-controles');
        const inputBuscar = crearNodo(doc, 'input', 'pl-drawer-ficha-search');
        inputBuscar.type = 'search';
        inputBuscar.placeholder = 'Buscar aprendiz por nombre o documento...';
        inputBuscar.setAttribute('aria-label', 'Buscar aprendiz en este tramo');

        const selectRap = crearNodo(doc, 'select', 'pl-drawer-ficha-search');
        selectRap.setAttribute('aria-label', 'Filtrar por resultado de aprendizaje');
        const optTodos = crearNodo(doc, 'option', '', 'Todos los RAP del tramo');
        optTodos.value = '';
        selectRap.append(optTodos);
        for (const rap of tramo.resultados || []) {
            const opt = crearNodo(doc, 'option', '', rap.codigo ? `${rap.codigo} · ${rap.nombre}` : rap.nombre);
            opt.value = rap.id;
            selectRap.append(opt);
        }

        const barraEstados = crearNodo(doc, 'div', 'pl-drawer-aprendices-filtros');
        barraEstados.setAttribute('role', 'group');
        barraEstados.setAttribute('aria-label', 'Estado de evaluación de aprendices');
        const botonesEstado = [['pendiente', 'Pendientes'], ['evaluado', 'Evaluados'], ['todos', 'Todos']].map(([clave, etiqueta]) => {
            const btn = crearNodo(doc, 'button', '', etiqueta);
            btn.type = 'button';
            btn.setAttribute('aria-pressed', String(clave === estadoFiltro));
            btn.addEventListener('click', function () {
                estadoFiltro = clave;
                for (const b of botonesEstado) b.setAttribute('aria-pressed', String(b === btn));
                pintarLista();
            });
            barraEstados.append(btn);
            return btn;
        });

        const resumenLista = crearNodo(doc, 'small', 'pl-gantt-texto', '');
        const lista = crearNodo(doc, 'div', 'pl-drawer-aprendices-lista');
        controles.append(inputBuscar, selectRap, barraEstados, resumenLista);
        contenedor.replaceChildren(controles, lista);

        function pintarLista() {
            const fuente = rapFiltro ? ((tramo.resultados || []).find(r => r.id === rapFiltro) || tramo) : tramo;
            const q = normalizarTextoGantt(textoFiltro);
            const filasFiltradas = (fuente.aprendices || []).filter(ap => {
                const coincideEstado = estadoFiltro === 'todos' || (estadoFiltro === 'pendiente' ? ap.estado !== 'evaluado' : ap.estado === 'evaluado');
                const coincideTexto = !q || normalizarTextoGantt(`${ap.nombre || ''} ${ap.documento || ''}`).includes(q);
                return coincideEstado && coincideTexto;
            });

            resumenLista.textContent = `${filasFiltradas.length} de ${(fuente.aprendices || []).length} aprendices`;
            lista.replaceChildren();
            if (!filasFiltradas.length) {
                lista.append(crearNodo(doc, 'p', 'pl-gantt-texto', 'No hay aprendices que coincidan con el filtro seleccionado.'));
                return;
            }
            for (const ap of filasFiltradas) {
                const card = crearNodo(doc, 'article', 'pl-drawer-aprendiz-card');
                const top = crearNodo(doc, 'div', 'pl-drawer-aprendiz-top');
                const info = crearNodo(doc, 'div', '');
                info.append(crearNodo(doc, 'strong', '', ap.nombre || 'Sin nombre'), crearNodo(doc, 'small', '', ` · Doc. ${ap.documento || '—'}`));
                const estadoTxt = ap.estado === 'evaluado' ? 'Evaluado' : (ap.estado === 'parcial' ? 'Parcial' : 'Pendiente');
                const tono = ap.estado === 'evaluado' ? 'success' : (ap.estado === 'parcial' ? 'warning' : 'neutral');
                top.append(info, crearNodo(doc, 'span', `pl-chip pl-chip-sm pl-tone-${tono} is-tone`, estadoTxt));
                card.append(top);
                if (!rapFiltro && ap.total) {
                    card.append(crearNodo(doc, 'small', 'pl-gantt-texto', `${ap.evaluados} de ${ap.total} RAP evaluados`));
                } else if (ap.juicio) {
                    card.append(crearNodo(doc, 'small', 'pl-gantt-texto', `${ap.juicio}${ap.instructor ? ' · ' + ap.instructor : ''}`));
                }
                lista.append(card);
            }
        }

        inputBuscar.addEventListener('input', function () { textoFiltro = inputBuscar.value; pintarLista(); });
        selectRap.addEventListener('change', function () { rapFiltro = selectRap.value; pintarLista(); });
        pintarLista();
    }

    function renderFichaInline(doc, panel, pedagogicoCatalogo, win) {
        const contenedor = panel.querySelector ? panel.querySelector('[data-gantt-ficha-inline]') : null;
        if (!contenedor || contenedor.dataset.montado === '1') return;
        const nombre = contenedor.dataset.competenciaNombre || panel.dataset.nombre || '';
        const cat = win && win.PlaneacionCatalogo ? win.PlaneacionCatalogo : null;
        if (!cat || !cat.buscarEnCatalogo || !cat.renderVistaIntegral || !doc.createElement) return;

        const dato = cat.buscarEnCatalogo(pedagogicoCatalogo, nombre);
        contenedor.dataset.montado = '1';
        if (!dato) {
            contenedor.replaceChildren(crearNodo(doc, 'p', 'pl-gantt-texto', 'Cargue el Programa de Formación (.pdf) para consultar saberes, criterios de evaluación y perfil docente.'));
            return;
        }

        const toolbar = crearNodo(doc, 'div', 'pl-drawer-ficha-toolbar');
        const input = crearNodo(doc, 'input', 'pl-drawer-ficha-search');
        input.type = 'search';
        input.placeholder = 'Filtrar saberes, criterios o perfil docente...';
        input.setAttribute('aria-label', 'Filtrar ficha pedagógica');
        const cuerpo = crearNodo(doc, 'div', '');
        cuerpo.innerHTML = cat.renderVistaIntegral(dato, '');
        input.addEventListener('input', function () { cuerpo.innerHTML = cat.renderVistaIntegral(dato, input.value); });
        toolbar.append(input);
        contenedor.replaceChildren(toolbar, cuerpo);
    }

    const api = { normalizarTextoGantt, crearNodo, renderAprendicesInline, renderFichaInline };
    if (typeof module !== 'undefined' && module.exports) module.exports = api;
    if (root) root.PlaneacionGanttInspector = api;
})(typeof window !== 'undefined' ? window : globalThis);
