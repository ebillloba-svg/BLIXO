; Inno Setup script for the BSAXO Windows installer.
; Build after PyInstaller:  iscc /DAppVersion=0.1.0 packaging\installer.iss

#ifndef AppVersion
  #define AppVersion "0.1.0"
#endif

[Setup]
AppId={{6C1B3B9E-4E0B-4C7E-9B0A-6B2F3B5A1D11}
AppName=BSAXO
AppVersion={#AppVersion}
AppPublisher=BSAXO contributors
AppPublisherURL=https://github.com/ebillloba-svg/BLIXO
DefaultDirName={autopf}\BSAXO
DefaultGroupName=BSAXO
UninstallDisplayIcon={app}\BSAXO.exe
OutputDir=..\dist
OutputBaseFilename=BSAXO-{#AppVersion}-setup
SetupIconFile=bsaxo.ico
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
Name: "assoc"; Description: "Open .bsx project files with BSAXO"; GroupDescription: "File types:"

[Files]
Source: "..\dist\BSAXO\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\BSAXO"; Filename: "{app}\BSAXO.exe"
Name: "{group}\Uninstall BSAXO"; Filename: "{uninstallexe}"
Name: "{autodesktop}\BSAXO"; Filename: "{app}\BSAXO.exe"; Tasks: desktopicon

[Registry]
Root: HKA; Subkey: "Software\Classes\.bsx"; ValueType: string; ValueName: ""; ValueData: "BSAXO.Project"; Flags: uninsdeletevalue; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\BSAXO.Project"; ValueType: string; ValueName: ""; ValueData: "BSAXO project"; Flags: uninsdeletekey; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\BSAXO.Project\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\BSAXO.exe,0"; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\BSAXO.Project\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\BSAXO.exe"" ""%1"""; Tasks: assoc

[Run]
Filename: "{app}\BSAXO.exe"; Description: "{cm:LaunchProgram,BSAXO}"; Flags: nowait postinstall skipifsilent
