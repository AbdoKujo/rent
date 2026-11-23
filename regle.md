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
- **[codé] 13/11 L'éditeur a deux sections** : « I want » et « I don't want ». Les mots à éviter et les équipements à
  éviter sont dans la seconde.
- **[codé] 13/11 Presque (« Nearly »)** : une annonce qui rate **une seule** exigence de peu (jusqu'à 5 % au-dessus du
  budget, 1 m² ou 5 % sous la surface, 300 m hors zone, 10 % au-dessus d'un trajet maximal) est montrée à part dans
  le fil, jamais notifiée, jamais envoyée.

### Secteurs à budget (13/11)

- **[codé] 13/11** Un **secteur** est un groupe nommé de zones de la recherche (arrondissements, communes, zones
  dessinées) avec son budget. Toute zone hors secteur utilise le budget de la recherche (pas de plafond global à part).

  | Situation | Ce qu'on fait | Pourquoi |
  |---|---|---|
  | Annonce dans deux secteurs | le budget le plus haut s'applique, le secteur est nommé dans l'explication | l'utilisateur a dit qu'il paierait ce prix là |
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
  | PAP (pas de date sur les cartes) | 3 annonces de suite, dans le même ordre que dans la liste du passage précédent | 12 pages |
  | Première lecture d'une liste | la page est surtout connue | idem |

  Les 3 h de marge couvrent la modération (une annonce Leboncoin apparaît parfois une heure après sa date). Un
  passage dont une page profonde a échoué garde ce qu'il a lu mais **n'est pas « à jour »** : le suivant relit
  jusqu'au même point. En temps normal : une page.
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
- **[codé] 10/11** Appairage par code depuis le dashboard (ou en un clic en local).
- **[codé] 11/11** L'extension lit aussi les **conversations** des plateformes (fil d'une candidature, boîte de
  réception) pour trouver les réponses. La Carte des Colocs : `https://www.lacartedescolocs.fr/inbox/`.
- **[codé] 12/11** Le serveur voit quelle version de l'extension tourne ; après une modification, l'utilisateur doit
  la recharger (Firefox : `about:debugging` → Recharger).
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
