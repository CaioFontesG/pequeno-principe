param(
    [string]$SshHost = 'vps-razao',
    [string]$RemoteDir = '/home/caio/pequeno-principe',
    [ValidateSet('ghcr', 'ssh')][string]$Transport = 'ghcr'
)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)
if ($SshHost -notmatch '^[a-zA-Z0-9][a-zA-Z0-9._@-]*$' -or $RemoteDir -notmatch '^(/[a-zA-Z0-9_-][a-zA-Z0-9._-]*)+$' -or $RemoteDir -match '(^|/)\.\.(/|$)') { throw 'Invalid host or remote path.' }
foreach ($tool in @('docker', 'git', 'ssh', 'scp')) { if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) { throw "Missing tool: $tool" } }
if (-not (Test-Path -LiteralPath '.env' -PathType Leaf)) { throw 'Missing .env.' }
$tokenLine = Get-Content -LiteralPath '.env' | Where-Object { $_ -match '^\s*DISCORD_TOKEN\s*=\s*\S+' } | Select-Object -Last 1
if (-not $tokenLine -or $tokenLine -match '^\s*DISCORD_TOKEN\s*=\s*["'']?\s*["'']?\s*(#.*)?$') { throw 'DISCORD_TOKEN is empty.' }
# Windows PowerShell 5.1 treats redirected native stderr as an error record.
$oldPreference = $ErrorActionPreference
try {
    $ErrorActionPreference = 'Continue'
    docker info 2>&1 | Out-Null
    $dockerExit = $LASTEXITCODE
} finally { $ErrorActionPreference = $oldPreference }
if ($dockerExit -ne 0) { throw 'Docker Desktop is unavailable.' }
$dirty = git status --porcelain
if ($LASTEXITCODE -ne 0) { throw 'Cannot inspect git status.' }
if ($dirty) { throw 'Commit or remove working tree changes before deploying so the image tag identifies its source.' }
$tag = (git rev-parse --short=12 HEAD).Trim()
if ($LASTEXITCODE -ne 0 -or $tag -notmatch '^[0-9a-f]{7,40}$') { throw 'Cannot determine git revision.' }
$localTar = Join-Path ([System.IO.Path]::GetTempPath()) ("pequeno-principe-" + [guid]::NewGuid().ToString('N') + '.tar')
$localGzip = "$localTar.gz"
$remoteTar = "$RemoteDir/image-$tag.tar.gz"
try {
    $env:BUILDX_NO_DEFAULT_ATTESTATIONS = '1'
    docker build --platform linux/amd64 --provenance=false -t "ghcr.io/caiofontesg/pequeno-principe:$tag" -t 'ghcr.io/caiofontesg/pequeno-principe:latest' .
    if ($LASTEXITCODE -ne 0) { throw 'Docker build failed.' }
    if ($Transport -eq 'ghcr') {
        foreach ($imageTag in @($tag, 'latest')) {
            docker push "ghcr.io/caiofontesg/pequeno-principe:$imageTag"
            if ($LASTEXITCODE -ne 0) { throw "Falha ao enviar a imagem. Confira login e permissões. Execute:`ngh auth refresh -s write:packages`ngh auth token | docker login ghcr.io -u CaioFontesG --password-stdin" }
        }
    } else {
    docker save -o $localTar "ghcr.io/caiofontesg/pequeno-principe:$tag" 'ghcr.io/caiofontesg/pequeno-principe:latest'
    if ($LASTEXITCODE -ne 0) { throw 'Docker save failed.' }
    $inputFile = [IO.File]::OpenRead($localTar)
    try {
        $outputFile = [IO.File]::Create($localGzip)
        try {
            $gzip = New-Object IO.Compression.GZipStream($outputFile, [IO.Compression.CompressionMode]::Compress)
            try { $inputFile.CopyTo($gzip) } finally { $gzip.Dispose() }
        } finally { $outputFile.Dispose() }
    } finally { $inputFile.Dispose() }
    Write-Host ("Imagem compactada: {0:N2} MiB" -f ((Get-Item -LiteralPath $localGzip).Length / 1MB))
    }
    ssh $SshHost mkdir -p $RemoteDir
    if ($LASTEXITCODE -ne 0) { throw 'Remote directory creation failed.' }
    scp scripts/remote/setup.sh "${SshHost}:$RemoteDir/setup.sh"
    if ($LASTEXITCODE -ne 0) { throw 'Setup transfer failed.' }
    ssh $SshHost sh "$RemoteDir/setup.sh" $RemoteDir
    if ($LASTEXITCODE -ne 0) { throw 'Remote directory protection failed.' }
    foreach ($file in @('deploy.sh', 'rollback.sh', 'logs.sh', 'cleanup.sh')) {
        scp "scripts/remote/$file" "${SshHost}:$RemoteDir/$file"
        if ($LASTEXITCODE -ne 0) { throw "Script transfer failed: $file" }
    }
    foreach ($file in @('docker-compose.yml', 'docker-compose.cookies.yml')) {
        scp $file "${SshHost}:$RemoteDir/$file"
        if ($LASTEXITCODE -ne 0) { throw "Compose transfer failed: $file" }
    }
    if ($Transport -eq 'ssh') {
        scp $localGzip "${SshHost}:$remoteTar"
        if ($LASTEXITCODE -ne 0) { throw 'Image transfer failed.' }
    }
    scp .env "${SshHost}:$RemoteDir/.env.new"
    if ($LASTEXITCODE -ne 0) { throw 'Environment transfer failed.' }
    $cookies = 'no'
    if (Test-Path -LiteralPath 'cookies.txt' -PathType Leaf) {
        scp cookies.txt "${SshHost}:$RemoteDir/cookies.new"
        if ($LASTEXITCODE -ne 0) { throw 'Cookies transfer failed.' }
        $cookies = 'yes'
    }
    ssh $SshHost sh "$RemoteDir/deploy.sh" $RemoteDir $tag $cookies $Transport
    if ($LASTEXITCODE -ne 0) { throw 'Remote deploy failed.' }
} finally {
    Remove-Item -LiteralPath $localTar, $localGzip -Force -ErrorAction SilentlyContinue
    ssh $SshHost sh "$RemoteDir/cleanup.sh" $RemoteDir $tag
    if ($LASTEXITCODE -ne 0) { Write-Warning 'Remote temporary file cleanup failed.' }
}
