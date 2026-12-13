[CmdletBinding()]
param(
    [ValidateSet('rehearsal','stage')][string]$Mode = 'rehearsal',
    [string]$GeminiModel = $env:MAATU_GEMINI_MODEL,
    [switch]$OwnVoice, [switch]$CheckOnly, [switch]$SkipWarmup
)
$ErrorActionPreference = 'Stop'
$repo = Split-Path $PSScriptRoot -Parent
$appPython = Join-Path $repo '.venv\Scripts\python.exe'
if (!(Test-Path -LiteralPath $appPython -PathType Leaf)) { throw 'The Maatu application venv is missing.' }
$labVenv = Join-Path (Split-Path $repo -Parent) 'maatu-lab\.venv'
if (!$env:MAATU_ASR_PYTHON) { $env:MAATU_ASR_PYTHON = Join-Path $labVenv 'Scripts\python.exe' }
if (!$env:MAATU_RELATE_SITE) { $env:MAATU_RELATE_SITE = Join-Path $labVenv 'Lib\site-packages' }
$env:MAATU_RUNTIME = Join-Path $env:LOCALAPPDATA "Maatu\round3-$Mode"
$env:MAATU_AUDIENCE = if ($Mode -eq 'stage') { 'stage' } else { 'local' }
if (!$env:MAATU_COMPILER_SECONDS) { $env:MAATU_COMPILER_SECONDS = '240' }
$env:MAATU_GRAPH_INSPECT = '1'
$env:HF_HUB_OFFLINE = '1'
$env:HF_HUB_DISABLE_TELEMETRY = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:MAATU_ALLOW_SELF_AUDIO = if ($OwnVoice) { '1' } else { '0' }
foreach ($keyName in 'GEMINI_API_KEY','MAATU_GEMINI_KEY') {
    if (![Environment]::GetEnvironmentVariable($keyName)) {
        $userValue = [Environment]::GetEnvironmentVariable($keyName,'User')
        if ($userValue) { [Environment]::SetEnvironmentVariable($keyName,$userValue) }
    }
}
if ($GeminiModel) { $env:MAATU_GEMINI_MODEL = $GeminiModel }
$ownedOllama = $null
Push-Location -LiteralPath $repo
try {
    Write-Host "Mode $Mode. Persistent runtime $env:MAATU_RUNTIME"
    & $appPython -B -c "from app.model_settings import *; print('Gemini:', 'model and key configured' if gemini_configured() else 'missing key or invalid model setting'); print('Compiler deadline:',budget(),'seconds')"
    $localStatus = & $appPython -B -c "from app.model_settings import local_model_status; print(local_model_status())"
    if ($LASTEXITCODE -ne 0) { throw 'Model preflight failed.' }
    Write-Host "Local compiler: $localStatus"
    if ($localStatus -eq 'Ollama unavailable') { Write-Host 'Normal startup tries to start installed Ollama on loopback. You can also run ollama serve in another terminal.' }
    if ($CheckOnly) { return }
    if (Get-NetTCPConnection -LocalPort 8080 -State Listen -ErrorAction SilentlyContinue) {
        throw 'Port 8080 is in use. Stop the existing Maatu console with Ctrl+C before starting another instance.'
    }
    if (!$SkipWarmup -and $localStatus -eq 'Ollama unavailable' -and (Get-Command ollama.exe -ErrorAction SilentlyContinue)) {
        $port = if ($env:MAATU_OLLAMA_PORT) { [int]$env:MAATU_OLLAMA_PORT } else { 11434 }
        if ($port -lt 1 -or $port -gt 65535) { throw 'Invalid local Ollama port.' }
        $startInfo = New-Object System.Diagnostics.ProcessStartInfo
        $startInfo.FileName = (Get-Command ollama.exe).Source
        $startInfo.Arguments = 'serve'
        $startInfo.UseShellExecute = $false
        $startInfo.CreateNoWindow = $true
        $startInfo.EnvironmentVariables['OLLAMA_HOST'] = "127.0.0.1:$port"
        $startInfo.EnvironmentVariables['OLLAMA_NO_CLOUD'] = '1'
        $ownedOllama = [Diagnostics.Process]::Start($startInfo)
        for ($attempt=0; $attempt -lt 10; $attempt++) {
            if ($ownedOllama.HasExited) { break }
            Start-Sleep -Milliseconds 400
            $localStatus = & $appPython -B -c "from app.model_settings import local_model_status; print(local_model_status())"
            if ($localStatus -ne 'Ollama unavailable') { break }
        }
        Write-Host "Local model service: $localStatus"
    }
    $env:MAATU_WARM_LEARNER = '0'
    if (!$SkipWarmup -and $localStatus -eq 'configured' -and (Get-Command nvidia-smi -ErrorAction SilentlyContinue)) {
        $free = & nvidia-smi --query-gpu=memory.free --format=csv,noheader,nounits | Select-Object -First 1
        if ($free -match '^\s*\d+\s*$' -and [int]$free -ge 5500) {
            $env:MAATU_WARM_LEARNER = '1'
            Write-Host 'Checking the offline Whisper load, then warming Gemma.'
            & $appPython -B -c "import os, subprocess; subprocess.run([os.environ['MAATU_ASR_PYTHON'],'-B','app/whisper_worker.py','warm'],timeout=80,check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)"
            if ($LASTEXITCODE -ne 0) { Write-Warning 'Whisper load failed; check the local worker and cuBLAS.' }
            try {
                $port = if ($env:MAATU_OLLAMA_PORT) { [int]$env:MAATU_OLLAMA_PORT } else { 11434 }
                $body = @{model='gemma4:e4b';stream=$false;messages=@();keep_alive='30m';options=@{num_ctx=8192}} | ConvertTo-Json -Depth 4
                $null = Invoke-RestMethod -Uri "http://127.0.0.1:$port/api/chat" -Method Post -ContentType 'application/json' -Body $body -MaximumRedirection 0 -TimeoutSec 80
                Write-Host 'Gemma warmed. Whisper reloads in its isolated worker on demand.'
            } catch { Write-Warning 'Gemma warm-up unavailable. Manual review remains available.' }
        } else { Write-Host 'Limited free GPU memory. Using on-demand model loading.' }
    }
    Write-Host 'Opening the authorized Maatu demonstration in your browser. Use Curator or Learner in the header.'
    & $appPython -B -m app.local --demo
} finally {
    if ($ownedOllama -and !$ownedOllama.HasExited) { $ownedOllama.Kill(); $ownedOllama.WaitForExit(5000) | Out-Null }
    Pop-Location
}
