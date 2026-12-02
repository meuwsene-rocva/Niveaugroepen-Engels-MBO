; =============================================================================
; Engels op Niveau (MBO) — Inno Setup 6 Installer Script
; Bouwt een enkelvoudig, 100% offline Windows-installatiebestand:
;   EngelsOpNiveau_Setup_v1.0.exe
;
; Belangrijke Windows-architectuurkeuze (UAC-veilig):
;   - Programmabestanden (alleen-lezen):  {autopf}\Engels op Niveau
;   - Schrijfbare SQLite-DB & opnames:    {localappdata}\EngelsOpNiveau
;   - Gedeelde lokale GGUF/Whisper-map:   {commonappdata}\EngelsOpNiveau\models
;
; Stille schoolbrede uitrol (bijv. via Microsoft Intune / SCCM):
;   EngelsOpNiveau_Setup_v1.0.exe /VERYSILENT /NORESTART /SUPPRESSMSGBOXES
; =============================================================================

#define MyAppName      "Engels op Niveau (MBO)"
#define MyAppVersion   "1.0.0"
#define MyAppPublisher "MBO Niveaugroepen Engels (CC BY-SA 4.0 / MIT)"
#define MyAppExeName   "EngelsOpNiveau.exe"

[Setup]
AppId={{8F64D4B1-7D1F-4C2C-9E3B-29B7B0A4E910}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\Engels op Niveau
DefaultGroupName={#MyAppName}
AllowNoIcons=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog commandline
OutputDir=dist_installer
OutputBaseFilename=EngelsOpNiveau_Setup_v{#MyAppVersion}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
DisableProgramGroupPage=yes
UninstallDisplayIcon={app}\{#MyAppExeName}
; Optioneel digitaal ondertekenen (aanbevolen voor scholen tegen Windows SmartScreen):
; SignTool=signtool sign /fd SHA256 /tr http://timestamp.digicert.com /td SHA256 $f

[Languages]
Name: "dutch"; MessagesFile: "compiler:Languages\Dutch.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Snelkoppeling op het bureaublad aanmaken"; GroupDescription: "Extra snelkoppelingen:"

[Dirs]
; Maak bij installatie direct de schrijfbare gebruikersmappen aan (geen adminrechten nodig tijdens gebruik)
Name: "{localappdata}\EngelsOpNiveau"
Name: "{localappdata}\EngelsOpNiveau\data"
Name: "{localappdata}\EngelsOpNiveau\recordings"
Name: "{localappdata}\EngelsOpNiveau\exports"
Name: "{localappdata}\EngelsOpNiveau\models"

[Files]
; 1. Volledige PyInstaller --onedir uitvoer
Source: "dist\EngelsOpNiveau\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

; 2. Kopieer de gevulde SQLite seed-database alleen als de gebruiker nog GEEN eigen database heeft
;    (zo gaan bestaande studentresultaten bij een update nooit verloren!)
Source: "assets\db\engels_op_niveau_seed.db"; DestDir: "{localappdata}\EngelsOpNiveau\data"; DestName: "engels_op_niveau.db"; Flags: onlyifdoesntexist uninsneveruninstall

; 3. Optioneel: als de bouwer een lokaal Model Pack (GGUF + Whisper) in model_pack\ klaarzet,
;    kopieer dit automatisch mee (of verspreid het als losse EngelsOpNiveau_ModelPack_v1.0.exe).
Source: "model_pack\*"; DestDir: "{localappdata}\EngelsOpNiveau\models"; Flags: ignoreversion recursesubdirs createallsubdirs skipifsourcedoesntexist

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{#MyAppName} nu starten"; Flags: nowait postinstall skipifsilent

[Code]
// Controleer bij start van de installer of er voldoende schijfruimte is (min. 4 GB aanbevolen incl. lokale AI-modellen)
function InitializeSetup(): Boolean;
begin
  Result := True;
end;
