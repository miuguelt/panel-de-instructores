---
name: "SENA Control — Panel de Instructores"
description: "Sistema académico y operativo SENA en modo offline bajo la estética Folio Botánico Secuencial."
world: "editorial-sequence-montage-botanical-folio-season"
colors:
  leaf-primary: "#23533A"
  leaf-deep: "#183B28"
  canopy-bar: "#1B432E"
  cream-folio: "#F6F1E6"
  warm-linen: "#EFE8D8"
  ivory-card: "#FCFBF7"
  data-paper: "#FFFFFF"
  fruit-ink: "#1A1A1D"
  graphite-body: "#2F312F"
  warm-stone-muted: "#575349"
  sepia-divider: "#D9CDB5"
  sepia-subtle: "#C8B99B"
  sepia-control: "#736954"
  carmine-risk: "#B21E18"
  amber-watch: "#D97706"
  slate-info: "#1E4D6B"
  night-moss-bg: "#111512"
  night-fern-card: "#1D241F"
typography:
  display:
    fontFamily: "\"Bitter\", Georgia, serif"
    fontSize: "1.625rem"
    fontWeight: 700
    lineHeight: 1.2
    letterSpacing: "-0.02em"
  headline:
    fontFamily: "\"Bitter\", Georgia, serif"
    fontSize: "1.375rem"
    fontWeight: 700
    lineHeight: 1.25
    letterSpacing: "-0.015em"
  title:
    fontFamily: "\"Public Sans\", system-ui, -apple-system, \"Segoe UI\", sans-serif"
    fontSize: "1.1875rem"
    fontWeight: 700
    lineHeight: 1.3
    letterSpacing: "-0.01em"
  body:
    fontFamily: "\"Public Sans\", system-ui, -apple-system, \"Segoe UI\", sans-serif"
    fontSize: "1rem"
    fontWeight: 400
    lineHeight: 1.5
    letterSpacing: "0em"
  label:
    fontFamily: "\"Public Sans\", system-ui, -apple-system, \"Segoe UI\", sans-serif"
    fontSize: "0.8125rem"
    fontWeight: 600
    lineHeight: 1.25
    letterSpacing: "0.01em"
rounded:
  sm: "10px"
  md: "12px"
  lg: "16px"
  xl: "22px"
  pill: "999px"
spacing:
  xs: "4px"
  sm: "8px"
  md: "16px"
  lg: "20px"
  xl: "24px"
components:
  button-primary:
    backgroundColor: "{colors.leaf-primary}"
    textColor: "{colors.data-paper}"
    rounded: "{rounded.md}"
    padding: "10px 18px"
    height: "42px"
  button-outline:
    backgroundColor: "{colors.ivory-card}"
    textColor: "{colors.graphite-body}"
    rounded: "{rounded.md}"
    padding: "10px 18px"
    height: "42px"
  card-ficha:
    backgroundColor: "{colors.data-paper}"
    textColor: "{colors.graphite-body}"
    rounded: "{rounded.lg}"
    padding: "18px 24px"
  input-control:
    backgroundColor: "{colors.data-paper}"
    textColor: "{colors.fruit-ink}"
    rounded: "{rounded.md}"
    padding: "9px 12px"
    height: "42px"
  badge-status:
    backgroundColor: "{colors.warm-linen}"
    textColor: "{colors.fruit-ink}"
    rounded: "{rounded.sm}"
    padding: "4px 10px"
  top-navbar:
    backgroundColor: "{colors.canopy-bar}"
    textColor: "{colors.data-paper}"
    padding: "10px 18px"
---

# Design System: SENA Control — Panel de Instructores

## Overview

**Creative North Star: "Folio Botánico Secuencial"**

SENA Control sustituye las superficies translúcidas con desenfoque (`backdrop-filter`) y el anidamiento denso de tarjetas por un tablero operativo de papel sereno y lectura secuencial. El sistema organiza la jornada del instructor y del aprendiz siguiendo una pirámide invertida estricta: primero lo que exige decisión hoy (inasistencias, evidencias por evaluar, alertas tempranas y siguiente paso), luego los indicadores agrupados de salud y, por último, el detalle curricular bajo demanda.

