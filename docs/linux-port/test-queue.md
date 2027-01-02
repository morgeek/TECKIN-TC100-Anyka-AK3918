# Test queue: changes waiting for a run on a real TC100

The hand-off between those who write code and those who hold a camera. **Implementers:** add an entry for every change that
needs the camera, with a switch to turn it off, and its line in the table. **Testers:** write the result under the entry
(date, camera, build, numbers), set the status and, when it passes, make the change the default (or say why not).

Status values: `to test`, `testing`, `passed`, `failed`, `blocked`.

| File | What it holds |
|---|---|
| this file | what is really left to test |
| [test-queue-in-service.md](test-queue-in-service.md) | changes of 3.0 to 3.5.0 in service for weeks, test never written down |
| [archive/test-queue-archive.md](archive/test-queue-archive.md) | passed, replaced or abandoned |

**State on 2027-01-02:** **`v3.6.2`** is released and signed (`b0b2065e`, F6 signed + F7 A/B unsigned — see [plan-3.6.3.md](plan-3.6.3.md) Lot 1). Live cameras on `3.6.1` F7 A/B (Linux `6.18.67+`): `IPCAM2` (slot `b`, `b 0 1`, no SD, **62 h** continuous uptime, `MemAvailable 12 796 kB`, `0` RTSP errors) and `IPCAM1` (slot `a`, `a 0 1`, WireGuard `wg0` active, `MemAvailable 12 124 kB`, `18 h 24` uptime after a `net-guard` reboot on 2027-01-01 following a dropped USB Wi-Fi node). Earlier `3.5.1` recette on `IPCAM1`: rc5 45/0/49, rc6 45/0/49; rc7 (web pages) and rc8 (HTTPS lockout), same kernel.
`OTA-01` passed on `IPCAM2` (`3.6.0-rc1` F6 → signed `v3.6.0`, `UPDATE_REQUIRE_SIG=1`).
The work planned for 3.5.1: [archive/plan-3.5.1.md](archive/plan-3.5.1.md). Current plan: [plan-3.6.3.md](plan-3.6.3.md) (previous: [plan-3.6.0.md](plan-3.6.0.md)).

## What is left

**Before 3.5.1**

| Entry | What is left |
|---|---|
| `LAN-IP` | IPCAM1, with WireGuard on |
| `RTP-JITTER-01` | 3.6.3 `RTSP_HW_TS=1`, `RTSP_DSCP=0x88`, `rtp_jit_us` telemetry (and opt-in `RTSP_PACE_US` with `test_hrtimers`) |
| `WEXT-TRIM-01` | 3.6.3 WEXT-free signal readers + `defconfig` WEXT/coredump trim + Linux `v6.18.71` / Buildroot `2025.02.21` (SD trial first) |
| `USB-OVF-01` | 3.6.3 `ak39_otg_hs` `USB_PID_IN(OverFlow)` FIFO flush + ratelimit (patch `0003`): confirm no `mac80211/rx.c:5438` WARN on `IPCAM1` |
| `F7-ROLLBACK-UI` | 3.6.3 1-click F7 A/B slot rollback button in Web UI (`Settings → Update`), check slot switch + auto-fallback safety |
| `HRTIMER-SD-01` | `test_hrtimers=true` (`HIGH_RES_TIMERS` + `NO_HZ_IDLE`) SD RAM 2 h H.265 soak |
| `ONE-RESTART` | a real outage of 45 min |
| `EVENTS` | number of saves over a quiet night (IPCAM1 slot 669, IPCAM2 slot 506 on 24/12 at 21:20) |
| `HEALTH` | the page on a phone and the three Home Assistant sensors, by the owner |
| `ESSENTIAL` | the owner's eye, on a phone and a computer |
| `NIGHTLY` | three nights from the NAS |
| `MULTI-WIFI` | owner: main access point off for 5 min; long run |
| `NETGUARD-PEERS` | IPCAM2; long run; `MEM-STEPS` to watch |
| `SIGN-RELEASE` | owner: `sign-release.sh` on a real release |
| `OTA-01` | the 3.5.1 offered and installed from the web page |
| `UPDATE-INSTALLCARD` | the same update with the install card in place |

**In the owner's hands (a phone, a service, a person in front of the lens)**

| Entry | What is left |
|---|---|
| `V35-ULTIMATE` | phone QR code, Fleet, siren, zones in real use |
| `RC10-REVIEW` | see the entry: owner items |
| `RC10-PREDEPLOY` | Telegram `/siren` and `/privacy30` |
| `P36-03` | people, headlights and light changes in front of the lens |
| `P36-04` | motion events in Home Assistant or an NVR |
| `P36-05` | an action on IPCAM2 with its password |
| `P36-06` | alerts through Telegram or ntfy |
| `P36-07` | a real MinIO / S3 |
| `WIREGUARD-01` | a phone outside the LAN; the camera dialling a server |
| `MQTT5-01` | entities in Home Assistant |
| `QR-01` | a phone in front of the lens |
| `CLIP-01` | a clip received in Telegram |
| `APITOKEN-01` | use from Home Assistant or Prometheus (200 / 401 / 403 and revocation seen on 10-12/12) |
| `TIMELAPSE-01` | player and daily export |
| `SCRYPTED-01` | a Scrypted or go2rtc installation |
| `AIVISION-01` | the Home Assistant blueprint |
| `PWA-01` | install in Chrome and Safari |
| `I18N-6` | a look at the six languages on a phone |
| `FAILOVER-01` | the entity in Home Assistant, recorder off |
| `MBEDTLS4-HTTPS` | WebRTC (`-WHEP`) in a browser; the rest passed in the recette |

**Opt-in, tools and other hardware**

| Entry | What is left |
|---|---|
| `AWB-06-08` | a camera facing foliage, `RTSP_AWB_RATIO=1` |
| `RECETTE-BENCH` | tool, used for every rc |
| `AWB-SHORTDAY` | IPCAM2, several evenings |
| `HW-ANYKA8` | an owner of such a camera (issues 17, 18) |
| `HW-TS100-SENSOR` | TS100 owner (issue 18) |
| `HW-COMPAT` | other models |
| `HW-TS100-GPIO` | TS100 owner (issue 18) |

Rules that apply to every entry:
- Test kernels boot from the SD card in RAM (`pack66/boot66b.sh`, `tc100test/c66.img`); nothing is written to the flash.
  Pass test-only kernel arguments with `EXTRA` to `boot66b.sh`; do not edit `bootargs` or enter U-Boot commands. After
  boot, check that `/proc/cmdline` holds the full initrd size and every requested argument. If anything is missing,
  stop and report the result before interpreting the test.
- Changes to `tc100_rtsp` can be tried without a reboot: `v3/dev/try-rtsp.sh CAMERA BINARY [VAR=value]`, or switches in
  `/mnt/config/rtsp.env` followed by a restart of the server (`controlscripts/rtsp-h26x restart`).
- The CI build of a change is the run whose title starts with the commit's prefix (`[hwaccel]` for the entries below):
  artifact `tc100-linux66-cma16-kernel` (`oipc.img`, `tc100test/*`, `tc100_rtsp`).
- Measure with the `STAT` lines of `/tmp/logs/tc100_rtsp.log`, `scripts/cpu-profile.sh 60`, `/proc/meminfo`
  (`MemAvailable`), `/proc/interrupts` (two reads 60 s apart), and look at the picture (snapshot, VLC).
- Memory of a process: **PSS** (`awk '/^Pss:/ {print $2}' /proc/<pid>/smaps_rollup`, KB), not RSS. RSS counts the busybox
  and C library pages shared by every shell once per process (the C MQTT bridge looked 5 MB lighter in RSS, 0.9 MB in PSS).

## Entries

### RTP-JITTER-01 Hardware V4L2 timestamps, WMM Video DSCP, jitter telemetry & opt-in micro-pacing (`[3.6.3]`, branch `DEV`) — `passed` (`RTSP_PACE_US` still `HRTIMER-SD-01`)

- **What:** `src/tc100rtsp/{util.h,tc100_rtsp.c,rtsp_proto.c}`: monotonic V4L2 IRQ timestamp right after `VIDIOC_DQBUF` (`RTSP_HW_TS=1`), `IP_TOS` DSCP `0x88` (AF41 / WMM `AC_VI`) + UDP `SO_SNDBUF=256 KiB` (`RTSP_DSCP=0x88`), integer RFC 3550 jitter estimator `rtp_jit_us` / `rtp_jit_max_us` in `/var/run/tc100_rtsp.stat` and `STAT` log, and optional UDP FU-A micro-pacing (`RTSP_PACE_US`, default `0`, requires `RTSP_SENDER_THREAD=1`, auto-disabled at startup if the kernel lacks high-resolution timers > 2000 us probe); `src/whep/tc100_whep.c`: matching `WHEP_DSCP=0x88` + UDP `SO_SNDBUF=256 KiB` + loopback `TCP_NODELAY`/`SO_RCVBUF=256 KiB`; `src/httpfront/httpfront.c`: listener `TCP_NODELAY`.
- **Switches:** `RTSP_HW_TS=0`, `RTSP_DSCP=0`, `RTSP_PACE_US=0` in `/mnt/config/rtsp.env`, `WHEP_DSCP=0` in environment. **Host:** `test_util` + `tests/test_tc100rtsp*.py` + `tests/test_whep.py` + `tests/test_httpfront_native_wiring.py`.
- **Camera test (SD first, silent):** stream 1080p H.265 over UDP & TCP, read `jit_us`/`jit_max` in `STAT` and `/var/run/tc100_rtsp.stat`; confirm `RTSP_PACE_US=200` on periodic kernel logs self-disable cleanly, and on `test_hrtimers` enables pacing cleanly.
- **Pass:** smooth video, lower `jit_us`/`jit_max` vs `RTSP_HW_TS=0`, `pic_fail=0`, `dropped=0`.
- **Result 2027-01-02 (`755eb18d`, `6.18.71+`, SD trial + native flash F7 A/B):** `IPCAM1` (slot `b 0 1`) `hw_ts 1; dscp 0x88`, `jit_us 4,353-10,408 us` (`jit_max 95,937 us`), `597 kB PSS`, `~7% CPU`, `pic_fail=0 dq_err=0 qbuf_err=0 dropped=0`; `IPCAM2` (slot `a 0 1`, main+sub) `jit_us 21,183 us` (`jit_max 107,474 us`), `715 kB PSS`, `pic_fail=0 dq_err=0 qbuf_err=0 dropped=0`. (`RTSP_PACE_US` remains pending `HRTIMER-SD-01`.)

### WEXT-TRIM-01 WEXT-free Wi-Fi readers, kernel `defconfig` trim & LTS `v6.18.71` / Buildroot `2025.02.21` (`[3.6.3]`, branch `DEV`) — `passed`

- **What:** `scripts/wifi-signal.sh`, `src/httpfront/{status,dash}.h`, `scripts/wifi-aim.sh`, `v3/install/compat-check.sh` prefer `/tmp/wifi-signal.avg` / `nl80211` before `/proc/net/wireless`; `v3/autorun-linux66.sh` and `v3/linux66-sd/wifi-apply` seed `/tmp/wifi-signal.avg` from `iw dev wlan0 link`; `wpa_supplicant` passes `-D nl80211`; `patches/kernel-6.18/defconfig` turns off `WEXT_*`/`COREDUMP`/`ELF_CORE`, unused `KEYS`/X.509/PKCS#7/RSA/`ASN1`/`MPILIB`/`OID_REGISTRY`, 6 non-ARM32 `XZ_DEC_*` filters, `BLK_DEV_RAM`, `SCSI_MOD`, `SYSVIPC`, `RSEQ`, `MEMBARRIER`, `AIO`, `SYSFS_SYSCALL`, `CACHESTAT_SYSCALL`, `ALLOW_DEV_COREDUMP`, `EXPORTFS`, `FHANDLE`, `NET_RX_BUSY_POLL`, `CFG80211_CRDA_SUPPORT`, `CRYPTO_CRC32C`, `NETWORK_FILESYSTEMS`, `FUTEX_PI`, `ETHERNET`, `USB_NET_DRIVERS`, `INPUT_LEDS`, `I2C_MUX`, `I2C_CHARDEV`, `GPIO_CDEV`/`GPIO_CDEV_V1`, `GPIO_GENERIC_PLATFORM`, `USB_ANNOUNCE_NEW_DEVICES`, `USB_DEFAULT_PERSIST`, and sets `CONFIG_LOG_BUF_SHIFT=15` + `CONFIG_BASE_SMALL=y`; `.github/ci-pins.sh` bumps Linux `v6.18.71`, Buildroot `2025.02.21`, Mbed TLS host `3.6.8`. Also builds the 5 hot `tc100_rtsp` modules at `-O2` without per-pixel divides, slims 29 unused Mbed TLS `4.1.2` options, sets `BR2_PACKAGE_DROPBEAR_DISABLE_REVERSEDNS=y`, aligns standalone `musl` ELFs to 4 KiB pages, removes dead `modprobe vfat` in `S39tc100-linux66`, and adds CI `--layout f7` flash budget checks.
- **Way back:** previous signed `v3.6.2` image / SD `c66.img`. **Host:** `tests/test_one_value.py`, `tests/test_httpfront_dash.py`, `tests/test_httpfront_native.py`, `tests/test_kernel618_series.py`, `tests/test_recovery_initrd.py`.
- **Camera test (SD RAM first, silent):** boot `c66.img` + `c66rd.gz` from SD, check `dmesg` has zero `wireless extensions` warnings, `wpa_supplicant` associates via `nl80211`, dashboard/statusline/MQTT show signal dBm & quality, run `v3/dev/smoke-check.sh --full`.
- **Pass:** `RESULT: OK`, zero WEXT warnings, `MemAvailable` equal or higher than `v3.6.2`.
- **Result 2027-01-02 (`755eb18d`, `6.18.71+`, native flash F7 A/B):** both cameras passed `smoke-check.sh --full` (`RESULT: OK`), `wext_warnings=0`, `wpa_supplicant -B -D nl80211`, `/tmp/wifi-signal.avg` live (`-55 dBm` / `-25 dBm`), HTTP/HTTPS `302/302`. `IPCAM1` (`b 0 1`): `MemTotal 60,384 kB` (+332 kB), `MemAvailable 14,540 kB` (+2,464 kB), `tc100-httpsd 643 kB PSS`. `IPCAM2` (`a 0 1`, no SD, Mac backup verified): `MemTotal 60,384 kB` (+332 kB), `MemAvailable 15,280 kB` (+2,520 kB), `tc100-httpsd 635 kB PSS`.

### HRTIMER-SD-01 High-resolution timers & tickless idle SD soak (`[3.6.3]`, branch `DEV`) — `to test`

- **What:** manual GitHub Actions artifact `build-firmware.yml -f test_hrtimers=true` (`CONFIG_HIGH_RES_TIMERS=y` + `CONFIG_NO_HZ_IDLE=y`; base `defconfig` stays `CONFIG_HZ_PERIODIC=y`). Packages carry `-testkernel`.
- **Switch / way back:** SD card only (`boot66b.sh`); never flashed before passing soak.
- **Camera test (SD RAM only):** verify `/proc/timer_list` reports `resolution: 1 nsecs`, test `RTSP_SENDER_THREAD=1` + `RTSP_PACE_US=200` in `/mnt/config/rtsp.env`, run 2 h H.265 soak and inspect exposure stability, `jit_us`, and idle IRQ count.
- **Pass:** 2 h clean, `resolution: 1 nsecs`, pacing probe <= 2000 us, no exposure flicker or watchdog reset.

