"""Valida que toda función nueva o modificada en Git cuente con su prueba respectiva.

Cumple con la Regla 5.0 de DevBrain: no se permite consolidar código de producción
sin que cada función nueva esté acompañada de sus pruebas automatizadas y ejecutada
con aserciones observables.

El registro de invocaciones (``test-results/function-calls.json``) es una caché: una
copia vieja decía "sin prueba" de funciones que sí estaban probadas. Por eso, cuando
el registro no cubre las funciones del diff o es anterior al último cambio del módulo,
la compuerta ejecuta las pruebas relacionadas, fusiona las invocaciones reales y solo
después decide. La caché vieja ya no puede bloquear un commit por sí sola.
"""

import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

DIRECTORIOS_FUENTE = ('app', 'worker.py')
RUTAS_EVIDENCIA = ('test-results/function-calls.json', 'test-results/calls.json')
# FastVerify (gate de DevBrain) deja aquí las invocaciones de su corrida de
# pytest; se reutilizan para no ejecutar las mismas pruebas dos veces por commit.
RUTA_EVIDENCIA_GATE = 'test-results/function-calls.fastverify.json'
MAX_ARCHIVOS_PRUEBA = 24
TAMANO_LOTE = 6
TIEMPO_LIMITE_SEGUNDOS = 600
VARIABLE_TIEMPO = 'DEVBRAIN_FUNCIONES_TIEMPO'
TOLERANCIA_MTIME = 1.0
# El carril local excluye las pruebas `slow`: una sola transferencia de 2 GiB
# costaba ~60 s por commit. Siguen cubiertas por el CI y por la corrida nocturna.
CONFIGURACIONES_PYTEST = ('pytest.ini', 'pyproject.toml', 'setup.cfg', 'tox.ini')
# Serial, la suite de `panel de instructores` tarda ~20 min; con xdist, ~2 min.
# Los lotes pequeños no compensan el arranque de workers.
PARALELISMO_MINIMO_ARCHIVOS = 4
PARALELISMO_WORKERS = 4
COMANDO_EVIDENCIA_COMPLETA = (
    'python -m pytest tests/ -q -p no:cacheprovider '
    '--function-calls-json=test-results/function-calls.json'
)


def tiempo_limite_por_defecto(entorno=None):
    """Presupuesto total de pytest: la variable de entorno manda si es un entero positivo."""
    valor = (os.environ if entorno is None else entorno).get(VARIABLE_TIEMPO, '').strip()
    if valor.isdigit() and int(valor) > 0:
        return int(valor)
    return TIEMPO_LIMITE_SEGUNDOS


def obtener_diff_git(referencia=None, en_stage=False):
    """Obtiene la salida de git diff según los argumentos proporcionados."""
    comando = ['git', 'diff', '-U0']
    if en_stage:
        comando.append('--cached')
    elif referencia:
        comando.append(referencia)
    else:
        try:
            staged = subprocess.check_output(['git', 'diff', '--cached', '--name-only'], text=True).strip()
            if staged:
                comando.append('--cached')
            else:
                comando.append('HEAD')
        except subprocess.SubprocessError:
            pass

    try:
        resultado = subprocess.run(
            comando,
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='replace',
            check=False,
        )
        return resultado.stdout
    except Exception as exc:
        sys.stderr.write(f'Error al ejecutar git diff: {exc}\n')
        return ''


