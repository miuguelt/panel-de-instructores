"""Pruebas para última conexión y perfil de fichas cargadas en el panel de administración."""

import unittest
from datetime import datetime, timedelta

from flask import g

from app import create_app, db
from app.models.archivo_ficha import TIPO_PLANEACION, TIPO_REPORTE_JUICIOS, ArchivoFichaVersion
from app.models.ficha import Ficha
from app.models.ficha_instructor import FichaInstructor
from app.models.instructor import Instructor


class AdminPerfilesConexionTestCase(unittest.TestCase):
    """Verifica el seguimiento de última conexión, perfil de fichas cargadas y acceso de coordinación."""

    def setUp(self):
        self.app = create_app({
            'TESTING': True,
            'SQLALCHEMY_DATABASE_URI': 'sqlite:///:memory:',
            'SQLALCHEMY_ENGINE_OPTIONS': {},
            'WTF_CSRF_ENABLED': False,
            'RATELIMIT_ENABLED': False,
            'PERMANENT_SESSION_LIFETIME': timedelta(days=365),
        })
        self.contexto = self.app.app_context()
        self.contexto.push()
        db.create_all()

        self.admin = Instructor(
            nombre='Admin Principal',
            correo='admin@sena.edu.co',
            rol='admin',
            activo=True,
        )
        self.admin.set_password('AdminPass123!')

        self.coordinador = Instructor(
            nombre='Coordinadora Académica',
            correo='coordinacion@sena.edu.co',
            rol='coordinacion',
            activo=True,
        )
        self.coordinador.set_password('CoordPass123!')

        self.instructor = Instructor(
            nombre='Instructor Carga',
            correo='instructor@sena.edu.co',
            rol='colaborador',
            activo=True,
        )
        self.instructor.set_password('InstPass123!')

        self.sin_fichas = Instructor(
            nombre='Instructor Nuevo',
            correo='nuevo@sena.edu.co',
            rol='colaborador',
            activo=True,
        )
        self.sin_fichas.set_password('NuevoPass123!')

        db.session.add_all([self.admin, self.coordinador, self.instructor, self.sin_fichas])
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.contexto.pop()

    def _login(self, cliente, correo, password):
        g.pop('_login_user', None)
        return cliente.post('/login', data={'correo': correo, 'password': password})

    def test_login_registra_ultima_conexion_y_se_muestra_en_listado(self):
        """Al iniciar sesión se registra ultima_conexion y aparece formateada en el panel."""
        self.assertIsNone(self.instructor.ultima_conexion)
        cliente_inst = self.app.test_client()
        resp_login = self._login(cliente_inst, self.instructor.correo, 'InstPass123!')
        self.assertEqual(resp_login.status_code, 302)

        db.session.refresh(self.instructor)
        self.assertIsNotNone(self.instructor.ultima_conexion)

        cliente_admin = self.app.test_client()
        self._login(cliente_admin, self.admin.correo, 'AdminPass123!')
        resp = cliente_admin.get('/admin/instructores')
        self.assertEqual(resp.status_code, 200)
        html = resp.data.decode('utf-8')
        self.assertIn('Última conexión', html)
        self.assertIn('Sin registro', html)  # Para sin_fichas / coordinador que no han entrado
        self.assertIn('Ver perfil', html)

    def test_before_request_actualiza_ultima_conexion_con_umbral(self):
        """Las peticiones autenticadas actualizan ultima_conexion si han pasado más de 5 minutos."""
        cliente = self.app.test_client()
        self._login(cliente, self.instructor.correo, 'InstPass123!')

        antigua = datetime(2025, 1, 1, 12, 0, 0)
        db.session.execute(
            db.update(Instructor)
            .where(Instructor.id == self.instructor.id)
            .values(ultima_conexion=antigua)
        )
        db.session.commit()

        g.pop('_login_user', None)
        resp = cliente.get('/instructor/')
        self.assertEqual(resp.status_code, 200)
        db.session.refresh(self.instructor)
        self.assertGreater(self.instructor.ultima_conexion, antigua)

    def test_coordinador_accede_panel_y_perfil_pero_no_acciones_admin(self):
        """Coordinación ve Administración, consulta el listado y perfiles, pero recibe 403 en cambios de rol/clave."""
        cliente_coord = self.app.test_client()
        self._login(cliente_coord, self.coordinador.correo, 'CoordPass123!')

        resp_nav = cliente_coord.get('/instructor/')
        self.assertEqual(resp_nav.status_code, 200)
        self.assertIn('/admin/instructores', resp_nav.data.decode('utf-8'))

        resp_lista = cliente_coord.get('/admin/instructores')
        self.assertEqual(resp_lista.status_code, 200)
        html_lista = resp_lista.data.decode('utf-8')
        self.assertIn('Ver perfil', html_lista)
        self.assertNotIn('Restablecer clave', html_lista)

        resp_perfil = cliente_coord.get(f'/admin/instructores/{self.instructor.id}')
        self.assertEqual(resp_perfil.status_code, 200)
        self.assertIn(self.instructor.nombre, resp_perfil.data.decode('utf-8'))

        # Acciones exclusivas de admin siguen bloqueadas con 403
        self.assertEqual(
            cliente_coord.post(
                f'/admin/instructores/{self.instructor.id}/rol',
                data={'rol': 'admin'},
            ).status_code,
            403,
        )
        self.assertEqual(
            cliente_coord.post(
                f'/admin/instructores/{self.instructor.id}/restablecer-clave',
            ).status_code,
            403,
        )

    def test_colaborador_no_accede_al_perfil(self):
        """Un instructor colaborador recibe 403 al intentar abrir un perfil administrativo."""
        cliente_colab = self.app.test_client()
        self._login(cliente_colab, self.instructor.correo, 'InstPass123!')
        resp = cliente_colab.get(f'/admin/instructores/{self.admin.id}')
        self.assertEqual(resp.status_code, 403)

    def test_perfil_muestra_fichas_cargadas_archivos_y_colaboraciones(self):
        """El perfil muestra fichas propias, fichas donde cargó archivos y colaboraciones."""
        ficha_propia = Ficha(
            codigo='2900101',
            codigo_ficha='2900101',
            nombre_programa='Análisis y Desarrollo de Software',
            instructor_id=self.instructor.id,
        )
        ficha_tercero_con_archivo = Ficha(
            codigo='2900202',
            codigo_ficha='2900202',
            nombre_programa='Gestión de Redes de Datos',
            instructor_id=self.admin.id,
        )
        ficha_solo_colab = Ficha(
            codigo='2900303',
            codigo_ficha='2900303',
            nombre_programa='Contabilización de Operaciones',
            instructor_id=self.admin.id,
        )
        db.session.add_all([ficha_propia, ficha_tercero_con_archivo, ficha_solo_colab])
        db.session.flush()

        db.session.add(FichaInstructor(ficha_id=ficha_solo_colab.id, instructor_id=self.instructor.id))
        db.session.add(ArchivoFichaVersion(
            ficha_id=ficha_propia.id,
            instructor_id=self.instructor.id,
            tipo=TIPO_REPORTE_JUICIOS,
            version=1,
            nombre_archivo='juicios_2900101.xls',
            ruta_archivo='fichas/1/juicios.xls',
            estado='procesado',
        ))
        db.session.add(ArchivoFichaVersion(
            ficha_id=ficha_tercero_con_archivo.id,
            instructor_id=self.instructor.id,
            tipo=TIPO_PLANEACION,
            version=1,
            nombre_archivo='planeacion_2900202.xlsx',
            ruta_archivo='fichas/2/planeacion.xlsx',
            estado='procesado',
        ))
        db.session.commit()

        cliente_coord = self.app.test_client()
        self._login(cliente_coord, self.coordinador.correo, 'CoordPass123!')

        resp = cliente_coord.get(f'/admin/instructores/{self.instructor.id}')
        self.assertEqual(resp.status_code, 200)
        html = resp.data.decode('utf-8')
        self.assertIn('2900101', html)
        self.assertIn('Análisis y Desarrollo de Software', html)
        self.assertIn('juicios_2900101.xls', html)
        self.assertIn('2900202', html)
        self.assertIn('planeacion_2900202.xlsx', html)
        self.assertIn('2900303', html)

        # Usuario sin fichas cargadas ni archivos
        resp_vacio = cliente_coord.get(f'/admin/instructores/{self.sin_fichas.id}')
        self.assertEqual(resp_vacio.status_code, 200)
        self.assertIn('aún no ha cargado fichas', resp_vacio.data.decode('utf-8'))

        # Usuario inexistente -> 404
        resp_404 = cliente_coord.get('/admin/instructores/999999')
        self.assertEqual(resp_404.status_code, 404)


if __name__ == '__main__':
    unittest.main()
