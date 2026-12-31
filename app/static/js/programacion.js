/**
 * Calendario de programación: abre el formulario de asignación ya rellenado
 * (nueva desde una celda, rango visual, semana S1..S5 o edición), delega
 * la consulta en vivo de disponibilidad y gestiona el estado del formulario.
 */
(function (raiz) {
    'use strict';

    function obtenerModulo(win, globalNombre, rutaLocal) {
        if (win && win[globalNombre]) return win[globalNombre];
        if (typeof require === 'function') {
            try { return require(rutaLocal); } catch (e) { return null; }
        }
        return raiz[globalNombre] || null;
    }

    function diasDesdeMascara(mascara) {
        const valor = Number(mascara) || 0;
        const dias = [];
        for (let bit = 0; bit <= 5; bit += 1) {
            if (valor & (1 << bit)) dias.push(String(bit));
        }
        return dias;
    }

    function campo(form, nombre) {
        return form && form.elements ? form.elements[nombre] : null;
    }

    function opciones(form, nombre) {
        const elemento = campo(form, nombre);
        if (!elemento) return [];
        return elemento.length !== undefined && !elemento.tagName ? Array.from(elemento) : [elemento];
    }

    function marcar(form, nombre, valores) {
        const elegidos = new Set((valores || []).map(String));
        opciones(form, nombre).forEach(function (opcion) {
            opcion.checked = elegidos.has(String(opcion.value));
        });
    }

    function modoActual(form) {
        const elegido = opciones(form, 'modo').find(function (o) { return o.checked; });
        return elegido ? elegido.value : 'semanas';
    }

    function aplicarModo(form) {
        const porSemanas = modoActual(form) === 'semanas';
        if (typeof form.querySelectorAll === 'function') {
            form.querySelectorAll('[data-prg-solo-semanas]').forEach(function (bloque) { bloque.hidden = !porSemanas; });
        }
        const fin = campo(form, 'fecha_fin');
        if (fin) fin.required = porSemanas;
        const etiqueta = typeof form.querySelector === 'function' ? form.querySelector('[data-prg-etiqueta-inicio]') : null;
        if (etiqueta) etiqueta.textContent = porSemanas ? 'Desde' : 'Fecha';
        return porSemanas;
    }

    function mostrarQuitar(form, urlEliminar) {
        const visible = Boolean(urlEliminar);
        const boton = typeof form.querySelector === 'function' ? form.querySelector('[data-prg-solo-editar]') : null;
        if (boton) boton.hidden = !visible;
        if (typeof form.querySelectorAll === 'function') {
            form.querySelectorAll('[data-prg-solo-editar]').forEach(function (bloque) { bloque.hidden = !visible; });
        }
        const eliminar = form.ownerDocument && form.ownerDocument.getElementById
            ? form.ownerDocument.getElementById('form-eliminar-asignacion')
            : null;
        if (eliminar && urlEliminar) eliminar.action = urlEliminar;
    }

    function actualizarEstadoSemanasRapidas(form, inicio, fin) {
        if (!form || typeof form.querySelectorAll !== 'function') return;
        form.querySelectorAll('[data-prg-semana]').forEach(function (chip) {
            const coincide = Boolean(inicio && fin && chip.dataset.inicio === inicio && chip.dataset.fin === fin);
            if (typeof chip.setAttribute === 'function') chip.setAttribute('aria-pressed', coincide ? 'true' : 'false');
            if (chip.classList && typeof chip.classList.toggle === 'function') chip.classList.toggle('is-active', coincide);
        });
    }

    function filtrarSelectFichas(form, termino) {
        const select = campo(form, 'ficha_id');
        if (!select || !select.options) return;
        const texto = String(termino || '').trim().toLowerCase();
        Array.from(select.options).forEach(function (opt) {
            if (!opt.value || opt.value === select.value) opt.hidden = false;
            else opt.hidden = Boolean(texto && String(opt.textContent || '').toLowerCase().indexOf(texto) === -1);
        });
    }

    function actualizarPlaceholderHoras(form) {
        const horasEl = campo(form, 'horas_sesion');
        if (!horasEl) return;
        const contenedor = typeof form.querySelector === 'function' ? form.querySelector('[data-horas-jornada]') : null;
        let mapa = { manana: 6, tarde: 6, noche: 4 };
        if (contenedor && contenedor.dataset && contenedor.dataset.horasJornada) {
            try { mapa = JSON.parse(contenedor.dataset.horasJornada); } catch (e) { /* mantiene estándar */ }
        }
        const elegida = opciones(form, 'jornada').find(function (o) { return o.checked; });
        const clave = elegida ? elegida.value : 'manana';
        const val = mapa[clave] !== undefined ? mapa[clave] : 6;
        horasEl.placeholder = 'Estándar de la jornada: ' + String(val).replace('.', ',') + ' h';
    }

    function limpiarEstadoDisponibilidad(form) {
        if (!form) return;
        if (form.dataset) form.dataset.asignacionId = '';
        filtrarSelectFichas(form, '');
        const disp = obtenerModulo(raiz, 'ProgramacionDisponibilidad', './programacion_disponibilidad.js');
        if (disp) {
            disp.actualizarOpcionesInstructores(campo(form, 'instructor_id'), null, null, '');
            disp.mostrarAlertaInline(form, null, '');
            if (disp.mostrarAlertaHorasInline) disp.mostrarAlertaHorasInline(form, null);
            if (disp.mostrarAlertaAmbienteInline) disp.mostrarAlertaAmbienteInline(form, null);
            disp.actualizarBloqueApoyoTransversal(form, false, false);
            if (disp.actualizarBloqueTraslapeFicha) disp.actualizarBloqueTraslapeFicha(form, false, false);
            if (disp.actualizarBloqueCompartirAmbiente) disp.actualizarBloqueCompartirAmbiente(form, false, false);
            disp.actualizarBotonGuardar(form, false);
        }
        const resumenEl = form.ownerDocument && form.ownerDocument.getElementById
            ? form.ownerDocument.getElementById('prg-disponibilidad-resumen')
            : null;
        if (resumenEl) resumenEl.textContent = '';
        actualizarEstadoSemanasRapidas(form, '', '');
    }

    function prepararCamposTramo(form, datos) {
        const disp = obtenerModulo(raiz, 'ProgramacionDisponibilidad', './programacion_disponibilidad.js');
        if (disp && disp.prepararCamposTramo) disp.prepararCamposTramo(form, datos);
    }

    function seleccionarSemana(form, datosSemana) {
        if (!form || !datosSemana) return form;
        const inicio = datosSemana.inicio || '';
        const fin = datosSemana.fin || inicio;
        marcar(form, 'modo', ['semanas']);
        if (campo(form, 'fecha_inicio')) campo(form, 'fecha_inicio').value = inicio;
        if (campo(form, 'fecha_fin')) campo(form, 'fecha_fin').value = fin;
        const listaDias = datosSemana.dias
            ? String(datosSemana.dias).split(',').map(function (d) { return d.trim(); }).filter(Boolean)
            : [];
        marcar(form, 'dias_semana', listaDias.length ? listaDias : ['0', '1', '2', '3', '4']);
        aplicarModo(form);
        actualizarEstadoSemanasRapidas(form, inicio, fin);
        return form;
    }

    function prepararNuevo(form, datos) {
        const info = datos || {};
        form.reset();
        limpiarEstadoDisponibilidad(form);
        const contenedor = typeof form.querySelector === 'function' ? form.querySelector('[data-url-crear]') : null;
        form.action = contenedor ? contenedor.dataset.urlCrear : form.action;
        if (info.instructor && campo(form, 'instructor_id')) campo(form, 'instructor_id').value = info.instructor;
        if (info.ficha && campo(form, 'ficha_id')) campo(form, 'ficha_id').value = info.ficha;
        if (campo(form, 'ambiente_id')) campo(form, 'ambiente_id').value = info.ambienteId || '';
        if (campo(form, 'motivo_ambiente_compartido')) campo(form, 'motivo_ambiente_compartido').value = '';
        if (info.jornada) marcar(form, 'jornada', [info.jornada]);
        if (campo(form, 'horas_sesion')) campo(form, 'horas_sesion').value = '';

        const tieneRango = Boolean(info.inicio && info.fin && info.fin !== info.inicio);
        if (tieneRango) {
            if (campo(form, 'fecha_inicio')) campo(form, 'fecha_inicio').value = info.inicio;
            if (campo(form, 'fecha_fin')) campo(form, 'fecha_fin').value = info.fin;
            marcar(form, 'modo', ['semanas']);
            if (info.dias) marcar(form, 'dias_semana', String(info.dias).split(',').filter(Boolean));
            actualizarEstadoSemanasRapidas(form, info.inicio, info.fin);
        } else if (info.inicio) {
            if (campo(form, 'fecha_inicio')) campo(form, 'fecha_inicio').value = info.inicio;
            if (campo(form, 'fecha_fin')) campo(form, 'fecha_fin').value = info.inicio;
            marcar(form, 'modo', [info.modo || 'dia']);
        } else {
            marcar(form, 'modo', [info.modo || 'semanas']);
        }
        mostrarQuitar(form, null);
        prepararCamposTramo(form, {});
        aplicarModo(form);
        actualizarPlaceholderHoras(form);
        return form;
    }

    function prepararEdicion(form, datos) {
        const info = datos || {};
        form.reset();
        limpiarEstadoDisponibilidad(form);
        form.action = info.url;
        if (campo(form, 'instructor_id')) campo(form, 'instructor_id').value = info.instructor || '';
        if (campo(form, 'ficha_id')) campo(form, 'ficha_id').value = info.ficha || '';
        if (campo(form, 'ambiente_id')) campo(form, 'ambiente_id').value = info.ambienteId || '';
        if (campo(form, 'motivo_ambiente_compartido')) campo(form, 'motivo_ambiente_compartido').value = info.motivoAmbienteCompartido || '';
        if (campo(form, 'competencia')) campo(form, 'competencia').value = info.competencia || '';
        if (campo(form, 'fecha_inicio')) campo(form, 'fecha_inicio').value = info.inicio || '';
        if (campo(form, 'fecha_fin')) campo(form, 'fecha_fin').value = info.fin || '';
        if (campo(form, 'observacion')) campo(form, 'observacion').value = info.observacion || '';
        if (campo(form, 'horas_sesion')) campo(form, 'horas_sesion').value = info.horasSesion || '';
        const esApoyo = info.apoyoTransversal === '1' || info.apoyoTransversal === 'true';
        const esTraslape = info.permitirTraslape === '1' || info.permitirTraslape === 'true';
        const esCompartido = info.permitirCompartirAmbiente === '1' || info.permitirCompartirAmbiente === 'true';
        const disp = obtenerModulo(raiz, 'ProgramacionDisponibilidad', './programacion_disponibilidad.js');
        if (disp) {
            disp.actualizarBloqueApoyoTransversal(form, esApoyo, esApoyo);
            if (disp.actualizarBloqueTraslapeFicha) disp.actualizarBloqueTraslapeFicha(form, esTraslape, esTraslape);
            if (disp.actualizarBloqueCompartirAmbiente) disp.actualizarBloqueCompartirAmbiente(form, esCompartido, esCompartido);
        }
        marcar(form, 'modo', [info.inicio === info.fin ? 'dia' : 'semanas']);
        marcar(form, 'dias_semana', diasDesdeMascara(info.dias));
        marcar(form, 'jornada', [info.jornada]);
        mostrarQuitar(form, info.urlEliminar);
        prepararCamposTramo(form, info);
        aplicarModo(form);
        actualizarPlaceholderHoras(form);
        return form;
    }

    function llenarCompetencias(datalist, competencias) {
        datalist.innerHTML = '';
        (competencias || []).forEach(function (competencia) {
            const datos = typeof competencia === 'string' ? { nombre: competencia } : competencia;
            const opcion = datalist.ownerDocument.createElement('option');
            opcion.value = datos.nombre;
            if (datos.transversal) opcion.label = 'Transversal: se puede programar a otros equipos';
            datalist.appendChild(opcion);
        });
        return datalist;
    }

    function cargarCompetencias(form, buscar) {
        const datalist = form.ownerDocument.getElementById('prg-competencias');
        const contenedor = typeof form.querySelector === 'function' ? form.querySelector('[data-url-competencias]') : null;
        const ficha = campo(form, 'ficha_id').value;
        if (!datalist || !contenedor || !ficha) {
            if (datalist) llenarCompetencias(datalist, []);
            return Promise.resolve([]);
        }
        const url = contenedor.dataset.urlCompetencias.replace(/\/0\/competencias$/, '/' + encodeURIComponent(ficha) + '/competencias');
        return buscar(url, { headers: { Accept: 'application/json' }, credentials: 'same-origin' })
            .then(function (respuesta) { return respuesta.ok ? respuesta.json() : []; })
            .catch(function () { return []; })
            .then(function (lista) {
                llenarCompetencias(datalist, lista);
                return lista;
            });
    }

    function aplicarRangoVisual(doc, seleccion, seleccionApi) {
        if (!doc || typeof doc.querySelectorAll !== 'function' || !seleccionApi) return;
        doc.querySelectorAll('[data-prg-seleccion-celda]').forEach(function (celda) {
            const activa = seleccionApi.celdaEnRangoSeleccionado(
                celda.dataset && celda.dataset.instructor,
                celda.dataset && celda.dataset.fecha,
                seleccion
            );
            if (celda.classList && typeof celda.classList.toggle === 'function') celda.classList.toggle('prg-celda--seleccionada', activa);
        });
    }

    function registrarSeleccionVisual(doc, seleccionApi, abrirConDatos) {
        if (!seleccionApi || typeof doc.querySelectorAll !== 'function') return;
        let arrastrando = false;
        let ancla = null;

        doc.addEventListener('mousedown', function (ev) {
            if (ev.button !== undefined && ev.button !== 0) return;
            const obj = ev.target && ev.target.closest ? ev.target : null;
            if (!obj || obj.closest('[data-prg-editar], [data-prg-programar], button, a')) return;
            const celda = obj.closest('[data-prg-seleccion-celda]');
            if (!celda || !celda.dataset) return;
            arrastrando = true;
            ancla = { instructor: celda.dataset.instructor, fecha: celda.dataset.fecha };
            aplicarRangoVisual(doc, seleccionApi.normalizarSeleccionCeldas(ancla, ancla), seleccionApi);
        });

        doc.addEventListener('mouseover', function (ev) {
            if (!arrastrando || !ancla) return;
            const obj = ev.target && ev.target.closest ? ev.target : null;
            const celda = obj ? obj.closest('[data-prg-seleccion-celda]') : null;
            if (!celda || !celda.dataset) return;
            aplicarRangoVisual(doc, seleccionApi.normalizarSeleccionCeldas(ancla, { instructor: celda.dataset.instructor, fecha: celda.dataset.fecha }), seleccionApi);
        });

        doc.addEventListener('mouseup', function (ev) {
            if (!arrastrando || !ancla) return;
            arrastrando = false;
            const obj = ev.target && ev.target.closest ? ev.target : null;
            const celda = obj ? obj.closest('[data-prg-seleccion-celda]') : null;
            const destino = celda && celda.dataset ? { instructor: celda.dataset.instructor, fecha: celda.dataset.fecha } : ancla;
            const sel = seleccionApi.normalizarSeleccionCeldas(ancla, destino);
            ancla = null;
            aplicarRangoVisual(doc, null, seleccionApi);
            if (!sel) return;
            abrirConDatos({
                instructor: sel.instructor,
                inicio: sel.inicio,
                fin: sel.fin,
                dias: seleccionApi.diasSeleccionadosEnRango(sel.inicio, sel.fin).join(','),
            });
        });
    }

    function initProgramacion(doc, win) {
        const form = doc.getElementById('form-asignacion');
        if (!form) return null;
        // modal-system.js se carga después de este archivo: se busca al momento de abrir.
        const abrir = function (id) { if (win.abrirModal) win.abrirModal(id); };
        const buscar = win.fetch ? win.fetch.bind(win) : function () { return Promise.reject(new Error('sin fetch')); };
        const seleccionApi = obtenerModulo(win, 'ProgramacionSeleccion', './programacion_seleccion.js');
        const dispApi = obtenerModulo(win, 'ProgramacionDisponibilidad', './programacion_disponibilidad.js');
        const estado = { ultimoPayload: null, controlador: { actual: null } };

        function refrescarDisponibilidad() {
            if (!dispApi) return Promise.resolve(null);
            return dispApi.cargarDisponibilidad(form, buscar, win, estado.controlador).then(function (p) {
                estado.ultimoPayload = p;
                return p;
            });
        }

        function abrirNuevoCon(datos) {
            prepararNuevo(form, datos);
            cargarCompetencias(form, buscar);
            refrescarDisponibilidad();
            abrir('modal-asignacion');
        }

        doc.addEventListener('click', function (evento) {
            const obj = evento.target && evento.target.closest ? evento.target : null;
            if (!obj) return;
            const chipSemana = obj.closest('[data-prg-semana]');
            const liberarBtn = obj.closest('[data-prg-liberar]');
            const reemplazarBtn = obj.closest('[data-prg-reemplazar]');
            const editar = obj.closest('[data-prg-editar]');
            const programar = obj.closest('[data-prg-programar]');

            if (chipSemana) { seleccionarSemana(form, chipSemana.dataset); refrescarDisponibilidad(); return; }
            if (liberarBtn && dispApi) { dispApi.ejecutarAccionTramo(form, 'liberar', buscar, win); return; }
            if (reemplazarBtn && dispApi) { dispApi.ejecutarAccionTramo(form, 'reemplazar', buscar, win); return; }
            if (editar) {
                prepararEdicion(form, editar.dataset);
                cargarCompetencias(form, buscar);
                refrescarDisponibilidad();
                abrir('modal-asignacion');
            } else if (programar) {
                abrirNuevoCon(programar.dataset);
            }
        });

        registrarSeleccionVisual(doc, seleccionApi, abrirNuevoCon);

        opciones(form, 'modo').forEach(function (op) {
            op.addEventListener('change', function () { aplicarModo(form); refrescarDisponibilidad(); });
        });
        if (campo(form, 'ficha_id')) {
            campo(form, 'ficha_id').addEventListener('change', function () { cargarCompetencias(form, buscar); refrescarDisponibilidad(); });
        }
        const filtroFicha = doc.getElementById('prg-ficha-filtro');
        if (filtroFicha) {
            filtroFicha.addEventListener('input', function () { filtrarSelectFichas(form, filtroFicha.value); });
        }
        const campoMotivo = campo(form, 'motivo');
        const eliminarMotivo = doc.getElementById('prg-eliminar-motivo');
        if (campoMotivo && eliminarMotivo) {
            campoMotivo.addEventListener('input', function () { eliminarMotivo.value = campoMotivo.value; });
        }
        if (campo(form, 'instructor_id')) {
            campo(form, 'instructor_id').addEventListener('change', function () {
                if (estado.ultimoPayload && dispApi) dispApi.aplicarDisponibilidad(form, estado.ultimoPayload, win);
                else refrescarDisponibilidad();
            });
        }
        ['fecha_inicio', 'fecha_fin', 'competencia', 'es_apoyo_transversal', 'permitir_traslape_ficha', 'ambiente_id', 'permitir_compartir_ambiente'].forEach(function (nombre) {
            const el = campo(form, nombre);
            if (!el) return;
            el.addEventListener('change', function () {
                const ini = campo(form, 'fecha_inicio') ? campo(form, 'fecha_inicio').value : '';
                const fin = campo(form, 'fecha_fin') ? campo(form, 'fecha_fin').value : '';
                actualizarEstadoSemanasRapidas(form, ini, fin);
                refrescarDisponibilidad();
            });
        });
        opciones(form, 'dias_semana').forEach(function (op) { op.addEventListener('change', refrescarDisponibilidad); });
        opciones(form, 'jornada').forEach(function (op) {
            op.addEventListener('change', function () { actualizarPlaceholderHoras(form); refrescarDisponibilidad(); });
        });
        const campoHoras = campo(form, 'horas_sesion');
        if (campoHoras) {
            campoHoras.addEventListener('change', refrescarDisponibilidad);
            campoHoras.addEventListener('input', refrescarDisponibilidad);
        }

        form.addEventListener('submit', function (evento) {
            if (estado.ultimoPayload && dispApi) {
                const evalDisp = dispApi.aplicarDisponibilidad(form, estado.ultimoPayload, win);
                if (evalDisp && evalDisp.bloquearGuardar) {
                    if (typeof evento.preventDefault === 'function') evento.preventDefault();
                    return;
                }
            }
            if (win.fetch && dispApi) {
                if (typeof evento.preventDefault === 'function') evento.preventDefault();
                dispApi.enviarFormularioResiliente(form, buscar, win);
            }
        });

        form.addEventListener('reset', function () {
            if (typeof win.requestAnimationFrame === 'function') {
                win.requestAnimationFrame(function () {
                    aplicarModo(form);
                    estado.ultimoPayload = null;
                    limpiarEstadoDisponibilidad(form);
                    actualizarPlaceholderHoras(form);
                });
            }
        });

        aplicarModo(form);
        actualizarPlaceholderHoras(form);
        return form;
    }

    function arrancar(ventana) {
        const doc = ventana.document;
        if (doc.readyState === 'loading') {
            doc.addEventListener('DOMContentLoaded', initProgramacion.bind(null, doc, ventana));
            return false;
        }
        initProgramacion(doc, ventana);
        return true;
    }

    const dispMod = obtenerModulo(raiz, 'ProgramacionDisponibilidad', './programacion_disponibilidad.js');
    const api = {
        diasDesdeMascara, aplicarModo, actualizarPlaceholderHoras, prepararNuevo, prepararEdicion, llenarCompetencias, cargarCompetencias,
        seleccionarSemana, filtrarSelectFichas, aplicarRangoVisual,
        cargarDisponibilidad: dispMod ? dispMod.cargarDisponibilidad : function () { return Promise.resolve(null); },
        aplicarDisponibilidad: dispMod ? dispMod.aplicarDisponibilidad : function () { return null; },
        enviarFormularioResiliente: dispMod ? dispMod.enviarFormularioResiliente : function () { return Promise.resolve({ ok: false }); },
        ejecutarAccionTramo: dispMod ? dispMod.ejecutarAccionTramo : function () { return Promise.resolve({ ok: false }); },
        initProgramacion, arrancar,
    };
    if (typeof module !== 'undefined' && module.exports) module.exports = api;
    else { raiz.Programacion = api; arrancar(raiz); }
}(typeof window !== 'undefined' ? window : globalThis));
