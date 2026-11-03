# -*- coding: utf-8 -*-
"""Moteur du pointage : Moulinette A (renommage IA) + Moulinette B (rapprochement)."""
import os, re, base64, glob, threading, concurrent.futures
import anthropic
from pydantic import BaseModel
import fitz  # PyMuPDF

MODELE = "claude-haiku-4-5"   # lecture de factures = tache simple -> Haiku, ~5x moins cher qu'Opus
INTERDITS = r'[\\/:*?"<>|]'


# ---------- schéma de sortie structuré ----------
class Facture(BaseModel):
    prix_ttc: str          # total TTC à payer, séparateur virgule, ex "33,30" (négatif si avoir)
    fournisseur: str       # nom court du fournisseur, ex "Amazon", "SFR", "Carrefour"
    reperage: str          # 1-3 mots sur ce qui est acheté ; "" si évident
    est_avoir: bool        # True si c'est un avoir / remboursement
    plusieurs_factures: bool  # True si le PDF contient plusieurs factures regroupées


PROMPT = """Tu es un assistant comptable. Analyse cette facture/ticket d'achat (fournisseur de l'entreprise LC COFFRAGES).
Renvoie :
- prix_ttc : le TOTAL TTC à payer (le montant réellement payé), séparateur virgule, ex "33,30". Si c'est un avoir, mets un montant négatif ex "-158,70".
- fournisseur : nom court et propre du fournisseur (ex "Amazon", "SFR", "Carrefour", "Google Cloud", "EDF"). Pas la raison sociale complète.
- reperage : 1 à 3 mots sur CE QUI est acheté, pour distinguer plusieurs factures d'un même fournisseur (ex "Intercalaire", "Carburant", "Box"). Laisse "" si le fournisseur suffit.
- est_avoir : true si c'est un avoir/remboursement.
- plusieurs_factures : true si CE SEUL PDF contient PLUSIEURS factures distinctes (ex Amazon qui regroupe 2 commandes sur des pages différentes). Dans ce cas prix_ttc = la SOMME de tous les totaux, et reperage = les articles séparés par " + ".
Montants en euros. Si le ticket est en devise (CHF, USD), donne le montant tel qu'affiché."""


RE_RENOMMEE = r"\s*-?\d[\d ]*,\d\d\s*-"          # « 33,30 - Amazon - ... » : facture deja renommee
MARQUES_RELEVE = ("TOTAL DES MOUVEMENTS", "PAR CARTE BANCAIRE")   # dans tous les releves, dans aucune facture (test mai 2026)


def est_releve(chemin):
    """Releve bancaire (extrait de compte, releve CB), meme range au milieu des factures (Kevin, 02/11/2026 :
    « moi je balance les relevé dans le meme dossier que les facture donc faut que ca marche »)."""
    nom = os.path.basename(chemin)
    if re.match(RE_RENOMMEE, nom) or "pointe" in nom.lower():
        return False
    if re.search(r"(?i)relev|extrait de compte|\bCB\b", nom):
        return True
    try:
        doc = fitz.open(chemin)
        t = "".join(doc[i].get_text() for i in range(min(3, len(doc)))).upper()
        doc.close()
    except Exception:
        return False
    return any(m in t for m in MARQUES_RELEVE)


def _client(api_key):
    return anthropic.Anthropic(api_key=api_key)


def _texte_pdf(chemin):
    try:
        doc = fitz.open(chemin)
        t = "".join(p.get_text() for p in doc)
        doc.close()
        return t
    except Exception:
        return ""


