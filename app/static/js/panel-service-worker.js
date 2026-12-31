'use strict';

const RUTA_PANEL_SEGURA = /^\/(?:programacion|coordinacion|instructor|ambientes)(?:[/?#].*)?$/;

function normalizarRutaPanel(ruta) {
    return typeof ruta === 'string' && RUTA_PANEL_SEGURA.test(ruta)
        ? ruta
        : '/instructor/notificaciones';
}

function registrarServiceWorkerPanel(self) {
    self.addEventListener('push', event => {
        event.waitUntil((async () => {
            const ventanas = await self.clients.matchAll({ type: 'window', includeUncontrolled: true });
            if (ventanas.some(cliente => cliente.visibilityState === 'visible')) return;
            let datos = {};
            try { datos = event.data ? event.data.json() : {}; } catch (_) { datos = {}; }
            const ruta = normalizarRutaPanel(datos.url);
            const titulo = typeof datos.title === 'string' && datos.title.trim()
                ? datos.title.trim()
                : 'Actualización en SENA Control';
            const cuerpo = typeof datos.body === 'string' && datos.body.trim()
                ? datos.body.trim()
                : 'Entra al panel para consultar la notificación.';
            await self.registration.showNotification(titulo, {
                body: cuerpo,
                icon: '/static/img/logo.png',
                badge: '/static/img/logo.png',
                tag: 'panel-aviso-' + (datos.tipo || 'general'),
                renotify: true,
                data: { ruta },
            });
        })());
    });

    self.addEventListener('notificationclick', event => {
        event.notification.close();
        event.waitUntil((async () => {
            const ruta = normalizarRutaPanel(event.notification.data?.ruta);
            const destino = new URL(ruta, self.location.origin).href;
            const clientes = await self.clients.matchAll({ type: 'window', includeUncontrolled: true });
            const existente = clientes.find(cliente => {
                const url = new URL(cliente.url);
                return url.origin === self.location.origin && RUTA_PANEL_SEGURA.test(url.pathname);
            });
            if (existente) {
                await existente.navigate(destino);
                await existente.focus();
            } else {
                await self.clients.openWindow(destino);
            }
        })());
    });
}

if (typeof module !== 'undefined' && module.exports) {
    module.exports = { normalizarRutaPanel, registrarServiceWorkerPanel };
}
if (typeof self !== 'undefined') registrarServiceWorkerPanel(self);
