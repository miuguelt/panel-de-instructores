from collections import defaultdict
from datetime import datetime, time, timedelta

from app import db
from app.models.alertas import Alerta, PlanMejoramiento
from app.models.aprendiz import Aprendiz
from app.models.aseo import TurnoAseo
from app.models.asistencia import RegistroAsistencia, SesionAsistencia
from app.models.corte import Corte
from app.models.insignia import Insignia, InsigniaOtorgada
from app.models.juicio import JuicioEvaluativo
from app.models.observador import NotaObservador, TIPO_NEGATIVA, TIPO_POSITIVA
from app.models.ranking import ConfiguracionRanking, PuntajeHistorico
from app.models.tarea import Entrega, ProrrogaTarea, Tarea


CATALOGO_INSIGNIAS = (
    {
        'codigo': 'RACHA_HIERRO',
        'nombre': 'Racha de Hierro',
        'descripcion': 'Completa cuatro semanas seguidas sin fallas no justificadas.',
        'icono': '🔥',
        'tipo': 'automatica',
        'condicion_json': {'semanas': 4},
    },
    {
        'codigo': 'PUNTUALIDAD_TOTAL',
        'nombre': 'Puntualidad Total',
        'descripcion': 'Completa un mes de formación sin tardanzas.',
        'icono': '⏱️',
        'tipo': 'automatica',
        'condicion_json': {'minimo_sesiones': 4},
    },
    {
        'codigo': 'REGRESO_TRIUNFAL',
        'nombre': 'Regreso Triunfal',
        'descripcion': 'Mejora de forma clara su asistencia después de un periodo difícil.',
        'icono': '🌱',
        'tipo': 'automatica',
        'condicion_json': {'mejora_minima': 15},
    },
    {
        'codigo': 'PRIMERO_ENTREGAR',
        'nombre': 'Primero en Entregar',
        'descripcion': 'Realiza la primera entrega anticipada de una actividad.',
        'icono': '🚀',
        'tipo': 'automatica',
        'condicion_json': {},
    },
    {
        'codigo': 'NUNCA_TARDE',
        'nombre': 'Nunca Tarde',
        'descripcion': 'Completa cinco entregas seguidas antes de la fecha límite.',
        'icono': '✅',
        'tipo': 'automatica',
        'condicion_json': {'entregas': 5},
    },
    {
        'codigo': 'EVIDENCIA_DESTACADA',
        'nombre': 'Evidencia Destacada',
        'descripcion': 'El instructor reconoce una evidencia como ejemplo positivo para el grupo.',
        'icono': '⭐',
        'tipo': 'manual',
        'condicion_json': {},
    },
    {
        'codigo': 'MAYOR_ESCALADA',
        'nombre': 'Mayor Escalada',
        'descripcion': 'Logra el mayor avance de posiciones del periodo.',
        'icono': '📈',
        'tipo': 'automatica',
        'condicion_json': {},
    },
    {
        'codigo': 'CONSTANCIA',
        'nombre': 'Constancia',
        'descripcion': 'Mantiene o mejora su puntaje durante tres meses.',
        'icono': '🧭',
        'tipo': 'automatica',
        'condicion_json': {'meses': 3},
    },
    {
        'codigo': 'SEGUNDA_OPORTUNIDAD',
        'nombre': 'Segunda Oportunidad',
        'descripcion': 'Supera un periodo difícil y vuelve a una zona positiva de participación.',
        'icono': '🌟',
        'tipo': 'automatica',
        'condicion_json': {},
    },
    {
        'codigo': 'RETO_GRUPAL_ORO',
        'nombre': 'Campeón de Reto Grupal',
        'descripcion': 'El equipo triunfa en un reto técnico o formativo colaborativo de la ficha.',
        'icono': '🏆',
        'tipo': 'manual',
        'condicion_json': {},
    },
    {
        'codigo': 'SINERGIA_EQUIPO',
        'nombre': 'Sinergia de grupo',
        'descripcion': 'El equipo logra entregas colectivas a tiempo y con alta calidad técnica.',
        'icono': '🤝',
        'tipo': 'manual',
        'condicion_json': {},
    },
    {
        'codigo': 'INNOVACION_COLECTIVA',
        'nombre': 'Innovación en Equipo',
        'descripcion': 'Desarrollo de una solución destacada por su creatividad y aporte al grupo.',
        'icono': '💡',
        'tipo': 'manual',
        'condicion_json': {},
    },
    {
        'codigo': 'RESURGIMIENTO_HEROICO',
        'nombre': 'Resurgimiento Heroico',
        'descripcion': 'Supera un momento adverso y regresa con determinación a la zona de aprobación.',
        'icono': '🦅',
        'tipo': 'manual',
        'condicion_json': {},
    },
)


