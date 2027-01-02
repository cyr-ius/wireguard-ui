# Authentification & sécurité

WireGuard UI accepte **trois** modes d'authentification simultanément, résolus dans cet ordre par la dépendance `get_current_user` (`backend/app/auth.py`) :

1. **Cookie de session** (`access_token`, JWT, HttpOnly) — utilisé par le frontend Angular (SPA).
2. **Header `Authorization: Bearer <JWT>`** — flux OAuth2 password (`/api/auth/token`), essentiellement pour Swagger UI.
3. **Header `Authorization: Bearer <PAT>`** (préfixe `wgui_pat_...`) — pour les intégrations tierces / scripts.

```mermaid
flowchart TD
    Req["Requête entrante"] --> HasCookie{"Cookie access_token ?"}
    HasCookie -->|oui| JWT1[Décode JWT]
    HasCookie -->|non| HasBearer{"Header Bearer ?"}
    HasBearer -->|"wgui_pat_..."| PAT["resolve_user_from_pat()"]
    HasBearer -->|JWT| JWT2[Décode JWT]
    HasBearer -->|absent| E401["401 Not authenticated"]
    JWT1 --> User[Utilisateur résolu]
    JWT2 --> User
    PAT --> User
    User --> AdminCheck{"Route admin ?"}
    AdminCheck -->|oui, sans rôle admin| E403["403 Admin privileges required"]
    AdminCheck -->|ok| Handler["Handler du router"]
```

## Connexion locale

`POST /api/auth/login` (ou `/token` pour le flux OAuth2 Swagger) :

1. `local_login_allowed(db)` vérifie que le mode **OIDC-only** n'est pas actif — sinon `403`.
2. `authenticate_user(db, username, password)` : rejette les comptes `auth_source == "oidc"` (pas de mot de passe local) et vérifie le mot de passe via `verify_password`.
3. `create_access_token(user)` signe un JWT (`HS256`, `SECRET_KEY`, expiration `TOKEN_EXPIRE_MINUTES`). Son claim `sid` reprend le secret de session de l'utilisateur (`users.fs_uniquifier`), revérifié à chaque requête : la déconnexion, le changement ou la réinitialisation du mot de passe le renouvellent, ce qui révoque aussitôt tous les JWT émis avant (la session qui change son mot de passe reçoit un nouveau cookie).
4. `set_auth_cookies()` pose deux cookies :
   - `access_token` — **HttpOnly**, `SameSite=Lax`, `Secure` si la requête est HTTPS (détecté via `TRUSTED_PROXIES`/`X-Forwarded-Proto`).
   - `csrf_token` — lisible en JS, valeur aléatoire indépendante du JWT.
5. Chaque tentative (réussie ou non) est journalisée (`auth.login` / `auth.login_failed`).

### Hachage des mots de passe

- `bcrypt`, avec un coût configurable (`BCRYPT_ROUNDS`, défaut 12).
- Pré-hash SHA-256 + base64 du mot de passe avant `bcrypt` (`_bcrypt_input`), pour contourner la limite de 72 octets de bcrypt sans tronquer silencieusement les mots de passe longs.
- `verify_password()` reste compatible avec d'anciens hash bcrypt "bruts" (sans le pré-hash SHA-256), pour ne pas invalider les mots de passe existants après une migration de schéma de hachage.

## Protection CSRF

Cookies en double soumission (_double-submit cookie_) : sur toute méthode non sûre (`POST`/`PUT`/`PATCH`/`DELETE`) d'une route `/api/*` authentifiée **par cookie**, `CsrfMiddleware` exige que le header `X-CSRF-Token` corresponde exactement (`secrets.compare_digest`) au cookie `csrf_token`. Les requêtes authentifiées uniquement par header `Bearer` (sans cookie de session) ne sont pas concernées — elles ne sont pas vulnérables au CSRF.

## Rate limiting

`RateLimitMiddleware` applique une fenêtre fixe par IP (`services/rate_limit.py`) sur tout `/api/*` (hors `/api/health`) :

- Seuil global : `RATE_LIMIT_MAX_REQUESTS` requêtes / `RATE_LIMIT_WINDOW_SECONDS`.
- Seuil renforcé sur `/api/auth/login` et `/api/auth/token` : `RATE_LIMIT_AUTH_MAX_REQUESTS` (plus bas, pour freiner le brute-force).
- L'IP utilisée est celle résolue par `client_ip(request)` (`proxy.py`), qui ne fait confiance à `X-Forwarded-For` que si l'appelant figure dans `TRUSTED_PROXIES`.

