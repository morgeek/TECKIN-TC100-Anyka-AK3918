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

---

## 5. Lot 4 (Vague 2) — Allègement noyau profond, ARM926 `-O2`, QoS WebRTC, `TCP_NODELAY` & garde CI F7 A/B

1. **[x] Allègement profond `patches/kernel-6.18/defconfig`** (essai SD requis ; `CONFIG_HZ_PERIODIC=y`, `CONFIG_BLK_DEV_LOOP=y`, `CONFIG_XZ_DEC_ARM=y` et `CONFIG_XZ_DEC_BCJ=y` conservés)
   - Désactivation des sous-systèmes inutilisés : pile `KEYS` / `SYSTEM_TRUSTED_KEYRING` / `ASYMMETRIC_*` / `X509` / `PKCS7` / `RSA` / `AKCIPHER` / `CRYPTO_SIG` / `ASN1` / `MPILIB` / `OID_REGISTRY`, 6 filtres XZ BCJ non-ARM32 (`X86`, `POWERPC`, `ARMTHUMB`, `ARM64`, `SPARC`, `RISCV`), `BLK_DEV_RAM`, `SCSI_MOD`, `SYSVIPC`, `RSEQ`, `MEMBARRIER`, `AIO`, `SYSFS_SYSCALL`, `CACHESTAT_SYSCALL`, `ALLOW_DEV_COREDUMP`, `EXPORTFS`, `FHANDLE`, `NET_RX_BUSY_POLL`, `CFG80211_CRDA_SUPPORT`, `CRYPTO_CRC32C`, `NETWORK_FILESYSTEMS`.

2. **[x] Optimisations ARM926 des boucles chaudes `tc100_rtsp`**
   - `src/tc100rtsp/Makefile` : les 5 modules chauds (`tc100_rtsp.c`, `rtsp_isp.c`, `rtsp_proto.c`, `rtsp_motion.c`, `adsp.c`) compilent en **`-O2`** (avec tous les drapeaux `$(MUSL_CFLAGS)` / durcissement conservés) et les modules froids restent en **`-Os`**.
   - Suppression des divisions logicielles (`__aeabi_idiv`) dans les boucles pixel : `md_frame` (`rtsp_motion.c`), `d_luma` et pointeurs incrémentaux `sub_scale` (`tc100_rtsp.c`), précalcul `hue_c`/`hue_s` dans `hue_cpu_sync()` (`rtsp_isp.c`).

3. **[x] Latence réseau, QoS WebRTC & protection OOM**
   - `src/whep/tc100_whep.c` : marquage DSCP WMM `AC_VI` (`WHEP_DSCP=0x88`, `0` = off) + `SO_SNDBUF=262144` sur la socket UDP, `TCP_NODELAY` sur HTTP et RTSP loopback (`SO_RCVBUF=262144`).
   - `src/httpfront/httpfront.c` : `TCP_NODELAY` sur la socket d'écoute (hérité sur chaque client accepté, supprime les pauses Nagle + delayed-ACK de 40 ms sur les JSON `dash.cgi`/`statusline.cgi`).
   - `v3/autorun-linux66.sh` : protection `oom_score_adj=-900` étendue à `tc100-httpsd`, `tc100-supervisord` et `dropbear`.

4. **[x] Garde CI F7 A/B stricte (`.github/workflows/build-firmware.yml`)**
   - Vérification obligatoire `scripts/flash_budget.py --layout f7` sur `oipc-f7.img` et `stack.sqfs` en plus de la garde F6 et `ci-vendor-budget.sh`.

---

## 6. Lot 5 (Vague 3) — Mbed TLS 4.1.2 allégé, alignement ELF 4 Kio, RAM noyau & SSH hors-ligne

1. **[x] Mbed TLS 4.1.2 / TF-PSA-Crypto (`v3/buildroot/package/mbedtls4/mbedtls4.mk`)**
   - Désactivation de 29 macros inutilisées vérifiées dans Mbed TLS `4.1.2` (`SHA3_*`, `RIPEMD160`, `MD5`, `CCM*`, `CMAC`, `CFB`, `OFB`, `PBKDF2_*`, `RSA_OAEP`, `RSA_PKCS1V15_CRYPT`, `SECP_R1_521`, `MONTGOMERY_448`, `ERROR_C`, `DEBUG_C`, `VERSION_FEATURES`, `SSL_RENEGOTIATION`, `SSL_ALPN`, `SSL_CONTEXT_SERIALIZATION`, `SSL_MAX_FRAGMENT_LENGTH`, `SSL_DTLS_CLIENT_PORT_REUSE`, `PKCS7_C`, `X509_CRL_PARSE_C`, `X509_CSR_PARSE_C`, `X509_CSR_WRITE_C`). `MBEDTLS4_SET` et `MBEDTLS4_REQUIRED` restent inchangés.

