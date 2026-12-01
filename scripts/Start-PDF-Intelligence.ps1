param([switch]$Stop, [switch]$CheckOnly, [switch]$NoBrowser,
      [ValidateRange(1024,65535)][int]$Port = 8000)
$ErrorActionPreference = 'Stop'
$ProjectRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$Runtime = Join-Path $ProjectRoot '.runtime'
$StateFile = Join-Path $Runtime "processes-$Port.json"
$Python = Join-Path $ProjectRoot '.venv\Scripts\python.exe'
$AppUrl = "http://127.0.0.1:$Port"
$Hasher = [Security.Cryptography.SHA256]::Create()
$ProjectKey = ([BitConverter]::ToString($Hasher.ComputeHash([Text.Encoding]::UTF8.GetBytes($ProjectRoot)))).Replace('-', '')
$Hasher.Dispose()
$LaunchMutex = New-Object Threading.Mutex($false, "Local\PDFIntelligence-$ProjectKey")
$HasMutex = $false
. (Join-Path $PSScriptRoot 'Process-State.ps1')

function Read-State {
    if (Test-Path -LiteralPath $StateFile) {
        return @(ConvertTo-OwnedProcessRecords (Get-Content -LiteralPath $StateFile -Raw | ConvertFrom-Json))
    }
    return @()
}

function Register-Owned($Process, $Service) {
    $Process.Refresh()
    $Owned = @(Read-State) + @([PSCustomObject]@{
        Id = $Process.Id; Started = $Process.StartTime.ToUniversalTime().Ticks.ToString()
        Executable = $Process.Path; Service = $Service
    })
    ConvertTo-Json -InputObject @($Owned) | Set-Content -LiteralPath $StateFile -Encoding UTF8
}

function Get-Json($Url) {
    try { return Invoke-RestMethod -Uri $Url -TimeoutSec 8 } catch { return $null }
}

function Test-Listener($Port) {
    $Socket = New-Object Net.Sockets.TcpClient
    try { $Socket.Connect('127.0.0.1', $Port); return $true }
    catch { return $false }
    finally { $Socket.Dispose() }
}

function Wait-Service($Url, $Name, $Attempts = 60) {
    for ($Attempt = 0; $Attempt -lt $Attempts; $Attempt++) {
        $Result = Get-Json $Url
        if ($null -ne $Result) { return $Result }
        Start-Sleep -Milliseconds 1000
    }
    throw "$Name did not become healthy. Check logs in $Runtime."
}

