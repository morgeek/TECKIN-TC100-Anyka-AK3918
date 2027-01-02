# Plan de la 3.6.3 : OTA F7 A/B complet, veille LTS et durcissement final

**Audit du 02/01/2027.** Ce document consigne l'état terrain mesuré après 62 h de production en **F7 A/B** et les 3 lots prioritaires pour la version **`3.6.3`**.

---

## 1. Télémétrie terrain mesurée (`02/01/2027`)

| Métrique | `IPCAM2` (`3.6.1`, F7 A/B slot `b`, sans SD) | `IPCAM1` (`3.6.1`, F7 A/B slot `a`, WireGuard `wg0`) |
|---|---|---|
| État / Uptime | `b 0 1`, **62 h** continu (`223 199 s`) | `a 0 1`, **18 h 24** (`66 338 s`, après reboot `net-guard` `01/01 06:32`) |
| Mémoire libre (`MemAvailable`) | `12 796 kB` (`/tmp` `3 %`, `940 kB`) | `12 124 kB` (`/tmp` `3 %`, `996 kB`) |
| Réglages (`cfg-persist`) | `seq 537`, `20 607 / 64 672 B` (32 %) | `seq 705`, `23 140 / 64 672 B` (36 %) |
| Vidéo (`tc100_rtsp`) | `13,53 % CPU`, `989 kB PSS`, `starts 1`, `pic_fail 0`, `dq_err 0`, `qbuf_err 0` | `9,67 % CPU`, `894 kB PSS`, `starts 1`, `pic_fail 0`, `dq_err 0`, `qbuf_err 0` |
| Wi-Fi (`wifi-quality`) | `rssi=-25 dBm`, `loss_pct_1h=0 %` | `rssi=-56 dBm`, `loss_pct_1h=0 %` |

Consommation des autres démons (CPU moyen / PSS) :
- `housekeeper.sh` : `0,55–0,64 % CPU`
- `tc100-supervisord` : `0,22–0,26 % CPU` (`107–131 kB PSS`)
- `cfg-persist` : `0,14–0,16 % CPU` (`200 kB PSS`)
- `tc100-onvifd` : `0,07–0,08 % CPU` (`180 kB PSS`)
- `tc100-httpsd` : `0,02 % CPU` (`762–787 kB PSS`)

Comportements validés en conditions réelles dans `events-last.log` (27/12 → 01/01) : `LAN-IP`, `NETGUARD-PEERS`, `ONE-RESTART`, `MULTI-WIFI`, `EVENTS`, `OTA-01`, `SIGN-RELEASE`.

---

## 2. Lot 1 (P1) — Chaîne OTA & Signature F7 A/B complète

Aujourd'hui, les caméras passées en **F7 A/B** (`IPCAM1`, `IPCAM2`) présentent 3 angles morts sur la mise à jour Web :

1. **Signature du paquet `tc100-<ver>-f7-update.tar`**
   - `.github/workflows/build-firmware.yml` ne renomme que `tc100-$V-update.tar` (F6) en `-unsigned.tar` ; l'archive F7 sort non signée sous son nom final et est refusée par `UPDATE_REQUIRE_SIG=1`.
   - `scripts/sign_update.py` (`scripts/sign-release.sh`) ne télécharge et ne signe que l'archive F6.
   - **Action :** publier `tc100-$V-f7-update-unsigned.tar` en CI, signer et vérifier **les deux archives (F6 et F7)** dans `sign_update.py` avec mise à jour de `SHA256SUMS.txt` / `MD5SUMS.txt`, et couvrir dans `tests/test_sign_release.py`.

2. **Sélection automatique F6 vs F7 dans la mise à jour en 1 clic**
   - `scripts/update-check.sh` et `www/cgi-bin/update.cgi` ciblent en dur `tc100-<ver>-update.tar` (F6).
   - **Action :** détecter `stack_a` / `stack_b` pour cibler `tc100-<ver>-f7-update.tar` sur F7 A/B (et garder `tc100-<ver>-update.tar` sur F6) avant tout téléchargement (`make_room`), avec tests hôte (`tests/test_update_fetch.py` / `tests/test_f7_ab.py`).

