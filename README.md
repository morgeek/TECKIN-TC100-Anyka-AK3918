# TECKIN TC100/TS100 (outdoor version) — free firmware

Free, local-only firmware (Linux 6.18 LTS) for the **TECKIN TC100 / TECKIN Click / TS100 (in progress)** indoor camera. It replaces the cloud
app with a camera that lives on your own network: a video stream for Frigate or any recorder, a live view in the browser,
Home Assistant, ONVIF and recording to a microSD card. No cloud, no account; by default the only connection the camera
opens to the internet is the clock (NTP, the server is a setting).

You install it by **copying files to a microSD card and powering the camera on**. No cable, no soldering, no need to open
the camera.

![Dashboard](docs/screenshots/dashboard-dark.png)

<sub>Every screenshot shows a test pattern instead of the camera image, and example addresses.</sub>

**Interactive UI preview:** [Explore the web interface live](https://morgeek.github.io/TECKIN-TC100-Anyka-AK3918/) (desktop & mobile, light & dark themes, no camera needed).

**Guides:** [Installation guide](docs/install.md) · [Guide d'installation (français)](docs/install.fr.md) ·
[Known issues](docs/known-issues.md) · [Changelog](CHANGELOG.md) · [Contributing & UART](CONTRIBUTING.md)

**Current release:** [3.6.0](https://github.com/morgeek/TECKIN-TC100-Anyka-AK3918/releases/tag/v3.6.0) (2026-12-26), validated on both test cameras (`IPCAM1` on native **F7 A/B** flash, `IPCAM2` on **F6** flash; 12 h soak, zero drops, zero kernel errors). A camera on 3.5.x, 3.4.0, 3.3.0, 3.2.x or 3.0.x updates from its web page (*Check for update*, or the signed `tc100-3.6.0-update.tar`) and keeps all its settings. What changed: [release notes](v3/install/RELEASE-NOTES.md) · [changelog](CHANGELOG.md).

What 3.6.0 brings on top of 3.5.0:
- **Modular architecture (`REF-01`..`REF-05`)**: RTSP (`src/tc100rtsp/`, zero warnings), ONVIF (`src/onvifd/`), MQTT (`scripts/mqtt.d/`), CGI (`scripts/state.d/`, `scripts/action.d/`), and Web UI (`src/webui/settings/`).
- **Linux 6.18.67 LTS sole kernel (`REF-06`)**: retired Linux 6.6 (archived at `archive/kernel-6.6`).
- **Light/dark Web UI contrast fixes (PR #24)** and 27 retired legacy `boot.conf` keys (`migrate-360-unused-keys.sh`).
- **F7 A/B flash partition support** (backward-compatible with F6, zero U-Boot change): `stack_a`/`stack_b` 1,852 KiB each + 64 KiB `cfga`/`cfgb` ([plan-f7-partitions.md](docs/linux-port/plan-f7-partitions.md)).
- **CI & tests**: `build/musl` cache (< 2 min builds), GitHub Actions SHA bumps (#19–#23), `smoke-check.sh --full`, split `test_tc100rtsp*` & `test_regressions*` suites.

Previous major release ([3.5.0](https://github.com/morgeek/TECKIN-TC100-Anyka-AK3918/releases/tag/v3.5.0), 2026-12-12) highlights:

- **Short video clips** (4 s) in the motion alerts to Telegram and the webhook (off by default).
- **Wi-Fi by QR code:** show your phone's *Share Wi-Fi* code to the camera, no typing.
- **One-click update from the web page:** *Check for update*, then *Download and verify* (signed package, you confirm the install).
- **Timelapse** to the microSD card, with a daily export to a WebDAV / Nextcloud server (optional).
- **MQTT 5** with automatic fallback to MQTT 3.1.1 (`MQTT_PROTOCOL` = `auto`, `5` or `3.1.1`).
- **WireGuard VPN** built in, with a QR code for the phone; **Fleet** card for all the TC100 cameras of the network.
- **Smarter detection:** named motion zones, a tripwire line, a filter for light changes; presence **schedules** run by the camera itself.
- **ONVIF event push** for NVRs, Telegram quick commands, alert pictures and clips to S3 / MinIO, off-site configuration backup.
- **Newer base:** Linux 6.18.67 LTS, Mbed TLS 4.1 LTS (supported until 2029) with **TLS 1.3** on HTTPS; `curl` is gone from the image.
- **Six web UI languages** and an installable app that also works with a password set.
- **Fixes:** a full login-lockout table no longer locks everybody out, the SD-card mode runs MQTT, Telegram and FTP
  again, and the web update keeps the flash backups on the install card when it is in place.

To try it **without touching the flash**, use the SD card in trial mode (`ESSAI.txt`, see step 3 below and
[the installation guide](docs/install.md#3-first-start-trial-mode-only-the-boot-settings-are-changed-after-a-backup)):
take the card out and the camera starts its original firmware again. Then tell us how it went in an issue.

---

## What you get

- **100% free hardware video encoding**: live H.265 and H.264 main streams (1080p or 720p), 640x360 H.264 sub-stream, and
  hardware JPEG snapshots encoded directly on the ASIC core without a single proprietary vendor library, running under the
  system's native `musl` C library.
- **Video over RTSP**: a 1080p or 720p main stream (H.265 or H.264) and a 640x360 sub-stream for detection, over TCP or UDP, with
  the microphone as a direct ALSA audio track.
  `rtsp://CAMERA-IP:554/video0_unicast` (main) and `rtsp://CAMERA-IP:554/video1_unicast` (sub).
- **Live view in the browser**: low-latency WebRTC (WHEP) when the browser supports it, otherwise smooth HTML5 video;
  a 2x2 multi-view page for up to 4 cameras; still pictures for Home Assistant. The web interface is installable as an
  app (PWA: Chrome/Edge "Install", Safari "Add to Home Screen"; no offline mode). Chrome may refuse to install over HTTPS
  with the self-signed certificate until it is trusted, and over plain HTTP it offers installation only on `localhost`.
- **ONVIF** (Profile T: discovery, events, two-way audio; port 8081, verified with UniFi Protect). Off by default: switch it on in Services.
- **Read-only API token** (optional, revocable): Prometheus, Home Assistant or a script read the metrics, the snapshot
  and the state commands with `Authorization: Bearer`, without the admin password (docs/api.md).
- **MQTT and Home Assistant**: automatic discovery of about 50 entities (Wi-Fi signal, light, sound, night mode, SD
  card, LEDs...), commands from Home Assistant, chime and siren.
- **Frigate**: a configuration ready to paste, generated by the camera itself.
- **Recording on the microSD card** (off until you switch it on): MP4 files with sound, by default only while Frigate is
  not receiving the video (a backup for network cuts), or all the time, or on motion.
- **Timelapse** (off until you switch it on in Services): pictures to the microSD card at an interval, with an accelerated player in the browser.
- **Day and night** with IR LEDs, privacy masks, motion zones, live image tuning.
- **Kept up to date and hardened**: Linux 6.18 LTS (6.18.67 in 3.5.0), current BusyBox, Dropbear (ssh) and Mbed TLS 4.1 LTS; signed updates
  (required by default since 3.4.0), checked before anything is written; ONVIF, WebRTC, mDNS and log forwarding run without root; each
  release lists its components and their known CVEs.
- **HTTPS on by default** (since 3.2.2; `https://CAMERA-IP/`, port 443; `tc100-httpsd`, TLS 1.3 / 1.2, ChaCha20-Poly1305, ~0.2 % CPU /
  ~1 MB RAM) with a self-signed leaf certificate downloadable from *Diagnostics* (or custom certificate import), and a `Host` check against DNS
  rebinding (since 3.4.0; extra names in *Settings → Security*). Plain HTTP on port 80 stays available, and
  HTTPS can be switched on or off in *Services* (or `HTTPS=1` / `HTTPS=0`).
- **Easy to run**: setup wizard, six languages (English, French, Spanish, German, Brazilian Portuguese, Simplified Chinese; automatic from the browser), light and dark theme, phone layout, **updates from the web page**
  (no SD card needed), backups, diagnostics, Wi-Fi rescue access point, safe mode after repeated crashes.

The full list is in [docs/linux-port/internals.md](docs/linux-port/internals.md#full-feature-list).

| | |
|---|---|
| ![Live view](docs/screenshots/live-view-dark.png) Live view | ![Integrations](docs/screenshots/settings-integrations.png) Settings → Integrations |
| ![Recording](docs/screenshots/settings-recording.png) Settings → Recording | ![Phone](docs/screenshots/dashboard-mobile.png) On a phone |

More screenshots: [gallery](docs/linux-port/internals.md#screenshots).

### Vendor firmware or this firmware

| | Vendor firmware (TECKIN V1.1.41) | This firmware (3.6.0) |
|---|---|---|
| **Operating system** | Linux 3.4.35 (2012, no longer maintained since 2016), uClibc 0.9.33.2 | Linux 6.18 LTS, musl, current BusyBox, Mbed TLS 4.1 LTS, built-in WireGuard VPN |
| **Video encoding** | closed vendor libraries | free code on the hardware encoder: H.265, H.264 and JPEG, no vendor library |
| **Watching the camera** | the TECKIN phone app, through the vendor's cloud | RTSP (main stream + sub-stream), live view in any browser (WebRTC), ONVIF Profile T (PullPoint + Push) |
| **Account and internet** | vendor account and cloud needed | no account, no cloud; by default only the clock (NTP) goes out |
| **Home Assistant** | no | MQTT 5 (with 3.1.1 fallback), automatic discovery (~50 entities), commands, chime, siren, schedules |
| **Frigate or another recorder** | no local stream | RTSP streams, and a Frigate configuration made by the camera |
| **Recording on the microSD card** | through the app | MP4 with sound (failover, continuous or on motion), timelapse, daily export to WebDAV / Nextcloud or S3 / MinIO |
| **Notifications** | app push, through the cloud | Telegram (with quick commands), ntfy, webhooks, Home Assistant, S3 / MinIO, optional 4 s MP4 video clips |
| **Web interface** | none | full web interface: setup wizard, settings, diagnostics, Fleet & 4-camera view, phone layout, six languages (en, fr, es, de, pt-BR, zh-CN; [translating](docs/translating.md)), installable app (PWA), Wi-Fi setup by QR code |
| **Firmware updates** | through the app, when the vendor publishes one | one-click *Check for update* + *Download and verify* from the web page; signed packages checked before writing; settings kept |
| **Security** | closed, not auditable | open source; HTTPS (TLS 1.3 / 1.2) by default, custom certs, services without root, SSH with keys, read-only API token, CVEs listed per release |
| **Installation and way back** | factory | from a microSD card, without opening the camera; flash backup kept on the card for the way back |

Translations are welcome: see the [translation guide](docs/translating.md).

<sub>The vendor column describes the firmware found on the project's test cameras (V1.1.41); the TECKIN app may differ
between versions.</sub>

---

## Quick start

You need a TECKIN TC100, a **microSD card of at least 256 MB**, and a computer. Full details, with what you should see at
each step, in the **[installation guide](docs/install.md)** ([en français](docs/install.fr.md)).

1. **Download** `tc100-<version>-sd.zip` from the
   [releases](https://github.com/morgeek/TECKIN-TC100-Anyka-AK3918/releases).
2. **Format the card FAT32** and **unzip the package to the root of the card** (the folders `wifitest`, `tc100test`,
   `tc100-3`... must be visible directly on the card). Edit the shipped `wifi.txt` at the root if needed (left untouched
   with empty values, it is ignored). Always eject the card cleanly before removing it.
3. **Try it first (recommended):** rename `ESSAI.txt.example` to `ESSAI.txt` (or create an empty `TRIAL.txt`) at the root of the card. The firmware
   then runs from the card only (only the boot settings are changed, after a backup to the card); take the card out and
   the camera starts its original firmware.
4. **Card in the switched-off camera, power on, wait.** Blue LED blinking = working; red LED on = stopped, the reason is
   in `tc100-3/STATUS.txt` on the card.
5. **Open https://tc100/** (or `http://tc100/`, or the address written to `tc100-3/ADRESSE.txt` / shown by your router; accept the self-signed certificate once) and follow the **setup wizard**. It asks you to choose a new
   password: the default one is public.
6. **Install into the camera** (without `ESSAI.txt` the card does it by itself; in trial mode use Settings → Update &
   backup → *Install to flash*). From then on the camera runs without the card and updates from the web page.

**Already on 3.0.x, 3.2.x, 3.3.0, 3.4.0 or 3.5.x?** Settings → Update & backup → Firmware update with `tc100-3.6.0-update.tar`: about 2
minutes, all settings kept. Use only the file named `tc100-<version>-update.tar` (the signed package); a file ending in
`-update-unsigned.tar` is the same build before signing and a camera refuses it. On a trial card (`ESSAI.txt`) the web login is `root` / `pass`.

---

## Is it safe? The way back

- The camera is identified before anything is written; a camera the firmware does not recognise is **left untouched**
  (red LED, reason on the card).
- The bootloader (U-Boot), the radio data (`mac`) and the camera's identity are **never written**. Before anything is
  written, the whole original flash is saved to the card and checked; every partition written is read back.
- **The way back:** keep the card. Rename `tc100test/c66.img.installed` to `c66.img`, add an empty `RESTAURER.txt` at
  the root, power on: the camera writes its original firmware back (about 10 minutes). This restore has not been run on a
  camera yet: keep your own copy of `flash-stock.bin` as well. See the
  [installation guide](docs/install.md#7-the-way-back-to-the-original-firmware).
- **Safe mode:** after 3 short runs in a row (crash, watchdog), the camera starts only the Wi-Fi, the web page, ssh and
  the reset button so you can update or fix it without a serial console.
- Tested on **two cameras of the same hardware variant** (3.5.0 validated on both cameras). Not covered yet: other hardware variants, and a power cut
  during the one small write to the boot settings at the very start (do not unplug the camera during the first two
  minutes). Details and limits: [full text](docs/linux-port/internals.md#is-it-safe-full-text).

Use it only if you accept these limits. It is a hobby project, provided as is.

---

## Home Assistant and Frigate

1. In the wizard (or Settings → Integrations) pick the profile **Frigate + Home Assistant** and enter your MQTT broker.
2. **Give each camera its own name** (Settings → Network → Hostname), or two cameras merge into one Home Assistant
   device.
3. Home Assistant finds the camera by itself (MQTT discovery).
4. Frigate: Live view → More tools → Diagnostics gives a configuration to paste. It never contains the camera password:
   set the variable `FRIGATE_RTSP_PASSWORD` in Frigate's environment.

Details, still image setup and commands: [docs/linux-port/internals.md](docs/linux-port/internals.md#home-assistant-and-frigate-details)
and [docs/api.md](docs/api.md). Two-way audio: [docs/two-way-audio.md](docs/two-way-audio.md).

Local AI vision (blueprint that sends snapshots to a local model and notifies from Home Assistant): [docs/ha/README.md](docs/ha/README.md).

---

## Limits, and what is not included

- **HTTPS on by default since 3.2.2** (self-signed certificate: the browser warns once,
  downloadable from *Diagnostics*); plain HTTP on port 80 remains available. Either way, use the camera on your own
  network and never forward its ports from the internet. A [reverse proxy](docs/linux-port/internals.md#https-with-a-reverse-proxy) in front still works.
- Only the 1080p or 720p main stream and the 640x360 sub-stream are supported (no other sizes).
- Only one hardware variant is officially validated so far (JX-F23 sensor, RTL8188FU Wi-Fi, 8 MiB flash):
  [hardware variants](docs/hardware-variants.md).
- Speaker playback is confirmed; browser push-to-talk and ONVIF/RTSP two-way audio backchannel are still in camera qualification.
- By day in low light the camera drops to 10 fps on purpose (15 or 20 is a setting).
- At night the main stream stays under 900 kbit/s: the sensor noise of a dark room would otherwise fill the whole
  bit rate. The night picture is a little softer; `RTSP_NIGHT_KBPS=0` in `rtsp.env` removes the ceiling.
- The default web password is public until you change it; a banner reminds you.

The up-to-date list is [docs/known-issues.md](docs/known-issues.md).

---

## Other brands and compatible hardware

The Anyka AK3918EV300 is used in many budget Wi-Fi cameras sold under other names (Tuya, V380, ESCAM, generic mini
cameras...). This firmware may run on some of them with small changes; they usually differ by image sensor, Wi-Fi chip,
flash size or GPIOs. The installer checks the board profile (`v3/board/*.conf`) and **never writes the flash of a board
it does not know**: try such a camera in trial mode from the card, or send its hardware inventory
(`v3/install/inventory.sh`) to help add a profile. See [docs/hardware-variants.md](docs/hardware-variants.md).

**TECKIN TS100:** it has the same board as the TC100. Since 3.2.3-rc2 (and in every release from 3.3.0) it gives its
picture in trial mode from the card with no manual step ([issue #18](https://github.com/morgeek/TECKIN-TC100-Anyka-AK3918/issues/18)). No
TS100 has been installed to the flash yet: its U-Boot is not one the automatic install knows, so stay in trial mode.

**Test your camera:** the trial from the card writes a compatibility report (one verdict per function), and the web
page *Hardware -> Compatibility check* guides you through what it cannot see or hear (LEDs, IR-cut filter, speaker,
button). Send it with the *Hardware compatibility report* form. Tested cameras and how to test:
[docs/compatibility.md](docs/compatibility.md).

---

## Getting help

- Read the [troubleshooting section](docs/install.md#8-troubleshooting) of the installation guide.
- Open an [issue on GitHub](https://github.com/morgeek/TECKIN-TC100-Anyka-AK3918/issues/new/choose); for an unknown
  camera variant use the *Hardware inventory* form and attach `tc100-inventory.txt` (see the guide).
- Never post your password, your Wi-Fi password or `tc100-3/backup/flash-stock.bin` (the copy of your camera's memory).
- **Security issue?** Do not open a public issue: see [SECURITY.md](SECURITY.md) (private report on GitHub).

---

## For developers

Kernel patch series, build and CI, test loop, status and open items: **[docs/linux-port/README.md](docs/linux-port/README.md)**.

Technical material that used to be in this README (flash layout, how it works, the hardware and OpenIPC, where the
project comes from, repository structure, HTTPS reverse proxy, the full feature list) is in
**[docs/linux-port/internals.md](docs/linux-port/internals.md)**. HTTP API: [docs/api.md](docs/api.md).

Licence: GNU General Public License version 2 ([LICENSE](LICENSE)); third-party code keeps its own licence
([CREDITS.md](CREDITS.md)). The project began as a fork of
[TECKIN-TC100-Anyka-AK3918-camera-hacks](https://github.com/ThatUsernameAlreadyExist/TECKIN-TC100-Anyka-AK3918-camera-hacks)
and follows [OpenIPC](https://openipc.org)'s approach to the flash design.

---

*Local only. No cloud. Your camera, your network.*
