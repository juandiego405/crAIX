; Instalador de crAIX (Inno Setup 6). Lo ejecuta empaquetar.bat; no hace falta abrirlo a mano.
; Instala por usuario (no pide permisos de administrador) y crea el icono en el Escritorio y en el menu Inicio.

#define AppName "crAIX"
#define AppVersion "0.3.0"
#define AppPublisher "Mineros Aluvial S.A.S. BIC - Ecosistemas y Desarrollo Tecnologico"
; empaquetar.bat pasa la carpeta real con /DDistDir=... (fuera de OneDrive)
#ifndef DistDir
  #define DistDir "..\dist"
#endif

[Setup]
AppId={{B6C1A1E4-992E-4DD3-A970-31A7FAC13EEC}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppPublisher}
AppCopyright=Autor: Juan Diego Sanchez Cardona - {#AppPublisher}
VersionInfoCompany={#AppPublisher}
DefaultDirName={localappdata}\Programs\crAIX
DefaultGroupName=crAIX
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir={#DistDir}\instalador
OutputBaseFilename=crAIX_Setup_{#AppVersion}
SetupIconFile=..\assets\craix.ico
UninstallDisplayIcon={app}\crAIX.exe
Compression=lzma2/normal
SolidCompression=no
; PyTorch con CUDA supera el limite de un solo archivo: se reparte en setup.exe + archivos .bin
DiskSpanning=yes
DiskSliceSize=max
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "desktopicon"; Description: "Crear un icono en el Escritorio"; GroupDescription: "Accesos directos:"

[Files]
Source: "{#DistDir}\crAIX\*"; DestDir: "{app}"; Excludes: "\config\*"; Flags: ignoreversion recursesubdirs createallsubdirs
; La configuracion del equipo (ajustes, especies agregadas, catalogos, plantilla SiB, linea base...) no se
; sobrescribe si ya existe: al actualizar se conservan los cambios hechos en ese PC. Tampoco se borra al desinstalar.
Source: "{#DistDir}\crAIX\config\*"; DestDir: "{app}\config"; Flags: onlyifdoesntexist uninsneveruninstall recursesubdirs createallsubdirs

[Icons]
Name: "{group}\crAIX"; Filename: "{app}\crAIX.exe"; WorkingDir: "{app}"; IconFilename: "{app}\crAIX.exe"
Name: "{group}\Leeme crAIX"; Filename: "{app}\LEEME.txt"
Name: "{autodesktop}\crAIX"; Filename: "{app}\crAIX.exe"; WorkingDir: "{app}"; IconFilename: "{app}\crAIX.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\crAIX.exe"; Description: "Abrir crAIX ahora"; Flags: nowait postinstall skipifsilent
