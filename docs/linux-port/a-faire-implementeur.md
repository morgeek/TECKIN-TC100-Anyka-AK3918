# Liste de l'implémenteur — état courant au 2026-12-12 9 h 30 (`main` : `3.5.0-rc4` + correctif `[crond-dup]`, release publiée : 3.4.0 ; `DEV` : `3.5.0-rc11`, Linux 6.18.67 avec WireGuard, flashée sur IPCAM1 avec toutes les nouveautés actives)

## Relais du 12/12 à 9 h 30 (à lire en premier)

- **Consigne du propriétaire : aucun son de démarrage pendant les tests.** `BOOT_SOUND=0` est posé sur IPCAM1 (flash
  et config de la carte). Les redémarrages restent possibles, mais silencieux ; le son de démarrage est le seul son
  joué au boot (`WIFI_AIM=0`). Le remettre à 1 seulement si le propriétaire le demande.
- Relevé de la rc11 après 41,7 h : propre. Une perte de 1 Mo par deux blocs de 512 Ko pris par le noyau (à 37 h et
  39 h), stable depuis : **à surveiller** (détail dans l'entrée RC11 de `test-queue.md`).
- Redémarrages 6 à 10 faits sans son : 10/10 au total pour la rc11 en flash.
- IPCAM2 : flash direct en attente de l'accord du propriétaire.
- Tests silencieux du 12/12 (détail dans RC11) : **import de configuration cassé pour tout fuseau avec heure d'été**
  (corrigé : même vérification que l'assistant) et **note OSD MQTT mise en minuscules** (corrigé) ; alertes de
  sécurité OK. Ces deux correctifs iront dans la prochaine rc.
- Suite du 12/12 : signatures de mise à jour (5 refus corrects), restauration d'archive (même défaut de fuseau,
  corrigé), enregistrements SD sains, HTTPS et ports OK, jeton d'API OK, planning : **ligne vers un profil non
  configuré désormais refusée à l'enregistrement** (corrigé).

## Relais du 10/12 à 16 h (à lire en premier)

- **rc11** (= rc10 + Flotte : champ mot de passe vide = celui de la caméra, décision du propriétaire : même mot de
  passe partout) : validée sur IPCAM1, SD (43/0/51, 5/5) et flash (43/0/51, 5/5).
- **Le propriétaire demande de ne plus enchaîner les redémarrages d'IPCAM1 : ils stressent son chien.** Plus de série
  de redémarrages sans lui demander.
- Tests de bout en bout faits sans le propriétaire (détail dans l'entrée RC11 de `test-queue.md`) : S3 (image, clip,
  time-lapse, sauvegarde) avec signature vérifiée, push ONVIF, WireGuard avec la vraie `.conf` du téléphone, zones et
  ligne de franchissement sur un vrai changement d'image, Flotte vers IPCAM2. Tous les réglages remis.
- Corrigé pour la prochaine rc (pas encore dans une rc) : raison de l'échec du clip dans le journal, aide du clip.
- **Relevé de la rc11 programmé le 11/12 au matin**, sans redémarrage.
- À faire : IPCAM2 en flash direct quand le propriétaire le dit ; ses tests à lui (téléphone, MinIO, HA/NVR, sirène
  réelle, Telegram, mouvement réel).

## Relais du 10/12 à 13 h (à lire en premier par l'agent suivant)

**FAIT le 10/12 :**
- Nuit du 09 au 10/12 : un autre agent a poussé la rc9 (« gel des fonctions ») : QR WireGuard, S3 pour clips et
  time-lapse, Flotte RAM/pertes et mode privé à distance, push ONVIF (WS-BaseNotification), zones de mouvement nommées
  et ligne de franchissement, sirène en mode Absent, actions rapides Telegram et pause des alertes, note OSD par MQTT,
  zoom numérique, sauvegarde de configuration hors site, tableau Grafana.
- **Trois relectures avant tout essai caméra** (entrées RC10-REVIEW et RC10-PREDEPLOY de `test-queue.md`) : lien de
  partage jamais servi (bouton retiré), sauvegarde sans planificateur et oubliant des secrets, push ONVIF vers 127.x puis
  vers les adresses de la caméra, réponse « privacy » de la Flotte mal lue, filtres `tr` des zones et de la note OSD,
  textes non traduits, **sirène Absent placée après les filtres d'alerte (muette sans canal)**, sirène personnalisée
  ignorée, minuteur `/privacy30`, noms de zones collants.
- **Relevé rc8 (11 h 03) : propre** (12 h, aucun redémarrage, mémoire stable). Un épisode : la caméra ne répondait plus
  au Mac pendant 3 min alors qu'IPCAM2 la joignait (ARP / économie d'énergie Wi-Fi suspectés ; vu une fois, à surveiller).
- **rc10 sur SD** puis **en flash** sur IPCAM1 : recette 41/0/53 (SD) puis 43/0/51 (flash), 5/5 puis 10/10 redémarrages,
  un seul crond, `wg0` à chaque démarrage, 14,0 Mo libres. **L'essai SD a trouvé deux vrais défauts de la sauvegarde
  hors site** : elle ne marchait pas du tout (`tar -z` absent de la busybox) et, une fois réparée, emportait des secrets
  (copie `rtspserver.conf.bak-*`, clé privée SSH, `wifi_rescue.psk`) : corrigés (`90680786`) et revérifiés sur SD et
  sur flash (archive reçue par un écouteur sur IPCAM2, aucun secret). Sirène Absent sans canal, refus ONVIF des adresses
  de la caméra, zones chargées à chaud : vérifiés sur la caméra.
- **État laissé sur IPCAM1 :** rc10 en flash ; comme la rc8 (WireGuard sans pair, Flotte, alertes de sécurité, filtre
  de mouvement, horaires avec la ligne de 21 h 27) ; sauvegarde hors site éteinte ; sirène Absent éteinte ; zones vides.
  La carte SD garde `tc100test/c66.img.rc10-trial` (renommée : la caméra démarre sur le flash).
- Paquets : `~/Downloads/tc100-fix/rc10-final` (`-update-signed.tar`, `sd/`). `rc10/` est périmé.