def obtener_configuracion(ficha_id, crear=False):
    config = ConfiguracionRanking.query.filter_by(ficha_id=ficha_id).first()
    if not config and crear:
        config = ConfiguracionRanking(ficha_id=ficha_id)
        db.session.add(config)
        db.session.flush()
    return config


def asegurar_catalogo_insignias(ficha_id):
    existentes = {
        insignia.codigo
        for insignia in Insignia.query.filter_by(ficha_id=ficha_id).all()
        if insignia.codigo
    }
    nuevas = []
    for datos in CATALOGO_INSIGNIAS:
        if datos['codigo'] not in existentes:
            insignia = Insignia(ficha_id=ficha_id, **datos)
            db.session.add(insignia)
            nuevas.append(insignia)
    if nuevas:
        db.session.flush()
    return nuevas


def _inicio_periodo(config, periodo, ahora):
    inicio_corte = config.inicio_corte
    if periodo == 'semanal':
        inicio = datetime.combine(
            (ahora - timedelta(days=ahora.weekday())).date(), time.min
        )
    elif periodo == 'mensual':
        inicio = datetime(ahora.year, ahora.month, 1)
    else:
        inicio = inicio_corte

    if inicio_corte and (not inicio or inicio_corte > inicio):
        return inicio_corte
    return inicio


def _en_periodo_sesion(sesion, inicio, fin, inicio_corte):
    if sesion.fecha > fin.date():
        return False
    if inicio and sesion.fecha < inicio.date():
        return False
    if (
        inicio_corte
        and sesion.fecha == inicio_corte.date()
        and (not sesion.creada_en or sesion.creada_en < inicio_corte)
    ):
        return False
    return True


def _en_periodo_fecha(fecha, inicio, fin):
    if not fecha:
        return inicio is None
    return (not inicio or fecha >= inicio) and fecha <= fin


def _numero_calificacion(valor):
    if valor is None:
        return None
    try:
        return float(str(valor).strip().replace(',', '.'))
    except (TypeError, ValueError):
        return None


def _calidad_entrega(entrega, limite_efectivo, ahora, umbral_alta):
    """Evalúa la calidad y cumplimiento de una entrega devolviendo (calidad_ponderada, es_a_tiempo, es_alta)."""
    if not entrega:
        return 0.0, False, False

    fecha_entrega = entrega.fecha_entrega or ahora
    es_a_tiempo = (
        bool(entrega.registrada_por_instructor)
        or not limite_efectivo
        or fecha_entrega <= limite_efectivo
    )

    nota = _numero_calificacion(entrega.calificacion)
    es_alta = False
    if nota is not None:
        if nota >= umbral_alta:
            es_alta = True
        # Si la nota es <= 5.0 (escala colombiana habitual 1.0 - 5.0)
        if nota <= 5.0:
            calidad = max(0.0, min(1.0, nota / 5.0))
        else:
            calidad = max(0.0, min(1.0, nota / 100.0))
    elif entrega.calificacion:
        txt = str(entrega.calificacion).strip().upper()
        if txt in ('A', 'APROBADO', 'APROBADA'):
            calidad = 1.0
            es_alta = True
        elif txt in ('D', 'NO APROBADO', 'DEFICIENTE'):
            calidad = 0.0
        else:
            calidad = 1.0 if es_a_tiempo else 0.75
    else:
        # Según estado_revision
        estado = (entrega.estado_revision or 'pendiente').lower()
        if estado == 'aprobada':
            calidad = 1.0
        elif estado == 'corregir':
            calidad = 0.6
        elif estado == 'rechazada':
            calidad = 0.0
        else:  # pendiente
            calidad = 1.0 if es_a_tiempo else 0.75

    # Factor de temporalidad: si es a tiempo factor 1.0; si es tardía pero no rechazada 0.75
    factor_tiempo = 1.0 if es_a_tiempo else (0.75 if entrega.estado_revision != 'rechazada' else 0.0)
    return calidad * factor_tiempo, es_a_tiempo, es_alta


def _racha_perfecta(registros, sesiones_map, semanas, ahora):
    if semanas <= 0:
        return False
    dias_ventana = min((semanas * 7) - 1, ahora.date().toordinal() - 1)
    inicio = ahora.date() - timedelta(days=dias_ventana)
    semanas_con_sesion = set()
    for registro in registros:
        sesion = sesiones_map.get(registro.sesion_id)
        if not sesion or sesion.fecha < inicio or sesion.fecha > ahora.date():
            continue
        semanas_con_sesion.add(sesion.fecha.isocalendar()[:2])
        if registro.estado == 'FALTA':
            return False
    return len(semanas_con_sesion) >= semanas


def _alias_aprendiz(aprendiz):
    return f'Aprendiz {aprendiz.id:03d}'


