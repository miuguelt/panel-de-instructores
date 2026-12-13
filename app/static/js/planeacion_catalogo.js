/* Planeación de la ficha: búsqueda en catálogo y renderizado de paneles del modal pedagógico. */
(function (root) {
    'use strict';

    function normalizarClave(texto) {
        return (texto || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();
    }

    function tokenSimilarity(t1, t2) {
        if (!t1 || !t2) return 0;
        const stop = new Set(['de', 'la', 'del', 'las', 'los', 'el', 'en', 'para', 'y', 'a', 'con', 'por', 'al', 'segun']);
        const s1 = new Set(normalizarClave(t1).split(' ').filter(w => !stop.has(w) && w.length > 2));
        const s2 = new Set(normalizarClave(t2).split(' ').filter(w => !stop.has(w) && w.length > 2));
        if (s1.size === 0 || s2.size === 0) return 0;
        let inter = 0;
        s1.forEach(w => { if (s2.has(w)) inter++; });
        return inter / Math.min(s1.size, s2.size);
    }

    function buscarEnCatalogo(catalogo, target) {
        if (!target || !catalogo) return null;
        if (catalogo[target]) return catalogo[target];
        const normalizado = normalizarClave(target);
        if (catalogo[normalizado]) return catalogo[normalizado];
        for (const [k, v] of Object.entries(catalogo)) {
            if (k && (normalizado.includes(k) || k.includes(normalizado))) return v;
            if (v && v.norma && (normalizarClave(v.norma).includes(normalizado) || normalizado.includes(normalizarClave(v.norma)))) return v;
            if (v && v.codigo_norma && (v.codigo_norma === target || target.includes(v.codigo_norma))) return v;
        }
        const codMatch = target.match(/\b(\d{7,10})\b/);
        if (codMatch && catalogo[codMatch[1]]) return catalogo[codMatch[1]];
        let mejorMatch = null;
        let mejorScore = 0;
        for (const [k, v] of Object.entries(catalogo)) {
            const score = Math.max(tokenSimilarity(target, v.nombre || k), tokenSimilarity(target, v.norma || ''));
            if (score > 0.35 && score > mejorScore) { mejorScore = score; mejorMatch = v; }
        }
        return mejorMatch;
    }

    function escapeHtml(str) {
        if (!str) return '';
        return String(str).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
    }

    function highlightText(text, query) {
        if (!text) return '';
        const safeText = escapeHtml(text);
        if (!query || query.trim().length < 2) return safeText;
        const qClean = query.trim().replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
        return safeText.replace(new RegExp(`(${qClean})`, 'gi'), '<mark class="pl-highlight">$1</mark>');
    }

    function renderStructuredList(items, emptyMsg, sectionRef, query) {
        if (!items || !items.length) {
            return `<div class="pl-pedagogico-empty"><p class="pl-note">${emptyMsg}</p><div class="pl-pedagogico-tip"><strong>Sugerencia:</strong> Carga el <em>Programa de Formación (.pdf)</em> en el panel superior y haz clic en <em>Ejecutar Análisis Completo</em> para activar la extracción oficial de saberes y criterios.</div></div>`;
        }
        let html = sectionRef ? `<p class="pl-section-ref">Declarado en el Programa de Formación (<strong>${sectionRef}</strong>):</p>` : '';
        html += '<div class="pl-pedagogico-structured-list">';
        let inSubgroup = false;
        items.forEach(function (item) {
            const trimmed = item.trim();
            if (trimmed.endsWith(':') || (!trimmed.startsWith('*') && trimmed.toUpperCase() === trimmed && trimmed.length < 90 && !trimmed.includes('.'))) {
                if (inSubgroup) html += '</ul></div>';
                html += `<div class="pl-pedagogico-group"><h4 class="pl-pedagogico-subhead">${highlightText(trimmed, query)}</h4><ul class="pl-pedagogico-list">`;
                inSubgroup = true;
            } else {
                if (!inSubgroup) { html += '<div class="pl-pedagogico-group"><ul class="pl-pedagogico-list">'; inSubgroup = true; }
                html += `<li><span class="pl-item-dot" aria-hidden="true">•</span> <span>${highlightText(trimmed, query)}</span></li>`;
            }
        });
        if (inSubgroup) html += '</ul></div>';
        return html + '</div>';
    }

    function renderPerfilInstructor(perf, query) {
        perf = perf || {};
        const tieneAcad = !!perf.requisitos_academicos;
        const tieneExp = !!perf.experiencia;
        const tieneComp = perf.competencias && perf.competencias.length > 0;
        if (!tieneAcad && !tieneExp && !tieneComp) {
            return '<div class="pl-pedagogico-empty"><p class="pl-note">No hay requisitos de perfil docente especificados en el documento cargado.</p><div class="pl-pedagogico-tip"><strong>Sugerencia:</strong> Carga el <em>Programa de Formación (.pdf)</em> oficial para ver los requisitos académicos, años de experiencia laboral/docente y competencias requeridas.</div></div>';
        }
        let html = '<p class="pl-section-ref">Perfil docente requerido por el diseño curricular oficial (<strong>Sección 4.8</strong>):</p><div class="pl-perfil-grid">';
        if (tieneAcad) html += `<div class="pl-perfil-card is-academico"><div class="pl-perfil-head">4.8.1 Requisitos Académicos</div><div class="pl-perfil-body">${highlightText(perf.requisitos_academicos, query)}</div></div>`;
        if (tieneExp) html += `<div class="pl-perfil-card is-experiencia"><div class="pl-perfil-head">4.8.2 Experiencia Laboral y Docente</div><div class="pl-perfil-body">${highlightText(perf.experiencia, query)}</div></div>`;
        if (tieneComp) html += `<div class="pl-perfil-card is-competencias"><div class="pl-perfil-head">4.8.3 Competencias Docentes Exigidas</div><ul class="pl-pedagogico-list">${perf.competencias.map(c => `<li><span class="pl-item-dot" aria-hidden="true">•</span> <span>${highlightText(c, query)}</span></li>`).join('')}</ul></div>`;
        return html + '</div>';
    }

    function renderResultadosJuicios(dato, query) {
        let htmlRes = '';
        if (dato.resultados_planeados && dato.resultados_planeados.length) {
            htmlRes += '<p class="pl-section-ref">Resultados de aprendizaje articulados en la planeación pedagógica y contrastados con SOFIA Plus:</p><div class="pl-gap-list">';
            dato.resultados_planeados.forEach(r => {
                const avRap = r.porcentaje_avance || 0;
                const hDir = r.horas_directas || 0;
                const hInd = r.horas_independientes || 0;
                const hTot = r.horas_total || (hDir + hInd) || 0;
                htmlRes += `
                    <div class="pl-pedagogico-card">
                        <div class="pl-rap-head"><strong class="pl-rap-title">${highlightText(r.rap || 'Sin denominación', query)}</strong>${r.rap_codigo ? `<span class="pl-chip pl-tone-neutral">RAP: ${highlightText(r.rap_codigo, query)}</span>` : ''}</div>
                        <div class="pl-pedagogico-meta" style="margin-top:.5rem; margin-bottom:.3rem;">
                            <span class="pl-chip">${hTot} h (${hDir} directas + ${hInd} autónomas)</span>
                            <span class="pl-chip pl-tone-${r.estado_tono || 'neutral'} is-tone">${avRap}% aprobado (${r.aprendices_aprobados || 0} aprendices)</span>
                            ${r.actividad ? `<span class="pl-chip">${highlightText(r.actividad, query)}</span>` : ''}
                        </div>
                        <div class="pl-rap-progress-section" style="margin: 0.5rem 0;">
                            <div class="pl-rap-progress-label"><span>Aprobación en SOFIA Plus: <strong>${avRap}%</strong></span><small>${r.aprendices_aprobados || 0} aprendices con juicio evaluativo aprobado</small></div>
                            <div class="pl-progress-mini-wrap"><div class="pl-progress-mini-bar pl-tone-${r.estado_tono || 'info'}" style="width:${avRap}%;"></div></div>
                        </div>
                        ${r.instructores && r.instructores.length ? `<div class="pl-note" style="margin-top:.4rem;"><strong>Planeado para:</strong> ${highlightText(r.instructores.join(', '), query)}</div>` : ''}
                        ${r.evaluadores && r.evaluadores.length ? `<div class="pl-note"><strong>Evaluado en SOFIA por:</strong> ${highlightText(r.evaluadores.join(', '), query)}</div>` : ''}
                    </div>`;
            });
            htmlRes += '</div>';
        } else if (dato.resultados_programa && dato.resultados_programa.length) {
            htmlRes += '<p class="pl-section-ref">Resultados de aprendizaje oficiales del Programa de Formación (Sección 4.5):</p><ul class="pl-pedagogico-list">';
            dato.resultados_programa.forEach(r => { htmlRes += `<li><strong>${r.numero}</strong> — <span>${highlightText(r.nombre, query)}</span></li>`; });
            htmlRes += '</ul>';
        } else {
            htmlRes = '<p class="pl-note">No hay resultados de aprendizaje registrados para esta competencia.</p>';
        }
        return htmlRes;
    }

    function renderVistaIntegral(dato, query) {
        const nProc = (dato.conocimientos_proceso || []).length;
        const nSab = (dato.conocimientos_saber || []).length;
        const nCrit = (dato.criterios_evaluacion || []).length;
        const rapsList = dato.resultados_planeados || dato.resultados_programa || [];
        const avance = dato.porcentaje_avance !== undefined ? dato.porcentaje_avance : 0;
        const desfase = dato.dias_desfase || 0;
        const estadoLabel = dato.estado_label || (avance >= 80 ? 'Al día' : 'En progreso');
        const tono = dato.estado_tono || 'neutral';
        const rapsAprobados = dato.resultados_planeados ? dato.resultados_planeados.filter(r => (r.porcentaje_avance || 0) >= 80).length : 0;
        const tonoClase = tono === 'danger' ? 'is-danger' : (tono === 'warning' ? 'is-warning' : (tono === 'success' ? 'is-success' : ''));
        return `
            <div class="pl-modal-all-wrap">
                <div class="pl-competencia-summary">
                    <div class="pl-summary-item"><span class="pl-summary-label">Estado</span><span class="pl-summary-value ${tonoClase}">${escapeHtml(estadoLabel)}${desfase > 0 ? ` (${desfase} días)` : ''}</span></div>
                    <div class="pl-summary-item"><span class="pl-summary-label">RAPs cerrados</span><span class="pl-summary-value">${rapsAprobados} / ${rapsList.length}</span></div>
                    <div class="pl-summary-item"><span class="pl-summary-label">Primera aprobación</span><span class="pl-summary-value">${dato.fecha_primera_aprobacion || '—'}</span></div>
                    <div class="pl-summary-item"><span class="pl-summary-label">Cierre</span><span class="pl-summary-value">${dato.fecha_cierre_real || 'Sin cerrar'}</span></div>
                    ${dato.instructores && dato.instructores.length ? `<div class="pl-summary-item" style="grid-column: 1 / -1;"><span class="pl-summary-label">Instructores asignados</span><span class="pl-summary-value" style="font-weight:600; font-size:0.78rem;">${escapeHtml(dato.instructores.join(', '))}</span></div>` : ''}
                </div>
                <section class="pl-modal-section-card"><div class="pl-modal-section-head"><h4>4.7 Criterios de Evaluación</h4><span class="pl-chip pl-tone-success is-tone">${nCrit} criterios</span></div>${renderStructuredList(dato.criterios_evaluacion, 'No hay criterios de evaluación registrados para esta competencia en los documentos cargados.', '', query)}</section>
                <section class="pl-modal-section-card"><div class="pl-modal-section-head"><h4>4.5 Resultados de Aprendizaje y Juicios Evaluativos</h4><span class="pl-chip pl-tone-info is-tone">${rapsList.length} RAPs</span></div>${renderResultadosJuicios(dato, query)}</section>
                <details class="pl-collapsible-section"><summary><span>4.6.1 Conocimientos de Proceso</span><span class="pl-chip pl-tone-info is-tone">${nProc} ítems</span></summary><div class="pl-collapsible-body">${renderStructuredList(dato.conocimientos_proceso, 'No hay conocimientos de proceso registrados en el documento cargado.', '', query)}</div></details>
                <details class="pl-collapsible-section"><summary><span>4.6.2 Conocimientos del Saber (Conceptos y Principios)</span><span class="pl-chip pl-tone-info is-tone">${nSab} conceptos</span></summary><div class="pl-collapsible-body">${renderStructuredList(dato.conocimientos_saber, 'No hay conceptos o saberes registrados en el documento cargado.', '', query)}</div></details>
                <details class="pl-collapsible-section"><summary><span>4.8 Perfil del Instructor Exigido</span><span class="pl-chip pl-tone-neutral">Requisitos Curriculares</span></summary><div class="pl-collapsible-body">${renderPerfilInstructor(dato.perfil_instructor, query)}</div></details>
            </div>`;
    }

    function renderModalPanels(dato, query) {
        if (!dato) return;
        const setHtml = (id, html) => { const el = document.getElementById(id); if (el) el.innerHTML = html; };
        setHtml('todo-content', renderVistaIntegral(dato, query));
        setHtml('proceso-content', renderStructuredList(dato.conocimientos_proceso, 'No hay conocimientos de proceso registrados en el documento cargado.', 'Sección 4.6.1 Conocimientos de Proceso', query));
        setHtml('saber-content', renderStructuredList(dato.conocimientos_saber, 'No hay conceptos o conocimientos del saber registrados en el documento cargado.', 'Sección 4.6.2 Conocimientos del Saber', query));
        setHtml('criterios-content', renderStructuredList(dato.criterios_evaluacion, 'No hay criterios de evaluación registrados para esta competencia en los documentos cargados.', 'Sección 4.7 Criterios de Evaluación', query));
        setHtml('perfil-content', renderPerfilInstructor(dato.perfil_instructor, query));
        setHtml('resultados-content', renderResultadosJuicios(dato, query));
        const searchCountEl = document.getElementById('modal-search-count');
        if (searchCountEl) {
            if (query && query.trim().length >= 2) {
                const marks = document.querySelectorAll('#modal-pedagogico mark.pl-highlight');
                searchCountEl.textContent = marks.length ? `${marks.length} encontrados` : 'Sin coincidencias';
                searchCountEl.style.display = 'inline-block';
            } else {
                searchCountEl.textContent = '';
                searchCountEl.style.display = 'none';
            }
        }
    }

    root.PlaneacionCatalogo = { buscarEnCatalogo, escapeHtml, renderModalPanels, renderVistaIntegral };
})(window);
