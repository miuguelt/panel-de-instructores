/* Cola offline ligera para el registro de asistencia cuando no hay conexión (intranet/VPN). */
(function (root) {
    'use strict';

    var CLAVE_COLA = 'sena_asistencia_cola_offline_v1';

    function leerCola(storage) {
        try {
            var crudo = (storage || root.localStorage).getItem(CLAVE_COLA);
            var lista = crudo ? JSON.parse(crudo) : [];
            return Array.isArray(lista) ? lista : [];
        } catch (_err) {
            return [];
        }
    }

    function guardarCola(lista, storage) {
        try {
            (storage || root.localStorage).setItem(CLAVE_COLA, JSON.stringify(lista));
            return true;
        } catch (_err) {
            return false;
        }
    }

    function encolarAsistencia(payload, storage) {
        var cola = leerCola(storage);
        cola.push({
            id: Date.now() + '-' + Math.random().toString(16).slice(2, 8),
            creado_en: new Date().toISOString(),
            payload: payload,
        });
        guardarCola(cola, storage);
        return cola.length;
    }

    function sincronizarCola(enviarFn, storage) {
        var cola = leerCola(storage);
        if (!cola.length || typeof enviarFn !== 'function') {
            return Promise.resolve({ enviados: 0, pendientes: cola.length });
        }
        var restantes = [];
        var enviados = 0;
        return cola.reduce(function (promesa, item) {
            return promesa.then(function () {
                return Promise.resolve(enviarFn(item.payload))
                    .then(function (ok) {
                        if (ok === false) {
                            restantes.push(item);
                        } else {
                            enviados += 1;
                        }
                    })
                    .catch(function () {
                        restantes.push(item);
                    });
            });
        }, Promise.resolve()).then(function () {
            guardarCola(restantes, storage);
            return { enviados: enviados, pendientes: restantes.length };
        });
    }

    var api = {
        CLAVE_COLA: CLAVE_COLA,
        leerCola: leerCola,
        encolarAsistencia: encolarAsistencia,
        sincronizarCola: sincronizarCola,
    };

    if (typeof module !== 'undefined' && module.exports) {
        module.exports = api;
    } else {
        root.SenaAsistenciaOffline = api;
    }
}(typeof window !== 'undefined' ? window : globalThis));