def calcular_ranking(ficha_id, periodo='general', ahora=None, corte_id=None):
    ahora = ahora or datetime.utcnow()
    if periodo not in ('general', 'semanal', 'mensual'):
        periodo = 'general'

    config = obtener_configuracion(ficha_id, crear=True)
    corte = db.session.get(Corte, corte_id) if corte_id is not None else None
    if corte and corte.ficha_id != ficha_id:
        corte = None
    inicio = corte.fecha_inicio if corte else _inicio_periodo(config, periodo, ahora)
    inicio_corte = corte.fecha_inicio if corte else config.inicio_corte
    # Mismo universo que el llamado a lista: los condicionados siguen en clase.
    aprendices = Aprendiz.query_llamado_lista(ficha_id).all()

    # 1. Sesiones y Asistencia (solo sesiones reales con al menos un registro)
    consulta_sesiones = SesionAsistencia.query.filter(
        SesionAsistencia.ficha_id == ficha_id,
        db.exists().where(RegistroAsistencia.sesion_id == SesionAsistencia.id),
    )
    if corte:
        consulta_sesiones = consulta_sesiones.filter(SesionAsistencia.corte_id == corte.id)
    sesiones = [
        sesion
        for sesion in consulta_sesiones.all()
        if _en_periodo_sesion(sesion, inicio, ahora, inicio_corte)
    ]
    sesiones_map = {sesion.id: sesion for sesion in sesiones}
    registros_por_aprendiz = defaultdict(list)
    if sesiones_map:
        registros = RegistroAsistencia.query.filter(
            RegistroAsistencia.sesion_id.in_(sesiones_map)
        ).all()
        for registro in registros:
            registros_por_aprendiz[registro.aprendiz_id].append(registro)

    # 2. Tareas, Entregas y Prórrogas
    consulta_tareas = Tarea.query.filter_by(ficha_id=ficha_id)
    if corte:
        consulta_tareas = consulta_tareas.filter(Tarea.corte_id == corte.id)
    tareas = [
        tarea
        for tarea in consulta_tareas.all()
        if _en_periodo_fecha(tarea.creada_en, inicio, ahora)
    ]
    tareas_map = {tarea.id: tarea for tarea in tareas}
    entregas_por_aprendiz = defaultdict(dict)
    prorrogas_map = {}
    from app.models.grupo import Grupo, GrupoAprendiz
    miembros_por_grupo = defaultdict(list)
    grupos_activos = Grupo.query.filter_by(ficha_id=ficha_id, activo=True).all()
    if grupos_activos:
        for ga in GrupoAprendiz.query.filter(GrupoAprendiz.grupo_id.in_([g.id for g in grupos_activos])).all():
            miembros_por_grupo[ga.grupo_id].append(ga.aprendiz_id)

    otorgamientos = InsigniaOtorgada.query.join(Insignia).filter(
        Insignia.ficha_id == ficha_id
    ).order_by(InsigniaOtorgada.fecha_obtencion.desc()).all()
    insignias_por_aprendiz = defaultdict(list)
    insignias_grupales_por_aprendiz = defaultdict(list)
    for otorgamiento in otorgamientos:
        if otorgamiento.aprendiz_id:
            insignias_por_aprendiz[otorgamiento.aprendiz_id].append(otorgamiento.insignia)
        elif otorgamiento.grupo_id and otorgamiento.grupo_id in miembros_por_grupo:
            for m_id in miembros_por_grupo[otorgamiento.grupo_id]:
                insignias_grupales_por_aprendiz[m_id].append(otorgamiento.insignia)

    if tareas_map:
        entregas = Entrega.query.filter(Entrega.tarea_id.in_(tareas_map)).all()
        for entrega in sorted(entregas, key=lambda item: item.fecha_entrega or ahora):
            tarea_obj = tareas_map.get(entrega.tarea_id)
            if (
                tarea_obj
                and tarea_obj.es_grupal
                and entrega.grupo_id
                and entrega.grupo_id in miembros_por_grupo
            ):
                for miembro_id in miembros_por_grupo[entrega.grupo_id]:
                    entregas_por_aprendiz[miembro_id].setdefault(
                        entrega.tarea_id, entrega
                    )
            else:
                entregas_por_aprendiz[entrega.aprendiz_id].setdefault(
                    entrega.tarea_id, entrega
                )
        for pr in ProrrogaTarea.query.filter(ProrrogaTarea.tarea_id.in_(tareas_map)).all():
            prorrogas_map[(pr.tarea_id, pr.aprendiz_id)] = pr

    # 3. Juicios Evaluativos
    juicios = JuicioEvaluativo.query.filter(
        JuicioEvaluativo.ficha_id == ficha_id,
    ).all()
    juicios_por_aprendiz = defaultdict(list)
    for j in juicios:
        juicios_por_aprendiz[j.aprendiz_id].append(j)

    # 4. Formación Integral: Observador, Turnos de Aseo, Planes y Alertas
    consulta_notas = NotaObservador.query.filter_by(ficha_id=ficha_id)
    if inicio:
        consulta_notas = consulta_notas.filter(NotaObservador.fecha >= inicio.date())
    consulta_notas = consulta_notas.filter(NotaObservador.fecha <= ahora.date())
    notas_por_aprendiz = defaultdict(list)
    for nota in consulta_notas.all():
        notas_por_aprendiz[nota.aprendiz_id].append(nota)

    consulta_turnos = TurnoAseo.query.filter_by(ficha_id=ficha_id)
    if inicio:
        consulta_turnos = consulta_turnos.filter(TurnoAseo.fecha >= inicio.date())
    consulta_turnos = consulta_turnos.filter(TurnoAseo.fecha <= ahora.date())
    turnos_aseo = consulta_turnos.all()

    consulta_planes = PlanMejoramiento.query.filter_by(ficha_id=ficha_id)
    if inicio:
        consulta_planes = consulta_planes.filter(PlanMejoramiento.fecha_creacion >= inicio)
    consulta_planes = consulta_planes.filter(PlanMejoramiento.fecha_creacion <= ahora)
    planes_por_aprendiz = defaultdict(list)
    for plan in consulta_planes.all():
        planes_por_aprendiz[plan.aprendiz_id].append(plan)

    consulta_alertas = Alerta.query.filter_by(ficha_id=ficha_id, estado='activa')
    if inicio:
        consulta_alertas = consulta_alertas.filter(Alerta.fecha_generada >= inicio)
    alertas_por_aprendiz = defaultdict(list)
    for alerta in consulta_alertas.all():
        if alerta.aprendiz_id:
            alertas_por_aprendiz[alerta.aprendiz_id].append(alerta)

    # 5. Histórico para cálculo de tendencia
    fecha_referencia = ahora - timedelta(days=7)
    consulta_historicos = PuntajeHistorico.query.filter(
        PuntajeHistorico.ficha_id == ficha_id,
        PuntajeHistorico.fecha_corte <= fecha_referencia,
    )
    # Sin corte, la tendencia compara solo con instantáneas del ranking general.
    consulta_historicos = consulta_historicos.filter(
        PuntajeHistorico.corte_id == corte_id
        if corte_id is not None
        else PuntajeHistorico.corte_id.is_(None)
    )
    historicos = consulta_historicos.order_by(PuntajeHistorico.fecha_corte.desc()).all()
    anterior_por_aprendiz = {}
    for historico in historicos:
        anterior_por_aprendiz.setdefault(historico.aprendiz_id, historico)

    # 6. Rebalanceo dinámico de pesos evaluables
    tiene_sesiones = bool(sesiones)
    tiene_tareas = bool(tareas)
    tiene_juicios = bool(juicios)
    fase_inicial = (not tiene_sesiones and not tiene_tareas)

    peso_asist_base = config.peso_asistencia
    peso_evid_base = config.peso_evidencias
    peso_juic_base = config.peso_juicios

    # Si peso_juic_base está en 0 pero la ficha cuenta con juicios evaluativos oficiales:
    if peso_juic_base <= 0.01 and tiene_juicios:
        if fase_inicial:
            peso_juic_base = 100.0
        elif not tiene_tareas or not tiene_sesiones:
            peso_juic_base = 30.0

    pesos_activos = {}
    if tiene_sesiones and peso_asist_base > 0:
        pesos_activos['asistencia'] = peso_asist_base
    if tiene_tareas and peso_evid_base > 0:
        pesos_activos['evidencias'] = peso_evid_base
    if tiene_juicios and peso_juic_base > 0:
        pesos_activos['juicios'] = peso_juic_base

    suma_pesos = sum(pesos_activos.values())
    if suma_pesos > 0:
        peso_asist_efectivo = (pesos_activos.get('asistencia', 0.0) / suma_pesos) * 100.0
        peso_evid_efectivo = (pesos_activos.get('evidencias', 0.0) / suma_pesos) * 100.0
        peso_juic_efectivo = (pesos_activos.get('juicios', 0.0) / suma_pesos) * 100.0
    else:
        peso_asist_efectivo = config.peso_asistencia
        peso_evid_efectivo = config.peso_evidencias
        peso_juic_efectivo = config.peso_juicios

    config.fase_inicial = fase_inicial
    config.pesos_efectivos = {
        'asistencia': round(peso_asist_efectivo, 1),
        'evidencias': round(peso_evid_efectivo, 1),
        'juicios': round(peso_juic_efectivo, 1),
    }

    filas = []
    for aprendiz in aprendices:
        registros = registros_por_aprendiz.get(aprendiz.id, [])
        justificadas = sum(
            1
            for registro in registros
            if registro.estado in ('FALTA_JUSTIFICADA', 'EXCUSA_MEDICA')
        )
        asistencias_puntuales = sum(
            1 for registro in registros if registro.estado == 'ASISTE'
        )
        tardanzas = sum(
            1 for registro in registros if registro.estado == 'TARDANZA'
        )
        no_justificadas = sum(
            1 for registro in registros if registro.estado == 'FALTA'
        )
        sesiones_computables = max(len(registros) - justificadas, 0)
        if sesiones_computables:
            # Criterio único de asistencia: solo descuentan las faltas sin justificar.
            porcentaje_asistencia = min(
                100.0,
                ((asistencias_puntuales + tardanzas) / sesiones_computables) * 100.0,
            )
        elif registros and justificadas == len(registros):
            porcentaje_asistencia = 100.0
        else:
            porcentaje_asistencia = 0.0

        entregas = entregas_por_aprendiz.get(aprendiz.id, {})
        entregadas_a_tiempo = 0
        entregas_anticipadas = 0
        calificaciones_altas = 0
        suma_calidad_evidencias = 0.0

        for tarea in tareas:
            prorroga = prorrogas_map.get((tarea.id, aprendiz.id))
            limite_efectivo = (
                prorroga.nueva_fecha_limite
                if prorroga and prorroga.nueva_fecha_limite
                else tarea.fecha_limite
            )
            entrega = entregas.get(tarea.id)
            if not entrega:
                continue

            calidad_ponderada, es_a_tiempo, es_alta = _calidad_entrega(
                entrega, limite_efectivo, ahora, config.umbral_calificacion_alta
            )
            suma_calidad_evidencias += calidad_ponderada * 100.0
            if es_a_tiempo:
                entregadas_a_tiempo += 1
            if es_alta:
                calificaciones_altas += 1

            fecha_entrega = entrega.fecha_entrega or ahora
            fecha_anticipacion = None
            if limite_efectivo:
                horas_anticipacion = max(config.horas_entrega_anticipada, 0)
                minimo = datetime.min.replace(tzinfo=limite_efectivo.tzinfo)
                horas_disponibles = (limite_efectivo - minimo) // timedelta(hours=1)
                fecha_anticipacion = (
                    minimo if horas_anticipacion > horas_disponibles
                    else limite_efectivo - timedelta(hours=horas_anticipacion)
                )
            if (
                fecha_anticipacion is not None
                and not entrega.registrada_por_instructor
                and fecha_entrega <= fecha_anticipacion
            ):
                entregas_anticipadas += 1

        porcentaje_evidencias = (
            (suma_calidad_evidencias / len(tareas)) if tareas else 0.0
        )

        juicios_aprendiz = juicios_por_aprendiz.get(aprendiz.id, [])
        total_juicios = len(juicios_aprendiz)
        aprobados = sum(1 for j in juicios_aprendiz if j.juicio and j.juicio.strip().upper() == 'APROBADO')
        porcentaje_aprobados = (aprobados / total_juicios * 100.0) if total_juicios else 0.0

        # Mérito formativo / Integral
        turnos_ap = [t for t in turnos_aseo if t.incluye(aprendiz.id)]
        turnos_cumplidos = sum(
            1 for t in turnos_ap
            if (t.aprendiz_1_id == aprendiz.id and t.completado_1)
            or (t.aprendiz_2_id == aprendiz.id and t.completado_2)
            or t.estado == 'cumplido'
        )
        notas_ap = notas_por_aprendiz.get(aprendiz.id, [])
        reconocimientos = sum(1 for n in notas_ap if n.tipo == TIPO_POSITIVA)
        llamados_atencion = sum(1 for n in notas_ap if n.tipo == TIPO_NEGATIVA)

        planes_ap = planes_por_aprendiz.get(aprendiz.id, [])
        planes_cumplidos = sum(1 for p in planes_ap if p.estado in ('cumplido', 'aprobado'))

        alertas_criticas = sum(
            1 for a in alertas_por_aprendiz.get(aprendiz.id, [])
            if a.estado == 'activa' and a.nivel == 'roja' and a.tipo in ('comite_desercion', 'asistencia')
        )

        medallas_grupo = insignias_grupales_por_aprendiz.get(aprendiz.id, [])
        merito_formativo = (
            (turnos_cumplidos * 1.5)
            + (reconocimientos * 2.0)
            + (planes_cumplidos * 2.0)
            + (len(medallas_grupo) * 1.5)
        )
        # Los llamados de atención y las alertas siguen el debido proceso del
        # reglamento; restarlos aquí sería una sanción paralela, así que no
        # afectan el puntaje.

        puntos_asistencia = (peso_asist_efectivo * porcentaje_asistencia) / 100.0
        puntos_evidencias = (peso_evid_efectivo * porcentaje_evidencias) / 100.0
        puntos_juicios = (peso_juic_efectivo * porcentaje_aprobados) / 100.0

        tiene_racha = _racha_perfecta(
            registros, sesiones_map, config.semanas_racha, ahora
        )

        bonus = (
            entregas_anticipadas * config.bonus_entrega_anticipada
            + calificaciones_altas * config.bonus_calificacion_alta
            + (config.bonus_racha_asistencia if tiene_racha else 0.0)
            + max(0.0, merito_formativo)
        )
        penalizacion = (
            no_justificadas * config.penalizacion_falla_injustificada
            + max(0.0, -merito_formativo)
        )

        total = max(0.0, puntos_asistencia + puntos_evidencias + puntos_juicios + bonus - penalizacion)

        filas.append(
            {
                'aprendiz': aprendiz,
                'nombre_visible': aprendiz.nombre_completo,
                'porcentaje_asistencia': round(porcentaje_asistencia, 1),
                'porcentaje_evidencias': round(porcentaje_evidencias, 1),
                'porcentaje_aprobados': round(porcentaje_aprobados, 1),
                'puntaje_asistencia': round(puntos_asistencia, 2),
                'puntaje_evidencias': round(puntos_evidencias, 2),
                'puntaje_juicios': round(puntos_juicios, 2),
                'merito_formativo': round(merito_formativo, 2),
                'turnos_aseo_cumplidos': turnos_cumplidos,
                'reconocimientos': reconocimientos,
                'llamados_atencion': llamados_atencion,
                'alertas_criticas': alertas_criticas,
                'tardanzas': tardanzas,
                'bonus': round(bonus, 2),
                'penalizacion': round(penalizacion, 2),
                'puntaje_total': round(total, 2),
                'barra_puntaje': min(round(total, 2), 100.0),
                'faltas_no_justificadas': no_justificadas,
                'entregadas_a_tiempo': entregadas_a_tiempo,
                'total_tareas': len(tareas),
                'total_juicios': total_juicios,
                'aprobados': aprobados,
                'tiene_racha': tiene_racha,
                'fase_inicial': fase_inicial,
                'posicion_anterior': (
                    anterior_por_aprendiz[aprendiz.id].posicion
                    if aprendiz.id in anterior_por_aprendiz
                    else None
                ),
            }
        )

    filas.sort(
        key=lambda fila: (
            -fila['puntaje_total'],
            -fila['porcentaje_evidencias'],
            -fila['porcentaje_asistencia'],
            -fila['porcentaje_aprobados'],
            -fila['merito_formativo'],
            fila['aprendiz'].apellidos.lower(),
            fila['aprendiz'].nombre.lower(),
        )
    )

    for posicion, fila in enumerate(filas, start=1):
        fila['posicion'] = posicion
        fila['medalla'] = {1: '🥇', 2: '🥈', 3: '🥉'}.get(posicion)
        anterior = fila['posicion_anterior']
        if anterior is None or anterior == posicion:
            fila['tendencia'] = 'estable'
            fila['tendencia_icono'] = '→'
        elif posicion < anterior:
            fila['tendencia'] = 'sube'
            fila['tendencia_icono'] = '↑'
        else:
            fila['tendencia'] = 'baja'
            fila['tendencia_icono'] = '↓'
        meds_ind = insignias_por_aprendiz.get(fila['aprendiz'].id, [])
        meds_grp = insignias_grupales_por_aprendiz.get(fila['aprendiz'].id, [])
        fila['insignias'] = (meds_ind + meds_grp)[:4]
        fila['insignias_individuales'] = meds_ind
        fila['insignias_grupales'] = meds_grp
        fila['total_insignias_grupales'] = len(meds_grp)
        if config.modo_anonimo_parcial:
            fila['alias'] = _alias_aprendiz(fila['aprendiz'])
        else:
            fila['alias'] = fila['aprendiz'].nombre_completo

    return filas, config