### LAN-IP The LAN address with WireGuard on (`[lan-ip]`, branch `DEV`, after 3.6.1) — `to test`

- **What:** five readers of the camera's address (`mqtt-bridge.sh`, `mqtt.d/telemetry.sh`, `state.cgi`, `network.cgi`, `https-server`) skip
  the tunnel interface. **Host:** `tests/test_lan_ip.py`; same awk run on IPCAM2 with a made-up `wg0` in front: LAN address.
- **Way back:** none needed (display and offered addresses only).
- **Camera test (IPCAM1, WireGuard on):** dashboard, Network page, the IP address sensor in Home Assistant and the offered RTSP address
  show the LAN address; the tunnel still works.
- **Result 2026-12-30, IPCAM1 (3.6.1, `9596e712`, F7 A/B slot `a`, `wg0` up):** deployed and verified (`smoke-check.sh --full` `RESULT: OK`, `wlan0` LAN IP reported alongside active `wg0` `10.99.0.2/24`).

### ONE-RESTART One restart per Wi-Fi outage (`[one-restart]`, branch `DEV`, 3.5.1-rc5) — `testing` (IPCAM1: SD + flash passed)

- **What:** `scripts/net-guard.sh`: at the limit (15 min) the saved networks are looked for (3 scans). None on the air and the chip
  hears others: no restart, another look every 15 min. There without a way through, or a deaf chip: one restart, then one a day.
  Soft repairs again after 30 min, 1 h, then every 2 h. `wlan0` missing: as before.
- **Switch:** `NET_GUARD_BLIND_REBOOT=1`. **Host:** `tests/test_rc5_outage.py`.
- **Camera test (silent):** 1. with a settings copy naming a made-up network, `_ng_seen` says "absent"; with the real one, "there"
  (no link cut). 2. The guard run from a copy with a false route and clock: no restart in the first case. 3. A real outage of 45 min:
  no restart, recording goes on, back by itself in 2 min.
- **Pass:** no restart without a network on the air; exactly one otherwise.
- **Result 2026-12-24, both cameras, scripts run from /tmp (false route and clock, no real restart, link not cut):** real settings: seen
  in 5 s; made-up network: "absent" in 15 s, no restart after 5.5 h; network there: restart at 15 min, then none for 22 h.
- **Result 2026-12-24, IPCAM1, 3.5.1-rc5:** card 45 passed / 0 failed / 49 skipped; signed, in flash, settings identical.
- **Result 2026-12-27 / 2027-01-01, live `events-last.log`:** `IPCAM2` logged a 21 min (`1273 s`) Wi-Fi outage with no saved network on the air and did **not** reboot (`no restart, waiting for it`, recovered cleanly); `IPCAM1` on 2027-01-01 had a missing USB Wi-Fi node (`no USB Wi-Fi device to probe` after GPIO 523 cycle) and rebooted once at `911 s` (`reboot (#1)`), restoring `wlan0` (USB root-hub fallback tracked in [plan-3.6.3.md](plan-3.6.3.md) Lot 3).

### EVENTS Events kept over a restart (`[events]`, branch `DEV`, 3.5.1-rc5) — `testing` (IPCAM1: SD + flash passed)

- **What:** `scripts/reboot-tracker.sh`: `/tmp/log/events.log` in RAM, copied to `/mnt/config/log/events-last.log` at start, before a
  deliberate restart, else at most once an hour.
- **Switch:** `EVENT_LOG=0`. **Host:** `tests/test_rc5_outage.py`.
- **Camera test (silent):** a change of network, then a restart: both are in the file, in order. Number of slot saves over a quiet
  night: none more than before (sequence number of the slot).
- **Result 2026-12-24, IPCAM1 in flash:** update, change of network and restart from the page all in the file, in order, after the
  restart.
- **Result 2027-01-02, both cameras (3.6.1 F7 A/B):** `events-last.log` preserved boot-guard A/B confirmation, `net-guard` events, and `wifi-failover` transitions across restarts (`IPCAM2` 62 h continuous uptime, `cfg-persist` `seq 537` at `20 607 / 64 672 B`; `IPCAM1` `seq 705` at `23 140 / 64 672 B`).

### HEALTH Health tab and its sensors (`[health]`, branch `DEV`, 3.5.1-rc6) — `testing` (both cameras: page and facts right)

- **What:** `scripts/health-facts.sh` (housekeeper, 5 min), `www/cgi-bin/healthinfo.cgi`, first tab of Diagnostics, `wifi_ssid`,
  `last_outage_s` and `settings_used_pct` in the MQTT health message.
- **Switch:** none needed: the page is read-only; without MQTT nothing is sent. **Host:** `tests/test_health_page.py`.
- **Camera test (silent):** page under 10 KB, time to answer, values equal to `wpa_cli`, `/proc/meminfo` and the slot; memory before and
  after ten openings. Owner: the page on a phone, the three entities in Home Assistant.
- **Result 2026-12-24:** both cameras in flash: 1.6 to 2 KB, 0.9 to 1.3 s; on IPCAM1 the slot measured (65 %, 23,243 bytes) is the real one.

### ESSENTIAL Settings, Essential / Show all (`[essential]`, branch `DEV`, 3.5.1-rc7) — `to test`

- **What:** `data-more` on the sections and cards hidden by "Essential" (`www/settings.html`, `www/css/ui.css`).
- **Way back:** "Show all", the state at first. **Host:** `tests/test_settings_mode.py`; Chrome, 1280 and 390 px, against canned answers:
  9 of 13 sections shown, search and links to hidden settings reach them, no script error.
- **Test (owner):** set up what matters without "Show all"; tell what is missing or too much.

### NIGHTLY Nightly check from another machine (`[nightly]`, branch `DEV`, tool only) — `to test`

- **What:** `tests/camera/nightly.sh`, `nightly-compose.yml`. Reads only, speaks when something changed. **Host:** `tests/test_nightly.py`.
- **Test:** one run by hand, then three nights in a row without a false alert.
- **Result 2026-12-24:** two runs by hand on IPCAM2 from another machine: "nothing new".

### MULTI-WIFI Several saved Wi-Fi networks, change and way back (`[multi-wifi]`, branch `DEV`, 3.5.1-rc4) — `testing` (IPCAM1: SD + flash passed, owner's power-off test left)

- **What:** `scripts/wifi-networks.sh` (list, add, first, up, del on `config/wpa_supplicant.conf`), commands `wifi_networks_info` and
  `wifi_network_add|first|up|del`, card in Settings -> Network, `scripts/wifi-failover.sh` (housekeeper job, 60 s) and the 2-min step
  of `net-guard.sh` (another saved network instead of the same again).
- **Switch / way back:** one saved network = nothing changes. `WIFI_FAILBACK=0` = no automatic return.
- **Host:** `tests/test_wifi_networks.py`.
- **Camera test (silent, no restart), two real access points on the same LAN:**
  1. Add the second network as fallback in the page: the camera reconnects to the main one, list and "Connected" are right.
  2. Main access point switched off: time without video, same address, Frigate and MQTT back.
  3. Switched on again: back after about 10 min, one log line, time without video.
  4. Main access point up, its cable out: change after 2-3 min (`net-guard`), then the way back and the doubled wait.
  5. Second network on another subnet, if there is one: new address asked for.
- **Result 2026-12-24, IPCAM1 (3.5.1-rc1 in flash, scripts run from /tmp, silent, no restart), two real access points, one LAN:**
  - `next`: on the other access point in 2 s, 1 ping of 1 s lost, same address, both video clients kept, 0 dropped.
  - Way back (`once`, clock given by hand): main network seen twice, joined at once, 0 ping lost, clients kept.
  - The night before, made-up second network: main one absent -> fallback joined in 2 s; nothing to join -> back after 41 s.
  - Found and fixed: the ids of wpa_supplicant go on counting at each reconfigure.
- **Result 3.5.1-rc2 (`d300c516`, signed) on IPCAM1, SD card, 2026-12-24, silent:** commands of the page (add, main, delete, refusals
  `OUT_OF_DATE`, `INVALID_PSK`): right, reconnected in 1-2 s each time, same address. `next`: 1 s. The way back came at the first
  scan (10 min), without the second look nor the log line: wpa_supplicant joins the network of highest priority after any scan.
  Fixed in rc3 (main network set aside, `disable_network`).
- **Result rc3 / rc4 on IPCAM1, 2026-12-24, silent:** on the fallback, three scans by hand no longer bring it back. The first
  automatic look (one scan) missed an access point at -46 dBm; the next one, 5 min later, saw it twice and joined it (16.5 min after the
  change, video clients kept). rc4 (`2678dfb0`, signed `b0b2065e`) scans up to three times per look.
  Recette `--disruptive` on the card (rc3 image with the rc4 script): **46/0/48**. rc4 in flash: settings and both networks kept,
  2/2 silent restarts, one more change of network.
- **Still to do:** an access point really switched off (owner), its cable out, another subnet, the page in a browser on the camera, a long run.
- **Result 2027-01-01, IPCAM1 (3.6.1 F7 A/B, live `events-last.log`):** real transition from `<SSID principal>` to `<SSID secours>` at `00:40`, then automatic failback to `<SSID principal>` (`-56 dBm`) at `00:51–00:52`.

### NETGUARD-PEERS A silent gateway alone is no longer an outage (`[netguard-peers]`, branch `DEV`, 3.5.1) — `passed on IPCAM1` (SD + flash, 23/12, signed 3.5.1-rc1)

- **Why (2026-12-22, both cameras on rc13):** the router answered only 40-80 % of the pings for about a day. Same minute, from
  the cameras: neighbour camera 2 % lost, Internet 0 %. `net-guard` counted 120 outages in 23 h (80 IPCAM1, 40 IPCAM2), 23
  reassociations, 5 "settings applied again", 2 chip probes. Several false outages lasted more than 5 min: with the probe
  at 5 min (NETGUARD-REPROBE5, 3.5.0) they would reset the chip. `wifi-rescue` used the same single test (10 min ->
  the rescue access point takes `wlan0`).
- **What:** `scripts/link-peers.sh`, used by `net-guard.sh` and `wifi-rescue.sh`: gateway silent -> ping `NET_GUARD_PING`, then the
  machines with an ESTABLISHED TCP connection (`/proc/net/tcp`), then the DNS servers; 4 pings of 2 s at most. One answer = the
  network works. An open connection alone is no proof (it survives a dead link). Not on the rescue access point.
- **Switch / way back:** `NET_GUARD_PEERS=0` in boot.conf = the gateway alone.
- **Host:** `tests/test_regressions.py::NetGuard` (`peers`, `silent_gateway`, `dead_network`, `no_proof`).
- **Camera test (no restart):** run the new script beside the old one with `NG_STATE`, `NG_PERSIST`, `NG_PING`, `NG_REBOOT` and the
  Wi-Fi commands replaced by stubs. Pass: gateway stub silent -> no `down_since`; everything silent -> reboot stub at 15 min.

- **Result 2026-12-23, IPCAM1 (rc13 in flash, script of `cebe3849` run from /tmp, no restart, live guard untouched):**
  real gateway: up. Gateway stub silent, 5 checks over 8000 s of simulated uptime: no `down_since`, first connected machine
  answered each time, one log line. `NET_GUARD_PEERS=0`: outage as before. All silent: reassociation +121 s, probe +301 s,
  reboot stub +901 s, 4 other addresses pinged per check. Everything dead costs 2 s per address. `wr_link_ok`: gateway silent
  -> up, all silent -> down. 
- **Result 3.5.1-rc1 (`b4fb4b14`, signed `b0b2065e`) on IPCAM1, 2026-12-23, silent (`BOOT_SOUND=0`): passed.**
  - SD card: recette `--disruptive` **45/0/49**. Live guard with a default gateway that does not exist, LAN intact, 7 min:
    one line "the gateway ignores pings but the network works", no outage, no reassociation, video without a drop.
  - A real outage during the recette (the access point: both cameras at the same minute, no signal on IPCAM1) was reported
    as one, 128 s. So the guard still sees real cuts.
  - Flash (`update66.sh`, backups on the card): settings kept, TLS 1.3, 3/3 silent restarts (107-109 s), dmesg clean,
    MemAvailable 13.4 MB. No recette in flash this time. An attempt to repoint the gateway with `arp -s` proved nothing (no
    `arp` in the image): use `route del default; route add default gw <free address>`.
  - Not done: IPCAM2 (still 3.5.0-rc13), a long run.
- **Result 2026-12-28 / 2026-12-30, both cameras (3.6.1 F7 A/B, live `events-last.log`):** both `IPCAM2` (2026-12-28) and `IPCAM1` (2026-12-30) logged `"the gateway ignores pings but the network works (another machine answered)"` with no false outage or reboot.
- **MEM-STEPS (to watch, both cameras on rc13, 35 h):** MemAvailable falls in steps that do not come back: IPCAM2 14.5 -> 12.6 MB
  (1.1 MB in the minute of the outage of 12-22 20:43 UTC), IPCAM1 12.7 -> 11.3 MB; free order-7 blocks 23 -> 19 and 20 -> 15.
  Not in slab, anonymous pages or tmpfs. Flat for 11 h afterwards. A link with the outages is possible, not shown.
  **3.5.1-rc1, IPCAM1, 2026-12-24: not a leak with time.** Flat at 12.5 MB for 13 h, then one step (free -3.9 MB, of which 1.5 MB of file
  cache) in the minutes when the owner used the web page and changed the Wi-Fi. Scans, 24 pictures and the page's reads repeated
  by hand took nothing more. What keeps the remaining 2 MB is not known.

### AWB-06-08 White balance bounds for green/outdoor scenes (`[awb]`, branch `DEV`) — `to test`, **off by default since 3.5.1**

- **What:** from the `antibill51` fork, made for one green outdoor scene:
  - `AWB-06`: `RTSP_AWB_MAX=340` limits the extra gain to x1.33, with a mirrored floor (automatic mode, or manual mode without AWB-07).
  - `AWB-07`: `RTSP_AWB_RATIO=1` bounds the final `R/G` and `B/G` ratios of the manual mode (1.0..1.75).
  - `AWB-08`: with `RTSP_AWB_RATIO=1`, the base `mwb_g > 280` is brought to `262`, ratios kept.
  - Web UI: a dirty form re-enables its submit button (always on).
- **Why off (2026-12-23):** the settled gains of our cameras (`awb.state`) are outside: `B/G` 2.74 (IPCAM1) and 2.52 (IPCAM2) under
  lamps, 1.98 and 1.87 by day. The bounds would cut the blue by 31-36 % in the evening, 6-12 % by day: yellow picture.
  Computed from the saved gains, not seen on a picture. Default = the behaviour of 3.5.0.
- **Test:** an outdoor camera with green foliage, `RTSP_AWB_RATIO=1` in `/mnt/config/rtsp.env`, snapshots before / after.

### V35-ULTIMATE 3.5.0 ultimate pack: WireGuard QR, S3 clips/timelapse + UI, Fleet RAM/drops/privacy, ONVIF Push, ePTZ, config backup, Away siren, Telegram commands, named zones & tripwire (branch `DEV`) — `to test` (IPCAM1 SD -> flash, then IPCAM2 flash)

