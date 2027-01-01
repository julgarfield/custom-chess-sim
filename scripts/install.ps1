# Installs Tempo, or updates it. Your games, training and sign-in are kept.
#
#   irm https://github.com/julgarfield/custom-chess-sim/releases/latest/download/install.ps1 | iex
#
# Everything goes into one folder in your user profile; no administrator rights are needed.
& {
  $ErrorActionPreference = 'Stop'
  $ProgressPreference = 'SilentlyContinue'  # the progress bar makes downloads many times slower
  [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

  $releases = if ($env:TEMPO_RELEASES) { $env:TEMPO_RELEASES } else { 'https://github.com/julgarfield/custom-chess-sim/releases' }
  $tempoHome = if ($env:TEMPO_HOME) { $env:TEMPO_HOME } else { Join-Path $env:LOCALAPPDATA 'Tempo' }
  $app = Join-Path $tempoHome 'app'
  $old = Join-Path $tempoHome 'app.old'
  $work = Join-Path $tempoHome ('.install.' + [guid]::NewGuid().ToString('N').Substring(0, 8))

  function Invoke-Tempo([string]$folder, [string[]]$options) {
    $p = Start-Process -FilePath (Join-Path $folder 'backend\.venv\Scripts\python.exe') -ArgumentList (@('-m', 'chesslab.launch') + $options) `
      -WorkingDirectory (Join-Path $folder 'backend') -WindowStyle Hidden -PassThru
    $null = $p.Handle  # keeps the exit code readable
    $p.WaitForExit()
    return $p.ExitCode -eq 0
  }
  function Move-Folder([string]$from, [string]$to) {
    # Windows can hold files for a moment after a program has closed
    for ($i = 0; ; $i++) {
      try { Move-Item -LiteralPath $from -Destination $to; return } catch { if ($i -ge 20) { throw }; Start-Sleep -Milliseconds 500 }
    }
  }

  function Get-Download([string]$url, [string]$to) {
    # A connection can die without closing. Give up on one that delivers nothing for 20 seconds, and start over.
    $ErrorActionPreference = 'Continue'  # Windows PowerShell treats curl's messages as errors
    for ($i = 1; $i -le 3; $i++) {
      & "$env:SystemRoot\System32\curl.exe" -fsSL --connect-timeout 15 --speed-limit 1000 --speed-time 20 -o $to $url
      if ($LASTEXITCODE -eq 0) { return }
      Write-Host 'The download was interrupted. Trying again...'
      Start-Sleep -Seconds 2
    }
    # Last try the Windows way, which also knows the proxy settings of this computer
    $ErrorActionPreference = 'Stop'
    try { Invoke-WebRequest -UseBasicParsing $url -OutFile $to -TimeoutSec 60 }
    catch { throw 'The download failed. Check your internet connection and try again.' }
  }

  New-Item -ItemType Directory -Force -Path $work | Out-Null
  $lock = $null
  try {
    # One install at a time. Windows releases the lock by itself if an install is cut off.
    try { $lock = [IO.File]::Open((Join-Path $tempoHome '.installing'), 'OpenOrCreate', 'ReadWrite', 'None') }
    catch { throw 'Tempo is already being installed or updated. Wait for that to finish.' }
    $file = 'tempo-windows-x64.tar.gz'
    Write-Host 'Downloading Tempo...'
    Get-Download "$releases/latest/download/$file" (Join-Path $work $file)
    Get-Download "$releases/latest/download/SHA256SUMS" (Join-Path $work 'SHA256SUMS')
    $line = Get-Content (Join-Path $work 'SHA256SUMS') | Where-Object { $_ -match "\s\*?$([regex]::Escape($file))$" }
    $got = (Get-FileHash -Algorithm SHA256 (Join-Path $work $file)).Hash
    if (-not $line -or ($line -split '\s+')[0] -ne $got) { throw 'The download was damaged. Try again.' }

    & "$env:SystemRoot\System32\tar.exe" -xzf (Join-Path $work $file) -C $work
    if ($LASTEXITCODE) { throw 'The download could not be unpacked.' }
    $new = Join-Path $work 'tempo'

    Write-Host 'Setting up...'
    # A private Python and its packages, separate from anything else on this computer.
    foreach ($v in 'VIRTUAL_ENV', 'PYTHONPATH', 'PYTHONHOME', 'UV_PROJECT_ENVIRONMENT') { Remove-Item "Env:$v" -ErrorAction SilentlyContinue }
    $env:UV_PYTHON_INSTALL_DIR = Join-Path $tempoHome 'python'
    $env:UV_CACHE_DIR = Join-Path $tempoHome 'cache'
    $env:UV_NO_CONFIG = '1'
    $env:UV_PYTHON_INSTALL_REGISTRY = '0'
    $ErrorActionPreference = 'Continue'  # Windows PowerShell treats progress text as an error
    & (Join-Path $new 'bin\uv.exe') sync --quiet --frozen --no-dev --no-install-project --managed-python --python 3.12 --project (Join-Path $new 'backend')
    $code = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    if ($code) { throw 'Setting up failed. Check your internet connection and try again.' }
    Remove-Item -Recurse -Force $env:UV_CACHE_DIR -ErrorAction SilentlyContinue

    # Switch over: stop the running copy, swap folders, start the new one. Undo that if it doesn't start.
    if (Test-Path $app) {
      if (-not (Invoke-Tempo $app @('--stop'))) { throw 'Tempo is still running. Quit it in Settings and try again.' }
      if (Test-Path $old) { Remove-Item -Recurse -Force $old }
      Move-Folder $app $old
    }
    Move-Folder $new $app
    if (-not (Invoke-Tempo $app @('--no-browser'))) {
      if (Test-Path $old) {
        Remove-Item -Recurse -Force $app
        Move-Folder $old $app
        Invoke-Tempo $app @('--no-browser') | Out-Null
        throw 'The new version did not start, so the previous one was put back.'
      }
      throw "Tempo was installed but did not start. Details are in $(Join-Path $tempoHome 'data\tempo.log')"
    }
    if (Test-Path $old) { Remove-Item -Recurse -Force $old -ErrorAction SilentlyContinue }

    $shell = New-Object -ComObject WScript.Shell
    foreach ($folder in [Environment]::GetFolderPath('Programs'), [Environment]::GetFolderPath('Desktop')) {
      if (-not $folder) { continue }
      $s = $shell.CreateShortcut((Join-Path $folder 'Tempo.lnk'))
      $s.TargetPath = Join-Path $app 'backend\.venv\Scripts\pythonw.exe'
      $s.Arguments = '-m chesslab.launch'
      $s.WorkingDirectory = Join-Path $app 'backend'
      $s.IconLocation = Join-Path $app 'packaging\tempo.ico'
      $s.Save()
    }
    # During an in-app update the page that asked for it is still open, and reloads itself.
    if (-not $env:TEMPO_UPDATE -and -not $env:TEMPO_NO_OPEN) { Invoke-Tempo $app @() | Out-Null }
    Write-Host "`nDone. Open Tempo any time from the Start menu or the desktop."
  }
  catch {
    Write-Host "`n$($_.Exception.Message)" -ForegroundColor Red
    if ($env:TEMPO_UPDATE -or $env:CI) { exit 1 }
  }
  finally {
    if ($lock) { $lock.Dispose() }
    Remove-Item -Recurse -Force $work -ErrorAction SilentlyContinue
  }
}