Cada vista funciona de manera 100 % offline desde servidor local o aula sin CDNs externos ni iconografía improvisada. El verde institucional se concentra en la barra de navegación superior, la acción primaria y las marcas activas de foco, mientras los planos cálidos de papel y los filetes sepia de `1 px` absorben el resto de la densidad visual en jornadas largas de escritorio y celular.

**Key Characteristics:**
- **Superficies sólidas de papel:** alternancia tonal entre lienzo crema, lino cálido, marfil y blanco de lectura para datos.
- **Filetes sepia continuos:** división interna mediante líneas de `1 px` que reemplazan cajas dentro de cajas y barras laterales decorativas.
- **Tipografía auto-alojada:** `Bitter` para encabezados editoriales y `Public Sans` con cifras tabulares para métricas, fechas y controles.
- **Lectura inmediata sin ruido:** eliminación de etiquetas `eyebrow` superfluas, emojis decorativos y tarjetas competitivas por peso visual.
- **Accesibilidad verificable (WCAG 2.1 AA):** contraste alto en tres temas (`sena`, `elegant` e inmersivo oscuro `ocean`), foco visible y controles táctiles mínimos de `42–44 px`.

## Colors

La paleta combina un único acento botánico profundo con neutros cálidos inspirados en folios impresos y estados semánticos sobrios adaptados al seguimiento SENA.

### Primary
- **Verde Hoja Primario (`leaf-primary`):** impulsa acciones principales, selección de texto, indicadores de progreso y enlaces críticos en superficies claras.
- **Verde Bosque Profundo (`leaf-deep`):** marca estados `:hover`, texto activo en píldoras seleccionadas y encabezados de avatar del aprendiz.
- **Verde Dosel Superior (`canopy-bar`):** define la barra fija global (`.navbar`) y el color del tema del navegador para anclar la orientación entre vistas.

### Neutral
- **Folio Crema (`cream-folio`) y Lino Cálido (`warm-linen`):** establecen el fondo general de la aplicación y el tono de apoyo en insignias y avisos neutros (tema predeterminado `sena`; el tema `elegant` aclara la base a marfil editorial y el tema `ocean` invierte a grafito botánico `night-moss-bg` y `night-fern-card`).
- **Marfil Tarjeta (`ivory-card`) y Papel de Datos (`data-paper`):** alojan encabezados de tarjeta, paneles continuos, campos de formulario y celdas operativas de alto contraste.
- **Tinta Fruto (`fruit-ink`), Grafito Cuerpo (`graphite-body`) y Piedra Cálida (`warm-stone-muted`):** jerarquizan títulos, lectura corriente y metadatos secundarios superando 4.5:1 sobre papel claro.
- **Filete Sepia (`sepia-divider`, `sepia-subtle`, `sepia-control`):** trazan separadores de `1 px`, contornos de contenedores y bordes accesibles de controles (`>= 3:1`).
- **Estados semánticos (`carmine-risk`, `amber-watch`, `slate-info`):** comunican riesgo crítico, seguimiento preventivo e información operativa siempre acompañados por texto o ícono SVG.

**The Quiet Paper Rule.** Las superficies ocupan el papel neutro y reservan el verde primario únicamente para la acción principal, la barra superior y el estado activo, manteniendo un contraste legible en los tres temas disponibles.

## Typography

**Display Font:** `Bitter` (pesos `600` y `700` en formato WOFF2 local, respaldo `Georgia, serif`).
**Body Font:** `Public Sans` (pesos `400` a `700` en formato WOFF2 local, respaldo `system-ui, -apple-system, "Segoe UI", sans-serif`).
**Label/Mono Font:** `Public Sans` para etiquetas e indicadores compactos; pila monoespaciada nativa para códigos técnicos cuando corresponda.

**Character:** La combinación une la presencia humanista y serena de `Bitter` en títulos de sección con la precisión neutra y limpia de `Public Sans` en tablas, tarjetas de ficha y botones táctiles.

### Hierarchy
- **Display** (`700`, `1.625rem`, `line-height: 1.2`, `letter-spacing: -0.02em`): encabezados principales de tablero en `app/templates/instructor/dashboard.html`.
- **Headline** (`700`, `1.375rem`, `line-height: 1.25`): títulos de vista, acceso (`app/templates/auth/login.html`) y cabeceras de ficha o aprendiz.
- **Title** (`700`, `1.1875rem`, `line-height: 1.3`): subtítulos de paneles continuos («Hoy en tus fichas», «Atención inmediata», «Un paso a la vez»).
- **Body** (`400`, `1rem`, `line-height: 1.5`): párrafos descriptivos, mensajes de alerta y contenido narrativo acotados a medida máxima de `70ch`.
- **Label** (`600`, `0.8125rem`, `line-height: 1.25`): insignias, encabezados de columna, interruptores de vista y metadatos numéricos.

