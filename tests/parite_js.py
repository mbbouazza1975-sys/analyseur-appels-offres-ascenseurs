# -*- coding: utf-8 -*-
"""Banc de comparaison moteur Python ↔ moteur web (web/moteur.js exécuté par Node).

Les deux moteurs reçoivent EXACTEMENT les mêmes pages de texte (extraites par Python) ;
leurs résultats (clé, valeur, statut), synthèse et alertes doivent être identiques.

Usage : python tests/parite_js.py fichier1 [fichier2 …]   (affiche les écarts)
"""
from __future__ import annotations

import datetime as dt
import json
import shutil
import subprocess
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))

import yaml  # noqa: E402

from tender_analyzer.extraction import extraire  # noqa: E402
from tender_analyzer.moteur import CHEMIN_REGLES, Analyseur, Regles  # noqa: E402

JS_RUNNER = r"""
const fs = require("fs"), vm = require("vm");
const [moteurPath, entreePath] = process.argv.slice(2);
const entree = JSON.parse(fs.readFileSync(entreePath, "utf8"));
const ctx = vm.createContext({ console, TextDecoder });
vm.runInContext(fs.readFileSync(moteurPath, "utf8") + "\n;globalThis.__A = Analyseur; globalThis.__R = Regles;", ctx);
const [a, m, j] = entree.aujourdhui.split("-").map(Number);
const an = new ctx.__A(new ctx.__R(entree.regles), new Date(a, m - 1, j)).analyser(entree.documents);
process.stdout.write(JSON.stringify({
  resultats: an.resultats.map(r => [r.cle, r.valeur, r.statut]),
  synthese: an.synthese.map(s => [s[0], s[1], s[2]]),
  alertes: an.alertes,
  langue: an.langue,
  resume: (an.resume || []).map(x => [x[0], x[1], x[2]]),
  resume_texte: (an.resumeTexte || []).map(x => [x[0], x[1]]),
  tableaux: (an.tableaux || []).map(t => [t.titre, t.type, t.colonnes, t.lignes]),
}));
"""


def node_disponible() -> bool:
    return shutil.which("node") is not None


def _docs_json(docs) -> list[dict]:
    return [{"nom": d.nom, "type": d.type, "statut": d.statut, "erreur": d.erreur, "hash": d.sha256, "doublonDe": "",
             "pages": [{"fichier": p.fichier, "numero": p.numero, "label": p.label, "texte": p.texte, "statut": p.statut,
                        "estPdf": p.est_pdf, "tableau": p.tableau} for p in d.pages]} for d in docs]


def comparer(chemins: list[Path], aujourd_hui: dt.date = dt.date(2026, 1, 15), tmp: Path | None = None) -> list[str]:
    """Renvoie la liste des écarts (vide = moteurs identiques)."""
    docs = [extraire(Path(c), tessdata=None) for c in chemins]
    an = Analyseur(Regles(), aujourd_hui).analyser(docs)
    py = {"resultats": sorted([r.cle, r.valeur, r.statut] for r in an.resultats),
          "synthese": [[s[0], s[1], s[2]] for s in an.synthese],
          "alertes": [list(a) for a in an.alertes],
          "langue": an.langue,
          "resume": [list(x) for x in an.resume],
          "resume_texte": [list(x) for x in an.resume_texte],
          "tableaux": [[t["titre"], t["type"], t["colonnes"], t["lignes"]] for t in an.tableaux]}
    tmp = tmp or Path(__file__).resolve().parent / "_parite_tmp"
    tmp.mkdir(exist_ok=True)
    entree, runner = tmp / "entree.json", tmp / "runner.js"
    with open(CHEMIN_REGLES, encoding="utf-8") as f:
        regles = yaml.safe_load(f)
    entree.write_text(json.dumps({"regles": regles, "documents": _docs_json(docs), "aujourdhui": aujourd_hui.isoformat()},
                                 ensure_ascii=False), encoding="utf-8")
    runner.write_text(JS_RUNNER, encoding="utf-8")
    out = subprocess.run(["node", str(runner), str(RACINE / "web" / "moteur.js"), str(entree)],
                         capture_output=True, text=True, encoding="utf-8")
    if out.returncode:
        return ["ERREUR JS : " + out.stderr[-2000:]]
    js = json.loads(out.stdout)
    js["resultats"] = sorted(js["resultats"])
    # seule différence voulue : la version web n'a pas d'OCR
    js["alertes"] = [[a[0], a[1].replace("(scans : OCR non disponible dans la version web)", "(scans sans OCR / erreurs)")]
                     for a in js["alertes"]]
    js["resume"] = [[r[0], r[1].replace("(scans : OCR non disponible dans la version web)", "(scans sans OCR / erreurs)"), r[2]]
                    for r in js["resume"]]
    js["resume_texte"] = [[r[0], r[1].replace("(scans : OCR non disponible dans la version web)", "(scans sans OCR / erreurs)")]
                          for r in js["resume_texte"]]
    ecarts = []
    sp, sj = {tuple(x) for x in py["resultats"]}, {tuple(x) for x in js["resultats"]}
    ecarts += [f"Python seul : {x}" for x in sorted(sp - sj)]
    ecarts += [f"JS seul     : {x}" for x in sorted(sj - sp)]
    if py["synthese"] != js["synthese"]:
        for a, b in zip(py["synthese"], js["synthese"]):
            if a != b:
                ecarts.append(f"Synthèse ≠ : PY {a} | JS {b}")
        if len(py["synthese"]) != len(js["synthese"]):
            ecarts.append(f"Synthèse : {len(py['synthese'])} lignes (PY) ≠ {len(js['synthese'])} (JS)")
    if py["resume"] != js["resume"]:
        for a, b in zip(py["resume"], js["resume"]):
            if a != b:
                ecarts.append(f"Résumé ≠ : PY {a} | JS {b}")
        if len(py["resume"]) != len(js["resume"]):
            ecarts.append(f"Résumé : {len(py['resume'])} lignes (PY) ≠ {len(js['resume'])} (JS)")
    if py["resume_texte"] != js["resume_texte"]:
        for a, b in zip(py["resume_texte"], js["resume_texte"]):
            if a != b:
                ecarts.append(f"Texte ≠ :\n  PY {a}\n  JS {b}")
        if len(py["resume_texte"]) != len(js["resume_texte"]):
            ecarts.append("Texte : nombre de paragraphes différent")
    if py["langue"] != js["langue"]:
        ecarts.append(f"Langue ≠ : PY {py['langue']} | JS {js['langue']}")
    if py["tableaux"] != js["tableaux"]:
        for a, b in zip(py["tableaux"], js["tableaux"]):
            if a != b:
                ecarts.append(f"Tableau ≠ : PY {str(a)[:300]} | JS {str(b)[:300]}")
        if len(py["tableaux"]) != len(js["tableaux"]):
            ecarts.append(f"Tableaux : {len(py['tableaux'])} (PY) ≠ {len(js['tableaux'])} (JS)")
    if py["alertes"] != js["alertes"]:
        ecarts.append(f"Alertes ≠ :\n  PY {py['alertes']}\n  JS {js['alertes']}")
    return ecarts


if __name__ == "__main__":
    e = comparer([Path(x) for x in sys.argv[1:]])
    print("\n".join(e) if e else "IDENTIQUES")
