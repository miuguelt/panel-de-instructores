/* Planeación de la ficha: controlador del modal pedagógico (apertura, búsqueda, copiar e imprimir). */
(function (root) {
    'use strict';

    function initModalPedagogico(renderMetricasFn) {
        const modal = document.getElementById('modal-pedagogico');
        const cat = root.PlaneacionCatalogo || {};
        let catalogo = {};
        try {
            const raw = document.getElementById('pl-catalogo-json');
            if (raw && raw.textContent) catalogo = JSON.parse(raw.textContent);
        } catch (e) {
            console.error('Error al cargar catálogo pedagógico', e);
        }
        let currentModalDato = null;

        function abrirModalPlaneacion(targetNombre) {
            if (!modal) return;
            let dato = cat.buscarEnCatalogo ? cat.buscarEnCatalogo(catalogo, targetNombre) : null;
            if (!dato) {
                dato = {
                    nombre: targetNombre, norma: targetNombre, codigo_norma: '', tipo: 'tecnica',
                    horas_programa: 0, horas_planeadas: 0, horas_directas: 0, horas_independientes: 0,
                    porcentaje_avance: 0, conocimientos_proceso: [], conocimientos_saber: [],
                    criterios_evaluacion: [], perfil_instructor: {}, resultados_programa: [], resultados_planeados: [],
                };
            }
            currentModalDato = dato;
            const titleEl = document.getElementById('pl-modal-title');
            const subEl = document.getElementById('pl-modal-sub');
            const badgeEl = document.getElementById('pl-modal-badge');
            const codeBadge = document.getElementById('pl-modal-code-badge');
            const phaseBadge = document.getElementById('pl-modal-phase-badge');
            const metricsBar = document.getElementById('modal-metrics-bar');
            const searchInput = document.getElementById('modal-search-input');
            if (searchInput) searchInput.value = '';
            titleEl.textContent = dato.nombre || targetNombre;
            subEl.textContent = dato.norma ? `Norma: ${dato.norma}` : 'Diseño curricular oficial';

            const cod = dato.codigo_norma || '';
            if (codeBadge) {
                codeBadge.style.display = cod ? 'inline-block' : 'none';
                if (cod) codeBadge.textContent = `Código Norma: ${cod}`;
            }
            if (phaseBadge) {
                phaseBadge.style.display = dato.etiqueta_trimestre ? 'inline-block' : 'none';
                if (dato.etiqueta_trimestre) phaseBadge.textContent = `Planeada: ${dato.etiqueta_trimestre}`;
            }

            const tipoTexto = dato.tipo === 'tecnica' ? 'Competencia Técnica (Exigible)'
                : (dato.tipo === 'ingles' ? 'Inglés (Flexible)'
                    : (dato.tipo === 'productiva' ? 'Etapa Productiva' : 'Competencia Transversal'));
            badgeEl.textContent = tipoTexto;
            badgeEl.className = 'pl-chip is-tone ' + (dato.tipo === 'tecnica' ? 'pl-tone-info' : (dato.tipo === 'productiva' ? 'pl-tone-success' : 'pl-tone-neutral'));

            const statusBar = document.getElementById('modal-status-bar');
            if (statusBar) {
                const tonoMap = { success: 'is-success', warning: 'is-warning', danger: 'is-danger', info: 'is-info' };
                const dotClass = tonoMap[dato.estado_tono || 'neutral'] || 'is-neutral';
                const estadoLabel = dato.estado_label || (dato.porcentaje_avance >= 80 ? 'Al día' : 'En progreso');
                const desfase = dato.dias_desfase || 0;
                const esc = cat.escapeHtml || (s => String(s || ''));
                const parts = [`<span class="pl-status-dot ${dotClass}"></span>`, `<span class="pl-status-label">${esc(estadoLabel)}</span>`];
                if (desfase > 0) parts.push('<span class="pl-status-sep">·</span>', `<span class="pl-status-detail" style="color:var(--danger); font-weight:700;">${desfase} días de retraso</span>`);
                if (dato.fecha_primera_aprobacion || dato.fecha_cierre_real) {
                    parts.push('<span class="pl-status-sep">·</span>', `<span class="pl-status-detail">${dato.fecha_primera_aprobacion ? `<strong>${dato.fecha_primera_aprobacion}</strong>` : '—'} → ${dato.fecha_cierre_real ? `<strong>${dato.fecha_cierre_real}</strong>` : 'sin cerrar'}</span>`);
                }
                if (dato.instructores && dato.instructores.length) parts.push('<span class="pl-status-sep">·</span>', `<span class="pl-status-detail">${esc(dato.instructores.join(', '))}</span>`);
                statusBar.innerHTML = parts.join('');
                statusBar.style.display = 'flex';
            }

            if (typeof renderMetricasFn === 'function') renderMetricasFn(dato, metricsBar);
            if (cat.renderModalPanels) cat.renderModalPanels(dato, '');

            document.querySelectorAll('.pl-modal-tab').forEach((t, i) => {
                t.classList.toggle('is-active', i === 0);
                t.setAttribute('aria-selected', i === 0 ? 'true' : 'false');
            });
            document.querySelectorAll('.pl-modal-pane').forEach(p => { p.classList.toggle('is-active', p.id === 'pane-todo'); });
            root.abrirModal(modal);
        }

        function cerrarModalPlaneacion() {
            root.cerrarModal(modal);
            currentModalDato = null;
        }

        const searchInput = document.getElementById('modal-search-input');
        if (searchInput && cat.renderModalPanels) {
            const filtrar = (val) => { if (currentModalDato) cat.renderModalPanels(currentModalDato, val); };
            const debounced = (root.FiltroVista && root.FiltroVista.debounce) ? root.FiltroVista.debounce(filtrar, 180) : filtrar;
            searchInput.addEventListener('input', function () { debounced(this.value); });
        }

        const btnCopiar = document.getElementById('btn-copiar-ficha');
        if (btnCopiar) {
            btnCopiar.addEventListener('click', function () {
                if (!currentModalDato) return;
                const d = currentModalDato;
                const perf = d.perfil_instructor || {};
                const sec = (t, arr, empty) => `=========================================\n${t}\n=========================================\n${arr && arr.length ? arr.map(i => `• ${i}\n`).join('') : `${empty}\n`}\n`;
                let texto = `COMPETENCIA: ${d.nombre}\n`;
                if (d.norma) texto += `NORMA: ${d.norma}\n`;
                if (d.codigo_norma) texto += `CÓDIGO DE NORMA: ${d.codigo_norma}\n`;
                texto += `HORAS: ${d.horas_programa || d.horas_planeadas || 0} h | AVANCE: ${d.porcentaje_avance || 0}%\n\n`;
                texto += sec('1. CONOCIMIENTOS DE PROCESO (4.6.1)', d.conocimientos_proceso, '(No registrados en el documento)');
                texto += sec('2. CONOCIMIENTOS DEL SABER (4.6.2)', d.conocimientos_saber, '(No registrados en el documento)');
                texto += sec('3. CRITERIOS DE EVALUACIÓN (4.7)', d.criterios_evaluacion, '(No registrados en el documento)');
                texto += `=========================================\n4. PERFIL DEL INSTRUCTOR (4.8)\n=========================================\n`;
                if (perf.requisitos_academicos) texto += `Requisitos Académicos:\n${perf.requisitos_academicos}\n\n`;
                if (perf.experiencia) texto += `Experiencia:\n${perf.experiencia}\n\n`;
                if (perf.competencias && perf.competencias.length) texto += `Competencias Docentes:\n${perf.competencias.map(c => `• ${c}\n`).join('')}\n`;
                const raps = d.resultados_planeados || d.resultados_programa || [];
                texto += `=========================================\n5. RESULTADOS DE APRENDIZAJE (4.5)\n=========================================\n`;
                if (raps.length) raps.forEach(r => { texto += `• RAP: ${r.rap || r.nombre || ''} (${r.porcentaje_avance || 0}% aprobado)\n`; });
                navigator.clipboard.writeText(texto).then(() => {
                    const orig = btnCopiar.innerHTML;
                    btnCopiar.innerHTML = '¡Copiado!';
                    setTimeout(() => { btnCopiar.innerHTML = orig; }, 2000);
                }).catch(err => console.error('Error al copiar al portapapeles', err));
            });
        }

        const btnImprimir = document.getElementById('btn-imprimir-ficha');
        if (btnImprimir) {
            btnImprimir.addEventListener('click', function () {
                const tabTodo = document.querySelector('.pl-modal-tab[data-pane="pane-todo"]');
                if (tabTodo) tabTodo.click();
                root.print();
            });
        }

        document.addEventListener('click', function (e) {
            const targetBtn = e.target.closest('[data-pedagogico-target]');
            if (targetBtn) {
                e.preventDefault();
                const nom = targetBtn.getAttribute('data-pedagogico-target');
                if (nom) abrirModalPlaneacion(nom);
            }
        });

        const closeBtn = document.getElementById('pl-modal-close-btn');
        if (closeBtn) closeBtn.addEventListener('click', cerrarModalPlaneacion);
        if (modal) {
            modal.addEventListener('click', function (e) { if (e.target === modal) cerrarModalPlaneacion(); });
            document.addEventListener('keydown', function (e) { if (e.key === 'Escape' && modal.classList.contains('is-open')) cerrarModalPlaneacion(); });
        }
        document.querySelectorAll('.pl-modal-tab').forEach(tab => {
            tab.addEventListener('click', function () {
                const paneId = this.getAttribute('data-pane');
                document.querySelectorAll('.pl-modal-tab').forEach(t => {
                    t.classList.toggle('is-active', t === tab);
                    t.setAttribute('aria-selected', t === tab ? 'true' : 'false');
                });
                document.querySelectorAll('.pl-modal-pane').forEach(p => p.classList.toggle('is-active', p.id === paneId));
            });
        });

        return { abrirModalPlaneacion };
    }

    root.PlaneacionModal = { initModalPedagogico };
})(window);
