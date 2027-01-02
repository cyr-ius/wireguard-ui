# Démarrage rapide (Docker)

C'est la méthode recommandée pour utiliser WireGuard UI en production ou pour le tester rapidement.

## Prérequis

- Docker (et Docker Compose si vous utilisez la méthode Compose).
- Les capacités réseau nécessaires pour manipuler des interfaces WireGuard : le conteneur doit tourner avec `NET_ADMIN` et certains `sysctl` activés (voir ci-dessous).

## Étape 1 — Docker CLI

```bash
docker run -d \
  --name wireguard-ui \
  --cap-add NET_ADMIN \
  --sysctl net.ipv4.ip_forward=1 \
  --sysctl net.ipv4.conf.all.src_valid_mark=1 \
  -p 8000:8000 \
  -p 51820:51820/udp \
  -e ADMIN_USERNAME=admin \
  -v wg_config:/etc/wireguard \
  -v wireguard-ui_data:/var/lib/wireguard-ui \
  cyrius44/wireguard-ui:latest
```

Ouvrez ensuite **http://localhost:8000**.

## Étape 2 — Docker Compose (alternative)

```yaml
services:
  wireguard-ui:
    image: cyrius44/wireguard-ui:latest
    container_name: wireguard-ui
    restart: unless-stopped
    cap_add:
      - NET_ADMIN
    sysctls:
      - net.ipv4.ip_forward=1
      - net.ipv4.conf.all.src_valid_mark=1
    ports:
      - "8000:8000"
      - "51820:51820/udp"
    environment:
      - ADMIN_USERNAME=admin
    volumes:
      - wg_config:/etc/wireguard
      - wireguard-ui_data:/var/lib/wireguard-ui

volumes:
  wg_config:
  wireguard-ui_data:
```

```bash
docker compose up -d
```

## Étape 3 — Définir le mot de passe admin

Au tout premier démarrage, le backend exécute `seed_initial_data()` ([services/seed.py](../fonctions/services.md#seedpy)) qui crée :

- les rôles `admin` et `user` ;
- un compte administrateur (`ADMIN_USERNAME`, par défaut `admin`) **sans mot de passe utilisable** ;
- les réglages globaux, OIDC et SMTP par défaut.

Générez son mot de passe avec la CLI d'administration. Il est affiché **une seule
fois**, dans votre terminal uniquement, et jamais écrit dans les logs :

```bash
docker exec -it wireguard-ui wireguard-ui-cli reset-password admin
```

La même commande réinitialise le mot de passe de n'importe quel compte local (code de
sortie `1` pour un compte inconnu ou OIDC). À la première connexion avec ce mot de
passe, l'application n'ouvre que la page **Profil** jusqu'à ce que vous choisissiez le
vôtre : au moins 12 caractères, avec une minuscule, une majuscule, un chiffre et un
caractère non alphanumérique. Il en va de même pour un compte dont un administrateur a
défini le mot de passe.

### CLI d'administration

`wireguard-ui-cli` (lancée par `docker exec -it wireguard-ui wireguard-ui-cli <commande>`) se termine avec le code `0` en cas de succès et `1` en cas d'erreur, écrite sur stderr. Les mots de passe sont affichés sur stdout uniquement, jamais journalisés ; chaque modification est inscrite au journal d'audit avec l'acteur `cli`.

| Commande                             | Effet                                                                                                                                                                        |
| ------------------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `migrate`                            | Met le schéma de la base à la dernière révision (le conteneur le fait aussi à chaque démarrage).                                                                             |
| `create-admin <nom> --email <email>` | Crée un administrateur local et affiche son mot de passe aléatoire, à changer à la première connexion. Refusé si le nom ou l'email est déjà utilisé.                         |
| `reset-password <nom>`               | Donne un nouveau mot de passe aléatoire à un compte local, à changer à la première connexion, et lève son blocage de connexion. Révoque aussi ses jetons d'accès personnels. |
| `revoke-tokens <nom>`                | Révoque tous les jetons d'accès personnels de l'utilisateur, par exemple après une fuite.                                                                                    |

## Étape 4 — Vérifier que le service est en bonne santé

```bash
curl http://localhost:8000/api/health
```

```json
{ "status": "healthy" }
```

## Pourquoi ces `cap_add` / `sysctl` sont nécessaires

| Paramètre                            | Rôle                                                                                              |
| ------------------------------------ | ------------------------------------------------------------------------------------------------- |
| `--cap-add NET_ADMIN`                | Autorise la création/gestion de l'interface `wg0` et des règles `iptables` depuis le conteneur.   |
| `net.ipv4.ip_forward=1`              | Active le routage IP nécessaire pour relayer le trafic des pairs vers le réseau.                  |
| `net.ipv4.conf.all.src_valid_mark=1` | Nécessaire pour que WireGuard puisse valider les sources après le marquage de paquets (`fwmark`). |

## Ports exposés

| Port        | Usage                                  |
| ----------- | -------------------------------------- |
| `8000/tcp`  | Interface web + API REST               |
| `51820/udp` | Port d'écoute WireGuard pour les pairs |

## Volumes persistants

| Volume              | Point de montage        | Contenu                                     |
| ------------------- | ----------------------- | ------------------------------------------- |
| `wg_config`         | `/etc/wireguard`        | Configuration WireGuard (`wg0.conf`, clés)  |
| `wireguard-ui_data` | `/var/lib/wireguard-ui` | Base de données SQLite, clé secrète générée |

!!! tip "SECRET_KEY recommandée en production"
Sans `SECRET_KEY` défini explicitement, l'application en génère une automatiquement au démarrage et la persiste dans `/var/lib/wireguard-ui/secret_key` — aucun blocage. En production, définissez tout de même une valeur longue et aléatoire vous-même pour partager les sessions entre plusieurs réplicas ou survivre à une perte du volume de données — voir [Variables d'environnement](variables-environnement.md) et [Recommandations production](../deploiement/production.md).

## Étape suivante

Une fois l'interface accessible, la première configuration côté administrateur consiste à :

1. Se connecter avec le compte admin.
2. Configurer le **serveur WireGuard** — page _Serveur_ : adresse réseau (CIDR), port d'écoute, puis cliquer sur **Generate Key Pair** pour générer la paire de clés (privée/publique) du serveur. Cette étape est indispensable : tant qu'aucune clé n'est générée (ou renseignée manuellement), la configuration ne peut pas être enregistrée ni appliquée.
3. Renseigner l'**adresse d'endpoint** — page _Global Settings_, champ **Endpoint Address** : il s'agit du nom d'hôte public (ex. `vpn.exemple.com`) ou de l'adresse IP publique par laquelle les clients WireGuard joindront le serveur. Sans cette valeur, les fichiers de configuration générés pour les clients seront incorrects et ces derniers ne pourront pas se connecter — pensez-y avant de créer des pairs.
4. Créer les premiers **pairs (clients)** — page _Clients_.
5. Éventuellement configurer **SMTP** (envoi de la config par email) et **OIDC** (SSO).

!!! warning "Ordre important"
Générez toujours les **clés du serveur** et renseignez l'**adresse d'endpoint** avant de créer des clients. Un pair créé avant que ces deux éléments soient définis produira une configuration `.conf`/QR code invalide (clé publique du serveur ou endpoint manquants), qu'il faudra régénérer et renvoyer au client une fois le serveur correctement configuré.

Ces écrans correspondent aux routers documentés dans [Routers (endpoints)](../fonctions/routers.md) (`server.py` pour les clés, `settings.py` pour l'endpoint).
