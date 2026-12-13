#Requires -Version 7.0
<#
.SYNOPSIS
  Espejo local fiel del pipeline de GitHub Actions (ci.yml + text-layout.yml).
.DESCRIPTION
  Ejecuta antes del push exactamente las mismas compuertas que corren en GitHub:
  Ruff, pruebas unitarias JS + cobertura de funciones al 100 %, auditoría de
  texto (Regla 7.4), exportaciones estáticas + Playwright, suite completa de
  pytest con cobertura de ramas y verificación de todas las funciones Python.
#>
[CmdletBinding()]
param(
    [string]$RepoPath = '.',
    [switch]$SkipBrowser
)

$ErrorActionPreference = 'Stop'
$root = (Resolve-Path -LiteralPath $RepoPath).Path
Push-Location -LiteralPath $root

function Invoke-MirrorStep {
    param([string]$Label, [scriptblock]$Action)
    Write-Host "`n[ci-local] $Label" -ForegroundColor Cyan
    $stepWatch = [System.Diagnostics.Stopwatch]::StartNew()
    $global:LASTEXITCODE = 0
    & $Action
    $stepWatch.Stop()
    if ($LASTEXITCODE -ne 0) {
        throw "Falló la compuerta '$Label' (código $LASTEXITCODE) tras $([math]::Round($stepWatch.Elapsed.TotalSeconds, 1)) s."
    }
    Write-Host ("[ci-local] OK: {0} ({1:N1} s)" -f $Label, $stepWatch.Elapsed.TotalSeconds) -ForegroundColor DarkGreen
}

$savedGitEnv = @{}
foreach ($gitVar in @('GIT_DIR', 'GIT_WORK_TREE', 'GIT_INDEX_FILE', 'GIT_OBJECT_DIRECTORY', 'GIT_ALTERNATE_OBJECT_DIRECTORIES', 'GIT_PREFIX')) {
    if (Test-Path "Env:$gitVar") {
        $savedGitEnv[$gitVar] = (Get-Item "Env:$gitVar").Value
        Remove-Item "Env:$gitVar" -ErrorAction SilentlyContinue
    }
}

