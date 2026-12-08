/**
 * Verificación en navegador real de la Regla 7.4:
 *   - Prosa, títulos, alertas, tarjetas y celdas de tabla usan el ancho completo
 *     del contenedor que los contiene (sin tope de 70ch ni topes estrechos).
 *   - El contenido natural se muestra completo sin puntos suspensivos,
 *     sin recorte por líneas y sin partir palabras a mitad.
 *   - Modales y .auth-card conservan su ancho acotado como caja mientras el texto
 *     en su interior aprovecha el 100 % de su espacio disponible.
 *   - Se verifica en 320, 390, 768, 1440, 1920 y 2560 px y con zoom al 200 %.
 */
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require('playwright');

const raiz = path.resolve(__dirname, '..');
const cssDir = path.join(raiz, 'app', 'static', 'css');

const leerCss = nombre => fs.readFileSync(path.join(cssDir, nombre), 'utf8');
const pilaCss = [
  'styles.css',
  'folio_fonts.css',
  'folio_tokens.css',
  'folio_temas.css',
  'folio_shell.css',
  'fichas_panel.css',
  'utilidades.css',
  'tareas.css',
  'grupos.css',
  'aprendiz_panel.css',
  'aprendiz_experiencia.css',
  'aprendices.css',
  'planeacion.css',
  'planeacion_evaluaciones.css',
  'planeacion_gantt.css',
  'seguimiento.css',
  'selector_aprendiz.css',
  'modal-system.css',
  'devbrain-prose.css',
].map(leerCss).join('\n');

const runtimeProsa = leerCss('devbrain-prose.js');

const TEXTO_LARGO = 'El seguimiento académico y formativo de cada aprendiz en el Centro de Servicios y Gestión Empresarial requiere describir con total claridad las evidencias entregadas, las competencias técnicas y transversales en curso, los acuerdos de mejora concertados durante la sesión de comité y las fechas límite establecidas en el cronograma oficial de la ficha sin recortar información relevante.';

