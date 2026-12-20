$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
function New-SkiPassword {
    $b = New-Object byte[] 24
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($b) } finally { $rng.Dispose() }
    return ([BitConverter]::ToString($b)).Replace('-', '').ToLowerInvariant()
}
if (-not (Test-Path -LiteralPath '.env')) {
    @("POSTGRES_PASSWORD=$(New-SkiPassword)", "APP_PASSWORD=$(New-SkiPassword)", "WEB_PORT=8000", "DB_PORT=55432") |
        Set-Content -Path .env -Encoding Ascii
}
New-Item -ItemType Directory -Force -Path results | Out-Null
docker compose up -d --build
if ($LASTEXITCODE -ne 0) { throw 'See docker compose logs db setup app' }
$port = (Get-Content .env | Where-Object { $_ -match '^WEB_PORT=' }) -replace '^WEB_PORT=', ''
if (-not $port) { $port = '8000' }
if ($env:WEB_PORT) { $port = $env:WEB_PORT }
$address = "http://127.0.0.1:$port"
for ($i=0; $i -lt 60; $i++) {
    try {
        $health = Invoke-RestMethod -Uri "$address/health" -TimeoutSec 3
        if ($health.db_role -eq 'ski_app') {
            Write-Host "Ready $address"
            Start-Process $address
            exit 0
        }
    } catch { Start-Sleep -Seconds 2 }
}
docker compose logs --tail 30 setup app
throw 'Application did not start in time'
