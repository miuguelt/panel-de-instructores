const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const http = require('node:http');
const path = require('node:path');
const { execFileSync } = require('node:child_process');
const { chromium } = require('playwright');

const raiz = path.resolve(__dirname, '..');
const python = process.env.PYTHON || (process.platform === 'win32'
    ? path.join(raiz, 'venv_win', 'Scripts', 'python.exe')
    : 'python3');

const MIME = {
    '.css': 'text/css; charset=utf-8',
    '.js': 'application/javascript; charset=utf-8',
    '.json': 'application/json; charset=utf-8',
    '.svg': 'image/svg+xml',
};

function renderizarVistas() {
    const script = `
import datetime, json, tempfile
from app import create_app, db
from app.models import ConfiguracionAlertas, ConfiguracionAlertasComite, ConfiguracionAseo, ConfiguracionRanking, Ficha, Instructor

tmp = tempfile.TemporaryDirectory()
app = create_app({
    'TESTING': True,
    'SQLALCHEMY_DATABASE_URI': 'sqlite:///:memory:',
    'SQLALCHEMY_ENGINE_OPTIONS': {},
    'UPLOAD_FOLDER': tmp.name,
    'WTF_CSRF_ENABLED': False,
    'RATELIMIT_ENABLED': False,
})
with app.app_context():
    db.create_all()
    inst = Instructor(nombre='Miguel Torres Rodríguez', correo='menu-ui@sena.edu.co', rol='admin')
    inst.set_password('clave-segura')
    db.session.add(inst)
    db.session.flush()
    ficha = Ficha(
        codigo='3065432',
        codigo_ficha='3065432',
        nombre_programa='Tecnólogo en Análisis y Desarrollo de Software (ADSO)',
        instructor_id=inst.id,
        fecha_inicio=datetime.date.today() - datetime.timedelta(days=30),
        fecha_fin=datetime.date.today() + datetime.timedelta(days=330),
    )
    db.session.add(ficha)
    db.session.flush()
    db.session.add_all([
        ConfiguracionAlertas(ficha_id=ficha.id),
        ConfiguracionAlertasComite(ficha_id=ficha.id),
        ConfiguracionRanking(ficha_id=ficha.id),
        ConfiguracionAseo(ficha_id=ficha.id),
    ])
    db.session.commit()
    client = app.test_client()
    with client.session_transaction() as sesion:
        sesion['_user_id'] = str(inst.id)
        sesion['_fresh'] = True
    print(json.dumps({
        'tareas': client.get(f'/instructor/fichas/{ficha.id}/tareas').get_data(as_text=True),
        'ranking': client.get(f'/instructor/fichas/{ficha.id}/ranking').get_data(as_text=True),
    }))
`;
    return JSON.parse(execFileSync(python, ['-c', script], { cwd: raiz, encoding: 'utf8', maxBuffer: 20 * 1024 * 1024 }));
}

let servidor, browser, baseUrl, vistas;

test.before(async () => {
    vistas = renderizarVistas();
    servidor = http.createServer((req, res) => {
        const ruta = (req.url || '/').split('?')[0];
        if (ruta.startsWith('/static/')) {
            const archivo = path.join(raiz, 'app', 'static', ruta.slice('/static/'.length));
            if (fs.existsSync(archivo) && fs.statSync(archivo).isFile()) {
                res.writeHead(200, { 'Content-Type': MIME[path.extname(archivo)] || 'application/octet-stream' });
                fs.createReadStream(archivo).pipe(res);
                return;
            }
        }
        res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
        res.end(ruta === '/ranking' ? vistas.ranking : vistas.tareas);
    });
    await new Promise(resolve => servidor.listen(0, '127.0.0.1', resolve));
    baseUrl = `http://127.0.0.1:${servidor.address().port}`;
    browser = await chromium.launch({ headless: true, channel: process.env.PANEL_TEST_BROWSER_CHANNEL || 'chromium' });
});

test.after(async () => {
    if (browser) await browser.close();
    if (servidor) await new Promise(resolve => servidor.close(resolve));
});

