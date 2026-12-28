; Makes Konvert-Setup.exe. Run through tools/build.py, which passes the version.

[Setup]
AppId={{7C1B0B5E-3E57-4B1C-9C7B-2F0E8D6A4C91}
AppName=Konvert
AppVersion={#Version}
AppVerName=Konvert {#Version}
AppPublisher=Talha Khattak
AppPublisherURL=https://github.com/TalhaKhattakk/konvert
VersionInfoVersion={#Version}
DefaultDirName={autopf}\Konvert
DisableProgramGroupPage=yes
DisableDirPage=auto
; Installs for the current user, so no administrator password is needed.
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
SourceDir=..
OutputDir=dist
OutputBaseFilename=Konvert-Setup
SetupIconFile=konvert\assets\konvert.ico
UninstallDisplayIcon={app}\Konvert.exe
UninstallDisplayName=Konvert
WizardStyle=modern dynamic
Compression=lzma2/max
SolidCompression=yes
LZMAUseSeparateProcess=yes
LZMANumBlockThreads=4
CloseApplications=no

[Tasks]
Name: contextmenu; Description: "Add ""Convert with Konvert"" to the right-click menu"; Flags: checkedonce
Name: desktopicon; Description: "Add a shortcut to the desktop"; Flags: unchecked

[InstallDelete]
; Clear the previous version's libraries so old ones never mix with new ones.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "dist\Konvert\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs

[Icons]
Name: "{autoprograms}\Konvert"; Filename: "{app}\Konvert.exe"; AppUserModelID: "Konvert.Konvert"
Name: "{autodesktop}\Konvert"; Filename: "{app}\Konvert.exe"; AppUserModelID: "Konvert.Konvert"; Tasks: desktopicon

[Run]
Filename: "{app}\Konvert.exe"; Parameters: "--install-menu"; Tasks: contextmenu; StatusMsg: "Adding the right-click menu..."
Filename: "{app}\Konvert.exe"; Description: "Open Konvert"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{app}\Konvert.exe"; Parameters: "--clean-up"; RunOnceId: "CleanUp"

[Code]
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
begin
  { Close a running copy before replacing it. }
  if FileExists(ExpandConstant('{app}\Konvert.exe')) then
    Exec(ExpandConstant('{app}\Konvert.exe'), '--quit', '', SW_HIDE, ewWaitUntilTerminated, Code);
  Result := '';
end;