function construirHtml() {
  return `<!doctype html>
<html lang="es-CO" data-theme="sena">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Auditoría Regla 7.4 — Ancho completo y flujo natural</title>
<style>
${pilaCss}
</style>
</head>
<body>
  <div class="ficha-toolbar">
    <div class="ficha-toolbar-inner" id="toolbar-inner">
      <div class="ficha-context">
        <div class="ficha-context-text">
          <span class="ficha-context-label">Ficha activa</span>
          <strong>2904182</strong>
          <small class="ficha-context-prog">Tecnólogo en Análisis y Desarrollo de Software</small>
        </div>
      </div>
    </div>
  </div>

  <main class="container" id="main-container">
    <p id="prosa-principal">${TEXTO_LARGO}</p>

    <div class="alert alert-info" id="alerta-principal" role="status">${TEXTO_LARGO}</div>

    <section class="ficha-card-v2 card">
      <header class="ficha-card-header" id="ficha-header">
        <div class="ficha-card-identity">
          <h2 class="card-title" id="ficha-titulo">Tecnólogo en Análisis y Desarrollo de Software — Seguimiento integral de competencias técnicas y transversales de la cohorte 2026</h2>
        </div>
      </header>
    </section>

    <section class="empty-state" id="estado-vacio">
      <h3>No hay novedades pendientes</h3>
      <p id="prosa-empty">${TEXTO_LARGO}</p>
      <div class="empty-state-tip" id="empty-tip">${TEXTO_LARGO}</div>
    </section>

    <section class="card">
      <div class="table-responsive">
        <table class="data-table">
          <thead>
            <tr><th>Aprendiz</th><th>Competencia</th><th>Resultado</th></tr>
          </thead>
          <tbody>
            <tr>
              <td><span class="td-name" id="celda-nombre">María Fernanda Rodríguez Villalobos de la Cruz</span></td>
              <td><span class="td-comp" id="celda-comp">Construir el sistema de información cumpliendo los requisitos funcionales y no funcionales</span></td>
              <td><span class="td-resultado" id="celda-resultado">${TEXTO_LARGO}</span></td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <article class="card">
      <div class="task-desc-wrap">
        <p class="task-desc" id="tarea-desc">${TEXTO_LARGO}</p>
      </div>
    </article>

    <section class="card">
      <div class="ranking-overview-card">
        <strong id="ranking-nombre">Sebastián Alejandro Castellanos Montesinos</strong>
      </div>
      <div class="ranking-podium-card">
        <span class="podium-name" id="podio-persona">Valentina Sofía Echeverri Aristizábal</span>
      </div>
      <div class="progress-card">
        <div class="progress-card-header">
          <span class="progress-card-label" id="progreso-titulo">Evidencias de desempeño y producto del tercer trimestre</span>
          <span class="progress-card-value">85 %</span>
        </div>
        <div class="progress-detail-row">
          <span class="progress-detail-label" id="progreso-detalle">Arquitectura de datos e integración continua con pruebas automatizadas</span>
        </div>
      </div>
      <div class="ficha-metric">
        <div class="ficha-metric-heading">
          <span class="ficha-metric-label" id="metric-label">Cumplimiento acumulado de resultados</span>
          <span class="ficha-metric-value">92 %</span>
        </div>
        <small id="metric-small">Incluye evaluaciones de etapa lectiva y seguimiento de bitácoras</small>
      </div>
      <div class="ficha-competency">
        <span id="ficha-comp-span">Diseño y construcción de servicios web con estándares de seguridad y accesibilidad</span>
        <strong>88 %</strong>
      </div>
      <div class="comp-mini-left">
        <div class="comp-mini-name" id="comp-mini">Implementación de pruebas unitarias y de integración en entorno productivo</div>
      </div>
      <div class="instructor-mini-card">
        <div class="instructor-mini-name" id="inst-mini">Carlos Alberto Restrepo Gómez — Instructor técnico líder</div>
      </div>
      <div class="case-metric">
        <small id="case-small">Seguimiento académico con plan de mejoramiento concertado y firmado</small>
      </div>
      <div class="fase-step">
        <span class="fase-step-name" id="fase-step">Planeación y ejecución del proyecto formativo</span>
      </div>
    </section>

    <section class="card">
      <div class="aprendiz-pick-row"><span class="aprendiz-pick-name" id="pick-name">Laura Camila Benavides Santamaría</span></div>
      <div class="member-row"><span class="member-name" id="member-name">Andrés Felipe Quintero Saldarriaga</span></div>
      <div class="podio-stage" id="podio-stage">
        <div class="podio-pillar-col">
          <span class="podio-team-name" id="podio-team">Equipo Arquitectura y Calidad de Software</span>
        </div>
      </div>
      <ul class="priority-mini-list">
        <li>
          <time>12 dic</time>
          <span id="priority-span">Entregar informe técnico de pruebas de integración del módulo de seguimiento</span>
        </li>
      </ul>
      <div class="experience-card" id="exp-card">
        <p id="exp-prose">${TEXTO_LARGO}</p>
      </div>
      <div class="selector-aprendiz__nombre" id="selector-nombre">Juan Pablo Montoya Echeverría</div>
    </section>

    <section class="seg-card" id="seg-card">
      <div class="seg-card-summary">
        <div class="seg-card-head">
          <span class="seg-pill">Seguimiento académico</span>
        </div>
        <p id="seg-prose">${TEXTO_LARGO}</p>
        <span class="seg-inline-note" id="seg-note">${TEXTO_LARGO}</span>
      </div>
    </section>

    <section class="pl-page">
      <div class="table-responsive">
        <table class="pl-table">
          <tbody>
            <tr><td class="pl-rap" id="pl-rap">${TEXTO_LARGO}</td></tr>
          </tbody>
        </table>
      </div>
      <div class="pl-phase-track-head">
        <div><strong id="pl-phase-strong">Ejecución del proyecto formativo y evaluación de evidencias</strong></div>
      </div>
    </section>

    <div class="sticky-save-bar" style="position: static;">
      <div class="sticky-save-bar-inner" id="sticky-inner">
        <span>Cambios listos para guardar</span>
      </div>
    </div>

    <section class="auth-card" id="auth-card">
      <p id="auth-prose">${TEXTO_LARGO}</p>
    </section>

    <div class="app-modal-content" id="modal-box" role="dialog" aria-modal="true">
      <div class="app-modal-body" id="modal-body">
        <p id="modal-prose">${TEXTO_LARGO}</p>
      </div>
    </div>
  </main>

  <script>${runtimeProsa}</script>
</body>
</html>`;
}

