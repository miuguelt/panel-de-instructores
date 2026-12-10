/* Planeación de la ficha: tooltips de Curva S, proyección, CFD, radar y teclado. */
(function (root) {
    'use strict';

    function initGraficosPlaneacion(abrirModalFn) {
        const tooltip = document.getElementById('pl-chart-tooltip');

        function showTooltip(html, x, y, container) {
            if (!tooltip) return;
            tooltip.innerHTML = html;
            tooltip.style.display = 'block';
            tooltip.setAttribute('aria-hidden', 'false');
            const rect = (container || document.body).getBoundingClientRect();
            const tooltipRect = tooltip.getBoundingClientRect();
            let posX = x - rect.left + 12;
            let posY = y - rect.top - tooltipRect.height - 10;
            if (posX + tooltipRect.width > rect.width - 10) posX = x - rect.left - tooltipRect.width - 12;
            if (posY < 10) posY = y - rect.top + 18;
            tooltip.style.left = Math.max(posX, 8) + 'px';
            tooltip.style.top = Math.max(posY, 8) + 'px';
        }

        function hideTooltip() {
            if (!tooltip) return;
            tooltip.style.display = 'none';
            tooltip.setAttribute('aria-hidden', 'true');
        }

        document.querySelectorAll('.pl-curve-dot').forEach(dot => {
            dot.addEventListener('mouseenter', function (e) {
                const g = k => this.getAttribute(k);
                const tri = g('data-trimestre') || '', nom = g('data-nombre') || '', rango = g('data-rango') || '';
                const estadoLbl = g('data-estado-lbl') || '', dias = g('data-dias') || '';
                const planPct = g('data-plan-pct') || '0', planH = g('data-plan-h') || '0', planInc = g('data-plan-inc') || '0';
                const realPct = g('data-real-pct'), realH = g('data-real-h'), realInc = g('data-real-inc'), svH = g('data-sv-h');
                let html = `<div class="pl-tooltip-title"><strong>${tri}</strong> · ${nom} ${estadoLbl ? '<span class="pl-chip" style="font-size:0.65rem; margin-left:0.3rem;">' + estadoLbl + '</span>' : ''}</div><div class="pl-tooltip-body">`;
                if (rango) html += `<div class="pl-tooltip-row" style="color:var(--accent-primary); font-size:0.72rem; margin-bottom:0.3rem;"><span>Período:</span><strong>${rango} ${dias ? '(' + dias + ' días)' : ''}</strong></div>`;
                html += `<div class="pl-tooltip-row"><span>Planeado acumulado:</span><strong>${planPct}% (${planH} h)</strong></div>`;
                html += (realPct !== null && realPct !== '')
                    ? `<div class="pl-tooltip-row"><span>Aprobado real:</span><strong>${realPct}% (${realH} h)</strong></div>`
                    : `<div class="pl-tooltip-row pl-tone-neutral"><span>Aprobado real:</span><em>Aún no ejecutado</em></div>`;
                if (svH !== null && svH !== '') {
                    const svVal = parseFloat(svH);
                    html += `<div class="pl-tooltip-row"><span>Diferencia frente al plan:</span><strong style="color:${svVal >= 0 ? 'var(--success)' : 'var(--danger)'}">${svVal > 0 ? '+' : ''}${svH} h</strong></div>`;
                }
                html += `<div class="pl-tooltip-sub">En este bloque: <span>+${planInc}h planeadas</span> · <span>${realInc !== null && realInc !== '' ? '+' + realInc + 'h aprobadas' : '—'}</span></div></div>`;
                showTooltip(html, e.clientX, e.clientY, dot.closest('.pl-curve-wrap'));
            });
            dot.addEventListener('mousemove', e => showTooltip(tooltip.innerHTML, e.clientX, e.clientY, dot.closest('.pl-curve-wrap')));
            dot.addEventListener('mouseleave', hideTooltip);
        });

        document.querySelectorAll('.pl-proj-circle').forEach(circle => {
            circle.addEventListener('mouseenter', function (e) {
                const tipo = this.getAttribute('data-prob-tipo') || 'Proyección';
                const fecha = this.getAttribute('data-prob-fecha') || '';
                const diasVsFin = this.getAttribute('data-prob-dias');
                let difTexto = '';
                if (diasVsFin !== null && diasVsFin !== '') {
                    const d = parseInt(diasVsFin, 10);
                    difTexto = d > 0 ? `<span style="color:var(--warning)">+${d} días después del fin lectivo</span>`
                        : (d < 0 ? `<span style="color:var(--success)">${-d} días antes del fin lectivo</span>`
                            : '<span style="color:var(--success)">Exactamente en la fecha de fin lectivo</span>');
                }
                const desc = tipo.includes('P10') ? 'Ritmo acelerado (+25% sobre la velocidad reciente de juicios).'
                    : (tipo.includes('P50') ? 'Ritmo esperado (mediana al ritmo de aprobaciones actual).'
                        : (tipo.includes('P90') ? 'Ritmo conservador (-30% sobre la velocidad reciente de juicios).' : ''));
                const html = `<div class="pl-tooltip-title"><strong>Escenario ${tipo}</strong></div><div class="pl-tooltip-body"><div class="pl-tooltip-row"><span>Fecha estimada de culminación:</span><strong style="color:var(--accent-primary); font-size:0.85rem;">${fecha}</strong></div>${difTexto ? `<div class="pl-tooltip-row"><span>Margen vs fin lectivo:</span><strong>${difTexto}</strong></div>` : ''}<div class="pl-tooltip-sub">${desc}</div></div>`;
                showTooltip(html, e.clientX, e.clientY, circle.closest('.pl-curve-wrap'));
            });
            circle.addEventListener('mousemove', e => showTooltip(tooltip.innerHTML, e.clientX, e.clientY, circle.closest('.pl-curve-wrap')));
            circle.addEventListener('mouseleave', hideTooltip);
        });

        document.querySelectorAll('.pl-interactive-cfd').forEach(col => {
            col.addEventListener('mouseenter', function (e) {
                const g = k => this.getAttribute(k);
                const html = `<div class="pl-tooltip-title"><strong>Flujo de RAPs en ${g('data-cfd-lbl')}</strong> (Total: ${g('data-cfd-tot')})</div><div class="pl-tooltip-body"><div class="pl-tooltip-row" style="color:var(--success)"><span>Aprobados (≥80%):</span><strong>${g('data-cfd-aprob')} (${g('data-cfd-aprob-pct')}%)</strong></div><div class="pl-tooltip-row" style="color:var(--accent-primary)"><span>En Evaluación SOFIA:</span><strong>${g('data-cfd-eval')} (${g('data-cfd-eval-pct')}%)</strong></div><div class="pl-tooltip-row" style="color:var(--warning)"><span>En Formación Activa:</span><strong>${g('data-cfd-form')} (${g('data-cfd-form-pct')}%)</strong></div><div class="pl-tooltip-row text-muted"><span>No Iniciados:</span><strong>${g('data-cfd-noin')} (${g('data-cfd-noin-pct')}%)</strong></div></div>`;
                showTooltip(html, e.clientX, e.clientY, document.body);
            });
            col.addEventListener('mousemove', e => showTooltip(tooltip.innerHTML, e.clientX, e.clientY, document.body));
            col.addEventListener('mouseleave', hideTooltip);
        });

        document.querySelectorAll('.pl-radar-dot').forEach(dot => {
            dot.addEventListener('mouseenter', function (e) {
                const g = k => this.getAttribute(k);
                const html = `<div class="pl-tooltip-title"><strong>${g('data-radar-nom')}</strong> (${g('data-radar-tipo')})</div><div class="pl-tooltip-body"><div class="pl-tooltip-row"><span>Avance Real Aprobado:</span><strong style="color:var(--success)">${g('data-radar-av')}%</strong></div><div class="pl-tooltip-row"><span>Horas Planificadas:</span><strong>${g('data-radar-hplan')} h</strong></div><div class="pl-tooltip-row"><span>Horas Oficiales (Programa):</span><strong>${g('data-radar-hprog')} h</strong></div><div class="pl-tooltip-sub" style="margin-top:0.3rem; font-size:0.68rem; color:var(--accent-primary);">Haz clic para abrir la ficha pedagógica</div></div>`;
                showTooltip(html, e.clientX, e.clientY, document.body);
            });
            dot.addEventListener('mouseleave', hideTooltip);
        });

        const modeBtns = document.querySelectorAll('[data-curve-mode]');
        const toggleEls = (els, show) => els.forEach(el => { el.style.display = show ? '' : 'none'; });
        const axisPct = document.querySelectorAll('.pl-axis-pct');
        const axisHoras = document.querySelectorAll('.pl-axis-horas');
        const valPct = document.querySelectorAll('.pl-val-pct');
        const valHoras = document.querySelectorAll('.pl-val-horas');
        const valInc = document.querySelectorAll('.pl-val-inc');

        modeBtns.forEach(btn => {
            btn.addEventListener('click', function () {
                modeBtns.forEach(b => b.classList.remove('is-active'));
                this.classList.add('is-active');
                const mode = this.getAttribute('data-curve-mode');
                toggleEls(axisPct, mode !== 'horas');
                toggleEls(axisHoras, mode === 'horas');
                toggleEls(valPct, mode !== 'horas' && mode !== 'velocidad');
                toggleEls(valHoras, mode === 'horas');
                toggleEls(valInc, mode === 'velocidad');
            });
        });

        document.addEventListener('keydown', function (e) {
            if (e.key !== 'Enter' && e.key !== ' ') return;
            const targetBtn = e.target.closest('[data-pedagogico-target]');
            if (targetBtn && targetBtn.tagName !== 'BUTTON' && targetBtn.tagName !== 'A') {
                e.preventDefault();
                const nom = targetBtn.getAttribute('data-pedagogico-target');
                if (nom && typeof abrirModalFn === 'function') abrirModalFn(nom);
                return;
            }
            const celdaHeat = e.target.closest('.pl-heatmap-cell');
            if (celdaHeat && typeof mostrarDetalleRap === 'function') {
                e.preventDefault();
                mostrarDetalleRap(celdaHeat);
            }
        });
    }

    root.PlaneacionGraficos = { initGraficosPlaneacion };
})(window);