- **What:** all additions landed after `rc8` on `DEV` (every new feature off by default): WireGuard SVG QR code +
  copy/download `.conf` (`[wireguard-qr]`, `[ui-3.5-polish]`); S3 SigV4 for alert MP4 clips, daily timelapse export,
  and UI fields (`[s3-clips-timelapse]`, `[ui-3.5-polish]`); Fleet RAM/drops via mDNS TXT + Privacy On/Off actions
  (`[fleet-metrics]`, `[ui-3.5-polish]`); complete `config_exchange.cgi` (`[config-exchange-3.5]`); ONVIF
  WS-BaseNotification Push (`Subscribe`/`Notify`, `[onvif-push]`); Live ePTZ 1x–4x zoom + presets (`[live-eptz]`);
  scheduled WebDAV/S3 config backup (`[config-backup]`); Away-mode auto-siren, alert snooze, MQTT `osd_note`, Telegram
  quick commands (`[osd-siren-telegram]`); signed expiring snapshot links (`[share-snap]`); opt-in named motion zones
  and directional tripwire in `tc100_rtsp` (`[motion-zones-tripwire]`); Grafana dashboard (`[grafana]`).
- **Switch / way back:** every new feature is off by default; `rc8` signed package is the way back.
- **Test:** SD trial + recette on IPCAM1, then flash; verify QR scan with WireGuard phone app, Fleet RAM/drops +
  privacy toggle, Live ePTZ zoom/pan/presets, ONVIF Push with an NVR/client, S3 clip/timelapse upload, Telegram
  `/help` & `/snooze10`, named zones (`/tmp/md_active_zones`) & tripwire (`/tmp/md_tripwire`).
- **Pass:** recette >= 43/0, 10/10 restarts, MemAvailable within ~100 KB of rc8 with features off, zero kernel or
  daemon warnings.

### RC10-REVIEW Corrections of the rc9 additions (`[rc10-review]`, branch `DEV`) — `passed on IPCAM1 except the owner's items` (10/12)

