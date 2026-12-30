/**
 * Lógica pura de selección visual, semanas S1..S5 y evaluación de disponibilidad.
 * Sin efectos laterales ni temporizadores: todas las funciones son deterministas.
 */
(function (raiz) {
    'use strict';

    const ISO_RE = /^\d{4}-\d{2}-\d{2}$/;
    const ETIQUETAS_JORNADA = { manana: 'Mañana', tarde: 'Tarde', noche: 'Noche' };

    function esFechaIso(valor) {
        return typeof valor === 'string' && ISO_RE.test(valor);
    }

    function parsearIsoUtc(iso) {
        if (!esFechaIso(iso)) return null;
        const p = iso.split('-').map(Number);
        const f = new Date(Date.UTC(p[0], p[1] - 1, p[2]));
        return (f.getUTCFullYear() === p[0] && f.getUTCMonth() === p[1] - 1 && f.getUTCDate() === p[2]) ? f : null;
    }

    function formatearIsoUtc(fecha) {
        const m = String(fecha.getUTCMonth() + 1).padStart(2, '0');
        const d = String(fecha.getUTCDate()).padStart(2, '0');
        return fecha.getUTCFullYear() + '-' + m + '-' + d;
    }

    /** Ordena dos fechas ISO cronológicamente; si solo viene una, completa ambas. */
    function normalizarRangoFechas(inicioIso, finIso) {
        const a = parsearIsoUtc(inicioIso) ? inicioIso : '';
        const b = parsearIsoUtc(finIso) ? finIso : '';
        if (!a && !b) return { inicio: '', fin: '' };
        if (a && !b) return { inicio: a, fin: a };
        if (!a && b) return { inicio: b, fin: b };
        return a <= b ? { inicio: a, fin: b } : { inicio: b, fin: a };
    }

    /** Calcula las semanas consecutivas (lunes a sábado) dentro de un mes dado. */
    function calcularSemanasMes(anio, mes) {
        const numAnio = Number(anio);
        const numMes = Number(mes);
        if (!Number.isInteger(numAnio) || !Number.isInteger(numMes) || numMes < 1 || numMes > 12) return [];
        const primero = new Date(Date.UTC(numAnio, numMes - 1, 1));
        const ultimo = new Date(Date.UTC(numAnio, numMes, 0));
        const semanas = [];
        const cursor = new Date(primero.getTime());
        let numero = 0;

        while (cursor <= ultimo) {
            if (cursor.getUTCDay() === 0) {
                cursor.setUTCDate(cursor.getUTCDate() + 1);
                continue;
            }
            numero += 1;
            const inicioSemana = new Date(cursor.getTime());
            while (cursor < ultimo && cursor.getUTCDay() !== 6) cursor.setUTCDate(cursor.getUTCDate() + 1);
            const finSemana = new Date(cursor.getTime());
            semanas.push({
                numero: numero,
                clave: 'S' + numero,
                etiqueta: 'S' + numero,
                inicio_iso: formatearIsoUtc(inicioSemana),
                fin_iso: formatearIsoUtc(finSemana),
                rango_texto: inicioSemana.getUTCDate() + ' al ' + finSemana.getUTCDate(),
            });
            cursor.setUTCDate(cursor.getUTCDate() + 1);
        }
        return semanas;
    }

    /** Normaliza la selección visual inicio -> fin entre celdas del mismo instructor. */
    function normalizarSeleccionCeldas(ancla, destino) {
        if (!ancla || !ancla.instructor || !parsearIsoUtc(ancla.fecha)) return null;
        const inst = String(ancla.instructor);
        if (!destino || !destino.fecha || !parsearIsoUtc(destino.fecha)) {
            return { instructor: inst, inicio: ancla.fecha, fin: ancla.fecha, mismoInstructor: true };
        }
        const mismoInstructor = String(destino.instructor || inst) === inst;
        if (!mismoInstructor) {
            return { instructor: inst, inicio: ancla.fecha, fin: ancla.fecha, mismoInstructor: false };
        }
        const rango = normalizarRangoFechas(ancla.fecha, destino.fecha);
        return { instructor: inst, inicio: rango.inicio, fin: rango.fin, mismoInstructor: true };
    }

    function celdaEnRangoSeleccionado(instructorId, fechaIso, seleccion) {
        if (!seleccion || !seleccion.inicio || !seleccion.fin) return false;
        if (String(instructorId || '') !== String(seleccion.instructor || '')) return false;
        if (!parsearIsoUtc(fechaIso)) return false;
        return fechaIso >= seleccion.inicio && fechaIso <= seleccion.fin;
    }

    /** Deduce los bits de día ('0'=lunes ... '5'=sábado) incluidos en el rango visual. */
    function diasSeleccionadosEnRango(inicioIso, finIso) {
        const rango = normalizarRangoFechas(inicioIso, finIso);
        const inicio = parsearIsoUtc(rango.inicio);
        const fin = parsearIsoUtc(rango.fin);
        if (!inicio || !fin) return ['0', '1', '2', '3', '4'];

        const diffDias = Math.round((fin.getTime() - inicio.getTime()) / 86400000) + 1;
        if (diffDias > 6) return ['0', '1', '2', '3', '4'];

        const bits = [];
        const visto = new Set();
        const cursor = new Date(inicio.getTime());
        while (cursor <= fin) {
            const jsDia = cursor.getUTCDay();
            if (jsDia !== 0) {
                const bit = String(jsDia - 1);
                if (!visto.has(bit)) {
                    visto.add(bit);
                    bits.push(bit);
                }
            }
            cursor.setUTCDate(cursor.getUTCDate() + 1);
        }
        return bits.length ? bits : ['0', '1', '2', '3', '4'];
    }

    function formatearJornadasLibres(jornadas) {
        if (!Array.isArray(jornadas) || !jornadas.length) return '';
        return jornadas.map(function (c) { return ETIQUETAS_JORNADA[c] || c; }).join(', ');
    }

    function construirMensajeChoque(info, choques, libreTexto) {
        let detalle = info.resumen || '';
        if (!detalle && choques.length) {
            const p = choques[0];
            const ficha = p.ficha_codigo ? 'ficha ' + p.ficha_codigo : 'otra ficha';
            const jornada = p.jornada_etiqueta || ETIQUETAS_JORNADA[p.jornada] || '';
            const extra = choques.length > 1 ? ' y ' + (choques.length - 1) + ' día(s) más' : '';
            detalle = 'Choque de horario el ' + (p.fecha_texto || p.fecha || '') + ' (' + ficha + (jornada ? ', ' + jornada : '') + ')' + extra + '.';
        }
        if (libreTexto && detalle.toLowerCase().indexOf('libre') === -1) {
            detalle += ' Jornadas disponibles en el tramo: ' + libreTexto + '.';
        }
        return detalle || 'El instructor tiene choque de horario en el tramo elegido.';
    }

    /** Convierte la proyección de horas del backend en un aviso inline no bloqueante. */
    function evaluarAlertaHoras(infoInstructor) {
        const alerta = infoInstructor && infoInstructor.alerta_horas;
        if (!alerta || typeof alerta !== 'object' || !alerta.tiene_alerta) return null;
        const nivel = alerta.es_exceso ? 'danger' : 'warning';
        const etiqueta = alerta.etiqueta || 'Alerta de horas';
        const sufijoNorma = alerta.norma_corta ? ' Norma: ' + alerta.norma_corta + '.' : '';
        return {
            nivel: nivel,
            esExceso: Boolean(alerta.es_exceso),
            etiqueta: etiqueta,
            texto: (etiqueta + ': ' + (alerta.mensaje || '') + sufijoNorma).trim(),
        };
    }

    /** Evalúa disponibilidad y reglas de cruce desde el JSON de /programacion/disponibilidad. */
    function evaluarDisponibilidadInstructor(payload, instructorId, opciones) {
        const opts = opciones || {};
        const vacio = {
            estado: 'sin_datos', bloquearGuardar: false, nivelAlerta: null, mensaje: '',
            requiereApoyoTransversal: false, requiereTraslapeFicha: false, bloqueoEquipoTecnica: false,
            cruceEquipo: false, jornadasLibres: [], info: null, alertaHoras: null,
        };
        if (!payload || typeof payload !== 'object' || !payload.instructores) return vacio;
        if (payload.valido === false) {
            return Object.assign({}, vacio, {
                estado: 'invalido',
                nivelAlerta: payload.error ? 'warning' : null,
                mensaje: payload.error || '',
            });
        }
        const info = instructorId ? payload.instructores[String(instructorId)] : null;
        if (!info) return vacio;

        const esApoyo = Boolean(opts.esApoyoTransversal);
        const permitirTraslape = Boolean(opts.permitirTraslapeFicha);
        const choques = Array.isArray(info.choques) ? info.choques : [];
        const bloqueadoPorChoque = info.estado === 'bloqueado' || choques.length > 0;
        const bloqueoEquipoTecnica = Boolean(info.bloqueo_equipo_tecnica);
        const cruceEquipo = Boolean(info.cruce_equipo);
        const requiereApoyo = Boolean(info.requiere_apoyo_transversal);
        const requiereTraslape = Boolean(info.requiere_confirmacion_traslape || (info.choque_ficha && !permitirTraslape));
        const jornadasLibres = Array.isArray(info.jornadas_libres) ? info.jornadas_libres : [];
        const base = {
            requiereApoyoTransversal: requiereApoyo, requiereTraslapeFicha: Boolean(info.choque_ficha),
            bloqueoEquipoTecnica: bloqueoEquipoTecnica, cruceEquipo: cruceEquipo,
            jornadasLibres: jornadasLibres, info: info,
            alertaHoras: evaluarAlertaHoras(info),
        };

        if (bloqueadoPorChoque) {
            return Object.assign({}, base, {
                estado: 'bloqueado', bloquearGuardar: true, nivelAlerta: 'danger',
                requiereApoyoTransversal: false, requiereTraslapeFicha: false,
                mensaje: construirMensajeChoque(info, choques, formatearJornadasLibres(jornadasLibres)),
            });
        }
        if (bloqueoEquipoTecnica) {
            return Object.assign({}, base, {
                estado: 'bloqueado', bloquearGuardar: true, nivelAlerta: 'danger',
                requiereApoyoTransversal: false, requiereTraslapeFicha: false,
                mensaje: info.resumen || 'Este instructor pertenece a otro equipo ejecutor: entre equipos solo se programan transversales.',
            });
        }
        if (requiereApoyo && !esApoyo) {
            return Object.assign({}, base, {
                estado: 'requiere_confirmacion', bloquearGuardar: true, nivelAlerta: 'warning', cruceEquipo: true,
                mensaje: info.resumen || 'El instructor es de otro equipo ejecutor. Marca «Confirmar apoyo transversal en otro equipo» o indica una competencia transversal.',
            });
        }
        if (requiereTraslape && !permitirTraslape) {
            return Object.assign({}, base, {
                estado: 'requiere_confirmacion', bloquearGuardar: true, nivelAlerta: 'warning',
                requiereTraslapeFicha: true,
                mensaje: info.mensaje_choque_ficha || 'Esta ficha ya tiene otro instructor en el mismo día y jornada. Activa «Permitir traslape / co-docencia» si es intencional.',
            });
        }
        if (info.choque_ficha && permitirTraslape) {
            return Object.assign({}, base, {
                estado: 'disponible', bloquearGuardar: false, nivelAlerta: 'info',
                requiereTraslapeFicha: true,
                mensaje: 'Traslape / co-docencia confirmado para esta ficha.',
            });
        }
        if (cruceEquipo && esApoyo) {
            return Object.assign({}, base, {
                estado: 'disponible', bloquearGuardar: false, nivelAlerta: 'info', cruceEquipo: true,
                mensaje: 'Apoyo transversal confirmado para instructor de otro equipo ejecutor.',
            });
        }
        return Object.assign({}, base, {
            estado: 'disponible', bloquearGuardar: false, nivelAlerta: null, mensaje: info.resumen || '',
        });
    }

    /** Formatea etiqueta y estado deshabilitado de una opción en el selector de instructores. */
    function etiquetaOpcionInstructor(textoBase, infoInstructor) {
        const base = String(textoBase || '').trim();
        if (!infoInstructor || typeof infoInstructor !== 'object') return { texto: base, disabled: false };
        const choques = Array.isArray(infoInstructor.choques) ? infoInstructor.choques : [];
        if (infoInstructor.estado === 'bloqueado' || choques.length > 0) {
            const ficha = choques[0] && choques[0].ficha_codigo ? 'Ficha ' + choques[0].ficha_codigo : '';
            const libres = formatearJornadasLibres(infoInstructor.jornadas_libres);
            const partes = ['Ocupado'];
            if (ficha) partes.push(ficha);
            if (libres) partes.push('Libre: ' + libres);
            return { texto: base + ' · ' + partes.join(' · '), disabled: true };
        }
        if (infoInstructor.bloqueo_equipo_tecnica) {
            return { texto: base + ' · Otro equipo (solo transversal)', disabled: true };
        }
        const alerta = evaluarAlertaHoras(infoInstructor);
        const sufijoHoras = alerta ? ' · ' + alerta.etiqueta : '';
        if (infoInstructor.requiere_apoyo_transversal) {
            return { texto: base + ' · Otro equipo (apoyo transversal)' + sufijoHoras, disabled: false };
        }
        return { texto: base + sufijoHoras, disabled: false };
    }

    function resumirDisponibilidad(payload) {
        if (!payload || !payload.instructores || typeof payload.instructores !== 'object') {
            return { disponibles: 0, bloqueados: 0, total: 0 };
        }
        let bloqueados = 0;
        let disponibles = 0;
        Object.values(payload.instructores).forEach(function (item) {
            if (!item) return;
            if (item.estado === 'bloqueado' || item.bloqueo_equipo_tecnica) bloqueados += 1;
            else disponibles += 1;
        });
        return { disponibles: disponibles, bloqueados: bloqueados, total: disponibles + bloqueados };
    }

    const api = {
        esFechaIso, normalizarRangoFechas, calcularSemanasMes, normalizarSeleccionCeldas,
        celdaEnRangoSeleccionado, diasSeleccionadosEnRango, formatearJornadasLibres,
        evaluarAlertaHoras, evaluarDisponibilidadInstructor, etiquetaOpcionInstructor, resumirDisponibilidad,
    };

    if (typeof module !== 'undefined' && module.exports) module.exports = api;
    else raiz.ProgramacionSeleccion = api;
}(typeof window !== 'undefined' ? window : globalThis));