def guardar_snapshot(ficha_id, filas, ahora=None, tipo='automatico', corte_id=None):
    inicio_dia = datetime.combine(ahora.date(), time.min)
    fin_dia = inicio_dia + timedelta(days=1)
    existentes = {}
    if tipo == 'automatico':
        consulta = PuntajeHistorico.query.filter(
            PuntajeHistorico.ficha_id == ficha_id,
            PuntajeHistorico.tipo_corte == tipo,
            PuntajeHistorico.fecha_corte >= inicio_dia,
            PuntajeHistorico.fecha_corte < fin_dia,
        )
        if corte_id is None:
            consulta = consulta.filter(PuntajeHistorico.corte_id.is_(None))
        else:
            consulta = consulta.filter(PuntajeHistorico.corte_id == corte_id)
        registros = consulta.all()
        existentes = {registro.aprendiz_id: registro for registro in registros}

    for fila in filas:
        historico = existentes.get(fila['aprendiz'].id)
        if not historico:
            historico = PuntajeHistorico(
                aprendiz_id=fila['aprendiz'].id,
                ficha_id=ficha_id,
                tipo_corte=tipo,
                corte_id=corte_id,
            )
            db.session.add(historico)
        historico.fecha_corte = ahora
        historico.puntaje_total = fila['puntaje_total']
        historico.puntaje_asistencia = fila['puntaje_asistencia']
        historico.puntaje_evidencias = fila['puntaje_evidencias']
        historico.puntaje_juicios = fila['puntaje_juicios']
        historico.posicion = fila['posicion']