def extraer_funciones_nuevas_diff(diff_texto, directorios_fuente=DIRECTORIOS_FUENTE):
    """Identifica las funciones agregadas en el diff dentro de los directorios de producción."""
    funciones_nuevas = []
    archivo_actual = None
    es_fuente = False
    clase_actual = None
    patron_clase = re.compile(r'^class\s+([A-Za-z0-9_]+)\b')

    lineas = diff_texto.splitlines()
    for linea in lineas:
        if linea.startswith('+++ b/'):
            archivo_actual = linea[6:].strip().replace('\\', '/')
            es_fuente = any(
                archivo_actual.startswith(d + '/') or archivo_actual == d
                for d in directorios_fuente
            ) and not archivo_actual.startswith('tests/') and not archivo_actual.startswith('migrations/')
            clase_actual = None
            continue

        if not es_fuente or not archivo_actual:
            continue

        if linea.startswith('@@'):
            # Git pone en la cabecera del bloque la última línea sin sangría
            # anterior: si es una clase, los métodos del bloque le pertenecen.
            contexto = patron_clase.match(linea.split('@@')[-1].strip()) if linea.count('@@') >= 2 else None
            clase_actual = contexto.group(1) if contexto else None
            continue

        if linea.startswith('+') and not linea.startswith('+++'):
            contenido = linea[1:]
            if contenido and not contenido[0].isspace():
                nueva_clase = patron_clase.match(contenido)
                clase_actual = nueva_clase.group(1) if nueva_clase else None
            coincidencia = re.match(r'^(\s*)(?:async\s+)?def\s+([a-zA-Z0-9_]+)\s*\(', contenido)
            if coincidencia:
                nombre_funcion = coincidencia.group(2)
                funcion = {
                    'archivo': archivo_actual,
                    'nombre': nombre_funcion,
                    'linea_declaracion': contenido.strip(),
                }
                if coincidencia.group(1) and clase_actual:
                    funcion['clase'] = clase_actual
                funciones_nuevas.append(funcion)

    return funciones_nuevas


def _es_archivo_fuente(ruta, directorios_fuente=DIRECTORIOS_FUENTE):
    """Indica si una ruta del diff pertenece al código de producción vigilado."""
    if not ruta or ruta.startswith(('tests/', 'migrations/')):
        return False
    return any(ruta.startswith(d + '/') or ruta == d for d in directorios_fuente)


def extraer_firmas_eliminadas_diff(diff_texto, directorios_fuente=DIRECTORIOS_FUENTE):
    """Devuelve las declaraciones ``def`` retiradas del código de producción en el diff."""
    firmas = set()
    es_fuente = False
    for linea in diff_texto.splitlines():
        if linea.startswith('--- '):
            origen = linea[4:].strip().replace('\\', '/')
            origen = origen[2:] if origen.startswith('a/') else origen
            es_fuente = _es_archivo_fuente(origen, directorios_fuente)
            continue
        if linea.startswith('+++ '):
            continue
        if es_fuente and linea.startswith('-'):
            contenido = linea[1:]
            if re.match(r'^\s*(?:async\s+)?def\s+[a-zA-Z0-9_]+\s*\(', contenido):
                firmas.add(contenido.strip())
    return firmas


def separar_funciones_movidas(funciones, diff_texto, directorios_fuente=DIRECTORIOS_FUENTE):
    """Separa las funciones realmente nuevas de las que solo cambiaron de archivo.

    Una función es "movida" cuando su declaración aparece idéntica (misma firma)
    como retirada en otro punto del mismo diff: es un refactor de modularidad, no
    código nuevo. Un cambio de nombre o de firma sigue contando como nuevo.
    """
    retiradas = extraer_firmas_eliminadas_diff(diff_texto, directorios_fuente)
    nuevas, movidas = [], []
    for item in funciones:
        destino = movidas if item['linea_declaracion'] in retiradas else nuevas
        destino.append(item)
    return nuevas, movidas


def cargar_llamadas(ruta):
    """Lee un registro de invocaciones tolerando archivos ausentes o corruptos."""
    try:
        datos = json.loads(Path(ruta).read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError):
        return {'funciones': []}
    if not isinstance(datos, dict):
        return {'funciones': []}
    return dict(datos, funciones=list(datos.get('funciones') or []))


def fusionar_llamadas(previas, nuevas):
    """Une dos registros: las pruebas se acumulan y la línea más reciente prevalece."""
    por_clave = {}
    entradas = list(previas.get('funciones') or []) + list(nuevas.get('funciones') or [])
    for entrada in entradas:
        if not isinstance(entrada, dict) or not entrada.get('nombre') or not entrada.get('archivo'):
            continue
        clave = (entrada['archivo'], entrada['nombre'])
        anterior = por_clave.get(clave)
        pruebas = set(anterior.get('pruebas') or []) if anterior else set()
        pruebas.update(entrada.get('pruebas') or [])
        fusionada = dict(entrada)
        fusionada['pruebas'] = sorted(pruebas)
        por_clave[clave] = fusionada

    return {
        'pruebas_aprobadas': nuevas.get('pruebas_aprobadas', previas.get('pruebas_aprobadas', 0)),
        'funciones': sorted(
            por_clave.values(),
            key=lambda f: (f.get('archivo', ''), f.get('linea_inicio', 0), f.get('nombre', '')),
        ),
    }


