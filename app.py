# -*- coding: utf-8 -*-
"""Plateforme locale 'Pointage Facture LC COFFRAGES' pour la comptable."""
import os, sys, glob, base64, webbrowser, threading
# sous pythonw.exe / exe sans console, stdout/stderr valent None -> evite les crashs
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w")

# mode "choix de dossier" : l'appli (ou l'exe) se relance avec cet argument pour
# afficher la fenetre Windows dans un process dedie (fiable, marche aussi en .exe)
if "--pick-folder" in sys.argv:
    import tkinter as _tk
    from tkinter import filedialog as _fd
    _r = _tk.Tk(); _r.withdraw()
    try:
        _r.attributes("-topmost", True)
    except Exception:
        pass
    print(_fd.askdirectory(title="Choisir le dossier des factures du mois"))
    _r.destroy()
    sys.exit(0)

from fastapi import FastAPI
from fastapi.responses import HTMLResponse, JSONResponse
import uvicorn
import anthropic, fitz, pydantic  # importes ici pour etre bien embarques dans l'exe
                                  # (moulinettes, charge dynamiquement, les utilise)

if getattr(sys, "frozen", False):
    BASE = os.path.dirname(sys.executable)          # dossier ou se trouve l'exe
else:
    BASE = os.path.dirname(os.path.abspath(__file__))


def _auto_update():
    """Si update_url.txt existe, telecharge la derniere version du code
    (moulinettes.py, interface.html, logo.png) depuis le lien GitHub. Silencieux :
    hors ligne ou lien absent -> on garde les fichiers locaux."""
    if not getattr(sys, "frozen", False):
        return   # en dev (ton PC) on edite le code en local -> pas d'auto-update
    cfg = os.path.join(BASE, "update_url.txt")
    if not os.path.exists(cfg):
        return
    try:
        base_url = open(cfg, encoding="utf-8-sig").read().strip().rstrip("/") + "/"  # -sig : ignore un BOM eventuel
    except Exception:
        return
    if not base_url.startswith("http"):
        return
    try:
        import httpx
    except Exception as e:
        _dbg("MAJ: httpx indisponible (%s)" % e)
        return
    for nom in ("moulinettes.py", "interface.html", "logo.png"):
        try:
            r = httpx.get(base_url + nom, timeout=8, follow_redirects=True)
            if r.status_code == 200 and r.content:
                with open(os.path.join(BASE, nom), "wb") as f:
                    f.write(r.content)
                _dbg("MAJ %s OK (%d octets)" % (nom, len(r.content)))
            else:
                _dbg("MAJ %s -> statut %s" % (nom, r.status_code))
        except Exception as e:
            _dbg("MAJ %s -> erreur %s" % (nom, e))


def _dbg(m):
    try:
        with open(os.path.join(BASE, "demarrage.log"), "a", encoding="utf-8") as f:
            f.write(str(m) + "\n")
    except Exception:
        pass


_dbg("=== start frozen=%s ===" % getattr(sys, "frozen", False))
_auto_update()
_dbg("apres auto_update")
# charge moulinettes.py depuis le fichier externe (auto-updatable), en utilisant les libs embarquees
import importlib.util as _ilu
_spec = _ilu.spec_from_file_location("moulinettes", os.path.join(BASE, "moulinettes.py"))
moulinettes = _ilu.module_from_spec(_spec)
sys.modules["moulinettes"] = moulinettes
_spec.loader.exec_module(moulinettes)
_dbg("moulinettes charge OK")

SELECTION = {"dossier": ""}   # dossier choisi par la comptable


def cle_api():
    k = os.environ.get("ANTHROPIC_API_KEY")
    if k:
        return k.strip()
    f = os.path.join(BASE, "cle_api.txt")
    if os.path.exists(f):
        return open(f, encoding="utf-8").read().strip()
    return None


def _logo_uri():
    p = os.path.join(BASE, "logo.png")
    if os.path.exists(p):
        b = base64.b64encode(open(p, "rb").read()).decode()
        return "data:image/png;base64," + b
    return ""


LOGO = _logo_uri()


def contenu_dossier(dossier):
    """Liste les factures (racine) et les releves (sous-dossiers) du dossier choisi."""
    if not dossier or not os.path.isdir(dossier):
        return [], []
    racine_paths = glob.glob(os.path.join(dossier, "*.pdf"))
    racine = sorted(os.path.basename(p) for p in racine_paths)
    racine_abs = set(os.path.abspath(p) for p in racine_paths)
    sub = sorted(os.path.basename(p)
                 for p in glob.glob(os.path.join(dossier, "**", "*.pdf"), recursive=True)
                 if os.path.abspath(p) not in racine_abs and "pointe" not in os.path.basename(p).lower())
    return racine, sub