def _otorgar(aprendiz_id, insignia, nuevas, otorgadas=None):
    if not insignia or not insignia.activa:
        return
    if otorgadas is not None:
        if (aprendiz_id, insignia.id) in otorgadas:
            return
        otorgadas.add((aprendiz_id, insignia.id))
    else:
        existe = InsigniaOtorgada.query.filter_by(
            aprendiz_id=aprendiz_id, insignia_id=insignia.id
        ).first()
        if existe:
            return
    otorgamiento = InsigniaOtorgada(
        aprendiz_id=aprendiz_id,
        insignia_id=insignia.id,
        otorgada_por='sistema',
    )
    db.session.add(otorgamiento)
    nuevas.append(otorgamiento)


class _DatosInsignias:
    """Datos de la ficha necesarios para evaluar las insignias de todos sus aprendices.

    Cada condicion se comprobaba consultando la BD por aprendiz (y en el caso de
    'Primero en Entregar', por aprendiz y tarea). En una ficha de 30 aprendices
    con 10 tareas eran mas de 400 consultas; aqui son seis, una por conjunto.
    """

    def __init__(self, ficha_id, ahora):
        inicio_mes = datetime(ahora.year, ahora.month, 1).date()
        self.registros_mes = defaultdict(list)
        filas = (
            db.session.query(RegistroAsistencia.aprendiz_id, RegistroAsistencia.estado)
            .join(SesionAsistencia, RegistroAsistencia.sesion_id == SesionAsistencia.id)
            .filter(
                SesionAsistencia.ficha_id == ficha_id,
                SesionAsistencia.fecha >= inicio_mes,
                SesionAsistencia.fecha <= ahora.date(),
            )
            .all()
        )
        for aprendiz_id, estado in filas:
            self.registros_mes[aprendiz_id].append(estado)

        tareas = Tarea.query.filter_by(ficha_id=ficha_id).all()
        limites = {tarea.id: tarea.fecha_limite for tarea in tareas}
        entregas = (
            Entrega.query
            .join(Tarea, Entrega.tarea_id == Tarea.id)
            .filter(Tarea.ficha_id == ficha_id)
            .order_by(Entrega.fecha_entrega.asc(), Entrega.id.asc())
            .all()
        )

        # Primera entrega de cada tarea, siempre que llegara dentro del plazo.
        primera_por_tarea = {}
        for entrega in entregas:
            primera_por_tarea.setdefault(entrega.tarea_id, entrega)
        self.primeros_en_entregar = set()
        for tarea_id, entrega in primera_por_tarea.items():
            limite = limites.get(tarea_id)
            if not limite or (entrega.fecha_entrega and entrega.fecha_entrega <= limite):
                self.primeros_en_entregar.add(entrega.aprendiz_id)

        # Ultimas cinco entregas de cada aprendiz, de la mas reciente a la mas antigua.
        self.ultimas_entregas = defaultdict(list)
        for entrega in reversed(entregas):
            self.ultimas_entregas[entrega.aprendiz_id].append(
                (entrega.fecha_entrega, limites.get(entrega.tarea_id))
            )

        self.historicos = defaultdict(list)
        for historico in PuntajeHistorico.query.filter_by(ficha_id=ficha_id).order_by(
            PuntajeHistorico.fecha_corte.asc()
        ).all():
            self.historicos[historico.aprendiz_id].append(historico)

        self.otorgadas = {
            (otorgada.aprendiz_id, otorgada.insignia_id)
            for otorgada in InsigniaOtorgada.query.join(Insignia).filter(
                Insignia.ficha_id == ficha_id
            ).all()
        }


