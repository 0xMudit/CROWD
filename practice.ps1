param([switch]$Stop)
$ErrorActionPreference = 'Stop'
$previousBeta = $env:VITE_PUBLIC_PRACTICE
Push-Location $PSScriptRoot
try {
    if (!(Test-Path .env.practice)) {
        $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
        $lines = foreach ($key in 'DB_PASSWORD','JWT','WEBHOOK','CODE') {
            $bytes = New-Object byte[] 32
            $rng.GetBytes($bytes)
            "PRACTICE_$key=" + [BitConverter]::ToString($bytes).Replace('-', '')
        }
        $rng.Dispose()
        Set-Content .env.practice $lines -Encoding ascii
    }
    if ($Stop) {
        docker compose --env-file .env.practice -f compose.practice.yaml down
    } else {
        if (!(Test-Path web/node_modules)) {
            npm.cmd --prefix web ci
            if ($LASTEXITCODE) { throw 'Dependency installation failed' }
        }
        $env:VITE_PUBLIC_PRACTICE = 'true'
        npm.cmd --prefix web run build -- --outDir dist-practice
        if ($LASTEXITCODE) { throw 'Web build failed' }
        docker compose --env-file .env.practice -f compose.practice.yaml up --build -d --wait
    }
    if ($LASTEXITCODE) { throw 'Beta stack failed. Inspect Docker Compose logs.' }
    if (!$Stop) { Write-Host 'Open http://127.0.0.1:8089' }
} finally {
    $env:VITE_PUBLIC_PRACTICE = $previousBeta
    Pop-Location
}
