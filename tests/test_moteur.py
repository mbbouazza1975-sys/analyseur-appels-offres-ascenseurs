# -*- coding: utf-8 -*-
import datetime as dt
from pathlib import Path

import pytest

from tender_analyzer.extraction import extraire, lister_fichiers
from tender_analyzer.export_excel import exporter_excel
from tender_analyzer.moteur import A_CONFIRMER, TROUVE, analyser_documents, decouper_phrases, email_questions

from fabriquer_demo import fabriquer


@pytest.fixture(scope="module")
def an(tmp_path_factory):
    d = fabriquer(tmp_path_factory.mktemp("demo"))
    docs = [extraire(f, tessdata=None) for f in lister_fichiers([str(d)])]
    return analyser_documents(docs, aujourd_hui=dt.date(2026, 11, 26))


def cle(an, c):
    return [r for r in an.resultats if r.cle == c]


def test_visite_obligatoire(an):
    st = cle(an, "visite_statut")[0]
    assert st.valeur == "OBLIGATOIRE" and st.statut == TROUVE
    assert {r.valeur for r in cle(an, "date_visite")} == {"18/12/2026 à 10:00", "22/12/2026 à 14:00"}
    assert cle(an, "visite_attestation")[0].valeur == "À JOINDRE À L'OFFRE"
    assert any("VISITE OBLIGATOIRE" in t for _, t in an.alertes)


def test_dates(an):
    remise = cle(an, "date_remise_offres")
    assert any(r.valeur == "15/01/2027 à 11:00" and r.page == 1 for r in remise)
    assert any(r.page == 5 for r in remise), "date en néerlandais"
    assert not any(r.categorie == "Contradictions" and r.element.startswith("Date limite de remise") for r in an.resultats)
    assert cle(an, "date_questions")[0].valeur == "05/01/2027"
    assert cle(an, "date_ouverture")[0].valeur == "15/01/2027 à 11:30"
    assert cle(an, "duree_validite_offre")[0].donnee == "120 jours de calendrier"


def test_contacts(an):
    contacts = cle(an, "contact")
    tout = " ".join(r.valeur for r in contacts)
    assert "jean.exemple@testville.be" in tout and "Jean Exemple" in tout and "02 123 45 67" in tout
    assert "sophie.test@bureau-etudes.be" in tout and "0470 12 34 56" in tout
    assert "0123.456.789" not in tout, "le n° d'entreprise n'est pas un téléphone"
    assert any("Visite" in r.element for r in contacts)


def test_maintenance(an):
    assert an.maintenance_presente
    freqs = {r.donnee for r in cle(an, "mnt_frequence")}
    assert freqs == {"12", "4"}
    assert any(r.categorie == "Contradictions" and "entretien" in r.element for r in an.resultats)
    assert cle(an, "duree_desincarceration")[0].donnee == "30 minutes"
    assert cle(an, "duree_delai_intervention")[0].donnee == "2 heures"
    assert cle(an, "mnt_permanence")
    assert cle(an, "mnt_reprise")
    assert cle(an, "mnt_exclu") and cle(an, "mnt_inclus")
    assert cle(an, "duree_duree_contrat")[0].donnee == "5 ans"
    assert cle(an, "duree_preavis")[0].donnee == "6 mois"


def test_penalites(an):
    pens = cle(an, "penalite")
    assert all(r.page != 1 for r in pens), "la table des matières ne doit pas produire de pénalité"
    v = " ".join(r.valeur for r in pens)
    assert "250 €" in v and "500 EUR" in v and "100 euro" in v
    retard = next(r for r in pens if "250 €" in r.valeur)
    assert retard.donnee == "plafond"
    sans = [r for r in pens if r.statut == A_CONFIRMER]
    assert sans and "MONTANT NON PRÉCISÉ" in sans[0].valeur


def test_eliminatoire_documents_annexes(an):
    assert cle(an, "eliminatoire")
    assert cle(an, "joindre")
    assert [r.donnee for r in cle(an, "annexe_absente")] == ["annexe B"]
    assert [r.donnee for r in cle(an, "annexe_presente")] == ["annexe A"]


def test_page_scannee_signalee(an):
    pdf = next(d for d in an.documents if d.nom.endswith(".pdf"))
    assert [p.numero for p in pdf.pages_non_analysees] == [6]
    assert any("NON ANALYSÉE" in t for _, t in an.alertes)


def test_technique(an):
    tr = cle(an, "travaux")
    armoire = next(r for r in tr if r.element.startswith("Armoire"))
    assert "OBLIGATOIRE" in armoire.valeur and "Schindler" in armoire.remarque and "équivalent" in armoire.remarque
    assert any(r.element == "Portes palières" and "OPTION" in r.valeur for r in tr)
    assert {"EN81-20", "EN81-80"} <= {r.donnee.upper() for r in cle(an, "norme")}
    assert {r.donnee for r in cle(an, "nb_ascenseurs")} >= {"2"}


def test_questions_email_export(an, tmp_path):
    assert any("pénalité" in q.question for q in an.questions)
    assert any("entretien" in q.question.lower() and "valeurs différentes" in q.question for q in an.questions)
    mail = email_questions(an)
    assert "CSC-2027/014" in mail and "Madame, Monsieur" in mail
    sortie = tmp_path / "analyse.xlsx"
    exporter_excel(an, str(sortie))
    assert sortie.stat().st_size > 5000


def test_phrases_abreviations():
    ph = decouper_phrases("Contact : M. Dupont. Tél. 02 123 45 67. Fin.")
    assert ph[0].startswith("Contact : M. Dupont")
