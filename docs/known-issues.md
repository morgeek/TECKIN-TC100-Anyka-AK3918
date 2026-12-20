# Known issues and platform notes

Moved out of the README in 2.0.0. History of every fix: [CHANGELOG.md](../CHANGELOG.md).

## SD mode: `/mnt/bin/busybox` (SD-BUSYBOX, fixed on `main` and `DEV`, verified on `DEV` rc3)

In SD mode (trial from the card) `/mnt/bin/busybox` was the uClibc busybox of the 2.x era, which 3.x cannot run
("not found"): MQTT, the Telegram bot, FTP, the syslog forward, the memory guard, the NTP sync of the wizard and of
*Settings -> System*, and the periodic jobs (crontab `run-parts`) failed. All releases since at least 3.2.2; **the flash
is not affected** (there the file is a link to `/bin/busybox`). The scripts now call `/bin/busybox`, and a saved crontab is
rewritten at boot. Test-queue `SD-BUSYBOX`.

## 3.5 (Linux 6.18.67 LTS — current stable release `v3.5.0`)

State as of 2026-12-20 (`v3.5.0` published on 2026-12-13; both reference cameras IPCAM1 and IPCAM2 flashed and soaked):
- **Qualification status:** validated on both cameras from SD trial and flash (IPCAM1 `19.6+ h` and IPCAM2 `18.6+ h`
  on `rc13`, `recette` 44 PASS / 0 FAIL on IPCAM2, 10/10 silent restarts on IPCAM1, 0 video drops, 0 kernel errors,
  WireGuard `wg0`, S3/MinIO SigV4, Fleet, MQTT 5, ONVIF Push, TLS 1.3 default on HTTPS, `NETGUARD-REPROBE5` 5-min Wi-Fi
  chip reset); details in [linux-port/test-queue.md](linux-port/test-queue.md).
- **Kernel & base:** Linux `6.18.67` LTS (supported until Dec 2028) built with `CONFIG_LD_DEAD_CODE_DATA_ELIMINATION`
  and native WireGuard, Buildroot `2025.02` LTS, Mbed TLS `4.1.2` LTS (PSA Crypto API, supported until 2029) with **TLS 1.3
  enabled by default** (`HTTPS_TLS13=0` reverts to TLS 1.2). `curl` and `FETCH_CURL` are removed; `/mnt/bin/curl` is
  `tc100-fetch`.
- **Memory:** ~11.6–12.2 MB `MemAvailable` on IPCAM1 (with WireGuard, schedules and Mbed TLS 4.1 active) and
  ~14.3–14.4 MB on IPCAM2, flat after warm-up; 0 compaction stalls, 0 CMA failures.
- **Motion alert clips (`NOTIFY_CLIP=1`):** clips are cut directly from the secondary stream without re-encoding; the
  secondary stream must be enabled and set to **H.264** (if disabled or H.265, the log records `no-h264-sub`).
- **Presence schedules:** a schedule row referencing a presence profile (`present` / `away` / `night`) that has never
  been saved is refused until that profile is configured.
- **Wi-Fi QR code (`QR_WIFI`):** supports WPA/WPA2 with a password on 2.4 GHz only (open and WPA3-only networks are
  refused in v1).
- **Minor watch item:** one isolated stuck `TERM` of `tc100_rtsp` seen once on IPCAM1 immediately after a 10-minute
  Wi-Fi outage during `rc13` testing (not repeated since).

## 3.4 (Linux 6.6.163 LTS)

State as of 2026-12-06 (release `3.4.0`; both reference cameras IPCAM1 and IPCAM2
flashed and soaked 14+ hours with 0 frame drops, 0 dmesg errors, ~16–17 MB RAM free, `stack.sqfs` ≈ 1.46 MiB on F6):
details and results are in [linux-port/test-queue.md](linux-port/test-queue.md):
- **Qualification status:** core areas are validated on both devices (Linux `6.6.163` LTS until Dec 2027, Buildroot `2025.02.20` + slimmed Mbed TLS `3.6.7` LTS until Mar 2027 — see [LTS maintenance & 2027 `v3.5.0` roadmap](linux-port/lts-maintenance.md), native HTTPS `tc100-httpsd` on by default with leaf cert and DNS rebinding `Host` guard, `PRIVDROP=1`, Ed25519 signature enforcement `UPDATE_REQUIRE_SIG=1` default, I2C bus fixed at 117 kHz via patch `0031`, fast ISP teardown via patch `0032`, zero oops/drops/3D-NR overflows across overnight soaks). The planned seven-day soak was cancelled by the owner on 2026-11-09, so it has no pass result.
- **Free Video Encoder:** 100% free hardware encoder (`src/h265enc/freeenc.h`) built against `musl` with `libakuio`.
  No proprietary vendor `.so` libraries are loaded or stored in SPI flash. Supports H.265/H.264 at 1080p and 720p,
  and H.264 at 360p sub-stream. Per-CTB static skip / `+QP` map (`RTSP_QP_SKIP=1` default = night only, `0` = off,
  `2` = day+night; configurable in *Settings → Streams → Main stream → Advanced encoding*) is validated overnight on both
  cameras (~34 kbit/s quiet-night bitrate, `0` drops).