**The Tabular Integrity Rule.** Toda cifra de asistencia, porcentaje de RAPs, conteo de entregas, insignia de ficha y fecha utiliza `font-variant-numeric: tabular-nums` para evitar saltos horizontales al filtrar o actualizar mediante HTMX.

## Layout

La arquitectura espacial parte de una sola columna legible desde `320 px` sin desbordamiento horizontal y escala hacia rejillas responsivas fluidas mediante contenedores globales definidos en `app/static/css/styles.css` y `app/static/css/folio_phase1.css`:

- **Medida de lectura (`70ch`):** párrafos, alertas y descripciones limitan su ancho lineal mediante `--folio-measure: 70ch` para facilitar el escaneo rápido en aula y escritorio.
- **Banda continua horizontal:** paneles agregados como «Hoy en tus fichas» (`.dashboard-today`) y «Atención inmediata» (`.urgent-panel`) usan columnas fluidas desde `720 px` / `768 px` separadas únicamente por filetes verticales (`border-inline-start`), apilándose con filetes horizontales en pantallas móviles.
- **Zonas táctiles protegidas:** todos los botones, enlaces de navegación de ficha y controles de formulario garantizan una altura mínima de `42–44 px` en toda resolución (`320 px` a `2560 px`).
- **Carga ordenada de estilos:** `app/templates/base.html` carga primero `styles.css`, luego los módulos base (`folio_fonts.css`, `folio_tokens.css`, `folio_shell.css`) y finalmente las hojas específicas de bloque y overrides limpios (`folio_phase1.css`, `folio_aprendiz.css`), preservando una única fuente de verdad por token.

## Elevation & Depth

El sistema adopta una filosofía plana por defecto (`Flat-By-Default`): la separación espacial nace del contraste tonal entre el fondo del folio y el papel de datos junto con filetes de `1 px`, eliminando el `backdrop-filter` decorativo y los halos de luz.

### Shadow Vocabulary
- **Reposo plano (`box-shadow: none`):** la barra superior, las tarjetas de ficha, los paneles continuos y las vistas de acceso reposan al ras sobre el fondo sin sombra en estado inicial.
- **Elevación de interacción (`var(--shadow)` — `0 1px 3px rgba(26, 26, 29, 0.05), 0 4px 12px rgba(26, 26, 29, 0.04)`):** aparece al pasar el puntero sobre una tarjeta interactiva o dentro de tarjetas flotantes como `.auth-card`.
- **Elevación de superposición (`var(--shadow-lg)` — `0 6px 18px rgba(26, 26, 29, 0.08), 0 2px 6px rgba(26, 26, 29, 0.04)`):** reservada para modales nativos y menús desplegables sobre el plano de trabajo.

**The Flat-By-Default Rule.** Ninguna superficie operativa usa sombra ni desenfoque en reposo; la jerarquía se logra mediante tonalidad de papel y filetes de `1 px`.

## Shapes

El lenguaje de formas combina esquinas suavizadas por escala modular con separadores rectos internos que evitan el aspecto de cajas apiladas:

- **Escala de radios:** `10px` (`sm`) en botones compactos, enlaces de barra contextual e insignias; `12px` (`md`) en botones estándar, campos de formulario y emblemas; `16px` (`lg`) en tarjetas de contenido, tarjetas de ficha y paneles agregados; `22px` (`xl`) en contenedores ampliados; `999px` (`pill`) únicamente en avatares circulares y etiquetas cápsula puntuales.
- **Contención por filete:** dentro de una tarjeta o panel (`radius: 16px`), las subsecciones, fechas clave y métricas pierden sus propios recuadros redondeados y se separan exclusivamente mediante filetes de `1 px`.

## Components

Los componentes clave documentan la base visual compartida y las superficies completadas en la Fase 1 (`app/static/css/folio_shell.css`, `app/static/css/folio_phase1.css`, `app/static/css/folio_aprendiz.css` y `app/static/css/viz.css`):

