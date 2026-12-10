/* Planeación de la ficha: estado de importación asíncrona, métricas del modal y coordinación. */
(function () {
    // 1. Estado de importación asíncrona
    const pendiente = document.querySelector('[data-importacion-id]');
    if (pendiente) {
        const url = pendiente.dataset.estadoUrl + pendiente.dataset.importacionId;
        let intentos = 0;
        const maxIntentos = 60;

        function actualizarBannerEstado(tituloTexto, mensajeTexto, esError) {
            if (pendiente.classList) {
                pendiente.classList.remove('pl-tone-info', 'pl-tone-warning', 'pl-tone-danger');
                pendiente.classList.add(esError ? 'pl-tone-danger' : 'pl-tone-warning');
            }
            if (esError && typeof pendiente.setAttribute === 'function') {
                pendiente.setAttribute('role', 'alert');
            }
            if (typeof pendiente.querySelector === 'function') {
                const tituloEl = pendiente.querySelector('strong');
                const cuerpoEl = pendiente.querySelector('p');
                if (tituloEl && tituloTexto) tituloEl.textContent = tituloTexto;
                if (cuerpoEl && mensajeTexto) cuerpoEl.textContent = mensajeTexto;
            }
        }

        const revisar = function () {
            intentos += 1;
            fetch(url, { credentials: 'same-origin', headers: { 'Accept': 'application/json' } })
                .then(function (respuesta) {
                    if (!respuesta || !respuesta.ok) {
                        throw new Error('HTTP_' + (respuesta ? respuesta.status : 0));
                    }
                    return respuesta.json();
                })
                .then(function (datos) {
                    if (!datos || !datos.estado) {
                        if (intentos < maxIntentos) {
                            window.setTimeout(revisar, 3000);
                        } else {
                            actualizarBannerEstado(
                                'No se pudo confirmar el estado del reporte',
                                'Recarga la página para comprobar si la importación terminó.',
                                false
                            );
                        }
                        return;
                    }
                    if (datos.estado === 'completado') {
                        const cleanUrl = new URL(window.location.href);
                        cleanUrl.searchParams.delete('importacion_id');
                        window.location.replace(cleanUrl.toString());
                    } else if (datos.estado === 'error') {
                        actualizarBannerEstado(
                            'No se pudo procesar el reporte',
                            datos.error || 'Verifica el formato del archivo e inténtalo nuevamente.',
                            true
                        );
                    } else if (intentos < maxIntentos) {
                        window.setTimeout(revisar, 2500);
                    } else {
                        actualizarBannerEstado(
                            'El procesamiento está tardando más de lo habitual',
                            'Recarga la página en unos segundos para comprobar el estado del reporte.',
                            false
                        );
                    }
                })
                .catch(function () {
                    if (intentos < maxIntentos) {
                        window.setTimeout(revisar, 5000);
                    } else {
                        actualizarBannerEstado(
                            'No fue posible consultar el estado del reporte',
                            'Recarga la página para comprobar si la importación quedó registrada.',
                            false
                        );
                    }
                });
        };
        window.setTimeout(revisar, 1200);
    }

    function renderMetricasModal(dato, metricsBar) {
        // Métricas resumidas gráficas (3 columnas)
        const horasOficiales = dato.horas_programa || dato.horas_planeadas || 0;
        const horasPlan = dato.horas_planeadas || 0;
        const avance = dato.porcentaje_avance !== undefined ? dato.porcentaje_avance : 0;
        const rapsList = dato.resultados_planeados || dato.resultados_programa || [];
        const totalRaps = rapsList.length;
        let rapsAprobados = 0;
        if (dato.resultados_planeados) {
            rapsAprobados = dato.resultados_planeados.filter(r => (r.porcentaje_avance || 0) >= 80).length;
        }

        const pctCobHoras = horasOficiales > 0 ? Math.round((horasPlan / horasOficiales) * 100) : null;
        const pctRapsOk = totalRaps > 0 ? Math.round((rapsAprobados / totalRaps) * 100) : 0;

        const nCrit = (dato.criterios_evaluacion || []).length;
        const nProc = (dato.conocimientos_proceso || []).length;
        const nSab = (dato.conocimientos_saber || []).length;

        if (metricsBar) {
            metricsBar.innerHTML = `
                <div class="pl-metric-box">
                    <span class="pl-metric-val">${pctCobHoras === null ? 'Sin referencia de horas' : `${horasPlan} / ${horasOficiales} h`}</span>
                    <span class="pl-metric-lbl">${pctCobHoras === null ? 'Cobertura de horas no disponible' : `Cobertura de horas (${pctCobHoras}%)`}</span>
                    <div class="pl-progress-mini-wrap" title="${pctCobHoras === null ? 'No hay horas registradas para calcular la cobertura.' : `Cobertura de horas: ${pctCobHoras}%`}">
                        <div class="pl-progress-mini-bar pl-tone-${pctCobHoras === null ? 'neutral' : pctCobHoras >= 100 ? 'success' : 'warning'}" style="width:${pctCobHoras === null ? 0 : Math.min(pctCobHoras, 100)}%;"></div>
                    </div>
                </div>
                <div class="pl-metric-box">
                    <span class="pl-metric-val ${avance >= 80 ? 'pl-tone-success' : ''}">${avance}%</span>
                    <span class="pl-metric-lbl">Avance en Ficha</span>
                    <div class="pl-progress-mini-wrap" title="Avance en ficha: ${avance}%">
                        <div class="pl-progress-mini-bar pl-tone-${dato.estado_tono || (avance >= 80 ? 'success' : 'info')}" style="width:${avance}%;"></div>
                    </div>
                </div>
                <div class="pl-metric-box">
                    <span class="pl-metric-val">${rapsAprobados} / ${totalRaps} RAPs</span>
                    <span class="pl-metric-lbl">Cierre RAPs (${pctRapsOk}%)</span>
                    <div class="pl-progress-mini-wrap" title="RAPs cerrados: ${pctRapsOk}%">
                        <div class="pl-progress-mini-bar pl-tone-${pctRapsOk === 100 ? 'success' : 'info'}" style="width:${pctRapsOk}%;"></div>
                    </div>
                </div>
            `;
        }

        // Conteo en badges de pestañas
        document.getElementById('tab-cnt-proceso').textContent = nProc ? `(${nProc})` : '';
        document.getElementById('tab-cnt-saber').textContent = nSab ? `(${nSab})` : '';
        document.getElementById('tab-cnt-criterios').textContent = nCrit ? `(${nCrit})` : '';
        document.getElementById('tab-cnt-resultados').textContent = totalRaps ? `(${totalRaps})` : '';
    }

    if (window.PlaneacionCarga) window.PlaneacionCarga.initCargaUnificada();
    const modalApi = window.PlaneacionModal ? window.PlaneacionModal.initModalPedagogico(renderMetricasModal) : null;
    if (window.PlaneacionGraficos) {
        window.PlaneacionGraficos.initGraficosPlaneacion(modalApi ? modalApi.abrirModalPlaneacion : null);
    }
})();
