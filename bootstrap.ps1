$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$runtime = Join-Path $PSScriptRoot 'runtime'
$python = Join-Path $runtime 'python.exe'
if (!(Test-Path $python)) {
  New-Item -ItemType Directory -Force $runtime | Out-Null
  $installer = Join-Path $env:TEMP ('facesign-python-' + [guid]::NewGuid() + '.exe')
  try {
    Invoke-WebRequest -UseBasicParsing 'https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe' -OutFile $installer
    $sig = Get-AuthenticodeSignature $installer
    if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Subject -notmatch 'Python Software Foundation') { throw 'Python installer signature verification failed.' }
    $p = Start-Process $installer -ArgumentList "/quiet InstallAllUsers=0 TargetDir=`"$runtime`" Include_pip=1 Include_launcher=0 PrependPath=0 Include_test=0" -Wait -PassThru
    if ($p.ExitCode -ne 0) { throw "Python installer failed: $($p.ExitCode)" }
  } finally { Remove-Item $installer -ErrorAction SilentlyContinue }
}
if (!(Test-Path $python)) { throw 'Python runtime unavailable' }
& $python -m pip install --disable-pip-version-check -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed' }
& $python launcher.py
exit $LASTEXITCODE
