param([string]$SshHost = 'vps-razao', [string]$RemoteDir = '/home/caio/pequeno-principe')
$ErrorActionPreference = 'Stop'
if ($SshHost -notmatch '^[a-zA-Z0-9][a-zA-Z0-9._@-]*$' -or $RemoteDir -notmatch '^(/[a-zA-Z0-9_-][a-zA-Z0-9._-]*)+$' -or $RemoteDir -match '(^|/)\.\.(/|$)') { throw 'Invalid host or remote path.' }
ssh $SshHost sh "$RemoteDir/rollback.sh" $RemoteDir
if ($LASTEXITCODE -ne 0) { throw 'Rollback failed.' }
