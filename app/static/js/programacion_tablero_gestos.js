/**
 * Manejadores de gestos del tablero unificado: arrastrar desde bandeja, mover/reasignar,
 * intercambio (swap), duplicar (Alt/Ctrl), estirar bordes (resize) y pintado horizontal.
 */
(function (raiz) {
    'use strict';

    function limpiarClasesSemaforo(doc) {
        if (!doc || !doc.querySelectorAll) return;
        doc.querySelectorAll('.prg-slot--verde, .prg-slot--ambar, .prg-slot--rojo, .prg-slot--pintando').forEach(function (el) {
            el.classList.remove('prg-slot--verde', 'prg-slot--ambar', 'prg-slot--rojo', 'prg-slot--pintando');
        });
    }

    function slotEnPunto(doc, ev) {
        if (!doc || !doc.elementsFromPoint) return null;
        return doc.elementsFromPoint(ev.clientX, ev.clientY).find(function (el) {
            return el.dataset && el.dataset.prgSlot;
        }) || null;
    }

    function registrarGestosTablero(ctx) {
        const root = ctx.root;
        const doc = ctx.doc;
        const state = ctx.state;
        const motor = ctx.motor;

        root.addEventListener('dragstart', function (ev) {
            if (ev.target && ev.target.closest && ev.target.closest('[data-prg-resize]')) {
                if (typeof ev.preventDefault === 'function') ev.preventDefault();
                return;
            }
            const comp = ev.target && ev.target.closest ? ev.target.closest('[data-prg-comp-card]') : null;
            const barra = ev.target && ev.target.closest ? ev.target.closest('[data-prg-barra]') : null;
            if (comp) {
                state.arrastre = {
                    tipo: 'bandeja',
                    ficha_id: Number(comp.dataset.fichaId),
                    ficha_codigo: comp.dataset.fichaCodigo,
                    competencia: comp.dataset.competencia,
                    es_transversal: comp.dataset.esTransversal === '1',
                };
            } else if (barra) {
                const asig = ctx.asigPorId(barra.dataset.id);
                if (!asig || !asig.puede_editar) {
                    if (typeof ev.preventDefault === 'function') ev.preventDefault();
                    return;
                }
                state.arrastre = Object.assign({ tipo: 'barra', duplicar: Boolean(ev.altKey || ev.ctrlKey) }, asig);
            }
            if (state.arrastre && ev.dataTransfer && ev.dataTransfer.setData) {
                ev.dataTransfer.setData('text/plain', String(state.arrastre.ficha_id || state.arrastre.id || 'prg'));
            }
        });

        root.addEventListener('dragover', function (ev) {
            if (!state.arrastre) return;
            const barraObj = ev.target && ev.target.closest ? ev.target.closest('[data-prg-barra]') : null;
            const slot = ev.target && ev.target.closest ? ev.target.closest('[data-prg-slot]') : null;
            if (!slot && !barraObj) return;
            if (typeof ev.preventDefault === 'function') ev.preventDefault();
            limpiarClasesSemaforo(doc);
            if (!slot) return;
            const orig = Object.assign({}, state.arrastre, { duplicar: Boolean(ev.altKey || ev.ctrlKey || state.arrastre.duplicar) });
            const evalRes = motor.evaluarDestinoDrop(state.tablero, orig, ctx.construirDestino(slot, orig));
            slot.classList.add('prg-slot--' + evalRes.estado);
        });

        root.addEventListener('drop', function (ev) {
            if (!state.arrastre) return;
            if (typeof ev.preventDefault === 'function') ev.preventDefault();
            const orig = Object.assign({}, state.arrastre, { duplicar: Boolean(ev.altKey || ev.ctrlKey || state.arrastre.duplicar) });
            state.arrastre = null;
            limpiarClasesSemaforo(doc);
            const barraObj = ev.target && ev.target.closest ? ev.target.closest('[data-prg-barra]') : null;
            const slot = (ev.target && ev.target.closest ? ev.target.closest('[data-prg-slot]') : null)
                || (barraObj ? slotEnPunto(doc, ev) : null);
            if (barraObj && orig.tipo === 'barra' && !orig.duplicar && Number(barraObj.dataset.id) !== orig.id) {
                const otra = ctx.asigPorId(barraObj.dataset.id);
                if (otra) {
                    ctx.confirmarYSoltar(orig, {
                        instructor_id: otra.instructor_id,
                        ficha_id: orig.ficha_id,
                        jornada: otra.jornada,
                        fecha_inicio: otra.fecha_inicio,
                        fecha_fin: otra.fecha_fin,
                        dias_semana: otra.dias_lista,
                        barraObjetivoId: otra.id,
                    });
                }
                return;
            }
            if (slot) ctx.confirmarYSoltar(orig, ctx.construirDestino(slot, orig));
        });

        root.addEventListener('dragend', function () {
            state.arrastre = null;
            limpiarClasesSemaforo(doc);
        });

        root.addEventListener('pointerdown', function (ev) {
            if (ev.button !== undefined && ev.button !== 0) return;
            const handle = ev.target && ev.target.closest ? ev.target.closest('[data-prg-resize]') : null;
            if (handle) {
                if (typeof ev.preventDefault === 'function') ev.preventDefault();
                if (typeof ev.stopPropagation === 'function') ev.stopPropagation();
                const asig = ctx.asigPorId(handle.dataset.id);
                if (asig) {
                    const colInicial = handle.dataset.prgResize === 'izq' ? asig.col_inicio : asig.col_fin;
                    state.resize = { asig: asig, borde: handle.dataset.prgResize, colActual: colInicial };
                }
                return;
            }
            const slot = ev.target && ev.target.closest ? ev.target.closest('[data-prg-slot]') : null;
            if (slot && state.pincelActivo) {
                state.pintado = {
                    fila: state.tablero.periodo.eje === 'fichas' ? slot.dataset.fichaId : slot.dataset.instructorId,
                    jornada: slot.dataset.jornada,
                    ancla: Number(slot.dataset.col),
                    actual: Number(slot.dataset.col),
                };
                slot.classList.add('prg-slot--pintando');
            }
        });

        root.addEventListener('pointermove', function (ev) {
            const slot = ev.target && ev.target.closest ? ev.target.closest('[data-prg-slot]') : null;
            if (state.resize) {
                const targetSlot = slot || slotEnPunto(doc, ev);
                if (targetSlot && targetSlot.dataset) state.resize.colActual = Number(targetSlot.dataset.col);
                return;
            }
            if (!slot || !state.pintado) return;
            const fila = state.tablero.periodo.eje === 'fichas' ? slot.dataset.fichaId : slot.dataset.instructorId;
            if (fila === state.pintado.fila && slot.dataset.jornada === state.pintado.jornada) {
                state.pintado.actual = Number(slot.dataset.col);
                limpiarClasesSemaforo(doc);
                const minC = Math.min(state.pintado.ancla, state.pintado.actual);
                const maxC = Math.max(state.pintado.ancla, state.pintado.actual);
                root.querySelectorAll('[data-prg-slot]').forEach(function (s) {
                    const sFila = state.tablero.periodo.eje === 'fichas' ? s.dataset.fichaId : s.dataset.instructorId;
                    const sCol = Number(s.dataset.col);
                    if (sFila === state.pintado.fila && s.dataset.jornada === state.pintado.jornada && sCol >= minC && sCol <= maxC) {
                        s.classList.add('prg-slot--pintando');
                    }
                });
            }
        });

        doc.addEventListener('pointerup', function () {
            if (state.resize) {
                const rz = state.resize;
                state.resize = null;
                const esSem = state.tablero.periodo.vista === 'semana';
                const nuevoRango = motor.calcularRangoRedimension(rz.asig, rz.borde, rz.colActual, state.tablero.columnas, esSem);
                if (nuevoRango && (nuevoRango.fecha_inicio !== rz.asig.fecha_inicio || nuevoRango.fecha_fin !== rz.asig.fecha_fin)) {
                    ctx.postInline('/programacion/asignaciones/' + rz.asig.id, Object.assign({}, rz.asig, nuevoRango, { modo: 'semanas', dias_semana: rz.asig.dias_lista }));
                }
            }
            if (state.pintado) {
                const pt = state.pintado;
                state.pintado = null;
                limpiarClasesSemaforo(doc);
                if (pt.actual !== pt.ancla && state.pincelActivo) {
                    const esSem = state.tablero.periodo.vista === 'semana';
                    const rango = motor.calcularRangoDesdeColumnas(state.tablero.columnas, pt.ancla, pt.actual, esSem);
                    const dest = Object.assign({
                        instructor_id: state.tablero.periodo.eje === 'instructores' ? Number(pt.fila) : 0,
                        ficha_id: state.tablero.periodo.eje === 'fichas' ? Number(pt.fila) : Number(state.pincelActivo.ficha_id),
                        competencia: state.pincelActivo.competencia || '',
                        es_transversal: Boolean(state.pincelActivo.es_transversal),
                        jornada: pt.jornada,
                    }, rango);
                    ctx.confirmarYSoltar(state.pincelActivo, dest);
                }
            }
        });
    }

    const api = { limpiarClasesSemaforo, registrarGestosTablero };
    if (typeof module !== 'undefined' && module.exports) module.exports = api;
    else raiz.ProgramacionTableroGestos = api;
}(typeof window !== 'undefined' ? window : globalThis));
