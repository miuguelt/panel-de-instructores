---
name: "SENA Control — Panel de Instructores"
description: "Sistema académico y operativo SENA en modo offline bajo la estética Folio Botánico Secuencial."
world: "editorial-sequence-montage-botanical-folio-season"
colors:
  leaf-primary: "#15803D"
  leaf-deep: "#0F6632"
  canopy-bar: "#10522B"
  sapphire-primary: "#2563EB"
  ocean-primary: "#0369A1"
  mint-folio: "#EAF4EC"
  warm-linen: "#DAEBE0"
  surface-header: "#DFF2E5"
  data-paper: "#FFFFFF"
  fruit-ink: "#0D2216"
  graphite-body: "#1E3A2A"
  warm-stone-muted: "#456252"
  sepia-divider: "#C4DEC9"
  sepia-subtle: "#9EC8A8"
  sepia-control: "#4E7259"
  carmine-risk: "#DC2626"
  amber-watch: "#D97706"
  slate-info: "#0284C7"
  night-ocean-bg: "#091522"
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
    backgroundColor: "{colors.data-paper}"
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

<!-- impeccable:design-map -->
Name: SENA Control — Panel de Instructores
World: editorial-sequence-montage-botanical-folio-season
Colors: primary: leaf-primary #15803D; secondary: carmine-risk #DC2626; neutral: cream-folio #F6F1E6; primary: sapphire-primary #2563EB; primary: terracotta-primary #BE481C (+18 more in the sidecar)
Fonts: Bitter (display, headline); Public Sans (title, body, label)
Spacing: xs 4px, sm 8px, md 16px, lg 20px, xl 24px
Radius: sm 10px, md 12px, lg 16px, xl 22px, pill 999px
North Star: "Folio Botánico Secuencial"
Rules:
- The Quiet Paper Rule. Las superficies ocupan el papel neutro y reservan el verde primario únicamente para la acción principal, la barra superior y el estado activo, manteniendo un contraste legible en los tres temas disponibles.
- The Tabular Integrity Rule. Toda cifra de asistencia, porcentaje de RAPs, conteo de entregas, insignia de ficha y fecha utiliza `font-variant-numeric: tabular-nums` para evitar saltos horizontales al filtrar o actualizar mediante HTMX.
- The Tactile Depth Rule. Toda elevación combina sombra de contacto calibrada con un realce superior de `1 px` y se desactiva limpiamente bajo `prefers-reduced-motion: reduce`.
Elevation:
- Nivel 0 — Atmósfera de lienzo (body): degradado radial muy suave teñido con var(--accent-glow) en la franja superior para dar vida al fondo sin afectar la legibilidad.
- (+3 more)
Don't:
- Don't saturar las vistas con cristal excesivo de baja opacidad (`< 75 %`) ni añadir más estilos fuera de los tres temas oficiales (`sena`, `elegant`, `ocean`).
- Don't dibujar barras verticales de color (`border-inline-start: 4px`) en un solo costado de tarjetas redondeadas ni anidar tarjetas con borde dentro de otra tarjeta contenedora.
- Don't colocar rótulos `eyebrow` redundantes sobre encabezados autoexplicativos, numeración decorativa ni emojis o glifos Unicode en reemplazo del sistema de íconos.
- Don't ubicar botones flotantes fijos sobre la navegación inferior o los controles primarios en pantallas pequeñas (`<= 420 px`).
Map: app/static/css/styles.css
Map: app/static/css/folio_temas.css
Map: app/templates/instructor/dashboard.html
Map: app/templates/auth/login.html
Map: app/static/css/folio_phase1.css
Map: app/templates/base.html
Map: app/static/css/folio_dinamismo.css
Map: app/static/css/folio_shell.css
Full: .impeccable/design-full.md (read a section when you need its detail)
