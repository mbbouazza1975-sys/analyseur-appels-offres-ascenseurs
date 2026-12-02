# -*- coding: utf-8 -*-
"""Moteur d'analyse PAR RÈGLES des appels d'offres ascenseurs. Aucune IA.

Principe : le texte est découpé en phrases ; chaque détecteur cherche des mots-clés
(regles.yaml, FR + NL) et des motifs (dates, durées, montants, téléphones…). Chaque résultat
garde la phrase d'origine, le fichier et la page. Une information ambiguë reste « À CONFIRMER ».
"""
from __future__ import annotations

import datetime as dt
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .extraction import DocumentExtrait, Page

TROUVE = "TROUVÉ"
A_CONFIRMER = "À CONFIRMER"
NON_TROUVE = "NON TROUVÉ"
NON_PRECISE = "NON PRÉCISÉ DANS LES DOCUMENTS"
NIVEAUX = ["CRITIQUE", "ÉLEVÉ", "MOYEN", "FAIBLE", "INFO"]

CATEGORIES = ["Administratif & dates", "Visite", "Contacts", "Éliminatoire & documents", "Maintenance",
              "Pénalités", "Clauses financières", "Technique & travaux", "Contradictions", "Inventaire"]

def chemin_regles() -> Path:
    """regles.yaml à côté du programme (.exe) s'il existe — modifiable par l'utilisateur —, sinon celui du code."""
    from .extraction import dossier_application
    externe = dossier_application() / "regles.yaml"
    return externe if externe.exists() else Path(__file__).with_name("regles.yaml")


CHEMIN_REGLES = Path(__file__).with_name("regles.yaml")


# ======================================================================= utilitaires texte
def norm(s: str) -> str:
    """Minuscules, sans accents, MÊME LONGUEUR que l'original (positions réutilisables)."""
    out = []
    for c in s:
        d = "".join(x for x in unicodedata.normalize("NFD", c) if unicodedata.category(x) != "Mn")
        out.append(d[:1] if d else c)
    return "".join(out).lower().replace("’", "'").replace("‘", "'")


class MotsCles:
    def __init__(self, mots):
        mots = sorted({norm(str(m)).strip() for m in (mots or []) if str(m).strip()}, key=len, reverse=True)
        # accord toléré : pluriel / féminin (visite → visites, plafonné → plafonnée(s), compris → comprise)
        self.re = (re.compile(r"(?<![a-z0-9])(?:" + "|".join(re.escape(m) for m in mots) + r")(?:e?s|e|x|en)?(?![a-z0-9])")
                   if mots else None)

    def cherche(self, n: str) -> bool:
        return bool(self.re and self.re.search(n))

    def trouve(self, n: str) -> list[re.Match]:
        return list(self.re.finditer(n)) if self.re else []

    def premier(self, n: str) -> str:
        m = self.re.search(n) if self.re else None
        return m.group() if m else ""


@dataclass
class Phrase:
    texte: str
    n: str
    page: Page
    avant: str = ""
    apres: str = ""
    ctx: str = ""      # les 3 phrases précédentes (rôle d'un contact, titre de section…)
    i: int = 0         # rang global de la phrase
    prec: list = field(default_factory=list)  # 5 phrases précédentes, la plus proche d'abord
    suiv: list = field(default_factory=list)  # 10 phrases suivantes (tableaux : une cellule par ligne)

    @property
    def extrait(self) -> str:
        parts = []
        if self.avant:
            parts.append("[…] " + self.avant[-220:])
        parts.append("»» " + self.texte + " ««")
        if self.apres:
            parts.append(self.apres[:220] + " […]")
        return " ".join(parts)


@dataclass
class Resultat:
    categorie: str
    element: str
    valeur: str
    statut: str
    niveau: str = "INFO"
    extrait: str = ""
    fichier: str = ""
    page: int = 0
    localisation: str = ""
    chemin: str = ""
    remarque: str = ""
    note: str = ""
    surligner: str = ""
    cle: str = ""
    donnee: str = ""
    est_pdf: bool = False
    ordre: int = -1

    @property
    def source(self) -> str:
        return f"{self.fichier}, {self.localisation}" if self.fichier else ""


@dataclass
class Question:
    priorite: str
    question: str
    raison: str
    source: str
    risque: str


@dataclass
class Analyse:
    documents: list[DocumentExtrait]
    resultats: list[Resultat] = field(default_factory=list)
    questions: list[Question] = field(default_factory=list)
    alertes: list[tuple[str, str]] = field(default_factory=list)
    synthese: list[tuple[str, str, str, str]] = field(default_factory=list)
    tableaux: list[dict] = field(default_factory=list)  # {titre, type, colonnes, lignes, source}
    maintenance_presente: bool = False
    nb_phrases: int = 0
    langue: str = ""
    resume: list = field(default_factory=list)  # (rubrique, texte, signal) — résumé décisionnel ≤ 20 lignes
    resume_texte: list = field(default_factory=list)  # [(titre, paragraphe)] — le même résumé, rédigé
    date_analyse: str = ""

    def par_categorie(self, cat: str) -> list[Resultat]:
        return [r for r in self.resultats if r.categorie == cat]

    def par_cle(self, cle: str, statut: str | None = None) -> list[Resultat]:
        return [r for r in self.resultats if r.cle == cle and (statut is None or r.statut == statut)]


# ======================================================================= découpage en phrases
ABREV = re.compile(r"(?:\b(?:M|Mr|Mme|Mlle|Dhr|Mevr|art|Art|p|n°|tél|Tél|tel|Tel|cf|ex|min|max|Min|Max|MIN|MAX|"
                   r"env|Env|réf|Réf|"
                   r"env|Ir|Ing|St|av|bd|nr|Nr|blz|vb|bijv|resp|jan|fév|févr|janv|sept|oct|nov|déc|al|ch|chap)\.)$")
RE_TOC = re.compile(r"\.{5,}|…{2,}|(?:\. ){4,}|_{6,}"
                    r"|^(?:[IVX]+|\d+)(?:\.\d+)*\.?\s+[^.;:|]{3,90}?\s+\d{1,3}$"   # « I.7 Visite des lieux 5 »
                    r"|^(?:annexe|bijlage)\s+\w{1,4}\s*:.{3,80}\s\d{1,3}$", re.I)   # « ANNEXE B: ATTESTATION 21 »
RE_REF_LEGALE = re.compile(r"(?:loi|arrete royal|a\.r\.|ar|decret|ordonnance|code|directive|wet|kb|k\.b\.|"
                           r"koninklijk besluit|besluit)\s+(?:du|van)\s*$")
RE_TITRE_SECTION = re.compile(r"^[^.;:!?]{2,60}$")  # ligne courte sans ponctuation = titre
# « Voorwerp van de opdracht        Raamovereenkomst … » (mise en page en colonnes) → « Voorwerp van de opdracht : … »
RE_COLONNE = re.compile(r"^(\s*)([A-ZÀ-Ý][\w'’()/\-]*(?: [\w'’()/\-]+){0,5}?)[ \t]{3,}(?=\S)(?!\d+\s*$)(.*\S.*)$")
# titre de section numéroté : « 24.3. Inhoud van de offerte », « Article 12 - Pénalités », « DEEL II. … »
RE_TITRE_NUM = re.compile(r"^\s*(?:(?:deel|partie|titre|hoofdstuk|chapitre|article|artikel|art\.)\s+)?(?:[IVX]+|\d{1,2})"
                          r"(?:\.\d{1,2})*\.?\s*[-–:]?\s+[A-Za-zÀ-ÿ]", re.I)
RE_PUCE = re.compile(r"^\s*(?:[-•–▪○*·]|[a-z]\)|\d{1,2}[).](?![\d.]))\s*")


def decouper_phrases(texte: str) -> list[str]:
    texte = texte.replace("\r", "").replace(" ", " ").replace(" ", " ")
    texte = re.sub("[\ue000-\uf8ff]", "•", texte)  # puces de police Symbol (zone privée Unicode)
    texte = "\n".join("" if RE_LIGNE_SOMMAIRE.match(l) else RE_COLONNE.sub(r"\1\2 : \3", l) for l in texte.split("\n"))
    phrases: list[str] = []
    for bloc in re.split(r"\n\s*\n", texte):
        bloc = re.sub(r"(\w)-\n(?=[a-zà-ÿ])", r"\1", bloc)
        lignes_bloc = [l.strip() for l in bloc.split("\n") if l.strip()]
        for lignes in paragraphes(lignes_bloc):
            phrases.extend(_phrases_paragraphe(lignes))
    return [p.strip() for p in phrases if p.strip()]


RE_LIGNE_LIBELLE = re.compile(r"^[A-ZÀ-Ý][\w'’ ()/\-]{1,40}?\s?:(?:\s|$)")  # « Duur: 48 maand », « Objet : »
# ligne de table des matières : « 14.   PLAATSBEZOEK OF INFORMATIESESSIE          15 » (un seul grand blanc avant le n° de page)
# n° arabe suivi d'un point (« 14. », « 2.3 ») : « 2   Kwaliteit …   35 » est une ligne de tableau de critères
RE_LIGNE_SOMMAIRE = re.compile(r"^\s*(?:(?:deel|partie|titre|hoofdstuk|chapitre)\s+)?(?:[IVX]+\.?|\d{1,2}(?:\.\d{1,2})*\.|\d{1,2}(?:\.\d{1,2})+)\s+"
                               r"\S+(?: \S+)*?\s{3,}\d{1,3}\s*$", re.I)
RE_NUM_SEUL = re.compile(r"^\s*(?:§\s*\d{1,2}\.?|(?:[IVX]+|\d{1,2})(?:\.\d{1,2})*\.)\s*$")  # « 24.3. », « §1. »
RE_DEBUT_LIGNE = re.compile(r"^[A-ZÀ-Ý0-9«\"(•\-–]")


def paragraphes(lignes: list[str]) -> list[list[str]]:
    """Regroupe les lignes d'un bloc en paragraphes (le texte d'un PDF n'a pas toujours de ligne vide entre eux) :
    coupure après une ligne finie par « : », avant une ligne « Libellé : valeur », après une ligne nettement plus
    courte que les autres (fin de paragraphe, titre, cellule de tableau) suivie d'une majuscule."""
    if len(lignes) < 2:
        return [lignes] if lignes else []
    maxi = max(len(l) for l in lignes)
    paras: list[list[str]] = []
    cour: list[str] = []
    for l in lignes:
        if cour:
            prec = cour[-1]
            nouveau = bool(RE_DEBUT_LIGNE.match(l))
            if RE_NUM_SEUL.match(prec):
                pass  # « 24.3. » ↵ « Inhoud van de offerte » : même titre
            elif (prec.endswith(":") or RE_LIGNE_LIBELLE.match(l)
                    or (nouveau and (maxi < 50 or len(prec) < 0.6 * maxi))  # bloc de lignes courtes : en-tête
                    or (nouveau and RE_LIGNE_LIBELLE.match(prec) and len(prec) < 0.75 * maxi)):
                paras.append(cour)
                cour = []
        cour.append(l)
    paras.append(cour)
    return paras


def _phrases_paragraphe(lignes: list[str]) -> list[str]:
    phrases: list[str] = []
    joint = re.sub(r"\s+", " ", " ".join(lignes)).strip()
    parts = re.split(r"(?<=[.;!?])\s+(?=[A-ZÀ-Ý0-9«\"(•\-–])", joint)
    fusion: list[str] = []
    for p in parts:
        if fusion and (ABREV.search(fusion[-1]) or RE_NUM_SEUL.match(fusion[-1])):
            fusion[-1] += " " + p
        else:
            fusion.append(p)
    for p in fusion:
        if len(p) > 600 and len(lignes) > 1:  # tableau ou liste sans ponctuation
            phrases.extend(l for l in lignes if l)
            break
    else:
        phrases.extend(fusion)
    return phrases


# ======================================================================= motifs communs
MOIS = {"janvier": 1, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6, "juillet": 7, "aout": 8,
        "septembre": 9, "octobre": 10, "novembre": 11, "decembre": 12, "januari": 1, "februari": 2,
        "maart": 3, "april": 4, "mei": 5, "juni": 6, "juli": 7, "augustus": 8, "oktober": 10,
        "january": 1, "february": 2, "march": 3, "june": 6, "july": 7, "august": 8, "october": 10}
RE_DATE_NUM = re.compile(r"(?<![\d.,/])([0-3]?\d)\s?([/.\-])\s?([01]?\d)\s?\2\s?(\d{4}|\d{2})(?!\d|/|[.,]\d)")
RE_DATE_TXT = re.compile(r"(?<![a-z0-9])(1er|[0-3]?\d)\s+(" + "|".join(sorted(MOIS, key=len, reverse=True))
                         + r")\.?\s+(\d{4})(?!\d)")
RE_HEURE = re.compile(r"(?<![\d/.,])([01]?\d|2[0-3])\s*(?:h|u|:|heures?|uur|\.(?=[0-5]\d\s*(?:uur|u|h)\b))\s*([0-5]\d)?"
                      r"(?![\d/])")

NOMBRES = {"un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6, "sept": 7, "huit": 8,
           "neuf": 9, "dix": 10, "onze": 11, "douze": 12, "quinze": 15, "vingt": 20, "trente": 30,
           "quarante": 40, "quarante-cinq": 45, "soixante": 60, "nonante": 90, "cent": 100,
           "een": 1, "twee": 2, "drie": 3, "vier": 4, "vijf": 5, "zes": 6, "zeven": 7, "acht": 8,
           "negen": 9, "tien": 10, "twaalf": 12, "vijftien": 15, "twintig": 20, "dertig": 30, "zestig": 60,
           "veertig": 40, "vijftig": 50, "zeventig": 70, "tachtig": 80, "negentig": 90, "honderd": 100,
           "septante": 70, "quatre-vingts": 80, "quatre-vingt-dix": 90, "nonante": 90, "cinquante": 50}
NUM = r"(\d{1,4}(?:[.,]\d+)?|" + "|".join(sorted(NOMBRES, key=len, reverse=True)) + r")"
UNITES = {"jours": "jours", "jour": "jours", "j": "jours", "jc": "jours calendrier", "jo": "jours ouvrables", "dagen": "jours", "dag": "jours",
          "werkdagen": "jours ouvrables", "kalenderdagen": "jours calendrier", "mois": "mois", "maanden": "mois",
          "maand": "mois", "ans": "ans", "an": "ans", "annees": "ans", "annee": "ans", "jaar": "ans", "jaren": "ans",
          "semaines": "semaines", "semaine": "semaines", "weken": "semaines", "week": "semaines",
          "heures": "heures", "heure": "heures", "h": "heures", "uren": "heures", "uur": "heures", "u": "heures",
          "minutes": "minutes", "minute": "minutes", "min": "minutes", "minuten": "minutes"}
UNITES_NL = {"dagen", "dag", "werkdagen", "kalenderdagen", "maanden", "maand", "jaar", "jaren", "weken", "uren", "uur",
             "minuten"}
RE_DUREE = re.compile(r"(?<![a-z0-9,.])" + NUM + r"\s*(?:\(\s*\d+\s*\)\s*)?("
                      + "|".join(sorted(UNITES, key=len, reverse=True))
                      + r")(?![a-z0-9])(?!\s*/\s*\d)(\s+(?:ouvrables?|ouvres?|de calendrier|calendrier|calendaires?|"
                        r"consecutifs?|werkdagen))?")
RE_MONTANT = re.compile(r"(?:€|EUR(?:OS?)?)\s*\d{1,3}(?:[ .]\d{3})*(?:,\d{1,2})?(?:\s*(?:HTVA|TVAC|hors TVA))?"
                        r"|\d{1,3}(?:[ .]\d{3})*(?:,\d{1,2})?\s*(?:€|EUR(?:OS?)?\b|euros?\b)(?:\s*(?:HTVA|TVAC|hors TVA))?"
                        r"|\d+(?:,\d+)?\s*%|\d+(?:,\d+)?\s*(?:pour mille|‰|o/oo)", re.I)
RE_UNITE_PEN = re.compile(r"par (?:jour|heure|semaine|mois|infraction|manquement|occurrence|intervention|ascenseur|"
                          r"appareil|cas|retard|panne|visite)[a-z' ]{0,30}|per (?:dag|uur|week|maand|inbreuk|geval|lift)"
                          r"[a-z ]{0,20}|journaliere?s?|dagelijks")
RE_NEG = re.compile(r"(?:\bne\b|\bn')[^.;]{0,40}?\b(?:pas|jamais|aucun|aucune|nullement|plus)\b|\bsauf\b|\bexcepte\b|"
                    r"a l'exception|\bhormis\b|\bniet\b|\bgeen\b|\bbehalve\b|uitgezonderd|\bnon\b")
RE_EMAIL = re.compile(r"[\w.+\-]+@[\w\-]+(?:\.[\w\-]+)+")
RE_TEL = re.compile(r"(?<![\d])(?:\+32|0032)\s?\(?0?\)?\s?\d{1,3}(?:[\s./\-]?\d{2,3}){2,4}(?!\d)"
                    r"|(?<![\d/.,])0\d{1,3}(?:[\s./\-]?\d{2,3}){2,4}(?!\d|/\d|[.,]\d)")
TITRES = r"(?:M\.|Mr\.?|Mme\.?|Mlle\.?|Monsieur|Madame|Dhr\.?|Mevr\.?|De heer|Mevrouw|Ir\.?|Ing\.?)"
MOT_NOM = r"(?:[A-ZÀ-Ý][\w'\-]+|[A-ZÀ-Ý]\.)"
RE_NOM = re.compile(r"\b" + TITRES + r"\s+(" + MOT_NOM + r"(?:\s+(?:" + MOT_NOM + r"|de|van|der|den|le|la|De|Van)){0,3})")
RE_NOM2 = re.compile(r"(?i:personne de contact|contactpersoon|fonctionnaire dirigeant|leidend ambtenaar|"
                     r"responsable du dossier|gestionnaire du dossier|dossierbeheerder|contact)\s*:\s*(?:" + TITRES
                     + r"\s+)?([A-ZÀ-Ý][\w'\-]+(?:\s+[A-ZÀ-Ý][\w'\-]+){1,3})")
RE_REF = re.compile(r"(?i:r[ée]f[ée]rence(?:\s+du\s+(?:march[ée]|dossier))?|r[ée]f\.|n°\s*(?:du\s+)?(?:march[ée]|dossier)|"
                    r"cahier\s+(?:sp[ée]cial\s+)?des\s+charges\s+n°|CSC\s*n°|bestek\s*(?:nr\.?|n°|nummer)|kenmerk|"
                    r"dossiernummer|referentie(?:nummer)?|dossier(?=\s*:)|march[ée]\s+public\s+susmentionn[ée]\s*\()\s*:?\s*"
                    r"([A-Z0-9][A-Za-z0-9/._\-]{2,40}(?:\s[-–]\s[A-Za-z0-9/._\-]{2,30}){0,3})")
