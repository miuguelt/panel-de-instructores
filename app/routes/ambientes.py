"""Blueprint del módulo de Ambientes de formación, reservas, novedades y Control de jornada."""

from __future__ import annotations
from app.helpers import fecha_hoy_colombia

import io
from datetime import date, timedelta

from flask import (
    Blueprint,
    abort,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    url_for,
)
from flask_login import current_user, login_required
from sqlalchemy.orm import joinedload

from app import db
from app.models.ambiente import (
    CATEGORIAS_NOVEDAD_AMBIENTE,
    ESTADOS_AMBIENTE,
    ESTADOS_NOVEDAD_AMBIENTE,
    SEVERIDADES_NOVEDAD,
    TIPOS_AMBIENTE,
    TIPOS_RESERVA_AMBIENTE,
    Ambiente,
    NovedadAmbiente,
    ReservaAmbiente,
)
from app.models.equipo import EquipoEjecutor
from app.models.ficha import Ficha
from app.models.instructor import Instructor
from app.models.programacion import JORNADAS
from app.services.ambientes_catalogo import (
    ErrorAmbiente,
    actualizar_novedad_ambiente,
    aprendices_activos_por_ficha,
    asignar_ambiente_a_ficha,
    crear_ambientes_en_lote,
    evaluar_aforo,
    guardar_ambiente,
    listar_ambientes,
    reportar_novedad_ambiente,
    sedes_registradas,
)
from app.services.ambientes_horarios import (
    construir_parrilla_ambientes,
    construir_vista_hoy,
    detectar_choque_asistencia_en_fecha,
    detectar_choques_ambiente,
)
from app.services.ambientes_indicadores import construir_indicadores_ambientes
from app.services.ambientes_reportes import (
    generar_excel_control_jornada,
    generar_excel_horarios_ambientes,
    generar_pdf_control_jornada,
    generar_pdf_horarios_ambientes,
)
from app.services.ambientes_reservas import (
    cancelar_reserva,
    crear_reserva,
    listar_reservas,
    reubicar_reserva,
)
from app.services.control_jornada import (
    construir_control_jornada,
    construir_historial_jornada,
    enviar_recordatorio_llamado_lista,
)
from app.services.permisos import (
    coordinacion_required,
    ids_equipos_liderados,
    puede_administrar_ambientes,
    puede_asignar_ambiente_ficha,
    puede_gestionar_reserva,
    puede_ver_control_jornada,
)
from app.services.festivos import nombre_festivo_colombia
from app.services.programacion_base import parsear_fecha

ambientes_bp = Blueprint('ambientes', __name__)


def _entero_opcional(valor) -> int | None:
    texto = str(valor or '').strip()
    return int(texto) if texto.isdigit() else None


def _fecha_arg(nombre: str, defecto: date) -> date:
    return parsear_fecha(request.args.get(nombre)) or defecto


def _filtros_comunes() -> dict:
    return {
        'sede': (request.args.get('sede') or '').strip() or None,
        'tipo': (request.args.get('tipo') or '').strip() or None,
        'jornada': (request.args.get('jornada') or '').strip() or None,
        'capacidad_min': _entero_opcional(request.args.get('capacidad_min')),
        'solo_libres': request.args.get('solo_libres') in ('1', 'true', 'on'),
    }


def _equipos_visibles() -> list[EquipoEjecutor]:
    if current_user.es_coordinacion:
        return EquipoEjecutor.query.filter_by(activo=True).order_by(EquipoEjecutor.nombre).all()
    return current_user.equipos_liderados


def _fichas_asignables() -> list[Ficha]:
    consulta = Ficha.query.options(joinedload(Ficha.ambiente), joinedload(Ficha.equipo))
    if current_user.es_coordinacion:
        return consulta.order_by(Ficha.codigo).all()
    equipos = ids_equipos_liderados()
    if not equipos:
        return []
    return consulta.filter(Ficha.equipo_id.in_(equipos)).order_by(Ficha.codigo).all()