let browser;

test.before(async () => {
  browser = await chromium.launch({
    headless: true,
    channel: process.env.PANEL_TEST_BROWSER_CHANNEL || 'chromium',
  });
});

test.after(async () => {
  if (browser) await browser.close();
});

async function evaluarVista(ancho, zoomFactor = 1) {
  const context = await browser.newContext({
    viewport: { width: ancho, height: 900 },
    deviceScaleFactor: zoomFactor,
  });
  const page = await context.newPage();
  await page.setContent(construirHtml(), { waitUntil: 'load' });
  if (zoomFactor !== 1) {
    await page.evaluate(z => {
      document.documentElement.style.zoom = String(z);
    }, zoomFactor);
  }
  await page.evaluate(() => window.DevBrainProseLayout && window.DevBrainProseLayout.refresh());
  // Entry animations (e.g. modalSlideUp with an overshooting cubic-bezier) scale
  // boxes above 1 mid-flight; getBoundingClientRect includes transforms, so a
  // measurement taken under load could read 768.33 px instead of 768 px.
  // Jump every animation to its final state to measure the resting layout.
  await page.evaluate(() => {
    for (const animation of document.getAnimations()) {
      const { iterations } = animation.effect.getComputedTiming();
      if (Number.isFinite(iterations)) animation.finish();
      else animation.cancel(); // infinite loops cannot finish(); drop them
    }
  });

  const reporte = await page.evaluate(() => {
    const medir = id => {
      const el = document.getElementById(id);
      const cs = getComputedStyle(el);
      const rect = el.getBoundingClientRect();
      const parent = el.parentElement;
      const pcs = getComputedStyle(parent);
      const parentInnerWidth = parent.getBoundingClientRect().width
        - parseFloat(pcs.paddingLeft)
        - parseFloat(pcs.paddingRight)
        - parseFloat(pcs.borderLeftWidth)
        - parseFloat(pcs.borderRightWidth);
      return {
        id,
        width: rect.width,
        height: rect.height,
        parentInnerWidth,
        scrollWidth: el.scrollWidth,
        clientWidth: el.clientWidth,
        scrollHeight: el.scrollHeight,
        clientHeight: el.clientHeight,
        whiteSpace: cs.whiteSpace,
        textOverflow: cs.textOverflow,
        wordBreak: cs.wordBreak,
        overflowWrap: cs.overflowWrap,
        hyphens: cs.hyphens,
        webkitLineClamp: cs.webkitLineClamp || 'none',
        textAlign: cs.textAlign,
        textAlignLast: cs.textAlignLast,
      };
    };

    const bloquesAnchoCompleto = [
      'prosa-principal',
      'alerta-principal',
      'ficha-titulo',
      'prosa-empty',
      'empty-tip',
      'tarea-desc',
      'exp-prose',
      'seg-prose',
      'seg-note',
      'auth-prose',
      'modal-prose',
    ].map(medir);

    const contenedores = [
      'toolbar-inner',
      'estado-vacio',
      'sticky-inner',
      'podio-stage',
      'auth-card',
      'modal-box',
    ].map(medir);

    const textosNaturales = [
      'prosa-principal',
      'alerta-principal',
      'ficha-titulo',
      'prosa-empty',
      'empty-tip',
      'celda-nombre',
      'celda-comp',
      'celda-resultado',
      'tarea-desc',
      'ranking-nombre',
      'podio-persona',
      'progreso-titulo',
      'progreso-detalle',
      'metric-label',
      'metric-small',
      'ficha-comp-span',
      'comp-mini',
      'inst-mini',
      'case-small',
      'fase-step',
      'pick-name',
      'member-name',
      'podio-team',
      'priority-span',
      'exp-prose',
      'selector-nombre',
      'seg-prose',
      'seg-note',
      'pl-rap',
      'pl-phase-strong',
      'auth-prose',
      'modal-prose',
    ].map(medir);

    return {
      docScrollWidth: document.documentElement.scrollWidth,
      innerWidth: window.innerWidth,
      remPx: parseFloat(getComputedStyle(document.documentElement).fontSize),
      bloquesAnchoCompleto,
      contenedores,
      textosNaturales,
    };
  });

  await context.close();
  return reporte;
}

