# Changelog

## [6.1.0](https://github.com/cyr-ius/wireguard-ui/compare/6.0.0...6.1.0) (2027-01-02)


### Features

* **web:** restyle the interface with the WireGuard colors ([a0a3b88](https://github.com/cyr-ius/wireguard-ui/commit/a0a3b8858bda462b267b153090d538b0f573864f))
* **web:** restyle the interface with the WireGuard colors ([a2b8cb0](https://github.com/cyr-ius/wireguard-ui/commit/a2b8cb059343591b03a7dbdca8ec835a650b5df9))


### Bug Fixes

* **clients:** explain what saving does with the preshared key ([ac2ffd1](https://github.com/cyr-ius/wireguard-ui/commit/ac2ffd14fdeb4a6a91483e9130d42daeee06cf18))
* **clients:** explain what saving does with the preshared key ([5f4dcf8](https://github.com/cyr-ius/wireguard-ui/commit/5f4dcf89e96ebdbfd0240dcb1ef44d086041851d))
* **clients:** explain what saving does with the preshared key ([c095d70](https://github.com/cyr-ius/wireguard-ui/commit/c095d700c23c211b2fa1c24a02b8aa069035dad6))

## [6.0.0](https://github.com/cyr-ius/wireguard-ui/compare/5.2.0...6.0.0) (2027-01-02)


### ⚠ BREAKING CHANGES

* **api:** GET and PUT /api/server return private_key_set instead of private_key, and /api/clients returns preshared_key_set instead of preshared_key. Scripts must read the keys of a client from GET /api/clients/{id}/config. On PUT /api/server, a blank private_key keeps the saved one if public_key is unchanged (422 otherwise).

### Features

* **api:** stop returning the WireGuard private and preshared keys ([c0b2e18](https://github.com/cyr-ius/wireguard-ui/commit/c0b2e18f48dfa2597eee651759bd267955bb94c9))


### Bug Fixes

* **security:** harden tokens, lockouts, file modes, CSP and OIDC lookups ([d8cbc19](https://github.com/cyr-ius/wireguard-ui/commit/d8cbc19b7e399a489eeb7e24f0daf0ebe18fabe0))

## [5.2.0](https://github.com/cyr-ius/wireguard-ui/compare/5.1.0...5.2.0) (2027-01-02)


### Features

* **clients:** generate a preshared key by default ([08b3be8](https://github.com/cyr-ius/wireguard-ui/commit/08b3be8ab000336c84d2d659b16aa2d15b33146f))
* **clients:** generate a preshared key by default ([#339](https://github.com/cyr-ius/wireguard-ui/issues/339)) ([3f0b818](https://github.com/cyr-ius/wireguard-ui/commit/3f0b8184022f010b8ebe6345e011278a32687d41))


### Bug Fixes

* **clients:** match the preshared key placeholder to the checkbox ([f1a9bb2](https://github.com/cyr-ius/wireguard-ui/commit/f1a9bb297c45511582ca58d37a3ffe12157eeac3))
* **security:** revoke tokens of deleted users and always verify the OIDC id_token ([4389cbe](https://github.com/cyr-ius/wireguard-ui/commit/4389cbe0f02fa04218339f641bced6f99722c535))
* **security:** revoke tokens of deleted users and always verify the OIDC id_token ([5b8a173](https://github.com/cyr-ius/wireguard-ui/commit/5b8a1731b4c1ba29508cacec6d0d1155cf7a87a3))

## [5.1.0](https://github.com/cyr-ius/wireguard-ui/compare/5.0.1...5.1.0) (2026-12-18)


### Features

* **status:** multiple interfaces, client names and live transfer rates ([59d5431](https://github.com/cyr-ius/wireguard-ui/commit/59d5431d6521e77fdc07ba70153b696414e3275f))
* **status:** show every WireGuard interface, client names and live rates ([ee0845c](https://github.com/cyr-ius/wireguard-ui/commit/ee0845ccc6a38f7137a8f8b909ef5901f0d0655c))

## [5.0.1](https://github.com/cyr-ius/wireguard-ui/compare/5.0.0...5.0.1) (2026-12-14)


### Bug Fixes

* **security:** nonce-based style CSP, per-IP login lockout, pinned dependencies ([5692f0d](https://github.com/cyr-ius/wireguard-ui/commit/5692f0dc14b23be033eb6cbe24044eb6dace3a5f))
* **security:** revoke JWT sessions, drop inline scripts from the CSP, hide OIDC errors ([e71bc16](https://github.com/cyr-ius/wireguard-ui/commit/e71bc1689bc34bf669ba2baa3315c61e631fcb3d))
* WireGuard reload under uvloop, session revocation, stricter CSP ([c128548](https://github.com/cyr-ius/wireguard-ui/commit/c1285484dd21dc643d22fea1991d7a3afcc3defe))
* **wireguard:** pass the syncconf config through a temp file instead of /dev/stdin ([adaff06](https://github.com/cyr-ius/wireguard-ui/commit/adaff06a04767fa8e9792057bb9099d074fc8119)), closes [#310](https://github.com/cyr-ius/wireguard-ui/issues/310)

## [5.0.0](https://github.com/cyr-ius/wireguard-ui/compare/4.0.0...5.0.0) (2026-12-04)


### ⚠ BREAKING CHANGES

* **settings:** GET and PUT /api/oidc/settings no longer return client_secret; read client_secret_set instead.

### Features

* **about:** add UPDATE_CHECK_ENABLED to turn off the GitHub release check ([3aee3f6](https://github.com/cyr-ius/wireguard-ui/commit/3aee3f6b11d0f279a84159856aeea50e67a5b1ff))
* **audit:** copy audit events to a syslog server ([6ff1014](https://github.com/cyr-ius/wireguard-ui/commit/6ff10144bab308d6e5c50248cf941e0da53d66f2))
* **audit:** send the syslog copy over TLS with AUDIT_SYSLOG_PROTOCOL=tls ([b459bf2](https://github.com/cyr-ius/wireguard-ui/commit/b459bf2115b9e7e573db041efb717aa68c13ff1d))
* **auth:** lock a username after repeated failed logins ([a82c8f3](https://github.com/cyr-ius/wireguard-ui/commit/a82c8f3bb32e8f1ac9e6c2ecb9bedda4ca4454ca))
* **cli:** add migrate, create-admin and revoke-tokens commands ([0d2d43e](https://github.com/cyr-ius/wireguard-ui/commit/0d2d43ecd281b36b711139a132f9cd93fd969b03))
* **settings:** read OIDC_*, SMTP_* and TLS_* variables, lock their fields ([24f3797](https://github.com/cyr-ius/wireguard-ui/commit/24f379723292ca0ca54f88026529b270c725c4cf))
* **status:** sort, search and filter the peers table, fix Refresh ([c318ca2](https://github.com/cyr-ius/wireguard-ui/commit/c318ca2553755f485c4f8e65989054fabaa43f5e))
* **theme:** remember the color theme on the user account ([79778c9](https://github.com/cyr-ius/wireguard-ui/commit/79778c9ea2a25ed04d5b5e872ac3be3424ebf99d))


### Bug Fixes

* **auth:** check a dummy hash when the username has no local account ([5254bed](https://github.com/cyr-ius/wireguard-ui/commit/5254bed684976e7692d90cddddfa946e3542a80f))
* **docker:** build the frontend with Node.js 24 LTS again ([754d85b](https://github.com/cyr-ius/wireguard-ui/commit/754d85b718d7e4911b8867791441dba823e64bf1))
* **oidc:** use the account created by a concurrent first login ([161b478](https://github.com/cyr-ius/wireguard-ui/commit/161b4787c94469fa90686c87e7ac1374434a2ece))
* **web:** link form fields to their label and validation errors ([0bd041e](https://github.com/cyr-ius/wireguard-ui/commit/0bd041e6bedb82ad27aecd3e6e33924e4c9598c3))
* **wireguard:** refuse line breaks and malformed values written to wg0.conf ([bd3c507](https://github.com/cyr-ius/wireguard-ui/commit/bd3c507014d9d9b6faaf111a332d630b4161cbde))

## [4.0.0](https://github.com/cyr-ius/wireguard-ui/compare/3.0.0...4.0.0) (2026-12-03)


### ⚠ BREAKING CHANGES

* **api:** GET /api/users and GET /api/clients return an object {items, total[, enabled]} instead of an array, and at most 500 entries per request. API clients must read "items" and page with limit/offset.
* **auth:** the initial admin password is no longer printed in the container logs; set it with `docker exec -it <container> wireguard-ui-cli reset-password admin`. The application now refuses to start when SECRET_KEY is unset and SECRET_KEY_FILE can be neither read nor created. New passwords must follow the password policy; existing passwords keep working.

### Features

* **api:** paginate the users and clients lists ([ae10252](https://github.com/cyr-ius/wireguard-ui/commit/ae1025286c75c590662ca1eeee1e95c7b55b319d))
* **api:** share the rate limiting counters between workers ([b159e65](https://github.com/cyr-ius/wireguard-ui/commit/b159e65559f008e20b98728937788fe3aff96a7d))
* **auth:** require a new password when it was chosen by someone else ([2d83ad9](https://github.com/cyr-ius/wireguard-ui/commit/2d83ad92888a6cf672b9316e2c24e7dd0c22b51a))
* **auth:** set the admin password from a CLI, drop the default secret key, enforce a password policy ([d20653f](https://github.com/cyr-ius/wireguard-ui/commit/d20653f4324633233153f5cdb17df9f0f8f3cd11))
* sort, search and filter the users and audit tables ([8619de9](https://github.com/cyr-ius/wireguard-ui/commit/8619de913272bed07130a2ae610cd36942977973))


### Bug Fixes

* **api:** handle unexpected errors once, hide the version from /api/health ([f028a39](https://github.com/cyr-ius/wireguard-ui/commit/f028a3932b1cdab6652bf57bcad91061b8a1b0e1))
* **api:** keep OIDC provider errors out of responses, bound client input ([8457cfc](https://github.com/cyr-ius/wireguard-ui/commit/8457cfcbd83c26bb926d3f64b97359b2fc12514d))
* **api:** never return the output of a failed WireGuard command ([c4379a9](https://github.com/cyr-ius/wireguard-ui/commit/c4379a96fbe6b094d638e7bf24400e765f305f67))
* **auth:** add PKCE, nonce and server-side state to the OIDC flow ([5805686](https://github.com/cyr-ius/wireguard-ui/commit/5805686d3a20b28ebfad1ce726a36993a5164c89))
* **auth:** bind OIDC accounts to (issuer, sub) and replace python-jose with PyJWT ([c727ce5](https://github.com/cyr-ius/wireguard-ui/commit/c727ce56b679b8cb2ba403907f32a15142632fa8))
* **config:** restrict JWT_ALGORITHM, read RATE_LIMIT_AUTH_MAX_REQUESTS, add .env.example ([f125e42](https://github.com/cyr-ius/wireguard-ui/commit/f125e42272f57b6862a83b14f2ac80ec8558db74))
* **docker:** build the frontend with Node 24, like the CI ([e05f6eb](https://github.com/cyr-ius/wireguard-ui/commit/e05f6ebaffbe1cc72b2ecb6d6c990d916eaad5a9))
* **spa:** reject paths the OS cannot represent and escape logged paths ([2b81026](https://github.com/cyr-ius/wireguard-ui/commit/2b810269d3d2495f432efae1c35e18f6aad328cc))

## [3.0.0](https://github.com/cyr-ius/wireguard-ui/compare/2.6.2...3.0.0) (2026-11-09)


### ⚠ BREAKING CHANGES

* GLOBAL_RATE_LIMIT_MAX / GLOBAL_RATE_LIMIT_WINDOW are renamed and no longer read; use the RATE_LIMIT_* variables instead.

### Features

* add auth_source column to users table ([395b043](https://github.com/cyr-ius/wireguard-ui/commit/395b043030769fdfa46cac77800f97785c80a7b8))
* add FastAPI and SQLModel skills, remove outdated templates ([6531444](https://github.com/cyr-ius/wireguard-ui/commit/6531444b92bfed807629ed6e127279fd0b6476bd))
* add global per-IP rate limiting middleware ([3269930](https://github.com/cyr-ius/wireguard-ui/commit/32699307fc8e26a1c358d9504d62ffd59d5b084f))
* add stricter auth tier and toggle to rate limiting ([a4ab671](https://github.com/cyr-ius/wireguard-ui/commit/a4ab671d1029a7ce23255f08095b0bf53a8b3f58))
* add SWAGGER_ENABLED env var to disable API docs ([f1e2276](https://github.com/cyr-ius/wireguard-ui/commit/f1e2276999ccd087cde1a4a3f9ce76463a6fe498))
* add user profile page and password change support ([fb9e9c5](https://github.com/cyr-ius/wireguard-ui/commit/fb9e9c5d72422ce90f6c0ecdf23d571b0da27529))
* ajouter des fonctionnalités Python, Prek et UV au fichier devcontainer ([3680bc7](https://github.com/cyr-ius/wireguard-ui/commit/3680bc7a81679c9dd21bcbf6917fabf1a066f747))
* ajouter la gestion des cookies d'authentification et protection CSRF ([db304ed](https://github.com/cyr-ius/wireguard-ui/commit/db304ed30f26904b421cd7c9c6da7d754f678566))
* ajouter un limiteur de taux pour les tentatives de connexion et valider les adresses IP ([cf8f17f](https://github.com/cyr-ius/wireguard-ui/commit/cf8f17f89c62be68b9ba4d20cdc181af3b4ad096))
* ajouter un script d'installation des dépendances système pour WireGuard UI ([4ef2249](https://github.com/cyr-ius/wireguard-ui/commit/4ef2249a93fee1cf35472eb8effcb4df14c14db0))
* ajouter un script de publication pour gérer les versions et les tags ([2541cb8](https://github.com/cyr-ius/wireguard-ui/commit/2541cb8a92f7e7f9df62242a5201b62ab6b5074b))
* ajouter une commande onCreate pour installer les dépendances système ([478de45](https://github.com/cyr-ius/wireguard-ui/commit/478de459c692ec6a3427afd4768be216104f04a3))
* améliorer la gestion des clés secrètes et des mots de passe administratifs ([699345f](https://github.com/cyr-ius/wireguard-ui/commit/699345f4b8c5cf5b5816faa7d07ee1f108382d4b))
* **docs:** make English the default site/README language, add French translations ([49b9a6c](https://github.com/cyr-ius/wireguard-ui/commit/49b9a6c2508fe138fef8024c28aca051f14d5fe9))
* **frontend:** force initial server/endpoint setup on first admin login ([2d31542](https://github.com/cyr-ius/wireguard-ui/commit/2d315426cc5738ab698a6691b0ac1e9031b6b74d))
* **server:** add loading feedback for service control buttons ([be23552](https://github.com/cyr-ius/wireguard-ui/commit/be23552481f492efc053f15b8b09b6722f49a7b2))


### Bug Fixes

* add alembic installation to Dockerfile dependencies ([c0495bb](https://github.com/cyr-ius/wireguard-ui/commit/c0495bbed91d3c9c8ea9ff724e58598c404ce2e9))
* corriger l'importation de FormFieldBinding et mettre à jour les validations dans les composants de formulaire ([783e566](https://github.com/cyr-ius/wireguard-ui/commit/783e566ea96d4c959e1fc65b8872fe8264046b09))
* **devcontainer:** update Node.js feature version to 2.1.1 ([b424f44](https://github.com/cyr-ius/wireguard-ui/commit/b424f448f8fd9b7ce89983f543da56e49b7f3f2d))
* **docs:** Add first start explication ([7694f32](https://github.com/cyr-ius/wireguard-ui/commit/7694f3294ecfde5402056878ca3152b7bef50a83))
* **docs:** Add requirements file ([90d9e1c](https://github.com/cyr-ius/wireguard-ui/commit/90d9e1c983eb5ac39bfcede2ee7597a5f6f3fe17))
* **docs:** Clarify SECRET_KEY is optional, not required to start ([cdfaf96](https://github.com/cyr-ius/wireguard-ui/commit/cdfaf960483089d76051aa99537fd4cef9a3f8f9))
* **docs:** Summarize ([beabe6f](https://github.com/cyr-ius/wireguard-ui/commit/beabe6feb1d6f78603308eadd5421a2ff68d9292))
* **oidc:** forbid credential and profile changes for OIDC accounts ([4398983](https://github.com/cyr-ius/wireguard-ui/commit/4398983e5354190b389a6acacdd22bfe2776fa94))
* **oidc:** prevent OIDC/local account collision and usurpation ([4e79150](https://github.com/cyr-ius/wireguard-ui/commit/4e7915073256aaab2bdfa69e365e930e98bebf41))
* reduce retry attempts for Alembic migrations ([ada9924](https://github.com/cyr-ius/wireguard-ui/commit/ada992491b7b52796b14a758e724d353335163fd))
* sécuriser les cookies et simplifier la configuration des paramètres ([a711b29](https://github.com/cyr-ius/wireguard-ui/commit/a711b292160bfb607beafd0e8b95583fec847cbf))
* supprimer le mot de passe admin par défaut et générer un mot de passe lors de la création du compte admin ([590a876](https://github.com/cyr-ius/wireguard-ui/commit/590a876145397f53c99877a2c24e93cb92fa4a94))
* **theme:** remplacer couleurs light hardcodées par variables CSS ([9647b07](https://github.com/cyr-ius/wireguard-ui/commit/9647b074069b15b1e6aa4660dd36deee7bace53e))
* update Docker configuration for persistence and ports ([06930e7](https://github.com/cyr-ius/wireguard-ui/commit/06930e7d5b9e70a6dd83c5d3807bf85223824288))