@ambientes_bp.route('/', methods=['GET'])
@login_required
def hoy():
    """Vista Hoy en vivo: ocupación por ambiente y jornada, liberados hoy, cruces y libres."""
    fecha = _fecha_arg('fecha', fecha_hoy_colombia())
    filtros = _filtros_comunes()
    tablero = construir_vista_hoy(fecha, **filtros)
    return render_template(
        'ambientes/hoy.html',
        tablero=tablero,
        filtros=filtros,
        sedes=sedes_registradas(),
        tipos_ambiente=TIPOS_AMBIENTE,
        jornadas=JORNADAS,
        puede_admin=puede_administrar_ambientes(),
        puede_control=puede_ver_control_jornada(),
        hoy_real=fecha_hoy_colombia(),
    )


@ambientes_bp.route('/parrilla', methods=['GET'])
@login_required
def parrilla():
    """Parrilla gráfica semanal/mensual Ambientes × Días/Jornadas con cruces y buscador de libres."""
    vista = 'mes' if request.args.get('vista') == 'mes' else 'semana'
    fecha = _fecha_arg('fecha', fecha_hoy_colombia())
    filtros = _filtros_comunes()
    solo_cruces = request.args.get('solo_cruces') in ('1', 'true', 'on')
    datos = construir_parrilla_ambientes(vista, fecha, solo_cruces=solo_cruces, **filtros)
    if vista == 'mes':
        primero = fecha.replace(day=1)
        anterior_fecha = (primero - timedelta(days=1)).replace(day=1)
        siguiente_fecha = (primero.replace(day=28) + timedelta(days=4)).replace(day=1)
    else:
        anterior_fecha = fecha - timedelta(days=7)
        siguiente_fecha = fecha + timedelta(days=7)
    return render_template(
        'ambientes/parrilla.html',
        parrilla=datos,
        filtros={**filtros, 'solo_cruces': solo_cruces},
        anterior=anterior_fecha.isoformat(),
        siguiente=siguiente_fecha.isoformat(),
        sedes=sedes_registradas(),
        tipos_ambiente=TIPOS_AMBIENTE,
        jornadas=JORNADAS,
        puede_control=puede_ver_control_jornada(),
    )


@ambientes_bp.route('/reservas', methods=['GET'])
@login_required
def reservas():
    """Gestión de reservas puntuales de ambientes libres."""
    hoy_f = fecha_hoy_colombia()
    fecha_pre = _fecha_arg('fecha', hoy_f)
    incluir_canceladas = request.args.get('historial') == '1'
    amb_pre = _entero_opcional(request.args.get('ambiente_id'))
    jornada_pre = (request.args.get('jornada') or '').strip()
    lista = listar_reservas(
        desde=None if incluir_canceladas else hoy_f,
        incluir_canceladas=incluir_canceladas,
    )
    return render_template(
        'ambientes/reservas.html',
        reservas=lista,
        ambientes_disponibles=listar_ambientes(estado='disponible', incluir_inactivos=False),
        fichas=Ficha.query.order_by(Ficha.codigo).all(),
        tipos_reserva=TIPOS_RESERVA_AMBIENTE,
        jornadas=JORNADAS,
        fecha_pre=fecha_pre,
        amb_pre=amb_pre,
        jornada_pre=jornada_pre if jornada_pre in JORNADAS else 'manana',
        incluir_canceladas=incluir_canceladas,
        puede_gestionar_reserva=puede_gestionar_reserva,
        puede_admin=puede_administrar_ambientes(),
        puede_control=puede_ver_control_jornada(),
    )


@ambientes_bp.route('/reservas', methods=['POST'])
@login_required
def crear_reserva_vista():
    """Crea una reserva directa inmediata si el ambiente está libre."""
    try:
        reserva = crear_reserva(request.form.to_dict(), current_user)
    except ErrorAmbiente as error:
        db.session.rollback()
        flash(str(error), 'error')
        return redirect(url_for('ambientes.reservas', fecha=request.form.get('fecha') or ''))
    flash(
        f'Reservaste {reserva.ambiente.etiqueta_completa} para «{reserva.titulo}» '
        f'el {reserva.fecha:%d/%m/%Y} ({reserva.jornada_etiqueta.lower()}).',
        'success',
    )
    return redirect(url_for('ambientes.reservas', fecha=reserva.fecha.isoformat()))


