# Historique : rent

> Une entrée par mission terminée, la plus récente en premier. Le détail vit dans le code et `regle.md`.

## État en cours

| Sujet | État | Qui |
|---|---|---|
| Édition navigateur (tout dans le navigateur, sans serveur) | **commencée le 23/11** sur `browser-edition` (dossier `C:\Workspace\rent-browser`) : moteur TypeScript, 5 connecteurs portés (identiques au Python sur les pages enregistrées), preuve qui lit les 5 plateformes depuis Chromium et Firefox 160 | **l'utilisateur** : faire tourner la preuve une journée dans son Firefox (`proof/README.md`), puis donner l'export |
| Q11 : Saint-Denis jamais cherché sur PAP | trouvé le 23/11 (PAP le nomme « Saint-Denis (93) ») ; pas corrigé | **l'utilisateur** : dire s'il faut corriger `main` (redémarrage du backend) |
| Appli mobile (Android + iPhone) | **commencée le 23/11** sur `mobile-edition` (dossier `C:\Workspace\rent-mobile`) : appli Capacitor, premier écran = un passage du moteur sur le téléphone ; outils Android installés sur ce PC | **l'utilisateur** : dire quel téléphone il a pour l'essayer (Android : installer l'APK) ; Q12, Q13 |
| Documents vivants suivis par git | **fait le 23/11** : retirés du `.gitignore`, commit sur `main` (local) ; arrivés sur GitHub avec les deux branches | **l'utilisateur** : dire s'il faut pousser `main` |
| Annonces ratées / sources rouges / « database is locked » | **codé le 21/11** (surveillance, `regle.md` §3) ; backend **redémarré** ; vérifié en réel : hors ligne repris en 1 min, PAP + communes, 1 requête par refus | rien à recharger (pas d'extension modifiée) |
| PC en veille après 2 h, même sur secteur | cause n°1 des annonces ratées (rien ne tourne pendant la veille) | **l'utilisateur** : « Mettre en veille après : Jamais » sur secteur, capot ouvert (ou héberger) |
| Leboncoin refusé par DataDome (21/11, 20:11 → 23:10) | **réglé le 21/11** : rent = l'appli iPhone, sans cookie renvoyé ; 3 passages de suite OK toutes les 3 min | rien ; si un refus revient malgré tout : repasser à 5 min dans Sources |
| Intervalle Leboncoin | réglé par l'utilisateur : 3 min le 21/11, 10 min le 22/11 (défaut 5 min) | - |
| Leboncoin ne cherchait plus dans Paris (12 → 22/11, seulement 17e et 18e) | **corrigé le 22/11 au soir** : Paris + communes par code postal, sans cercle ; contrôle de couverture ; backend redémarré, vérifié : 14 arrondissements sur 17 dès le premier passage | rien |
| Rattrapage Leboncoin (141 annonces, 4 jours) | importé en silence ; 8 mises en file par erreur par le rattrapage Auto, retenues avant envoi : l'utilisateur en a envoyé 5 à la main, retiré 3 ; bug corrigé (une annonce importée en silence n'est jamais envoyée par Auto) | **l'utilisateur** : le reste est dans Feed > Matches (Q9) |
| Annonces ratées (audit du 22/11) | **corrigé le 22/11** : chaque passage relit jusqu'au dernier passage complet ; La Carte des Colocs par lots de 30 | rien |
| Q9 : 19 studios PAP + 3 chambres + 13 « 3 room » rattrapés en silence | dans le fil, rien d'envoyé | **l'utilisateur** : les regarder dans Feed > Matches, envoyer à la main ceux qui plaisent |
| Versions courtes des modèles (PAP limite à 1 000 caractères) | **codé le 18/11**, extension **0.2.6** ; « Appartement : seul » a sa version « 1000 » (le texte de 977 caractères), le brouillon 229 l'a prise | **l'utilisateur** : recharger l'extension (0.2.6) dans `about:debugging` |
| 3 candidatures PAP « incertaines » à 1 419 caractères (6, 152, 164) | PAP les a presque sûrement refusées ; chaque tiroir propose « Envoyer la version “1000” » (228 renvoyée ainsi le 18/11 : envoyée, confirmée) | **l'utilisateur** : décider, une par une (10 et 12/11 : peut-être retirées) |
| Modèle « Colocation : une chambre » (1 419 caractères) | pas de version courte : sur PAP, rien ne partirait (échec « trop long », rien d'envoyé) | l'utilisateur, s'il veut candidater en colocation sur PAP |
| Vérification des réponses (onglets d'arrière-plan) | réglable depuis le 18/11 : Off / 15 min / 30 min / 1 h / 3 h | l'utilisateur, dans Settings si besoin |
| Liaison des conversations La Carte des Colocs (0/43 reliées, interface en anglais) | codé en 0.2.4 (liaison par les chiffres), scan demandé | **l'utilisateur** : recharger l'extension (maintenant 0.2.5) dans `about:debugging` |
| Source PAP bloquée (page de défi Cloudflare prise pour un 429) | corrigé le 13/11, backend redémarré | **l'utilisateur** : vérifier dans Sources que PAP repasse au vert |
| PAP refuse Firefox (cookies trop gros) | codé en 0.2.5 : l'extension détecte et répare | **l'utilisateur** : recharger l'extension, ouvrir `pap.fr` |
| Conversations Leboncoin | 20/47 reliées, 8 vraies réponses (conv. 15, 23, 46, 54, 61, 65, 79, 81) | vérifier le reste après le scan 0.2.4 |
| Q1 conversations commencées hors de rent, Q2 réponse auto par défaut | à trancher (`regle.md` §10) | l'utilisateur |
| Auto par recherche, exclusions, secteurs, lieux, score en 3 parties, préférences | **codé le 13/11** (backend + dashboard), 82 tests ; base sauvegardée ; serveurs de l'utilisateur arrêtés au moment de la livraison | **l'utilisateur** : lancer `start.ps1`, vérifier ses deux recherches (Q7), ajouter ses lieux |
| Q6 durée des sous-locations La Carte des Colocs, Q7 réarmer les deux recherches | à trancher (`regle.md` §10) | l'utilisateur |
| Clé PRIM (trajets réels, bus de nuit) | pas de clé : les transports sont des estimations à vol d'oiseau (ignorent les lignes directes) ; positions réparées le 18/11 | **l'utilisateur** : créer une clé gratuite sur prim.iledefrance-mobilites.fr, la coller dans Settings |
| Lieu « centre paris » | réglé sur « après le dernier métro », 4 fois par semaine : compté en bus de nuit | l'utilisateur : vérifier que c'est voulu (sinon « soirée ») |
| Les 2 recherches sont en Auto sur 5 plateformes, 100/jour, anti-arnaque désactivé | signalé le 12/11 ; depuis le 13/11 elles n'envoient plus sous 60, ni les sous-locations, ni ce qui est « à vérifier » | l'utilisateur |
| Dépôt GitHub | **créé le 22/11** : `AbdoKujo/rent`, privé ; **23/11 : `browser-edition` et `mobile-edition` poussées** ; `main` sur GitHub = le commit du 22/11 (le 2e commit, documents vivants, est local, mais présent dans l'historique des deux branches) | **l'utilisateur** : dire s'il faut pousser `main` |
| Trois dossiers, un par branche | `C:\Workspace\rent` = `main` (le vrai rent), `rent-browser` = `browser-edition`, `rent-mobile` = `mobile-edition` (worktrees git d'un même dépôt) | rien |
| Production (extension publiée, mise en ligne, PostgreSQL…) | mis de côté (`regle_production.md`) | plus tard |
| Appli mobile, édition open source, bot Telegram | versions futures décidées, non commencées ; mobile : alertes ntfy d'abord, appli native plus tard sur le même moteur (23/11) | plus tard |

---

## 23/11/2026

### Pousser les deux branches, trois dossiers, tester l'édition navigateur
- **Demande** : « push the new two brunch in github », garder trois dossiers de rent en local pour tester facilement,
  et « tell me how can I test the browser edition ».
- **Fait** : les trois dossiers existaient déjà (worktrees : `rent` = `main`, `rent-browser`, `rent-mobile`) ; règle de
  travail notée dans `persona.md` (ne jamais changer de branche dans un dossier ; Python des autres branches = le `.venv`
  de `rent`). Preuve essayée dans le vrai Firefox du PC (160.0.1, module temporaire, profil neuf jeté ensuite) : les 5
  plateformes répondent (Crous 0, Lokaviz 6, PAP 150, La Carte des Colocs 172, Leboncoin 140 au premier passage), 29
  requêtes à 200, aucun refus, Lokaviz et Leboncoin par l'onglet du site. `proof/README.md` : commande du plan corrigée
  (elle pointait vers un script du bloc-notes de Claude) et chemins vers le `.venv` de `rent`. Documents committés sur
  les deux branches, puis `browser-edition` et `mobile-edition` poussées sur GitHub.
- **État** : `main` non poussé (1 commit d'avance, local) ; ses documents vivants modifiés, non committés.
- **Tests** : moteur 8/8, `tsc` OK, `web-ext lint` 0 erreur ; Firefox : un passage, chiffres selon le journal de la
  preuve, pas comparés aux sites cette fois (la comparaison du 23/11 dans Chromium reste valable).
- **Règles** : §1 (la preuve dans Firefox).

### Appli mobile : la branche et le premier écran
- **Demande** : « start other brunch of mobile version » ; une version qui marche sur Android et iPhone ; installer les
  outils Android sur ce PC : oui.
- **Fait** : branche `mobile-edition` partie de `browser-edition` (dossier `C:\Workspace\rent-mobile`) ; JDK 21 (Microsoft
  OpenJDK, zip vérifié) et SDK Android (plateforme 36, build-tools 36, platform-tools ; sans émulateur) dans le dossier de
  l'utilisateur, sans droits administrateur ; `mobile/` : appli Capacitor 8.6 (Vite + TypeScript), projets `android/` et
  `ios/`, `src/env.ts` (le moteur sur un téléphone : requêtes natives, cookies partagés, stockage Preferences),
  `src/main.ts` (un passage du moteur à la demande, résultats par plateforme et par requête, lecture seule).
- **État** : voir la ligne « Appli mobile » ci-dessus ; commit sur `mobile-edition`, poussé le 23/11.
- **Règles** : §1 (appli mobile, le moteur ne change que sur `browser-edition`), §10 (Q12, Q13), §11.

### Édition navigateur : le moteur et la preuve
- **Demande** : « lets do webapp and the mobile app for later, go ahead and start ».
- **Fait** (branche `browser-edition`, dossier `C:\Workspace\rent-browser`, le rent de `main` n'est pas touché) :
  - `engine/` : le moteur en TypeScript, sans API de navigateur (`Env` : requêtes, stockage, temps, onglets) ; les 5
    connecteurs (Crous, Lokaviz, PAP, La Carte des Colocs, Leboncoin : recherche, profondeur de lecture, lieux PAP et
    Leboncoin), l'analyse HTML sans DOM (`node-html-parser`, `textOf` = `get_text` de BeautifulSoup), `crawl.ts` (un
    passage : connus, `caught_up`, répartition par code postal) ; 8 tests : chaque analyseur donne exactement ce que donne
    le Python sur les pages enregistrées des plateformes (`test/expected`, écrit par `make_expected.py`).
  - `proof/` : une extension en lecture seule qui lance le moteur toutes les 10 min avec le vrai plan de crawl
    (`make_plan.py`, depuis une COPIE de `rent.db`), une page de résultats, les scripts Chromium (`run_proof.py`,
    `compare_sites.py`, `diag_*.py`).
  - Mesuré dans Chromium depuis ce PC : les 5 plateformes répondent, mêmes nombres que le rent Python ; Lokaviz et
    Leboncoin seulement depuis un onglet de leur site (cookie Anubis partitionné, cookie DataDome SameSite=Lax), d'où la
    règle « onglet du site » (`regle.md` §1) ; comparé aux sites de PAP, Lokaviz et La Carte des Colocs.
  - Trouvé : Saint-Denis jamais cherché sur PAP (Q11).
- **État** : commit local sur `browser-edition`, rien de poussé ; extension de preuve 0.1.3 (non publiée).
- **Tests** : `engine` : 8 vitest, `tsc` propre ; `web-ext lint` : 0 erreur ; 3 passages réels dans Chromium.
- **Règles** : §1, §10 (Q10 tranchée, Q11), §11.

### Édition navigateur (discussion) et documents vivants dans git
- **Demande** : une autre branche pour que d'autres utilisent rent au moindre coût : dashboard hébergé (Vercel),
  extension téléchargeable, plus de backend Python, base dans le navigateur ; suivre les fichiers `.md` dans git ;
  est-ce possible sur mobile ?
- **Fait** : analyse (≈ 7 300 lignes de logique Python à réécrire en TypeScript ; ce qui ne peut pas tourner dans un
  navigateur : l'e-mail ; limites : revue des stores, navigateur ouvert, deux navigateurs = deux moteurs, désinstaller =
  tout perdre ; mobile : Q10) ; décisions notées ; `.gitignore` : les 5 documents ne sont plus ignorés ; commit sur
  `main` (sinon passer de la branche à `main` les effacerait du disque) ; branche `browser-edition` créée.
- **État** : pas de code de l'édition navigateur ; commits locaux, rien de poussé.
- **Règles** : §1, §10 (Q10), §11.

## 22/11/2026

### Dépôt GitHub privé
- **Demande** : créer le dépôt GitHub (privé), compléter le `.gitignore`, pousser sur la branche `main`.
- **Fait** : `.gitignore` complété (tous les `.env` sauf `.env.example`, `*.db`, clés, `leboncoin_device.json`, caches,
  `*.tsbuildinfo`, `*.xpi`, logs, éditeurs, `.claude/settings.local.json`) ; recherche de clés d'API, jetons et données
  personnelles dans les fichiers à envoyer : rien trouvé ; branche `master` renommée `main`, un commit, dépôt
  `https://github.com/AbdoKujo/rent` créé en privé et poussé.
- **État** : vérifié sur GitHub : privé, branche par défaut `main`, 155 fichiers, aucun des documents locaux ni
  `backend/data/` ; rien d'autre de modifié.

### Corriger ma façon de raisonner (persona)
- **Demande** : corriger `persona.md` pour ne plus refaire, en général, les erreurs de raisonnement qui ont mené aux
  annonces ratées et aux 8 candidatures mises en file par erreur ; mettre à jour ce qu'il faut (`CLAUDE.md`).
- **Fait** : `persona.md` : nouvelle section « How I Think » (11 leçons tirées des erreurs réelles : vérifier contre
  une source indépendante, « pas d'erreur » n'est pas « ça marche », interroger toutes les dimensions de la requête,
  absence de preuve, prouver une garantie par un test sur tous les chemins, qui d'autre lit ce que j'écris,
  pré-vol sur une copie puis surveiller, valider sur les vraies données de chaque plateforme, échouer vers le coût
  plutôt que la perte, dire comment je sais, lire l'horloge) ; **règle 20** (« Acting on the real system ») ; étapes
  de mission et définition de « terminé » complétées. `CLAUDE.md` : rappel de ces règles à chaque mission.
- **État** : documents locaux (non suivis par git) ; pas de code.
- **Règles** : aucune règle produit nouvelle (la règle générale « un passage ok ne prouve pas qu'on a tout vu » est
  déjà dans `regle.md` §2).

### Leboncoin : « rien de nouveau depuis 24 h » alors que des annonces existent
- **Demande** : la dernière annonce Leboncoin vue datait de ~24 h alors que beaucoup de nouvelles annonces dans les
  critères des recherches en Auto existent ; chercher à la main sur 24 h, comparer, corriger.
- **Mesuré** : la recherche de rent = Paris + deux **cercles** de 3 km (Saint-Ouen, Clichy). Leboncoin ignore Paris dès
  qu'un cercle est présent (Paris + cercles = cercles seuls = 105 annonces ; Paris seul 368 ; Paris + communes par code
  postal 394). Depuis le 12/11, **aucune annonce de Paris hors 17e et 18e** stockée. Audit 24 h (lieux comme le site) :
  coloc 14 sur Leboncoin, 7 jamais vues dont **4 dans les critères** ; studio 39, 33 jamais vues dont **15 dans les
  critères**. L'audit du matin réutilisait les lieux de rent : même angle mort, « 0 ratée » était faux.
- **Fait** : `leboncoin.places` (Paris + communes par code postal dans une requête, cercle dans une requête à part ;
  zone dessinée = arrondissements et communes qu'elle couvre, ex. Charenton-le-Pont pour « Zone 1 ») ; contrôle de
  **couverture** (`ConnectorRun.coverage`, `worker.coverage_gap` : Sources « Only part of Paris » + notification par jour).
  Rattrapage (backend arrêté, sauvegarde `data/rent-backup-20261122-lbc-paris.db`) : 4 jours, **141 annonces importées en
  silence** (19 coloc, 37 studio, 8 « 3 room » dans le fil). **Incident** : 30 s après le redémarrage, le rattrapage Auto
  (fenêtre 24 h) a mis en file 8 de ces annonces (seule une annonce sans date comptait comme ancienne) ; retenues avant
  tout envoi (brouillons manuels) ; l'utilisateur en a envoyé 5 et retiré 3. Corrigé : `armed_for` refuse toute annonce
  importée en silence (sauf cochée à l'armement), aussi sur le chemin « matched ». Couverture calculée sur les codes
  postaux stockés (La Carte des Colocs n'en donne pas dans sa recherche : faux 1/17 corrigé avant toute alerte).
- **Résultat réel** : premier passage : Leboncoin 105 annonces de 14 arrondissements sur 17 (2 avant), 47 nouvelles,
  6 envoyées par Auto (dernières 3 h, normal) ; La Carte des Colocs 12/17 ; aucune fausse alerte.
- **État** : non commité ; extension inchangée (0.2.6) ; backend redémarré.
- **Tests** : 132 OK (lieux Leboncoin, zones, cercles à part, couverture, annonce silencieuse jamais envoyée), ruff F OK, tsc OK.
- **Règles** : `regle.md` §2 (« un passage ok ne prouve pas qu'on a tout vu »), §3 (« Chercher partout où on a
  demandé », « Couverture », cas de figure), Q9 (§10).

### Audit des deux recherches en Auto : ce que rent a vs ce qui existe
- **Demande** : comparer, pour les recherches en Auto, ce que rent a avec ce qui existe vraiment ; des annonces dans
  les critères manquent ; corriger pour ne jamais rien rater.
- **Mesuré** (audit : chaque plateforme lue avec le budget de chaque recherche sur 4 jours, comparée à la base ; les
  annonces jamais vues évaluées sur une copie) : Leboncoin 105/105 stockées ; Lokaviz, Crous complets ; **PAP 54 jamais
  stockées sur 98, dont 21 studios qui passent « studio max 1000 »** (Leboncoin « complet » : faux, l'audit reprenait les
  lieux de rent, voir l'entrée ci-dessus) ; **La Carte des Colocs 40 jamais stockées, dont 3
  chambres qui passent**. Causes : PAP trie par date de (re)publication (« Publié le » = republication) et des
  annonces anciennes republiées remplissent le haut : un studio publié le 21/11 était en page 4 ; la règle du 21/11
  (« lire tant que la page est surtout nouvelle ») s'arrêtait page 1 car les republiées sont connues. La Carte des
  Colocs : rent ne lisait que les 30 premières (660 à Paris, ~10 h) ; la nuit (PC en veille 15 h) était perdue. Les
  refus de la base (budget, secteurs, zones, sous-locations, type) : conformes aux règles.
- **Fait** : `caught_up_at` (dernier passage complet) ; Leboncoin et La Carte des Colocs relisent jusqu'à sa date − 3 h
  (date de remontée / de publication) ; PAP jusqu'à retrouver 3 annonces de suite de sa liste précédente
  (`data/pap_order.json`) ; La Carte des Colocs par lots de 30 (`offset`, trouvé dans le JS du site) ; page profonde en
  échec = pas à jour. Rattrapage unique (backend arrêté, sauvegarde `data/rent-backup-20261122-catchup.db`) : liste PAP
  entière + 4 jours de La Carte des Colocs, **193 annonces jamais vues importées en silence** : 19 studios (s3),
  3 chambres (s2), 13 pour « 3 room appartement » (s5) dans le fil, **rien envoyé** (Q9).
- **Résultat réel** : backend redémarré, les 5 sources OK et « à jour » ; PAP 2 pages, Leboncoin 1, La Carte des Colocs
  1 lot par ville.
- **État** : non commité ; extension inchangée (0.2.6).
- **Tests** : 127 tests OK (`tests/test_crawl.py` : republiées en haut, dates, lots, passage incomplet), ruff F OK.
- **Règles** : `regle.md` §3 (« Lire jusqu'à là où on s'était arrêté », cas « annonces rattrapées »), Q9 (§10).

## 21/11/2026

### Leboncoin toujours refusé (« fix this problem »)
- **Demande** : la carte Leboncoin de Sources : « blocked · 6 failure(s) in a row », DataDome.
- **Mesuré** (une requête à la fois, 2 min entre deux, réponse de DataDome gardée) : verdict « t=it » (page de
  vérification JavaScript), pas un bannissement (la page d'accueil répond 200). L'identité de `lbc` (empreinte
  Firefox / Tor de bureau + nom de l'appli Android + visite du site) : refusée à chaque fois. La même recherche en
  « iPhone avec l'appli » : 200. Puis : la 2e requête d'une même session, qui renvoie le cookie `datadome` reçu
  juste avant, est refusée (200 puis 403) ; deux sessions sans cookie : 200, 200. Après un refus, tout est refusé
  ~1-2 min (mon propre essai trop proche l'a montré). `lbc` 1.2.0 ne change rien à ce sujet.
- **Fait** : `PhoneClient` (iPhone + appli, identifiant gardé dans `data/leboncoin_device.json`, nouveau après un
  refus, jamais de visite du site, cookies vidés avant chaque requête, aucun nouvel essai de `lbc`).
- **Résultat réel** : passage avancé à maintenant (seule écriture dans la vraie base : `next_run_at`) → OK, 70
  annonces, 7 nouvelles (plus 4 gardées du passage à moitié refusé juste avant), puis 2 passages OK de suite à 3 min ; un
  studio 13 m² 600 € (75018), classé 80, **envoyé en Auto** par l'extension (candidature 278).
- **État** : non commité ; backend **redémarré** deux fois ; extension inchangée (0.2.6).
- **Tests** : 120 tests OK (3 nouveaux dans `tests/test_crawl.py`), ruff F OK.
- **Règles** : `regle.md` §3 (Leboncoin : l'iPhone sans cookie) ; Q8 retirée (l'utilisateur a mis 3 min).

### Leboncoin bloqué, sources rouges, « database is locked », annonces jamais trouvées (PAP, Leboncoin)
- **Demande** : erreurs « database is locked » dans le backend, Leboncoin (et parfois les autres) bloqué surtout
  quand internet ou le PC était coupé (« on envoie trop de requêtes à la fois ? ») ; des annonces qui correspondent
  aux deux recherches en Auto, vues à la main sur PAP et Leboncoin, jamais récupérées.
- **Mesuré** :
  - « database is locked » : pas les plateformes. Le dashboard rouvert envoie ~20 requêtes d'un coup ; après 10 min
    d'absence, chacune voulait noter « session vue » ; sous SQLite une lecture qui devient écriture échoue aussitôt
    si quelqu'un a écrit entre-temps → 3 réponses 500. Même piège pour `/ext/poll` (un GET qui écrit).
  - Le PC dort après 2 h, même sur secteur (16:38 → 20:08, puis 21:28 → 22:45) : rien ne tourne. Au réveil, toutes
    les sources échouent en DNS (Wi-Fi qui décroche, journaux Windows), puis attendaient jusqu'à 1 h.
  - Un seul vrai blocage : Leboncoin (DataDome) au premier « Check now » après le réveil ; la bibliothèque `lbc`
    réessaie 5 fois sans pause (~12 requêtes en 3 s). Avant, 5 min sans souci toute la journée.
  - PAP : la recherche « colocation » demandait tous les types : 26 des 30 premières cartes = parkings et bureaux ;
    Saint-Ouen et Clichy jamais cherchés sur PAP. Pages 3 à 6 de la recherche appartements : rien de nouveau (ordre
    du plus récent ; **conclusion fausse, corrigée le 22/11** : l'ordre suit la republication, les nouvelles peuvent
    être en page 4). Leboncoin : la page 1 (35 annonces) couvre ~1 jour de locations, 2 de colocations.
- **Fait** : écriture « session vue » à part (jamais une erreur) ; `@writes` pour les GET qui écrivent (poll) ;
  `lbc` sans nouvel essai, session gardée ; état « offline » (essai chaque minute, pas d'alerte) ; « Check now »
  refusé pendant un refus anti-bot ; lecture des pages suivantes tant qu'elles sont surtout nouvelles ; PAP une
  seule recherche « appartement » (Paris + communes, identifiants PAP gardés dans `data/geo/pap_places.json`),
  « divers » (caves, box) n'est plus un appartement ; délai max par requête ; alertes e-mail ouvertes une par une ;
  page Sources : explication en clair, bouton bloqué pendant un refus, tirets longs retirés (`ago`, `until`, `euro`).
- **Résultat réel** (après redémarrage) : au réveil de 22:45, les 5 sources « offline » puis reprises 1 min après ;
  PAP : 1 requête au lieu de 4, une annonce de Saint-Ouen vue pour la première fois, puis un studio 18 m² 845 €
  (75011) trouvé, classé 62 et **envoyé en Auto** par l'extension (version « 1000 ») ; Leboncoin toujours refusé,
  mais en 1 requête, prochain essai dans 1 h.
- **État** : non commité ; backend **redémarré** ; dashboard en rechargement à chaud ; extension inchangée (0.2.6).
- **Tests** : 118 tests OK (13 nouveaux, `tests/test_crawl.py`), ruff F OK, `tsc` OK ; page Sources vue en largeur
  bureau et téléphone sur une copie des données (états « offline » et « blocked »), copie supprimée ensuite.
- **Règles** : `regle.md` §3 « Surveillance des plateformes », Q8 (§10) ; `regle_production.md` (crawl depuis un
  serveur).

## 18/11/2026

### Baisser « Auto from score » ne s'enregistrait pas
- **Demande** : baisser le score minimum Auto d'une recherche ne s'enregistre pas ; le monter, si.
- **Mesuré** (copie de la vraie base, Playwright) : baisser élargit l'Auto, donc le serveur demande une confirmation
  (règle du 13/11) et la page ouvre la fenêtre « Let this search send by itself? »… mais dans le tiroir d'édition, en
  haut, hors de vue quand on enregistre depuis le bas (l'animation du tiroir sert de cadre aux boîtes `fixed`). Rien ne
  semblait se passer. Monter le minimum ne demande rien : enregistré tout de suite. Second cas plus rare : le contrôle
  avant d'enregistrer ignorait les doublons, l'enregistrement les comptait ; seuls des doublons ajoutés = refus
  (409) sans fenêtre.
- **Fait** : la fenêtre s'ouvre au milieu de l'écran (portail), avec un titre qui dit ce qui se passe quand l'Auto est
  déjà actif (« Let Auto send more by itself? », bouton « Save ») ; le contrôle compte les doublons comme
  l'enregistrement ; un 409 ouvre la fenêtre au lieu d'un message d'erreur.
- **État** : non commité ; backend **redémarré** ; dashboard en rechargement à chaud.
- **Tests** : 105 tests OK (1 nouveau, `tests/test_auto_confirm.py`), ruff F OK, `tsc` OK ; essayé en largeur bureau
  et téléphone sur une copie des données (monter : enregistré aussitôt ; baisser : fenêtre visible, rien d'enregistré
  avant de confirmer, enregistré après) ; copie supprimée ensuite.
- **Règles** : `regle.md` §3 (l'Auto élargi demande confirmation), inchangé.

### Trajets faux : la position du logement était inventée
- **Demande** : le trajet de l'annonce 1025 (brouillon 234) semble faux : « 12 min avec un seul métro » sur une carte.
- **Mesuré** : PAP ne donne que « Paris 8E (75008) » ; le géocodeur avait répondu « Rue Daru » et rent l'avait pris pour
  la rue du logement, alors que le texte dit « Métro Villiers » (1 km plus loin, et la page PAP centre sa carte sur
  Villiers). Même erreur sur 52 annonces PAP : une seule rue au hasard par arrondissement. En plus, sans clé PRIM les
  transports sont une estimation à vol d'oiseau, qui ignore les lignes directes.
- **Fait** : géocodage refusé quand l'adresse ne nomme aucune rue ou quand la réponse est une autre rue ; une annonce
  connue seulement par son quartier va à la station que son texte nomme (PAP, Leboncoin, La Carte des Colocs) ;
  réparation unique au démarrage (`backfill_geo_v1`) : 140 annonces (39 PAP à leur station, les autres en « zone »
  ou à leur station), trajets recalculés, recherches re-classées en silence (aucune recherche réarmée).
- **Résultat sur 1025** : à Villiers ; centre paris de jour 23 min (25 avant), après le dernier métro 34 (36), fac Paris 8
  42 (45) ; score 59 (57). L'utilisateur avait déjà envoyé 234 lui-même (version « 1000 »).
- **État** : non commité ; sauvegarde `backend/data/rent-backup-20261118-geo.db` ; backend **redémarré** (pid 21980).
  Aucune extension modifiée (toujours 0.2.6).
- **Tests** : 104 tests OK (5 nouveaux, `tests/test_geo.py`), ruff F OK ; essai complet sur une copie de la vraie base
  avant de l'appliquer.
- **Règles** : `regle.md` §3 (où est le logement).

### Pourquoi le brouillon « à envoyer » ne part pas
- **Demande** : vérifier pourquoi la candidature en brouillon (« To send ») n'est pas mise en file.
- **Mesuré** (lecture seule) : un seul brouillon, 234 (PAP, 12 m² à 950 €, 8e). Sa recherche « studio max 1000 » est en
  Auto, mais le score est 57, sous le minimum Auto de la recherche (60) : `auto_block` le garde en brouillon, le
  rattrapage aussi (règle du 13/11). Tout le reste passerait (`policy_check` OK : envoi actif, extension 0.2.6 en
  ligne, version « 1000 » prête, 997 / 1 000). Score : prix 58 (950 € pour 1 000, 5 % sous le budget), trajets 51
  (10 h 08 par semaine), +2 particulier. À noter : 79 €/m² et ~298 € au-dessus du loyer légal (encadrement : 576 € HC).
- **État** : rien changé. Les envois PAP réels avec la version « 1000 » sont confirmés (228, 229, 230).
- **Règles** : `regle.md` §3 (Auto à partir d'un score minimum), inchangé.

### Versions courtes des modèles (construit)
- **Demande** : « go ahead and do all the changes at once ».
- **Fait** : backend (`apply/versions.py` : limites connues et apprises, poids d'un texte, meilleure version ;
  `Template.versions`, `Application.version` ; brouillon, Auto, rattrapage, résultat de l'extension, réponses, IA
  informée de la limite, « Raccourcir avec l'IA », statistiques par version, renvoi des refus « trop long »,
  « Envoyer la version courte » pour les incertaines) ; extension **0.2.6** (limite de la boîte, compteur, relecture,
  refus « trop long » → version suivante sur la même page, réponses, PAP « Propriétaire contacté le ») ; dashboard
  (page Modèles, tiroir de candidature, compteur dans Messages, pastille « too long ») ; noms des modèles de départ sans
  tiret long.
- **Données réelles** (sauvegarde `backend/data/rent-backup-20261118-versions.db`) : colonnes ajoutées au redémarrage ;
  « Appartement : seul » a la version « 1000 » (le texte de 977 caractères accepté par PAP, 997 en comptant les sauts de
  ligne) ; brouillon 229 passé à cette version ; candidatures 225 et 226 comptées sous elle. Rien n'a été envoyé ni mis
  en file.
- **État** : non commité. Backend de l'utilisateur **redémarré** (pid 7316). **L'utilisateur** : recharger l'extension
  en 0.2.6 (`about:debugging` → Recharger) ; décider des 4 incertaines.
- **Tests** : 99 tests backend OK (11 nouveaux, `tests/test_versions.py`), ruff F OK, `tsc` OK, `node --check` et
  `web-ext lint` (0 erreur) ; la vraie extension dans Chromium contre un faux PAP fait d'après la vraie page (limite
  1 000 → version 1000 ; refus « trop long » → version 600 sur la même page ; boîte de 300 → rien d'envoyé) et un faux
  fil Leboncoin (réponse trop longue → rien d'envoyé) ; dashboard essayé en largeur bureau et téléphone.
  **Vérifié ensuite sur le vrai PAP** (extension 0.2.6) : 228 (renvoyée par l'utilisateur), 229 et 230 « Message sent (your
  “1000” version, 997 characters) ». **Non vérifié** : « Raccourcir avec l'IA » avec un vrai fournisseur IA (IA simulée).
- **Règles** : `regle.md` §4 (passées en [codé]) ; `regle_production.md` (limites apprises partagées).

### Versions courtes des modèles (discussion)
- **Demande** : sur PAP le message est limité ; garder le même modèle en version compacte, que l'applier utilise
  directement sur les plateformes connues, ou quand l'envoi bute sur la limite. Puis : plusieurs versions (ex. 1 000 et
  600), plateforme facultative, l'applier choisit la mieux adaptée ; et « penser avec moi de façon créative ».
- **Mesuré** (lecture seule) : boîte de PAP limitée à 1 000 caractères, son serveur répond « Ce message est trop
  long. » ; modèles de l'utilisateur à 1 419 ; sur PAP 4 envois à 1 419 → 4 « incertains », 2 envois raccourcis à la
  main (977) → 2 confirmés ; Leboncoin (71) et La Carte des Colocs (48) passent à 1 419 ; PAP compte un saut de ligne 2.
- **Décidé** (5 sujets) : choix avant l'envoi, jamais après un échec inconnu ; plusieurs versions, à la main ou
  proposées par l'IA ; limite trouvée par la boîte, le compteur, la relecture, la limite apprise ; texte modifié à la
  main jamais remplacé ; même contrôle pour les réponses ; refus explicite « trop long » → version suivante ; les 4 PAP
  incertaines : bouton par candidature ; réponses par version sur la page Modèles ; toutes les surfaces.
- **État** : discussion close ; `persona.md` : nouvelle règle « penser de façon créative avec moi ». Construit dans la
  mission suivante.
- **Règles** : `regle.md` §4.

### Vérification des réponses réglable (on peut la couper)
- **Demande** : « make checking for respond configurable via setting (we can turn it off if we want) ».
- **Fait** : réglage `reply_check_minutes` (Off, 15 min, 30 min par défaut, 1 h, 3 h) dans Settings → Replies & visits.
  Il règle les fils relus et les boîtes de réception parcourues par l'extension en arrière-plan ; Off = aucun onglet.
  Les réponses écrites partent toujours, un fil ouvert par l'utilisateur est toujours lu, les réponses par e-mail
  arrivent toujours. La page Messages dit quand c'est coupé. Aucun changement d'extension (le serveur ne donne
  simplement plus de tâches).
- **État** : non commité. Backend de l'utilisateur **redémarré**, dashboard en rechargement à chaud. Extension
  inchangée (0.2.5).
- **Tests** : 88 tests backend OK (1 nouveau), ruff F OK, `tsc` OK ; Settings et Messages essayés au navigateur
  (Playwright, 8001 / 5174) en largeur bureau et téléphone. **Non vérifié** : avec la vraie extension sur une nuit.
- **Règles** : `regle.md` §6.

## 13/11/2026

### PAP en panne côté serveur : « blocked, HTTP 429 (Cloudflare?) »
- **Demande** : la source PAP est « down », 6 échecs de suite, dernier succès 8 h avant.
- **Mesuré** (requêtes en lecture seule) : ce 429 n'est pas une limite de débit mais la page de défi de Cloudflare
  (« Just a moment... », `cf-mitigated: challenge`), servie à environ 1 requête sur 5, surtout à l'empreinte Chrome,
  même après une heure de silence. Garder les cookies ou passer par l'accueil ne change rien ; la même requête avec
  l'empreinte Firefox ou Safari passe aussitôt. Un crawl fait 4 requêtes et une seule page de défi l'annulait.
- **Fait** : `browser_get` essaie Firefox, puis Safari, puis Chrome quand la réponse est une page de défi (un vrai 429
  n'est jamais réessayé) ; une page 2 refusée garde la page 1 ; pause entre deux pages ; message d'erreur exact ;
  après un refus, nouvel essai au bout de 10 minutes (deux fois) au lieu d'une heure.
- **État** : non commité. Backend de l'utilisateur **redémarré** avec le nouveau code. Prochain passage PAP prévu à
  23 h 07 UTC, ou tout de suite avec « Run » dans Sources.
- **Tests** : 87 tests backend OK (5 nouveaux, `tests/test_connectors.py`), ruff F OK, 5 crawls réels sur 5 réussis.
  **Non vérifié** : le passage planifié dans le vrai worker (pas encore eu lieu), la tenue sur plusieurs jours.

### PAP refuse Firefox : « Size of a request header field exceeds server limit »
- **Demande** : PAP répond « Bad Request » dans Firefox, mais marche en navigation privée et dans un autre navigateur.
  Puis : « build in the extension that define the problem and also fix it ».
- **Mesuré** (copie du `cookies.sqlite` de Firefox, noms et tailles seulement) : 19 cookies PAP, environ 8 145 octets,
  dont `a_ete_contacte` 4 079 (la liste des annonces contactées) et `contact_annonceur[message]` 1 540. Ce sont donc
  les candidatures envoyées sur PAP qui font grossir les cookies jusqu'à la limite du serveur.
- **Fait** : extension **0.2.5**, permission `cookies`. Avant d'ouvrir une page, rent allège les cookies proches de la
  limite ; sur une page refusée (aussi quand l'utilisateur navigue), il retire les plus gros, prévient, recharge ;
  second refus : tout retirer ; ensuite il s'arrête et explique. Aucun changement backend ni dashboard.
- **État** : non commité. **L'utilisateur** : recharger l'extension en 0.2.5 dans `about:debugging`, puis ouvrir
  `pap.fr` (la réparation se fait seule).
- **Tests** : `node --check` OK, `web-ext lint` 0 erreur, parcours complet dans Chromium avec la vraie extension et un
  faux PAP qui refuse comme Apache (réparation, allègement préventif, arrêt sans boucle, page normale intacte, autre
  site intact). **Non vérifié** : dans Firefox même, et sur le vrai PAP.
- **Règles** : `regle.md` §5.

### Auto par recherche, exclusions, secteurs, trajets, score, préférences
- **Demande** : « build them all at once » après la revue du 12/11.
- **Fait** : backend (`pipeline/signals.py`, `pipeline/prefs.py`, `matching.py` et `commute.py` réécrits, secteurs
  dans `areas.py`, armement dans `api/profiles.py` et `applier.py`, cache de trajets, réglages `identity` / `travel`
  / `preferences`) ; dashboard (éditeur de recherche avec choix obligatoire, aperçu et confirmation de l'Auto,
  secteurs, « I want » / « I don't want », duplication ; onglet **My preferences** dans Dossier avec les lieux ;
  détail du score, « to verify », temps de trajet par semaine ; vue **Nearly** ; indicateur « Auto on » dans l'en-tête).
- **Mesuré sur une copie de la vraie base** : 37 sous-locations masquées par recherche, scores étalés de 40 à 100,
  annonces à 1 €, 10 €, 120 € désormais « à vérifier » au lieu de partir en Auto.
- **État** : non commité. Extension inchangée (0.2.4, rien à recharger). Base sauvegardée dans
  `backend/data/rent-backup-before-preferences-20261113.db`. Le backend et le dashboard de l'utilisateur n'étaient
  pas lancés : la migration se fera à son prochain démarrage (vérifiée sur la copie).
- **Tests** : 82 tests backend OK, ruff F OK, `tsc` OK, parcours complet au navigateur (Playwright) sur 8001 / 5174,
  largeur téléphone sans débordement. **Non vérifié** : vrais trajets PRIM (pas de clé), un envoi réel.
- **Règles** : `regle.md` §3, §4, §10.

## 12/11/2026

### Revue produit : Auto par recherche, exclusions, trajets, préférences, secteurs
- **Demande** : revoir les parcours recherche et dossier, développer cinq idées (Auto par recherche, critères voulus
  et exclus, meilleur score avec les trajets réels, préférences partagées, zones à budget), sans coder.
- **Fait** : lecture du code et de la base (lecture seule), filtres de La Carte des Colocs relevés sur sa page de
  recherche, propositions et plan en 5 étapes. Constats mesurés notés dans `regle.md` §3.
- **État** : aucun code, aucune donnée modifiée. Trois questions à trancher (Q3, Q4, Q5).
- **Règles** : `regle.md` §3 (propositions), §10.

### persona.md et documents vivants
- **Demande** : créer un `persona.md` sur le modèle du prompt Koalitick, adapté à rent, utilisé à partir de maintenant.
- **Fait** : `persona.md` (identité, documents vivants, domaine, état du code, règles dures, conventions, façon de
  travailler, pièges), `CLAUDE.md` qui le charge, `regle.md`, `regle_production.md`, `historique.md`, tous ignorés par git.
- **État** : non commité.
- **Règles** : `regle.md` §2 (une remarque vaut pour toutes les surfaces, pas de tiret long), §10, §11.

### Réponses La Carte des Colocs : liaison par les chiffres (extension 0.2.4)
- **Demande** : « still only one is there » : les réponses reçues n'apparaissaient pas toutes dans Messages.
- **Fait** : l'interface de La Carte des Colocs de l'utilisateur est en anglais, nos titres en français → liaison par
  surface, pièces et loyer (`facts_of` / `same_listing` côté serveur, `factsOf` / `sameListing` / `bestApplication`
  dans l'extension), loyer lu sur la fiche (`.thumb_rent`), conversations apprises sans loyer rouvertes une fois,
  le serveur revérifie l'annonce proposée par l'extension.
- **État** : extension 0.2.4, serveur redémarré, scan demandé. L'utilisateur doit recharger l'extension.
- **Tests** : 71 tests backend OK, ruff F OK.
- **Règles** : `regle.md` §6.

## 11/11/2026 – 12/11/2026

### Réponses introuvables dans l'app (extension 0.2.0 → 0.2.3)
- **Demande** : des personnes ont répondu (dont une avant que la fonctionnalité existe) mais rien dans l'app ; puis
  « pourquoi une seule réponse ? ».
- **Fait** : parcours de la boîte de réception des plateformes ; Leboncoin : ouverture directe de chaque
  conversation, liste chargée en défilant ; chaque trouvaille enregistrée tout de suite (`thread_link_found`),
  `task_alive` pour les longs parcours, délai de 90 s depuis le dernier progrès ; attente du chargement complet du
  fil avant lecture ; côté des bulles Leboncoin (`justify-end` / `justify-start`) ; journal d'activité
  `data/debug/ext-log.jsonl` et plans de page sans texte ; écritures SQLite en `BEGIN IMMEDIATE` (résultats perdus
  sur « database is locked »).
- **État** : Leboncoin 20/47 reliées, 8 vraies réponses ; La Carte des Colocs 0 (réglé le 12/11).
- **Règles** : `regle.md` §5, §6.

### Collecte des réponses, messages automatiques des plateformes
- **Demande** : comment les réponses sont collectées ? Toutes les candidatures envoyées doivent être vérifiées ; les
  messages automatiques de Leboncoin (carte du vendeur) ne sont pas des réponses. Boîte La Carte des Colocs :
  `/inbox/`.
- **Fait** : filtre des messages de plateforme (`is_platform_notice`), refus de nos propres messages comme
  réponse, couverture 45 jours, synchronisation par lots de 8.
- **Règles** : `regle.md` §2, §6.

### Détails de l'annonce dans une candidature
- **Demande** : voir les détails de l'annonce dans `/applications?open`.
- **Fait** : onglets **Candidature** / **Détails de l'annonce** (`?tab=listing`), `ListingBody` partagé avec le fil.
- **Règles** : `regle.md` §4.

### Tous les filtres de recherche, file d'attente par plateforme
- **Demande** : tous les filtres possibles (pas seulement meublé et budget) ; une file d'attente par plateforme au lieu
  d'une file globale.
- **Fait** : `pipeline/criteria.py` (31 équipements exiger / souhaiter / éviter, argent, type, étage, DPE, bail,
  genre), `CriteriaEditor` ; une file par plateforme, pause de 30 à 75 s entre deux envois sur la même plateforme.
- **Règles** : `regle.md` §3, §4.

### Déjà contacté hors de l'app
- **Demande** : avant d'envoyer, vérifier si le logement a déjà été contacté à la main hors de l'app.
- **Fait** : résultat `already_contacted` (marqué envoyé sans rien envoyer) ; `policy_check` bloque si une
  conversation existe déjà pour l'annonce.
- **Règles** : `regle.md` §4.

## 10/11/2026

### Messages : réponses, IA, réponse automatique jusqu'à la visite
- **Demande** : traiter les réponses ; ne les montrer que si l'autre a répondu ; répondre à la main, avec l'IA, ou
  automatiquement jusqu'à obtenir une visite.
- **Fait** : `Conversation` / `ConversationMessage`, page Messages, suggestions IA, réponse automatique (`ai/reply.py`)
  avec passage de main, réponses e-mail (IMAP / SMTP).
- **Règles** : `regle.md` §6.

### Envoi automatique : statut, sans IA, rattrapage 6 h
- **Demande** : le statut restait sur « envoi » après un envoi ou un test ; pouvoir lancer l'Auto sans IA ni contrôle
  anti-arnaque ; rattraper les annonces non contactées quand l'envoi était en pause ou l'Auto pas encore activé.
- **Fait** : résultats de l'extension enregistrés (jamais perdus), explication en direct, réglages anti-arnaque et
  attente IA, rattrapage `auto_apply_catchup_hours` = 6.
- **Règles** : `regle.md` §4.

### Hébergé multi-utilisateur et extension
- **Demande** : le navigateur robot rafraîchissait la page et n'utilisait pas les identifiants ; captcha ? ; login et
  inscription pour héberger l'app pour d'autres, sécurisée.
- **Fait** : comptes (scrypt, sessions, CSRF, jetons), isolation par utilisateur, PostgreSQL, Admin, édition locale,
  extension MV3 (Chrome + Firefox) qui envoie depuis le navigateur de l'utilisateur, Docker (Postgres, API, worker,
  Caddy), `extension.md`. Sauvegarde : `backend/data/rent.db.backup-before-multiuser-2026-11-10.db`.
- **Règles** : `regle.md` §1, §2, §5, §9.

### Carte et filtres
- **Demande** : tous les filtres, une vue carte (adresse ou zone), couches métro / RER / tram / Vélib, choix des zones
  d'une alerte sur la carte.
- **Fait** : MapLibre (`map/*`), `/geo/*`, `AreaPicker`, filtres dans l'URL du fil.
- **Règles** : `regle.md` §3, §8.

### IA gratuite
- **Demande** : utiliser Grok et les modèles gratuits qui ont une API.
- **Fait** : fournisseurs Grok, Groq, Gemini, OpenRouter, Cerebras, Mistral, Ollama, Claude ; chaîne avec repli.
- **Règles** : `regle.md` §1.

## 09/11/2026

### Construction de rent
- **Demande** : un outil qui trouve les logements à Paris (Crous, Lokaviz, Leboncoin, PAP, La Carte des Colocs), avec
  sa propre interface et une API ; bot Telegram plus tard.
- **Fait** : backend FastAPI (connecteurs, notation, alertes, candidatures), dashboard React (design « plaque de
  Paris »), lecture des alertes e-mail des plateformes.
- **Règles** : `regle.md` §1, §3, §7.
