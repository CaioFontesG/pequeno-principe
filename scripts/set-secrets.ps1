[CmdletBinding()]
param(
    [string]$SshHost = 'vps-razao',
    [string]$RemoteDir = '/home/caio/pequeno-principe',
    [string[]]$Keys,
    [switch]$IncludeDiscordToken,
    [switch]$NoRestart,
    [switch]$WhatIf,
    [Parameter(DontShow)] [string]$SshExecutable = 'ssh'
)
$ErrorActionPreference = 'Stop'
if ($SshHost -notmatch '^[a-zA-Z0-9][a-zA-Z0-9._@-]*$' -or $RemoteDir -notmatch '^(/[a-zA-Z0-9_-][a-zA-Z0-9._-]*)+$' -or $RemoteDir -match '(^|/)\.\.(/|$)') { throw 'Host ou diretorio invalido.' }
$allowed = @('RIOT_TFT_API_KEY', 'RIOT_LOL_API_KEY', 'OPENXBL_API_KEY')
if ($IncludeDiscordToken) { $allowed += 'DISCORD_TOKEN' }
if ($Keys) {
    foreach ($key in $Keys) { if ($key -cnotin $allowed) { throw 'Chave nao permitida.' } }
    $Keys = @($Keys | Select-Object -Unique)
} elseif ($WhatIf) { $Keys = $allowed }
else {
    $Keys = @($allowed | Where-Object { (Read-Host "Atualizar $_? (s/N)") -match '^[sS]$' })
}
if ($WhatIf) {
    Write-Host ('Atualizaria: ' + ($Keys -join ', '))
    if (-not $NoRestart) { Write-Host 'Recriaria somente o bot e verificaria seu estado.' }
    return
}
if (-not $Keys.Count) { Write-Host 'Nenhuma chave selecionada.'; return }
$payload = New-Object System.Text.StringBuilder
foreach ($key in $Keys) {
    $secure = Read-Host "Valor de $key" -AsSecureString
    $bstr = [IntPtr]::Zero
    $value = $null
    try {
        $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
        $value = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr)
        if ([string]::IsNullOrEmpty($value) -or $value.IndexOfAny([char[]]"`r`n`0") -ge 0) { throw 'Valor vazio ou com caracteres de controle nao permitido.' }
        if ($key -eq 'DISCORD_TOKEN') { Write-Host 'DISCORD_TOKEN nao e validado.' }
        else {
            $url = switch ($key) {
                'RIOT_TFT_API_KEY' { 'https://br1.api.riotgames.com/tft/league/v1/challenger' }
                'RIOT_LOL_API_KEY' { 'https://br1.api.riotgames.com/lol/league/v4/challengerleagues/by-queue/RANKED_SOLO_5x5' }
                'OPENXBL_API_KEY' { 'https://api.xbl.io/v2/account' }
            }
            $header = if ($key -eq 'OPENXBL_API_KEY') { 'X-Authorization' } else { 'X-Riot-Token' }
            $status = 0
            $request = $null
            try {
                $request = [Net.HttpWebRequest]::Create($url)
                $request.Method = 'GET'; $request.Timeout = 15000; $request.AllowAutoRedirect = $false
                $request.Headers.Add($header, $value)
                $response = $request.GetResponse(); $status = [int]$response.StatusCode; $response.Dispose()
            } catch [Net.WebException] {
                if ($_.Exception.Response) { $status = [int]$_.Exception.Response.StatusCode; $_.Exception.Response.Dispose() }
            } catch { $status = 0 }
            finally { if ($request) { $request.Headers.Remove($header) } }
            if ($status -lt 200 -or $status -ge 300) {
                $meaning = switch ($status) { 401 { 'chave desconhecida ou ainda propagando' } 403 { 'jogo errado para a chave' } 429 { 'limite de requisicoes' } 0 { 'falha de rede' } default { 'falha na validacao' } }
                Write-Host "Validacao falhou: status $status ($meaning)."
                if ((Read-Host 'Gravar mesmo assim? (s/N)') -notmatch '^[sS]$') { continue }
            } else { Write-Host "$key validada." }
        }
        [void]$payload.Append($key).Append('=').Append($value).Append("`n")
    } finally {
        if ($bstr -ne [IntPtr]::Zero) { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr) }
        $value = $null; $secure.Dispose()
    }
}
if ($payload.Length -eq 0) { Write-Host 'Nenhuma chave para gravar.'; return }
$script = [IO.File]::ReadAllBytes((Join-Path $PSScriptRoot 'remote/set-secrets.sh'))
$encoded = [Convert]::ToBase64String($script)
$restart = if ($NoRestart) { 'no' } else { 'yes' }
$command = 'eval "$(printf %s ' + $encoded + ' | base64 -d)"'
$info = New-Object Diagnostics.ProcessStartInfo
$command = $command.Replace('"', '\"')
$info.FileName = $SshExecutable; $info.Arguments = "$SshHost sh -c '$command' -- $RemoteDir $restart"
$info.UseShellExecute = $false; $info.RedirectStandardInput = $true
$process = [Diagnostics.Process]::Start($info)
try {
    $bytes = (New-Object Text.UTF8Encoding($false)).GetBytes($payload.ToString())
    $process.StandardInput.BaseStream.Write($bytes, 0, $bytes.Length)
    $process.StandardInput.Close(); $process.WaitForExit()
    if ($process.ExitCode -ne 0) { throw 'Falha na atualizacao remota.' }
} finally { if ($bytes) { [Array]::Clear($bytes, 0, $bytes.Length) }; [void]$payload.Clear(); $process.Dispose() }
