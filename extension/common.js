// Shared by the background worker, the content scripts and the popup.
// Loaded with importScripts() (Chrome service worker), the "scripts" list (Firefox) or a <script> tag.

/* eslint-disable no-unused-vars */
var RENT_PLATFORMS = {
  crous: {
    label: "Crous",
    hosts: ["trouverunlogement.lescrous.fr", "messervices.etudiant.gouv.fr"],
    loginUrl: "https://trouverunlogement.lescrous.fr/mse/discovery/connect",
    checkUrl: "https://trouverunlogement.lescrous.fr/mse/discovery/connect",
    homeHost: "trouverunlogement.lescrous.fr",
  },
  lokaviz: {
    label: "Lokaviz",
    hosts: ["www.lokaviz.fr", "lokaviz.fr", "messervices.etudiant.gouv.fr"],
    loginUrl: "https://www.lokaviz.fr/mse/discovery/connect?redirect=/",
    checkUrl: "https://www.lokaviz.fr/mse/discovery/connect?redirect=/",
    homeHost: "www.lokaviz.fr",
  },
  leboncoin: {
    label: "Leboncoin",
    hosts: ["www.leboncoin.fr", "auth.leboncoin.fr", "leboncoin.fr"],
    loginUrl: "https://www.leboncoin.fr/compte/part/mes-annonces",
    checkUrl: "https://www.leboncoin.fr/compte/part/mes-annonces",
    homeHost: "www.leboncoin.fr",
  },
  pap: {
    label: "PAP",
    hosts: ["www.pap.fr", "pap.fr"],
    loginUrl: "https://www.pap.fr/connexion",
    checkUrl: "https://www.pap.fr/connexion",
    homeHost: "www.pap.fr",
  },
  lacartedescolocs: {
    label: "La Carte des Colocs",
    hosts: ["www.lacartedescolocs.fr", "lacartedescolocs.fr"],
    loginUrl: "https://www.lacartedescolocs.fr/users/sign_in",
    checkUrl: "https://www.lacartedescolocs.fr/users/sign_in",
    homeHost: "www.lacartedescolocs.fr",
  },
};

var RENT_PLATFORM_ORIGINS = [
  "*://*.leboncoin.fr/*", "*://*.pap.fr/*", "*://*.lacartedescolocs.fr/*", "*://*.lokaviz.fr/*",
  "*://*.lescrous.fr/*", "*://*.etudiant.gouv.fr/*",
];

/** Which platform does this hostname belong to? (MSE login pages are shared by Crous and Lokaviz.) */
function rentPlatformOf(hostname) {
  for (const [name, p] of Object.entries(RENT_PLATFORMS)) {
    if (p.homeHost === hostname || (p.hosts.includes(hostname) && hostname !== "messervices.etudiant.gouv.fr")) return name;
  }
  return hostname.endsWith("etudiant.gouv.fr") ? "mse" : null;
}

/** Is this hostname one of the rental sites (any of their subdomains)? */
var RENT_PLATFORM_DOMAINS = RENT_PLATFORM_ORIGINS.map((o) => o.replace("*://*.", "").replace("/*", ""));
function rentIsPlatformHost(hostname) {
  return RENT_PLATFORM_DOMAINS.some((d) => hostname === d || hostname.endsWith(`.${d}`));
}

/** "http://localhost:5173" ->"http://localhost/*" (match patterns can't carry a port in Firefox). */
function rentOriginPattern(url) {
  try { const u = new URL(url); return `${u.protocol}//${u.hostname}/*`; } catch (_) { return null; }
}

var RENT_VERSION = "0.2.6";
