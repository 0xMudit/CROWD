param([switch]$Stop)
$ErrorActionPreference = 'Stop'
$previousBeta = $env:VITE_PRIVATE_BETA
Push-Location $PSScriptRoot
try {
    if (!(Test-Path .env.beta)) {
        $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
        $lines = foreach ($key in 'DB_PASSWORD','JWT','WEBHOOK','CODE') {
            $bytes = New-Object byte[] 32
            $rng.GetBytes($bytes)
            "BETA_$key=" + [BitConverter]::ToString($bytes).Replace('-', '')
        }
        $rng.Dispose()
        Set-Content .env.beta $lines -Encoding ascii
    }
    if ($Stop) {
        docker compose --env-file .env.beta -f compose.beta.yaml down
    } else {
        if (!(Test-Path web/node_modules)) {
            npm.cmd --prefix web ci
            if ($LASTEXITCODE) { throw 'Dependency installation failed' }
        }
        $env:VITE_PRIVATE_BETA = 'true'
        npm.cmd --prefix web run build
        if ($LASTEXITCODE) { throw 'Web build failed' }
        docker compose --env-file .env.beta -f compose.beta.yaml up --build -d --wait
    }
    if ($LASTEXITCODE) { throw 'Beta stack failed. Inspect Docker Compose logs.' }
    if (!$Stop) {
        if (!(Test-Path .beta-studio)) {
            Set-Content .beta-studio ([Guid]::NewGuid().ToString('N') + '!Aa7') -Encoding ascii
        }
        $env:STUDIO_PASSWORD = Get-Content .beta-studio
        try {
            Get-Content -Raw beta_seed.py | docker compose --env-file .env.beta -f compose.beta.yaml exec -T -e STUDIO_PASSWORD api python -
        } finally {
            Remove-Item Env:STUDIO_PASSWORD -ErrorAction SilentlyContinue
        }
        if ($LASTEXITCODE) { throw 'Could not create practice listings' }
        Write-Host 'Open http://127.0.0.1:8088'
    }
} finally {
    $env:VITE_PRIVATE_BETA = $previousBeta
    Pop-Location
}
