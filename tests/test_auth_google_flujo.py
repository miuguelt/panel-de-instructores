"""Tier 2: Google sign-in flow, career profile, executing teams and catalogue seeding."""

import unittest
from urllib.parse import parse_qs, urlparse

from app import create_app, db
from app.models import AreaFormacion, Carrera, EquipoEjecutor, Ficha, Instructor, ProgramaFormacion
from app.services import catalogo_formacion as catalogo
from app.services.google_oauth import ErrorAutenticacion, IdentidadGoogle


class FakeProveedorGoogleOAuth:
    """Typed double of ProveedorOAuthGoogle."""

    def __init__(self):
        self.identidad = IdentidadGoogle(sub='g-1', correo='nuevo@gmail.com', nombre='Nora Nueva',
                                         correo_verificado=True)
        self.falla_url = False
        self.falla_intercambio = False
        self.recibido = {}

    def construir_url_autorizacion(self, *, state, code_challenge, redirect_uri):
        if self.falla_url:
            raise ErrorAutenticacion('sin cliente')
        self.recibido.update(state=state, code_challenge=code_challenge, redirect_uri=redirect_uri)
        return f'https://accounts.example/auth?state={state}'

    def intercambiar_codigo(self, *, code, code_verifier, redirect_uri):
        if self.falla_intercambio:
            raise ErrorAutenticacion('rechazado')
        self.recibido.update(code=code, code_verifier=code_verifier)
        return self.identidad


class BaseGoogle(unittest.TestCase):
    CONFIG = {}

    def setUp(self):
        self.app = create_app({
            'TESTING': True, 'SQLALCHEMY_DATABASE_URI': 'sqlite:///:memory:', 'SQLALCHEMY_ENGINE_OPTIONS': {},
            'WTF_CSRF_ENABLED': False, 'RATELIMIT_ENABLED': False,
            'GOOGLE_CLIENT_ID': 'cid', 'GOOGLE_CLIENT_SECRET': 'sec', 'GOOGLE_REDIRECT_URI': '',
            'PUBLIC_BASE_URL': '', 'ADMIN_EMAIL': 'jefe@gmail.com', 'GOOGLE_DOMINIOS_PERMITIDOS': '',
            **self.CONFIG,
        })
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.create_all()
        self.proveedor = FakeProveedorGoogleOAuth()
        self.app.extensions['google_oauth'] = self.proveedor
        self.client = self.app.test_client()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def iniciar(self, siguiente=None):
        url = '/auth/google/iniciar' + (f'?next={siguiente}' if siguiente else '')
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 302)
        return parse_qs(urlparse(resp.headers['Location']).query)['state'][0]

    def callback(self, **params):
        return self.client.get('/auth/google/callback', query_string=params)

    def ingresar(self, siguiente=None):
        return self.callback(state=self.iniciar(siguiente), code='abc')

    def local(self, correo, rol='colaborador', **extra):
        inst = Instructor(nombre='Local', correo=correo, rol=rol, **extra)
        inst.set_password('Clave123!')
        db.session.add(inst)
        db.session.commit()
        return inst


