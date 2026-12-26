# Optional dependency. Use the runtime that launches MiniSkydive.
param([string]$Python = "$PSScriptRoot/../.venv/Scripts/python.exe")
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$prefix = & $Python -I -c 'import sys; print(sys.prefix)'
if ($LASTEXITCODE -or !$prefix) { throw 'Python runtime not found' }
$dest = Join-Path $prefix 'browser-host'
New-Item -Type Directory -Force $dest | Out-Null
Copy-Item "$PSScriptRoot/../plugin/windows-skills/playwright/package*.json" $dest
Push-Location $dest
try {
    npm.cmd ci --ignore-scripts --no-audit --no-fund
    if ($LASTEXITCODE) { throw 'Playwright MCP installation failed' }
} finally { Pop-Location }
