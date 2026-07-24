<#
.SYNOPSIS
    One-click launcher for an eBay <-> AliExpress product-research run.

.DESCRIPTION
    Runs the research pipeline with your baked-in config.yaml and no prompts.
    A browser window opens; if eBay/AliExpress shows a CAPTCHA, solve it in the
    window (the skill never bypasses anti-bot protection) and it continues on
    its own. When finished it opens the Markdown report automatically.

    This is the "just do the work" button: set your criteria once in
    config.yaml, then run this whenever you want fresh products.

.PARAMETER Config
    Path to the YAML config to use. Default: config.yaml (created by install.ps1).

.PARAMETER Demo
    Run the offline demo (labelled sample data, no browsing) instead of a live run.

.PARAMETER Resume
    Continue a previous interrupted session instead of starting fresh.

.EXAMPLE
    .\run.ps1

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\run.ps1
#>

[CmdletBinding()]
param(
    [string] $Config = "config.yaml",
    [switch] $Demo,
    [switch] $Resume
)

$ErrorActionPreference = "Stop"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Definition
Set-Location $ScriptDir

function Write-Info ([string] $m) { Write-Host $m -ForegroundColor Cyan }
function Write-Warn2 ([string] $m) { Write-Host $m -ForegroundColor Yellow }

# Pick the virtual-env Python if present, else fall back to system python.
$VenvPython = Join-Path $ScriptDir ".venv\Scripts\python.exe"
if (Test-Path $VenvPython) {
    $Python = $VenvPython
} else {
    Write-Warn2 "No .venv found - using system 'python'. Run install.ps1 first for an isolated setup."
    $Python = "python"
}

# Make sure a config exists; create one from the example if needed.
if (-not (Test-Path $Config)) {
    if (Test-Path "config.example.yaml") {
        Copy-Item "config.example.yaml" $Config
        Write-Info "Created $Config from config.example.yaml - edit it to change your criteria."
    } else {
        Write-Warn2 "Config '$Config' not found and no config.example.yaml to copy. Aborting."
        exit 1
    }
}

# Build the argument list.
$pyArgs = @("scripts\main.py", "--config", $Config)
if ($Demo)   { $pyArgs += "--demo" }
if ($Resume) { $pyArgs += "--resume" }

Write-Info "============================================================"
Write-Info " Running product research"
Write-Info "   Config : $Config"
if ($Demo) { Write-Info "   Mode   : DEMO (offline sample data)" }
else {
    Write-Info "   Mode   : LIVE - a browser will open."
    Write-Warn2 "   If a CAPTCHA appears, solve it in the window; the run then continues."
}
Write-Info "============================================================"

& $Python @pyArgs
$exit = $LASTEXITCODE

$Report = Join-Path $ScriptDir "data\output\product_report.md"
if (Test-Path $Report) {
    Write-Info "`nReport ready: $Report"
    try { Invoke-Item $Report } catch { }  # open it in the default viewer
    Write-Info "Also: data\output\product_report.csv and .json; evidence in data\screenshots\"
} else {
    Write-Warn2 "`nNo report was produced. Check data\output\research.log."
}

exit $exit
