// Service worker : met l'application en cache pour l'utiliser hors ligne. Version : e5bb121cca3d
const CACHE = "analyseur-ao-e5bb121cca3d";
const FICHIERS = ["./", "index.html", "manifest.webmanifest", "icones/icone-192.png", "icones/icone-512.png", "icones/icone-512-maskable.png", "lib/pdf.min.js", "lib/pdf.worker.min.js", "lib/mammoth.browser.min.js", "lib/xlsx.full.min.js"];
self.addEventListener("install", e => { e.waitUntil(caches.open(CACHE).then(c => c.addAll(FICHIERS))); self.skipWaiting(); });
self.addEventListener("activate", e => {
  e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== CACHE).map(k => caches.delete(k)))));
  self.clients.claim();
});
// page (navigation) : RÉSEAU D'ABORD pour toujours avoir la dernière version, le cache seulement hors ligne ;
// bibliothèques et icônes : cache d'abord
self.addEventListener("fetch", e => {
  if (e.request.method !== "GET") return;
  if (e.request.mode === "navigate" || new URL(e.request.url).pathname.endsWith("/index.html")) {
    e.respondWith(fetch(e.request, { cache: "no-cache" }).then(r => {
      const copie = r.clone(); caches.open(CACHE).then(c => c.put("index.html", copie)); return r;
    }).catch(() => caches.match("index.html")));
    return;
  }
  e.respondWith(caches.match(e.request, { ignoreSearch: true }).then(r => r || fetch(e.request)));
});
