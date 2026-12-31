/**
 * Interacciones del módulo Ambientes: alternar modo de creación en lote (lista vs rango)
 * y verificar ocupación en vivo al crear reservas puntuales.
 */
(function (raiz) {
    'use strict';

    function actualizarModoLote(doc) {
        const select = doc && doc.getElementById ? doc.getElementById('amb-modo-lote') : null;
        if (!select) return null;
        const esRango = select.value === 'rango';
        if (typeof doc.querySelectorAll === 'function') {
            doc.querySelectorAll('[data-lote-modo="rango"]').forEach(function (el) { el.hidden = !esRango; });
            doc.querySelectorAll('[data-lote-modo="lista"]').forEach(function (el) { el.hidden = esRango; });
        }
        return esRango ? 'rango' : 'lista';
    }

    function pintarEstadoReserva(doc, payload) {
        const el = doc && doc.getElementById ? doc.getElementById('amb-reserva-alerta') : null;
        if (!el) return null;
        const partes = [];
        if (payload && payload.alerta_mantenimiento) partes.push(payload.alerta_mantenimiento);
        if (payload && payload.mensaje) partes.push(payload.mensaje);
        if (!partes.length) {
            el.hidden = true;
            el.textContent = '';
            return el;
        }
        el.hidden = false;
        el.textContent = partes.join(' ');
        return el;
    }

    function verificarReservaEnVivo(doc, buscar) {
        const form = doc && doc.getElementById ? doc.getElementById('amb-form-reserva') : null;
        if (!form || !form.dataset || !form.dataset.verificarUrl || typeof buscar !== 'function') {
            return Promise.resolve(null);
        }
        const amb = doc.getElementById('res-ambiente');
        const fecha = doc.getElementById('res-fecha');
        const jornada = doc.getElementById('res-jornada');
        if (!amb || !amb.value || !fecha || !fecha.value || !jornada || !jornada.value) {
            pintarEstadoReserva(doc, null);
            return Promise.resolve(null);
        }
        const params = new URLSearchParams();
        params.set('ambiente_id', amb.value);
        params.set('fecha', fecha.value);
        params.set('jornada', jornada.value);
        return buscar(form.dataset.verificarUrl + '?' + params.toString(), {
            headers: { Accept: 'application/json' },
            credentials: 'same-origin',
        })
            .then(function (r) { return r && r.ok ? r.json() : null; })
            .catch(function () { return null; })
            .then(function (data) {
                pintarEstadoReserva(doc, data);
                return data;
            });
    }

    function initAmbientes(doc, win) {
        const selectLote = doc && doc.getElementById ? doc.getElementById('amb-modo-lote') : null;
        if (selectLote) {
            selectLote.addEventListener('change', function () { actualizarModoLote(doc); });
            actualizarModoLote(doc);
        }
        const formReserva = doc && doc.getElementById ? doc.getElementById('amb-form-reserva') : null;
        if (formReserva) {
            const buscar = win && win.fetch ? win.fetch.bind(win) : null;
            const revisar = function () {
                if (buscar) verificarReservaEnVivo(doc, buscar);
            };
            ['res-ambiente', 'res-fecha', 'res-jornada'].forEach(function (id) {
                const el = doc.getElementById(id);
                if (el) el.addEventListener('change', revisar);
            });
            const ambInicial = doc.getElementById('res-ambiente');
            if (ambInicial && ambInicial.value) revisar();
        }
        return true;
    }

    function arrancar(ventana) {
        const doc = ventana.document;
        if (doc.readyState === 'loading') {
            doc.addEventListener('DOMContentLoaded', initAmbientes.bind(null, doc, ventana));
            return false;
        }
        initAmbientes(doc, ventana);
        return true;
    }

    const api = {
        actualizarModoLote,
        pintarEstadoReserva,
        verificarReservaEnVivo,
        initAmbientes,
        arrancar,
    };
    if (typeof module !== 'undefined' && module.exports) module.exports = api;
    else { raiz.AmbientesUI = api; arrancar(raiz); }
}(typeof window !== 'undefined' ? window : globalThis));
