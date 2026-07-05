; Installateur "Pointage Facture LC COFFRAGES"
; -> produit UN seul setup.exe. Double-clic = installation (sans admin) +
;    raccourci Bureau/Menu Demarrer + lancement automatique.

[Setup]
AppName=Pointage Facture LC COFFRAGES
AppVersion=1.0
AppPublisher=LC COFFRAGES
DefaultDirName={localappdata}\Pointage Facture LC COFFRAGES
DefaultGroupName=Pointage Facture LC COFFRAGES
DisableProgramGroupPage=yes
DisableDirPage=yes
PrivilegesRequired=lowest
OutputDir=installateur
OutputBaseFilename=Installer Pointage Facture LC COFFRAGES
Compression=lzma2/fast
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "fr"; MessagesFile: "compiler:Languages\French.isl"

[Files]
; l'application (onedir) : exe + dossier _internal
Source: "dist_rapide\Pointage Facture LC COFFRAGES\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
; code lu a cote de l'exe (une mise a jour = remplacer ces fichiers)
Source: "app.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "moulinettes.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "interface.html"; DestDir: "{app}"; Flags: ignoreversion
Source: "logo.png"; DestDir: "{app}"; Flags: ignoreversion
Source: "LISEZ-MOI.txt"; DestDir: "{app}"; Flags: ignoreversion
; lien de mise a jour automatique (le lanceur telecharge le code depuis GitHub)
Source: "update_url.txt"; DestDir: "{app}"; Flags: ignoreversion
; la cle API : ne PAS ecraser si elle existe deja (mise a jour)
Source: "cle_api.txt"; DestDir: "{app}"; Flags: onlyifdoesntexist

[Icons]
Name: "{autodesktop}\Pointage Facture LC COFFRAGES"; Filename: "{app}\Pointage Facture LC COFFRAGES.exe"
Name: "{group}\Pointage Facture LC COFFRAGES"; Filename: "{app}\Pointage Facture LC COFFRAGES.exe"

[Run]
Filename: "{app}\Pointage Facture LC COFFRAGES.exe"; Description: "Lancer Pointage Facture maintenant"; Flags: nowait postinstall skipifsilent