@ambientes_bp.route('/reservas/<int:reserva_id>/cancelar', methods=['POST'])
@login_required
def cancelar_reserva_vista(reserva_id):
    """Cancela una reserva activa."""
    reserva = db.session.get(ReservaAmbiente, reserva_id)
    if not reserva:
        abort(404)
    try:
        cancelar_reserva(reserva, current_user, motivo=request.form.get('motivo_cancelacion'))
    except ErrorAmbiente as error:
        db.session.rollback()
        flash(str(error), 'error')
        return redirect(url_for('ambientes.reservas'))
    flash(f'Cancelaste la reserva «{reserva.titulo}».', 'success')
    return redirect(url_for('ambientes.reservas'))


@ambientes_bp.route('/reservas/<int:reserva_id>/reubicar', methods=['POST'])
@coordinacion_required
def reubicar_reserva_vista(reserva_id):
    """Reubica una reserva a otro ambiente, fecha o jornada libre."""
    reserva = db.session.get(ReservaAmbiente, reserva_id)
    if not reserva:
        abort(404)
    try:
        reubicar_reserva(
            reserva,
            request.form.get('ambiente_id'),
            request.form.get('fecha'),
            request.form.get('jornada') or '',
            current_user,
            motivo=request.form.get('motivo'),
        )
    except ErrorAmbiente as error:
        db.session.rollback()
        flash(str(error), 'error')
        return redirect(url_for('ambientes.reservas'))
    flash(f'Reubicaste la reserva «{reserva.titulo}» a {reserva.ambiente.etiqueta_completa}.', 'success')
    return redirect(url_for('ambientes.reservas', fecha=reserva.fecha.isoformat()))


@ambientes_bp.route('/catalogo', methods=['GET'])
@login_required
def catalogo():
    """Catálogo de ambientes, asignación habitual a fichas y bandeja de novedades."""
    ambientes = listar_ambientes(incluir_inactivos=True)
    ambientes_activos = [a for a in ambientes if a.estado != 'inactivo']
    fichas = _fichas_asignables()
    conteos = aprendices_activos_por_ficha([f.id for f in fichas])
    fichas_info = [
        {
            'ficha': f,
            'aprendices': conteos.get(f.id, 0),
            'aforo': evaluar_aforo(conteos.get(f.id, 0), f.ambiente),
            'puede_asignar': puede_asignar_ambiente_ficha(f),
        }
        for f in fichas
    ]
    novedades = (
        NovedadAmbiente.query.options(
            joinedload(NovedadAmbiente.ambiente),
            joinedload(NovedadAmbiente.reportado_por),
            joinedload(NovedadAmbiente.resuelto_por),
        )
        .order_by(NovedadAmbiente.estado.asc(), NovedadAmbiente.creado_en.desc())
        .limit(100)
        .all()
    )
    return render_template(
        'ambientes/catalogo.html',
        ambientes=ambientes,
        ambientes_activos=ambientes_activos,
        fichas_info=fichas_info,
        novedades=novedades,
        tipos_ambiente=TIPOS_AMBIENTE,
        estados_ambiente=ESTADOS_AMBIENTE,
        categorias_novedad=CATEGORIAS_NOVEDAD_AMBIENTE,
        severidades_novedad=SEVERIDADES_NOVEDAD,
        estados_novedad=ESTADOS_NOVEDAD_AMBIENTE,
        puede_admin=puede_administrar_ambientes(),
        puede_control=puede_ver_control_jornada(),
    )


@ambientes_bp.route('/catalogo', methods=['POST'])
@coordinacion_required
def crear_ambiente_vista():
    """Crea un nuevo ambiente en el catálogo."""
    try:
        ambiente, _ = guardar_ambiente(request.form.to_dict(), current_user)
    except ErrorAmbiente as error:
        db.session.rollback()
        flash(str(error), 'error')
        return redirect(url_for('ambientes.catalogo'))
    flash(f'Agregaste el ambiente {ambiente.etiqueta_completa}.', 'success')
    return redirect(url_for('ambientes.catalogo'))


