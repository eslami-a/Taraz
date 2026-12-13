# Taraz - portable Python bootstrap for Windows (first run only).
# Downloads the official 64-bit embedded Python distribution into tools\python
# and enables site-packages-free stdlib operation (Taraz has no pip deps).
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$version = '3.12.8'
$dir = Join-Path (Get-Location) 'tools\python'
$zip = Join-Path (Get-Location) 'tools\python.zip'

if (Test-Path (Join-Path $dir 'python.exe')) {
  Write-Host 'Portable Python already present.'
  exit 0
}

Write-Host "Downloading portable Python $version (about 25 MB, one time)..."
New-Item -ItemType Directory -Path (Join-Path (Get-Location) 'tools') -Force | Out-Null
$url = "https://www.python.org/ftp/python/$version/python-$version-embed-amd64.zip"

# Prefer the local proxy (v2rayN mixed port); fall back to a direct download.
$proxy = 'http://127.0.0.1:10808'
try {
  Invoke-WebRequest -Uri $url -OutFile $zip -UseBasicParsing -Proxy $proxy -TimeoutSec 120
} catch {
  Write-Host 'Proxy download failed; trying direct download...'
  Invoke-WebRequest -Uri $url -OutFile $zip -UseBasicParsing -TimeoutSec 120
}

Expand-Archive -Path $zip -DestinationPath $dir -Force
Remove-Item $zip -Force

# The embedded distribution ships a ._pth file that disables site & stdlib paths.
$pth = Get-ChildItem $dir -Filter 'python*._pth' | Select-Object -First 1
if ($pth) {
  $lines = Get-Content $pth.FullName
  if ($lines -notmatch 'import site') {
    Add-Content $pth.FullName "`r`nimport site"
  }
}

Write-Host 'Portable Python ready at tools\python\python.exe'