class FlujoGoogleTest(BaseGoogle):
    def test_registro_nuevo_lleva_a_completar_perfil(self):
        resp = self.ingresar()
        self.assertEqual(resp.status_code, 302)
        nuevo = Instructor.query.filter_by(correo='nuevo@gmail.com').one()
        self.assertEqual((nuevo.google_sub, nuevo.origen, nuevo.rol, nuevo.perfil_completo),
                         ('g-1', 'google', 'colaborador', False))
        self.assertFalse(nuevo.check_password(''))
        self.assertTrue(self.proveedor.recibido['redirect_uri'].endswith('/auth/google/callback'))
        self.assertTrue(self.proveedor.recibido['code_verifier'])
        self.assertIn('/perfil/completar', self.client.get('/instructor/').headers['Location'])

    def test_vuelve_al_destino_interno(self):
        self.local('nuevo@gmail.com')
        resp = self.ingresar('/programacion/equipos/')
        self.assertTrue(resp.headers['Location'].endswith('/programacion/equipos/'))

    def test_segundo_ingreso_por_sub_y_admin_por_correo(self):
        self.proveedor.identidad = IdentidadGoogle('g-9', 'jefe@gmail.com', 'Jefe', True)
        self.ingresar()
        self.client.post('/logout')
        self.ingresar()
        jefe = Instructor.query.filter_by(google_sub='g-9').one()
        self.assertEqual((jefe.rol, Instructor.query.count()), ('admin', 1))

    def test_vincula_cuenta_local_conservando_id_y_rol(self):
        local = self.local('nuevo@gmail.com', rol='coordinacion')
        self.ingresar()
        vinculada = db.session.get(Instructor, local.id)
        self.assertEqual((vinculada.google_sub, vinculada.origen, vinculada.rol, vinculada.perfil_completo),
                         ('g-1', 'google', 'coordinacion', True))
        self.assertTrue(vinculada.check_password('Clave123!'))

    def test_conflicto_de_identidad(self):
        self.local('nuevo@gmail.com', google_sub='otro-sub')
        resp = self.ingresar()
        self.assertIn('auth_error=cuenta_conflicto', resp.headers['Location'])
        self.assertIn('otra cuenta de Google', self.client.get(resp.headers['Location']).get_data(as_text=True))

    def test_cuenta_inactiva(self):
        self.local('nuevo@gmail.com', activo=False)
        self.assertIn('auth_error=cuenta_inactiva', self.ingresar().headers['Location'])

    def test_cancelacion_y_error_de_google(self):
        self.assertIn('auth_error=google_cancelado', self.callback(error='access_denied').headers['Location'])
        self.assertIn('auth_error=google_error', self.callback(error='server_error').headers['Location'])
        self.proveedor.falla_intercambio = True
        self.assertIn('auth_error=google_error', self.ingresar().headers['Location'])
        self.proveedor.falla_url = True
        self.assertIn('auth_error=google_error', self.client.get('/auth/google/iniciar').headers['Location'])

    def test_estado_manipulado_vencido_o_sin_codigo(self):
        self.iniciar()
        self.assertEqual(self.callback(state='falso', code='x').status_code, 400)
        self.assertEqual(self.callback(state='x', code='x').status_code, 400)
        estado = self.iniciar()
        self.assertEqual(self.callback(state=estado).status_code, 400)
        estado = self.iniciar()
        with self.client.session_transaction() as sess:
            sess['google_oauth'] = {**sess['google_oauth'], 'expira': 0}
        self.assertEqual(self.callback(state=estado, code='x').status_code, 400)

    def test_ya_autenticado_va_al_panel(self):
        self.ingresar()
        self.assertNotIn('accounts.example', self.client.get('/auth/google/iniciar').headers['Location'])

    def test_login_muestra_boton_google(self):
        html = self.client.get('/login').get_data(as_text=True)
        self.assertIn('Continuar con Google', html)
        self.assertIn('Continuar con Google', self.client.get('/registro').get_data(as_text=True))


class DominioYConfigTest(BaseGoogle):
    CONFIG = {'GOOGLE_DOMINIOS_PERMITIDOS': 'sena.edu.co', 'PUBLIC_BASE_URL': 'https://panel.example'}

    def test_dominio_no_permitido_y_url_publica(self):
        resp = self.ingresar()
        self.assertIn('auth_error=dominio_no_permitido', resp.headers['Location'])
        self.assertEqual(self.proveedor.recibido['redirect_uri'], 'https://panel.example/auth/google/callback')
        self.assertEqual(Instructor.query.count(), 0)


class RedirectFijoTest(BaseGoogle):
    CONFIG = {'GOOGLE_REDIRECT_URI': 'https://fijo.example/cb'}

    def test_redirect_configurado(self):
        self.iniciar()
        self.assertEqual(self.proveedor.recibido['redirect_uri'], 'https://fijo.example/cb')


class SinGoogleTest(BaseGoogle):
    CONFIG = {'GOOGLE_CLIENT_ID': '', 'GOOGLE_CLIENT_SECRET': ''}

    def test_boton_oculto_y_ruta_avisa(self):
        self.assertNotIn('Continuar con Google', self.client.get('/login').get_data(as_text=True))
        resp = self.client.get('/auth/google/iniciar')
        self.assertIn('auth_error=google_no_configurado', resp.headers['Location'])

    def test_adaptador_real_por_defecto(self):
        from app.routes.auth_google import proveedor_google
        from app.services.google_oauth import AdaptadorGoogleOAuth
        del self.app.extensions['google_oauth']
        with self.app.test_request_context():
            self.assertIsInstance(proveedor_google(), AdaptadorGoogleOAuth)


