# TECKIN TC100 / TS100 — Free Local-Only Firmware

[![CI](https://github.com/morgeek/TECKIN-TC100-Anyka-AK3918/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/morgeek/TECKIN-TC100-Anyka-AK3918/actions/workflows/ci.yml)
[![Build Linux 6.18](https://github.com/morgeek/TECKIN-TC100-Anyka-AK3918/actions/workflows/build-firmware.yml/badge.svg?branch=main)](https://github.com/morgeek/TECKIN-TC100-Anyka-AK3918/actions/workflows/build-firmware.yml)
[![Release](https://img.shields.io/github/v/release/morgeek/TECKIN-TC100-Anyka-AK3918)](https://github.com/morgeek/TECKIN-TC100-Anyka-AK3918/releases/latest)
[![License: GPL v2](https://img.shields.io/badge/License-GPL_v2-blue.svg)](LICENSE)

Free, open-source **Linux 6.18 LTS** firmware for the **TECKIN TC100 / TECKIN Click** indoor camera (with **TS100** trial support).
It replaces the vendor cloud with a fast, auditable camera that runs entirely on your LAN — RTSP, WebRTC, ONVIF Profile T,
Home Assistant (MQTT), and microSD recording — with **zero proprietary vendor libraries**.

Install it by **copying files to a microSD card and powering on**. No cable, no soldering, no need to open the case.

![Dashboard](docs/screenshots/dashboard-dark.png)

<sub>Screenshots use a test pattern and example addresses.</sub>

**Try the UI without a camera:** [Interactive live preview](https://morgeek.github.io/TECKIN-TC100-Anyka-AK3918/) (desktop & mobile, light & dark themes).

**Docs:** [Install guide](docs/install.md) · [Guide FR](docs/install.fr.md) · [Known issues](docs/known-issues.md) · [Changelog](CHANGELOG.md) · [API](docs/api.md) · [Contributing & UART](CONTRIBUTING.md)

---

## At a glance

**Latest stable release:** [`v3.6.3`](https://github.com/morgeek/TECKIN-TC100-Anyka-AK3918/releases/tag/v3.6.3) (2027-01-02) — validated in native **F7 A/B** flash on both test cameras (`IPCAM1` slot `a 0 1`, `IPCAM2` slot `b 0 1`). See [release notes](v3/install/RELEASE-NOTES.md).

| Area | Details |
|---|---|
| **OS & libc** | Linux **6.18.71 LTS** (`musl` 1.2.6, BusyBox, Dropbear SSH, Mbed TLS 4.1 LTS, WireGuard) — zero vendor blobs |
| **Video & streaming** | Free hardware **H.265 / H.264 / JPEG** encoder (`src/h265enc/`), RTSP (`554`), WebRTC WHEP, ONVIF Profile T (`8081`) |
| **Flash & safety** | **F7 A/B** dual-slot layout (`stack_a` / `stack_b` + `64 KiB` settings) with automatic rollback, **zero U-Boot edits** |
| **Security & CI** | Ed25519-signed OTA (`UPDATE_REQUIRE_SIG=1`), TLS 1.3 HTTPS by default, non-root daemons, `libFuzzer` (13 parsers), reproducible builds |
| **Hardware footprint** | **64 MiB RAM** (`12–17 MiB` free), **8 MiB SPI NOR**, **480 MHz** validated core PLL (vs 640 MHz instability) |

Deep dive: **[Engineering Case Study](docs/engineering-case-study.md)** (constraints, silicon debugging, F7 A/B without touching U-Boot, security & verification).

```mermaid
flowchart LR
    S["JX-F23 Sensor (MIPI)"] --> VI["ak39-vi + ISP (Linux 6.18)"]
    VI --> ENC["Free H.265/H.264/JPEG Encoder"]
    ENC --> RTSP["tc100_rtsp (RTSP / MP4)"]
    RTSP --> WHEP["tc100-whep (WebRTC)"]
    RTSP --> NVR["Frigate / Home Assistant"]
    UI["httpfront + tc100-httpsd (TLS 1.3)"] --> NVR
    CTRL["onvifd / mqttd / supervisord"] --> NVR
    FLASH["8 MiB SPI NOR (F7 A/B: stack_a / stack_b + 64 KiB cfg)"] -.-> VI
```

---

## Key features

- **100% free hardware encoding** — 1080p/720p H.265 or H.264 main stream (`rtsp://CAMERA-IP:554/video0_unicast`), 640×360 H.264 sub-stream (`video1_unicast`), and hardware JPEG snapshots, with ALSA microphone audio.
- **Modern web UI** — low-latency WebRTC (WHEP) live view, 2×2 multi-view, setup wizard, diagnostics, phone layout, dark/light themes, 6 languages (`en`, `fr`, `es`, `de`, `pt-BR`, `zh-CN`; [translating](docs/translating.md)), PWA install, QR-code Wi-Fi setup.
- **Integrations** — Home Assistant auto-discovery (~50 MQTT 5/3.1.1 entities), ready-to-paste Frigate config, ONVIF Profile T (off by default), read-only Bearer API token ([docs/api.md](docs/api.md)), [local AI vision blueprint](docs/ha/README.md).
- **Recording & alerts** — microSD MP4 recording with audio (failover, continuous, or motion), timelapse, scheduled backups to WebDAV / Nextcloud / S3 / MinIO, and notifications via Telegram, ntfy, or webhooks (with optional 4 s MP4 clips).
- **Security & maintenance** — HTTPS (`443`, TLS 1.3 / 1.2) on by default with downloadable self-signed cert or custom cert import, DNS-rebinding `Host` check, one-click signed web updates (*Settings → Update*), Wi-Fi rescue AP, and automatic safe mode after repeated crashes.

Full feature list and more screenshots: [docs/linux-port/internals.md](docs/linux-port/internals.md#full-feature-list).

| | |
|---|---|
| ![Live view](docs/screenshots/live-view-dark.png) Live view | ![Integrations](docs/screenshots/settings-integrations.png) Settings → Integrations |
| ![Recording](docs/screenshots/settings-recording.png) Settings → Recording | ![Phone](docs/screenshots/dashboard-mobile.png) On a phone |

### Stock firmware vs. this firmware

| | Stock firmware (V1.1.41) | This firmware (`3.6.3`) |
|---|---|---|
| **OS & stack** | Linux 3.4.35 (2012, EOL since 2016), uClibc | Linux 6.18 LTS, `musl`, BusyBox, Mbed TLS 4.1 LTS, WireGuard |
| **Video** | Closed vendor libraries, cloud app only | Free H.265/H.264/JPEG encoder, RTSP, WebRTC, ONVIF Profile T |
| **Privacy** | Vendor account & cloud required | Local only; only NTP clock leaves the LAN by default |
| **Smart home** | None | MQTT 5 (~50 HA entities), Frigate config generator, alerts |
| **Web UI & updates** | None / vendor app | Full responsive UI (6 languages), signed 1-click OTA updates |
| **Security** | Closed, unmaintained | Open source, TLS 1.3, non-root services, SSH keys, per-release SBOM/CVE |

<sub>Stock column describes the V1.1.41 firmware found on our test cameras.</sub>

---

## Quick start

You need a TECKIN TC100 and a **microSD card (≥ 256 MB)**. Full walkthrough: **[docs/install.md](docs/install.md)** ([en français](docs/install.fr.md)).

1. **Download** `tc100-<version>-sd.zip` from [Releases](https://github.com/morgeek/TECKIN-TC100-Anyka-AK3918/releases).
2. **Format FAT32** and unzip directly to the card root (folders `wifitest/`, `tc100test/`, `tc100-3/` visible at root). Optionally fill in `wifi.txt`, then eject cleanly.
3. **Trial mode first (recommended):** rename `ESSAI.txt.example` to `ESSAI.txt` (or create an empty `TRIAL.txt`). Remove the card to boot back into the stock firmware.
4. **Boot:** insert the card into the powered-off camera, power on, and wait. **Blinking blue LED** = running; **solid red LED** = stopped (reason in `tc100-3/STATUS.txt`).
5. **Configure:** open `https://tc100/` (or `http://tc100/`, or the IP in `tc100-3/ADRESSE.txt`) and follow the setup wizard. Change the default password (`root` / `pass` in trial mode).
6. **Install to flash:** automatic without `ESSAI.txt`, or via *Settings → Update & backup → Install to flash* in trial mode.

**Already on 3.0.x–3.6.1?** Update directly from *Settings → Update & backup* using the signed package for your layout (`tc100-<version>-update.tar` for F6, `tc100-<version>-f7-update.tar` for F7 A/B). All settings are preserved.

---

## Safety & way back

- **Board check:** unrecognised hardware is left untouched (red LED + reason on card).
- **Protected regions:** U-Boot (`boot`), radio calibration (`mac`), and identity are **never written**. A full original flash backup (`flash-stock.bin`) is saved to the card before flashing, and every written partition is read-back verified.
- **Safe mode:** after 3 consecutive short boots (crash/watchdog), the camera starts only Wi-Fi, web UI, SSH, and the reset button.
- **Restore stock:** keep the install card; rename `tc100test/c66.img.installed` → `c66.img`, create an empty `RESTAURER.txt` at root, and power on (~10 min). This restore path has not been field-tested yet — keep an extra copy of `flash-stock.bin`. Details: [install guide §7](docs/install.md#7-the-way-back-to-the-original-firmware).

<sub>Validated on two cameras of the same hardware variant (JX-F23, RTL8188FU, 8 MiB flash). Do not unplug during the first 2 minutes of initial install. Provided as is.</sub>

---

## Home Assistant & Frigate

1. In the wizard (or *Settings → Integrations*), pick **Frigate + Home Assistant** and enter your MQTT broker.
2. Give each camera a unique **Hostname** (*Settings → Network*) so devices do not collide in Home Assistant.
3. Home Assistant discovers the camera automatically via MQTT.
4. Copy the generated Frigate snippet from *Live view → More tools → Diagnostics* (set `FRIGATE_RTSP_PASSWORD` in Frigate — passwords are never embedded).

See [two-way audio](docs/two-way-audio.md), [API docs](docs/api.md), and the [local AI vision blueprint](docs/ha/README.md).

---

## Known limits

- HTTPS uses a self-signed certificate by default (browser warns once; downloadable from *Diagnostics*). Never expose the camera directly to the internet — use a VPN (WireGuard is built in) or a [reverse proxy](docs/linux-port/internals.md#https-with-a-reverse-proxy).
- Supported streams: **1080p / 720p** main and **640×360** sub only.
- Low-light daytime drops to **10 fps** by design (15/20 configurable); night bitrate is capped at **900 kbit/s** (`RTSP_NIGHT_KBPS=0` in `rtsp.env` removes the cap).
- Speaker playback works; browser push-to-talk and ONVIF/RTSP backchannel are still being qualified.
- Chrome PWA installation requires trusting the HTTPS certificate (or using `localhost`).

Full list: [docs/known-issues.md](docs/known-issues.md).

---

## Compatible hardware & help

- **Other AK3918EV300 cameras:** the installer only writes known board profiles (`v3/board/*.conf`). Test other cameras in trial mode and send `tc100-inventory.txt` (`v3/install/inventory.sh`). See [hardware variants](docs/hardware-variants.md) and [compatibility guide](docs/compatibility.md).
- **TECKIN TS100:** works in trial mode from the SD card ([issue #18](https://github.com/morgeek/TECKIN-TC100-Anyka-AK3918/issues/18)). Automatic flash install is not enabled yet due to an unknown U-Boot variant.
- **Feedback & troubleshooting:** [install guide §8](docs/install.md#8-troubleshooting) · [Discussion #29](https://github.com/morgeek/TECKIN-TC100-Anyka-AK3918/discussions/29) · [GitHub Issues](https://github.com/morgeek/TECKIN-TC100-Anyka-AK3918/issues/new/choose). Never post passwords or `flash-stock.bin`.
- **Security vulnerabilities:** report privately via [SECURITY.md](SECURITY.md).

---

## For developers

Build system, kernel patch series, CI, test loop, and roadmap: **[docs/linux-port/README.md](docs/linux-port/README.md)**.
Architecture, flash layout, and repository map: **[docs/linux-port/internals.md](docs/linux-port/internals.md)**.

### Reusable open-source building blocks

- **Linux 6.18 LTS `AK3918EV300` port** (`patches/kernel-6.18/series/`, `defconfig`): polled SPI NOR, 480 MHz core PLL, ALSA audio, `JX-F23` MIPI sensor (GPIO 49 reset), `RTL8188FU` Wi-Fi.
- **Free hardware H.265/H.264/JPEG encoder** (`src/h265enc/freeenc.h`, `src/libakuio/`, `src/tc100rtsp/`): replaces `libakvenc` / `libakaudio` / `libisp` under `musl`.
- **`anyka8` U-Boot env tool** (`v3/install/envtool.c`): handles the 8-byte `ff ff ff ff` + CRC-32/BZIP2 header used by 2020–2021 Anyka forks ([details](docs/hardware-variants.md#the-anyka-8-byte-u-boot-environment-anyka8)).
- **F7 A/B flash without touching U-Boot** (`v3/linux66-sd/ab-slot.sh`, `v3/S39tc100-linux66`, `v3/install/migrate-f6-to-f7.sh`): dual-slot boot selection, automatic rollback, `64 KiB` settings slots, SD-less migration ([design](docs/linux-port/plan-f7-partitions.md)).
- **Ed25519 update signing** (`src/sigcheck/`, `scripts/sign_update.py`, `scripts/sign-release.sh`): Monocypher-based, no OpenSSL on target.
- **Minimal `musl` daemons for 64 MiB RAM** (`src/httpfront/`, `src/whep/`, `src/httpsd/`, `src/fetch/`, `src/mdnsd/`, `src/onvifd/`, `src/mqttd/`).

---

Licence: **GPL v2** ([LICENSE](LICENSE)); third-party components keep their own licences ([CREDITS.md](CREDITS.md)). Originally forked from [TECKIN-TC100-Anyka-AK3918-camera-hacks](https://github.com/ThatUsernameAlreadyExist/TECKIN-TC100-Anyka-AK3918-camera-hacks), following [OpenIPC](https://openipc.org)'s flash layout principles.

*Local only. No cloud. Your camera, your network.*