def funciones_probadas_por_gate(raiz):
    """Claves (archivo, nombre) que la corrida reciente de FastVerify ejecutó con pruebas aprobadas."""
    gate = Path(raiz) / RUTA_EVIDENCIA_GATE
    if not gate.is_file():
        return set()
    generado = gate.stat().st_mtime
    claves = set()
    for entrada in cargar_llamadas(gate)['funciones']:
        if not entrada.get('pruebas') or not entrada.get('archivo'):
            continue
        try:
            fuente = (Path(raiz) / entrada['archivo']).stat().st_mtime
        except OSError:
            continue
        # Un fuente editado después de la corrida del gate invalida esa evidencia.
        if fuente <= generado + TOLERANCIA_MTIME:
            claves.add((entrada['archivo'], entrada.get('nombre')))
    return claves


def incorporar_evidencia_gate(raiz, ruta_evidencia):
    """Suma al registro la evidencia de FastVerify y borra el archivo temporal del gate."""
    gate = Path(raiz) / RUTA_EVIDENCIA_GATE
    return _fusionar_temporal(gate, ruta_evidencia) if gate.is_file() else False


def ruta_evidencia_por_defecto(raiz):
    """Prefiere un registro existente y, si no hay ninguno, la ruta que escribe pytest."""
    raiz = Path(raiz)
    for relativa in RUTAS_EVIDENCIA:
        candidata = raiz / relativa
        if candidata.exists():
            return candidata
    return raiz / RUTAS_EVIDENCIA[0]


def seleccionar_pruebas(funciones, raiz, ampliar=False, excluir=()):
    """Elige los archivos de prueba que probablemente ejercitan las funciones del diff.

    La primera pasada prefiere evidencia fuerte: la prueba homónima del módulo
    (``test_<modulo>.py``) y las pruebas que nombran la función. Solo cuando una
    función no tiene ninguna de las dos se recurre a coincidencias débiles por
    prefijo (``test_aprendiz*`` para ``aprendiz_descargas``), que suelen ser suites
    grandes y ajenas: antes llenaban los cupos y agotaban el tiempo límite.
    La pasada ampliada suma las que importan el módulo; se usa solo cuando la
    primera no alcanzó a ejecutar alguna función.
    """
    raiz = Path(raiz).resolve()
    directorio = raiz / 'tests'
    if not directorio.exists():
        return []

    archivos = sorted(p for p in directorio.rglob('test_*.py') if p.is_file())
    if not archivos:
        return []

    excluidos = {Path(p).as_posix() for p in excluir}
    textos = {}
    for archivo in archivos:
        if archivo.relative_to(raiz).as_posix() in excluidos:
            continue
        try:
            textos[archivo] = archivo.read_text(encoding='utf-8', errors='replace').lower()
        except OSError:
            continue

    elegidos = {}

    def elegir(archivo, prioridad):
        if archivo not in elegidos or prioridad < elegidos[archivo]:
            elegidos[archivo] = prioridad

    for item in funciones:
        ruta = item['archivo']
        if not ruta.endswith('.py'):
            continue
        modulo = ruta[:-3].replace('/', '.')
        modulo_clave = modulo.lower()
        partes = modulo.split('.')
        padre = '.'.join(partes[:-1]) or modulo
        mod_stem = partes[-1].lower()
        prefijo = mod_stem.split('_')[0]
        patron_import = re.compile(rf'\bfrom\s+{re.escape(padre)}\s+import\b')
        # Un método se prueba nombrando su clase; los especiales (__init__,
        # __repr__...) casi nunca aparecen por su propio nombre en las pruebas.
        nombres = [item['clase']] if item.get('clase') else []
        if not (item['nombre'].startswith('__') and item['nombre'].endswith('__') and nombres):
            nombres.append(item['nombre'])
        patron_nombre = re.compile(r'\b(?:' + '|'.join(re.escape(n.lower()) for n in nombres) + r')\b')

        fuertes, debiles = [], []
        for archivo, texto in textos.items():
            tallo = archivo.stem.lower()
            if tallo == f'test_{mod_stem}':
                fuertes.append((archivo, 0))
            elif patron_nombre.search(texto):
                fuertes.append((archivo, 1))
            elif tallo.startswith(f'test_{prefijo}') or (len(mod_stem) >= 4 and mod_stem in tallo):
                debiles.append((archivo, 2))
            elif ampliar and (modulo_clave in texto or patron_import.search(texto)):
                debiles.append((archivo, 3))

        # Las coincidencias débiles solo entran si no hay evidencia fuerte, salvo
        # en la pasada ampliada, que existe precisamente para buscar más lejos.
        for archivo, prioridad in fuertes + (debiles if ampliar or not fuertes else []):
            elegir(archivo, prioridad)

    ordenados = sorted(elegidos.keys(), key=lambda p: (elegidos[p], p.name))
    return [
        p.relative_to(raiz).as_posix()
        for p in ordenados[:MAX_ARCHIVOS_PRUEBA]
    ]


