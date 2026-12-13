# Taraz - create a consistent database backup while the app is running.
# Usage: right-click > "Run with PowerShell", or:  powershell -File scripts\backup.ps1
# Backups contain ALL local users' data: keep them private.
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)

$db = Join-Path (Get-Location) 'database\taraz.db'
$outDir = Join-Path (Get-Location) 'database\backups'
if (!(Test-Path $db)) {
  Write-Host 'Database not found. Start Taraz once first (START.bat).'
  exit 1
}
New-Item -ItemType Directory -Path $outDir -Force | Out-Null
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$out = Join-Path $outDir "taraz-backup-$stamp.db"

$py = (Get-Command py -ErrorAction SilentlyContinue)
$python = (Get-Command python -ErrorAction SilentlyContinue)
$portable = Join-Path (Get-Location) 'tools\python\python.exe'

$script = "import sqlite3,sys;c=sqlite3.connect(sys.argv[1]);c.execute('VACUUM INTO ?',(sys.argv[2],));c.close()"
if ($py) {
  & $py.Source -3 -c $script $db $out
} elseif ($python) {
  & $python.Source -c $script $db $out
} elseif (Test-Path $portable) {
  & $portable -c $script $db $out
} else {
  Write-Host 'Python not found; open the app once via START.bat first.'
  exit 1
}

if (Test-Path $out) {
  Write-Host ''
  Write-Host "Backup written: $out"
  Write-Host 'Keep this file private: it contains all local users'' data.'
} else {
  Write-Host 'Backup failed. See messages above.'
  exit 1
}