class PerfilCarreraEquipoTest(BaseGoogle):
    def setUp(self):
        super().setUp()
        catalogo.sembrar_catalogo()

    def _nuevo(self):
        self.ingresar()
        return Instructor.query.filter_by(correo='nuevo@gmail.com').one()

    def test_carrera_del_catalogo_asigna_equipo_del_area(self):
        nuevo = self._nuevo()
        resp = self.client.post('/perfil/completar', data={'nombre': 'Nora N.', 'carrera': 'ingenieria de sistemas'})
        self.assertEqual(resp.status_code, 302)
        db.session.refresh(nuevo)
        self.assertEqual((nuevo.nombre, nuevo.perfil_completo, nuevo.carrera.nombre, nuevo.equipo.nombre),
                         ('Nora N.', True, 'Ingeniería de Sistemas', 'Sistemas'))
        self.assertEqual(nuevo.carrera_nombre, 'Ingeniería de Sistemas')
        self.assertEqual(self.client.get('/perfil/completar').status_code, 302)

    def test_otra_carrera_queda_sin_equipo(self):
        nuevo = self._nuevo()
        self.client.post('/perfil/completar', data={'nombre': 'Nora', 'carrera': 'Otra', 'carrera_otra': 'Astronomía'})
        db.session.refresh(nuevo)
        self.assertEqual((nuevo.carrera_id, nuevo.carrera_otra, nuevo.equipo_id), (None, 'Astronomía', None))
        self.assertEqual(nuevo.carrera_nombre, 'Astronomía')

    def test_no_reemplaza_equipo_existente(self):
        nuevo = self._nuevo()
        contable = EquipoEjecutor.query.filter_by(nombre='Contable').one()
        nuevo.equipo_id = contable.id
        db.session.commit()
        self.client.post('/perfil/completar', data={'nombre': 'Nora', 'carrera': 'Enfermería'})
        db.session.refresh(nuevo)
        self.assertEqual(nuevo.equipo_id, contable.id)

    def test_validacion_y_formulario(self):
        self._nuevo()
        self.assertIn('lista-carreras', self.client.get('/perfil/completar').get_data(as_text=True))
        self.assertEqual(self.client.post('/perfil/completar', data={'nombre': '', 'carrera': ''}).status_code, 400)

    def test_sin_sesion_va_al_login(self):
        self.assertIn('/login', self.client.get('/perfil/completar').headers['Location'])

    def test_registro_local_pide_perfil(self):
        self.client.post('/registro', data={'nombre': 'Luis', 'correo': 'luis@sena.edu.co', 'password': 'Clave123!'})
        self.assertFalse(Instructor.query.filter_by(correo='luis@sena.edu.co').one().perfil_completo)

    def test_coordinacion_mueve_y_colaborador_no(self):
        nuevo = self._nuevo()
        self.client.post('/perfil/completar', data={'nombre': 'Nora', 'carrera': 'Zootecnia'})
        self.client.post('/logout')
        agricola = EquipoEjecutor.query.filter_by(nombre='Agrícola').one()
        db.session.refresh(nuevo)
        self.assertEqual(nuevo.equipo.nombre, 'Pecuaria')
        coord = self.local('coord@sena.edu.co', rol='coordinacion')
        with self.client.session_transaction() as sess:
            sess['_user_id'] = f'{coord.id}:1'
        html = self.client.get('/programacion/equipos/').get_data(as_text=True)
        self.assertIn('Nora (Zootecnia)', html)
        self.client.post('/programacion/equipos/miembros', data={'instructor_id': nuevo.id, 'equipo_id': agricola.id})
        db.session.refresh(nuevo)
        self.assertEqual(nuevo.equipo_id, agricola.id)


