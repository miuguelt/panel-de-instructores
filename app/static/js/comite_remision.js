/* Remisión a comité: pegar pantallazos, causales adicionales, relato sugerido,
   decisión del comité y selección masiva de aprendices en «Riesgo hoy». */
(function (raiz) {
    'use strict';

    const DECISIONES_CON_CUMPLIMIENTO = ['plan_concertado', 'condicionamiento'];

    function primeraImagen(items) {
        const lista = Array.from(items || []);
        for (const item of lista) {
            const tipo = item && item.type ? String(item.type) : '';
            if (tipo.startsWith('image/')) {
                if (typeof item.getAsFile === 'function') return item.getAsFile();
                return item;
            }
        }
        return null;
    }

    function requiereCumplimiento(decision) {
        return DECISIONES_CON_CUMPLIMIENTO.includes(String(decision || ''));
    }

    function textoSeleccion(cantidad) {
        if (!cantidad) return 'Seleccione aprendices para un informe masivo';
        if (cantidad === 1) return 'Enviar 1 aprendiz a comité';
        return `Enviar ${cantidad} aprendices a comité (informe masivo)`;
    }

    function nombrePantallazo(archivo, fecha) {
        const tipo = archivo && archivo.type ? archivo.type.split('/')[1] : 'png';
        const extension = (tipo || 'png').replace('jpeg', 'jpg').replace(/[^a-z0-9]/gi, '') || 'png';
        const marca = (fecha || new Date()).toISOString().slice(0, 19).replace(/[:T]/g, '-');
        return `pantallazo-${marca}.${extension}`;
    }

    function asignarArchivo(entrada, archivo) {
        if (!entrada || !archivo || typeof DataTransfer === 'undefined') return false;
        const transferencia = new DataTransfer();
        const nombre = archivo.name && archivo.name !== 'image.png' ? archivo.name : nombrePantallazo(archivo);
        transferencia.items.add(new File([archivo], nombre, { type: archivo.type || 'image/png' }));
        entrada.files = transferencia.files;
        entrada.dispatchEvent(new Event('change', { bubbles: true }));
        return true;
    }

    function iniciarPegado(documento) {
        documento.querySelectorAll('[data-pegar-pantallazo]').forEach((formulario) => {
            const zona = formulario.querySelector('[data-zona-pegado]');
            const entrada = formulario.querySelector('[data-entrada-imagen]');
            const vista = formulario.querySelector('[data-vista-previa]');
            if (!zona || !entrada) return;

            entrada.addEventListener('change', () => {
                const archivo = entrada.files && entrada.files[0];
                if (!archivo || !vista) return;
                vista.src = URL.createObjectURL(archivo);
                vista.hidden = false;
                zona.classList.add('tiene-imagen');
            });
            zona.addEventListener('click', () => entrada.click());
            zona.addEventListener('keydown', (evento) => {
                if (evento.key === 'Enter' || evento.key === ' ') {
                    evento.preventDefault();
                    entrada.click();
                }
            });
            zona.addEventListener('dragover', (evento) => {
                evento.preventDefault();
                zona.classList.add('arrastrando');
            });
            zona.addEventListener('dragleave', () => zona.classList.remove('arrastrando'));
            zona.addEventListener('drop', (evento) => {
                evento.preventDefault();
                zona.classList.remove('arrastrando');
                const archivo = primeraImagen(evento.dataTransfer && evento.dataTransfer.files);
                if (archivo) asignarArchivo(entrada, archivo);
            });
            documento.addEventListener('paste', (evento) => {
                const archivo = primeraImagen(evento.clipboardData && evento.clipboardData.items);
                if (!archivo) return;
                evento.preventDefault();
                asignarArchivo(entrada, archivo);
                const descripcion = formulario.querySelector('input[name="descripcion"]');
                if (descripcion) descripcion.focus();
            });
        });
    }

    function iniciarManuales(documento) {
        const boton = documento.querySelector('[data-agregar-manual]');
        const contenedor = documento.querySelector('[data-comite-manuales]');
        const plantilla = documento.getElementById('plantilla-manual');
        if (!boton || !contenedor || !plantilla) return;
        boton.addEventListener('click', () => {
            const copia = plantilla.content.cloneNode(true);
            contenedor.appendChild(copia);
            const selects = contenedor.querySelectorAll('select[name="manual_clave"]');
            const ultimo = selects[selects.length - 1];
            if (ultimo) ultimo.focus();
        });
    }

    function iniciarSugerido(documento) {
        documento.querySelectorAll('[data-usar-sugerido]').forEach((boton) => {
            boton.addEventListener('click', () => {
                const relato = documento.querySelector('[data-relato]');
                if (!relato) return;
                if (relato.value.trim() && !raiz.confirm('¿Reemplazar el relato actual por el texto sugerido?')) return;
                relato.value = boton.dataset.texto || '';
                relato.focus();
            });
        });
    }

    function iniciarConfirmaciones(documento) {
        documento.querySelectorAll('form[data-confirmar]').forEach((formulario) => {
            formulario.addEventListener('submit', (evento) => {
                if (!raiz.confirm(formulario.dataset.confirmar)) evento.preventDefault();
            });
        });
    }

    function iniciarDecision(documento) {
        documento.querySelectorAll('[data-comite-decision]').forEach((formulario) => {
            const selector = formulario.querySelector('select[name="decision"]');
            const bloque = formulario.querySelector('[data-solo-cumplimiento]');
            if (!selector || !bloque) return;
            const actualizar = () => {
                const visible = requiereCumplimiento(selector.value);
                bloque.hidden = !visible;
                bloque.querySelectorAll('textarea, input').forEach((campo) => { campo.required = visible; });
            };
            selector.addEventListener('change', actualizar);
            actualizar();
        });
    }

    function iniciarSeleccionMasiva(documento) {
        const boton = documento.querySelector('[data-remitir-seleccion]');
        if (!boton) return;
        const casillas = Array.from(documento.querySelectorAll('[data-seleccion-comite]'));
        const actualizar = () => {
            const cantidad = casillas.filter((c) => c.checked).length;
            boton.disabled = cantidad === 0;
            boton.setAttribute('aria-disabled', String(cantidad === 0));
            const etiqueta = boton.querySelector('[data-texto-seleccion]');
            if (etiqueta) etiqueta.textContent = textoSeleccion(cantidad);
        };
        casillas.forEach((casilla) => casilla.addEventListener('change', actualizar));
        actualizar();
    }

    function iniciar(documento) {
        iniciarPegado(documento);
        iniciarManuales(documento);
        iniciarSugerido(documento);
        iniciarConfirmaciones(documento);
        iniciarDecision(documento);
        iniciarSeleccionMasiva(documento);
    }

    const api = { primeraImagen, requiereCumplimiento, textoSeleccion, nombrePantallazo, iniciar };
    if (typeof module !== 'undefined' && module.exports) {
        module.exports = api;
    } else if (raiz.document) {
        if (raiz.document.readyState === 'loading') {
            raiz.document.addEventListener('DOMContentLoaded', () => iniciar(raiz.document));
        } else {
            iniciar(raiz.document);
        }
    }
})(typeof window !== 'undefined' ? window : globalThis);
