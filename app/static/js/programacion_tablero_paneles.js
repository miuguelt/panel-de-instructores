/**
 * Paneles auxiliares del tablero unificado: inspector lateral, toast con deshacer
 * y diálogo accesible de resolución de conflictos.
 */
(function (raiz) {
    'use strict';

    function crearEl(doc, tag, clase, texto) {
        const el = doc.createElement(tag);
        if (clase) el.className = clase;
        if (texto !== undefined && texto !== null) el.textContent = String(texto);
        return el;
    }

    function limpiar(el) {
        if (!el) return;
        while (el.firstChild) el.removeChild(el.firstChild);
    }

    function crearCampoInspector(doc, labelTxt, inputEl) {
        const wrap = crearEl(doc, 'div', 'form-group');
        wrap.appendChild(crearEl(doc, 'label', '', labelTxt));
        wrap.appendChild(inputEl);
        return wrap;
    }

    function crearCheckbox(doc, name, label, checked) {
        const lbl = crearEl(doc, 'label', 'checkbox-label');
        const chk = crearEl(doc, 'input');
        chk.type = 'checkbox';
        chk.name = name;
        chk.value = '1';
        chk.checked = Boolean(checked);
        lbl.appendChild(chk);
        lbl.appendChild(crearEl(doc, 'span', '', label));
        return lbl;
    }

    function renderizarInspector(panelEl, asig, tablero) {
        if (!panelEl) return;
        limpiar(panelEl);
        if (!asig) {
            panelEl.hidden = true;
            return;
        }
        panelEl.hidden = false;
        const doc = panelEl.ownerDocument;
        const cab = crearEl(doc, 'header', 'prg-inspector-cabecera');
        cab.appendChild(crearEl(doc, 'h2', '', 'Ficha ' + asig.ficha_codigo));
        const cerrar = crearEl(doc, 'button', 'btn btn-ghost btn-sm', 'Cerrar');
        cerrar.type = 'button';
        cerrar.dataset.prgCerrarInspector = '1';
        cab.appendChild(cerrar);
        panelEl.appendChild(cab);

        const form = crearEl(doc, 'form', 'prg-inspector-form');
        form.id = 'prg-inspector-form';
        form.dataset.id = String(asig.id);

        const selInst = crearEl(doc, 'select', 'form-control');
        selInst.name = 'instructor_id';
        (tablero.instructores_selector || []).forEach(function (i) {
            const opt = crearEl(doc, 'option', '', i.nombre + (i.equipo_nombre ? ' · ' + i.equipo_nombre : ''));
            opt.value = String(i.id);
            opt.selected = i.id === asig.instructor_id;
            selInst.appendChild(opt);
        });
        form.appendChild(crearCampoInspector(doc, 'Instructor', selInst));

        const selFicha = crearEl(doc, 'select', 'form-control');
        selFicha.name = 'ficha_id';
        (tablero.fichas_bandeja || []).forEach(function (f) {
            const opt = crearEl(doc, 'option', '', f.codigo + ' · ' + f.nombre_programa);
            opt.value = String(f.id);
            opt.selected = f.id === asig.ficha_id;
            selFicha.appendChild(opt);
        });
        form.appendChild(crearCampoInspector(doc, 'Ficha', selFicha));

        const inpComp = crearEl(doc, 'input', 'form-control');
        inpComp.name = 'competencia';
        inpComp.value = asig.competencia || '';
        form.appendChild(crearCampoInspector(doc, 'Competencia', inpComp));

        const inpIni = crearEl(doc, 'input', 'form-control');
        inpIni.type = 'date';
        inpIni.name = 'fecha_inicio';
        inpIni.value = asig.fecha_inicio;
        form.appendChild(crearCampoInspector(doc, 'Desde', inpIni));

        const inpFin = crearEl(doc, 'input', 'form-control');
        inpFin.type = 'date';
        inpFin.name = 'fecha_fin';
        inpFin.value = asig.fecha_fin;
        form.appendChild(crearCampoInspector(doc, 'Hasta', inpFin));

        const selJor = crearEl(doc, 'select', 'form-control');
        selJor.name = 'jornada';
        (tablero.jornadas || []).forEach(function (j) {
            const opt = crearEl(doc, 'option', '', j.etiqueta);
            opt.value = j.clave;
            opt.selected = j.clave === asig.jornada;
            selJor.appendChild(opt);
        });
        form.appendChild(crearCampoInspector(doc, 'Jornada', selJor));

        const diasWrap = crearEl(doc, 'div', 'prg-inspector-dias');
        (tablero.dias_semana || []).forEach(function (d) {
            const lbl = crearEl(doc, 'label', 'prg-opcion');
            const chk = crearEl(doc, 'input');
            chk.type = 'checkbox';
            chk.name = 'dias_semana';
            chk.value = String(d.bit);
            chk.checked = (asig.dias_lista || []).indexOf(d.bit) !== -1;
            lbl.appendChild(chk);
            lbl.appendChild(crearEl(doc, 'span', '', d.letra));
            diasWrap.appendChild(lbl);
        });
        form.appendChild(diasWrap);

        form.appendChild(crearCheckbox(doc, 'es_apoyo_transversal', 'Apoyo transversal en otro equipo', asig.es_apoyo_transversal));
        form.appendChild(crearCheckbox(doc, 'permitir_traslape_ficha', 'Permitir traslape / co-docencia', asig.permitir_traslape_ficha));

        const selAmb = crearEl(doc, 'select', 'form-control');
        selAmb.name = 'ambiente_id';
        const optAuto = crearEl(doc, 'option', '', 'Ambiente habitual de la ficha');
        optAuto.value = '';
        optAuto.selected = !asig.ambiente_id;
        selAmb.appendChild(optAuto);
        (tablero.ambientes_selector || []).forEach(function (amb) {
            const opt = crearEl(doc, 'option', '', amb.etiqueta);
            opt.value = String(amb.id);
            opt.selected = amb.id === asig.ambiente_id;
            selAmb.appendChild(opt);
        });
        form.appendChild(crearCampoInspector(doc, 'Ambiente', selAmb));
        form.appendChild(crearCheckbox(doc, 'permitir_compartir_ambiente', 'Permitir compartir ambiente', asig.permitir_compartir_ambiente));
        const inpMotivoAmb = crearEl(doc, 'input', 'form-control');
        inpMotivoAmb.name = 'motivo_ambiente_compartido';
        inpMotivoAmb.value = asig.motivo_ambiente_compartido || '';
        inpMotivoAmb.placeholder = 'Motivo si se comparte ambiente';
        form.appendChild(crearCampoInspector(doc, 'Motivo compartir', inpMotivoAmb));

        const inpObs = crearEl(doc, 'input', 'form-control');
        inpObs.name = 'observacion';
        inpObs.value = asig.observacion || '';
        inpObs.placeholder = 'Nota adicional';
        form.appendChild(crearCampoInspector(doc, 'Nota', inpObs));

        const inpMotivo = crearEl(doc, 'input', 'form-control');
        inpMotivo.name = 'motivo';
        inpMotivo.placeholder = 'Motivo del cambio (opcional)';
        form.appendChild(crearCampoInspector(doc, 'Motivo', inpMotivo));

        const btnGuardar = crearEl(doc, 'button', 'btn btn-primary', 'Guardar cambios');
        btnGuardar.type = 'submit';
        form.appendChild(btnGuardar);
        panelEl.appendChild(form);

        if (asig.puede_editar) {
            const acciones = crearEl(doc, 'div', 'prg-inspector-acciones');
            const btnMover = crearEl(doc, 'button', 'btn btn-outline btn-sm', 'Mover / reasignar (modo toque)');
            btnMover.type = 'button';
            btnMover.dataset.prgIniciarMover = String(asig.id);
            acciones.appendChild(btnMover);

            const btnDup = crearEl(doc, 'button', 'btn btn-outline btn-sm', 'Repetir en la semana siguiente');
            btnDup.type = 'button';
            btnDup.dataset.prgDuplicarSiguiente = String(asig.id);
            acciones.appendChild(btnDup);

            if (asig.semanas_cubiertas && asig.semanas_cubiertas.length) {
                acciones.appendChild(crearEl(doc, 'small', 'text-muted', 'Partir / liberar solo una semana:'));
                const semWrap = crearEl(doc, 'div', 'prg-inspector-semanas');
                asig.semanas_cubiertas.forEach(function (sw) {
                    const b = crearEl(doc, 'button', 'btn btn-outline btn-xs', 'Liberar ' + sw.etiqueta);
                    b.type = 'button';
                    b.dataset.prgLiberarSemana = String(asig.id);
                    b.dataset.desde = sw.inicio_iso;
                    b.dataset.hasta = sw.fin_iso;
                    semWrap.appendChild(b);
                });
                acciones.appendChild(semWrap);
            }

            const btnDel = crearEl(doc, 'button', 'btn btn-ghost btn-sm prg-btn-quitar', 'Quitar asignación');
            btnDel.type = 'button';
            btnDel.dataset.prgEliminarInline = String(asig.id);
            acciones.appendChild(btnDel);
            panelEl.appendChild(acciones);
        }
    }

    function renderizarToast(toastEl, aviso) {
        if (!toastEl) return;
        limpiar(toastEl);
        if (!aviso || !aviso.mensaje) {
            toastEl.hidden = true;
            return;
        }
        toastEl.className = 'prg-toast prg-toast--' + (aviso.tipo || 'info');
        toastEl.hidden = false;
        const doc = toastEl.ownerDocument;
        toastEl.appendChild(crearEl(doc, 'span', '', aviso.mensaje));
        if (aviso.undo) {
            const btnUndo = crearEl(doc, 'button', 'btn btn-outline btn-sm', 'Deshacer');
            btnUndo.type = 'button';
            btnUndo.dataset.prgDeshacer = '1';
            toastEl.appendChild(btnUndo);
        }
        const cerrar = crearEl(doc, 'button', 'btn btn-ghost btn-sm', 'Cerrar');
        cerrar.type = 'button';
        cerrar.dataset.prgCerrarToast = '1';
        toastEl.appendChild(cerrar);
    }

    function renderizarDialogoResolucion(backdropEl, dialogEl, resolucion) {
        if (!backdropEl || !dialogEl) return;
        if (!resolucion) {
            backdropEl.hidden = true;
            return;
        }
        backdropEl.hidden = false;
        const doc = dialogEl.ownerDocument;
        const titulo = doc.getElementById ? doc.getElementById('prg-dialog-titulo') : dialogEl.querySelector('#prg-dialog-titulo');
        const msg = doc.getElementById ? doc.getElementById('prg-dialog-mensaje') : dialogEl.querySelector('#prg-dialog-mensaje');
        const acciones = doc.getElementById ? doc.getElementById('prg-dialog-acciones') : dialogEl.querySelector('#prg-dialog-acciones');
        if (titulo) titulo.textContent = resolucion.titulo || 'Confirmar acción';
        if (msg) msg.textContent = resolucion.mensaje || '';
        if (acciones) {
            limpiar(acciones);
            (resolucion.botones || []).forEach(function (b, idx) {
                const btn = crearEl(doc, 'button', 'btn ' + (b.clase || 'btn-outline'), b.etiqueta);
                btn.type = 'button';
                btn.dataset.prgDialogOpcion = String(idx);
                acciones.appendChild(btn);
            });
        }
    }

    const api = { renderizarInspector, renderizarToast, renderizarDialogoResolucion };
    if (typeof module !== 'undefined' && module.exports) module.exports = api;
    else raiz.ProgramacionTableroPaneles = api;
}(typeof window !== 'undefined' ? window : globalThis));
