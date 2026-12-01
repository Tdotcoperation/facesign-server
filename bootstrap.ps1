$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$runtime = Join-Path $PSScriptRoot 'runtime'
$python = Join-Path $runtime 'python.exe'
function Find-Python {
  $ErrorActionPreference = 'Continue'
  $candidates = @($python)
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
    $p = Start-Process -FilePath $installer -ArgumentList $args -Wait -PassThru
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
& $exe -m pip install --disable-pip-version-check -r (Join-Path $PSScriptRoot 'requirements.txt')
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed' }
& $exe (Join-Path $PSScriptRoot 'launcher.py')
exit $LASTEXITCODE
