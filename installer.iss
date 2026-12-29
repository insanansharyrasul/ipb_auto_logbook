;Build: ISCC.exe /DAppVersion=1.2.3 installer.iss   (after pyinstaller ipb_auto_logbook.spec)

[Setup]
;Never change AppId: Windows uses it to recognise an update.
AppId={{7B0E5B0C-6E0B-4C39-9C55-3D3C8A5A41F7}
AppName=IPB Auto Logbook
AppVersion={#AppVersion}
AppPublisherURL=https://github.com/insanansharyrasul/ipb_auto_logbook
DefaultDirName={autopf}\IPB Auto Logbook
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DisableProgramGroupPage=yes
LicenseFile=LICENSE
OutputDir=.
OutputBaseFilename=IPB-Auto-Logbook-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\IPB-Auto-Logbook.exe

[InstallDelete]
;Files dropped by a newer version would otherwise stay in the bundle.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "dist\IPB-Auto-Logbook\IPB-Auto-Logbook.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "dist\IPB-Auto-Logbook\_internal\*"; DestDir: "{app}\_internal"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "data.csv"; DestDir: "{userdocs}\IPB Auto Logbook"; Flags: onlyifdoesntexist uninsneveruninstall
Source: "files\contoh-bukti-*.png"; DestDir: "{userdocs}\IPB Auto Logbook\files"; Flags: onlyifdoesntexist uninsneveruninstall

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"

[Icons]
Name: "{autoprograms}\IPB Auto Logbook"; Filename: "{app}\IPB-Auto-Logbook.exe"
Name: "{autodesktop}\IPB Auto Logbook"; Filename: "{app}\IPB-Auto-Logbook.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\IPB-Auto-Logbook.exe"; Description: "{cm:LaunchProgram,IPB Auto Logbook}"; Flags: nowait postinstall skipifsilent