!!! note "Compteurs partagés"
Les compteurs sont stockés dans la table `rate_limit_counters` et mis à jour par un upsert atomique (`INSERT … ON CONFLICT DO UPDATE … RETURNING`) à chaque requête : tous les workers Uvicorn, et toutes les réplicas qui partagent une base PostgreSQL, comptent les mêmes requêtes. Les compteurs des fenêtres terminées sont supprimés au début des nouvelles fenêtres.

## Blocage du compte

En plus de la limite par IP, `authenticate_user()` (`services/auth.py`) compte les échecs de connexion de chaque nom d'utilisateur deux fois, dans la même table `rate_limit_counters` :

- **par paire (nom, IP du client)** (clé `lockout-ip:<hash du nom>:<ip>`) : après **5 échecs dans une fenêtre de 15 minutes**, ce nom est bloqué pour cette IP seulement. Un attaquant ne peut donc plus empêcher le propriétaire du compte de se connecter depuis une autre adresse ;
- **par nom, toutes IP confondues** (clé `lockout:<username>`) : après **50 échecs dans la fenêtre**, ce nom est bloqué pour tout le monde, contre une force brute répartie sur de nombreuses adresses.

Une fois bloquée, toute connexion est refusée par `429 Too Many Requests` avec un en-tête `Retry-After` jusqu'à la fin de la fenêtre, même avec le bon mot de passe. Une connexion réussie remet à zéro le compteur de sa paire (nom, IP), pas celui du nom.

- Les noms inconnus sont comptés et bloqués de la même façon : la réponse ne dit jamais si un compte existe.
- Un client IPv6 est compté par réseau `/64`, ici et dans la limite par IP : il peut changer d'adresse à volonté à l'intérieur.
- Un mot de passe actuel erroné sur `/change-password` est compté de la même façon.
- Le blocage s'applique même avec `RATE_LIMIT_ENABLED=false`.
- `wireguard-ui-cli reset-password <user>` lève le blocage du compte réinitialisé.

## En-têtes de sécurité

`SecurityHeadersMiddleware` ajoute à chaque réponse : `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy` restrictive, `Strict-Transport-Security`, et une **Content-Security-Policy** stricte (`frame-ancestors 'none'`, pas de CDN externe — Swagger UI et les polices sont auto-hébergés pour cette raison).

La CSP n'autorise aucun script ni style inline (`'unsafe-inline'`) :

- `script-src 'self'` : le build Angular de production n'inline pas le CSS critique (son chargeur est un script inline) et Swagger UI démarre depuis `static/swagger/swagger-init.js`.
- `style-src 'self' 'nonce-…'` : un nonce aléatoire est tiré pour chaque réponse. La route du SPA le substitue au marqueur `__CSP_NONCE__` de `index.html` (attribut `ngCspNonce` de `<app-root>`, recopié par le build sur ses `<style>` inline) ; Angular l'applique aux `<style>` qu'il ajoute pour les styles de composants. `index.html` est servi avec `Cache-Control: no-store`.

## OIDC (Single Sign-On)

Flux _authorization code_, implémenté dans `services/oidc.py` :

1. Le frontend récupère la config publique (`GET /api/oidc/config`), qui inclut les endpoints `authorization`/`end_session` résolus via le **document de découverte** (`{issuer}/.well-known/openid-configuration`). Ce document et le JWKS sont gardés en cache 5 minutes (un échec, 10 secondes), pour que les visiteurs anonymes ne fassent pas appeler le fournisseur à chaque fois ; un `kid` inconnu recharge le JWKS.
2. `POST /api/oidc/authorize` (`start_authorization()`) génère **côté serveur** le `state`, le `nonce` et le `code_verifier` PKCE, les conserve dans un cookie `HttpOnly` signé (`oidc_flow`, chemin `/api/oidc`, 10 minutes) et renvoie l'URL d'autorisation (`response_type=code`, `code_challenge` en `S256`). Le flux n'est pas configurable.
3. L'utilisateur est redirigé vers l'IdP, revient sur `/auth/callback?code=...&state=...`.
4. `POST /api/oidc/callback` (`code` + `state`) → `read_flow()` refuse (`400`) un cookie de flux absent, expiré ou falsifié, ou un `state` différent (login CSRF, injection de code), puis `exchange_code()` :
   - Échange le `code` et le `code_verifier` contre un jeu de tokens à l'endpoint `token_endpoint` (méthode d'authentification client négociée automatiquement : `client_secret_basic`, `client_secret_post`, ou `none`, selon `token_endpoint_auth_methods_supported`).
   - **Vérifie cryptographiquement** l'`id_token`, obligatoire à chaque connexion, via `verify_id_token()` et PyJWT (clé JWKS choisie par `kid`, audience, issuer, expiration, algorithmes asymétriques uniquement : RS/PS/ES — HS* et `none` sont refusés) ; le `nonce` doit correspondre à celui du flux. Sans `id_token` (par exemple si `openid` manque dans le scope), la connexion est refusée.
   - Lit ensuite le profil sur l'**endpoint userinfo** s'il existe, et le refuse si son `sub` diffère de celui de l'`id_token`.
