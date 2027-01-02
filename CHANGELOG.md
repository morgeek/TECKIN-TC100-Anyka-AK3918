# Changelog

All notable changes to this project are documented here.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

---

## [Unreleased]

---

## [3.6.3] - 2027-01-02

Validated live in native **F7 A/B** flash on both test cameras (`IPCAM1` slot `a 0 1` and `IPCAM2` slot `b 0 1`, Linux `6.18.71+`, both passing `smoke-check.sh --full` `RESULT: OK`, `dmesg` clean, `oom_score_adj=-900` on `tc100_rtsp` and `tc100-httpsd`).

### Added
- **Full F7 A/B OTA signing & 1-click Web UI rollback:**
  - `.github/workflows/build-firmware.yml` publishes `tc100-$V-f7-update-unsigned.tar`; `scripts/sign_update.py` (`scripts/sign-release.sh`) signs and verifies both F6 and F7 packages and updates `SHA256SUMS.txt` / `MD5SUMS.txt`.
  - `scripts/update-check.sh` and `www/cgi-bin/update.cgi` auto-select `-f7-update.tar` on F7 A/B layouts and display layout/slot state (`devinfo.cgi`, *Settings → Update*).
  - `POST:rollback` in `www/cgi-bin/update.cgi` + **Rollback to slot A/B** button (`www/settings.html`, i18n in `fr`/`de`/`es`/`pt`/`zh`): verifies SquashFS magic (`hsqs`) on the inactive slot, switches via `ab-slot set-pending <other> 2`, and reboots with automatic fallback safety. F6 keeps returning `unsupported`.
- **RTP jitter telemetry & Wi-Fi QoS:** `RTSP_HW_TS=1`, `RTSP_DSCP=0x88` (`AC_VI`), `SO_SNDBUF=256 KiB`, integer RFC 3550 `rtp_jit_us`/`rtp_jit_max_us` in `tc100_rtsp.stat`, optional `RTSP_PACE_US`, and `WHEP_DSCP=0x88` + `TCP_NODELAY` in `tc100-whep` and `httpfront`.
- **Build & CI tooling:** `v3/build-stack.sh --layout f6|f7` (`FLASH_LAYOUT`), mandatory F7 `flash_budget.py` CI gate, and `tests/docker/Dockerfile.ci` + `.github/workflows/ci-image.yml` (GHCR weekly/manual).

### Changed
- **Upstream LTS bumps (`.github/ci-pins.sh`):** Linux `v6.18.67` → **`v6.18.71`**, Buildroot `2025.02.20` → **`2025.02.21`**, host Mbed TLS 3.6 `3.6.7` → **`3.6.8`** (camera image stays on Mbed TLS `4.1.2` LTS).
- **Deep flash, RAM & ARM926 optimization:**
  - `patches/kernel-6.18/defconfig`: disabled `WEXT`/`COREDUMP`/`KEYS`/X.509/6 unused XZ BCJ filters/`BLK_DEV_RAM`/`SCSI_MOD`/`SYSVIPC`/`RSEQ`/`AIO`/`ETHERNET`/`GPIO_CDEV`/`I2C_CHARDEV`/`FUTEX_PI`, `CONFIG_LOG_BUF_SHIFT=15`, `CONFIG_BASE_SMALL=y` (**−168 KiB static kernel RAM**, `oipc.img` **`1,683,884 B`** with **`409,600 B` free**).
  - `src/tc100rtsp/Makefile`: `-O2` + per-pixel `__aeabi_idiv` elimination across the 5 hot modules (`tc100_rtsp.c`, `rtsp_isp.c`, `rtsp_proto.c`, `rtsp_motion.c`, `adsp.c`).
  - `v3/buildroot/package/mbedtls4/mbedtls4.mk`: 29 unused Mbed TLS `4.1.2` / TF-PSA-Crypto macros removed (**−30%** `.so` size) + explicit `-DCMAKE_BUILD_TYPE=Release`.
  - `BR2_PACKAGE_DROPBEAR_DISABLE_REVERSEDNS=y`, 4 KiB ELF page alignment (`musl.mk`/`netacl`), removed dead `modprobe vfat` in `v3/S39tc100-linux66`. `stack.sqfs`: **`1,765,376 B`** (**`131,072 B` / 128 KiB free** in F7 A/B slot).
- **Docs:** streamlined `README.md` (256 → 158 lines) and updated `docs/linux-port/plan-3.6.3.md`.

### Fixed
- **`ak39_otg_hs` `USB_PID_IN(OverFlow)` (`patches/kernel-6.18/series/0003`):** rate-limits overflow `printk` (`printk_ratelimited`), drops the truncated RX packet (`-EOVERFLOW` without advancing `urb->actual_length`), and flushes the hardware FIFO (`USB_RXCSR1_FLUSHFIFO` / `USB_CSR02_FLUSHFIFO`) to prevent `mac80211/rx.c:5438` warnings.
- **10/10 CodeQL TOCTOU fixes** (`src/tc100rtsp/clip.c` `dirfd`/`fstatat`/`unlinkat`, `src/httpsd/tc100_httpsd.c` `open(O_NOFOLLOW)`/`fstat`/`read`).
- **`www/cgi-bin/update.cgi` `ab_confirmed` parsing:** matches only trailing `*" 0"` (`good=0`) instead of `tries_left=0` in `a 0 1`.
- **OOM protection & resilience:** `oom_score_adj=-900` on `tc100-httpsd`, `tc100-supervisord`, and `dropbear` (`controlscripts/https-server`, `v3/autorun-linux66.sh`); `wr_hub_reprobe()` USB recovery in `scripts/wifi-recover.sh`; `lts-watch.yml` `--out /tmp/lts-watch/sbom`; `*sv = NULL` in `src/fetch/tc100_fetch.c`.

---

## [3.6.2] - 2026-12-30

Verified live on both test cameras (`IPCAM1` slot `a` with WireGuard active, `IPCAM2` slot `b`, both `smoke-check.sh --full` `RESULT: OK`).

### Fixed
- **The camera's IP address with WireGuard on (`[lan-ip]`):** the web page, Home Assistant and the stream addresses offered for Frigate,
  go2rtc and ONVIF showed the tunnel address (`10.99.0.2`) instead of the one on the LAN: the first interface listed was taken.

### Changed
- **Privacy & CI hygiene:** cleaned remaining private references in public files (`1840ec25`), untracked `AGENTS.md`, enabled `libFuzzer` corpus caching, and added `docs/engineering-case-study.md` + README badges/Mermaid diagram.

---

## [3.6.1] - 2026-12-28

Validated across a **21–22 h overnight soak** on both test cameras (`IPCAM1` slot `b`, `IPCAM2` migrated without SD to slot `a`).

### Added
- **Full F7 A/B update lifecycle and SD-less RAM migration:**
  - `v3/install/update66.sh`: added strict F6 vs F7 DTB cross-layout guard (`f7_layout()` refuses F6 kernels; `f6_layout()` refuses F7 kernels and points to `migrate-f6-to-f7.sh`), generalized all remaining backup/size/prune loops from `stack` to `target_stack()`, and marks the newly written inactive slot pending (`ab-slot.sh set-pending <slot> 2`) before rebooting.
  - `v3/S39tc100-linux66` + `v3/build-rootfs66.sh`: installs `ab-slot.sh` as `/usr/sbin/ab-slot` in the initramfs; on F7 cameras, reads `ab-slot.state` read-only from `cfga`/`cfgb` via `initrd-rescue settings`, boots the selected/pending slot (`stack_a` or `stack_b`), and automatically falls back to the sibling slot on check/mount/prep failure.
  - `v3/linux66-sd/boot-guard`: decrements `tries_left` on pending F7 trial boots and calls `ab-slot.sh mark-good` once uptime reaches `BG_OK_S`.
  - `v3/install/migrate-f6-to-f7.sh`: added `--build-slices` and SD-less RAM-resident `--apply <f7-pkg-dir> [-b <backup-dir>]` with 4 KiB-aligned F6→F7 slice reconstruction and `flashw -m` read-back MD5 verification; covered by byte-for-byte host tests in `tests/test_f7_migrate.py`.
- **Dynamic settings slot sizing for F7 (64 KiB `cfga`/`cfgb`):**
  - `v3/linux66-sd/cfg-persist` computes `SLOT_MAX` dynamically from `/sys/class/mtd/cfga|cfgb/size` minus header margin (`36,000 B` on F6, `64,672 B` on F7).
  - `v3/initrd-rescue` checks each slot against its actual MTD partition size and supports `stack_a`/`stack_b` in `rescue images` and `rescue help`.

### Fixed
- **`scripts/sign_update.py` multi-account `gh` keyring:** runs `gh auth status --active` first (falling back to `gh auth status` only on older `gh` CLI versions without `--active`) so an expired inactive GitHub account does not block `scripts/sign-release.sh`; tested in `tests/test_sign_release.py`.
- **Eliminated `mqtt-bridge.sh` WEXT kernel warning in `dmesg`:** `scripts/wifi-signal.sh` now prefers fresh `/tmp/wifi-signal.avg` or nl80211 `iw dev wlan0 link` on live cameras before falling back to `/proc/net/wireless` (while keeping `WIFI_PROC_FILE` test-hook behavior unchanged).
- **`scripts/wifi-rescue.sh`:** guards the legacy `iwconfig` fallback behind `command -v iwconfig`.
- **`docs/hardware-variants.md`:** updated the stale `inventory.sh` `cmp.b` follow-up note (already fixed in `v3/install/inventory.sh`).

---

## [3.6.0] - 2026-12-26

### Added
- **F7 A/B flash partition support (backward-compatible with F6, zero U-Boot change):**
  - Exact 8 MiB layout keeping `mtd0..mtd4` unchanged: symmetric `stack_a` / `stack_b` (1,852 KiB each, +64 KiB headroom), `vendor` (28 KiB), and `cfga` / `cfgb` (64 KiB each, up from 36 KiB). See `docs/linux-port/plan-f7-partitions.md`.
  - `v3/linux66-sd/ab-slot.sh`: slot helper with automatic rollback state machine.
  - `v3/S39tc100-linux66`: auto-detects `stack_a`/`stack_b` and falls back to `stack_b` before SD/rescue if `stack_a` fails.
  - `v3/install/update66.sh`: `target_stack()` writes the inactive slot on F7 while keeping `stack` unchanged on F6.
  - `v3/install/migrate-f6-to-f7.sh --check`: read-only pre-flight validator working with or without an SD card (verified on both `IPCAM1` and `IPCAM2`).
  - `scripts/flash_budget.py --layout f6|f7` and tests (`tests/test_f7_ab.py`, `tests/test_f7_migrate.py`, `tests/test_flash_budget.py`).
  - Verified live in SPI flash on `IPCAM1` (`f7-trial`, `active=a`, `target=stack_b`, `smoke-check.sh --full` 20/20 PASS).

### Changed
- **Modular codebase (`REF-01`..`REF-05`):**
  - `src/tc100rtsp/`: split `tc100_rtsp.c` (5,605 -> 1,750 lines) into `rtsp_internal.h`, `rtsp_isp.c`, `rtsp_proto.c`, `rtsp_auth.c`, `rtsp_audio.c`, `rtsp_night.c`, and `rtsp_motion.c` (zero compiler warnings).
  - `src/onvifd/`: split `onvifd.c` (2,362 -> 213 lines) into `onvifd.h` and five `onvif_*.c` modules.
  - `scripts/mqtt-bridge.sh`: split (3,357 -> 913 lines) into lazy-loaded `scripts/mqtt.d/` modules (`manifest.sh`, `discovery.sh`, `telemetry.sh`, `health.sh`, `commands.sh`, `daemon.sh`).
  - `www/cgi-bin/state.cgi` and `action.cgi`: modularized into `scripts/state.d/` (7 modules) and `scripts/action.d/` (18 modules).
  - `www/settings.html` and `95-settings-page.js`: split per tab under `src/webui/settings/` (`src/webui/build-settings.sh`).
