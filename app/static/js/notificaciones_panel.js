'use strict';

const CLAVE_PREF_NAVEGADOR = 'panel-notif-browser';
const RUTA_INTERNA_SEGURA = /^\/(?:programacion|coordinacion|instructor|ambientes)(?:[/?#].*)?$/;
const TITULOS_CATEGORIA = {
    programacion: 'Cambio en programación',
    ambientes: 'Novedad en ambientes y jornada',
    equipos: 'Cambio en equipos ejecutores',
    comite: 'Actualización de comité',
    seguimiento: 'Nueva notificación',
};

function claveVapidBytes(valor, win) {
    const relleno = '='.repeat((4 - valor.length % 4) % 4);
    const base64 = (valor + relleno).replace(/-/g, '+').replace(/_/g, '/');
    const binario = win.atob(base64);
    const bytes = new Uint8Array(binario.length);
    for (let i = 0; i < binario.length; i += 1) bytes[i] = binario.charCodeAt(i);
    return bytes;
}

function rutaInternaValida(url) {
    return typeof url === 'string' && RUTA_INTERNA_SEGURA.test(url) ? url : null;
}

function leerPreferenciaNavegador(win) {
    try {
        return win.localStorage ? win.localStorage.getItem(CLAVE_PREF_NAVEGADOR) : null;
    } catch (_) {
        return null;
    }
}

function guardarPreferenciaNavegador(win, valor) {
    try {
        if (win.localStorage) win.localStorage.setItem(CLAVE_PREF_NAVEGADOR, valor);
    } catch (_) {
        // Sin almacenamiento local se conserva solo en memoria.
    }
}

function formatearContador(valor) {
    return valor > 99 ? '99+' : String(valor);
}

function actualizarContadoresHeader(doc, noLeidas) {
    const cantidad = Number.isFinite(Number(noLeidas)) ? Math.max(0, Number(noLeidas)) : 0;
    const boton = doc.querySelector('[data-panel-notif-bell]');
    if (boton) {
        boton.setAttribute('aria-label', cantidad ? 'Notificaciones: ' + cantidad + ' sin leer' : 'Notificaciones');
        let badge = boton.querySelector('.notification-count');
        if (cantidad > 0) {
            if (!badge) {
                badge = doc.createElement('span');
                badge.className = 'notification-count';
                boton.appendChild(badge);
            }
            badge.textContent = formatearContador(cantidad);
        } else if (badge) {
            badge.remove();
        }
    }
    const movil = doc.querySelector('[data-panel-notif-mobile]');
    if (movil) {
        let badgeMovil = movil.querySelector('.app-popover-count');
        if (cantidad > 0) {
            if (!badgeMovil) {
                badgeMovil = doc.createElement('span');
                badgeMovil.className = 'app-popover-count';
                movil.appendChild(badgeMovil);
            }
            badgeMovil.textContent = formatearContador(cantidad);
        } else if (badgeMovil) {
            badgeMovil.remove();
        }
    }
}

function crearControlNotificacionesPanel(root, win, doc) {
    const cursorInicial = Number.parseInt(root.dataset.notificationCursor || '0', 10);
    let cursor = Number.isFinite(cursorInicial) && cursorInicial > 0 ? cursorInicial : 0;
    const vistos = new Set();
    let suscripcion = null;
    const controles = doc.querySelector('[data-panel-notif-controls]');
    const botonToggle = controles ? controles.querySelector('[data-panel-toggle-browser]') : null;
    const textoEstado = controles ? controles.querySelector('[data-panel-notif-status]') : null;
    const pushConfig = controles ? controles.dataset : root.dataset;

    function informar(texto) {
        if (textoEstado) textoEstado.textContent = texto;
    }

    function pushDisponible() {
        return Boolean(
            pushConfig.pushEnabled === 'true'
            && win.Notification
            && win.navigator?.serviceWorker
            && win.PushManager
            && pushConfig.vapidPublicKey
        );
    }

    function actualizarEtiquetaBoton(activo) {
        if (botonToggle) {
            botonToggle.textContent = activo
                ? 'Desactivar avisos en el navegador'
                : 'Activar avisos en el navegador';
            botonToggle.setAttribute('aria-pressed', activo ? 'true' : 'false');
        }
    }

    function avisosNativosActivos() {
        return Boolean(
            win.Notification
            && win.Notification.permission === 'granted'
            && leerPreferenciaNavegador(win) !== 'off'
        );
    }

    function mostrarToast(notificacion) {
        if (vistos.has(notificacion.id)) return;
        vistos.add(notificacion.id);
        const aviso = doc.createElement('div');
        aviso.className = 'panel-notif-toast';
        const titulo = doc.createElement('strong');
        titulo.textContent = TITULOS_CATEGORIA[notificacion.categoria] || TITULOS_CATEGORIA.seguimiento;
        aviso.appendChild(titulo);
        const cuerpo = doc.createElement('p');
        cuerpo.textContent = notificacion.mensaje || 'Tienes una nueva notificación.';
        aviso.appendChild(cuerpo);
        const acciones = doc.createElement('div');
        acciones.className = 'panel-notif-toast-actions';
        const destino = rutaInternaValida(notificacion.url) || root.dataset.centroUrl || '/instructor/notificaciones';
        const enlace = doc.createElement('a');
        enlace.href = destino;
        enlace.className = 'btn btn-sm btn-outline';
        enlace.textContent = 'Abrir';
        acciones.appendChild(enlace);
        const cerrar = doc.createElement('button');
        cerrar.type = 'button';
        cerrar.className = 'btn btn-sm btn-ghost';
        cerrar.textContent = 'Cerrar';
        cerrar.addEventListener('click', () => aviso.remove());
        acciones.appendChild(cerrar);
        aviso.appendChild(acciones);
        root.appendChild(aviso);

        if (avisosNativosActivos()) {
            try {
                const nativa = new win.Notification(titulo.textContent, {
                    body: cuerpo.textContent,
                    tag: 'panel-aviso-' + notificacion.id,
                });
                nativa.onclick = () => {
                    if (typeof win.focus === 'function') win.focus();
                    if (win.location && typeof win.location.assign === 'function') win.location.assign(destino);
                };
            } catch (_) {
                // El toast en pantalla ya informó al usuario.
            }
        }
    }

    async function consultarNuevas() {
        const base = root.dataset.pollUrl;
        if (!base || typeof win.fetch !== 'function') return;
        const sep = base.includes('?') ? '&' : '?';
        try {
            const resp = await win.fetch(base + sep + 'desde_id=' + cursor, {
                credentials: 'same-origin',
                headers: { Accept: 'application/json' },
            });
            if (!resp.ok) return;
            const datos = await resp.json();
            if (Number.isInteger(datos.cursor) && datos.cursor > cursor) cursor = datos.cursor;
            if (datos.no_leidas !== undefined) actualizarContadoresHeader(doc, datos.no_leidas);
            for (const item of Array.isArray(datos.notificaciones) ? datos.notificaciones : []) {
                const id = Number(item.id);
                if (!Number.isInteger(id) || id <= 0) continue;
                cursor = Math.max(cursor, id);
                mostrarToast(item);
            }
        } catch (_) {
            // Reintenta en el siguiente ciclo silenciosamente.
        }
    }

    async function suscribirPush() {
        if (!pushDisponible()) return false;
        const registro = await win.navigator.serviceWorker.register(pushConfig.serviceWorkerUrl, { scope: '/' });
        suscripcion = await registro.pushManager.getSubscription();
        if (!suscripcion) {
            suscripcion = await registro.pushManager.subscribe({
                userVisibleOnly: true,
                applicationServerKey: claveVapidBytes(pushConfig.vapidPublicKey, win),
            });
        }
        const resp = await win.fetch(pushConfig.subscriptionUrl, {
            method: 'POST',
            credentials: 'same-origin',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': pushConfig.csrfToken || '',
            },
            body: JSON.stringify(suscripcion.toJSON()),
        });
        return resp.ok;
    }

    async function retirarPush() {
        if (!suscripcion) return;
        await win.fetch(pushConfig.subscriptionUrl, {
            method: 'DELETE',
            credentials: 'same-origin',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': pushConfig.csrfToken || '',
            },
            body: JSON.stringify({ endpoint: suscripcion.endpoint }),
        });
        await suscripcion.unsubscribe();
        suscripcion = null;
    }

    async function alternarAvisosNavegador() {
        if (!win.Notification) {
            informar('Este navegador no admite notificaciones nativas; seguirás viendo los avisos en la campana.');
            return false;
        }
        if (avisosNativosActivos()) {
            guardarPreferenciaNavegador(win, 'off');
            try { await retirarPush(); } catch (_) { suscripcion = null; }
            actualizarEtiquetaBoton(false);
            informar('Avisos del navegador desactivados. La campana del panel sigue activa.');
            return false;
        }
        try {
            const permiso = await win.Notification.requestPermission();
            if (permiso !== 'granted') {
                informar('Permiso no concedido en el navegador. Los avisos seguirán apareciendo en la campana.');
                actualizarEtiquetaBoton(false);
                return false;
            }
            guardarPreferenciaNavegador(win, 'on');
            let conPush = false;
            try { conPush = await suscribirPush(); } catch (_) { conPush = false; }
            actualizarEtiquetaBoton(true);
            informar(conPush
                ? 'Avisos del navegador y Web Push activados en este dispositivo.'
                : 'Avisos del navegador activados mientras tengas el panel abierto.');
            return true;
        } catch (_) {
            informar('No se pudieron activar los avisos del navegador.');
            return false;
        }
    }

    async function recuperarEstadoInicial() {
        if (pushDisponible() && typeof win.navigator.serviceWorker.getRegistration === 'function') {
            try {
                const reg = await win.navigator.serviceWorker.getRegistration('/');
                if (reg) suscripcion = await reg.pushManager.getSubscription();
            } catch (_) {
                suscripcion = null;
            }
        }
        const activo = avisosNativosActivos();
        actualizarEtiquetaBoton(activo);
        if (activo) {
            informar('Avisos del navegador activos en este equipo.');
        }
    }

    function iniciar() {
        if (botonToggle) botonToggle.addEventListener('click', () => alternarAvisosNavegador());
        const inicio = recuperarEstadoInicial().then(() => consultarNuevas());
        const temporizador = win.setInterval(() => consultarNuevas(), 20000);
        return {
            inicio,
            consultarNuevas,
            alternarAvisosNavegador,
            avisosNativosActivos,
            detener: () => win.clearInterval(temporizador),
        };
    }

    return iniciar();
}

function iniciarNotificacionesPanel(doc, win) {
    const root = doc.querySelector('[data-panel-notifications]');
    return root ? crearControlNotificacionesPanel(root, win, doc) : null;
}

if (typeof module !== 'undefined' && module.exports) {
    module.exports = {
        claveVapidBytes,
        rutaInternaValida,
        actualizarContadoresHeader,
        crearControlNotificacionesPanel,
        iniciarNotificacionesPanel,
    };
}

if (typeof window !== 'undefined' && typeof document !== 'undefined') {
    document.addEventListener('DOMContentLoaded', () => {
        iniciarNotificacionesPanel(document, window);
    }, { once: true });
}