def _cumple_puntualidad_mes(aprendiz_id, datos, minimo=4):
    estados = datos.registros_mes.get(aprendiz_id, [])
    if len(estados) < minimo:
        return False
    if any(estado in ('TARDANZA', 'FALTA', 'FALTA_JUSTIFICADA') for estado in estados):
        return False
    return sum(1 for e in estados if e == 'ASISTE') >= minimo


def _fue_primero_en_entregar(aprendiz_id, datos):
    return aprendiz_id in datos.primeros_en_entregar


def _cinco_entregas_tempranas(aprendiz_id, datos):
    entregas = datos.ultimas_entregas.get(aprendiz_id, [])[:5]
    return len(entregas) == 5 and all(
        limite and fecha_entrega and fecha_entrega < limite
        for fecha_entrega, limite in entregas
    )


def _historial_mejora(aprendiz_id, datos, campo, actual, minimo_anterior, mejora):
    valores = [getattr(item, campo) for item in datos.historicos.get(aprendiz_id, [])]
    return bool(valores) and min(valores) <= minimo_anterior and actual >= min(valores) + mejora


def _cumple_constancia(aprendiz_id, datos):
    por_mes = {}
    for item in datos.historicos.get(aprendiz_id, []):
        por_mes[(item.fecha_corte.year, item.fecha_corte.month)] = item.puntaje_total
    ultimos = list(por_mes.values())[-3:]
    return len(ultimos) == 3 and all(
        actual >= anterior for anterior, actual in zip(ultimos, ultimos[1:])
    ) and ultimos[-1] >= 70