2. **[x] Dropbear instantané hors-ligne (`v3/buildroot/configs/tc100_defconfig`)**
   - `BR2_PACKAGE_DROPBEAR_DISABLE_REVERSEDNS=y` (supprime les délais DNS inverses à la connexion SSH sur LAN isolé et allège `dropbear`).

3. **[x] Alignement ELF 4 Kio (`src/musl.mk`, `src/netacl/Makefile`)**
   - Ajout de `-Wl,-z,max-page-size=4096,-z,common-page-size=4096` pour supprimer le bourrage `0x10000` (64 Kio) sur les 11 binaires `musl` autonomes et `libnetacl-musl.so`, aligné sur Bootlin (`0x1000`).

4. **[x] RAM noyau statique & nettoyage initramfs (`patches/kernel-6.18/defconfig`, `v3/S39tc100-linux66`)**
   - `CONFIG_LOG_BUF_SHIFT=15` (32 Kio de tampon `dmesg`, ~135 Kio de RAM statique libérés), `CONFIG_BASE_SMALL=y`, désactivation de `FUTEX_PI`, `ETHERNET`, `USB_NET_DRIVERS`, `INPUT_LEDS`, `I2C_MUX`, `I2C_CHARDEV`, `GPIO_CDEV`/`GPIO_CDEV_V1`, `GPIO_GENERIC_PLATFORM`, `USB_ANNOUNCE_NEW_DEVICES`, `USB_DEFAULT_PERSIST` (`HZ_PERIODIC`, `BLK_DEV_LOOP`, `XZ_DEC_ARM`, `VM_EVENT_COUNTERS`, `SND_PROC_FS`, `GPIO_SYSFS`, `FUTEX` conservés).
   - Retrait de l'appel mort `modprobe vfat` dans `v3/S39tc100-linux66` (`CONFIG_VFAT_FS=y`, sans modules).

---

## 7. Résultats CI & terrain mesurés (`02/01/2027`, commit `755eb18d`)

### Tailles CI (build `53266892799` & `test_hrtimers` `53268741638`)

| Élément | Base `v6.18.67` | Final `v6.18.71` (`755eb18d`) | Gain / Marge |
|---|---:|---:|---|
| `oipc.img` (noyau F6) | `1 761 460 B` | **`1 683 652 B`** | **−77 808 B (−76,0 KiB)** · **`409 600 B` libres** |
| `oipc-f7.img` (noyau F7 A/B) | `1 761 524 B` | **`1 683 720 B`** | **`409 600 B` libres** |
| `oipc.img` (`test_hrtimers=true`) | — | **`1 688 844 B`** | **`405 504 B` libres** (SD uniquement) |
| `stack.sqfs` (slot F7 `1 896 448 B`) | `1 843 200 B` | **`1 765 376 B`** | **−90 112 B (−88,0 KiB)** · **`131 072 B` libres** |
| `oipcrd66.gz` (initramfs) | `1 086 340 B` xz | **`1 085 532 B` xz** | paddé `2 012 654 B` · **`81 920 B` libres** |
| RAM noyau statique (`System.map`) | `4 876 036 B` (V2) | **`4 707 588 B`** | **−168 448 B (−164,5 KiB)** |

---

## 8. Lot 6 (Vague 4) — Correctif USB RX overflow, Mbed TLS `-O2`, rollback F7 Web UI & CI

1. **[x] Débordement FIFO USB RX (`patches/kernel-6.18/series/0003-usb-host-anyka-add-the-USB-OTG-host-controller-drive.patch`)**
   - Sur `USB_PID_IN` avec `len > ep->length` : `printk_ratelimited(KERN_WARNING ...)` pour éviter la saturation de `dmesg`, **abandon du paquet tronqué** (`urbstat = -EOVERFLOW` sans avancer `urb->actual_length`), et purge immédiate de la FIFO matérielle (`USB_RXCSR1_FLUSHFIFO` / `USB_CSR02_FLUSHFIFO`) pour empêcher la désynchronisation vers `rtl8xxxu`/`mac80211`.

2. **[x] Activation effective de `-O2` sur `mbedtls4`** (`v3/buildroot/package/mbedtls4/mbedtls4.mk`)
   - Ajout explicite de `-DCMAKE_BUILD_TYPE=Release` afin que CMake applique réellement `-DCMAKE_C_FLAGS_RELEASE="-O2 -DNDEBUG"` après `CMAKE_C_FLAGS` de Buildroot.

3. **[x] Rollback F7 A/B en 1 clic dans l'UI Web** (`www/cgi-bin/update.cgi`, `src/webui/settings/{70-tab-backup,84-script-update}.html`, `www/settings.html`, `tests/test_f7_ab.py`)
   - `POST:rollback` vérifie `f7_layout`, contrôle la signature SquashFS (`hsqs`) du slot inactif, bascule via `ab-slot.sh set-pending <slot> 2` (retour automatique garanti en cas d'échec de boot) et redémarre. Les caméras F6 conservent le refus `unsupported`.

4. **[x] Alignement `build-stack.sh` & image Docker CI GHCR**
   - `v3/build-stack.sh` accepte désormais `--layout f6|f7` (ou `FLASH_LAYOUT=f6|f7`) pour fixer `STACK_MAX` (`2 830 336` / `1 896 448`).
   - Ajout de `tests/docker/Dockerfile.ci` et `.github/workflows/ci-image.yml` pour pré-construire `ghcr.io/<owner>/tc100-ci:latest` (hebdomadaire + manuel).
| Mbed TLS `4.1.2` (`.so` partagés) | `695 800 B` | **`486 724 B`** | **−209 076 B (−30,0 %)** (`libmbedtls` −50,6 %) |

### Terrain flash native F7 A/B (`IPCAM1` & `IPCAM2`)

| Métrique | `IPCAM1` (`a → b 0 1`) | `IPCAM2` (`b → a 0 1`) |
|---|---|---|
| `smoke-check.sh --full` | **`RESULT: OK`** | **`RESULT: OK`** |
| `MemTotal` | `60 052` → **`60 384 kB`** (+332 kB) | `60 052` → **`60 384 kB`** (+332 kB) |
| `MemAvailable` | `12 076` → **`14 540 kB`** (+2 464 kB) | `12 760` → **`15 280 kB`** (+2 520 kB) |
| `tc100_rtsp` PSS | `894` → **`597 kB`** (−33 %) | `989` → **`715 kB`** (−28 %) |
| `tc100-httpsd` PSS | `762–787` → **`643 kB`** | `762–787` → **`635 kB`** |
| `wext_warnings` | **`0`** (`nl80211`) | **`0`** (`nl80211`) |
| `tc100_rtsp` erreurs | `pic_fail=0 dq_err=0 qbuf_err=0 dropped=0` | `pic_fail=0 dq_err=0 qbuf_err=0 dropped=0` (main + sub) |
| Gigue RTP (`jit_us`) | `4 353 – 10 408 µs` (`jit_max 95 937 µs`) | `21 183 µs` (`jit_max 107 474 µs`) |
| HTTP / HTTPS | `302` / `302` | `302` / `302` |

### Reste à observer / tester sur le terrain
- `HRTIMER-SD-01` (`test_hrtimers=true` + `RTSP_PACE_US`) : essai SD optionnel (non flashé).
- Endurance > 24–72 h et bascule nuit/IR/`AWB-SHORTDAY` sur `6.18.71+`.
- WebRTC (`tc100-whep`) dans un navigateur réel avec Mbed TLS `4.1.2` allégé + `WHEP_DSCP=0x88`.
- Déclenchement réel de `wr_hub_reprobe()` (panne USB Wi-Fi) et mise à jour OTA F7 signée `v3.6.3`.

### Finitions finales (`DEV`, prêtes pour `v3.6.3`)
- [x] `controlscripts/https-server` : `oom_score_adj=-900` appliqué au démarrage de `tc100-httpsd`.
- [x] `src/fetch/tc100_fetch.c` : initialisation `sv = NULL` (`-Wsometimes-uninitialized` propre sous Clang `-Werror`).
- [x] `v3/buildroot/package/mbedtls4/mbedtls4.mk` : `-DCMAKE_C_FLAGS_RELEASE="-O2 -DNDEBUG"` (ChaCha20-Poly1305, AES-GCM, X25519, SHA-256 et P-256 en `-O2`, garde CI F7 A/B active).
