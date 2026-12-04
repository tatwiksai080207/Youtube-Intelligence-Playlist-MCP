$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $RepoRoot

$ForwardedArgs = @()
$WantsHelp = $false
foreach ($item in $args) {
    if ($item -is [System.Array]) {
        $value = ($item -join ",")
    } else {
        $value = "$item"
    }
    if ($value -eq "-h" -or $value -eq "--help") {
        $WantsHelp = $true
    }
    $ForwardedArgs += $value
}

$VenvPython = Join-Path $RepoRoot ".venv\Scripts\python.exe"

if ($WantsHelp) {
    if (Test-Path $VenvPython) {
        try {
            & $VenvPython -c "import yt_intel_mcp" 2>$null
            if ($LASTEXITCODE -eq 0) {
                & $VenvPython -m yt_intel_mcp setup @ForwardedArgs
                exit $LASTEXITCODE
            }
        } catch {
            # Fall back to standalone usage text when .venv is incomplete.
        }
    }
    Write-Output @"
Usage: powershell -ExecutionPolicy Bypass -File .\setup.ps1 [OPTIONS]

Create or reuse .venv, install yt-intel-mcp runtime dependencies, sign in to
Google / YouTube, and configure MCP host apps (or print manual setup details).

Options passed to yt-intel-mcp setup:
  -h, --help                 Show this help message and exit
  --host TARGETS             Configure specific host(s), repeatable or comma-separated:
                             antigravity, claude-desktop, cursor, vscode, all, none
  --no-configure, --print-config
                             Never edit AI app configs; print JSON and CLI snippets
  --skip-login               Skip Google OAuth browser sign in
  --readonly                 Request read-only YouTube scope (no playlist creation)
  --provider {live,fixture}  Set YT_INTEL_PROVIDER in generated configs (default: live)
  --data-dir PATH            Store OAuth tokens and SQLite state in a custom folder
  --client-secret PATH       Path to downloaded Google client_secret_*.json file
  --server-name NAME         Customize MCP server key name (default: yt-intel)
  --no-browser               Add YT_INTEL_NO_BROWSER=1 to config and print auth URL
  -y, --yes                  Accept defaults automatically without prompts
"@
    exit 0
}

function Test-PythonCandidate {
    param(
        [string]$Executable,
        [string[]]$PrefixArgs = @()
    )
    try {
        $probe = & $Executable @PrefixArgs -c "import sys, venv; print(1 if sys.version_info >= (3, 11) else 0)" 2>$null
        return ($LASTEXITCODE -eq 0 -and "$probe".Trim() -eq "1")
    } catch {
        return $false
    }
}

function Find-ValidPython {
    foreach ($cmdName in @("python", "py", "python3")) {
        $matches = @(Get-Command $cmdName -All -ErrorAction SilentlyContinue)
        foreach ($match in $matches) {
            $exe = $match.Source
            if (-not $exe) { continue }
            $prefix = if ($cmdName -eq "py") { @("-3") } else { @() }
            if (Test-PythonCandidate -Executable $exe -PrefixArgs $prefix) {
                return ,(@($exe) + $prefix)
            }
        }
    }

    $localBin = Join-Path $env:LOCALAPPDATA "Python\bin\python.exe"
    if ((Test-Path $localBin) -and (Test-PythonCandidate -Executable $localBin)) {
        return ,@($localBin)
    }
    return $null
}

$PyCmd = Find-ValidPython
if (-not $PyCmd) {
    Write-Host "Python 3.11 or newer was not found on PATH." -ForegroundColor Red
    Write-Host "Install Python from https://www.python.org/downloads/ (check 'Add python.exe to PATH'), then re-run setup.ps1."
    exit 1
}

$Exe = $PyCmd[0]
$PrefixArgs = @()
if ($PyCmd.Count -gt 1) {
    $PrefixArgs = $PyCmd[1..($PyCmd.Count - 1)]
}

if (-not (Test-Path $VenvPython)) {
    Write-Host "Creating virtual environment in .venv..."
    & $Exe @PrefixArgs -m venv .venv
}

Write-Host "Installing yt-intel-mcp runtime dependencies..."
& $VenvPython -m pip install --upgrade pip --quiet
& $VenvPython -m pip install -e . --quiet

Write-Host ""
& $VenvPython -m yt_intel_mcp setup @ForwardedArgs
exit $LASTEXITCODE