class CatalogoYFichasTest(BaseGoogle):
    def test_semilla_idempotente_y_respeta_fusiones(self):
        creados = catalogo.sembrar_catalogo()
        self.assertEqual((creados['nodos'], creados['areas'], creados['equipos']), (4, 34, 34))
        sistemas = EquipoEjecutor.query.filter_by(nombre='Sistemas').one()
        adso = AreaFormacion.query.filter_by(nombre='Análisis y Desarrollo de Software (ADSO)').one()
        adso.equipo_id = sistemas.id
        db.session.commit()
        self.assertEqual(sum(catalogo.sembrar_catalogo().values()), 0)
        self.assertEqual(adso.equipo_id, sistemas.id)
        self.assertGreater(Carrera.query.count(), 70)
        self.assertEqual(ProgramaFormacion.query.filter_by(codigo='228118').one().area.nombre, adso.nombre)
        catalogo.asegurar_catalogo()
        self.assertEqual(AreaFormacion.query.count(), 34)

    def test_reutiliza_equipo_con_el_mismo_nombre(self):
        db.session.add(EquipoEjecutor(nombre='Contable'))
        db.session.commit()
        self.assertEqual(catalogo.sembrar_catalogo()['equipos'], 33)

    def test_area_para_carrera(self):
        catalogo.sembrar_catalogo()
        self.assertEqual(catalogo.area_para_carrera(Carrera.query.filter_by(nombre='Enfermería').one(), None).nombre,
                         'Salud')
        self.assertEqual(catalogo.area_para_carrera(None, 'Licenciado en inglés').nombre, 'Inglés')
        self.assertIsNone(catalogo.area_para_carrera(None, 'Astronomía'))

    def test_ficha_toma_equipo_del_programa_y_backfill(self):
        self.assertIsNone(catalogo.equipo_para_programa(db.session.connection(), '228118', 'ADSO'))
        resp = self.local('resp@sena.edu.co').id
        sin_catalogo = Ficha(codigo='3000000', codigo_programa='228118', nombre_programa='ADSO', instructor_id=resp)
        db.session.add(sin_catalogo)
        db.session.commit()
        self.assertIsNone(sin_catalogo.equipo_id)
        catalogo.sembrar_catalogo()
        por_codigo = Ficha(codigo='3000001', codigo_programa='228118', nombre_programa='X', instructor_id=resp)
        por_nombre = Ficha(codigo='3000002', nombre_programa='Técnico en Enfermería', instructor_id=resp)
        db.session.add_all([por_codigo, por_nombre])
        db.session.commit()
        self.assertEqual(por_codigo.equipo.nombre, 'Análisis y Desarrollo de Software (ADSO)')
        self.assertEqual(por_nombre.equipo.nombre, 'Salud')
        self.assertEqual(catalogo.asignar_equipos_a_fichas_sin_equipo(), 1)
        self.assertEqual(sin_catalogo.equipo.nombre, 'Análisis y Desarrollo de Software (ADSO)')

    def test_script_de_semilla(self):
        import importlib.util
        import os
        ruta = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'scripts', 'seed_catalogo_formacion.py')
        spec = importlib.util.spec_from_file_location('seed_catalogo', ruta)
        modulo = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(modulo)
        self.assertTrue(callable(modulo.main))


class RegistroModularTest(unittest.TestCase):
    """The route registrars attach their endpoints to any blueprint."""

    def test_registrar_rutas_google_y_perfil(self):
        from flask import Blueprint, Flask

        from app.routes.auth_google import registrar_rutas_google
        from app.routes.perfil import registrar_rutas_perfil
        from app.services.google_oauth import ProveedorOAuthGoogle

        blueprint = Blueprint('auth', __name__)
        registrar_rutas_google(blueprint)
        registrar_rutas_perfil(blueprint)
        app = Flask(__name__)
        app.register_blueprint(blueprint)
        reglas = {r.endpoint: r.rule for r in app.url_map.iter_rules() if r.endpoint.startswith('auth.')}
        self.assertEqual(reglas, {'auth.google_iniciar': '/auth/google/iniciar',
                                  'auth.google_callback': '/auth/google/callback',
                                  'auth.completar_perfil': '/perfil/completar'})
        # The protocol stubs only declare the contract.
        self.assertIsNone(ProveedorOAuthGoogle.construir_url_autorizacion(
            None, state='s', code_challenge='c', redirect_uri='r'))
        self.assertIsNone(ProveedorOAuthGoogle.intercambiar_codigo(None, code='c', code_verifier='v', redirect_uri='r'))