# libellé en début de phrase (« Wat de btw betreft: … » n'est pas un objet), sauf « … uit te schrijven voor: »
RE_OBJET = re.compile(r"(?:^\s*(?:[\dIVX]+[.)]?\s*)*(?i:objet\s+du\s+march[ée]|objet\s+de\s+l'offre|objet|"
                      r"voorwerp\s+van\s+de\s+opdracht|betreft|concerne|onderwerp|intitul[ée](?:\s+du\s+march[ée])?|"
                      r"titel\s+van\s+de\s+opdracht|naam\s+van\s+de\s+opdracht)"
                      r"|(?i:uit\s+te\s+schrijven\s+voor|lancer\s+un\s+march[ée]\s+pour))"
                      r"\s*:\s*(.{10,220}?)(?:\.\s|$|\s\|)")
# objet « métier » (préféré dans la synthèse quand plusieurs objets sont lus)
RE_OBJET_METIER = re.compile(r"ascenseur|lift|elevat|monte-charge|entretien|maintenance|onderhoud|moderni|renov|"
                             r"remplacement|vervang|herstelling|reparation")
# destinataire des factures = pouvoir adjudicateur (à confirmer)
RE_PA_FACTURE = re.compile(r"(?i:factu(?:re|ur)s?\b[^.]{0,60}?\b(?:adress[ée]e?s?|libell[ée]e?s?|[ée]tablie?s?|gericht|"
                           r"opgemaakt|op\s+naam)\s+(?:à|a|aan|au\s+nom\s+de|op\s+naam\s+van)\s+"
                           r"(?:l'|la\s+|le\s+|les\s+|de\s+|het\s+|du\s+)?)([A-ZÀ-Ý][^,;.(]{3,80})")
RE_LIEU = re.compile(r"(?i:lieu\s+d'ex[ée]cution|lieux?\s+de\s+(?:la\s+)?prestations?|lieu\s+des\s+(?:travaux|prestations)|"
                     r"adresse\s+du\s+(?:chantier|site)|plaats\s+(?:van\s+)?uitvoering|uitvoeringsplaats|"
                     r"plaats\s+van\s+de\s+werken|adres\s+van\s+de\s+werf)\s*:\s*(.{3,200}?)\.?$")
RE_SEUIL = re.compile(r"bedrag van|het bedrag|drempel|seuil|niet bereikt|lager dan|inferieur a|en dessous de")
RE_MAX_LBL = re.compile(r"(?:totale\s+)?maximale\s+waarde|montant\s+maxim|valeur\s+maximale|maximumbedrag")
RE_FORMULE = re.compile(r"(?<![A-Za-z])[kKpP]\s*=\s*[^.;]{5,90}")
RE_VERBE_DEPOT = re.compile(r"indien|bezorg|overma|verstu|verzend|remett|remis|depos|envo|transmet|parvenir|"
                            r"onderwerp van de mail|objet du mail|objet de l'e-mail")
RE_ANNEXE_LOI = re.compile(r"\s*(?:van|bij|de|du|a|aan)\s+(?:de\s+|la\s+|l'|het\s+)?(?:wet|loi|kb|k\.b\.|ar|a\.r\.|arrete|besluit|"
                           r"code|richtlijn|directive|overheidsopdrachtenwet|reglement)")
RE_SOUS_ENTETE = re.compile(r"aantal|tarief|hoeveelhe|quantit|eenheid|unite|prijs|prix|bedrag|montant")
RE_LOT = re.compile(r"(?<![a-z])(?:perceel|lot)\s+(\d{1,2})\s*[:\-–]\s*(.{3,140}?)\s*$", re.I)
RE_NB_LOTS = re.compile(r"(?:bestaat\s+uit|comporte|comprend|divis[ée]\s+en|est\s+r[ée]parti\s+en|in)\s+(\d{1,2})\s+(?:percelen|lots)\b",
                        re.I)
RE_MONTANT_EST = re.compile(r"(?:maximale\s+waarde|totale\s+maximale\s+waarde|montant\s+maxim(?:al|um)|valeur\s+maximale|"
                            r"maximumbedrag|montant\s+estim[ée]|valeur\s+estim[ée]e|estimation\s+du\s+march[ée]|budget(?:\s+estim[ée])?|"
                            r"geraamd\s+bedrag|raming|geschatte\s+waarde|beperkte\s+waarde|faible\s+montant)[^.\d]{0,70}?"
                            r"((?:<|≤|inf[ée]rieur\s+[àa]|minder\s+dan|max(?:imum)?\.?)?\s*(?:€\s*)?\d{1,3}(?:[ .]\d{3})+"
                            r"(?:,\d{1,2})?\s*(?:€|EUR|euros?)(?:\s*(?:HTVA|hors\s+TVA|TVAC|excl(?:usief|\.)?\s*BTW|"
                            r"incl(?:usief|\.)?\s*BTW))?)", re.I)
RE_CRIT_PAIRE = re.compile(r"(?<![a-z])(prix|prijs|qualite(?:\s+technique)?|kwaliteit|valeur\s+technique|technische\s+waarde|"
                           r"delai(?:\s+d'(?:execution|intervention))?|uitvoeringstermijn|interventietermijn|termijn|"
                           r"duurzaamheid|environnement|milieu|service\s+apres-vente|methodologie|organisation|organisatie|"
                           r"planning|plan\s+de\s+maintenance|onderhoudsplan)(?![a-z])[^0-9]{0,30}?(?<![\d.,])(\d{1,3})"
                           r"(?![\d.,/])(?!\s*(?:\(|uur|uren|u\b|h\b|heures?|dagen|dag\b|jours?|minuten|minutes?|min\b|"
                           r"werkdagen|kalenderdagen|maanden|maand|mois|jaar|ans?\b|euro|eur\b|€))\s*(%|points?|punten|pts)?")
# champ de modèle resté tel quel (« Libelle_Critere01 », « [à compléter] », « XXXX »)
RE_CHAMP_VIDE = re.compile(r"\b[A-Z][a-z]+_[A-Z][A-Za-z]{2,}\d*\b|\[\s*(?:à compléter|a completer|te vervolledigen|"
                           r"in te vullen|invullen|xxx+|\.{3,})\s*\]|\bXXXX+\b")
RE_UEA = re.compile(r"uniform europees aanbestedingsdocument|document unique de marche europeen|\buea\b|\bespd\b|\bdume\b")
RE_ANNEXE_ACTION = re.compile(r"(?:bijlage|annexe)\s+(?:n°\s*|nr\.?\s*)?(\d{1,2}|[a-z])\b[^.;]{0,80}?\b(?:invullen|ingevuld|in te vullen|"
                              r"ondertekend|ondertekenen|te ondertekenen|bijvoegen|toevoegen|toe te voegen|vervolledig\w*|"
                              r"compl[ée]t\w*|sign[ée]\w*|joindre|jointe?s?|remplir|rempli\w*)"
                              r"|\b(?:invullen|vervolledig\w*|ingevulde|compl[ée]ter|remplir|joindre)\b[^.;]{0,60}?"
                              r"(?:bijlage|annexe)\s+(?:n°\s*|nr\.?\s*)?(\d{1,2}|[a-z])\b")
RE_SELECTION_FORTE = re.compile(r"minima|minimum|minstens|ten minste|au moins|moet|moeten|doit|doivent|dient|dienen|"
                                r"vereist|exig|verplicht|obligatoire|requis")
RE_ATTEST_EXCLUSION = re.compile(r"rsz|onss|sociale zekerheid|securite sociale|fiscale schulden|dettes fiscales|strafregister|"
                                 r"casier judiciaire|faillissement|faillite|niet-faling|non-faillite")
RE_QUESTIONS = re.compile(r"\b(?:vragen|vraag|opmerkingen|questions?|renseignements|forum)\b")
RE_PERIODE = re.compile(r"\s*(?:tem|t\.e\.m\.?|tot en met|tot|au|jusqu'au|-|–)\s*\d{1,2}\s?[/.\-]\s?\d{1,2}")
RE_OFFRE = re.compile(r"\b(?:offres?|offertes?|soumissions?|inschrijvings?|prijsofferte|prijsvoorstel|devis)\b")
RE_ECHEANCE = re.compile(r"au plus tard|ten laatste|uiterlijk|avant le|pour le|tot en met|limite|parvenir|deadline|"
                         r"\b(?:voor|avant|tegen)\s+(?:\w+dag\s+)?$")
# « Le pouvoir adjudicateur est la SLSP … », « De aanbestedende overheid is de FOD … »
RE_PA_EST = re.compile(r"(?i:pouvoir\s+adjudicateur|ma[îi]tre\s+(?:de\s+l'|d')ouvrage|aanbestedende\s+(?:overheid|dienst)|"
                       r"opdrachtgever|bouwheer)\s+(?:est|is)\s+(?:la\s+|le\s+|l'|de\s+|het\s+)?([A-ZÀ-Ý«][^,;.]{2,100})")
# « De opdracht betreft … », « Le marché porte sur … »
RE_OBJET_PHRASE = re.compile(r"(?i:(?:de|deze)\s+opdracht\s+betreft|le\s+(?:présent\s+)?march[ée]\s+(?:porte\s+sur|a\s+pour\s+objet|"
                             r"concerne))\s+(.{10,200}?)(?:\.\s|\.?$)")
# organisme en en-tête de lettre / de cahier des charges (texte normalisé)
RE_ORGANISME = re.compile(r"^(?:vzw|asbl|ivzw|aisbl|commune|ville|cpas|ocmw|gemeente|stad|spf|fod|service public|federale overheidsdienst|rijksdienst|"
                          r"office national|region|gewest|province|provincie|intercommunale|regie|slsp|societe de logement|"
                          r"woonmaatschappij|sociale huisvestingsmaatschappij|acp|vme|association des coproprietaires|"
                          r"vereniging van mede-eigenaars|residentie|residence|zone de police|politiezone|universite|"
                          r"universiteit|hopital|ziekenhuis|chu|haute ecole|hogeschool)\b")
RE_NB_LIBELLE = re.compile(r"^\s*(?:nombre\s+d'(?:ascenseurs|appareils|installations)|aantal\s+(?:liften|toestellen|installaties))"
                           r"\s*:?\s*$")
RE_PA = re.compile(r"(?i:pouvoir\s+adjudicateur|ma[îi]tre\s+(?:de\s+l'|d')ouvrage|aanbestedende\s+(?:overheid|dienst)|aanbesteder|"
                   r"opdrachtgever|bouwheer)\s*:\s*(.{3,150}?)(?:\.\s|$|\s\|)")
RE_SYNDIC = re.compile(r"(?i:syndic|gestionnaire\s+de\s+l'immeuble|syndicus)\s*:\s*(.{3,120}?)(?:\.\s|$|\s\|)")
RE_ADRESSE = re.compile(r"(?i:rue|avenue|av\.|chauss[ée]e|boulevard|bd|place|square|dr[èe]ve|clos|all[ée]e|chemin|quai|"
                        r"[a-zà-ÿ\-']*(?:straat|laan|lei|steenweg|plein|dreef|kaai|markt))\b[^,\n|]{0,60}?,?\s*(?:n°\s*)?\d*\s*"
                        r"\w?\s*[,\-–]?\s*(?:te\s+)?"
                        r"(?<!\d)[1-9]\d{3}\s+[A-ZÀ-Ý][\w\-' ]{2,30}")
RE_NB_ASC = re.compile(r"(?<![a-z0-9,./])(\d{1,3}|deux|trois|quatre|cinq|six|sept|huit|neuf|dix|onze|douze|twee|drie|"
                       r"vier|vijf|zes|zeven|acht|negen|tien)\s+(?:[a-z\-']+\s+){0,2}?(ascenseurs?|liften|lift|"
                       r"elevateurs|monte-charges|appareils elevateurs|installations d'ascenseurs)(?![a-z])")
RE_NORME = re.compile(r"\b(?:NBN\s*)?EN\s?81[-‐ ]?\d{1,3}(?:[-:+]\d+)*(?::\d{4})?|\bNBN\s?[A-Z]?\s?\d{2,5}(?:[-:]\d+)*"
                      r"|\b(?:A\.R\.|AR|arr[êe]t[ée] royal|K\.B\.|KB|koninklijk besluit)\s+du\s+\d{1,2}(?:er)?\s+\w+\s+\d{4}"
                      r"|\b(?:K\.B\.|KB|koninklijk besluit)\s+van\s+\d{1,2}\s+\w+\s+\d{4}"
                      r"|\b(?:directive|richtlijn)\s+20\d\d/\d+/(?:UE|CE|EU|EG)", re.I)
RE_ANNEXE = re.compile(r"\b([Aa]nnexe|ANNEXE|[Bb]ijlage|BIJLAGE)\s+(?:n°\s*|nr\.?\s*)?([A-Z]|\d{1,2}|[IVX]{1,4})\b")

FREQ_ADJ = [(r"hebdomadaires?|wekelijks|chaque semaine|par semaine", 52),
            (r"mensuel(?:le)?s?|maandelijks|chaque mois|par mois|elke maand|per maand", 12),
            (r"bimestriel(?:le)?s?|tous les deux mois", 6),
            (r"trimestriel(?:le)?s?|driemaandelijks|par trimestre|per kwartaal|chaque trimestre", 4),
            (r"quadrimestriel(?:le)?s?", 3),
            (r"semestriel(?:le)?s?|halfjaarlijks|par semestre|chaque semestre", 2),
            (r"annuel(?:le)?s?|jaarlijks|une fois par an|chaque annee|une fois l'an", 1)]
RE_FREQ_NUM = re.compile(NUM + r"\s+(?:visites?|passages?|entretiens?|interventions?\s+preventives?|controles?|bezoeken|"
                         r"onderhoudsbezoeken|onderhoudsbeurten|beurten|inspections?)(?:\s+(?:d'entretien|de maintenance|"
                         r"preventifs?|preventives?|periodiques?|obligatoires?|minimum|au minimum))?\s+(?:par|per|/)\s*"
                         r"(an|annee|jaar|mois|maand|trimestre|semestre|kwartaal)(?![a-z])")
RE_FREQ_X = re.compile(r"(?<![\d,.])(\d{1,2})\s*(?:x|fois|maal|keer)\s*(?:/|par|per)\s*(an|annee|jaar|mois|maand|trimestre|semestre)"
                       r"(?![a-z])")
RE_ARTICLES = re.compile(r"articles?\s+\d+(?:/\d+)?(?:\s*(?:,|a|à|et|tot|en)\s*\d+(?:/\d+)?)*")
RE_POINTS = re.compile(r"^\s*(?:\d+[.)]\s*)?(.{4,120}?)\s*\(\s*(\d{1,3})\s*(?:points?|pts|%)\s*\)")
RE_APPAREIL = re.compile(r"(\d{1,3}[.,]\d{3}|\d{2,5})\s*kg|(\d{1,2})\s*(?:pers\b|personnes)|(\d[.,]\d{1,2})\s*m/s|"
                         r"(\d{1,2})\s*(?:acces|niveaux|arrets|stops|toegangen)|\b(19[5-9]\d|20[0-4]\d)\b|"
                         r"\bn°\s*([a-z]{0,3}\s?\d{3,7})")
RE_FREQ_TOUS = re.compile(r"(?:tous les|toutes les|om de|elke)\s+" + NUM + r"\s+(mois|semaines|maanden|weken|jaar|ans)(?![a-z])")
FACTEUR = {"an": 1, "annee": 1, "jaar": 1, "mois": 12, "maand": 12, "trimestre": 4, "kwartaal": 4, "semestre": 2}
CTX_FREQ = re.compile(r"visite|entretien|maintenance|passage|onderhoud|controle|nazicht|inspection|graissage|nettoyage")
AVANT_FREQ_EXCLU = re.compile(r"(?:prix|montant|forfait|redevance|rapport|facture|facturation|paiement|cout|budget|"
                              r"factuur|prijs|indexation|revision|abonnement|tableau|releve)\s*(?:\w+\s*){0,2}$")


LABELS_SEULS = {  # libellé seul sur sa ligne, valeur sur la ligne suivante
    "id_objet": r"(?:objet\s+du\s+march[ée]|objet|voorwerp\s+van\s+de\s+opdracht|onderwerp|betreft|concerne|intitul[ée])",
    "id_pa": r"(?:pouvoir\s+adjudicateur|ma[îi]tre\s+(?:de\s+l'|d')ouvrage|aanbestedende\s+(?:overheid|dienst)|"
             r"opdrachtgever|bouwheer)",
    "id_syndic": r"(?:syndic|syndicus|gestionnaire\s+de\s+l'immeuble)",
}
RE_LIGNE_CONTACT = re.compile(r"\s*(?:t[ée]l[ée]phone|t[ée]l\.?|e-?mail|courriel|gsm|fax|mobile|portable|"
                              r"telefoon|gsm-nummer)\s*:", re.I)
RE_NOM3 = re.compile(r"(?i:\bnom)\s*:\s*(?:" + TITRES + r"\s+)?([A-ZÀ-Ý][\w'\-]+(?:\s+[A-ZÀ-Ý][\w'\-]+){1,3})")


DEDOUBLON_PAR_DONNEE = {"norme", "id_procedure", "id_adresse", "id_critere", "montant_estime", "champ_vide", "id_pa",
                        "id_objet", "nb_ascenseurs", "lot", "nb_lots", "selection", "exclusion", "id_ref", "montant_max"}
RE_MOTS_NL = re.compile(r"\b(?:het|een|van|voor|wordt|worden|zijn|niet|deze|wij|uw|bij|naar)\b")
RE_MOTS_FR = re.compile(r"\b(?:le|la|les|des|du|une|est|pour|dans|sont|aux|vous|nous|par)\b")


def detecter_langue(n: str) -> str:
    nl, fr = len(RE_MOTS_NL.findall(n)), len(RE_MOTS_FR.findall(n))
    if nl + fr < 20:
        return ""
    if nl >= 3 * fr:
        return "NL"
    if fr >= 3 * nl:
        return "FR"
    return "FR + NL"


def trouver_noms(texte: str) -> list[str]:
    noms = ([m.group(1) for m in RE_NOM.finditer(texte)] + [m.group(1) for m in RE_NOM2.finditer(texte)]
            + [m.group(1) for m in RE_NOM3.finditer(texte)])
    return list(dict.fromkeys(n.strip() for n in noms))


def valeur_nombre(s: str) -> float | None:
    s = s.strip()
    if s in NOMBRES:
        return float(NOMBRES[s])
    try:
        return float(s.replace(",", "."))
    except ValueError:
        return None


