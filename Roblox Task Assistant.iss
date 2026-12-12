#define MyAppName "Radiant Task Assistant"
#ifndef MyAppVersion
  #define MyAppVersion "0.6.10"
#endif
#define MyAppExeName "Roblox Task Assistant.exe"

[Setup]
AppId={{8E6AF05C-254A-4E15-928C-574B4E7A8F11}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
DefaultDirName={localappdata}\Programs\Roblox Task Assistant
DefaultGroupName={#MyAppName}
OutputDir=dist
OutputBaseFilename=Radiant Task Assistant Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest

[Files]
Source: "dist\Roblox Task Assistant\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional icons:"; Flags: unchecked

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch {#MyAppName}"; Flags: nowait postinstall skipifsilent