def choisir_dossier():
    """Ouvre la fenetre Windows de choix de dossier en relancant l'appli avec
    --pick-folder (process dedie, fiable ; marche en dev ET en .exe autonome)."""
    import subprocess
    flags = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW
    if getattr(sys, "frozen", False):
        cmd = [sys.executable, "--pick-folder"]
    else:
        cmd = [sys.executable, os.path.join(BASE, "app.py"), "--pick-folder"]
    out = subprocess.run(cmd, capture_output=True, text=True, creationflags=flags)
    return out.stdout.strip()


app = FastAPI()

PAGE = """<!doctype html><html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Pointage Facture LC COFFRAGES</title>
<style>
 :root{--rouge:#e8524e;--rouge2:#d8433f;--noir:#1c1c22;--gris:#6b7280;--fond:#f5f2ee;--carte:#ffffff}
 *{box-sizing:border-box}
 body{font-family:'Segoe UI',Arial,sans-serif;background:var(--fond);color:var(--noir);margin:0;padding:0}
 .wrap{max-width:920px;margin:0 auto;padding:34px 22px 60px}
 header{text-align:center;margin-bottom:8px}
 header img{max-width:340px;width:70%;height:auto}
 .titre{font-size:22px;font-weight:800;letter-spacing:.5px;margin:18px 0 2px}
 .titre b{color:var(--rouge)}
 .sous{color:var(--gris);font-size:15px;margin-bottom:28px;text-align:center}
 .bloc{background:var(--carte);border-radius:16px;padding:22px 24px;margin-bottom:18px;
       box-shadow:0 6px 22px rgba(28,28,34,.07);border:1px solid #ece7e0}
 .etape{display:flex;align-items:center;gap:12px;margin-bottom:10px}
 .num{background:var(--rouge);color:#fff;width:30px;height:30px;border-radius:50%;
      display:flex;align-items:center;justify-content:center;font-weight:800;flex:0 0 30px}
 .etape h2{margin:0;font-size:18px}
 .desc{color:var(--gris);font-size:14px;margin:0 0 14px 42px}
 .row{display:flex;gap:14px;align-items:center;margin-left:42px;flex-wrap:wrap}
 .pick{background:var(--noir);color:#fff;border:0;border-radius:10px;padding:11px 16px;font-size:14px;font-weight:600;cursor:pointer}
 .pick:hover{background:#000}
 .path{font-size:13px;color:#0f766e;background:#ecfdf5;border:1px solid #a7f3d0;border-radius:8px;
       padding:8px 12px;word-break:break-all;flex:1;min-width:200px}
 .path.vide{color:#9a3412;background:#fff7ed;border-color:#fed7aa}
 .actions{display:flex;gap:16px;flex-wrap:wrap;margin-left:42px}
 .go{flex:1;min-width:220px;border:0;border-radius:12px;padding:16px;font-size:16px;font-weight:700;cursor:pointer;color:#fff}
 .go.a{background:var(--rouge)} .go.a:hover{background:var(--rouge2)}
 .go.b{background:var(--noir)} .go.b:hover{background:#000}
 .go:disabled{opacity:.45;cursor:wait}
 .legende{margin:8px 0 0 42px;font-size:13px;color:var(--gris)}
 .chip{display:inline-block;padding:2px 9px;border-radius:6px;margin-right:6px;color:#1c1c22;font-weight:700}
 #log{background:var(--noir);color:#e5e7eb;border-radius:14px;padding:18px;margin-top:22px;
      font-family:Consolas,monospace;font-size:13px;white-space:pre-wrap;min-height:120px;max-height:48vh;overflow:auto}
 .pied{text-align:center;color:#b6a99a;font-size:12px;margin-top:26px}
</style></head><body>
<div class="wrap">
 <header>
  LOGO_IMG
  <div class="titre">Pointage des <b>Factures</b></div>
 </header>
 <div class="sous">Choisis le dossier du mois, puis lance les deux moulinettes.</div>

 <div class="bloc">
  <div class="etape"><div class="num">1</div><h2>Choisir le dossier</h2></div>
  <p class="desc">Le dossier ou tu as reuni toutes les factures. Mets le releve bancaire dans un sous-dossier dedans.</p>
  <div class="row">
   <button class="pick" onclick="choisir(this)">&#128193; Parcourir...</button>
   <div class="path vide" id="path">Aucun dossier choisi</div>
  </div>
  <div id="apercu" style="display:none;margin:14px 0 0 42px">
   <div id="apercu-txt" style="font-size:13.5px;color:var(--noir);margin-bottom:6px;font-weight:700"></div>
   <div id="apercu-liste" style="max-height:200px;overflow:auto;background:#faf7f2;border:1px solid #ece7e0;border-radius:9px;padding:10px 14px;font-size:12.5px;color:#555;font-family:Consolas,monospace;white-space:pre-wrap"></div>
  </div>
 </div>

 <div class="bloc">
  <div class="etape"><div class="num">2</div><h2>Lancer les moulinettes</h2></div>
  <p class="desc">A = renomme les factures (IA). B = surligne le releve avec les factures retrouvees.</p>
  <div class="actions">
   <button class="go a" onclick="lancer('a',this)">Renommer</button>
   <button class="go b" onclick="lancer('b',this)">Rapprochement</button>
  </div>
  <div id="prog" style="display:none;margin:18px 0 0 42px">
   <div style="height:16px;background:#ece7e0;border-radius:9px;overflow:hidden">
    <div id="prog-fill" style="height:100%;width:0%;background:var(--rouge);transition:width .35s"></div>
   </div>
   <div id="prog-txt" style="color:var(--gris);font-size:13px;margin-top:7px"></div>
  </div>
  <div class="legende">
   <span class="chip" style="background:#fde047">jaune</span>debit avec facture&nbsp;&nbsp;
   <span class="chip" style="background:#86efac">vert</span>entree d'argent&nbsp;&nbsp;
   <span>(rien = debit a justifier)</span>
  </div>
 </div>

 <div id="log">Pret.</div>
 <div class="pied">
   LC COFFRAGES &mdash; Reactivite, Technicite, sont notre metier<br>
   <button onclick="quitter(this)" style="margin-top:12px;background:none;border:1px solid #d6ccbf;color:#9a8f80;border-radius:8px;padding:7px 14px;cursor:pointer;font-size:13px">Quitter l'application</button>
 </div>
</div>
<script>
async function choisir(btn){
 const t=btn.textContent; btn.disabled=true; btn.textContent='Fenetre ouverte...';
 try{
  const r=await fetch('/choisir',{method:'POST'}); const d=await r.json();
  if(d.path){
   const el=document.getElementById('path'); el.textContent=d.path; el.classList.remove('vide');
   document.getElementById('apercu-txt').textContent=d.nb_factures+' facture(s) dans ce dossier   -   '+d.nb_releves+' releve(s) dans les sous-dossiers';
   let liste=d.factures.join('\\n');
   if(d.releves && d.releves.length){ liste+='\\n\\n--- releve(s) trouve(s) ---\\n'+d.releves.join('\\n'); }
   document.getElementById('apercu-liste').textContent=liste||'(aucun PDF trouve dans ce dossier)';
   document.getElementById('apercu').style.display='block';
  }
 }catch(e){ alert('Erreur : '+e); }
 btn.textContent=t; btn.disabled=false;
}
async function quitter(btn){
 btn.disabled=true;
 try{ await fetch('/quitter',{method:'POST'}); }catch(e){}
 document.body.innerHTML='<div style="text-align:center;padding:90px 20px;font-family:Segoe UI,Arial,sans-serif;color:#6b7280;font-size:18px">Application fermee. Tu peux fermer cet onglet.</div>';
}
let pollTimer=null;
async function lancer(quel,btn){
 const log=document.getElementById('log');
 const b=document.querySelectorAll('button'); b.forEach(x=>x.disabled=true);
 const prog=document.getElementById('prog'), fill=document.getElementById('prog-fill'), txt=document.getElementById('prog-txt');
 log.textContent=''; prog.style.display='block'; fill.style.width='0%'; txt.textContent='Demarrage...';
 try{ await fetch('/moulinette-'+quel,{method:'POST'}); }
 catch(e){ log.textContent='Erreur : '+e; prog.style.display='none'; b.forEach(x=>x.disabled=false); return; }
 if(pollTimer) clearInterval(pollTimer);
 pollTimer=setInterval(async ()=>{
  try{
   const r=await fetch('/progress'); const d=await r.json();
   const pct = d.total>0 ? Math.round(d.fait/d.total*100) : (d.termine?100:6);
   fill.style.width=pct+'%';
   txt.textContent = d.total>0 ? (d.fait+' / '+d.total+'  ('+pct+'%)') : 'traitement en cours...';
   if(d.log && d.log.length){ log.textContent=d.log.join('\\n'); log.scrollTop=log.scrollHeight; }
   if(d.termine){
    clearInterval(pollTimer); pollTimer=null;
    fill.style.width='100%'; txt.textContent='Termine.';
    setTimeout(()=>{ prog.style.display='none'; }, 1100);
    b.forEach(x=>x.disabled=false);
   }
  }catch(e){}
 }, 600);
}
</script></body></html>"""


