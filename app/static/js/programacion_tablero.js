/**
 * Controlador principal del tablero unificado: estado, filtros en vivo, bandeja en 2 pasos,
 * modo «Tocar origen → Tocar destino», inspector lateral, deshacer y diálogo de conflictos.
 */
(function (raiz) {
    'use strict';

    function obtenerModulo(win, nombre, ruta) {
        if (win && win[nombre]) return win[nombre];
        if (typeof require === 'function') {
            try { return require(ruta); } catch (e) { return null; }
        }
        return raiz[nombre] || null;
    }

    function leerEstadoInicial(doc) {
        const script = doc.getElementById('prg-tablero-datos');
        if (!script || !script.textContent) return null;
        try { return JSON.parse(script.textContent); } catch (e) { return null; }
    }

    function construirBaseParams(tablero) {
        const per = (tablero && tablero.periodo) || {};
        const fil = (tablero && tablero.filtros) || {};
        return {
            vista: per.vista || 'mes',
            perspectiva: per.eje === 'fichas' ? 'programas' : 'equipos',
            fecha: per.fecha || '',
            equipo: fil.equipo ? String(fil.equipo) : '',
            programa: fil.programa || '',
            jornada_filtro: fil.jornada || '',
        };
    }

    function serializarInspector(form) {
        const datos = {};
        const dias = [];
        Array.from(form.elements || []).forEach(function (el) {
            if (!el || !el.name) return;
            if (el.name === 'dias_semana') {
                if (el.checked) dias.push(el.value);
            } else if (el.type === 'checkbox') {
                datos[el.name] = el.checked ? '1' : '';
            } else {
                datos[el.name] = el.value;
            }
        });
        datos.dias_semana = dias;
        return datos;
    }

    function abrirModalConDatos(doc, win, destino) {
        const form = doc.getElementById('form-asignacion');
        if (!win.Programacion || !win.Programacion.prepararNuevo || !form) return false;
        win.Programacion.prepararNuevo(form, {
            instructor: destino.instructor_id || '',
            ficha: destino.ficha_id || '',
            jornada: destino.jornada,
            inicio: destino.fecha_inicio,
            fin: destino.fecha_fin,
            dias: (destino.dias_semana || [0, 1, 2, 3, 4]).join(','),
        });
        if (destino.competencia && form.elements && form.elements.competencia) {
            form.elements.competencia.value = destino.competencia;
        }
        if (typeof win.abrirModal === 'function') win.abrirModal('modal-asignacion');
        return true;
    }

    function initTablero(doc, win) {
        const root = doc.querySelector('[data-prg-workspace]');
        if (!root) return null;
        const inicial = leerEstadoInicial(doc);
        if (!inicial) return null;
        const motor = obtenerModulo(win, 'ProgramacionTableroMotor', './programacion_tablero_motor.js');
        const render = obtenerModulo(win, 'ProgramacionTableroRender', './programacion_tablero_render.js');
        const paneles = obtenerModulo(win, 'ProgramacionTableroPaneles', './programacion_tablero_paneles.js');
        const gestos = obtenerModulo(win, 'ProgramacionTableroGestos', './programacion_tablero_gestos.js');
        if (!motor || !render || !paneles || !gestos) return null;

        const buscar = win.fetch ? win.fetch.bind(win) : function () { return Promise.reject(new Error('sin fetch')); };
        const csrf = (root.dataset && root.dataset.csrf) || '';
        const dom = {
            doc: doc,
            tituloRango: doc.getElementById('prg-titulo-rango'),
            alertasConteo: doc.getElementById('prg-alertas-conteo'),
            alertasLista: doc.getElementById('prg-alertas-lista'),
            resumenProgramas: doc.getElementById('prg-resumen-programas'),
            panelResumen: doc.getElementById('prg-panel-resumen'),
            bandeja: doc.getElementById('prg-bandeja'),
            bandejaFichas: doc.getElementById('prg-bandeja-fichas'),
            bandejaComps: doc.getElementById('prg-bandeja-competencias'),
            buscarFicha: doc.getElementById('prg-bandeja-buscar-ficha'),
            soloDescubiertas: doc.getElementById('prg-bandeja-solo-descubiertas'),
            buscarComp: doc.getElementById('prg-bandeja-buscar-comp'),
            nuevaCompWrap: doc.getElementById('prg-bandeja-nueva-comp'),
            nuevaCompInput: doc.getElementById('prg-nueva-comp-input'),
            pincelBanner: doc.getElementById('prg-pincel-activo'),
            tableroContenido: doc.getElementById('prg-tablero-contenido'),
            inspector: doc.getElementById('prg-inspector'),
            toast: doc.getElementById('prg-toast'),
            dialogBackdrop: doc.getElementById('prg-resolucion-backdrop'),
            dialog: doc.getElementById('prg-resolucion-dialog'),
            enlaceExportar: doc.getElementById('prg-enlace-exportar'),
            kpis: {
                ocupacion: root.querySelector('[data-prg-kpi="ocupacion"]'),
                sin_programacion: root.querySelector('[data-prg-kpi="sin_programacion"]'),
                con_dias_libres: root.querySelector('[data-prg-kpi="con_dias_libres"]'),
                pasados_de_horas: root.querySelector('[data-prg-kpi="pasados_de_horas"]'),
                bajos_de_horas: root.querySelector('[data-prg-kpi="bajos_de_horas"]'),
                fichas_sin_cobertura: root.querySelector('[data-prg-kpi="fichas_sin_cobertura"]'),
            },
        };

        const state = {
            tablero: inicial,
            fichaActivaId: null,
            competenciasCache: {},
            cargandoComp: false,
            pincelActivo: null,
            modoMover: null,
            arrastre: null,
            pintado: null,
            resize: null,
            dialogAcciones: [],
            ultimoUndo: null,
            ui: { soloHuecos: false, inspectorId: null, enfoqueId: null, enfoqueTipo: null },
        };

        function fichaPorId(id) {
            return (state.tablero.fichas_bandeja || []).find(function (f) { return String(f.id) === String(id); }) || null;
        }

        function asigPorId(id) {
            return (state.tablero.asignaciones || []).find(function (a) { return String(a.id) === String(id); }) || null;
        }

        function actualizarBotonesCabecera() {
            const per = state.tablero.periodo || {};
            root.querySelectorAll('[data-prg-eje]').forEach(function (btn) {
                const activo = btn.dataset.prgEje === per.eje;
                btn.classList.toggle('btn-primary', activo);
                btn.classList.toggle('btn-outline', !activo);
                btn.setAttribute('aria-pressed', activo ? 'true' : 'false');
            });
            root.querySelectorAll('[data-prg-vista]').forEach(function (btn) {
                const activo = btn.dataset.prgVista === per.vista;
                btn.classList.toggle('btn-primary', activo);
                btn.classList.toggle('btn-outline', !activo);
                btn.setAttribute('aria-pressed', activo ? 'true' : 'false');
            });
            if (dom.enlaceExportar) {
                dom.enlaceExportar.href = motor.construirUrlExportar(root.dataset.urlExportar || '/programacion/exportar.xlsx', state.tablero);
            }
        }

        function sincronizarUrl() {
            if (!win.history || !win.history.replaceState) return;
            const per = state.tablero.periodo || {};
            const fil = state.tablero.filtros || {};
            const q = new URLSearchParams();
            q.set('vista', per.vista || 'mes');
            q.set('perspectiva', per.eje === 'fichas' ? 'programas' : 'equipos');
            if (per.fecha) q.set('fecha', per.fecha);
            if (fil.equipo) q.set('equipo', String(fil.equipo));
            if (fil.programa) q.set('programa', fil.programa);
            if (fil.jornada) q.set('jornada', fil.jornada);
            win.history.replaceState(null, '', '/programacion/?' + q.toString());
        }

        function renderTodo() {
            render.renderizarResumenYAlertas(dom, state.tablero);
            actualizarBotonesCabecera();
            render.renderizarBandejaFichas(
                dom.bandejaFichas, state.tablero.fichas_bandeja, state.fichaActivaId,
                dom.buscarFicha ? dom.buscarFicha.value : '',
                Boolean(dom.soloDescubiertas && dom.soloDescubiertas.checked)
            );
            const fichaActiva = state.fichaActivaId ? fichaPorId(state.fichaActivaId) : null;
            const comps = fichaActiva ? (state.competenciasCache[fichaActiva.id] || []) : [];
            if (dom.buscarComp) dom.buscarComp.hidden = !fichaActiva;
            if (dom.nuevaCompWrap) dom.nuevaCompWrap.hidden = !fichaActiva;
            render.renderizarBandejaCompetencias(dom.bandejaComps, fichaActiva, comps, state.pincelActivo, state.cargandoComp, dom.buscarComp ? dom.buscarComp.value : '');
            render.renderizarPincelActivo(dom.pincelBanner, state.pincelActivo, state.modoMover);
            render.renderizarTablero(dom.tableroContenido, state.tablero, state.ui);
            paneles.renderizarInspector(dom.inspector, state.ui.inspectorId ? asigPorId(state.ui.inspectorId) : null, state.tablero);
            if (win.lucide && typeof win.lucide.createIcons === 'function') win.lucide.createIcons();
        }

        function mostrarToast(mensaje, tipo, undo) {
            state.ultimoUndo = undo || null;
            paneles.renderizarToast(dom.toast, { mensaje: mensaje, tipo: tipo, undo: undo });
        }

        function abrirDialogo(titulo, mensaje, botones) {
            state.dialogAcciones = botones.map(function (b) { return b.accion; });
            paneles.renderizarDialogoResolucion(dom.dialogBackdrop, dom.dialog, { titulo: titulo, mensaje: mensaje, botones: botones });
        }

        function cerrarDialogo() {
            state.dialogAcciones = [];
            paneles.renderizarDialogoResolucion(dom.dialogBackdrop, dom.dialog, null);
        }

        function cargarTablero(overrides) {
            const per = state.tablero.periodo || {};
            const fil = state.tablero.filtros || {};
            const p = Object.assign({
                vista: per.vista, perspectiva: per.eje === 'fichas' ? 'programas' : 'equipos',
                fecha: per.fecha, equipo: fil.equipo || '', programa: fil.programa || '', jornada: fil.jornada || '',
            }, overrides || {});
            const qs = new URLSearchParams();
            Object.keys(p).forEach(function (k) { if (p[k]) qs.set(k, String(p[k])); });
            const url = (root.dataset.urlTablero || '/programacion/tablero') + '?' + qs.toString();
            return buscar(url, { headers: { Accept: 'application/json' }, credentials: 'same-origin' })
                .then(function (r) { return r && r.ok ? r.json() : null; })
                .then(function (data) {
                    if (!data) return null;
                    state.tablero = data;
                    sincronizarUrl();
                    renderTodo();
                    return data;
                });
        }

        function seleccionarFichaBandeja(fichaId) {
            state.fichaActivaId = fichaId;
            const ficha = fichaPorId(fichaId);
            if (!ficha) { renderTodo(); return Promise.resolve([]); }
            if (state.competenciasCache[ficha.id]) { renderTodo(); return Promise.resolve(state.competenciasCache[ficha.id]); }
            state.cargandoComp = true;
            renderTodo();
            const url = ficha.url_competencias || ('/programacion/fichas/' + ficha.id + '/competencias?detalle=1');
            return buscar(url, { headers: { Accept: 'application/json' }, credentials: 'same-origin' })
                .then(function (r) { return r && r.ok ? r.json() : []; })
                .catch(function () { return []; })
                .then(function (lista) {
                    state.competenciasCache[ficha.id] = Array.isArray(lista) ? lista : [];
                    state.cargandoComp = false;
                    renderTodo();
                    return state.competenciasCache[ficha.id];
                });
        }

        function postInline(url, bodyObj) {
            const payload = Object.assign({}, construirBaseParams(state.tablero), bodyObj || {}, { inline: '1' });
            return buscar(url, {
                method: 'POST',
                body: JSON.stringify(payload),
                headers: { 'Content-Type': 'application/json', Accept: 'application/json', 'X-CSRFToken': csrf, 'X-Prg-Inline': '1' },
                credentials: 'same-origin',
            }).then(function (r) {
                return Promise.resolve(r.json()).then(function (data) {
                    return { ok: r.ok && data && data.ok !== false, status: r.status, data: data || {} };
                });
            }).then(function (res) {
                if (res.ok && res.data.tablero) {
                    state.tablero = res.data.tablero;
                    state.competenciasCache = {};
                    if (res.data.asignacion_id === null) state.ui.inspectorId = null;
                    renderTodo();
                    mostrarToast(res.data.mensaje || 'Cambio guardado.', 'success', res.data.undo || null);
                } else if (!res.ok) {
                    mostrarToast(res.data.error || 'No se pudo completar la acción.', 'error', null);
                }
                return res;
            }).catch(function () {
                mostrarToast('Error de conexión con el servidor.', 'error', null);
                return { ok: false, status: 0, data: {} };
            });
        }

        function construirDestino(slotEl, origen) {
            const colIdx = Number(slotEl.dataset.col);
            const esSemana = state.tablero.periodo.vista === 'semana';
            const rango = motor.calcularRangoDesdeColumnas(state.tablero.columnas, colIdx, colIdx, esSemana);
            const eje = state.tablero.periodo.eje;
            const instId = eje === 'instructores' ? Number(slotEl.dataset.instructorId) : Number(origen.instructor_id || 0);
            const fichaId = eje === 'fichas' ? Number(slotEl.dataset.fichaId) : Number(origen.ficha_id || state.fichaActivaId || 0);
            return Object.assign({
                instructor_id: instId, ficha_id: fichaId, competencia: origen.competencia || '',
                es_transversal: Boolean(origen.es_transversal), es_apoyo_transversal: Boolean(origen.es_apoyo_transversal),
                permitir_traslape_ficha: Boolean(origen.permitir_traslape_ficha), jornada: slotEl.dataset.jornada,
                barraObjetivoId: slotEl.dataset.barraObjetivoId ? Number(slotEl.dataset.barraObjetivoId) : null,
            }, rango);
        }

        function ejecutarMutacion(origen, destino, opts) {
            const extra = opts || {};
            if (extra.intercambiarConId) {
                return postInline(root.dataset.urlIntercambiar || '/programacion/asignaciones/intercambiar', {
                    asignacion_a_id: origen.id, asignacion_b_id: extra.intercambiarConId,
                    permitir_traslape_ficha: extra.permitir_traslape_ficha ? '1' : '',
                });
            }
            const body = {
                instructor_id: destino.instructor_id, ficha_id: destino.ficha_id, competencia: destino.competencia || '',
                fecha_inicio: destino.fecha_inicio, fecha_fin: destino.fecha_fin,
                dias_semana: destino.dias_semana || [0, 1, 2, 3, 4], jornada: destino.jornada, modo: 'semanas',
                es_apoyo_transversal: (destino.es_apoyo_transversal || extra.es_apoyo_transversal) ? '1' : '',
                permitir_traslape_ficha: (destino.permitir_traslape_ficha || extra.permitir_traslape_ficha) ? '1' : '',
                ambiente_id: origen.ambiente_id ? String(origen.ambiente_id) : '',
                permitir_compartir_ambiente: origen.permitir_compartir_ambiente ? '1' : '',
                motivo_ambiente_compartido: origen.motivo_ambiente_compartido || '',
                horas_sesion: origen.horas_sesion != null ? String(origen.horas_sesion) : '',
                observacion: origen.observacion || '',
            };
            if (extra.soloLibres) return postInline(root.dataset.urlSoloLibres || '/programacion/asignaciones/solo-libres', body);
            if (origen.tipo === 'barra' && origen.duplicar) return postInline('/programacion/asignaciones/' + origen.id + '/duplicar', body);
            if (origen.tipo === 'barra') { state.modoMover = null; return postInline('/programacion/asignaciones/' + origen.id, body); }
            return postInline(root.dataset.urlCrear || '/programacion/asignaciones', body);
        }

        function confirmarYSoltar(origen, destino) {
            if (!destino.instructor_id && destino.ficha_id && abrirModalConDatos(doc, win, destino)) return;
            if (!destino.instructor_id || !destino.ficha_id) {
                mostrarToast('Elige primero una ficha y competencia en la bandeja o selecciona un instructor.', 'warning', null);
                return;
            }
            const evalRes = motor.evaluarDestinoDrop(state.tablero, origen, destino);
            if (evalRes.estado === 'verde') { ejecutarMutacion(origen, destino); return; }
            const mapaDialogo = {
                intercambiar: ['Intercambiar instructores', 'Intercambiar', { intercambiarConId: evalRes.intercambioConId }],
                solo_libres: ['Choque parcial de horario', 'Asignar solo días libres', { soloLibres: true }],
                confirmar_transversal: ['Apoyo transversal en otro equipo', 'Confirmar apoyo transversal', { es_apoyo_transversal: true }],
                permitir_traslape: ['La ficha ya está cubierta', 'Permitir traslape / co-docencia', { permitir_traslape_ficha: true }],
            };
            const cfg = mapaDialogo[evalRes.accionSugerida];
            if (cfg) {
                abrirDialogo(cfg[0], evalRes.mensaje, [
                    { etiqueta: 'Cancelar', clase: 'btn-ghost', accion: cerrarDialogo },
                    { etiqueta: cfg[1], clase: 'btn-primary', accion: function () { cerrarDialogo(); ejecutarMutacion(origen, destino, cfg[2]); } },
                ]);
                return;
            }
            mostrarToast(evalRes.mensaje, 'error', null);
        }

        function manejarClic(ev) {
            const target = ev.target && ev.target.closest ? ev.target : null;
            if (!target) return;
            const dlgBtn = target.closest('[data-prg-dialog-opcion]');
            if (dlgBtn) { const fn = state.dialogAcciones[Number(dlgBtn.dataset.prgDialogOpcion)]; if (typeof fn === 'function') fn(); return; }
            if (target.closest('#prg-toggle-resumen')) {
                const abierto = dom.panelResumen.hidden;
                dom.panelResumen.hidden = !abierto;
                target.closest('#prg-toggle-resumen').setAttribute('aria-expanded', abierto ? 'true' : 'false');
                return;
            }
            if (target.closest('#prg-abrir-bandeja')) { dom.bandeja.classList.add('is-open'); target.closest('#prg-abrir-bandeja').setAttribute('aria-expanded', 'true'); return; }
            if (target.closest('#prg-cerrar-bandeja')) {
                dom.bandeja.classList.remove('is-open');
                const btnAbr = doc.getElementById('prg-abrir-bandeja');
                if (btnAbr) btnAbr.setAttribute('aria-expanded', 'false');
                return;
            }
            const navBtn = target.closest('[data-prg-nav]');
            if (navBtn) {
                const modo = navBtn.dataset.prgNav;
                cargarTablero({ fecha: modo === 'anterior' ? state.tablero.periodo.anterior : (modo === 'siguiente' ? state.tablero.periodo.siguiente : state.tablero.periodo.hoy) });
                return;
            }
            const ejeBtn = target.closest('[data-prg-eje]');
            if (ejeBtn) { cargarTablero({ perspectiva: ejeBtn.dataset.prgEje === 'fichas' ? 'programas' : 'equipos' }); return; }
            const vistaBtn = target.closest('[data-prg-vista]');
            if (vistaBtn) { cargarTablero({ vista: vistaBtn.dataset.prgVista }); return; }
            const fichaCard = target.closest('[data-prg-elegir-ficha]');
            if (fichaCard) { seleccionarFichaBandeja(fichaCard.dataset.prgElegirFicha); return; }
            const compCard = target.closest('[data-prg-comp-card]');
            if (compCard) {
                state.modoMover = null;
                state.pincelActivo = { tipo: 'bandeja', ficha_id: Number(compCard.dataset.fichaId), ficha_codigo: compCard.dataset.fichaCodigo, competencia: compCard.dataset.competencia, es_transversal: compCard.dataset.esTransversal === '1' };
                renderTodo();
                return;
            }
            if (target.closest('#prg-nueva-comp-usar')) {
                const nombre = String(dom.nuevaCompInput ? dom.nuevaCompInput.value : '').trim();
                const ficha = fichaPorId(state.fichaActivaId);
                if (ficha && nombre) { state.pincelActivo = { tipo: 'bandeja', ficha_id: ficha.id, ficha_codigo: ficha.codigo, competencia: nombre, es_transversal: false }; renderTodo(); }
                return;
            }
            if (target.closest('[data-prg-limpiar-pincel]')) { state.pincelActivo = null; state.modoMover = null; renderTodo(); return; }
            const alertaBtn = target.closest('[data-prg-alerta-tipo]');
            if (alertaBtn) {
                if (alertaBtn.dataset.prgAlertaTipo === 'ficha' && alertaBtn.dataset.prgAlertaFicha) {
                    state.ui.enfoqueTipo = 'ficha'; state.ui.enfoqueId = alertaBtn.dataset.prgAlertaFicha;
                    seleccionarFichaBandeja(alertaBtn.dataset.prgAlertaFicha);
                } else if (alertaBtn.dataset.prgAlertaInstructor) {
                    state.ui.enfoqueTipo = 'instructor'; state.ui.enfoqueId = alertaBtn.dataset.prgAlertaInstructor;
                    renderTodo();
                }
                return;
            }
            const insBtn = target.closest('[data-prg-abrir-inspector]');
            if (insBtn) { state.ui.inspectorId = Number(insBtn.dataset.prgAbrirInspector); renderTodo(); return; }
            if (target.closest('[data-prg-cerrar-inspector]')) { state.ui.inspectorId = null; renderTodo(); return; }
            const moverBtn = target.closest('[data-prg-iniciar-mover]');
            if (moverBtn) {
                const asig = asigPorId(moverBtn.dataset.prgIniciarMover);
                if (asig) { state.pincelActivo = null; state.modoMover = Object.assign({ tipo: 'barra' }, asig); state.ui.inspectorId = null; renderTodo(); }
                return;
            }
            const dupBtn = target.closest('[data-prg-duplicar-siguiente]');
            if (dupBtn) {
                const asig = asigPorId(dupBtn.dataset.prgDuplicarSiguiente);
                const sig = asig ? motor.calcularSemanaSiguiente(asig, state.tablero.semanas) : null;
                if (asig && sig) postInline('/programacion/asignaciones/' + asig.id + '/duplicar', sig);
                return;
            }
            const libBtn = target.closest('[data-prg-liberar-semana]');
            if (libBtn) { postInline('/programacion/asignaciones/' + libBtn.dataset.prgLiberarSemana + '/liberar-tramo', { fecha_desde: libBtn.dataset.desde, fecha_hasta: libBtn.dataset.hasta }); return; }
            const delBtn = target.closest('[data-prg-eliminar-inline]');
            if (delBtn) { postInline('/programacion/asignaciones/' + delBtn.dataset.prgEliminarInline + '/eliminar', {}); return; }
            if (target.closest('[data-prg-deshacer]') && state.ultimoUndo) {
                const undoOp = state.ultimoUndo; state.ultimoUndo = null;
                postInline(root.dataset.urlDeshacer || '/programacion/deshacer', { undo: undoOp });
                return;
            }
            if (target.closest('[data-prg-cerrar-toast]')) { paneles.renderizarToast(dom.toast, null); return; }
            const slot = target.closest('[data-prg-slot]');
            if (slot) {
                if (state.modoMover) { confirmarYSoltar(state.modoMover, construirDestino(slot, state.modoMover)); return; }
                if (state.pincelActivo) { confirmarYSoltar(state.pincelActivo, construirDestino(slot, state.pincelActivo)); return; }
                abrirModalConDatos(doc, win, construirDestino(slot, {}));
            }
        }

        root.addEventListener('click', manejarClic);
        root.addEventListener('submit', function (ev) {
            const form = ev.target;
            if (!form || form.id !== 'prg-inspector-form') return;
            ev.preventDefault();
            const datos = serializarInspector(form);
            datos.modo = 'semanas';
            postInline('/programacion/asignaciones/' + form.dataset.id, datos);
        });
        ['prg-live-equipo', 'prg-live-programa', 'prg-live-jornada'].forEach(function (id) {
            const el = doc.getElementById(id);
            if (!el) return;
            el.addEventListener('change', function () { const ov = {}; ov[id.replace('prg-live-', '')] = el.value; cargarTablero(ov); });
        });
        const soloHuecos = doc.getElementById('prg-solo-huecos');
        if (soloHuecos) soloHuecos.addEventListener('change', function () { state.ui.soloHuecos = soloHuecos.checked; renderTodo(); });
        if (dom.buscarFicha) dom.buscarFicha.addEventListener('input', renderTodo);
        if (dom.soloDescubiertas) dom.soloDescubiertas.addEventListener('change', renderTodo);
        if (dom.buscarComp) dom.buscarComp.addEventListener('input', renderTodo);

        gestos.registrarGestosTablero({ root: root, doc: doc, state: state, motor: motor, asigPorId: asigPorId, construirDestino: construirDestino, confirmarYSoltar: confirmarYSoltar, postInline: postInline });
        renderTodo();
        return { state: state, cargarTablero: cargarTablero, seleccionarFichaBandeja: seleccionarFichaBandeja, renderTodo: renderTodo };
    }

    function arrancar(ventana) {
        const doc = ventana.document;
        if (doc.readyState === 'loading') {
            doc.addEventListener('DOMContentLoaded', initTablero.bind(null, doc, ventana));
            return false;
        }
        initTablero(doc, ventana);
        return true;
    }

    const api = { initTablero: initTablero, arrancar: arrancar };
    if (typeof module !== 'undefined' && module.exports) module.exports = api;
    else { raiz.ProgramacionTablero = api; arrancar(raiz); }
}(typeof window !== 'undefined' ? window : globalThis));
