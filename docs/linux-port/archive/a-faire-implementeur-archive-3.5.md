> Archive du 2026-12-24 : la liste de l'implémenteur telle qu'elle était pendant le cycle 3.5.0 et les premières rc de la 3.5.1
> (relais du 09/12 au 24/12, feuille de route 3.5.0, pistes P36, refactoring). La liste à jour :
> [../a-faire-implementeur.md](../a-faire-implementeur.md).

# Liste de l'implémenteur — état courant au 2026-12-24 (`main` : `v3.5.0`, paquet signé absent de la release ; `DEV` : `3.5.1-rc4`, en flash sur IPCAM1)

## Relais du 24/12 à 16 h 20 (à lire en premier)

- **Demande du propriétaire (14 h 56) : les Wi-Fi multiples entrent dans la 3.5.1** (et non la 3.6.0). Branche fusionnée dans `DEV`.
- `MULTI-WIFI` : liste des réseaux dans Réglages > Réseau, bascule, retour automatique au principal, adresse renouvelée si la box ne répond pas.
- **3.5.1-rc4 signée, en flash sur IPCAM1** : recette 46/0/48, 2/2 redémarrages silencieux, bascules réelles entre deux bornes en 1 à 2 s.
- **Reste :** borne débranchée pour de vrai (propriétaire), marche longue, IPCAM2 (3.5.0-rc13, accord à demander), notes de version 3.5.1.
- Mémoire : pas de fuite avec le temps (`MEM-STEPS`), une baisse unique à l'usage de la page web.

## Relais du 23/12 à 11 h 30

- **Feu vert du propriétaire (9 h 59) : CI, net-guard, AWB désactivé par défaut, essai silencieux sur IPCAM1, puis 3.5.1.**
- `NETGUARD-PEERS` : une box qui ignore les pings n'est plus une coupure (120 fausses alertes en 23 h le 22/12). Même
  contrôle dans `wifi-rescue`. Retour en arrière : `NET_GUARD_PEERS=0`.
