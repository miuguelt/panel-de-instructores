"""La caché de bytecode Jinja de la suite se comparte entre apps y no llega a producción."""

from jinja2 import DictLoader, Environment

from app import CachePlantillasMemoria, _CACHE_PLANTILLAS_PRUEBAS, create_app


def test_cache_nueva_empieza_vacia_y_guarda_lo_compilado():
    cache = CachePlantillasMemoria()
    assert cache.datos == {}
    entorno = Environment(loader=DictLoader({'saludo.html': 'Hola {{ nombre }}'}), bytecode_cache=cache)
    assert entorno.get_template('saludo.html').render(nombre='Ana') == 'Hola Ana'
    assert len(cache.datos) == 1


def test_otro_entorno_reutiliza_el_bytecode_guardado():
    cache = CachePlantillasMemoria()
    plantillas = {'saludo.html': 'Hola {{ nombre }}'}
    Environment(loader=DictLoader(plantillas), bytecode_cache=cache).get_template('saludo.html')
    guardado = dict(cache.datos)
    segundo = Environment(loader=DictLoader(plantillas), bytecode_cache=cache)
    assert segundo.get_template('saludo.html').render(nombre='Luis') == 'Hola Luis'
    assert cache.datos == guardado


def test_solo_las_apps_de_prueba_usan_la_cache_compartida():
    prueba = create_app({'TESTING': True, 'SQLALCHEMY_DATABASE_URI': 'sqlite:///:memory:'})
    assert prueba.jinja_env.bytecode_cache is _CACHE_PLANTILLAS_PRUEBAS
    normal = create_app({'TESTING': False, 'SQLALCHEMY_DATABASE_URI': 'sqlite:///:memory:'})
    assert normal.jinja_env.bytecode_cache is None
