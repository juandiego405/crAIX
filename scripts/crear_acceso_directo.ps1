# crAIX - Crea los accesos directos en el Escritorio y en el menu Inicio.
# Se ejecuta solo desde instalar.bat o con doble clic en crear_acceso_directo.bat.
$ErrorActionPreference = 'Stop'

$root   = Split-Path -Parent $PSScriptRoot
$icon   = Join-Path $root 'assets\craix.ico'
# Sin ventana de consola: pythonw.exe abre crAIX en segundo plano y solo se ve el navegador.
# (crAIX.bat sigue disponible para abrirlo con consola y ver los mensajes.)
$pyw    = Join-Path $root '.venv\Scripts\pythonw.exe'
$launch = Join-Path $root 'scripts\crAIX.pyw'
$bat    = Join-Path $root 'crAIX.bat'

if ((Test-Path $pyw) -and (Test-Path $launch)) {
    $target = $pyw; $arguments = '"' + $launch + '"'; $style = 1
} elseif (Test-Path $bat) {
    $target = $bat; $arguments = ''; $style = 7
} else {
    throw "No se encontro crAIX en $root (ejecute instalar.bat)"
}

$shell  = New-Object -ComObject WScript.Shell
$places = @(
    [Environment]::GetFolderPath('Desktop'),   # respeta el Escritorio redirigido a OneDrive
    [Environment]::GetFolderPath('Programs')    # menu Inicio: aparece al buscar "crAIX"
)

foreach ($dir in $places) {
    if (-not $dir) { continue }
    $lnk = $shell.CreateShortcut((Join-Path $dir 'crAIX.lnk'))
    $lnk.TargetPath       = $target
    $lnk.Arguments        = $arguments
    $lnk.WorkingDirectory = $root
    $lnk.IconLocation     = "$icon,0"
    $lnk.WindowStyle      = $style
    $lnk.Description      = 'crAIX - Camaras trampa con IA (Mineros)'
    $lnk.Save()
    Write-Host "[OK] Acceso directo creado en: $dir"
}
