# Liste de l'implémenteur — état courant au 2026-11-15 (3.0.1)

Les sections datées qui suivent sont des notes historiques des RC précédentes ; leurs cases non cochées ne forment pas
à elles seules le backlog courant. L'état terrain ci-dessous et les entrées les plus récentes de `test-queue.md` font
foi. La liste d'origine date de rc25 ; les audits des 3, 4 et 6 novembre sont des instantanés, pas des listes de tâches
à jour.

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

### B. Polissage visible
- [ ] **Image de nuit (ISP) :** réduction de bruit par niveau de gain (NR1 / NR2, niveaux 512-1024 et au-delà) et netteté
  sous IR, dans le fichier de réglage (`isp_tune.conf` / `DENOISE=`, attention HW-09 : ajouter la ligne si elle manque).
  Mesure : instantanés de nuit avant / après au même endroit, `STAT bytes` (un bruit plus faible = aussi moins de
  débit). Attendu : moins de fourmillement, visages un peu plus lisibles ; pas de miracle.
- [ ] **Couleurs justes dès l'allumage (AWB-05) :** démarrer le mode manuel depuis les gains sauvegardés (`white balance:
  starting from saved gains rex / bex`) quand ils sont récents et du même mode jour / nuit, au lieu de 10 s d'automatique
  de l'ISP (`AWB_MANUAL_AFTER`, `awb_manual_start` dans `tc100_rtsp.c`) ; garder les 10 s si aucun gain valable.
- [ ] **Fausse bascule en jour après un redémarrage vidéo :** ignorer les compteurs AWB ~30 s après le départ de la vidéo
  (pic des compteurs au redémarrage de l'ISP ; supervisord C et `auto-night-daemon.sh`). Doublon de l'entrée de la
  nuit du 15/11 plus bas : une seule correction.
- [ ] **Bascules jour / nuit à l'aube et au crépuscule :** relire `daynight.log` sur plusieurs jours des deux caméras ;
  si un aller-retour apparaît quand la lumière hésite, élargir l'hystérésis ou le `MIN_SWITCH` (sans toucher aux défauts
  validés si aucun aller-retour n'est vu).
- [ ] **Interface web :** passer en C dans `httpfront` (comme NATIVE-02, `src/httpfront/poll.h`) les dernières lectures
  encore servies par un CGI shell sur l'onglet Réglages (`fullconfig`, `state.cgi` hors `daynight`). Gain : quelques
  dixièmes de seconde par page. Même JSON octet pour octet, tests à deux arbres comme `test_httpfront_poll.py`.

### C. Polissage invisible (robustesse, ressources)
- [ ] **Sauvegarde des réglages 5,4 s → ~1 s (`cfg-persist`) :** la boucle par fichier (~180 forks `cmp` / `md5sum` /
  `cat`) remplacée par un seul `md5sum` sur tous les fichiers, comparé à la liste de la dernière sauvegarde.
- [ ] **Une deuxième instance de `tc100_rtsp` ne touche pas au cœur de l'encodeur** avant d'avoir la capture
  (`fe_hw_init` dans `fe_init` avant `REQBUFS`) : vu le 15/11, le watchdog de service relançait le binaire d'origine
  pendant un test en RAM, chaque essai faisait perdre une image à l'instance en marche. Ouvrir la capture (ou un verrou
  `/var/run`) avant la remise à zéro.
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
- **14/11 soir : `daynight` (5 s) et `hw_state` (2 s) faits** (`src/httpfront/poll.h`, NATIVE-02, fusion 649e993) : JSON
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
  (`scripts/ircut-reassert.sh`, `IRCUT_REASSERT_MIN`, b653072). Reste : vérifier sur la .11 avec une build qui contient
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
  une caméra, `test-queue.md` ENC-02 (interrupteurs `RTSP_FE_FPS=0`; tampon sous-flux 128 Ko en option `RTSP_FE_SUBBUF=1`, 57 Ko vendeur par défaut). Reste le 4 (T1, banc).
  **15/11 matin, .24 (fusionné sur main, b2f734a) :** ligne R1 correcte, IDR 71-74 Ko toutes les 2,5 s la nuit, 0 échec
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

### 4. Fiabilité Wi-Fi : `ampdu_tx=0` pour toutes les caméras — FAIT (décision du 14/11 16:28, défaut `WIFI_AMPDU_TX=0`, b653072)
- `ampdu_tx=0` a supprimé les blocages de la .11 (0 en 8 min contre 1-2 / min). Le réglage `WIFI_AMPDU_TX` existe
  (défaut 1). **À décider par le propriétaire** après quelques jours sur la .11 : défaut 0 pour toutes (le flux n'a pas
  besoin de l'agrégation), avec migration. La .11 doit recevoir une build qui lit `WIFI_AMPDU_TX` au démarrage
  (aujourd'hui appliqué à chaud seulement).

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

## Validé au 2026-11-14 — sujets clos, ne pas retravailler (rc43 `495609d` sur les deux caméras)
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
  CI verte sur `bf84a38` et `495609d`.
- [x] **Mise à jour web** (UPD-01 partie a) : rc41 -> rc42 -> rc43 par la page sur les deux caméras, config et clé SSH
  conservées.

### Trouvailles du 14/11 après-midi sur la .11 (build `overclock` 4f43f3e ; détail dans test-queue.md)
- [x] **WIFI-STALL-01 : cause trouvée — `ampdu_tx=0` décidé pour la .11 (14/11 14:42), appliqué à chaud + `WIFI_AMPDU_TX=0` dans son boot.conf ; le réglage de démarrage est sur `main` (défaut 1 pour les autres).** `ampdu_tx=0` (patch 0023) → **0 blocage en 8 min** (max 0,2 s) ; retour à `Y` → 6
  blocages en 5,7 min (jusqu'à 4,8 s). Les sessions BlockAck d'émission de la caméra sont la cause. **À décider par le
  propriétaire :** `ampdu_tx=0` par défaut (réglage boot.conf appliqué avant l'association Wi-Fi) ; ensuite seulement,
  l'implémenteur l'écrit, avec migration.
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
- [x] **AWB-03 (14/11, 4a41b70) : attente 2 s après un changement, moyenne sur 2 s, demi-pas. Essayé sur la .11 (binaire en RAM) : 2 fois moins de changements de gains (14,4 / min contre 30), gains 4 à 8 fois plus stables une fois convergé. Peut partir dans la prochaine rc ; le reste du pompage vient de l'AWB de l'ISP (point ci-dessus).** Constat d'origine — **AWB-02 : la boucle oscille encore sur la .11** (erreur u/v qui change de signe presque à chaque mesure, gains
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
- [ ] **Petit :** bascule en jour dans le noir 20 s après un redémarrage du serveur vidéo (pic des compteurs AWB au
  redémarrage de l'ISP) ; ignorer les compteurs AWB ~30 s après le départ de la vidéo.

- [ ] **Petit (vu le 15/11 en test RAM) :** un deuxième `tc100_rtsp` qui démarre pendant qu'un autre tourne remet le cœur
  de l'encodeur à zéro (`fe_hw_init` dans `fe_init`) avant de trouver la capture occupée (`REQBUFS: Resource busy`) :
  l'autre perd une image (AKUIO_WAIT_IRQ). Ouvrir la capture (ou un verrou) avant `fe_hw_init`. Sans effet en usage
  normal (une seule instance), mais le watchdog de service peut en lancer une.

### Encore ouvert au 2026-11-14 (par ordre de valeur)
1. **WIFI-STALL-01 (.11), mis à jour le 14/11 après-midi :** essais sans le propriétaire (test-queue « Wi-Fi trials on
   the .11 ») : **`ampdu_rx=0` retire ~60 % des blocages** (0,8 et 0,6 / min contre 2,2 / 1,8 / 1,7), `tx_atten=12` ne
   change rien. Les patchs **0022** (contrôleur USB, plus de lecture de l'URB après la restitution) et **0023**
   (`ampdu_tx` + compteurs BlockAck) sont sur `main` (e493821), compilés par la CI ; à essayer sur la .11 avec une nouvelle
   build (`wifi-try.sh ampdu_tx=0 600`). **Décision du propriétaire :** `ampdu_rx=0` par défaut sur la .11 (ou pour
   toutes) en attendant ? Historique : les compteurs montrent le chemin USB au repos pendant les blocages (hypothèse « URB coincées
   dans le contrôleur » réfutée). Analyse Fable du 14/11 ([réponse](frontier/wifi-stall-2026-11-14-reponse.md)) : trou dans
   le tampon de réordonnancement de la box après une perte silencieuse en A-MPDU, ou poignée de main ADDBA. **Proposé,
   en attente de l'accord du propriétaire :** patch 0022 = interrupteur `ampdu_tx` (0644, défaut Y, coupe
   `ieee80211_start_tx_ba_session()` dans `rtl8xxxu_tx()`) + compteurs 0444 `ba_tx_start/oper/stop`,
   `tx_qos_data/tx_other` ; `wifi-try.sh ampdu_tx=0`. Le test à deux pings sur deux TID depuis le Mac n'est pas concluant
   (marquage TOS perdu sur le chemin de la VM).
2. **Patch 0003, `finish_request_epx` :** **[Implémenté le 14/11 : patch `0022` sur `main`, `e493821`, compilé en CI]** ; à essayer sur
   caméra avec la prochaine build.
3. AWB-01 étape 3 (propriétaire : papier blanc, lampe à incandescence) ; **AWB-02** (contrôle fin d'oscillation ci-dessous) ;
   UPD-01 (b) ; WIFI-TRY-01 / WIFI-TXATTEN / WIFI-RXAGG sur une caméra ; mesures ENC-01 et AEC-01 ; HW-09 la nuit ; HRTIMER-01
   (noyau sur carte SD seulement).
4. **Pompage / oscillation de teinte AWB (`tc100_rtsp`, constaté sur `.11` et `.24` le 2026-11-14) — [Implémenté dans `tc100_rtsp.c` le 14/11, à valider sur caméra (`AWB-02`)] :**
   - **Mesure terrain (2026-11-14, propriétaire) :** légers changements réguliers de teinte sur les deux caméras. Avec
     `touch /mnt/config/awb.off` (`rex=256 bex=256`, boucle `tc100_rtsp` coupée), l'image prend un voile vert mais reste
     **100 % fixe** (prouve que le capteur et l'ISP noyau ne dérivent pas seuls). Avec `rm -f /mnt/config/awb.off`, les
     relevés `/tmp/cam_awb` convergent vers `rex=256 bex=556 u=1 v=-1` (juste au bord de la zone morte `-1..+1`, `ct 0/1`).
   - **Causes dans le code :**
     1. `src/tc100rtsp/tc100_rtsp.c` (`post_awb_sample()`, l. 1281-1295) : troncature entière asymétrique
        `(int)(su / n) - 128` / `(int)(sv / n) - 128` (`126,99` donne `tv = -2` dès `-1,01` d'écart) et **aucune
        hystérésis** entre l'arrêt (`|tu|, |tv| <= 1`) et la reprise (`|tu|, |tv| >= 2`).
     2. `patches/kernel-6.6/series/0006-*.patch` (`ak_isp_awb_work`, l. 6975-6980, et `_calc_wb_step`, l. 6646-6698) :
        le noyau ignore `abs(wb_gain - target_gain) <= 5` puis rampe sur `auto_wb_step * 2` images (~1 à 2 s). Dès
        qu'un bruit de 0,01 fait passer `u`/`v` à `±2`, `post_awb_sample()` (0,5 s) empile plusieurs ajustements sans
        effet visible avant de franchir le seuil `> 5` du noyau, qui applique alors d'un coup un saut `>= 6` (~2,5 % de
        gain) et repousse la teinte de l'autre côté.
     3. Observation annexe sur la zone DMA ISP (`0006`, l. 6450-6451, 7077, 16907) : `MD_stat[24][32]` fait `24 * 32`
        demi-mots = `384` mots (`256 + 128`, mots `771..1154`), donc le bloc lu quand `awb_live=0` (`word 1032`, `128`
        mots avant les vraies stats AWB à `word 1160`) recouvre les lignes `16..21` de `MD_stat`.
   - **Correctif implémenté dans `src/tc100rtsp/tc100_rtsp.c` (`post_awb_sample()`) :**
     - Arrondi symétrique autour de 128 (`(su + n / 2) / n - 128` et `(sv + n / 2) / n - 128`) ;
     - Hystérésis après stabilisation (`settled >= 6`) : `ex_r`/`ex_b` verrouillés tant que `|tu| <= 3 && |tv| <= 3`,
       réveil uniquement si `|tu| >= 4 || |tv| >= 4` (ou après saut de luminance `|my - prev_y| > 25`), et pas unitaire
       `±1` près de zéro (`|tu|, |tv| <= 3`) pour éviter l'empilement contre le seuil `> 5` du noyau ;
     - Test unitaire C compilé ajouté dans `tests/test_tc100rtsp.py` (`test_awb_hysteresis_and_symmetric_rounding`).

## Noyau d'essai Wi-Fi et défaut du patch 0003 (2026-11-13 après-midi, coordinateur)

1. **[Clos le 14/11 : fusionné dans `main`, rc43, validé sur les deux caméras.]** **Noyau d'essai `wifi-counters` (branche poussée, jamais fusionnée telle quelle sur `main`).** Patchs `0020`
   (compteurs `0444` de `rtl8xxxu` : URB d'émission libres et minimum, arrêts / reprises des files mac80211, erreurs
   d'émission, `tx_last_ms`, URB de réception perdus / en vol) et `0021` (contrôleur USB `otg_hs` : NAK des transferts
   en masse par sens, âge du plus vieux transfert en attente par sens), script `scripts/wifi-stall-watch.sh`, mode
   d'emploi dans l'entrée WIFI-STALL-01 **de la branche**. Aucun changement de comportement ; relu deux fois en lecture
   seule (un accès à une URB libérée trouvé puis corrigé) ; CI noyau locale passée. **À faire par le propriétaire :**
   workflow « Build Linux 6.6 » → *Run workflow* sur la branche `wifi-counters`, puis `tc100test/c66.img` + `c66rd.gz`
   démarrés depuis la carte SD (RAM, rien en flash), et le script pendant les blocages de la .11. Selon le résultat, un
   correctif (et seulement lui) ira sur `main`.
2. **[Correctif écrit le 14/11 : patch `0022`, branche `kpatch-0022`, non fusionné ; à relire puis tester depuis la
   carte SD, entrée KRN-02 de test-queue.md.]** **Défaut existant du patch 0003, sur `main` (confirmé par la relecture du 13/11, peut planter le noyau, pas de
   brique) :** dans `finish_request_epx`, le `switch` sur `usb_pipetype(urb->pipe)` lit l'URB **après**
   `usb_hcd_giveback_urb()` (sans `HCD_BH`, la fonction de fin du pilote a pu la libérer). Atteint seulement quand la
   file et `ep->schedule` sont vides : une URB libérée (empoisonnée par `slub_debug`) peut se lire comme une
   interruption, et sur un point d'accès en masse la boucle `i += ep->period` avec une période 0 tourne alors sans fin,
   interruptions coupées. Exposition faible. **Correctif à faire à part** (capturer le type de tuyau avant la
   restitution, comme le fait le patch 0021 pour ses compteurs), par `implementer-heavy`, relu avant fusion, noyau sur
   carte SD d'abord.

## Nuit du 13 au 14/11 (rapport du 14 au matin ; détail dans test-queue.md « Night 2026-11-13/14 »)
- **3D-NR toujours active (`NR3D=1`) : 0 dépassement sur les deux caméras, de jour (25 i/s) comme de nuit (10 i/s), 18 à
  21 h.** La règle `auto` (<= 15 i/s, donc la nuit seulement) n'a plus de raison mesurée ; les 3895 dépassements de la
  .11 du 12/11 datent d'un build antérieur au patch 0017 (UV dans la réserve de l'encodeur) : à confirmer en relisant
  ce test. **Décision du propriétaire :** `NR3D=1` (toujours) par défaut, ou `auto` sans condition de cadence.
- **`AWB_DAY_CNT=200000` validé sur la .24** (soirée sous lampe faible en couleur, nuit dans le noir, aube sans rebond).
  **Décision du propriétaire :** le mettre sur la .11 et comme valeur par défaut.

## Trouvailles du 2026-11-13 matin (tests à distance, les deux caméras en rc41 ; détail et chiffres dans test-queue.md « Results 2026-11-13 morning », données dans frontier/data/raw/)

1. **Wi-Fi .11 (WIFI-STALL-01) : c'est l'émission de la caméra qui se bloque (H5).** 16 blocages de 1 à 4,6 s en 10 min
   à -51 dBm. Pendant chaque blocage, les demandes arrivent et la caméra y répond au niveau ICMP, les balises arrivent
   toujours (~11/s), mais `tx_packets` tombe de ~250/s à ~6/s et les interruptions USB de ~1000/s à ~30/s ; aucun
   événement `iw` (pas de scan, pas de déconnexion), aucune ligne noyau. H1, H3, H4 écartées ; H7 peu probable
   (blocages encore à -51 dBm). **À faire :** les compteurs `0444` de la fiche (URB TX libres, arrêts de file mac80211,
   NAK bulk-OUT du contrôleur USB par point d'accès, URB RX libérés sur erreur) pour voir où l'émission attend ; puis les
   étapes 4-5 de la fiche avec le propriétaire. Note : `iw` est `/rom/ext/bin/iw`, hors du PATH des scripts.
2. **3D-NR (NR3D-02) : pas de débordement de jour sur la .24, même à 1080p 25 i/s** (A-D à +0 en 60 s, aucune image
   perdue), contrairement aux ~1500/min attendus. Les 3895 débordements de la .11 datent du test de nuit à 25 i/s du
   propriétaire. **Piste :** la limite dépendrait de la lumière (gain de nuit, TNR plus chargée) ou de l'unité, pas de la
   cadence seule ; le seuil `auto` à <= 15 i/s (45d3707) coupe la 3D-NR de jour alors qu'elle passe ici, et la met la nuit
   où les débordements ont été vus. Endurance de 2 h à 1080p 25 i/s en cours sur la .24 ; ensuite : mesurer la .24 de
   nuit à 25 i/s et la .11 de jour avant de changer la règle `auto`.
   Réglages 3D-NR du fabricant (`isp.conf`) relevés : jeu manuel `1 0 1 1 1 0`, jeux 1-5 `0 1 1 1 1 2`, 6 `1 1 1 1 1 2`,
   7-8 `1 1 1 1 1 0`, 9 `1 1 1 1 1 1` (`uv_min tnr_y tnr_uv upd_ref_y upd_ref_uv refFrame_format`).
3. **Balance des blancs (AWB-01) : le diagnostic de départ est à corriger avant le correctif `awb_fix`.**
   - Les cases 0, 1, 2, 5, 6 se remplissent sur les deux caméras (pas seulement 0 et 5) ; 3, 4, 7 faibles, 8-9 vides.
   - Les statistiques sont prises **avant** les gains logiciels (`awb.off` change les comptes de moins de 1 %) : le
     bit 3 « boucle fermée » du correctif proposé n'est pas justifié.
   - Les deux caméras lisent les comptes au **mot 1160** (la fiche supposait 1032), même zone DMA `0x82e61dd4` : la piste
     « mémoire résiduelle propre à chaque unité » reste à prouver par un dump.
   - **Indice de température de couleur 8 sur la .24** (hors des 0-6 documentés), en alternance avec 3 et 5 : à expliquer
     (lecture du champ, ou table plus longue que prévu).
   - Reste l'étape 3 (feuille blanche, jour puis lampe à filament, `awb_live=1`) avec le propriétaire.

## À faire après la rc41 sur les deux caméras (2026-11-13 matin, détail dans test-queue.md « 3.0.1-rc41 on both cameras »)

1. **Garder le journal jour/nuit à travers un redémarrage.** `/tmp/logs/daynight.log` est effacé à chaque mise à jour :
   la nuit de la .24 avec `AWB_DAY_CNT=200000` (2026-11-12/13) est perdue. Copier le journal (ou ses dernières lignes)
   dans `/mnt/config/log/` avant le redémarrage d'une mise à jour, ou le tenir sur la carte SD quand elle existe.
2. **Seuil `AWB_DAY_CNT`.** 50 000 laisse une pièce sombre en jour (comptes 60-66 k, .24 le 12/11) ; 200 000 mis sur la
   .24 (décision du propriétaire) : passage en nuit immédiat. À confirmer sur une nuit complète (soir avec une lampe
   faible : rester en couleur ; aube : jour), puis à mettre sur la .11 et à discuter comme valeur par défaut.
3. **3D-NR de la .11.** Sa ligne `NR3D=0` (écrite le 12/11 après l'échec de la rc40) empêche le nouveau défaut `auto`.
   `nr3d_overflow=3895` depuis le démarrage alors que `nr3d=0` : à expliquer avant de retirer la ligne (accord du
   propriétaire).
4. **WHEP à la demande.** Sur la .24, `tc100-whep` ne tourne pas avec `WHEP=1` (attendu depuis 9d37efe) : vérifier qu'une
   vue en direct le démarre.
5. **VBR réel sur la .24.** Son ancien `vbr=1` donne maintenant un vrai VBR (plafond 1600 kbit/s) : surveiller le débit et
   l'image dans Frigate.

## Point au 2026-11-13 — Enquête burst Wi-Fi ~8–9 s et état des chantiers

### 1. Faits mesurés sur le burst Wi-Fi de ~8–9 s (`.11` vs `.24` vs passerelle, 2026-11-12)
Captures simultanées `ping -i 0.5` depuis le Mac (fichiers locaux `/tmp/ping_*.txt`) :
- **Passerelle (`192.168.1.1`) :** `120` paquets, `119` reçus (`0,8 %` perte), max `85,4 ms`.
- **Caméra `.24` (`192.168.77.24`, MCS 2 / 19,5 Mbit/s) :** `60/60` reçus (`0,0 %` perte), max `91,3 ms`.
- **Caméra `.11` (`192.168.77.11`, -25 dBm / MCS 7 / 72 Mbit/s) :**
  - Run 1 : `120/120` reçus (**`0,0 %` perte**), max `8678,1 ms`. Les `icmp_seq 54..68` ont été retenus ~8 s puis **livrés tous d'un coup en rafale** (`7857 ms`, `7352 ms`, `6847 ms`, …, `804 ms`, décroissant par pas exacts de `500 ms`).
  - Run 2 simultané avec `.24` : `60/60` reçus (`0,0 %` perte), max `8918,6 ms`.
  - Relevé `/proc/interrupts` (`usb-host:usb1`, 23:12:25→45 sur `.11`) : trafic normal ~750–1190 IRQ/s, puis **chute nette à 14–35 IRQ/s pendant 7 s (`23:12:28`→`23:12:35`)** suivie d'une **reprise en rafale (+1374 IRQ/s à `23:12:36`)**. Les IRQ de fond continuent donc (pas de blocage IRQ global), mais le transfert data USB s'arrête pendant ~7–8 s.

**Interprétation :** ce n'est pas une perte radio ni un problème général du canal/box (`.24` et passerelle < 92 ms au même moment). Les paquets sont **mis en file d'attente puis débloqués d'un bloc** sur `.11` uniquement.

### 2. Plan d'action détaillé pour l'agent / testeur suivant
1. **Tester `rtl8xxxu.ampdu_rx=0` sur `.11` (déjà prêt sur `main`, patch `0018`, entrée `WIFI-RXAGG` dans `test-queue.md`) :**
   - Nécessite d'avoir booté le noyau CI ≥ `9da61db` (sinon `/sys/module/rtl8xxxu/parameters/ampdu_rx` n'existe pas et `echo 0 > ...` renvoie `Permission denied`).
   - Commande à chaud (sans reboot) : `echo 0 > /sys/module/rtl8xxxu/parameters/ampdu_rx && wpa_cli -i wlan0 reassociate`, puis `ping -i 0.5 -c 120 192.168.77.11` depuis le Mac.
   - Si le burst disparaît : l'agrégation BlockAck RX (A-MPDU, active surtout sur `.11` en MCS 7) est en cause → envisager `ampdu_rx=0` par défaut.
2. **Si le burst persiste avec `ampdu_rx=0`, localiser RX vs USB vs TX en 30 s :**
   - Sur `.11` pendant un `ping -i 0.5` du Mac, relever `/proc/interrupts` toutes les secondes (`for i in $(seq 1 20); do date +%H:%M:%S; grep -E 'usb|ak-hcd|1-1|ehci|ohci|musb|otg' /proc/interrupts; sleep 1; done`) et/ou `tcpdump -i wlan0 icmp`.
   - Si les interruptions USB gèlent pendant les 8 s → piste `patch 0003` (contrôleur USB hôte Anyka : timeout NAK / SOF / IRQ).
   - Si les interruptions USB continuent mais les requêtes ICMP arrivent en rafale côté Linux → piste `rtl8xxxu` (URBs bulk-IN RX, pseudo-PS firmware RTL8188FU ou buffering AP).
3. **Ne pas oublier l'architecture de garde-fou (`wifi-try.sh`)** décrite dans `audit-2026-11-06.md` si un réglage doit être testé à distance sans accès physique.

### 3. Ce qui vient d'être réalisé sur `main` (commits `9da61db` et `9d37efe`)
- **`NR3D=auto`** par défaut (`19b9f46`, patch `0017` UV dans le pool encodeur).
- **Envoi UDP non-bloquant** dans `src/tc100rtsp/tc100_rtsp.c` (`MSG_DONTWAIT | MSG_NOSIGNAL`, drop vers prochain IDR sur `EAGAIN`/`EWOULDBLOCK`/`ENOBUFS`, entrée `RTSP-UDP-NB`).
- **`rtl8xxxu.ampdu_rx`** (`0644`, patch `0018`, entrée `WIFI-RXAGG`).
- **Ré-amorçage `TALK_PREFILL`** dans `src/tc100rtsp/talk.c` après underrun/`PREPARE` (`AEC-01`).
- **Correction `-Wformat-truncation`** dans `iso()` de `src/onvifd/onvifd.c`.
- **`tc100-whep` à la demande + arrêt auto** (`H10`, `WHEP-ONDEMAND`) : retiré du boot dans `v3/autorun-linux66.sh`, lancé par `www/cgi-bin/whep.cgi` au premier `POST` SDP, arrêt auto après 300 s à 0 viewer (`-I 300`).
- **Timers haute résolution + `nanosleep`** (`H4`/`H5`, `HRTIMER-01`) : `CONFIG_HIGH_RES_TIMERS=y` + `CONFIG_NO_HZ_IDLE=y` dans `patches/kernel-6.6/defconfig_cma`, `pace_udp()` dans `tc100_rtsp.c`.
- **Propreté `tests/docker/local-ci.sh`** : suppression de `/w/.claude` après copie.
- **Rétro-ingénierie encodeur (ROI / LTR / intra-refresh) :** laissée de côté pour le moment (faible gain vs coût/risque tant que le Wi-Fi et le `NR3D=auto` de nuit ne sont pas validés).

## Bilan et suite proposée — 2026-11-12 (coordinateur, pour analyse par un autre agent)

**Avis : on n'est pas au maximum des améliorations, mais ajouter du code rapporte désormais moins que valider ce qui
existe.** Recommandation : **gel des fonctions** jusqu'aux résultats de la prochaine RC, puis tri des résultats, puis le
diagnostic Wi-Fi. Cette section est un avis à vérifier, pas une décision du propriétaire.

### Ce qui est sur `main` et n'a tourné sur aucune caméra (2026-11-12, jusqu'à `95a4d7a`)

Tout a passé la CI locale (`local-ci.sh all` sur `95a4d7a` : 935 tests, cross, noyau) et une relecture en lecture seule
(agent `reviewer`, modèle Fable, 1 à 3 tours par sujet, corrections relues avant fusion). Entrées dans `test-queue.md` :

| Entrée | Sujet | Défaut | Écrit en flash ? |
|---|---|---|---|
| INST-01 | Installation SD : sauvegarde par partition sautée seulement à la première installation | actif | oui (installation) |
| KRN-01 | `ak_isp.awb_live` en `0644` (patch 0006) | 0 | noyau, SD d'abord |
| WEB-01 | `httpfront` : comptage des connexions dans les en-têtes seulement, cache oublié au changement de mot de passe | actif | non |
| HOOK-01 | Hook de première installation plus strict ; **question ouverte** : l'environnement intégré de U-Boot démarre-t-il le firmware d'origine (lecture seule par ssh) | actif | non (lecture) |
| UPD-01 | Mise à jour web : pas d'upload / discard / install pendant ou après un échec, paquet plus strict, messages exacts | actif | oui (mise à jour) |
| WHEP-02 | WebRTC : `NET_LAN_ONLY` sur le port UDP, présence par contrôles STUN authentifiés (30 s) | actif | non |
| ONVIF-02 | `onvifd` : verrouillage par adresse, réponses complètes sur lien lent, limites de connexions et de découverte | actif | non |
| ENC-01 | VBR et smart mode de `rtspserver.conf` rebranchés sur l'encodeur libre (GOP long sur scène fixe) | **une caméra avec `vbr=1` passe réellement en VBR / smart** | non |
| NR3D-01 | 3D-NR : `NR3D=1` dans `boot.conf`, paramètre modifiable, compteur de débordements ; carte mémoire inchangée, 720p d'abord | `NR3D=0` | noyau, SD d'abord |
| AEC-01 | Annulation d'écho (NLMS, lecture directe) ; mesures caméra d'abord ; limite connue : une sous-alimentation peut couper l'AEC pour la session | `RTSP_AUDIO_AEC=0` | non |
| R16 (notes) | Fil d'envoi RTSP : points à observer (UDP freine encore la capture, durée d'arrêt) ; la 3.0.0 publiée l'a activé | 0 sur `main` | non |

Plans et faits vérifiés : `plans-2026-11-12.md` (smart mode, 3D-NR, annulation d'écho).

### Ce qui reste à gagner, par ordre de valeur

1. **Pertes Wi-Fi sporadiques** (priorité n°1, toujours inexpliquée) : il faut des données, pas du code — relevés
   simultanés caméra→box et PC→caméra, puis analyse. Bon sujet pour un dossier frontier ou un agent Fable en lecture
   seule (plan de mesure, puis analyse des relevés).
2. **Passer en défaut ce qui réussit les essais** : fil d'envoi (R16), smart mode (ENC-01), `NR3D=1` en 720p
   (NR3D-01). C'est là que sont les gains réels (Frigate, charge Wi-Fi, bruit la nuit).
3. **Envoi UDP non bloquant** dans le fil d'envoi : un client UDP lent freine encore la capture (socket bloquante sous
   `cl_mu`), fil actif ou non (relecture du 12/11, notes de R16).
4. **Suites mineures repérées** : ré-amorcer le préremplissage audio après un PREPARE (AEC-01) ; 3D-NR 1080p via la fin
   de la zone de l'encodeur (2688 KiB, aide inter-pilotes, plan section 2) ; minuteries haute résolution (H4) puis
   lissage UDP (H5) ; passerelle WebRTC démarrée à la demande (H10, 1 à 4 Mo) ; temps de démarrage mesuré (H11).
5. **Demande de la rétro-ingénierie** (gain réel mais lointain) : ROI, référence long terme (smart mode 1 du vendeur),
   rafraîchissement intra — traces de l'encodeur d'origine avec une carte SD rc33 (`src/h265enc/venctrace`,
   `v3/dev/h265-step2.sh trace`).

### Dette technique (sans essai caméra)

- `onvifd.c`, fonction `iso()` : avertissement `-Wformat-truncation` du `snprintf` de la date (antérieur au 12/11).
- Les anciens worktrees de `.claude/worktrees/` (sessions précédentes, ignorés par git) sont copiés par
  `local-ci.sh` et font échouer `test_ui_r20.UnusedBootConfKeys` (ils contiennent d'anciennes clés). Le même test passe
  sur un export propre (`git archive HEAD`). Les supprimer avec l'accord du propriétaire, ou faire copier à
  `local-ci.sh` un `git archive` au lieu du dossier.

### Leçons de méthode du 12/11 (pour les agents)

- **Agent `reviewer`** (`.claude/agents/reviewer.md`, local, non versionné) : modèle Fable, lecture seule, rôle étroit
  (patchs noyau, flash / installation, code concurrent activé par défaut, analyseurs réseau). Coût observé : 30 000 à
  90 000 tokens par relecture. Il complète les dossiers frontier à envoi unique de la section suivante : le dossier pour
  une question isolée, le relecteur pour un diff avant fusion.
- **Relire aussi les corrections** : deux fois, la relecture d'un correctif a évité d'en introduire un nouveau (relance
  ssh de la mise à jour web qui sautait les contrôles ; fenêtre WebRTC de 12 s trop courte pour Firefox).
- **Vérifier la configuration réelle avant de briefer un relecteur** : un « safe » du 12/11 reposait sur une hypothèse
  fausse du coordinateur (`WEB_LOCKOUT` et `HTTPFRONT_NATIVE` sont actifs par défaut).
- **Ne jamais pousser du C non compilé** : `1abd9c4` ne compilait pas (`-Werror`), corrigé par `91586a8`.
- **CI locale une à la fois** : deux `local-ci.sh` en parallèle ont donné de faux échecs ; Docker Desktop a planté
  plusieurs fois (relancer, puis rejouer).
- **Isolation par worktree** de l'outil Agent refusée sur ce poste Windows (casse `c:\` / `C:/`) : créer les worktrees à
  la main (`git worktree add <scratchpad>/wt-<branche> -b <branche> main`) et imposer le dossier dans la consigne.

## Qualification de la V3.0 / 3.0.1 au 2026-11-09

La V3.0 est **qualifiée sur de nombreux aspects essentiels** sur les deux caméras, sans que cela signifie que chaque
fonction ou scénario de charge a été validé :

- Démarrage depuis la flash et services V3 utilisés au quotidien ; les dernières installations consignées sont
  **rc36 sur IPCAM2 (.11)** et **rc35 sur IPCAM1 (.24)**.
- Encodeur matériel libre sous musl, sans bibliothèques d'encodage propriétaires chargées : les modes H.264/H.265
  1080p/720p et le sous-flux H.264 640×360 ont été décodés sans erreur sur caméra. Les deux caméras ont ensuite
  rapporté zéro image d'encodage en échec pendant les observations consignées.
- Après installation, le rapport du 8 novembre indique 12 h 04 de marche sur .11 et 15 h 10 sur .24, sans reboot,
  oops ni OOM, environ 23 Mo disponibles, et une capture RTSP de 10 s sans erreur de décodage sur chacune.
- L'interface Pico, l'assistant protégé CSRF, le fuseau horaire et le pays Wi-Fi, ONVIF, MQTT, WebRTC, le jour/nuit,
  la détection et les mises à jour ont fait l'objet de contrôles réels sur les deux caméras au fil des RC.
- **Limites de qualification restantes :** le propriétaire a annulé le suivi de sept jours le 9 novembre ; il n'y a donc
  pas de verdict de soak prolongé. Les pertes Wi-Fi sporadiques ne sont pas expliquées. Le test cible à quatre clients
  RTSP et le test de conversation audio aller-retour avec go2rtc / Frigate / Home Assistant n'ont pas de résultat
  final consigné. Les tests du dernier binaire avec enregistrement SD et réception RTSP/UDP doivent aussi être
  confirmés selon les scénarios réellement utilisés. Le push-to-talk du navigateur et la conversation audio aller-retour
  restent à qualifier sur la version Linux 6.6.

## Chantiers confirmés par le propriétaire — 2026-11-10

- **Qualification RTSP (point 2 confirmé) — propriétaire / testeur :** quatre clients, mélange TCP/UDP, enregistrement
  SD, push-to-talk du navigateur et conversation audio aller-retour. Les mesures et critères sont dans [la file de tests](test-queue.md#owner-confirmed-current-work-2026-11-10).
  L'implémenteur intervient sur les défauts révélés par ces essais.
- **#64, schéma des paramètres (point 3 confirmé) — implémenteur + propriétaire / testeur :** le pilote du catalogue
  RTSP VBR/Smart et son contrôle de cohérence sont implémentés. Reste l'essai caméra R12-07; après ce résultat, le
  propriétaire décidera si une autre famille doit être ajoutée.
  *2026-11-11 : famille jour / nuit ajoutée à la demande du propriétaire (20 clés de `daynight.conf`, `config/parameter-catalog.json`, test `tests/test_daynight_catalog.py`). Le test compare au catalogue les valeurs par défaut des deux démons, de `state.cgi`, de `video.sh` et de `rtsp-launch.sh`, les bornes de la page, du formulaire, de l'export et de la validation. Écarts trouvés et corrigés : un enregistrement de la page Jour / nuit effaçait `AWB_DAY_CNT`, `AWB_NIGHT_CNT`, `VENDOR_LOCK` et `IR_LED_REST` (lus par les démons) ; ces 4 clés et `MIN_SWITCH` n'étaient ni exportées ni vérifiées ; pas de contrôle « nuit au-dessus du jour » pour la méthode d'origine. Aucune valeur par défaut changée.*
  *2026-11-11 (suite) : famille image ajoutée (13 clés de `isp_tune.conf`, test `tests/test_image_catalog.py` : `tc100_rtsp`, `isp-tune.sh`, page, formulaire, export, validation, `.dist`, les deux ponts MQTT). Corrigé : « Réduction du bruit » absente de MQTT / Home Assistant et du `.dist` ; `tc100_rtsp` ne bornait pas luminosité, contraste, saturation et teinte (un fichier modifié à la main passait des valeurs hors -50..50 au matériel). Revue des autres fichiers : `tc100_rtsp` activait la détection de mouvement sans ligne `mdenabled` (la page, `service-switch.sh` et le `.dist` disent désactivée) et gardait `REC_KEEP_EVENTS` à 0 sans ligne (le `.dist` et `migrate-rc28-defaults.sh` disent 1) : alignés, avec l'accord du propriétaire.*
- **WHEP (point 4 confirmé) — propriétaire / testeur :** vérifier l'activation quand `WHEP` manque, la désactivation
  explicite avec `WHEP=0`, le repli navigateur, la latence et la charge à un puis deux spectateurs. La procédure est
  dans [l'entrée WHEP](test-queue.md#2026-11-05--vue-en-direct-webrtc--whep-passerelle-tc100-whep-whep-item-35-étapes-2-à-5).
  L'implémenteur corrige les écarts constatés.
- **#65 — Modes de présence — implémentation faite, essai caméra restant :** profils Présent, Absent et Nuit
  configurables depuis Réglages → Système, appliqués par l'interface ou par un sélecteur Home Assistant. Le mode de
  départ est Personnalisé : rien n'est modifié avant un choix explicite. Les profils mémorisent seulement leurs actions ;
  confidentialité, détection et enregistrement actifs restent dans leurs fichiers habituels. Notifications commande
  l'envoi Webhook/Ntfy/Telegram ; les événements MQTT continuent d'être publiés. Une modification manuelle de la
  confidentialité, de la détection, de l'enregistrement ou des canaux d'alerte fait passer le mode à Personnalisé sans
  annuler les réglages modifiés.
  Détails et critères : [entrée PRES-01](test-queue.md#pres-01-modes-de-présence-configurables).

Ces quatre chantiers confirmés ne demandent pas une réécriture générale du firmware. Les essais caméra ne
modifient aucune partition flash.

## Dossiers pour un modèle frontier (Fable ou équivalent) — 2026-11-11

Le propriétaire veut confier à un modèle plus fort, et plus cher, des questions difficiles et bien délimitées, sans
dépenser ses tokens en exploration. Chaque dossier est un **seul envoi** : le modèle reçoit un document préparé par
`docs/linux-port/frontier/brief.py`, pas le dépôt, ni d'outils, ni d'accès à une caméra. L'implémenteur prépare le dossier et
vérifie puis applique la réponse ; le modèle frontier ne commite rien.

**Garde-fous (communs, dans chaque dossier) :**
- **Entrée bornée :** le script refuse un dossier de plus de 60 000 caractères (environ 15 000 tokens), et un résumé de
  mesures `--data` de plus de 8 000 caractères. On résume les journaux en tableaux ; on n'envoie jamais un journal brut.
- **Sortie bornée :** environ 1 500 mots, dans un format fixe (réponse courte, constats classés, diff de 60 lignes au
  plus, contrôles à faire, ce qui manquait). Pas de réécriture de fichier, pas de revue générale hors sujet.
- **Interdits rappelés au modèle :** U-Boot et l'environnement de démarrage, la flash, une valeur par défaut changée sans
  migration, la suppression d'un test, la désactivation d'un contrôle de sécurité.
- **Prouvé ou supposé :** chaque constat dit s'il est prouvé par un extrait (fichier et ligne) ou supposé ; chaque
  hypothèse vient avec un contrôle qui la confirme ou l'écarte.
- **Un sujet par conversation.** Une relance seulement si la réponse cite un manque précis (« il manque telle
  fonction ») : on ajoute cet extrait au dossier, on ne lui donne pas le dépôt.
- **Rien n'est appliqué tel quel.** L'implémenteur reproduit chaque constat (test qui échoue d'abord, ou mesure), puis
  corrige sur DEV avec la CI. Les actions caméra suivent les règles habituelles (accord du propriétaire).
- **Pas de secrets :** aucun mot de passe, jeton, clé SSH ni adresse publique dans un dossier ou un résumé de mesures ;
  les extraits sont du code du dépôt public.
- `tests/test_frontier_briefs.py` vérifie que chaque dossier se construit encore (fonctions trouvées, taille sous le
  plafond).

**Construire un dossier :** `python3 docs/linux-port/frontier/brief.py --list`, puis par exemple
`python3 docs/linux-port/frontier/brief.py nr -o brief-nr.md` ; le script affiche la taille et une estimation en tokens. On colle
le fichier dans une nouvelle conversation, sans autre consigne que « réponds à ce document ».

| Dossier | Sujet | Taille | Prérequis | Statut |
|---|---|---|---|---|
| `daynight` | Bascule jour / nuit sans oscillation (item 21) : la méthode d'origine est-elle sûre, quelle règle par défaut, que devient `luma` | ~3 800 tokens | Nuits du 10/11 (`luma`, 44 bascules) et du 11/12 (`vendor`, 2 bascules ; filtre inversé de la .11) ([résumé](frontier/data/daynight-2026-11-12.md)) | **Sans objet (14/11)** : tranché par la mesure, `vendor` + `AWB_DAY_CNT=200000` par défaut en rc43 |
| `nr` | Réduction du bruit (`DENOISE`) : structures NR1 / NR2, GET / SET, étirement des courbes, copie de base périmée | ~3 500 tokens | Aucun ; utile avant le test HW-09 | **Répondu le 11/11, vérifié** : 1 défaut corrigé (queue de courbe à +50), 5 hypothèses écartées par le code, échelle à décider ([bilan](frontier/nr-2026-11-11.md)) |
| `talk` | Retour audio : courses et verrou du haut-parleur dans `talk.c`, le test instable seulement contourné | ~5 200 tokens | Aucun | **Répondu le 11/11, vérifié** : cause du test instable trouvée et corrigée, 5 défauts corrigés (dont aplay lancé sans verrou après SIGTERM), 2 notés ([bilan](frontier/talk-2026-11-11.md)) |
| `cgi` | Entrées des formulaires : analyse en `F_*`, CSRF, limite de débit, import de configuration | ~6 000 tokens | Aucun | **Répondu le 11/11, vérifié** : 5 défauts corrigés dont un GET qui redémarrait la caméra, plus un trou trouvé en vérifiant (code shell possible dans `notify.conf` par l'import) ([bilan](frontier/cgi-2026-11-11.md)) |
| `rtsp` | Programme vidéo : 6,5 % de CPU du fil principal qui ne suit pas le nombre d'images (micro, réveils, tâches à la seconde), coût système par paquet RTP, défauts de page par image | ~7 300 tokens | Relevé du 11/11 ([résumé](frontier/data/rtsp-2026-11-11.md)) ; mieux après une ligne `PROF` (relance de `tc100_rtsp` avec `RTSP_PROFILE=1`, accord du propriétaire) | **Répondu le 11/11, vérifié** : micro traité sans utilisateur (confirmé, correctif après mesure), 2 copies par paquet RTP (confirmé), attente par paquet écartée ; 4 mesures à faire avec accord ([bilan](frontier/rtsp-2026-11-11.md)) |
| `background` | Scripts de fond : 78 à 100 nouveaux processus par minute, ~3-4 % de CPU invisible ; compter les forks par tâche et les retirer sans changer les sorties | ~9 000 tokens | Relevé du 11/11 ([résumé](frontier/data/background-2026-11-11.md)) | **Répondu le 11/11, vérifié** : ~13 forks par minute retirés de `wifi-quality.sh` et `wifi-roam.sh` (sorties identiques, testées) ; `health-snapshot.sh` et le pont MQTT à reprendre ([bilan](frontier/background-2026-11-11.md)) |
| `wifi-stall` (hors `brief.py`) | Blocage d'émission Wi-Fi de 4-5 s de la .11 : où les trames attendent-elles, avec les compteurs 0020 / 0021 | sources v6.6 + [données](frontier/data/wifi-stall-counters-2026-11-14.md) | Compteurs de la rc43 | **Répondu le 14/11** (Fable 5.2, lecture seule) : tampon de réordonnancement de la box ou ADDBA, interrupteur `ampdu_tx` proposé ([réponse](frontier/wifi-stall-2026-11-14-reponse.md)) ; à tester |
| `encoder` (hors `brief.py`) | Revue de l'encodeur libre H.264 / H.265 (`src/h265enc/`, `freeenc.h`, `rc.h`) | code + mesures du 14/11 | rc44 | **Répondu le 15/11** (Fable 5.2, lecture seule) : 5 corrections classées ([réponse](frontier/encoder-2026-11-15-reponse.md)) |

**Ce qu'on ne confie pas à ce modèle :** le câblage d'un réglage dans plusieurs fichiers, la doc, les tests, la CI,
l'exploration du dépôt, les sessions caméra. Ce travail est mécanique et l'implémenteur le fait pour bien moins cher.
**Pas de dossier H.265** : l'encodeur libre est qualifié (H.264 / H.265 1080p / 720p décodés sans erreur sur les deux
caméras) ; il n'y a pas de blocage ouvert assez précis pour un dossier.

**Retour d'une réponse :** coller la réponse dans `docs/linux-port/frontier/<dossier>-<date>.md`, à côté du script ; l'implémenteur la traite comme une liste d'hypothèses et note ici le résultat de chaque constat
(confirmé et corrigé, écarté, à mesurer).

## Autres priorités proposées

1. **Wi-Fi :** compléter le diagnostic avec une mesure simultanée caméra→routeur et client LAN→caméra. Le relevé de
   deux heures du 6 novembre n'a pas vu de gel des compteurs USB/RX ; le 8 novembre, une rafale de pertes a été suivie
   de relevés propres. Localiser la perte avant toute modification du pilote ou du noyau.
2. **#63 — Onboarding Wi-Fi par QR (proposition à valider) :** explorer la lecture par le capteur de la caméra d'un QR Wi-Fi
   affiché sur le téléphone. Première étape : vérifier que l'optique du TC100 peut lire un QR net à une distance réaliste,
   puis mesurer le coût d'un décodeur léger comme `quirc`. Si le test optique passe, le parcours serait : mode
   d'appairage temporaire, aperçu du SSID sans afficher la clé, confirmation explicite, essai d'association/DHCP/
   passerelle, puis retour automatique au point d'accès de secours si la connexion échoue. L'accès à la caméra pour
   lire le QR peut interrompre RTSP ; le mode de scan doit donc être limité à l'assistant d'installation. Le QR transporte
   la clé en clair : ne jamais la journaliser ni conserver l'image dans les rapports ; ne persister que la configuration
   nécessaire à la connexion. Ne pas concevoir le parcours en supposant qu'un navigateur mobile puisse lire les
   identifiants Wi-Fi enregistrés sur le téléphone.
   Une synchronisation radio directe demanderait une prise en charge dédiée, à vérifier séparément sur le RTL8188FU.
3. **Onboarding de secours :** si la lecture optique est trop difficile, améliorer le parcours mobile via le point
   d'accès de secours : ouvrir directement l'assistant, afficher clairement les états association/DHCP/passerelle,
   tester l'accès au réseau local et garder la récupération disponible si les nouveaux identifiants échouent. Le
   fuseau et le pays sont déjà demandés par l'assistant ; MQTT doit rester facultatif avec un test de connexion.
4. **#64 — Extension du catalogue après le pilote RTSP (à décider) :** attendre le résultat caméra R12-07, puis choisir
   avec le propriétaire une seule famille utile. Cette proposition concerne l'extension du pilote, pas la reprise de son
   implémentation.
5. **Noyau et image :** smart mode, 3D-NR et minuteries haute résolution restent des expériences à gain incertain,
   à mesurer d'abord depuis SD et avec le propriétaire présent ; ne pas les présenter comme des améliorations acquises.

Les changements qui nécessitent un essai caméra recevront une entrée dédiée dans `test-queue.md` avant d'être activés
par défaut. Les sections suivantes conservent les notes et décisions historiques des RC précédentes.

## État au 2026-11-05 (résumé)

**Validé sur caméra** (testeur, .11 rc25, entrées du 2026-11-04 18:55 / 19:20 et bilan de nuit du 2026-11-05 09:50) :
`regulatory.db` et pays Wi-Fi FR (0 perte pendant l'application) ; correctifs de l'audit du 03/11 (valeurs MQTT
refusées, XSS de `viewrecords` / `camcontrols` / `showlog`, `frigateyaml` sans mot de passe, `integrationmanifest`
25 fps) ; TLS sortant avec le bundle de Buildroot (GitHub, ntfy) ; import JSON (13,6 s) ; RTSP TCP principal +
sous-flux + audio ; **pont MQTT en C** : une nuit stable (un seul démon, pas de reconnexion, PSS 209 Ko contre
1 129 Ko) → défaut depuis `7d7e074` ; RAM de la .11 sans fuite sur 15 h ; jour / nuit de la .11 correct.

**Échec / à reprendre** : pertes Wi-Fi inchangées (9,5 % des mesures, le pays FR n'y fait rien) ; carte SD de la .24
encore « not properly unmounted » après la mise à jour web ; aller-retour jour / nuit à l'aube sur la .24 (05:42 jour
→ 05:47 nuit → 06:28 jour).

**Fait, en attente d'essai sur caméra (rc27)** — chaque point a son entrée dans `test-queue.md`, désactivé par défaut
sauf mention : `[audit-fix]` (W2 LAN seul pour le web et le RTSP, R1, R2, B4-B6 ; actif), `[roadmap]` (20, 22, 26,
27, 29 ; actif), `[hwtest]`, `[720p]` (#8), `[smart-pool]` (#9), `[audio-native]` (#11), `[onvif]` (#12, #53),
`[retention]` (#15), `[flicker]` (#16), `[wifi-soft]` (#17), `[abr]` (#18), `[md-enc]` (#19), `[daynight-lock]` (#21,
actif), `[time-http]` (#24, actif), `[privacy]` (#25).

**Changé par un autre agent le 2026-11-05 matin, sans essai** (entrées ajoutées dans `test-queue.md` le même jour) :
pont MQTT en C par défaut dans `mqtt.conf.dist` (`7d7e074`, `[mqtt-c-default]`) ; `RTSP_PACING_US=100` par défaut
(`cf4960b`, `[pacing]`) ; `dosfsck -a` avant de remonter la carte (`9623e94`, `[sd-fsck]` : **sans effet aujourd'hui**,
voir #41) ; #33 coché (le pre-roll existait déjà dans `rec.c`).

## POINT DE SITUATION — 2026-11-05 au soir (implémenteur, pour le propriétaire et le testeur)

Tout ce qui a été dit au propriétaire ce soir, consigné ici. Les détails de chaque changement (quoi, interrupteur, test,
critères) sont dans `test-queue.md` sous l'étiquette indiquée.

### Décisions du propriétaire (2026-11-05)
- W3 clos : on garde le bandeau rouge « identifiants par défaut » et la limite d'essais `WEB_LOCKOUT` ; pas de mot de
  passe aléatoire, pas d'assistant obligatoire.
- #50 (Pico / Shoelace) : **d'abord** des références précises de l'UI actuelle par l'autre agent (`[ui-baseline]`),
  #50 ensuite seulement.
- B1 + B3 et W4 dans la RC ; #35 (WebRTC) en entier ; #52 / #55 (démon C) dans la RC.
- « Il faut tout faire » et « active tous les items codés que nous incluront dans la prochaine RC » : tout le code
  restant écrit, et toutes les nouveautés activées par défaut (`[rc28-defaults]`).
- Règle de sortie : tout faire sauf #50, qualifier, puis lancer la RC.

### Fait le 2026-11-05 (code, CI locale et GitHub)
| Sujet | Étiquette |
|---|---|
| Place en flash : filtre xz ARM, tonalités de test et CSS sources hors de l'image (−65 Ko mesurés) | `[flash-space]` |
| Frise des enregistrements (canvas, événements, clic → seconde) | `[rec-timeline]` |
| Sons personnalisés (conversion dans le navigateur, carte SD) | `[sounds]` |
| Prévision mémoire dans Réglages | `[mem-budget]` |
| Audit : points dépôt D1-D9 | `[audit-d]` |
| Infobulles (71 réglages) et textes à jour | `[ui-text]` |
| Page Services en cartes | `[services-ui]` |
| Mise à jour web : 3 essais, plus de redémarrage après un échec, MD5SUMS vérifié (B1, B3) | `[b1-update]` |
| Assistant : jeton CSRF obligatoire (W4) | `[w4-wizard]` |
| Console série 5 min, réglages `vm` (#56) | `[opt-56]` |
| Démon C unique : jour/nuit, bouton, détection de son (#52) | `[supervisord]`, `[supervisord-2]` |
| Découverte Home Assistant en C (#55) | `[mqtt-disco]` |
| WebRTC / WHEP complet (#35) | `[whep-srtp]`, `[whep]` |
| `statusline` et `dash.cgi` répondus par httpfront (#55) | `[httpfront-native]`, `[httpfront-native-2]` |
| Audit câblage front/back, code mort (#57) | `[wiring-57]` |
| Corrections rc27 : pacing retiré, `restart` dans 15 scripts, WebRTC sans image, fps ONVIF, import plus rapide, contrôle des variables libc (R2-R7) | `[rc28-fixes]` |
| `rwconf` libre compilé en CI, `getflag` / `getimage` retirés (#53) | `[rwconf-53]` |
| `tc100-logfwd` et `libnetacl` compilés en CI (#51) | `[ci-uclibc]` |
| Son AAC dans les enregistrements (#11) | `[rec-aac]` |
| Toutes les nouveautés activées par défaut + migration unique des caméras installées | `[rc28-defaults]` |

### Activé par défaut pour la rc28 (`[rc28-defaults]`, chaque fonction garde son interrupteur)
- `boot.conf` : `SUPERVISOR_IMPL=c`, `WHEP=1`, `HTTPFRONT_NATIVE=1`, `NET_GUARD_SOFT=1`, `WEB_LOCKOUT=1`,
  `MDNS_SERVICES=1`, `MDNS_INFO=1`, `REC_KEEP_EVENTS=1`, `SD_AUTO_REPAIR=1`, `WIFI_QUALITY=1`, `WIFI_ROAM=1` ;
  `mqtt.conf` : `MQTT_BRIDGE_IMPL=c`, `MQTT_DISCOVERY_IMPL=c` ; `onvif.conf` : `ONVIF_IMPL=c`.
- `tc100_rtsp` (défauts de `rtsp-launch.sh`, `rtsp.env` peut dire 0) : `RTSP_ALSA_DIRECT`, `RTSP_AUDIO_HPF`,
  `RTSP_AUDIO_AGC`, `RTSP_AUDIO_DUCK`, `RTSP_ABR`, `RTSP_MD_ENC`, `RTSP_REC_AAC`.
- Caméras déjà installées : `scripts/migrate-rc28-defaults.sh`, une fois (clé absente ou encore à l'ancien défaut →
  nouvelle valeur ; un choix fait par quelqu'un reste ; marqueur `config/.migrated-rc28-defaults`).
- **Laissés désactivés (préférences, pas des remplacements)** : `PRIVACY_SCREEN` (image noire), `BOOT_STEALTH`,
  `WIFI_AIM`, `IDLE_FPS`, `ISP_TUNE`, `NOTIFY_BURST` (images envoyées hors de la maison), détections anti-masquage et
  alarme, `MEM_GUARD_ENABLE` ; le mode smart attend le noyau de #9 (sans lui il ne fait rien).

### Risques connus, à surveiller en premier sur la rc28
- `RTSP_ABR=1` appelle `ak_venc_set_br` du fabricant, signature jamais vérifiée : flux figé ou plantage de
  `tc100_rtsp` → `RTSP_ABR=0` dans `rtsp.env`.
- Son AAC (`RTSP_REC_AAC=1`) et traitement audio : jamais écoutés sur une vraie voix ; coût CPU de l'AAC estimé sous
  qemu (~2 %), pas mesuré.
- `libnetacl` / `tc100-logfwd` : testés sous qemu avec une glibc présentée sous les noms uClibc, pas contre la vraie
  uClibc (telnet / FTP / syslog distant à vérifier).
- `RTSP_MD_ENC=1` voit peu en CBR (il s'ajoute à la grille de luminance).
- CI locale : le test de parité `sd_used_kb` de `test_httpfront_native` échoue parfois quand d'autres conteneurs Docker
  écrivent en même temps (dérive du disque entre deux lectures) ; il passe seul. À rendre robuste.

### Gains annoncés et gains mesurés (honnêteté des chiffres)
- Minification de `fr.js` : 0,36 Ko de xz, pas 15-25 Ko → non retenue.
- Découverte HA en C : pas de gain de flash (+16 Ko de binaire ; ≈ 5 Ko compressés quand le code shell sera retiré) ;
  le vrai gain est ~120 sous-shells de moins par connexion.
- Démon C : 0,3 à 0,5 Mo de PSS estimés pour jour/nuit + bouton (mesuré sur la .11 : 145 Ko contre 354 Ko pour les deux
  boucles), + 140 à 190 Ko avec la détection de son ; pas 1 à 1,5 Mo (housekeeper et cfg-persist restent en shell).
- httpfront natif : +6,5 Ko compressés (statusline) et +1,8 Ko (dash) ; gain de flash seulement quand les CGI seront
  retirés ; réponse ~13x plus rapide sous qemu.
- `rwconf` libre : 4,9 Ko au lieu de 31 Ko.

### Leçons de CI du jour (ce qui a cassé et le garde-fou ajouté)
- awk : `gsub` avec antislash diffère selon busybox / mawk / gawk → `jsonflat.awk` sans `gsub` pour les échappements ;
  test avec tous les awk ; annotations GitHub pour lire les échecs sans accès aux journaux.
- musl : `struct timeval` sans `<sys/time.h>` (glibc l'apporte, pas musl) → contrôle `tests/docker/whep-musl.sh`.
- gcc 15 (runner Ubuntu 26.04) : boucle de multiplication transformée en appel libgcc en Thumb → `httpfront` cassé ;
  corrigé, et la CI GitHub compile les programmes autonomes avec le compilateur du runner.
- Variable libc via la libc de substitution (`stderr`) : `tc100-onvifd` plantait → `tests/check-libc-data-imports.sh`.

### État historique de la rc28 — ce qui restait alors

Cette liste décrit le backlog avant la qualification des RC ultérieures. Pour le travail courant, utiliser les
priorités en tête du document et les entrées encore ouvertes de `test-queue.md`.
- **Sur caméra (testeur / propriétaire)** : publier la rc28 (R1) puis le plan de test T1-T13 / P1-P10 ; `srtp-bench`,
  latence WebRTC dans le navigateur, VLC en UDP, import JSON, PSS des démons C ; #9 (noyau smart), #10 (mémoire de la
  .24), #37 (2D-NR à régler sur la caméra).
- **#58** : retirer `monvifd`, les boucles shell remplacées, la partie découverte de `mqtt-bridge.sh`, `arecord` — sur
  consigne « dès confirmation », donc après les essais de la rc28.
- **#50** : après `[ui-baseline]`.
- **Bloqués / à décider** : #14 garde thermique (aucun capteur de température exploitable ; à chercher dans le firmware
  d'origine) ; #13 vrai lissage du débit (demanderait `CONFIG_HIGH_RES_TIMERS` dans le noyau) ; #21 transition
  progressive de l'exposition au passage en nuit (à étudier sur caméra).

## Audit 2026-11-06 (propriétaire) : flash, pertes Wi-Fi, fonctions, matériel — `audit-2026-11-06.md`

Demande du propriétaire : réduire la place en flash **sans perte de fonction ni casse**, lister ce qui reste à gagner en
fonctions et en matériel, et régler les pertes Wi-Fi **sans jamais perdre la caméra** (plus de console série). Détail,
mesures, risques et premier pas de chaque piste : [`audit-2026-11-06.md`](audit-2026-11-06.md) (en anglais).
Rappel des règles : U-Boot jamais ; un seul changement de noyau par écriture flash, propriétaire présent, noyau d'abord
démarré depuis la carte SD ; interrupteur `boot.conf` par défaut = comportement actuel ; entrée `test-queue.md`.

- **W — Wi-Fi.** Ce n'est ni l'économie d'énergie (mesurée `off`), ni la veille USB (`CONFIG_PM` absent), ni un
  balayage, ni le pays : les pings se perdent avec **0 retransmission radio** → réception (`rtl8xxxu` / hôte USB du
  patch 0003) ou blocage de la caméra. **W1 fait** : `scripts/wifi-diag.sh` (lecture seule, RAM, s'arrête seul),
  entrée `[wifi-diag]` : à lancer par le testeur ; il désigne W2 (blocage CPU), W3 (hôte USB, noyau via la carte SD),
  W4 (réception rtl8xxxu) ou W5 (routeur/canal ou artefact de mesure). Tout essai à chaud passera par un
  `wifi-try.sh` à retour automatique (conception dans l'audit).
- **S — Flash** *(2026-11-06, décisions du propriétaire : S1 jq, S1b `.gz`, S3 monvifd, S5 JS/HTML, S7 sons A-law **faits** pour la rc31 ; S2 shell **non** (lisible en ssh) ; S6 Bulma en rc32 ; S4 pas demandé)* (partition stack, la seule sous pression). Réécrire le shell en C/Rust/Zig **ne fait pas gagner de
  flash** (xz compresse le shell ~3,8x, le code ARM ~2,4x) : le C sert à la vitesse (R17). Gains réels, dans l'ordre :
  S1 retirer `jq` (deux scripts seulement, ~110-240 Ko EST), S1b liste blanche des `.gz` (41-287 Ko), S2 minifier le shell
  au build (`shfmt`, 90 Ko), S3 retirer `monvifd` (70 Ko ; `controlscripts/onvif` l. 30 a encore `monvifd` par défaut),
  S5 minifier JS/HTML (33-66 Ko ; `index.bundle.min.js` n'est pas minifié), S6 retirer Bulma (rc32, décidé, 29-102 Ko),
  S7 sons (15-37 Ko). S4 (certificats) demande l'accord du propriétaire. S14 noyau en dernier.
- **F — Fonctions.** F1 audio bidirectionnel de bout en bout (jamais testé), F2 cadence en basse lumière (10 img/s →
  15) **fait, à tester** (`LOWLIGHT_FPS_VALUE` 10/15/20 dans Réglages → Jour/nuit, rc32 `[tz-lowlight]`), F3 + F9 fuseau horaire
  dans l'assistant (les deux caméras sont en UTC) **fait, à tester** (étape « Fuseau horaire », même liste dans Réglages), F4 formatage de la carte / exFAT, F5 image
  (WDR, NR2 ; **confirmer avec le propriétaire**, exclu de #61 le 05/11), F6 bascules jour/nuit à l'aube, F10 pages lentes.
- **H — Matériel.** H1 fil d'envoi dans `tc100_rtsp` (cause de R16 ; défaut du lanceur firmware passé à 1 le 2026-11-09), H2 mode smart +
  pool 12M, H3 3D-NR (tester en 720p), H4 minuteries haute résolution — H2 à H4 d'abord sur le noyau de la carte SD ;
  H11 mesurer le temps de démarrage.
- **D — Docs contredites par le code** *(D1-D10 corrigés le 2026-11-06)* (sans risque) : D1-D10 de l'audit, dont **59.1 sans effet** (les options
  `WLAN_VENDOR_*` ne sélectionnent aucun pilote) et **58.2 faux** (`supervisor.sh` lance encore `auto-night-daemon.sh` et
  `button-watch.sh`).

## Nettoyage du dépôt (propriétaire, 2026-11-06)

Fait : historique git réécrit (identité `morgeek` seule, entrée de `test-queue.md`) ; fichiers morts ou historiques
supprimés de main (fixture lighttpd 2.x, `docs/ui-tests.md`, `tests/venctrace/`, `src/venctest/`, audit UI du 24/10, plan
d'installation du 24/10, artefacts R12-09 dont `scripts/isp-stat-dump.sh`, patch 4.4, `check_header.py`, workflow
`build-tc100rtsp-standalone.yml`, deux captures OpenIPC redondantes, `_archive_v3-drafts/`) ; docs remises à l'état de la
rc31 (sections historiques dans `history.md`) ; commentaires `libtc100fix` corrigés ; entrées closes de `test-queue.md`
archivées. Reste, à décider ou à faire :
- **rc32** : retirer Bulma (décidé) et `bin/monvifd` (décidé, avec la branche `monvifd` de `controlscripts/onvif` et
  les tests `test_onvifd`, `test_flash_image`, `test_rc28_defaults`).
- *Fait (rc32) : diag MQTT sur `/var/run/tc100_rtsp.stat` ; `clip_thumb.cgi` retiré ; chemins `/etc/jffs2` retirés ; liste des processus de la maquette refaite ; Bulma et `monvifd` retirés.*

## À FAIRE EN PREMIER — rc29 → rc30 (testeur, 2026-11-06 09:40) : consignes précises

*(2026-11-06, implémenteur : R19, R14, R18 et R20-U1/U3 faits — détail dans les entrées R plus bas ; rc30 lancée après CI verte, voir `test-queue.md`.)*

État des caméras au moment d'écrire : **.11 (IPCAM2) et .24 (IPCAM1) en 3.0.1-rc29**, depuis la flash, réglages
identiques sauf identité (IP, nom d'hôte, MQTT, GPIO IR-cut, enregistrement SD de la .24). Le testeur a remis à la main
trois réglages éteints par la mise à jour rc29 (jour/nuit automatique sur les deux, `REC_LOCAL=1` sur la .24) et a
relancé **en RAM** `syslogd` + `tc100-logfwd` sur les deux (perdu au prochain redémarrage). Le propriétaire installera
la rc30 par la mise à jour web, sur les deux caméras, sans carte SD.

### Règles pour ne pas avoir d'accident

1. **Ne rien défaire de ce que le testeur a corrigé ce jour** ; chaque correctif a un test qui doit rester vert :
   `1749475` + `cfed960` (WebRTC Chrome 157 : offre 12 Ko, ClientHello DTLS fragmenté), `7e3b1c8` + `8845166`
   (mise à jour : `halt` au lieu de `stop` pour `auto-night-detection`, `recording`, `motion-detection`), `bf6d15c`
   (syslog : options BusyBox). Tests : `tests/test_whep.py`, `tests/whep_chrome_interop.py`,
   `tests/test_audit_fixes.py` (classes `UpdateKeepsAutoDayNight`, `SyslogdOptionsExist`, `WhepAcceptsBrowserOffers`),
   `tests/test_audit_20261104.py` (`UpdateStopsWhatRestarts`).
2. **`stop` = choix de l'utilisateur, persistant ; `halt` = arrêt technique, sans toucher aux réglages.** Tout code qui
   arrête un service pour une raison technique (mise à jour, installation, manque de mémoire, profil, MQTT) appelle
   `halt` quand le service en a un (`auto-night-detection`, `recording`, `motion-detection`), sinon `stop`. Un service
   dont `stop` écrit un réglage doit recevoir un `halt` avant d'être appelé de façon technique (voir R19).
3. **Jamais de changement de valeur par défaut qui touche une caméra déjà installée** sans migration unique et notée
   (le modèle : `scripts/migrate-rc28-defaults.sh`). Ne pas réactiver ce que l'utilisateur a éteint.
4. **Ne pas toucher à U-Boot** ni à l'environnement de démarrage (règle du propriétaire).
5. **Image de base** : `bf6d15c` change `v3/buildroot/board/tc100/busybox.fragment` ; la rc30 doit sortir avec une
   image de base reconstruite (`build-base-rootfs.yml`, appelé par la release). Vérifier que la taille de BusyBox reste
   raisonnable (+ quelques Ko) et que `tests/fixtures/busybox-6.6-applets.txt` ne change pas (aucun applet ajouté).
6. Avant la release : `python3 -m unittest discover -s tests` vert en CI (en local, `test_httpfront_*` échoue hors CI
   dans le bac à sable du testeur, déjà avant ces commits), puis **contrôle de l'archive** (paragraphe « Vérifier la
   rc30 » plus bas). Ne pas lancer la release tant que R14 et R19 (risque de perdre un réglage ou une carte) ne sont
   pas faits ou explicitement reportés ici.

### Ordre conseillé

R19 (même famille que les correctifs du jour) → R14 (carte SD) → R18 (cause du redémarrage) → R20-U1 (Éteindre) →
rc30 → reste de R20, R17, R10, R12, R7, R16 après la rc30.

### R19 — arrêts techniques qui écrivent encore un réglage (à faire avant la rc30)

- `controlscripts/memory-guard` l. 138-148 `stop_service_if_running` appelle `"$script" stop` (l. 146) : avec
  `MEM_GUARD_CRITICAL_SERVICES` contenant `motion-detection` (défaut `config/boot.conf.dist` l. 117 ; `recording` dans
  d'anciennes configs, cf. `.24`), un manque de mémoire écrirait `mdenabled=0` / `REC_LOCAL=0` pour de bon. Faire :
  `if grep -q '^halt()' "$script" || grep -q '|halt)' "$script"; then "$script" halt; else "$script" stop; fi`
  (ou une liste fixe des trois services à `halt`) ; le relancement ensuite (l. 129 `restart`) remet le service.
  Attention : `halt` de `recording` ne fait rien (l'enregistreur est dans `tc100_rtsp`) ; si la garde mémoire veut
  vraiment couper l'enregistrement, il faut un arrêt en RAM (ex. fichier `/tmp/rec.pause` lu par `tc100_rtsp`), pas
  `REC_LOCAL=0`. Si c'est trop pour la rc30 : retirer `recording` et `motion-detection` des listes de la garde
  mémoire et le noter.
- `www/cgi-bin/action.cgi` l. 677 `stop_trimmed_runtime_services` et `scripts/action.d/system.sh` l. 252
  (`service_trim_on`) et l. 346, `scripts/mqtt-bridge.sh` l. 1732 (profil basse consommation) : ils arrêtent
  `motion-detection auto-night-detection night-mode` par `stop`. Ici c'est un **choix de l'utilisateur** (il a demandé
  le profil allégé) : garder `stop`, mais le dire dans le texte du bouton / de la commande (« éteint aussi la détection
  de mouvement et le jour/nuit automatique »). Ne pas changer le comportement sans le propriétaire.
- Test à ajouter : aucune boucle technique (`update66.sh`, `install66.sh`, `update.cgi`, `memory-guard`) n'appelle
  `stop` sur un service qui a `halt` (modèle : `UpdateKeepsAutoDayNight.test_update_and_install_halt`).

### R14 — réparation automatique de la carte SD (`SD_AUTO_REPAIR=1`)

Constat : `.24`, 64 Go FAT32 qui est l'ancienne carte de démarrage SD (`wifitest`, `bin`, `v3`…) ; à chaque démarrage
`fsck.fat` est tué par l'OOM (~24 Mo) à ~175 s ; la carte est de toute façon refusée par l'enregistreur.
- `v3/autorun-linux66.sh` l. 427-431 lance `sd-diag.sh repair` 60 s après le démarrage si le noyau a écrit « not
  properly unmounted ». `scripts/sd-diag.sh` `repair()` l. 90-115 fait `fsck.fat -a -w "$DEV"` sans autre garde que
  « la carte porte le firmware en cours ».
- À faire, dans `repair()` (et donc aussi pour le bouton « Réparation automatique ») :
  (a) **carte refusée = pas de réparation ni d'écriture** : reprendre la liste de `scripts/rec-storage.sh` l. 52
  (`wifitest uImage uimage root.sqsh4 usr.sqsh4 usr.jffs2`) dans une fonction commune ; monter en lecture seule
  (`mount -o ro`), tester, démonter ; si un de ces fichiers est là : réponse `{"ok":false,"state":"refused",...}` et
  rien d'autre. Ne jamais lancer `fsck -w` sur une carte de démarrage (c'est la carte de secours du propriétaire).
  (b) **mémoire** : avant le fsck, estimer le besoin (`taille de la partition / taille d'un cluster × 4 octets × 2`,
  lisible dans le secteur de démarrage FAT : `dd if=$DEV bs=512 count=1` octets 11-13 et 13) et ne pas lancer si
  > MemAvailable − 8 Mo ; dans ce cas, monter quand même (Linux monte une FAT « dirty ») et écrire l'état
  `dirty-not-checked` pour la page Enregistrement (texte : « vérifiez la carte sur un ordinateur »).
  (c) lancer le fsck avec `echo 1000 > /proc/self/oom_score_adj` (c'est lui qui doit partir, jamais `tc100_rtsp`).
  (d) après un fsck en échec ou tué : `rec-storage.sh resume` quand même (si la carte n'est pas refusée).
- Test : un `repair` sur une image FAT de test qui contient `wifitest` ne lance pas `fsck.fat` (stub qui note ses
  appels) ; un `repair` sans assez de mémoire (variable d'environnement pour simuler MemAvailable) ne le lance pas et
  monte la carte.
- Le propriétaire va formater la carte de la .24 : après la rc30 le testeur vérifie l'enregistrement sur mouvement.

### R18 — cause du redémarrage après une mise à jour web

- `v3/install/update66.sh` l. 136 fait `reboot` sans `reboot-tracker.sh intent` : le démarrage suivant est classé
  « unknown (no heartbeat recorded yet) » (les deux caméras, rc29). Ajouter, **avant** le `cfg-persist flush` de la
  l. 86 (sinon l'intention n'est pas dans la flash) :
  `sh /mnt/scripts/reboot-tracker.sh intent "web update to $(cat "$D/VERSION")" >/dev/null 2>&1`.
  Même chose dans `install66.sh` (`reboot` l. 115) et pour les `reboot` de `update.cgi` (l. 60, mémoire insuffisante, et
  l. 81, `discard` après arrêt des services).
- Sans carte SD le battement de cœur est en RAM (`/tmp/log`) : après une coupure, la cause est « unknown ». Facultatif :
  le copier dans `/mnt/config/log` à chaque sauvegarde voulue de `cfg-persist` (sans écrire la flash plus souvent).
- Test : `update66.sh` contient l'appel `intent` avant `cfg-persist flush` (ordre vérifié comme dans
  `UpdateStopsWhatRestarts`).

### R20 — interface (rapport complet : `docs/linux-port/webui-audit-2026-11-06.md`)

Pour la rc30, seulement :
- **U1 « Éteindre »** : retirer l'entrée du menu `www/index.html` l. 161 (`data-target="cgi-bin/action.cgi?cmd=shutdown"`)
  et sa traduction ; garder la commande `shutdown` côté serveur (`scripts/action.d/system.sh` l. 74, utile en ssh).
  Raison : la caméra s'éteint et reste injoignable jusqu'à ce qu'on la débranche.
- **U3** : retirer `setVal('lightweight_mode', …)` (`src/webui/index/95-settings-page.js` l. 163) et la ligne
  `LIGHTWEIGHT_MODE` de `set_advanced_tuning` (`scripts/action.d/video.sh` l. 242 et 252) ; garder la clé dans
  `config_exchange.cgi` l. 90 (compatibilité des exports). Revoir le texte du durcissement : en 3.0 il coupe FTP et
  Telnet, il n'y a pas de HTTPS.
- Le reste (D1-D6, U2, U4-U9) après la rc30, une proposition à la fois au propriétaire : ce sont des choix d'interface.
  Ne **rien retirer** de `boot.conf.dist` (U4) sans migration qui commente les clés.

### R17, R10, R12, R7, R16 — après la rc30

Détails dans les entrées R correspondantes plus bas ; rien d'urgent, aucun risque pour les réglages.

### Vérifier la rc30 avant de la donner au propriétaire

Dans l'archive `tc100-3.0.1-rc30-update.tar` (`unsquashfs stack.sqfs`, `zcat c66rd.gz | cpio`) :
- `ext/bin/tc100-whep` contient `rebuilt from fragments` ; `www/cgi-bin/whep.cgi` contient `-le 12000` ;
- `v3/install/update66.sh` : `for s in recording motion-detection auto-night-detection; do sh /mnt/controlscripts/$s halt`
  et l'appel `reboot-tracker.sh intent` ;
- `controlscripts/recording`, `motion-detection`, `auto-night-detection` ont `halt` ;
- `scripts/common_functions.sh` `syslogd_start` contient le repli `unrecognized option: [Df]` ;
- dans le rootfs (c66rd.gz), `bin/busybox syslogd -D -f /dev/null --help` sous qemu-arm ne dit pas
  « unrecognized option ».
Puis entrée `test-queue.md` « rc30 à installer » avec le md5 de l'archive. Le testeur contrôle ensuite sur les deux
caméras : `daynight=2` et `REC_LOCAL` / `mdenabled` inchangés après la mise à jour, `syslogd` + `tc100-logfwd` en marche
et des lignes reçues par 192.168.77.23, `reboot-history.log` « intended: web update », WebRTC dans Chrome, carte SD de la
.24 (formatée) enregistrée sur mouvement sans OOM.

## À FAIRE — après la rc31 sur la .11 (testeur, 2026-11-06 14:55)

R22. [x] *(fait, `[r22-cache]` : plus de `Last-Modified`)* **Cache du navigateur après une mise à jour** : `httpfront` sert `index.html` (et les autres `.html`) sans
    `Cache-Control` ; Chrome les réutilise sans revalider (fraîcheur heuristique d'après `Last-Modified`) et montre
    l'ancienne interface après la mise à jour (rc29 → rc31 sur la .11 : Bulma de la rc29 jusqu'au rechargement forcé).
    À faire dans `src/httpfront` : `Cache-Control: no-cache` pour `*.html` et les réponses des CGI (revalidation par
    `ETag`, 304 bon marché) ; les fichiers marqués `?v=<empreinte>` (bundles, CSS, i18n) peuvent garder un long cache
    (`max-age=31536000, immutable`). Test : en-têtes de `index.html` et d'un `?v=` ; la page Pico apparaît après une
    mise à jour sans rechargement forcé.
R23. [x] *(corrigé par le testeur en `e5a1c05`)* **`tc100-logfwd` mourait à sa première ligne** (`__isoc99_sscanf`,
    `__ctype_b_loc`), `libnetacl.so` importait `__isoc23_strtol` : syslog distant jamais fonctionnel avec la build CI
    (rc28-rc31). Ne plus utiliser `sscanf` / `strto*` / `is*()` / `to*()` dans les programmes à libc de remplacement
    (le test et `check-libc-data-imports.sh` le refusent). À livrer dans la rc32 ; le testeur vérifie que
    192.168.77.23 reçoit.
R24. [x] *(fait, `[rc32-fixes]`)* Direct : « Live fetch error: Erreur HTTP 503 » dans la console quand le WebRTC prend la main (le repli MP4
    `live.cgi` est refusé, un seul lecteur MP4) : sans effet visible ; ne pas lancer le MP4 quand le WebRTC est établi,
    ou ne pas l'écrire en avertissement.

R25. [x] *(fait, `[rc32-fixes]` : montage en lecture seule d'abord, verrou ; **pas suffisant** : la vraie cause était `flashmode-prep.sh`, corrigée par le testeur en `d2ee15f`, à livrer en rc33)* **Carte refusée mais restée montée en écriture** (IPCAM1, rc31, test-queue 15:15) : `scripts/rec-storage.sh`
    `_mount_card` (l. 40-66) n'est pas protégé contre deux appels en même temps, et `_mounted` (l. 42) accepte une carte
    déjà montée sans vérifier les fichiers de démarrage ; le `umount` du refus (l. 54) peut échouer (occupé) sans que
    personne le voie. À faire : verrou (`mkdir /tmp/rec-storage.lock`, comme `speaker-play.lock`) autour de
    `_mount_card` ; `_mounted` vrai seulement si la carte montée n'a pas de fichier de démarrage ; si le `umount` échoue,
    `mount -o remount,ro` puis réessayer, et le dire dans `/tmp/sd-diag.status`. Test : deux `_mount_card` lancés en
    même temps sur une image FAT avec `wifitest/` → la carte n'est jamais laissée montée en écriture.
R26. [x] *(fait, `[rc32-fixes]` : repère en RAM, confirmation si plus ancien)* **Dossier de travail de la mise à jour sur la carte** : `www/cgi-bin/update.cgi` l. 9 prend
    `/mnt/sd/tc100-3/update` quand une carte vfat est montée ; un paquet ancien qui y reste (avec `ok`) est annoncé
    « staged » et peut être installé (rc28 sur une caméra en rc31). En mode flash, travailler dans `/tmp/update66`
    (ou effacer `ok` à chaque démarrage, et refuser d'installer une version plus ancienne que l'actuelle sans
    confirmation explicite).

R27. [x] *(outil corrigé par le testeur, `e4b1ec9` : `gap_ms` = dépassement du `sleep` seul, nouvelle colonne `work_ms`, fraction de `/proc/uptime` plus lue en octal — « 0.05 » donnait 40 ms et « 0.08 » faisait échouer le calcul, d'où les écarts de 868 s ; `summary` inchangé ; tests. Reste : la mesure de l'autre côté, avec le propriétaire)* **`wifi-diag.sh` (rc31, 2 h sur la .11, test-queue 17:05)** : la réception et l'USB ne se figent jamais pendant
    les pertes (9,7 % des pings) ; corriger l'outil (le délai d'attente d'un ping perdu compté comme « stall », seuil
    300 ms sous le coût de la boucle à HZ=100 (~190 ms), écarts énormes mal lus dans `summary`, ~1,28 s par ligne)
    puis mesurer de l'autre côté (ping de la .11 vers la .24, et depuis la box) pour situer la perte.

## FAIT (rc28) — constats du testeur sur la rc27 (.11, 2026-11-05 soir) → rc28

Détails et mesures : `test-queue.md`, entrées du 2026-11-05 19:35 et 20:40. La .11 tourne en rc27 avec des binaires
corrigés **superposés en RAM** (perdus au prochain redémarrage) : la rc28 est urgente.

R1. [x] *(rc28 publiée par le testeur, `8131144`, installée sur la .11 le 2026-11-05 ~23:45 ; contrôles : test-queue 2026-11-06 00:00)* **Publier la rc28** avec, au minimum : `0bc967c` (onvifd/supervisord sans variable libc), `7618d73` (whep :
    paquets RTP de 1412 octets), le point R2, et un `tc100-whep` reconstruit (image de base, `build-base-rootfs` lancé à
    la main le 2026-11-05 ~20:35 : vérifier qu'il est vert et que le build de la rc28 prend bien cette image).
R2. [x] *(fait, `[rc28-fixes]`)* **Annuler `RTSP_PACING_US=100` par défaut** (`cf4960b`, `v3/linux66-sd/rtsp-launch.sh`) : noyau `CONFIG_HZ=100`
    sans minuterie haute résolution (`/proc/timer_list` : résolution 10 ms) → `usleep(100)` dort ≥ 10 ms ; le pacing
    ne touche que les clients **UDP** et dort dans la boucle principale (un seul fil) après chaque paquet : un client
    UDP plafonne vers 100 paquets/s (< 1,6 Mbit/s) et retarde la capture pour tous. Un vrai lissage demanderait
    `CONFIG_HIGH_RES_TIMERS=y` ou un envoi par lots sans `usleep`, mesuré sur caméra.
R3. [x] *(contrôle CI ajouté : `tests/check-libc-data-imports.sh` sur les `imports.txt`, `[rc28-fixes]`)* **`tc100-onvifd` plantait au démarrage** (corrigé par le testeur, `0bc967c`) : la libc factice de ces Makefiles
    déclare tout import comme une fonction, donc **aucune variable libc** (`stderr`, `stdout`, `optarg`, `environ`,
    `timezone`…) dans `src/tc100rtsp`, `src/mqttd`, `src/onvifd`, `src/supervisord` : le test
    `tests/test_audit_fixes.NoLibcDataImports` le vérifie désormais. Contrôle à ajouter en CI : `readelf --dyn-syms` des
    binaires ARM contre une liste des symboles OBJECT de la uClibc (aucun import de donnée).
R4. [x] *(clos par le testeur le 2026-11-06 : WebRTC validé dans Chrome 157 depuis la flash en rc29, rc31 et rc32)* **WHEP sans vidéo** (corrigé par le testeur, `7618d73` ; image de base reconstruite (run 42089030516) et binaire validé sur la .11 le 2026-11-05 21:30 : 18 img/s reçues par aiortc, voir test-queue) : `on_video()` jetait tout paquet > 1400 ; le test
    d'interop découpe maintenant comme `tc100_rtsp` (échoue avec l'ancien code). Sur caméra : retester avec la rc28
    (aiortc : images reçues, page web : direct WebRTC, retour MP4 si échec). Point d'UI à vérifier : si le WebRTC
    s'établit mais **sans image**, la page doit aussi retomber sur le MP4 (sinon direct noir avec le son). *(2026-11-05 soir : corrigé, la page exige `videoWidth > 0` et compte les images décodées, `[rc28-fixes]`)*
R5. [x] *(fait pour les 15 scripts sans `restart`, test pour tous, `[rc28-fixes]`)* **`controlscripts/auto-night-detection` n'a pas de `restart`** (seulement start/stop/status/health) : un
    `restart` (Services, passage `SUPERVISOR_IMPL`) ne fait rien. Ajouter `restart` (stop puis start), vérifier les
    autres scripts de service.
R6. [x] *(fait, plus la taille 720p, `[rc28-fixes]`)* **`controlscripts/onvif` plafonne les fps annoncés à 15** (`FPS0=15` « unless the file says less ») alors que
    les flux tournent à 25 : même défaut que `frigateyaml` corrigé en `64fa7a2`. Annoncer la valeur réelle.
R7. [~] *(main: commit helper skips unchanged files and global sync in flash mode; camera timing still pending)* **Import JSON plus lent** : 20-25 s pour 144 valeurs en rc27 (12-15 s pour 123 en rc25) et la capture tombe à
    11-17 img/s pendant l'import. The import now avoids rollback copies for unchanged files and skips global `sync` when
    `/mnt/config` is the flash-mode tmpfs; SD mode keeps both durability syncs. Measure first and repeated imports on both cameras.
R8. [x] *(2026-11-05 soir, consigne du propriétaire « active tous les items codés » : tout activé par défaut, migration unique pour les caméras installées, entrée `[rc28-defaults]` ; risque principal : `RTSP_ABR`)* **Garder sur la .11 et en faire les défauts si la nuit est bonne** (propriétaire : « si tout est concluant on
    garde ») : `SUPERVISOR_IMPL=c`, `MQTT_DISCOVERY_IMPL=c`, `RTSP_ALSA_DIRECT=1` (validés le 2026-11-05 : découverte
    identique octet pour octet, plus d'`arecord`, son réel), `ONVIF_IMPL=c` (validé avec le binaire corrigé). WHEP
    après R4. Bilan de nuit du testeur le 2026-11-06 au matin.

R9. [x] *(rc29 depuis la flash : OK, 20 img/s de jour, 2026-11-06 08:10)* *(validé dans Chrome 157 sur la .11 le 2026-11-06 01:05 avec les binaires en RAM : WebRTC 640x360 à 10 img/s de nuit ; reste la rc29)* *(2e cause trouvée et corrigée en `cfed960` : ClientHello DTLS 1.3 + ML-KEM fragmenté, mbedTLS 2.28 → -0x7900 ; voir test-queue 2026-11-06 00:20 ; mettre `tests/whep_chrome_interop.py` en CI)* **WebRTC refusé par Chrome (413)** — corrigé par le testeur en `1749475` (offre Chrome 157 = 7607 octets > 6000 ;
    limite 12000 commune à `whep.cgi` et `tc100-whep`, tampon 16 Ko). Il faut un `tc100-whep` reconstruit (image de base)
    → **rc29** ; le testeur revalide P7 dans Chrome. Vérifier aussi Firefox / Safari (offres de taille voisine).
R10. [~] **T9 : client RTSP muet fermé après ~31 s**. `tc100_rtsp` has two distinct deadlines: 30 s until a request
    passes authentication (`OPTIONS` alone does not count), then 60 s idle for an authenticated non-playing client.
    Closure logs now name the active deadline and elapsed time; reproduce both cases on camera and confirm Frigate stays connected.
R11. [x] *(rc29 : connexions muettes fermées en < 4 s, 503 au-delà de 8 par IP)* **T8 : httpfront garde indéfiniment les connexions muettes** (72/80 encore ouvertes après 30 s ; pas de
    gêne mesurée) : ajouter un délai de lecture de l'en-tête (10-15 s) et un plafond si ce n'est pas déjà le cas.
R12. [~] `state.cgi?daynight` took 7.2 s once just after boot, then 0.3 s; no repeatable blocking operation was found in
    the handler. It now shares the short response cache added for R17; measure the first request after boot and the next
    request on rc33. If the first request is still slow, capture its timing before changing the handler.
R13. [x] *(rc29 de jour : ~22 img/s, suit la capture)* Repli MP4 du direct observé à ~1,8 img/s (nuit, 640x360) : vérifier la cadence attendue de ce mode.

R14. [x] *(fait pour la rc30, `[rc30]` : `scripts/sd-diag.sh` `repair()` — (a) carte de démarrage / d'installation (même liste que `rec-storage.sh`, regardée sur `/mnt/sd` ou après un montage en lecture seule) : réponse `refused`, ni fsck ni écriture ni éjection ; (b) besoin estimé à 12 octets par cluster d'après le secteur de démarrage FAT (~24 Mo pour 64 Go en clusters de 32 Ko) : pas de fsck si > MemAvailable − 8 Mo, la carte est remontée telle quelle et l'état `dirty-not-checked` s'affiche sur la page Enregistrement (`sd_card_info` champ `diag`) ; exFAT : pas de fsck.fat ; (c) `oom_score_adj` 1000 pour fsck ; (d) `resume` après un fsck en échec ou tué. Tests `SdRepairGuards`)* **Réparation automatique de la carte SD (`SD_AUTO_REPAIR=1`, défaut rc28) : OOM et carte refusée** (IPCAM1, rc28,
    test-queue 2026-11-06 08:00). (a) `sd-diag.sh repair` passe `fsck.fat -a -w` sur une carte que `rec-storage.sh`
    refuse ensuite (fichiers de démarrage `wifitest`…) : ne rien réparer (ni écrire) sur une carte refusée ; faire le
    même test avant le fsck. (b) `fsck.fat` sur une FAT32 de 64 Go prend ~24 Mo et l'OOM le tue : estimer la mémoire
    (taille de la FAT × 2) avant, et sinon monter quand même la carte (Linux monte une FAT « dirty ») en le signalant
    dans la page SD ; donner `oom_score_adj` 1000 au fsck. (c) Après un fsck en échec, la carte doit être remontée
    (`rec-storage.sh resume`) si elle est acceptable.

R15. [x] *(corrigé par le testeur en `7e3b1c8`, puis `8845166` pour `recording` (REC_LOCAL=0) et `motion-detection` (mdenabled=0) ; à revalider à la prochaine mise à jour)* **La mise à jour coupait le
    jour / nuit automatique** : `update66.sh` / `install66.sh` / `update.cgi` appelaient `auto-night-detection stop`,
    qui écrit `daynight=3` (manuel, persistant) depuis que la rc28 fournit `rwconf`. Nouveau verbe `halt`. Vérifier
    s'il reste d'autres `stop` « techniques » qui écrivent un réglage utilisateur (`service_trim`, `mqtt-bridge.sh`
    l. 1734, `action.cgi` l. 680 : voulus par l'utilisateur ? à documenter).

R16. [~] *(code fait derrière `RTSP_SENDER_THREAD`; le lanceur firmware met 1 par défaut depuis le 2026-11-09, tandis qu'un binaire lancé seul reste à 0 si la variable manque. Le test caméra reste ouvert ; `[sender-thread]`, test-queue)* *(perf, après la 3.0.1)* **Chaque client RTSP en plus retire des images à la capture** (T2 de jour, rc29,
    test-queue 2026-11-06 08:35 : 1 client 24,7 img/s, 2 clients ~23, 4 clients ~18 ; `snd_ms` ~250-300 / 5 s par
    client, dans la boucle de capture, encodeur à ~3,8 s / 5 s). Pistes : mise en paquets RTP une seule fois par image
    et par flux (le même entrelacement TCP pour tous les clients qui ont les mêmes canaux), ou envoi dans un fil à part
    pour que la capture n'attende jamais l'envoi. Mesurer avec les mêmes 4 clients.

R17. [~] *(testeur 2026-11-06 soir, `fd1ae6a` : scan de Services à froid 5,56 → 1,43 s (.11) et 6,64 → 1,16 s (.24), `boot.conf` lu une fois par awk au lieu de ~7 boucles shell ; même JSON. `fullconfig` à froid reste ~3,2 s : profil sur la .11 = préambule 0,30 s, chargement de `boot.conf` 0,72 s (une version awk + eval fait 0,60 s, pas retenue), autres fichiers ~0,4 s, puis le `printf` final et ses ~134 `$(…)` (~8,5 ms par fork) ~0,85 s ; piste si besoin : `get_cfg` qui affecte une variable au lieu d'`echo` dans un `$(…)`.)* *(rc32 .11 : 2e appel rapide — `fullconfig` 3,35 → 0,40 s, `allstates` 8,1 → 0,24 s, `md_zones_info` 1,84 → 0,48 s ; 1er affichage de Services encore 4,7 s)* **Pages lentes** (rc29, test-queue 2026-11-06 09:00) : `scripts.cgi?cmd=allstates` 7,3-7,7 s et `scripts.cgi`
    jusqu'à 11 s (page Services : un `status` par script), `state.cgi?cmd=fullconfig` 3-5,6 s, `dashinfo`, `isp_tune`,
    `md_zones_info` 1,2-1,5 s. Main now caches `fullconfig`, `daynight`, `isp_tune`, `dashinfo` and `md_zones_info` responses briefly;
    allstates timestamps after the scan and serves a recent stale snapshot while refreshing in the background. Measure cold,
    warm and post-change requests on camera; first cache misses are still synchronous.
R18. [x] *(fait pour la rc30, `[rc30]` : `update66.sh` écrit l'intention « web update to <version> » avant `cfg-persist flush`, avec `REBOOT_TRACKER_KEEP_CARD=1` (nouveau : l'intention ne remonte pas la carte en lecture seule, les sauvegardes de flashw y vont encore ; `update66.sh` la remonte lui-même avant `reboot`) ; `install66.sh` (« SD install of … », dans `/mnt/config/log` avant la copie des réglages) ; `update.cgi` (mémoire insuffisante, abandon). Battement de cœur sans carte dans `/mnt/config/log` : pas fait (facultatif). Tests `RebootAfterUpdateHasAnIntent`)* `reboot-history.log` classe le redémarrage d'une mise à jour web « unknown (no heartbeat recorded yet) » :
    `update66.sh apply` doit écrire l'intention (`reboot-tracker.sh intent "update: <version>"`) avant le
    `cfg-persist flush`, et le battement de cœur sans carte SD pourrait aller dans `/mnt/config/log` à chaque
    sauvegarde voulue (sans écrire la flash plus souvent).
R19. [x] *(fait pour la rc30, `[rc30]` : `memory-guard` `stop_service_if_running` appelle `halt` pour un service qui en a un. Constat en passant : la garde testait `/var/run/<service>.pid`, que ni `motion-detection` (`detection-monitor.pid`) ni `recording` n'écrivent : elle ne les arrêtait donc pas jusqu'ici. Profil allégé / `service_trim_on` / profil MQTT : `stop` gardé (choix de l'utilisateur), dit dans le message de réponse et en commentaire. Tests `TechnicalStopsUseHalt`)* Autres arrêts « techniques » qui écrivent un réglage : `memory-guard` (`MEM_GUARD_CRITICAL_SERVICES` contient
    `recording motion-detection` : un manque de mémoire couperait l'enregistrement pour de bon), `service_trim`
    (`system.sh` l. 252, `action.cgi` l. 680), `mqtt-bridge.sh` l. 1734 : utiliser `halt` quand ce n'est pas un choix
    de l'utilisateur.

R20. [x] *(rc32, `[ui-r20]`, entrée de `test-queue.md` : D1-D6, U2, U4-U9 faits, aucune fonction retirée ; U4 par la migration `scripts/migrate-rc32-unused-keys.sh` qui commente les clés dans `boot.conf` ; reste à vérifier sur caméra. Tests `tests/test_ui_r20.py`.)* *(rc30 : U1 « Éteindre » retiré du menu (commande `shutdown` gardée côté serveur) et U3 `lightweight_mode` retiré du JS et de `set_advanced_tuning` (clé gardée dans `config_exchange.cgi`) ; le texte du durcissement disait déjà « Telnet, FTP and SSH refuse to start » : inchangé. Tests `WebUiRc30Cleanup`. Le reste après la rc30)* **Audit de l'interface (rc29)** : `docs/linux-port/webui-audit-2026-11-06.md`. Tout est câblé (124 champs,
    53 commandes) ; à traiter : doublons D1-D6 (Jour/nuit en double, deux « Redémarrer », 4 mécanismes de sauvegarde,
    Telegram en deux endroits), inutiles / trompeurs U1-U9 (« Éteindre » qui rend la caméra injoignable, « Vider le
    cache mémoire », texte du durcissement + `lightweight_mode` fantôme, clés `boot.conf` 2.x sans lecteur,
    `autostart/cpu-scaler` ignoré, « 25+ Discovery Nodes », colonne « Quality » en dBm, âge de `web-server`, seuils
    jour/nuit des deux méthodes affichés ensemble, lien manquant depuis l'alerte « identifiants par défaut »).
R21. [x] *(clos le 2026-11-06 : rc32 sur les deux caméras, `syslogd -D -f` et `tc100-logfwd` démarrés seuls au boot, voir aussi R23)* *(corrigé par le testeur en `bf6d15c` ; relancé en RAM sur les deux caméras ; demande l'image de base reconstruite, rc30)* **syslog mort quand le renvoi
    est actif** : `syslogd -D -f` refusé par la BusyBox de la base → plus de `/var/log/messages` ni de syslog distant.
    Demande l'image de base reconstruite (rc30) ; à vérifier : `ps` montre `syslogd` et `tc100-logfwd`, le serveur
    192.168.77.23 reçoit.

## PLAN DE TEST jusqu'au tag 3.0.1 — ce qui n'a jamais été testé sur caméra (testeur, 2026-11-05 20:00)

Validé par le propriétaire. À exécuter sur la rc28 (après R1-R4), sur la .11 puis la .24 passée elle aussi en rc28.
T = testeur seul, à distance ; P = demande le propriétaire (action physique ou appareil à lui). Pour chaque point :
l'implémenteur vérifie que la fonction est prête (interrupteur, doc, critère), le testeur mesure et consigne dans
`test-queue.md`, la case est cochée ici.

**Stabilité et charge (T)**
T1. [ ] Endurance **7 jours** sur les deux caméras, toutes les nouvelles implémentations actives : pas de redémarrage
    non voulu, MemAvailable stable (PSS par processus au début et à la fin), CMA, écritures flash via `cfg-persist`
    (nombre par jour), pertes Wi-Fi, images sautées.
T2. [x] *(rc28 de nuit 10 img/s et rc29 de jour 25 img/s : 0 perte ; débit de capture réduit par client, R16)* Charge : 2, 3 puis 4 clients RTSP en même temps (chute de fps connue), multiview ouvert dans plusieurs
    navigateurs, Frigate + ONVIF + WebRTC simultanés sur un seul cœur (fps de capture, charge, latence du direct).
T3. [x] *(rc29 : .24 alignée sur la .11 le 2026-11-06)* `.24` en rc28 avec les mêmes réglages que la .11 (seules l'IP et l'identité matérielle diffèrent).

**Mises à jour et reprise (T)**
T4. [~] *(rc29 .24 : paquet au hasard, paquet abîmé (md5), sans CSRF : refusés, caméra intacte ; écriture flash refusée non testée)* Mise à jour web qui échoue (fichier corrompu, écriture flash refusée) : réessais sans redémarrage (B1/B3),
    caméra intacte et joignable.
T5. [ ] Mode sans échec : 3 démarrages ratés → boot-guard, interface accessible avec mot de passe, retour normal.
T6. [~] *(lecture seule : cfga / cfgb valides sur les deux ; retour arrière non provoqué)* Retour à la configuration précédente (cfga/cfgb) après une config cassée.

**Sécurité (T)**
T7. [ ] *(bloqué à distance : même IP que le propriétaire)* Limite d'essais de mot de passe du web (`WEB_LOCKOUT`) : blocage, déblocage, sans gêner Frigate/HA.
T8. [x] *(rc28 .11 : OK, voir R11)* `httpfront` face à une avalanche de connexions muettes (R2 de l'audit) : la caméra reste joignable.
T9. [x] *(nuit complète rc28 : Frigate connecté sans coupure ; client muet coupé à 31 s : R10)* Expiration des clients RTSP inactifs (`2dcea97`) : **Frigate en TCP n'est jamais déconnecté** (une nuit),
    un client muet après SETUP l'est.

**Fonctions rc27 jamais activées (T, une à la fois, avec retour arrière noté)**
T10. [ ] Flux principal **720p** (patch noyau 0016) : image, fps, débit, Frigate.
T11. [ ] **Mode smart** de l'encodeur avec le noyau `venc_pool` 12M (#9) : critères de #9.
T12. [ ] `RTSP_ABR=1` (débit adaptatif), `RTSP_MD_ENC=1` (mouvement par l'encodeur), `PRIVACY_SCREEN`,
     `IDLE_WHEN` (fps réduits sans spectateur / la nuit), `TIME_HTTP_FALLBACK` (NTP bloqué), `POWER_HZ=auto`,
     `RTSP_AUDIO_HPF/AGC/DUCK`, `MIN_SWITCH` jour/nuit, `BOOT_SOUND`, `WIFI_AIM`, `NET_GUARD_SOFT`.
T13. [~] *(rc29 : abonnement PullPoint, messages d'état, désabonnement OK sur les deux ; mouvement réel avec HA à voir)* Événements de mouvement **ONVIF** (PullPoint) vus par Home Assistant (avec P5).

**Matériel (P)**
P1. [ ] Anti-masquage avec la main (correctif `a23b217` jamais retesté) : `tamper_active=1` après ≥ 6 s, retour à 0.
P2. [ ] Bouton reset avec `tc100-supervisord` (appui court / long : actions attendues).
P3. [ ] LED (avant, rouge, IR), IR coupé derrière une vitre (`IR_LED_MODE=off`), page `hardware.html` complète.
P4. [ ] Haut-parleur : push-to-talk du navigateur, audio bidirectionnel depuis HA / Frigate / go2rtc (ONVIF backchannel).

**Réseau (P)**
P5. [ ] RTSP en **UDP** dans VLC (confirme R2 / pacing), intégration ONVIF de Home Assistant, un NVR tiers (Synology
    Surveillance Station ou Blue Iris).
P6. [ ] Point d'accès Wi-Fi de secours (bouton reset 3-7 s) et Wi-Fi par `wifi.txt` sur la carte.
P7. [x] *(2026-11-06 : OK dans Chrome 157 après `1749475` + `cfed960`, binaires en RAM ; à reconfirmer en rc29)* Direct **WebRTC** dans le navigateur du propriétaire (après R4), retour MP4 si échec.

**Carte SD, sur la .24 (P pour poser / retirer la carte, T pour le reste)**
P8. [ ] Enregistrement, frise (`view_records.html`), pré-enregistrement, `REC_KEEP_EVENTS`, réparation automatique
    (`SD_AUTO_REPAIR`), plus de « not properly unmounted » après un redémarrage voulu, sons personnalisés,
    sauvegarde / restauration complète, retrait de la carte à chaud.

**Notifications (P : compte ntfy / Telegram du propriétaire)**
P9. [ ] ntfy ou webhook, Telegram, image envoyée sur alerte (`NOTIFY_BURST`), `MQTT_SNAPSHOT_ON_EVENT`.

**Risqué (P, en dernier, sur une caméra récupérable par la carte SD)**
P10. [ ] Coupure de courant pendant une mise à jour web : la caméra redémarre sur l'ancienne version ou se récupère.

## P0 — rc26, avant le tag 3.0.1

1. [x] **Publier une rc26** avec ce qui est sur `main` depuis la rc25, en particulier `3193705` + `9853759` : arrêt du
   pont MQTT en C (`stop` laissait le démon tourner, un deuxième démon démarrait avec le même client id, `availability`
   basculait toutes les 2 s). Aujourd'hui le correctif n'existe sur la .11 qu'en RAM.
   *Fait : rc26 publiée (build `e0020a5`), relue et téléchargée par le testeur le 2026-11-04 20:15 ; installation sur
   la .11 prévue. Tout ce qui est sur `main` depuis le 2026-11-05 (voir le résumé ci-dessus) demande une **rc27**.*
2. [x] **Supprimer les sous-shells qui restent en mémoire** (~0,3 Mo, aucun C à écrire) :
   *Fait le 2026-11-05 pour le pont MQTT (`( exec "$BB" nohup … ) &`, `$!` = le démon, shell et C). La boucle getty
   de `S39tc100` reste : elle relance la console série.*
   - `controlscripts/mqtt-bridge start` : `run_busybox nohup … &` garde un `sh mqtt-bridge start` vivant (217 Ko PSS)
     parent du démon. Proposition : `( exec "$BUSYBOX_BIN" nohup "$BIN" … ) &` (ou `nohup "$BIN" … &` direct) : `$!`
     devient alors le pid du démon lui-même, ce qui règle aussi la cause du point 1 ; idem pour le pont shell.
   - `/etc/init.d/S39tc100 start` reste vivant après le démarrage (90 Ko PSS) : `exec` sur la dernière commande ou
     ne pas attendre.
     *Vérification (implémenteur, 2026-11-04 nuit)* : ce processus est la boucle `( while :; do /sbin/getty …; done ) &`
     de `S39tc100` (même ligne de commande que le script), qui relance la console série : elle est nécessaire. La
     redirection ajoutée en rc26 (`</dev/null >/dev/null 2>&1` sur l'autorun) ne la supprime pas, et le CHANGELOG rc26
     qui annonçait ~0,3 Mo gagnés est corrigé. Pour la supprimer : une ligne `respawn` de getty dans `/etc/inittab`
     (que `build-rootfs66.sh` retire aujourd'hui pour laisser S39 choisir entre login et `consoleshell`). Côté MQTT,
     la proposition `( exec … nohup "$BIN" … ) &` reste valable : `run_busybox` est une fonction, le sous-shell
     lancé par `&` attend le démon.
3. [x] **Points ouverts de la checklist** (*D8 fait le 2026-11-05, voir `audit-2026-11-04.md` §7*) : W4 (assistant sans jeton CSRF), B3 (`flashw -m` compare le fichier à
   lui-même, avec B1), D8 (passe de documentation : `api.md` cite encore HTTPS et `set_web_mode`, `wifi_set_country`
   non documenté…). B1 et W4 : *décision du propriétaire le 2026-11-05 soir : les deux dans la prochaine RC* (B1 + B3 : jusqu'à 3 essais par partition, plus de redémarrage automatique après un échec ; W4 : jeton CSRF exigé par l'assistant). Faits le 2026-11-05 soir, entrées `[b1-update]`, `[w4-wizard]` (à essayer sur caméra). *Testeur 2026-11-06 soir (rc32) : **W4 validé** sur les deux caméras — POST à `wizard.cgi` sans jeton ou avec un faux jeton → 403 `csrf_invalid`, rien d'appliqué. B3 relu (`sum_of` lit `MD5SUMS`, refus si absente, `tests/test_b1_w4.py` OK) : vérifié en vrai à la prochaine mise à jour web (rc33).*
4. [x] **Retirer la mention « CVE-2026-98432 »** de l'entrée rc24 et de la checklist : mention retirée.
5. [x] **Petits restes de config** :
   - `boot.conf.dist` : `MEM_GUARD_SOFT_SERVICES=""` nettoyé ;
   - `config/autostart/memory-guard` retiré du dépôt (`MEM_GUARD_ENABLE=0` est le switch unique) ;
   - `mqtt.conf` : documenté la règle de dérivation du topic root basée sur le hostname (`_mb_slug`).
     *Coché à tort le 2026-11-04 (relecture du testeur, 20:15) ; fait réellement le 2026-11-05 : commentaire au-dessus de
     `MQTT_CLIENT_ID` / `MQTT_TOPIC_ROOT` dans `config/mqtt.conf.dist`.*
6. [x] **Plans de test : mesurer la RAM en PSS** (*règle ajoutée en tête de `test-queue.md` le 2026-11-05*) (`/proc/<pid>/smaps_rollup`), pas en RSS : le critère « RSS du
   démon bien en dessous des 5,7 Mo » comparait du code busybox partagé compté 7 fois (gain réel du pont C ≈ 0,9 Mo).
7. [ ] **Tests restants avant le tag** (testeur + propriétaire) : anti-masquage avec la main ; SD sur la .24 (plus de
   « not properly unmounted » après un redémarrage voulu) ; notification ntfy ou Telegram réelle ; RTSP en **UDP**
   (non testable depuis la VM du testeur, NAT : à faire par le propriétaire avec VLC ou Frigate) ; nuit en mode
   MQTT C (soak en cours sur la .11).
   *2026-11-05 : nuit MQTT C **validée** (une nuit ; une deuxième sur la rc26 était conseillée, le défaut a déjà changé) ;
   SD de la .24 **échec** (encore sale après la mise à jour web : voir #41) ; anti-masquage, ntfy / Telegram et RTSP UDP
   restent à faire.*

## P1 — 3.0.2 (fiabilité et image)

8. [x] **Support natif d'une résolution intermédiaire 720p (1280×720)** :
   *Fait le 2026-11-05 : il fallait aussi le noyau (patch 0016 : le pilote recadrait à la taille demandée, donc un
   coin de l'image ; il recadre maintenant la fenêtre 1080p entière et l'ISP met à l'échelle). Clé `[0] mainres`
   (720 / 1080) et non `width` / `height`, que des profils de compatibilité remplissaient déjà de 1280x720.
   Test : entrée `[720p]` de `test-queue.md`.*
   - Rendre la géométrie du flux principal configurable dans `tc100_rtsp` (`main_w`, `main_h`, options `-W`/`-H` ou `RTSP_WIDTH`/`RTSP_HEIGHT`).
   - Mettre à jour `rtsp-launch.sh` pour lire `[0] width` et `[0] height` dans `rtspserver.conf` et passer les arguments.
   - Adapter `scripts/action.d/video.sh` (`cmd=set_video_params`) pour accepter `video_size0=1280x720` (au lieu de forcer `1920x1080`).
   - Ajouter le sélecteur de résolution dans l'interface Web (`Settings → Main stream`, 1080p / 720p).
   - Gains : ~45 % de pixels en moins, soulage la bande passante bus DMA, l'encodeur matériel et libère ~1,7 Mo par trame NV12.

9. [ ] *(« #9 smart »)* **Build noyau pour le mode smart de l'encodeur** (essai sur la .11) *(2026-11-05 : la CI construit ce noyau
   de test à la demande, entrée `[smart-pool]` de `test-queue.md` ; reste l'essai)* : valeur par défaut compilée
   `ak39_venc.pool=12M` (patch 0015 ; le paramètre est `0444` et la ligne de commande vient du bootloader : pas de
   U-Boot). Puis `[0] vbr=1` + `[0] smart=1` (mode 1 seulement). Critères : `smart mode 1 (long-term reference)`
   dans le log, pas de `alloc dma … failed`, serveur vivant 24 h, MemAvailable ~2,4 Mo plus bas, débit et qualité
   comparés à la .24.
9. [ ] *(« #9 Wi-Fi » ; mesure `[wifi-diag]`, audit 2026-11-06 partie W)* **Pertes Wi-Fi** (7-11 % des mesures la nuit rc23, indépendantes d'une caméra à l'autre) : attendre le bilan
   de cette nuit (.11 : regdb + FR + `RTSP_QMAX=1024` ; .24 : rc23). Si la file plus grande réduit les images sautées
   sans gêner le direct, passer `QMAX_DEF` à 1 Mo par défaut ; ensuite essai `RTSP_PACING_US`, puis canal Wi-Fi de la
   box (décision du propriétaire).
   *Bilan de la nuit du 2026-11-05 : 9,5 % des mesures avec perte totale (rc23 : 11 %) malgré FR + regdb, signal fort
   (-19 dBm, MCS 7, 0 retry au compteur iw) : pas le domaine réglementaire, plutôt la réception ou un blocage du pilote.
   `RTSP_QMAX=1024` : 5 courts épisodes d'images sautées en début de nuit, rien de négatif, mais pas de témoin pour
   chiffrer. `RTSP_PACING_US=100` est le défaut depuis `cf4960b` (sans essai, entrée `[pacing]`). Suite : mesurer le
   pacing, canal Wi-Fi de la box (propriétaire), puis le pilote `rtl8xxxu`.*
10. [ ] **Mémoire de la .24** : 20,5 Mo disponibles hier soir, 18,6 Mo après 23 h 40 (enregistrement SD actif) :
    vérifier demain matin si c'est du cache ou une dérive.
    *2026-11-05 : la .11 n'a pas de fuite (22,1 → 21,8 Mo sur 15 h) ; la .24 était à 18,8 Mo après 22,8 h (rc23) puis a
    été mise à jour en rc25 : à remesurer sur une nuit avec l'enregistrement SD actif.*
11. [x] *(activé par défaut depuis `[rc28-defaults]`)* **Chantier audio natif ultra-léger (zéro surcoût / gain RAM & CPU)** :
    *2026-11-05 : capture ALSA directe (`RTSP_ALSA_DIRECT=1`, `src/tc100rtsp/acap.c`), passe-haut 150 Hz, noise gate +
    AGC + écrêtage doux, micro coupé pendant le haut-parleur (`RTSP_AUDIO_HPF/AGC/DUCK=1`, `adsp.c`) : faits, désactivés
    par défaut jusqu'à l'essai (entrée `[audio-native]`). Encodeur AAC fait le 2026-11-05 soir (`[rec-aac]`, activé par défaut pour la rc28).*
    - **Capture ALSA directe dans `tc100_rtsp`** au lieu du sous-processus `arecord` : libère ~660 Ko PSS et supprime les pipes et changements de contexte noyau réguliers.
    - **Filtre passe-haut (High-Pass / Anti-Rumble)** : filtre biquad IIR léger à virgule fixe coupant à 150-200 Hz (suppression du ronflement 50 Hz d'alim et des bruits d'air sourds sans altérer la voix ; coût CPU < 0,2 % d'un cœur).
    - **Noise gate & AGC soft-clipping à virgule fixe** : atténue le souffle en pièce silencieuse et équilibre le volume des voix éloignées sans saturation.
    - **Coupure anti-larsen (half-duplex PTT)** : atténuation/coupure automatique du micro pendant la lecture haut-parleur (évite l'écho en retour).
    - *(Optionnel / P2)* Encodeur AAC compact pour la piste MP4 sur carte SD afin d'assurer une lecture HTML5 universelle dans le navigateur sans transcodage.
12. [x] *(activé par défaut depuis `[rc28-defaults]`, `monvifd` retiré en rc32)* **Support ONVIF Profile T (Audio Backchannel standardisé)** :
    *2026-11-05 : `tc100-onvifd` (libre, remplace `monvifd`, `ONVIF_IMPL=c`) annonce le retour audio (sortie et
    décodeur audio dans le profil Media2), plus les événements de mouvement (PullPoint) pour Home Assistant. Reste
    l'essai sur caméra, entrée `[onvif]`.*
    *Propriétaire, 2026-11-05 : ONVIF est utilisé. Passe par le remplacement de `monvifd` (#53) : un démon ONVIF libre
    (WS-Discovery, Device, Media / Media2 avec le profil audio de retour).*
    - La gestion du retour audio bidirectionnel (`Require: www.onvif.org/ver20/backchannel`, piste `track3` PCMA 8 kHz) est déjà implémentée dans `src/tc100rtsp/talk.c`.
     - L'annonce ONVIF et le chemin RTSP sont implémentés ; cela ne valide pas le son de bout en bout sur Linux 6.6. Voir le test caméra P4 / UI-13.
     - Effet recherché par cette annonce : permettre le Two-Way Audio natif dans Home Assistant (WebRTC / Go2RTC) et Frigate sans URL manuelle.
    - Coût CPU / RAM : 0 % (métadonnées XML / profil statique côté démon ONVIF + exploitation du code RTSP déjà présent dans `tc100_rtsp`).
13. [ ] **Régulation de trafic réseau / Pacing RTSP (`tc100_rtsp`)** :
    *2026-11-05 : `RTSP_PACING_US=100` mis par défaut par un autre agent (`cf4960b`), puis **retiré par R2** (noyau
    `HZ=100` : `usleep(100)` dort 10 ms) ; aujourd'hui pas de pacing par défaut. Demande les minuteries haute
    résolution (audit 2026-11-06 H4/H5).*
    - Lissage temporel de l'envoi des paquets RTP lors des pics d'I-frames H.264/H.265 (pacing microsecondes `RTSP_PACING_US`).
    - Évite la saturation du tampon de transmission du pilote RTL8188FU lors des images clés, réduisant drastiquement les pertes de paquets Wi-Fi sans impacter la latence vidéo.
14. [ ] **Garde thermique dynamique (Thermal Guard)** :
    *Bloqué (2026-11-05) : pas de capteur de température exploitable (`CONFIG_THERMAL` et `CONFIG_HWMON` absents, rien
    dans le device tree). Piste : la température du SoC sur le SAR ADC ou un registre de température du capteur
    JX-F23, à chercher dans le firmware d'origine (Ghidra), puis un petit pilote.*
    - Lecture périodique de `chip_temp` (`/sys/class/thermal/thermal_zone0/temp` ou capteur SoC).
    - En cas de surchauffe (> 75-80°C lors de canicules ou forte charge continue), réduction automatique et temporaire de la fréquence d'images (25 fps -> 15 fps).
    - Reprise automatique dès refroidissement sous le seuil d'hystérésis.
15. [x] *(activé par défaut depuis `[rc28-defaults]` ; les mentions « désactivé par défaut » ci-dessous datent d'avant)* **Politique de rétention intelligente sur carte SD (FIFO hiérarchique)** :
    *Fait le 2026-11-05 : marqueur `.evt` sur chaque fichier où il y a eu mouvement ou son ; `REC_KEEP_EVENTS=1`
    (désactivé par défaut) supprime d'abord les enregistrements sans événement. Le sabotage n'y entre pas encore
    (`tamper-detect.sh` ne parle pas à `tc100_rtsp`). Entrée `[retention]`.*
    - Distinguer les enregistrements continus de fond des clips d'événements (détection de mouvement, bruit / VOX, falsification / tamper).
    - En cas d'espace disque saturé, supprimer d'abord les fichiers continus anciens et sanctuariser les vidéos d'alerte pour éviter toute perte critique.
16. [x] **Anti-scintillement automatique (Auto Anti-Flicker 50/60 Hz)** :
    *Fait le 2026-11-05 : le réglage 50 / 60 Hz sans redémarrage existait (`POWER_HZ`, R9-03) ; ajouté `auto` = la
    fréquence du pays Wi-Fi (Japon et pays non réglé : inchangé). Une vraie détection de la fréquence demanderait
    d'analyser les bandes dans l'image : pas fait. Entrée `[flicker]`.*
    - Détection de la fréquence secteur (50 Hz en Europe, 60 Hz en Amérique) ou commutation fluide selon configuration dans l'ISP afin d'éliminer les bandes de défilement sous éclairage LED / fluorescent sans nécessiter de redémarrage.
17. [x] **Watchdog Wi-Fi & Reconnexion douce (Auto-Healing)** :
    *Fait le 2026-11-05 : `net-guard.sh` (passerelle pingée chaque minute, redémarrage après 15 min) et
    `wifi-recover.sh` (sans `wlan0` : nouveau sondage USB, coupure GPIO 11) existaient ; ajouté les réparations douces
    quand `wlan0` existe (`NET_GUARD_SOFT=1`) : réassociation à 2 min, `wifi-apply` à 5 min, nouveau sondage USB à
    8 min. Le pilote `rtl8xxxu` est dans le noyau (pas de module à recharger) : le sondage USB en tient lieu.
    Entrée `[wifi-soft]`.*
    - Script/boucle légère vérifiant la joignabilité de la passerelle (toutes les 60 s).
    - Tentative de reconnexion douce via `wpa_cli reassociate` ou réveil de l'interface `wlan0`.
    - Si échec persistant, déchargement et rechargement propre du module USB `8188fu.ko` sans reboot complet de la caméra.
18. [x] *(activé par défaut depuis `[rc28-defaults]` ; supporté nativement par `freeenc.h` via `fe_set_kbps` en rc33)* **Débit binaire adaptatif automatique (Auto-ABR dans `tc100_rtsp`)** :
    *2026-11-05 : régulation écrite (`RTSP_ABR=1`, désactivée par défaut) : -30 % quand des clients TCP sautent des
    images, +10 % du réglage après 30 s calmes, borne `RTSP_ABR_MIN`. Elle passe par `ak_venc_set_br(handle, kbit/s)`
    de la bibliothèque du fabricant, dont la signature n'est pas vérifiée (la bibliothèque est sur la caméra, pas
    dans le dépôt) : à confirmer par l'essai `[abr]` (ou en désassemblant `/mnt/lib/libmpi_venc_ex.so`). Pas de signal
    pour les clients UDP.*
    - Mesure du remplissage du buffer d'envoi RTSP / perte Wi-Fi.
    - Réduction dynamique temporaire du bitrate de l'encodeur matériel (ex: 2000 -> 1000 kbps) via `libakuio`, puis rétablissement à la normale une fois la liaison stabilisée.
19. [x] *(activé par défaut depuis `[rc28-defaults]`)* **Détection de mouvement matérielle zéro CPU (VPU / P-frame stats)** :
    *2026-11-05 : écrit (`RTSP_MD_ENC=1`, désactivé par défaut), en plus de la grille de luminance (qui ne décode rien
    non plus : 64x36 points lus 4 fois par seconde) : taille des trames P comparée à leur moyenne glissante, seuil x2 à
    x6 selon la sensibilité. Ne voit presque rien en CBR (VBR nécessaire) ; les zones ne s'y appliquent pas. Les
    vecteurs de mouvement de l'encodeur ne sont pas accessibles par la bibliothèque. Entrée `[md-enc]`.*
    - L'encodeur matériel AK3918 calcule déjà les vecteurs de mouvement et les macroblocs inter/intra.
    - Exploitation de la taille des trames P ou des compteurs MB dans `tc100_rtsp` : une trame P passe de 2 Ko (immobile) à 20-30 Ko (mouvement).
    - Déclenchement instantané d'événements MQTT (`teckin/motion = ON`) et d'enregistrements SD sans consommer de CPU en décompression d'images.
20. [x] **Snapshot JPEG direct sur événement MQTT (`teckin/snapshot`)** :
    *Fait le 2026-11-05 : existait déjà sur la commande MQTT `snapshot` ; ajouté sur mouvement, son et sabotage
    (`mqtt-bridge.sh snapshot-event`, `MQTT_SNAPSHOT_ON_EVENT=1`, désactivé par défaut, 10 s entre deux images), image sur
    `<racine>/snapshot/image` (entité caméra HA enregistrée alors). Le bouton reset n'en envoie pas : ses appuis
    servent au Wi-Fi de secours et au redémarrage.*
    - Capture d'une vignette JPEG légère depuis le sub-stream 640×360 lors d'un déclenchement (mouvement, bruit VOX, bouton).
    - Publication dans un topic MQTT pour affichage immédiat dans les notifications mobiles (Home Assistant Companion, Telegram, ntfy).
21. [ ] **Hystérésis temporelle et adoucissement Jour / Nuit** :
    *Constat du testeur (2026-11-05, .24 rc25) : 05:42 jour → 05:47 nuit → 06:28 jour à l'aube. Les 60 s minimum
    (`MIN_SWITCH`) ne couvrent pas un retour 5 min après : regarder les seuils de la source utilisée sur la .24
    (`DAYNIGHT_SOURCE`, journal de calibration `auto-night`).*
    *2026-11-05 : seuils séparés et temps de maintien (`NIGHT_HOLD`, `DAY_HOLD`) existaient ; ajouté 60 s minimum entre
    deux bascules quelle que soit la source (`MIN_SWITCH`, entrée `[daynight-lock]`). Reste la transition progressive
    de l'exposition à l'allumage des LED IR (dans l'ISP, à étudier avec le jeu de paramètres de nuit).*
    - Constat 2026-11-10 (journal `/tmp/logs/daynight.log` et `.1` de la .24, 608 lignes, 24 bascules entre 22:54 et 01:26 puis 05:39 à 06:20) : la source `luma` (défaut, `config/daynight.conf`) bascule toutes les 5 à 10 min, donc le délai `MIN_SWITCH` de 180 s ne suffit pas. Chaque bascule change la lumière vue par le capteur (IR-Cut et LED), et la mesure repasse de l'autre côté du seuil. La doc disait 60 s pour `MIN_SWITCH` ; le code a 180 s.
    - Autre point à vérifier avant d'activer la source `ae` : l'indice enregistré (`idx=`) est de l'ordre de 75 000 en jour et de 34 000 à 39 000 la nuit, alors que les seuils du script (nuit au-dessus de 15 000, jour en dessous de 3 000) ne sont jamais franchis dans ce journal. Les colonnes du journal ne sont pas documentées ; à relever avec le propriétaire au crépuscule.
    - **Cause trouvée 2026-11-11** (capture `/tmp/dn-capture.csv` de la .24 toutes les 5 s, 18:33 → 07:33, 9234 lignes, pièce éteinte à partir de 23:35 ; copie sur le Mac `tc100-fix/dn-2026-11-11/`) : **44 bascules, une toutes les 3 min (`MIN_SWITCH`) de 01:38 à 03:31**. La luminosité de l'image n'est pas une mesure de la lumière : l'exposition automatique la règle vers sa cible. Avec les LED IR, elle se stabilise à **100-102** (après un pic de 116-182 pendant 5 à 10 s à l'allumage) : juste au-dessus de `THRESHOLD_DAY=100`, donc retour en jour. En jour dans le noir, elle se stabilise à **37-38** : juste sous `THRESHOLD_NIGHT=40`, donc retour en nuit. Les nuits d'avant (journal), elle se stabilisait à 93-98 sous IR : pas de bascule. Changer les seuils de luminosité ne règle pas le fond du problème, la luminosité sous IR suit la cible de l'exposition et non la lumière du jour.
    - Rejeu de la méthode d'origine (`DAYNIGHT_SOURCE=vendor`, déjà codée, test R12-03) sur la même capture : la luminance d'exposition (`exp × gains / lumi`) vaut 2892 à 3005 sous IR seul (médiane 2934, toutes les nuits du journal), sous le seuil jour 1536 seulement 2 échantillons de suite (il en faut 3) : **aucune bascule fausse**. En jour : 45 566 à 91 133 dans le noir (avec un compte de balance des blancs sous 50 000, donc bascule nuit), 12 427 dans la pièce éclairée (compte de balance des blancs au-dessus de 50 000, donc reste en jour). Non vérifiable avec ces données : l'heure de retour en jour le matin (il faut que la lumière du jour divise l'exposition par 2 sous IR).
    - Proposition (demande l'accord du propriétaire) : passer la .24 sur `DAYNIGHT_SOURCE=vendor` pour une nuit (test R12-03), garder la capture 5 s ; si le matin bascule à une heure correcte, en faire la source par défaut.
    - **Nuit réelle en `vendor` (2026-11-11/12, .24, capture 5 s)** : **2 bascules en 13 h** (nuit 22:44 UTC, jour 07:02 UTC), aucune entre les deux (contre 44 en `luma`). Sous IR, luminance 2953-3017 puis 1566 à l'aube ; comptes de balance des blancs 11 000-18 000 sous IR, 220 000 à l'aube. Une pièce faiblement éclairée (21:46-22:41, lum 17 087, comptes 550 000) reste en jour : **décision du propriétaire (2026-11-12) : la couleur est acceptable tant qu'il y a de la lumière, même faible.** `vendor` mis aussi sur la .11 le 12/11 (sauvegarde `daynight.conf.bak-20261112`) : nuit puis jour à 06:58 UTC sans rebond. Résumé : `frontier/data/daynight-2026-11-12.md`. Reste à décider : `vendor` comme source par défaut (dossier `daynight` prêt pour un modèle frontier).
    - **Filtre IR-Cut inversé sur la .11 (2026-11-12)** : image de nuit noire (luma 23-39 au gain maximum, lum 136 800, comptes ~1000), LED IR coupées / allumées sans effet ; impulsions inversées. Corrigé dans `boot.conf` de la .11 (comme la .24) et dans le profil matériel par défaut (`a8ec5c0`, HW-10). C'est aussi pourquoi la .11 n'oscillait pas en `luma` : la nuit n'éclairait rien.
    - Verrouillage anti-rebond temporisé (au moins 60 s) après commutation du filtre IR-Cut pour éliminer le cliquetis en zone de pénombre crépusculaire.
    - Transition progressive de l'exposition/gain AWB lors de l'allumage des LED IR pour éviter le flash blanc.
22. [x] **Sauvegarde / Restauration 1-clic de la configuration Web** :
    *Fait le 2026-11-05 : l'export / import JSON et l'envoi vers une autre caméra existaient ; ajouté la sauvegarde
    complète `.tar.gz` de cette caméra (page Sauvegarde, `config_exchange.cgi?cmd=archive|restore`, mêmes fichiers que les
    emplacements flash, restauration validée et transactionnelle). Pour cloner .11 vers .24 : l'envoi JSON (il laisse
    l'identité de côté) ; l'archive, elle, ramène aussi le nom, l'adresse et les clés ssh.*
    - Export/Import d'une archive `.tar.gz` de `/mnt/config/` depuis l'interface Web pour cloner ou restaurer rapidement des caméras (.11 <-> .24).
23. [x] **Mode Point d'accès de secours (Failover AP Setup)** :
    *Existait (constaté le 2026-11-05) : `wifi-rescue` ouvre un point d'accès WPA2 après 10 min sans Wi-Fi (ou avec le
    bouton reset 3-7 s), interface web complète sur http://10.42.0.1. Amélioration possible : un portail captif (petit
    DNS qui répond 10.42.0.1 à tout) pour que les téléphones ouvrent la page tout seuls.*
    - En cas d'échec de connexion Wi-Fi prolongé au boot (> 3 min), basculement du dongle `8188fu` en point d'accès Wi-Fi temporaire (SSID `Teckin-Setup`, IP `192.168.4.1`) avec interface Web minimale de configuration pour éviter d'avoir à brancher le câble série ou sortir la SD.
24. [x] **Synchronisation horaire hybride (NTP + fallback HTTP Header `Date`)** :
    *Fait le 2026-11-05 : `scripts/time-fallback.sh` (en-tête `Date:` de la page du routeur par défaut, adresses
    Internet seulement si on les ajoute dans `TIME_HTTP_URLS`). Entrée `[time-http]`.*
    - En cas d'échec de synchronisation NTP (port UDP 123 bloqué ou filtré par pare-feu / box), requêter en HTTP `HEAD` un serveur fiable (`google.com`, `cloudflare.com` ou passerelle locale).
    - Extraction du header `Date: ...` et mise à l'heure système via `date -s` pour garantir des horodatages valides sur les enregistrements et certificats.
25. [x] **Mode Confidentialité matériel / logiciel (Privacy Mode)** :
    *Fait le 2026-11-05 : `controlscripts/privacy` (page Services, interrupteur MQTT « Privacy Mode », `PRIVACY_SCREEN`
    gardé au redémarrage) ; `tc100_rtsp` noircit les deux images avant l'encodeur, l'instantané et l'enregistrement,
    coupe le son et la détection de mouvement. Pas de texte « Privé » (la police de l'horloge n'a que des chiffres) ni
    de mise en veille du capteur (l'ISP reste réglé). Entrée `[privacy]`.*
    - Commutateur Web et MQTT (`teckin/privacy/set = ON`).
    - Coupure logicielle immédiate du flux vidéo (trame noire avec mention "Privé / Inactif") et coupure de la capture micro ALSA (`amixer set Capture nocap`).
    - Optionnellement, extinction des LED d'état et mise en veille du capteur d'image JX-F23 (ou arrêt du flux ISP/RTSP) pour préserver l'intimité lors du désarmement d'alarme.
26. [x] **Boutons d'action sirène et carillon sur l'interface Web** :
    *Fait le 2026-11-05 : Carillon, Alerte, Sirène sur le tableau de bord (à côté d'Écouter / Parler), au volume du
    curseur du haut-parleur, confirmation pour la sirène.*
    - Les fichiers audio `sounds/siren.pcm`, `sounds/alert.pcm`, `sounds/chime.pcm` existent déjà dans le dépôt et sont câblés dans `scripts/mqtt-bridge.sh` (`play_sound`).
    - Ajouter les boutons d'action rapide dans l'interface Web (Dashboard / Actions rapides) pour déclencher la sirène ou le carillon en un clic sans passer par un script externe.
27. [x] **Endpoint de métriques Prometheus minimaliste (`/metrics`)** :
    *Fait le 2026-11-05 : `metrics.cgi` existait (mémoire, Wi-Fi, charge, réseau, détections) ; ajouté `/metrics`
    (redirection par `httpfront`), images capturées par seconde, débits, clients en lecture et images sautées
    (`/var/run/tc100_rtsp.stat`), carte SD (présence, taille, libre), `tc100_info{version}`. Pas de température : aucun
    pilote de capteur dans le noyau.*
    - Exposition texte brut ultra-légère par `httpfront` (format Prometheus / OpenMetrics standard, zéro parsing JSON).
    - Métriques clés : `tc100_chip_temp_celsius`, `tc100_memory_available_bytes`, `tc100_wifi_rssi_dbm`, `tc100_rtsp_clients_connected`, `tc100_rtsp_drops_total`, `tc100_sdcard_free_bytes`.
    - Permet l'intégration native et directe dans Grafana / Prometheus / VictoriaMetrics et Home Assistant sans surcoût CPU/RAM.
28. [x] **Nettoyage et rotation circulaire des logs en RAM (`tmpfs`)** :
    *Fait le 2026-11-05 : presque tous les journaux se plafonnaient déjà eux-mêmes (tc100_rtsp 128 Ko, audit / MQTT /
    nuit / son / mouvement 32-64 Ko, wifi-quality 1440 lignes, daynight 2 x 400, syslog -s 200) ; ajouté le filet
    `scripts/log-cap.sh` (housekeeper, 10 min, `LOG_CAP_KB=64`, réécriture sur place). Entrée `[log-cap]`.*
    - Écrêtage périodique automatique dans `housekeeper` des fichiers journaux (`/tmp/*.log`, dmesg) avec plafond strict (ex: 64 Ko max par log via `tail -n 100`).
    - Prévient toute érosion lente de la RAM disponible lors de fonctionnements ininterrompus sur plusieurs semaines.
29. [x] **Accélération WebUI : Assets pré-compressés (gzip) & Cache HTTP agressif** :
    *Fait le 2026-11-05 : `.gz` pré-compressés, ETag et Last-Modified existaient (busybox httpd). Pas de
    `Cache-Control` possible avec busybox httpd ; à la place, chaque script et feuille de style est chargé en
    `?v=<md5>` (`src/webui/stamp-assets.sh`) : nouvelle URL à chaque changement, donc jamais de vieille copie après une
    mise à jour (le dictionnaire français et le script principal avaient des versions figées).*
    - Pré-compression statique des fichiers JS/CSS en `.gz` lors du build CI ; `httpfront` sert directement le flux compressé si `Accept-Encoding: gzip` est présent (0 cycle CPU de compression).
    - Ajout des en-têtes `Cache-Control: public, max-age=86400, immutable` et `ETag` pour rendre le chargement de l'interface Web quasi instantané depuis le cache navigateur.
30. [x] *(activé par défaut depuis `[rc28-defaults]` ; les mentions « désactivé par défaut » ci-dessous datent d'avant)* **Pare-feu anti-brute-force ultra-léger en noyau (`iptables -m recent`)** :
    *Fait le 2026-11-05 autrement : le noyau n'a pas de netfilter, donc dans `httpfront` (`WEB_LOCKOUT=1`, désactivé
    par défaut) : 10 mauvais identifiants web en 5 min depuis une adresse ferment ses connexions 5 min ; MD5 crypt sans
    libc (`src/httpfront/md5crypt.h`) vérifié contre la glibc et OpenSSL. Le RTSP compte déjà ses refus (R1) et ONVIF
    a son propre verrou ; ssh (dropbear) reste sans limite. Entrée `[web-lockout]`. Couvre aussi la partie « limite
    d'essais » de W3.*
    - Règle noyau bloquant temporairement (10 min) toute adresse IP source tentant plus de 5 connexions SSH / requêtes en échec consécutives en moins de 60 secondes (répond au point W3 de l'audit).
    - Coût RAM et CPU : quasi nul (100 % géré par la table d'états interne de Netfilter sans aucun démon en espace utilisateur).
31. [x] **Profils dynamiques de performance (« Mode Veille / Nuit Éco »)** :
    *Fait le 2026-11-05 : la cadence réduite existait (`IDLE_FPS`, « rien ne bouge ») ; ajouté `IDLE_WHEN=unwatched`
    (personne ne regarde : pleine cadence dès qu'un client lit) et `IDLE_WHEN=night` (en mode nuit). Le gain de
    température n'est pas mesurable (pas de capteur, #14). Entrée `[eco-fps]`.*
    - En absence de client RTSP connecté ou lors de la bascule en vision nocturne, ajustement automatique du framerate cible (25 fps -> 15 fps).
    - Rétablissement instantané à 25 fps dès la connexion d'un client RTSP ou la détection d'un événement (mouvement/son).
    - Gain : baisse de 3 à 5°C de la température SoC et réduction du bruit thermique sur le capteur JX-F23.
32. [x] **Aide au positionnement Wi-Fi & Diagnostic passif** :
    *Fait le 2026-11-05 : le tableau de bord avait déjà le signal (% , dBm, courbe) ; ajouté la couleur (vert / orange /
    rouge) et `WIFI_AIM=1` (LED bleue qui clignote plus vite quand le signal est meilleur, 5 min après le démarrage,
    `scripts/wifi-aim.sh`). Entrée `[wifi-aim]`.*
    - Affichage de la qualité du lien Wi-Fi en dBm avec code couleur sur le tableau de bord web.
    - Option de retour visuel sur la LED frontale (rythme de pulsation proportionnel au RSSI) pendant les 5 minutes suivant le démarrage pour orienter la caméra sans écran.
33. [x] **Enregistrement avec « Pre-Roll » circulaire en RAM (Buffer continu 3 à 5 s)** :
    *(Vérifié aussi par l'implémenteur : vrai pour `REC_WHEN=motion` et `offline` ; ~1 Mo de file ≈ 3-5 s selon le débit.)*
    *Fait (vérifié le 2026-11-05) : le buffer d'anneau `q_buf` dans `src/tc100rtsp/rec.c` (`REC_RING_KB`, 1024 Ko par défaut)
    maintient en permanence les trames en veille (`q_trim(q_size * 6 / 10)` en mode `standby`). Dès qu'un événement motion/offline
    survient (`update_want`), les trames antérieures déjà bufferisées sont dépilées et intégrées au début du conteneur fMP4.*
    - Maintenir en mémoire vive un anneau circulaire (ring-buffer) des 3 à 5 dernières secondes de vidéo encodée H.264 (~600 à 900 Ko de RAM consommée).
    - Lors d'un déclenchement d'alarme (mouvement, son, tamper), le clip MP4 écrit sur la carte SD intègre ces secondes préalables, assurant de voir l'amorce de l'action plutôt que l'intrus déjà en train de sortir.
34. [x] **Envoi de secours hors-site sur alerte critique (Cloud / Telegram / Webhook)** :
    *Fait le 2026-11-05 : les notifications Ntfy / Telegram / webhook existaient (une image par mouvement, **aucune pour
    le sabotage**) ; ajouté une image fraîche quand l'événement n'en a pas, la rafale `NOTIFY_BURST` (1 image/s) et la
    copie hors site `NOTIFY_UPLOAD_URL` (PUT WebDAV / adresse d'envoi). L'appel Ntfy ne passe plus par `eval`. Pas
    d'interface pour les nouvelles clés (fichier `notify.conf`). Entrée `[notify-burst]`.*
    - Sur détection de sabotage (tamper) ou intrusion confirmée, expédition immédiate d'une rafale de 3 snapshots HD ou d'un clip court vers un canal hors-site sécurisé (bot Telegram, webhook ntfy/Home Assistant ou stockage S3/WebDAV).
    - Protège les preuves d'intrusion même en cas de vol, d'arrachage de la caméra ou d'extraction de la carte SD par l'intrus.
35. [x] *(`WHEP=1` par défaut depuis rc28; une valeur explicite `WHEP=0` désactive le service. La passerelle est incluse dans l'image Buildroot et a été validée sur caméra; voir `test-queue.md`.)* **Passerelle WebRTC / WHEP directe ultra-légère dans `tc100_rtsp`** :
    - Protocole WHEP (WebRTC HTTP Egress Protocol) pour streaming direct vers les navigateurs sans serveur intermédiaire (Go2RTC/MediaMTX).
    - Exploitation directe des paquets RTP H.264/H.265 et audio PCMA déjà packagés en interne, avec latence inférieure à 150 ms dans le WebUI.
36. [x] *(2026-11-05 : fait, entrée `[rec-timeline]` ; un seul type d'événement (mouvement ou son, l'entrée du recorder est combinée), pas de vignettes au survol)* **Frise chronologique interactive dans le WebUI (Timeline & Replay scrubbing)** :
    - Interface temporelle fluide HTML5/Canvas pour naviguer dans les enregistrements sur carte SD sur 24 heures.
    - Représentation visuelle des blocs d'enregistrement continu et surlignage coloré des événements marquants (mouvements, bruits VOX, sabotages).
    - Clic ou scrub sur la frise pour charger instantanément le lecteur vidéo MP4 à la seconde exacte sans recharger la page.
    - Zéro charge CPU/RAM pour la caméra : rendu 100 % côté navigateur client à partir d'un fichier index compact.
37. [ ] **Réduction du bruit spatiale adaptative sans allocation CMA (2D-NR dynamique par gain ISP)** :
    - Le 3D-NR matériel étant désactivé par manque de mémoire tampon dans le pool CMA (18 Mo), exploiter dynamiquement le filtre spatial 2D-NR de l'ISP.
    - Constat 2026-11-10, suite (`libplat_vi.so` d'origine, appelant de `AK_ISP_set_nr1_attr` / `set_nr2_attr`) : la commande 3 d'une table de commandes à 30 entrées passe au message d'entrée : le bloc NR1 à l'octet 4, le bloc NR2 à l'octet 1786 (0x6fa). La table des longueurs attendues (`u16` à partir du décalage 8) donne 2268 octets pour la commande 3 : NR1 ≈ 1782 octets, NR2 ≈ 482 octets (estimation, à confirmer). Les champs internes de ces blocs ne sont pas encore identifiés ; c'est l'étape suivante.
    - Constat 2026-11-10 (bibliothèque SDK d'origine `libakispsdk.so`, désassemblée) : les accesseurs `AK_ISP_set_nr1_attr` / `get_nr1_attr` / `set_nr2_attr` / `get_nr2_attr` / `set_3d_nr_attr` appellent l'ioctl `I` 12 / 11 (NR1), 43 / 44 (NR2), 47 / 48 (3D-NR). Le SDK expose donc bien NR1 et NR2 ; le pilote de `tc100_rtsp` ne les utilise pas. Reste à trouver la structure de NR1 et NR2 (taille et champs) : le numéro d'ioctl seul ne suffit pas, la macro du SDK annonce 4 octets mais la structure du réglage de netteté (`ISP_SET_SHARP`, 37) montre que la taille réelle ne suit pas toujours la macro.
    - Constat 2026-11-10 (suite, analyse sans exécution sur la caméra) : aucun code de `libplat_vi.so` ni de `libakispsdk.so` ne lit les champs internes de NR1 ou NR2. Les accesseurs ne font que transmettre le pointeur à l'ioctl, et la fonction de chargement des fichiers de réglage (`isp_cfg_file.c`) copie les sous-blocs sans les interpréter. La disposition des champs se trouve donc dans le pilote noyau (`/dev/isp_char`) ou dans les données binaires du réglage, sans noms de champs. Il n'y a pas de sonde utile en espace utilisateur sans un outil de lecture. Options : (A) chercher les valeurs par défaut dans le fichier de réglage d'origine (isp_clean.conf / isp305.conf) et les corréler avec les tailles 1782 / 482 ; (B) sonde en lecture seule sur la caméra, en présence du propriétaire (la sonde est prête, sha256 2528c3ae…7d18e, mais l'ioctl GET déclare une taille de 4 octets, donc elle peut ne lire que 4 octets : à vérifier).
    - Constat 2026-11-10 (option A, fichier de réglage) : `isp_f23_mipi2lane.conf` (binaire, 69548 octets) contient deux sections identiques en structure de 34774 octets, version `4.003-ts1102`, identifiant capteur 0x0f23. La somme des tailles de commande (table de `libplat_vi.so`) vaut 33830 ; il reste 944 octets non expliqués. Aligner la commande 3 sur ce décalage donne une rampe 16 bits (`0x094, 0x119, 0x18d…`) qui ressemble à une LUT, pas à un bloc NR : l'alignement n'est pas confirmé. Champs NR1 / NR2 toujours non identifiés.
    - Constat 2026-11-10 (option B, lecture seule sur la caméra .24, ioctl GET) : le GET renvoie le bloc complet, **1782 octets pour NR1 et 482 pour NR2** (le pilote ignore la taille de 4 octets déclarée dans le numéro d'ioctl). Dumps dans `tc100-fix/nr1_dump.bin` et `nr2_dump.bin` (Mac). Structure observée : NR1 contient des enregistrements répétés de 34 octets (`1023, 79, …`), une rampe 16 points (0, 64 … 960) et une petite rampe 8 points (0 … 14). NR2 a des groupes du type `0, 1, 1023, …` et des paires (valeur, seuil) comme 100, 1000, 3000, 5000. Les noms de champs restent inconnus ; l'étape suivante est de corréler ces valeurs avec des réglages connus (par exemple en changeant le réglage 2D-NR depuis la WebUI, puis en relisant le bloc).
    - **Résolu 2026-11-10 : disposition des champs trouvée dans notre propre patch noyau** (`patches/kernel-6.6/series/0006-…`, `AK_ISP_NR1_ATTR` / `AK_ISP_NR2_ATTR`, vers la ligne 16662). NR1 = `u16 nr1_mode` + `manual_nr1` + `linkage_nr1[9]`, chaque jeu de 178 octets : `nr1_enable`, `nr1_weight_rtbl/gtbl/btbl[17]`, `nr1_k` (0-15), `nr1_lc_lut[17]`, `nr1_lc_lut_key[16]`, `nr1_calc_g/r/b_k`. NR2 = `u16 nr2_mode` + `manual_nr2` + `linkage_nr2[9]`, chaque jeu de 48 octets : `nr2_enable`, `nr2_weight_tbl[17]`, `nr2_k`, `nr2_calc_y_k`, `y_dpc_enable`, `y_dpc_th`, `y_black/white_dpc_enable`. Les tailles (1782 / 482) collent exactement au dump. Les blocs lus sur la .24 sont identiques octet pour octet au jeu jour du fichier `isp_f23_mipi2lane.conf` (NR1 à l'octet 1770, NR2 à 3552 ; jeu nuit à +34774).
    - **L'asservissement au gain existe déjà dans le pilote** : `nr1_mode` = `nr2_mode` = 1 (`MODE_LINKAGE`) sur la caméra ; `_get_iso()` classe le gain total (`a_gain × d_gain × isp_d_gain`, bornes `envi_gain_range` du réglage AE) en 9 niveaux (outdoor, indoor, iso2 … iso128), `_isp_para_change_with_envi()` choisit le jeu NR1 / NR2 / netteté du niveau à chaque changement, et `_isp_3dnr_work` mélange en plus les poids selon le mouvement. Le but de l'item (« lissage asservi au gain en temps réel ») est donc déjà rempli par le réglage d'origine.
    - Fait 2026-11-10 (à tester, HW-09) : réglage « Réduction du bruit » (`DENOISE`, -50..50, page Image) : `tc100_rtsp` étire les courbes de poids NR1 / NR2 des 10 jeux (les `calc_*_k` ne sont pas écrits dans le matériel par le pilote, ce sont des paramètres de l'outil de réglage). Pas encore dans MQTT / Home Assistant.
    - Idée de départ (remplacée par la ligne ci-dessus) : un réglage « force du débruitage » qui met à l'échelle `nr1_calc_*_k` / `nr2_calc_y_k` des 9 jeux, comme `SHARPNESS` le fait pour la netteté. À noter : le réglage d'origine renforce le lissage jusqu'à iso16 (`calc_k` 3000 / 5000) puis le réduit à iso32 / 64 / 128 (400 / 800 / 200) ; la nuit, le jeu nuit (`RTSP_NIGHTSTYLE=1`) a d'autres valeurs.
    - Constat 2026-11-10 (lecture seule de `AK_ISP_AE_ATTR` sur la .24) : bornes `envi_gain_range` en gain total (×1 = 256) : outdoor < 1, indoor 1-3, iso2 3-6, iso4 6-12, iso8 12-25, iso16 25-32, iso32 32-64, iso64 64-512, iso128 au-delà. Gains max du réglage : `a_gain` 6840 (×26,7), `d_gain` et `isp_d_gain` ×1, soit ×26,7 au plus : **les niveaux iso32 à iso128 ne sont jamais atteints**. La faiblesse apparente du débruitage à ces niveaux n'a donc aucun effet ; la nuit, la caméra plafonne à iso16, le jeu le plus lissé (mesuré ce soir : exposition 2810 lignes, `a_gain` 6840, au maximum). L'hypothèse « pas de débruitage à fort gain sans 3D-NR » est écartée.
    - `tc100_rtsp` journalise maintenant au démarrage de la vidéo les bornes de gain et le mode / `en` / `k` / `calc` de NR1 et NR2 par niveau (lecture seule, `nr_log`, structures vérifiées par taille : 1782 / 482 octets).
    - Asservir le niveau de lissage et le coring au gain capteur en temps réel (`ispx_ae_report`) : netteté maximale et piqué fin en plein jour, atténuation progressive du fourmillement sur les aplats sombres la nuit.
    - Gain : image nocturne nettement plus propre et économie de 20 à 30 % de bande passante / débit H.264 sans aucun octet de RAM supplémentaire.
38. [x] **Annonce mDNS / Zero-Conf enrichie (IP, version, état de santé)** :
    *Fait le 2026-11-05, désactivé par défaut (le démon avait été écrit volontairement sans version ni service :
    n'importe qui sur le réseau les lit) : `MDNS_SERVICES=1` (DNS-SD `_http._tcp` / `_rtsp._tcp`), `MDNS_INFO=1`
    (version, charge, Wi-Fi dans les TXT). Pas de température (#14). Corrigé au passage une lecture hors limites du nom
    (ASan). Entrée `[mdns-sd]`.*
    - Enrichir les enregistrements TXT du démon `tc100-mdnsd` pour diffuser non seulement le service web/rtsp mais aussi la version firmware exacte, l'adresse IP et les indicateurs vitaux (température SoC, charge, Wi-Fi RSSI).
    - Facilite l'identification immédiate et le repérage multi-caméras sur le réseau local depuis les navigateurs/outils réseau sans scanner les baux DHCP.
39. [x] **Structure de trames indépendante multi-profils NVR (GOP différencié ch0 / ch1)** :
    *Existait (constaté le 2026-11-05) : Réglages → Flux principal / Sous-flux → « Intervalle des images clés »
    (`[0] goplen` / `[1] goplen`), passés à `tc100_rtsp` en `-g` / `-G` par `rtsp-launch.sh`.*
    - Permettre de configurer des intervalles de trames clés (GOP / I-frame interval) distincts entre le flux principal ch0 et le sous-flux ch1 dans `tc100_rtsp` (`rtspserver.conf`).
    - Cas d'usage optimisé pour NVR / Frigate : flux principal ch0 à GOP long (2 à 4 s) pour minimiser l'espace disque d'enregistrement, et sous-flux ch1 à GOP court (1 s) pour une détection d'objets IA instantanée et ultra-réactive.
40. [x] *(activé par défaut depuis `[rc28-defaults]` ; les mentions « désactivé par défaut » ci-dessous datent d'avant)* **Roaming Wi-Fi multi-bornes / Mesh (Fast BSS Transition & anti-client collant)** :
    *Fait le 2026-11-05 (sans 802.11r : `rtl8xxxu` ne fait pas de FT) : `scripts/wifi-roam.sh`, tâche du housekeeper
    (`WIFI_ROAM=1`, désactivé par défaut) : sous -75 dBm deux minutes, scan, `wpa_cli roam` vers une borne du même SSID
    au moins 15 dB meilleure, puis 10 min de pause. Entrée `[wifi-roam]`.*
    - Dans les installations disposant de répéteurs Wi-Fi ou réseau Mesh (même SSID sur plusieurs BSSID), éviter que la caméra ne reste connectée à une borne affaiblie (« sticky client »).
    - Si le RSSI chute sous -75 dBm pendant plus de 2 minutes alors qu'une borne alternative avec le même SSID propose un signal nettement supérieur (> 15 dB d'écart), forcer une réassociation douce (`wpa_cli reassociate`) sur le meilleur BSSID.
41. [x] **Contrôle et réparation douce FAT32 sur carte SD (`mount-sd.sh` / `dosfsck`)** :
    *Fait le 2026-11-05 (implémenteur) : la cause de la carte sale de la .24 est trouvée : à l'arrêt, init appelle
    `S39tc100 stop` avant `umount -a -r`, et S39 sortait sans rien faire : l'enregistreur écrivait encore, le remontage
    en lecture seule échouait. `stop` arrête maintenant l'enregistreur, `sync`, remonte la carte en lecture seule
    (sinon `tc100-3/shutdown.log` dit qui la tient). `fsck.fat` (dosfstools) dans `ext/` : le bouton Réparer de la page
    Carte SD marche ; `SD_AUTO_REPAIR=1` répare une carte laissée sale par une coupure, une minute après le démarrage
    (mode flash). Le `dosfsck -a` de `9623e94` est retiré. Entrée `[sd-clean]`.*
    *2026-11-05 : `9623e94` (autre agent) lance `dosfsck -a` dans `rec-storage.sh _mount_card`, mais (1) `dosfsck` n'est
    pas dans l'image (ni dosfstools dans Buildroot, ni applet busybox : la ligne ne fait rien), (2) au démarrage la carte
    est montée par `v3/S39tc100-linux66`, pas par `_mount_card` (qui ne sert qu'après une éjection en mode flash), (3)
    `-a` répare tout seul (peut tronquer) et vérifierait toute la carte à chaque montage (RAM, minutes). Reste à faire :
    `fsck.fat` dans l'image (dosfstools), dans S39 lire le bit « sale » avant de monter et ne réparer que s'il est posé,
    avec une entrée de test. `scripts/sd-diag.sh` (page Carte SD) sait déjà vérifier / réparer quand `fsck.fat` existe.*
    - Détection automatique et non-destructive du dirty bit (« not properly unmounted ») lors du montage au boot via `dosfsck -n`.
    - Si une incohérence mineure est décelée, exécution automatique de `dosfsck -a` avant montage en lecture-écriture pour prévenir toute corruption silencieuse des enregistrements consécutive à une coupure électrique.
42. [x] **Mode Démarrage Discret / Silencieux (`BOOT_STEALTH=1`)** :
    *Fait le 2026-11-05 : `BOOT_STEALTH=1` coupe le carillon et le clignotement `WIFI_AIM`, éteint les LED dès S39
    (le noyau allume la bleue quelques secondes avant : device tree `default-state = "on"`, laissé pour tout le monde) ;
    `BOOT_SOUND` ajouté à `boot.conf.dist` (D5). Entrée `[boot-stealth]`.*
    - Option dans `boot.conf` et l'interface Web désactivant les jingles sonores au haut-parleur (`sounds/startup*.pcm`) et maintenant les LED éteintes pendant toute la phase de boot.
    - Idéal pour les caméras placées en chambre de bébé ou pièces de vie nocturne lors des redémarrages automatiques de maintenance.
43. [x] **Test de latence et gigue vers le NVR / Frigate dans Diagnostics** :
    *Fait le 2026-11-05 : Diagnostics → « Lien vers l'enregistreur » (`cmd=nvr_latency`) : 10 pings vers l'adresse
    Frigate, sinon `REC_CLIENT`, sinon la box ; pertes, délai min / moy / max, gigue. Entrée `[nvr-latency]`.*
    - Bouton d'action dans l'interface Web envoyant une salve de requêtes ICMP/ping vers l'hôte NVR/Frigate configuré.
    - Affichage du RTT moyen, du jitter et du taux de perte pour lever immédiatement le doute entre instabilité caméra et congestion du réseau Wi-Fi local.
44. [x] *(2026-11-05 : fait, entrée `[ui-text]` ; 71 réglages de Réglages ; les autres pages ont déjà leurs textes d'aide)* **Infobulles explicatives pour chaque réglage dans l'interface Web (Tooltips)** :
    - Ajouter une icône d'aide ou un tooltip interactif sur chaque commutateur, curseur et champ de saisie dans l'interface Web.
    - Rôle : expliquer en langage clair la fonction exacte du réglage, son mode d'action technique et son impact recommandé.
45. [x] *(2026-11-05 : fait, entrée `[mem-budget]` ; PSS mesurée par programme, estimations seulement pour les services arrêtés ; `RTSP_QMAX` et le débit ne sont pas modélisés, faute de mesure)* **Simulateur d'occupation mémoire dynamique dans les réglages (Memory Budgeter)** :
    - Jauge d'estimation en temps réel dans l'interface Web calculant l'impact RAM prévisionnel selon les options cochées :
      - Résolution (1080p vs 720p : gain/coût ~1,7 Mo),
      - Débit binaire et taille du tampon RTSP (`RTSP_QMAX`),
      - Activation du pre-roll en RAM (ex: +800 Ko),
      - Démons optionnels (pont MQTT, détection sonore VOX, etc.).
    - Alerte visuelle / Warning dynamique (passage en orange puis rouge) dès que la configuration choisie s'approche de la zone critique (< 10 Mo de RAM libre restante) afin de guider l'utilisateur vers une configuration pérenne et stable.
46. [x] *(2026-11-05 : fait, entrée `[services-ui]` ; captures bureau, sombre et téléphone vérifiées avec les données de `src/webui/screenshots/mock`)* **Refonte ergonomique et visuelle de la page Services (`scripts.cgi`)** :
    - Remplacer le tableau linéaire étroit peu efficace par une mise en page moderne en cartes / grille responsive (grid multi-colonnes exploitant toute la largeur de l'écran).
    - Regroupement thématique clair des services : Core/Système (RTSP, Web, Housekeeper), Réseau/Accès (SSH, mDNS), Intégrations (MQTT, Telegram, Syslog).
    - Affichage compact des interrupteurs d'état (démarré/arrêté), commutateurs de boot, indicateurs d'impact RAM/CPU et boutons d'action rapide.
47. [x] *(2026-11-05 : fait, entrée `[ui-text]` ; les chaînes visibles ne citaient plus que lighttpd et le « firmware constructeur » de Infos ; le reste était dans des commentaires)* **Passe de cohérence et actualisation des textes dans toute l'interface Web** :
    - Nettoyer les mentions historiques devenues obsolètes (anciennes références à lighttpd, 2.x, v4l2rtspserver, etc.).
    - Harmoniser le vocabulaire, les infobulles, les traductions françaises (`www/i18n/fr.js`) et la documentation intégrée pour refléter l'architecture 3.0 moderne (noyau 6.6, `httpfront`, `tc100_rtsp`, pont MQTT en C).
48. [x] *(2026-11-05 : fait, entrée `[sounds]` ; conversion dans le navigateur (Web Audio) en PCM 8 kHz, la caméra ne fait que stocker ; pas de son joué sur événement, seulement les noms existants chime / alert / siren)* **Gestionnaire de sons personnalisés (Démarrage, Alertes, Upload audio)** :
    - Interface de sélection du son au démarrage (jingle par défaut, son alternatif ou silencieux) et des sons d'alertes / carillons.
    - Outil d'upload audio dans l'interface Web permettant d'importer de nouveaux sons personnalisés (ex: voix d'accueil, aboiement dissuasif, mélodie personnalisée) avec conversion automatique en PCM 8 kHz / 16 kHz léger sur la carte SD.
49. [x] **Banc d'essai matériel interactif avec jumeau visuel (Hardware Visual Twin / Interactive Testbed)** :
    *Fait le 2026-11-04 (première version, dessin d'après la photo du propriétaire) : `www/hardware.html`, Outils →
    Test du matériel, commande de lecture `hw_state`. Pas de banc de débit de la carte SD (écrire sur la carte des
    enregistrements pour mesurer n'est pas anodin) : la carte montre taille, espace libre, montage et santé. Dos
    redessiné d'après la photo du propriétaire ; la LED rouge est supposée être la 2e couleur de la LED d'état en façade
    (le dos n'en a pas), à confirmer sur caméra.*
    - Nouvelle page ou vue dédiée dans le WebUI représentant un schéma vectoriel interactif SVG stylisé de la TECKIN TC100 (vue de face et vue arrière) permettant de tester et diagnostiquer chaque composant physique en un clic :
      - **Vue de face** :
        - *Objectif / Capteur* : clic pour snapshot instantané et affichage de la luminance / exposition en direct.
        - *LED frontale bleue* : clic pour allumer / éteindre ou faire pulser la LED avec animation lumineuse synchrone sur le schéma SVG.
        - *Couronne IR & filtre IR-Cut* : clic pour commuter le solénoïde mécanique de l'IR-Cut et allumer les projecteurs infrarouges de test.
        - *Trou microphone* : vumètre sonore réactif en temps réel affichant le niveau dBFS capté par ALSA.
      - **Vue arrière** :
        - *Grille haut-parleur* : clic pour jouer immédiatement un bip de test ou un carillon et valider la sortie audio.
        - *Fente carte MicroSD* : clic pour afficher la santé du support, l'espace disponible et lancer un benchmark de débit rapide.
        - *LED arrière rouge* : interrupteur on/off instantané.
        - *Bouton physique arrière* : voyant d'état GPIO dynamique indiquant en temps réel si le bouton est pressé ou relâché.
    - Zéro charge CPU/RAM pour la caméra : rendu 100 % SVG/CSS dans le navigateur client, réutilisant directement les endpoints CGI existants (`action.cgi`).
50. [~] *(2026-11-06, propriétaire : Pico CSS + shim faits, **Pico par défaut en rc31**, Bulma en secours puis **retiré en rc32** après validation sur les caméras ; Shoelace : pas maintenant. Mesures et références : test-queue `[ux-pico]`)* **Modernisation UI : Exploration des pistes Pico CSS & Shoelace (look haut de gamme, rapide et léger)** :
    *Propriétaire, 2026-11-05 : moteurs d'interface chargés à la volée (choix dans les réglages), Bulma reste intégré ;
    Pico / Shoelace se chargent depuis la carte SD si elle les a, sinon depuis un CDN (rien de plus dans la flash).*
    **Consignes du propriétaire (2026-11-05 soir) :**
    - **Dictionnaire / Shim d'adaptation sémantique Bulma -> Pico / Shoelace** : prévoir un fichier dictionnaire CSS/JS léger (~2-3 Ko) traduisant les classes Bulma existantes (`.card`, `.button.is-primary`, `.columns`, `.field.is-grouped`) vers les sélecteurs natifs de Pico ou les custom elements de Shoelace. Les pages HTML et scripts JS restent 100 % intacts sans rien casser.
    - **Stockage Flash vs SD/CDN** : Pico CSS minifié/gzippé (~10 Ko brut, ~3 Ko dans squashfs xz) peut intégrer la flash si souhaité. En revanche, Shoelace (> 350 Ko) reste obligatoirement chargé depuis la carte SD (`/mnt/sd/ext/www/`) ou CDN distant.
    - **Préalable** : avant tout travail sur #50, des tests précis de l'UI actuelle (captures de référence de chaque page, bureau / téléphone / sombre, et vérifications du comportement), faits par l'autre agent ; #50 ne commence qu'ensuite, en comparant à ces références. Voir l'entrée `[ui-baseline]` de `test-queue.md`.
    - Évaluer le remplacement ou l'évolution de Bulma vers des solutions modernes adaptées à l'embarqué :
      - **Piste 1 : Pico CSS** (champion de la légèreté, ~10 Ko gzippé) : CSS sémantique pur stylisant directement les balises HTML sans surcharger le code de classes, Dark Mode natif automatique sans JS, divise par 2 à 3 le poids des pages et la bande passante requise.
      - **Piste 2 : Shoelace (Web Components natifs)** : composants riches standardisés (`<sl-switch>`, `<sl-tooltip>`, `<sl-progress-ring>`, `<sl-dialog>`) offrant un rendu haut de gamme de type "UniFi / Synology", sans framework JS lourd (exécuté nativement par le moteur du navigateur).
      - Objectif : interface d'administration ultra-rapide, moderne, épurée et réactive avec un budget de transfert minimal.
51. [x] *(2026-11-05 soir : W6 et M1 faits, entrées `[secrets-get]`, `[mqtt-m1]` ; D1, D3 (`tc100-logfwd` / `libnetacl` compilés par la CI depuis le 2026-11-05 soir, `[ci-uclibc]`), D4, D5, D6, D7, D9 (sauf branches `/tmp/linux66` et archivage de `test-queue.md`) faits, entrée `[audit-d]` ; W3 : décision du propriétaire le 2026-11-05, on garde le bandeau rouge « identifiants par défaut » (`default_password_active`) et la limite d'essais `WEB_LOCKOUT`, pas de mot de passe aléatoire ni d'assistant obligatoire)* **Audit du 2026-11-04, points ouverts** (*2026-11-05 : B4, B5, B6, W2 (web et RTSP ; pas ssh), R1, R2, R3,
    D2, D8 faits, voir `audit-2026-11-04.md` §7 ; restent W3, W6, M1, D1, D3-D7, D9*) : B4, B5, B6, W2 (`NET_LAN_ONLY` sans effet sur le web, ssh et RTSP
    en 3.0 alors que la doc dit le contraire), W3 (mot de passe par défaut public, pas de limite d'essais), W6
    (secrets dans des GET), R1 (clients RTSP TCP sans expiration, `MAXCLI 4`), R2 (`httpfront` : un fork par
    connexion sans plafond), R3, D1-D7, D9.

## P2 — plus tard, seulement si un besoin apparaît

52. [x] *(activé par défaut depuis `[rc28-defaults]` : `SUPERVISOR_IMPL=c`)* *(2026-11-05 soir : jour/nuit et bouton reset faits dans `tc100-supervisord`, `SUPERVISOR_IMPL=c`, désactivé par défaut, entrée `[supervisord]` ; sound-detection ajouté le 2026-11-05 soir, `[supervisord-2]` ; housekeeper et cfg-persist restent en shell, volontairement : redémarreur et écriture flash)* Un seul démon C pour `sound-detection`, `housekeeper`, `auto-night-daemon`, `cfg-persist`,
    `service-watchdog`, `button-watch` (~1 Mo PSS au total) : beaucoup de logique testée à réécrire ; la RAM n'est
    pas le goulot (20 Mo stables la nuit, aucune fuite).
53. [x] *(2026-11-05 soir : `rwconf` libre compilé en CI, `getflag` / `getimage` retirés, `[rwconf-53]` ; `monvifd` retiré en rc32)* *(2026-11-05 : `monvifd` remplacé par `tc100-onvifd`, désactivé par défaut jusqu'à l'essai `[onvif]` ; restent
    `rwconf` / `getflag` / `getimage`)* Reconstruire `rwconf` / `getflag` / `getimage` depuis leurs sources en CI ; remplacer `monvifd` (binaire sans
    source ni licence) par un répondeur WS-Discovery libre.
    *Propriétaire, 2026-11-05 : ONVIF est utilisé → le remplacement de `monvifd` passe en P1, avec #12. #35 (WebRTC) :
    sans alourdir le CPU.*
    - **Cible Flash immédiate (suppression de `bin/monvifd`)** : Dès que `tc100-onvifd` est validé sur caméra, supprimer définitivement l'ancien binaire opaque `bin/monvifd` (gain direct de **228 Ko brut**, soit ~70-80 Ko de flash SquashFS).
    - **Remplacement des résidus 2.x (`rwconf`, `getflag`, `getimage`)** : Remplacer ces 3 anciens binaires uClibc (45 Ko au total) par un unique helper C minimaliste ou des fonctions intégrées directement dans `httpfront`/`tc100_rtsp`.

54. [x] *(2026-11-05 : fait, entrée `[flash-space]` ; mesuré : exclusions -65 Ko, BCJ -4 Ko sur nos binaires, le reste dépend de `ext/` ; le wizard ne charge plus Bulma au lieu du bundle)* **Gisements d'optimisation espace Flash SPI (gain net estimé : 150 à 250 Ko dans `stack.sqfs`, sans perte fonctionnelle)** :
    - *Filtre ARM pour SquashFS (`build-stack.sh`)* : ajouter l'option `-Xbcj arm` à la commande `mksquashfs` pour améliorer la compression XZ des binaires ELF ARM (`tc100_rtsp`, `httpfront`, `tc100-mqttd`, `tc100-onvifd`) de 5 à 8 % sans aucun surcoût en RAM lors de la décompression noyau (gain ~60 à 100 Ko flash).
    - *Tonalités audio de test (`sounds/`)* : exclure `sounds/test-1k-*.pcm` (141 Ko brut) de l'image flash via `-e` dans `build-stack.sh`. Ces fichiers ne servent qu'au banc d'essai usine/étalonnage et restent disponibles sur la carte SD ou via `generate_sounds.py` (gain ~40 à 50 Ko flash).
    - *Déduplication CSS WebUI (`www/css/`)* : `ui.bundle.min.css` intègre déjà Bulma + ui-modern + ui.css. Faire pointer `wizard.cgi` vers le bundle minifié et exclure les sources non groupées `bulma.1.0.2.purged.min.css` (121 Ko) et `ui.css` (41 Ko) de la flash (gain ~40 Ko flash).

55. [x] *(tous les chantiers C faits et activés par défaut depuis `[rc28-defaults]` ; `fr.js.gz` retiré en rc33)* **Chantiers de réécriture C ciblés pour gains RAM & Flash (feuille de route propriétaire 2026-11-05)** :
    - **Capture audio ALSA directe dans `tc100_rtsp` (#11)** : Éliminer le sous-processus `arecord` et le pipe Unix associé au profit d'un `snd_pcm_read` direct dans le serveur RTSP. Gain : **~660 Ko PSS** économisés, zéro fork, élimination des sauts de contexte noyau.
    - **Micro-démon superviseur unifié C (`tc100-supervisord`) (#52)** : Remplacer les boucles shell résidentes (`button-watch.sh`, `auto-night-daemon.sh`, surveillance `housekeeper`) par un seul processus C compact avec `poll()`. Gain : **~1 à 1,5 Mo de RAM PSS** récupérée et fin des forks cycliques (`read`, `cat /proc/uptime`).
    - *(2026-11-05 soir : fait, `MQTT_DISCOVERY_IMPL=c`, désactivé par défaut, entrée `[mqtt-disco]` ; mesuré : binaire +16 Ko bruts, gain de flash ≈ 5 Ko compressés seulement quand le code shell sera retiré, le gain réel est ~120 sous-shells de moins par connexion)* - **Découverte Home Assistant C dans `tc100-mqttd` (remplacement de `scripts/mqtt-bridge.sh`)** : Le script shell actuel pèse 121 Ko (2 981 lignes de shell générant du JSON statique pour Home Assistant). Intégrer la publication des topics d'autodiscovery HA directement dans le démon C `tc100-mqttd` ou un helper C dédié. Gain : **~35 à 45 Ko de flash SquashFS** libérés et fin des forks de parsing texte cycliques (`sed`/`awk`/`cat`).
    - *(2026-11-05 soir : première route faite, `statusline.cgi` natif, `HTTPFRONT_NATIVE=1`, désactivé par défaut, entrée `[httpfront-native]` ; binaire +6,5 Ko compressé, pas de gain de flash tant que les CGI restent en repli)* - **Handlers HTTP natifs en C dans `httpfront` (remplacement progressif de `state.cgi` / `action.cgi`)** : `state.cgi` (67 Ko, 1 534 lignes) et `action.cgi` (40 Ko, 1 193 lignes) forcent des forks lourds pour chaque commande web. Migrer les endpoints les plus sollicités en routes natives dans `httpfront`. Gain : **~40 à 60 Ko de flash** et latence d'action divisée par 20 (< 5 ms au lieu de 200 ms).
    - *(2026-11-05 soir, mesuré : retirer l'indentation de `fr.js` fait passer sa taille xz de 36 092 à 35 732 octets, soit 0,36 Ko : la squashfs xz compresse déjà les blancs ; non retenu. Le vrai poids est la copie `fr.js.gz` (40,7 Ko, incompressible) que `build-stack.sh` ajoute pour busybox httpd.)* - **Minification du dictionnaire français (`www/i18n/fr.js`)** : Le fichier pèse 121 Ko non minifié. Nettoyage et minification des chaînes avant SquashFS. Gain : **~15 à 25 Ko de flash**.

56. [x] *(activé par défaut depuis `[rc28-defaults]`, entrées `[opt-56]`)* *(2026-11-05 soir : 3 (console 5 min, `SERIAL_CONSOLE`), 4 (`VM_TUNE`) faits, 5 déjà câblé (R11-01) et validé, attend le noyau de #9 ; entrées `[opt-56]` ; 1 et 2 attendent leurs essais #11 / #19)* **Optimisations avancées RAM/CPU & comportement de secours (avis propriétaire 2026-11-05)** :
    - **1. Capture ALSA directe dans `tc100_rtsp`** : *Accord propriétaire*. Déjà pré-câblé dans `src/tc100rtsp/acap.c` (`RTSP_ALSA_DIRECT=1`, voir #11) ; à valider et passer par défaut une fois testé sans régression sonore.
    - **2. Détection de mouvement matérielle VPU / P-frame stats** : *Rapprochement avec l'existant*. Le propriétaire note à juste titre que c'était déjà proposé (#19 `[md-enc]`, `RTSP_MD_ENC=1`) : l'implémentation existante analyse les écarts de taille de trames P encodées (VPU) plutôt que du CPU pixel diff. À coordonner avec l'évaluation d'un seuil adaptatif VBR et l'essai `[md-enc]`.
    - **3. Gestion getty / console série avec extinction auto 5 min & réveil safe-mode** :
      - *Mise en garde et consigne du propriétaire* : la console UART physique reste allumée à chaque redémarrage pendant 5 minutes. Si aucune session n'est ouverte ou active après ces 5 min, la boucle `getty` est désactivée automatiquement (libérant ainsi la mémoire et le sous-shell).
      - *Filet de sécurité anti-crash (Safe-Mode)* : en cas de plantage, boucle de redémarrage ou problème matériel/logiciel (levée du flag `/tmp/safemode` par `boot-guard` après 3 reboots courts, ou alerte watchdog), le délai d'extinction est annulé et **la console série / `getty` est maintenue active en permanence** pour garantir le diagnostic et le dépannage direct par le port série sous toutes circonstances.
    - **4. Réglages noyau de pression cache VFS (`vfs_cache_pressure` / `dirty_ratio`)** : *Accord propriétaire car sans risque*.
      - Configuration dans `autorun-linux66.sh` : `sysctl -w vm.vfs_cache_pressure=150` (recycle agressivement les dentries/inodes en RAM basse) et `sysctl -w vm.dirty_background_ratio=5` / `sysctl -w vm.dirty_ratio=10`.
      - Zéro risque de perte de données : les écritures sur SD sont flushées plus tôt en arrière-plan sans bloquer les allocations vidéo.
    - **5. Smart Bitrate / Smart GOP sur VPU AK3918** : *Accord propriétaire*. Activer via `libmpi_venc_ex.so` / `libakuio` (`ak_venc_set_smart_config`) pour diviser le débit par 2 à 3 sur scènes nocturnes ou immobiles sans impact CPU.

57. [x] *(2026-11-05 soir : fait, `tests/test_wiring_e2e.py`, entrée `[wiring-57]`)* **Audit final exhaustif front/back & élimination du code mort (Consigne propriétaire 2026-11-05 soir, en toute fin de projet)** :
    - **Risque identifié** : suite au très grand nombre de modifications et d'ajouts réalisés aujourd'hui (W6, secrets, exclusions flash, bundle CSS, refontes de scripts, services-ui, endpoints CGI, migration WHEP/ONVIF), il existe un risque majeur de rupture de câblage silencieuse entre le front (JS/HTML/CGI) et le back (scripts shell, daemons C, variables d'environnement).
    - **Contrôle d'intégrité de bout en bout (End-to-End wiring check)** :
      - Pour chaque bouton, formulaire, slider, toggle et appel AJAX (`fetch` / `XMLHttpRequest`) de toutes les pages web (`index.html`, `settings.html`, `view_records.html`, `hardware.html`, `backup.html`, `logs.html`, `diagnostics.html`, etc.) : vérifier que l'endpoint CGI correspondant (`state.cgi`, `action.cgi`, `config_exchange.cgi`, etc.) existe, traite bien le paramètre exact, et produit la réponse attendue sans erreur 404 ni 500.
      - Vérifier que chaque paramètre sauvé dans `/mnt/config/*.conf` est correctement relu et honoré par les daemons et scripts de démarrage (`autorun-linux66.sh`, `tc100_rtsp`, `httpfront`, `tc100-mqttd`).
    - **Chasse au code mort (Deadcode hunt)** :
      - Détecter et supprimer les fonctions JS orphelines, variables shell non référencées, fichiers temporaires ou dépendances résiduelles non appelées.
      - Consolider la suite de tests automatisés (`tests/test_*.py`) pour sanctuariser ce câblage avant le tag 3.0.1 final.

58. [ ] **Nettoyage et élimination définitive des anciens composants remplacés (Consigne propriétaire 2026-11-05 soir, dès confirmation)** :
    - **Principe impératif du propriétaire** : une fois les nouveaux composants C validés sur caméra (rc28), supprimer systématiquement et définitivement les anciens fichiers et binaires obsolètes pour récupérer un maximum de place dans la Flash SPI (ne pas laisser cohabiter les deux implémentations indéfiniment).
    - **Cibles de suppression identifiées** :
      1. **Suppression coordonnée de `bin/monvifd` (après validation rc28)** :
         - Ancien binaire opaque 2.x de 228 Ko (remplacé par `tc100-onvifd`). Gain net : **~75 à 85 Ko de Flash SquashFS**.
         - *Condition impérative avant exclusion dans `build-stack.sh`* : nettoyer d'abord les références résiduelles dans `controlscripts/onvif` (retrait du fallback legacy), `scripts/common_functions.sh` (`build_binary_versions_block`), et `www/settings.html` afin que le test d'intégrité `tests/test_flash_image.py` reste 100 % vert.
      2. *(audit 2026-11-06, D9 : **pas tant que** `scripts/supervisor.sh` les lance comme tâches de `tc100-supervisord`)* **Suppression des scripts de supervision shell** : `scripts/auto-night-daemon.sh` et `scripts/button-watch.sh` (remplacés par `tc100-supervisord`).
      3. **Suppression ou dégraissage massif de `scripts/mqtt-bridge.sh`** : 121 Ko / 2 981 lignes de shell (remplacé par la découverte C `tc100-mqttd`). Gain net : **~35 à 45 Ko de Flash**.
      4. **Élimination de la dépendance à `arecord` dans la stack** : Une fois `RTSP_ALSA_DIRECT=1` figé par défaut, évaluer le retrait d'`arecord` de `ext/bin/` dans `build-stack.sh`.
      5. **Nettoyage des résidus 2.x (`bin/rwconf`, `bin/getflag`, `bin/getimage`)** : Remplacement ou suppression définitive. *(Note : `getflag`, `getimage` et l'ancien binaire `rwconf` ont déjà été supprimés de git ce soir !)*

59. [x] *(fait le 2026-11-07, `2e5e6b1` : CONFIG_SLUB_DEBUG=n, CONFIG_MAGIC_SYSRQ=n, CONFIG_PRINTK_TIME=n, CONFIG_SND_SUPPORT_OLD_API=n, CONFIG_SND_VERBOSE_PROCFS=n)* **Cure d'amaigrissement du noyau Linux 6.6 (`defconfig_cma`) — gain 90 à 120 Ko sur le uImage (Consigne propriétaire 2026-11-05 fin de soirée)** :
    - **Contexte** : le noyau Linux 6.6 (`uImage` compressé en XZ) pèse actuellement ~1,89 Mio pour une partition Flash stricte de 2,0 Mio (`0x39000`), ce qui laisse une marge très étroite.
    - **Objectif** : réduire l'empreinte du noyau à ~1,78 Mio sans supprimer aucune fonctionnalité matérielle utile de la TECKIN TC100 :
      1. *(audit 2026-11-06, D8 : **sans effet**, ces options n'ouvrent que des menus, aucun pilote derrière ; voir S14 pour les vraies options)* **Pilotes et stubs Wi-Fi / Ethernet tiers superflus (gain ~40-50 Ko)** : la caméra ne possède physiquement qu'un unique adaptateur Realtek RTL8188FU (`CONFIG_RTL8XXXU=y`). Désactiver les catégories et stubs de fondeurs absents (`CONFIG_WLAN_VENDOR_ATH=n`, `CONFIG_WLAN_VENDOR_BROADCOM=n`, `CONFIG_WLAN_VENDOR_INTEL=n`, `CONFIG_WLAN_VENDOR_MARVELL=n`, `CONFIG_WLAN_VENDOR_MEDIATEK=n`, `CONFIG_WLAN_VENDOR_RALINK=n`, `CONFIG_WLAN_VENDOR_ZYDAS=n`, `CONFIG_NET_VENDOR_BROADCOM=n`, `CONFIG_NET_VENDOR_INTEL=n`).
      2. **Options de débogage et tables de trace (gain ~35-50 Ko)** : retirer `CONFIG_SLUB_DEBUG=n` (validation lourde de mémoire inutile en prod), `CONFIG_MAGIC_SYSRQ=n` (pas de clavier physique, port série coupé après 5 min), `CONFIG_PRINTK_TIME=n` et les statistiques verbeuses ALSA procfs (`CONFIG_SND_VERBOSE_PROCFS=n`).
      3. **Sous-système audio OSS legacy (gain ~15-20 Ko)** : retirer la couche rétro-compatible obsolète des années 90 `CONFIG_SND_SUPPORT_OLD_API=n`.
    - **Vérification** : recompiler le noyau, vérifier la taille de `oipc.img` (< 1,80 Mio) et valider le boot sur caméra (.11).

60. [x] *(fait le 2026-11-07, `5c33621`, `8fb3e7b`, `0f80e5c`)* **Pack d'améliorations globales : Flash, Démarrage, Carte SD & Bruit Wi-Fi (Consigne propriétaire 2026-11-05 fin de soirée)** :
    - **1. Suppression du `.gz` pré-compressé de `fr.js` dans la Flash SquashFS (Gain Flash net : ~40 Ko)** :
      - *Constat* : `fr.js` (121 Ko) est actuellement stocké en double dans `stack.sqfs` sous sa forme `.js` et `.js.gz` (40,7 Ko). Comme SquashFS XZ compresse déjà tout le système de fichiers, stocker un fichier déjà gzippé (bruit incompressible pour XZ) gaspille ~40 Ko réels sur la flash SPI.
      - *Action* : Exclure `fr.js.gz` de la flash dans `build-stack.sh` et laisser `fr.js` seul (qui se compresse magnifiquement dans SquashFS XZ), servi directement par `httpfront`.
    - **2. Pré-allocation continue des enregistrements MP4 sur carte SD (`fallocate` dans `rec.c`)** :
      - *Constat* : Les écritures séquentielles par blocs de 4 Ko fragmentent la FAT32 et usent prématurément les blocs flash des cartes MicroSD.
      - *Action* : Pré-allouer la taille estimée du fichier vidéo (ex: tranche de 15 minutes = ~120 Mo) à l'ouverture via `posix_fallocate()` / `fallocate()`.
      - *Bénéfice* : Élimination de la fragmentation, écritures 3x plus fluides sans gel I/O, et prolongation par 5 de la durée de vie de la carte SD.
    - **3. Démarrage réseau ultra-rapide ("Quick-DHCP" / Lease cache)** :
      - *Constat* : La négociation DHCP initiale par broadcast prend 2,5 à 5 secondes au boot avant d'obtenir l'adresse IP.
      - *Action* : Mémoriser le dernier bail DHCP valide dans `/mnt/config/network.lease`. Au démarrage, `udhcpc` tente immédiatement une confirmation rapide `REQUEST` en unicast (ou applique l'adresse connue en arrière-plan).
      - *Bénéfice* : Caméra accessible et flux RTSP opérationnel en moins de 6 secondes après la mise sous tension.
    - **4. Filtrage du bruit réseau broadcast/multicast sur le dongle Wi-Fi (BPF / RX filtering)** :
      - *Constat* : Le trafic broadcast domestique (mDNS d'autres PC, SSDP, ARP, NetBIOS) réveille continuellement le CPU via les interruptions USB du pilote `rtl8xxxu`.
      - *Action* : Configurer un filtrage strict au niveau socket BPF ou restreindre les tables de hachage multicast USB pour ignorer les trames non pertinentes.
      - *Bénéfice* : Moins d'interruptions CPU par seconde, réduction de la chauffe du dongle USB, et connexion Wi-Fi plus stable.

61. [x] *(fait le 2026-11-07, `2e5e6b1` pour Support Bundle ; télémétrie HA déjà intégrée dans mqtt-bridge et tc100-mqttd)* **Chantiers d'intégration domotique & résilience système (Avis propriétaire 2026-11-05 fin de soirée : 2 oui, 4 oui ; 1 et 3 écartés)** :
    - **1. Domotique & Sécurité réseau (Point 2 validé)** :
      - *Télémétrie Home Assistant enrichie dans `tc100-mqttd`* : publication des métriques de santé matérielle sous forme d'entités HA natives (santé de la carte MicroSD, taux de paquets Wi-Fi réémis, uptime système précis).
      - *RTSP sécurisé sur TLS (RTSPS / port 322)* : exploiter `mbedTLS 2.28` (déjà intégrée pour WHEP et curl) pour encapsuler le flux RTSP dans une session TLS chiffrée de bout en bout pour les accès distants sans VPN.
    - **2. Automatisation & Résilience système (Point 4 validé)** :
      - *Rapport de diagnostic 1-clic ("Support Bundle" anonymisé)* : bouton dans Diagnostics générant une archive `.tar.gz` téléchargeable contenant les journaux récents (`dmesg`, logs d'audit, historique reboot), l'état des partitions MTD, la mémoire et la configuration active anonymisée (mots de passe masqués), pour faciliter le support communautaire et les tests.
      - *Watchdog applicatif prédictif (Soft-Recycle)* : surveillance proactive de l'allocation CMA vidéo dans `tc100_rtsp` ; si la mémoire vidéo approche d'un seuil critique de saturation (> 95 %), réinitialiser proprement les tampons de streaming à chaud sans provoquer de panique noyau ni interrompre la connectivité réseau.
    - *(Note : les points 1 [ISP/colorimétrie] et 3 [Smart Playback/miniatures timeline] ont été explicitement écartés par le propriétaire pour rester concentré sur l'essentiel).*

62. [x] **Consigne propriétaire (2026-11-07 matin) : RC33 avancée majeure & éradication des derniers blobs propriétaires (`/vendor`)** :
    - **Contexte** : l'encodeur libre `freeenc.h` (`RTSP_FREE_ENC=1`) est désormais fonctionnel et validé sur caméra (H.265 1080p + H.264 360p en direct, 0 erreur de décodage, 3 463 images).
    - **Derniers blobs restants à éliminer** : les 15 bibliothèques fermées copiées dans la partition Flash `/vendor` (1 Mio) : 7 bibliothèques Anyka (`libakv_encode.so`, `libmpi_venc_ex.so`, `libplat_*`) et les 8 bibliothèques uClibc/C++ d'époque (`libstdc++.so.6`, `libc.so.0`, etc.).
    - **Plan d'action complet validé par le propriétaire** :
      1. [x] **Compléter `freeenc.h`** : support H.264 en 1920×1080, H.264 en 1280×720 et H.265 en 1280×720 ajoutés (`src/h265enc/cmdlist.py`, `src/h265enc/listgen.h`, `src/h265enc/freeenc.h` `fe_open_wh`, `src/tc100rtsp/tc100_rtsp.c` `fe_p_open`) pour couvrir 100 % des configurations possibles de `tc100_rtsp` (1080p/720p H.264 et H.265 + sous-flux 360p H.264).
      2. [x] **Migration de `tc100_rtsp` et `libakuio` vers `musl`** : cibles `make -C src/tc100rtsp musl` (`tc100_rtsp-musl` avec `libakuio.c` intégré et `RTSP_FREE_ENC=1` automatique) et `make -C src/libakuio musl` (`libakuio-musl.so`) via `src/musl.mk` (`musl-gcc`), éliminant le chargeur uClibc et les stubs factices (`stubs.c` / `stub_pthread.c`) en mode 100 % libre.
      3. [x] **Suppression définitive des 15 bibliothèques vendeuses de la Flash** : après validation sur caméra (3.0.1-rc34 en production sur `.11`, `[freeenc-multires]` validé), `tc100_rtsp` est par défaut sur la cible `musl` + `RTSP_FREE_ENC=1`, et l'installation (`v3/install/stock-hook.sh`, `v3/install/install66.sh`) ne copie ni n'embarque plus aucune bibliothèque vendeuse dans la carte SD ou dans `vendor.sqfs` (seul `isp.conf` de ~12 Ko compressé est conservé dans la partition `vendor`).
    - **Gains majeurs** :
      - **RAM** : gain net estimé de **~1 à 1,5 Mo de RAM PSS** (fin de `libstdc++.so.6`, du runtime uClibc et des allocations C++ d'Anyka).
      - **Flash SPI** : libération/récupération potentielle de la partition `vendor` (1 Mio).
      - **Fiabilité** : encodage sur place (zero-copy), reset automatique du cœur ASIC en cas d'interruption perdue, et un unique runtime C moderne (`musl`) pour toute la caméra.

## Plan de RC historique (propriétaire, 2026-11-05 soir)

Ce plan précédait la rc28. Il prévoyait d'abord WHEP désactivé par défaut; la décision a ensuite changé et `WHEP=1`
est le défaut depuis rc28. Les autres décisions ci-dessous sont des notes historiques, pas le plan de travail courant.
Les décisions actuelles sont en tête de ce document.

## Hors implémenteur (propriétaire)

- *Fait le 2026-11-06 pour le dépôt (accord du propriétaire) : `_archive_v3-drafts/` supprimé de main (l'historique git le garde).* Reste : archiver ~50 notes anciennes du projet claude.ai.
- LED rouge : 2e couleur de la LED d'état en façade ? À vérifier sur caméra (réponse du 2026-11-05 : à vérifier).
- *Fait : D3, accord du 2026-11-05 : `src/libakuio/libakuio.so`, `src/httpfront/httpfront`, `src/jpegenc/jpegenc` retirés
  de git (la CI les construit).*
- Décisions B1 et W4 (voir `audit-2026-11-04.md` §6).
