$ErrorActionPreference='Stop'
function RefreshPath {
  $env:Path=[Environment]::GetEnvironmentVariable('Path','Machine')+';'+[Environment]::GetEnvironmentVariable('Path','User')
}
function FindApp($name,$extra) {
  $cmd=Get-Command $name -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
  if ($cmd) {return $cmd.Source}
  foreach ($path in $extra) {if ($path -and (Test-Path -LiteralPath $path -PathType Leaf)) {return $path}}
}
function InstallApp($id) {
  if (!(Get-Command winget.exe -ErrorAction SilentlyContinue)) {throw 'WinGet fehlt. Bitte App-Installer im Microsoft Store installieren oder aktualisieren.'}
  Write-Host ('Installiere '+$id+' mit WinGet ...')
  & winget.exe install --id $id --exact --source winget --accept-package-agreements --accept-source-agreements
  if ($LASTEXITCODE -ne 0) {throw ('WinGet-Fehler bei '+$id+' Code '+$LASTEXITCODE)}
  RefreshPath
}
function EnsureApp($name,$id,$extra) {
  $found=FindApp $name $extra
  if (!$found) {InstallApp $id | Out-Host; $found=FindApp $name $extra}
  if (!$found) {throw ($name+' fehlt nach Installation. Windows neu anmelden und EXE erneut starten.')}
  return $found
}
try {
  Add-Type -AssemblyName System.Windows.Forms
  $sourceDir=Split-Path -Parent $env:SNAP_CLEANER_EXE
  if ($env:SC_CHILD -eq $env:SNAP_CLEANER_EXE -and $env:SC_DATA) { $sourceDir=$env:SC_DATA }
  $desktop=[Environment]::GetFolderPath('DesktopDirectory')
  if (!$desktop) {throw 'Windows-Desktop nicht gefunden.'}
  $base=Join-Path $desktop 'Snap Cleaner'
  $homeDir=Join-Path $base 'Programm\V37'
  [IO.Directory]::CreateDirectory($homeDir) | Out-Null
  $env:SC_SOURCE=$sourceDir
  $env:SC_DATA=$base
  $installed=Join-Path $base 'SnapCleanerV37.exe'
  $env:SC_INSTALLED=$installed
  if ($installed -ne $env:SNAP_CLEANER_EXE) {
    if (!(Test-Path -LiteralPath $installed)) {
      [IO.File]::Copy($env:SNAP_CLEANER_EXE,$installed,$false)
    } elseif ((Get-FileHash -LiteralPath $installed).Hash -ne (Get-FileHash -LiteralPath $env:SNAP_CLEANER_EXE).Hash) {
      throw ('Andere Datei mit gleichem Namen vorhanden: '+$installed)
    }
  }
  Write-Host ('Installationsordner: '+$base)
  Set-Location -LiteralPath $homeDir
  if (!(Test-Path -LiteralPath (Join-Path $homeDir 'venv'))) {
    if ([System.Windows.Forms.MessageBox]::Show('Fehlende Komponenten werden mit WinGet installiert: scrcpy, ADB, Tesseract, Python 3.12. Fortfahren?','Snap Cleaner V37','YesNo','Question') -ne 'Yes') {exit 1}
  }
  Write-Host 'Snap Cleaner V37 - Windows x64'
  Write-Host 'Fehlende Komponenten werden installiert: scrcpy, ADB, Tesseract OCR, Python 3.12 und lokale Python-Pakete.'
  $mirror=EnsureApp 'scrcpy.exe' 'Genymobile.scrcpy' @((Join-Path $base 'scrcpy.exe'))
  $adb=EnsureApp 'adb.exe' 'Google.PlatformTools' @((Join-Path (Split-Path $mirror) 'adb.exe'),(Join-Path $base 'adb.exe'))
  $env:ADB=$adb
  $env:TESSERACT_CMD=EnsureApp 'tesseract.exe' 'UB-Mannheim.TesseractOCR' @((Join-Path $env:ProgramFiles 'Tesseract-OCR\tesseract.exe'),(Join-Path $env:LOCALAPPDATA 'Programs\Tesseract-OCR\tesseract.exe'))
  $langs=& $env:TESSERACT_CMD --list-langs
  if ($langs -notcontains 'eng') {throw 'Tesseract-Sprachdaten eng fehlen. Bitte bei der Tesseract-Installation English auswaehlen.'}
  $venv=Join-Path $homeDir 'venv'
  $python=Join-Path $venv 'Scripts\python.exe'
  if (!(Test-Path -LiteralPath $python)) {
    $paths=@((Join-Path $env:LOCALAPPDATA 'Programs\Python\Python312\python.exe'),(Join-Path $env:ProgramFiles 'Python312\python.exe'))
    $py=$paths | Where-Object {Test-Path -LiteralPath $_} | Select-Object -First 1
    if (!$py) {
      InstallApp 'Python.Python.3.12'
      $py=$paths | Where-Object {Test-Path -LiteralPath $_} | Select-Object -First 1
    }
    if ($py) {& $py -I -m venv $venv} else {& py.exe -3.12 -I -m venv $venv}
    if ($LASTEXITCODE -ne 0) {throw 'Python 3.12 konnte keine lokale Umgebung erstellen.'}
  }
  $check='import tkinter, PIL.Image, numpy, pyautogui, pyperclip, pygetwindow, pyscreeze'
  if (Test-Path -LiteralPath (Join-Path $venv 'Lib\site-packages\pyautogui')) { & $python -I -c $check; $needsPackages=($LASTEXITCODE -ne 0) } else { $needsPackages=$true }
  if ($needsPackages) {
    & $python -I -m pip install --isolated --index-url https://pypi.org/simple Pillow numpy PyAutoGUI pyperclip PyGetWindow PyScreeze
    if ($LASTEXITCODE -ne 0) {throw 'Python-Pakete konnten nicht installiert werden.'}
    & $python -I -c $check
    if ($LASTEXITCODE -ne 0) {throw 'Python-Paketpruefung fehlgeschlagen.'}
  }
  $app=Join-Path $homeDir 'snap_cleaner.py'
  $bytes=[IO.File]::ReadAllBytes($env:SNAP_CLEANER_EXE)
  $data=New-Object byte[] APP_SIZE
  [Array]::Copy($bytes,$bytes.Length-$data.Length,$data,0,$data.Length)
  [IO.File]::WriteAllBytes($app,$data)
  $env:SC_MIRROR=$mirror
  $updater=Join-Path $homeDir 'updater.py'
  $scriptData=New-Object byte[] UP_SIZE
  [Array]::Copy($bytes,$bytes.Length-$data.Length-$scriptData.Length,$scriptData,0,$scriptData.Length)
  [IO.File]::WriteAllBytes($updater,$scriptData)
  $pythonw=Join-Path $venv 'Scripts\pythonw.exe'
  $p=Start-Process -FilePath $pythonw -ArgumentList ('-I '+[char]34+$updater+[char]34) -Wait -PassThru -WindowStyle Hidden
  if ($p.ExitCode -ne 0) {throw 'Snap Cleaner wurde mit Fehler beendet.'}
  exit 0
} catch {
  Add-Type -AssemblyName System.Windows.Forms
  [System.Windows.Forms.MessageBox]::Show($_.Exception.Message,'Snap Cleaner V37') | Out-Null
  exit 1
}
