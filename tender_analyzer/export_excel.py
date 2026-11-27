# -*- coding: utf-8 -*-
"""Export Excel du résultat d'analyse (un onglet par section)."""
from __future__ import annotations

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .moteur import CATEGORIES, Analyse, email_questions

COULEURS_NIVEAU = {"CRITIQUE": "F8CBAD", "ÉLEVÉ": "FCE4D6", "MOYEN": "FFF2CC", "FAIBLE": "E2EFDA", "INFO": "FFFFFF"}
COULEURS_STATUT = {"TROUVÉ": "C6EFCE", "À CONFIRMER": "FFEB9C", "NON TROUVÉ": "FFC7CE"}
ENTETE = PatternFill("solid", fgColor="1F3864")
WRAP = Alignment(wrap_text=True, vertical="top")


def _feuille(wb, titre, entetes, lignes, largeurs, col_niveau=None, col_statut=None):
    ws = wb.create_sheet(titre[:31])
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


def exporter_excel(an: Analyse, chemin: str) -> None:
    wb = Workbook()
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
    for cat in CATEGORIES:
        rs = an.par_categorie(cat)
        lignes = [(x.element, x.valeur, x.statut, x.niveau, x.fichier, x.localisation, x.extrait, x.remarque, x.note)
                  for x in rs]
        _feuille(wb, cat.replace("&", "et").replace("/", "-"), entetes, lignes, larg, col_niveau=3, col_statut=2)

    _feuille(wb, "Questions au client", ["Priorité", "Question proposée", "Raison", "Source", "Risque sans réponse"],
             [(q.priorite, q.question, q.raison, q.source, q.risque) for q in an.questions], [11, 80, 40, 35, 40],
             col_niveau=0)
    ws = wb.create_sheet("E-mail questions")
    ws.column_dimensions["A"].width = 140
    for i, ligne in enumerate(email_questions(an).split("\n"), 1):
        ws.cell(i, 1, ligne).alignment = Alignment(wrap_text=True)
    wb.save(chemin)
