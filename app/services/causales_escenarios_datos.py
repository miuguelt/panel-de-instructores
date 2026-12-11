"""Escenarios típicos de cada causal de remisión a comité (datos puros).

Cada escenario describe la conducta en tercera persona y en términos objetivos
(Art. 50: presunción de inocencia), para que el instructor solo la seleccione y
complete fecha, lugar y testigos. ``calificacion`` sube la calificación
provisional sugerida y ``fundamentos`` agrega normas propias del escenario.
"""


def _e(clave, etiqueta, conducta, calificacion=None, fundamentos=()):
    return {'clave': clave, 'etiqueta': etiqueta, 'conducta': conducta,
            'calificacion': calificacion, 'fundamentos': tuple(fundamentos)}


ESCENARIOS = {
    # --- Deserción ---
    'desercion_consecutivas': (
        _e('sin_contacto', 'Sin contacto', 'dejó de asistir a las sesiones programadas y no respondió a los '
           'intentos de contacto por llamada, correo institucional o mensajes'),
        _e('contacto_sin_soporte', 'Avisó sin soporte', 'dejó de asistir a las sesiones programadas y, aunque '
           'manifestó razones para su ausencia, no presentó soporte válido dentro del plazo reglamentario'),
    ),
    'desercion_acumuladas': (
        _e('intermitente', 'Inasistencia intermitente', 'acumuló inasistencias no continuas sin presentar '
           'justificación válida dentro del plazo reglamentario'),
        _e('excusas_rechazadas', 'Excusas no válidas', 'presentó excusas que no cumplen los requisitos del '
           'reglamento para justificar sus inasistencias'),
    ),
    'retiro_no_formalizado': (
        _e('retiro_solicitado', 'Retiro solicitado sin trámite', 'solicitó su retiro voluntario y dejó de '
           'asistir sin que el trámite de la novedad se completara conforme al procedimiento'),
        _e('retiro_verbal', 'Anunció su retiro', 'manifestó verbalmente o por mensaje que no continuaría en el '
           'programa y dejó de asistir, sin radicar la novedad de retiro voluntario'),
    ),
    'productiva_abandonada': (
        _e('abandono_empresa', 'Abandonó la empresa', 'abandonó la empresa o la alternativa de etapa productiva '
           'sin informar al centro de formación ni gestionar una nueva alternativa'),
        _e('sin_bitacoras', 'Sin bitácoras ni contacto', 'no reportó bitácoras ni atendió los contactos del '
           'instructor de seguimiento durante la etapa productiva'),
    ),
    # --- Académicas ---
    'incumplimiento_evidencias': (
        _e('sin_entrega', 'No entregó', 'no entregó las evidencias de aprendizaje programadas en las fechas '
           'establecidas en el cronograma'),
        _e('entregas_tardias', 'Entregas tardías', 'entregó de forma reiterada sus evidencias por fuera del '
           'plazo sin justificación'),
        _e('rechazadas', 'Evidencias rechazadas', 'presentó evidencias que fueron devueltas por no cumplir los '
           'criterios de evaluación y no las corrigió en el tiempo concertado'),
    ),
    'incumplimiento_compromisos': (
        _e('acta_compromiso', 'Acta de compromiso', 'incumplió los compromisos académicos que firmó en acta '
           'con el instructor'),
        _e('actividad_complementaria', 'Actividad complementaria', 'no realizó la actividad complementaria o '
           'de refuerzo acordada para alcanzar los resultados de aprendizaje'),
    ),
    # --- Disciplinarias por prohibiciones ---
    'fraude_academico': (
        _e('plagio', 'Plagio de evidencia', 'presentó como propio un trabajo o evidencia elaborado por otra '
           'persona o copiado de otra fuente sin citarla'),
        _e('copia_evaluacion', 'Copia en evaluación', 'utilizó información o ayuda no autorizada durante una '
           'actividad evaluativa'),
        _e('suplantacion', 'Suplantación', 'suplantó o permitió que otra persona suplantara su identidad en una '
           'actividad o trámite del proceso formativo', 'gravisima'),
        _e('excusa_falsa', 'Excusa o soporte falso', 'presentó una excusa o soporte cuya información no '
           'corresponde a la realidad', fundamentos=('deber_documentacion',)),
        _e('firma_ajena', 'Firma ajena en asistencia', 'firmó o registró la asistencia de otro aprendiz, o '
           'permitió que firmaran la suya', fundamentos=('deber_documentacion',)),
    ),
    'uso_indebido_tic': (
        _e('contenido_no_autorizado', 'Contenido no autorizado', 'usó los equipos o la red del SENA para '
           'acceder a contenido no relacionado con la formación o de circulación restringida'),
        _e('cuenta_ajena', 'Cuenta ajena o compartida', 'usó o compartió credenciales de acceso a las '
           'plataformas institucionales', fundamentos=('deber_plataformas',)),
        _e('alteracion_equipos', 'Alteró equipos o software', 'modificó la configuración, instaló programas no '
           'autorizados o alteró el funcionamiento de los equipos'),
        _e('publicaciones', 'Publicaciones que afectan a otros', 'publicó o difundió por medios digitales '
           'mensajes o imágenes que afectan el buen nombre de integrantes de la comunidad educativa'),
    ),
    'convivencia': (
        _e('agresion_verbal', 'Agresión verbal', 'se dirigió con insultos o expresiones ofensivas a un '
           'integrante de la comunidad educativa'),
        _e('agresion_fisica', 'Agresión física', 'agredió físicamente a un integrante de la comunidad educativa',
           'gravisima'),
        _e('amenaza', 'Amenaza o intimidación', 'amenazó o intimidó a un integrante de la comunidad educativa'),
        _e('acoso', 'Acoso u hostigamiento', 'hostigó o acosó de manera reiterada a un integrante de la '
           'comunidad educativa'),
        _e('discriminacion', 'Discriminación', 'tuvo un trato discriminatorio hacia un integrante de la '
           'comunidad educativa', fundamentos=('prohibicion_discriminacion',)),
        _e('redes', 'Agresión por chats o redes', 'envió o publicó por chats o redes sociales mensajes '
           'ofensivos o intimidantes dirigidos a integrantes de la comunidad educativa'),
    ),
    'danio_bienes': (
        _e('danio_equipo', 'Daño de equipo', 'dañó un equipo, herramienta o elemento del ambiente de formación'),
        _e('perdida', 'Pérdida o sustracción', 'no devolvió o sustrajo herramientas, materiales o elementos '
           'del centro', 'gravisima'),
        _e('rayado', 'Rayado o publicación no autorizada', 'rayó muebles o instalaciones, o fijó avisos en '
           'sitios no autorizados', fundamentos=('prohibicion_rayar_publicar',)),
        _e('uso_inadecuado', 'Uso inadecuado del ambiente', 'hizo un uso inadecuado del ambiente de formación '
           'o de sus elementos, en contra de las indicaciones del instructor'),
    ),
    'sustancias_armas': (
        _e('consumo', 'Consumo en la formación', 'consumió bebidas alcohólicas o sustancias psicoactivas en las '
           'instalaciones o durante actividades de formación'),
        _e('bajo_efectos', 'Ingreso bajo efectos', 'ingresó a la formación con signos de estar bajo el efecto de '
           'bebidas alcohólicas o sustancias psicoactivas'),
        _e('porte_arma', 'Porte de arma u objeto peligroso', 'portó un arma u objeto cortopunzante o peligroso '
           'dentro de las instalaciones'),
    ),
    # --- Disciplinarias por incumplimiento de deberes ---
    'conducta_reiterada': (
        _e('interrupciones', 'Interrupciones reiteradas', 'interrumpió de manera reiterada el desarrollo de las '
           'sesiones pese a los llamados del instructor'),
        _e('celular', 'Uso del celular en la sesión', 'usó de forma reiterada el celular para fines ajenos a la '
           'formación durante las sesiones'),
        _e('irrespeto', 'Trato irrespetuoso', 'mantuvo un trato irrespetuoso con instructores o compañeros '
           'durante las actividades de formación'),
    ),
    'impuntualidad_reiterada': (
        _e('llegadas_tarde', 'Llegadas tarde', 'llegó tarde de manera reiterada al inicio de las sesiones'),
        _e('regreso_tardio', 'Regreso tardío de descansos', 'regresó tarde de los descansos de forma reiterada'),
    ),
    'abandono_sesion': (
        _e('sin_permiso', 'Se retiró sin permiso', 'se retiró de la sesión antes de terminar sin autorización '
           'del instructor'),
        _e('evasion', 'Salió por sitio no autorizado', 'salió de las instalaciones por un sitio diferente a la '
           'portería', 'grave', ('prohibicion_evasion',)),
    ),
    'incumplimiento_aseo': (
        _e('turnos', 'Turnos sin cumplir', 'no cumplió los turnos de aseo y cuidado del ambiente que le '
           'fueron asignados'),
        _e('desorden', 'Deja el ambiente en desorden', 'dejó de forma reiterada el puesto de trabajo y el '
           'ambiente en desorden al terminar las sesiones'),
    ),
    'seguridad_ambiente': (
        _e('sin_epp', 'Sin elementos de protección', 'realizó actividades prácticas sin los elementos de '
           'protección personal exigidos'),
        _e('normas_sst', 'Incumplió normas de seguridad', 'incumplió las normas de seguridad del ambiente y '
           'puso en riesgo su integridad o la de otras personas', 'grave'),
        _e('bioseguridad', 'Incumplió bioseguridad', 'incumplió los protocolos de bioseguridad para el ingreso '
           'o la permanencia en el ambiente'),
    ),
    'desacato_medidas': (
        _e('no_descargos', 'No presentó descargos', 'no se presentó a rendir descargos ni a la socialización '
           'del llamado de atención'),
        _e('no_firma_plan', 'No concertó el plan', 'no asistió a concertar ni firmar el plan de mejoramiento'),
        _e('no_citacion', 'No atendió citaciones', 'no atendió las citaciones de coordinación o del equipo '
           'ejecutor'),
    ),
}
