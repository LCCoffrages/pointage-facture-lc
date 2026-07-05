' Lance la plateforme SANS aucune fenetre (pythonw). La page s'ouvre dans le navigateur.
Set fso = CreateObject("Scripting.FileSystemObject")
dossier = fso.GetParentFolderName(WScript.ScriptFullName)
Set sh = CreateObject("WScript.Shell")
sh.CurrentDirectory = dossier
sh.Run """C:\Program Files\Python313\pythonw.exe"" """ & dossier & "\app.py""", 0, False
