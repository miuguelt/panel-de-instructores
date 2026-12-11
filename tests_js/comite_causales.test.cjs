const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');

const Causales = require(path.resolve(__dirname, '../app/static/js/comite_causales.js'));

// Textos esperados generados con app/services/causales_escenarios.py: el espejo del navegador
// debe redactar exactamente lo mismo que guardará el servidor.
const CONDUCTA = 'se dirigió con insultos o expresiones ofensivas a un integrante de la comunidad educativa';

test('fechaLarga convierte AAAA-MM-DD y descarta valores inválidos', () => {
    assert.equal(Causales.fechaLarga('2026-11-03'), '3 de noviembre de 2026');
    assert.equal(Causales.fechaLarga(' 2026-01-15 '), '15 de enero de 2026');
    assert.equal(Causales.fechaLarga('2026-13-01'), '');
    assert.equal(Causales.fechaLarga('03/11/2026'), '');
    assert.equal(Causales.fechaLarga(undefined), '');
});

test('redactarEscenario coincide con el servidor con todos los datos', () => {
    assert.equal(
        Causales.redactarEscenario({ conducta: CONDUCTA, fecha: '2026-11-03', lugar: 'el ambiente 204',
            testigos: 'Juan Díaz.', detalle: 'durante la socialización.' }),
        `El 3 de noviembre de 2026, en el ambiente 204, el aprendiz ${CONDUCTA}. Durante la socialización. Lo presenciaron: Juan Díaz.`,
    );
});

test('redactarEscenario se adapta a los datos faltantes', () => {
    assert.equal(Causales.redactarEscenario({ conducta: CONDUCTA, lugar: 'la cafetería' }),
        `En la cafetería, el aprendiz ${CONDUCTA}.`);
    assert.equal(Causales.redactarEscenario({ conducta: CONDUCTA, fecha: '2026-11-03' }),
        `El 3 de noviembre de 2026, el aprendiz ${CONDUCTA}.`);
    assert.equal(Causales.redactarEscenario({ conducta: CONDUCTA }), `El aprendiz ${CONDUCTA}.`);
    assert.equal(Causales.redactarEscenario({ titulo: 'Daño de BIENES' }),
        'El aprendiz incurrió en la situación descrita: daño de bienes.');
    assert.equal(Causales.redactarEscenario({}), 'El aprendiz incurrió en la situación descrita: .');
});

test('tipoFaltaCombinado replica causales_comite.tipo_falta_combinado', () => {
    assert.equal(Causales.tipoFaltaCombinado([]), 'academica');
    assert.equal(Causales.tipoFaltaCombinado(['desercion']), 'desercion');
    assert.equal(Causales.tipoFaltaCombinado(['academica']), 'academica');
    assert.equal(Causales.tipoFaltaCombinado(['disciplinaria']), 'disciplinaria');
    assert.equal(Causales.tipoFaltaCombinado(['desercion', 'disciplinaria']), 'academica_disciplinaria');
    assert.equal(Causales.tipoFaltaCombinado(['academica', 'desercion']), 'desercion');
});

test('calificacionMaxima replica calificacion_sugerida', () => {
    assert.equal(Causales.calificacionMaxima([]), 'leve');
    assert.equal(Causales.calificacionMaxima(['leve']), 'leve');
    assert.equal(Causales.calificacionMaxima(['leve', 'gravisima', 'grave']), 'gravisima');
    assert.equal(Causales.calificacionMaxima(['desconocida']), 'leve');
});

test('coincideBusqueda ignora tildes, mayúsculas y orden de palabras', () => {
    assert.equal(Causales.coincideBusqueda('Agresión física a un compañero', 'agresion'), true);
    assert.equal(Causales.coincideBusqueda('Agresión física a un compañero', 'COMPAÑERO fisica'), true);
    assert.equal(Causales.coincideBusqueda('Fraude académico', 'celular'), false);
    assert.equal(Causales.coincideBusqueda('Cualquier texto', '   '), true);
});

test('iniciarCausales no falla sin tarjetas', () => {
    const documento = { querySelectorAll: () => [] };
    assert.doesNotThrow(() => Causales.iniciarCausales(documento));
});
