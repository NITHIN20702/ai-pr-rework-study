# =====================================================================
#  Runs the whole analysis on Windows.
#  Start it from PowerShell, inside the unzipped "paper" folder, with:
#      powershell -ExecutionPolicy Bypass -File .\run_all.ps1
#  You can run it again at any time: finished steps are skipped or resumed.
# =====================================================================
$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

# ---- 1. find Python ----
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

# ---- 2. install packages ----
Write-Host "`n[1/5] Installing Python packages..." -ForegroundColor Cyan
& $py -m pip install --quiet --upgrade pandas pyarrow scipy matplotlib requests huggingface_hub
if ($LASTEXITCODE -ne 0) { Write-Host "pip install failed (see above)." -ForegroundColor Red; exit 1 }

# ---- 3. GitHub token (kept only for this PowerShell session, never saved to disk) ----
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
        Write-Host "`n$script stopped with an error. Copy everything above and send it to Claude." -ForegroundColor Red
        exit 1
    }
}

Run-Step "[2/5] Downloading AIDev dataset..."                          "00_download_aidev.py"
Run-Step "[3/5] Selecting repositories..."                              "01_select_repos.py"
Run-Step "[4/5] Collecting PR data from GitHub (this takes HOURS - leave it running)..." "02_collect_github.py"
Run-Step "[5/5] Matching and statistics..."                             "03_match_and_analyze.py" | Tee-Object -FilePath "..\output\analysis_printout.txt"

# copy the figure to where the paper expects it
Copy-Item "..\output\rq2_postreview_commits.pdf" "..\figures\" -Force
Write-Host "`nDONE. Send Claude these files from the 'output' folder:" -ForegroundColor Green
Write-Host "  analysis_printout.txt, results.csv, sample_funnel.csv"
