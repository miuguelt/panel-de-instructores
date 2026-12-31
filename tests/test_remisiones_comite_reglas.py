"""Tier 2: reglas del expediente de comité, bandeja de coordinación y hechos por aprendiz."""

from __future__ import annotations

import io
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest
from werkzeug.datastructures import FileStorage

from app import db
from app.models.alertas import LlamadoAtencion, PlanMejoramiento
from app.models.aprendiz import Aprendiz
from app.models.comite import RemisionComite, RemisionEvidencia
from app.models.ficha import Ficha
from app.models.instructor import Instructor
from app.models.observador import NotaObservador
from app.services import comite_coordinacion as coordinacion
from app.services import remisiones_comite as servicio
from app.services import remisiones_comite_evidencias
from app.services.causales_comite import causal_manual, evaluar_causales
from app.services.causales_comite_datos import _sin_seguimiento, causales_de_ficha
from app.services.debido_proceso import ReglaDebidoProceso, plazos_comite
from tests.test_remisiones_comite import _completar, _login, _png, entorno  # noqa: F401

RELATO = 'El aprendiz faltó tres sesiones seguidas sin presentar excusa ni comunicarse con el equipo.'


def _base(entorno):
    ficha = db.session.get(Ficha, entorno['ficha_id'])
    aprendiz = db.session.get(Aprendiz, entorno['aprendices'][0])
    inst = Instructor.query.filter_by(correo=entorno['inst']).one()
    return ficha, aprendiz, inst


def _radicada(entorno, hoy=None):
    ficha, aprendiz, inst = _base(entorno)
    causales = evaluar_causales({'registros': [(date(2026, 2, d), 'FALTA') for d in (2, 3, 4)]})
    remision = servicio.crear_borrador(ficha, aprendiz, inst.id, causales, relato=RELATO)
    servicio.radicar(remision, inst.id, hoy=hoy, documento=('uploads/x.docx', 'abc'))
    db.session.commit()
    return remision, inst


def _archivo(contenido, nombre='captura.png'):
    return FileStorage(stream=io.BytesIO(contenido), filename=nombre)


# ---------------------------------------------------------------- borrador y evidencias

def test_borrador_valida_tipo_calificacion_y_causales(entorno):
    with entorno['app'].app_context():
        ficha, aprendiz, inst = _base(entorno)
        otra_ficha = Ficha(codigo='999', nombre_programa='SST', instructor_id=inst.id)
        db.session.add(otra_ficha)
        db.session.flush()
        with pytest.raises(ReglaDebidoProceso, match='no pertenece'):
            servicio.crear_borrador(otra_ficha, aprendiz, inst.id, [])

        remision = servicio.crear_borrador(ficha, aprendiz, inst.id, [])
        db.session.flush()
        servicio.actualizar_borrador(remision, inst.id, lugar='  Málaga  ', tipo_falta='disciplinaria',
                                     calificacion='gravisima')
        assert (remision.lugar, remision.tipo_falta, remision.calificacion_provisional) == (
            'Málaga', 'disciplinaria', 'gravisima')
        servicio.actualizar_borrador(remision, inst.id, lugar='   ')
        assert remision.lugar is None
        with pytest.raises(ReglaDebidoProceso, match='tipo de falta'):
            servicio.actualizar_borrador(remision, inst.id, tipo_falta='inventada')
        with pytest.raises(ReglaDebidoProceso, match='calificación'):
            servicio.actualizar_borrador(remision, inst.id, calificacion='leve_extrema')

        detectadas = evaluar_causales({'registros': [(date(2026, 2, d), 'FALTA') for d in (2, 3, 4)]})
        causales = servicio.causales_desde_formulario(
            detectadas, {'desercion_consecutivas'},
            [('', 'ignorada'), ('desercion_consecutivas', 'Repetida, ya fue detectada automáticamente.'),
             ('convivencia', 'Agredió verbalmente a un compañero durante la sesión.')],
            {'desercion_consecutivas': '  Se llamó al acudiente.  '})
        assert [c['clave'] for c in causales] == ['desercion_consecutivas', 'convivencia']
        assert causales[0]['descripcion_instructor'] == 'Se llamó al acudiente.'
        assert servicio.causales_desde_formulario(detectadas, set(), []) == []


