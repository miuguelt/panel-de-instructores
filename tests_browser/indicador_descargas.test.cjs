/**
 * Verificación en Chromium: una exportación que termina en descarga no deja
 * la pantalla bloqueada con "Cargando la aplicación".
 */
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { spawn } = require('node:child_process');
const { chromium } = require('playwright');

const raiz = path.resolve(__dirname, '..');
let proceso, navegador, contexto, origen, temporal;
let salida = '';

test.before(async () => {
    temporal = fs.mkdtempSync(path.join(os.tmpdir(), 'adso-indicador-descargas-'));
    const local = path.join(raiz, 'venv_win', 'Scripts', 'python.exe');
    const python = process.env.PYTHON || (fs.existsSync(local) ? local : process.platform === 'win32' ? 'python' : 'python3');
    proceso = spawn(python, ['-m', 'tests.servidor_cargas_e2e', temporal], {
        cwd: raiz, stdio: ['ignore', 'pipe', 'pipe'], env: { ...process.env, PYTHONUNBUFFERED: '1' },
    });
    origen = await new Promise((resolve, reject) => {
        const limite = setTimeout(() => reject(new Error('El servidor de pruebas no inició.\n' + salida)), 25000);
        proceso.once('error', error => { clearTimeout(limite); reject(error); });
        proceso.once('exit', codigo => { clearTimeout(limite); reject(new Error(`El servidor terminó (${codigo}).\n${salida}`)); });
        proceso.stderr.on('data', datos => { salida += datos.toString(); });
        proceso.stdout.on('data', datos => {
            salida += datos.toString();
            const coincidencia = salida.match(/URL=(http:\/\/127\.0\.0\.1:\d+)/);
            if (coincidencia) { clearTimeout(limite); resolve(coincidencia[1]); }
        });
    });
    navegador = await chromium.launch({ headless: true });
    contexto = await navegador.newContext({ acceptDownloads: true });
});

test.after(async () => {
    if (contexto && origen) await contexto.request.post(origen + '/__pruebas__/detener').catch(() => {});
    await navegador?.close();
    if (proceso && proceso.exitCode === null) {
        await new Promise(resolve => {
            const limite = setTimeout(() => { proceso.kill(); resolve(); }, 5000);
            proceso.once('exit', () => { clearTimeout(limite); resolve(); });
        });
    }
    if (temporal) {
        const destino = path.resolve(temporal);
        assert.equal(path.dirname(destino), path.resolve(os.tmpdir()));
        assert.ok(path.basename(destino).startsWith('adso-indicador-descargas-'));
        fs.rmSync(destino, { recursive: true, force: true });
    }
});

async function abrirAsistencia() {
    const page = await contexto.newPage();
    await page.route('**/*', route => new URL(route.request().url()).origin === origen ? route.continue() : route.abort());
    await page.goto(origen + '/__pruebas__/ingresar');
    await page.request.post(origen + '/__pruebas__/sembrar-asistencia');
    await page.goto(origen + '/instructor/fichas/1/asistencia');
    await page.waitForFunction(() => window.ADSO_CARGA && document.getElementById('app-loading-overlay').hidden);
    return page;
}

const indicadorVisible = page => page.evaluate(() => !document.getElementById('app-loading-overlay').hidden);

test('el formulario de exportar está marcado como descarga', async () => {
    const page = await abrirAsistencia();
    const formulario = page.locator('form[action*="reporte-asistencia"]');
    assert.equal(await formulario.getAttribute('data-descarga'), '');
    const descarga = page.waitForEvent('download');
    await formulario.locator('button[type="submit"]').click();
    await descarga;
    await page.waitForTimeout(1500);
    assert.equal(await indicadorVisible(page), false);
    await page.close();
});

test('una descarga lenta sin marca libera el indicador al llegar el archivo', async () => {
    const page = await abrirAsistencia();
    // Simulate a template that forgot data-descarga and a slow report.
    await page.evaluate(() => document.querySelector('form[action*="reporte-asistencia"]').removeAttribute('data-descarga'));
    await page.route('**/reporte-asistencia**', async route => {
        await new Promise(resolve => setTimeout(resolve, 2000));
        await route.continue();
    });

    const descarga = page.waitForEvent('download');
    // requestSubmit does not wait for the navigation like locator.click().
    await page.evaluate(() => document.querySelector('form[action*="reporte-asistencia"]').requestSubmit());
    await page.waitForTimeout(1200);
    assert.equal(await indicadorVisible(page), true, 'mientras se genera el reporte el indicador avisa');

    await descarga;
    await page.waitForFunction(() => document.getElementById('app-loading-overlay').hidden, null, { timeout: 3000 });
    assert.equal(await page.evaluate(() => document.body.getAttribute('aria-busy')), 'false');
    await page.close();
});

test('los iconos no se vuelven a crear en cada redibujado', async () => {
    const page = await abrirAsistencia();
    const resultado = await page.evaluate(() => {
        const antes = document.querySelector('svg[data-lucide]');
        const nuevo = document.createElement('i');
        nuevo.setAttribute('data-lucide', 'check');
        document.body.appendChild(nuevo);
        window.ADSO_ICONOS.dibujar();
        return {
            conservado: document.contains(antes),
            pendientes: document.querySelectorAll('[data-lucide]:not(svg), [data-lucide-pendiente]').length,
            dibujado: document.body.lastElementChild.tagName.toLowerCase(),
        };
    });
    assert.deepEqual(resultado, { conservado: true, pendientes: 0, dibujado: 'svg' });
    await page.close();
});
