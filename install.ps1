<#
.SYNOPSIS
    One-command Windows installer for the eBay <-> AliExpress Product Research skill.

.DESCRIPTION
    Sets up everything needed to run the skill on Windows:
      1. Verifies Python 3.11+ is available.
      2. Creates a local virtual environment (.venv).
      3. Installs the (free) Python dependencies from requirements.txt.
      4. Installs the Chromium browser used by Playwright.
      5. Creates config.yaml from config.example.yaml (kept if it already exists).
      6. Optionally registers the folder as a Claude Code skill so the
         /ebay-aliexpress-research command works (%USERPROFILE%\.claude\skills).
      7. Runs the offline demo to confirm the install works.

    Uses only free tools and public data — no paid API, proxy or service.

.PARAMETER RegisterSkill
    Also copy this folder into %USERPROFILE%\.claude\skills so Claude Code
    discovers it as a skill. Default: on. Use -RegisterSkill:$false to skip.

.PARAMETER SkipBrowser
    Skip 'playwright install chromium' (use if you already have the browser
    or want to set browser.executable_path manually in config.yaml).

.PARAMETER SkipDemo
    Skip the final demo run.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\install.ps1

.EXAMPLE
    .\install.ps1 -RegisterSkill:$false -SkipBrowser
#>

[CmdletBinding()]
param(
    [switch] $RegisterSkill = $true,
    [switch] $SkipBrowser,
    [switch] $SkipDemo
)

$ErrorActionPreference = "Stop"

# Always operate from the script's own directory.
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Definition
Set-Location $ScriptDir

function Write-Step  ([string] $Message) { Write-Host "`n==> $Message" -ForegroundColor Cyan }
function Write-Ok    ([string] $Message) { Write-Host "    [OK] $Message" -ForegroundColor Green }
function Write-Warn2 ([string] $Message) { Write-Host "    [!!] $Message" -ForegroundColor Yellow }

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host " eBay <-> AliExpress Product Research - Windows installer"    -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan

# ---------------------------------------------------------------------------
# 1. Locate a Python 3.11+ interpreter
# ---------------------------------------------------------------------------
Write-Step "Checking for Python 3.11 or newer"

function Resolve-Python {
    # Prefer the 'py' launcher with an explicit 3.11, then fall back.
    $candidates = @(
        @{ Cmd = "py";     Args = @("-3.11") },
        @{ Cmd = "py";     Args = @("-3") },
        @{ Cmd = "python"; Args = @() },
        @{ Cmd = "python3"; Args = @() }
    )
    foreach ($c in $candidates) {
        $exe = Get-Command $c.Cmd -ErrorAction SilentlyContinue
        if (-not $exe) { continue }
        try {
            $verOut = & $c.Cmd @($c.Args + @("-c", "import sys; print('%d.%d' % sys.version_info[:2])")) 2>$null
        } catch { continue }
        if (-not $verOut) { continue }
        $parts = $verOut.Trim().Split(".")
        if ($parts.Count -ge 2) {
            $maj = [int]$parts[0]; $min = [int]$parts[1]
            if ($maj -gt 3 -or ($maj -eq 3 -and $min -ge 11)) {
                return @{ Cmd = $c.Cmd; Args = $c.Args; Version = $verOut.Trim() }
            }
        }
    }
    return $null
}

$py = Resolve-Python
if (-not $py) {
    Write-Warn2 "No Python 3.11+ found."
    Write-Host  "    Install it from https://www.python.org/downloads/ (check 'Add python.exe to PATH')," -ForegroundColor Yellow
    Write-Host  "    then re-run this script." -ForegroundColor Yellow
    exit 1
}
Write-Ok "Found Python $($py.Version) via '$($py.Cmd) $($py.Args -join ' ')'"

# ---------------------------------------------------------------------------
# 2. Create the virtual environment
# ---------------------------------------------------------------------------
Write-Step "Creating virtual environment (.venv)"
if (Test-Path ".venv") {
    Write-Ok ".venv already exists - reusing it"
} else {
    & $py.Cmd @($py.Args + @("-m", "venv", ".venv"))
    Write-Ok "Created .venv"
}

$VenvPython = Join-Path $ScriptDir ".venv\Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    Write-Warn2 "Could not find $VenvPython - the venv may not have been created correctly."
    exit 1
}

# ---------------------------------------------------------------------------
# 3. Install Python dependencies
# ---------------------------------------------------------------------------
Write-Step "Installing Python dependencies (free packages only)"
& $VenvPython -m pip install --upgrade pip | Out-Null
& $VenvPython -m pip install -r requirements.txt
Write-Ok "Dependencies installed"

# ---------------------------------------------------------------------------
# 4. Install the Chromium browser for Playwright
# ---------------------------------------------------------------------------
if ($SkipBrowser) {
    Write-Step "Skipping Chromium install (-SkipBrowser)"
    Write-Warn2 "Set browser.executable_path in config.yaml if you use an existing browser."
} else {
    Write-Step "Installing Chromium for Playwright (free)"
    try {
        & $VenvPython -m playwright install chromium
        Write-Ok "Chromium installed"
    } catch {
        Write-Warn2 "Chromium install failed: $($_.Exception.Message)"
        Write-Warn2 "You can retry later with: .venv\Scripts\python.exe -m playwright install chromium"
    }
}