def evaluar_insignias(ficha_id, filas, ahora=None):
    ahora = ahora or datetime.utcnow()
    asegurar_catalogo_insignias(ficha_id)
    catalogo = {
        insignia.codigo: insignia
        for insignia in Insignia.query.filter_by(ficha_id=ficha_id).all()
        if insignia.codigo
    }
    nuevas = []
    datos = _DatosInsignias(ficha_id, ahora)
    otorgadas = datos.otorgadas

    for fila in filas:
        aprendiz_id = fila['aprendiz'].id
        if fila['tiene_racha']:
            _otorgar(aprendiz_id, catalogo.get('RACHA_HIERRO'), nuevas, otorgadas)
        if _cumple_puntualidad_mes(aprendiz_id, datos):
            _otorgar(aprendiz_id, catalogo.get('PUNTUALIDAD_TOTAL'), nuevas, otorgadas)
        if _fue_primero_en_entregar(aprendiz_id, datos):
            _otorgar(aprendiz_id, catalogo.get('PRIMERO_ENTREGAR'), nuevas, otorgadas)
        if _cinco_entregas_tempranas(aprendiz_id, datos):
            _otorgar(aprendiz_id, catalogo.get('NUNCA_TARDE'), nuevas, otorgadas)
        if _historial_mejora(
            aprendiz_id,
            datos,
            'puntaje_asistencia',
            fila['puntaje_asistencia'],
            25,
            15,
        ) and fila['puntaje_asistencia'] >= 60:
            _otorgar(aprendiz_id, catalogo.get('REGRESO_TRIUNFAL'), nuevas, otorgadas)
        if _historial_mejora(
            aprendiz_id,
            datos,
            'puntaje_total',
            fila['puntaje_total'],
            60,
            20,
        ) and fila['puntaje_total'] >= 80:
            _otorgar(aprendiz_id, catalogo.get('SEGUNDA_OPORTUNIDAD'), nuevas, otorgadas)
        if _cumple_constancia(aprendiz_id, datos):
            _otorgar(aprendiz_id, catalogo.get('CONSTANCIA'), nuevas, otorgadas)

    escaladas = [
        (
            fila['posicion_anterior'] - fila['posicion'],
            fila['aprendiz'].id,
        )
        for fila in filas
        if fila['posicion_anterior'] is not None
        and fila['posicion_anterior'] > fila['posicion']
    ]
    if escaladas:
        mayor = max(escalada for escalada, _ in escaladas)
        for escalada, aprendiz_id in escaladas:
            if escalada == mayor:
                _otorgar(aprendiz_id, catalogo.get('MAYOR_ESCALADA'), nuevas, otorgadas)

    return nuevas


