/* Tender Analyzer — moteur d'analyse PAR RÈGLES (portage JS de tender_analyzer/moteur.py).
   Aucune IA, aucun envoi réseau : tout se passe dans le navigateur. */
"use strict";
const TROUVE = "TROUVÉ", A_CONFIRMER = "À CONFIRMER", NON_TROUVE = "NON TROUVÉ";
const NON_PRECISE = "NON PRÉCISÉ DANS LES DOCUMENTS";
const NIVEAUX = ["CRITIQUE", "ÉLEVÉ", "MOYEN", "FAIBLE", "INFO"];
const CATEGORIES = ["Administratif & dates", "Visite", "Contacts", "Éliminatoire & documents", "Maintenance",
  "Pénalités", "Clauses financières", "Technique & travaux", "Contradictions", "Inventaire"];

/* ------------------------------------------------------------ texte */
function norm(s) { // minuscules, sans accents, MÊME LONGUEUR que l'original
  let out = "";
  for (let i = 0; i < s.length; i++) {
    const c = s[i];
    const d = c.normalize("NFD").replace(/[\u0300-\u036f]/g, "");
    let x = (d ? d[0] : c).toLowerCase();
    if (x.length !== 1) x = c;
    out += x === "\u2019" || x === "\u2018" ? "'" : x;
  }
  return out;
}
const estMajuscule = s => s !== s.toLowerCase() && s === s.toUpperCase(); // str.isupper() de Python
const esc = s => s.replace(/[.*+?^${}()|[\]\\\/-]/g, "\\$&");
class MC {
  constructor(mots) {
    const ms = [...new Set((mots || []).map(m => norm(String(m)).trim()).filter(Boolean))].sort((a, b) => b.length - a.length);
    this.re = ms.length ? new RegExp("(?<![a-z0-9])(?:" + ms.map(esc).join("|") + ")(?:e?s|e|x|en)?(?![a-z0-9])", "g") : null;
  }
  cherche(n) { if (!this.re) return false; this.re.lastIndex = 0; return this.re.test(n); }
  trouve(n) { return this.re ? [...n.matchAll(this.re)] : []; }
  premier(n) { if (!this.re) return ""; this.re.lastIndex = 0; const m = this.re.exec(n); return m ? m[0] : ""; }
}

