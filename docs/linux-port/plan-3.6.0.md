# Plan de la 3.6.0 : alléger, sans rien changer à l'usage

Préparé le 24/12/2026. **Accord du propriétaire le 24/12/2026 (21 h 27) : listes A et B, retrait du noyau 6.6.
État au 26/12/2026 : les 7 étapes sont implémentées et fusionnées dans `DEV` (PR #26 et #27) ; `stack` (`mtd5`) flashé et validé sur IPCAM1 (`smoke-check.sh --full` 20/20 PASS, Web UI validée), en attente de soak / IPCAM2 / feu vert pour fusion dans `main`.**

But : moins de code à entretenir et moins de combinaisons à tester. Le gain de mémoire ou de vitesse sera faible.
Règle : un morceau par branche courte et par rc ; tests hôte, carte SD, flash, essais silencieux ; aucun changement visible.

## Ordre

| Étape | Quoi | Pourquoi à ce moment |
|---|---|---|
| 1 | Retirer la série noyau 6.6 (`REF-06`) | aucune ligne du firmware livré ne change : l'image doit être identique avant et après |
| 2 | Retirer les options de la liste A, puis B | plus simple avant de déplacer le code qui les lit |
| 3 | `www/settings.html` (2 985 lignes) et `95-settings-page.js` (1 503) : un fichier par onglet (`REF-03`) | aucun risque pour la vidéo |
| 4 | `action.cgi` (1 307) et `state.cgi` (1 778) (`REF-05`) | l'extraction vers `scripts/action.d/` est déjà commencée |
| 5 | `scripts/mqtt-bridge.sh` (3 357) (`REF-02`) | mesurer la mémoire avant et après : chaque fichier chargé en plus coûte |
| 6 | `src/onvifd/onvifd.c` (2 362) (`REF-04`) | tests existants avec de vrais clients |
| 7 | `src/tc100rtsp/tc100_rtsp.c` (5 605) (`REF-01`) | le plus délicat, en dernier et en plusieurs fois |

**Porte de sortie :** la 3.6.0 sort après n'importe quelle étape ; la suite passe à la version d'après.

### Étape 1 en détail

- Sortent : `patches/kernel-6.6/`, `build-kernel-linux66.yml` (**à renommer, pas à effacer : c'est lui qui fabrique aussi le 6.18**),
  les tests propres au 6.6. Un tag `archive/kernel-6.6` garde l'état d'avant.
- Restent : les noms `linux66`, `update66.sh`, `/tmp/linux66`. Ils sont dans les caméras installées et dans la mise à jour :
  les renommer casserait la mise à jour depuis une version plus ancienne.
- **Réussi si** `c66.img`, `c66rd.gz` et `stack.sqfs` ont le même contenu avant et après, au numéro de version près.

## Les 136 options de `boot.conf`

Une option retirée garde le comportement par défaut d'aujourd'hui. Une caméra qui avait une autre valeur le voit dans
`config/migrations.log`, et la ligne est mise en commentaire, jamais effacée (comme `migrate-rc32-unused-keys.sh`).

### A. Interrupteurs de retour en arrière devenus inutiles (8)

| Option | Ce qui part avec |
|---|---|
| `HOUSEKEEPER` | les anciennes boucles séparées, une par tâche |
| `SUPERVISOR_IMPL` | le choix de l'ancien script jour/nuit et bouton ; le secours automatique si le programme manque reste |
| `HTTPFRONT_NATIVE` | le choix des anciennes réponses lentes ; elles restent le secours automatique |
| `HTTPS_TLS13` | rien d'autre : TLS 1.3 et 1.2 restent acceptés |
| `PCM_ALSA_UTILS` | les outils ALSA de comparaison, s'ils sont encore dans l'image |
| `WIFI_RESCUE_HOSTAPD` | `hostapd` comme choix. **À vérifier avant :** il sert encore de secours quand `wpa_supplicant` n'ouvre pas le point d'accès |
| `SD_FLASH_VENDOR`, `SD_FLASH_WIFI` | rien d'autre : l'essai sur carte garde ce comportement |

### B. Réglages techniques que personne ne change (19) : valeur fixée dans le code

- **Surveillance des services :** `CHECK_TIMEOUT_SECONDS`, `WATCHDOG_LOG_MAX_BYTES`, `WATCHDOG_LOG_BACKUPS`,
  `WATCHDOG_NO_REBOOT_BASE_DELAY_SECONDS`, `WATCHDOG_NO_REBOOT_BACKOFF_STEP_SECONDS`, `WATCHDOG_NO_REBOOT_MAX_DELAY_SECONDS`.
- **ONVIF et RTSP :** `ONVIF_HEALTHCHECK_TIMEOUT_SECONDS`, `ONVIF_HEALTHCHECK_RETRIES`, `ONVIF_STARTUP_GRACE_SECONDS`,
  `ONVIF_RTSP_DEPENDENCY_MODE`, `ONVIF_WATCHDOG_MODE`, `RTSP_HEALTHCHECK_TIMEOUT_SECONDS`.
- **Divers :** `CHIP_TEMP_SOURCE_PATH`, `CHIP_TEMP_RAW_DIVISOR`, `HEALTH_SNAPSHOT_INTERVAL_SECONDS`, `LOG_CAP_KB`,
  `MEMWATCH_DROP_HOUR`, `MEM_GUARD_DROP_CACHES`, `VM_TUNE`.

### C. À revoir dans une version suivante (6) : trop récentes

`NET_GUARD_PEERS`, `NET_GUARD_BLIND_REBOOT`, `NET_GUARD_SOFT`, `NET_GUARD_REPROBE_MIN`, `EVENT_LOG`, `CFG_KEEP_BACKUPS`. Elles
permettent de revenir en arrière sur les nouveautés de la 3.5 : à garder tant qu'elles n'ont pas fait leurs preuves.

### D. Gardées (103)

Tout ce qui est un vrai choix : réseau, Wi-Fi de secours, enregistrement, vidéo, son, LED, sécurité, MQTT, gestion mémoire.

### Restes de la 2.x dans les caméras

Les deux `boot.conf` ont encore une quarantaine de lignes que plus rien ne lit (`LOW_CPU_MAIN_*`, `LOW_CPU_SUB_*`, `MOTION_ARM_*`,
`MOTION_SCHEDULE_*`, `AUTOSTART_*`, `RTSP_DAYNIGHT_*`, `OVERCLOCK_*`, `NTP_ONE_SHOT`...). Même traitement : mises en commentaire une fois.

## Décisions du propriétaire (24/12/2026)

1. Listes A et B acceptées : 27 options à retirer.
2. Retrait de la série noyau 6.6 accepté ; elle reste dans l'historique git et sous un tag.
