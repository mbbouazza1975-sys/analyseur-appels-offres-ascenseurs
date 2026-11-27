# -*- coding: utf-8 -*-
"""Test de l'OCR sur un PDF « scanné » fictif (image seule, aucun texte)."""
from pathlib import Path

import pymupdf
import pytest

from tender_analyzer.extraction import STATUT_OCR, extraire, trouver_tessdata
from tender_analyzer.moteur import analyser_documents

TEXTE = ("Article 4 - Visite des lieux\n\nUne visite des lieux est obligatoire le 18/12/2026 à 10h00.\n\n"
         "En cas de retard, une amende de 250 euros par jour de calendrier est appliquée.\n\n"
         "Het plaatsbezoek is verplicht.")


def fabriquer_scan(chemin: Path):
    src = pymupdf.open()
    p = src.new_page(width=595, height=842)
    p.insert_textbox(pymupdf.Rect(60, 60, 540, 400), TEXTE, fontsize=12, fontname="helv")
    pix = p.get_pixmap(dpi=200)  # rendu en image = simulation de scan
    scan = pymupdf.open()
    page = scan.new_page(width=595, height=842)
    page.insert_image(page.rect, pixmap=pix)
    scan.save(chemin)
    assert not scan[0].get_text().strip()  # aucune couche texte


@pytest.mark.skipif(trouver_tessdata() is None, reason="tessdata (fra) absent")
def test_ocr_page_scannee(tmp_path):
    f = tmp_path / "scan.pdf"
    fabriquer_scan(f)
    doc = extraire(f, trouver_tessdata())
    assert doc.pages[0].statut == STATUT_OCR, doc.pages[0].statut
    an = analyser_documents([doc])
    st = next(r for r in an.resultats if r.cle == "visite_statut")
    assert st.valeur == "OBLIGATOIRE"
    assert any(r.cle == "date_visite" and r.valeur.startswith("18/12/2026") for r in an.resultats)
    assert any(r.cle == "penalite" and "250 euros" in r.valeur for r in an.resultats)
