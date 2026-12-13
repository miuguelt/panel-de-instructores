const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { spawn } = require('node:child_process');
const { chromium } = require('playwright');

const raiz = path.resolve(__dirname, '..');
const resultados = path.join(raiz, 'test-results');
const base = path.join(resultados, `programacion-e2e-${process.pid}.sqlite`);
let proceso, browser, url;

function resolverPython() {
    if (process.env.PYTHON) return process.env.PYTHON;
    const venvWin = path.join(raiz, 'venv_win', 'Scripts', 'python.exe');
    if (process.platform === 'win32' && fs.existsSync(venvWin)) return venvWin;
    return process.platform === 'win32' ? 'python' : 'python3';
}

async function iniciar() {
    const python = resolverPython();
    proceso = spawn(python, ['-u', '-m', 'tests.servidor_programacion', base], {
        cwd: raiz,
        env: { ...process.env, FLASK_ENV: 'testing', REDIS_URL: '', DATABASE_URL: 'sqlite:///:memory:', LOG_LEVEL: 'ERROR' },
        stdio: ['ignore', 'pipe', 'pipe'], windowsHide: true,
    });
    url = await new Promise((resolve, reject) => {
        let salida = '', errores = '';
        const timer = setTimeout(() => reject(new Error('El servidor de pruebas no inició.')), 20000);
        proceso.stderr.on('data', data => { errores += data.toString(); });
        proceso.once('exit', code => { clearTimeout(timer); reject(new Error(`Servidor terminado (${code}): ${errores.slice(-1500)}`)); });
        proceso.stdout.on('data', data => {
            salida += data.toString();
            const encontrada = salida.match(/URL=(http:\/\/127\.0\.0\.1:\d+)/);
            if (encontrada) { clearTimeout(timer); resolve(encontrada[1]); }
        });
    });
}

async function detener() {
    if (!proceso || proceso.exitCode !== null) return;
    const terminado = new Promise(resolve => {
        const limite = setTimeout(() => {
            try { proceso.kill(); } catch {}
            resolve();
        }, 5000);
        proceso.once('exit', () => { clearTimeout(limite); resolve(); });
    });
    await fetch(`${url}/__pruebas__/detener`, { method: 'POST', signal: AbortSignal.timeout(3000) }).catch(() => {});
    await terminado;
}

async function entrarComo(contexto, instructorId, destino = '/programacion/') {
    const page = await contexto.newPage();
    await page.goto(`${url}/__pruebas__/entrar/${instructorId}?next=${encodeURIComponent(destino)}`);
    await page.waitForLoadState('domcontentloaded');
    return page;
}

async function esperarDisponibilidadTras(page, accion) {
    const [resp] = await Promise.all([
        page.waitForResponse(r => r.url().includes('/programacion/disponibilidad') && r.status() === 200),
        accion(),
    ]);
    return resp.json();
}

test.before(async () => {
    fs.mkdirSync(resultados, { recursive: true });
    await iniciar();
    browser = await chromium.launch({ headless: true, channel: process.env.PANEL_TEST_BROWSER_CHANNEL || 'chromium' });
});

test.after(async () => {
    try {
        if (browser) await Promise.race([browser.close().catch(() => {}), new Promise(r => setTimeout(r, 5000))]);
    } finally {
        await detener();
        for (const ruta of [base, `${base}-wal`, `${base}-shm`]) {
            if (fs.existsSync(ruta)) await fs.promises.rm(ruta, { force: true, maxRetries: 10, retryDelay: 100 });
        }
    }
});

