/**
 * Verificación en Chromium de la selección de causales «de un clic»: despliegue,
 * redacción en vivo, recomendadas, resumen, sincronía de selects, búsqueda y teclado.
 * El marcado replica los atributos de app/templates/comite/_causal_tarjeta.html.
 */
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require('playwright');

const script = fs.readFileSync(path.resolve(__dirname, '../app/static/js/comite_causales.js'), 'utf8');
let navegador, pagina;

const tarjeta = ({ clave, titulo, tipo, calificacion, madurez = 'completo', recomendada = false, escenarios = '', texto = '' }) => `
<li data-causal data-clave="${clave}" data-titulo="${titulo}" data-tipo="${tipo}" data-calificacion="${calificacion}"
    data-madurez="${madurez}" data-recomendada="${recomendada}">
  <label><input type="checkbox" name="causal" value="${clave}" aria-expanded="false" data-causal-casilla> ${titulo}</label>
  <div data-causal-cuerpo hidden>
    ${escenarios}
    <input type="date" data-hecho="fecha"><input type="text" data-hecho="lugar"><input type="text" data-hecho="testigos">
    <textarea data-causal-texto>${texto}</textarea>
  </div>
</li>`;

const HTML = `<!DOCTYPE html><html lang="es"><body>
<button type="button" data-marcar-recomendadas>Marcar las recomendadas</button>
<button type="button" data-limpiar-causales>Limpiar</button>
<ul>
${tarjeta({ clave: 'desercion_consecutivas', titulo: 'Inasistencia', tipo: 'desercion', calificacion: 'grave', recomendada: true })}
${tarjeta({ clave: 'convivencia', titulo: 'Convivencia', tipo: 'disciplinaria', calificacion: 'grave', madurez: 'incompleto',
    escenarios: '<label><input type="checkbox" data-escenario value="agresion_verbal" data-conducta="insultó a un compañero"> Verbal</label>'
      + '<label><input type="checkbox" data-escenario value="agresion_fisica" data-conducta="agredió físicamente a un compañero" data-calificacion="gravisima"> Física</label>' })}
</ul>
<details class="comite-otras" open><input type="search" data-buscar-causal>
<ul>${tarjeta({ clave: 'fraude_academico', titulo: 'Fraude académico', tipo: 'academica', calificacion: 'grave', texto: 'Texto previo del instructor' })}
${tarjeta({ clave: 'danio_bienes', titulo: 'Daño de bienes', tipo: 'disciplinaria', calificacion: 'leve' })}</ul></details>
<aside data-resumen-causales><strong data-resumen-total></strong><ul data-resumen-lista></ul>
  <dd data-resumen-tipo></dd><dd data-resumen-calificacion></dd><p data-resumen-aviso hidden>Aviso</p></aside>
<select data-sincronizar="tipo"><option value="desercion">D</option><option value="academica">A</option>
  <option value="disciplinaria">Di</option><option value="academica_disciplinaria">AD</option></select>
<select data-sincronizar="calificacion"><option value="leve">L</option><option value="grave">G</option><option value="gravisima">GG</option></select>
</body></html>`;

const estado = () => pagina.evaluate(() => ({
    total: document.querySelector('[data-resumen-total]').textContent,
    lista: [...document.querySelectorAll('[data-resumen-lista] li')].map((li) => li.textContent),
    tipo: document.querySelector('[data-resumen-tipo]').textContent,
    calificacion: document.querySelector('[data-resumen-calificacion]').textContent,
    aviso: !document.querySelector('[data-resumen-aviso]').hidden,
    selectTipo: document.querySelector('[data-sincronizar="tipo"]').value,
    selectCal: document.querySelector('[data-sincronizar="calificacion"]').value,
}));

test.before(async () => {
    navegador = await chromium.launch({ headless: true });
    pagina = await navegador.newPage();
    await pagina.setContent(HTML);
    // Con setContent el documento ya está listo: el script se inicia solo al inyectarse.
    await pagina.addScriptTag({ content: script });
});

test.after(async () => { await navegador?.close(); });

