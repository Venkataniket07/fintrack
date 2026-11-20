# Windows equivalent of the Makefile.   .\tasks.ps1 <target>
param([Parameter(Position = 0)][string]$Target = "help", [Parameter(Position = 1, ValueFromRemainingArguments)][string[]]$Rest)

$root = $PSScriptRoot
$py = Join-Path $root ".venv\Scripts\python.exe"

function Run([string]$dir, [scriptblock]$cmd) {
    Push-Location (Join-Path $root $dir)
    try { & $cmd; if ($LASTEXITCODE) { exit $LASTEXITCODE } } finally { Pop-Location }
}

# Angular 22.2 needs Node 22.22.3+, 24.15+ or 26+ (its `engines` range). Use the first node on PATH that qualifies,
# for this script only; the system Node (e.g. 16 for other projects) is never changed.
function NodeOk([version]$v) {
    ($v.Major -eq 22 -and $v -ge [version]"22.22.3") -or ($v.Major -eq 24 -and $v -ge [version]"24.15.0") -or $v.Major -ge 26
}

function NeedNode {
    foreach ($c in Get-Command node -All) {
        if (NodeOk ([version]((& $c.Source --version) -replace "^v", ""))) {
            $env:Path = (Split-Path $c.Source) + ";" + $env:Path
            return
        }
    }
    Write-Error "No Node 22.22.3+, 24.15+ or 26+ found on PATH. Install one with nvm (nvm install 24); your current Node is left alone."
    exit 1
}

$origPath = $env:Path
if ($Target -in "setup", "setup-ui", "test", "test-frontend", "dev-ui", "build-ui", "run") { NeedNode }

# test-backend core|importers|tools|api|<path> [pytest args]: an area name means tests/<area>.
function BackendArgs([string[]]$a) {
    if ($a -and (Test-Path (Join-Path $root "backend\tests\$($a[0])") -PathType Container)) { $a[0] = "tests/$($a[0])" }
    $a
}
# test-frontend dashboard: a bare name means **/dashboard*.spec.ts; globs pass through.
function FrontendArgs([string[]]$a) {
    foreach ($x in $a) { if ($x -match "[*/]") { "--include=$x" } else { "--include=**/$x*.spec.ts" } }
}

try { switch ($Target) {
    "setup" {
        python -m venv (Join-Path $root ".venv")
        Run "." { & $py -m pip install -r backend/requirements-dev.txt }
        Run "frontend" { npm install }
    }
    "setup-ui" { Run "frontend" { npm install } }
    "test-backend" { $a = @(BackendArgs $Rest); Run "backend" { & $py -m pytest -q @a } }
    "test-impact" { Run "backend" { & $py -m tests.impact --run @Rest } }
    "test-frontend" { $a = @(FrontendArgs $Rest); Run "frontend" { npm test -- @a } }
    "test" { & $PSCommandPath test-backend; if ($LASTEXITCODE) { exit $LASTEXITCODE }; & $PSCommandPath test-frontend }
    "test-real" { Run "backend" { & $py -m pytest -q -m real } }
    "build-ui" { Run "frontend" { npm run build } }
    "run" {
        $port = if ($env:FINTRACK_PORT) { [int]$env:FINTRACK_PORT } else { 8000 }
        $busy = Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue
        if ($busy) { Write-Error "Port $port is in use (process $($busy[0].OwningProcess)); it may be dev-api. Stop it first."; exit 1 }
        Run "frontend" { npm run build }
        "FinTrack: http://127.0.0.1:$port  (Ctrl+C to stop)"
        Run "backend" { & $py -m app }
    }
    "dev-api" { Run "backend" { & $py -m app } }
    "dev-ui" { Run "frontend" { npm start } }
    "fixtures" { Run "backend" { & $py -m tests.fixtures.make } }
    default { "targets: setup setup-ui test test-backend [area] test-impact <files|--since N> test-frontend [name] test-real build-ui run dev-api dev-ui fixtures" }
} } finally { $env:Path = $origPath }  # leave the caller's Node untouched