@ambientes_bp.route('/catalogo/lote', methods=['POST'])
@coordinacion_required
def crear_lote_vista():
    """Crea múltiples ambientes en lote por lista o rango numérico."""
    try:
        res = crear_ambientes_en_lote(request.form.to_dict(), current_user)
    except ErrorAmbiente as error:
        db.session.rollback()
        flash(str(error), 'error')
        return redirect(url_for('ambientes.catalogo'))
    msg = f"Se crearon {res['creados']} ambiente(s)."
    if res['omitidos']:
        msg += f" Se omitieron {res['omitidos']} repetido(s) o vacío(s)."
    flash(msg, 'success' if res['creados'] else 'warning')
    return redirect(url_for('ambientes.catalogo'))


@ambientes_bp.route('/catalogo/<int:ambiente_id>', methods=['POST'])
@coordinacion_required
def editar_ambiente_vista(ambiente_id):
    """Actualiza los datos de un ambiente del catálogo."""
    ambiente = db.session.get(Ambiente, ambiente_id)
    if not ambiente:
        abort(404)
    try:
        ambiente, afectaciones = guardar_ambiente(request.form.to_dict(), current_user, ambiente=ambiente)
    except ErrorAmbiente as error:
        db.session.rollback()
        flash(str(error), 'error')
        return redirect(url_for('ambientes.catalogo'))
    msg = f'Guardaste los cambios de {ambiente.etiqueta_completa}.'
    if afectaciones['asignaciones'] or afectaciones['reservas']:
        msg += (
            f" Atención: afecta {afectaciones['asignaciones']} bloque(s) programado(s) "
            f"y {afectaciones['reservas']} reserva(s) activa(s)."
        )
        flash(msg, 'warning')
    else:
        flash(msg, 'success')
    return redirect(url_for('ambientes.catalogo'))


@ambientes_bp.route('/catalogo/<int:ambiente_id>/estado', methods=['POST'])
@coordinacion_required
def cambiar_estado_ambiente_vista(ambiente_id):
    """Cambia rápidamente el estado operativo de un ambiente (disponible / mantenimiento / inactivo)."""
    ambiente = db.session.get(Ambiente, ambiente_id)
    if not ambiente:
        abort(404)
    datos = {
        'codigo': ambiente.codigo,
        'nombre': ambiente.nombre,
        'sede': ambiente.sede,
        'bloque': ambiente.bloque,
        'piso': ambiente.piso,
        'tipo': ambiente.tipo,
        'capacidad': ambiente.capacidad or '',
        'dotacion': ambiente.dotacion,
        'observaciones': ambiente.observaciones,
        'estado': request.form.get('estado') or ambiente.estado,
    }
    try:
        ambiente, afectaciones = guardar_ambiente(datos, current_user, ambiente=ambiente)
    except ErrorAmbiente as error:
        db.session.rollback()
        flash(str(error), 'error')
        return redirect(url_for('ambientes.catalogo'))
    msg = f'{ambiente.etiqueta_completa} quedó en estado «{ambiente.estado_etiqueta}».'
    if afectaciones['asignaciones'] or afectaciones['reservas']:
        msg += (
            f" Se envió alerta por {afectaciones['asignaciones']} bloque(s) programado(s) "
            f"y {afectaciones['reservas']} reserva(s) activa(s)."
        )
        flash(msg, 'warning')
    else:
        flash(msg, 'success')
    return redirect(url_for('ambientes.catalogo'))


