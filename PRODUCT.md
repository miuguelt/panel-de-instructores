# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

- **Usuario principal — Instructor SENA:** docente técnico del SENA (Centro de Gestión Agroempresarial del Oriente — CGAO, Subsede Vélez, Regional Santander, programa ADSO y afines) que alterna entre escritorio en coordinación o sala de sistemas (planeación, carga de reportes Excel de SOFIA Plus, revisión de juicios y actas) y celular o tableta en el ambiente de formación (llamado a lista, revisión de alertas tempranas y registro rápido de novedades).
- **Segundo perfil clave — Aprendiz SENA:** estudiante en formación que consulta su asistencia real, el avance de sus Resultados de Aprendizaje (RAPs), evidencias pendientes, turnos de aseo del ambiente, fila de atención, logros y notificaciones desde su teléfono o computador.
- **Perfil administrativo — Coordinación / Administrador:** personal que administra usuarios, programas, programación mensual de instructores, parámetros institucionales y fichas por certificar.

## Product Purpose

Centralizar la gestión pedagógica, operativa y de seguimiento académico del instructor SENA en una sola herramienta web local, eliminando la fragmentación entre hojas de cálculo dispersas, controles manuales de asistencia, formatos administrativos y consultas aisladas en SOFIA Plus. El éxito se mide cuando el instructor entra, identifica de inmediato qué requiere su acción hoy (inasistencias, evidencias por calificar, alertas de deserción o retrasos frente al cronograma) y resuelve su jornada sin fricción cognitiva, mientras el aprendiz entiende con claridad su estado real y su siguiente paso.

## Positioning

A diferencia de los LMS genéricos o las planillas aisladas, **SENA Control** traduce la normativa y el flujo real de la formación por proyectos del SENA (planeación pedagógica GPFI-F-134, ingesta directa de reportes de juicios de SOFIA Plus, seguimiento por fases y trimestres, comité y actas institucionales, y regla única de asistencia del Acuerdo 009) en un tablero operativo coherente, operable 100 % sin conexión externa a internet y con una única fuente de verdad por cada dato académico.

## Operating Context

- **Entorno de ejecución:** aplicación web servida localmente en Windows nativo (`127.0.0.1:8158`) con respaldo de PostgreSQL 18 (`127.0.0.1:5434`) y Memurai/Redis (`127.0.0.1:6380`), o en servidor institucional; **cero dependencias de CDNs externos** en tiempo de ejecución.
- **Rituales diarios:** apertura de jornada revisando «Hoy en tus fichas», llamado a lista por sesión, calificación y seguimiento de evidencias/tareas, revisión de alertas tempranas y semáforo de riesgo, carga periódica de reportes `.xls`/`.xlsx` de juicios evaluativos de SOFIA Plus y programación mensual de instructores.
- **Dispositivos y condiciones:** pantallas de escritorio (1440 px–2560 px) en ambientes académicos y teléfonos móviles (320 px–390 px) durante clase, con soporte obligatorio de lectura clara, navegación por teclado y funcionamiento sin conexión externa.

## Capabilities and Constraints

- **Capacidades confirmadas:** gestión de fichas (Mis fichas, Fichas por certificar, Programación mensual, Administración), centro de mando por ficha (`app/navegacion.py`: Visión general, Asistencia, Tareas, Aprendices, Juicios, Planeación, Seguimiento, Alertas y Más módulos de Participación e Informes/recursos), panel dedicado del aprendiz, ingesta y procesamiento asíncrono de Excel de SOFIA Plus y GPFI-F-134, generación de formatos/actas y preparación Saber TyT.
- **Contratos funcionales y de datos intocables:**
  - Cada dato vive en un único lugar autoritativo (los demás sitios enlazan a él).
  - Cifras veraces: cuando no existen sesiones, tareas o juicios, se muestra «Sin datos» (nunca 0 % ni 100 % inventado).
  - Criterio único de asistencia: solo descuentan las faltas sin justificar; excusas, faltas justificadas y tardanzas se informan aparte.
  - Umbrales únicos en `app/services/visualizacion.py` (80 % / 60 %, meta TyT 70 %).
  - Rutas y endpoints existentes preservados (`GET /instructor/fichas` → 302 a Mis fichas, pestañas de Seguimiento y Tareas, navegación de `app/navegacion.py`).
