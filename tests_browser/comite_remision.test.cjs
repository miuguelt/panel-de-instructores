/**
 * Verificación en Chromium del asistente de remisión a comité: pegar un
 * pantallazo desde el portapapeles, selección masiva y campos de cumplimiento.
 */
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require('playwright');

const script = fs.readFileSync(path.resolve(__dirname, '../app/static/js/comite_remision.js'), 'utf8');
let navegador, pagina;

const HTML = `<!DOCTYPE html><html lang="es"><body>
<form data-pegar-pantallazo>
  <div data-zona-pegado tabindex="0" role="button">Pegue aquí</div>
  <input type="file" name="imagen" accept="image/*" data-entrada-imagen hidden>
  <img data-vista-previa hidden alt="Vista previa">
  <input name="descripcion">
</form>
<form id="masivo"><button type="submit" data-remitir-seleccion><span data-texto-seleccion></span></button></form>
<input type="checkbox" data-seleccion-comite form="masivo" id="a1">
<input type="checkbox" data-seleccion-comite form="masivo" id="a2">
<form data-comite-decision>
  <select name="decision"><option value="cancelacion">Cancelación</option>
    <option value="plan_concertado">Plan concertado</option></select>
  <div data-solo-cumplimiento><textarea name="condiciones"></textarea><input type="date" name="fecha_limite"></div>
</form>
</body></html>`;

test.before(async () => {
    navegador = await chromium.launch({ headless: true });
    pagina = await navegador.newPage();
    await pagina.setContent(HTML);
    await pagina.addScriptTag({ content: script });
});

test.after(async () => { await navegador?.close(); });

test('pegar un pantallazo lo asigna al campo y muestra la vista previa', async () => {
    const resultado = await pagina.evaluate(async () => {
        const lienzo = document.createElement('canvas');
        lienzo.width = 4; lienzo.height = 4;
        const blob = await new Promise((r) => lienzo.toBlob(r, 'image/png'));
        const datos = new DataTransfer();
        datos.items.add(new File([blob], 'image.png', { type: 'image/png' }));
        document.dispatchEvent(new ClipboardEvent('paste', { clipboardData: datos, bubbles: true, cancelable: true }));
        const entrada = document.querySelector('[data-entrada-imagen]');
        return {
            archivos: entrada.files.length,
            nombre: entrada.files[0] && entrada.files[0].name,
            vista: !document.querySelector('[data-vista-previa]').hidden,
            foco: document.activeElement && document.activeElement.name,
        };
    });
    assert.equal(resultado.archivos, 1);
    assert.match(resultado.nombre, /^pantallazo-.*\.png$/);
    assert.equal(resultado.vista, true);
    assert.equal(resultado.foco, 'descripcion');
});

test('la selección masiva habilita el botón y actualiza su texto', async () => {
    const boton = pagina.locator('[data-remitir-seleccion]');
    assert.equal(await boton.isDisabled(), true);
    assert.equal(await boton.getAttribute('aria-disabled'), 'true');
    await pagina.check('#a1');
    await pagina.check('#a2');
    assert.equal(await boton.isDisabled(), false);
    assert.equal(await pagina.textContent('[data-texto-seleccion]'), 'Enviar 2 aprendices a comité (informe masivo)');
});

test('las condiciones de salida solo se piden con decisiones de cumplimiento', async () => {
    const bloque = pagina.locator('[data-solo-cumplimiento]');
    assert.equal(await bloque.isHidden(), true);
    await pagina.selectOption('select[name="decision"]', 'plan_concertado');
    assert.equal(await bloque.isVisible(), true);
    assert.equal(await pagina.locator('textarea[name="condiciones"]').evaluate((c) => c.required), true);
});
