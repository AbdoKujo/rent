# Ce qu'il faut pour la production : rent

> Ce qui est **nécessaire pour héberger rent pour d'autres utilisateurs** mais volontairement pas fait tant que rent
> tourne pour moi seul. Une ligne par point. Quand un point est fait : le cocher et déplacer sa règle dans `regle.md`.

| ✓ | Ce qui manque | Pourquoi | Ce que rent fait aujourd'hui | Statut |
|---|---|---|---|---|
| ☐ | **Extension publiée** (Firefox AMO signée, Chrome Web Store, Edge) | un utilisateur ne peut pas recharger un module temporaire à chaque démarrage | module temporaire chargé par `about:debugging` ; `extension.md` explique l'installation | à faire |
| ☐ | **Mise en ligne** : serveur, nom de domaine, HTTPS | sans ça personne d'autre ne peut l'utiliser | `Dockerfile` + `docker-compose.yml` (Postgres, API, worker, Caddy) prêts et testés en local | prêt, pas déployé |
| ☐ | **PostgreSQL** comme base | SQLite ne tient pas plusieurs écritures en parallèle pour des milliers d'utilisateurs | SQLite avec `BEGIN IMMEDIATE` ; PostgreSQL supporté (`DATABASE_URL`) | prêt, pas utilisé |
| ☐ | **Sauvegardes** automatiques de la base et des documents | les dossiers des utilisateurs (pièces d'identité, bulletins) ne doivent pas se perdre | sauvegarde manuelle de `rent.db` avant les migrations | à faire |
| ☐ | **SMTP de l'application** (réinitialisation du mot de passe, alertes e-mail) | sans SMTP, « mot de passe oublié » est désactivé | réinitialisation désactivée si `SMTP_HOST` est vide | à configurer |
| ☐ | **Vérification de l'e-mail** à l'inscription | éviter les faux comptes et les fautes de frappe dans l'adresse | pas de vérification | à faire |
| ☐ | **Limiteur de requêtes partagé** (Redis) | le limiteur est en mémoire : avec plusieurs processus API il ne compte plus juste | limiteur en mémoire, un seul processus API | à faire si plusieurs processus |
| ☐ | **Documents chiffrés au repos** ou stockage objet (S3) | ce sont des données très sensibles | fichiers dans `data/documents/`, contrôle d'accès par utilisateur, quota | à faire |
| ☐ | **Coût des clés IA partagées** : quota par utilisateur | les clés de l'app sont utilisées par tout le monde | chaîne de fournisseurs, clés de l'utilisateur d'abord | à faire |
| ☐ | **Surveillance** : erreurs (Sentry ou équivalent), disponibilité, alertes si un crawl casse | savoir qu'une plateforme a changé avant les utilisateurs | page Sources (dernier passage, erreurs), journaux du worker, `data/debug/` | à faire |
| ☐ | **Plusieurs workers** (crawl et envoi répartis) | un seul worker à la fois aujourd'hui (battement de cœur) | un worker, « crawl once, match many » | à faire si la charge l'exige |
| ☐ | **Mentions légales, CGU, politique de confidentialité, RGPD** (export et suppression des données, durée de conservation) | obligatoire pour héberger des données personnelles d'autres personnes | suppression du compte disponible | à faire |
| ☐ | **Conditions des plateformes** pour un usage par d'autres utilisateurs | à revoir avant d'ouvrir le service | usage personnel | à revoir |
| ☐ | **Crawl depuis un serveur** (21/11) : l'adresse IP d'un hébergeur face à DataDome (Leboncoin) et Cloudflare (PAP) | hébergé, rent ne dort plus (fin des annonces ratées pendant la veille du PC), mais les anti-bots traitent bien plus durement une IP de serveur qu'une connexion à domicile | crawl depuis le PC de l'utilisateur (IP résidentielle) ; une requête par refus, attente 10 min puis 1 h | à mesurer avant d'ouvrir : un essai Leboncoin et PAP depuis le serveur choisi ; sinon crawler par une IP résidentielle ou par l'extension |
| ☐ | **Limites de message apprises : ne croire qu'un rapport confirmé** (18/11) | elles sont partagées par tous : l'extension d'un seul utilisateur (bug ou malveillance) change la version montrée dans les brouillons de tout le monde | la dernière limite rapportée gagne ; la page est vérifiée avant chaque envoi, donc rien ne part trop long ni coupé | à faire : n'adopter une limite qu'après deux rapports d'utilisateurs différents, garder l'historique |
