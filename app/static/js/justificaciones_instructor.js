/* Interacciones sin diálogos nativos para la bandeja de justificaciones del instructor. */
'use strict';

(function (doc) {
    function initMotivosSugeridos() {
        doc.addEventListener('click', function (evento) {
            const boton = evento.target.closest('[data-motivo-chip]');
            if (!boton) return;
            const formulario = boton.closest('form');
            const campo = formulario ? formulario.querySelector('textarea[name="motivo_respuesta"]') : null;
            if (!campo) return;
            campo.value = boton.getAttribute('data-motivo-chip') || '';
            campo.focus();
        });
    }

    if (doc.readyState === 'loading') {
        doc.addEventListener('DOMContentLoaded', initMotivosSugeridos);
    } else {
        initMotivosSugeridos();
    }
})(document);
