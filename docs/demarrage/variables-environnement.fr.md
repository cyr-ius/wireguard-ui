# Variables d'environnement

Toutes les variables sont lues par `AppSettings` (`backend/app/config.py`, `pydantic-settings`), soit depuis l'environnement, soit depuis un fichier `.env` à la racine du dépôt. Les noms ne sont pas sensibles à la casse.

## Sécurité / authentification

| Variable                       | Défaut                     | Description                                                                                                                                                                                                                                                                                    |
| ------------------------------ | -------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `ADMIN_USERNAME`               | `admin`                    | Identifiant du compte administrateur créé au premier démarrage.                                                                                                                                                                                                                                |
| `ADMIN_EMAIL`                  | `admin@wg.ui`              | Email associé à ce compte.                                                                                                                                                                                                                                                                     |
| `SECRET_KEY`                   | _(généré automatiquement)_ | Clé de signature des JWT. **Obligatoire en production** ; si absente, une clé aléatoire est générée une fois et persistée dans `SECRET_KEY_FILE`. L'application refuse de démarrer si ce fichier ne peut être ni lu ni créé. Les valeurs d'exemple des anciennes documentations sont ignorées. |
| `SECRET_KEY_FILE`              | `DATA_DIR/secret_key`      | Fichier de la clé générée (droits `0600`, créé de façon atomique pour que tous les workers utilisent la même clé).                                                                                                                                                                             |
| `TOKEN_EXPIRE_MINUTES`         | `60`                       | Durée de vie des tokens JWT (minutes). L'ancien nom `ACCESS_TOKEN_EXPIRE_MINUTES` est toujours lu.                                                                                                                                                                                             |
| `BCRYPT_ROUNDS`                | `12`                       | Coût de hachage bcrypt des mots de passe.                                                                                                                                                                                                                                                      |
| `JWT_ALGORITHM`                | `HS256`                    | Algorithme de signature des JWT de session : `HS256`, `HS384` ou `HS512` (toute autre valeur est refusée au démarrage).                                                                                                                                                                        |
| `RATE_LIMIT_ENABLED`           | `true`                     | Active le rate-limiting par IP sur l'API.                                                                                                                                                                                                                                                      |
| `RATE_LIMIT_MAX_REQUESTS`      | `100`                      | Nombre max de requêtes par IP sur `/api/*` par fenêtre fixe, comptées en base (partagées par tous les workers).                                                                                                                                                                                |
| `RATE_LIMIT_WINDOW_SECONDS`    | `60`                       | Durée de la fenêtre (secondes).                                                                                                                                                                                                                                                                |
| `RATE_LIMIT_AUTH_MAX_REQUESTS` | `5`                        | Limite plus stricte sur `/api/auth/login` et `/api/auth/token`, pour freiner le brute-force.                                                                                                                                                                                                   |
| `TRUSTED_PROXIES`              | _(vide)_                   | IP/CIDR des reverse-proxies de confiance, séparés par des virgules (ex. `172.16.0.0/12`). Nécessaire pour que les en-têtes `X-Forwarded-For`/`X-Forwarded-Proto` soient pris en compte — voir l'encadré ci-dessous.                                                                            |

!!! danger "TRUSTED_PROXIES derrière un reverse proxy"
Sans cette variable renseignée, deux effets de bord apparaissent derrière un reverse proxy TLS :

    - le cookie de session n'est pas marqué `Secure` (le proxy TLS n'est pas détecté) ;
    - le rate-limiting regroupe **tous** les clients sur l'IP du proxy, ce qui peut bloquer tout le monde après quelques requêtes.

## API / Application

