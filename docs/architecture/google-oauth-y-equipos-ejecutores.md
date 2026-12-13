# Ingreso con Google, carrera del instructor y equipos ejecutores

- **Fecha:** 2026-12-12
- **Estándar aplicado:** `_core/DEVBRAIN_GOOGLE_AUTH_STANDARD.md` (asset `standard.google_auth`), probado antes en Supervisión de contratos (ADR-010).

## Decisión

1. **Google OAuth 2.0 + PKCE S256 directo**, con scope mínimo `openid email` y `prompt=select_account`. El `state`, el `code_verifier` y el destino interno viajan en la sesión firmada de Flask durante 10 minutos. La sesión final la emite Flask-Login (`login_user`), de modo que `auth_version`, la cookie recordada y el cierre de sesión siguen funcionando igual.
2. **Resolución de identidad:** primero por `google_sub`; luego por correo verificado (vincula la cuenta local y conserva `id`, rol y datos); si el correo ya pertenece a otro `google_sub`, se rechaza con `auth_error=cuenta_conflicto`. Si no existe, se crea con rol `colaborador`.
3. **Acceso abierto:** cualquier cuenta de Google verificada puede crear su perfil. `GOOGLE_DOMINIOS_PERMITIDOS` permite restringir por entorno sin tocar código. `ADMIN_EMAIL` promueve a administrador sin degradar a nadie.
4. **Perfil obligatorio:** toda cuenta nueva (Google o registro local) queda con `perfil_completo=False` y un `before_request` la lleva a `/perfil/completar`, donde declara su carrera. Una carrera del catálogo ubica al instructor en el equipo de su área si aún no tiene equipo; «Otra» lo deja sin equipo para que coordinación lo asigne. Coordinación y administración lo mueven desde `/programacion/equipos/`.
5. **Catálogo Nodo → Área → Equipo:** `app/normativa/catalogo_cgao_velez.json` contiene los 4 nodos y las 34 áreas del Acta 2 (reunión por nodos del 25 de marzo de 2026), las carreras y los programas del CGAO Vélez. La semilla es idempotente, crea un equipo por área y nunca sobrescribe el equipo que coordinación haya elegido para un área (permite fusionar áreas en un mismo equipo).
6. **Fichas:** una ficha nueva toma el equipo del área de su programa (por código conocido o por nombre); si no hay coincidencia, conserva la regla anterior (equipo del responsable).

## Límites conocidos

- Las 34 denominaciones son áreas; el acta no confirma cuántos equipos ejecutores están constituidos formalmente, ni sus líderes. Coordinación debe revisar y fusionar.
- La oferta del CGAO se tomó de fuentes públicas sin códigos oficiales (salvo ADSO 228118). Conviene completar los códigos desde SOFIA Plus.

## Configuración

Registrar en Google Cloud el redirect `https://<dominio>/auth/google/callback` (en local, `http://127.0.0.1:<puerto>/auth/google/callback`) y definir `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` y `ADMIN_EMAIL` en Coolify. Sin credenciales, el botón no aparece y el ingreso local sigue igual.
