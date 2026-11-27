# -*- coding: utf-8 -*-
"""Fabrique un petit appel d'offres FICTIF (PDF + annexe texte) pour tester le moteur.

Toutes les données (commune, noms, numéros) sont inventées.
Usage : python tests/fabriquer_demo.py <dossier_de_sortie>
"""
from __future__ import annotations

import sys
from pathlib import Path

import pymupdf

PAGES = [
    """CAHIER SPÉCIAL DES CHARGES N° CSC-2027/014

Objet du marché : Modernisation de deux ascenseurs et contrat d'entretien omnium.

Pouvoir adjudicateur : Commune de Testville.

Procédure négociée sans publication préalable. Le présent marché comprend 2 ascenseurs situés rue de l'Exemple 12, 1000 Bruxelles.

Table des matières
Article 12 - Pénalités ..................................... 5

Les offres doivent parvenir au plus tard le 15/01/2027 à 11h00 via la plateforme e-Tendering. L'offre est signée au moyen d'une signature électronique qualifiée.

Les questions peuvent être posées jusqu'au 05/01/2027 inclus.

La séance d'ouverture des offres aura lieu le 15 janvier 2027 à 11h30.

Les soumissionnaires restent engagés par leur offre pendant un délai de validité de 120 jours de calendrier.""",

    """Article 4 - Visite des lieux

Une visite des lieux est obligatoire, sous peine de nullité de l'offre. Les visites auront lieu le 18/12/2026 à 10h00 ou le 22/12/2026 à 14h00. Rendez-vous à prendre auprès de M. Jean Exemple, tél. 02 123 45 67, jean.exemple@testville.be.

L'attestation de visite doit être jointe à l'offre.

Pour toute question technique : Mme Sophie Test, 0470 12 34 56, sophie.test@bureau-etudes.be.

L'offre doit contenir le métré récapitulatif complété et l'attestation ONSS.

Le numéro d'entreprise du pouvoir adjudicateur est le 0123.456.789.""",

    """Article 8 - Contrat d'entretien

Le contrat d'entretien omnium comprend 12 visites d'entretien par an. Le prestataire assure une permanence 24h/24 et 7j/7, y compris les dimanches et jours fériés.

En cas de personnes bloquées, le délai de désincarcération est de 30 minutes maximum. Le délai d'intervention en cas de panne est de 2 heures après l'appel.

Les pièces d'usure, les câbles et le moteur sont inclus dans le prix de l'entretien. Le vandalisme est exclu du contrat d'entretien.

Le prestataire reprend les installations dans l'état où elles se trouvent, sans réserve.

Le contrat d'entretien est conclu pour une durée de 5 ans, avec un préavis de 6 mois.

Le prestataire assiste aux visites de l'organisme agréé.""",

    """Article 12 - Pénalités

En cas de retard d'exécution, une amende de 250 € par jour de calendrier est appliquée, plafonnée à 10 % du montant du marché.

En cas de dépassement du délai de désincarcération, une pénalité de 500 EUR par infraction est due.

Pour tout manquement aux obligations de rapport, une pénalité forfaitaire sera appliquée.

Le cautionnement s'élève à 5 % du montant initial du marché. Le paiement est effectué dans les 30 jours de calendrier.

Article 15 - Travaux

L'armoire de commande doit être remplacée par une armoire à variateur de fréquence de marque Schindler ou équivalent.

En option, le remplacement des portes palières.

Les travaux sont conformes aux normes EN 81-20 et EN 81-80.

Voir l'Annexe B pour le métré et l'Annexe A pour l'inventaire.

Annexe technique : l'entretien est trimestriel.""",

    """Artikel 20 - Nederlandstalige bepalingen

De uiterste datum voor indiening van de offertes is 15/01/2027.

Bij laattijdige uitvoering wordt een boete van 100 euro per dag toegepast.""",
]


def fabriquer(dossier: Path) -> Path:
    dossier.mkdir(parents=True, exist_ok=True)
    pdf = pymupdf.open()
    for texte in PAGES:
        page = pdf.new_page(width=595, height=842)
        police = Path(r"C:\Windows\Fonts\arial.ttf")
        if police.exists():  # police complète : le symbole € est correctement encodé
            page.insert_textbox(pymupdf.Rect(50, 50, 545, 800), texte, fontsize=10, fontname="arial",
                                fontfile=str(police))
        else:
            page.insert_textbox(pymupdf.Rect(50, 50, 545, 800), texte.replace("€", "EUR"), fontsize=10, fontname="helv")
    # page « scannée » : uniquement un dessin, aucun texte
    page = pdf.new_page(width=595, height=842)
    page.draw_rect(pymupdf.Rect(100, 100, 400, 300), color=(0, 0, 0), fill=(0.8, 0.8, 0.8))
    chemin = dossier / "CSC-2027-014 Cahier des charges.pdf"
    pdf.save(chemin)
    pdf.close()
    (dossier / "Annexe A - Inventaire.txt").write_text(
        "Inventaire des installations.\n\nAscenseur 1 : Otis, 1995, 630 kg, 8 personnes, 6 niveaux.\n"
        "Ascenseur 2 : Otis, 1995, 630 kg, 8 personnes, 6 niveaux.\n", encoding="utf-8")
    return dossier


if __name__ == "__main__":
    print(fabriquer(Path(sys.argv[1] if len(sys.argv) > 1 else "demo")))