test('las 4 perspectivas, Detalle semanal y Mi equipo no desbordan de 320 a 2560 px', async () => {
    const contexto = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const page = await entrarComo(contexto, 2);

    const vistas = [
        { nombre: 'general', ruta: '/programacion/?vista=mes&perspectiva=general', texto: 'Resumen semanal por programa de formación' },
        { nombre: 'equipos', ruta: '/programacion/?vista=mes&perspectiva=equipos', texto: 'Sistemas' },
        { nombre: 'programas', ruta: '/programacion/?vista=mes&perspectiva=programas', texto: 'Producción agropecuaria' },
        { nombre: 'jornadas', ruta: '/programacion/?vista=mes&perspectiva=jornadas', texto: 'Disponibilidad por jornada' },
        { nombre: 'semana', ruta: '/programacion/?vista=semana&perspectiva=equipos', texto: 'Detalle semanal' },
    ];

    for (const vista of vistas) {
        await page.goto(`${url}${vista.ruta}`);
        await page.waitForLoadState('domcontentloaded');
        assert.match(await page.locator('main, body').first().innerText(), new RegExp(vista.texto));
        if (vista.nombre === 'semana') {
            const competencias = await page.locator('.prg-chip-competencia').allInnerTexts();
            assert.ok(competencias.some(t => t.endsWith('metodologías de desarrollo')), 'El nombre de la competencia debe verse completo');
        }
        for (const ancho of [320, 390, 768, 1440, 1920, 2560]) {
            await page.setViewportSize({ width: ancho, height: 900 });
            const desborde = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
            assert.ok(desborde <= 1, `Desborde horizontal de ${desborde}px en ${vista.nombre} a ${ancho}px`);
            if (ancho === 1440 || (ancho === 320 && vista.nombre === 'general')) {
                await page.screenshot({ path: path.join(resultados, `programacion-${vista.nombre}-${ancho}.png`), fullPage: true });
            }
        }
    }

    // Mi equipo (usuario sin equipo) en todos los anchos.
    for (const ancho of [320, 390, 768, 1440, 1920, 2560]) {
        await page.setViewportSize({ width: ancho, height: 900 });
        if (ancho === 320) await page.goto(`${url}/programacion/equipo`);
        const medidas = await page.evaluate(() => ({
            pagina: document.documentElement.scrollWidth - document.documentElement.clientWidth,
            titulo: document.querySelector('h1') ? document.querySelector('h1').textContent : '',
            programar: document.querySelectorAll('[data-prg-programar], [data-prg-editar], #form-asignacion').length,
        }));
        assert.ok(medidas.pagina <= 1, `Desborde en Mi equipo (sin equipo) de ${medidas.pagina}px a ${ancho}px`);
        assert.match(medidas.titulo, /Aún no perteneces|Mi equipo/);
        assert.equal(medidas.programar, 0);
    }
    await contexto.close();

    // Mi equipo como integrante de Sistemas (vista semanal y mensual, solo lectura).
    const ctxAna = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const pageAna = await entrarComo(ctxAna, 3, '/programacion/equipo');
    assert.match(await pageAna.locator('h1').innerText(), /Equipo Sistemas/);
    assert.equal(await pageAna.locator('[data-prg-programar], [data-prg-editar], #form-asignacion').count(), 0);
    assert.ok((await pageAna.locator('.prg-chip-competencia').allInnerTexts()).some(t => t.endsWith('metodologías de desarrollo')));
    await pageAna.screenshot({ path: path.join(resultados, 'programacion-mi-equipo-1440.png'), fullPage: true });

    await pageAna.goto(`${url}/programacion/equipo?vista=mes`);
    for (const ancho of [320, 390, 768, 1440, 1920, 2560]) {
        await pageAna.setViewportSize({ width: ancho, height: 900 });
        const desborde = await pageAna.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
        assert.ok(desborde <= 1, `Desborde en Mi equipo (mes) de ${desborde}px a ${ancho}px`);
    }
    await ctxAna.close();
});

