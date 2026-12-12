# Starts TuringDB + visualiser + bridge in Docker (wrapper around turingdb-start.sh, needs Git Bash).
# Usage: .\scripts\turingdb-start.ps1 [--reset | --stop]
$bash = "C:\Program Files\Git\bin\bash.exe"
if (-not (Test-Path $bash)) { $bash = "bash" }
& $bash (Join-Path $PSScriptRoot "turingdb-start.sh") @args
