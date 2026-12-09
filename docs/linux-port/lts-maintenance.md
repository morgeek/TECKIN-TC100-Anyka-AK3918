# LTS Maintenance Policy & 2027 Roadmap (`v3.5.0`)

This document defines the long-term maintenance cadence for the TC100 Linux 6.6 firmware (`3.4.x` line) and the
planned `v3.5.0` migration ahead of the 2027 upstream EOL dates.

All upstream component versions and checksums live in one file: [`.github/ci-pins.sh`](../../.github/ci-pins.sh).

## 1. Automated Monthly Watch (Read-Only)

Workflow: [`.github/workflows/lts-watch.yml`](../../.github/workflows/lts-watch.yml) (runs on the 1st of every month
at 06:15 UTC, or manually via `workflow_dispatch`).

- Never modifies repository files or opens automated PRs.
- Generates a CycloneDX SBOM (`scripts/sbom.py`), runs `scripts/cve-report.sh`, and queries (`scripts/lts-watch.py`) upstream LTS tags
  (`Linux 6.18.y` and `6.6.y` (`.github/kernel-series` names the images' one), `Buildroot 2025.02.x`, `Mbed TLS 4.1.x` of the image and `3.6.x` of the host tests).
- Creates or updates a single GitHub issue (`Monthly LTS & CVE watch`) **only** when:
  - a new `Mbed TLS 4.1.x` (the image, `DEV` since 3.5.0), `Mbed TLS 3.6.x` or `Buildroot 2025.02.x` point release is available,
  - `Linux 6.18.y` or `6.6.y` is at least 5 stable releases behind its pin, or
  - `cve-report.sh` flags at least 1 Buildroot CVE.

## 2. Quarterly Update Cadence (`3.4.x`)

- **Routine bump (every 3 months):**
  1. Update `LINUX_TAG`/`LINUX_COMMIT`, `BUILDROOT_TAG`/`BUILDROOT_COMMIT`, and `MBEDTLS_VERSION`/`MBEDTLS_SHA256` in
     `.github/ci-pins.sh` on `DEV`.
  2. Verify all kernel patches in `patches/kernel-6.6/series/` apply cleanly (`git apply --stat`) and run
     `sh tests/docker/local-ci.sh all`.
  3. Boot the new kernel + stack from SD card on one reference camera (`.11`), run an overnight check, then merge
     `DEV` -> `main` and cut a `v3.4.x` maintenance release.
- **Urgent security bump (within 48 h):**
  - Any critical/high CVE affecting `Mbed TLS` (`tc100-httpsd`, `tc100-whep`, `tc100-fetch`), `Dropbear`,
    `wpa_supplicant`, or the Linux network stack bypasses the quarterly window.

## 3. Horizon 2027 — `v3.5.0` Stable Roadmap

Upstream end-of-life dates for the `3.4.x` stack:

| Component | Current pin (`3.4.x`) | Upstream EOL | Target for `v3.5.0` |
|---|---|---|---|
| **Mbed TLS** | `3.6.7` LTS | **March 2027** | **Mbed TLS 4.1.2 LTS** (to March 2029): done on `DEV` 2026-12-07, `v3/buildroot/package/mbedtls4` (camera tests pending) |
| **Buildroot** | `2025.02.20` LTS | **when 2028.02 is released** (3-year LTS) | follow `2025.02.x`; **Buildroot 2027.02 LTS** once `2027.02.1` is out |
| **Linux kernel** | `6.6.163` LTS | **December 2027** | **Linux 6.12 LTS** or **Linux 6.18 LTS** (meanwhile `DEV` is on `6.6.164`, `[kernel-6.6.164]`, camera tests pending) |

### Preparation milestones for `v3.5.0` (on `DEV`)

1. **Web UI internationalization (6 languages — Option B):**
   - Expand `www/scripts/i18n.js` from binary `EN/FR` toggle to a compact language selector with automatic
     `navigator.languages` detection and `localStorage` persistence:
     **English (`en`, native), French (`fr`), Spanish (`es`), Simplified Chinese (`zh`), German (`de`), and
     Portuguese (`pt`)**.
   - Extend `src/webui/i18n-strings.py`, `src/webui/stamp-assets.sh`, and `tests/test_ui_r20.py` to enforce 100%
     coverage, zero dead keys, and valid regex substitutions across all `www/i18n/*.js` dictionaries (~25–30 KB
     compressed per language in `stack.sqfs`).

2. **2026 Modern Features (zero-bloat, camera-friendly):**
   - **Installable PWA (`manifest.json` + icons):** standalone mobile/desktop home-screen app for Dashboard and
     Multi-View without cloud or app stores (~2 KB).
   - **Encrypted WebDAV HTTPS (`PUT`) upload:** modern TLS-encrypted replacement for plaintext FTP to push motion
     snapshots/clips to Nextcloud, Synology, or any local NAS using `tc100-fetch`.
   - **Prometheus / OpenMetrics endpoint (`/cgi-bin/metrics.cgi`):** exposes RTSP FPS/drops/clients, `MemAvailable`,
     Wi-Fi RSSI, day/night state, and uptime for Grafana / Prometheus / Uptime Kuma (~0 CPU when idle).
   - **Local zero-cloud AI Vision integration:** best-shot JPEG webhook / Home Assistant Blueprint (Ollama Vision /
     Frigate+ / HA LLM Vision) for descriptive alerts instead of raw motion triggers.
   - **`go2rtc` & `Scrypted` (HomeKit Secure Video) config generator:** ready-to-paste YAML/JSON snippets in
     *Diagnostics* alongside the existing Frigate YAML generator.
   - **Read-only Bearer API token:** revocable read-only token for `state.cgi`, `metrics.cgi`, and `snapshot.cgi`
     so dashboards/scripts never need the admin password. Done on `DEV` (`[apitoken-3.5]`, test-queue
     `APITOKEN-01`; the snapshot is `currentpic.cgi`; docs/api.md "Read-only API token").
   - **Zero-UI Wi-Fi provisioning via QR code (`quirc`):** decodes standard iOS/Android `WIFI:T:WPA;S:...;P:...;;`
     QR codes directly from 640×360 luma frames (~20–25 KB in `stack.sqfs`, 0 RAM when idle), strictly gated to
     unconfigured/offline boot or a deliberate 3 s physical button press (60 s scan window), with speaker beep / LED
     feedback and automatic rollback if the new network fails.
   - **RAM pre-roll recording (3–5 s before motion):** circular H.265 ring buffer in `tc100_rtsp` (~600–800 KB RAM)
     so motion clips (SD or WebDAV) start 5 seconds before the trigger.
   - **Rich video-clip notifications (3–5 s MP4):** send short already-encoded H.264/H.265 MP4 clips to Telegram /
     ntfy / Home Assistant with zero CPU re-encoding.
   - **Blackbox SD failover mode:** automatically switches to local SD recording if Wi-Fi or the NVR/Frigate drops,
     then syncs/resumes when connectivity returns.
   - **One-click signed OTA update from Web UI (outbound HTTPS only):** on-demand outbound HTTPS fetch from GitHub
     Releases when triggered by the owner (**zero inbound/listening ports on the internet**), strict Ed25519
     verification before applying.
   - **Native Linux 6.6 WireGuard VPN (`CONFIG_WIREGUARD` + `wg`):** lightweight kernel-space encrypted tunnel
     (~70 KB kernel + ~20 KB `wg`, < 1 MB RAM) to a home router/VPS/Home Assistant peer (bridging cleanly into an
     existing Tailscale tailnet via a peer/subnet router, since Go `tailscaled` does not fit 64 MB RAM).
   - **Timelapse mode with in-browser accelerated player:** scheduled captures on time windows with daily WebDAV
     export and fast playback directly in the web UI.

3. **Q4 2026 / Q1 2027 — Mbed TLS 4.x (before March 2027); Buildroot stays on the 2025.02 LTS:**
   - Buildroot's policy (`docs/manual/release-engineering.adoc`): since 2025.02 only the first release of an odd year is
     LTS, for three years (2025.02, 2027.02, 2029.02); 2026.02 is not LTS and its branch ended at `2026.02.3`
     (June 2026), with older dropbear, hostapd/wpa_supplicant, curl and Mbed TLS than `2025.02.20` (checked 2026-12-07;
     owner's decision the same day: stay on `2025.02.x`, routine point-release bumps, `2027.02` LTS in spring 2027).
   - Audit and port the 3 Mbed TLS consumers (`src/httpsd/tc100_httpsd.c`, `src/whep/tc100_whep.c`,
     `src/fetch/tc100_fetch.c`) from legacy `mbedtls_*` crypto APIs to PSA Crypto (Mbed TLS 4.x removes legacy
     non-PSA interfaces).
   - Refresh `MBEDTLS_SLIM_CONFIG` in `v3/buildroot/external.mk` and verify `stack.sqfs` stays comfortably under the
     F6 `stack` partition (`3.57 MiB`).
   - Run full host tests (`test_httpsd.py`, `test_fetch.py`, `whep_test.c`, libFuzzer) and camera HTTPS/WebRTC/OTA soak.

4. **Q2 / Q3 2027 — Kernel LTS port (`6.12` or `6.18`, well before December 2027):**
   - Forward-port `patches/kernel-6.6/series/0001–0032` to the chosen LTS branch (`patches/kernel-6.12/` or
     `patches/kernel-6.18/`), keeping the AK3918EV300 SoC, JX-F23 ISP/VI, VENC, audio, I2C (117 kHz), and RTL8188FU
     fixes intact.
   - Verify boot memory map (`0x81800000` encoder pool, `cma=18M`, `NR3D=1`), core PLL 480 MHz, and `uImage` size
     within `mtd1` (`1,892,352` bytes).
   - Validate from SD card first (no flash write until 24 h+ zero-drop soak passes on both reference cameras), then
     cut **`v3.5.0`** stable for 2027+.
