/* Historial del aprendiz · Tareas y evidencias: datos, filtros, orden y preferencias. */
(function (root) {
'use strict';

const ORDEN_ESTADOS = ['vencida', 'correccion', 'pendiente', 'retraso', 'entregada'];
const ETIQUETAS_ESTADO = {
    vencida: 'Vencidas',
    correccion: 'En corrección',
    pendiente: 'Pendientes',
    retraso: 'Entregadas con retraso',
    entregada: 'Entregadas a tiempo',
};
const MESES = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre'];
const CRITERIOS_GRUPO = ['estado', 'corte', 'tipo', 'mes', 'ninguno'];
const CRITERIOS_ORDEN = ['limite-asc', 'limite-desc', 'titulo', 'nota-desc', 'nota-asc'];
const VISTAS = ['tarjetas', 'lista'];
const CLAVE_PREFERENCIAS = 'historial.tareas.prefs';
const ULTIMO = '\uffff';

function datosTarjeta(dataset) {
    return {
        estado: dataset.taskEstado || '',
        grupal: dataset.taskGrupal === 'true',
        titulo: dataset.taskTitulo || '',
        corte: dataset.taskCorte || '',
        corteNombre: dataset.taskCorteNombre || '',
        limite: dataset.taskLimite || '',
        nota: dataset.taskNota || '',
        calificada: dataset.taskCalificada === 'true',
        calificable: Boolean(dataset.entregaId),
        orden: Number(dataset.taskOrden) || 0,
    };
}

function notaNumerica(nota) {
    const texto = String(nota || '').trim().replace(',', '.');
    if (!texto) return null;
    const numero = Number(texto);
    return Number.isFinite(numero) ? numero : null;
}

function claveGrupo(datos, criterio) {
    if (criterio === 'estado') {
        const indice = ORDEN_ESTADOS.indexOf(datos.estado);
        return { clave: datos.estado || 'otro', orden: indice === -1 ? ORDEN_ESTADOS.length : indice };
    }
    if (criterio === 'corte') {
        return datos.corte
            ? { clave: 'corte-' + datos.corte, orden: Number(datos.corte) || 0 }
            : { clave: 'sin-corte', orden: Number.MAX_SAFE_INTEGER };
    }
    if (criterio === 'tipo') {
        return datos.grupal ? { clave: 'grupal', orden: 1 } : { clave: 'individual', orden: 0 };
    }
    if (criterio === 'mes') {
        const mes = (datos.limite || '').slice(0, 7);
        return /^\d{4}-\d{2}$/.test(mes)
            ? { clave: mes, orden: Number(mes.replace('-', '')) }
            : { clave: 'sin-fecha', orden: Number.MAX_SAFE_INTEGER };
    }
    return { clave: 'todas', orden: 0 };
}

function etiquetaGrupo(datos, criterio) {
    const { clave } = claveGrupo(datos, criterio);
    if (criterio === 'estado') return ETIQUETAS_ESTADO[clave] || 'Otro estado';
    if (criterio === 'corte') return clave === 'sin-corte' ? 'Sin trimestre o corte' : (datos.corteNombre || 'Corte ' + datos.corte);
    if (criterio === 'tipo') return clave === 'grupal' ? 'Trabajos grupales' : 'Actividades individuales';
    if (criterio === 'mes') {
        if (clave === 'sin-fecha') return 'Sin fecha límite';
        const [anio, mes] = clave.split('-');
        const nombre = MESES[Number(mes) - 1] || mes;
        return nombre.charAt(0).toUpperCase() + nombre.slice(1) + ' de ' + anio;
    }
    return 'Todas las tareas';
}

function comparador(criterio) {
    return function (a, b) {
        let resultado = 0;
        if (criterio === 'limite-asc' || criterio === 'limite-desc') {
            const fa = a.limite || ULTIMO;
            const fb = b.limite || ULTIMO;
            resultado = fa < fb ? -1 : (fa > fb ? 1 : 0);
            if (criterio === 'limite-desc' && a.limite && b.limite) resultado = -resultado;
        } else if (criterio === 'titulo') {
            resultado = a.titulo.localeCompare(b.titulo, 'es', { sensitivity: 'base', numeric: true });
        } else if (criterio === 'nota-desc' || criterio === 'nota-asc') {
            const na = notaNumerica(a.nota);
            const nb = notaNumerica(b.nota);
            if (na === null && nb !== null) resultado = 1;
            else if (na !== null && nb === null) resultado = -1;
            else if (na !== null && nb !== null) resultado = criterio === 'nota-desc' ? nb - na : na - nb;
        }
        return resultado || a.orden - b.orden;
    };
}

function ordenarTarjetas(lista, criterio) {
    return lista.slice().sort(comparador(criterio));
}

function coincide(datos, filtro, texto) {
    const consulta = String(texto || '').trim().toLocaleLowerCase('es');
    if (consulta && !datos.titulo.toLocaleLowerCase('es').includes(consulta)) return false;
    if (filtro === 'pendientes') return ['pendiente', 'vencida', 'correccion'].includes(datos.estado);
    if (filtro === 'entregadas') return datos.estado === 'entregada' || datos.estado === 'retraso';
    if (filtro === 'grupales') return datos.grupal;
    if (filtro === 'sin-calificar') return datos.calificable && !datos.calificada;
    return true;
}

function agrupar(lista, criterioGrupo, criterioOrden) {
    const grupos = new Map();
    lista.forEach(function (elemento) {
        const { clave, orden } = claveGrupo(elemento.datos, criterioGrupo);
        if (!grupos.has(clave)) {
            grupos.set(clave, { clave: clave, orden: orden, etiqueta: etiquetaGrupo(elemento.datos, criterioGrupo), items: [] });
        }
        grupos.get(clave).items.push(elemento);
    });
    const ordenar = comparador(criterioOrden);
    return Array.from(grupos.values())
        .sort(function (a, b) { return a.orden - b.orden || a.etiqueta.localeCompare(b.etiqueta, 'es'); })
        .map(function (grupo) {
            return {
                clave: grupo.clave,
                etiqueta: grupo.etiqueta,
                items: grupo.items.slice().sort(function (a, b) { return ordenar(a.datos, b.datos); }),
            };
        });
}

function valoresComunes(entradas) {
    const valores = {};
    Object.keys(entradas).forEach(function (campo) {
        const valor = String(entradas[campo] || '').trim();
        if (valor) valores[campo] = valor;
    });
    return valores;
}

function leerPreferencias(storage) {
    const base = { agrupar: 'estado', ordenar: 'limite-asc', vista: 'tarjetas' };
    try {
        const guardadas = JSON.parse((storage && storage.getItem(CLAVE_PREFERENCIAS)) || '{}');
        if (CRITERIOS_GRUPO.includes(guardadas.agrupar)) base.agrupar = guardadas.agrupar;
        if (CRITERIOS_ORDEN.includes(guardadas.ordenar)) base.ordenar = guardadas.ordenar;
        if (VISTAS.includes(guardadas.vista)) base.vista = guardadas.vista;
    } catch (_) { /* preferencias corruptas: se usan las predeterminadas */ }
    return base;
}

function guardarPreferencias(storage, prefs) {
    try {
        if (storage) storage.setItem(CLAVE_PREFERENCIAS, JSON.stringify(prefs));
    } catch (_) { /* almacenamiento no disponible: la vista funciona igual */ }
}

const api = {
    datosTarjeta,
    notaNumerica,
    claveGrupo,
    etiquetaGrupo,
    ordenarTarjetas,
    coincide,
    agrupar,
    valoresComunes,
    leerPreferencias,
    guardarPreferencias,
    CLAVE_PREFERENCIAS,
};

if (typeof module !== 'undefined' && module.exports) {
    module.exports = api;
} else if (root) {
    root.HistorialEvidenciasDatos = api;
}
})(typeof window !== 'undefined' ? window : globalThis);
