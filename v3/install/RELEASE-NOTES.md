# 3.6.3

Major optimization, F7 A/B lifecycle, and stability release on **Linux 6.18.71 LTS** and **Buildroot 2025.02.21**.
Validated live in native **F7 A/B** flash on both test cameras (`IPCAM1` slot `a 0 1` and `IPCAM2` slot `b 0 1`, both passing `smoke-check.sh --full`).

## What is new in 3.6.3

### Added
- **Full F7 A/B OTA signing & 1-click Web UI rollback:** `sign-release.sh` now signs and verifies both F6 and F7 packages (`tc100-3.6.3-update.tar` and `tc100-3.6.3-f7-update.tar`). *Settings → Update* shows the active F7 slot and adds a **Rollback to slot A/B** button (SquashFS-checked, pending 2 tries, automatic fallback).
- **RTP jitter telemetry & QoS:** `RTSP_HW_TS=1`, `RTSP_DSCP=0x88`, `SO_SNDBUF=256 KiB`, `rtp_jit_us`/`rtp_jit_max_us` stats, plus `WHEP_DSCP=0x88` and `TCP_NODELAY` on `tc100-whep` and `httpfront`.
- **CI & build hygiene:** `v3/build-stack.sh --layout f6|f7`, mandatory F7 `flash_budget.py` CI gate, and GHCR CI image definition.

### Changed
- **Kernel & user-space footprint:** Linux `6.18.71 LTS`, deep `defconfig` trim (**−168 KiB** static kernel RAM, **400 KiB** free in the kernel partition), ARM926 `-O2` + integer pixel loops in `tc100_rtsp`, slimmed Mbed TLS `4.1.2` (**−30%** `.so` size, `-DCMAKE_BUILD_TYPE=Release`), 4 KiB ELF alignment, and offline-fast Dropbear (`stack.sqfs`: **128 KiB** free in F7 A/B slot).
- **Streamlined `README.md`** for clarity.

### Fixed
- **`ak39_otg_hs` `USB_PID_IN(OverFlow)`:** rate-limited warning, drops truncated RX packet, and flushes hardware FIFO to avoid `mac80211/rx.c:5438` warnings.
- **10/10 CodeQL TOCTOU fixes** in `clip.c` and `tc100_httpsd.c`.
- **`update.cgi` `ab_confirmed` flag** when `tries_left` is `0` (`a 0 1`).
- **`oom_score_adj=-900`** on `tc100-httpsd`, `wr_hub_reprobe()` USB Wi-Fi recovery, `lts-watch.yml` SBOM output path, and `tc100_fetch.c` Clang `-Werror` warning.

## Updating
- **F6 cameras** (3.0.x – 3.6.2): install the signed `tc100-3.6.3-update.tar` from *Settings → Update & backup*.
- **F7 A/B cameras**: install the signed `tc100-3.6.3-f7-update.tar` (writes to the inactive slot with automatic rollback).
