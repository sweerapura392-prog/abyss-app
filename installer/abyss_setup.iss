; Inno Setup 6 script.
;   ISCC installer\abyss_setup.iss          -> Abyss-Setup-1.0.0.exe       (normal, small)
;   ISCC /DWITHAI installer\abyss_setup.iss -> Abyss-AI-Setup-1.0.0.exe    (bundles the AI engine + model)
; Prerequisite: installer\build.py has produced dist\Abyss\Abyss.exe (the AI build also needs dist\Abyss\ai).
#define AppName "Abyss"
#define AppVersion "1.0.0"
#define AppPublisher "NEXUS: NYRO"
#ifdef WITHAI
  #define OutName "Abyss-AI-Setup-" + AppVersion
#else
  #define OutName "Abyss-Setup-" + AppVersion
#endif

[Setup]
AppId={{B7C1E0D4-5A3F-4E8B-9C21-ABY55F00D001}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\dist_installer
OutputBaseFilename={#OutName}
SetupIconFile=..\assets\icons\abyss.ico
UninstallDisplayIcon={app}\Abyss.exe
UninstallDisplayName={#AppName}
#ifdef WITHAI
Compression=lzma2/normal
#else
Compression=lzma2/max
#endif
SolidCompression=yes
DiskSpanning=no
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; GroupDescription: "Shortcuts:"
Name: "autostart"; Description: "Start Abyss when Windows starts"; GroupDescription: "Options:"; Flags: unchecked

[Files]
Source: "..\dist\Abyss\*"; DestDir: "{app}"; Excludes: "ai\*"; Flags: ignoreversion recursesubdirs createallsubdirs
#ifdef WITHAI
; model files are already compressed, so store them as-is (much faster build and install)
Source: "..\dist\Abyss\ai\models\*"; DestDir: "{app}\ai\models"; Flags: ignoreversion recursesubdirs createallsubdirs nocompression
Source: "..\dist\Abyss\ai\*"; DestDir: "{app}\ai"; Excludes: "models\*"; Flags: ignoreversion recursesubdirs createallsubdirs
#endif

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\Abyss.exe"
Name: "{autoprograms}\Uninstall {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\Abyss.exe"; Tasks: desktopicon

[Registry]
; same value name the app's own "Start with Windows" switch uses, so the two stay in sync
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "ProjectAbyss"; \
  ValueData: """{app}\Abyss.exe"""; Flags: uninsdeletevalue; Tasks: autostart

[UninstallDelete]
Type: filesandordirs; Name: "{app}\ai"

[Run]
Filename: "{app}\Abyss.exe"; Description: "Launch Abyss now"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/F /T /IM Abyss.exe"; Flags: runhidden; RunOnceId: "KillAbyss"

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usPostUninstall then
  begin
    { always remove the autostart entry, even if it was enabled from inside the app }
    RegDeleteValue(HKEY_CURRENT_USER, 'Software\Microsoft\Windows\CurrentVersion\Run', 'ProjectAbyss');
    if MsgBox('Also delete Abyss''s saved data (settings, memories, logs)?' + #13#10 +
              'Choose No to keep it in case you reinstall later.',
              mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
      DelTree(ExpandConstant('{userappdata}\Abyss'), True, True, True);
  end;
end;