test('estado vacío: sin causales, resumen en cero', async () => {
    const e = await estado();
    assert.equal(e.total, '0');
    assert.equal(e.tipo, '—');
    assert.equal(e.aviso, false);
});

test('marcar las recomendadas despliega la tarjeta y actualiza el resumen y los selects', async () => {
    await pagina.click('[data-marcar-recomendadas]');
    const e = await estado();
    assert.equal(e.total, '1');
    assert.deepEqual(e.lista, ['Inasistencia']);
    assert.equal(e.tipo, 'Deserción');
    assert.equal(e.selectTipo, 'desercion');
    assert.equal(e.selectCal, 'grave');
    const abierta = await pagina.evaluate(() => {
        const t = document.querySelector('[data-clave="desercion_consecutivas"]');
        return { hidden: t.querySelector('[data-causal-cuerpo]').hidden,
            expandido: t.querySelector('[data-causal-casilla]').getAttribute('aria-expanded') };
    });
    assert.deepEqual(abierta, { hidden: false, expandido: 'true' });
});

test('elegir escenarios redacta en vivo y eleva la calificación', async () => {
    const casilla = '[data-clave="convivencia"] [data-causal-casilla]';
    await pagina.focus(casilla);
    await pagina.keyboard.press('Space');
    const foco = await pagina.evaluate(() => document.activeElement.value);
    assert.equal(foco, 'agresion_verbal', 'el foco pasa al primer escenario al desplegar');
    await pagina.keyboard.press('Space');
    await pagina.fill('[data-clave="convivencia"] [data-hecho="fecha"]', '2026-11-03');
    await pagina.fill('[data-clave="convivencia"] [data-hecho="lugar"]', 'el ambiente 204');
    let texto = await pagina.inputValue('[data-clave="convivencia"] textarea');
    assert.equal(texto, 'El 3 de noviembre de 2026, en el ambiente 204, el aprendiz insultó a un compañero.');
    await pagina.check('[data-clave="convivencia"] [value="agresion_fisica"]');
    texto = await pagina.inputValue('[data-clave="convivencia"] textarea');
    assert.match(texto, /compañero\. El aprendiz agredió físicamente a un compañero\.$/);
    const e = await estado();
    assert.equal(e.total, '2');
    assert.equal(e.tipo, 'Académica y disciplinaria');
    assert.equal(e.calificacion, 'Gravísima');
    assert.equal(e.selectCal, 'gravisima');
    assert.equal(e.aviso, true, 'advierte la falta de medidas previas');
});

test('el texto editado por el instructor no se sobrescribe', async () => {
    await pagina.fill('[data-clave="convivencia"] textarea', 'Texto propio del instructor.');
    await pagina.uncheck('[data-clave="convivencia"] [value="agresion_fisica"]');
    assert.equal(await pagina.inputValue('[data-clave="convivencia"] textarea'), 'Texto propio del instructor.');
    await pagina.check('[data-clave="fraude_academico"] [data-causal-casilla]');
    assert.equal(await pagina.inputValue('[data-clave="fraude_academico"] textarea'), 'Texto previo del instructor');
});

test('un select cambiado a mano deja de sincronizarse', async () => {
    await pagina.selectOption('[data-sincronizar="calificacion"]', 'leve');
    await pagina.check('[data-clave="danio_bienes"] [data-causal-casilla]');
    assert.equal((await estado()).selectCal, 'leve');
});

test('la búsqueda filtra el catálogo sin tildes', async () => {
    await pagina.fill('[data-buscar-causal]', 'dano');
    const visibles = await pagina.evaluate(() => [...document.querySelectorAll('.comite-otras [data-causal]')]
        .filter((t) => !t.hidden).map((t) => t.dataset.clave));
    assert.deepEqual(visibles, ['danio_bienes']);
});

test('limpiar desmarca todo y oculta los cuerpos', async () => {
    await pagina.click('[data-limpiar-causales]');
    const e = await estado();
    assert.equal(e.total, '0');
    const abiertos = await pagina.evaluate(() => [...document.querySelectorAll('[data-causal-cuerpo]')].filter((c) => !c.hidden).length);
    assert.equal(abiertos, 0);
});
