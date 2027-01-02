# Plan de la 3.6.3 : OTA F7 A/B complet, veille LTS et durcissement final

**Audit du 02/01/2027 (implémenté sur `DEV`).** Ce document consigne l'état terrain mesuré après 62 h de production en **F7 A/B** et les 3 lots livrés pour la version **`3.6.3`**.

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

1. **[x] Signature du paquet `tc100-<ver>-f7-update.tar`** (`156282c6` + tests `tests/test_sign_release.py`)
   - `.github/workflows/build-firmware.yml` publie `tc100-$V-f7-update-unsigned.tar` ; `scripts/sign_update.py` (`scripts/sign-release.sh`) signe et vérifie **les deux archives (F6 et F7)** et met à jour `SHA256SUMS.txt` / `MD5SUMS.txt`.

2. **[x] Sélection automatique F6 vs F7 dans la mise à jour en 1 clic** (`156282c6` + tests `tests/test_update_fetch.py`)
   - `scripts/update-check.sh` et `www/cgi-bin/update.cgi` détectent `stack_a` / `stack_b` pour cibler `tc100-<ver>-f7-update.tar` sur F7 A/B (et refuser un paquet F6 planté dans `/tmp/update_status.json`).

3. **[x] Visibilité F7 A/B dans l'interface Web** (`devinfo.cgi`, `update.cgi`, `src/webui/settings/{70-tab-backup,84-script-update}.html` reconstruit via `build-settings.sh`, testé dans `tests/test_f7_ab.py` et `tests/test_update_fetch.py`)
   - Layout (`F6` / `F7 A/B`), slot actif (`a` / `b`), état (`confirmed` / `trial`) et capacité `cfg-persist` (`64 Kio` / `32 Kio`).

---

## 3. Lot 2 (P1) — Réparation `lts-watch.yml` & Bump LTS du `01/01/2027`

1. **[x] Bug du rapport CVE dans `.github/workflows/lts-watch.yml`** (`156282c6`)
   - Corrigé en `--out /tmp/lts-watch/sbom` et mention `3.6.x` actualisée dans `scripts/lts-watch.py`.

2. **[x] Mises à jour LTS amont du `01/01/2027` dans `.github/ci-pins.sh`** (essai carte SD obligatoire avant tout flash)
   - **Linux 6.18 LTS :** `v6.18.67` → **`v6.18.71`** (`68322516d3972657bbf338e17fd1dcad276aa2ad`).
   - **Buildroot 2025.02 LTS :** `2025.02.20` → **`2025.02.21`** (`6b6878cd7492cbe4aa0850b649a07599569022c0`).
   - **Mbed TLS 3.6 LTS** (tests hôte uniquement) : `3.6.7` → **`3.6.8`** (`bc54b818...`; l'image caméra reste sur Mbed TLS `4.1.2` LTS).

---

## 4. Lot 3 (P2–P3) — Résilience USB Wi-Fi, 0 alerte CodeQL, 0 warning WEXT & `defconfig`

1. **[x] Re-énumération USB dans `scripts/wifi-recover.sh`** (`156282c6` + tests `tests/test_feat30.py`)
   - Ajout de `wr_hub_reprobe()` (`/sys/bus/usb/devices/usb1/authorized` `0 → 1`) lorsque `1-1` disparaît après le cycle GPIO 523.

2. **[x] 0 alerte CodeQL TOCTOU dans le code** (`156282c6` + `clip.c` `dirfd`/`fstatat`/`unlinkat` + `tc100_httpsd.c` `open(O_NOFOLLOW)`/`fstat`/`read`)
   - Les 10 alertes `cpp/toctou-race-condition` sont corrigées (confirmation au prochain scan CodeQL après fusion `DEV → main`).

3. **[x] Zéro warning WEXT & allègement `defconfig` noyau** (`WEXT-TRIM-01`, essai SD requis)
   - `scripts/wifi-signal.sh`, `src/httpfront/{status,dash}.h`, `scripts/wifi-aim.sh` et `v3/install/compat-check.sh` lisent `/tmp/wifi-signal.avg` / `nl80211` en priorité ; `autorun-linux66.sh` et `wifi-apply` amorcent `/tmp/wifi-signal.avg` via `iw dev wlan0 link` ; `wpa_supplicant` passe `-D nl80211`.
   - `patches/kernel-6.18/defconfig` désactive `CONFIG_WEXT_CORE`, `CONFIG_WEXT_PROC`, `CONFIG_CFG80211_WEXT`, `CONFIG_COREDUMP` et `CONFIG_ELF_CORE`.

4. **[x] Gigue RTP & QoS Wi-Fi (`RTP-JITTER-01`) + noyau `test_hrtimers` SD (`HRTIMER-SD-01`)**
   - `src/tc100rtsp/{util.h,tc100_rtsp.c,rtsp_proto.c}` : horodatage matériel V4L2 monotone (`RTSP_HW_TS=1`), marquage DSCP WMM vidéo `AC_VI` (`RTSP_DSCP=0x88`) + `SO_SNDBUF=256 Ko`, télémétrie entière RFC 3550 `rtp_jit_us`/`rtp_jit_max_us` dans `tc100_rtsp.stat`, et micro-lissage UDP optionnel `RTSP_PACE_US` (auto-désactivé sans timers haute résolution).
   - Noyau SD `test_hrtimers=true` (`CONFIG_HIGH_RES_TIMERS=y` + `CONFIG_NO_HZ_IDLE=y`) compilé via `workflow_dispatch` uniquement (la base `defconfig` reste `CONFIG_HZ_PERIODIC=y`).
