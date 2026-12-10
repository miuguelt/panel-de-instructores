/* Planeación de la ficha: Centro de Carga Unificada y Drag & Drop. */
(function (root) {
    'use strict';

    function initCargaUnificada() {
        const formCarga = document.getElementById('form-carga-unificada');
        const dropzones = document.querySelectorAll('.pl-dropzone');
        const btnAnalizar = document.getElementById('btn-ejecutar-analisis');
        const feedbackMsg = document.getElementById('pl-carga-feedback');

        function mostrarFeedback(texto, tono) {
            if (!feedbackMsg) return;
            feedbackMsg.style.display = 'inline-block';
            feedbackMsg.className = 'pl-carga-msg ' + (tono || 'pl-tone-warning');
            feedbackMsg.textContent = texto;
        }

        function limpiarFeedback() {
            if (!feedbackMsg) return;
            feedbackMsg.textContent = '';
            feedbackMsg.style.display = 'none';
        }

        function extensionAceptada(file, input) {
            if (!file || !input || typeof input.getAttribute !== 'function') return true;
            const accept = (input.getAttribute('accept') || '').trim().toLowerCase();
            if (!accept) return true;
            const nombre = (file.name || '').trim().toLowerCase();
            const tokens = accept.split(',').map(function (t) { return t.trim(); }).filter(Boolean);
            const exts = tokens.filter(function (t) { return t.startsWith('.'); });
            if (exts.length) return exts.some(function (ext) { return nombre.endsWith(ext); });
            const mime = (file.type || '').trim().toLowerCase();
            return !mime || tokens.includes(mime);
        }

        function asignarArchivoAInput(input, files) {
            if (typeof DataTransfer === 'function') {
                try {
                    const dt = new DataTransfer();
                    for (let i = 0; i < files.length; i += 1) dt.items.add(files[i]);
                    input.files = dt.files;
                    return;
                } catch (_) {}
            }
            input.files = files;
        }

        dropzones.forEach(function (dz) {
            const inputId = dz.getAttribute('data-input-target');
            const input = document.getElementById(inputId);
            if (!input) return;
            const preview = dz.querySelector('.pl-file-preview');
            const textSpan = dz.querySelector('.pl-dropzone-text');
            const bannerSeleccionados = document.getElementById('pl-banner-seleccionados');
            const bannerCount = document.getElementById('pl-banner-seleccionados-count');
            const btnTexto = document.getElementById('btn-ejecutar-texto');

            function refrescarEstadoArchivos() {
                let totalSeleccionados = 0;
                const fileInputs = formCarga ? formCarga.querySelectorAll('input[type="file"]') : [];
                fileInputs.forEach(inp => { if (inp.files && inp.files.length > 0) totalSeleccionados += inp.files.length; });
                if (bannerSeleccionados && bannerCount) {
                    if (totalSeleccionados > 0) {
                        bannerSeleccionados.style.display = 'flex';
                        bannerCount.textContent = totalSeleccionados + (totalSeleccionados === 1 ? ' archivo listo' : ' archivos listos');
                        if (btnTexto) btnTexto.textContent = `Ejecutar Análisis Completo (${totalSeleccionados} ${totalSeleccionados === 1 ? 'archivo listo' : 'archivos listos'})`;
                        if (btnAnalizar) btnAnalizar.classList.add('is-pulsing');
                    } else {
                        bannerSeleccionados.style.display = 'none';
                        if (btnTexto) btnTexto.textContent = 'Ejecutar Análisis Completo';
                        if (btnAnalizar) btnAnalizar.classList.remove('is-pulsing');
                    }
                }
            }

            function limpiarSeleccion() {
                dz.classList.remove('has-file');
                if (preview) { preview.textContent = ''; preview.style.display = 'none'; }
                if (textSpan) textSpan.style.display = '';
                refrescarEstadoArchivos();
            }

            function actualizarNombre(file) {
                if (!file) { limpiarSeleccion(); return; }
                if (!extensionAceptada(file, input)) {
                    input.value = '';
                    limpiarSeleccion();
                    const accept = (typeof input.getAttribute === 'function' ? input.getAttribute('accept') : '') || '';
                    const exts = accept.split(',').map(function (t) { return t.trim(); }).filter(function (t) { return t.startsWith('.'); });
                    mostrarFeedback(`El archivo «${file.name}» no tiene el formato esperado${exts.length ? ' (' + exts.join(', ') + ')' : ''}.`, 'pl-tone-warning');
                    return;
                }
                limpiarFeedback();
                dz.classList.add('has-file');
                if (preview) {
                    preview.style.display = 'block';
                    const resumen = `Seleccionado: ${file.name} (${Math.round(file.size / 1024)} KB)`;
                    if (typeof document.createElement === 'function') {
                        preview.textContent = '';
                        const spanInfo = document.createElement('span');
                        spanInfo.textContent = resumen + ' ';
                        const btnQuitar = document.createElement('button');
                        btnQuitar.type = 'button';
                        btnQuitar.className = 'btn btn-xs btn-outline pl-btn-quitar';
                        btnQuitar.textContent = 'Quitar';
                        btnQuitar.setAttribute('aria-label', `Quitar ${file.name}`);
                        btnQuitar.addEventListener('click', function (ev) {
                            if (ev && typeof ev.stopPropagation === 'function') ev.stopPropagation();
                            input.value = '';
                            try { if (typeof DataTransfer === 'function') input.files = new DataTransfer().files; } catch (_) {}
                            limpiarSeleccion();
                            limpiarFeedback();
                        });
                        preview.appendChild(spanInfo);
                        preview.appendChild(btnQuitar);
                    } else {
                        preview.textContent = resumen;
                    }
                }
                if (textSpan) textSpan.style.display = 'none';
                refrescarEstadoArchivos();
            }

            dz.addEventListener('click', function (e) {
                const esQuitar = e.target && typeof e.target.closest === 'function' && e.target.closest('.pl-btn-quitar');
                if (e.target !== input && !esQuitar) input.click();
            });
            input.addEventListener('change', function () {
                if (this.files && this.files[0]) actualizarNombre(this.files[0]); else limpiarSeleccion();
            });
            ['dragenter', 'dragover'].forEach(eventName => {
                dz.addEventListener(eventName, function (e) { e.preventDefault(); e.stopPropagation(); dz.classList.add('is-dragover'); });
            });
            ['dragleave', 'drop'].forEach(eventName => {
                dz.addEventListener(eventName, function (e) { e.preventDefault(); e.stopPropagation(); dz.classList.remove('is-dragover'); });
            });
            dz.addEventListener('drop', function (e) {
                const items = e.dataTransfer ? Array.from(e.dataTransfer.items || []) : [];
                const contieneCarpeta = items.some(function (item) {
                    const entrada = item.webkitGetAsEntry ? item.webkitGetAsEntry() : null;
                    return entrada && entrada.isDirectory;
                });
                if (contieneCarpeta || !e.dataTransfer || !e.dataTransfer.files.length || e.dataTransfer.files.length > 1) {
                    mostrarFeedback(
                        contieneCarpeta
                            ? 'Seleccione el documento Excel o PDF correspondiente. Para entregar una carpeta como evidencia, comprímala en un ZIP desde el panel del aprendiz.'
                            : 'Arrastre un solo archivo en cada espacio de carga.',
                        'pl-tone-warning'
                    );
                    return;
                }
                if (e.dataTransfer.files[0]) {
                    if (!extensionAceptada(e.dataTransfer.files[0], input)) { actualizarNombre(e.dataTransfer.files[0]); return; }
                    asignarArchivoAInput(input, e.dataTransfer.files);
                    actualizarNombre(input.files[0] || e.dataTransfer.files[0]);
                }
            });
        });

        if (formCarga) {
            formCarga.addEventListener('submit', function (e) {
                const fileInputs = formCarga.querySelectorAll('input[type="file"]');
                let hayArchivos = false;
                fileInputs.forEach(i => { if (i.files && i.files.length > 0) hayArchivos = true; });
                if (!hayArchivos) {
                    e.preventDefault();
                    const slotJuiciosListo = formCarga.querySelector('.pl-carga-slot[data-slot="juicios"].is-listo');
                    const slotPlanListo = formCarga.querySelector('.pl-carga-slot[data-slot="planeacion"].is-listo');
                    mostrarFeedback(
                        slotJuiciosListo && !slotPlanListo
                            ? 'El reporte de juicios ya está sincronizado. Arrastra o selecciona la Planeación Pedagógica (.xlsx) para ejecutar el análisis completo.'
                            : 'Selecciona o arrastra al menos un archivo antes de ejecutar el análisis.',
                        'pl-tone-warning'
                    );
                }
            });
        }
    }

    root.PlaneacionCarga = { initCargaUnificada };
})(window);