test('flujo en navegador: selección visual, disponibilidad en vivo, choque, apoyo transversal y 4 estados', async () => {
    const contexto = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const page = await entrarComo(contexto, 2, '/programacion/?vista=mes&perspectiva=equipos');
    const modal = page.locator('#modal-asignacion');

    // 1. Selección visual por arrastre sobre celdas de Eva (id=4) en el cronograma mensual.
    const celdasEva = page.locator('[data-prg-seleccion-celda][data-instructor="4"][data-laborable="1"]');
    const c1 = celdasEva.nth(0);
    const c2 = celdasEva.nth(2);
    await c1.scrollIntoViewIfNeeded();
    const f1 = await c1.getAttribute('data-fecha');
    const f2 = await c2.getAttribute('data-fecha');
    const box1 = await c1.boundingBox();
    const box2 = await c2.boundingBox();
    await page.mouse.move(box1.x + 3, box1.y + 3);
    await page.mouse.down();
    await page.mouse.move(box2.x + 3, box2.y + 3, { steps: 3 });
    assert.ok(await page.locator('.prg-celda--seleccionada').count() >= 2);
    await page.mouse.up();
    await modal.waitFor({ state: 'visible' });
    assert.equal(await page.locator('#prg-instructor').inputValue(), '4');
    assert.equal(await page.locator('#prg-inicio').inputValue(), f1);
    assert.equal(await page.locator('#prg-fin').inputValue(), f2);
    await modal.getByRole('button', { name: 'Cancelar' }).click();
    await modal.waitFor({ state: 'hidden' });

    // Datos reales del chip de Ana para probar bloqueo inmediato y choque.
    const chipAna = page.locator('[data-prg-editar][data-instructor="3"]').first();
    const anaInicio = await chipAna.getAttribute('data-inicio');
    const anaFin = await chipAna.getAttribute('data-fin');

    const abrir = async () => {
        await page.getByRole('button', { name: 'Programar instructor' }).click();
        await modal.waitFor({ state: 'visible' });
    };

    // 2. Estado VACÍO: la validación nativa impide enviar.
    await abrir();
    await modal.getByRole('button', { name: 'Guardar' }).click();
    assert.equal(await modal.isVisible(), true);
    assert.equal(await page.locator('#prg-instructor').evaluate(e => e.validity.valueMissing), true);

    // 3. REINICIO: «Limpiar» restaura el formulario y oculta alertas.
    await page.locator('#prg-instructor').selectOption('5');
    await page.getByText('Un día', { exact: true }).click();
    assert.equal(await page.locator('#prg-fin').isVisible(), false);
    await modal.getByRole('button', { name: 'Limpiar' }).click();
    await page.waitForFunction(() => document.getElementById('prg-fin').offsetParent !== null);
    assert.equal(await page.locator('#prg-instructor').inputValue(), '');

    // 4. Selección de semana S1 y bloqueo inmediato de instructor ocupado en el rango de Ana.
    const s1Chip = modal.locator('[data-prg-semana]').first();
    const s1Inicio = await s1Chip.getAttribute('data-inicio');
    const s1Fin = await s1Chip.getAttribute('data-fin');
    await esperarDisponibilidadTras(page, () => s1Chip.click());
    assert.equal(await s1Chip.getAttribute('aria-pressed'), 'true');
    assert.equal(await page.locator('#prg-inicio').inputValue(), s1Inicio);
    assert.equal(await page.locator('#prg-fin').inputValue(), s1Fin);

    await esperarDisponibilidadTras(page, () => page.locator('#prg-inicio').fill(anaInicio));
    await esperarDisponibilidadTras(page, () => page.locator('#prg-fin').fill(anaFin));
    await page.waitForFunction(() => document.querySelector('#prg-instructor option[value="3"]')?.disabled === true);
    assert.equal(await page.locator('#prg-instructor option[value="3"]').isDisabled(), true);
    assert.match(await page.locator('#prg-instructor option[value="3"]').innerText(), /Ocupado.*PRUEBAS/);
    assert.match(await page.locator('#prg-disponibilidad-resumen').innerText(), /ocupado\(s\)/);

    // 5. Alerta inline al intentar programar choque de Ana en la misma jornada (Mañana).
    await esperarDisponibilidadTras(page, () => modal.locator('input[name="jornada"][value="tarde"]').check());
    await page.locator('#prg-instructor').selectOption('3');
    await esperarDisponibilidadTras(page, () => page.locator('#prg-ficha').selectOption('1'));
    await esperarDisponibilidadTras(page, () => modal.locator('input[name="jornada"][value="manana"]').check());
    await page.waitForFunction(() => document.getElementById('prg-alerta-disponibilidad')?.hidden === false);
    assert.equal(await page.locator('#prg-alerta-disponibilidad').isVisible(), true);
    assert.match(await page.locator('#prg-alerta-disponibilidad').innerText(), /ya está programado/);
    assert.equal(await modal.locator('[data-prg-guardar]').isDisabled(), true);

    // 6. Cruce entre equipos: bloquea técnica y exige confirmación de apoyo transversal sin competencia.
    await esperarDisponibilidadTras(page, () => s1Chip.click());
    await page.waitForFunction(() => document.getElementById('prg-inicio')?.value === document.querySelector('[data-prg-semana]')?.dataset.inicio);
    await page.locator('#prg-instructor').selectOption('5'); // Beto Agrícola en ficha 1 (Sistemas)
    await esperarDisponibilidadTras(page, async () => {
        await page.locator('#prg-competencia').fill('Desarrollar la solución de software');
        await page.locator('#prg-competencia').press('Tab');
    });
    await page.waitForFunction(() => document.getElementById('prg-alerta-disponibilidad')?.textContent.includes('competencias transversales'));
    assert.match(await page.locator('#prg-alerta-disponibilidad').innerText(), /competencias transversales/);
    assert.equal(await modal.locator('[data-prg-guardar]').isDisabled(), true);

    await esperarDisponibilidadTras(page, async () => {
        await page.locator('#prg-competencia').fill('');
        await page.locator('#prg-competencia').press('Tab');
    });
    await page.waitForFunction(() => document.querySelector('[data-prg-apoyo-transversal]')?.hidden === false);
    assert.equal(await modal.locator('[data-prg-apoyo-transversal]').isVisible(), true);
    assert.equal(await modal.locator('[data-prg-guardar]').isDisabled(), true);
    await esperarDisponibilidadTras(page, () => page.locator('#prg-apoyo-transversal').check());
    await page.waitForFunction(() => document.querySelector('[data-prg-guardar]')?.disabled === false);
    assert.equal(await modal.locator('[data-prg-guardar]').isDisabled(), false);

    // 7. Estado INVÁLIDO (422 inline sin perder los datos ingresados).
    await modal.getByRole('button', { name: 'Limpiar' }).click();
    await page.waitForFunction(() => document.getElementById('prg-alerta-disponibilidad').hidden === true);
    await page.locator('#prg-instructor').selectOption('5');
    await page.locator('#prg-ficha').selectOption('2');
    await page.locator('#prg-competencia').fill('Aplicar prácticas de protección ambiental');
    await page.locator('#prg-inicio').fill(s1Fin);
    await esperarDisponibilidadTras(page, () => page.locator('#prg-fin').fill(s1Inicio));
    await page.waitForFunction(() => document.querySelector('[data-prg-guardar]')?.disabled === false);
    const [respInv] = await Promise.all([
        page.waitForResponse(r => r.url().endsWith('/programacion/asignaciones') && r.request().method() === 'POST'),
        modal.getByRole('button', { name: 'Guardar' }).click(),
    ]);
    assert.equal(respInv.status(), 422);
    assert.equal(await modal.isVisible(), true);
    assert.match(await page.locator('#prg-alerta-disponibilidad').innerText(), /anterior a la de inicio/);
    assert.equal(await page.locator('#prg-competencia').inputValue(), 'Aplicar prácticas de protección ambiental');

    // 8. Estado VÁLIDO: guarda y muestra flash + chip en la jornada elegida.
    await esperarDisponibilidadTras(page, () => page.locator('#prg-inicio').fill(s1Inicio));
    await esperarDisponibilidadTras(page, () => page.locator('#prg-fin').fill(s1Fin));
    await esperarDisponibilidadTras(page, () => modal.locator('input[name="jornada"][value="tarde"]').check());
    await page.waitForFunction(() => document.querySelector('[data-prg-guardar]')?.disabled === false);
    await Promise.all([
        page.waitForNavigation({ waitUntil: 'domcontentloaded' }),
        modal.getByRole('button', { name: 'Guardar' }).click(),
    ]);
    assert.match(await page.locator('.flash-messages').innerText(), /Programaste a Beto Agrícola en la ficha 2900002/);
    assert.ok(await page.locator('.prg-chip--tarde').count() >= 1);
    await contexto.close();
});

