# Known issues and platform notes

Moved out of the README in 2.0.0. History of every fix: [CHANGELOG.md](../CHANGELOG.md).

## 3.2 (Linux 6.6.163 LTS)

State as of 2026-11-30 (release `3.2.2`, test build `3.2.3-rc2`; both test cameras IPCAM1 and IPCAM2 on `3.2.1` from the flash with HTTPS and enforced Ed25519 signature checks active, the bench of 2026-11-30 in [linux-port/recette-2026-11-30.md](linux-port/recette-2026-11-30.md)): two cameras of the same variant;
details and results are in [linux-port/test-queue.md](linux-port/test-queue.md):
- **Qualification status:** core areas are validated on both devices (Linux `6.6.163` LTS until Dec 2027, Buildroot `2025.02` + Mbed TLS `3.6.7` LTS until Mar 2027, native HTTPS `tc100-httpsd` on by default at ~0.2 % CPU / ~1 MB PSS, `PRIVDROP=1`, Ed25519 signing key `b0b2065e` installed, 26 PASS / 0 FAIL safe `recette.sh` on both cameras, `NATIVE-02` & `SECRET-MODES` passed, `MQTT-ADMIN` verified on IPCAM2, zero oops/drops/3D-NR overflows). The planned seven-day soak was cancelled by the owner on 2026-11-09,
  so it has no pass result.
- **Free Video Encoder:** 100% free hardware encoder (`src/h265enc/freeenc.h`) built against `musl` with `libakuio`.
  No proprietary vendor `.so` libraries are loaded or stored in SPI flash. Supports H.265/H.264 at 1080p and 720p,
  and H.264 at 360p sub-stream. Opt-in per-CTB static skip / `+QP` map (`RTSP_QP_SKIP=0` default, `1` = night,
  `2` = day+night; `T1-QP-SKIP` in [test-queue.md](linux-port/test-queue.md)) is wired after the T1 E0–E6 camera proof;
  it needs the video server of 3.2.2 or later and has not had its night on a camera yet.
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
- **Privacy mode halves the frame rate:** while the picture is blacked out (privacy), painting each 1080p picture
  takes about 40 ms in the capture memory, so the stream runs at about 12 fps instead of 25 (both cameras, bench of
  2026-11-30, `W1-PRIVFILL`). The picture stays black and the clients stay connected; a fix is in the implementer list.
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
- **Web UI responsiveness:** immutable binary versions and short-lived device states are cached in RAM (`/tmp/`), avoiding
  slow repeated SquashFS decompression loops.

The 2.x-era notes (remote syslog 2.1.5, reading the camera logs 2.1.2, the 2026 bring-up fixes, the `tr(1)` platform constraint of the 2.x busybox) moved to [linux-port/history.md](linux-port/history.md#2x-known-issues-history).