| Variable                | Défaut        | Description                                                                                                                                                                                                                                                                                                          |
| ----------------------- | ------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `LOG_LEVEL`             | `INFO`        | Niveau de logs (`DEBUG`, `INFO`, `WARNING`…).                                                                                                                                                                                                                                                                        |
| `APP_VERSION`           | `Development` | Version affichée par l'application.                                                                                                                                                                                                                                                                                  |
| `SWAGGER_ENABLED`       | `false`       | Expose `/api/docs` (Swagger UI auto-hébergé) et `/api/openapi.json`.                                                                                                                                                                                                                                                 |
| `API_KEYS_ENABLED`      | `true`        | Active les Personal Access Tokens (PAT). Avec `false`, leur création est masquée et tous les tokens sont refusés, y compris ceux déjà émis.                                                                                                                                                                          |
| `UPDATE_CHECK_ENABLED`  | `true`        | Recherche une nouvelle version sur GitHub depuis la page À propos (appel sortant).                                                                                                                                                                                                                                   |
| `AUDIT_MAX_EVENTS`      | `10000`       | Nombre max d'événements conservés dans le journal d'audit (purge des plus anciens au-delà).                                                                                                                                                                                                                          |
| `AUDIT_RETENTION_DAYS`  | `90`          | Durée de rétention du journal d'audit, en jours.                                                                                                                                                                                                                                                                     |
| `AUDIT_SYSLOG_HOST`     | —             | Envoie aussi chaque événement d'audit à ce serveur syslog (facility `auth`, une ligne JSON par événement : date, action, acteur, cible, détails, IP, succès). Vide : pas d'envoi.                                                                                                                                    |
| `AUDIT_SYSLOG_PORT`     | —             | Port du serveur syslog. Vide : `6514` en `tls`, `514` en `udp` et `tcp`.                                                                                                                                                                                                                                             |
| `AUDIT_SYSLOG_PROTOCOL` | `udp`         | `udp` ou `tcp` (en clair ; messages séparés par un saut de ligne en `tcp`), ou `tls` (RFC 5425 : chiffré, certificat et nom d'hôte du serveur toujours vérifiés, TLS 1.2 minimum). Un serveur injoignable ou non reconnu ne ralentit jamais une requête ; le journal d'audit en base est conservé dans tous les cas. |
| `AUDIT_SYSLOG_CA_FILE`  | —             | En `tls` : AC (PEM) qui signe le certificat du serveur syslog. Vide : les AC du système.                                                                                                                                                                                                                             |

## Base de données

| Variable        | Défaut                                                      | Description                                                                                                                                                                                                                  |
| --------------- | ----------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `DATABASE_URL`  | `sqlite+aiosqlite:////var/lib/wireguard-ui/wireguard_ui.db` | URL de connexion SQLAlchemy async. Accepte aussi un chemin brut, une URL `sqlite:///`, ou `postgres://`/`postgresql://` (converties automatiquement vers le driver async `asyncpg`). L'ancien nom `DB_PATH` est toujours lu. |
| `DATA_DIR`      | `/var/lib/wireguard-ui`                                     | Répertoire de données applicatives (DB par défaut, clé secrète générée).                                                                                                                                                     |
| `DATABASE_ECHO` | `false`                                                     | Journalise chaque requête SQL (débogage uniquement : les logs contiennent alors les paramètres des requêtes). L'ancien nom `DB_ECHO` est toujours lu.                                                                        |

## WireGuard

| Variable       | Défaut | Description                                                                                                                                       |
| -------------- | ------ | ------------------------------------------------------------------------------------------------------------------------------------------------- |
| `WG_AUTOSTART` | `true` | Démarre automatiquement le service WireGuard au lancement de l'application (voir [lifespan](../architecture/backend.md#4-cycle-de-vie-lifespan)). |

## OIDC

Une variable définie l'emporte sur la valeur enregistrée dans la page _OIDC_, dont le champ s'affiche alors verrouillé avec le nom de la variable. Une variable vide compte comme non définie. Le secret client n'est jamais renvoyé par l'API, qu'il vienne de l'environnement ou de l'interface.

| Variable                        | Défaut | Description                                                                         |
| ------------------------------- | ------ | ----------------------------------------------------------------------------------- |
| `OIDC_ENABLED`                  | —      | Active la connexion par le fournisseur d'identité (`true`/`false`).                 |
| `OIDC_ONLY`                     | —      | Refuse les connexions par mot de passe local (`true`/`false`) ; exige OIDC.         |
| `OIDC_ISSUER`                   | —      | URL de l'issuer, utilisée pour la découverte (`/.well-known/openid-configuration`). |
| `OIDC_CLIENT_ID`                | —      | Identifiant du client enregistré chez le fournisseur.                               |
| `OIDC_CLIENT_SECRET`            | —      | Secret du client. Jamais stocké en base quand il est défini ici.                    |
| `OIDC_REDIRECT_URI`             | —      | URL de retour, par ex. `https://wg.example.com/auth/callback`.                      |
| `OIDC_POST_LOGOUT_REDIRECT_URI` | —      | Page où le fournisseur renvoie l'utilisateur après la déconnexion.                  |
| `OIDC_SCOPE`                    | —      | Scopes demandés, par ex. `openid profile email`.                                    |

## Email (SMTP)

Même règle que pour OIDC : une variable définie l'emporte sur la page _SMTP_, dont le champ s'affiche verrouillé.

| Variable        | Défaut | Description                                                                                       |
| --------------- | ------ | ------------------------------------------------------------------------------------------------- |
| `SMTP_HOST`     | —      | Serveur SMTP.                                                                                     |
| `SMTP_PORT`     | —      | Port SMTP (1-65535).                                                                              |
| `SMTP_USERNAME` | —      | Identifiant du compte SMTP.                                                                       |
| `SMTP_PASSWORD` | —      | Mot de passe du compte SMTP. Jamais stocké en base ni renvoyé par l'API.                          |
| `SMTP_SECURITY` | —      | `none`, `starttls` (STARTTLS, port 587 en général) ou `tls` (TLS implicite, port 465 en général). |
| `SMTP_FROM`     | —      | Adresse expéditrice des emails. L'ancien nom `MAIL_FROM` est toujours lu.                         |

`MAIL_NAME`, documentée par les versions précédentes, n'a jamais été appliquée et est ignorée : réglez le nom de l'expéditeur dans la page _SMTP_.

## Proxy sortant

Les appels sortants (découverte et jetons OIDC, recherche de version sur GitHub) passent par les variables de proxy standard, lues telles quelles (sans préfixe). La connexion SMTP ne les utilise pas.

| Variable      | Défaut | Description                                                                 |
| ------------- | ------ | --------------------------------------------------------------------------- |
| `HTTP_PROXY`  | —      | Proxy des appels `http://`, par ex. `http://proxy.lan:3128`.                |
| `HTTPS_PROXY` | —      | Proxy des appels `https://`.                                                |
| `NO_PROXY`    | —      | Hôtes ou domaines joints directement, séparés par des virgules (`idp.lan`). |

## TLS

Sert le HTTPS depuis le conteneur lui-même, sans reverse proxy (image Docker uniquement : lues par `docker/entrypoint.sh`).

| Variable        | Défaut | Description                                                                                               |
| --------------- | ------ | --------------------------------------------------------------------------------------------------------- |
| `TLS_CERTFILE`  | —      | Certificat (PEM, avec sa chaîne). À définir avec `TLS_KEYFILE` pour servir le HTTPS sur le port 8000.     |
| `TLS_KEYFILE`   | —      | Clé privée (PEM) du certificat.                                                                           |
| `TLS_CLIENT_CA` | —      | AC (PEM) qui doit signer les certificats clients : chaque client doit alors en présenter un (TLS mutuel). |

## Réglages système (hôte Docker)

Ces `sysctl` ne sont pas des variables de l'application mais doivent être activés sur le conteneur pour que WireGuard fonctionne :

| Sysctl                               | Rôle                                                                               |
| ------------------------------------ | ---------------------------------------------------------------------------------- |
| `net.ipv4.ip_forward=1`              | Nécessaire pour relayer (router) le trafic des pairs vers l'interface principale.  |
| `net.ipv4.conf.all.src_valid_mark=1` | Nécessaire pour la validation des sources après marquage de paquets par WireGuard. |
