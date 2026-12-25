# Liste de l'implémenteur

**État au 2026-12-25.** Ce fichier dit où en est le projet et quoi faire ensuite, rien d'autre. Le détail des cycles passés est dans
[archive/](archive/README.md).

| | |
|---|---|
| `main` | `v3.5.0` (+ correctifs CI) |
| `DEV` | `3.6.0` en recette : pile `REF-01`..`REF-06` + `boot.conf` fusionnée (`ea2670ea`) ; CI verte, build `6.18` en cours |
| IPCAM1 | `3.5.1-rc8` en flash, carte SDXC 64 Go montée (`/tmp/sdtest`), sauvegarde `mtd0..mtd8` dans `backup-351-rc8/` |
| IPCAM2 | `3.5.1-rc8` en flash, `tc100_rtsp-musl` (`3.6.0`) validé en soak RAM (`dropped 0`), pas de carte SD |
| CI locale | LXC `111` (`tc100-ci`) sur Proxmox, runner privé `tc100-lxc-111` en ligne (`build-userspace.yml` `2m10s`) |

## À faire maintenant

1. **Recette complète `3.6.0` sur la carte SD d'IPCAM1** dès la fin de `Build Linux 6.18` sur `DEV` : tester `smoke-check.sh --full`, migration `boot.conf`, Web UI, CGI (`action.d/` + `state.d/`), MQTT (`mqtt.d/`), ONVIF, RTSP/audio/nuit.
2. **Marche longue (soak)** : vérifier la stabilité mémoire (`MemAvailable`), `dropped 0`, `pic_fail 0`, `dq_err 0`, `qbuf_err 0` et le basculement jour/nuit.
3. **Fusion `DEV` → `main` & release `v3.6.0`** (après accord explicite du propriétaire) : notes de version, tag `v3.6.0` signé (`sh scripts/sign-release.sh v3.6.0`).
4. **Nettoyage post-fusion** : supprimer les 7 branches `3.6.0-*` et `ci-optimize` ; traiter les 5 PR Dependabot (actions GitHub).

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
- Découper `tests/test_tc100rtsp.py` (~3 148 lignes) par domaine et nettoyer les `ResourceWarning` Python.
- Buildroot 2027.02 LTS au printemps 2027 ([lts-maintenance.md](lts-maintenance.md)).
- Carte d'IPCAM1 : retirer les anciens essais `recette-351rc*` quand ils ne sont plus utiles.
