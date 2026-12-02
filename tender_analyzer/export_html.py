# -*- coding: utf-8 -*-
"""Rapport HTML autonome (une page, CSS intégré, aucune ressource externe, imprimable).
Générique : itère sur ce que contient l'Analyse (rubriques, catégories, tableaux) sans liste codée en dur."""
from __future__ import annotations

import datetime as dt
from html import escape
from pathlib import Path

from .moteur import Analyse, email_questions

try:
    from .moteur import CATEGORIES
except ImportError:  # pragma: no cover
    CATEGORIES = []

STATUT_CLASSE = {"TROUVÉ": "ok", "À CONFIRMER": "conf", "NON TROUVÉ": "nt"}
NIVEAU_CLASSE = {"CRITIQUE": "crit", "ÉLEVÉ": "elev", "MOYEN": "moy", "FAIBLE": "faib", "INFO": "info"}

CSS = """
*{box-sizing:border-box}
body{margin:0;background:#fff;color:#2b2f33;font:14px/1.5 "Segoe UI",Arial,sans-serif}
.page{max-width:1180px;margin:0 auto;padding:28px 32px 60px}
header{border-bottom:3px solid #990f3d;padding-bottom:14px;margin-bottom:22px}
h1{font-size:24px;margin:0 0 4px;color:#1f2326}
h1 small{display:block;font-size:13px;font-weight:600;letter-spacing:.06em;color:#990f3d;text-transform:uppercase}
h2{font-size:18px;margin:34px 0 10px;padding-bottom:4px;border-bottom:1px solid #e3e0dc;color:#1f2326}
h2 .nb{font-weight:400;color:#7a7f85;font-size:14px}
h3{font-size:15px;margin:22px 0 8px}
.meta{color:#5d6268;font-size:13px}
.meta b{color:#2b2f33}
.avert{font-size:12px;color:#7a7f85;margin-top:6px}
nav{font-size:13px;margin:10px 0 0}
nav a{color:#990f3d;text-decoration:none;margin-right:14px}
.texte-resume{font-size:15px;line-height:1.6;margin:0 0 14px}.texte-resume p{margin:0 0 9px}.texte-resume b{color:#990f3d}
.resume{border:2px solid #1f2326;border-radius:6px;margin:0 0 8px}
.resume td{padding:6px 10px;border-bottom:1px solid #ebe8e4}
.resume td.rub{width:22%;white-space:nowrap}
.resume tr.ALERTE td{background:#fbe5e5}.resume tr.ALERTE td.rub{color:#990f3d;border-left:5px solid #990f3d}
.resume tr.ATTENTION td{background:#fdf0e3}.resume tr.ATTENTION td.rub{color:#8a3d0a;border-left:5px solid #c2621b}
.resume tr.OK td{background:#e3f2e6}.resume tr.OK td.rub{color:#1e6b34;border-left:5px solid #1e6b34}
.resume tr td.rub{border-left:5px solid transparent}
.alertes{list-style:none;padding:0;margin:0}
.alertes li{padding:7px 12px;margin:0 0 6px;border-left:4px solid #b8b3ad;background:#faf9f7}
.alertes li.crit{border-color:#990f3d;background:#fbf1f4}
.alertes li.elev{border-color:#c2621b;background:#fdf5ee}
.alertes li.moy{border-color:#b58a00}
.niv{font-weight:700;font-size:11px;letter-spacing:.04em;margin-right:8px}
table{width:100%;border-collapse:collapse;margin:6px 0 10px;font-size:13px}
th{background:#f3f1ee;text-align:left;padding:7px 8px;border-bottom:2px solid #d9d4ce;font-weight:600}
td{padding:7px 8px;border-bottom:1px solid #ebe8e4;vertical-align:top}
tr{page-break-inside:avoid}
td.rub{font-weight:600;width:28%}
td.src,td.rem{color:#5d6268;font-size:12px}
.badge{display:inline-block;padding:1px 8px;border-radius:10px;font-size:11px;font-weight:600;white-space:nowrap}
.badge.ok{background:#e3f2e6;color:#1e6b34}
.badge.conf{background:#fdf0d5;color:#8a5a00}
.badge.nt{background:#eeeeee;color:#6b6f73}
.badge.crit{background:#990f3d;color:#fff}
.badge.elev{background:#f6dcc9;color:#8a3d0a}
.badge.moy{background:#f6edc9;color:#6b5300}
.badge.faib,.badge.info{background:#f0f0f0;color:#5d6268}
.nontrouve{margin-top:8px}
.nontrouve span{display:inline-block;background:#f1f1f1;color:#6b6f73;border-radius:3px;padding:2px 8px;margin:0 4px 5px 0;font-size:12px}
details summary{cursor:pointer;color:#990f3d;font-size:12px}
details pre,pre.mail{white-space:pre-wrap;font:12px/1.45 Consolas,"Courier New",monospace;background:#faf9f7;border:1px solid #ebe8e4;padding:8px;margin:6px 0 0}
pre.mail{font-size:13px;padding:14px}
.vide{color:#7a7f85;font-style:italic}
footer{margin-top:40px;font-size:12px;color:#7a7f85;border-top:1px solid #e3e0dc;padding-top:10px}
@media print{
  body{font-size:11px}.page{max-width:none;padding:0}nav{display:none}
  h2{page-break-after:avoid}details{display:none}
a{color:inherit;text-decoration:none}
  .badge{border:1px solid #bbb}
}
"""