@ambientes_bp.route('/fichas/asignar', methods=['POST'])
@login_required
def asignar_ficha_ambiente_vista():
    """Asigna o retira el ambiente habitual de una ficha."""
    ficha_id = _entero_opcional(request.form.get('ficha_id'))
    ficha = db.session.get(Ficha, ficha_id) if ficha_id else None
    if not ficha:
        flash('Elige una ficha válida.', 'error')
        return redirect(url_for('ambientes.catalogo'))
    try:
        res = asignar_ambiente_a_ficha(ficha, request.form.get('ambiente_id'), current_user)
    except ErrorAmbiente as error:
        db.session.rollback()
        flash(str(error), 'error')
        return redirect(url_for('ambientes.catalogo'))
    destino = res['ambiente'].etiqueta_completa if res['ambiente'] else 'sin ambiente habitual'
    if res['aforo']['excede']:
        flash(f"Ficha {ficha.codigo} asignada a {destino}. {res['aforo']['mensaje']}", 'warning')
    else:
        flash(f'Ficha {ficha.codigo} actualizada: {destino}.', 'success')
    return redirect(url_for('ambientes.catalogo'))


@ambientes_bp.route('/novedades', methods=['POST'])
@login_required
def reportar_novedad_vista():
    """Permite a cualquier instructor, líder o coordinador reportar una novedad de infraestructura."""
    amb_id = _entero_opcional(request.form.get('ambiente_id'))
    ambiente = db.session.get(Ambiente, amb_id) if amb_id else None
    if not ambiente:
        flash('Selecciona el ambiente donde ocurrió la novedad.', 'error')
        return redirect(url_for('ambientes.catalogo'))
    try:
        reportar_novedad_ambiente(ambiente, request.form.to_dict(), current_user)
    except ErrorAmbiente as error:
        db.session.rollback()
        flash(str(error), 'error')
        return redirect(url_for('ambientes.catalogo'))
    flash(f'Reportaste la novedad en {ambiente.etiqueta_completa}. Coordinación fue notificada.', 'success')
    return redirect(url_for('ambientes.catalogo'))


@ambientes_bp.route('/novedades/<int:novedad_id>/actualizar', methods=['POST'])
@coordinacion_required
def actualizar_novedad_vista(novedad_id):
    """Permite a coordinación y admin actualizar o cerrar una novedad de infraestructura."""
    novedad = db.session.get(NovedadAmbiente, novedad_id)
    if not novedad:
        abort(404)
    try:
        actualizar_novedad_ambiente(
            novedad,
            request.form.get('estado') or '',
            request.form.get('resolucion'),
            current_user,
        )
    except ErrorAmbiente as error:
        db.session.rollback()
        flash(str(error), 'error')
        return redirect(url_for('ambientes.catalogo'))
    flash(f'Novedad actualizada a «{novedad.estado_etiqueta}».', 'success')
    return redirect(url_for('ambientes.catalogo'))


@ambientes_bp.route('/control-jornada', methods=['GET'])
@login_required
def control_jornada():
    """Tablero Control de jornada (hora exacta del llamado a lista) e historial consultable."""
    if not puede_ver_control_jornada():
        abort(403)
    hoy_f = fecha_hoy_colombia()
    modo = 'historial' if request.args.get('modo') == 'historial' else 'hoy'
    fecha = _fecha_arg('fecha', hoy_f)
    desde = _fecha_arg('desde', hoy_f - timedelta(days=14))
    hasta = _fecha_arg('hasta', hoy_f)
    if hasta < desde:
        desde, hasta = hasta, desde
    equipo_id = _entero_opcional(request.args.get('equipo_id'))
    jornada = (request.args.get('jornada') or '').strip() or None
    estado = (request.args.get('estado') or '').strip() or None
    ficha_id = _entero_opcional(request.args.get('ficha_id'))
    instructor_id = _entero_opcional(request.args.get('instructor_id'))

    panel = construir_control_jornada(
        current_user,
        fecha,
        equipo_id=equipo_id,
        jornada=jornada,
        estado=estado,
    )
    historial = (
        construir_historial_jornada(
            current_user,
            desde,
            hasta,
            ficha_id=ficha_id,
            instructor_id=instructor_id,
            equipo_id=equipo_id,
        )
        if modo == 'historial' else []
    )
    return render_template(
        'ambientes/control_jornada.html',
        modo=modo,
        panel=panel,
        historial=historial,
        fecha=fecha,
        desde=desde,
        hasta=hasta,
        equipo_id=equipo_id,
        jornada=jornada,
        estado=estado,
        ficha_id=ficha_id,
        instructor_id=instructor_id,
        equipos=_equipos_visibles(),
        fichas=_fichas_asignables(),
        instructores=Instructor.query.filter_by(activo=True).order_by(Instructor.nombre).all(),
        jornadas=JORNADAS,
        puede_control=True,
    )


