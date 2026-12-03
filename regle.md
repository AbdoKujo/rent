# Règles produit : rent

> Toutes les règles décidées avec l'utilisateur, par thème. Statuts : **[codé]** dans le code · **[décidé]**
> validé, pas encore codé · **[proposé]** suggéré, en attente de l'utilisateur · **[à trancher]** question ouverte.
> Dates au format jj/mm (2026). Le statut avance quand il change (`[décidé]` → `[codé]`).

## Sommaire
1. [Stratégie et éditions](#1-stratégie-et-éditions)
2. [Règles générales](#2-règles-générales)
3. [Recherches et filtres](#3-recherches-et-filtres)
4. [Candidatures et envoi automatique](#4-candidatures-et-envoi-automatique)
5. [L'extension](#5-lextension)
6. [Messages et réponses](#6-messages-et-réponses)
7. [Alertes et notifications](#7-alertes-et-notifications)
8. [Carte](#8-carte)
9. [Comptes et réglages](#9-comptes-et-réglages)
10. [Questions ouvertes](#10-questions-ouvertes)
11. [Journal des décisions](#11-journal-des-décisions)

---

## 1. Stratégie et éditions

- **[codé] 09/11** rent a sa **propre interface** (dashboard web). Tout passe par une **API** : le dashboard, plus tard
  le bot Telegram et l'appli mobile utilisent la même API.
- **[codé] 09/11** Plateformes : **Crous, Lokaviz, Leboncoin, PAP, La Carte des Colocs**. On s'inspire de l'open
  source existant quand il y en a (ex. la bibliothèque `lbc` pour Leboncoin).
- **[codé] 09/11** Les alertes e-mail que les plateformes envoient déjà (PAP, Leboncoin) sont utilisées ; Crous et
  Lokaviz n'en ont pas : rent les surveille lui-même.
- **[codé] 10/11** IA : Grok + les modèles gratuits qui ont une API (Groq, Gemini, OpenRouter, Cerebras, Mistral,
  Ollama ; Claude possible). Chaîne de fournisseurs avec repli. L'IA est optionnelle partout.
- **[codé] 10/11** App **hébergée multi-utilisateur** (inscription, connexion, PostgreSQL), sécurisée : chacun ne voit
  que ses données. Le premier compte devient admin et reprend les données existantes.
- **[codé] 10/11** Le `.env` ne contient que les réglages de l'application ; chaque utilisateur règle le reste
  **dans l'app** (Réglages, Dossier, Recherches).
- **[codé] 10/11** Une **édition locale** (`RENT_MODE=local`, sans login, un seul utilisateur) reste dans le même code.
- **[décidé] 10/11** Versions futures, à la demande de l'utilisateur : **appli mobile** (même API) et **édition open
  source locale**. Le bot **Telegram** aussi, plus tard (09/11).
- **[décidé] 23/11** **Édition navigateur**, pour que d'autres utilisent rent au moindre coût : tout tourne dans le
  navigateur de chaque utilisateur, **sans backend Python ni serveur** ; la base est le stockage du navigateur ; le
  **dashboard est hébergé sur Vercel** (fichiers statiques) ; l'extension se télécharge. Construite sur la branche
  **`browser-edition`** ; la version Python de `main` reste telle quelle.
- **[décidé] 23/11** Édition navigateur **sans e-mail** (ni lecture IMAP, ni envoi SMTP) : les notifications viennent de
  l'extension. Conséquence : les réponses que PAP et Lokaviz envoient par e-mail, et les alertes e-mail des
  plateformes, ne sont pas suivies par rent (l'utilisateur les lit dans sa boîte).
- **[décidé] 23/11** Le **moteur** (crawl, correspondances, score, alertes, envoi, réponses) tourne dans
  **l'extension** (son fond, réveillé toutes les quelques minutes), pas dans l'onglet du dashboard : les alertes doivent
  partir dashboard fermé. Le dashboard parle à l'extension au lieu de l'API (un seul fichier : `src/api.ts`). Le cœur du
  moteur en TypeScript sans dépendance au navigateur (requêtes, stockage, notifications, onglets derrière de petites
  interfaces : `engine/src/types.ts` `Env`), pour le réutiliser dans une appli mobile. À réécrire : ≈ 7 300 lignes de
  logique Python. **[codé] 23/11** : les 5 connecteurs (recherche), la profondeur de lecture, le passage de crawl.
- **[décidé] 23/11** **Mobile plus tard** (Q10 tranchée : « lets do webapp and the mobile app for later ») : au départ le
  téléphone reçoit les alertes (ntfy) avec le lien de l'annonce ; plus tard une appli native qui réutilise le même moteur.
- **[décidé] 23/11, plus tard dans la journée** **L'appli mobile commence** (« start other brunch of mobile version ») :
  **une seule appli pour Android et iPhone** (« Mobile version that could work for both »). Choix techniques (Claude,
  non contestés) : **Capacitor** (le même moteur TypeScript, plus tard le même dashboard React), branche
  **`mobile-edition`** partie de `browser-edition` (dossier `C:\Workspace\rent-mobile`). Android se construit sur ce PC
  (JDK 21 et SDK Android installés dans le dossier de l'utilisateur, accepté le 23/11) ; iPhone : le projet existe, sa
  construction demande un Mac (ou un Mac dans le cloud) et un compte Apple développeur (99 $ par an).
- **[proposé] 23/11** **Le moteur ne change que sur `browser-edition`** puis est fusionné dans `mobile-edition` (dans ce
  sens seulement) : un correctif de plateforme ne s'écrit qu'une fois. `regle.md` et `historique.md` sont les mêmes sur
  toutes les branches (copiés après chaque modification) ; `persona.md` décrit le code de sa branche.
- **[codé] 23/11** **Premier écran de l'appli** (`mobile/`) : un passage du moteur à la demande, chaque plateforme une
  fois, avec le vrai plan de crawl, en lecture seule ; requêtes **natives** (pile HTTP d'Android / iOS, pas de règle CORS),
  cookies partagés avec les WebView de l'appli. Pas encore : la WebView cachée d'un site (l'équivalent mobile de
  « l'onglet du site » pour Lokaviz et Leboncoin), le travail en arrière-plan, l'appairage avec le PC.
- **[codé] 23/11** **La preuve** (`proof/`), en lecture seule : une petite extension lit les 5 plateformes avec le vrai
  plan de crawl, toutes les 10 min. Mesuré le 23/11 dans Chromium depuis ce PC : les 5 répondent, mêmes nombres que le
  rent Python (Crous 0, Lokaviz 6, PAP 13, La Carte des Colocs 148, Leboncoin 70) ; comparé au site de chaque
  plateforme : PAP et Lokaviz identiques (PAP fait tourner 3 cartes de sa page 1 à chaque visite), La Carte des Colocs
  identique sur la fenêtre lue ; Leboncoin pas comparable dans un navigateur automatisé (son site y affiche un captcha).
  Aussi dans **Firefox 160** le 23/11 (module temporaire, profil neuf, un passage) : les 5 répondent, 29 requêtes toutes
  à 200, aucun refus ; Lokaviz et Leboncoin depuis l'onglet du site, comme dans Chromium (selon le journal de la preuve,
  pas encore comparé aux sites).
  **[à faire, l'utilisateur]** : une journée dans son Firefox (`proof/README.md`), puis l'export comparé aux sites.
- **[codé] 23/11** Une requête part **du fond de l'extension**, ou **d'un onglet du site** quand le site l'exige :

  | Situation | Ce qu'on fait | Pourquoi |
  |---|---|---|
  | Lokaviz (Anubis) | la requête part d'un onglet lokaviz.fr ouvert en arrière-plan, puis fermé | le laissez-passer d'Anubis est un cookie « partitionné » : envoyé seulement quand la page du dessus est lokaviz.fr (mesuré : envoyé depuis un onglet, pas depuis le fond) |
  | Leboncoin (DataDome) | la recherche part d'un onglet leboncoin.fr (la page elle-même, monde MAIN) | le cookie DataDome est SameSite=Lax : jamais envoyé depuis le fond (refus « t=it »), la même recherche depuis l'onglet répond 200 (mesuré) |
  | PAP, La Carte des Colocs, Crous | depuis le fond, avec l'Origin et le Referer du site (declarativeNetRequest, requêtes sans onglet seulement) | répondent depuis le fond (mesuré) ; un POST de l'extension porterait sinon l'Origin `chrome-extension://` |
  | Un site refuse le fond (page de défi, DataDome, Anubis) | la même requête repart aussitôt d'un onglet du site, et ce site passe en « onglet » pour la suite (retenu) | un mécanisme général plutôt qu'une liste figée : un site qui change n'arrête pas le crawl |
  | L'onglet ne passe pas le défi seul (captcha à résoudre) | à faire : prévenir l'utilisateur, comme pour une candidature (`needs_user`) | seul un humain résout un captcha |

  Ouvert : les onglets d'arrière-plan apparaissent quelques secondes dans la barre d'onglets à chaque passage ; une
  fenêtre réduite dédiée serait plus discrète, à mesurer (une page réduite peut être ralentie).
- **[proposé] 23/11** Limites connues de l'édition navigateur :

  | Situation | Ce qu'on fait | Pourquoi |
  |---|---|---|
  | Une plateforme change sa page | correctif du moteur = nouvelle version de l'extension, revue du store (quelques jours) ; sélecteurs et limites livrés comme données depuis Vercel | les stores interdisent le code chargé à distance |
  | Navigateur fermé, PC en veille | rien ne tourne ; au réveil, chaque passage relit jusqu'au dernier passage complet | pas de serveur |
  | rent installé dans deux navigateurs | deux moteurs qui s'ignorent : risque d'envoyer deux fois, à trancher | chaque navigateur a sa base |
  | L'extension est désinstallée | toute la base est perdue : export / sauvegarde à prévoir | le stockage appartient à l'extension |
- **[décidé] 23/11** **L'édition navigateur part de ma base actuelle** (« I want that rent browser start off my current
  db »), pas de rien. **[codé] 23/11** pour ce que le moteur a déjà (le crawl) : `proof/make_plan.py` écrit `seed.json`
  d'une copie de `rent.db` (la vraie base est seulement lue), `engine/src/seed.ts` l'applique, `proof/prepare.ps1` fait
  tout en une commande et efface la copie. Mesuré le 23/11 dans Firefox 160 : premier passage avec la base = 0 nouvelle
  sur 4 plateformes, 13 sur Leboncoin (12 enregistrées par rent 3 s après la copie, 1 pas encore dans rent) ; sans la
  base : 150 PAP, 172 La Carte des Colocs, 140 Leboncoin « nouvelles ». (« PAP s'arrête à la page 1 » était le défaut
  corrigé le 23/11 au §3, pas une réussite.)

  | Situation | Ce qu'on fait | Pourquoi |
  |---|---|---|
  | Annonces que rent a déjà | pas nouvelles pour le moteur : le même « connu » que le worker (enregistrées ces 90 derniers jours) | sinon le premier passage prend tout pour nouveau |
  | Jusqu'où relire chaque plateforme | jusqu'au dernier passage complet de rent − 3 h (`caught_up_at`, sinon le dernier succès, comme le worker) | le moteur reprend là où rent s'est arrêté, sans trou |
  | PAP (cartes sans date) | les lieux PAP de rent sont repris (`pap_places.json`) ; la liste est lue en entière à chaque passage (§3, 23/11) | plus d'ordre à reprendre |
  | Le navigateur a déjà tourné avant | fusion : les annonces des deux, la date de lecture la plus récente, ce que le navigateur a appris lui-même gagne (ordre, lieux) | ne rien oublier de ce que l'un ou l'autre a vu |
  | Quand la base s'applique | une seule fois par stockage, au début d'un passage ; « Clear » repart de la copie incluse | une copie d'hier ne doit pas écraser ce que le navigateur a lu depuis |
  | Copie ancienne (faite hier) | toujours juste : le premier passage relit plus loin (jusqu'à sa limite de pages) | la préparer juste avant de charger l'extension |
- **[décidé] 23/11** **Arrêter le rent Python et passer la base dans le navigateur** (« let's stop the rent standard
  version, migrate again the db into the browser version into the local browser storage », pour tester le reste ;
  **pas de connexion** dans les éditions navigateur et mobile). Arrêté le 23/11 à 14:38 UTC, file vide (les 7 PAP
  terminées). **Conséquence : plus rien ne cherche, n'alerte ni n'envoie** tant que l'édition navigateur ne le fait
  pas ; relancer `start.ps1` dans `C:\Workspace\rent` remet tout en marche.
- **[codé] 23/11** **Le dashboard de l'édition navigateur, sans connexion, sur la base du navigateur** :
  `tools/export_rent.py` exporte la base (écrite par l'API Python elle-même sur une copie, mode local : mêmes formes
  que ce qu'attend le dashboard ; dossier, conversations et messages compris ; copie effacée) ; le dashboard l'importe
  dans **IndexedDB** (premier écran « Bring your rent into this browser ») ; `src/local/server.ts` répond à tous ses
  appels (mêmes chemins que l'API Python : filtres et tris du fil, carte, modifications d'annonces, de recherches, du
  Dossier, des modèles, des lieux, réglages, lu / non lu). Essayé le 23/11 dans Chromium sur la vraie export : 8
  pages, 0 erreur, aucun écran de connexion, une modification gardée après rechargement.
  **[codé] 23/11 Préparer une candidature** dans le navigateur (« I have tried to prepare message ») : portage de
  `create_draft` (modèle de la recherche ou du type, faits du Dossier, lignes sans valeur retirées, version qui tient
  dans la boîte de la plateforme, documents partagés, Crous = réservation) et du choix de version. **Comparé au rent
  Python sur 40 annonces (5 plateformes, 9 versions courtes PAP) : 40 identiques.** Une seule candidature par
  appartement : redemander rend la même (vérifié : une envoyée, un doublon d'annonce, 365 avant et après). Sans IA,
  comme le rent Python sans fournisseur IA. Envoyer : pas encore.

  | Situation | Ce qu'on fait | Pourquoi |
  |---|---|---|
  | Une fonction qui demande la logique pas encore portée (score d'une recherche modifiée, aperçu, IA, envoi, réponse, appairage, « Check now ») | erreur claire « Not in the browser edition yet: … », rien de simulé | ne jamais faire croire qu'une chose est faite |
  | Une recherche modifiée | gardée telle quelle, les scores restent ceux de l'export | le calcul des correspondances n'est pas encore porté |
  | L'export | un fichier sur ce PC (`rent-browser/local-data/`, ignoré par git) | il contient tout le Dossier et les messages |
  | Importer à nouveau | badge « Browser edition » > Import again : remplace tout | une seule base à la fois |

  **Écart avec la règle « le moteur tourne dans l'extension »** : réglé le 25/11 (ci-dessous).
- **[décidé] 25/11** **L'extension est rent** (« the extension and browser doesn't get connected … it should work
  without the python, and the text in the extension should fit the current version, also in the app ») : la base et
  l'API locale vivent dans l'extension de l'édition navigateur, le dashboard lui parle, **sans appairage**.
  **[codé] 25/11** : extension **0.3.0** « rent browser edition » (`extension/rent-api.js` construit depuis
  `frontend/src/local` par `npm run build:ext`) ; envoi porté (Send, Test run, résultat, annulation, version courte,
  « Send them », états de connexion, notifications dans l'app). Vérifié : 11 tests de l'API (dont 2 qui échouent sans
  leur garde), envoi de bout en bout sur une fausse page PAP dans Chromium (20/20) et dans le Firefox 160 du PC (9/9),
  les deux extensions installées côte à côte ; la vraie export (27,9 Mo) importée en 2 s, 0 tâche d'envoi.

  | Situation | Ce qu'on fait | Pourquoi |
  |---|---|---|
  | Le dashboard parle à rent | par le pont de l'extension (`rent-browser-app` / `rent-browser-ext`), **seulement depuis `http://localhost:5180`** (et 127.0.0.1) ; une autre page de localhost reçoit « This page isn't the rent dashboard » (vérifié) | tout le Dossier et l'envoi sont derrière : aucune autre page locale n'y touche |
  | L'extension de l'édition Python est aussi installée | deux modules séparés (`rent-browser@rent.local` et `rent-apply@rent.local`), messages du pont différents : chacun ne répond qu'à son dashboard (vérifié dans Chromium et Firefox) | le rent Python tourne de nouveau (24/11) et envoie par son extension : charger l'édition navigateur ne doit jamais l'arrêter |
  | Une donnée importée attendait d'être envoyée (`queued`) | arrive en **brouillon**, avec la note « held, nothing sent » ; « en cours » ou « à toi » ailleurs → **incertaine** | l'édition navigateur n'envoie que ce qu'elle a mis en file elle-même (test qui échoue sans la garde) |
  | Données exportées du rent Python il y a plus de 6 h | avertissement à côté de « Send » et sur le badge : « it may have contacted this flat since: check on the platform first, or export again » | deux bases qui s'ignorent : le rent Python a pu contacter le logement depuis l'export |
  | Envoyer | seulement depuis brouillon / approuvée / échouée ; jamais une envoyée, répondue, retirée (le Python laissait passer ces dernières par l'API) ; un test seulement sur un brouillon | une seule candidature par logement, jamais deux fois |
  | Deux demandes au même moment (deux onglets, deux tours) | la prise d'une tâche est atomique : une seule réussit (test qui échoue sans) | ne jamais envoyer deux fois |
  | Le navigateur s'arrête pendant un envoi | « incertaine » après 20 min, jamais relancée | comme le rent Python |
  | Pause (interrupteur rouge) | aucun clic ne part, aucune tâche n'est prise ; un test (sans envoi) reste possible | comme le rent Python |
  | L'ancienne copie de la page (`localhost:5180`, 23/11) | « Move it into the extension » en un clic, puis effacée de la page ; **plus de 6 h** (26/11) : avertissement, le bouton principal est « choisir un fichier », la déplacer demande une confirmation ; importer un fichier efface aussi cette copie | une copie plus ancienne ne doit jamais revenir sur ce que l'extension a fait (un envoi redeviendrait un brouillon) ; le 26/11, 92 envois avaient eu lieu depuis la copie du 23/11 |
  | Exporter le rent Python (`tools/export_rent.py`) | **toutes** les candidatures et conversations, une par une d'après la base (les listes de l'API s'arrêtent à 500 et 300) ; si un nombre du fichier diffère de la base, **aucun fichier** n'est écrit (26/11) | une candidature absente laisserait l'édition navigateur recontacter ce logement ; le 26/11 : 337 conversations, l'ancien export en aurait perdu 37 |
  | Retirer l'extension | toute la base part avec : badge « Browser edition » > **Download a backup** (même format que l'export, réimportable) | le stockage appartient à l'extension |
  | Firefox fermé puis le module temporaire rechargé | la base est gardée (même identifiant de module ; mesuré dans Firefox 160) | - |
  | Pas encore ici | lire les réponses, IA, ntfy, PRIM, e-mail | dit à l'écran, jamais simulé |
- **[codé] 26/11** **L'extension surveille les plateformes** (« crawling problem : Not in the browser edition yet ») :
  extension **0.4.0**. Le plan de crawl est le portage de `build_queries` (comparé au Python sur les 4 recherches de
  l'utilisateur : **identique pour les 5 plateformes**, lieux Leboncoin des zones dessinées compris) ; chaque plateforme
  à son intervalle (page Sources), une à la fois ; « Check now » marche. Mesuré le 26/11 (Chromium, profil jeté, sites
  réels en lecture seule) : Crous 0, Lokaviz 6, Leboncoin 140 (82 nouvelles depuis le dernier passage Python, puis 2),
  La Carte des Colocs 181 puis 159, PAP 95 sur ≈ 190 : 5 pages de défi Cloudflare, passage marqué incomplet ;
  469 candidatures avant et après, 0 tâche d'envoi.

  | Situation | Ce qu'on fait | Pourquoi |
  |---|---|---|
  | Une nouvelle annonce | gardée **sans score** (`extra.unscored`) : dans le fil « Everything », jamais dans Matches, jamais alertée, jamais envoyée par Auto ; barre d'état « N not scored » | le calcul des correspondances n'est pas encore porté : rien de simulé |
  | Une annonce connue qui change (prix, surface, texte...) | mise à jour (historique des prix), et repassée « sans score » | ses scores ont été faits sur les anciennes valeurs |
  | La même date écrite autrement (« …:50Z » / « …:50.287013Z ») | pas un changement | mesuré : 119 annonces « modifiées » pour rien au premier passage |
  | Le même logement sur deux plateformes (mêmes chiffres **et** même texte) | replié sur le premier : une seule candidature pour les deux ; « peut-être » retenu des deux côtés | portage de `dedup.py` (24/11) |
  | Une adresse qui nomme une rue (La Carte des Colocs, PAP, Lokaviz) | **[codé] 26/11 (0.5.1)** cherchée sur data.geopf.fr comme le rent Python (`pre_enrich`) : position et code postal ; « Paris 8E (75008) » n'est jamais cherché ; une réponse qui nomme une rue que l'adresse ne nomme pas est ignorée ; la réponse est gardée (pas redemandée), un échec (hors ligne) est redemandé au passage suivant | sans ça (0.5.0) : 343 annonces La Carte des Colocs sur 349 et 103 PAP sans position, donc trajets, secteurs et « à vérifier » différents du Python |
  | Une annonce connue par son seul quartier qui nomme sa station (« métro Voltaire ») | placée à la station (`place_at_station`), stations de la carte | comme le rent Python (374 annonces Leboncoin le sont) |
  | Contrôle de couverture | les codes postaux enregistrés, comme le rent Python | jamais de fausse alerte |
  | Hors ligne / défi anti-robot / panne | 60 s / ≤ 10 min deux fois / attente croissante jusqu'à 1 h ; « isn't answering » après 3 échecs ; « Check now » refusé pendant un blocage | comme le rent Python |
  | Passage incomplet (une page refusée) | ce qui a été lu est gardé, « lu jusqu'à » ne bouge pas : le passage suivant relit | jamais d'annonce perdue |
  | Premier passage d'une plateforme jamais lue | en silence (`extra.backlog`) | comme le rent Python |

  **Mesuré le 26/11 à 21:42 UTC** (Chromium, mêmes données de départ que le rent Python, sites réels en lecture seule) :
  PAP complet, **387 = 387** annonces du dernier passage Python. **[à vérifier, l'utilisateur]** la même chose dans son
  vrai Firefox (page Sources : PAP ≈ 387, jamais « incomplete »).
- **[codé] 26/11** **Vérifié : l'édition navigateur fait le même travail que le rent Python** (« check if this version
  will work exactly as the standar version »). Comment : (1) **même entrée, mêmes décisions** : les 331 annonces que le
  rent Python a trouvées le 26/11 après l'export, données telles que les plateformes les donnent, passées dans le Python
  (copie de `rent.db` remise à l'heure de l'export : `ingest`, alertes, applier, rattrapage) et dans l'édition navigateur
  (export de la même heure, `recordCrawl`, rattrapage), avec les recherches telles qu'elles sont maintenant (secteurs
  changés à 19:11 UTC) : **identiques** sur les 331 annonces enregistrées, doublons, positions, encadrement, arnaque,
  les **1 324 correspondances** (score, réussite, « presque », « à vérifier », chaque raison), les **42 alertes**, les
  **30 envois Auto + 2 brouillons** (même texte, même version) ; seule différence : « fresh: published less than 1 hour
  ago » sur une annonce, les deux passages ayant eu lieu à 25 min d'écart. Avant le portage du géocodage (0.5.0) :
  278 précisions, 95 positions, 444 raisons, 8 réussites et 5 envois Auto différents. (2) **mêmes annonces trouvées** :
  un passage de l'extension sur les sites réels juste après celui du rent Python, partis des mêmes données : Crous 0 = 0,
  Lokaviz 6 = 6, La Carte des Colocs 152 = 152, PAP 386 identiques + 1 que PAP montre une fois sur deux (vue par le
  Python à 21:24, pas à 21:41), Leboncoin 67 sur 70 identiques : les 3 autres de chaque côté sont d'anciennes annonces
  republiées en bas de la 2e page (le site et l'appli ne les rangent pas pareil), aucune nouvelle ; la nouvelle annonce
  vue par l'extension (3318466319) l'avait aussi été par le Python. **Ce qui reste différent** : lire les réponses et y
  répondre, IA, PRIM, ntfy / webhook / e-mail, IMAP (le rent Python de l'utilisateur n'a ni IA, ni PRIM, ni autre canal
  que l'app) ; Leboncoin lu par le site (un onglet) au lieu de l'appli iPhone.
- **[codé] 27/11** **Branche `master` : la version prête pour l'utilisateur** (« hide then move this project to higher branch
  master… removing/hiding all the unready/not tested things »). Créée depuis `browser-edition` (commit local `5aeae71`, rien
  poussé), dossier `C:\Workspace\rent-master`. Ce qui n'est pas prêt est **caché** (pas supprimé : le code reste, un
  interrupteur par partie dans `frontend/src/features.ts`) et listé dans une rubrique **Bientôt** : Messages (lire et répondre
  sur les plateformes, réponse automatique), le Dossier (documents, garants, lien DossierFacile), l'IA, les canaux de
  notification (ntfy, webhook, e-mail), les intégrations (vrais temps de trajet, boîte mail), les champs dans les messages.
  Restent visibles : le fil, les recherches (+ préférences), les candidatures, le message (+ coordonnées), les plateformes,
  les réglages, et les notifications de ce navigateur et la cloche (elles marchent et disent pourquoi Auto retient).

  | Demande | Ce qu'on fait | Pourquoi |
  |---|---|---|
  | « useful for all France » | **[codé]** une ville partout en France (geo.api.gouv.fr, par nom ou code postal) ; Leboncoin : la région de chaque département (enum de `lbc`) ; La Carte des Colocs : la région dans l'adresse de la ville (vérifié sur le site pour 4 régions) ; PAP : une ville nommée par son département (« Lyon (69) », règle de Q11) ; Crous : une boîte par région des zones ; une recherche hors de Paris ne lit plus jamais Paris ; adresses (lieux, annonces) cherchées dans toute la France | Lokaviz ne connaît que Paris, Créteil, Versailles (ses identifiants de ville ne sont pas dans la page : rien deviné) : sinon une adresse de recherche Lokaviz collée ; l'encadrement des loyers reste Paris (Bientôt) |
  | « choix de langage français par défaut et l'anglais » | **[codé]** français par défaut, FR / EN en bas du menu, dans Réglages et sur l'écran d'accueil ; les phrases de l'écran (884) et celles du moteur (raisons, détails du score, notices, refus, ce que l'extension rapporte) | sur les vraies données : 100 % des phrases du moteur ont leur français (ce qui reste en anglais est identique en français : « Paris 11e », les titres d'annonces) |
  | « make the import url work » | **[codé]** l'annonce lue sur sa plateforme depuis le navigateur (les 5), gardée comme une trouvée, notée ; **[proposé, codé]** jamais signalée, **jamais envoyée par Auto** (ni par le rattrapage) : tu la regardes, la candidature est ton clic | le rent Python l'aurait traitée comme une annonce trouvée (Auto possible) |
  | « search label … by url or name or address or anything » | **[codé]** une adresse d'annonce (ou son numéro sur la plateforme), sinon des mots dans n'importe quel ordre, accents ignorés : titre, texte, adresse, ville, code postal, « 11e », prix, type, plateforme ; une adresse introuvable propose de l'importer | - |
  | « prepare application … without leaving the feed » | **[codé]** la candidature s'ouvre sur le fil, avec « ← Annonce » pour revenir | - |
  | « drag and drop in the application page » | **[codé]** ; **[proposé, codé]** rien ne revient dans « À envoyer », rien ne se dépose dans « À regarder », une carte que le navigateur envoie ne bouge pas, faire avancer un brouillon demande « tu l'as envoyée toi-même ? » | aucun geste ne doit pouvoir faire envoyer deux fois |
  | « fix the height … scroll on that specific card » + « search label with title of each section » | **[codé]** colonnes de hauteur fixe qui défilent chacune ; une recherche ; les titres des colonnes avec leur nombre (un clic y amène) | - |
  | « make the template simple (no variables) » | **[codé]** un message en texte simple + une version courte pour les sites qui limitent (PAP) ; tes coordonnées (prénom, nom, e-mail, téléphone) sur la même page, utilisées par le formulaire de PAP | constaté : le dossier importé a ces 4 champs **vides** : PAP n'a jamais reçu tes coordonnées de rent |
  | « move the preference in the search page » | **[codé]** onglet « Mes préférences » de Recherches, en 6 étapes | - |
  | « I want / I don't want … doesn't seem logic » | **[codé]** trois parties qui disent ce qu'elles font : **Indispensable** (écarte), **Un plus** (monte le score), **Ne jamais me montrer** (écarte) ; un équipement n'est que dans une des trois ; chaque bloc dit s'il suit Mes préférences | - |
  | « what matters to me doesn't get saved » | **[codé]** c'était enregistré mais rien n'était reclassé (mesuré sur tes données : même top 5 après inversion) ; port de `rematch_user` : reclassement silencieux, trajets recalculés, une recherche Auto qui couvre plus est réarmée à partir de maintenant (rien de déjà vu n'est envoyé) | - |
  | Lieux (Mes préférences) | **[codé]** leur adresse est cherchée (avant : jamais, donc aucun trajet), introuvable = refus avec un exemple | port de `api/places.py` |
  | « the price icone … on top of the little card » | **[codé]** la carte de l'annonce passe au-dessus des étiquettes de prix (vérifié dans Chromium : elle est dessus au centre et aux coins) | - |
  | Trouvé en route | **[codé]** un état mis à la main ne peut être qu'un état de suivi (comme Python) : avant, « en file » était accepté et faisait envoyer sans aucune vérification | règle « jamais deux fois » |
- **[codé] 28/11** **Branche `master`, deuxième lot (extension 0.7.0)** : ce que l'utilisateur a demandé le 28/11.

  | Demande | Ce qu'on fait | Pourquoi |
  |---|---|---|
  | « the app doesn't work without starting db… it should start brand new in the browser without asking anything » | **[codé]** une extension vide démarre un rent neuf toute seule (`startFresh`) : les 5 plateformes, les réglages de sécurité de Python (contrôle anti-arnaque, rattrapage 6 h), un message de départ sans champs, la personne qui postule (coordonnées vides), **aucune recherche** (une recherche a besoin d'un lieu, et rent sert dans toute la France) ; le fil accueille avec 3 étapes ; jamais par-dessus des données, jamais pendant une restauration ; une sauvegarde se restaure par « Tes données » | l'écran d'import n'existe plus (règle de production « démarrer sans le rent Python » : faite) |
  | Données de référence sans import | **[codé]** livrées dans l'extension (`reference/geo`, données ouvertes, `tools/make_reference.py`) : arrondissements de Paris, réseau ferré et stations, stations Vélib' (positions seulement : un nombre de vélos livré serait faux) ; les villes de France sont demandées à geo.api.gouv.fr par département quand une recherche en a besoin, allégées comme Python, gardées | |
  | « delete all the notes about Python » | **[codé]** plus aucune mention de Python à l'écran (écran d'accueil, badge, candidature, Bientôt, popup) ; la garde « deux rents sur le même PC » reste (jamais affaiblir une garde d'Auto) et dit « un autre rent tourne sur cet ordinateur » | les utilisateurs ne connaissent pas le rent Python |
  | « when zoom back in the map… so slow » | **[codé]** voir §8 Carte | mesuré : 1 681 annonces deviennent des étiquettes séparées passé le zoom 15, jusqu'à 23 au même point |
  | « another city than Paris (Amiens)… the whole city as one point » + « the map should be zoomed on all France » | **[codé]** voir §8 Carte | |
  | « a zone drawn in an already selected zone… should follow the budget of the drawn zone » | **[codé]** voir §3 Secteurs | |
  | « Ne jamais me montrer : des mots sur ce que les gens ne veulent pas (rez-de-chaussée, sous-location, non éligible APL…) » | **[codé]** voir §3 « Ce qu'on veut, ce qu'on ne veut pas » | |
  | « the extension checks each time if the account is connected… it should suppose it's connected » | **[codé]** voir §5 L'extension | |
  | « add a pause button of sending the queue in the À envoyer card » | **[codé]** bouton « Mettre l'envoi en pause / Reprendre l'envoi » en tête de la colonne « À envoyer » : le même interrupteur que celui du haut de page ; en pause, rien ne part (les candidatures en file attendent, Auto ne prépare que des brouillons), un envoi déjà dans un onglet finit | |
  | Trouvé en route | **[codé]** une recherche créée sans « active » l'est par défaut, comme Python (avant le contrôle d'Auto : jamais plus faible) | le dashboard l'envoie toujours, l'API locale ne le supposait pas |
- **[codé] 30/11 findrent : le dépôt et l'adresse** (« make another private repo, call it findrent, put the final
  master version there… deploy it from there » ; « the domain is going to be findrent.fr »). Dépôt privé
  `AbdoKujo/findrent` (branche `main`, dossier `C:\Workspace\findrent`) : la version finale de master, sans l'historique
  du dépôt `rent` (qui reste tel quel). Vercel sert le dashboard depuis ce dépôt (`vercel.json` : `frontend/`, toute
  adresse vers l'application, jamais dans un cadre d'un autre site), à l'adresse **`https://findrent.fr`** ;
  `www.findrent.fr` redirige vers elle.

  | Situation | Ce qu'on fait | Pourquoi |
  |---|---|---|
  | Les adresses auxquelles l'extension répond | exactement `https://findrent.fr` et la copie de développement (`localhost:5180`) ; le pont n'est injecté que là (manifeste) | une page à laquelle l'extension répond lit tes données et peut faire envoyer |
  | `*.vercel.app`, `www.findrent.fr`, une copie ailleurs | jamais : l'extension ne répond pas (vérifié : même page servie sous ces noms = écran « Installe rent ») | n'importe qui peut ouvrir un site `vercel.app` |
  | Le domaine avant qu'il pointe vers Vercel | ne pas recharger l'extension 0.9.0 avant d'avoir vu findrent.fr servir le dashboard | le parking du registraire serait une page autorisée |
  | Le dashboard dans un cadre (iframe) | refusé (`X-Frame-Options: DENY`, `frame-ancestors 'none'`) ; l'extension ne répond déjà qu'au cadre principal | pas de clic détourné vers « Envoyer » |
- **[proposé] 26/11 (codé en 0.5.1 par sécurité, à valider)** **Deux rents sur le même PC.** Sur les mêmes annonces, les
  deux éditions prennent les mêmes décisions Auto (30 sur 30 ci-dessus) et ne savent rien des envois de l'autre : les
  deux écriraient au même propriétaire. Tant que le rent Python répond sur ce PC (`127.0.0.1:8000/api/health`, demandé
  par l'extension avant chaque passage et chaque rattrapage), l'Auto de l'édition navigateur n'envoie rien.

  | Situation | Ce qu'on fait | Pourquoi |
  |---|---|---|
  | Le rent Python tourne, une nouvelle annonce passe une recherche Auto | alerte, **brouillon** « found while the Python rent was running on this PC: check, then send if not » ; l'annonce est marquée (`extra.python_rent`) | c'est le rent Python qui envoie ; jamais deux messages au même logement (test qui échoue sans) |
  | Le rent Python s'arrête | l'Auto reprend 3 min plus tard pour ce qui arrive ensuite ; **jamais** pour ce qui a été trouvé pendant qu'il tournait, rattrapage compris | on ne sait pas ce que le Python a envoyé (test qui échoue sans) |
  | Rattrapage pendant que le rent Python tourne | rien ; l'aperçu montre la raison | idem (test qui échoue sans) |
  | « Send » (ton clic) | permis, avec l'avertissement « données de plus de 6 h » quand il s'applique | ta décision |
  | Le rent Python sur un autre port ou un autre PC | **pas détecté** | voir Q16 |
- **[codé] 25/11** (était [proposé] 23/11) Dans la même importation, **d'abord les candidatures envoyées** comptent : un appartement déjà
  contacté par le rent Python ne doit jamais l'être une 2e fois depuis le navigateur (les 365 candidatures sont dans
  la base importée ; l'envoi devra les lire avant d'envoyer). Mobile : la même base, importée dans l'appli.
- **[codé] 26/11** **Scores, alertes et Auto dans l'extension** (« port the scoring the other thing so he can start ») :
  extension **0.5.0**. Le calcul (`engine/src/match` : correspondances, critères, exclusions, secteurs, trajets estimés,
  encadrement des loyers, arnaque) est le portage du Python, **vérifié identique sur les 3 004 annonces × 4 recherches de
  l'utilisateur** (scores, réussite, « presque », « à vérifier », chaque raison, détail du score, encadrement, arnaque,
  trajets ; Python 3.12 : arrondi au pair, somme compensée, `\b` Unicode reproduits). Puis, comme le rent Python :
  alerte (dans l'app + notification du navigateur, heures calmes respectées), Brouillon ou Auto selon la recherche,
  rattrapage chaque minute, règles d'enregistrement des recherches (confirmation d'Auto, armement, aperçu, re-calcul
  silencieux sur 14 jours). Les données d'encadrement de Paris (open data) sont livrées avec l'extension.

  | Situation | Ce qu'on fait | Pourquoi |
  |---|---|---|
  | Nouvelle annonce qui passe une recherche en Auto armée | alerte, candidature créée et **envoyée par l'extension** après `auto_block` et `policy_check` | comme le rent Python (hard rule 10) |
  | À vérifier, sous le minimum Auto, peut-être le même logement déjà contacté, vue avant l'armement | brouillon + « ✍ Draft ready » (raison donnée) | Auto n'envoie jamais ce dont il n'est pas sûr |
  | Envoi en pause, déconnecté de la plateforme, limite du jour, conversation déjà ouverte | « ✋ Not auto-sent » (raison), rien en file ; le rattrapage l'enverra quand c'est possible (fenêtre de N h) | comme le rent Python |
  | Le même logement sur une autre plateforme, une 2e fois | une seule alerte et une seule candidature (par logement) | jamais deux fois |
  | Premier passage d'une plateforme, annonces gardées sans score par 0.4.0 | scorées **en silence** (`backlog`) : jamais alertées ni envoyées seules, même plus tard | trouvées en retard : leur envoi est la décision de l'utilisateur |
  | Une annonce du rent Python qui change sur la plateforme | scorée à nouveau, sans alerte ni envoi ici | c'était déjà au rent Python de la traiter |
  | Passer une recherche en Auto (ou l'élargir) | 409 sans confirmation ; armée au moment de la confirmation ; les plus anciennes seulement si cochées | hard rule 10 |
  | Les données d'encadrement pas chargées | rien n'est crawlé ni scoré ; une annonce arrivée entre-temps est scorée et alertée au chargement | jamais une alerte manquée, jamais un score faux |

  Tests : chaque garde d'Auto a un test qui échoue sans elle (armement, à vérifier, minimum Auto, une alerte par logement,
  le backlog, les annonces du Python, la pause, l'attente de 3 min du rattrapage, la confirmation d'Auto, une candidature
  par logement).

## 2. Règles générales

Ces règles valent pour toutes les fonctionnalités, présentes et futures.

- **[décidé] 12/11 Une remarque vaut pour toutes les surfaces.** Avant de décider ou de coder, la vérifier sur :
  les **5 plateformes**, le **dashboard** et l'**extension**, les **2 éditions** (hébergée, locale) et la
  **largeur téléphone**. Seule exception : une vraie différence de plateforme, écrite avec sa raison.

  | Plateforme | Candidature | Réponses |
  |---|---|---|
  | Leboncoin | message sur la plateforme (extension) | fil de messages lu par l'extension (`/messages`) + e-mail de notification |
  | La Carte des Colocs | message sur la plateforme (extension) | fil lu par l'extension (`/inbox/`), interface parfois en anglais |
  | PAP | message sur la plateforme (extension) | **par e-mail** (IMAP), réponse par SMTP |
  | Lokaviz | message sur la plateforme (extension) | **par e-mail** (IMAP), réponse par SMTP |
  | Crous | **réservation** (pas de message) | pas de conversation |

- **[codé] 10/11 Seule l'extension envoie**, depuis le vrai navigateur de l'utilisateur (ses connexions, ses
  cookies). Jamais de navigateur robot côté serveur. Seules les réponses par e-mail partent du serveur, depuis la
  boîte de l'utilisateur.
- **[codé] 10/11 Les mots de passe des plateformes ne vont jamais sur le serveur** : un identifiant peut être
  enregistré **dans l'extension** uniquement.
- **[codé] 10/11 Rien n'est jamais envoyé deux fois au même logement** (une candidature par logement et par
  utilisateur ; un envoi incertain n'est jamais renvoyé ; déjà contacté hors de l'app = pas de nouvel envoi).
- **[codé] 24/11 Réunir deux annonces en une demande une preuve, jamais une ressemblance.** Des chiffres qui se
  ressemblent (code postal, loyer, surface) sont courants à Paris ; seule une preuve (le même texte) fait d'eux le même
  logement. Dans le doute, rent montre les deux et retient seulement l'envoi automatique (§3, 24/11). Vaut pour
  toute fusion future (conversations, alertes e-mail des plateformes, nouvelles plateformes).
- **[codé] 24/11 Une liste ne coupe jamais en silence, et une annonce se retrouve par son lien.** Le fil chargeait
  les 150 premières cartes sous « 538 listings » : triée par score ou par prix, PAP r466300211 était hors d'atteinte.
  Maintenant l'en-tête dit « 538 listings, 150 shown » et « Show more » charge 150 de plus (1 000 au plus, puis
  « narrow the filters »). La recherche du fil trouve une annonce par son **lien** (collé tel quel, avec ou sans
  `?…`) ou par son **numéro sur la plateforme** (PAP « r466300211 », Leboncoin « 3306601650 »), sur les cinq
  plateformes ; avant : 0 résultat. Vaut pour toute nouvelle liste (candidatures, messages, appli mobile).
- **[codé] 11/11 Un message automatique de la plateforme n'est jamais une réponse** (« Message automatique »,
  « profil locataire partagé », carte « À propos de ce vendeur », dates « Membre depuis… »). Un texte qui est un de
  nos propres messages n'est pas non plus une réponse.
- **[codé] 11/11 Seules les conversations liées à une candidature de l'utilisateur sont stockées.**
- **[codé] 10/11** Les données personnelles sont isolées par utilisateur ; les annonces sont partagées
  (« crawl once, match many »).
- **[décidé] 12/11 Pas de tiret long (—) dans un texte visible** (dashboard, popup et bannières de l'extension) :
  virgule, deux-points, point, « | » dans les titres, « - » pour une valeur vide.
- **[codé] 22/11 Un passage « ok » ne prouve pas qu'on a tout vu.** Une plateforme peut répondre sans erreur à une
  autre question que la nôtre (Leboncoin, 12 → 22/11 : seulement les 17e et 18e, dix jours, toutes les vérifications
  vertes). rent vérifie donc **d'où viennent les réponses** par rapport à ce qu'il a demandé (couverture), et un
  audit compare toujours avec **ce que montre le site lui-même**, jamais avec la requête de rent (l'audit du 22/11
  matin avait le même angle mort et concluait « 0 ratée »).

## 3. Recherches et filtres

- **[codé] 09/11** Types de recherche : chambre en colocation, appartement pour moi, appartement pour un groupe,
  résidence étudiante.
- **[codé] 11/11 Tous les filtres possibles**, pas seulement meublé et budget : argent (loyer, par personne, charges,
  dépôt, frais d'agence), surface, pièces, chambres, type de logement, étage, DPE, bail (durée, date d'entrée),
  colocation (nombre de colocataires, genre), et **31 équipements** à exiger / souhaiter / éviter.
- **[codé] 10/11** Zone : arrondissements, communes, zones dessinées sur la carte.
- **[codé] 09/11** Pour chaque plateforme d'une recherche : **Alerte**, **Brouillon** ou **Auto**.
- **[codé] 10/11** Une seule alerte par logement et par utilisateur. Si plusieurs recherches correspondent, celle qui
  a le droit de candidater gagne : Auto > Brouillon > Alerte.
- **[codé] 24/11 Le même logement sur deux plateformes = les mêmes chiffres ET le même texte.** Avant : même code
  postal, loyer à 3 % près, surface à 1 m² près suffisaient, et l'annonce « en double » disparaissait de toutes les
  vues, sans alerte ni candidature. 236 annonces repliées ainsi, dont 152 qui ne partageaient aucun texte avec l'autre :
  d'autres logements (PAP r466300211, 14 m², 730 €, rue de la Fontaine au Roi, 3e étage, repliée sur un studio
  Leboncoin de 14 m², 750 €, boulevard Voltaire, 6e étage, vu le 10/11 et dont la candidature avait échoué). Un
  propriétaire qui publie deux fois copie son texte : rent compare les suites de 4 mots (part du texte le plus court
  retrouvée dans l'autre, `pipeline/dedup.py`).

  | Situation | Ce qu'on fait | Pourquoi |
  |---|---|---|
  | Mêmes chiffres, texte copié (≥ 30 %), même étage ou étage non dit | **même logement** : replié, une alerte, une candidature | 24/11 : les vraies copies partagent 36 % à 100 % |
  | Mêmes chiffres, textes différents (< 10 %, même langue, assez de texte) | **deux logements** : chacun montré, alerté, candidaté | 24/11 : les autres logements partagent 0 à 7 % |
  | Mêmes chiffres, texte trop court (Lokaviz : « Meublé, indépendant… »), autre langue (La Carte des Colocs en anglais), texte à moitié commun, ou même texte à un autre étage (modèle d'un exploitant de coliving) | **« peut-être le même »** : montré et alerté comme les autres, avec le lien vers l'autre dans la fiche ; l'Auto en fait un **brouillon si vous avez déjà candidaté à l'autre** (envoyé, incertain, en cours, réponse) ou y avez une conversation, dans les deux sens | on ne cache jamais sur un doute, on n'envoie jamais deux fois au même logement |
  | L'autre a une candidature échouée ou un brouillon | rien ne retient l'Auto | rien n'est arrivé chez le propriétaire |
  | Annonces repliées par l'ancienne règle (réparation au démarrage du 24/11) | dépliées **en silence** : dans le fil, sans alerte, jamais envoyées en Auto (comme le rattrapage du 22/11) ; leurs candidatures passent sur leur propre logement | elles ont été trouvées tard ; les envoyer est votre décision (Q14) |
- **[codé] 10/11** Limite d'envois automatiques par jour et par recherche (20 par défaut).
- **[codé] 13/11 L'Auto se décide recherche par recherche, explicitement.**

  | Situation | Ce qu'on fait | Pourquoi |
  |---|---|---|
  | Nouvelle recherche | aucun mode présélectionné : il faut choisir Alerte, Brouillon ou Auto pour enregistrer | une recherche n'envoie rien sans choix |
  | Passage en Auto | confirmation avec l'aperçu de ce qui serait parti sur 7 jours ; le serveur refuse sans confirmation | pas d'Auto par accident (15 candidatures en 7 h le 12/11) |
  | Annonces déjà vues au moment d'armer | pas contactées, sauf celles cochées dans l'aperçu (fenêtre de rattrapage) | l'Auto commence à l'armement |
  | Modification qui élargit une recherche en Auto | même confirmation ; une modification qui ne l'élargit pas ne demande rien | |
  | Score sous le minimum Auto de la recherche (60 par défaut), ou « à vérifier » | brouillon, avec la raison dans la notification | l'Auto n'envoie que ce dont il est sûr |
  | Duplication | tout est copié sauf l'envoi : la copie est en Alerte | |
  | Pause | plus de correspondance ni d'envoi ; ce qui est en file et pas encore pris par le navigateur redevient brouillon ; un envoi en cours se termine | |
  | Reprise | comme un armement : confirmation, départ de maintenant | |
  | Suppression | la file redevient brouillon ; candidatures et conversations restent, avec le nom de la recherche | |
  | Deux recherches correspondent | Auto > Brouillon > Alerte (inchangé) | chaque Auto est une permission explicite |

- **[codé] 13/11** L'en-tête montre sur chaque page combien de recherches envoient seules (« Auto on: N searches »).

### Ce qu'on veut, ce qu'on ne veut pas (13/11)

- **[codé] 13/11 Trois niveaux pour une exclusion.** Une information absente ne masque jamais une annonce.

  | Ce que montre l'annonce | Ce qu'on fait | Pourquoi |
  |---|---|---|
  | Confirmé (type « sous-location » de la plateforme, « filles uniquement », « pour 2 mois ») | masquée | l'utilisateur n'en veut pas |
  | Soupçonné (dates sur quelques semaines, « pendant mon stage », sous-location sans durée) | gardée, marquée « à vérifier », **jamais envoyée en Auto** : brouillon | ne pas rater une bonne annonce, ne pas écrire à tort |
  | Aucun signal | normal | les descriptions sont courtes hors Leboncoin |
  | Équipement « exigé » non mentionné | gardée, « à vérifier », pas d'Auto ; masquée seulement si l'annonce dit non (« pas de balcon ») | PAP et La Carte des Colocs donnent peu de texte |
  | Prix sous 40 % du budget | gardée, « à vérifier », pas d'Auto | parking, prix à la semaine, arnaque (annonces à 1 €, 10 €, 120 € vues le 13/11) |

- **[codé] 13/11 Exclusions proposées** : sous-location (**exclue par défaut**, y compris pour les recherches existantes),
  séjour court (sous le nombre de mois de la recherche, 6 si vide), réservé à un autre profil (genre, étudiants
  refusés ou étudiants uniquement, tranche d'âge), chambre chez l'habitant, logement contre services, coliving et
  appart-hôtel, annonces de personnes qui cherchent.
- **[codé] 13/11, remplacé le 27/11** ~~L'éditeur a deux sections « I want » et « I don't want »~~ : trois parties,
  Indispensable / Un plus / Ne jamais me montrer (§1, branche master).
- **[codé] 28/11 « Ne jamais me montrer » : ce que les gens refusent, par thème** (« fait des mots à propos de choses que
  les gens ne veulent pas »). Une carte par chose, avec une phrase d'aide ; on coche ce qu'on refuse. Les équipements ne
  s'y choisissent plus (« jamais : balcon » n'avait pas de sens) ; un « jamais » choisi avant reste appliqué et s'affiche
  en puce pour pouvoir l'enlever ; rez-de-chaussée, sous-location, salle de bain partagée, courte durée ne sont plus
  proposés en « indispensable » ni en « un plus ».

  | Thème | Carte | Écartée (« oui ») | Gardée « à vérifier » (« peut-être ») |
  |---|---|---|---|
  | Le logement | Rez-de-chaussée | le logement nommé juste avant (« studio meublé, rez-de-chaussée », « 3 pièces en rdc »), « étage : RDC », le titre | une mention seule ; rien si un étage chiffré est donné ou si c'est le local vélo, la loge, le parking… |
  | | Sous-sol ou demi-sous-sol | souplex, semi-enterré, « appartement au sous-sol » | |
  | | WC ou douche partagés ou sur le palier | « wc sur le palier », « salle de bains à partager » | |
  | | Lit en mezzanine | « lit / couchage / coin nuit en mezzanine » | une mezzanine sans plus |
  | | Pas de vraie fenêtre | « chambre sans fenêtre », « pièce aveugle », « uniquement un vasistas » (pas la salle de bain sans fenêtre) | vasistas, œil-de-bœuf, lucarne |
  | | Passoire thermique (DPE F ou G) | le DPE de la plateforme, ou « DPE F » dans le texte | |
  | | Chambre chez le propriétaire, Coliving | (13/11) | |
  | Le bail et l'argent | Non éligible aux APL | « non éligible aux APL », « pas d'APL », « APL refusées » (pas « APL possibles, non fumeur ») | |
  | | Garant en France exigé | « garant en France obligatoire » (pas « pas besoin de garant en France ») | |
  | | Garantie Visale refusée | « Visale non acceptée », « pas de Visale » (pas « si vous n'avez pas la garantie Visale » : ça la DEMANDE, vu 3 fois dans les vraies annonces) | |
  | | Animaux interdits | « animaux non acceptés / interdits » | « pas d'animaux » dans une colocation |
  | | Sous-locations, Séjours courts, Logement contre services | (13/11) | |
  | Pour qui | Réservé à quelqu'un d'autre, Annonces de gens qui cherchent | (13/11) | |

  Mesuré sur les 3 004 vraies annonces (toutes cochées) : rez-de-chaussée 100 oui / 27 peut-être, WC ou douche 73,
  passoire 71, mezzanine 23 / 36, non-APL 21, sous-sol 7, animaux 8 / 4, garant en France 1, sans fenêtre 1 / 3,
  Visale 0. Rien n'est coché par défaut (sauf la sous-location, 13/11).
- **[codé] 13/11 Presque (« Nearly »)** : une annonce qui rate **une seule** exigence de peu (jusqu'à 5 % au-dessus du
  budget, 1 m² ou 5 % sous la surface, 300 m hors zone, 10 % au-dessus d'un trajet maximal) est montrée à part dans
  le fil, jamais notifiée, jamais envoyée.

### Secteurs à budget (13/11)

- **[codé] 13/11** Un **secteur** est un groupe nommé de zones de la recherche (arrondissements, communes, zones
  dessinées) avec son budget. Toute zone hors secteur utilise le budget de la recherche (pas de plafond global à part).

  | Situation | Ce qu'on fait | Pourquoi |
  |---|---|---|
  | Annonce dans deux secteurs | **[codé] 28/11** le secteur le **plus précis** décide : une zone dessinée à l'intérieur d'un arrondissement ou d'une ville, avec son propre budget, l'emporte (position réelle de l'annonce) ; entre deux zones dessinées, la plus petite ; même précision (deux villes) : le budget le plus haut, le secteur est nommé dans l'explication | « that zone should follow the budget of the drawn zone and not the big one » (28/11) ; avant : toujours le plus haut |
  | Annonce connue par son quartier seulement, dans une zone dessinée d'un secteur | le budget le plus haut des secteurs touchés, « à vérifier » si c'est la position devinée qui a décidé | on ne sait pas si elle est dans la zone : jamais une annonce perdue sur une supposition |
  | Position approximative, secteur atteint seulement par une zone dessinée | gardée, « à vérifier », pas d'Auto | on ne sait pas si elle est dedans |
  | Zone dessinée alors que la recherche n'a pas de budget | l'app demande le budget à la fin du tracé et crée le secteur | demandé par l'utilisateur |
  | Zone ajoutée, la recherche a un budget | rien à saisir, le budget de la recherche s'applique | ne pas le retaper |
  | Zone renommée | son secteur suit | |
  | Score « prix » | calculé sur le budget du secteur | même effort = même score partout |
  | Collecte | les requêtes couvrent le budget le plus haut de la recherche | sinon les annonces du secteur cher manquent |

### Lieux, trajets et score (13/11)

- **[codé] 13/11 Lieux** (6 au plus) : visites par semaine, moment du trajet (journée, soirée, après le dernier métro),
  favori. Seul un **favori** peut porter un temps maximal. Un maximum ne fait jamais échouer une annonce dont
  l'adresse est approximative, ni sur une simple estimation proche de la limite : « à vérifier ».
- **[codé] 13/11 Un seul meilleur trajet par lieu**, parmi les moyens que l'utilisateur accepte (transports toujours ;
  marche jusqu'à N minutes ; vélo si coché, la nuit si coché). Marche et vélo sont calculés sur place ; les transports
  sont une estimation (≈) puis un vrai trajet PRIM à l'heure réelle. Soirée et nuit : trajet **du lieu vers le logement**.
- **[codé] 13/11 Temps de trajet par semaine** (chaque visite compte un aller-retour) affiché sur l'annonce.
- **[codé] 18/11 Où est le logement : jamais une rue inventée.** Mesuré : PAP ne donne que « Paris 8E (75008) » ; le
  géocodeur répondait par une rue au hasard (« Rue Daru », la même pour toutes les annonces du 8e, « Rue Gros » pour
  le 16e…), prise pour la vraie rue : 52 annonces PAP (et 1 La Carte des Colocs) mal placées, leurs trajets faux.

  | Situation | Ce qu'on fait | Pourquoi |
  |---|---|---|
  | L'adresse ne nomme aucune rue (« Paris 8E (75008) ») | pas de géocodage | il n'y a rien à trouver |
  | Le géocodeur répond par une rue que l'adresse ne nomme pas | réponse ignorée | c'est une devinette, pas un lieu |
  | Annonce connue seulement par son quartier (PAP, zone Leboncoin) et le texte nomme une station (« Métro Villiers », « M° Rome », « RER B … ») | placée à cette station (±400 m), si elle est près du quartier annoncé | bien mieux que le centre de l'arrondissement (±1,5 km) ; un nom seul, sans « métro », ne compte pas (« proche commerces ») |
  | Aucune station nommée | reste « zone » (centre de l'arrondissement, trajets indicatifs) | jamais une fausse précision |
  | Annonces déjà enregistrées | réparées une fois au démarrage (140 chez l'utilisateur), trajets recalculés, recherches re-classées en silence | l'Auto ne réenvoie rien de déjà vu |

  Reste vrai : sans clé PRIM, les transports sont une **estimation** à vol d'oiseau (≈ 8 min de marche et d'attente
  + 14 km/h de jour ; bus de nuit après le dernier métro) qui ne sait pas qu'une ligne directe existe ; la clé PRIM
  (gratuite, Réglages) donne le vrai trajet à l'heure réelle.
- **[codé] 13/11 Score en trois parties**, de 0 à 100 chacune, pondérées par l'ordre de l'utilisateur (50 / 33 / 17,
  repartagés quand une partie n'existe pas) : **prix** (50 au budget, 100 à 30 % en dessous), **espace et confort**
  (surface, équipements souhaités trouvés, DPE), **trajets** (100 à 15 min, 0 à 60 min, pondéré par les visites,
  favori × 1,5). Les exigences ne s'échangent jamais contre des points. Les risques **plafonnent** le score (arnaque
  ≥ 60 : 30 ; ≥ 30 : 60 ; DPE G : 50 ; au-dessus du plafond de loyer : 75). Une donnée inconnue vaut 45.
- **[codé] 13/11 La fraîcheur n'est plus dans le score** : « Best match » reste stable ; l'âge est un tri et une mention.
- **[codé] 13/11** L'annonce montre **pourquoi** : les trois parties avec leur poids et leur détail, les ajustements,
  les plafonds.

- **[codé] 28/11 (0.8.0) Une ville choisie : une fenêtre demande tes lieux là-bas** (« once he selects a city ask him for that
  as pop up »). Quand on choisit une ville où l'on n'a encore aucun lieu, une fenêtre s'ouvre : « Où vas-tu à Amiens ? »
  (école, travail : adresse, combien de fois par semaine) et « Un quartier que tu aimes ? ». Ce qu'on y met est gardé
  dans Mes préférences et resservira à toute recherche dans cette ville ; « Plus tard » ferme sans rien demander d'autre.

  | Situation | Ce qu'on fait | Pourquoi |
  |---|---|---|
  | Plusieurs villes voisines choisies (une Somme ville par ville) | la fenêtre ne s'ouvre qu'une fois : une ville proche d'un lieu déjà donné ne redemande rien | ne pas harceler |
  | « Plus tard » | pas redemandé pour cette ville | |
  | Téléphone | la fenêtre monte du bas de l'écran | |
  | L'éditeur de recherche est un tiroir | fenêtre rendue hors du tiroir (`createPortal`) | sinon invisible (piège connu) |

- **[codé] 28/11 (0.8.0, validé par l'utilisateur) Les lieux appartiennent à une ville** (trouvé en discutant) : aujourd'hui chaque recherche compte tous
  les lieux, donc une recherche à Amiens calcule le trajet vers « centre paris » : la partie « trajet » (un tiers du
  score) tombe près de zéro pour toutes les annonces, qui peuvent passer sous le score minimal des alertes et d'Auto ; un
  lieu étoilé avec un maximum ferait même écarter toute annonce d'une autre ville. Proposé : une recherche ne compte que
  les lieux proches de sa zone ; deux sortes de lieux, « où je vais » (trajet, fois par semaine, comme aujourd'hui) et
  « quartier que j'aime » (proximité, sans fréquence) ; un bonus de score, jamais une exigence (une annonce connue par son
  seul code postal ne peut pas être placée dans un quartier ; « seulement là » = dessiner une zone).
  Codé : un lieu ne compte que pour les annonces à **moins de 60 km** (mesuré : l'annonce la plus éloignée de tes lieux
  est à 9 km, rien ne change à Paris) ; « quartier que j'aime » = trois visites par semaine, jamais étoilé, jamais de
  maximum ; 12 lieux au plus (6 avant). Hors de portée de tout lieu = comme sans lieu : pas de partie trajet, rien écarté.

### Préférences (13/11)

- **[codé] 13/11** Onglet **My preferences** dans Dossier, jamais envoyé à personne. Trois classes :

  | Classe | Exemples | Comportement |
  |---|---|---|
  | Faits | qui je suis (genre, situation, âge), mes lieux, comment je me déplace | une seule copie, utilisée par toutes les recherches |
  | Préférences | ordre des priorités, exclusions, équipements | héritées ; une recherche peut dire « Only this search » pour un bloc |
  | Chiffres | budget, surface, zones | préremplis une fois (budget habituel), puis propres à la recherche |

- **[codé] 13/11** Changer une préférence ou un lieu **reclasse en silence** : aucune alerte, aucun envoi. Si une
  recherche en Auto couvre alors plus d'annonces, son Auto **repart de maintenant** et l'utilisateur est prévenu
  (retirer une exclusion suivie par une recherche en Auto demande une confirmation).

### Surveillance des plateformes (21/11)

Mesuré le 21/11 : la plupart des annonces « ratées » l'étaient parce que **le PC dormait** (veille après 2 h, même
sur secteur : 16:38 → 20:08, puis 21:28 → 22:45) ; les sources rouges au réveil étaient **ce PC sans internet**
(DNS), pas des plateformes en panne ; un seul vrai refus (Leboncoin, DataDome, au réveil).

- **[codé] 21/11 Jamais de rafale.** Une plateforme qui refuse (anti-bot) reçoit **une seule** requête : la
  bibliothèque Leboncoin réessayait 5 fois d'affilée sans pause (~12 requêtes en 3 s, ce qui prolonge le blocage).
  rent réessaie seul (10 min, 10 min, puis toutes les heures) et **« Check now » attend** pendant un refus.
  Les liens des alertes e-mail sont ouverts un par un (2 à 5 s entre deux).
- **[codé] 21/11 Leboncoin : rent est un iPhone avec l'appli Leboncoin**, toujours le même (identifiant gardé sur le
  disque, changé seulement après un refus), qui n'ouvre jamais le site et **ne renvoie jamais le cookie `datadome`**.
  Mesuré le 21/11 en gardant la réponse de DataDome : l'identité de `lbc` (empreinte de navigateur de bureau + nom de
  l'appli + visite du site) recevait une page de vérification (« t=it », du JavaScript qu'un vrai navigateur seul
  passe) pendant des heures ; l'iPhone passe ; et une requête qui renvoie le cookie reçu juste avant est refusée
  (même session : 200 puis 403 ; sans cookie : 200, 200).
- **[codé] 21/11 Pas d'internet n'est pas une panne.** Une adresse qui ne se résout pas = ce PC hors ligne : état
  « offline », nouvel essai **chaque minute** (au lieu de jusqu'à 1 h d'attente), **aucune alerte**.
- **[codé] 22/11 Lire jusqu'à là où on s'était arrêté** (remplace la règle « tant que la page est surtout nouvelle »
  du 21/11, qui ratait des annonces). Les listes sont triées par date de (re)publication : des annonces anciennes
  **republiées** (connues de rent) remplissent le haut et poussent les nouvelles plus bas. Audit du 22/11 sur les deux
  recherches en Auto (4 derniers jours) : Leboncoin 0 ratée (faux, voir la règle suivante) ; **PAP 21 studios ratés** (publiés le 18 et le 21/11,
  en pages 4-8 sous des annonces republiées) ; **La Carte des Colocs 3 chambres ratées** (rent ne lisait que les 30
  premières sur 660 à Paris, ~10 h, et le PC avait dormi 15 h).

  | Plateforme | Ce qui dit « on y est » | Jusqu'où au plus |
  |---|---|---|
  | Leboncoin | la date de remontée (`index_date`) de la page passe avant le dernier passage complet − 3 h | 4 pages de 35 |
  | La Carte des Colocs | la date de publication passe avant le dernier passage complet − 3 h ; lots de 30 (`offset`) | 10 lots par ville |
  | PAP (pas de date sur les cartes) | ~~3 annonces de suite dans l'ordre du passage précédent~~ (faux, 23/11) : **toute la liste, à chaque passage**, voir la règle suivante | 25 pages par liste |
  | Première lecture d'une liste | la page est surtout connue | idem |

  Les 3 h de marge couvrent la modération (une annonce Leboncoin apparaît parfois une heure après sa date). Un
  passage dont une page profonde a échoué garde ce qu'il a lu mais **n'est pas « à jour »** : le suivant relit
  jusqu'au même point. En temps normal : une page.
- **[codé] 23/11 PAP : lire toute la liste, à chaque passage** (« it's not doing good for pap » : deux annonces reçues
  par l'alerte e-mail de PAP manquaient). **J'avais tort le 22/11** : la règle « 3 annonces dans l'ordre du passage
  précédent » supposait que les nouvelles arrivent en haut ; je ne l'avais pas mesuré sur toute la liste. Mesuré le
  23/11 sur le site de PAP (lecture seule) : PAP trie par **jour** de (re)publication, re-date chaque jour la plupart des
  annonces (« Publié le 23 novembre » de la page 1 à la page 9, y compris des annonces vues il y a des semaines), et les
  nouvelles du jour étaient **pages 8 à 11** ; rent lisait la page 1 (« 13 trouvées, 0 nouvelle » à chaque passage
  depuis le 22/11) : **47 annonces ratées**, 103 en comptant celles qu'une seule liste ne pouvait pas montrer.

  | Situation | Ce qu'on fait | Pourquoi |
  |---|---|---|
  | Chaque passage PAP | chaque liste lue jusqu'à sa dernière page (≈ 30 pages, 2,5 min, pause de 2 à 4 s entre deux pages) | aucune page ne dit où s'arrête le nouveau : pas de date sur les cartes, pas de filtre de date |
  | Une liste de plus de 200 annonces | coupée en tranches de prix (`…-jusqu-a-1400-euros`, `…-entre-1401-et-2835-euros`), chacune lue en entier | PAP montre 25 pages au plus (la 26e = la 1re) et répète des annonces mises en avant : 303 annonces sur 399 visibles en une liste |
  | Une tranche trop étroite pour être coupée (< 200 €) | lue jusqu'à 25 pages, le reste noté dans le journal | ne jamais s'arrêter à la page 1 |
  | Une page profonde refusée | ce qui est lu est gardé, le passage n'est pas « complet » | le suivant relit tout |
  | Le passage qui a suivi la correction | 103 annonces jamais vues entrent comme nouvelles ; 7 en Auto (« studio max 1000 »), décidé par l'utilisateur : « Let Auto send them » | pré-vol sur une copie : exactement ces 7, rien d'autre |

  Coût : ~30 requêtes PAP par passage au lieu d'une ; si PAP se met à refuser, allonger l'intervalle dans Sources
  (15 min aujourd'hui). Même correction dans le moteur de l'édition navigateur (`engine/src/connectors/pap.ts`).
- **[codé] 22/11 Chercher partout où on a demandé (Leboncoin).** Mesuré le 22/11 : une recherche Leboncoin peut
  contenir Paris et des communes **nommées par leur code postal** (« Clichy (92110) » : Paris 368 + 26 annonces), mais
  dès qu'elle contient un **cercle** (latitude, longitude, rayon : la seule façon dont `lbc` nomme une ville),
  Leboncoin ne répond **que pour les cercles** et oublie le reste (Paris + 2 cercles = les mêmes 105 annonces que les
  2 cercles seuls). Depuis l'ajout de Saint-Ouen et Clichy (12/11), **aucune annonce de Paris hors 17e et 18e** n'a
  été vue. Maintenant : Paris + communes par code postal dans une requête ; un cercle (zone dessinée hors de Paris,
  commune sans code postal) dans **sa propre requête**, jamais mélangé. Sur 24 h, l'audit trouvait **19 annonces en
  Auto ratées** (15 studios, 4 chambres).
- **[codé] 22/11 Couverture.** Chaque passage note de quels arrondissements demandés viennent ses réponses. Deux gros
  passages de suite (30 annonces ou plus) venant de **moins d'un quart** des arrondissements demandés = la plateforme
  répond à une autre question : source **orange « Only part of Paris »** dans Sources et **une notification par
  jour**. Un petit passage (12 annonces) ne prouve rien et n'est pas jugé.
- **[codé] 21/11 PAP : une seule recherche « appartement »** pour toutes les recherches (studios, appartements,
  colocations y sont), au budget le plus large, **Paris et les communes des recherches** (identifiant PAP de chaque
  commune appris une fois par sa boîte de recherche). Avant : les communes n'étaient jamais cherchées sur PAP, et
  la recherche « colocation » demandait tous les types (26 des 30 premières cartes : parkings et bureaux).

  | Situation | Ce qu'on fait | Pourquoi |
  |---|---|---|
  | PC en veille ou éteint | rien n'est surveillé ; au réveil, rattrapage par les pages suivantes | rent tourne sur ce PC (hébergé : plus de veille) |
  | Wi-Fi coupé, DNS qui ne répond pas | « offline », essai chaque minute, pas d'alerte | ce n'est pas la plateforme |
  | Refus anti-bot (DataDome, Cloudflare) | une requête, puis 10 min, 10 min, 1 h ; bouton « Check now » bloqué | insister prolonge le blocage |
  | Leboncoin refuse (« t=it ») | nouvel iPhone (nouvel identifiant) au passage suivant, toujours sans cookie | quelques minutes après un refus, DataDome refuse tout de cette connexion |
  | Page de défi Cloudflare (PAP) | une autre empreinte de navigateur, la même page | règle du 13/11 |
  | Une page profonde échoue | on garde les pages déjà lues | les plus récentes sont dans la page 1 |
  | Commune inconnue de PAP | cherchée sans elle, signalé dans le journal | rien d'inventé |
  | Une plateforme répond, mais seulement pour une partie de Paris | Sources orange « Only part of Paris », une notification par jour | un passage sans erreur peut quand même rater des annonces (Leboncoin, 12 → 22/11) |
  | Leboncoin : zone dessinée hors de Paris, commune sans code postal | une requête à part (cercle), en plus de Paris et des communes | un cercle mélangé aux noms fait oublier Paris |
  | Annonces ratées découvertes après coup (rattrapage du 22/11) | importées **en silence** : dans le fil, sans alerte, **jamais envoyées en Auto, quelle que soit leur date** (sauf cochées à l'armement) | envoyer 20 candidatures d'un coup au nom de l'utilisateur est sa décision (Q9). **[codé] 22/11** : avant, seule une annonce sans date comptait comme ancienne ; le rattrapage Auto (24 h) a mis en file 8 annonces Leboncoin importées en silence, retirées avant tout envoi |

- **[proposé] 21/11** Ne pas laisser le PC se mettre en veille sur secteur (Windows : « Mettre en veille après :
  Jamais » sur secteur, et ne pas fermer le capot), ou héberger rent (`regle_production.md`).

## 4. Candidatures et envoi automatique

- **[codé] 10/11** Après un envoi ou un test (dry run), le statut se met à jour ; pendant que le navigateur
  travaille, l'app **explique en direct** ce qui se passe (jamais bloqué sur « envoi » sans explication).
- **[codé] 10/11** L'envoi automatique peut tourner **sans IA** et **sans contrôle anti-arnaque** si l'utilisateur le
  choisit (Réglages). Par défaut : contrôle anti-arnaque actif ; attente de la lecture IA seulement si un
  fournisseur IA est configuré.
- **[codé] 10/11 Rattrapage** : les correspondances Auto des **6 dernières heures** (réglable, 0 = désactivé) qui
  n'ont pas pu partir sont envoyées dès que possible.

  | Situation | Ce qu'on fait | Pourquoi |
  |---|---|---|
  | Envoi en pause, de nouvelles annonces arrivent, je réactive quelques heures plus tard | les correspondances Auto des 6 dernières heures non contactées partent | ne pas rater ce qui est arrivé pendant la pause |
  | Je passe une recherche en Auto après coup | **rien de ce qui est déjà vu ne part** (13/11), sauf les annonces cochées dans l'aperçu | l'Auto commence à l'armement (§3) |
  | Navigateur éteint / extension non connectée | les envois attendent, puis partent au retour (dans la fenêtre) | |
  | Annonce plus vieille que la fenêtre | pas d'envoi automatique ; elle reste en alerte ou brouillon | probablement déjà prise, l'utilisateur décide |
  | Envoi incertain (on ne sait pas si c'est parti) | jamais renvoyé automatiquement | éviter un doublon chez le propriétaire |

- **[codé] 11/11 Déjà contacté hors de l'app** : avant d'envoyer, l'extension regarde si la plateforme montre déjà
  une conversation avec ce logement ; si oui, la candidature est marquée envoyée **sans rien envoyer**. Si une
  conversation existe déjà dans rent pour ce logement, l'envoi automatique est bloqué.
- **[codé] 11/11 File d'attente par plateforme** (pas une seule file globale) : un envoi à la fois par plateforme,
  les plateformes en parallèle, pause de 30 à 75 s entre deux envois sur la même plateforme.
- **[codé] 10/11** Captcha ou page de connexion : l'onglet reste ouvert, bannière + notification, rent attend que
  l'utilisateur fasse sa part.
- **[codé] 11/11** Dans une candidature (`/applications?open=…`), un onglet **Détails de l'annonce** montre l'annonce
  complète.
- **[codé] 18/11 Version courte d'un modèle : choisie avant l'envoi, jamais après un échec.** Mesuré : la boîte de
  message de PAP est limitée à **1 000 caractères** (`maxlength="1000"`, compteur « / 1000 caractères ») ; les modèles
  font 1 419 caractères ; sur PAP, 4 messages de 1 419 ont atteint « Envoyer » → 4 « incertains », 2 messages raccourcis
  à la main (977) → 2 envoyés confirmés. Leboncoin (71), La Carte des Colocs (48), Lokaviz (1) passent à 1 419. Le
  navigateur n'applique la limite qu'à la frappe : l'extension remplit par code, donc tout le texte entre, PAP refuse ou
  coupe, la confirmation ne vient jamais. Après le clic on ne sait pas ce que le propriétaire a reçu : un envoi
  incertain n'est jamais refait, donc la version courte ne peut pas servir de rattrapage après coup.

  | Situation | Ce qu'on fait | Pourquoi |
  |---|---|---|
  | Plateforme à limite connue (PAP : 1 000) | le brouillon est fait directement avec la version courte, montrée avec son compteur | on voit dans le dashboard ce qui partira |
  | La boîte de la page a une limite (lue par l'extension avant d'envoyer, sur les 5 plateformes) et le message la dépasse | l'extension met la version courte à la place | marche aussi sur une plateforme qui ajoute une limite plus tard |
  | Toujours trop long, ou pas de version courte | on ne clique pas sur « Envoyer » : échec avec la raison (« trop long pour PAP : 1 419 / 1 000 ») | jamais de message coupé, jamais deux envois |
  | Problème vu après le clic sur « Envoyer » | rien de plus : l'envoi reste « incertain » | ne jamais envoyer deux fois au même logement |

- **[codé] 18/11 Un modèle a plusieurs versions courtes.** Autant de versions que l'utilisateur veut (ex. une pour
  1 000 caractères, une pour 600), chacune **réservée ou non** à une plateforme (facultatif). Elles s'écrivent dans le
  modèle (champ par version avec compteur) **et** l'IA peut en proposer une (bouton, l'utilisateur relit et
  enregistre ; jamais générée en silence au moment d'envoyer). Quand la limite de la boîte n'admet pas le message
  complet, l'applier choisit **la version qui convient le mieux** parmi celles du modèle : c'est ce qui couvre une
  plateforme ajoutée plus tard ou une limite qu'on ne connaît pas encore. Pas de coupe automatique du texte.
- **[codé] 18/11 Comment l'applier trouve la limite et choisit.** Avant « Envoyer », dans l'ordre : la limite de la
  boîte (`maxlength`) ; un compteur à côté (« … / 1000 caractères ») ; la relecture (le texte mis puis relu : si la page
  l'a coupé, il y a une limite, ce qui couvre les boîtes de discussion sans limite écrite) ; la limite gardée par
  plateforme (l'extension rapporte celle qu'elle a lue, le serveur la garde, partagée comme les annonces : une nouvelle
  plateforme l'apprend au premier envoi, sans code ; un rapport faux ne change que la version montrée dans le brouillon :
  la page est vérifiée avant chaque envoi). Aucune limite trouvée → version complète. Le texte en place reste tant qu'il
  tient (une version choisie dans le tiroir est gardée). Sinon la meilleure version : d'abord celles réservées à la
  plateforme (la plus longue qui tient), puis le texte complet (ou le vôtre) s'il tient, puis la plus longue des autres, **chaque saut de ligne compté 2** (un formulaire l'envoie en deux caractères : le texte de
  977 caractères fait 997 sur 1 000). Aucune ne tient → pas d'envoi, échec avec la raison.

  | Situation | Ce qu'on fait | Pourquoi |
  |---|---|---|
  | L'utilisateur a modifié le texte du brouillon à la main | jamais remplacé par une version du modèle ; trop long → pas d'envoi ; compteur dans le tiroir pendant la saisie (« 1 200 / 1 000 sur PAP ») | ses mots ne disparaissent jamais en silence |
  | Réponse dans un fil (à la main, suggestion IA, réponse auto) | même contrôle avant « Envoyer » ; la réponse auto reçoit la limite ; trop long → pas d'envoi, la main passe à l'utilisateur | même boîte, même problème |
  | Candidatures en échec « trop long » et une version qui tient est ajoutée | rent propose de les renvoyer (les Auto passent par la fenêtre de rattrapage) | rien n'est parti : renvoyer est sans risque |
  | Chaque candidature | garde la version envoyée (montrée dans la candidature) ; la page **Modèles** montre à côté de chaque version « envoyées 20 · réponses 3 » | savoir quel texte obtient des visites, là où on choisit les textes |

- **[codé] 18/11 Un refus explicite « trop long » après « Envoyer » permet la version suivante.** Mesuré sur la page
  publique de PAP : son serveur répond « Ce message est trop long. » ; la page montre alors l'erreur, garde cachée la
  boîte « Message envoyé avec succès ! » et fait revenir le bouton « Envoyer ». Un refus dit par la plateforme prouve
  que rien n'est parti, contrairement à une absence de réponse.

  | Situation | Ce qu'on fait | Pourquoi |
  |---|---|---|
  | Après « Envoyer », la page dit « trop long » (« trop long », « too long », « maximum N caractères ») | la version plus courte suivante, sur la même page, puis « Envoyer » ; un nombre dans l'erreur est appris comme limite, sinon la longueur refusée moins 1 | la plateforme a dit qu'elle n'a rien pris |
  | Toute autre issue (rien, erreur inconnue, page changée) | « incertain », jamais refait | on ne sait pas ce que le propriétaire a reçu |
  | Les 4 candidatures PAP « incertaines » à 1 419 caractères (6, 152, 164, 228) | fait le 18/11 : leur tiroir propose « Envoyer la version “1000” » (le texte de 977 caractères accepté par PAP) ; jamais renvoyées seules : « PAP l'a probablement refusée : trop long (1 419 / 1 000) » et un bouton « Envoyer la version courte », clic par candidature ; le contrôle « déjà contacté » tourne avant | quasi certain que rien n'est parti, mais la réparation des cookies 0.2.5 a pu effacer la mention « Propriétaire contacté le » de PAP |
  | Le brouillon PAP à 1 419 (229) | fait le 18/11 : il a pris la version « 1000 » (997 / 1 000) | rien n'est parti |
  | La page PAP montre déjà le formulaire et dit « Propriétaire contacté le … » | « déjà contacté », rien n'est envoyé (vérifié avant de remplir) | PAP se souvient du contact |

- **[codé] 18/11 Versions courtes : ce qui change sur chaque surface.**

  | Surface | Ce qui change |
  |---|---|
  | PAP | limite connue 1 000 ; lit « Ce message est trop long » après « Envoyer » ; bouton sur les 4 incertaines |
  | Leboncoin, La Carte des Colocs | aucune limite vue à 1 419 (71 et 48 confirmés) ; le contrôle sur la page attrape une limite cachée ; même contrôle pour les réponses dans les fils |
  | Lokaviz | un seul envoi à ce jour : limite inconnue, le contrôle sur la page s'en charge |
  | Crous | réservation, pas de message : pas de versions (vraie différence de plateforme) |
  | Réponses par e-mail (PAP, Lokaviz) | pas de limite : inchangé |
  | Page Modèles | liste de versions sous le corps (nom, plateforme facultative, texte, compteur « 997 / 1 000 sur PAP ») ; bouton « Raccourcir avec l'IA » seulement si un fournisseur IA est configuré ; l'aperçu montre quelle version chaque plateforme recevrait pour l'annonce choisie ; « envoyées · réponses » par version |
  | Tiroir de candidature | compteur contre la limite de la plateforme, rouge au-delà ; version utilisée et sélecteur ; alerte « PAP l'a probablement refusée » et bouton |
  | Messages | compteur dans la zone de réponse quand la plateforme a une limite connue |
  | Notifications | un échec « trop long » nomme la plateforme et renvoie aux Modèles |
  | Largeur téléphone | versions empilées en cartes, vérifié à 390 px |
  | Extension | 0.2.6 : contrôle de la limite, meilleure version, refus « trop long », même contrôle pour les réponses, rapporte la limite lue et la version utilisée |
  | Backend | versions dans les modèles ; chaque candidature garde sa version ; limites apprises par plateforme ; le brouillon IA reçoit la limite |
  | Deux éditions | hébergée : limites apprises partagées (un rapport faux ne fait que raccourcir) ; locale : même code ; l'appli mobile passera par l'API |
  | Modèles de départ (nouveaux comptes) | 230 à 453 caractères, tiennent sur PAP ; leurs noms perdent le tiret long (« Colocation : une chambre ») ; le modèle « Appartement — à plusieurs » de l'utilisateur garde son nom (ses données) |

## 5. L'extension

- **[codé] 10/11** Pourquoi : le navigateur robot rafraîchissait la page à la connexion et n'utilisait pas les
  identifiants saisis dans l'app. L'extension agit dans le navigateur où l'utilisateur est déjà connecté.
- **[codé] 10/11** Appairage par code depuis le dashboard (ou en un clic en local). **Édition navigateur (25/11)** : pas
  d'appairage, l'extension est rent ; son popup dit « ready », ses chiffres, « Open rent » (§1).
- **[codé] 25/11** **La confirmation d'envoi ne se lit plus dans « Envoyer »** : « message envoyé » se cherche sans
  « envoyer » (`envoye(?!r)`, Leboncoin, PAP, La Carte des Colocs, Lokaviz). Une étiquette « Votre message » à côté du
  bouton « Envoyer » se lisait « message envoyer » avant le clic : la confirmation semblait déjà là, l'envoi finissait
  « incertain » (trouvé par le test de bout en bout ; ne se trompe jamais dans le sens d'un double envoi). Vaut pour
  les deux éditions : à reporter sur `main` (extension 0.2.7) avec l'accord de l'utilisateur.
- **[codé] 11/11** L'extension lit aussi les **conversations** des plateformes (fil d'une candidature, boîte de
  réception) pour trouver les réponses. La Carte des Colocs : `https://www.lacartedescolocs.fr/inbox/`.
- **[codé] 12/11** Le serveur voit quelle version de l'extension tourne ; après une modification, l'utilisateur doit
  la recharger (Firefox : `about:debugging` → Recharger).
- **[codé] 28/11 Connexion aux plateformes : supposée, vue au moment d'envoyer** (« it will suppose it's connected and in
  case he finds out when he tries to send an application, he will mark it as not connected and notify the user… with a
  different color and shape »). Plus de bouton « Vérifier mes connexions » (dashboard, popup) et plus aucun onglet ouvert
  pour vérifier.

  | Situation | Ce qu'on fait | Pourquoi |
  |---|---|---|
  | Plateforme jamais vue | « supposé connecté » : les envois partent | |
  | Un envoi tombe sur une page de connexion | la candidature attend dans l'onglet (comme avant) ; la plateforme passe « déconnecté » ; **une** notification « Connecte-toi à … » (niveau `login`), un bandeau ambre à rayures avec une clé sur chaque page, une notification du navigateur avec une clé qui ramène à l'onglet ; pas de second « … a besoin de toi » | une chose que seul l'utilisateur peut faire, pas une nouvelle |
  | D'autres envois pendant ce temps | Auto attend sur cette plateforme (sans identifiant enregistré) ; pas de nouvelle notification | rien n'est écrit dans le vide |
  | Retour | un envoi qui marche, une page de la plateforme vue connectée en naviguant, ou « C'est fait, je suis connecté » : la plateforme redevient supposée, le bandeau et la notification disparaissent | |
  | Une page de connexion vue en naviguant | ne dit plus rien (avant : « déconnecté ») | elle ne prouve rien sur l'envoi |
- **[codé] 13/11 Cookies trop gros : l'extension le voit et le répare.** Un site refuse toutes ses pages (« Size of a
  request header field exceeds server limit ») quand ses propres cookies dépassent ce que son serveur accepte
  (environ 8 000 octets). PAP y arrive seul : il garde dans des cookies la liste des annonces contactées
  (`a_ete_contacte`, 4 Ko) et le dernier message, donc chaque candidature les fait grossir. Vaut pour les 5
  plateformes (détection générique : Apache, nginx, réponse 431).

  | Situation | Ce qu'on fait | Pourquoi |
  |---|---|---|
  | rent va ouvrir une page et les cookies du site dépassent 6 000 octets | on retire les plus gros jusqu'à 3 500, avant d'ouvrir | la candidature n'échoue jamais pour ça |
  | Une page d'un site répond « en-têtes trop gros » (rent ou l'utilisateur qui navigue) | on retire les plus gros, bannière, notification, la page se recharge seule | les plus gros sont des listes, pas la session : on reste connecté, on garde le passage Cloudflare |
  | Le site refuse encore dans les 10 minutes | on retire tous les cookies du site (il faudra se reconnecter) | dernier recours |
  | Il refuse toujours | on s'arrête : bannière qui dit quoi faire, la candidature passe en échec avec la raison | jamais de boucle de rechargement |
  | La page d'erreur arrive juste après le clic sur Envoyer | on ne recharge pas, l'envoi reste « incertain » | ne jamais envoyer deux fois |

  Conséquence acceptée : PAP oublie sa liste « déjà contacté » ; rent a la sienne (une candidature par logement).
  Le journal ne reçoit que le nom et la taille des cookies, jamais leur contenu.

## 6. Messages et réponses

- **[codé] 10/11** rent collecte les réponses. La boîte **Messages** ne montre une conversation **que si l'autre côté
  a répondu** (sinon trop de conversations inutiles).
- **[codé] 10/11** On peut voir la conversation, répondre **à la main**, **avec l'aide de l'IA** (suggestion), ou en
  **réponse automatique jusqu'à obtenir une visite**. La réponse automatique n'utilise que les faits du Dossier,
  propose les disponibilités de visite, accepte un créneau qui convient, puis s'arrête.
- **[codé] 10/11** Au plus 4 réponses automatiques par conversation, puis la main passe à l'utilisateur ; toute
  question inhabituelle passe aussi la main.
- **[codé] 11/11** **Toutes** les candidatures envoyées sont suivies (45 derniers jours), y compris les réponses
  arrivées avant que la fonctionnalité existe : l'extension parcourt la boîte de réception de la plateforme.
- **[codé] 12/11** Une conversation est reliée à une candidature par : le lien de l'annonce, sinon le titre, sinon
  **les chiffres** (surface à ±1,5 m², pièces, loyer à ±5 %), **quelle que soit la langue** de la plateforme.

  | Situation | Ce qu'on fait | Pourquoi |
  |---|---|---|
  | Le propriétaire répond sur Leboncoin ou La Carte des Colocs | l'extension lit le fil, la conversation apparaît dans Messages | |
  | Réponse par e-mail (PAP, Lokaviz, réponse directe) | lue par IMAP ; on répond par SMTP depuis la boîte de l'utilisateur | ces plateformes répondent par e-mail |
  | Message automatique de la plateforme, carte du vendeur | ignoré | ce n'est pas une réponse |
  | Conversation sur une annonce sans candidature dans rent | pas stockée | voir question ouverte Q1 |
  | Deux candidatures correspondent aussi bien | pas reliée, sauf si c'est le même logement publié deux fois (même titre, même loyer) | ne jamais mélanger deux conversations |
  | La plateforme est en anglais (« Apartment with 3 rooms · 63 m² ») | reliée par les chiffres | nos titres sont en français |
  | Une visite est convenue | la réponse automatique s'arrête, statut « visite » | l'utilisateur reprend la main |

- **[codé] 18/11 La vérification des réponses se règle et se coupe** (Settings → Replies & visits → « Check for
  replies » : toutes les 15 min, 30 min (par défaut, comme avant), 1 h, 3 h, ou Off). Elle règle les onglets
  d'arrière-plan que l'extension ouvre pour relire les fils et parcourir les boîtes de réception (Leboncoin, La Carte
  des Colocs). Quand c'est coupé, la page Messages le dit.

  | Situation | Ce qu'on fait | Pourquoi |
  |---|---|---|
  | Off | aucun onglet ouvert pour relire un fil ou une boîte de réception | c'est ce qu'on coupe |
  | Off, e-mail « vous avez un nouveau message » | la notification « Reply » arrive quand même, aucun onglet ne s'ouvre ; la demande n'est pas gardée pour plus tard | rallumer ne doit pas ouvrir tous les fils d'un coup |
  | Off, l'utilisateur ouvre lui-même une conversation | elle est lue et rangée comme avant | ça n'ouvre rien, c'est gratuit |
  | Off, une réponse écrite à la main ou en auto | elle part quand même | envoyer n'est pas vérifier |
  | Off, réponse par e-mail (PAP, Lokaviz, réponse directe) | lue comme avant | pas d'onglet ; pour l'arrêter, retirer la boîte mail |
  | Crous | rien | pas de conversation |

## 7. Alertes et notifications

- **[codé] 10/11** Canaux : dans l'app, ntfy, webhook, e-mail ; heures calmes réglables. Telegram plus tard (§1).
- **[codé] 10/11** Alerte en quelques minutes pour une annonce qui dépasse le score minimal de la recherche.

## 8. Carte

- **[codé] 10/11** Vue carte des annonces : à l'adresse, ou dans sa zone quand l'adresse n'est pas précise.
- **[codé] 10/11** Couches activables : métro, RER, tram, Vélib (stations et lignes).
- **[codé] 10/11** En créant une alerte, on choisit exactement les zones sur la carte (arrondissements de Paris,
  communes, zones dessinées).
- **[codé] 28/11 La carte d'une recherche couvre la France** : elle s'ouvre sur toute la France (ou sur ce que la
  recherche a déjà) ; une ville cherchée (nom ou code postal) est zoomée et **dessinée avec ses limites**, et les autres
  villes de son département se cliquent autour (puce « département 80 (Amiens) », retirable) ; « Tout Paris » seulement
  quand Paris est à l'écran ; « Toute la France » ramène la vue. Une ville dont les limites ne sont pas arrivées
  (geo.api.gouv.fr muet) reste un point. Rien de choisi = Paris (comme avant), dit sous la carte.
- **[codé] 28/11 (0.8.0) Une ville choisie se voit toujours avec ses limites, jamais comme un point** (« the green point… it's
  not clear at all… it should show the zone with its border, like an arrondissement »). Vu chez l'utilisateur : Amiens
  en point vert, très probablement une extension 0.6.0 sous un dashboard déjà à jour (la 0.6.0 ne connaît les limites
  que de l'Île-de-France), non vérifié dans son navigateur.

  | Situation | Ce qu'on fait | Pourquoi |
  |---|---|---|
  | Une ville choisie | ses propres limites demandées tout de suite (une requête, 14 Ko pour Amiens) et **gardées avec la recherche** : dessinée comme un arrondissement, même hors ligne | avant : dépendait du chargement de tout le département (3,4 Mo pour la Somme) |
  | Les autres villes du département | chargées en fond, seulement pour cliquer les voisines | un bonus, pas une condition |
  | Limites pas encore arrivées | contour en pointillés « limites en cours de chargement » ; échec = « Réessayer » ; **plus jamais de point** | un point dit « quelque part par là », la recherche couvre toute la ville |
  | Dashboard plus récent que l'extension | bandeau « Recharge l'extension » sur chaque page | le dashboard se met à jour seul, l'extension non : un écart donne une carte bizarre au lieu d'un message clair |
- **[codé] 28/11 (0.8.0) Un département se choisit par ses villes, jamais en entier** (« for a big département that has
  multiple cities it's a lot, we should ask the user which cities he wants in this département »). Le champ de recherche
  propose aussi les départements (« Somme · département ») : la carte zoome dessus, dessine ses villes avec leurs limites
  et demande « Choisis tes villes dans la Somme » (les plus grandes en raccourcis) ; rien n'est choisi tant qu'on ne
  clique pas. Pas de zone « département entier » : trop d'annonces pour un grand département, et La Carte des Colocs et
  Lokaviz ne savent pas chercher un département.
- **[codé] 28/11 Vitesse de la carte du fil** : les étiquettes de prix se recalculent à la fin d'un mouvement (plus à
  chaque image), seulement à l'écran, 350 au plus ; zoom maximal 17,9 : des annonces au même point restent une bulle, et
  un clic sur la bulle les liste (« 3 au même endroit »). Mesuré dans Chromium sur les 2 944 annonces de l'utilisateur :
  9 crans de zoom au centre de Paris, 0 tâche longue, 0 image de plus de 50 ms, au plus 106 étiquettes à l'écran.

## 9. Comptes et réglages

- **[codé] 10/11** Inscription, connexion, sessions (liste et déconnexion), changement et réinitialisation du mot de
  passe (si SMTP configuré), suppression du compte.
- **[codé] 10/11** Page Admin (édition hébergée) : problèmes de configuration, utilisateurs (désactiver, admin),
  réglages de l'application. Les sources ne se modifient que par un admin.
- **[codé] 10/11** Les clés et mots de passe enregistrés (clé IA, IMAP, clé PRIM) sont chiffrés et jamais réaffichés.

## 10. Questions ouvertes

- **Q1 [à trancher] 12/11** Conversations commencées **hors de rent** sur une annonce que rent ne connaît pas comme
  candidature : aujourd'hui elles sont ignorées, donc leurs réponses n'apparaissent pas dans Messages.
  *Recommandation* : quand l'annonce existe dans rent, créer une candidature « contactée à la main » et suivre la
  conversation ; sinon continuer à l'ignorer.
- **Q2 [à trancher] 12/11** Réponse automatique **activée par défaut** sur les nouvelles conversations ? Aujourd'hui
  non (réglage). *Recommandation* : laisser non par défaut, proposer de l'activer à la première réponse reçue.
- **Q6 [à trancher] 13/11** Les sous-locations La Carte des Colocs ont leurs dates dans une description coupée par
  la plateforme : la durée n'est connue que quand le texte tient dans l'extrait. *Recommandation* : lire la fiche
  complète des sous-locations seulement (une requête de plus par sous-location), pour ceux qui les acceptent.
- **Q9 [à trancher] 22/11** Le rattrapage a mis dans le fil **19 studios PAP** (« studio max 1000 ») et **3 chambres
  La Carte des Colocs** (« Chambre en coloc ≤ 900€ ») que rent n'avait jamais vus, publiés du 18 au 22/11 ; plus 13
  pour « 3 room appartement ». Importés en silence : rien n'est parti. *Recommandation* : les regarder dans le fil
  (vue Matches) et envoyer à la main ceux qui plaisent, plutôt qu'un envoi automatique en bloc (annonces de
  plusieurs jours, déjà beaucoup de candidats). **Leboncoin (22/11, soir)** : 141 annonces de Paris jamais vues (4 derniers
  jours) importées de la même façon : **19 pour « Chambre en coloc », 37 pour « studio max 1000 »**, 8 pour « 3 room
  appartement ». 8 d'entre elles avaient été mises en file par erreur puis retenues : l'utilisateur en a envoyé 5 à la
  main et retiré 3.
- **Q7 [à trancher] 13/11** Les deux recherches existantes sont en Auto depuis avant la règle d'armement : elles
  restent armées. *Recommandation* : les repasser en Brouillon puis réarmer avec l'aperçu.
- **Q11 [à trancher] 23/11** **Saint-Denis n'est jamais cherché sur PAP** (les deux recherches qui le demandent). La
  boîte de recherche de PAP le nomme « Saint-Denis (93) » (le département, pas un code postal) ; rent n'accepte qu'un
  nom suivi d'un code postal (`pick_place` : « Clichy (92110) »), donc il a retenu « pas de lieu PAP » et ne le
  demande plus. Vu depuis la boîte de recherche de PAP elle-même, le 23/11. *Recommandation* : accepter aussi
  « Nom (département) » quand le département est celui de la commune, et redemander les communes retenues « sans
  lieu ». Concerne le rent Python (`main`) et l'édition navigateur (même règle portée).
- **Q12 [à trancher] 23/11** **Surveiller depuis le téléphone, en arrière-plan.** Android : une tâche système toutes les
  15 min au mieux (WorkManager), ou un service de premier plan (une notification permanente « rent surveille »)
  pour 5 à 10 min ; iPhone : c'est iOS qui décide quand l'appli peut travailler (souvent des heures d'écart), donc pas de
  surveillance fiable. *Recommandation* : Android : le service de premier plan, seulement pendant les heures choisies
  par l'utilisateur ; iPhone : l'appli lit les plateformes quand on l'ouvre, et la surveillance continue reste sur le
  PC (édition navigateur) avec les alertes envoyées au téléphone.
- **Q13 [à trancher] 23/11** **Le téléphone et le PC ensemble.** Sans serveur, chaque appareil a sa propre base : deux
  moteurs qui s'ignorent, avec le risque d'envoyer deux fois au même logement. *Recommandation* : un seul appareil
  envoie (celui où l'extension est appairée) ; l'autre surveille et alerte ; l'échange entre les deux plus tard (il
  demande un petit relais).
- **Q14 [à trancher] 24/11** La réparation des doublons a remis dans le fil **29 annonces** qui passent vos recherches
  (15 PAP, 8 Leboncoin, 5 La Carte des Colocs, 1 Lokaviz), en silence. **5** auraient été envoyées par l'Auto si
  elles n'avaient pas été repliées : PAP r466300211 (11e, 730 €, 14 m², vue le 24/11 à 15:31 UTC), PAP r466202529
  (19e, 641 €), Leboncoin 3316109054 (11e, 765 €), Leboncoin 3315917809 et 3314059125 (colocations Saint-Denis 590 €
  et 18e 700 €). *Recommandation* : les envoyer (Auto les aurait envoyées ; aucune n'a encore de candidature), la plus
  récente d'abord ; les 24 autres restent à regarder dans Feed > Matches.

- **Q15 [tranché 30/11 : Vercel, à findrent.fr, §1]** ~~**Mettre le dashboard dans l'extension**~~ (une page de l'extension) au lieu de `localhost:5180`
  puis Vercel. *Pour* : plus aucun serveur à lancer (aujourd'hui `npm run dev`), plus de pont ni de liste d'adresses
  autorisées, même installation pour tout le monde, marche hors ligne. *Contre* : chaque changement du dashboard =
  nouvelle version de l'extension (revue du store). *Recommandation* : oui pour l'édition navigateur ; Vercel ne sert
  plus qu'à la page de présentation.

- **Q16 [à trancher] 26/11** **Passer du rent Python à l'édition navigateur.** Les deux bases s'ignorent : un export
  ancien fait passer pour nouvelles des annonces que le Python a déjà contactées après l'export (le replay : 30 envois
  Auto, tous déjà faits par le Python ce jour-là). *Recommandation* : une seule recette, écrite à l'écran d'import :
  arrêter le rent Python, exporter, importer tout de suite ; tant qu'il tourne (détecté sur ce PC), l'Auto du navigateur
  attend (codé). Un rent Python ailleurs (autre port, autre PC) n'est pas détecté : à dire à l'écran.

## 11. Journal des décisions

| Date | Décision | Section |
|---|---|---|
| 09/11 | Interface propre + API ; bot Telegram plus tard | §1 |
| 09/11 | 5 plateformes ; alertes e-mail des plateformes utilisées, Crous et Lokaviz surveillés par rent | §1 |
| 09/11 | Alerte / Brouillon / Auto par plateforme dans chaque recherche | §3 |
| 10/11 | IA : Grok + modèles gratuits avec API, chaîne avec repli | §1 |
| 10/11 | Carte : annonces, transports, choix des zones d'une alerte | §8 |
| 10/11 | App hébergée multi-utilisateur, login, sécurité ; `.env` = app seulement | §1, §9 |
| 10/11 | Envoi uniquement par l'extension dans le navigateur de l'utilisateur ; mots de passe jamais sur le serveur | §2, §5 |
| 10/11 | Statut mis à jour + explication en direct ; Auto possible sans IA ni contrôle anti-arnaque | §4 |
| 10/11 | Rattrapage des correspondances Auto non contactées sur 6 h | §4 |
| 10/11 | Messages : seulement les conversations avec réponse ; réponse manuelle, IA, ou auto jusqu'à la visite | §6 |
| 11/11 | Détection « déjà contacté hors de l'app » avant d'envoyer | §4 |
| 11/11 | Tous les filtres possibles dans les recherches | §3 |
| 11/11 | File d'attente par plateforme, plateformes en parallèle | §4 |
| 11/11 | Les messages automatiques des plateformes ne sont jamais des réponses ; toutes les candidatures envoyées sont suivies | §2, §6 |
| 11/11 | Détails de l'annonce dans la candidature | §4 |
| 12/11 | Liaison des conversations par les chiffres, quelle que soit la langue | §6 |
| 12/11 | Une remarque vaut pour toutes les surfaces ; pas de tiret long dans les textes visibles (persona.md) | §2 |
| 13/11 | « build them all at once » : les recommandations Q3, Q4, Q5 valent réponse (Auto à l'armement, exigé non mentionné gardé, sous-locations exclues par défaut) | §3, §4 |
| 13/11 | Auto armé par recherche avec aperçu ; exclusions à trois niveaux ; Presque ; secteurs à budget | §3 |
| 13/11 | Lieux (fréquence, moment, favori), meilleur trajet, score en trois parties, préférences héritées | §3 |
| 13/11 | Cookies trop gros (PAP refuse le navigateur) : l'extension détecte et répare, les plus gros d'abord | §5 |
| 18/11 | Vérification des réponses réglable et désactivable (Off / 15 min / 30 min / 1 h / 3 h) | §6 |
| 18/11 | Version courte d'un modèle : choisie avant l'envoi (limite connue de la plateforme, limite lue sur la page), jamais après un échec | §4 |
| 18/11 | Plusieurs versions courtes par modèle, plateforme facultative, écrites à la main ou proposées par l'IA ; l'applier choisit la mieux adaptée | §4 |
| 18/11 | Limite trouvée avant l'envoi (boîte, compteur, relecture, limite apprise par plateforme), sauts de ligne comptés 2 ; texte modifié à la main jamais remplacé ; même contrôle pour les réponses ; renvoi des échecs « trop long » ; réponses par version | §4 |
| 18/11 | Refus explicite « trop long » après « Envoyer » → version suivante sur la même page ; les 4 PAP incertaines : bouton par candidature, jamais automatique | §4 |
| 18/11 | Versions courtes sur toutes les surfaces ; réponses par version sur la page Modèles | §4 |
| 18/11 | Jamais une rue inventée par le géocodeur ; une annonce connue par son quartier va à la station que son texte nomme | §3 |
| 21/11 | Surveillance : jamais de rafale après un refus ; hors ligne ≠ panne (essai chaque minute, sans alerte) ; rattrapage par les pages suivantes après un trou ; PAP une seule recherche « appartement », Paris + communes (choix de Claude pour corriger les annonces ratées, à revoir si besoin) | §3 |
| 21/11 | « fix this problem » (Leboncoin bloqué) : rent se présente comme l'appli iPhone, sans visite du site ni cookie DataDome renvoyé | §3 |
| 21/11 | Q8 tranchée par l'utilisateur dans Sources : Leboncoin vérifié toutes les **3 min** (au lieu d'1 h) | §3 |
| 22/11 | Leboncoin « 24 h sans rien » : Paris + communes par code postal, jamais de cercle dans la même requête ; zone dessinée = les lieux qu'elle couvre ; contrôle de couverture (Sources + notification) ; une annonce importée en silence n'est jamais envoyée par Auto, même datée du jour | §2, §3 |
| 22/11 | « don't miss anything » : chaque passage relit jusqu'au dernier passage complet (date de la plateforme, ou ordre de la liste précédente pour PAP) ; La Carte des Colocs lue par lots de 30 ; annonces ratées rattrapées en silence (Q9) | §3 |
| 23/11 | Édition navigateur (sans backend Python ni serveur, base dans le navigateur), dashboard sur Vercel, sans e-mail, sur la branche `browser-edition` ; moteur dans l'extension et preuve d'un jour proposés ; mobile : Q10 | §1, §10 |
| 23/11 | Les documents vivants sont suivis par git (chaque branche a sa version) | persona |
| 23/11 | « lets do webapp and the mobile app for later, go ahead and start » : moteur dans l'extension, preuve d'abord ; mobile plus tard (Q10 tranchée) | §1 |
| 23/11 | Preuve mesurée dans Chromium : les 5 plateformes répondent au navigateur ; Lokaviz et Leboncoin depuis un onglet du site, les autres depuis le fond ; un site qui refuse le fond passe en onglet tout seul (choix de Claude, à revoir si besoin) | §1 |
| 23/11 | « start other brunch of mobile version », « could work for both » : appli Capacitor Android + iPhone, branche `mobile-edition` depuis `browser-edition` ; outils Android installés sur ce PC (accepté) ; Q12, Q13 ouvertes | §1, §10 |
| 23/11 | Pousser `browser-edition` et `mobile-edition` sur GitHub (`main` reste local) ; un dossier par branche (`rent`, `rent-browser`, `rent-mobile`) | §1 |
| 23/11 | Préparer une candidature dans l'édition navigateur (identique au Python sur 40 annonces) ; relier l'extension = la base dans l'extension (proposé) | §1 |
| 23/11 | Rent Python arrêté ; base exportée et importée dans le navigateur (IndexedDB), dashboard sans connexion ; correction PAP aussi dans l'appli mobile | §1 |
| 23/11 | PAP lu en entier à chaque passage, en tranches de prix (la règle du 22/11 « ordre du passage précédent » était fausse) ; les 7 annonces Auto du premier passage envoyées (« Let Auto send them ») | §3 |
| 23/11 | « I want that rent browser start off my current db » : le moteur part de la base actuelle (annonces connues, dernière lecture par plateforme, ordre et lieux PAP) ; reprise des candidatures, recherches, Dossier proposée pour quand l'édition aura sa base | §1 |
| 24/11 | Le même logement sur deux plateformes = mêmes chiffres **et** même texte ; dans le doute « peut-être le même » (montré, l'Auto retient si l'autre a déjà été contacté) ; les 179 annonces repliées à tort dépliées en silence (« find the problem and fix it », PAP r466300211) | §2, §3, Q14 |
| 30/11 | findrent : dépôt privé `AbdoKujo/findrent`, dashboard sur Vercel à `https://findrent.fr`, l'extension ne répond qu'à cette adresse (et à la copie locale) ; Q15 tranchée | §1, Q15 |
| 28/11 | Codé (0.8.0) : ville choisie = ses limites gardées avec la recherche, jamais un point ; bandeau si l'extension est plus ancienne ; un département par ses villes ; fenêtre « Tes lieux à … » ; un lieu ne compte qu'à moins de 60 km ; « quartier que j'aime » | §3, §8 |
| 28/11 | Un département se choisit par ses villes (la carte les propose), jamais en entier (décidé) | §8 |
| 28/11 | Une ville choisie : ses limites gardées avec la recherche, jamais un point ; bandeau si l'extension est plus ancienne que le dashboard (décidé) | §8 |
| 28/11 | master 0.7.0 : rent démarre seul dans le navigateur (plus d'import), plus de Python à l'écran, carte de France avec limites des villes, carte du fil rapide, secteur le plus précis, « Ne jamais me montrer » par thème (10 nouvelles), connexion supposée vue à l'envoi, pause dans « À envoyer » | §1, §3, §5, §8 |
| 27/11 | Branche `master` (version prête) : non prêt caché + rubrique Bientôt ; toute la France ; français par défaut + anglais ; import d'une adresse ; recherche du fil ; candidature sur le fil ; glisser-déposer ; message simple ; préférences dans Recherches ; Indispensable / Un plus / Ne jamais | §1 |
| 26/11 | Vérifié : mêmes annonces trouvées et mêmes décisions que le rent Python (331 annonces, 1 324 correspondances, 42 alertes, 30 envois Auto) ; le géocodage d'une rue et la station nommée portés (0.5.1) | §1 |
| 26/11 | Proposé (codé par sécurité) : l'Auto du navigateur attend tant que le rent Python tourne sur ce PC, et n'envoie jamais ce qui a été trouvé pendant ce temps | §1, Q16 |
| 26/11 | Scores, alertes et Auto dans l'extension (calcul identique au Python sur 12 016 correspondances) ; backlog et annonces du Python jamais envoyés seuls | §1 |
| 26/11 | L'extension surveille les 5 plateformes (plan identique au Python) ; nouvelles annonces gardées sans score, jamais alertées ni envoyées | §1 |
| 26/11 | Export complet ou rien (par identifiants, comptes vérifiés) ; une vieille copie de la page n'est plus proposée en premier | §1 |
| 25/11 | Édition navigateur : l'extension est rent (base, API, envoi), sans appairage, seulement depuis le dashboard ; module séparé de l'extension Python ; import qui n'envoie jamais rien ; avertissement « données de plus de 6 h » ; sauvegarde ; confirmation d'envoi sans « envoyer » | §1, §5, Q15 |
| 24/11 | Le fil ne coupe plus en silence (« 538 listings, 150 shown », « Show more ») et la recherche trouve une annonce par son lien ou son numéro (« I don't see it in the standard version ») | §2 |