def test_evidencias_validan_descripcion_tamano_formato_y_limite(entorno, monkeypatch):
    with entorno['app'].app_context():
        ficha, aprendiz, inst = _base(entorno)
        remision = servicio.crear_borrador(ficha, aprendiz, inst.id, [])
        db.session.flush()
        with pytest.raises(ReglaDebidoProceso, match='5 caracteres'):
            servicio.agregar_imagen(remision, _archivo(_png().read()), 'abc', inst.id)
        with pytest.raises(ReglaDebidoProceso):
            servicio.agregar_imagen(remision, _archivo(b'texto', 'nota.txt'), 'Descripción válida', inst.id)
        with pytest.raises(ReglaDebidoProceso, match='5 MB'):
            servicio.agregar_imagen(remision, _archivo(b'0' * (servicio.MAX_BYTES_EVIDENCIA + 1)),
                                    'Imagen muy pesada', inst.id)
        sin_nombre = servicio.agregar_imagen(remision, _archivo(_png().read(), ''), 'Pegada del portapapeles',
                                             inst.id)
        assert sin_nombre.nombre_original == 'pantallazo.png' and sin_nombre.ruta
        with pytest.raises(ReglaDebidoProceso, match='5 caracteres'):
            servicio.agregar_enlace(remision, 'https://ok.example', 'abc', inst.id)
        db.session.flush()

        servicio.eliminar_evidencia(remision, sin_nombre.id, inst.id)
        with pytest.raises(ReglaDebidoProceso, match='no existe'):
            servicio.eliminar_evidencia(remision, 99999, inst.id)

        monkeypatch.setattr(remisiones_comite_evidencias, 'MAX_EVIDENCIAS', 1)
        enlace = servicio.agregar_enlace(remision, 'https://ok.example', 'Soporte externo', inst.id)
        db.session.flush()
        with pytest.raises(ReglaDebidoProceso, match='máximo 1'):
            servicio.agregar_enlace(remision, 'https://ok.example/2', 'Otro soporte', inst.id)
        with pytest.raises(ReglaDebidoProceso, match='máximo 1'):
            servicio.agregar_imagen(remision, _archivo(_png().read()), 'Otra captura', inst.id)
        servicio.eliminar_evidencia(remision, enlace.id, inst.id)
        assert RemisionEvidencia.query.count() == 0


# ---------------------------------------------------------------- comité

def test_citacion_y_decision_validan_el_debido_proceso(entorno):
    with entorno['app'].app_context():
        remision, inst = _radicada(entorno, hoy=date(2026, 3, 2))
        assert remision.documento_sha256 == 'abc'
        with pytest.raises(ReglaDebidoProceso, match='fecha de la sesión'):
            servicio.registrar_citacion(remision, None, '', inst.id)
        with pytest.raises(ReglaDebidoProceso, match='anterior a la radicación'):
            servicio.registrar_citacion(remision, date(2026, 3, 1), '', inst.id)
        servicio.registrar_citacion(remision, date(2026, 4, 30), '   ', inst.id)
        assert remision.lugar_hora_sesion is None
        assert 'supera los diez días hábiles' in remision.eventos[-1].nota

        for args, mensaje in (
            (('volar', 'A-1', '', '', None), 'decisión'),
            (('cancelacion', '  ', '', '', None), 'acta'),
            (('condicionamiento', 'A-1', '', 'corto', date(2026, 6, 1)), 'condiciones'),
            (('condicionamiento', 'A-1', '', 'Asistir a todas las sesiones.', None), 'fecha límite'),
        ):
            with pytest.raises(ReglaDebidoProceso, match=mensaje):
                servicio.registrar_decision(remision, *args, inst.id)
        servicio.registrar_decision(remision, 'cancelacion', 'A-9', '  ', None, None, inst.id)
        assert remision.estado == 'decidida' and remision.decision_detalle is None
        with pytest.raises(ReglaDebidoProceso, match='no corresponde'):
            servicio.sacar_del_comite(remision, 'cumplio', 'Cumplió todas las condiciones.', inst.id)
        servicio.sacar_del_comite(remision, 'cancelacion', 'Se expidió el acto de cancelación.', inst.id)
        assert remision.estado == 'cerrada'


