"""Tier 2: causales por escenarios, flujos unificados, matriz del lote y acciones de coordinación."""

from __future__ import annotations

import io
from datetime import date, datetime, timedelta

import docx
from openpyxl import load_workbook

from app import db
from app.models.alertas import Alerta, Notificacion, PlanMejoramiento
from app.models.aseo import TurnoAseo
from app.models.comite import LoteRemision, RemisionComite
from app.models.observador import NotaObservador
from app.services import comite_coordinacion_acciones as acciones
from app.services.debido_proceso import ReglaDebidoProceso
from tests import test_remisiones_comite as base

_completar, _login = base._completar, base._login
entorno = base.entorno  # fixture compartida con las pruebas del flujo básico


def _remitir(client, ficha_id, *ids):
    return client.post(f'/instructor/fichas/{ficha_id}/comite/remitir', data={'aprendiz_id': [str(i) for i in ids]})


def _historial_laura(app, ficha_id, laura, pareja):
    with app.app_context():
        from app.models.instructor import Instructor
        inst = Instructor.query.filter_by(correo='miguel@sena.edu.co').one()
        hoy = date.today()
        db.session.add_all([
            NotaObservador(ficha_id=ficha_id, aprendiz_id=laura, instructor_id=inst.id, tipo='negativa',
                           categoria='convivencia', descripcion='Insultó a un compañero en clase',
                           fecha=hoy - timedelta(days=5)),
            NotaObservador(ficha_id=ficha_id, aprendiz_id=laura, instructor_id=inst.id, tipo='negativa',
                           categoria='convivencia', descripcion='Gritó al instructor', fecha=hoy - timedelta(days=4)),
            TurnoAseo(ficha_id=ficha_id, fecha=hoy - timedelta(days=3), aprendiz_1_id=laura,
                      aprendiz_2_id=pareja, estado='no_cumplido'),
        ])
        db.session.commit()


def test_expediente_sugiere_por_historial_y_guarda_escenarios(entorno):
    app, ficha_id, laura = entorno['app'], entorno['ficha_id'], entorno['aprendices'][0]
    _historial_laura(app, ficha_id, laura, entorno['aprendices'][1])
    client = _login(app, entorno['inst'])
    _remitir(client, ficha_id, laura)
    with app.app_context():
        remision = RemisionComite.query.filter_by(aprendiz_id=laura).one()
        rid = remision.id
        # Solo las causales que superan el umbral quedan marcadas al crear el borrador.
        marcadas = {c.clave for c in remision.causales}
        assert 'desercion_consecutivas' in marcadas and 'convivencia' not in marcadas

    html = client.get(f'/instructor/comite/remisiones/{rid}').get_data(as_text=True)
    assert 'Según el historial del aprendiz' in html
    assert 'Supera el umbral' in html and 'Del observador o llamados' in html
    # La ficha está en etapa productiva: el aseo no se sugiere, pero sí queda en la cronología.
    sugeridas_html, otras_html = html.split('Otras causales del reglamento', 1)
    assert 'turnos de aseo' not in sugeridas_html and 'turnos de aseo' not in otras_html
    assert 'Otras causales del reglamento' in html and 'Cronología del caso' in html
    assert 'data-marcar-recomendadas' in html and 'comite_causales.js' in html

    resp = client.post(f'/instructor/comite/remisiones/{rid}/guardar', data={
        'formulario': 'escenarios',
        'causal': ['desercion_consecutivas', 'convivencia', 'danio_bienes', 'productiva_sin_seguimiento'],
        'escenario_convivencia': ['agresion_verbal', 'agresion_fisica'],
        'fecha_convivencia': (date.today() - timedelta(days=5)).isoformat(),
        'lugar_convivencia': 'el ambiente 204', 'testigos_convivencia': 'Ana Díaz',
        'escenario_danio_bienes': ['rayado'],
        'relato_hechos': 'El aprendiz faltó tres sesiones seguidas y agredió a un compañero en el ambiente.',
        'soportes_texto': 'Listas de asistencia.', 'lugar': 'Málaga',
    })
    assert resp.status_code == 302
    with app.app_context():
        remision = db.session.get(RemisionComite, rid)
        causales = {c.clave: c for c in remision.causales}
        assert set(causales) == {'desercion_consecutivas', 'convivencia', 'danio_bienes', 'productiva_sin_seguimiento'}
        assert causales['convivencia'].evidencia_json['escenarios'] == ['agresion_verbal', 'agresion_fisica']
        assert causales['convivencia'].evidencia_json['lugar_hecho'] == 'el ambiente 204'
        assert 'en el ambiente 204, el aprendiz' in causales['convivencia'].descripcion_instructor
        assert 'prohibicion_rayar_publicar' in causales['danio_bienes'].fundamentos_json
        assert remision.tipo_falta == 'academica_disciplinaria'
        assert remision.calificacion_provisional == 'gravisima'

    # La pantalla recuerda lo guardado.
    html = client.get(f'/instructor/comite/remisiones/{rid}').get_data(as_text=True)
    assert 'value="el ambiente 204"' in html

    # Una causal sin descripción suficiente no se guarda y avisa.
    client.post(f'/instructor/comite/remisiones/{rid}/guardar', data={
        'formulario': 'escenarios', 'causal': ['otra_causal'], 'texto_otra_causal': 'corto'})
    with app.app_context():
        assert len(db.session.get(RemisionComite, rid).causales) == 4

    # La queja incluye la cronología registrada en la plataforma.
    documento = docx.Document(io.BytesIO(client.get(f'/instructor/comite/remisiones/{rid}/formato.docx').data))
    texto = '\n'.join(p.text for p in documento.paragraphs)
    celdas = '\n'.join(c.text for t in documento.tables for f in t.rows for c in f.cells)
    assert 'Cronología registrada en la plataforma' in texto
    assert 'Turno de aseo sin cumplir.' in celdas


