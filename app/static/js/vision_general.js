/* Visión general de la ficha: el selector de corte aplica el filtro al cambiar.
 * Sin JavaScript queda visible el botón "Aplicar"; con él, el botón sobra. */
(function (global) {
    'use strict';

    function enviar(formulario) {
        if (typeof formulario.requestSubmit === 'function') {
            formulario.requestSubmit();
        } else {
            formulario.submit();
        }
    }

    function iniciarSelectorCorte(raiz) {
        var formularios = raiz.querySelectorAll('form[data-vision-corte]');
        Array.prototype.forEach.call(formularios, function (formulario) {
            var selector = formulario.querySelector('select[data-autosubmit]');
            var boton = formulario.querySelector('[data-autosubmit-boton]');
            if (!selector) return;
            if (boton) boton.hidden = true;
            selector.addEventListener('change', function () {
                selector.setAttribute('aria-busy', 'true');
                enviar(formulario);
            });
        });
        return formularios.length;
    }

    if (typeof module !== 'undefined' && module.exports) {
        module.exports = { iniciarSelectorCorte: iniciarSelectorCorte };
        return;
    }

    var doc = global.document;
    if (doc.readyState === 'loading') {
        doc.addEventListener('DOMContentLoaded', function () { iniciarSelectorCorte(doc); });
    } else {
        iniciarSelectorCorte(doc);
    }
}(typeof window !== 'undefined' ? window : globalThis));
