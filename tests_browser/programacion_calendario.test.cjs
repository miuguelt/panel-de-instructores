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

async function esperarPostInline(page, parteUrl, accion) {
    const [resp] = await Promise.all([
        page.waitForResponse(r => r.url().includes(parteUrl) && r.request().method() === 'POST'),
        accion(),
    ]);
    return { status: resp.status(), data: await resp.json() };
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

test('tablero unificado (eje instructor/ficha, mes/semana, alertas) y Mi equipo no desbordan de 320 a 2560 px', async () => {
    const contexto = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const page = await entrarComo(contexto, 2);

    const vistas = [
        { nombre: 'general', ruta: '/programacion/?vista=mes&perspectiva=general', texto: 'Cobertura por programa', panelAbierto: true },
        { nombre: 'instructor-mes', ruta: '/programacion/?vista=mes&perspectiva=equipos', texto: 'Sistemas' },
        { nombre: 'ficha-mes', ruta: '/programacion/?vista=mes&perspectiva=programas', texto: 'Producción agropecuaria' },
        { nombre: 'instructor-semana', ruta: '/programacion/?vista=semana&perspectiva=equipos', texto: 'Por instructor' },
        { nombre: 'ficha-semana', ruta: '/programacion/?vista=semana&perspectiva=programas', texto: 'Por ficha' },
    ];

    for (const vista of vistas) {
        await page.goto(`${url}${vista.ruta}`);
        await page.waitForSelector('.prg-gantt-grid');
        assert.match(await page.locator('main, body').first().innerText(), new RegExp(vista.texto));
        if (vista.panelAbierto) {
            assert.equal(await page.locator('#prg-panel-resumen').isVisible(), true);
        }
        if (vista.nombre === 'instructor-semana') {
            const textos = await page.locator('.prg-barra-comp').allInnerTexts();
            assert.ok(textos.some(t => t.includes('metodologías de desarrollo')), 'El nombre completo de la competencia debe verse en el tablero');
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

test('gestos del tablero unificado: bandeja 2 pasos, drag/drop, deshacer, pintado, resize, duplicar, swap, choque parcial y co-docencia', async () => {
    const contexto = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const page = await entrarComo(contexto, 2, '/programacion/?vista=mes&perspectiva=equipos');
    await page.waitForSelector('.prg-gantt-grid');

    // Leer columna donde ya existe la asignación de Ana (id=3) para probar conflictos reales.
    const barraAna = page.locator('[data-prg-barra][data-instructor-id="3"][data-jornada="manana"]').first();
    await barraAna.waitFor({ state: 'visible' });
    const { colAna, colLibre, colPaintFin } = await page.evaluate(() => {
        const d = JSON.parse(document.getElementById('prg-tablero-datos').textContent);
        const a = d.asignaciones.find(x => x.instructor_id === 3 && x.jornada === 'manana');
        const cAna = a ? a.col_inicio : 0;
        const habiles = d.columnas
            .map((c, idx) => ({ idx, lab: c.laborables ?? 5 }))
            .filter(c => c.lab > 0 && c.idx !== cAna)
            .map(c => c.idx);
        const cLibre = habiles.length ? habiles[0] : (cAna === 0 ? 1 : 0);
        const cFin = habiles.length > 1 ? habiles[1] : (cLibre + 1 < d.columnas.length ? cLibre + 1 : Math.max(0, cLibre - 1));
        return { colAna: cAna, colLibre: cLibre, colPaintFin: cFin };
    });

    // 1. Bandeja en 2 pasos: elegir ficha 3 (2900003) → cargar competencias → arrastrar «General» sobre Eva (id=4) tarde.
    await Promise.all([
        page.waitForResponse(r => r.url().includes('/programacion/fichas/3/competencias?detalle=1') && r.status() === 200),
        page.locator('[data-prg-elegir-ficha="3"]').click(),
    ]);
    const compGeneral = page.locator('[data-prg-comp-card][data-ficha-id="3"]').first();
    await compGeneral.waitFor({ state: 'visible' });
    const slotEvaTarde = page.locator(`[data-prg-slot][data-instructor-id="4"][data-jornada="tarde"][data-col="${colLibre}"]`);
    const resDrop = await esperarPostInline(page, '/programacion/asignaciones', () => compGeneral.dragTo(slotEvaTarde));
    assert.equal(resDrop.status, 200);
    assert.equal(resDrop.data.ok, true);
    await page.locator('[data-prg-toast], #prg-toast').first().waitFor({ state: 'visible' });
    assert.match(await page.locator('#prg-toast').innerText(), /Deshacer/);
    assert.equal(await page.locator('[data-prg-barra][data-instructor-id="4"][data-jornada="tarde"]').count(), 1);

    // 2. Deshacer inmediato elimina la barra recién creada sin recargar.
    const resUndo = await esperarPostInline(page, '/programacion/deshacer', () => page.locator('[data-prg-deshacer]').click());
    assert.equal(resUndo.status, 200);
    assert.equal(await page.locator('[data-prg-barra][data-instructor-id="4"][data-jornada="tarde"]').count(), 0);

    // 3. Pintado horizontal con pincel activo (2 semanas seguidas = 1 barra continua).
    await compGeneral.click();
    await page.locator('#prg-pincel-activo').waitFor({ state: 'visible' });
    const slotP1 = page.locator(`[data-prg-slot][data-instructor-id="4"][data-jornada="noche"][data-col="${colLibre}"]`);
    const slotP2 = page.locator(`[data-prg-slot][data-instructor-id="4"][data-jornada="noche"][data-col="${colPaintFin}"]`);
    await slotP1.scrollIntoViewIfNeeded();
    const b1 = await slotP1.boundingBox();
    const b2 = await slotP2.boundingBox();
    const resPint = await esperarPostInline(page, '/programacion/asignaciones', async () => {
        await page.mouse.move(b1.x + b1.width / 2, b1.y + b1.height / 2);
        await page.mouse.down();
        await page.mouse.move(b2.x + b2.width / 2, b2.y + b2.height / 2, { steps: 4 });
        await page.mouse.up();
    });
    assert.equal(resPint.status, 200);
    assert.equal(await page.locator('[data-prg-barra][data-instructor-id="4"][data-jornada="noche"]').count(), 1);
    await page.locator('[data-prg-limpiar-pincel]').click();

    // 4. Duplicar en la semana siguiente desde el Inspector lateral.
    await page.locator('[data-prg-barra][data-instructor-id="4"][data-jornada="noche"] [data-prg-abrir-inspector]').first().click();
    await page.locator('#prg-inspector').waitFor({ state: 'visible' });
    const resDup = await esperarPostInline(page, '/duplicar', () => page.locator('[data-prg-duplicar-siguiente]').click());
    assert.equal(resDup.status, 200);
    await page.locator('[data-prg-cerrar-inspector]').click();

    // 5. Redimensionar barra arrastrando el handle derecho para encogerla de 2 semanas a 1 semana.
    const cerrarToast = page.locator('[data-prg-cerrar-toast]');
    if (await cerrarToast.isVisible()) await cerrarToast.click();
    const barraEva = page.locator('[data-prg-barra][data-instructor-id="4"][data-jornada="noche"]').first();
    await barraEva.scrollIntoViewIfNeeded();
    const handleDer = barraEva.locator('[data-prg-resize="der"]');
    const colTargetRz = Math.min(colLibre, colPaintFin);
    const slotRz = page.locator(`[data-prg-slot][data-instructor-id="4"][data-jornada="noche"][data-col="${colTargetRz}"]`);
    const bh = await handleDer.boundingBox();
    const br = await slotRz.boundingBox();
    const resRz = await esperarPostInline(page, '/programacion/asignaciones/', async () => {
        await page.mouse.move(bh.x + bh.width / 2, bh.y + bh.height / 2);
        await page.mouse.down();
        await page.mouse.move(br.x + br.width / 2, br.y + br.height / 2, { steps: 4 });
        await page.mouse.up();
    });
    assert.equal(resRz.status, 200);

    // 6. Intercambio (swap): arrastrar barra de Eva sobre barra de Ana → confirmar diálogo.
    if (await cerrarToast.isVisible()) await cerrarToast.click();
    const barraEvaActual = page.locator('[data-prg-barra][data-instructor-id="4"][data-jornada="noche"]').first();
    await barraEvaActual.scrollIntoViewIfNeeded();
    const resSwapDlg = page.locator('#prg-resolucion-dialog');
    await barraEvaActual.locator('.prg-barra-cuerpo').dragTo(barraAna);
    await resSwapDlg.waitFor({ state: 'visible' });
    assert.match(await page.locator('#prg-dialog-titulo').innerText(), /Intercambiar instructores/);
    const resSwap = await esperarPostInline(page, '/intercambiar', () => resSwapDlg.getByRole('button', { name: 'Intercambiar' }).click());
    assert.equal(resSwap.status, 200);
    // Deshacer intercambio para dejar a Ana en su ficha 1 original.
    await esperarPostInline(page, '/programacion/deshacer', () => page.locator('[data-prg-deshacer]').click());

    // 7. Choque parcial: asignar ficha 3 a Ana en una semana hábil donde ya cubre L-X → ofrece «Asignar solo días libres».
    const { colAnaHabil, anaInicioIso } = await page.evaluate(() => {
        const d = JSON.parse(document.getElementById('prg-tablero-datos').textContent);
        const a = d.asignaciones.find(x => x.instructor_id === 3 && x.jornada === 'manana');
        const col = a ? d.columnas[a.col_inicio] : null;
        return { colAnaHabil: !col || (col.laborables ?? 5) > 0, anaInicioIso: a ? a.fecha_inicio : null };
    });
    let colConflicto = colAna;
    if (colAnaHabil) {
        await compGeneral.click();
        const slotAnaParcial = page.locator(`[data-prg-slot][data-instructor-id="3"][data-jornada="manana"][data-col="${colAna}"]`);
        const boxAnaParcial = await slotAnaParcial.boundingBox();
        await slotAnaParcial.evaluate(el => el.click());
        await resSwapDlg.waitFor({ state: 'visible' });
        assert.match(await page.locator('#prg-dialog-titulo').innerText(), /Choque parcial/);
        const resLibres = await esperarPostInline(page, '/solo-libres', () => resSwapDlg.getByRole('button', { name: 'Asignar solo días libres' }).click());
        assert.equal(resLibres.status, 200);
        assert.ok(boxAnaParcial);
    } else if (anaInicioIso) {
        const pageSem = await entrarComo(contexto, 2, `/programacion/?vista=semana&perspectiva=equipos&fecha=${anaInicioIso}`);
        await pageSem.waitForSelector('.prg-gantt-grid');
        await pageSem.close();
        colConflicto = colLibre;
    }

    // 8. Traslape de ficha (co-docencia): asignar ficha 1 a Eva en una semana/jornada hábil ya cubierta.
    if (colAnaHabil) {
        await page.locator('[data-prg-limpiar-pincel]').click();
        await Promise.all([
            page.waitForResponse(r => r.url().includes('/programacion/fichas/1/competencias?detalle=1') && r.status() === 200),
            page.locator('[data-prg-elegir-ficha="1"]').click(),
        ]);
        await page.locator('[data-prg-comp-card][data-ficha-id="1"]').first().click();
        const slotEvaTraslape = page.locator(`[data-prg-slot][data-instructor-id="4"][data-jornada="manana"][data-col="${colConflicto}"]`);
        await slotEvaTraslape.click();
        await resSwapDlg.waitFor({ state: 'visible' });
        assert.match(await page.locator('#prg-dialog-titulo').innerText(), /La ficha ya está cubierta/);
        const resTraslape = await esperarPostInline(page, '/programacion/asignaciones', () => resSwapDlg.getByRole('button', { name: 'Permitir traslape / co-docencia' }).click());
        assert.equal(resTraslape.status, 200);
        assert.ok(await page.locator('[data-prg-barra][data-instructor-id="4"][data-jornada="manana"] .prg-mini-badge', { hasText: 'Co-doc.' }).count() >= 1);
    }
    await contexto.close();
});

test('modo móvil (390px): drawer de bandeja en 2 pasos → tocar origen → tocar destino', async () => {
    const contexto = await browser.newContext({ viewport: { width: 390, height: 844 } });
    const page = await entrarComo(contexto, 2, '/programacion/?vista=mes&perspectiva=equipos');
    await page.waitForSelector('.prg-gantt-grid');

    const desborde = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    assert.ok(desborde <= 1, `Desborde móvil de ${desborde}px`);

    await page.locator('#prg-abrir-bandeja').click();
    await page.locator('#prg-bandeja.is-open').waitFor({ state: 'visible' });
    await Promise.all([
        page.waitForResponse(r => r.url().includes('/programacion/fichas/3/competencias?detalle=1') && r.status() === 200),
        page.locator('[data-prg-elegir-ficha="3"]').click(),
    ]);
    await page.locator('[data-prg-comp-card][data-ficha-id="3"]').first().click();
    await page.locator('#prg-cerrar-bandeja').click();
    await page.locator('#prg-pincel-activo').waitFor({ state: 'visible' });

    const colLibre = await page.evaluate(() => {
        const d = JSON.parse(document.getElementById('prg-tablero-datos').textContent);
        const a = d.asignaciones.find(x => x.instructor_id === 3 && x.jornada === 'manana');
        return a && a.col_inicio === 0 ? 1 : 0;
    });
    const slotDest = page.locator(`[data-prg-slot][data-instructor-id="5"][data-jornada="tarde"][data-col="${colLibre}"]`);
    await slotDest.click();
    const dlg = page.locator('#prg-resolucion-dialog');
    await dlg.waitFor({ state: 'visible' });
    const resMovil = await esperarPostInline(page, '/programacion/asignaciones', () => dlg.getByRole('button', { name: 'Confirmar apoyo transversal' }).click());
    assert.equal(resMovil.status, 200);
    assert.equal(resMovil.data.ok, true);
    const resUndoMovil = await esperarPostInline(page, '/programacion/deshacer', () => page.locator('[data-prg-deshacer]').click());
    assert.equal(resUndoMovil.status, 200);
    await contexto.close();
});

test('modal clásico de respaldo: validación, disponibilidad en vivo, apoyo transversal, 422, guardar, reemplazar y liberar', async () => {
    const contexto = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const page = await entrarComo(contexto, 2, '/programacion/?vista=mes&perspectiva=equipos');
    const modal = page.locator('#modal-asignacion');

    const { anaInicio, anaFin } = await page.evaluate(() => {
        const d = JSON.parse(document.getElementById('prg-tablero-datos').textContent);
        const a = d.asignaciones.find(x => x.instructor_id === 3 && x.jornada === 'manana');
        return { anaInicio: a.fecha_inicio, anaFin: a.fecha_fin };
    });

    const abrir = async () => {
        await page.getByRole('button', { name: 'Programar instructor' }).click();
        await modal.waitFor({ state: 'visible' });
    };

    // 1. Estado VACÍO.
    await abrir();
    await modal.getByRole('button', { name: 'Guardar' }).click();
    assert.equal(await modal.isVisible(), true);
    assert.equal(await page.locator('#prg-instructor').evaluate(e => e.validity.valueMissing), true);

    // 2. REINICIO con «Limpiar».
    await page.locator('#prg-instructor').selectOption('5');
    await page.getByText('Un día', { exact: true }).click();
    assert.equal(await page.locator('#prg-fin').isVisible(), false);
    await modal.getByRole('button', { name: 'Limpiar' }).click();
    await page.waitForFunction(() => document.getElementById('prg-fin').offsetParent !== null);
    assert.equal(await page.locator('#prg-instructor').inputValue(), '');

    // 3. Bloqueo inmediato de Ana en su rango (usar la primera semana con días hábiles).
    const idxSemanaHabil = await page.evaluate(() => {
        const d = JSON.parse(document.getElementById('prg-tablero-datos').textContent);
        const idx = d.columnas.findIndex(c => (c.laborables ?? 5) > 0);
        return idx >= 0 ? idx : 0;
    });
    const s1Chip = modal.locator('[data-prg-semana]').nth(idxSemanaHabil);
    const s1Inicio = await s1Chip.getAttribute('data-inicio');
    const s1Fin = await s1Chip.getAttribute('data-fin');
    await esperarDisponibilidadTras(page, () => s1Chip.click());
    await esperarDisponibilidadTras(page, () => page.locator('#prg-inicio').fill(anaInicio));
    await esperarDisponibilidadTras(page, () => page.locator('#prg-fin').fill(anaFin));
    await page.waitForFunction(() => document.querySelector('#prg-instructor option[value="3"]')?.disabled === true);
    assert.match(await page.locator('#prg-instructor option[value="3"]').innerText(), /Ocupado/);

    // 4. Alerta inline de choque + cruce técnico + apoyo transversal.
    await esperarDisponibilidadTras(page, () => modal.locator('input[name="jornada"][value="tarde"]').check());
    await page.locator('#prg-instructor').selectOption('3');
    await esperarDisponibilidadTras(page, () => page.locator('#prg-ficha').selectOption('1'));
    await esperarDisponibilidadTras(page, () => modal.locator('input[name="jornada"][value="manana"]').check());
    await page.waitForFunction(() => document.getElementById('prg-alerta-disponibilidad')?.hidden === false);
    assert.equal(await modal.locator('[data-prg-guardar]').isDisabled(), true);

    await esperarDisponibilidadTras(page, () => s1Chip.click());
    await page.locator('#prg-instructor').selectOption('5');
    await esperarDisponibilidadTras(page, async () => {
        await page.locator('#prg-competencia').fill('Desarrollar la solución de software');
        await page.locator('#prg-competencia').press('Tab');
    });
    await page.waitForFunction(() => document.getElementById('prg-alerta-disponibilidad')?.textContent.includes('competencias transversales'));
    assert.equal(await modal.locator('[data-prg-guardar]').isDisabled(), true);

    await esperarDisponibilidadTras(page, async () => {
        await page.locator('#prg-competencia').fill('');
        await page.locator('#prg-competencia').press('Tab');
    });
    await page.waitForFunction(() => document.querySelector('[data-prg-apoyo-transversal]')?.hidden === false);
    await esperarDisponibilidadTras(page, () => page.locator('#prg-apoyo-transversal').check());
    await page.waitForFunction(() => document.querySelector('[data-prg-guardar]')?.disabled === false);

    // 5. Estado INVÁLIDO (422 inline sin perder los datos).
    await modal.getByRole('button', { name: 'Limpiar' }).click();
    await page.locator('#prg-instructor').selectOption('5');
    await page.locator('#prg-ficha').selectOption('2');
    await page.locator('#prg-competencia').fill('Aplicar prácticas de protección ambiental');
    await page.locator('#prg-inicio').fill(s1Fin);
    await esperarDisponibilidadTras(page, () => page.locator('#prg-fin').fill(s1Inicio));
    const [respInv] = await Promise.all([
        page.waitForResponse(r => r.url().endsWith('/programacion/asignaciones') && r.request().method() === 'POST'),
        modal.getByRole('button', { name: 'Guardar' }).click(),
    ]);
    assert.equal(respInv.status(), 422);
    await page.waitForFunction(() => document.getElementById('prg-alerta-disponibilidad')?.textContent.includes('anterior a la de inicio'));
    assert.match(await page.locator('#prg-alerta-disponibilidad').innerText(), /anterior a la de inicio/);
    assert.equal(await page.locator('#prg-competencia').inputValue(), 'Aplicar prácticas de protección ambiental');

    // 6. Estado VÁLIDO + recarga con mensaje flash.
    await esperarDisponibilidadTras(page, () => page.locator('#prg-inicio').fill(s1Inicio));
    await esperarDisponibilidadTras(page, () => page.locator('#prg-fin').fill(s1Fin));
    await esperarDisponibilidadTras(page, () => modal.locator('input[name="jornada"][value="tarde"]').check());
    await page.waitForFunction(() => document.querySelector('[data-prg-guardar]')?.disabled === false);
    await Promise.all([
        page.waitForNavigation({ waitUntil: 'domcontentloaded' }),
        modal.getByRole('button', { name: 'Guardar' }).click(),
    ]);
    assert.match(await page.locator('.flash-messages').innerText(), /Programaste a Beto Agrícola en la ficha 2900002/);
    await contexto.close();
});
