# -*- coding: utf-8 -*-
"""Analyse d'un dossier complet (sous-dossiers compris) et enregistrement automatique des rapports
Excel + HTML dans ce dossier. Sans interface graphique : utilisable par l'appli et par les tests."""
from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Callable

from .export_excel import exporter_excel
from .export_html import exporter_html
from .extraction import EXT_ACCEPTEES, extraire, lister_fichiers, trouver_tessdata
from .moteur import Analyse, analyser_documents, norm

PREFIXE_RAPPORT = "Rapport analyse"
EXT_LUES = EXT_ACCEPTEES | {".doc", ".xls"}


def est_rapport(f: Path) -> bool:
    """Rapport déjà produit par le programme (à ne pas réanalyser)."""
    return f.name.lower().startswith(PREFIXE_RAPPORT.lower())


def fichiers_a_analyser(chemins: list[str | Path]) -> list[Path]:
    """Fichiers pris en charge (dossiers développés récursivement), sans les rapports du programme."""
    return [f for f in lister_fichiers([str(c) for c in chemins])
            if f.suffix.lower() in EXT_LUES and not est_rapport(f) and not f.name.startswith("~$")]


def noms_rapports(dossier: Path, jour: dt.date | None = None) -> tuple[Path, Path]:
    base = f"{PREFIXE_RAPPORT} - {_nom_sur(dossier.resolve().name or 'dossier')} - {(jour or dt.date.today()):%Y-%m-%d}"
    return dossier / f"{base}.xlsx", dossier / f"{base}.html"


def _nom_sur(nom: str) -> str:
    return "".join("_" if c in '<>:"/\\|?*' else c for c in nom).strip() or "dossier"


def date_limite(an: Analyse) -> str:
    """Date limite de remise des offres (texte) ou chaîne vide."""
    for r in an.resultats:
        if getattr(r, "cle", "") == "date_remise_offres" and r.valeur:
            return r.valeur
    for rub, val, st, _src in an.synthese:
        n = norm(rub)
        if ("remise" in n or "limite" in n) and "question" not in n and st != "NON TROUVÉ" and val:
            return val
    return ""


def analyser_dossier(chemin: str | Path, aujourd_hui: dt.date | None = None, tessdata: str | None = None,
                     progression: Callable[[int, int, str], None] | None = None,
                     fichiers: list[Path] | None = None) -> tuple[Analyse, Path, Path]:
    """Lit tous les fichiers pris en charge de `chemin` (sous-dossiers compris, rapports exclus), analyse,
    puis écrit « Rapport analyse - <dossier> - AAAA-MM-JJ.xlsx/.html » dans `chemin`."""
    dossier = Path(chemin)
    if not dossier.is_dir():
        raise NotADirectoryError(str(dossier))
    fs = fichiers if fichiers is not None else fichiers_a_analyser([dossier])
    if not fs:
        raise FileNotFoundError(f"Aucun document pris en charge dans : {dossier}")
    if tessdata is None:
        tessdata = trouver_tessdata()
    n = len(fs) + 2
    docs = []
    for i, f in enumerate(fs):
        if progression:
            progression(i, n, f"Lecture ({i + 1}/{len(fs)}) : {f.name}")
        docs.append(extraire(f, tessdata))
    if progression:
        progression(len(fs), n, "Analyse par règles…")
    an = analyser_documents(docs, aujourd_hui)
    if progression:
        progression(len(fs) + 1, n, "Enregistrement des rapports…")
    xlsx, page = noms_rapports(dossier, aujourd_hui)
    exporter_excel(an, str(xlsx))
    exporter_html(an, str(page), titre=dossier.resolve().name)
    return an, xlsx, page