def test_formulario_anterior_sigue_funcionando(entorno):
    app, ficha_id, laura = entorno['app'], entorno['ficha_id'], entorno['aprendices'][0]
    client = _login(app, entorno['inst'])
    _remitir(client, ficha_id, laura)
    with app.app_context():
        rid = RemisionComite.query.one().id
    _completar(client, rid)
    with app.app_context():
        assert {c.clave for c in db.session.get(RemisionComite, rid).causales} == {
            'desercion_consecutivas', 'otra_causal'}


def test_escalar_alerta_abre_el_expediente_y_lo_reutiliza(entorno):
    app, ficha_id, laura = entorno['app'], entorno['ficha_id'], entorno['aprendices'][0]
    client = _login(app, entorno['inst'])
    with app.app_context():
        alerta_id = Alerta.query.filter_by(aprendiz_id=laura).one().id
        otra = Alerta(ficha_id=ficha_id, aprendiz_id=laura, tipo='academica', nivel='amarilla',
                      titulo='Evidencias', mensaje='Evidencias pendientes.', estado='activa')
        general = Alerta(ficha_id=ficha_id, tipo='academica', nivel='amarilla',
                         titulo='Grupo', mensaje='Alerta de la ficha.', estado='activa')
        db.session.add_all([otra, general])
        db.session.commit()
        otra_id, general_id = otra.id, general.id

    resp = client.post(f'/instructor/fichas/{ficha_id}/alertas/{alerta_id}/escalar')
    with app.app_context():
        remision = RemisionComite.query.filter_by(aprendiz_id=laura).one()
        assert resp.headers['Location'].endswith(f'/instructor/comite/remisiones/{remision.id}')
        assert db.session.get(Alerta, alerta_id).estado == 'escalada_comite'
        assert 'desercion_consecutivas' in {c.clave for c in remision.causales}
    segunda = client.post(f'/instructor/fichas/{ficha_id}/alertas/{otra_id}/escalar')
    assert segunda.headers['Location'].endswith(f'/instructor/comite/remisiones/{remision.id}')
    with app.app_context():
        assert RemisionComite.query.count() == 1
    sin_aprendiz = client.post(f'/instructor/fichas/{ficha_id}/alertas/{general_id}/escalar')
    assert '/casos-seguimiento' in sin_aprendiz.headers['Location']


