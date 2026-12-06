; ==============================================================================
; QStack — Script d'installateur Windows (Inno Setup 6)
; Emballe la sortie PyInstaller (dist\QStack ou dist\QStack.exe) dans un
; assistant d'installation complet en français :
;   - Choix du dossier de destination
;   - Raccourci Bureau (cochable, activé par défaut) + Menu Démarrer
;   - Association des fichiers projet .qst avec l'icône QStack
;   - Désinstallateur complet
;
; Compilation manuelle :
;   iscc /DMyAppVersion=1.2.0 installer_windows.iss
; ==============================================================================

#ifndef MyAppVersion
  #define MyAppVersion "1.2.0"
#endif

#ifndef MyOneFile
  #define MyOneFile "0"
#endif

#ifndef MySourceDir
  #if MyOneFile == "1"
    #define MySourceDir "dist"
  #else
    #define MySourceDir "dist\QStack"
  #endif
#endif

#ifndef MyOutputDir
  #define MyOutputDir "dist"
#endif

#ifndef MyIconFile
  #define MyIconFile "qstack.ico"
#endif

#define MyAppName "QStack"
#define MyAppPublisher "QStack"
#define MyAppExeName "QStack.exe"
#define MyAssocName "Projet QStack"
#define MyAssocExt ".qst"
#define MyAssocKey "QStack.Project"

[Setup]
AppId={{B7D54E1C-8A92-4C61-9F3B-4E2A7D9B3C12}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableDirPage=no
DisableProgramGroupPage=yes
AllowNoIcons=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
ChangesAssociations=yes
OutputDir={#MyOutputDir}
OutputBaseFilename=QStack-Setup-{#MyAppVersion}-x64
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
#if FileExists(MyIconFile)
SetupIconFile={#MyIconFile}
#endif
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName} {#MyAppVersion}
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "french"; MessagesFile: "compiler:Languages\French.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Créer un raccourci sur le bureau"; GroupDescription: "Raccourcis supplémentaires :"
Name: "assoc_qst"; Description: "Associer les fichiers projet QStack (.qst) à {#MyAppName}"; GroupDescription: "Intégration Windows :"

[Files]
#if MyOneFile == "1"
Source: "{#MySourceDir}\{#MyAppExeName}"; DestDir: "{app}"; Flags: ignoreversion
#else
Source: "{#MySourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
#endif
#if FileExists("README.md")
Source: "README.md"; DestDir: "{app}"; Flags: ignoreversion
#endif

[Icons]
Name: "{autoprograms}\{#MyAppName}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Comment: "Régie Spectacle Hybride (Cue List + Dashboard OpenGL)"
Name: "{autoprograms}\{#MyAppName}\Désinstaller {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Comment: "Régie Spectacle Hybride QStack"; Tasks: desktopicon

[Registry]
; Association des fichiers .qst (compatible installation utilisateur ET administrateur via HKA)
Root: HKA; Subkey: "Software\Classes\{#MyAssocExt}"; ValueType: string; ValueName: ""; ValueData: "{#MyAssocKey}"; Flags: uninsdeletevalue; Tasks: assoc_qst
Root: HKA; Subkey: "Software\Classes\{#MyAssocExt}\OpenWithProgids"; ValueType: string; ValueName: "{#MyAssocKey}"; ValueData: ""; Flags: uninsdeletevalue; Tasks: assoc_qst
Root: HKA; Subkey: "Software\Classes\{#MyAssocKey}"; ValueType: string; ValueName: ""; ValueData: "{#MyAssocName} ({#MyAssocExt})"; Flags: uninsdeletekey; Tasks: assoc_qst
Root: HKA; Subkey: "Software\Classes\{#MyAssocKey}\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\{#MyAppExeName},0"; Tasks: assoc_qst
Root: HKA; Subkey: "Software\Classes\{#MyAssocKey}\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#MyAppExeName}"" ""%1"""; Tasks: assoc_qst

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Lancer {#MyAppName} à la fin de l'installation"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: files; Name: "{app}\qstack.ico"
Type: filesandordirs; Name: "{app}\__pycache__"
