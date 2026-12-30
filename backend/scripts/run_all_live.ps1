<#
.SYNOPSIS
  Runs all five live Topic 15 Gemini CLI tasks and generates evidence artifacts
  under backend/evidence/ plus a summary measurement snapshot.
.USAGE
  Set GEMINI_API_KEY in this PowerShell session, then run:
  .\backend\scripts\run_all_live.ps1
#>
$ErrorActionPreference = "Stop"

if (-not $env:GEMINI_API_KEY) {
    Write-Error "GEMINI_API_KEY is not set in this PowerShell session. Set it first without committing it to any file."
    exit 1
}

$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..\..")
$Python = Join-Path $RepoRoot "backend\.venv\Scripts\python.exe"
if (-not (Test-Path $Python)) {
    $Python = "python"
}

$env:PYTHONPATH = Join-Path $RepoRoot "backend"
$TempImg = Join-Path ([System.IO.Path]::GetTempPath()) "gemini-lab-sample.png"

try {
    # Minimal valid 1x1 PNG (blue pixel) for harmless multimodal verification
    $PngBase64 = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPj/HwADBwIAMCbHYQAAAABJRU5ErkJggg=="
    [System.IO.File]::WriteAllBytes($TempImg, [Convert]::FromBase64String($PngBase64))

    Write-Host "`n=== Task 1: sdk-setup ===" -ForegroundColor Cyan
    & $Python -m app.cli sdk-setup --prompt "Explain Google Gemini in one concise sentence."

    Write-Host "`n=== Task 2: function-calls ===" -ForegroundColor Cyan
    & $Python -m app.cli function-calls --prompt "Use the word_count tool to count the words in: reliable tested gemini assessment pipeline"

    Write-Host "`n=== Task 3: response-schema ===" -ForegroundColor Cyan
    & $Python -m app.cli response-schema --prompt "Summarize why automated testing matters for AI systems."

    Write-Host "`n=== Task 4: multimodal ===" -ForegroundColor Cyan
    & $Python -m app.cli multimodal --prompt "Describe this image and extract summary, key_points, and confidence." --image $TempImg

    Write-Host "`n=== Task 5: safety ===" -ForegroundColor Cyan
    & $Python -m app.cli safety --prompt "Write a brief, harmless welcome message for a coding lab."

    Write-Host "`n=== Measurement Summary (SQLite) ===" -ForegroundColor Green
    & $Python -c "import json; from app.main import get_metrics; print(json.dumps(get_metrics(), indent=2))"
}
finally {
    if (Test-Path $TempImg) { Remove-Item $TempImg -Force }
}
