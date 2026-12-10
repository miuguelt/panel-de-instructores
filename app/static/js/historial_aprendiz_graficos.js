/* Historial del aprendiz: gráficos Chart.js. */
'use strict';

document.addEventListener('DOMContentLoaded', function () {
    const dataEl = document.getElementById('historial-charts-data');
    if (!dataEl || typeof window.Chart === 'undefined') return;
    let chartsData;
    try {
        chartsData = JSON.parse(dataEl.textContent);
    } catch (_) {
        return;
    }

    const styles = getComputedStyle(document.documentElement);
    const token = function (name, fallback) {
        return (styles.getPropertyValue(name) || '').trim() || fallback;
    };
    const accent = token('--accent-primary', '#39a900');
    const success = token('--success', '#16a34a');
    const warning = token('--warning', '#d97706');
    const danger = token('--danger', '#dc2626');
    const info = token('--info', '#0284c7');
    const muted = token('--text-muted', '#64748b');
    const textStrong = token('--text-strong', '#0f172a');
    const gridColor = token('--border-divider', 'rgba(148, 163, 184, 0.25)');

    if (window.Chart.defaults) {
        window.Chart.defaults.color = muted;
        window.Chart.defaults.font.family = 'inherit';
    }

    const instances = [];

    const curveCanvas = document.getElementById('chart-curva-rendimiento');
    if (curveCanvas && chartsData.curva && chartsData.curva.disponible) {
        const curva = chartsData.curva;
        const datasets = [
            {
                label: 'Puntaje integral del aprendiz',
                data: curva.puntajes,
                borderColor: accent,
                backgroundColor: accent + '26',
                fill: true,
                tension: 0.28,
                pointRadius: 4,
                pointHoverRadius: 6,
                borderWidth: 2.5,
            },
            {
                label: 'Meta aprobatoria (70)',
                data: curva.etiquetas.map(function () { return curva.meta; }),
                borderColor: warning,
                borderDash: [6, 4],
                pointRadius: 0,
                borderWidth: 1.5,
                fill: false,
            },
        ];
        if (curva.promedio_ficha !== null && curva.promedio_ficha !== undefined) {
            datasets.push({
                label: 'Promedio actual de la ficha',
                data: curva.etiquetas.map(function () { return curva.promedio_ficha; }),
                borderColor: info,
                borderDash: [3, 3],
                pointRadius: 0,
                borderWidth: 1.5,
                fill: false,
            });
        }
        instances.push(new window.Chart(curveCanvas, {
            type: 'line',
            data: { labels: curva.etiquetas, datasets: datasets },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                interaction: { mode: 'index', intersect: false },
                scales: {
                    y: { min: 0, max: 100, grid: { color: gridColor } },
                    x: { grid: { display: false } },
                },
                plugins: {
                    legend: { position: 'bottom', labels: { boxWidth: 12, color: textStrong } },
                },
            },
        }));
    }

    const radarCanvas = document.getElementById('chart-pilares-radar');
    if (radarCanvas && chartsData.pilares) {
        const pilares = chartsData.pilares;
        const radarDatasets = [
            {
                label: 'Aprendiz',
                data: pilares.aprendiz,
                borderColor: accent,
                backgroundColor: accent + '30',
                pointBackgroundColor: accent,
                borderWidth: 2,
            },
        ];
        if (pilares.tiene_promedio) {
            radarDatasets.push({
                label: 'Promedio de la ficha',
                data: pilares.promedio_ficha,
                borderColor: info,
                backgroundColor: info + '20',
                pointBackgroundColor: info,
                borderWidth: 2,
            });
        }
        instances.push(new window.Chart(radarCanvas, {
            type: 'radar',
            data: { labels: pilares.etiquetas, datasets: radarDatasets },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                scales: {
                    r: {
                        min: 0,
                        max: 100,
                        ticks: { stepSize: 25, backdropColor: 'transparent' },
                        grid: { color: gridColor },
                        angleLines: { color: gridColor },
                        pointLabels: { color: textStrong, font: { size: 11, weight: '700' } },
                    },
                },
                plugins: {
                    legend: { position: 'bottom', labels: { boxWidth: 12, color: textStrong } },
                },
            },
        }));
    }

    const attCanvas = document.getElementById('chart-asistencia-mensual');
    if (attCanvas && chartsData.asistencia && chartsData.asistencia.disponible) {
        const asis = chartsData.asistencia;
        instances.push(new window.Chart(attCanvas, {
            type: 'bar',
            data: {
                labels: asis.etiquetas,
                datasets: [
                    { label: 'Asistió', data: asis.asistio, backgroundColor: success, stack: 'asis' },
                    { label: 'Tardanzas', data: asis.tardanzas, backgroundColor: warning, stack: 'asis' },
                    { label: 'Justificadas', data: asis.justificadas, backgroundColor: info, stack: 'asis' },
                    { label: 'Injustificadas', data: asis.faltas, backgroundColor: danger, stack: 'asis' },
                ],
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                scales: {
                    x: { stacked: true, grid: { display: false } },
                    y: { stacked: true, beginAtZero: true, ticks: { precision: 0 }, grid: { color: gridColor } },
                },
                plugins: {
                    legend: { position: 'bottom', labels: { boxWidth: 12, color: textStrong } },
                },
            },
        }));
    }

    const tasksCanvas = document.getElementById('chart-tareas-distribucion');
    if (tasksCanvas && chartsData.tareas && chartsData.tareas.disponible) {
        const tr = chartsData.tareas;
        instances.push(new window.Chart(tasksCanvas, {
            type: 'doughnut',
            data: {
                labels: tr.etiquetas,
                datasets: [{
                    data: tr.valores,
                    backgroundColor: [success, warning, info, muted, danger],
                    borderWidth: 1,
                }],
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                cutout: '62%',
                plugins: {
                    legend: { position: 'bottom', labels: { boxWidth: 11, color: textStrong } },
                },
            },
        }));
    }

    const compCanvas = document.getElementById('chart-competencias-tipo');
    if (compCanvas && chartsData.competencias && chartsData.competencias.disponible) {
        const comp = chartsData.competencias;
        instances.push(new window.Chart(compCanvas, {
            type: 'bar',
            data: {
                labels: comp.etiquetas,
                datasets: [{
                    label: '% RAPs aprobados',
                    data: comp.porcentajes,
                    backgroundColor: [accent, success, info],
                    borderRadius: 6,
                }],
            },
            options: {
                indexAxis: 'y',
                responsive: true,
                maintainAspectRatio: false,
                scales: {
                    x: { min: 0, max: 100, grid: { color: gridColor } },
                    y: { grid: { display: false } },
                },
                plugins: {
                    legend: { display: false },
                },
            },
        }));
    }

    window.addEventListener('beforeprint', function () {
        instances.forEach(function (chart) { chart.resize(); });
    });
});
