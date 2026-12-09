# Runs the full analysis on Windows.
# Usage: powershell -ExecutionPolicy Bypass -File .\run_all.ps1
$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

# Find Python
$py = $null
foreach ($cmd in @("python", "py")) {
    if (Get-Command $cmd -ErrorAction SilentlyContinue) {
        $v = & $cmd --version 2>&1
        if ($v -match "Python 3") { $py = $cmd; break }
    }
}
if (-not $py) {
    Write-Host "Python 3 was not found. Install it from https://www.python.org/downloads/" -ForegroundColor Red
    Write-Host "(tick 'Add python.exe to PATH' during install), then open a NEW PowerShell and run this again."
    exit 1
}
Write-Host "Using $(& $py --version)" -ForegroundColor Green

# Install packages
Write-Host "`n[1/5] Installing Python packages..." -ForegroundColor Cyan
& $py -m pip install --quiet --upgrade pandas pyarrow scipy matplotlib requests huggingface_hub
if ($LASTEXITCODE -ne 0) { Write-Host "pip install failed (see above)." -ForegroundColor Red; exit 1 }

# GitHub token (current session only)
if (-not $env:GITHUB_TOKEN) {
    Write-Host "`nPaste your GitHub token (classic, 'public_repo' scope). It will not be shown or saved." -ForegroundColor Yellow
    $secure = Read-Host "GitHub token" -AsSecureString
    $env:GITHUB_TOKEN = [Runtime.InteropServices.Marshal]::PtrToStringAuto(
        [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure))
}

Set-Location -Path (Join-Path $PSScriptRoot "scripts")

function Run-Step($label, $script) {
    Write-Host "`n$label" -ForegroundColor Cyan
    & $py $script
    if ($LASTEXITCODE -ne 0) {
        Write-Host "`n$script stopped with an error." -ForegroundColor Red
        exit 1
    }
}

Run-Step "[2/5] Downloading AIDev dataset..."                          "00_download_aidev.py"
Run-Step "[3/5] Selecting repositories..."                              "01_select_repos.py"
Run-Step "[4/5] Collecting PR data from GitHub (this can take several hours)..." "02_collect_github.py"
Run-Step "[5/5] Matching and statistics..."                             "03_match_and_analyze.py" | Tee-Object -FilePath "..\output\analysis_printout.txt"

# Copy the figure
Copy-Item "..\output\rq2_postreview_commits.pdf" "..\figures\" -Force
Write-Host "`nDONE. Results are in the 'output' folder:" -ForegroundColor Green
Write-Host "  analysis_printout.txt, results.csv, sample_funnel.csv"