@ambientes_bp.route('/control-jornada/recordar', methods=['POST'])
@login_required
def recordar_llamado():
    """Envía recordatorio manual al instructor de una ficha pendiente de llamado a lista."""
    if not puede_ver_control_jornada():
        abort(403)
    ficha_id = _entero_opcional(request.form.get('ficha_id'))
    fecha = parsear_fecha(request.form.get('fecha')) or fecha_hoy_colombia()
    jornada = (request.form.get('jornada') or 'manana').strip()
    if not ficha_id or jornada not in JORNADAS:
        flash('Faltan datos para enviar el recordatorio.', 'error')
        return redirect(url_for('ambientes.control_jornada', fecha=fecha.isoformat()))
    try:
        enviados = enviar_recordatorio_llamado_lista(current_user, ficha_id, fecha, jornada)
    except PermissionError as error:
        flash(str(error), 'error')
        return redirect(url_for('ambientes.control_jornada', fecha=fecha.isoformat()))
    db.session.commit()
    if enviados:
        flash(f'Enviaste recordatorio a {enviados} instructor(es).', 'success')
    else:
        flash('No se encontró un instructor distinto a tu cuenta para notificar.', 'info')
    return redirect(url_for('ambientes.control_jornada', fecha=fecha.isoformat()))


@ambientes_bp.route('/indicadores', methods=['GET'])
@login_required
def indicadores():
    """Indicadores de ocupación por ambiente, sede y jornada, y cumplimiento de llamado a lista."""
    if not puede_ver_control_jornada():
        abort(403)
    hoy_f = fecha_hoy_colombia()
    desde = _fecha_arg('desde', hoy_f.replace(day=1))
    hasta = _fecha_arg('hasta', hoy_f)
    if hasta < desde:
        desde, hasta = hasta, desde
    sede = (request.args.get('sede') or '').strip() or None
    datos = construir_indicadores_ambientes(current_user, desde, hasta, sede=sede)
    return render_template(
        'ambientes/indicadores.html',
        indicadores=datos,
        sede=sede,
        sedes=sedes_registradas(),
        puede_control=True,
    )


@ambientes_bp.route('/exportar/horarios', methods=['GET'])
@login_required
def exportar_horarios():
    """Descarga la parrilla gráfica de horarios de ambientes en Excel o PDF."""
    vista = 'mes' if request.args.get('vista') == 'mes' else 'semana'
    fecha = _fecha_arg('fecha', fecha_hoy_colombia())
    filtros = _filtros_comunes()
    solo_cruces = request.args.get('solo_cruces') in ('1', 'true', 'on')
    parrilla_datos = construir_parrilla_ambientes(vista, fecha, solo_cruces=solo_cruces, **filtros)
    formato = (request.args.get('formato') or 'excel').lower()
    if formato == 'pdf':
        contenido = generar_pdf_horarios_ambientes(parrilla_datos)
        return send_file(
            io.BytesIO(contenido),
            mimetype='application/pdf',
            as_attachment=True,
            download_name=f'ambientes_{vista}_{fecha.isoformat()}.pdf',
        )
    contenido = generar_excel_horarios_ambientes(parrilla_datos)
    return send_file(
        io.BytesIO(contenido),
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        as_attachment=True,
        download_name=f'ambientes_{vista}_{fecha.isoformat()}.xlsx',
    )


