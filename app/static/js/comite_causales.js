/* Selección de causales de comité: casilla, escenarios, redacción en vivo y resumen.
   Las funciones puras replican las del servidor (causales_escenarios y causales_comite)
   y se prueban contra los mismos casos. */
(function (raiz) {
    'use strict';

    const MESES = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto',
        'septiembre', 'octubre', 'noviembre', 'diciembre'];
    const ORDEN = ['leve', 'grave', 'gravisima'];
    const TIPOS = { desercion: 'Deserción', academica: 'Académica', disciplinaria: 'Disciplinaria',
        academica_disciplinaria: 'Académica y disciplinaria' };
    const CALIFICACIONES = { leve: 'Leve', grave: 'Grave', gravisima: 'Gravísima' };

    function fechaLarga(texto) {
        const partes = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(texto || '').trim());
        if (!partes) return '';
        const mes = Number(partes[2]);
        if (mes < 1 || mes > 12) return '';
        return `${Number(partes[3])} de ${MESES[mes - 1]} de ${partes[1]}`;
    }

    function limpiar(texto) {
        return String(texto || '').trim().replace(/\.+$/, '');
    }

    function redactarEscenario(datos) {
        const conducta = datos.conducta
            || `incurrió en la situación descrita: ${String(datos.titulo || '').toLowerCase()}`;
        const fecha = fechaLarga(datos.fecha);
        const lugar = String(datos.lugar || '').trim();
        let inicio = fecha ? `El ${fecha}` : '';
        if (lugar) inicio = inicio ? `${inicio}, en ${lugar}` : `En ${lugar}`;
        let texto = inicio ? `${inicio}, el aprendiz ${conducta}.` : `El aprendiz ${conducta}.`;
        const detalle = limpiar(datos.detalle);
        if (detalle) texto += ` ${detalle[0].toUpperCase()}${detalle.slice(1)}.`;
        const testigos = limpiar(datos.testigos);
        if (testigos) texto += ` Lo presenciaron: ${testigos}.`;
        return texto;
    }

    function tipoFaltaCombinado(tipos) {
        const conjunto = new Set(tipos);
        if (!conjunto.size) return 'academica';
        const disciplinaria = conjunto.has('disciplinaria');
        if (disciplinaria && conjunto.size > 1) return 'academica_disciplinaria';
        if (disciplinaria) return 'disciplinaria';
        return conjunto.has('desercion') ? 'desercion' : 'academica';
    }

    function calificacionMaxima(lista) {
        let nivel = 0;
        lista.forEach((valor) => { nivel = Math.max(nivel, Math.max(0, ORDEN.indexOf(valor))); });
        return ORDEN[nivel];
    }

    function coincideBusqueda(texto, consulta) {
        const normal = (valor) => String(valor || '').toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '');
        const palabras = normal(consulta).split(/\s+/).filter(Boolean);
        const fuente = normal(texto);
        return palabras.every((palabra) => fuente.includes(palabra));
    }

    function calificacionTarjeta(tarjeta) {
        const valores = [tarjeta.dataset.calificacion];
        tarjeta.querySelectorAll('[data-escenario]:checked').forEach((e) => {
            if (e.dataset.calificacion) valores.push(e.dataset.calificacion);
        });
        return calificacionMaxima(valores);
    }

    function textoTarjeta(tarjeta) {
        const valor = (nombre) => {
            const campo = tarjeta.querySelector(`[data-hecho="${nombre}"]`);
            return campo ? campo.value : '';
        };
        const escenarios = Array.from(tarjeta.querySelectorAll('[data-escenario]:checked'));
        if (!escenarios.length) return '';
        const datos = { fecha: valor('fecha'), lugar: valor('lugar'), testigos: valor('testigos') };
        return escenarios.map((e, i) => redactarEscenario(
            i === 0 ? { ...datos, conducta: e.dataset.conducta } : { conducta: e.dataset.conducta })).join(' ');
    }

    function iniciarCausales(documento) {
        const tarjetas = Array.from(documento.querySelectorAll('[data-causal]'));
        if (!tarjetas.length) return;
        const resumen = documento.querySelector('[data-resumen-causales]');
        const selectores = Array.from(documento.querySelectorAll('[data-sincronizar]'));
        selectores.forEach((s) => s.addEventListener('change', () => { s.dataset.editado = 'true'; }, { once: true }));

        const actualizarResumen = () => {
            const marcadas = tarjetas.filter((t) => t.querySelector('[data-causal-casilla]').checked);
            const tipo = tipoFaltaCombinado(marcadas.map((t) => t.dataset.tipo));
            const calificacion = calificacionMaxima(marcadas.map(calificacionTarjeta));
            if (resumen) {
                resumen.querySelector('[data-resumen-total]').textContent = String(marcadas.length);
                const lista = resumen.querySelector('[data-resumen-lista]');
                lista.replaceChildren(...marcadas.map((t) => {
                    const item = documento.createElement('li');
                    item.textContent = t.dataset.titulo;
                    return item;
                }));
                resumen.querySelector('[data-resumen-tipo]').textContent = marcadas.length ? TIPOS[tipo] : '—';
                resumen.querySelector('[data-resumen-calificacion]').textContent = marcadas.length ? CALIFICACIONES[calificacion] : '—';
                resumen.querySelector('[data-resumen-aviso]').hidden = !marcadas.some((t) => t.dataset.madurez === 'incompleto');
            }
            if (!marcadas.length) return;
            selectores.forEach((s) => {
                if (s.dataset.editado === 'true') return;
                s.value = s.dataset.sincronizar === 'tipo' ? tipo : calificacion;
            });
        };

        tarjetas.forEach((tarjeta) => {
            const casilla = tarjeta.querySelector('[data-causal-casilla]');
            const cuerpo = tarjeta.querySelector('[data-causal-cuerpo]');
            const texto = tarjeta.querySelector('[data-causal-texto]');
            if (texto && texto.value.trim()) texto.dataset.editado = 'true';
            if (texto) texto.addEventListener('input', () => { texto.dataset.editado = texto.value.trim() ? 'true' : ''; });
            const redactar = () => {
                if (!texto || texto.dataset.editado === 'true') return;
                texto.value = textoTarjeta(tarjeta);
            };
            casilla.addEventListener('change', () => {
                cuerpo.hidden = !casilla.checked;
                casilla.setAttribute('aria-expanded', String(casilla.checked));
                if (casilla.checked) {
                    redactar();
                    const primero = cuerpo.querySelector('[data-escenario], textarea');
                    if (primero) primero.focus();
                }
                actualizarResumen();
            });
            tarjeta.querySelectorAll('[data-escenario], [data-hecho]').forEach((campo) => {
                campo.addEventListener(campo.matches('[data-escenario]') ? 'change' : 'input', () => {
                    redactar();
                    actualizarResumen();
                });
            });
        });

        const marcar = (condicion) => tarjetas.forEach((t) => {
            const casilla = t.querySelector('[data-causal-casilla]');
            const deseado = condicion(t);
            if (casilla.checked !== deseado) {
                casilla.checked = deseado;
                casilla.dispatchEvent(new Event('change'));
            }
        });
        const recomendadas = documento.querySelector('[data-marcar-recomendadas]');
        if (recomendadas) recomendadas.addEventListener('click', () => marcar((t) => t.dataset.recomendada === 'true' || t.querySelector('[data-causal-casilla]').checked));
        const limpiarBoton = documento.querySelector('[data-limpiar-causales]');
        if (limpiarBoton) limpiarBoton.addEventListener('click', () => marcar(() => false));

        const buscar = documento.querySelector('[data-buscar-causal]');
        if (buscar) {
            buscar.addEventListener('input', () => {
                documento.querySelectorAll('.comite-otras [data-causal]').forEach((t) => {
                    t.hidden = !coincideBusqueda(t.textContent, buscar.value);
                });
            });
        }
        actualizarResumen();
    }

    const api = { fechaLarga, redactarEscenario, tipoFaltaCombinado, calificacionMaxima, coincideBusqueda, iniciarCausales };
    if (typeof module !== 'undefined' && module.exports) {
        module.exports = api;
    } else if (raiz.document) {
        if (raiz.document.readyState === 'loading') {
            raiz.document.addEventListener('DOMContentLoaded', () => iniciarCausales(raiz.document));
        } else {
            iniciarCausales(raiz.document);
        }
    }
})(typeof window !== 'undefined' ? window : globalThis);
