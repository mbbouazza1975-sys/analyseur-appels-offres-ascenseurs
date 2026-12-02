# -*- coding: utf-8 -*-
"""Résumé décisionnel (≤ 20 lignes) : toujours présent, parc et règles de remise en tête de lecture."""
import datetime as dt
from pathlib import Path

import pytest

from tender_analyzer.extraction import extraire
from tender_analyzer.moteur import analyser_documents

CORPUS = Path(__file__).resolve().parent / "corpus"
FICHIERS = sorted(CORPUS.glob("*.txt"))
RACINE = Path(__file__).resolve().parent.parent
DEMO = RACINE / "demo (fictif)"


@pytest.mark.parametrize("f", FICHIERS, ids=lambda f: f.name)
def test_resume_corpus(f):
    an = analyser_documents([extraire(f, tessdata=None)], aujourd_hui=dt.date(2026, 1, 15))
    rub = [x[0] for x in an.resume]
    assert 5 <= len(an.resume) <= 20
    assert {"Parc", "Orona", "Années de construction", "Remise des offres", "Visite"} <= set(rub)
    assert rub.index("Parc") < rub.index("Remise des offres")  # le parc d'abord
    assert all(s in ("", "OK", "ATTENTION", "ALERTE") and len(t) <= 240 for _, t, s in an.resume)


@pytest.mark.skipif(not DEMO.exists(), reason="démo absente")
def test_resume_demo_inventaire():
    docs = [extraire(f, tessdata=None) for f in sorted(DEMO.iterdir()) if f.is_file()]
    an = analyser_documents(docs, aujourd_hui=dt.date(2026, 1, 15))
    parc = dict((r, t) for r, t, _ in an.resume)["Parc"]
    assert "appareil" in parc


@pytest.mark.parametrize("f", FICHIERS, ids=lambda f: f.name)
def test_texte_redige(f):
    an = analyser_documents([extraire(f, tessdata=None)], aujourd_hui=dt.date(2026, 1, 15))
    titres = [t for t, _ in an.resume_texte]
    assert titres[:3] == ["Le marché", "Les ascenseurs", "Pour remettre offre"]
    assert all(p.endswith(".") and len(p) > 20 for _, p in an.resume_texte)
