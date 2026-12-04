$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $RepoRoot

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

$VenvPython = Join-Path $RepoRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    Write-Host "Creating virtual environment in .venv..."
    & $Exe @PrefixArgs -m venv .venv
}

Write-Host "Installing yt-intel-mcp runtime dependencies..."
& $VenvPython -m pip install --upgrade pip --quiet
& $VenvPython -m pip install -e . --quiet

Write-Host ""
& $VenvPython -m yt_intel_mcp setup @args
exit $LASTEXITCODE
