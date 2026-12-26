# Plan de la 3.5.1 : fiabilité et clarté

Demande du propriétaire du 24/12 (17 h 15) : préparer ces huit points pour la 3.5.1. **Départ donné le 24/12 à 17 h 30 ; rc5 (points 1, 2, 3) écrite le jour même.**
Déjà dans la 3.5.1 (`3.5.1-rc4`, en flash sur IPCAM1) : `NETGUARD-PEERS`, `MULTI-WIFI`, limites de couleur éteintes.

Règles de chaque point : un réglage pour revenir en arrière, des tests hôte, une entrée dans [test-queue.md](../test-queue.md), un essai
sur carte SD puis en flash, **toujours sans son** (`BOOT_SOUND=0`) et avec le moins de redémarrages possible.

## Ordre proposé

| Lot | Points | Pourquoi dans cet ordre |
|---|---|---|
| rc5 | 1, 2, 3 | le plus utile, et ils se touchent : place en flash, journal, redémarrages |
| rc6 | 7, 5 | montrer et vérifier ce que la rc5 enregistre |
| rc7 | 6, 8 | interface : beaucoup de lignes, aucun effet sur la vidéo |
| en continu | 4 | tri des essais, sans toucher au firmware |

Puis 24 h sur les deux caméras, notes de version, `main`, tag et signature par le propriétaire.
**Porte de sortie :** si un lot traîne, la 3.5.1 sort avec les lots finis et le reste passe en 3.6.0. Elle remplace une 3.5.0 qui a le
défaut des fausses coupures : elle ne doit pas attendre l'interface.

## 1. Libérer la place des réglages en flash

- **Mesuré le 24/12 :** 28 598 octets (IPCAM1) et 29 206 (IPCAM2) pour 36 000 au plus. Au-delà, l'enregistrement est refusé
  (`state=too_big`).
