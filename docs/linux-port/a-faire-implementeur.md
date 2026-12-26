# Liste de l'implémenteur

**État au 2026-12-26.** Ce fichier dit où en est le projet et quoi faire ensuite, rien d'autre. Le détail des cycles passés est dans
[archive/](archive/README.md).

| | |
|---|---|
| `main` | `v3.5.0` (+ correctifs CI) |
| `DEV` | `3.6.0-rc1` : pile `REF-01`..`REF-06` + `boot.conf` fusionnée (`PR #26`, `PR #27`) ; `VERSION` passée à `3.6.0-rc1` |
| IPCAM1 | `3.6.0` (`stack` `mtd5`, build `DEV` `ea2670ea`) en flash sur Linux `6.18.67+` (`smoke-check.sh --full` 20/20 PASS, UI validée) ; SDXC 64 Go avec sauvegardes `backup-351-rc8/` |
| IPCAM2 | `3.6.0-rc1` (`stack` `mtd5`, build `DEV` `816dd2b4`) en flash sur Linux `6.18.67+` (`smoke-check.sh --full` 20/20 PASS, backup `mtd0..mtd8` sur Mac), pas de carte SD |
| CI locale | LXC `111` (`tc100-ci`) sur Proxmox, runner privé `tc100-lxc-111` en ligne (`build-userspace.yml` `2m10s`) |

## À faire maintenant

1. **Marche longue (soak) sur IPCAM1 (`3.6.0-rc1`)** : vérifier la stabilité mémoire (`MemAvailable`), `dropped 0`, `pic_fail 0`, `dq_err 0`, `qbuf_err 0` et le basculement jour/nuit.
2. **Flash `IPCAMERA2` (optionnel avant fusion)** : dump complet `mtd0..mtd8` vers le Mac d'abord (pas de SD), accord explicite, puis écriture `mtd5` (`stack`) avec `sync && /sbin/reboot` dans la même commande.
3. **Fusion `DEV` → `main` & release `v3.6.0`** (après accord explicite du propriétaire) : passage `VERSION` à `3.6.0`, notes de version, tag `v3.6.0` signé (`sh scripts/sign-release.sh v3.6.0`).
4. **PR ouvertes** : trier la PR externe #24 (contrastes CSS clair/sombre) et les 5 PR Dependabot (#19..#23, actions GitHub).

Ce qui attend une caméra ou le propriétaire : [test-queue.md](test-queue.md).

## Règles du propriétaire

- **Essais silencieux :** `BOOT_SOUND=0`, pas de sirène, le moins de redémarrages possible (son chien).
- Chaque rc : carte SD, résultats notés, corrections, flash, résultats notés, jusqu'à une version stable.
- IPCAM2 : flash direct, après IPCAM1, avec son accord et une copie complète de sa flash sur son Mac (pas de carte pour la sauvegarde).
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
