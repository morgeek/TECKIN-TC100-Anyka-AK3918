# Plan F7 : partitions `stack_a` / `stack_b` (A/B) et `cfga` / `cfgb` 64 Ko

Préparé le 26/12/2026 (en prolongement de F6). **Statut : spécification + budget CI prêts (`--layout f7`) ; aucune
modification du Device Tree noyau ni de la flash tant que le propriétaire n'a pas validé l'essai carte SD sur IPCAM1.**

## Objectif

Réorganiser uniquement `mtd5..mtd8` (gérées par le Device Tree Linux, **jamais par U-Boot**) pour obtenir :

1. **Un vrai rollback A/B de l'espace utilisateur** (`stack_a` + `stack_b` symétriques) : `update66.sh` écrit dans le slot
   inactif, l'initramfs essaie le nouveau slot et revient automatiquement à l'ancien si le boot échoue.
2. **Presque le double d'espace pour les réglages** (`cfga` / `cfgb` : `36 Ko → 64 Ko` chacun), sans jamais toucher
   `boot` (`mtd0`), `kernel` (`mtd1`), `mac` (`mtd2`), `env` (`mtd3`) ni `initrd` (`mtd4`).
3. **Conservation de `vendor`** (ramenée à `28 Ko`, `isp.conf` faisant ~`12 Ko`) pour la compatibilité d'installation.

## Comparaison F6 (actuel) → F7 (cible)

| Offset | F6 (actuel) | Taille F6 | F7 (cible) | Taille F7 | Notes |
|---|---|---:|---|---:|---|
| `0x000000` | `mtd0` `boot` | 228 Ko | `mtd0` `boot` | 228 Ko | **Intouchable** (U-Boot) |
| `0x039000` | `mtd1` `kernel` | 2 048 Ko | `mtd1` `kernel` | 2 048 Ko | **Inchangé** (`flashload` max `0x1ce000`) |
| `0x239000` | `mtd2` `mac` | 4 Ko | `mtd2` `mac` | 4 Ko | **Intouchable** |
| `0x23a000` | `mtd3` `env` | 4 Ko | `mtd3` `env` | 4 Ko | **Intouchable** |
| `0x23b000` | `mtd4` `initrd` | 2 048 Ko | `mtd4` `initrd` | 2 048 Ko | **Inchangé** (`initrd=...,2012654`) |
| `0x43b000` | `mtd5` `stack` | 3 660 Ko | `mtd5` `stack_a` (`0x1cf000`) | **1 852 Ko** | Slot A (+`64 Ko` vs `stack.sqfs` 3.6.0-rc1) |
| `0x60a000` | *(suite `stack`)* | — | `mtd6` `stack_b` (`0x1cf000`) | **1 852 Ko** | Slot B symétrique (+`64 Ko`) |
| `0x7d9000` | `mtd6` `vendor` (`0x7ce000`) | 128 Ko | `mtd7` `vendor` (`0x007000`) | **28 Ko** | `isp.conf` (~12 Ko, marge ×2,3) |
| `0x7e0000` | `mtd7` `cfga` (`0x7ee000`) | 36 Ko | `mtd8` `cfga` (`0x010000`) | **64 Ko** | Aligné `64 Ko`, ×1,78 vs F6 |
| `0x7f0000` | `mtd8` `cfgb` (`0x7f7000`) | 36 Ko | `mtd9` `cfgb` (`0x010000`) | **64 Ko** | Aligné `64 Ko`, ×1,78 vs F6 |
| `0x800000` | **Fin** | **8 192 Ko** | **Fin exacte** | **8 192 Ko** | 0 octet perdu |

Vérification budget (hors flash) : `python3 scripts/flash_budget.py --layout f7 --stack stack.sqfs`.

## Étapes de migration sûres (F6 → F7)

1. **Groundwork logiciel (fait) :** spec + mode `--layout f7` dans `scripts/flash_budget.py` + tests hôte.
2. **Support A/B dans l'initramfs & `flashw`/`update66.sh` :**
   - Détection automatique : si `/proc/mtd` expose `stack_a`/`stack_b` → mode F7 ; sinon → mode F6 inchangé.
   - Choix du slot actif et compteur d'essais dans `cfga`/`cfgb` (jamais dans U-Boot).
   - `update66.sh` écrit toujours le slot inactif, marque « essai en cours », redémarre ; si le slot ne marque pas le boot
     comme sain, l'initramfs rebascule automatiquement sur l'ancien slot.
3. **Migration unique F6 → F7 (caméra avec SD card d'abord : `IPCAM1`) :**
   - Sauvegarde complète `mtd0..mtd8` sur carte SD (`SHA256SUMS`).
   - Copie en RAM des réglages `cfga`/`cfgb` (format `TC1CFG`) et de `vendor` (si squashfs valide).
   - Flash du noyau F7 (`mtd1`, validé d'abord en RAM depuis la carte SD avec `boot66b.sh`).
   - Écriture des réglages dans les nouveaux offsets (`0x7e0000`/`0x7f0000`), de `vendor` à `0x7d9000` et de
     `stack_a`/`stack_b` (`0x43b000`/`0x60a000`).
4. **Validation longue (soak) :** simulation de corruption du slot actif → vérifier le rollback automatique sans carte SD.

## Critères de sécurité (non négociables)

- Aucune modification de `mtd0` (`boot`), `mtd2` (`mac`) ou `mtd3` (`env`).
- Aucun noyau F7 flashé sans un essai SD RAM réussi et l'accord explicite du propriétaire pour chaque partition.
- La taille de `stack.sqfs` doit rester strictement `<= 1 896 448 B` (`0x1cf000`) avant d'activer F7.