def fmt_nb(x: float) -> str:
    return str(int(x)) if float(x).is_integer() else f"{x:.2f}".rstrip("0").rstrip(".")


# ======================================================================= règles
class Regles:
    def __init__(self, chemin: Path | None = None):
        chemin = chemin or chemin_regles()
        self.chemin = chemin
        with open(chemin, encoding="utf-8") as f:
            self.brut = yaml.safe_load(f)
        b = self.brut
        self.dates = {k: (v, MotsCles(v["mots"])) for k, v in b["dates"].items()}
        self.durees = {k: (v, MotsCles(v["mots"])) for k, v in b["durees"].items()}
        v = b["visite"]
        self.visite = MotsCles(v["mots"])
        self.visite_exclure = MotsCles(v["exclure"])
        self.visite_fac = MotsCles(v["facultative"])
        self.visite_obl = MotsCles(v["obligatoire"])
        self.visite_rec = MotsCles(v["recommandee"])
        self.visite_att = MotsCles(v["attestation"])
        self.visite_ins = MotsCles(v["inscription"])
        self.roles = {k: MotsCles(m) for k, m in b["contacts_roles"].items()}
        self.eliminatoire = MotsCles(b["eliminatoire"])
        self.joindre = MotsCles(b["documents_joindre"])
        self.depot = {k: MotsCles(m) for k, m in b["depot"].items()}
        p = b["penalites"]
        self.pen = MotsCles(p["mots"])
        self.pen_neg = MotsCles(p["negation"])
        self.pen_exclure = MotsCles(p.get("exclure", []))
        self.pen_plafond = MotsCles(p["plafond"])
        self.pen_grave = MotsCles(p["grave"])
        self.pen_motifs = {k: MotsCles(m) for k, m in p["motifs"].items()}
        self.pen_sanctions = MotsCles(p.get("sanctions", []))
        self.pen_sanctions_app = MotsCles(p.get("sanctions_application", []))
        self.depot_interdit = MotsCles(b.get("depot_interdit", []))
        self.prix_mode = MotsCles(b.get("prix_mode", []))
        self.variantes_interdites = MotsCles(b.get("variantes_interdites", []))
        m = b["maintenance"]
        self.mnt_ctx = MotsCles(m["contexte"])
        self.mnt_objet = MotsCles(m.get("objet_fort", []))
        self.sections = {k: MotsCles(v) for k, v in b.get("sections", {}).items()}
        self.pieces_exigence = MotsCles(b.get("pieces_exigence", []))
        self.selection_exigence = MotsCles(b.get("selection_exigence", []))
        t = b.get("tableaux", {})
        self.tab_prix = MotsCles(t.get("prix", []))
        self.tab_inventaire = MotsCles(t.get("inventaire", []))
        self.mnt_types = {k: MotsCles(x) for k, x in m["types_contrat"].items()}
        self.mnt_perm = MotsCles(m["permanence"])
        self.mnt_inclus = MotsCles(m["inclus"])
        self.mnt_exclus = MotsCles(m["exclus"])
        self.mnt_reprise = MotsCles(m["reprise"])
        self.mnt_rapports = MotsCles(m["rapports"])
        self.mnt_controles = MotsCles(m["controles"])
        self.mnt_liste = MotsCles(m.get("liste_incluse", []))
        self.mnt_caches = MotsCles(m.get("couts_caches", []))
        self.mnt_horaires = MotsCles(m.get("contraintes_horaires", []))
        self.mnt_rupture = MotsCles(m.get("rupture", []))
        self.mnt_exclu_app = MotsCles(m.get("appareil_exclu", []))
        self.financier = {k: MotsCles(x) for k, x in b["financier"].items()}
        self.procedures = MotsCles(b["procedures"])
        self.criteres = MotsCles(b["criteres"])
        self.composants = {k: MotsCles(x) for k, x in b["composants"].items()}
        self.actions = {k: MotsCles(x) for k, x in b["actions"].items()}
        self.obligation = MotsCles(b["obligation"])
        self.option = MotsCles(b["option"])
        self.equivalent = MotsCles(b["equivalent"])
        self.marques = b["marques"]
        self.fabricants = b.get("fabricants", [])
        self.re_fabricants = re.compile(r"\b(" + "|".join(re.escape(x) for x in sorted(self.fabricants, key=len, reverse=True))
                                        + r")\b", re.I) if self.fabricants else None
        self.re_marques = re.compile(r"\b(" + "|".join(re.escape(x) for x in sorted(self.marques, key=len, reverse=True))
                                     + r")\b", re.I)


def plus_proche(n: str, debut: int, fin: int, dico: dict, portee: int = 160):
    """Renvoie la clé dont un mot-clé est le plus proche de [debut, fin] (mot-clé avant = favorisé)."""
    meilleur, dmin = None, None
    for cle, (_cfg, mc) in dico.items():
        for m in mc.trouve(n):
            if m.end() <= debut:
                d = debut - m.end()
            elif m.start() >= fin:
                d = (m.start() - fin) * 1.6
            else:
                d = 0
            if d <= portee and (dmin is None or d < dmin):
                meilleur, dmin = cle, d
    return meilleur