- **Módulos bloqueados (`LOCKED` en `.devbrain/invariants.json`):** `turnos-aseo` (`app/services/aseo*.py`, `app/routes/aseo/*.py`) protege invariantes de equidad y snapshots dorados; no deben alterarse en mejoras visuales.
- **Restricciones técnicas de la base actual:** servidor Flask + Jinja2 + HTMX + JavaScript modular local + Lucide local; prohibido `alert()`/`confirm()`/`prompt()` nativos del navegador, prohibido `<style>` embebido en plantillas (salvo el `<noscript>` de `base.html`), y cumplimiento estricto de pruebas `tests_js`, `tests_browser` y `pytest`.

## Brand Commitments

- **Nombre oficial del producto:** **SENA Control** (SENA Control Académico).
- **Idioma y tono:** español de Colombia (`es-CO`) claro, directo, respetuoso e institucional.
- **Vocabulario SENA obligatorio:** usar siempre **«Portafolio de Evidencias»** (nunca el extranjerismo prohibido); usar «insignia», «reconocimiento de grupo», «grupo», «nota negativa», «llamado de atención escrito», «Riesgo alto / En seguimiento / Al día», «Rendimiento académico bajo», «aprendiz», «instructor» y juicio «APROBADO» / «No aprobado».
- **Dirección visual:** abierta a renovación profunda en su mundo visual (la identidad SENA no obliga a mantener la paleta actual ni el glassmorphism anterior; verde/naranja institucionales pueden reducirse a acentos puntuales si el nuevo mundo visual lo justifica).

## Evidence on Hand

- Reportes reales de ejemplo en el repositorio: `1. GPFI-F-134PlaneacionPedagogicaProyectoFormativo.xlsx`, `Programa de Formación.pdf`, `Reporte de Juicios Evaluativos.xls`, `Reporte de Juicios Evaluativos (28).xls`.
- Contratos documentados y verificables en `DESIGN.md`, `app/navegacion.py`, `app/services/visualizacion.py`, `tests/` y `tests_js/`.
- No existen métricas externas de uso publicadas ni testimonios de terceros; todo dato mostrado en capturas o demostraciones debe provenir del modelo real o etiquetarse explícitamente como dato de práctica/demostración.

## Product Principles

1. **Primero lo accionable (pirámide invertida):** toda pantalla responde en segundos qué requiere atención hoy, cuál es la salud real del proceso y deja el detalle denso bajo demanda.
2. **Cero ruido, una cifra por lugar:** evitar tarjetas compitiendo entre sí, bordes redundantes o métricas duplicadas que fatiguen al instructor durante jornadas largas.
3. **Verdad académica verificable:** nunca fabricar porcentajes ni ocultar criterios; la interfaz refleja exactamente la fórmula autoritativa del servicio.
4. **Igual dignidad en aula y escritorio:** las tareas frecuentes en celular (asistencia, alertas, consulta del aprendiz) son tan claras y alcanzables como en pantalla grande.
5. **Autonomía offline sin fricción:** cada vista, ícono y gráfico funciona localmente sin depender de redes externas ni recursos de terceros.

## Accessibility & Inclusion

- Cumplimiento mínimo **WCAG 2.1 AA**: contraste >= 4.5:1 en texto normal y >= 3:1 en bordes de controles e indicadores; foco visible de 3 px con desplazamiento de 2 px; objetivos táctiles >= 42–44 px; el color nunca es la única señal de estado (siempre acompañado de texto o ícono); soporte para `prefers-reduced-motion`, `prefers-contrast: more`, `prefers-reduced-transparency` y `forced-colors`.
