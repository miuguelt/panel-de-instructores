"""Servicio centralizado para la Visión General de la Ficha (Ficha 360).

Consolida en un único punto de verdad (SSoT) el estado pedagógico, operativo,
disciplinario y de asistencia de la ficha que el instructor está gestionando.

Reglas de cálculo:
- Las columnas de fecha se guardan en UTC; "hoy" es siempre el día en Colombia.
- Con un corte seleccionado, asistencia, tareas y entregas se limitan a ese
  corte. Juicios, alertas, planes y observador no tienen corte: cubren la ficha.
- El cumplimiento de entregas cuenta pares únicos (tarea, aprendiz activo); los
  reenvíos no suman y las tareas grupales solo esperan a sus integrantes.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Set, Tuple
from sqlalchemy import func, or_
from sqlalchemy.orm import joinedload

from app import db
from app.models.ficha import Ficha
from app.models.aprendiz import Aprendiz, ESTADOS_EN_FORMACION
from app.models.asistencia import RegistroAsistencia, SesionAsistencia
from app.models.tarea import Tarea, Entrega, MODALIDAD_EVIDENCIA
from app.models.alertas import Alerta, ConfiguracionAlertas
from app.models.aseo import TurnoAseo
from app.models.juicio import JuicioEvaluativo
from app.models.observador import NotaObservador
from app.services.cronograma import obtener_cronograma
from app.services.estado_ficha import fecha_local
from app.services.fases_dashboard import obtener_seguimiento_fases_dashboard
from app.services.permisos import tareas_visibles
from app.services.asistencia import contar_sesiones_registradas, resumen_asistencia_aprendiz
from app.services.trabajos_grupales import obtener_destinatarios_y_entregas_grupales
from app.services.emparejamiento_juicios import es_aprobado as juicio_aprobado


ESTADOS_FALTA = ('FALTA', 'FALTA_JUSTIFICADA', 'EXCUSA_MEDICA')
DIAS_HORIZONTE_VENCIMIENTOS = 15
MAX_TAREAS_PROXIMAS = 5
UMBRAL_TAREAS_ROJO = 3
UMBRAL_TAREAS_AMARILLO = 1


def _faltas_por_aprendiz(ficha_id: int, corte_id: Optional[int] = None) -> Dict[int, Dict[str, int]]:
    """Cuenta inasistencias por aprendiz y estado en una sola consulta agregada."""
    consulta = (
        db.session.query(
            RegistroAsistencia.aprendiz_id,
            RegistroAsistencia.estado,
            func.count(RegistroAsistencia.id),
        )
        .join(SesionAsistencia, RegistroAsistencia.sesion_id == SesionAsistencia.id)
        .filter(
            SesionAsistencia.ficha_id == ficha_id,
            RegistroAsistencia.estado.in_(ESTADOS_FALTA),
        )
    )
    if corte_id is not None:
        consulta = consulta.filter(SesionAsistencia.corte_id == corte_id)
    filas = consulta.group_by(RegistroAsistencia.aprendiz_id, RegistroAsistencia.estado).all()
    conteo: Dict[int, Dict[str, int]] = {}
    for aprendiz_id, estado, cantidad in filas:
        conteo.setdefault(aprendiz_id, {})[estado] = cantidad
    return conteo


def _ultima_entrega_por_aprendiz(tareas: List[Tarea]) -> Dict[tuple[int, int], Entrega]:
    """Mapa {(tarea_id, aprendiz_id): entrega_mas_reciente} en una sola consulta."""
    ids_tareas = [t.id for t in tareas]
    if not ids_tareas:
        return {}
    entregas = (
        Entrega.query
        .filter(Entrega.tarea_id.in_(ids_tareas))
        .order_by(Entrega.fecha_entrega.desc(), Entrega.id.desc())
        .all()
    )
    ultimas: Dict[tuple[int, int], Entrega] = {}
    for entrega in entregas:
        ultimas.setdefault((entrega.tarea_id, entrega.aprendiz_id), entrega)
    return ultimas


def _entregas_vigentes(
    ficha_id: int, tareas: List[Tarea]
) -> Tuple[Dict[tuple[int, int], Entrega], Dict[int, Set[int]]]:
    """Última entrega por (tarea, aprendiz); en tareas grupales, la del grupo."""
    ultimas = _ultima_entrega_por_aprendiz(tareas)
    destinatarios_grupales, entregas_grupales = obtener_destinatarios_y_entregas_grupales(
        ficha_id, [tarea.id for tarea in tareas]
    )
    ids_grupales = {tarea.id for tarea in tareas if tarea.es_grupal}
    for clave in list(ultimas):
        if clave[0] in ids_grupales:
            ultimas.pop(clave)
    ultimas.update(entregas_grupales)
    return ultimas, destinatarios_grupales


def _destinatarios(tarea: Tarea, ids_activos: Set[int], destinatarios_grupales: Dict[int, Set[int]]) -> Set[int]:
    """Aprendices activos de quienes se espera entrega en la tarea."""
    if tarea.es_grupal:
        return destinatarios_grupales.get(tarea.id, set()) & ids_activos
    return ids_activos


def _nivel(valor: int, umbral_rojo: int, umbral_amarillo: int) -> str:
    if valor >= umbral_rojo:
        return 'rojo'
    if valor >= umbral_amarillo:
        return 'amarillo'
    return 'verde'


def _calcular_semaforo_detallado(
    ficha_id: int,
    aprendices: List[Aprendiz],
    config: ConfiguracionAlertas,
    ahora: datetime,
    corte_id: Optional[int],
):
    """Semáforo más los insumos que la vista reutiliza para no repetir consultas."""
    total_sesiones = contar_sesiones_registradas(ficha_id, corte_id=corte_id)
    faltas = _faltas_por_aprendiz(ficha_id, corte_id=corte_id)
    tareas_ficha = tareas_visibles(ficha_id, corte_id=corte_id, ver_todas=True).all()
    ultimas_entregas, destinatarios_grupales = _entregas_vigentes(ficha_id, tareas_ficha)

    umbral_rojo = config.umbral_rojo if config and config.umbral_rojo is not None else 6
    umbral_amarillo = config.umbral_amarillo if config and config.umbral_amarillo is not None else 3

    stats_map = {}
    for aprendiz in aprendices:
        conteo = faltas.get(aprendiz.id, {})
        faltas_no_justificadas = conteo.get('FALTA', 0)
        total_faltas = sum(conteo.values())
        faltas_justificadas = total_faltas - faltas_no_justificadas
        # Solo las faltas sin justificar restan (mismo criterio en toda la app);
        # sin sesiones no hay porcentaje (None), nunca un 100 % no medido.
        asistencia = resumen_asistencia_aprendiz(total_sesiones, faltas_no_justificadas)

        tareas_pendientes = 0
        for tarea in tareas_ficha:
            if (
                tarea.es_grupal
                and aprendiz.id not in destinatarios_grupales.get(tarea.id, set())
            ):
                continue
            entrega = ultimas_entregas.get((tarea.id, aprendiz.id))
            if entrega and entrega.estado_revision == 'rechazada':
                tareas_pendientes += 1
            elif not entrega and tarea.fecha_limite and tarea.fecha_limite < ahora:
                tareas_pendientes += 1

        nivel_asistencia = _nivel(faltas_no_justificadas, umbral_rojo, umbral_amarillo)
        nivel_entregas = _nivel(tareas_pendientes, UMBRAL_TAREAS_ROJO, UMBRAL_TAREAS_AMARILLO)
        niveles = {'asistencia': nivel_asistencia, 'entregas': nivel_entregas}
        if 'rojo' in niveles.values():
            nivel = 'rojo'
        elif 'amarillo' in niveles.values():
            nivel = 'amarillo'
        else:
            nivel = 'verde'
        # Motivos que activaron el semáforo, primero los que llegaron a rojo.
        motivos = sorted(
            (motivo for motivo, n in niveles.items() if n != 'verde'),
            key=lambda motivo: (niveles[motivo] != 'rojo', motivo),
        )

        stats_map[aprendiz.id] = {
            'faltas_no_justificadas': faltas_no_justificadas,
            'faltas_justificadas': faltas_justificadas,
            'pct_asistencia': asistencia['pct'],
            'sesiones_cumplidas': asistencia['sesiones_cumplidas'],
            'tareas_pendientes': tareas_pendientes,
            'nivel': nivel,
            'motivos': motivos,
        }
    return stats_map, total_sesiones, tareas_ficha, ultimas_entregas, destinatarios_grupales


def calcular_semaforo(ficha_id: int, aprendices: List[Aprendiz], config: ConfiguracionAlertas, ahora: Optional[datetime] = None, corte_id: Optional[int] = None):
    """Calcula nivel de riesgo (verde/amarillo/rojo), motivos, faltas y tareas pendientes."""
    stats_map, total_sesiones, *_ = _calcular_semaforo_detallado(
        ficha_id, aprendices, config, ahora or datetime.utcnow(), corte_id
    )
    return stats_map, total_sesiones


def _cumplimiento_entregas(
    tareas: List[Tarea],
    ids_activos: Set[int],
    ultimas_entregas: Dict[tuple[int, int], Entrega],
    destinatarios_grupales: Dict[int, Set[int]],
) -> Tuple[int, int, Optional[int]]:
    """(recibidas, esperadas, porcentaje) sobre pares únicos (tarea, aprendiz activo)."""
    esperadas = recibidas = 0
    for tarea in tareas:
        destinatarios = _destinatarios(tarea, ids_activos, destinatarios_grupales)
        esperadas += len(destinatarios)
        recibidas += sum(1 for aid in destinatarios if (tarea.id, aid) in ultimas_entregas)
    # Sin tareas no hay cumplimiento que medir.
    pct = round(recibidas / esperadas * 100) if esperadas else None
    return recibidas, esperadas, pct


def _consolidar_juicios(juicios, aprendices_activos: List[Aprendiz], meta_tyt_oficial: Optional[int] = None) -> Dict[str, Any]:
    """Totales, certificación, meta TyT (fuente única) y competencias críticas."""
    aprobados_total = 0
    por_aprendiz: Dict[int, List[int]] = {}
    comps_map: Dict[str, Dict[str, Any]] = {}
    for j in juicios:
        aprobado = juicio_aprobado(j.juicio)
        aprobados_total += aprobado
        conteo = por_aprendiz.setdefault(j.aprendiz_id, [0, 0])
        conteo[0] += 1
        conteo[1] += aprobado
        nombre_c = (j.competencia or '').strip()
        if nombre_c:
            comp = comps_map.setdefault(nombre_c, {
                'nombre': nombre_c,
                'tipo': j.tipo_competencia or 'tecnica',
                'total': 0,
                'aprobados': 0,
            })
            comp['total'] += 1
            comp['aprobados'] += aprobado

    certificados = 0
    for ap in aprendices_activos:
        total, aprobados = por_aprendiz.get(ap.id, (0, 0))
        if total:
            certificados += total == aprobados

    for cdata in comps_map.values():
        cdata['pct'] = round(cdata['aprobados'] / cdata['total'] * 100)
        cdata['pendientes'] = cdata['total'] - cdata['aprobados']

    total = len(juicios)
    return {
        'juicios_totales': total,
        'juicios_aprobados': aprobados_total,
        'pct_juicios': round(aprobados_total / total * 100) if total else 0,
        'aprendices_certificados': certificados,
        'aprendices_meta_tyt': meta_tyt_oficial or 0,
        'competencias_criticas': sorted(
            comps_map.values(), key=lambda c: (c['pct'], -c['pendientes'])
        )[:4],
    }


def obtener_resumen_ficha_360(ficha: Ficha, instructor_id: Optional[int] = None, ahora: Optional[datetime] = None, corte_id: Optional[int] = None) -> Dict[str, Any]:
    """Genera una visión consolidada y sin redundancias de lo que pasa en la ficha."""
    ahora = ahora or datetime.utcnow()  # UTC sin zona, como las columnas.
    hoy = fecha_local(ahora)

    # 1. Cronograma y Fases formativas
    cronograma = obtener_cronograma(ficha)
    fases_data = obtener_seguimiento_fases_dashboard(ficha, cronograma, hoy=hoy)

    # 2. Configuración de alertas
    config_alertas = (
        ConfiguracionAlertas.query.filter_by(ficha_id=ficha.id).first()
        or ConfiguracionAlertas(ficha_id=ficha.id)
    )

    # 3. Aprendices (censo y estado)
    todos_aprendices = (
        Aprendiz.query.filter_by(ficha_id=ficha.id)
        .order_by(Aprendiz.apellidos, Aprendiz.nombre)
        .all()
    )
    estados_distribucion: Dict[str, int] = {}
    for ap in todos_aprendices:
        estados_distribucion[ap.estado] = estados_distribucion.get(ap.estado, 0) + 1

    aprendices_activos = [ap for ap in todos_aprendices if ap.en_formacion]
    ids_activos = {ap.id for ap in aprendices_activos}
    total_activos = len(aprendices_activos)
    total_general = len(todos_aprendices)

    # 4. Semáforo y Aprendices en riesgo
    stats_map, total_sesiones, todas_tareas, ultimas_entregas, destinatarios_grupales = (
        _calcular_semaforo_detallado(ficha.id, aprendices_activos, config_alertas, ahora, corte_id)
    )

    aprendices_rojo = []
    aprendices_amarillo = []
    aprendices_verde = []
    for ap in aprendices_activos:
        st = stats_map.get(ap.id, {})
        item = {'aprendiz': ap, 'stats': st}
        nivel = st.get('nivel', 'verde')
        if nivel == 'rojo':
            aprendices_rojo.append(item)
        elif nivel == 'amarillo':
            aprendices_amarillo.append(item)
        else:
            aprendices_verde.append(item)

    # 5. Métricas de Asistencia Global
    posibles_asistencias = total_sesiones * total_activos
    total_faltas_injustificadas = sum(st.get('faltas_no_justificadas', 0) for st in stats_map.values())
    pct_asistencia_global = (
        round(((posibles_asistencias - total_faltas_injustificadas) / posibles_asistencias * 100), 1)
        if posibles_asistencias > 0 else None  # Sin sesiones no hay porcentaje que mostrar.
    )

    # 6. Entregas pendientes de calificación (del corte, de aprendices activos)
    entregas_pendientes_query = (
        Entrega.query
        .join(Tarea, Entrega.tarea_id == Tarea.id)
        .join(Aprendiz, Entrega.aprendiz_id == Aprendiz.id)
        .filter(
            Tarea.ficha_id == ficha.id,
            Tarea.modalidad == MODALIDAD_EVIDENCIA,
            or_(Entrega.calificada == False, Entrega.estado_revision == 'pendiente'),  # noqa: E712
            Aprendiz.estado.in_(ESTADOS_EN_FORMACION),
        )
    )
    if corte_id is not None:
        entregas_pendientes_query = entregas_pendientes_query.filter(Tarea.corte_id == corte_id)
    entregas_pendientes = (
        entregas_pendientes_query
        .options(joinedload(Entrega.tarea), joinedload(Entrega.aprendiz))
        .order_by(Entrega.fecha_entrega.asc(), Entrega.id.asc())
        .all()
    )
    dias_espera = {
        e.id: (hoy - fecha_local(e.fecha_entrega)).days
        for e in entregas_pendientes if e.fecha_entrega
    }

    total_entregas_recibidas, entregas_esperadas, pct_entregas_global = _cumplimiento_entregas(
        todas_tareas, ids_activos, ultimas_entregas, destinatarios_grupales
    )

    # Tareas que vencen en los próximos días (las más cercanas primero)
    limite_vencimientos = ahora + timedelta(days=DIAS_HORIZONTE_VENCIMIENTOS)
    tareas_proximas = sorted(
        (t for t in todas_tareas if t.fecha_limite and ahora <= t.fecha_limite <= limite_vencimientos),
        key=lambda t: (t.fecha_limite, t.id),
    )[:MAX_TAREAS_PROXIMAS]
    dias_para_vencer = {t.id: (fecha_local(t.fecha_limite) - hoy).days for t in tareas_proximas}

    # 7. Alertas tempranas activas (lista completa: las recomendaciones la filtran por tipo)
    alertas_activas = (
        Alerta.query.filter_by(ficha_id=ficha.id, estado='activa')
        .order_by(Alerta.fecha_generada.desc())
        .all()
    )

    # 8. Planes de mejoramiento (abiertos y resumen gráfico para Visión general)
    from app.services.planes_estrategia import planes_resumen_ficha

    planes_pendientes, planes_graficos = planes_resumen_ficha(ficha.id, hoy_co=hoy)

    # 9. Turno de aseo de hoy (día en Colombia)
    turno_aseo_hoy = (
        TurnoAseo.query
        .options(joinedload(TurnoAseo.aprendiz_1), joinedload(TurnoAseo.aprendiz_2))
        .filter_by(ficha_id=ficha.id, fecha=hoy)
        .first()
    )

    # 10. Juicios Evaluativos y RAPs (Consolidado ligero)
    juicios = (
        JuicioEvaluativo.query.with_entities(
            JuicioEvaluativo.aprendiz_id,
            JuicioEvaluativo.competencia,
            JuicioEvaluativo.tipo_competencia,
            JuicioEvaluativo.juicio,
        )
        .filter_by(ficha_id=ficha.id)
        .join(Aprendiz, JuicioEvaluativo.aprendiz_id == Aprendiz.id)
        .filter(Aprendiz.estado.in_(ESTADOS_EN_FORMACION), Aprendiz.activo.is_(True))
        .all()
    )
    meta_tyt_oficial = 0
    if getattr(ficha, 'es_tecnologo', True):
        from app.tyt.consulta import obtener_seguimiento as obtener_seguimiento_tyt
        tyt_resumen = obtener_seguimiento_tyt(ficha, hoy=hoy)
        meta_tyt_oficial = sum(
            1 for a in tyt_resumen.get('aprendices', ()) if a.get('cumple_aprobacion')
        )
    academico = _consolidar_juicios(juicios, aprendices_activos, meta_tyt_oficial=meta_tyt_oficial)
    competencias_criticas = academico['competencias_criticas']

    # 11. Últimas notas registradas en observador
    ultimas_notas = (
        NotaObservador.query.options(joinedload(NotaObservador.aprendiz))
        .filter_by(ficha_id=ficha.id)
        .order_by(NotaObservador.fecha.desc(), NotaObservador.id.desc())
        .limit(5)
        .all()
    )

    # 12. Consolidación del resumen
    resultado = {
        'ficha': ficha,
        'cronograma': cronograma,
        'fases_data': fases_data,
        'config_alertas': config_alertas,
        'corte_id': corte_id,

        # Aprendices
        'total_aprendices': total_activos,
        'total_aprendices_general': total_general,
        'estados_distribucion': estados_distribucion,
        'aprendices_activos': aprendices_activos,

        # Lo Urgente (Atención Inmediata)
        'aprendices_riesgo_rojo': aprendices_rojo,
        'aprendices_riesgo_amarillo': aprendices_amarillo,
        'aprendices_riesgo_verde': aprendices_verde,
        'entregas_pendientes': entregas_pendientes,
        'num_entregas_pendientes': len(entregas_pendientes),
        'dias_espera_entregas': dias_espera,
        'alertas_activas': alertas_activas,
        'planes_pendientes': planes_pendientes,
        'planes_graficos': planes_graficos,
        'turno_aseo_hoy': turno_aseo_hoy,
        'hoy': hoy,

        # KPIs Asistencia
        'sesiones_asistencia_total': total_sesiones,
        'pct_asistencia_global': pct_asistencia_global,
        'total_faltas_injustificadas': total_faltas_injustificadas,

        # KPIs Tareas
        'tareas_totales': len(todas_tareas),
        'pct_entregas_global': pct_entregas_global,
        'total_entregas_recibidas': total_entregas_recibidas,
        'entregas_esperadas': entregas_esperadas,
        'tareas_proximas_vencer': tareas_proximas,
        'dias_para_vencer': dias_para_vencer,

        # KPIs Académicos (Juicios y RAPs)
        'juicios_totales': academico['juicios_totales'],
        'juicios_aprobados': academico['juicios_aprobados'],
        'pct_juicios': academico['pct_juicios'],
        'aprendices_certificados': academico['aprendices_certificados'],
        'pct_certificados': round(academico['aprendices_certificados'] / total_activos * 100) if total_activos else 0,
        'aprendices_meta_tyt': academico['aprendices_meta_tyt'],
        'pct_meta_tyt': round(academico['aprendices_meta_tyt'] / total_activos * 100) if total_activos else 0,
        'competencias_criticas': competencias_criticas,

        # Observador reciente
        'ultimas_notas_observador': ultimas_notas,
    }

    # 13. Motor de Recomendaciones Pedagógicas y Operativas
    from app.services.recomendaciones import obtener_recomendaciones_ficha

    contexto_recoms = {
        'fases_data': fases_data,
        'cronograma': cronograma,
        'aprendices_rojo': aprendices_rojo,
        'aprendices_amarillo': aprendices_amarillo,
        'aprendices_verde': aprendices_verde,
        'entregas_pendientes': entregas_pendientes,
        'todas_tareas': todas_tareas,
        'alertas_activas': alertas_activas,
        'planes_pendientes': planes_pendientes,
        'extra': {
            'top_competencias': [
                (c['nombre'], {'total': c['total'], 'aprobados': c['aprobados']})
                for c in competencias_criticas
            ]
        },
    }
    recomendaciones = obtener_recomendaciones_ficha(
        ficha.id,
        instructor_id=instructor_id,
        ahora=ahora,
        contexto_precalculado=contexto_recoms,
    )
    resultado['recomendaciones'] = recomendaciones
    resultado['top_recomendacion'] = recomendaciones[0] if recomendaciones else None

    return resultado