# ---------------------------------------------------------------------------
# 5. Create config.yaml
# ---------------------------------------------------------------------------
Write-Step "Preparing config.yaml"
if (Test-Path "config.yaml") {
    Write-Ok "config.yaml already exists - leaving it untouched"
} elseif (Test-Path "config.example.yaml") {
    Copy-Item "config.example.yaml" "config.yaml"
    Write-Ok "Created config.yaml from config.example.yaml"
} else {
    Write-Warn2 "config.example.yaml not found - cannot create config.yaml"
}

# ---------------------------------------------------------------------------
# 6. Register as a Claude Code skill (optional)
# ---------------------------------------------------------------------------
if ($RegisterSkill) {
    Write-Step "Registering as a Claude Code skill"
    $SkillsRoot = Join-Path $env:USERPROFILE ".claude\skills"
    $SkillDest  = Join-Path $SkillsRoot "ebay-aliexpress-product-research"
    try {
        New-Item -ItemType Directory -Force -Path $SkillDest | Out-Null
        foreach ($item in @("SKILL.md", "README.md", "requirements.txt", "config.example.yaml", "scripts", "templates", "examples")) {
            if (Test-Path $item) {
                Copy-Item $item -Destination $SkillDest -Recurse -Force
            }
        }
        foreach ($d in @("data\input", "data\output", "data\screenshots")) {
            New-Item -ItemType Directory -Force -Path (Join-Path $SkillDest $d) | Out-Null
        }
        Write-Ok "Copied skill to $SkillDest"

        # Update the skills manifest.json so Claude Code lists the skill.
        $Manifest = Join-Path $SkillsRoot "manifest.json"
        $desc = "Research profitable products by comparing eBay demand with AliExpress supply. " +
                "Use for product research, winning-product discovery, eBay vs AliExpress sourcing, " +
                "or dropshipping opportunity analysis. Finds high recent eBay sales, manageable " +
                "competition, strong sell-through, an exact AliExpress Choice match, lower landed " +
                "cost than the eBay price, positive estimated profit after fees, and low risk. " +
                "Free tools and public data only. Also triggers on /ebay-aliexpress-research."
        $now = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ss.000000Z")
        $entry = [ordered]@{
            skillId     = "ebay-aliexpress-product-research"
            name        = "ebay-aliexpress-product-research"
            description = $desc
            source      = "user"
            updatedAt   = $now
        }

        if (Test-Path $Manifest) {
            $data = Get-Content $Manifest -Raw | ConvertFrom-Json
            $skills = @($data.skills | Where-Object { $_.skillId -ne "ebay-aliexpress-product-research" })
            $skills += [pscustomobject]$entry
            $data.skills = $skills
            $data.lastUpdated = [int64]([DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds())
        } else {
            $data = [ordered]@{
                lastUpdated = [int64]([DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds())
                skills      = @([pscustomobject]$entry)
            }
        }
        ($data | ConvertTo-Json -Depth 8) | Set-Content -Path $Manifest -Encoding UTF8
        Write-Ok "Registered in $Manifest"
    } catch {
        Write-Warn2 "Skill registration failed: $($_.Exception.Message)"
        Write-Warn2 "The tool still works from this folder via 'python scripts/main.py'."
    }
} else {
    Write-Step "Skipping skill registration (-RegisterSkill:`$false)"
}

# ---------------------------------------------------------------------------
# 7. Offline demo run
# ---------------------------------------------------------------------------
if ($SkipDemo) {
    Write-Step "Skipping demo run (-SkipDemo)"
} else {
    Write-Step "Running offline demo (labelled sample data, no browsing)"
    try {
        & $VenvPython "scripts\main.py" "--config" "config.yaml" "--demo"
        Write-Ok "Demo report written to data\output\product_report.{md,csv,json}"
    } catch {
        Write-Warn2 "Demo run failed: $($_.Exception.Message)"
    }
}

# ---------------------------------------------------------------------------
# Done
# ---------------------------------------------------------------------------
Write-Host "`n============================================================" -ForegroundColor Green
Write-Host " Installation complete."                                        -ForegroundColor Green
Write-Host "============================================================" -ForegroundColor Green
Write-Host ""
Write-Host "Next steps:" -ForegroundColor Cyan
Write-Host "  1. Activate the environment:  .venv\Scripts\Activate.ps1"
Write-Host "  2. Edit config.yaml to set your price band, fees and filters."
Write-Host "  3. Run a real research session (opens a browser window):"
Write-Host "         python scripts\main.py --config config.yaml"
Write-Host ""
Write-Host "     Or re-run the offline demo any time:"
Write-Host "         python scripts\main.py --config config.yaml --demo"
Write-Host ""
Write-Host "Note: the real run opens Chromium so you can log in and solve any" -ForegroundColor Yellow
Write-Host "CAPTCHA manually. The skill never bypasses anti-bot protection."   -ForegroundColor Yellow
