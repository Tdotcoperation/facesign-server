param([switch]$InstallOnly)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
Set-Location $PSScriptRoot
$runtime = Join-Path $PSScriptRoot 'runtime'
$python = Join-Path $runtime 'python.exe'
function Find-Python {
  $ErrorActionPreference = 'Continue'
  $candidates = @($python)
  $onPath = Get-Command python.exe -ErrorAction SilentlyContinue
  if ($onPath) { $candidates += $onPath.Source }
  foreach ($key in @('HKCU:\Software\Python\PythonCore\3.12\InstallPath','HKLM:\Software\Python\PythonCore\3.12\InstallPath')) {
    if (Test-Path $key) {
      $p = (Get-Item $key).GetValue('ExecutablePath')
      if ($p) { $candidates += $p }
      $p = (Get-Item $key).GetValue('')
      if ($p) { $candidates += (Join-Path $p 'python.exe') }
    }
  }
  if ($env:LOCALAPPDATA) { $candidates += (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python312\python.exe') }
  $launcher = Get-Command py.exe -ErrorAction SilentlyContinue
  if ($launcher) {
    $p = & $launcher.Source -3.12 -c 'import sys; print(sys.executable)' 2>$null
    if ($LASTEXITCODE -eq 0 -and $p) { $candidates += $p }
  }
  foreach ($candidate in $candidates) {
    if ($candidate -and (Test-Path -LiteralPath $candidate -PathType Leaf)) {
      & $candidate -c 'import sys, struct; sys.exit(0 if sys.version_info[:2]==(3,12) and struct.calcsize(chr(80))==8 else 1)' 2>$null
      if ($LASTEXITCODE -eq 0) { return $candidate }
      Write-Host "Skipping unusable Python: $candidate"
    }
  }
  return $null
}
$lockPath = Join-Path $PSScriptRoot '.bootstrap.lock'
try { $installLock = [System.IO.File]::Open($lockPath, 'OpenOrCreate', 'ReadWrite', 'None') }
catch { throw 'Installation is already running. Please wait for it to finish.' }
try {
$serverLockPath = Join-Path $PSScriptRoot 'data\server.lock'
if (Test-Path -LiteralPath $serverLockPath) {
  try { $runningCheck = [System.IO.File]::Open($serverLockPath, 'Open', 'ReadWrite', 'None'); $runningCheck.Dispose() }
  catch { throw 'Facesign is already running. Please open its system tray icon.' }
}
$base = Find-Python
if (!$base) {
  Write-Host 'Installing Python 3.12 x64...'
  $installer = Join-Path $env:TEMP ('facesign-python-' + [guid]::NewGuid() + '.exe')
  $log = Join-Path $PSScriptRoot 'python-install.log'
  try {
    Invoke-WebRequest -UseBasicParsing 'https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe' -OutFile $installer
    $sig = Get-AuthenticodeSignature $installer
    if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Subject -notmatch 'Python Software Foundation') { throw 'Python installer signature verification failed.' }
    $args = '/quiet InstallAllUsers=0 Include_pip=1 Include_launcher=1 PrependPath=0 Include_test=0 /log "' + $log + '"'
    $p = Start-Process -FilePath $installer -ArgumentList $args -WindowStyle Hidden -Wait -PassThru
    if ($p.ExitCode -notin @(0,3010)) { throw "Python installer failed: $($p.ExitCode). See $log" }
  } finally { Remove-Item $installer -ErrorAction SilentlyContinue }
  $base = Find-Python
}
if (!$base) { throw 'Python 3.12 x64 not found after installation. See python-install.log and registry installation paths.' }
Write-Host "Python detected: $base"
$venv = Join-Path $PSScriptRoot '.venv'
$exe = Join-Path $venv 'Scripts\python.exe'
if (!(Test-Path -LiteralPath $exe)) {
  & $base -m venv $venv
  if ($LASTEXITCODE -ne 0) { throw 'Virtual environment creation failed' }
}
$lockfile = Join-Path $PSScriptRoot 'requirements.lock'
$stamp = Join-Path $venv 'requirements.sha256'
$hashStream = [System.IO.File]::OpenRead($lockfile)
$hashProvider = [System.Security.Cryptography.SHA256]::Create()
try { $expected = [BitConverter]::ToString($hashProvider.ComputeHash($hashStream)).Replace('-', '') }
finally { $hashStream.Dispose(); $hashProvider.Dispose() }
if (!(Test-Path -LiteralPath $stamp) -or (Get-Content -LiteralPath $stamp -Raw).Trim() -ne $expected) {
  & $exe -m pip install --disable-pip-version-check --require-hashes -r $lockfile
  if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed' }
  Set-Content -LiteralPath $stamp -Value $expected -Encoding ascii
}
& $exe -m pip check
if ($LASTEXITCODE -ne 0) { throw 'Dependency consistency check failed' }
& $exe -m facesign.models
if ($LASTEXITCODE -ne 0) { throw 'AI model installation or integrity verification failed' }
} finally { $installLock.Dispose() }
if ($InstallOnly) { Write-Host 'Installation and model verification completed.'; exit 0 }
& $exe (Join-Path $PSScriptRoot 'launcher.py')
exit $LASTEXITCODE