def _e(x) -> str:
    return escape("" if x is None else str(x))


def _badge(texte: str, table: dict) -> str:
    if not texte:
        return ""
    return f'<span class="badge {table.get(texte, "info")}">{_e(texte)}</span>'


def _ancre(i: int) -> str:
    return f"cat{i}"


def _categories(an: Analyse) -> list[tuple[str, list]]:
    groupes: dict[str, list] = {}
    for r in an.resultats:
        groupes.setdefault(getattr(r, "categorie", "") or "Autres", []).append(r)
    ordre = [c for c in CATEGORIES if c in groupes] + [c for c in groupes if c not in CATEGORIES]
    return [(c, groupes[c]) for c in ordre]


def _champ(t, nom, defaut=None):
    return t.get(nom, defaut) if isinstance(t, dict) else getattr(t, nom, defaut)


def tableaux(an: Analyse) -> list[dict]:
    """Tableaux supplémentaires fournis par le moteur (inventaire, bordereau, checklist…), normalisés."""
    res = []
    for t in getattr(an, "tableaux", None) or []:
        colonnes = list(_champ(t, "colonnes", []) or [])
        lignes = [list(l) if isinstance(l, (list, tuple)) else [l] for l in (_champ(t, "lignes", []) or [])]
        res.append({"titre": str(_champ(t, "titre", "") or f"Tableau {len(res) + 1}"), "colonnes": colonnes,
                    "lignes": lignes})
    return res


