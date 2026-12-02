# Liste de l'implémenteur — état courant au 2026-11-29 (3.2.1 → 3.2.2 en préparation sur main)

**État 29/11 :** `main` porte 3.2.1 ainsi que les consolidations en vue d'une release unique `v3.2.2` : mode essai SD flexible + liste NOR 8 Mio étendue + rapport enrichi `sd-trial-report.txt` pour les issues #17/#18, `stock-hook.sh` raccourci sous 256 caractères (`AUDIT-1116-FLASHBOOT`), preuve T1 E6 vérifiée sur les deux caméras et câblée en opt-in (`RTSP_QP_SKIP=0`), plus les validations terrain (`recette.sh` 26 PASS / 0 FAIL, `NATIVE-02`, `SECRET-MODES`, `MQTT-ADMIN`, `PRES-01`, Push-to-Talk HTTPS). Le propriétaire a demandé de couper `v3.2.2` le 29/11 sans attendre les retours des issues #17 / #18 (support `anyka8` ajouté en `eed3095`, essai SD seulement) ni l'essai nocturne de `RTSP_QP_SKIP=1` (resté désactivé par défaut) : ces deux points restent à suivre après la release.

## Travail sans caméra, tests en cours (30/11, demande du propriétaire)

**Tests sur caméra en cours jusqu'au 01/12 vers 08:30 (Paris) : ne pas toucher aux caméras d'ici là.** Pas de
redémarrage, pas de mise à jour, pas de changement de réglages. Un relevé en RAM (`/tmp/awbwatch.sh`) tourne sur les deux
caméras pour AWB-NIGHT et serait perdu au redémarrage. IPCAM1 a `WIFI_RESCUE=1` pour WIFI-RESCUE-GW jusqu'au relevé de
12:20 (remis ensuite à `0`, son réglage habituel). Les deux caméras restent en 3.2.1 ; la mise à jour en 3.2.2 se fera
après ces tests, puis T1-QP-SKIP (`RTSP_QP_SKIP=1` sur IPCAM2), qui demande le `tc100_rtsp` de 3.2.2. Les entrées
WIFI-RESCUE-GW, AWB-NIGHT et T1-QP-SKIP de `test-queue.md` seront complétées par le testeur : `git pull --rebase` avant
de pousser.

Tout peut aller sur `main` dès maintenant (les caméras ne prennent rien de `main` sans mise à jour). Si des corrections
sont prêtes avant la mise à jour des caméras, elles peuvent former une 3.2.3.

- [ ] **W1-PRIVFILL, le mode privé divise la cadence par deux (priorité) — corrigé sur `DEV` le 01/12, à tester sur caméra (masque ISP plein cadre, `RTSP_PRIVISP=0` pour revenir au remplissage CPU ; détail dans `test-queue.md` W1-PRIVFILL).** Banc du 30/11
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
- [ ] **dmesg `ak_isp_set_isp_capturing:4603 warning: request irq set isp pause fail` — corrigé sur `DEV` le 01/12 (patch `0027`), à tester sur carte SD (`test-queue.md` ISP-PAUSE).** Cause : `stop_streaming` coupe l'interruption de l'ISP puis demande à cette même interruption de mettre l'ISP en pause et l'attend 100 ms ; elle ne peut pas venir, le pilote coupe ensuite l'ISP lui-même. Sans conséquence sur l'image, mais 100 ms perdues à chaque arrêt. Le patch coupe l'ISP tout de suite (mêmes registres) ; `ak39_vi.pause_wait=1` remet l'ancienne attente. Constat d'origine : 23 fois sur IPCAM1 et 26 sur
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
- [ ] **F2. Point d'accès de secours sans `hostapd` (-245 Ko) — fait sur `DEV` le 01/12, à tester sur carte SD (`test-queue.md` WIFI-RESCUE-F2).** `wifi-rescue.sh` lance `wpa_supplicant` en point d'accès (`mode=2`) ; si le point d'accès n'est pas monté en 8 s, `hostapd` prend le relais ; `WIFI_RESCUE_HOSTAPD=1` force `hostapd`. `hostapd` reste dans l'image jusqu'à l'essai sur les deux caméras, puis la release suivante l'enlève. Texte d'origine : `wpa_supplicant` (déjà dans l'initramfs) sait faire
  point d'accès (`mode=2`) avec `BR2_PACKAGE_WPA_SUPPLICANT_AP_SUPPORT=y` (coût RAM à mesurer, quelques dizaines de Ko).
  Appelants à adapter : `scripts/wifi-rescue.sh`, `wifi-try.sh`, `net-guard.sh`, `v3/linux66-sd/wifi-apply`,
  `v3/autorun-linux66.sh`. Test : WIFI-RESCUE sur les deux caméras (le point d'accès doit fonctionner sur `rtl8xxxu`
  comme avec `hostapd`).