test('menú principal en una sola fila en escritorio (>= 1280 px) y sin desbordamiento de 320 a 2560 px', async () => {
    for (const width of [320, 390, 768, 1024, 1280, 1440, 1920, 2560]) {
        const page = await browser.newPage({ viewport: { width, height: 900 } });
        const errores = [];
        page.on('pageerror', err => errores.push(err.message));
        await page.goto(`${baseUrl}/tareas`, { waitUntil: 'networkidle' });

        const estado = await page.evaluate(() => {
            const rect = sel => {
                const el = document.querySelector(sel);
                return el ? el.getBoundingClientRect() : null;
            };
            const nav = document.querySelector('.ficha-nav');
            const navCs = getComputedStyle(nav);
            const items = [...document.querySelectorAll('.ficha-nav a, .ficha-nav-more')];
            return {
                overflow: document.documentElement.scrollWidth > window.innerWidth,
                brand: rect('.nav-brand'),
                primary: rect('.nav-primary'),
                user: rect('.nav-user'),
                fichaMask: navCs.maskImage || navCs.webkitMaskImage,
                alturasFicha: [...new Set(items.map(el => Math.round(el.getBoundingClientRect().height)))],
                unrenderedIcons: document.querySelectorAll('header i[data-lucide]').length,
            };
        });

        assert.deepEqual(errores, [], `Errores JS en ${width}px`);
        assert.equal(estado.overflow, false, `Sin desbordamiento horizontal en ${width}px`);
        assert.equal(estado.unrenderedIcons, 0, `Todos los iconos del menú hidratados en ${width}px`);
        assert.equal(estado.fichaMask, 'none', `Sin mask-image recortando «Más módulos» en ${width}px`);
        for (const h of estado.alturasFicha) {
            assert.ok(h >= 44, `Altura táctil mínima de 44 px en barra de ficha (${width}px: ${h}px)`);
        }

        if (width >= 1280) {
            const yBrand = Math.round(estado.brand.top + estado.brand.height / 2);
            const yPrimary = Math.round(estado.primary.top + estado.primary.height / 2);
            const yUser = Math.round(estado.user.top + estado.user.height / 2);
            assert.ok(Math.abs(yBrand - yPrimary) <= 8, `${width}px: marca y enlaces deben compartir fila`);
            assert.ok(Math.abs(yBrand - yUser) <= 8, `${width}px: marca y usuario deben compartir fila`);
        }

        await page.close();
    }
});

test('popovers del menú abren dentro del viewport, sincronizan aria-expanded y cambian tema', async () => {
    const page = await browser.newPage({ viewport: { width: 390, height: 800 } });
    await page.goto(`${baseUrl}/ranking`, { waitUntil: 'networkidle' });

    const btnUser = page.locator('.nav-user-trigger');
    assert.equal(await btnUser.getAttribute('aria-expanded'), 'false');
    await btnUser.click();
    await page.locator('#nav-user-menu').waitFor({ state: 'visible' });
    await page.waitForFunction(() => document.querySelector('.nav-user-trigger')?.getAttribute('aria-expanded') === 'true');
    assert.equal(await btnUser.getAttribute('aria-expanded'), 'true');

    const rectUser = await page.locator('#nav-user-menu').evaluate(el => {
        const r = el.getBoundingClientRect();
        return { x: r.x, right: r.right, y: r.y, bottom: r.bottom, vw: window.innerWidth, vh: window.innerHeight };
    });
    assert.ok(rectUser.x >= 0 && rectUser.right <= rectUser.vw);
    assert.ok(rectUser.y >= 0 && rectUser.bottom <= rectUser.vh);

    // Selección directa de tema Océano desde el menú de usuario
    await page.locator('[data-theme-option="ocean"]').click();
    assert.equal(await page.locator('html').getAttribute('data-theme'), 'ocean');
    assert.equal(await page.locator('#nav-theme-active-badge').textContent(), 'Océano');
    assert.equal(await page.locator('[data-theme-option="ocean"]').getAttribute('aria-pressed'), 'true');

    await page.keyboard.press('Escape');
    await page.locator('#nav-user-menu').waitFor({ state: 'hidden' });
    await page.waitForFunction(() => document.querySelector('.nav-user-trigger')?.getAttribute('aria-expanded') === 'false');
    assert.equal(await btnUser.getAttribute('aria-expanded'), 'false');

    // Abrir «Más módulos» y comprobar visibilidad dentro de pantalla
    const btnMas = page.locator('.ficha-nav-more');
    await btnMas.click();
    await page.locator('#ficha-nav-mas').waitFor({ state: 'visible' });
    await page.waitForFunction(() => document.querySelector('.ficha-nav-more')?.getAttribute('aria-expanded') === 'true');
    assert.equal(await btnMas.getAttribute('aria-expanded'), 'true');
    const rectMas = await page.locator('#ficha-nav-mas').evaluate(el => {
        const r = el.getBoundingClientRect();
        return { x: r.x, right: r.right, y: r.y, bottom: r.bottom, vw: window.innerWidth, vh: window.innerHeight };
    });
    assert.ok(rectMas.x >= 0 && rectMas.right <= rectMas.vw);
    assert.ok(rectMas.y >= 0 && rectMas.bottom <= rectMas.vh);

    // Contraste de enlace activo en tema Océano (modo oscuro)
    const colorActivo = await page.locator('.ficha-nav-item.is-active').evaluate(el => getComputedStyle(el).color);
    assert.equal(colorActivo, 'rgb(125, 211, 252)');

    await page.close();
});