3. **Visibilité F7 A/B dans l'interface Web**
   - Exposer le layout flash (`F6` ou `F7 A/B`), le slot actif (`a` / `b`), l'état (`confirmé` / `essai`) et la capacité `cfg-persist` (`64 Kio`) dans `www/cgi-bin/devinfo.cgi`, `scripts/state.d/` et `src/webui/settings/` (reconstruit via `src/webui/build-settings.sh`).

---

## 3. Lot 2 (P1) — Réparation `lts-watch.yml` & Bump LTS du `01/01/2027`

1. **Bug du rapport CVE dans `.github/workflows/lts-watch.yml`**
   - Le run planifié `53154618747` (Issue #30) a affiché `cve-report.sh summary: no output`.
   - Cause : `python3 scripts/sbom.py --out /tmp/lts-watch` traite `--out` comme un **préfixe de fichier** (il crée `/tmp/lts-watch.cdx.json`) et non un dossier ; le test `[ -s /tmp/lts-watch/sbom.cdx.json ]` est donc toujours faux.
   - **Action :** corriger en `--out /tmp/lts-watch/sbom` dans `.github/workflows/lts-watch.yml` et actualiser la mention `3.6.0` dans `scripts/lts-watch.py`.

2. **Mises à jour LTS amont détectées au `01/01/2027` (`.github/ci-pins.sh`)**
   - **Linux 6.18 LTS :** `v6.18.67` → **`v6.18.71`** (essai carte SD obligatoire avant tout flash).
   - **Buildroot 2025.02 LTS :** `2025.02.20` → **`2025.02.21`**.
   - **Mbed TLS 3.6 LTS** (tests hôte uniquement) : `3.6.7` → **`3.6.8`** (l'image caméra est déjà sur Mbed TLS `4.1.2`, à jour).

---

## 4. Lot 3 (P2–P3) — Résilience USB Wi-Fi, 0 alerte CodeQL, 0 warning WEXT & `defconfig`

1. **Re-énumération USB dans `scripts/wifi-recover.sh`**
   - Incident réel sur `IPCAM1` le `01/01` à `05:24–06:32` : après perte passerelle, `wr_reprobe()` a échoué avec `no USB Wi-Fi device to probe`, le cycle GPIO 523 n'a pas fait réapparaître `/sys/bus/usb/devices/1-1`, et `net-guard` a fini par redémarrer à `911 s` (récupération immédiate au boot).
   - **Action :** lorsque `1-1` est absent après le cycle GPIO 523, tenter une ré-autorisation du root-hub (`/sys/bus/usb/devices/usb1/authorized` `0 → 1`) ou un `unbind`/`bind` du contrôleur plateforme USB avant de laisser `net-guard` redémarrer.

2. **Passer de `10` à `0` alerte CodeQL ouverte**
   - Les 10 dernières alertes ouvertes sont toutes `cpp/toctou-race-condition` (`stat`/`lstat`/`access` avant `open`/`unlink`) : `src/tc100rtsp/rtsp_night.c:107`, `src/tc100rtsp/util.h:333`, `src/tc100rtsp/alisten.c:114`, `src/tc100rtsp/livemp4.c:257`, `src/tc100rtsp/clip.c:108`, `src/httpsd/tc100_httpsd.c:305`.
   - **Action :** remplacer `stat() + open()` par `open(..., O_NOFOLLOW) + fstat(fd)` (et `fstat(2, &sb)` dans `log_rotate`).

3. **Zéro warning WEXT dans `dmesg` & allègement `defconfig` noyau**
   - Aligner `src/httpfront/dash.h` + `status.h` et `scripts/wifi-signal.sh` sur `/tmp/wifi-signal.avg` / `nl80211` pour éliminer le dernier `warning: 'sh' uses wireless extensions` au boot.
   - Évaluer (essai SD d'abord) la désactivation de `CONFIG_CFG80211_WEXT`, `CONFIG_WEXT_PROC`, `CONFIG_COREDUMP` et `CONFIG_ELF_CORE` dans `patches/kernel-6.18/defconfig` (~25–40 Kio gagnés).

4. **Optionnel (essai SD) — `HIGH_RES_TIMERS + NO_HZ_IDLE`**
   - Tester le soak du noyau `test_hrtimers` déjà câblé dans `build-firmware.yml` (`usleep` précis, suppression du tick 100 Hz au repos).