def actualizar_participacion_ficha(ficha_id, ahora=None, corte_id=None):
    ahora = ahora or datetime.utcnow()
    obtener_configuracion(ficha_id, crear=True)
    asegurar_catalogo_insignias(ficha_id)
    filas, _ = calcular_ranking(
        ficha_id,
        periodo='general',
        ahora=ahora,
        corte_id=corte_id,
    )
    nuevas = evaluar_insignias(ficha_id, filas, ahora=ahora)
    guardar_snapshot(ficha_id, filas, ahora=ahora, corte_id=corte_id)
    # Los ids se leen antes del commit: al confirmar, SQLAlchemy expira los
    # objetos y quien recorra las filas despues recargaria un aprendiz por
    # consulta. Una sola lectura en bloque los repuebla.
    ids_aprendices = [fila['aprendiz'].id for fila in filas]
    db.session.commit()
    if ids_aprendices:
        Aprendiz.query.filter(Aprendiz.id.in_(ids_aprendices)).all()
    return filas, nuevas


def mensaje_motivacional(fila):
    if fila['posicion'] <= 3:
        return '¡Vas muy bien! Tu constancia se está notando; sigue cuidando ese ritmo.'
    if fila['tendencia'] == 'sube':
        return '¡Buen avance! Estás subiendo gracias a tu participación y cumplimiento.'
    if fila['porcentaje_evidencias'] < 70:
        return 'Cada entrega cuenta. Organiza la próxima con tiempo y sigue avanzando paso a paso.'
    if fila['porcentaje_asistencia'] < 80:
        return 'Tu proceso puede mejorar con cada sesión. Si necesitas apoyo, conversa con tu instructor.'
    return 'Vas construyendo un proceso constante. ¡Sigue así!'