**À faire (dans l'ordre) :**
1. Proposer au propriétaire **IPCAM2 en flash direct** avec la rc10 signée (réglages gardés), puis recette et
   redémarrages sur IPCAM2.
2. Tests du propriétaire : téléphone WireGuard (QR), MinIO réel (alertes, clips, time-lapse, sauvegarde), push ONVIF
   vers Home Assistant ou un NVR, Flotte avec mot de passe (dont mode privé à distance), mouvement réel dans une zone et
   franchissement de ligne, sirène Absent pour de vrai, commandes Telegram (`/siren`, `/privacy30`, `/snooze10`).
3. Release `v3.5.0` une fois les deux caméras validées.
4. Owner : `push-tags.sh`, Support GitHub, recloner ; supprimer `rc10/`, `rc10-final/bkfix`, `wgtest` s'il le souhaite.

## Relais du 09/12 au soir (à lire en premier par l'agent suivant)

**FAIT le 09/12 au soir (session « audit / essais caméra ») :**
- Code (sur `DEV`, éteint par défaut) : WireGuard (`[wireguard]`, entrée WIREGUARD-01), P36-04 (en-tête WS-Addressing des
  événements ONVIF ; les événements PullPoint existaient depuis le 05/11), P36-05 (carte Flotte, `tc100-mdnsbrowse`),
  P36-07 (`tc100-fetch --aws-sigv4`, images d'alerte vers S3/MinIO).
- **Essais avancés au soir même à la demande du propriétaire** (« test sur SD puis flash, toutes les nouveautés actives,
  tous les tests à chaque étape ») : l'essai de 24 h de la rc6 a été arrêté à 9 h 20 (propre, 13,7 Mo libres).
  - rc7 SD : recette 42/0/52, 5/5 redémarrages ; **bug trouvé : deux `crond`** (chaque tâche planifiée deux fois).
  - **`[crond-dup]`** corrigé sur `main` (`31d2cef1` : `action.cgi` relance crond par son nom et arrête tous les crond du
    dossier ; `update66.sh`/`install66.sh`/`restore-stock.sh` arrêtent aussi un crond lancé en « busybox crond » avant
    d'écrire le flash) puis `[dev-merge]` sur `DEV`, plus `schedules.sh` et `autorun-linux66.sh` (pas de second crond au
    démarrage). Entrée CROND-DUP. **Les caméras installées (3.4.0) ont ce défaut** : il part avec la prochaine version.
  - **rc8 = rc7 + `[crond-dup]`** : SD recette 43/0/51, 5/5 ; **flashée sur IPCAM1** (paquet signé `b0b2065e`, réglages
    gardés) : recette 43/0/51, 10/10 redémarrages, un seul crond, `wg0` à chaque démarrage, 14,1 Mo libres.
  - Nouveautés vérifiées sur la caméra (détail dans `test-queue.md`, entrées RC8, WIREGUARD-01, P36-01..07) :
    WireGuard par un pair WireGuard en espace utilisateur sur le Mac (poignée de main ~31 ms, 5/5 pings, web/RTSP/ssh/
    HTTPS/ONVIF à travers le tunnel ; pair de test retiré), signature S3 vérifiée hors ligne, Flotte (2 caméras,
    refus sans/avec mauvais mot de passe), en-tête ONVIF, import/retour du certificat HTTPS, horaires, filtre jour/nuit,
    alerte de sécurité MQTT.
- **État laissé sur IPCAM1 :** rc8 en flash ; WireGuard actif sans pair ; Flotte active ; alertes de sécurité actives ;
  filtre de mouvement actif (détection toujours éteinte, réglage du propriétaire) ; horaires actifs avec une ligne
  quotidienne « présent » à 21 h 27 (profil Présent = état actuel : pas de mode privé, détection éteinte, enregistrement
  et notifications actifs) ; envoi S3 éteint (pas de bucket) ; certificat HTTPS d'origine.
- Paquets : `~/Downloads/tc100-fix/rc8` (`-update-signed.tar`, `sd/`) ; rc7 dans `rc7` (remplacée).

**À faire (dans l'ordre) :**
1. **10/12 11 h 03 : relevé du matin de la rc8** sur IPCAM1 (tâche planifiée « rc8 reading on IPCAM1 (flash) »,
   qui écrit dans l'entrée RC8). Si propre : proposer au propriétaire **IPCAM2 en flash direct** avec la rc8 signée
   (IPCAM2 n'a pas de carte SD ; réglages gardés) ; sinon corriger et faire la rc suivante (même cycle SD puis flash).
2. **Tests du propriétaire** (rien de cela ne peut se faire sans lui ou son matériel) : WireGuard avec son téléphone et
   depuis l'extérieur ; un vrai MinIO (Docker sur le Synology) ; événements ONVIF dans Home Assistant ou un NVR ;
   action groupée de la Flotte vers IPCAM2 avec son mot de passe ; filtre de mouvement en vrai (lumière, phares, passage) ;
   alertes de sécurité vers Telegram/Ntfy s'il en configure un.
3. **Release `v3.5.0`** une fois les deux caméras validées : `DEV` -> `main` en avance rapide, tag signé.
4. Restes connus, non bloquants : la Flotte n'affiche ni RAM ni pertes (il faudrait le mot de passe pour lire) ; S3
   seulement pour les images d'alerte (pas les clips ni le time-lapse) ; pas de QR code pour la `.conf` du téléphone ;
   pas de notification ONVIF « push » (WS-BaseNotification) ; le tunnel attend l'heure (jusqu'à 10 min) après un
   démarrage sans NTP ; la 3.4.0 d'IPCAM2 ignore `TC100_FETCH_USER` (normal : arrivé en 3.5).
5. Actions du propriétaire toujours en attente : `push-tags.sh`, demande au Support GitHub, recloner sur le Mac ; il peut
   supprimer `~/Downloads/tc100-fix/wgtest` (sources et scripts de test, plus utiles).

**Décisions du propriétaire, 09/12 vers 18 h (réponses aux questions du relais) :**
- **Pistes P36-01/02/03/06 : elles sortent dans la 3.5.0, éteintes par défaut** (testées sur caméra avec les rc).
- **Deux branches gardées jusqu'au tag `v3.5.0`**, puis `DEV` -> `main` en avance rapide.
- **rc7** (tout le travail du 09/12, plus WireGuard et P36-04/05/07 décidés à 18 h 20) : le 10/12 après le relevé de 24 h de la rc6 (11 h 03), sur IPCAM1 : SD, recette,
  flash, redémarrages, consignation et corrections à chaque étape, jusqu'à une rc stable.
- **IPCAM2 : flash direct** (sans carte SD) une fois IPCAM1 validée.
- **WireGuard** (après les 24 h de la 6.18, éteint par défaut, sur `DEV`) : **intégré au noyau** (`=y`, +25 Ko),
  **outil `wgctl`** (petit C, netlink), **la caméra appelle le pair** (`PersistentKeepalive`, pas de port ouvert).
- **Publication : release `v3.5.0` directe** (signée) une fois les deux caméras validées ; pas de pré-release publique.
- **Historique git réécrit le 09/12** (adresses réelles, utilisateur MQTT, SSID dérivé d'une MAC) : voir `AGENTS.md`.
  **Tout clone antérieur est périmé : le supprimer et recloner, ne jamais pousser depuis un ancien clone.** Tags `v3*` :
  le propriétaire les pousse (`~/Downloads/tc100-fix/history-rewrite/push-tags.sh`) ; refs de pull requests : demande
  au Support GitHub par le propriétaire.

**Branches (09/12 23 h) :** `DEV` contient tout `main` (dernier `[dev-merge]` : `[crond-dup]`) ; `DEV` = `3.5.0-rc8`, CI
verte sur les deux. Paragraphe précédent, gardé pour l'historique — **Branches (vérifié le 09/12 vers 17 h 30) :** `DEV` contient tout `main` plus 33 commits ; `main` n'a rien que `DEV`
n'ait pas. `main` = `3.5.0-rc4` (Linux 6.6.164) ; `DEV` = `3.5.0-rc6` (Linux 6.18.67 + patch 0033 NR3D-UV,
`.github/kernel-series` = `6.18`, retour : `6.6`). Pas de tag depuis `v3.4.0` (décision : pas de pré-release publique).
CI GitHub verte sur les deux ; le run « CI » prend 6 min depuis le découpage en 4 morceaux (`[ci-shard]`).

**Faut-il garder deux branches ? (tranché le 09/12 jusqu'à `v3.5.0` ; à revoir ensuite)** Les deux branches sont gardées jusqu'au tag `v3.5.0`, puis `DEV` -> `main` en avance rapide. Après la 3.5.0 : soit une seule branche `main` + branches courtes par chantier, soit `DEV` gardée comme branche 3.6 si des 3.5.x sont prévues. Coût constaté de deux branches : une fusion `main` -> `DEV` après chaque correctif, avec des conflits presque toujours dans `CHANGELOG.md`, `test-queue.md`, `a-faire-implementeur.md` et les marquages (`www/index.html`, `www/cgi-bin/wizard.cgi`, `www/scripts/i18n.js`).

**Fait le 09/12 (tout poussé, relu, testé sur l'hôte ; rien encore sur caméra pour ces chantiers) :**
- `main` : `recette.sh` (93 contrôles, dont 18 pour 3.5.0 ; `RECETTE_API_TOKEN` pour le jeton), CI en 4 morceaux,
  doc 3.5.0 (tableau du README, `docs/translating.md`, 18 captures refaites), file de test triée, `[tar-harden]`
  (paquet de mise à jour : seuls des fichiers ordinaires de la liste avant la signature ; import de configuration :
  noms entiers, liens durs refusés, taille mesurée), `[ui-polish]`, `[leftovers]` (fd 2 de httpd, repli si
  `httpd-open.conf` manque, message du verrou OTA), `[e2e-tests]` (PWA via httpfront sous qemu, verrouillage httpsd en
  keep-alive), `[rtsp-qbuf]` (chaque `VIDIOC_QBUF` vérifié, compteur persistant `qbuf_err`, sortie 3 si tous les
  tampons sont hors du pilote ; entrée `RTSP-QBUF`).
- `DEV` : `[lts-watch]` (veille mensuelle 6.18.y / 6.6.y / Mbed TLS 4.1.x / Buildroot 2025.02.x), `[wg-study]`
  ([upgrade-3.5/wireguard.md](upgrade-3.5/wireguard.md) : intégré +25 Ko, tient sous `0x1ce000` ; en module, non ;
  3 questions au propriétaire après les 24 h), P36-01 (certificat HTTPS importé), P36-02 (plages horaires), P36-03
  (filtre anti-faux positifs dans `tc100_rtsp`), P36-06 (alertes de sécurité) : chacun avec son entrée `test-queue.md`.

**Reste faisable sans caméra (décision du 09/12 : commencer les pistes P36 sur `DEV`, éteintes par défaut) :**
P36-04 (événements ONVIF Motion natifs dans `tc100-onvifd` : code réseau, relecture obligatoire), P36-05 (tableau de
bord « flotte » mDNS), P36-07 (envoi S3/MinIO, signature AWS SigV4 dans `tc100-fetch` : relecture obligatoire).
AU-41 reste « plus tard ». WireGuard : rien dans le code avant l'essai de 24 h de la 6.18.

**Essais caméra en attente (propriétaire) :** 24 h de la rc6 sur IPCAM1 ; la .11 en rc6 (il faut une carte microSD) ;
`recette.sh` ; puis les entrées `to test` (P36-01/02/03/06, `RTSP-QBUF`, `TAR-HARDEN`, `UPDATE-INSTALLCARD`,
`SIGN-RELEASE`, `MQTT5-01`, `CLIP-01`, `QR-01`...).

**Pièges rencontrés le 09/12 (pour les fusions et les tests) :**
- les tests de `local-ci.sh` tournent en utilisateur non root (`node`) : lancer les CGI dans Docker avec
  `su node -c ...`, sinon des défauts de droits passent inaperçus (vu : restauration de configuration refusée) ;
- le busybox de l'image de test exécute ses applets en interne (`SH_STANDALONE`) : un faux `cp` placé dans `PATH`
  n'est pas appelé sous `busybox ash` (utiliser `sh` pour ce genre de cas) ;
- après une fusion, des blocs « Unreleased » du CHANGELOG ont atterri dans une section rc : vérifier
  `grep -n '^## \|^### ' CHANGELOG.md` ;
- conflits de marquages : prendre un côté puis relancer `src/webui/stamp-assets.sh` (et `build-index.sh` si
  `src/webui/index/` a bougé) ; contrôler `i18n-strings.py --check/--missing/--unused` ;
- depuis un worktree, copier l'arbre sans `.git` dans Docker (`tar --exclude=./.git ... | tar -x`) puis `git init` ;
  ne pas utiliser `rm -rf` dans un `sh -c` de Docker (bloqué par la sécurité de Claude Code) ;
- une fusion arrêtée sur conflit ne doit pas enchaîner sur les tests : vérifier `git status` avant de tester.

## Feuille de route 3.5.0 (plan validé par le propriétaire le 07/12)

Source : [lts-maintenance.md](lts-maintenance.md) § 3. État vérifié dans le code de `DEV` le 07/12. Tout se fait sur
`DEV`, un chantier à la fois pour ce qui touche la base ou le noyau, carte SD d'abord, une entrée `test-queue.md` par
changement.

**Ordre :**

- [x] **R1. Buildroot : on reste en 2025.02 LTS (décision du propriétaire du 07/12).** Erreur du plan corrigée :
  selon la politique de Buildroot, 2025.02 est une LTS de 3 ans (jusqu'à la sortie de 2028.02 ; sa branche a reçu des
  correctifs jusqu'au 03/12) et 2026.02 n'en est pas une (branche finie à `2026.02.3` en juin, avec des paquets plus
  anciens que les nôtres : dropbear, hostapd / wpa_supplicant, curl, Mbed TLS). À faire : suivre les versions
  `2025.02.x` (la veille mensuelle `lts-watch.yml` les signale), puis passer à **2027.02 LTS** au printemps 2027 en
  suivant le texte d'origine ci-dessous. Texte d'origine (pour 2027.02) : mettre à jour `BUILDROOT_TAG` / `BUILDROOT_COMMIT` dans
  `.github/ci-pins.sh`, porter l'arbre externe `v3/buildroot` (defconfig, paquets `tc100-*`, correctifs, hashes),
  recompiler la base, comparer avec 2025.02.20 : versions des paquets (BusyBox, dropbear, wpa_supplicant, curl, alsa,
  hostapd), taille de `stack.sqfs` sous le plafond actuel (2,7 Mio, `STACK_MAX` de la version de migration F6),
  binaires musl, `test_sbom` / `cve-report`. Puis essai sur carte SD sur une caméra (démarrage, Wi-Fi, web, RTSP, MQTT,
  ONVIF, WHEP, mise à jour web).
- [ ] **R2. Mbed TLS 4.1 LTS (avant mars 2027, fin de 3.6 LTS) — étude faite le 07/12 ([upgrade-3.5/mbedtls4.md](upgrade-3.5/mbedtls4.md)), décisions du propriétaire du 07/12 : 4.1.x LTS, `curl` retiré en 3.5.0, pas de 3.6.8 sur `main` en attendant, tout sur `DEV`.** Porter `tc100-httpsd`, `tc100-whep`,
  `tc100-fetch` vers l'API PSA, refaire `MBEDTLS_SLIM_CONFIG` (`v3/buildroot/external.mk`), fuzz, `whep_interop`,
  `httpsd_interop`, essai long HTTPS + WebRTC + mise à jour sur caméra.
  - [x] Fuzz de `tc100-fetch` (07/12, `[fuzz-fetch]`) : `tests/fuzz/fuzz_fetch.c`, cibles `fetch_resp` (réponse du serveur, chunked, redirections), `fetch_url` (`parse_url` + `resolve`), `fetch_args` (ligne de commande + requête) ; 8 cibles réseau au total, dans le job CI `fuzz`.
  - [x] Phase A (07/12, `[mbedtls4]`) : les trois programmes sur l'API PSA, une seule source pour 3.6 et 4.1
    (`src/common/tc100_tls.h`), tests d'hôte et d'interopérabilité sur les deux versions (`MBEDTLS4-A`).
  - [x] Phases B-C (07/12, `[mbedtls4]`, à tester sur caméra) : paquet Buildroot `v3/buildroot/package/mbedtls4`
    (4.1.2 + TF-PSA-Crypto, configuration réduite vérifiée à la construction), `mbedtls` de Buildroot, `curl`, `libcurl`
    et `FETCH_CURL` retirés, `stack.sqfs` mesuré (mbedtls4.md section 9).
  - [ ] Caméra : `MBEDTLS4-HTTPS`, `-WHEP`, `-FETCH`, `-RAM`, puis l'essai d'une nuit (test-queue.md), carte SD d'abord.
    **08/12 (.24, rc2 et rc3, carte puis flash) :** HTTPS conforme (ChaCha20-Poly1305 + X25519, reprise de session,
    certificat gardé, `tc100net`) ; FETCH conforme (GitHub, refus exit 60) ; RAM partielle (httpsd 910 Ko) ; restent
    les navigateurs, WHEP, la mesure sous charge et la nuit. **09/12 :** rien de plus (à confirmer : `MBEDTLS4-WHEP`, `MBEDTLS4-RAM`, `to test`).
- [ ] **R3. Fonctions sans noyau (en parallèle de R1-R2, un chantier par fonction) :**
  - [x] interface en 6 langues (ES, ZH, DE, PT en plus de FR ; sélecteur, `navigator.languages`, tests de couverture) : fait sur DEV, à tester (`I18N-6`) ; traductions faites par machine (ES, DE, PT-BR, ZH-CN), relecture par des locuteurs bienvenue ;
  - [x] application installable (PWA, `manifest.webmanifest` + icônes), fait sur DEV, à tester (`PWA-01`) ;
  - [x] jeton d'API en lecture seule, révocable (`state.cgi` en lecture, `metrics.cgi`, `currentpic.cgi` = l'instantané) : fait sur DEV, à tester (`APITOKEN-01`) ; vérifié dans `httpfront` (`bearer.h`), httpd lancé sans identifiant (`-c /dev/null`) pour la liste autorisée seulement ;
  - [x] mise à jour en un clic depuis GitHub : fait sur DEV, à tester (`OTA-01`, `[ota-3.5]`) ; « Rechercher une mise à jour »
    puis « Télécharger et vérifier » (`update.cgi` `check` / `fetch` / `fetchstatus`), même chemin que l'envoi manuel
    (décompression au fil de l'eau, arrêt des services sans carte, `update66.sh check` avec Ed25519 avant tout), dépôt figé,
    refusé si `UPDATE_REQUIRE_SIG=0` ou sans clé ; l'installation reste le bouton confirmé habituel ;
  - [x] clips MP4 de 3 à 5 s dans les notifications (Telegram et Home Assistant / webhook, pas ntfy : décision du 07/12), sans réencodage : fait sur DEV, à tester (`CLIP-01`, `[clips-3.5]`) ; `NOTIFY_CLIP=1` dans `notify.conf` (page Alertes), clip de 4 s du sous-flux H.264 coupé par `tc100_rtsp` (`src/tc100rtsp/clip.c`), un par `NOTIFY_CLIP_MIN_S` (60 s au moins) ;
  - [x] bascule sur la carte SD quand le Wi-Fi ou le NVR tombe : l'essentiel est fait par `REC_WHEN=offline` (par défaut) ; la visibilité (entité HA « Recording Failover », capteur de l'heure, bandeau de la page Enregistrements) est faite sur DEV, à tester (`FAILOVER-01`) ; l'envoi optionnel vers un NAS / WebDAV attend la décision du propriétaire ;
  - WebDAV : les clips en plus des photos (`NOTIFY_UPLOAD_URL`) ; [x] timelapse : capture sur la carte SD, lecteur accéléré dans la page Enregistrements, fait sur DEV, à tester (`TIMELAPSE-01`) ; [x] export quotidien (WebDAV / HTTP PUT, `TIMELAPSE_EXPORT_URL`, MKCOL puis un PUT par image, reprise après échec, fait sur DEV, à tester : `TIMELAPSE-01` étape 7) ;
  - [x] générateur Scrypted / HomeKit et go2rtc autonome à côté de Frigate (Diagnostics), fait sur DEV, à tester (`SCRYPTED-01`) ;
  - [x] webhook et blueprint HA pour l'IA locale : fait sur DEV, à tester (`AIVISION-01`) ; image de l'événement MQTT = meilleure
    image, `WEBHOOK_ATTACH_IMAGE=1`, `docs/ha/tc100-ai-vision.yaml` ;
  - [x] configuration Wi-Fi par QR code (`quirc`, seulement sur une caméra sans réseau configuré ou sur appui volontaire du
    bouton) : fait sur DEV (`[qrwifi-3.5]`), à tester (`QR-01`) ; `scripts/qr-wifi.sh`, `src/qrscan` (`tc100-qrscan`, quirc
    épinglé), vidage de la luminance dans `tc100_rtsp` seulement pendant la fenêtre, retour arrière si pas de lien en 60 s.
  **État 09/12 :** aucune des entrées R3 n'est passée dans `test-queue.md` (à confirmer : `I18N-6`, `PWA-01`, `APITOKEN-01`, `OTA-01`, `CLIP-01`, `FAILOVER-01`, `TIMELAPSE-01`, `SCRYPTED-01`, `AIVISION-01`, `QR-01`, toutes `to test`).
  Déjà faits : `metrics.cgi`, pré-enregistrement en RAM (`REC_RING_KB`), photos en WebDAV. (L'ancienne capture timelapse avait été retirée en 15d25d4b ; la nouvelle, plus légère, est faite sur DEV, à tester : `TIMELAPSE-01`.)
**Décisions du propriétaire du 07/12 (R3) :**
- **Mise à jour en un clic :** adresse du dépôt figée dans le firmware ; bouton refusé si `UPDATE_REQUIRE_SIG=0` ou sans
  clé ; sans carte SD, même chemin que l'envoi manuel (arrêt des services, redémarrage si refus ou après 15 min).
  Plan : [upgrade-3.5/r3-clips-failover-ota.md](upgrade-3.5/r3-clips-failover-ota.md) (c).
- **Clips vidéo dans les notifications :** sous-flux H.264 seul ; Telegram et Home Assistant / webhook (pas ntfy) ; un clip
  par minute au plus. Plan : même document (a).
- **Enregistrement de secours :** pas d'envoi vers un NAS pour l'instant (l'entité Home Assistant suffit).
- **Wi-Fi par QR code :** à faire ; le même appui de 3 s que le point d'accès de secours ouvre une fenêtre QR de 60 s, plus
  une fenêtre au démarrage d'une caméra non configurée ; réseaux ouverts et WPA3 seul refusés en v1 ; notification quand un
  QR remplace un réseau qui marchait. Plan : [upgrade-3.5/qr-wifi.md](upgrade-3.5/qr-wifi.md).
- **Git :** les deux commits du 30/11 avec l'adresse personnelle seront réécrits (main et DEV, push forcé), une fois toutes
  les branches de travail fusionnées. Les en-têtes `From:` des patches noyau sont déjà tous `morgeek`.

- [ ] **R4. Noyau 6.18 LTS (décisions du propriétaire du 07/12, étude [upgrade-3.5/kernel-lts.md](upgrade-3.5/kernel-lts.md)) :**
  6.18 plutôt que 6.12 (même fin de support, décembre 2028, un an de correctifs de plus) ; la limite 0x1ce000 reste la
  règle (elle ne concerne que les deux caméras installées à la main le 24/10 ; aucun changement U-Boot) ; 6.18 la dépasse
  de 59 Ko sans l'élimination du code mort (`CONFIG_LD_DEAD_CODE_DATA_ELIMINATION`), qui l'amène 139 Ko sous la limite :
  adoptée comme changement séparé, testé sur carte SD (repli : 6.12 sans elle, 32 Ko sous la limite). Démarrage tout de
  suite sur `DEV` : `patches/kernel-6.18/` (numéros gardés), second job de CI, essai SD sans puis avec l'élimination du code
  mort, 24 h sans perte d'image sur les deux caméras, puis flash par la mise à jour web avec l'accord du propriétaire
  pour chaque caméra. Piège : depuis 6.8, videobuf2 impose `min_queued_buffers + 1` tampons (4 au lieu de 3, ~3 Mio). En
  attendant, la 6.6 est passée en 6.6.164 sur `DEV` (`[kernel-6.6.164]`, entrée `KERNEL-6.6.164`). WireGuard (~70 Ko) seulement après, si la place le permet.
  **Avancement 07/12 (phase 1, `[kernel-6.18]`) :** `LINUX618_TAG=v6.18.67` ; `patches/kernel-6.18/` (31 patches,
  mêmes numéros, README : ce qui change par patch ; 0020 rebasé à la main, compteurs seuls) ; tampons vb2 : la caméra
  garde 3 tampons (`min_queued_buffers = slots - 1`, `min_reqbufs_allocation = slots`) ; noyau 1 951 956 octets sans
  l'élimination du code mort (59 604 de trop), 1 753 588-1 755 260 avec (≈137 Ko sous la limite, aucun `KEEP()` à
  ajouter) ; second job de CI `build-kernel-linux618.yml` (artefact `tc100-linux618-kernel`, `no_dce` pour l'essai SD
  sans) et `local-ci.sh kernel618`. Reste : les essais caméra `KERNEL-6.18-A` puis `KERNEL-6.18-DCE` (test-queue),
  le soak 24 h, puis la bascule (chemins `patches/kernel-6.6` des scripts, tests et docs) une fois validé.
  **08/12 au soir (demande du propriétaire : rc5 en 6.18, essai SD puis flash le 09/12 au matin) :** la construction des
  paquets suit `.github/kernel-series` (`6.18` ; retour : `6.6`), SBOM idem ; `VERSION` 3.5.0-rc5 ; entrée `RC5-618`.
  Le renommage complet des chemins `kernel-6.6` (29 fichiers) attend la validation sur caméra.
  **09/12 :** rc5 SD 27/0/49 ; rc5 flash : pas d'image au 1er démarrage (NR3D-UV, patch noyau 0033 dans les deux séries)
  -> rc6 : SD 27/0/49 + 5/5 redémarrages, flash 27/0/49 + 10/10 redémarrages, image au 1er démarrage. Reste : 24 h sur
  IPCAM1, puis IPCAM2 (sans carte SD : flash seul). Règle du propriétaire : chaque rc sur IPCAM1, SD puis flash,
  consignation et corrections à chaque étape, jusqu'à une rc stable. Pour enchaîner des redémarrages en test :
  `boot-guard clear` avant chacun, sinon le 4e démarre en mode sans échec (voulu).
- [x] **R4b. (fait `ee90511f`, vérifié le 08/12 en essai SD de la rc3 sur la .24 : MQTT connecté depuis la carte, `SD-BOOT-RC3`) Correctif avant la rc2 : SD-BUSYBOX (trouvé le 08/12 sur la .24 en essai SD de la rc1 ; détail et
  preuves : test-queue.md `SD-BUSYBOX`).** En mode carte, `/mnt/bin/busybox` est le busybox uClibc de l'ère 2.x (celui
  dont le firmware d'origine a besoin pour lancer l'installation depuis la carte) ; le système 3.x n'a que le chargeur
  musl, donc ce fichier ne s'exécute pas (`not found`). En flash, `/mnt/bin/busybox` est un lien vers `/bin/busybox`
  (entrée `-p` de `build-stack.sh`, la seule de ce genre) : rien n'est touché. Une carte FAT ne peut pas porter ce lien.
  - **Touché en mode carte (13 fichiers) :** MQTT (`controlscripts/mqtt-bridge` via `get_busybox_bin`, vu en panne),
    bot Telegram (`controlscripts/telegram-bot`, `nohup`), FTP (`controlscripts/ftp-server`, `tcpsvd` + `ftpd`),
    renvoi du syslog (`controlscripts/syslog-forward`, `BUSYBOX`), garde mémoire (`controlscripts/memory-guard`,
    `nohup`), synchronisation de l'heure de l'assistant et de *Système* (`scripts/action.d/setup.sh`, `system.sh`,
    `ntpd -q`), tâches périodiques et redémarrage de `crond` après un enregistrement de réglages
    (`www/cgi-bin/action.cgi` `cron_busybox_bin` : les lignes `run-parts` de la crontab portent le chemin).
    Pas touchés : `devinfo.cgi` et `run_strings` (repli sur `/bin/busybox` ou `strings`), `run_with_timeout`
    (`timeout` du système d'abord), `func.cgi` (`busybox` du PATH), `hwcheck.sh` / `inventory.sh` (la carte ne sert
    que pour un applet absent, et le busybox 3.x les a tous).
  - **Correctif proposé (un seul principe) :** les scripts 3.x appellent `/bin/busybox` (ce que `/mnt/bin/busybox`
    désigne déjà en flash : comportement identique en flash) ; `get_busybox_bin` et `cron_busybox_bin` ne gardent un
    candidat que s'il s'exécute (`"$x" true`), `/bin/busybox` en premier. Seuls les scripts qui tournent sous le
    firmware d'origine (`stock-hook.sh`, `wifitest/`, `hwcheck.sh`, `inventory.sh`) gardent le busybox de la carte, et
    `bin/busybox` reste dans le paquet SD.
  - **Crontab déjà enregistrée :** une crontab écrite en flash contient `/mnt/bin/busybox run-parts` (c'est le cas des
    réglages copiés sur la carte de la .24 le 08/12) : au démarrage, réécrire ces lignes en `/bin/busybox` (migration
    idempotente, `migrations.log`), en flash comme en carte.
  - **Tests à ajouter :** un test hôte qui interdit `/mnt/bin/busybox` dans les scripts 3.x hors liste blanche du
    firmware d'origine ; `get_busybox_bin` avec un `/mnt/bin/busybox` non exécutable ; la migration de la crontab ;
    un test du paquet SD : aucun ELF du paquet autre que `bin/busybox` avec l'interpréteur uClibc (le 08/12 : 24 musl,
    11 sans interpréteur, 1 uClibc = `bin/busybox`).
  - **Depuis quand :** le chargeur uClibc n'est plus fourni par le système 3.x depuis au moins la 3.2.2 (vérifié : ni
    l'initramfs de la 3.2.2 ni celui de la 3.4.0 ne l'ont, et leurs paquets SD portent le même `bin/busybox` uClibc) :
    le mode carte de toutes les versions publiées depuis est probablement touché. À noter dans `known-issues.md` (mode
    carte seulement, la flash n'est pas touchée) et dans les notes de la 3.5.0.
  - **Essai après correctif :** refaire `SD-BOOT-RC1` sur la .24 (carte déjà prête : remplacer les fichiers du paquet,
    garder `config/`), avec MQTT / Home Assistant, Telegram, l'heure (*Système* -> synchroniser), une tâche périodique.

- [x] **R4c. (fait le 08/12 sur `DEV`, `[sign-release]` ; les paquets rc2 à rc6 ont été signés par `b0b2065e` et installés par la mise à jour web, mais l'essai réel de `sign-release.sh` sur une release publiée attend le tag v3.5.0 (à confirmer : `SIGN-RELEASE`, `to test`) ; commande
  `sh scripts/sign-release.sh v3.5.0-rc2`, détail dans [upgrade-3.2/sign.md](upgrade-3.2/sign.md) étape 3) Signature des
  releases en une commande (demande du propriétaire du 08/12 : « il faut que cela soit simple
  sinon c'est trop lourd comme process »).** Aujourd'hui la CI publie `tc100-<version>-update.tar` **non signé** (elle ne
  signe jamais : la clé privée ne quitte pas le Mac du propriétaire, à garder). Or la mise à jour en un clic (`OTA-01`)
  télécharge exactement cet asset et **refuse un paquet non signé** ; l'envoi manuel aussi quand `UPDATE_REQUIRE_SIG=1`
  (défaut actuel). Constaté le 08/12 : le paquet rc1 de la CI refusé par la .24 avant toute écriture.
  - **Une commande sur le Mac, après la publication par la CI :** `scripts/sign-release.sh v3.5.0` (ou
    `sign_update.py release v3.5.0`) qui : télécharge l'asset et `SHA256SUMS.txt` de la release (`gh release download`) ;
    vérifie le SHA-256 du tar contre celui publié par la CI ; signe avec la clé (chemin par défaut `~/.tc100-keys/`,
    surchargeable, jamais affichée ni copiée) ; vérifie la signature comme la caméra (`verify` avec la clé publique du
    dépôt `v3/install/update-keys/`) ; remplace l'asset **sous le même nom** (`gh release upload --clobber`) et met à
    jour `SHA256SUMS.txt` de la release ; affiche « signé, clé b0b2065e, prêt ». Idempotent (un asset déjà signé par
    la même clé : rien à faire), aucune autre question posée. Prérequis : `gh` connecté sur le Mac (déjà le cas).
  - **Pas de mise à jour proposée avant la signature :** la CI publie le paquet sous le nom
    `tc100-<version>-update-unsigned.tar` ; le nom canonique `tc100-<version>-update.tar` n'existe qu'une fois signé.
    `update-check.sh` ne propose la version que si l'asset canonique existe ; tant que le propriétaire n'a pas signé,
    les caméras ne voient rien (pas d'erreur « paquet refusé » chez les utilisateurs). Adapter
    `.github/workflows/build-kernel-linux66.yml` (étape `gh release create`, lignes ~368-420), `update-check.sh`, la
    page *Mise à jour*, `docs/linux-port/upgrade-3.2/sign.md` (étape 3 remplacée par la commande) et les notes de release.
  - **Refusé :** mettre la clé privée dans un secret GitHub (la CI signerait seule, mais un accès au dépôt suffirait à
    publier une mise à jour acceptée par toutes les caméras : c'est ce que la signature doit empêcher).
  - **Tests :** test hôte du script avec un faux `gh` (asset absent, SHA-256 différent, déjà signé, clé absente) ;
    `update-check.sh` avec et sans l'asset canonique ; `test-queue.md` entrée `SIGN-RELEASE` (essai réel sur la
    rc2 : une commande, puis la .24 accepte le paquet par la page web et par le bouton en un clic).

- [ ] **Suites des essais du 08/12 sur la .24 (session de test ; détail : test-queue.md `SD-BOOT-RC1`, `SD-BUSYBOX`,
  `FLASH-RC2`, `SD-BOOT-RC3`, `FLASH-RC3`).** État au 08/12 16:00 : la .24 tourne en **3.5.0-rc3 depuis la flash**
  (mise à jour web 15:31, paquet signé `b0b2065e`, réglages gardés, MQTT 5 connecté, recette 26 PASS / 1 FAIL).
  - [x] SD-BUSYBOX corrigé (R4b, `ee90511f`) et R4c fait (`549664bd`). `SD-BOOT` refait le 08/12 en mode carte avec la
    **rc3** sur la .24 (`SD-BOOT-RC3`) : MQTT connecté depuis la carte. Restent Telegram (non configuré sur la .24),
    la synchronisation de l'heure par la page et une tâche cron (aucune tâche sur la .24) : sur une caméra qui les a.
  - [x] **(fait `468ee47d` / `99557a78` sur `main`, dans `DEV` par `73d4136d` ; à vérifier à la prochaine mise à jour de
    la .24, carte d'installation en place, sans montage à la main : `UPDATE-INSTALLCARD`) Mise à jour web avec la carte d'installation en place : pas de sauvegarde possible.** En flash, une carte qui
    porte `wifitest/` à sa racine n'est pas montée (`sd-diag` : « Boot or install card ... not used for
    recordings ») ; or `update66.sh apply` ne sauvegarde les partitions que sur `/mnt/sd` monté : sans action manuelle
    (le 08/12, montage à la main pour les sauvegardes), l'utilisateur qui a gardé sa carte d'essai se voit demander une
    mise à jour **sans** sauvegarde. Proposition : `update.cgi` / `update66.sh` montent la carte d'installation en
    lecture-écriture le temps des sauvegardes (`tc100-3/backup`), puis la démontent ; ou la page *Mise à jour* dit
    « retirez `wifitest/` de la carte » avec un bouton. Test hôte + entrée test-queue.
  - [x] **(fait `9ac9d466`) Après une réécriture de l'historique, le workflow du tag `v3.4.0` relancé échoue** à l'étape « Publish the
    GitHub release » (la release existe : run `48035338475`, 08/12). Sans conséquence (la release du 06/12 est
    intacte), mais rendre l'étape idempotente (release existante : ne rien publier, ou mettre à jour les assets avec
    `--clobber` sauf le `update.tar` signé) évite une CI rouge à chaque push forcé des tags.
  - [x] **Signature (notes ; utilisé le 08/12 pour la rc2 et la rc3) :** la clé du propriétaire est `~/.tc100-keys/tc100-release.key` (publique = `b0b2065e`, dans
    `v3/install/update-keys/`) : le dossier par défaut de `sign-release.sh` est le bon. Sur le Mac il faut `python3`
    et un compilateur C (présents). Le clone du propriétaire sur le Mac date d'avant la réécriture de l'historique : à
    recloner (pas de `git pull`). Pour un paquet de test qui n'est pas une release (artefact de `DEV`) :
    `sign_update.py sign KEY PACKAGE.tar -o ...-signed.tar` (fait ainsi le 08/12 pour la rc2).
  - [x] **PWA-AUTH (défaut de la rc2, trouvé le 08/12) : l'application installable ne s'installera pas quand un mot de
    passe est défini.** Tout le site est derrière la connexion HTTP de busybox httpd (`/:root:<hash>` écrit par
    `v3/linux66-sd/web-auth`) ; un navigateur récupère le manifeste **sans identifiants** sauf avec
    `crossorigin="use-credentials"` sur la balise. Correctif : `www/index.html` (et toute page qui porte le lien)
    `<link rel="manifest" href="manifest.webmanifest" crossorigin="use-credentials">` ; si les icônes restent refusées
    (Chrome les récupère à part), laisser `manifest.webmanifest` et `icons/` hors connexion dans `httpfront` (aucune
    donnée sensible : nom, couleurs, deux PNG). Test hôte (la balise porte l'attribut) puis PWA-01 dans Chrome et
    Safari avec un mot de passe défini.
    **Vérifié le 08/12 (`FLASH-RC3`) :** manifeste et icônes en 200 sans connexion, `/index.html` et `state.cgi` en 401.
    **Fait (`[pwa-auth]`, branche `pwa-auth`) :** lien `crossorigin="use-credentials"` et `httpfront` sert sans connexion exactement
    `manifest.webmanifest` et `icons/icon-192.png`, `icon-512.png` (`src/httpfront/openpaths.h`, `/etc/httpd-open.conf`) ;
    reste le test navigateur (test-queue `PWA-01`).
  - [x] **`tests/camera/recette.sh` preflight (fait, `[pwa-auth]`) :** affiche « card: mounted on /mnt/sd » alors que `/mnt/sd` est le tmpfs
    de remplacement (carte démontée) : tester la ligne vfat (`' /mnt/sd vfat '`). Outil de test seulement.
  - [x] **Essais faits le 08/12 sur la .24 en rc2 flash** (test-queue `FLASH-RC2`, `MBEDTLS4-*`, `PWA-01`) : recette
    27 PASS / 0 FAIL ; HTTPS Mbed TLS 4 conforme (ChaCha20-Poly1305 + X25519, reprise de session, certificat gardé) ;
    `tc100-fetch` vers GitHub et refus des mauvais certificats (exit 60) conformes. **Restent pour le propriétaire
    (navigateur ou présence) :** I18N-6, PWA-01 (après PWA-AUTH), OTA-01 (avec une release signée), WHEP, CLIP-01,
    QR-01, APITOKEN-01, TIMELAPSE-01, FAILOVER-01, AIVISION-01, SCRYPTED-01, la nuit et les 24 h.
  - [x] **(correctif le 08/12 sur `DEV`, `[cma-irq]`, à tester : `CMA-FRAG-FIX`) CMA-FRAG (trouvé le 08/12, rc3 en essai SD sur la .24, test-queue `SD-BOOT-RC3`) : le serveur vidéo ne
    redémarre pas toujours.** **Fait :** `reqbufs_retry()` dans `tc100_rtsp.c` : sur `ENOMEM`, compactage
    (`/proc/sys/vm/compact_memory`), puis à partir du 2e essai `sync` + `drop_caches=1`, attentes 1, 2, 3 s, au plus
    3 nouveaux essais (`RTSP_REQBUFS_RETRY=0..10`, `0` = comportement rc3) ; `EBUSY` (autre instance) n'est pas
    réessayé ; test hôte `tests/test_cma_frag.py` (faux pilote). Si ça ne suffit pas en mode carte : la piste du
    tampon de capture gardé entre deux démarrages reste ouverte. Constat d'origine : Dans `stream-cycles` (arrêt, 2 s, démarrage), 4 cycles sur 20 : `cma_alloc: reserved:
    alloc failed, req-size: 845 pages, ret: -16` ou `-12`, `dma alloc of size 3461120 failed`, `REQBUFS: Out of
    memory`, `tc100_rtsp` sort ; la vidéo revient seule au démarrage suivant (~90 s). `CmaFree` 11,8 Mo sur 30 Mo :
    c'est la contiguïté des 3,4 Mo du tampon de capture qui manque. Probablement la cause du 19/20 inexpliqué du 30/11.
    Pistes : réserver le tampon de capture une seule fois (pool dédié gardé entre deux démarrages, le
    `no reserved capture pool (-22)` du 12/11), ou réessayer l'allocation après un compactage
    (`/proc/sys/vm/compact_memory`) avant de quitter, ou que `rtsp-h26x start` / le chien de garde relance plus tôt.
    Mesures : `cma_alloc_fail` de `/proc/vmstat` et `CmaFree` avant chaque démarrage (déjà dans `memory.csv`).
    Pas de retour en arrière possible par réglage aujourd'hui : à prévoir avec le correctif.
  - [x] **(fait le 08/12 sur `DEV`, `[cma-irq]`, à tester : `CMA-FRAG-FIX`) IRQ-SAMPLE (seuil du contrôle, pas un défaut vu) :** source confirmée dans le code : `stream.jpg` est
    refait toutes les 0,25 s tant que quelqu'un le lit (page web, entité caméra de Home Assistant) et le JPEG passe
    par la même interruption de l'encodeur. **Fait :** champ `jpeg` (par fenêtre de 5 s) en fin de ligne STAT,
    compté par `irq-sample` avec `enc` et `sub_enc` ; tampon de `LOG` porté à 400 octets (la ligne STAT pouvait
    dépasser 300 octets dans le pire cas). Constat d'origine : sur les trois recettes du 08/12 il y a toujours
    environ 250 interruptions de plus que d'images par minute, quelle que soit la cadence (rc2 flash 25 i/s : 1728
    pour 1474 ; rc3 SD 10 i/s : 856 pour 607 ; rc3 flash 10 i/s : 841 pour 607) : une source fixe (captures JPEG,
    ~4/s ?). Le rapport passe à 25 i/s et échoue à 10 i/s. Compter le surplus en absolu (par minute) ou retirer les
    interruptions JPEG du compte ; confirmer la source.
  - [x] **CMA-FRAG, précision (prise en compte dans le correctif : `drop_caches` au 2e essai vise le cache de pages de la carte) :** en flash (rc3, même jour) `stream-cycles` 20/20 et `cma_alloc_fail 0` ; les échecs
    n'ont été vus qu'en mode carte (rc3 SD : 4/20). Chercher ce que le mode carte change (cache de pages du FAT de la
    carte, `/mnt` sur `mmcblk0p1`, mémoire libre) avant de corriger.
  - [ ] **Carte de la .24 :** nettoyée le 08/12 à midi ; depuis l'essai SD de la rc3 elle porte de nouveau le paquet
    (`wifitest/`, démarrage coupé : `tc100test/c66.img.rc3-trial`), la copie des réglages, les mises à jour du jour et
    les sauvegardes de la flash : carte d'installation, donc pas d'enregistrement dessus. À nettoyer de nouveau quand
    les essais de rc seront finis (demande du propriétaire).

- [x] **R4d. MQTT 5 (demande du propriétaire du 08/12 : « essentiel ») — fait sur `DEV` (`[mqtt5]`), à tester :
  `MQTT5-01`. Vu le 08/12 sur la .24 (rc3, carte puis flash) : protocole 5 négocié avec le broker du propriétaire
  (`tc100-mqttd.proto` = 5), publications ok ; entités Home Assistant à regarder par le propriétaire.** `tc100-mqttd` parle MQTT 5 et 3.1.1, `MQTT_PROTOCOL=auto` par défaut (MQTT 5, repli immédiat sur
  3.1.1), codes 134/135 dans la page ; vérifié contre Mosquitto 2 / 1.4 et NanoMQ (`tests/docker/mqtt5-brokers.sh`).

- [ ] **Audit de `DEV` du 08/12 (demande du propriétaire ; `main` intact, `DEV` le remplacera sur son ordre) :
  [audit-dev-2026-12-08.md](audit-dev-2026-12-08.md).** Verdict : le code ajouté est soigné, aucun défaut exploitable
  dans le nouveau code réseau ; ce qui manque, c'est la validation sur caméra. **Bloquant pour 3.5.0 :** DA-01 essai
  du correctif CMA-FRAG (rc4, SD puis flash) ; DA-02 file `to test` (89 entrées), 3.5.0 jamais lancée sur la .11 ;
  DA-03 noyau 6.18 jamais démarré sur une caméra ; DA-04 signature jamais faite sur une vraie release (publier une rc
  en pré-version ; décision du 09/12 : pas de pré-release, voir plus bas) ; DA-05 essai de 24 h et une nuit ; DA-06 adresse réelle retirée (fait dans le commit de l'audit).
  **À corriger — fait le 08/12 :** DA-07 README, DA-08 fuzz de `quirc` (il a trouvé un défaut de `perspective_map()`,
  conversion NaN vers entier, sans erreur mémoire : correctif local `src/qrscan/quirc-patches/`, fuzz.md F2), DA-09
  JSON du webhook, DA-10 branches en double de `scripts.cgi`, DA-11 identifiant hors de la ligne de commande
  (`TC100_FETCH_USER`, aussi pour `NOTIFY_UPLOAD_AUTH`), DA-12 `${TL_ROOT:?}`, DA-13 `BearerQemu` (la vraie cause :
  pas de `binfmt_misc` ARM sur l'hôte) ; à essayer sur caméra avec la rc4 : `AUDIT-DEV-FIXES` de test-queue.md.
  **Reste bloquant :** DA-01 à DA-05. **Avancement du 08/12 au soir (rc4, IPCAM1) :** essai SD 27/0/49 puis flash
  signé 27/0/49, réglages conservés (`SD-BOOT-RC4`, `FLASH-RC4`) ; DA-01 en partie (20/20 en SD, mais aucun échec CMA
  ne s'est produit : la nouvelle tentative n'a pas encore servi) ; DA-02 : la .11 n'a pas de carte microSD, essai SD
  dès qu'une carte y est mise ; DA-05 : la .24 reste en rc4 sur flash pour la nuit et les 24 h. Trouvé et corrigé :
  HOSTNAME-SD (nom remplacé par `tc100` en mode SD), vérifié sur la caméra, pour la rc suivante.
  **Avancement du 09/12 (rc5, rc6, IPCAM1 ; `test-queue.md` de `DEV`) :** DA-01 fait sur `DEV` (`CMA-FRAG-FIX` passé : un `-EBUSY` réel réessayé en rc6, cycle réussi) ; DA-03 démarré (6.18.67 en SD puis en flash, voir R4) ; DA-04 pas d'essai réel, décision du 09/12 (voir plus bas) ; DA-02 (la .11) et DA-05 (24 h en rc6) restent ouverts.
- [ ] **R5. Sortie & consolidation pré-3.5.0 (en cours le 09/12 : automatisation de `recette.sh`, découpage de la CI, archivage de `test-queue.md`, documentation 3.5.0) :** trier `test-queue.md` (archiver les anciennes entrées 3.2.x–3.4.0 déjà
  validées pour garder la file centrée sur 3.5.0) ; vérifier le premier passage de la CI GitHub (cache du noyau, étape
  CVE, artefact réduit) ; dernières versions correctives au moment de la sortie (Buildroot 2025.02.x, Mbed TLS 4.1.x,
  noyau) ; relever `STACK_MAX` à la taille F6 (3,57 Mio) une fois toutes les caméras passées par 3.4.x ; passer les
  entrées `to test` de `DEV` ; essai long de 24 h sur les deux caméras ; fusion `DEV` -> `main` (décision du
  propriétaire) ; tag `v3.5.0` ; **une fois la release publiée par la CI : `sh scripts/sign-release.sh v3.5.0` sur le
  Mac** (R4c ; tant que ce n'est pas fait, les caméras ne proposent pas la version).
  - [x] **Automatiser les vérifications `3.5.0` dans `tests/camera/recette.sh` (08/12 ; fait le 09/12, détail plus bas) :** ajouter les contrôles
    scriptables (`APITOKEN-01` jeton Bearer lecture seule, `PWA-01` routes ouvertes sans login, `I18N-6` dictionnaires,
    `SCRYPTED-01` snippets, `MBEDTLS4-HTTPS`/`FETCH`/`RAM`, `SD-BUSYBOX`, `HTTPSD-AU19D`) pour valider en une commande
    la majorité de la file `test-queue.md` et ne laisser à la main que les essais physiques (QR code, soak 24 h 6.18,
    clips Telegram).
  - [x] **Accélérer la CI GitHub (08/12 ; fait le 09/12, `[ci-shard]`) :** `Host regression tests` en 4 shards Python (`tests/ci_shard.py`), fait sur `main` et fusionné dans `DEV`. Mesuré sur GitHub : le run « CI » passe de 18–22 min à 6 min (runs 48286192119 sur `main`, 48286496918 sur `DEV`), à couverture identique.
  - [x] **Synchroniser `main` -> `DEV` (08/12) : fait le 08/12** (`update-installcard`, `d2b781af`, fusionné dans `DEV` par `73d4136d`, puis `899f55b1`).
  - [ ] **Finaliser `6.18-DCE` + WireGuard (08/12) :** après validation 24 h de `KERNEL-6.18-DCE` (≈137 Ko sous
    `0x1ce000` ; déjà démarré en SD et en flash avec la rc5 / rc6, 27/0/49), évaluer l'ajout optionnel de `CONFIG_WIREGUARD` (~70 Ko) : voir les décisions du 09/12.
  - [x] **Documentation & communauté `3.5.0` (08/12 ; fait le 09/12, `[docs-35]`) :** tableau du `README.md` complété des
    ajouts de 3.5.0, guide `docs/translating.md`, les 18 captures de `docs/screenshots/` refaites (`src/webui/screenshots`,
    version lue dans `VERSION`, PNG en palette : 743 Ko). Défauts d'interface vus sur les captures, à corriger :
    - [x] texte fixe « Firmware 3.0 (Linux 6.6) » dans plusieurs sections des Réglages (faux en 3.5.0 / Linux 6.18) ;
    - [x] sélecteur de langue de la barre du haut vide et coupé sur la page *Installer en flash* ;
    - [x] boîte de recherche des Réglages coupée en largeur téléphone (« Search settin… ») ;
    - [x] maquette des captures : la ligne « port undefined: undefined client(s) » (donnée manquante dans `mock.py`) : fait le 09/12 (`[ui-polish]`) pour les quatre.
  - [x] **Vérifications 3.5.0 automatisées dans `tests/camera/recette.sh` (09/12, `[recette-35]`) :** 18 contrôles de
    plus (93) : PWA-01/PWA-AUTH, APITOKEN-01 (jeton fourni par le testeur : `RECETTE_API_TOKEN`), I18N-6, SCRYPTED-01,
    MBEDTLS4-HTTPS/FETCH/RAM, SD-BUSYBOX, HTTPSD-AU19D (configuration et exemption de 127.0.0.1 seulement), MQTT5-01 ;
    les anciens contrôles `curl -K` passent par `tc100-fetch` (`TC100_FETCH_USER`). À lancer sur la caméra.
  - [x] **Mettre à jour `.github/workflows/lts-watch.yml` pour la stack `3.5.0` (09/12 ; fait le 09/12, `[lts-watch]`) :** la veille mensuelle
    (logique dans `scripts/lts-watch.py`, `tests/test_lts_watch.py` avec de fausses données amont) suit Linux `6.18.y` (`LINUX618_TAG`) et `6.6.y` (`LINUX_TAG`), le rôle « images » / « retour arrière » venant de `.github/kernel-series`, Buildroot `2025.02.x`, Mbed TLS `4.1.x` (image) et `3.6.x` (tests hôte) ; permissions et actions épinglées inchangées.
  - [x] **Tests de bout en bout (fait le 09/12, `[e2e-tests]`) :** `tests/test_httpfront_e2e.py` (le vrai `httpfront` sous qemu-arm devant un vrai `busybox httpd`, fichiers de `web-auth` : les trois chemins PWA ouverts en GET/HEAD, tout le reste et les variantes en 401, deux requêtes sur une connexion, configuration ouverte absente ; ignoré sans qemu-arm, lancé par `host-tests-extra` et `local-ci.sh cross`) et `tests/test_httpsd_keepalive_lockout.py` (vrai `tc100-httpsd` en TLS, 10 mauvais mots de passe depuis l'adresse non-loopback de la machine sur une connexion keep-alive : la 11e requête n'est ni répondue ni transmise au backend, y compris pipelinée ; ignoré sans `HTTPSD_BIN`, lancé par `whep-interop.sh`).
  - **Plus tard (décision du propriétaire du 09/12) :** AU-41.

**Décisions du propriétaire du 09/12 :**
- **3.5.0 finale avec le noyau 6.18 :** on attend l'essai de 24 h et la .11 en 6.18 (rc6 de `DEV`), puis `DEV` passe dans `main` avant le tag `v3.5.0`.
- **Pas de pré-release publique pour l'instant** (pas de tag rc) : DA-04, l'essai réel de `sign-release.sh`, attend le tag `v3.5.0` ou une décision ultérieure.
- **F5 :** garder le bundle de certificats complet (item F5 fermé : décidé, rien à faire).
- **WireGuard dans le noyau 6.18 :** à évaluer après l'essai de 24 h (module, outil `wg`, page de réglage simple, éteint par défaut, sur `DEV`, carte SD d'abord).
  - Étude faite le 09/12 : [upgrade-3.5/wireguard.md](upgrade-3.5/wireguard.md) (intégré `=y` : +25 Ko, tient sous `0x1ce000` ; en module : ne tient pas, +232 Ko ; `wg` : 21 Ko xz).
- **AU-41** : plus tard (les tests de bout en bout PWA / verrouillage `httpsd` sont faits, `[e2e-tests]`).

## Pistes P36 (initialement prévues post-3.5.0, intégrées à 3.5.0-rc7/rc8 sur décision du 09/12, éteintes par défaut)

Implémentées sur `DEV` (rc7/rc8, toutes éteintes par défaut) et vérifiées sur IPCAM1 (voir `test-queue.md`, entrées `P36-01` à `P36-07` pour les essais restants côté propriétaire) :

- [x] **P36-01. Import de certificat HTTPS personnalisé (CA locale / Let's Encrypt) dans l'UI :** permettre d'importer
  une paire certificat + clé `.pem` dans *Réglages → Sécurité* (en plus du certificat auto-signé généré sur la caméra)
  pour supprimer les avertissements navigateur sur le LAN et rendre l'installation PWA / WebRTC fluide sur iOS et Safari.
  (fait sur DEV, `P36-01` passé sur IPCAM1 rc7)
- [x] **P36-02. Planification horaire autonome (*Schedules*) basée sur les profils de présence :** programmer sur la
  caméra (via `crond` + `presence-mode.sh`, sans dépendre de Home Assistant) des plages horaires (ex. mode
  confidentialité en journée, détection + alertes la nuit, LED frontale éteinte selon l'heure). (fait sur DEV, éteint par défaut, vérifié sur IPCAM1 rc7/rc8)
- [x] **P36-03. Filtre anti-faux-positifs sur la détection de mouvement :** ignorer automatiquement les changements
  globaux de luminosité (> 60–70 % des cellules actives simultanément : phares, nuages, allumage d'une pièce, bascule IR)
  et les micro-impulsions d'une seule cellule (< 0,5 s). (fait sur DEV, éteint par défaut ; bascule jour/nuit validée, tests lumière/phares/passage côté propriétaire)
- [x] **P36-04. Événements ONVIF Motion natifs (`PullPoint` / `CellMotionDetector`) dans `tc100-onvifd` :** remonter
  les détections de mouvement directement aux NVR standards (Synology Surveillance Station, Blue Iris, Shinobi, NVR
  matériels) sans nécessiter MQTT. (09/12 : déjà en place depuis le 05/11, `e7ac59b6` : PullPoint, `MotionAlarm` et
  `CellMotionDetector`, 4 abonnements ; ajouté pour la rc7 l'en-tête WS-Addressing des réponses Events, entrée P36-04.
  Pas de notification « push » `Subscribe` (WS-BaseNotification) : à faire seulement si un NVR du propriétaire l'exige.)
- [x] **P36-05. Tableau de bord « Flotte » (Multi-caméras mDNS) :** en complément de Multi-View, une vue des caméras
  TC100 du LAN (version, uptime, RAM, signal Wi-Fi, drops) avec action groupée en un clic (basculer un mode présence ou
  lancer la vérification des mises à jour sur toute la flotte). (09/12 : fait sur DEV pour la rc7, éteint par défaut, entrée
  P36-05 : carte Réglages -> Système -> Flotte, `tc100-mdnsbrowse`, `up=` dans le TXT mDNS ; RAM et pertes de paquets
  pas encore affichées : elles demanderaient le mot de passe de chaque caméra rien que pour lire.)
- [x] **P36-06. Alertes de sécurité actives (anti-intrusion LAN) :** notification optionnelle (Telegram / MQTT) lorsqu'une
  IP est bannie par `httpfront` / `tc100-httpsd` après échecs répétés (brute-force) ou lors d'un changement de mot de
  passe / politique de sécurité (fait sur DEV, éteint par défaut, alerte MQTT vérifiée sur IPCAM1 rc7 ; Telegram/Ntfy côté propriétaire).
- [x] **P36-07. Upload S3 / MinIO (en plus de WebDAV) :** support `PUT` signé AWS SigV4 via `tc100-fetch` vers un bucket
  MinIO / Garage / S3 local ou distant pour archiver les clips d'alerte de manière chiffrée et immuable. (09/12 : fait sur DEV pour
  la rc7, éteint par défaut : `tc100-fetch --aws-sigv4`, `NOTIFY_UPLOAD_SIGV4` de `notify.conf`, entrée P36-07 ; 10/12 : étendu aux clips MP4 d'alerte, à l'export time-lapse `TIMELAPSE_EXPORT_SIGV4` et aux champs UI *Alertes* et *Timelapse*.)

## Refactoring post-3.5.0 (dette technique — chantiers indépendants, consigné le 10/12)

À traiter **après la sortie stable de `v3.5.0`**, chaque fichier dans sa propre branche courte dédiée (zéro changement fonctionnel, tests hôte + QEMU + essai caméra SD/flash obligatoires, sans augmenter la taille flash ni la RAM) :

- [ ] **REF-01. Découper `src/tc100rtsp/tc100_rtsp.c` (~5 530 lignes) :** concentre la capture V4L2/ISP, l'encodage H.264/H.265/JPEG, le serveur RTSP/RTP (TCP/UDP), la détection de mouvement + filtre, l'audio/backchannel, l'OSD et l'enregistrement. À découper en unités de compilation propres (`rtsp_proto.c`, `motion_detect.c`, `audio_io.c`, `osd.c`, etc.) tout en gardant les tests `test_rtsp` / `test_util` / `test_rec` / `test_livemp4` 100 % verts.
- [ ] **REF-02. Découper `scripts/mqtt-bridge.sh` (~3 330 lignes) :** script shell très dense (Home Assistant Discovery, commandes, télémétrie, reconnexion). Extraire des modules sourçables (`scripts/mqtt.d/` : discovery, handlers, telemetry) ou migrer les boucles chaudes vers `tc100-mqttd` pour réduire les forks et les risques de régressions `busybox ash`.
- [ ] **REF-03. Découper `www/settings.html` (~2 850 lignes) et `src/webui/index/95-settings-page.js` (~1 410 lignes) :** séparer le script inline de `settings.html` dans `src/webui/index/` et scinder `95-settings-page.js` par onglet/domaine (VPN, Flotte, Horaires, Certificat, Détection).
- [ ] **REF-04. Découper `src/onvifd/onvifd.c` (~2 340 lignes) :** séparer SOAP/XML, WS-Discovery, Media/Profiles et Events (PullPoint + WS-BaseNotification Push) en fichiers dédiés.
- [ ] **REF-05. Découper `www/cgi-bin/state.cgi` (~1 780 lignes) et `www/cgi-bin/action.cgi` (~1 305 lignes) :** poursuivre l'extraction vers `scripts/action.d/` / `scripts/state.d/` pour garder les points d'entrée CGI courts et lisibles.
- [ ] **REF-06. Consolidation post-3.5.0 (décisions du 09/12) :** passage en branche unique `main` + branches courtes par chantier ; archivage/retrait de la série noyau `patches/kernel-6.6/` (et de son workflow CI) une fois Linux 6.18 validé sur IPCAM1 et IPCAM2 ; relèvement de `STACK_MAX` à la taille F6 (3,57 Mio).

## Audit détaillé du 2026-12-03 (demande du propriétaire)

Cinq relectures en lecture seule de `DEV` (`6a203938`) : patches noyau, code de streaming, démons réseau, scripts de
démarrage / flash / mise à jour, interface web + tests + CI + dépôt ; plus des contrôles transverses (28 patches passent
`git apply --stat`, 0 lien Markdown cassé, versions et noyau 6.6.163 concordants). Rien n'est corrigé. « Vérifié » =
relu dans le code (les points les plus graves ont été relus deux fois) ; « plausible » = le gain ou l'effet reste à
mesurer. Ce qui figurait déjà plus bas ou dans les audits du 16/11, 24/11 et 27/11 n'est pas repris. La règle du 01/12
s'applique à chaque point : interrupteur ou chemin de retour, test hôte, entrée `test-queue.md`, essai caméra avant
release ; noyau sur carte SD d'abord, un changement noyau à la fois.

**Branche :** les corrections utiles aux caméras installées (httpsd, scripts) vont sur `main`, puis `main` est fusionné
dans `DEV` ; le noyau et tout ce qui touche la table flash vont sur `DEV`.

### 1. Défauts vérifiés, par ordre de priorité

- [x] **AU-01. (mesure confirmée sur `.11` le 05/12 : `0x20150000=0x000383FF` ; patch `0031` ajouté sur `DEV` le 05/12 avec interrupteur `0644` `i2c_ak39.legacy_sda_mask=1`, à tester sur carte SD : `DEV-3.4.0` / `AU01-I2C-CLK`) I2C : le masque du délai SDA est posé par un OU au lieu d'un ET (patch `0005`, `ak39_i2c_clockrate`).**
  Sans `sda-delay` dans le DT (cas de la TC100), `sda_delay = ~AK39_I2C_CLR_DELAY` puis `i2c_val |= sda_delay` : tous
  les bits du registre de contrôle passent à 1 sauf 7-8, dont START, NOSTOP, INTEN, le diviseur au maximum et
  `TXDIV_512`. Selon la formule du pilote, le bus tournerait à environ 7 kHz au lieu de 117 kHz ; chaque transfert est
  en attente active non préemptible (une mise à jour de gain F23 = 6-7 transferts, peut-être 30-40 ms de kworker).
  Cela expliquerait aussi le START que le patch `0028` contourne, et le message de démarrage « Unable to achieve
  desired frequency 100KHz ». **D'abord une mesure sans risque** : lire `devmem 0x20150000` et chronométrer une
  boucle d'`i2cget -y -f 0 0x40 <reg>`. Comparer avec le pilote 4.4 d'origine : si l'original fait la même chose,
  l'image actuelle a été validée ainsi. Ensuite seulement : un ET, avec un interrupteur 0644 qui remet l'ancienne
  valeur (noyau SD, image seulement, pas de risque de brique). Effort S. Code vérifié ; **mesure faite le 05/12 sur
  `.11` (3.3.0-dev1) :** `devmem 0x20150000 32` retourne `0x000383FF` (`TXDIV_512=1`, `TX_CLK_DIV=0xF`, `NOSTOP=1`,
  `NACKEN=1`), ce qui confirme le bug du OU sur le matériel réel (~7,3 kHz). Correction noyau réservée au cycle post-3.3.0 (carte SD d'abord).
- [x] **AU-02. (fait le 04/12 sur `main`, `[httpsd-1203]`, à tester : `HTTPSD-1203`) `tc100-httpsd` : une requête reçue en partie n'expire jamais (`src/httpsd/tc100_httpsd.c:934-941`).**
  En `S_REQ_HDR` avec `ibuf_len > 0`, aucune des trois branches de délai ne s'applique. Avec 4 places par défaut et
  `HTTPSD_PER_IP 4`, un seul hôte du réseau local ouvre 4 sessions TLS, envoie 1 octet sur chacune, et HTTPS reste
  bloqué indéfiniment (httpsd est actif par défaut depuis 3.2.2). Correction : un délai absolu pour les en-têtes
  (~10 s depuis l'accept ou le dernier keep-alive, non renouvelé à chaque lecture) et une limite par IP inférieure au
  nombre de places (par exemple max/2). Effort S, `main`. Vérifié.
- [x] **AU-03. (fait le 04/12 sur `main`, `[httpsd-1203]`, à tester : `HTTPSD-1203`) `tc100-httpsd` : le verrouillage après échecs se contourne en changeant d'adresse (`httpsd_http.h:527-534`).**
  Quand la table est pleine, l'entrée la plus ancienne est reprise, même verrouillée, et son compteur repart à 1 :
  65 adresses en tourniquet suffisent pour deviner sans limite. httpfront exempte 127/8, et toutes les requêtes HTTPS
  lui arrivent de 127.0.0.1 : sa propre protection ne compte donc pas les essais faits par HTTPS. Même classe de
  défaut que celle corrigée le 16/11 dans httpfront. Correction : reprendre la règle `lock_note` de httpfront (ne
  jamais évincer une entrée verrouillée, refuser les nouvelles adresses quand la table est pleine), passer à
  `CLOCK_MONOTONIC` (aujourd'hui `time(NULL)`, que le saut NTP déplace), et ajouter un test d'éviction dans
  `httpsd_test.c`. Effort S, `main`. Vérifié.
- [x] **AU-04. (fait le 04/12 sur `main` : busybox 1.37 passe bien `X-Forwarded-For` aux CGI, vérifié dans sa source ; `[httpsd-1203]`, à tester : `HTTPSD-1203`) En HTTPS, tous les clients sont vus comme 127.0.0.1 par les CGI.** `func.cgi`, `action.cgi` et
  `scripts/action.d/system.sh` lisent `REMOTE_ADDR` (`_rl_ip="${REMOTE_ADDR:-unknown}"`). Conséquences : les limites
  par IP (3 redémarrages par 300 s, 20 POST par 60 s, éditeur de configuration 5 par 60 s) sont partagées par tous
  les utilisateurs HTTPS, et `audit.log` note `ip=127.0.0.1`. httpsd ajoute bien `X-Forwarded-For` (et retire celui du
  client), mais rien ne le lit. Correction : si `REMOTE_ADDR` vaut 127.0.0.1 et que `HTTP_X_FORWARDED_FOR` est une
  adresse IPv4, utiliser celle-ci ; exempter aussi le loopback de `PERIP` dans httpfront (`httpfront.c:572`). À
  vérifier sur caméra : busybox httpd transmet-il bien `X-Forwarded-For` aux CGI ? Effort S, `main`.
- [x] **AU-05. (fait le 04/12 sur `main`, `[fix-1203]`, à tester : `AU05-NIGHT720`) `NIGHT_720P` ne s'applique jamais (`v3/linux66-sd/rtsp-launch.sh:60` et `:90`).** `dnc()` est défini à
  la ligne 90 mais appelé dès la ligne 60 : dans ash, l'appel échoue et le test est toujours faux. Avec
  `NIGHT_720P=1`, le serveur redémarre bien à chaque bascule jour / nuit, mais il reste en 1080p. Le défaut date de
  `686bbf48` ; les tests (`test_main_720.py`, `test_daynight_catalog.py`) ne vérifient que la présence de la chaîne.
  Correction : définir `dnc()` avant la ligne 51, et ajouter un test qui exécute vraiment le lanceur. Effort S,
  `main`. Vérifié.
- [x] **AU-06. (fait le 04/12 sur `main`, `[install-lock]`, relu par `reviewer`, à tester : `INSTALL-LOCK`) Ni l'installation depuis la carte SD ni le retour au firmware d'origine ne sont protégés contre un
  redémarrage.** Le redémarrage web, l'arrêt, le bouton (8 s) et le cron ne regardent que le verrou de la mise à jour
  web (`scripts/update-locked.sh` : `/tmp/update66.running`). `flashinstall.cgi` prend `/tmp/install66.running`, que
  personne ne lit. `install66.sh` n'arrête ni le housekeeper ni `web-guard` (contrairement à `update66.sh:225-228`).
  `restore-stock.sh` n'arrête rien, et `auto-install.sh` le lance au démarrage avec tous les services actifs. Ce
  n'est pas une brique (la carte redémarre la 3.0), mais un retour au firmware d'origine coupé en route ne reprend pas
  seul. Correction : le même verrou (répertoire avec pid et heure) pour les deux scripts, lu par `update-locked.sh`,
  et le même arrêt des services que `update66.sh`. Effort S, `main` (scripts d'installation : relecture `reviewer`
  avant fusion). Vérifié.
- [x] **AU-07. (fait le 03/12 sur `DEV`, patch `0030`, relu par `reviewer`, à tester : `VI-GPHYS`) `AK39_VI_G_PHYS` déréférence NULL pour un tampon qui n'est pas en MMAP (patch `0006`, `vi_default`).**
  Après un `REQBUFS` en USERPTR ou DMABUF, le plan n'a pas encore de mémoire : `vb2_dma_contig_plane_dma_addr()` lit
  par un pointeur NULL avant même le test `!y`. Le oops survient avec `vdev->lock` tenu, et la vidéo reste morte
  jusqu'au redémarrage (déclenchable par root seulement). Correction : `-EINVAL` si `q.memory != VB2_MEMORY_MMAP`, et
  retirer `VB2_USERPTR` (patch `0011`, dont le seul utilisateur, `RTSP_ZEROCOPY`, a été retiré le 24/11) et
  `VB2_DMABUF` (`src/` n'utilise que MMAP). Effort S, `DEV`, noyau SD. Vérifié en lisant le code.
  **Correction minimale sur `DEV` le 03/12 (patch `0030`), à tester sur carte SD (`test-queue.md` VI-GPHYS) :**
  `-EINVAL` sauf en MMAP avec un plan qui a sa mémoire (`vb2_plane_cookie()` non NULL). Le retrait de `VB2_USERPTR` et
  `VB2_DMABUF` reste à faire (à part, un patch à la fois).
- [x] **AU-08. (fait le 03/12 sur `DEV`, patch `0029`, relu par `reviewer`, à tester : `AMPDU-DEFAULT`) `ampdu_tx` : la valeur validée n'est pas le défaut du C (règle 1 d'AGENTS.md ; patch `0023`).** Le
  code a `rtl8xxxu_ampdu_tx = true`, alors que `WIFI_AMPDU_TX=0` est le défaut validé depuis le 14/11. `autorun`
  écrit 0 après une éventuelle association, puis force `wpa_cli reassociate` (quelques secondes sans réseau). Et le
  mode secours de l'initramfs tourne avec la valeur qui provoque des coupures de 1 à 5 s. Correction : `false` par
  défaut dans `0023`, et `autorun` n'écrit `1` que si `WIFI_AMPDU_TX=1`. Effort S, `DEV`, noyau SD. Vérifié.
  **Corrigé sur `DEV` le 03/12 (nouveau patch `0029`, pour pouvoir le retirer seul ; `0023` inchangé), à tester sur
  carte SD (`test-queue.md` AMPDU-DEFAULT).** `autorun` n'écrit plus que si `boot.conf` diffère du noyau : `1` pour
  `WIFI_AMPDU_TX=1` (sans réassociation : aucune session n'était ouverte), `0` pour un noyau sans `0029` (retour
  arrière). Rien à faire dans `S39tc100-linux66` ni `initrd-rescue` : ils ont désormais la valeur du noyau.
- [x] **AU-09. (fait le 04/12 sur `main`, `[fix-1203]`, à tester : `AU09-RTSP-DEFAULTS`) Les vrais défauts de neuf réglages de `tc100_rtsp` ne sont que dans `rtsp-launch.sh` (règle de la
  source unique).** Le lanceur met à 1 `RTSP_ALSA_DIRECT`, `RTSP_AUDIO_HPF`, `RTSP_AUDIO_AGC`, `RTSP_AUDIO_DUCK`,
  `RTSP_ABR`, `RTSP_MD_ENC`, `RTSP_REC_AAC`, `RTSP_NIGHTSTYLE` et `RTSP_LOWLIGHT_FPS` (lignes 92-94, 128-130) ; le C ne
  les active que sur `'1'`, et ses commentaires disent encore « off by default » (`tc100_rtsp.c:2567-2569`, `:13`).
  Tout autre lancement (`v3/dev/try-rtsp.sh`, à la main, les tests hôte) fait donc tourner la chaîne de la 3.0.
  Correction : les valeurs validées deviennent les défauts du C (`!(e && e[0]=='0')`), retirer les `export`,
  corriger les commentaires et les tests. Comportement identique sur caméra. Effort S. Vérifié.
- [x] **AU-10. (fait le 05/12 sur `main`, `[v3.3.0]` : `autorun-linux66.sh` lit `RTSP_USER` depuis `/mnt/config/rtsp.env` avant de synchroniser `rtspserver.conf` ; `scripts/action.d/video.sh` (`set_video_size`) conserve `USERNAME` et `USERPASSWORD` existants quand omis et synchronise `RTSP_USER` dans `rtsp.env`) Le nom d'utilisateur RTSP a deux sources.** `rtspserver.conf USERNAME` sert aux URL affichées (UI,
  découverte MQTT, extraits Frigate), alors que `rtsp.env RTSP_USER` sert au serveur (`-u`), à ONVIF et à WHEP.
  `autorun` réécrit `USERNAME=root` à chaque démarrage (`${RTSP_USER:-root}`, sans charger `rtsp.env`). De plus,
  `set_video_size` (documenté dans `docs/api.md`) écrit `USERNAME` et `USERPASSWORD` à vide si les champs sont
  absents. Correction : une seule clé (`RTSP_USER`), `USERNAME` dérivé ou supprimé, et garder les valeurs existantes
  quand les champs manquent. Effort S-M, `main`. Vérifié.
- [x] **AU-11. (fait le 04/12 sur `main` : seule la sauvegarde du firmware d'origine bloque (`flash-stock.bin`, `env-stock.bin`), une carte non montée est vérifiée par un montage en lecture seule, une carte illisible se formate ; `[install-lock]`, à tester : `INSTALL-LOCK`) `scripts/sd-format.sh` ne protège pas la sauvegarde de la flash d'origine qu'il dit protéger.** L'en-tête
  annonce un refus si la carte contient `flash-stock.bin`, mais `card_boot_file` (lignes 30-37) ne cherche ni
  `flash-stock.bin` ni `tc100-3/backup`. Le contrôle ne fonctionne d'ailleurs que si la carte est montée, et aucun
  test ne couvre ce script. Une carte qui ne garde que `tc100-3/backup/` est formatée, et le seul retour au firmware
  d'origine est perdu. Correction : refuser si `tc100-3/backup` ou `flash-stock.bin` existe, ou si la carte n'est pas
  montée ; ajouter un test hôte avec un faux `mkfs`. Effort S, `main`. Vérifié.
- [x] **AU-12. (fait le 05/12 sur `main`, `[v3.3.0]` : à `mkfs_time` égal, `v3/linux66-sd/vendor-mount` compare désormais le MD5 sur `bytes_used` comme `update66.sh` `vendor_moved` et préfère l'ancien emplacement si les octets diffèrent ; couvert par `tests/test_flash_f6.py`) F6 : `vendor-mount` et `update66.sh` ne font pas le même choix quand les deux images ont le même
  `mkfs_time`.** `vendor-mount` (lignes 63-65) monte alors la nouvelle partition sans vérifier son contenu ;
  `update66.sh` (`vendor_moved`, lignes 49-56) exige deux copies identiques (md5). Après un déplacement raté qui
  continue avec un simple avertissement (`:334`), une copie abîmée mais montable peut donner un `isp.conf` faux ou
  vide, donc plus d'image. Correction : un seul helper ; à `mkfs_time` égal, comparer le md5 sur `bytes_used` ou
  préférer l'ancien emplacement. Effort S, `DEV`. Plausible (il faut une écriture ratée).
- [x] **AU-13. (fait le 05/12 sur `main`, `[v3.3.0]` : `flashw -B DIR PART` sauvegarde + sync + drop_caches + vérifie le MD5 sans effacer ; `update66.sh` sauvegarde `stack`, `kernel`, `initrd` avant d'effacer la première partition puis efface `BK=`) `update66.sh` sauvegarde chaque partition juste avant de l'écrire, pas toutes d'abord** (`flashw -b`
  dans la boucle d'écriture, `:286` et `:342-357`). Une erreur de la carte pendant la sauvegarde du noyau arrive
  après la réécriture de `stack` : versions mélangées. Correction : lire et vérifier toutes les sauvegardes d'abord,
  puis écrire sans `-b`. Effort M, `DEV` (avec F6), relecture `reviewer`. Plausible, rare (l'espace libre est
  vérifié avant).
- [x] **AU-14. (fait le 04/12 sur `main`, `[fix-1203]`, à tester : `AU14-ALARM`) Le son d'alarme se redéclenche à chaque tour de boucle, en C comme en shell**
  (`src/supervisord/supervisord.c:1264-1271`, `controlscripts/sound-detection:276-286`). Pendant un bruit long :
  toutes les 2 s, un `mqtt-bridge.sh publish` synchrone et un `notify.sh`. De plus, la notification d'alarme partage
  la temporisation `sound` et se trouve masquée 15 s par la notification de son qui la précède. Correction : n'agir
  que sur le passage de l'arrêt à l'alarme, donner à l'alarme son propre type de notification, et écrire dans la FIFO
  de `tc100-mqttd` au lieu de lancer le script. Effort S, `main`. Vérifié (coût CPU non mesuré).
- [x] **AU-15. (fait le 04/12 sur `main`, `[httpsd-1203]`, à tester : `HTTPSD-1203`) `tc100-httpsd` accepte `Transfer-Encoding: chunked` mais ne transmet pas le corps** (`httpsd_http.h:246`,
  `tc100_httpsd.c:556`). Les octets des morceaux sont lus comme une nouvelle requête (400), et l'envoi est perdu
  sans message. Correction : répondre 411. Effort S, `main`. Vérifié.

- [x] **AU-16. Couche CGI (relecture du 03/12 en complément) — fait le 04/12 sur `main`, `[cgi-1203]`, à tester :
  `CGI-1203`.** Une mise à jour web sans carte refusée après l'arrêt des services laissait la caméra sans vidéo jusqu'à
  un redémarrage manuel : elle redémarre maintenant seule (rien n'est écrit en flash), comme un paquet non installé
  dans les 15 min (`UPDATE66_IDLE_S`). L'éditeur de configuration et l'assistant gardent les droits des fichiers
  secrets (SECRET-MODES) ; l'éditeur valide comme l'import des réglages. `set_http_password` = `set_all_password`
  (mot de passe plus renvoyé dans la page, plus de double décodage). `whep.cgi` exige `application/sdp`. L'assistant
  ne garde que la première ligne de l'hôte et de l'utilisateur MQTT (un `%0A` écrivait une ligne dans `mqtt.conf`,
  lu par le shell). JSON : tous les octets de contrôle échappés ; `showlog` échappe dmesg et le journal vidéo.
- [x] **AU-17. (fait le 05/12 sur `DEV` : `httpsd_host_allowed()` dans `src/httpsd/` et `host_hdr_ok()` dans `src/httpfront/` répondent `421 Misdirected Request`, câblés sur `HTTPSD_HOST_CHECK` et `HTTPSD_ALLOWED_HOSTS` de `boot.conf`) Rebinding DNS : aucun contrôle de l'en-tête `Host` (httpfront, httpsd) — décision du propriétaire.**
  Une page web malveillante ouverte sur le réseau local peut, en faisant pointer son nom vers l'adresse de la caméra,
  devenir de même origine et utiliser le mot de passe par défaut s'il n'a pas été changé (SEC-8), puis
  `configeditor.cgi`. Correction possible : 421/403 si `Host` n'est ni une adresse IP, ni le nom de la caméra, ni
  `nom.local`, ni un nom d'une liste de `boot.conf` (proxy inverse). Risque : couper un accès par un autre nom ;
  d'où la décision. Effort S-M. Plausible (Chrome bloque déjà en partie, Firefox et Safari non).
- [x] **AU-18. (fait le 04/12 sur `main`, `[cfglock-1204]`, relu par `reviewer` ; un refus remonte à la page et à MQTT ; reste : import des réglages et `auto-night-detection` sans verrou ; à tester : `CFGLOCK-1204`) Fichiers de réglages modifiés sans verrou.** `rewrite_config`, `mqtt-bridge.sh`, `presence-mode.sh`,
  `rwconf`, `set_conf` de l'assistant et l'éditeur réécrivent les mêmes fichiers sans verrou commun : deux écritures
  simultanées perdent une modification, et l'éditeur réécrit le fichier entier lu au chargement de la page.
  Correction : un verrou `mkdir` par fichier (reprise d'un verrou périmé comme `SavesOneAtATime`), et l'éditeur
  refuse si le fichier a changé depuis sa lecture. Effort M. Plausible.
- [ ] **AU-19. ((a) et (b) faits le 04/12 sur `main` (`BOOT-1204`, `HTTPSD-1204`), (d) fait le 08/12 sur `main` (`HTTPSD-AU19D`), (e) fait sur `DEV` (`v3/dev/vi_gphys_probe.c`, paquet de test), (c) fait sur `DEV` (`[au19c]`, `SDFORMAT-AU19C`) ; tout est fait, reste les essais au 09/12 : à confirmer : `BOOT-1204`, `HTTPSD-1204`, `HTTPSD-AU19D`, `SDFORMAT-AU19C`, toutes `to test`) Petits restes des corrections du 04/12.** (a) `update66.sh` relance toujours le bouton reset après
  une mise à jour, même s'il était coupé (`install66.sh` et `restore-stock.sh` ne le font plus) ; (b) httpsd : un
  *corps* de requête envoyé lentement n'est borné que par l'inactivité de 30 s ; (c) une copie de la flash d'origine
  réduite aux sauvegardes par partition de la première installation (si `flash-stock.bin` a été effacé) ne bloque
  pas le formatage de la carte, faute de pouvoir la distinguer par son nom [fait : reconnue par son contenu, `sd-format.sh`] ; (d) un attaquant avec 65 adresses du
  réseau local peut remplir la table de verrouillage de httpsd et refuser HTTPS aux autres pendant 300 s (même règle
  que httpfront, HTTP reste disponible ; corrigé dans les deux : une table pleine de verrous ne refuse plus les autres adresses
  300 s, elles partagent un seul compteur de 10 échecs par minute et ne sont refusées que 60 s une fois dépensé ; une
  adresse verrouillée n'est jamais évincée, 127/8 reste exempt, mémoire fixe) ; (e) [fait] la sonde du cas refusé de VI-GPHYS : `vi-gphys-probe` (USERPTR/DMABUF refusés, `--mmap` en
  témoin), dans `tc100test/` seulement.

### 2. Optimisations

- [x] **AU-20. (fait le 05/12 sur `DEV`, patch `0032` : `isp2_module_fini` sonde `ISP_UNDER_WORKING` au lieu du `msleep(500)` fixe, interrupteur `0644` `ak_isp.fini_fast=0` pour retour arrière) Arrêt et démarrage du flux ISP : `msleep(1)` dure 10 à 20 ms (HZ=100, sans `HIGH_RES_TIMERS`).**
  L'ancienne attente de pause (100 × `msleep(1)`) coûtait donc 1 à 2 s par arrêt, pas les 100 ms écrites pour
  ISP-PAUSE (patch `0027`). Il reste aussi le `msleep(500)` de `isp2_module_fini` à chaque arrêt, le rechargement
  de `isp.conf` à chaque démarrage (le réglage est libéré dans `akisp_put_locked`), et les boucles de 50 à 200
  `msleep(1)`. Le `usleep_range` de `ae_work`, qui devait tomber dans le retour vertical, tombe 10 à 20 ms plus tard
  (plausible). À faire : corriger le critère d'ISP-PAUSE (mesurer l'écart entre l'arrêt et la première image, gain
  attendu ≥ 1 s) ; puis, derrière un interrupteur 0644, remplacer les 500 ms par une attente bornée sur
  `ISP_UNDER_WORKING`, et garder le réglage analysé d'une session à l'autre. Effort S (doc) / M (code), `DEV`, noyau
  SD ; le `msleep(500)` protège peut-être un DMA en cours : risque moyen.
- [x] **AU-21. (partie MQTT faite le 04/12 (`AU21-MQTT-OFF`) ; `BC_*` pour `PRIVACY_SCREEN`, `IRCUT_REASSERT_MIN` et `svc_on` faits le 04/12 (`BOOT-1204`) ; laissés exprès : les deux lectures de début de démarrage, les deux `inventory` (le premier sert avant la vidéo), le `sleep 0.2`) Démarrage : environ 3 s perdues à l'étape 10 quand MQTT est coupé (le défaut).** `tc100-mqttd` sort
  avant d'écrire son pidfile, et `controlscripts/mqtt-bridge` l'attend 30 × 0,1 s. Correction : `svc_on mqtt-bridge &&`
  dans `autorun`, et arrêter d'attendre dès que le processus est sorti. Même section : `boot.conf` relu par
  `sed`/`grep`/`svc_on` alors que `autorun` a déjà les variables `BC_*` ; `inventory.sh --quick` et `hwcheck` lancés
  avant la vidéo puis à nouveau 20 s plus tard ; un `sleep 0.2` après chaque lancement en arrière-plan. C'est un cas
  concret du point « Temps de démarrage » plus bas. Effort S-M. Code vérifié, gain à mesurer.
- [x] **AU-22. (fait le 04/12 sur `main`, `[fix-1203]`, à tester : `AU21-MQTT-OFF`) `mqtt-bridge.sh` cherche un broker avant de regarder `MQTT_ENABLE`, à chaque événement.** Les
  appelants (mouvement, bascule jour / nuit en synchrone, redémarrage, son, sabotage) lancent ce script de 139 Ko,
  qui lance environ 4 `ping` vers `homeassistant`, `hassio`, `home-assistant` et la passerelle avant de sortir. Cela
  coûte des requêtes DNS au routeur même avec MQTT coupé. Correction : tester `MQTT_ENABLE` en premier, et un
  `grep -q '^MQTT_ENABLE=1'` côté appelants. Effort S, `main`. Vérifié (coût estimé).
- [x] **AU-23. (fait le 05/12 sur `DEV`, `[dev-3.4.0]` : hook `MBEDTLS_SLIM_CONFIG` dans `v3/buildroot/external.mk` avant `MBEDTLS_CHECK_DTLS_SRTP`, à tester : `AU23-MBEDTLS`) Mbed TLS est livré avec sa configuration complète (flash, partition `stack`).** Après F3 (suppression
  de `curl`), seuls httpsd, whep et `tc100-fetch` l'utilisent. DES, CAMELLIA, ARIA, DHM, les suites PSK, ECJPAKE,
  les courbes brainpool / secp192 / 224 / k1, NIST_KW, PKCS5/12 et le connection ID DTLS seraient du poids mort ;
  estimation 80 à 150 Ko de xz, non mesurée. Correction : un hook post-configure `scripts/config.py unset …` dans
  `v3/buildroot/external.mk`. Garder RSA et ECDSA, SHA-384, GCM et ChaCha pour `fetch`, et ce que WebRTC demande aux
  navigateurs. Effort M, `DEV`, risque d'interopérabilité : essais `FETCH-01` et `WHEP` avant.
- [x] **AU-24. (fait le 04/12 sur `main`, `[httpsd-1204]`, relu : 59,9 -> 51,2 Ko par place, tampons non résidents au repos ; tampon TLS de 16 Ko inchangé (option de compilation de Mbed TLS) ; à tester : `HTTPSD-1204`) `tc100-httpsd` : environ 59 Ko de RAM par place, tous rendus résidents par un `memset`**
  (`tc100_httpsd.c:71-82`, `467`), plus les tampons de 16 Ko de Mbed TLS. Correction : ne mettre à zéro que les
  en-têtes, réduire `obuf` / `txbuf`, et prendre un tampon de sortie TLS de 4 Ko. Gain possible ~100 Ko, à mesurer
  (PSS mesurée 1,2 Mo). Effort S.
- [x] **AU-25. (complet le 05/12 sur `DEV`, `[dev-3.4.0]` : pas AWB 128 octets + lectures alignées 32 bits dans `qp_skip_update`, à tester : `AU25-SIMD-LUMA`) `tc100_rtsp` : lectures octet par octet de la mémoire de capture non cachée pour les statistiques.**
  `post_awb_sample` fait 32 400 lectures toutes les 0,5 s, et la boucle tourne avant le test `hold`, donc pour rien
  pendant les 2 s qui suivent chaque changement de gain. `qp_skip_update` (opt-in T1) fait 8 160 lectures par image.
  Correction : test `hold` avant la boucle, grille AWB plus grossière, lectures de la luma par mots alignés. Estimation
  ~1 % de CPU (AWB) et 1 à 3 % (QP_SKIP), à mesurer avec `RTSP_PROFILE`. Effort S ; un contrôle de la balance des
  blancs sur caméra est nécessaire.
- [x] **AU-26. ((a), (b), (c), (d), (f) et une partie de (e) faits les 03-04/12 sur `main` (`AU26B-FRAMECH0`, `RTSP-1204`, relu) ; restent les relectures de répertoires toutes les 400 ms) fait le 04/12 sur `main`, `[fix-1203]`, à tester : `AU26B-FRAMECH0` ; (a), (c)-(f) ouverts) Petits gains de `tc100_rtsp` (S chacun, faible risque) :**
  - (a) l'anneau d'enregistrement (≥ 1 Mio) et son thread ne sont jamais libérés après une séance d'enregistrement
    (`rec.c:904-916`) ;
  - (b) `/tmp/frame_ch0.jpg` est écrit (jusqu'à 4 fois par seconde) pour personne, en remplaçant le lien posé par
    `autorun` (`tc100_rtsp.c:5293`, `autorun-linux66.sh:365`) : supprimer les deux ;
  - (c) l'audio en TCP vide la file à chaque paquet de 20 ms (`:2750`) : vider une fois à la fin d'`aud_pump` ;
  - (d) les jeux de paramètres sont envoyés deux fois par IDR (trois via WHEP) alors que l'encodeur libre les met déjà
    (`:3021`, `freeenc.h:462`) ;
  - (e) environ 30 `clock_gettime` par image, un `gettimeofday` inutile par attente d'encodeur (`libakuio.c:572`), et
    deux répertoires relus toutes les 400 ms même sans auditeur ;
  - (f) une trame entrelacée de plus de 4095 octets ferme le client avec le motif trompeur « peer closed » (`:3351`).
- [x] **AU-27. (fait le 04/12 sur `main`, `[boot-1204]`, à tester : `BOOT-1204`) En mode flash, la recherche `isp-from-stock` parcourt la flash pour rien** (`rtsp-launch.sh:33-34`) :
  5,7 Mio copiés en RAM et environ 1 460 blocs sondés, alors que le `/usr` d'origine est écrasé. Correction : la
  sauter si `/tmp/flashmode` existe. Effort S. Plausible (état anormal seulement).
- [x] **AU-28. (fait le 04/12 sur `main`, `[ci-1204]` : cache du noyau, horodatage des entrées du noyau, CVE sur tags / lundi / à la main, artefact réduit, CI sans docs ; filtres par job non faits ; à surveiller au premier passage GitHub) CI : environ 90 % des compilations du noyau (12 à 19 min) sont inutiles.**
  - Seuls 11 des 130 commits qui déclenchent le job depuis le 19/11 touchaient le noyau.
  - `KBUILD_BUILD_TIMESTAMP` change à chaque commit : le prendre dans `git log -1 --format=%ct -- patches/kernel-6.6
    .github/ci-pins.sh`.
  - Mettre en cache `oipc.img` / `System.map` / `vmlinux.gz` sur le hash de `series/**`, `defconfig_cma` et
    `ci-pins.sh`.
  - Lancer l'étape CVE (jusqu'à 25 min) seulement sur les tags et une fois par semaine.
  - Ne plus téléverser `release/` et `stack/tree` deux fois.
  - `ci.yml` n'a aucun filtre de chemins : les 92 commits de documentation seule ont lancé fuzz, whep-interop et
    host-tests. Ajouter des filtres `paths` par job.

  Effort M. Vérifié (durées non mesurées).

### 3. Simplification et dette

- [x] **AU-40. (fait le 05/12 sur `DEV` : fuite fd `/dev/uio0` corrigée dans `fe_setup`, `NETACL_IN_TC100FIX` retiré de `netacl.c`, `test_uclibc_standin_qemu.py` retiré de la CI et du dépôt, `try-rtsp.sh` déjà corrigé le 04/12) Le code et les compilations vendor / uClibc sont morts.**
  - Le chemin vendor de `tc100_rtsp` (`RTSP_FREE_ENC=0` finit en `exit(2)` dans le binaire musl livré).
  - `RTSP_SUB_CHN` / `RTSP_SUB_GROUP` sont lus mais jamais utilisés, tout comme `-A` / `-L`.
  - Une fd `/dev/uio0` fuit dans `fe_setup`.
  - Les cibles uClibc par défaut de `src/tc100rtsp`, `src/libakuio` et `src/netacl` sont compilées par la CI et par
    `local-ci`, mais rien ne les livre ; il en va de même pour la libc de remplacement,
    `test_uclibc_standin_qemu.py`, la branche `ld-uClibc` de `netacl_exec` et `NETACL_IN_TC100FIX` (`libtc100fix`
    a été retiré avec la 2.x).
  - Conséquence directe : `v3/dev/try-rtsp.sh` documente la compilation uClibc, et lance le binaire de test sans
    l'environnement du lanceur. Ses mesures (`performance.md`, W1-PRIVFILL) ne portent donc pas sur le serveur
    livré. Correction : envoyer `tc100_rtsp-musl` et reprendre `/proc/$OLD/environ`.

  Effort M, accord du propriétaire pour retirer les cibles.
- [ ] **AU-41. (plus tard : décision du propriétaire du 09/12 ; `RTSP_OSD_NIBBLE` et `RTSP_FE_FPS` faits le 07/12, le reste ouvert) Interrupteurs de `tc100_rtsp` à retirer une fois validés, un par un, chacun avec son entrée
  test-queue :** `RTSP_DIRECT=0` (et tout le mode copie), `RTSP_CACHED`, `RTSP_HWSUB=0`, `RTSP_ISPTUNE` /
  `ISPMASK` / `ISPOSD` / `ISPAWB=0`, `RTSP_OSD_NIBBLE` et `RTSP_FE_FPS=0` (R1 passé le 15/11 ; ces deux derniers retirés le 07/12, `[au41]`). Garder seulement les
  replis automatiques pour un ioctl qu'un autre capteur pourrait refuser (A3). Effort M, risque moyen.
- [x] **AU-42. (en-têtes `From:` des 23 patches alignés sur `morgeek` le 05/12 sur `DEV` ; `0013` et les gardes mémoire retirés le 07/12 ; regroupement optionnel plus tard) Hygiène de la série de patches noyau.**
  - Une fois leurs tests passés, intégrer au code les interrupteurs de retour : `unlink_wait_irq`, `irq_unlazy`,
    `pause_wait`, `reset_on_timeout`, `sensor_reset`.
  - ~~Retirer `0013` (`fifo32`, sans gain mesuré en rc7, déjà décidé « ne pas mettre par défaut »).~~ Retiré le 07/12
    sur `DEV` (`[kernel-0013]`) : le numéro reste libre (pas de renumérotation), `0021`/`0022`/`0024` n'ont changé que
    de numéros de ligne ; source de l'hôte USB identique à celle d'avant `0013`. Test-queue `USB-0013-DROP`.
  - ~~La garde du venc (`0008`) est inatteignable depuis le passage au CMA de `0015` : la retirer est sans risque.~~
    Retirée le 07/12 sur `DEV` (`[kernel-guards]`, décision du propriétaire du 25/11), avec la garde `ak39_vi.guard`
    de `0006` (désactivée par défaut) ; à tester seule, noyau SD d'abord : test-queue `GUARDS-OFF`.
  - ~~Le bloc `AK39_I2C_INTERRUPT_MODE` de `0005` ne compile même pas.~~ Retiré le 07/12 sur `DEV` (`[kernel-clean]`), mode poll seul ; code objet des chemins atteignables inchangé.
  - ~~Le chemin d'erreur de la sonde I2C appelle `free_irq` sur une IRQ jamais demandée.~~ Retiré le 07/12 (`[kernel-clean]`), dans la sonde et dans `ak39_i2c_remove` ; le champ inutilisé `regs` de `struct ak39_venc` (`0008`) aussi.
  - Candidats à fusionner : `0016`/`0017` dans `0006`, `0015`/`0017`/`0025` dans `0008`, `0021`/`0022`/`0024`
    dans `0003`.
  - **Auteurs des patches** : `0001`-`0017` portent `From: Claude <noreply@anthropic.com>`, `0018`-`0024` portent
    `From: test <test@localhost>`. Ces en-têtes deviennent les auteurs des commits du `git am` de la CI. À aligner sur
    la règle d'identité (`morgeek`) si le propriétaire le souhaite.

  Effort S-M, aucun risque à l'exécution pour le ménage.
- [x] **AU-43. (`priv_drop` factorisé dans `src/common/priv_drop.h` le 05/12 sur `DEV` pour `onvifd`, `logfwd`, `whep` et `httpsd` ; Base64/MD5/netacl optionnels) Des helpers sont recopiés dans plusieurs programmes** : `priv_drop` (5 copies, dont
  `test_privdrop.py` vérifie qu'elles sont identiques), le filtre réseau (httpfront, onvifd, httpsd, netacl), Base64
  (5 à 6 copies), MD5 et SHA-1. Un en-tête commun sans libc (`src/common/`, `static inline`). Gain flash faible ; le
  vrai gain est d'avoir un seul endroit à corriger. Effort S-M.
- [x] **AU-44. (fait le 04/12 sur `main`, `[boot-1204]`, relu ; sur `DEV`, `rtsp-launch.sh` garde `vendor-mount` (F6) ; à tester : `BOOT-1204`) Le choix de `isp.conf` et le montage vendor sont faits deux fois, dans un ordre différent**
  (`autorun-linux66.sh:264-284` et `rtsp-launch.sh:13-44`, avec deux lectures différentes de `SD_FLASH_VENDOR`).
  Correction : supprimer le bloc d'`autorun`, puisque le lanceur fait tout. Effort S.
- [x] **AU-45. (fait le 05/12 sur `DEV`, `[dev-3.4.0]` : `git rm` des 3 binaires, ajoutés à `.gitignore`, contrôle ajouté dans `v3/build-stack.sh`) Des binaires périmés et non durcis sont suivis par git : `bin/isp_flip`, `bin/tc100-logfwd`,
  `lib/libnetacl-musl.so`.** Leurs tailles sont celles de la colonne « avant » du durcissement (`flash-budget.md`).
  `build-stack.sh:48-53` les copie : la CI les reconstruit d'abord, mais une compilation locale ou SD livre les vieux.
  Correction (accord du propriétaire) : ne plus les suivre et les ignorer comme `rwconf` / `tc100-pcm` /
  `tc100-sigcheck`, puis faire échouer `build-stack.sh` s'ils n'ont pas été compilés. Effort S.
- [x] **AU-46. (complet le 06/12 sur `DEV` : `tests/ci-steps.sh` commun ajouté pour `freestanding`, `musl` et `kernel-size` 0x1ce000) `local-ci.sh` et les workflows ont divergé.**
  - `test_harden` (classe `Built`) ne tourne qu'en local : sur GitHub, il se saute sans bruit, faute de qemu et de
    musl au moment du `discover`.
  - `local-ci kernel` n'a pas le contrôle de taille 0x1ce000 (88 Ko de marge).
  - Les paquets apt diffèrent : les tests ffmpeg et de portabilité awk peuvent se sauter sur GitHub.
  - Les lignes de compilation des programmes autonomes existent en trois exemplaires, avec des options différentes.

  Correction : un `tests/ci-steps.sh <étape>` commun aux deux. Effort M.
- [x] **AU-47. (complet le 06/12 sur `DEV` : élagage de tampon MSE + rattrapage live ajoutés dans `www/multiview.html` et `www/settings.html` ; Multi-View en anglais, champs étiquetés, flux sur un clic, `fr.js` épuré déjà faits le 04/12) Interface web.**
  - `multiview.html` est écrit en français dans la source (les anglophones voient du français), et 8 de ses champs
    n'ont pas d'étiquette ; même défaut dans `backup.html` (3 champs) et `diagnostics.html` (`lat_host`).
  - `fr.js` a environ 182 entrées mortes (~19 Ko) : ajouter `--unused` à `i18n-strings.py`, avec un test.
  - Le lecteur MSE est recopié sans élagage du tampon dans `settings.html` et `multiview.html` : réutiliser celui de
    `30-live-view.js`.
  - `multiview.html` lance un flux pour chaque caméra dès l'ouverture : en faire un choix de l'utilisateur.

  Effort S-M.
- [x] **AU-48. (hygiène UTF-8 faite le 06/12 sur `DEV` : `encoding="utf-8"` ajouté à `.read_text()` dans 76 fichiers de tests) Les tests sous Windows** (le propriétaire les lance parfois depuis ce PC) : 248 erreurs viennent de
  busybox / gcc absents sans saut prévu, 9 de `read_text()` sans `encoding='utf-8'` (834 appels), et 14 fichiers
  `C:Users…` sont créés dans le dossier courant. Correction : sauter proprement sous `os.name == 'nt'` avec le
  message « utiliser `sh tests/docker/local-ci.sh tests` », et ajouter `encoding='utf-8'`. Par ailleurs, regrouper
  par fonction les tests nommés d'après un audit ou une date (`test_audit_20261104`, `test_rc27_findings`,
  `test_feat30`…) au prochain passage. Effort M.
- [x] **AU-49. (complet le 05/12 sur `DEV`, `[dev-3.4.0]` : certificat `CA:FALSE`, `digitalSignature`, `EKU serverAuth`, validité 820 jours, à tester : `AU49-HTTPS-CERT`) Restes :**
  - `v3/initrd-rescue:135` dit encore 2,7 Mio pour `stack` ;
  - `scripts/wifi-stall-watch.sh` (outil de banc appelé par personne) est livré dans la flash ;
  - `: > /tmp/linux66` est écrit deux fois dans `autorun` ;
  - le certificat généré par httpsd est `CA:TRUE`, sans EKU `serverAuth`, et valable jusqu'en 2050 : Firefox et
    Apple peuvent le refuser. La durée de validité est le choix du propriétaire.

### 4. Documentation et dépôt à remettre d'équerre (S, sans risque)

- [x] (fait le 03/12, `[docs-1203]`) `test-queue.md` : AUDIT-1116-USB (patch `0024`) et AUDIT-1116-VENCIRQ (`0025`) disent « jamais exécuté, ne pas
  flasher avant ». Or les deux patches sont dans toutes les versions publiées depuis v3.0.2-rc1 (3.2.1, 3.2.2,
  3.2.3-rc1/rc2), actifs par défaut, et les deux caméras les font tourner depuis la flash. Corriger les deux entrées
  (ce que les bancs du 28/11 et du 30/11 couvrent déjà, ce qui reste). Noter aussi que la règle « carte SD d'abord »
  a été contournée sans être notée.
- [ ] (en cours le 09/12 : ENC-02, AWB-NIGHT, DN-FLAP, HW-TS100-SENSOR faits le 07/12 ; le 09/12 `ISP-PAUSE`, `I2C-RESET`, `AMPDU-DEFAULT`, `DEV-3.4.0` archivés ; renvois morts à revoir) `test-queue.md` fait 197 Ko : archiver les relevés datés et les parties passées (ENC-02 : 257 lignes ;
  AWB-NIGHT ; la moitié TS100 de HW-TS100-SENSOR). Corriger les renvois morts (« R16 below », « R12-07 ») et
  UP32-SBOM, qui renvoie encore à la branche retirée `upgrade-3.2`.
- [x] (fait le 03/12) `docs/linux-port/README.md:35` dit « Current release: `3.0.1` » (contre `v3.2.2` à la ligne 16), et la ligne 94
  dit que la CI tourne « on every push ».
- [x] (fait le 03/12 : note d'état en tête) `audit-2026-11-27-security.md`, que `SECURITY.md` présente comme l'évaluation en cours, est dépassé : SEC-1
  (noyau 6.6.163), SEC-2/3 (Mbed TLS 3.6.7, Buildroot 2025.02.20), SEC-4 (signature Ed25519), SEC-5 (7 harnais de
  fuzz) et SEC-7 (onvifd, mdnsd, whep, logfwd et httpsd sans root ; restent root : httpfront, mqttd, tc100_rtsp et
  supervisord) sont faits.
- [x] (fait le 03/12) `audit-2026-11-24-optim.md` : B1-B5, R1-R3, W1 et W3 n'ont pas de statut dans le tableau, et les lignes W4 et W8
  y sont en double.
- [x] (fait le 04/12, le commentaire de `fr.js` aussi, le 04/12 avec `[web-1204]`) `flash-budget.md` : l'en-tête dit « checked 2026-11-16 » malgré la table F6, et la ligne 54 renvoie aux lignes
  20/174 de `build-stack.sh` (aujourd'hui 24/222). `build-base-rootfs.yml:4` cite encore `jq`. Le `_comment` de
  `fr.js` parle d'une copie `.gz` qui n'est plus livrée.
- [ ] **Git (décision du propriétaire) :**
  - deux commits de `main` du 30/11 (`f868cf77`, `caae860b`, modifications faites sur le site GitHub) portent
    l'adresse personnelle au lieu de l'adresse noreply. Les corriger demande de réécrire l'historique puis de forcer
    le push. Pour l'éviter à l'avenir : cocher « Keep my email addresses private » dans les réglages GitHub ;
  - le commit de fusion `e7edfa7c` n'a pas de `Co-Authored-By` ;
  - les commits de ce jour n'ont pas de `Claude-Session:` (URL inconnue de la session locale).

**Ordre proposé :**
1. Les mesures sans risque et la doc : AU-01 (lecture de registre), section 4.
2. httpsd en une seule modification sur `main` (AU-02, -03, -04, -15), puis les scripts (AU-05, -06, -11, -14, -22),
   qui peuvent former une 3.2.3.
3. Le noyau sur `DEV`, un patch à la fois, carte SD d'abord : AU-08, AU-07, AU-01 (correction), AU-20.
4. Le démarrage et la CI (AU-21, AU-28).
5. La dette (section 3), au fil des passages.

## Travail sans caméra, tests en cours (30/11, demande du propriétaire)

**(Consigne terminée le 01/12 à 08:30.) Tests sur caméra en cours jusqu'au 01/12 vers 08:30 (Paris) : ne pas toucher
aux caméras d'ici là.** Pas de
redémarrage, pas de mise à jour, pas de changement de réglages. Un relevé en RAM (`/tmp/awbwatch.sh`) tourne sur les deux
caméras pour AWB-NIGHT et serait perdu au redémarrage. IPCAM1 a `WIFI_RESCUE=1` pour WIFI-RESCUE-GW jusqu'au relevé de
12:20 (remis ensuite à `0`, son réglage habituel). Les deux caméras restent en 3.2.1 ; la mise à jour en 3.2.2 se fera
après ces tests, puis T1-QP-SKIP (`RTSP_QP_SKIP=1` sur IPCAM2), qui demande le `tc100_rtsp` de 3.2.2. Les entrées
WIFI-RESCUE-GW, AWB-NIGHT et T1-QP-SKIP de `test-queue.md` seront complétées par le testeur : `git pull --rebase` avant
de pousser.

Tout peut aller sur `main` dès maintenant (les caméras ne prennent rien de `main` sans mise à jour). Si des corrections
sont prêtes avant la mise à jour des caméras, elles peuvent former une 3.2.3.

- [x] **W1-PRIVFILL, le mode privé divise la cadence par deux — validé PASS sur `.11` le 05/12 (`cap 125/125`, `pp_ms 1`, masque ISP plein cadre).** Banc du 30/11
  ([recette-2026-11-30.md](recette-2026-11-30.md)) : avec `/tmp/tc100_privacy`, IPCAM1 passe de 118 à 58 images par
  fenêtre de 5 s (`pp_ms` 2 → 2409), IPCAM2 de 115 à 56 (`pp_ms` 1 → 2156). Environ 40 ms de remplissage par image
  1080p dans la mémoire de capture non cachée, plus que l'intervalle de 40 ms à 25 i/s. Pistes : donner à l'encodeur
  une image noire préparée une fois dans un tampon caché tant que le mode privé est actif, ou un masque ISP plein
  cadre (`AK_ISP_SET_MAIN_CHAN_MASK_AREA`, déjà utilisé pour les masques). Garder un interrupteur, un test hôte, et une
  entrée `test-queue.md` (critère : `cap` avec mode privé à moins de 10 % de `cap` sans, image noire sur les deux flux
  et la capture).
- [x] **Banc : `stream-cycles` sans détail — fait sur `DEV` le 01/12 (`stream-cycles.stats`, une ligne par cycle ; un cycle raté écrit la fin du journal vidéo et de `dmesg` dans `recette.log`).** Échec isolé 19/20 sur IPCAM1 le 30/11, non reproduit (20/20 sur IPCAM2 et
  sur IPCAM1 30 min plus tard). `c_stream_cycles` dans `tests/camera/recette.sh` ne dit pas quel cycle a échoué :
  écrire dans `recette.log` une ligne par cycle (numéro, pid, secondes attendues avant la ligne `STAT`).
- [x] **dmesg `ak_isp_set_isp_capturing:4603 warning: request irq set isp pause fail` — validé PASS sur `.24` le 05/12 (patch `0027`, 20/20 cycles, 0 avertissement).** Cause : `stop_streaming` coupe l'interruption de l'ISP puis demande à cette même interruption de mettre l'ISP en pause et l'attend 100 ms (en réalité 1 à 2 s : `msleep(1)` dure 10 à 20 ms à HZ=100, voir AU-20) ; elle ne peut pas venir, le pilote coupe ensuite l'ISP lui-même. Sans conséquence sur l'image, mais 100 ms perdues à chaque arrêt. Le patch coupe l'ISP tout de suite (mêmes registres) ; `ak39_vi.pause_wait=1` remet l'ancienne attente. Constat d'origine : 23 fois sur IPCAM1 et 26 sur
  IPCAM2 depuis le démarrage, chaque fois à côté d'une ligne `stream stopped` (arrêt du serveur vidéo ou bascule
  jour/nuit). Aucun effet constaté. Voir côté pilote ISP s'il est sans conséquence, et le faire taire si c'est le cas.
- [ ] **Signature des mises à jour : décision du propriétaire** (point ci-dessous dans « Suivi post-3.2.2 »).
  L'implémenteur applique la décision dans `config/boot.conf.dist` et la documentation.
- [x] **TS100 (#18) : image obtenue en essai SD le 30/11 (`DimaOv1972`, 3.2.2, 14:20 UTC).** Deux gestes manuels :
  (a) le fichier de réglage d'origine `isp_f23_mipi2lane.conf`, sorti de `mtdblock4` + `mtdblock5` + `mtdblock6` et
  copié sur la carte en `config/isp_f23_mipi_2lane.conf` ; (b) après chaque démarrage, `gpio561` (GPIO 49) bas 1 s puis
  haut, et relance du serveur vidéo. Résultat : `sensor id 0xf23`, MIPI 2 voies, H.265 1080p + H.264 640x360,
  enregistrement, aucune erreur de capture. Wi-Fi `0bda:f179` correct, objectif fixe, pas de PTZ ni de LED à piloter.
  Détails : [hardware-variants.md](../hardware-variants.md) « TS100 of issue #18 ».
- [x] **Reset du capteur sur le GPIO 49 (#18) — fait en 3.2.3-rc1 (patch `0026`).** Les noyaux 3.4 d'origine de la
  TC100 et de la TS100 déclarent le reset du capteur sur le GPIO 49 (actif bas, pas de broche de mise en veille) ;
  notre pilote 6.6 ne le pilotait pas (sur nos TC100 la broche lit 1 toute seule, sur la TS100 elle lit 0). Le noyau
  fait maintenant l'impulsion (bas 10 ms, haut, 20 ms) avant chaque détection, sur toutes les cartes ;
  `ak39_vi.sensor_reset=0` la coupe. Confirmé à la main sur la TS100 ; la version automatique reste à tester
  (`HW-TS100-SENSOR`).
- [ ] **`isp.conf` absent = pas d'image (#18) — (1) et (3) faits (3.2.3-rc1, corrigé en rc2) ; reste (2).** La liste
  d'initialisation du capteur vient de `isp.conf` : sans lui, capteur détecté mais aucune image (`ak39-vi` 0
  interruption, `Div ERROR 000!`). (1) Message de `rtsp-launch.sh` corrigé (« no picture »). (3) En essai SD sans
  fichier, `isp-from-stock.sh` le prend dans la flash d'origine ; la rc1 ne lisait que `initrd` + `stack` et
  obtenait une image tronquée (le `/usr` d'origine finit dans `vendor`, constaté par `DimaOv1972`), la rc2 lit les
  trois partitions. (2) Comprendre pourquoi `stock-hook.sh` (étape 3) n'a pas copié
  `/usr/local/isp_f23_mipi2lane.conf` sur la carte de la TS100 (question posée sur #18 : `STATUS.txt`, ligne « sensor
  tuning copied from », sans réponse le 30/11).
  **01/12 (`DEV`) : deux causes possibles trouvées dans le code, corrigées toutes les deux ; à confirmer par le
  `STATUS.txt` de #18.** L'étape 3 sautait la copie dès qu'un fichier du même nom existait sur la carte, même vide
  (`-f`, alors que le lancement vidéo exige un fichier non vide), et prenait la première correspondance de
  `find /etc /usr` sans la regarder (un fichier vide ou un autre réglage dans `/etc` passait avant
  `/usr/local/isp_f23_mipi2lane.conf`). Maintenant : un fichier vide ne compte pas, le fichier connu de la carte
  (`ISP_MD5` du profil) gagne, sinon le premier non vide ; chaque candidat est noté dans `STATUS.txt` (taille, md5) et
  la copie est vérifiée. `tests/test_stock_hook_isp.py`. Le hook ne gagne aucune écriture : seulement le choix du
  fichier copié sur la carte.
- [ ] **TS100 (#18) : tester la 3.2.3-rc2 (`HW-TS100-SENSOR`), puis le profil `ts100`. 30/11 18:26 UTC : image
  confirmée par `DimaOv1972` avec la rc2 sans geste manuel (« Thank you, it works ») ; restent les deux TC100 en rc2 et
  le profil.** Sur la TS100 : image dès le
  premier démarrage sans geste manuel, carte sans `config/isp_f23_mipi_2lane.conf` au départ. Sur les deux TC100
  (après le 01/12 08:30) : rien ne change. Ensuite seulement : profil `ts100` (ou la TS100 acceptée sous
  `tc100-f23-rtl8188fu`), empreintes dans `known-stock.txt`, installation en flash. Le plan de repli du 30/11 (broches
  réglables, script de recherche) n'est plus nécessaire : le GPIO 49 suffit.
- [ ] **TS100 (#18) : vérifier les autres GPIO sans toucher aux TC100 (`HW-TS100-GPIO`, demande du propriétaire du
  30/11).** `v3/install/gpio-check.sh` (lancé à la main, rien au démarrage) lit les registres GPIO en lecture seule,
  trouve la broche du bouton reset, puis essaie une à une les sorties de la carte TC100 (LED bleue 15, rouge 47, LED IR
  19, IR-cut 80/81, ampli HP 14) par les commandes que le firmware utilise déjà, et remet tout comme avant. Ordre :
  (1) passage de contrôle sur une TC100 après le 01/12 08:30 ; (2) `DimaOv1972` le lance sur sa TS100 et poste le
  rapport et ce qu'il a vu ; (3) **si tout se comporte comme sur la TC100 et que le propriétaire valide**, annoncer le
  support de la TS100 (README, tableau « Known variants », empreintes `known-stock.txt` pour l'installation en flash) ;
  sinon un profil `ts100` limité aux fonctions qui diffèrent, choisi seulement sur une TS100, jamais une modification
  du profil `tc100-f23-rtl8188fu`. Ne jamais piloter une broche hors de la carte TC100 sans la table d'origine de la
  TS100 (si besoin, lui demander la seule partition noyau d'origine, sans données personnelles).
- [x] **Réponse à #18 du 30/11 (postée le 30/11 à 12:29, heure de Paris) :**
  [commentaire](https://github.com/morgeek/TECKIN-TC100-Anyka-AK3918/issues/18#issuecomment-7277097874). Démarrage
  salué, piste GPIO 49 et commandes de test, LED/PTZ notés. Elle ne rappelle pas la pièce jointe publique : voir le point
  « Modération / confidentialité » ci-dessous.
- [ ] **Réponse de clôture de #18 : prête le 02/12, à poster par le propriétaire, puis fermer l'issue (*completed*).**
  Texte et points à vérifier : [issue-18-reply-2026-12-02.md](issue-18-reply-2026-12-02.md). Elle clôt l'issue
  (image obtenue en essai SD), renvoie la suite à de nouvelles issues (GPIO avec `gpio-check.sh` depuis `main`,
  installation en flash après `STATUS.txt`, sortie de `strings /dev/mtd3ro` et liste de `backup/`) et rappelle la
  pièce jointe publique. Après l'envoi : noter la date ici et dans le fichier de la réponse, fermer #18.

## Alléger la flash et ouvrir à d'autres modèles (30/11 soir, demande du propriétaire)

**Règle du propriétaire (01/12) : optimiser au maximum chaque aspect du projet, SANS RIEN CASSER** : aucune fonction
perdue, et toute caméra déjà installée doit pouvoir se mettre à jour par le web comme aujourd'hui, réglages gardés.
Chaque point ci-dessous a donc : un interrupteur ou un chemin de retour, des tests hôte, une entrée `test-queue.md`, et
un essai sur caméra avant release. Un remplacement (F2 à F4) n'est fait que si l'ancien et le nouveau donnent le même
résultat sur les deux caméras ; sinon on garde l'ancien.

**Constat mesuré sur le paquet 3.2.3-rc2** (détail et méthode : [flash-budget.md](flash-budget.md), « Measured on
3.2.3-rc2 ») : la place qui manque est dans **`stack`** seulement.

| Partition | Taille | Occupé (rc2) | Libre |
|---|---|---|---|
| `kernel` | 2 097 152 | 1 804 268 | 292 884 (88 Ko sous l'alerte 0x1ce000) |
| `initrd` | 2 097 152 | 980 936 de flux xz (fichier complété à 2 012 654 octets) | ~1,1 Mo, **non récupérable** (voir plus bas) |
| `stack` | 2 830 336 | 2 379 776 | 450 560 (520 192 après F1) |
| `vendor` | 1 048 576 | moins de 100 Ko (squashfs de `isp.conf`) | ~950 Ko |

Pourquoi ne pas utiliser la place libre de `initrd` : U-Boot lit une longueur fixe (`INITRD_SIZE`, écrite une fois dans
son environnement, que le système ne réécrit pas), et tout ce qui est dans l'initramfs vit en RAM (64 Mo, pool de
l'encodeur compris). Ne rien déplacer de `stack` vers l'initramfs.

Par ordre de priorité (le gain est la taille xz dans l'image `stack`) :

- [x] **F1. `liblzma.so.5` hors de l'image flash (-68 Ko, fait le 30/11).** Seul `mksquashfs` en avait besoin, et il
  est déjà exclu de l'image (il tourne depuis la carte à l'installation). `tests/test_flash_image.py` le vérifie.
- [x] **F2. Point d'accès de secours sans `hostapd` (-245 Ko) — validé PASS sur `.24` et retiré de `stack.sqfs` en `3.3.0`/`3.4.0-dev1`.** `wifi-rescue.sh` lance `wpa_supplicant` en point d'accès (`mode=2`) ; si le point d'accès n'est pas monté en 8 s, `hostapd` prend le relais ; `WIFI_RESCUE_HOSTAPD=1` force `hostapd`. `hostapd` reste dans l'image jusqu'à l'essai sur les deux caméras, puis la release suivante l'enlève. Texte d'origine : `wpa_supplicant` (déjà dans l'initramfs) sait faire
  point d'accès (`mode=2`) avec `BR2_PACKAGE_WPA_SUPPLICANT_AP_SUPPORT=y` (coût RAM à mesurer, quelques dizaines de Ko).
  Appelants à adapter : `scripts/wifi-rescue.sh`, `wifi-try.sh`, `net-guard.sh`, `v3/linux66-sd/wifi-apply`,
  `v3/autorun-linux66.sh`. Test : WIFI-RESCUE sur les deux caméras (le point d'accès doit fonctionner sur `rtl8xxxu`
  comme avec `hostapd`).
- [x] **F3 (validé PASS sur `.24` et `curl`/`libcurl`/`libz`/`libatomic` retirés de `stack.sqfs` en `3.4.0-dev1`, `stack.sqfs` = `1 536 000` B). Remplacer `curl` + `libcurl` + `libz` + `libatomic` (-310 Ko environ).** mbedTLS est déjà présent
  (`tc100-httpsd`, `tc100-whep`). Un petit client `tc100-fetch` (GET/POST HTTP et HTTPS, fichier envoyé, délai,
  vérification du certificat avec le bundle) couvre `notify.sh`, `telegram-bot-daemon.sh`, `update-check.sh`,
  `time-fallback.sh`, `config_exchange.cgi`, `stream.sh`. Vérifier d'abord ce que `mqtt-bridge.sh` fait encore avec
  `curl` (MQTT) alors que `tc100-mqttd` existe en C : si `curl` y sert encore, faire passer ces appels par
  `tc100-mqttd`. Garder le wrapper `/mnt/bin/curl` tant qu'un script l'appelle, ou le supprimer avec le dernier appel.
  - **Fait :** `src/fetch/tc100_fetch.c` (mbedTLS, sans allocation dynamique, IPv4) livré **à côté de `curl`** : le wrapper
    `/mnt/bin/curl` (`v3/curl-wrapper.sh`) lance `tc100-fetch`, ou le vrai `curl` si `boot.conf` a `FETCH_CURL=1`
    (drapeau `/tmp/fetch_curl` écrit par `autorun`). Options mises en œuvre : exactement celles des appelants
    (`-s -S -f -m --connect-timeout -o -w %{http_code} -D -I -X -H -d --data-binary @fichier -T -u -k -L --cacert`) ; tout
    le reste (`rtsp://` de `action.cgi`, `mqtt://` du mode hérité de `mqtt-bridge.sh`, `-F`, `-d @fichier`, IPv6...) passe
    au vrai `curl`, avec une ligne dans `/tmp/logs/tc100-fetch.log`. `mqtt-bridge.sh` n'appelle plus `curl` que pour cet
    abonnement hérité (`MQTT_PERSISTENT_SUBSCRIBE=0`, sans `tc100-mqttd`) : rien à porter. `whep.cgi` et
    `time-fallback.sh` appelaient `curl` sans passer par le wrapper : ils y passent maintenant.
  - **Reste (version suivante, après `FETCH-01` sur les deux caméras) :** retirer `usr/bin/curl`, `libcurl`, `libz` et
    `libatomic` de `build-stack.sh` (et `BR2_PACKAGE_LIBCURL*`) ; le `DESCRIBE` `rtsp://` de `action.cgi` peut passer par
    `nc`, comme `state.cgi`. Gain : `curl` 63 364 + `libcurl` 212 884 + `libz` 33 556 octets (xz seul, `flash-budget.md`)
    + `libatomic`, soit environ 310 Ko, moins `tc100-fetch` (à mesurer sur l'image de CI : pas de build ARM de Buildroot
    en local). La version-ci **augmente** `stack` de la taille de `tc100-fetch` : vérifier `flash_budget.py` sur
    l'artefact de CI (`STACK_MAX` de la version de migration F6).
- [x] **F4. (validé PASS sur `.11` et `ext/bin/alsa`/`libasound`/`share/alsa` retirés de `stack.sqfs` en `3.3.0`/`3.4.0-dev1`) Remplacer `libasound` + `aplay` / `arecord` / `amixer` et `ext/share/alsa` (-230 Ko environ).**
  `tc100_rtsp` capture déjà le son sans `libasound`. Un outil `tc100-pcm` (lecture, enregistrement, volume, par les
  ioctl ALSA bruts) remplace les trois. Appelants : `audio_stream.cgi`, `upload_audio.cgi`, `v3/S39tc100-linux66`,
  `v3/dev/aec-measure.sh`, la page *Settings*. Tests : haut-parleur, son téléversé, push-to-talk, niveau micro.
  **Fait en code le 01/12 (`DEV`, `[flash-f4]`), pas encore retiré :** `src/pcm/pcm.c` (`tc100-pcm`, ~20 Ko)
  fait le sous-ensemble utilisé (`aplay`/`arecord` : `-q -D -t raw|wav -f -r -c -d`, fichier ou stdin ; `amixer` :
  `cset`, `cget`, `controls`, `contents`). `ext/bin/aplay|arecord|amixer` sont des copies de `tc100-pcm` (appelants
  inchangés) ; les vrais outils sont dans `ext/bin/alsa/` et tournent avec `PCM_ALSA_UTILS=1` (`boot.conf`, drapeau
  `/tmp/pcm-alsa-utils` posé par `autorun-linux66.sh`) ou pour toute option non gérée (une ligne dans
  `/tmp/tc100-pcm.log`). Entrée `test-queue.md` `FLASH-F4`. **Reste, à la version suivante, après le passage sur les deux
  caméras :** retirer `ext/bin/alsa`, `libasound.so.2`, `ext/share/alsa` et alsa-lib / alsa-utils de la base (~230 Ko
  dans le squashfs `stack`, à relire avec `flash_budget.py`).
- [x] **F5. (décidé le 09/12 : garder le bundle complet, rien à faire) Bundle de certificats (-100 Ko au plus) : décision du propriétaire.** Le bundle Mozilla complet sert les
  webhooks et serveurs choisis par l'utilisateur. Option : un bundle réduit (Telegram, GitHub, ntfy, Let's Encrypt,
  grandes AC) plus un bundle personnel dans `/mnt/config`. Ne rien faire sans accord.
- [x] **F6. (validé PASS sur `.11` legacy loop et `.24` natif `/dev/mtdblock6`, fusionné dans `main` en `3.3.0`) Nouveau découpage : `stack` 3,75 Mo, `vendor` 128 Kio (+896 Kio pour `stack`, +32 %).** Conçu le
  01/12 avec le propriétaire. Écriture de partitions : **accord explicite du propriétaire avant tout essai sur caméra.**
  - **Ce qui ne bouge pas, et pourquoi.** U-Boot lit, d'après son environnement écrit une seule fois à la première
    installation (`stock-hook.sh`) : le noyau, `0x200000` octets à `0x39000` (`flashload`), et l'initrd, `0x1ec000`
    octets à `0x23b000` (`flashcheck`). Changer `kernel` ou `initrd` imposerait de réécrire cet environnement sur chaque
    caméra : exclu (une erreur = caméra qui ne démarre plus qu'avec la console série). Les 80 Kio de `0x427000` à
    `0x43b000`, que U-Boot ne lit pas, restent aussi dans `initrd` : le gain ne vaut pas une migration de plus.
  - **Nouveau découpage** (patch `0010`, `scripts/flash_budget.py`, `VENDOR_MAX` de `install66.sh`,
    `STACK_MAX` de `build-stack.sh`, `tests/test_flash_budget.py`, `internals.md`, `install-3.0.md`) :

    | Partition | Avant | Après |
    |---|---|---|
    | `stack` | `0x43b000`, `0x2b3000` (2 830 336) | `0x43b000`, `0x393000` (3 747 840) |
    | `vendor` | `0x6ee000`, `0x100000` | `0x7ce000`, `0x020000` (128 Kio) |
    | `cfga`, `cfgb`, `boot`, `kernel`, `mac`, `env`, `initrd` | inchangées | inchangées |

    128 Kio : le `vendor.sqfs` mesuré tient en moins de 100 Ko, et le pire cas de la CI (`tests/ci-vendor-budget.sh`,
    `isp.conf` de 64 Kio incompressible) doit tenir aussi ; ajuster ce pire cas à 128 Kio pour couvrir un capteur à
    fichier de réglage plus gros.
  - **Pourquoi rien ne casse.** L'ordre et le nombre de partitions restent les mêmes (`mtd5` = `stack`, `mtd6` =
    `vendor`), et les scripts les trouvent par leur nom (`part_size`, `find_mtd`). `stack` + `vendor` couvrent toujours
    `0x43b000`-`0x7ee000` d'un seul tenant : `isp-from-stock.sh` (mode essai, `/usr` d'origine à cheval sur `initrd`,
    `stack` et `vendor`) lit les mêmes octets. Les réglages (`cfga`, `cfgb`) ne bougent pas.
  - **Relecture du 01/12 (branche `DEV`) : ce qui est vérifié, et une correction du plan ci-dessous.**
    - Vérifié : la table des partitions vient du seul DTB ajouté au noyau (`CONFIG_MTD_CMDLINE_PARTS` désactivé,
      `CONFIG_MTD_OF_PARTS=y`, aucun `mtdparts=` dans les `bootargs` de `stock-hook.sh`) ; U-Boot ne lit que
      `kernel` et `initrd` (`flashload`, `flashcheck`) ; le DTB est en clair à la fin de `c66.img`
      (`CONFIG_ARM_APPENDED_DTB=y`, `cat zImage dtb`), donc la table d'un paquet se lit par `grep -a partition@7ce000` ;
      `flashw` passe par `flashcp`, qui n'efface que les blocs couverts par le fichier (un petit `stack` écrit dans
      la grande partition laisse intact l'ancien `vendor` à `0x6ee000`) ; `/vendor` est monté par son nom à trois
      endroits (`autorun-linux66.sh`, `rtsp-launch.sh`, `flashmode-prep.sh`).
    - **Correction :** la mise à jour web est exécutée par le `update66.sh` **de la caméra**
      (`update.cgi` : `U=/mnt/v3/install/update66.sh`), pas par celui du paquet. La mise à jour vers N est donc faite
      par l'ancien script (3.2.x), qui écrit seulement `stack`, `kernel`, `initrd` : l'étape (a) ci-dessous ne peut pas
      avoir lieu pendant cette mise à jour. Après le redémarrage sur le noyau N, la nouvelle partition `vendor`
      (`0x7ce000`) est vide, et l'ancien `vendor` se trouve à l'intérieur du nouveau `stack`, au décalage `0x2b3000`.
    - **Plan corrigé :** (1) N lit `/vendor` dans la nouvelle partition, sinon, en lecture seule, l'ancien
      emplacement (`stack` + `0x2b3000`, image squashfs dont la taille `bytes_used` tient dans 1 Mio) par un
      périphérique loop (déjà dans le noyau depuis 3.2.3) : l'image reste là sans aucune écriture au démarrage ;
      un seul assistant de montage pour les trois endroits. (2) Le `update66.sh` de N, avant d'écrire quoi que ce soit,
      déplace l'ancien `vendor` dans la nouvelle partition (copie en RAM, taille <= 128 Kio, `flashw` avec sauvegarde
      sur la carte, relecture, montage d'essai) s'il n'y est pas encore : cela se fait donc à la première mise à jour
      web lancée depuis N, que l'utilisateur déclenche, et jamais seul. (3) Il refuse un paquet dont `c66.img` porte
      l'ancienne table. (4) L'ordre d'écriture actuel (`stack`, `kernel`, `initrd`) peut rester : le système N
      fonctionne avec les deux tables. (5) N+1 seulement agrandit `STACK_MAX` ; une caméra restée avant N la refuse par
      le contrôle de taille existant de son `update66.sh` (message générique : le dire dans les notes de version).
      Le texte d'origine est gardé ci-dessous pour mémoire.
    - **Implémenté sur `DEV` le 01/12** (relu par l'agent `reviewer` : aucune brique, aucune écriture hors des
      partitions nommées). Corrections de la relecture : l'image la plus récente (`mkfs_time`) gagne entre les deux
      emplacements, à temps égal la copie doit être identique ; copie de l'image sur la carte avant le déplacement ;
      sauvegardes `vendor-*.bin` jamais supprimées ; lecture de l'en-tête par `od -d` (seule forme commune aux
      busybox avec et sans `CONFIG_DESKTOP`). Reste : l'essai sur une caméra (`FLASH-F6`, accord du propriétaire), puis
      la version suivante qui porte `STACK_MAX` à 3 747 840.
  - **Migration en deux versions** (c'est l'ancien noyau, avec l'ancienne table, qui exécute la mise à jour web) :
    1. **Version N, la migration.** Le noyau porte la nouvelle table ; `stack.sqfs` doit encore tenir dans l'ancienne
       taille (garde dans `build-stack.sh` pour cette version). `update66.sh` écrit **dans cet ordre** : (a) le nouveau
       `vendor.sqfs`, construit sur la caméra depuis `/vendor/isp.conf` en cours d'usage (copie en RAM, md5 vérifié),
       au décalage `0xE0000` de l'ancienne partition `vendor`, qui correspond à `0x7ce000` (zone vide : l'ancien
       squashfs n'occupe que le début) ; relecture et md5 ; (b) `stack` ; (c) `initrd` ; (d) le noyau en dernier.
       À chaque coupure de courant possible, la caméra démarre : avant (d), ancien noyau + ancien `vendor` intact ;
       après (d), nouveau noyau, `stack` (petit) monté dans la grande partition, `vendor` à sa nouvelle place.
       `mksquashfs` ne tourne pas sur la caméra (RAM) : le paquet de mise à jour N embarque donc un petit outil, ou
       l'image `vendor` est écrite en squashfs « fait main » de un fichier (à décider, avec test hôte). Sans carte SD
       pour sauvegarder les partitions, demander la même confirmation qu'aujourd'hui.
    2. **Versions N+1 et suivantes.** `STACK_MAX` passe à 3 747 840. Une caméra encore sur l'ancienne table refuse
       proprement (le test de taille de `update66.sh` existe déjà) avec un message qui dit d'installer N d'abord.
  - **Garde-fous à ajouter.**
    - **Pas de retour en arrière par le web vers une version d'avant N** : l'ancien noyau chercherait `vendor` à
      `0x6ee000`, que le grand `stack` a peut-être écrasé (perte de l'image). `update66.sh` est celui de la caméra
      (copié en RAM) : il refuse un paquet dont le noyau porte l'ancienne table (lire la table dans le DTB de `c66.img`,
      plus sûr que comparer des numéros de version). Message : « installez cette version depuis la carte SD ».
      Précédent : le refus de la première table de 2026-10 (`update66.sh`, ligne « first flash layout »).
    - **Installation depuis la carte** (`install66.sh`) : elle démarre le noyau de la carte et réécrit toutes les
      partitions, `vendor` compris, avec la table de ce noyau. Sûre dans les deux sens ; à vérifier par un test.
    - **Restauration** (`restore-stock.sh`) : elle réécrit chaque partition par son nom depuis `flash-stock.bin` ; la
      zone totale couverte est la même dans les deux tables. Test hôte avec les deux tables.
    - **Rapport d'essai, inventaire, `hwcheck`** : relire tout ce qui affiche ou compare les tailles de partitions.
  - **Tests.** Hôte : les deux tables, chaque ordre d'écriture interrompu à chaque étape (états intermédiaires
    démarrables), refus du retour en arrière, refus de N+1 sur l'ancienne table, installation SD ancienne et nouvelle,
    restauration. Caméra (accord du propriétaire, une seule caméra d'abord) : mise à jour N avec coupure de courant
    pendant (a), (b) et après (d) ; image et `/vendor/isp.conf` après chaque redémarrage ; mise à jour N+1 avec un
    `stack` de plus de 2,83 Mo ; essai SD sur une caméra d'origine (lecture du réglage capteur). Entrée `test-queue.md`
    `FLASH-F6` avec interrupteur de retour : réinstallation depuis la carte SD.
  - **Ordre conseillé :** faire F2 à F4 d'abord. Si `stack` a assez de place ensuite, F6 peut attendre ; il reste le
    levier le plus gros mais le seul qui touche au découpage.
- [x] **F7. Noyau (88 Ko sous l'alerte 0x1ce000) — relu le 01/12, rien à gagner d'utile, aucun changement.** La
  configuration est déjà au plus juste : noyau compressé en xz (`KERNEL_XZ`), compilé pour la taille
  (`CC_OPTIMIZE_FOR_SIZE`), sans table de symboles (`KALLSYMS` coupé), sans `SLUB_DEBUG`, aucun pilote réseau filaire,
  pas de modules. Coupes sûres mesurées ensemble (build local du 01/12, `zImage` avec le patch 0027) : décodeurs xz
  x86 / IA64 / PowerPC / SPARC (seul le filtre ARM sert, `build-stack.sh -Xbcj arm`), `BLK_DEV_RAM` (l'initrd est une
  archive cpio), `DEBUG_MEMORY_INIT`, `CFG80211_CRDA_SUPPORT` : 1 812 568 → 1 809 248 octets, **3,3 Ko**, trop peu
  pour un changement de noyau à tester. `I2C_MUX` revient seul (sélectionné par le média). À garder : `INPUT` (le
  bouton reset est `/dev/input/event0`, `button-watch.sh`), `CFG80211_WEXT` (`iwconfig` de `wifi-rescue.sh`),
  `PROC_PAGE_MONITOR` (mesures PSS). Pour un autre capteur ou un autre DTB (A2, A3), la marge reste ~88 Ko.

Ouverture à d'autres modèles (détail : [compatibility.md](../compatibility.md), « Other cameras: what is fixed for the
TC100 ») :

- [ ] **A1. Adresses de la flash dans le profil de carte — garde-fou fait sur `DEV` le 01/12, déplacement reporté.** `tests/test_flash_addresses.py` vérifie que les adresses des scripts (`restore-stock.sh`, `isp-from-stock.sh`, `imgcheck.sh`, les commandes U-Boot de `stock-hook.sh`, les constantes F6) concordent avec la table du patch `0010`. Le déplacement dans `v3/board/*.conf` attend une carte qui ait un autre découpage : il faudrait d'abord son DTB (A2), et `stock-hook.sh` ne doit pas grossir. Texte d'origine : Cinq adresses (`0x23b000`, `0x43b000`, `0x438000`...) sont
  écrites en dur dans `v3/install/*.sh` ; les lire du profil (`v3/board/*.conf`), avec un test qui compare le profil au
  patch `0010`.
- [ ] **A2. Une description de carte (DTB) par modèle.** Les broches (LED, IR, IR-cut, bouton, reset capteur) sont
  dans le patch `0009` (TC100). Les clés GPIO du profil de carte ne sont lues par aucun code : soit elles servent à
  vérifier le DTB choisi, soit on les retire. Un DTB pèse environ 10 Ko : le noyau peut en porter plusieurs (voir F7).
- [ ] **A3. Deuxième capteur.** Le pilote contient F22, F28, F35 et F37 (sources 4.4) sans test. À la première caméra
  équipée d'un de ces capteurs (rapport d'inventaire), valider : `ISP_STOCK_GLOB` du profil, réglage MIPI, et
  `RTSP_LINE_RATE` (débit de lignes, réglé pour le F23 par défaut dans `tc100_rtsp`).
- Hors de portée : une autre puce Wi-Fi sans pilote Linux (ATBM, SSV) ou une autre puce Anyka (EV200, AK37D).

## Suivi post-3.2.2 — issues #17 et #18

- [x] **Faux négatif `cmp.b` dans `v3/install/inventory.sh` (corrigé le 29/11, `test_uboot_cmd_base_name_is_reported_as_cmp_b`) :** la recherche littérale `cmp.b` rate les U-Boot qui n'exposent que la commande de base `cmp` (vu dans #18 comment #3 : `uboot_cmds=fatload mmc sf bootm`) ; reconnaître `cmp` en plus de `cmp.b` et ajouter un cas dans `tests/test_hwinventory.py`.
- [ ] **Validation terrain `HW-ANYKA8` (3.2.2, [hardware-variants.md](../hardware-variants.md) & [test-queue.md](test-queue.md)) :** retours `ESSAI.txt` (`tc100-trial-report.txt`) sur #17 et #18. TS100 (#18), 30/11 : l'essai SD 3.2.2 démarre (environnement `anyka8` reconnu, flash d'origine intacte), Wi-Fi `0bda:f179` correct sous 6.6, objectif fixe, pas de PTZ, pas de LED à piloter, image obtenue (point TS100 ci-dessus). Restent à confirmer sur la TS100 : IR-cut `81`/`80`, LED IR, bouton reset, haut-parleur, et le démarrage sans carte. #17 est fermée sur GitHub (vu le 02/12) sans essai SD 3.2.2 rapporté ; #18 sera fermée par la réponse prête du 02/12 (point ci-dessus), la suite TS100 dans de nouvelles issues.
- [x] **Tri de la file de tests (30/11) :** les entrées terminées sont dans `test-queue-archive.md` (section « From:
  triage of 2026-11-30 ») ; le résumé en tête de [test-queue.md](test-queue.md) range ce qui reste par ce qui le ferme
  (testeurs externes, un passage du banc `--disruptive --wifi` par caméra en 3.2.x, lectures dans le temps, un
  interrupteur et une nuit, le propriétaire). Nouvelle entrée `WIFI-RESCUE-GW` (reste ouvert de UP32-SD-ESSAI).
- [ ] **Politique de signature (décision du propriétaire) :** les deux caméras tournent avec `UPDATE_REQUIRE_SIG=1` et
  la clé `b0b2065e` (livrée dans `v3/install/update-keys/`) ; `config/boot.conf.dist` reste à `0`.
- [ ] **Modération / confidentialité issue #18 (demandé le 29/11 sur #18) :** demander à `DimaOv1972` de supprimer sa pièce jointe publique `anyka_spi_full.rar.txt` (dump SPI complet) et de changer son mot de passe Wi-Fi. Le 30/11 à midi, la pièce jointe est toujours dans son commentaire du 29/11 15:02 : le relancer, ou masquer le commentaire (propriétaire). 02/12 : le rappel est dans la réponse de clôture prête ([issue-18-reply-2026-12-02.md](issue-18-reply-2026-12-02.md)).

**Décisions du 27/11 pour la finale 3.0.2 :** `readiness-3.0.2.md` section 3 (critères, ce qui se fait avant, ce qui est clos sans test, esbuild 0.25 et actions Node 24, publication par le propriétaire, après 3.0.2 le masque vie privée ISP seul).

**Mise à niveau majeure, décision du propriétaire en attente (27/11) :** audit de sécurité
[audit-2026-11-27-security.md](audit-2026-11-27-security.md) (SEC-1 noyau 6.6.0 sans les 163 versions stables, SEC-2
Mbed TLS 2.28 hors maintenance et utilisé par WHEP activé par défaut, SEC-3 Buildroot 2024.02, SEC-4 mises à jour non
signées, SEC-5 pas de fuzzing, SEC-7 tout en root) et options A à G ; `SECURITY.md` ajouté. Propriétaire : activer
*Private vulnerability reporting* dans les réglages GitHub (onglet Security). Rien n'est planifié avant sa décision.
Plan proposé (remplacements, phases 0 à 7, conditions de passage, décisions) : [plan-upgrade-3.1.md](plan-upgrade-3.1.md).

Les sections datées qui suivent sont des notes historiques des RC précédentes ; leurs cases non cochées ne forment pas
à elles seules le backlog courant. L'état terrain ci-dessous et les entrées les plus récentes de `test-queue.md` font
foi. La liste d'origine date de rc25 ; les audits des 3, 4 et 6 novembre sont des instantanés, pas des listes de tâches
à jour.

## Audit du code C d'optimisation, 2026-11-24

Rapport : [audit-2026-11-24-optim.md](audit-2026-11-24-optim.md) (lecture seule ; tout ce qui suit est coché, mais W1 a échoué au banc, voir ce point). Ordre proposé :

« Après la 3.0.2 : retirer les gardes mémoire du noyau (`ak39_vi.guard`, garde du venc), chasse aux DMA errants close ; un changement noyau à lui seul, noyau SD d'abord (décision du propriétaire 25/11). » Fait le 07/12 sur `DEV`
(`[kernel-guards]`, AU-42) ; test seul au démarrage : test-queue `GUARDS-OFF`.
- [x] **B1 `onvifd` ne relit pas `user.pwd` (fait 2026-11-24 `[b1-onvif]`, à tester : test-queue `B1-ONVIF`) :** l'ancien mot de
  passe restait valable en ONVIF après un changement ; `user.pwd` relu avant chaque authentification, écrit de façon atomique.
- [x] **B2 / B3 lecteurs de `boot.conf` trop courts (fait 2026-11-24 `[b2b3-conf]`, tampons 64 Ko, test-queue `B2B3-CONF`) :** `tc100-supervisord` (16 Ko, `REC_WHEN` à l'octet 16 461 : le son ne
  déclenche jamais l'enregistrement en mode « motion ») et `onvifd` (8 Ko, `RTSP_LITE_TALK` jamais lu) ; test CI sur le vrai
  `boot.conf.dist`.
- [x] **B4 teinte (HUE) perdue** après la première bascule jour / nuit (fait 2026-11-24 `[video-fix]`, test-queue
  `B4-HUE`) : réglage (`hue_cfg`) séparé de la table CPU (`p_hue`).
- [x] **R1** détection de mouvement par l'encodeur bloquée « en mouvement » après un changement de cadence (fait
  2026-11-24 `[video-fix]`, test-queue `R1-MDENC`) : la moyenne suit le budget par image de l'encodeur principal ;
  budget plus grand : moyenne remise à zéro, apprentissage d'au moins 6 images P et 1,5 s ; budget plus petit : moyenne
  mise à l'échelle en CBR (gardée en VBR), sans réapprendre la personne qui vient d'entrer.
- [x] **W1** mode confidentialité : chroma peinte octet par octet (fait 2026-11-24 `[video-fix]`, test-queue
  `W1-PRIVFILL`) : un `memset` par ligne. **Échec au banc du 30/11 sur les deux caméras** (cadence divisée par deux) :
  remplacé par la correction `DEV` du 01/12 (masque ISP, `RTSP_PRIVISP`), point W1-PRIVFILL en tête de liste.
- [x] **W3** double mise à zéro de 7,4 Mo à l'ouverture de l'encodeur (fait 2026-11-24 `[video-fix]`, test-queue
  `W3-ZERO`) : l'encodeur libre garde son `memset` et alloue par `akuio_alloc_pmem_nozero`.
- [x] **R2** le bouton reset bloqué pendant `nightmode.sh` / MQTT (fait 2026-11-24 `[r2-button]`, test-queue
  `R2-BUTTON`) : chaque attente d'un script interroge toutes les 50 ms et lit le bouton à l'heure ; `nightmode.sh`
  tué après 120 s (`DN_NIGHTMODE_TIMEOUT`), avec ce qu'il a lancé, et une ligne sur la console.
- [x] **R3** commande MQTT retenue exécutée à chaque connexion (fait 2026-11-24 `[r3-mqtt]`, test-queue `R3-MQTT`) :
  `tc100-mqttd` et le pont shell (écouteur persistant, abonnement par fenêtre) ignorent une commande reçue avec le
  drapeau RETAIN, une ligne de journal sans le contenu ; le mode flux curl hérité ne voit pas le drapeau.
- [x] **T1 + B5** test de parité des routes natives de `httpfront` (fait 2026-11-24 `[parity]`, test-queue
  `T1B5-PARITY`) : il tourne dans `local-ci.sh cross` et dans l'étape GitHub « httpfront under qemu-arm » (un saut
  = échec) ; `isp_tune` natif recopie `_isp_num` / `isp_tune_get` exactement ; la route native `fullconfig` (7) est
  retirée (le CGI répond, cache 5 s) ; `health.cgi` (5) gardée, sans écart.
- [x] Retirer les optimisations mortes (section 5 du rapport) en un seul nettoyage (fait 2026-11-24 `[cleanup]`,
  test-queue `CLEANUP-1124`) : `tc100_rtsp` sans `RTSP_UDPMMSG`, `RTSP_PACING_US` (règle aussi R4), `RTSP_SNDBUF`,
  `RTSP_POOLPAD`, `RTSP_ZEROCOPY`, les chemins `RTSP_FRAMECOPY=0` / `RTSP_LIVE_DIRECT=0` ni la recherche `/dev/mem` de la
  capture directe (`AK39_VI_G_PHYS` est dans le patch 0006 depuis le 2026-10-22) ; jour / nuit : plus de luminance
  tirée des octets du JPEG (50 sans `/tmp/cam_luma`, C et shell). `health.cgi` natif gardé.
- [x] Le reste des sections 2 et 4 du rapport : tout est fait (R1-R8, W1-W9 ; `[small]` SMALL-A-1124 et SMALL-B-1124,
  `[wifiq]` WIFIQ-FORKS, `[w5-audit]`). Les mesures de la section 5 sont celles des entrées `test-queue.md`, faites
  pendant les sessions de [readiness-3.0.2.md](readiness-3.0.2.md) (banc `tests/camera/`, entrée RECETTE-BENCH).

## Audit du 2026-11-16 (`[audit-1116]`)

L'audit complet est dans [audit-2026-11-16.md](audit-2026-11-16.md). Les corrections sont dans `main` et attendent
les tests caméra `AUDIT-1116-*` de `test-queue.md`. Ce qui reste ouvert, par ordre de priorité :

- [x] **AUDIT-1116-FLASHBOOT** (résolu le 2026-11-29 avec accord explicite du propriétaire) : lecture seule U-Boot confirmée sur `.24` (`flashboot=227`) et `.11` (`flashargs=200`, `flashboot=61`) `< 256` ; `v3/install/stock-hook.sh` mis à jour pour écrire `sdargs`, `flashargs`, `flashload` et `sdboot`/`flashboot` courts (`< 256` car. bruts et expansés, vérifié par `tests/test_hwinventory.py::HWInventoryTest::test_stock_hook_uboot_vars_under_256`).
  Vérifier qu'une caméra installée par `stock-hook.sh` démarre bien la
  3.0 depuis la flash : la ligne `flashboot` fait environ 270 caractères, au-delà de la limite de 256.
  *Décision du propriétaire 25/11 :* lecture seule de l'environnement U-Boot sur les deux caméras (rien n'est écrit) :
  `m=$(grep '"env"' /proc/mtd | cut -d: -f1); tr '\0' '\n' < /dev/${m}ro | grep -E '^(bootcmd|flashboot|flashargs)=' |
  awk '{ print length($0) - index($0,"=") ": " $0 }'`. Toute correction de `stock-hook.sh` reste à son accord explicite.
- [x] **AUDIT-1116-FTP** (propriétaire, décidé le 25/11 : FTP reste coupé par défaut, pas de test). Vérifier que `ftpd` refuse un mauvais mot de passe.
  *Décision du propriétaire 25/11 :* le `ftpd` de BusyBox n'est pas vérifié côté mot de passe ; il reste désactivé par
  défaut et c'est documenté ; l'activer est un choix de l'utilisateur sur un réseau de confiance.
- [x] Récupération dans l'initramfs quand `stack` est abîmé (`[recovery]`, `v3/initrd-rescue`, interrupteur
  `INITRD_RESCUE=0`) : contrôle de la partition avant usage, puis user space de la carte SD si elle en porte une,
  sinon mode secours (Wi-Fi et mot de passe lus dans `cfga`/`cfgb`, telnet réservé aux réseaux privés, `flashw` à la
  main). Rien n'est écrit en flash par l'initramfs. **À tester sur caméra : `AUDIT-1116-RECOVERY`.** AGENTS.md est
  corrigé (il n'y a pas de retour à une user space précédente).
- [x] Suites possibles de la récupération (décidé le 25/11 : telnet de secours tel quel, pas de point d'accès de secours, pas de loop) : point d'accès de secours dans l'initramfs
  (`hostapd` est dans `stack` ; mode AP de `wpa_supplicant` à mesurer contre les 2 Mio de l'initrd) ; périphérique
  loop dans le noyau pour démarrer une sauvegarde `tc100-3/backup/stack-*.bin` depuis la carte.
  *Décision du propriétaire 25/11 :* le telnet en clair réservé au réseau local reste la porte du mode secours ; pas de
  point d'accès de secours dans l'initramfs (un `wpa_supplicant.conf` sur la carte SD suffit) ; pas de périphérique
  loop dans le noyau (réécriture de `stack` à la main avec `flashw`).
- [ ] (à confirmer : `AUDIT-1116-USB`, `to test` au 09/12) Patch 0003 (hôte USB) : un unlink d'URB actif attend une IRQ, `endpoint_disable` n'a pas de verrou, l'ep0 passe par
  l'index -1. **Corrigé par le patch 0024** (`[usb0003]`, interrupteur `otg_hs.unlink_wait_irq=1` pour revenir à
  l'ancien unlink), **dans toutes les versions publiées depuis v3.0.2-rc1, actif par défaut** (audit du 03/12, section 4) : reste le test caméra **AUDIT-1116-USB** de `test-queue.md` (le Wi-Fi
  en dépend, noyau SD d'abord). Non traités : le `BUG()` du timer de reprise et le code DMA mort.
  Reporté après le test caméra du 0024 : dans `done()`, vérifier RXPKTRDY / TXPKTRDY avant de traiter une IRQ (IRQ
  périmée d'un paquet arrêté), puis relancer l'URB suivant de l'endpoint après un unlink de l'URB actif.
- [ ] (à confirmer : `AUDIT-1116-VENCIRQ`, `to test` au 09/12) Encodeur (patch 0008, `ak39_venc_wait_irq`) : après un délai dépassé de 2 s, un signal pendant l'attente ou
  la dernière fermeture (`kill -TERM` de `tc100_rtsp` : le cas le plus fréquent), une IRQ tardive est mémorisée
  (masquage paresseux, contrôleur sans `IRQ_LEVEL`) et rejouée au prochain `enable_irq` : `AKUIO_WAIT_IRQ` peut
  rendre 0 sans image encodée, et libakuio rend alors le résultat 0 (état de fin vide), pris pour une réussite.
  Défaut ancien (relecture Fable du 2026-11-16). **Corrigé par le patch 0025** (`[venc-irq]`) : `IRQ_DISABLE_UNLAZY`
  sur la ligne (désarmée = masquée au contrôleur, rien n'est mémorisé ; la ligne est un niveau, aucune IRQ ne se
  perd), interrupteur `ak39_venc.irq_unlazy=0` (0644) pour revenir au masquage paresseux. Dans toutes les versions
  publiées depuis v3.0.2-rc1, actif par défaut (audit du 03/12) : reste le
  test caméra **AUDIT-1116-VENCIRQ** de `test-queue.md` (noyau SD d'abord). Non traité, plus large : marquer
  `IRQ_LEVEL` toutes les lignes du contrôleur (patch 0001), qui change le comportement de tous les pilotes.
- [x] (validé sur matériel pour la 3.3.0 : `I2C-RESET` passé, archivé le 09/12 ; l'étape 2, timeout provoqué, resterait facultative) I2C (patch 0005) : après un `-ETIMEDOUT` le contrôleur n'est pas remis à zéro avant le message suivant.
  Mineur (10 ms suffisent largement à environ 117 kHz ; mais voir AU-01 : le bus tourne peut-être à environ 7 kHz). **Corrigé sur `DEV` le 01/12 (patch `0028`)** : après un
  délai dépassé, `ak39_i2c_init` remet le contrôleur dans l'état du démarrage avant de libérer le bus ;
  `i2c_ak39.reset_on_timeout=0` coupe. À tester sur carte SD (`test-queue.md` I2C-RESET).
- [x] Durcissement du code C (`-fstack-protector-strong`, `-z relro,-z now`) : mesurer d'abord le coût en taille
  par rapport au budget flash. **Fait le 2026-11-23 (`[harden]`)**, mesure dans `flash-budget.md` (« Hardening ») :
  +3,7 Ko dans le squashfs xz pour les dix programmes libres (+16 Ko bruts, surtout du remplissage de page), contre au
  moins 405 Ko libres dans `stack`. Activé par défaut : canari (`-fstack-protector-strong`) dans les programmes musl
  (`src/musl.mk`) et dans les trois programmes autonomes (`src/ssp-freestanding.h` : canari tiré de `AT_RANDOM`),
  RELRO complet (`-z now` met la GOT en lecture seule) pour les programmes musl. Pas de `_FORTIFY_SOURCE` (sans effet
  avec musl, binaires identiques) ni de PIE (+8 Ko xz, code plus lent sur l'ARM926). Interrupteur de build `HARDEN=0`
  (make, local-ci, entrée CI `harden`). Reste le test caméra **HARDEN** de `test-queue.md` (24 h, CPU identique).
- [x] MQTT (fait, `[mqtt-admin]`, test MQTT-ADMIN ; décidé le 25/11 : interrupteur `MQTT_ADMIN_CMDS`, actif par défaut) : les commandes `telnet`, `ftp` et `reboot` ne dépendent que de la confiance accordée au broker (TCP en
  clair). Décision du propriétaire : ajouter un interrupteur, ou documenter les ACL du broker.
  *Décision du propriétaire 25/11 :* un interrupteur dans `mqtt.conf`, actif par défaut (comportement actuel) ; 0 refuse
  ces trois commandes par MQTT.
- [x] CI : épingler les actions par SHA, vérifier les checksums de mbedtls et d'aiortc, rendre les builds reproductibles
  (`SOURCE_DATE_EPOCH`), et contrôler le budget `--vendor`. Fait (`[ci-pin]`) : actions épinglées par SHA (tag en
  commentaire) ; `.github/ci-pins.sh` = une seule place pour les commits (Linux v6.6, Buildroot 2024.02.9) et les
  SHA-256 (mbedTLS 2.28.9, firmware RTL8188FU), `npm ci` avec `package-lock.json`, pip avec `--require-hashes` ;
  `SOURCE_DATE_EPOCH` (heure du commit) pour mksquashfs, cpio, zip, tar, gzip, noyau (`KBUILD_BUILD_*`), Buildroot
  `BR2_REPRODUCIBLE` laissé coupé (relecture) ; étape CI « Flash budget gate » (pile, initramfs, partition `vendor` avec une image de pire cas
  de `tests/ci-vendor-budget.sh`, car l'image vendor est faite sur la caméra). Test : `tests/test_ci_pinning.py`.
  Reste le test GitHub CI-PIN de `test-queue.md` (deux runs du même commit, même `tc100-*-update.tar`).

## Après 3.0.1 : plafond et polissage (bilan du 2026-11-15 10:15, demande du propriétaire)
**Bilan :** fluidité, stabilité et Wi-Fi sont près du maximum. Plafond matériel atteint, **ne pas y retourner** : CPU
ARM 400 MHz (même PLL que la DDR, voir plus bas), 64 Mo de RAM, Wi-Fi 2,4 GHz 1T1R, options de l'encodeur (SAO, AMP,
tranches multiples, plage de recherche : peu ou pas de gain, risque de blocage), capteur (22 i/s de jour en pièce
sombre = exposition au maximum de la trame, 1124 / 1125 lignes, pas un défaut). Il reste **un seul levier important**
(T1) et du polissage. Chaque point : vérifier qu'il n'est pas déjà fait (git log, autre agent), mesurer avant / après
sur une caméra, interrupteur de retour arrière, entrée dans test-queue.md.

### A. Le dernier levier important
- [ ] **T1, contrôle QP par bloc de l'encodeur libre (banc).** Hypothèse Fable ([réponse](frontier/encoder-2026-11-15-reponse.md)) :
  le tampon « tables » 0x4040 est le tampon de contrôle QP du cœur Allegro (QP min / max câblés 25-48, 36 pour l'IDR,
  puis une carte QP par bloc). Si c'est le cas : saut forcé des blocs immobiles la nuit, zone d'intérêt mieux codée,
  moins de débit à netteté égale. **Banc d'abord** (`src/h265enc/fetest.c`, une valeur à la fois, retour à la valeur du
  vendeur au moindre `picture failed`) ; jamais en défaut avant 24 h sur les deux caméras. Gain : le seul qui change
  nettement le rapport image / débit. Incertain.
  **16/11 : banc écrit** (`[t1-qp]`, rien d'activé, `tc100_rtsp` inchangé) : `src/h265enc/qpbench.c` + `qpctl.h`, procédure
  et expériences E0-E6 dans [frontier/t1-qp-bench.md](frontier/t1-qp-bench.md), entrée `T1-QP-BENCH` de `test-queue.md`.
  La forme du tampon colle au code public d'Allegro (`vcu-ctrl-sw` : contrôle QP 48 octets dont 20 utilisés, segments
  16 octets, puis un octet par bloc : QP 6 bits, intra forcé, saut forcé) ; reste à voir sur la caméra si le cœur lit la
  carte dans notre configuration. À faire par le propriétaire : E0 puis E1-E5, une expérience par lancement.

### B. Polissage visible
- [ ] **Image de nuit (ISP) :** réduction de bruit par niveau de gain (NR1 / NR2, niveaux 512-1024 et au-delà) et netteté
  sous IR, dans le fichier de réglage (`isp_tune.conf` / `DENOISE=`, attention HW-09 : ajouter la ligne si elle manque).
  Mesure : instantanés de nuit avant / après au même endroit, `STAT bytes` (un bruit plus faible = aussi moins de
  débit). Attendu : moins de fourmillement, visages un peu plus lisibles ; pas de miracle.
- [x] **Couleurs justes dès l'allumage (AWB-05) :** démarrer le mode manuel depuis les gains sauvegardés (`white balance:
  starting from saved gains rex / bex`) quand ils sont récents et du même mode jour / nuit, au lieu de 10 s d'automatique
  de l'ISP (`AWB_MANUAL_AFTER`, `awb_manual_start` dans `tc100_rtsp.c`) ; garder les 10 s si aucun gain valable. **Fait, en test** (`AWB-05-SAVED` dans test-queue.md : attend la caméra).
- [x] **Fausse bascule en jour après un redémarrage vidéo :** ignorer les compteurs AWB ~30 s après le départ de la vidéo
  (pic des compteurs au redémarrage de l'ISP ; supervisord C et `auto-night-daemon.sh`, `AWB_RESTART_IGNORE=30`, POLISH-01). Doublon de l'entrée de la
  nuit du 15/11 plus bas : une seule correction.
- [ ] **Bascules jour / nuit à l'aube et au crépuscule :** relire `daynight.log` sur plusieurs jours des deux caméras ;
  si un aller-retour apparaît quand la lumière hésite, élargir l'hystérésis ou le `MIN_SWITCH` (sans toucher aux défauts
  validés si aucun aller-retour n'est vu).
- [x] **Interface web :** passer en C dans `httpfront` (comme NATIVE-02, `src/httpfront/poll.h`) les dernières lectures
  encore servies par un CGI shell sur l'onglet Réglages (`fullconfig`, `isp_tune` dans `state.cgi` hors `daynight`, POLISH-01). Gain : quelques
  dixièmes de seconde par page. Même JSON octet pour octet, tests à deux arbres comme `test_httpfront_poll.py`.

### B2. Trouvé dans les relevés du 18/11 (2 jours en 3.0.1) — à traiter avant la 3.0.2 finale
- [x] **DN-FLAP (remède 1 fait 2026-11-23 `[dn-flap]`, à tester sur la .11 deux soirs et sur la .24 : test-queue `DN-FLAP`, coupure `DN_FLAP_BACKOFF=0` dans `daynight.conf`), allers-retours jour / nuit en pièce faiblement éclairée (.11, 13 cycles sur 2 soirs).** Source
  `vendor` (`dn_step_vendor`, `src/supervisord/supervisord.c` ; même logique dans `auto-night-daemon.sh`). En nuit,
  la lumière IR fait baisser `lum` sous `VENDOR_DAY_LUM` (1536) avec de la lumière visible → jour ; en jour le capteur
  est au gain maximum mais les compteurs AWB (~200 000) retiennent le jour, puis redescendent → nuit. Pistes, une
  seule suffit, la 1re est la plus sûre :
  1. **Recul après un aller-retour :** un retour en nuit moins de 15 min après un passage en jour double le temps
     minimal avant le prochain passage en jour (15 → 30 → 60 → 120 min), remis à zéro par un vrai jour (`lum` bien
     sous `VENDOR_DAY_LUM`, par ex. < 600, pendant 5 min) ;
  2. seuil de jour compensé de l'IR : retenir `lum` juste après le passage en nuit (IR allumé) et n'accepter le jour
     que si `lum` baisse d'au moins 50 % par rapport à cette valeur ;
  3. en jour, ne pas laisser `AWB_DAY_CNT` retenir le jour quand le gain est au maximum (`idx` > 30 000).
  Test : les relevés `daynight.log` de la .11 entre 22 h et 2 h (journal de nuit `/tmp/log/nightmode.log`).
  Fait : la piste 1 (C `supervisord.c` et shell `auto-night-daemon.sh`, source `vendor`) ; les pistes 2 et 3 restent
  ouvertes si le recul ne suffit pas.
- [x] **AWB-NIGHT (fait 2026-11-23 `[awb-night]`, à tester sur les deux caméras : test-queue `AWB-NIGHT`, coupure `RTSP_AWB_NIGHT=0`), AWB-05 ne doit pas piloter les gains sous IR (.24 : 1618 kbit/s toute la nuit au lieu de ~650).**
  Au passage jour → nuit d'un serveur qui tourne, la boucle grey-world continue sur l'image IR (bleu ×4,8, `bex`
  1228 près du plafond 1536) : bruit de couleur amplifié, débit au plafond. Après un redémarrage de nuit : 650
  kbit/s. Corriger : au passage en nuit (jeu de paramètres de nuit de l'ISP), arrêter la boucle et rendre la main à
  l'ISP (ou figer des gains neutres), la reprendre au passage en jour depuis les gains de jour ; ne pas sauvegarder
  `awb.state` la nuit (aujourd'hui il garde le bleu ×4,8). Vérifier aussi la 3.0.2-rc1 (AWB-05-SAVED charge les gains
  du même mode : ne doit pas recharger un état de nuit pollué). Test : débit et gains MWB avant / après le passage du
  soir, sans redémarrage vidéo.
- [x] **Compteur d'échecs sur la journée (fait 2026-11-23 `[failcount]`, à lire après 24 h : test-queue `FAILCOUNT`) :**
  le journal vidéo plafonné ne garde que 2-4 h ; les totaux depuis le démarrage (`pic_fail`, `enc_reopen`, `cap_stall`,
  `starts`, ...) sont en fin de ligne `STAT`, dans `/tmp/tc100_rtsp.counters` (ils survivent à un redémarrage du
  serveur) et dans `memory-hourly.csv`, pour conclure sur 24 h et plus.
- [ ] **Mémoire :** journal en place (`scripts/memwatch.sh`, `memory.csv` toutes les 5 min et `memory-hourly.csv` toutes les
  heures, `MEMWATCH=1` ; `MEMWATCH_DROP_HOUR=` pour la paire drop_caches), entrée MEMWATCH du test-queue. Reste : 3 jours
  sur les deux caméras, lire avec le tableau de `internals.md` "Memory watch" ; noyau SD avec `CONFIG_SLUB_DEBUG`
  seulement si `SUnreclaim` monte (la baisse de ~0,4 Mo / jour n'est pas l'espace utilisateur).

### B3. Trouvé dans la première nuit en 3.0.2-rc2 (24/11)
- [x] **NIGHT-CEIL, clos le 27/11 : bruit de nuit à fort gain, plafond de 900 kbit/s la nuit par défaut depuis la
  rc8.** Nuit du 26-27/11 sur la .24 avec `RTSP_NIGHT_KBPS=900` : moyenne ~910 kbit/s sur 50 mesures, retour à 1600 le
  jour, aucun faux mouvement ; image acceptée par le propriétaire (27/11 08:15). La .11 sans plafond tournait d'elle-même
  à ~945. Le propriétaire a validé le défaut (27/11) : `NIGHT_KBPS_DEFAULT 900` dans `tc100_rtsp.c`, clé absente = 900,
  `RTSP_NIGHT_KBPS=0` dans `rtsp.env` = pas de plafond. Reste la vérification caméra NIGHT-KBPS-DEFAULT (`test-queue.md`).
  Les points ci-dessous sont l'historique de l'enquête.
- [x] **NIGHT-CEIL, analyse du code du 25/11 (lecture seule) : pas de bug de bascule trouvé, ne rien corriger avant
  les relevés A et B.** Un démarrage en nuit passe aussi par `style_switch(1)` (première image, `tc100_rtsp.c` ~:4610)
  et `isp_bases_reset()` remet toutes les bases à zéro ; le pilote recharge les 24 modules du jeu de nuit dans les deux
  cas ; côté encodeur une dette ne fait que baisser le débit et le VBR ne descend jamais sous le QP 33. Les deux nuits
  sont confondues par la lumière : la période « normale » (18:22-20:12) était une pièce éclairée faiblement, le
  plafond a commencé à 22:28 (lumières éteintes, gain plus fort), et le débit est redescendu à l'aube **sans
  redémarrage**. Cause la plus probable (~65-70 %) : le bruit de nuit à fort gain (~26x) remplit le budget R1 de nuit.
  - **Fait le 25/11 (`[night-ceil]`, entrée test-queue NIGHT-CEIL-AUTO) : les relevés A et B sont écrits par la caméra.**
    `tc100_rtsp` écrit `nightceil.csv` à côté de `stability.csv` (`/mnt/sd/logs` avec carte, sinon `/mnt/log`) : une
    ligne 5 s après le démarrage et après chaque bascule (`kind=switch`, `entered=start|switch`), une toutes les 10 min
    (`kind=sample` : débit moyen, gain total min / max), une à l'arrêt (`kind=stop`), avec gain, luma, exposition, NR,
    netteté, 3D-NR, budget, QP VBR. `RTSP_NIGHTCEIL_LOG=0` l'arrête. Reste : 2-3 nuits sur les deux caméras, et un
    `controlscripts/rtsp-h26x restart` en pleine nuit au plafond (relevé B), puis lire le fichier.
  - **Correctif candidat en place, éteint par défaut (`[night-ceil]`, même entrée) :** `RTSP_NIGHT_VBR_QP_ADD=N` (0-6,
    QP de qualité VBR + N la nuit) et `RTSP_NIGHT_KBPS=N` (plafond de nuit en kbit/s) dans `rtsp.env`, lus au
    démarrage et à chaque bascule, remis à la valeur configurée le jour, `md_enc_restart()` à chaque changement. Avec
    l'ABR : le débit en vigueur est le plus bas des deux. Les deux à 0 = comportement d'avant (test hôte). À essayer
    seulement si A/B confirment le bruit : `RTSP_NIGHT_VBR_QP_ADD=3` ou `RTSP_NIGHT_KBPS=900` sur la .24, une nuit.
  - **Relevé A (sans caméra) :** dans le `daynight.log` sauvé de la nuit du 24-25/11 (`tc100-fix/night-2411/`), gain
    total = (isp_d_gain x ((a_gain x d_gain) >> 8)) >> 16 et `lumi` aux trois périodes (18:22-20:12, 22:38-06:50,
    aube). Gain nettement plus bas avant 20:12 et qui baisse avec le débit à l'aube = cause 1 confirmée.
  - **Relevé B (prochaine nuit profonde, au plafond, même lumière) :** 3 fois `cat /tmp/cam_ae /tmp/cam_awb
    /var/run/isp_tune.status /sys/module/ak39_vi/parameters/nr3d /sys/module/ak39_vi/parameters/nr3d_overflow`, 5 min
    de `STAT ... bytes`, `grep -E "parameter set|noise reduction|sharpness|image tuning|3D-NR|AWB-05|exposure cap|anti-flicker|capture rate|free encoder: H.265" /tmp/logs/tc100_rtsp.log`,
    puis `controlscripts/rtsp-h26x restart` et la même chose. Toujours ~1600 au même gain = cause 1 ; ~900 au même
    gain = il existe un état de bascule (comparer les deux blocs, et seulement alors corriger).
  - **Si la cause 1 est confirmée :** un seul changement de nuit avec interrupteur, par ex. un QP de qualité VBR de
    nuit +2/+3 (`fe_set_vbr_qp` au passage noir et blanc, ~:4610, qui couvre démarrage et bascule) ou un plafond de
    nuit ; il doit appeler `md_enc_restart()` (une marche de QP change les tailles d'images sans mouvement). Risque :
    image de nuit un peu plus douce. Cause 2 (état de l'algorithme AWB du pilote gardé, ~15 %) : seulement si B le
    montre, et c'est un changement noyau (noyau SD d'abord).
- [x] **NIGHT-CEIL (hypothèse écartée le 26/11 par le relevé B : la façon d'entrer en nuit ne change pas le débit), confirmé la nuit du 24-25/11, et ce n'est pas AWB-05 (priorité haute pour la 3.0.2).** La .24 est
  restée au plafond, 1600 kbit/s, de 22:38 à 06:50 avec AWB-05 en pause (gains neutres). Ce qui décide : **la façon
  d'entrer en nuit.** Nuit commencée au démarrage du serveur vidéo → 870-960 kbit/s (24/11 18:22-20:12) ou 650
  kbit/s (17/11 02:10) ; nuit entrée par le passage du soir d'un serveur déjà lancé → plafond toute la nuit (17-18/11,
  24-25/11). À chercher dans `tc100_rtsp.c` : ce que le passage jour → nuit applique à chaud et que le démarrage en nuit
  applique autrement (jeu de paramètres de nuit de l'ISP : niveaux NR1 / NR2, 3D-NR, netteté ; état de l'encodeur gardé
  d'un mode à l'autre : QP, budget, smart). Test simple : à la prochaine nuit, comparer les paramètres ISP lus (NR,
  3D-NR, netteté) juste après le passage du soir puis après un redémarrage vidéo, au même endroit ; la correction est
  d'appliquer au passage exactement ce que fait le démarrage. Les lignes du passage de cette nuit sont perdues
  (rotation du journal de 1 Mo, 8 h gardées).
- [x] **SUBSTREAM-LOOP (clos côté caméra le 26/11 : les lignes de fermeture montrent un `TEARDOWN received` du
  client ; reste à lire les journaux Frigate / go2rtc côté propriétaire), le sous-flux H.264 est rouvert toutes les ~3 min toute la nuit sur les deux caméras**
  (`free encoder: H.264 closed after ~1800 pictures`, et sur la .24 `rtsp: 3 connections from one address, client 2
  closed for a new one`) : un client du sous-flux (Frigate / go2rtc ?) part et revient en boucle. Côté propriétaire :
  ses journaux. Côté caméra : fait (`[sub-loop]`, entrée test-queue SUBSTREAM-LOOP, `to test`) : une ligne
  `rtsp: client N (ip chemin transport) closed after S s, ...: <raison>` à chaque fermeture (TEARDOWN, pair fermé,
  erreur socket, envoi, délai de keepalive, remplacé par la limite par adresse, arrêt du flux, arrêt du serveur) ;
  à lire après une nuit : `grep 'rtsp: client .* closed' /tmp/logs/tc100_rtsp.log | sort | uniq -c`, à comparer
  aux journaux go2rtc / Frigate. Règle du serveur à garder en tête : `Session: ...;timeout=60` annoncé, seule une
  requête RTSP acceptée remet l'horloge à zéro (pas le RTCP) ; un client TCP en lecture n'expire jamais, un client
  UDP en lecture expire à 90 s sans requête, un client qui ne lit pas à 60 s.
- [x] **Ancienne entrée NIGHT-CEIL (gardée pour l'historique) : débit de nuit au plafond sur la .24 malgré AWB-NIGHT.** *Testeur, 24/11 18:20 : le
  `nightmode.log` de la .24 montre nuit 08:08 → jour 08:11 (heure locale) : les 3 min au plafond étaient une
  courte nuit juste après le démarrage, à l'aube, pas une nuit établie. Priorité plus basse ; la nuit du 24-25/11
  tranche (journal 1 Mo actif sur les deux caméras depuis 18:22, vidéo non redémarrée jusqu'au matin). Pour la
  RC3 : rien à corriger sur ce point avant cette lecture.* Au démarrage à l'aube, AWB-05 s'est bien mis
  en pause (`ISP auto`) mais le débit est resté à 1500-1870 kbit/s pendant 3 min (gain 26×, exposition qui bouge),
  alors que la .11 est restée à 650-890 kbit/s toute la nuit. Pas de correctif tant qu'on ne sait pas si c'est la
  lumière de l'aube sous l'IR, le bruit de nuit à fort gain, le 3D-NR ou le budget R1 (voulu : à 10 i/s une image
  bruitée peut prendre tout le plafond ; `RTSP_FE_FPS=0` le ramène à 640 kbit/s). Mesure de la nuit du 24-25/11 :
  `RTSP_LOGMAX=1048576` dans `rtsp.env` sur les deux caméras, pas de redémarrage vidéo avant le matin, relever les
  journaux avant tout redémarrage (test-queue, relevé du 24/11). Lecture : plafond toute la nuit profonde → réglages de
  bruit de nuit (NR 64-512 / 512-1024 à 26×), 3D-NR ou plafond de budget de nuit ; plafond seulement à l'aube et au
  crépuscule → lumière changeante, sans doute acceptable ; débit normal → cas particulier du démarrage à l'aube.
  Ensuite un seul correctif ciblé, avec son interrupteur.
- [ ] **WIFI-POWERON, `rtl8xxxu: Failed power on` ×2 au premier démarrage après la mise à jour web (.11, 23/11).**
  Rattrapé par les essais du pilote (+7 s), absent après un redémarrage et absent sur la .24 avec la même mise à jour.
  Piste : la puce restée alimentée par l'ancien firmware pendant le redémarrage de la mise à jour. Pas de correctif
  (il toucherait la chaîne de mise à jour pour un cas unique qui se corrige seul) ; à regarder à chaque mise à jour,
  et seulement s'il se répète : couper la puce ou réinitialiser le périphérique USB avant le redémarrage.

### C. Polissage invisible (robustesse, ressources)
- [x] **Sauvegarde des réglages 5,4 s → ~1 s (`cfg-persist`) :** la boucle par fichier (~180 forks `cmp` / `md5sum` /
  `cat`) remplacée par un seul `md5sum` sur tous les fichiers (POLISH-01).
- [x] **Une deuxième instance de `tc100_rtsp` ne touche pas au cœur de l'encodeur** avant d'avoir la capture
  (`fe_hw_init` déplacé après `VIDIOC_REQBUFS`, POLISH-01) : vu le 15/11, le watchdog de service relançait le binaire d'origine
  pendant un test en RAM, chaque essai faisait perdre une image à l'instance en marche.
- [ ] **Débit des enregistrements :** valider le mode smart sur 24 h (ENC-02 point 3, `smart=1` sur la .11 depuis
  3.0.1) ; attendu -10 à -30 % sur une scène calme pour Frigate. Puis décider du défaut `smart` pour toutes.
- [ ] **Tampon du sous-flux 128 Ko (`RTSP_FE_SUBBUF=1`) :** test ENC-02 point 1 avec le propriétaire (VLC sur le
  sous-flux) ; s'il passe, en faire le défaut.
- [ ] **Démarrage :** 3.0.1 sur la .11 : `network_ready` 17,7 s, `rtsp_launched` 25,0 s, `web_ready` 26,3 s,
  `boot_complete` 70,6 s : le critère `rtsp_launched` ~25 s est atteint. Ne gagner sur 26 → 70 s que si c'est gratuit
  (lire `/tmp/boot-trace.txt`, déplacer après la vidéo ce qui ne sert pas au flux).
- [ ] **Annulation d'écho (`RTSP_AUDIO_AEC=1`) :** codée, jamais validée (AEC-01, conversation réelle avec le propriétaire).

### Ce que le polissage ne changera pas
Définition et sensibilité du capteur, portée du Wi-Fi, nombre de clients simultanés, latence du flux (déjà proche du
minimum). Résultat attendu : une caméra plus régulière et plus soignée, pas plus puissante.

## Optimisation « top level » : ce qui reste à gagner (bilan du 2026-11-14 16:30, demande du propriétaire)
Bilan : le matériel est exploité (encodeur matériel H.264 / H.265 par l'encodeur libre, sous-flux ISP, 3D-NR, OSD ISP,
netteté, anti-scintillement) ; CPU 20-30 % occupé à 25 i/s avec un client (P-04), ~17 Mo `MemAvailable`. La fréquence du
CPU n'est pas un levier (voir la fin de cette section). Les gains restants sont la réactivité, la qualité d'image et la
fiabilité. **Avant chaque chantier : vérifier que ce n'est pas déjà fait** (commits `[opt]` du 14/11 de l'autre agent :
micro inactif sans DSP, MQTT / présence sans fork). Mesurer avant / après sur une caméra (règles de test-queue.md).

### 1. Réactivité de l'interface web : les lectures interrogées en continu, en C dans `httpfront` (plus gros gain)
- **14/11 soir : `daynight` (5 s) et `hw_state` (2 s) faits** (`src/httpfront/poll.h`, NATIVE-02, fusion 032863d) : JSON
  identique octet pour octet au CGI dans tous les états testés (busybox ash contre la route native) ; les cas douteux
  repartent vers httpd. Notes : la ligne d'audit de chaque appel `hw_state` est gardée (comme le CGI) ; `sound_db` et des
  nombres comme `007` sont imprimés bruts par le CGI (JSON invalide des deux côtés, défaut ancien à corriger dans les
  deux) ; httpfront +3,3 Ko xz. À mesurer sur caméra avec la prochaine build. Restent 3 et 4 de la liste ci-dessous.
- **Mesures du 14/11 (rc43, CGI lancés en local sur la caméra, busybox 1.36.1) :** `state.cgi` fullconfig 2,24 s,
  daynight 0,82 s, isp_tune 1,37 s, dashinfo 1,09 s ; `action.cgi` events_info 1,35 s, ha_discovery_info 1,80 s,
  mem_budget 1,57 s, presence_info 1,86 s, rtsp_server_info 1,79 s, sd_card_info 1,54 s, wifi_country_info 1,08 s,
  hw_state 0,49 s ; `health.cgi` 2,51 s, `network.cgi` 3,15 s, `devinfo.cgi` 1,26 s, `disk.cgi` 1,23 s. Le coût vient de
  `func.cgi` + dizaines de forks par requête, pas du travail utile.
- **Déjà natif (ne pas refaire) :** `statusline.cgi` et `dash.cgi` (`src/httpfront/status.h`, `dash.h`,
  `TC100_NATIVE_STATUS=1`), quelques ms.
- **Ordre proposé (fréquence d'appel × durée) :**
  1. `state.cgi?cmd=daynight&format=json` : interrogé **toutes les 5 s** par la page Jour / nuit
     (`src/webui/index/80-camera-controls.js` ~l. 135) ; 0,82 s. Lit `daynight.conf`, `/tmp/cam_luma`, `/tmp/cam_ae`,
     `/tmp/cam_awb`, l'état du filtre : fichiers simples, idéal pour un `daynight.h` sur le modèle de `dash.h`.
  2. `action.cgi?cmd=hw_state&format=json` : **toutes les 2 s** sur `hardware.html` (~l. 232) ; 0,49 s.
  3. `state.cgi?cmd=fullconfig` (2,24 s à chaque ouverture de Réglages) et `health.cgi` (2,51 s) : soit en C, soit un
     seul `awk` qui lit tous les fichiers de config en un passage (pas de `load_conf_file` par fichier).
  4. Les lectures de `action.cgi` à 1,3-1,9 s (presence_info, rtsp_server_info, ha_discovery_info, mem_budget) : déjà
     en cache RAM 2 s (WEBUI-CACHE-01) ; ne valent le C que si une page les interroge en boucle.
- **Contrat :** même JSON octet pour octet que le CGI (test de comparaison sur l'hôte, comme pour `dash.h`), même login
  Basic, tout cas non géré renvoyé à `httpd` ; interrupteur `TC100_NATIVE_STATUS` existant. **Critère :** < 50 ms par
  appel, 0 fork, JSON identique.

### 2. Qualité d'image : balance des blancs de l'ISP (.11) et image de nuit
- **14/11 19:45 : AWB-04 ne suffit pas (le propriétaire voit encore le cycle, plus rapide). Vraie cause mesurée : l'AWB
  automatique de l'ISP lui-même** fait osciller la couleur (Cb/Cr ±20 d'une seconde à l'autre) même sur une région fixe ;
  figé en manuel, la même scène reste à ±1,4. **AWB-05 :** ISP en balance des blancs manuelle, nos gains de boucle pilotent
  les gains manuels (`RTSP_AWB_MANUAL`, défaut 1). À valider à l'œil.
- **14/11 19:30 (AWB-04) :** Le fichier de tuning
  fixe `colortemp_stable_cnt_thresh` = 2 : l'ISP changeait de région d'illuminant (et de matrice de couleurs) 25 fois par
  minute sous lampe. Passé à 60 en direct sur les deux caméras : 0 changement. `tc100_rtsp` l'applique désormais
  (`RTSP_ISP_AWB_STABLE`, défaut 60). À valider sur l'image par le propriétaire avec la prochaine build.
- **MIS À JOUR 14/11 soir : cause principale trouvée, le filtre IR-cut de la .11 n'était pas en position jour** (image
  magenta, RGB 125/81/109 ; une impulsion jour → 93/99/103, neutre). Correctif : réaffirmation du filtre toutes les 30 min
  (`scripts/ircut-reassert.sh`, `IRCUT_REASSERT_MIN`, 1a49117). Reste : vérifier sur la .11 avec une build qui contient
  AWB-03 + la réaffirmation ; l'hystérésis de l'AWB de l'ISP n'est à faire que si la teinte bouge encore.
- **AWB de l'ISP (.11) :** même avec notre boucle coupée (`awb.off`), l'AWB interne de l'ISP change de région
  d'illuminant toutes les ~2 s (`/tmp/cam_awb` champ 11 : 9, 7, 6, 4, 3, 2, 1) ; la .24 reste sur la région 0. AWB-03
  (sur `main`) a divisé par deux nos changements de gains mais la teinte visible suit encore l'ISP. **À faire :** donner
  de l'hystérésis à l'AWB de l'ISP (vitesse / plage stable / poids des régions dans `/lib/firmware/anyka/isp.conf` ou par
  `AK_ISP_SET_AWB` ; voir vendor-re-findings.md et le patch 0006), ou figer l'AWB de l'ISP une fois stable (gains
  manuels égaux aux gains courants) et laisser notre boucle corriger finement. **Critère :** sur la .11, scène fixe,
  `idx` stable et < 5 changements de gains par minute ; un changement de lampe réglé en < 1 min.
- **Nuit (HW-09) :** réglage `DENOISE` -50 / 0 / +50 au jeu de nuit à mesurer (contrôle programmé le 14/11 au soir) ; puis
  choisir la valeur par défaut de nuit.

### 3. Débit vidéo : VBR / smart réellement efficaces
- **15/11 : revue Fable de l'encodeur libre** ([réponse](frontier/encoder-2026-11-15-reponse.md)). À faire, dans l'ordre :
  1. **R1** le budget par image utilise les 25 i/s configurés même à 10 i/s la nuit (d'où les 64 kbit / image mesurés) :
     `fe_set_fps()` appelé au changement de cadence, GOP compté en temps ;
  2. **R2** une image trop grosse échoue en boucle (pas de `rc_done`, même QP au prochain IDR) : QP +6 sur dépassement,
     tampon du sous-flux 57 → 128 Ko, taille d'IDR plafonnée (~0,4 s du plafond) ;
  3. **R3** en mode smart, le plancher QP (29) est mort avec `RTSP_VBR_QP=33` : coder l'IDR 4-5 QP sous les P à la place ;
  4. **T1** (banc) vérifier que le tampon « tables » 0x4040 est le tampon de contrôle QP Allegro (QP min/max câblés 25-48 /
     36 pour l'IDR, puis carte QP par bloc : ROI, saut forcé des blocs immobiles la nuit) — plus gros gain potentiel ;
  5. **L1 + L2** escalade sur échecs répétés (réouverture, puis sortie pour le superviseur) et bascule de `cur` après échec.
  À ne pas faire : SAO, AMP, tranches multiples, plage de recherche (peu ou pas de gain, risque de blocage).
  **15/11 : 1, 2, 3 et 5 codés** (accord du propriétaire ; branche `enc-fixes`, tests hôte seulement) : à vérifier sur
  une caméra, `test-queue.md` ENC-02 (interrupteurs `RTSP_FE_FPS=0`; tampon sous-flux 128 Ko en option `RTSP_FE_SUBBUF=1`, 57 Ko vendeur par défaut). Reste le 4 (T1, banc). **16/11 :** banc T1 écrit, à lancer : [frontier/t1-qp-bench.md](frontier/t1-qp-bench.md), `T1-QP-BENCH`.
  **15/11 matin, .24 (fusionné sur main, fc7b754) :** ligne R1 correcte, IDR 71-74 Ko toutes les 2,5 s la nuit, 0 échec
  quand rien ne dérange le test. Le débit d'une scène fixe dépend surtout de la balance des blancs : rc44 400 Ko / 5 s,
  nouveau binaire avec AWB-05 155 Ko / 5 s, sans AWB-05 (`RTSP_AWB_MANUAL=0`) 1 Mo / 5 s (R1 laisse monter au plafond
  les variations de couleur de l'ISP). Reste : scène chargée la nuit, 24 h, 128 Ko, smart=1.
- **MIS À JOUR 14/11 soir : cause trouvée.** Mesuré sur la .24 : ~64 kbit par image quelle que soit la scène (le budget
  1600 / 25) : VBR = CBR. `rc.h` : la QP « qualité » de VBR est `qmin + 2` = 27, trop basse pour qu'une image coûte moins
  que le budget. **À faire (après choix du propriétaire) :** QP qualité réglable (`RTSP_VBR_QP`, défaut proposé 33),
  mesurer 30 / 33 / 36 sur la .24 (débit + image).
- **Constat du 14/11 :** les deux caméras `vbr=1` (la .11 `smart=1`), journal `1600 kbit/s ceiling (VBR)`, moyenne 1576-1584
  kbit/s sur une scène intérieure de jour, donc au plafond ; QP 25-48, GOP 50. **À faire :** mesurer sur une scène immobile
  (objectif masqué, avec le propriétaire) ; si le débit ne descend pas nettement (-20 à -40 % attendus, ENC-01), revoir la
  régulation VBR de l'encodeur libre (`src/h265enc/`, `rc.h` : cible = plafond ? QP plancher 25 trop bas pour une scène
  bruitée ?). **Gain :** bande passante et place des enregistrements Frigate.

### 4. Fiabilité Wi-Fi : `ampdu_tx=0` pour toutes les caméras — FAIT (décision du 14/11 16:28, défaut `WIFI_AMPDU_TX=0`, 1a49117)
- `ampdu_tx=0` a supprimé les blocages de la .11 (0 en 8 min contre 1-2 / min). Le défaut `WIFI_AMPDU_TX=0` est décidé et
  en place : `config/boot.conf.dist` (lignes 173-177), lu au démarrage par `v3/autorun-linux66.sh` (lignes 31-41) avant
  l'association Wi-Fi, pour toutes les caméras. `WIFI_AMPDU_TX=1` garde l'agrégation. Rien de plus à décider (vérifié 2026-11-16).

### 5. Temps de démarrage
- **15/11 nuit :** nouveau `cfg-persist` essayé sur la .24 : sauvegarde 10,4 s → 5,4 s. Les 5 s restantes = la boucle par
  fichier (~180 forks : `cmp` / `md5sum` / `cat`) ; à faire : un seul `md5sum` comparé à une liste précalculée.
- **14/11 soir, cause principale trouvée et corrigée :** chaque sauvegarde des réglages en flash bloquait le CPU à 100 %
  ~10 s (lecture des deux emplacements octet par octet, `dd bs=1`), au démarrage et à chaque changement de réglage.
  Lecture par blocs de 4 Kio (0,15 s au lieu de 2,5 s par emplacement, vérifié sur la .24) et compteur de boot-guard
  sauvé en arrière-plan. À vérifier avec la prochaine build (trace de démarrage, `rtsp_launched` visé ~25 s).
- **14/11 soir :** traces par étape ajoutées (`/tmp/boot-trace.txt`, 37 marqueurs sans fork). Étape suivante : lire le
  profil sur les deux caméras avec la prochaine build, puis déplacer ce qui ne sert pas à la première image.
- **Mesures (rc43) :** `autorun_start` 17,6 s, `network_ready` 20,7 s, `rtsp_launched` 32,8-34,9 s, `web_ready` 33,8-35,8 s,
  `boot_complete` 63-78 s. **À faire :** profiler 20,7 → 32,8 s (12 s entre le réseau et le flux : migrations, scripts de
  config, copie de `tc100_rtsp`, attente ISP ?) avec `boot-milestones.sh` à grain plus fin ; lancer la vidéo avant ce qui
  n'est pas nécessaire au flux. **Critère :** `rtsp_launched` < 25 s sans régression.

### 6. Validation de l'existant (pas de l'optimisation, mais nécessaire avant une publication)
- AEC-01 (conversation réelle), RTSP-AUTH-01 / ONVIF-02 verrouillage (mot de passe du propriétaire), UPD-01 (b) (install
  réelle), enregistrement SD + lecture (UI-13), WEB-01 / INST-01 / HRTIMER-01 sur carte SD, onglets du navigateur
  (WEBUI-CACHE-01, WHEP, PRES-01). Voir test-queue.md « State on 2026-11-14 ».

### Ce qui n'est PAS un levier (ne pas y retourner)
- **Fréquence CPU** (analyse Fable en lecture seule, 14/11) : l'horloge CPU est SYSCTRL 0x04, écrite une fois par la ROM
  depuis l'en-tête de la flash (octet 0x2C du dump : `0x410053C8`) avant l'initialisation de la DDR ; ni U-Boot ni le noyau
  3.4.35 d'origine ne la changent (seulement le bit 28, application de la PLL ASIC). Valeur mesurée `0x410013C8` : m 200,
  n 3, od 1, bit 24 (CPU = PLL) et bit 30 (DDR = PLL) : **CPU 400, AHB 200, DDR 400 MHz**. Aucun cpufreq (le
  `mach-ak39/cpufreq.c` des sources OpenIPC `anyka-ak3918ev300-3.4.35` est entièrement en `#if 0`), aucune table de
  tension, aucun maximum documenté : 400 MHz est la seule valeur du fabricant. La DDR suit la même PLL : monter le CPU
  surcadence la DDR d'autant ; le code (désactivé) du fabricant réinitialise la DLL et recalibre la DDR après un
  changement : pas de méthode sûre à chaud. Gain possible +8 % (432) à +20 % (480) sur le calcul seulement (rien pour la
  vidéo matérielle ni les E/S). SYSCTRL 0x08 (branche `overclock`) ne règle que vclk / ASIC. **Décision : abandonné.**
- **Overclock ASIC** (branche `overclock`) : aucun gain mesuré, arrêté le 14/11.

## Validé au 2026-11-14 — sujets clos, ne pas retravailler (rc43 `269a2ec` sur les deux caméras)
Détail et chiffres : test-queue.md « State on 2026-11-14 » et les résultats datés du 14/11 en fin de fichier ; entrées
closes déplacées dans test-queue-archive.md. Ces sujets sont terminés : ne pas les rouvrir sans nouvelle mesure qui les
contredise.
- [x] **3D-NR toujours active, `NR3D=1` par défaut** (décision du propriétaire du 14/11, option A) : 0 dépassement de jour
  et de nuit sur les deux caméras, encore 0 en rc43 après démarrage et après reboot. `auto` et `0` restent acceptés.
  Patch 0017 validé. Les 3895 dépassements de la .11 du 12/11 venaient d'un build antérieur à 0017 : point clos.
- [x] **Jour / nuit méthode d'origine (`vendor`) avec `AWB_DAY_CNT=200000` par défaut** (décision du 14/11) : validé sur la .24
  (soir sous lampe faible, nuit, aube), appliqué sur la .11 ; en rc43 les deux caméras en jour, comptes 0,4-1,0 M. IR-cut
  592 / 593 par défaut de la carte. Le dossier frontier `daynight` est **sans objet** (question tranchée par la mesure).
- [x] **Interface web compatible busybox 1.37 (CI Ubuntu 26.04) et 1.36 (caméra) :** `json_escape` caractère par
  caractère sans `gsub`, `has_ip` de Frigate en recherche littérale, `-` en dernier dans la classe du chemin rapide.
  Tests hôte sur les deux busybox, mawk, gawk ; sur caméra 12 + 17 réponses JSON valides, 6 cas spéciaux valides.
- [x] **WEBUI-CACHE-01 côté caméra** (CGI, cache, jalon `web_ready`) : passé. Reste seulement le contrôle des onglets dans
  le navigateur, par le propriétaire.
- [x] **`reboot-tracker.sh` : raison du reboot + `daynight-last.log` sauvés avant le reboot** : passé sur les deux.
- [x] **Compteurs Wi-Fi / USB en lecture seule (patchs 0020 / 0021) et `wifi-stall-watch.sh`** : branche `wifi-counters`
  fusionnée dans `main` le 14/11 (sans conflit), dans la rc43 ; validés sur les deux caméras. Plus besoin de noyau
  d'essai sur carte SD pour WIFI-STALL-01 (la section du 13/11 ci-dessous, point 1, est **close**).
- [x] **Tests instables de la CI** (supervisord, mqttd, wq_now / route, retour audio « un seul à la fois ») : corrigés,
  CI verte sur `5798699` et `269a2ec`.
- [x] **Mise à jour web** (UPD-01 partie a) : rc41 -> rc42 -> rc43 par la page sur les deux caméras, config et clé SSH
  conservées.

### Trouvailles du 14/11 après-midi sur la .11 (build `overclock` 4f43f3e ; détail dans test-queue.md)
- [x] **WIFI-STALL-01 : cause trouvée — `ampdu_tx=0` décidé pour la .11 (14/11 14:42), appliqué à chaud + `WIFI_AMPDU_TX=0` dans son boot.conf ; le réglage de démarrage est sur `main` (défaut 0 pour toutes les caméras, voir la section 4).** `ampdu_tx=0` (patch 0023) → **0 blocage en 8 min** (max 0,2 s) ; retour à `Y` → 6
  blocages en 5,7 min (jusqu'à 4,8 s). Les sessions BlockAck d'émission de la caméra sont la cause. **À décider par le
  propriétaire :** `ampdu_tx=0` par défaut : décidé et écrit (section 4, `config/boot.conf.dist`).
- [x] **OVERCLOCK-01 : abandonné (décision du propriétaire du 14/11 14:52, « aucun gain réel = inutile ») ; campagne arrêtée sur la .11 (480 MHz, `OVERCLOCK_AUTO=0`). Ne pas reprendre sans un gain mesuré.** Constat : le cœur ARM n'est pas accéléré. SYSCTRL 0x08 règle le domaine vclk / ASIC (120 → 127,5 MHz) ; la
  PLL CPU (0x04 = 0x410013C8 = 400 MHz) ne bouge pas : boucle CPU identique à la .24, encodeur -1 %. La campagne augmente
  le risque côté périphériques sans gain mesuré, et `bogomips_now` ne peut rien voir (étalonné avant l'initcall). À revoir
  avant de poursuivre : nommer correctement la PLL dans 0001 et `overclock-step`, mesurer un vrai gain (enc_ms, ISP) ou
  étudier la PLL CPU (0x04) avec le code d'origine.
- [ ] **Balance des blancs de la .11 : cause trouvée (14/11 13:53 UTC).** Même avec notre boucle coupée (`awb.off`), l'AWB
  interne de l'ISP saute de région d'illuminant toutes les ~2 s (9, 7, 6, 4, 3, 2, 1) : éclairage mixte à la frontière de
  deux températures de couleur ; la .24 reste sur la région 0. Notre boucle ne faisait que poursuivre ces sauts. À faire :
  hystérésis ou ralentissement de l'AWB de l'ISP (vitesse / plage stable / poids des régions, fichier de tuning ou
  `AK_ISP_SET_AWB`), ou figer l'AWB de l'ISP une fois stable et laisser notre boucle corriger finement. Vérifier d'abord
  la .11 avec AWB-03.
- [x] **AWB-03 (14/11, e0e2672) : attente 2 s après un changement, moyenne sur 2 s, demi-pas. Essayé sur la .11 (binaire en RAM) : 2 fois moins de changements de gains (14,4 / min contre 30), gains 4 à 8 fois plus stables une fois convergé. Peut partir dans la prochaine rc ; le reste du pompage vient de l'AWB de l'ISP (point ci-dessus).** Constat d'origine — **AWB-02 : la boucle oscille encore sur la .11** (erreur u/v qui change de signe presque à chaque mesure, gains
  modifiés 20 fois en 40 s) : pas proportionnel trop fort pour le retard d'une mesure de l'ISP ; diviser le pas ou
  n'agir qu'une mesure sur deux, puis revérifier.
- [x] **MQTT / Home Assistant mis à niveau (`[mqtt]`, 14/11) — à valider sur caméra (`MQTT-HA-01` dans `test-queue.md`) :**
  correctif de `handle_command_payload()` dans `scripts/mqtt-bridge.sh` (la commande `privacy` manquait dans le `case "$cmd"`),
  réactivation du sélecteur `isp_power_hz` (`unchanged`/`50`/`60`/`auto`), et ajout des trois interrupteurs HA
  `local_recording`, `flip` et `mirror` (avec `rec_local_on`, `flip_on`, `mirror_on` dans `/health` et parité complète
  entre `scripts/mqtt-bridge.sh` et `src/mqttd/mqttd.c`).
- [x] **Optimisations logicielles (`[opt]`, 14/11) — micro au repos, zéro fork MQTT/présence, correctif impulsion reset hrtimer et nettoyage (`IDLE-MIC-01` / `HRTIMER-01` dans `test-queue.md`) :**
  `aud_pump()` (`src/tc100rtsp/tc100_rtsp.c`) saute `access("/tmp/speaker-play.lock")` et `adsp_sample()`/`aud_aec_sample()` quand seule la détection sonore utilise le micro (et réinitialise l'état DSP/AEC à la reprise), `mqtt-bridge.sh` / `presence-mode.sh` suppriment les sous-coquilles sur le chemin périodique (`publish_health`, `build_diag_payload`, `presence_current`), le patch `0008` passe `venc_soft_reset()` à `usleep_range(1000, 2000)` (1–2 ms sous `HIGH_RES_TIMERS`), et les fonctions mortes inutilisées sont retirées. (`ENC-01` déjà actif et en observation ; l'AWB interne ISP est laissé de côté comme demandé.)

### Corrigé dans la nuit du 15/11
- [x] **Clés supprimées de daynight.conf qui gardaient leur valeur** jusqu'au redémarrage du processus (supervisord C et
  script shell) : chaque lecture repart des valeurs par défaut. Vu en vrai : `IR_LED_MAX_ON=120` d'un test restait actif.
- [x] **Petit :** bascule en jour dans le noir 20 s après un redémarrage du serveur vidéo. Doublon de l'entrée « Fausse
  bascule en jour » ci-dessus (`AWB_RESTART_IGNORE=30`, POLISH-01) : fait, à ne pas rouvrir.

- [x] **Petit (vu le 15/11 en test RAM) : deuxième `tc100_rtsp` et cœur de l'encodeur.** Fait : `fe_hw_init` est appelé
  après `VIDIOC_REQBUFS` (`src/tc100rtsp/tc100_rtsp.c`, POLISH-01, section C ci-dessus). Doublon fermé, à ne pas rouvrir.


---
Les sections historiques antérieures au 2026-11-15 ont été archivées dans `archive/a-faire-implementeur-history.md` (retiré du dépôt le 07/12 par `882a7a69` ; dans l'historique git, `git show 882a7a69^:docs/linux-port/archive/a-faire-implementeur-history.md`).