def extraire(client, chemin):
    texte = _texte_pdf(chemin)
    # facture numerique (assez de texte lisible) -> on envoie le TEXTE : bien moins cher.
    # ticket scanne / photo (peu de texte) -> on envoie le PDF en image (plus cher mais indispensable).
    lisible = len(re.sub(r"\s", "", texte)) >= 80 and any(c.isdigit() for c in texte)
    if lisible:
        contenu = [{"type": "text", "text": PROMPT + "\n\n--- TEXTE EXTRAIT DE LA FACTURE ---\n" + texte[:12000]}]
    else:
        with open(chemin, "rb") as f:
            b64 = base64.standard_b64encode(f.read()).decode("utf-8")
        contenu = [
            {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": b64}},
            {"type": "text", "text": PROMPT},
        ]
    resp = client.messages.parse(
        model=MODELE,
        max_tokens=1024,
        messages=[{"role": "user", "content": contenu}],
        output_format=Facture,
    )
    return resp.parsed_output


def _nom_fichier(fac):
    prix = fac.prix_ttc.strip().replace(".", ",")
    parts = [prix, fac.fournisseur.strip()]
    rep = fac.reperage.strip()
    if fac.est_avoir and "avoir" not in rep.lower():
        rep = ("Avoir " + rep).strip()
    if rep:
        parts.append(rep)
    nom = " - ".join(parts) + ".pdf"
    return re.sub(INTERDITS, "", nom)


def moulinette_a(dossier_factures, api_key, log, progres=None, workers=6):
    client = _client(api_key)
    pdfs = sorted(glob.glob(os.path.join(dossier_factures, "*.pdf")))
    # on ignore ce qui ressemble a un releve
    a_traiter, ignores = [], []
    for p in pdfs:
        (ignores if est_releve(p) else a_traiter).append(p)
    for p in ignores:
        log(f"  (ignore, ressemble a un releve : {os.path.basename(p)})")
    total = len(a_traiter)
    log(f"Moulinette A : {total} facture(s) a analyser ({workers} en parallele)...")
    lock = threading.Lock()
    etat = {"fait": 0, "ok": 0}

    def traiter(p):
        base = os.path.basename(p)
        try:
            fac = extraire(client, p)           # <- appel IA, en parallele (hors du verrou)
            nouveau = _nom_fichier(fac)
            with lock:                          # renommage protege (evite les collisions)
                dst = os.path.join(dossier_factures, nouveau)
                if os.path.abspath(dst) != os.path.abspath(p):
                    if os.path.exists(dst):
                        j = 2
                        while os.path.exists(dst):
                            dst = os.path.join(dossier_factures, nouveau[:-4] + f" ({j}).pdf")
                            j += 1
                    os.rename(p, dst)
                etat["ok"] += 1
            ligne = f"  OK  {base}  ->  {os.path.basename(dst)}" + (" [groupe]" if fac.plusieurs_factures else "")
        except Exception as e:
            ligne = f"  ERREUR sur {base} : {e}"
        with lock:
            etat["fait"] += 1
            if progres:
                progres(etat["fait"], total)
            log(ligne)

    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
        list(ex.map(traiter, a_traiter))
    log(f"Termine : {etat['ok']}/{total} renommees.")
    return etat["ok"]


# ---------- Moulinette B : rapprochement + surlignage ----------
MONTANT = re.compile(r"(-?)\s*(?<!\d)(\d{1,3}(?: \d{3})*,\d\d)\s*€\s*$")
# une couleur par PASSE de rapprochement (le vert est reserve aux entrees d'argent)
PALETTE = [(1, 0.9, 0.2), (0.45, 0.62, 0.98), (1, 0.6, 0.15), (0.72, 0.52, 0.95), (0.45, 0.82, 0.85)]
NOMS_COULEUR = ["jaune", "bleu", "orange", "violet", "cyan"]
PALETTE_R = [tuple(round(x, 2) for x in c) for c in PALETTE]
VERT = (0.55, 0.9, 0.5)


def _highlights(page):
    """Rects deja surlignes + couleurs de passe deja utilisees sur la page."""
    rects, couleurs = [], []
    for a in (page.annots() or []):
        if a.type[0] != 8:   # 8 = Highlight
            continue
        rects.append(a.rect)
        c = (a.colors or {}).get("stroke")
        if c:
            couleurs.append(tuple(round(x, 2) for x in c))
    return rects, couleurs


def _factures_du_dossier(dossier):
    """Lit les montants + fournisseur depuis les noms de fichiers deja renommes."""
    cibles = []
    for p in glob.glob(os.path.join(dossier, "*.pdf")):
        nom = os.path.basename(p)
        m = re.match(r"\s*(-?\d[\d ]*,\d\d)\s*-\s*([^-\.]+)", nom)
        if not m:
            continue
        cents = int(m.group(1).replace(" ", "").replace(",", ""))
        cibles.append({"cents": abs(cents), "four": m.group(2).strip().upper(),
                       "nom": nom, "used": False})
    return cibles


def moulinette_b(dossier, log, progres=None):
    cibles = _factures_du_dossier(dossier)
    # releves : tout PDF d'un sous-dossier, et ceux de la racine reconnus comme releves (nom ou contenu)
    racine = set(os.path.abspath(p) for p in glob.glob(os.path.join(dossier, "*.pdf")))
    tous = glob.glob(os.path.join(dossier, "**", "*.pdf"), recursive=True)
    releves, vus = [], set()
    for r in tous:
        if "pointe" in os.path.basename(r).lower() or (os.path.abspath(r) in racine and not est_releve(r)):
            continue
        cle = (os.path.basename(r).lower(), os.path.getsize(r))   # le meme releve a la racine ET dans un sous-dossier : une fois
        if cle not in vus:
            vus.add(cle)
            releves.append(r)
    log(f"Moulinette B : {len(cibles)} facture(s), {len(releves)} releve(s) trouve(s).")
    if not releves:
        log("  Aucun releve trouve. Mets le PDF du releve bancaire dans le dossier choisi (ou dans un sous-dossier).")
        return 0, 0, 0

    # couleur de CETTE passe = selon le nombre de couleurs de passe deja presentes sur les releves
    deja = set()
    for rel in releves:
        d = fitz.open(rel)
        for page in d:
            for c in _highlights(page)[1]:
                if c in PALETTE_R:
                    deja.add(c)
        d.close()
    passe = len(deja)
    couleur = PALETTE[passe % len(PALETTE)]
    nom_couleur = NOMS_COULEUR[passe % len(PALETTE)]
    log(f"Passe n°{passe + 1} : les nouveaux debits pointes seront surlignes en {nom_couleur.upper()}.")

    total_credit = total_jaune = total_blanc = 0
    nb_rel = len(releves)
    for i, rel in enumerate(sorted(releves)):
        if progres:
            progres(i + 1, nb_rel)
        doc = fitz.open(rel)
        # un releve CARTE affiche les achats sans signe "-" : tout est un debit
        doctext = "".join(p.get_text() for p in doc).upper()
        est_carte = "PAR CARTE BANCAIRE" in doctext
        stop = False
        for page in doc:
            if stop:
                break
            ex_rects = _highlights(page)[0]   # deja surlignes (passes precedentes)
            ptext = page.get_text()
            words = page.get_text("words")
            words.sort(key=lambda w: (round(w[1] / 3), w[0]))
            rows = {}
            for w in words:
                rows.setdefault(round(w[1] / 3), []).append(w)
            for key in sorted(rows):
                ws = sorted(rows[key], key=lambda w: w[0])
                txt = " ".join(w[4] for w in ws)
                up = txt.upper()
                if "SOLDE" in up or "TOTAL DES MOUVEMENTS" in up:
                    continue
                m = MONTANT.search(txt)
                if not m:
                    continue
                neg = (m.group(1) == "-")
                cents = int(m.group(2).replace(" ", "").replace(",", ""))
                x0 = min(w[0] for w in ws); y0 = min(w[1] for w in ws)
                x1 = max(w[2] for w in ws); y1 = max(w[3] for w in ws)
                rect = fitz.Rect(x0 - 2, y0 - 1, x1 + 2, y1 + 1)
                deja_surligne = any(r.intersects(rect) for r in ex_rects)

                def surligne(col):
                    a = page.add_highlight_annot(rect)
                    a.set_colors(stroke=col); a.update()

                if neg or est_carte:  # débit (ou achat carte, toujours un débit)
                    cb = next((c for c in cibles if not c["used"] and c["cents"] == cents), None)
                    if cb:
                        cb["used"] = True
                        if not deja_surligne:
                            surligne(couleur)
                            chemin = os.path.join(dossier, cb["nom"])
                            if os.path.exists(chemin):
                                try:
                                    # slash normaux : les antislash Windows sont mal geres (echappement PDF)
                                    page.insert_link({"kind": fitz.LINK_LAUNCH, "from": rect,
                                                      "file": os.path.abspath(chemin).replace("\\", "/")})
                                except Exception:
                                    pass
                            total_jaune += 1
                    else:
                        total_blanc += 1
                else:    # crédit / entrée d'argent (uniquement sur un extrait de compte)
                    if not deja_surligne:
                        surligne(VERT); total_credit += 1
            if "TOTAL DES MOUVEMENTS" in ptext:
                stop = True
        # ecriture SUR L'ORIGINAL (incrementale, garde les passes precedentes)
        ok = False
        try:
            doc.save(rel, incremental=True, encryption=fitz.PDF_ENCRYPT_KEEP)
            ok = True
        except Exception:
            try:
                doc.save(rel + ".tmp", garbage=3, deflate=True)
                ok = True
            except Exception as e:
                log(f"  /!\\ impossible d'ecrire {os.path.basename(rel)} (ouvert dans un lecteur ?) : {e}")
        doc.close()
        if ok and os.path.exists(rel + ".tmp"):
            os.replace(rel + ".tmp", rel)
        if ok:
            log(f"  {os.path.basename(rel)} annote (sur l'original)")
    log("")
    log(f"Passe {nom_couleur.upper()} : {total_jaune} nouveaux debits pointes, "
        f"{total_credit} entrees (vert), {total_blanc} debits SANS facture (a justifier).")
    non_trouvees = [c for c in cibles if not c["used"]]
    rapprochees = len(cibles) - len(non_trouvees)
    log("")
    log(f"=== FACTURES : {rapprochees}/{len(cibles)} rapprochees a un debit du releve ===")
    if non_trouvees:
        log(f"/!\\ {len(non_trouvees)} facture(s) SANS debit retrouve "
            f"(a verifier : payee un autre mois, autre compte, especes, ou avoir) :")
        for c in non_trouvees:
            log(f"    - {c['nom']}")
    else:
        log("OK : toutes les factures ont trouve leur debit sur le releve.")
    return total_jaune, total_credit, total_blanc
