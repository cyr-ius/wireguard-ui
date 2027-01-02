# Routers (endpoints API)

Chaque router vit dans `backend/app/routers/` et est monté dans [`main.py`](../architecture/backend.md#5-routers) sous un préfixe `/api/<domaine>`. Sauf mention contraire, toutes les routes admin nécessitent la dépendance `get_current_admin` ([Authentification & sécurité](authentification.md)).

## `auth.py` — `/api/auth`

| Méthode | Route              | Accès       | Description                                                                                                                                                                                                                                                                                                                                                                                |
| ------- | ------------------ | ----------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `POST`  | `/token`           | Public      | Flux OAuth2 _password_ (formulaire) utilisé par Swagger UI.                                                                                                                                                                                                                                                                                                                                |
| `POST`  | `/login`           | Public      | Connexion JSON (`{username, password}`) — pose les cookies `access_token` (JWT, HttpOnly) et `csrf_token`.                                                                                                                                                                                                                                                                                 |
| `POST`  | `/logout`          | Authentifié | Efface les cookies de session, journalise l'événement si l'utilisateur était identifié.                                                                                                                                                                                                                                                                                                    |
| `GET`   | `/me`              | Authentifié | Profil de l'utilisateur courant.                                                                                                                                                                                                                                                                                                                                                           |
| `GET`   | `/config`          | Authentifié | Feature flags exposés au frontend (ex. `api_keys_enabled`).                                                                                                                                                                                                                                                                                                                                |
| `POST`  | `/change-password` | Authentifié | Change le mot de passe (refusé pour les comptes `oidc`, et si le nouveau est identique à l'actuel). Lève `must_change_password` : tant qu'il est actif (mot de passe choisi par la CLI ou un administrateur), toutes les autres routes sauf `/me`, `/me/theme` et `/config` répondent `403`. Un mot de passe actuel erroné compte comme un échec de connexion (voir le blocage du compte). |
| `PUT`   | `/me/theme`        | Authentifié | Mémorise le thème de l'utilisateur (`auto`, `light` ou `dark`), renvoyé dans `theme` du profil à la connexion suivante, sur tous les appareils.                                                                                                                                                                                                                                            |

Les connexions locales sont refusées avec `403` si `local_login_allowed()` renvoie faux (mode **OIDC-only** activé). Chaque tentative de connexion, réussie ou non, est journalisée via [`services/audit.py`](services.md#auditpy).

## `clients.py` — `/api/clients` (admin)

| Méthode  | Route                     | Description                                                                                                                                                                                                                                                                                                               |
| -------- | ------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `GET`    | `/`                       | Liste paginée des pairs, triés par nom (`limit`, `offset`) : `{items, total, enabled}`.                                                                                                                                                                                                                                   |
| `POST`   | `/`                       | Crée un pair : vérifie l'unicité (nom/email/IP), génère une paire de clés WireGuard et, si aucune n'est fournie, une clé pré-partagée (sauf si `generate_preshared_key` vaut `false`), réécrit `wg0.conf` et applique un _hot reload_ (`reload_peers`), envoie optionnellement l'email de configuration en tâche de fond. |
| `GET`    | `/suggest-ip`             | Renvoie la prochaine IP libre du réseau du serveur ([`services/ip_suggestion.py`](services.md#ip_suggestionpy)).                                                                                                                                                                                                          |
| `GET`    | `/utils/keypair`          | Génère une paire de clés WireGuard à la volée.                                                                                                                                                                                                                                                                            |
| `GET`    | `/utils/machine-ips`      | Liste les IP non-loopback de la machine hôte.                                                                                                                                                                                                                                                                             |
| `GET`    | `/{client_id}`            | Détail d'un pair.                                                                                                                                                                                                                                                                                                         |
| `PATCH`  | `/{client_id}`            | Mise à jour partielle ; réapplique la config serveur + hot reload. Une `preshared_key` omise est conservée, une valeur vide la supprime.                                                                                                                                                                                  |
| `DELETE` | `/{client_id}`            | Supprime le pair et retire son entrée de la configuration active.                                                                                                                                                                                                                                                         |
| `GET`    | `/{client_id}/config`     | Génère le fichier `.conf` du client et son QR code (base64). Journalisé : `client.config_exported`.                                                                                                                                                                                                                       |
| `POST`   | `/{client_id}/send-email` | Planifie l'envoi de la configuration par email, dans la langue demandée. Journalisé : `client.config_emailed`.                                                                                                                                                                                                            |

Toutes les mutations (`POST`/`PATCH`/`DELETE`) sont journalisées (`client.created`, `client.updated`, `client.deleted`) et déclenchent une réécriture de la configuration WireGuard via [`services/wireguard.py`](services.md#wireguardpy).

Ces routes ne renvoient jamais les clés privées et pré-partagées : `preshared_key_set` indique si une clé pré-partagée est enregistrée. Seuls `/{client_id}/config`, `/{client_id}/send-email` et l'email envoyé à la création les communiquent.

## `server.py` — `/api/server` (admin)

| Méthode  | Route               | Description                                                                                                                                                                                                   |
| -------- | ------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `GET`    | `/`                 | Configuration serveur actuelle (`404` si non configuré). La clé privée n'est pas renvoyée : `private_key_set` indique si elle est enregistrée.                                                                |
| `PUT`    | `/`                 | Crée ou remplace la configuration (adresse, port, clés, règles `PostUp`/`PostDown`), puis réécrit `wg0.conf`. Une `private_key` vide conserve celle enregistrée, si `public_key` ne change pas (`422` sinon). |
| `DELETE` | `/`                 | Supprime la configuration serveur enregistrée.                                                                                                                                                                |
| `POST`   | `/keypair`          | Génère une nouvelle paire de clés serveur.                                                                                                                                                                    |
| `POST`   | `/apply`            | Réécrit la config sur disque et **redémarre** le service WireGuard.                                                                                                                                           |
| `POST`   | `/service/{action}` | `start`, `stop` ou `restart` du service (`wg-quick`).                                                                                                                                                         |

## `settings.py` — `/api/settings` (admin)

Réglages globaux du VPN (`GlobalSettings`, ligne unique) : adresse d'`endpoint`, serveurs DNS, MTU, `PersistentKeepalive`, mode maintenance.

| Méthode  | Route    | Description                                                      |
| -------- | -------- | ---------------------------------------------------------------- |
| `GET`    | `/`      | Réglages actuels (créés avec des valeurs par défaut si absents). |
| `PATCH`  | `/`      | Mise à jour partielle.                                           |
| `DELETE` | `/reset` | Réinitialise aux valeurs par défaut.                             |

## `smtp.py` — `/api/smtp` (admin)

| Méthode  | Route    | Description                                                                    |
| -------- | -------- | ------------------------------------------------------------------------------ |
| `GET`    | `/`      | Configuration SMTP (le mot de passe n'est **jamais** renvoyé).                 |
| `PUT`    | `/`      | Met à jour la configuration ; conserve le mot de passe existant si non fourni. |
| `DELETE` | `/reset` | Réinitialise aux valeurs par défaut.                                           |
| `POST`   | `/test`  | Envoie un email de test en tâche de fond vers un destinataire donné.           |

## `oidc.py` — `/api/oidc`

| Méthode  | Route        | Accès  | Description                                                                                                                                                       |
| -------- | ------------ | ------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `GET`    | `/settings`  | Admin  | Réglages OIDC complets (dont `client_secret`).                                                                                                                    |
| `PUT`    | `/settings`  | Admin  | Met à jour les réglages ; refuse `oidc_only=true` si `enabled=false`.                                                                                             |
| `GET`    | `/config`    | Public | Config OIDC publique (sans secret), enrichie des endpoints `authorization`/`end_session` via la _discovery document_ de l'issuer.                                 |
| `POST`   | `/authorize` | Public | Démarre une connexion : renvoie l'URL d'autorisation de l'IdP et pose le cookie `oidc_flow` (`state`, `nonce`, `code_verifier` PKCE).                             |
| `POST`   | `/callback`  | Public | Échange le `code` d'autorisation (avec son `state`, vérifié avec le cookie `oidc_flow`) contre un JWT applicatif (voir [`services/oidc.py`](services.md#oidcpy)). |
| `DELETE` | `/reset`     | Admin  | Réinitialise les réglages OIDC.                                                                                                                                   |

## `users.py` — `/api/users` (admin)

| Méthode  | Route          | Description                                                                                                                                                                                                                                              |
| -------- | -------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `GET`    | `/`            | Liste paginée des utilisateurs avec leurs rôles (`limit`, `offset`) : `{items, total}`. Tri par `sort` (`username`, `email`, `auth_source`, `active`) et `order` (`asc`, `desc`) ; filtres `search` (nom d'utilisateur, nom, email), `active` et `role`. |
| `GET`    | `/utils/roles` | Liste les rôles disponibles.                                                                                                                                                                                                                             |
| `POST`   | `/`            | Crée un utilisateur (vérifie l'unicité username/email, hash du mot de passe).                                                                                                                                                                            |
| `GET`    | `/{user_id}`   | Détail d'un utilisateur.                                                                                                                                                                                                                                 |
| `PATCH`  | `/{user_id}`   | Mise à jour partielle.                                                                                                                                                                                                                                   |
| `DELETE` | `/{user_id}`   | Supprime un utilisateur.                                                                                                                                                                                                                                 |

Garde-fous importants :

- Un compte **OIDC** (`auth_source != "local"`) ne peut pas voir son email, nom ou mot de passe modifiés depuis cette API (gérés par l'IdP) — seuls les rôles et le statut `active` restent modifiables.
- Impossible de **désactiver ou rétrograder le dernier administrateur actif** (`ensure_not_last_active_admin` / vérification dans `update_user`).
- Impossible de **supprimer son propre compte** (`delete_user`).

## `audit.py` — `/api/audit` (admin, lecture seule)

| Méthode | Route | Description                                                                                                                                                                                                                                                                                 |
| ------- | ----- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `GET`   | `/`   | Liste paginée du journal d'audit (`limit`, `offset`) : `{items, total}`, du plus récent au plus ancien. Tri par `sort` (`created_at`, `action`, `actor_username`, `target`, `ip_address`, `success`) et `order` ; filtres `search` (action, utilisateur, cible, IP), `action` et `success`. |

## `pat.py` — `/api/pat` (utilisateur connecté)

Gestion des **Personal Access Tokens**, propres à chaque utilisateur (pas admin-only : chacun gère ses propres tokens). Désactivable globalement via `API_KEYS_ENABLED`.

| Méthode  | Route         | Description                                                                                                                                        |
| -------- | ------------- | -------------------------------------------------------------------------------------------------------------------------------------------------- |
| `GET`    | `/`           | Liste les tokens de l'utilisateur courant (jamais la valeur brute).                                                                                |
| `POST`   | `/`           | Émet un nouveau token — la valeur brute n'est renvoyée **qu'à la création**. Demande une session : un token ne peut pas en créer un autre (`403`). |
| `DELETE` | `/{token_id}` | Révoque un token.                                                                                                                                  |

## `status.py` — `/api/status` (tout utilisateur connecté)

Seul router accessible aux utilisateurs non-admin en dehors de `profile`/`about`.

| Méthode | Route             | Description                                                                                                                                                                                                                           |
| ------- | ----------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `GET`   | `/`               | État runtime de chaque interface WireGuard (pairs, compteurs d'octets, dernier handshake) via `wg show all dump`. Les noms des clients et les adresses des pairs (`endpoint`, `allowed_ips`) ne sont renvoyés qu'aux administrateurs. |
| `GET`   | `/version`        | Version de l'application (`APP_VERSION`).                                                                                                                                                                                             |
| `GET`   | `/latest-release` | Proxy vers l'API GitHub (`releases/latest`) pour contourner les restrictions CORS côté navigateur.                                                                                                                                    |

## Vue d'ensemble

```mermaid
flowchart LR
    subgraph Public
        A1["/api/auth/login, /token"]
        A2["/api/oidc/config, /authorize, /callback"]
    end
    subgraph Authentifie["Tout utilisateur connecté"]
        B1["/api/auth/me, /logout"]
        B2["/api/status/*"]
        B3["/api/pat/*"]
    end
    subgraph Admin
        C1["/api/clients/*"]
        C2["/api/server/*"]
        C3["/api/settings/*"]
        C4["/api/smtp/*"]
        C5["/api/oidc/settings"]
        C6["/api/users/*"]
        C7["/api/audit"]
    end
```
