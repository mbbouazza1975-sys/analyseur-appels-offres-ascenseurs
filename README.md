# Analyseur d'appels d'offres ascenseurs

Outil d'aide à la remise d'offre pour les **appels d'offres ascenseurs** (Belgique, FR + NL) :
modernisation, remplacement complet, **contrat de maintenance**.

Déposez les documents de l'appel d'offres (PDF, Word `.doc`/`.docx`, Excel…). L'outil vous sort en quelques secondes :

- les **alertes** : visite obligatoire, date limite de remise (J-x), clauses éliminatoires, contradictions entre documents ;
- l'**administratif** : référence, objet, pouvoir adjudicateur, procédure, critères d'attribution, mode de dépôt ;
- les **contacts** (visite, questions, auteur de projet, fonctionnaire dirigeant…) ;
- la **maintenance** : type de contrat, nombre de visites par an, délais d'intervention et de désincarcération, 24h/24, prestations incluses à chiffrer, contraintes horaires ;
- les **pénalités** (montant, unité, plafond, renvois aux articles de l'AR) et clauses financières ;
- la **technique** : fiches des appareils, travaux demandés, normes citées, appareils exclus ;
- les **questions à poser** au client, avec un e-mail prêt à copier ; un **rapport Excel**.

**Résumé décisionnel** en tête (≤ 20 lignes, « faut-il répondre ? ») : le marché, le parc (marques, nombre, années de
construction, part Orona, appareils par lot), puis les règles de remise (date J-xx, visite, pièces, garanties, entretien,
pénalités), avec un code couleur ALERTE / ATTENTION / OK. Le détail suit dans les onglets.

Programme Windows : bouton **« Analyser un dossier… »** → tous les documents du dossier (sous-dossiers compris) sont
analysés et les rapports `Rapport analyse - <dossier> - AAAA-MM-JJ.xlsx` et `.html` (page autonome, imprimable) sont
enregistrés automatiquement dans ce dossier, avec une notification Windows à la fin.

Chaque résultat indique **l'extrait original, le fichier et la page**, et un statut : TROUVÉ / À CONFIRMER / NON TROUVÉ.

> **100 % hors ligne, sans IA.** L'analyse se fait par règles (mots-clés FR/NL, motifs de dates, montants, délais…).
> Aucun document ne quitte votre ordinateur. Les résultats restent à valider en lisant les extraits.

## Installer

### Option 1 — Application web installable (recommandé, tous ordinateurs)

1. Ouvrez **https://mbbouazza1975-sys.github.io/analyseur-appels-offres-ascenseurs/** dans Edge ou Chrome.
2. Cliquez sur **« Installer l'application sur cet ordinateur »** (ou sur l'icône ⊕ dans la barre d'adresse).
3. L'application apparaît dans le menu Démarrer ; elle fonctionne ensuite **sans connexion Internet**.

Rien n'est installé sur le système (pas de droits administrateur nécessaires). Limite : pas d'OCR des PDF scannés
(ils sont signalés « NON ANALYSÉE »).

### Option 2 — Programme Windows (avec OCR des PDF scannés)

1. Page **[Releases](../../releases/latest)** → téléchargez `AnalyseurAO-Windows.zip`.
2. Clic droit → *Extraire tout*, puis double-cliquez sur `AnalyseurAO.exe`.
3. Si Windows affiche « Windows a protégé votre ordinateur » : *Informations complémentaires* → *Exécuter quand même*
   (programme non signé numériquement).

## Améliorer les règles

Les mots-clés et synonymes (FR + NL) sont dans [`tender_analyzer/regles.yaml`](tender_analyzer/regles.yaml).
Après une modification poussée sur GitHub, l'application web se met à jour automatiquement ;
pour le programme Windows, créez une nouvelle version (`git tag v0.x.y` puis `git push --tags`).

Une formulation n'est pas reconnue ? Ouvrez une *Issue* avec la phrase exacte (sans données confidentielles).

## Construire (développeurs)

```powershell
pip install -r requirements.txt
python -m pytest tests          # tests sur un appel d'offres fictif
python web/construire_web.py    # régénère site/ (application web) — bibliothèques dans site/lib/
construire_exe.bat              # programme Windows dans dist/ (OCR : fichiers fra/nld dans tessdata/)
```

Structure : `tender_analyzer/` (moteur Python + interface Windows), `web/` (moteur JavaScript + gabarit),
`site/` (application web publiée), `tests/` (tests et appel d'offres fictif).

Bibliothèques tierces incluses dans `site/lib/` : pdf.js (Apache-2.0), mammoth.js (BSD-2-Clause), SheetJS CE (Apache-2.0).