test('acciones por tramo en navegador: reemplazar instructor y liberar tramo', async () => {
    const contexto = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const page = await entrarComo(contexto, 2, '/programacion/?vista=mes&perspectiva=equipos');
    const modal = page.locator('#modal-asignacion');

    await page.getByRole('button', { name: 'Programar instructor' }).click();
    await modal.waitFor({ state: 'visible' });

    const s1Chip = modal.locator('[data-prg-semana]').nth(0);
    const s2Chip = modal.locator('[data-prg-semana]').nth(1);
    const s1Inicio = await s1Chip.getAttribute('data-inicio');
    const s2Inicio = await s2Chip.getAttribute('data-inicio');
    const s2Fin = await s2Chip.getAttribute('data-fin');

    await page.locator('#prg-instructor').selectOption('4'); // Eva Sistemas
    await page.locator('#prg-ficha').selectOption('3'); // 2900003 (Sistemas)
    await page.locator('#prg-inicio').fill(s1Inicio);
    await page.locator('#prg-fin').fill(s2Fin);
    await esperarDisponibilidadTras(page, () => modal.locator('input[name="jornada"][value="noche"]').check());
    await Promise.all([
        page.waitForNavigation({ waitUntil: 'domcontentloaded' }),
        modal.getByRole('button', { name: 'Guardar' }).click(),
    ]);
    assert.match(await page.locator('.flash-messages').innerText(), /Programaste a Eva Lucía Sistemas/);

    // Reemplazar instructor en S2 por Ana (id=3).
    await page.locator('[data-prg-editar][data-instructor="4"][data-jornada="noche"]').first().click();
    await modal.waitFor({ state: 'visible' });
    await modal.locator('.prg-tramo-edicion summary').click();
    await page.locator('#prg-reemplazo-instructor').selectOption('3');
    await page.locator('#prg-reemplazo-desde').fill(s2Inicio);
    await page.locator('#prg-reemplazo-hasta').fill(s2Fin);
    await Promise.all([
        page.waitForNavigation({ waitUntil: 'domcontentloaded' }),
        modal.locator('[data-prg-reemplazar]').click(),
    ]);
    assert.match(await page.locator('.flash-messages').innerText(), /Reemplazaste el instructor por Ana/);
    assert.ok(await page.locator('[data-prg-editar][data-instructor="3"][data-jornada="noche"]').count() >= 1);
    assert.ok(await page.locator('[data-prg-editar][data-instructor="4"][data-jornada="noche"]').count() >= 1);

    // Liberar tramo S1 de Eva.
    await page.locator('[data-prg-editar][data-instructor="4"][data-jornada="noche"]').first().click();
    await modal.waitFor({ state: 'visible' });
    await modal.locator('.prg-tramo-edicion summary').click();
    await Promise.all([
        page.waitForNavigation({ waitUntil: 'domcontentloaded' }),
        modal.locator('[data-prg-liberar]').click(),
    ]);
    assert.match(await page.locator('.flash-messages').innerText(), /Liberaste/);
    assert.equal(await page.locator('[data-prg-editar][data-instructor="4"][data-jornada="noche"]').count(), 0);
    await contexto.close();
});
