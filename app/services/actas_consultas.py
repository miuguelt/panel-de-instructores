"""Consultas base y utilidades compartidas para prellenado de actas por ficha."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from app.models.acta import ActaFicha
from app.models.archivo_ficha import (
    ArchivoFichaVersion,
    TIPO_PLANEACION,
    TIPO_PROGRAMA,
)
from app.models.ficha_instructor import FichaInstructor
from app.services.actas_redaccion import concordar, pluralizar
from app.services.emparejamiento_juicios import es_aprobado


def fecha_es(valor: date | datetime | None) -> str:
    """Formatea una fecha o datetime al formato colombiano DD/MM/AAAA."""
    if isinstance(valor, datetime):
        valor = valor.date()
    return valor.strftime('%d/%m/%Y') if isinstance(valor, date) else 'Por definir'


def siguiente_numero_acta(ficha_id: int) -> str:
    """Calcula el siguiente consecutivo numérico (01, 02, 03...) de la ficha."""
    existentes = (
        ActaFicha.query
        .with_entities(ActaFicha.numero_acta)
        .filter_by(ficha_id=ficha_id)
        .all()
    )
    maximo = 0
    for (texto,) in existentes:
        digitos = ''.join(ch for ch in str(texto or '') if ch.isdigit())
        if digitos:
            maximo = max(maximo, int(digitos))
    return f'{maximo + 1:02d}'


def instructores_de_ficha(ficha) -> list[dict[str, str]]:
    """Recopila el instructor responsable, colaboradores vinculados y programados en la ficha."""
    from app.models.programacion import AsignacionProgramacion

    lista = []
    vistos = set()
    if ficha.instructor:
        vistos.add(ficha.instructor.id)
        lista.append({
            'nombre': ficha.instructor.nombre,
            'rol': 'Instructor responsable',
            'correo': ficha.instructor.correo or '',
        })
    vinculos = (
        FichaInstructor.query
        .filter_by(ficha_id=ficha.id)
        .all()
    )
    for vinculo in vinculos:
        inst = vinculo.instructor
        if inst and inst.id not in vistos:
            vistos.add(inst.id)
            lista.append({
                'nombre': inst.nombre,
                'rol': 'Instructor colaborador',
                'correo': inst.correo or '',
            })
    asignaciones = (
        AsignacionProgramacion.query
        .filter_by(ficha_id=ficha.id)
        .all()
    )
    for asig in asignaciones:
        inst = asig.instructor
        if inst and inst.id not in vistos:
            vistos.add(inst.id)
            lista.append({
                'nombre': inst.nombre,
                'rol': 'Instructor programado',
                'correo': inst.correo or '',
            })
    return lista


def resumen_ambientes_ficha(ficha) -> str:
    """Resume los ambientes reales y novedades abiertas asociados a la ficha."""
    from app.models.ambiente import NovedadAmbiente
    from app.models.programacion import AsignacionProgramacion

    ambientes: dict[int, object] = {}
    if getattr(ficha, 'ambiente', None) is not None:
        ambientes[ficha.ambiente.id] = ficha.ambiente
    for asig in AsignacionProgramacion.query.filter_by(ficha_id=ficha.id).all():
        amb = asig.ambiente_efectivo
        if amb is not None and amb.id not in ambientes:
            ambientes[amb.id] = amb
    if not ambientes:
        return (
            'Ambiente de formación pendiente por vincular en el módulo de Ambientes '
            'para detallar capacidad y equipamiento.'
        )
    etiquetas = [amb.etiqueta_completa for amb in ambientes.values()]
    caps = [f'{amb.etiqueta_completa} (cap. {amb.capacidad})' for amb in ambientes.values() if amb.capacidad]
    detalle_amb = ', '.join(caps or etiquetas)
    novedades = (
        NovedadAmbiente.query.filter(
            NovedadAmbiente.ambiente_id.in_(list(ambientes.keys())),
            NovedadAmbiente.estado.in_(('abierta', 'en_gestion')),
        ).count()
    )
    sufijo_nov = f' ({pluralizar(novedades, "novedad abierta", "novedades abiertas")} en seguimiento)' if novedades else ' (sin novedades abiertas)'
    return f'Ambientes reales asignados: {detalle_amb}{sufijo_nov}.'


def resumen_comite_ficha(ficha_id: int) -> dict[str, object]:
    """Consolida las remisiones formales al Comité de Evaluación y Seguimiento de la ficha."""
    from app.models.comite import ESTADOS_ACTIVOS, RemisionComite

    remisiones = RemisionComite.query.filter_by(ficha_id=ficha_id).all()
    total = len(remisiones)
    activas = sum(1 for r in remisiones if r.estado in ESTADOS_ACTIVOS)
    cerradas = total - activas
    if total == 0:
        texto = 'Sin remisiones formales al Comité de Evaluación y Seguimiento registradas.'
    else:
        texto = (
            f'{pluralizar(total, "remisión formal", "remisiones formales")} al comité '
            f'({activas} en curso y {cerradas} cerrada(s)).'
        )
    return {'total': total, 'activas': activas, 'cerradas': cerradas, 'resumen_texto': texto}


def competencias_y_fases_planeacion(ficha_id: int) -> tuple[list[dict], list[dict], dict]:
    """Extrae fases y competencias desde la planeación o programa de formación."""
    version_plan = ArchivoFichaVersion.obtener_version_activa(ficha_id, TIPO_PLANEACION)
    version_prog = ArchivoFichaVersion.obtener_version_activa(ficha_id, TIPO_PROGRAMA)
    fases = []
    competencias = []
    resumen_horas = {'horas_total': 0, 'horas_directas': 0, 'horas_independientes': 0}

    if version_plan and isinstance(version_plan.contenido_extraido_json, dict):
        data = version_plan.contenido_extraido_json
        resumen_horas = data.get('resumen') or resumen_horas
        fases_vistas = {}
        comp_horas = {}
        for item in (data.get('unidades') or data.get('items') or []):
            fase = (item.get('fase') or '').strip()
            actividad = (item.get('actividad_proyecto') or '').strip()
            if fase and fase not in fases_vistas:
                fases_vistas[fase] = {'fase': fase, 'actividad': actividad}
            comp = (item.get('competencia') or '').strip()
            if comp:
                comp_horas[comp] = comp_horas.get(comp, 0.0) + float(item.get('horas_total') or 0)
        fases = list(fases_vistas.values())
        competencias = [
            {'nombre': nombre, 'horas': round(horas, 1)}
            for nombre, horas in comp_horas.items()
        ]
    elif version_prog and isinstance(version_prog.contenido_extraido_json, dict):
        data = version_prog.contenido_extraido_json
        for comp in data.get('competencias', []):
            nombre = (comp.get('nombre') or '').strip()
            if nombre:
                competencias.append({
                    'nombre': nombre,
                    'horas': round(float(comp.get('horas') or 0), 1),
                })

    return fases, competencias, resumen_horas


def asistentes_base(instructores: list[dict[str, str]]) -> list[dict[str, str]]:
    """Construye la lista inicial de asistentes a partir del equipo ejecutor."""
    asistentes = []
    for inst in instructores:
        asistentes.append({
            'nombre': inst['nombre'],
            'dependencia': f'SENA / {inst["rol"]}',
            'aprueba': 'SI',
            'observacion': 'N/A',
            'firma_texto': '',
            'firma_imagen_ruta': '',
        })
    return asistentes or [{
        'nombre': '',
        'dependencia': 'INSTRUCTOR',
        'aprueba': 'SI',
        'observacion': '',
        'firma_texto': '',
        'firma_imagen_ruta': '',
    }]


def _formatear_duracion_dias(dias: int) -> str:
    """Convierte una cantidad de días en texto legible (meses y días)."""
    if dias <= 0:
        return 'Por definir'
    meses, resto = divmod(dias, 30)
    if meses == 0:
        return f'{resto} día{"s" if resto != 1 else ""}'
    etiq_m = f'{meses} mes{"es" if meses != 1 else ""}'
    return f'{etiq_m}, {resto} día{"s" if resto != 1 else ""}'


def _fases_desde_planeacion(version_plan) -> list[tuple[str, float]]:
    if not version_plan or not isinstance(version_plan.contenido_extraido_json, dict):
        return []
    data = version_plan.contenido_extraido_json
    horas_por_fase: dict[str, float] = {}
    for item in (data.get('unidades') or data.get('items') or []):
        fase = (item.get('fase') or '').strip()
        if not fase:
            continue
        horas_por_fase[fase] = horas_por_fase.get(fase, 0.0) + max(0.0, float(item.get('horas_total') or 0))
    return list(horas_por_fase.items())


def construir_tabla_fases(ficha, periodo: dict, version_plan=None) -> list[dict[str, str]]:
    """Genera las filas estructuradas de las fases del proyecto formativo."""
    fases_plan = _fases_desde_planeacion(version_plan)
    nombres_lectiva = [nombre for nombre, _ in fases_plan if 'inducc' not in nombre.lower()]
    if not nombres_lectiva:
        nombres_lectiva = ['Análisis', 'Planeación', 'Ejecución', 'Evaluación']

    pesos = {nombre: max(horas, 1.0) for nombre, horas in fases_plan if 'inducc' not in nombre.lower()}
    if not pesos:
        pesos = {nombre: 1.0 for nombre in nombres_lectiva}

    inicio_lectiva = periodo.get('inicio_lectiva') if isinstance(periodo, dict) else None
    fin_lectiva = periodo.get('fin_lectiva') if isinstance(periodo, dict) else None
    inicio_prod = periodo.get('inicio_productiva') if isinstance(periodo, dict) else None
    fin_prod = periodo.get('fin_productiva') if isinstance(periodo, dict) else None
    meses_prod = int(getattr(ficha, 'duracion_productiva_meses', None) or 6)

    filas: list[dict[str, str]] = []
    cursor: date | None = None
    if isinstance(inicio_lectiva, date) and isinstance(fin_lectiva, date) and fin_lectiva >= inicio_lectiva:
        fin_induccion = min(fin_lectiva, inicio_lectiva + timedelta(days=4))
        filas.append({
            'fase': 'Inducción',
            'fecha_inicio': fecha_es(inicio_lectiva),
            'fecha_fin': fecha_es(fin_induccion),
            'duracion': '48 horas',
        })
        cursor = fin_induccion + timedelta(days=1)
        dias_restantes = max(0, (fin_lectiva - cursor).days + 1)
        total_peso = sum(pesos.get(n, 1.0) for n in nombres_lectiva) or 1.0
        for idx, nombre in enumerate(nombres_lectiva):
            if cursor > fin_lectiva or dias_restantes <= 0:
                filas.append({
                    'fase': nombre.capitalize() if nombre.isupper() else nombre,
                    'fecha_inicio': 'Por definir',
                    'fecha_fin': 'Por definir',
                    'duracion': 'Por definir',
                })
                continue
            if idx == len(nombres_lectiva) - 1:
                fin_fase = fin_lectiva
            else:
                dias_fase = max(1, round(dias_restantes * (pesos.get(nombre, 1.0) / total_peso)))
                fin_fase = min(fin_lectiva, cursor + timedelta(days=dias_fase - 1))
            dur_dias = (fin_fase - cursor).days + 1
            filas.append({
                'fase': nombre.capitalize() if nombre.isupper() else nombre,
                'fecha_inicio': fecha_es(cursor),
                'fecha_fin': fecha_es(fin_fase),
                'duracion': _formatear_duracion_dias(dur_dias),
            })
            cursor = fin_fase + timedelta(days=1)
    else:
        filas.append({
            'fase': 'Inducción',
            'fecha_inicio': 'Por definir',
            'fecha_fin': 'Por definir',
            'duracion': '48 horas',
        })
        for nombre in nombres_lectiva:
            filas.append({
                'fase': nombre.capitalize() if nombre.isupper() else nombre,
                'fecha_inicio': 'Por definir',
                'fecha_fin': 'Por definir',
                'duracion': 'Por definir',
            })

    filas.append({
        'fase': 'Etapa práctica',
        'fecha_inicio': fecha_es(inicio_prod),
        'fecha_fin': fecha_es(fin_prod),
        'duracion': f'{meses_prod} mes{"es" if meses_prod != 1 else ""}, 0 días',
    })
    return filas


def construir_tabla_competencias(
    juicios,
    aprendices,
    version_plan=None,
    version_prog=None,
) -> list[dict[str, str | int]]:
    """Construye la tabla completa de competencias con evaluados, por evaluar y detalle de RAPs."""
    activos = [a for a in aprendices if getattr(a, 'en_formacion', False)] or list(aprendices)
    activos_ids = {a.id for a in activos}
    total_activos = len(activos_ids)

    por_comp: dict[str, dict] = {}
    for j in juicios:
        if activos_ids and j.aprendiz_id not in activos_ids:
            continue
        nombre = (j.competencia or 'Sin nombre').strip()
        bucket = por_comp.setdefault(nombre, {
            'aprobados_ids': set(),
            'raps_aprobados': set(),
            'raps_pendientes': set(),
        })
        rap = (j.resultado_aprendizaje or '').strip()
        if es_aprobado(j.juicio):
            bucket['aprobados_ids'].add(j.aprendiz_id)
            if rap:
                bucket['raps_aprobados'].add(rap)
        else:
            if rap:
                bucket['raps_pendientes'].add(rap)

    # Completar con competencias de planeación o programa que aún no tengan juicios
    nombres_extra: list[str] = []
    if version_plan and isinstance(version_plan.contenido_extraido_json, dict):
        for item in (version_plan.contenido_extraido_json.get('unidades') or version_plan.contenido_extraido_json.get('items') or []):
            comp_n = (item.get('competencia') or '').strip()
            if comp_n and comp_n not in por_comp and comp_n not in nombres_extra:
                nombres_extra.append(comp_n)
    elif version_prog and isinstance(version_prog.contenido_extraido_json, dict):
        for comp in version_prog.contenido_extraido_json.get('competencias', []):
            comp_n = (comp.get('nombre') or '').strip()
            if comp_n and comp_n not in por_comp and comp_n not in nombres_extra:
                nombres_extra.append(comp_n)

    filas: list[dict[str, str | int]] = []
    for idx, (nombre, info) in enumerate(por_comp.items(), 1):
        evaluados = len(info['aprobados_ids'])
        por_evaluar = max(0, total_activos - evaluados)
        raps_ok = sorted(info['raps_aprobados'])
        raps_pend = sorted(info['raps_pendientes'] - info['raps_aprobados'])

        if evaluados == 0 and raps_pend:
            etiq_pend = concordar(len(raps_pend), 'Resultado pendiente', 'Resultados pendientes')
            obs = f'Sin evaluación registrada. {etiq_pend}: {"; ".join(raps_pend)}.'
        elif evaluados == 0:
            obs = 'No se ha visto esta competencia.'
        elif raps_ok and not raps_pend:
            verbo = concordar(len(raps_ok), 'evalúa y califica', 'evalúan y califican')
            cant_raps = pluralizar(len(raps_ok), 'resultado de aprendizaje', 'resultados de aprendizaje')
            obs = f'Se {verbo} {cant_raps}: {"; ".join(raps_ok)}.'
        elif raps_ok and raps_pend:
            etiq_eval = concordar(len(raps_ok), 'Evaluado', 'Evaluados')
            obs = (
                f'{etiq_eval}: {"; ".join(raps_ok)}. '
                f'Por calificar: {"; ".join(raps_pend)}.'
            )
        else:
            obs = 'Competencia en seguimiento académico.'

        filas.append({
            'numero': idx,
            'competencia': nombre,
            'evaluados': evaluados,
            'por_evaluar': por_evaluar,
            'observaciones': obs,
        })

    inicio_extra = len(filas) + 1
    for offset, nombre in enumerate(nombres_extra):
        filas.append({
            'numero': inicio_extra + offset,
            'competencia': nombre,
            'evaluados': 0,
            'por_evaluar': total_activos,
            'observaciones': 'Pendiente por iniciar o sin juicios registrados en el reporte.',
        })

    return filas
