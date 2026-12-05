/* Editor híbrido de Planeación Pedagógica GFPI-F-134 Versión 05. */
(function () {
    'use strict';

    const form = document.getElementById('form-planeacion-v05');
    if (!form) {
        return;
    }

    const equipoInput = document.getElementById('equipo_curricular_json');
    const filasInput = document.getElementById('filas_json');
    const accionInput = document.getElementById('accion_planeacion');
    const contenedorEquipo = document.getElementById('contenedor-equipo-v05');
    const contenedorFilas = document.getElementById('contenedor-filas-v05');
    const resumenHoras = document.getElementById('resumen-horas-v05');
    const filtroFase = document.getElementById('filtro-fase-v05');
    const centroDefecto = document.getElementById('regional_centro')?.value || '';

    let equipo = [];
    let filas = [];
    try {
        equipo = JSON.parse(document.getElementById('planeacion-v05-equipo-inicial')?.textContent || '[]');
        filas = JSON.parse(document.getElementById('planeacion-v05-filas-inicial')?.textContent || '[]');
    } catch (_e) {
        equipo = [];
        filas = [];
    }

    function crearElemento(tag, clase, texto) {
        const el = document.createElement(tag);
        if (clase) el.className = clase;
        if (texto !== undefined) el.textContent = texto;
        return el;
    }

    function actualizarResumen() {
        let dir = 0;
        let ind = 0;
        const comps = new Set();
        filas.forEach((f) => {
            dir += Number(f.horas_directas || 0);
            ind += Number(f.horas_independientes || 0);
            if (f.competencia) comps.add(f.competencia);
        });
        resumenHoras.textContent =
            `${comps.size} competencias · ${filas.length} resultados · ${dir} h directas + ${ind} h independientes = ${dir + ind} horas totales.`;
    }

    function renderEquipo() {
        contenedorEquipo.innerHTML = '';
        equipo.forEach((miembro, idx) => {
            const fila = crearElemento('div', 'plan-v05-equipo-row');
            const inpNom = crearElemento('input');
            inpNom.type = 'text';
            inpNom.placeholder = 'Nombres y apellidos';
            inpNom.value = miembro.nombre || '';
            inpNom.addEventListener('input', () => {
                equipo[idx].nombre = inpNom.value;
            });

            const inpCen = crearElemento('input');
            inpCen.type = 'text';
            inpCen.placeholder = 'Regional y Centro de formación';
            inpCen.value = miembro.regional_centro || centroDefecto;
            inpCen.addEventListener('input', () => {
                equipo[idx].regional_centro = inpCen.value;
            });

            const btnDel = crearElemento('button', 'btn btn-sm btn-ghost', 'Quitar');
            btnDel.type = 'button';
            btnDel.addEventListener('click', () => {
                equipo.splice(idx, 1);
                renderEquipo();
            });

            fila.appendChild(inpNom);
            fila.appendChild(inpCen);
            fila.appendChild(btnDel);
            contenedorEquipo.appendChild(fila);
        });
    }

    function campoTexto(etiqueta, valor, multilinea, onChange) {
        const wrap = crearElemento('div', 'acta-field' + (multilinea ? ' acta-field--full' : ''));
        const lbl = crearElemento('label', '', etiqueta);
        const ctrl = document.createElement(multilinea ? 'textarea' : 'input');
        if (!multilinea) {
            ctrl.type = 'text';
        } else {
            ctrl.rows = 3;
        }
        ctrl.value = valor || '';
        ctrl.addEventListener('input', () => onChange(ctrl.value));
        wrap.appendChild(lbl);
        wrap.appendChild(ctrl);
        return wrap;
    }

    function campoNumero(etiqueta, valor, onChange) {
        const wrap = crearElemento('div', 'acta-field');
        const lbl = crearElemento('label', '', etiqueta);
        const ctrl = document.createElement('input');
        ctrl.type = 'number';
        ctrl.min = '0';
        ctrl.value = String(valor ?? 0);
        ctrl.addEventListener('input', () => {
            onChange(Math.max(0, parseInt(ctrl.value || '0', 10) || 0));
            actualizarResumen();
        });
        wrap.appendChild(lbl);
        wrap.appendChild(ctrl);
        return wrap;
    }

    function renderFilas() {
        contenedorFilas.innerHTML = '';
        const filtro = (filtroFase?.value || '').trim();

        filas.forEach((item, idx) => {
            if (filtro && item.fase !== filtro) {
                return;
            }
            const card = document.createElement('details');
            card.className = 'plan-v05-row-card';
            if (idx < 2) card.open = true;

            const summary = document.createElement('summary');
            const titulo = crearElemento('span', 'plan-v05-row-title');
            const horasRow = Number(item.horas_directas || 0) + Number(item.horas_independientes || 0);
            titulo.textContent = `${item.fase || 'Sin fase'} · ${item.competencia || 'Competencia'} → ${item.resultado_aprendizaje || 'Resultado'}`;
            const badgeTrim = item.trimestre_mes ? crearElemento('span', 'badge badge-secondary', item.trimestre_mes) : null;
            const badge = crearElemento('span', 'badge badge-info', `${horasRow} h`);
            summary.appendChild(titulo);
            if (badgeTrim) summary.appendChild(badgeTrim);
            summary.appendChild(badge);
            card.appendChild(summary);

            const body = crearElemento('div', 'plan-v05-row-body acta-fields-grid acta-fields-grid--3');
            body.appendChild(campoTexto('Fase del proyecto', item.fase, false, (v) => { item.fase = v; }));
            body.appendChild(campoTexto('Actividad del proyecto formativo', item.actividad_proyecto, false, (v) => { item.actividad_proyecto = v; }));
            body.appendChild(campoTexto('Competencia', item.competencia, false, (v) => { item.competencia = v; }));
            body.appendChild(campoTexto('Resultado de aprendizaje', item.resultado_aprendizaje, true, (v) => { item.resultado_aprendizaje = v; }));
            body.appendChild(campoTexto('Actividades de aprendizaje a desarrollar', item.actividad_aprendizaje, true, (v) => { item.actividad_aprendizaje = v; }));
            body.appendChild(campoNumero('Horas trabajo directo', item.horas_directas, (v) => { item.horas_directas = v; }));
            body.appendChild(campoNumero('Horas trabajo independiente', item.horas_independientes, (v) => { item.horas_independientes = v; }));
            body.appendChild(campoTexto('Instructores responsables', item.instructores_responsables, false, (v) => { item.instructores_responsables = v; }));
            body.appendChild(campoTexto('Saberes de conceptos y principios', item.saberes_conceptos, true, (v) => { item.saberes_conceptos = v; }));
            body.appendChild(campoTexto('Saberes de proceso', item.saberes_proceso, true, (v) => { item.saberes_proceso = v; }));
            body.appendChild(campoTexto('Criterios de evaluación', item.criterios_evaluacion, true, (v) => { item.criterios_evaluacion = v; }));
            body.appendChild(campoTexto('Descripción de la evidencia de aprendizaje', item.evidencia, true, (v) => { item.evidencia = v; }));
            body.appendChild(campoTexto('Estrategias didácticas activas', item.estrategias_didacticas, true, (v) => { item.estrategias_didacticas = v; }));
            body.appendChild(campoTexto('Ambiente de formación', item.ambiente, true, (v) => { item.ambiente = v; }));
            body.appendChild(campoTexto('Materiales de formación', item.materiales, true, (v) => { item.materiales = v; }));
            body.appendChild(campoTexto('Observaciones', item.observaciones, false, (v) => { item.observaciones = v; }));
            body.appendChild(campoTexto('Trimestre y mes (uso interno, col. R)', item.trimestre_mes, false, (v) => { item.trimestre_mes = v; }));

            const pie = crearElemento('div', 'plan-v05-row-footer');
            const btnQuitar = crearElemento('button', 'btn btn-sm btn-ghost', 'Eliminar fila');
            btnQuitar.type = 'button';
            btnQuitar.addEventListener('click', () => {
                filas.splice(idx, 1);
                renderFilas();
                actualizarResumen();
            });
            pie.appendChild(btnQuitar);

            card.appendChild(body);
            card.appendChild(pie);
            contenedorFilas.appendChild(card);
        });
        actualizarResumen();
    }

    document.getElementById('btn-agregar-equipo')?.addEventListener('click', () => {
        equipo.push({ nombre: '', regional_centro: centroDefecto });
        renderEquipo();
    });

    document.getElementById('btn-agregar-fila-v05')?.addEventListener('click', () => {
        filas.push({
            fase: 'EJECUCIÓN',
            actividad_proyecto: '',
            competencia: '',
            competencia_codigo: '',
            competencia_tipo: 'tecnica',
            resultado_aprendizaje: '',
            rap_numero: String(filas.length + 1).padStart(2, '0'),
            saberes_conceptos: '',
            saberes_proceso: '',
            criterios_evaluacion: '',
            actividad_aprendizaje: '',
            horas_directas: 0,
            horas_independientes: 0,
            evidencia: '',
            estrategias_didacticas: '',
            ambiente: '',
            materiales: '',
            instructores_responsables: '1 Instructor técnico',
            observaciones: '',
            trimestre_mes: '',
            trimestre_sugerido: '',
            es_etapa_practica: false,
        });
        renderFilas();
    });

    filtroFase?.addEventListener('change', renderFilas);

    form.querySelectorAll('button[data-accion]').forEach((btn) => {
        btn.addEventListener('click', () => {
            if (accionInput) {
                accionInput.value = btn.getAttribute('data-accion') || 'guardar';
            }
        });
    });

    form.addEventListener('submit', () => {
        if (equipoInput) equipoInput.value = JSON.stringify(equipo);
        if (filasInput) filasInput.value = JSON.stringify(filas);
    });

    renderEquipo();
    renderFilas();
})();