def funciones_sin_evidencia(funciones, ruta_evidencia):
    """Funciones del diff que aún no tienen una prueba aprobada registrada."""
    registradas = {
        (entrada.get('archivo'), entrada.get('nombre'))
        for entrada in cargar_llamadas(ruta_evidencia)['funciones']
        if entrada.get('pruebas')
    }
    return [
        item for item in funciones
        if (item['archivo'], item['nombre']) not in registradas
    ]


def motivos_evidencia_desactualizada(funciones, ruta_evidencia, raiz):
    """Explica por qué el registro no sirve como prueba para estas funciones."""
    ruta_evidencia = Path(ruta_evidencia)
    if not ruta_evidencia.exists():
        return ['no hay registro de ejecución de pruebas']

    registradas = {
        (entrada.get('archivo'), entrada.get('nombre'))
        for entrada in cargar_llamadas(ruta_evidencia)['funciones']
        if entrada.get('pruebas')
    }
    modificado = ruta_evidencia.stat().st_mtime

    motivos = []
    for item in funciones:
        if (item['archivo'], item['nombre']) not in registradas:
            motivos.append(f"sin invocación registrada para {item['archivo']}:{item['nombre']}")
            continue
        try:
            fuente = (Path(raiz) / item['archivo']).stat().st_mtime
        except OSError:
            continue
        if modificado + TOLERANCIA_MTIME < fuente:
            motivos.append(f'registro anterior al último cambio de {item["archivo"]}')
            break

    return motivos


def _resolver_python_pruebas(raiz):
    """Prefiere el entorno virtual del proyecto si tiene pytest disponible."""
    raiz = Path(raiz)
    candidatos = (
        raiz / 'venv_win' / 'Scripts' / 'python.exe',
        raiz / '.venv' / 'Scripts' / 'python.exe',
        raiz / 'venv' / 'Scripts' / 'python.exe',
        raiz / '.venv' / 'bin' / 'python',
        raiz / 'venv' / 'bin' / 'python',
    )
    for candidato in candidatos:
        if not candidato.is_file():
            continue
        try:
            probe = subprocess.run(
                [str(candidato), '-c', 'import pytest'],
                capture_output=True,
                timeout=10,
                check=False,
            )
            if probe.returncode == 0:
                return str(candidato)
        except (OSError, subprocess.SubprocessError):
            continue
    return sys.executable


def declara_marcador_slow(raiz):
    """True si el proyecto declara el marcador `slow` en su configuración de pytest.

    Sin esa declaración, `-m "not slow"` falla cuando la configuración usa
    --strict-markers; por eso la exclusión solo se aplica cuando existe.
    """
    for nombre in CONFIGURACIONES_PYTEST:
        ruta = Path(raiz) / nombre
        if not ruta.is_file():
            continue
        try:
            texto = ruta.read_text(encoding='utf-8', errors='replace')
        except OSError:
            continue
        for linea in texto.splitlines():
            limpia = linea.strip()
            # pytest.ini, setup.cfg y tox.ini: `slow: descripción`.
            if re.match(r'^"?slow\s*:', limpia):
                return True
            # pyproject.toml: `markers = ["slow: descripción", ...]`.
            if 'markers' in limpia and re.search(r'slow\s*:', limpia):
                return True
    return False


