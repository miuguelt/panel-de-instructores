from functools import wraps

from flask import abort, redirect, request, session, url_for
from flask_login import current_user

from app import db
from app.models.aprendiz import Aprendiz, ESTADOS_LLAMADO_LISTA
from app.models.ficha import Ficha
from app.models.ficha_instructor import FichaInstructor
from app.models.tarea import Tarea


def admin_required(f):
    """Exige que el usuario esté autenticado y cuente con el rol de administrador."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated:
            return redirect(url_for('auth.login', next=request.url))
        if not getattr(current_user, 'es_admin', False):
            abort(403)
        return f(*args, **kwargs)
    return decorated_function


def destino_inicio_usuario(usuario=None):
    """Ruta de inicio tras iniciar sesión según el perfil del usuario."""
    usuario = usuario or current_user
    if getattr(usuario, 'es_coordinacion', False):
        return url_for('coordinacion_tablero.inicio')
    return url_for('instructor.dashboard')


def puede_editar_ficha(ficha, usuario=None):
    """Permite edición únicamente al dueño, a un colaborador vinculado o a un administrador."""
    usuario = usuario or current_user
    if not ficha or not getattr(usuario, 'is_authenticated', False):
        return False
    if usuario.es_admin or ficha.instructor_id == usuario.id:
        return True
    return FichaInstructor.query.filter_by(
        ficha_id=ficha.id, instructor_id=usuario.id
    ).first() is not None


def es_solo_lectura_ficha(ficha, usuario=None):
    """True cuando coordinación o subdirección consulta una ficha que no le pertenece ni administra."""
    usuario = usuario or current_user
    if not ficha or not getattr(usuario, 'is_authenticated', False):
        return False
    return getattr(usuario, 'rol', None) in ('coordinacion', 'subdireccion') and not puede_editar_ficha(ficha, usuario)


def puede_consultar_ficha(ficha, usuario=None):
    """Permite consultar la ficha a su equipo, a administración, subdirección o a coordinación."""
    usuario = usuario or current_user
    if not ficha or not getattr(usuario, 'is_authenticated', False):
        return False
    return puede_editar_ficha(ficha, usuario) or getattr(usuario, 'es_coordinacion', False)


def puede_gestionar_ficha(ficha):
    """Permite operar la ficha; coordinación y subdirección acceden en solo lectura a fichas ajenas."""
    from flask import has_request_context

    if puede_editar_ficha(ficha):
        return True
    if (
        ficha
        and getattr(current_user, 'is_authenticated', False)
        and getattr(current_user, 'rol', None) in ('coordinacion', 'subdireccion')
        and has_request_context()
        and request.method in ('GET', 'HEAD')
    ):
        return True
    return False


def tareas_visibles(ficha_id, corte_id=None, ver_todas=False, instructor_id=None):
    """Devuelve solo las tareas que el usuario puede consultar en una ficha.

    Al consultar un corte concreto o con ver_todas=True, todos los instructores
    autorizados ven el contenido compartido; la edición sigue restringida al
    creador mediante ``puede_gestionar_tarea()``.
    """
    consulta = Tarea.query.filter_by(ficha_id=ficha_id)
    if corte_id is not None:
        consulta = consulta.filter(Tarea.corte_id == corte_id)
    if instructor_id is not None:
        consulta = consulta.filter(Tarea.instructor_id == instructor_id)
    elif (
        not ver_todas
        and hasattr(current_user, 'is_authenticated')
        and current_user.is_authenticated
        and not getattr(current_user, 'es_coordinacion', False)
    ):
        if corte_id is None:
            consulta = consulta.filter(Tarea.instructor_id == current_user.id)
    return consulta


def puede_gestionar_tarea(tarea):
    """El administrador ve todas; cada instructor gestiona solo sus tareas."""
    if not tarea or not current_user.is_authenticated:
        return False
    if tarea.corte and not tarea.corte.esta_activo:
        return False
    return current_user.es_admin or tarea.instructor_id == current_user.id


def puede_ver_tarea(tarea):
    """Permite consultar una tarea compartida sin conceder permisos de edición."""
    if not tarea or not current_user.is_authenticated:
        return False
    if puede_gestionar_tarea(tarea):
        return True
    return bool(tarea.corte and tarea.corte.compartido and puede_gestionar_ficha(tarea.ficha))


def puede_gestionar_corte(corte):
    """Solo el creador o un administrador modifica datos de un corte activo."""
    if not corte or not current_user.is_authenticated:
        return False
    if not corte.esta_activo:
        return False
    return current_user.es_admin or corte.instructor_id == current_user.id


def puede_gestionar_asistencia(corte, ficha=None):
    """Permite registrar asistencia al creador del corte, a un admin o a colaboradores si el corte es compartido y está activo."""
    if not current_user.is_authenticated:
        return False
    if corte is None:
        return puede_editar_ficha(ficha) if ficha else False
    if not corte.esta_activo:
        return False
    if getattr(current_user, 'es_admin', False) or corte.instructor_id == current_user.id:
        return True
    if corte.compartido:
        ficha_obj = ficha or corte.ficha
        return puede_editar_ficha(ficha_obj)
    return False


def puede_crear_tarea_en_corte(corte, ficha=None):
    """Permite crear tareas en un corte activo al responsable o a colaboradores de la ficha si está compartido."""
    if not current_user.is_authenticated:
        return False
    if corte is None:
        return puede_editar_ficha(ficha) if ficha else False
    if not corte.esta_activo:
        return False
    if getattr(current_user, 'es_admin', False) or corte.instructor_id == current_user.id:
        return True
    if corte.compartido:
        ficha_obj = ficha or corte.ficha
        return puede_editar_ficha(ficha_obj)
    return False


def puede_administrar_corte(corte):
    """Permite al responsable cambiar el estado del corte."""
    if not corte or not current_user.is_authenticated:
        return False
    return current_user.es_admin or corte.instructor_id == current_user.id


def aprendiz_de_sesion(ficha_id):
    """Resuelve al aprendiz autenticado por documento dentro de una ficha.

    El acceso de aprendices no usa Flask-Login. Por eso las operaciones
    delegadas deben validar siempre la ficha y el documento guardados en la
    sesión, sin confiar en un documento enviado por el formulario.
    """
    if session.get('aprendiz_ficha_id') != ficha_id:
        return None
    documento = (session.get('aprendiz_documento') or '').strip()
    if not documento:
        return None
    return Aprendiz.query.filter_by(
        ficha_id=ficha_id,
        documento=documento,
    ).first()


def puede_administrar_ficha_como_aprendiz(ficha_id):
    """Permite solo al aprendiz administrador activo de la ficha."""
    ficha = db.session.get(Ficha, ficha_id)
    aprendiz = aprendiz_de_sesion(ficha_id)
    return bool(
        ficha
        and aprendiz
        and aprendiz.rol_administrativo
        and aprendiz.estado in ESTADOS_LLAMADO_LISTA
        and aprendiz.activo
    )


def configurar_rol_aprendiz(ficha_id, aprendiz_id, habilitar=True):
    """Asigna o retira el único rol administrativo delegado de una ficha."""
    aprendiz = Aprendiz.query.filter_by(
        id=aprendiz_id,
        ficha_id=ficha_id,
    ).first()
    if not aprendiz:
        raise ValueError('El aprendiz no pertenece a esta ficha.')
    if habilitar and (aprendiz.estado not in ESTADOS_LLAMADO_LISTA or not aprendiz.activo):
        raise ValueError('Solo un aprendiz activo o condicionado puede recibir este rol.')

    if habilitar:
        Aprendiz.query.filter_by(ficha_id=ficha_id).update(
            {'rol_administrativo': False},
            synchronize_session='fetch',
        )
    aprendiz.rol_administrativo = bool(habilitar)
    return aprendiz


def cambiar_estado_activo_aprendiz(ficha_id, aprendiz_id, activo=None):
    """Habilita o deshabilita a un aprendiz para su participación en ranking, aseo, llamado a lista y grupos."""
    from app.services.aseo import desvincular_aprendiz_de_turnos_futuros
    from app.services.grupo_service import desvincular_aprendiz_de_grupos

    aprendiz = Aprendiz.query.filter_by(
        id=aprendiz_id,
        ficha_id=ficha_id,
    ).first()
    if not aprendiz:
        raise ValueError('El aprendiz no pertenece a esta ficha.')

    nuevo_estado = not aprendiz.activo if activo is None else bool(activo)
    aprendiz.activo = nuevo_estado

    if not nuevo_estado:
        if aprendiz.rol_administrativo:
            aprendiz.rol_administrativo = False
        desvincular_aprendiz_de_turnos_futuros(ficha_id, aprendiz_id)
        desvincular_aprendiz_de_grupos(ficha_id, aprendiz_id)

    db.session.flush()
    return aprendiz


def aprendiz_puede_escribir(aprendiz):
    """True si el aprendiz sigue en formación y puede enviar soportes o solicitudes.

    Quien fue cancelado, trasladado, aplazado o se retiró conserva la consulta
    de su historial y su reporte, pero no puede crear registros nuevos.
    """
    from app.models.aprendiz import ESTADOS_LLAMADO_LISTA, normalizar_estado
    return bool(
        aprendiz
        and aprendiz.activo
        and normalizar_estado(aprendiz.estado) in ESTADOS_LLAMADO_LISTA
    )


def bloquear_escritura_aprendiz_inactivo():
    """Hook ``before_request``: rechaza POST de un aprendiz en solo lectura."""
    from flask import flash, redirect, request, url_for
    if request.method != 'POST' or request.endpoint in ('aprendiz.vista_aprendiz', 'aprendiz.activar_acceso'):
        return None
    ficha_id = (request.view_args or {}).get('ficha_id')
    if ficha_id is None:
        return None
    aprendiz = aprendiz_de_sesion(ficha_id)
    if aprendiz is None or aprendiz_puede_escribir(aprendiz):
        return None
    flash(
        'Tu matrícula ya no está en formación, así que el panel quedó en modo de consulta. '
        'Si crees que es un error, comunícate con tu instructor.',
        'warning',
    )
    return redirect(url_for('aprendiz.panel', ficha_id=ficha_id))


# --- Coordinación y equipos ejecutores ---

def coordinacion_required(f):
    """Exige rol de coordinación o administración."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated:
            return redirect(url_for('auth.login', next=request.url))
        if not getattr(current_user, 'es_coordinacion', False):
            abort(403)
        return f(*args, **kwargs)
    return decorated_function