@app.get("/", response_class=HTMLResponse)
def accueil():
    chemin = os.path.join(BASE, "interface.html")
    html = open(chemin, encoding="utf-8").read()
    img = (f'<img src="{LOGO}" alt="LC COFFRAGES">' if LOGO
           else '<div class="logo-txt">LC COFFRAGES</div><div class="logo-bar"></div>')
    return html.replace("LOGO_IMG", img)


@app.post("/choisir")
def route_choisir():
    try:
        p = choisir_dossier()
    except Exception as e:
        return JSONResponse({"path": "", "erreur": str(e)})
    if p:
        SELECTION["dossier"] = os.path.normpath(p)
    fac, rel = contenu_dossier(SELECTION["dossier"])
    return JSONResponse({"path": SELECTION["dossier"], "factures": fac,
                         "nb_factures": len(fac), "nb_releves": len(rel), "releves": rel})


@app.post("/ouvrir-dossier")
def route_ouvrir():
    d = SELECTION["dossier"]
    if d and os.path.isdir(d):
        try:
            os.startfile(d)   # ouvre l'explorateur Windows sur le dossier
            return JSONResponse({"ok": True})
        except Exception as e:
            return JSONResponse({"ok": False, "erreur": str(e)})
    return JSONResponse({"ok": False, "erreur": "aucun dossier choisi"})