_XDSIT_CACHE = {}


def _tiene_xdist(python):
    """True si el intérprete de pruebas trae pytest-xdist instalado (se consulta una vez)."""
    if python in _XDSIT_CACHE:
        return _XDSIT_CACHE[python]
    try:
        disponible = subprocess.run(
            [python, '-c', 'import xdist'],
            capture_output=True, text=True, timeout=30, check=False,
        ).returncode == 0
    except (OSError, subprocess.SubprocessError):
        disponible = False
    _XDSIT_CACHE[python] = disponible
    return disponible


def ejecutar_pruebas_relacionadas(archivos, destino, raiz, tiempo_limite=TIEMPO_LIMITE_SEGUNDOS):
    """Corre pytest sobre los archivos elegidos registrando las invocaciones reales."""
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    python = _resolver_python_pruebas(raiz)
    comando = [
        python, '-m', 'pytest', *archivos,
        '-q', '-p', 'no:cacheprovider', '-o', 'addopts=',
        f'--function-calls-json={destino}',
    ]
    if declara_marcador_slow(raiz):
        comando[-1:-1] = ['-m', 'not slow']
    if len(archivos) >= PARALELISMO_MINIMO_ARCHIVOS and _tiene_xdist(python):
        comando[-1:-1] = ['-n', str(PARALELISMO_WORKERS)]

    inicio = time.monotonic()
    try:
        resultado = subprocess.run(
            comando,
            cwd=str(raiz),
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='replace',
            timeout=tiempo_limite,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return {'codigo': None, 'salida': '', 'segundos': round(time.monotonic() - inicio, 1),
                'error': f'tiempo agotado tras {tiempo_limite}s'}
    except OSError as exc:
        return {'codigo': None, 'salida': '', 'segundos': round(time.monotonic() - inicio, 1),
                'error': str(exc)}

    salida = f'{resultado.stdout or ""}{resultado.stderr or ""}'
    return {'codigo': resultado.returncode, 'salida': salida,
            'segundos': round(time.monotonic() - inicio, 1), 'error': None}


def _fusionar_temporal(temporal, ruta_evidencia):
    """Suma al registro las invocaciones de un lote y borra el temporal."""
    temporal = Path(temporal)
    if not temporal.exists():
        return False
    ruta_evidencia = Path(ruta_evidencia)
    ruta_evidencia.parent.mkdir(parents=True, exist_ok=True)
    fusionado = fusionar_llamadas(cargar_llamadas(ruta_evidencia), cargar_llamadas(temporal))
    ruta_evidencia.write_text(json.dumps(fusionado, ensure_ascii=False, indent=2), encoding='utf-8')
    try:
        temporal.unlink()
    except OSError:
        pass
    return True


def refrescar_evidencia(funciones, raiz, ruta_evidencia, tiempo_limite=TIEMPO_LIMITE_SEGUNDOS,
                        ampliar=False, excluir=(), tamano_lote=TAMANO_LOTE):
    """Ejecuta las pruebas relacionadas por lotes y fusiona sus invocaciones en el registro.

    Cada lote se fusiona apenas termina, así un tiempo agotado no descarta lo ya
    obtenido; la corrida se detiene en cuanto todas las funciones tienen evidencia.
    Las invocaciones de pruebas aprobadas también se fusionan cuando otro test del
    lote falla (el registro solo confirma pruebas aprobadas), pero se sigue
    informando la falla para que bloquee.
    """
    archivos = seleccionar_pruebas(funciones, raiz, ampliar=ampliar, excluir=excluir)
    if not archivos:
        return {'estado': 'sin_pruebas', 'archivos': [], 'salida': '', 'segundos': 0.0, 'error': None}

    ruta_evidencia = Path(ruta_evidencia)
    temporal = ruta_evidencia.parent / '.function-calls-fresco.json'
    tamano_lote = max(1, int(tamano_lote))
    respuesta = {'estado': 'sin_pruebas', 'archivos': archivos, 'ejecutados': [],
                 'salida': '', 'segundos': 0.0, 'error': None, 'codigo': 5}

    for inicio in range(0, len(archivos), tamano_lote):
        restante = tiempo_limite - respuesta['segundos']
        if restante <= 0:
            respuesta.update(estado='no_ejecutable', codigo=None,
                             error=f'tiempo agotado tras {round(respuesta["segundos"], 1)}s')
            break
        lote = archivos[inicio:inicio + tamano_lote]
        resultado = ejecutar_pruebas_relacionadas(lote, temporal, raiz, restante)
        respuesta['segundos'] = round(respuesta['segundos'] + (resultado.get('segundos') or 0.0), 1)
        respuesta['ejecutados'].extend(lote)
        respuesta['salida'] = resultado.get('salida') or ''
        codigo = resultado.get('codigo')

        if codigo in (0, 1):
            fusionado = _fusionar_temporal(temporal, ruta_evidencia)
            if codigo == 1:
                respuesta.update(estado='pruebas_fallidas', codigo=1)
                break
            if not fusionado:
                respuesta.update(estado='no_ejecutable', codigo=0,
                                 error='pytest no generó el registro de invocaciones')
                break
            respuesta.update(estado='actualizada', codigo=0)
            if not funciones_sin_evidencia(funciones, ruta_evidencia):
                break
        elif codigo == 5:
            continue
        else:
            respuesta.update(estado='no_ejecutable', codigo=codigo,
                             error=resultado.get('error') or f'pytest terminó con código {codigo}')
            break

    try:
        temporal.unlink()
    except OSError:
        pass
    return respuesta


def refrescar_evidencia_completa(funciones, raiz, ruta_evidencia, tiempo_limite=TIEMPO_LIMITE_SEGUNDOS):
    """Refresca la evidencia y, si aún falta alguna función, amplía la búsqueda una vez.

    Ambas pasadas comparten el mismo presupuesto de tiempo.
    """
    pasos = [refrescar_evidencia(funciones, raiz, ruta_evidencia, tiempo_limite)]
    if pasos[0]['estado'] != 'actualizada':
        return pasos

    pendientes = funciones_sin_evidencia(funciones, ruta_evidencia)
    restante = tiempo_limite - (pasos[0].get('segundos') or 0.0)
    if pendientes and restante > 0:
        segundo = refrescar_evidencia(
            pendientes, raiz, ruta_evidencia, restante,
            ampliar=True, excluir=pasos[0]['archivos'],
        )
        pasos.append(segundo)
    return pasos


def verificar_cobertura_con_llamadas(funciones_nuevas, ruta_llamadas):
    """Verifica que cada función haya sido ejecutada por pruebas registradas en calls.json."""
    datos = json.loads(Path(ruta_llamadas).read_text(encoding='utf-8'))
    llamadas = datos.get('funciones', [])

    resultado = {'aprobadas': [], 'faltantes': []}
    for item in funciones_nuevas:
        nombre = item['nombre']
        archivo = item['archivo']
        coincidencias = [
            c for c in llamadas
            if c.get('archivo') == archivo and c.get('nombre') == nombre and c.get('pruebas')
        ]
        if coincidencias:
            resultado['aprobadas'].append({
                **item,
                'pruebas': coincidencias[0]['pruebas'],
            })
        else:
            resultado['faltantes'].append(item)

    return resultado


def verificar_pruebas_estaticas(funciones_nuevas, raiz_proyecto='.'):
    """Búsqueda estática en los archivos de prueba como verificación rápida preliminar."""
    raiz = Path(raiz_proyecto).resolve()
    directorio_tests = raiz / 'tests'
    directorio_tests_js = raiz / 'tests_js'
    directorio_tests_browser = raiz / 'tests_browser'

    archivos_prueba = []
    for d in (directorio_tests, directorio_tests_js, directorio_tests_browser):
        if d.exists():
            archivos_prueba.extend(d.glob('**/*.py'))
            archivos_prueba.extend(d.glob('**/*.cjs'))
            archivos_prueba.extend(d.glob('**/*.js'))

    contenido_pruebas = {}
    for p in archivos_prueba:
        try:
            contenido_pruebas[p.as_posix()] = p.read_text(encoding='utf-8', errors='replace')
        except OSError:
            pass

    resultado = {'aprobadas': [], 'faltantes': []}

    for item in funciones_nuevas:
        nombre = item['nombre']
        archivo = item['archivo']

        if nombre in ('__init__', '__len__', '__iter__', '__getitem__', 'close', '__enter__', '__exit__'):
            basename = Path(archivo).stem
            coincidencias = [
                ruta for ruta, texto in contenido_pruebas.items()
                if basename in texto
            ]
            if coincidencias:
                resultado['aprobadas'].append({**item, 'pruebas': coincidencias})
                continue

        patron = re.compile(rf'\b{re.escape(nombre)}\b')
        coincidencias = [
            ruta for ruta, texto in contenido_pruebas.items()
            if patron.search(texto)
        ]

        if coincidencias:
            resultado['aprobadas'].append({**item, 'pruebas': coincidencias})
        else:
            resultado['faltantes'].append(item)

    return resultado


def _resumen_pytest(salida, maximo=12):
    """Devuelve las últimas líneas útiles de pytest para el mensaje de bloqueo."""
    lineas = [linea for linea in (salida or '').splitlines() if linea.strip()]
    return '\n'.join(lineas[-maximo:])


def pruebas_fallidas_en_salida(salida):
    """Extrae los nodeid que pytest reporta como FAILED o ERROR, sin repetirlos."""
    vistos = []
    for linea in (salida or '').splitlines():
        coincidencia = re.match(r'^(?:SUB)?(?:FAILED|ERROR)(?:\([^)]*\))?\s+(\S+)', linea.strip())
        if coincidencia and coincidencia.group(1) not in vistos:
            vistos.append(coincidencia.group(1))
    return vistos


def main(argumentos=None):
    """Punto de entrada de línea de comandos."""
    parser = argparse.ArgumentParser(
        description='Valida que toda función nueva en git cuente con pruebas.'
    )
    parser.add_argument(
        '--commit',
        help='Referencia de Git a inspeccionar (ej. HEAD, HEAD~1..HEAD o a9678bb^!).',
    )
    parser.add_argument(
        '--cached',
        action='store_true',
        help='Inspeccionar únicamente los cambios preparados en el área de stage.',
    )
    parser.add_argument(
        '--calls-json',
        help='Ruta al archivo JSON de llamadas generadas por pytest con --function-calls-json.',
    )
    parser.add_argument(
        '--raiz',
        default='.',
        help='Directorio raíz del proyecto.',
    )
    parser.add_argument(
        '--sin-auto',
        action='store_true',
        help='No refrescar el registro de ejecución; juzgar con lo que ya exista.',
    )
    parser.add_argument(
        '--tiempo-limite',
        type=int,
        default=None,
        help=(f'Segundos máximos para la corrida focalizada de pytest '
              f'(por defecto {VARIABLE_TIEMPO} o {TIEMPO_LIMITE_SEGUNDOS}).'),
    )

    args = parser.parse_args(argumentos)
    raiz = Path(args.raiz).resolve()
    tiempo_limite = args.tiempo_limite if args.tiempo_limite else tiempo_limite_por_defecto()
    refresco_incompleto = None

    diff_texto = obtener_diff_git(referencia=args.commit, en_stage=args.cached)
    if not diff_texto:
        print('ℹ️ No se detectaron cambios en el diff especificado.')
        return 0

    funciones, movidas = separar_funciones_movidas(extraer_funciones_nuevas_diff(diff_texto), diff_texto)
    if movidas:
        print(f'ℹ️ {len(movidas)} función(es) movida(s) con la misma firma: se omiten (refactor, no código nuevo).')
    if not funciones:
        print('✅ No se detectaron funciones nuevas en el código de producción.')
        return 0

    ruta_llamadas = Path(args.calls_json) if args.calls_json else ruta_evidencia_por_defecto(raiz)
    automatico = not args.sin_auto and not args.calls_json

    if automatico:
        # Lo que el gate acaba de ejecutar es evidencia fresca; el resto se
        # juzga con las reglas de frescura de siempre antes de fusionar.
        del_gate = funciones_probadas_por_gate(raiz)
        pendientes = [f for f in funciones if (f['archivo'], f['nombre']) not in del_gate]
        motivos = motivos_evidencia_desactualizada(pendientes, ruta_llamadas, raiz) if pendientes else []
        if incorporar_evidencia_gate(raiz, ruta_llamadas) and len(pendientes) < len(funciones):
            print(f'♻️ {len(funciones) - len(pendientes)} función(es) ya probadas por el gate en este commit; '
                  'no se repiten sus pruebas.')
        if motivos:
            print(f'🔄 El registro de ejecución no cubre este cambio: {motivos[0]}')
            pasos = refrescar_evidencia_completa(pendientes, raiz, ruta_llamadas, tiempo_limite)
            for indice, paso in enumerate(pasos):
                if paso['estado'] == 'actualizada':
                    detalle = ' (búsqueda ampliada)' if indice else ''
                    ejecutados = len(paso.get('ejecutados') or paso['archivos'])
                    print(
                        f"   {ejecutados} archivo(s) de prueba ejecutados en "
                        f"{paso['segundos']}s{detalle}."
                    )
                    if indice == 0:
                        print(f'   Registro actualizado en {ruta_llamadas.as_posix()}.')
                elif paso['estado'] == 'pruebas_fallidas':
                    print(_resumen_pytest(paso['salida']))
                    fallidas = pruebas_fallidas_en_salida(paso['salida'])
                    if fallidas:
                        print('\nPruebas fallidas:')
                        for nodeid in fallidas:
                            print(f'  - {nodeid}')
                    print('\n❌ Las pruebas relacionadas fallaron; no se puede certificar la Regla 5.0.')
                    print('👉 Corrige las pruebas antes de consolidar el cambio.')
                    return 1
                elif paso['estado'] == 'sin_pruebas':
                    if indice == 0:
                        print('   No hay archivos de prueba relacionados; se verifica por referencias estáticas.')
                else:
                    refresco_incompleto = paso.get('error') or f"pytest terminó con código {paso['codigo']}"
                    respaldo = ('se juzga con la evidencia parcial' if ruta_llamadas.exists()
                                else 'se verifica por referencias estáticas')
                    print(f'   No se pudo ejecutar pytest por completo ({refresco_incompleto}); {respaldo}.')

    if ruta_llamadas.exists():
        verificacion = verificar_cobertura_con_llamadas(funciones, ruta_llamadas)
        origen_info = f'llamadas reales de prueba en {ruta_llamadas.as_posix()}'
    else:
        verificacion = verificar_pruebas_estaticas(funciones, raiz_proyecto=str(raiz))
        origen_info = 'referencias en archivos de prueba'

    aprobadas = verificacion['aprobadas']
    faltantes = verificacion['faltantes']

    print(f'🔍 Auditoría de funciones nuevas en Git: {len(funciones)} detectadas (verificadas con {origen_info}).')
    for item in aprobadas:
        num = len(item.get('pruebas', []))
        print(f"  [OK] {item['archivo']} -> {item['nombre']} (probada por {num} referencia/prueba)")

    if faltantes:
        print(f'\n❌ REGLA 5.0 DE DEVBRAIN INCUMPLIDA: Se detectaron {len(faltantes)} función(es) sin prueba:')
        for item in faltantes:
            print(f"  - {item['archivo']}: {item['nombre']} -> '{item['linea_declaracion']}'")
        if refresco_incompleto:
            print(
                f'\n⚠️ La evidencia NO está actualizada ({refresco_incompleto}): algunas de estas '
                'funciones pueden tener pruebas que no alcanzaron a ejecutarse.'
            )
            print(f'👉 Amplía el presupuesto con {VARIABLE_TIEMPO}=<segundos> o --tiempo-limite, '
                  'o refresca la evidencia completa (igual que CI):')
            print(f'   {COMANDO_EVIDENCIA_COMPLETA}')
            print('   Si después siguen en la lista, escribe una prueba que invoque cada función por su nombre.')
        else:
            print('\n👉 Escribe inmediatamente la prueba correspondiente con aserciones antes de consolidar el cambio.')
        return 1

    print('\n✅ Calidad certificada: Todas las funciones nuevas cuentan con pruebas asociadas y aserciones.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
