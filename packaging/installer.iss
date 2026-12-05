; Inno Setup script for the Blixo Windows installer.
; Build after PyInstaller:  iscc /DAppVersion=0.2.0 packaging\installer.iss

#ifndef AppVersion
  #define AppVersion "0.2.0"
#endif

[Setup]
AppId={{6C1B3B9E-4E0B-4C7E-9B0A-6B2F3B5A1D11}
AppName=Blixo
AppVersion={#AppVersion}
AppPublisher=Blixo contributors
AppPublisherURL=https://github.com/ebillloba-svg/BLIXO
DefaultDirName={autopf}\Blixo
DefaultGroupName=Blixo
UninstallDisplayIcon={app}\Blixo.exe
OutputDir=..\dist
OutputBaseFilename=Blixo-{#AppVersion}-setup
SetupIconFile=blixo.ico
Compression=lzma2/max
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequiredOverridesAllowed=dialog
ChangesAssociations=yes
LicenseFile=..\LICENSE
WizardStyle=modern

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "assoc"; Description: "Open .blx project files with Blixo"; GroupDescription: "File types:"

[Files]
Source: "..\dist\Blixo\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Blixo"; Filename: "{app}\Blixo.exe"
Name: "{group}\Uninstall Blixo"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Blixo"; Filename: "{app}\Blixo.exe"; Tasks: desktopicon

[Registry]
Root: HKA; Subkey: "Software\Classes\.blx"; ValueType: string; ValueName: ""; ValueData: "Blixo.Project"; Flags: uninsdeletevalue; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\Blixo.Project"; ValueType: string; ValueName: ""; ValueData: "Blixo project"; Flags: uninsdeletekey; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\Blixo.Project\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\Blixo.exe,0"; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\Blixo.Project\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\Blixo.exe"" ""%1"""; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\.bwr"; ValueType: string; ValueName: ""; ValueData: "Blixo.WindowReport"; Flags: uninsdeletevalue; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\Blixo.WindowReport"; ValueType: string; ValueName: ""; ValueData: "Blixo window report"; Flags: uninsdeletekey; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\Blixo.WindowReport\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\Blixo.exe,0"; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\Blixo.WindowReport\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\Blixo.exe"" ""%1"""; Tasks: assoc

[Run]
Filename: "{app}\Blixo.exe"; Description: "{cm:LaunchProgram,Blixo}"; Flags: nowait postinstall skipifsilent
