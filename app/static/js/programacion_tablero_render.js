/**
 * Renderizado seguro del tablero Gantt, resumen/alertas y bandeja en 2 pasos.
 */
(function (raiz) {
    'use strict';

    function obtenerMotor() {
        if (raiz && raiz.ProgramacionTableroMotor) return raiz.ProgramacionTableroMotor;
        if (typeof require === 'function') {
            try { return require('./programacion_tablero_motor.js'); } catch (e) { return null; }
        }
        return null;
    }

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

    function renderizarResumenYAlertas(dom, tablero) {
        const res = (tablero && tablero.resumen) || {};
        const setKpi = function (clave, valor) {
            if (dom.kpis && dom.kpis[clave]) dom.kpis[clave].textContent = String(valor);
        };
        const pct = res.porcentaje_ocupacion;
        setKpi('ocupacion', pct === null || pct === undefined ? 'Sin datos' : pct + '%');
        setKpi('sin_programacion', res.sin_programacion || 0);
        setKpi('con_dias_libres', res.con_dias_libres || 0);
        const pasados = res.pasados_de_horas || 0;
        const bajos = res.bajos_de_horas || 0;
        setKpi('pasados_de_horas', pasados);
        setKpi('bajos_de_horas', bajos);
        if (dom.kpis && dom.kpis.pasados_de_horas && dom.kpis.pasados_de_horas.parentNode && dom.kpis.pasados_de_horas.parentNode.classList) {
            dom.kpis.pasados_de_horas.parentNode.classList.toggle('is-danger', pasados > 0);
        }
        if (dom.kpis && dom.kpis.bajos_de_horas && dom.kpis.bajos_de_horas.parentNode && dom.kpis.bajos_de_horas.parentNode.classList) {
            dom.kpis.bajos_de_horas.parentNode.classList.toggle('is-warning', bajos > 0);
        }
        setKpi('fichas_sin_cobertura', res.fichas_sin_cobertura || 0);

        const alertas = (tablero && tablero.alertas) || [];
        if (dom.alertasConteo) dom.alertasConteo.textContent = String(alertas.length);
        if (dom.tituloRango && tablero && tablero.periodo) dom.tituloRango.textContent = tablero.periodo.titulo;

        if (dom.alertasLista) {
            limpiar(dom.alertasLista);
            if (!alertas.length) {
                dom.alertasLista.appendChild(crearEl(dom.doc, 'p', 'text-muted prg-texto-vacio', 'Todos los instructores y fichas están cubiertos en este periodo.'));
            } else {
                alertas.forEach(function (al) {
                    const wrap = crearEl(dom.doc, 'div', 'prg-alerta-wrapper');
                    const btn = crearEl(dom.doc, 'button', 'prg-alerta-item');
                    btn.type = 'button';
                    btn.dataset.prgAlertaTipo = al.tipo;
                    btn.dataset.prgAlertaInstructor = al.instructor_id || '';
                    btn.dataset.prgAlertaFicha = al.ficha_id || '';
                    btn.appendChild(crearEl(dom.doc, 'span', 'badge ' + (al.prioridad === 0 ? 'badge-danger' : 'badge-warning'), al.etiqueta_nivel));
                    const cuerpo = crearEl(dom.doc, 'span', 'prg-alerta-cuerpo');
                    cuerpo.appendChild(crearEl(dom.doc, 'strong', '', al.titulo));
                    cuerpo.appendChild(crearEl(dom.doc, 'small', '', al.detalle));
                    if (al.norma_corta) {
                        cuerpo.appendChild(crearEl(dom.doc, 'span', 'prg-alerta-norma', al.norma_corta));
                    }
                    btn.appendChild(cuerpo);
                    wrap.appendChild(btn);
                    if (Array.isArray(al.sustento_normativo) && al.sustento_normativo.length) {
                        const det = crearEl(dom.doc, 'details', 'fundamento-normativo prg-sustento-horas');
                        det.appendChild(crearEl(dom.doc, 'summary', '', 'Ver sustento normativo'));
                        if (al.explicacion_riesgo) {
                            det.appendChild(crearEl(dom.doc, 'p', 'prg-sustento-riesgo', al.explicacion_riesgo));
                        }
                        if (al.nota_vigencia) {
                            det.appendChild(crearEl(dom.doc, 'p', 'prg-sustento-nota text-muted', al.nota_vigencia));
                        }
                        const lista = crearEl(dom.doc, 'ul', 'fundamento-lista');
                        al.sustento_normativo.forEach(function (norma) {
                            const li = crearEl(dom.doc, 'li', 'fundamento-item');
                            li.appendChild(crearEl(dom.doc, 'strong', '', norma.titulo || ''));
                            if (norma.cita) li.appendChild(crearEl(dom.doc, 'p', 'devbrain-prose', norma.cita));
                            if (norma.url_oficial) {
                                const enlace = crearEl(dom.doc, 'a', 'btn btn-sm btn-outline', norma.etiqueta_enlace || 'Ver norma');
                                enlace.href = norma.url_oficial;
                                enlace.target = '_blank';
                                enlace.rel = 'noopener noreferrer';
                                li.appendChild(enlace);
                            }
                            lista.appendChild(li);
                        });
                        det.appendChild(lista);
                        wrap.appendChild(det);
                    }
                    dom.alertasLista.appendChild(wrap);
                });
            }
        }
        if (dom.resumenProgramas) {
            limpiar(dom.resumenProgramas);
            const progs = (tablero && tablero.resumen_programas_semanas) || [];
            if (!progs.length) {
                dom.resumenProgramas.appendChild(crearEl(dom.doc, 'p', 'text-muted prg-texto-vacio', 'Sin programas visibles con el filtro actual.'));
            } else {
                progs.forEach(function (pr) {
                    const row = crearEl(dom.doc, 'div', 'prg-resumen-prog-fila');
                    row.appendChild(crearEl(dom.doc, 'span', 'prg-resumen-prog-nombre', pr.programa));
                    const tono = pr.porcentaje === null ? 'neutral' : (pr.porcentaje >= 80 ? 'success' : (pr.porcentaje >= 60 ? 'warning' : 'danger'));
                    row.appendChild(crearEl(dom.doc, 'span', 'prg-pill-pct prg-pill-pct--' + tono, pr.porcentaje === null ? 'Sin datos' : pr.porcentaje + '%'));
                    dom.resumenProgramas.appendChild(row);
                });
            }
        }
    }

    function renderizarBandejaFichas(listaEl, fichas, fichaActivaId, termino, soloDescubiertas) {
        if (!listaEl) return;
        const motor = obtenerMotor();
        const filtradas = motor ? motor.filtrarFichasBandeja(fichas, termino, soloDescubiertas) : (fichas || []);
        const doc = listaEl.ownerDocument;
        limpiar(listaEl);
        if (!filtradas.length) {
            listaEl.appendChild(crearEl(doc, 'p', 'text-muted prg-texto-vacio', 'No hay fichas que coincidan con el filtro.'));
            return;
        }
        filtradas.forEach(function (f) {
            const activa = String(f.id) === String(fichaActivaId || '');
            const btn = crearEl(doc, 'button', 'prg-ficha-card' + (activa ? ' is-active' : ''));
            btn.type = 'button';
            btn.dataset.prgElegirFicha = String(f.id);
            btn.setAttribute('aria-selected', activa ? 'true' : 'false');
            btn.appendChild(crearEl(doc, 'span', 'prg-ficha-codigo', 'Ficha ' + f.codigo));
            btn.appendChild(crearEl(doc, 'span', 'prg-ficha-programa', f.nombre_programa));
            if (f.cantidad_descubiertas > 0) {
                btn.appendChild(crearEl(doc, 'span', 'badge badge-warning', f.cantidad_descubiertas + ' sin cubrir'));
            }
            listaEl.appendChild(btn);
        });
    }

    function crearCardCompetencia(doc, ficha, comp, pincelActivo) {
        const esGeneral = Boolean(comp.esGeneral);
        const activo = Boolean(
            pincelActivo
            && String(pincelActivo.ficha_id) === String(ficha.id)
            && String(pincelActivo.competencia || '') === String(comp.nombre || '')
        );
        const btn = crearEl(doc, 'button', 'prg-comp-card' + (activo ? ' is-active' : ''));
        btn.type = 'button';
        btn.draggable = true;
        btn.dataset.prgCompCard = '1';
        btn.dataset.fichaId = String(ficha.id);
        btn.dataset.fichaCodigo = ficha.codigo;
        btn.dataset.competencia = comp.nombre || '';
        btn.dataset.tipo = comp.tipo || 'general';
        btn.dataset.esTransversal = comp.transversal ? '1' : '0';
        btn.setAttribute('aria-pressed', activo ? 'true' : 'false');

        const meta = crearEl(doc, 'span', 'prg-comp-meta');
        const tipoTexto = esGeneral ? 'General' : (comp.tipo === 'ingles' ? 'Inglés' : (comp.tipo === 'transversal' ? 'Transversal' : 'Técnica'));
        meta.appendChild(crearEl(doc, 'span', 'prg-tipo-badge prg-tipo-badge--' + (comp.tipo || 'general'), tipoTexto));
        if (!esGeneral) {
            meta.appendChild(crearEl(doc, 'span', 'badge ' + (comp.programada ? 'badge-success' : 'badge-neutral'), comp.programada ? 'Programada' : 'Pendiente'));
        }
        if (comp.horas) meta.appendChild(crearEl(doc, 'span', 'prg-mini-badge', comp.horas + ' h'));
        btn.appendChild(meta);
        btn.appendChild(crearEl(doc, 'span', 'prg-comp-nombre', esGeneral ? 'General / sin competencia' : comp.nombre));
        return btn;
    }

    function renderizarBandejaCompetencias(listaEl, ficha, competencias, pincelActivo, cargando, termino) {
        if (!listaEl) return;
        const doc = listaEl.ownerDocument;
        limpiar(listaEl);
        if (!ficha) {
            listaEl.appendChild(crearEl(doc, 'p', 'text-muted prg-texto-vacio', 'Selecciona una ficha arriba para ver sus competencias y horas.'));
            return;
        }
        if (cargando) {
            listaEl.appendChild(crearEl(doc, 'p', 'text-muted prg-texto-vacio', 'Cargando competencias de la ficha ' + ficha.codigo + '...'));
            return;
        }
        listaEl.appendChild(crearCardCompetencia(doc, ficha, { nombre: '', tipo: 'general', transversal: false, esGeneral: true }, pincelActivo));
        const motor = obtenerMotor();
        const filtradas = motor ? motor.filtrarCompetenciasBandeja(competencias, termino) : (competencias || []);
        filtradas.forEach(function (c) {
            listaEl.appendChild(crearCardCompetencia(doc, ficha, c, pincelActivo));
        });
    }

    function renderizarPincelActivo(bannerEl, pincelActivo, modoMover) {
        if (!bannerEl) return;
        limpiar(bannerEl);
        if (!pincelActivo && !modoMover) {
            bannerEl.hidden = true;
            return;
        }
        bannerEl.hidden = false;
        const doc = bannerEl.ownerDocument;
        const info = crearEl(doc, 'span', 'prg-pincel-info');
        if (modoMover) {
            info.textContent = 'Modo mover activo: toca un carril M / T / N destino para reubicar la ficha ' + modoMover.ficha_codigo + '.';
        } else {
            const compLabel = pincelActivo.competencia || 'General / sin competencia';
            info.textContent = 'Pincel activo: Ficha ' + pincelActivo.ficha_codigo + ' · ' + compLabel + ' — toca o pinta sobre un carril.';
        }
        bannerEl.appendChild(info);
        const btnLimpiar = crearEl(doc, 'button', 'btn btn-outline btn-sm', 'Listo / limpiar');
        btnLimpiar.type = 'button';
        btnLimpiar.dataset.prgLimpiarPincel = '1';
        bannerEl.appendChild(btnLimpiar);
    }

    function crearBarraGantt(doc, asig, eje, seleccionadaId) {
        const clases = ['prg-barra-item', 'prg-barra-item--' + asig.jornada];
        if (asig.es_transversal) clases.push('prg-barra-item--transversal');
        if (asig.permitir_traslape_ficha) clases.push('prg-barra-item--traslape');
        if (asig.cambio_pendiente) clases.push('prg-barra-item--cambio');
        if (String(asig.id) === String(seleccionadaId || '')) clases.push('is-selected');

        const barra = crearEl(doc, 'div', clases.join(' '));
        barra.draggable = Boolean(asig.puede_editar);
        barra.dataset.prgBarra = '1';
        barra.dataset.id = String(asig.id);
        barra.dataset.instructorId = String(asig.instructor_id);
        barra.dataset.fichaId = String(asig.ficha_id);
        barra.dataset.jornada = asig.jornada;
        barra.style.gridColumn = (asig.col_inicio + 1) + ' / ' + (asig.col_fin + 2);
        barra.style.gridRow = String(asig.pista + 1);
        barra.title = 'Ficha ' + asig.ficha_codigo + (asig.ambiente_efectivo_nombre ? ' · ' + asig.ambiente_efectivo_nombre : '') + ' · ' + asig.etiqueta_competencia + ' · ' + asig.instructor_nombre + ' · ' + asig.dias_etiqueta;

        if (asig.puede_editar) {
            const hIzq = crearEl(doc, 'button', 'prg-resize-handle', '');
            hIzq.type = 'button';
            hIzq.draggable = false;
            hIzq.dataset.prgResize = 'izq';
            hIzq.dataset.id = String(asig.id);
            hIzq.setAttribute('aria-label', 'Ajustar inicio de ficha ' + asig.ficha_codigo);
            barra.appendChild(hIzq);
        }

        const cuerpo = crearEl(doc, 'button', 'prg-barra-cuerpo');
        cuerpo.type = 'button';
        cuerpo.draggable = Boolean(asig.puede_editar);
        cuerpo.dataset.prgAbrirInspector = String(asig.id);
        const tituloTxt = eje === 'fichas' ? asig.instructor_nombre : ('Ficha ' + asig.ficha_codigo);
        cuerpo.appendChild(crearEl(doc, 'span', 'prg-barra-titulo', tituloTxt));
        cuerpo.appendChild(crearEl(doc, 'span', 'prg-barra-comp', asig.etiqueta_competencia));
        const badges = crearEl(doc, 'span', 'prg-barra-badges');
        if (asig.ambiente_efectivo_nombre) badges.appendChild(crearEl(doc, 'span', 'prg-mini-badge', asig.ambiente_efectivo_nombre));
        if (!asig.es_lv_completo) badges.appendChild(crearEl(doc, 'span', 'prg-mini-badge', asig.dias_etiqueta));
        if (asig.es_transversal) badges.appendChild(crearEl(doc, 'span', 'prg-mini-badge', 'Transv.'));
        if (asig.permitir_traslape_ficha) badges.appendChild(crearEl(doc, 'span', 'prg-mini-badge', 'Co-doc.'));
        if (asig.cambio_pendiente) badges.appendChild(crearEl(doc, 'span', 'prg-mini-badge', 'Cambio'));
        if (badges.childNodes.length) cuerpo.appendChild(badges);
        barra.appendChild(cuerpo);

        if (asig.puede_editar) {
            const hDer = crearEl(doc, 'button', 'prg-resize-handle', '');
            hDer.type = 'button';
            hDer.draggable = false;
            hDer.dataset.prgResize = 'der';
            hDer.dataset.id = String(asig.id);
            hDer.setAttribute('aria-label', 'Ajustar fin de ficha ' + asig.ficha_codigo);
            barra.appendChild(hDer);
        }
        return barra;
    }

    function crearGrupoTablero(doc, tituloGrupo, subtitulo, filas, tablero, estadoUi) {
        const motor = obtenerMotor();
        const eje = tablero.periodo.eje;
        const columnas = tablero.columnas || [];
        const jornadas = (tablero.jornadas || []).filter(function (j) {
            return (tablero.jornadas_visibles || []).indexOf(j.clave) !== -1;
        });
        const card = crearEl(doc, 'section', 'card prg-grupo-card');
        const cab = crearEl(doc, 'header', 'prg-grupo-cabecera');
        cab.appendChild(crearEl(doc, 'h3', '', tituloGrupo));
        if (subtitulo) cab.appendChild(crearEl(doc, 'span', 'text-muted', subtitulo));
        card.appendChild(cab);

        const scroll = crearEl(doc, 'div', 'prg-gantt-scroll');
        const grid = crearEl(doc, 'div', 'prg-gantt-grid');

        grid.appendChild(crearEl(doc, 'div', 'prg-gantt-head-label', eje === 'fichas' ? 'Ficha' : 'Instructor'));
        const headCols = crearEl(doc, 'div', 'prg-gantt-cols-head');
        headCols.style.gridTemplateColumns = 'repeat(' + Math.max(1, columnas.length) + ', minmax(0, 1fr))';
        columnas.forEach(function (col) {
            const ch = crearEl(doc, 'div', 'prg-gantt-col-head' + (!col.laborable ? ' is-festivo' : '') + (col.fecha_iso === tablero.periodo.hoy ? ' is-hoy' : ''));
            ch.appendChild(crearEl(doc, 'strong', '', col.etiqueta));
            ch.appendChild(crearEl(doc, 'span', 'prg-semana-rango', col.rango_texto));
            headCols.appendChild(ch);
        });
        grid.appendChild(headCols);

        filas.forEach(function (fila) {
            const enfocada = String(estadoUi.enfoqueId || '') === String(fila.id) && estadoUi.enfoqueTipo === (eje === 'fichas' ? 'ficha' : 'instructor');
            const label = crearEl(doc, 'div', 'prg-gantt-fila-label' + (enfocada ? ' is-enfocada' : ''));
            label.dataset.prgFilaId = String(fila.id);
            label.appendChild(crearEl(doc, 'span', 'prg-nombre', fila.titulo));
            if (fila.subtitulo) label.appendChild(crearEl(doc, 'span', 'prg-gantt-fila-sub', fila.subtitulo));
            if (fila.badge) label.appendChild(crearEl(doc, 'span', 'badge ' + fila.badgeClase, fila.badge));
            grid.appendChild(label);

            const carriles = crearEl(doc, 'div', 'prg-gantt-carriles');
            jornadas.forEach(function (j) {
                const carrilFila = crearEl(doc, 'div', 'prg-carril-fila');
                carrilFila.appendChild(crearEl(doc, 'div', 'prg-carril-marca prg-carril-marca--' + j.clave, j.letra));

                const track = crearEl(doc, 'div', 'prg-carril-track');
                const slotsWrap = crearEl(doc, 'div', 'prg-carril-slots');
                slotsWrap.style.gridTemplateColumns = 'repeat(' + Math.max(1, columnas.length) + ', minmax(0, 1fr))';
                columnas.forEach(function (col, colIdx) {
                    const slot = crearEl(doc, 'button', 'prg-slot' + (col.festivo ? ' is-festivo' : ''));
                    slot.type = 'button';
                    slot.dataset.prgSlot = '1';
                    slot.dataset.col = String(colIdx);
                    slot.dataset.jornada = j.clave;
                    slot.dataset.inicio = col.inicio_iso;
                    slot.dataset.fin = col.fin_iso;
                    if (eje === 'fichas') slot.dataset.fichaId = String(fila.id);
                    else slot.dataset.instructorId = String(fila.id);
                    slot.setAttribute('aria-label', fila.titulo + ', ' + j.etiqueta + ', ' + col.etiqueta);
                    slotsWrap.appendChild(slot);
                });
                track.appendChild(slotsWrap);

                const asigsCarril = (tablero.asignaciones || []).filter(function (a) {
                    if (a.jornada !== j.clave) return false;
                    return eje === 'fichas' ? a.ficha_id === fila.id : a.instructor_id === fila.id;
                });
                const layout = motor ? motor.calcularPistasCarril(asigsCarril) : { items: asigsCarril, totalPistas: 1 };
                const barrasWrap = crearEl(doc, 'div', 'prg-carril-barras');
                barrasWrap.style.gridTemplateColumns = 'repeat(' + Math.max(1, columnas.length) + ', minmax(0, 1fr))';
                barrasWrap.style.gridTemplateRows = 'repeat(' + layout.totalPistas + ', minmax(2.35rem, auto))';
                layout.items.forEach(function (asig) {
                    barrasWrap.appendChild(crearBarraGantt(doc, asig, eje, estadoUi.inspectorId));
                });
                track.appendChild(barrasWrap);
                carrilFila.appendChild(track);
                carriles.appendChild(carrilFila);
            });
            grid.appendChild(carriles);
        });
        scroll.appendChild(grid);
        card.appendChild(scroll);
        return card;
    }

    function renderizarTablero(contenedorEl, tablero, estadoUi) {
        if (!contenedorEl) return;
        const doc = contenedorEl.ownerDocument;
        limpiar(contenedorEl);
        const ui = estadoUi || {};
        const eje = tablero.periodo.eje;
        let gruposRenderizados = 0;

        if (eje === 'fichas') {
            (tablero.programas || []).forEach(function (prog) {
                const filas = (prog.fichas || [])
                    .filter(function (f) { return !ui.soloHuecos || f.cantidad_descubiertas > 0; })
                    .map(function (f) {
                        return {
                            id: f.id,
                            titulo: 'Ficha ' + f.codigo,
                            subtitulo: f.equipo_nombre || 'Sin equipo',
                            badge: f.cantidad_descubiertas > 0 ? f.cantidad_descubiertas + ' sem. sin cubrir' : (f.cobertura_pct !== null ? f.cobertura_pct + '%' : 'Sin datos'),
                            badgeClase: f.cantidad_descubiertas > 0 ? 'badge-warning' : 'badge-success',
                        };
                    });
                if (filas.length) {
                    gruposRenderizados += 1;
                    contenedorEl.appendChild(crearGrupoTablero(doc, prog.programa, prog.codigo_programa ? 'Cód. ' + prog.codigo_programa : '', filas, tablero, ui));
                }
            });
        } else {
            (tablero.equipos || []).forEach(function (eq) {
                const filas = (eq.instructores || [])
                    .filter(function (i) {
                        return !ui.soloHuecos || i.nivel === 'exceso_horas' || i.nivel === 'sin_programacion' || i.nivel === 'parcial';
                    })
                    .map(function (i) {
                        const esExceso = i.nivel === 'exceso_horas';
                        const metaHoras = (i.tipo_vinculacion && i.horas_programadas_texto && i.horas_referencia_texto)
                            ? (i.vinculacion_etiqueta + ' · ' + i.horas_programadas_texto + ' / ' + i.horas_referencia_texto)
                            : '';
                        return {
                            id: i.id,
                            titulo: i.nombre,
                            subtitulo: i.externo ? 'De otro equipo' : (metaHoras || (i.dias_programados + ' / ' + i.dias_laborables + ' días')),
                            badge: esExceso ? (i.etiqueta_nivel || 'Exceso de horas') : (i.porcentaje === null ? 'Sin datos' : i.porcentaje + '%'),
                            badgeClase: i.nivel === 'completo' ? 'badge-success' : ((esExceso || i.nivel === 'sin_programacion') ? 'badge-danger' : 'badge-warning'),
                        };
                    });
                if (filas.length) {
                    gruposRenderizados += 1;
                    const sub = eq.porcentaje !== null ? eq.porcentaje + '% ocupación' : 'Sin datos';
                    contenedorEl.appendChild(crearGrupoTablero(doc, eq.nombre, sub, filas, tablero, ui));
                }
            });
        }
        if (!gruposRenderizados) {
            contenedorEl.appendChild(crearEl(doc, 'div', 'card prg-grupo-card', 'No hay filas para mostrar con el filtro actual.'));
        }
    }

    const api = {
        renderizarResumenYAlertas,
        renderizarBandejaFichas,
        renderizarBandejaCompetencias,
        renderizarPincelActivo,
        renderizarTablero,
    };

    if (typeof module !== 'undefined' && module.exports) module.exports = api;
    else raiz.ProgramacionTableroRender = api;
}(typeof window !== 'undefined' ? window : globalThis));