5. `find_or_create_user()` provisionne l'utilisateur :
   - Un compte OIDC est identifié uniquement par le couple **(issuer, `sub`)** (colonnes `oidc_issuer`, `oidc_subject`), jamais par le username ou l'email, que beaucoup d'IdP laissent modifier par l'utilisateur.
   - Les **comptes existants** (créés avant ce rattachement) sont liés à leur `sub` une seule fois, à leur première connexion, et seulement si l'IdP déclare `email_verified=true` et que l'email correspond. Sans email vérifié, l'utilisateur obtient un nouveau compte (username suffixé) ou un `403` si l'email est déjà pris : un administrateur doit alors reporter les rôles à la main.
   - **Anti-usurpation** : `account_conflict()` refuse (`403`) de provisionner une identité OIDC dont l'email correspond à un compte existant, ou dont le username correspond à un compte **local** — empêche un IdP compromis ou mal configuré de prendre le contrôle du compte admin local.
   - À défaut, crée un nouvel utilisateur `auth_source="oidc"` avec le rôle `user` par défaut, un mot de passe local aléatoire inutilisable (`uuid4().hex` haché), et un username unique (`generate_unique_username`).
   - À chaque connexion suivante, `sync_oidc_user()` resynchronise `first_name`/`last_name`/`email` depuis les claims (l'email n'est mis à jour que s'il est libre, pour ne pas violer la contrainte d'unicité).
6. Un JWT applicatif standard est émis ensuite exactement comme pour une connexion locale.

**Mode OIDC-only** (`OidcSettings.oidc_only=True`) : désactive complètement `/api/auth/login` et `/api/auth/token` (`local_login_allowed()` renvoie `False`). Impossible à activer sans que `enabled=True` également (vérifié côté API).

## Personal Access Tokens (PAT)

- Chaque utilisateur gère ses propres tokens (`/api/pat`, pas de restriction admin), désactivable globalement via `API_KEYS_ENABLED`. Avec `false`, tous les tokens sont refusés, y compris ceux déjà émis. Supprimer un utilisateur, ou réinitialiser son mot de passe (administrateur ou CLI), supprime ses tokens.
- Un token ne peut pas en créer un autre : il faut une session de connexion.
- Format : `wgui_pat_<32 octets aléatoires en base64 URL-safe>`.
- Seul le **hash SHA-256** est stocké (`token_hash`) — le token en clair n'est **jamais** récupérable après sa création (`PatCreateResponse`).
- Durées disponibles : `7d`, `30d`, `90d`, `1y`, `unlimited`.
- `resolve_user_from_pat()` vérifie la non-expiration et la non-révocation à chaque requête, et met à jour `last_used_at`.

## Comptes administrateurs — garde-fous

Pour ne jamais se retrouver sans administrateur actif, plusieurs vérifications s'appliquent (`services/users.py`) :

- Impossible de supprimer son **propre** compte (`users.py`, `delete_user`).
- Impossible de désactiver, supprimer ou retirer le rôle `admin` au **dernier** administrateur actif (`ensure_not_last_active_admin` / logique dédiée dans `update_user`).

## Journal d'audit

Toute action sensible (connexion, échec de connexion, déconnexion, changement de mot de passe, CRUD clients/serveur/réglages/utilisateurs, export ou envoi d'une configuration client, gestion PAT) est journalisée via `services/audit.py`, avec IP source, acteur, cible et succès/échec. Rétention configurable (`AUDIT_RETENTION_DAYS`, `AUDIT_MAX_EVENTS`) — voir [Routers → `audit.py`](routers.md#auditpy-apiaudit-admin-lecture-seule).
