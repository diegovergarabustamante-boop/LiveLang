; Inno Setup script. Compile with build.bat (or: iscc packaging\installer.iss).
[Setup]
AppName=LiveLang
AppVersion=0.1.5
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
; Tells Explorer to refresh icons at the end of the install (picks up a changed app icon).
ChangesAssociations=yes

[InstallDelete]
; Start every install/update from a clean runtime folder: no files of an older (or half-finished) install
; mixed with the new ones. Settings, cache and models live in %APPDATA%\LiveLang and are not touched.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\LiveLang\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
; Icons point at the .ico file (not the exe): a new icon path makes Windows read it fresh instead of
; showing the old icon it cached for LiveLang.exe after an update.
Name: "{group}\LiveLang"; Filename: "{app}\LiveLang.exe"; IconFilename: "{app}\_internal\livelang\assets\icon.ico"
Name: "{autodesktop}\LiveLang"; Filename: "{app}\LiveLang.exe"; IconFilename: "{app}\_internal\livelang\assets\icon.ico"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[Run]
Filename: "{app}\LiveLang.exe"; Description: "Launch LiveLang"; Flags: nowait postinstall skipifsilent
; Silent installs come from the in-app updater: relaunch the app afterwards.
Filename: "{app}\LiveLang.exe"; Flags: nowait skipifnotsilent

[Code]
// The in-app updater starts this installer and then closes LiveLang, which can take a few seconds
// (stopping capture/OCR threads). Wait for it to exit (the app holds this mutex while running) so no
// file is replaced while it is still loaded. After 30 s, Inno's own "close applications" step takes over.
function InitializeSetup(): Boolean;
var
  Waited: Integer;
begin
  Waited := 0;
  while CheckForMutexes('LiveLang.Running') and (Waited < 60) do
  begin
    Sleep(500);
    Waited := Waited + 1;
  end;
  Result := True;
end;
