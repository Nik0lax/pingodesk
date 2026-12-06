; Instalador do Pingo Desk (Inno Setup 6).
; Gere com:  .venv\Scripts\python.exe installer\build.py
; (o build.py empacota o PingoDesk.exe antes e passa a versão em /DAppVersion)

#ifndef AppVersion
  #define AppVersion "1.2.0"
#endif
#define AppName  "PingoDesk"
#define AppTitle "Pingo Desk"
#define AppExe   "PingoDesk.exe"
; Nomes antigos do produto: instalações deles são migradas para o Pingo Desk.
#define LegacyName "MacDock"
#define PreviousName "PingoDock"
#define PreviousTitle "Pingo Dock"

[Setup]
; Mesmo AppId do MacDock: instalar o Pingo Desk atualiza aquela instalação
; (em vez de deixar dois programas em "Aplicativos instalados").
AppId={{8C1E6F2B-4C1A-4E7E-9E1D-2B6B8E3A9F41}
AppName={#AppTitle}
AppVersion={#AppVersion}
AppVerName={#AppTitle} {#AppVersion}
VersionInfoVersion={#AppVersion}
AppPublisher=Pingo
; Instala só para o usuário atual: não precisa de administrador.
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\{#AppName}
; Não reaproveita a pasta antiga (...\Programs\MacDock); ela é removida abaixo.
UsePreviousAppDir=no
DisableProgramGroupPage=yes
DisableDirPage=auto
OutputDir=..\dist
OutputBaseFilename=PingoDesk-Setup-{#AppVersion}
SetupIconFile=pingodesk.ico
; Mostra a licença (uso não comercial) para o usuário aceitar antes de instalar.
LicenseFile=..\LICENSE
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppTitle}
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
; Fecha o dock se ele estiver aberto durante a instalação/atualização.
CloseApplications=force
RestartApplications=no

[Languages]
Name: "pt"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "startup"; Description: "Iniciar o Pingo Desk junto com o Windows"
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[InstallDelete]
; Restos do MacDock (nome antigo). A configuração em %APPDATA%\MacDock fica:
; o Pingo Desk copia de lá na primeira vez que abre.
Type: filesandordirs; Name: "{localappdata}\Programs\{#LegacyName}"
Type: files; Name: "{autoprograms}\{#LegacyName}.lnk"
Type: files; Name: "{autodesktop}\{#LegacyName}.lnk"
; Pingo Dock (nome até a 1.4.14): o programa e os atalhos saem. Os dados em
; %APPDATA%\PingoDock ficam, e o Pingo Desk copia de lá na primeira vez que abre,
; junto com a entrada de "Iniciar com o Windows".
Type: filesandordirs; Name: "{localappdata}\Programs\{#PreviousName}"
Type: files; Name: "{autoprograms}\{#PreviousTitle}.lnk"
Type: files; Name: "{autodesktop}\{#PreviousTitle}.lnk"

[Files]
Source: "..\build\dist\PingoDesk\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppTitle}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppTitle}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Registry]
; Mesmo valor que a opção "Iniciar com o Windows" do menu do dock usa.
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "{#AppName}"; ValueData: """{app}\{#AppExe}"""; Flags: uninsdeletevalue; Tasks: startup
; Na desinstalação, remove o valor mesmo que tenha sido ligado depois pelo menu do dock.
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "{#AppName}"; Flags: uninsdeletevalue

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppTitle}}"; Flags: nowait postinstall skipifsilent
; Atualização disparada pelo próprio dock (/UPDATE, modo silencioso): reabre o dock no fim.
Filename: "{app}\{#AppExe}"; Flags: nowait; Check: IsUpdate

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/f /im {#AppExe}"; Flags: runhidden; RunOnceId: "StopPingoDesk"

[UninstallDelete]
; As configurações, a agenda, as notas e a pasta backups (%APPDATA%\PingoDesk)
; ficam, para uma reinstalação manter tudo; só os registros de diagnóstico saem.
Type: files; Name: "{userappdata}\{#AppName}\dock.log"
Type: files; Name: "{userappdata}\{#AppName}\dock.log.1"
Type: files; Name: "{userappdata}\{#AppName}\crash.log"

[Code]
function IsUpdate: Boolean;
var
  I: Integer;
begin
  Result := False;
  for I := 1 to ParamCount do
    if CompareText(ParamStr(I), '/UPDATE') = 0 then
      Result := True;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ResultCode: Integer;
begin
  { Garante que nenhuma cópia do dock (nem do MacDock antigo) esteja segurando arquivos. }
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/f /im {#AppExe}', '', SW_HIDE,
       ewWaitUntilTerminated, ResultCode);
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/f /im {#PreviousName}.exe', '', SW_HIDE,
       ewWaitUntilTerminated, ResultCode);
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/f /im {#LegacyName}.exe', '', SW_HIDE,
       ewWaitUntilTerminated, ResultCode);
  Sleep(500); { Permite que o processo auxiliar restaure a barra e encerre. }
  Result := '';
end;
