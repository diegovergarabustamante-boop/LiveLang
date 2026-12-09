; Inno Setup script. Compile with build.bat (or: iscc packaging\installer.iss).
[Setup]
AppName=LiveLang
AppVersion=0.1.1
AppPublisher=LiveLang
DefaultDirName={autopf}\LiveLang
DefaultGroupName=LiveLang
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\dist
OutputBaseFilename=LiveLang-Setup
Compression=lzma2
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\LiveLang.exe
WizardStyle=modern
SetupIconFile=..\livelang\assets\icon.ico

[Files]
Source: "..\dist\LiveLang\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\LiveLang"; Filename: "{app}\LiveLang.exe"
Name: "{autodesktop}\LiveLang"; Filename: "{app}\LiveLang.exe"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[Run]
Filename: "{app}\LiveLang.exe"; Description: "Launch LiveLang"; Flags: nowait postinstall skipifsilent
; Silent installs come from the in-app updater: relaunch the app afterwards.
Filename: "{app}\LiveLang.exe"; Flags: nowait skipifnotsilent