def test_remitir_plan_vencido_abre_el_expediente(entorno):
    app, ficha_id, carlos = entorno['app'], entorno['ficha_id'], entorno['aprendices'][1]
    client = _login(app, entorno['inst'])
    with app.app_context():
        plan = PlanMejoramiento(aprendiz_id=carlos, ficha_id=ficha_id, actividades='Entregar evidencias',
                                estado='vencido', fecha_limite=datetime.now() - timedelta(days=2))
        db.session.add(plan)
        db.session.commit()
        plan_id = plan.id
    resp = client.post(f'/instructor/fichas/{ficha_id}/planes/{plan_id}/remitir-comite')
    with app.app_context():
        remision = RemisionComite.query.filter_by(aprendiz_id=carlos).one()
        assert resp.headers['Location'].endswith(f'/instructor/comite/remisiones/{remision.id}')
        assert 'plan_incumplido' in {c.clave for c in remision.causales}


def test_registrar_llamado_vuelve_al_expediente(entorno):
    app, ficha_id, ana = entorno['app'], entorno['ficha_id'], entorno['aprendices'][2]
    client = _login(app, entorno['inst'])
    destino = '/instructor/comite/remisiones/99'
    resp = client.post(f'/instructor/fichas/{ficha_id}/aprendices/{ana}/llamados', data={
        'tipo': 'disciplinario', 'descripcion': 'Interrumpió la sesión de forma reiterada pese a las indicaciones.',
        'next': destino})
    assert resp.headers['Location'].endswith(destino)
    externo = client.post(f'/instructor/fichas/{ficha_id}/aprendices/{ana}/llamados', data={
        'tipo': 'disciplinario', 'descripcion': 'Segundo llamado por interrumpir la sesión de forma reiterada.',
        'next': 'https://otro-sitio.example/robo'})
    assert '/casos-seguimiento' in externo.headers['Location']


def test_riesgo_hoy_muestra_si_esta_listo_para_comite(entorno):
    app, ficha_id = entorno['app'], entorno['ficha_id']
    client = _login(app, entorno['inst'])
    html = client.get(f'/instructor/fichas/{ficha_id}/alertas').get_data(as_text=True)
    assert 'comite-insignia' in html
    assert 'Listo para comité' in html or 'Faltan medidas del Art. 46' in html


def test_matriz_del_lote_guarda_todo_o_nada(entorno):
    app, ficha_id = entorno['app'], entorno['ficha_id']
    laura, carlos = entorno['aprendices'][:2]
    client = _login(app, entorno['inst'])
    _remitir(client, ficha_id, laura, carlos)
    with app.app_context():
        lote = LoteRemision.query.one()
        lote_id = lote.id
        ids = {r.aprendiz_id: r.id for r in lote.remisiones}

    html = client.get(f'/instructor/comite/lotes/{lote_id}?agregar=fraude_academico').get_data(as_text=True)
    assert 'Matriz de aprendices y causales' in html and 'comite-celda-configurada' in html
    assert f'name="m_{ids[laura]}" value="fraude_academico"' in html

    datos = {
        'relato_comun': 'Relato común de la matriz.',
        f'm_{ids[laura]}': ['desercion_consecutivas', 'fraude_academico'],
        f'm_{ids[carlos]}': ['fraude_academico'],
        'escenario_fraude_academico': ['copia_evaluacion'],
        'fecha_fraude_academico': (date.today() - timedelta(days=2)).isoformat(),
        'lugar_fraude_academico': 'el ambiente 101',
    }
    assert client.post(f'/instructor/comite/lotes/{lote_id}/matriz', data=datos).status_code == 302
    with app.app_context():
        lote = db.session.get(LoteRemision, lote_id)
        assert lote.relato_comun == 'Relato común de la matriz.'
        por_aprendiz = {r.aprendiz_id: {c.clave: c for c in r.causales} for r in lote.remisiones}
        assert set(por_aprendiz[laura]) == {'desercion_consecutivas', 'fraude_academico'}
        assert set(por_aprendiz[carlos]) == {'fraude_academico'}
        assert 'el ambiente 101' in por_aprendiz[carlos]['fraude_academico'].descripcion_instructor

    # Sin datos comunes, cada aprendiz conserva lo que ya tenía.
    client.post(f'/instructor/comite/lotes/{lote_id}/matriz', data={
        f'm_{ids[laura]}': ['fraude_academico'], f'm_{ids[carlos]}': ['fraude_academico']})
    with app.app_context():
        remision = db.session.get(RemisionComite, ids[carlos])
        assert 'el ambiente 101' in remision.causales[0].descripcion_instructor

    # Si un aprendiz no cumple, no se guarda ninguno.
    client.post(f'/instructor/comite/lotes/{lote_id}/matriz', data={
        f'm_{ids[laura]}': ['desercion_consecutivas'], f'm_{ids[carlos]}': ['otra_causal']})
    with app.app_context():
        assert {c.clave for c in db.session.get(RemisionComite, ids[laura]).causales} == {'fraude_academico'}


