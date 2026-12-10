# Flujo de Git con las compuertas de DevBrain

Esta guía resume cómo confirmar y publicar cambios sin quedar bloqueado por los hooks.

## Qué revisa cada hook

| Hook | Qué ejecuta | Cuándo bloquea |
| --- | --- | --- |
| `pre-commit` | `Invoke-DevBrainGitGate.ps1 -Mode Commit` (modularidad, secretos, reglas, verificación rápida) | Solo con errores; los avisos (`WARN`) no bloquean. |
| `pre-commit.user` | `scripts/verificar_funciones_diff.py --cached` (Regla 5.0) | Cuando una función nueva no tiene evidencia real de invocación por una prueba aprobada, o cuando una prueba relacionada falla. |
| `pre-push` | `Invoke-DevBrainGitGate.ps1 -Mode Push` | Reutiliza la evidencia del árbol que ya pasó el commit. |

## Cómo decide la compuerta de la Regla 5.0

1. Detecta las funciones nuevas del stage. Las que solo cambiaron de archivo con la misma firma se omiten.
2. Busca su evidencia en `test-results/function-calls.json`.
3. Si falta evidencia, ejecuta pytest por lotes de 6 archivos, empezando por la prueba homónima del módulo (`test_<modulo>.py`) y por las pruebas que **nombran** la función. Fusiona la evidencia de cada lote y se detiene en cuanto todo queda cubierto.
4. El presupuesto total es de 600 s. Se puede cambiar con `DEVBRAIN_FUNCIONES_TIEMPO` o con `--tiempo-limite`.
5. Si el tiempo se agota, el mensaje lo dice de forma explícita e indica cómo refrescar la evidencia. En ese caso, la lista de funciones "sin prueba" puede incluir funciones que sí están probadas.

## Hábitos que evitan bloqueos

- **Commits pequeños y atómicos.** Confirma cada extracción de módulo junto con su prueba. Con pocas funciones en el diff, la compuerta termina en menos de un minuto. No acumules horas de refactor en el stage.
- **Toda función extraída nace con una prueba que la nombra.** Las pruebas HTTP indirectas cubren el comportamiento, pero la compuerta no puede relacionarlas con la función. Una prueba directa en `tests/test_<modulo>.py` o en una suite de servicios basta.
- **Verifica antes de confirmar.** Ejecuta la compuerta sin esperar al hook:

  ```powershell
  .\venv_win\Scripts\python.exe scripts/verificar_funciones_diff.py --cached
  ```

- **Mantén la evidencia al día.** Después de un `pull` o de un refactor grande, ejecuta la suite completa en segundo plano, igual que CI:

  ```powershell
  .\venv_win\Scripts\python.exe -m pytest tests/ -q -p no:cacheprovider --function-calls-json=test-results/function-calls.json
  ```

- **Para un diff excepcionalmente grande**, amplía el presupuesto solo para ese commit:

  ```powershell
  $env:DEVBRAIN_FUNCIONES_TIEMPO = '1200'; git commit
  ```

- **Nunca uses `--no-verify`.** Si la compuerta se equivoca, se corrige la compuerta y se cubre la corrección con pruebas en `tests/test_verificar_funciones_diff.py`.

## Pruebas compartidas

Si una suite necesita el escenario de otra, hereda de una base **sin métodos `test_`** (por ejemplo, `FlujosWebBase` en `tests/test_flujos_web.py`). Heredar de la clase con pruebas, o importarla en el módulo, hace que pytest las ejecute de nuevo y alarga la compuerta.
