param(
    [string]$SshHost = 'vps-razao',
    [string]$RemoteDir = '/home/caio/pequeno-principe',
    [switch]$Pause, [switch]$Resume, [switch]$Status, [switch]$Log
)
$ErrorActionPreference = 'Stop'
if ($SshHost -notmatch '^[a-zA-Z0-9][a-zA-Z0-9._@-]*$' -or $RemoteDir -notmatch '^(/[a-zA-Z0-9_-][a-zA-Z0-9._-]*)+$' -or $RemoteDir -match '(^|/)\.\.(/|$)') { throw 'Invalid host or path.' }
$actions = @(@($Pause, $Resume, $Status, $Log) | Where-Object { $_ })
if ($actions.Count -gt 1) { throw 'Choose only one action.' }
if ($Pause -or $Resume -or $Status) {
    $action = if ($Pause) { 'pause' } elseif ($Resume) { 'resume' } else { 'status' }
    ssh $SshHost sh "$RemoteDir/watch.sh" $action
} elseif ($Log) {
    ssh $SshHost tail -n 100 "$RemoteDir/watch.log"
} else {
    $root = Split-Path $PSScriptRoot -Parent
    $stage = "$RemoteDir/.watch-install"
    ssh $SshHost mkdir -p $stage
    if ($LASTEXITCODE -ne 0) { throw 'Cannot create staging directory.' }
    foreach ($file in @('install-watch.sh', 'watch.sh', 'rollback.sh', 'logs.sh')) {
        scp "$root/scripts/remote/$file" "${SshHost}:$stage/$file"
        if ($LASTEXITCODE -ne 0) { throw "Transfer failed: $file" }
    }
    scp "$root/docker-compose.yml" "${SshHost}:$stage/docker-compose.yml"
    if ($LASTEXITCODE -ne 0) { throw 'Compose transfer failed.' }
    ssh $SshHost sh "$stage/install-watch.sh" $RemoteDir
}
if ($LASTEXITCODE -ne 0) { throw 'Remote command failed.' }
