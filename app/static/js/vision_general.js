/* Visión general de la ficha: el selector de corte aplica el filtro al cambiar.
 * Sin JavaScript queda visible el botón "Aplicar"; con él, el botón sobra.
 * Las tarjetas con data-abrir-modal abren el diálogo indicado (p. ej. RAPs vencidos). */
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

    function iniciarAbrirModal(raiz, ventana) {
        var botones = raiz.querySelectorAll('[data-abrir-modal]');
        Array.prototype.forEach.call(botones, function (boton) {
            boton.addEventListener('click', function () {
                var id = boton.getAttribute('data-abrir-modal');
                if (ventana && typeof ventana.abrirModal === 'function') {
                    ventana.abrirModal(id);
                    return;
                }
                var dialogo = raiz.getElementById(id);
                if (dialogo && typeof dialogo.showModal === 'function') dialogo.showModal();
            });
        });
        return botones.length;
    }

    function iniciar(doc) {
        iniciarSelectorCorte(doc);
        iniciarAbrirModal(doc, global);
    }

    if (typeof module !== 'undefined' && module.exports) {
        module.exports = { iniciarSelectorCorte: iniciarSelectorCorte, iniciarAbrirModal: iniciarAbrirModal };
        return;
    }

    var doc = global.document;
    if (doc.readyState === 'loading') {
        doc.addEventListener('DOMContentLoaded', function () { iniciar(doc); });
    } else {
        iniciar(doc);
    }
}(typeof window !== 'undefined' ? window : globalThis));
