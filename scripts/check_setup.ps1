# Quick setup checker for YouTube Book Agent
$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $PSScriptRoot
if (-not (Test-Path (Join-Path $root "pyproject.toml"))) { $root = $PSScriptRoot }
Set-Location $root

Write-Host "=== YouTube Book Agent setup check ===" -ForegroundColor Cyan
Write-Host "Project: $root"

$ffmpegCandidates = @(
  (Get-Command ffmpeg -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source),
  "C:\Users\Asus\AppData\Local\Microsoft\WinGet\Packages\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-8.1.2-full_build\bin\ffmpeg.exe"
) | Where-Object { $_ }

$ffmpeg = $ffmpegCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if ($ffmpeg) {
  Write-Host "[OK] FFmpeg: $ffmpeg"
  & $ffmpeg -version 2>&1 | Select-Object -First 1
} else {
  Write-Host "[MISSING] FFmpeg not found. Close/reopen terminal, or use absolute path in .env" -ForegroundColor Yellow
}

$piper = Join-Path $root "models\piper\piper.exe"
$model = Join-Path $root "models\en_US-lessac-medium.onnx"
$bg = Join-Path $root "assets\backgrounds\photo.jpg"
$secrets = Join-Path $root "secrets\client_secrets.json"

foreach ($pair in @(
  @("Piper exe", $piper),
  @("Piper model", $model),
  @("Background", $bg),
  @("YouTube client_secrets", $secrets)
)) {
  if (Test-Path $pair[1]) { Write-Host "[OK] $($pair[0]): $($pair[1])" }
  else { Write-Host "[MISSING] $($pair[0]): $($pair[1])" -ForegroundColor Yellow }
}

& "$root\.venv\Scripts\python.exe" -c @"
from pathlib import Path
from youtube_book_agent.infrastructure.config import get_settings, reset_settings_cache
reset_settings_cache()
s = get_settings()
print('[OK] gemini_key' if s.gemini_api_key.strip() else '[MISSING] gemini_key')
print('[INFO] dry_run_upload =', s.dry_run_upload)
print('[INFO] privacy =', s.youtube_privacy_status)
print('[INFO] ffmpeg_path =', s.ffmpeg_path)
print('[INFO] piper_bin =', s.piper_bin)
"@

Write-Host ""
Write-Host "If ffmpeg -version fails in THIS terminal, close the terminal tab and open a new one." -ForegroundColor Cyan
Write-Host "Then run: .\.venv\Scripts\youtube-book-agent.exe run --title `"Atomic Habits`" --dry-run"
