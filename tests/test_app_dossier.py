# -*- coding: utf-8 -*-
"""Analyse d'un dossier complet (sans interface) : rapports Excel + HTML écrits dans le dossier,
rapports non réanalysés, tableaux supplémentaires exportés."""
import datetime as dt
import html
import shutil
from pathlib import Path

import openpyxl

from tender_analyzer.dossier import analyser_dossier, fichiers_a_analyser
from tender_analyzer.export_excel import exporter_excel
from tender_analyzer.export_html import generer_html

CORPUS = Path(__file__).parent / "corpus"
JOUR = dt.date(2026, 1, 15)


def _dossier(tmp_path: Path) -> Path:
    d = tmp_path / "AO Commune"
    (d / "annexes").mkdir(parents=True)
    shutil.copy(CORPUS / "02_fr_demande_prix_faible_montant_commune.txt", d)
    shutil.copy(CORPUS / "06_fr_syndic_acp_contrat_entretien_omnium.txt", d / "annexes")
    return d


def test_rapports_ecrits_et_non_reanalyses(tmp_path):
    d = _dossier(tmp_path)
    an, xlsx, page = analyser_dossier(d, aujourd_hui=JOUR)
    assert len(an.documents) == 2  # sous-dossier lu
    assert xlsx.name == "Rapport analyse - AO Commune - 2026-01-15.xlsx"
    assert page.name == "Rapport analyse - AO Commune - 2026-01-15.html"
    assert xlsx.exists() and page.exists()
    texte = page.read_text(encoding="utf-8")
    assert "Fiche du marché" in texte and "<script" not in texte and "http://" not in texte.split("<body>")[0]
    assert an.synthese
    for rub, _val, _st, _src in an.synthese:
        assert html.escape(rub) in texte
    wb = openpyxl.load_workbook(xlsx)
    assert "Synthèse" in wb.sheetnames
    # seconde exécution : les rapports ne sont pas réanalysés
    assert len(fichiers_a_analyser([d])) == 2
    an2, _, _ = analyser_dossier(d, aujourd_hui=JOUR)
    assert sorted(x.nom for x in an2.documents) == sorted(x.nom for x in an.documents)


def test_tableaux_supplementaires_et_echappement(tmp_path):
    d = _dossier(tmp_path)
    an, _, _ = analyser_dossier(d, aujourd_hui=JOUR)
    an.tableaux = [{"titre": "Inventaire des installations / ascenseurs [test] très long titre", "colonnes": ["N°", "Lieu"],
                    "lignes": [[1, "<b>Bloc A</b>"], [2, "=SOMME(A1)"]]},
                   {"titre": "Checklist", "colonnes": ["Point"], "lignes": []}]
    h = generer_html(an, "Test <script>")
    assert "Tableaux" in h and "&lt;b&gt;Bloc A&lt;/b&gt;" in h and "<script>" not in h
    x = tmp_path / "t.xlsx"
    exporter_excel(an, str(x))
    wb = openpyxl.load_workbook(x)
    noms = [n for n in wb.sheetnames if n.startswith("Inventaire")]
    assert noms and len(noms[0]) <= 31 and not any(c in noms[0] for c in "[]:*?/\\")
    assert "Checklist" in wb.sheetnames