try {
    $venvScripts = Join-Path $root 'venv_win\Scripts'
    $pyExe = Join-Path $venvScripts 'python.exe'
    if (-not (Test-Path -LiteralPath $pyExe -PathType Leaf)) {
        $pyExe = 'python'
    } else {
        $env:PATH = "$venvScripts;$env:PATH"
    }

    Invoke-MirrorStep 'Lint crítico Python (ruff)' {
        & $pyExe -m ruff check --select E9,F63,F7,F82,W6 app/ tests/
    }

    $changedPy = @(& git diff --name-only --diff-filter=ACMR 'origin/main...HEAD' -- '*.py' 2>$null |
        Where-Object { $_ -and $_ -notmatch '^migrations/' -and (Test-Path -LiteralPath $_) })
    if ($changedPy.Count -gt 0) {
        Invoke-MirrorStep "Ruff estricto en $($changedPy.Count) archivo(s) cambiado(s)" {
            & $pyExe -m ruff check @changedPy
        }
    }

    Invoke-MirrorStep 'Pruebas unitarias JavaScript (npm test)' {
        & npm test
    }

    $jsCovChecks = @(
        @{ Inc = @('**/grupo_chat.js'); Test = 'tests_js/grupo_chat.test.cjs' },
        @{ Inc = @('**/portapapeles.js', '**/importaciones.js'); Test = 'tests_js/test_auditoria_frontend.test.cjs' },
        @{ Inc = @('**/planeacion_navegacion.js'); Test = 'tests_js/planeacion_navegacion.test.cjs' },
        @{ Inc = @('**/planeacion_evaluaciones.js'); Test = 'tests_js/planeacion_evaluaciones.test.cjs' },
        @{ Inc = @('**/planeacion_gantt.js'); Test = 'tests_js/planeacion_gantt.test.cjs' },
        @{ Inc = @('**/modal-system.js'); Test = 'tests_js/modal_system.test.cjs' },
        @{ Inc = @('**/loading-indicator.js'); Test = 'tests_js/loading_indicator.test.cjs' },
        @{ Inc = @('**/uploads.js', '**/uploads_reanudables.js'); Test = 'tests_js/uploads*.test.cjs' },
        @{ Inc = @('**/selector_aprendiz.js'); Test = 'tests_js/selector_aprendiz.test.cjs' },
        @{ Inc = @('**/programacion.js'); Test = 'tests_js/programacion.test.cjs' },
        @{ Inc = @('**/aprendiz_personalizacion.js'); Test = 'tests_js/aprendiz_personalizacion.test.cjs' },
        @{ Inc = @('**/aprendiz_experiencia.js'); Test = 'tests_js/aprendiz_experiencia.test.cjs' },
        @{ Inc = @('**/aprendiz_panel.js'); Test = 'tests_js/aprendiz_panel.test.cjs' },
        @{ Inc = @('**/seguimiento.js'); Test = 'tests_js/seguimiento.test.cjs' },
        @{ Inc = @('**/notificaciones_aprendiz.js', '**/aprendiz-service-worker.js'); Test = 'tests_js/notificaciones_aprendiz.test.cjs' },
        @{ Inc = @('**/entregas_agrupacion.js'); Test = 'tests_js/entregas_agrupacion.test.cjs' },
        @{ Inc = @('**/planes_graficos.js', '**/planes_panel.js'); Test = 'tests_js/planes_graficos.test.cjs' }
    )
    Invoke-MirrorStep 'Cobertura de funciones JS al 100 %' {
        foreach ($item in $jsCovChecks) {
            $nodeArgs = @('--experimental-test-coverage', '--test-coverage-functions=100')
            foreach ($inc in $item.Inc) { $nodeArgs += "--test-coverage-include=$inc" }
            $nodeArgs += @('--test', $item.Test)
            & node @nodeArgs
            if ($LASTEXITCODE -ne 0) { break }
        }
    }

    Invoke-MirrorStep 'Auditoría de ancho y legibilidad de texto (Regla 7.4)' {
        & node tools/text-layout/scripts/text-layout-audit.mjs --root . --project --fail-on-violations
    }

    if (-not $SkipBrowser) {
        Invoke-MirrorStep 'Exportaciones estáticas y pruebas de navegador (Playwright)' {
            & $pyExe -m tests.exportar_evaluaciones
            if ($LASTEXITCODE -ne 0) { return }
            & $pyExe -m tests.exportar_rendimiento
            if ($LASTEXITCODE -ne 0) { return }
            & $pyExe -m tests.exportar_grupos
            if ($LASTEXITCODE -ne 0) { return }
            & npm run test:browser
        }
    }

    $prevFlaskEnv = $env:FLASK_ENV
    $prevDbUrl = $env:DATABASE_URL
    $env:FLASK_ENV = 'testing'
    $env:DATABASE_URL = 'sqlite:///:memory:'
    try {
        Invoke-MirrorStep 'Suite completa Python + cobertura de ramas (>= 75 %)' {
            & $pyExe -m pytest tests/ -n auto --tb=short `
                --cov=app --cov=config --cov=worker --cov=wsgi --cov=seed_admin `
                --cov-branch --cov-report=term-missing:skip-covered `
                --cov-report=xml:coverage.xml --cov-fail-under=75 `
                --function-calls-json=test-results/function-calls.json
        }
        Invoke-MirrorStep 'Cobertura total de funciones Python (check_function_coverage.py)' {
            & $pyExe scripts/check_function_coverage.py `
                --source app --coverage-xml coverage.xml `
                --calls-json test-results/function-calls.json `
                --runtime-files config.py worker.py wsgi.py seed_admin.py
        }
    } finally {
        $env:FLASK_ENV = $prevFlaskEnv
        $env:DATABASE_URL = $prevDbUrl
    }

    Write-Host "`n[ci-local] PASS — espejo completo de CI aprobado." -ForegroundColor Green
    exit 0
} finally {
    foreach ($entry in $savedGitEnv.GetEnumerator()) {
        Set-Item "Env:$($entry.Key)" $entry.Value
    }
    Pop-Location -ErrorAction SilentlyContinue
}
