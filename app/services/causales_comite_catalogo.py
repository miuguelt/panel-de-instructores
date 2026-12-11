"""Catálogo de causales de remisión a comité y umbrales del Acuerdo 009 de 2024.

Datos puros que usa el motor de ``causales_comite``: cada causal declara su
tipo de falta, calificación provisional, si exige agotar medidas formativas
(Art. 46) y las claves de fundamento de ``normativa_sena``.
"""

ORDEN_CALIFICACION = ('leve', 'grave', 'gravisima')

UMBRALES_POR_DEFECTO = {
    'consecutivas': 3,
    'acumuladas': 5,
    'tareas': 3,
    'notas': 3,
    'tardanzas': 3,
}

# Medidas formativas que deben agotarse según el tipo de falta (Art. 46).
MEDIDAS_REQUERIDAS = {
    'academica': {'llamados': 2, 'tipo_llamado': 'academico'},
    'disciplinaria': {'llamados': 2, 'tipo_llamado': 'disciplinario'},
}

CATALOGO_CAUSALES = {
    # --- Detectadas automáticamente en la plataforma ---
    'desercion_consecutivas': {
        'titulo': 'Inasistencia injustificada continua (posible deserción)',
        'tipo_falta': 'desercion',
        'calificacion': 'grave',
        'requiere_medidas': False,
        'fundamentos': ('consecutivas_injustificadas', 'deber_justificar',
                        'procedimiento_desercion_inasistencia'),
        'automatica': True,
    },
    'desercion_acumuladas': {
        'titulo': 'Inasistencias injustificadas acumuladas (posible deserción)',
        'tipo_falta': 'desercion',
        'calificacion': 'grave',
        'requiere_medidas': False,
        'fundamentos': ('acumuladas_proceso', 'deber_justificar',
                        'procedimiento_desercion_inasistencia'),
        'automatica': True,
    },
    'incumplimiento_evidencias': {
        'titulo': 'Incumplimiento reiterado de actividades y evidencias de aprendizaje',
        'tipo_falta': 'academica',
        'calificacion': 'leve',
        'requiere_medidas': True,
        'fundamentos': ('deber_evidencias', 'tareas_incumplidas'),
        'automatica': True,
    },
    'plan_incumplido': {
        'titulo': 'Plan de mejoramiento vencido sin cumplir',
        'tipo_falta': 'academica',
        'calificacion': 'grave',
        'requiere_medidas': True,
        'fundamentos': ('plan_academico', 'tareas_incumplidas', 'equipo_ejecutor_remite'),
        'automatica': True,
    },
    'raps_no_aprobados': {
        'titulo': 'Resultados de aprendizaje sin aprobar al cierre de la etapa lectiva',
        'tipo_falta': 'academica',
        'calificacion': 'leve',
        'requiere_medidas': True,
        'fundamentos': ('deber_evidencias', 'tareas_incumplidas'),
        'automatica': True,
    },
    'conducta_reiterada': {
        'titulo': 'Conductas contrarias a los deberes registradas en el observador',
        'tipo_falta': 'disciplinaria',
        'calificacion': 'leve',
        'requiere_medidas': True,
        'fundamentos': ('notas_observador', 'definicion_faltas', 'llamado_disciplinario'),
        'automatica': True,
    },
    'impuntualidad_reiterada': {
        'titulo': 'Impuntualidad reiterada en las actividades de formación',
        'tipo_falta': 'disciplinaria',
        'calificacion': 'leve',
        'requiere_medidas': True,
        'fundamentos': ('deber_puntualidad', 'llamado_disciplinario'),
        'automatica': True,
    },
    'productiva_no_culminada': {
        'titulo': 'Etapa productiva no culminada al cierre de la ficha (posible deserción)',
        'tipo_falta': 'desercion',
        'calificacion': 'grave',
        'requiere_medidas': False,
        'fundamentos': ('productiva_vencida', 'procedimiento_desercion_productiva', 'deber_productiva'),
        'automatica': True,
    },
    'productiva_sin_seguimiento': {
        'titulo': 'Falta de comunicación y seguimiento en la etapa productiva',
        'tipo_falta': 'desercion',
        'calificacion': 'grave',
        'requiere_medidas': False,
        'fundamentos': ('deber_productiva', 'procedimiento_desercion_productiva'),
        'automatica': True,
    },
    'reintegro_no_gestionado': {
        'titulo': 'Reintegro no gestionado al terminar el aplazamiento (posible deserción)',
        'tipo_falta': 'desercion',
        'calificacion': 'grave',
        'requiere_medidas': False,
        'fundamentos': ('aplazamiento_vencido',),
        'automatica': True,
    },
    'incumplimiento_aseo': {
        'titulo': 'Incumplimiento reiterado de los turnos de aseo y cuidado del ambiente',
        'tipo_falta': 'disciplinaria',
        'calificacion': 'leve',
        'requiere_medidas': True,
        'fundamentos': ('deber_bienes', 'llamado_disciplinario'),
        'automatica': True,
    },
    'retiro_no_formalizado': {
        'titulo': 'Abandono de la formación con retiro voluntario sin formalizar (posible deserción)',
        'tipo_falta': 'desercion',
        'calificacion': 'grave',
        'requiere_medidas': False,
        'fundamentos': ('deber_novedades', 'procedimiento_desercion_inasistencia'),
        'automatica': True,
    },
    # --- Registradas por el instructor (no detectables en la plataforma) ---
    'fraude_academico': {
        'titulo': 'Fraude académico: plagio, suplantación o información falsa',
        'tipo_falta': 'disciplinaria',
        'calificacion': 'grave',
        'requiere_medidas': False,
        'fundamentos': ('prohibicion_fraude', 'deber_autoria', 'calificacion_faltas'),
        'automatica': False,
    },
    'uso_indebido_tic': {
        'titulo': 'Uso indebido de internet, plataformas o tecnologías del SENA',
        'tipo_falta': 'disciplinaria',
        'calificacion': 'grave',
        'requiere_medidas': False,
        'fundamentos': ('prohibicion_tic', 'calificacion_faltas'),
        'automatica': False,
    },
    'convivencia': {
        'titulo': 'Agresión, hostigamiento, acoso o discriminación',
        'tipo_falta': 'disciplinaria',
        'calificacion': 'grave',
        'requiere_medidas': False,
        'fundamentos': ('prohibicion_convivencia', 'calificacion_faltas'),
        'automatica': False,
    },
    'danio_bienes': {
        'titulo': 'Daño o uso indebido de ambientes, equipos o bienes',
        'tipo_falta': 'disciplinaria',
        'calificacion': 'grave',
        'requiere_medidas': False,
        'fundamentos': ('prohibicion_danos', 'deber_bienes', 'calificacion_faltas'),
        'automatica': False,
    },
    'sustancias_armas': {
        'titulo': 'Consumo de sustancias o porte de armas en la formación',
        'tipo_falta': 'disciplinaria',
        'calificacion': 'gravisima',
        'requiere_medidas': False,
        'fundamentos': ('prohibicion_sustancias_armas', 'calificacion_faltas'),
        'automatica': False,
    },
    'incumplimiento_compromisos': {
        'titulo': 'Incumplimiento de compromisos académicos acordados',
        'tipo_falta': 'academica',
        'calificacion': 'leve',
        'requiere_medidas': True,
        'fundamentos': ('deber_evidencias', 'equipo_ejecutor_remite'),
        'automatica': False,
    },
    'seguridad_ambiente': {
        'titulo': 'Incumplimiento de normas de seguridad, protección personal o bioseguridad',
        'tipo_falta': 'disciplinaria',
        'calificacion': 'leve',
        'requiere_medidas': True,
        'fundamentos': ('deber_seguridad', 'calificacion_faltas'),
        'automatica': False,
    },
    'abandono_sesion': {
        'titulo': 'Abandono de la sesión o de las instalaciones sin autorización',
        'tipo_falta': 'disciplinaria',
        'calificacion': 'leve',
        'requiere_medidas': True,
        'fundamentos': ('deber_puntualidad', 'prohibicion_evasion', 'calificacion_faltas'),
        'automatica': False,
    },
    'productiva_abandonada': {
        'titulo': 'Abandono de la alternativa de etapa productiva (posible deserción)',
        'tipo_falta': 'desercion',
        'calificacion': 'grave',
        'requiere_medidas': False,
        'fundamentos': ('deber_productiva', 'procedimiento_desercion_productiva'),
        'automatica': False,
    },
    'desacato_medidas': {
        'titulo': 'Desatención de las medidas formativas y citaciones del proceso',
        'tipo_falta': 'disciplinaria',
        'calificacion': 'leve',
        'requiere_medidas': True,
        'fundamentos': ('definicion_faltas', 'llamado_disciplinario', 'calificacion_faltas'),
        'automatica': False,
    },
    'otra_causal': {
        'titulo': 'Otra situación que incumple deberes o prohibiciones del reglamento',
        'tipo_falta': 'disciplinaria',
        'calificacion': 'leve',
        'requiere_medidas': True,
        'fundamentos': ('definicion_faltas', 'calificacion_faltas'),
        'automatica': False,
    },
}