def test_anular_radicada_desvincula_alertas(entorno):
    with entorno['app'].app_context():
        remision, inst = _radicada(entorno)
        assert servicio.remision_alertas(remision)
        servicio.anular(remision, 'Se radicó en la ficha equivocada.', inst.id)
        db.session.commit()
        assert servicio.remision_alertas(remision) == []
        assert servicio.mapa_remisiones_activas(remision.ficha_id) == {}


# ---------------------------------------------------------------- coordinación

def _remision(**valores):
    return SimpleNamespace(**{'estado': 'radicada', 'fecha_informe': None, 'fecha_citacion': None,
                              'fecha_limite_cumplimiento': None, **valores})


def test_semaforo_de_plazos():
    informe = date(2026, 3, 2)
    plazos = plazos_comite(informe)
    semaforo = coordinacion.semaforo_plazo
    assert semaforo(_remision(estado='en_cumplimiento', fecha_limite_cumplimiento=date(2026, 5, 1)),
                    date(2026, 5, 2))['nivel'] == 'danger'
    assert semaforo(_remision(estado='en_cumplimiento', fecha_limite_cumplimiento=date(2026, 5, 1)),
                    date(2026, 4, 1))['texto'] == 'Cumplimiento hasta 01/05/2026'
    assert semaforo(_remision(estado='decidida', fecha_informe=informe))['nivel'] == 'neutral'
    assert semaforo(_remision(fecha_informe=None))['nivel'] == 'neutral'
    assert semaforo(_remision(fecha_informe=informe), plazos['citacion_limite'] + timedelta(days=1))[
        'nivel'] == 'danger'
    assert semaforo(_remision(fecha_informe=informe), informe)['nivel'] == 'warning'
    tarde = plazos['sesion_limite'] + timedelta(days=2)
    assert semaforo(_remision(estado='citada', fecha_informe=informe), tarde)['nivel'] == 'danger'
    assert semaforo(_remision(estado='citada', fecha_informe=informe, fecha_citacion=tarde - timedelta(days=1)),
                    tarde)['nivel'] == 'danger'
    futura = _remision(estado='citada', fecha_informe=informe, fecha_citacion=tarde + timedelta(days=3))
    assert semaforo(futura, tarde)['texto'].startswith('Sesión el ')
    assert semaforo(_remision(estado='citada', fecha_informe=informe), informe)['texto'] == ''


def test_bandeja_filtra_por_todos_los_criterios(entorno):
    with entorno['app'].app_context():
        remision, inst = _radicada(entorno, hoy=date(2026, 3, 2))
        hoy = date(2026, 3, 3)
        assert len(coordinacion.bandeja({}, hoy)) == 1
        for filtros, esperado in (
            ({'ficha': '2931'}, 1), ({'ficha': '0000'}, 0), ({'programa': 'software'}, 1),
            ({'instructor': str(inst.id)}, 1), ({'instructor': str(inst.id + 50)}, 0),
            ({'causal': 'desercion_consecutivas'}, 1), ({'causal': 'convivencia'}, 0),
            ({'q': 'Gómez'}, 1), ({'q': '1001234567'}, 1), ({'q': 'Nadie'}, 0),
            ({'estado': 'cerradas'}, 0), ({'estado': 'todas'}, 1), ({'vencidas': '1'}, 0),
        ):
            assert len(coordinacion.bandeja(filtros, hoy)) == esperado, filtros
        assert len(coordinacion.bandeja({'vencidas': '1'}, date(2026, 4, 30))) == 1
        datos = coordinacion.indicadores(date(2026, 4, 30))
        assert datos['por_citar'] == 1 and datos['vencidas'] == 1 and datos['activas'] == 1

        filas = coordinacion.estado_por_ficha(remision.aprendiz)
        assert filas[0]['es_actual'] and filas[0]['remisiones'] == 1