def ids_equipos_liderados(usuario=None):
    """Identificadores de los equipos activos que lidera el usuario."""
    from flask import has_request_context

    usuario = usuario or current_user
    if not getattr(usuario, 'is_authenticated', False):
        return set()
    # Caché por petición: el calendario consulta el permiso de cada asignación visible.
    cache = request.environ.setdefault('panel.equipos_liderados', {}) if has_request_context() else {}
    if usuario.id not in cache:
        cache[usuario.id] = {equipo.id for equipo in usuario.equipos_liderados}
    return cache[usuario.id]


def puede_entrar_a_coordinacion(usuario=None):
    """Coordinación, administración y líderes de equipo ven el calendario de programación."""
    usuario = usuario or current_user
    if not getattr(usuario, 'is_authenticated', False):
        return False
    return usuario.es_coordinacion or bool(ids_equipos_liderados(usuario))


def puede_programar(instructor, ficha, usuario=None):
    """Coordinación programa a cualquiera; un líder programa a su equipo en cualquier ficha
    y a instructores de otros equipos en las fichas de su equipo.

    Que entre equipos solo se programen transversales lo valida el servicio de programación
    para todos los perfiles, incluida coordinación."""
    usuario = usuario or current_user
    if not instructor or not ficha or not getattr(usuario, 'is_authenticated', False):
        return False
    if usuario.es_coordinacion:
        return True
    equipos = ids_equipos_liderados(usuario)
    if not equipos:
        return False
    if instructor.equipo_id in equipos:
        return True
    return ficha.equipo_id in equipos


