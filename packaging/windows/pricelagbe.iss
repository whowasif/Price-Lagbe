; Inno Setup recipe for the Price Lagbe Windows installer.
; Build after PyInstaller:  ISCC.exe /DAppVersion=2.0.0 packaging\windows\pricelagbe.iss
; Output: release\PriceLagbe-Setup-<version>.exe

#ifndef AppVersion
  #define AppVersion "2.0.0"
#endif

[Setup]
AppId={{6B0C3A52-5D7E-4C55-9A8B-2E1F0B7C4D11}
AppName=Price Lagbe
AppVersion={#AppVersion}
AppPublisher=MIS Solution
AppPublisherURL=https://missolution.com.bd
DefaultDirName={autopf}\Price Lagbe
DefaultGroupName=Price Lagbe
DisableProgramGroupPage=yes
; Install for the current user only: no administrator rights needed.
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\..\release
OutputBaseFilename=PriceLagbe-Setup-{#AppVersion}
SetupIconFile=..\..\assets\icon.ico
UninstallDisplayIcon={app}\PriceLagbe.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"

[Files]
Source: "..\..\dist\PriceLagbe\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\USER-GUIDE.md"; DestDir: "{app}"; DestName: "USER-GUIDE.txt"; Flags: ignoreversion

[Icons]
Name: "{group}\Price Lagbe"; Filename: "{app}\PriceLagbe.exe"; AppUserModelID: "MISSolution.PriceLagbe"
Name: "{group}\Price Lagbe user guide"; Filename: "{app}\USER-GUIDE.txt"
Name: "{group}\Uninstall Price Lagbe"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Price Lagbe"; Filename: "{app}\PriceLagbe.exe"; Tasks: desktopicon; AppUserModelID: "MISSolution.PriceLagbe"

[Run]
Filename: "{app}\PriceLagbe.exe"; Description: "Start Price Lagbe now"; Flags: nowait postinstall skipifsilent

; Your data (%APPDATA%\PriceLagbe: runs, log, saved access key) is kept when uninstalling.