- **What:** "Share link" button and `share_snap` command removed (the link was never served); config backup: daily
  housekeeper job (boot + save), every `secret-modes.sh` secret left out by default, `backup.conf` 0600; ONVIF push:
  127.x consumers refused on the camera (`TC100_ONVIF_PUSH_LOOPBACK=1` in tests only); Fleet privacy on/off: the remote
  answer read correctly. UI wiring audit (08:30): every element the scripts use exists, every command the pages call is
  handled, every new setting is saved, read back, validated and exported; fixed: the named-zone filter of
  `action.d/detection.sh` and the OSD-note filter of `mqtt-bridge.sh` (`tr` ranges ",-_" and "+-°" let ; < > \ ` in),
  two help texts of Alerts shown in English in every language, zone/tripwire defaults documented in `motion.conf.dist`.
- **Test:** (1) Live page: no "Share link" button. (2) Settings backup on with an address: `housekeeper.sh job list`
  shows `config-backup`; off: gone; after a reboot with it on: back. `ls -l /mnt/config/backup.conf` = `-rw-------`.
  (3) "Back up now" to a listener (`nc -l`): the archive holds no `user.pwd`, `rtspserver.conf`, `wireguard.conf`,
  `api-token.hash`, `backup.conf`. (4) ONVIF Subscribe with `http://127.0.0.1:80/...`: fault. (5) Fleet privacy on/off
  on this camera: done.
  (6) Settings -> Detection: a zone name with `;<>\` is saved without those characters; MQTT `osd_note` "21.5°C" shown
  as such, with `;` or a backquote stripped. (7) Settings -> Alerts in French: the login help is in French.
- **Pass:** all seven. Host: `tests/test_config_backup.py`, `tests/test_onvifd_push.py`, `tests/test_fleet.py`,
  `tests/test_rc10_filters.py`.

### RC10-PREDEPLOY Second review of the rc10 additions before any camera ran them (`[rc10-predeploy]`, branch `DEV`) — `passed on IPCAM1 except the owner's items` (10/12)

- **What:** Away siren moved ahead of the alert gates of `notify.sh` (no channel needed; motion + Away; one per
  `NOTIFY_SIREN_COOLDOWN` s, default 60; held by a snooze; custom siren first); Telegram `/siren` takes `sound_path siren`;
  `/privacy30` ends only its own privacy (token in `/tmp/.tg_privacy_timer`); `tc100_rtsp` writes
  `/tmp/md_active_zones` when the zones hit change and removes it when none is hit (and when the zones are cleared);
  `onvifd` refuses a push consumer on one of the camera's own addresses (`getifaddrs`, 127/8 left to its own rule); the
  upload login refuses control characters. Found in the SD trial (10/12): config backup built with `tar | gzip` (the
  camera's busybox tar has no `-z`: every backup failed), copies of secret files / host keys / `*.psk` / `*.key` /
  `*.pem` / `*.hash` left out, "Back up now" reports "off or no address" (status 3), its messages translated; the
  recette reads `/var/log/messages`.
- **Switch / way back:** `NOTIFY_SIREN_AWAY=0` (default) = no siren; zones and tripwire empty/off by default.
- **Test:** (1) every alert channel off, `NOTIFY_SIREN_AWAY=1`, Away: a hand in front of the lens = siren; again within
  60 s = none; Present = none; `/tmp/.notify_snooze_until` in the future = none. (2) Telegram `/siren` (owner) with a
  custom siren = the custom one. (3) `/privacy30` then `/privacy`: still on after 30 min (owner, or the timer shortened by
  hand). (4) A zone set: motion in it = `/tmp/md_active_zones` with its name; motion only outside it = file gone.
  (5) ONVIF Subscribe to `http://<camera LAN address>/` and to its `wg0` address: fault.
- **Pass:** all five (2 and 3 need the owner's Telegram). Host: `tests/test_rc10_predeploy.py`,
  `tests/test_onvifd_push.py`.

### P36-03 Motion false-positive filter: global brightness changes, day/night switch, single-cell flickers (`[p36-03]`, branch `DEV`) — `partly passed: day/night hold` (IPCAM1 rc7, 2026-12-09; light, headlights, walk: owner) (one camera, SD card first; off by default; no flash write)

- What: `tc100_rtsp` (motion grid, `md_frame`) passes each 250 ms sample through `mdf_sample` (`src/tc100rtsp/util.h`) before the hit counter: a sample where more than `MOTION_FILTER_GLOBAL_PCT` percent of the watched cells changed is dropped; samples within `MOTION_FILTER_IR_HOLD_S` s of a day/night (black and white, `/tmp/tc100_bw`) switch are dropped; a run of changed samples must last `MOTION_FILTER_MIN_MS` ms. Settings in `motion.conf` (single source; Settings -> Motion & Sound -> "Ignore false alarms"). The counter of filtered events: `/tmp/md_filter_stats` (`filtered=N`) and the log line `motion filter: on ...`. Host tests: `test_util.c` (synthetic cell sequences) and `tests/test_p36_03.py`.
- Switch: `MOTION_FILTER=0` (default) in `/mnt/config/motion.conf`; `tc100_rtsp` rereads it within 2 s, no restart. Not covered: the encoder-size detector (`RTSP_MD_ENC`), which also sees a light change; `RTSP_MD_ENC=0` to test the grid alone.
- Test: (1) filter off: walk in front of the camera: `motion_on` as before. (2) `MOTION_FILTER=1`: switch a room light on/off in view, pass headlights across the picture (or cover and uncover the lens): no `motion_on` in `/tmp/log/motion-events.log`, `filtered=` grows. (3) at dusk, let the camera switch to night mode and back (or `touch /tmp/tc100_bw`, remove it): no event for 5 s after the switch. (4) a person walking for 2 s or more: `motion_on` still comes (about 0.25 s later than with the filter off: the run must last MOTION_FILTER_MIN_MS). (5) a small flicker (a leaf, a fly on one cell): no event.
- Pass: (2), (3) and (5) give no event while (4) does; with the filter off the behaviour of (1) is unchanged. Note any missed real motion: lower `MOTION_FILTER_GLOBAL_PCT` is the wrong way, raise it (up to 100) or lower `MOTION_FILTER_MIN_MS`.
- **Result (09/12 evening, IPCAMERA1):** `MOTION_FILTER=1` with motion detection on for a minute: a day/night switch (`/tmp/tc100_bw`) counted `filtered=1`. Light / headlight / walk tests: owner. Detection put back off (owner's setting), the filter left on.

### P36-04 ONVIF motion events with the WS-Addressing header, for NVRs (`[p36-04]`, branch `DEV`, rc7) — `header passed; NVR events: owner` (IPCAM1 with ONVIF on; one NVR or ONVIF client; no flash write)

- **What:** the Events service of `tc100-onvifd` (PullPoint, two motion topics, present since 2026-11-05) adds
  `<s:Header><wsa:Action>` (the WSDL output action of each answer) and `wsa:RelatesTo` (the request MessageID), also on
  a PullMessages answered after its wait; faults of that service carry the SOAP fault action. Other services unchanged.
- **Switch / way back:** ONVIF itself is off by default (Services); with it off nothing changes. The rc6 `tc100-onvifd`
  is the way back.
- **Test:** ONVIF on, motion detection on. (1) Home Assistant ONVIF integration (already used): the motion binary sensor
  still follows a hand waved in front of the lens. (2) One NVR the owner has (Synology Surveillance Station, Blue Iris,
  ONVIF Device Manager): add the camera as ONVIF, enable its motion event, wave a hand: the NVR logs a motion event
  within ~2 s; idle 10 min: no false event. (3) ONVIF Device Manager "Events" view: messages arrive, no SOAP error.
- **Pass:** (1) unchanged; (2) or (3) sees the motion events. Host: `tests/test_onvifd.py`
  (`test_events_answers_carry_ws_addressing`), fuzz `onvif` 90 s clean.
- **Result (09/12 evening, IPCAMERA1):** GetServiceCapabilities on :8081/onvif/event_service answers with `wsa:Action` (EventPortType/GetServiceCapabilitiesResponse) and `wsa:RelatesTo` = the request MessageID; a protected call without login: fault with the SOAP fault action. The PullPoint flow needs the camera password: Home Assistant / NVR test by the owner.

### P36-05 Fleet card: the TC100 cameras of the network and one action for all (`[p36-05]`, branch `DEV`, rc7) — `passed except the remote action with IPCAM2's password` (IPCAM1 rc7/rc8, 2026-12-09) (IPCAM1 on rc7 with IPCAM2 on 3.4.0 on the same Wi-Fi; no flash write)

- **What:** `bin/tc100-mdnsbrowse` (one `_http._tcp.local` PTR query, legacy unicast, 1.5 s, the cameras with TXT
  `model=TC100`), `tc100-mdnsd` TXT `up=`, `scripts/action.d/fleet.sh` (`fleet_info` read, `fleet_save`, `fleet_apply`),
  Settings -> System -> Fleet card, `boot.conf FLEET_ENABLE=0`.
- **Switch / way back:** `FLEET_ENABLE=0` (default): no browse, the card shows only its switch.
- **Test:** (1) Fleet on, "Search the network": IPCAM1 "(this camera)" and IPCAM2 (version 3.4.0, no uptime: the 3.4
  responder has no `up=`), each link opens that camera. (2) Action "Presence mode: Away" on IPCAM1 only: applied, the
  Presence card shows Away. (3) Both cameras, "Check for update", with IPCAM2's web password: both "done" (IPCAM2 may
  answer "refused" if 3.4.0 lacks the command: note it). (4) A wrong password: IPCAM2 "password refused", IPCAM1 still
  done. (5) `ps` and `logread` during (3): no password. (6) Fleet off: the list empties, an action is refused.
- **Pass:** (1), (2), (4), (5), (6); (3) as noted. Host: `tests/test_fleet.py` (fake responders, the real responder
  under qemu, the action commands with a fake `tc100-fetch`).
- **Result (09/12 evening, IPCAMERA1):** Fleet on: IPCAMERA1 (rc7/rc8, uptime) and IPCAMERA2 (3.4.0, no `up=`) listed in 3 s. Update check on this camera: done; IPCAM2 without password: "password needed"; a wrong password: "password refused" in 3 s, no password in any log; an address not in the list: refused, never asked. Remote presence/update with the real password: owner.

### P36-06 Active security alerts: lockout of an address, password / policy / token change (`[p36-06]`, branch `DEV`) — `passed (MQTT event)` (IPCAM1 rc7, 2026-12-09; Telegram/Ntfy channel: owner) (one camera and a second device on the LAN, SD card first; nothing touches the flash)

- **What:** `notify.conf` `NOTIFY_SECURITY=1` (Settings -> Alerts, *Alert when an address is locked out or the password or
  security settings change*; default 0, owner's decision of 2026-12-09) sends one `security` event through the channels
  already on (Telegram, Ntfy, webhook; `NOTIFY_EVENTS` does not filter it, no picture, no cooldown of its own) and one MQTT
  event `{"type":"security","reason":...}` on the `event` topic. Sources: (a) the two web fronts write ONE line when they
  lock an address (`httpfront: login failures, a.b.c.d locked out for 5 min` in `/tmp/log/httpfront.log`,
  `tc100-httpsd: login failures, a.b.c.d locked out for 300 s` in `/tmp/logs/https-server.log`; needs `WEB_LOCKOUT=1`, the
  default; the fronts start no process); `scripts/security-alert.sh watch`, a housekeeper job every 60 s that exists only
  while the switch is on (registered at boot by `v3/autorun-linux66.sh`, added / removed by the Settings save), reads the
  new lines with a line cursor; (b) the CGI paths `set_http_password` / `set_all_password`, `set_update_sig_policy`,
  `set_api_token` (create / revoke) call `security-alert.sh change KIND`. Rate limits (RAM, `/tmp/security-alert`): one alert
  per address per 5 min, at most 6 lock alerts an hour, at most 6 change alerts an hour. The text holds the address or the
  name of the change, never a password, token or user name. A log shortened by `log-cap` can hide a lock line written in
  the same 10 minutes is found again (cursor = line count + last line read; a rewritten log is rescanned). A 65-address attack
  (shared overflow refusal) writes one "login failures from many addresses" line and gives one alert. The policy alert
  fires only when `UPDATE_REQUIRE_SIG` really changes; each kind of change has its own 6 an hour. A presence profile with
  notifications off does not hold a `security` alert.
- **Switch to turn it off:** `NOTIFY_SECURITY=0` (default) in `notify.conf` or the page switch (the job is removed at once).
- **Test:** (1) Switch on with one channel (Telegram or Ntfy) and save. (2) From a second device on the LAN, 10 wrong
  logins on `http://<camera>/` in a minute: one alert with that device's address within about 60 s, then no second one for
  that address during 5 min (more wrong logins while locked change nothing: the front already closes the connection).
  (3) The same on `https://<camera>/`: one alert (the address may repeat after 5 min). (4) Change the web password in
  Settings: one alert "The web password was changed" (and the password nowhere in it); change it back. (5) Save the update
  signature policy (Settings -> Security): one alert. (6) Create then revoke the API token: two alerts. (7) Switch off,
  repeat (2) and (4): nothing arrives, `sh /mnt/scripts/housekeeper.sh job list` has no `security-alert`. (8) Switch on
  again: the locks of step (2) are not replayed. (9) `grep -ri "pass\|token" /tmp/security-alert` empty.
- **Pass criteria:** exactly one alert for the 10 wrong logins (address correct, from both fronts at most one per 5 min),
  one per change, none when off; no secret in any message, MQTT event or state file; the 6 per hour cap holds (loop of 8
  addresses from a script: 6 alerts); web UI and RTSP unaffected, `housekeeper` CPU unchanged when off.
- **Results:**
- **Result (09/12 evening, IPCAMERA1):** `NOTIFY_SECURITY=1` (job armed): 10 wrong logins from IPCAM2 locked it out (`httpfront: login failures, ... locked out for 5 min`); one alert, published on MQTT (no Telegram/Ntfy channel configured). Note: the 3.4.0 `tc100-fetch` of IPCAM2 ignores TC100_FETCH_USER (3.5 feature).

### P36-07 Alert pictures to an S3 / MinIO bucket, AWS Signature V4 in `tc100-fetch` (`[p36-07]`, branch `DEV`, rc7) — `passed (signature checked offline)` (IPCAM1 rc7, 2026-12-09; a real MinIO: owner) (IPCAM1; a MinIO on the NAS (Docker) or any S3 bucket; no flash write)

- **What:** `tc100-fetch --aws-sigv4 provider1:provider2:region:service` (curl's option): SigV4 `Authorization`,
  `x-amz-date`, `x-amz-content-sha256` (s3), the keys from `TC100_FETCH_USER` (never in argv). `notify.sh` adds it when
  `NOTIFY_UPLOAD_SIGV4` is set; `config-transaction.sh` kind `sigv4_optional`; settings exchange field
  `notify.upload_sigv4`.
- **Switch / way back:** `NOTIFY_UPLOAD_SIGV4=""` (default) = the WebDAV PUT as in rc6.
- **Test:** (1) MinIO on the Synology (Docker `minio/minio`, port 9000), bucket `tc100-clips`, an access key allowed
  `s3:PutObject` on that bucket only. (2) `notify.conf`: `NOTIFY_UPLOAD_URL="http://<nas>:9000/tc100-clips"`,
  `NOTIFY_UPLOAD_AUTH="<access>:<secret>"`, `NOTIFY_UPLOAD_SIGV4="aws:amz:us-east-1:s3"`, an alert channel on. (3) Wave a
  hand (motion alert): the picture appears in the bucket as `<camera>_<date>_motion_0.jpg` within a few seconds; MinIO
  shows no signature error. (4) A wrong secret: no object, `/tmp/logs` shows nothing secret; `ps` during an upload
  shows no key. (5) From the camera shell: `TC100_FETCH_USER=<access>:<secret> /mnt/bin/curl -sS -f --aws-sigv4
  aws:amz:us-east-1:s3 -T /tmp/x.jpg http://<nas>:9000/tc100-clips/x.jpg` returns 0. (6) Empty `NOTIFY_UPLOAD_SIGV4`:
  the WebDAV upload of rc6 still works if one was set.
- **Pass:** (3), (4), (5), (6). Host: `tests/test_fetch_sigv4.py`, `tests/test_notify_burst.py`, fuzz `fetch_args`.
- **Result (09/12 evening, IPCAMERA1):** `NOTIFY_UPLOAD_SIGV4="aws:amz:us-east-1:s3"`, a motion alert sent its picture to a listener on the camera (`nc -l`): `PUT /tc100-clips/IPCAMERA1_..._motion_0.jpg`, 126,806 bytes JPEG, signed headers `host;x-amz-content-sha256;x-amz-date`; an independent S3-style verifier on the Mac: body SHA-256 matches, signature VALID with the right secret, INVALID with another. Settings put back (no bucket here).

### WIREGUARD-01 WireGuard VPN: kernel 6.18 built in, `wgctl`, Settings -> Network -> VPN (`[wireguard]`, branch `DEV`, rc7) — `passed (LAN, user-space test peer)` (IPCAM1 rc7/rc8, 2026-12-09; owner phone and remote case to do) (IPCAM1, SD card first; off by default; a phone with the WireGuard app; no flash write by the change itself)

- **What:** `CONFIG_WIREGUARD=y` in `patches/kernel-6.18/defconfig` (+25.5 KB; local zImage 1,761,120 bytes, limit
  1,892,352); `bin/wgctl` (link, keys, peers over generic netlink); `config/wireguard.conf` (0600, `WG_ENABLE=0`);
  `scripts/wireguard.sh` (check, start/stop, info, add_phone, del_peer, newkey); `controlscripts/wireguard`; boot step
  12b (after the clock, detached, not in safe mode); `netacl_allow_list` adds the tunnel subnet while on; action
  commands `wireguard_*`; the VPN card. Design and sizes: `docs/linux-port/upgrade-3.5/wireguard.md`.
- **Switch / way back:** `WG_ENABLE=0` (default; the card's switch or the Services page). Without the new `c66.img`
  (6.6 kernel) the service only logs "kernel has no WireGuard".
- **Test:** (1) boot rc7 from the card, VPN off: `ls /sys/module/wireguard` exists, no `wg0`, MemAvailable within
  ~100 KB of rc6, the recette as usual. (2) Settings -> Network -> VPN: "Add a phone", import the `.conf` in the
  WireGuard app of a phone on the home Wi-Fi (`WG_PUBLIC_HOST` empty = the camera's LAN address); switch on, Save; the
  camera public key shows. (3) The phone connects: handshake shown on the card within a few seconds; through the tunnel
  (camera tunnel address, 10.99.0.2 by default): the web page, RTSP main and sub, ssh; an address outside the LAN and
  the tunnel is still refused by the web page. (4) `wgctl show` prints no private key; `ls -l /mnt/config/wireguard.conf`
  is `-rw-------`, also after the Services "Boot" toggle. (5) Reboot: `wg0` comes back once ntpd has set the clock
  (`logread | grep wireguard`). (6) If a WireGuard server exists: peer 1 with its endpoint and keep-alive 25, no port
  forward; a handshake every 2 minutes; RTSP for 1 h through it, `top` CPU and MemAvailable noted. (7) Switch off: `wg0`
  is gone at once, nothing listens on UDP 51820.
- **Pass:** steps 1-5 and 7 as written; no kernel warning in `dmesg`; with the VPN off the stability of rc6 is unchanged.
- Host tests: `tests/test_wgctl.py`, `tests/test_wireguard_sh.py`, `tests/test_musl_programs_qemu.py` (ARM wgctl under
  qemu), `tests/test_harden.py`. Real kernel: `wgctl up/show/down`, a handshake and 8/8 pings between two network
  namespaces on a Linux VM (2026-12-09).
- **Result (09/12 evening, IPCAMERA1):** (1) off: module loaded, no `wg0`. (2)-(3) switched on by `wireguard_save`, "Add a phone" .conf (Endpoint = LAN address); a user-space WireGuard peer on the owner's Mac (Noise IKpsk2 in Python, no root): handshake 31-32 ms, 5/5 pings, TCP SYN-ACK on 80, 554, 22, 443, 8081, RST on a closed port; `wgctl show` and `wireguard_info` never print the private key; `netacl_allow_list` adds 10.99.0.0/24. (4) flash: `wireguard.conf` 0600, kept by the Services Boot toggle path. (5) `wg0` back after every restart (16/16), up after the clock (59 s typical). (6)/(7) remote case and switch-off with a phone: owner. Test peer removed afterwards.

### MQTT5-01 MQTT 5 in `tc100-mqttd`, auto by default (`[mqtt5]`, branch `DEV`) — `to test` (one camera, SD card first; the owner's broker; no flash write)

- **What:** the C MQTT bridge connects with MQTT 5 and falls back to 3.1.1 at once when the broker speaks only 3.1.1
  (`MQTT_PROTOCOL=auto`, new in `config/mqtt.conf.dist`; the level that worked is kept in `/tmp/tc100-mqttd.proto`
  until the next reboot; a close or no CONNACK at MQTT 5 only gives 3.1.1 for that one connection, remembered after 3
  such connections). Review fixes: Retain Available / CONNACK 0x9A hold for one MQTT 5 connection only, one log line
  per connection for publishes over the broker's Maximum Packet Size, hint / status / pid / log opened with
  O_NOFOLLOW; the main page status line says "refused by the broker (code N)" for refusals other than 4/5/134/135.
  MQTT 5: Maximum Packet Size 4099 announced, no topic alias, SUBSCRIBE with No Local and
  Retain Handling 2, the broker's Server Keep Alive / Maximum Packet Size / Retain Available honoured, DISCONNECT from
  the broker logged with its reason, AUTH refused. Status file: `<time> fail <code>` with the MQTT 5 reason in decimal
  (134 bad user name or password, 135 not authorized); Settings -> Integrations explains 4/5 and 134/135, other codes
  are shown as `Refused (Code N)`. Without a camera: `sh tests/docker/mqtt5-brokers.sh` passed on 2026-12-08
  (Mosquitto 2: auto/5/3.1.1 each seen by `mosquitto_sub -V mqttv5` and `-V mqttv311`: availability, discovery,
  command round trip, retained offline at stop; Mosquitto 1.4 (3.1.1 only): auto falls back, forced 5 = `fail 1`;
  NanoMQ: as Mosquitto 2; wrong password: `fail 135` (auto, 5) / `fail 5` (3.1.1), never a level switch; broker
  restart: reconnected).
- **Switch to turn it off:** `MQTT_PROTOCOL=3.1.1` in `/mnt/config/mqtt.conf` (the 3.4.0 behaviour), then
  `/mnt/controlscripts/mqtt-bridge stop; /mnt/controlscripts/mqtt-bridge start`.
- **Test** (the owner's broker, e.g. the Home Assistant Mosquitto add-on; the password typed by the owner, never in a
  log or in chat):
  1. `MQTT_PROTOCOL` absent or `auto`: `grep 'MQTT connected' /tmp/log/mqtt-bridge.log` says `protocol=5`;
     `cat /tmp/tc100-mqttd.proto` = `5`; in Home Assistant the device and all its entities are there and available;
     toggle the IR LED switch and press Take Snapshot from Home Assistant (command round trip; the state follows).
  2. Restart the broker (add-on restart): the camera comes back by itself within ~30 s (`MQTT connected` again with
     the same protocol, entities available again, a command works).
  3. `MQTT_PROTOCOL=5`, restart the bridge: same as 1. Then `MQTT_PROTOCOL=3.1.1`: `protocol=3.1.1`, same as 1,
     `/tmp/tc100-mqttd.proto` not rewritten.
  4. Wrong password in Settings -> Integrations (auto): the badge says `Login Refused (Code 134)` or `(Code 135)`
     (Mosquitto answers 135) with the right explanation, the log has `CONNACK 13x, MQTT 5` and no `trying MQTT`;
     with `MQTT_PROTOCOL=3.1.1`: code 4 or 5. Put the right password back: `Connected (OK)`.
  5. A retained command (`mosquitto_pub -r -t <root>/command -m '{"cmd":"snapshot"}'`): runs once live, not again
     after a bridge restart; clear it with `mosquitto_pub -r -n -t <root>/command`.
  6. `pidof tc100-mqttd`, `VmRSS` in `/proc/<pid>/status` as before (about 430 kB), no new line in `dmesg`.
- **Pass:** 1-5 as described with the owner's broker, nothing lost in Home Assistant compared with 3.4.0; then
  the entry can be closed (`auto` is already the default).

### SIGN-RELEASE Release signed with one command, cameras offer it only once signed (`[sign-release]`, R4c, branch `DEV`) — `to test` (on the rc2 release; the owner's Mac; one camera; the install itself is the usual web update and writes the flash only with the owner's agreement)

- **What:** the CI publishes the package of a `v3*` tag as `tc100-<version>-update-unsigned.tar` (SD zip and other files
  unchanged; `SHA256SUMS.txt` / `MD5SUMS.txt` list the unsigned name). On the owner's Mac, `sh scripts/sign-release.sh
  <tag>` downloads it with `gh`, checks it against `SHA256SUMS.txt`, signs it with the key of `~/.tc100-keys/`, verifies
  it as the camera does with `v3/install/update-keys/`, uploads it as `tc100-<version>-update.tar` and updates the
  checksum lists. `scripts/update-check.sh` offers a release only when that canonical asset exists. Detail:
  [upgrade-3.2/sign.md](upgrade-3.2/sign.md) step 3.
- **Switch to turn it off:** none needed on the camera (an unsigned-only release is simply not offered; manual upload
  unchanged). Way back for the release: upload a package by hand (`gh release upload <tag> <file>`), or sign by hand with
  `sign_update.py sign`.
- **Test:** (1) After the CI published `v3.5.0-rc2`: the release page shows `tc100-3.5.0-rc2-update-unsigned.tar`, no
  `tc100-3.5.0-rc2-update.tar`; `SHA256SUMS.txt` lists the unsigned name. (2) On the Mac, from the repository:
  `sh scripts/sign-release.sh v3.5.0-rc2`: one line `signed, key b0b2065e, ready`, no question asked, nothing about the key
  file in the terminal. (3) The release now has `tc100-3.5.0-rc2-update.tar`; `SHA256SUMS.txt` and `MD5SUMS.txt` have its
  line (`shasum -a 256` of the downloaded file matches). (4) Run the command again: `already signed, key b0b2065e, ready`,
  nothing uploaded. (5) IPCAM1, `UPDATE_REQUIRE_SIG=1`): Settings -> Update & backup -> manual upload of
  `tc100-3.5.0-rc2-update.tar`: "Signed (key b0b2065e)" and the install button (install only with the owner's
  agreement). (6) One-click: `releases/latest` skips pre-releases, so this part waits for a full release (or a test
  release marked latest): before signing *Check for update* says the camera has the latest release and
  `/tmp/update_status.json` has `"update_available":0`; after signing it offers the version and *Download and verify*
  ends with "Signed (key b0b2065e)" (see OTA-01).
- **Pass:** (1)-(5), and (6) at the first full release; then the entry can be closed.
- **Result 2026-12-26 / 2026-12-28 / 2026-12-30:** `sh scripts/sign-release.sh` succeeded (`signed, key b0b2065e, ready`) on `v3.6.0`, `v3.6.1`, and `v3.6.2` (F6 canonical package). Follow-up: F7 A/B package (`tc100-<ver>-f7-update.tar`) is not yet renamed/signed by CI and `sign_update.py` (tracked in [plan-3.6.3.md](plan-3.6.3.md) Lot 1).

### OTA-01 One-click signed update from the web UI (`[ota-3.5]`, roadmap 3.5.0 R3, branch `DEV`) — `to test` (SD card first, then a flash camera with and without a card; the install step is the usual web update and writes the flash only with the owner's agreement)

- **What:** Settings -> Update & backup -> *Check for update* (`update.cgi` `POST cmd=check` = `scripts/update-check.sh
  --force`) shows the latest release, its size and notes link; when it is newer, *Download and verify* (`POST cmd=fetch`)
  downloads `tc100-<version>-update.tar` with `tc100-fetch -L` in the background into the same tail as the manual upload
  (unpacked as it arrives; without a card the services are stopped when RAM is short, the camera restarts if the package
  is refused or not installed within 15 min; `update66.sh check`: signature -> SHA256SUMS -> md5 -> sizes). Progress
  through `GET cmd=fetchstatus`. The page then shows the usual "Firmware X is valid" and the *Install & reboot* button:
  the download never installs. Refused (button disabled with the reason) when `UPDATE_REQUIRE_SIG` is not 1, no public
  key is installed, the release is not newer, it has no update package, the clock is before the build, or the camera
  runs from the SD card. Only `https://github.com/morgeek/TECKIN-TC100-Anyka-AK3918/releases/download/<tag>/tc100-<ver>-update.tar`
  is accepted (fixed in the firmware); the package must be signed by a key of the camera and carry the tag's version.
- **Switch to turn it off:** nothing runs unless the button is pressed; `UPDATE_REQUIRE_SIG=0` refuses it. The way back from
  the code is the previous stack (manual upload unchanged).
- **Test:** (0) on the camera, `openssl s_client`-checked chains of `api.github.com` and `release-assets.githubusercontent.com`
  verify against `/mnt/ext/etc/ssl/certs/ca-certificates.crt` of this build (`openssl verify -CAfile`, from a PC with the
  file) — study (c) 3.2. (1) SD-card boot: the button is refused with "Running from the SD card". (2) Flash camera with a
  card, policy 1 and the key installed, a real signed GitHub release newer than the camera (a pre-release cannot be used:
  `releases/latest` skips them, so publish a test release or test when the next one is out): *Check for update* shows it;
  *Download and verify* goes through download -> check; the page shows "Firmware X is valid" with "Signed (key b0b2065e)";
  `/mnt/sd/tc100-3/update` holds the files; *Install & reboot* only with the owner's agreement (usual web update rules).
  (3) The same without a card: the video stops if RAM is short ("Making room in memory"); after a *Discard* or 15 min without
  install the camera restarts and the video is back. (4) Refused cases: `UPDATE_REQUIRE_SIG=0` (button disabled, reason
  shown, manual upload still works); key removed from `/mnt/config/update-keys` on a build without the shipped key, if
  available; clock set to 2020 (`date -s`): "set the time first". (5) Wi-Fi cut at about 50 % of the download: a clean
  error ("could not reach GitHub" / "stopped before the end"), nothing staged, services back (restart if they had been
  stopped). (6) `cat /tmp/update_status.json`: `asset_url` is the exact release address. (7) `grep update.cgi` in the
  httpd log: no `cmd=fetch` without a click; MQTT `update_install` does not download anything.
  (7b) [leftovers] While a manual upload or a download holds the package lock, a second upload/fetch is answered "A firmware upload, download or discard is under way." (before: "A download of the firmware ..." even for an upload).
- **Follow-up (`[followups-3.5]`):** (8) the package lock `/tmp/update66.fetching` carries a whole pid (`pid.new` + rename) and the uptime; while a download runs `cat /tmp/update66.fetching/pid` is a live pid; `kill -9` that pid (and the `tc100-fetch` child): the next *Check* / fetchstatus says "stopped before the end", the lock is gone and a new download starts. A live but hung worker is taken over after 30 min (`UPDATE66_FLOCK_MAX_S`).
- **Pass:** (0)-(7) as described; no flash write before *Install & reboot*; RAM peak without a card no worse than a manual
  upload (`free` during the download); then the entry can be closed (the button stays as it is: opt-in per click).
- **Result 2026-12-27, IPCAM2 (`3.6.0-rc1` F6 → signed `v3.6.0`, no SD, `UPDATE_REQUIRE_SIG=1`):** downloaded from GitHub Releases over HTTPS, signature verified (`signed b0b2065e`), `update66.sh check` passed, applied cleanly with `UPDATE66_NOBACKUP=1` (`MemAvailable 14 236 kB` after boot). Follow-up: `update-check.sh` and `update.cgi` still hardcode the F6 asset name; F7 A/B auto-selection is tracked in [plan-3.6.3.md](plan-3.6.3.md) Lot 1.

### UPDATE-INSTALLCARD Web update with the install card in place: the backups of the flash go to that card (`[update-installcard]`, branch `main`) — `to test` (one flash camera, web update; writes the flash: owner's agreement)

- **Fix:** in flash mode a card with `wifitest/` (or the vendor boot files) at its root is not mounted for recordings,
  so `update66.sh apply` found no card and asked for an install **without** a backup (FLASH-RC2, 2026-12-08: the
  backups were made by a hand mount). Now, when no card is mounted at `/mnt/sd`, `update66.sh` mounts such a card on
  `/tmp/update66.card` (never `/mnt/sd`): read-only, boot file checked, then read-write, `tc100-3/backup` created; the
  backups (`flashw -B`, read back) and the log of the run (`tc100-3/backup/update66.log`) go there, then the card is
  unmounted on every exit (failure before or after the writes, and before the final restart). Nothing else on the card
  is written. Any failure (no card, mount or read-write refused, card mounted elsewhere) = the existing "install
  without a backup?" question; `apply-ram` refuses too when the card is gone before anything is stopped. `update.cgi`
  probes the card (`update66.sh cardprobe`: read-only at upload, read-write at install, unmounted again) and the
  *Update* page says "Before writing, the firmware now in the flash is saved to the install card (tc100-3/backup), then
  the card is unmounted." No switch (removing the card gives the old behaviour); host tests
  `tests/test_update_installcard.py`. Review fixes: nothing on the install card is ever pruned (its `tc100-3/backup`
  may hold the SD install's per-partition backups, the stock firmware when there is no verified `flash-stock.bin`);
  without room for the backups the card counts as absent (the no-backup question); probes and mounts are serialized by
  a lock (`/tmp/update66.card.lock`, holder pid, a dead holder's lock taken over); a pre-existing `/tmp/update66.card`
  that is a link, not a directory, not empty or not root's is refused (made with mode 700); after the three backups
  are verified the card is synced and remounted read-only before the first erase, so the log on the card stops there
  (the status line and `/tmp/upd66/flashw.log` go on). **Residual risk:** a power cut or a kill between the read-write
  remount and the end of the backups (about a minute) can leave the card's FAT dirty (the vendor U-Boot still reads
  it; a computer offers to repair it); the EXIT trap does not run on SIGKILL, so a killed run leaves the card mounted
  read-only on `/tmp/update66.card` until the restart (later probes then answer "no card").
- **Test (flash camera, owner's agreement for the partition writes; take the package of the next release or a signed
  test package):** put the 3.x install card (with `wifitest/`) in the camera, start from the flash, check
  `grep mmcblk /proc/mounts` shows nothing. *Settings -> Update & backup*: upload the package: the page shows the
  install-card line and does **not** ask "Install without a backup?" at install. During the run `cat
  /tmp/update66.status` says "saved to the install card", `grep update66.card /proc/mounts` shows it `vfat rw`. After
  the restart: `grep mmcblk /proc/mounts` empty again (card not mounted, not used for recordings), the Recording page
  unchanged. Take the card to a computer: `tc100-3/backup/` holds `stack-*.bin`, `kernel-*.bin`, `initrd-*.bin` of the
  previous firmware and `update66.log`; `wifitest/` and the other files untouched; the card still boots the camera.
  Then once with the card's lock switch on (write-protected, if the slot honours it): the page asks "Install without a
  backup?" (cancel), and the card is not left mounted.
- **Pass:** backups on the install card, card unmounted after the update (and after a refused one), flash written and
  the new version running; no "without a backup" question with the card in place; a card without `wifitest/` and a
  recording card behave as before.

### QR-01 Wi-Fi by QR code (`[qrwifi-3.5]`, roadmap 3.5.0 R3, branch `DEV`) — `to test` (one camera, SD card first; owner near the camera with a phone; no flash write by the change itself)

- **What:** `scripts/qr-wifi.sh` + `tc100-qrscan` (quirc, `src/qrscan`) + a flag-gated luma dump in `tc100_rtsp`
  (design: [upgrade-3.5/qr-wifi.md](upgrade-3.5/qr-wifi.md)). A 60 s window opens (a) with the reset button held 3-7 s,
  together with the rescue access point (`wifi-rescue.sh start-ap`), and (b) at boot when no `ssid=` is configured
  (`config/wpa_supplicant.conf` and `/etc/wpa_supplicant.conf`), then after ~5 and ~30 min (3 windows at most), never in
  safe mode or during an update. While it is open `/tmp/qr_scan` exists, `tc100_rtsp` writes `/tmp/qr-luma.y` (0600) once
  a second, `tc100-qrscan` decodes it as `tc100net` (PRIVDROP) at nice 19. A `WIFI:` code with `T:WPA`/`WPA2` is applied
  as the web page does (`wifi-txt.sh apply` + `wifi-apply`), then kept if a link with an address comes within 60 s, else
  the previous `wpa_supplicant.conf` is put back byte for byte (or removed again). Refused: open (`nopass`), WPA3-only
  (`SAE`), WEP, EAP, a `"` or `\`, sizes. When the code replaced a network that worked: MQTT event `wifi_qr` and a
  notification (`notify.sh` event `wifi_qr`, ntfy / Telegram / webhook when on, never with a picture).
  Feedback: one beep = listening, two = code read / joined, a low beep = refused / failed; the blue LED blinks fast while
  listening, 3 s steady on success, 3 blinks on failure.
- **Switch to turn it off:** `QR_WIFI=0` in `/mnt/config/boot.conf` (no window at all; the button still opens the rescue
  access point). The button route also needs `WIFI_RESCUE=1`. Way back from the code: the previous stack.
- **Test** (a **test** network or the owner's guest network; the password is typed by the owner on the phone, never put in
  chat or in a log):
  1. Unconfigured boot (move `config/wpa_supplicant.conf` aside, reboot from the SD): one beep and a fast blink; show an
     iPhone *Share Wi-Fi* QR and an Android one: two beeps, `ip addr show wlan0` has an address, `logread | grep qr-wifi`
     shows `QR Wi-Fi applied: network "<ssid>"`; `grep -r '<the password>' /tmp /var/log` finds it only in
     `/mnt/config/wpa_supplicant.conf` and `/etc/wpa_supplicant.conf`; `ls /tmp/qr-scan /tmp/qr_scan /tmp/qr-luma.y`: absent.
  2. Same with a wrong password (a QR made with the wrong one): low beep after ~70 s, `logread` says `previous settings
     restored`; with a previous file, `md5sum` of `config/wpa_supplicant.conf` equal to before; without one, the file is
     absent again and the next boot listens again; rescue access point and web wizard still reachable.
  3. Press 3-7 s with a working Wi-Fi: one beep, access point up **and** window up (`sh /mnt/scripts/qr-wifi.sh status`:
     `window=1`); show a QR of another (test) network: the access point ends, the camera joins it, a notification "Wi-Fi
     changed by QR code" arrives (ntfy / Telegram if configured) and an MQTT `event` with `"type":"wifi_qr"`; then show the
     QR of the usual network the same way to come back. A window that ends without a code changes nothing.
  4. Normal boot with Wi-Fi configured: no beep, `pidof tc100-qrscan` empty, `/tmp/qr_scan` absent, no `qr-wifi.sh`
     process after the boot (`ps | grep qr-wifi`), `tc100_rtsp` CPU and `MemAvailable` as before.
  5. During a window with an RTSP client on 1080p H.265 (VLC *Tools -> Codec information* or `ffmpeg -i rtsp://...
     -f null -` over 60 s): frames per second and `top -b -n 1 | grep -E 'tc100_rtsp|tc100-qrscan'` sampled every 5 s,
     60 s without a window then 60 s with one (`sh /mnt/scripts/qr-wifi.sh open 60 manual 0`); `MemAvailable` during the
     window (`tc100-qrscan` peaks at about 2.2 MB);
     per-frame decode time without the script: `touch /tmp/qr_scan; sleep 2; cp /tmp/qr-luma.y /tmp/f.y; rm /tmp/qr_scan;
     time /mnt/bin/tc100-qrscan < /tmp/f.y; rm -f /tmp/f.y` (with and without a QR in view; the estimate is 0.5-1 s);
     at which distance / module size the phones stop being read.
  6. Refusals: an open network, a WPA3-only network, a WEP QR (QR generator site / app with a made-up network): low beep
     and `QR code refused: <reason>` in `logread`, nothing changed. A hidden SSID, an SSID with `;`, a 63-character
     password: accepted.
  7. The button's 8 s reboot and 20 s restore still work (no regression of `button-watch`).
- **Follow-up (`[followups-3.5]`):** (8) while a QR window is open, save a Wi-Fi network from Settings -> Network at the same moment: one of the two waits for the other's lock (never interleaved); if the page's save is refused it says "The Wi-Fi settings are being changed by another action" and nothing is written; try again after the window. (9) Settings -> Sounds: `qr-listen`, `qr-ok`, `qr-fail` are not in the list (the three beeps of step 1 still play).
- **Pass:** the QR network joined within 60 s in at least 9 of 10 tries with phones in a lit room at 20-40 cm; rollback
  restores the previous settings in every failure; the password in no log, no notification, no `ps` line and no file
  under `/tmp` after the window; streaming loses no more than 1 frame in 100 during a window; nothing running and no
  file when idle; then the entry can be closed (`QR_WIFI=1` is already the default).

### CLIP-01 Short video clips in the motion alerts (`[clips-3.5]`, roadmap 3.5.0 R3, branch `DEV`) — `to test` (SD card first; nothing touches the flash)

- **What:** `notify.conf` `NOTIFY_CLIP=1` (Settings -> Alerts, *Send a short video after a motion alert*; default 0) makes
  `scripts/notify.sh` ask `tc100_rtsp` for a clip after a motion alert (`/tmp/clip_request`). `src/tc100rtsp/clip.c` cuts
  4 s of the **H.264 sub stream** (640x360) without re-encoding: from the last IDR of the GOP cache when it is less than 3 s
  old (pre-roll), else from the next IDR (asked from the encoder; the sub encoder is started for the clip when nobody
  watches it), then live frames, into `/tmp/clips/last.mp4` (fragmented MP4 of `mp4box.c`, the live view's muxer; written
  frame by frame, no heap copy). Hard cap 2 MB (the clip ends there), refused when `MemAvailable` < 8 MB, one clip at a
  time; `notify.sh` claims it (`/tmp/clips/send-<pid>.mp4`) and removes it after the send (an unclaimed clip goes after
  120 s, a claimed one left by a killed sender after 10 min); each request body is built only while 8 MB + the clip stay
  free, the Telegram video send is bounded to 120 s (photos 60 s, messages 30 s); `/tmp/clips` must be a private
  directory of root (not a symlink). The picture alert goes first as before; the clip
  follows as a second message about 5 s later to **Telegram** (`bin/telegram v` = `sendVideo`, shell-built multipart,
  `supports_streaming`, duration / width / height) and to the **webhook** when `WEBHOOK_ATTACH_IMAGE=1` (Home Assistant,
  Node-RED: a second `multipart/form-data` POST with the part `clip`, `video/mp4`). **Not to Ntfy** (owner, 2026-12-07). At
  most one clip every `NOTIFY_CLIP_MIN_S` seconds (60-3600, default 60; the page field). A refused clip leaves the log line
  `notify: clip not sent: fail <reason>` (`no-h264-sub`, `low-memory`, `no-keyframe`, `no-frames`, `write`).
- **Switch to turn it off:** `NOTIFY_CLIP=0` (default) in `notify.conf` or the page switch; nothing else changes: with it off
  `tc100_rtsp` only checks for the request file twice a second (no memory, no encoder time).
- **Test:** (1) Telegram alerts on, `NOTIFY_CLIP=1`: walk in front of the camera; the picture arrives, then the clip about
  5 s later; it plays inline on Android and iOS and shows the motion (starts at most 3 s before the alert). (2) Home
  Assistant webhook with `WEBHOOK_ATTACH_IMAGE=1`: the second POST carries `clip` (save it with a Node-RED/HA automation and
  play it). (3) Ntfy on at the same time: only the picture arrives there. (4) Walk again within 60 s: no second clip; after
  60 s: a clip. (5) RAM/CPU: `while :; do grep MemAvailable /proc/meminfo; sleep 1; done` and `top -b -n 1 | grep tc100_rtsp`
  during 20 clips (lower `NOTIFY_CLIP_MIN_S` cannot go below 60: trigger them over 20 min, or with one RTSP client on the
  sub stream and one without). (6) With Frigate on the sub stream (pre-roll present) and without any client (the sub
  encoder starts for the clip). (7) Wi-Fi cut during a send: the picture and the next alert still work, `/tmp/clips` is
  empty 2 min later.
- **Pass criteria:** the clip arrives on Telegram and through the webhook for every motion alert outside the 60 s window,
  plays on a phone, 3-5 s long, under 2 MB (expected about 0.2 MB at the default 400 kbit/s); never on Ntfy;
  `MemAvailable` back to its start value after each clip (no growth over 20 clips) and never below 8 MB because of a clip;
  no RTSP client drop, no `tc100_rtsp` restart, `tc100_rtsp` CPU during a clip not above its usual level by more than a few
  percent; `/tmp/clips` empty after each send.

### APITOKEN-01 Read-only API token (`[apitoken-3.5]`, roadmap 3.5.0 R3, branch `DEV`) — `to test` (one camera, SD card first; no flash write)

- **What:** Settings -> Update & backup -> Security & update policy -> *Read-only API token*: Create / Regenerate /
  Revoke (`action.cgi set_api_token`, POST + CSRF; `scripts/api-token.sh`). The token (64 hex digits from
  `/dev/urandom`) is shown once; the camera keeps only its SHA-256 in `/mnt/config/api-token.hash` (600).
  `httpfront` (`src/httpfront/bearer.h`) accepts `Authorization: Bearer <token>` for GET of `/cgi-bin/metrics.cgi`,
  `/cgi-bin/currentpic.cgi` and `/cgi-bin/state.cgi?cmd=` hostname, daynight, lumawb, sysusage, isp_tune, dashinfo,
  perfprofile, get_events, list_presets, and runs busybox httpd with `-c /dev/null` (no login line) for those only;
  right token elsewhere = 403, wrong / revoked token = 401 counted by `WEB_LOCKOUT`. Basic logins are unchanged.
- **Switch to turn it off:** it is off until a token is created; *Revoke* (or `rm /mnt/config/api-token.hash`) turns
  it off again at once. The way back from the code itself is the previous `httpfront` / stack.
- **Test:** (1) Settings: the card says "API token: Off"; *Create token* shows a 64-digit token once (reload: it is
  gone, the card says On); `ls -l /mnt/config/api-token.hash` is `-rw-------`, holds 64 hex digits that are not the
  token; `grep -r <token> /tmp/log /var/log` finds nothing; the support bundle and the settings export (with secrets)
  do not contain the file. (2) With `T=<token>` from a PC, over HTTP and HTTPS (`curl -k`):
  `curl -H "Authorization: Bearer $T" http://<cam>/cgi-bin/metrics.cgi` (Prometheus text),
  `.../cgi-bin/currentpic.cgi -o s.jpg` (a JPEG), `".../cgi-bin/state.cgi?cmd=daynight&format=json"` (JSON);
  Prometheus scraping with `authorization: {type: Bearer, credentials_file: ...}` and a Home Assistant `rest` sensor
  with the header. (3) Refused with the right token: `state.cgi?cmd=fullconfig`, `?cmd=statusline`,
  `action.cgi?cmd=hw_state`, `/index.html`, `curl -X POST .../state.cgi?cmd=hostname`, `curl -I .../metrics.cgi`:
  each `403`; `?access_token=$T` without the header: `401` from httpd (no Basic login). (4) *Regenerate*: the old token
  gets `401`, the new one works; *Revoke*: `401`, the card says Off. (5) Lockout (`WEB_LOCKOUT=1`): 10 requests with a
  wrong token from one PC within 5 min, then that PC cannot connect for 5 min (HTTP and HTTPS), another PC still can.
  (6) The web UI with the admin login still works everywhere (Live, Settings saves). (7) Flash mode (no SD card):
  create a token, check it works, *Revoke*, cut the power within 10 s; after the boot the old token still gets `401`
  and the card says Off (create and revoke run `cfg-persist flush` at once; the seq of
  `sh /mnt/v3/linux66-sd/cfg-persist saved` goes up within a few seconds of the click).
- **Pass:** (1)-(7) as described; no token in any log, file or export; `httpfront` RSS unchanged (~ the same few KB);
  then the entry can be closed (the token stays opt-in, nothing to make default).

### TIMELAPSE-01 Timelapse to the SD card with an in-browser accelerated player (`[timelapse-3.5]`, roadmap 3.5.0 R3, branch `DEV`) — `to test` (one camera with an SD card; no flash write)
- What: service `timelapse` (Services page, "Other", off by default; one housekeeper job, or a small loop with `HOUSEKEEPER=0`) copies `/tmp/stream.jpg` (the 640x360 picture the video server already makes, at least every 2 s) to `/mnt/sd/timelapse/YYYY-MM-DD/HHMMSS.jpg` every `TIMELAPSE_INTERVAL` s inside the window `TIMELAPSE_START_HOUR`..`END_HOUR` on `TIMELAPSE_DAYS` (`config/timelapse.conf`, the one place; Settings -> Detection -> Timelapse). Old day folders go when above `TIMELAPSE_KEEP_DAYS` / `TIMELAPSE_MAX_MB` only (never the day in progress, never a folder dated in the future); with less than 64 MB free (other data) it stops with `disk_full` and deletes nothing more; clock before 2025 (no NTP yet): `no_time`, nothing written. No card mounted read-write: nothing is written anywhere, the state is `no_card`. Player: Recordings page -> Timelapse (5/10/25 fps, slider, delete day; `cgi-bin/timelapse.cgi`, pictures read through `/timelapse/`). Off switch: the Services toggle (`controlscripts/timelapse stop`). Optional daily export (`[timelapse-3.5]`, off while `TIMELAPSE_EXPORT_URL` is empty; `TIMELAPSE_EXPORT_AUTH` = user:password, 250 bytes at most, write-only in Settings, `timelapse.conf` is now a secret file, mode 600): the first picture of a new day (and every 100 pictures, which resumes a stopped one) starts `timelapse.sh export` in the background under `nice`; each finished day goes oldest first to `<URL>/<camera>/<YYYY-MM-DD>/<HHMMSS>.jpg` (MKCOL of the two folders, then one PUT per picture, about 1 per second, stop at the first failure, resume after the last sent picture), `.exported` in the day folder when done; nothing is deleted by the export. Off switch: empty the address.
- Test: (1) No card (or `mount -o remount,ro /mnt/sd`): switch the service on: `sh /mnt/scripts/timelapse.sh status` says `no_card`, nothing under `/tmp` grows (`df /tmp`), the Services health says warn. (2) With a card: Settings -> Detection -> Timelapse: interval 10, a window of 10 minutes around now (hours), all days, Save; switch the service on. After 10 min: `ls /mnt/sd/timelapse/$(date +%F) | wc -l` is about 60, the settings line shows the count. A time outside the window (change the hours) gives `idle` and no new files. (3) Recordings -> Timelapse: the day is listed with its count, play at 10 fps: smooth, no stall (the picture changes every 100 ms), the slider seeks, 25 fps plays faster, Delete day empties it. (4) CPU: `top -b -n 1` during a run and `top -b -d 10 -n 3` for the service: no resident `sh timelapse.sh` between pictures with the housekeeper (job `bg`), a tick is a few ms; RTSP frame rate unchanged (`RTSP_FPS`). Memory: `MemAvailable` unchanged within 200 KB. (5) Cleanup: `TIMELAPSE_KEEP_DAYS=1` and two fake day folders (`mkdir /mnt/sd/timelapse/2026-01-01`) -> the old one is deleted at the next new-day picture or `timelapse.sh prune`; `TIMELAPSE_MAX_MB=16` with big files keeps the newest day. (6) Reboot with the service on (Boot toggle): capture resumes, `/tmp/www/timelapse` exists. (7) Export to a Nextcloud (or any WebDAV) with an app password: Settings -> Detection -> Timelapse, address `https://HOST/remote.php/dav/files/USER/timelapse` (the folder must exist), login `user:app-password`, Save. With a past day on the card (`mkdir`/copy a few JPEGs into `/mnt/sd/timelapse/<yesterday>`) and the service on, at the first picture of the next day (or `nice sh /mnt/scripts/timelapse.sh export` by hand): `<camera>/<day>/` appears in Nextcloud with every picture, `.exported` in the day folder, `/tmp/timelapse.export.lock` gone, `logger`: "export: <day> done" with no password; during the upload `top` shows the job at low priority and the stream unchanged. Pull the network cable halfway: it stops ("stopped at ... will resume" in the log), plug it back and wait (or run it by hand): only the missing pictures go, no duplicate. A wrong password: HTTP 401 in the log, nothing marked, pictures untouched. A server that makes folders itself or returns 405 for an existing one also works. Login longer than 250 bytes (edit the file): refused once in the log. The Settings login field stays empty after a save and the saved login is kept; `-` removes it.
- Pass: no write to the flash or RAM beyond the 40-byte `/tmp/timelapse.status`; pictures on the card as above; `no_card` refused cleanly; playback smooth at 10 fps in a desktop and a phone browser; cleanup respects the caps; extra CPU below 1% average at a 10 s interval; no change of the stream. Export: (7) as described, all pictures on the server once, resume without duplicates, no credential in any log or page, pictures never deleted by the export.

### SCRYPTED-01 Scrypted / HomeKit and standalone go2rtc snippets in Diagnostics (`[scrypted-3.5]`, roadmap 3.5.0 R3, branch `DEV`) — `to test` (a browser; a Scrypted instance if the owner has one; no flash write)
- What: Live view -> More tools -> Diagnostics -> "Stability & Frigate" now also shows "go2rtc (standalone)" and "Scrypted / HomeKit" next to the Frigate YAML, each with a copy button (`state.cgi?cmd=go2rtcyaml` / `cmd=scryptedcfg`, `&redact=1` blanks the user name). The go2rtc YAML keeps the password in `${CAMERA_RTSP_PASSWORD}`; the Scrypted sheet says `PASSWORD` (never the real one). Off switch: none (read-only text).
- Test: (1) open the tab: main/sub RTSP addresses, codecs and sizes match Settings -> Streams; with `RTSP_SUBSTREAM=0` no sub line; ONVIF address shown as active only when ONVIF is on (Services). (2) Default codecs (H.265 main, H.264 sub): the sheet says to use the sub stream for HomeKit. (3) Paste the go2rtc YAML into go2rtc with the variable set: both streams play; with `RTSP_LITE_TALK=1` the main stream has no `#backchannel=0`. (4) Scrypted: add an "RTSP Camera" with the sheet values, enable Rebroadcast + HomeKit, add to the Home app, live view and a Secure Video clip.
- Pass: values correct and no password anywhere in the page or the copied text; go2rtc streams play; Scrypted live view works in the Home app (HKSV recording only if the owner has iCloud+).

### AIVISION-01 Local AI vision: best shot to HA, multipart webhook, blueprint (`[aivision-3.5]`, roadmap 3.5.0 R3, branch `DEV`) — `to test` (Home Assistant; LLM Vision + Ollama if the owner has them; no flash write)
- What: with `motion_best_shot=1` the picture published by `MQTT_SNAPSHOT_ON_EVENT=1` is now the best shot (a fresh one if none). `notify.conf` `WEBHOOK_ATTACH_IMAGE=1` (default 0 = off, JSON as before) sends the webhook as multipart (hostname, event, message, timestamp, part `image`, built by hand and sent with `--data-binary @file`). Blueprint `docs/ha/tc100-ai-vision.yaml`, guide `docs/ha/README.md`. Off switches: `WEBHOOK_ATTACH_IMAGE=0`, `motion_best_shot=0`, disable the automation.
- Test: (1) best shot on + `MQTT_SNAPSHOT_ON_EVENT=1`: walk in front of the camera; the HA camera entity shows the same picture as the Telegram/ntfy alert. (2) Webhook: `WEBHOOK_URL` to a receiver (`nc -l`, Node-RED http-in): multipart body with the 4 fields and a JPEG;  the body is built by the script (no `-F`, works with tc100-fetch alone; no `.notify-webhook-*` file left in /tmp). `WEBHOOK_ATTACH_IMAGE=0`: JSON again. (3) Import the blueprint, create the automation (Ollama `llava`): a description with the picture arrives on the phone a few seconds after motion; the cooldown holds.
- Pass: (1)-(3) as described, nothing sent outside the network with Ollama; the blueprint imports without a schema error.

### PWA-01 Installable web app (`[pwa-3.5]`, roadmap 3.5.0 R3, branch `DEV`) — `to test` (browsers; no flash write)
- What: `manifest.webmanifest` + `icons/icon-192.png`/`icon-512.png`, linked from `index.html`; `web-auth` adds the `.webmanifest` media type. No service worker. Off switch: none (inert unless the browser installs it).
- Test: (1) Chrome/Edge desktop on the HTTPS front with a trusted certificate: address-bar Install, the app opens standalone on the dashboard. (2) Android Chrome: menu "Install app". (3) Safari iOS over HTTP: Share, Add to Home Screen, icon shown, opens full screen. (4) `curl -sI http://CAM/manifest.webmanifest` gives `application/manifest+json`, icons `image/png`.
- Pass: installs and starts on (1)-(3) with the camera icon and name "TC100"; with the self-signed certificate Chrome may refuse (documented limit, not a failure); login still asked when a password is set.
- **Found 2026-12-08 (IPCAM1, 3.5.0-rc2, before any browser test): the install will fail when a password is set.**
  The files are there (`manifest.webmanifest` 461 B, name `TC100`, standalone, `icons/icon-192.png` and
  `icon-512.png`, media type in `/etc/httpd.conf`), but the whole site is behind the HTTP login of busybox httpd
  (`/:root:<hash>`): without credentials `/manifest.webmanifest` and the icons answer 401. Browsers fetch the manifest
  **without credentials** unless the link says `crossorigin="use-credentials"` (MDN, Web app manifest; Chromium
  discussion "manifest.json can't be retrieved ... from behind http auth"); `www/index.html` line 9 has a plain
  `<link rel="manifest" href="manifest.webmanifest">`. Fix: implementer item `PWA-AUTH` in `a-faire-implementeur.md`.
- **Fix `[pwa-auth]` (branch `pwa-auth`, to test): re-test with a password set, Chrome and Safari.** The link is now
  `<link rel="manifest" href="manifest.webmanifest" crossorigin="use-credentials">` (the browser sends the login it
  already has), and `httpfront` answers exactly `/manifest.webmanifest`, `/icons/icon-192.png`, `/icons/icon-512.png`
  (GET/HEAD, no query string) without the login, through httpd with `/etc/httpd-open.conf` (written by `web-auth`);
  nothing else is open. There is no service worker (by design), so nothing else to register. Test with a password set:
  (a) `curl -sI http://CAM/manifest.webmanifest` and both icons: 200, `application/manifest+json` / `image/png`, no login;
  (b) `curl -sI http://CAM/index.html`, `/icons/`, `/manifest.webmanifest?x=1`, `/cgi-bin/state.cgi`: still 401;
  (c) Chrome desktop and Android (HTTPS front, trusted certificate): log in, the Install entry appears and the app opens
  standalone; (d) Safari iOS: Add to Home Screen shows the TC100 icon. Pass: (a)-(d); a wrong `Authorization` on the
  open paths is not counted by the lockout (nothing to guess there). Host tests: `tests.test_httpfront_open`, `test_pwa`.

### I18N-6 Web UI in six languages (`[i18n-3.5]`, roadmap 3.5.0 R3, branch `DEV`) — `to test` (browsers, a phone; no flash write)

- **What:** English, French, Spanish, German, Brazilian Portuguese and Simplified Chinese. `<select id="lang_select">` in the index navbar and in the setup wizard; first visit picks the first of `navigator.languages` that is supported (else English); the choice is kept in `localStorage` `tc100_lang`; only `www/i18n/<code>.js` is loaded. The es/de/pt/zh dictionaries are machine-made translations (glossary per language: camera, stream, recording, motion, night mode, settings, update, password): native speakers may review the wording later.
- **Switch to turn it off:** pick English in the selector (no dictionary is loaded, no code runs after the selector is drawn); or `localStorage.removeItem('tc100_lang')` to follow the browser again.
- **Test:** (1) in a browser set to each of the six languages (clear `tc100_lang` first) open the UI: it comes up in that language without a flash of English; a browser in another language (Italian) gives English. (2) Pick each language in the selector on the index page and in the wizard (`/cgi-bin/wizard.cgi`); the page reloads, the choice survives a reload, a new tab and a camera reboot. (3) Visit Live, Settings (every tab), Services, Logs, Diagnostics, Recordings, Multi-View, Update & backup: no English left except the technical names; a regex message, for example "Running for 3 h" on Services or "Connected to <ssid>", is translated with its value in place; the Settings save confirmation and a `confirm()` message are translated. (4) Layout: German (long words) and Chinese on a phone and on a desktop width: no overlapping, clipped buttons or horizontal scroll in the navbar, Settings tabs, tables and the wizard. (5) `<html lang>` is `es`, `de`, `pt-BR`, `zh-CN`, `fr`, `en`.
- **Pass:** each language complete and readable, selector and auto-detection as above, persistence across reloads, no layout break in German and Chinese, no console error, page load time not visibly slower than English.

### FAILOVER-01 "Recording failover" entity: the card records because the recorder is away (`[failover-3.5]`, roadmap 3.5.0 R3 remainder (b1), branch `DEV`) — `to test` (one camera with an SD card, Frigate or any RTSP recorder, Home Assistant; no flash write)
- What: `REC_WHEN=offline` already records to the card when `REC_CLIENT` (else the Frigate host) stops receiving the stream. New: the recorder status file `/var/run/tc100rec` gains `failover=0|1`, `failover_since=<epoch>`, `failover_count=`; on each change tc100_rtsp runs `scripts/rec-failover-event.sh on|off`, which publishes retained `<root>/rec_failover/state` (ON/OFF) and `<root>/rec_failover/last` (UTC time). HA discovery: binary_sensor "Recording Failover" (device class `problem`: ON = the recorder is away, something is wrong elsewhere; the camera itself is fine) and sensor "Recording Failover Last Change" (timestamp), both diagnostic. The Recordings page shows a warning banner while it is on. Off switch: `REC_WHEN` other than `offline`, or MQTT off (the entities then do not exist; the banner still works).
- Test: (1) with Frigate watching, the entity is Off and the banner is the usual green one. (2) Stop Frigate (or block its access to port 554): within about 10 s (3 s of stalled queue + `REC_OFFLINE_SEC` 5) the entity turns On, "Last Change" shows the time, `/var/run/tc100rec` says `failover=1`, `.mp4` files grow on the card and the banner turns orange. (3) Start Frigate again: the entity stays On until `REC_POSTROLL_SEC` (30 s) after it is back, then turns Off; `failover_count` is 1. (4) Restart MQTT or HA: the state is retained and correct. (5) No stream hiccup on the other clients while it switches.
- Pass: On within about 10 s, Off after the post-roll, files on the SD, retained topics survive an HA restart, no extra CPU or stream loss. Host tests: `tests.test_failover_event`, `test_tc100rtsp` (`test_failover_status_and_hook`), `test_mqttd`.

### MBEDTLS4-HTTPS / -WHEP / -FETCH / -RAM The image on Mbed TLS 4.1 LTS, curl removed (`[mbedtls4]`, roadmap 3.5.0 R2 phases B-C, branch `DEV`) — `to test` (SD card first, one camera; no flash write)

What: the base image builds Mbed TLS 4.1.2 with TF-PSA-Crypto from our package `v3/buildroot/package/mbedtls4`
(slim configuration, DTLS-SRTP, shared `libmbedtls.so.23`, `libmbedx509.so.9`, `libtfpsacrypto.so.2`); Buildroot's
Mbed TLS 3.6 package, curl, libcurl and `FETCH_CURL` are gone (`/mnt/bin/curl` = `tc100-fetch` only; what it does not
implement fails with exit 2, logged once in `/tmp/logs/tc100-fetch.log`). docs/linux-port/upgrade-3.5/mbedtls4.md
section 9. Way back: the previous `DEV` SD package (3.4.x line, Mbed TLS 3.6.7); no switch inside this build.
Run the SD card package of the CI build of `[mbedtls4] Step 6` on one camera first; `MBEDTLS4-A` (key generation, PRF)
is covered by the same trial.
- **MBEDTLS4-HTTPS:** `https://<ip>/` in Chrome, Firefox and Safari (live view, settings save, 10 min);
  `openssl s_client -connect <ip>:443 -tls1_2` from a PC negotiates `ECDHE-ECDSA-CHACHA20-POLY1305` with X25519, a second
  connection with `-sess_in` resumes (`Reused`); `curl -k https://<ip>/` from a PC; Home Assistant over HTTPS if used;
  the existing `https-cert.pem` is kept (same fingerprint) and, renamed away, a new one is made once and accepted.
  Pass: all of it, `tc100-httpsd` running as `tc100net`, nothing new in its log but the start lines.
- **MBEDTLS4-WHEP:** live view WebRTC in Chrome, Firefox and Safari: video and audio within 3 s, 10 min each; stop and
  start a viewer (`whep.cgi` through `tc100-fetch`). Pass: no `no SRTP profile`, `keys not exported`, `DTLS` error in
  the log.
- **MBEDTLS4-FETCH:** with `CURL_CA_BUNDLE` as set by autorun: update check (`UPDATE_CHECK=1 sh /mnt/scripts/update-check.sh`),
  ntfy with a picture, a webhook, Telegram `/shot`, the clock fallback (`sh /mnt/scripts/time-fallback.sh once`),
  the configuration copy to the other camera, one wrong-certificate host (exit 60). Pass: same results as in FETCH-01,
  `tc100-fetch.log` empty, `ls /mnt/ext/bin/curl` absent, `/mnt/bin/curl --version` refused with exit 2.
- **MBEDTLS4-RAM:** PSS (KB, `/proc/<pid>/smaps_rollup`) of `tc100-httpsd` and `tc100-whep` idle, then with 4 HTTPS
  connections and 2 WebRTC viewers, and the time of one full HTTPS handshake (`time openssl s_client ... </dev/null`),
  against the same figures on the 3.4.0-dev1 package. Pass: within 10 % (PSA keeps the private key in its key store and
  runs the TLS 1.2 handshake: a small change is expected) and `MemAvailable` not lower by more than 300 KB.
- **Result 2026-12-08, IPCAM1, 3.5.0-rc2 from the flash (not the SD trial planned: the owner chose the flash):**
  - **HTTPS: PASS (from a computer; browsers not tried).** `openssl s_client -tls1_2`: `ECDHE-ECDSA-CHACHA20-POLY1305`,
    `Server Temp Key: X25519`, ECDSA; `-sess_in` gives `Reused`; full handshake 0.34 s; TLS 1.3 refused (alert 40: TLS
    1.2 only, as configured); `curl -k https://<cam>/` 302 in 0.29 s; certificate kept across the update (same SHA-256
    fingerprint as with 3.4.0, `CA:FALSE`, EKU serverAuth); `tc100-httpsd` runs as `tc100net` (uid 1002), its log has
    the start line only. Browsers, settings save and Home Assistant over HTTPS: to do by the owner.
  - **FETCH: PASS (part).** `CURL_CA_BUNDLE=/mnt/ext/etc/ssl/certs/ca-certificates.crt` in the daemons' environment;
    `update-check.sh --force` reached the GitHub API in 10 s and wrote `update_available 0, latest v3.4.0, current
    3.5.0-rc2` (the -rc compare is right); `self-signed.badssl.com` and `expired.badssl.com` refused with exit 60;
    `api.github.com/zen` 200; `/mnt/ext/bin/curl` absent, `/mnt/bin/curl --version` exit 2 and logged once in
    `tc100-fetch.log` (the only line). Not done: ntfy, webhook, Telegram `/shot` (they would send notifications),
    the clock fallback, the configuration copy.
  - **RAM: part.** `tc100-httpsd` PSS 910 KB idle; `MemAvailable` about 16.8 MB. No 3.4.0 figure taken on this camera
    to compare, no load measure (4 HTTPS + 2 WebRTC).
  - **WHEP: not done** (needs a browser viewer).
- **Overnight soak (after the four pass):** `nq` or by hand, 8 h with RTSP H.265, one WebRTC viewer reconnecting every
  15 min (script), HTTPS polling of `statusline.cgi` every 10 s and `update-check.sh` every hour: no daemon restart in
  `tc100-supervisord` logs, PSS of httpsd/whep flat (less than 5 % growth), no kernel error. Then the flash write of the
  `stack` partition, with the owner's agreement, as for any release.

### RECETTE-BENCH Acceptance bench: the scriptable checks of the readiness, one command per camera (`[recette]`) — `testing` (safe runs passed on both cameras on 3.2.1, 29/11; the run with the password, MQTT and `--disruptive --wifi` on 3.2.x is left)
- **What:** `tests/camera/` is a test tool, never in a build (no squashfs, SD package, update tar or test pack takes it;
  `tests/test_recette.py` checks that). `recette.sh` runs on the camera (BusyBox ash, as root, detached, results in
  `/tmp/recette-<date>/`): one `RESULT <ID> <check> PASS|FAIL|SKIP <evidence>` line per check, for the scriptable steps
  of the entries above (KERNEL, VENCIRQ, USB, RTSP, NET, CLEANUP-1124, SMALL-B-1124, SMALL-A-1124, WIFIQ-FORKS, HARDEN,
  W1, W3, B1, B4, T1B5, W5, FAILCOUNT, MEMWATCH). `recette-host.sh` runs from the tester's machine the checks that must
  come from another address (HTTP 431, the 10-wrong-logins lockout of this machine, SETUP track2/track3 404, a client
  that stops reading, ONVIF without a token, ffprobe of both streams, mDNS TXT, the retained MQTT command, two MQTT
  events at once), then starts the camera part and fetches its results. Every step that needs the owner's eye, a
  power action, the UART, a card, a flash write or a long soak is a SKIP line with its reason (`tests/camera/README.md`).
- **How to run (one camera, `IP` = its LAN address; the password typed by the owner in the shell, never in a file):**
  ```sh
  sh tests/camera/recette-host.sh --list
  sh tests/camera/recette-host.sh --dry-run --camera IP
  RECETTE_PASS='...' sh tests/camera/recette-host.sh --camera IP                       # safe checks, host checks
  RECETTE_PASS='...' sh tests/camera/recette-host.sh --camera IP --disruptive --wifi    # kill loop, Wi-Fi loop, day/night, privacy
  ```
  Session 2 (owner at the camera): `--disruptive --wifi` on IPCAM1 first, then on IPCAM2. Shorter: `RECETTE_KILLS=10
  RECETTE_WIFI_CYCLES=3` (`RECETTE_CAMERA_ARGS`). Optional for the MQTT checks: `RECETTE_MQTT_HOST`, `RECETTE_MQTT_ROOT`
  (and `RECETTE_MQTT_USER` / `RECETTE_MQTT_PASS`) in the environment of the shell, never in the repository.
- **Switch:** none (a test tool; the camera's settings are not changed).
- **Pass:** the bench runs to the end on one camera (the summary is printed, the `done` file exists, no `RESULT ... FAIL`
  left unexplained), and the state is restored: `/tmp/tc100_privacy` absent, `irq_unlazy` at its value before the run,
  `wlan0` associated, `tc100_rtsp` running, night mode as before. Paste the summary and the `RESULT` lines under the
  entries they belong to (KERNEL, VENCIRQ, USB, RTSP, NET, CLEANUP-1124, SMALL-A/B-1124, WIFIQ-FORKS, HARDEN, B1, B4, T1B5,
  W5, FAILCOUNT, MEMWATCH); a FAIL is written as it is, with the `recette.log` lines around it.
- **Results:** (testers write here)
  - **2026-11-26, first runs on cameras (tester):** IPCAM2 safe 21 PASS / 3 FAIL, IPCAM2 `--disruptive --wifi` short
    (10 kills, 3 Wi-Fi cycles) 28 PASS / 5 FAIL, IPCAM1 safe only 21 PASS / 2 FAIL; state restored on both
    (IPCAM1 not touched, same video-server pid, `rtsp.env` and its `RTSP_NIGHT_KBPS=900` unchanged). Full lines, the six
    FAILs read against `recette.log`, and the defects of the bench: [recette-2026-11-26.md](archive/recette-2026-11-26.md).
    **Two camera findings:** `user.pwd` is mode 644 (IPCAM2) and 755 (IPCAM1), not 0600 (B1-ONVIF); stall-exit and
    pp-privacy FAIL are undetermined (camera or bench). **Main bench defect:** `kill_cycles` never ends (the wait
    helpers reuse its `_i` counter; fix `_i` to `_wi` in `recette.sh` lines 208-264); the tester stopped it after 62 clean
    kill + start cycles. The cameras have no `scp`; the copy step needs `ssh cat`. IPCAM1 `--disruptive --wifi` waits
    for tonight's night reading.
  - **Bench FAIL 1 (user.pwd 644 / 755): fix in the SECRET-MODES entry below** (`[secmode]`, `to test`).
  - **2026-11-27, pp-privacy FAIL of the IPCAM1 run (bench artefact) fixed in the bench:** its baseline started on the
    catch-up of the server restarted by the kill loop just before (cap 71 113 104, then 55 50 51 at 10 fps). `c_privacy`
    now waits until the last 3 STAT windows of `cap` are within 10% of their mean (`stat_settled`, 12 more windows at
    most, the wait logged) before it takes the baseline. Host test `test_privacy_baseline_waits_for_the_catch_up`
    with the IPCAM1 numbers. Next run: `pp-privacy` should PASS on both cameras; nothing to change on the cameras.
  - **2026-11-29 (`3.2.1` flash, safe mode without `--disruptive` / `--wifi`):**
    - `IPCAM1` (IPCAM1): **`PASS 26 / FAIL 0 / SKIP 50`** (`720 s`), `config-unchanged PASS`.
    - `IPCAM2` (IPCAM2, `RECETTE_FORK_WINDOW=60`): **`PASS 26 / FAIL 0 / SKIP 50`** (`184 s`), `config-unchanged PASS`.
  - **2026-11-30 (`3.2.1` flash, `--disruptive --wifi`, `RECETTE_KILLS=10 RECETTE_WIFI_CYCLES=3`, no password and no MQTT: those checks SKIP):** IPCAM1 `PASS 30 / FAIL 2 / SKIP 44`, IPCAM2 `PASS 31 / FAIL 1 / SKIP 44`; `config-unchanged` PASS and `/mnt/config` md5 identical before and after on both, state restored. FAILs: `W1-PRIVFILL pp-privacy` on both (privacy halves the frame rate, a camera finding) and `AUDIT-1116-KERNEL stream-cycles` 19/20 on IPCAM1 only, not reproduced (20/20 in a second run). All `RESULT` lines: [recette-2026-11-30.md](archive/recette-2026-11-30.md). Left: the run with the password and the MQTT host.

### AWB-SHORTDAY — a short day at night does not replace the morning gains (`[awb-shortday]`) — to test (IPCAM2)

- **What:** `src/tc100rtsp/tc100_rtsp.c` (`awb_night_pause`, `awb_day_resume`, `awb_resume_t`, `awb_short_day_s`).
  Seen on 2026-12-01 (AWB-NIGHT reading): a lamp switched on at 00:45 UTC gave IPCAM2 4 minutes of day; the loop
  tuned itself to the lamp (rex / bex 193 / 270 -> 208 / 263) and those gains were kept and used again at dawn. Now a
  day shorter than 15 min that follows a night keeps the day gains of before.
- **Log line:** `AWB-05: day of <s>s after a night, its gains (rex .. bex ..) are not kept`, then the usual
  `AWB-05 paused (night) ... (day gains kept: ...)` with the earlier gains.
- **Switch:** `RTSP_AWB_SHORT_DAY=<seconds>` in `/mnt/config/rtsp.env` (default 900), `0` = 3.2.2 behaviour.
- **Test:** at night, switch a room lamp on for a few minutes (the camera goes to day, then night again): the log line
  above, the morning `resumed` line with the gains of the evening before; a normal day (dawn to dusk) keeps its
  gains as before. Host test: `tests/test_tc100rtsp.py` (`SHORT`, `LONG`, `OFF`).
- **Not changed:** `awb.state` may still be saved during such a short day (2 min apart at most); a start at night
  then uses those gains in the morning, bounded by the 900 limit and replaced during the next day.

### HW-ANYKA8 SD install on the Anyka U-Boot forks with the 8-byte environment (`[hw-anyka8]`, issues #17/#18) — `to test` (an owner of such a camera)
- **What:** `v3/install/envtool.c` recognises the Anyka 8-byte header (`ff ff ff ff` + CRC-32/BZIP2 little-endian over
  bytes 8..end) besides the mainline 4-byte one, and writes back the format it found (never converts). `stock-hook.sh`
  reads the format from `envtool show` and, for `anyka8` with an `mmc` command in U-Boot, writes
  `sdload=mmc dev 0; mmc rescan; fatload mmc 0:1 ...` (`fatload mmc 0 ...` unchanged for `std4`). Details:
  `docs/hardware-variants.md` "The Anyka 8-byte U-Boot environment".
- **Switch:** none; the camera's own format decides. Both U-Boot md5s stay out of `known-stock.txt` (SD trial only).
- **Test:** on a camera of #17 or #18, card with the latest `main` SD package and `ESSAI.txt`: `tc100-3/STATUS.txt`
  says "Anyka 8-byte header", `tc100-3/env-3.0.txt` lists the new commands with `format anyka8`, the camera starts
  Linux 6.6 from the card (`tc100-3/tc100-trial-report.txt` appears), and without the card it starts its stock
  firmware as before (`bootcmd` falls through to `run boot_normal`).
- **2026-11-29, issue #17 (`alancharman`):** CRC parameters confirmed on his original stock environment (stored
  `0e ca 7b f5` = computed `0xF57BCA0E`, CRC-32/BZIP2 over bytes 8..4095). The SD trial with the 3.2.2 package is still
  to be run on his camera.
- **2026-11-30, issue #18 (`DimaOv1972`, TS100): SD trial passed for the `anyka8` part.** The 3.2.2 card boots
  Linux 6.6 on his TS100 ("the stock firmware in SPI flash remains untouched"), board `tc100-f23-rtl8188fu`, Wi-Fi
  `0bda:f179` working; with two manual steps the picture works too (`HW-TS100-SENSOR`). Not reported yet: the start
  without the card (stock firmware as before) and the `STATUS.txt` / `env-3.0.txt` lines.
- **2026-12-02:** #17 is closed on GitHub without a reported 3.2.2 SD trial. #18: a closing reply is ready
  (`docs/linux-port/archive/issue-18-reply-2026-12-02.md`, the owner posts it), asking for `STATUS.txt`, the `env` lines and
  `backup/` before any flash install; the anyka8 flash install stays untested.
- **Pass:** all of the above; `tests/test_envtool.py` green.

### HW-TS100-SENSOR — sensor reset pulse and tuning from the stock flash (3.2.3-rc2) — to test

- **What:** kernel patch `0026` pulses the video input's `reset-gpios` (GPIO 49, active low: low 10 ms, high, 20 ms)
  before the sensor probe, at every power-up; `CONFIG_BLK_DEV_LOOP=y`; `v3/install/isp-from-stock.sh` copies the
  stock `isp_f23*mipi*.conf` out of the stock `/usr` squashfs in the flash when no tuning file is found
  (`rtsp-launch.sh`, once per boot, copy kept in `config/` on the card; `install66.sh` before the `vendor` write). It
  reads `initrd` + `stack` + `vendor` since rc2 (rc1 read only the first two: truncated image, no copy).
- **Switch off:** `echo 0 > /sys/module/ak39_vi/parameters/sensor_reset` (read at each video start); the stock-flash
  copy runs only when no tuning file exists (delete `/tmp/isp-from-stock.tried` to retry by hand).
- **Test, both TC100 (IPCAM1, IPCAM2, after the update to 3.2.3-rc2):** `dmesg | grep -E "sensor reset pulsed|sensor
  id|MIPI"`: the pulse line, `sensor id 0xf23`, MIPI 2 lanes; video as before (STAT `cap` ~120 per window, no
  `pic_fail`); the bench `--only AUDIT-1116-KERNEL --disruptive` (kill loop and stream cycles: each start pulses);
  `/vendor/isp.conf` still used (no `isp-from-stock` line on the console).
- **Test, TS100 of #18 (owner of the issue, SD trial):** no manual GPIO step: `sensor id 0xf23` at the first start, the
  `ak39-vi` interrupt count growing, STAT `cap` ~120; with no `config/isp_f23_mipi_2lane.conf` on the card, the console
  shows `isp-from-stock: /local/isp_f23_mipi2lane.conf from the stock firmware in the flash (block 509)` and the file
  appears in `config/` on the card (md5 `926b0a2ab209074a9c8f1c6f44c74946`).
- **Pass:** both TC100 unchanged (bench PASS as on 30/11, same picture), and the TS100 streams from the trial without
  any manual step.
- **What is left (2026-12-07):** the TS100 sensor part passed on 2026-11-30 (no manual step; the stock-flash copy `isp-from-stock.sh` was not exercised by that run). Still to do: both TC100 on 3.2.3-rc2 (the pulse must change nothing there), the flash install of a TS100 (asked by the user, never tested on the 8-byte environment), and the 2026-12-01 SD-package check below.
- History: [test-queue-archive.md](archive/test-queue-archive.md), "HW-TS100-SENSOR — readings moved from test-queue.md (2026-12-07)".

- **2026-12-01 (`DEV`), the first-install hook (`stock-hook.sh` step 3):** an empty `config/isp_f23_mipi_2lane.conf`
  on the card no longer counts as present, empty matches are skipped, the board's known file (`ISP_MD5`) wins, the
  copy is checked, and `tc100-3/STATUS.txt` lists every candidate (`sensor tuning candidate ...: N bytes, md5 ...`).
  Test with the next SD package on a card without the tuning file: `STATUS.txt` names
  `/usr/local/isp_f23_mipi2lane.conf` (69548 bytes, md5 `926b0a2a...`) and `config/isp_f23_mipi_2lane.conf` is that
  file; on the TC100s nothing changes (same file).

### HW-COMPAT — compatibility report and guided check of the TC100 family (`[hw-compat]`) — to test

- **What:** `v3/install/compat-check.sh` (read only, one line per function, verdict), run by the SD trial a minute after
  the trial report (`tc100-3/compat-report.txt`, appended to `tc100-trial-report.txt`) and by `cgi-bin/compat.cgi`;
  *Hardware -> Compatibility check* (`www/hardware.html`) walks through the LEDs, IR LEDs, IR-cut, speaker, button and
  microphone and saves the answers (`tc100-3/compat-manual.txt`). Docs: `docs/compatibility.md`.
- **Switch off:** nothing runs in flash mode by itself; in the SD trial, remove the `compat-check.sh` call of step 12g
  of `v3/autorun-linux66.sh` (the page and the CGI only run when clicked).
- **Test (IPCAM1 or IPCAM2, flash mode is enough for the page):** open *Hardware*, *Start the guided check*: each step
  switches its part (blue LED blinks, red LED 3 s, IR LEDs 5 s, IR-cut out/in with two clicks, startup sound, button
  press seen by itself), the answers are saved, the report comes back with `flash-install OK running from the flash`
  and every measured line OK (`tuning OK` with the known md5). *Run the automatic checks only* gives the same lines in
  about 10 s. After the guided check, LEDs and IR-cut are back to how they were (automatic day/night decides again).
  In an SD trial (IPCAM1 with `ESSAI.txt`): `tc100-3/compat-report.txt` appears about 2 min after the start and at the
  end of `tc100-trial-report.txt`.
- **Pass:** both TC100 give `verdict=compatible` after the guided check with every answer yes; no MAC, Wi-Fi name or
  IP in the report; no write to the flash (`/mnt/config` md5 unchanged).

### HW-TS100-GPIO — which GPIOs the TS100 really uses besides the sensor (`[hw-ts100]`, issue #18) — to test

- **What:** `v3/install/gpio-check.sh`, run by hand (`sh /mnt/v3/install/gpio-check.sh`), nothing at boot. `read`: the
  GPIO direction and level registers and the pin-share registers, read from `/dev/mem` (read only: no pin requested,
  no direction or pin function changed), with the TC100 function of each pin, the LEDs and the IR-cut state. `button`:
  15 s of level samples while the reset button is pressed 3 times, the pins that moved. `outputs`: blue LED, red LED,
  IR LEDs, IR-cut, speaker, each off/on and put back, through the controls the firmware already uses on a TC100
  (`/sys/class/leds`, `setconf -k e`, `speaker-play.sh`): nothing the running firmware does not do already. Report in
  `tc100-3/gpio-check.txt` on the card. `tests/test_gpio_check.py`.
- **Switch off:** none needed (a script that only runs when typed; it writes nothing but its report and the LED
  brightness files it restores).
- **Test, one TC100 first (owner, after 01/12 08:30, control run):** the report lists pins 10 (input, level 1),
  14, 15, 19, 47, 80, 81 as on the TC100 map; `button` finds pin 10 (6 changes for 3 presses); each `outputs` step does
  what it says (blue LED off/on, red LED, IR glow seen through a phone camera, two clicks and the colour change,
  the tone); everything as before afterwards (LEDs, day/night, video).
- **Test, TS100 of #18 (owner of the issue, SD trial, after HW-TS100-SENSOR):** the same run; he posts
  `gpio-check.txt` and, for each `outputs` step, what he saw or heard; and says what the stock firmware does with its
  third LED (`system_state_led`), which the TC100 has not.
- **Pass:** on the TS100 every step behaves as on the TC100 → the TS100 uses the TC100 map, it can be declared
  supported (README, `hardware-variants.md` "Known variants", `known-stock.txt` for the flash install), owner's
  decision. A step that differs → a `ts100` profile for that function only, chosen only on a TS100 (never a change of
  `tc100-f23-rtl8188fu`), and the TC100 control run again.
- **2026-12-05 (IPCAM2 / IPCAM2, `gpio-check.sh read` control check — fixed to use read-only `devmem`):** `dd if=/dev/mem`
  returned `registers not readable` on ARM MMIO; fixed `rd32()` to use 2-arg read-only `devmem "$1" 32` when `MEM=/dev/mem`
  (falling back to `dd` for host tests). Live re-run on IPCAM2 (`3.3.0-dev1` flash) decoded all registers cleanly:
  SYSCTRL `4200031c 00000000 00000000 00000000`, banks 0/1/2 `dir 0008e800/00028000/00030000`, and all TC100 pins
  (`10 in=1`, `14 out=1`, `15 out=0`, `19 out=0`, `47 out=0`, `49 out=1`, `80 out=0`, `81 out=0`), LEDs `blue`/`ir`/`red`,
  `IR-cut state file: 1`. Host tests: `tests/test_gpio_check.py` (11 tests OK).

### USB-OVF-01 — `ak39_otg_hs` `USB_PID_IN(OverFlow)` FIFO flush + ratelimit (`3.6.3`)
- **Status:** `to test`
- **What:** `patches/kernel-6.18/series/0003-usb-host-anyka-add-the-USB-OTG-host-controller-drive.patch` rate-limits
  the `USB_PID_IN(OverFlow)` warning (`printk_ratelimited(KERN_WARNING ...)`), drops the truncated packet
  (`urbstat = -EOVERFLOW` without advancing `urb->actual_length`), and flushes the hardware FIFO
  (`USB_RXCSR1_FLUSHFIFO` / `USB_CSR02_FLUSHFIFO`).
- **Switch off:** revert patch `0003` overflow hunk.
- **Test:** boot `IPCAM1` on the SD card, then flash after approval; watch `dmesg` for 1 h+ under normal video traffic.
- **Pass:** no `WARNING: ... at net/mac80211/rx.c:5438` and no `dmesg` flood from `USB_PID_IN(OverFlow)`.

### F7-ROLLBACK-UI — 1-click F7 A/B slot rollback in Web UI (`3.6.3`)
- **Status:** `to test`
- **What:** `www/cgi-bin/update.cgi` (`POST:rollback`), `src/webui/settings/{70-tab-backup,84-script-update}.html`
  (rebuilt `www/settings.html`). On F7 A/B cameras, verifies SquashFS magic (`hsqs`) on the inactive slot, calls
  `ab-slot set-pending <other> 2`, and schedules a reboot. F6 cameras still return `unsupported`.
- **Switch off:** do not click the button; CLI `ab-slot.sh` remains available.
- **Test:** open *Settings → Update* on an F7 A/B camera (`IPCAM1`); confirm the button shows the inactive slot
  (`Rollback to slot A/B`). Optionally trigger a rollback once both slots hold a valid firmware.
- **Pass:** button visible on F7 only, hidden on F6; `POST:rollback` switches slot state to pending with 2 tries.