try {
    try { $HasMutex = $LaunchMutex.WaitOne(0) }
    catch [Threading.AbandonedMutexException] { $HasMutex = $true }
    if (!$HasMutex) { throw 'Another launcher is busy. Wait for it to finish, then retry.' }
    if ($Stop) {
        foreach ($Owned in @(Read-State)) {
            $Process = Get-Process -Id $Owned.Id -ErrorAction SilentlyContinue
            if ($null -ne $Process -and
                $Process.StartTime.ToUniversalTime().Ticks.ToString() -eq $Owned.Started -and
                $Process.Path -eq $Owned.Executable) {
                Stop-Process -Id $Process.Id
                Write-Host "Stopped launcher-owned $($Owned.Service)."
            }
        }
        if (Test-Path -LiteralPath $StateFile) { Remove-Item -LiteralPath $StateFile }
        Write-Host 'Other processes were left running.'
        exit 0
    }
    if (!(Test-Path -LiteralPath $Python)) {
        throw 'Virtual environment missing. Follow SETUP.md to create .venv and install requirements.'
    }
    & $Python -c 'import fastapi, uvicorn, requests, httpx, multipart, pydantic, chromadb, langchain_text_splitters, pymupdf' 2>&1 | Out-Host
    if ($LASTEXITCODE -ne 0) { throw 'Python dependencies unavailable. Follow SETUP.md; do not delete existing storage.' }
    if (!(Test-Path -LiteralPath $Runtime)) { New-Item -ItemType Directory -Path $Runtime | Out-Null }

    $Tags = Get-Json 'http://127.0.0.1:11434/api/tags'
    if ($null -eq $Tags) {
        if ($CheckOnly) { throw 'Ollama is not running.' }
        if (Test-Listener 11434) { throw 'Port 11434 is occupied by an unresponsive service. Resolve the conflict manually.' }
        $OllamaCommand = Get-Command ollama.exe -ErrorAction SilentlyContinue
        $OllamaPath = if ($OllamaCommand) { $OllamaCommand.Source } else { Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama.exe' }
        if (!(Test-Path -LiteralPath $OllamaPath)) { throw 'Ollama was not found. Install Ollama, then follow SETUP.md.' }
        $Process = Start-Process -FilePath $OllamaPath -ArgumentList 'serve' -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $Runtime 'ollama.log') -RedirectStandardError (Join-Path $Runtime 'ollama-error.log')
        Register-Owned $Process 'Ollama'
        $Tags = Wait-Service 'http://127.0.0.1:11434/api/tags' 'Ollama'
    }
    foreach ($Model in @('qwen2.5:3b', 'nomic-embed-text:latest')) {
        if ($Model -notin @($Tags.models | ForEach-Object { $_.name })) {
            throw "Required model missing: $Model. Install it explicitly with: ollama pull $Model"
        }
    }
    Write-Host 'Python, Ollama and both required models are available.'
    $Index = Join-Path $ProjectRoot 'frontend\dist\index.html'
    $Stale = !(Test-Path -LiteralPath $Index)
    if (!$Stale) {
        $BuildTime = (Get-Item -LiteralPath $Index).LastWriteTimeUtc
        $Inputs = @(Get-ChildItem -LiteralPath (Join-Path $ProjectRoot 'frontend\src') -Recurse -File) +
                  @(Get-ChildItem -LiteralPath (Join-Path $ProjectRoot 'frontend\public') -Recurse -File) +
                  @(Get-Item -LiteralPath (Join-Path $ProjectRoot 'frontend\index.html'), (Join-Path $ProjectRoot 'frontend\package-lock.json'), (Join-Path $ProjectRoot 'frontend\vite.config.js'))
        $Stale = @($Inputs | Where-Object { $_.LastWriteTimeUtc -gt $BuildTime }).Count -gt 0
    }
    if ($Stale) {
        if ($CheckOnly) { throw 'Frontend build is missing or outdated. Run npm run build in frontend.' }
        if (!(Get-Command npm.cmd -ErrorAction SilentlyContinue)) { throw 'Node.js/npm is required to build the frontend. Follow SETUP.md.' }
        Push-Location (Join-Path $ProjectRoot 'frontend')
        try {
            & npm.cmd run build
            if ($LASTEXITCODE -ne 0) { throw 'Frontend build failed. Run npm ci in frontend and retry.' }
        } finally { Pop-Location }
    }
    $Health = Get-Json "$AppUrl/api/health"
    if ($null -ne $Health -and ($Health.application -ne 'PDF Intelligence' -or $Health.version -ne '0.4.0')) {
        throw "Port $Port contains another or older backend. Stop it manually, then retry."
    }
    if ($null -eq $Health) {
        if (Test-Listener $Port) { throw "Port $Port is occupied. Stop the conflicting service manually." }
        if ($CheckOnly) { Write-Host 'Ready to start. Backend is currently stopped.'; exit 0 }
        $Arguments = @('-m', 'uvicorn', 'main:app', '--app-dir', ('"' + (Join-Path $ProjectRoot 'backend') + '"'), '--host', '127.0.0.1', '--port', "$Port")
        $Process = Start-Process -FilePath $Python -ArgumentList $Arguments -WorkingDirectory $ProjectRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $Runtime "backend-$Port.log") -RedirectStandardError (Join-Path $Runtime "backend-$Port-error.log")
        Register-Owned $Process 'backend'
        $Health = Wait-Service "$AppUrl/api/health" 'Backend'
    } else { Write-Host 'Reusing the existing PDF Intelligence backend.' }
    if ($Health.application -ne 'PDF Intelligence' -or $Health.ollama -ne 'connected') { throw 'Backend health check failed.' }
    $Page = Invoke-WebRequest -Uri $AppUrl -UseBasicParsing -TimeoutSec 10
    if ($Page.Headers['Content-Type'] -notmatch 'text/html') { throw 'Backend is not serving the built frontend. Restart the backend manually.' }
    Write-Host "PDF Intelligence is ready at $AppUrl"
    if (!$NoBrowser -and !$CheckOnly) { Start-Process $AppUrl }
} catch {
    Write-Host "Startup failed: $($_.Exception.Message)" -ForegroundColor Red
    Write-Host 'See SETUP.md and .runtime logs. Use Stop-PDF-Intelligence.cmd to stop only launcher-owned services.'
    exit 1
} finally {
    if ($HasMutex) { $LaunchMutex.ReleaseMutex() }
    $LaunchMutex.Dispose()
}
