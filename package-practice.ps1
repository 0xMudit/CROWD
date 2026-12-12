# Local artifacts only. No registry uploads or remote deployments.
$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
$previousMode = $env:VITE_PUBLIC_PRACTICE
try {
    $changes = git status --porcelain
    if ($LASTEXITCODE -or $changes) { throw 'Package from a clean checkout.' }
    $revision = git rev-parse HEAD
    if ($LASTEXITCODE) { throw 'Cannot resolve revision.' }
    $destination = Join-Path $PSScriptRoot "build/releases/$revision"
    New-Item -ItemType Directory -Path $destination -Force | Out-Null
    $env:VITE_PUBLIC_PRACTICE = 'true'
    npm.cmd --prefix web ci
    if ($LASTEXITCODE) { throw 'Web dependency installation failed.' }
    npm.cmd --prefix web run build -- --outDir dist-practice
    if ($LASTEXITCODE) { throw 'Web build failed.' }
    Compress-Archive -Path web/dist-practice/* -DestinationPath (Join-Path $destination 'web.zip') -Force
    docker build --build-arg 'INSTALL_TARGET=.[practice]' --label "org.opencontainers.image.revision=$revision" -t "crowd-practice:$revision" .
    if ($LASTEXITCODE) { throw 'API build failed.' }
    docker save --output (Join-Path $destination 'api.tar') "crowd-practice:$revision"
    if ($LASTEXITCODE) { throw 'API archive failed.' }
    $opsArchive = Join-Path $destination 'operations.zip'
    git archive --format=zip "--output=$opsArchive"  HEAD beta_seed.py practice.conf compose.practice.yaml docs/release.md docs/operations.md backend/migrations
    if ($LASTEXITCODE) { throw 'Operations archive failed.' }
    $files = Get-ChildItem $destination -File | Where-Object { $_.Extension -in '.tar','.zip' }
    $manifest = foreach ($file in $files) {
        @{ name = $file.Name; sha256 = (Get-FileHash -Algorithm SHA256 -LiteralPath $file.FullName).Hash }
    }
    @{ revision = $revision; mode = 'practice'; artifacts = $manifest } |
        ConvertTo-Json -Depth 4 | Set-Content (Join-Path $destination 'manifest.json') -Encoding utf8
    Write-Host "Practice package prepared at $destination"
} finally {
    $env:VITE_PUBLIC_PRACTICE = $previousMode
    Pop-Location
}
