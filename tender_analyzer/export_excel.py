# -*- coding: utf-8 -*-
"""Export Excel du résultat d'analyse (un onglet par section)."""
from __future__ import annotations

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .export_html import tableaux
from .moteur import CATEGORIES, Analyse, email_questions

COULEURS_NIVEAU = {"CRITIQUE": "F8CBAD", "ÉLEVÉ": "FCE4D6", "MOYEN": "FFF2CC", "FAIBLE": "E2EFDA", "INFO": "FFFFFF"}
COULEURS_STATUT = {"TROUVÉ": "C6EFCE", "À CONFIRMER": "FFEB9C", "NON TROUVÉ": "FFC7CE"}
ENTETE = PatternFill("solid", fgColor="1F3864")
WRAP = Alignment(wrap_text=True, vertical="top")


INTERDITS = "[]:*?/\\"


def nom_feuille(wb, titre: str) -> str:
    """Nom de feuille valide (<= 31 caractères, sans caractères interdits) et unique dans le classeur."""
    base = "".join("-" if c in INTERDITS else c for c in str(titre).replace("&", "et")).strip("' ") or "Feuille"
    base = base[:31]
    nom, i = base, 2
    existants = {n.lower() for n in wb.sheetnames}
    while nom.lower() in existants:
        suffixe = f" ({i})"
        nom = base[:31 - len(suffixe)] + suffixe
        i += 1
    return nom


def _feuille(wb, titre, entetes, lignes, largeurs, col_niveau=None, col_statut=None):
    ws = wb.create_sheet(nom_feuille(wb, titre))
    ws.append(entetes)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = ENTETE
        c.alignment = WRAP
    for ligne in lignes:
        ws.append(list(ligne))
        row = ws.max_row
        for c in ws[row]:
            c.alignment = WRAP
        if col_niveau is not None:
            coul = COULEURS_NIVEAU.get(str(ligne[col_niveau]))
            if coul:
                ws.cell(row, col_niveau + 1).fill = PatternFill("solid", fgColor=coul)
        if col_statut is not None:
            coul = COULEURS_STATUT.get(str(ligne[col_statut]))
            if coul:
                ws.cell(row, col_statut + 1).fill = PatternFill("solid", fgColor=coul)
    for i, l in enumerate(largeurs, 1):
        ws.column_dimensions[get_column_letter(i)].width = l
    ws.freeze_panes = "A2"
    if lignes:
        ws.auto_filter.ref = ws.dimensions
    return ws


def _cellule(v):
    if v is None or isinstance(v, (int, float, bool)):
        return v
    s = str(v)
    return " " + s if s.startswith("=") else s  # jamais interprété comme formule


def exporter_excel(an: Analyse, chemin: str) -> None:
    wb = Workbook()
    if getattr(an, "resume", None):  # 1re feuille : résumé décisionnel
        wr = wb.active
        wr.title = "Résumé"
        wr["A1"] = "Résumé décisionnel — faut-il répondre ?"
        wr["A1"].font = Font(bold=True, size=14, color="1F3864")
        fonds = {"ALERTE": "F8CBAD", "ATTENTION": "FCE4D6", "OK": "C6EFCE"}
        lig = 3
        for t, p in getattr(an, "resume_texte", []):  # le texte rédigé d'abord
            wr.cell(lig, 1, t).font = Font(bold=True, color="990F3D")
            c = wr.cell(lig, 2, _cellule(p))
            c.alignment = WRAP
            wr.row_dimensions[lig].height = 15 * (1 + len(p) // 110)
            lig += 1
        lig += 1
        for i, (rub, txt, sig) in enumerate(an.resume, lig):
            a, b = wr.cell(i, 1, rub), wr.cell(i, 2, _cellule(txt))
            a.font, b.alignment = Font(bold=True), WRAP
            if sig in fonds:
                a.fill = b.fill = PatternFill("solid", fgColor=fonds[sig])
        wr.column_dimensions["A"].width, wr.column_dimensions["B"].width = 26, 120
        ws = wb.create_sheet("Synthèse")
    else:
        ws = wb.active
        ws.title = "Synthèse"
    ws["A1"] = "Analyseur d'appels d'offres ascenseurs — Synthèse"
    ws["A1"].font = Font(bold=True, size=14, color="1F3864")
    ws["A2"] = (f"Analyse du {an.date_analyse} — {len(an.documents)} document(s) — {an.nb_phrases} phrases lues. "
                "Analyse automatique par règles : à valider par l'ingénieur (lire les extraits).")
    ws["A2"].font = Font(italic=True, color="7F7F7F")
    r = 4
    ws.cell(r, 1, "ALERTES").font = Font(bold=True, size=12)
    r += 1
    for niv, txt in an.alertes:
        ws.cell(r, 1, niv).fill = PatternFill("solid", fgColor=COULEURS_NIVEAU.get(niv, "FFFFFF"))
        ws.cell(r, 2, txt).alignment = WRAP
        r += 1
    r += 1
    for i, h in enumerate(["Rubrique", "Valeur", "Statut", "Source"], 1):
        c = ws.cell(r, i, h)
        c.font, c.fill = Font(bold=True, color="FFFFFF"), ENTETE
    for rub, val, st, src in an.synthese:
        r += 1
        ws.cell(r, 1, rub).font = Font(bold=True)
        ws.cell(r, 2, val).alignment = WRAP
        c = ws.cell(r, 3, st)
        if st in COULEURS_STATUT:
            c.fill = PatternFill("solid", fgColor=COULEURS_STATUT[st])
        ws.cell(r, 4, src).alignment = WRAP
    for col, w in zip("ABCD", (34, 80, 16, 40)):
        ws.column_dimensions[col].width = w

    entetes = ["Élément", "Valeur", "Statut", "Niveau", "Fichier", "Page / bloc", "Extrait original", "Remarque", "Ma note"]
    larg = [32, 45, 14, 11, 28, 14, 90, 40, 30]
    presentes = list(dict.fromkeys(x.categorie for x in an.resultats))
    for cat in [c for c in CATEGORIES] + [c for c in presentes if c not in CATEGORIES]:
        rs = an.par_categorie(cat)
        lignes = [(x.element, x.valeur, x.statut, x.niveau, x.fichier, x.localisation, x.extrait, x.remarque, x.note)
                  for x in rs]
        _feuille(wb, cat, entetes, lignes, larg, col_niveau=3, col_statut=2)

    # tableaux supplémentaires du moteur (inventaire, bordereau de prix, checklist…)
    for t in tableaux(an):
        nb = max([len(t["colonnes"])] + [len(l) for l in t["lignes"]])
        entetes_t = list(t["colonnes"]) + [""] * (nb - len(t["colonnes"]))
        lignes_t = [[_cellule(v) for v in l] for l in t["lignes"]]
        _feuille(wb, t["titre"], entetes_t, lignes_t, [30] * nb)

    _feuille(wb, "Questions au client", ["Priorité", "Question proposée", "Raison", "Source", "Risque sans réponse"],
             [(q.priorite, q.question, q.raison, q.source, q.risque) for q in an.questions], [11, 80, 40, 35, 40],
             col_niveau=0)
    ws = wb.create_sheet("E-mail questions")
    ws.column_dimensions["A"].width = 140
    for i, ligne in enumerate(email_questions(an).split("\n"), 1):
        ws.cell(i, 1, ligne).alignment = Alignment(wrap_text=True)
    wb.save(chemin)
