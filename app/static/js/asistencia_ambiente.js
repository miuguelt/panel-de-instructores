/**
 * Comportamiento dinámico del selector de ambiente en el llamado a lista:
 * alterna el campo de lugar libre, solicita motivo si cambia frente al ambiente
 * programado y consulta cruces en vivo sin bloquear el guardado de asistencia.
 */
(function (raiz) {
    'use strict';

    function actualizarCamposAmbiente(doc) {
        if (!doc || !doc.getElementById) return { esOtro: false, huboCambio: false };
        const sel = doc.getElementById('asistencia-ambiente-opcion');
        const wrapOtro = doc.getElementById('asistencia-ambiente-otro-wrap');
        const inpOtro = doc.getElementById('asistencia-ambiente-texto');
        const wrapMotivo = doc.getElementById('asistencia-motivo-cambio-wrap');
        if (!sel) return { esOtro: false, huboCambio: false };

        const valor = String(sel.value || '');
        const programado = sel.dataset ? String(sel.dataset.ambienteProgramado || '') : '';
        const esOtro = valor === '__otro__';
        const huboCambio = esOtro || Boolean(programado && valor && valor !== programado);

        if (wrapOtro) wrapOtro.hidden = !esOtro;
        if (inpOtro) inpOtro.required = esOtro;
        if (wrapMotivo) wrapMotivo.hidden = !huboCambio;
        return { esOtro, huboCambio };
    }

    function pintarAlertaCruce(doc, payload) {
        const alerta = doc && doc.getElementById ? doc.getElementById('asistencia-alerta-ambiente') : null;
        if (!alerta) return null;
        const textos = [];
        if (payload && payload.alerta_mantenimiento) textos.push(payload.alerta_mantenimiento);
        if (payload && payload.mensaje) textos.push(payload.mensaje);
        if (!textos.length) {
            alerta.hidden = true;
            alerta.textContent = '';
            return alerta;
        }
        alerta.hidden = false;
        alerta.textContent = textos.join(' ');
        return alerta;
    }

    function verificarOcupacionEnVivo(doc, buscar) {
        const sel = doc && doc.getElementById ? doc.getElementById('asistencia-ambiente-opcion') : null;
        const fechaEl = doc && doc.getElementById ? doc.getElementById('fecha') : null;
        const jornadaEl = doc && doc.getElementById ? doc.getElementById('asistencia-jornada') : null;
        if (!sel || !sel.dataset || !sel.dataset.verificarUrl || typeof buscar !== 'function') {
            return Promise.resolve(null);
        }
        const valor = String(sel.value || '');
        if (!valor || valor === '__otro__') {
            pintarAlertaCruce(doc, null);
            return Promise.resolve(null);
        }
        const params = new URLSearchParams();
        params.set('ambiente_id', valor);
        if (sel.dataset.fichaId) params.set('ficha_id', sel.dataset.fichaId);
        if (fechaEl && fechaEl.value) params.set('fecha', fechaEl.value);
        if (jornadaEl && jornadaEl.value) params.set('jornada', jornadaEl.value);

        const url = sel.dataset.verificarUrl + '?' + params.toString();
        return buscar(url, { headers: { Accept: 'application/json' }, credentials: 'same-origin' })
            .then(function (resp) { return resp && resp.ok ? resp.json() : null; })
            .catch(function () { return null; })
            .then(function (data) {
                pintarAlertaCruce(doc, data);
                return data;
            });
    }

    function initAsistenciaAmbiente(doc, win) {
        const sel = doc && doc.getElementById ? doc.getElementById('asistencia-ambiente-opcion') : null;
        if (!sel) return null;
        const buscar = win && win.fetch ? win.fetch.bind(win) : null;
        const ejecutar = function () {
            actualizarCamposAmbiente(doc);
            if (buscar) verificarOcupacionEnVivo(doc, buscar);
        };
        sel.addEventListener('change', ejecutar);
        const fechaEl = doc.getElementById('fecha');
        const jornadaEl = doc.getElementById('asistencia-jornada');
        if (fechaEl) fechaEl.addEventListener('change', ejecutar);
        if (jornadaEl) jornadaEl.addEventListener('change', ejecutar);
        actualizarCamposAmbiente(doc);
        return sel;
    }

    function arrancar(ventana) {
        const doc = ventana.document;
        if (doc.readyState === 'loading') {
            doc.addEventListener('DOMContentLoaded', initAsistenciaAmbiente.bind(null, doc, ventana));
            return false;
        }
        initAsistenciaAmbiente(doc, ventana);
        return true;
    }

    const api = {
        actualizarCamposAmbiente,
        pintarAlertaCruce,
        verificarOcupacionEnVivo,
        initAsistenciaAmbiente,
        arrancar,
    };
    if (typeof module !== 'undefined' && module.exports) module.exports = api;
    else { raiz.AsistenciaAmbiente = api; arrancar(raiz); }
}(typeof window !== 'undefined' ? window : globalThis));
