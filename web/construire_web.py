# -*- coding: utf-8 -*-
"""Construit les deux versions web à partir du gabarit + moteur.js + regles.yaml :

- web/index.html : page unique (bibliothèques depuis cdnjs) — artefact Claude.
- site/          : application installable (PWA) 100 % hors ligne — publiée sur GitHub Pages.
                   Bibliothèques locales dans site/lib/, service worker, manifeste, icônes.

Usage : python web/construire_web.py
"""
import hashlib
import json
from pathlib import Path

import pymupdf
import yaml

ICI = Path(__file__).resolve().parent
RACINE = ICI.parent
SITE = RACINE / "site"
CDN = "https://cdnjs.cloudflare.com/ajax/libs/"
LIBS = {
    CDN + "pdf.js/3.11.174/pdf.min.js": "lib/pdf.min.js",
    CDN + "pdf.js/3.11.174/pdf.worker.min.js": "lib/pdf.worker.min.js",
    CDN + "mammoth/1.6.0/mammoth.browser.min.js": "lib/mammoth.browser.min.js",
    CDN + "xlsx/0.18.5/xlsx.full.min.js": "lib/xlsx.full.min.js",
}
NOM = "Analyseur d'appels d'offres ascenseurs"
COUL_FOND, COUL_THEME = "#ffe3dc", "#990f3d"

PWA_HEAD = f"""<link rel="manifest" href="manifest.webmanifest">
<meta name="theme-color" content="{COUL_THEME}">
<link rel="icon" type="image/png" sizes="192x192" href="icones/icone-192.png">
<link rel="apple-touch-icon" href="icones/icone-192.png">"""

PWA_SCRIPT = """<script>
{
  // Application installable : fonctionne hors ligne après la première ouverture.
  // nouvelle version publiée : le nouveau service worker prend la main → recharger une fois la page
  if ("serviceWorker" in navigator) {
    const avait = !!navigator.serviceWorker.controller;
    let recharge = false;
    navigator.serviceWorker.addEventListener("controllerchange", () => { if (avait && !recharge) { recharge = true; location.reload(); } });
    navigator.serviceWorker.register("sw.js", { updateViaCache: "none" }).then(r => r.update()).catch(() => {});
  }
  const bh = document.querySelector("#bh");
  if (bh) {
    bh.textContent = "Installer l'application sur cet ordinateur"; bh.hidden = true;
    let invite = null;
    window.addEventListener("beforeinstallprompt", e => { e.preventDefault(); invite = e; bh.hidden = false; });
    bh.replaceWith(bh.cloneNode(true));
    const b = document.querySelector("#bh");
    b.addEventListener("click", async () => { if (!invite) return; invite.prompt(); await invite.userChoice; invite = null; b.hidden = true; });
    window.addEventListener("appinstalled", () => { b.hidden = true; });
  }
}
</script>"""


def page(gabarit: str, regles: dict, moteur: str, pwa: bool) -> str:
    js_regles = json.dumps(regles, ensure_ascii=False).replace("<", "\\u003c")
    p = gabarit.replace("/*__REGLES__*/null", js_regles).replace("/*__MOTEUR__*/", moteur)
    if pwa:
        for url, local in LIBS.items():
            p = p.replace(url, local)
        p = p.replace("<!--PWA_HEAD-->", PWA_HEAD).replace("<!--PWA_SCRIPT-->", PWA_SCRIPT)
        p = p.replace("<title>Analyseur d'appels d'offres</title>", f"<title>{NOM}</title>")
        # pas de polices Google : 100 % hors ligne (police système de secours)
        p = "\n".join(l for l in p.split("\n") if "fonts.googleapis" not in l and "fonts.gstatic" not in l)
    else:
        p = p.replace("<!--PWA_HEAD-->", "").replace("<!--PWA_SCRIPT-->", "")
    assert "/*__" not in p and "<!--PWA_" not in p
    return p