def bloquear_escritura_coordinacion_en_ficha_ajena():
    """Hook ``before_request``: impide mutaciones de coordinación sobre fichas en solo lectura."""
    from flask import flash, jsonify

    if request.method in ('GET', 'HEAD', 'OPTIONS'):
        return None
    if request.blueprint in ('comite_remision', 'ambientes'):
        return None
    if not getattr(current_user, 'is_authenticated', False):
        return None
    if getattr(current_user, 'rol', None) not in ('coordinacion', 'subdireccion'):
        return None
    ficha_id = (request.view_args or {}).get('ficha_id')
    if ficha_id is None:
        return None
    ficha = db.session.get(Ficha, ficha_id)
    if not ficha or not es_solo_lectura_ficha(ficha):
        return None
    mensaje = 'Modo consulta: solo el instructor responsable o administración pueden modificar esta ficha.'
    prefiere_json = (
        request.is_json
        or request.headers.get('X-Requested-With') == 'XMLHttpRequest'
        or request.accept_mimetypes['application/json'] > request.accept_mimetypes['text/html']
    )
    if prefiere_json:
        return jsonify({'ok': False, 'error': mensaje}), 403
    flash(mensaje, 'warning')
    return redirect(url_for('instructor.vision_general', ficha_id=ficha.id))


