# Liste de l'implémenteur

**État au 2026-12-24.** Ce fichier dit où en est le projet et quoi faire ensuite, rien d'autre. Le détail des cycles passés est dans
[archive/](archive/README.md).

| | |
|---|---|
| `main` | `v3.5.0`, publiée **sans** son paquet signé : aucune caméra ne se la voit proposer. Ne pas la signer : la 3.5.1 la remplace |
| `DEV` | `3.5.1-rc6` |
| IPCAM1 | `3.5.1-rc5` en flash, deux réseaux Wi-Fi, son de démarrage coupé |
| IPCAM2 | `3.5.0-rc13` en flash, un seul réseau, pas de carte SD |

## À faire maintenant

1. [Plan de la 3.5.1](plan-3.5.1.md) en cours (départ donné le 24/12) : rc5 faite (points 1 à 3), rc6 à essayer (points 5 et 7), puis rc7 (6 et 8).
2. Propriétaire : couper la borne principale d'IPCAM1 pendant 5 min (`MULTI-WIFI`) ; IPCAM2 passe à la rc6 une fois celle-ci validée sur IPCAM1.
3. Marche longue d'IPCAM1, relevé sans redémarrage (`NETGUARD-PEERS`, `MEM-STEPS`).
4. Dependabot : 5 mises à jour d'actions GitHub ouvertes, à relancer depuis que la CI est réparée.

Ce qui attend une caméra ou le propriétaire : [test-queue.md](test-queue.md).

## Règles du propriétaire

- **Essais silencieux :** `BOOT_SOUND=0`, pas de sirène, le moins de redémarrages possible (son chien).
- Chaque rc : carte SD, résultats notés, corrections, flash, résultats notés, jusqu'à une version stable.
- IPCAM2 : flash direct, après IPCAM1, avec son accord et une copie complète de sa flash sur son Mac (pas de carte pour la sauvegarde).
- Pas de pré-version publique. Il pousse les tags et signe (`sh scripts/sign-release.sh vX.Y.Z`).
- Aucune adresse, aucun nom de réseau, aucun mot de passe réel dans le dépôt.

## Dette technique (après la 3.5.1, une branche courte par chantier)

Sans changement de comportement, avec tests hôte, QEMU et caméra, sans grossir la flash ni la RAM.

- [ ] **REF-01.** `src/tc100rtsp/tc100_rtsp.c` (environ 5 500 lignes) : protocole RTSP, mouvement, audio, OSD dans des fichiers séparés.
- [ ] **REF-02.** `scripts/mqtt-bridge.sh` (environ 3 300 lignes) : découverte, commandes, télémétrie.
- [ ] **REF-03.** `www/settings.html` et `src/webui/index/95-settings-page.js` : un fichier par onglet (commence dans la 3.5.1, point 8).
- [ ] **REF-04.** `src/onvifd/onvifd.c` (environ 2 300 lignes) : SOAP, découverte, médias, événements.
- [ ] **REF-05.** `www/cgi-bin/state.cgi` et `action.cgi` : suite de l'extraction vers `scripts/action.d/`.
- [ ] **REF-06.** Branche unique `main` ; retrait de la série noyau 6.6 et de son second workflow ; `STACK_MAX` à 3,57 Mio.

## Plus tard

- AU-41 (décision du 09/12).
- Buildroot 2027.02 LTS au printemps 2027 ([lts-maintenance.md](lts-maintenance.md)).
- Carte d'IPCAM1 : retirer les essais de rc quand ils seront finis.
