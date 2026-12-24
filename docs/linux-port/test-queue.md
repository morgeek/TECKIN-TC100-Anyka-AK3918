# Test queue: changes waiting for a run on a real TC100

Several agents work on this repository. The ones without the camera write code; another one runs it on the camera.
This file is the hand-off between them. **Implementers:** add an entry for every change that needs the camera, with a
switch to turn it off. **Testers:** run the entries, write the result under the entry (date, camera, build, numbers),
set the status, and, when it passes, make the change the default in a follow-up commit (or say why not).

Status values: `to test`, `testing`, `passed`, `failed`, `blocked`.

Finished entries (passed and made the default, superseded or abandoned) are moved to [test-queue-archive.md](test-queue-archive.md)
(on 2026-11-06, 2026-11-14, 2026-11-30, 2026-12-07 and 2026-12-09); this file keeps what is still open. Results written under an entry are dated
snapshots: the summary just below is the current state.

**Current state (2026-12-12):** `v3.4.0` is the published release (Linux 6.6.163 LTS); `main` is `3.5.0-rc4` + `[crond-dup]`
(Linux 6.6.164 LTS); `DEV` is `3.5.0-rc13` (Linux 6.18.67 LTS with WireGuard built in, Mbed TLS 4.1.2 LTS with TLS 1.3
on HTTPS, P36-01..07 all off by default, `#tab-security` UI polish, `quirc` UBSan fix). **IPCAM1** runs `3.5.0-rc11`
from flash (41.7 h clean, 10/10 restarts); **IPCAM2** runs `3.4.0` from flash and will be flashed directly with the
validated signed rc once the owner gives the go-ahead. Finished entries from earlier cycles were archived to
`test-queue-archive.md`.

**Priority before `v3.5.0`:**
1. **IPCAM1 `rc13` trial -> flash** (`HTTPSD-TLS13`, silent RAM check on long run) -> then **IPCAM2 direct flash**
   (signed package).
2. **Owner hands-on checks:** WireGuard from a phone outside the LAN (`WIREGUARD-01`), real MinIO/S3 (`P36-07`), ONVIF
   events in HA/NVR (`P36-04`), Fleet remote action with IPCAM2 password (`P36-05`), real-world motion filter (`P36-03`),
   security alerts to Telegram/Ntfy (`P36-06`), browser checks (`PWA-01`, `I18N-6`, `MBEDTLS4-WHEP`), `QR-01`, `CLIP-01`,
   `TIMELAPSE-01`, `OTA-01` / `SIGN-RELEASE` at tag `v3.5.0`.
3. **External / lower-priority open entries below** (3.2.x–3.4.x carryover, hardware variants #17/#18, opt-in features
   such as `RTSP_SENDER_THREAD=1` and ONVIF backchannel talk).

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

## Open entries (triage of 2026-11-30)

### NETGUARD-REPROBE5 Wi-Fi chip probed at 5 min instead of 8 when the gateway does not answer (`[netguard-reprobe5]`, branch `DEV`, 3.5.0) — `passed on IPCAM1` (12/12, script mounted over the rc13 one)

- **Why:** after the rc13 flash restart IPCAM1 stayed associated with no gateway for 10 min; the reassociation at 2 min
  did nothing, only the chip probe at 8 min brought it back. Owner, 12/12 13:57: yes to the probe at 5 min.
- **What:** `scripts/net-guard.sh` `_ng_soft`: 2 min -> reassociation (unchanged); `NET_GUARD_REPROBE_MIN` (default 5,
  bounds 3-14, unreadable = 5) -> `wifi-recover.sh reprobe`, which applies the Wi-Fi settings itself once wlan0 is back,
  so the separate "settings applied again" step at 5 min is skipped. Above 5, the settings step runs alone at 5 min
  first, then the probe at that minute. The reboot at `NET_GUARD_MIN` stays the last resort.
- **Switch / way back:** `NET_GUARD_REPROBE_MIN=8` in boot.conf = the steps before (apply at 5, probe at 8);
  `NET_GUARD_SOFT=0` = only the reboot. `config/boot.conf.dist` ships `NET_GUARD_REPROBE_MIN=5`.
- **Host:** `tests/test_regressions.py::NetGuard` (default probe at 5 min and no apply step; old steps with 8; bounds
  1 -> 3 min, x -> 5, 99 -> 14; probe once per outage; reboot still at the limit).