def puede_administrar_ambientes(usuario=None) -> bool:
    """Coordinación y administración gestionan el catálogo y el estado operativo de ambientes."""
    usuario = usuario or current_user
    if not getattr(usuario, 'is_authenticated', False):
        return False
    return bool(getattr(usuario, 'es_coordinacion', False))


def puede_asignar_ambiente_ficha(ficha, usuario=None) -> bool:
    """Coordinación/admin asignan cualquier ficha; un líder asigna fichas de su equipo."""
    usuario = usuario or current_user
    if not ficha or not getattr(usuario, 'is_authenticated', False):
        return False
    if getattr(usuario, 'es_coordinacion', False):
        return True
    equipos = ids_equipos_liderados(usuario)
    return bool(equipos and ficha.equipo_id in equipos)


def puede_ver_control_jornada(usuario=None) -> bool:
    """Coordinación, administración y líderes de equipo acceden a Control de jornada."""
    return puede_entrar_a_coordinacion(usuario)


def puede_gestionar_reserva(reserva, usuario=None) -> bool:
    """Coordinación/admin gestionan cualquier reserva; un usuario cancela solo la propia."""
    usuario = usuario or current_user
    if not reserva or not getattr(usuario, 'is_authenticated', False):
        return False
    if getattr(usuario, 'es_coordinacion', False):
        return True
    return reserva.solicitante_id == usuario.id


def puede_ver_torre_control(usuario=None) -> bool:
    """Coordinación, subdirección, administración y líderes de equipo acceden a la torre."""
    usuario = usuario or current_user
    if not getattr(usuario, 'is_authenticated', False):
        return False
    return bool(getattr(usuario, 'es_coordinacion', False) or ids_equipos_liderados(usuario))


