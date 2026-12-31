/**
 * Consulta en vivo de disponibilidad, bloqueo inmediato de instructores ocupados,
 * alertas preventivas, envío resiliente sin pérdida de datos y acciones de tramo.
 */
(function (raiz) {
    'use strict';

    function obtenerSeleccion(win) {
        if (win && win.ProgramacionSeleccion) return win.ProgramacionSeleccion;
        if (typeof require === 'function') {
            try { return require('./programacion_seleccion.js'); } catch (e) { return null; }
        }
        return raiz.ProgramacionSeleccion || null;
    }

    function campo(form, nombre) {
        return form && form.elements ? form.elements[nombre] : null;
    }

    function opciones(form, nombre) {
        const el = campo(form, nombre);
        if (!el) return [];
        return el.length !== undefined && !el.tagName ? Array.from(el) : [el];
    }

    function valoresMarcados(form, nombre) {
        return opciones(form, nombre).filter(function (o) { return o.checked; }).map(function (o) { return String(o.value); });
    }

    function valorRadio(form, nombre, defecto) {
        const elegido = opciones(form, nombre).find(function (o) { return o.checked; });
        return elegido ? elegido.value : defecto;
    }

    function mostrarAlertaInline(form, nivel, mensaje) {
        const doc = form && form.ownerDocument;
        const alerta = (doc && doc.getElementById && doc.getElementById('prg-alerta-disponibilidad'))
            || (typeof form.querySelector === 'function' && form.querySelector('[data-prg-alerta]'))
            || null;
        if (!alerta) return null;
        if (!mensaje) {
            alerta.hidden = true;
            alerta.textContent = '';
            if (alerta.classList) alerta.classList.remove('alert-error', 'alert-warning', 'alert-info', 'alert-success');
            return alerta;
        }
        const claseNivel = nivel === 'danger' ? 'alert-error' : ('alert-' + (nivel || 'info'));
        alerta.hidden = false;
        alerta.textContent = mensaje;
        if (alerta.classList) {
            alerta.classList.remove('alert-error', 'alert-warning', 'alert-info', 'alert-success');
            alerta.classList.add(claseNivel);
        }
        return alerta;
    }

    function mostrarAlertaHorasInline(form, alertaHoras) {
        const doc = form && form.ownerDocument;
        const el = (doc && doc.getElementById && doc.getElementById('prg-alerta-horas'))
            || (typeof form.querySelector === 'function' && form.querySelector('[data-prg-alerta-horas]'))
            || null;
        if (!el) return null;
        if (!alertaHoras || !alertaHoras.texto) {
            el.hidden = true;
            el.textContent = '';
            if (el.classList) el.classList.remove('alert-error', 'alert-warning', 'alert-info', 'alert-success');
            return el;
        }
        const claseNivel = alertaHoras.nivel === 'danger' ? 'alert-error' : 'alert-warning';
        el.hidden = false;
        el.textContent = alertaHoras.texto;
        if (el.classList) {
            el.classList.remove('alert-error', 'alert-warning', 'alert-info', 'alert-success');
            el.classList.add(claseNivel);
        }
        return el;
    }

    function actualizarBloqueApoyoTransversal(form, visible, marcadoOpcional) {
        const bloque = typeof form.querySelector === 'function' ? form.querySelector('[data-prg-apoyo-transversal]') : null;
        const check = campo(form, 'es_apoyo_transversal');
        if (typeof marcadoOpcional === 'boolean' && check) check.checked = marcadoOpcional;
        if (bloque) bloque.hidden = !(visible || (check && check.checked));
    }

    function actualizarBloqueTraslapeFicha(form, visible, marcadoOpcional) {
        const bloque = typeof form.querySelector === 'function' ? form.querySelector('[data-prg-traslape-ficha]') : null;
        const check = campo(form, 'permitir_traslape_ficha');
        if (typeof marcadoOpcional === 'boolean' && check) check.checked = marcadoOpcional;
        if (bloque) bloque.hidden = !(visible || (check && check.checked));
    }

    function mostrarAlertaAmbienteInline(form, payload) {
        const doc = form && form.ownerDocument;
        const el = (doc && doc.getElementById && doc.getElementById('prg-alerta-ambiente'))
            || (typeof form.querySelector === 'function' && form.querySelector('[data-prg-alerta-ambiente]'))
            || null;
        if (!el) return null;
        const mensajes = [];
        let nivel = 'alert-warning';
        if (payload && payload.alerta_mantenimiento) {
            mensajes.push(payload.alerta_mantenimiento);
            nivel = 'alert-error';
        }
        if (payload && payload.mensaje_choque_ambiente) {
            mensajes.push(payload.mensaje_choque_ambiente);
            nivel = 'alert-error';
        }
        if (payload && payload.alerta_aforo && payload.alerta_aforo.mensaje) {
            mensajes.push(payload.alerta_aforo.mensaje);
        }
        if (!mensajes.length) {
            el.hidden = true;
            el.textContent = '';
            if (el.classList) el.classList.remove('alert-error', 'alert-warning', 'alert-info', 'alert-success');
            return el;
        }
        el.hidden = false;
        el.textContent = mensajes.join(' ');
        if (el.classList) {
            el.classList.remove('alert-error', 'alert-warning', 'alert-info', 'alert-success');
            el.classList.add(nivel);
        }
        return el;
    }

    function actualizarBloqueCompartirAmbiente(form, visible, marcadoOpcional) {
        const bloque = typeof form.querySelector === 'function' ? form.querySelector('[data-prg-compartir-ambiente]') : null;
        const check = campo(form, 'permitir_compartir_ambiente');
        if (typeof marcadoOpcional === 'boolean' && check) check.checked = marcadoOpcional;
        if (bloque) bloque.hidden = !(visible || (check && check.checked));
    }

    function actualizarBotonGuardar(form, bloquear) {
        const boton = typeof form.querySelector === 'function' ? form.querySelector('[data-prg-guardar], button[type="submit"]') : null;
        if (!boton) return;
        boton.disabled = Boolean(bloquear);
        if (typeof boton.setAttribute === 'function') boton.setAttribute('aria-disabled', bloquear ? 'true' : 'false');
    }

    function actualizarOpcionesInstructores(select, payload, seleccionApi, instructorActual) {
        if (!select || !select.options) return;
        const instructores = payload && payload.instructores ? payload.instructores : null;
        Array.from(select.options).forEach(function (opt) {
            if (!opt.value) return;
            if (!opt.dataset) opt.dataset = {};
            if (!opt.dataset.labelBase) opt.dataset.labelBase = opt.textContent;
            const info = instructores ? instructores[String(opt.value)] : null;
            if (!info || !seleccionApi) {
                opt.textContent = opt.dataset.labelBase;
                opt.disabled = false;
                return;
            }
            const res = seleccionApi.etiquetaOpcionInstructor(opt.dataset.labelBase, info);
            opt.textContent = res.texto;
            opt.disabled = res.disabled && String(opt.value) !== String(instructorActual || '');
        });
    }

    function actualizarResumenDisponibilidad(form, payload, seleccionApi) {
        const doc = form && form.ownerDocument;
        const resumenEl = doc && doc.getElementById ? doc.getElementById('prg-disponibilidad-resumen') : null;
        if (!resumenEl) return;
        if (!payload || !payload.instructores || payload.valido === false || !seleccionApi) {
            resumenEl.textContent = '';
            return;
        }
        const conteo = seleccionApi.resumirDisponibilidad(payload);
        resumenEl.textContent = conteo.total
            ? conteo.disponibles + ' disponible(s) · ' + conteo.bloqueados + ' ocupado(s) en este tramo.'
            : '';
    }

    function aplicarDisponibilidad(form, payload, win) {
        const seleccionApi = obtenerSeleccion(win || raiz);
        if (!form) return null;
        const selectInstructor = campo(form, 'instructor_id');
        const instructorActual = selectInstructor ? selectInstructor.value : '';
        actualizarOpcionesInstructores(selectInstructor, payload, seleccionApi, instructorActual);
        actualizarResumenDisponibilidad(form, payload, seleccionApi);
        if (!seleccionApi) return null;

        const checkApoyo = campo(form, 'es_apoyo_transversal');
        const checkTraslape = campo(form, 'permitir_traslape_ficha');
        const compInput = campo(form, 'competencia');
        const evaluacion = seleccionApi.evaluarDisponibilidadInstructor(payload, instructorActual, {
            esApoyoTransversal: Boolean(checkApoyo && checkApoyo.checked),
            permitirTraslapeFicha: Boolean(checkTraslape && checkTraslape.checked),
            competencia: compInput ? compInput.value : '',
        });
        mostrarAlertaInline(form, evaluacion.nivelAlerta, evaluacion.mensaje);
        mostrarAlertaAmbienteInline(form, payload);
        mostrarAlertaHorasInline(form, evaluacion.alertaHoras || null);
        actualizarBloqueApoyoTransversal(form, evaluacion.requiereApoyoTransversal);
        actualizarBloqueTraslapeFicha(form, evaluacion.requiereTraslapeFicha);
        actualizarBloqueCompartirAmbiente(form, Boolean(payload && payload.requiere_compartir_ambiente));
        actualizarBotonGuardar(form, evaluacion.bloquearGuardar);
        return evaluacion;
    }

    function construirParametrosDisponibilidad(form) {
        const inicio = campo(form, 'fecha_inicio') ? campo(form, 'fecha_inicio').value : '';
        const porSemanas = valorRadio(form, 'modo', 'semanas') === 'semanas';
        const fin = porSemanas && campo(form, 'fecha_fin') ? campo(form, 'fecha_fin').value : inicio;
        if (!inicio || !fin) return null;

        const params = new URLSearchParams();
        params.set('fecha_inicio', inicio);
        params.set('fecha_fin', fin);
        const jornada = valorRadio(form, 'jornada', '');
        if (jornada) params.set('jornada', jornada);
        const horasSesion = campo(form, 'horas_sesion') ? String(campo(form, 'horas_sesion').value || '').trim() : '';
        if (horasSesion) params.set('horas_sesion', horasSesion);
        const fichaId = campo(form, 'ficha_id') ? campo(form, 'ficha_id').value : '';
        if (fichaId) params.set('ficha_id', fichaId);
        const ambienteId = campo(form, 'ambiente_id') ? campo(form, 'ambiente_id').value : '';
        if (ambienteId) params.set('ambiente_id', ambienteId);
        const competencia = campo(form, 'competencia') ? campo(form, 'competencia').value : '';
        if (competencia) params.set('competencia', competencia);
        const apoyo = campo(form, 'es_apoyo_transversal');
        if (apoyo && apoyo.checked) params.set('es_apoyo_transversal', '1');
        const traslape = campo(form, 'permitir_traslape_ficha');
        if (traslape && traslape.checked) params.set('permitir_traslape_ficha', '1');
        const compartir = campo(form, 'permitir_compartir_ambiente');
        if (compartir && compartir.checked) params.set('permitir_compartir_ambiente', '1');
        if (form.dataset && form.dataset.asignacionId) params.set('excluir_id', form.dataset.asignacionId);

        if (porSemanas) {
            valoresMarcados(form, 'dias_semana').forEach(function (d) { params.append('dias_semana', d); });
        } else {
            const sel = obtenerSeleccion(raiz);
            if (sel) sel.diasSeleccionadosEnRango(inicio, inicio).forEach(function (d) { params.append('dias_semana', d); });
        }
        return params;
    }

    function cargarDisponibilidad(form, buscar, win, controladorRef) {
        const contenedor = typeof form.querySelector === 'function' ? form.querySelector('[data-url-disponibilidad]') : null;
        const urlBase = contenedor && contenedor.dataset ? contenedor.dataset.urlDisponibilidad : '';
        if (!urlBase) return Promise.resolve(null);
        const params = construirParametrosDisponibilidad(form);
        if (!params) {
            aplicarDisponibilidad(form, null, win);
            return Promise.resolve(null);
        }
        if (controladorRef && controladorRef.actual) controladorRef.actual.abort();
        const Abortador = (win && win.AbortController) || (typeof AbortController !== 'undefined' ? AbortController : null);
        const controlador = Abortador ? new Abortador() : null;
        if (controladorRef) controladorRef.actual = controlador;

        const opcionesFetch = { headers: { Accept: 'application/json' }, credentials: 'same-origin' };
        if (controlador) opcionesFetch.signal = controlador.signal;
        const sep = urlBase.indexOf('?') === -1 ? '?' : '&';

        return buscar(urlBase + sep + params.toString(), opcionesFetch)
            .then(function (r) { return r && r.ok ? r.json() : null; })
            .catch(function () { return null; })
            .then(function (payload) {
                if (controlador && controlador.signal && controlador.signal.aborted) return null;
                if (payload && typeof payload === 'object' && !Array.isArray(payload) && payload.instructores) {
                    aplicarDisponibilidad(form, payload, win);
                    return payload;
                }
                return null;
            });
    }

    function serializarFormulario(form, win) {
        const FormEl = (win && win.HTMLFormElement) || (typeof HTMLFormElement !== 'undefined' ? HTMLFormElement : null);
        const FormDataCtor = (win && win.FormData) || (typeof FormData !== 'undefined' ? FormData : null);
        if (FormDataCtor && FormEl && form instanceof FormEl) return new FormDataCtor(form);
        const datos = new URLSearchParams();
        if (!form || !form.elements) return datos;
        Object.keys(form.elements).forEach(function (nombre) {
            const item = form.elements[nombre];
            if (!item) return;
            if (item.length !== undefined && !item.tagName) {
                Array.from(item).forEach(function (op) { if (op && op.checked) datos.append(nombre, op.value || ''); });
            } else if (item.type === 'checkbox' || item.type === 'radio') {
                if (item.checked) datos.append(nombre, item.value || '');
            } else if (item.value !== undefined) {
                datos.append(nombre, item.value);
            }
        });
        return datos;
    }

    function navegarARedireccion(win, url) {
        if (url && win && win.location && typeof win.location.assign === 'function') win.location.assign(url);
        else if (win && win.location && typeof win.location.reload === 'function') win.location.reload();
    }

    function enviarPeticionPost(url, body, buscar, win, form, onError) {
        return buscar(url, {
            method: 'POST',
            body: body,
            headers: { Accept: 'application/json', 'X-Requested-With': 'XMLHttpRequest' },
            credentials: 'same-origin',
        }).then(function (respuesta) {
            if (!respuesta) {
                onError('No se recibió respuesta del servidor. Conservamos los datos ingresados.');
                return { ok: false };
            }
            if (respuesta.redirected && respuesta.url) {
                navegarARedireccion(win, respuesta.url);
                return { ok: true, redirect: respuesta.url };
            }
            const tipo = respuesta.headers && typeof respuesta.headers.get === 'function' ? (respuesta.headers.get('content-type') || '') : 'application/json';
            if (tipo.indexOf('json') === -1 && typeof respuesta.json !== 'function') {
                if (respuesta.ok) navegarARedireccion(win, null);
                return { ok: Boolean(respuesta.ok) };
            }
            return Promise.resolve(respuesta.json()).then(function (data) {
                if (respuesta.ok && (!data || data.ok !== false)) {
                    navegarARedireccion(win, data && data.redirect);
                    return data || { ok: true };
                }
                const mensaje = (data && (data.error || data.mensaje)) || 'No se pudo completar la operación.';
                if (data && data.codigo === 'requiere_confirmacion_transversal') actualizarBloqueApoyoTransversal(form, true);
                if (data && data.codigo === 'choque_ficha') actualizarBloqueTraslapeFicha(form, true);
                if (data && data.codigo === 'choque_ambiente') actualizarBloqueCompartirAmbiente(form, true);
                onError(mensaje, data);
                return data || { ok: false, error: mensaje };
            }).catch(function () {
                if (respuesta.ok) { navegarARedireccion(win, null); return { ok: true }; }
                onError('La respuesta del servidor no pudo interpretarse. Tus datos siguen en el formulario.');
                return { ok: false };
            });
        }).catch(function () {
            onError('No fue posible conectar con el servidor. Tus datos siguen intactos para reintentar.');
            return { ok: false };
        });
    }

    function enviarFormularioResiliente(form, buscar, win) {
        const submitBtn = typeof form.querySelector === 'function' ? form.querySelector('[data-prg-guardar], button[type="submit"]') : null;
        if (submitBtn) {
            submitBtn.disabled = true;
            if (typeof submitBtn.setAttribute === 'function') submitBtn.setAttribute('aria-busy', 'true');
        }
        return enviarPeticionPost(form.action, serializarFormulario(form, win), buscar, win, form, function (msg) {
            mostrarAlertaInline(form, 'danger', msg);
        }).then(function (res) {
            if (submitBtn && (!res || !res.ok)) {
                submitBtn.disabled = false;
                if (typeof submitBtn.setAttribute === 'function') submitBtn.setAttribute('aria-busy', 'false');
            }
            return res;
        });
    }

    function prepararCamposTramo(form, datos) {
        const info = datos || {};
        if (form.dataset) {
            form.dataset.asignacionId = info.id ? String(info.id) : '';
            form.dataset.urlLiberar = info.urlLiberar || '';
            form.dataset.urlReemplazar = info.urlReemplazar || '';
        }
        const doc = form.ownerDocument;
        if (!doc || !doc.getElementById) return;
        const tDesde = doc.getElementById('prg-tramo-desde');
        const tHasta = doc.getElementById('prg-tramo-hasta');
        const rDesde = doc.getElementById('prg-reemplazo-desde');
        const rHasta = doc.getElementById('prg-reemplazo-hasta');
        const rSelect = doc.getElementById('prg-reemplazo-instructor');
        const rApoyo = doc.getElementById('prg-reemplazo-apoyo');
        if (tDesde) tDesde.value = info.inicio || '';
        if (tHasta) tHasta.value = info.fin || '';
        if (rDesde) rDesde.value = info.inicio || '';
        if (rHasta) rHasta.value = info.fin || '';
        if (rApoyo) rApoyo.checked = false;
        if (rSelect && rSelect.options) {
            rSelect.value = '';
            Array.from(rSelect.options).forEach(function (opt) {
                opt.hidden = Boolean(info.instructor && opt.value === String(info.instructor));
            });
        }
    }

    function ejecutarAccionTramo(form, tipo, buscar, win) {
        const doc = form.ownerDocument;
        const url = tipo === 'liberar' ? (form.dataset && form.dataset.urlLiberar) : (form.dataset && form.dataset.urlReemplazar);
        if (!url) return Promise.resolve({ ok: false });

        const params = new URLSearchParams();
        ['csrf_token', 'vista', 'perspectiva', 'fecha', 'equipo', 'programa', 'jornada_filtro', 'motivo'].forEach(function (n) {
            const el = campo(form, n);
            if (el && el.value !== undefined) params.set(n, el.value);
        });
        if (tipo === 'liberar') {
            const d = doc.getElementById('prg-tramo-desde');
            const h = doc.getElementById('prg-tramo-hasta');
            params.set('fecha_desde', d ? d.value : '');
            params.set('fecha_hasta', h ? h.value : '');
        } else {
            const nuevo = doc.getElementById('prg-reemplazo-instructor');
            const d = doc.getElementById('prg-reemplazo-desde');
            const h = doc.getElementById('prg-reemplazo-hasta');
            const apoyo = doc.getElementById('prg-reemplazo-apoyo');
            if (!nuevo || !nuevo.value) {
                mostrarAlertaInline(form, 'warning', 'Elige el instructor de reemplazo antes de continuar.');
                return Promise.resolve({ ok: false });
            }
            params.set('nuevo_instructor_id', nuevo.value);
            if (d && d.value) params.set('fecha_desde', d.value);
            if (h && h.value) params.set('fecha_hasta', h.value);
            if (apoyo && apoyo.checked) params.set('es_apoyo_transversal', '1');
        }
        return enviarPeticionPost(url, params, buscar, win, form, function (msg) {
            mostrarAlertaInline(form, 'danger', msg);
        });
    }

    const api = {
        mostrarAlertaInline, mostrarAlertaAmbienteInline, mostrarAlertaHorasInline,
        actualizarBloqueApoyoTransversal, actualizarBloqueTraslapeFicha, actualizarBloqueCompartirAmbiente,
        actualizarBotonGuardar,
        actualizarOpcionesInstructores, aplicarDisponibilidad, cargarDisponibilidad,
        prepararCamposTramo, enviarFormularioResiliente, ejecutarAccionTramo,
    };

    if (typeof module !== 'undefined' && module.exports) module.exports = api;
    else raiz.ProgramacionDisponibilidad = api;
}(typeof window !== 'undefined' ? window : globalThis));