def generer_html(an: Analyse, titre: str = "") -> str:
    titre = titre or "Appel d'offres"
    docs = list(an.documents or [])
    pna = sum(len(d.pages_non_analysees) for d in docs)
    cats = _categories(an)
    tabular = tableaux(an)
    h: list[str] = []
    a = h.append
    a("<!DOCTYPE html><html lang='fr'><head><meta charset='utf-8'>"
      "<meta name='viewport' content='width=device-width,initial-scale=1'>"
      f"<title>Rapport analyse - {_e(titre)}</title><style>{CSS}</style></head><body><div class='page'>")

    # ---- en-tête
    a("<header><h1><small>Rapport d'analyse d'appel d'offres</small>" + _e(titre) + "</h1><div class='meta'>")
    meta = [f"Analyse du <b>{_e(an.date_analyse or dt.datetime.now().strftime('%d/%m/%Y %H:%M'))}</b>",
            f"<b>{len(docs)}</b> document(s) lu(s)", f"<b>{an.nb_phrases}</b> phrases",
            f"<b>{len(an.resultats)}</b> résultats",
            f"<b>{pna}</b> page(s) non analysée(s)"]
    if getattr(an, "langue", ""):
        meta.append(f"Langue : <b>{_e(an.langue)}</b>")
    a(" &nbsp;·&nbsp; ".join(meta) + "</div>")
    a("<div class='avert'>Analyse automatique par règles, sans IA : à valider en lisant les extraits.</div>")
    liens = ["<a href='#resume'>Résumé</a>", "<a href='#alertes'>Alertes</a>", "<a href='#fiche'>Fiche du marché</a>"]
    liens += [f"<a href='#{_ancre(i)}'>{_e(c)}</a>" for i, (c, _) in enumerate(cats)]
    if tabular:
        liens.append("<a href='#tableaux'>Tableaux</a>")
    liens += ["<a href='#questions'>Questions</a>", "<a href='#email'>E-mail</a>", "<a href='#documents'>Documents</a>"]
    a("<nav>" + "".join(liens) + "</nav></header>")

    # ---- résumé décisionnel : « faut-il répondre ? » en 20 lignes max
    if getattr(an, "resume", None):
        a("<h2 id='resume'>Résumé décisionnel <span class='nb'>(faut-il répondre ?)</span></h2>")
        if getattr(an, "resume_texte", None):
            a("<div class='texte-resume'>" + "".join(f"<p><b>{_e(t)}.</b> {_e(p)}</p>" for t, p in an.resume_texte) + "</div>")
        a("<table class='resume'>")
        for rub, txt, sig in an.resume:
            a(f"<tr class='{_e(sig)}'><td class='rub'>{_e(rub)}</td><td>{_e(txt)}</td></tr>")
        a("</table>")

    # ---- alertes
    a(f"<h2 id='alertes'>Alertes <span class='nb'>({len(an.alertes)})</span></h2>")
    if an.alertes:
        a("<ul class='alertes'>")
        for niv, txt in an.alertes:
            a(f"<li class='{NIVEAU_CLASSE.get(niv, 'info')}'><span class='niv'>{_e(niv)}</span>{_e(txt)}</li>")
        a("</ul>")
    else:
        a("<p class='vide'>Aucune alerte.</p>")

    # ---- fiche du marché
    a("<h2 id='fiche'>Fiche du marché</h2>")
    trouves = [s for s in an.synthese if s[2] != "NON TROUVÉ"]
    absents = [s for s in an.synthese if s[2] == "NON TROUVÉ"]
    if trouves:
        a("<table><thead><tr><th>Rubrique</th><th>Valeur</th><th>Statut</th><th>Source</th></tr></thead><tbody>")
        for rub, val, st, src in trouves:
            a(f"<tr><td class='rub'>{_e(rub)}</td><td>{_e(val)}</td><td>{_badge(st, STATUT_CLASSE)}</td>"
              f"<td class='src'>{_e(src)}</td></tr>")
        a("</tbody></table>")
    if absents:
        a("<div class='nontrouve'><b class='meta'>Non trouvé dans les documents : </b>"
          + "".join(f"<span>{_e(s[0])}</span>" for s in absents) + "</div>")
    if not an.synthese:
        a("<p class='vide'>Aucune rubrique.</p>")

    # ---- catégories
    for i, (cat, rs) in enumerate(cats):
        a(f"<h2 id='{_ancre(i)}'>{_e(cat)} <span class='nb'>({len(rs)})</span></h2>")
        a("<table><thead><tr><th>Élément</th><th>Valeur</th><th>Statut</th><th>Niveau</th><th>Source</th>"
          "<th>Extrait</th><th>Remarque</th></tr></thead><tbody>")
        for r in rs:
            src = " — ".join(x for x in (getattr(r, "fichier", ""), getattr(r, "localisation", "")) if x)
            ext = getattr(r, "extrait", "")
            ext_html = f"<details><summary>voir</summary><pre>{_e(ext)}</pre></details>" if ext else ""
            rem = getattr(r, "remarque", "")
            note = getattr(r, "note", "")
            if note:
                rem = (rem + "\n" if rem else "") + "Ma note : " + note
            a(f"<tr><td class='rub'>{_e(r.element)}</td><td>{_e(r.valeur)}</td>"
              f"<td>{_badge(r.statut, STATUT_CLASSE)}</td><td>{_badge(r.niveau, NIVEAU_CLASSE)}</td>"
              f"<td class='src'>{_e(src)}</td><td>{ext_html}</td><td class='rem'>{_e(rem)}</td></tr>")
        a("</tbody></table>")

    # ---- tableaux supplémentaires
    if tabular:
        a("<h2 id='tableaux'>Tableaux</h2>")
        for t in tabular:
            a(f"<h3>{_e(t['titre'])}</h3>")
            if not t["lignes"]:
                a("<p class='vide'>Aucune ligne.</p>")
                continue
            a("<table>")
            if t["colonnes"]:
                a("<thead><tr>" + "".join(f"<th>{_e(c)}</th>" for c in t["colonnes"]) + "</tr></thead>")
            a("<tbody>")
            for l in t["lignes"]:
                a("<tr>" + "".join(f"<td>{_e(v)}</td>" for v in l) + "</tr>")
            a("</tbody></table>")

    # ---- questions
    a(f"<h2 id='questions'>Questions au client <span class='nb'>({len(an.questions)})</span></h2>")
    if an.questions:
        a("<table><thead><tr><th>Priorité</th><th>Question proposée</th><th>Raison</th><th>Source</th>"
          "<th>Risque sans réponse</th></tr></thead><tbody>")
        for q in an.questions:
            a(f"<tr><td>{_badge(q.priorite, NIVEAU_CLASSE)}</td><td>{_e(q.question)}</td><td>{_e(q.raison)}</td>"
              f"<td class='src'>{_e(q.source)}</td><td class='rem'>{_e(q.risque)}</td></tr>")
        a("</tbody></table>")
    else:
        a("<p class='vide'>Aucune question.</p>")

    # ---- e-mail
    a("<h2 id='email'>E-mail des questions</h2>"
      "<p class='meta'>Sélectionnez le texte (Ctrl+A dans le cadre, puis Ctrl+C) et collez-le dans Outlook. "
      "Relisez avant envoi.</p>")
    a(f"<pre class='mail'>{_e(email_questions(an))}</pre>")

    # ---- documents
    a(f"<h2 id='documents'>Documents lus <span class='nb'>({len(docs)})</span></h2>")
    a("<table><thead><tr><th>Fichier</th><th>Pages / blocs</th><th>Statut</th><th>Pages non analysées</th>"
      "</tr></thead><tbody>")
    for d in docs:
        nonl = ", ".join(p.label for p in d.pages_non_analysees)
        statut = d.statut + (f" (doublon de {d.doublon_de})" if getattr(d, "doublon_de", "") else "")
        a(f"<tr><td>{_e(d.nom)}</td><td>{d.nb_pages}</td><td>{_e(statut)}</td><td class='src'>{_e(nonl)}</td></tr>")
    a("</tbody></table>")
    a("<footer>Généré hors ligne par l'Analyseur d'appels d'offres ascenseurs — aucune donnée n'a quitté "
      "l'ordinateur.</footer></div></body></html>")
    return "\n".join(h)


def exporter_html(an: Analyse, chemin: str | Path, titre: str = "") -> None:
    Path(chemin).write_text(generer_html(an, titre), encoding="utf-8")
