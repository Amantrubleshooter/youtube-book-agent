# Run the YouTube Book Agent with a book title.
# Usage:
#   .\scripts\run_agent.ps1 "Atomic Habits"
#   .\scripts\run_agent.ps1 "The Alchemist" -DryRun

param(
    [Parameter(Mandatory = $true, Position = 0)]
    [string]$Title,

    [switch]$DryRun,
    [switch]$Pdf
)

$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$exe = Join-Path $root ".venv\Scripts\youtube-book-agent.exe"
if (-not (Test-Path $exe)) {
    Write-Error "Agent not installed. Run: .\.venv\Scripts\pip install -e ."
    exit 1
}

if ($Pdf) {
    if (-not (Test-Path $Title)) {
        Write-Error "PDF not found: $Title"
        exit 1
    }
    $argsList = @("run", "--pdf", $Title)
} else {
    $argsList = @("run", "--title", $Title)
}

if ($DryRun) {
    $argsList += "--dry-run"
}

Write-Host "Starting agent for: $Title" -ForegroundColor Cyan
& $exe @argsList
exit $LASTEXITCODE