- **Linux 6.18 sole kernel (`REF-06`):** retired the Linux 6.6 patch series (archived at tag `archive/kernel-6.6`).
- **`boot.conf` cleanup:** retired 27 legacy/unused keys (`migrate-360-unused-keys.sh` comments them out once and logs to `/mnt/config/migrations.log`).
- **CI & test suite:** added workflow concurrency cancellation, faster PR fuzzing, standalone `build-userspace.yml`, `build/musl` cache in `build-firmware.yml` (< 2 min builds), GitHub Actions SHA bumps (PRs #19-#23), `v3/dev/smoke-check.sh --full`, and split `test_tc100rtsp.py` (5 modules) and `test_regressions.py` (3 modules).
- **Documentation:** refreshed `README.md`, `AGENTS.md`, `lts-maintenance.md`, `flash-budget.md`, `plan-3.6.0.md`, `plan-f7-partitions.md`, `a-faire-implementeur.md`, and `test-queue.md`.

### Fixed
- **Web UI contrast (PR #24 by linuxrrze):** improved light/dark theme contrast ratios across Multi-View, error headers, recordings timeline, active Settings/Logs items, motion heatmap labels, and update badge.
- **CI stability:** widened `test_supervisord.py` `SoundSwitch` stop wait (5 s -> 15 s) and updated F7 A/B assertions in `test_recovery_initrd.py`, `test_audit_20261104.py`, `test_flash_f6.py`, and `test_b1_w4.py`.
- **Docs links:** fixed relative links left behind when archiving `plan-3.5.1.md`.
- **Host tests:** closed bare `open()` handles and temp files that emitted Python `ResourceWarning`.

---

## [3.5.1-rc8] - 2026-12-24

### Fixed
- **HTTPS login lockout (`[lockout-bare]`):** ten requests **without** any login locked the device out for 5 min, like ten wrong
  passwords. Only a refused login or token counts now, as over HTTP.

---

## [3.5.1-rc7] - 2026-12-24

### Added
- **Settings, "Essential / Show all" (`[essential]`):** "Essential" keeps the picture, day/night, detection, recording, alerts,
  Wi-Fi, clock, password, update and export; the rest is only hidden. Nothing is moved or switched off, the search still
  finds everything, the choice is kept per browser and everything is shown at first.

---

## [3.5.1-rc6] - 2026-12-24

### Added
- **Health tab in Diagnostics (`[health]`), on one screen:** Wi-Fi network in use and its role, signal, packet loss, last
  outage, last restart and its cause, video server, memory, room for the settings, last 15 events
  (`scripts/health-facts.sh`, `www/cgi-bin/healthinfo.cgi`).
- Three Home Assistant sensors: Wi-Fi network, last network outage, settings memory used.
- `tests/camera/nightly.sh`: a silent nightly check from a NAS, compared with the night before (test tool, not in the image).

### Fixed
- The day / night log kept in the flash is cut to 60 lines at the start too.

---

## [3.5.1-rc5] - 2026-12-24

### Added
- **Events kept over a restart (`[events]`):** network outages with their length, changes of Wi-Fi network, repairs and
  restarted services in `/mnt/config/log/events-last.log` (40 lines; saved before a deliberate restart and at most once an
  hour). `EVENT_LOG=0` = off. Also in the support bundle.
- The web page says "Settings memory almost full" from 85 % of the flash slot, before a save is refused.

### Changed
- **One restart per Wi-Fi outage instead of a series (`[one-restart]`):** none while no saved network is on the air (the
  recording on the card goes on); one when the network is there without a way through, or the chip hears nothing, then one
  a day. The lighter repairs are tried again after 30 min, 1 h, then every 2 h. `NET_GUARD_BLIND_REBOOT=1` = as before.
- **Room in the settings slot (`[slot-room]`):** 60 lines of the day / night log kept instead of 200; copies of settings files
  (`*.bak*`, `backup-parity-*`) are no longer stored, so **they are gone after the next restart**: take a full backup first
  (Backup page) or set `CFG_KEEP_BACKUPS=1`.

---

## [3.5.1-rc4] - 2026-12-24

### Fixed
- Several Wi-Fi networks: on a fallback, any scan brought the camera back to the main network at once, so the wait and its
  doubling did nothing with a sick access point. The main network is now set aside until the way back is decided.

---

## [3.5.1-rc2] - 2026-12-24

### Added
- **Several Wi-Fi networks (`[multi-wifi]`):** Settings -> Network lists the saved networks (4 at most): add a fallback,
  change the order, delete; passwords are never shown. The camera moves to the next network when the main one disappears,
  or after 2 min when the access point is there with no network behind it, and comes back to the main one
  (`scripts/wifi-failover.sh`; `WIFI_FAILBACK=0` = stay on the fallback, `WIFI_FAILBACK_MIN=10`).

---

## [3.5.1-rc1] - 2026-12-23

Bug-fix release candidate on top of 3.5.0.

### Fixed
- **False network outages when the router ignores pings.** The network guard and the Wi-Fi rescue access point trusted the
  ping of the gateway alone; a router that drops part of the pings led to needless Wi-Fi reassociations, chip resets and,
  after 15 min of silence, a restart. The machines connected to the camera, then its DNS servers, are now pinged first
  (`scripts/link-peers.sh`). `NET_GUARD_PEERS=0` in boot.conf = the gateway alone; `NET_GUARD_PING` = one more address.
- Web UI: a changed settings form always gets its save button back.

### Added
- White balance bounds for green outdoor scenes, from the `antibill51` fork, **off by default**: `RTSP_AWB_RATIO=1` and
  `RTSP_AWB_MAX=340` in rtsp.env (AWB-06-08). On our two cameras they would cut the blue.

---

## [3.5.0] - 2026-12-12

First stable 3.5 release: the release candidates 3.5.0-rc3 to rc13 below (their sections list every change since 3.4.0)
plus the network guard change below. Summary for users: `v3/install/RELEASE-NOTES.md`. Validated on IPCAM1 (rc13 from
the SD card then the flash: recette 40/3/51, the 3 FAILs one stuck TERM right after a Wi-Fi outage, then 10/10 silent
restarts) and IPCAM2 (rc13 by direct flash without a card: recette 44/0/50, 5/5 silent restarts); the network guard
change tried on IPCAM1 (default route removed: reassociation at 121 s, chip probed at 303 s, network back at 362 s, no
restart).

### Changed
- **Network guard: the Wi-Fi chip is probed again at 5 min** without the gateway (was 8 min), right after the
  reassociation at 2 min failed; the probe applies the Wi-Fi settings itself. `NET_GUARD_REPROBE_MIN` in boot.conf
  (3-14, default 5; 8 = the previous steps). Seen on IPCAM1 after the rc13 flash: 10 min associated without a gateway.

---

## [3.5.0-rc13] - 2026-12-12 (pre-release)

Release candidate for testing; the stable release is still 3.4.0. rc11 plus the "rc12" and "rc13" work of 2026-12-12
(rc12 was never numbered: its changes come with this one).

### Added
- **TLS 1.3 on HTTPS** (`tc100-httpsd`, ChaCha20-Poly1305 then AES-128-GCM; TLS 1.2 still accepted, TLS 1.0/1.1
  refused). Switch: `HTTPS_TLS13=0` in boot.conf = TLS 1.2 only (passed by `controlscripts/https-server` as
  `HTTPSD_TLS13`).

### Changed
- Settings: a dedicated Security tab; Time-lapse under Recording; Fleet under Tools; visual fixes.
- `cpu-profile.sh` (a development tool) is no longer in `stack.sqfs`; the storage page shows the running kernel version.

### Fixed
- QR scanner (quirc): no index into the version table before the version is checked (found by the fuzzer, UBSan).

### Fixed (found in the rc11 tests on IPCAM1, 2026-12-10 and 12)
- **Configuration import and archive restore refused every time zone with a summer time** (`CET-1CEST,M3.5.0,M10.5.0/3`:
  the check had no `,` nor `<` `>`), so a camera set to French time could not import its own export nor restore its
  archive (since 2026-09). The import now uses the POSIX time-zone check of the wizard and of Settings (one check,
  kept equal by a test). Found on IPCAM1, 2026-12-12; the round trip export -> import then gave back every value.
- **Schedules: a row for a presence profile never set up** (Away or Night left as shipped) was saved, then refused at
  its time with nothing shown ("away fire refused", profile_not_configured). Saving such a row is now refused with a
  clear message (translated). Found on IPCAM1, 2026-12-12.
- **MQTT OSD note lost its case** ("Cuisine 21.5°C" shown as "cuisine 21.5°c"): every command value was lowercased; the
  note keeps the text as sent (still filtered). Found through the real broker on IPCAM1, 2026-12-12.
- Motion clip: when the clip could not be made, the log said "clip not sent: fail 0"; it now gives the reason
  (`no-h264-sub` when the secondary stream is off or H.265, the case of IPCAM1's settings).
- Settings -> Alerts: the help of the motion clip says it needs the secondary stream on and in H.264, and that the clip
  also goes to the upload address (S3 / MinIO, since rc9); translated.

---

## [3.5.0-rc11] - 2026-12-10 (pre-release)

Release candidate for testing; the stable release is still 3.4.0. rc10 (passed on IPCAM1, SD and flash) plus:

### Changed
- **Fleet: the password field may stay empty.** The owner's cameras share one password: an empty field now uses this
  camera's own web password, read on the camera and used like a typed one (only for the cameras found by the last
  search of the network, in the environment of the fetch tool, never shown or logged). A typed password still wins.
- Fleet: "Check for update" on a camera still on 3.4.0 (which has no such command) says "not in its firmware"
  instead of "refused".

---

## [3.5.0-rc10] - 2026-12-10 (pre-release)

Release candidate for testing; the stable release is still 3.4.0. rc9 (the additions of the night of 09-10/12, never
on a camera) plus the corrections of its review:

### Fixed (rc10 review of the rc9 additions, 2026-12-10)
- **"Share link" button removed from the Live page:** the signed temporary snapshot link was made, but nothing on the
  camera served it to a visitor without the password (the web front asked for the login), so the shared link never
  worked. `scripts/share-snap.sh` stays for a later version; the button, its command and its texts are gone.
- **Off-site configuration backup:** it is now really scheduled (a daily housekeeper job, registered at boot and when the
  settings are saved; before, only "Back up now" ran it); without `BACKUP_INCLUDE_SECRETS=1` it now leaves out every
  secret file of `secret-modes.sh` (the first list missed `rtspserver.conf`, the RTSP password, and `api-token.hash`);
  `backup.conf` (it holds the backup login) is kept 0600 like the other secret files.
- **ONVIF push:** a Subscribe whose consumer is on the camera itself (127.x) is refused (allowed only in the host tests),
  so the daemon never POSTs to the camera's own web or RTSP server.
- **Fleet, privacy on/off on another camera:** the answer of that camera was matched on the wrong text and the action was
  reported failed even when it had worked; it now reads the real answer of the Services page.
- **Character filters of two rc9 inputs:** the named motion zones (Settings -> Detection) and the OSD note sent by MQTT
  kept `; < > \` and a backquote, because `tr` read ",-_" and "+-°" as ranges; a backslash in a zone name broke the
  settings page's data. Only the intended characters pass now.
- Two help texts of Settings -> Alerts (saved login, saved token) were shown in English in every language.

### Fixed (rc10 pre-deployment review, 2026-12-10, before any camera ran it)
- **Away siren:** it sat after the alert gates of `notify.sh`, so it never sounded when no alert channel was on, when
  "motion" was not among the alert events or when the Away profile turned notifications off (the common siren-only
  setup), and nothing said why. It now runs first, on its own: motion while Away, one every 60 s, held by a snooze.
- **Custom siren:** the Away siren and Telegram `/siren` looked for a custom sound in a folder that does not exist; they
  now take the siren of Settings -> Sounds first, as the Siren button and Home Assistant do.
- **Telegram `/privacy30`:** its 30-minute timer ended the privacy even when a later `/privacy` (with no end) or
  `/privacy_off` then `/privacy30` had been sent; it now ends only the privacy it started.
- **Named motion zones in alerts:** the names of the zones hit were kept after the motion; a later alert outside every
  zone carried the names of the earlier one. The file now follows the zones hit and is written only when they change.
- **ONVIF push:** a Subscribe aimed at one of the camera's own addresses (LAN or WireGuard) is refused, as 127.x is.
- Upload login of Settings -> Alerts: a line break is refused.
- **Off-site configuration backup (found in the SD trial on IPCAM1):** it never worked on the camera: the camera's
  busybox `tar` has no `-z`, so every backup stopped at "could not build archive" (the host tests used GNU tar); the
  archive is now built with `tar | gzip`. Once it worked, the archive was found to carry secrets even with "include
  secrets" off: a copy of `rtspserver.conf` (`.bak-*`, the RTSP password), the SSH host private key and the Wi-Fi
  rescue passphrase; copies of secret files, host keys, `*.psk`, `*.key`, `*.pem` and `*.hash` are now left out.
  "Back up now" said "Backup uploaded." when the backup was off or had no address; it now says so. Its messages are
  translated.
- The camera test script (`tests/camera/recette.sh`) reads `/var/log/messages` too (syslog forwarding on: no `logread`).

---

## [3.5.0-rc9] - 2026-12-10 (pre-release — feature freeze for v3.5.0)

Feature-frozen release candidate for `v3.5.0`, combining `rc8` (Linux 6.18.67 with WireGuard, Mbed TLS 4.1.2, P36-01..07, `[crond-dup]`) with the final polish pack:

### Added (3.5.0-rc9, 2026-12-09/10)
- **WireGuard QR code (`[wireguard-qr]`):** Settings -> Network -> VPN now renders a scannable SVG QR code
  (self-contained ISO/IEC 18004 encoder in `src/webui/index/94-qrcode.js`, no external dependencies, verified
  round-trip with `quirc`) right above the one-time phone `.conf` when clicking *Add a phone*.
- **S3 / MinIO SigV4 for alert MP4 clips and daily timelapse (`[s3-clips-timelapse]`):** `scripts/notify.sh` now
  uploads motion MP4 clips to `NOTIFY_UPLOAD_URL` with `NOTIFY_UPLOAD_SIGV4` (and triggers clip capture even when
  upload is the only configured channel); `scripts/timelapse.sh` adds `TIMELAPSE_EXPORT_SIGV4` (validated in
  `config-transaction.sh` and `action.d/timelapse.sh`), skipping WebDAV `MKCOL` and signing PUTs with `--aws-sigv4`.
- **Fleet card RAM & drops (`[fleet-metrics]`):** `tc100-mdnsd -v` now publishes `mem=<kB>` (`MemAvailable`) and
  `drop=<N>` (`wlan0` `rx_dropped`) in its DNS-SD TXT record; `tc100-mdnsbrowse` and the Fleet table display RAM (MB)
  and Drops across all 6 languages (gracefully showing `-` for older 3.4.0 cameras).
- **3.5.0 UI polish (`[ui-3.5-polish]`):** Alerts and Timelapse cards now expose WebDAV/S3 upload URL, write-only
  login, and AWS SigV4 fields; WireGuard adds Copy config and Download `.conf` buttons next to the QR code; Fleet
  adds grouped Privacy mode On / Off actions.
- **Complete 3.5.0 config exchange (`[config-exchange-3.5]`):** `config_exchange.cgi` now exports and imports
  `timelapse.conf` (including `TIMELAPSE_EXPORT_SIGV4`), `schedules.conf` (`SCHEDULES_ENABLE`, `SCHEDULE_1..16`), and
  `WEBHOOK_ATTACH_IMAGE`.
- **ONVIF WS-BaseNotification Push (`[onvif-push]`):** `tc100-onvifd` now advertises
  `WSSubscriptionPolicySupport="true"` and supports `Subscribe` / `Notify` HTTP POST push delivery on motion changes
  (strict SSRF guard: `http://` private LAN or loopback IPv4 only, non-blocking 300 ms cap), alongside PullPoint.
- **POSIX & WireGuard NTP boot polish (`[polish-posix-wg-ntp]`):** `tests/camera/recette.sh` avoids nested `case`
  inside `$(...)` for full POSIX portability; `scripts/wireguard.sh` polls the clock every 2 s for the first 30 s
  (with a 10 s `ntpd -q` nudge if still unset) before falling back to 5 s polls.
- **Grafana dashboard (`[grafana]`):** ready-to-import `docs/grafana/tc100-dashboard.json` (12 panels for `metrics.cgi`)
  and Prometheus Bearer scrape guide in `docs/grafana/README.md`.
- **Live ePTZ digital zoom (`[live-eptz]`):** client-side 1x–4x zoom, drag/touch pan, wheel zoom, double-click reset,
  and 3 saved `localStorage` view presets (`P1`–`P3`) in `src/webui/index/35-eptz.js` (zero camera CPU).
- **Scheduled off-site config backup (`[config-backup]`):** `scripts/config-backup.sh` and `config/backup.conf.dist`
  (off by default; excludes secret files by default; uploads `.tar.gz` to WebDAV or S3/MinIO via `--aws-sigv4`).
- **AK3918 clone board-profile draft (`[inventory-draft]`):** `v3/install/inventory.sh` appends a copy-paste
  `## Board profile draft` summary for GitHub hardware-inventory issues.
- **Dynamic OSD note, Away auto-siren, alert snooze & Telegram quick commands (`[osd-siren-telegram]`):** MQTT
  `osd_note` command (`/tmp/osd_note`), `NOTIFY_SIREN_AWAY=0` deterrent siren on motion in Away mode,
  `/tmp/.notify_snooze_until` snooze support, and Telegram bot commands `/privacy`, `/privacy30`, `/privacy_off`,
  `/snooze10`, `/siren`, `/present`, `/away`, `/night`, `/help`.
- **Signed expiring snapshot links (`[share-snap]`):** `scripts/share-snap.sh` (`make`/`verify`/`revoke`, 1–60 min
  ephemeral RAM key + SHA-256 signature).
- **Named motion zones & directional tripwire (`[motion-zones-tripwire]`):** opt-in `MOTION_ZONE_1..3` (named
  rectangles in 0–100% grid coordinates → `/tmp/md_active_zones`) and `MOTION_TRIPWIRE` / `MOTION_TRIPWIRE_AXIS` /
  `MOTION_TRIPWIRE_POS` (directional crossing with 1.5 s debounce → `/tmp/md_tripwire`) in `tc100_rtsp`.

---

## [3.5.0-rc8] - 2026-12-09 (pre-release)

Release candidate for testing; the stable release is still 3.4.0. It adds to rc7 one fix found on the rc7 SD trial:

### Fixed (crond-dup, 2026-12-09)
- **Scheduled jobs could run twice, and crond could keep running during a flash write:** a crond started as
  `busybox crond` (the Settings save of the scheduled reboot) has the process name `busybox`, so `killall crond` and
  `pidof crond` did not see it: the next save started another crond (every job, the scheduled reboot included, then ran
  twice), and `update66.sh` / `install66.sh` / `restore-stock.sh` did not stop it before writing the flash. They now
  find crond by its command line, and the Settings save starts the `crond` applet by name. Test-queue `CROND-DUP`.

---

## [3.5.0-rc7] - 2026-12-09 (pre-release)

Release candidate for testing; the stable release is still 3.4.0. It adds to rc6 everything below: the WireGuard VPN
(Linux 6.18 with WireGuard built in), ONVIF events for strict NVRs, the Fleet card, alert pictures to S3 / MinIO, the
HTTPS certificate import, schedules, the motion false-positive filter and the security alerts. Every new feature is
off by default.

### Added (p36-05, 2026-12-09)
- **Fleet card (P36-05, off by default):** Settings -> System -> Fleet lists the TC100 cameras of the network from one
  DNS-SD browse (new `tc100-mdnsbrowse`, musl, 9 KB, the packet parser of `tc100-mdnsd`): name, address, version, load,
  uptime (new `up=` in the TXT records of `tc100-mdnsd -v`) and Wi-Fi level, each a link to its page; one action for
  the selected cameras: presence mode Present / Away / Night, or "Check for update". This camera runs it here; the others
  are asked over HTTP the way their own page does (statusline for the CSRF token, then `presence_apply` or
  `update.cgi?cmd=check`), with the web password typed for that request only (in the environment of `tc100-fetch`,
  never saved or logged) and only at the addresses of the last browse. `FLEET_ENABLE=0` in `boot.conf`. English plus
  the five dictionaries. Test-queue entry `P36-05`.
### Added (p36-07, 2026-12-09)
- **Alert pictures to an S3 / MinIO bucket (P36-07, off by default):** `tc100-fetch` takes curl's `--aws-sigv4
  "aws:amz:REGION:SERVICE"` and signs the request with AWS Signature Version 4 (its own SHA-256 / HMAC-SHA-256, no
  library; the body's SHA-256 sent and signed for `s3`) with the `ACCESS_KEY:SECRET_KEY` of `-u` / `TC100_FETCH_USER`
  instead of Basic. `notify.conf` `NOTIFY_UPLOAD_SIGV4="aws:amz:us-east-1:s3"` (empty by default = WebDAV PUT as
  before) sends every picture of an alert to the bucket of `NOTIFY_UPLOAD_URL` (path style, e.g. MinIO
  `http://nas:9000/tc100-clips`); validated by the configuration transaction and carried by the settings exchange.
  Needs a set clock. Tests: AWS's published get-vanilla vector, an independent Python signer, fuzz `fetch_args`.
  Test-queue entry `P36-07`.
### Changed (p36-04, 2026-12-09)
- **ONVIF motion events for strict NVRs (P36-04):** the PullPoint events of `tc100-onvifd` (since 2026-11-05:
  `tns1:VideoSource/MotionAlarm` and `tns1:RuleEngine/CellMotionDetector/Motion`) now answer with the WS-Addressing
  header ONVIF uses for the Events service: `wsa:Action` of each answer (WSDL output actions, the SOAP fault action for a
  fault) and `wsa:RelatesTo` = the request's `MessageID`, also for a PullMessages answered late. The Device and Media
  services answer as before. Test-queue entry `P36-04`.
### Added (wireguard, 2026-12-09)
- **WireGuard VPN (off by default, rc7):** the 6.18 kernel has WireGuard built in (`CONFIG_WIREGUARD=y`, +25.5 KB, the
  image stays 131 KB under the 0x1ce000 limit; the 6.6 series is unchanged and the service then says the kernel has no
  WireGuard). New `wgctl` (`src/wgctl`, musl, 21.6 KB): creates `wg0`, loads keys and peers over netlink, makes and
  derives keys (X25519 of Monocypher), `show` never prints a private key. One settings file, `config/wireguard.conf`
  (0600, `WG_ENABLE=0`; checked by the configuration transaction; its keys hidden in the support bundle). The camera
  dials its server with a keep-alive (no port to open on the router); "Add a phone" makes a peer that dials the camera
  and shows its `.conf` once (the phone's private key is not kept). Started at boot after the clock is set (a handshake
  stamped 1970 is refused), never in safe mode; the tunnel subnet is let in by the LAN-only filter while it is on.
  Settings -> Network -> VPN (WireGuard) card, English plus the five dictionaries; Services page lists `wireguard`.
  Test-queue entry `WIREGUARD-01`.
### Fixed (wireguard review, 2026-12-09)
- The Services page "Boot" toggle (`svc_set`) rewrote a settings file with the default mode: `mqtt.conf` and
  `telegram.conf` became 0644 (readable by every process) until the next boot fixed them. It now keeps the file's owner,
  group and mode.
### Added (P36-02, 2026-12-09)
- **Schedules (off by default, `P36-02`):** a weekly time table that switches the presence profiles on the camera itself,
  with busybox crond, without Home Assistant. One file, `config/schedules.conf` (`SCHEDULES_ENABLE=0`, empty table;
  `SCHEDULE_<1-16>="<days> <HH:MM> <profile>"`, days `mon..sun`, `1-7` or `all`, profile `present`/`away`/`night`),
  checked strictly by `config-transaction.sh`. `scripts/schedules.sh` regenerates only its own block of
  `config/cron/crontabs/root` (between `# BEGIN/END TC100 SCHEDULES`, idempotent, other lines untouched; no lines when
  off) and applies the profile in force right after a save and at boot once the clock is set (a reboot in the middle of
  a period lands in the right profile; no valid clock = skipped with a log line). New card Settings -> System ->
  Schedules (day boxes, time, profile; English plus the five dictionaries). Not in the health JSON.
### Added (p36-03, 2026-12-09)
- **Motion detection: false-positive filter (P36-03, off by default).** `motion.conf` `MOTION_FILTER=1` makes the motion
  grid of `tc100_rtsp` ignore a change of the whole picture (more than `MOTION_FILTER_GLOBAL_PCT`, 65 %, of the watched
  cells at once: headlights, a cloud, a lamp switched on), everything for `MOTION_FILTER_IR_HOLD_S` (5) seconds after a
  day/night switch, and a change that lasts less than `MOTION_FILTER_MIN_MS` (500) ms (a single-cell flicker). Settings ->
  Motion & Sound, in the six languages; validated by the configuration transaction; filtered events counted in
  `/tmp/md_filter_stats`. With the filter off the event stream is unchanged. The encoder-based detector (`RTSP_MD_ENC`)
  is not filtered. Test-queue entry `P36-03`.
### Added (p36-01, 2026-12-09)
- **HTTPS certificate import** (Settings -> Update & backup -> *HTTPS certificate*, test-queue `P36-01`, branch `DEV`): shows
  the certificate in use (subject, issuer, validity, SHA-256 fingerprint, imported or the camera's own) and imports a PEM
  certificate chain + private key (RSA 2048-4096, EC P-256 / P-384; at most 5 certificates, 32 KB) from a local CA or Let's
  Encrypt, or reverts to the camera's own certificate. The pair is validated before anything is written
  (`tc100-httpsd --install-cert`: key matches the leaf, not expired, server key usage), installed atomically
  (`https-cert-custom.pem` 0644, `https-key-custom.pem` 0600, kept by the settings slots) and never overwritten by the
  camera's own certificate generation; the key is never shown, logged or returned. `tc100-httpsd` offers ECDHE-RSA suites
  for RSA certificates. Nothing changes until a certificate is imported; a warning shows 30 days before its expiry.
  `httpscert.cgi` downloads the imported chain when there is one.
### Added (p36-06, 2026-12-09)
- Optional active security alerts, **off by default** (`NOTIFY_SECURITY=1` in `notify.conf`, Settings -> Alerts): one
  `security` notification (Telegram / Ntfy / webhook, plus one MQTT event) when an address is locked out after repeated wrong
  logins (`httpfront` :80 and `tc100-httpsd` :443 now name the address in their one lock line) and when the web password,
  the update signature policy or the API token changes. `scripts/security-alert.sh` reads the lock lines every minute (a
  housekeeper job that exists only while the switch is on); at most one alert per address per 5 min and 6 an hour; no picture;
  the message holds the address or the name of the change, never a password, token or user name. Test-queue entry `P36-06`.

### Security (tar-harden, 2026-12-09)
- Web update (`update.cgi`, upload and one-click download): the package is unpacked into a private (mode 700) work
  directory and every entry is checked before the signature check reads anything: only the expected names, each a regular
  file with link count 1 (a symlink, hardlink or special file refuses the package and empties the folder). No extra copy
  in RAM. Configuration restore (`config_exchange.cgi`): names come from `tar -tf` and are checked whole (a space or a
  control character is refused), duplicate members refused. The Ed25519 signature check and the backups are unchanged.

### Fixed (leftovers, 2026-12-09)
- `httpfront`: httpd now always gets `/dev/null` as stderr (it inherited the front's own descriptor 2: closed, or a
  socket when the front was started without stderr), so an httpd error message never reaches a client. The open PWA
  paths (manifest, icons) fall back to the normal login route when `/etc/httpd-open.conf` is missing, instead of an
  empty reply; the exact-match list (`openpaths.h`) is unchanged.
- `update.cgi`: the busy message of the package lock no longer says "A download of the firmware is under way." when an
  upload holds it: "A firmware upload, download or discard is under way." (five dictionaries updated).

### Internal (leftovers, 2026-12-09)
- `tests/ci-durations.json`: `test_tar_harden` added to the shard balance (it was missing).

### Internal (e2e-tests, 2026-12-09)
- Two end-to-end host tests: `tests/test_httpfront_e2e.py` (the real `httpfront` under qemu-arm in front of a real
  `busybox httpd`, configurations written by `web-auth`: the three PWA paths open over real TCP, GET and HEAD; everything
  else and every look-alike refused; a protected request pipelined after an open one never served; open configuration
  missing) and `tests/test_httpsd_keepalive_lockout.py` (the real `tc100-httpsd` over TLS: after 10 wrong logins from a
  non-loopback address a kept-alive connection is closed and nothing reaches the backend, pipelined requests included).
  The first runs in `host-tests-extra` and `local-ci.sh cross`, the second in `whep-interop`; both skip without their
  prerequisites. No production code changed.
### Fixed (rtsp-qbuf, 2026-12-09)
- `tc100_rtsp`: the result of `VIDIOC_QBUF` is no longer ignored. A failed QBUF (EINVAL after a driver reset, EIO, a race at
  stream stop) used to keep that capture buffer out of the driver for good, and with 3 slots the capture starved without
  a log. It is now counted (`qbuf_err` at the end of the STAT line, and in `/tmp/tc100_rtsp.counters` and the hourly memwatch row, so it survives the restart it causes), logged at most once per 10 s with the call site and
  errno, and when no buffer is left in the driver the server leaves with status 3 (like a capture stall) so that the
  watchdog starts it again. No extra system call on the normal path.

### Security (tar-harden, 2026-12-09)
- Web update (`update.cgi`, upload and one-click download): the package is unpacked into a private (mode 700) work
  directory and every entry is checked before the signature check reads anything: only the expected names, each a regular
  file with link count 1 (a symlink, hardlink or special file refuses the package and empties the folder). No extra copy
  in RAM. Configuration restore (`config_exchange.cgi`): names come from `tar -tf` and are checked whole (a space or a
  control character is refused), duplicate members refused. The Ed25519 signature check and the backups are unchanged.

### Internal (recette-35, 2026-12-09)
- `tests/camera/recette.sh` checks most of the 3.5.0 "to test" entries in one run (18 read-only checks, SKIP with a
  reason when the feature is off): PWA-01, PWA-AUTH, APITOKEN-01, I18N-6, SCRYPTED-01, MBEDTLS4-HTTPS / -FETCH / -RAM,
  SD-BUSYBOX, HTTPSD-AU19D, MQTT5-01. Optional `RECETTE_API_TOKEN` for the Bearer check; nothing is written.

### Internal (lts-watch, 2026-12-09)
- The monthly `lts-watch.yml` follows the 3.5.0 stack: its checks moved to `scripts/lts-watch.py` (tests with fake upstream
  data, `tests/test_lts_watch.py`) and compare each pin with the latest release of its own series: Linux 6.18.y and 6.6.y
  (`.github/kernel-series` says which is the images' kernel and which the way back), Buildroot 2025.02.x, Mbed TLS 4.1.x
  (image) and 3.6.x (host tests). Still read-only (same permissions, actions pinned by SHA).

### Internal (ci-shard, 2026-12-09)
- GitHub CI: the Python regressions run in 4 parallel shards (`tests/ci_shard.py`, durations in `tests/ci-durations.json`,
  `tests/test_ci_shards.py`) instead of one 18-22 min job; the root, qemu-arm and Node steps are their own job, and the
  check "Host regression tests" stays as the summary of both. Same tests, about 6-7 min per push.

### Fixed (ui-polish, 2026-12-09)
- **Web UI:** the Update & backup card no longer says "Firmware 3.0 (Linux 6.6)" (wrong for 3.5.0; version-neutral
  wording, the installed version is on the next line); the language selector and theme toggle stay inside the top bar
  on the SD-mode pages (wide menu at 1280 px); the Settings search box is no longer clipped at phone width; the
  screenshot mock answers `rtsp_server_info` (no more "port undefined"); the five affected screenshots are re-shot.

---

## [3.5.0-rc6] - 2026-12-09 (pre-release)

Release candidate for testing; the stable release is still 3.4.0. It adds to rc5:

### Fixed (NR3D-UV, 2026-12-09)
- **No picture after an update, until a reboot:** the 3D noise-reduction buffer could take the memory the video capture
  needs when its usual place was briefly busy; the capture then failed at every start. Seen once on a test camera, at
  the first boot after flashing rc5 (Linux 6.18); the same code was in 6.6 (and likely behind the rc3 "CMA-FRAG"
  failures from the SD card). Now the noise reduction waits a little for its own place and, failing that, stays off
  for that start: the picture always comes first. Kernel patch 0033 (both kernel series); `ak39_vi.nr3d_uv_fallback=1`
  restores the old behaviour.

---

## [3.5.0-rc5] - 2026-12-09 (pre-release)

Release candidate for testing; the stable release is still 3.4.0. It adds to rc4:

### Changed (kernel, roadmap R4)
- **Linux 6.18 LTS (6.18.67)** instead of 6.6.164: supported upstream until December 2028 (6.6: December 2027), with
  the newer Wi-Fi driver fixes for the camera's chip. Our 31 kernel patches are ported (same numbers), the camera keeps
  3 video buffers, and the kernel is built with dead-code elimination: 1.75 MB, smaller than the 6.6 one and under the
  limit of the hand-installed cameras. Way back: `.github/kernel-series` set to `6.6` rebuilds the 6.6 packages.

### Repository (2026-12-08)
- The `DEV` branch (3.5.0-rc4) is merged into `main` on the owner's order: `main` now carries the 3.5.0 release
  candidates; the stable download stays the 3.4.0 release. `DEV` goes on with the Linux 6.18 LTS kernel for 3.5.0-rc5.

### Fixed (HOSTNAME-SD, 2026-12-08)
- **SD mode:** the camera's name from the settings was replaced by `tc100` at boot (and sent to the router), and a few
  early boot steps (Wi-Fi country, memory tuning, `WIFI_AMPDU_TX`, privilege hardening) were skipped, because the
  start script read the settings before the card was mounted at `/mnt`. The card is now mounted first. Flash mode was
  not affected.

---

## [3.5.0-rc4] - 2026-12-08 (pre-release)

Release candidate for testing; the stable release is still 3.4.0. It adds to rc3 the fixes below; everything else
is as in rc3.

### Fixed (DEV audit DA-07 to DA-13, 2026-12-08)
- **QR decoder:** a new fuzz target for `quirc` found that a degenerate perspective turned a NaN into an integer
  (undefined in C, no memory error); fixed by a small documented local patch (`src/qrscan/quirc-patches/`).
- **Passwords out of the process list:** the WebDAV password of the timelapse export and of the off-site copy of
  alerts is handed to the download program in its environment instead of on its command line.
- **Webhook:** a message with a newline or another control character no longer produces invalid JSON.
- Cleanups: dead branches in the *Scripts* page, a guard on the timelapse clean-up path, a host test that skips
  with its reason when the machine cannot run ARM programs, and the README no longer says rcs are already published.

### Fixed (CMA-FRAG / IRQ-SAMPLE, 2026-12-08)
- **Video server restart, SD mode:** when the kernel could not place the 3.4 MB capture buffers (`cma_alloc` -12 / -16,
  seen 4 times in 20 restarts on a camera running from its card), `tc100_rtsp` left and video came back only at the
  next start, about 90 s later. It now compacts memory and tries again (at most 3 times, 6 s); `RTSP_REQBUFS_RETRY=0`
  restores the old behaviour.
- **STAT line:** a `jpeg` field at the end counts the JPEG pictures of each 5 s window (they share the encoder
  interrupt with the video); the field bench uses it. The log line buffer is 400 bytes (the STAT line could be cut).

### Changed (project audit, 2026-12-08)
- The repository no longer holds the real network addresses of the test cameras, of the NAS and of the MQTT broker,
  nor an MQTT user name: tests, fuzz seeds and the test logs use made-up or labelled addresses.
- Small tidy-ups: a guard on the timelapse delete path of the web page, a redundant pattern in the supervisor,
  no compiler warning left in the mDNS responder.

---

## [3.5.0-rc3] - 2026-12-08 (pre-release)

Release candidate for testing; the stable release is still 3.4.0 (see the [release notes](v3/install/RELEASE-NOTES.md)).

**Highlights**
- Short video clips in motion alerts, Wi-Fi setup by showing a QR code to the camera, and a one-click signed update
  from the web page.
- Timelapse to the SD card (optional daily WebDAV / Nextcloud export), MQTT 5 with automatic fallback to 3.1.1, and a
  web UI in six languages that can be installed as an app.
- Newer base: Mbed TLS 4.1 LTS, `curl` removed from the image, Linux 6.6.164.
- Many fixes: SD-card mode, Telegram without an SD card, HTTPS certificates, login lockout, Home Assistant switches.

### Added
- **MQTT 5** (`MQTT_PROTOCOL` = `auto` (default), `5` or `3.1.1` in `mqtt.conf`; `mqtt_protocol` of `set_mqtt_config`;
  `[mqtt5]`, `MQTT5-01`): `tc100-mqttd` tries MQTT 5 first and falls back to 3.1.1 at once when the broker only speaks
  3.1.1; the working version is kept until reboot. A refused login never switches version and shows its reason code in
  Settings -> Integrations (134 bad user name or password, 135 not authorized). Strict parsing of every property block
  (fuzzed); checked against Mosquitto 1 and 2 and NanoMQ (`tests/docker/mqtt5-brokers.sh`). The shell bridge
  (`MQTT_BRIDGE_IMPL=shell`) and the one-shot publish stay on 3.1.1.
- **Short video clips in motion alerts** (`NOTIFY_CLIP=1`, `NOTIFY_CLIP_MIN_S`, off by default; `[clips-3.5]`, `CLIP-01`):
  a 4 s MP4 of the sub stream, cut without re-encoding about 5 s after the alert picture, sent to Telegram and to the
  webhook (`WEBHOOK_ATTACH_IMAGE=1`); not to Ntfy. Kept in RAM only (2 MB cap, removed after sending).
- **Wi-Fi by QR code** (`QR_WIFI=1` in `boot.conf`, 0 = off; `[qrwifi-3.5]`, `QR-01`): hold the reset button 3-7 s (or at
  boot on a camera with no network) and show a phone's *Share Wi-Fi* code for 60 s. WPA/WPA2 with a password only; the
  password never reaches a log or notification; no link within 60 s restores the previous `wpa_supplicant.conf`.
  Beeps and the blue LED report progress (`tc100-qrscan`, `scripts/qr-wifi.sh`).
- **One-click signed update from the web UI** (Settings -> Update & backup; `[ota-3.5]`, `OTA-01`, `[sign-release]`,
  `SIGN-RELEASE`): *Check for update* shows the latest GitHub release and *Download and verify* fetches the signed
  package (only this project's release address; Ed25519 signature required; the install stays the confirmed button).
  On the maintainer side `sh scripts/sign-release.sh <tag>` signs and uploads a release; CI publishes
  `tc100-<version>-update-unsigned.tar` and the camera offers a release only once its signed `-update.tar` exists.
- **Timelapse** (service `timelapse`, off by default; `config/timelapse.conf`; `TIMELAPSE-01`): pictures to the SD card
  at a set interval, window and weekdays, old days pruned, never written to flash or RAM; the Recordings page plays a
  day at 5/10/25 fps. Optional daily export to WebDAV / Nextcloud or HTTP PUT (`TIMELAPSE_EXPORT_URL`,
  `TIMELAPSE_EXPORT_AUTH`, write-only; `[timelapse-3.5]`, step 7), resumable, never deletes a picture.
- **Web UI in six languages** (`I18N-6`): English, French, Spanish, German, Brazilian Portuguese, Simplified Chinese;
  a language selector replaces the EN/FR toggle, first visit follows the browser, only the chosen dictionary is loaded.
  New translations are machine-made: native review welcome.
- **Installable web app (PWA):** manifest and icons, no service worker (no stale UI after an update).
- **Home Assistant and NVR:** "Recording Failover" binary sensor plus "Last Change" (`[failover-3.5]`, `FAILOVER-01`)
  and a banner on the Recordings page; local AI vision blueprint `docs/ha/tc100-ai-vision.yaml` (`AIVISION-01`; the
  MQTT event picture is the best shot when `motion_best_shot=1`); ready-to-paste go2rtc and Scrypted / HomeKit
  snippets in Diagnostics (`SCRYPTED-01`).
- **Read-only API token** (off by default; Settings -> Update & backup -> Security; `[apitoken-3.5]`, `APITOKEN-01`):
  `Authorization: Bearer` may read `metrics.cgi`, `currentpic.cgi` and the read-only `state.cgi` commands; only its
  SHA-256 is stored, shown once, erased by the factory reset. See `docs/api.md`.
- **Linux 6.18 LTS patch series** built next to 6.6, `DEV` only, not shipped (`[kernel-6.18]`, `KERNEL-6.18-A`,
  `KERNEL-6.18-DCE`).

### Changed
- **Mbed TLS 4.1.2 LTS replaces 3.6, `curl` removed** (`[mbedtls4]`, `MBEDTLS4-*`): `tc100-httpsd`, `tc100-whep` and
  `tc100-fetch` use the PSA API. `/mnt/bin/curl` now runs `tc100-fetch` (exit code 2 and one log line for anything it
  does not implement); the `FETCH_CURL` setting is gone; the legacy curl `mqtt://` subscription falls back to polling.
  Details: `docs/linux-port/upgrade-3.5/mbedtls4.md`.
- **Linux kernel 6.6.163 -> 6.6.164** (`DEV` only, `KERNEL-6.6.164`; patches 0020 and 0023 re-hooked); 3.4.x stays on 6.6.163.
- **Time-zone group names** follow the six UI languages (`I18N-6`).

### Fixed
- **SD-card mode:** MQTT, Telegram, FTP, syslog forward, memory guard, NTP sync and periodic jobs failed because the
  card's old 2.x `/mnt/bin/busybox` cannot run; scripts now use `/bin/busybox` and a saved crontab is rewritten at boot
  (present since at least 3.2.2; flash mode was never affected; `SD-BUSYBOX`).
- **Update from the web with the install card in place:** no longer asks to install without a backup; the card is
  mounted for the flash backups only and unmounted on every exit (`UPDATE-INSTALLCARD`).
- **One-click update robustness** (`OTA-01`, `[ota-leftovers]`, `[followups-3.5]`): no dead-pid lock, a hung download is
  taken over after 30 min, refusal of an https-to-http redirect, `-devN` sorts before `-rcN`, upload / download /
  install locks cannot deadlock.
- **Update check and `-rc` versions:** same rule as `update.cgi` (a release is newer than its rcN, rc2 < rc10, 3.9 < 3.10;
  `FIX-1208`).
- **Installable web app with a password set:** the manifest and the two icons are served without login (exact paths
  only) and the manifest link uses credentials (`[pwa-auth]`, `PWA-01`).
- **Telegram without an SD card** (broken since 3.4.0 by the removal of curl): messages as JSON, files as a multipart
  body built by the script (`TELEGRAM-FETCH`).
- **Home Assistant MQTT switches showing "Unknown":** `stat_on` / `stat_off` added to all 11 switches and initial
  retained states seeded for babyphone, tamper, alarm and update.
- **Long ntfy notifications lost silently:** title and message are cut safely, an over-long credential is refused once
  with a log line.
- **HTTPS certificate refused by OpenSSL and Go clients, 1 time in 256:** serial numbers are always minimal DER; a stored
  bad one is regenerated at start (a new certificate to accept; present since 3.2.1-rc1; `HTTPSD-SERIAL`).
- **SD formatting** also refuses a card whose only stock copy is the per-partition backups (`SDFORMAT-AU19C`).
- **Wi-Fi:** saving from the web and the QR apply never interleave (`CONFIG_BUSY`, nothing written); the three QR beeps
  are no longer offered as alert sounds.
- **Lockout** (see Security).

### Security
- **Login lockout table full (AU-19 d, `HTTPSD-AU19D`):** with 64 locked addresses the others were refused for 5 min;
  they now share one bucket (10 failures per minute) and are refused for 60 s only when it is spent
  (`tc100-httpsd`, `httpfront`; loopback exempt).
- **Keep-alive re-check:** `tc100-httpsd` re-checks the lockout before each further request on a kept-alive TLS
  connection (one connection could send unlimited wrong logins).
- **`tc100-httpsd` certificate serial fix** (above) and **Mbed TLS 4.1.2** (supported until March 2029; 3.6 ends 2027).
- **Signed updates:** one-click download accepts only this project's release address and a package signed by a key of
  the camera, with the version of its tag.
- **PWA exact open paths:** only `/manifest.webmanifest` and the two icons skip the login (GET / HEAD, no query).
- **API token:** read-only, header only, never sent to the admin login; a wrong token counts toward the lockout.

### Removed
- **Kernel memory guards** (AU-42, `[kernel-guards]`, `DEV`, `GUARDS-OFF`): `ak39_vi.guard` (patch 0006) and the encoder
  pool guard zones `ak39_venc.guard` (patch 0008); the stray-DMA hunt is closed (it was the 640 MHz clock).
- **Kernel patch 0013** (`otg_hs.fifo32`, `[kernel-0013]`, `USB-0013-DROP`): no gain measured; the number stays a gap.
- **`RTSP_FE_FPS` and `RTSP_OSD_NIBBLE`** switches of `tc100_rtsp` (AU-41): default behaviour unchanged.

### Internal
- Fuzz harness for `tc100-fetch` (`tests/fuzz/fuzz_fetch.c`); VI-GPHYS probe (`vi_gphys_probe.c`, AU-19 e).
- `tests/camera/recette.sh` preflight tests the vfat mount line; tests skip cleanly on Windows (AU-48).
- Release workflow no longer fails when a tag is pushed again (no asset replaced).

## [3.4.0] - 2026-12-06

### Added / Changed
- **Kernel patches `0031`–`0032` (validated on IPCAM2 and IPCAM1):**
  - `0031` (`AU-01`): fixes the AK39 I2C SDA delay bitmask (`|=` -> `&=`), restoring the hardware bus clock from ~7.3 kHz
    to **117 kHz (16× faster)** (`0x20150000 = 0x000083F0`, `0644` switch `i2c_ak39.legacy_sda_mask=1`).
  - `0032` (`AU-20`): replaces the unconditional `msleep(500)` in `isp2_module_fini()` with a bounded `ISP_UNDER_WORKING`
    poll (`0644` switch `ak_isp.fini_fast=0`).
- **Flash savings (`F3`, `AU-23`, `F5` — `stack.sqfs` ≈ 1.46 MiB, ~60% free on F6):**
  - `action.cgi` / `state.cgi` RTSP DESCRIBE now use BusyBox `nc`; `ext/bin/curl`, `libcurl.so.4`, `libz.so.1`, and
    `libatomic.so.1` are dropped from `stack.sqfs` (kept on SD for `FETCH_CURL=1`).
  - Slimmed Buildroot Mbed TLS 3.6 configuration (`MBEDTLS_SLIM_CONFIG`, ~122 KB saved across `libmbedcrypto`/`libmbedtls`).
  - `v3/trim-ca-bundle.sh` (`F5`) trims the Mozilla CA bundle in `stack.sqfs` to major global root CAs (~72% smaller,
    `CA_BUNDLE_FULL=1` opt-out) and `src/webui/minify.mjs` now also minifies standalone `.css` files.
- **Security & defaults (`AU-49`, `AU-17`):**
  - `tc100-httpsd` generates proper leaf certificates (`CA:FALSE`, `digitalSignature`, `EKU serverAuth`, 820-day validity)
    and auto-upgrades legacy `> 3`-year self-signed certs on restart.
  - DNS rebinding `Host` header guard (`421 Misdirected Request`) added to both `tc100-httpsd` and `httpfront`,
    configurable via `HTTPSD_HOST_CHECK` and `HTTPSD_ALLOWED_HOSTS` in `boot.conf` and in *Settings → Security & update policy*.
  - `UPDATE_REQUIRE_SIG=1` is now the default in `boot.conf.dist`.
  - `RTSP_QP_SKIP=1` (night-only HEVC static-CTB skip, ~34 kbit/s quiet night validated overnight on both cameras) is now
    the default in `tc100_rtsp` and configurable in *Settings → Streams → Main stream → Advanced encoding*.
- **UI / UX & stability polish:**
  - `www/settings.html`: `role="tablist"`/`"tab"` + `aria-selected` + arrow-key navigation, URL hash tab persistence
    (`#tab-*`), `/` search shortcut, unsaved-changes guard, and MSE `SourceBuffer` trimming + live-edge catch-up.
  - `www/multiview.html`: *Stop all* button, *Export JSON* / *Import JSON* grid backup, and MSE `SourceBuffer` trimming.
  - `www/logs.html` & `www/diagnostics.html`: one-click *Copy* buttons; `www/view_records.html`: `Space` / `←` / `→` shortcuts.
  - `scripts/wifi-rescue.sh`, `scripts/action.d/network.sh`, `www/cgi-bin/network.cgi`: prefer `nl80211` `iw` over legacy `iwconfig`.
- **Codebase & repository slimming:**
  - Shared `src/common/priv_drop.h`, `/dev/uio0` fd leak fix in `fe_setup()`, dropped stale binaries and dead 2.x uClibc
    Makefile targets (`libakuio`, `netacl`), recompressed `docs/screenshots/*.png` (-70.6%), and pruned obsolete raw dumps/archives.

## [3.3.0] - 2026-12-05

Unified release merging the `3.2.3` stabilization/security fixes and the `DEV` (`3.3.0-dev1`) flash, kernel, and
userspace improvements onto `main`. Tested on both reference cameras (IPCAM2 upgraded in place with legacy `/vendor`
loop mount; IPCAM1 native F6 flash install) with `STACK_MAX` kept at `2,830,336` bytes (`0x2b3000`) so all existing
`3.2.x` cameras can upgrade seamlessly through the web UI.

### Added / Changed
- **Flash layout F6 and ~475 KB smaller `stack.sqfs` (items F2, F4, F6):**
  - `stack` partition expanded from `0x2b3000` (2.70 MiB) to `0x393000` (3.57 MiB) and `vendor` moved to `0x7ce000`
    (128 KiB), with transparent backward-compatible `/vendor` mounting (`v3/linux66-sd/vendor-mount`) and automatic
    verified migration on the first web update (`update66.sh` `vendor_move`).
  - **F2 (`hostapd`, ~245 KB saved):** `wpa_supplicant` AP mode (`CONFIG_AP`, `WIFI-RESCUE-F2` passed on hardware)
    replaces `hostapd` in `stack.sqfs`; `hostapd` remains in the SD card package for `WIFI_RESCUE_HOSTAPD=1`.
  - **F4 (`alsa-utils` + `libasound`, ~230 KB saved):** `tc100-pcm` (`FLASH-F4` passed on hardware) replaces
    `aplay`/`arecord`/`amixer` in `stack.sqfs` without `libasound`; `ext/bin/alsa`, `libasound.so.2`, and `share/alsa`
    remain in the SD card package for `PCM_ALSA_UTILS=1`.
  - **F3 (`tc100-fetch`):** default HTTP/HTTPS client (`FETCH-01` passed on hardware); `ext/bin/curl` stays in
    `stack.sqfs` for `3.3.0` while `action.cgi` / `state.cgi` still use `curl` for `rtsp://` DESCRIBE.
- **Kernel patches `0027`–`0030` (validated on hardware):**
  - `0027` (`ISP-PAUSE`): drops the 1–2 s stop delay and `request irq set isp pause fail` warnings (~3 s faster stream
    restart, 20/20 cycles clean).
  - `0028` (`I2C-RESET`): re-initialises the AK39 I2C controller after a transfer timeout.
  - `0029` (`AMPDU-DEFAULT`): disables Wi-Fi TX A-MPDU aggregation by default in the driver (`ampdu_tx=N`).
  - `0030` (`VI-GPHYS`): guards `AK39_VI_G_PHYS` against non-MMAP buffers (`-EINVAL` instead of NULL dereference).
- **Hardware compatibility & TS100 diagnostics:** `v3/install/gpio-check.sh` now reads MMIO via 2-arg read-only
  `devmem "$1" 32` instead of `dd if=/dev/mem` (which failed on ARM MMIO); verified live on both TC100 cameras.

### Fixed
- **F6 `vendor-mount` equal-timestamp consistency (AU-12):** when both `vendor` and legacy copies share the same
  `mkfs_time`, `v3/linux66-sd/vendor-mount` now compares MD5 over `bytes_used` (matching `update66.sh` `vendor_moved`)
  and prefers the intact legacy copy if bytes differ.
- **Web update pre-backup of all target partitions (AU-13):** `flashw -B <dir> <part>` performs a read-back MD5
  verified backup without erasing, and `update66.sh` now backs up `stack`, `kernel`, and `initrd` before erasing the
  first partition so a card error never leaves mixed versions in flash.
- **Single RTSP username source (AU-10):** `v3/autorun-linux66.sh` reads `RTSP_USER` from `/mnt/config/rtsp.env`
  before syncing `rtspserver.conf` `USERNAME`, and `scripts/action.d/video.sh` (`set_video_size`) preserves existing
  `USERNAME`/`USERPASSWORD` when fields are omitted while keeping `RTSP_USER` in sync.
- **Clang host-test build fix (`src/fetch/tc100_fetch.c`):** initialise `n = 0` in `resolve()` so `tests/test_fetch.py`
  builds cleanly under `-Werror -Wsometimes-uninitialized`.
- **Privacy mode no longer halves the frame rate (W1-PRIVFILL, verified on IPCAM2 2026-12-05):** the bench of 2026-11-30 measured 118 ->
  58 pictures per 5 s with privacy on (about 40 ms of CPU fill per 1080p picture). The black is now one full-frame
  mask per channel in the ISP; the CPU paints only the first pictures after the switch; the luma and white balance
  samples are frozen meanwhile. `RTSP_PRIVISP=0` (rtsp.env) keeps the CPU fill.
- **Web update, reset button (AU-19 a):** a failed update put the reset button back even when it was off in
  Services; it is now restarted only if it ran before, as the SD install and the stock restore do. Test-queue
  `BOOT-1204`.
- **RTSP, an interleaved frame larger than 4095 bytes (AU-26 f):** it ended the client with the misleading reason
  "peer closed"; it is now skipped and logged, the connection goes on. Test-queue `RTSP-1204`.
- **Two settings writes at the same moment lost one change (AU-18):** `rewrite_config` (MQTT, presence mode), `rwconf`,
  the wizard and the config editor now take one lock per file (`scripts/cfg-lock.sh`, `/tmp/cfglock.<file>`, bounded
  5 s wait, stale lock taken over, a busy file refuses the write instead of losing it; the web actions answer an
  error and MQTT reports `failed`). The config editor refuses to
  save a file that changed since the page loaded it ("reload it"). Test-queue `CFGLOCK-1204`.
- **`NIGHT_720P=1` never gave 720p at night (AU-05):** `rtsp-launch.sh` called `dnc()` before defining it, so the test
  was always false and the server restarted at each switch in 1080p. `tests/test_rtsp_launch_run.py` now runs the
  whole launcher in a sandbox. Test-queue `AU05-NIGHT720`.
- **Sound detection, alarm tone (AU-14):** during a long loud sound the alarm re-published `alarm/state ON` (a
  synchronous `mqtt-bridge.sh`) and re-sent its notification at every turn; now only on the off -> on change, the
  end time moving with the sound (C supervisor and shell fallback). The alarm notification has a cooldown of its own
  (`notify.sh` fifth argument `alarm`), so the sound notification just before it no longer hides it. Test-queue
  `AU14-ALARM`.
- **MQTT off (the default) cost ~3 s of boot and pings at every event (AU-21, AU-22):** the boot starts the MQTT
  bridge only when `MQTT_ENABLE=1` (its service switch), `mqtt-bridge start` no longer waits 3 s for the pid file
  of a `tc100-mqttd` that has already exited, and `mqtt-bridge.sh publish` (and the other modes that leave when MQTT
  is off) checks `MQTT_ENABLE` before the broker search (`ping homeassistant`, `hassio`, `home-assistant`, the
  gateway). Unchanged with MQTT on. Test-queue `AU21-MQTT-OFF`.
- **`/tmp/frame_ch0.jpg` (AU-26 b):** `tc100_rtsp` no longer writes this second copy of the live-view picture (up to
  4 times a second, read by nothing) and the boot no longer links it. Test-queue `AU26B-FRAMECH0`.
- **`tc100_rtsp` defaults (AU-09):** the nine validated switches (`RTSP_ALSA_DIRECT`, `RTSP_AUDIO_HPF`, `_AGC`,
  `_DUCK`, `RTSP_ABR`, `RTSP_MD_ENC`, `RTSP_REC_AAC`, `RTSP_NIGHTSTYLE`, `RTSP_LOWLIGHT_FPS`) are on in the server
  itself unless set to `0`, instead of only through `rtsp-launch.sh` (a start by hand ran without them); the
  launcher passes `0` where `daynight.conf` turns the night set or the low-light rate off. Same behaviour with the
  shipped launcher and settings; `rtsp.env` `=0` still turns each off (a value such as `off` or empty now means on).
  Test-queue `AU09-RTSP-DEFAULTS`.
- **Web update without an SD card (CGI-1203):** when the upload had stopped the video, recording and ONVIF services
  to make room in RAM, a refused package (upload incomplete, bad signature, not a package) left the camera without
  video until a manual restart. The camera now restarts by itself (nothing is written to the flash), the page says so
  and reloads; a staged package that is not installed within 15 minutes restarts it too (`UPDATE66_IDLE_S`). Never
  during an install or after one that failed half way.
- **Config editor:** a save is checked by the validator of the settings import (shell syntax of `notify.conf`,
  `onvif.conf`, `tamper.conf`, `presence.conf`, `sound_detection.conf`..., value ranges, required keys); a refused
  file is not written. The editor and the wizard keep the secret files (`mqtt.conf`, `rtspserver.conf`,
  `telegram.conf`, `notify.conf`) mode 600 instead of 644.
- **Password:** `set_http_password` is now `set_all_password` (it wrote only `/etc/httpd.conf`, undone at the next
  boot, and printed the password back in the page); the password is no longer URL-decoded a second time.
- **WebRTC endpoint:** `whep.cgi` refuses an offer whose `Content-Type` is not `application/sdp` (415), before the
  daemon is started: a page of another site can no longer post one.
- **Wizard:** the MQTT host and user take their first line only (a `%0A` wrote a line of its own into the sourced
  `mqtt.conf`).
- **JSON and logs:** `json_escape` and the config editor escape every control byte (`\u00XX`); the dmesg and video
  logs of the Logs page are HTML-escaped like the other logs.
- **SD install and restore to stock protected like the web update (AU-06):** `install66.sh` and `restore-stock.sh`
  hold the flash-write lock `/tmp/update66.running` (`v3/install/flash-lock.sh`, released on every exit), so the web
  restart and shutdown, the reset button, the scheduled reboot and a web update refuse while they write; both stop
  the same services as `update66.sh` first (housekeeper and `web-guard` included), and restart the reset button
  only if it ran. **SD format (AU-11):** `sd-format.sh` refuses a card holding the stock-firmware backup
  (`tc100-3/backup/flash-stock.bin`, `env-stock.bin`, a `flash-stock.bin`), also when the card is not mounted (a
  read-only check mount under `/tmp`, always removed); update backups alone and cards that do not mount (new,
  corrupt, foreign file system) are formatted. Test-queue `INSTALL-LOCK`; `tests/test_install_lock.py`.
- **HTTPS front `tc100-httpsd` (audit 2026-12-03 AU-02, -03, -04, -15):** a request whose headers are not complete
  10 s after their first byte is answered 408 (a partly sent request held its slot for ever: one LAN host could block
  HTTPS), and when every slot is taken a host under its share (half the slots) gets in by closing an idle
  keep-alive connection of a host over it, so one host cannot keep them all with idle connections; the login
  lockout never evicts a locked address and refuses new ones when its table is full of locked addresses (65 rotating
  addresses guessed without limit), on the monotonic clock; a chunked request body gets 411 instead of being lost;
  the CGIs see the client's address over HTTPS (`X-Forwarded-For` from httpsd, trusted only from 127.0.0.1) instead
  of `127.0.0.1` for everyone (shared rate limits, `audit.log`), and httpfront no longer applies its per-address limit
  to 127/8. Test-queue `HTTPSD-1203`.
- **HTTPS front `tc100-httpsd`, less RAM and slow bodies (AU-24, AU-19 b):** a connection slot is no longer zeroed
  whole at every accept (that made its ~59 KB resident), its buffers are smaller (51 KB in all) and a closed slot
  gives their pages back to the kernel; a request body announced by `Content-Length` must arrive within 10 s + 1 s
  per 32 KiB (394 s for a 12 MiB firmware package, ~63 s needed at 200 KB/s), else 408 and close (before, only the
  30 s inactivity limit bounded a body sent slowly). Test-queue `HTTPSD-1204`.
- **Web UI (AU-47):** Multi-View was written in French in its source, so English users saw French: it is English now
  and the French comes from `fr.js` like every other page; its eight fields, the three of the settings push (Backup)
  and the address of the latency test (Diagnostics) carry a label for screen readers. Multi-View no longer opens a
  live stream for every camera when the page opens: *Start all videos*, or the *Smooth video* button of a tile.
  `src/webui/i18n-strings.py --unused` lists the `fr.js` entries nothing uses (checked by the tests); 195 dead
  entries removed. Test-queue `WEB-1204`.

### Changed
- **Boot cleanups (AU-21, AU-27, AU-44, AU-49):** autorun takes `PRIVACY_SCREEN`, `IRCUT_REASSERT_MIN` and the
  boot.conf switches of `svc_on` from its one parse of boot.conf instead of reading the file again; the vendor mount
  and the `isp.conf` choice are done once, by `rtsp-launch.sh` (same order of files as before at boot), which no
  longer scans the flash for the stock `isp.conf` in flash mode; `/tmp/linux66` is written once;
  `scripts/wifi-stall-watch.sh` (a bench tool) is no longer in the flash image. Test-queue `BOOT-1204`.
- **`tc100_rtsp`, small gains (AU-25, AU-26 a/c/d/e):** the AWB hold after a gain change no longer reads the picture
  it throws away; the recording queue (1 MiB) goes back to the kernel 60 s after the recording stopped; audio over TCP
  is sent once per microphone read instead of one `send()` per 20 ms packet; the stored parameter sets are sent only
  before an IDR that does not carry them (the free encoder's IDRs carried them twice); fewer clock reads (encoder wait,
  client timeouts). Test-queue `RTSP-1204`.
- **White balance, a short day at night (AWB-SHORTDAY):** a day of less than 15 min after a night (a lamp switched
  on in the room: IPCAM2 on 2026-12-01, 4 min of day, the loop tuned to the lamp) no longer replaces the day gains
  kept for the morning; the log says `AWB-05: day of Ns after a night, its gains (...) are not kept`.
  `RTSP_AWB_SHORT_DAY=<seconds>` in `rtsp.env`, `0` = the 3.2.2 behaviour. Test-queue `AWB-SHORTDAY`.
- **Flash image:** `ext/lib/liblzma.so.5` (needed only by `mksquashfs`, which runs from the card) is no longer in
  `stack.sqfs`: 68 KB more room in the `stack` partition. Test-queue `FLASH-F1`.
- **Flash layout F6 (branch `DEV`, migration release):** `stack` grows from 2.7 MiB to 3.57 MiB (`0x43b000` +
  `0x393000`) and `vendor` shrinks to 128 KiB at `0x7ce000` (patch `0010`); the regions U-Boot reads (kernel, initrd)
  and the settings slots do not move. A camera updated by the web keeps its sensor tuning: until the next web update
  moves it, the old vendor image is read in place (`v3/linux66-sd/vendor-mount`, read-only loop); `update66.sh` moves it
  before its first write, refuses a package with the old table (install it from the SD card) and a stack image that
  would overwrite an image that cannot move. `install66.sh` and `restore-stock.sh` follow the running kernel's table.
  `stack.sqfs` keeps the old maximum in this release; the next one raises it. Test-queue `FLASH-F6`;
  `tests/test_flash_f6.py`.

- **Rescue access point on `wpa_supplicant` (item F2, branch `DEV`):** `scripts/wifi-rescue.sh` runs the access point
  with the initramfs `wpa_supplicant` (`mode=2`, Buildroot `WPA_SUPPLICANT_AP_SUPPORT`); `hostapd` takes over when the
  access point does not come up, and `WIFI_RESCUE_HOSTAPD=1` keeps `hostapd`. `hostapd` (245 KB) leaves the image in
  the release after the camera test (WIFI-RESCUE-F2).
- **Kernel patch 0027 (branch `DEV`):** a stream stop no longer waits 100 ms for an interrupt it has just disabled, and
  no longer logs `request irq set isp pause fail`; `ak39_vi.pause_wait=1` brings the old wait back (ISP-PAUSE).
- **Kernel patch 0028 (branch `DEV`):** the I2C controller is re-initialised after a transfer timeout, before the next
  message (audit 2026-11-16); `i2c_ak39.reset_on_timeout=0` turns it off (I2C-RESET).
- **Kernel patch 0029 (branch `DEV`):** Wi-Fi TX aggregation (`rtl8xxxu.ampdu_tx`) is off from the kernel's start, the
  validated value since 2026-11-14, so the first association and the initramfs rescue mode no longer open the TX
  BlockAck sessions that stalled the link; the boot no longer writes 0 and reassociates. `WIFI_AMPDU_TX=1` in
  `boot.conf` turns it on (audit 2026-12-03 AU-08; AMPDU-DEFAULT).
- **Kernel patch 0030 (branch `DEV`):** the `AK39_VI_G_PHYS` ioctl of the capture driver returns `-EINVAL` for a
  buffer that is not MMAP instead of a NULL dereference that left the video device locked until a reboot (root only;
  the free programs use MMAP buffers). Audit 2026-12-03 AU-07; VI-GPHYS.
- **CI (AU-28, AU-46; no change to the camera files):** the kernel job caches the kernel (`oipc.img`, `System.map`,
  `.config`, `vmlinux.gz`) on the hash of the kernel series, `defconfig_cma`, `ci-pins.sh`, the workflow and the
  runner's toolchain versions, and takes the kernel build stamp and the uImage header time from the last commit that
  touched `patches/kernel-6.6` or `ci-pins.sh` (so a user-space commit gives the same kernel bytes). The CVE report
  runs on `v3*` tags, weekly (Monday schedule, which never publishes) and on manual runs. The artifact
  `tc100-linux66-cma16-kernel` holds only `oipc.img`, `oipc.img.md5` and `tc100test/`. `ci.yml` skips docs-only
  pushes and pull requests (always runs on `v3*` tags), installs the awk variants and `ffmpeg` as `local-ci.sh tests`
  does, and runs `tests.test_harden` after qemu and musl are installed (a skip fails). `local-ci.sh kernel` builds
  the uImage and applies the kernel flash budget gate (at most 0x1ce000 bytes).

### Added
- **`tc100-pcm` (flash item F4, branch `DEV`):** one small musl program (`src/pcm`) does what the scripts use of `aplay`,
  `arecord` and `amixer` through the kernel's ALSA ioctls. `ext/bin/aplay` etc. are now copies of it (callers
  unchanged); the real alsa-utils stay in `ext/bin/alsa/` for this release: `PCM_ALSA_UTILS=1` in `boot.conf` runs them,
  as does any option `tc100-pcm` does not implement. `libasound` and `ext/share/alsa` (about 230 KB) go in the next release,
  after the camera test (`FLASH-F4`).
- **`tc100-fetch`, a small free HTTP/HTTPS client (flash item F3, branch `DEV`):** `src/fetch` (Mbed TLS, no heap
  allocation) implements the curl options the scripts use. `/mnt/bin/curl` is now a wrapper that runs it, or the real
  curl with `FETCH_CURL=1` in `boot.conf`; unsupported things (`rtsp://`, `mqtt://`, `-F`...) run curl and are logged
  once. Both tools ship in this release so they can be compared on the cameras; removing `curl`, `libcurl`, `libz` and
  `libatomic` (about 310 KB) is the next release. Test-queue `FETCH-01`; `tests/test_fetch.py`.

- **First install, sensor tuning (issue #18):** `stock-hook.sh` no longer takes an empty `config/isp_f23_mipi_2lane.conf`
  on the card as present, skips empty matches, prefers the board's known file (`ISP_MD5`), checks the copy and lists
  the candidates in `tc100-3/STATUS.txt`.
- **Compatibility check of the TC100 family (TC100, TS100 and cameras with the same board):**
  `v3/install/compat-check.sh` (read only) writes `tc100-3/compat-report.txt`, one line per function with `OK`,
  `CHECK` or `FAIL` and a verdict: board profile, SoC, sensor (id, reset), sensor tuning (md5 of the tested file,
  `ISP_MD5` in the board profile), picture (pictures per 5 s window), Wi-Fi, microphone, card, and whether the
  installer knows the U-Boot. The SD trial runs it a minute after the trial report and appends it there. The web
  page *Hardware -> Compatibility check* walks a person through the blue and red LEDs, the IR LEDs, the IR-cut filter,
  the speaker, the button and the microphone (yes / no / none / skip), then makes the report again
  (`cgi-bin/compat.cgi`, POSTs with the CSRF token). GitHub issue form *Hardware compatibility report*,
  `docs/compatibility.md` (how to test, tested cameras), `tests/test_compat_check.py`; test-queue `HW-COMPAT`.
- **`v3/install/gpio-check.sh` (issue #18, TS100):** run by hand, reports which GPIOs a camera of the TC100 family
  really uses: the GPIO and pin-share registers read from `/dev/mem` (read only), the pin of the reset button
  (pressed during 15 s), then each output of the TC100 map (LEDs, IR LEDs, IR-cut, speaker) off and on and put back,
  through the controls the firmware already uses. Report in `tc100-3/gpio-check.txt`. Test-queue `HW-TS100-GPIO`;
  `tests/test_gpio_check.py`.

## [3.2.3-rc2] - 2026-11-30

The TS100 of issue #18 streams from the SD trial after the GPIO 49 pulse and the stock sensor tuning file
(`DimaOv1972`, 30/11); rc2 makes both automatic on the TS100 and on the TC100. Kernel unchanged from rc1.

### Fixed
- **`isp-from-stock.sh` read a truncated stock `/usr`:** the stock squashfs (829 blocks from flash `0x438000`) ends
  in `vendor` (`0x6ee000`-`0x775000`), but rc1 read only `initrd` + `stack` (694 blocks): the image did not mount and no
  tuning file was copied. It now reads `initrd`, `stack` and `vendor` (when present). The test flash of
  `tests/test_isp_from_stock.py` has the real partition sizes and a full-size stock `/usr`.
- **CI ran none of those tests:** `squashfs-tools` was missing from the host test jobs (GitHub and
  `tests/docker/local-ci.sh`), so `IspFromStock` was skipped; it is installed now.
- `docs/hardware-variants.md`: the manual extraction command includes `mtdblock6`.

## [3.2.3-rc1] - 2026-11-30

TECKIN TS100 (issue #18) next to the TC100: sensor reset and sensor tuning from the stock flash. To be tested on both
TC100 test cameras and on the TS100 of #18 before 3.2.3 (test-queue `HW-TS100-SENSOR`).

### Fixed
- **Sensor reset pin (kernel patch `0026`):** the video input pulses its DT `reset-gpios` before probing the sensor
  (`<&gpio1 17 1>`: GPIO 49, active low; low 10 ms, high, 20 ms), as the stock firmware of the TC100 and of the TS100
  does. The 6.6 driver never drove it: harmless on the TC100 (the pin reads high), but on the TS100 the sensor stayed in
  reset and did not answer on I2C. `ak39_vi.sensor_reset=0` (runtime, `/sys/module/ak39_vi/parameters/sensor_reset`)
  turns the pulse off.
- **No sensor tuning file = no picture, now said as such:** `isp.conf` carries the sensor's register init list, not
  only the colours (`Div ERROR 000!` and zero `ak39-vi` interrupts without it). `rtsp-launch.sh` said "the colours will
  be off".

### Added
- **`v3/install/isp-from-stock.sh`:** copies the camera's own `isp_f23*mipi*.conf` out of the stock `/usr` squashfs
  still in the flash (block 509 of `initrd` + `stack` = flash `0x438000`, else a scan), read only, through a loop device
  (`CONFIG_BLK_DEV_LOOP=y` in `defconfig_cma`). `rtsp-launch.sh` runs it once per boot when no tuning file is found and
  keeps the copy in `config/` on the card; `install66.sh` uses it before writing the `vendor` partition.
  `tests/test_isp_from_stock.py`.

## [3.2.2] - 2026-11-29

HTTPS on by default, more cameras accepted for the SD trial (issues #17 / #18), opt-in night encoder map, fixes.
User-facing summary in `v3/install/RELEASE-NOTES.md`.

### Added
- **Opt-in T1 per-CTB static skip / relative `+QP` encoder map (`T1-QP-SKIP`):** wired in `src/h265enc/freeenc.h`,
  `src/tc100rtsp/tc100_rtsp.c`, and `v3/linux66-sd/rtsp-launch.sh` (`RTSP_QP_SKIP=0` off by default, `1` = night only,
  `2` = day+night; `RTSP_QP_SKIP_DELTA`, `RTSP_QP_SKIP_THR`), backed by the 2026-11-29 camera E0–E6 proof in
  `docs/linux-port/frontier/t1-qp-bench.md`.
- **Flexible SD trial mode & expanded hardware compatibility (Issues #17 / #18):** relaxed flash gate barriers, expanded
  the standard 8 MiB SPI NOR allowlist, and added rich SD trial diagnostic output (`tc100-3/tc100-trial-report.txt`) in
  `v3/install/` and boot/inventory helpers.
- **Anyka 8-byte U-Boot environment (`anyka8`, issues #17 / #18, `eed3095`):** `v3/install/envtool.c` reads and
  writes it (`ff ff ff ff` + CRC-32/BZIP2 little-endian over bytes 8..4095) and always writes back the format it found;
  `v3/install/stock-hook.sh` loads the card with `mmc dev 0; mmc rescan; fatload mmc 0:1` on those U-Boots and stops
  before writing when they have no `mmc` command. Neither U-Boot is in `known-stock.txt`: SD trial only
  (`tests/test_envtool.py`, `docs/hardware-variants.md`, test-queue `HW-ANYKA8`).
- **`v3/install/inventory.sh` (#18, `d4380fd`):** reports `cmp.b` when U-Boot only lists the base command `cmp`.

### Changed / Fixed
- **HTTPS enabled by default from 3.2.2** (`281ab9c`; owner decision confirmed 2026-11-29, after the 5-min soak on IPCAM1): `HTTPS=1` in
  `config/boot.conf.dist`, `SW_DEF=1` in `scripts/service-switch.sh`, and an absent `HTTPS` key (such as an upgraded
  3.0 `boot.conf`) starts `tc100-httpsd` in `controlscripts/https-server` and reports `https_enabled=1` in
  `security_status`; `HTTPS=0` (or toggling *Services → HTTPS*) turns it off. The camera serves HTTPS only through
  `tc100-httpsd` (`test_camera_https_only_through_httpsd`).
  An update keeps the camera's `boot.conf`: a camera whose file already has an `HTTPS=` line stays as it was, while a
  3.0-born `boot.conf` without the key gets HTTPS on.
- **`v3/install/stock-hook.sh` (`AUDIT-1116-FLASHBOOT`):** split U-Boot `sdboot` / `flashboot` via `sdargs`,
  `flashargs`, and `flashload` so every raw and expanded command stays under U-Boot's 256-character limit
  (`tests/test_hwinventory.py::HWInventoryTest::test_stock_hook_uboot_vars_under_256`).
- **`tc100-httpsd`:** fixed `502` responses on BusyBox CGI bare-LF headers (`f4db498b`).
- **`v3/autorun-linux66.sh`:** restored missing `bt step_12g` boot-trace marker (`010fad6d`).

### Tested (2026-11-29, IPCAM1 and IPCAM2
- Safe `recette.sh` (`26 PASS / 0 FAIL` on both cameras), `NATIVE-02`, `SECRET-MODES`, and `T1-QP-BENCH` E0–E6 on both
  cameras; `MQTT-ADMIN`, `PRES-01` HTTPS flow, and HTTPS Push-to-Talk (`upload_audio.cgi`) on IPCAM2.

## [3.2.1] - 2026-11-28 (main: `upgrade-3.2` and `upgrade-3.2.1` merged)

Final of the 3.2 work: 3.2.1-rc1 below, on top of the 3.2.0 summary and the 3.0.2 test builds. User-facing summary
in `v3/install/RELEASE-NOTES.md`.

### Changed
- **HTTPS stays off by default in the published 3.2.1** (`HTTPS=0` in its `config/boot.conf.dist`); switch it on
  in *Services → HTTPS* or with `HTTPS=1`. The default changes in 3.2.2 (see *Unreleased*).
- **Repository cleanup & README update (2026-11-28):** removed obsolete unreferenced Bulma fixture
  (`tests/fixtures/bulma-classes-used.txt`), refreshed `docs/known-issues.md`, updated `README.md` and guides.
- **ETSI EN 303 645 hardening & release signing (`[up321-sec]`):**
  - Added owner Ed25519 public key `v3/install/update-keys/b0b2065e.pub` (verified on both IPCAM1 and IPCAM2.
  - `wizard.cgi` (`SEC-8`): exposes `default_password`, blocks literal `pass`, and requires a new password while the
    default `pass` is still active.
  - `factory_reset` (`ETSI 5.11`, POST + CSRF in `action.cgi` / `system.sh` + *Settings → Update & backup* card): wipes
    settings, passwords, logs, presets and TLS certs with `confirm=RESET` and optional `keep_wifi=1`, while preserving
    `update-keys/` and `UPDATE_REQUIRE_SIG`.
- `https-server` on the Services fast path (`FAST_PIDFILE_SERVICES`, plain `PIDFILE=` line, pidfile-only status).
- `security_status` reads the privilege-drop switch through `privdrop_enabled` (one reader of the switch).
- `main` now carries 3.2 (`AGENTS.md`); the 3.0.x line is kept on the branch `3.0`.

### Fixed
- `tc100-httpsd` build: `<host>.local` copied by length in `httpsd_http.h` (`-Werror=format-truncation`).
- Tests: the audio test reads the `conf_audioin` arm itself (the joined span passed 128 KiB to `bash -c`);
  `security_status` added to the read-only command list.

### Tested (IPCAM1, `docs/linux-port/test-queue.md` UP32-FLASH / UP321-HTTPS)
- Browser updates 3.0.2-rc8 -> 3.2.0-rc4 -> 3.2.1-rc1 from the flash: every settings file carried over (md5), streams,
  Frigate, Home Assistant, ONVIF, MQTT, PRIVDROP users, HTTPS switched on and off, safe recette bench clean.

## [3.2.1-rc1] - 2026-11-28 (branch `upgrade-3.2.1`; low-CPU native HTTPS)

### Added
- **Native low-CPU HTTPS reverse proxy (`src/httpsd/tc100_httpsd.c`, `tc100-httpsd`, `[up321-https]`):**
  - Single-process non-blocking `poll()` TLS 1.2+ proxy (`:443 -> 127.0.0.1:80`, zero per-connection heap allocations, capped concurrent handshakes `HTTPSD_MAX_HS=2`, `nice(+5)` yield to `tc100_rtsp`).
  - Software-fast cryptography on ARM926EJ-S: `ChaCha20-Poly1305` preferred over `AES-128-GCM`, `X25519` preferred over `P-256`, RFC 5077 TLS session tickets (24 h) + 32-entry server cache (1 h).
  - HTTP/1.1 `Keep-Alive` + streaming `Transfer-Encoding: chunked` upgrade for CGI responses omitting `Content-Length` so browser dashboard polling reuses one TLS session.
  - Persistent self-signed ECDSA P-256 certificate (`/mnt/config/https-cert.pem` `0644`, `/mnt/config/https-key.pem` `0600`) with SAN (`tc100`, hostname, `.local`, LAN IPv4), downloadable from **Diagnostics → HTTPS Cert (.pem)** (`www/cgi-bin/httpscert.cgi`).
  - Privilege drop (`privdrop_opt net` -> `tc100net` 1002:1002), `NET_LAN_ONLY` / `TC100_NET_ALLOW` ACL, optional `WEB_LOCKOUT`, and `HTTPS` (off by default, `HTTPS=0`) / `HTTPS_PORT=443` toggles in `config/boot.conf.dist` + `controlscripts/https-server` + `scripts/service-switch.sh`.
- **Tests, fuzzing, and CI:** `src/httpsd/httpsd_test.c` C unit tests, `tests/test_httpsd.py`, `tests/httpsd_interop.py` (live TLS/Keep-Alive/resumption in `whep-interop`), and `tests/fuzz/fuzz_httpsd.c` + corpus seeds in CI.
- **Web UI 3.2 visibility, SD-trial badge & cleanup:**
  - Clickable **SD trial · Install** navbar pill when running in SD trial mode, jumping directly to *Update & backup → Install to flash* ([index.html](www/index.html)).
  - Read-only **Security & 3.2 runtime status** card in *Diagnostics* (`PRIVDROP`, `UPDATE_REQUIRE_SIG`, `.pub` key count, HTTPS proxy status, boot mode) and interactive **Security & update policy** card + **Support Bundle** / **HTTPS Cert (.pem)** quick links in *Settings → Update & backup* backed by `security_status` and CSRF-protected `set_update_sig_policy` in `action.cgi`.
  - Removed unused `www/cgi-bin/cpuprofile.cgi` (`scripts/cpu-profile.sh` remains available over SSH).

## [3.2.0] — Major upgrade summary (jump from 3.0.2, in testing on `upgrade-3.2`)

### Kernel & Base System
- **Linux 6.6.0 → 6.6.163 LTS (`[up-kernel]`):** all 25 board/driver patches rebased onto the latest upstream 6.6.y LTS release (`oipc.img` ~1.81 MiB, keeping margin inside the 2 MiB flash partition).
- **Buildroot 2024.02.9 → 2025.02.20 (`[up-base]`):** upgraded BusyBox (`1.37`), Dropbear (`2026.93`), `wpa_supplicant` / `hostapd` (`2.12`), and `curl` (`8.23`); custom free C daemons upgraded from `musl 1.2.4` to `1.2.6`, with build-time shared-library verification (`check-needed.sh`).
- **Mbed TLS 2.28.9 → 3.6.7 LTS:** replaced the unmaintained 2.28 TLS branch and ported the WebRTC gateway (`src/whep/tc100_whep.c`) DTLS-SRTP glue to the 3.6 API.

### Security & Supply Chain
- **Ed25519 signed updates (`[up-sign]`):** `tc100-sigcheck` (Monocypher 4.0.2) + `scripts/sign_update.py` + `SHA256SUMS.txt` CI summary (`$GITHUB_STEP_SUMMARY`). `update66.sh` verifies `SHA256SUMS.sig` and `SHA256SUMS` before stopping services or touching flash; policy controlled by `UPDATE_REQUIRE_SIG` in `boot.conf` (`0` during RC testing, never weakened/bypassed by settings restore).
- **Privilege drop (`[up-privdrop]`, `PRIVDROP=1` by default):** `tc100-onvifd` and `tc100-whep` run as `tc100svc` (`1001`, reading shared `user.pwd` and `rtspserver.conf` with mode `0640` group `1001`), while `tc100-mdnsd` and `tc100-logfwd` run as `tc100net` (`1002`, no secret access). `/tmp` and `/dev/shm` are hardened to `0755` root-only with kernel symlink/hardlink/fifo/regular protections enabled; `onvifd` and `whep` fail closed on credential read errors. `httpfront`, `tc100-mqttd`, and `tc100_rtsp` stay root by design.
- **Continuous fuzzing (`[up-fuzz]`):** 13 `libFuzzer` harnesses across the RTSP, HTTP, ONVIF, MQTT, WHEP/STUN/SDP, and mDNS C parsers run in CI (caught and fixed an integer overflow on long ONVIF ISO 8601 durations such as `PT999999H`).
- **SBOM & CVE tracking (`[up-sbom]`):** CycloneDX 1.5 SBOM (`sbom.cdx.json` / `sbom.md`) and non-blocking Buildroot/kernel CVE report (`cve-report.md/.json`) attached to every release build.

### Onboarding, Reliability & Packaging
- **Plug-and-play SD experience (`UP32-ONBOARD`, `[up32-sd-vendor]`):** shipped `wifi.txt` template (`v3/install/wifi.txt.dist`, silently ignored while empty) and `ESSAI.txt.example`; read-only flash `vendor` (`isp.conf`) mount (`SD_FLASH_VENDOR=1`) and read-only flash `cfga`/`cfgb` Wi-Fi fallback (`SD_FLASH_WIFI=1`) for SD trials on existing 3.0.x cameras; persistent SD `dropbear_ed25519_host_key`; updated FR/EN quick-start guides (`tc100-3/ADRESSE.txt`, SD default login in trial mode, safe card eject).
- **Wi-Fi & tooling fixes:** `[wifi-rescue-gw]` fixes `_wr_gw()` on Linux 6.6 so `wlan0` default routes are excluded during AP/STA sharing; `supportbundle.cgi` uses `tar cf - . | gzip -9` for BusyBox 1.37; `tests/camera/recette.sh` handles Dropbear `2026.93` `-2` re-exec sessions and `PRIVDROP` modes; host/CI scripts, dev sources, CSS sources, and 1 kHz bench tones are excluded from `stack.sqfs` and the SD zip (`[up32-clean]`).

### Upgrading from 3.0.2
- Direct browser upgrade from `3.0.2-rc8` (`Settings -> Update & backup -> Firmware update` with `tc100-3.2.0-rcX-update.tar`) updates `stack`, `kernel`, and `initrd` while preserving all `cfga`/`cfgb` settings, logs, SSH keys, WebRTC certs, and `/vendor/isp.conf`. `PRIVDROP=1` activates automatically (adjusting `user.pwd` and `rtspserver.conf` to `0640` group `1001`). Clean rollback via `tc100-3.0.2-rc8-update.tar` (`UPDATE_REQUIRE_SIG=0`) or booting a `3.0.2` SD card remains available.

---

## [3.2.0-rc5] - 2026-11-28 (branch `upgrade-3.2`; ready to flash from 3.0.2)

### Fixed
- **Acceptance bench for 3.2 (`tests/camera/recette.sh`):**
  - `c_ssh_maps`: skip per-session Dropbear 2026.93 re-exec children (`-2 <fd>`, which drop `LD_PRELOAD`) and verify the listening `dropbear` process(es) map `libnetacl-musl.so`.
  - `c_pwd_file`: expect `-rw-r-----` group `1001` (`tc100svc`) when `PRIVDROP` is enabled (and `-rw-------` when `PRIVDROP=0`), and skip cleanly on SD trial boots (`vfat` has no Unix modes; flash enforces `0600`/`0640` on tmpfs).
- **Update wording (`www/cgi-bin/update.cgi`, `v3/install/update66.sh`):** replaced stale `"3.0"` strings in updater error/status messages with generic `"firmware"` wording.
- **Package cleanup (`v3/build-stack.sh`, `v3/build-release.sh`):** excluded host/CI Python & shell tools (`scripts/sbom.py`, `scripts/cve-report.py`, `scripts/cve-report.sh`, `scripts/sign_update.py`) and `v3/install/update-keys/README.txt` from `stack.sqfs`, and stripped host scripts, CSS sources, 1 kHz bench tones, `envtool.c`, and duplicate `v3/install/` files from the SD release zip.

## [3.2.0-rc4] - 2026-11-28 (branch `upgrade-3.2`; rc3 plus SD trial fixes, wifi-rescue-gw, UP32-ONBOARD and supportbundle fix)

### Fixed
- **SD trial video on existing 3.0.x cameras (`[up32-sd-vendor]`):** `SD_FLASH_VENDOR=1` in `config/boot.conf.dist` mounts the flash `vendor` partition read-only and copies `/vendor/isp.conf` (`0644`) to `/lib/firmware/anyka/isp.conf` before `tc100_rtsp` starts, so SD trial boots on an already-flashed camera load their sensor tuning instead of stalling with black video.
- **Rescue AP false trigger on Linux 6.6 (`[wifi-rescue-gw]`):** `scripts/wifi-rescue.sh` `_wr_gw()` excludes `wlan0`'s default route so gateway reachability works when STA and rescue AP share `wlan0`, preventing periodic 15-minute rescue AP interruptions.
- **Support bundle on BusyBox 1.37 (`www/cgi-bin/supportbundle.cgi`):** replaced `tar -czf` with `tar cf - . | gzip -9` (BusyBox 1.37 removed the `-z` applet flag).

### Changed
- **Plug-and-play SD onboarding (`UP32-ONBOARD`):**
  - Ship `wifi.txt` template (`v3/install/wifi.txt.dist`, excluded from `stack.sqfs`) and `ESSAI.txt.example` in the SD release zip; `scripts/wifi-txt.sh` silently skips an untouched template when both `SSID` and `PASSWORD` are empty.
  - `SD_FLASH_WIFI=1` in `config/boot.conf.dist` (`v3/S39tc100-linux66`): in SD trial mode on an existing 3.0.x camera without card Wi-Fi config, read flash settings slots (`cfga`/`cfgb`) read-only at boot for `wpa_supplicant.conf` (`wifi.txt` / card config always wins).
  - Persist `dropbear_ed25519_host_key` to `config/` (`0600`) in SD mode (`v3/S50dropbear-linux66`, `v3/S39tc100-linux66`, `scripts/web-guard.sh`) so the SSH host fingerprint stays constant across SD reboots.
  - Updated `v3/install/README-SD.txt` and `v3/install/LISEZ-MOI.txt` (`tc100-3/ADRESSE.txt`, SD default `pass` vs flash password in trial mode, `ESSAI.txt.example`, safe card eject).

## [3.2.0-rc3] - 2026-11-27 (branch `upgrade-3.2`; rc2 plus the fixes of the second audit)

### Security
- **Second audit** (`[audit 3.2]`): with `PRIVDROP` on, `/tmp` and `/dev/shm` become root-only (a daemon without root
  could pre-create `/tmp/upd66` and swap what the web update runs or writes, which the link protection of rc2 did not
  cover); the protection is also applied when a daemon starts after `PRIVDROP` was set to 1 without a reboot; a settings
  archive whose `boot.conf` holds only the signature policy line no longer empties the camera's; the build reports the
  unpacked size of the initramfs (warning above 7 MiB).

## [3.2.0-rc2] - 2026-11-27 (branch `upgrade-3.2`; rc1 plus the fixes of the audit of the branch)

### Security
- **Audit of the branch** (`[audit 3.2]`, 2026-11-27): with `PRIVDROP` on, the kernel's protection of `/tmp` links and
  files is turned on at boot (a daemon without root cannot redirect a write of root through `/tmp`); a settings archive
  holding an empty `boot.conf` no longer empties the camera's (it dropped every boot setting and the signature policy);
  the CI fails a kernel larger than the 0x1ce000 bytes the first hand-installed cameras load (it was a warning).

## [3.2.0-rc1] - 2026-11-27 (branch `upgrade-3.2`, the major upgrade; SD-card tests only)

### Security
- **Kernel 6.6.0 -> 6.6.163** (`[up-kernel]`): the 25 patches rebased on the latest 6.6.y (163 stable releases of
  fixes); `oipc.img` 1,814,552 bytes, 278,528 free in the 2 MiB slot. Test-queue UP32-KERNEL.
- **Signed update packages** (`[up-sign]`): `SHA256SUMS` + detached Ed25519 `SHA256SUMS.sig`, verified on the camera by
  `tc100-sigcheck` (Monocypher 4.0.2) before any flash write; `UPDATE_REQUIRE_SIG` (0 on this branch); the owner signs
  with `scripts/sign_update.py`. Test-queue UP32-SIGN.

- **Base system** (`[up-base]`): Buildroot 2024.02.9 -> 2025.02.20 (BusyBox 1.37, Dropbear 2026.93, wpa_supplicant /
  hostapd 2.12, curl 8.23), Mbed TLS 2.28.9 (out of maintenance) -> 3.6.7 LTS with the WebRTC gateway ported, musl
  1.2.4 -> 1.2.6 for the free programs; a build-time check that every program finds its libraries. Test-queue UP32-BASE.
- **Network daemons without root** (`[up-privdrop]`, `PRIVDROP=1`): onvifd and whep as `tc100svc`, mdnsd and logfwd as
  `tc100net`; the web front, MQTT and the video server keep root. Test-queue UP32-PRIVDROP.

### Fixed
- **tc100-onvifd:** an ISO 8601 duration such as `PT999999H` overflowed and gave a negative subscription time (found by
  the new fuzzing). Test-queue UP32-FUZZ.

### Build
- **Fuzzing** (`[up-fuzz]`): 13 libFuzzer targets on the RTSP, HTTP, ONVIF, MQTT, WHEP/STUN/SDP and mDNS parsers, a CI job
  and `sh tests/docker/local-ci.sh fuzz`.
- **SBOM and CVE report** (`[up-sbom]`): CycloneDX 1.5 SBOM and a non-blocking CVE report (Buildroot `pkg-stats`, kernel
  stable lag) in every release artifact.

## [Unreleased]

### Docs
- **`v3/dev/try-rtsp.sh` (AU-40):** documents the musl build the camera runs (`tc100_rtsp-musl`) and starts the test
  binary with the running server's environment (`/proc/<pid>/environ`) plus the `VAR=value` given; measures taken with
  it before were of the uClibc build without the launcher's settings (`performance.md`).
- **`SECURITY.md`** (supported versions, private reporting, scope and known limits) and the security audit
  `docs/linux-port/archive/audit-2026-11-27-security.md` (findings SEC-1 to SEC-11, ETSI EN 303 645 mapping, upgrade options
  for a 3.1 / 4.0 decision), and the upgrade proposal `docs/linux-port/archive/plan-upgrade-3.1.md` (what replaces each
  unmaintained component, phases with gates, the owner's decisions).

### Build
- **esbuild 0.25.12** (was 0.21.5; Dependabot alert on its development server, which the build never runs): the
  minified web UI is the same code (17 files, +12 bytes, 6 pages differ in form only).
- **GitHub actions on Node 24** (`[ci-pin]`): checkout v5.1.0, setup-python v6.3.0, setup-node v5.0.0, cache v5.1.0,
  upload-artifact v6.0.0, download-artifact v7.0.0, each still pinned by commit.

## [3.0.2-rc8] - 2026-11-27

### Changed
- **900 kbit/s night ceiling by default** (`[night-ceil]`, owner's decision after the NIGHT-CEIL-AUTO night): at night
  the main stream stays under 900 kbit/s unless `rtsp.env` sets `RTSP_NIGHT_KBPS` (0 = no ceiling, as before). In a dark
  room the sensor noise at high gain filled the whole 1600 kbit/s all night; on IPCAM1 the ceiling held a mean ~910
  kbit/s, the day rate came back unchanged, no false motion, and the owner accepted the softer night picture. A quiet
  room stays under it by itself (~945 on IPCAM2 without it). Test-queue NIGHT-KBPS-DEFAULT.

### Docs
- README: the clock (NTP) is the one outgoing connection by default, local recording is off until switched on, the
  current release line, the night ceiling under the limits; `known-issues.md` brought to 2026-11-27.

### Tests (not in the firmware)
- **Acceptance bench:** the privacy check waits for a steady capture rate before its baseline (its FAIL on IPCAM1 on
  2026-11-27 was the catch-up of the video server restarted by the kill loop, no frame lost).

## [3.0.2-rc7] - 2026-11-26

### Fixed
- **Secret files at mode 600** (`[secmode]`, bench FAIL 1 of 2026-11-26): `user.pwd`, `rtspserver.conf`, `mqtt.conf`,
  `wpa_supplicant.conf`, `telegram.conf` and `notify.conf` were 644 or 755 on the cameras (a restore or an old write kept
  the mode). `scripts/secret-modes.sh` sets 600 at every boot, after a settings restore and after a settings import; no
  settings slot is written for it. Test-queue SECRET-MODES.

### Tests (not in the firmware)
- **Acceptance bench** `tests/camera/` (`[recette]`): `recette-host.sh` runs the scriptable readiness checks on a
  camera over ssh (results as `RESULT <entry> <check> PASS|FAIL|SKIP` lines), detached, with the state restored and
  `/mnt/config` only compared; never in a build. First camera runs on 2026-11-26, defects fixed. Test-queue
  RECETTE-BENCH.

## [3.0.2-rc6] - 2026-11-25

### Added
- **`MQTT_ADMIN_CMDS`** (`[mqtt-admin]`, owner's decision): in `mqtt.conf`, 1 by default (unchanged); 0 refuses the
  `telnet`, `ftp` and `reboot` commands that come over MQTT (logged, "refused" result) and withdraws the Home Assistant
  Reboot button; local commands are not affected. Test-queue MQTT-ADMIN.

### Removed
- Test and diagnostic tools whose problems are closed (`[cleanup]`, owner's request): `perf-baseline.sh`,
  `wifi-diag.sh`, `selftest66.sh` with the `tc100test/selftest` and `tc100test/diag` boot hooks of the initramfs, the
  test-pack `jpegenc` and `srtp-bench` binaries and `README-TEST.txt`, `src/ispfps`, and the free-encoder capture tools
  (`RTSP_SAVE_FRAMES`, `AKUIO_CAPTURE`, `capture.py`, `venctrace`, `vencreset`, `h265-step2.sh`). Default behaviour
  unchanged; the initramfs changes (two optional SD-card hooks gone). Test-queue TOOLS-CLEANUP-1125.

## [3.0.2-rc5] - 2026-11-25

### Added
- **Why an RTSP client left** (`[sub-loop]`): every close of an RTSP client logs one line with the path, transport,
  duration, frames, KB and the reason (TEARDOWN, peer closed, socket error, send failure or stall, keepalive timeout,
  replaced by a new connection, stream stopped, shutdown), at most 20 lines a minute. For the sub-stream that is
  reopened every ~3 min all night (SUBSTREAM-LOOP): `grep 'rtsp: client .* closed' /tmp/logs/tc100_rtsp.log`.
- **NIGHT-CEIL measured by the camera** (`[night-ceil]`): `nightceil.csv` next to `stability.csv` (`/mnt/sd/logs` with
  a card, else `/mnt/log`): one row 5 s after the start and after each day/night switch, one every 10 min and one at
  the stop, with the total gain, luma, exposure, the ISP noise / 3D-NR / sharpness values, the encoder state and the
  main bit rate. One undisturbed night tells whether the night bit rate follows the gain (night noise) or how the night
  was entered. `RTSP_NIGHTCEIL_LOG=0` turns it off. Test-queue NIGHT-CEIL-AUTO.
- **Night setting of the main stream, off by default** (`[night-ceil]`): `RTSP_NIGHT_VBR_QP_ADD=N` (VBR quality QP
  + N at night) and `RTSP_NIGHT_KBPS=N` (main bit rate at most N kbit/s at night) in `rtsp.env`; with both at 0 (the
  default) nothing changes. To try only once `nightceil.csv` shows night noise; risk: a softer night picture.

## [3.0.2-rc4] - 2026-11-24

### Changed
- **Wi-Fi quality job lighter** (`[wifiq]`): `wifi-quality.sh` runs every minute with 8 processes instead of 13 and no
  longer re-reads its 24 h log with awk (a one-hour window file); every output file is byte-identical (checked over 132
  simulated minutes). `WIFI_QUALITY=0` turns the job off as before. Test-queue WIFIQ-FORKS.
- **Build chain pinned** (`[ci-pin]`): every GitHub action is pinned by commit, every download is checked (Linux v6.6
  and Buildroot by commit; mbedTLS, the RTL8188FU firmware, aiortc and esbuild by hash); `SOURCE_DATE_EPOCH` makes the
  squashfs, initramfs, zip and tar reproducible; a CI gate checks the stack, initramfs and `vendor` images against
  their partitions. The Buildroot base image is rebuilt once (same versions and config). Test-queue CI-PIN.

## [3.0.2-rc3] - 2026-11-24

Fixes of the audit of the C optimisation code (`docs/linux-port/archive/audit-2026-11-24-optim.md`). No kernel change since
rc1.

### Security
- **ONVIF sees a password change at once** (`[b1-onvif]`): `tc100-onvifd` read `user.pwd` only at start, so after a
  password change in the web UI the old password kept working on ONVIF until a restart, and a daemon started before
  the wizard set a password stayed open. `user.pwd` is now looked at before every authentication and the settings files
  every 2 s; `all_password` writes `user.pwd` atomically and never leaves it empty. Test-queue B1-ONVIF.
- **A retained MQTT command is not executed** (`[r3-mqtt]`): a command published *retained* was run at every
  connection (a retained reboot = a reboot loop); `tc100-mqttd` and the shell bridge now drop it with one log line.
  A command published retained on purpose to run at reconnect no longer runs. Test-queue R3-MQTT.

### Fixed
- **Settings read whole** (`[b2b3-conf]`): `boot.conf` (23.7 KB) was read into 16 KB by `tc100-supervisord` (a sound
  never started a recording with `REC_WHEN=motion`) and 8 KB by `tc100-onvifd` (two-way audio off still advertised);
  64 KB buffers, a file that still fills one is reported. Test-queue B2B3-CONF.
- **Hue kept across day / night** (`[video-fix]` B4): the user's HUE was lost after the first day/night switch.
- **Encoder motion detection** (`[video-fix]` R1): it could stick "motion on" all night after a change of the budget per
  picture (night rate, idle rate, ABR); it now follows the budget, and does not learn the walk of a person who
  just came in when the rate goes back up.
- **Reset button** (`[r2-button]`): it is read during every wait for a script, so a hold that overlaps a day/night
  switch or an MQTT publish keeps its length (8 s = reboot, 3-7 s = rescue access point); a hung `nightmode.sh` is
  killed after 120 s (the script only) instead of blocking the button for good.
- **Native web routes** (`[parity]`): their parity test runs in CI now; native `isp_tune` answers exactly as the
  CGI (it fell back to the CGI as soon as a privacy mask was set); the native `fullconfig` route is removed (the CGI
  answers, cached 5 s).
- Small fixes (`[small]`): one write per MQTT FIFO record (two publishers no longer interleave); `auto-night-detection
  restart` really restarts the C night job; `daynight.log` no longer trimmed by `log-cap.sh`; `rwconf` temp file
  excluded from the settings slot; health probes and `memory.csv` no longer done twice.

### Changed
- **Audit log** (`[w5-audit]`, owner's decision): read-only queries (`hw_state`, `showlog`, `wifi_scan`, ...) are no
  longer noted in `/tmp/log/audit.log`; the Hardware page's 2 s poll filled it and erased the real entries.
- **Less CPU / work** (`[video-fix]` W1 W3, `[small]` W2 W6 W7 W9): privacy mode paints the chroma with one `memset` per
  row; the encoder pool is zeroed once per open (7.4 MB, was twice); no division per AWB sample; `tc100-mdnsd` reads its
  TXT files only for an answer and keeps host name / address 5 s; `tc100-onvifd` reads the motion file only with a
  subscriber; `memcpy` for the encoder output and fewer clock reads.

### Removed
- Dead or never-paid paths of `tc100_rtsp` (`[cleanup]`): `RTSP_ZEROCOPY`, `RTSP_UDPMMSG`, `RTSP_PACING_US`,
  `RTSP_SNDBUF`, `RTSP_POOLPAD`, `RTSP_FRAMECOPY=0`, `RTSP_LIVE_DIRECT=0` and the `/dev/mem` search of direct
  capture (−4 KB); the JPEG "luma" fallback of the day/night logic. A leftover setting in `rtsp.env` is ignored. The
  default behaviour is unchanged (same RTP packets, STAT fields and MP4 bytes). Test-queue CLEANUP-1124.

## [3.0.2-rc2] - 2026-11-23

### Added
- **Memory watch** (`[memwatch]`): `memory.csv` every 5 min (meminfo, vmstat) and `memory-hourly.csv` every hour
  (sockets, df, open deleted files, threads, Wi-Fi URBs, buddyinfo) next to `stability.csv`, to tell a kernel leak from
  benign growth (the ~0.4 MB/day drop of `MemAvailable`). `MEMWATCH=0` in `boot.conf` turns it off;
  `MEMWATCH_DROP_HOUR=4` adds a daily before/after `drop_caches` pair (off by default). Reading guide in
  `docs/linux-port/internals.md` "Memory watch". Test-queue entry MEMWATCH.
- **Failure totals of the video server** (`[failcount]`): the `STAT` line of `tc100_rtsp` ends with totals since boot
  (`pic_fail`, `enc_reopen`, `cap_stall`, `dq_err`, `sub_off`, `exit3`, `starts`), kept across a restart of the server
  in `/tmp/tc100_rtsp.counters` and copied hourly to `memory-hourly.csv`. Test-queue entry FAILCOUNT.

### Changed
- **AWB-NIGHT** (`[awb-night]`): at night `tc100_rtsp` pauses the AWB-05 loop and gives white balance back to the ISP's
  automatic mode, also on the night parameter set re-init (`RTSP_NIGHTSTYLE=1`, the default); at dawn it resumes from
  the day gains (clamped to 900). `awb.state` is never saved at night, and a night or implausible state (rex/bex > 900,
  such as the polluted blue x4.8 of 3.0.1) is never loaded. `RTSP_AWB_NIGHT=0` in `rtsp.env` restores 3.0.1 (the
  > 900 refusal stays and only falls back to ISP auto). Test-queue entry AWB-NIGHT.
- **Day/night flip-flop** (`[dn-flap]`): with the `vendor` source, a return to night less than 15 min after a switch to
  day holds the next day switch back 15, 30, 60, then 120 min; 5 min of real daylight (`lum` < 600) resets it. The
  switch to night is never held back. `DN_FLAP_BACKOFF=0` in `daynight.conf` restores 3.0.1 exactly. Same logic in
  `tc100-supervisord` and in the shell fallback. Test-queue entry DN-FLAP.
- **Hardening** (`[harden]`): `-fstack-protector-strong` in the ten free programs (the freestanding `httpfront`,
  `tc100-mdnsd` and `isp_flip` get their own guard from `AT_RANDOM`) and full RELRO (`-z relro -z now`) in the musl
  programs and `libnetacl-musl.so`; +3.8 KB in the `stack` image. `HARDEN=0` at build time turns it off. Test-queue
  entry HARDEN.

### Fixed
- **Day/night, vendor source:** a night wanted during the minimum dwell time could be delayed by about 15 min (the
  15 s lock started on a call that only waited); it now starts only after a real switch (`[dn-flap]`).
- **Day/night shell fallback:** a numeric key with leading zeros (`08`, `010`) in `daynight.conf` crashed it or was read
  as octal (`[dn-flap]`).
- **Local CI:** `test_nr_stretch` no longer captures an ASan program without limit; it took the test run and Docker
  Desktop down on kernels with `vm.mmap_rnd_bits=32` (`[ci]`).

## [3.0.2-rc1] - 2026-11-17

### Added
- **Rescue mode of the initramfs** (`[recovery]`): when the user space of the flash (`stack`) is damaged (for example
  an update cut by a power loss) and no SD card carries one, the camera joins the saved Wi-Fi and opens a telnet for
  the private networks only (login `root`, the camera password); `/etc/tc100/rescue help` tells how to write a user
  space back with `flashw`. The same telnet opens when a started user space offers no web, ssh or telnet after
  5 minutes. Nothing is written to the flash by itself. `INITRD_RESCUE=0` in `boot.conf` turns it off. Needs the new
  initramfs. Test-queue entry AUDIT-1116-RECOVERY.
- **T1 QP bench** (`[t1-qp]`): `src/h265enc/qpbench.c` / `qpctl.h` bench tool to test the encoder's `0x4040` tables buffer.

### Changed
- **AWB-05 saved manual gains** (`[awb]`): `tc100_rtsp` starts ISP manual white balance immediately from `/mnt/config/awb.state`
  when recent (`<= 6 h`) and in the same day/night mode, falling back to 10 s auto warmup otherwise (`AWB-05-SAVED`).
- **Polish** (`[polish]`): `cfg-persist` uses a single `md5sum`, `AWB_RESTART_IGNORE=30` suppresses false day switches after
  a video restart, `fe_hw_init` runs after `VIDIOC_REQBUFS`, `httpfront` serves `fullconfig` and `isp_tune` natively,
  and boot `step_12b` skips already-handled services (`POLISH-01`).

### Fixed
- **2026-11-16 audit & hardening** (`[audit-1116]`): kernel `venc` IRQ/mmap bounds, audio start race, I2C timeout, and OSD
  limits; flash/boot crash counting and update lockouts (`imgcheck.sh`); `httpfront` lockout bypass, ONVIF replay,
  atomic `rwconf`, LAN-only SSH; `tc100_rtsp` monotonic timeouts, capture stall exit, UDP burst, audio gap, and digest/SETUP fixes.
- **USB host & encoder IRQ** (`[usb0003]`, `[venc-irq]`): kernel patch 0024 (active URB unlink without waiting for an IRQ,
  `endpoint_disable`, ep0/toggle fixes) and kernel patch 0025 (`ak39_venc` masks late encoder interrupt when disarmed).

## [3.0.1] - 2026-11-15

### Fixed
- **RTSP encoder settings**: made `[0].vbr` and `[0].smart` the explicit, documented source of truth; aligned settings readback and JSON import/export, and stopped routine saves/presets from writing the ignored legacy `brmode` / `smartmode` fields.

### Changed
- **Free encoder: VBR and smart mode** (`[fe-smart]`): `rtspserver.conf` `[0]` `vbr` / `smart` now drive the free encoder
  (they had no effect since rc34). `vbr=1` is quality first, `bps` a ceiling; `smart=1` (needs VBR; 2 is treated as 1)
  lengthens the GOP (default 250, at most 300) and raises the lowest QP while the scene is still, keeping the fixed GOP
  on the recorded stream and the browser live view. New optional `RTSP_FE_SMART_GOP` / `RTSP_FE_SMART_QP` in `rtsp.env`.
  The vendor `ak_venc_set_smart_config` path and `RTSP_SMART_FORCE` / `RTSP_SMART_GOP/_Q/_V` are removed. CBR is unchanged.
  A camera whose `rtspserver.conf` already has `vbr=1` (and `smart=1|2`) gets real VBR / smart after the update, with no
  change by the user. Smart keeps the base GOP while a UDP or loopback (WHEP) client plays, caps the keyframe interval
  at `RTSP_FE_SMART_MAXS` seconds (default 10), sends no burst of a cached GOP longer than the base GOP, and clamps
  `RTSP_FE_SMART_QP` to 1-5. Test-queue entry ENC-01.
- **RTSP sender thread**: `RTSP_SENDER_THREAD=1` remains opt-in until the four-client and mixed TCP/UDP camera qualification passes in R16; the firmware launcher and a binary with the variable unset both use inline sending.

### Added
- **Echo cancellation of the two-way audio** (`RTSP_AUDIO_AEC=1` in `rtsp.env`, off by default, test-queue AEC-01): `tc100_rtsp` plays talk sessions itself (`apb.c`) and removes the speaker's echo from the microphone with a fixed-point NLMS filter, double-talk protection, residual suppressor and a clock-skew resampler (`aec.c`), instead of muting the microphone while the speaker plays. Measurement kit: `docs/linux-port/audio-aec-measure.md`, `v3/dev/aec-probe.py`, `v3/dev/aec-measure.sh`.
- **Presence modes**: added owner-configurable Present, Away and Night profiles for privacy, motion detection, local recording and outbound notifications, with local selection state, a web control and Home Assistant MQTT discovery. Manual changes to controlled live settings report Custom.

## [3.0.0] - 2026-11-08

Final Release 3.0.0 — Proven & fully tested 100% free firmware:
- **100% free hardware video encoder & userspace**:
  - Direct hardware encoding (`freeenc.h`) for H.265 and H.264 up to 1080p and 720p, zero proprietary vendor `.so` libraries loaded, linked, or flashed.
  - Native musl-linked services: `tc100_rtsp`, `tc100-mqttd`, `tc100-supervisord`, `tc100-onvifd`, `tc100-mdnsd`, `tc100-logfwd`.
- **Performance & streaming enhancements**:
  - Optional independent RTSP sender-thread support (`RTSP_SENDER_THREAD=1`, off by default in this release; see R16).
  - Background housekeeper jobs yield CPU (`nice -n 10`) to prioritize RTSP, capture and Wi-Fi throughput.
  - Dynamic 720p night mode option (`NIGHT_720P`) saving continuous video memory (CMA) and reducing night sensor noise.
  - Anti-flapping protection for dusk/dawn day/night transitions (`MIN_SWITCH=180s`).
- **Storage & System tools**:
  - In-camera FAT32 microSD formatting tool directly from web UI (Storage / Recordings page).
  - Fast SD installation skipping redundant reads when verified stock image is present.
  - Regulatory Wi-Fi country selector in initial Setup Wizard and Network settings.
  - Dynamic cache for devinfo versions and clean CI regression testing on all platforms.

## [3.0.1-rc36] - 2026-11-07

Fast SD installation and documentation polish after validating `3.0.1-rc35` on both cameras (IPCAMERA2 and IPCAMERA1:
- **Fast SD-to-flash installation (`[fast-install]`, `v3/install/install66.sh`)**: when `restore-stock.sh --check` confirms that the verified 8 MiB stock flash image (`tc100-3/backup/flash-stock.bin` + `.md5`, matching this camera's U-Boot and MAC sectors) is already on the SD card from step 1, `install66.sh` skips the redundant 5.7 MiB per-partition SPI read-back backup (`-b $K/backup`) before writing `vendor`, `stack`, `kernel`, and `initrd` (saving ~1.5 min during installation; `INSTALL66_FORCE_PART_BACKUP=1` forces the per-partition read-back, and manual installs without `flash-stock.bin` still save each partition).
- **100% free architecture documentation & credits (`CREDITS.md`, `docs/linux-port/README.md`, `v3/install/RELEASE-NOTES.md`)**: updated to reflect the `musl` + `freeenc.h` (`src/h265enc/freeenc.h`) architecture with zero proprietary `.so` libraries loaded or copied, and `MQTT_BRIDGE_IMPL=c` / `SUPERVISOR_IMPL=c` enabled by default.

## [3.0.1-rc35] - 2026-11-07

Completes item #62.3 after confirming `3.0.1-rc34` stability on IPCAM2, following the owner's choice to lighten
the installation rather than change the flash partition table:
- **Zero vendor libraries copied or flashed on new installs (`[novendor-install]`, item 62.3)**:
  - `v3/install/stock-hook.sh` (step 1 on the stock firmware) no longer requires or calls `collect-vendor.sh`; it only
    copies the camera's sensor calibration file (`isp_f23*mipi*.conf`) to `config/` on the SD card, saving ~2.5 MB of
    SD card I/O during stage 1.
  - `v3/install/install66.sh` (step 2, install to flash) no longer checks or packages the 15 proprietary `.so` libraries
    into `vendor.sqfs`; `vendor.sqfs` now holds **only** the sensor calibration file (`isp.conf`, ~69.5 KB raw, ~12 KB
    compressed in SquashFS XZ vs. ~900 KB previously, writing in 3 flash erase blocks / < 1 s instead of ~230 blocks).
  - The flash partition table (`patches/kernel-6.6/series/0010-spi-*.patch`) is kept unchanged so `restore-stock.sh`
    (`flash-stock.bin`), `cfga`/`cfgb` settings slots (36 KB each, which intentionally exclude the 69.5 KB `isp.conf`),
    and web OTA updates (`update66.sh`) remain 100% compatible across all cameras without touching U-Boot or moving
    partitions.

## [3.0.1-rc34] - 2026-11-07

The rc33 plus everything committed after it, with the owner's request: "tous les derniers commits, l'encodeur libre
activé par défaut et sans les librairies propriétaires, CI verte avant déploiement".
- **No vendor library is loaded any more**: `tc100_rtsp` is now a musl program (the camera's own libc, like every
  other program of the image) with libakuio linked in and the free encoder (`src/h265enc/freeenc.h`) on by default.
  The vendor encoder libraries (`libakv_encode`, `libmpi_venc_ex`, `libplat_*`) and the uClibc / libstdc++ runtime of
  the stock firmware are neither loaded nor linked into `/mnt/lib`; the vendor partition is only read for the camera's
  own sensor tuning (`isp.conf`). The boot script and `rtsp-launch.sh` no longer need them; `libakuio.so` is no
  longer shipped (built into `tc100_rtsp`).
- **Every encoder mode is free**: H.265 and H.264 at 1920x1080 and 1280x720 for the main stream, H.264 640x360 for the
  sub-stream (an H.265 sub-stream setting is coded in H.264, logged). Each mode tested on IPCAM2 over RTSP: 0 decoding
  errors, pictures checked.
- musl sysroot: the kernel's user-space headers (V4L2, ALSA, the encoder driver) added (`v3/musl/build-musl.sh`);
  the release build checks that `tc100_rtsp` needs nothing but the musl `libc.so`.
- From after the rc33: quick DHCP lease cache (#60.3), multicast noise filtered on `wlan0` (#60.4), slimmer kernel
  configuration (#59), anonymised support bundle (#61.2), the 720p and H.264 1080p command lists (#62).
- `RTSP_FREE_ENC=0` in `/mnt/config/rtsp.env` asks for the vendor library, which is no longer there: no video. The
  way back is the rc33 update.

## [3.0.1-rc33] - 2026-11-07

Major milestone release towards a 100% free firmware:
- **Free hardware video encoder (`src/h265enc/freeenc.h`, `RTSP_FREE_ENC=1`)**: live IDR + P stream encoding in H.265 (1080p)
  and H.264 (360p sub-stream) directly driving the ASIC core without loading vendor libraries (`libakv_encode`,
  `libmpi_venc_ex`, `libplat_*`). Decompiled command lists (`listgen.h`), computed work table (`worktab.h`), and built-in
  rate control. Validated on camera (43,000+ pictures without a single failure).
- **Daemon migration to system `musl` libc**: `tc100-logfwd`, `rwconf`, and `libnetacl-musl.so` run directly on the
  native musl C library.
- **MicroSD wear reduction & performance**: MP4 recording pre-allocation (`rec.c`, item 60.2) via `fallocate` /
  `posix_fadvise` preventing FAT fragmentation and I/O stalls.
- **Flash SPI savings**: `fr.js.gz` excluded from flash image (`v3/build-stack.sh`, item 60.1), saving ~40 KB of flash space
  as SquashFS XZ compresses the plain dictionary efficiently.
- **Web UI & Diagnostics**: cold Services scan acceleration via awk (`32e8c8e`, R17), robust `wifi-diag` stall measurement
  (R27), safe refused boot card ejection (`0c0b42c`, `9158ef5`), and live FPS counter.


The rc31 (on both cameras since 2026-11-06 afternoon, md5 `5d9e83af`) plus, in one release asked by the owner
("corriger les problèmes rencontrés pour avoir une rc32 exploitable"):
- **Fixes found on the cameras by the tester**: `tc100-logfwd` no longer dies at its first line (no `sscanf` /
  `isdigit` through the glibc headers: the remote syslog never worked with the CI build, rc28-rc31), `libnetacl.so`
  without `__isoc23_strtol`, the CI refuses such names (`8cd316f`, R23); browsers revalidate the pages after an update
  (R22); a refused boot card is never left mounted read-write, an older package is not offered as "staged" (R25, R26);
  no MP4 fallback request once WebRTC plays (R24).
- **One look and one ONVIF daemon**: Pico only (Classic removed), `tc100-onvifd` only (`[rc32-remove]`).
- **Web UI audit, the rest of R20** (D1-D6, U2, U4-U9) (`[ui-r20]`).
- **Time zone** step in the setup wizard and a zone list in Settings; **low-light frame rate** 10 / 15 / 20
  (`[tz-lowlight]`).
- **Faster pages and import**: short RAM caches for `state.cgi` (`fullconfig`, `daynight`, `isp_tune`) and the motion
  zones, emptied by every write; Services answers from a recent snapshot while it refreshes; no global `sync` nor
  rollback copy for unchanged files in a flash-mode import (R17, R7); RTSP expiry of idle clients logged (R10).
- **Optional, off by default**: a sender thread in `tc100_rtsp` (`RTSP_SENDER_THREAD=1`, R16); a manual test kernel
  with high-resolution timers (`[hrt-test]`, separate `-testkernel` package, not in this update).
- CI green again (`1f80306`). No default changed for an installed camera except the look (Pico was already the default).

## [3.0.1-rc31] - 2026-11-06

The rc30 (`9192813`, md5 `65e1cd70`, reviewed and archive-checked by the tester) plus the user-experience step and the
flash savings asked by the owner on 2026-11-06, each reviewed by the tester (test-queue 12:35 and 13:25):
- **Pico CSS look by default** (`[ux-pico]`): Pico 2.0.6 + a shim that draws the pages' Bulma classes; measured lighter
  and faster; the Classic look (Bulma) stays selectable in Settings -> System -> Appearance until the rc32 removes it.
- **Speaker sounds without an SD card** (`[ux-sounds]`): "Play now without saving"; the card is detected correctly.
- **Smaller flash image** (audit 2026-11-06, owner's choices): no jq (`[flash-nojq]`), no monvifd in the flash
  (`[flash-nomonvifd]`, `tc100-onvifd` runs for every config), `.gz` only for the five big web files (`[flash-gz]`),
  built-in sounds in A-law (`[flash-alaw]`), web JavaScript and inline scripts minified at build time
  (`[flash-minify]`; the shell stays readable).
- **Wi-Fi losses**: `scripts/wifi-diag.sh`, a read-only RAM logger that tells where the losses come from
  (`[wifi-diag]`).
- **Documentation**: user README and installation guide in English and French, Pico screenshots, the audit of
  2026-11-06 (`docs/linux-port/archive/audit-2026-11-06.md`) and its corrections of stale docs.
Settings kept by the update (`/mnt/config`); no default changed except the look of the interface (Pico, per browser,
Classic still selectable). The web pages ship minified with esbuild 0.21.5 (build tool only; the Dependabot alert is
about esbuild's development server, which the project never runs).

## [3.0.1-rc30] - 2026-11-06

The rc29 (`f4c2a18`, on both cameras from the flash) plus the tester's fixes of the rc29 campaign and the implementer
items R19, R14, R18 and R20-U1/U3:
- `bf238dc` + `cf5c9b5`: the web update and the install halt `auto-night-detection`, `recording` and
  `motion-detection` instead of stopping them; the rc29 update had switched automatic day / night off on both cameras
  and local recording off on IPCAM1.
- `4698dc2`: syslog works again with forwarding on (BusyBox of the base image built with `FEATURE_SYSLOGD_DUP` and
  `FEATURE_SYSLOGD_CFG`; `syslogd_start` falls back without `-D` / `-f`). The base image is rebuilt.
- R19: the memory guard halts these three services too (their `stop` writes a setting for good).
- R14: the SD auto-repair never checks nor writes a boot / install card, does not start `fsck.fat` without the memory it
  needs (the card is then used as it is and Settings -> Recording says it was not checked), lets the OOM killer take
  `fsck.fat` first, and mounts the card again after a failed check.
- R18: the reboot of a web update (and of an SD install, and of `update.cgi`) is recorded as intended in
  `reboot-history.log`.
- R20: no Shutdown entry in the menu any more (the camera stays off until unplugged); `LIGHTWEIGHT_MODE` is no longer
  written by Settings -> Performance and security.
No default changes: an update keeps `/mnt/config`.

## [3.0.1-rc29] - 2026-11-06

The rc28 (`8131144`, 7 h 43 on IPCAM2 without a restart, `dropped 0`, memory flat) plus the two WebRTC fixes found by
the tester with Chrome 157, which fell back to MP4 at once:
- `1749475`: a browser SDP offer is accepted up to 12000 bytes (`whep.cgi` and `tc100-whep`, was 6000; Chrome's is
  7607 bytes and got 413).
- `4589b14`: a DTLS ClientHello in several fragments (Chrome's DTLS 1.3 with an ML-KEM key share) is rebuilt by
  `tc100-whep` before mbedTLS 2.28, which failed with -0x7900; the handshake goes on in DTLS 1.2. New test
  `tests/whep_chrome_interop.py` (Playwright's Chromium, DTLS 1.2 and DTLS 1.3 + ML-KEM).
No setting changes: every default of the rc28 stays; an update keeps `/mnt/config` (ONVIF stays off until switched on
in Services).

## [3.0.1-rc28] - 2026-11-05

After the rc27 package (`34fd755`): the tester's rc27 fixes (`362f386` no libc variable in onvifd/supervisord,
`e2e4076` WebRTC forwards full 1412-byte RTP packets), `[rc28-fixes]` R2-R7 (no RTSP pacing by default, `restart` in
every service script, WebRTC falls back to MP4 without a picture, ONVIF real frame rate, faster JSON import, libc import
check in CI), `[rc28-defaults]` (every coded feature on by default for a new install: C supervisor with sound
detection, C MQTT discovery, direct microphone, free ONVIF, WebRTC, AAC audio in SD recordings), free `rwconf`,
`tc100-logfwd` and `libnetacl.so` built in CI, `getflag`/`getimage` removed, native `dash.cgi`/`statusline` in
`httpfront`, front/back wiring test.

## [3.0.1-rc27] - 2026-11-05

Everything below, from the [Unreleased] entries of 2026-11-05 (56 commits after the rc26 package `a7438cb`): free ONVIF
daemon, WebRTC live view, C supervisor and C discovery (all off by default), audit fixes (LAN-only web and RTSP,
bounded httpfront, idle RTSP clients, web update retries without reboot, wizard CSRF), clean SD card at every restart,
`RTSP_PACING_US=100` by default, serial console off after 5 min, and the items 26-56 of the implementer list.

### Added
- **AAC sound in the SD recordings** (item 11, on by default for the rc28, `RTSP_REC_AAC=0` keeps A-law): a fixed-point
  AAC-LC encoder written for the project, so browsers play the recordings with sound; the RTSP stream stays G.711.
- **`tc100-logfwd` and `libnetacl.so` built by the CI** from their source (item 51), without the Anyka toolchain.
- **Status line answered by httpfront itself** (item 55, `HTTPFRONT_NATIVE=1`, off by default): the JSON every page
  polls, without starting httpd and a shell (7 ms instead of 93 ms under qemu); anything it cannot answer exactly
  goes to the CGI as before.
- **WebRTC live view** (item 35, `WHEP=1`, enabled by default since rc28; set `WHEP=0` to disable): `tc100-whep`
  (WHEP, ICE-lite, DTLS-SRTP with the system mbedTLS, SRTP in plain C) relays the camera's RTP to the browser with about 150 ms of delay; the page tries it first
  and falls back to the MP4 live view on any failure. The base image now builds mbedTLS with DTLS-SRTP.
- **Home Assistant discovery in the C MQTT bridge** (item 55, `MQTT_DISCOVERY_IMPL=c`, off by default): the same
  topics and payloads byte for byte, without the ~120 subshells the script spends at each connection.
- **One C supervisor for day/night and the reset button** (items 52 / 55, `SUPERVISOR_IMPL=c`, off by default):
  `tc100-supervisord` (21 KB) replaces the two resident shell loops with the same decisions; the shell loops come back
  by themselves if it is missing, does not start or dies.
- **WebRTC, first step** (item 35): `src/whep/srtp.h`, the SRTP protection of WebRTC (AES-128-CM + HMAC-SHA1-80)
  without a library, checked with the published vectors, and `srtp-bench` in the CI test pack to measure its CPU
  cost on the camera before the gateway is built (`docs/linux-port/whep-design.md`).
- **Help tips in Settings** (item 44): a "?" next to 71 settings that had no explanation of their own; hovering shows
  what the setting does and its effect, a click or a tap shows it under the field. French with the rest of the page.
- **Memory forecast** (Settings → System → Memory, item 45): the free memory measured now, the largest programs
  (PSS from `smaps_rollup`, `action.cgi?cmd=mem_budget`, one `ps` and one `awk`), and a forecast as options are
  ticked: a running service gives back what it uses now, a stopped one costs an estimate measured on the TC100
  (MQTT bridge, ONVIF, mDNS, SSH, `arecord`, the recording pre-roll `REC_RING_KB`, 1080p against 720p). The gauge
  turns orange below 10 MB free and red below 6 MB. It changes nothing by itself.
- **Your own sounds** (Settings → Streams & audio → Sounds, item 48): play, add or delete the speaker's sounds and
  choose the startup sound (or silent). Any audio file the browser decodes (WAV, MP3, OGG...) is converted in the
  browser to the speaker's format (8 kHz mono 16-bit, 30 s at most) and stored on the SD card
  (`tc100-3/sounds/NAME.pcm`, `cgi-bin/sounds.cgi`); a sound named `chime`, `alert`, `siren` or `startup_complete`
  replaces the built-in one for the dashboard buttons, MQTT / Home Assistant and the startup (`BOOT_SOUND_NAME`).
- **Recordings timeline** (Recordings page, item 36): the day drawn in the browser from one small index
  (`viewrecords.cgi?cmd=day_index`: start, length and event spans of each file), each file at its real length, the
  motion and sound event spans in red, the playhead, zoom (24 h to 5 min, double-click); a click or a drag plays from
  that second (the same file is sought without reloading), the arrow keys step 10 s (Shift: 1 min). The recorder now
  writes the event times into the `.evt` marker (`on S` / `off S`); markers of older versions show the whole file in
  amber. A click on a motion event in the list now opens its day (the date format did not match) at its time.
- **Hardware test page** (Tools → Hardware test, `www/hardware.html`): the camera drawn from the front and the back;
  a click on a part tests it with the existing commands: picture and image processor values (lens), blue and red LEDs
  (on, off, blink), IR LEDs and IR-cut filter, microphone level meter, speaker chime, microSD card details, reset
  button shown pressed while it is down. One read-only state command, `action.cgi?cmd=hw_state`, read every 2 s while
  the page is open and visible.
- **Chime, alert and siren buttons** on the dashboard (next to Listen / Talk), at the speaker volume; the siren asks first.
- **Full backup of this camera** (Backup page): every setting changed from the shipped defaults, secrets, ssh keys,
  presets and zones included, in one `.tar.gz` (the same files the flash slots keep, `cfg-persist archive`), and its
  restore: only plain files under `config/`, each validated as for a JSON import, all written as one transaction.
- **Picture on events over MQTT** (`mqtt.conf` `MQTT_SNAPSHOT_ON_EVENT=1`, off by default): on motion, sound or tamper a
  fresh JPEG goes to `<topic root>/snapshot/image` (the Home Assistant camera entity, registered then) and a line to
  `<topic root>/snapshot/event`, at most one every `MQTT_SNAPSHOT_COOLDOWN_SECONDS` (10).
- **Metrics**: `http://<camera>/metrics` (redirect to `/cgi-bin/metrics.cgi`, the usual Prometheus path), plus the video
  server's capture rate, bit rates, playing clients and skipped frames (`/var/run/tc100_rtsp.stat`, every 5 s), the
  microSD card's presence, size and free space, and `tc100_info{version=...}`. No chip temperature: the kernel has no
  sensor driver for it.

- **720p main stream** (Settings → Main stream → Resolution, 1920x1080 or 1280x720): the whole picture scaled down by
  the image processor, not a corner of it (kernel patch 0016: the ISP crops the whole 1080p window and scales the main
  channel, as it does for the 640x360 sub-stream). Less than half the pixels: lower bit rate for the same quality,
  less encoder and network load, about 1.7 MB less per captured frame. Stored as `[0] mainres` of `rtspserver.conf`,
  1080 by default; the choice is greyed out on an older kernel, and `tc100_rtsp` keeps 1080p there (the read-only
  parameter `ak39_vi.main_scale` says the kernel scales).

- **Microphone without arecord, and sound processing** (`config/rtsp.env` switches, all off until checked on the
  camera): `RTSP_ALSA_DIRECT=1` reads the microphone with the kernel's ALSA ioctls inside `tc100_rtsp` (no `arecord`
  process, ~660 KB PSS, no pipe; back to `arecord` when the device does not open). `RTSP_AUDIO_HPF=1`: high-pass at
  150 Hz (mains hum -19 dB at 50 Hz, voice untouched). `RTSP_AUDIO_AGC=1`: room hiss lowered, a far voice raised up
  to +18 dB, loud sounds compressed instead of clipping. `RTSP_AUDIO_DUCK=1`: the microphone is muted while the
  speaker plays (no echo during two-way audio or push-to-talk). Fixed point, well under 1 % of the CPU; the sound
  detection still measures the unprocessed sound.
- **Test kernel with a bigger encoder pool on demand**: a manual run of the kernel workflow with `venc_pool=12M`
  (for the encoder's smart mode); pushes build the normal kernel.

- **Event clips kept first on a full card** (`boot.conf` `REC_KEEP_EVENTS=1`, off by default): a recording during
  which motion or a sound event was detected gets an empty `.evt` marker next to it; when space is needed the oldest
  recording without an event goes first, the event clips only when nothing else is left.

- **Anti-flicker from the Wi-Fi country** (Settings → Picture → Anti-flicker → Automatic, `POWER_HZ=auto`): 60 Hz for
  the countries on 60 Hz mains (most of the Americas, South Korea, Taiwan, the Philippines, Saudi Arabia), 50 Hz
  elsewhere; Japan (both) and an unset country keep the camera default. Applied without a restart, as 50 / 60.

- **Soft Wi-Fi repairs before the network reboot** (`boot.conf` `NET_GUARD_SOFT=1`, off by default): when the
  gateway stops answering while `wlan0` exists, the net guard tries a Wi-Fi reassociation after 2 min, applies the
  Wi-Fi settings again after 5 min and probes the USB Wi-Fi chip again after 8 min, each once per outage, before its
  reboot (`NET_GUARD_MIN`, 15 min).

- **Automatic bit rate** (`config/rtsp.env` `RTSP_ABR=1`, off until checked on the camera): when TCP clients have to
  skip frames (the Wi-Fi cannot carry the bit rate), the main stream's bit rate goes down 30 % (not below
  `RTSP_ABR_MIN`, a quarter of the setting by default), and back up by a tenth of the setting after 30 s without a
  skipped frame. Through the encoder library's `ak_venc_set_br`; its answers are logged, a refusal turns it off.

- **Motion from the encoder's frame sizes** (`config/rtsp.env` `RTSP_MD_ENC=1`, off until checked): a second
  detector next to the luma grid; in VBR, P frames several times bigger than their running mean (x2 to x6 with the
  sensitivity) three times in a row count as motion. No pixel read; the motion zones do not apply to it.

- **Day / night: at least 60 s between two switches** (`daynight.conf` `MIN_SWITCH`, 0 = no minimum): at dusk the
  IR LEDs light the scene and the picture-brightness source could switch back to day at once, the IR-cut clicking
  back and forth.

- **Clock from an HTTP Date header when NTP is blocked** (`scripts/time-fallback.sh`, `TIME_HTTP_FALLBACK=1`): while
  the clock is still in 1970 two minutes after boot, the `Date:` header of the router's own web page sets it (every
  5 min, 12 times at most). `TIME_HTTP_URLS` may add Internet addresses; by default nothing leaves the local network.
  ntpd keeps running and stays the reference.

- **Privacy mode** (Services page "Privacy Mode", MQTT / Home Assistant switch, `boot.conf` `PRIVACY_SCREEN`): black
  picture on every stream, snapshot and recording, silence instead of the microphone, no motion detection; kept over
  a restart.

- **`tc100-onvifd`** (`src/onvifd`): free ONVIF daemon to replace the closed `monvifd`. WS-Discovery (Probe,
  Resolve, Hello, Bye), Device, Media and Media2 services (profiles from `rtspserver.conf` and `boot.conf`, 1080p or
  720p, H.264 or H.265, optional sub-stream, stream and snapshot URIs, audio output and decoder configurations in the
  profile for two-way audio), Events service with PullPoint subscriptions (motion topics `VideoSource/MotionAlarm`
  and `RuleEngine/CellMotionDetector/Motion` from the motion state of `tc100_rtsp`, for the Home Assistant motion
  sensor), WS-Security login (digest or text) with the RTSP user and password, `TC100_NET_ALLOW` LAN filter, 46 KB.
  Off by default: `ONVIF_IMPL=c` in `onvif.conf` (monvifd stays the default until checked on the camera).

- **SD card clean after every restart** (item 41): at restart / power-off the init system calls `S39tc100 stop`
  before unmounting everything; it did nothing, so the recorder was still writing and the card stayed read-write:
  every boot found it "not properly unmounted". It now stops the recorder, syncs and remounts the card read-only
  (a card still busy is logged on itself, `tc100-3/shutdown.log`, with what held it). `fsck.fat` is in the user space
  now: the Repair button of the SD card page works, and `SD_AUTO_REPAIR=1` checks a card left dirty by a power cut
  a minute after boot. The `dosfsck -a` of `4373b17` (run at every remount, and never at boot) is removed.

- **Safety net for the logs in RAM** (`scripts/log-cap.sh`, housekeeper job every 10 min, `LOG_CAP_KB=64`): a log
  of `/tmp/log` or `/tmp/logs` that does not cap itself keeps its last 200 lines, rewritten in place so a program
  holding it open goes on writing into it.

- **Web login guessing limited** (`boot.conf` `WEB_LOCKOUT=1`, off until checked on the camera): 10 wrong logins
  from one address within 5 minutes close its web connections for 5 minutes (the camera itself never). `httpfront`
  checks the Basic login against `/etc/httpd.conf` itself (MD5 crypt, checked against glibc and OpenSSL), once per
  login; busybox httpd still answers every request. The kernel has no packet filter, so this replaces the iptables
  idea of the list.

- **Eco frame rate** (`boot.conf` `IDLE_WHEN`, item 31): the lower idle rate (`IDLE_FPS`) can now apply while nobody
  watches (`unwatched`: no RTSP client playing, no live view in a browser; the full rate as soon as one connects) or
  in night mode (`night`), not only while nothing moves (`still`, the default); a motion or sound event gives the full
  rate in every case.

- **Wi-Fi placement aid** (item 32): the dashboard shows the signal in colour (good from -60 dBm, fair down to -70,
  weak below); `WIFI_AIM=1` makes the blue front LED blink faster as the signal gets better for 5 minutes after boot,
  to aim the camera without a screen.

- **Pictures out of the camera on a serious alert** (`notify.conf`, item 34): a tamper alert now carries a fresh
  picture (it had none); `NOTIFY_BURST=N` sends N more pictures, one a second, for the events of `NOTIFY_BURST_EVENTS`
  (tamper by default) to Ntfy / Telegram; `NOTIFY_UPLOAD_URL` also PUTs every picture of the alert to a WebDAV folder
  or an upload address, so they survive a camera torn down or a card taken out. The Ntfy call no longer goes through
  `eval` (a message with a quote broke it).

- **mDNS services** (item 38, off by default): `MDNS_SERVICES=1` makes `tc100-mdnsd` answer the DNS-SD browse
  (`_http._tcp` port 80, `_rtsp._tcp` port 554 with `path=/video0_unicast`), so VLC, Home Assistant or a browser list
  the camera; `MDNS_INFO=1` adds the firmware version, the load and the Wi-Fi level to the TXT records. Question names
  with compression pointers are read now. Also fixed: the host name was read past its end when a query label was
  longer than it (found by AddressSanitizer in the host test).

- **Wi-Fi roaming between access points of one network** (`WIFI_ROAM=1`, off by default, item 40): below -75 dBm
  for 2 minutes the camera scans and roams (`wpa_cli roam`) to an access point of the same SSID at least 15 dB
  stronger, then waits 10 minutes before trying again.

- **Stealth boot** (`BOOT_STEALTH=1`, item 42): no startup chime, no LED aiming blinks, LEDs off while booting (from
  the start of the boot script; the kernel lights the blue LED for a few seconds before); the LED settings apply at
  the end of the boot. `BOOT_SOUND` is now in `boot.conf.dist` (it was read but undocumented).

- **Link test to the recorder** (Diagnostics → Link to the recorder, `action.cgi?cmd=nvr_latency`, item 43): ten
  pings to the Frigate address (else the recording client, else the router): loss, delay min / average / max and
  jitter, to tell a Wi-Fi or network problem from a camera one.

### Changed
- **Sound detection in the C supervisor** (third job of `tc100-supervisord`); the housekeeper and cfg-persist stay shell
  on purpose. **Free `rwconf`** built in CI (4.9 KB instead of the 31 KB 2.x binary); `getflag` and `getimage` (2.x shared
  memory, unused on 3.0) removed. **Dashboard poll answered by httpfront** (`dash.cgi`, same switch as the status line).
- **The new features are on by default** (owner, for the rc28): the C supervisor, the C MQTT discovery, the free ONVIF
  daemon, the WebRTC live view, the native status line, the microphone read by `tc100_rtsp` with its processing, the
  automatic bit rate, the motion from the encoder, soft Wi-Fi repairs, the web login lockout, mDNS services and
  information, event clips kept first, SD repair, Wi-Fi quality and roaming. Cameras already installed get them once
  through `scripts/migrate-rc28-defaults.sh` (a value chosen by someone stays); each keeps its own switch.
- **Serial console after 5 minutes** (item 56): the UART login prompt stops when nobody used it in the first 5 minutes
  (an open session is never cut); it stays on in safe mode or with `SERIAL_CONSOLE=on`. **VM tuning** for 64 MB
  (`VM_TUNE=1`: `vfs_cache_pressure` 150, dirty ratios 5 / 10). The encoder smart mode keys (`vbr`, `smart`) are now
  validated; the mode stays off until the item 9 kernel is tested.
- **Services page redesigned** (Tools → Services, item 46): three themed cards in a grid that uses the width of the
  screen (Core: video, web and system; Network and access; Integrations; then Other), one compact card per service
  with its CPU/RAM impact, state, Start/Stop, start at boot and source; one column on a phone. "Problems only" also
  hides a group left empty. The page's script URL is now stamped like the others (it kept a fixed `?v=`).
- **Texts brought up to date** (item 47): no lighttpd in the configuration editor, Device information shows the
  firmware version and where it runs (flash or SD card) instead of an always empty "vendor firmware" line, comments
  of the pages name the 3.0 programs; the memory forecast describes the memory guard as it works (off by default,
  6 MB and 3 MB stages).
- **Audit 2026-11-04, repository points** (item 51): `scripts/jsonflat.awk` gives the same output with busybox awk,
  mawk and gawk, and its test runs with each (D1); `SERVICE_TRIM` lives only in `service_trim.conf`, the dead
  `SD_AUTOMOUNT` and `SERVICE_TRIM_ALLOWLIST` and 16 keys of the vendor server in `rtspserver.conf.dist` are gone,
  `LOW_RAM_PROFILE` is documented (D5); the release build compiles `isp_flip` from its source, `CREDITS.md` names
  BusyBox (D3); a tag is published only when the CI of its commit passed (D4); `flash_budget.py` models the 3.0
  partitions of the device tree and a test keeps it, `STACK_MAX`, `KERNEL_MAX` and every `INITRD_SIZE` in step; a
  base image without `regulatory.db` stops the build (D6); the always-skipped 2.x recorder tests are removed (D7);
  the default-password check no longer reads the 2.x `lighttpd.user` (D9).
- **Smaller flash image** (item 54): `stack.sqfs` leaves out the 1 kHz test tones and the three style sheets
  `css/ui.bundle.min.css` is built from (and their `.gz`), about 65 KB; the setup wizard no longer loads Bulma (it
  only uses its own classes) and carries the few reset rules it relied on; xz uses the ARM branch filter
  (`-Xbcj arm`, `SQFS_BCJ=none` turns it off at build time).
- **Web pages load their scripts and styles as `?v=<md5>`** (`src/webui/stamp-assets.sh`, run by `build-index.sh`):
  a browser takes a new file at once after an update. The French dictionary and the main script were behind fixed
  version strings, so a browser could keep old copies for hours (busybox httpd sends ETag, Last-Modified and the
  `.gz` copies, but no Cache-Control).

### Security
- **Web update without automatic reboot after a failed write** (audit B1 + B3): up to 3 attempts per partition; after a
  final failure the camera stays up (web and ssh) with a message naming the partition, instead of rebooting into a
  possibly broken kernel or initramfs; `flashw -m` now checks the sum published in the package's `MD5SUMS`.
- **Setup wizard needs the CSRF token** (audit W4), and setting a password anywhere closes the first-install window.
- **MQTT bridge in C: no DNS lookup at every reconnection, long topics refused** (audit M1): a numeric broker address
  needs no lookup; a name is resolved once and again only after a failed connection (the lookup could freeze the
  loop for seconds); a topic over 65 535 bytes is refused instead of having its length truncated.
- **Secrets no longer in read-only answers** (audit W6): the rescue access point's password is sent only on request
  (Settings → Show, `wifi_rescue_info&reveal=1` with the page's CSRF token), and `state.cgi?cmd=fullconfig` no
  longer returns the Telegram token (`token_set` says one is saved; an empty field keeps it, `-` removes it).

### Fixed
- **From the rc27 test on a camera**: no RTSP pacing by default (it capped UDP clients and delayed the capture with
  the 100 Hz kernel); `restart` now works for the 15 service scripts that ignored it (a new Telegram token is taken at
  once, the service watchdog really restarts them); the WebRTC live view falls back to MP4 when sound arrives without
  a picture; ONVIF advertises the real frame rate (and 720p); the JSON import spends one subshell less per value; a
  build check refuses a libc variable in the programs linked to the stand-in libc (it crashed `tc100-onvifd`).
- **Front/back wiring** (item 57): the push-to-talk speaker test sent no CSRF token and was refused silently; the
  configuration export left out `WHEP_STREAM`, `SUPERVISOR_IMPL` and `SERIAL_CONSOLE`; a dead 2.x step was removed
  from the flash install card; `tests/test_wiring_e2e.py` now checks every page call against its CGI.
- The dashboard's Reboot showed "Command sent" and a red error while the camera restarted (a backspace byte in place
  of `\b` in the detection pattern).
- **Local network only applies again to the web page and RTSP** (`boot.conf` `NET_LAN_ONLY=1`, audit 2026-11-04 W2):
  since 3.0 the web server (`httpfront`, no C library) and `tc100_rtsp` did not use the 2.x filter library, so a port
  forwarded by the router by mistake reached the login. Both now close connections from outside the allowed networks
  themselves (same list: private networks, link-local, 100.64/10, `NET_ALLOW_EXTRA`; the camera itself always). ssh
  (dropbear) is still not filtered: the kernel has no packet filter.
- **Web server bounded** (audit R2): at most 16 connections at once and 8 from one address (then "503, retry in 2 s");
  a connection that sends nothing is closed after 2 s. It was never closed (the wait for the request line blocked), and
  each one kept a process.
- **RTSP slots cannot be held by idle connections** (audit R1): the 4 client slots stayed taken by TCP connections that
  sent nothing or only failed the password. Now: closed 30 s after connecting without an accepted request, 60 s idle
  without playing; when all 4 are taken, the one idle the longest that does not play makes room. A playing client is
  never closed this way. Also (R3): an empty URL in DESCRIBE, a session mixing TCP and UDP tracks (refused, 461), and
  OSD position values from `rtspserver.conf` are bounded.
- **MQTT bridge: no shell left as the daemon's parent** (`controlscripts/mqtt-bridge start`, ~200 KB PSS): the
  background subshell execs `nohup`, so the pid file holds the daemon from the start.
- **Web update** (`update66.sh`, audit B4, B6): it also stops the housekeeper (it restarted `tc100_rtsp` from the
  partition being erased, seen 2026-10-29) and the video service, saves the settings of the last 30 s and clears the
  boot counter before writing, and keeps the backups of the last two updates on the card (about 7 MB each, they
  were never removed). Without a card it says that nothing is saved.
- **Settings saved one at a time** (`cfg-persist save`, audit B5): two saves together could write the same flash slot
  and lose the newest settings or the boot counter.

## [3.0.1-rc26] - 2026-11-04

### Changed
- **`tc100-mqttd` supervision and PID tracking**: `controlscripts/mqtt-bridge` properly waits for and tracks the daemon's own PID file on start, and cleans up any duplicate instances on stop/restart, preventing client ID flapping on the broker.
- **Boot script**: `v3/S39tc100-linux66` starts `autorun-linux66.sh` with its input and output detached from the
  console. (Correction 2026-11-04, verification: this does not remove the shells that stay in memory; the
  `/etc/init.d/S39tc100 start` process that stays is the loop that restarts `getty` on the serial console, which is
  needed, and `controlscripts/mqtt-bridge start` still keeps a `sh` parent of the daemon. No memory was saved.)
- **Documentation refresh**: comprehensive updates across `docs/api.md`, `README.md`, `v3/install/RELEASE-NOTES.md` and `AGENTS.md` (mDNS, Wi-Fi country code, PTT ALSA player, and current kernel patch series status).
- **Owner validated**: native mDNS discovery (`<hostname>.local`) verified and confirmed functional from LAN.

## [3.0.1-rc25] - 2026-11-04

rc24 plus: the Wi-Fi country rules and an earlier Wi-Fi at boot, the MQTT bridge in C (off by default), the fixes of
the evening audit (RTSP buffer, script injection in web error pages, password in safe mode), the GPL-2.0 licence.
Kernel unchanged from rc23; the initramfs changes (regulatory database, boot script).

### Added
- **`tc100-mqttd`** (`src/mqttd`): the MQTT bridge as one small C process instead of four shell processes (about 5.7 MB
  together, the second-largest memory user after the video server). MQTT 3.1.1, one persistent connection with the
  retained Will, `online`/`offline` availability, keepalive, backoff and circuit breaker of `mqtt.conf`. The discovery
  payloads, health JSON, manifest and command results are still produced by `scripts/mqtt-bridge.sh` (same topics,
  byte for byte the same payloads, which the host tests compare); the daemon publishes them and runs the commands
  through that script as one argument, with a time limit. Off by default: set `MQTT_BRIDGE_IMPL=c` in
  `config/mqtt.conf` and restart the MQTT bridge service (`shell` is the default until the cameras pass the test; no
  binary installed means the shell bridge). The web UI status (`/tmp/mqtt_last_pub.status`, CONNACK diagnosis) and the
  health check work with both. Scripts that call `mqtt-bridge.sh publish` reach the running daemon through a FIFO
  instead of opening a connection each.
- `LICENSE`: the project's own code is under the GPL-2.0 (third-party code keeps its licence, `CREDITS.md`).
- **Wi-Fi rules per country**: the regulatory database (`regulatory.db`, Buildroot wireless-regdb) is in the
  initramfs, and Settings → Network → "Country (Wi-Fi rules)" (`WIFI_COUNTRY` in `boot.conf`, also in the JSON
  export / import) sets the country: wpa_supplicant starts with it, a change applies at once without reconnecting,
  and the rescue access point follows it. Empty = the world rules, as before.

### Changed
- **Wi-Fi up earlier at boot**: the boot script asks for the DHCP lease every second instead of every three (the
  first requests go out before the association), waits for `wlan0` in 0.2 s steps, and asks with the host name of the
  settings, so the services script
  no longer restarts `udhcpc` (which dropped the address until the new lease) on a camera with its own name.

### Fixed
- **RTSP server**: after an interleaved `$` frame the request buffer was not ended again, so a stale request end could
  be parsed past the received bytes and the buffer moved by a negative length (one connection, no password needed;
  audit 2026-11-04, H1).
- **Web pages**: three error pages printed the request back (a crafted link could run script in the camera's page),
  and the audit log stored the raw command name that `showlog` displayed; now nothing is printed back, the log keeps
  a command-name shape only and `showlog` escapes the logs (W1).
- A password exists before the web server starts on every boot path (safe mode, no video): the web interface was
  open without one (W5).
- Settings → Network → "Connect to this network" and "Restart the setup wizard" said "Error: Unexpected response"
  after a successful save (the page waited for `status: success`, the command answers `ok: true`).

## [3.0.1-rc24] - 2026-11-04

The audit fixes of the night of 2026-11-03/04, the tester's night findings on rc23 and plain HTTP only.
Kernel unchanged from rc23.

### Changed
- **Frigate configuration without the camera password**: `state.cgi?cmd=frigateyaml` writes
  `{FRIGATE_RTSP_PASSWORD}` in the stream addresses. A configuration pasted as is now needs that environment variable
  set to the camera password on the Frigate side (docker `-e`, compose `environment:`, or the add-on options).
- **Plain HTTP only on the camera** (port 80): the 2.x web modes and HTTPS leftovers are gone; HTTPS is done by a
  reverse proxy (README, "HTTPS with a reverse proxy").

### Fixed
- **Wi-Fi quality log frozen** (`wifi-quality.sh`): `iw` and `ping` run under `timeout`. The signal it records and
  shares with every page (`scripts/wifi-signal.sh`) is the access point's `beacon signal avg` (iw's `signal avg` of
  rtl8xxxu read -13 dBm where the beacons, /proc and the link rate gave about -50), else `/proc/net/wireless`.
- **Services switched off shown as stopped**: `health.cgi` says `disabled` and no longer counts them as restarts.
- **SD card "not properly unmounted"** after a deliberate reboot or a web update: the card is remounted read-only first.
- **Frame rate reported as 15 fps** in the Frigate configuration (`state.cgi?cmd=frigateyaml`), the Home Assistant
  integration manifest and the integration test while the camera ran at another rate: those three did not read
  `rtspserver.conf` before summing up the streams, and reported the defaults.
- **MQTT and Telegram settings could break their service**: a space, a quote or `$ ` \ ; & | < > ( )` in the MQTT
  user / password or the Telegram token / chat id was written as it was into a file that a shell script reads
  (a space broke the MQTT bridge, `$(...)` ran as a command). The settings page, the Home Assistant pairing and the
  Telegram settings now refuse those characters with a message; the setup wizard no longer keeps `( )`.
- **JSON configuration import took about 40 s** (the page could give up before the answer): each value rewrote its
  whole file, and the validation read every key with its own `awk`. The values are now written in one pass per
  file and the validation reads each file once: about 12-15 s on the camera, same result.
- **Tests:** the purged Bulma stylesheet kept up with the UI again (`has-text-weight-semibold`), so the CI is green.

### Documentation
- `CREDITS.md`: the Thingino row says what is left of it (nothing shipped); the prebuilt ARM programs are listed.
- `docs/known-issues.md`: 3.0 section brought to rc23 (exposure after a boot, Wi-Fi in the first minute and the
  missing `regulatory.db`, 10 fps in low light, characters refused in MQTT/Telegram settings, import duration).
- `docs/linux-port/audit-2026-11-03.md`: full project audit.
- `README.md`: "HTTPS with a reverse proxy" (Caddy and nginx examples, what the proxy must do for the live video).

## [3.0.1-rc23] - 2026-11-03

### Added
- **Smooth H.264 fMP4 / MediaSource video across all views**:
  - Live video stream via native MediaSource (`/cgi-bin/live.cgi`) is now the default on the main dashboard (`index.html`), all multiview panels (`multiview.html`), and the Settings live preview (`settings.html`).
- **Default mDNS local domain support** (`config/autostart/mdns`):
  - Starts lightweight `tc100-mdnsd` at boot; camera is reachable at `<hostname>.local` out of the box.
- **Live MQTT Bridge Status & Broker Diagnostics in Settings**:
  - Real-time connection badge and diagnostic description in Settings → Integrations, displaying CONNACK codes (4 bad credentials, 5 not authorized) and publish latency.
- **ISP White Balance (AWB) Tuning**:
  - Accelerated blue gain convergence in `tc100_rtsp` to eliminate warm/yellow color cast in indoor environments.

### Fixed
- **Wi-Fi stability under load**:
  - Reverted aggressive proactive USB re-probing in `scripts/net-guard.sh` that caused network bounce loops.

## [3.0.1-rc22] - 2026-11-03

### Added
- **Proactive Wi-Fi USB Recovery** (`scripts/wifi-recover.sh force`, `scripts/net-guard.sh`):
  - When gateway ping fails for >= 60 seconds (even if `wlan0` is still visible), `net-guard` now attempts proactive USB re-probing / Wi-Fi reload before resorting to an ungraceful watchdog reboot of the camera.
- **RTSP Network Pacing & Traffic Shaping** (`RTSP_PACING_US`, `RTSP_SNDBUF`):
  - Adds optional micro-pacing (`RTSP_PACING_US` in µs) in `tc100_rtsp` UDP transmission path to space out RTP packets during large IDR/I-frame bursts, preventing RTL8188FU USB Wi-Fi queue congestion and ping spikes.
  - Adds optional socket send buffer capping (`RTSP_SNDBUF` in KB) for both UDP and TCP RTSP sockets to limit kernel-side driver queuing.
- **RAM Footprint Optimization**:
  - Reduced default `RTSP_LOGMAX` from 256 KB to 128 KB to conserve tmpfs memory.
- **Multiview Live HTML5 Video**: Live camera stream via native MediaSource (`/cgi-bin/live.cgi`) on `multiview.html` with full EN/FR i18n support.

## [3.0.1-rc21] - 2026-11-03

### Added
- **Safe mode** (`v3/linux66-sd/boot-guard`, `BOOT_GUARD=1`): after 3 runs in a row that end within 5 minutes, the next
  start brings up Wi-Fi, web, ssh and the reset button only; the reboot history is kept in the flash settings; a web
  update checks the kernel (uImage, complete, not larger than what this camera's U-Boot reads) before writing anything.
- **Web pages for what only the config editor could set**: Alerts (Ntfy, webhook, Telegram, events, cooldown), tamper
  detection, babyphone and alarm sound (`scripts/action.d/events.sh`).

### Changed
- **One switch per service** (`scripts/service-switch.sh`): the boot, the Services page and the Settings read the same
  settings key (sound detection, syslog, recording, Memory Guard, rescue access point, MQTT, Telegram bot, motion);
  tamper settings live in `tamper.conf` only; one Telegram alert path (`notify.sh`); the Frigate + Home Assistant profile
  switches its services off once in the wizard, not at every boot. Migrated once per camera (`scripts/migrate-switches.sh`).
- **Menus by use**: Image (with a live picture over the image settings; sliders apply on release), Settings, Tools.
- **One definition per value**: Wi-Fi signal (`scripts/wifi-signal.sh`), RAM (MemAvailable), SD card health
  (`sdinfo-sd.sh` alone writes `/tmp/sd-health`).
- **Rescue access point on by default** (`WIFI_RESCUE=1`, owner's decision; fixed documented password kept); network
  guard waits two rescue cycles before rebooting.

### Changed
- **One configuration export/import format: a `.json` file** (`config_exchange.cgi`). The tar.gz backup
  (`configbackup.cgi`, `upload_backup.cgi`) and the `.conf` export (`conf-export.cgi`, `conf-import.cgi`) are removed.
  The export has an "include secrets" box, off by default: without it no Wi-Fi, password or token is in the file (safe
  to share between cameras); with it the file restores a camera completely (Wi-Fi networks, camera password, MQTT,
  Telegram, Ntfy, rescue access point password). Added to the file: local recording (`REC_*` of boot.conf), day/night
  (daynight.conf), notifications (notify.conf), tamper, sound detection (vox, alarm), image tuning (isp_tune.conf), the
  rescue access point, boot guard, saved logs, Wi-Fi quality. Removed rows that no longer matched a live key (`rec_*` of
  recording.conf, the day/night values of rtspserver.conf, `PRIVACY_SCREEN`).
- **Push to another camera works**: the form asks for the target's user and password, the CSRF token of the target is
  read first, the request body is read by the CGI (it used to be dropped); a push never carries secrets.

### Removed
- **network-monitor** (`controlscripts/network-monitor`, `scripts/network-monitor.sh`, `netmon.conf`): `scripts/net-guard.sh`
  (run by the housekeeper every minute) is the one network watcher. The `network/state` MQTT topic and the `network` object of
  the health payload went with it. Cameras that listed it in `MEM_GUARD_SOFT_SERVICES` lose the name at the next memory-guard start.
  `MEM_GUARD_SOFT_SERVICES` is empty by default.
- **HTTP File Share (WebDAV-compat)** service (`controlscripts/webdav`, port 8080): the Recordings page already serves `/DCIM`.
- **Privacy Shield leftovers**: `cmd=enable_privacy_shield`, the MQTT `privacy_shield` command and the `privacy_mode` health field.
- **`cmd=conf_autodaynight`**: it wrote keys of `rtspserver.conf` that nothing reads (the day/night daemon reads `daynight.conf`).

### Fixed
- White balance memory (`awb.state`) no longer triggers a settings write to the SPI flash by itself: it is saved with the next
  real settings save (boot-guard, deliberate reboots).

---

## [3.0.1] - 2026-10-31

Tested on two TC100 cameras of the same variant: from rc5 on, each release candidate was installed and checked on
IPCAM2, and rc16 also runs on IPCAM1 (installed by the web update). In short: runs from the flash with no SD card, the speaker works,
night picture and low-light settings from the sensor tuning, Wi-Fi that recovers by itself after a reboot, about
21 MB of free memory, the clock, masks and sub-stream done by the image processor. The entries below are the
release candidates' details, newest first.

### Added (3.0.1-rc19)
- **Web UI Multi-View 2×2 Grid Viewer (`www/multiview.html`)**:
  - Live 2×2 camera monitoring matrix polling snapshot feeds (`/cgi-bin/currentpic.cgi`) from local and remote cameras.
  - 100% client-side execution in the browser with `localStorage` configuration persistence (IP / `.local` hostnames and custom camera names).
  - Native integration into the top navigation bar (`Multi-View`).
- **Built-in Sound Library & Alert Triggers (`sounds/`, `action.d/audio.sh`, `scripts/mqtt-bridge.sh`)**:
  - Pre-generated PCM 8 kHz anti-clipping sound clips at -6 dBFS: `chime.pcm` (doorbell 2-tone) and `siren.pcm` (swept alarm).
  - Web action API endpoint `cmd=play_sound&sound=chime|siren|alert` with volume control.
  - Home Assistant MQTT discovery buttons ("Play Chime", "Sound Siren") and MQTT command topic support.
  - Audio Test button on live dashboard linked directly to built-in chime playback.
- **Continuous Siren & Smoke / CO Alarm Detection (`controlscripts/sound-detection`)**:
  - Fires on any loud sound sustained ≥3 s (level only, the pitch is not analysed), which smoke and CO alarms
    produce; music or a vacuum cleaner trigger it too. Needs `ENABLE=1` in `sound_detection.conf`. A help, not a
    safety device.
  - Home Assistant `safety` binary sensor (`mdi:fire-alert`) publishing to `<root>/alarm/state`.
- **Motion Best-Shot Selection & Named Zones (`scripts/detectionOn.sh`, `scripts/action.d/detection.sh`, `www/settings.html`)**:
  - `motion_best_shot=1` takes a rapid 3-shot burst and selects the sharpest JPEG image by detail/byte size for alerts and notifications.
  - Switch exposed in Web UI Settings under Detection tab, persisted in `motion.conf`, and exposed in `state.cgi` / `config_exchange.cgi`.
  - Named motion exclusion zones (`MDZ<n>_NAME`).
- **Enhanced Web Config Editor (`www/configeditor.html`, `www/cgi-bin/configeditor.cgi`)**:
  - Added whitelist support for `sound_detection.conf`, `notify.conf`, and `tamper.conf`.

### Added (3.0.1-rc18)
- **Multi-channel Notifications (`scripts/notify.sh` + `config/notify.conf.dist`)**:
  - Direct alert dispatcher supporting **Ntfy** (`ntfy.sh` or self-hosted) with priority, tags and instant JPEG snapshot attachment.
  - Generic **Webhook HTTP POST** with JSON payload (`hostname`, `event`, `message`, `timestamp`).
  - Unified Telegram dispatch through `bin/telegram`.
  - Configurable anti-storm cooldown (`NOTIFY_COOLDOWN_SECONDS=15`) per event type.
  - Automatically wired into `motion-event.sh`, `sound-detection`, and `tamper-detect.sh`.
- **Prometheus Metrics Exporter (`www/cgi-bin/metrics.cgi`)**:
  - Standard Prometheus exposition format (`version=0.0.4`) exposing system uptime, load averages, memory (total/free/available bytes), Wi-Fi link quality and dBm, network traffic and drops, active RTSP viewers, scene luminance, audio dBFS, and active detection states (motion, tamper, vox). Pure ash, reading `/proc` directly without heavy forks.
- **Home Assistant MQTT Binary Snapshot (`scripts/mqtt-bridge.sh`)**:
  - Direct raw JPEG image bytes published to `<root>/snapshot/image` via `mqtt_publish_file` on snapshot requests.
  - Opt-in camera entity discovery (`MQTT_HA_CAMERA_ENTITY_ENABLE=1` in `mqtt.conf`) compatible with Home Assistant's MQTT camera platform.
- **VOX / Babyphone Mode & Camera Tamper Detection**:
  - `VOX_MODE=1` and `VOX_HOLD_SECONDS=5` in `sound_detection.conf` (with `ENABLE=1`, which turns the sound
    detection on) with Home Assistant `sound` binary sensor.
  - Real-time audio VU level (`sound_db`) in the web UI status line without subshells.
  - Occlusion / tamper detector (`scripts/tamper-detect.sh`) with day/night transition guard and Home Assistant `problem` binary sensor.
- **Remote Diagnostics & Network Reliability**:
  - Freestanding mDNS daemon `tc100-mdnsd` answering `.local` domain name queries.
  - 24-hour Wi-Fi connection quality tracking (`scripts/wifi-quality.sh`) reporting retries, packet loss, and signal metrics.
  - Kernel SD card error logging in `sdinfo-sd.sh`.
  - Closed-loop software AWB fallback in `scripts/nightmode.sh`.
  - Persistent SSH host keys across reboots.

### Added (3.0.1-rc17)
- **Install with no click**: after the stock-firmware hook, the first start from the card checks the copy of the
  original flash again (md5, U-Boot and `mac` areas of this camera), the hardware and a picture from the sensor,
  then installs to the flash by itself and restarts from it with the chime (`v3/install/auto-install.sh`). No Wi-Fi
  needed. `ESSAI.txt` on the card keeps the trial mode; a flash that already holds 3.0 is never written by the card.
- **Way back without a shell**: `RESTAURER.txt` (or `RESTORE.txt`) on a card that starts the camera writes back the
  copy of the original flash (`restore-stock.sh`, which now refuses a copy that is not this camera's) and restarts
  into the previous system.

### Changed (3.0.1-rc17)
- An upgrade no longer keeps the picture tint and saturation of an older version (owner's decision: a 2.x camera
  came with `HUE=-10`, `SATURATION=-13` and a green picture): reset to 0 once, live image tuning switched off.
- README, the card's LISEZ-MOI and README-3.0: the automatic install, `ESSAI.txt`, `RESTAURER.txt`; push-to-talk and
  two-way audio marked "not yet checked on a camera"; recording is off until the wizard or Settings turns it on.

### Fixed
- **Strong blue / violet cast on rc15** (R15-01): fed the live white balance statistics, the ISP's own white
  balance chose gains the software white balance could not correct. 3.0.1-rc16: the algorithm works as up to rc14
  (the software white balance then brings the picture to neutral), the live counts still reach `/tmp/cam_awb` and
  the day / night method; `ak_isp.awb_live=1` keeps the rc15 behaviour for further work.
- Boot console: "Wi-Fi settings from the saved settings" when they come from the flash (it always said "SD
  card"), and the board profile line no longer says "unknown hardware" before the sensor is read.

- **The image processor's white balance worked on fixed, random-looking data** (R12-09, statistics dumps on
  IPCAM2): the kernel read the white balance counts at word 1032 of the statistics area; they are the last 40
  words (from 1160). 3.0.1-rc15 reads them there: the ISP's own white balance gets live statistics (a candidate
  for the colour cast), `/tmp/cam_awb` and the stock day / night method too (thresholds at the scale of these
  counts: the stock library defaults 1200 / 50000).
- **Speaker clips at full scale** (R12-04: audible but weak and crackling): the camera's sounds are at -6 dBFS with
  5 ms fades; `sounds/test-1k-m6|m12|m20.pcm` tell clipping from a playback fault.

### Changed
- **3.0.1-rc15 defaults** (each passed on IPCAM2): the night picture settings (R14-02), 10 fps in low light by day
  (R12-02), the IR-cut pulse 10 ms (R12-06: 20 / 20 heard). Each can be turned off (Day/night page, `IRCUT_PULSE_MS`).
- **Wi-Fi recovery:** one clean restart when the link is slow after a power cycle of the chip (R14-01).

- **Camera off the network after warm reboots** (W-NET, IPCAM2: the Wi-Fi chip answered on USB but "Failed power
  on", no `wlan0`, Frigate and the web page unreachable until a power cut; the net-guard's warm reboot did not
  help). 3.0.1-rc14: `scripts/wifi-recover.sh` probes the chip again, then power-cycles it through GPIO 11 (the
  stock firmware's Wi-Fi power pin) and applies the Wi-Fi settings again; it runs at boot when `wlan0` is missing
  and from the net-guard before any reboot. `meta.txt` of the saved logs counts the failures (`wifi_power_fail`).
- **Night picture settings refused** (R12-01: `AK_ISP_SET_TUNING_STYLE` answered ENODEV): the video driver now
  gives the ISP its parameter-set callback.

- **Smart encoding stopped the video server** (rc11, R11-01: mode 1 needs 3.25 MB more encoder DMA than the 9600K
  pool has, mode 2 ends the encoder after 3 frames). 3.0.1-rc13: not on the web page any more; mode 1 only when the
  pool has the room, mode 2 only with `RTSP_SMART_FORCE=1`, and a server that died after trying it skips it at its
  next start (no crash loop under the watchdog).
- **Day / night "Stock firmware method" with frozen white balance counts** (R11-02: the same numbers for hours):
  counts unchanged for 3 samples are ignored and the light metric decides alone.

- **Speaker silent** (3.0.1-rc12, R12-04): the amplifier enable (GPIO 14) is active low, as the stock kernel and app
  use it; the device tree drove it active high, so it was off while playing and on at rest. `speak-gpios-en = <0>`,
  the amplifier stays off at rest; `ak39_codec.spk_active=0|1` overrides the level.

### Added
- **3.0.1-rc13 diagnostic:** dmesg gives the address of the ISP statistics area and
  `scripts/isp-stat-dump.sh` reads it (R12-09: find the live white balance counts; the kernel's own white balance
  reads the frozen ones, a candidate cause of the colour cast).
- **3.0.1-rc12: the rest of what the stock firmware does** (`docs/linux-port/vendor-re-findings.md`), each
  switchable from the web page:
  - **Night picture settings** (Day/night page): the tuning file's night parameter set (2.5 x exposure, night
    noise filter, 10 fps) when night mode starts, the day set back at day. Off by default.
  - **10 fps in low light by day** (Day/night page), as the stock app: brighter, less noise. Off by default.
  - **Day / night source "Stock firmware method"**: exposure x gain / exposure limit x 40 / picture brightness,
    confirmed by the white balance counts, the stock thresholds, the flap lock. The default source stays luminance.
  - **IR LED protection** (every source, on by default): after 14 h of night, day mode for 10 minutes.
  - **Bit rate mode and smart encoding** on the Streams & audio page (`vbr`, `smart` in rtspserver.conf;
    `RTSP_VBR` / `RTSP_SMART` of rc11). Off by default.
  - `/tmp/cam_ae` gets a 7th field, the current exposure limit.

- **3.0.1-rc11: what the stock binaries taught** (Ghidra on the stock firmware dump and `libmpi_venc_ex.so`,
  `docs/linux-port/vendor-re-findings.md`; no vendor file in the repository):
  - **Encoder smart mode** (`RTSP_SMART=1` long-term reference, `2` variable GOP; off by default, only with
    `RTSP_VBR=1`): `ak_venc_set_smart_config` with the stock values (GOP 300, quality 100, static 550).
  - **White balance counts for day / night** in `/tmp/cam_awb` and the calibration log (`awb=`): the stock
    switch confirms its light metric with them. Measurement only, the logic is unchanged.

### Fixed
- **A setting changed less than a minute before a reboot from the web UI or MQTT was lost** (R10-01): the
  settings are saved to the flash once a change has been stable for 30 s. A deliberate reboot now saves first
  when something changed (`cfg-persist flush`, called by `reboot-tracker.sh intent`).

### Changed
- **3.0.1-rc10:**
  - **Anti-flicker:** the default choice is "Camera default", and the page and `tc100_rtsp.log` say what it is
    (`POWER_HZ_BASE`; 50 Hz on IPCAM2, whose tuning file already uses a 281-line exposure step). It was
    labelled "Off", which it never was.
  - **Day / night:** a manual Day / Night choice (`daynight=3`) that keeps the automatic switching off is now
    said at boot (console, syslog) and by the service health ("manual day/night mode") instead of nothing.
  - **3D noise reduction stays off** (R9-01: 25 to 34 % less noise, but 5.6 MB of RAM and 1.6 MB of CMA left;
    the owner keeps the RAM). `ak39_vi.nr3d=1` remains available; CI no longer builds its card test kernel.

### Added
- **3.0.1-rc9: the parts of the SoC still unused, each off by default until checked on a camera** (test queue
  R9-01 to R9-04 in `docs/linux-port/test-queue.md`):
  - **3D noise reduction** (kernel, `ak39_vi.nr3d=1`): the ISP's 6.2 MB reference frame is reserved once at boot
    instead of being asked for at every video start, where it never found room. A card test kernel built by CI
    (`tc100-linux66-nr3d-test`) carries `nr3d=1` and a 24 MiB CMA area in its own command line.
  - **Anti-flicker** (Settings, Picture: Off / 50 Hz / 60 Hz, `POWER_HZ`): the ISP's auto exposure keeps
    exposures at whole lamp pulses (`exp_step` of `AK_ISP_SET_AE`). Applied whatever live tuning is.
  - **Day / night from the ISP exposure:** thresholds of the `ae` source from the night measured on IPCAM2 (night
    above 15000, day below 3000; were 4000 / 1000), and a calibration line every 5 minutes in
    `/tmp/logs/daynight.log`. The default source stays the picture luminance.
  - **Encoder:** the optional calls of the vendor library are listed once in `tc100_rtsp.log` (looked up, never
    called), for the smart mode.

### Fixed
- **Logs kept across reboots stopped after the 8th boot** (3.0.1-rc8, F-05 on IPCAM2): the boot counter `0008` was
  read as octal by ash (`arithmetic syntax error`), so no `boot-NNNN` folder was made at boots 8, 9, 18, 19 ... The
  leading zeros are stripped before the count.
- **`amixer -c 0` failed on rc7** (speaker volume, microphone level at start and from the UI did nothing): the user
  space ALSA tree lacked `cards/aliases.conf`, which `alsa.conf` includes (the slim base drops `cards/`). Its working
  part, the four includes that define `sysdefault`, `dmix` and `dsnoop`, is written into `ext/share/alsa/cards/`.
- **Front LEDs, IR LED, speaker amplifier and reset button lost to the Ethernet pads** (3.0.1-rc7, LED-01): the ISP
  start ORed the OpenIPC 4.4 sharepin values, which mux the RMII pads 10 11 13 14 15 19 20 23 24 47, into SYSCTRL.
  Only the sensor clock pad and I2C are set now.
- **`tc100_rtsp.log` grew without limit in RAM** (a STAT line every 5 s, about 2.6 MB a day): rotated at 256 KB
  (`RTSP_LOGFILE`, `RTSP_LOGMAX`).

### Changed
- **3.0.1-rc9: the encoder pool is 9600K by default** (`ak39_venc.pool`, kernel patch 0015; R8-02 on IPCAM2: the
  encoders use 8866880 bytes at most in H.265 and H.264, MemAvailable 22 MB instead of 19). `ak39_venc.pool=12M`
  takes the whole area as before. The 3D-NR reference frame is no longer tried at each video start (two failed CMA
  allocations and a warning in dmesg every time).
- **3.0.1-rc8: the rc7 switches that passed on IPCAM2 are the defaults** (no new feature; checks R8-01 in
  `docs/linux-port/test-queue.md`):
  - **Kernel:** 3 capture buffers (`ak39_vi.slots`, P-02: +3.5 MB of RAM, no dropped frames at 15 and 25 fps;
    `ak39_vi.slots=4` = before).
  - **Video server:** the clock drawn by the ISP OSD (HW-07, about 2 % of a core; `RTSP_ISPOSD=0` = CPU) and the
    privacy masks by the ISP (HW-04; `RTSP_ISPMASK=0` = CPU). Both fall back to the CPU by themselves on a refusal.
  - **MQTT:** a broker that refuses the login (CONNACK 4 / 5) shows as "MQTT: login refused" in the web UI instead of
    a plain "fail" (`mqtt_refused` in the status JSON).
  - **HW-02 test 2 ready (R8-02):** CI also builds a card-only test kernel with `ak39_venc.pool=9600K` in its own
    command line (artifact `tc100-linux66-hw02-pool9600k`: no U-Boot prompt, nothing written to the flash). With a
    smaller pool `tc100_rtsp` leaves out the 3.4 MB start-of-pool guard by itself (`RTSP_POOLPAD` still forces one);
    the default 12 MiB pool is unchanged. Kept as the default in rc9 if it passes, dropped otherwise.
  - Kept opt-in after the rc7 measurements: `RTSP_UDPSG` (fine, no gain), `RTSP_UDPMMSG` (stutters in VLC),
    `otg_hs.fifo32` and `rtl8xxxu.dma_aggregation` (no gain), `RTSP_FRAMECOPY=0`.
- **3.0.1-rc7** (camera checks P-01..P-09, S-01, W-01 and the rc7 plan in `docs/linux-port/test-queue.md`):
  - **Kernel:** IP multicast (ONVIF discovery), and `ak39_vi.slots` (opt-in 3 capture buffers, about 3.4 MB of CMA).
  - **User space squashfs:** 128 KiB blocks, half the decompression per page.
  - **Video server:** RTP without payload copies (`RTSP_UDPSG=1`, opt-in), 384 KB client queues with a partial
    burst for late joiners, live MP4 built into the send buffer, `RTSP_VBR`.
  - **Web:** `statusline.cgi` (a fifth of the shell to parse per poll), one stylesheet for the main page.
  - **Tools and CI:** `scripts/perf-baseline.sh`; the Buildroot base cached in CI.
- **Remote shells under Services** (`[svc]`): SSH (`ssh-server`, dropbear) on by default, telnet (`telnet-server`) off
  by default; the always-on telnetd of the base image is gone (`v3/S50telnet-linux66`, only a fallback without
  dropbear). The boot follows the Services "Boot" toggle; an upgraded camera that never chose keeps SSH on. The
  rescue telnet while the web UI is down is unchanged.
- **The housekeeper has a restarter** (`housekeeper.sh supervise`): a small `service-watchdog.sh` process restarts the
  loop if it dies (no reboot, same back-off as the other services).
- **Optimisation pass for the AK3918** (commits `[opt] ...`; camera checks O-01..O-05 in `docs/linux-port/test-queue.md`):
  - Kernel config about 520 KB lighter in RAM and squashfs fragment cache 1 block (about 1 MB less in flash mode);
    initramfs about 0.45 MB smaller; `tc100_rtsp` and `libakuio.so` stripped (both live in /tmp).
  - The video server reads each encoder frame once from uncached memory instead of 4 to 6 times
    (`RTSP_FRAMECOPY=0` restores the old path), with less per-frame work and client queues that shrink after a
    congestion (`RTSP_QTRIM=0`).
  - Shell side: dashinfo cached, fewer requests at page load, fork-free day/night daemon wait, the network check
    every 3 minutes while the gateway answers, crond only with a crontab, a single boot.conf parse.
  - One resident housekeeper loop (`scripts/housekeeper.sh`) instead of six shell processes: web guard, network guard
    and SD panel checks, the RTSP and MQTT service watchdogs, the health snapshot and log persistence run as its jobs
    (own periods, a slow job never holds up the others). `HOUSEKEEPER=0` in boot.conf restores the separate daemons.
  - RAM image (initramfs, never reclaimed) from about 4.45 MB to 2.38 MB: the ALSA tools and data, libasound,
    dropbear and the libraries only they need moved to `ext/` of the user space (flash squashfs or card tree, read
    on demand), links left in their old places; busybox 290 -> 192 applets (`wget`, `nslookup`, `traceroute`,
    `telnet` client gone: use `curl`), alsa-lib PCM + mixer only, hostapd / wpa_supplicant / dropbear trimmed
    (camera checks B-01, B-02, O-06).

### Fixed
- **Web UI pass** (HTML/CSS/JS only, commits `[webui] ...`; camera checks: UI-22 in `docs/linux-port/test-queue.md`):
  Settings orientation could not be saved (field taken for an IP address), negative sound threshold refused,
  "Install & reboot" threw before posting, Home Assistant badge stuck on "Checking...", input bounds aligned on the CGIs,
  Wi-Fi password checked before sending; config editor turned a literal `\n` into a line break and failed on tabs;
  restore / import could send an empty CSRF token right after a page load; recordings with a space in the name did not
  play; live video kept streaming after leaving the Live view; error states, confirmations for destructive actions,
  labels and keyboard use, 390 px layout and missing French strings across the pages.

### Added
- **Live video in the browser** (Video / Snapshots switch on the live view): the camera's H.264 stream (sub-stream by default) as fragmented MP4
  through `live.cgi` and Media Source Extensions, no re-encoding, two viewers at most, snapshots as the fallback. Waiting for a camera run
  (`docs/linux-port/README.md`, tc100_rtsp part).
- **Five improvements, waiting for a camera run** (tests: `tests/test_feat30.py`, `src/tc100rtsp/test_util.c`):
  - Day / night can decide from the ISP exposure instead of the picture luminance (`DAYNIGHT_SOURCE=luma|ae|isp` in
    `config/daynight.conf`, Settings -> Day/night with a live reading, hold times: night after 10 s, day after 60 s).
    Default stays `luma`.
  - Frame rate select on Settings -> Streams & audio: 10, 12, 15 (default), 20 or 25, one rate for both streams
    (`rtspserver.conf` `[0] fps`, passed as `-f` by `rtsp-launch.sh`; anything else means 15).
  - Optional lower frame rate when nothing moves: `IDLE_FPS` (0 = off, default) and `IDLE_AFTER` in `boot.conf`;
    needs motion detection; not applied while recording continuously.
  - Logs kept across reboots: `scripts/log-persist.sh` copies dmesg, the syslog and the service logs to
    `/mnt/sd/logs/boot-NNNN` every 10 minutes and before a deliberate reboot (last 5 boots, about 2 MB each,
    `LOG_PERSIST=0` turns it off); the Logs page lists and downloads them (`cgi-bin/savedlogs.cgi`).
  - Config import (`conf-import.cgi`) takes `IDLE_FPS` (0-24), `IDLE_AFTER` (1-3600 s), `LOG_PERSIST` (0/1) and
    `LOG_PERSIST_MIN` (1-1440); a value out of range rejects the whole file, as for the other keys.
  - Memory Guard defaults: warn 6144 KB and critical 3072 KB (were 8192 / 4096, next to the normal 10.8 MB
    MemAvailable); the warn stage no longer stops `auto-night-detection`. Cameras holding exactly the old values are
    moved when the service starts.

- **More work done by the hardware, waiting for a camera run** ([test queue](docs/linux-port/test-queue.md)):
  sharpness and exposure cap on the Image page again, applied by the ISP; privacy masks (`RTSP_ISPMASK=1`) and the
  clock (`RTSP_ISPOSD=1`, kernel patch 0014: ISP OSD ioctls) by the ISP instead of the CPU; 3.4 MB less of the encoder
  pool with direct capture, and the pool from a CMA area whose size `ak39_venc.pool=` sets (patch 0015, the rest goes
  back to the kernel); Wi-Fi USB FIFO in 32-bit words (`otg_hs.fifo32=1`, patch 0013); the exposure state in
  `/tmp/cam_ae` for a future day / night decision. The applied values show under the Image form again.
- **15 fps for real, about 45 points less CPU** (measured on a TC100: user CPU 53 % -> 8 %, frames 9.5 -> 15 per
  second, same bit rate): the encoder reads the capture buffer itself (no 3 MB copy per frame), the white balance
  is steered in the ISP (no table over the colours), the 640x360 sub picture comes from the ISP's second output,
  and the configured frame rate is kept. Each part falls back to the previous way on its own; switches in
  `config/rtsp.env`: `RTSP_DIRECT=0`, `RTSP_ISPAWB=0`, `RTSP_HWSUB=0`, `RTSP_CACHED=0`.
- No more out-of-memory kills with 10 MB free: the kernel's page blocks are 512 KB instead of 4 MB
  (`CONFIG_ARCH_FORCE_MAX_ORDER=7`). With 4 MB blocks the 47 MB of RAM had only 16 of them, and the reserve for
  high-order atomic allocations (the Wi-Fi's receive buffers) took one or two whole blocks, up to 8 MB: a new
  process (16 KB page table) could not be created although 9.7 MB were free (seen 84 s after a start). Measured: 1 MB reserve, no failure.
- 2 MiB more RAM for the system: the guard zones around the encoder pool are gone (they never caught a stray write;
  the old memory corruption was the 640 MHz clock).
- Direct capture takes each buffer's physical address from the capture driver (`AK39_VI_G_PHYS`); the RAM search
  through `/dev/mem` stays only for older kernels.
- Hue (Image page) and the night black and white are done by the ISP too: hue turns every colour sector of
  `AK_ISP_SET_HUE` (measured +27 degrees for +30 asked), black and white sets the ISP colour gain to 0 instead
  of clearing 1 MB of chroma per frame. No table over the picture is left; `RTSP_ISPTUNE=0` brings them back.
- Live image tuning (Image page: brightness, contrast, saturation) is done by the ISP (`AK_ISP_SET_YUV_EFFECT`,
  on top of the tuning file's values) instead of a table over every byte: a camera with tuning on stayed at
  15 fps instead of dropping below 6 (and 95 % CPU). Hue still uses a table (cached buffers then).
  `RTSP_ISPTUNE=0` keeps the tables.
- Uncached capture buffers with direct capture, and the sensor set to the stream rate (15 fps instead of 25) once
  the video runs: the kernel no longer invalidates 3.4 MB of cache line by line for each of 25 frames a second.
  Measured on a TC100 at 15 fps: CPU idle 35 % -> 68 % (system 50 % -> 19 %). `RTSP_CACHED=1`,
  `RTSP_SENSOR_FPS=0` bring the old behaviour back.
- The kernel programs the ISP sub channel by default (`ak39_vi.sub_channel=0` turns it off): no U-Boot change.
- **Sound in the recordings**: a G.711 A-law track next to the video in each MP4 (`REC_AUDIO`, on by default).
- **Listen live** from the browser again (`audio_stream.cgi`, fed by tc100_rtsp, at most 3 listeners).
- **Two-way audio path implemented** through the RTSP stream (ONVIF backchannel, go2rtc / Home Assistant / Frigate
  microphone button), password required, one talker at a time; Settings → Video → Two-way audio (`RTSP_LITE_TALK`).
  End-to-end qualification on the Linux 6.6 camera remains open in test-queue P4 / UI-13.
- tc100_rtsp opens `libmpi_venc_ex.so`, else the camera's own `libmpi_venc.so`, and logs which.
- `make test_rtsp`: tc100_rtsp built for the host, with tests of the audio track, backchannel and listeners.

### Changed
- **`main` holds 3.0 only.** The 2.x firmware moved to the branch `2.x`: its boot script, lighttpd and its
  configurations, the vendor RTSP server and `libtc100fix`, the 2.x flash install and update tools (`src/flash`,
  `src/release`, `flash-*.sh`, `fw-update.sh`...), the CPU scaler, the old PTT players, the OpenIPC 4.4 kit and their
  tests (about 150 files).
- **No proprietary file in the repository**: the RTL8188FU firmware is downloaded by the kernel build from
  linux-firmware (pinned tag and checksum); the encoder API library (`libmpi_venc`) and the sensor tuning file come
  from the camera at install, like the other vendor libraries.
- The 3.0 versions became the only ones: `controlscripts/rtsp-h26x`, `bin/setconf`, `www/cgi-bin/update.cgi` and
  `flashinstall.cgi`; the wizard, push-to-talk and the speaker test have no 2.x path left.
- `config/boot.conf.dist`: about 60 settings nothing reads any more removed (lite RTSP server, low-CPU overrides,
  CPU scaler, motion schedule, storage cleanup, print levels...); `WEB_MODE=http` by default.
- README rewritten for 3.0.

### Fixed
- Install to flash on a camera that already ran 3.0 from its flash kept the card's settings instead of its own:
  the settings in the flash are now kept (a first install still takes the card's; `tc100-3/settings-from-card`
  forces them).
- The local-network filter (`libnetacl.so`, built for uClibc) was preloaded into musl programs too (telnet, rescue
  telnet): now only into programs of the uClibc runtime.
- The setup wizard's French text for the 3.0 steps (password, one-click install).
- Settings → System → "Run the wizard again" now also clears the 3.0 marker.
- The Services page and the RTSP control script agree on the pid file of `tc100_rtsp`.
- The self-test checks the picture of `tc100_rtsp` instead of the removed software streamer.

## [3.0.1-rc1] — 2026-10-26 (not yet run on a camera)

### Added
- **Built from git, installable by anyone**: CI makes `tc100-<version>-sd.zip` and `tc100-<version>-update.tar`
  with free files only. On first start the stock (or 2.x) firmware runs the card's hook: it checks the camera,
  saves the whole flash to the card, copies the camera's own vendor libraries, settings and Wi-Fi, and adds the
  3.0 start commands to U-Boot (stock start kept as fallback). Trial mode from the card, then **one-click install
  to flash** from the setup wizard or Settings; web updates write the flash; `restore-stock.sh` goes back.
  New flash partition `vendor` (1 MiB) for the camera's libraries. Details: `docs/linux-port/install-3.0.md`.
- **Web login** on 3.0 (busybox httpd, root + camera password); the 3.0 wizard sets the password.
- **RTSP sub-stream** 640x360 (`video1_unicast`, `ch1`, `sub`), **recording** inside tc100_rtsp to fragmented MP4
  with a JPEG thumbnail per file (no ffmpeg), sound level, motion zones and on/off.
- Every page on 3.0: speaker and push-to-talk through ALSA, Telegram and update check (curl), Wi-Fi rescue access
  point (hostapd), reset button polling, IR-cut pulse, auto day/night with luminance thresholds, ONVIF over HTTP,
  SD panel, a single RTSP restarter, settings deletions kept by `cfg-persist` and a "Settings not saved" badge.
  What the hardware cannot do is hidden on 3.0 with a note.

### Changed
- Wi-Fi changes from the web page and the wizard are written where the boot reads them and used at once.
- One flash writer (`flashw`, now with `-m MD5` and `-b DIR`); `flash-code.sh` refuses the 6.6 layout.
- LF line endings in every checkout (`.gitattributes`).

### Fixed
- Automatic day / night no longer stays stuck in NIGHT: its own switch used the manual-override path; it now keeps
  the automatic mode (`NIGHT_KEEP_AUTO=1`) and its loop starts no process (2026-10-25).
- Fewer processes in the background services (cached `timeout` probe, watchdogs and `cfg-persist` without forks);
  the MQTT bridge launcher no longer holds the console.

### Documentation
- `docs/linux-port/README.md` brought up to date with the flash install (status, memory map, flash layout,
  10-patch series, encoder progress, open items); README: what 3.0 really serves today (one RTSP stream, no
  sub-stream yet; H.264 / H.265 through the vendor encoder libraries on the free driver).

## [3.0.0] — 2026-10-24

The same firmware on Linux 6.6 instead of the vendor 3.4 kernel, running from the SPI flash with the SD card
optional. The 2.x firmware is unchanged and stays available. Details: [docs/linux-port](docs/linux-port/README.md).

### Added
- **Linux 6.6 port** of the AK3918EV300 as a 10-patch series on `v6.6` (`patches/kernel-6.6/series`), built by CI:
  machine, interrupts, timer, console, L2 buffer engine, SD card, USB host, Wi-Fi RTL8188FU (mainline `rtl8xxxu`),
  GPIO, I2C, watchdog, audio (`ak39_codec`, `ak_pcm`), V4L2 video for the JX-F23 (`ak39_vi` + the ISP core), encoder
  access (`ak39_venc`), SPI controller and NOR partitions (`spi-ak39`).
- **Hardware encoder on the free kernel**: `ak39_venc` + `libakuio` (free replacement of the vendor library) let the
  vendor encoder control libraries make H.264 and H.265; `src/jpegenc` makes JPEG on the hardware core with free code.
- **`tc100_rtsp`** (`src/tc100rtsp`): RTSP server for the main 1080p stream, H.265 (RFC 7798) or H.264 (RFC 6184),
  RTP over TCP or UDP, Digest/Basic login with the camera password, optional G.711 A-law audio, web UI pictures and
  the light level from the hardware JPEG engine, grey-world white balance, black and white, and, burned in before the
  encoder: image tuning (brightness, contrast, saturation, hue; `ISP_TUNE=1`), up to 4 privacy masks and the OSD clock.
- **Runs from flash**: kernel, xz initramfs and a 3.2 MiB xz squashfs user space (`v3/linux66-sd/build-slim-stack.sh`)
  in the SPI flash; settings in two alternating 36 KiB slots (`cfga` / `cfgb`, `cfg-persist`); guarded writer
  `flashw` (allow-list, read-back check). U-Boot, `boot` and `mac` are never written. An SD card with
  `tc100test/c66.img` boots first (development and the way back).
- `v3/`: 6.6 boot script, initramfs builder, autorun, self-test (`selftest66.sh`), glue for the 2.x web UI
  (`rtsp-h26x` and `setconf` shims, `rtsp-launch.sh`, `sdinfo-sd.sh`).
- Web UI on 6.6: flash layout and usage on the dashboard, MQTT with Home Assistant discovery (more entities, LED and
  telemetry from the 6.6 sysfs), day / night with thresholds, motion detection, `ntpd` clock, services ticked in the
  UI started at boot.
- Study tools: H.265 command list generator (`src/h265enc`, 40 recorded frames reproduced offline), `venctrace`,
  `venctest`, `AK39_VI_G_PHYS` ioctl (physical address of a capture buffer).
- OpenIPC SD boot kit (`contrib/openipc_sd_kit/`, Linux 4.4, historical) and a first Thingino board port
  (`thingino_port/`).

### Changed
- Core PLL at 480 MHz (ASIC 120 MHz, the stock 3.4 setting): at 640 MHz long H.265 runs crashed.
- Memory: encoder pool 12 MiB with 1 MiB guard zones, CMA 18 MiB from the command line, 3D-NR off (its reference
  frame does not fit), OOM watermarks lowered so small daemons are not killed with memory still free.

### Fixed
- Audio: the delayed capture start is cancelled on stop / close (NULL pointer oops when a stream ended within 300 ms).
- Flash mode without a card: the ISP tuning file is shipped in the squashfs (no video otherwise).
- MQTT discovery refresh; health payload retained.

### Not available on 3.0 yet
- RTSP sub-stream, sharpness and the other ISP-daemon settings, resolution / frame rate settings (fixed 1080p,
  15 fps), speaker and two-way audio (not tested on 6.6), one-click flash installer.

---

## [2.1.9] — 2026-10-18

A lighter RTSP server, sound both ways, motion zones.

### Added
- **Lite RTSP server** (`src/tc100fix/rtsp.c`, inside the video process). It sends the frames the SoC encoders already produce, without decoding or re-encoding them, and does not change the vendor server.
  - **Settings → Video → RTSP server**:
    - *Original* (live555) or *Lite* on the RTSP port (`RTSP_SERVER=lite`). The addresses (`/video0`, `/video0_unicast`, `/video1`…) and the password stay the same, so recorders see no difference.
    - The vendor server keeps running for the encoders, on `RTSP_VENDOR_PORT` (8555), with no client.
    - If the lite server has not opened the port 30 s after a start, the vendor server takes it back until the next reboot.
  - **What it sends**:
    - H.265/H.264 video and the G.711 sound (trackID=1), with both timestamps on the same clock.
    - RTP over the RTSP TCP connection (UDP is refused, and clients fall back to TCP).
    - RTCP sender reports.
    - HTTP Digest authentication: the main account, plus `RTSP_LITE_USER`/`RTSP_LITE_PASS` as a second account.
  - **Fast start**: the frames since the last keyframe are kept (`RTSP_LITE_FASTSTART=1`). A new client gets a picture in about 1 s instead of waiting for the next keyframe.
  - **Slow clients**: a client that cannot keep up skips to the next keyframe. The others are not slowed down.
  - **Measured on a TC100** with Frigate as the only client:
    - the vendor server's RTSP thread went from 15.4 % to 1.8 % CPU, and the lite server uses 6–7 %;
    - 0 decode errors, 16 fps, 25 audio frames per second.
- **Two-way audio path implemented** (`RTSP_LITE_TALK=1`, lite server). A client that asks for the ONVIF backchannel gets a send-only audio track; go2rtc requests it. End-to-end microphone-to-speaker operation on Linux 6.6 still needs camera qualification (test-queue P4 / UI-13).
  - The G.711 it sends is played on the speaker through `libplat_ao`, opened only while someone talks.
  - The volume is the push-to-talk volume, one talker at a time.
- **Motion zones** (Settings → Detection): up to 4 areas that the camera's own motion detection ignores (MQTT event, picture on motion).
  - The cells of the SoC detector grid (32×24) inside a zone get sensitivity 1, which the library treats as "never" (`src/tc100fix/md.c`).
  - The zones are applied when the detector starts or restarts. Frigate keeps its own zones.
- **Secondary stream on/off** in the same card (`RTSP_SUBSTREAM`).
- Home Assistant diagnostics:
  - *RTSP Clients* and *RTSP Skipped Frames* of the lite server;
  - *Last Restart Cause* (requested / unexpected);
  - *Unexpected Restarts (history)*;
  - an *Unexpected Restart* problem sensor, which turns on after a restart nobody asked for (hardware watchdog, power loss, crash). An automation can notify on it.
- **Snapshots without a helper program.** The video server already encodes one JPEG a second. libtc100fix now keeps the last one in `/tmp/snapshot.jpg`, and `currentpic.cgi` serves it directly while it is under 3 s old. The web page and Home Assistant get the picture at once, without starting `getimage` for each request. `getimage` remains the fallback.

### Changed
- **Clean microphone without sound detection.**
  - The vendor echo canceller and noise gate are now off whenever the sound is served, not only with sound detection. They cost about 4 % CPU and silenced everything below speech level.
  - `RTSP_AEC=1` keeps them.
- **Health snapshot every 5 minutes** instead of every minute (`HEALTH_SNAPSHOT_INTERVAL_SECONDS=300`). Each run probes about 15 services. The Diagnostics page and `health.cgi` follow the new cadence.
- **Less memory.** The reset button is watched by `tc100-button`, a small C program in the code zone (`src/button`). It is one blocked process instead of a shell loop with a `dd | od` pipeline, which held four processes and about 230 KB. The rules are the same, and `scripts/button-watch.sh` stays as the fallback.
- **Faster web requests.** `action.cgi` keeps its checks and helpers, and its 89 commands moved to `scripts/action.d/<group>.sh` (video, stream, audio, storage, detection, hardware, system, network, integrations, setup, logs). A request reads only its group's file: the shell parsed the whole 115 KB file on each request, about 0.3 s on the camera. The commands themselves are unchanged.
- **The camera's own motion detection is off by default** (`mdenabled=0` in `rtspserver.conf.dist`): Frigate does the detection. It saves the detector's work in the video process. Turn it on in Services when its MQTT events or pictures on motion are used. Cameras already set up keep their setting.
- `NR3D_STRENGTH` (test, `isp_tune.conf`): scales the 3D noise-reduction strengths, mapped on the camera's 112-byte sets. Not in the web page yet.

### Security
- **Local network only by default** (`NET_LAN_ONLY=1`). Connections from outside the private networks (10/8, 172.16/12, 192.168/16, link-local, 100.64/10 for Tailscale) are closed at once by the web server, telnet, FTP and both RTSP servers. A port forwarded by the router by mistake no longer reaches the password prompt.
  - The kernel has no packet filter, so the check is a small library on `accept()` (`src/netacl`): `lib/libnetacl.so` for lighttpd, telnetd and ftpd, and the same code is built into `libtc100fix` for the video process.
  - `NET_ALLOW_EXTRA` adds networks (a VPN).
  - An empty or unreadable list, or a missing library, means no filter. If lighttpd does not come up with the filter, it is started again without it.
- **RTSP**: the original server behind the lite one listens on 127.0.0.1 only (`RTSP_VENDOR_LOCAL=1`). The lite server refuses an address outside the local network for 15 min after 5 wrong passwords. The local network is never refused.
- **Telnet and FTP** started from the web page stop by themselves after 15 min (`REMOTE_SHELL_TIMEOUT_MIN`). FTP is no longer started at boot by default.
- **Emergency telnet (port 9527)**: only when the web interface is not up 2 min after a boot (`EMERGENCY_TELNET=auto`), instead of 60 s at every boot.

### Removed
- Features unused with Frigate, or that need internet, while the camera stays offline:
  - the old recorder (`controlscripts/recording`, `bin/ffmpeg-min-recorder`), replaced by the local backup recording;
  - timelapse;
  - motion mail and motion snapshots (`sendPictureMail.sh`, `motion-mail`, `motion-snapshot`);
  - ONVIF event push (`onvif-notify.sh`). The ONVIF service itself stays;
  - `audio_stream.cgi`, which did not work. The lite RTSP server carries the sound.

  Telegram stays in the code, off and hidden in flash mode.

### Fixed
- **SD card format interrupted by a restart.** A code update rebooted a camera while it was formatting its card: the new partition table was written, but there was no file system, and the card then only showed as "no readable file system".
  - Code updates are now refused while a format runs.
  - A format that did not finish is remembered (`/mnt/config/sd-format.pending`). The card is then shown as *formatting did not finish* and the question is asked again.
- The frame tap of the local recording and of the lite server could take the JPEG snapshot encoder for the main stream. Both encoders have the same size, and one JPEG a second ended up as broken video. Only frames with an H.264/H.265 start code are used now.

---

## [2.1.8] — 2026-10-18

### Added
- **SD card from flash** (`scripts/sd-card.sh`, checked every minute by `web-guard.sh`):
  - a card put in is recognised: firmware/install kit (boot files: never mounted, since the vendor boot would start from it), card with files, empty card, card without a readable file system, or card with errors;
  - a usable card (FAT32/exFAT, no boot files, no card errors in the kernel log) is mounted on `/mnt/sd` automatically (`SD_AUTOMOUNT=1`), ready for the local backup recording; a card taken out is released;
  - the web page asks once per card: **"SD card inserted: what do you want to do?"** — set up recording, format the card, or leave it as it is (the answer is kept per card in the persistent config);
  - **formatting from the camera**, only when it runs from flash (never the card it boots from): recording paused and card released, one FAT32 partition from 4 MB (erase-block aligned), label TC100, then mounted again. Refused for a card that reports errors. Runs in the background; the page follows it.
  - Settings → Recording shows the card and its state, with "Mount the card" and "Format or set up…".

---

## [2.1.7] — 2026-10-18

Flash space.

### Changed
- **Code zone 487 KB → about 405 KB of its 640 KB.** Packages and system images are now built from a shrunk copy of the code (`src/flash/minify.sh`, called by `stage-tc100.sh`): comments and indentation removed from the shell scripts and CGIs by `shfmt -mn` (a real shell parser, so here-documents and strings are untouched), web scripts and stylesheets minified by `esbuild` (checked with `node --check`). The repository stays the readable source; without the tools nothing changes; `MINIFY=0` turns it off.
- Shell scripts are only minified when the camera's own shell is available to check them (`CAMERA_SH`, the vendor busybox 1.24.1 ash run with qemu), and a file it refuses keeps its source. A first build checked with a newer busybox booted a test camera without network: the old ash misparsed the minified `autorun.sh` where its 8 KB read buffer ended inside `;then`. The camera rolled back to its built-in code by itself (no confirmation within 5 min), as designed. A test now parses every script with the vendor ash when `TC100_ROOTFS` points to an extracted rootfs.
- Removed from the camera: the icon font's `.eot`, `.ttf` and `.svg` copies (only the WOFF is used by current browsers) and the host-side Python helper that was copied with the scripts.

---

## [2.1.6] — 2026-10-18

Hardware features that cost no CPU.

### Added
- **Privacy masks** (Settings → Image): drag up to 4 rectangles on the camera picture. The ISP paints them (black, grey or white) before encoding, so they are gone from both streams, the snapshots, the recordings and what Frigate analyses, at no CPU cost (`ak_vpss_mask_set_area`, struct checked against the camera's library). Stored as `MASK1..MASK4=x1,y1,x2,y2` in percent in `isp_tune.conf`, set again if a day/night ISP reload drops them. Saving a mask switches live tuning on. Checked on a camera: the masked area is exactly where it was drawn on the 1080p snapshot. (The SDK's "mosaic" type left the area black, so it is not offered.)
- **Wi-Fi rescue access point from flash.** The flash `/usr` has no vendor `hostapd`, so the rescue access point (`WIFI_RESCUE`) could not start there. The code package now carries `hostapd-rtw`, built from Realtek's hostapd 0.8.x_rtw source for the RTL8188FU's `rtl871xdrv` interface (`src/hostapd`, WPA2-PSK only, no WPS/EAP/RADIUS, 190 KB). Checked on a camera: access point up in Master mode on `wlan1` while the station link kept working, then stopped.

### Fixed
- The rescue access point's DHCP server kept running after the access point stopped (busybox `udhcpd` did not write its pidfile): it now runs in the foreground of a background job whose PID is recorded.
- The image-tuning status of the web page and MQTT is removed when tuning is switched off, instead of showing the last values.

### Notes
- WDR (wide dynamic range) is already on: the sensor's ISP file runs it in gain-linked mode for 8 of its 9 gain levels (read on a camera; the status file now reports `WDR_MODE/WDR_MANUAL/WDR_LINK`). Nothing to switch on.
- Wi-Fi transmit power cannot be lowered at run time with this driver build (`tx_power_offset` and `tx_gain_offset` are accepted but change nothing measurable); a camera too close to its access point is better moved by a couple of metres.

---

## [2.1.5] — 2026-10-18

Reliability.

### Added
- **Network guard** (`scripts/net-guard.sh`, checked every minute by `web-guard.sh`): when the default gateway has not answered for `NET_GUARD_MIN` minutes (15) while the rest of the system runs, the camera reboots. The hardware watchdog does not catch that case (its feeder keeps running): a test camera stayed off the network for over 20 minutes until it was unplugged. If the reboot itself hangs, the watchdog feeder is stopped after 2 min so the hardware resets the camera. After such a reboot the next limit doubles (15 → 30 → 60 → 120 min) until the network has been back for 10 min, so a router switched off for the night costs a few reboots. Never while the Wi-Fi rescue access point is up. `NET_GUARD=0` turns it off.
- **Build identity in code packages**: the header now carries the build date and the git commit (`flash-code.sh info`). Settings → Firmware update shows them for the installed code and for an uploaded package, and warns when a package has the same version as the installed code but another build (an older file with the same name was nearly installed). Older packages and the `/usr` copy of `flash-code.sh` still read the new header.

### Fixed
- **Remote syslog got everything.** BusyBox `syslogd -R` sends every message to the remote host before its own filters (they only apply to the local file), so the remote server also received kernel and daemon info/debug lines, and bursts line by line. A small forwarder (`tc100-logfwd`, 10 KB, `src/logfwd`) now follows the filtered local log instead: notice and above plus logins; the same message (numbers ignored) at most once a minute with a "repeated N times" line after; at most 60 lines a minute. It ships in the code package; without it (older system image) the camera falls back to `syslogd -R`.

---

## [2.1.4] — 2026-10-18

### Fixed
- **Day/night flapping at dawn and dusk.** The infrared lights feed back into the light measure (IR on: bright enough for day; IR off: dark enough for night), so a camera switched 4 times in 50 s at dawn. Each switch drops frames (`ak_vi_get_frame … get frame failed`, kernel `>50, sjf`, `set td ok`), changes the whole picture (seen as motion by Frigate) and sent a burst of error lines to the remote syslog. The automatic switch now waits until the ISP has asked for the new mode for `RTSP_DAYNIGHT_HOLD_S` (10 s) and happens at most every `RTSP_DAYNIGHT_DWELL_S` (120 s); 0 = vendor behaviour. Simulated: 3 minutes of flapping → 3 switches instead of ~12; a 3-second flash at night no longer switches.

### Changed
- A code package can now update the RTSP server fixes (`libtc100fix.so` in the code zone, preferred by `rtsp-h26x` over the copy in `/usr`): no system package needed for them.

---

## [2.1.3] — 2026-10-17

### Changed
- **Vendor libraries log errors only** (`VENDOR_PRINT_LEVEL` now defaults to 1 instead of the vendor's 3). At 3 the encoder library writes every slow frame (`>>> encode frame type=0 … time=…ms`, `group_type=…`) at *emergency* priority: with remote syslog on, a NAS received bursts of "emergency" events and sent an alert for each. Checked on a camera: after a stream start only the vendor's error lines remain. Set 3 in boot.conf to get the vendor behaviour back.

---

## [2.1.2] — 2026-10-16

What the logs of two cameras showed over a day (details: docs/known-issues.md, "Reading the camera logs").

### Fixed
- **Time zone**: `timezone.conf` was read whole, comments included (a camera on the template got that as its `TZ`), and only the RTSP server used it, so kernel and vendor lines in one log were hours apart and cron ran on UTC. The first non-comment line is used, checked, and exported to every program from the start of `autorun.sh`; klogd is restarted with it so kernel lines carry the same clock. The template now shows POSIX strings (`CET-1CEST,M3.5.0,M10.5.0/3` for Paris; `UTC+1` meant one hour *behind* UTC).
- False boot warnings from flash: "/mnt has less than 4 MB free", "Self-heal skipped: missing libcurl", "lighttpd.conf rejected by lighttpd".

### Changed
- **Logs page**: syslog lines are classed by the priority they carry, and the vendor drivers' start-up chatter (sensor register dump at "err", encoder start at "emerg", Wi-Fi driver banner, cloud command server not found…) shows as "Vendor" instead of errors: 31–37 "errors" per boot → 0 on a healthy camera, while SD card timeouts and other real faults stay errors.
- **Reboot history**: each heartbeat records the SD card state; an unexpected restart after card errors says "SD card errors (N kernel errors): likely cause". Heartbeat every 5 minutes from flash (15 on an SD card).
- Settings → Network: the time zone field explains the POSIX format.

---

## [2.1.1] — 2026-10-16

### Changed
- **Lighter web requests.** `state.cgi?cmd=statusline` (polled by every open page) runs without subshells on its usual path: about half the time per request on the camera (0.94 → 0.50 s). `func.cgi`, sourced by every CGI, no longer runs `timeout` at each request (the probe is kept in `/tmp` once per boot) and only url-decodes values that need it.
- **HTTPS from flash prefers ChaCha20-Poly1305** (the AK3918 has no AES instructions): serving a page costs about 55 % less CPU and is about twice as fast. Clients that only offer AES-GCM still get it. The certificate was already ECDSA P-256.
- Diagnostics, Logs, Services, Config editor and Recordings get the same page title as the rest; the log tabs are one segmented control; the recordings player follows the dark theme.
- Settings: the page title shows the open section; the search also finds the Wi-Fi and backup cards (loaded on the first search).
- A web code or system update now records its restart as planned in the reboot history, instead of "UNEXPECTED".

---

## [2.1.0] — 2026-10-16

### Changed
- **New web interface layout, after the OpenIPC web interface.** Top bar with the camera name and firmware version, and Dashboard, Live, Recordings, Camera ▾, Services ▾, System ▾. Dark theme by default (light still one click away), one indigo accent.
- **Settings**: a sidebar grouped by use (Image, Video & audio, Events, Network & integrations, System) with a search box that shows every matching card across sections. On a phone it becomes a row of chips. Each section also opens straight from the menus.
- Dashboard and Live switch instantly: the home page is kept aside while other pages are open, not downloaded again.

### Added
- **Dashboard**: CPU, memory, Wi-Fi signal, network out and uptime tiles with small graphs; network in/out and CPU/memory graphs over the last 5 minutes; snapshot, streams, device and storage cards. The graphs are kept in the browser only, and are fed by `dash.cgi` (raw counters from `/proc`, a separate tiny CGI, shell built-ins only, every 5 s while the dashboard is on screen) and `cmd=dashinfo` (once a minute).

---

## [2.0.1] — 2026-10-16

### Added
- **System update from the web page, without SD card or telnet** (flash mode): Settings → Update & backup accepts `tc100-system-<version>.tar` (made by `src/flash/build-flash-kit.sh` next to the install kit). It is unpacked in RAM (the video is paused), checked (same original `/usr`, image md5, squashfs with the files a boot needs, valid code package), then `scripts/usr-update.sh` runs from RAM with the rootfs shell only: it replaces the watchdog feeder, stops every program running from `/usr` (Wi-Fi included), writes `/usr` and reads it back (up to 5 times), writes the code zone, sets up a one-shot boot from flash when an SD card with the firmware hook is in the slot, and reboots. Nothing is written if a program cannot be stopped.
- **SD card health** (`scripts/sd-health.sh`): kernel card/file-system errors, read-only remount, and a write/read-back test after each boot and daily. Shown under the live view ("failing: replace it", "read-only", "errors"), in Home Assistant ("SD Card Problem" now also covers garbled writes, new "SD Card State"), and logged as an event.
- **Rescue access** (`scripts/web-guard.sh`, SD card and flash): when no web port answers, the web server is restarted once, then a rescue telnet opens on port 23; it is closed again once the web interface has been back for two minutes (a telnet started from Services is left alone). An HTTPS → HTTP fallback is shown as an "HTTP" badge in the top bar.

### Changed
- The update work directory on the card is `tc100-update/` instead of `update/`, a name the vendor `service.sh` reserves for reflashing the camera from the card (`update_check.sh`, when `wifitest/` is absent). An existing `update/` holding only our state files is moved at boot.
- The install to flash records the fingerprint of the original `/usr` in the settings partition, so system packages can be matched to it.

---

## [2.0.0] — 2026-10-16

The firmware runs from the camera's flash memory: the SD card becomes optional.

### Added
- **Install to flash from the SD card** (README "Step 3"), in three steps through a `tc100-flash/` folder on the card: the camera copies its original `/usr` to the card (`scripts/flash-install.sh prepare`, read-only for the flash); a computer turns it into `usr.img` + `code.bin` (`src/flash/build-flash-kit.sh`, Linux / macOS / WSL, prebuilt stripped binaries in `src/flash/prebuilt/` so no cross toolchain is needed); the camera installs both at boot before any video service runs, copies the settings, Wi-Fi and an ECDSA certificate into jffs2, reads everything back and does one test boot from flash with the card still in. Every check (partition table, kernel size, empty code area, fingerprint of the original `/usr`, image md5, no process using `/usr`, room in jffs2) refuses without writing anything and reports in `tc100-flash/STATUS.txt`. Also from Settings → Update & backup → *Install to flash* and from the wizard.
- **Setup wizard** rewritten: language and Wi-Fi (kept network as fallback), profile, web access, Frigate and MQTT with Frigate's address, recording on the card, install to flash; all answers validated before anything is written; `wizard.cgi?info`.
- Settings → System → **Password**: one password for web, RTSP, FTP and telnet; characters the writers cannot carry are refused.
- **ONVIF back in the flash image** (`monvifd`, about 94 KB; 312 KB still free in `/usr`). Off by default, started from Tools → Services; the install to flash keeps it on when it was on the SD card. Its health check tries plain HTTP first (the flash curl has no TLS).
- Local recording on **exFAT** cards from flash (`rec-storage.sh`).
- Release: CI also attaches the SD card zip (`tc100-sd-<version>.zip`). Screenshot tool `src/webui/screenshots/shots.py` (canned answers, test pattern) and `docs/screenshots/`.
- README rewritten for 2.0 (possibilities, step-by-step guides, hardware, OpenIPC references); platform notes and the bring-up bug table moved to `docs/known-issues.md`.

### Changed
- Settings → Network Wi-Fi goes through `wifi-txt.sh` like `wifi.txt`: the new network first, the previous ones kept as fallbacks (a wrong password no longer takes the camera off the network).
- `flash-usr.sh` and `flashmode-once.sh` moved from `src/flash/` to `scripts/` (they run on the camera and ship with it).
- `src/flash/stage-tc100.sh`, `build-usr.sh` and `build-code.sh` work on a user's computer (no git checkout or root needed, macOS `md5`).

### Fixed
- Form drafts kept in the browser (`localStorage`, up to 60 min) included password fields (Wi-Fi, Telegram token). Password fields are no longer stored.
- Example addresses and camera names from the test setup were replaced by neutral ones in the documentation and UI placeholders.

---

## [1.8.4] — 2026-10-12

### Added
- `wifi.txt` at the root of the SD card (`SSID=` / `PASSWORD=`): Wi-Fi settings applied at boot by `scripts/wifi-txt.sh` (flashboot.sh from flash — kept in jffs2 —, autorun.sh from the card), password removed from the card afterwards, previous networks (or the vendor `anyka_cfg.ini` network) kept as lower-priority fallbacks. Settings → Wi-Fi from flash now writes `/etc/jffs2/tc100/wpa_supplicant.conf` (it wrote to RAM and was lost at reboot).
- Rescue access point (`scripts/wifi-rescue.sh`) on hold: the vendor hostapd authenticates phones but no data reaches them on this driver, even with the station stopped.
- Local backup recording (`REC_LOCAL=1`, `REC_SEGMENT_SEC`, `REC_RESERVE_MB`, `REC_STREAM`): `src/tc100fix/rec.c` hooks `ak_venc_open` / `ak_venc_request_stream` / `ak_venc_get_stream_ex` in the vendor RTSP server, queues each encoded frame (never blocking the encoder thread: frames are dropped and recording resumes at the next keyframe when the card is too slow) and a low-priority thread writes fragmented MP4 (H.264 `avc1` / H.265 `hvc1`, one fragment a second, new file at the first keyframe after `REC_SEGMENT_SEC` or when the parameter sets change). Refuses RAM and flash filesystems. `scripts/rec-storage.sh` (dir / eject / resume / status). Verified on camera 2: 1080p H.265 and 640×360 H.264 files decode cleanly with ffmpeg, 0 dropped frames; CPU cost measured per thread (writer, mmcqd, writeback): ~4.5 % main stream, ~0.8 % sub-stream.
- Local recording only while the recorder is away (`REC_WHEN=offline`, default): the writer checks `/proc/net/tcp` every 2 s for an established RTSP connection from the recorder (`REC_CLIENT`, by default the host of the Frigate URL) whose data flows (send queue < 256 KB, no retransmission timeout — a client lost on the network stays "established" for minutes); in standby nothing is processed or written: the frame queue (1 MB, ~5 s) is trimmed by whole GOPs and becomes the pre-roll; recording starts `REC_OFFLINE_SEC` (5) after the stream stops flowing and ends `REC_POSTROLL_SEC` after it is back.
- Flash `/usr` replacement, written from Linux without opening the camera (README "Install to flash"): `src/flash/build-usr.sh` (vendor `/usr` minus the cloud app, SD card keeps priority in `service.sh`, `/usr/tc100` HTTP-only binaries, size check) and `scripts/flash-usr.sh` (partition check, write, read-back through `/dev/mtd6`). HTTP-only builds: `src/curl/build.sh` (HTTP/MQTT/RTSP) and `NO_TLS=1 src/lighttpd/build.sh`. camera 2 runs from it since 2026-10-15.
- `src/release/build-sd.sh` builds the content of a new SD card (`dist/tc100-sd-<version>/`, and a zip), with `SD-CARD.txt` (formatting, bringing the settings over) and checks that no reflash file name or live configuration ends up on it. The boot hook `wifitest/wifi_test.sh` (the vendor `service.sh` sees `/mnt/wifitest`, skips the cloud app and runs it; it starts `autorun.sh`) was only on the cameras' cards and is now in the repository: a card made from git alone did not boot the firmware.

### Fixed
- The camera contacted GitHub (`api.github.com`) at every boot to check for a new release, although it is meant to stay off the internet. The check now only runs with `UPDATE_CHECK=1` in boot.conf (default 0); updates are installed from Settings → Firmware update.
- Settings → Firmware update showed nothing on a camera whose update log held control characters (file names made of random bytes from the 2026-10-13 FAT incident): `update.cgi?cmd=status` returned invalid JSON. They are replaced in the log excerpt.
- **Settings: sound detection showed "off" (interval 5 s) on frigate_ha cameras where it was on.** state.cgi fullconfig did not read sound_detection.conf in that profile, even though detection runs in every profile since 1.8.4.
- **Settings: the Telegram card was squeezed into one row.** The show/hide password button set `display:flex` on the field's parent. The field now gets its own wrapper, and the 👁/🙈 emojis became "Show"/"Hide".
- Sound detection never worked on this camera: it read `/dev/voice` / `/dev/dsp`, which do not exist on the AK3918 (the microphone is `/dev/akpcm_cdev0` behind the vendor `ak_ai` library), treated 16-bit PCM as 8-bit, and without a device fell back to a "shim mode" that reported a level above the threshold — enabling it would have published a fake "sound" event every poll. Replaced by a level meter in `libtc100fix.so` (`TC100FIX_SOUND_LEVEL`): it sees the raw PCM the vendor audio encoder reads (`ak_ai_get_frame`), computes RMS/peak in dBFS once a second and counts the seconds at or above `THRESHOLD_DB` (new key, default -30 dBFS; `THRESHOLD` is legacy), so the daemon polls a tmpfs file every `INTERVAL` s (default 2, the forced 10 s minimum is gone) and misses nothing. rtsp-h26x serves audio while sound detection is enabled (v4l2rtspserver only opens the audio encoder for served audio, so the meter needs it even if `RTSP_AUDIO=0`) and turns off the vendor echo canceller and noise reduction for it (`TC100FIX_AEC_OFF`): measured on hardware, with them on the microphone delivered digital silence (stream flat at the A-law floor, -72 dBFS, on both cameras) because the noise gate removes everything below speech; with them off the ADC carries a DC offset of ~-1450/32768 (-27 dBFS on its own), removed in place before the encoder by a one-pole DC blocker (`TC100FIX_DC_BLOCK`) — stream DC offset -0.045 → -0.003, ambient room level -43 dBFS measured identically by the meter and by ffmpeg on the RTSP audio. The meter also measures around the window mean. Switching sound detection restarts RTSP. The daemon no longer is skipped under `frigate_ha` (it is cheap now) but only starts when enabled. Events carry `level_db` / `threshold_db`.
- Settings → Motion & Sound: the save handler read `motionBlink`, a field the form never sent (the LED switch was ignored), and dropped the sound threshold. It now reads the form's fields (sanitised), and the card has a sound detection switch and a threshold in dBFS.
- FTP / Telnet showed "running" with their port closed and refused to start ("already running"): `status` trusted any live PID from the pidfile, and `ftp-server` wrote every PID matching `ftpd` (session children included). `status` now also requires the right process and a listening port (`port_listening`, from `/proc/net/tcp`) and removes a stale pidfile; `ftp-server` records `$!` (tcpsvd itself). The Services page fast path checks the port too. Verified on hardware: after `kill -9` of tcpsvd the service reads "stopped" and starts again.
- Frigate/go2rtc lost the camera 30–50 times an hour ("dial tcp …:554: i/o timeout", mostly on the sub-stream) while ping and already-open streams kept working. `00_system-config` enabled `tcp_tw_recycle`, which makes the kernel silently drop a SYN whose TCP timestamp is older than the last one seen from the same IP — the normal case for clients behind NAT or with per-connection timestamp offsets (go2rtc in Docker). Measured on hardware: `PAWSPassive` grew by ~22 per minute; after setting `tcp_tw_recycle=0` it stopped growing and go2rtc logged no error for the camera. The boot script now sets `tcp_tw_recycle=0` and `tcp_tw_reuse=1` (quick restarts still work: it only affects outgoing connections); a test forbids turning recycle back on.
- Logs page showed `{"ok":false,"error":"CSRF token missing or invalid…"}` instead of the logs: `logs.html` posted to `action.cgi` without the CSRF header, which every POST requires. It now sends the token.
- Settings → Config Profiles: "Failed to refresh preset list" on every visit and presets that could not be loaded — the page asked `list_presets` / `load_preset` without `format=json` and got plain text. Verified on hardware: save → list → load → delete round trip.
- Network page: "Primary IP" and "Default gateway" were `n/a`. The firmware's `timeout` shim (`busybox timeout`) could not find bare command names ("can't execute 'ifconfig'"), so `ifconfig`/`route` never ran; the shim now resolves the path first (`func.cgi`, `common_functions.sh`). Routes are read with `route -n` (the gateway had shown as "lan.home"), `ip route` "default via" is parsed, and ONVIF/FTP/Telnet ports are "expected" only when the service starts at boot.
- Logout did nothing (`action.cgi` has no `logout` command; HTTP Basic auth cannot be ended server-side). The button now replaces the browser's cached credentials and reloads to the login prompt.
- Device Info: binary versions showed printf placeholders (`curl 8.1.2 (…) %s`, `%s version 2.1.3`); "Release" showed only the vendor flash version — the SD firmware version is now listed first.
- Disk page: the summary showed "Root usage: 100 %" — the read-only squashfs root, full by design. It now shows SD card usage.
- System Usage → Service Health listed the boot hooks `00_system-config`, `01_system-emergency-telnet`, `02_system-webserver` as permanently "absent".
- Services: memory-guard and cpu-scaler (started at boot, off until enabled in `boot.conf`) now report "Disabled" (status exit code 3) instead of needing attention; Settings can still enable them without touching autostart.
- Dark theme: the logs table header was a blank light bar (light text on a light background); other light-only panels got dark counterparts.
- Services → View opened a new browser tab with an unescaped `<pre>` (a script containing `<` rendered as markup). It now opens the source in a dialog (Copy, Esc / click outside to close; Ctrl/⌘-click still opens a tab), served as plain text by `scripts.cgi?cmd=source`; the full-page view escapes the source.
- Services page: every row stayed on "Loading…" with "Service status is unavailable". The page polls `scripts.cgi?cmd=allstates` without a script name, but `allstates` was only handled inside the per-script branch, so the request got the HTML listing and the JSON parse failed. It is now answered first. A status exit code of 1 now means "stopped" instead of "error" (onvif, timelapse, sound-detection return 1 when not running); `web-server` finds lighttpd by process (its config writes no pidfile, so a running server showed as failed); `telegram-bot` and `network-monitor` no longer print their "configure first" message on `status` (read as "running"); `syslog-forward status` returns 1 when stopped. The summary counts only real problems (failures and services set to start at boot that are not running). Dark theme: the services table had a light background behind light text. Verified on hardware: 8 running · 17 stopped · 2 need attention (memory-guard and cpu-scaler start at boot but are disabled in `boot.conf`).
- Settings → Dashboard: the Wi-Fi gauge was never filled — the page read `wifi_qual` but `statusline` did not send it. `statusline` now reports `wifi_qual` (link quality 0–100 from `/proc/net/wireless`, shell only) and `wifi_iface`. The "Gateway" field showed `0.0.0.0` from a config key nothing writes; it now shows the live default route. Verified on hardware: Wi-Fi 85–93 %, gateway 192.168.1.1.
- The web server could not start from a fresh install: `lighttpd.conf.dist` loaded `mod_setenv`, which the bundled lighttpd 1.4.69 (static build) does not include ("mod_setenv plugin not found", lighttpd exits). Its `mod_deflate` is missing as well (keys silently ignored), so the gzip and cache/security-header blocks never worked. They were removed from the templates; the rebuilt binary (see *Changed*) brings them back through a migrated block, and a test pins every module the templates load to `src/lighttpd/plugin-static.h`.
- Restarting the web server (web UI service toggle, `memory-guard`, Let's Encrypt renewal) left the camera without a web UI until the next reboot: `http_server` started lighttpd without `LD_LIBRARY_PATH`, and it exits at once ("can't load library 'libpcre2-8.so.0'"). It now starts it like `02_system-webserver`, and honours `WEB_MODE=http`. Verified on hardware.
- Sensor frame rate no longer drops from 25 to ~10 fps in low light (and back), which made the RTSP frame rate oscillate under Frigate. The vendor `libplat_vi.so` (V1.0.04) arms an automatic switch thread from `ak_vi_set_channel_attr()`; `v4l2rtspserver` never disabled it. `RTSP_FPS_LOCK=1` now disables it at run time (see `libtc100fix.so` below). Night test on hardware (IR on, 2026-10-13): the switch is disabled (`rc=0`, sensor kept at 25), but the main stream (configured 12 fps) delivers 10.1 fps in night mode with the lock on *and* off, and with the AE exposure cap at 50 % and 15 %; frame intervals are 93–106 ms rather than multiples of the 40 ms sensor period, so night mode is limited by something else in the capture/ISP path. The default stays `RTSP_FPS_LOCK=0`.
- Restarting the RTSP service could leave it down: with the previous server's client sockets still closing on port 554, the new server exited at once with a misleading "Address family not supported by protocol" and stayed down until the watchdog's next pass (~1 min). `rtsp-h26x` now waits for the port to drain (max 45 s) and retries up to 3 times if the server dies right after start. Reproduced and verified on hardware.
- With `RTSP_AUDIO=0` the server still opened the microphone and ran the echo canceller and noise reduction (`aec_task` + `ai_capture` ≈ 6.4 % CPU measured over 30 s). `RTSP_MIC_OFF_WHEN_NO_AUDIO=1` skips them; both threads disappear on hardware.
- Starting a service from the web UI no longer hangs: `scripts.cgi` captured the start output through `$(...)`, and services that background a daemon (`ftp-server`'s `tcpsvd`, the service watchdogs) inherited that pipe, so the request never completed although the service had started. Output now goes through a temp file with stdin from `/dev/null`. Verified on hardware (start returns in ~1.6 s).

### Changed
- **Settings regrouped into six tabs**: Image & video (streams, day/night, on-screen text, image tuning), Sound & detection (microphone, motion/sound detection, timelapse), Integrations (MQTT/HA and its status, Frigate live view, RTSP addresses, Telegram, syslog), Network (Wi-Fi, IP/DHCP, DNS, Wi-Fi scan, name, time), System (performance and security, LEDs, maintenance, setup wizard, firmware update) and Backup (restore point, presets, export/import, full backup and JSON exchange, with a short guide to which one to use). The Settings "Dashboard" tab, a duplicate of the main screen, is gone; its warnings stay above the tabs. **Tools** now holds one **Diagnostics** page (system usage, device, storage, network state, each loaded when its tab is opened), Logs and, under Advanced, the config editor; Network & DNS and Backup & Restore moved into Settings. `network.cgi?part=settings|diag` serves either half (the settings half skips the netstat/route probes). The "Retry" button of a page that failed to load called an undefined function; fixed. The Wi-Fi scan is part of the Settings Wi-Fi card (a click on a network fills in its name); the scan output now HTML-escapes SSIDs, which come from any neighbour.
- **Web UI, continued:**
  - Settings tabs are underlined and scroll horizontally on a phone. Checkboxes are switches. Card headers are compact. Sliders and code use the ink colour; info and danger banners are outlined.
  - Card titles are in plain English: the French/English mix is gone, and so are "Elite … Mastery/Studio".
  - System Usage reads like a summary: up time, load, CPU busy since boot, memory in MB with the available share. The process list is collapsed, and "absent" boot entries are no longer listed as services.
- **Web UI, "control monitor" style (css/ui-v2.css, loaded after ui-modern):**
  - the live image is the centrepiece, with its status overlaid in the picture (state, time, camera name, profile, light level);
  - one line of readings sits under the picture: CPU, memory, Wi-Fi, SD card, MQTT;
  - visual hierarchy: one dark primary action; Push-to-talk ("Talk") is no longer an alarm-red button; flat background without halos; underlined active menu item;
  - Services is a list with a state dot, a "Boot" switch and a plain Start/Stop button. On a phone the button used to be off-screen;
  - Device Info and System Usage no longer overflow the screen on a phone (they were 714 px and 1036 px wide on a 390 px screen).
- **Firmware updates extract only the files that differ from the installed ones.** The whole package used to be written to the SD card. Measured on a TC100: 12 files extracted instead of 179, and upload + verification took 68 s instead of 132 s.
- **Day/night thread polls every 500 ms instead of 100 ms** (`RTSP_DAYNIGHT_POLL_MS`, applied by libtc100fix to that single `ak_sleep_ms` call site, identified by its return address in the bundled binary). Measured on a TC100 at night: the thread wakes up 2×/s, v4l2rtspserver goes from 30 % to 28 % CPU.
- **Sound detection:** the default threshold moves to -24 dBFS. At -30, an evening at home gave ~170 events an hour, 70 % of them within 3 dB of the threshold. New `MIN_LOUD_SECONDS` setting: publish only once a burst has lasted that long (default 1).
- **MQTT: publishes reuse the persistent connection.** Each message used to open its own TCP connection, with CONNECT, a 1 s wait and DISCONNECT. That made ~1,100 connections in 4 h on a camera with sound detection. Now the packet is written in one go into the listener's connection, once its handshake is written and the broker has accepted it; otherwise it falls back to the old path. Measured on a TC100:
  - 5 publishes: 0 new connections, all received by a subscriber;
  - bridge startup: 13 s instead of 44 s, because the listener now starts before the ~40 Home Assistant discovery messages;
  - discovery payloads: all valid JSON on the broker.
- **Main-stream audio defaults to G.711 A-law instead of AAC** (new installs; settings page labels the cost). Measured on a TC100 at 1080p: v4l2rtspserver 36 % → 28-29 % CPU, idle 52 % → 55-60 %. Frigate's `preset-record-generic-audio-aac` re-encodes recordings to AAC anyway (checked: copy video + AAC audio from the G.711 stream).
- **SD card wear: routine logs stay in RAM.** Measured on a TC100: a cron heartbeat file rewritten every minute (temp file + rename), a stability sample appended every 5 minutes, one sound-detection log line per event (hundreds an evening) and the RTSP server's output all went to the SD card. Now:
  - the sound-detection and RTSP server logs live in /tmp/log, bounded;
  - stability samples are batched in RAM and appended once an hour;
  - the heartbeat is overwritten in place (64 bytes, no new cluster or directory entry) every 15 minutes;
  - /mnt is remounted noatime.
- **System log:** notice and above plus logins, in at most 256 KB of RAM. It used to keep everything, in up to 800 KB; three quarters of it was a USB host controller info line every ~15 s and crond's per-job lines. Remote forwarding sends the same filtered stream and keeps logging locally; stopping the syslog-forward service used to leave the camera with no syslogd at all.
- **Critical lines survive reboots:** every 5 minutes, new warning-or-worse lines about storage, memory, kernel faults and our own `tc100_log_event` failures (RTSP start failure, GOP stall) are appended to /mnt/log/important.log. Nothing is written when nothing happened.
- **System usage page:** one load-average line. The `uptime` output printed it a second time.
- Hardware watchdog: fed every second with an 8 s timeout (the AK39 driver maximum) instead of every 2 s / 5 s, at nice -15 so a loaded system does not starve it. Suspected cause of an unexplained reboot under load. Verified on hardware (`watchdog -t 1 -T 8`, nice -15).
- `vm.min_free_kbytes` 1024 → 2048 at boot: free RAM hovered at 1.5–2 MB, fragmented, and the RTL8188FU driver drops what it cannot buffer.
- The RTSP password no longer shows in `ps` / `/proc/<pid>/cmdline`: `libtc100fix.so` (`TC100FIX_HIDE_CREDENTIALS`, set by rtsp-h26x whenever credentials are passed) overwrites the `-U` argument once v4l2rtspserver has copied it; the start line in the RTSP log is masked too. Verified on hardware (`-U *********`, clients still authenticate).
- The Services page cache is built in the background 45 s after boot (first visit took ~9 s, now ~0.3 s).
- Main stream default 1920×1080 (sensor resolution; was 1280×720), 1.6 Mbit/s target. Tested on hardware at 12 fps: 1.5 Mbit/s, 3 MB RAM free, CPU ~29 %, Frigate unaffected. Second camera at 16 fps: 15.6 fps, 1.6 Mbit/s, keyframes ~220 KB. The sub-stream codec makes no measurable difference to Frigate (same camera, 640×360, H.265 vs H.264: decoder ~6.8 % CPU both ways); the template keeps H.264 for browser playback. Existing cameras keep their own `rtspserver.conf`.
- Web server: `bin/lighttpd` rebuilt (same 1.4.69, `src/lighttpd/build.sh`, Anyka toolchain). The previous binary had `mod_setenv`, `mod_expire` and `mod_deflate` compiled but not registered, and no zlib. The new one registers them (plus `mod_access`, `mod_accesslog`), links zlib statically and OpenSSL/PCRE2 against the libraries already in `lib/`; 428 KB stripped (old 654 KB with debug info). A new `# @migrate webperf` block in the lighttpd templates enables, for existing cameras too (added only once `lighttpd -tt` accepts it, i.e. with the new binary):
  - gzip of static CSS/JS/HTML, compressed once per file and kept in `/tmp/lighttpd-deflate` (84 KB of tmpfs); CGI output is never compressed. A first page load drops from 281 KB to 51 KB (Bulma 123 → 16 KB, `index.bundle.min.js` 93 → 21 KB).
  - versioned assets (`?v=1.8.4`) cached 30 days by the browser: a reload sends no request for them (checked in Chrome: transfer 0 B). Bulma's link is now versioned too.
  - `X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`, `Referrer-Policy: same-origin` on every response.
  Measured on the camera (lighttpd CPU, 7 assets per load): first load after boot 0.42 s (compression), each later full load 0.14 s instead of 0.28 s with the old binary (fewer bytes to encrypt). Memory footprint unchanged (VSZ 6.2 MB vs 6.3 MB). With the 1.8.3 binary still in place the block is refused and logged, and the web server keeps its current config.
- Services page: `allstates` answers in ~1 s instead of 5–12 s (measured on the camera, CLI 5.3 s → 1.0 s). Services whose status is "PID in the pidfile is alive" are read from the pidfile and `/proc`; the LED / IR / night / motion / auto-night / web-server toggles are computed from the same files their `status()` reads; script capabilities are cached in `/tmp` until a controlscript changes. No script is started per poll any more (each start cost ~0.2 s). States verified identical to the probe-based version on hardware.
- `RTSP_MIC_OFF_WHEN_NO_AUDIO` defaults to 1: with `RTSP_AUDIO=0` the vendor server no longer runs the microphone, echo canceller and noise reduction (~6.5 % CPU). No effect when audio is served; set 0 to restore the vendor behaviour.
- Version 1.8.4: `VERSION`, asset cache keys (`?v=1.8.4`), README; the boot log printed a hard-coded "Version: 1.0.0" and now reads `/mnt/VERSION`.
- Motion detection monitor polls every 10 s (12 s after a detection), the values the camera had been tuned to, instead of 20/20 s.
- Removed dead code: the lazy loader for `bulma-switch`/`bulma-badge`/`bulma-divider` (only triggered by a `status.cgi` page that no longer exists, so they were never applied) and the three stylesheets.
- The web UI loads a purged Bulma: 677 KB → 123 KB uncompressed (16 KB gzipped with the rebuilt lighttpd); measured on the camera 0.9 s → 0.2 s for the stylesheet. Rendering checked identical against the full Bulma on 84 screenshots (every page and Settings tab, light/dark, desktop/mobile, real CGI output from the camera); only the "Updated" clock differs.
- **Legacy 1.8.3 hardware result:** push-to-talk was confirmed on the preceding firmware with the patched `/mnt/bin/ak_ao_ptt` player, RTSP pause during playback and CSRF-protected uploads (`READ_FAILED` / `AUDIO_DEVICE_BUSY`). That result predates Linux 6.6 and does not close its open camera qualification (test-queue UI-13).

### Added
- **Optional wpa_supplicant 2.11** (`WIFI_CLIENT=new` in boot.conf, default `vendor`). The vendor Wi-Fi client is Realtek's patched 0.8.x from 2013, older than the KRACK fixes. `bin/wpa_supplicant` is 2.11 built for the RTL8188FU's wireless extensions with internal crypto, no WPS/EAP (`src/wpa_supplicant/build.sh`, reproducible, sha256-checked source). `scripts/wifi-client.sh` starts it in place of the vendor daemon (the vendor configuration's WPS keys, which 2.11 would reject, are filtered out; the vendor connect script adds the network as usual) and falls back to the vendor client, with an important event, if it has not associated within 60 s. Tested on hardware (IPCAM1): associated in 4 s, WPA2-PSK/CCMP, 0.7 MB RSS.
- **French / English interface** (`scripts/i18n.js`, `i18n/fr.js`). A FR/EN switch in the top bar; the choice is kept per browser and defaults to the browser language. Pages stay written in English; in French a dictionary (~600 strings, 12 KB compressed, cached 30 days) is loaded once and visible text, placeholders, tooltips and confirmation messages are translated, including what the scripts load or update later (MutationObserver) and the few messages built with numbers (rules). In English nothing extra runs. `src/webui/i18n-strings.py --missing` lists untranslated strings; a test keeps it empty.
- **Smooth live view through Frigate.** Settings → Automation → Frigate live view: enter Frigate's address (e.g. `http://192.168.1.20:5000`); the camera's name in Frigate is found from Frigate's configuration (input or go2rtc stream with this camera's IP; one request, only when saving). A "Smooth live" button under the picture then opens the camera in Frigate's live page (go2rtc restream, full frame rate and sound) in its own tab: Frigate is plain HTTP and the camera UI HTTPS, so it cannot be embedded (mixed content), and relaying the video through the camera would cost it CPU. Frigate already pulls the stream through go2rtc, so viewing adds no connection to the camera.
- **Remote syslog ready for a NAS.** The Settings card explains the Synology Log Center setup (BSD, UDP 514) and the host is validated (host name or IP only: boot.conf is sourced by the shell, a crafted value could run commands at boot); enabling without an address is refused with a message. Verified on hardware with a UDP listener: notice-level messages, logins and `tc100-event` lines arrive with their priority (~13 lines/min at rest; the remote also receives info-level kernel lines, which busybox syslogd cannot filter per destination).
- **Read-only firmware image** (`firmware.sqfs`, `scripts/rofs.sh`). The code directories (`bin lib scripts controlscripts www`) run from one squashfs file, loop-mounted read-only at boot and bind-mounted over the FAT copies, so a FAT corruption caused by the logs/recordings written all day can no longer damage the code (the 2026-10-13 incident). The FAT copies stay underneath as the fallback, used when the image is missing, its `VERSION` differs from the card's, the mount or a smoke test fails, `FIRMWARE_IMAGE=0` (boot.conf) or `RECOVERY` mode. Its md5 is checked once, niced, 5 min after boot; a corrupt image is renamed `.bad` and logged as an important event. Updates keep both up to date: files go to the FAT copies through an overlay-free view of the card (`/tmp/rofs/fat`), the image is written as `firmware.sqfs.new` and swapped in at the next boot (the previous one stays as `.old`, which a rollback puts back). `src/release/build-image.sh` builds it reproducibly (gzip, 32 KiB blocks, FAT-like 0755 modes); `build-update.sh` ships it. The patched PTT player is built into RAM (`/tmp/bin`) when `/mnt/bin` is read-only. An image file on the existing partition rather than a second partition: the cards have one. Measured on hardware: reading every code file takes 8.8 s from the image vs 6.4 s from exFAT (xz: 14.5 s, lzo unsupported by the kernel); CPU and free memory unchanged in steady state.
- **Home Assistant diagnostics** in `<root>/health` (`diag`) with discovery entities:
  - Wi-Fi signal (dBm), Wi-Fi dropped packets, refused connections (PAWSPassive);
  - available memory, sound level (dBFS), light level, night mode;
  - "SD card problem" binary sensor (card read-only, or FAT/MMC errors in the kernel log).
  - Checked on hardware: 8 entities on the broker, values in the real health message.
- **`TAMPER_DETECTION=1`: ISP sharpness and histogram statistics** sampled every 2 s into /var/run/od by libtc100fix (`ak_vpss_od_get`), as groundwork for a lens-covered alert. On the camera's library, histogram bin 255 holds an aggregate and is ignored.
- **ISP tuning: `NR3D=0` turns the temporal (3D) noise reduction off** live; removing the line restores the ISP file's setting. Measured on a TC100 in low indoor light at 1080p: the frame rate stays at ~10 fps (the 3D NR is not what caps it), and the bitrate rises by 39 %. So the default stays on.
- Settings → System → **Firmware update**: upload a package built by `src/release/build-update.sh` (`dist/tc100-update-<version>.tar`, payload + `MANIFEST` of md5 sums). `update.cgi` streams it to the SD card (lighttpd `server.stream-request-body`, new `# @migrate updatestream` block, so the upload never sits in RAM); `scripts/fw-update.sh` checks every file's md5, shell syntax and paths, then installs only changed files by rename (safe for running binaries and scripts), keeps the replaced ones under `/mnt/backup/update-<date>`, runs config-migrate, checks the web server config with the new lighttpd (rolls back by itself if it fails) and reboots. One click rolls back. Start-at-boot toggles and `wpa_supplicant.conf.dist` are never overwritten. Every write is re-read and retried: on hardware one extraction came out with 8.7 KB of zeros at the 128 KiB boundary of a 428 KB file (memory pressure, not reproducible) and was caught by the check. Validated on the camera end to end: upload 16 MB (~100 s over HTTPS), verify, install + reboot, rollback + reboot, reinstall.
- Reboot tracking (`scripts/reboot-tracker.sh`): every deliberate reboot (web UI, MQTT, network-monitor, service-watchdog, schedule, firmware update) records why; a heartbeat (cron, once a minute) records the last time seen alive; at boot the previous run is classified and Device Info shows "Previous run ended: …" (history in `/mnt/log/reboot-history.log`). A run that ended with no recorded reason was a hardware-watchdog reset, a power loss or a crash.
- `scripts/config-migrate.sh`, run at boot: configs from older releases now receive new settings. `install_config` only copied a `.dist` when the file was missing, so an existing camera never got new keys (measured on a 1.8.3 camera: `boot.conf` lacked 34 keys, `mqtt.conf` 7). Append-only and idempotent: missing keys are added with their default, a key the user commented out counts as present, existing lines are never changed. When a `.dist` default differs from what the code does without the key (e.g. `MEM_WATCHDOG_ENABLE`), the code default is written so behaviour does not change; a test fails if such a divergence is not declared. lighttpd configs receive `# @migrate` blocks from the `.dist`, checked with `lighttpd -tt` first, and a config naming the missing `mod_setenv` is repaired. A checksum stamp makes later boots a single `md5sum`. Verified on hardware with the camera's BusyBox 1.24 (also covered under qemu by the tests), including a reboot.
- `src/webui/purge-bulma.mjs` (PurgeCSS 6.0.0): builds `www/css/bulma.1.0.2.purged.min.css` from the full Bulma kept in `src/webui/`. A test fails if a class the UI uses is missing from the purged file.
- Image tuning controls: a "Live image tuning" card in Settings → Image & text (sliders, anti-flicker, exposure cap, applied-values line) and Home Assistant entities over MQTT (six `number` sliders, an anti-flicker `select`, an `Image Tuning` switch; retained `<root>/isp/state`). Shared validation in `scripts/isp-tune.sh`; endpoints `state.cgi?cmd=isp_tune` and `action.cgi?cmd=isp_tune` (see `docs/api.md`). Verified on hardware: UI save → brightness 30 applied, stream luma 111.9; MQTT commands in Home Assistant's exact format applied (brightness −10, exposure cap 40 %, anti-flicker, reset), invalid values rejected with a command result.
- Live image tuning (`ISP_TUNE=1`, `config/isp_tune.conf`): brightness, contrast, saturation, sharpness, hue (−50..50, relative to the sensor ISP file), mains frequency 50/60 Hz and an auto-exposure time cap (% of the ISP value). A thread in `libtc100fix.so` applies changes within ~2 s without restarting the stream and writes `/var/run/isp_tune.status`. Uses the camera's own `ak_vpss_effect_set` numbering (0–4 effects, 5 style, 6 Hz), which differs from the public EV300 SDK v18 header. The vendor re-applies effects after each day/night ISP reload; the exposure cap is re-applied by the thread. Verified on hardware: brightness +40 → mean luma 89.8→113.1, contrast +40 → black 38→16 / white 145→165, saturation +40 → +63 %, sharpness ±40 → edge energy 7.48/5.22 vs 6.70, exposure cap 40 % → `exp_time_max` 1125→450 and back to 1125; same server PID throughout.
- `lib/libtc100fix.so` (source `src/tc100fix/`, Anyka uClibc toolchain): run-time fixes for the closed vendor `v4l2rtspserver`, preloaded into that process only, each opt-in from `boot.conf`: `RTSP_FPS_LOCK`, `RTSP_MIC_OFF_WHEN_NO_AUDIO` (only acts when `RTSP_AUDIO=0`) and `VENDOR_PRINT_LEVEL` (replaces the level 3 the server forces into `/var/log/ak_print_level`). Inert when no option is set. Tests include an ARM-emulated run against the camera's uClibc (`TC100_SYSROOT`, fixtures in `tests/tc100fix/`).
- `scripts/collect-platform-dump.sh`: read-only platform inventory for reverse engineering (raw MTD images via `dd if=`, `/proc` and `/sys` facts, vendor filesystem, library fingerprints), written to the SD card only. Uncompressed archives: the camera busybox has no `gzip` applet.
- Restore `.gitignore` (live configs with credentials, `wpa_supplicant.conf`, runtime artifacts, Python bytecode). `.github/` is no longer ignored.
- GitHub Actions CI: `busybox ash -n` syntax check of every camera-side shell script, Python host regressions and Node frontend tests.

## [1.8.3-rc20] — 2026-09-11

### Changed
- Final stabilization candidate for 1.8.3: Frigate Light profile, bounded monitoring, restored PTT, transactional configuration updates, flat low-cost UI, and the completed operator workflow.
- Tighten release readiness by documenting the final validation gates required before tagging 1.8.3.

### Validation
- Candidate branch is prepared for the final AK3918 trial and release checks before promoting to the 1.8.3 tag.

## [1.8.3-rc10] — 2026-09-10

### Fixed
- Coordinate PTT with the AK3918 exclusive audio device: pause RTSP only for the clip, keep the upload lock until playback ends, then restart RTSP from a detached cleanup worker.


## [1.8.3-rc9] — 2026-09-10

### Fixed
- Release the PTT upload lock when the CGI exits, preserve PCM until playback finishes, and recover locks orphaned by older versions when no playback PID is alive.


## [1.8.3-rc8] — 2026-09-10

### Fixed
- Rebuild PTT playback from the stock firmware behavior: the TC100 amplifier enable is active-low, while ak_ao_demo drives it with the opposite polarity. A source-MD5-guarded installer creates /mnt/bin/ak_ao_ptt and flips only the two speaker-control instructions; /usr/bin/ak_ao_demo remains untouched.


## [1.8.3-rc3] — 2026-09-10 (device trial pending)

### Changed
- Validate imported ports, video geometry/rates/codecs, schedules, recording,
  sound, MQTT and one-line system values before touching active files.
- Stage JSON, legacy text and tar.gz restores under `/tmp`; commit all candidate
  files together and automatically restore originals after a write or readback failure.
- Bound backup decompression to 2 MiB and keep all import work sequential, with no
  resident process or added idle-memory cost.
- Add `frigate-light-ak3918`: H.265 720p/12 fps main stream and H.265 360p/8 fps substream, matching the AK3918 dual-encoder constraint observed on real hardware
- Preserve valid AK3918 audio codec values when profiles disable RTSP audio; `RTSP_AUDIO=0` now controls publication without breaking RTSP startup
- Retry RTSP DESCRIBE during encoder warm-up so a healthy stream is not rolled back before its listener becomes ready
- Use a raw RTSP DESCRIBE probe for profile validation because the bundled curl sends OPTIONS; accept Digest 401 or a video SDP 200 response
  detection stream, 1.32 Mbit/s combined target and audio disabled.

### Fixed
- Correct JSON import mappings for RTSP sections 0/1, audio sections 2/3, OSD,
  motion sensitivity and recording keys. Preserve raw JSON POST bodies.
- Export the real hostname, timezone, NTP server, flip/log flags, OSD placement and
  recording values so exported JSON can be restored without silent drift.
- Preserve the uploaded archive path while creating a rollback archive.

### Validation
- 38 host regression tests cover valid commits, full-batch rejection, JSON and legacy
  imports, staged archive restore, the new profile values, shell/JavaScript syntax and
  existing resource regressions. Real AK3918 validation remains pending.

## [1.8.3-rc2] — 2026-09-09 (device trial pending)

### Changed
- Keep everyday video/audio controls visible and collapse advanced encoding,
  audio formats and day/night thresholds in native, keyboard-accessible details.
  Opening a section preserves all values and makes no network request.
- Save main and secondary streams independently, including the selected stream
  and all existing advanced parameters. Correct the quality preset label to 720p.
- Settings submissions request JSON and inspect the application result, keep
  drafts on failure, prevent concurrent submissions, and show persistent feedback.
- Video/audio saves perform one configuration readback. A requested restart is
  clearly distinguished from a verified RTSP health check. Quick profiles return
  the result of the existing restart/rollback checks and refresh clean video forms.
- Disable settings submission until configuration is loaded; reveal and focus
  invalid fields inside closed advanced sections. Update asset cache versions.

### Fixed
- Read real INI sections when loading settings; expose CBR/VBR as the bitrate
  mode and read audio codecs from sections 2/3. Audio saves write the volume and
  section 2 codec, preserving the main video codec in section 0.
- Video/audio write failures no longer schedule a restart or return success.
- The local draft is removed only after the asynchronous save is confirmed.
- Improve inactive tab contrast and primary button text in settings.

### Validation
- 27 host regression tests and 14 Chrome interaction checks using simulated CGI
  responses. Mobile (390 px), desktop (1280 px), light and dark views inspected.
- Hardware behavior and CPU/RAM gains remain pending. No new background polling
  or frontend dependency. See the rc2 trial guide (removed from the tree, see git history).

## [1.8.3-rc1] — 2026-09-09 (device trial pending)

### Changed
- Share the main statusline poll with dashboard gauges; respect the configured
  health snapshot interval and adapt cache expiry to it (60 seconds by default).
- Bound MQTT capture size and decode only unread bytes in 16 KiB batches, with
  session-specific offsets and a 4 KiB maximum command frame. Add a retained
  offline Will and clean up the listener's own child processes.
- Skip identical configuration writes and unnecessary config-install hashing.
  Remove the unconditional FTP watchdog and boot-time cache drop. Existing
  live configurations and video settings are preserved.
- Limit backup uploads to 1 MiB compressed / 2 MiB expanded / 512 entries,
  rejecting archive links. Require POST and CSRF on the corrected mutation routes.
  Frontend callers and asset cache versions are updated together.

### Fixed
- Preserve raw POST bodies in the config editor and backup upload; refuse
  truncated writes and invalid shell syntax, keep a bounded editor backup.
- Remove recursive configuration installation in action.cgi; correct backup and
  timelapse date formatting; make package backups include the rollback manifest.
- Subtract shared memory from the fallback available-memory estimate and report
  failed deep RTSP/ONVIF probes instead of treating a live PID as healthy.
- Prevent FTP/Telnet starts in security hardening mode and bound update-check waits.

### Validation
- Host regression tests, syntax checks and existing binary hashes checked.
  ARM/BusyBox compatibility and resource gains still require the camera trial.
- French trial and rollback procedure: docs/essai-1.8.3-rc1.md (removed from the tree, see git history).

## [1.8.2] — 2026-08-13

### Fixed
- **Capability probe reported `fail` on a healthy camera.** `capability-check.sh`
  runs right after `run_autostart_scripts`, which starts the video daemons in the
  background — so the ISP pipeline is frequently not capturing yet and the single
  `getimage` attempt returned 0 bytes. A camera that served a 42 KB frame one
  minute later was flagged `{"status":"fail","failed":["getimage"]}`, and a
  monitoring signal that cries wolf is worse than no signal at all.
  The probe now retries up to 3 times (~24 s worst case; a healthy camera answers
  on the first, so it costs nothing normally) and distinguishes the two cases it
  previously conflated: a genuine `fail` only when `/var/run/v4l2rtspserver.pid`
  shows RTSP is up and `getimage` *still* yields nothing; otherwise
  `getimage_unverified` under `shimmed`, because with the pipeline down the probe
  honestly cannot tell "broken" from "not ready yet".
  Verified across two reboots of IPCAM2: `fail` before, `degraded` with
  `failed:[]` after, while `currentpic.cgi` served 41 976 bytes.

## [1.8.1] — 2026-08-13

TLS certificate lifecycle. Measured on both live cameras.

### Fixed
- **Expired HTTPS certificate was never renewed.** The certificate was generated
  with `-days 365` and only ever when the file was *absent*, so every camera older
  than a year served an expired cert — IPCAM2 had been expired since 8 May 2026,
  which is what produced the `sslv3 alert certificate unknown` entries in
  `lighttpd-error.log`. `02_system-webserver` now also regenerates when
  `openssl x509 -checkend 0` fails, moving the old file aside as
  `lighttpd.pem.expired` rather than deleting it. Validity raised to 10 years.

### Changed
- **Self-signed certificate is now ECDSA P-256 instead of RSA-1024.** On this
  ARMv5 core (no crypto instructions) the TLS handshake measured **~0.09 s against
  ~0.14 s** — a real but modest gain, because the key being replaced was RSA-1024,
  already cheap to verify; against RSA-2048 the difference would have been far
  larger. The stronger reasons are correctness: RSA-1024 is below any current
  security floor, and EC keygen is instant where RSA took seconds — which matters
  because it runs during boot. Verified end-to-end on IPCAM2: `lighttpd -t` clean,
  HTTPS back 5 s after restart, certificate valid to 2036.

### Notes
- **`AK_PRINT_LEVEL` is a no-op on this hardware — deliberately left unset.**
  Probed on `CLOUD39EV3_AK3918EV300_MNBD`: none of the three candidate sysfs/proc
  paths exist, and there is no message flood to suppress in the first place (last
  `dmesg` line unchanged over 15 s; `syslogd` and `klogd` together consumed 1.35 s
  of CPU across 6 h of uptime, ~0.006%). The knob is kept for builds that expose
  it, but `boot.conf.dist` now records the measurement so nobody chases the
  phantom win again.
- Contrary to an earlier suspicion, certificate generation on a fresh card is
  **not** broken: `config/openssl.cnf` ships with the payload and
  `02_system-webserver` already exports `OPENSSL_CONF`. The manual failure that
  prompted the concern came from invoking `openssl` without that variable set.

## [1.6.2] — 2026-08-11

Closes the last MQTT gap: Home Assistant can now **control** the camera, not just
watch it. Everything below is verified on both live cameras.

### Added
- **Forged SUBSCRIBE — inbound HA → camera commands work.** `subscribe_once_command()`
  now builds the MQTT 3.1.1 CONNECT + SUBSCRIBE frames in shell, pipes them to
  `nc`, and decodes the reply stream (read as decimal bytes via `od -An -tu1`,
  since busybox awk has no `strtonum()`). Verified end-to-end: publishing
  `{"cmd":"front_led","value":"on"}` yields
  `{"command":"front_led","status":"applied","ok":1,"source":"mqtt"}` on
  `<root>/command/result`, on both cameras independently.
  - Beyond the feature, this **frees CPU**: the old curl path failed on every
    attempt (`rc=28`), leaving a hung 10 s process every ~32 s, forever.
  - The curl implementation is kept as `subscribe_once_command_curl()` and stays
    reachable via `MQTT_FORGE_SUBSCRIBE=0` — disabled, not deleted.

### Fixed
- **Cameras listened on a shared command topic (regression from 1.6.1).** 1.6.1
  derived `MQTT_CLIENT_ID` and `MQTT_TOPIC_ROOT` from the hostname, but
  `MQTT_TOPIC_COMMAND` is written out explicitly in `mqtt.conf`, so it stayed at
  `teckin/tc100/command`: each camera published under its own root while every
  camera listened on the *same* topic — the exact collision 1.6.1 set out to fix.
  The command topic is now re-derived alongside the root whenever it still matches
  a shipped default; a genuinely custom topic is preserved.
- **`is_truthy` was out of scope in `mqtt-bridge.sh`.** The bridge's helper is
  `is_truthy_local`; `is_truthy` only exists in `autorun.sh`. Calling it failed
  silently and always took the fallback branch — the same "call something that
  isn't there, fail quietly" pattern as the `tr` family of bugs.

### Changed
- **HA "Live" camera entity is off by default** (`MQTT_HA_CAMERA_ENTITY_ENABLE=0`).
  Its discovery config points at `snapshot/last_path`, which carries a filesystem
  *path*, while HA's MQTT camera platform expects the image *bytes* — the entity
  could never render. Publishing the JPEG over MQTT instead would cost tens of KB
  per snapshot on a 33 MB device, so the supported route stays RTSP/go2rtc. The
  entity is disabled, not removed: set the flag to `1` to publish it again.

### Notes
- Command delivery is polled in ~12 s windows, so a QoS 0 message published
  between windows is missed. Publish **retained** for guaranteed delivery, then
  clear the retained value so the command is not replayed on the next subscribe.

---

## [1.8.0] — 2026-08-13

### Added
- **Boot-time capability probe** (`scripts/capability-check.sh`). This firmware has now shipped two bug classes where a tool *existed* but did not behave as the code assumed, and failed **silently**:
  - `tr` — busybox carries the applet but ships no symlink, and `/mnt/bin` is not on the CGI `PATH`. Exit 127 inside `$(...)` yields `""`, so callers got empty data rather than an error. Five shipped bugs.
  - `timeout` — `/bin/timeout` exists *and is on `PATH`*, but is the pre-2014 busybox variant wanting `-t SECS`. Given the modern form it execs the duration as the command; inside a redirect that is invisible. `currentpic.cgi` served a 0-byte JPEG with HTTP 200 and the correct MIME type, and the dashboard liveview was simply blank.

  A `command -v` check passes in the second case, which is precisely why this probe runs each tool and inspects the **result**: `tr` must actually translate, `timeout SECS CMD` must run CMD, `awk` must `gsub()` and split on `RS`, `getimage` must emit a non-empty JPEG, `od -An -tu1` must yield decimal bytes (the MQTT decoder depends on it), and `nc` must exist (the MQTT transport).

  Results land in `/tmp/capability-check.json` and are surfaced under `capabilities` in `health.cgi`, so a misbehaving tool shows up in monitoring instead of as corrupted data downstream. The report distinguishes **`shimmed`** (expected here — the `tr()`/`timeout()` shims cover it) from **`failed`** (something the project genuinely relies on is broken). Verified on hardware: the probe independently rediscovered both known traps — `{"status":"degraded","failed":[],"shimmed":["tr","timeout"]}`.

  Cost: a handful of execs, once, at the end of boot. No daemon, no polling, and it never blocks boot (always exits 0).

### Fixed
- **Power-draw sensor missing on one camera in Home Assistant.** `POWER_ESTIMATE_ENABLE` was `1` on one unit and `0` (the shipped default) on the other, so `power_estimated_mw` published as `null` and the HA template resolved to `none`. The hardware sensor was fine on both — only the estimate was off. Aligned. Worth remembering that this value is *computed* (base + CPU share + IR-LED bonus), not measured: the camera reads voltage only, never current.

---

## [1.7.3] — 2026-08-13

Two real PTT bugs fixed. **Push-to-talk still produces no audible sound** — the
remaining cause is below the software layer; see *Known issues*.

### Fixed
- **Every PTT control was greyed out even with a healthy backend.** `ptt-audio.js` compared the `get_ptt_status` response strictly against `OK`, but `action.cgi` appends an HTML footer to every non-JSON reply, so the body is `OK\n<hr/>`. The mismatch reported "audio backend missing" and disabled the PTT button, the volume slider and the test button. Only the first line is read now.
- **Every PTT upload answered `EMPTY_INPUT`.** `upload_audio.cgi` streams a raw PCM body, but a hygiene pass had made it source `func.cgi` (for the `tr`/`timeout` shims) — and `func.cgi` slurps stdin at load time to parse form bodies, draining the stream before the PCM reader ran. A `FUNC_CGI_SKIP_BODY=1` guard now skips that slurp for binary-body callers; the shims stay. Upload returns `OK`/200 on both cameras.

### Known issues
- **PTT is silent: `v4l2rtspserver` holds the audio codec, and freeing it is not enough.** Diagnosed on hardware:
  - `ak_ao_demo` (the playback binary the CGI uses) prints `play finished` and exits 0 while producing **zero** DAC events in the kernel — it never reaches the hardware and never reports the failure.
  - The full-duplex path reveals the real error: `open /dev/akpcm_cdev1 failed: Operation not permitted`. `v4l2rtspserver` keeps that device open to capture `audio0`, and on this Anyka codec output requires opening it too.
  - With RTSP stopped, `ak_aec_demo` drives the kernel through the *exact* sequence the stock firmware logs at boot — `IOC_SET_SPEAKER value=1`, `ak39_set_hp_power 1`, `set_channel_source: s_dac=1` — identically for `spk_gpio` 0 and 1 (the driver powers the amp itself; that GPIO is not the gate). **Still no audible output.**

  So the software chain is now provably complete down to the driver powering the amplifier, and the remaining gap is below it. Disabling audio in the RTSP stream would free the device but, on this evidence, would *not* restore sound — it was effectively tested by stopping RTSP entirely.

  Next discriminator (needs the operator): boot a camera **without the SD card** so the stock firmware and its `anyka_ipc` app run, and test two-way audio from the vendor app. Working there points at an initialisation `anyka_ipc` performs that our environment never runs (we kill it in `stop_cloud`); silent there points at hardware.

---

## [1.7.2] — 2026-08-13

Consolidation release: no new features, only truthfulness — of logs, of metrics,
and of documentation — plus the first real reboot validation of the 1.6.x boot
changes.

### Fixed
- **`health.cgi` / `health-snapshot` reported `mem_avail_kb:0`.** This kernel ships no `MemAvailable` line and neither consumer had the fallback `state.cgi` already used. Both now estimate available memory as free + buffers + cached + SReclaimable. (While auditing this, the RAM gauges in `state.cgi` and the MQTT health payload turned out to already be cache-aware — the ~17–19 MB "used" figures are honest, and the inter-camera delta is page-cache noise, not a leak. Verified: process sets on both cameras are identical, no orphaned listeners.)
- **The bridge logged `using legacy one-shot polling` while the persistent listener was active.** The pre-persistent FIFO "stream mode" still ran its detection and printed its verdict; in persistent mode it would even have opened a competing broker connection had the shell supported it. The persistent path now short-circuits that block and logs what is actually happening (`Command path: persistent listener`). This line cost real debugging time twice.

### Documentation
- **Quick Start: still image in HA at zero camera cost** — a *Generic Camera* integration pointing at `currentpic.cgi` (basic auth, SSL verify off). HA pulls the JPEG on demand and the camera's 2 s snapshot cache absorbs the polling. This is the supported replacement for the disabled MQTT camera entity.

### Validated
First controlled reboot since the 1.6.x boot changes, on both cameras:
- `initialize_gpio` applies the configured LED intent (`FRONT_LED=0` → LED off at boot, previously only verified by inspection).
- The blocking NTP step before lighttpd holds: the error log opens with a real 2026 date and contains **zero** `clock jumped` graceful restarts (previously one per boot, killing every open connection ~40 s in).
- The `frigate_ha` autostart trim is back in effect — deploy sessions had left `ftp-server` running on both units; after reboot it is off, as profiled. Start it on demand for deploys (`scripts.cgi?cmd=start&script=ftp-server`).
- `mem_avail_kb` reports ~24.7 MB where it previously reported 0.

---

## [1.7.1] — 2026-08-13

### Fixed
- **Dashboard liveview and snapshots were blank on every camera.** `/bin/timeout` on this firmware is the pre-2014 busybox variant, which wants `timeout -t SECS CMD`. Given the modern `timeout SECS CMD` it tries to exec the *duration* as the command:

      timeout 5 /mnt/bin/getimage  ->  timeout: can't execute '5': No such file or directory

  Inside a redirect that failure is silent, so `currentpic.cgi` returned HTTP 200 with `Content-Type: image/jpeg` and **zero bytes** — the browser simply showed nothing. `getimage` itself was fine all along (57 KB JPEG when run directly).

  A `timeout()` shim now routes to `busybox timeout` (whose applet accepts the modern form) from `func.cgi` and `common_functions.sh`, covering `action.cgi`, `state.cgi` and `clip_thumb.cgi`. `currentpic.cgi` is deliberately standalone — it sits on the liveview hot path and sources neither — so it carries its own copy. Verified on both cameras: a real 1280×720 JPEG is served again.

  Same shape as the `tr` class of bug, with a twist worth remembering: the binary **exists and is on `PATH`**, so a `command -v` check passes. Only its *behaviour* differs, which is why the shim probes with `timeout 1 true` instead.

### Notes
- The firmware version shown on the HA device page comes from the **retained** discovery config, which is only republished when the bridge starts. Deploying a new `VERSION` therefore does not update Home Assistant on its own — restart `mqtt-bridge` (or reboot) to refresh it. If HA still shows the old value afterwards, reload the MQTT integration; HA caches device metadata in its own registry.

---

## [1.7.0] — 2026-08-13

Validated on one camera (CAMERA1) before propagating; the second unit stays on
1.6.3 as a control until this is signed off.

### Added
- **Persistent MQTT listener — commands from Home Assistant are no longer lost.** The bridge used to subscribe in ~12 s windows, so a QoS 0 command published between windows was silently dropped and latency was 0–30 s (the README told users to publish *retained* and then clear the topic to work around it). One connection is now held open — CONNECT + SUBSCRIBE once, PINGREQ to keep it — and decoded frames are dispatched by the main loop. Verified on hardware with a **non-retained** command, the exact case that previously could not work: `{"cmd":"front_led","value":"on"}` was executed.

  Two device constraints shaped the design and are worth recording:
  - `od` **block-buffers its pipe output**, so the obvious `nc | od | awk` live pipeline delivers nothing until the connection closes (measured: 50 bytes sent, awk saw them only at stream end). `nc` therefore writes the raw stream to a file and the main loop decodes the increment — `od` flushes because it exits each pass.
  - The decoder resumes on an exact frame boundary and reports how many bytes it consumed, so a frame split across two passes is reassembled rather than lost. Covered by a split-frame test.

  The listener recycles its connection hourly (`MQTT_LISTENER_MAX_PINGS`) to bound the raw capture file. `MQTT_PERSISTENT_SUBSCRIBE=0` restores the previous windowed behaviour; nothing was deleted.

### Performance
- **`state.cgi` `json_escape` no longer forks for the common case.** It ran `printf | sed` — a fork+exec pair — for each of ~80 values per statusline poll, though hostnames, profile names and paths contain neither backslash nor quote. A pure-shell `case` guard now handles those; `sed` is spawned only when escaping is genuinely needed. Output verified byte-identical across backslash/quote/empty edge cases. Warm statusline: **~1.0 s → ~0.83 s**.
- **`health-probe.sh` gates the expensive deep probes behind a pidfile check.** `rtsp-h26x` and `onvif` both carry a pidfile *and* a costly probe (an RTSP DESCRIBE measured at ~1.2 s). A dead process is now reported `stopped` without paying for a network round-trip that could only confirm it. A live process still gets the full deep check, so a hung-but-running daemon is still detected.

### Notes
- The persistent listener trades resident memory for the loss of connect/teardown churn every ~13 s. Measured on both cameras after the rollout: RAM went from ~14.8 MB to **17.3 MB (CAMERA1) / 19.5 MB (CAMERA2)** of 33.4 MB, CPU unchanged at **43 % / 51 %** against a 41–43 % baseline. On a 33 MB device that memory cost is a real trade, not a free win — set `MQTT_PERSISTENT_SUBSCRIBE=0` if memory matters more than command latency on a given unit.
- Beware when measuring: `state.cgi?cmd=sysusage` read 98–100 % CPU immediately after a burst of HTTPS polls, because every CGI request is itself a fork on this core. Let the device idle ~90 s before trusting a CPU figure; `/proc/loadavg` (~1.2 steady, dominated by the RTSP stream) is the more honest signal.
- **Watchdog consolidation was evaluated and deliberately not done.** Measured cost of the current design: 504 KB per `service-watchdog.sh`, 1 008 KB for the two running instances, waking once per 60 s. Merging them into a single supervisor would mean moving per-service reboot-escalation state out into files (POSIX sh has no arrays) inside the one component that can reboot the device. ~500 KB does not justify that risk.

---

## [1.6.3] — 2026-08-11

### Fixed
- **The dashboard reported the front/red LED state from configuration, not from the hardware.** `state.cgi` read `get_cfg FRONT_LED 0` / `RED_LED`, but those keys were **absent from `boot.conf.dist`** — and therefore from every camera's live `boot.conf` — so the lookup always fell through to the default `0`. The UI showed "off" permanently while the LED was physically lit, on every camera. Verified on both units: `blue_led/brightness=1` and `controlscripts/front-led status` → `ON`, while the dashboard insisted it was off.

  Both LEDs are now read from `/sys/class/leds/*/brightness`, matching what `mqtt-bridge.sh` already did and what `controlscripts/front-led status` reports — one source of truth, so the whole class of drift becomes impossible. Confirmed on hardware: lighting the LED now flips the reported value to `1`, which the old code could never do.

  This mattered because the LED can be changed without the config ever being rewritten — by the motion blink, an MQTT command, or a controlscript — so configuration records *intent*, never *reality*.

### Changed
- **`initialize_gpio()` applies the configured LED intent at boot** instead of unconditionally forcing both LEDs off. `FRONT_LED` / `RED_LED` are now declared in `boot.conf.dist` (both `0`), so out-of-the-box behaviour is unchanged — but a camera deliberately left with its LED lit now survives a reboot, and what boot applies agrees with what `state.cgi` reports.

---

## [1.6.1] — 2026-08-11

Multi-camera follow-up to 1.6.0's MQTT publishing: two cameras seeded from the
same image no longer collide as one device in Home Assistant.

### Added
- **MQTT identity derives from the hostname.** `mqtt-bridge.sh` now sets
  `MQTT_CLIENT_ID` and `MQTT_TOPIC_ROOT` from a slug of the device hostname when
  they are still at a shipped default (empty / `tc100-camera` / `teckin-tc100`).
  Naming a camera `CAMERA1` vs `CAMERA2` is then the single action that gives
  each its own topic root, `uniq_id` prefix and HA device — no more two
  publishers fighting over `teckin/tc100`. Verified on both cameras: roots
  `camera1` / `camera2`, distinct HA devices.
- **Firmware version on the HA device page.** The discovery device dict now
  carries `"sw"` read from `/mnt/VERSION` (HA merges device info across a
  device's entities, so it's set on the CPU sensor). Verified: `"sw":"v1.6.1"`.

### Changed
- **`config/hostname.conf.dist` no longer ships a specific device name.** It held
  the literal `Anyka`; replaced with a neutral `TC100-CAMERA` default plus a note
  that each camera needs a unique hostname (which now also drives MQTT identity).
- **`tools/deploy-full.sh`** usage example uses `<camera-ip>` instead of a real
  LAN address.

### Notes
- The inbound command path (HA → camera) still uses `curl` for SUBSCRIBE and
  times out (`rc=28`); only the publish path was reforged. Camera → HA discovery,
  telemetry and availability all work.
- Upgrading from a pre-1.6.1 topic root leaves the old retained discovery under
  `homeassistant/.../teckin-tc100` as a ghost device in HA. Clear it by
  publishing empty retained payloads to those `.../config` topics (done for the
  two live cameras this release), or delete the stale device in HA.

---

## [1.6.0] — 2026-08-11

The headline: **MQTT actually publishes now** — the camera's whole reason to
speak MQTT (Home Assistant discovery, telemetry, motion events) worked for the
first time on hardware this release.

### Added / Fixed — MQTT publishing
- **`mqtt-bridge.sh` — messages are finally delivered.** `curl --upload-file mqtt://…` never published on this device's curl 8.1.2 (it sent SUBSCRIBE, not PUBLISH). `mqtt_publish_raw()` now forges the MQTT 3.1.1 CONNECT + PUBLISH(QoS0) + DISCONNECT packets in pure ash — `printf` is a builtin and emits `\xNN` bytes including NUL — and pipes them to `nc`. Success is confirmed by the broker's CONNACK in nc's reply. Verified end-to-end against the live broker: HA discovery config topics, health, availability and events all arrive; `mqtt_last_pub_ok` flips to 1. QoS is 0 (no packet-id/PUBACK bookkeeping in shell); the retain flag is preserved, which is what discovery and availability need.

### Performance
- **`state.cgi` statusline drops two `jq` forks.** The update-notifier read `/tmp/update_status.json` via two `jq` invocations, ~0.3 s each on the AK3918 and the dominant per-poll cost. Replaced with a single `read` + shell parameter expansion (the file is a flat one-line object).
- **NTP steps the clock before the web server starts.** In daemon mode `sync_time` ran a bare `ntpd -p` that forks and returns immediately, then makes its first step ~30–40 s later — after lighttpd is up. The jump tripped lighttpd's "clock jumped" graceful restart, dropping every keep-alive connection and stamping early logs with 1970 dates. A bounded (`busybox timeout 15`) one-shot step now runs first, then the disciplining daemon.

### Fixed
- **`conf-import.cgi` — latent `tr` bug (same class as 1.4.0/1.5.0).** This CGI sources neither `func.cgi` nor `common_functions.sh`, so it has no `tr()` shim, yet it used bare `tr`: `tr -d '\r'` on the uploaded body would have emptied it (silent no-op import), and the CSRF token strip would have collapsed both sides and bypassed the check. Rewritten in awk. Exercised end-to-end on hardware (export → import round-trip applies 92 keys; malformed input rejected).

### CI
- **`tr(1)` lint added to `.github/workflows/test.yml`.** Shim-aware: a bare `tr` fails CI unless the file has the `tr()`→`busybox tr` shim in scope (defines it, or sources `func.cgi`/`common_functions.sh`). This is the guard that would have caught all five `tr` bugs before they shipped.

### Tooling
- **`tools/deploy-full.sh` rewritten** around the failures observed during the 2026-08-11 deploy to the first camera (each one hit on real hardware):
  - Binaries (`bin/*`, `lib/*`) identical to the camera's copy are skipped by size comparison; differing ones are refused with a clear list unless `--force-binaries`. This is what prevents the ETXTBSY write onto a running daemon's binary that killed lighttpd mid-deploy.
  - Everything is batched — one curl invocation carries many URLs, so the camera's slow FTP login (~7 s on one unit, ~19 s on the other) is paid ~15 times instead of ~500. Preflight timeouts raised accordingly (the second camera's FTP accepts too slowly for the old 15 s cap).
  - The backup phase downloads only files that actually exist remotely (from a batched directory scan) — the old per-file loop burned a 20 s timeout per missing file, an hour on a fresh camera.
  - The health probe authenticates; unauthenticated, it read the 401 page and rolled back healthy deploys.
  - Upload success is established by re-listing the tree and comparing sizes — curl with several URLs only reports the last transfer's status. Failed files are retried individually.
  - No more `SITE CHMOD` (answers 500 on this ftpd; exec bits come from the vfat mount options).
  - A final `RESULT: exit N (reason)` line survives pipelines that mask the exit code.

---

## [1.5.0] — 2026-08-11

Performance release, driven by on-device measurements (AK3918, 33 MB RAM, CPU at
74% baseline). Every number below was measured on hardware before and after.

### Performance
- **Shared fork-free service prober** (`scripts/health-probe.sh`) — health.cgi and the health-snapshot daemon probed ~20 services by exec'ing each controlscript (a shell spawn + 21 KB `common_functions.sh` source per service): ~10 s of CPU per sweep, paid every 30 s by the daemon — roughly a third of the CPU budget spent on monitoring alone. The prober replicates the pidfile checks with ash builtins (`read` + `kill -0`, zero forks: 12 probes in 0.16 s) and still execs the controlscript for deep or composite services (rtsp-h26x RTSP DESCRIBE/GOP, onvif, motion-detection, motion-snapshot, auto-night-detection — 2.6 s). Sweep: ~10 s → ~2.8 s. Unknown services fall back to the slow-but-correct exec path.
- **lighttpd keep-alive raised to 45 s idle / 500 requests** (`lighttpd*.conf.dist` + live conf). The dashboard polls every 20 s but lighttpd's default idle is 5 s, so **every poll paid a full RSA handshake** — measured 0.2 s unloaded to 4.8 s under load, against 0.3–1.0 s for the same request on a reused connection. An idle connection costs a few KB of RAM; the handshake costs CPU. Note `install_config` never re-seeds an existing conf, so the live `/mnt/config/lighttpd.conf` was patched directly as well.
- **`state.cgi` `load_conf_file` no longer forks per config key** — the `$(printf | tr -cd)` key sanitizer ran once per line of every conf file loaded; replaced by a pure-shell `case` guard that outright rejects malformed keys (also stricter for the `eval` it protects).

### Fixed
- **health-snapshot daemon rewrote invalid JSON every 30 s** — it carried the same one-space meminfo bug fixed in health.cgi in 1.4.0, and since the daemon owns the cache, the 1.4.0 fix only held until the next refresh. Both paths now agree.
- **`tr` audit outside the CGI layer** (same missing-binary failure mode as 1.4.0):
  - `common_functions.sh` now carries the `tr()` → `busybox tr` shim, covering `autorun.sh` (boot-time CSRF token generation silently produced "", masked by func.cgi's lazy regen) and `mqtt-bridge.sh` (HA discovery node_id, and inbound command normalization — subscribe works even though publish is broken, so commands from HA hit these paths).
  - `update-check.sh` — version comparison fed empty strings to the badge logic; rewritten in awk.
  - `motion-event.sh` — event-log sanitizer emitted empty descriptions; rewritten in awk.

---

## [1.4.0] — 2026-08-11

Minor rather than patch: the theme toggle goes from inert to functional, which is
a visible behaviour change. Everything else here is a fix for a defect that made
a shipped 1.3.0 feature unusable on real hardware.

### Changed
- **Theme switching now actually works, and the dark palette matches the wizard.** `index.html` had a working toggle writing `data-theme` to `<html>` and persisting it, but `ui-modern.css` keyed its dark rules off `@media (prefers-color-scheme: dark)` and contained zero `[data-theme]` selectors — so pressing the toggle only swapped the icon. The three media blocks are now `:root[data-theme="dark"]` rules (56 selectors), the theme is resolved in JS (stored choice, else OS preference) and stamped in `<head>` before any stylesheet so no light frame paints, and the dark palette was remapped from its blue tones to the wizard's violet/indigo: background `#0d0f1a`, surfaces `#131624`, text `#e2e8f0`, accent `#6d58f5`. Only `index.html` needed the change — the other five HTML files are fragments injected into it and inherit the attribute.
  - `--ui-muted` is `#8a93a6` rather than the wizard's `#6b7280`: the wizard uses it for short card descriptions, but the dashboard uses it for table headers and dense rows, where `#6b7280` on `#0d0f1a` sits at the edge of the 4.5:1 contrast floor.

### Fixed
- **`action.cgi` `wifi_get_ssid` returned an empty SSID.** It read `/mnt/config/wpa_supplicant.conf`, a path that need not exist — this camera carries no `wpa_supplicant.conf` at all, the credentials live in flash. It now queries the interface first (`wpa_cli -i wlan0 status`, then `iwconfig wlan0`), falling back to the config files. Only the `ssid=` line is taken: `wpa_cli status` also prints `passphrase=` in the clear.
- **`action.cgi` `wifi_set_config` wrote to a file nothing reads.** It wrote `/mnt/config/wpa_supplicant.conf` and then called `wpa_cli reconfigure`, but `autorun.sh` starts `wpa_supplicant -c /mnt/wpa_supplicant.conf` — so the reconnect re-read the old file and the new credentials were used neither immediately nor at the next boot. Both commands now share a `WIFI_CONFIG_PATH` constant pinned to `autorun.sh`'s path.
- **`wizard.cgi` — the first-boot wizard could never complete on real hardware.** `get_field()` split the POST body with `tr '&' '\n'`, but `tr(1)` does not exist on the camera: busybox carries the applet without shipping a symlink for it, and `/mnt/bin` is not on the CGI `PATH` (`/sbin:/usr/sbin:/bin:/usr/bin`). Every field parsed as empty, so the handler always returned `{"ok":false,"error":"missing_params"}` and the UI showed only a bare "Réessayer" button. Splitting is now done with awk's record separator (`RS="&"`).
- **`wizard.cgi` — MQTT field sanitizers replaced.** The four `tr -cd` filters added in 1.3.0 were dead for the same reason; they now use `awk gsub()` with the equivalent negated character classes.

- **`func.cgi` — the dashboard was read-only: every mutating request returned 403.** `csrf_guard()` filtered both the stored token and the `X-CSRF-Token` header through `tr -cd` (lines 302, 322). Both sides collapsed to an empty string, the stored token was regenerated on each call, and the comparison could never match; `state.cgi` handed the browser an empty `csrf_token` for the same reason. Rather than patch each call site, a `tr()` shell function now routes to `busybox tr` when no `tr` binary is on `PATH`. It is defined at the top of `func.cgi`, which all 19 CGIs source, so every `tr` call in the CGI layer is repaired at once — including the WiFi SSID/PSK filters in `action.cgi` (lines 3176–3177), which silently blanked both fields.
- **`health.cgi` — emitted invalid JSON.** `/proc/meminfo` pads its values with several spaces, but line 62 stripped only one (`${_mv# }`), so `${_mv%% *}` yielded an empty string and the output contained `"mem_total_kb":,`. Values are now taken by word-splitting, which is padding-agnostic. Note `mem_avail_kb` legitimately reports `0`: this kernel's `/proc/meminfo` has no `MemAvailable` line.

### Known issues — verified on hardware, not yet fixed

- **`mqtt-bridge.sh` — no message is ever published.** `mqtt_publish_raw()` publishes with `curl --upload-file`, but curl 8.1.2 on this device sends `CONNECT` followed by `SUBSCRIBE`, never `PUBLISH` — confirmed against an instrumented broker, with both a stdin pipe and a real file, with and without credentials. The bridge's `rc=28` timeouts are this, not a broker or credential problem. Fixing it means replacing the publish mechanism, not tuning the config.
- `conf-import.cgi` and `configeditor.cgi` also call `tr`; they source `func.cgi` so the shim covers them, but their code paths have not been exercised on hardware.

### Tooling notes
- `tools/deploy-full.sh` — three defects hit during a live deploy: it overwrites binaries without stopping the daemons using them (`ETXTBSY`, which killed lighttpd mid-deploy), its `health.cgi` probe sends no credentials so it always reads the 401 body as a failure, and piping the script into `tail` masks its exit code. A caller that checks `$?` on the pipeline sees `0` for a failed deploy.
- Camera-side backups pulled by that script (`backup-<ip>-<timestamp>/`) are now git-ignored.

---

## [1.3.0] — 2026-06-25

### Added
- **First-boot wizard** (`wizard.cgi`) — guided 3- or 4-step setup on first insert of a fresh SD card: profile selection, security (password + HTTPS), MQTT (frigate_ha profile only), and summary with one-click apply.
- **MQTT step in wizard** — host, port, user, password fields; skipped automatically when profile ≠ `frigate_ha`; dynamic step bar adjusts dot count accordingly.
- **WiFi reconfiguration** (Network tab) — reads current SSID from `wpa_supplicant.conf`, form to update SSID + PSK, live `wpa_cli reconfigure` trigger; warns about connection interruption.
- **Wizard reset** (System tab) — button to delete `.wizard_done` and re-run the setup wizard; confirmation required.
- **Config export** (`conf-export.cgi`) — downloads `boot.conf` + `mqtt.conf` as a single versioned `.conf` file.
- **Config import** (`conf-import.cgi`) — uploads a previously exported file, validates the magic header, filters keys against an allowlist (60+ boot keys, 12 MQTT keys), writes atomically; CSRF-protected.
- **RTSP pipeline optimizations for `frigate_ha` profile** — GOP length tuning, keyframe interval alignment, reduced VBR overhead for Frigate's segment ingestion.
- **Frigate HA daemon denylist** — when `INTEGRATION_PROFILE=frigate_ha`, autorun.sh automatically excludes telegram-bot, timelapse, syslog-forward, sound-detection, ftp-server, telnet-server, and recording from autostart (3–6 MB RAM freed).
- **state.cgi profile-aware skipping** — with `frigate_ha` profile, sections for disabled daemons (telegram, timelapse, syslog, recording) are skipped to reduce per-call shell overhead (~900 calls/hour at 4 s polling).
- **MQTT health interval raised** — default `MQTT_HEALTH_INTERVAL_SECONDS` changed from 120 s to 300 s (transparent to HA, which uses LWT for availability).
- **Memory-guard interval raised** — default `MEM_GUARD_INTERVAL_SECONDS` changed from 20 s to 60 s when fewer daemons are running under `frigate_ha`.
- **CGI API reference** (`docs/api.md`) — 2 200-line reference documenting all 25+ endpoints: method, parameters, JSON response schema, and curl examples. Includes full CSRF workflow section.
- **`csrfFetch` exposed on `window.EliteUI`** — inline scripts in `settings.html` can now call `window.EliteUI.csrfFetch()` for CSRF-aware requests without duplicating the token logic.
- **Claude Code tooling** — project-local skills (`/deploy`, `/commit`, `/validate-cgi`, `/healthcheck`, `/camera-probe`, `/camera-logs`) and sub-agents (`shell-reviewer`, `security-reviewer`, `frontend-reviewer`, `code-reviewer`); PostToolUse hook auto-rebuilds `www/` on frontend edits.

### Changed
- `action.cgi` — three new commands: `wifi_get_ssid` (read-only, CSRF-exempt), `wifi_set_config`, `wizard_reset`.
- `deploy` skill — now diffs from `.claude/.last-deploy-sha` instead of `HEAD` so committed-but-undeployed files are always included.

### Fixed
- `wizard.cgi` — `applyConfig()` now checks `response.ok === true` before showing the success screen; previously any HTTP 200 was treated as success.
- `wizard.cgi` — MQTT user/password sanitized with `tr -cd` before writing to config (downstream sourcing safety).
- `wizard.cgi` — `renderSummary()` now escapes MQTT fields with `esc()` before inserting into `innerHTML`.
- `conf-import.cgi` — `set_conf()` escapes backslashes via `sed` before passing values to `awk -v` to prevent `\n`/`\t` expansion.
- `conf-import.cgi` — uses `expr` for arithmetic throughout (no `$((...))` bash-ism).
- `action.cgi` `wifi_set_config` — temp file cleaned on `mv` failure to avoid leaving stale files on FAT32.
- `action.cgi` `wifi_get_ssid` — uses `[ \t]` in awk instead of `[[:space:]]` for Busybox compatibility.

---

## [1.2.0] — 2025 — *Elite Edition*

### Added
- Full rewrite of the web dashboard as a single-page tabbed UI (Dashboard, Video, ISP, Automation, Network, System) using Bulma 1.0.2.
- 100% custom SVG iconography — no icon font CDN dependency.
- **Elite Optimization Presets** — one-click tuning for `Frigate Balanced`, `Universal H264`, and `Maximum Performance`.
- **Safety Snapshot** — save and restore "Known-Good" configuration checkpoints.
- **Privacy Shield / Stealth Mode** — one-click isolation of all outbound traffic paths.
- **CPU scaler** daemon — dynamically adjusts stream resolution/fps under load.
- **Service watchdog** — monitors RTSP and ONVIF processes; auto-restarts with backoff, alerts via MQTT.
- **RTSP deep health check** — detects GOP stalls, not just process liveness.
- **MQTT bridge** (`mqtt-bridge.sh`) — structured telemetry, motion events, system health; Home Assistant MQTT discovery.
- **Firmware update checker** — semantic version comparison against remote manifest, shown as dashboard notification.
- **SD write preflight** — checks available space and write speed before starting recording or timelapse.
- **Log-level filtering** — configurable verbosity per daemon without restarting.
- **Configuration editor** (`configeditor.cgi`) — in-browser editing of raw `.conf` files with validation.
- **Config profiles** (`config_exchange.cgi`) — save, load, and share named configuration presets.
- **CSRF protection** — per-boot token, enforced on all mutating CGI commands; read-only commands explicitly whitelisted.
- Zero-fork state polling — replaced shell `date` subprocesses with an inline ISO 8601 formatter in awk.
- Frontend source-of-truth enforced: `frontend/src/` → `www/` via `npm run build:web`; `npm run check:web` is a CI gate.

---

## [1.1.x] — Legacy

- Two-way audio (listen + PTT via HTTPS mic API).
- Timelapse studio with schedule management.
- Telegram bot daemon for motion notifications.
- Remote Syslog forwarding.
- LED granular control (front activity LED + IR LEDs).
- ONVIF support.
- Memory guard daemon (OOM prevention, configurable thresholds).
- Storage cleanup daemon (auto-prune recordings at threshold).
- FTP server controlscript.
- Email notifications (sendPictureMail).
- Night mode auto-detection daemon.

---

## [1.0.0] — Initial release

- Cloud-free MicroSD boot.
- RTSP streaming via `v4l2rtspserver`.
- lighttpd web server with CGI.
- Motion detection integration.
- Basic web UI.
