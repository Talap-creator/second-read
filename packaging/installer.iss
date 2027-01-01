; Inno Setup script for the Second Read Windows installer.
; Build after PyInstaller:  ISCC packaging\installer.iss   (from the repository root)
; Installs for the current user only (no administrator rights needed), adds Start menu and optional desktop
; shortcuts, and an uninstaller. Models and downloads live in %LOCALAPPDATA%\SecondRead and are removed on
; uninstall only if the user agrees.

#ifndef AppVersion
  #define AppVersion "0.1.0"
#endif

[Setup]
AppId={{6F1E3C52-9B0A-4E6B-9D7C-5E2A1B8C4D30}
AppName=Second Read
AppVersion={#AppVersion}
AppPublisher=Second Read (open source, MIT)
AppPublisherURL=https://github.com/Talap-creator/second-read
AppSupportURL=https://github.com/Talap-creator/second-read/issues
DefaultDirName={localappdata}\Programs\Second Read
DefaultGroupName=Second Read
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=SecondRead-Setup-{#AppVersion}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
LicenseFile=..\LICENSE
UninstallDisplayName=Second Read

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"

[Files]
Source: "..\dist\SecondRead\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Second Read"; Filename: "{app}\SecondRead.exe"; Comment: "Check a draft against its sources"
Name: "{group}\Uninstall Second Read"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Second Read"; Filename: "{app}\SecondRead.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\SecondRead.exe"; Description: "Start Second Read now"; Flags: nowait postinstall skipifsilent

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataDir: String;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    DataDir := ExpandConstant('{localappdata}\SecondRead');
    if DirExists(DataDir) then
      if MsgBox('Also delete the downloaded models in ' + DataDir + '? (No drafts or sources are stored there.)',
                mbConfirmation, MB_YESNO) = IDYES then
        DelTree(DataDir, True, True, True);
  end;
end;
