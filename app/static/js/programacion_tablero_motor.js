/**
 * Lógica pura del tablero unificado de programación: pistas Gantt, rangos por columna,
 * redimensión, duplicación semanal, filtros de bandeja y semáforo en vivo al arrastrar.
 */
(function (raiz) {
    'use strict';

    function normalizarTexto(valor) {
        return String(valor || '').trim().toLowerCase();
    }

    function expandirFechasRango(inicioIso, finIso, diasLista) {
        if (!inicioIso || !finIso || finIso < inicioIso) return [];
        const permitidos = Array.isArray(diasLista) && diasLista.length
            ? new Set(diasLista.map(Number))
            : new Set([0, 1, 2, 3, 4]);
        const partesIni = inicioIso.split('-').map(Number);
        const partesFin = finIso.split('-').map(Number);
        const cursor = new Date(Date.UTC(partesIni[0], partesIni[1] - 1, partesIni[2]));
        const fin = new Date(Date.UTC(partesFin[0], partesFin[1] - 1, partesFin[2]));
        const fechas = [];
        while (cursor <= fin) {
            const jsDia = cursor.getUTCDay();
            if (jsDia !== 0 && permitidos.has(jsDia - 1)) {
                const m = String(cursor.getUTCMonth() + 1).padStart(2, '0');
                const d = String(cursor.getUTCDate()).padStart(2, '0');
                fechas.push(cursor.getUTCFullYear() + '-' + m + '-' + d);
            }
            cursor.setUTCDate(cursor.getUTCDate() + 1);
        }
        return fechas;
    }

    function mascaraDesdeLista(diasLista) {
        let mask = 0;
        (diasLista || []).forEach(function (bit) {
            const n = Number(bit);
            if (n >= 0 && n <= 5) mask |= (1 << n);
        });
        return mask;
    }

    function diasDeColumnas(columnas, colInicio, colFin, esSemana) {
        const a = Math.max(0, Math.min(colInicio, colFin));
        const b = Math.min(columnas.length - 1, Math.max(colInicio, colFin));
        const diasSet = new Set();
        const fechasHabiles = [];
        for (let i = a; i <= b; i += 1) {
            const col = columnas[i];
            if (!col) continue;
            if (esSemana) {
                if (col.laborable && col.dia_bit >= 0 && col.dia_bit <= 5) diasSet.add(col.dia_bit);
                if (!col.festivo && col.fecha_iso) fechasHabiles.push(col.fecha_iso);
            } else {
                (col.dias || []).forEach(function (d) {
                    if (!d.festivo && d.fecha_iso) {
                        fechasHabiles.push(d.fecha_iso);
                        if (d.laborable) {
                            const p = d.fecha_iso.split('-').map(Number);
                            const wd = new Date(Date.UTC(p[0], p[1] - 1, p[2])).getUTCDay();
                            if (wd !== 0) diasSet.add(wd - 1);
                        }
                    }
                });
            }
        }
        const dias = diasSet.size ? Array.from(diasSet).sort() : [0, 1, 2, 3, 4];
        return {
            colInicio: a,
            colFin: b,
            inicio: columnas[a].inicio_iso,
            fin: columnas[b].fin_iso,
            diasLista: esSemana ? Array.from(new Set(columnas.slice(a, b + 1).filter(function (c) { return !c.festivo; }).map(function (c) { return c.dia_bit; }))).sort() : dias,
            fechasHabiles: fechasHabiles,
        };
    }

    /** Asigna pistas verticales sin superposición dentro de un mismo carril M/T/N. */
    function calcularPistasCarril(asignaciones) {
        const ordenadas = (asignaciones || []).slice().sort(function (a, b) {
            return (a.col_inicio - b.col_inicio) || (b.col_span - a.col_span) || (a.id - b.id);
        });
        const finesPista = [];
        const resultado = [];
        ordenadas.forEach(function (asig) {
            let pista = finesPista.findIndex(function (fin) { return fin < asig.col_inicio; });
            if (pista === -1) {
                pista = finesPista.length;
                finesPista.push(asig.col_fin);
            } else {
                finesPista[pista] = asig.col_fin;
            }
            resultado.push(Object.assign({}, asig, { pista: pista }));
        });
        return { items: resultado, totalPistas: Math.max(1, finesPista.length) };
    }

    /** Calcula inicio, fin y días al pintar entre dos columnas del mismo carril. */
    function calcularRangoDesdeColumnas(columnas, colInicio, colFin, esSemana) {
        if (!Array.isArray(columnas) || !columnas.length) return null;
        const info = diasDeColumnas(columnas, colInicio, colFin, esSemana);
        const listaFinal = info.diasLista.length ? info.diasLista : [0, 1, 2, 3, 4];
        return {
            fecha_inicio: info.inicio,
            fecha_fin: info.fin,
            dias_semana: listaFinal,
            mascara: mascaraDesdeLista(listaFinal),
            fechas_habiles: info.fechasHabiles,
        };
    }

    /** Calcula el nuevo rango al estirar el borde izquierdo o derecho de una barra. */
    function calcularRangoRedimension(asignacion, borde, nuevaCol, columnas, esSemana) {
        if (!asignacion || !Array.isArray(columnas) || !columnas.length) return null;
        const idx = Math.max(0, Math.min(columnas.length - 1, Number(nuevaCol)));
        if (borde === 'izq') {
            const finCol = Math.max(idx, Number(asignacion.col_fin));
            return {
                fecha_inicio: columnas[idx].inicio_iso,
                fecha_fin: finCol === Number(asignacion.col_fin) && !esSemana && asignacion.fecha_fin > columnas[finCol].fin_iso
                    ? asignacion.fecha_fin
                    : columnas[finCol].fin_iso,
            };
        }
        const iniCol = Math.min(idx, Number(asignacion.col_inicio));
        return {
            fecha_inicio: iniCol === Number(asignacion.col_inicio) && !esSemana && asignacion.fecha_inicio < columnas[iniCol].inicio_iso
                ? asignacion.fecha_inicio
                : columnas[iniCol].inicio_iso,
            fecha_fin: columnas[idx].fin_iso,
        };
    }

    /** Calcula el rango de la semana siguiente para duplicación rápida. */
    function calcularSemanaSiguiente(asignacion, semanas) {
        if (!asignacion) return null;
        if (Array.isArray(semanas) && semanas.length) {
            const idxFin = semanas.findIndex(function (s) { return s.fin_iso >= asignacion.fecha_fin && s.inicio_iso <= asignacion.fecha_fin; });
            if (idxFin >= 0 && idxFin + 1 < semanas.length) {
                return { fecha_inicio: semanas[idxFin + 1].inicio_iso, fecha_fin: semanas[idxFin + 1].fin_iso };
            }
        }
        const pIni = asignacion.fecha_inicio.split('-').map(Number);
        const pFin = asignacion.fecha_fin.split('-').map(Number);
        const ini = new Date(Date.UTC(pIni[0], pIni[1] - 1, pIni[2] + 7));
        const fin = new Date(Date.UTC(pFin[0], pFin[1] - 1, pFin[2] + 7));
        const fmt = function (dt) {
            return dt.getUTCFullYear() + '-' + String(dt.getUTCMonth() + 1).padStart(2, '0') + '-' + String(dt.getUTCDate()).padStart(2, '0');
        };
        return { fecha_inicio: fmt(ini), fecha_fin: fmt(fin) };
    }

    function obtenerEquipoInstructor(tablero, instructorId) {
        const lista = (tablero && tablero.instructores_selector) || [];
        const encontrado = lista.find(function (i) { return String(i.id) === String(instructorId); });
        return encontrado ? encontrado.equipo_id : null;
    }

    function obtenerFicha(tablero, fichaId) {
        const lista = (tablero && tablero.fichas_bandeja) || [];
        return lista.find(function (f) { return String(f.id) === String(fichaId); }) || null;
    }

    /** Evalúa semáforo en vivo (verde/ámbar/rojo) y acción sugerida para un drop o pintado. */
    function evaluarDestinoDrop(tablero, origen, destino) {
        const fechas = destino && Array.isArray(destino.fechas_habiles) && destino.fechas_habiles.length
            ? destino.fechas_habiles
            : expandirFechasRango(destino.fecha_inicio, destino.fecha_fin, destino.dias_semana);
        if (!fechas.length) {
            return { estado: 'rojo', accionSugerida: 'bloquear', mensaje: 'Este periodo no tiene días hábiles disponibles.' };
        }
        const excluirId = origen && origen.tipo === 'barra' && !origen.duplicar ? Number(origen.id) : null;
        const asigs = (tablero && tablero.asignaciones) || [];
        const instId = Number(destino.instructor_id);
        const fichaId = Number(destino.ficha_id);
        const jornada = destino.jornada;

        if (destino.barraObjetivoId && origen && origen.tipo === 'barra' && !origen.duplicar) {
            const otra = asigs.find(function (a) { return a.id === Number(destino.barraObjetivoId); });
            if (otra && otra.id !== Number(origen.id) && otra.instructor_id !== Number(origen.instructor_id)) {
                return {
                    estado: 'ambar',
                    accionSugerida: 'intercambiar',
                    intercambioConId: otra.id,
                    mensaje: 'Esta celda ya está ocupada por ' + otra.instructor_nombre + '. ¿Deseas intercambiar instructores?',
                };
            }
        }

        const fechasSet = new Set(fechas);
        const choquesInst = [];
        const ocupadasInst = new Set();
        const choquesFicha = [];
        const ocupadasFicha = new Set();
        asigs.forEach(function (a) {
            if (excluirId && a.id === excluirId) return;
            if (a.jornada !== jornada) return;
            const activas = (a.fechas_activas || []).filter(function (f) { return fechasSet.has(f); });
            if (!activas.length) return;
            if (a.instructor_id === instId) {
                choquesInst.push(a);
                activas.forEach(function (f) { ocupadasInst.add(f); });
            } else if (fichaId && a.ficha_id === fichaId) {
                choquesFicha.push(a);
                activas.forEach(function (f) { ocupadasFicha.add(f); });
            }
        });

        const ficha = obtenerFicha(tablero, fichaId);
        const instEquipo = obtenerEquipoInstructor(tablero, instId);
        const hayCruceEquipo = Boolean(ficha && ficha.equipo_id && instEquipo !== ficha.equipo_id);
        const compTexto = String(destino.competencia || '').trim();
        const esTransversal = Boolean(destino.es_transversal || destino.es_apoyo_transversal);

        if (hayCruceEquipo && compTexto && !esTransversal) {
            return {
                estado: 'rojo',
                accionSugerida: 'bloquear',
                mensaje: 'Entre equipos ejecutores solo se programan competencias transversales o inglés.',
            };
        }
        if (choquesInst.length) {
            const diasLibres = fechas.filter(function (f) { return !ocupadasInst.has(f); });
            if (!diasLibres.length) {
                return {
                    estado: 'rojo',
                    accionSugerida: 'bloquear',
                    mensaje: 'El instructor ya está ocupado en toda esta jornada (' + choquesInst[0].ficha_codigo + ').',
                };
            }
            return {
                estado: 'ambar',
                accionSugerida: 'solo_libres',
                diasLibres: diasLibres,
                mensaje: 'Choque parcial: hay ' + diasLibres.length + ' día(s) libre(s) y ' + ocupadasInst.size + ' ocupado(s).',
            };
        }
        if (hayCruceEquipo && !compTexto && !destino.es_apoyo_transversal) {
            return {
                estado: 'ambar',
                accionSugerida: 'confirmar_transversal',
                mensaje: 'Este instructor pertenece a otro equipo. Confirma si es un apoyo transversal.',
            };
        }
        if (choquesFicha.length && !destino.permitir_traslape_ficha) {
            return {
                estado: 'rojo',
                accionSugerida: 'permitir_traslape',
                permitirCoDocencia: true,
                mensaje: 'La ficha ya tiene a ' + choquesFicha[0].instructor_nombre + ' en esta jornada (' + ocupadasFicha.size + ' día(s)). ¿Permitir traslape / co-docencia?',
            };
        }
        return { estado: 'verde', accionSugerida: 'guardar', mensaje: 'Disponible para programar.' };
    }

    function filtrarFichasBandeja(fichas, termino, soloDescubiertas) {
        const q = normalizarTexto(termino);
        return (fichas || []).filter(function (f) {
            if (soloDescubiertas && !(f.cantidad_descubiertas > 0)) return false;
            if (!q) return true;
            const hay = [f.codigo, f.nombre_programa, f.equipo_nombre].map(normalizarTexto).join(' ');
            return hay.indexOf(q) !== -1;
        });
    }

    function filtrarCompetenciasBandeja(competencias, termino) {
        const q = normalizarTexto(termino);
        if (!q) return (competencias || []).slice();
        return (competencias || []).filter(function (c) {
            return normalizarTexto(c.nombre).indexOf(q) !== -1 || normalizarTexto(c.tipo).indexOf(q) !== -1;
        });
    }

    function construirUrlExportar(baseUrl, tablero) {
        const per = (tablero && tablero.periodo) || {};
        const fil = (tablero && tablero.filtros) || {};
        const params = new URLSearchParams();
        if (per.vista) params.set('vista', per.vista);
        if (per.fecha) params.set('fecha', per.fecha);
        if (fil.equipo) params.set('equipo', String(fil.equipo));
        if (fil.programa) params.set('programa', fil.programa);
        if (fil.jornada) params.set('jornada', fil.jornada);
        const qs = params.toString();
        return qs ? (baseUrl + '?' + qs) : baseUrl;
    }

    const api = {
        calcularPistasCarril,
        calcularRangoDesdeColumnas,
        calcularRangoRedimension,
        calcularSemanaSiguiente,
        evaluarDestinoDrop,
        filtrarFichasBandeja,
        filtrarCompetenciasBandeja,
        construirUrlExportar,
    };

    if (typeof module !== 'undefined' && module.exports) module.exports = api;
    else raiz.ProgramacionTableroMotor = api;
}(typeof window !== 'undefined' ? window : globalThis));
