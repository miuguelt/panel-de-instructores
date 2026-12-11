/* Runtime común de base.html: toasts, barra de progreso HTMX, temas e iconos Lucide */
(function() {
    function inicializarUIBase() {
        const toasts = document.querySelectorAll('.flash-messages .alert:not([data-toast-init])');
        toasts.forEach((toast, index) => {
            toast.setAttribute('data-toast-init', 'true');
            setTimeout(() => {
                if (document.body.contains(toast)) {
                    toast.classList.add('is-closing');
                    setTimeout(() => toast.remove(), 300);
                }
            }, 4000 + (index * 500));
        });
    }
    document.addEventListener('DOMContentLoaded', inicializarUIBase);
    document.addEventListener('htmx:load', inicializarUIBase);

    (function inicializarBarraProgreso() {
        const bar = document.getElementById('app-progress-bar');
        if (!bar) return;

        function iniciarProgreso() {
            bar.classList.remove('is-finishing');
            bar.classList.add('is-loading');
        }

        function terminarProgreso() {
            bar.classList.remove('is-loading');
            bar.classList.add('is-finishing');
            setTimeout(() => {
                bar.classList.remove('is-finishing');
            }, 200);
        }

        function debeIniciarProgresoHtmx(e) {
            const el = e.detail?.elt || e.target;
            if (!el || typeof el.getAttribute !== 'function') return true;
            if (el.hasAttribute('data-no-loading') || el.hasAttribute('hx-indicator')) return false;
            const trigger = el.getAttribute('hx-trigger') || '';
            if (/\bevery\b/i.test(trigger)) return false;
            if (typeof el.closest === 'function') {
                if (el.closest('[data-no-loading], [hx-indicator], [hx-trigger*="every"]')) return false;
            }
            return true;
        }

        document.addEventListener('htmx:beforeRequest', function(e) {
            if (debeIniciarProgresoHtmx(e)) iniciarProgreso();
        });
        document.addEventListener('htmx:afterOnLoad', terminarProgreso);
        document.addEventListener('htmx:requestError', function() {
            bar.classList.remove('is-loading', 'is-finishing');
        });

        document.addEventListener('htmx:configRequest', function(e) {
            if (document.hidden) {
                const el = e.detail?.elt;
                const trigger = el?.getAttribute?.('hx-trigger') || '';
                if (/\bevery\b/i.test(trigger)) e.preventDefault();
            }
        });

        document.addEventListener('click', function(e) {
            const a = e.target.closest('a');
            if (!a || !a.href) return;
            if (a.origin !== window.location.origin || a.hasAttribute('download') || a.target === '_blank') return;
            const rawHref = a.getAttribute('href') || '';
            if (rawHref.startsWith('#') || /^(?:javascript|data|vbscript):/i.test(rawHref)) return;
            if (a.hasAttribute('data-descarga') || a.hasAttribute('data-no-loading')) return;
            if (a.href.includes('/descargar') || a.href.includes('/logout') || a.href.includes('/exportar') || a.href.includes('/plantilla')) return;
            iniciarProgreso();
        }, { passive: true });

        function leerMarcaDescarga() {
            const par = document.cookie.split(';').map((p) => p.trim()).find((p) => p.startsWith('app_descarga='));
            return par ? par.slice('app_descarga='.length) : '';
        }

        // beforeunload also fires for responses that end in a download, which
        // never unload the page: watch the download cookie for a while.
        let vigilanciaDescarga = null;
        function vigilarDescarga() {
            clearTimeout(vigilanciaDescarga);
            const marca = leerMarcaDescarga();
            const limite = Date.now() + 30000;
            (function revisar() {
                if (leerMarcaDescarga() !== marca || Date.now() > limite) {
                    vigilanciaDescarga = null;
                    terminarProgreso();
                    return;
                }
                vigilanciaDescarga = setTimeout(revisar, 400);
            })();
        }

        window.addEventListener('beforeunload', function() {
            iniciarProgreso();
            vigilarDescarga();
        });
        window.addEventListener('pagehide', function() { clearTimeout(vigilanciaDescarga); });
        // A download never unloads the page; loading-indicator.js detects it
        // through the server cookie. Coming back from bfcache also resets.
        document.addEventListener('app:descarga-iniciada', terminarProgreso);
        window.addEventListener('pageshow', function() {
            bar.classList.remove('is-loading', 'is-finishing');
        });
    })();

    const ADSO_THEMES = ['sena', 'elegant', 'ocean'];
    const ADSO_THEME_NAMES = {
        sena: 'Esmeralda',
        elegant: 'Zafiro',
        ocean: 'Océano'
    };
    const ADSO_THEME_COLORS = {
        sena: '#10522B',
        elegant: '#153270',
        ocean: '#07111C'
    };

    function normalizarTema(themeName) {
        if (themeName === 'light' || themeName === 'elegant') return 'elegant';
        if (themeName === 'dark' || themeName === 'ocean' || themeName === 'noche') return 'ocean';
        return 'sena';
    }

    function actualizarEtiquetaTema(themeName) {
        const tema = normalizarTema(themeName);
        const nombre = ADSO_THEME_NAMES[tema] || 'Esmeralda';
        const metaTheme = document.querySelector('meta[name="theme-color"]');
        if (metaTheme) metaTheme.setAttribute('content', ADSO_THEME_COLORS[tema] || '#10522B');
        const boton = document.querySelector('.theme-toggle-btn, .theme-float-single-btn');
        if (boton) {
            boton.setAttribute('title', 'Cambiar tema de interfaz. Tema actual: ' + nombre);
            boton.setAttribute('aria-label', 'Cambiar tema de interfaz');
        }
        const insignia = document.getElementById('nav-theme-active-badge');
        if (insignia) insignia.textContent = nombre;
        document.querySelectorAll('[data-theme-option]').forEach(function(el) {
            const activo = el.getAttribute('data-theme-option') === tema;
            el.classList.toggle('is-active', activo);
            el.setAttribute('aria-pressed', activo ? 'true' : 'false');
        });
        const estado = document.getElementById('theme-float-status');
        if (estado) estado.textContent = 'Estilo ' + nombre + ' activo.';
    }

    function setTheme(themeName) {
        const tema = normalizarTema(themeName);
        document.documentElement.setAttribute('data-theme', tema);
        try { localStorage.setItem('app-theme', tema); } catch (_) { /* El estilo sigue activo sin almacenamiento local. */ }
        document.querySelectorAll('.theme-float-dot, .theme-dot').forEach(function(el) {
            el.classList.toggle('is-active', el.dataset.themeBtn === tema);
        });
        actualizarEtiquetaTema(tema);
    }

    function toggleTheme() {
        const current = normalizarTema(document.documentElement.getAttribute('data-theme'));
        const nextIdx = (ADSO_THEMES.indexOf(current) + 1) % ADSO_THEMES.length;
        setTheme(ADSO_THEMES[nextIdx]);
    }

    window.ADSO_THEMES = ADSO_THEMES;
    window.normalizarTema = normalizarTema;
    window.actualizarEtiquetaTema = actualizarEtiquetaTema;
    window.setTheme = setTheme;
    window.toggleTheme = toggleTheme;

    function aplicarTemaInicial() {
        let t = document.documentElement.getAttribute('data-theme') || 'sena';
        try { t = localStorage.getItem('app-theme') || t; } catch (_) { /* El navegador puede bloquear el almacenamiento local. */ }
        t = normalizarTema(t);
        if (document.documentElement.getAttribute('data-theme') !== t) {
            document.documentElement.setAttribute('data-theme', t);
        }
        document.querySelectorAll('.theme-float-dot, .theme-dot').forEach(function(el) {
            if (el.dataset.themeBtn === t) el.classList.add('is-active');
        });
        actualizarEtiquetaTema(t);
    }

    aplicarTemaInicial();
})();