def torre_control_required(f):
    """Permite acceso a Torre de control a coordinación, subdirección, admin y líderes."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated:
            return redirect(url_for('auth.login', next=request.url))
        if not puede_ver_torre_control(current_user):
            abort(403)
        return f(*args, **kwargs)
    return decorated_function


def alcance_coordinador(usuario=None) -> dict:
    """Resuelve el alcance efectivo (equipos y sedes) para un usuario directivo o líder."""
    from app.models.coordinacion_alcance import CoordinadorAlcance

    usuario = usuario or current_user
    vacio = {
        'restringido': False,
        'equipos_ids': set(),
        'sedes': set(),
        'es_lider_solo': False,
    }
    if not usuario or not getattr(usuario, 'is_authenticated', False):
        return {**vacio, 'restringido': True}
    if getattr(usuario, 'es_admin', False) or getattr(usuario, 'es_subdireccion', False):
        return vacio
    if getattr(usuario, 'rol', None) == 'coordinacion':
        filas = CoordinadorAlcance.query.filter_by(instructor_id=usuario.id).all()
        if not filas:
            return vacio
        equipos = {int(f.equipo_id) for f in filas if f.equipo_id is not None}
        sedes = {f.sede.strip().lower() for f in filas if f.sede and f.sede.strip()}
        return {
            'restringido': True,
            'equipos_ids': equipos,
            'sedes': sedes,
            'es_lider_solo': False,
        }
    liderados = ids_equipos_liderados(usuario)
    return {
        'restringido': True,
        'equipos_ids': set(liderados),
        'sedes': set(),
        'es_lider_solo': True,
    }


def fichas_en_alcance(usuario, *, ver_todo: bool = False, filtros: dict | None = None) -> list[Ficha]:
    """Devuelve fichas filtradas por alcance N:M del usuario y filtros panorámicos opcionales."""
    from sqlalchemy.orm import joinedload

    alcance = alcance_coordinador(usuario)
    consulta = Ficha.query.options(
        joinedload(Ficha.equipo),
        joinedload(Ficha.ambiente),
        joinedload(Ficha.instructor),
    ).order_by(Ficha.codigo.asc())
    todas = consulta.all()

    expandido = bool(ver_todo and not alcance['es_lider_solo'])
    if alcance['restringido'] and not expandido:
        eq_ids = alcance['equipos_ids']
        sedes = alcance['sedes']
        resultado = []
        for ficha in todas:
            sede_ficha = ((ficha.ambiente.sede if ficha.ambiente else '') or '').strip().lower()
            if (ficha.equipo_id in eq_ids) or (sede_ficha and sede_ficha in sedes):
                resultado.append(ficha)
    else:
        resultado = list(todas)

    if not filtros:
        return resultado

    eq_filtro = filtros.get('equipo_id')
    sede_filtro = (filtros.get('sede') or '').strip().lower()
    prog_filtro = (filtros.get('programa') or '').strip().lower()
    nivel_filtro = (filtros.get('nivel') or '').strip().lower()
    mod_filtro = (filtros.get('modalidad') or '').strip().lower()
    est_filtro = (filtros.get('estrategia') or '').strip().lower()
    q_filtro = (filtros.get('q') or '').strip().lower()

    filtradas = []
    for f in resultado:
        if eq_filtro and f.equipo_id != eq_filtro:
            continue
        if sede_filtro:
            sede_f = ((f.ambiente.sede if f.ambiente else '') or '').strip().lower()
            if sede_f != sede_filtro:
                continue
        if prog_filtro and (f.nombre_programa or '').strip().lower() != prog_filtro:
            continue
        if nivel_filtro and (f.nivel_efectivo or '').strip().lower() != nivel_filtro:
            continue
        if mod_filtro and (f.modalidad or 'presencial').strip().lower() != mod_filtro:
            continue
        if est_filtro and (f.estrategia or 'regular').strip().lower() != est_filtro:
            continue
        if q_filtro:
            haystack = f'{f.codigo} {f.nombre_programa} {f.instructor.nombre if f.instructor else ""}'.lower()
            if q_filtro not in haystack:
                continue
        filtradas.append(f)
    return filtradas
