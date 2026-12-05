(function () {
    'use strict';

    const dialog = document.getElementById('modal-datos-acta');
    if (!dialog) return;

    const formModal = document.getElementById('form-modal-datos-acta');
    const tituloEl = document.getElementById('modal-datos-acta-titulo');
    const inputFecha = document.getElementById('modal_fecha_reunion');
    const inputCorte = document.getElementById('modal_corte_id');
    const btnCerrar = document.getElementById('btn-cerrar-modal-acta');
    const btnCancelar = document.getElementById('btn-cancelar-modal-acta');

    function hoyIsoLocal() {
        const ahora = new Date();
        const y = ahora.getFullYear();
        const m = String(ahora.getMonth() + 1).padStart(2, '0');
        const d = String(ahora.getDate()).padStart(2, '0');
        return `${y}-${m}-${d}`;
    }

    function abrirModalParaForm(formOrigen) {
        const accion = formOrigen.getAttribute('action') || '';
        const titulo = formOrigen.dataset.actaTitulo || 'Datos de la reunión';
        formModal.setAttribute('action', accion);
        if (tituloEl) tituloEl.textContent = titulo;
        if (inputFecha && !inputFecha.value) {
            inputFecha.value = hoyIsoLocal();
        }
        if (inputCorte) {
            const selectCorte = formOrigen.querySelector('select[name="corte_id"]');
            inputCorte.value = selectCorte ? selectCorte.value : '';
        }
        if (typeof dialog.showModal === 'function') {
            dialog.showModal();
        } else {
            formOrigen.submit();
        }
    }

    document.querySelectorAll('form[data-acta-modal="1"]').forEach((formOrigen) => {
        formOrigen.addEventListener('submit', (ev) => {
            ev.preventDefault();
            abrirModalParaForm(formOrigen);
        });
    });

    function cerrarModal() {
        if (typeof dialog.close === 'function' && dialog.open) {
            dialog.close();
        }
    }

    if (btnCerrar) btnCerrar.addEventListener('click', cerrarModal);
    if (btnCancelar) btnCancelar.addEventListener('click', cerrarModal);
})();
