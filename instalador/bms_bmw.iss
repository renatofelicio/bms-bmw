; Instalador do BMS BMW (Inno Setup 6). Não pede administrador: instala na pasta do utilizador.
; Gerado pelo GitHub Actions: ver .github/workflows/instalador.yml
#ifndef Versao
  #define Versao "0.0.0"
#endif

[Setup]
AppId={{6E1B7A52-3C0D-4B7E-9A51-BD5E0A94C7F3}
AppName=BMS BMW
AppVersion={#Versao}
AppPublisher=renatofelicio
AppPublisherURL=https://github.com/renatofelicio/bms-bmw
DefaultDirName={localappdata}\Programs\BMS BMW
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
MinVersion=10.0
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\build\saida
OutputBaseFilename=BMS-BMW-Instalar-{#Versao}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=force
RestartApplications=no
UninstallDisplayIcon={app}\BMS BMW.exe

[Languages]
Name: "pt"; MessagesFile: "compiler:Languages\Portuguese.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
pt.ApagarDados=Apagar também o histórico e as fotos dos carros?%n%nSe responder Não, ficam guardados para uma próxima instalação.
en.ApagarDados=Also delete the history and photos of your cars?%n%nIf you answer No, they are kept for a future installation.

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\build\pasta\BMS BMW\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs
Source: "..\LICENSE"; DestDir: "{app}"; DestName: "LICENSE.txt"; Flags: ignoreversion
Source: "..\CREDITOS.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\BMS BMW"; Filename: "{app}\BMS BMW.exe"
Name: "{autodesktop}\BMS BMW"; Filename: "{app}\BMS BMW.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\BMS BMW.exe"; Description: "{cm:LaunchProgram,BMS BMW}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}\dados\janela"

[Code]
procedure CurUninstallStepChanged(Passo: TUninstallStep);
begin
  if (Passo = usPostUninstall) and DirExists(ExpandConstant('{app}\dados')) then
    if SuppressibleMsgBox(CustomMessage('ApagarDados'), mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES then
    begin
      DelTree(ExpandConstant('{app}\dados'), True, True, True);
      DelTree(ExpandConstant('{app}\perfis'), True, True, True);
      RemoveDir(ExpandConstant('{app}'));
    end;
end;
