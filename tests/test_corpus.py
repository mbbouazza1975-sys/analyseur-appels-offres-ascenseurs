# -*- coding: utf-8 -*-
"""Corpus de test indépendant : documents FICTIFS (FR / NL) au format « texte extrait d'un PDF ».

Chaque fichier de tests/corpus/*.txt a ses valeurs attendues dans tests/corpus/attendu.json.
Un test par (fichier, champ) : un échec indique ce que le moteur ne trouve pas (encore).
"""
import datetime as dt
import json
import re
from functools import lru_cache
from pathlib import Path

import pytest

from tender_analyzer.extraction import extraire
from tender_analyzer.moteur import A_CONFIRMER, NON_TROUVE, TROUVE, analyser_documents, norm

CORPUS = Path(__file__).resolve().parent / "corpus"
ATTENDU = {k: v for k, v in json.loads((CORPUS / "attendu.json").read_text(encoding="utf-8")).items()
           if not k.startswith("_")}
AUJOURD_HUI = dt.date(2026, 1, 15)

CLES_DUREE = ("duree_duree_contrat", "duree_delai_execution")


@lru_cache(maxsize=None)
def analyse(fichier: str):
    doc = extraire(CORPUS / fichier, tessdata=None)
    return analyser_documents([doc], aujourd_hui=AUJOURD_HUI)


def res(an, cle):
    return [r for r in an.resultats if r.cle == cle]


def textes(rs):
    return [f"{r.valeur} {r.donnee}" for r in rs]


def resume(rs, n=6):
    vals = [f"{r.valeur!r} [{r.statut}]" for r in rs[:n]]
    return "; ".join(vals) + (" …" if len(rs) > n else "") if vals else "aucun résultat"


def contient(fragment, texte):
    """Comparaison insensible à la casse et aux accents ; un fragment numérique doit être un nombre entier isolé."""
    f, t = norm(fragment).strip(), norm(texte)
    if re.fullmatch(r"\d+", f):
        return re.search(r"(?<![\d.,])" + f + r"(?![\d])", t) is not None
    return f in t


def chiffres(s):
    return re.sub(r"\D", "", s)


# ---------------------------------------------------------------- vérifications par champ
def v_date_remise_offres(an, att):
    rs = [r for r in res(an, "date_remise_offres") if r.statut in (TROUVE, A_CONFIRMER)]
    vals = [r.valeur for r in rs]
    ok = att in vals if " à " in att else any(v == att or v.startswith(att + " à ") for v in vals)
    assert ok, f"attendu {att!r} ; obtenu : {resume(rs)}"


def v_pas_date_remise(an, att):
    vals = [r.valeur for r in res(an, "date_remise_offres")]
    fautives = [v for v in vals if any(v.startswith(d) for d in att)]
    assert not fautives, f"dates prises à tort pour la remise : {fautives}"


def _v_cle(cle):
    def v(an, att):
        rs = res(an, cle)
        assert any(contient(att, t) for t in textes(rs)), f"attendu « {att} » dans {cle} ; obtenu : {resume(rs)}"
    return v


v_objet_contient = _v_cle("id_objet")
v_pa_contient = _v_cle("id_pa")
v_procedure_contient = _v_cle("id_procedure")


def v_duree_contient(an, att):
    rs = [r for r in an.resultats if r.cle in CLES_DUREE]
    assert any(contient(att, t) for t in textes(rs)), f"attendu « {att} » dans {CLES_DUREE} ; obtenu : {resume(rs)}"


def v_visite(an, att):
    rs = res(an, "visite_statut")
    assert rs, "aucun résultat visite_statut"
    assert norm(rs[0].valeur).startswith(norm(att)), f"attendu {att!r} ; obtenu {rs[0].valeur!r}"


def v_maintenance(an, att):
    assert an.maintenance_presente is att, f"attendu {att} ; obtenu {an.maintenance_presente}"


def v_nb_ascenseurs(an, att):
    rs = res(an, "nb_ascenseurs")
    if att is None:
        assert not [r for r in rs if r.statut == TROUVE], f"aucun nombre attendu ; obtenu : {resume(rs)}"
    else:
        assert any(r.valeur == att or r.donnee == att for r in rs), f"attendu {att!r} ; obtenu : {resume(rs)}"


def v_critere_contient(an, att):
    rs = res(an, "id_critere")
    tout = " | ".join(textes(rs))
    manquants = [f for f in att if not contient(f, tout)]
    assert not manquants, f"fragments manquants {manquants} dans id_critere ; obtenu : {resume(rs)}"


def v_critere_exclu(an, att):
    rs = res(an, "id_critere")
    fautifs = [f for f in att if any(norm(f) in norm(t) for t in textes(rs))]
    assert not fautifs, f"champ de modèle non rempli repris comme critère : {fautifs}"


def v_contact_contient(an, att):
    rs = res(an, "contact")
    vals = [r.valeur + " " + r.donnee for r in rs]
    manquants = []
    for x in att:
        if "@" in x:
            ok = any(x.lower() in v.lower() for v in vals)
        else:  # téléphone : on compare les 8 derniers chiffres (indépendant de 0 / +32 / espaces)
            ok = any(chiffres(x)[-8:] in chiffres(v) for v in vals)
        if not ok:
            manquants.append(x)
    assert not manquants, f"contacts manquants {manquants} ; obtenu : {resume(rs)}"


def v_contact_exclu(an, att):
    rs = res(an, "contact")
    fautifs = [x for x in att if any(chiffres(x) in chiffres(r.valeur) for r in rs)]
    assert not fautifs, f"n° d'entreprise pris pour un téléphone : {fautifs}"


VERIFS = {k[2:]: f for k, f in globals().items() if k.startswith("v_") and callable(f)}

CAS = [pytest.param(fichier, champ, val, id=f"{fichier[:2]}-{champ}")
       for fichier, attendus in ATTENDU.items() for champ, val in attendus.items()]


def test_corpus_complet():
    fichiers = sorted(p.name for p in CORPUS.glob("*.txt"))
    assert fichiers == sorted(ATTENDU), "attendu.json et les fichiers du corpus ne correspondent pas"
    inconnus = {c for a in ATTENDU.values() for c in a} - set(VERIFS)
    assert not inconnus, f"champs sans vérification : {inconnus}"


@pytest.mark.parametrize("fichier,champ,attendu", CAS)
def test_champ(fichier, champ, attendu):
    VERIFS[champ](analyse(fichier), attendu)


@pytest.mark.parametrize("fichier", [f for f, a in ATTENDU.items() if a.get("date_remise_offres")],
                         ids=lambda f: f[:2])
def test_synthese_date_remise(fichier):
    lignes = [l for l in analyse(fichier).synthese if l[0] == "DATE LIMITE DE REMISE"]
    assert lignes, "ligne DATE LIMITE DE REMISE absente de la synthèse"
    rubrique, valeur, statut, source = lignes[0]
    assert statut != NON_TROUVE, f"synthèse : {valeur!r} [{statut}] (attendu {ATTENDU[fichier]['date_remise_offres']!r})"