# ======================================================================= analyseur
class Analyseur:
    def __init__(self, regles: Regles | None = None, aujourd_hui: dt.date | None = None):
        self.r = regles or Regles()
        self.aujourd_hui = aujourd_hui or dt.date.today()
        self.res: list[Resultat] = []

    # ----------------------------------------------------------- ajout d'un résultat
    def ajouter(self, ph: Phrase | None, categorie, element, valeur, statut, niveau="INFO", remarque="",
                surligner="", cle="", donnee=""):
        r = Resultat(categorie, element, valeur, statut, niveau, remarque=remarque, cle=cle, donnee=donnee)
        if ph is not None:
            r.extrait = ph.extrait
            r.fichier, r.chemin = ph.page.fichier, ph.page.chemin
            r.page, r.localisation, r.est_pdf = ph.page.numero, ph.page.label, ph.page.est_pdf
            r.surligner = surligner or ph.texte[:80]
            r.ordre = ph.i
        self.res.append(r)
        return r

    # ----------------------------------------------------------- point d'entrée
    def analyser(self, documents: list[DocumentExtrait]) -> Analyse:
        self.res = []
        an = Analyse(documents, date_analyse=dt.datetime.now().strftime("%d/%m/%Y %H:%M"))
        # doublons
        vus: dict[str, str] = {}
        for d in documents:
            if d.sha256 and d.sha256 in vus:
                d.doublon_de = vus[d.sha256]
            elif d.sha256:
                vus[d.sha256] = d.nom
        phrases: list[Phrase] = []
        for d in documents:
            if d.doublon_de:
                continue
            for p in d.pages:
                if not p.analysee:
                    continue
                txts = decouper_phrases(p.texte)
                for i, t in enumerate(txts):
                    phrases.append(Phrase(t, norm(t), p, txts[i - 1] if i else "", txts[i + 1] if i + 1 < len(txts) else ""))
        # contexte = 3 phrases précédentes, au-delà des blocs/pages
        for k, ph in enumerate(phrases):
            ph.i = k
            ph.ctx = " ".join(x.texte for x in phrases[max(0, k - 3):k])
            ph.prec = [x.texte for x in reversed(phrases[max(0, k - 5):k])]
            ph.suiv = [x.texte for x in phrases[k + 1:k + 11]]
            if not ph.avant and k:
                ph.avant = phrases[k - 1].texte
        an.nb_phrases = len(phrases)
        an.maintenance_presente = (sum(1 for ph in phrases if self.r.mnt_ctx.cherche(ph.n)) >= 3
                                   or any(self.r.mnt_objet.cherche(ph.n) for ph in phrases))
        an.langue = detecter_langue(" ".join(ph.n for ph in phrases))
        self.liste_incluse = 0  # nb de lignes restantes d'une liste « compris dans le prix »
        self.section, self.derniere_piece, self.pieces_vues = None, None, set()
        self.tableaux = []
        self.procedure_negociee = any("negociee" in ph.n for ph in phrases)
        # marques de fabricants citées dans le texte (nb de phrases) : repli du résumé sans inventaire
        self.marques_texte: dict[str, int] = {}
        if self.r.re_fabricants:
            canon = {norm(x): x for x in self.r.fabricants}
            for ph in phrases:
                for k in dict.fromkeys(canon.get(norm(m.group()), m.group()) for m in self.r.re_fabricants.finditer(ph.texte)):
                    self.marques_texte[k] = self.marques_texte.get(k, 0) + 1

        for ph in phrases:
            if RE_TOC.search(ph.texte):  # table des matières : ignorée
                continue
            self.maj_section(ph)
            self.d_pieces(ph)
            self.d_selection(ph)
            self.d_dates(ph)
            self.d_durees(ph)
            self.d_visite(ph)
            self.d_contacts(ph)
            self.d_eliminatoire(ph)
            self.d_depot(ph)
            self.d_penalites(ph)
            self.d_maintenance(ph)
            self.d_financier(ph)
            self.d_identification(ph)
            self.d_technique(ph)
            self.d_divers(ph)
        self.en_tete(phrases)
        self.pieces_globales(phrases)
        self.tableaux_documents(documents)
        self.synthese_visite()
        self.inventaire(documents, phrases)
        self.fusionner_contacts()
        self.dedoublonner()
        self.contradictions()
        an.resultats = self.res
        an.tableaux = self.tableaux_checklist() + self.tableaux
        an.synthese = self.construire_synthese(an)
        an.questions = self.construire_questions(an)
        an.alertes = self.construire_alertes(an)
        an.resume = self.construire_resume(an)
        an.resume_texte = self.construire_texte(an)
        ordre = {c: i for i, c in enumerate(CATEGORIES)}
        an.resultats.sort(key=lambda r: (ordre.get(r.categorie, 99), NIVEAUX.index(r.niveau) if r.niveau in NIVEAUX else 9))
        return an

    # ----------------------------------------------------------- DATES
    def d_dates(self, ph: Phrase):
        trouves = []
        for m in RE_DATE_NUM.finditer(ph.n):
            j, mo, a = int(m.group(1)), int(m.group(3)), int(m.group(4))
            a = a + 2000 if a < 100 else a
            trouves.append((m, j, mo, a))
        for m in RE_DATE_TXT.finditer(ph.n):
            j = 1 if m.group(1) == "1er" else int(m.group(1))
            trouves.append((m, j, MOIS[m.group(2)], int(m.group(3))))
        for m, j, mo, a in trouves:
            try:
                d = dt.date(a, mo, j)
            except ValueError:
                continue
            if not 2000 <= a <= 2100:
                continue
            if RE_REF_LEGALE.search(ph.n[max(0, m.start() - 30):m.start()]):
                continue  # « loi du 17 juin 2016 » : référence légale, pas une échéance
            heure = ""
            h = RE_HEURE.search(ph.n[m.end():m.end() + 30])
            if h and h.start() <= 12:
                heure = f"{int(h.group(1)):02d}:{h.group(2) or '00'}"
            valeur = d.strftime("%d/%m/%Y") + (f" à {heure}" if heure else "")
            cle = plus_proche(ph.n, m.start(), m.end(), self.r.dates)
            if not cle and m.start() < 15 and ph.avant.rstrip().endswith(":") and len(ph.avant) < 90:
                na = norm(ph.avant.rstrip())
                cle = plus_proche(na, len(na), len(na), self.r.dates, portee=20)
            if cle == "remise_offres" and RE_QUESTIONS.search(ph.n) and not RE_OFFRE.search(ph.n):
                cle = "questions"  # « Vragen kunnen ingediend worden … tot 21/12 » : période des questions
            if cle and RE_PERIODE.match(ph.n[m.end():m.end() + 40]):
                # « van 30/11/2026 tem 21/12/2026 » : début de période, la date utile est la seconde
                cfg = self.r.dates[cle][0]
                self.ajouter(ph, cfg["categorie"], cfg["libelle"] + " — début de période", valeur, A_CONFIRMER, "INFO",
                             surligner=ph.texte[m.start():m.end()], cle="date_debut_periode", donnee=d.isoformat())
                continue
            orig = ph.texte[m.start():m.end()]
            if cle:
                cfg = self.r.dates[cle][0]
                self.ajouter(ph, cfg["categorie"], cfg["libelle"], valeur, TROUVE, cfg["niveau"], surligner=orig,
                             cle="date_" + cle, donnee=d.isoformat() + (" " + heure if heure else ""))
            elif RE_OFFRE.search(ph.n) and (RE_ECHEANCE.search(ph.n[max(0, m.start() - 60):m.start()]) or heure):
                # « offerte … ten laatste op 20/04/2026 », « votre offre pour le 12/03 à 11h » : remise des offres
                cfg = self.r.dates["remise_offres"][0]
                ech = RE_ECHEANCE.search(ph.n[max(0, m.start() - 60):m.start()])
                self.ajouter(ph, cfg["categorie"], cfg["libelle"], valeur, TROUVE if ech else A_CONFIRMER, cfg["niveau"],
                             "" if ech else "Déduit : date avec heure dans une phrase sur l'offre.", surligner=orig,
                             cle="date_remise_offres", donnee=d.isoformat() + (" " + heure if heure else ""))
            else:
                self.ajouter(ph, "Administratif & dates", "Autre date (contexte à lire)", valeur, A_CONFIRMER, "INFO",
                             surligner=orig, cle="date_autre", donnee=d.isoformat())

    # ----------------------------------------------------------- DURÉES / DÉLAIS
    def d_durees(self, ph: Phrase):
        for m in RE_DUREE.finditer(ph.n):
            nb = valeur_nombre(m.group(1))
            if nb is None or nb <= 0:
                continue
            unite = UNITES[m.group(2)]
            if unite == "heures" and m.group(2) in ("h", "u"):
                avant, apres = ph.n[max(0, m.start() - 6):m.start()], ph.n[m.end():m.end() + 6]
                # heure d'horloge (« 7h30-10h », « de 8h à 9h ») et non une durée
                if (apres[:1].isdigit() or re.search(r"-\s*$|\b(?:de|entre)\s+$", avant)
                        or re.search(r"\d\s*h\s*\d*\s*(?:a|et|-)\s*$", ph.n[max(0, m.start() - 12):m.start()])
                        or re.match(r"\s*(?:-|a\s+\d|et\s+\d)", apres)):
                    continue
            cle = plus_proche(ph.n, m.start(), m.end(), self.r.durees, portee=120)
            if not cle:
                continue
            cfg = self.r.durees[cle][0]
            qual = (m.group(3) or "").strip()
            donnee = f"{fmt_nb(nb)} {unite}{(' ' + qual) if qual else ''}"
            statut, rem = TROUVE, ""
            if RE_NEG.search(ph.n):
                rem = "Phrase avec négation / exception : vérifier le sens."
                statut = A_CONFIRMER
            orig = ph.texte[m.start():m.end()]
            valeur = orig.strip()
            if m.group(2) in UNITES_NL:  # « 48 maand » → « 48 mois (« 48 maand ») »
                valeur = f"{donnee} (« {valeur} »)"
            self.ajouter(ph, cfg["categorie"], cfg["libelle"], valeur, statut, cfg["niveau"], rem,
                         surligner=orig, cle="duree_" + cle, donnee=donnee)

    # ----------------------------------------------------------- VISITE
    def d_visite(self, ph: Phrase):
        r = self.r
        n_ctx = norm(ph.ctx)
        # attestation de visite : la phrase peut ne dire que « l'attestation en annexe » (titre « Visite » juste avant)
        if r.visite_att.cherche(ph.n) or ("attestation" in ph.n and r.visite.cherche(n_ctx)):
            joindre = r.joindre.cherche(ph.n) or "offre" in ph.n
            if RE_TITRE_SECTION.match(ph.texte) and not joindre:
                return  # titre « ATTESTATION DE VISITE »
            self.ajouter(ph, "Visite", "Attestation de visite", "À JOINDRE À L'OFFRE" if joindre else "mentionnée",
                         TROUVE if joindre else A_CONFIRMER, "CRITIQUE" if joindre else "ÉLEVÉ",
                         cle="visite_attestation")
        if not r.visite.cherche(ph.n):
            if r.visite_ins.cherche(ph.n) and re.search(r"visit", ph.n) and r.visite.cherche(n_ctx):
                self.ajouter(ph, "Visite", "Modalités / rendez-vous de visite", "voir extrait", TROUVE, "ÉLEVÉ",
                             surligner=r.visite_ins.premier(ph.n), cle="visite_modalites")
            return
        # « visite d'entretien » n'est pas une visite des lieux
        n_sans = r.visite_exclure.re.sub(" ", ph.n) if r.visite_exclure.re else ph.n
        if not r.visite.cherche(n_sans):
            return
        # simple titre (« Visite des lieux », « ATTESTATION DE VISITE ») : pas une clause
        if RE_TITRE_SECTION.match(ph.texte) and not (r.visite_obl.cherche(ph.n) or r.visite_fac.cherche(ph.n)):
            return
        if r.visite_fac.cherche(ph.n):
            classe, niveau = "FACULTATIVE", "MOYEN"
        elif r.visite_obl.cherche(ph.n):
            classe, niveau = "OBLIGATOIRE", "CRITIQUE"
        elif r.visite_rec.cherche(ph.n):
            classe, niveau = "RECOMMANDÉE", "MOYEN"
        else:
            classe, niveau = "MENTIONNÉE (caractère non précisé)", "ÉLEVÉ"
        statut = TROUVE if classe in ("OBLIGATOIRE", "FACULTATIVE", "RECOMMANDÉE") else A_CONFIRMER
        rem = []
        if classe == "OBLIGATOIRE" and RE_NEG.search(ph.n):
            statut = A_CONFIRMER
            rem.append("Négation dans la phrase : vérifier si la visite est vraiment obligatoire.")
        if r.visite_ins.cherche(ph.n):
            rem.append("Prise de rendez-vous / inscription mentionnée.")
        if r.eliminatoire.cherche(ph.n):
            rem.append("Sanction : offre irrégulière / écartée si la visite n'est pas faite.")
        self.ajouter(ph, "Visite", "Mention de visite des lieux", classe, statut, niveau, " ".join(rem),
                     surligner=r.visite.premier(ph.n), cle="visite_mention", donnee=classe)

    # ----------------------------------------------------------- SECTIONS DU CAHIER DES CHARGES
    def maj_section(self, ph: Phrase):
        """Section courante d'après le dernier titre numéroté (« 24.3. Inhoud van de offerte » → pièces)."""
        if len(ph.texte) > 110 or not (RE_TITRE_NUM.match(ph.texte) or (ph.texte.isupper() and len(ph.texte) < 80)):
            return
        if ph.texte.rstrip().endswith((".", ";")) and len(ph.texte) > 60:
            return
        self.section = next((nom for nom, mc in self.r.sections.items() if mc.cherche(ph.n)), None)
        self.derniere_piece = None

    def _piece(self, ph: Phrase, texte: str, cle_unique: str):
        if cle_unique in self.pieces_vues:
            return None
        self.pieces_vues.add(cle_unique)
        exig = self.r.pieces_exigence.premier(ph.n)
        r = self.ajouter(ph, "Éliminatoire & documents", "Pièce à remettre avec l'offre", texte[:170], TROUVE,
                         "CRITIQUE" if exig else "ÉLEVÉ",
                         "Exigence forte : « " + exig + " »" if exig else "", surligner=texte[:60], cle="piece",
                         donnee=cle_unique)
        r._exigence = "OBLIGATOIRE (" + exig + ")" if exig else "demandée"
        return r

    def d_pieces(self, ph: Phrase):
        if self.section != "pieces":
            return
        puce = RE_PUCE.match(ph.texte)
        if puce and len(ph.texte) > puce.end() + 2:
            t = ph.texte[puce.end():].strip()
            self.derniere_piece = self._piece(ph, t, "p:" + norm(t)[:50]) or self.derniere_piece
        elif self.derniere_piece is not None:
            exig = self.r.pieces_exigence.premier(ph.n)
            if exig and self.derniere_piece.niveau != "CRITIQUE":  # « … kan leiden tot de onregelmatigheid »
                self.derniere_piece.niveau = "CRITIQUE"
                self.derniere_piece.remarque = "Exigence forte : « " + exig + " »"
                self.derniere_piece._exigence = "OBLIGATOIRE (" + exig + ")"

    def pieces_globales(self, phrases: list[Phrase]):
        """Annexes à compléter / signer / joindre et UEA, où qu'elles soient citées."""
        uea = next((ph for ph in phrases if RE_UEA.search(ph.n)), None)
        if uea and not any(x.startswith("uea") for x in self.pieces_vues):
            self._piece(uea, "UEA / ESPD (Document unique de marché européen) — à compléter", "uea")
        for ph in phrases:
            if RE_TOC.search(ph.texte):
                continue
            for m in RE_ANNEXE_ACTION.finditer(ph.n):
                num = (m.group(1) or m.group(2)).upper()
                if any(norm(f"{w} {num}") in x for x in self.pieces_vues for w in ("bijlage", "annexe")):
                    continue
                cle = f"annexe {num}"
                if cle in self.pieces_vues:
                    continue
                voisine = max((r for r in self.res if r.cle == "piece" and 0 <= ph.i - r.ordre <= 4), key=lambda r: r.ordre,
                              default=None)  # la plus proche au-dessus
                if voisine is not None:  # déjà relevée dans la liste « contenu de l'offre » juste au-dessus
                    if not re.search(r"(?:bijlage|annexe)\s+" + re.escape(num.lower()) + r"\b", norm(voisine.valeur)):
                        voisine.valeur += f" (bijlage {num})"
                    self.pieces_vues.add(cle)
                    continue
                self._piece(ph, f"Annexe / bijlage {num} : " + ph.texte[:150], cle)
                self.pieces_vues.add(f"p:bijlage {num.lower()}")

    def d_selection(self, ph: Phrase):
        if self.section not in ("selection", "exclusion") or len(ph.texte) < 25:
            return
        k = self.r.selection_exigence.premier(ph.n)
        if not k or ph.texte.rstrip().endswith(":"):
            return
        if not RE_PUCE.match(ph.texte) and not RE_SELECTION_FORTE.search(ph.n):
            return  # phrase d'explication, pas une exigence
        if self.section == "exclusion":
            m = RE_ATTEST_EXCLUSION.search(ph.n)
            if m:
                self.ajouter(ph, "Éliminatoire & documents", "Motif d'exclusion / attestation", ph.texte[:200], TROUVE,
                             "ÉLEVÉ", surligner=ph.texte[m.start():m.end()], cle="exclusion", donnee=m.group())
            return
        self.ajouter(ph, "Éliminatoire & documents", "Critère de sélection (à prouver)", ph.texte[:230], TROUVE, "ÉLEVÉ",
                     surligner=k, cle="selection", donnee=norm(ph.texte)[:60])

    def tableaux_checklist(self) -> list[dict]:
        t = []
        pieces = sorted((r for r in self.res if r.cle == "piece"), key=lambda r: r.ordre)
        if pieces:
            t.append({"titre": "Checklist des pièces à remettre", "type": "checklist",
                      "colonnes": ["Pièce", "Exigence", "Source"],
                      "lignes": [[r.valeur, getattr(r, "_exigence", "demandée"), r.source] for r in pieces]})
        sel = [r for r in self.res if r.cle == "selection"]
        if sel:
            t.append({"titre": "Critères de sélection à prouver", "type": "selection", "colonnes": ["Exigence", "Source"],
                      "lignes": [[r.valeur, r.source] for r in sel]})
        return t

    # ----------------------------------------------------------- TABLEAUX (Excel) : inventaire, bordereau de prix
    def tableaux_documents(self, documents: list[DocumentExtrait]):
        for d in documents:
            if d.doublon_de:
                continue
            for p in d.pages:
                rows = getattr(p, "tableau", None)
                if rows:
                    self._tableau(p, rows)

    def _tableau(self, page: Page, rows: list):
        r = self.r
        i = 0
        while i < len(rows):
            num, cells = rows[i]
            pleines = [c for c in cells if c]
            n_ent = norm(" ".join(pleines))
            if len(pleines) >= 3 and sum(1 for c in pleines if not re.fullmatch(r"[\d.,\s%€-]+", c)) >= 0.6 * len(pleines) \
                    and (r.tab_prix.cherche(n_ent) or len(r.tab_inventaire.trouve(n_ent)) >= 2):
                genre = "bordereau" if r.tab_prix.cherche(n_ent) else "inventaire"
                entete = list(cells)
                lignes, groupe, j = [], "", i + 1
                while j < len(rows):
                    _, c2 = rows[j]
                    p2 = [c for c in c2 if c]
                    n2 = norm(" ".join(p2))
                    if len(p2) >= 3 and (r.tab_prix.cherche(n2) or len(r.tab_inventaire.trouve(n2)) >= 2) \
                            and not any(re.fullmatch(r"\d+", c) for c in p2[:1]):
                        break  # nouvel en-tête
                    if len(p2) == 1 and len(p2[0]) < 60 and not re.search(r"tota", n2):
                        groupe = p2[0]  # « Perceel 1 »
                    elif len(p2) >= 2 and not any(re.search(r"\d", c) for c in p2) and RE_SOUS_ENTETE.search(n2):
                        pass  # sous-en-tête « Aantal uren | Tarief per uur »
                    elif len(p2) >= 2 and not re.search(r"\b(?:totaal|total|sous-total|subtotaal)\b", n2):
                        lignes.append([groupe] + list(c2))
                    j += 1
                if lignes:
                    larg = max(len(l) for l in lignes)
                    cols = (["Groupe"] + entete + [""] * larg)[:larg]
                    lignes = [l + [""] * (larg - len(l)) for l in lignes]
                    utiles = [k for k in range(larg) if any(l[k] for l in lignes) or (k > 0 and cols[k])]
                    cols = [cols[k] or ("N°" if k == 1 else f"Col. {k}") for k in utiles]
                    lignes = [[l[k] for k in utiles] for l in lignes]
                    src = f"{page.fichier}, {page.label} (L{num})"
                    titre = ("Bordereau / inventaire des prix" if genre == "bordereau" else "Inventaire des installations")
                    self.tableaux.append({"titre": f"{titre} — {page.fichier}", "type": genre, "colonnes": cols,
                                          "lignes": lignes, "source": src})
                    self._resume_tableau(page, genre, cols, lignes, src)
                i = j
                continue
            i += 1

    def _resume_tableau(self, page: Page, genre: str, cols: list, lignes: list, src: str):
        cat = "Technique & travaux" if genre == "inventaire" else "Clauses financières"
        res = Resultat(cat, "", "", TROUVE, "ÉLEVÉ", fichier=page.fichier, chemin=page.chemin, page=page.numero,
                       localisation=page.label, est_pdf=page.est_pdf, extrait=f"Tableau lu dans {src}")
        groupes = sorted({l[0] for l in lignes if cols and cols[0] == "Groupe" and l[0]})
        if genre == "inventaire":
            res.element, res.cle, res.donnee = "Nombre d'ascenseurs / installations", "nb_ascenseurs", str(len(lignes))
            res.valeur = f"{len(lignes)} (inventaire {page.fichier})"
            res.remarque = "Compté ligne par ligne dans le tableau d'inventaire."
            self.res.append(res)
            nc = [norm(c) for c in cols]
            km = next((k for k, c in enumerate(nc) if re.search(r"merk|marque|fabrikant|fabricant", c)), None)
            if km is not None:
                cpt: dict[str, int] = {}
                for l in lignes:
                    m = re.split(r"[\s(\-]", l[km].strip().upper() or "?")[0] or "?"
                    cpt[m] = cpt.get(m, 0) + 1
                v = ", ".join(f"{k} {n}" for k, n in sorted(cpt.items(), key=lambda x: -x[1]))
                self.res.append(Resultat(cat, "Marques des installations", v, TROUVE, "ÉLEVÉ",
                                         remarque="Marques concurrentes / systèmes fermés : vérifier l'accès aux pièces et logiciels.",
                                         fichier=page.fichier, chemin=page.chemin, page=page.numero, localisation=page.label,
                                         cle="marques", donnee=v, extrait=f"Tableau lu dans {src}"))
            ka = next((k for k, c in enumerate(nc) if re.search(r"bouwjaar|annee|jaar|year|mise en service", c)), None)
            if ka is not None:
                ans = sorted(int(m.group()) for l in lignes for m in [re.search(r"(?:19|20)\d\d", l[ka])] if m)
                if ans:
                    self.res.append(Resultat(cat, "Années de construction", f"{ans[0]} à {ans[-1]} (médiane {ans[len(ans) // 2]})",
                                             TROUVE, "MOYEN", fichier=page.fichier, chemin=page.chemin, page=page.numero,
                                             localisation=page.label, cle="annees", extrait=f"Tableau lu dans {src}"))
        else:
            res.element, res.cle, res.donnee = "Bordereau de prix — postes à chiffrer", "bordereau", str(len(lignes))
            res.valeur = f"{len(lignes)} poste(s) à chiffrer" + (f" — groupes : {', '.join(groupes)}" if groupes else "")
            res.remarque = "Tous les postes doivent être chiffrés (souvent sous peine d'irrégularité)."
            self.res.append(res)

    def en_tete(self, phrases: list[Phrase]):
        """Organisme et titre du marché lus dans l'en-tête de la 1re page (lettre ou cahier des charges)."""
        vus: set[str] = set()
        for ph in phrases:
            f = ph.page.fichier
            if ph.page.numero != 1 or f in vus:
                continue
            premieres = [x for x in phrases if x.page.fichier == f and x.page.numero == 1][:12]
            vus.add(f)
            org = next((x for x in premieres if len(x.texte) <= 120 and RE_ORGANISME.match(x.n)), None)
            if org:
                v = re.split(r"\s+[-–]\s+|\s{3,}|\s+:\s+", org.texte)[0].strip()
                self.ajouter(org, "Administratif & dates", "Pouvoir adjudicateur / maître d'ouvrage", v, A_CONFIRMER, "INFO",
                             "Lu dans l'en-tête du document.", surligner=v[:60], cle="id_pa", donnee=norm(v)[:60])
            titre = next((x for x in premieres if 15 <= len(x.texte) <= 200 and RE_OBJET_METIER.search(x.n)
                          and not RE_DATE_NUM.search(x.n) and not RE_DATE_TXT.search(x.n) and "@" not in x.texte
                          and not x.texte.rstrip().endswith(":") and not RE_ORGANISME.match(x.n)
                          and not RE_LIGNE_LIBELLE.match(x.texte)), None)
            if titre:
                v = titre.texte.strip()
                self.ajouter(titre, "Administratif & dates", "Objet du marché", v, A_CONFIRMER, "INFO",
                             "Titre lu en tête du document.", surligner=v[:60], cle="id_objet", donnee=norm(v)[:60])

    def synthese_visite(self):
        mentions = [x for x in self.res if x.cle == "visite_mention"]
        classes = {x.donnee for x in mentions}
        dates = [x for x in self.res if x.cle == "date_visite"]
        source = mentions[0] if mentions else None
        if "OBLIGATOIRE" in classes and "FACULTATIVE" in classes:
            v, st, niv, rem = "CONTRADICTION : obligatoire ET facultative selon les passages", A_CONFIRMER, "CRITIQUE", \
                "Demander une clarification officielle."
        elif "OBLIGATOIRE" in classes:
            source = next(x for x in mentions if x.donnee == "OBLIGATOIRE")
            v, st, niv, rem = "OBLIGATOIRE", TROUVE, "CRITIQUE", ""
        elif "FACULTATIVE" in classes:
            v, st, niv, rem = "FACULTATIVE", TROUVE, "MOYEN", ""
        elif "RECOMMANDÉE" in classes:
            v, st, niv, rem = "RECOMMANDÉE (non obligatoire)", TROUVE, "MOYEN", ""
        elif mentions:
            v, st, niv, rem = "MENTIONNÉE – obligatoire ou non : NON PRÉCISÉ", A_CONFIRMER, "ÉLEVÉ", ""
        else:
            v, st, niv, rem = "NON MENTIONNÉE dans les documents", NON_TROUVE, "MOYEN", ""
        if dates:
            rem = (rem + " Dates : " + ", ".join(sorted({d.valeur for d in dates}))).strip()
        r = Resultat("Visite", "STATUT DE LA VISITE", v, st, niv, remarque=rem, cle="visite_statut", donnee=v)
        if source:
            r.extrait, r.fichier, r.chemin = source.extrait, source.fichier, source.chemin
            r.page, r.localisation, r.est_pdf, r.surligner = source.page, source.localisation, source.est_pdf, source.surligner
        self.res.insert(0, r)

    # ----------------------------------------------------------- CONTACTS
    def d_contacts(self, ph: Phrase):
        emails = [e.rstrip(".") for e in RE_EMAIL.findall(ph.texte)]
        tels = []
        for m in RE_TEL.finditer(ph.texte):
            s = m.group().strip()
            chiffres = re.sub(r"\D", "", s)
            if chiffres.startswith("0032"):
                chiffres = "0" + chiffres[4:]
            elif chiffres.startswith("32") and s.lstrip().startswith("+"):
                chiffres = "0" + chiffres[2:]
            if not (chiffres.startswith("0") and len(chiffres) in (9, 10)):
                continue
            if RE_DATE_NUM.fullmatch(s.replace(" ", "")) or re.fullmatch(r"0\d{3}\.\d{3}\.\d{3}", s):
                continue
            avant = norm(ph.texte[max(0, m.start() - 30):m.start()])
            if re.search(r"tva|bce|btw|kbo|entreprise|onderneming|iban|compte|rekening|n°\s*$", avant):
                continue
            tels.append(s)
        if not emails and not tels:
            return
        noms = trouver_noms(ph.texte)
        ligne_contact = bool(RE_LIGNE_CONTACT.match(ph.texte))
        if not noms and ligne_contact:  # présentation en lignes : « Nom : … » / « Adresse : … » / « Téléphone : … »
            for prec in ph.prec[:3]:
                if len(prec) > 160:
                    break
                noms = trouver_noms(prec)
                if noms:
                    break
        roles = [k for k, mc in self.r.roles.items() if mc.cherche(ph.n)]
        if not roles:  # rôle annoncé dans une phrase précédente (titre de rubrique) : la plus proche d'abord
            for prec in ph.prec[:5]:
                roles = [k for k, mc in self.r.roles.items() if mc.cherche(norm(prec))]
                if roles:
                    break
        role = " / ".join(roles[:2]) if roles else "Contact (rôle non précisé)"
        valeur = " — ".join(x for x in [", ".join(noms) or "nom NON PRÉCISÉ", ", ".join(tels), ", ".join(emails)] if x)
        niveau = "ÉLEVÉ" if any(k in role for k in ("Visite", "Questions")) else "MOYEN"
        r = self.ajouter(ph, "Contacts", role, valeur, TROUVE if roles else A_CONFIRMER, niveau,
                         surligner=(emails or tels)[0], cle="contact", donnee="|".join(sorted(emails + tels)))
        r._contact = (noms, tels, emails, roles)
        r._ligne = ligne_contact

    def fusionner_contacts(self):
        """Regroupe nom / téléphone / e-mail écrits sur des lignes successives en une seule fiche contact."""
        contacts = sorted((r for r in self.res if r.cle == "contact"), key=lambda r: r.ordre)
        a_retirer = set()
        prec = None
        for r in contacts:
            if (prec is not None and 0 < r.ordre - prec.ordre <= 2 and r.fichier == prec.fichier
                    and getattr(r, "_ligne", False)):
                n1, t1, e1, ro1 = prec._contact
                n2, t2, e2, ro2 = r._contact
                if not n2 or n2 == n1 or not n1:
                    noms = list(dict.fromkeys(n1 + n2))
                    tels, emails = list(dict.fromkeys(t1 + t2)), list(dict.fromkeys(e1 + e2))
                    roles = list(dict.fromkeys(ro1 + ro2))
                    prec._contact = (noms, tels, emails, roles)
                    prec.valeur = " — ".join(x for x in [", ".join(noms) or "nom NON PRÉCISÉ", ", ".join(tels),
                                                         ", ".join(emails)] if x)
                    if roles:
                        prec.element, prec.statut = " / ".join(roles[:2]), TROUVE
                    prec.donnee = "|".join(sorted(emails + tels))
                    prec.ordre = r.ordre
                    a_retirer.add(id(r))
                    continue
            prec = r
        self.res = [r for r in self.res if id(r) not in a_retirer]

    # ----------------------------------------------------------- ÉLIMINATOIRE, DOCUMENTS, DÉPÔT
    def d_eliminatoire(self, ph: Phrase):
        mc = self.r.eliminatoire.premier(ph.n)
        if mc:
            self.ajouter(ph, "Éliminatoire & documents", "Clause éliminatoire", f"« {mc} »", TROUVE, "CRITIQUE",
                         surligner=mc, cle="eliminatoire")
        if self.r.joindre.cherche(ph.n):
            self.ajouter(ph, "Éliminatoire & documents", "Document / pièce à joindre", ph.texte[:180],
                         TROUVE, "ÉLEVÉ" if mc else "MOYEN", cle="joindre")

    def d_depot(self, ph: Phrase):
        interdit = self.r.depot_interdit.cherche(ph.n)
        if "factu" in ph.n or not re.search(r"offre|soumission|indiening|offerte|depot|deposer|introdu",
                                            ph.n + " " + norm(ph.avant)):
            return  # « factures envoyées par e-mail » ≠ mode de dépôt de l'offre
        propre = re.search(r"offre|soumission|indiening|offerte|depot|deposer|introdu", ph.n)
        for type_, mc in self.r.depot.items():
            m = mc.premier(ph.n)
            if m and type_.startswith("Dépôt papier") and re.search(r"onderteken|sign|handtekening", ph.n):
                continue  # « ondertekend op papier » : signature, pas mode de dépôt
            if m and not propre and not RE_VERBE_DEPOT.search(ph.n):
                continue  # l'offre est citée dans la phrase précédente mais rien n'est déposé ici
            if m:
                if interdit and type_ != "Signature électronique":
                    self.ajouter(ph, "Administratif & dates", "Mode de dépôt INTERDIT", type_, TROUVE, "ÉLEVÉ",
                                 "Formulation négative : ce mode de dépôt n'est pas accepté.", surligner=m,
                                 cle="depot_interdit", donnee=type_)
                else:
                    self.ajouter(ph, "Administratif & dates", "Mode de dépôt de l'offre", type_, TROUVE, "ÉLEVÉ",
                                 surligner=m, cle="depot", donnee=type_)

    # ----------------------------------------------------------- PÉNALITÉS
    def d_penalites(self, ph: Phrase):
        r = self.r
        mc = r.pen.premier(ph.n)
        if not mc:
            # « les sanctions prévues aux articles 45 à 49… » : retenu seulement si elles s'appliquent au marché
            mc = r.pen_sanctions.premier(ph.n)
            if not mc or not r.pen_sanctions_app.cherche(ph.n) or re.match(r"\s*\d+\.\s*(?:loi|arrete|reglement)", ph.n):
                return
        if r.pen_exclure.cherche(ph.n):
            return  # « Strafwetboek », « mededinging » : sanction légale, pas une pénalité du contrat
        if r.pen_neg.cherche(ph.n):
            self.ajouter(ph, "Pénalités", "Mention « pas de pénalité »", "Formulation négative", A_CONFIRMER, "FAIBLE",
                         surligner=mc, cle="penalite_neg")
            return
        montants = [m.group().strip() for m in RE_MONTANT.finditer(ph.texte)]
        if not montants and len(ph.texte) < 50:  # simple titre (« Article 12 – Pénalités »)
            return
        rem = []
        n_apres = norm(ph.apres)
        if (not montants and ph.apres and not r.pen.cherche(n_apres)
                and not any(mc.cherche(n_apres) for mc in r.financier.values())):
            suite = [m.group().strip() for m in RE_MONTANT.finditer(ph.apres)]
            if suite:
                montants = suite
                rem.append("Montant lu dans la phrase suivante.")
        unite = RE_UNITE_PEN.search(ph.n)
        plafond = r.pen_plafond.cherche(ph.n) or r.pen_plafond.cherche(norm(ph.apres))
        motifs = [k for k, x in r.pen_motifs.items() if x.cherche(ph.n)]
        motif = motifs[0] if motifs else "Motif à lire dans l'extrait"
        renvoi = ""
        if not montants:
            arts = RE_ARTICLES.search(ph.n)
            if arts:
                texte_loi = RE_NORME.search(ph.texte)
                renvoi = ("RENVOI : " + ph.texte[arts.start():arts.end()]
                          + (" de l'" + texte_loi.group() if texte_loi else ""))
                rem.append("Montant non écrit dans le cahier des charges : régime des articles cités "
                           "(à vérifier dans le texte légal).")
        morceaux = [" ; ".join(montants) if montants else (renvoi or "MONTANT NON PRÉCISÉ")]
        if unite:
            morceaux.append(ph.texte[unite.start():unite.end()].strip())
        morceaux.append("plafond : " + ("OUI (voir extrait)" if plafond else "NON TROUVÉ"))
        if r.pen_grave.cherche(ph.n):
            niveau = "CRITIQUE"
            rem.append("Peut mener à résiliation / mesures d'office.")
        elif montants and not plafond:
            niveau = "ÉLEVÉ"
        elif not montants:
            niveau = "ÉLEVÉ"
            if not renvoi:
                rem.append("Pénalité citée sans montant dans la phrase : chercher l'article de référence (ex. CGE).")
        else:
            niveau = "MOYEN"
        if len(motifs) > 1:
            rem.append("Autres motifs possibles : " + ", ".join(motifs[1:]))
        self.ajouter(ph, "Pénalités", motif, " | ".join(morceaux), TROUVE if montants else A_CONFIRMER, niveau,
                     " ".join(rem), surligner=montants[0] if montants and montants[0] in ph.texte else mc,
                     cle="penalite", donnee="plafond" if plafond else "sans_plafond")

    # ----------------------------------------------------------- MAINTENANCE
    def d_maintenance(self, ph: Phrase):
        r = self.r
        n = ph.n
        ctx = r.mnt_ctx.cherche(n) or r.mnt_ctx.cherche(norm(ph.avant[-120:]))
        # fréquence des visites d'entretien (jamais la visite des lieux)
        if ctx and not r.visite.cherche(n):
            vus = set()
            for m in RE_FREQ_NUM.finditer(n):
                nb = valeur_nombre(m.group(1))
                if nb:
                    an = nb * FACTEUR[m.group(2)]
                    vus.add(an)
                    self._freq(ph, an, ph.texte[m.start():m.end()], TROUVE)
            for m in RE_FREQ_X.finditer(n):  # « minimum 2x/an », « 4 fois par an »
                an = int(m.group(1)) * FACTEUR.get(m.group(2), 1)
                if an and an not in vus:
                    vus.add(an)
                    self._freq(ph, an, ph.texte[m.start():m.end()], TROUVE)
            for m in RE_FREQ_TOUS.finditer(n):
                nb = valeur_nombre(m.group(1))
                if nb:
                    an = (12 / nb) if m.group(2) in ("mois", "maanden") else (52 / nb) if m.group(2) in ("semaines", "weken") else 1 / nb
                    if an not in vus:
                        vus.add(an)
                        self._freq(ph, an, ph.texte[m.start():m.end()], TROUVE)
            for motif, an in FREQ_ADJ:
                for m in re.finditer(r"(?<![a-z])(?:" + motif + r")(?![a-z])", n):
                    if an in vus or AVANT_FREQ_EXCLU.search(n[max(0, m.start() - 40):m.start()]):
                        continue
                    # « fréquence annuelle des visites », « nombre de visites annuelles » : nombre par an, pas 1/an
                    if an == 1 and re.search(r"(?:frequence|nombre|nbre|aantal|frequentie)\s*(?:[\w']+\s*){0,3}$",
                                             n[max(0, m.start() - 45):m.start()]):
                        continue
                    fen = n[max(0, m.start() - 45):m.end() + 45]
                    if not CTX_FREQ.search(fen):
                        continue
                    proche = CTX_FREQ.search(n[max(0, m.start() - 25):m.end() + 25])
                    vus.add(an)
                    self._freq(ph, an, ph.texte[m.start():m.end()], TROUVE if proche else A_CONFIRMER)
        if not ctx:
            return
        for type_, mc in r.mnt_types.items():
            k = mc.premier(n)
            if k:
                self.ajouter(ph, "Maintenance", "Type de contrat", type_, TROUVE, "ÉLEVÉ", surligner=k,
                             cle="mnt_type", donnee=type_)
        k = r.mnt_perm.premier(n)
        if k:
            self.ajouter(ph, "Maintenance", "Permanence / horaires (24h/24, WE, fériés)", f"« {k} »", TROUVE, "ÉLEVÉ",
                         surligner=k, cle="mnt_permanence")
        inc, exc = r.mnt_inclus.premier(n), r.mnt_exclus.premier(n)
        if inc or exc:
            comps = [c for c, mc in r.composants.items() if mc.cherche(n)]
            quoi = ", ".join(comps) if comps else "voir extrait"
            if exc:
                self.ajouter(ph, "Maintenance", "EXCLU / en supplément", quoi, TROUVE, "MOYEN", surligner=exc, cle="mnt_exclu")
            elif RE_NEG.search(n):
                self.ajouter(ph, "Maintenance", "EXCLU ? (négation)", quoi, A_CONFIRMER, "MOYEN", surligner=inc,
                             cle="mnt_exclu")
            else:
                self.ajouter(ph, "Maintenance", "INCLUS dans le prix", quoi, TROUVE, "ÉLEVÉ", surligner=inc, cle="mnt_inclus")
        k = r.mnt_reprise.premier(n)
        if k:
            self.ajouter(ph, "Maintenance", "Reprise de l'installation existante", f"« {k} »", TROUVE, "ÉLEVÉ",
                         "Risque : défauts antérieurs à charge du prestataire ? Prévoir réserves / état des lieux.",
                         surligner=k, cle="mnt_reprise")
        k = r.mnt_rapports.premier(n)
        if k:
            self.ajouter(ph, "Maintenance", "Rapports / carnet / reporting", f"« {k} »", TROUVE, "FAIBLE", surligner=k,
                         cle="mnt_rapports")
        k = r.mnt_controles.premier(n)
        if k:
            self.ajouter(ph, "Maintenance", "Contrôles réglementaires / organisme agréé", f"« {k} »", TROUVE, "MOYEN",
                         surligner=k, cle="mnt_controles")

    def _freq(self, ph: Phrase, par_an: float, orig: str, statut: str):
        rem = ""
        if re.search(r"organisme|\bsect\b|keuring|controle periodique|inspection", ph.n):
            rem = "Peut concerner le contrôle par l'organisme agréé et non l'entretien : vérifier."
            statut = A_CONFIRMER
        pos = norm(ph.texte).find(norm(orig))
        if re.search(r"(?:minimum|au moins|min\.|minimaal|minstens)\s*:?\s*$", ph.n[max(0, pos - 15):pos]):
            orig = "minimum " + orig
            rem = (rem + " MINIMUM exigé : si c'est aussi un critère d'attribution, proposer davantage peut rapporter des points.").strip()
        self.ajouter(ph, "Maintenance", "Fréquence des visites d'entretien", f"{fmt_nb(par_an)} visite(s)/an  (« {orig} »)",
                     statut, "ÉLEVÉ", rem, surligner=orig, cle="mnt_frequence", donnee=fmt_nb(par_an))

    # ----------------------------------------------------------- CLAUSES FINANCIÈRES
    def d_financier(self, ph: Phrase):
        for type_, mc in self.r.financier.items():
            k = mc.premier(ph.n)
            if not k:
                continue
            if RE_TITRE_SECTION.match(ph.texte) and len(ph.texte) < 40:
                continue  # simple titre « Cautionnement »
            vals = [m.group().strip() for m in RE_MONTANT.finditer(ph.texte)]
            if not vals and ph.texte.rstrip().endswith(":") and ph.apres:  # « Volgende borgtocht wordt gevraagd: » ↵ « 3% … »
                vals = [m.group().strip() for m in RE_MONTANT.finditer(ph.apres)]
            if not (vals and type_ in ("Cautionnement / garantie bancaire", "Retenue de garantie", "Assurances")):
                vals += [ph.texte[m.start():m.end()] for m in RE_DUREE.finditer(ph.n)]
            if type_ == "Révision des prix / indexation":
                vals = [m.group().strip() for m in RE_FORMULE.finditer(ph.texte)]
            if re.search(r"\baucune?\b|\bpas de\b|n'y a pas|\bneant\b|\bgeen\b|niet van toepassing", ph.n):
                self.ajouter(ph, "Clauses financières", type_, "NÉANT / NON EXIGÉ (formulation négative)", TROUVE,
                             "FAIBLE", surligner=k, cle="fin", donnee=type_)
                continue
            self.ajouter(ph, "Clauses financières", type_, " ; ".join(vals) if vals else "voir extrait",
                         TROUVE if vals else A_CONFIRMER, "MOYEN", surligner=k, cle="fin", donnee=type_)

    # ----------------------------------------------------------- IDENTIFICATION
    def d_identification(self, ph: Phrase):
        cat = "Administratif & dates"
        for m in RE_REF.finditer(ph.texte):
            v = m.group(1).rstrip("._-")
            if re.search(r"\d", v):
                self.ajouter(ph, cat, "Référence du marché / dossier", v, TROUVE, "INFO", surligner=v,
                             cle="id_ref", donnee=re.sub(r"_PUB\d*$", "", re.sub(r"\s+", "", v.upper())))
        for rx, el, cle in ((RE_OBJET, "Objet du marché", "id_objet"), (RE_PA, "Pouvoir adjudicateur / maître d'ouvrage", "id_pa"),
                            (RE_SYNDIC, "Syndic / gestionnaire", "id_syndic")):
            m = rx.search(ph.texte)
            if m:
                self.ajouter(ph, cat, el, m.group(1).strip(" :-–"), TROUVE, "INFO", surligner=m.group(1)[:60], cle=cle,
                             donnee=norm(m.group(1))[:60])
            elif (ph.apres and len(ph.apres) < 160
                  and (re.fullmatch(r"\s*" + LABELS_SEULS[cle] + r"\s*:\s*", ph.texte, re.I)
                       or (re.fullmatch(r"\s*(?:[IVX]+|\d+)(?:\.\d+)*\.?\s+" + LABELS_SEULS[cle] + r"\s*", ph.texte, re.I)
                           and re.match(r"[A-ZÀ-Ý«]", ph.apres) and not ph.apres.rstrip().endswith(":")
                           and not RE_PA_EST.search(ph.apres) and not RE_OBJET_PHRASE.search(ph.apres)))):
                # « Pouvoir adjudicateur : » seul sur sa ligne → la valeur est la ligne suivante
                self.ajouter(ph, cat, el, ph.apres.strip(" :-–"), TROUVE, "INFO", surligner=ph.texte[:40], cle=cle,
                             donnee=norm(ph.apres)[:60])
        m = RE_PA_EST.search(ph.texte)
        if m:
            v = m.group(1).strip()
            self.ajouter(ph, cat, "Pouvoir adjudicateur / maître d'ouvrage", v, TROUVE, "INFO", surligner=v[:60], cle="id_pa",
                         donnee=norm(v)[:60])
        m = RE_OBJET_PHRASE.search(ph.texte)
        if m:
            v = m.group(1).strip()
            self.ajouter(ph, cat, "Objet du marché", v, A_CONFIRMER, "INFO", "Lu dans une phrase de description du marché.",
                         surligner=v[:60], cle="id_objet", donnee=norm(v)[:60])
        if RE_NB_LIBELLE.match(ph.n) and re.fullmatch(r"\s*\d{1,3}\s*\.?\s*", ph.apres or ""):
            nb = ph.apres.strip(" .")
            self.ajouter(ph, "Technique & travaux", "Nombre d'ascenseurs / installations", nb, TROUVE, "MOYEN",
                         surligner=ph.texte[:40], cle="nb_ascenseurs", donnee=nb)
        m = RE_PA_FACTURE.search(ph.texte)
        if m:
            v = m.group(1).strip()
            self.ajouter(ph, cat, "Pouvoir adjudicateur / maître d'ouvrage", v, A_CONFIRMER, "INFO",
                         "Déduit du destinataire des factures.", surligner=v[:60], cle="id_pa", donnee=norm(v)[:60])
        m = RE_LIEU.search(ph.texte)
        if m:
            v = m.group(1).strip(" :-–")
            if ph.apres and RE_ADRESSE.search(ph.apres) and len(ph.apres) < 120 and not RE_ADRESSE.search(v):
                v += ", " + ph.apres.strip().rstrip(".")
            self.ajouter(ph, cat, "Lieu d'exécution", v, TROUVE, "MOYEN", surligner=m.group(1)[:60], cle="id_lieu",
                         donnee=norm(v)[:60])
        m = RE_MONTANT_EST.search(ph.texte)
        if m and not RE_SEUIL.search(ph.n[m.start():m.start(1)]):  # « … het bedrag van 30 000 EUR » = seuil légal
            v = re.sub(r"\s+", " ", m.group(1)).strip()
            maxi = RE_MAX_LBL.match(ph.n[m.start():])
            self.ajouter(ph, cat, "Montant maximal (accord-cadre)" if maxi else "Montant estimé / seuil", v, TROUVE, "MOYEN",
                         surligner=m.group(1).strip()[:40], cle="montant_max" if maxi else "montant_estime",
                         donnee=re.sub(r"\D", "", v))
        k = self.r.procedures.premier(ph.n)
        if k:
            self.ajouter(ph, cat, "Procédure / type de marché", k, TROUVE, "INFO", surligner=k, cle="id_procedure", donnee=k)
        m = RE_LOT.search(ph.texte)
        if m and len(ph.texte) < 200:
            self.ajouter(ph, cat, f"Lot {int(m.group(1))}", m.group(2).strip(" .;"), TROUVE, "ÉLEVÉ", surligner=m.group(0)[:60],
                         cle="lot", donnee=str(int(m.group(1))))
        m = RE_NB_LOTS.search(ph.texte)
        if m:
            self.ajouter(ph, cat, "Nombre de lots", m.group(1), TROUVE, "ÉLEVÉ",
                         "Offre possible par lot : vérifier les lots qui vous concernent.", surligner=m.group(0),
                         cle="nb_lots", donnee=m.group(1))
        k = self.r.criteres.premier(ph.n)
        if k:  # critères présentés en tableau : « Prijs | 100 », « Prix 60 % », « Qualité (40 points) »
            fen = [ph.n[ph.n.find(k):]]
            for t in ph.suiv:
                if len(t) > 120:
                    break
                fen.append(norm(t))
            for c in RE_CRIT_PAIRE.finditer(" ".join(fen)):
                nb = int(c.group(2))
                if not 0 < nb <= 100:
                    continue
                u = c.group(3) or ""
                unite = " %" if u == "%" else (" points" if u else " (pondération)")
                lib = c.group(1)
                self.ajouter(ph, cat, "Critère d'attribution / pondération", f"{lib[:1].upper()}{lib[1:]} — {nb}{unite}",
                             TROUVE, "MOYEN", surligner=k, cle="id_critere", donnee=f"{lib}|{nb}")
        if (self.r.criteres.cherche(ph.n) and re.search(r"%|\bpoints\b|punten", ph.n)
                and not re.match(r"\s*(?:score|regle de trois|ponderation\s*\|)", ph.n) and not RE_POINTS.match(ph.texte)):
            self.ajouter(ph, cat, "Critère d'attribution / pondération", ph.texte[:200], TROUVE, "MOYEN", cle="id_critere")
        for m in RE_ADRESSE.finditer(ph.texte):
            self.ajouter(ph, cat, "Adresse", m.group().strip(), A_CONFIRMER, "INFO",
                         "Adresse détectée : chantier, client ou autre ? (lire l'extrait)", surligner=m.group()[:50],
                         cle="id_adresse", donnee=norm(m.group())[:50])
        for m in RE_NB_ASC.finditer(ph.n):
            nb = valeur_nombre(m.group(1))
            if not nb:
                continue
            fort = re.search(r"comprend|compte|nombre|au total|porte sur|concerne|equipe|omvat|aantal", ph.n)
            self.ajouter(ph, "Technique & travaux", "Nombre d'ascenseurs / installations", fmt_nb(nb),
                         TROUVE if fort else A_CONFIRMER, "MOYEN", surligner=ph.texte[m.start():m.end()],
                         cle="nb_ascenseurs", donnee=fmt_nb(nb))

    # ----------------------------------------------------------- TECHNIQUE
    def d_technique(self, ph: Phrase):
        r = self.r
        for m in RE_NORME.finditer(ph.texte):
            self.ajouter(ph, "Technique & travaux", "Norme / réglementation citée", m.group().strip(), TROUVE, "INFO",
                         "Relevée telle qu'écrite, non interprétée.", surligner=m.group(), cle="norme",
                         donnee=norm(m.group()).replace(" ", ""))
        actions = [a for a, mc in r.actions.items() if mc.cherche(ph.n)]
        if not actions:
            return
        comps = [c for c, mc in r.composants.items() if mc.cherche(ph.n)]
        if not comps:
            return
        if r.option.cherche(ph.n):
            nature, statut = "OPTION / VARIANTE", TROUVE
        elif r.obligation.cherche(ph.n):
            nature, statut = "OBLIGATOIRE", TROUVE
        else:
            nature, statut = "À CONFIRMER", A_CONFIRMER
        rem = []
        marques = sorted({m.group() for m in r.re_marques.finditer(ph.texte)})
        if marques:
            rem.append("Marque(s) citée(s) : " + ", ".join(marques))
        if r.equivalent.cherche(ph.n):
            rem.append("« ou équivalent » accepté.")
        if RE_NEG.search(ph.n):
            rem.append("Négation / exception dans la phrase.")
            statut = A_CONFIRMER
        for c in comps:
            self.ajouter(ph, "Technique & travaux", c, f"{' + '.join(actions)} — {nature}", statut,
                         "MOYEN" if nature == "OBLIGATOIRE" else "FAIBLE", " ".join(rem),
                         surligner=r.composants[c].premier(ph.n), cle="travaux", donnee=c)

    # ----------------------------------------------------------- DIVERS (subtilités relevées sur de vrais CSC)
    def d_divers(self, ph: Phrase):
        r, n = self.r, ph.n
        # liste « Les offres devront inclure dans leur prix les prestations suivantes : » → chaque ligne = INCLUS
        if self.liste_incluse > 0:
            if RE_TITRE_SECTION.match(ph.texte) and len(ph.texte) < 45 and not r.mnt_caches.cherche(n):
                self.liste_incluse = 0  # un titre de section termine la liste
            else:
                self.liste_incluse -= 1
                cache = r.mnt_caches.premier(n)
                self.ajouter(ph, "Maintenance", "INCLUS dans le prix (liste de prestations)", ph.texte[:160], TROUVE,
                             "ÉLEVÉ" if cache else "MOYEN",
                             "Prestation souvent sous-estimée au chiffrage : à valoriser." if cache else "",
                             surligner=ph.texte[:60], cle="mnt_liste", donnee=ph.texte[:60])
        if r.mnt_liste.cherche(n) and ph.texte.rstrip().endswith(":"):
            self.liste_incluse = 25
        elif self.liste_incluse == 0 and r.mnt_caches.cherche(n) and (r.mnt_ctx.cherche(n) or r.mnt_inclus.cherche(n)
                                                                     or "surcout" in n or "sans frais" in n):
            k = r.mnt_caches.premier(n)
            self.ajouter(ph, "Maintenance", "Prestation à chiffrer (coût caché ?)", f"« {k} »", TROUVE, "ÉLEVÉ",
                         surligner=k, cle="mnt_cache", donnee=k)
        k = r.mnt_horaires.premier(n)
        if k:
            self.ajouter(ph, "Maintenance", "Contrainte horaire / d'accès", ph.texte[:170], TROUVE, "ÉLEVÉ",
                         "Impact organisation et coût (interventions hors plages interdites).", surligner=k,
                         cle="contrainte_horaire")
        k = r.mnt_rupture.premier(n)
        if k and not RE_TITRE_SECTION.match(ph.texte):
            self.ajouter(ph, "Maintenance", "Indemnité de rupture / fin anticipée", ph.texte[:170], TROUVE, "ÉLEVÉ",
                         surligner=k, cle="rupture")
        k = r.mnt_exclu_app.premier(n)
        if k and re.search(r"ascenseur|monte-charge|appareil|installation|lift|toestel", n):
            self.ajouter(ph, "Technique & travaux", "Appareil EXCLU du marché", ph.texte[:170], TROUVE, "ÉLEVÉ",
                         "Vérifier qu'il n'est pas compté dans l'inventaire / le prix.", surligner=k, cle="appareil_exclu")
        # fiche d'appareil : « Ascenseur 1 : Otis, électrique, n° E 4952, 1980, 5 accès, charge 600 kg, 8 pers., 1,0 m/s »
        if re.search(r"ascenseur|monte-charge|lift|appareil|elevateur", n):
            champs = [m for m in RE_APPAREIL.finditer(n)]
            types = {g for m in champs for g in range(1, 7) if m.group(g)}
            if len(types) >= 3:
                marque = sorted({m.group() for m in r.re_marques.finditer(ph.texte)})
                genre = re.search(r"electrique|hydraulique|traction|gearless|sans local machine|elektrisch|hydraulisch", n)
                morceaux = (marque + ([genre.group()] if genre else [])
                            + [ph.texte[m.start():m.end()] for m in champs])
                self.ajouter(ph, "Technique & travaux", "Fiche appareil", " · ".join(morceaux), TROUVE, "INFO",
                             surligner=ph.texte[:40], cle="appareil", donnee=norm(ph.texte[:60]))
        for m in RE_CHAMP_VIDE.finditer(ph.texte):
            if "@" in ph.texte[max(0, m.start() - 30):m.end() + 30] or "www" in ph.texte[max(0, m.start() - 30):m.start()]:
                continue
            self.ajouter(ph, "Administratif & dates", "Champ du document non rempli", m.group(), A_CONFIRMER, "ÉLEVÉ",
                         "Modèle mal complété : l'information correspondante manque (demander une clarification).",
                         surligner=m.group(), cle="champ_vide", donnee=m.group())
        # « Le Pouvoir Adjudicateur n'a pas spécifié la durée. »
        if re.search(r"(?:pas|non)\s+(?:specifie|precise|defini|determine)e?\s+(?:la\s+)?duree|duree\s+(?:n'est\s+pas|non)\s+"
                     r"(?:specifiee|precisee|definie)", n):
            self.ajouter(ph, "Maintenance", "Durée du contrat", "« durée non spécifiée » (formulation du document)",
                         A_CONFIRMER, "ÉLEVÉ", "À comparer avec la durée indiquée ailleurs.", cle="duree_non_specifiee")
        k = r.prix_mode.premier(n)
        if k:
            self.ajouter(ph, "Administratif & dates", "Mode de fixation des prix", k, TROUVE, "MOYEN", surligner=k,
                         cle="prix_mode", donnee=k)
        k = r.variantes_interdites.premier(n)
        if k:
            self.ajouter(ph, "Administratif & dates", "Variantes / options", ph.texte[:150], TROUVE, "MOYEN", surligner=k,
                         cle="variantes")
        m = RE_POINTS.match(ph.texte)
        if m:
            self.ajouter(ph, "Administratif & dates", "Critère d'attribution / pondération",
                         f"{m.group(1).strip(' :')} — {m.group(2)} points", TROUVE, "MOYEN", surligner=m.group(2),
                         cle="id_critere", donnee=norm(m.group(1))[:40])

    # ----------------------------------------------------------- INVENTAIRE
    def inventaire(self, documents: list[DocumentExtrait], phrases: list[Phrase]):
        for d in documents:
            pna = d.pages_non_analysees
            val = f"{d.type} — {d.nb_pages} page(s)/bloc(s) — {d.statut}"
            rem = ""
            if d.doublon_de:
                val, rem = f"DOUBLON de « {d.doublon_de} » (non réanalysé)", ""
            if pna:
                rem = "Pages NON ANALYSÉES : " + ", ".join(p.label for p in pna[:40]) + (" …" if len(pna) > 40 else "")
            if d.erreur:
                rem = (rem + " Erreur : " + d.erreur).strip()
            ok = d.statut == "OK" and not d.doublon_de
            r = Resultat("Inventaire", d.nom, val, TROUVE if ok else A_CONFIRMER,
                         "INFO" if ok else ("ÉLEVÉ" if (pna or "NON" in d.statut) else "FAIBLE"), remarque=rem,
                         fichier=d.nom, chemin=d.chemin, localisation="document", cle="inventaire")
            self.res.append(r)
        noms = [norm(Path(d.nom).stem) for d in documents]
        cites: dict[str, Phrase] = {}
        for ph in phrases:
            for m in RE_ANNEXE.finditer(ph.texte):
                if RE_ANNEXE_LOI.match(norm(ph.texte[m.end():m.end() + 50])):
                    continue  # « bijlage II van de wet » : annexe d'un texte légal
                ident = norm(m.group(1))[:6].replace("bijlag", "bijlage") + " " + m.group(2).upper()
                cites.setdefault(ident, ph)
        # titres d'annexes donnés au sommaire (« ANNEXE B: ATTESTATION DE VISITE 21 ») → annexe incluse dans le document ?
        titres: dict[str, str] = {}
        for ph in phrases:
            m = re.match(r"(?:annexe|bijlage)\s+(\w{1,4})\s*:\s*(.{3,80}?)\s+\d{1,3}$", ph.n)
            if m:
                titres[m.group(1).upper()] = m.group(2).strip()
        debuts = {ph.n.strip()[:60] for ph in phrases}
        for ident, ph in sorted(cites.items()):
            mot, num = ident.split(" ")
            mot = "annexe" if mot.startswith("annex") else "bijlage"
            present = any(re.search(mot + r"[\s_\-.]*(?:n°|nr)?[\s_\-.]*" + re.escape(num.lower()) + r"(?![a-z0-9])", n)
                          for n in noms)
            titre = titres.get(num)
            if not present and titre and any(d.startswith(titre[:40]) for d in debuts):
                self.ajouter(ph, "Inventaire", f"Document cité : {mot.capitalize()} {num}",
                             f"incluse dans le document (« {titre} »)", TROUVE, "INFO", surligner=f"{mot} {num}",
                             cle="annexe_presente", donnee=f"{mot} {num}")
                continue
            self.ajouter(ph, "Inventaire", f"Document cité : {mot.capitalize()} {num}",
                         "fichier correspondant trouvé" if present else "AUCUN FICHIER À CE NOM – absent du dossier ?",
                         TROUVE if present else A_CONFIRMER, "INFO" if present else "MOYEN",
                         "" if present else "Vérifier si l'annexe est incluse dans un autre fichier, sinon la demander.",
                         surligner=f"{mot} {num}", cle="annexe_presente" if present else "annexe_absente",
                         donnee=f"{mot} {num}")

    # ----------------------------------------------------------- dédoublonnage
    def dedoublonner(self):
        uniques: dict[tuple, Resultat] = {}
        ordre = []
        for r in self.res:
            if r.categorie == "Inventaire" and r.cle == "inventaire":
                k = ("inv", r.fichier)
            elif r.cle in DEDOUBLON_PAR_DONNEE and r.donnee:
                k = (r.categorie, r.cle, r.donnee)  # même norme / procédure / adresse citée plusieurs fois
            elif r.cle == "fin" and r.valeur == "voir extrait":
                k = (r.categorie, r.element, r.valeur)
            else:
                coeur = norm(r.extrait.split("»» ", 1)[-1].split(" ««", 1)[0])[:160]
                k = (r.categorie, r.element, r.valeur, coeur)
            if k in uniques:
                u = uniques[k]
                if r.statut == TROUVE and u.statut != TROUVE:  # ex. nombre d'ascenseurs compté dans l'inventaire
                    u.statut, u.valeur, u.remarque = TROUVE, r.valeur, (r.remarque + " " + u.remarque).strip()
                ref = f"{r.fichier} {r.localisation}" if r.fichier != u.fichier else r.localisation
                if ref not in u.remarque:
                    u.remarque = (u.remarque + (" | Répété : " if "Répété" not in u.remarque else ", ") + ref).strip(" |")
                continue
            uniques[k] = r
            ordre.append(r)
        self.res = ordre

    # ----------------------------------------------------------- contradictions
    def contradictions(self):
        def conflit(cle, element, niveau, cmp=lambda r: r.donnee, statut=TROUVE, remarque=""):
            groupe = [r for r in self.res if r.cle == cle and (statut is None or r.statut == statut)]
            valeurs = {}
            for r in groupe:
                valeurs.setdefault(cmp(r), r)
            if len(valeurs) > 1:
                rs = list(valeurs.values())
                self.res.append(Resultat(
                    "Contradictions", element, "  ≠  ".join(f"{x.valeur} ({x.fichier}, {x.localisation})" for x in rs),
                    A_CONFIRMER, niveau, extrait="\n\n".join(f"[{x.fichier}, {x.localisation}] {x.extrait}" for x in rs),
                    fichier=rs[0].fichier, chemin=rs[0].chemin, page=rs[0].page, localisation=rs[0].localisation,
                    est_pdf=rs[0].est_pdf, surligner=rs[0].surligner,
                    remarque=remarque or "Ne pas trancher seul : demander une clarification officielle.",
                    cle="contradiction", donnee=cle))

        conflit("date_remise_offres", "Date limite de remise des offres", "CRITIQUE", cmp=lambda r: r.donnee[:10])
        conflit("date_ouverture", "Date d'ouverture des offres", "ÉLEVÉ", cmp=lambda r: r.donnee[:10])
        conflit("date_questions", "Date limite des questions", "ÉLEVÉ", cmp=lambda r: r.donnee[:10],
                remarque="Peut aussi être la date de publication des réponses : vérifier.")
        conflit("mnt_frequence", "Fréquence des visites d'entretien", "ÉLEVÉ")
        conflit("duree_validite_offre", "Délai de validité de l'offre", "MOYEN")
        conflit("duree_duree_contrat", "Durée du contrat", "MOYEN")
        conflit("nb_ascenseurs", "Nombre d'ascenseurs", "MOYEN",
                remarque="Peut être plusieurs bâtiments / sites : faire le total et le comparer à l'inventaire.")
        conflit("id_ref", "Référence du marché / dossier", "ÉLEVÉ",
                remarque="Référence différente (ancien dossier recopié ?) : vérifier quelle référence mentionner dans l'offre.")
        nonspec = [r for r in self.res if r.cle == "duree_non_specifiee"]
        durees = [r for r in self.res if r.cle == "duree_duree_contrat"]
        if nonspec and durees:
            x, y = durees[0], nonspec[0]
            self.res.append(Resultat(
                "Contradictions", "Durée du contrat", f"{x.valeur} ({x.fichier}, {x.localisation})  ≠  « non spécifiée » "
                f"({y.fichier}, {y.localisation})", A_CONFIRMER, "ÉLEVÉ",
                extrait=f"[{x.fichier}, {x.localisation}] {x.extrait}\n\n[{y.fichier}, {y.localisation}] {y.extrait}",
                fichier=x.fichier, chemin=x.chemin, page=x.page, localisation=x.localisation, est_pdf=x.est_pdf,
                surligner=x.surligner, remarque="Ne pas trancher seul : demander une clarification officielle.",
                cle="contradiction", donnee="duree_contrat"))

    # ----------------------------------------------------------- synthèse (résumé exécutif)
    def construire_synthese(self, an: Analyse):
        lignes = []

        def premier(cle, defaut=NON_PRECISE, joindre=False):
            rs = [r for r in an.resultats if r.cle == cle]
            ok = [r for r in rs if r.statut == TROUVE] or rs
            if not ok:
                return defaut, NON_TROUVE, ""
            if joindre:
                vals = list(dict.fromkeys(r.valeur for r in ok))
                return " | ".join(vals[:6]), ok[0].statut, ok[0].source
            return ok[0].valeur, ok[0].statut, ok[0].source

        def ajout(rubrique, triple):
            lignes.append((rubrique, *triple))

        def premier_fin(type_):
            rs = [r for r in an.resultats if r.cle == "fin" and r.element == type_]
            ok = [r for r in rs if r.statut == TROUVE] or rs
            return (ok[0].valeur, ok[0].statut, ok[0].source) if ok else (NON_PRECISE, NON_TROUVE, "")

        def premier_de(*cles):
            for c in cles:
                t = premier(c, joindre=True)
                if t[1] != NON_TROUVE:
                    return t
            return NON_PRECISE, NON_TROUVE, ""

        objets = [r for r in an.resultats if r.cle == "id_objet"]
        objets.sort(key=lambda r: (r.statut != TROUVE, not RE_OBJET_METIER.search(norm(r.valeur))))
        ajout("Objet du marché", (objets[0].valeur, objets[0].statut, objets[0].source) if objets
              else (NON_PRECISE, NON_TROUVE, ""))
        ajout("Référence", premier("id_ref", joindre=True))
        ajout("Pouvoir adjudicateur / maître d'ouvrage", premier("id_pa"))
        if premier("id_syndic")[1] != NON_TROUVE:
            ajout("Syndic / gestionnaire", premier("id_syndic"))
        ajout("Procédure", premier("id_procedure", joindre=True))
        ajout("Montant estimé / seuil", premier("montant_estime", joindre=True))
        lots = [r for r in an.resultats if r.cle == "lot"]
        if lots or any(r.cle == "nb_lots" for r in an.resultats):
            nb = premier("nb_lots")
            ajout("Lots", (" | ".join(f"{r.element} : {r.valeur}" for r in lots[:8]) or f"{nb[0]} lots", TROUVE,
                           (lots[0].source if lots else nb[2])))
        if any(r.cle == "montant_max" for r in an.resultats):
            ajout("Montant maximal", premier("montant_max", joindre=True))
        lieu = premier("id_lieu")
        if lieu[1] == NON_TROUVE:  # pas de libellé : adresses de l'inventaire des installations
            for t in an.tableaux:
                k = next((i for i, c in enumerate(t["colonnes"]) if re.search(r"adres", norm(c))), None)
                if t["type"] == "inventaire" and k is not None:
                    n = len({norm(l[k]).replace(" ", "") for l in t["lignes"] if l[k]})
                    lieu = (f"{n} adresse(s) différente(s) — voir l'inventaire des installations", TROUVE, t.get("source", ""))
                    break
        ajout("Lieu d'exécution", lieu)
        ajout("Nombre d'ascenseurs", premier("nb_ascenseurs", joindre=True))
        ajout("Marques des installations", premier("marques"))
        ajout("Bordereau de prix", premier("bordereau", joindre=True))
        pieces = [r for r in an.resultats if r.cle == "piece"]
        ajout("Pièces à remettre", (f"{len(pieces)} pièce(s) — dont {sum(1 for r in pieces if r.niveau == 'CRITIQUE')} sous "
                                    "peine d'irrégularité — voir la checklist" if pieces else NON_PRECISE,
                                    TROUVE if pieces else NON_TROUVE, pieces[0].source if pieces else ""))
        sel = [r for r in an.resultats if r.cle == "selection"]
        if sel:
            ajout("Critères de sélection", (f"{len(sel)} exigence(s) à prouver — voir onglet Éliminatoire & documents", TROUVE,
                                            sel[0].source))
        ajout("Cautionnement", premier_fin("Cautionnement / garantie bancaire"))
        ajout("Révision des prix", premier_fin("Révision des prix / indexation"))
        fiches = [r for r in an.resultats if r.cle == "appareil"]
        exclus = [r for r in an.resultats if r.cle == "appareil_exclu"]
        if fiches or exclus:
            ajout("Appareils décrits", (f"{len(fiches)} fiche(s) appareil" + (f" — dont {len(exclus)} EXCLU(S) du marché"
                                                                             if exclus else ""), TROUVE, ""))
        ajout("Critères d'attribution", premier("id_critere", joindre=True))
        ajout("Mode de fixation des prix", premier("prix_mode", joindre=True))
        ajout("DATE LIMITE DE REMISE", premier("date_remise_offres", joindre=True))
        ajout("Mode de dépôt", premier("depot", joindre=True))
        ajout("VISITE", premier("visite_statut"))
        ajout("Date(s) de visite", premier("date_visite", joindre=True))
        ajout("Attestation de visite", premier("visite_attestation"))
        ajout("Date limite des questions", premier("date_questions", joindre=True))
        ajout("Ouverture des offres", premier("date_ouverture", joindre=True))
        ajout("Validité de l'offre", premier("duree_validite_offre", joindre=True))
        ajout("Délai d'exécution", premier("duree_delai_execution", joindre=True))
        ajout("Début des prestations", premier_de("date_debut_contrat", "date_debut_travaux"))
        ajout("Durée du contrat / des prestations", premier_de("duree_duree_contrat", "duree_delai_execution"))
        ajout("Délai de paiement", premier("duree_delai_paiement", joindre=True))
        ajout("Contacts", (str(len([r for r in an.resultats if r.cle == "contact"])) + " contact(s) détecté(s) – voir onglet Contacts",
                           TROUVE if any(r.cle == "contact" for r in an.resultats) else NON_TROUVE, ""))
        if an.maintenance_presente:
            ajout("Type de contrat d'entretien", premier("mnt_type", joindre=True))
            ajout("Fréquence des visites d'entretien", premier("mnt_frequence", joindre=True))
            ajout("Délai de désincarcération", premier("duree_desincarceration", joindre=True))
            ajout("Délai d'intervention", premier("duree_delai_intervention", joindre=True))
            ajout("Délai de remise en service", premier("duree_remise_service", joindre=True))
            ajout("Permanence 24h/24 – 7j/7", premier("mnt_permanence", joindre=True))
            ajout("Durée du contrat", premier("duree_duree_contrat", joindre=True))
            ajout("Reconduction / préavis", (" | ".join(x for x in (premier("duree_reconduction")[0], premier("duree_preavis")[0])
                                                        if x != NON_PRECISE) or NON_PRECISE, "", ""))
        pens = [r for r in an.resultats if r.cle == "penalite"]
        ajout("Pénalités", (f"{len(pens)} clause(s) — dont {sum(1 for p in pens if p.donnee == 'sans_plafond')} sans plafond trouvé"
                            if pens else NON_PRECISE, TROUVE if pens else NON_TROUVE, ""))
        elim = [r for r in an.resultats if r.cle == "eliminatoire"]
        ajout("Clauses éliminatoires", (f"{len(elim)} passage(s) – voir onglet" if elim else "aucune formule détectée",
                                        TROUVE if elim else NON_TROUVE, ""))
        vides = [r for r in an.resultats if r.cle == "champ_vide"]
        if vides:
            ajout("Champs du document non remplis", (" | ".join(dict.fromkeys(r.valeur for r in vides)), A_CONFIRMER,
                                                     vides[0].source))
        contr = [r for r in an.resultats if r.categorie == "Contradictions"]
        ajout("Contradictions", (f"{len(contr)} à clarifier" if contr else "aucune détectée", A_CONFIRMER if contr else TROUVE, ""))
        return lignes

    # ----------------------------------------------------------- résumé décisionnel (≤ 20 lignes)
    def construire_resume(self, an: Analyse) -> list[tuple[str, str, str]]:
        """Fiche « faut-il répondre ? » : le marché, le parc (marques, années, Orona), les règles de remise.
        signal : ALERTE (rouge), ATTENTION (orange), OK (vert) ou "" (neutre)."""
        L: list[tuple[str, str, str]] = []
        syn = {s[0]: s for s in an.synthese}

        def sv(rub):
            s = syn.get(rub)
            return s[1] if s and s[2] != NON_TROUVE and s[1] != NON_PRECISE else ""

        def aj(rub, txt, sig=""):
            if txt:
                L.append((rub, txt if len(txt) <= 240 else txt[:239] + "…", sig))

        def pct(a, b):
            return int(100 * a / b + 0.5)

        def cap(s):
            s = s.strip()
            return s[:1].upper() + s[1:].lower()

        # --- le marché
        aj("Marché", sv("Objet du marché")[:170])
        aj("Client", " — ".join(x for x in (sv("Pouvoir adjudicateur / maître d'ouvrage"), sv("Lieu d'exécution")[:90],
                                             ("réf. " + sv("Référence")) if sv("Référence") else "") if x))
        rec = sv("Reconduction / préavis")
        aj("Procédure / durée", " · ".join(x for x in (sv("Procédure"),
                                                        ("durée " + sv("Durée du contrat / des prestations")) if sv("Durée du contrat / des prestations") else "",
                                                        ("début " + sv("Début des prestations")) if sv("Début des prestations") else "",
                                                        ("reconduction / préavis " + rec) if rec else "") if x))
        aj("Montant / prix", " · ".join(x for x in (("maximum " + sv("Montant maximal")) if sv("Montant maximal") else "",
                                                     ("estimé " + sv("Montant estimé / seuil")) if sv("Montant estimé / seuil") else "",
                                                     sv("Mode de fixation des prix"),
                                                     ("attribution : " + sv("Critères d'attribution")) if sv("Critères d'attribution") else "")
                                        if x))

        # --- le parc : inventaire (tableur) sinon fiches appareil du texte
        appareils: list[tuple[str, int, str, int]] = []  # (marque, année, technique, niveaux)
        source_parc = ""
        inv = next((t for t in an.tableaux if t["type"] == "inventaire"), None)
        if inv:
            nc = [norm(c) for c in inv["colonnes"]]

            def col(rx):
                return next((k for k, c in enumerate(nc) if re.search(rx, c)), None)
            km, ka = col(r"merk|marque|fabrikant|fabricant"), col(r"bouwjaar|annee|jaar|year|mise en service")
            kt, ks = col(r"techn|aandrijving|entrainement"), col(r"stopplaats|arret|niveau|acces|verdiep")
            for l in inv["lignes"]:
                marque = (re.split(r"[\s(\-]", l[km].strip().upper())[0] or "?") if km is not None and l[km].strip() else "?"
                m = re.search(r"(?:19|20)\d\d", l[ka]) if ka is not None else None
                s = re.search(r"\d{1,3}", l[ks]) if ks is not None else None
                appareils.append((marque, int(m.group()) if m else 0, cap(l[kt]) if kt is not None else "",
                                  int(s.group()) if s else 0))
            source_parc = "inventaire " + inv["titre"].split(" — ")[-1]
        exclus_txt = " ".join(r.valeur for r in an.resultats if r.cle == "appareil_exclu")
        nb_exclus = sum(1 for r in an.resultats if r.cle == "appareil_exclu")
        if not appareils:
            noms = {norm(x) for x in self.r.marques}
            for r in an.resultats:
                if r.cle != "appareil":
                    continue
                mx = r.valeur.split(" · ")
                num = next((x for x in mx if x.lower().startswith("n°")), "")
                dig = re.search(r"\d{3,}", num)
                if dig and re.search(r"\b" + dig.group() + r"\b", exclus_txt):
                    continue  # appareil exclu du marché
                marque = mx[0].upper() if norm(mx[0]) in noms else "?"
                an_ = next((int(x) for x in mx if re.fullmatch(r"(?:19|20)\d\d", x)), 0)
                tech = next((cap(x) for x in mx[:2] if re.fullmatch(r"electrique|hydraulique|traction|gearless|sans local machine|"
                                                                     r"elektrisch|hydraulisch", norm(x))), "")
                niv = next((int(m.group(1)) for x in mx for m in [re.fullmatch(r"(\d{1,3}) acc.*", norm(x))] if m), 0)
                appareils.append((marque, an_, tech, niv))
            if appareils:
                source_parc = "fiches appareil du cahier des charges"
        n = len(appareils)
        self.parc_appareils, self.parc_source = appareils, source_parc
        cpt: dict[str, int] = {}
        if n:
            for a in appareils:
                cpt[a[0]] = cpt.get(a[0], 0) + 1
            marques = ", ".join(f"{'marque ?' if k == '?' else k} {v}" for k, v in sorted(cpt.items(), key=lambda x: -x[1]))
            aj("Parc", f"{n} appareil(s) — {marques} ({source_parc})"
               + (f" — {nb_exclus} appareil(s) EXCLU(S) du marché" if nb_exclus else ""))
            o = sum(v for k, v in cpt.items() if k.startswith("ORONA"))
            aj("Orona", f"{o} appareil(s) Orona sur {n} ({pct(o, n)} %)" if o else
               f"aucun appareil Orona — parc 100 % autres marques", "OK" if o else "ATTENTION")
            ans = sorted(a[1] for a in appareils if a[1])
            if ans:
                ref = self.aujourd_hui.year
                vieux = sum(1 for x in ans if ref - x > 25)
                txt = (f"{ans[0]}" if ans[0] == ans[-1] else f"de {ans[0]} à {ans[-1]} — médiane {ans[len(ans) // 2]}")
                if vieux:
                    txt += f" — {vieux} appareil(s) de plus de 25 ans (construits avant {ref - 25})"
                if len(ans) < n:
                    txt += f" — année inconnue pour {n - len(ans)}"
                aj("Années de construction", txt, "ATTENTION" if vieux * 3 >= n else "")
            else:
                aj("Années de construction", "non précisées dans les documents", "ATTENTION")
            techs: dict[str, int] = {}
            for a in appareils:
                if a[2]:
                    techs[a[2]] = techs.get(a[2], 0) + 1
            niv = [a[3] for a in appareils if a[3]]
            aj("Technique", " — ".join(x for x in (
                ", ".join(f"{k} {v}" for k, v in sorted(techs.items(), key=lambda x: -x[1])),
                (f"{niv[0]} niveaux" if min(niv) == max(niv) else f"{min(niv)} à {max(niv)} niveaux") if niv else "") if x))
        else:
            nb = sv("Nombre d'ascenseurs")
            cites = ", ".join(f"{k} ({v}×)" for k, v in sorted(self.marques_texte.items(), key=lambda x: -x[1]))
            aj("Parc", (f"{nb} appareil(s)" if nb else "nombre d'appareils NON PRÉCISÉ")
               + (f" — marque(s) citée(s) dans le texte : {cites}" if cites else " — marque NON PRÉCISÉE")
               + " — pas d'inventaire : le demander", "ATTENTION" if nb or cites else "ALERTE")
            o = next((v for k, v in self.marques_texte.items() if norm(k) == "orona"), 0)
            aj("Orona", "Orona cité dans le texte" if o else "Orona non cité", "OK" if o else "")
            aj("Années de construction", "non précisées dans les documents", "ATTENTION")

        # --- lots, avec le nombre d'appareils par lot quand le lot nomme une marque
        lots = [r for r in an.resultats if r.cle == "lot"][:8]
        if lots:
            reste = dict(cpt)
            morceaux: list[str] = []
            multi = -1
            for r in lots:
                nl = norm(r.valeur)
                ms = [k for k in cpt if k != "?" and re.search(r"\b" + re.escape(norm(k)) + r"\b", nl)]
                if ms:
                    for k in ms:
                        reste.pop(k, None)
                    morceaux.append(f"{r.element} ({'/'.join(ms)}) : {sum(cpt[k] for k in ms)} app.")
                elif n and multi < 0 and re.search(r"verschillende|multi|divers|autres|andere|overige", nl):
                    multi = len(morceaux)
                    morceaux.append(r.element)
                else:
                    morceaux.append(f"{r.element} : {r.valeur[:60]}")
            if multi >= 0:
                o = sum(v for k, v in reste.items() if k.startswith("ORONA"))
                morceaux[multi] = (f"{morceaux[multi]} (autres marques) : {sum(reste.values())} app."
                                   + (f", dont {o} Orona" if o else ""))
            aj("Lots", " · ".join(morceaux))

        # --- règles de remise
        rem = next((r for r in an.resultats if r.cle == "date_remise_offres" and r.statut == TROUVE), None)
        depot = sv("Mode de dépôt")
        if rem:
            jours = (dt.date.fromisoformat(rem.donnee[:10]) - self.aujourd_hui).days
            quand = "DATE DÉPASSÉE" if jours < 0 else ("AUJOURD'HUI" if jours == 0 else f"J-{jours}")
            aj("Remise des offres", f"{rem.valeur} ({quand})" + (f" — {depot}" if depot else ""),
               "ALERTE" if jours <= 10 else "")
        else:
            aj("Remise des offres", "date limite NON TROUVÉE — à demander" + (f" — {depot}" if depot else ""), "ALERTE")
        vis = syn.get("VISITE", ("", NON_PRECISE))[1]
        if vis.startswith("OBLIGATOIRE") or vis.startswith("CONTRADICTION"):
            aj("Visite", " — ".join(x for x in (vis, sv("Date(s) de visite"),
                                                 ("attestation " + sv("Attestation de visite").lower()) if sv("Attestation de visite") else "")
                                    if x), "ALERTE")
        else:
            aj("Visite", vis if vis and vis != NON_PRECISE else "non mentionnée")
        aj("Questions", ("jusqu'au " + sv("Date limite des questions")) if sv("Date limite des questions") else "")
        pieces = [r for r in an.resultats if r.cle == "piece"]
        irr = sum(1 for r in pieces if r.niveau == "CRITIQUE")
        sel = sum(1 for r in an.resultats if r.cle == "selection")
        elim = sum(1 for r in an.resultats if r.cle == "eliminatoire")
        aj("Pièces & sélection", " · ".join(x for x in (
            f"{len(pieces)} pièce(s) à remettre" + (f", dont {irr} sous peine d'irrégularité" if irr else "") if pieces else "",
            f"{sel} critère(s) de sélection à prouver" if sel else "",
            f"{elim} clause(s) éliminatoire(s)" if elim else "") if x), "ATTENTION" if irr or elim else "")
        aj("Garanties", " · ".join(x for x in (("cautionnement " + sv("Cautionnement")) if sv("Cautionnement") else "",
                                                ("validité de l'offre " + sv("Validité de l'offre")) if sv("Validité de l'offre") else "",
                                                ("révision des prix : " + sv("Révision des prix")) if sv("Révision des prix") else "",
                                                ("paiement " + sv("Délai de paiement")) if sv("Délai de paiement") else "") if x))
        if an.maintenance_presente:
            aj("Entretien", " · ".join(x for x in (
                sv("Type de contrat d'entretien"), sv("Fréquence des visites d'entretien"),
                ("désincarcération " + sv("Délai de désincarcération")) if sv("Délai de désincarcération") else "",
                ("intervention " + sv("Délai d'intervention")) if sv("Délai d'intervention") else "",
                ("permanence " + sv("Permanence 24h/24 – 7j/7")) if sv("Permanence 24h/24 – 7j/7") else "") if x))
        pens = [r for r in an.resultats if r.cle == "penalite"]
        if pens:
            sp = sum(1 for p in pens if p.donnee == "sans_plafond")
            aj("Pénalités", f"{len(pens)} clause(s)" + (f", dont {sp} sans plafond trouvé" if sp else ""),
               "ATTENTION" if sp else "")
        autres = [a for a in an.alertes if a[0] in ("CRITIQUE", "ÉLEVÉ")
                  and not re.match(r"(?:Remise des offres|Date limite de remise|VISITE|Visite|\d+ clause\(s\) éliminatoire|"
                                   r"\d+ pénalité)", a[1])]
        aj("À surveiller", " | ".join(a[1] for a in autres[:3]),
           "ALERTE" if any(a[0] == "CRITIQUE" for a in autres[:3]) else "ATTENTION")
        ordre = ["Marché", "Client", "Parc", "Orona", "Années de construction", "Technique", "Lots"]  # le parc d'abord
        L.sort(key=lambda x: ordre.index(x[0]) if x[0] in ordre else len(ordre))
        return L[:20]

    # ----------------------------------------------------------- résumé rédigé (paragraphes)
    def construire_texte(self, an: Analyse) -> list[tuple[str, str]]:
        """Le résumé décisionnel rédigé en phrases : le marché, les ascenseurs, la remise, l'exécution, la vigilance."""
        syn = {s[0]: s for s in an.synthese}
        res = {r: t for r, t, _ in an.resume}

        def sv(rub):
            s = syn.get(rub)
            return s[1] if s and s[2] != NON_TROUVE and s[1] != NON_PRECISE else ""

        def phr(*xs):
            return " ".join(x for x in xs if x)

        P: list[tuple[str, str]] = []
        # --- le marché
        proc, objet, pa = sv("Procédure"), sv("Objet du marché"), sv("Pouvoir adjudicateur / maître d'ouvrage")
        genre = "un accord-cadre" if re.search(r"raamovereenkomst|accord-cadre|accord cadre", norm(proc + " " + objet)) \
            else "un marché"
        s1 = ((pa or "Le pouvoir adjudicateur (non identifié)") + f" lance {genre}" + (f" ({proc})" if proc else "")
              + (f" : « {objet.rstrip('. ')} »" if objet else "")
              + (f", référence {sv('Référence')}" if sv("Référence") else "") + ".")
        duree, debut, rec = sv("Durée du contrat / des prestations"), sv("Début des prestations"), sv("Reconduction / préavis")
        s2 = (f"Durée : {duree}" + (f", à partir du {debut}" if debut else "") + (f" ; reconduction / préavis : {rec}" if rec else "")
              + ".") if duree else (f"Début des prestations : {debut}." if debut else "")
        mx, est = sv("Montant maximal"), sv("Montant estimé / seuil")
        prix, att = sv("Mode de fixation des prix"), sv("Critères d'attribution")
        P.append(("Le marché", phr(s1, s2, f"Montant maximal : {mx}." if mx else "", f"Montant estimé : {est}." if est else "",
                                   f"Prix : {prix}." if prix else "", f"Attribution : {att}." if att else "")))
        # --- les ascenseurs
        app, src = getattr(self, "parc_appareils", []), getattr(self, "parc_source", "")
        lots = res.get("Lots", "")
        n = len(app)
        if n:
            cpt: dict[str, int] = {}
            for a in app:
                cpt[a[0]] = cpt.get(a[0], 0) + 1
            tri = sorted(cpt.items(), key=lambda x: -x[1])
            lieu = sv("Lieu d'exécution")
            s1 = (f"Le marché porte sur {n} appareil(s)" + (f" ({lieu})" if lieu else "") + ", d'après "
                  + ("l'" if src.startswith("inventaire") else "les ") + src + ".")
            s2 = "Marques : " + ", ".join(f"{'marque inconnue' if k == '?' else k} ({v})" for k, v in tri) + "."
            o = sum(v for k, v in cpt.items() if k.startswith("ORONA"))
            autres = [k for k, _ in tri if not k.startswith("ORONA") and k != "?"][:2]
            s3 = (f"Orona est présent avec {o} appareil(s), soit {int(100 * o / n + 0.5)} % du parc." if o else
                  "Aucun appareil Orona : tout le parc est d'autres marques"
                  + (f" (surtout {' et '.join(autres)})" if autres else "") + ".")
            ans = sorted(a[1] for a in app if a[1])
            if ans:
                ref = self.aujourd_hui.year
                vieux = sum(1 for x in ans if ref - x > 25)
                s4 = ((f"Année de construction : {ans[0]}" if ans[0] == ans[-1] else
                       f"Construits entre {ans[0]} et {ans[-1]} (médiane {ans[len(ans) // 2]})")
                      + (f", dont {vieux} de plus de 25 ans" if vieux else "")
                      + (f" ; année inconnue pour {n - len(ans)}" if len(ans) < n else "") + ".")
            else:
                s4 = "Les années de construction ne sont pas précisées."
            nex = sum(1 for r in an.resultats if r.cle == "appareil_exclu")
            P.append(("Les ascenseurs", phr(s1, s2, s3, s4, f"Technique : {res['Technique']}." if res.get("Technique") else "",
                                            f"Répartition par lot : {lots}." if lots else "",
                                            f"{nex} appareil(s) cité(s) sont EXCLUS du marché." if nex else "")))
        else:
            P.append(("Les ascenseurs", phr(f"Parc : {res.get('Parc', '')}.", "Les années de construction ne sont pas précisées.",
                                            f"Répartition par lot : {lots}." if lots else "")))
        # --- remettre offre
        rem = next((r for r in an.resultats if r.cle == "date_remise_offres" and r.statut == TROUVE), None)
        depot = sv("Mode de dépôt")
        if rem:
            jours = (dt.date.fromisoformat(rem.donnee[:10]) - self.aujourd_hui).days
            quand = "date dépassée" if jours < 0 else ("aujourd'hui" if jours == 0 else f"dans {jours} jour(s)")
            s1 = f"Remise des offres au plus tard le {rem.valeur} ({quand})" + (f", par : {depot}" if depot else "") + "."
        else:
            s1 = "La date limite de remise des offres n'a pas été trouvée : à demander."
        vis = syn.get("VISITE", ("", NON_PRECISE))[1]
        if vis.startswith("OBLIGATOIRE"):
            dv, at = sv("Date(s) de visite"), sv("Attestation de visite")
            s2 = "Visite des lieux OBLIGATOIRE" + (f" ({dv})" if dv else "") + (f", attestation {at.lower()}" if at else "") + "."
        elif vis.startswith("CONTRADICTION"):
            s2 = "Visite des lieux : obligatoire ou facultative selon les documents, à clarifier."
        elif vis and vis != NON_PRECISE and not vis.startswith("NON MENTION"):
            s2 = f"Visite des lieux : {vis.lower()}."
        else:
            s2 = "Aucune visite des lieux n'est mentionnée."
        q = sv("Date limite des questions")
        pieces = [r for r in an.resultats if r.cle == "piece"]
        irr = sum(1 for r in pieces if r.niveau == "CRITIQUE")
        sel = sum(1 for r in an.resultats if r.cle == "selection")
        elim = sum(1 for r in an.resultats if r.cle == "eliminatoire")
        s4 = ""
        if pieces or sel or elim:
            s4 = ("Offre à constituer : " + " ; ".join(x for x in (
                f"{len(pieces)} pièce(s) à joindre" + (f", dont {irr} sous peine d'irrégularité" if irr else "") if pieces else "",
                f"{sel} critère(s) de sélection à prouver" if sel else "",
                f"{elim} clause(s) éliminatoire(s) à respecter" if elim else "") if x) + ".")
        P.append(("Pour remettre offre", phr(s1, s2, f"Questions possibles jusqu'au {q}." if q else "", s4,
                                              f"Garanties et paiement : {res['Garanties']}." if res.get("Garanties") else "")))
        # --- exécution
        ex = phr(f"Entretien : {res['Entretien']}." if res.get("Entretien") else "",
                 f"Pénalités : {res['Pénalités']}." if res.get("Pénalités") else "")
        if ex:
            P.append(("Exécution", ex))
        if res.get("À surveiller"):
            P.append(("À surveiller", res["À surveiller"] + "."))
        return P

    # ----------------------------------------------------------- questions
    def construire_questions(self, an: Analyse) -> list[Question]:
        qs: list[Question] = []
        rs = an.resultats
        has = lambda cle: any(r.cle == cle and r.statut == TROUVE for r in rs)  # noqa: E731

        def q(prio, question, raison, source="", risque=""):
            qs.append(Question(prio, question, raison, source, risque))

        if not any(r.cle == "date_remise_offres" for r in rs):
            q("CRITIQUE", "Pouvez-vous nous confirmer la date et l'heure limites de remise des offres ainsi que le mode de dépôt ?",
              "Date limite de remise non trouvée dans les documents fournis.", "", "Offre remise hors délai = écartée.")
        elif not any(r.cle == "date_remise_offres" and " à " in r.valeur for r in rs):
            q("ÉLEVÉ", "Pouvez-vous préciser l'heure limite de remise des offres ?", "Date trouvée sans heure.",
              next(r.source for r in rs if r.cle == "date_remise_offres"), "Risque de dépôt tardif.")
        vs = next((r for r in rs if r.cle == "visite_statut"), None)
        if vs and vs.donnee.startswith("OBLIGATOIRE") and any(r.cle == "visite_modalites" for r in rs) \
                and not any(r.cle == "date_visite" for r in rs):
            q("ÉLEVÉ", "La visite des lieux étant obligatoire et organisée sur rendez-vous, pouvez-vous nous proposer une date ?",
              "Visite obligatoire sans date fixe : à organiser rapidement.", vs.source,
              "Offre nulle si la visite n'est pas effectuée avant la remise.")
        elif vs and vs.donnee.startswith("OBLIGATOIRE") and not any(r.cle == "date_visite" for r in rs):
            q("CRITIQUE", "La visite des lieux étant obligatoire, pouvez-vous nous communiquer les dates / créneaux disponibles "
              "et la personne à contacter pour l'organiser ?", "Visite obligatoire sans date trouvée.", vs.source,
              "Offre irrégulière si la visite n'est pas effectuée.")
        elif vs and (vs.statut == A_CONFIRMER):
            q("ÉLEVÉ", "Pouvez-vous confirmer si la visite des lieux est obligatoire et, le cas échéant, ses modalités "
              "(date, contact, attestation à joindre) ?", "Caractère obligatoire de la visite ambigu ou contradictoire.",
              vs.source, "Risque d'élimination.")
        elif vs and vs.statut == NON_TROUVE:
            q("MOYEN", "Une visite des installations est-elle prévue avant la remise des offres ?",
              "Aucune mention de visite trouvée.", "", "Chiffrage sans connaissance de l'état réel des installations.")
        if not any(r.cle == "date_questions" for r in rs):
            q("MOYEN", "Jusqu'à quelle date pouvons-nous adresser nos questions, et à qui ?",
              "Date limite des questions non trouvée.", "", "Questions hors délai non prises en compte.")
        if not any(r.cle == "contact" for r in rs):
            q("ÉLEVÉ", "Pouvez-vous nous communiquer la personne de contact (nom, téléphone, e-mail) pour ce dossier ?",
              "Aucun contact trouvé.", "", "Impossible d'organiser la visite / poser les questions.")
        if not any(r.cle == "nb_ascenseurs" for r in rs):
            q("MOYEN", "Pouvez-vous confirmer le nombre et l'identification des installations concernées (n° d'appareil, adresse) ?",
              "Nombre d'ascenseurs non trouvé.", "", "Erreur de chiffrage.")
        for r in rs:
            if r.cle == "penalite" and r.valeur.startswith("RENVOI"):
                q("MOYEN", f"Concernant les sanctions ({r.valeur.split(' | ')[0][9:]}), pouvez-vous préciser les montants "
                  "et plafonds qui seront appliqués en cas de non-respect des délais ?",
                  "Pénalités définies par renvoi à un texte légal, sans montant dans le cahier des charges.", r.source,
                  "Risque financier non chiffré.")
            elif r.cle == "penalite" and r.statut == A_CONFIRMER:
                q("ÉLEVÉ", f"Pouvez-vous préciser le montant et le mode de calcul de la pénalité prévue pour : {r.element.lower()} ?",
                  "Pénalité citée sans montant.", r.source, "Risque financier non chiffrable.")
            elif r.cle == "penalite" and r.donnee == "sans_plafond":
                q("MOYEN", f"La pénalité « {r.element.lower()} » ({r.valeur.split(' | ')[0]}) est-elle plafonnée ?",
                  "Aucun plafond trouvé à proximité.", r.source, "Exposition financière illimitée.")
        if an.maintenance_presente:
            if not has("mnt_frequence"):
                q("ÉLEVÉ", "Quel est le nombre de visites d'entretien préventif attendu par an et par appareil ?",
                  "Fréquence d'entretien non trouvée (ou à confirmer).", "", "Erreur de chiffrage de la maintenance.")
            if not any(r.cle == "duree_desincarceration" for r in rs):
                q("ÉLEVÉ", "Quel est le délai maximal d'intervention exigé en cas de personne bloquée en cabine, "
                  "y compris la nuit, le week-end et les jours fériés ?", "Délai de désincarcération non trouvé.", "",
                  "Pénalités / responsabilité en cas de dépassement.")
            if not any(r.cle == "duree_delai_intervention" for r in rs):
                q("MOYEN", "Quels sont les délais d'intervention attendus pour les pannes (bloquantes / non bloquantes) ?",
                  "Délai d'intervention non trouvé.", "", "Organisation du service de dépannage.")
            if not any(r.cle == "mnt_type" for r in rs):
                q("MOYEN", "Quel type de contrat est attendu (omnium / tous risques ou entretien simple) et quelles pièces "
                  "sont incluses ?", "Type de contrat non identifié.", "", "Écart majeur de prix selon le type.")
            if not any(r.cle == "duree_duree_contrat" for r in rs):
                q("MOYEN", "Quelle est la durée du contrat d'entretien et ses conditions de reconduction / résiliation ?",
                  "Durée du contrat non trouvée.", "", "Engagement à long terme non maîtrisé.")
            for r in rs:
                if r.cle == "mnt_reprise":
                    q("ÉLEVÉ", "Un état des lieux contradictoire des installations sera-t-il réalisé à la reprise, et les défauts "
                      "existants (remarques de l'organisme de contrôle, pièces obsolètes) sont-ils exclus de notre responsabilité ?",
                      f"Clause de reprise : {r.valeur}", r.source, "Prise en charge de défauts préexistants.")
                    break
        for r in rs:
            if r.categorie == "Contradictions":
                q(r.niveau if r.niveau in ("CRITIQUE", "ÉLEVÉ") else "MOYEN",
                  f"Les documents mentionnent des valeurs différentes pour « {r.element} » : {r.valeur}. "
                  "Pouvez-vous confirmer la valeur applicable ?", "Contradiction entre documents.", r.source,
                  "Offre basée sur une mauvaise hypothèse.")
            elif r.cle == "annexe_absente":
                q("MOYEN", f"Le dossier fait référence à « {r.donnee.capitalize()} » que nous ne retrouvons pas. "
                  "Pouvez-vous nous la transmettre ?", "Document cité mais absent des fichiers reçus.", r.source,
                  "Exigences ou pénalités cachées dans l'annexe manquante.")
        vides = list(dict.fromkeys(r.valeur for r in rs if r.cle == "champ_vide"))
        if vides:
            src = next(r.source for r in rs if r.cle == "champ_vide")
            q("ÉLEVÉ", "Le document contient des champs non complétés (« " + " », « ".join(vides[:4]) + " »). "
              "Pouvez-vous nous transmettre les informations manquantes ?", "Modèle de document mal complété.", src,
              "Offre établie sur des informations incomplètes (ex. critères d'attribution).")
        if not any(r.cle == "duree_validite_offre" for r in rs):
            q("FAIBLE", "Quel est le délai de validité des offres ?", "Non trouvé.", "", "Engagement de prix dans la durée.")
        qs.sort(key=lambda x: NIVEAUX.index(x.priorite))
        return qs

    # ----------------------------------------------------------- alertes
    def construire_alertes(self, an: Analyse):
        al = []
        rs = an.resultats
        vs = next((r for r in rs if r.cle == "visite_statut"), None)
        if vs and vs.donnee.startswith("OBLIGATOIRE"):
            dates = sorted({r.valeur for r in rs if r.cle == "date_visite"})
            rdv = any(r.cle == "visite_modalites" for r in rs)
            al.append(("CRITIQUE", "VISITE OBLIGATOIRE" + (" — " + ", ".join(dates) if dates else
                                                           (" — sur rendez-vous (pas de date fixe) : la planifier"
                                                            if rdv else " — date NON TROUVÉE"))))
        elif vs and vs.donnee.startswith("CONTRADICTION"):
            al.append(("CRITIQUE", "VISITE : obligatoire ET facultative selon les documents — à clarifier"))
        elif vs and vs.statut == A_CONFIRMER:
            al.append(("ÉLEVÉ", "Visite mentionnée : caractère obligatoire non précisé"))
        for r in rs:
            if r.cle == "date_remise_offres" and r.statut == TROUVE:
                d = dt.date.fromisoformat(r.donnee[:10])
                jours = (d - self.aujourd_hui).days
                quand = "DATE DÉPASSÉE" if jours < 0 else ("AUJOURD'HUI" if jours == 0 else f"J-{jours}")
                al.append(("CRITIQUE" if jours <= 10 else "ÉLEVÉ", f"Remise des offres : {r.valeur} ({quand}) — {r.source}"))
                break
        else:
            al.append(("CRITIQUE", "Date limite de remise des offres NON TROUVÉE"
                       + (" — procédure négociée : elle figure souvent dans la lettre d'invitation, à vérifier"
                          if getattr(self, "procedure_negociee", False) else "")))
        n = sum(1 for r in rs if r.cle == "eliminatoire")
        if n:
            al.append(("CRITIQUE", f"{n} clause(s) éliminatoire(s) à respecter (onglet Éliminatoire & documents)"))
        n = sum(1 for r in rs if r.categorie == "Contradictions")
        if n:
            al.append(("CRITIQUE", f"{n} contradiction(s) entre documents à clarifier"))
        pens = [r for r in rs if r.cle == "penalite"]
        if pens:
            sp = sum(1 for r in pens if r.donnee == "sans_plafond")
            al.append(("ÉLEVÉ", f"{len(pens)} pénalité(s) détectée(s), dont {sp} sans plafond trouvé"))
        if any(r.cle == "mnt_reprise" for r in rs):
            al.append(("ÉLEVÉ", "Clause de reprise d'installation existante (« dans l'état » / « sans réserve »…)"))
        pna = sum(len(d.pages_non_analysees) for d in an.documents)
        if pna:
            al.append(("CRITIQUE", f"{pna} page(s) NON ANALYSÉE(S) (scans sans OCR / erreurs) — voir Inventaire"))
        bad = [d.nom for d in an.documents if d.statut.startswith("NON")]
        if bad:
            al.append(("CRITIQUE", "Document(s) non analysé(s) : " + ", ".join(bad)))
        n = sum(1 for r in rs if r.cle == "annexe_absente")
        if n:
            al.append(("MOYEN", f"{n} document(s) cité(s) introuvable(s) dans le dossier"))
        vides = list(dict.fromkeys(r.valeur for r in rs if r.cle == "champ_vide"))
        if vides:
            al.append(("ÉLEVÉ", f"{len(vides)} champ(s) du document non rempli(s) (ex. « {vides[0]} ») : information manquante"))
        al.sort(key=lambda a: NIVEAUX.index(a[0]))
        return al