- **Ce qui pèse :** `log/daynight-last.log`, 6,5 et 8,3 Ko une fois compressé (200 lignes, `DAYNIGHT_KEEP_LINES`). Les copies `.bak` ne
  pèsent que 0,5 et 2 Ko, car elles ressemblent aux originaux. (L'estimation « un tiers » donnée au propriétaire le 24/12 était fausse.)
- **À faire :** 60 lignes au lieu de 200 ; ne plus enregistrer `*.bak*` ni `backup-parity-*` (ils restent en RAM jusqu'au redémarrage, et
  le dire avant : ce sont des fichiers du propriétaire) ; avertir dans la page dès 85 %.
- **Réussi si :** moins de 23 Ko sur les deux caméras, réglages identiques après redémarrage.

## 2. Garder une trace des pannes

- **Existe déjà :** `log/reboot-history.log` (cause de chaque redémarrage voulu), gardé en flash par `scripts/reboot-tracker.sh`.
- **Manque :** les coupures réseau, les bascules Wi-Fi, les relances de la vidéo ; et un redémarrage lancé par ssh est noté « unknown ».
- **À faire :** `log/events-last.log`, 40 lignes au plus : heure, uptime, type, détail court. Alimenté par `net-guard`, `wifi-failover`,
  `rtsp-h26x` et le chien de garde. Noms de réseaux compris, jamais de mot de passe.
- **Usure de la flash :** écrit en RAM, enregistré seulement avant un redémarrage voulu, ou une fois par heure s'il a changé.
- **Réussi si :** après une coupure de la borne et un redémarrage, le journal dit quand, combien de temps et pourquoi.

## 3. Redémarrer moins souvent quand le Wi-Fi est en panne partout

- **Constaté :** nuit du 21 au 22/12, jusqu'à 9 redémarrages d'affilée (15, 30, 60, puis 120 min), sans effet : la panne venait de la box.
- **À faire :** avant de redémarrer, chercher les bornes. Aucun réseau enregistré visible et la puce répond : ne pas redémarrer,
  réessayer. Réseau visible mais inaccessible, ou puce muette : un redémarrage, puis au plus un par jour.
- **À garder :** le redémarrage reste le recours contre une puce bloquée. `NET_GUARD_BLIND_REBOOT=1` = comme avant.
- **Gain :** avec une carte SD, l'enregistrement de secours (`REC_WHEN=offline`) n'est plus coupé.
- **Réussi si :** borne éteinte 45 min : aucun redémarrage, enregistrement continu, retour seul en moins de 2 min.

## 4. Trier les essais en attente

- **Fait le 24/12 :** la file est coupée en trois. Restent 32 entrées ouvertes et 82 « en service, jamais testées formellement »
  ([test-queue-in-service.md](../test-queue-in-service.md)).
- **À faire :** pour chacune des 82 : une preuve dans les journaux, un contrôle dans `tests/camera/recette.sh`, ou une clôture motivée.
  Commencer par ce qui protège la caméra : `AUDIT-1116-UPDATE`, `AUDIT-1116-INSTALL`, `INSTALL-LOCK`, `TAR-HARDEN`, `HARDEN`.
- **Réussi si :** moins de 20 entrées sans preuve à la sortie de la 3.5.1.

## 5. Un banc d'essai chaque nuit

- **À faire :** les contrôles sans risque de `recette.sh` (jamais `--disruptive` ni `--wifi` : la vidéo n'est pas coupée), sur IPCAM1, avec
  comparaison à la veille : mémoire, relances, images ratées, coupures. Un message seulement si quelque chose change.
- **À décider :** qui le lance. Proposition : le NAS du propriétaire (Docker, clé ssh dédiée). L'outil reste hors de l'image.
- **Réussi si :** 3 nuits de suite sans fausse alerte.

## 6. Un mode simple dans l'interface

- **Constat :** `www/settings.html` fait près de 3 000 lignes et `boot.conf` a 131 options.
- **À faire :** un bouton « Essentiel / Tout afficher » en haut des réglages, mémorisé par navigateur. Essentiel : image, mouvement,
  enregistrement, alertes, Wi-Fi, mot de passe, mise à jour. La recherche trouve toujours tout.
- **Pas de réglage retiré ni déplacé.** Au premier affichage après la mise à jour : « Tout afficher », pour ne pas surprendre.
- **Réussi si :** les six langues sont complètes et une caméra neuve se règle sans ouvrir « Tout afficher ».

## 7. Une page « Santé »

- **Existe déjà :** *Diagnostics*, l'historique mémoire et Wi-Fi (`/mnt/log`), des capteurs dans Home Assistant.
- **À faire :** un seul écran : réseau actuel et secours, signal, dernière coupure, derniers événements (point 2), mémoire, place des
  réglages (point 1), relances de la vidéo. Trois capteurs de plus dans Home Assistant : réseau Wi-Fi, dernière coupure, place des réglages.
- **Réussi si :** la page se charge sans ralentir la vidéo et sans fichier de plus de 10 Ko.

## 8. Mieux découper le code

- **Décision du 24/12 : reporté à la 3.6.0** (porte de sortie du plan). 1 700 lignes de script à déplacer, 60 contrôles de tests à adapter,
  aucun gain visible : trop de risque pour une version de corrections.
- **Prévu au départ :** seulement `REF-03` : sortir les scripts de `www/settings.html` vers `src/webui/index/`, un onglet à la fois, sans
  changer le comportement.
- **Plus tard :** `REF-01`, `02`, `04`, `05` ([a-faire-implementeur.md](../a-faire-implementeur.md)) : trop risqués dans une version de corrections.
- **Réussi si :** captures d'écran identiques avant et après, tests de l'interface verts.

## À décider par le propriétaire

1. Le départ, et si IPCAM2 passe d'abord en `3.5.1-rc4` (elle est encore en `3.5.0-rc13`).
2. Point 5 : le NAS peut-il lancer le banc de nuit ?
3. Le retrait de la série noyau 6.6 (`REF-06`) : elle ne sert plus qu'au retour en arrière.