test('Regla 7.4: ancho completo, cero truncamientos y flujo natural en 320..2560 px', async () => {
  for (const ancho of [320, 390, 768, 1440, 1920, 2560]) {
    const r = await evaluarVista(ancho, 1);
    assert.ok(
      r.docScrollWidth <= r.innerWidth + 1,
      `Desbordamiento horizontal a ${ancho} px: scrollWidth=${r.docScrollWidth}, innerWidth=${r.innerWidth}`
    );

    for (const bloque of r.bloquesAnchoCompleto) {
      if (bloque.id === 'empty-tip') continue; // inline-flex: verifica solo en los de bloque
      assert.ok(
        bloque.width >= bloque.parentInnerWidth * 0.95,
        `${bloque.id} a ${ancho} px debe usar el ancho disponible (${bloque.width} vs ${bloque.parentInnerWidth})`
      );
    }

    for (const cont of ['toolbar-inner', 'estado-vacio', 'sticky-inner', 'podio-stage']) {
      const c = r.contenedores.find(item => item.id === cont);
      assert.ok(
        c.width >= c.parentInnerWidth * 0.95,
        `${cont} a ${ancho} px no debe quedar acotado (${c.width} vs ${c.parentInnerWidth})`
      );
    }

    if (ancho >= 1440) {
      const auth = r.contenedores.find(item => item.id === 'auth-card');
      const modal = r.contenedores.find(item => item.id === 'modal-box');
      assert.ok(auth.width <= 420, `auth-card debe conservar ancho acotado (${auth.width})`);
      assert.ok(modal.width <= 768, `modal-box debe conservar ancho acotado (${modal.width})`);
    }

    const prosa = r.textosNaturales.find(item => item.id === 'prosa-principal');
    const esperadoAlign = prosa.width >= 40 * r.remPx ? 'justify' : 'start';
    assert.equal(prosa.textAlign, esperadoAlign, `Alineación de prosa esperada ${esperadoAlign} a ${ancho} px`);
    assert.equal(prosa.textAlignLast, 'start');

    for (const t of r.textosNaturales) {
      assert.equal(t.whiteSpace, 'normal', `${t.id} a ${ancho} px debe tener white-space: normal`);
      assert.notEqual(t.textOverflow, 'ellipsis', `${t.id} a ${ancho} px no debe truncarse con ellipsis`);
      assert.notEqual(t.wordBreak, 'break-all', `${t.id} a ${ancho} px no debe usar break-all`);
      assert.notEqual(t.overflowWrap, 'anywhere', `${t.id} a ${ancho} px no debe usar anywhere`);
      assert.equal(t.webkitLineClamp, 'none', `${t.id} a ${ancho} px no debe usar line-clamp`);
      assert.ok(
        t.scrollWidth <= t.clientWidth + 2,
        `${t.id} a ${ancho} px desborda horizontalmente (${t.scrollWidth} > ${t.clientWidth})`
      );
    }
  }
});

test('Regla 7.4: zoom al 200 % mantiene el texto completo sin desbordamiento horizontal', async () => {
  const r = await evaluarVista(1440, 2);
  assert.ok(
    r.docScrollWidth <= r.innerWidth + 1,
    `Desbordamiento horizontal con zoom 200 %: scrollWidth=${r.docScrollWidth}, innerWidth=${r.innerWidth}`
  );
  for (const t of r.textosNaturales) {
    assert.equal(t.whiteSpace, 'normal', `${t.id} con zoom 200 % debe mantener white-space: normal`);
    assert.notEqual(t.textOverflow, 'ellipsis', `${t.id} con zoom 200 % no debe truncarse`);
    assert.ok(t.scrollWidth <= t.clientWidth + 2, `${t.id} con zoom 200 % desborda su caja`);
  }
});