- [ ] **F3 (code livré le 01/12 sur `DEV`, `curl` encore dans l'image ; essai caméra `FETCH-01` à faire). Remplacer `curl` + `libcurl` + `libz` + `libatomic` (-310 Ko environ).** mbedTLS est déjà présent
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
- [ ] **F4. Remplacer `libasound` + `aplay` / `arecord` / `amixer` et `ext/share/alsa` (-230 Ko environ).**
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
- [ ] **F5. Bundle de certificats (-100 Ko au plus) : décision du propriétaire.** Le bundle Mozilla complet sert les
  webhooks et serveurs choisis par l'utilisateur. Option : un bundle réduit (Telegram, GitHub, ntfy, Let's Encrypt,
  grandes AC) plus un bundle personnel dans `/mnt/config`. Ne rien faire sans accord.
- [ ] **F6. Nouveau découpage : `stack` 3,75 Mo, `vendor` 128 Kio (+896 Kio pour `stack`, +32 %).** Conçu le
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

Rapport : [audit-2026-11-24-optim.md](audit-2026-11-24-optim.md) (lecture seule, rien n'est encore corrigé). Ordre proposé :

« Après la 3.0.2 : retirer les gardes mémoire du noyau (`ak39_vi.guard`, garde du venc), chasse aux DMA errants close ; un changement noyau à lui seul, noyau SD d'abord (décision du propriétaire 25/11). »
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
  `W1-PRIVFILL`) : un `memset` par ligne.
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
- [ ] Patch 0003 (hôte USB) : un unlink d'URB actif attend une IRQ, `endpoint_disable` n'a pas de verrou, l'ep0 passe par
  l'index -1. **Corrigé par le patch 0024** (`[usb0003]`, interrupteur `otg_hs.unlink_wait_irq=1` pour revenir à
  l'ancien unlink), compilé mais jamais exécuté : reste le test caméra **AUDIT-1116-USB** de `test-queue.md` (le Wi-Fi
  en dépend, noyau SD d'abord). Non traités : le `BUG()` du timer de reprise et le code DMA mort.
  Reporté après le test caméra du 0024 : dans `done()`, vérifier RXPKTRDY / TXPKTRDY avant de traiter une IRQ (IRQ
  périmée d'un paquet arrêté), puis relancer l'URB suivant de l'endpoint après un unlink de l'URB actif.
- [ ] Encodeur (patch 0008, `ak39_venc_wait_irq`) : après un délai dépassé de 2 s, un signal pendant l'attente ou
  la dernière fermeture (`kill -TERM` de `tc100_rtsp` : le cas le plus fréquent), une IRQ tardive est mémorisée
  (masquage paresseux, contrôleur sans `IRQ_LEVEL`) et rejouée au prochain `enable_irq` : `AKUIO_WAIT_IRQ` peut
  rendre 0 sans image encodée, et libakuio rend alors le résultat 0 (état de fin vide), pris pour une réussite.
  Défaut ancien (relecture Fable du 2026-11-16). **Corrigé par le patch 0025** (`[venc-irq]`) : `IRQ_DISABLE_UNLAZY`
  sur la ligne (désarmée = masquée au contrôleur, rien n'est mémorisé ; la ligne est un niveau, aucune IRQ ne se
  perd), interrupteur `ak39_venc.irq_unlazy=0` (0644) pour revenir au masquage paresseux. Jamais exécuté : reste le
  test caméra **AUDIT-1116-VENCIRQ** de `test-queue.md` (noyau SD d'abord). Non traité, plus large : marquer
  `IRQ_LEVEL` toutes les lignes du contrôleur (patch 0001), qui change le comportement de tous les pilotes.
- [ ] I2C (patch 0005) : après un `-ETIMEDOUT` le contrôleur n'est pas remis à zéro avant le message suivant.
  Mineur (10 ms suffisent largement à environ 117 kHz). **Corrigé sur `DEV` le 01/12 (patch `0028`)** : après un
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
Les sections historiques antérieures au 2026-11-15 ont été archivées dans [archive/a-faire-implementeur-history.md](archive/a-faire-implementeur-history.md).
