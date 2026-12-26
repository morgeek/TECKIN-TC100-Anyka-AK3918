# 3.6.0 (draft for release)

Free firmware for the **TECKIN TC100** camera: Linux 6.18.67 LTS, RTSP H.264 / H.265 for Frigate or any NVR, MQTT 5 /
Home Assistant, local web interface, no cloud. Read **"Is it safe?"** in the
[README](https://github.com/morgeek/TECKIN-TC100-Anyka-AK3918#is-it-safe) first.

## What is new in 3.6.0
**Updating from 3.5.x, 3.4.0 or 3.3.0 keeps all settings.** Retired `boot.conf` keys are commented out automatically
and logged once in `/mnt/config/migrations.log`.

- **Modular architecture (`REF-01`..`REF-05`):**
  - `src/tc100rtsp/` split into focused modules (ISP, protocol, auth, audio, night, motion) with zero compiler warnings.
  - `src/onvifd/` split into 5 domain modules; `scripts/mqtt-bridge.sh` lazy-loads `scripts/mqtt.d/` (6 modules).
  - `state.cgi` / `action.cgi` split into `scripts/state.d/` (7) and `scripts/action.d/` (18).
  - `www/settings.html` split per tab under `src/webui/settings/`.
- **Linux 6.18.67 LTS sole kernel (`REF-06`):** retired the legacy 6.6 patch series (archived at tag `archive/kernel-6.6`).
- **Light/dark Web UI contrast fixes (PR #24 by linuxrrze):** improved readability across Multi-View, error headers,
  recordings timeline, active Settings/Logs items, motion heatmap labels, and update badge.
- **27 legacy `boot.conf` keys retired:** automatically commented out once by `migrate-360-unused-keys.sh`.
- **F7 A/B partition support (backward-compatible with F6, zero U-Boot change):** `ab-slot.sh`, `S39tc100-linux66`
  auto-fallback (`stack_a` -> `stack_b`), `update66.sh` inactive-slot target, `migrate-f6-to-f7.sh --check`, and
  `flash_budget.py --layout f7`. Validated live in SPI flash on `IPCAM1`; `IPCAM2` verified ready.
- **CI & tests:** `build/musl` cache (< 2 min firmware builds), GitHub Actions SHA bumps (#19-#23), `smoke-check.sh --full`,
  split `test_tc100rtsp*` & `test_regressions*` suites, and `ResourceWarning` cleanup.

## Upgrade
- **From 3.5.x / 3.4.0 / 3.3.0:** *Settings -> Update & backup -> Firmware update* with the signed
  `tc100-3.6.0-update.tar` (keeps all settings and stays F6-compatible automatically).

---

# 3.5.0

Free firmware for the **TECKIN TC100** camera: Linux 6.18 LTS, RTSP H.264 / H.265 for Frigate or any NVR, MQTT 5 /
Home Assistant, local web interface, no cloud. Read **"Is it safe?"** in the
[README](https://github.com/morgeek/TECKIN-TC100-Anyka-AK3918#is-it-safe) first.

## What is new in 3.5.0
**Updating from 3.4.0 or 3.3.0 keeps all settings.** New features are off by default unless noted. Validated on both
test cameras: from the SD card then the flash on the first, by direct web-style flash (no card) on the second; camera
acceptance bench with no failure, ten silent restarts in a row, settings kept.

- **Short video clips in alerts:** 4 s MP4 sent to Telegram, webhook, and optional S3 / MinIO upload about 5 s after the
  motion picture (*Settings -> Alerts*; requires the secondary stream enabled in H.264).
- **Wi-Fi by QR code:** hold the reset button 3-7 s, then show your phone's *Share Wi-Fi* code to the lens. A network
  that does not work is rolled back after 60 s. WPA/WPA2 with a password, 2.4 GHz only. `QR_WIFI=0` turns it off.
- **One-click signed update:** *Settings -> Update & backup -> Check for update*, then *Download and verify*. You still
  confirm the install. Only the signed package of this project is accepted.
  The web update now also keeps the flash backups on the install card when it is in place.
- **Timelapse & off-site backups (WebDAV / S3 / MinIO):** timelapse to the microSD card with an accelerated player in
  the browser, daily export to WebDAV / Nextcloud or S3 / MinIO (AWS SigV4), plus scheduled off-site configuration
  backups (excluding secrets).
- **WireGuard VPN:** native Linux 6.18 WireGuard (`wg0`) with simple setup and phone QR code generation
  (*Settings -> Network*).
- **Fleet dashboard:** LAN mDNS multi-camera overview showing status, RAM and drops, with remote privacy toggle and
  batch update check.
- **Smarter detection & autonomy:** named motion zones and tripwire line crossing, global-light / single-cell
  false-positive filter, autonomous presence schedules (`crond`), optional Away-mode siren, custom HTTPS certificate
  import, and LAN brute-force security alerts.
- **MQTT 5, ONVIF push & integrations:** MQTT 5 with automatic 3.1.1 fallback (`MQTT_PROTOCOL=auto`), custom OSD note
  over MQTT, ONVIF event push (`WS-BaseNotification`) and PullPoint, Telegram quick actions (`/siren`, `/privacy30`,
  `/snooze10`), digital zoom (ePTZ), *Recording Failover* entity, local AI vision blueprint, ready-to-paste go2rtc /
  Scrypted snippets, read-only API token, and a ready-to-import Grafana dashboard.
- **Six web UI languages:** English, French, Spanish, German, Brazilian Portuguese, Simplified Chinese (the new
  translations are machine-made: tell us what reads badly).
- **Newer base:** Linux 6.18.67 LTS (supported until Dec 2028), Mbed TLS 4.1 LTS (supported until 2029) with **TLS 1.3
  enabled by default on HTTPS** (`tc100-httpsd`, automatic TLS 1.2 fallback; `HTTPS_TLS13=0` in boot.conf reverts to
  TLS 1.2). **`curl` is
  removed**: `/mnt/bin/curl` is a small built-in client, and the `FETCH_CURL` setting no longer exists.
- **Faster Wi-Fi recovery:** when the camera stays connected to the Wi-Fi but cannot reach the router, the Wi-Fi chip is
  reset after 5 min (was 8), right after a reconnection that did not help; the restart stays the last resort at 15 min
  (`NET_GUARD_REPROBE_MIN`, 8 = the previous behaviour).
- **Settings reorganised:** a dedicated *Security* tab; *Time-lapse* under *Recording*; *Fleet* under *Tools*.
- **Fixes:** installable web app (PWA) with a password set; a full login-lockout table no longer locks everybody out;
  duplicate `crond` prevented (`[crond-dup]`); SD-card mode (trial) runs MQTT, Telegram, FTP and the periodic jobs
  again; Telegram works again without an SD card; update check handles `-rc` versions; HTTPS certificates are no longer
  refused by OpenSSL / Go clients 1 time in 256; Home Assistant switches no longer show "Unknown".
  Found in the 3.5.0 camera tests and fixed: configuration import and archive restore accept time zones with summer
  time again (e.g. French time); a schedule row for a presence profile that was never set up is refused when saved,
  with a message, instead of failing silently at its time; the MQTT OSD note keeps its upper case; the off-site
  configuration backup works with the camera's own `tar` and never carries secrets unless asked; the Away siren sounds
  even with no alert channel set; Fleet can use the camera's own password for the others.

## Upgrade
- **From 3.4.0 (or 3.3.0 / 3.2.x / 3.0.x):** *Settings -> Update & backup -> Firmware update* with the signed
  `tc100-3.5.0-update.tar` (about 2 minutes, the camera restarts by itself). On a camera that has the previous release you
  can use *Check for update* instead, once the signed file is attached to the release. With an SD card in the camera each
  partition is saved to it first; without a card the page asks you to confirm "install without a backup".
- **Try it without touching the flash:** unzip `tc100-3.5.0-sd.zip` on a FAT32 card, add `ESSAI.txt` (rename
  `ESSAI.txt.example`) at its root, power on. Take the card out and the camera starts its original firmware.
  Guide: [docs/install.md](https://github.com/morgeek/TECKIN-TC100-Anyka-AK3918/blob/main/docs/install.md).
- **The way back** is the same page with an older update file (3.4.0).

## Files in this release
- `tc100-3.5.0-update.tar`: the package for the web update, **signed**. Use this one. It is attached once the project
  has signed the release; until then cameras are not offered the update.
- `tc100-3.5.0-update-unsigned.tar`: the same build before signing. **Do not install it**: a camera that requires
  signatures (the default) refuses it.
- `tc100-3.5.0-sd.zip`: the install / trial package for the SD card. `tc100-3.5.0-inventory.zip`: only reads what your
  camera is made of.
- `SHA256SUMS.txt`, `MD5SUMS.txt`: checksums of the files. `sbom.cdx.json`, `sbom.md`, `cve-report.md`,
  `cve-report.json`: the components of the firmware and their known CVEs.

## Known issues
- The Mbed TLS 4.1 migration (HTTPS, WebRTC live view, downloads), the QR code and the clips are new and have had
  little time on cameras: report anything odd with Diagnostics attached.
- Without `curl`, anything that needs real curl (`rtsp://`, `mqtt://`, `-F` uploads in your own scripts) now fails with
  exit code 2 and one line in `/tmp/logs/tc100-fetch.log`.
- QR code: no `"` or `\` in the Wi-Fi name or password; a 5 GHz-only network fails and is undone after 60 s; the IR
  light at night washes out a phone screen.
- Only the JX-F23 / RTL8188FU hardware variant is validated; the TECKIN TS100 stays in trial mode.
- The web password is public until you change it. Full list: [known issues](https://github.com/morgeek/TECKIN-TC100-Anyka-AK3918/blob/main/docs/known-issues.md).

Full details, version by version: [CHANGELOG.md](https://github.com/morgeek/TECKIN-TC100-Anyka-AK3918/blob/main/CHANGELOG.md).

# Earlier releases

### What is new in 3.4.0
3.4.0 builds on 3.3.0 with two validated kernel improvements, a much smaller flash image (~1.46 MiB), stricter web
security defaults, night HEVC bitrate savings on by default, and web UI polish. **Updating from 3.3.0 / 3.2.x keeps
all settings.**

- **Faster I2C & teardown (kernel patches `0031`–`0032`):**
  - Fixes the AK39 I2C SDA delay mask (`0031`), restoring the sensor bus from ~7.3 kHz to **117 kHz (16× faster)**.
  - Replaces the fixed 500 ms sleep at ISP teardown with a bounded hardware poll (`0032`).
- **Smaller flash image (`stack.sqfs` ≈ 1.46 MiB, ~60% free on F6):**
  - Drops `curl`/`libcurl`/`libz`/`libatomic` from flash (`F3`, kept on SD for `FETCH_CURL=1`), slims Mbed TLS 3.6,
    minifies standalone CSS in the build tree, and trims the CA bundle (`F5`) to major global root CAs.
- **Night HEVC bitrate saver on by default (`RTSP_QP_SKIP=1`):**
  - Skips static CTBs at night (validated overnight on both cameras, quiet-night bitrate ~34 kbit/s with 0 drops).
    Configurable in *Settings → Streams → Main stream → Advanced encoding* (*Night only / Day and night / Off*).
- **Security defaults & controls:**
  - Leaf HTTPS certificates (`CA:FALSE`, 820-day validity, automatic upgrade of older certs), DNS rebinding `Host` guard
    (`HTTPSD_HOST_CHECK` / `HTTPSD_ALLOWED_HOSTS`) in both `tc100-httpsd` and `httpfront`, and `UPDATE_REQUIRE_SIG=1`
    by default — all controllable in *Settings → Security & update policy*.
- **Web UI polish:**
  - Accessible keyboard tab navigation, `#tab-*` URL persistence, `/` search shortcut, unsaved-changes guard, MSE live
    buffer trimming, Multi-View *Stop all* + JSON export/import, one-click *Copy* on Logs & Diagnostics, and playback
    keyboard shortcuts (`Space`, `←`, `→`).

### Older releases
3.3.0, 3.2.x and 3.0.x are described in the [changelog](https://github.com/morgeek/TECKIN-TC100-Anyka-AK3918/blob/main/CHANGELOG.md).

## Install (copy to a card, power on)

1. Download `tc100-<version>-sd.zip` below.
2. Take a microSD card of **32 GB or less** and format it **FAT32** (bigger cards come as exFAT, which the camera cannot
   read: format them FAT32 with a tool such as Rufus or `guiformat` on Windows, Disk Utility "MS-DOS (FAT)" on macOS).
3. Unzip **into the root of the card**: the card must show `wifitest`, `tc100test`, `tc100-3`, `www`... directly, not
   inside a folder (Windows "Extract all" proposes a folder: remove the folder name from the path).
4. Wi-Fi: open the file `wifi.txt` at the root of the card and fill in its two lines, `SSID=your network` and
   `PASSWORD=its password` (left empty, it is skipped). A camera already on Wi-Fi (TECKIN app, 2.x, or 3.x in its
   flash) keeps its network if you leave it empty.
5. Card in, power on. The **blue LED blinks** about 2 minutes while the camera saves its whole flash to the card,
   then it restarts. **Red LED on** = stopped, nothing written: the reason is in `tc100-3/STATUS.txt` on the card.
6. About a minute later the camera plays its **startup chime**. Open **http://tc100/** (or the address in your
   router, also written to `tc100-3/ADRESSE.txt` on the card), sign in as `root` / `pass` (or the password of your
   2.x camera). The setup wizard asks for a new password, and its last step installs the firmware into the camera
   in one click.
7. No chime and no page after 15 minutes (wrong Wi-Fi)? The camera opens its own rescue Wi-Fi (`TC100-<MAC>`,
   default password: `tc100rescue`). Connect to it and open http://10.42.0.1/ to configure your Wi-Fi.

Updates: Settings → Update & backup → Firmware update with `tc100-<version>-update.tar`.
Way back: [docs/linux-port/install-3.0.md](https://github.com/morgeek/TECKIN-TC100-Anyka-AK3918/blob/main/docs/linux-port/install-3.0.md).

`MD5SUMS.txt` lists the checksums of the files below.