# ======================================================================= e-mail
def email_questions(an: Analyse, questions: list[Question] | None = None) -> str:
    qs = questions if questions is not None else an.questions
    ref = next((r.valeur for r in an.resultats if r.cle == "id_ref"), "")
    objet = next((r.valeur for r in an.resultats if r.cle == "id_objet"), "")
    date_q = next((r.valeur for r in an.resultats if r.cle == "date_questions"), "")
    titre = " – ".join(x for x in (ref, objet) if x) or "[référence du marché]"
    lignes = [f"Objet : {titre} – Demande de précisions", "", "Madame, Monsieur,", "",
              f"Dans le cadre de la préparation de notre offre pour le marché « {objet or '[objet]'} »"
              + (f" (réf. {ref})" if ref else "") + ", nous vous serions reconnaissants de bien vouloir nous "
              "apporter les précisions suivantes :", ""]
    for i, q in enumerate(qs, 1):
        lignes.append(f"{i}. {q.question}" + (f"  (réf. : {q.source})" if q.source else ""))
    lignes += ["", "Nous vous remercions d'avance pour votre retour"
               + (f", si possible avant le {date_q}." if date_q else "."), "", "Bien cordialement,", ""]
    return "\n".join(lignes)


def analyser_documents(documents: list[DocumentExtrait], aujourd_hui: dt.date | None = None) -> Analyse:
    return Analyseur(Regles(), aujourd_hui).analyser(documents)