def _radicar(client, rid):
    _completar(client, rid)
    assert client.post(f'/instructor/comite/remisiones/{rid}/radicar').status_code == 302


def test_coordinacion_cita_en_bloque_exporta_y_avisa_vencidos(entorno):
    app, ficha_id = entorno['app'], entorno['ficha_id']
    laura, carlos, ana = entorno['aprendices']
    client = _login(app, entorno['inst'])
    rids = []
    for aprendiz in (laura, carlos, ana):
        _remitir(client, ficha_id, aprendiz)
        with app.app_context():
            rids.append(RemisionComite.query.filter_by(aprendiz_id=aprendiz).one().id)
    _radicar(client, rids[0])
    _radicar(client, rids[1])

    coord = _login(app, entorno['coord'])
    bandeja = coord.get('/coordinacion/comite').get_data(as_text=True)
    assert 'Citar a la misma sesión' in bandeja and 'Exportar a Excel' in bandeja

    sesion = date.today() + timedelta(days=3)
    # Todo o nada: el borrador de Ana impide citar el grupo.
    coord.post('/coordinacion/comite/citar', data={
        'remision_id': [str(r) for r in rids], 'fecha_citacion': sesion.isoformat()})
    with app.app_context():
        assert db.session.get(RemisionComite, rids[0]).estado == 'radicada'
    coord.post('/coordinacion/comite/citar', data={'remision_id': [], 'fecha_citacion': 'mal'})
    resp = coord.post('/coordinacion/comite/citar', data={
        'remision_id': [str(rids[0]), str(rids[1])], 'fecha_citacion': sesion.isoformat(),
        'lugar_hora': 'Sala 2, 8:00 a. m.'})
    assert resp.status_code == 302
    with app.app_context():
        for rid in rids[:2]:
            remision = db.session.get(RemisionComite, rid)
            assert remision.estado == 'citada' and remision.fecha_citacion == sesion

    excel = coord.get('/coordinacion/comite/exportar.xlsx?estado=activas')
    assert excel.status_code == 200
    hoja = load_workbook(io.BytesIO(excel.data)).active
    assert hoja.cell(1, 2).value == 'Aprendiz'
    assert {hoja.cell(f, 2).value for f in (2, 3)} == {'Laura Gómez', 'Carlos Pérez'}

    with app.app_context():
        remision = db.session.get(RemisionComite, rids[0])
        remision.estado = 'en_cumplimiento'
        remision.fecha_limite_cumplimiento = date.today() - timedelta(days=1)
        db.session.commit()
    coord.get('/coordinacion/comite')
    coord.get('/coordinacion/comite')
    with app.app_context():
        avisos = Notificacion.query.filter(Notificacion.clave.like('remision-cumplimiento-vencido:%')).all()
        assert len(avisos) == 1


def test_servicio_de_citacion_conjunta_valida_lista_vacia(entorno):
    with entorno['app'].app_context():
        try:
            acciones.citar_en_bloque([], date.today(), '', None)
        except ReglaDebidoProceso as exc:
            assert 'al menos una' in str(exc)
        else:  # pragma: no cover - la regla debe rechazar la lista vacía
            raise AssertionError('Se esperaba ReglaDebidoProceso')
        assert acciones.cumplimientos_vencidos([]) == []