- **Camera test (one camera, SD card first, silent, no restart needed):** cut the gateway answer without dropping the
  association (e.g. `ip route del default` is a failure for net-guard too, or block the gateway's MAC on the router);
  `/var/log/messages`: "Wi-Fi reassociation" at about 2 min, "Wi-Fi chip probed again" at about 5 min, then
  wifi-recover "wlan0 back: Wi-Fi settings applied again", no "settings applied again" line from net-guard. Then
  `NET_GUARD_REPROBE_MIN=8`: the old order. Pass: network back after the probe, no reboot before `NET_GUARD_MIN`.
- **Result 12/12 afternoon, IPCAMERA1 on rc13 (flash), silent, no restart:** the script of `c2466ef4` bind-mounted over
  `/mnt/scripts/net-guard.sh`, boot.conf as shipped (no `NET_GUARD_REPROBE_MIN`), then `ip route del default`. Log:
  "gateway unreachable, reboot in 15 min" at the next check; "no gateway for 121 s: Wi-Fi reassociation" (no effect,
  still no route); "no gateway for 303 s: Wi-Fi chip probed again"; wifi-recover "probing the Wi-Fi chip again" then
  "wlan0 back: Wi-Fi settings applied again" (default route back through DHCP); "network back after 362 s". No
  separate "settings applied again" line from net-guard, no restart. After: video running (2 clients, 0 dropped),
  `wg0` up, the mount removed. The `=8` way back is covered by the host test.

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

### HTTPSD-TLS13 Enable TLS 1.3 by default in `tc100-httpsd` (`[rc13]`, branch `DEV`) — `passed on IPCAM1 and IPCAM2` (IPCAM1 SD + flash, IPCAM2 direct flash, 12/12, signed rc13)

- **What:** `src/httpsd/tc100_httpsd.c` raises `max_tls_version` from `TLS1_2` to `TLS1_3` (when compiled with
  `MBEDTLS_SSL_PROTO_TLS1_3`, now listed in `MBEDTLS4_REQUIRED` in `v3/buildroot/package/mbedtls4/mbedtls4.mk`) and
  adds `MBEDTLS_TLS1_3_CHACHA20_POLY1305_SHA256` and `MBEDTLS_TLS1_3_AES_128_GCM_SHA256` at the top of `CIPHERS[]`
  (ChaCha20 first for ARM926EJ-S). TLS 1.2 fallback stays enabled; TLS 1.0/1.1 remain refused. Zero extra flash size
  (TLS 1.3 was already compiled into `libmbedtls.so`).
- **Switch / way back:** `HTTPS_TLS13=0` in boot.conf (rc13, read by `controlscripts/https-server`, passed as
  `HTTPSD_TLS13`) = TLS 1.2 only; default 1. Test: set it to 0, `controlscripts/https-server restart`, `-tls1_3` refused.
- **Test:** from the Mac, `openssl s_client -connect IPCAM1:443 -tls1_3` (negotiates `TLSv1.3` with
  `TLS_CHACHA20_POLY1305_SHA256` or `TLS_AES_128_GCM_SHA256`), `openssl s_client -connect IPCAM1:443 -tls1_2` (still
  negotiates `TLSv1.2`), `openssl s_client -connect IPCAM1:443 -tls1_1` (refused), and web UI loads over HTTPS.
- **Pass:** TLS 1.3 negotiated, TLS 1.2 fallback works, TLS 1.0/1.1 refused, session resumption works, zero errors in
  `/tmp/logs/httpsd.log`. Host: `tests/test_httpsd.py`, `tests/httpsd_interop.py`, `tests/httpsd_cert.py`.
- **Result SD (12/12, IPCAMERA1, build of `3f2f1dc7` = the rc13 code; the package still says `3.5.0-rc11` because
  VERSION was not raised, so it was not signed nor flashed):** from the Mac (OpenSSL 3.0.2): `-tls1_3` -> TLSv1.3
  `TLS_CHACHA20_POLY1305_SHA256`; `-ciphersuites TLS_AES_128_GCM_SHA256` -> accepted; `TLS_AES_256_GCM_SHA384` ->
  handshake failure (not offered); `-tls1_2` -> TLSv1.2 `ECDHE-ECDSA-CHACHA20-POLY1305`; `-tls1_1` and `-tls1` with
  `-cipher DEFAULT:@SECLEVEL=0` (a client that allows them) -> server alert "protocol version" (refused; without
  SECLEVEL=0 the OpenSSL 3 client refuses on its own side — the TLS 1.0/1.1 line of the rc11 check of 12/12 morning had
  that bias); TLS 1.3 resumption: 3 session tickets, the next connection `Reused, TLSv1.3`; TLS 1.2 resumption `Reused`;
  web over HTTPS 302 in 0.25 s (1.3) / 0.22 s (1.2). Way back: a second tc100-httpsd on port 8443 with `HTTPSD_TLS13=0`
  -> TLS 1.3 handshake failure, TLS 1.2 accepted. **Review: the way back exists only as an environment variable — no
  boot.conf key nor start script passes `HTTPSD_TLS13`; the owner's rule wants a switch: proposal `HTTPS_TLS13=0` in
  boot.conf read by controlscripts/https-server.** tc100-httpsd RSS 1.5 MB (rc11: 1.36 MB). Recette `--disruptive`
  43/0/51; 5/5 silent restarts (`BOOT_SOUND=0`): picture, one crond, `wg0` up at 101-104 s, TLS 1.3 after each;
  MemAvailable 15.7 MB after the last. Kernel image unchanged from rc11 (`c66.img` md5 same).
- **Result 3.5.0-rc13 (`f1ff82f0`, signed `b0b2065e`) on IPCAMERA1, 12/12 afternoon:** SD: the `HTTPS_TLS13` switch
  checked both ways (key absent -> TLS 1.3; `0` + `https-server restart` -> `HTTPSD_TLS13=0` in the server's
  environment, TLS 1.3 handshake failure, TLS 1.2 accepted; back to `1` -> TLS 1.3). Flash: `update66.sh apply` from the
  card mounted on `/mnt/sd` (a first try with the card on `/tmp/sdc` wrote nothing and left an empty log: use `/mnt/sd`),
  `DONE: 3.5.0-rc13 written`, settings kept (`BOOT_SOUND=0`, schedules, 0600 files). **After that restart the camera
  was off the network for about 10 min** (associated, gateway unreachable, IPCAM2's ARP for it incomplete): net-guard
  reassociated at 3 min 54 (no effect), wifi-recover probed the Wi-Fi chip again at 9 min 56, network back at 9 min 59,
  `wg0` up at 11 min 24. Not seen in about 30 other restarts of 10-12/12 nor in the 10 below. Proposal (not done,
  owner's call): when the reassociation did not bring the gateway back, probe the chip at the 5-min step instead of 8.
  Recette `--disruptive` on flash: 40/3/51 — the 3 FAILs are one event: cycle 1 of 50 of the kill loop, the instance
  started at boot (the one that lived through the Wi-Fi outage, with its RTSP clients cut) did not exit within 15 s
  after TERM (`stuck-after-TERM`, killed -9 by the recette); cycles 2-50 clean; its log was rotated before it could be
  read. To watch (rc11 and the rc13 code on SD: 50/50). 10/10 silent restarts (picture, one crond, `wg0` up at
  108-109 s, no net-guard event), TLS 1.3 after them; MemAvailable 13.2 MB.
- **Result 3.5.0-rc13 on IPCAMERA2 (direct flash, no SD card, owner's go 12/12 13:57), 12/12 afternoon:** from 3.4.0
  (kernel 6.6.163, up 6 days). Before: `BOOT_SOUND=0` set and saved to the settings slot (`cfg-persist save`), and the
  nine MTD partitions read whole to the owner's Mac (there is no card for `flashw -b`, so this is the way back). The
  signed tar extracted to `/tmp/rc13` (RAM; 9.7 MB available after), `update66.sh check` -> ok, signature
  `signed b0b2065e`; `UPDATE66_NOBACKUP=1 update66.sh apply /tmp/rc13` (no card = the confirmation the web page asks
  for); back on the network on `3.5.0-rc13`, kernel 6.18.67, less than 2 min after the start of the write. Settings
  kept (autostart list, `UPDATE_REQUIRE_SIG=1`, `BOOT_SOUND=0`, settings slot saved again). TLS 1.3
  `TLS_CHACHA20_POLY1305_SHA256`, TLS 1.2 `ECDHE-ECDSA-CHACHA20-POLY1305`; RTSP (camera's own credentials, not shown)
  H.265 1920x1080 25 fps + G.711, 350 pictures in 15 s. No crond: normal, schedules are off on IPCAM2. Recette
  `--disruptive` on flash: **44/0/50** (kill loop 50/50, stream cycles 20/20, encoder interrupts follow, config
  unchanged, httpsd PSS 853 kB). 5/5 silent restarts (picture at 107-110 s, no kernel error, no net-guard event);
  MemAvailable 15.1 MB. No Wi-Fi outage after the flash restart here.
- **Reading 13/12 morning (silent, no restart), both cameras on rc13 in flash:** IPCAMERA1 up 19.6 h, IPCAMERA2 up
  18.6 h. MemAvailable flat after the first hours: IPCAM1 13.0 MB at boot, 12.3 MB at 3 h, 12.15 MB from 7 h to 17 h,
  11.6 MB at 19.6 h; IPCAM2 15.0 -> 14.5 -> 14.3-14.4 MB. Kernel order-7 free blocks (`buddyinfo`, last column):
  IPCAM1 17 -> 16 (one taken near 18 h, none since), IPCAM2 23 -> 22; no compaction stall, no CMA failure. Video:
  `rtsp_starts` 1, `pic_fail` 0, `exit3` 0, `qbuf_err` 0, 2 clients, 0 dropped. dmesg clean (no allocation failure,
  oops, segfault, hung task). One crond and `wg0` up on IPCAM1 (none on IPCAM2: schedules and WireGuard off there);
  MQTT last publish OK on both. **Wi-Fi:** both cameras lost the gateway for about 60 s at the same minute (12/12
  15:43 Paris) and IPCAM1 once more at 15:55 (60 s): back on their own before the 2-min reassociation, so a router or
  Wi-Fi side event, not the cameras. Nothing else in 18 h.
- **Review rc12 -> rc13 (`01c9aec0..768e8d09`):** quirc `fitness_all` bound fix correct (no pointer into the table before
  the version check); Settings reorganisation: every element id of rc11 still there, one added (`tab-security`);
  build-stack drops `cpu-profile.sh`; disk.cgi shows the running kernel version. **VERSION still `3.5.0-rc11`: an rc13
  package needs VERSION = `3.5.0-rc13` (and its CHANGELOG section) before signing.**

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

### CROND-DUP One crond for the camera's crontab, also stopped during a flash write (`[crond-dup]`, branch `main`) — `passed on DEV/rc8` (IPCAM1, 2026-12-09; main: with the next main build) (one camera; no flash write by the test itself)

- **What:** found on IPCAM1 (rc7 SD trial, 2026-12-09): two `crond` processes, each schedule fired twice. `pidof` and
  `killall crond` miss a crond started as `busybox crond`. `action.cgi restart_crond_if_enabled` now kills every crond
  of `/mnt/config/cron/crontabs` (by `ps`) and starts the `crond` applet by name; `update66.sh`, `install66.sh`,
  `restore-stock.sh` find it by `ps` (`CROND_WAS`) and kill it before the flash write.
- **Test:** Settings -> System, save the scheduled reboot three times: `ps | grep [c]rond` shows one crond. Start a
  second one by hand (`/bin/busybox crond -c /mnt/config/cron/crontabs`), save again: one crond left. During a web
  update, `ps | grep [c]rond` is empty until the reboot.
- **Pass:** always one crond; none during the flash write. Host: `tests/test_crond_dup.py`, `tests/test_install_lock.py`.
- **Result (09/12 evening, IPCAMERA1):** rc8 SD and flash: one crond after 3 Schedules saves and after 16 restarts; rc7 had two.

### RC11 3.5.0-rc11 = rc10 + FLEET-OWN-PWD (branch `DEV`) — `passed on IPCAM1` (SD + flash 10/12, 41.7 h reading and the last 5 restarts 12/12; IPCAM2 when the owner says so)

- **What:** Fleet `fleet_apply` with an empty password uses this camera's `/mnt/config/user.pwd` (owner, 10/12: one
  password on every camera); a typed password still wins; never shown, written or logged.
  "Check for update" to a 3.4.0 camera (no `update.cgi check`, answers `unknown_command`): "not in its firmware".
- **Switch / way back:** type a password in the field (used instead); Fleet off by default (`FLEET_ENABLE=0`).
- **Test:** from IPCAM1, field empty: Check for update on IPCAM2 = ok; Privacy On then Off on IPCAM2 = ok both times
  (picture back on IPCAM2); a wrong typed password = "password refused". As RC10 otherwise (recette, restarts).
- **Pass:** all of it. Host: `tests/test_fleet.py`.
- **Result (10/12 afternoon, IPCAMERA1):** SD: recette 43/0/51, 5/5 restarts. Fleet from IPCAM1 to IPCAM2 (3.4.0), field
  empty: Privacy On then Off = ok both (the camera's own password authenticated; a wrong typed one = "password
  refused"); Check for update = "not in its firmware" (3.4.0 has no `update.cgi check`); one browse right after a boot
  missed IPCAM2 (1.5 s DNS-SD), the next 4 found both. Flash (`update66.sh apply`, signed `b0b2065e`, settings kept):
  recette 43/0/51; restarts 5/5 (picture, one crond, `wg0` up at 106-107 s), **stopped at 5 of 10: the restarts stress
  the owner's dog (owner, 15:28) — no more restart series on IPCAM1 without asking**; MemAvailable 13.5 MB.
- **End-to-end checks without the owner (rc11 flash, a small HTTP sink on IPCAM2 that records each request and
  answers 200; throw-away keys `TESTAK:TESTSECRET`; signatures checked offline with an S3-style verifier on the Mac):**
  alert picture to S3: SigV4 valid, body hash matches, JPEG; motion clip to S3 (secondary stream turned on for the test,
  then back off): SigV4 valid, MP4 H.264 640x360 4.03 s (ffprobe); time-lapse export to S3: two pictures, SigV4 valid,
  no MKCOL, day marked exported; config backup to S3: SigV4 valid, 57 files, no secret. ONVIF push (second onvifd on a
  test port, motion file toggled): Notify Initialized false, Changed true, Changed false, nothing after Unsubscribe.
  WireGuard with the camera's real phone `.conf` (331 bytes, fits the QR) played by the user-space peer on the Mac:
  handshake 30 ms, 5/5 pings, TCP 80/554/22/443/8081 open; test peer removed. Named zones + tripwire with a real scene
  change (night mode toggled, motion detection and filter set for the test): `/tmp/md_active_zones` = `Gauche,Droite`,
  tripwire crossing written; file removed when the zones were cleared. Every setting put back (motion detection off,
  auto night on, filter on, zones empty, secondary stream off, backup off).
- **Found and fixed for the next rc:** the clip failure reason was logged as 0; the clip help text was out of date
  (needs the secondary stream in H.264; goes to S3 too). Telegram `/privacy30` timer: host test that runs the real
  functions (timer ends its own privacy only).
- **Reading 12/12 09:05 (IPCAMERA1, flash, 41.7 h with no restart):** the Mac reached both cameras (3/3 pings, no
  repeat of the 10/12 episode); boot-guard count 0; STAT starts 1, dropped/pic_fail/enc_reopen/cap_stall/dq_err/exit3/
  qbuf_err 0 (2 clients); no oops, no alloc failure; one crond, `wg0` up; schedules: the 21:27 row fired; MQTT published
  17 s before; Wi-Fi -47 dBm; day/night 3 switches overnight. MemAvailable 13.5 MB the first 3 h, 12.3 MB from 9 h to
  36 h, then **11.2 MB from 39 h**: two order-7 blocks (2 x 512 KB) left the free lists at 37 h and 39 h
  (`memory-hourly.csv` buddyinfo `.../2/0/18` -> `/0/16`) while every counted kind (file, anon, shmem, slab, page
  tables, vmalloc, CMA free) stayed flat: a kernel allocation of a driver, not a process; nothing in the logs at those
  times; flat for the last 2 h. **To watch** on the next long run (the other camera on 3.4.0: 15.5-16.0 MB flat over
  103 h).
- **Restarts 6-10 of 10 on flash (12/12), with `BOOT_SOUND=0`:** 5/5 (picture, one crond, `wg0` up at 106-107 s);
  10/10 in all. **Owner, 12/12: no startup sound during tests** — `BOOT_SOUND=0` set on IPCAM1 (flash and card
  config) for the test period; the startup sound is the only sound of a boot (`WIFI_AIM=0`).
- **Silent checks 12/12 (no restart, no sound):** (1) configuration export -> import of the camera's own export
  (`config_exchange.cgi`, 3.7 KB, no secret; a named zone set before the export and cleared before the import):
  **refused** "Invalid value for timezone.conf:value" — the import's time-zone check had no `,` (every summer-time zone);
  rolled back cleanly (nothing written). With the fix (`CONFIG_TX_LIB` pointed at the fixed library on the camera):
  `applied 204, changed_files 4, transactional`, the zone came back, every other value unchanged (the 4 files only
  gained keys at their default value and quotes around an empty value; checked line by line against a tar of
  `/mnt/config`). (2) OSD note through the real broker (a one-shot connection of `mqtt-bridge.sh publish command`, the
  daemon subscribes with MQTT 5 No Local): `{"cmd":"osd_note","value":"Cuisine 21.5°C;`reboot`<b>"}` -> note
  `cuisine 21.5°crebootb`: filter right, **case lost** (every command value lowercased) -> fixed (`value_text`); an empty
  value cleared it. (3) Security alert (NOTIFY_SECURITY=1): 10 wrong logins from IPCAM2 -> 401 x10 then refused,
  `httpfront: login failures, <IPCAM2> locked out for 5 min`, security-alert state for that address, an MQTT publish
  right after; the Mac kept its access.
- **More silent checks 12/12:** (4) update signature: `update66.sh check` on copies of the signed rc11 package on the
  card: original `ok`; one byte changed in `stack.sqfs` -> "damaged or changed (sha256)"; the same with SHA256SUMS
  and MD5SUMS recomputed -> "signature not valid"; signature removed -> "not signed ... UPDATE_REQUIRE_SIG=1"; VERSION
  changed -> sha256; signed with a throw-away key (made and destroyed on the Mac) -> "signed by key a257304b, which is
  not installed". (5) Archive restore (`cfg-persist archive`, 21 KB, 53 entries): **refused by rc11** "Restore refused
  (timezone.conf:value)" — same cause as the import, fixed by the same change; with it: 52 files, the test zone back,
  update keys and signature policy not restored (as designed), every other file identical. (6) Recordings on the card
  (rc11, 10/12): 3 MP4, H.265 1080p + AAC, 37-49 s, dts strictly increasing, no gap over 0.18 s, audio complete; 10 fps
  because the light was low (`low light: 10 fps`; 25 fps in daylight). (7) HTTPS from the Mac: self-signed cert
  CN/SAN right, valid to 2029; TLS 1.2 only (ECDHE-ECDSA-CHACHA20-POLY1305), TLS 1.0/1.1 and weak ciphers refused, no
  TLS 1.3 (tc100-httpsd); TCP ports open on the LAN 1-65535: 22, 80, 443, 554, 8081 only. (8) Read-only API token:
  created (shown once, kept on the Mac only for the test), metrics 200 text/plain, currentpic 200 JPEG, action.cgi and
  settings 403, wrong token 401; revoked -> hash file gone, 401; security alerts `api_token_create` and
  `api_token_revoke` recorded. (Checking that the token is in no log: `grep -r` stalled on the FIFOs of /tmp/log, a
  file-by-file pass too slow over ssh: not done.) (9) Schedules: an Away row 2 min ahead fired once at the minute
  (`10:02:02 fire`), refused `profile_not_configured` (Away never set up on this camera) -> **saving such a row is now
  refused** (PROFILE_NOT_SET_UP, translated), checked on the camera with its own presence.conf in a scratch folder;
  the owner's schedule put back (one row, 21:27 present), one crond.
- **With the owner's go (12/12): the camera's own passwords used without being shown.** (10) ONVIF on the real onvifd
  (127.0.0.1:8081, a script on the camera that reads `user.pwd` into the request only; WS-Security PasswordText):
  no auth and a wrong password -> fault 400; right password -> GetDeviceInformation (TC100, 3.5.0-rc11), GetProfiles
  (one profile: sub-stream off), GetStreamUri `rtsp://<host>:554/video0_unicast`, GetSnapshotUri
  `http://<host>/cgi-bin/currentpic.cgi`, CreatePullPointSubscription -> PullMessages: Initialized State false on
  CellMotionDetector/Motion and VideoSource/MotionAlarm; Unsubscribe -> the next PullMessages faults; push Subscribe to
  a sink on IPCAM2 -> Notify Initialized received, Unsubscribe 200. (11) RTSP from the Mac (password in a private
  temporary file, deleted): wrong password 401; main stream H.265 1920x1080 25 fps + G.711 8 kHz, 239 frames in 10 s,
  decodes without error. Four more clients at once on top of the two usual ones: the server keeps 4 slots, two of the
  new ones were refused while connecting ("table full (4 slots)"), the two usual clients kept their stream; 0 dropped,
  0 queue drops; capture at about 20 fps with 4 clients (20-25 fps with 2), back to 25 after; MemAvailable 15.0 ->
  14.9 MB. Web UI check in the owner's Chrome not done: the camera asks for its login in a browser dialog.
- **Still the owner's:** phone WireGuard and the QR scan, a real MinIO, Home Assistant / NVR ONVIF, the real siren,
  Telegram commands, physical motion; IPCAM2 flash.

### RC10 3.5.0-rc10 = rc9 + RC10-REVIEW + RC10-PREDEPLOY (branch `DEV`) — `passed on IPCAM1` (SD + flash 10/12; IPCAM2 next) (IPCAM1 on 10/12 after the morning reading of rc8: SD card, recette, every feature on, then flash; IPCAM2 by direct flash once IPCAM1 passes)

- **What:** everything of rc8, the rc9 additions (WireGuard QR, S3 clips and time-lapse, Fleet RAM/drops and privacy,
  ONVIF push, named motion zones and tripwire, Away siren, alert snooze and Telegram quick actions, OSD note by MQTT,
  Live digital zoom, off-site config backup, Grafana dashboard) RC10-REVIEW and RC10-PREDEPLOY. None of rc9 ran on a camera before.
- **Test (owner's rule):** SD: recette `--disruptive`, 5 restarts, every feature on and checked (RC8's list plus the
  rc9 additions the camera can show without the owner's devices); record and fix; flash; recette; 10 restarts; record.
- **Pass:** recette without FAIL, every restart with a picture, one crond, `wg0` up, no new kernel warning.
- **Result SD (10/12 midday, IPCAMERA1, build of `71be95c0`, then `90680786` for the backup fixes):** recette
  `--disruptive` 41/0/53 (the two checks that read the logs were skipped: syslog forwarding on, no `logread`; the
  recette now reads `/var/log/messages`); 5/5 restarts with a picture, one crond, `wg0` up at 104 s every time.
  RC10-REVIEW (1) no Share button, (6) zone and OSD filters with the camera's busybox `tr`, (7) French help: pass;
  (2)(3) config backup: **failed** first (busybox tar has no `-z`; then secrets in the archive) -> fixed in `90680786`,
  re-checked on the card: archive received by a listener on IPCAM2, 58 files, no secret, no copy of one; daily job
  added on save, back after a restart, gone when off; "Back up now" when off says so; `backup.conf` mode not checkable
  on FAT (flash step). (4) ONVIF: see RC10-PREDEPLOY. (5) Fleet privacy: owner (needs the password).
  RC10-PREDEPLOY (1) Away siren with every alert channel off (fake speaker, the card's own notify.conf): one play, none
  within 60 s, none Present, none snoozed, none switched off, built-in siren picked; (4) zones/tripwire loaded and
  unloaded live (`1 named zone(s), tripwire on` / `0 ..., off`), physical motion: owner; (5) a second onvifd without
  password on a test port: Subscribe to 127.0.0.1, the LAN address, the RTSP port and the `wg0` address refused
  (`ter:InvalidFilter`), another LAN host accepted. Kernel image unchanged between the two builds.
- **Result flash (10/12 afternoon, IPCAMERA1, `update66.sh apply` of the signed `b0b2065e` build of `90680786`,
  settings kept):** recette `--disruptive` 43/0/51 (the two log checks pass now); 10/10 restarts (picture, one crond,
  `wg0` up at 106-116 s); MemAvailable 14.0 MB; `backup.conf` and `wireguard.conf` 0600. Re-checked on the flash
  settings: Away siren with every channel off (one play); ONVIF own addresses refused, a LAN host accepted; config
  backup received by a listener on IPCAM2: 57 files, none secret (the flash holds `rtspserver.conf.bak-*`, the dropbear
  host key and `wifi_rescue.psk`: left out), daily job on save, gone when off. Left off afterwards.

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

### RC8 3.5.0-rc8 = rc7 + CROND-DUP (branch `DEV`) — `passed` (IPCAM1 SD + flash, 2026-12-09; morning reading 10/12 clean) (IPCAM1 the evening of 09/12: SD card, recette, then flash, every new feature on)

- **Why:** the rc7 SD trial found two crond processes (each schedule fired twice); fixed on `main` (`[crond-dup]`) and
  in `scripts/schedules.sh` on `DEV`; at boot too (schedules.sh apply then the boot's own crond start: the boot
  now starts none when one runs). Everything else as RC7.
- **Test / pass:** as RC7, plus CROND-DUP: one crond after several saves of Schedules and of the scheduled reboot.
- **Result (09/12 evening, IPCAMERA1):** SD: recette `--disruptive` 43/0/51, 5/5 restarts with a picture, one crond, `wg0` up (once after ~2 min: the clock wait), CROND-DUP checked (3 saves of Schedules: one crond, one fire per row). Flash by `update66.sh apply` (signed `b0b2065e`, settings kept, `wireguard.conf` 0600): recette 43/0/51, 10/10 restarts (picture, one crond, `wg0` up each time), MemAvailable 14.1 MB with every feature on. Features re-checked on flash: WireGuard probe 5/5 pings + TCP 80/554/443, Fleet lists both cameras, ONVIF WS-Addressing header. The rc6 24 h soak was stopped at 9 h 20 (clean, MemAvailable 13.7 MB) for this trial, at the owner's request.
- **Morning reading (10/12 11:03, IPCAMERA1, flash, every feature on):** up 12.1 h, no restart, boot-guard count 0 normal
  mode. STAT: starts 1, dropped 0, pic_fail 0, enc_reopen 0, cap_stall 0, exit3 0, qbuf_err 0 (2 clients). No `alloc
  failed`, no oops, no new kernel warning. MemAvailable 13.9 MB the first 3 h then flat at 12.4 MB for 9 h (page cache;
  threads 52-54, `/tmp` 0.8 MB, buddyinfo unchanged). One crond. `wg0` up. Schedules: the 21:27 "present" row applied
  once. MQTT last publish 12 s before the reading. Wi-Fi -57 dBm. Day/night: 3 switches in the night (23:22 day for one
  hour: room light), day at 08:58.
  Observation to watch: at 11:03 the camera answered neither ping nor HTTP **from the test Mac** for 3+ min, while the
  other camera reached it with no loss; it answered again as soon as the camera itself sent a packet to the Mac (an ARP
  request of the Mac left unanswered: Wi-Fi power save / broadcast loss suspected). Seen once; watch it on rc10.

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

### P36-03 Motion false-positive filter: global brightness changes, day/night switch, single-cell flickers (`[p36-03]`, branch `DEV`) — `partly passed: day/night hold` (IPCAM1 rc7, 2026-12-09; light, headlights, walk: owner) (one camera, SD card first; off by default; no flash write)

- What: `tc100_rtsp` (motion grid, `md_frame`) passes each 250 ms sample through `mdf_sample` (`src/tc100rtsp/util.h`) before the hit counter: a sample where more than `MOTION_FILTER_GLOBAL_PCT` percent of the watched cells changed is dropped; samples within `MOTION_FILTER_IR_HOLD_S` s of a day/night (black and white, `/tmp/tc100_bw`) switch are dropped; a run of changed samples must last `MOTION_FILTER_MIN_MS` ms. Settings in `motion.conf` (single source; Settings -> Motion & Sound -> "Ignore false alarms"). The counter of filtered events: `/tmp/md_filter_stats` (`filtered=N`) and the log line `motion filter: on ...`. Host tests: `test_util.c` (synthetic cell sequences) and `tests/test_p36_03.py`.
- Switch: `MOTION_FILTER=0` (default) in `/mnt/config/motion.conf`; `tc100_rtsp` rereads it within 2 s, no restart. Not covered: the encoder-size detector (`RTSP_MD_ENC`), which also sees a light change; `RTSP_MD_ENC=0` to test the grid alone.
- Test: (1) filter off: walk in front of the camera: `motion_on` as before. (2) `MOTION_FILTER=1`: switch a room light on/off in view, pass headlights across the picture (or cover and uncover the lens): no `motion_on` in `/tmp/log/motion-events.log`, `filtered=` grows. (3) at dusk, let the camera switch to night mode and back (or `touch /tmp/tc100_bw`, remove it): no event for 5 s after the switch. (4) a person walking for 2 s or more: `motion_on` still comes (about 0.25 s later than with the filter off: the run must last MOTION_FILTER_MIN_MS). (5) a small flicker (a leaf, a fly on one cell): no event.
- Pass: (2), (3) and (5) give no event while (4) does; with the filter off the behaviour of (1) is unchanged. Note any missed real motion: lower `MOTION_FILTER_GLOBAL_PCT` is the wrong way, raise it (up to 100) or lower `MOTION_FILTER_MIN_MS`.
- **Result (09/12 evening, IPCAMERA1):** `MOTION_FILTER=1` with motion detection on for a minute: a day/night switch (`/tmp/tc100_bw`) counted `filtered=1`. Light / headlight / walk tests: owner. Detection put back off (owner's setting), the filter left on.

### P36-01 HTTPS certificate imported from the web page: local CA or Let's Encrypt (`[p36-01]`, branch `DEV`) — `passed` (IPCAM1 rc7, 2026-12-09) (one camera, SD card first; owner at the browser; no flash write by the change itself)

- **What:** Settings -> Update & backup -> new card *HTTPS certificate* (`www/cgi-bin/httpscert_admin.cgi`): shows the
  certificate in use (subject, issuer, validity, SHA-256, imported or the camera's own), imports a PEM chain (leaf first,
  at most 5 certificates) + PEM private key (RSA 2048-4096 or EC P-256 / P-384, no passphrase, upload <= 32 KB) and reverts
  to the camera's own certificate. `tc100-httpsd --install-cert - DIR` validates before anything is written (parse, key
  matches the leaf, not expired, key usage digitalSignature + serverAuth) and installs `https-cert-custom.pem` (0644) +
  `https-key-custom.pem` (0600) with two renames; `tc100-httpsd` uses them at its next start while they load, match and are
  not expired, and never regenerates over them. The HTTPS server is restarted 2 s after the answer; the settings are saved
  to the flash slots by cfg-persist (`flush`). TLS 1.2 ECDHE-RSA suites added (RSA certificates). Nothing changes until a
  certificate is imported. A warning shows 30 days before the expiry. Host tests: `tests/httpsd_cert.py` (whep-interop,
  both Mbed TLS lines), `tests/test_httpscert_admin.py`, `src/httpsd/httpsd_test.c`.
- **Switch:** the button *Revert to the camera's own certificate* (or delete the two `https-*-custom.pem` files in
  `/mnt/config` and restart `controlscripts/https-server`). Way back: the previous package, which ignores the two files.
- **Test (browser on a PC or a phone, camera LAN name `tc100` or its address in the SAN):**
  1. Make a local CA and a leaf for the camera's name and IP (`openssl`, or mkcert), install the CA in the browser, import
     leaf + CA + key: the card shows the new subject / issuer / fingerprint; after the restart `https://<name>/` shows no
     warning in Chrome, Firefox and Safari/iOS; `curl --cacert ca.pem https://<name>/` works. `openssl s_client -connect <ip>:443`
     shows the chain sent.
  2. Same with a Let's Encrypt certificate (DNS name pointing at the camera's LAN address, DNS-01): no warning without
     installing anything; also with an EC P-256 and an RSA 2048 key.
  3. Refusals (the current certificate stays in use, no restart): a key that does not match, an expired certificate, a
     chain of 6, a passphrase-protected key, a file of 40 KB, plain text.
  4. Reboot (`reboot` from the card or the flash): the imported certificate is still served (it is in the settings slots:
     check after `cfg-persist` ran, or Settings -> Backup).
  4b. Settings size: with the settings folder nearly full the import is refused with SETTINGS_NOT_SAVED (nothing installed); an imported certificate that expired shows the fallback notice and the camera's own certificate is served (set the clock back / use a short-lived one to try).
  5. *Revert*: the camera's own certificate is served again (the first import's browser warning returns), the two files are
     gone, `https-cert.pem` was not touched. Then check `ls -l /mnt/config/https-*`: the key is 0600 and the log of
     `https-server` and `/tmp/log/audit.log` never show key material.
  6. Time: with the imported certificate in place the web pages, WebRTC and the PWA still load; a handshake costs the same
     as before for EC (RSA 2048 signing costs more CPU: note the `tc100-httpsd` CPU while loading the live page).
- **Pass:** steps 1-5 as written, no warning in the browser with the CA / Let's Encrypt certificate, refusals leave the
  service running, the reboot keeps the certificate. Result: _(tester)_
- **Result (09/12 evening, IPCAMERA1):** HTTPS certificate imported (EC P-256 leaf + test CA, SAN name and address): served by :443, `openssl s_client -CAfile ca.pem` verify 0 by name and by address, warning EXPIRES_SOON (30-day test cert); an upload without a key refused, the installed certificate unchanged; revert: the camera's own certificate served again.

### RTSP-QBUF A failed VIDIOC_QBUF is counted, logged and ends a starved capture (`[rtsp-qbuf]`, branch `main`) — `to test` (one camera, normal stream; no flash write)

- What: `tc100_rtsp` checks every `VIDIOC_QBUF` (`src/tc100rtsp/qbuf.h`). A failure is counted in the STAT line (`qbuf_err`, last field), logged at most every 10 s (`capture: VIDIOC_QBUF failed at <site>: buffer N, <errno>`), and when every capture buffer is out of the driver the server exits with status 3 (`capture: no capture buffer left in the driver`), the watchdog restarts it. A frame stall with buffers still queued stays with the existing 30 s `cap_stall` exit. Host tests: `test_qbuf.c`, `tests/test_tc100rtsp.py`. No switch; no fault-injection switch exists (the success path is unchanged).
- Test: main stream (and sub stream, recording on) for 1 h on a camera; `grep STAT /tmp/tc100_rtsp.log | tail`.
- Pass: stream and frame rate unchanged (`cap` per 5 s as before, `PROF` qbuf time unchanged with `RTSP_PROFILE=1`), `qbuf_err 0` on every STAT line, no `VIDIOC_QBUF failed` line, `exit3` unchanged.

### TAR-HARDEN Archive extraction hardened: web update package and configuration restore (`[tar-harden]`, branch `main`) — `to test` (one camera; the usual web update, flash write only with the owner's agreement)

- What: `update.cgi` checks the unpacked package (expected names, regular files only, link count 1) before the signature check; `config_exchange.cgi` restore checks whole member names (no whitespace / control characters) and refuses duplicates. Host tests: `tests/test_tar_harden.py`. No switch (pure refusal of malformed archives).
- Test: (1) a normal web update (upload or one-click) of a signed package: still staged, signature "signed", install as usual. (2) Settings -> back up the configuration, then restore it: still accepted.
- Pass: both work as before; a package with a link member answers `invalid` and `/tmp/update66` (or the card's `tc100-3/update`) is empty afterwards.

### P36-02 Schedules: weekly time table of the presence profiles, on the camera (`[p36-02]`, branch `DEV`) — `passed` (IPCAM1 rc7/rc8, 2026-12-09) (one camera, SD card first; a day, one reboot; no flash write)

- **What:** `config/schedules.conf` (off by default: `SCHEDULES_ENABLE=0`, empty table) + `scripts/schedules.sh` + the Schedules card (Settings -> System, under Presence modes). Rows `SCHEDULE_n="<days> <HH:MM> <profile>"`
  become a block of `config/cron/crontabs/root` (`# BEGIN/END TC100 SCHEDULES`, run by crond in the camera's zone); the entry in force (the last one started, across midnight and the week end) is applied after a save and at boot once ntpd has set the clock (waits 10 min at most; log `/tmp/schedules.log`, last result `/tmp/schedules.status`).
  The profiles are those of Settings -> Presence modes and must be saved there first. Not covered: the front LED (no presence profile controls it).
- **Switch:** `SCHEDULES_ENABLE=0` (default; the save with the box unticked also removes the crontab lines).
- **Test:** (1) save the three profiles in Presence modes. (2) Schedules: enable, add 3 rows over one day, e.g. `all HH:MM+5 away`, `all HH:MM+10 night`, `all HH:MM+15 present` (times a few minutes ahead), save: `grep -A6 'BEGIN TC100 SCHEDULES' /mnt/config/cron/crontabs/root` shows 3 lines, `pidof crond` answers, the card shows the profile in force and the presence mode changed at once to that of the last row before now. (3) Wait for each time: the mode follows (`sh /mnt/scripts/presence-mode.sh current`, `/tmp/schedules.log`, Home Assistant presence select). (4) Reboot between two rows: after the clock is set the profile of the current period is applied (`/tmp/schedules.log` "now (entry ...)"). (5) Edit another crontab line (Periodic tasks / reboot schedule): the Schedules block is unchanged and the other way round. (6) Untick the switch and save: no TC100 SCHEDULES lines, no further switch. (7) Real day, 3 entries (e.g. `mon,tue,wed,thu,fri 08:30 away`, `... 18:00 present`, `all 23:00 night`): follow it over 24 h.
- **Pass:** each row switches at its minute (local time, TZ of `timezone.conf`); after a reboot in the middle of a period the right profile is active within ~2 min of the clock being set; the other crontab lines are byte for byte as before; disabled = no lines and nothing applied; no profile change when none is due.
- Host tests: `tests/test_schedules.py` (busybox ash, fake crontab, fake clock and presence script).
- **Result (09/12 evening, IPCAMERA1):** Profile Present saved as the current state (no change for the owner); two rows a minute apart: crontab block written, each row fired at its minute (twice on rc7: CROND-DUP; once on rc8), the profile of the current period applied at save and at boot. Left on (one daily row "present" at 21:27).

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
  nothing uploaded. (5) IPCAM1 (.24, `UPDATE_REQUIRE_SIG=1`): Settings -> Update & backup -> manual upload of
  `tc100-3.5.0-rc2-update.tar`: "Signed (key b0b2065e)" and the install button (install only with the owner's
  agreement). (6) One-click: `releases/latest` skips pre-releases, so this part waits for a full release (or a test
  release marked latest): before signing *Check for update* says the camera has the latest release and
  `/tmp/update_status.json` has `"update_available":0`; after signing it offers the version and *Download and verify*
  ends with "Signed (key b0b2065e)" (see OTA-01).
- **Pass:** (1)-(5), and (6) at the first full release; then the entry can be closed.

### AUDIT-DEV-FIXES Fixes of the DEV audit DA-07 to DA-13 (`[audit-dev]`, branch `DEV`) — `to test` (IPCAM1, with the rc4)

- **What:** [audit-dev-2026-12-08.md](audit-dev-2026-12-08.md), "Should fix". On the camera: `tc100-fetch` takes the
  credential from `TC100_FETCH_USER` (timelapse WebDAV export and the off-site copy of `notify.sh`, no `-u` in the
  process list any more); the webhook JSON escapes control bytes; `scripts.cgi` lost two dead branches; `quirc`
  `perspective_map()` turns a NaN / out-of-range coordinate into -1. The rest is host-side (fuzz, tests, README).
- **Switch / way back:** no switch: the same credential reaches the same server in the same `Authorization` header,
  and every real picture decodes as before (`tests/test_qrscan.py`). Way back: the rc3 package (flash backup of the
  update).
- **Test:** (1) timelapse export to the WebDAV server: `MKCOL` and `PUT` answered 201 / 405, `.exported` written, and
  `ps w` during an upload shows no password; (2) with `NOTIFY_UPLOAD_URL` set, an alert's picture reaches the server;
  (3) a webhook to Home Assistant with a message that has a newline (e.g. a sound alert): HA accepts it; (4) the
  *Scripts* page shows every status; (5) Wi-Fi by QR code (QR-WIFI entry): the phone's code is still read.
- **Pass:** (1)-(5).

### HTTPSD-AU19D Full lockout table no longer refuses every other address (`[httpsd-au19d]`, AU-19 d, branch `main`) — `to test` (one camera, LAN hosts; no flash write)

- **What:** `httpsd_lockout_*` (`src/httpsd/httpsd_http.h`) and `lock_note` (`src/httpfront/httpfront.c`): when the 64-entry table
  holds only locked addresses, the other addresses used to be refused for 300 s. Now a locked address is still never
  evicted, but the others share one bucket of 10 failures per 60 s and are refused for 60 s only once it is spent
  (renewed only while failures go on); steady state 10 tries per 60 s for all untracked addresses together. Loopback is
  exempt. Also: `conn_reset_ka` re-checks the lockout before the next request of a kept-alive HTTPS connection (it was
  checked only at accept: one TLS connection could send unlimited wrong logins); a blocked address is closed. Host tests: `httpsd_test.c` (`test_lockout_no_eviction`),
  `tests/test_httpfront_auth.py`.
- **Switch off:** none; `TC100_WEB_LOCKOUT=0` (httpfront) or no `-L` (httpsd) turns the whole lockout off.
- **Test:** from a LAN host with many source addresses (ip aliases, 65+) send 10 wrong logins from each to
  `https://<cam>/` (and `http://`); then from a 66th address log in correctly: served (before: refused). Then 10 more
  wrong logins from other new addresses within a minute: those are refused ~60 s, then served again. A locked address stays
  refused until its 5 min end. Also on one TLS keep-alive connection (`curl -k -u x:bad` repeated with `--next`, or a
  browser tab) send wrong logins: after the 10th the connection is closed and the address is refused.
- **Pass:** the 66th address with the right password gets the page; locked addresses stay locked 300 s; the camera's own
  127.0.0.1 is never refused. Result:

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

### SDFORMAT-AU19C SD format refuses stock per-partition backups (`[au19c]`, branch `DEV`) - `to test` (one camera, SD card; nothing is written to the flash)
- What: `sd-format.sh` refuses a card with a `tc100-3/backup/{vendor,stack,kernel,initrd}-*.bin` that holds no 3.x data
  (kernel: uImage name `Linux-6*`, initrd: xz stream, stack/vendor: squashfs xz with `mkfs_time` >= 2026-01-01). No switch: the check is part of the format.
- Test: on a card with only `tc100-3/backup/*-<date>.bin` made by a real web update, Settings -> format must work; with a
  per-partition backup of a stock flash (or `dd` of a blank file named `stack-20260101-000000.bin`) it must be refused.
- Pass: the first formats, the second shows the "backup of the original firmware" refusal and the card is untouched.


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

### KERNEL-6.18-A Linux 6.18.67 from the SD card, without dead-code elimination (`[kernel-6.18]`, roadmap 3.5.0 R4, branch `DEV`) — `to test` (SD kernel in RAM only, one camera; nothing written to the flash)
- **What:** the 31 patches ported to `v6.18.67` (`patches/kernel-6.18/`, README there: what changed per patch). The
  points to watch: the UART TX path on the serial kfifo (0001), the capture buffer count (videobuf2 6.8: 0006 sets
  `min_queued_buffers = 2`, `min_reqbufs_allocation = 3`, so REQBUFS must still give **3** buffers, not 4), the rtl8xxxu
  counters rebased on 6.18 (0020, 0023), reserved memory and the SPI-NOR core under the new kernel. This kernel is
  59,604 bytes over 0x1ce000: **SD trial only, never flashed**. Take `tc100test/c66.img` of the artifact
  `tc100-linux618-kernel-nodce` (manual run of `Build Linux 6.18 LTS Kernel ...` with `no_dce`, titled `[kernel-6.18] ...`)
  in place of the 6.6 `c66.img`; the initramfs and programs stay those of the 6.6 run of the same commit.
- **Switch / way back:** the previous 6.6 `c66.img` on the card, or a power cycle (the flash firmware boots).
- **Test (one camera, `boot66b.sh`):** `/proc/cmdline` with the full initrd size; `uname -r` = `6.18.67+`; `/proc/iomem`
  shows the encoder pool at 0x81800000 and CMA 20 MiB at 0x82c00000; SYSCTRL 0x08 = 0x010213f0 (480 MHz); `/proc/mtd`
  the same table as 6.6 and a read-only `dd` of each partition identical to the 6.6 one (no write); serial console in
  and out (UART); sensor found, I2C at 117 kHz; video 1080p and 720p, both streams (`RTSP_HWSUB` on), `NR3D=1` (3D-NR
  reference allocated); `cat /sys/module/ak39_vi/parameters/slots` = 3 and `dmesg` shows 3 capture buffers (no
  REQBUFS error), `MemAvailable` and `CmaFree` at 1080p and 720p within a few hundred KB of 6.6; Wi-Fi up with
  `ampdu_tx=0`, `tx_atten`, the counters of `/sys/module/rtl8xxxu/parameters/` sane (`rx_urb_alive` stable,
  `rx_urb_lost` 0, `tx_urb_min` > 0); USB NAK counters; audio (microphone track, a sound played); SD card mounted and
  a recording; ONVIF, WebRTC, day / night; then 1 h of RTSP.
- **Pass:** all of the above, no oops, no warning or error in `dmesg`, no reboot or wedge in the hour. Then `KERNEL-6.18-DCE`.

### KERNEL-6.18-DCE Linux 6.18.67 with `CONFIG_LD_DEAD_CODE_DATA_ELIMINATION` (`[kernel-6.18]`, roadmap 3.5.0 R4, branch `DEV`) — `to test` (SD kernel in RAM only, one camera; nothing written to the flash; after KERNEL-6.18-A, in its own boot)
- **What:** the only difference with `KERNEL-6.18-A` is dead-code elimination (owner's decision 3 of 2026-12-07, a
  separate change): uImage 1,753,588-1,755,260 bytes, about 137-139 KB under 0x1ce000. `System.map` checks of the
  build (series README): the same initcalls, module parameters, `__setup` entries, OF tables, built-in firmware; only
  `.init.tagtable` (ATAG parsers, unused with the appended DTB) is gone. Take `tc100test/c66.img` of the normal
  artifact `tc100-linux618-kernel` (push run of the same commit).
- **Switch / way back:** the `-nodce` `c66.img` of `KERNEL-6.18-A`, the 6.6 one, or a power cycle.
- **Test:** the whole list of `KERNEL-6.18-A`, first `/proc/cmdline` (the command line and initrd now come only through
  the ATAG-to-DTB step of the decompressor) and `ls /sys/module/*/parameters/` (every parameter of our drivers present,
  `ak39_vi`, `ak39_venc`, `rtl8xxxu`, `ak_isp`, ...); then 1 h of RTSP; then the 24 h soak (`nq/`) on both cameras from
  the SD card.
- **Pass:** as `KERNEL-6.18-A`, plus the soak: zero frame loss, no kernel error, no reboot, no wedge. Only then, with the
  owner's agreement for each camera, a flash write by the web update (`imgcheck.sh` checks the size the camera reads).

### KERNEL-6.6.164 Linux 6.6.163 -> 6.6.164 (`[kernel-6.6.164]`, branch `DEV`) — `to test` (SD kernel in RAM, one camera; no flash write)
- **What:** `LINUX_TAG=v6.6.164` in `.github/ci-pins.sh` (stable bump, quarterly cadence of `lts-maintenance.md` section 2); the 31
  patches apply (0020 and 0023, rtl8xxxu debug counters, re-hooked on the reworked RX URB code; Wi-Fi is the part to watch: `rx_urb_alive`/`rx_urb_lost` must stay sane). Take `tc100test/*` of the CI run titled `[kernel-6.6.164] ...`.
- **Switch / way back:** none; boot it from the SD card (`boot66b.sh`), the way back is the previous CI kernel (6.6.163) or a power cycle.
- **Test:** `/proc/cmdline` with the full initrd size, `uname -r` = 6.6.164, Wi-Fi up, video 1080p and 720p, audio, 1 h of
  streaming without kernel errors in `dmesg`.
- **Pass:** all of the above, no oops, no reboot. Then it may go into a flash write with the owner's agreement.

### I18N-6 Web UI in six languages (`[i18n-3.5]`, roadmap 3.5.0 R3, branch `DEV`) — `to test` (browsers, a phone; no flash write)

- **What:** English, French, Spanish, German, Brazilian Portuguese and Simplified Chinese. `<select id="lang_select">` in the index navbar and in the setup wizard; first visit picks the first of `navigator.languages` that is supported (else English); the choice is kept in `localStorage` `tc100_lang`; only `www/i18n/<code>.js` is loaded. The es/de/pt/zh dictionaries are machine-made translations (glossary per language: camera, stream, recording, motion, night mode, settings, update, password): native speakers may review the wording later.
- **Switch to turn it off:** pick English in the selector (no dictionary is loaded, no code runs after the selector is drawn); or `localStorage.removeItem('tc100_lang')` to follow the browser again.
- **Test:** (1) in a browser set to each of the six languages (clear `tc100_lang` first) open the UI: it comes up in that language without a flash of English; a browser in another language (Italian) gives English. (2) Pick each language in the selector on the index page and in the wizard (`/cgi-bin/wizard.cgi`); the page reloads, the choice survives a reload, a new tab and a camera reboot. (3) Visit Live, Settings (every tab), Services, Logs, Diagnostics, Recordings, Multi-View, Update & backup: no English left except the technical names; a regex message, for example "Running for 3 h" on Services or "Connected to <ssid>", is translated with its value in place; the Settings save confirmation and a `confirm()` message are translated. (4) Layout: German (long words) and Chinese on a phone and on a desktop width: no overlapping, clipped buttons or horizontal scroll in the navbar, Settings tabs, tables and the wizard. (5) `<html lang>` is `es`, `de`, `pt-BR`, `zh-CN`, `fr`, `en`.
- **Pass:** each language complete and readable, selector and auto-detection as above, persistence across reloads, no layout break in German and Chinese, no console error, page load time not visibly slower than English.

### GUARDS-OFF Kernel memory guards removed (`[kernel-guards]`, AU-42, patches 0006 and 0008, branch `DEV`) — `to test` (SD kernel in RAM, one camera; no flash write)
- **What:** owner's decision of 2026-11-25: the stray-DMA hunt is closed, the memory guards go. `ak39_vi` (0006) loses
  `ak39_vi.guard` (off by default; with `=1` it filled the capture buffer tails with 0xA5, checked them each frame and
  logged `GUARD:` lines). `ak39_venc` (0008) loses the guard zones around the encoder pool (`ak39_venc.guard`, on by
  default but idle: the device tree has had no guard zones since 2026-10-29 and the pool is a CMA area since 0015, so
  it never found a zone to watch). At the default nothing else changes: capture buffer sizes (main + sub + 4 KiB slack),
  pool size and placement, interrupts, parameters other than `guard`. Built by `local-ci.sh kernel` only, never run.
- **Switch:** none in the new kernel (the code is gone): the way back is the previous CI kernel (`tc100test/c66.img`
  of the `DEV` run before `[kernel-guards]`) on the SD card. **Alone in its boot test** (owner, 25/11): no other kernel
  change in the same SD kernel (in particular not together with `[kernel-0013]` if a failure must be attributed: that
  one changes only the USB host and is tried in a second run, `USB-0013-DROP`).
- **Test (SD kernel in RAM, nothing written to the flash):**
  1. Boot the SD kernel of the `[kernel-guards]` run (`pack66/boot66b.sh`); check `/proc/cmdline` (full initrd size).
     `ls /sys/module/ak39_vi/parameters/ /sys/module/ak39_venc/parameters/`: no `guard` in either;
     `dmesg | grep -i guard` prints nothing; `dmesg | grep 'video encoder'` shows the pool (9600 KiB, CMA) as before.
  2. Video at 1080p with 3D-NR on (`NR3D=1`, the default): picture normal in a client (main and `/ch1`),
     `cat /sys/module/ak39_vi/parameters/nr3d` = 1, `nr3d_overflow` does not grow.
  3. `sh /tmp/recette.sh --out /tmp/r --only AUDIT-1116-KERNEL --disruptive` (its `stream-cycles` check: 20
     stop/start cycles): every cycle ok, the picture comes back after each start.
  4. Main stream at 720p (Streams & audio), restart the video server: picture normal, 3D-NR still on; back to 1080p.
  5. After all this: `dmesg | grep -E 'Oops|BUG|Unable to handle|GUARD'` prints nothing.
- **Pass:** normal video at 1080p and 720p with 3D-NR on, 20/20 stream cycles, no oops, no guard line in the kernel log.
  Then the kernel may go to the flash with the next `DEV` kernel write (owner's agreement for that write).

### USB-0013-DROP Patch 0013 (`otg_hs.fifo32`) dropped from the series (`[kernel-0013]`, AU-42, branch `DEV`) — `to test` (SD kernel in RAM, one camera; no flash write; after GUARDS-OFF, in its own boot)
- **What:** patch 0013 let the Wi-Fi USB host move FIFO data in 32-bit words (`otg_hs.fifo32=1`, off by default; no
  gain measured in rc7, HW-03). It is dropped: the USB host source is the one before 0013 again (one byte access per
  byte in `out_packet()` and `done()`); 0021, 0022 and 0024 only had their line numbers moved. With `fifo32=0` the
  bus accesses were already the same (same FIFO register, same order, one per byte); the compiled loops differ
  (0013 read the FIFO address once per packet), so it gets one short run of its own. The numbers of the other
  patches do not change (0013 stays a gap).
- **Switch:** none (the parameter is gone): the way back is the previous CI kernel on the SD card.
- **Test (SD kernel of the `[kernel-0013]` run, or a later `DEV` kernel that has both commits once GUARDS-OFF passed):**
  1. Boot it; `/proc/cmdline` complete; `ls /sys/module/otg_hs/parameters/` has no `fifo32` (the NAK counters and
     `unlink_wait_irq` are still there).
  2. 30 min of 1080p H.265 to one client over Wi-Fi: no `rtl8xxxu` error, `OverFlow` or `-EPROTO` in `dmesg`, STAT
     `cap` as usual, `cat /sys/module/otg_hs/parameters/bulk_out_nak` does not climb.
  3. 3 warm `reboot`s into the same SD kernel: the Wi-Fi associates every time.
- **Pass:** stable Wi-Fi and stream, no USB error, 3/3 warm reboots associate.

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

### FAILOVER-01 "Recording failover" entity: the card records because the recorder is away (`[failover-3.5]`, roadmap 3.5.0 R3 remainder (b1), branch `DEV`) — `to test` (one camera with an SD card, Frigate or any RTSP recorder, Home Assistant; no flash write)
- What: `REC_WHEN=offline` already records to the card when `REC_CLIENT` (else the Frigate host) stops receiving the stream. New: the recorder status file `/var/run/tc100rec` gains `failover=0|1`, `failover_since=<epoch>`, `failover_count=`; on each change tc100_rtsp runs `scripts/rec-failover-event.sh on|off`, which publishes retained `<root>/rec_failover/state` (ON/OFF) and `<root>/rec_failover/last` (UTC time). HA discovery: binary_sensor "Recording Failover" (device class `problem`: ON = the recorder is away, something is wrong elsewhere; the camera itself is fine) and sensor "Recording Failover Last Change" (timestamp), both diagnostic. The Recordings page shows a warning banner while it is on. Off switch: `REC_WHEN` other than `offline`, or MQTT off (the entities then do not exist; the banner still works).
- Test: (1) with Frigate watching, the entity is Off and the banner is the usual green one. (2) Stop Frigate (or block its access to port 554): within about 10 s (3 s of stalled queue + `REC_OFFLINE_SEC` 5) the entity turns On, "Last Change" shows the time, `/var/run/tc100rec` says `failover=1`, `.mp4` files grow on the card and the banner turns orange. (3) Start Frigate again: the entity stays On until `REC_POSTROLL_SEC` (30 s) after it is back, then turns Off; `failover_count` is 1. (4) Restart MQTT or HA: the state is retained and correct. (5) No stream hiccup on the other clients while it switches.
- Pass: On within about 10 s, Off after the post-roll, files on the SD, retained topics survive an HA restart, no extra CPU or stream loss. Host tests: `tests.test_failover_event`, `test_tc100rtsp` (`test_failover_status_and_hook`), `test_mqttd`.

### MBEDTLS4-A `tc100-httpsd`, `tc100-whep`, `tc100-fetch` on the PSA API, one source for Mbed TLS 3.6 and 4.1 (`[mbedtls4]`, roadmap 3.5.0 R2 phase A, branch `DEV`) — `to test` (SD card, one camera; no flash write)

What: the three programs no longer use the legacy Mbed TLS calls that 4.x removed (docs/linux-port/upgrade-3.5/mbedtls4.md
section 8): random bytes from the PSA generator (`psa_crypto_init`, `psa_generate_random`; on the 3.6 image passed as
`mbedtls_psa_get_random`), key generation through `psa_generate_key` + `mbedtls_pk_copy_from_psa`, the SRTP key PRF of
WHEP on PSA HMAC (byte-identical: `src/whep/prf_test.c`), no `MBEDTLS_ALLOW_PRIVATE_ACCESS`; a library without
ChaCha20-Poly1305, X25519, AES-GCM or P-256 is now a build error instead of a shorter list. The image keeps
Mbed TLS 3.6.7 (the switch to 4.1 is phase B/C). Host: both lines pass the interop tests (aiortc, Python TLS, test_fetch).
Switch: none (no behaviour change intended); the way back is the previous `DEV` build on the SD card.
Test (SD card with the CI build of this commit):
1. With an existing `/mnt/config/https-cert.pem` / `whep-cert.pem`: both daemons start and keep them (fingerprints unchanged).
2. Rename both key/cert pairs away and restart: new ECDSA P-256 pairs are made once (`generated persistent ECDSA P-256
   certificate`, `making the ECDSA P-256 certificate (once)`), `openssl x509 -text` shows the SAN/EKU of before; restore the old pairs.
3. `https://<ip>/`: page loads in Chrome and Firefox, `openssl s_client -connect <ip>:443 -tls1_2` negotiates
   `ECDHE-ECDSA-CHACHA20-POLY1305` and X25519; a reconnect resumes (`Reused`).
4. Live view WebRTC in Chrome, Firefox, Safari: video and audio within 3 s, 10 min each.
5. `tc100-fetch`: update check, one notification, `curl -s https://...` through the wrapper with the CA bundle; a host with a
   wrong certificate fails (exit 60).
Pass: all five, no `psa_crypto_init failed` / `no random bytes` in the logs, RSS of httpsd and whep within 5 % of the 3.4.0-dev1 figures.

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

### FETCH-01 `tc100-fetch` replaces `curl` in the scripts (`[flash-f3]`, item F3) — `to test` (SD card, both cameras)
- **What changed:** new small client `src/fetch` (`tc100-fetch`, Mbed TLS, IPv4, no heap allocation) shipped next to `curl`.
  `/mnt/bin/curl` is now a wrapper (`v3/curl-wrapper.sh`): it runs `tc100-fetch` by default and the real curl when
  `/tmp/fetch_curl` exists. `tc100-fetch` implements the options the scripts use (GET, POST, PUT upload, `-d`,
  `--data-binary @file`, `-H -o -s -S -f -m --connect-timeout -w %{http_code} -D -I -X -u -k -L --cacert`, redirects
  bounded to 20, chunked answers, header block limited to 16 KB, certificate and host name checked against
  `/mnt/ext/etc/ssl/certs/ca-certificates.crt`, SNI). Anything else (`rtsp://` DESCRIBE of `action.cgi`, the legacy
  `mqtt://` subscription, `-F`...) runs the real curl and logs the reason once in `/tmp/logs/tc100-fetch.log`.
  `whep.cgi` and `time-fallback.sh` now call the wrapper like the others.
- **Switch to turn it off:** `FETCH_CURL=1` in `/mnt/config/boot.conf` (applied at boot); at once without a reboot:
  `touch /tmp/fetch_curl` (curl) / `rm /tmp/fetch_curl` (tc100-fetch).
- **Test (SD card package of the CI run titled `[flash-f3]`; do each with `FETCH_CURL=1` first, then `0`):**
  1. Notify: a webhook (`WEBHOOK_ENABLE=1`), ntfy with a picture (`-T`), the off-site upload (`NOTIFY_UPLOAD_URL`): same
     requests received.
  2. Telegram: `/shot`, `/on`, `/off` through the bot (HTTPS to api.telegram.org, long poll).
  3. Update check: `UPDATE_CHECK=1`, `sh /mnt/scripts/update-check.sh`, same result (HTTPS to api.github.com).
  4. Time fallback: `sh /mnt/scripts/time-fallback.sh once` with the clock set wrong (`date -s`): the clock is set from
     the router's `Date` header (`-I`).
  5. Configuration copy: Settings, export and import to the other camera (`config_exchange.cgi`: `-u`, CSRF header,
     `--data-binary @file`), and a wrong password (`401` message).
  6. WHEP: start and stop a viewer (`whep.cgi`: `-D`, `-w`, `-X DELETE`).
  7. Also: the ONVIF health check; `cat /tmp/logs/tc100-fetch.log` (only `rtsp://` / `mqtt://` lines expected); free RAM
     during an HTTPS call (the CA bundle is parsed in memory).
- **Pass criterion:** the same results as with curl, on both cameras, and no unexpected line in `tc100-fetch.log`. Then,
  in a follow-up: make it final and remove `curl`, `libcurl`, `libz`, `libatomic` from the image (about 310 KB).
- Host tests: `tests/test_fetch.py` (local HTTP and TLS servers compared with curl; wrapper; fallback).
- **2026-12-05 (IPCAM1 / `.24`, `DEV` `3.3.0-dev1` SD trial `47350469275`):** `/mnt/ext/bin/tc100-fetch` (`29,836` B)
  tested directly against `https://api.github.com/zen` with verified TLS CA bundle (`-s --max-time 8 -w " http=%{http_code}\n"`):
  returned `200` (`Accessible for all.`), zero fallback logged in `/tmp/logs/tc100-fetch.log`; `/mnt/bin/curl` wrapper
  also passed HTTPS `302` to `.11`, `UPDATE_CHECK=1 sh /mnt/scripts/update-check.sh` and
  `sh /mnt/scripts/time-fallback.sh once` ran with `tc100-fetch.log` empty (`clean_no_fallback`). (Notify/Telegram/config-exchange/WHEP steps remain open.)
- **2026-12-07, branch `DEV` (3.5.0, `[mbedtls4]` step 5, owner's decision):** `curl`, `libcurl` and `FETCH_CURL` are
  removed: `/mnt/bin/curl` runs `tc100-fetch` only, and what it does not implement now fails with exit code 2 (logged
  once in `/tmp/logs/tc100-fetch.log`) instead of running curl. The switch above no longer exists on `DEV`; the open
  steps 1, 2, 5, 6 are run with `tc100-fetch` in `MBEDTLS4-FETCH`. Callers checked: every shipped `curl` call uses
  options `tc100-fetch` implements; `bin/telegram` (`-F`, `--data-urlencode`) is fixed on `main` (`[telegram-fetch]`);
  the legacy `mqtt://` stream subscription of `mqtt-bridge.sh` (`MQTT_PERSISTENT_SUBSCRIBE=0` with
  `MQTT_STREAM_ENABLE=1`) falls back to the forged one-shot polling; the RTSP `DESCRIBE` of `action.cgi` already used `nc`.

### WEB-1204 Multi-View in English, labelled fields, streams on a click, `fr.js` pruned (`[web-1204]`, AU-47, branch `main`) — `to test` (a browser; no flash write)
- **What:** `www/multiview.html` is written in English (the French comes from `www/i18n/fr.js`); its 8 address/name
  fields, the 3 fields of *Push to Remote Camera* (`backup.html`) and `lat_host` (`diagnostics.html`) have an
  `aria-label`; Multi-View starts no live stream when it opens (*Start all videos* button, or *Smooth video* per tile);
  195 entries of `fr.js` that nothing used are removed (`src/webui/i18n-strings.py --unused`). Off switch: none (web
  pages only; revert the commit).
- **Test:** install the web pages (SD or update package), then in a browser, once with the page language EN and once
  FR (FR/EN button at the top): open Multi-View, Configure the cameras (one or two other cameras), Save; Start all
  videos; Stop one tile; open Backup and Diagnostics → Latency. In FR also walk through Settings, Status, Logs and
  Backup and look for English left on screen (a removed entry that was still in use).
- **Pass:** EN shows no French on Multi-View and FR no English (titles, buttons, tags "En attente"/"Connectée",
  placeholders, the error alerts); opening Multi-View shows still pictures only, the streams start on the click;
  a screen reader (or the browser's accessibility tree) names every field; no English text appeared in FR on the
  other pages.
- **2026-12-05 (IPCAM2 / `.11`, `main` `b1513fcb` flash, automated HTTPS check):** `multiview.html` (`200`) serves EN
  with `"Start all videos"` and `8` `aria-label`s; `backup.html` (`200`) has `3` `aria-label`s; `diagnostics.html`
  (`200`) has `lat_host` with `aria-label`. (Visual EN/FR browser walk-through remains with owner.)

### CFGLOCK-1204 One lock per settings file; the editor refuses a stale save (`[cfglock-1204]`, AU-18, branch `main`) — `to test` (one camera, web page + MQTT + ssh; no flash write)
- **What:** `scripts/cfg-lock.sh` (new, sourced by `common_functions.sh`): `cfg_lock FILE` / `cfg_unlock FILE`, an
  atomic `mkdir /tmp/cfglock.<basename>` holding `pid` and the uptime `ts`; taken over at once when the pid is gone or
  still without pid after the wait, a live pid only when the lock is older than 120 s (`CFG_LOCK_MAX_S`; hold times
  are milliseconds); a writer waits at most 5 s (`CFG_LOCK_WAIT`), then writes nothing and reports the error (never
  writes without the lock). Taken by `rewrite_config` (so the MQTT bridge, `presence-mode.sh`, the privacy switch...),
  the wizard's `set_conf`, `presence-mode.sh` save (copy + rewrites + rename of `presence.conf`, no sync inside:
  `CFG_NO_SYNC=1`), `configeditor.cgi` (its private `/tmp/configeditor-<file>.lock` is gone) and `rwconf w` (same
  directory and rules in C). Released before the `sync` and before any service restart. A refused write reaches the
  user: the web actions answer `CONFIG_WRITE_FAILED` before anything restarts (`rewrite_config` through
  `CFG_REFUSED_HOOK` in `action.cgi`, every `rwconf w` of `scripts/action.d` with `|| config_write_failed`; the factory
  reset keeps going), the MQTT bridge publishes `failed` instead of `applied`, `controlscripts/privacy` and
  `recording` exit 1 when their setting was not saved. The editor's read gives `rev` (md5 of the file, `none` for the
  template); the page sends it with the save, which is refused (`"code":"stale"`, "the file changed since it was
  loaded, reload it") when the file changed since. An old page sends no rev: no check. Host tests:
  `tests/test_cfglock_1204.py` (12 concurrent writers lose nothing, rwconf and `rewrite_config` mixed, stale locks
  taken over, a presence save and a waiting writer both kept, the editor refuses a stale save, the action error and
  the MQTT `failed`).
- **Races left (rare, need a writer that died holding the lock):** three writers at a stale lock at once can overlap
  once (the put-back of a lock moved aside by mistake fails); a holder's pid write can land while a waiter moves its
  pid-less lock aside. Both heal within one 5 s wait; at worst one change is lost, as before (`scripts/cfg-lock.sh`
  header).
- **Switch:** none (a lock that cannot be taken refuses one write; `rm -rf /tmp/cfglock.*` clears a stuck one, which
  the takeover rules make unnecessary). Way back: the previous `scripts/` and `www/` files.
- **Test:** (1) the configuration editor page: open `boot.conf`, change a comment line, do not save.
  From MQTT (or ssh: `sh -c '. /mnt/scripts/common_functions.sh; rewrite_config /mnt/config/boot.conf
  SYSLOG_ENABLE 1'`) change another setting of `boot.conf`; then press Save in the editor: it must answer "The file
  changed since it was loaded..." and `boot.conf` keeps the MQTT change. Reload, edit, Save: saved, both changes there.
  (2) In the web page change a stream setting (Video page, writes `rtspserver.conf` through `rwconf`) while an MQTT
  command changes another setting of the same file (e.g. motion sensitivity); both values are in
  `/mnt/config/rtspserver.conf` afterwards. (3) `ls /tmp/cfglock.*` after each step: nothing left. (4) `logread` /
  `/tmp/logs`: no "is being written by another process" line in normal use. (5) Refused write, by hand over ssh:
  `mkdir /tmp/cfglock.rtspserver.conf; sh -c 'echo $$ > /tmp/cfglock.rtspserver.conf/pid; sleep 30' &` (a live
  holder), then change the flip in the web page: after ~5 s it answers "Settings write failed (busy...)", and an MQTT `flip` command gives
  `command/result` `failed`; `rm -rf /tmp/cfglock.rtspserver.conf` and retry: both work.
- **Pass:** no lost change in (1) and (2), the stale save refused with the message, no lock left, the web pages and MQTT
  answer as before (no added delay a person notices).
- **2026-12-05 (IPCAM2 / `.11`, `main` `b1513fcb` flash): PASS (steps 1, 3, 5).** Stale save on `boot.conf` via
  `configeditor.cgi?cmd=save` refused with `{"ok":false,"error":"The file changed since it was loaded, reload it; nothing was saved","code":"stale"}`;
  live `/tmp/cfglock.rtspserver.conf` holder caused `action.cgi?cmd=image-flip` to wait `6.29 s` and answer
  `Settings write failed (busy or SD card error); nothing restarted, retry.`; zero `/tmp/cfglock.*` leftover.

### CGI-1203 Shell CGI fixes of the audit of 2026-12-03 (`[cgi-1203]`, branch `main`) — `to test` (one camera, web page + ssh; no flash write)
- **What:**
  - `update.cgi`: without an SD card, an upload that stopped the services for room (`/tmp/update66.stopped`) and is
    then refused (incomplete, not a package, bad signature, not enough memory) restarts the camera
    (`"restarting":true`, the page waits and reloads); a discard does the same (as before); a staged package not
    installed within 15 min (`UPDATE66_IDLE_S`, 900) restarts it too (`"idle_restart":900`). The restart takes the
    install lock first: never during an install, never after a failed one (`/tmp/update66.failed`). Nothing is written
    to the flash by any of these paths.
  - `configeditor.cgi`: a save goes through `tc_validate_candidate` (the import validator); secret files keep 600 / 640
    (`secret_file_attrs`); the read escapes tab, CR and every control byte.
  - `wizard.cgi`: `set_conf` keeps the mode of `mqtt.conf` / `telegram.conf`; MQTT host, port and user take the first
    line only.
  - `action.cgi`: `set_http_password` = `set_all_password` (no password in the reply, no second URL decode).
  - `whep.cgi`: an offer without `Content-Type: application/sdp` gets 415 and does not start the daemon.
  - `func.cgi` `json_escape`: control bytes as `\u00XX`; `showlog` 2 (dmesg) and 3 (video log) HTML-escaped.
- **Switch:** none (fixes). Way back: the previous `www/` and `scripts/` from the installed release.
- **Test:**
  1. Without a card (free memory short, so the upload stops the services: `ls /tmp/update66.stopped` after it), upload
     a file that is not a package (any `.tar` or a truncated update tar): the page says the package is rejected and
     the camera restarts; it comes back with video and recording. The reboot history (`/mnt/config/log`) shows
     `package refused`.
  2. Same, with a valid signed package, then leave the page without installing: about 15 min later the camera
     restarts by itself (`not installed within 15 min` in the reboot history). With a card: no stop, no restart.
  3. Config editor: save `onvif.conf` with `ONVIF_PORT=99999` and `notify.conf` with an unterminated quote: both refused
     with `Invalid configuration syntax or value (...)`, file unchanged. Save `mqtt.conf` unchanged but one comment
     added: `ls -l /mnt/config/mqtt.conf` shows `-rw-------`.
  4. Settings -> System -> password change still works (web, RTSP, ONVIF login with the new password); the reply holds
     no password.
  5. Live view: WebRTC still starts (console, `tc100-whep` running). `curl -u root:... -X POST -H 'X-CSRF-Token: x'
     --data 'v=0' http://CAM/cgi-bin/whep.cgi` answers 415.
  6. Logs page: dmesg and the video log display as before.
- **Pass:** 1-6, and no other change of behaviour in the web pages.
- **2026-12-05 (IPCAM2 / `.11`, `main` `b1513fcb` flash): PASS (steps 3, 5).** `whep.cgi` POST without
  `Content-Type: application/sdp` returned `415 Content-Type must be application/sdp`; `configeditor.cgi` rejected
  `onvif.conf` (`ONVIF_PORT=99999`) and `notify.conf` (unterminated quote) with `Invalid configuration syntax or value (...)`
  preserving originals; saving & restoring `mqtt.conf` kept `-rw-------` (`0600`). (Steps 1–2 `update.cgi` without SD
  card / 15-min idle restart remain open.)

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
  (`docs/linux-port/issue-18-reply-2026-12-02.md`, the owner posts it), asking for `STATUS.txt`, the `env` lines and
  `backup/` before any flash install; the anyka8 flash install stays untested.
- **Pass:** all of the above; `tests/test_envtool.py` green.

### UP32-FUZZ onvifd duration overflow fix, httpfront rebuilt (`[up-fuzz]`) — `to test` (SD, short)
- **What / notes:** [upgrade-3.2/fuzz.md](upgrade-3.2/fuzz.md): 13 libFuzzer targets in CI; one bug found and fixed
  (`dur_s()` in `src/onvifd/onvifd.c`: `PT999999H` wrapped to a negative duration).
- **Switch:** none (a bound check in the parser; the fuzzing itself runs only in CI, never on the camera).
- **Test:** fuzz.md "Camera test": ONVIF discovery, profiles, stream, a motion subscription (Create, Pull, Renew); the web
  UI opens as before.
- **Pass:** each of these answers as on 3.0.2 (same profiles, stream plays, the subscription renews), no daemon restart
  in `/tmp/logs/onvif.log`.

### UP32-ONBOARD The SD package must be plug and play for a new user (owner's request of 2026-11-28) — `to test` (the 3.2.2 SD package; the trials of HW-ANYKA8 exercise it)
- **Why:** on the SD trial of 28/11 the owner, who knows the camera, still needed several hand steps a new user would not
  find. The SD path must work out of the card, then the same on the flash (UP32-SD-ESSAI rule: SD and flash).
- **Done in `3.2.0-rc4` (`[up32-rc4]`):**
  1. Shipped `wifi.txt` template (`v3/install/wifi.txt.dist`, excluded from `stack.sqfs` in `v3/build-stack.sh`) and
     `ESSAI.txt.example` at the root of the SD zip (`v3/build-release.sh`); `scripts/wifi-txt.sh` silently returns `1`
     when untouched (empty `SSID` and `PASSWORD`) without creating `wifi-invalid.txt`.
  2. `SD_FLASH_WIFI=1` in `config/boot.conf.dist` + `v3/S39tc100-linux66`: in SD trial mode on an existing 3.0.x camera
     without card Wi-Fi config, extracts `cfga`/`cfgb` read-only at boot via `initrd-rescue settings` for
     `wpa_supplicant.conf` (`wifi.txt` / card `wpa_supplicant.conf` always wins; `SD_FLASH_WIFI=0` turns it off).
  3. SD SSH host key persistence (`v3/S50dropbear-linux66`, `v3/S39tc100-linux66 stop`, `scripts/web-guard.sh` `wg_hk_sd`):
     restores `$CFG/dropbear_ed25519_host_key` at boot and persists the generated key to `config/` (`0600`) in SD mode.
  4. Updated `v3/install/README-SD.txt` and `v3/install/LISEZ-MOI.txt` (`tc100-3/ADRESSE.txt`, SD default `pass` vs
     flash password in trial mode, `ESSAI.txt.example`, safe card eject).
  5. Earlier in rc4: `[up32-sd-vendor]` (flash `vendor` read-only mount for `isp.conf`) and `[wifi-rescue-gw]` (`_wr_gw`
     fix preventing 15-min rescue AP dropouts).
- **Check (SD, then flash):** a blank card, the zip copied as is plus only the user's Wi-Fi name and password typed in
  the shipped `wifi.txt` (or blank `wifi.txt` on a camera already in 3.0.x flash via `SD_FLASH_WIFI=1`): the camera joins
  the LAN, `tc100-3/ADRESSE.txt` gives its address, the web page asks for `root` / `pass` (SD) and shows the video, no
  rescue access point while the Wi-Fi works, the same ssh host key after a reboot.
- **Pass:** the check above without any other hand step.

### WIFI-RESCUE-GW The rescue access point no longer takes `wlan0` on a working Wi-Fi (`[wifi-rescue-gw]`, from UP32-SD-ESSAI) — `to test` (one camera with `WIFI_RESCUE=1`)
- **What:** `scripts/wifi-rescue.sh` `_wr_gw()`. With one `wlan0` for the station and the access point (rtl8xxxu on
  6.6), the filter meant to skip the access point's route dropped the station's default route too: the watcher saw no
  gateway, raised its rescue access point 10 min after each boot and took the camera off the LAN for ~15 min every
  ~26 min (SD trial of 28/11; the same bug on any camera with `WIFI_RESCUE=1`). Fixed in every build since 3.2.0-rc4.
  Early pass on the SD trial (28/11, ~48 min with the fixed script: no rescue access point, no `net-guard` line; the
  details are in the archived UP32-SD-ESSAI entry). Not exercised on the flash: IPCAM1's settings have `WIFI_RESCUE=0`.
- **Switch:** `WIFI_RESCUE=0` in `boot.conf` (the watcher off, as before).
- **Test:** on a camera with the rescue on (Services, or `WIFI_RESCUE=1`), more than 60 min on a working Wi-Fi:
  `cat /tmp/wifi-rescue/state` reads `ap=0 link_bad_s=0` and `link_good_s` of 3600 or more; no `access point ... up`
  and no `gateway unreachable` line in `important.log`. Then the owner switches the Wi-Fi access point off: the rescue
  access point comes up after 10 min, and the camera is back on the LAN once the Wi-Fi returns.
- **Pass:** both parts.
- **2026-11-30 (IPCAM1, `3.2.1` flash): part 1 passed.** `WIFI_RESCUE=1` from 10:12 to 11:21 UTC on a working Wi-Fi: `/tmp/wifi-rescue/state` `ap=0 link_bad_s=0 link_good_s=4110` (68 min); no `access point ... up` and no `gateway unreachable` line in `important.log` in that window (the last ones are from 29/11 02:01, before). Then `WIFI_RESCUE=0` again (the owner's setting) and the watcher stopped; `boot.conf` md5 back to the value before the test. Part 2 (a real cut of the Wi-Fi access point): not run by the tester; the owner reports on 30/11 that the rescue works, from what he sees in Home Assistant.

### WIFI-RESCUE-F2 — the rescue access point on `wpa_supplicant` instead of `hostapd` (`[flash-f2]`, branch `DEV`) — to test (SD card, one camera)

- **What:** item F2 (flash budget). `scripts/wifi-rescue.sh` starts the access point with the `wpa_supplicant` of the
  initramfs in access point mode (`mode=2`, nl80211; Buildroot `BR2_PACKAGE_WPA_SUPPLICANT_AP_SUPPORT=y`), with the
  same SSID, password, channel, country, WPA2-PSK/CCMP and 4 stations as before; `wpa_cli -p /tmp/wifi-rescue/ctrl
  status` must read `mode=AP` and `wpa_state=COMPLETED` within 8 s, otherwise it is stopped (its exit awaited up to
  3 s) and `hostapd` starts as before (both are still in the image); `wpa_cli` is taken from PATH or
  `/mnt/ext/bin` (DEV audit of 01/12). The pid stays in `/tmp/wifi-rescue/hostapd.pid` (read by `net-guard.sh`,
  `wifi-try.sh`, `wifi-apply`); `/tmp/wifi-rescue/ap.tool` names the program. When this passes on both cameras the
  next release removes `hostapd` from the stack image (-245 KB). Cost to measure: the size of `wpa_supplicant` in the
  initramfs (RAM) with `CONFIG_AP`.
- **Switch:** `WIFI_RESCUE_HOSTAPD=1` in `boot.conf` (hostapd only, as before).
- **Test (SD card: kernel, initramfs and stack of the `[flash-f2]` run):**
  1. `wpa_supplicant -v` runs; Services → rescue access point on; hold the reset button 3-7 s (or
     `sh /mnt/scripts/wifi-rescue.sh start-ap test`).
  2. `cat /tmp/wifi-rescue/ap.tool` = `wpa_supplicant`; `important.log`: `access point TC100-xxxx up on channel N with
     wpa_supplicant`.
  3. A phone joins `TC100-xxxx` with the rescue password, gets a 10.42.0.x address, opens http://10.42.0.1, logs in,
     changes nothing; a second device joins too. `iw dev wlan0 station dump` lists both.
  4. `sh /mnt/scripts/wifi-rescue.sh stop-ap`: the station is back on the home Wi-Fi (web reachable on the LAN) within
     a minute; `pidof wpa_supplicant` = one process (the station's).
  5. Real case: the owner switches the home access point off for 15 min; the rescue access point comes up after
     `WIFI_RESCUE_AFTER_MIN`; switch it back on; the camera returns to the LAN.
  6. Control: `WIFI_RESCUE_HOSTAPD=1`, step 1-2 again: `ap.tool` = `hostapd`.
- **Pass:** steps 2-5 with `wpa_supplicant`, no `did not bring the access point up` line, no kernel warning
  (`dmesg`), the station Wi-Fi unchanged after each stop.
- **2026-12-05 (IPCAM1 / `.24`, `DEV` `3.3.0-dev1` SD trial `47350469275`): PASS (steps 1, 2, 4).**
  `WR_BOOT_CONF=/tmp/f2-boot.conf sh /mnt/scripts/wifi-rescue.sh start-ap test` (`rc=0`) brought up the rescue AP with
  `ap.tool=wpa_supplicant` (`wpa_cli status`: `freq=2437`, `ssid=TC100-ABCD`, `mode=AP`, `wpa_state=COMPLETED`;
  `udhcpd` started; log: `access point TC100-ABCD up on channel 6 with wpa_supplicant (test), web at http://10.42.0.1`);
  after 12 s, `stop-ap` (`rc=0`) cleanly returned `.24` to home Wi-Fi with one station `wpa_supplicant` pid,
  `rtsp-h26x` `HEALTHY`, `0` oops. (Steps 3 phone client association & 5 home AP cut remain with owner.)

### UP32-SBOM SBOM and CVE report in every build (`[up-sbom]`) — `CI only` (nothing on the camera)
- **What / notes:** [upgrade-3.2/sbom.md](upgrade-3.2/sbom.md). `sbom.cdx.json`, `sbom.md`, `cve-report.md/.json` in the
  `tc100-3-release` artifact; the CVE step is non-blocking, its NVD data cached per ISO week.
- **Check (owner, GitHub):** open `cve-report.md` of the latest `main` run (the `upgrade-3.2` branch is retired) and read the kernel line and the
  Buildroot package findings.
- **Switch:** none on the camera (build step only; the CVE step never fails the build, the SBOM step only warns).
- **Pass:** both files present in the artifact, the kernel listed as 6.6.163, no unexplained critical finding.

## Audit of 2026-12-03 (`[fix-1203]`): script, supervisor and RTSP server fixes (branch `main`)

The items are AU-xx of `docs/linux-port/a-faire-implementeur.md` on `DEV` ("Audit détaillé du 2026-12-03").

### AU05-NIGHT720 `NIGHT_720P=1` gives a 720p main stream at night (`[fix-1203]`, AU-05) — `to test`
- **What:** `v3/linux66-sd/rtsp-launch.sh`: `dnc()` (reads `daynight.conf`) was defined after its first use, the
  `NIGHT_720P` test; in ash the call failed and the test was always false, so the server restarted at each day / night
  switch but stayed in 1080p. The definition now comes first. Host test: `tests/test_rtsp_launch_run.py` runs the
  whole launcher in a sandbox.
- **Switch:** `NIGHT_720P=0` in `daynight.conf` (Settings -> Day / night; the default), the 1080p of before.
- **Test:** `NIGHT_720P=1`; at the next switch to night, `tc100_rtsp` is restarted and `/tmp/logs/tc100_rtsp.log` has
  `free encoder: H.265 1280x720` (VLC of the main stream reads 1280x720); back to day, 1920x1080 again.
- **Pass:** 720p at night, the configured size by day, no other change.

### AU14-ALARM One alarm-tone event per alarm, with its own notification cooldown (`[fix-1203]`, AU-14) — `to test`
- **What:** sound detection with `ALARM_DETECT=1` (`src/supervisord/supervisord.c` `sound_iteration`, the shell
  fallback `controlscripts/sound-detection`): during a long loud sound the alarm branch re-ran every turn (every
  `INTERVAL` s): `alarm/state ON` by a synchronous `mqtt-bridge.sh publish` and a `notify.sh`. Now only the off -> on
  change does that; further loud turns only move the end time (`ALARM_HOLD_SECONDS` after the last loud turn). The
  alarm notification is `notify.sh sound MSG "" DB alarm`: its 15 s cooldown is its own (`/tmp/.notify_sound_alarm.last`),
  so the sound notification sent 2 s before no longer hides it; the event filter (`NOTIFY_EVENTS` "sound") and the
  titles are unchanged. Host tests: `tests/test_supervisord.py` (C and shell parity, `test_long_alarm_tone_...`),
  `tests/test_notify_burst.py`.
- **Switch:** `ALARM_DETECT=0` in `sound_detection.conf` (the default); no switch for the old repetition.
- **Test:** sound detection on with `ALARM_DETECT=1`, MQTT and one notification channel (Ntfy) on; play a continuous
  loud tone for 30 s near the camera. MQTT (`mosquitto_sub -t '<root>/alarm/state' -v`): one `ON`, then one `OFF`
  `ALARM_HOLD_SECONDS` after the tone stops; Ntfy: the "Sound alert" and the "Alarm sound pattern detected" message,
  once each. `ps` during the tone: no `mqtt-bridge.sh publish alarm/state` every 2 s.
- **Pass:** one ON / one OFF per tone, both notifications received, nothing repeated during the tone.

### AU21-MQTT-OFF No MQTT work at boot or per event when MQTT is off (`[fix-1203]`, AU-21 MQTT part, AU-22) — `to test`
- **What:** (AU-21) step 10 of `v3/autorun-linux66.sh` starts `controlscripts/mqtt-bridge` only when `svc_on
  mqtt-bridge` (`mqtt.conf MQTT_ENABLE`, default 0); and `mqtt-bridge start` stops waiting for the pid file of
  `tc100-mqttd` as soon as the started process has exited (it waited 30 x 0.1 s, ~3 s of the boot with MQTT off).
  (AU-22) `scripts/mqtt-bridge.sh publish` (motion, sound, day / night, tamper, restart events) and the other modes
  that leave when MQTT is off (`snapshot-event`, `discovery`, `startup`, `health-cycle`, `run`) look at `MQTT_ENABLE`
  before the broker search (up to four `ping` and their DNS queries per event). With MQTT on nothing changes.
  Host tests: `tests/test_fix_1203.py`, `tests/test_audit_fixes.py` (`MqttBridgeControlStopsTheDaemon`).
- **Switch:** none (MQTT on behaves as before; turning MQTT on in Settings -> MQTT starts the bridge at once, as
  before, and at every boot after).
- **Test:** (1) MQTT off (the default): in `/tmp/boot-trace.txt` the gap from `step_10` to `step_11` is well under
  a second (it was ~3 s); `ps` shows no `tc100-mqttd`; walk in front of the camera with motion detection on:
  no `ping` process and no DNS query for `homeassistant` from the camera (router log or `tcpdump` port 53 on the
  LAN). (2) MQTT on, `MQTT_BRIDGE_IMPL=c`: after a reboot `tc100-mqttd` runs, `/var/run/mqtt-bridge.pid` holds its
  pid, Home Assistant sees the camera online, a motion event arrives as before. (3) Settings -> MQTT, Enabled off
  then on: the bridge stops, then starts.
- **Pass:** the three parts.

### RTSP-1204 Small gains of `tc100_rtsp` (`[rtsp-1204]`, AU-25 safe part, AU-26 a/c/d/e/f, AU-40 tool, branch `main`) — `to test` (one camera, VLC + ssh; no flash write)
- **What:** (1) AU-25: the AWB hold after a gain change (2 s) returns before the sampling loop: no 8100 reads of
  uncached capture memory for a sample that was thrown away (grid and AWB maths unchanged; the luma reference restarts
  after the hold). (2) AU-26 a: the recording ring (`REC_RING_KB`, 1 MiB) goes back to the kernel (`madvise`) when the
  recording has been off for 60 s and the ring is empty; the next recording uses it again (log: `rec: off for 60 s,
  queue empty: ... KB of queue memory released`). (3) AU-26 c: audio over TCP is queued per 20 ms packet and sent once
  per microphone read instead of one `send()` per packet (UDP unchanged). (4) AU-26 d: the stored VPS/SPS/PPS go
  before an IDR only when the IDR does not carry them; the free encoder puts them in every IDR, so each IDR carried
  them twice. (5) AU-26 e: `libakuio` reads the clock before each encoder wait only with `AKUIO_IRQDBG`; one clock read
  for the timeouts of all the clients per loop. (6) AU-26 f: an interleaved `$` frame larger than 4095 bytes is
  skipped (log: `interleaved frame of N bytes ... discarded`) instead of ending the client as "peer closed".
  (7) AU-40: `v3/dev/try-rtsp.sh` takes the musl build and starts it with the running server's environment.
  Not done: the 400 ms rescans of the Listen and live-view FIFO folders (they are how a new listener is found).
  Host tests: `tests/test_tc100rtsp.py` (`Sources` AWB harness, `Recorder.test_idle_ring_released_and_reused`,
  `AudioTrack.test_tcp_audio_is_flushed_once_per_pump_in_order`, `RtpPath.test_an_idr_that_carries_its_parameter_sets_gets_no_second_copy`,
  `InterleavedFrame.test_an_interleaved_frame_larger_than_the_buffer_is_skipped`, `Util`).
- **Switch:** none; the previous `tc100_rtsp` (or `try-rtsp.sh` with the old binary) is the way back.
- **Test:** with `v3/dev/try-rtsp.sh CAMERA src/tc100rtsp/tc100_rtsp-musl` (CI artifact of `[rtsp-1204]`), or the
  binary in place and `controlscripts/rtsp-h26x restart`:
  1. CPU: `scripts/cpu-profile.sh 60` and the `STAT` lines, old build then this one, same scene, one RTSP client in
     VLC over TCP with audio (`rtsp://<ip>/video0`, Tools > Preferences > Input/Codecs > RTP over RTSP (TCP)).
  2. Audio over TCP: VLC plays sound without gaps or drift for 10 min; `ffprobe -rtsp_transport tcp` shows the
     `pcm_alaw` track; the stream starts with a picture (the first IDR decodes: parameter sets present), H.264 and
     H.265 (`-c`), main and `/video1`.
  3. Recording memory: start a recording (`REC_LOCAL=1`, `REC_WHEN=always`, card in) for 2 min, stop it, note PSS and
     RSS of `tc100_rtsp` (`awk '/^(Pss|Rss):/' /proc/$(pidof tc100_rtsp)/smaps_rollup`) right away and 70 s later;
     `grep 'queue memory released' /tmp/logs/tc100_rtsp.log`; start a recording again: a new file plays.
  4. AWB: the day picture keeps its colour balance as before (the `AWB` lines with `RTSP_DEBUG=1`, no pumping).
- **Pass:** CPU of `tc100_rtsp` equal or lower than the old build (expect about 1 % less with audio over TCP);
  sound in VLC over TCP as before; first picture at once on H.264 and H.265; RSS about 1 MB lower 70 s after the
  recording stopped, the log line present, the next recording fine; AWB unchanged; no new `closed` reasons in the log.
- **2026-12-05 (IPCAM2 / `.11`, `main` `b1513fcb` flash, runtime check):** `tc100_rtsp` `HEALTHY`, 2 clients,
  `cap 123 / enc 123`, `0` drops / `pic_fail`, `Pss 567 kB / Rss 1148 kB`, `cpu-profile.sh 30` clean. (10-min VLC TCP
  audio & SD recording 60 s ring release remain open.)

### AU09-RTSP-DEFAULTS The nine validated `tc100_rtsp` switches are the defaults of the C (`[fix-1203]`, AU-09) — `to test`
- **What:** `RTSP_ALSA_DIRECT`, `RTSP_AUDIO_HPF`, `RTSP_AUDIO_AGC`, `RTSP_AUDIO_DUCK`, `RTSP_ABR`, `RTSP_MD_ENC`,
  `RTSP_REC_AAC`, `RTSP_NIGHTSTYLE` and `RTSP_LOWLIGHT_FPS` were on only because `rtsp-launch.sh` exported them as 1
  (the C took only `1`, its comments said "off by default"); a start by hand or by `v3/dev/try-rtsp.sh` ran without
  them. `src/tc100rtsp/tc100_rtsp.c` now takes each as on unless its value starts with `0`; `rtsp-launch.sh` exports
  nothing for them, except `RTSP_NIGHTSTYLE=0` / `RTSP_LOWLIGHT_FPS=0` when `daynight.conf` has `NIGHT_STYLE=0` /
  `LOWLIGHT_FPS=0`; `rtsp.env` (read after) still turns each off with `=0`. Same result with the shipped launcher and
  settings. Host tests: `tests/test_rtsp_launch_run.py` (the launcher run for real), `tests/test_rc28_defaults.py`,
  `tests/test_tc100rtsp.py`.
- **Switch:** `=0` in `/mnt/config/rtsp.env` for each, as before. A value other than `0...` now means on (`RTSP_ABR=off`
  or an empty `RTSP_ABR=` used to mean off: use `0`).
- **Test:** after the update, `cat /proc/$(pidof tc100_rtsp)/environ | tr '\0' '\n' | grep RTSP_` shows none of the
  nine (with no `rtsp.env`); the log has the same start lines as before: `audio: processing: high-pass on, gate and
  level on, muted while the speaker plays on`, `motion from the encoder frame sizes: on`, `low light: 10 fps ...`,
  no `arecord` process, a new SD recording plays its sound in the browser (AAC), at night `ISP: night parameter set`.
  Then `NIGHT_STYLE=0` in Settings -> Day / night: at the next switch no `night parameter set` line. Then
  `RTSP_ABR=0` in `rtsp.env` and a restart: no ABR step in the log when a client lags.
- **Pass:** the same behaviour as 3.2.x with the shipped settings, each switch still turns its feature off.
- **2026-12-05 (IPCAM2 / `.11`, `main` `b1513fcb` flash): PASS (defaults check).** None of the 8 removed launcher exports
  appeared in `/proc/$(pidof tc100_rtsp)/environ` (only `RTSP_ALSA_DIRECT=1` from `rtsp.env`); `tc100_rtsp.log` confirmed
  `audio: processing: high-pass on, gate and level on, muted while the speaker plays on`,
  `motion from the encoder frame sizes: on`, `low light: 10 fps ...`, and no `arecord` process.

### BOOT-1204 Boot and script cleanups (`[boot-1204]`, AU-21 rest, AU-27, AU-44, AU-49, AU-19 a, branch `main`) — `to test` (one camera from the flash, one SD trial if possible; no flash write by the test)
- **What:** `v3/autorun-linux66.sh`: (AU-21) `PRIVACY_SCREEN` and `IRCUT_REASSERT_MIN` come from the `BC_*` values
  of the one boot.conf parse (no `grep` / `sed | tail` any more), and `svc_on` (`scripts/service-switch.sh`) takes the
  boot.conf keys (`SYSLOG_ENABLE`, `MEM_GUARD_ENABLE`, `WIFI_RESCUE`, `HTTPS`) from them during the boot (`SW_BC=1`,
  autorun only; the CGIs still read the file); (AU-44) the vendor mount and the `isp.conf` choice are no longer done
  in step 4a: `rtsp-launch.sh` does them once, in the order autorun used (the card's `config/isp_f23_mipi_2lane.conf`
  before the files of `tc100test/`), and prints `rtsp-launch: ISP tuning: <file> (<n> bytes) -> ...`; (AU-49) the
  second `: > /tmp/linux66` is gone. `rtsp-launch.sh` (AU-27): no `isp-from-stock` flash scan in flash mode
  (`/tmp/flashmode`). `v3/build-stack.sh` (AU-49): `scripts/wifi-stall-watch.sh` (bench tool) left out of
  `stack.sqfs` (still in the SD package; `recette.sh` says SKIP for it on a flash camera). `v3/install/update66.sh`
  (AU-19 a): a failed update puts the reset button back only if it ran before (as `install66.sh` and
  `restore-stock.sh`). Not changed (see the commit): `WIFI_AMPDU_TX` / `VM_TUNE` reads (before boot.conf is final),
  the two `inventory.sh --quick` runs, the `sleep 0.2` spacing. Host tests: `tests/test_boot_1204.py`.
- **Switch:** none (same settings, same behaviour); the way back is the previous `stack`.
- **Test:** (1) before updating, save `/tmp/boot-trace.txt` of a normal boot; after the update and a reboot, compare
  it (`step_4a` -> `step_5`, `step_12b` -> `step_12b2`, the last line): the same or shorter. (2) `dmesg` / console:
  one `rtsp-launch: ISP tuning: /vendor/isp.conf (... bytes)` line on a flash camera, no `[tc100-v3] ISP tuning`
  line, a normal picture with the usual colours; `ls -l /lib/firmware/anyka/isp.conf` is the vendor file's size.
  (3) SD trial on a flash camera (`SD_FLASH_VENDOR=1`): `/vendor` is mounted read-only, the same ISP line.
  (4) Services: with `HTTPS=1` httpsd runs after the boot; with Wi-Fi rescue, syslog forward and memory guard on or
  off as set, `ps` shows the same as before; `PRIVACY_SCREEN=1` (privacy on, then reboot): the picture stays masked
  from the first frame; `IRCUT_REASSERT_MIN=15`: `housekeeper.sh job list` shows `ircut-reassert` every 900 s.
  (5) `ls /mnt/scripts/wifi-stall-watch.sh` on the flash camera: absent. (6) AU-19 a is not provoked on a camera:
  the path runs only when an update fails after the services were stopped, i.e. during the flash writes (the host
  test runs it); a normal web update still ends with the restart, and after it the reset button is on or off as
  set in Services.
- **Pass:** the six parts; the boot not slower.
- **2026-12-05 (IPCAM2 / `.11`, `main` `b1513fcb` flash): PASS (flash mode, steps 1, 2, 4, 5).** `boot-trace.txt`
  improved from `55.81 s` (`3.2.1`) to `50.78 s` (`step_12b -> 12b2` `7.70 s -> 2.00 s`); `/lib/firmware/anyka/isp.conf`
  = `69,548` B; `/mnt/scripts/wifi-stall-watch.sh` absent; `HTTPS=1` (`tc100-httpsd`), `tc100-onvifd`, `tc100-mqttd`,
  `tc100-supervisord` and `tc100_rtsp` all up; all `/mnt/config/` MD5s preserved across update; `dmesg` confirmed patch
  `0026` (`sensor reset pulsed` -> `sensor id 0xf23` -> `MIPI 2 lane(s), 768 Mbps`) with zero regression on TC100.
  (Step 3 SD trial `SD_FLASH_VENDOR=1` remains open.)
- **Known limit (review 2026-12-04):** a service switch (HTTPS, WHEP, syslog, memory guard, Wi-Fi rescue, local
  recording) saved from the web page in the few seconds between the web server start (step 6) and step 12b is applied
  at the next restart, not at this boot (step 12b uses the value parsed at the start). An empty or hand-edited value
  (`HTTPS="0" # off`) is read from the file as before.

## Acceptance of the 3.0.2 final (`[recette]`)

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
  Session 2 (owner at the camera): `--disruptive --wifi` on the .24 first, then on the .11. Shorter: `RECETTE_KILLS=10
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
    FAILs read against `recette.log`, and the defects of the bench: [recette-2026-11-26.md](recette-2026-11-26.md).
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
    - `IPCAM1` (`.24`): **`PASS 26 / FAIL 0 / SKIP 50`** (`720 s`), `config-unchanged PASS`.
    - `IPCAM2` (`.11`, `RECETTE_FORK_WINDOW=60`): **`PASS 26 / FAIL 0 / SKIP 50`** (`184 s`), `config-unchanged PASS`.
  - **2026-11-30 (`3.2.1` flash, `--disruptive --wifi`, `RECETTE_KILLS=10 RECETTE_WIFI_CYCLES=3`, no password and no MQTT: those checks SKIP):** IPCAM1 `PASS 30 / FAIL 2 / SKIP 44`, IPCAM2 `PASS 31 / FAIL 1 / SKIP 44`; `config-unchanged` PASS and `/mnt/config` md5 identical before and after on both, state restored. FAILs: `W1-PRIVFILL pp-privacy` on both (privacy halves the frame rate, a camera finding) and `AUDIT-1116-KERNEL stream-cycles` 19/20 on IPCAM1 only, not reproduced (20/20 in a second run). All `RESULT` lines: [recette-2026-11-30.md](recette-2026-11-30.md). Left: the run with the password and the MQTT host.

### SECRET-MODES The secret files of the settings folder are mode 600 (`[secmode]`, bench FAIL 1) — `testing` (steps 1-2 passed on both cameras on rc7 and on 3.2.1 (29/11) except the ONVIF login; steps 3-4 open)
- **What:** `user.pwd`, `rtspserver.conf` (USERPASSWORD), `mqtt.conf` (MQTT_PASSWORD), `wpa_supplicant.conf` (Wi-Fi key),
  `telegram.conf` (bot token) and `notify.conf` (upload user:password) are written back by a restore or an old in-place
  write with the mode they had there (644, or 755 under umask 022). New writes were already 600 (`all_password`). Now one
  list and one function, `scripts/secret-modes.sh` (`secret_modes_fix DIR`), run at three places: autorun at every boot
  (`/mnt/config` and `/mnt/sd/config`, after the `user.pwd.dist` copy, which now runs under `umask 077`), cfg-persist
  after a settings restore (after `restore_ssh`), and the settings import of the web page (after the commit). Only a
  `chmod 600`, with `2>/dev/null`: a missing file is skipped, a file already at 600 is not touched at all, a FAT card
  (no modes) is ignored. No slot write: cfg-persist compares the content of the files (md5) and the mtimes, never the
  modes, and a chmod changes neither, so the settings are not saved again because of this change. Readers all run as
  root: defence in depth, not a live hole. No change of save, signature or archive contents.
- **Revert:** none needed (a chmod back to 644 is the same as before); the previous build if something breaks.
- **Switch:** none (it is a chmod, not a behaviour: the files are read the same way).
- **Test:** after an update and a reboot (the owner's word, one camera first, then the other):
  1. `ls -l /mnt/config/user.pwd /mnt/config/rtspserver.conf /mnt/config/mqtt.conf /mnt/config/wpa_supplicant.conf`:
     all `-rw-------` (a file that does not exist on the camera is not listed: an absent `mqtt.conf` is fine).
  2. Web login with the password still works; ONVIF (`GetProfiles` with WS-Security) and RTSP with the user and the
     password still authenticate; MQTT still connects if it is enabled (`mqtt-bridge` log).
  3. Settings import from a backup (the Backup page), then `ls -l` again: still 600.
  4. `cfg-persist` does not save at every boot: `cat /tmp/cfg-persist.status` and `/tmp/cfg-persist.sig` times, or the
     `[cfg-persist]` lines of the boot log, show no save after the reboot when nothing was changed.
- **Pass:** 1 to 3 as described; 4 shows no new save; no service lost its credentials. Results go under this entry.
- **2026-11-29 (`.24` and `.11`, `3.2.1` flash, `PRIVDROP=1`):** `mqtt.conf`, `wpa_supplicant.conf`, `telegram.conf`, and `notify.conf` are `-rw-------` (`0600`); `user.pwd` and `rtspserver.conf` are `-rw-r----- root:tc100svc` (`0640`, group `1001`) as required by `PRIVDROP=1`; `B1-ONVIF pwd-file` passed in `recette.sh` on both cameras.
- **2026-11-26 / 27, rc7 on both cameras (tester readings at the end of this file):** step 1 passed (the six files
  `-rw-------` on IPCAM2; `.dist` and `.bak-*` copies stay 644); step 2: web login, MQTT and Frigate (RTSP) work on both
  (owner), ONVIF not read yet. Left: ONVIF `GetProfiles` with the password, step 3 (settings import, then `ls -l`),
  step 4 (`/tmp/cfg-persist.status` after a reboot with nothing changed).

## Audit of 2026-11-16 (`[audit-1116]`): fixes waiting for the camera

The findings and the reasons are in [audit-2026-11-16.md](audit-2026-11-16.md). Each fix was read by the reviewer agent
(no blocker left). They are in every build since 3.0.2 (kernel patches 0024 and 0025 too) and run on both cameras,
3.2.x from the flash since 28-29/11; what is left is the reading of each check. Closed entries: test-queue-archive.md.

### AUDIT-1116-KERNEL Kernel robustness fixes (patches 0001, 0005, 0006, 0007, 0008, 0014) — `to test`
- **What:** the encoder IRQ arm/mask is balanced in every path (no IRQ masked for good after a SIGTERM during a wait),
  `mmap` bounds cannot wrap, the delayed audio capture start cannot restart DMA after STOP (plus a NULL check in the L2
  callback), the I2C poll times out after 10 ms (plus the partial-word offset and per-message address), the OSD ioctl
  size checks cannot wrap, and the restart register is mapped at boot. After the Fable review: a refused OSD bitmap
  leaves the current OSD running (the update flag is cleared only after the size check) and `AK_ISP_SET_OSD` returns
  the refusal instead of 0.
- **Revert:** boot the previous CI kernel from the SD card (no switch, compiled in). Do not flash before it passes.
- **Test:**
  1. Boot and check `/proc/cmdline`. Check dmesg for oopses and I2C timeouts.
  2. Run 3 h of 1080p H.265 with audio (`-a 1`).
  3. Do 50 `kill -TERM` of `tc100_rtsp` while it streams, then restart it with the autorun arguments. Video must come
     back each time, and the encoder line of `/proc/interrupts` must keep counting.
  4. Do 200 fast audio client connect/disconnect cycles.
  5. Do 20 stream stop/start cycles.
  6. Bring Wi-Fi down and up 10 times while streaming.
  7. With `RTSP_ISPOSD=1`, check that the clock is drawn and keeps ticking for the whole 3 h run.
  8. Reboot 5 times from the web UI and by `reboot`.
- **Pass:** no oops or kernel error, the 3 h run is stable, the encoder IRQ is alive after every kill, and every reboot
  comes back.
- **2026-11-30 (`3.2.1` flash, bench):** `dmesg-errors`, `kill-loop` (10/10 on both, then 50/50 on IPCAM1), `irq` checks PASS; `stream-cycles` 19/20 FAIL on IPCAM1 (one start without a `STAT` line within 45 s; the bench does not say which cycle), 20/20 on IPCAM2 and 20/20 on IPCAM1 in the second run. After 103 starts of the boot on IPCAM1: every failure total `0`. [recette-2026-11-30.md](recette-2026-11-30.md).

### AUDIT-1116-USB Anyka USB host: unlink of the active URB, locked `endpoint_disable`, ep0 dispatch (`[usb0003]`, kernel patch 0024) — `to test` (the bench part only: steps that need the Mac + UART, unbind / bind, closed without a test (owner's decision 2026-11-27))
- **What:** `0024-usb-host-anyka-give-an-unlinked-active-URB-back-at-o.patch`, on top of 0003/0021/0022 (0013 dropped on 2026-12-07). The
  transfer paths (enqueue, interrupt handler, `done`) are not changed. **Shipped since v3.0.2-rc1** (3.2.1, 3.2.2, 3.2.3-rc1/rc2), on by default: both cameras run it from the flash. It was flashed
  without the SD-first step this entry asked for (found by the audit of 2026-12-03); the benches of 2026-11-28 and 2026-11-30
  ran on it. What is left is the camera check below, not a first run.
  1. `urb_dequeue`: the transfer in progress is stopped and its URB given back at once, whatever its age. Before, a
     packet started less than 20 ms earlier was left to the next interrupt of its endpoint. For a bulk IN packet that
     interrupt never comes when the adapter has nothing to send, and `usb_kill_urb()` slept for good. `rtl8xxxu_stop`
     (interface down) kills the receive URBs right after it has closed the receive filters, so this is the path of a
     hung `ifconfig wlan0 down`. For an IN transfer the request is withdrawn by a plain write of RXCSR1 and the FIFO
     is flushed only when it holds a packet (`flush_epx_rx_fifo`): a flush of an empty FIFO can corrupt its pointer,
     and this path now runs at every interface down (review of 2026-11-16).
  2. `urb_dequeue`: ep0 is finished by `finish_request_ep0()` (chosen on the endpoint number). Before, it almost always
     went through `finish_request_epx()` and `next_async_epx[-1]`, which is `next_async_ep0` by the layout of the
     structure: the same result, by luck.
  3. `endpoint_disable` runs under the controller lock, clears every pointer to the endpoint before it frees it, and
     enables the endpoint interrupt again after the flush. Before, the interrupt stayed masked until the next
     disconnect (the driver only enables it when it maps the FIFO), so the endpoint was dead after a driver unbind or a
     `usb_reset_device` without a disconnect.
  4. `endpoint_reset` (empty until now for these endpoints) clears the data toggle of a mapped, idle endpoint. usbcore
     calls it when the device starts again at DATA0 (`usb_reset_device`, set interface, clear halt); without it the
     first packet could be taken for a repeat and dropped. It is not done in `endpoint_disable`: an unbind keeps the
     toggles of the device (`usb_unbind_interface` re-enables the interface "without affecting the endpoint toggles").
     Nothing changes before the first transfer of an endpoint (not mapped yet).
- **Switch:** `echo 1 > /sys/module/otg_hs/parameters/unlink_wait_irq` (0644, read at each unlink, endpoint disable
  and endpoint reset; `otg_hs.unlink_wait_irq=1` on a test command line) restores the 20 ms rule and the unconditional
  FLUSHFIFO of point 1, leaves the interrupt masked in point 3 and the toggle alone in point 4. The lock of point 3 and the dispatch of point 2 have no switch. Revert = the previous CI
  kernel from the SD card.
- **Test** (SD kernel in RAM first, nothing in flash; **from the serial console**, the Wi-Fi is the only network):
  1. Boot, check `/proc/cmdline` (full initrd size). Wi-Fi associates as before, `dmesg` has no USB error, no
     `WARNING` (`otg-hs: ep... disabled with URBs queued` must never show).
     `cat /sys/module/otg_hs/parameters/unlink_wait_irq` prints `N`.
  2. 20 times, while an RTSP client is streaming (traffic makes the receive URB young): `ifconfig wlan0 down`, wait
     2 s, `ifconfig wlan0 up`, wait for the association. Each `down` must return within 1 s. Note the time of each.
     Then 10 cycles of `ip link set wlan0 down`, 2 s, `ip link set wlan0 up`, each followed, once associated, by a
     30 s ping of the camera from the LAN (no loss after the first second) and by opening the RTSP stream (picture
     within the usual delay): this is the check of the receive FIFO after the abort of point 1.
  3. 5 times `wpa_cli -i wlan0 reassociate` and 3 Wi-Fi restarts by the web UI (settings save).
  4. Endpoint disable (the Wi-Fi driver is built in, there is no `modprobe -r`): `ls /sys/bus/usb/drivers/rtl8xxxu/`
     gives the interface name (`1-1:1.0`); `echo -n 1-1:1.0 > /sys/bus/usb/drivers/rtl8xxxu/unbind`, then the same to
     `bind`, restart the Wi-Fi service, wait for the association. 5 times. For comparison only, once with
     `unlink_wait_irq=1`: by the reading of the code the Wi-Fi does not come back until a reboot (report what happens).
  5. 5 reboots (`reboot` and the web UI): each one ends (a hung unlink would block the shutdown) and comes back.
  6. 12 h soak: 1080p H.265 RTSP stream with audio, `wifi-stall-watch.sh 60` running. Compare `bulk_out_nak`,
     `bulk_in_oldest_ms`, `rx_urb_lost` / `rx_urb_alive` and the stall count with a night of the previous kernel.
- **Pass:** every `down` of step 2 returns (no process stuck in `usb_kill_urb`, no `task ... blocked for more than`
  in `dmesg`), the Wi-Fi comes back every time in steps 2 to 5, no oops, `WARNING` or soft lockup, and the 12 h soak
  shows no more stalls or lost receive URBs than the previous kernel. If the Wi-Fi does not come back: power cycle
  (flash firmware), write `unlink_wait_irq=1` at boot and repeat the failed step to tell points 1, 3 and 4 from the
  rest. Every ping and RTSP view of step 2 works.
- **Known and left as is:** after the unlink of the head URB the next URB of the same endpoint is started by the next
  enqueue or interrupt, not by the unlink (same as before for a packet older than 20 ms; the Wi-Fi driver and usbcore
  unlink from the tail). An interrupt of the stopped packet that was already pending is ignored, as before. The
  `BUG()` of the resume timer and the dead DMA code of patch 0003 are not touched.

### AUDIT-1116-VENCIRQ Encoder interrupt: no replay of a late interrupt at the next wait (`[venc-irq]`, kernel patch 0025) — `to test`
- **What:** `ak39_venc` disarms the encoder interrupt with `disable_irq_nosync()`, which was lazy (line left unmasked).
  An encoder interrupt that came with nobody waiting (after the 2 s timeout, after a signal during the wait, after
  the last close: the picture in progress still ends) was noted as pending by the IRQ core and, the controller of
  patch 0001 not marking its lines `IRQ_LEVEL`, replayed in software at the next `enable_irq()`: `AKUIO_WAIT_IRQ`
  returned 0 at once with nothing encoded, libakuio read an end status of 0 and reported result 0, and the free
  encoder took the stream buffer of a core that was still encoding. The likeliest way in is a `kill -TERM` of
  `tc100_rtsp` (it spends most of its time in that wait): the note survives the close and hits the first picture of
  the next process. Patch 0025 sets `IRQ_DISABLE_UNLAZY` on the line: disarmed = masked at the controller, nothing is
  noted. The line is a level (no latch, no acknowledge in the controller; the end status 0x8018 stays set until user
  space clears it), so an end that is still pending fires at the next unmask: no interrupt is lost. The `irq_armed`
  accounting of AUDIT-1116-KERNEL is unchanged (the patch only adds lines). **Shipped since v3.0.2-rc1** (3.2.1, 3.2.2, 3.2.3-rc1/rc2), on by default: both cameras run it from the flash. It was flashed
  without the SD-first step this entry asked for (found by the audit of 2026-12-03); the benches of 2026-11-28 and 2026-11-30
  ran on it. What is left is the camera check below, not a first run.
- **Switch:** `echo 0 > /sys/module/ak39_venc/parameters/irq_unlazy` (0644, read at every wait) restores the lazy
  disable; `echo 1` turns the fix back on (a note taken while it was 0 can still be replayed once). Or boot the
  previous CI kernel from the SD card. SD kernel first, do not flash before it passes; one kernel change at a time
  (not together with patch 0024 if a failure must be attributed).
- **Test:**
  1. Boot the SD kernel, check `/proc/cmdline` (full initrd size) and `cat /sys/module/ak39_venc/parameters/irq_unlazy`
     (`Y`). Note the encoder line: `grep venc /proc/interrupts`.
  2. 3 h of 1080p H.265 with audio (`-a 1`), a client connected. Every 30 min read `grep venc /proc/interrupts` and
     the last `STAT` line: the interrupt count must grow at the rate of the encoded pictures (`enc` + `sub_enc`, plus
     the JPEG snapshots taken), not faster (a replay adds an interrupt without a picture) and without 2 s holes.
     In the log: no `free encoder: ... picture failed` line; `enc_ms` stays at its usual value (a replayed wait gives
     a picture "encoded" in about 0 ms, a lost interrupt gives 2000 ms).
  3. 50 times, while a client plays the stream: `kill -TERM` of `tc100_rtsp`, then restart with the arguments of
     `v3/autorun-linux66.sh`. After each restart: the video comes back, the first picture decodes (`ffprobe` or VLC
     without a grey / broken first GOP), the log has no `picture failed` line with `wait 0; after: 8018 00000000`
     (the signature of a replayed wait: success reported, empty end status), and the encoder line of
     `/proc/interrupts` counts again.
  4. Control, to know whether the defect showed at all on this camera: `echo 0 > .../irq_unlazy`, repeat 20 of the
     kills of step 3 and compare the first pictures and the log; then `echo 1` and one more kill + restart (this one
     may still show one replay), then five clean ones.
  5. Induced timeout, optional and only with the owner next to the camera (it stops the encoder clock from Linux, a
     reboot undoes it; nothing is written to the flash): while streaming, gate the encoder clock for 3 s (bit 18 of
     SYSCTRL 0x0800001c, e.g. `v=$(devmem 0x0800001c); devmem 0x0800001c 32 $((v | 0x40000)); sleep 3; devmem
     0x0800001c 32 $v`, if the image has `devmem`). Expected: `picture failed` lines with `wait -1` during the gate
     (2 s each), then the stream resumes by itself with an IDR, the interrupt count grows again, and no later picture
     is reported in 0 ms. Pausing the sensor does not give this timeout (the encoder reads the frame from memory;
     the capture stall has its own exit, AUDIT-1116-RTSP). This step checks the recovery after a timeout; the late
     interrupt itself is produced by step 3.
  6. `dmesg`: no `irq NN: nobody cared`, no `Unbalanced enable for IRQ`, no oops.
- **Pass:** 3 h without a stall, a restart of `tc100_rtsp` or a failed picture; the interrupt count follows the
  picture count; 50 of 50 restarts give a clean first picture and a counting interrupt line; after the induced
  timeout (if done) the stream resumes without a restart; no kernel message. A 2 s stall per picture with
  `irq_unlazy=1` that disappears with `=0` would mean a lost interrupt (the line is not the level it is taken for):
  fail, leave the switch at 0 and report.

### AUDIT-1116-UPDATE Update safety: no restart during a write, atomic lock, backups — `to test`
- **What:**
  - web reboot and shutdown, the button (3 s and longer) and the scheduled reboot are refused while a live update lock
    exists. A lock is ignored when its pid is dead or it is older than 30 min.
  - crond and the button watcher are stopped during the write and restarted if the update fails;
  - `update.cgi` takes the lock with `mkdir`;
  - the backup is made on the first attempt only;
  - the SD free space is checked first, counting what the prune of old backups will free;
  - `flashw` syncs the backup and compares it with the flash before the erase.
- **Switch:** none (safety checks).
- **Test:**
  1. During a web update, a reboot from the UI must answer `UPDATE_RUNNING`.
  2. Two install POSTs at once must start one run only.
  3. `crond` and `button-watch` must be absent during the write.
  4. `/tmp/update66.simfail` must leave one good backup per partition.
  5. A card too full even after the prune must be refused before any service stops. A nearly full card whose old
     backups free enough room must go ahead.
  6. Kill the apply process: a web reboot and the scheduled reboot must work again.
- **Pass:** all of the above, and a normal update completes and reboots.

### AUDIT-1116-INSTALL Settings slot check and SD install checks — `to test`
- **What:**
  - `cfg-persist` checks the slot it just wrote (`slot_valid` now reads its argument);
  - `install66.sh` uses the kernel and initrd checks of the web update (`v3/install/imgcheck.sh`) and the published md5;
  - it checks the card space up front;
  - it reads every partition back before it renames `c66.img`.
- **Switch:** none.
- **Test:**
  1. Run `cfg-persist save`, then `status`: both slots must be valid.
  2. On a trial-mode SD install, a corrupted `c66.img.md5` or a truncated `c66.img` must stop the install at the check
     step with nothing written.
  3. A normal install must end with `c66.img.installed` and a boot from the flash.
- **Pass:** all three.

### AUDIT-1116-RTSP `tc100_rtsp`: monotonic timeouts, capture stall exit, UDP burst, audio gap, SETUP — `to test`
- **What:**
  - every interval timeout uses the monotonic clock;
  - the server exits with status 3 after `RTSP_CAPTURE_STALL_S` (default 30) without a frame, or after 100 DQBUF errors
    in a row; iterations blocked elsewhere do not count, and the service watchdog restarts it with the same arguments;
  - `wait_idr` stays set after a UDP burst that hit backpressure;
  - the audio RTP timestamp skips a microphone gap;
  - ABR uses a generation counter and counts main-stream drops only;
  - a SETUP of a disabled track answers 404.
- **Switch:** `RTSP_CAPTURE_STALL_S=0` in `/mnt/config/rtsp.env` turns off the stall exit. The rest has no switch:
  revert the commit.
- **Test:**
  1. Connect UDP and TCP clients within 30 s of boot. They must survive the NTP step.
  2. Stall a TCP client: it must be closed after 20 s.
  3. Run 1 h or more across a day/night switch, the eco frame rate and the low-light rate: no spurious stall exit.
  4. Force a stall with `RTSP_CAPTURE_STALL_S=5`. The log must say "no frame for", exit 3 must follow, and the stream
     must come back. **Not a SIGSTOP:** tc100_rtsp.c (the capture loop, `t_cap` correction, around line 4606) discounts
     a stopped process, so SIGSTOP never reaches the stall limit, and the driver queues frames during the stop, so the
     first DQBUF after SIGCONT resets the timer too. A real stall needs the driver to stop delivering frames, and no
     switch exists for that: this step stays a manual SKIP (bench `stall-exit`, 2026-11-26).
  5. Kill `arecord` while audio plays: no growing A/V offset, no zombie.
  6. With audio and talk off, SETUP track2 and track3 must get 404 and the video must keep playing.
- **Pass:** all of the above.

### AUDIT-1116-WIFI Same-SSID password fallback, refused characters, rescue AP cap — `to test`
- **What:**
  - saving the current SSID with another password keeps the old one as a priority-1 fallback;
  - `"` and `\` in the SSID or PSK, and bad MQTT password characters, are refused with a message instead of being
    stripped;
  - credential temp files are created with umask 077;
  - the rescue AP stops after `WIFI_RESCUE_MAX_MIN` (default 30) even with clients connected;
  - the dead 2.x branches of wifi-rescue, rec-storage and button-watch are removed.
- **Switch:** `WIFI_RESCUE_MAX_MIN=1440` (cap effectively off). For the fallback, revert the commit.
- **Test:**
  1. In Settings, save the current SSID with a wrong password. `/mnt/config/wpa_supplicant.conf` must hold two blocks.
     Reboot: the camera must be back on the network.
  2. A quote in the password must be refused with the message.
  3. Open the rescue AP (button 3-7 s), connect a phone with the rescue password and wait past 30 min. The AP must stop
     and the station must reconnect.
  4. Press the button 3-7 s (rescue AP), then 8 s (reboot). SD eject and resume must behave as before.
- **Pass:** all of the above.

### AUDIT-1116-NET Login lockout, ONVIF replay, rwconf, netacl, ssh LAN only — `to test`
- **What:**
  - `httpfront`, with `WEB_LOCKOUT=1`, answers 431 when the headers do not end within 4 KB or carry two `Authorization`
    lines;
  - Basic is parsed like busybox httpd, any unverified `Authorization` counts, and a full lock table fails closed for
    5 min;
  - `onvifd` refuses a replayed WS-Security digest (not counted) and escapes the WS-Discovery MessageID;
  - `rwconf` writes atomically and refuses CR/LF;
  - `netacl` filters IPv4-mapped peers and logs a warning when the filter cannot load;
  - **ssh follows `NET_LAN_ONLY`** (owner's decision 2026-11-16): dropbear starts through `netacl_exec`, and fails
    open with a warning if the library is missing.
- **Switch:** `WEB_LOCKOUT=0`, and `NET_LAN_ONLY=0` (also lifts the ssh filter).
- **Test:**
  1. Use the web UI normally (login, Services, Settings, a browser with many cookies): no 431.
  2. `curl -H "X-Pad: $(head -c 5000 /dev/zero | tr '\0' a)" -u root:wrong http://cam/x` must get 431.
  3. 10 wrong logins must lock the address for 5 min.
  4. Connect an NVR or Home Assistant over ONVIF, then unplug and replug the network: it must reconnect without being
     locked out.
  5. Save the password, Wi-Fi and OSD text from the web UI.
  6. ssh from the LAN must work after a normal boot, in safe mode, in SD test mode, from the rescue AP network and
     from 127.0.0.1. `/proc/<dropbear pid>/maps` must show `libnetacl-musl.so` in both flash and SD mode.
  7. From a non-private address (forwarded port, or 4G), the ssh connection must be closed at once. With
     `NET_LAN_ONLY=0` it must reach the prompt.
  8. `logread` must show no "WITHOUT the LAN filter".
- **Pass:** all of the above. **Never lose ssh from the LAN:** if step 6 fails, set `NET_LAN_ONLY=0` and report.

### B2B3-CONF Settings files read whole: buffers too small for boot.conf (`[b2b3-conf]`, audit 2026-11-24 B2/B3) — `to test`
- **What:** `boot.conf.dist` is 23.7 KB. `tc100-supervisord` read it into 16 KB (`REC_WHEN` is at byte 16 461: a sound
  event never started a recording with `REC_WHEN=motion`) and `mqtt.conf` into 8 KB; `tc100-onvifd` read `boot.conf`,
  `rtspserver.conf` and `rtsp.env` into 8 KB (`RTSP_LITE_TALK` at byte 19 177 never seen: the backchannel stayed
  advertised with two-way audio off). All these buffers are 64 KB (tests keep them at least twice the largest `.dist`
  file), and a file that still fills one is reported on the console / stderr.
- **Revert:** the previous build (no behaviour switch: only more of the file is read).
- **Test:**
  1. `REC_LOCAL=1`, `REC_WHEN=motion`, sound detection on, C supervisor (default): a loud sound starts a recording
     (`/tmp/motion_detected` touched, a file in the recordings).
  2. Two-way audio off in Settings (`RTSP_LITE_TALK=0`): within 2-3 s ONVIF Media2 `GetProfiles` has no `AudioOutput`
     (go2rtc / HA no longer offer the backchannel); on again: it comes back.
  3. No `is larger than` line on the console or in the onvif log.
- **Pass:** 1 to 3.

### B1-ONVIF ONVIF sees a password change at once (`[b1-onvif]`, audit 2026-11-24 B1) — `to test`
- **What:** `tc100-onvifd` read `user.pwd` (and `rtspserver.conf`, `boot.conf`, `rtsp.env`, `timezone.conf`) only at
  start and on SIGHUP, and nothing sends SIGHUP: after a password change in the web UI the old password kept working on
  ONVIF until a restart, and a daemon started before the wizard set a password stayed open. Now `user.pwd` is looked at
  (one `stat`) before every authentication and the five files every 2 s; a change reloads the configuration. A password is
  never dropped to "open" by a file emptied 2 s ago or less. `all_password` writes `user.pwd` beside it and renames it;
  if that fails (full file system) the old password stays and the failure is logged (`logger -t all_password`), no
  in-place fallback.
- **Revert:** none needed for the reload (it only re-reads what a restart would); the previous build if something breaks.
- **Test:**
  1. ONVIF client (ONVIF Device Manager, go2rtc or `curl` with WS-Security) logged in with the current password.
  2. Change the password in the web UI. Within a second, the old password gets `NotAuthorized` on ONVIF and the new one
     works, without restarting onvif (`pidof tc100-onvifd` unchanged).
  3. `ls -l /mnt/config/user.pwd`: mode 0600, no `user.pwd.*.tmp` left; `cfg-persist` saves it (reboot keeps it).
  4. Change the sub stream or the codec in the web UI: ONVIF `GetProfiles` shows it within 2-3 s.
  5. CPU: `top` shows no change for `tc100-onvifd` with an NVR polling it.
- **Pass:** 2 to 4 as described, no restart of onvif, no extra CPU.

### B4-HUE The user's hue survives the day / night switches (`[video-fix]`, audit 2026-11-24 B4) — `to test`
- **What:** with `ISP_TUNE=1` and `HUE` not 0, `tc100_rtsp` gave the hue to the ISP and then set its own copy of the
  setting to 0 (that copy was also the "CPU hue table needed" flag). The next `tune_hw_apply` (every black-and-white
  switch, every parameter-set switch) gave the ISP hue 0: from the first dawn the day picture had no hue and
  `/var/run/isp_tune.status` said `HUE=0`, until a config file changed; then for up to 0.5 s the CPU table and the ISP
  both turned the colours. Now the setting (`hue_cfg`) and the CPU table's hue (`p_hue = hue_hw == 1 ? 0 : hue_cfg`)
  are kept apart; the per-byte table runs only when the ISP does not take the hue.
- **Revert:** the previous build (bug fix, no switch). `RTSP_ISPTUNE=0` still forces the tables as before.
- **Test:**
  1. Image page: image tuning on, hue +20, saved. `cat /var/run/isp_tune.status`: `HUE=20`; the log has
     `image tuning: hue 20 in the ISP`; the picture is visibly turned (compare with hue 0).
  2. `/mnt/scripts/nightmode.sh on`, wait 5 s, `/mnt/scripts/nightmode.sh off`, wait 5 s (or the next real dusk and
     dawn): `HUE=20` still in the status file, a new `hue 20 in the ISP` line after each switch, the day picture
     still turned the same way.
  3. Hue -20 in the Image page: within 3 s the status shows `HUE=-20`; no frame turned twice as far (snapshot burst
     or VLC recording around the save).
  4. `pp_ms` of the STAT lines with hue 20 is the same as with hue 0 (no CPU table while the ISP takes the hue).
  5. Night parameter set on (`RTSP_NIGHTSTYLE=1`, the default) and hue +20: two full day / night cycles (real dusk
     and dawn, or `nightmode.sh on` / `off` twice, 30 s apart). After each return to day the colours are the same as
     before the first night (same snapshot of the same scene), never turned further. Why: every parameter-set switch
     runs `isp_bases_reset`, which reads the ISP's hue table again (`hue0`) and turns it by the setting. Kernel patch
     0006 loads the tuning file's hue again on a style switch, so the hue should not stack, but only if the tuning
     file has a hue block for each set; before B4 the hue went back to 0 at the first switch, so this was never
     exercised.
- **Pass:** 1 to 5. If 5 fails (the hue grows at each dawn): report it; the fix is to read `hue0` once per video
  start instead of at every parameter-set switch.

### R1-MDENC Encoder motion detection follows the budget per picture (`[video-fix]`, audit 2026-11-24 R1) — `to test`
- **What:** `RTSP_MD_ENC` (on by default) compares each main-stream P frame with a running mean of the P frame
  sizes, and the mean learns calm frames only. When the free encoder's per-picture budget grows (the capture rate in
  use going down: night parameter set 10 fps, low-light rate, idle rate; an ABR step up) the P frames grow for a
  reason that is not motion, every frame stayed above the old mean, which never learned again (motion "on" all
  night in CBR with a high sensitivity, false events every ~10 s with `IDLE_FPS`). `md_enc_track` now follows the
  main free encoder's budget per picture (`rc.budget`) at every picture, which covers the capture rate, the ABR
  steps and a reopened encoder (compared with the last one's budget):
  - **budget bigger:** the mean starts again (`md_enc_restart`); its warm-up teaches it every P frame at 1/4 weight
    and never triggers, for at least `MD_ENC_WARM_N` (6) P frames and `MD_ENC_WARM_S` (1.5 s). At an idle rate of
    1-2 fps that is 3-6 s without this detector after each drop to the idle rate (the luma grid still watches);
    at 10 fps and above, 1.5 s.
  - **budget smaller** (idle -> full rate when someone walks in, night -> day, ABR step down): no restart (a
    restart taught the mean the frames of the person who walked in: the rest of that walk and a second one soon
    after were missed). In CBR the mean is scaled by new / old budget, then a hold of 6 P frames and 0.5 s neither
    triggers nor learns while the rate control comes down. In VBR the mean is kept (a calm picture sits under the
    ceiling, its size does not follow the budget).
  - the smart floor released without motion restarts it, as before.
  - the vendor encoder has no budget to follow: unchanged there.
- **Revert:** `RTSP_MD_ENC=0` in `/mnt/config/rtsp.env` turns the whole detector off (as before); the previous build
  for the reset alone.
- **Test:**
  1. CBR main stream (vbr 0), motion detection on, sensitivity 90, a still scene, a viewer on the main stream.
     `/mnt/scripts/nightmode.sh on` (the log shows `free encoder main: capture rate 10 fps`) or wait for the idle
     rate. The picture change of the switch itself may count as motion for a few seconds (the luma grid); then
     `/tmp/rec_control` goes back to 0 within ~10 s and stays 0 for the next 5 minutes, no MQTT motion event in
     that time. Same after `nightmode.sh off`. Old build for comparison: with these settings it stays at 1.
  2. Walk in front of the camera 30 s after the switch: motion is still seen.
  3. One night with `REC_WHEN=motion`: no all-night series of motion files in the recordings.
  4. `IDLE_FPS` on, motion zones covering only part of the picture, a still scene at the idle rate. Walk in outside
     the zones (only the encoder detector sees it), stay 10 s, leave, come back 5 s later: motion (`/tmp/rec_control`
     = 1, MQTT event) for the first walk, kept while you stay after the `capture rate 25 fps` line, and again for the
     second walk.
- **Pass:** 1 to 4.

### W3-ZERO One zeroing of the encoder's pool block per open (`[video-fix]`, audit 2026-11-24 W3) — `to test`
- **What:** each free encoder open zeroed its pool block twice: `akuio_alloc_pmem` (unless `AKUIO_NOZERO`) and
  `fe_open_wh` (`freeenc.h`), 7.4 MB for the 1080p main encoder, at every viewer after an idle period. The free
  encoder now allocates through `akuio_alloc_pmem_nozero` (new in libakuio, the same allocator without the memset)
  and keeps its own `memset`, which it relies on (the 0x4040-byte tables block past its 20-byte head, the 0x400-byte
  "small" block, the reference's motion / co-located areas before the first P picture). The
  vendor libraries and the other pool users of `tc100_rtsp` still get zeroed memory from `akuio_alloc_pmem`. A
  `libakuio` without the new call (vendor library): `akuio_alloc_pmem` as before.
- **Revert:** the previous build (no switch: same memory contents for the encoder).
- **Test:**
  1. Main stream idle (no client) for a minute, then open it in VLC: time from PLAY to the first picture, five
     times, old and new build; the log shows `free encoder: H.265 1920x1080 ...` at each open, no
     `picture failed` line.
  2. One hour with a viewer that connects and leaves every minute (`ffprobe` loop): no encoder failure, no
     `ak_venc_open failed`, the picture is clean from the first frame (no green or stale blocks at the first IDR).
- **Pass:** 1 and 2 clean; the open is faster or the same.

### R2-BUTTON The reset button keeps its timing while night mode or MQTT work runs (`[r2-button]`, audit 2026-11-24 R2) — `to test`
- **What:** `tc100-supervisord` (`SUPERVISOR_IMPL=c`, the default) runs the button, day / night and sound jobs in one
  loop, and waited for `nightmode.sh` with no time limit (sound-event MQTT publishes: up to 30 s each). While it waited
  the button was not read: a hung `nightmode.sh` stopped the button for good (no reboot, no rescue access point), and a
  hold that overlapped a switch lost the blocked seconds (8 s could become the 3-7 s rescue access point, 20 s a plain
  reboot; a press that began during the wait could also gain seconds). Every wait for a child now polls every 50 ms and
  takes the button's one-second samples on time meanwhile (same thresholds: 3-7 s rescue access point, 8-19 s reboot,
  20 s and more back to the built-in code + reboot; acts on release). `nightmode.sh` is killed after 120 s, the script only
  (what it starts in the background, such as `tc100_rtsp` restarted with `NIGHT_720P=1`, lives on), and the console says `[auto-night] /mnt/scripts/nightmode.sh on did not end within 120 s: killed`.
  The shell fallback (`SUPERVISOR_IMPL=sh`) is unchanged: `button-watch.sh` was always a process of its own.
- **Revert:** `SUPERVISOR_IMPL=sh` in `/mnt/config/boot.conf` (shell loops), or the previous build.
- **Test (RAM only, undone by `umount` or a reboot):** make the switch slow so the hold surely overlaps it:
  ```
  cp /mnt/scripts/nightmode.sh /tmp/nm-real.sh
  printf '#!/bin/sh\nsleep 30\nexec /bin/sh /tmp/nm-real.sh "$@"\n' > /tmp/nm-slow.sh; chmod +x /tmp/nm-*.sh
  mount --bind /tmp/nm-slow.sh /mnt/scripts/nightmode.sh
  ```
  1. Cover the lens until the console shows `Switching to NIGHT mode` (the IR-cut clicks 30 s later). Within those
     30 s, hold the button 5 s: the rescue access point starts (`logread | grep 'button:'` says `held 5s: rescue access
     point`) before the IR-cut clicks. Stop it (`/mnt/scripts/wifi-rescue.sh stop-ap` or wait for its timeout).
  2. Uncover the lens, wait for `Switching to DAY mode`, and within the 30 s hold the button 8-10 s: the camera reboots
     (`held 8s: reboot` .. `held 10s`), not the rescue access point. (After the reboot the bind mount is gone.)
  3. Optional, hung switch: as above with `sleep 300`; after 120 s the console shows `did not end within 120 s:
     killed`, and a 5 s hold still starts the rescue access point during and after the hang.
- **Pass:** 1 and 2 (and 3 when run); `umount /mnt/scripts/nightmode.sh` if no reboot happened.

### R3-MQTT A retained MQTT command is not executed (`[r3-mqtt]`, audit 2026-11-24 R3) — `to test`
- **What:** a message published *retained* on the command topic is sent again by the broker at every subscription
  (with the RETAIN flag set, MQTT 3.1.1 3.3.1.3). `tc100-mqttd` executed it at every connection (a retained
  `{"cmd":"reboot"}` = a reboot loop: the repeat filter lives in `/tmp`). Command PUBLISH packets with RETAIN set are
  now dropped with one log line (`MQTT retained command ignored (N bytes): clear it with an empty retained message on
  <topic>`, no payload). A live message, also one published with retain, reaches an existing subscription with RETAIN
  clear and runs as before: Home Assistant buttons publish without retain. The shell bridge
  (`MQTT_BRIDGE_IMPL=sh`, persistent listener and windowed subscriber) does the same; its legacy curl stream mode
  (`MQTT_PERSISTENT_SUBSCRIBE=0` with curl) cannot see the flag.
  Behaviour change: a command published retained on purpose so that it runs when the camera reconnects no longer
  runs; publish it live instead.
- **Revert:** the previous build (no switch: a retained command is never wanted).
- **Test:** from a PC on the LAN (the owner types the credentials):
  1. `mosquitto_pub -h BROKER -u USER -P PASS -t <root>/command -r -m '{"cmd":"snapshot"}'` (a harmless command;
     `-r` = retained). Restart the bridge (`/mnt/controlscripts/mqtt-bridge restart`) or drop Wi-Fi a moment: the
     command does not run (no `<root>/command/result` message), and `/tmp/log/mqtt-bridge.log` has one
     `retained command ignored` line per connection.
  2. A Home Assistant button press (or the same `mosquitto_pub` without `-r`) still runs at once.
  3. Clear the retained message: `mosquitto_pub ... -t <root>/command -r -n`.
- **Pass:** 1 and 2.

### T1B5-PARITY httpfront `isp_tune` prints what `state.cgi` prints; `fullconfig` back to the CGI (`[parity]`, audit 2026-11-24 B5/T1) — `to test`
- **What:** the parity test of the native routes (`tests/test_httpfront_poll.py`) never ran: it skips without
  `arm-linux-gnueabi-gcc` and `qemu-arm`, the GitHub "Python regressions" step runs before qemu is installed and
  `local-ci.sh cross` did not list it. It now runs in `local-ci.sh cross` and in a GitHub step "httpfront under
  qemu-arm" (a skip fails both). Once it ran:
  1. **B5, native `isp_tune` (Settings -> Image, `state.cgi?cmd=isp_tune&format=json`):** it never answered on a
     camera with a privacy mask (a mask like `10,20,30,40` made it give up and the CGI answered), and when it did
     answer it normalized the values where `isp-tune.sh` `isp_tune_json` prints them as written: a missing key gave `0`
     (shell `null`), an out-of-range value `null` (shell prints it), `EXPOSURE_MAX_PCT=0` `null` (shell `0`), a
     `POWER_HZ` other than 50/60/auto `null` (shell prints it); a line `KEY` without `=` was taken for `KEY=`. It now
     copies `_isp_num`, `isp_tune_get` (first line starting with `KEY=`) and the mask check (`IFS=,`: a last comma
     makes no empty field) exactly; a mask with a leading zero (octal in the shell) goes to the CGI. The web UI shows
     the same sliders as before: `null` and a missing value both put a slider at 0.
  2. **Route 7, native `fullconfig`, removed:** the CGI answers again (it keeps its answer 5 s). It gave up on any value
     of 24 characters or more (a Frigate URL), took `perf_profile` from the last match in 11 files with any truthy
     value (the shell: first match in `boot.conf` / `service_trim.conf`, exactly `1`, 5 s cache), answered
     `application/json` without `format=json` (the CGI: `text/plain`), and the router took
     `cmd=daynight&format=json&cmd=fullconfig` too. One load per Settings open was not worth the ~270 lines.
  3. **Day/night (route 3):** a value of 24 characters or more in `daynight.conf` that is not a number (e.g. a long
     `DAYNIGHT_SOURCE`) made it give up since 2026-11-15; it reads it again as "not a known word" (as before).
  4. Route 5 (`health.cgi` from a fresh cache) and 4 (`hw_state`) unchanged; their tests now run.
- **Switch / revert:** `HTTPFRONT_NATIVE=0` in `/mnt/config/boot.conf` (every request to httpd and the CGIs), or the
  previous build.
- **Test (one camera, `U=root:PASSWORD`):**
  1. Settings -> Image: the sliders, the anti-flicker choice, the exposure cap and the privacy masks show the same values
     as with `HTTPFRONT_NATIVE=0`; move a slider, wait for "Applied on the camera: ...".
  2. Same JSON: `REQUEST_METHOD=GET QUERY_STRING='cmd=isp_tune&format=json' STATE_RESPONSE_CACHE_BYPASS=1 sh /mnt/www/cgi-bin/state.cgi | sed '1,/^$/d' > /tmp/it-cgi.json; curl -s -u $U "http://127.0.0.1/cgi-bin/state.cgi?cmd=isp_tune&format=json" > /tmp/it-native.json; diff /tmp/it-cgi.json /tmp/it-native.json`
     with `ISP_TUNE=1` and `0`, one mask set and none.
  3. Settings opens and fills every tab as before (`fullconfig` from the CGI: `curl -si -u $U "http://127.0.0.1/cgi-bin/state.cgi?cmd=fullconfig"` says `Content-type: text/plain`).
- **Pass:** 1 and 3 unchanged, `diff` empty in 2.

### W5-AUDIT Read-only queries no longer noted in the audit log (`[w5-audit]`, audit 2026-11-24 W5, owner's decision) — `to test`
- **What:** `action.cgi` noted every command in `/tmp/log/audit.log`, the read-only ones too (`ACTION_GET_READS`:
  `hw_state`, `showlog`, `wifi_scan`, ...); the Hardware page polls `hw_state` every 2 s, which filled the 64 KB log in
  about an hour and its 100-line rotation erased the real entries. Read-only queries are no longer noted, in the CGI
  and in httpfront's native `hw_state` (its audit-line code is gone). Every other command is noted as before.
- **Revert:** the previous build (no switch: the owner does not want these lines).
- **Test:** open the Hardware page 10 min, then reboot from the web UI: `/tmp/log/audit.log` (before the reboot, or
  the persisted copy) holds the reboot line and no `cmd=hw_state` line.
- **Pass:** as described.

### CLEANUP-1124 Dead or never-paid optimisations removed (`[cleanup]`, audit 2026-11-24 section 5) — `to test`
- **What:** code paths that were off by default (or impossible) are gone; the default path is unchanged, byte for byte
  on the host tests (RTP packets over UDP and TCP, the live view's fMP4). The `STAT` line is not touched.
  1. `tc100_rtsp`: `RTSP_UDPMMSG` (one `sendmmsg` per frame; P-09 artefacts), `RTSP_PACING_US` and `pace_udp` (a sleep
     after each UDP packet; at HZ=100 it slept 10 ms, with `cl_mu` held under the sender thread: risk R4),
     `RTSP_SNDBUF` (never measured), `RTSP_FRAMECOPY=0` (encoder output and JPEGs read in place; the in-place read stays
     only as the fallback when the copy finds no memory, as before), `RTSP_LIVE_DIRECT=0` in `livemp4.c` (a payload
     buffer per frame then a copy per viewer). `RTSP_UDPSG=1` sends each packet at once (it always did by default).
     The startup line `rtp scatter-gather N sendmmsg N; pacing N us sndbuf N KB; live direct` is now
     `rtp scatter-gather N`.
  2. `tc100_rtsp` capture: `RTSP_ZEROCOPY` (USERPTR capture into the encoder pool: impossible, the driver needs at
     least 3 slots and the code asked 2; kernel patch 0011 stays), `RTSP_POOLPAD` and the HW-01 guard at the start of
     the encoder pool (off with any pool under 12 MiB, the 9600K default included: the start line `encoder pool:
     9830400 bytes (ak39_venc.pool), no guard at its start` is gone), and the `/dev/mem` search of the capture buffers
     when the driver gives no physical address (every kernel of `patches/kernel-6.6/series` has `AK39_VI_G_PHYS`,
     patch 0006, since 2026-10-22; without it the server now uses the copy mode).
  3. Day / night, `luma` source (`DAYNIGHT_SOURCE=luma`, or the fallback when the AE / vendor inputs are missing):
     without `/tmp/cam_luma` both `tc100-supervisord` and `scripts/auto-night-daemon.sh` took the mean of the first 512
     bytes of `/tmp/currentpic.cache.jpg` (JPEG header bytes, not light); they now use 50, as for an unreadable file.
     `tc100_rtsp` writes both files, so while it runs nothing changes; the default `vendor` source falls back to
     `luma` only when its own inputs are missing.
- **Switch / revert:** none (removal of non-default paths); the previous build. A `/mnt/config/rtsp.env` that still
  sets one of these variables does no harm: they are ignored.
- **Test (one camera, then both; a normal run):** install the build, leave it 24 h with the usual viewers (VLC or
  Frigate over RTSP, the web live view), and the day / night switches of an evening and a morning.
  Start of `/tmp/logs/tc100_rtsp.log`: `direct capture: buffer N at 0x... (... bytes, from the driver)` for each
  buffer and `encoder pool: no picture copy (direct capture and the ISP sub channel)`, as before.
- **Pass:** the `STAT` lines of `/tmp/logs/tc100_rtsp.log` have the same fields and the same order of magnitude as on
  the previous build (`cap`, `enc`, `snd_ms`, `pp_ms`, `dropped`, `pic_fail` 0, `cap_stall` 0, `exit3` 0); no reboot,
  no oops; RTSP and the web live view play; the day / night switches happen as before.

### SMALL-B-1124 Small CPU savings of the audit (W2, W6, W7, W9) (`[small]`, audit 2026-11-24 section 4) — `to test`
- **What:** four small cuts in work that was paid for nothing; the default output is the same (host tests compare the
  old and new results byte for byte or sample for sample).
  1. W2, `tc100_rtsp` `post_awb_sample` (AWB, twice a second): the luma byte of each of the 16 200 samples was found
     with a signed library division (`i / W`); row and column are now stepped (`awb_grid_next`, `util.h`), same samples.
  2. W6, `tc100-mdnsd`: host name, address and netmask are kept 5 s (they were read with an open/read/close and two
     ioctls for every query); the TXT strings of `MDNS_INFO=1` (`/mnt/VERSION`, `/proc/loadavg`,
     `/tmp/wifi-signal.avg`) are read only when a DNS-SD answer is due, not for every query of the subnet. A new host
     name or address is answered within 5 s (at once before).
  3. W7, `tc100-onvifd`: `/tmp/rec_control` is read only while a PullPoint subscription exists (twice a second, as
     before) and once when one is created, so its first `Initialized` message has the current state.
  4. W9, `tc100_rtsp`: the copy of the encoder output and of the JPEG is a plain `memcpy` (the volatile word loop
     `nal_copy` is gone: the pool is write-combined, the libc copy reads it in words and bursts); one clock read for
     `lis_scan`, `live_scan` and `talk_tick`, and `live_scan` uses its argument instead of a second clock read.
- **Switch / revert:** none (no setting); the previous build.
- **Test (one camera, then both; a normal day):**
  - W2: colours and white balance as on the previous build, day and evening (`isp_tune.status`, the picture); the
    `pp_ms` field of the `STAT` lines of `/tmp/logs/tc100_rtsp.log` not higher, and `tc100_rtsp` in `top` not higher.
  - W6: mDNS / Bonjour still finds the camera: `ping <hostname>.local` from a PC, `avahi-browse -rt _rtsp._tcp` (or
    the Bonjour list of VLC / Home Assistant) shows it with `model`, `fw`, `load` and `rssi` in the TXT.
  - W7: ONVIF motion events still arrive in Home Assistant (ONVIF integration, motion binary sensor) or an NVR: walk
    in front of the camera, the event turns on, then off; after a restart of Home Assistant (new subscription) the
    sensor starts with the right state.
  - W9: video as before: RTSP main and sub stream in VLC or Frigate, the web live view, a recording and a snapshot.
- **Pass:** the four checks above; `STAT` lines with the same fields and order of magnitude as on the previous build
  (`cap`, `enc`, `snd_ms`, `pp_ms`, `dropped`, `pic_fail` 0, `cap_stall` 0, `exit3` 0); no reboot, no oops.

### CI-PIN Pinned CI inputs, reproducible builds, vendor budget gate (`[ci-pin]`, audit 2026-11-16) — `to test` (owner, next GitHub runs)
- **What:** no change of content in our own image pieces (timestamps only), but **the Buildroot base image is rebuilt**
  (its cache key includes the pinned workflow and `ci-pins.sh`): busybox, dropbear, wpa_supplicant, curl, mbedTLS,
  tc100-whep and the camera's mksquashfs are new builds of the same versions and config. (1) every action of `.github/workflows` is pinned by commit
  SHA; (2) every download is checked: `.github/ci-pins.sh` holds the Linux v6.6 and Buildroot 2024.02.9 commits, the
  mbedTLS 2.28.9 and RTL8188FU firmware SHA-256 (clones are compared with `git rev-parse HEAD`), `npm ci` uses
  `src/webui/package-lock.json`, the WHEP test installs `tests/docker/requirements-whep-interop.txt` with
  `--require-hashes`; (3) `SOURCE_DATE_EPOCH` (commit time) and `KBUILD_BUILD_*` in the kernel job, passed to mksquashfs,
  the initramfs cpio (passed through `sudo env`), the zip and tar packages, gzip `-n`; `BR2_REPRODUCIBLE` stays off
  (the first run rebuilds the base image: about 40 min); (4) a new CI step `Flash budget gate` checks the stack,
  initramfs and a worst-case stand-in of the `vendor` image against their partitions (`tests/ci-vendor-budget.sh`).
- **Switch / revert:** the previous commit (the previous release on the camera).
- **Camera smoke test of the rebuilt base (first build after this commit):** Wi-Fi joins, ssh from the LAN, the web
  live view (WebRTC / tc100-whep), an MQTT publish (curl), and a web update or `install66` (its vendor mksquashfs).
- **Test (owner, on GitHub):** the next runs of `ci.yml`, `build-kernel-linux66.yml` and `build-base-rootfs.yml` are
  green. Reproducibility: run `build-kernel-linux66.yml` twice on the same commit (workflow_dispatch) and compare
  `sha256sum tc100-*-update.tar` of the two `tc100-3-release` artifacts.
- **Pass:** all runs green; the two update tars have the same SHA-256 (also `oipc.img`, `stack.sqfs`, `c66rd.gz` inside).
  Equal tars need the base image of both runs to be equal too (same cache hit, or a reproducible Buildroot build):
  if they differ, compare the pieces with `diffoscope` and write which one differs here.
- **2026-11-27, build chain updated (`[ci-pin]`, owner's decision):** esbuild 0.21.5 -> 0.25.12 (Dependabot
  GHSA-67mh-4wv8-2f99, dev server only, never used here); the minified web UI of both versions compared: 17 files,
  470217 -> 470229 bytes, 6 pages differ in form only (constants folded such as `80*80` -> `6400`, `@media(...)`
  without a space, parentheses around an IIFE). The pinned GitHub actions moved to their first Node 24 versions, still
  pinned by commit: checkout v5.1.0, setup-python v6.3.0, setup-node v5.0.0, cache v5.1.0, upload-artifact v6.0.0,
  download-artifact v7.0.0 (download by name, same path). **Test (next rc):** both workflows green without the Node 20
  warning; on a camera, every web page opens without a JavaScript error in the console (Settings, Diagnostics,
  Hardware, Logs, Multi-view, Recordings: the pages whose minified code changed). The base image cache key hashes
  `build-base-rootfs.yml`, so this push rebuilds the base system (Buildroot, same configs and pinned sources): the rc4
  smoke test once more (Wi-Fi, ssh, web live view / WHEP, MQTT, a web update).

### SMALL-A-1124 Six small fixes of the audit (`[small]`, audit 2026-11-24 R5 R6 R7 R8 W4 W8) — `to test`
- **What:** no visible change with the default configuration.
  1. R5 `mqtt-bridge.sh`: each FIFO record for `tc100-mqttd` is built in `/tmp/.mqtt_rec.PID` and handed over by one
     `dd bs=4096 count=1` (one `write()`, under PIPE_BUF), as the fast path already did. The 3000-byte limit stays.
  2. R6 `supervisor.sh` / `tc100-supervisord`: the job flag now holds a nonce (pid + uptime); the daemon restarts the
     night job when it changes. An empty flag (older callers) still works.
  3. R7 `log-cap.sh` leaves `daynight.log` alone (the daemon rotates it at 400 lines).
  4. R8 `rwconf`: temp file `FILE.<pid>.tmp` (matches the `*.tmp` exclusions of `cfg-persist`).
  5. W4 `health-probe.sh`: a 0 exit of `onvif health` / `rtsp-h26x health` is "running" (no `status` run behind it);
     `ssh-server` is a pid-file probe (`/var/run/dropbear.pid`).
  6. W8 `health-snapshot.sh`: `memory.csv` is flushed by `memwatch.sh` itself (boot, hourly) and by the stop path, no
     longer a second time by the stability flush.
- **Switch / revert:** none; the previous build.
- **Test (one camera, a normal run):** (a) R5 with `MQTT_BRIDGE_IMPL=c`: trigger two MQTT events at once (motion and a
  sound event, or two `mqtt-bridge.sh publish` in parallel with 2-3 KB payloads): both arrive at the broker. (b) R6: with
  a DN-FLAP hold running (`daynight.log`), `controlscripts/auto-night-detection restart` ends it (log line
  `Daemon started`, no hold). (c) R7: `daynight.log` stays up to 400 lines (`wc -l`) after 10 minutes. (d) R8: Settings
  save works, no `*.tmp` stays next to the file. (e) W4: Services page health unchanged; `ps` shows no extra
  `controlscripts/onvif status` every 5 minutes. (f) W8: `memory.csv` gets its rows once an hour (`ls -l --time-style=full-iso`
  twice an hour apart), the stop of health-snapshot still flushes.
- **Pass:** (a) both events arrive; (b) the hold is gone; (c)-(f) as described, no error in the log.

### WIFIQ-FORKS `wifi-quality.sh` with 8 forks a minute instead of 13, no awk over the 24 h log (`[wifiq]`, audit 2026-11-24 section 7) — `to test`
- **What:** `scripts/wifi-quality.sh` gives the same files (`/tmp/wifi-quality.log`, `/tmp/wifi-quality`,
  `/tmp/wifi-signal.avg`, the previous-state file), byte for byte, with far less work. No `$(...)` subshell or pipe:
  `iw` and `ping` write to `/tmp/.wifi-quality.prev.iw` / `.ping` (under `timeout`, as before) and are read back with
  `read`; the gateway and the `iw` path are found in the shell; the awk over the 1440-line log is gone: the last hour
  is kept in `/tmp/.wifi-quality.prev.win` (a few dozen lines) and summed with `$(( ))` (the same integers as the awk,
  leading zeros handled). `wifi-quality.sh summary` still reads the whole log. Forks of a run: 13 -> 8 pids (busybox
  `timeout` costs 3 each: timeout + iw, timeout + ping, and the two `mv` of the avg and the summary file).
  Only difference: after a clock that goes back by more than an hour the old awk counted the "future" lines again.
- **Switch to turn it off:** `WIFI_QUALITY=0` in `boot.conf` (the whole job); otherwise the previous build.
- **Test (one camera, a day):** (1) the Wi-Fi page, `mqtt` diag values (`wifi_loss_pct`, `wifi_tx_retries`,
  `wifi_rssi_min`), the mDNS TXT signal and `wifi-roam.sh` behave as before; `cat /tmp/wifi-quality` has its seven keys
  and `samples_1h` is about 60. (2) `/proc/stat` `processes` twice 600 s apart, housekeeper running: fewer than
  before (about 50 less per 10 minutes from this script alone). (3) `top` CPU not higher.
- **Pass:** (1) values plausible and unchanged in format; (2) lower; (3) not higher; no error in `/tmp/logs`.
  Host test: `tests/test_wifiq_forks.py` (identical files over 132 simulated minutes against the old script, fork count).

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
- History: [test-queue-archive.md](test-queue-archive.md), "HW-TS100-SENSOR — readings moved from test-queue.md (2026-12-07)".

- **2026-12-01 (`DEV`), the first-install hook (`stock-hook.sh` step 3):** an empty `config/isp_f23_mipi_2lane.conf`
  on the card no longer counts as present, empty matches are skipped, the board's known file (`ISP_MD5`) wins, the
  copy is checked, and `tc100-3/STATUS.txt` lists every candidate (`sensor tuning candidate ...: N bytes, md5 ...`).
  Test with the next SD package on a card without the tuning file: `STATUS.txt` names
  `/usr/local/isp_f23_mipi2lane.conf` (69548 bytes, md5 `926b0a2a...`) and `config/isp_f23_mipi_2lane.conf` is that
  file; on the TC100s nothing changes (same file).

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

### FLASH-F1 — `liblzma.so.5` left out of the flash image (`[flash-f1]`) — to check at the next update

- **What:** `v3/build-stack.sh` leaves `ext/lib/liblzma.so.5` out of `stack.sqfs` with `ext/bin/mksquashfs` (its only
  user); the SD package keeps both. 69,632 bytes less in `stack.sqfs` (rebuild of the rc2 tree, same options).
- **Check:** after the update, the CI line `stack.sqfs: N bytes` is about 68 KB under 3.2.3-rc2 (2,379,776); on the
  camera `ls /mnt/ext/lib` has no `liblzma`, and `check-needed.sh` of the build passed. An SD install still builds
  `vendor` (`install66.log`: no "mksquashfs cannot run here").

### FLASH-F4 — tc100-pcm replaces aplay / arecord / amixer (`[flash-f4]`, item F4 of the flash plan) — to test (SD card, both cameras)

- **What:** `src/pcm/pcm.c` (`tc100-pcm`, about 20 KB, musl) does what the callers use of `aplay`, `arecord` and `amixer`
  through the kernel's ALSA ioctls (the same calls as `src/tc100rtsp/apb.c` / `acap.c`), without `libasound`. The stack
  image ships BOTH: `ext/bin/aplay`, `arecord`, `amixer` are now copies of `tc100-pcm` (callers unchanged; the initramfs
  still links `/usr/bin/*` to them), and the real alsa-utils moved to `ext/bin/alsa/`. `libasound.so.2` and
  `ext/share/alsa` stay in this release.
- **Option subset (anything else runs the real tool by itself, and is written once to `/tmp/tc100-pcm.log`):**
  `aplay` / `arecord`: `-q`, `-D hw:C,D | plughw:C,D | default`, `-t raw|wav`, `-f S16_LE|U8|S8|A_LAW|MU_LAW`
  (arecord: S16_LE only), `-r`, `-c 1|2`, `-d`, file or `-` (aplay stdin needs `-t`). WAV: PCM 8/16 bit, A-law, mu-law,
  1-2 channels, header within 4 KiB; otherwise the real aplay. `amixer`: `-q`, `-D hw:C`, `-c C`, `cset`, `cget`,
  `controls`, `contents` (integer, boolean, enumerated by number); `sset`, `sget`, values like `-5dB` and the rest go
  to the real amixer.
- **Switch:** `PCM_ALSA_UTILS=1` in `/mnt/config/boot.conf` (default `0`) makes `v3/autorun-linux66.sh` create
  `/tmp/pcm-alsa-utils` at boot; while that file exists all three names run the real tools. Live, without a reboot:
  `touch /tmp/pcm-alsa-utils` (real) / `rm /tmp/pcm-alsa-utils` (tc100-pcm).
- **Test (SD card, each camera, once with `PCM_ALSA_UTILS=1` and once with `0`; keep the output of both):**
  1. Speaker: the Settings > Sounds test sound (built-in A-law clip) and a WAV clip; volume 30 and 90.
  2. Uploaded sound: `upload_audio.cgi` with a short WAV and with a raw PCM file (the web push-to-talk path).
  3. Push-to-talk (browser) and the RTSP two-way audio (`speaker-play.sh -`), several times in a row, and a stop in the
     middle (the player must end, the lock `/tmp/speaker-play.lock` must go).
  4. Microphone: the level setting (Settings > Audio, `LineIn Capture Volume`) and `amixer -D hw:0 cget name='LineIn Capture Volume'`
     give the same lines with both; the web "Listen" (`audio_stream.cgi`, with tc100_rtsp stopped) plays and stops when the page closes.
  5. `sh /mnt/v3/dev/aec-measure.sh`: the three `/tmp/aec-mic-*.raw` have the same size (+-1 period) and a recorded probe.
  6. `cat /tmp/tc100-pcm.log` is empty after the steps above (no fallback), `dmesg` shows no new ALSA error.
  7. Compare: `amixer -D hw:0 contents` with both tools (same lines).
- **Pass:** same results as with alsa-utils on both cameras (sound heard, same file sizes, same control values, no hang,
  no log line). Unverified before this test: a stereo control given one value (tc100-pcm repeats it for every channel),
  the access string of `cset` output, and playback of a WAV at a rate other than 8000 Hz on `plughw` (tc100-pcm sends the
  rate to the driver as it is: no resampling; if the driver refuses, the real aplay runs).
- **Next release (after a pass):** remove `ext/bin/alsa/*`, `ext/lib/libasound.so.2` and `ext/share/alsa` from
  `v3/build-stack.sh` and from the base image (`v3/buildroot` alsa-lib / alsa-utils). Frees about 230 KB in the `stack`
  squashfs (estimate of the plan; read the exact number from `scripts/flash_budget.py` on the first build without them),
  minus the 20 KB program (stored once: the three copies are identical).
- **Way back:** `PCM_ALSA_UTILS=1` (or the `touch` above), no reinstall needed.
- **Tests off the camera:** `tests/test_pcm.py` (host build with the devices as files; WAV, formats, amixer output, SIGTERM,
  SIGPIPE, switch and fallback, every caller line of the scripts), `test_harden.py`, `test_musl_programs_qemu.py` (ARM
  build under qemu).
- **2026-12-05 (IPCAM2 / `.11`, `DEV` `3.3.0-dev1` flash `47350469275`): PASS (mixer & `plughw:0,0` playback).**
  `tc100-pcm` is installed as `/mnt/ext/bin/{aplay,arecord,amixer}` (`66,680` B each, with real ALSA backups in
  `/mnt/ext/bin/alsa/`): `/mnt/ext/bin/amixer contents`, `/mnt/ext/bin/amixer -c 0 cget numid=1`, and
  `/mnt/ext/bin/aplay -q -D plughw:0,0 -t raw -f S16_LE -r 8000 -c 1 /tmp/sil.pcm` (3,200 B silent mono PCM) all
  succeeded (`rc=0`) with zero fallback logged (`/tmp/tc100-pcm.log` absent) and `rtsp-h26x` `HEALTHY`.

### FLASH-F6 — new flash layout: `stack` 3.57 MiB, `vendor` 128 KiB at 0x7ce000 (`[flash-f6]`, branch `DEV`) — to test (owner's agreement for each partition write, one camera first)

- **What:** patch `0010`: `stack` `0x43b000` + `0x393000` (was `0x2b3000`), `vendor` `0x7ce000` + `0x20000` (was 1 MiB
  at `0x6ee000`); `kernel`, `initrd` (the two regions U-Boot reads), `cfga`, `cfgb` unchanged. This is the migration
  release: `stack.sqfs` still fits the old size (`STACK_MAX` unchanged), so the cameras on the old layout install it
  by the web with their own `update66.sh`, which does not move the vendor image. On the new layout:
  `v3/linux66-sd/vendor-mount` (the three `/vendor` mounts) takes the `vendor` partition, else the old image still at
  offset `0x2b3000` of the grown `stack` partition (read-only loop, nothing written at boot). The `update66.sh` of this
  release, at the next web update, moves the old image to `vendor` before anything else (RAM copy, test mount,
  `flashw` with backup on the card, read-back, md5 against the old place), refuses a package whose `c66.img` carries
  the old table (web downgrade: SD card only), and refuses a `stack.sqfs` that would overwrite an image that cannot
  move (an image of an install before 3.0.1-rc35, larger than 128 KiB). `install66.sh` checks `vendor.sqfs` against
  the running kernel's partition; `restore-stock.sh` cuts `stack` / `vendor` by the running table (both cover
  `0x43b000`-`0x7ee000`). Tests: `tests/test_flash_f6.py`, `test_flash_budget.py`, `test_isp_from_stock.py` (F6).
- **Which image wins** when both places hold one (review of 01/12): the newer `mkfs_time` (an SD install on F6 makes
  a newer one, never overwritten by the move; a stale image left at `0x7ce000` by an SD downgrade is older and gets
  replaced); equal times = a copy, which must be byte-identical (a half-written copy does not count). DEV audit of
  01/12: the time is the camera's clock when `install66.sh` made the image, so it counts only when both times are
  after 2025-01-01 (a set clock); an SD install made before NTP (1970) keeps the vendor partition, never replaced by
  the old image (`vendor-mount` TIME_SET, `update66.sh` `vendor_moved`, `tests/test_flash_f6.py`). The move also
  saves the image itself to `tc100-3/backup/vendor-image-*.sqfs`; `vendor-*.bin` backups are never pruned. The
  squashfs header is read with `od -d` (16-bit words), the one `od` form busybox accepts with and without
  `CONFIG_DESKTOP` (`-t` and `-D` are not in both: checked on 01/12).
- **Limit:** on an F6 camera whose image was not moved yet, an *older* SD package (trial, rescue user space) or an old
  `stack` written back by hand mounts only the `vendor` partition, empty there: no flash `isp.conf`, it falls back to
  the card's copies. A web update from this build (step 3) ends that state.
- **Way back:** install from the SD card (writes every partition with the card kernel's table, in both directions).
- **Checked off the camera on 01/12:** GitHub CI and kernel build of `DEV` (`00e1d2a1`) green; local kernel build: the
  DTB has `stack` `0x43b000` `0x393000`, `vendor` `0x7ce000` `0x20000`, the rest unchanged; a `c66.img` made from it
  (1 817 276 bytes, under the oldest `0x1ce000` start command) holds `partition@7ce000` and not `partition@6ee000`;
  `tests/docker/f6-e2e.sh` (privileged container, real squashfs, real loop devices, busybox applets): old layout,
  update by the old script with the image read in place, move, N+1 stack over the old place, half-written move then
  retry, `isp.conf` md5 right at every step. Not checkable off the camera: `flashcp` on the real MTD, the boot of the
  old initrd with the new kernel, the camera's own busybox build.
- **Test, one camera (owner present, his agreement before the update):**
  1. Before: note `cat /proc/mtd`, `md5sum /vendor/isp.conf`, a picture.
  2. Web update to this build (by the camera's 3.2.x `update66.sh`). After the restart: `cat /proc/mtd` shows
     `stack 00393000`, `vendor 00020000`; the console / `dmesg` line "vendor image mounted (legacy)"; same
     `md5sum /vendor/isp.conf`; picture on both streams; day / night switch.
  3. A second web update (the same package again is enough): the log has "sensor tuning moved to the vendor
     partition" (and a `vendor-*.bin` backup on the card); after the restart "vendor image mounted (vendor)", same
     md5, picture.
  4. A web update with a package of before F6 (3.2.3-rc2): refused, "flash layout of before F6", nothing written.
  5. SD trial with this card on a camera still on its stock firmware: the sensor tuning is found (`isp-from-stock`).
- **Pass:** picture after every restart with the same `isp.conf` md5, no step writes anything outside the four
  partitions it names, the downgrade refused. Then the next release raises `STACK_MAX` to 3747840.
- **2026-12-05 (IPCAM1 / `.24`, `DEV` `3.3.0-dev1` SD trial `47350469275`, read-only F6 DT + `vendor-mount` check, zero flash writes):**
  `/proc/mtd` confirmed the new F6 table (`mtd5: 00393000 "stack"`, `mtd6: 00020000 "vendor"`, all other partitions
  unchanged); `/dev/loop0` mounted `.24`'s legacy vendor squashfs read-only on `/vendor` (`isp.conf` `69,548` B, md5
  `926b0a2ab209074a9c8f1c6f44c74946`); video `HEALTHY` (`cap 122 / enc 122`, 2 clients, `0` drops).
- **2026-12-05 (IPCAM2 / `.11`, `DEV` `3.3.0-dev1` flash `47350469275`, owner agreement, SSH full backup first): PASS (steps 1–2).**
  Updated from `3.2.3-rc2` (`0x2b3000` `stack`) via `update66.sh` (`UPDATE66_NOBACKUP=1`, no SD card) -> rebooted cleanly
  in `51.67 s` (`mode=flash`, `MemAvailable: 16,364 kB`): `/proc/mtd` shows `mtd5: 00393000 "stack"` and
  `mtd6: 00020000 "vendor"`, `/dev/loop0` mounted legacy vendor squashfs read-only on `/vendor` with unchanged md5
  `926b0a2ab209074a9c8f1c6f44c74946`, `ampdu_tx=N`, `pause_wait=N`, `i2c_reset=Y`, `isp_pause_count=0`, `tc100-fetch`
  HTTPS `200` (`clean_no_fallback`), `tc100_rtsp` `HEALTHY` (2 clients, `cap 119 / enc 119`, `0` drops), HTTPS `302`,
  `UPDATE_REQUIRE_SIG=1` preserved. Re-updated to `afd0277c` (`47527365751`), `up 46 min`, `16,932 kB` free, `HEALTHY`.
- **2026-12-05 (IPCAM1 / `.24`, `DEV` `3.3.0-dev1` flash `47527365751`, owner agreement, SSH full backup + `install66.sh`): PASS (full native F6 flash install).**
  Built fresh `< 128 KiB` `vendor.sqfs`, wrote & double-verified `vendor`, `stack`, `kernel`, `initrd`, preserved flash
  `cfga`/`cfgb` settings (`IPCAMERA1`, original SSH host key, `HTTPS=1`, `UPDATE_REQUIRE_SIG=1`), renamed `c66.img` ->
  `c66.img.installed` and booted from SPI flash (`flashroot=1`) in `50.42 s` (`MemAvailable: 16,760 kB`): `/proc/mtd`
  shows `mtd5: 00393000 "stack"` and `mtd6: 00020000 "vendor"`, **`/dev/mtdblock6` mounted directly on `/vendor`**
  (unchanged md5 `926b0a2ab209074a9c8f1c6f44c74946`), `ampdu_tx=N`, `pause_wait=N`, `i2c_reset=Y`, `isp_pause=0`,
  `gpio-check.sh read` OK, `tc100_rtsp` `HEALTHY` (2 clients, `0` drops), HTTPS `302`.

### VI-GPHYS — `AK39_VI_G_PHYS` refuses a buffer that is not MMAP instead of an oops (`[vi-gphys]`, kernel patch 0030, branch `DEV`) — passed (validated on hardware for 3.3.0: CHANGELOG [3.3.0] "Kernel patches 0027-0030 (validated on hardware)"); step 3 (refused USERPTR case, probe added 2026-12-07) still to run

- **What:** audit 2026-12-03 AU-07. The private ioctl `AK39_VI_G_PHYS` (`vi_default`, patch 0006) read the plane's
  DMA address through `vb2_dma_contig_plane_dma_addr()`, which dereferences the plane cookie without a check. After a
  `REQBUFS` with USERPTR or DMABUF memory a buffer has no plane memory until `QBUF`: NULL dereference with `vdev->lock`
  held, and the video device stayed locked until a reboot (root only). Patch 0030 returns `-EINVAL` unless the queue
  uses MMAP memory and the plane has its memory (`vb2_plane_cookie()` not NULL). USERPTR and DMABUF capture stay
  accepted (their removal is a later, separate change). `tc100_rtsp` and the `h265enc` tools use MMAP: unchanged for
  them. Compiled by CI and by `local-ci.sh kernel` only, never run. One kernel change at a time: after AMPDU-DEFAULT,
  not in the same boot test.
- **Switch / way back:** none (a switch back to a NULL dereference would serve nothing); boot the previous CI kernel
  from the SD card.
- **Test (SD kernel in RAM, nothing written to the flash):**
  1. Boot the SD kernel of the `[vi-gphys]` run; check `/proc/cmdline`. `/tmp/logs/tc100_rtsp.log` shows four lines
     `direct capture: buffer N at 0x... (... bytes, from the driver)`, no `copy mode`; picture on both streams and a
     snapshot.
  2. `sh /tmp/recette.sh --out /tmp/r --only AUDIT-1116-KERNEL --disruptive` (`stream-cycles`: 20 stop/start cycles)
     and one day/night switch: the four `direct capture` lines come back at each start; `dmesg` without an oops.
  3. Optional, the refused case, with the probe `vi-gphys-probe` (source `v3/dev/vi_gphys_probe.c`, built by CI into the
     test pack: `tc100test/vi-gphys-probe` of the `[vi-gphys]` run, next to `tc100_rtsp`; never in the flash image; it
     only opens `/dev/video0` and issues ioctls). Copy it to the SD card (`tc100test/`, `/mnt/tc100test/` on the camera), then:
     ```sh
     sh /mnt/controlscripts/rtsp-h26x stop            # the probe refuses to run while tc100_rtsp holds /dev/video0
     /mnt/tc100test/vi-gphys-probe --mmap             # control, MMAP queue: G_PHYS succeeds
     /mnt/tc100test/vi-gphys-probe                    # USERPTR (then DMABUF) queue: G_PHYS refused
     echo "exit $?"; dmesg | tail -30                 # no oops
     sh /mnt/controlscripts/rtsp-h26x start           # the video server starts normally
     ```
     Expected: `PASS: G_PHYS on an MMAP queue: buffer 0 at 0x... (... bytes)`; then `PASS: G_PHYS refused on a USERPTR
     queue (EINVAL)` and either `PASS: ... DMABUF queue (EINVAL)` or `SKIP: DMABUF not supported by REQBUFS (...)`;
     exit code `0`; `dmesg` without an oops; four `direct capture` lines in `/tmp/logs/tc100_rtsp.log` after the start.
     `FAIL:` lines say what came back (`0` or another errno). If the program prints no verdict and does not return,
     the kernel has oopsed (patch 0030 missing or wrong): `dmesg | tail -50`, report it, reboot. On the old kernel
     (without 0030) this is exactly the crash the patch fixes: only run it on the `[vi-gphys]` kernel.
- **Pass:** direct capture from the driver at every start, 20/20 cycles, no oops; step 3 (if run) `EINVAL` and the
  video still works without a reboot.
- **2026-12-05 (IPCAM1 / `.24`, `DEV` `3.3.0-dev1` SD trial `47350469275`, steps 1–2):** MMAP direct capture
  (`direct capture: buffer 0..2 at 0x83300000..0x83b00000 (3460096 bytes, from the driver)`) running cleanly;
  `stream-cycles` **`20/20 PASS`**, `0` oops across all 70 cycles. (Optional step 3 USERPTR ioctl check remains open.)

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
- **2026-12-05 (IPCAM2 / `.11`, `gpio-check.sh read` control check — fixed to use read-only `devmem`):** `dd if=/dev/mem`
  returned `registers not readable` on ARM MMIO; fixed `rd32()` to use 2-arg read-only `devmem "$1" 32` when `MEM=/dev/mem`
  (falling back to `dd` for host tests). Live re-run on `.11` (`3.3.0-dev1` flash) decoded all registers cleanly:
  SYSCTRL `4200031c 00000000 00000000 00000000`, banks 0/1/2 `dir 0008e800/00028000/00030000`, and all TC100 pins
  (`10 in=1`, `14 out=1`, `15 out=0`, `19 out=0`, `47 out=0`, `49 out=1`, `80 out=0`, `81 out=0`), LEDs `blue`/`ir`/`red`,
  `IR-cut state file: 1`. Host tests: `tests/test_gpio_check.py` (11 tests OK).

### INSTALL-LOCK — the SD install and the restore to stock hold the update lock; SD format keeps the stock backup (`[install-lock]`, audit 2026-12-03 AU-06, AU-11) — to test (one camera, SD trial)

- **What:**
  - AU-06: `v3/install/install66.sh run` and `v3/install/restore-stock.sh` (by hand, or `RESTAURER.txt` through
    `auto-install.sh` at boot) take the flash-write lock of the web update, `/tmp/update66.running` (directory with
    `pid` and `ts`, `v3/install/flash-lock.sh`), before anything is stopped or written, and release it on every exit
    (EXIT trap, INT / TERM). The web restart and shutdown, the reset button, the scheduled-reboot cron line and a web
    update therefore refuse while they run (`scripts/update-locked.sh`; stale after 30 min without a step, the `ts` is
    renewed before each partition). Both stop the same services as `update66.sh` first: `install66.sh` now also stops
    the housekeeper and `web-guard`; `restore-stock.sh` stops everything (housekeeper, `web-guard`, recording, motion,
    day / night (halt), RTSP, MQTT, ONVIF, crond, the button watcher) and puts crond and the button back at the end.
    Both restart the button only if it ran before (a button turned off by the user stays off).
    What is written, the offsets, the backups and the order of the writes are unchanged. `--check` and `check` take
    nothing. `flashinstall.cgi` and `wizard.cgi` keep `/tmp/install66.running` for their status.
  - AU-11: `scripts/sd-format.sh` (Settings -> SD card -> Format) refuses a card that holds the backup of the stock
    firmware made by `stock-hook.sh`: `tc100-3/backup/flash-stock.bin` or `env-stock.bin`, or a `flash-stock.bin` at
    the root or in `tc100-3/`; the message names the file. The partition backups of updates and installs
    (`tc100-3/backup/<partition>-<date>.bin`) do not block. A card that is not mounted on `/mnt/sd` as vfat / exfat
    is mounted read-only on a private directory under `/tmp` for the same check, then unmounted (trap); a card that
    does not mount (new, corrupt, NTFS, ext4) is formatted; no card device: refused as before.
- **Switch:** none (safety checks). Revert: the previous build.
- **Test (IPCAM1 in SD trial, `ESSAI.txt`; the install itself only with the owner's agreement):**
  1. Settings -> Install to flash (or `sh /mnt/v3/install/install66.sh run`): while it writes,
     `cat /tmp/update66.running/pid` is the pid of `install66.sh`, `ps` shows no `housekeeper`, `web-guard.sh run`,
     `crond` nor `button-watch`; the web Reboot answers `UPDATE_RUNNING`, the Install page still shows `running` and the
     log. The install ends with the restart from the flash as before.
  2. Without writing: `mkdir /tmp/update66.running` by hand, then `install66.sh run` stops at once with `another
     flash write is under way` (no service stopped, `install66.log`); `rmdir /tmp/update66.running`.
  3. Restore to stock, only if the owner wants this camera back on stock (it rewrites the flash): with `RESTAURER.txt`,
     a web Reboot during the ~10 min answers `UPDATE_RUNNING`; `STATUS.txt` ends with `RESTORED` and the camera starts
     its stock firmware.
  4. SD format (flash mode, a card with `tc100-3/backup/flash-stock.bin`): Format is refused with "holds the backup of
     the original firmware (tc100-3/backup/flash-stock.bin)"; after *Eject* (card unmounted) it is still refused, and
     `mount | grep sd-format` shows nothing afterwards. A spare card with only `DCIM` and update backups
     (`stack-*.bin`) is formatted; a spare card formatted ext4 or NTFS on a PC is formatted too.
  5. With the reset button turned off (`button-actions` stopped, its Boot toggle off): when step 3 is run, the button
     is still off after `restore-stock.sh` ends (`sh /mnt/controlscripts/button-actions status` prints nothing); with
     the button on, it is running again. Host tests cover both cases for `install66.sh` and `restore-stock.sh`.
- **Pass:** 1, 2 and 4; 3 when it is run. Host tests: `tests/test_install_lock.py`.

### HTTPSD-1203 — HTTPS front: slow requests, lockout rotation, chunked bodies, client address of the CGIs (`[httpsd-1203]`, audit 2026-12-03 AU-02, -03, -04, -15) — to test (one camera, `main`)

- **What:**
  - AU-02, `src/httpsd/tc100_httpsd.c`: a request whose headers are not complete 10 s after their first byte is
    answered `408` and closed (absolute, not renewed by each read; before, a partly received request never expired
    and one LAN host sending 1 byte on 4 connections blocked HTTPS for good). A free slot goes to any address, as
    before. With every slot taken, a per-address share of half the slots applies (`HTTPS_MAX_CONNS` 4 by default ->
    2, 8 -> 4): a new connection from an address under its share closes the oldest *idle* keep-alive connection
    (nothing received, nothing buffered, no partly read TLS record) of an address over its share; an address at or
    over its share may only close its own oldest idle one; otherwise it is refused as before. So one host can no
    longer keep every slot against the others with idle connections, and stalled header senders are cut at 10 s.
    The 30 s idle keep-alive limit is unchanged.
  - AU-03, `src/httpsd/httpsd_http.h`: the 401 lockout (`WEB_LOCKOUT=1`) never evicts a locked address; when all 64
    entries are locked, addresses outside the table are refused for 5 min (the rule of httpfront `lock_note`); the
    windows run on `CLOCK_MONOTONIC` (an NTP step no longer moves them). Before, 65 rotating addresses guessed
    without limit.
  - AU-15: a request with `Transfer-Encoding: chunked` gets `411 Length Required` and close (its body was dropped and
    read as a new request: 400, the upload lost without a message). Browsers send `Content-Length`.
  - AU-04: over HTTPS the CGIs saw `REMOTE_ADDR=127.0.0.1` for every client (shared rate limits of `func.cgi`, the
    3-per-300 s reboot limit, `audit.log` `ip=127.0.0.1`). busybox httpd 1.37 passes every request header to the CGIs
    as `HTTP_<NAME>` (checked in the Buildroot source, `networking/httpd.c`), so `www/cgi-bin/func.cgi` now takes
    `HTTP_X_FORWARDED_FOR` as `REMOTE_ADDR` only when the TCP peer is `127.0.0.1` and the value is a dotted quad;
    httpsd strips every spelling of the client's own `X-Forwarded-For` that busybox would map to that variable
    (`X_Forwarded-For`...) and adds the real peer. httpfront no longer applies `PERIP` (8) to 127/8 (`MAXKIDS` 16 still
    bounds it).
- **Switch off:** `HTTPS=0` in `boot.conf` (Services page: HTTPS) turns the whole proxy off; no separate switch for
  the fixes. The CGI part only acts on requests from 127.0.0.1 that carry the header (plain HTTP on port 80 from the
  LAN is unchanged).
- **Test (one camera, after the update):**
  1. The web UI over `https://<camera>/` in Chrome and Safari/Firefox: every page, the live view, a settings save, a
     firmware-page upload of a small file (or `curl -k -F`); devtools Network shows no failed request.
  2. From a LAN host: `for i in 1 2 3 4; do (printf 'G'; sleep 30) | openssl s_client -quiet -connect <camera>:443 & done`
     (`HTTPS_MAX_CONNS=4`: every slot taken); within ~11 s each gets `HTTP/1.1 408 Request Timeout`, after which the
     web UI over HTTPS from **another** host loads. Then open the web UI over HTTPS on host A, leave it idle, and
     load it from host B: B loads (it takes an idle connection of A).
  3. `curl -k -H 'Transfer-Encoding: chunked' --data-binary @/etc/hostname https://<camera>/cgi-bin/action.cgi` ->
     `411`.
  4. A reboot from the web UI over HTTPS: `/tmp/log/audit.log` and the reboot reason say the browser's LAN address,
     not `127.0.0.1`; `curl -k -H 'X-Forwarded-For: 1.2.3.4'` / `-H 'X_Forwarded-For: 1.2.3.4'` over HTTPS still log
     the real address; over plain HTTP the header is ignored.
  5. With `WEB_LOCKOUT=1`, 10 wrong logins over HTTPS from one address -> its HTTPS connections are refused for 5 min;
     the right password from another address works.
- **Pass:** 1-5 as described, `/tmp/logs/https-server.log` without new errors, CPU and PSS of `tc100-httpsd` as
  before (~0.2 % / ~1 MB). Host tests: `src/httpsd/httpsd_test.c` (via `tests/test_httpsd.py`), `tests/test_httpsd.py`
  `HttpsdAudit1203Tests`, `tests/httpsd_interop.py` (real binary: one address uses all 6 free slots, then its own
  oldest idle one; a second address gets in on a full table by taking an idle connection of the first; trickled
  headers on every slot refuse the second address, then 408 after ~10 s; 411; forwarded spellings stripped).
- **Not changed:** a slow request *body* (Content-Length announced, sent slowly) is still bounded only by the 30 s
  inactivity limit and the per-address share (done in `HTTPSD-1204`).
- **2026-12-05 (IPCAM2 / `.11`, `main` `b1513fcb` flash): PASS (steps 2 partial-hdr, 4 audit IP).** 1-byte partial
  header (`"G"`) over TLS returned `HTTP/1.1 408 Request Timeout` in `10.32 s`; `/tmp/log/audit.log` logged real LAN IP
  `<client address>` (not `127.0.0.1`) for HTTPS POSTs (`action.cgi`, `configeditor.cgi`). (Steps 3 `411` chunked & 5
  `WEB_LOCKOUT=1` remain open.)

### FIX-1208 — update check with -rc versions; long ntfy messages (`[fix-1208]`, `main`) — to test (one camera)
- **What:** `update-check.sh` compares versions like `update.cgi` (rcN older than its release); `notify.sh` cuts the ntfy
  title (200 bytes) and message (1500 bytes) so `tc100-fetch` never refuses the header, and refuses an over-long
  credential once with a log line instead of a silent failure.
- **Test:** (1) on a camera running an -rc build, Settings → Update → check: the release of the same number is offered,
  an older one is not; (2) with ntfy on, a motion alert whose message is made very long (a long camera name) arrives,
  cut, accents intact.
- **Pass:** 1-2; host test `tests/test_update_check_ver.py`.

### TELEGRAM-FETCH — Telegram works with tc100-fetch alone (`[telegram-fetch]`, `main`) — to test (one camera, flash, no SD card)
- **What:** `bin/telegram` used `curl -F` (picture, file) and `--data-urlencode` (message); `tc100-fetch` hands those to
  the real curl, which 3.4.0 removed from the flash: on a camera without a card every Telegram message, picture and
  bot reply failed (`/tmp/logs/tc100-fetch.log` shows the hand-over). Now: message = JSON (`-H` + `-d`), picture and
  file = multipart body built by the script and sent with `--data-binary @file`; the exit status is the request's.
- **Switch:** none (fix). Way back: the previous package.
- **Test (Telegram configured in Settings → Integrations, no SD card):** (1) Settings → Telegram test message arrives,
  with an accented character and a quote; (2) a motion alert with picture arrives (`TELEGRAM_NOTIFY_ENABLE=1`);
  (3) the bot answers `/snap` with a picture and `/mem` with text; (4) `/tmp/logs/tc100-fetch.log` has no new line
  about handing over to curl; no `.telegram-*` file left in `/tmp`.
- **Pass:** 1-4; host test `tests/test_telegram_bin.py`.

### HTTPSD-SERIAL — HTTPS certificate serial always minimally encoded (`[httpsd-serial]`, `main`) — to test (one camera)
- **What:** `tc100-httpsd` generated an 8-byte random serial with only bit 7 cleared: 1 time in 256 it started with 0x00
  followed by a byte below 0x80, a non-minimal DER INTEGER. Mbed TLS (the camera) accepts it; OpenSSL (Python, curl) and
  Go (go2rtc) refuse the certificate. Found by the review of the Mbed TLS 4 phase A (intermittent `[X509] PEM lib` in
  `tests/httpsd_interop.py`). Now bit 6 is set too (`httpsd_serial_fix`), and a stored certificate whose serial is not
  minimal is made again at start (log line `renewing the certificate ... not minimally encoded`).
- **Switch:** none (fix). Way back: the previous package.
- **Test:** (1) after the update, `openssl x509 -in /mnt/config/https-cert.pem -noout -serial` (or from a PC:
  `openssl s_client -connect CAMERA:443 </dev/null | openssl x509 -noout -serial`): the first hex digit is 4 to 7 for a
  certificate made by this build; (2) `curl -k https://CAMERA/` and go2rtc over HTTPS, if used, connect; (3) the
  certificate is kept across a restart (no new browser warning) unless its serial was a bad one, then it is made once.
- **Pass:** 1-3; host test `httpsd_test` (`test_serial_encoding`).

### HTTPSD-1204 — HTTPS front: less resident RAM per connection, deadline for a slow request body (`[httpsd-1204]`, AU-24, AU-19 b) — to test (one camera, `main`)

- **What:**
  - AU-24, `src/httpsd/tc100_httpsd.c`, `httpsd_http.h`: a connection slot was ~59 KB and the `memset` of the whole
    slot at every accept made all of it resident. Now the three buffers are last in `struct conn`, accept zeroes only
    the fields above them (~1 KB), and a closed slot gives the whole pages of its buffers back to the kernel
    (`madvise(MADV_DONTNEED)`, they read as zero when touched again), so an idle slot holds no buffer page. Sizes:
    `ibuf` 17 -> 16 KiB (only 16 KiB was ever read into it), `obuf` 20 -> 16 KiB (response headers stay limited to
    16 KiB; a body piece is now one full 16 KiB TLS record instead of 16 + 4 KiB), `txbuf` 20.5 -> 17 KiB (largest
    rewritten request header + 160-byte tail, a body piece + chunk framing; compile-time asserts). Host build
    (x86_64): `sizeof(struct conn)` 59936 -> 51240 bytes, zeroed at accept 59936 -> 1064. Behaviour unchanged except
    that a backend response header near 16 KiB with more than ~860 bare-LF lines now gets 502 (before ~4400; real
    CGI headers are a few lines).
  - AU-19 (b): a request body announced by `Content-Length` must arrive within 10 s + 1 s per 32 KiB, counted from the
    end of the headers (absolute, not renewed by each read): 408 and close otherwise, the backend connection is
    closed first (the CGI sees a short body). 12 MiB (update.cgi `MAX_BYTES`): 394 s, i.e. an average of 32 KiB/s;
    a firmware package at 200 KB/s takes ~63 s. The 30 s inactivity limit is unchanged.
  - Not done: a smaller Mbed TLS output buffer (16 KiB in + 16 KiB out per connection, heap). `MBEDTLS_SSL_OUT_CONTENT_LEN`
    is compile-time in the shared Buildroot `mbedtls` package (also used by `tc100-whep`, DTLS); the run-time
    options (max_fragment_length, record_size_limit) are asked by the client, which browsers do not do, and
    record_size_limit is TLS 1.3 only in Mbed TLS 3.6.
- **Switch off:** `HTTPS=0` in `boot.conf` (the whole proxy); no separate switch.
- **Test (one camera, after the update):**
  1. Before and after the update, with the web UI open over HTTPS on two browsers for 5 min (live view, settings
     pages): `grep -E 'VmRSS|RssAnon' /proc/$(pidof tc100-httpsd)/status` and `Pss` from
     `/proc/$(pidof tc100-httpsd)/smaps_rollup`; then close the browsers, wait 35 s, read them again.
  2. A firmware upload over HTTPS from the web UI (Firmware page, a real 3.2.x package of ~10-12 MB) over Wi-Fi:
     accepted and staged as over HTTP, no 408; the time it took.
  3. From a LAN host: `(printf 'POST /cgi-bin/action.cgi HTTP/1.1\r\nHost: x\r\nContent-Length: 1000\r\n\r\n';
     while sleep 1; do printf y; done) | openssl s_client -quiet -connect <camera>:443` -> `HTTP/1.1 408 Request
     Timeout` after ~10 s, then the connection closes.
  4. The checks of `HTTPSD-1203` 1 (every page, live view, settings save) still pass.
- **Pass:** 1: RSS/PSS after the update lower than before at the same load, and lower again after the browsers are
  closed (the freed slots' buffers given back); 2 and 3 as described, 4 unchanged; `/tmp/logs/https-server.log`
  without new errors, CPU of `tc100-httpsd` as before. Host tests: `src/httpsd/httpsd_test.c`
- **2026-12-05 (IPCAM2 / `.11`, `main` `b1513fcb` flash, memory & CPU check):** `tc100-httpsd` measured `Rss: 1564 kB`,
  `Pss: 988 kB`, `0.0 %` idle CPU in `cpu-profile.sh 30`; safe `recette.sh` (`21 PASS / 0 FAIL / 55 SKIP`, `716 s`,
  `GLOBAL config-unchanged PASS`) clean. (Steps 2–3 slow body `408` & multi-browser idle drop remain open.)
  (`test_body_deadline_and_buffers`), `tests/test_httpsd.py` (`test_1204_resident_buffers_and_body_deadline`),
  `tests/httpsd_interop.py` (`test_large_post_echo_keepalive`: 300 KB both ways twice on one keep-alive connection;
  `test_slow_body_cut_with_408`: 408 after ~10 s).

### FAILCOUNT Failure totals of the video server over a day: STAT, /tmp file, memory-hourly.csv (`[failcount]`) — `to test` (both cameras, 24 h or more)

- **What:** measurement only, no behaviour change. `src/tc100rtsp/tc100_rtsp.c` counts since the process start
  `pic_fail` (every encoder call without a picture, main and sub), `enc_reopen` (core reset and encoder reopened after
  5 failures in a row), `cap_stall` (stall exit), `dq_err` (DQBUF errors), `sub_off`, `exit3` (every status-3 exit), and
  `starts`. The totals of the boot (earlier processes included) are appended to the end of the `STAT` line (old fields
  unchanged) and kept in `/tmp/tc100_rtsp.counters` (one line, temp + rename, written only when a STAT tick sees a
  change and at exit; no flash write). `scripts/memwatch.sh` adds the seven values at the end of `memory-hourly.csv`
  (columns `rtsp_starts,pic_fail,enc_reopen,cap_stall,dq_err,sub_off,exit3`); `stability.csv` is unchanged.
- **Switch to turn it off:** none needed (a few integer increments, one 100-byte write to RAM when a counter moves);
  `MEMWATCH=0` stops only the CSV copy.
- **Test:** (1) after the install, `cat /tmp/tc100_rtsp.counters` shows `starts=1 pic_fail=0 ...` and the last
  `STAT` line of `/tmp/logs/tc100_rtsp.log` ends with the same numbers. (2) `kill -TERM $(pidof tc100_rtsp)`: the
  watchdog starts it again; the file then shows `starts=2` and the other totals unchanged (`exit3` stays 0: a TERM is a
  clean stop, not a status-3 exit). (3) Run 24 h or more on both cameras (.11 and .24), then read the last row of
  `/mnt/sd/logs/memory-hourly.csv` (and `uptime`): that is the window. Use the numbers as the evidence for the
  AUDIT-1116-VENCIRQ, AWB-NIGHT and DN-FLAP verdicts over a day.
- **Pass:** the file and the STAT tail are present and agree; the TERM test gives `starts` +1 with the totals kept; the
  hourly rows carry the seven columns and grow without gaps over the run; `/tmp/tc100_rtsp.counters` is rewritten only
  when something changed (its mtime does not move every 5 s on a quiet camera); no change in frame rate, bit rate or CPU.
- **Results:** (testers write here)
  - **2026-11-29 (`.24` `11h25` + `.11` `8h09` overnight on `3.2.1` flash, plus safe `recette.sh`):** `STAT` tail and `/tmp/tc100_rtsp.counters` agree on both (`pic_fail=0`, `enc_reopen=0`, `cap_stall=0`, `dq_err=0`, `sub_off=0`, `exit3=0`), `memory-hourly.csv` populated with all 7 failure columns (`0` errors). (24 h window still open.)
  - **2026-11-30 (24 h window reached):** IPCAM1 up 33 h 49 min, `tc100_rtsp` 21 h 49 min without a restart; IPCAM2 up 30 h 33 min, 21 h 52 min; `starts=3` (the bench of 29/11) and every failure total `0` on both; counters file not rewritten since 29/11 11:01 / 10:59 UTC (quiet camera). Bench: `counters-stat`, `counters-term` 10/10, `MEMWATCH files` (seven columns, 34 and 31 rows) PASS on both. [recette-2026-11-30.md](recette-2026-11-30.md).

### HARDEN Stack protector and full RELRO in the free programs (`[harden]`) — `to test` (one camera, 24 h, then both)

- **What:** build change only, no new setting on the camera. The musl programs (`tc100_rtsp`, `tc100-onvifd`,
  `tc100-mqttd`, `tc100-supervisord`, `tc100-logfwd`, `rwconf`, `libnetacl-musl.so`; `src/musl.mk`) are built with
  `-fstack-protector-strong` and `-Wl,-z,relro,-z,now`; the freestanding `httpfront`, `tc100-mdnsd` and `isp_flip`
  with `-fstack-protector-strong` and their own canary (`src/ssp-freestanding.h`, taken from `AT_RANDOM` in `_start`).
  A function with a local array now checks a random canary before it returns, and the GOT of the musl programs is
  read-only after loading. Cost: +3.7 KB in `stack.sqfs` (flash-budget.md "Hardening"); about 4 to 8 instructions per
  call of an instrumented function. In `tc100_rtsp` that includes per-packet and per-frame functions (`send_nal`,
  `send_pkt`, `rtp_out`, `sg_pkt`, `pace_udp` (removed 2026-11-24, audit), `now_us`, `q_push`, `live_frame`, `mdct`, `aec_process`, `md_frame`,
  `akuio_wait_irq`), so the CPU check below matters. `_FORTIFY_SOURCE` is not used (musl has no fortified headers).
- **Switch to turn it off:** a build switch, not a camera setting: the CI input `harden` = off (Actions, "Run
  workflow" of `build-kernel-linux66.yml`), or `HARDEN=0` for `make` / `sh tests/docker/local-ci.sh cross`. The
  build of `36042d9` (the commit before) is the same firmware without it. Install either by web update.
- **How a hit shows:** a musl program prints nothing and dies of `SIGILL` (musl's `__stack_chk_fail`): "Illegal
  instruction" in the log of whoever started it (`/tmp/logs/tc100_rtsp.log`, the supervisor log, `logread`), then a
  restart by the watchdog or the supervisor (`starts` of `/tmp/tc100_rtsp.counters` goes up, FAILCOUNT). The
  freestanding programs print `*** stack smashing detected ***` to stderr and die of `SIGABRT`.
- **Test:**
  1. Before the update, on the camera that will run it: note `top -b -n 1 | head -20` three times one minute apart,
     the last `STAT` line of `/tmp/logs/tc100_rtsp.log` (frame rate, bit rate) and `/tmp/tc100_rtsp.counters`.
  2. Install the `[harden]` build by web update; after the reboot the web UI shows the new build.
  3. Boot: all services up (Services page), `dmesg` without errors.
  4. Stream 24 h: one RTSP client on the main stream (VLC or Frigate) and the sub stream, with audio (`-a 1`), and a
     recording on the SD card if one is fitted.
  5. Web UI: log in, Live (WebRTC and MP4), Settings (save one value), Day/night page, Records, update page (open only).
  6. ONVIF: discovery from a client (ONVIF Device Manager or Home Assistant), profile, snapshot and one settings
     read; one wrong password (the lockout path).
  7. MQTT: the broker sees the health and status messages; Home Assistant entities answer one command (e.g. the IR
     mode); `tc100-mqttd` keeps its connection over the 24 h.
  8. ssh from the LAN (dropbear, filtered by `libnetacl-musl.so`), and a refused connection from outside the allowed
     networks if one can be made; `telnet`/`ftp` if enabled.
  9. mDNS: `ping <name>.local` from the LAN.
  10. Picture orientation: Settings -> Picture -> flip on, then off (`isp_flip`).
  11. After 24 h: `top -b -n 1 | head -20` three times as in step 1, the last `STAT` line, `/tmp/tc100_rtsp.counters`,
      `grep -ri "stack smashing\|illegal instruction" /tmp/logs /mnt/sd/logs 2>/dev/null; logread | grep -i "smash\|illegal"`.
- **Pass:** no `stack smashing detected` and no `Illegal instruction` in any log; no crash or restart that was not
  asked for (`starts` of the counters file and the supervisor's restart counts unchanged over the 24 h, no reboot);
  every step 3-10 works as before; `top` shows the same CPU for `tc100_rtsp`, `tc100-onvifd`, `tc100-mqttd` and
  `httpfront` as before the update (within the usual spread of the three readings), same frame rate and bit rate.
- **If it fails:** a canary hit is a real memory bug that the old build hid: keep the log line and the program name,
  go back to the `36042d9` build (or a `harden` = off build), and report the steps that led to it.
- **Results:** (testers write here)
  - **2026-11-29 (`.24` `11h25` + `.11` `8h09` overnight on `3.2.1` flash, safe `recette.sh`):** `HARDEN smash-illegal PASS` on both cameras (`stack smashing` / `illegal instruction`: `0`), `health.cgi` shows `0` service restarts on both, `tc100_rtsp` PSS `717–803 kB` / `tc100-httpsd` PSS `1201–1218 kB`.
- **2026-11-30 (24 h window reached on both, same uptimes as FAILCOUNT):** `stack smashing` / `illegal instruction`: 0 on both; no unasked restart (the one `tc100-mqttd` restart on IPCAM2, 29/11 11:42 UTC, was the MQTT admin-command check of that day); `top`: `tc100_rtsp` 14-21 %, the other services 0 %. Steps 5-10 (web UI, ONVIF client, Home Assistant, flip) were not exercised by hand. [recette-2026-11-30.md](recette-2026-11-30.md).

### AWB-05-SAVED Instant manual white balance from saved gains (`[awb]`) — `to test`

- **What:** `src/tc100rtsp/tc100_rtsp.c` (`awb_state_save`, `awb_state_load`, `awb_hw_init`): `/mnt/config/awb.state` now stores `ex_r ex_b mwb_r mwb_g mwb_b bw_want timestamp` (backwards-compatible with 2-number files). When `awb_hw_init()` finds recent (`<= 6 h`, or pre-NTP boot with wall-clock `awb.state`) manual gains from the same day/night mode (`sbw == bw_want`), it enters ISP manual mode (`ISP_SET_WB_TYPE=0`, `ISP_SET_MWB`) immediately instead of running 10 s of ISP automatic mode (`AWB_MANUAL_AFTER`). Falls back to the 10 s auto warmup when missing, stale, or day/night differs.
- **Switch to turn it off:** `RTSP_AWB_STATE=0` (disables loading/saving `awb.state`) or `RTSP_AWB_MANUAL=0` (keeps ISP automatic mode).
- **Test:** On a camera with `awb.state` written after settling in day mode, run `controlscripts/rtsp-h26x restart` and check `/tmp/logs/tc100_rtsp.log` for `white balance: ISP in manual mode from saved gains` at startup, then check a snapshot within the first 5 s.
- **Pass criteria:** Immediate manual mode from saved gains on restart in the same day/night mode (no 10 s auto color shift); 10 s auto fallback when `awb.state` is removed or stale.

### AWB-NIGHT AWB-05 hands white balance back to the ISP at night (`[awb-night]`) — passed (1)-(2) on both cameras, (3)-(4) to test

- **What:** `src/tc100rtsp/tc100_rtsp.c` (`awb_night_pause`, `awb_day_resume`, `post_awb_sample`, `awb_state_load`,
  `awb_state_save`, `awb_hw_init`). Night = `/tmp/tc100_bw` (written by `night-mode` / `setconf -k v`, the signal the
  video server already reads for the night parameter set). At night the loop is paused and the ISP gets its automatic
  white balance back (`AK_ISP_SET_WB_TYPE` auto, neutral extra gains, as after a start at night); the day gains
  (`rex`, `bex`, MWB base) are kept in memory and applied again at dawn (manual mode at once; without a manual base
  the usual 10 s warm-up). `awb.state` is never saved at night. A state saved at night, or with `rex` / `bex` above
  900, is never loaded (3.0.1 / 3.0.2-rc1 left such a state on the .24: `bex` 1228). The bound 900 (x3.5): day
  gains of a steady scene sit near 256-600 (the .11: 141 by day, 941 at night), the .24 polluted value was 1228, so 900
  keeps real dusk lamp-light states and drops polluted ones.
- **Log lines (video log):** `AWB-05 paused (night), ISP auto (day gains kept: rex .. bex ..)`; at dawn
  `AWB-05 resumed from saved day gains r .. g .. b .. (rex .. bex ..)`; at start `white balance: saved state ignored
  (saved at night | implausible for day: ...)`.
- **Switch to turn it off:** `RTSP_AWB_NIGHT=0` in `/mnt/config/rtsp.env` (3.0.1 behaviour: the loop only stops
  measuring; the load / save rules are the 3.0.1 ones too). The only rule that stays with `=0` is the refusal of a
  saved state with `rex` or `bex` above 900, which only falls back to the ISP's automatic mode. `RTSP_AWB_STATE=0` /
  `RTSP_AWB_MANUAL=0` as before.
- **Default configuration (`RTSP_NIGHTSTYLE=1`):** the day / night switch re-runs `awb_hw_init` (`isp_bases_reset`); the
  paused state and the day gains survive it, nothing puts the ISP in manual mode at night, and the morning goes
  through `awb_day_resume`. The gains kept are clamped to 900. A refused automatic mode is logged.
- **Test (each camera):** (1) with the video server running since the day (no restart), note bit rate and the MWB gains
  (`/tmp/cam_awb`, `rex= bex=`) in the video log shortly before the evening switch to night; after the switch note
  the two log lines, the bit rate over 30 min and `bex`; (2) next morning `cat /mnt/config/awb.state` (last field is
  a day timestamp, mode field 0, `bex` below 900) and check the `resumed` line at the switch to day and the colours
  of a snapshot; (3) a video restart at night (`AWB-05 paused` at start, 650-ish kbit/s), then a day start after
  a night (manual mode from the saved day gains or the 10 s warm-up, correct colours); (4) with a polluted state
  left from 3.0.1 (`rex 375 bex 1228`), restart: the `saved state ignored` line.
- **Pass:** night bit rate about 650-950 kbit/s instead of about 1600 on the .24 after an evening switch without a
  restart; no blue gain near the cap (1536) at night; correct day colours next morning; `awb.state` has no night
  content.
- **What is left (2026-12-07):** (1) and (2) passed on both cameras (night of 2026-11-30 -> 12-01, 3.2.1 from the flash). Still to test: (3) a video restart at night and a day start after a night, (4) a polluted 3.0.1 state.
- History: [test-queue-archive.md](test-queue-archive.md), "AWB-NIGHT — readings moved from test-queue.md (2026-12-07)".

### DN-FLAP Day held back after a quick day -> night round trip, vendor source (`[dn-flap]`) — `to test` (the .11 over 2+ evenings, the .24 at dawn and dusk)

- **What:** `src/supervisord/supervisord.c` (`dn_flap_*`, `dn_switch`, `dn_step_vendor`) and, as the shell fallback,
  `scripts/auto-night-daemon.sh` (same names; the C daemon is the live path of 3.0, the shell loop runs when
  `tc100-supervisord` is missing or died; both are kept identical by `tests/test_supervisord.py`). Source `vendor` only.
  A return to night less than 15 min (`DN_FLAP_WINDOW_MIN`) after a switch to day is a round trip: the day switch is then
  held until 15 min after the night switch, and each further round trip doubles it (15, 30, 60, 120 min, capped by
  `DN_FLAP_MAX_MIN`). It builds on `MIN_SWITCH` (the day switch waits for the larger of the two). The switch to night is
  never held back. The hold is cleared by a real day: `lum` below `DN_DAY_RESET_LUM` (600) for `DN_DAY_RESET_MIN` (5)
  minutes in a row. State in memory only; a reboot or a daemon restart starts again without hold.
- **Why these values (field data of 2026-11-16 / 18, the .11):** the night readings sat at `lum` 1670-1880 (IR) against
  `VENDOR_DAY_LUM` 1536, the day readings at 3000-6800 at maximum gain, each phase 3-9 min. 15 min is longer than every
  observed day phase, so each flap is seen as a round trip, and the 120 min cap lets a lamp-lit evening settle in one
  or two switches. 600 is under a third of the 1536 threshold and far from the 1670+ the IR lifts the night picture
  to; the day phases never went under 3000, so 5 min under 600 cannot be a flap, it is daylight.
- **Switch to turn it off:** `DN_FLAP_BACKOFF=0` in `/mnt/config/daynight.conf` (same file as the other day/night keys;
  read again on the next write of the file, no restart). Other keys, defaults in brackets: `DN_FLAP_WINDOW_MIN` (15),
  `DN_FLAP_MAX_MIN` (120), `DN_DAY_RESET_LUM` (600), `DN_DAY_RESET_MIN` (5). Not on the settings page: a save of the
  page keeps them. They are in the parameter catalog and in the configuration export / import.
- **Log lines:** in `/tmp/logs/daynight.log` (copied to the card by `log-persist.sh`) and on the console:
  `HH:MM [auto-night] day held back N min after a round trip (night again S s after day)` when it engages or grows,
  `... day hold reset: lum below 600 for 5 min (real day)` when a real day clears it. While it holds, the console shows
  `day wanted (...) S s after the last switch: waiting N s`. Also changed on the way: the 15 s "switching back" lock of
  the vendor source starts only after a real switch (a switch that was only made to wait no longer starts it).
- **Test:** the .11 in its dim room, 2+ evenings, 3.0.x with this build and `DAYNIGHT_SOURCE=vendor`. In the morning:
  `grep -c 'Switching to DAY' ` and the `nightmode.log` (`/tmp/log/nightmode.log`) lines between 22:00 and 02:00 give the
  number of IR-cut switches (2 per round trip); read the `held back` lines in `daynight.log`. Then the same with
  `DN_FLAP_BACKOFF=0` for one evening if the room allows, to compare. On the .24: one normal sunrise and one sunset,
  times of the two switches against the days before.
- **Pass criteria:** the .11: at most 2-3 switches to day per evening between 22 h and 2 h (was 9 and 4 on the two
  evenings of 16 and 18/11), the `held back` lines show 15, 30, 60 ... min. The .24: sunrise and sunset switch at the
  same time as before, within a few minutes (a normal sunrise: `lum` falls under 600 and the day switch follows
  5 min later at the latest). No missed switch to night: the switch to night comes within about a minute of the
  picture getting dark (`MIN_SWITCH` aside), also while a hold is running.
- **The 15 s lock of the vendor source (changed, read this):** in 3.0.1 a want of the other mode that arrived inside
  `MIN_SWITCH` (180 s) and had to wait started the `VENDOR_LOCK` lock (900 s) by accident, in both directions: that was
  the only thing that held back the flapping (and it also delayed a night switch by up to ~15 min). With the backoff on,
  the lock now starts only from a real switch, so a wait no longer locks. `DN_FLAP_BACKOFF=0` restores the 3.0.1 start
  of the lock exactly. Consequence: with the backoff on and the default thresholds the lock is practically inert (it is
  set only within 15 s of a real switch with the lum of that switch, and the other mode's lum is always more than 30 %
  away, 3584 / 1536 = 2.33, so it opens at the next decision, about 18 s after the switch); the backoff is the
  anti-flap. Reviewer's simulation, 1 h, a scene that wants the other mode at once, `MIN_SWITCH=180`: 3.0.1 and
  `DN_FLAP_BACKOFF=0` 4 switches; backoff on 7 (15, 30, 60 min holds). The 2 h field pattern: 6 switches to day with
  3.0.1 behaviour, 3 with the backoff. If a night is worse than before, set `DN_FLAP_BACKOFF=0` and report.
- **Config values:** leading zeros (`08`, `010`) are read as decimal by the shell daemon too (before, 08 was a syntax
  error that would have stopped the fallback daemon, 010 octal); `DN_FLAP_MAX_MIN` is at most 1440 and a lowered value
  also limits a hold already running.
- **Host tests:** `tests/test_supervisord.py` `test_flap_*` (closed loop on the field pattern: 6 day switches in 2 h
  with the backoff off, 3 with it; holds 15 / 30 / 60 / 120 / 120; sunrise; sunset; switch off equals 3.0.1 on a scene
  that bounces inside `MIN_SWITCH`; leading zeros; cap; shell and C compared step by step),
  `tests/test_daynight_catalog.py` (the five keys everywhere).
- **What is left (2026-12-07):** the entry stays `to test` (the .11 over 2+ evenings, the .24 at dawn and dusk); the readings of 29/11 to 01/12 (no flapping on either camera on 29-30/11; one round trip held back on IPCAM2 on 01/12) are in the archive. Test and pass criteria are unchanged.
- History: [test-queue-archive.md](test-queue-archive.md), "DN-FLAP — readings moved from test-queue.md (2026-12-07)".

### POLISH-01 Post-3.0.1 safe polish: cfg-persist single md5sum, AWB restart ignore, fe_hw_init guard, native fullconfig/isp_tune (`[polish]`) — `to test`

- **What:**
  1. `v3/linux66-sd/cfg-persist`: `signature()` computes a single `xargs md5sum | md5sum` over tracked files instead of ~180 per-file `cmp`/`md5sum` forks.
  2. `src/supervisord/supervisord.c` + `scripts/auto-night-daemon.sh`: ignore `/tmp/cam_awb` counts for `AWB_RESTART_IGNORE` s (default 30) after `tc100_rtsp` starts/restarts (PID change or `/tmp/cam_ae` recovery), preventing false day switches from ISP startup AWB spikes.
  3. `src/tc100rtsp/tc100_rtsp.c`: move `fe_hw_init(&fe_env)` from `fe_setup()` to right after `VIDIOC_REQBUFS` succeeds so a second instance failing `REQBUFS` never resets the running encoder core.
  4. `src/httpfront/poll.h`: native C handlers for `state.cgi?cmd=isp_tune&format=json` and `state.cgi?cmd=fullconfig` (byte-for-byte parity with `state.cgi`, fallback to `httpd` on edge cases).
     (2026-11-24, `T1B5-PARITY`: the `fullconfig` route is removed and `isp_tune` rewritten; test item 4 with that entry.)
- **Switches / revert:**
  - `AWB_RESTART_IGNORE=0` in `/mnt/config/daynight.conf` disables the 30 s AWB ignore window.
  - `TC100_NATIVE_STATUS=0` disables all native `httpfront` handlers (falls back to `httpd`).
- **Test & pass criteria:**
  1. `time sh /mnt/v3/linux66-sd/cfg-persist flush` (or `save` after a config change): completes in ~1-2 s instead of ~5.4 s; `cfg-persist status` shows `state=ok`.
  2. At night (`ircut=0`), run `controlscripts/rtsp-h26x restart`: `/tmp/logs/daynight.log` stays `mode=night` over the next 60 s (no false switch to day 20 s after restart).
  3. While `tc100_rtsp` is streaming, launch a second `/tmp/tc100_rtsp` (expected to fail `REQBUFS: Device or resource busy`): running `tc100_rtsp` logs 0 `picture failed` / `AKUIO_WAIT_IRQ` errors.
  4. Open Settings and Image tuning tabs in the web UI: loads cleanly in < 50 ms for `fullconfig` and `isp_tune`, values match `state.cgi`.

### ENC-02 Free encoder: budget at the real frame rate, oversize path, IDR size limit, still-scene keyframe, failure escalation (`[enc-fixes]`) — `to test`

- **Why:** the read-only review of 2026-11-15 (`frontier/encoder-2026-11-15-reponse.md`, items R1, R2, R3, L1 + L2;
  approved by the owner). Host tests only so far: nothing of this has run on a camera.
- **What (`src/h265enc/rc.h`, `freeenc.h`, `src/tc100rtsp/tc100_rtsp.c`):**
  1. **R1, budget and GOP at the real capture rate.** The rate control computed the bytes per picture from the
     configured 25 fps even at the 10 fps of the night parameter set (the measured 64 kbit per picture = 647 kbit/s
     for a 1600 kbit/s setting). `fe_set_fps()` now gets the rate in use before every picture: the lower of the idle /
     configured rate and `cap_fps_now()` (night set, low-light rate). The pay-back time and the VBR credit keep their
     length in time. With the clock (`fe_set_time`, now given in every mode) the base GOP also ends after 5/4 of its
     time at the configured rate (50 frames at 25 fps: 2.5 s; at 10 fps a keyframe every 25 pictures instead of every
     50 = 5 s). Smart mode's still state is unchanged (long GOP, `RTSP_FE_SMART_MAXS`). At the configured rate nothing
     changes (the frame count decides down to 20 fps for 25).
  2. **R2, a picture larger than the stream buffer.** Before: lost, and the same IDR tried again at the same QP, for
     ever. Now the next IDR is coded 6 QP higher (`rc_over`, again 6 if it still does not fit) and the buffer's size is
     counted as sent. **IDR size limit:** an IDR is coded at the QP at which the last IDR would have stayed under
     0.4 s of the bit rate (80 KB at 1600 kbit/s; never asked below 32 KB, never above 3/4 of the stream buffer), CBR
     and VBR. **Sub-stream buffer 57 KB -> 128 KB** (`fe_sub_stream`): the 9600 KiB pool holds the JPEG buffer
     (0.54 MB), the 1920x1080 encoder (7.39 MB) and the 640x360 one (0.92 -> 0.99 MB), about 0.9 MB stay free. The
     list word 0x3d of the H.264 640x360 pictures is then 0x20000 instead of the vendor's 0xdf80: **the one thing here
     the core has never seen** (the 720p / 1080p encoders already use other sizes).
  3. **R3, smart mode on a still scene.** The QP floor (`minqp` + `RTSP_FE_SMART_QP` = 29) did nothing since the VBR
     quality QP is 33 (VBR-QP-01). It is gone; instead the keyframes of the still state are coded
     `RTSP_FE_SMART_QP` (default 4, 2 to 5) below the P pictures instead of 2, within the IDR size limit: with the long
     GOP nearly every P block is a skip, the keyframe is the picture. Normal mode keeps 2.
  4. **L1 + L2, failures.** After any lost picture the next IDR goes to the other frame buffer (as after a good
     picture). Failed pictures in a row are counted per stream: every 5 the core is reset and the encoder closed and
     opened again (log `pictures failed in a row: core reset, encoder closed and opened again`); after 30 on the main
     stream `tc100_rtsp` leaves with status 3 (log `the video server stops (status 3)`) and the service watchdog
     (`scripts/service-watchdog.sh`, one check a minute, its usual error count before a reboot) starts it again: no
     restart storm. A picture without interrupt takes 2 s: reopen after 10 s, exit after 60 s. The sub-stream still
     goes off after 50.
- **Switches / revert (`/mnt/config/rtsp.env`, then `controlscripts/rtsp-h26x restart`):** `RTSP_FE_FPS=0` (obsolete since 2026-12-07, AU-41: the switch is removed, the rate is always given): the
  capture rate was not given to the encoders (budget and GOP as before; the clock alone changes nothing at the
  configured rate). `RTSP_FE_SUBBUF=1`: the 128 KB sub-stream buffer (opt-in; the default stays the vendor's 57 KB until a bench test, the core has never been given that list value). `RTSP_FE_SMART_QP=2`: the still state's
  keyframes as the others. The QP +6 on an oversized picture, the IDR size limit, the frame buffer toggle and the
  escalation have no switch (they only act where the encoder failed or burst before).
- **Test (one camera first, `RTSP_DEBUG=1` for the `FRAME main IDR|P len` lines; log `/tmp/logs/tc100_rtsp.log`):**
  1. **Start and sub-stream (the first thing to check, with `RTSP_FE_SUBBUF=1`):** open the sub-stream (VLC on the sub path) for 10 min, by day.
     Log: `encoder sub 640x360 ... open; pool used U, free F` (F about 0.9 MB, not less than 0.5 MB), no
     `picture failed` line, the picture decodes without errors. If the sub-stream gives `picture failed` at once:
     remove `RTSP_FE_SUBBUF=1`, restart, note it here. Passed: make 128 KB the default.
  2. **Night budget (R1):** at night with the 10 fps set: the log shows `free encoder main: capture rate 10 fps
     (configured 25): 20000 bytes per picture` (1600 kbit/s). Compare `STAT ... bytes` per 5 s with the night before
     (about 400 KB = 647 kbit/s when the ceiling was binding): on a noisy / busy night scene it may now rise up to
     about 1 MB (1600 kbit/s), never above; on a calm scene with `RTSP_VBR_QP=33` it stays where the quality QP puts
     it. `FRAME main IDR` every 25 pictures (2.5 s) at 10 fps, every 50 by day. Back to day: `capture rate 25 fps`.
     The same with `IDLE_FPS` if it is used.
  3. **IDR sizes (R2, R3):** `grep 'FRAME main IDR'`: by day no IDR above about 85 KB after the first one (1600
     kbit/s); with `smart=1` on a still scene the IDRs are larger than with `smart=0` (QP 29 instead of 31 at
     `RTSP_VBR_QP=33`) and the still picture is cleaner (snapshot of a detailed area, both ways), the still-scene bit
     rate (`STAT bytes`) not more than about 10 % above the smart=0 one thanks to the long GOP.
  4. **Failures:** `grep -c 'picture failed'` stays 0 over a night and a day; the `closed after N pictures (... F
     failed, O of them too large)` lines show F = 0. If a failure ever shows: the next lines must be an IDR and, from 5
     in a row, the reopen line. The exit path cannot be provoked without hanging the core: checked on the host only.
  5. Recording and the browser live view over one day / night switch: files play, thumbnails present, no gap at the
     switch (the GOP in time moves the keyframes at 10 fps).
- **Pass criteria:** 1: sub-stream clean with the 128 KB buffer, pool free >= 0.5 MB. 2: the night log line, night
  `STAT bytes` <= the ceiling and >= the night before on the same scene, keyframe every 2.5 s at 10 fps. 3: IDR <= 85 KB
  at 1600 kbit/s after the first, smart still picture not worse. 4: 0 failed pictures in 24 h on both cameras, no
  `status 3` exit. 5: recordings and live view as before. Host tests: `tests/test_h265cmdlist.py` (RateControl
  `test_enc02_*`, FreeEnc `test_enc02_*`, FreeEncEnc02Wiring).
- **What is left (2026-12-07):** nothing of the plan above has closed on both cameras. On the 2026-11-15 reading only the start, the night budget line and the IDR sizes were seen (1 with `RTSP_FE_SUBBUF=1`, 2 on a busy or noisy night scene, 3 with `smart=1`, 4 over 24 h on both cameras and 5 were still to do); the dated readings of 15-25/11 follow no change of these criteria.
- History: [test-queue-archive.md](test-queue-archive.md), "ENC-02 — readings moved from test-queue.md (2026-12-07)".

### T1-QP-SKIP Opt-in per-CTB static skip / +QP map in `tc100_rtsp` (`RTSP_QP_SKIP`, default `0`) — `to test`
- **What:** wires the T1 E6 proof (`freeenc.h` word `0x09` `0x03000000` on HEVC P frames, `32x32` CTBs, `8`-byte stride)
  behind `RTSP_QP_SKIP=0` (off by default, documented in `v3/linux66-sd/rtsp-launch.sh`). When enabled (`1` = night
  only, `2` = day+night), `qp_skip_update()` in `src/tc100rtsp/tc100_rtsp.c` checks 4 luma samples per 32x32 CTB
  against the previous frame (with a 3x3 neighbor halo held active for 15 frames and global scene-change reset above
  35 % changed CTBs) and sets static CTBs to forced skip (`0x80`, default) or relative `+N` QP (`RTSP_QP_SKIP_DELTA=1..15`).
- **Switch / revert:** unset or `RTSP_QP_SKIP=0` in `/mnt/config/rtsp.env`, then `controlscripts/rtsp-h26x restart`
  (leaves `word 0x09` at `0xfc048000` as before).
- **Test (`.11`, 24 h / night soak after next `tc100_rtsp` build):**
  1. Confirm default `RTSP_QP_SKIP=0` leaves behavior and night bitrate unchanged.
  2. Set `RTSP_QP_SKIP=1` in `/mnt/config/rtsp.env` and restart `tc100_rtsp`; check `/tmp/logs/tc100_rtsp.log` for
     `qp_skip: enabled`, confirm `0` failed/dropped frames, crisp static night scene, and moving objects/OSD clock clean
     without ghosting across a full night.
- **Pass criteria:** no encoder errors, no ghosting or motion smearing on real motion or OSD clock, measurable night
  bitrate/quality headroom vs `RTSP_QP_SKIP=0`, host test `FreeEnc::test_qpmap_word9_and_ctb_layout` passing.
- **2026-11-30 (IPCAM2, `3.2.1` flash): not run, needs 3.2.2.** `RTSP_QP_SKIP=1` in `rtsp.env` and a restart gave no `qp_skip: enabled` line: the `tc100_rtsp` of 3.2.1 has no such string (the option came with 3.2.2). A 3.2.2 binary tried in RAM would not last the night (`rtsp-launch.sh` copies the flash binary back at every start). `rtsp.env` restored (same md5). Run it after the 3.2.2 update.

### VBR-QP-01 Configurable VBR quality QP (`RTSP_VBR_QP`, default 33) — `to test`
- **What:** `src/h265enc/rc.h`, `freeenc.h`, and `src/tc100rtsp/tc100_rtsp.c` add `rc_set_vbr_qp()` / `RTSP_VBR_QP` (default `33` when VBR is enabled). Previously VBR used `qmin + 2 = 27`, keeping indoor scenes pinned near the 1600 kbit/s ceiling (acting like CBR).
- **Switch / revert:** `RTSP_VBR_QP=0` in `/mnt/config/rtsp.env` followed by `controlscripts/rtsp-h26x restart` restores the previous `qmin + 2` (`27`) behaviour.
- **Test (`.24` with `vbr=1`, daytime indoor & covered lens):**
  1. Compare `RTSP_VBR_QP=30`, `33` (default), and `36` using `/tmp/logs/tc100_rtsp.log` (`STAT` kbit/s) and a snapshot/VLC check.
  2. Verify bitrate drops noticeably on a calm / covered-lens scene while staying crisp on motion under the configured ceiling.
- **Pass criteria:** Calm scene bitrate drops below ceiling (~20-40%+ reduction) with acceptable visual quality at `33`.

### IDLE-MIC-01 Idle microphone DSP bypass & zero-fork MQTT/presence (`[opt]`) — `to test`

- **What:**
  1. `src/tc100rtsp/tc100_rtsp.c` (`aud_pump()`): when only `snd_on` keeps the microphone open (no RTSP audio viewer `aud_tx`, no local audio recording `rec_a`, no Web UI Listen FIFO `lis_count()`), skip `access("/tmp/speaker-play.lock")`, skip `adsp_sample()` / `aud_aec_sample()`, and skip `pcm[]` / `alaw()` packing while keeping raw samples flowing to `lvl_add(&snd_w, s)`. When an audio consumer connects (`0 -> 1`), reset `aud_dsp` filter/AGC state (`adsp_init`) and `aud_aec` (`aec_reset`). Also skip `pcm[]` / `lis_write()` whenever `lis_count() == 0`.
  2. `scripts/mqtt-bridge.sh`, `scripts/presence-mode.sh`, `scripts/common_functions.sh`: `build_health_payload var` runs in-process without subshells (`publish_health` keeps `BTIME` and `motion_state_payload`), `build_diag_payload` uses `/tmp/sd-health` without running `dmesg | grep` when `/tmp/sd-health` exists, and `presence_current var` runs in-process without spawning `sh presence-mode.sh current`.
- **Switch:** None required on shell scripts; sound detection stays identical (level meter runs before processing).
- **Test:**
  1. With `sound-detection` active and no audio client listening, measure `tc100_rtsp` main-thread CPU (`scripts/cpu-profile.sh 30 threads`) vs baseline, verify sound alerts still trigger normally, then connect VLC audio / Web Listen / recording and confirm clean audio with no initial click or stale AGC gain.
  2. Check `/health` and `/diag` MQTT messages arrive normally with valid JSON and zero stale `sd_errors` / `presence_mode`.

### MDNS-01 mDNS daemon: four correctness fixes after a read-only review (`[mdns]`) — `partly passed 2026-11-14 (rc43, Mac): names, browse and rate limit OK; iPhone / Windows / HA by the owner`
- **Host update (2026-11-13 — three remaining limits resolved on host):**
  1. Unified reply header + RFC 6762 §6.7 verbatim legacy question copy in `mdns_reply_head()` (`src/mdnsd/mdns_pkt.h`), eliminating the unchecked `n + 4` legacy copy in `mdns_answer()` and echoing exact original `q[4..5]` and `q[12..p)`.
  2. Added per-source-IP + global answer rate limiter (`struct mdns_ip_rl`, 16 IP slots x 20/s, global 80/s cap) in `src/mdnsd/mdns_pkt.h` and `src/mdnsd/mdnsd.c`.
  3. Added dedicated regression assertions in `src/mdnsd/test_mdns.c` (verified with `cc -O2 -Wall -Wextra -Werror -fsanitize=address,undefined`).
  *(Still awaiting live LAN camera verification of unicast/legacy mDNS responders on 3.0.1-rc43+.)*

- **Review (2026-11-13, read-only, `src/mdnsd`):** no memory-safety, loop or leak issue. Every length is checked against
  the received size, labels are at most 63, at most 8 pointer jumps, names at most 254, every write to `out` is length
  checked; the hostname is already sanitised by autorun with `tr -cd 'A-Za-z0-9-'` and again by the daemon. Four
  correctness defects were found.
- **What changes:** (1) a question name that uses a compression pointer (e.g. "A host.local" + "AAAA host.local" with the
  second name `c0 0c`, as Apple and Windows send) no longer makes the whole packet unanswered: the matcher follows pointers
  with the bounded logic of the DNS-SD path (8 jumps, only backwards, never onto itself, name < 255); malformed names are
  still refused. (2) Global limit of 20 answers a second (raw `clock_gettime`, no limit if the clock cannot be read), and
  the QR / opcode / question-count checks now come before the per-datagram ioctls and hostname read, so other hosts'
  responses cost nothing. (3) `out` is 1500 bytes (was 700): a full DNS-SD answer needs about 416 + 9 x hostname length,
  so 63-character hostnames got no answer. (4) Legacy unicast DNS-SD answers (source port != 5353) repeat the question
  section, clear the cache-flush bit and use TTL 10, like the A record path.
- **Switch:** none; revert the commit (`[mdns]` fix).
- **Test on the camera:** resolve `<name>.local` from a Mac, an iPhone, a Windows PC and Home Assistant (`ping`, browser);
  `dns-sd -B _rtsp._tcp` / `avahi-browse -art` lists the camera (with `MDNS_SERVICES=1`); `dns-sd -G v4 <name>.local` and
  `dig -p 5353 @224.0.0.251 <name>.local` (legacy, repeats the question); repeat with a 63-character hostname; flood
  `for i in $(seq 200); do dig +short -p 5353 @<camera> <name>.local; done` and check at most about 20 answers per second;
  compare idle CPU of `tc100-mdnsd` (`top`) with the previous build.
- **Pass:** all names resolve on all four systems, the browse lists the camera, the long hostname answers, no change in
  idle CPU, no crash or restart of the daemon (`/var/run/mdns.pid` stable) after the flood.
- **Known limits (re-check of 7850f55, verdict safe; not fixed):** the legacy (port != 5353) **A** answer still writes
  its own question (kernel-case host, type A) instead of echoing the query, so a strict resolver may discard a legacy
  ANY / mixed-case / multi-question answer (the DNS-SD path echoes since this fix); four bytes after `mdns_put_name` in
  that path are not bound-checked (unreachable today: ~172 bytes against `out[1500]`); the limiter is global, so one
  in-subnet sender at >= 20 matching queries/s takes each second's answers until it stops. Candidates for a later
  small change.

### RTSP-AUTH-01 tc100_rtsp: slot DoS, Digest replay, failed-login lockout, UDP talk source port, Content-Length (`[rtsp-auth]`) — `partly passed 2026-11-14 (rc43, .24): 50-connection slot flood, Frigate stream kept; Digest / lockout / talk with the owner`

- **Review (2026-11-13, read-only, `src/tc100rtsp/tc100_rtsp.c`):** no buffer overflow, no injection and no authentication
  bypass found (request line, header scanner, base64 and Digest field copies are all bounded; the password check cannot be
  skipped). Six weaknesses were verified and are fixed here.
- **What changes:** (1) At most `RTSP_PERIP` (rtsp.env, default 3, clamped 1..4) concurrent connections per source IPv4 (127/8 exempt: the WHEP gateway, `live.cgi`, the
  recorder). When the table or the address is full, a connection that is not authenticated goes first, whatever its age,
  from the address holding the most connections (oldest of them); then the old rule (idle >= 2 s and not playing). A
  playing client is never evicted, so a LAN host opening a connection every 0.5 s can no longer keep the 4 slots.
  (2) Digest: the nonce is random per connection (16 bytes of `/dev/urandom` read once, a counter and the clock through
  MD5, 32 hex digits; renewed on a challenge when older than 5 min); the `uri=` must equal the request-line URL (with or
  without `rtsp://host:port`, one trailing `/` ignored; the VLC / live555 form is accepted too: a uri that is the request path or a parent of it at a `/` boundary, e.g. `uri="rtsp://h/video0/"` on SETUP `.../video0/track1`, never a sibling such as `/video1`), so a captured response no longer authorises another URL such as
  `track3`; the Digest response, user name and the Basic `user:password` are compared in constant time. A client may
  reuse the nonce for the whole connection. (3) Wrong answers (an Authorization header that does not verify; the first
  request without one is the normal challenge and is not counted) are counted per source address: 20 in a minute lock
  that address (401 without checking) for the rest of the minute, as `src/onvifd`; 127/8 never counted, a locked address
  is never evicted from the 32-entry table, other addresses are untouched. A connection that already authenticated is never locked (a stale-password client on the NVR's address cannot make its keepalives fail). Known trade-off, not fixed (same as onvifd): with 32 locked addresses in the table, failures from a 33rd address are not counted for the rest of the minute. (4) UDP backchannel RTP must come from the exact
  port given in SETUP; `RTSP_TALK_NAT=1` in `/mnt/config/rtsp.env` brings back "same host, any port" for a client behind a
  NAT (default 0). (5) `Content-Length` is honoured (SET_PARAMETER, GET_PARAMETER, ANNOUNCE): the body is waited for and
  consumed with the request; a body larger than the 4 KB buffer closes the client. (6) `b64dec` and `num()` no longer
  overflow a signed int (mask, cap at 999999999).
- **Switches:** `RTSP_TALK_NAT=1` (rtsp.env) for (4); `RTSP_PERIP=<1-4>` for (1) (2 = the strictest); otherwise revert the `[rtsp-auth]` commit. The host tests use
  `TC100_TEST_NO_EXEMPT=1`, honoured only in the `TC100_HOST_TEST` build.
- **Test on the camera:** with a password set, stream from the NVR, Frigate, Home Assistant, go2rtc and VLC, each with
  Digest and (where the client allows it) Basic; WHEP live view; a talk session over UDP and over TCP (UDP: `RTSP_TALK_NAT`
  unset, the client keeps its SETUP port); with the NVR streaming, from one PC run
  `for i in $(seq 50); do (exec 3<>/dev/tcp/<ip>/554; sleep 1) & sleep 0.3; done` and check the NVR stream never drops
  and `/var/log` (or `rtsp.log`) shows "connections from one address, client N closed"; then 25 wrong passwords from one
  PC (`for i in $(seq 25); do ffprobe -v quiet rtsp://root:bad@<ip>:554/video0; done`) and check the NVR and a second PC
  still stream, while the first PC is refused for the rest of the minute even with the right password.
- **Pass:** every legitimate client streams as before (no new 401 loops, no dropped connection), the reconnect storm and
  the wrong-password run do not disturb the NVR, a PC behind a NAT talks with `RTSP_TALK_NAT=1` and not without, no
  crash or restart of `tc100_rtsp`.
- **Re-check of 1c415de (verdict safe), known limits not changed:** a Digest `uri=` of `/` (or empty, or
  `rtsp://host` alone) covers every path — still bound to the method and the per-connection nonce, and stricter than
  before (no uri check at all); there is no percent-decoding and no `?` boundary in the uri compare, so `uri=/video0`
  for a request `/video0?x` (or `%30`-style encoding) gets 401 and counts as a failure (fails closed; no known client
  does it); an authenticated connection may send wrong credentials without being locked (its holder knows the
  password). `RTSP_PERIP` that is not a plain number 1-9 (typo, `-1`, leading space) is ignored with a log line and
  keeps the default 3 (fixed after the re-check; it became 1 before).

### RTSP-UDP-NB non-blocking UDP RTP send (`[rtsp]`) — `to test`

- **What:** `src/tc100rtsp/tc100_rtsp.c` now passes `MSG_DONTWAIT | MSG_NOSIGNAL` on UDP `sendto`/`sendmsg`/`sendmmsg` (video, audio, and `RTSP_UDPSG=1`; the `sendmmsg` path, `RTSP_UDPMMSG`, removed 2026-11-24, audit). On transient `EAGAIN`/`EWOULDBLOCK`/`ENOBUFS` (e.g. during a Wi-Fi stall), video marks `wait_idr` + `want_idr` and increments `c->dropped` once instead of blocking capture or closing the client.
- **Test:** Stream UDP RTSP (`rtsp://.../stream0`) during a Wi-Fi disturbance or rate-limited link; verify `STAT` shows `dropped` incrementing without killing the UDP client or stalling `cap` fps.
- **Fix (rc42, `[rtsp-udp-nb]`):** the IDR request caused by UDP backpressure is rate-limited to one per stream every 2 s (`UDP_IDR_MIN_S`); the client still waits for the next IDR, natural or requested. Before, an IDR larger than the socket buffer (small `RTSP_SNDBUF`) made every frame an IDR for all clients of the stream. `sg_pkt` also stops queuing the rest of a frame for a UDP client in `wait_idr`. TCP clients unchanged. Extra check: with a small `RTSP_SNDBUF` and a UDP client, the encoder must not switch to all-IDR (frame sizes in `STAT`) (`RTSP_SNDBUF` removed 2026-11-24, audit: the check is void).

### WHEP-ONDEMAND start `tc100-whep` on demand (`[whep]`) — `to test`

- **What (`H10`):** `v3/autorun-linux66.sh` no longer starts `whep` at boot. When `WHEP!=0` in `boot.conf` and `/mnt/ext/bin/tc100-whep` is present, `www/cgi-bin/whep.cgi` answers `200 {"viewers":0,"ondemand":1}` to `GET` without spawning the daemon, and starts `/mnt/controlscripts/whep start` (`-I 300`, auto-exit after 5 min with 0 viewers) on the first `POST` SDP offer. Set `WHEP=0` to disable completely.
- **Fix (rc42, `[whep]`):** two POSTs at once no longer start two daemons: `controlscripts/whep start` takes a lock (`/tmp/whep-start.lock`, `mkdir`, about 10 s wait, a lock of a dead owner is removed) and re-checks the status once it has it; the pid file is written only after the daemon is up (a daemon that cannot bind never overwrites the pid of the live one); `whep.cgi` and `status` trust a pid only if the process is really `tc100-whep` (`/proc/<pid>/comm`, `cmdline`), otherwise the stale file is removed (a pid reused after the 300 s idle exit no longer gives 503/502). `TC100_NET_ALLOW` is still passed. Extra check: open the live view in two browser tabs at the same moment after an idle exit, then `ps` must show one `tc100-whep` and `/var/run/whep.pid` must name it.
- **Test:** After boot, verify `ps` has no `tc100-whep` (1–4 MB RAM saved), open the web UI live view, verify `tc100-whep` starts on the WebRTC `POST` and streams video cleanly.

### ENC-01 Free encoder: VBR and smart mode drive the free encoder (`[fe-smart]`) — `on, being watched; 2026-11-14: VBR active on both (log '1600 kbit/s ceiling (VBR)', .11 smart=1), mean ~1580 kbit/s on the indoor day scene; still-scene saving needs a covered lens (owner)`

- **Observation (2026-11-12 22:35, `.11` rc40, night):** 58,578 H.265 frames encoded across sessions with `0 failed`;
  `ABR` stepped down `1600 -> 1120 kbit/s` on 3 skipped frames and back up to `1600 kbit/s`. At night without 3D-NR
  (including 20 s with the lens covered), `STAT` stays at `970–1014 KB / 5 s` (~1550–1623 kbit/s ceiling) because
  high-gain sensor noise saturates the `QP 27/29` (`qmin=25 + 2/4`) quality target. Still-scene bit-rate drop
  remains to be checked by day or with 3D-NR on.

- **What:** the `rtspserver.conf` `[0]` `vbr` / `smart` settings (exported by `rtsp-launch.sh` as `RTSP_VBR` /
  `RTSP_SMART`, still the single source) had no effect since rc34 (the vendor library, and with it
  `ak_venc_set_smart_config`, is not loaded any more). They now act on the free encoder (`src/h265enc/rc.h`,
  `freeenc.h`, `tc100_rtsp.c`):
  - **`vbr=1`, quality first.** The configured kbit/s (`bps`) is a ceiling, not a target. The picture is coded at
    max(QP that just meets the ceiling, quality QP = `minqp` + 2). A still scene settles at the quality QP and costs
    less than the ceiling (CBR sinks to `minqp` and fills the budget); a busy one rises to the ceiling's QP. The credit
    saved below the budget is limited to 1 s, so a calm period does not allow a long burst. `vbr=0` is the old
    controller, bit for bit (golden output of the pre-change `rc.h` in `tests/test_h265cmdlist.py`).
  - **`smart=1`, needs `vbr=1`** (as on the vendor firmware; without VBR the log says "smart mode needs VBR" and
    nothing changes). `smart=2` (the vendor's variable GOP) has no free equivalent: treated as 1, logged.
    While the scene is still the GOP grows to `RTSP_FE_SMART_GOP` frames (default 250, at most 300, never below the
    base GOP `goplen` / `-g`) and the lowest QP is `minqp` + `RTSP_FE_SMART_QP` (default 4). Still means motion
    detection is running (`md_on`), no motion and no sound event for 8 s. Rule: `idr = frame == 0 || force_idr ||
    frame >= gop_long || (frame >= gop && (!still || idr_want))`: never more keyframes than today, and a client that
    waits for a keyframe (`wait_idr`, every place that sets it also sets `idr_want`) gets one at the base GOP at the
    latest. On motion the floor goes at once and the next keyframe comes at the base GOP.
  - **Fixed GOP is kept** on the recorded stream while recording is configured (`REC_LOCAL`, `rec.c` rotates on
    keyframes, 128 samples a fragment) and on the stream the browser live view reads (`livemp4.c`, 10 s without a
    keyframe). The recorder's thumbnails follow the encoder's real GOP (`fe_next_idr`).
  - **Lossy viewers.** A UDP client and the WHEP gateway (it reads `tc100_rtsp` over loopback TCP; WHEP ignores
    receiver reports and RTSP's RTCP is skipped) cannot ask for a keyframe after a lost packet. While any playing client of
    a stream is UDP or from 127.0.0.1, that stream keeps the base GOP (like the recording and live-view rule). The long
    GOP is used only when every playing client is a non-loopback TCP one (NVR, Frigate) or there is none.
  - **Time cap.** At least one keyframe every `RTSP_FE_SMART_MAXS` seconds (default 10, clamped 2-12) whatever the frame
    rate (`IDLE_FPS` lowers it under the same still condition, and the GOP counts frames).
  - **No burst of a long GOP.** A client joining when the cached GOP is longer than the base GOP gets no burst of old
    video: it waits for a keyframe and the encoder is asked for one at once.
  - **`RTSP_FE_SMART_QP` is clamped to 1-5** (default 4): with `RTSP_MD_ENC=1` a bigger floor makes its release look like
    motion to the encoder-size motion detector (false events from +6 at sensitivity 100); the detector's mean also
    restarts when the floor is released.
  - **Existing configs:** a camera whose `rtspserver.conf` already has `vbr=1` (and `smart=1|2`) gets real VBR / smart
    after the update, with no change by the user (these keys did nothing since rc34).
  - The vendor smart path (`smart_apply`, `p_smart`, `RTSP_SMART_FORCE`, `RTSP_SMART_GOP/_Q/_V`) is removed;
    `RTSP_FE_SMART_GOP` / `RTSP_FE_SMART_QP` are new optional names in `rtsp.env` (the launcher never overwrites them).
  - Relevant to #64 / R12-07: the Streams & audio page's bit rate mode and the vbr / smart readback now have a real effect
    to check there.
- **Switch:** `vbr=0` and `smart=0` in `[0]` (both are the defaults; nothing changes unless the owner sets them), then
  `controlscripts/rtsp-h26x restart`. Smart alone: `smart=0`.
- **Camera check first (30 min):** H.265 and H.264 at `-g 300` on the free encoder (`goplen=300` in `[0]`, which the
  launcher passes as `-g 300`, the sub stream follows it; run it once with `codec=2` and once with H.264 as the main
  codec), `vbr=0`, `smart=0`: no `picture failed` in
  `/tmp/logs/tc100_rtsp.log`, `ffmpeg -i rtsp://... -t 1800 -f null -` without decode errors, no oops. This is the
  longest fixed GOP the new mode can use (POC 2 x 299 < 1024, H.264 `frame_num` wraps at 16).
- **Test:**
  1. VBR alone (`vbr=1`, `smart=0`) with the log line `kbit/s ceiling (VBR)`: a still scene (cover the lens or aim at a
     wall, motion detection on) for 5 min, then a busy one (walk, wave) for 5 min. Bit rate from the `STAT` lines or
     `ffprobe -show_entries packet=size` over 60 s: still scene clearly below `bps` (expect -20 to -40 % against `vbr=0`),
     busy scene not above `bps` (mean over 60 s within +5 %).
  2. Smart (`vbr=1`, `smart=1`) with recording off and no browser live view: log "smart mode on: GOP 30 to 250". On a
     still scene count keyframes over 5 min (`FRAME ... IDR` with `RTSP_DEBUG`, or `ffprobe -skip_frame nokey`): about
     1 per 250 frames instead of 1 per 30. Wave a hand: within a base GOP the keyframe interval is back to `goplen`.
  3. Decode checks: Frigate on the main and the sub stream (no `Invalid data` / `missing reference`, detection and
     recordings fine), VLC (open mid-GOP on a still scene: the picture appears within the base GOP, 2 s at `goplen=30`
     and 15 fps), the browser live view and a recorded file (REC_LOCAL=1: files start on a keyframe, rotate on time,
     thumbnails present; the GOP of the recorded stream stays `goplen`).
  4. A second client joining during a still scene (TCP and UDP): no gray picture longer than the base GOP.
  5. Loss: a WebRTC (WHEP) viewer and an RTSP/UDP viewer on a still scene with `smart=1`: the log shows the GOP stays at
     `goplen` while they play (keyframe every 2 s at `goplen=30`, 15 fps), a corrupted picture heals within that time;
     with only an NVR over TCP the keyframes are far apart again. With `IDLE_FPS=5` the keyframe interval is at most
     `RTSP_FE_SMART_MAXS` seconds. With `RTSP_MD_ENC=1` no false motion event when a still scene turns to motion or back.
  6. `smart=2`: the log says "treated as smart=1". `smart=1` with `vbr=0`: "needs VBR", behaviour as CBR.
- **Pass:** camera check clean; 1 and 2 as expected with no decode error and no frozen image in 3 and 4; no `picture
  failed`, no oops over the 30 min. If a client misbehaves with long GOPs, set `RTSP_FE_SMART_GOP=100` in `rtsp.env`
  and report which client.

### AEC-01 Echo cancellation of the two-way audio, behind a switch (`[audio-aec]`) — `switched on, not measured` (2026-11-12, .11 rc40; step 1 measurements and a talk session still to do)

- **What (plan 3 of `plans-2026-11-12.md`):** with `RTSP_AUDIO_AEC=1`, a talk session (go2rtc, Home Assistant, Frigate: the
  RTSP backchannel) is played by `tc100_rtsp` itself on the playback device (`apb.c`, stereo S16_LE 8 kHz, non-blocking),
  not through `aplay`. The written samples are the reference of a fixed-point NLMS filter (`aec.c`, 256 taps = 32 ms, Q15, no
  floats, no libm) that removes the speaker's echo from the microphone before the level control (order: high-pass, echo
  canceller, residual suppressor 0 to -18 dB, level control). Double talk: Geigel test plus an error test freeze the
  adaptation (100 ms hold); the suppressor does not act when someone talks. The level gain does not rise while the far
  end plays. The microphone is **not** muted any more during a session (the half duplex duck of today), so the listener
  can talk over the speaker. `speaker-play.sh -hold` keeps the lock, the volume and the amplifier (no `aplay`).
  Clock skew between the DAC and the ADC (up to 0.16-0.7 %, plan) is handled by a linear resampler of the reference,
  `RTSP_AUDIO_AEC_RATIO` (`625/624` or ppm); the camera measurement gives the value, default 1.0.
  If the playback device does not open, today's path (`aplay` + the microphone duck) is used. Push-to-talk of the web
  UI and the sounds (`upload_audio.cgi`) keep the duck. Cost: 18 KB of RAM only when the switch is on, CPU only while the far end
  plays (256 multiply-accumulates a sample plus 128 updates on average, one division per 16 samples; to be
  measured, plan estimate 6-12 %).
- **Known cost to measure:** opening the playback stream (session start, and every underrun recovery) calls the codec
  driver's prepare (patch 0007: `akpcm_playback_prepare`, DAC clock, headphone power-up) which busy-waits tens of
  milliseconds (up to about 200 ms, to be measured) in the main loop of `tc100_rtsp`: a gap in the video and the audio
  at the start of a talk session. Mitigation in the code: 128 ms of silence queued first so underruns are rare, at
  most one recovery a second and eight in all (then `aplay` for the rest of the session, log line `keeps
  underrunning`); a device failure also falls back to `aplay` for the session. Measure the video frame gap
  (`STAT` lines / the RTSP timestamps of a viewer) when a talk session starts.
- **Switch:** `RTSP_AUDIO_AEC=0` (default, unset = 0) in `/mnt/config/rtsp.env`, restart `rtsp-h26x`. At 0 nothing
  changes: no allocation, the same `adsp_sample` path, `speaker-play.sh -` and the duck. Companions: `RTSP_AUDIO_AEC_RATIO`,
  `_DELAY` (ms, 20), `_TAPS` (256).
- **Prerequisite:** the end-to-end talk test (F1) passes with the switch at 0 (sound reaches the speaker from go2rtc / Home
  Assistant, push-to-talk refused during a session).
- **Test, in this order:**
  1. **Measurements first** (`audio-aec-measure.md`): `dmesg` rates, the probe at volumes 50/90/100 (RTSP server
     stopped, restarted by `rtsp-h26x start`), peak below -3 dBFS, click spacing (ppm), response length, offline echo
     reduction with `test_aec -f` with and without the ratio. Write the numbers below. Put the ratio and the delay
     in `rtsp.env`.
  2. `RTSP_AUDIO_AEC=1` and the measured values; restart the server. Log: `echo cancellation on`.
  3. With go2rtc or Home Assistant talk to the camera, a second person in the room talking in turns and at the same
     time, a viewer listening to the RTSP audio (VLC) or the Listen button: the sound of the speaker is not heard back
     (or only as a faint tail), the second person is heard without cuts while the talker speaks.
  4. `scripts/cpu-profile.sh 60` during a session (talk running) with the switch at 1, and at 0 for comparison;
     the log line `talk: speaker closed (echo canceller: N resets, M realigns)` after the session.
  5. Stop the session, push-to-talk of the web UI works at once; restart the talk; a web sound while talking is refused as before.
  6. Switch back to 0: the old behaviour (duck: the microphone is silent while the speaker plays) returns.
- **Pass:** echo reduction of the probe 20 dB or more at volume 90 offline; in step 3 the echo is not audible or at most
  a short faint tail after the talker stops, the near-end voice is clear during double talk; CPU of `tc100_rtsp` during
  a session at most +12 points over the switch at 0 and no frame drops of the video (`STAT` lines); `resets` 0 or 1 per
  session and `realigns` a few per minute at most; no underrun noise (clicks) in the sound; the amplifier and the lock
  behave as before (lock released after the session, no pop at the end beyond today's); switch 0 behaves exactly like
  the previous build.
- **If it fails:** keep 0 (the feature is off), write which step; the measurement files tell whether the ratio, the delay or
  the speaker's distortion (volume 100) is the cause.
- **Result:** (to fill in)
- **Known limitation (re-check of 5b4c835):** after the one allowed PREPARE the playback restarts without the
  128 ms prefill, so a single underrun can end echo cancellation for the rest of the session (the talk goes on
  through the safe aplay + duck fallback). Count the "keeps underrunning" log lines during the test; if they
  appear, re-prefill after PREPARE in a follow-up.

### ONVIF-02 onvifd: lockout per address, full answers on slow links, connection and discovery limits (`[onvifd-review]`) — `partly passed 2026-11-14 (rc43): discovery and auth refusal OK; (b) lockout needs the owner's password`

- **What (read-only Fable review of `tc100-onvifd`, 2026-11-12: no authentication bypass, no out-of-bounds access):**
  - Wrong logins are counted per address (20 a minute locks that address only; 127/8 never; 32 slots, a locked
    address is never evicted). Before, one global counter let any LAN host lock the NVR and Home Assistant out by
    sending 20 bad tokens a minute. Residual: more than 32 guessing addresses at once are not all counted.
  - `send_all` puts the socket back in blocking mode before sending, with 3 s for the whole answer. Before, the
    accepted sockets were non-blocking and an answer larger than the socket buffer (GetProfiles, Media2: up to
    24 KB) was cut at the first `EAGAIN` on a slow Wi-Fi link: a possible cause of a "flaky" ONVIF in an NVR.
  - At most 4 of the 6 connections from one address (127/8 not limited): six idle connections from one host held
    every slot.
  - WS-Discovery answers only a SOAP envelope and at most 20 answers a second, probes for other types not counted
    (a 7-byte `<Probe>` from a spoofed source got a 1 KB answer); a Resolve with a `wsa:ReplyTo` header is answered (it compared the ReplyTo address).
  - The five XML entities and ASCII character references (`&#39;`) are decoded in the user name and password: a password with `& < > " '` works in
    PasswordText (it failed before). `dur_s` no longer overflows on a huge duration.
  - Not changed (owner's choice): no nonce cache against replay of a captured PasswordDigest within ±300 s (some
    clients reuse nonces; LAN only).
- **Switch:** none; revert the commit.
- **Test:** (a) NVR and Home Assistant: discovery, add the camera, live view, motion events, as usual; restart Home
  Assistant: the ONVIF integration comes back. (b) Optional, from another LAN machine: 25 requests with a wrong
  password (e.g. a script with `curl` and a bad UsernameToken), then the NVR still works while that machine gets
  NotAuthorized even with the right password for the rest of the minute. (c) Optional: an ONVIF client on a slow
  link (phone app over Wi-Fi) lists both profiles completely.
- **Pass:** (a); (b)/(c) if run.

### WHEP-02 WebRTC gateway: LAN filter on its UDP port, consent from authenticated checks only (`[whep-udp]`) — `to test` (next RC, owner, with the WHEP entry of 2026-11-05; `.11` rc40 startup log confirmed `udp 8189: datagrams from the allowed networks only (NET_LAN_ONLY)`)

- **What (read-only Fable review of the UDP side of `tc100-whep`, 2026-11-12: no out-of-bounds access, nothing
  reachable without a session):**
  - UDP 8189 was bound to every interface and outside `NET_LAN_ONLY` (libnetacl filters accept / bind only, and the
    gateway was not started through it). `controlscripts/whep` now passes `TC100_NET_ALLOW` (`netacl_allow_list`, the
    same list as httpfront) and the gateway drops datagrams from other networks; log line `udp 8189: datagrams from
    the allowed networks only`. `NET_LAN_ONLY=0` gives an empty list = no filter, as before.
  - Only an ICE consent check with the right MESSAGE-INTEGRITY keeps a viewer alive (RFC 7675). DTLS and SRTCP
    datagrams no longer reset the timer: a datagram sent from a spoofed address kept a dead viewer's slot (one of
    `WHEP_MAX=2`) and its stream forever. The timer is 30 s instead of 12 s (Firefox checks every 4-6 s; two lost
    datagrams on the Wi-Fi must not drop a viewer). The page still sends its stop request when it closes or hides
    the video, so a closed tab frees its slot at once; the 30 s only matters for a viewer that vanished.
  - `profile-level-id=` at the end of a long fmtp line no longer reads past the copy (authenticated offer only).
  - Not changed: spoofed datagrams during the handshake window or a replayed binding request (needs sniffing on the
    LAN); one slow authenticated HTTP request stalls the single thread for a few seconds; a non-browser WHEP client
    whose keepalive is a STUN Binding Indication (libnice) is now dropped after 30 s; the network list is read when
    the gateway starts (after a change of `NET_ALLOW_EXTRA` / `NET_LAN_ONLY`, restart the WebRTC service too).
- **Switch:** `NET_LAN_ONLY=0` disables the filter; revert the commit for the old consent rule.
- **Test:** (a) Live view in Chrome and Firefox on the LAN, 10 minutes each: no "no sign of life (consent)" in
  `/tmp/logs/whep.log` while the tab is open; closing the tab frees the viewer at once (stop request), killing the
  browser without closing frees it within ~30 s. (b) Two viewers at once,
  then a third is refused as before. (c) The log shows the "allowed networks only" line. (d) Optional: from a non-LAN
  address (VPN outside `NET_ALLOW_EXTRA`), the live view falls back (no WebRTC) and the log shows no new viewer.
- **Pass:** (a)-(c); a browser that does not send consent checks would be dropped after 30 s: if one is seen, report
  which one.

### UPD-01 Web update: no upload / discard during an install, stricter package, true failure message (`[update-review]`) — `(a) passed, (c) passed 2026-11-14; (b) to test (owner, during a real install)`

- **What (read-only Fable review of `update66.sh`, `update.cgi`, `boot-guard`, 2026-11-12: no brick path):**
  - `update.cgi` refuses `upload` and `discard` while `/tmp/update66.running` exists. Before, a second tab or API call
    could delete the package being written, and without a card (services stopped for memory) `discard` restarted the
    camera in the middle of a flash erase.
  - `update66.sh check` refuses a package whose files are links, or whose `MD5SUMS` holds any line other than
    `md5  name` / `md5 *name` for `VERSION`, `stack.sqfs`, `c66.img`, `c66rd.gz` (a `VERSION` link showed any file in
    the page; a `/dev/zero` entry hung it). The real `MD5SUMS` of `build-release.sh` passes (test
    `test_md5sums_names_only_the_package_files`).
  - After a write failure the message no longer promises the web page (it lives in the stack partition, written
    first): it points to the SD card. `update66.sh` leaves `/tmp/update66.failed`, and `update.cgi` then refuses any
    upload, discard or install until a restart (a discard deleted the package and could restart on a half-written
    stack; a new install recopied its tools from the rewritten `/mnt`). No manual ssh retry is offered: `apply-ram`
    skips the package checks, and a retry pruned the only good backup. If the stack write was refused before any
    erase (flashw exit 1-4 or 7: no room for the backup on the card, md5, size), the message says the flash is
    unchanged and a restart starts the old firmware.
  - Known, not changed: two install POSTs a few ms apart can both start (check and marker are not atomic); a kill of
    the install shell (OOM) leaves no failed marker.
  - Not changed (owner's decision if wanted): writing kernel and initrd before the stack would keep the web retry for
    those two; mixed old/new partitions were not tested.
- **Switch:** none; revert the commit.
- **Test (next RC update over the web, owner):** (a) normal web update with and without a card: works as before.
  (b) During the install, from a second tab or `curl` with the CSRF token, POST `cmd=discard` and `cmd=upload`: both
  answer `busy`, the install finishes and the camera restarts normally. (c) Optional: a package with an extra line in
  `MD5SUMS` is refused at upload ("MD5SUMS names other files"). (d) Optional, SD test system only: `touch
  /tmp/update66.failed`, then upload / discard / install from the page answer the "failed half way" message.
- **Pass:** (a) and (b); no change for a normal update.

### WEB-01 httpfront login counting and remembered login (`[httpfront-auth]`) — `to test` (SD test system)

- **What (read-only Fable review of httpfront, 2026-11-12; `WEB_LOCKOUT=1` and `HTTPFRONT_NATIVE=1` are the
  `boot.conf` defaults, so this concerns every camera):**
  - A new password now forgets the remembered login: the cache `/tmp/.httpfront-ok` holds the MD5 of the header *and*
    of `/etc/httpd.conf`. Before, the old password kept getting the status line / dashboard JSON until a reboot.
  - Only the headers are searched for `Authorization:`: a form body line no longer counts as a wrong login (a hostile
    page could lock the owner's address out for 5 min, again and again).
  - Header name and `Basic` are read in any case, as httpd does: `AUTHORIZATION:` guesses are now counted.
  - A token cut by the end of the 2 KB peek (long cookies or URL) is neither checked nor counted, instead of counting
    as a wrong login.
  - Still possible, by design (LAN only, defence in depth): guesses placed after 2 KB of headers or sent after the 2 s
    wait are not counted; httpd still refuses them.
- **Switch:** `WEB_LOCKOUT=0` / `HTTPFRONT_NATIVE=0` in `boot.conf` as before; revert the commit for the old code.
- **Test:** SD test system with the CI `httpfront`. (a) Log in, change the password in Settings, then
  `curl -u root:<old> http://<ip>/cgi-bin/statusline.cgi` → 401 (before: JSON). New password → JSON. (b) From another
  LAN machine: 10 × `curl -s -o /dev/null -H 'AUTHORIZATION: Basic eDp5' http://<ip>/` → the 11th connection is closed
  (locked 5 min; 127.0.0.1 is never locked). (c) 12 × `curl -X POST --data-binary $'Authorization: Basic eDp5\r\n' -u
  root:<right> http://<ip>/cgi-bin/statusline.cgi` → never locked. (d) The web pages and the dashboard poll as usual,
  no extra 401 prompt.
- **Pass:** (a)-(d) as above, `/tmp/log/httpfront.log` without new errors.

## Owner-confirmed current work (2026-11-10)

These are the current owner-confirmed work items. The detailed switch-by-switch procedures stay in their existing entries.

1. **RTSP and recording qualification:** run the sender-thread multi-client and mixed TCP/UDP procedure of R16 (now in `test-queue-archive.md`);
   also record to the SD card while RTSP is active, play the resulting file, test browser push-to-talk (UI-13), and
   confirm end-to-end talk through go2rtc, Frigate or Home Assistant. Record the camera, current build, transports,
   frame rates, `dropped`, memory, recording playback and both talk results. No flash write is part of this check.
2. **RTSP parameter schema:** the VBR/Smart pilot catalog and its focused consistency check are in the repository;
   run the camera save/reload and preservation check of R12-07 (now in `test-queue-archive.md`). Extending the catalog beyond these two modes remains
   separate work.
3. **WHEP:** run the missing-key default, explicit `WHEP=0`, browser fallback, latency, one/two-viewer and resource
   checks in the WHEP entry below. No flash write is part of this check.
4. **Presence modes (#65):** configure each profile, apply it, check manual edits switch the selected-profile label
   to Custom, and check Home Assistant selection and state. Confirm an unsaved profile is rejected with a clear
   instruction to save it in Settings first. Run PRES-01 below from the SD test system; do not install this change
   in flash as part of the test.

### PRES-01 Presence modes — `to test` (owner, SD test system)

- **What:** user-configured Present, Away and Night presets apply privacy screen, motion detection, local SD recording
  and outbound Webhook/Ntfy/Telegram notification delivery, including alert image uploads. The initial state is Custom
  and does not alter any setting. Profile definitions and the selected mode persist in `presence.conf`; live values
  remain in `boot.conf` and `rtspserver.conf`.
  Home Assistant receives a Presence Mode select entity. MQTT telemetry and event topics continue in every mode.
- **Switch / return to Custom:** select Custom in the web page or Home Assistant. This leaves the current privacy,
  motion and recording settings in place and allows configured notifications again. Restore any desired baseline values
  through their existing Settings controls. Manually changing alert-channel configuration also returns to Custom.
- **Test:** boot the test user space from SD/RAM. Confirm the selected profile is Custom and settings have not changed.
  Save each profile without applying it and confirm this also leaves live settings unchanged. Apply each profile and
  verify the privacy image/audio behavior, motion detector state, `REC_LOCAL`, and notification delivery using a test
  recipient or endpoint. Confirm MQTT health and event topics remain available. Change privacy, motion or recording
  manually; the mode must become Custom without undoing the manual value. Change alert-channel settings and confirm the
  mode becomes Custom. Reapply a saved profile and confirm its values are restored. Reboot the SD test system and
  confirm the selected profile and values persist. In Home Assistant, select every configured profile and Custom;
  confirm an unconfigured profile is rejected with an instruction to save it in Settings, and that the reported state
  follows the applied profile. Do not use `flashw` or install
  a partition during this test.
- **Pass:** no action before an explicit profile selection; saved profiles survive an SD test reboot; applying one
  changes only its four selected actions; manual edits switch the reported mode to Custom and remain in effect; the
  Home Assistant entity and local controls agree; no service or RTSP regression.
- **2026-11-29 (IPCAM2 / `.11`, `3.2.1` flash over HTTPS `action.cgi` + `upload_audio.cgi`):**
  - `PRES-01`: verified `presence_info` starts at `"custom"` (`configured=0`); `presence_apply` on unconfigured
    `present` rejected with `profile_not_configured`; `presence_profiles_save` on `night` saved `configured=1` while
    live `mode` stayed `"custom"`; `presence_apply` switched cleanly to `"night"` and back to `"custom"`; all configs
    restored (`md5sum OK`). (Reboot persistence & HA UI click stay optional.)
  - HTTPS Push-to-Talk (`upload_audio.cgi` with `X-CSRF-Token` and silent 3,200 B 8 kHz S16_LE mono PCM): `200 OK`
    (`OK`), `rtsp-h26x health` stayed `HEALTHY`.