const ABREV = /(?:\b(?:M|Mr|Mme|Mlle|Dhr|Mevr|art|Art|p|n°|tél|Tél|tel|Tel|cf|ex|min|max|Min|Max|MIN|MAX|env|Env|réf|Réf|Ir|Ing|St|av|bd|nr|Nr|blz|vb|bijv|resp|jan|fév|févr|janv|sept|oct|nov|déc|al|ch|chap)\.)$/;
const RE_TOC = /\.{5,}|…{2,}|(?:\. ){4,}|_{6,}|^(?:[IVX]+|\d+)(?:\.\d+)*\.?\s+[^.;:|]{3,90}?\s+\d{1,3}$|^(?:annexe|bijlage)\s+\w{1,4}\s*:.{3,80}\s\d{1,3}$/i;
const RE_REF_LEGALE = /(?:loi|arrete royal|a\.r\.|ar|decret|ordonnance|code|directive|wet|kb|k\.b\.|koninklijk besluit|besluit)\s+(?:du|van)\s*$/;
const RE_TITRE_SECTION = /^[^.;:!?]{2,60}$/;
// « Voorwerp van de opdracht        Raamovereenkomst … » (mise en page en colonnes) → « Voorwerp van de opdracht : … »
const RE_COLONNE = /^(\s*)([A-ZÀ-Ý][\p{L}\p{N}_'’()\/\-]*(?: [\p{L}\p{N}_'’()\/\-]+){0,5}?)[ \t]{3,}(?=\S)(?!\d+\s*$)([^\n]*\S[^\n]*)$/u;
// titre de section numéroté : « 24.3. Inhoud van de offerte », « Article 12 - Pénalités », « DEEL II. … »
const RE_TITRE_NUM = /^\s*(?:(?:deel|partie|titre|hoofdstuk|chapitre|article|artikel|art\.)\s+)?(?:[IVX]+|\d{1,2})(?:\.\d{1,2})*\.?\s*[-–:]?\s+[A-Za-zÀ-ÿ]/i;
const RE_PUCE = /^\s*(?:[-•–▪○*·]|[a-z]\)|\d{1,2}[).](?![\d.]))\s*/;
// ligne de table des matières : « 14.   PLAATSBEZOEK OF INFORMATIESESSIE          15 »
const RE_LIGNE_SOMMAIRE = /^\s*(?:(?:deel|partie|titre|hoofdstuk|chapitre)\s+)?(?:[IVX]+\.?|\d{1,2}(?:\.\d{1,2})*\.|\d{1,2}(?:\.\d{1,2})+)\s+\S+(?: \S+)*?\s{3,}\d{1,3}\s*$/i;
const RE_SEUIL = /bedrag van|het bedrag|drempel|seuil|niet bereikt|lager dan|inferieur a|en dessous de/;
const RE_MAX_LBL = /^(?:(?:totale\s+)?maximale\s+waarde|montant\s+maxim|valeur\s+maximale|maximumbedrag)/;
const RE_FORMULE = /(?<![A-Za-z])[kKpP]\s*=\s*[^.;]{5,90}/g;
const RE_VERBE_DEPOT = /indien|bezorg|overma|verstu|verzend|remett|remis|depos|envo|transmet|parvenir|onderwerp van de mail|objet du mail|objet de l'e-mail/;
const RE_ANNEXE_LOI = /^\s*(?:van|bij|de|du|a|aan)\s+(?:de\s+|la\s+|l'|het\s+)?(?:wet|loi|kb|k\.b\.|ar|a\.r\.|arrete|besluit|code|richtlijn|directive|overheidsopdrachtenwet|reglement)/;
const RE_SOUS_ENTETE = /aantal|tarief|hoeveelhe|quantit|eenheid|unite|prijs|prix|bedrag|montant/;
const RE_NUM_SEUL = /^\s*(?:§\s*\d{1,2}\.?|(?:[IVX]+|\d{1,2})(?:\.\d{1,2})*\.)\s*$/; // « 24.3. », « §1. »
const RE_LIGNE_LIBELLE = /^[A-ZÀ-Ý][\p{L}\p{N}_'’ ()\/\-]{1,40}?\s?:(?:\s|$)/u; // « Duur: 48 maand », « Objet : »
const RE_DEBUT_LIGNE = /^[A-ZÀ-Ý0-9«"(•\-–]/;
// Regroupe les lignes d'un bloc en paragraphes (le texte d'un PDF n'a pas toujours de ligne vide entre eux).
function paragraphes(lignes) {
  if (lignes.length < 2) return lignes.length ? [lignes] : [];
  const maxi = Math.max(...lignes.map(l => l.length)), paras = [];
  let cour = [];
  for (const l of lignes) {
    if (cour.length) {
      const prec = cour[cour.length - 1], nouveau = RE_DEBUT_LIGNE.test(l);
      if (RE_NUM_SEUL.test(prec)) { /* « 24.3. » ↵ « Inhoud van de offerte » : même titre */ }
      else if (prec.endsWith(":") || RE_LIGNE_LIBELLE.test(l) || (nouveau && (maxi < 50 || prec.length < 0.6 * maxi))
        || (nouveau && RE_LIGNE_LIBELLE.test(prec) && prec.length < 0.75 * maxi)) { paras.push(cour); cour = []; }
    }
    cour.push(l);
  }
  paras.push(cour);
  return paras;
}
function phrasesParagraphe(lignes) {
  const joint = lignes.join(" ").replace(/\s+/g, " ").trim();
  const parts = joint.split(/(?<=[.;!?])\s+(?=[A-ZÀ-Ý0-9«"(•\-–])/);
  const fusion = [];
  for (const p of parts) { if (fusion.length && (ABREV.test(fusion[fusion.length - 1]) || RE_NUM_SEUL.test(fusion[fusion.length - 1]))) fusion[fusion.length - 1] += " " + p; else fusion.push(p); }
  return fusion.some(p => p.length > 600) && lignes.length > 1 ? lignes.filter(Boolean) : fusion;
}
function decouperPhrases(texte) {
  texte = texte.replace(/\r/g, "").replace(/[\u00a0\u202f]/g, " ").replace(/[\ue000-\uf8ff]/g, "•"); // puces Symbol
  texte = texte.split("\n").map(l => RE_LIGNE_SOMMAIRE.test(l) ? "" : l).join("\n"); // lignes de table des matières
  texte = texte.split("\n").map(l => l.replace(RE_COLONNE, "$1$2 : $3")).join("\n");
  const phrases = [];
  for (let bloc of texte.split(/\n\s*\n/)) {
    bloc = bloc.replace(/([\p{L}\p{N}_])-\n(?=[a-zà-ÿ])/gu, "$1");
    const lignesBloc = bloc.split("\n").map(l => l.trim()).filter(Boolean);
    for (const lignes of paragraphes(lignesBloc)) phrases.push(...phrasesParagraphe(lignes));
  }
  return phrases.map(p => p.trim()).filter(Boolean);
}

/* ------------------------------------------------------------ motifs */
const MOIS = { janvier: 1, fevrier: 2, mars: 3, avril: 4, mai: 5, juin: 6, juillet: 7, aout: 8, septembre: 9, octobre: 10,
  novembre: 11, decembre: 12, januari: 1, februari: 2, maart: 3, april: 4, mei: 5, juni: 6, juli: 7, augustus: 8, oktober: 10,
  january: 1, february: 2, march: 3, june: 6, july: 7, august: 8, october: 10 };
const RE_DATE_NUM = /(?<![\d.,\/])([0-3]?\d)\s?([\/.\-])\s?([01]?\d)\s?\2\s?(\d{4}|\d{2})(?!\d|\/|[.,]\d)/g;
const RE_DATE_TXT = new RegExp("(?<![a-z0-9])(1er|[0-3]?\\d)\\s+(" + Object.keys(MOIS).sort((a, b) => b.length - a.length).join("|") + ")\\.?\\s+(\\d{4})(?!\\d)", "g");
const RE_HEURE = /(?<![\d\/.,])([01]?\d|2[0-3])\s*(?:h|u|:|heures?|uur|\.(?=[0-5]\d\s*(?:uur|u|h)\b))\s*([0-5]\d)?(?![\d\/])/;
const NOMBRES = { un: 1, une: 1, deux: 2, trois: 3, quatre: 4, cinq: 5, six: 6, sept: 7, huit: 8, neuf: 9, dix: 10, onze: 11, douze: 12,
  quinze: 15, vingt: 20, trente: 30, quarante: 40, "quarante-cinq": 45, soixante: 60, nonante: 90, cent: 100, een: 1, twee: 2, drie: 3,
  vier: 4, vijf: 5, zes: 6, zeven: 7, acht: 8, negen: 9, tien: 10, twaalf: 12, vijftien: 15, twintig: 20, dertig: 30, zestig: 60,
  veertig: 40, vijftig: 50, zeventig: 70, tachtig: 80, negentig: 90, honderd: 100,
  septante: 70, "quatre-vingts": 80, "quatre-vingt-dix": 90, cinquante: 50 };
const NUM = "(\\d{1,4}(?:[.,]\\d+)?|" + Object.keys(NOMBRES).sort((a, b) => b.length - a.length).map(esc).join("|") + ")";
const UNITES = { jours: "jours", jour: "jours", j: "jours", jc: "jours calendrier", jo: "jours ouvrables", dagen: "jours", dag: "jours",
  werkdagen: "jours ouvrables", kalenderdagen: "jours calendrier", mois: "mois", maanden: "mois", maand: "mois", ans: "ans", an: "ans",
  annees: "ans", annee: "ans", jaar: "ans", jaren: "ans", semaines: "semaines", semaine: "semaines", weken: "semaines", week: "semaines",
  heures: "heures", heure: "heures", h: "heures", uren: "heures", uur: "heures", u: "heures", minutes: "minutes", minute: "minutes",
  min: "minutes", minuten: "minutes" };
const UNITES_NL = new Set(["dagen", "dag", "werkdagen", "kalenderdagen", "maanden", "maand", "jaar", "jaren", "weken", "uren", "uur", "minuten"]);
const RE_DUREE = new RegExp("(?<![a-z0-9,.])" + NUM + "\\s*(?:\\(\\s*\\d+\\s*\\)\\s*)?(" + Object.keys(UNITES).sort((a, b) => b.length - a.length).join("|")
  + ")(?![a-z0-9])(?!\\s*\\/\\s*\\d)(\\s+(?:ouvrables?|ouvres?|de calendrier|calendrier|calendaires?|consecutifs?|werkdagen))?", "g");
const RE_MONTANT = /(?:€|EUR(?:OS?)?)\s*\d{1,3}(?:[ .]\d{3})*(?:,\d{1,2})?(?:\s*(?:HTVA|TVAC|hors TVA))?|\d{1,3}(?:[ .]\d{3})*(?:,\d{1,2})?\s*(?:€|EUR(?:OS?)?\b|euros?\b)(?:\s*(?:HTVA|TVAC|hors TVA))?|\d+(?:,\d+)?\s*%|\d+(?:,\d+)?\s*(?:pour mille|‰|o\/oo)/gi;
const RE_UNITE_PEN = /par (?:jour|heure|semaine|mois|infraction|manquement|occurrence|intervention|ascenseur|appareil|cas|retard|panne|visite)[a-z' ]{0,30}|per (?:dag|uur|week|maand|inbreuk|geval|lift)[a-z ]{0,20}|journaliere?s?|dagelijks/;
const RE_NEG = /(?:\bne\b|\bn')[^.;]{0,40}?\b(?:pas|jamais|aucun|aucune|nullement|plus)\b|\bsauf\b|\bexcepte\b|a l'exception|\bhormis\b|\bniet\b|\bgeen\b|\bbehalve\b|uitgezonderd|\bnon\b/;
const RE_EMAIL = /[\w.+-]+@[\w-]+(?:\.[\w-]+)+/g;
const RE_TEL = /(?<!\d)(?:\+32|0032)\s?\(?0?\)?\s?\d{1,3}(?:[\s.\/-]?\d{2,3}){2,4}(?!\d)|(?<![\d\/.,])0\d{1,3}(?:[\s.\/-]?\d{2,3}){2,4}(?!\d|\/\d|[.,]\d)/g;
const TITRES = "(?:M\\.|Mr\\.?|Mme\\.?|Mlle\\.?|Monsieur|Madame|Dhr\\.?|Mevr\\.?|De heer|Mevrouw|Ir\\.?|Ing\\.?)";
const MOT_NOM = "(?:[A-ZÀ-Ý][\\p{L}'-]+|[A-ZÀ-Ý]\\.)";
const RE_NOM = new RegExp("\\b" + TITRES + "\\s+(" + MOT_NOM + "(?:\\s+(?:" + MOT_NOM + "|de|van|der|den|le|la|De|Van)){0,3})", "gu");
const RE_NOM2_LBL = /(?:personne de contact|contactpersoon|fonctionnaire dirigeant|leidend ambtenaar|responsable du dossier|gestionnaire du dossier|dossierbeheerder|contact|\bnom)\s*:\s*/g;
const RE_NOM2_VAL = new RegExp("(?:" + TITRES + "\\s+)?([A-ZÀ-Ý][\\p{L}'-]+(?:\\s+[A-ZÀ-Ý][\\p{L}'-]+){1,3})", "uy");
const RE_LIGNE_CONTACT = /^\s*(?:t[ée]l[ée]phone|t[ée]l\.?|e-?mail|courriel|gsm|fax|mobile|portable|telefoon|gsm-nummer)\s*:/i;
const RE_REF_LBL = /(?:reference(?:\s+du\s+(?:marche|dossier))?|ref\.|n°\s*(?:du\s+)?(?:marche|dossier)|cahier\s+(?:special\s+)?des\s+charges\s+n°|csc\s*n°|bestek\s*(?:nr\.?|n°|nummer)|kenmerk|dossiernummer|referentie(?:nummer)?|dossier(?=\s*:)|marche\s+public\s+susmentionne\s*\()\s*:?\s*/g;
const RE_REF_VAL = /([A-Z0-9][A-Za-z0-9\/._-]{2,40}(?:\s[-–]\s[A-Za-z0-9\/._-]{2,30}){0,3})/y;
// libellé en début de phrase (« Wat de btw betreft: … » n'est pas un objet), sauf « … uit te schrijven voor: »
const RE_OBJET_LBL = /(?:^\s*(?:[\divx]+[.)]?\s*)*(?:objet\s+du\s+marche|objet\s+de\s+l'offre|objet|voorwerp\s+van\s+de\s+opdracht|betreft|concerne|onderwerp|intitule(?:\s+du\s+marche)?|titel\s+van\s+de\s+opdracht|naam\s+van\s+de\s+opdracht)|uit\s+te\s+schrijven\s+voor|lancer\s+un\s+marche\s+pour)\s*:\s*/g;
const RE_PA_LBL = /(?:pouvoir\s+adjudicateur|maitre\s+(?:de\s+l'|d')ouvrage|aanbestedende\s+(?:overheid|dienst)|aanbesteder|opdrachtgever|bouwheer)\s*:\s*/g;
const RE_SYNDIC_LBL = /(?:syndic|gestionnaire\s+de\s+l'immeuble|syndicus)\s*:\s*/g;
const LABELS_SEULS = { id_objet: /^\s*(?:objet\s+du\s+marche|objet|voorwerp\s+van\s+de\s+opdracht|onderwerp|betreft|concerne|intitule)\s*:\s*$/,
  id_pa: /^\s*(?:pouvoir\s+adjudicateur|maitre\s+(?:de\s+l'|d')ouvrage|aanbestedende\s+(?:overheid|dienst)|opdrachtgever|bouwheer)\s*:\s*$/,
  id_syndic: /^\s*(?:syndic|syndicus|gestionnaire\s+de\s+l'immeuble)\s*:\s*$/ };
// titre de section numéroté sans deux-points (« 1. Aanbestedende overheid »), valeur à la ligne suivante
const LABELS_TITRES = Object.fromEntries(Object.entries(LABELS_SEULS).map(([k, re]) =>
  [k, new RegExp("^\\s*(?:[ivx]+|\\d+)(?:\\.\\d+)*\\.?\\s+" + re.source.replace(/^\^\\s\*/, "").replace(/\\s\*:\\s\*\$$/, "") + "\\s*$")]));
const RE_OBJET_METIER = /ascenseur|lift|elevat|monte-charge|entretien|maintenance|onderhoud|moderni|renov|remplacement|vervang|herstelling|reparation/;
const RE_PA_FACTURE_LBL = /factu(?:re|ur)s?\b[^.]{0,60}?\b(?:adressee?s?|libellee?s?|etablie?s?|gericht|opgemaakt|op\s+naam)\s+(?:a|aan|au\s+nom\s+de|op\s+naam\s+van)\s+(?:l'|la\s+|le\s+|les\s+|de\s+|het\s+|du\s+)?/g;
const RE_PA_VAL = /([A-ZÀ-Ý][^,;.(]{3,80})/y;
const RE_LIEU_LBL = /(?:lieu\s+d'execution|lieux?\s+de\s+(?:la\s+)?prestations?|lieu\s+des\s+(?:travaux|prestations)|adresse\s+du\s+(?:chantier|site)|plaats\s+(?:van\s+)?uitvoering|uitvoeringsplaats|plaats\s+van\s+de\s+werken|adres\s+van\s+de\s+werf)\s*:\s*/;
const RE_LOT = /(?<![a-z])(?:perceel|lot)\s+(\d{1,2})\s*[:\-–]\s*(.{3,140}?)\s*$/i;
const RE_NB_LOTS = /(?:bestaat\s+uit|comporte|comprend|divis[ée]\s+en|est\s+r[ée]parti\s+en|in)\s+(\d{1,2})\s+(?:percelen|lots)(?![\p{L}\p{N}_])/iu;
const RE_MONTANT_EST = /(?:maximale\s+waarde|totale\s+maximale\s+waarde|montant\s+maxim(?:al|um)|valeur\s+maximale|maximumbedrag|montant\s+estim[ée]|valeur\s+estim[ée]e|estimation\s+du\s+march[ée]|budget(?:\s+estim[ée])?|geraamd\s+bedrag|raming|geschatte\s+waarde|beperkte\s+waarde|faible\s+montant)[^.\d]{0,70}?((?:<|≤|inf[ée]rieur\s+[àa]|minder\s+dan|max(?:imum)?\.?)?\s*(?:€\s*)?\d{1,3}(?:[ .]\d{3})+(?:,\d{1,2})?\s*(?:€|EUR|euros?)(?:\s*(?:HTVA|hors\s+TVA|TVAC|excl(?:usief|\.)?\s*BTW|incl(?:usief|\.)?\s*BTW))?)/i;
const RE_CRIT_PAIRE = /(?<![a-z])(prix|prijs|qualite(?:\s+technique)?|kwaliteit|valeur\s+technique|technische\s+waarde|delai(?:\s+d'(?:execution|intervention))?|uitvoeringstermijn|interventietermijn|termijn|duurzaamheid|environnement|milieu|service\s+apres-vente|methodologie|organisation|organisatie|planning|plan\s+de\s+maintenance|onderhoudsplan)(?![a-z])[^0-9]{0,30}?(?<![\d.,])(\d{1,3})(?![\d.,\/])(?!\s*(?:\(|uur|uren|u(?![\p{L}\p{N}_])|h(?![\p{L}\p{N}_])|heures?|dagen|dag(?![\p{L}\p{N}_])|jours?|minuten|minutes?|min(?![\p{L}\p{N}_])|werkdagen|kalenderdagen|maanden|maand|mois|jaar|ans?(?![\p{L}\p{N}_])|euro|eur(?![\p{L}\p{N}_])|€))\s*(%|points?|punten|pts)?/gu;
const RE_CHAMP_VIDE = /\b[A-Z][a-z]+_[A-Z][A-Za-z]{2,}\d*\b|\[\s*(?:à compléter|a completer|te vervolledigen|in te vullen|invullen|xxx+|\.{3,})\s*\]|\bXXXX+\b/g;
// \b et \w de Python sont Unicode : NW = « pas un caractère de mot »
const NW = "(?![\\p{L}\\p{N}_])", NWA = "(?<![\\p{L}\\p{N}_])", WU = "[\\p{L}\\p{N}_]";
const RE_UEA = new RegExp("uniform europees aanbestedingsdocument|document unique de marche europeen|" + NWA + "uea" + NW + "|" + NWA + "espd" + NW + "|" + NWA + "dume" + NW, "u");
const RE_ANNEXE_ACTION = new RegExp("(?:bijlage|annexe)\\s+(?:n°\\s*|nr\\.?\\s*)?(\\d{1,2}|[a-z])" + NW + "[^.;]{0,80}?" + NWA + "(?:invullen|ingevuld|in te vullen|"
  + "ondertekend|ondertekenen|te ondertekenen|bijvoegen|toevoegen|toe te voegen|vervolledig" + WU + "*|"
  + "compl[ée]t" + WU + "*|sign[ée]" + WU + "*|joindre|jointe?s?|remplir|rempli" + WU + "*)"
  + "|" + NWA + "(?:invullen|vervolledig" + WU + "*|ingevulde|compl[ée]ter|remplir|joindre)" + NW + "[^.;]{0,60}?"
  + "(?:bijlage|annexe)\\s+(?:n°\\s*|nr\\.?\\s*)?(\\d{1,2}|[a-z])" + NW, "gu");
const RE_SELECTION_FORTE = /minima|minimum|minstens|ten minste|au moins|moet|moeten|doit|doivent|dient|dienen|vereist|exig|verplicht|obligatoire|requis/;
const RE_ATTEST_EXCLUSION = /rsz|onss|sociale zekerheid|securite sociale|fiscale schulden|dettes fiscales|strafregister|casier judiciaire|faillissement|faillite|niet-faling|non-faillite/;
const RE_QUESTIONS = new RegExp(NWA + "(?:vragen|vraag|opmerkingen|questions?|renseignements|forum)" + NW, "u");
const RE_PERIODE = /^\s*(?:tem|t\.e\.m\.?|tot en met|tot|au|jusqu'au|-|–)\s*\d{1,2}\s?[\/.\-]\s?\d{1,2}/;
const RE_OFFRE = /\b(?:offres?|offertes?|soumissions?|inschrijvings?|prijsofferte|prijsvoorstel|devis)\b/;
const RE_ECHEANCE = /au plus tard|ten laatste|uiterlijk|avant le|pour le|tot en met|limite|parvenir|deadline|\b(?:voor|avant|tegen)\s+(?:\w+dag\s+)?$/;
const RE_PA_EST_LBL = /(?:pouvoir\s+adjudicateur|maitre\s+(?:de\s+l'|d')ouvrage|aanbestedende\s+(?:overheid|dienst)|opdrachtgever|bouwheer)\s+(?:est|is)\s+(?:la\s+|le\s+|l'|de\s+|het\s+)?/g;
// « De aanbestedende overheid is VZW … » (même test que RE_PA_EST en Python : libellé + est/is + article + majuscule)
function aPaEst(t) { const n = norm(t); for (const l of n.matchAll(RE_PA_EST_LBL)) { RE_PA_EST_VAL.lastIndex = l.index + l[0].length; if (RE_PA_EST_VAL.exec(t)) return true; } return false; }
const RE_PA_EST_VAL = /([A-ZÀ-Ý«][^,;.]{2,100})/y;
const RE_OBJET_PHRASE_LBL = /(?:(?:de|deze)\s+opdracht\s+betreft|le\s+(?:present\s+)?marche\s+(?:porte\s+sur|a\s+pour\s+objet|concerne))\s+/;
const RE_OBJET_PHRASE_VAL = /(.{10,200}?)(?:\.\s|\.?$)/y;
const RE_ORGANISME = /^(?:vzw|asbl|ivzw|aisbl|commune|ville|cpas|ocmw|gemeente|stad|spf|fod|service public|federale overheidsdienst|rijksdienst|office national|region|gewest|province|provincie|intercommunale|regie|slsp|societe de logement|woonmaatschappij|sociale huisvestingsmaatschappij|acp|vme|association des coproprietaires|vereniging van mede-eigenaars|residentie|residence|zone de police|politiezone|universite|universiteit|hopital|ziekenhuis|chu|haute ecole|hogeschool)\b/;
const RE_NB_LIBELLE = /^\s*(?:nombre\s+d'(?:ascenseurs|appareils|installations)|aantal\s+(?:liften|toestellen|installaties))\s*:?\s*$/;
const DEDOUBLON_PAR_DONNEE = new Set(["norme", "id_procedure", "id_adresse", "id_critere", "montant_estime", "champ_vide", "id_pa", "id_objet", "nb_ascenseurs",
  "lot", "nb_lots", "selection", "exclusion", "id_ref", "montant_max"]);
function detecterLangue(n) {
  const nl = (n.match(/\b(?:het|een|van|voor|wordt|worden|zijn|niet|deze|wij|uw|bij|naar)\b/g) || []).length;
  const fr = (n.match(/\b(?:le|la|les|des|du|une|est|pour|dans|sont|aux|vous|nous|par)\b/g) || []).length;
  if (nl + fr < 20) return "";
  return nl >= 3 * fr ? "NL" : fr >= 3 * nl ? "FR" : "FR + NL";
}
const RE_ADRESSE = /(?:rue|avenue|av\.|chaussee|boulevard|bd|place|square|dreve|clos|allee|chemin|quai|[a-z\-']*(?:straat|laan|lei|steenweg|plein|dreef|kaai|markt))\b[^,\n|]{0,60}?,?\s*(?:n°\s*)?\d*\s*\w?\s*[,\-–]?\s*(?:te\s+)?(?<!\d)[1-9]\d{3}\s+[a-z][a-z\-' ]{2,30}/g;
const RE_NB_ASC = /(?<![a-z0-9,.\/])(\d{1,3}|deux|trois|quatre|cinq|six|sept|huit|neuf|dix|onze|douze|twee|drie|vier|vijf|zes|zeven|acht|negen|tien)\s+(?:[a-z\-']+\s+){0,2}?(ascenseurs?|liften|lift|elevateurs|monte-charges|appareils elevateurs|installations d'ascenseurs)(?![a-z])/g;
const RE_NORME = /\b(?:NBN\s*)?EN\s?81[-‐ ]?\d{1,3}(?:[-:+]\d+)*(?::\d{4})?|\bNBN\s?[A-Z]?\s?\d{2,5}(?:[-:]\d+)*|\b(?:A\.R\.|AR|arr[êe]t[ée] royal|K\.B\.|KB|koninklijk besluit)\s+du\s+\d{1,2}(?:er)?\s+\S+\s+\d{4}|\b(?:K\.B\.|KB|koninklijk besluit)\s+van\s+\d{1,2}\s+\S+\s+\d{4}|\b(?:directive|richtlijn)\s+20\d\d\/\d+\/(?:UE|CE|EU|EG)/gi;
const RE_ANNEXE = /\b([Aa]nnexe|ANNEXE|[Bb]ijlage|BIJLAGE)\s+(?:n°\s*|nr\.?\s*)?([A-Z]|\d{1,2}|[IVX]{1,4})\b/g;
const FREQ_ADJ = [["hebdomadaires?|wekelijks|chaque semaine|par semaine", 52], ["mensuel(?:le)?s?|maandelijks|chaque mois|par mois|elke maand|per maand", 12],
  ["bimestriel(?:le)?s?|tous les deux mois", 6], ["trimestriel(?:le)?s?|driemaandelijks|par trimestre|per kwartaal|chaque trimestre", 4],
  ["quadrimestriel(?:le)?s?", 3], ["semestriel(?:le)?s?|halfjaarlijks|par semestre|chaque semestre", 2],
  ["annuel(?:le)?s?|jaarlijks|une fois par an|chaque annee|une fois l'an", 1]];
const RE_FREQ_NUM = new RegExp(NUM + "\\s+(?:visites?|passages?|entretiens?|interventions?\\s+preventives?|controles?|bezoeken|onderhoudsbezoeken|onderhoudsbeurten|beurten|inspections?)(?:\\s+(?:d'entretien|de maintenance|preventifs?|preventives?|periodiques?|obligatoires?|minimum|au minimum))?\\s+(?:par|per|\\/)\\s*(an|annee|jaar|mois|maand|trimestre|semestre|kwartaal)(?![a-z])", "g");
const RE_FREQ_X = /(?<![\d,.])(\d{1,2})\s*(?:x|fois|maal|keer)\s*(?:\/|par|per)\s*(an|annee|jaar|mois|maand|trimestre|semestre)(?![a-z])/g;
const RE_FREQ_TOUS = new RegExp("(?:tous les|toutes les|om de|elke)\\s+" + NUM + "\\s+(mois|semaines|maanden|weken|jaar|ans)(?![a-z])", "g");
const RE_ARTICLES = /articles?\s+\d+(?:\/\d+)?(?:\s*(?:,|a|à|et|tot|en)\s*\d+(?:\/\d+)?)*/;
const RE_POINTS = /^\s*(?:\d+[.)]\s*)?(.{4,120}?)\s*\(\s*(\d{1,3})\s*(?:points?|pts|%)\s*\)/;
const RE_APPAREIL = /(\d{1,3}[.,]\d{3}|\d{2,5})\s*kg|(\d{1,2})\s*(?:pers\b|personnes)|(\d[.,]\d{1,2})\s*m\/s|(\d{1,2})\s*(?:acces|niveaux|arrets|stops|toegangen)|\b(19[5-9]\d|20[0-4]\d)\b|\bn°\s*([a-z]{0,3}\s?\d{3,7})/g;
const FACTEUR = { an: 1, annee: 1, jaar: 1, mois: 12, maand: 12, trimestre: 4, kwartaal: 4, semestre: 2 };
const CTX_FREQ = /visite|entretien|maintenance|passage|onderhoud|controle|nazicht|inspection|graissage|nettoyage/;
const AVANT_FREQ_EXCLU = /(?:prix|montant|forfait|redevance|rapport|facture|facturation|paiement|cout|budget|factuur|prijs|indexation|revision|abonnement|tableau|releve)\s*(?:\w+\s*){0,2}$/;

const valeurNombre = s => { s = s.trim(); if (s in NOMBRES) return NOMBRES[s]; const v = parseFloat(s.replace(",", ".")); return isNaN(v) ? null : v; };
const fmtNb = x => Number.isInteger(x) ? String(x) : x.toFixed(2).replace(/0+$/, "").replace(/\.$/, "");
const pad = n => String(n).padStart(2, "0");
function trouverNoms(texte) {
  const noms = [...texte.matchAll(RE_NOM)].map(m => m[1]);
  const n = norm(texte);
  for (const m of n.matchAll(RE_NOM2_LBL)) { RE_NOM2_VAL.lastIndex = m.index + m[0].length; const v = RE_NOM2_VAL.exec(texte); if (v) noms.push(v[1]); }
  return [...new Set(noms.map(x => x.trim()))];
}

/* ------------------------------------------------------------ règles */
class Regles {
  constructor(b) {
    const m = o => Object.fromEntries(Object.entries(o || {}).map(([k, v]) => [k, new MC(v)]));
    this.dates = Object.fromEntries(Object.entries(b.dates).map(([k, v]) => [k, [v, new MC(v.mots)]]));
    this.durees = Object.fromEntries(Object.entries(b.durees).map(([k, v]) => [k, [v, new MC(v.mots)]]));
    const v = b.visite;
    Object.assign(this, { visite: new MC(v.mots), visiteExclure: new MC(v.exclure), visiteFac: new MC(v.facultative), visiteObl: new MC(v.obligatoire),
      visiteRec: new MC(v.recommandee), visiteAtt: new MC(v.attestation), visiteIns: new MC(v.inscription) });
    this.roles = m(b.contacts_roles);
    this.eliminatoire = new MC(b.eliminatoire); this.joindre = new MC(b.documents_joindre); this.depot = m(b.depot);
    this.depotInterdit = new MC(b.depot_interdit);
    const p = b.penalites;
    Object.assign(this, { pen: new MC(p.mots), penNeg: new MC(p.negation), penExclure: new MC(p.exclure), penPlafond: new MC(p.plafond), penGrave: new MC(p.grave),
      penMotifs: m(p.motifs), penSanctions: new MC(p.sanctions), penSanctionsApp: new MC(p.sanctions_application) });
    const t = b.maintenance;
    this.mntObjet = new MC(t.objet_fort);
    this.sections = m(b.sections); this.piecesExigence = new MC(b.pieces_exigence); this.selectionExigence = new MC(b.selection_exigence);
    const tb = b.tableaux || {};
    this.tabPrix = new MC(tb.prix); this.tabInventaire = new MC(tb.inventaire);
    Object.assign(this, { mntCtx: new MC(t.contexte), mntTypes: m(t.types_contrat), mntPerm: new MC(t.permanence), mntInclus: new MC(t.inclus),
      mntExclus: new MC(t.exclus), mntReprise: new MC(t.reprise), mntRapports: new MC(t.rapports), mntControles: new MC(t.controles),
      mntListe: new MC(t.liste_incluse), mntCaches: new MC(t.couts_caches), mntHoraires: new MC(t.contraintes_horaires),
      mntRupture: new MC(t.rupture), mntExcluApp: new MC(t.appareil_exclu) });
    this.financier = m(b.financier); this.procedures = new MC(b.procedures); this.criteres = new MC(b.criteres);
    this.prixMode = new MC(b.prix_mode); this.variantesInterdites = new MC(b.variantes_interdites);
    this.composants = m(b.composants); this.actions = m(b.actions);
    this.obligation = new MC(b.obligation); this.option = new MC(b.option); this.equivalent = new MC(b.equivalent);
    this.marques = b.marques; this.fabricants = b.fabricants || [];
    this.reFabricants = this.fabricants.length ? new RegExp("\\b(" + this.fabricants.slice().sort((a, c) => c.length - a.length).map(esc).join("|") + ")\\b", "gi") : null;
    this.reMarques = new RegExp("\\b(" + b.marques.slice().sort((a, c) => c.length - a.length).map(esc).join("|") + ")\\b", "gi");
  }
}

function plusProche(n, debut, fin, dico, portee = 160) {
  let meilleur = null, dmin = null;
  for (const [cle, [, mc]] of Object.entries(dico)) for (const m of mc.trouve(n)) {
    const s = m.index, e = m.index + m[0].length;
    const d = e <= debut ? debut - e : s >= fin ? (s - fin) * 1.6 : 0;
    if (d <= portee && (dmin === null || d < dmin)) { meilleur = cle; dmin = d; }
  }
  return meilleur;
}
const source = r => r && r.fichier ? `${r.fichier}, ${r.localisation}` : "";

/* ------------------------------------------------------------ analyseur */
class Analyseur {
  constructor(regles, aujourdHui) { this.r = regles; this.today = aujourdHui || new Date(); this.res = []; }

  ajouter(ph, categorie, element, valeur, statut, niveau = "INFO", remarque = "", surligner = "", cle = "", donnee = "") {
    const r = { categorie, element, valeur, statut, niveau, remarque, cle, donnee, extrait: "", fichier: "", page: 0, localisation: "",
      surligner: "", note: "", estPdf: false, ordre: -1 };
    if (ph) Object.assign(r, { extrait: extraitDe(ph), fichier: ph.page.fichier, page: ph.page.numero, localisation: ph.page.label,
      estPdf: ph.page.estPdf, surligner: surligner || ph.texte.slice(0, 80), ordre: ph.i });
    this.res.push(r); return r;
  }

  analyser(documents) {
    this.res = [];
    const an = { documents, resultats: [], questions: [], alertes: [], synthese: [], tableaux: [], maintenancePresente: false, nbPhrases: 0, langue: "", resume: [], resumeTexte: [],
      dateAnalyse: new Date().toLocaleString("fr-BE") };
    const vus = {};
    for (const d of documents) { if (d.hash && vus[d.hash]) d.doublonDe = vus[d.hash]; else if (d.hash) vus[d.hash] = d.nom; }
    const phrases = [];
    for (const d of documents) {
      if (d.doublonDe) continue;
      for (const p of d.pages) {
        if (!pageAnalysee(p)) continue;
        const t = decouperPhrases(p.texte);
        t.forEach((x, i) => phrases.push({ texte: x, n: norm(x), page: p, avant: i ? t[i - 1] : "", apres: i + 1 < t.length ? t[i + 1] : "" }));
      }
    }
    phrases.forEach((ph, k) => {
      ph.i = k; ph.ctx = phrases.slice(Math.max(0, k - 3), k).map(x => x.texte).join(" ");
      ph.prec = phrases.slice(Math.max(0, k - 5), k).map(x => x.texte).reverse();
      ph.suiv = phrases.slice(k + 1, k + 11).map(x => x.texte);
      if (!ph.avant && k) ph.avant = phrases[k - 1].texte;
    });
    an.nbPhrases = phrases.length;
    an.maintenancePresente = phrases.filter(ph => this.r.mntCtx.cherche(ph.n)).length >= 3 || phrases.some(ph => this.r.mntObjet.cherche(ph.n));
    an.langue = detecterLangue(phrases.map(ph => ph.n).join(" "));
    this.listeIncluse = 0;
    this.section = null; this.dernierePiece = null; this.piecesVues = new Set();
    this.tableaux = [];
    this.procedureNegociee = phrases.some(ph => ph.n.includes("negociee"));
    // marques de fabricants citées dans le texte (nb de phrases) : repli du résumé sans inventaire
    this.marquesTexte = new Map();
    if (this.r.reFabricants) {
      const canon = new Map(this.r.fabricants.map(x => [norm(x), x]));
      for (const ph of phrases) {
        const vus = new Set([...ph.texte.matchAll(this.r.reFabricants)].map(m => canon.get(norm(m[0])) ?? m[0]));
        for (const k of vus) this.marquesTexte.set(k, (this.marquesTexte.get(k) || 0) + 1);
      }
    }
    for (const ph of phrases) {
      if (RE_TOC.test(ph.texte)) continue;
      this.majSection(ph); this.dPieces(ph); this.dSelection(ph);
      this.dDates(ph); this.dDurees(ph); this.dVisite(ph); this.dContacts(ph); this.dEliminatoire(ph); this.dDepot(ph);
      this.dPenalites(ph); this.dMaintenance(ph); this.dFinancier(ph); this.dIdentification(ph); this.dTechnique(ph); this.dDivers(ph);
    }
    this.enTete(phrases); this.piecesGlobales(phrases); this.tableauxDocuments(documents); this.syntheseVisite(); this.inventaire(documents, phrases); this.fusionnerContacts(); this.dedoublonner(); this.contradictions();
    an.resultats = this.res;
    an.tableaux = this.tableauxChecklist().concat(this.tableaux);
    an.synthese = this.construireSynthese(an); an.questions = this.construireQuestions(an); an.alertes = this.construireAlertes(an); an.resume = this.construireResume(an); an.resumeTexte = this.construireTexte(an);
    const ordre = Object.fromEntries(CATEGORIES.map((c, i) => [c, i]));
    an.resultats.sort((a, b) => (ordre[a.categorie] ?? 99) - (ordre[b.categorie] ?? 99) || NIVEAUX.indexOf(a.niveau) - NIVEAUX.indexOf(b.niveau));
    return an;
  }

  dDates(ph) {
    const tr = [];
    for (const m of ph.n.matchAll(RE_DATE_NUM)) { let a = +m[4]; if (a < 100) a += 2000; tr.push([m, +m[1], +m[3], a]); }
    for (const m of ph.n.matchAll(RE_DATE_TXT)) tr.push([m, m[1] === "1er" ? 1 : +m[1], MOIS[m[2]], +m[3]]);
    for (const [m, j, mo, a] of tr) {
      const d = new Date(a, mo - 1, j);
      if (d.getMonth() !== mo - 1 || d.getDate() !== j || a < 2000 || a > 2100) continue;
      if (RE_REF_LEGALE.test(ph.n.slice(Math.max(0, m.index - 30), m.index))) continue; // « loi du 17 juin 2016 »
      const fin = m.index + m[0].length;
      const h = RE_HEURE.exec(ph.n.slice(fin, fin + 30));
      const heure = h && h.index <= 12 ? `${pad(+h[1])}:${h[2] || "00"}` : "";
      const valeur = `${pad(j)}/${pad(mo)}/${a}` + (heure ? ` à ${heure}` : "");
      const iso = `${a}-${pad(mo)}-${pad(j)}`;
      let cle = plusProche(ph.n, m.index, fin, this.r.dates);
      if (!cle && m.index < 15 && ph.avant.trimEnd().endsWith(":") && ph.avant.length < 90) { // « Indieningsdatum: » ↵ date
        const na = norm(ph.avant.trimEnd()); cle = plusProche(na, na.length, na.length, this.r.dates, 20);
      }
      if (cle === "remise_offres" && RE_QUESTIONS.test(ph.n) && !RE_OFFRE.test(ph.n)) cle = "questions"; // période des questions
      if (cle && RE_PERIODE.test(ph.n.slice(fin, fin + 40))) { // « van 30/11/2026 tem 21/12/2026 » : début de période
        const c = this.r.dates[cle][0];
        this.ajouter(ph, c.categorie, c.libelle + " — début de période", valeur, A_CONFIRMER, "INFO", "", ph.texte.slice(m.index, fin), "date_debut_periode", iso);
        continue;
      }
      const orig = ph.texte.slice(m.index, fin);
      const ech = RE_ECHEANCE.exec(ph.n.slice(Math.max(0, m.index - 60), m.index));
      if (cle) { const c = this.r.dates[cle][0]; this.ajouter(ph, c.categorie, c.libelle, valeur, TROUVE, c.niveau, "", orig, "date_" + cle, iso + (heure ? " " + heure : "")); }
      else if (RE_OFFRE.test(ph.n) && (ech || heure)) { // « offerte … ten laatste op 20/04/2026 » : remise des offres
        const c = this.r.dates.remise_offres[0];
        this.ajouter(ph, c.categorie, c.libelle, valeur, ech ? TROUVE : A_CONFIRMER, c.niveau, ech ? "" : "Déduit : date avec heure dans une phrase sur l'offre.", orig, "date_remise_offres", iso + (heure ? " " + heure : ""));
      }
      else this.ajouter(ph, "Administratif & dates", "Autre date (contexte à lire)", valeur, A_CONFIRMER, "INFO", "", orig, "date_autre", iso);
    }
  }

  dDurees(ph) {
    for (const m of ph.n.matchAll(RE_DUREE)) {
      const nb = valeurNombre(m[1]); if (!nb || nb <= 0) continue;
      const fin = m.index + m[0].length, unite = UNITES[m[2]];
      if (unite === "heures" && (m[2] === "h" || m[2] === "u")) {
        const avant = ph.n.slice(Math.max(0, m.index - 6), m.index), apres = ph.n.slice(fin, fin + 6);
        if (/^\d/.test(apres) || /-\s*$|\b(?:de|entre)\s+$/.test(avant) || /\d\s*h\s*\d*\s*(?:a|et|-)\s*$/.test(ph.n.slice(Math.max(0, m.index - 12), m.index))
          || /^\s*(?:-|a\s+\d|et\s+\d)/.test(apres)) continue; // heure d'horloge
      }
      const cle = plusProche(ph.n, m.index, fin, this.r.durees, 120); if (!cle) continue;
      const c = this.r.durees[cle][0], qual = (m[3] || "").trim();
      const donnee = `${fmtNb(nb)} ${unite}${qual ? " " + qual : ""}`;
      let statut = TROUVE, rem = "";
      if (RE_NEG.test(ph.n)) { statut = A_CONFIRMER; rem = "Phrase avec négation / exception : vérifier le sens."; }
      const orig = ph.texte.slice(m.index, fin);
      const valeur = UNITES_NL.has(m[2]) ? `${donnee} (« ${orig.trim()} »)` : orig.trim(); // « 48 maand » → « 48 mois (« 48 maand ») »
      this.ajouter(ph, c.categorie, c.libelle, valeur, statut, c.niveau, rem, orig, "duree_" + cle, donnee);
    }
  }

  dVisite(ph) {
    const r = this.r, nCtx = norm(ph.ctx);
    if (r.visiteAtt.cherche(ph.n) || (ph.n.includes("attestation") && r.visite.cherche(nCtx))) {
      const j = r.joindre.cherche(ph.n) || ph.n.includes("offre");
      if (RE_TITRE_SECTION.test(ph.texte) && !j) return;
      this.ajouter(ph, "Visite", "Attestation de visite", j ? "À JOINDRE À L'OFFRE" : "mentionnée", j ? TROUVE : A_CONFIRMER, j ? "CRITIQUE" : "ÉLEVÉ", "", "", "visite_attestation");
    }
    if (!r.visite.cherche(ph.n)) {
      if (r.visiteIns.cherche(ph.n) && /visit/.test(ph.n) && r.visite.cherche(nCtx))
        this.ajouter(ph, "Visite", "Modalités / rendez-vous de visite", "voir extrait", TROUVE, "ÉLEVÉ", "", r.visiteIns.premier(ph.n), "visite_modalites");
      return;
    }
    const nSans = r.visiteExclure.re ? ph.n.replace(r.visiteExclure.re, " ") : ph.n;
    if (!r.visite.cherche(nSans)) return;
    if (RE_TITRE_SECTION.test(ph.texte) && !(r.visiteObl.cherche(ph.n) || r.visiteFac.cherche(ph.n))) return;
    let classe, niveau;
    if (r.visiteFac.cherche(ph.n)) [classe, niveau] = ["FACULTATIVE", "MOYEN"];
    else if (r.visiteObl.cherche(ph.n)) [classe, niveau] = ["OBLIGATOIRE", "CRITIQUE"];
    else if (r.visiteRec.cherche(ph.n)) [classe, niveau] = ["RECOMMANDÉE", "MOYEN"];
    else [classe, niveau] = ["MENTIONNÉE (caractère non précisé)", "ÉLEVÉ"];
    let statut = ["OBLIGATOIRE", "FACULTATIVE", "RECOMMANDÉE"].includes(classe) ? TROUVE : A_CONFIRMER;
    const rem = [];
    if (classe === "OBLIGATOIRE" && RE_NEG.test(ph.n)) { statut = A_CONFIRMER; rem.push("Négation dans la phrase : vérifier si la visite est vraiment obligatoire."); }
    if (r.visiteIns.cherche(ph.n)) rem.push("Prise de rendez-vous / inscription mentionnée.");
    if (r.eliminatoire.cherche(ph.n)) rem.push("Sanction : offre irrégulière / écartée si la visite n'est pas faite.");
    this.ajouter(ph, "Visite", "Mention de visite des lieux", classe, statut, niveau, rem.join(" "), r.visite.premier(ph.n), "visite_mention", classe);
  }

  /* ---------------------------------------------------------- sections du cahier des charges */
  majSection(ph) { // section courante d'après le dernier titre numéroté (« 24.3. Inhoud van de offerte » → pièces)
    const t = ph.texte;
    if (t.length > 110 || !(RE_TITRE_NUM.test(t) || (estMajuscule(t) && t.length < 80))) return;
    if (/[.;]$/.test(t.trimEnd()) && t.length > 60) return;
    const s = Object.entries(this.r.sections).find(([, mc]) => mc.cherche(ph.n));
    this.section = s ? s[0] : null;
    this.dernierePiece = null;
  }

  _piece(ph, texte, cleUnique) {
    if (this.piecesVues.has(cleUnique)) return null;
    this.piecesVues.add(cleUnique);
    const exig = this.r.piecesExigence.premier(ph.n);
    const r = this.ajouter(ph, "Éliminatoire & documents", "Pièce à remettre avec l'offre", texte.slice(0, 170), TROUVE, exig ? "CRITIQUE" : "ÉLEVÉ",
      exig ? "Exigence forte : « " + exig + " »" : "", texte.slice(0, 60), "piece", cleUnique);
    r._exigence = exig ? "OBLIGATOIRE (" + exig + ")" : "demandée";
    return r;
  }

  dPieces(ph) {
    if (this.section !== "pieces") return;
    const puce = RE_PUCE.exec(ph.texte);
    if (puce && ph.texte.length > puce[0].length + 2) {
      const t = ph.texte.slice(puce[0].length).trim();
      this.dernierePiece = this._piece(ph, t, "p:" + norm(t).slice(0, 50)) || this.dernierePiece;
    } else if (this.dernierePiece) {
      const exig = this.r.piecesExigence.premier(ph.n);
      if (exig && this.dernierePiece.niveau !== "CRITIQUE") { // « … kan leiden tot de onregelmatigheid »
        this.dernierePiece.niveau = "CRITIQUE";
        this.dernierePiece.remarque = "Exigence forte : « " + exig + " »";
        this.dernierePiece._exigence = "OBLIGATOIRE (" + exig + ")";
      }
    }
  }

  piecesGlobales(phrases) { // annexes à compléter / signer / joindre et UEA, où qu'elles soient citées
    const uea = phrases.find(ph => RE_UEA.test(ph.n));
    if (uea && ![...this.piecesVues].some(x => x.startsWith("uea"))) this._piece(uea, "UEA / ESPD (Document unique de marché européen) — à compléter", "uea");
    for (const ph of phrases) {
      if (RE_TOC.test(ph.texte)) continue;
      for (const m of ph.n.matchAll(RE_ANNEXE_ACTION)) {
        const num = (m[1] || m[2]).toUpperCase();
        if ([...this.piecesVues].some(x => ["bijlage", "annexe"].some(w => x.includes(norm(`${w} ${num}`))))) continue;
        const cle = `annexe ${num}`;
        if (this.piecesVues.has(cle)) continue;
        const voisine = this.res.filter(r => r.cle === "piece" && ph.i - r.ordre >= 0 && ph.i - r.ordre <= 4)
          .reduce((m, r) => (m === undefined || r.ordre > m.ordre ? r : m), undefined); // la plus proche au-dessus
        if (voisine) { // déjà relevée dans la liste « contenu de l'offre » juste au-dessus
          if (!new RegExp("(?:bijlage|annexe)\\s+" + esc(num.toLowerCase()) + "(?![\\p{L}\\p{N}_])", "u").test(norm(voisine.valeur))) voisine.valeur += ` (bijlage ${num})`;
          this.piecesVues.add(cle);
          continue;
        }
        this._piece(ph, `Annexe / bijlage ${num} : ` + ph.texte.slice(0, 150), cle);
        this.piecesVues.add(`p:bijlage ${num.toLowerCase()}`);
      }
    }
  }

  dSelection(ph) {
    if (!["selection", "exclusion"].includes(this.section) || ph.texte.length < 25) return;
    const k = this.r.selectionExigence.premier(ph.n);
    if (!k || ph.texte.trimEnd().endsWith(":")) return;
    if (!RE_PUCE.test(ph.texte) && !RE_SELECTION_FORTE.test(ph.n)) return; // phrase d'explication, pas une exigence
    if (this.section === "exclusion") {
      const m = RE_ATTEST_EXCLUSION.exec(ph.n);
      if (m) this.ajouter(ph, "Éliminatoire & documents", "Motif d'exclusion / attestation", ph.texte.slice(0, 200), TROUVE, "ÉLEVÉ", "",
        ph.texte.slice(m.index, m.index + m[0].length), "exclusion", m[0]);
      return;
    }
    this.ajouter(ph, "Éliminatoire & documents", "Critère de sélection (à prouver)", ph.texte.slice(0, 230), TROUVE, "ÉLEVÉ", "", k, "selection", norm(ph.texte).slice(0, 60));
  }

  tableauxChecklist() {
    const t = [];
    const pieces = this.res.filter(r => r.cle === "piece").sort((a, b) => a.ordre - b.ordre);
    if (pieces.length) t.push({ titre: "Checklist des pièces à remettre", type: "checklist", colonnes: ["Pièce", "Exigence", "Source"],
      lignes: pieces.map(r => [r.valeur, r._exigence || "demandée", source(r)]), source: "" });
    const sel = this.res.filter(r => r.cle === "selection");
    if (sel.length) t.push({ titre: "Critères de sélection à prouver", type: "selection", colonnes: ["Exigence", "Source"],
      lignes: sel.map(r => [r.valeur, source(r)]), source: "" });
    return t;
  }

  /* ---------------------------------------------------------- tableaux (tableur) : inventaire, bordereau de prix */
  tableauxDocuments(documents) {
    for (const d of documents) {
      if (d.doublonDe) continue;
      for (const p of d.pages) if (p.tableau && p.tableau.length) this._tableau(p, p.tableau);
    }
  }

  _tableau(page, rows) {
    const r = this.r, chiffre = c => /^[\d.,\s%€-]+$/.test(c);
    const entete = n => r.tabPrix.cherche(n) || r.tabInventaire.trouve(n).length >= 2;
    let i = 0;
    while (i < rows.length) {
      const [num, cells] = rows[i];
      const pleines = cells.filter(c => c), nEnt = norm(pleines.join(" "));
      if (pleines.length >= 3 && pleines.filter(c => !chiffre(c)).length >= 0.6 * pleines.length && entete(nEnt)) {
        const genre = r.tabPrix.cherche(nEnt) ? "bordereau" : "inventaire";
        const ent = [...cells];
        let lignes = [], groupe = "", j = i + 1;
        while (j < rows.length) {
          const c2 = rows[j][1], p2 = c2.filter(c => c), n2 = norm(p2.join(" "));
          if (p2.length >= 3 && entete(n2) && !p2.slice(0, 1).some(c => /^\d+$/.test(c))) break; // nouvel en-tête
          if (p2.length === 1 && p2[0].length < 60 && !/tota/.test(n2)) groupe = p2[0]; // « Perceel 1 »
          else if (p2.length >= 2 && !p2.some(c => /\d/.test(c)) && RE_SOUS_ENTETE.test(n2)) { /* sous-en-tête « Aantal uren | Tarief per uur » */ }
          else if (p2.length >= 2 && !/(?<![\p{L}\p{N}_])(?:totaal|total|sous-total|subtotaal)(?![\p{L}\p{N}_])/u.test(n2)) lignes.push([groupe, ...c2]);
          j++;
        }
        if (lignes.length) {
          const larg = Math.max(...lignes.map(l => l.length));
          let cols = ["Groupe", ...ent, ...Array(larg).fill("")].slice(0, larg);
          lignes = lignes.map(l => [...l, ...Array(larg - l.length).fill("")]);
          const utiles = [];
          for (let k = 0; k < larg; k++) if (lignes.some(l => l[k]) || (k > 0 && cols[k])) utiles.push(k);
          cols = utiles.map(k => cols[k] || (k === 1 ? "N°" : `Col. ${k}`));
          lignes = lignes.map(l => utiles.map(k => l[k]));
          const src = `${page.fichier}, ${page.label} (L${num})`;
          const titre = genre === "bordereau" ? "Bordereau / inventaire des prix" : "Inventaire des installations";
          this.tableaux.push({ titre: `${titre} — ${page.fichier}`, type: genre, colonnes: cols, lignes, source: src });
          this._resumeTableau(page, genre, cols, lignes, src);
        }
        i = j;
        continue;
      }
      i++;
    }
  }

  _resumeTableau(page, genre, cols, lignes, src) {
    const cat = genre === "inventaire" ? "Technique & travaux" : "Clauses financières";
    const nouveau = (element, valeur, niveau, remarque, cle, donnee) => ({ categorie: cat, element, valeur, statut: TROUVE, niveau, remarque, cle, donnee,
      extrait: `Tableau lu dans ${src}`, fichier: page.fichier, page: page.numero, localisation: page.label, surligner: "", note: "", estPdf: !!page.estPdf, ordre: -1 });
    const groupes = [...new Set(lignes.filter(l => cols.length && cols[0] === "Groupe" && l[0]).map(l => l[0]))].sort();
    if (genre === "inventaire") {
      this.res.push(nouveau("Nombre d'ascenseurs / installations", `${lignes.length} (inventaire ${page.fichier})`, "ÉLEVÉ",
        "Compté ligne par ligne dans le tableau d'inventaire.", "nb_ascenseurs", String(lignes.length)));
      const nc = cols.map(c => norm(c));
      const km = nc.findIndex(c => /merk|marque|fabrikant|fabricant/.test(c));
      if (km >= 0) {
        const cpt = new Map();
        for (const l of lignes) { const m = (l[km].trim().toUpperCase() || "?").split(/[\s(\-]/)[0] || "?"; cpt.set(m, (cpt.get(m) || 0) + 1); }
        const v = [...cpt.entries()].sort((a, b) => b[1] - a[1]).map(([k, n]) => `${k} ${n}`).join(", ");
        this.res.push(nouveau("Marques des installations", v, "ÉLEVÉ", "Marques concurrentes / systèmes fermés : vérifier l'accès aux pièces et logiciels.", "marques", v));
      }
      const ka = nc.findIndex(c => /bouwjaar|annee|jaar|year|mise en service/.test(c));
      if (ka >= 0) {
        const ans = lignes.map(l => /(?:19|20)\d\d/.exec(l[ka])).filter(Boolean).map(m => parseInt(m[0], 10)).sort((a, b) => a - b);
        if (ans.length) this.res.push(nouveau("Années de construction", `${ans[0]} à ${ans[ans.length - 1]} (médiane ${ans[Math.floor(ans.length / 2)]})`, "MOYEN", "", "annees", ""));
      }
    } else {
      this.res.push(nouveau("Bordereau de prix — postes à chiffrer", `${lignes.length} poste(s) à chiffrer` + (groupes.length ? ` — groupes : ${groupes.join(", ")}` : ""), "ÉLEVÉ",
        "Tous les postes doivent être chiffrés (souvent sous peine d'irrégularité).", "bordereau", String(lignes.length)));
    }
  }

  enTete(phrases) { // organisme et titre du marché lus dans l'en-tête de la 1re page
    const vus = new Set();
    for (const ph of phrases) {
      const f = ph.page.fichier;
      if (ph.page.numero !== 1 || vus.has(f)) continue;
      vus.add(f);
      const premieres = phrases.filter(x => x.page.fichier === f && x.page.numero === 1).slice(0, 12);
      const org = premieres.find(x => x.texte.length <= 120 && RE_ORGANISME.test(x.n));
      if (org) { const v = org.texte.split(/\s+[-–]\s+|\s{3,}|\s+:\s+/)[0].trim();
        this.ajouter(org, "Administratif & dates", "Pouvoir adjudicateur / maître d'ouvrage", v, A_CONFIRMER, "INFO", "Lu dans l'en-tête du document.", v.slice(0, 60), "id_pa", norm(v).slice(0, 60)); }
      const titre = premieres.find(x => x.texte.length >= 15 && x.texte.length <= 200 && RE_OBJET_METIER.test(x.n)
        && !new RegExp(RE_DATE_NUM.source).test(x.n) && !new RegExp(RE_DATE_TXT.source).test(x.n) && !x.texte.includes("@")
        && !x.texte.trimEnd().endsWith(":") && !RE_ORGANISME.test(x.n) && !RE_LIGNE_LIBELLE.test(x.texte));
      if (titre) { const v = titre.texte.trim();
        this.ajouter(titre, "Administratif & dates", "Objet du marché", v, A_CONFIRMER, "INFO", "Titre lu en tête du document.", v.slice(0, 60), "id_objet", norm(v).slice(0, 60)); }
    }
  }

  syntheseVisite() {
    const mentions = this.res.filter(x => x.cle === "visite_mention"), classes = new Set(mentions.map(x => x.donnee));
    const dates = this.res.filter(x => x.cle === "date_visite");
    let src = mentions[0] || null, v, st, niv, rem = "";
    if (classes.has("OBLIGATOIRE") && classes.has("FACULTATIVE")) [v, st, niv, rem] = ["CONTRADICTION : obligatoire ET facultative selon les passages", A_CONFIRMER, "CRITIQUE", "Demander une clarification officielle."];
    else if (classes.has("OBLIGATOIRE")) { src = mentions.find(x => x.donnee === "OBLIGATOIRE"); [v, st, niv] = ["OBLIGATOIRE", TROUVE, "CRITIQUE"]; }
    else if (classes.has("FACULTATIVE")) [v, st, niv] = ["FACULTATIVE", TROUVE, "MOYEN"];
    else if (classes.has("RECOMMANDÉE")) [v, st, niv] = ["RECOMMANDÉE (non obligatoire)", TROUVE, "MOYEN"];
    else if (mentions.length) [v, st, niv] = ["MENTIONNÉE – obligatoire ou non : NON PRÉCISÉ", A_CONFIRMER, "ÉLEVÉ"];
    else [v, st, niv] = ["NON MENTIONNÉE dans les documents", NON_TROUVE, "MOYEN"];
    if (dates.length) rem = (rem + " Dates : " + [...new Set(dates.map(d => d.valeur))].sort().join(", ")).trim();
    const r = { categorie: "Visite", element: "STATUT DE LA VISITE", valeur: v, statut: st, niveau: niv, remarque: rem, cle: "visite_statut", donnee: v,
      extrait: "", fichier: "", page: 0, localisation: "", surligner: "", note: "", estPdf: false, ordre: -1 };
    if (src) Object.assign(r, { extrait: src.extrait, fichier: src.fichier, page: src.page, localisation: src.localisation, estPdf: src.estPdf, surligner: src.surligner });
    this.res.unshift(r);
  }

  dContacts(ph) {
    const emails = (ph.texte.match(RE_EMAIL) || []).map(e => e.replace(/\.$/, ""));
    const tels = [];
    for (const m of ph.texte.matchAll(RE_TEL)) {
      const s = m[0].trim(); let ch = s.replace(/\D/g, "");
      if (ch.startsWith("0032")) ch = "0" + ch.slice(4); else if (ch.startsWith("32") && s.startsWith("+")) ch = "0" + ch.slice(2);
      if (!(ch.startsWith("0") && (ch.length === 9 || ch.length === 10))) continue;
      if (/^0\d{3}\.\d{3}\.\d{3}$/.test(s)) continue;
      const avant = norm(ph.texte.slice(Math.max(0, m.index - 30), m.index));
      if (/tva|bce|btw|kbo|entreprise|onderneming|iban|compte|rekening|n°\s*$/.test(avant)) continue;
      tels.push(s);
    }
    if (!emails.length && !tels.length) return;
    let noms = trouverNoms(ph.texte);
    const ligne = RE_LIGNE_CONTACT.test(ph.texte);
    if (!noms.length && ligne) for (const p of ph.prec.slice(0, 3)) { if (p.length > 160) break; noms = trouverNoms(p); if (noms.length) break; }
    let roles = Object.entries(this.r.roles).filter(([, mc]) => mc.cherche(ph.n)).map(([k]) => k);
    if (!roles.length) for (const p of ph.prec.slice(0, 5)) { const np = norm(p); roles = Object.entries(this.r.roles).filter(([, mc]) => mc.cherche(np)).map(([k]) => k); if (roles.length) break; }
    const role = roles.length ? roles.slice(0, 2).join(" / ") : "Contact (rôle non précisé)";
    const valeur = [noms.join(", ") || "nom NON PRÉCISÉ", tels.join(", "), emails.join(", ")].filter(Boolean).join(" — ");
    const r = this.ajouter(ph, "Contacts", role, valeur, roles.length ? TROUVE : A_CONFIRMER, /Visite|Questions/.test(role) ? "ÉLEVÉ" : "MOYEN", "",
      (emails.length ? emails : tels)[0], "contact", [...emails, ...tels].sort().join("|"));
    r._contact = [noms, tels, emails, roles]; r._ligne = ligne;
  }

  fusionnerContacts() {
    const contacts = this.res.filter(r => r.cle === "contact").sort((a, b) => a.ordre - b.ordre), retirer = new Set();
    let prec = null;
    for (const r of contacts) {
      if (prec && r.ordre - prec.ordre > 0 && r.ordre - prec.ordre <= 2 && r.fichier === prec.fichier && r._ligne) {
        const [n1, t1, e1, ro1] = prec._contact, [n2, t2, e2, ro2] = r._contact;
        if (!n2.length || !n1.length || n2.join() === n1.join()) {
          const noms = [...new Set([...n1, ...n2])], tels = [...new Set([...t1, ...t2])], emails = [...new Set([...e1, ...e2])], roles = [...new Set([...ro1, ...ro2])];
          prec._contact = [noms, tels, emails, roles];
          prec.valeur = [noms.join(", ") || "nom NON PRÉCISÉ", tels.join(", "), emails.join(", ")].filter(Boolean).join(" — ");
          if (roles.length) { prec.element = roles.slice(0, 2).join(" / "); prec.statut = TROUVE; }
          prec.donnee = [...emails, ...tels].sort().join("|"); prec.ordre = r.ordre; retirer.add(r);
          continue;
        }
      }
      prec = r;
    }
    this.res = this.res.filter(r => !retirer.has(r));
  }

  dEliminatoire(ph) {
    const mc = this.r.eliminatoire.premier(ph.n);
    if (mc) this.ajouter(ph, "Éliminatoire & documents", "Clause éliminatoire", `« ${mc} »`, TROUVE, "CRITIQUE", "", mc, "eliminatoire");
    if (this.r.joindre.cherche(ph.n)) this.ajouter(ph, "Éliminatoire & documents", "Document / pièce à joindre", ph.texte.slice(0, 180), TROUVE, mc ? "ÉLEVÉ" : "MOYEN", "", "", "joindre");
  }

  dDepot(ph) {
    if (ph.n.includes("factu") || !/offre|soumission|indiening|offerte|depot|deposer|introdu/.test(ph.n + " " + norm(ph.avant))) return; // « factures par e-mail » ≠ dépôt
    const interdit = this.r.depotInterdit.cherche(ph.n);
    const propre = /offre|soumission|indiening|offerte|depot|deposer|introdu/.test(ph.n);
    for (const [type, mc] of Object.entries(this.r.depot)) {
      const k = mc.premier(ph.n); if (!k) continue;
      if (type.startsWith("Dépôt papier") && /onderteken|sign|handtekening/.test(ph.n)) continue; // signature « op papier »
      if (!propre && !RE_VERBE_DEPOT.test(ph.n)) continue; // offre citée avant, rien n'est déposé ici
      if (interdit && type !== "Signature électronique") this.ajouter(ph, "Administratif & dates", "Mode de dépôt INTERDIT", type, TROUVE, "ÉLEVÉ", "Formulation négative : ce mode de dépôt n'est pas accepté.", k, "depot_interdit", type);
      else this.ajouter(ph, "Administratif & dates", "Mode de dépôt de l'offre", type, TROUVE, "ÉLEVÉ", "", k, "depot", type);
    }
  }

  dPenalites(ph) {
    const r = this.r;
    let mc = r.pen.premier(ph.n);
    if (!mc) { mc = r.penSanctions.premier(ph.n); if (!mc || !r.penSanctionsApp.cherche(ph.n) || /^\s*\d+\.\s*(?:loi|arrete|reglement)/.test(ph.n)) return; }
    if (r.penExclure.cherche(ph.n)) return; // sanction pénale / concurrence : pas une pénalité du contrat
    if (r.penNeg.cherche(ph.n)) { this.ajouter(ph, "Pénalités", "Mention « pas de pénalité »", "Formulation négative", A_CONFIRMER, "FAIBLE", "", mc, "penalite_neg"); return; }
    let montants = (ph.texte.match(RE_MONTANT) || []).map(x => x.trim());
    if (!montants.length && ph.texte.length < 50) return;
    const rem = [], nApres = norm(ph.apres);
    if (!montants.length && ph.apres && !r.pen.cherche(nApres) && !Object.values(r.financier).some(x => x.cherche(nApres))) {
      const suite = (ph.apres.match(RE_MONTANT) || []).map(x => x.trim());
      if (suite.length) { montants = suite; rem.push("Montant lu dans la phrase suivante."); }
    }
    const unite = RE_UNITE_PEN.exec(ph.n);
    const plafond = r.penPlafond.cherche(ph.n) || r.penPlafond.cherche(nApres);
    const motifs = Object.entries(r.penMotifs).filter(([, x]) => x.cherche(ph.n)).map(([k]) => k);
    const motif = motifs[0] || "Motif à lire dans l'extrait";
    let renvoi = "";
    if (!montants.length) {
      const a = RE_ARTICLES.exec(ph.n);
      if (a) { RE_NORME.lastIndex = 0; const loi = RE_NORME.exec(ph.texte);
        renvoi = "RENVOI : " + ph.texte.slice(a.index, a.index + a[0].length) + (loi ? " de l'" + loi[0] : "");
        rem.push("Montant non écrit dans le cahier des charges : régime des articles cités (à vérifier dans le texte légal)."); }
    }
    const morceaux = [montants.length ? montants.join(" ; ") : (renvoi || "MONTANT NON PRÉCISÉ")];
    if (unite) morceaux.push(ph.texte.slice(unite.index, unite.index + unite[0].length).trim());
    morceaux.push("plafond : " + (plafond ? "OUI (voir extrait)" : "NON TROUVÉ"));
    let niveau;
    if (r.penGrave.cherche(ph.n)) { niveau = "CRITIQUE"; rem.push("Peut mener à résiliation / mesures d'office."); }
    else if (montants.length && !plafond) niveau = "ÉLEVÉ";
    else if (!montants.length) { niveau = "ÉLEVÉ"; if (!renvoi) rem.push("Pénalité citée sans montant dans la phrase : chercher l'article de référence (ex. CGE)."); }
    else niveau = "MOYEN";
    if (motifs.length > 1) rem.push("Autres motifs possibles : " + motifs.slice(1).join(", "));
    this.ajouter(ph, "Pénalités", motif, morceaux.join(" | "), montants.length ? TROUVE : A_CONFIRMER, niveau, rem.join(" "),
      montants.length && ph.texte.includes(montants[0]) ? montants[0] : mc, "penalite", plafond ? "plafond" : "sans_plafond");
  }

  dMaintenance(ph) {
    const r = this.r, n = ph.n;
    const ctx = r.mntCtx.cherche(n) || r.mntCtx.cherche(norm(ph.avant.slice(-120)));
    if (ctx && !r.visite.cherche(n)) {
      const vus = new Set();
      for (const m of n.matchAll(RE_FREQ_NUM)) { const nb = valeurNombre(m[1]); if (nb) { const an = nb * FACTEUR[m[2]]; vus.add(an); this._freq(ph, an, ph.texte.slice(m.index, m.index + m[0].length), TROUVE); } }
      for (const m of n.matchAll(RE_FREQ_X)) { const an = +m[1] * (FACTEUR[m[2]] || 1);
        if (an && !vus.has(an)) { vus.add(an); this._freq(ph, an, ph.texte.slice(m.index, m.index + m[0].length), TROUVE); } }
      for (const m of n.matchAll(RE_FREQ_TOUS)) { const nb = valeurNombre(m[1]); if (!nb) continue;
        const an = ["mois", "maanden"].includes(m[2]) ? 12 / nb : ["semaines", "weken"].includes(m[2]) ? 52 / nb : 1 / nb;
        if (!vus.has(an)) { vus.add(an); this._freq(ph, an, ph.texte.slice(m.index, m.index + m[0].length), TROUVE); } }
      for (const [motif, an] of FREQ_ADJ) for (const m of n.matchAll(new RegExp("(?<![a-z])(?:" + motif + ")(?![a-z])", "g"))) {
        const s = m.index, e = s + m[0].length;
        if (vus.has(an) || AVANT_FREQ_EXCLU.test(n.slice(Math.max(0, s - 40), s))) continue;
        if (an === 1 && /(?:frequence|nombre|nbre|aantal|frequentie)\s*(?:[\w']+\s*){0,3}$/.test(n.slice(Math.max(0, s - 45), s))) continue;
        if (!CTX_FREQ.test(n.slice(Math.max(0, s - 45), e + 45))) continue;
        const proche = CTX_FREQ.test(n.slice(Math.max(0, s - 25), e + 25));
        vus.add(an); this._freq(ph, an, ph.texte.slice(s, e), proche ? TROUVE : A_CONFIRMER);
      }
    }
    if (!ctx) return;
    for (const [type, mc] of Object.entries(r.mntTypes)) { const k = mc.premier(n); if (k) this.ajouter(ph, "Maintenance", "Type de contrat", type, TROUVE, "ÉLEVÉ", "", k, "mnt_type", type); }
    let k = r.mntPerm.premier(n);
    if (k) this.ajouter(ph, "Maintenance", "Permanence / horaires (24h/24, WE, fériés)", `« ${k} »`, TROUVE, "ÉLEVÉ", "", k, "mnt_permanence");
    const inc = r.mntInclus.premier(n), exc = r.mntExclus.premier(n);
    if (inc || exc) {
      const comps = Object.entries(r.composants).filter(([, mc]) => mc.cherche(n)).map(([c]) => c);
      const quoi = comps.length ? comps.join(", ") : "voir extrait";
      if (exc) this.ajouter(ph, "Maintenance", "EXCLU / en supplément", quoi, TROUVE, "MOYEN", "", exc, "mnt_exclu");
      else if (RE_NEG.test(n)) this.ajouter(ph, "Maintenance", "EXCLU ? (négation)", quoi, A_CONFIRMER, "MOYEN", "", inc, "mnt_exclu");
      else this.ajouter(ph, "Maintenance", "INCLUS dans le prix", quoi, TROUVE, "ÉLEVÉ", "", inc, "mnt_inclus");
    }
    if ((k = r.mntReprise.premier(n))) this.ajouter(ph, "Maintenance", "Reprise de l'installation existante", `« ${k} »`, TROUVE, "ÉLEVÉ",
      "Risque : défauts antérieurs à charge du prestataire ? Prévoir réserves / état des lieux.", k, "mnt_reprise");
    if ((k = r.mntRapports.premier(n))) this.ajouter(ph, "Maintenance", "Rapports / carnet / reporting", `« ${k} »`, TROUVE, "FAIBLE", "", k, "mnt_rapports");
    if ((k = r.mntControles.premier(n))) this.ajouter(ph, "Maintenance", "Contrôles réglementaires / organisme agréé", `« ${k} »`, TROUVE, "MOYEN", "", k, "mnt_controles");
  }

  _freq(ph, parAn, orig, statut) {
    let rem = "";
    if (/organisme|\bsect\b|keuring|controle periodique|inspection/.test(ph.n)) { rem = "Peut concerner le contrôle par l'organisme agréé et non l'entretien : vérifier."; statut = A_CONFIRMER; }
    const pos = ph.n.indexOf(norm(orig));
    if (pos >= 0 && /(?:minimum|au moins|min\.|minimaal|minstens)\s*:?\s*$/.test(ph.n.slice(Math.max(0, pos - 15), pos))) {
      orig = "minimum " + orig; rem = (rem + " MINIMUM exigé : si c'est aussi un critère d'attribution, proposer davantage peut rapporter des points.").trim();
    }
    this.ajouter(ph, "Maintenance", "Fréquence des visites d'entretien", `${fmtNb(parAn)} visite(s)/an  (« ${orig} »)`, statut, "ÉLEVÉ", rem, orig, "mnt_frequence", fmtNb(parAn));
  }

  dFinancier(ph) {
    for (const [type, mc] of Object.entries(this.r.financier)) {
      const k = mc.premier(ph.n); if (!k) continue;
      if (RE_TITRE_SECTION.test(ph.texte) && ph.texte.length < 40) continue;
      let vals = (ph.texte.match(RE_MONTANT) || []).map(x => x.trim());
      if (!vals.length && ph.texte.trimEnd().endsWith(":") && ph.apres) vals = (ph.apres.match(RE_MONTANT) || []).map(x => x.trim()); // valeur à la ligne suivante
      if (!(vals.length && ["Cautionnement / garantie bancaire", "Retenue de garantie", "Assurances"].includes(type)))
        vals = vals.concat([...ph.n.matchAll(RE_DUREE)].map(m => ph.texte.slice(m.index, m.index + m[0].length)));
      if (type === "Révision des prix / indexation") vals = [...ph.texte.matchAll(RE_FORMULE)].map(x => x[0].trim()); // la formule, pas une durée
      if (/\baucune?\b|\bpas de\b|n'y a pas|\bneant\b|\bgeen\b|niet van toepassing/.test(ph.n)) {
        this.ajouter(ph, "Clauses financières", type, "NÉANT / NON EXIGÉ (formulation négative)", TROUVE, "FAIBLE", "", k, "fin", type); continue; }
      this.ajouter(ph, "Clauses financières", type, vals.length ? vals.join(" ; ") : "voir extrait", vals.length ? TROUVE : A_CONFIRMER, "MOYEN", "", k, "fin", type);
    }
  }

  dIdentification(ph) {
    const cat = "Administratif & dates";
    for (const m of ph.n.matchAll(RE_REF_LBL)) { RE_REF_VAL.lastIndex = m.index + m[0].length; const v = RE_REF_VAL.exec(ph.texte);
      if (!v) continue;
      const val = v[1].replace(/[._-]+$/, "");
      if (/\d/.test(val)) this.ajouter(ph, cat, "Référence du marché / dossier", val, TROUVE, "INFO", "", val, "id_ref", val.toUpperCase().replace(/\s+/g, "").replace(/_PUB\d*$/, "")); }
    for (const [lbl, el, cle, max] of [[RE_OBJET_LBL, "Objet du marché", "id_objet", 220], [RE_PA_LBL, "Pouvoir adjudicateur / maître d'ouvrage", "id_pa", 150], [RE_SYNDIC_LBL, "Syndic / gestionnaire", "id_syndic", 120]]) {
      lbl.lastIndex = 0; const m = lbl.exec(ph.n);
      if (m) {
        const re = new RegExp(`(.{${cle === "id_objet" ? 10 : 3},${max}}?)(?:\\.\\s|$|\\s\\|)`, "y"); re.lastIndex = m.index + m[0].length;
        const v = re.exec(ph.texte);
        if (v) { const val = v[1].replace(/^[\s:\-–]+|[\s:\-–]+$/g, ""); this.ajouter(ph, cat, el, val, TROUVE, "INFO", "", val.slice(0, 60), cle, norm(val).slice(0, 60)); continue; }
      }
      if (ph.apres && ph.apres.length < 160 && (LABELS_SEULS[cle].test(ph.n)
        || (LABELS_TITRES[cle].test(ph.n) && /^[A-ZÀ-Ý«]/.test(ph.apres) && !ph.apres.trimEnd().endsWith(":")
          && !aPaEst(ph.apres) && !RE_OBJET_PHRASE_LBL.test(norm(ph.apres))))) // libellé seul, valeur sur la ligne suivante
        this.ajouter(ph, cat, el, ph.apres.replace(/^[\s:\-–]+|[\s:\-–]+$/g, ""), TROUVE, "INFO", "", ph.texte.slice(0, 40), cle, norm(ph.apres).slice(0, 60));
    }
    let m;
    RE_PA_EST_LBL.lastIndex = 0;
    for (const l of ph.n.matchAll(RE_PA_EST_LBL)) { RE_PA_EST_VAL.lastIndex = l.index + l[0].length; const v = RE_PA_EST_VAL.exec(ph.texte);
      if (v) { const val = v[1].trim(); this.ajouter(ph, cat, "Pouvoir adjudicateur / maître d'ouvrage", val, TROUVE, "INFO", "", val.slice(0, 60), "id_pa", norm(val).slice(0, 60)); break; } }
    if ((m = RE_OBJET_PHRASE_LBL.exec(ph.n))) { RE_OBJET_PHRASE_VAL.lastIndex = m.index + m[0].length; const v = RE_OBJET_PHRASE_VAL.exec(ph.texte);
      if (v) { const val = v[1].trim(); this.ajouter(ph, cat, "Objet du marché", val, A_CONFIRMER, "INFO", "Lu dans une phrase de description du marché.", val.slice(0, 60), "id_objet", norm(val).slice(0, 60)); } }
    if (RE_NB_LIBELLE.test(ph.n) && /^\s*\d{1,3}\s*\.?\s*$/.test(ph.apres || "")) { const nb = ph.apres.replace(/^[ .]+|[ .]+$/g, "");
      this.ajouter(ph, "Technique & travaux", "Nombre d'ascenseurs / installations", nb, TROUVE, "MOYEN", "", ph.texte.slice(0, 40), "nb_ascenseurs", nb); }
    for (const l of ph.n.matchAll(RE_PA_FACTURE_LBL)) { RE_PA_VAL.lastIndex = l.index + l[0].length; const v = RE_PA_VAL.exec(ph.texte);
      if (v) { const val = v[1].trim(); this.ajouter(ph, cat, "Pouvoir adjudicateur / maître d'ouvrage", val, A_CONFIRMER, "INFO", "Déduit du destinataire des factures.", val.slice(0, 60), "id_pa", norm(val).slice(0, 60)); break; } }
    if ((m = RE_LIEU_LBL.exec(ph.n))) {
      const reste = ph.texte.slice(m.index + m[0].length), mv = /^(.{3,200}?)\.?$/.exec(reste);
      if (mv) { let val = mv[1].replace(/^[\s:\-–]+|[\s:\-–]+$/g, "");
        const adr = new RegExp(RE_ADRESSE.source);
        if (ph.apres && adr.test(norm(ph.apres)) && ph.apres.length < 120 && !adr.test(norm(val))) val += ", " + ph.apres.trim().replace(/\.$/, "");
        this.ajouter(ph, cat, "Lieu d'exécution", val, TROUVE, "MOYEN", "", mv[1].slice(0, 60), "id_lieu", norm(val).slice(0, 60)); }
    }
    if ((m = RE_MONTANT_EST.exec(ph.texte)) && !RE_SEUIL.test(ph.n.slice(m.index, m.index + m[0].length - m[1].length))) { // seuil légal ignoré
      const val = m[1].replace(/\s+/g, " ").trim(), maxi = RE_MAX_LBL.test(ph.n.slice(m.index));
      this.ajouter(ph, cat, maxi ? "Montant maximal (accord-cadre)" : "Montant estimé / seuil", val, TROUVE, "MOYEN", "", m[1].trim().slice(0, 40), maxi ? "montant_max" : "montant_estime", val.replace(/\D/g, "")); }
    const k = this.r.procedures.premier(ph.n);
    if (k) this.ajouter(ph, cat, "Procédure / type de marché", k, TROUVE, "INFO", "", k, "id_procedure", k);
    if ((m = RE_LOT.exec(ph.texte)) && ph.texte.length < 200)
      this.ajouter(ph, cat, `Lot ${parseInt(m[1], 10)}`, m[2].replace(/^[ .;]+|[ .;]+$/g, ""), TROUVE, "ÉLEVÉ", "", m[0].slice(0, 60), "lot", String(parseInt(m[1], 10)));
    if ((m = RE_NB_LOTS.exec(ph.texte)))
      this.ajouter(ph, cat, "Nombre de lots", m[1], TROUVE, "ÉLEVÉ", "Offre possible par lot : vérifier les lots qui vous concernent.", m[0], "nb_lots", m[1]);
    const kc = this.r.criteres.premier(ph.n);
    if (kc) { // critères présentés en tableau : « Prijs | 100 », « Prix 60 % », « Qualité (40 points) »
      const fen = [ph.n.slice(ph.n.indexOf(kc))];
      for (const t of ph.suiv) { if (t.length > 120) break; fen.push(norm(t)); }
      for (const c of fen.join(" ").matchAll(RE_CRIT_PAIRE)) {
        const nb = parseInt(c[2], 10); if (!(nb > 0 && nb <= 100)) continue;
        const u = c[3] || "", unite = u === "%" ? " %" : u ? " points" : " (pondération)", lib = c[1];
        this.ajouter(ph, cat, "Critère d'attribution / pondération", `${lib[0].toUpperCase()}${lib.slice(1)} — ${nb}${unite}`, TROUVE, "MOYEN", "", kc, "id_critere", `${lib}|${nb}`);
      }
    }
    if (this.r.criteres.cherche(ph.n) && /%|\bpoints\b|punten/.test(ph.n) && !/^\s*(?:score|regle de trois|ponderation\s*\|)/.test(ph.n) && !RE_POINTS.test(ph.texte))
      this.ajouter(ph, cat, "Critère d'attribution / pondération", ph.texte.slice(0, 200), TROUVE, "MOYEN", "", "", "id_critere");
    for (const m of ph.n.matchAll(RE_ADRESSE)) { const o = ph.texte.slice(m.index, m.index + m[0].length).trim();
      this.ajouter(ph, cat, "Adresse", o, A_CONFIRMER, "INFO", "Adresse détectée : chantier, client ou autre ? (lire l'extrait)", o.slice(0, 50), "id_adresse", m[0].slice(0, 50)); }
    for (const m of ph.n.matchAll(RE_NB_ASC)) { const nb = valeurNombre(m[1]); if (!nb) continue;
      const fort = /comprend|compte|nombre|au total|porte sur|concerne|equipe|omvat|aantal/.test(ph.n);
      this.ajouter(ph, "Technique & travaux", "Nombre d'ascenseurs / installations", fmtNb(nb), fort ? TROUVE : A_CONFIRMER, "MOYEN", "", ph.texte.slice(m.index, m.index + m[0].length), "nb_ascenseurs", fmtNb(nb)); }
  }

  dTechnique(ph) {
    const r = this.r;
    for (const m of ph.texte.matchAll(RE_NORME)) this.ajouter(ph, "Technique & travaux", "Norme / réglementation citée", m[0].trim(), TROUVE, "INFO",
      "Relevée telle qu'écrite, non interprétée.", m[0], "norme", norm(m[0]).replace(/ /g, ""));
    const actions = Object.entries(r.actions).filter(([, mc]) => mc.cherche(ph.n)).map(([a]) => a); if (!actions.length) return;
    const comps = Object.entries(r.composants).filter(([, mc]) => mc.cherche(ph.n)).map(([c]) => c); if (!comps.length) return;
    let nature, statut;
    if (r.option.cherche(ph.n)) [nature, statut] = ["OPTION / VARIANTE", TROUVE];
    else if (r.obligation.cherche(ph.n)) [nature, statut] = ["OBLIGATOIRE", TROUVE];
    else [nature, statut] = ["À CONFIRMER", A_CONFIRMER];
    const rem = [], marques = [...new Set((ph.texte.match(r.reMarques) || []))].sort();
    if (marques.length) rem.push("Marque(s) citée(s) : " + marques.join(", "));
    if (r.equivalent.cherche(ph.n)) rem.push("« ou équivalent » accepté.");
    if (RE_NEG.test(ph.n)) { rem.push("Négation / exception dans la phrase."); statut = A_CONFIRMER; }
    for (const c of comps) this.ajouter(ph, "Technique & travaux", c, `${actions.join(" + ")} — ${nature}`, statut, nature === "OBLIGATOIRE" ? "MOYEN" : "FAIBLE",
      rem.join(" "), r.composants[c].premier(ph.n), "travaux", c);
  }

  dDivers(ph) {
    const r = this.r, n = ph.n;
    let k;
    if (this.listeIncluse > 0) {
      if (RE_TITRE_SECTION.test(ph.texte) && ph.texte.length < 45 && !r.mntCaches.cherche(n)) this.listeIncluse = 0;
      else {
        this.listeIncluse--; const cache = r.mntCaches.premier(n);
        this.ajouter(ph, "Maintenance", "INCLUS dans le prix (liste de prestations)", ph.texte.slice(0, 160), TROUVE, cache ? "ÉLEVÉ" : "MOYEN",
          cache ? "Prestation souvent sous-estimée au chiffrage : à valoriser." : "", ph.texte.slice(0, 60), "mnt_liste", ph.texte.slice(0, 60));
      }
    }
    if (r.mntListe.cherche(n) && /:\s*$/.test(ph.texte)) this.listeIncluse = 25;
    else if (this.listeIncluse === 0 && r.mntCaches.cherche(n) && (r.mntCtx.cherche(n) || r.mntInclus.cherche(n) || n.includes("surcout") || n.includes("sans frais"))) {
      k = r.mntCaches.premier(n); this.ajouter(ph, "Maintenance", "Prestation à chiffrer (coût caché ?)", `« ${k} »`, TROUVE, "ÉLEVÉ", "", k, "mnt_cache", k);
    }
    if ((k = r.mntHoraires.premier(n))) this.ajouter(ph, "Maintenance", "Contrainte horaire / d'accès", ph.texte.slice(0, 170), TROUVE, "ÉLEVÉ",
      "Impact organisation et coût (interventions hors plages interdites).", k, "contrainte_horaire");
    if ((k = r.mntRupture.premier(n)) && !RE_TITRE_SECTION.test(ph.texte)) this.ajouter(ph, "Maintenance", "Indemnité de rupture / fin anticipée", ph.texte.slice(0, 170), TROUVE, "ÉLEVÉ", "", k, "rupture");
    if ((k = r.mntExcluApp.premier(n)) && /ascenseur|monte-charge|appareil|installation|lift|toestel/.test(n))
      this.ajouter(ph, "Technique & travaux", "Appareil EXCLU du marché", ph.texte.slice(0, 170), TROUVE, "ÉLEVÉ", "Vérifier qu'il n'est pas compté dans l'inventaire / le prix.", k, "appareil_exclu");
    if (/ascenseur|monte-charge|lift|appareil|elevateur/.test(n)) {
      const champs = [...n.matchAll(RE_APPAREIL)];
      const types = new Set(); champs.forEach(m => { for (let g = 1; g <= 6; g++) if (m[g]) types.add(g); });
      if (types.size >= 3) {
        const marque = [...new Set((ph.texte.match(r.reMarques) || []))].sort();
        const genre = /electrique|hydraulique|traction|gearless|sans local machine|elektrisch|hydraulisch/.exec(n);
        const morceaux = [...marque, ...(genre ? [genre[0]] : []), ...champs.map(m => ph.texte.slice(m.index, m.index + m[0].length))];
        this.ajouter(ph, "Technique & travaux", "Fiche appareil", morceaux.join(" · "), TROUVE, "INFO", "", ph.texte.slice(0, 40), "appareil", norm(ph.texte.slice(0, 60)));
      }
    }
    for (const c of ph.texte.matchAll(RE_CHAMP_VIDE)) {
      const e = c.index + c[0].length;
      if (ph.texte.slice(Math.max(0, c.index - 30), e + 30).includes("@") || ph.texte.slice(Math.max(0, c.index - 30), c.index).includes("www")) continue;
      this.ajouter(ph, "Administratif & dates", "Champ du document non rempli", c[0], A_CONFIRMER, "ÉLEVÉ", "Modèle mal complété : l'information correspondante manque (demander une clarification).", c[0], "champ_vide", c[0]);
    }
    if (/(?:pas|non)\s+(?:specifie|precise|defini|determine)e?\s+(?:la\s+)?duree|duree\s+(?:n'est\s+pas|non)\s+(?:specifiee|precisee|definie)/.test(n))
      this.ajouter(ph, "Maintenance", "Durée du contrat", "« durée non spécifiée » (formulation du document)", A_CONFIRMER, "ÉLEVÉ", "À comparer avec la durée indiquée ailleurs.", "", "duree_non_specifiee");
    if ((k = r.prixMode.premier(n))) this.ajouter(ph, "Administratif & dates", "Mode de fixation des prix", k, TROUVE, "MOYEN", "", k, "prix_mode", k);
    if ((k = r.variantesInterdites.premier(n))) this.ajouter(ph, "Administratif & dates", "Variantes / options", ph.texte.slice(0, 150), TROUVE, "MOYEN", "", k, "variantes");
    const m = RE_POINTS.exec(ph.texte);
    if (m) this.ajouter(ph, "Administratif & dates", "Critère d'attribution / pondération", `${m[1].replace(/^[\s:]+|[\s:]+$/g, "")} — ${m[2]} points`, TROUVE, "MOYEN", "", m[2], "id_critere", norm(m[1]).slice(0, 40));
  }

  inventaire(documents, phrases) {
    for (const d of documents) {
      const pna = pagesNonAnalysees(d);
      let val = `${d.type} — ${d.pages.length} page(s)/bloc(s) — ${d.statut}`, rem = "";
      if (d.doublonDe) val = `DOUBLON de « ${d.doublonDe} » (non réanalysé)`;
      if (pna.length) rem = "Pages NON ANALYSÉES : " + pna.slice(0, 40).map(p => p.label).join(", ") + (pna.length > 40 ? " …" : "");
      if (d.erreur) rem = (rem + " Erreur : " + d.erreur).trim();
      const ok = d.statut === "OK" && !d.doublonDe;
      this.res.push({ categorie: "Inventaire", element: d.nom, valeur: val, statut: ok ? TROUVE : A_CONFIRMER,
        niveau: ok ? "INFO" : (pna.length || d.statut.startsWith("NON") ? "ÉLEVÉ" : "FAIBLE"), remarque: rem, fichier: d.nom, page: 0,
        localisation: "document", cle: "inventaire", donnee: "", extrait: "", surligner: "", note: "", estPdf: false, ordre: -1 });
    }
    const noms = documents.map(d => norm(d.nom.replace(/\.[^.]+$/, "")));
    const cites = new Map(), titres = {};
    for (const ph of phrases) {
      for (const m of ph.texte.matchAll(RE_ANNEXE)) { if (RE_ANNEXE_LOI.test(norm(ph.texte.slice(m.index + m[0].length, m.index + m[0].length + 50)))) continue; const mot = norm(m[1]).startsWith("annex") ? "annexe" : "bijlage", id = `${mot} ${m[2].toUpperCase()}`; if (!cites.has(id)) cites.set(id, ph); }
      const t = /^(?:annexe|bijlage)\s+(\w{1,4})\s*:\s*(.{3,80}?)\s+\d{1,3}$/.exec(ph.n); if (t) titres[t[1].toUpperCase()] = t[2].trim();
    }
    const debuts = phrases.map(ph => ph.n.trim().slice(0, 60));
    for (const [id, ph] of [...cites.entries()].sort()) {
      const [mot, num] = id.split(" ");
      const re = new RegExp(mot + "[\\s_\\-.]*(?:n°|nr)?[\\s_\\-.]*" + esc(num.toLowerCase()) + "(?![a-z0-9])");
      const present = noms.some(x => re.test(x)), titre = titres[num], Mot = mot[0].toUpperCase() + mot.slice(1);
      if (!present && titre && debuts.some(d => d.startsWith(titre.slice(0, 40)))) {
        this.ajouter(ph, "Inventaire", `Document cité : ${Mot} ${num}`, `incluse dans le document (« ${titre} »)`, TROUVE, "INFO", "", `${mot} ${num}`, "annexe_presente", `${mot} ${num}`); continue; }
      this.ajouter(ph, "Inventaire", `Document cité : ${Mot} ${num}`, present ? "fichier correspondant trouvé" : "AUCUN FICHIER À CE NOM – absent du dossier ?",
        present ? TROUVE : A_CONFIRMER, present ? "INFO" : "MOYEN", present ? "" : "Vérifier si l'annexe est incluse dans un autre fichier, sinon la demander.",
        `${mot} ${num}`, present ? "annexe_presente" : "annexe_absente", `${mot} ${num}`);
    }
  }

  dedoublonner() {
    const uniques = new Map(), ordre = [];
    for (const r of this.res) {
      let k;
      if (r.categorie === "Inventaire" && r.cle === "inventaire") k = "inv|" + r.fichier;
      else if (DEDOUBLON_PAR_DONNEE.has(r.cle) && r.donnee) k = ["d", r.categorie, r.cle, r.donnee].join("|"); // même norme / adresse citée plusieurs fois
      else if (r.cle === "fin" && r.valeur === "voir extrait") k = ["f", r.categorie, r.element, r.valeur].join("|");
      else { const coeur = norm((r.extrait.split("»» ")[1] || r.extrait).split(" ««")[0]).slice(0, 160); k = [r.categorie, r.element, r.valeur, coeur].join("|"); }
      if (uniques.has(k)) {
        const u = uniques.get(k), ref = r.fichier !== u.fichier ? `${r.fichier} ${r.localisation}` : r.localisation;
        if (r.statut === TROUVE && u.statut !== TROUVE) { // ex. nombre d'ascenseurs compté dans l'inventaire
          u.statut = TROUVE; u.valeur = r.valeur; u.remarque = (r.remarque + " " + u.remarque).trim();
        }
        if (!u.remarque.includes(ref)) u.remarque = (u.remarque + (u.remarque.includes("Répété") ? ", " : " | Répété : ") + ref).replace(/^[ |]+|[ |]+$/g, "");
        continue;
      }
      uniques.set(k, r); ordre.push(r);
    }
    this.res = ordre;
  }

  contradictions() {
    const ajoutC = (rs, element, niveau, remarque, donnee) => this.res.push({ categorie: "Contradictions", element,
      valeur: rs.map(x => `${x.valeur} (${x.fichier}, ${x.localisation})`).join("  ≠  "), statut: A_CONFIRMER, niveau,
      extrait: rs.map(x => `[${x.fichier}, ${x.localisation}] ${x.extrait}`).join("\n\n"), fichier: rs[0].fichier, page: rs[0].page,
      localisation: rs[0].localisation, estPdf: rs[0].estPdf, surligner: rs[0].surligner,
      remarque: remarque || "Ne pas trancher seul : demander une clarification officielle.", cle: "contradiction", donnee, note: "", ordre: -1 });
    const conflit = (cle, element, niveau, cmp = r => r.donnee, remarque = "") => {
      const vals = new Map();
      for (const r of this.res) if (r.cle === cle && r.statut === TROUVE && !vals.has(cmp(r))) vals.set(cmp(r), r);
      if (vals.size >= 2) ajoutC([...vals.values()], element, niveau, remarque, cle);
    };
    const jour = r => r.donnee.slice(0, 10);
    conflit("date_remise_offres", "Date limite de remise des offres", "CRITIQUE", jour);
    conflit("date_ouverture", "Date d'ouverture des offres", "ÉLEVÉ", jour);
    conflit("date_questions", "Date limite des questions", "ÉLEVÉ", jour, "Peut aussi être la date de publication des réponses : vérifier.");
    conflit("mnt_frequence", "Fréquence des visites d'entretien", "ÉLEVÉ");
    conflit("duree_validite_offre", "Délai de validité de l'offre", "MOYEN");
    conflit("duree_duree_contrat", "Durée du contrat", "MOYEN");
    conflit("nb_ascenseurs", "Nombre d'ascenseurs", "MOYEN", undefined, "Peut être plusieurs bâtiments / sites : faire le total et le comparer à l'inventaire.");
    conflit("id_ref", "Référence du marché / dossier", "ÉLEVÉ", undefined, "Référence différente (ancien dossier recopié ?) : vérifier quelle référence mentionner dans l'offre.");
    const ns = this.res.find(r => r.cle === "duree_non_specifiee"), du = this.res.find(r => r.cle === "duree_duree_contrat");
    if (ns && du) ajoutC([du, { ...ns, valeur: "« non spécifiée »" }], "Durée du contrat", "ÉLEVÉ", "", "duree_contrat");
  }

  construireSynthese(an) {
    const L = [], rs = an.resultats;
    const premier = (cle, joindre = false) => {
      const all = rs.filter(r => r.cle === cle), ok = all.some(r => r.statut === TROUVE) ? all.filter(r => r.statut === TROUVE) : all;
      if (!ok.length) return [NON_PRECISE, NON_TROUVE, ""];
      return [joindre ? [...new Set(ok.map(r => r.valeur))].slice(0, 6).join(" | ") : ok[0].valeur, ok[0].statut, source(ok[0])];
    };
    const aj = (rub, t) => L.push([rub, ...t]);
    const premierDe = (...cles) => { for (const c of cles) { const t = premier(c, true); if (t[1] !== NON_TROUVE) return t; } return [NON_PRECISE, NON_TROUVE, ""]; };
    const objets = rs.filter(r => r.cle === "id_objet").map((r, i) => [r, i]);
    objets.sort(([a, i], [b, j]) => (a.statut !== TROUVE) - (b.statut !== TROUVE) || !RE_OBJET_METIER.test(norm(a.valeur)) - !RE_OBJET_METIER.test(norm(b.valeur)) || i - j);
    aj("Objet du marché", objets.length ? [objets[0][0].valeur, objets[0][0].statut, source(objets[0][0])] : [NON_PRECISE, NON_TROUVE, ""]);
    aj("Référence", premier("id_ref", true)); aj("Pouvoir adjudicateur / maître d'ouvrage", premier("id_pa"));
    if (premier("id_syndic")[1] !== NON_TROUVE) aj("Syndic / gestionnaire", premier("id_syndic"));
    aj("Procédure", premier("id_procedure", true));
    aj("Montant estimé / seuil", premier("montant_estime", true));
    const lots = rs.filter(r => r.cle === "lot");
    if (lots.length || rs.some(r => r.cle === "nb_lots")) {
      const nb = premier("nb_lots");
      aj("Lots", [lots.slice(0, 8).map(r => `${r.element} : ${r.valeur}`).join(" | ") || `${nb[0]} lots`, TROUVE, lots.length ? source(lots[0]) : nb[2]]);
    }
    if (rs.some(r => r.cle === "montant_max")) aj("Montant maximal", premier("montant_max", true));
    let lieu = premier("id_lieu");
    if (lieu[1] === NON_TROUVE) for (const t of an.tableaux || []) { // pas de libellé : adresses de l'inventaire
      const k = t.colonnes.findIndex(c => /adres/.test(norm(c)));
      if (t.type === "inventaire" && k >= 0) { const n = new Set(t.lignes.filter(l => l[k]).map(l => norm(l[k]).replace(/ /g, ""))).size;
        lieu = [`${n} adresse(s) différente(s) — voir l'inventaire des installations`, TROUVE, t.source || ""]; break; }
    }
    aj("Lieu d'exécution", lieu);
    aj("Nombre d'ascenseurs", premier("nb_ascenseurs", true));
    aj("Marques des installations", premier("marques")); aj("Bordereau de prix", premier("bordereau", true));
    const pieces = rs.filter(r => r.cle === "piece");
    aj("Pièces à remettre", pieces.length ? [`${pieces.length} pièce(s) — dont ${pieces.filter(r => r.niveau === "CRITIQUE").length} sous peine d'irrégularité — voir la checklist`, TROUVE, source(pieces[0])]
      : [NON_PRECISE, NON_TROUVE, ""]);
    const sel = rs.filter(r => r.cle === "selection");
    if (sel.length) aj("Critères de sélection", [`${sel.length} exigence(s) à prouver — voir onglet Éliminatoire & documents`, TROUVE, source(sel[0])]);
    const premierFin = type => {
      const all = rs.filter(r => r.cle === "fin" && r.element === type), ok = all.some(r => r.statut === TROUVE) ? all.filter(r => r.statut === TROUVE) : all;
      return ok.length ? [ok[0].valeur, ok[0].statut, source(ok[0])] : [NON_PRECISE, NON_TROUVE, ""];
    };
    aj("Cautionnement", premierFin("Cautionnement / garantie bancaire")); aj("Révision des prix", premierFin("Révision des prix / indexation"));
    const fiches = rs.filter(r => r.cle === "appareil").length, exclus = rs.filter(r => r.cle === "appareil_exclu").length;
    if (fiches || exclus) aj("Appareils décrits", [`${fiches} fiche(s) appareil` + (exclus ? ` — dont ${exclus} EXCLU(S) du marché` : ""), TROUVE, ""]);
    aj("Critères d'attribution", premier("id_critere", true)); aj("Mode de fixation des prix", premier("prix_mode", true));
    aj("DATE LIMITE DE REMISE", premier("date_remise_offres", true)); aj("Mode de dépôt", premier("depot", true)); aj("VISITE", premier("visite_statut"));
    aj("Date(s) de visite", premier("date_visite", true)); aj("Attestation de visite", premier("visite_attestation"));
    aj("Date limite des questions", premier("date_questions", true)); aj("Ouverture des offres", premier("date_ouverture", true));
    aj("Validité de l'offre", premier("duree_validite_offre", true)); aj("Délai d'exécution", premier("duree_delai_execution", true));
    aj("Début des prestations", premierDe("date_debut_contrat", "date_debut_travaux"));
    aj("Durée du contrat / des prestations", premierDe("duree_duree_contrat", "duree_delai_execution"));
    aj("Délai de paiement", premier("duree_delai_paiement", true));
    const nc = rs.filter(r => r.cle === "contact").length;
    aj("Contacts", [`${nc} contact(s) détecté(s) – voir onglet Contacts`, nc ? TROUVE : NON_TROUVE, ""]);
    if (an.maintenancePresente) {
      aj("Type de contrat d'entretien", premier("mnt_type", true)); aj("Fréquence des visites d'entretien", premier("mnt_frequence", true));
      aj("Délai de désincarcération", premier("duree_desincarceration", true)); aj("Délai d'intervention", premier("duree_delai_intervention", true));
      aj("Délai de remise en service", premier("duree_remise_service", true)); aj("Permanence 24h/24 – 7j/7", premier("mnt_permanence", true));
      aj("Durée du contrat", premier("duree_duree_contrat", true));
      aj("Reconduction / préavis", [[premier("duree_reconduction")[0], premier("duree_preavis")[0]].filter(x => x !== NON_PRECISE).join(" | ") || NON_PRECISE, "", ""]);
    }
    const pens = rs.filter(r => r.cle === "penalite");
    aj("Pénalités", [pens.length ? `${pens.length} clause(s) — dont ${pens.filter(p => p.donnee === "sans_plafond").length} sans plafond trouvé` : NON_PRECISE, pens.length ? TROUVE : NON_TROUVE, ""]);
    const el = rs.filter(r => r.cle === "eliminatoire").length;
    aj("Clauses éliminatoires", [el ? `${el} passage(s) – voir onglet` : "aucune formule détectée", el ? TROUVE : NON_TROUVE, ""]);
    const vides = rs.filter(r => r.cle === "champ_vide");
    if (vides.length) aj("Champs du document non remplis", [[...new Set(vides.map(r => r.valeur))].join(" | "), A_CONFIRMER, source(vides[0])]);
    const co = rs.filter(r => r.categorie === "Contradictions").length;
    aj("Contradictions", [co ? `${co} à clarifier` : "aucune détectée", co ? A_CONFIRMER : TROUVE, ""]);
    return L;
  }

  // résumé décisionnel (≤ 20 lignes) — identique à construire_resume (moteur.py)
  construireResume(an) {
    const L = [], rs = an.resultats;
    const syn = new Map(an.synthese.map(s => [s[0], s]));
    const sv = rub => { const s = syn.get(rub); return s && s[2] !== NON_TROUVE && s[1] !== NON_PRECISE ? s[1] : ""; };
    const aj = (rub, txt, sig = "") => { if (txt) L.push([rub, txt.length <= 240 ? txt : txt.slice(0, 239) + "…", sig]); };
    const pct = (a, b) => Math.floor(100 * a / b + 0.5);
    const cap = s => { s = s.trim(); return s.slice(0, 1).toUpperCase() + s.slice(1).toLowerCase(); };
    const jn = (sep, arr) => arr.filter(x => x).join(sep);
    const avec = (pref, v) => v ? pref + v : "";
    // --- le marché
    aj("Marché", sv("Objet du marché").slice(0, 170));
    aj("Client", jn(" — ", [sv("Pouvoir adjudicateur / maître d'ouvrage"), sv("Lieu d'exécution").slice(0, 90), avec("réf. ", sv("Référence"))]));
    const rec = sv("Reconduction / préavis");
    aj("Procédure / durée", jn(" · ", [sv("Procédure"), avec("durée ", sv("Durée du contrat / des prestations")),
      avec("début ", sv("Début des prestations")), avec("reconduction / préavis ", rec)]));
    aj("Montant / prix", jn(" · ", [avec("maximum ", sv("Montant maximal")), avec("estimé ", sv("Montant estimé / seuil")),
      sv("Mode de fixation des prix"), avec("attribution : ", sv("Critères d'attribution"))]));
    // --- le parc : inventaire (tableur) sinon fiches appareil du texte
    const appareils = []; // [marque, année, technique, niveaux]
    let sourceParc = "";
    const inv = an.tableaux.find(t => t.type === "inventaire");
    if (inv) {
      const nc = inv.colonnes.map(c => norm(c));
      const col = rx => { const k = nc.findIndex(c => rx.test(c)); return k < 0 ? null : k; };
      const km = col(/merk|marque|fabrikant|fabricant/), ka = col(/bouwjaar|annee|jaar|year|mise en service/);
      const kt = col(/techn|aandrijving|entrainement/), ks = col(/stopplaats|arret|niveau|acces|verdiep/);
      for (const l of inv.lignes) {
        const marque = km !== null && l[km].trim() ? (l[km].trim().toUpperCase().split(/[\s(\-]/)[0] || "?") : "?";
        const m = ka !== null ? l[ka].match(/(?:19|20)\d\d/) : null;
        const s = ks !== null ? l[ks].match(/\d{1,3}/) : null;
        appareils.push([marque, m ? parseInt(m[0], 10) : 0, kt !== null ? cap(l[kt]) : "", s ? parseInt(s[0], 10) : 0]);
      }
      sourceParc = "inventaire " + inv.titre.split(" — ").pop();
    }
    const exclusTxt = rs.filter(r => r.cle === "appareil_exclu").map(r => r.valeur).join(" ");
    const nbExclus = rs.filter(r => r.cle === "appareil_exclu").length;
    if (!appareils.length) {
      const noms = new Set(this.r.marques.map(x => norm(x)));
      for (const r of rs) {
        if (r.cle !== "appareil") continue;
        const mx = r.valeur.split(" · ");
        const num = mx.find(x => x.toLowerCase().startsWith("n°")) || "";
        const dig = num.match(/\d{3,}/);
        if (dig && new RegExp("\\b" + dig[0] + "\\b").test(exclusTxt)) continue; // appareil exclu du marché
        const marque = noms.has(norm(mx[0])) ? mx[0].toUpperCase() : "?";
        const a = mx.find(x => /^(?:19|20)\d\d$/.test(x));
        const tech = mx.slice(0, 2).find(x => /^(?:electrique|hydraulique|traction|gearless|sans local machine|elektrisch|hydraulisch)$/.test(norm(x)));
        let niv = 0;
        for (const x of mx) { const m = norm(x).match(/^(\d{1,3}) acc.*$/); if (m) { niv = parseInt(m[1], 10); break; } }
        appareils.push([marque, a ? parseInt(a, 10) : 0, tech ? cap(tech) : "", niv]);
      }
      if (appareils.length) sourceParc = "fiches appareil du cahier des charges";
    }
    const n = appareils.length;
    this.parcAppareils = appareils; this.parcSource = sourceParc;
    const cpt = new Map();
    const parCompte = mp => [...mp.entries()].sort((a, b) => b[1] - a[1]);
    if (n) {
      for (const a of appareils) cpt.set(a[0], (cpt.get(a[0]) || 0) + 1);
      const marques = parCompte(cpt).map(([k, v]) => `${k === "?" ? "marque ?" : k} ${v}`).join(", ");
      aj("Parc", `${n} appareil(s) — ${marques} (${sourceParc})` + (nbExclus ? ` — ${nbExclus} appareil(s) EXCLU(S) du marché` : ""));
      let o = 0; for (const [k, v] of cpt) if (k.startsWith("ORONA")) o += v;
      aj("Orona", o ? `${o} appareil(s) Orona sur ${n} (${pct(o, n)} %)` : "aucun appareil Orona — parc 100 % autres marques", o ? "OK" : "ATTENTION");
      const ans = appareils.map(a => a[1]).filter(x => x).sort((a, b) => a - b);
      if (ans.length) {
        const ref = this.today.getFullYear();
        const vieux = ans.filter(x => ref - x > 25).length;
        let txt = ans[0] === ans[ans.length - 1] ? `${ans[0]}` : `de ${ans[0]} à ${ans[ans.length - 1]} — médiane ${ans[Math.floor(ans.length / 2)]}`;
        if (vieux) txt += ` — ${vieux} appareil(s) de plus de 25 ans (construits avant ${ref - 25})`;
        if (ans.length < n) txt += ` — année inconnue pour ${n - ans.length}`;
        aj("Années de construction", txt, vieux * 3 >= n ? "ATTENTION" : "");
      } else aj("Années de construction", "non précisées dans les documents", "ATTENTION");
      const techs = new Map();
      for (const a of appareils) if (a[2]) techs.set(a[2], (techs.get(a[2]) || 0) + 1);
      const niv = appareils.map(a => a[3]).filter(x => x);
      const mn = Math.min(...niv), mxn = Math.max(...niv);
      aj("Technique", jn(" — ", [parCompte(techs).map(([k, v]) => `${k} ${v}`).join(", "),
        niv.length ? (mn === mxn ? `${niv[0]} niveaux` : `${mn} à ${mxn} niveaux`) : ""]));
    } else {
      const nb = sv("Nombre d'ascenseurs");
      const cites = parCompte(this.marquesTexte).map(([k, v]) => `${k} (${v}×)`).join(", ");
      aj("Parc", (nb ? `${nb} appareil(s)` : "nombre d'appareils NON PRÉCISÉ")
        + (cites ? ` — marque(s) citée(s) dans le texte : ${cites}` : " — marque NON PRÉCISÉE")
        + " — pas d'inventaire : le demander", nb || cites ? "ATTENTION" : "ALERTE");
      let o = 0; for (const [k, v] of this.marquesTexte) if (norm(k) === "orona") { o = v; break; }
      aj("Orona", o ? "Orona cité dans le texte" : "Orona non cité", o ? "OK" : "");
      aj("Années de construction", "non précisées dans les documents", "ATTENTION");
    }
    // --- lots, avec le nombre d'appareils par lot quand le lot nomme une marque
    const lots = rs.filter(r => r.cle === "lot").slice(0, 8);
    if (lots.length) {
      const reste = new Map(cpt), morceaux = [];
      let multi = -1;
      for (const r of lots) {
        const nl = norm(r.valeur);
        const ms = [...cpt.keys()].filter(k => k !== "?" && new RegExp("\\b" + esc(norm(k)) + "\\b").test(nl));
        if (ms.length) {
          for (const k of ms) reste.delete(k);
          morceaux.push(`${r.element} (${ms.join("/")}) : ${ms.reduce((t, k) => t + cpt.get(k), 0)} app.`);
        } else if (n && multi < 0 && /verschillende|multi|divers|autres|andere|overige/.test(nl)) {
          multi = morceaux.length; morceaux.push(r.element);
        } else morceaux.push(`${r.element} : ${r.valeur.slice(0, 60)}`);
      }
      if (multi >= 0) {
        let o = 0, tot = 0; for (const [k, v] of reste) { tot += v; if (k.startsWith("ORONA")) o += v; }
        morceaux[multi] = `${morceaux[multi]} (autres marques) : ${tot} app.` + (o ? `, dont ${o} Orona` : "");
      }
      aj("Lots", morceaux.join(" · "));
    }
    // --- règles de remise
    const rem = rs.find(r => r.cle === "date_remise_offres" && r.statut === TROUVE);
    const depot = sv("Mode de dépôt");
    if (rem) {
      const [y, m, d] = rem.donnee.slice(0, 10).split("-").map(Number);
      const t = new Date(this.today.getFullYear(), this.today.getMonth(), this.today.getDate());
      const jours = Math.round((new Date(y, m - 1, d) - t) / 86400000);
      const quand = jours < 0 ? "DATE DÉPASSÉE" : jours === 0 ? "AUJOURD'HUI" : `J-${jours}`;
      aj("Remise des offres", `${rem.valeur} (${quand})` + (depot ? ` — ${depot}` : ""), jours <= 10 ? "ALERTE" : "");
    } else aj("Remise des offres", "date limite NON TROUVÉE — à demander" + (depot ? ` — ${depot}` : ""), "ALERTE");
    const vis = (syn.get("VISITE") || ["", NON_PRECISE])[1];
    if (vis.startsWith("OBLIGATOIRE") || vis.startsWith("CONTRADICTION"))
      aj("Visite", jn(" — ", [vis, sv("Date(s) de visite"), avec("attestation ", sv("Attestation de visite").toLowerCase())]), "ALERTE");
    else aj("Visite", vis && vis !== NON_PRECISE ? vis : "non mentionnée");
    aj("Questions", avec("jusqu'au ", sv("Date limite des questions")));
    const pieces = rs.filter(r => r.cle === "piece");
    const irr = pieces.filter(r => r.niveau === "CRITIQUE").length;
    const sel = rs.filter(r => r.cle === "selection").length, elim = rs.filter(r => r.cle === "eliminatoire").length;
    aj("Pièces & sélection", jn(" · ", [pieces.length ? `${pieces.length} pièce(s) à remettre` + (irr ? `, dont ${irr} sous peine d'irrégularité` : "") : "",
      sel ? `${sel} critère(s) de sélection à prouver` : "", elim ? `${elim} clause(s) éliminatoire(s)` : ""]), irr || elim ? "ATTENTION" : "");
    aj("Garanties", jn(" · ", [avec("cautionnement ", sv("Cautionnement")), avec("validité de l'offre ", sv("Validité de l'offre")),
      avec("révision des prix : ", sv("Révision des prix")), avec("paiement ", sv("Délai de paiement"))]));
    if (an.maintenancePresente)
      aj("Entretien", jn(" · ", [sv("Type de contrat d'entretien"), sv("Fréquence des visites d'entretien"),
        avec("désincarcération ", sv("Délai de désincarcération")), avec("intervention ", sv("Délai d'intervention")),
        avec("permanence ", sv("Permanence 24h/24 – 7j/7"))]));
    const pens = rs.filter(r => r.cle === "penalite");
    if (pens.length) {
      const sp = pens.filter(p => p.donnee === "sans_plafond").length;
      aj("Pénalités", `${pens.length} clause(s)` + (sp ? `, dont ${sp} sans plafond trouvé` : ""), sp ? "ATTENTION" : "");
    }
    const autres = an.alertes.filter(a => (a[0] === "CRITIQUE" || a[0] === "ÉLEVÉ")
      && !/^(?:Remise des offres|Date limite de remise|VISITE|Visite|\d+ clause\(s\) éliminatoire|\d+ pénalité)/.test(a[1])).slice(0, 3);
    aj("À surveiller", autres.map(a => a[1]).join(" | "), autres.some(a => a[0] === "CRITIQUE") ? "ALERTE" : "ATTENTION");
    const ordre = ["Marché", "Client", "Parc", "Orona", "Années de construction", "Technique", "Lots"]; // le parc d'abord
    const rang = x => { const i = ordre.indexOf(x[0]); return i < 0 ? ordre.length : i; };
    L.sort((a, b) => rang(a) - rang(b));
    return L.slice(0, 20);
  }

  // résumé rédigé (paragraphes) — identique à construire_texte (moteur.py)
  construireTexte(an) {
    const syn = new Map(an.synthese.map(s => [s[0], s]));
    const res = new Map(an.resume.map(x => [x[0], x[1]]));
    const sv = rub => { const s = syn.get(rub); return s && s[2] !== NON_TROUVE && s[1] !== NON_PRECISE ? s[1] : ""; };
    const phr = (...xs) => xs.filter(x => x).join(" ");
    const P = [];
    // --- le marché
    const proc = sv("Procédure"), objet = sv("Objet du marché"), pa = sv("Pouvoir adjudicateur / maître d'ouvrage");
    const genre = /raamovereenkomst|accord-cadre|accord cadre/.test(norm(proc + " " + objet)) ? "un accord-cadre" : "un marché";
    const s1 = (pa || "Le pouvoir adjudicateur (non identifié)") + ` lance ${genre}` + (proc ? ` (${proc})` : "")
      + (objet ? ` : « ${objet.replace(/[. ]+$/, "")} »` : "") + (sv("Référence") ? `, référence ${sv("Référence")}` : "") + ".";
    const duree = sv("Durée du contrat / des prestations"), debut = sv("Début des prestations"), rec = sv("Reconduction / préavis");
    const s2 = duree ? `Durée : ${duree}` + (debut ? `, à partir du ${debut}` : "") + (rec ? ` ; reconduction / préavis : ${rec}` : "") + "."
      : (debut ? `Début des prestations : ${debut}.` : "");
    const mx = sv("Montant maximal"), est = sv("Montant estimé / seuil"), prix = sv("Mode de fixation des prix"), att = sv("Critères d'attribution");
    P.push(["Le marché", phr(s1, s2, mx ? `Montant maximal : ${mx}.` : "", est ? `Montant estimé : ${est}.` : "",
      prix ? `Prix : ${prix}.` : "", att ? `Attribution : ${att}.` : "")]);
    // --- les ascenseurs
    const app = this.parcAppareils || [], src = this.parcSource || "", lots = res.get("Lots") || "";
    const n = app.length;
    if (n) {
      const cpt = new Map();
      for (const a of app) cpt.set(a[0], (cpt.get(a[0]) || 0) + 1);
      const tri = [...cpt.entries()].sort((a, b) => b[1] - a[1]);
      const lieu = sv("Lieu d'exécution");
      const t1 = `Le marché porte sur ${n} appareil(s)` + (lieu ? ` (${lieu})` : "") + ", d'après " + (src.startsWith("inventaire") ? "l'" : "les ") + src + ".";
      const t2 = "Marques : " + tri.map(([k, v]) => `${k === "?" ? "marque inconnue" : k} (${v})`).join(", ") + ".";
      let o = 0; for (const [k, v] of cpt) if (k.startsWith("ORONA")) o += v;
      const autres = tri.map(x => x[0]).filter(k => !k.startsWith("ORONA") && k !== "?").slice(0, 2);
      const t3 = o ? `Orona est présent avec ${o} appareil(s), soit ${Math.floor(100 * o / n + 0.5)} % du parc.`
        : "Aucun appareil Orona : tout le parc est d'autres marques" + (autres.length ? ` (surtout ${autres.join(" et ")})` : "") + ".";
      const ans = app.map(a => a[1]).filter(x => x).sort((a, b) => a - b);
      let t4;
      if (ans.length) {
        const ref = this.today.getFullYear(), vieux = ans.filter(x => ref - x > 25).length;
        t4 = (ans[0] === ans[ans.length - 1] ? `Année de construction : ${ans[0]}` : `Construits entre ${ans[0]} et ${ans[ans.length - 1]} (médiane ${ans[Math.floor(ans.length / 2)]})`)
          + (vieux ? `, dont ${vieux} de plus de 25 ans` : "") + (ans.length < n ? ` ; année inconnue pour ${n - ans.length}` : "") + ".";
      } else t4 = "Les années de construction ne sont pas précisées.";
      const nex = an.resultats.filter(r => r.cle === "appareil_exclu").length;
      P.push(["Les ascenseurs", phr(t1, t2, t3, t4, res.get("Technique") ? `Technique : ${res.get("Technique")}.` : "",
        lots ? `Répartition par lot : ${lots}.` : "", nex ? `${nex} appareil(s) cité(s) sont EXCLUS du marché.` : "")]);
    } else {
      P.push(["Les ascenseurs", phr(`Parc : ${res.get("Parc") || ""}.`, "Les années de construction ne sont pas précisées.",
        lots ? `Répartition par lot : ${lots}.` : "")]);
    }
    // --- remettre offre
    const rem = an.resultats.find(r => r.cle === "date_remise_offres" && r.statut === TROUVE);
    const depot = sv("Mode de dépôt");
    let r1;
    if (rem) {
      const [y, m, d] = rem.donnee.slice(0, 10).split("-").map(Number);
      const t = new Date(this.today.getFullYear(), this.today.getMonth(), this.today.getDate());
      const jours = Math.round((new Date(y, m - 1, d) - t) / 86400000);
      const quand = jours < 0 ? "date dépassée" : jours === 0 ? "aujourd'hui" : `dans ${jours} jour(s)`;
      r1 = `Remise des offres au plus tard le ${rem.valeur} (${quand})` + (depot ? `, par : ${depot}` : "") + ".";
    } else r1 = "La date limite de remise des offres n'a pas été trouvée : à demander.";
    const vis = (syn.get("VISITE") || ["", NON_PRECISE])[1];
    let r2;
    if (vis.startsWith("OBLIGATOIRE")) {
      const dv = sv("Date(s) de visite"), at = sv("Attestation de visite");
      r2 = "Visite des lieux OBLIGATOIRE" + (dv ? ` (${dv})` : "") + (at ? `, attestation ${at.toLowerCase()}` : "") + ".";
    } else if (vis.startsWith("CONTRADICTION")) r2 = "Visite des lieux : obligatoire ou facultative selon les documents, à clarifier.";
    else if (vis && vis !== NON_PRECISE && !vis.startsWith("NON MENTION")) r2 = `Visite des lieux : ${vis.toLowerCase()}.`;
    else r2 = "Aucune visite des lieux n'est mentionnée.";
    const q = sv("Date limite des questions");
    const pieces = an.resultats.filter(r => r.cle === "piece"), irr = pieces.filter(r => r.niveau === "CRITIQUE").length;
    const sel = an.resultats.filter(r => r.cle === "selection").length, elim = an.resultats.filter(r => r.cle === "eliminatoire").length;
    const r4 = pieces.length || sel || elim ? "Offre à constituer : " + [
      pieces.length ? `${pieces.length} pièce(s) à joindre` + (irr ? `, dont ${irr} sous peine d'irrégularité` : "") : "",
      sel ? `${sel} critère(s) de sélection à prouver` : "", elim ? `${elim} clause(s) éliminatoire(s) à respecter` : ""].filter(x => x).join(" ; ") + "." : "";
    P.push(["Pour remettre offre", phr(r1, r2, q ? `Questions possibles jusqu'au ${q}.` : "", r4,
      res.get("Garanties") ? `Garanties et paiement : ${res.get("Garanties")}.` : "")]);
    // --- exécution
    const ex = phr(res.get("Entretien") ? `Entretien : ${res.get("Entretien")}.` : "", res.get("Pénalités") ? `Pénalités : ${res.get("Pénalités")}.` : "");
    if (ex) P.push(["Exécution", ex]);
    if (res.get("À surveiller")) P.push(["À surveiller", res.get("À surveiller") + "."]);
    return P;
  }

  construireQuestions(an) {
    const qs = [], rs = an.resultats, a = c => rs.some(r => r.cle === c), has = c => rs.some(r => r.cle === c && r.statut === TROUVE);
    const q = (priorite, question, raison, src = "", risque = "") => qs.push({ priorite, question, raison, source: src, risque });
    if (!a("date_remise_offres")) q("CRITIQUE", "Pouvez-vous nous confirmer la date et l'heure limites de remise des offres ainsi que le mode de dépôt ?", "Date limite de remise non trouvée dans les documents fournis.", "", "Offre remise hors délai = écartée.");
    else if (!rs.some(r => r.cle === "date_remise_offres" && r.valeur.includes(" à "))) q("ÉLEVÉ", "Pouvez-vous préciser l'heure limite de remise des offres ?", "Date trouvée sans heure.", source(rs.find(r => r.cle === "date_remise_offres")), "Risque de dépôt tardif.");
    const vs = rs.find(r => r.cle === "visite_statut");
    if (vs && vs.donnee.startsWith("OBLIGATOIRE") && a("visite_modalites") && !a("date_visite")) q("ÉLEVÉ", "La visite des lieux étant obligatoire et organisée sur rendez-vous, pouvez-vous nous proposer une date ?", "Visite obligatoire sans date fixe : à organiser rapidement.", source(vs), "Offre nulle si la visite n'est pas effectuée avant la remise.");
    else if (vs && vs.donnee.startsWith("OBLIGATOIRE") && !a("date_visite")) q("CRITIQUE", "La visite des lieux étant obligatoire, pouvez-vous nous communiquer les dates / créneaux disponibles et la personne à contacter pour l'organiser ?", "Visite obligatoire sans date trouvée.", source(vs), "Offre irrégulière si la visite n'est pas effectuée.");
    else if (vs && vs.statut === A_CONFIRMER) q("ÉLEVÉ", "Pouvez-vous confirmer si la visite des lieux est obligatoire et, le cas échéant, ses modalités (date, contact, attestation à joindre) ?", "Caractère obligatoire de la visite ambigu ou contradictoire.", source(vs), "Risque d'élimination.");
    else if (vs && vs.statut === NON_TROUVE) q("MOYEN", "Une visite des installations est-elle prévue avant la remise des offres ?", "Aucune mention de visite trouvée.", "", "Chiffrage sans connaissance de l'état réel des installations.");
    if (!a("date_questions")) q("MOYEN", "Jusqu'à quelle date pouvons-nous adresser nos questions, et à qui ?", "Date limite des questions non trouvée.", "", "Questions hors délai non prises en compte.");
    if (!a("contact")) q("ÉLEVÉ", "Pouvez-vous nous communiquer la personne de contact (nom, téléphone, e-mail) pour ce dossier ?", "Aucun contact trouvé.", "", "Impossible d'organiser la visite / poser les questions.");
    if (!a("nb_ascenseurs") && !a("appareil")) q("MOYEN", "Pouvez-vous confirmer le nombre et l'identification des installations concernées (n° d'appareil, adresse) ?", "Nombre d'ascenseurs non trouvé.", "", "Erreur de chiffrage.");
    for (const r of rs) {
      if (r.cle === "penalite" && r.valeur.startsWith("RENVOI")) q("MOYEN", `Concernant les sanctions (${r.valeur.split(" | ")[0].slice(9)}), pouvez-vous préciser les montants et plafonds qui seront appliqués en cas de non-respect des délais ?`, "Pénalités définies par renvoi à un texte légal, sans montant dans le cahier des charges.", source(r), "Risque financier non chiffré.");
      else if (r.cle === "penalite" && r.statut === A_CONFIRMER) q("ÉLEVÉ", `Pouvez-vous préciser le montant et le mode de calcul de la pénalité prévue pour : ${r.element.toLowerCase()} ?`, "Pénalité citée sans montant.", source(r), "Risque financier non chiffrable.");
      else if (r.cle === "penalite" && r.donnee === "sans_plafond") q("MOYEN", `La pénalité « ${r.element.toLowerCase()} » (${r.valeur.split(" | ")[0]}) est-elle plafonnée ?`, "Aucun plafond trouvé à proximité.", source(r), "Exposition financière illimitée.");
    }
    if (an.maintenancePresente) {
      if (!has("mnt_frequence")) q("ÉLEVÉ", "Quel est le nombre de visites d'entretien préventif attendu par an et par appareil ?", "Fréquence d'entretien non trouvée (ou à confirmer).", "", "Erreur de chiffrage de la maintenance.");
      if (!a("duree_desincarceration")) q("ÉLEVÉ", "Quel est le délai maximal d'intervention exigé en cas de personne bloquée en cabine, y compris la nuit, le week-end et les jours fériés ?", "Délai de désincarcération non trouvé.", "", "Pénalités / responsabilité en cas de dépassement.");
      if (!a("duree_delai_intervention")) q("MOYEN", "Quels sont les délais d'intervention attendus pour les pannes (bloquantes / non bloquantes) ?", "Délai d'intervention non trouvé.", "", "Organisation du service de dépannage.");
      if (!a("mnt_type")) q("MOYEN", "Quel type de contrat est attendu (omnium / tous risques ou entretien simple) et quelles pièces sont incluses ?", "Type de contrat non identifié.", "", "Écart majeur de prix selon le type.");
      if (!a("duree_duree_contrat")) q("MOYEN", "Quelle est la durée du contrat d'entretien et ses conditions de reconduction / résiliation ?", "Durée du contrat non trouvée.", "", "Engagement à long terme non maîtrisé.");
      const rp = rs.find(r => r.cle === "mnt_reprise");
      if (rp) q("ÉLEVÉ", "Un état des lieux contradictoire des installations sera-t-il réalisé à la reprise, et les défauts existants (remarques de l'organisme de contrôle, pièces obsolètes) sont-ils exclus de notre responsabilité ?", `Clause de reprise : ${rp.valeur}`, source(rp), "Prise en charge de défauts préexistants.");
    }
    for (const r of rs) {
      if (r.categorie === "Contradictions") q(["CRITIQUE", "ÉLEVÉ"].includes(r.niveau) ? r.niveau : "MOYEN", `Les documents mentionnent des valeurs différentes pour « ${r.element} » : ${r.valeur}. Pouvez-vous confirmer la valeur applicable ?`, "Contradiction entre documents.", source(r), "Offre basée sur une mauvaise hypothèse.");
      else if (r.cle === "annexe_absente") q("MOYEN", `Le dossier fait référence à « ${r.donnee[0].toUpperCase() + r.donnee.slice(1)} » que nous ne retrouvons pas. Pouvez-vous nous la transmettre ?`, "Document cité mais absent des fichiers reçus.", source(r), "Exigences ou pénalités cachées dans l'annexe manquante.");
    }
    const vides = [...new Set(rs.filter(r => r.cle === "champ_vide").map(r => r.valeur))];
    if (vides.length) q("ÉLEVÉ", `Le document contient des champs non complétés (« ${vides.slice(0, 4).join(" », « ")} »). Pouvez-vous nous transmettre les informations manquantes ?`,
      "Modèle de document mal complété.", source(rs.find(r => r.cle === "champ_vide")), "Offre établie sur des informations incomplètes (ex. critères d'attribution).");
    if (!a("duree_validite_offre")) q("FAIBLE", "Quel est le délai de validité des offres ?", "Non trouvé.", "", "Engagement de prix dans la durée.");
    return qs.sort((x, y) => NIVEAUX.indexOf(x.priorite) - NIVEAUX.indexOf(y.priorite));
  }

  construireAlertes(an) {
    const al = [], rs = an.resultats, vs = rs.find(r => r.cle === "visite_statut");
    if (vs && vs.donnee.startsWith("OBLIGATOIRE")) { const d = [...new Set(rs.filter(r => r.cle === "date_visite").map(r => r.valeur))].sort();
      al.push(["CRITIQUE", "VISITE OBLIGATOIRE" + (d.length ? " — " + d.join(", ") : rs.some(r => r.cle === "visite_modalites") ? " — sur rendez-vous (pas de date fixe) : la planifier" : " — date NON TROUVÉE")]); }
    else if (vs && vs.donnee.startsWith("CONTRADICTION")) al.push(["CRITIQUE", "VISITE : obligatoire ET facultative selon les documents — à clarifier"]);
    else if (vs && vs.statut === A_CONFIRMER) al.push(["ÉLEVÉ", "Visite mentionnée : caractère obligatoire non précisé"]);
    const rem = rs.find(r => r.cle === "date_remise_offres" && r.statut === TROUVE);
    if (rem) {
      const [y, m, d] = rem.donnee.slice(0, 10).split("-").map(Number);
      const t = new Date(this.today.getFullYear(), this.today.getMonth(), this.today.getDate());
      const jours = Math.round((new Date(y, m - 1, d) - t) / 86400000);
      const quand = jours < 0 ? "DATE DÉPASSÉE" : jours === 0 ? "AUJOURD'HUI" : `J-${jours}`;
      al.push([jours <= 10 ? "CRITIQUE" : "ÉLEVÉ", `Remise des offres : ${rem.valeur} (${quand}) — ${source(rem)}`]);
    } else al.push(["CRITIQUE", "Date limite de remise des offres NON TROUVÉE" + (this.procedureNegociee ? " — procédure négociée : elle figure souvent dans la lettre d'invitation, à vérifier" : "")]);
    let n = rs.filter(r => r.cle === "eliminatoire").length;
    if (n) al.push(["CRITIQUE", `${n} clause(s) éliminatoire(s) à respecter (onglet Éliminatoire & documents)`]);
    n = rs.filter(r => r.categorie === "Contradictions").length;
    if (n) al.push(["CRITIQUE", `${n} contradiction(s) entre documents à clarifier`]);
    const pens = rs.filter(r => r.cle === "penalite");
    if (pens.length) al.push(["ÉLEVÉ", `${pens.length} pénalité(s) détectée(s), dont ${pens.filter(r => r.donnee === "sans_plafond").length} sans plafond trouvé`]);
    if (rs.some(r => r.cle === "mnt_reprise")) al.push(["ÉLEVÉ", "Clause de reprise d'installation existante (« dans l'état » / « sans réserve »…)"]);
    const pna = an.documents.reduce((s, d) => s + pagesNonAnalysees(d).length, 0);
    if (pna) al.push(["CRITIQUE", `${pna} page(s) NON ANALYSÉE(S) (scans : OCR non disponible dans la version web) — voir Inventaire`]);
    const bad = an.documents.filter(d => d.statut.startsWith("NON")).map(d => d.nom);
    if (bad.length) al.push(["CRITIQUE", "Document(s) non analysé(s) : " + bad.join(", ")]);
    n = rs.filter(r => r.cle === "annexe_absente").length;
    if (n) al.push(["MOYEN", `${n} document(s) cité(s) introuvable(s) dans le dossier`]);
    const vides = [...new Set(rs.filter(r => r.cle === "champ_vide").map(r => r.valeur))];
    if (vides.length) al.push(["ÉLEVÉ", `${vides.length} champ(s) du document non rempli(s) (ex. « ${vides[0]} ») : information manquante`]);
    return al.sort((x, y) => NIVEAUX.indexOf(x[0]) - NIVEAUX.indexOf(y[0]));
  }
}

function extraitDe(ph) {
  const p = [];
  if (ph.avant) p.push("[…] " + ph.avant.slice(-220));
  p.push("»» " + ph.texte + " ««");
  if (ph.apres) p.push(ph.apres.slice(0, 220) + " […]");
  return p.join(" ");
}
const pageAnalysee = p => p.statut === "OK" || p.statut === "OK (OCR)";
const pagesNonAnalysees = d => d.pages.filter(p => !pageAnalysee(p) && p.statut !== "Page vide");

/* ------------------------------------------------------------ .doc Word 97-2003 (format MS-DOC, table des pièces) */
function texteDocWord97(word, table) {
  const dvw = new DataView(word.buffer, word.byteOffset, word.byteLength), dvt = new DataView(table.buffer, table.byteOffset, table.byteLength);
  const fcClx = dvw.getUint32(0x01A2, true), lcbClx = dvw.getUint32(0x01A6, true);
  let i = fcClx; const fin = fcClx + lcbClx;
  while (i < fin && table[i] === 0x01) i += 3 + dvt.getUint16(i + 1, true);
  if (i >= fin || table[i] !== 0x02) throw new Error("table des pièces introuvable");
  const lcb = dvt.getUint32(i + 1, true), plc = i + 5, n = (lcb - 4) / 12;
  const cp1252 = new TextDecoder("windows-1252"), utf16 = new TextDecoder("utf-16le");
  let t = "";
  for (let k = 0; k < n; k++) {
    const cp0 = dvt.getUint32(plc + k * 4, true), cp1 = dvt.getUint32(plc + (k + 1) * 4, true), nb = cp1 - cp0;
    const fc = dvt.getUint32(plc + (n + 1) * 4 + k * 8 + 2, true);
    if (fc & 0x40000000) { const d = (fc & 0x3FFFFFFF) / 2; t += cp1252.decode(word.subarray(d, d + nb)); }
    else t += utf16.decode(word.subarray(fc, fc + 2 * nb));
  }
  // champs Word : code masqué (\x13 … \x14), résultat conservé (\x14 … \x15)
  let out = "", pile = [];
  for (const c of t) {
    if (c === "\x13") { pile.push(true); continue; }
    if (c === "\x14") { if (pile.length) pile[pile.length - 1] = false; continue; }
    if (c === "\x15") { pile.pop(); continue; }
    if (pile.length && pile[pile.length - 1]) continue;
    out += c;
  }
  return out.replace(/\x07/g, " | \n").replace(/\r/g, "\n").replace(/\x0b/g, "\n").replace(/\x0c/g, "\n\n").replace(/\x1e/g, "-")
    .replace(/[\x1f\x01\x08\x02]/g, "").replace(/(?: \| \n){2,}/g, " | \n\n");
}

function emailQuestions(an) {
  const f = c => (an.resultats.find(r => r.cle === c) || {}).valeur || "";
  const ref = f("id_ref"), objet = f("id_objet"), dq = f("date_questions");
  const L = [`Objet : ${[ref, objet].filter(Boolean).join(" – ") || "[référence du marché]"} – Demande de précisions`, "", "Madame, Monsieur,", "",
    `Dans le cadre de la préparation de notre offre pour le marché « ${objet || "[objet]"} »${ref ? ` (réf. ${ref})` : ""}, nous vous serions reconnaissants de bien vouloir nous apporter les précisions suivantes :`, ""];
  an.questions.forEach((q, i) => L.push(`${i + 1}. ${q.question}${q.source ? `  (réf. : ${q.source})` : ""}`));
  L.push("", `Nous vous remercions d'avance pour votre retour${dq ? `, si possible avant le ${dq}.` : "."}`, "", "Bien cordialement,", "");
  return L.join("\n");
}
