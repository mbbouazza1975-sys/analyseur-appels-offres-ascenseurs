# -*- coding: utf-8 -*-
"""Le moteur web (web/moteur.js, exécuté par Node) doit donner exactement les mêmes résultats que le moteur Python."""
from pathlib import Path

import pytest

from parite_js import comparer, node_disponible

ICI = Path(__file__).resolve().parent
RACINE = ICI.parent
CAS = [[p] for p in sorted((ICI / "corpus").glob("*.txt"))]
DEMO = sorted((RACINE / "demo (fictif)").glob("*.*"))
if DEMO:
    CAS.append(DEMO)
CAS += [[p] for p in sorted((RACINE / "exemples").rglob("*.*"))
        if p.suffix.lower() in (".pdf", ".doc", ".docx", ".xlsx") and "_corriges" not in p.parts]
# dossier complet (plusieurs fichiers ensemble : contradictions, checklist, synthèse)
CAS += [sorted(f for f in d.iterdir() if f.suffix.lower() in (".pdf", ".doc", ".docx", ".xlsx"))
        for d in sorted((RACINE / "exemples").glob("*")) if d.is_dir() and not d.name.startswith("_")
        and sum(1 for f in d.iterdir() if f.suffix.lower() in (".pdf", ".doc", ".docx", ".xlsx")) > 1]


@pytest.mark.skipif(not node_disponible(), reason="Node.js absent")
@pytest.mark.parametrize("fichiers", CAS, ids=lambda f: f[0].name)
def test_parite_python_js(fichiers, tmp_path):
    ecarts = comparer(fichiers, tmp=tmp_path)
    assert not ecarts, "\n".join(ecarts[:30])