def test_rutas_de_coordinacion_con_filtros_y_404(entorno):
    app = entorno['app']
    with app.app_context():
        remision, _inst = _radicada(entorno)
        rid = remision.id
    coord = _login(app, entorno['coord'])
    respuesta = coord.get('/coordinacion/comite?estado=todas&ficha=2931&q=Laura&vencidas=1&causal=x&instructor=1')
    assert respuesta.status_code == 200
    assert coord.get('/coordinacion/comite/99999').status_code == 404
    assert coord.get(f'/coordinacion/comite/{rid}').status_code == 200


# ---------------------------------------------------------------- hechos consultados

def test_hechos_con_medidas_notas_y_planes(entorno):
    with entorno['app'].app_context():
        ficha, aprendiz, inst = _base(entorno)
        hoy = date.today()
        for numero in (1, 2):
            db.session.add(LlamadoAtencion(aprendiz_id=aprendiz.id, ficha_id=ficha.id, tipo='disciplinario',
                                           numero=numero, fecha=hoy - timedelta(days=20 - numero),
                                           descripcion='Uso del celular en clase.'))
        db.session.add(LlamadoAtencion(aprendiz_id=aprendiz.id, ficha_id=ficha.id, tipo='academico', numero=1,
                                       fecha=hoy, descripcion='Anulado', anulado_en=datetime.now()))
        db.session.add(PlanMejoramiento(aprendiz_id=aprendiz.id, ficha_id=ficha.id, actividades='Taller',
                                        tipo='disciplinario', estado='vencido',
                                        fecha_limite=datetime.now() - timedelta(days=3)))
        db.session.add(PlanMejoramiento(aprendiz_id=aprendiz.id, ficha_id=ficha.id, actividades='Anulado',
                                        estado='anulado'))
        for dia in range(3):
            db.session.add(NotaObservador(ficha_id=ficha.id, aprendiz_id=aprendiz.id, instructor_id=inst.id,
                                          tipo='negativa', categoria='convivencia',
                                          descripcion='Interrumpe la sesión.', fecha=hoy - timedelta(days=dia)))
        db.session.commit()

        causales, hechos = causales_de_ficha(ficha, [aprendiz])
        claves = {c['clave'] for c in causales[aprendiz.id]}
        assert {'desercion_consecutivas', 'plan_incumplido', 'conducta_reiterada'} <= claves
        assert len(hechos[aprendiz.id]['llamados']) == 2
        assert len(hechos[aprendiz.id]['planes']) == 1
        conducta = next(c for c in causales[aprendiz.id] if c['clave'] == 'conducta_reiterada')
        assert conducta['madurez']['estado'] == 'completo'
        assert causales_de_ficha(ficha, []) == ({}, {})


def test_sin_seguimiento_en_productiva():
    hoy = date(2026, 6, 1)
    cronograma = {'fase': 'productiva', 'inicio_productiva': date(2026, 3, 1)}
    assert _sin_seguimiento(None, {'fase': 'lectiva'}, hoy) is None
    assert _sin_seguimiento(None, {'fase': 'productiva', 'inicio_productiva': date(2026, 5, 1)}, hoy) is None
    con_registro = SimpleNamespace(seguimientos=[SimpleNamespace(momento='concertacion')])
    assert _sin_seguimiento(con_registro, cronograma, hoy) is None
    resultado = _sin_seguimiento(SimpleNamespace(seguimientos=[]), cronograma, hoy)
    assert resultado['dias'] == 92 and len(resultado['momentos_faltantes']) == 2
    assert _sin_seguimiento(None, cronograma, hoy)['dias'] == 92


