/* Búsqueda instantánea offline en el portal del Reglamento del Aprendiz (Acuerdo 009). */
'use strict';

(function (doc) {
    function normalizar(texto) {
        return (texto || '')
            .toLowerCase()
            .normalize('NFD')
            .replace(/[\u0300-\u036f]/g, '');
    }

    function initBuscadorReglamento() {
        const input = doc.getElementById('reglamento-search-input');
        const statusEl = doc.getElementById('reglamento-search-status');
        const emptyEl = doc.getElementById('reglamento-search-empty');
        if (!input) return;

        const tarjetas = Array.from(doc.querySelectorAll('[data-reglamento-item]'));
        const secciones = Array.from(doc.querySelectorAll('[data-reglamento-section]'));

        function filtrar() {
            const termino = normalizar(input.value.trim());
            let visibles = 0;

            for (const tarjeta of tarjetas) {
                const contenido = normalizar(tarjeta.getAttribute('data-reglamento-text') || tarjeta.textContent);
                const coincide = !termino || contenido.includes(termino);
                tarjeta.hidden = !coincide;
                if (coincide) visibles += 1;
            }

            for (const seccion of secciones) {
                const items = Array.from(seccion.querySelectorAll('[data-reglamento-item]'));
                seccion.hidden = items.length > 0 && items.every((item) => item.hidden);
            }

            if (emptyEl) emptyEl.hidden = visibles > 0;
            if (statusEl) {
                statusEl.textContent = termino
                    ? `${visibles} resultado${visibles === 1 ? '' : 's'} para «${input.value.trim()}».`
                    : `Mostrando ${tarjetas.length} disposiciones del reglamento.`;
            }
        }

        input.addEventListener('input', filtrar);
        filtrar();
    }

    if (doc.readyState === 'loading') {
        doc.addEventListener('DOMContentLoaded', initBuscadorReglamento);
    } else {
        initBuscadorReglamento();
    }
})(document);
