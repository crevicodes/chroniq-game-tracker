; The installer. build.py runs this with Inno Setup.

[Setup]
AppId={{5B0E8A52-6C0B-4C1D-9C55-0B7C2B1D3A77}
AppName=ChronIQ
AppVersion={#Version}
AppPublisher=crevicodes
AppPublisherURL=https://github.com/crevicodes/chroniq-game-tracker
; Installs for the current user only, so Windows doesn't ask for an administrator.
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\ChronIQ
DisableProgramGroupPage=yes
; Asks you to close ChronIQ first if it's recording.
AppMutex=ChroniqTracker
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
SetupIconFile=..\build\chroniq.ico
UninstallDisplayIcon={app}\ChronIQ.exe
WizardStyle=modern
Compression=lzma2/max
SolidCompression=yes
OutputDir=..\dist
OutputBaseFilename=ChronIQ-Setup-{#Version}

[Messages]
SetupAppRunningError=ChronIQ is still running.%n%nRight-click its icon next to the clock and choose Quit, then click OK to continue.
UninstallAppRunningError=ChronIQ is still running.%n%nRight-click its icon next to the clock and choose Quit, then click OK to continue.

[Tasks]
Name: desktop; Description: "Add a desktop shortcut"; Flags: unchecked

[InstallDelete]
; Clears out the previous version's files when updating.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\build\program\ChronIQ\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
Source: "..\LICENSE"; DestDir: "{app}"; DestName: "licence.txt"; Flags: ignoreversion
Source: "third-party.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\ChronIQ"; Filename: "{app}\ChronIQ.exe"; AppUserModelID: "Chroniq"
Name: "{autodesktop}\ChronIQ"; Filename: "{app}\ChronIQ.exe"; AppUserModelID: "Chroniq"; Tasks: desktop

[Registry]
; Turns off "Start with Windows" when uninstalling. Recorded time is kept.
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueName: "Chroniq"; ValueType: none; Flags: uninsdeletevalue dontcreatekey

[Run]
Filename: "{app}\ChronIQ.exe"; Description: "Open ChronIQ"; Flags: nowait postinstall skipifsilent
