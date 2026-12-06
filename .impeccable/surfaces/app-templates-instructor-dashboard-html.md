---
version: 1
slug: "app-templates-instructor-dashboard-html"
primary_target: "app/templates/instructor/dashboard.html"
related_targets: ["app/templates/base.html","app/templates/auth/login.html","app/templates/instructor/vision_general.html","app/templates/aprendiz/panel.html"]
---

Mode: operate
Scope: Sistema visual global y Fase 1 de SENA Control (Base shell, Login, Mis fichas, Visión general de ficha, Panel del aprendiz)

## Direction contract

THESIS: Sustituir el tablero actual de tarjetas de vidrio apiladas y bordes ruidosos por la calma estructural de un folio secuencial operativo: superficies planas en papel crema y blanco cálido separadas por filetes de 1 px, donde cada ficha muestra en una sola lectura qué pide acción hoy.

OWN-WORLD: Folio Botánico Secuencial adaptado a entorno de trabajo (sin ornamentación ilustrada ni vidrio): fondo crema #F6F1E6, superficies de datos sólidas #FCFBF7/#FFFFFF, filetes sepia #D9CDB5, tinta negro fruto #1A1A1D y grafito cálido #59554B, barra y acción principal en verde hoja #2E5E3D/#1E4D33, riesgo carmín #B21E18 y seguimiento ámbar; modo oscuro coherente en grafito botánico #121512; sans de trabajo en escala fija rem con cifras tabulares.

STORY: Al abrir SENA Control, el instructor o aprendiz identifica en dos segundos qué requiere atención hoy (alertas, entregas, asistencia o siguiente paso), entiende en qué etapa del ciclo formativo va la ficha sin buscar entre sub-cajas repetidas y entra directo al módulo correspondiente en escritorio o celular.

FIRST VIEWPORT: Barra superior sólida en verde hoja #1E4D33 con navegación principal; debajo, encabezado limpio de «Mis fichas» (sin eyebrow ni numeración decorativa) y banda horizontal continua «Hoy en tus fichas» sobre filete sepia de 1 px; inmediatamente debajo, tarjetas/filas de fichas alineadas en secuencia por etapa con pendientes accionables, avance RAPs vs. tiempo y asistencia, dejando fechas e hitos secundarios plegados bajo demanda.

FORM: Folio Botánico Secuencial (challenger ganador de evaluación frente a Tablero de Laboratorio Botánico), seed:12cd8f7e7d41d7f7.

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance
