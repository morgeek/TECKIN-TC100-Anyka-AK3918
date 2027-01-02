# Liste de l'implémenteur

**État au 2027-01-02.** Ce fichier dit où en est le projet et quoi faire ensuite, rien d'autre. Le détail des cycles passés est dans
[archive/](archive/README.md).

| | |
|---|---|
| `main` | **`v3.6.2`** (taguée et signée `b0b2065e`, correctif `[lan-ip]`, attestation SLSA, `.github/release.yml`, Discussion #29) |
| `DEV` | `755eb18d` — **`3.6.3` Vagues 1–3** ([plan-3.6.3.md](plan-3.6.3.md)), 4/4 workflows CI verts |
| IPCAM1 | `3.6.2`/V3 (`755eb18d`) en flash native **F7 A/B** (`b 0 1`, `6.18.71+`, `MemTotal 60 384 kB`, `MemAvailable 14 540 kB`, `tc100_rtsp 597 kB PSS`, `wext_warnings=0`, `RESULT: OK`) |
| IPCAM2 | `3.6.2`/V3 (`755eb18d`) en flash native **F7 A/B** (`a 0 1`, `6.18.71+`, sans SD, sauvegarde Mac vérifiée, `MemTotal 60 384 kB`, `MemAvailable 15 280 kB`, `tc100_rtsp 715 kB PSS`, `wext_warnings=0`, `RESULT: OK`) |

## À faire maintenant (`3.6.3`, prêt sur `DEV`)

Détail complet et télémétrie : [plan-3.6.3.md](plan-3.6.3.md).

- [x] **Lot 1 (P1) — OTA & signature F7 A/B :** `tc100-$V-f7-update-unsigned.tar` en CI, signature F6 + F7 dans `sign_update.py`, sélection auto F6/F7 dans `update-check.sh` / `update.cgi`, layout/slot dans `devinfo.cgi` et *Settings → Update*.
- [x] **Lot 2 (P1) — Veille LTS :** `--out /tmp/lts-watch/sbom` dans `lts-watch.yml`, pins `Linux v6.18.71`, `Buildroot 2025.02.21`, `Mbed TLS 3.6.8` (hôte).
- [x] **Lot 3 (P2–P3) — Résilience, gigue RTP & WEXT :** `wr_hub_reprobe()` USB, 10/10 TOCTOU CodeQL corrigés, `RTSP_HW_TS` + `RTSP_DSCP=0x88` + `rtp_jit_us` + `RTSP_PACE_US`, lecteurs Wi-Fi `avg`/`nl80211`, retrait `WEXT`/`COREDUMP` dans `defconfig`, noyau SD `test_hrtimers=true`.
- [x] **Lot 4 (Vague 2) — Optimisation finale :** allègement profond `defconfig` (`KEYS`/X.509/6 BCJ/`BLK_DEV_RAM`/`SCSI_MOD`/`SYSVIPC`/`RSEQ`/`AIO`…), `-O2` + zéro division pixel sur les 5 modules chauds `tc100_rtsp`, `WHEP_DSCP=0x88` + `TCP_NODELAY` (`whep` + `httpfront`), OOM `-900` étendu (`httpsd`/`supervisord`/`dropbear`), garde CI F7 A/B.
- [x] **Lot 5 (Vague 3) — RAM, flash & ELF :** 29 macros Mbed TLS `4.1.2` retirées, `BR2_PACKAGE_DROPBEAR_DISABLE_REVERSEDNS=y`, alignement ELF `4096` (`musl.mk`/`netacl`), noyau `LOG_BUF_SHIFT=15` + `BASE_SMALL=y` + pilotes morts retirés (`ETHERNET`/`GPIO_CDEV`/`I2C_CHARDEV`/`FUTEX_PI`…), retrait `modprobe vfat`.
- [x] **Lot 6 (Vague 4) — Finalisation terrain & UX :** correctif `USB_PID_IN(OverFlow)` (`printk_ratelimited` + purge FIFO sans paquet tronqué, patch `0003`), `CMAKE_BUILD_TYPE=Release` sur `mbedtls4.mk`, rollback F7 A/B 1-clic dans l'UI Web (`update.cgi` + `settings.html`), `--layout f6|f7` dans `build-stack.sh`, et `Dockerfile.ci` + `ci-image.yml` (GHCR).
- [ ] **Endurance & release `v3.6.3` :** observer 24–72 h sur `IPCAM1` + `IPCAM2` (nuit/IR, WebRTC navigateur), optionnel `HRTIMER-SD-01` sur SD, puis fusion `DEV → main`, tag `v3.6.3` et `sh scripts/sign-release.sh v3.6.3` quand le propriétaire le dira.

Ce qui attend une caméra ou le propriétaire : [test-queue.md](test-queue.md).

## Règles du propriétaire

- **Essais silencieux :** `BOOT_SOUND=0`, pas de sirène, le moins de redémarrages possible.
- Chaque rc : carte SD, résultats notés, corrections, flash, résultats notés, jusqu'à une version stable.
- IPCAM2 : flash direct, après IPCAM1, avec son accord et une copie complète de sa flash sur son ordinateur (pas de carte pour la sauvegarde).
- Pas de pré-version publique. Il pousse les tags et signe (`sh scripts/sign-release.sh vX.Y.Z`).
- Aucune adresse, aucun nom de réseau, aucun mot de passe réel dans le dépôt.

## Dette technique : la 3.6.0 (fait sur `DEV`)

Ordre, options retirées et critères : [plan-3.6.0.md](plan-3.6.0.md) (PR #26 et #27 fusionnées dans `DEV`).

- [x] **REF-01.** `src/tc100rtsp/tc100_rtsp.c` (5 605 → 1 750 lignes) : `rtsp_internal.h` + `rtsp_isp.c`, `rtsp_proto.c`, `rtsp_auth.c`, `rtsp_audio.c`, `rtsp_night.c`, `rtsp_motion.c` (0 warning).
- [x] **REF-02.** `scripts/mqtt-bridge.sh` (3 357 → 913 lignes) : modules `scripts/mqtt.d/` chargés à la demande.
- [x] **REF-03.** `www/settings.html` et `src/webui/index/95-settings-page.js` : découpés par onglet (`src/webui/settings/`).
- [x] **REF-04.** `src/onvifd/onvifd.c` (2 362 → 213 lignes) : `onvifd.h` + 5 modules `onvif_*.c`.
- [x] **REF-05.** `www/cgi-bin/state.cgi` et `action.cgi` : modules `scripts/state.d/` et `action.d/`.
- [x] **REF-06.** Retrait de la série noyau 6.6 (`archive/kernel-6.6`), Linux 6.18 unique (`build-firmware.yml` + `build-userspace.yml`).

## Plus tard

- Image GHCR `tc100-ci` pour éviter les `apt-get install` répétés sur les shards CI.
- Découper `tests/test_supervisord.py` (1 753 l.), `tests/test_feat30.py` (1 392 l.) ou `tests/test_mqttd.py` (1 261 l.) si besoin (`test_tc100rtsp.py` et `test_regressions.py` découpés, `ResourceWarning` nettoyés en `3.6.0-rc1`).
- Buildroot 2027.02 LTS au printemps 2027 ([lts-maintenance.md](lts-maintenance.md)).
- Carte d'IPCAM1 : retirer les anciens essais `recette-351rc*` quand ils ne sont plus utiles.