- **Multi-client RTSP streaming:** Asynchronous sender thread (`RTSP_SENDER_THREAD=1`) is available as an opt-in to keep
  socket sends out of the capture/encode loop. It remains off by default pending a recorded pass of the four-client
  throughput and one-hour mixed TCP/UDP criteria; changing the default requires a separate follow-up.
- **Presence modes (#65):** core HTTPS flow (`PRES-01`) verified on IPCAM2 (`action.cgi`, non-configured profile rejected, `night` profile saved/applied/restored cleanly to `custom`; reboot persistence and HA UI click remain optional). Home Assistant
  lists the fixed profile choices; save a profile in camera Settings before applying it. The displayed state is the
  selected profile and returns to Custom after a controlled setting is changed manually.
- **Colours:** slightly warm; the software white balance of the video server corrects them (on by default). The
  image processor's own white balance on its live statistics gave a blue cast and is not used
  (`ak_isp.awb_live=1` to try it).
- **Wi-Fi after a warm reboot:** the Wi-Fi chip sometimes failed to power on (no `wlan0`). 3.0.1 recovers it by
  itself (`scripts/wifi-recover.sh`: probe again, power cycle through GPIO 11, one clean restart if needed); a power
  cut remains the last resort. Background tasks in housekeeper are run with `nice -n 10` to avoid scheduling stalls on
  the Wi-Fi USB driver.
- **Intermittent Wi-Fi ping loss:** bursts have been recorded, including one 90% loss sample on IPCAM2 followed by clean
  samples. A two-hour diagnostic run did not show the USB interrupt or Wi-Fi receive counters freezing; the cause is
  still unresolved and may be on the access point / LAN / ICMP path. Normal association and transfers work. The ~8 s
  downstream stalls of one camera were the camera's own TX aggregation (A-MPDU) sessions: off by default since 3.0.1
  (`WIFI_AMPDU_TX=0` in `boot.conf`).
- **Speaker and talk:** speaker playback works, and browser HTTPS push-to-talk (`upload_audio.cgi` with `X-CSRF-Token`)
  returned `200 OK` on IPCAM2 with `rtsp-h26x` staying `HEALTHY`. End-to-end ONVIF/RTSP backchannel talk from
  go2rtc / Frigate / Home Assistant (P4) still needs camera qualification. The audio-duck code mutes the
  microphone while the speaker plays (`RTSP_AUDIO_DUCK=1`).
- **Day / night:** anti-flapping minimum switch delay defaults to 180 s; optional dynamic 720p night mode (`NIGHT_720P=1`)
  can drop resolution at night for higher SNR and lower bitrate. In a dark room the sensor noise at high gain used to
  fill the whole main bit rate (~1600 kbit/s) all night; since 3.0.2-rc8 the main stream stays under 900 kbit/s at
  night (`RTSP_NIGHT_KBPS`, 0 in `rtsp.env` = no ceiling), with a slightly softer night picture (accepted by the owner
  after a night on 2026-11-26).
- **Storage:** in-camera FAT32 format action available in Settings (`scripts/sd-format.sh`) with 32 KB clusters for smooth
  long-term video recording without card exhaustion.
- **Memory:** `MemAvailable` about 17 MB while one client streams at 25 fps (measured 2026-11-14, 9600K encoder pool). The
  2026-11-11 background capture (3.0.0, one RTSP client per camera) read about 23 MB. `MemTotal` is 59436 kB (IPCAM2, 2026-10-30).
- **Privacy mode:** fixed since `3.3.0` (`W1-PRIVFILL`, full-frame ISP black mask at full 25 fps / ~1 ms CPU overhead).
  Set `RTSP_PRIVISP=0` in `rtsp.env` only if you need the legacy CPU fill fallback.
- **The way back to the original firmware (`RESTAURER.txt`) has not been run on a camera yet:** only its checks have.
  Keep your own copy of `tc100-3/backup/flash-stock.bin`.
- **Other cameras:** only the TC100 is validated with a flash install. The TECKIN TS100 (same board) works in trial mode
  from the card with 3.2.3-rc2; the TC100 batch with the July 2020 U-Boot runs the trial too. Status and how to test a
  camera: [compatibility.md](compatibility.md).
- **Logs with no SD card:** the web page (Logs) or ssh; the saved logs need a card.
- **Picture right after a boot:** once (rc20) the picture stayed almost white for several minutes after a reboot,
  then the exposure settled by itself. Not seen again since (owner, 2026-11-04): treated as an isolated case.
- **Wi-Fi country & Time zone:** the setup wizard prompts for both local time zone (POSIX TZ rule) and Wi-Fi regulatory
  country (`WIFI_COUNTRY`), unlocking channels 12-13 and proper regulatory transmit power automatically.
- **Frame rate in low light:** configurable via `LOWLIGHT_FPS_VALUE` (10, 15, or 20 fps) with proportional sensor exposure scaling.
- **MQTT and Telegram settings:** the MQTT user / password and the Telegram token / chat id cannot hold spaces,
  quotes or `$ ` \ ; & | < > ( )` (the files that hold them are read by shell scripts). Use other characters.
- **Telegram without an SD card (3.4.0):** notifications and bot replies failed on a camera with no SD card (the
  upload path needed a file on the card). Fixed after 3.4.0 by sending through `tc100-fetch`; the fix is on `main` and
  `DEV` and comes with the next release (test-queue `TELEGRAM-FETCH`).
- **Web UI responsiveness:** immutable binary versions and short-lived device states are cached in RAM (`/tmp/`), avoiding
  slow repeated SquashFS decompression loops.

The 2.x-era notes (remote syslog 2.1.5, reading the camera logs 2.1.2, the 2026 bring-up fixes, the `tr(1)` platform constraint of the 2.x busybox) moved to [linux-port/history.md](linux-port/history.md#2x-known-issues-history).

## Changes shipped in 3.5.0 (upgrade notes from 3.4.x)

Everything below shipped in **`v3.5.0`** (2026-12-13, Linux `6.18.67` LTS). Details:
[CHANGELOG.md](../CHANGELOG.md), [linux-port/test-queue.md](linux-port/test-queue.md),
[linux-port/upgrade-3.5/mbedtls4.md](linux-port/upgrade-3.5/mbedtls4.md).

What changes when upgrading from `3.4.0`:
- **Linux 6.18.67 LTS** (supported until December 2028) with dead-code elimination (`CONFIG_LD_DEAD_CODE_DATA_ELIMINATION`) and **WireGuard built in** (`CONFIG_WIREGUARD=y`, `WG_ENABLE=0` by default; `wgctl` netlink helper).
- **Mbed TLS 4.1.2 LTS only** (supported until March 2029): `tc100-httpsd` (now with **TLS 1.3 enabled by default**, `HTTPS_TLS13=0` reverts to TLS 1.2), `tc100-whep` and `tc100-fetch` use it through the PSA API.
- **curl and libcurl are gone, and so is the `FETCH_CURL` switch of `boot.conf`** (it only applied to `3.4.x`).
  `tc100-fetch` is the only HTTP(S) client, and `/mnt/bin/curl` runs it. Anything that needed real curl (for example
  `rtsp://`, `mqtt://` or `-F` uploads) now fails with exit code 2 and one line in `/tmp/logs/tc100-fetch.log`. The legacy
  curl `mqtt://` subscription of the MQTT bridge falls back to polling.
- **Six web UI languages** (English, French, Spanish, German, Brazilian Portuguese, Simplified Chinese), chosen with a
  language selector that replaces the EN/FR toggle. The new translations are machine-made and need review.
- **New, off by default or opt-in:** WireGuard VPN (`WG_ENABLE=0`), weekly presence schedules (`SCHEDULES_ENABLE=0`),
  Fleet multi-camera mDNS card (`FLEET_ENABLE=0`), alert pictures to S3/MinIO via AWS SigV4 (`NOTIFY_UPLOAD_SIGV4`),
  custom HTTPS certificate import, motion false-positive filter (`MOTION_FILTER=0`), active security alerts
  (`NOTIFY_SECURITY=0`), ONVIF WS-Addressing event headers, timelapse (SD card only, never flash or RAM), local AI vision
  for Home Assistant (best shot over MQTT, blueprint in [ha/](ha/)), installable web app (PWA), ready-to-paste go2rtc
  and Scrypted snippets in Diagnostics.
- **Wi-Fi by QR code** (test-queue `QR-01`): the reset button held 3-7 s (with the rescue access point) or the boot of a
  camera with no network configured opens a 60 s window; show a phone's *Share Wi-Fi* QR code to the lens. Limits of
  this first version: WPA/WPA2 with a password only (open and WPA3-only networks are refused; a WPA2/WPA3 mixed network
  works), no `"` or `\` in the SSID or password (as the web page), 2.4 GHz only (a 5 GHz-only network fails and is undone
  after 60 s), the 640x360 sub picture limits long codes (fill the phone screen, 20-40 cm, lit room; the IR light at
  night washes out a screen). `QR_WIFI=0` in `boot.conf` turns it off.
- **Kernel:** the memory guards are removed and patch `0013` is dropped.
- **Telegram** works through `tc100-fetch`, and **`crond` duplication** (`[crond-dup]`) is fixed (both are also on `main`).
