# -*- coding: utf-8 -*-
"""Lanceur de 'Pointage Facture LC COFFRAGES'.

L'exe embarque Python + les librairies (lourd, installe UNE SEULE FOIS).
Le CODE reel (app.py, moulinettes.py, interface.html, logo.png) est charge depuis
des fichiers a cote de l'exe -> une mise a jour = remplacer ces petits fichiers,
sans jamais recompiler ni renvoyer l'exe.

Bonus : si un fichier 'update_url.txt' est present (contenant une URL de base, par
ex un lien GitHub 'raw' ou une adresse sur le serveur), le lanceur telecharge la
derniere version de ces fichiers avant de demarrer (mise a jour automatique).
Hors ligne / pas de lien -> il utilise simplement les fichiers locaux.
"""
import os, sys, runpy

if getattr(sys, "frozen", False):
    BASE = os.path.dirname(sys.executable)
else:
    BASE = os.path.dirname(os.path.abspath(__file__))

FICHIERS = ["moulinettes.py", "app.py", "interface.html", "logo.png"]


def _auto_update():
    cfg = os.path.join(BASE, "update_url.txt")
    if "--pick-folder" in sys.argv or not os.path.exists(cfg):
        return
    try:
        base_url = open(cfg, encoding="utf-8").read().strip()
    except Exception:
        return
    if not base_url:
        return
    base_url = base_url.rstrip("/") + "/"
    import urllib.request
    for nom in FICHIERS:
        try:
            with urllib.request.urlopen(base_url + nom, timeout=6) as rep:
                data = rep.read()
            if data:
                with open(os.path.join(BASE, nom), "wb") as f:
                    f.write(data)
        except Exception:
            pass  # ce fichier n'a pas pu etre mis a jour -> on garde la version locale


def _log(msg):
    try:
        with open(os.path.join(BASE, "launcher.log"), "a", encoding="utf-8") as f:
            f.write(str(msg) + "\n")
    except Exception:
        pass


try:
    _log("=== demarrage lanceur ===")
    _auto_update()
    _log("auto-update fait")
    if BASE not in sys.path:
        sys.path.insert(0, BASE)
    _log("lancement de app.py")
    runpy.run_path(os.path.join(BASE, "app.py"), run_name="__main__")
except SystemExit:
    raise
except BaseException:
    import traceback
    _log("CRASH:\n" + traceback.format_exc())
    raise