@ambientes_bp.route('/exportar/control-jornada', methods=['GET'])
@login_required
def exportar_control_jornada():
    """Descarga el Control de jornada o su historial en Excel o PDF."""
    if not puede_ver_control_jornada():
        abort(403)
    modo = 'historial' if request.args.get('modo') == 'historial' else 'hoy'
    hoy_f = fecha_hoy_colombia()
    equipo_id = _entero_opcional(request.args.get('equipo_id'))
    if modo == 'historial':
        desde = _fecha_arg('desde', hoy_f - timedelta(days=14))
        hasta = _fecha_arg('hasta', hoy_f)
        if hasta < desde:
            desde, hasta = hasta, desde
        filas = construir_historial_jornada(
            current_user,
            desde,
            hasta,
            ficha_id=_entero_opcional(request.args.get('ficha_id')),
            instructor_id=_entero_opcional(request.args.get('instructor_id')),
            equipo_id=equipo_id,
        )
        resumen = {
            'total': len(filas),
            'llamadas': len(filas),
            'pendientes': 0,
            'cambios_ambiente': sum(1 for f in filas if f['cambio_ambiente']),
            'cruces': 0,
        }
        titulo_periodo = f'{desde:%d/%m/%Y} al {hasta:%d/%m/%Y}'
        nombre_base = f'historial_jornada_{desde.isoformat()}_{hasta.isoformat()}'
    else:
        fecha = _fecha_arg('fecha', hoy_f)
        panel = construir_control_jornada(
            current_user,
            fecha,
            equipo_id=equipo_id,
            jornada=(request.args.get('jornada') or '').strip() or None,
            estado=(request.args.get('estado') or '').strip() or None,
        )
        filas = panel['filas']
        resumen = panel['resumen']
        titulo_periodo = fecha.strftime('%d/%m/%Y')
        nombre_base = f'control_jornada_{fecha.isoformat()}'

    formato = (request.args.get('formato') or 'excel').lower()
    if formato == 'pdf':
        contenido = generar_pdf_control_jornada(filas, resumen, titulo_periodo)
        return send_file(
            io.BytesIO(contenido),
            mimetype='application/pdf',
            as_attachment=True,
            download_name=f'{nombre_base}.pdf',
        )
    contenido = generar_excel_control_jornada(filas, resumen, titulo_periodo)
    return send_file(
        io.BytesIO(contenido),
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        as_attachment=True,
        download_name=f'{nombre_base}.xlsx',
    )


@ambientes_bp.route('/api/verificar-ocupacion', methods=['GET'])
@login_required
def api_verificar_ocupacion():
    """Endpoint JSON ligero para advertir cruces en vivo en llamado a lista o reservas."""
    amb_id = _entero_opcional(request.args.get('ambiente_id'))
    fecha = parsear_fecha(request.args.get('fecha'))
    jornada = (request.args.get('jornada') or '').strip()
    ficha_id = _entero_opcional(request.args.get('ficha_id'))
    if not amb_id or not fecha or jornada not in JORNADAS:
        return jsonify({'hay_choque': False, 'mensaje': '', 'alerta_mantenimiento': ''})
    if ficha_id:
        res = detectar_choque_asistencia_en_fecha(amb_id, ficha_id, fecha, jornada)
        return jsonify({
            'hay_choque': bool(res['hay_choque']),
            'mensaje': res['mensaje'],
            'alerta_mantenimiento': res['alerta_mantenimiento'],
        })
    if fecha.weekday() == 6:
        return jsonify({
            'hay_choque': True,
            'mensaje': 'No se crean reservas para el día domingo.',
            'alerta_mantenimiento': '',
        })
    festivo = nombre_festivo_colombia(fecha)
    if festivo:
        return jsonify({
            'hay_choque': True,
            'mensaje': f'No se crean reservas en festivo de Colombia ({festivo}).',
            'alerta_mantenimiento': '',
        })
    res = detectar_choques_ambiente(amb_id, None, fecha, fecha, 1 << fecha.weekday(), jornada)
    return jsonify({
        'hay_choque': bool(res['hay_choque']),
        'mensaje': res['mensaje'],
        'alerta_mantenimiento': res['alerta_mantenimiento'],
    })