def test_escenario_y_fase_ficha_auxiliares():
    from types import SimpleNamespace
    from app.services.alertas_reglas import _fase_ficha
    from app.services.causales_escenarios_datos import _e

    esc = _e('clave', 'Etiqueta', 'conducta', 'grave', ('f1',))
    assert esc['clave'] == 'clave' and esc['fundamentos'] == ('f1',)
    sin_fechas = SimpleNamespace(fecha_inicio=None, fecha_fin=None, duracion_productiva_meses=6)
    assert _fase_ficha(sin_fechas, date(2026, 6, 1)) == 'lectiva'


# ---------------------------------------------------------------- rutas: ramas de error

def test_rutas_avisan_errores_sin_romper(entorno):
    app = entorno['app']
    ficha_id, laura = entorno['ficha_id'], entorno['aprendices'][0]
    client = _login(app, entorno['inst'])
    client.post(f'/instructor/fichas/{ficha_id}/comite/remitir', data={'aprendiz_id': [str(laura)]})
    with app.app_context():
        rid = RemisionComite.query.one().id

    base = f'/instructor/comite/remisiones/{rid}'
    # Sin relato suficiente no se radica; el error vuelve al expediente.
    client.post(f'{base}/guardar', data={'relato_hechos': 'corto', 'causal_auto': []})
    assert client.post(f'{base}/radicar').status_code == 302
    with app.app_context():
        assert db.session.get(RemisionComite, rid).estado == 'borrador'
    assert client.post(f'{base}/evidencias', data={}).status_code == 302
    assert client.get(f'{base}/evidencias/99999').status_code == 404
    assert client.post(f'{base}/citar', data={'fecha_citacion': '31-02-2026'}).status_code == 403
    coord = _login(app, entorno['coord'])
    assert coord.post(f'{base}/citar', data={'fecha_citacion': '31-02-2026'}).status_code == 302
    assert client.get('/instructor/comite/remisiones/99999').status_code == 404
    assert client.get('/instructor/comite/lotes/99999').status_code == 404

    _completar(client, rid)
    client.post(f'{base}/radicar')
    with app.app_context():
        remision = db.session.get(RemisionComite, rid)
        assert remision.estado == 'radicada'
        remision.documento_ruta = 'uploads/comite/no-existe.docx'
        db.session.commit()
    # Si el archivo radicado no está, se regenera el formato.
    assert client.get(f'{base}/formato.docx').status_code == 200
    assert client.post(f'{base}/anular', data={'motivo': 'Radicada en la ficha equivocada.'}).status_code == 302
    with app.app_context():
        assert db.session.get(RemisionComite, rid).estado == 'anulada'


def test_lote_sin_borradores_y_con_problemas(entorno):
    app = entorno['app']
    ficha_id = entorno['ficha_id']
    client = _login(app, entorno['inst'])
    client.post(f'/instructor/fichas/{ficha_id}/comite/remitir',
                data={'aprendiz_id': [str(i) for i in entorno['aprendices'][:2]]})
    with app.app_context():
        lote = db.session.get(RemisionComite, 1).lote
        lote_id, ids = lote.id, [r.id for r in lote.remisiones]
    client.post(f'/instructor/comite/remisiones/{ids[0]}/guardar', data={'relato_hechos': 'corto'})
    assert client.post(f'/instructor/comite/lotes/{lote_id}/radicar').status_code == 302
    with app.app_context():
        assert {r.estado for r in db.session.get(RemisionComite, ids[0]).lote.remisiones} == {'borrador'}
    for rid in ids:
        client.post(f'/instructor/comite/remisiones/{rid}/anular', data={'motivo': 'Creada por error de selección.'})
    assert client.post(f'/instructor/comite/lotes/{lote_id}/radicar').status_code == 302
    assert client.get(f'/instructor/comite/lotes/{lote_id}/formato.docx').status_code == 404
    assert client.get(f'/instructor/comite/lotes/{lote_id}/individuales.zip').status_code == 404


def test_causal_manual_desde_el_servicio():
    assert causal_manual('otra_causal', 'Situación descrita con suficiente detalle.')['origen'] == 'manual'
