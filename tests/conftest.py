"""Aísla los servicios de prueba y registra invocaciones reales de producción."""

import atexit
import json
import os
from pathlib import Path
import secrets
import shutil
import sys
import tempfile

import pytest


# Los procesos auxiliares de la suite tampoco deben abrir la base operativa.
os.environ['DATABASE_URL'] = 'sqlite:///:memory:'
os.environ['REDIS_URL'] = ''
# scrypt cuesta ~270 ms por hash y la suite crea miles de cuentas. config.py
# ignora esta variable en producción.
os.environ.setdefault('PASSWORD_HASH_METHOD', 'pbkdf2:sha256:1')
# Cada proceso (incluidos los workers de pytest-xdist) escribe en su propia
# carpeta temporal y nunca en uploads/ del proyecto.
if not os.environ.get('UPLOAD_FOLDER'):
    _uploads_prueba = tempfile.mkdtemp(prefix='panel-uploads-')
    os.environ['UPLOAD_FOLDER'] = _uploads_prueba
    atexit.register(shutil.rmtree, _uploads_prueba, ignore_errors=True)
if not (os.environ.get('SECRET_KEY') or '').strip():
    os.environ['SECRET_KEY'] = secrets.token_hex(64)


class RegistroFunciones:
    """Registra llamadas, sin copiar argumentos, resultados ni datos personales."""

    def __init__(self, raiz):
        self.raiz = Path(raiz).resolve()
        self.app = os.path.normcase(str(self.raiz / 'app')) + os.sep
        self.runtime = {os.path.normcase(str(self.raiz / nombre)) for nombre in
                        ('config.py', 'worker.py', 'wsgi.py', 'seed_admin.py', 'warmup.py')}
        self.codigos = {}
        self.funciones = {}
        self.actuales = set()
        self.pruebas = set()

    def perfilar(self, frame, evento, _argumento):
        if evento != 'call':
            return
        codigo = frame.f_code
        if codigo not in self.codigos:
            archivo = os.path.normcase(os.path.realpath(codigo.co_filename))
            if not (archivo.startswith(self.app) or archivo in self.runtime):
                self.codigos[codigo] = None
            else:
                relativa = Path(codigo.co_filename).resolve().relative_to(self.raiz).as_posix()
                posiciones = sorted({pos for pos in codigo.co_positions()
                                     if pos[2] is not None and pos[3] is not None and pos[3] > pos[2]}) if codigo.co_name == '<lambda>' else []
                clave = (relativa, codigo.co_firstlineno, codigo.co_name, tuple(posiciones))
                self.codigos[codigo] = clave
                self.funciones.setdefault(clave, {'archivo': relativa, 'linea_inicio': codigo.co_firstlineno,
                    'nombre': codigo.co_name, 'posiciones': posiciones, 'pruebas': set()})
        clave = self.codigos[codigo]
        if clave is not None:
            self.actuales.add(clave)

    def confirmar(self, identificador):
        self.pruebas.add(identificador)
        for clave in self.actuales:
            self.funciones[clave]['pruebas'].add(identificador)

    def reporte(self):
        funciones = [dict(funcion, pruebas=sorted(funcion['pruebas']))
                     for funcion in self.funciones.values() if funcion['pruebas']]
        return {'pruebas_aprobadas': len(self.pruebas),
                'funciones': sorted(funciones, key=lambda f: (f['archivo'], f['linea_inicio'], f['nombre']))}

    def guardar(self, destino, parciales=()):
        escribir_reporte(destino, fusionar_reportes([self.reporte(), *parciales]))


def escribir_reporte(destino, reporte):
    ruta = Path(destino)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(json.dumps(reporte, ensure_ascii=False, indent=2), encoding='utf-8')


def fusionar_reportes(reportes):
    """Une los registros de varios procesos (pytest-xdist) sin duplicar pruebas."""
    funciones = {}
    total = 0
    for reporte in reportes:
        total += reporte.get('pruebas_aprobadas', 0)
        for funcion in reporte.get('funciones', []):
            clave = (funcion['archivo'], funcion['linea_inicio'], funcion['nombre'],
                     tuple(tuple(pos) for pos in funcion.get('posiciones', [])))
            actual = funciones.setdefault(clave, dict(funcion, pruebas=set()))
            actual['pruebas'].update(funcion['pruebas'])
    unidas = [dict(funcion, pruebas=sorted(funcion['pruebas'])) for funcion in funciones.values()]
    return {'pruebas_aprobadas': total,
            'funciones': sorted(unidas, key=lambda f: (f['archivo'], f['linea_inicio'], f['nombre']))}


def ruta_parcial(destino, trabajador):
    ruta = Path(destino)
    return ruta.with_name(f'{ruta.stem}.{trabajador}{ruta.suffix}')


def parciales_existentes(destino):
    ruta = Path(destino)
    return sorted(ruta.parent.glob(f'{ruta.stem}.gw*{ruta.suffix}'))


def pytest_addoption(parser):
    parser.addoption('--function-calls-json', default=None,
                     help='Registra funciones y callbacks realmente invocados por pruebas aprobadas.')


def pytest_configure(config):
    destino = config.getoption('--function-calls-json')
    config.registro_funciones = RegistroFunciones(config.rootpath) if destino else None
    if destino and not hasattr(config, 'workerinput'):
        # El proceso principal descarta parciales de corridas anteriores antes
        # de que arranquen los workers de pytest-xdist.
        for parcial in parciales_existentes(destino):
            parcial.unlink()


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_protocol(item, nextitem):
    registro = item.config.registro_funciones
    if registro is None:
        yield
        return
    registro.actuales = set()
    anterior = sys.getprofile()
    sys.setprofile(registro.perfilar)
    try:
        yield
    finally:
        sys.setprofile(anterior)
    informes = getattr(item, 'informes_funciones', {})
    if informes.get('call') == 'passed' and all(resultado == 'passed' for resultado in informes.values()):
        registro.confirmar(item.nodeid)


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    resultado = yield
    informe = resultado.get_result()
    if not hasattr(item, 'informes_funciones'):
        item.informes_funciones = {}
    item.informes_funciones[informe.when] = informe.outcome


def pytest_sessionfinish(session, exitstatus):
    registro = session.config.registro_funciones
    if registro is None:
        return
    destino = session.config.getoption('--function-calls-json')
    trabajador = getattr(session.config, 'workerinput', {}).get('workerid')
    if trabajador:
        escribir_reporte(ruta_parcial(destino, trabajador), registro.reporte())
        return
    archivos = parciales_existentes(destino)
    parciales = [json.loads(archivo.read_text(encoding='utf-8')) for archivo in archivos]
    registro.guardar(destino, parciales)
    for archivo in archivos:
        archivo.unlink()