PROGRESS = {"fait": 0, "total": 0, "log": [], "termine": True, "running": False}


def _demarrer(cible):
    """Lance une moulinette dans un thread de fond en suivant l'avancement."""
    PROGRESS.update(fait=0, total=0, log=[], termine=False, running=True)

    def log(m): PROGRESS["log"].append(m)
    def prog(fait, total): PROGRESS["fait"] = fait; PROGRESS["total"] = total

    def run():
        try:
            cible(log, prog)
        except Exception as e:
            PROGRESS["log"].append("ERREUR : " + str(e))
        finally:
            PROGRESS["termine"] = True
            PROGRESS["running"] = False
    threading.Thread(target=run, daemon=True).start()


def _erreur_immediate(msg):
    PROGRESS.update(fait=0, total=0, log=[msg], termine=True, running=False)


@app.get("/progress")
def route_progress():
    return JSONResponse(PROGRESS)


@app.post("/moulinette-a")
def route_a():
    if PROGRESS["running"]:
        return JSONResponse({"ok": False})
    if not SELECTION["dossier"]:
        _erreur_immediate("Choisis d'abord le dossier des factures (bouton Parcourir).")
        return JSONResponse({"ok": True})
    k = cle_api()
    if not k or k.startswith("colle-"):
        _erreur_immediate("ERREUR : cle API manquante. Colle ta cle Anthropic dans le fichier cle_api.txt.")
        return JSONResponse({"ok": True})
    _demarrer(lambda log, prog: moulinettes.moulinette_a(SELECTION["dossier"], k, log, prog))
    return JSONResponse({"ok": True})


@app.post("/moulinette-b")
def route_b():
    if PROGRESS["running"]:
        return JSONResponse({"ok": False})
    if not SELECTION["dossier"]:
        _erreur_immediate("Choisis d'abord le dossier (bouton Parcourir).")
        return JSONResponse({"ok": True})
    _demarrer(lambda log, prog: moulinettes.moulinette_b(SELECTION["dossier"], log, prog))
    return JSONResponse({"ok": True})


@app.post("/quitter")
def route_quitter():
    threading.Timer(0.4, lambda: os._exit(0)).start()
    return JSONResponse({"ok": True})


if __name__ == "__main__":
    _dbg("avant uvicorn")
    threading.Timer(1.2, lambda: webbrowser.open("http://127.0.0.1:8765")).start()
    uvicorn.run(app, host="127.0.0.1", port=8765, log_level="warning")