- `AWB-06-08` : désactivé par défaut (`RTSP_AWB_RATIO=1`, `RTSP_AWB_MAX=340` pour l'activer) : nos caméras sont hors des bornes.
- **3.5.1-rc1 signée, en flash sur IPCAM1** : recette 45/0/49 sur carte, 3/3 redémarrages silencieux. IPCAM2 reste en 3.5.0-rc13.
- **Conseil donné au propriétaire : ne pas signer la 3.5.0** (puce réinitialisée à 5 min + fausses coupures) ; publier la 3.5.1.
- **Reste :** marche longue d'IPCAM1, IPCAM2 (accord à demander), notes de version 3.5.1, paliers de mémoire (`MEM-STEPS`).

## Relais du 13/12 à 9 h 30

- **Relevé du matin (sans redémarrage ni son), les deux caméras en rc13 en flash, ~19 h de marche :** mémoire stable
  (IPCAM1 11,6-12,2 Mo, IPCAM2 14,3 Mo), un seul bloc noyau de 512 Ko pris sur IPCAM1 vers 18 h, vidéo sans
  incident (une seule instance depuis le démarrage, 0 image ratée), dmesg propre. Deux coupures Wi-Fi d'une minute
  le 12/12 vers 15 h 43 (les deux caméras à la même minute : côté box) et 15 h 55 (IPCAM1), revenues seules.
- **3.5.0 :** CI et construction vertes sur `main` (`e0a66d72`) ; le tag `v3.5.0` doit être poussé par le
  propriétaire (refusé depuis l'environnement de l'agent), puis `sh scripts/sign-release.sh v3.5.0`.

## Relais du 12/12 à 15 h 30 (à lire en premier)

- **Demande du propriétaire (15 h 06) : « publie la 3.5.0 public, fais une release note ».**
- `NETGUARD-REPROBE5` essayé sur IPCAM1 (route par défaut retirée) : puce réinitialisée à 303 s, réseau revenu à
  362 s, sans redémarrage. Il entre dans la 3.5.0.
- **3.5.0 = rc13 + `NETGUARD-REPROBE5`** : VERSION `3.5.0`, section CHANGELOG `[3.5.0]`, notes de version
  (`v3/install/RELEASE-NOTES.md`, bandeau « pré-version » retiré, liens vers `main`), README (version actuelle 3.5.0).
  `main` avancé sur `DEV` (avance rapide, `DEV` gardée), tag `v3.5.0` : la CI publie la release avec le paquet non
  signé, puis signature par `scripts/sign-release.sh v3.5.0` sur le Mac du propriétaire.

## Relais du 12/12 à 14 h 15 (à lire en premier)

- **Accord du propriétaire (13 h 57) : « Oui pour tout, flash IPCAM2 sans sd ».**
- **IPCAM2 flashée en 3.5.0-rc13 signée, sans carte** : avant, son de démarrage coupé (`BOOT_SOUND=0`, sauvé) et
  copie complète des 9 partitions de sa flash sur le Mac du propriétaire (le seul chemin de retour sans carte). Paquet
  en RAM (`/tmp/rc13`), `check` ok signé `b0b2065e`, `UPDATE66_NOBACKUP=1 update66.sh apply`. Réglages conservés.
  Recette 44/0/50, 5/5 redémarrages silencieux, TLS 1.3, flux H.265 1080p 25 i/s + son. Les deux caméras sont en rc13.
- **Wi-Fi : la réinitialisation de la puce passe à 5 min** (`NETGUARD-REPROBE5`, `scripts/net-guard.sh`, réglage
  `NET_GUARD_REPROBE_MIN`, 8 = comportement d'avant). Tests hôte OK ; essai caméra à faire avec la prochaine rc.
- **Prochaine rc (rc14)** : `NETGUARD-REPROBE5` seul pour l'instant. Pas de numéro tant que le propriétaire ne le demande pas.
- Relevé mémoire programmé le 13/12 à 9 h 03 sur IPCAM1 (rc13 en flash), sans redémarrage ni son.

## Relais du 12/12 à 13 h 30 (à lire en premier)

- **Code rc13 (`3f2f1dc7` + test `768e8d09`) essayé sur IPCAM1 depuis la carte SD** : recette 43/0/51, 5/5 redémarrages
  silencieux, TLS 1.3 négocié (ChaCha20 / AES-128-GCM), TLS 1.2 toujours accepté, TLS 1.0/1.1 refusés par la caméra,
  reprise de session OK en 1.3 et 1.2, retour à TLS 1.2 vérifié avec `HTTPSD_TLS13=0`.
- **Fait à 13 h 30 :** VERSION `3.5.0-rc13` + section CHANGELOG ; interrupteur `HTTPS_TLS13` (boot.conf, 0 = TLS 1.2
  seul) lu par `controlscripts/https-server`. Ensuite : construction, essai SD de l'interrupteur, signature, flash IPCAM1.
- **Fait à 15 h : 3.5.0-rc13 signée et flashée sur IPCAM1** : interrupteur vérifié, recette 40/3/51 (les 3 échecs = un
  seul arrêt de la vidéo bloqué au premier cycle, juste après une coupure Wi-Fi de 10 min), 10/10 redémarrages
  silencieux. **À surveiller :** (1) coupure Wi-Fi de 10 min après le redémarrage du flash, réparée par la
  réinitialisation de la puce (proposition : la faire à 5 min au lieu de 8, décision du propriétaire) ; (2) l'arrêt
  bloqué de tc100_rtsp. Installer depuis `/mnt/sd` (pas `/tmp/sdc`). IPCAM2 : flash direct en attente de l'accord.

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
  ([upgrade-3.5/wireguard.md](../upgrade-3.5/wireguard.md) : intégré +25 Ko, tient sous `0x1ce000` ; en module, non ;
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

Source : [lts-maintenance.md](../lts-maintenance.md) § 3. État vérifié dans le code de `DEV` le 07/12. Tout se fait sur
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
- [ ] **R2. Mbed TLS 4.1 LTS (avant mars 2027, fin de 3.6 LTS) — étude faite le 07/12 ([upgrade-3.5/mbedtls4.md](../upgrade-3.5/mbedtls4.md)), décisions du propriétaire du 07/12 : 4.1.x LTS, `curl` retiré en 3.5.0, pas de 3.6.8 sur `main` en attendant, tout sur `DEV`.** Porter `tc100-httpsd`, `tc100-whep`,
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
  Plan : [upgrade-3.5/r3-clips-failover-ota.md](../upgrade-3.5/r3-clips-failover-ota.md) (c).
- **Clips vidéo dans les notifications :** sous-flux H.264 seul ; Telegram et Home Assistant / webhook (pas ntfy) ; un clip
  par minute au plus. Plan : même document (a).
- **Enregistrement de secours :** pas d'envoi vers un NAS pour l'instant (l'entité Home Assistant suffit).
- **Wi-Fi par QR code :** à faire ; le même appui de 3 s que le point d'accès de secours ouvre une fenêtre QR de 60 s, plus
  une fenêtre au démarrage d'une caméra non configurée ; réseaux ouverts et WPA3 seul refusés en v1 ; notification quand un
  QR remplace un réseau qui marchait. Plan : [upgrade-3.5/qr-wifi.md](../upgrade-3.5/qr-wifi.md).
- **Git :** les deux commits du 30/11 avec l'adresse personnelle seront réécrits (main et DEV, push forcé), une fois toutes
  les branches de travail fusionnées. Les en-têtes `From:` des patches noyau sont déjà tous `morgeek`.

- [ ] **R4. Noyau 6.18 LTS (décisions du propriétaire du 07/12, étude [upgrade-3.5/kernel-lts.md](../upgrade-3.5/kernel-lts.md)) :**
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
  `sh scripts/sign-release.sh v3.5.0-rc2`, détail dans [upgrade-3.2/sign.md](../upgrade-3.2/sign.md) étape 3) Signature des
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
  - Étude faite le 09/12 : [upgrade-3.5/wireguard.md](../upgrade-3.5/wireguard.md) (intégré `=y` : +25 Ko, tient sous `0x1ce000` ; en module : ne tient pas, +232 Ko ; `wg` : 21 Ko xz).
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


---

> Les anciens audits clos (2026-11-14 au 2026-12-03, cycles 3.0–3.4) ont été déplacés dans [a-faire-implementeur-archive-3.4.md](a-faire-implementeur-archive-3.4.md) pour garder cette liste lisible.