def icone(taille: int, chemin: Path, marge: float = 0.0) -> None:
    """Icône dessinée (aucune image externe) : cabine d'ascenseur + flèches, sur fond bordeaux."""
    doc = pymupdf.open()
    pg = doc.new_page(width=taille, height=taille)
    rouge, blanc, rose = (0.6, 0.06, 0.24), (1, 1, 1), (1, 0.89, 0.86)
    pg.draw_rect(pg.rect, color=None, fill=rouge)
    m = taille * (0.18 + marge)
    cab = pymupdf.Rect(m, m, taille - m, taille - m)
    pg.draw_rect(cab, color=blanc, fill=None, width=taille * 0.045)
    milieu = taille / 2
    pg.draw_line((milieu, cab.y0), (milieu, cab.y1), color=blanc, width=taille * 0.03)
    h = cab.height
    for x0 in (cab.x0 + cab.width * 0.14, milieu + cab.width * 0.14):
        w = cab.width * 0.22
        pg.draw_polyline([(x0, cab.y0 + h * 0.42), (x0 + w / 2, cab.y0 + h * 0.22), (x0 + w, cab.y0 + h * 0.42)],
                         color=None, fill=rose, closePath=True)
        pg.draw_polyline([(x0, cab.y0 + h * 0.58), (x0 + w / 2, cab.y0 + h * 0.78), (x0 + w, cab.y0 + h * 0.58)],
                         color=None, fill=blanc, closePath=True)
    pg.get_pixmap().save(chemin)
    doc.close()


def main():
    regles = yaml.safe_load((RACINE / "tender_analyzer" / "regles.yaml").read_text(encoding="utf-8"))
    gabarit = (ICI / "template.html").read_text(encoding="utf-8")
    moteur = (ICI / "moteur.js").read_text(encoding="utf-8")

    artefact = page(gabarit, regles, moteur, pwa=False)
    (ICI / "index.html").write_text(artefact, encoding="utf-8")

    SITE.mkdir(exist_ok=True)
    (SITE / "icones").mkdir(exist_ok=True)
    for local in LIBS.values():
        if not (SITE / local).exists():
            raise SystemExit(f"Bibliothèque manquante : site/{local} (voir README, section « Construire »)")
    appli = page(gabarit, regles, moteur, pwa=True)
    (SITE / "index.html").write_text(appli, encoding="utf-8")
    icone(192, SITE / "icones" / "icone-192.png")
    icone(512, SITE / "icones" / "icone-512.png")
    icone(512, SITE / "icones" / "icone-512-maskable.png", marge=0.08)
    manifeste = {
        "name": NOM, "short_name": "Analyseur AO", "lang": "fr",
        "description": "Analyse hors ligne, par règles et sans IA, des appels d'offres ascenseurs "
                       "(modernisation, remplacement, contrat de maintenance).",
        "start_url": "./", "scope": "./", "display": "standalone",
        "background_color": COUL_FOND, "theme_color": COUL_THEME,
        "icons": [
            {"src": "icones/icone-192.png", "sizes": "192x192", "type": "image/png"},
            {"src": "icones/icone-512.png", "sizes": "512x512", "type": "image/png"},
            {"src": "icones/icone-512-maskable.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
        ],
    }
    (SITE / "manifest.webmanifest").write_text(json.dumps(manifeste, ensure_ascii=False, indent=2), encoding="utf-8")
    fichiers = ["./", "index.html", "manifest.webmanifest", "icones/icone-192.png", "icones/icone-512.png",
                "icones/icone-512-maskable.png", *LIBS.values()]
    empreinte = hashlib.sha256(appli.encode("utf-8")).hexdigest()[:12]
    sw = f"""// Service worker : met l'application en cache pour l'utiliser hors ligne. Version : {empreinte}
const CACHE = "analyseur-ao-{empreinte}";
const FICHIERS = {json.dumps(fichiers)};
self.addEventListener("install", e => {{ e.waitUntil(caches.open(CACHE).then(c => c.addAll(FICHIERS))); self.skipWaiting(); }});
self.addEventListener("activate", e => {{
  e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== CACHE).map(k => caches.delete(k)))));
  self.clients.claim();
}});
// page (navigation) : RÉSEAU D'ABORD pour toujours avoir la dernière version, le cache seulement hors ligne ;
// bibliothèques et icônes : cache d'abord
self.addEventListener("fetch", e => {{
  if (e.request.method !== "GET") return;
  if (e.request.mode === "navigate" || new URL(e.request.url).pathname.endsWith("/index.html")) {{
    e.respondWith(fetch(e.request, {{ cache: "no-cache" }}).then(r => {{
      const copie = r.clone(); caches.open(CACHE).then(c => c.put("index.html", copie)); return r;
    }}).catch(() => caches.match("index.html")));
    return;
  }}
  e.respondWith(caches.match(e.request, {{ ignoreSearch: true }}).then(r => r || fetch(e.request)));
}});
"""
    (SITE / "sw.js").write_text(sw, encoding="utf-8")
    (SITE / ".nojekyll").write_text("", encoding="utf-8")
    print(f"web/index.html : {len(artefact.encode('utf-8')) // 1024} Ko — site/index.html : "
          f"{len(appli.encode('utf-8')) // 1024} Ko — version {empreinte}")


if __name__ == "__main__":
    main()