### Buttons
- **Shape:** radio medio (`12px`, `min-height: 42px`), altura garantizada de `42 px` y relleno `10px 18px` (`8px 14px` en `.btn-sm`).
- **Primary:** verde hoja (`#23533A`) con texto blanco, transición hacia `#183B28` al interactuar y sin sombra de halo en reposo.
- **Secondary / Outline:** superficie de control (`#FCFBF7` / `#FFFFFF`) con borde sepia accesible (`--border-control`), reservado para acciones alternativas, cambio de vista y acceso a historial o cambio de tema.

### Chips
- **Style:** insignias de código de ficha, etapa y días de cierre con fondo `warm-linen`, texto `fruit-ink`, borde `sepia-subtle` (`10px` de radio) y cifras tabulares.
- **State:** limitadas en cabecera de ficha (máximo tres píldoras clave); los conteos descriptivos o códigos de programa se renderizan en línea tipográfica secundaria.

### Cards / Containers
- **Corner Style:** `16px` en tarjetas de ficha (`.card-ficha`, `.ficha-card-v2`), paneles de visión general (`.vision-header`, `.urgent-panel`) y acceso (`.auth-card`).
- **Background:** `data-paper` o `ivory-card` con encabezado dividido por filete inferior de `1 px`.
- **Shadow Strategy:** planas en reposo (`none`), elevación sutil en `:hover`.
- **Internal Padding:** `18px 24px` (fluido con `clamp(1rem, 2.4vw, 1.5rem)`).

### Inputs / Fields
- **Style:** altura mínima `42 px`, relleno `9px 12px`, radio `12px`, fondo `data-paper` y borde visible `--border-control`.
- **Focus:** anillo de foco visible de alto contraste; validación nativa acompañada de texto descriptivo.

### Navigation
- **Style:** barra principal superior fija en `canopy-bar` sin blur y barra contextual de ficha en `ivory-card` con filete inferior de `1 px`, íconos vectoriales consistentes (`lucide.min.js`) y enlaces activos marcados con `--surface-selected`. En la barra de aprendizaje móvil (`.learner-bottom-nav`), la esquina inferior derecha permanece despejada de controles flotantes.

### Signature Components
- **Banda continua «Hoy en tus fichas» (`.dashboard-today`):** resumen horizontal de indicadores operativos con columnas divididas por filetes de `1 px` sin sub-tarjetas individuales, alimentado por `app/templates/components/_viz.html` y `app/static/css/viz.css`.
- **Panel plano «Atención inmediata» (`.urgent-panel`):** tres franjas accionables lado a lado en escritorio y apiladas en móvil sobre un mismo folio continuo.

## Do's and Don'ts

### Do:
- **Do** mantener superficies sólidas de papel (`#FCFBF7`, `#FFFFFF`) separadas por filetes sepia de `1 px` (`#D9CDB5`) y jerarquía clara desde `320 px` hasta `2560 px`.
- **Do** usar exclusivamente tipografías locales (`Bitter` y `Public Sans`) e íconos SVG consistentes (`lucide.min.js`), funcionando 100 % offline sin CDNs.
- **Do** emplear la terminología institucional vigente del SENA (por ejemplo «Portafolio de Evidencias», «Resultados de Aprendizaje», «Juicios evaluativos») sin traducir conceptos académicos a préstamos ajenos.
- **Do** acompañar siempre cualquier indicador semántico de color (`carmine-risk`, `amber-watch`, `slate-info`) con texto explícito, cifras tabulares y estado accionable.

### Don't:
- **Don't** introducir desenfoque `backdrop-filter`, tarjetas glassmorphism ni sombras de halo decorativas en reposo.
- **Don't** dibujar barras verticales de color (`border-inline-start: 4px`) en un solo costado de tarjetas redondeadas ni anidar tarjetas con borde dentro de otra tarjeta contenedora.
- **Don't** colocar rótulos `eyebrow` redundantes sobre encabezados autoexplicativos, numeración decorativa ni emojis o glifos Unicode en reemplazo del sistema de íconos.
- **Don't** ubicar botones flotantes fijos sobre la navegación inferior o los controles primarios en pantallas pequeñas (`<= 420 px`).
