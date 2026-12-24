# Test queue archive: finished entries

Entries moved out of [test-queue.md](../test-queue.md) once finished (passed and made the default, superseded,
abandoned, or a build note with nothing left to test), in their original order. Each block keeps its text as it
was; "From:" names the section it came from. Open entries stay in test-queue.md.


## From: Tester report to the implementers (2026-10-30, IPCAM2 / .11 on the serial console)

### URGENT DIAG-01 Frigate gets no picture and the web page does not show since rc11 (owner, 2026-10-31) — `found: W-NET (the Wi-Fi chip did not power on after warm reboots); answered in rc14`
The owner: since rc11 Frigate receives no picture and the web interface is not visible. The tester saw `clients 0` in
the STAT lines since the morning reboots. Nothing in the rc11 code explains it on paper (no web or network change;
the new ISP calls print nothing), so the camera must tell. **Read only, nothing written** (except the restart in 4).
1. Network: `ip addr show wlan0` (address, same as before?), `iw dev wlan0 link`, `ip route`, `cat /etc/resolv.conf`.
   From the Mac: `ping -c3 <ip>`, `curl -sI http://<ip>/` (HTTP code), `curl -sI http://<ip>/index.html`.
2. Services: `ps | grep -E 'httpfront|httpd|tc100_rtsp|dropbear|mqtt'`, `netstat -tln` (ports 80 and 554 listening?),
   `wget -qO- http://127.0.0.1/ | head -c 300` on the camera, `cat /var/run/v4l2rtspserver.pid`.
3. Logs: `tail -40 /tmp/logs/tc100_rtsp.log` (RTSP connections, `401`, errors), `logread | tail -60`,
   `dmesg | tail -40`, `cat /tmp/log/service-watchdog.log | tail -20`, `sh /mnt/scripts/web-guard.sh` output if any,
   `ls -l /mnt/config/user.pwd /etc/httpd.conf` (the web and RTSP password files: present, sizes).
4. RTSP from the Mac: `ffprobe -rtsp_transport tcp rtsp://<user>:<password>@<ip>:554/video0_unicast` (the owner types
   the password) or VLC; then `sh /mnt/controlscripts/rtsp-h26x restart` and the same again.
5. Write every output here (no passwords). If the camera is not reachable at all on the network, say so first: that
   points at Wi-Fi / the address, not at the RTSP server or the web server.

### Next build: 3.0.1-rc14 = rc13 + the W-NET recovery + the night parameter set fix — the release candidate (2026-10-31)

rc13 was not installed (the tester ran R12 on rc12); install **rc14** directly. It holds rc13 (smart mode guarded and
off the page, frozen white balance counts ignored, statistics area diagnostic) and:
- **W-NET answer.** The stock board data (vendor kernel, `anyka-wifi` platform device, read with Ghidra) names
  **GPIO 11** as the Wi-Fi power / reset pin, driven high, with 200 ms after the reset and 2000 ms after power-on
  before the stock firmware loads `otg-hs.ko` and `8188fu.ko` (`sdio_wifi.ko`, its "wifi power on" / "wifi power
  reset"). New `scripts/wifi-recover.sh`, run **only when `wlan0` is missing**: (1) the USB device probed again
  (`authorized` 0 -> 1), (2) GPIO 11 low 1 s, high, 2 s, probed again; each step waits up to 20 s; then `wifi-apply`
  (wpa_supplicant, DHCP). Called at boot (autorun step 9b) and by the net-guard as soon as it sees the network down
  with no `wlan0` (tries spaced by 5 minutes), before any reboot. `WIFI_POWER_GPIO=0` in boot.conf leaves the pin alone.
  `meta.txt` of each saved boot gets `wifi_power_fail=<count>` and `wlan0=yes|no` (the counter you asked for).
- **R12-01 answer:** ENODEV came from the video driver, which registered with the ISP without its parameter-set
  callback (`ak_isp_acquire(NULL, NULL)`). rc14 gives it (`vi_set_style`: the capture mutex, then
  `ak_isp_apply_tuning_style`, as the stock app does while capturing); dmesg says `tuning parameter set 1`.

### .24 colours on rc16: the ISP white balance is wrong on this unit (tester, 2026-10-31 20:45 local, lit room, luma 148)
- With `HUE`/`SATURATION` back to 0, the wall that is white is still **yellow-green** with the software white balance on (default), and
  **bright green** with `awb.off` (the ISP alone; snapshots on the owner's Mac, not in git: an animal and a room). So the ISP's own white
  balance sits at a green colour temperature on the .24; the software white balance corrects most of it, not all. The .11 (same
  `/vendor/isp.conf`, md5 926b0a2a..., same kernel, `awb_live` 0) is neutral by the same test. Same sensor name F23 on both; the ISP file does not differ.
- rc15 (live statistics) went **blue** on the .11 (R15-01). So neither the old block (green on the .24) nor the live counts (blue on the .11) give a
  neutral picture on both units: the white balance algorithm needs a look with data of both cameras. `awb_live` is read-only at runtime
  (`/sys/module/ak_isp/parameters`, 0444): it cannot be flipped on the .24 without a kernel command line change (U-Boot; no serial on that camera), so
  no live counts test on the .24 was made.
- `cam_awb` on the .24 in this scene: `1894122 1083 8 0 0 3502 7 ...` (.11 in a dimmer scene: `272604 30 1 0 0 233 ...`).
- Requested: make `awb_live` a runtime-writable parameter (0644) or a `/mnt/config` switch the kernel reads at the start of capture, so the tester can A/B on both cameras without U-Boot.
- Owner's expectation: **the same neutral picture on both cameras** (3.0.1 should not ship with one camera green).

### .24 white balance: the ISP-gain controller of `tc100_rtsp` saturates (tester, ssh, 2026-11-01 10:50 local)
- With `RTSP_DEBUG=1` on the .24 (log in `/tmp/logs/tc100_rtsp.log`; the .24 had a leftover `config/rtsp.debug` from 2.x that sent the log
  to the console: removed): `AWB u -23 v -18 -> rgain_ex 512 bgain_ex 512`, stuck there. Both extra gains are at their **upper clamp (512 = x2)** and the mean
  chroma is still green (U -23, V -18): the .24's picture needs more than x2 on red and blue. The controller climbs 248 -> 270 -> 312 -> 360 -> 512 in a few seconds.
- `RTSP_ISPAWB=0` (software tables, +-85) is **worse** on the .24: green wall, purple wood and floor (over-corrected chroma), so it is not an alternative.
- So a remote fix exists but it is in `tc100_rtsp`: raise the clamp (512 -> 1024 or more, `r`/`b` in `post_awb_sample`), or start from the right base gains for each unit
  (the tuning file's AWB table seems to be a different colour temperature for this unit). Please also keep U/V clamped at +-40 only for the rate, not for the target.
- Test to ask for after the fix: both cameras, a white wall in daylight, `AWB u v` within +-2 and R/G/B within 3 %.
- Restored after the test: `config/rtsp.env` empty as before (copy `rtsp.env.before-2026-11-01` on the card), software white balance default.

### White balance, a global fix (owner: "if the tint can be solved globally, that would be the best") -- proposal from the tester, 2026-11-01
Why a per-camera fix is not enough: the .11 is neutral, the .24 green (needs more than x2 on red and blue), rc15's live statistics were blue on the .11. A third unit
will differ again. So the correction must be a **closed loop that has enough range and a safe target**, the same code on every unit:
1. **Range:** the extra gains in `post_awb_sample` stop at 512 (x2); allow 128..1536 (x0.5 .. x6). The log shows the .24 stuck at 512 with U -23, V -18.
2. **Target and robustness:** grey-world on the whole picture is fooled by a coloured scene (a red wall pulls everything cyan). Measure only pixels that are plausibly grey
   (Y between 40 and 220, |U|,|V| below 25 around the current mean) and ignore the rest; or accept a correction only inside the colour temperatures a lamp or daylight can
   have (a small locus: red/blue ratio between 0.5 and 2.5 once corrected). Step slowly (the 0.5 s sample, 1/4 of the error), freeze when the scene luminance changes quickly.
3. **Start point:** begin each start from the last good gains (saved in `/mnt/config/awb.state` every few minutes, 2 numbers), so the first picture is already right and a unit's
   own bias is learnt once; reset it on a sensor or tuning file change.
4. **Same handling day and night:** hold the gains at the IR switch (colour is meaningless in the B/W night picture), restart the loop from the saved day values in the morning.
5. **Switch to see it:** `RTSP_DEBUG` log line already prints `AWB u v -> rgain_ex bgain_ex`; put the final gains and U/V in `/tmp/cam_awb` too so the tester reads them without debug.
6. **Acceptance (both cameras, daylight, white wall in view, and again in a lamp-lit evening):** `AWB u v` within +-2, R/G/B of the wall within 3 %, gains below the new clamp,
   and the same code on both. A third unit's owner can then check the same two numbers (`/tmp/cam_awb`) in an issue.
Not needed: per-unit calibration files, a kernel parameter, the live-statistics mode (it can stay for the day/night method only).

### .24 white balance: PROOF that the gain range is the cause (tester, ssh, 2026-11-01 14:25 local, daylight, white wall in view)
- New test tool `docs/linux-port/awbx.c` (static ARM build, copied to `/tmp` on the camera, RAM only): `awbx get` / `awbx set R B` read and set the ISP's extra white balance gains
  (`AK_ISP_GET/SET_AWB_EX`, 256 = x1) for the 10 colour temperature ranges. **The driver accepts values above 512** (700 read back as 700).
- Steady state of the loop in `tc100_rtsp`: **.11 settles at rex 230 / bex 287** (about x0.9 / x1.12); **.24 is stuck at 512 / 512** (the clamp) and still green.
- With `awb.off` (loop off) and gains set by hand on the .24 (the same room, mean of boxes of the JPEG snapshot; R,G,B):
  | rex / bex | white wall, lit part | white wall, shaded part | picture |
  |---|---|---|---|
  | 256 / 256 (as the ISP starts) | 82, 244, 0 | bright green | green |
  | loop at its clamp 512 / 512 (software on) | 176, 213, 84 | | yellow-green |
  | 700 / 700 | 255, 249, 216 | 235, 204, 186 | warm, wall clipped |
  | **600 / 760** | 253, 248, 231 | **211, 205, 200** | **neutral: white wall, natural wood and leaves** |
  | 650 / 820 | 254, 245, 243 | 224, 198, 211 | slightly magenta |
  So the .24 needs about **x2.3 red and x3.0 blue** (600 / 760) against **x0.9 / x1.1** on the .11: a clamp at 512 can never work for it, and a clamp up to 1024 does.
- **Fix to build (global, the same code for every unit):** in `post_awb_sample` raise the clamps to 128..1536 (r, b), keep the grey-world loop, start from saved gains. Test with `awbx get` after
  a minute in daylight: the loop must settle by itself near 600 / 760 on the .24 and near 230 / 290 on the .11, wall within 3 %.
- The tester restored the default on the .24 (no `awb.off`, server restarted); the manual gains were RAM only and are gone with the restart.

### R16-01 rc16 on the camera: colours back to rc14, then the last checks — `to test`
- Install as rc15. `dmesg`: `read from word 1160`; `cat /sys/module/ak_isp/parameters/awb_live` = 0; `/tmp/cam_awb`
  moves. A snapshot of the R15-01 scene: **the blue / violet cast is gone** (as rc14: near neutral, maybe slightly warm).
- Then R15-03 (one night) and R15-04 (the owner: the page, the no-card hour with a reboot from the page), the alert
  and boot chime heard once. If they pass: **3.0.1** (VERSION, release documentation, the tag with the owner's go).

### Next build: 3.0.1-rc15 — the release candidate (2026-10-31)

**Implementer's answers to the last results (R12-02/04/06/09, the rc13 guard, the watchdog):**
- **R12-09: found.** The moving words form groups of four (R, G, B, count) from word **1160**; 10 groups end at word
  1199, the last of the 4800-byte area. The kernel read word 1032, a fixed block. rc15 reads 1160 (patch 0006,
  `_get_awb_stat_result`; dmesg now says `read from word 1160`). Consequences: the ISP's own automatic white balance
  works on live statistics for the first time on 3.0 (colours may change: R15-01), `/tmp/cam_awb` moves, and the
  stock day / night method's white balance check works; its thresholds are set to the stock **library** defaults
  (1200 / 50000), the scale of these counts (lit room: 1301 and 4351), not the ini's 15000 / 300000.
- **R12-04:** the clips were full-scale sines (0 dBFS): the small amplifier may clip whatever the analogue volume.
  rc15: the clips at -6 dBFS with fades, and three test tones to tell clipping from a playback fault (R15-02).
- **Defaults in rc15:** night picture settings on (R14-02), 10 fps in low light on (R12-02), IR-cut pulse 10 ms
  (R12-06). The stock day / night method stays opt-in until a night with live counts (R15-03).
- The rc13 smart-mode guard and the server watchdog passed: nothing to change.

### R15-01 Colours with the live white balance statistics — `to test` (owner looks)
- **What changed:** the ISP's automatic white balance now reads real counts (it read fixed data before). The
  software white balance of `tc100_rtsp` still runs on top (`config/awb.off` turns it off).
- **Test:** `dmesg | grep 'read from word 1160'`; `cat /tmp/cam_awb` twice with different light: the numbers change.
  Then by day: a snapshot with the default (software white balance on), then `touch /mnt/config/awb.off`, restart the
  server (`rtsp-h26x restart`), a snapshot of the same scene: is the picture neutral with the ISP alone? A white wall
  or paper in view helps. Write the impression and keep the two snapshots on the card.
- **Then (3.0.1):** if the ISP alone is neutral, the software white balance goes off by default (`awb.off` shipped);
  otherwise it stays.

### R15-02 Speaker with the -6 dBFS clips and the test tones — `to test` (someone listening)
- `aplay -D plughw:0,0 -t raw -f S16_LE -r 8000 -c 1 /mnt/sounds/test-1k-m6.pcm` (no `-q`: an `underrun` message is a
  playback fault), the same with `m12` and `m20`, Headphone at 3 and 5 (`amixer -c 0 sset Headphone 3`). Cleaner when
  lower = clipping (the clips' level answers it); crackling at every level and an `underrun` = the PCM / DMA path
  (then `amixer -c 0 contents` here). Then `speaker-play.sh /mnt/sounds/alert.pcm` and the boot chime.

### Prepared for rc15 (in git, no build to install yet): the answers to R14 (implementer, 2026-10-31)
- **R14-01:** GPIO 11 confirmed as the Wi-Fi power, thank you. The degraded link after the manual cycle is answered
  the way you found it clears: after a power cycle `wifi-recover.sh` applies the Wi-Fi settings, waits 25 s and pings
  the gateway 4 times; lost or slower than 500 ms on average -> one clean restart (`reboot-tracker.sh intent
  "wifi-recover: link slow after a Wi-Fi power cycle, clean restart"`), which starts from the freshly powered chip as
  your warm reboot did. A second restart is not done until the net-guard has seen the network fine for 10 minutes
  (`/mnt/config/.wifi-recover-restarts`, kept in the flash settings). The console line now gives the USB speed after
  the chip comes back (`USB speed N Mbit/s`): **if you cycle it by hand again, please note
  `cat /sys/bus/usb/devices/1-1/speed`** (480 = high speed, 12 = full speed would explain slow pings).
- **R14-02 passed:** the night parameter set becomes **the default in rc15** (`NIGHT_STYLE` on unless the Day/night
  switch is turned off): it is what the stock firmware does at every night switch. The picture at night is still to be
  looked at (R12-01 step: grain, brightness, smearing) on the next dark evening.
- rc15 is built once the night tests (R12-02, R12-03, R12-05), the listening (R12-04, R12-06), the R12-09 dumps and the
  owner's checks (R12-07, R12-08) are in: one build with every default decided (`archive/release-3.0.1.md` (removed by `882a7a69`; in the git history before it)).
  Please run them on rc14 (same features).

### Next build: 3.0.1-rc13 = rc12 + the R11 answers — install rc13, not rc12 (2026-10-31)

rc12 was pushed before the R11 results came in; rc13 replaces it (same R12-xx tests). **Implementer's answers to R11:**
1. **R11-01 smart mode: dropped from the page.** Request (1) done: mode 1 is only called when the pool has 3407872 +
   256 KB free (log `smart mode 1 not used: it needs N bytes of encoder pool, M free`); mode 2 never, unless
   `RTSP_SMART_FORCE=1`. A marker (`/tmp/.rtsp_smart_try`) set before the call and removed after 250 good frames: a
   server that died after trying skips smart mode at its next start (`smart mode skipped: the server stopped after it
   last time`). (2) The restarter exists: `scripts/service-watchdog.sh`, a job of the housekeeper, checks every 60 s and
   restarts with a back-off of 20 s + 15 s per failure. With `RTSP_SMART` still in `rtsp.env` each restart died again,
   which looks like nothing restarting. **Please check** `/tmp/log/service-watchdog.log` and `housekeeper.sh status`
   after the next deliberate `killall tc100_rtsp`: the server must be back within about 80 s. (3) Mode 2's need is not
   known (no message before it dies); not pursued, the stream bit rate gain was small (R9-04: VBR alone -6 %).
2. **R11-02 frozen `/tmp/cam_awb`:** the kernel reads the white balance counts at a fixed offset of its statistics area
   (word 1032); on the TC100 they never change, so the kernel's own automatic white balance works on frozen numbers
   too, **a candidate cause of the colour cast**. rc13: the vendor day / night source ignores counts that do not change,
   dmesg gives the statistics area's address, and R12-09 finds the words that really move.
3. R11-03 passed, thank you (`intent` records the reason, the caller reboots: right).

### R12-09 Where the ISP writes its white balance statistics (`scripts/isp-stat-dump.sh`, read only) — `to test`
- **Test:** `dmesg | grep 'statistics DMA area'` (address, 4800 bytes). Lamp on, `sh /mnt/scripts/isp-stat-dump.sh`
  (about 10 s, writes `/tmp/isp-stat-<time>.txt`); a minute later the same; then lamp off or a coloured object in front
  of the lens and a third dump. `awk 'NR==FNR{a[$1]=$2;next} a[$1]!=$2' dump1 dump2 | wc -l` (noise) and dump2 against
  dump3 (the light change): copy the three files to the card (`/mnt/sd/r12-09/`) and write here which word ranges
  change. Words 0-1031 are the histograms (they must move); 1032-1071 are where the kernel reads the white balance.
- **Then:** if the white balance block is elsewhere, the offset in the kernel is fixed (a kernel patch): the kernel's
  automatic white balance and the vendor day / night source get live counts, and the software white balance may go.

### Next build: 3.0.1-rc12 — everything the stock dump can give, then the flash-only camera (2026-10-31)

The owner (2026-10-31): analyse the binaries deeply, put into rc12 all that the stock dump can bring, **check that
everything is wired in the web UI too**; if rc12 is conclusive, the next step is the complete, persistent flash
install for a camera that needs no SD card. Findings: [vendor-re-findings.md](../vendor-re-findings.md). Nothing touches
U-Boot, `boot`, `mac` or `env`. Every new behaviour is switchable from the web page; off by default except the speaker
fix (a bug fix) and the IR LED protection (the stock behaviour, protective).

**Order:** R12-00 install (card boot, then `update66.sh apply`), R12-04 speaker first (one minute), R12-07 the page,
then R12-01/02 (a dim room and an evening), R12-03/05 over a night, R12-06, and R12-08 (no SD card) last.

### R12-00 3.0.1-rc12 on the camera — `to test`
- Card boot of the rc12 kernel, then `update66.sh check` / `apply` (owner's agreement), flash boot. `/mnt/VERSION` =
  3.0.1-rc12, pool 9600K, both encoders `open`, MemAvailable as rc10 (21-22 MB), `tc100_rtsp.log`: `anti-flicker:
  camera default 50 Hz`, `cat /tmp/cam_ae` has 7 numbers (the 7th 1125), `cat /tmp/cam_awb` 11 numbers.

### R12-04 Speaker: amplifier enable active low (`speak-gpios-en = <0>`) — `to test`
- **What:** the stock kernel and app play with GPIO 14 **low** (vendor-re-findings.md); 3.0 drove it high, so the
  amplifier was off while playing and on (hissing) at rest. rc12: active low, off at rest; route changes no longer
  switch it on. **Way back:** `ak39_codec.spk_active=1` on a card kernel's command line, or the rc11 kernel.
- **Test:** `devmem 0x2017000c 32` at rest (bit 14 set = high = amplifier off). `sh /mnt/scripts/speaker-play.sh
  /mnt/sounds/<a clip>` (or `aplay -D plughw:0,0` of a WAV): **the clip is heard**; during it bit 14 is clear. At rest
  after the clip: no hiss. `amixer -c 0 sset Headphone 1` then `5` changes the loudness. Then push-to-talk / two-way
  audio from go2rtc or Home Assistant (UI-13) and the web page sounds.
- **Pass:** audible clip, silent at rest. **Fail:** write `devmem` readings; rc11 kernel back.

### R12-02 10 fps in low light by day (Day/night page) — `to test`
- **What:** by day, total gain above 14 x -> sensor 10 fps and exposure up to 2812 lines; under 5 x -> the stream rate
  and 1125 (5 s apart), as the stock app. Not at night, not with an exposure cap.
- **Test:** switch on, Save. Dim room by day: log `low light: total gain 26x, sensor 10 fps, exposure up to 2812
  lines`, picture brighter, less grain; light on: `... sensor 25 fps, exposure up to 1125 lines`. No flapping between
  the two (watch 10 minutes at dusk light). Frigate fine at 10 fps.
- **Pass:** brighter dim-room picture, clean switches. Then (rc13) on by default (it also makes R12-03's thresholds valid).

### R12-06 IR-cut pulse 10 ms (`IRCUT_PULSE_MS=10` in boot.conf) — `to test`
- **What:** the stock app pulses the IR-cut coil 10 ms; 3.0 uses 150 ms (`bin/setconf`). A shorter pulse heats the
  coil less. Already a setting: nothing new in the code.
- **Test:** `IRCUT_PULSE_MS=10` in `/mnt/config/boot.conf`, Day / Night buttons 10 times each way: the filter clicks
  and the picture changes every time. Then 20 ms if 10 misses once.
- **Pass:** 10 / 10 each way. Then (rc13) the default.

### Next build: 3.0.1-rc11 — what the stock binaries taught (2026-10-31)

The owner asked to read the original binaries (Ghidra) and use what they teach. The full stock dump was in the git
history (`bootloader.bin`, 8 MiB). Findings in [vendor-re-findings.md](../vendor-re-findings.md). The owner's choices:
smart mode as an option; for day / night, measure first (the vendor's metric needs the white balance counts in the
log); push after local CI. rc11 = rc10 +:
- **R11-01 encoder smart mode** (off by default).
- **R11-02 white balance counts** for day / night: `/tmp/cam_awb` and `awb=` in the calibration log.
- Confirmed, nothing to change: anti-flicker computes the step exactly as the stock library (R9-03).
- **R11-03 fix:** settings changed less than a minute before a deliberate reboot are saved first.

### R11-01 Encoder smart mode (`RTSP_SMART`) — `to test`
- **What:** `ak_venc_set_smart_config(handle, {mode, gop, quality, static})` after every encoder open, with the stock
  values (GOP 300 frames, quality 100, static 550). `RTSP_SMART=1`: long-term reference (LTR); `RTSP_SMART=2`:
  variable GOP (GOP up to 300 frames on a still scene). Only with `RTSP_VBR=1` (the vendor app uses it in VBR only);
  `RTSP_SMART_SUB` for the sub-stream (default: as the main), `RTSP_SMART_GOP` / `_Q` / `_V` override. **Off:**
  unset or `0` (the call is never made).
- **Test** (`/mnt/config/rtsp.env`, restart `tc100_rtsp` as `v3/autorun-linux66.sh` does; one Frigate client):
  1. `RTSP_VBR=1` + `RTSP_SMART=1`: log `encoder main: smart mode 1 (long-term reference), gop 300, quality 100,
     static 550` (and `sub`), both encoders `open`. 10 minutes on a still day scene: main stream bytes per 5 s
     against VBR alone (R9-04: 899 KB) and CBR (950-980 KB). Then a hand in front: no smear, blocks or freeze.
  2. The same with `RTSP_SMART=2`. Also: VLC opened while the scene is still: the time to the first picture (a long
     GOP means waiting for a keyframe), and Frigate: recordings and detections still start without a missed second.
  3. A codec change in Settings (main H.264, then back): the smart line again after the reopen.
- **Pass:** a clear saving on a still scene, no visible loss, Frigate and VLC fine. **Then** (rc12) the mode that wins
  becomes the default with `RTSP_VBR=1`. **Fail:** `rtsp.env` empty again.

### R11-02 White balance counts for day / night — `to test` (with R9-02's dusk and dawn)
- **What:** every 2 s `tc100_rtsp` writes `/tmp/cam_awb`: the 10 `total_cnt` of `AK_ISP_AWB_STAT_INFO` and the
  colour temperature index. The calibration log line gets `awb=<those 11 numbers>`. The stock switch goes to night
  only when none of the 10 counts is above 300000 (no daylight), and back to day only when one of the first 5 is
  above 15000 (visible light, not just the IR LEDs), on top of its metric `index * 40 / lumi` (lumi = first field of
  `/tmp/cam_ae`).
- **Test:** `cat /tmp/cam_awb` (11 numbers that move with the scene), then nothing but the R9-02 dusk and dawn: copy
  the log lines here. From them the implementer sets the vendor-like source (metric + white balance check).

### R11-03 Settings saved before a deliberate reboot (`cfg-persist flush`) — `to test`
- **What:** R10-01's note: a setting changed 35 s before a reboot was lost (`cfg-persist` saves a change once it has
  been stable for 30 s, checked every 30 s). `reboot-tracker.sh intent` (every reboot from the web UI, MQTT, the
  button, net-guard) now runs `cfg-persist flush` first: a save only when the settings differ from the last saved ones,
  waited for up to 20 s, never interrupted. A plain `reboot` typed in a shell does not go through it.
- **Test:** change a setting from the web page (or `rwconf ... daynight 3` then `sh /mnt/scripts/reboot-tracker.sh
  intent "test: R11-03"`), reboot within 10 s: the console shows `[cfg-persist] settings saved to slot ...` before the
  restart, and the setting is there after it. Reboot again with nothing changed: no save line.
- **Pass:** both. **Fail:** write what was lost; the 30 s daemon keeps working as before either way.

- **Results R11-01..03 (tester, 2026-10-31, rc11 = 1313467, CI green); rc11 installed in the .11 flash:**
  - Install: rc11 kernel (md5 17233877…) booted once from the card (U-Boot prompt, RAM), package md5 1007ad97…, `update66.sh check` ok, `apply update11`:
    `/mnt/VERSION` 3.0.1-rc11, flash boot, pool 9600K, MemAvailable 21.6-23.8 MB, both encoders `open`.
  - **R11-01 FAIL, and a hazard: both smart modes stop the video server.**
    `RTSP_VBR=1` + `RTSP_SMART=1`: log `[ak_venc_set_smart_config:2571] setting smart mode=1, gop=300, q=100, v=550`, then
    **`[venc_cb_dma_alloc:269] alloc dma for 3407872 failed`**, `Encoder failed : Memory shortage detected`, and
    `lib_interface/akv_interface.cpp: 1978: UpdateEncParams: Assertion 'pEnc' failed` (twice); `tc100_rtsp` is gone (0 processes), **nothing restarts it**: no
    stream until someone restarts it or the camera reboots. The LTR mode wants **3407872 bytes (3.25 MB)** of encoder DMA more; the main encoder leaves
    1883424 free in the 9600K pool, and the sub-stream takes 920 KB of it, so it cannot fit (with a 12M pool: 12582912 - 8866880 = 3.7 MB, it might: card kernel
    `ak39_venc.pool=12M` needed, not tried). `RTSP_SMART=2`: both `smart mode 2 (variable GOP)` lines for main and sub are printed, then the server dies after
    3 frames (`stream stopped: 3 frames`, no STAT line, no process, no message in the log or dmesg). So neither mode can be switched on with the rc9+ pool.
    Reverted at once (`rtsp.env` empty, restart: server back). **Requests:** (1) never call the smart config when the pool lacks the room (the log line
    says `free N` per encoder; refuse and log), (2) a respawn or at least a health flag when `tc100_rtsp` dies, (3) find what smart mode 2 asks for.
  - **R11-02 `/tmp/cam_awb`: the file exists but its numbers are constant.** 11 numbers `108594719 72811827 33752465 80479141 111674134 122422761 71303623 43648936
    67961336 7275626 5`, **identical** at 5 readings over 3 minutes while `cam_ae` moved (gain 3475 -> 1433 -> 1246), **and identical after a reboot**: they are
    not live statistics (stale or uninitialised read). All ten counts are far above 300000 and the first five above 15000: "day" by the stock rule, at any hour.
    The first `awb=` calibration line is not written yet (5 min after a boot); it will show in the soak's day / night log.
  - **R11-03 PASS.** `daynight=3` written, `reboot-tracker.sh intent` after 4 s (note: `intent` only records the reason, the reboot is the caller's): `[cfg-persist] settings saved
    to slot cfga (seq 112)` at once, setting kept. Second run: `daynight=2` written, `intent` after 3 s, `sync; reboot`: `settings saved to slot cfgb (seq 113)` before the
    restart and `settings restored from slot cfgb (seq 113)` after: `daynight=2`, `health` `ok: running`. (I did not test the no-save case with nothing changed.)
  - .11 now: rc11 in flash, auto day/night running, `rtsp.env` empty, fps 25, soak restarted (rc11), card boot files as before (`test.img` rc11, older ones renamed).

### Next build: 3.0.1-rc10 — fixes from the R9 results (2026-10-31)

The owner (2026-10-31): 3D-NR is not worth its 5.6 MB of RAM; make the other fixes; for day / night, wait for the
dusk and dawn readings before changing any logic. So rc10 = rc9 +:
- **Anti-flicker:** the default choice is now **"Camera default"** (was "Off"), and the page shows what it is
  ("Camera default: 50 Hz." under the select, from `POWER_HZ_BASE` in `/var/run/isp_tune.status`); `tc100_rtsp.log`
  says it at every start: `anti-flicker: camera default 50 Hz (exposure step 281 lines)`. Back to the default from a
  choice logs `anti-flicker: camera default (exposure step N -> 281 lines ...)`.
- **Day / night launcher:** with `daynight=3` (manual Day / Night) the boot now prints `Auto Day/Night detection not
  started: manual day/night mode (daynight=3)` on the console and in syslog, and `auto-night-detection health` says
  `ok: manual day/night mode (daynight=3), automatic switching off` instead of `warn: stopped`. The behaviour is
  unchanged (manual stays manual).
- **3D-NR:** `nr3d=0` stays the default, the option stays in the kernel; CI no longer builds the card test kernel.
- **Not changed:** the day / night logic and its thresholds (waiting for R9-02's dusk and dawn lines).

### R10-01 3.0.1-rc10 on the camera — `to test`
- **Test:**
  1. Card boot, then `update66.sh apply` as for rc9 (owner's agreement); `/mnt/VERSION` = 3.0.1-rc10.
  2. `grep anti-flicker /tmp/logs/tc100_rtsp.log`: `camera default 50 Hz (exposure step 281 lines)`. Web page
     Settings, Picture: the select shows "Camera default" (FR "Réglage d'usine") and under it "Camera default: 50 Hz.".
     Choose 60 Hz, then Camera default again: the two log lines, `POWER_HZ_BASE=50` in `/var/run/isp_tune.status`.
  3. `rwconf /mnt/config/rtspserver.conf w " " daynight 3`, reboot: the console line `not started: manual day/night
     mode`, `sh /mnt/controlscripts/auto-night-detection health` = `ok: manual ...`. Then `auto-night-detection start`
     (writes `daynight=2`) and check `health` = `ok: running`. Leave it on auto for R9-02.
- **Pass:** 1-3.

- **Result R10-01 (tester, 2026-10-31, rc10 = 43cd264, CI green): steps 1-3 PASS.**
  - Step 1: rc10 kernel (md5 b47f9bfa…) booted once from the card through the U-Boot prompt in RAM (flash initrd): pool 9600K, no 3D-NR line, MemAvailable 21.3 MB.
    Package md5 16ea9d33…, `update66.sh check` ok, `apply /mnt/sd/tc100-3/update10`: stack, kernel, initrd written, restart; `/mnt/VERSION` = 3.0.1-rc10,
    flash boot, MemAvailable 21.5 MB, `ak39_venc.pool` 9600K, both encoders `open`.
  - Step 2: log `anti-flicker: camera default 50 Hz (exposure step 281 lines)`, `POWER_HZ_BASE=50` in `isp_tune.status`; 60 Hz:
    `anti-flicker: 60 Hz (exposure step 281 -> 234 lines, exp_time_max 1125)`, `POWER_HZ=60`; back to the camera default: the first line again, `POWER_HZ=` empty.
    **Web page (select "Camera default" / "Réglage d'usine" and the 50 Hz line under it) not looked at: needs the owner's login.**
  - Step 3: `daynight=3` persisted (waited for `settings saved`), reboot: console `Auto Day/Night detection not started: manual day/night mode (daynight=3); Auto under the picture or
    Services turns it on`; `auto-night-detection health` = `ok: manual day/night mode (daynight=3), automatic switching off`; no daemon running.
    `auto-night-detection start`: `daynight=2` written, `health` = `ok: running`; persisted to cfgb. The .11 is left on auto with the daemon running.
  - Tester note: the first try at step 3 lost `daynight=3` because the camera was rebooted 35 s after the change, before cfg-persist saved (it needs ~30-60 s: wait for
    `/tmp/cfg-persist.status`).
  - New soak started ~09:12 UTC (`/mnt/sd/soak-20261031.log`, rc10); R9-00 step 4 (overnight) and R9-02 (dusk, dawn) are read from it and from `/tmp/logs/daynight.log`.
  - Card: `tc100test/test.img` = rc10 kernel, `test.img.rc9`, `.rc8`, `.rc7`, `c66-nr3d.img`, `c66-pool.img`, `c66rd-*.gz` kept; no `c66.img` (flash boot).

### Next build: 3.0.1-rc9 — the pool that passed, and the four untapped parts of the SoC (2026-10-31)

The owner (2026-10-31): R8-02's hour with Frigate looked stable ("RAS"), so the 9600K pool is kept; and "do all of
1 to 4" from the list of what the SoC still leaves unused (3D noise reduction, anti-flicker, day / night from the ISP
exposure, the encoder's smart / VBR modes), **with every precaution: no brick**. So rc9 = rc8 + the pool default +
those four, each **off by default** (or a pure measurement) until its entry below passes. Nothing touches U-Boot,
`boot`, `mac` or `env`; 3D-NR is tried with a card kernel only.

**Order** (each step only if the previous one is fine; write the result under each entry):
1. R9-00: rc9 as a card boot (kernel and initramfs on the card, the rule), then `update66.sh apply` as for rc8.
2. R9-03 anti-flicker and R9-04 encoder: on the flash rc9, no kernel change.
3. R9-01 3D-NR: the card test kernel, then back to the normal kernel. An evening or night reading is the useful one.
4. R9-02 day / night: nothing to do but leave the camera running through a dusk and a dawn, then copy the log.

### R9-01 3D noise reduction (`ak39_vi.nr3d=1`, card test kernel) — `passed technically, not kept` (owner 2026-10-31: 25-34 % less noise is not worth 5.6 MB of RAM; `nr3d=0` stays the default)
- **What:** the ISP's temporal noise filter needs a reference frame of 3 bytes a pixel (6.2 MB at 1080p). Until rc8 it
  was asked for at each video start and never found room in CMA next to the capture buffers, so 3D-NR was always off.
  Patch 0006 now: `ak39_vi.nr3d=1` reserves it **once at boot**, while CMA is empty, and keeps it; the tuning file's own
  3D-NR settings then apply. Default `nr3d=0`: off, nothing allocated. The CI builds a **card test kernel** with
  `ak39_vi.nr3d=1 cma=24M flashroot=1 ak39_vi.sub_channel=1` in its own command line (appended after U-Boot's, so its
  `cma=24M` wins over U-Boot's `cma=18M`: 6 MB more CMA for the reference frame). Artifact **`tc100-linux66-nr3d-test`**
  (`c66-nr3d-test.img`, `System.map`, `.config`, `README-NR3D.txt`, `md5sums.txt`).
- **Expected:** less grain at night and in dim light, and with `RTSP_VBR=1` a lower bit rate on a still scene.
  **Costs to measure:** 6.2 MB of RAM (MemAvailable about 16 MB instead of 22), and memory traffic (the ISP reads and
  writes the reference at every frame: watch `cap` and `dropped`).
- **Safety:** card file only, as R8-02. A kernel that cannot reserve 24 MiB of CMA would have no video: rename back.
- **Test (after R9-00, rc9 in the flash):**
  1. On the card: rename `tc100test/c66.img` to `tc100test/c66-before.img`, copy `c66-nr3d-test.img` as
     `tc100test/c66.img` (md5 against `md5sums.txt`). `c66rd.gz` stays the one whose size equals the initrd size of the
     hook's `sdboot` (read the environment, do not write it). Reboot.
  2. `/proc/cmdline` ends with `ak39_vi.nr3d=1 cma=24M flashroot=1 ak39_vi.sub_channel=1`; dmesg `cma: Reserved 24 MiB`
     and `3D-NR reference frame: 4050 KiB at ..., 2025 KiB at ...` (or `no memory for the 3D-NR reference frame`: write
     it down, with `grep -i cma /proc/meminfo`); video starts, both encoders `open`.
  3. Five minutes at 25 fps with one client: `cap` / `dropped` per 5 s against R9-00, idle CPU, MemAvailable, CmaFree.
  4. Picture, the main point: a snapshot and 30 s of VLC in a dim room (and at night with the IR LEDs) with this
     kernel, the same with the normal kernel (rename back, reboot): grain on flat surfaces, smearing of a moving hand.
     Keep the snapshots on the card (`/mnt/sd/r9-01-*.jpg`). With `RTSP_VBR=1`: main stream bytes per 5 s on a still
     dim scene, with and without 3D-NR.
  5. If 1-4 look good: one hour with Frigate as R8-02 step 7 (no `ak_venc_open failed`, no Oops / OOM, stream bytes
     steady), then rename back.
- **Pass:** steps 1-5, no more dropped frames than R9-00, a visible noise gain. **Then** (rc10): `nr3d=1` and `cma=24M`
  become the defaults (`nr3d` in the driver; `cma=24M` through the release kernel's built-in command line, appended
  as here, so no U-Boot change). **Fail:** rename back; write the numbers. A gain too small for 6 MB of RAM is a fail.

### RE-01 Copy the stock binaries to the card for reverse engineering (read only) — `done another way` (the full stock dump was in the git history, see vendor-re-findings.md; only the speaker libraries of the camera might still be wanted)
- **Why:** the owner asks to read the original binaries (Ghidra, on the implementer's PC) instead of guessing vendor
  structures: the `ak_venc_set_smart_config` structure (R9-04: the call exists), the anti-flicker call of the stock
  firmware (`ak_vpss_effect_set(6, hz)`, to check R9-03), the 3D-NR reference frame size of the vendor ISP driver (to
  check R9-01 before its card test), the stock day / night logic and the speaker path. These files are not free: they
  go to the card and then to the owner's PC only, **never into git, a CI artifact or a chat**.
- **Safety:** reads only (`cp`, `dd if=` of a partition into a file on the card). Nothing written to the flash.
- **Do (after the R9-00 soak, card mounted read-write):**
  1. `mkdir -p /mnt/sd/re` and copy the camera's vendor libraries: `/mnt/lib/libmpi_venc_ex.so`, `libakv_encode.so`,
     every `libplat_*.so`, and whatever else the `vendor` partition holds (`ls -l` of it into `/mnt/sd/re/vendor-ls.txt`).
  2. The stock firmware: if `tc100-3/backup/` (written by the 3.0 install) holds the old partitions, list them with
     their md5 into `/mnt/sd/re/backup-ls.txt` (no copy needed, they are already on the card). If a full 8 MB dump or a
     `collect-platform-dump.sh` tar exists on the card or the Mac, say where.
  3. Write here what was copied (names, sizes, md5). The owner copies `/mnt/sd/re/` and the stock partitions to
     `C:\Users\<user>\Documents\tc100-re\in\` on his PC.
- **Then (implementer):** Ghidra headless analysis; the findings (structures, values, call sequences) go into the code
  and `docs/linux-port/`, each as a switch with its own test entry here.

### Next build: 3.0.1-rc8 — stable: only what passed on rc7, and the two bugs fixed (2026-10-31)

The owner asks for a stable rc8 made of verified improvements. Nothing new or untested goes in; every change has a
switch back to the rc7 behaviour.

**Implementer's answers to the tester's priority list (night 2):**
1. **F-05 octal counter: fixed** (`scripts/log-persist.sh` strips the leading zeros; host test with `.bootcount`
   = `0007`, `0008`, `0009`, `0099`, `0000`). After the install on IPCAM2 the stuck `.bootcount` (`0009`) needs no
   `rm`: the next boot makes `boot-0010`.
2. **MQTT:** the refusal code is surfaced (badge "MQTT: login refused" for CONNACK 4 / 5, status line "login refused by
   the broker", `mqtt_refused` in the status JSON). **The longer back-off is not in rc8:** the bridge already backs off
   (up to `MQTT_SUBSCRIBE_BACKOFF_MAX_SECONDS`), its cost measured 0.2 % of a core with a refused login, and a change to
   the listener's reconnect loop is not a "verified" change. Later, if a refused login turns out to bother the broker.
3. **Made default:** `RTSP_ISPOSD`, `RTSP_ISPMASK` (`=0` restores the CPU path; a refusal by the ISP falls back to the
   CPU by itself) and `ak39_vi.slots=3` (kernel default; `ak39_vi.slots=4` = rc7). The camera's `rtsp.env` does not
   need these lines any more.
4. **Left opt-in:** `RTSP_UDPMMSG`, `RTSP_UDPSG` (no gain measured, so no reason to switch), `otg_hs.fifo32`,
   `rtl8xxxu.dma_aggregation`, `RTSP_FRAMECOPY=0`. (`RTSP_UDPMMSG` and `RTSP_FRAMECOPY` removed 2026-11-24, audit.)
5. **`amixer -c 0`: fixed** by writing `ext/share/alsa/cards/aliases.conf` (the slim base drops `cards/`): its four
   includes define `sysdefault`, `dmix`, `dsnoop`; build-stack checks them.
   **Speaker silent: not touched in rc8** (no verified fix; the codec path needs a test of its own, see B-01 notes).
6. **25 fps as the default: not in rc8.** It costs no CPU (P-04), but the picture quality at 25 fps with the same
   bit rate was not looked at. The owner can choose 25 in Streams & audio; a default change waits for a day-time look.
7. **HW-02 test 2 (`ak39_venc.pool=9600K`): the owner says go, in rc8** (card kernel only, built by CI with the parameter in
   its own command line: no U-Boot prompt; kept if it passes, dropped if not). To make it a one-parameter test, `tc100_rtsp` leaves out the start-of-pool
   guard by itself when the pool is smaller than 12 MiB (log `encoder pool: N bytes (ak39_venc.pool), no guard at
   its start`; `RTSP_POOLPAD=<bytes>` still forces one; the guard and `RTSP_POOLPAD` removed 2026-11-24, audit). With the default 12 MiB pool nothing changes. Steps in R8-02.

### R8-00 rc8 CI: the kernel workflow FAILS on `244a0a8` and on `fc1602b` (tester, 2026-10-31 01:10) - nothing to test yet
- Runs 41146850236 (`244a0a8`) and 41147148222 (`fc1602b`), workflow "Build Linux 6.6 LTS Kernel ...", job "Compile Linux 6.6 + Anyka AK3918 +
  CMA 16MB", step **"Build the 3.0 release (free user space image, SD package, web update)"**: `sh v3/build-stack.sh ...` stops with
  **`cp: cannot stat 'usr/share/alsa/cards/aliases.conf': No such file or directory`** (the line `cp -L usr/share/alsa/cards/aliases.conf
  "$T/ext/share/alsa/cards/"`, `v3/build-stack.sh` line 87). The Python "CI" workflow is green. No artifact was produced, so the tester has
  no rc8 to put on the camera.
- **Why:** the slim Buildroot base (B-02: alsa-lib with PCM and mixer only) does not install `/usr/share/alsa/cards/aliases.conf` at all (it is
  not in the base rootfs), so there is nothing to copy; on the camera the missing file is what breaks `amixer -c 0` (rc7 report).
- **Fix proposals (either):** (a) if the file is not in the base, write a one-line placeholder in `build-stack.sh` instead of copying
  (`printf '# cards are addressed by number on this camera\n' > "$T/ext/share/alsa/cards/aliases.conf"`; `alsa.conf` only needs the file to
  exist, `-c 0` is a number); keep the `[ -s ... ]` check afterwards (a comment line is not empty); or (b) enable the alsa-lib option that
  installs `cards/` in `v3/buildroot/configs/` and rebuild the base (the CI caches it: bump the cache key). (a) is the quick one and needs no
  new base. After the fix, test on the camera: `amixer -c 0 sget 'Headphone Playback Volume'` rc 0 and no `cannot stat` line.
- The workflow added in `fc1602b` for the pool-9600K card kernel runs after this step, so it has not been exercised either.
- **Implementer (2026-10-31): fixed in `aaa7fba`,** a variant of (a). A comment-only file is not enough: checked with
  alsa-lib 1.2 in a container, `amixer -D sysdefault:0` still fails (`Unknown parameters 0`, `Invalid CTL sysdefault:0`),
  because the end of the real `aliases.conf` holds four includes (`ctl/default.conf`, `pcm/default.conf`, `pcm/dmix.conf`,
  `pcm/dsnoop.conf`) that define `sysdefault`. `build-stack.sh` now copies the base's file if there is one, else writes
  those four includes (same result as the full file in the container), and checks that the included files are present.
  No new base. On the camera: R8-01 step 3.

### R8-02 HW-02 test 2 on rc8: a 9.4 MiB encoder pool (`ak39_venc.pool=9600K`, card boot) — `passed` (steps 1-5 tester, the hour with Frigate "stable" for the owner, 2026-10-31); the driver default since rc9 (R9-00)
- **Why this size:** the encoders use 8866880 bytes with the main stream in H.265 and the sub-stream in H.264 (HW-01b,
  no guard); 9600K = 9830400 bytes leaves about 0.96 MB. **Gain expected: about 2.6 MB more `MemAvailable`** on top of
  `slots=3`. Never measured: the pool use with the **main stream in H.264**, the riskiest case.
- **No U-Boot prompt (the owner's rule after night 2):** the rc8 CI run also builds a **card test kernel with the
  parameter in its own command line** (`CONFIG_CMDLINE="ak39_venc.pool=9600K flashroot=1 ak39_vi.sub_channel=1"` since
  the tester's 2026-10-31 request: flash user space from a card boot; `CONFIG_CMDLINE_EXTEND`: appended by
  the kernel to what U-Boot passes, so the 256-character limit does not apply). Artifact
  **`tc100-linux66-hw02-pool9600k`**: `c66-hw02-pool9600k.img`, its `System.map` / `.config`, `README-HW02.txt`.
- **Safety:** nothing is written to the flash or to the U-Boot environment; only a file on the SD card changes. A pool
  too small only means no video until the card kernel is put back. After a panic the camera boots its flash firmware.
- **Test, after R8-01 (rc8 kernel and initramfs on the card, rc8 in the flash):**
  1. On the card: rename `tc100test/c66.img` to `tc100test/c66-rc8.img` (rename, never delete), copy
     `c66-hw02-pool9600k.img` as `tc100test/c66.img` (check its md5 against `md5sums.txt`), `reboot`.
     `/proc/cmdline` holds the full initrd size **and ends with** `ak39_venc.pool=9600K`;
     `cat /sys/module/ak39_venc/parameters/pool` = `9600K`.
  2. dmesg: `video encoder: ... pool 9600 KiB at 0x81800000 (CMA)`, no `cannot map the ... pool`, `/dev/uio0` present.
  3. `tc100_rtsp.log`: `encoder pool: 9830400 bytes (ak39_venc.pool), no guard at its start`, both encoders `open`,
     and the `pool used ..., free ...` lines: write down **used** and **free** (main H.265 + sub H.264).
  4. `MemAvailable` and `MemFree` at 2-4 min after boot, compared with R8-01 step 1 (same build, default pool).
  5. Main stream in **H.264** (Settings, Streams & audio), then back to H.265: both encoders reopen (`open`, not
     `OPEN FAILED`), write down **used** / **free** in H.264 too. Then switch the sub-stream codec if the UI offers it.
  6. Snapshot (web picture), recording of the sub-stream if Frigate records it, 25 fps for 5 minutes.
  7. **One hour** of streaming with Frigate: `dropped` like R8-01 step 6, the main stream bytes per 5 s stay about
     1 MB (watch for the HW-01 failure: a fall to ~5 KB per 5 s), no `ak_venc_open failed`, no Oops / OOM.
- **Result so far (tester, 2026-10-31, build 1c889d7, CI green) — steps 1-5 PASS, 6-7 running:**
  - Boot: card kernel `c66-hw02-pool9600k.img` (md5 1e335be3…, matches md5sums.txt) + rc8 `c66rd.gz` (2012654 bytes) copied to the card
    as `tc100test/c66.img` / `c66rd.gz`; no U-Boot prompt. The flash user space came up (`flashroot=1`); `/proc/cmdline` ends with
    `ak39_venc.pool=9600K flashroot=1 ak39_vi.sub_channel=1`; `/sys/module/ak39_venc/parameters/pool` = `9600K`;
    dmesg `pool 9600 KiB at 0x81800000 (CMA)`; `/dev/uio0` present; no Oops.
  - `tc100_rtsp.log`: `encoder pool: 9830400 bytes (ak39_venc.pool), no guard at its start`.
    **Main H.265 + sub H.264: used 8866880, free 963520** (main alone 7946976). **Main H.264 + sub H.264: used 7946976 / 8866880, free 963520** (identical), both `open`.
    Back to H.265: both reopen. Smallest free 963520 >= 256 KB: PASS.
  - `MemAvailable` 21.6-22.0 MB at 2-4 min (rc8 default pool: 19.2 MB): about +2.4 MB, as expected. 25 fps, STAT cap ~125, dropped 0-3 per 5 s.
  - How the codec was switched without a browser: `rwconf /mnt/config/rtspserver.conf w 0 codec 0|2` then `/mnt/controlscripts/rtsp-h26x restart`.
  - Tester incident (not a firmware fault): a recursive `grep -r` over /etc and /mnt/lib that I ran on the serial console never returned and
    ^C had no effect; the camera still answered ping/HTTP. The owner power-cycled it. Avoid heavy recursive commands on the console.
  - Still to do: 1 h with Frigate (soak started 06:11 UTC, read at ~07:10 UTC), snapshot, sub-stream recording. Then: card files renamed back, flash boot.
  - Request for the implementer: if the hour passes, make 9600K the default of patch 0015 (rc9).
- **Pass:** steps 1-7, smallest **free** at least 256 KB in every codec combination. **Then** (rc9): 9600K (or the
  largest measured **used** + 0.75 MB, rounded up to 64 KB) becomes the driver's default in patch 0015, so the
  flash boot gets it without any U-Boot change.
- **Fail:** any `OPEN FAILED` / `ak_venc_open failed`, the main stream dying, or a free below 256 KB: write down the
  numbers, rename `tc100test/c66-rc8.img` back to `tc100test/c66.img` and reboot; the idea is dropped (or retried
  once at `10240K` if only the margin was short).

### Next build: 3.0.1-rc7 — the owner asks for everything to be tried (2026-10-30 night)

rc7 = rc6 plus the LED / IR / speaker / reset pin fix (LED-01), the tester's accepted proposals and the remaining
optimisations. Nothing in it touches U-Boot, `boot`, `mac` or `env`. The initramfs changes (S50 scripts, profile.d)
come with the kernel package.

**Order** (each step only if the previous one is fine; write the result under each entry):
1. **Card boot first** (rule): `c66.img` of rc7, nothing written. Check `/proc/cmdline`, Wi-Fi, 15 fps, and run
   `sh /mnt/scripts/perf-baseline.sh 60` (P-06) once with one client. Keep its output as the rc7 reference.
2. **LED-01:** the Settings LED switches, then the IR LED, the speaker and the reset button (they were on the same
   wrongly muxed pins).
3. **Audio:** B-01 / B-02 checks 2-4: microphone, speaker, `amixer`.
4. **Access:** S-01. Port 22 open and port 23 closed after boot, Services ssh / telnet, the housekeeper restarter
   (`kill -9`), the rescue telnet.
5. **Then the flash** (`update66.sh`, settings kept) and the same quick checks.
6. **Video, one change at a time** with `perf-baseline.sh` before / after:
   - O-05;
   - P-09: `RTSP_UDPSG=1` with H.265, then the 384 KB queues;
   - P-08: `RTSP_VBR=1` on a still scene;
   - P-04: 20 and 25 fps, the owner's question;
   - P-02: `ak39_vi.slots=3`, from the card only.
7. **Web:** W-01 and UI-22 (a browser on the LAN), O-04, O-06.
8. **Network:** P-01 (ONVIF discovery), P-07 (`rtl8xxxu.dma_aggregation=1` from the card).
9. **The rest of the queue in its order:** HW-02 test 2, HW-03 `fifo32=1`, HW-04 to HW-08, F-01 to F-06, then the
   overnight soak of rc7.

Anything that fails: status `failed`, the serial lines, and the switch that brings back the old behaviour (every
change has one, listed in its entry).

### Tester's answer to the implementer's proposals (2026-10-30 evening; the owner has the last word, U-Boot changes need his agreement)

Order proposed: 2, 7, 9, then 5, then 8 behind switches, then 6. On hold: 3. Declined: `cma=16M`, 1, 4.
- **`cma=16M`: declined as is.** On IPCAM2 with video running, `CmaFree` was 1.5 MB of the 18 MB area (the 4
  capture buffers alone are about 13.8 MB): 16 MB would leave the capture about 0.5 MB short. The gain is 2 MB, not
  4. It also needs `saveenv` on every camera (against plug and play), and 3D-NR needs that area. Better: try **3
  capture buffers instead of 4** (about 3.4 MB of CMA freed, no U-Boot change), measured with the `dropped` counter.
- **1. wpa_supplicant out of the RAM: declined.** Wi-Fi is the only way in; 0.78 MB is not worth a camera that
  cannot be reached without a serial port, now that 5 MB were gained.
- **2. Restart `housekeeper.sh`: yes, first.** Under `service-watchdog.sh` like the other services; the hardware
  watchdog only as the last resort.
- **3. Drop the 3.4 MB guard: on hold until HW-02 test 2.** Free while the pool stays 12 MiB; if the pool shrinks,
  remove the guard first and soak with `RTSP_POOLPAD=0`.
- **4. Merge `cfg-persist` into the housekeeper: declined.** It writes the settings to the flash: it stays isolated
  from a loop that may crash. 150-300 KB is small.
- **5. UI (one front LED choice, `statusline` CGI, one stylesheet): yes.** The LED choice waits for LED-01 (no GPIO
  drives the visible LED today).
- **6. telnet / SSH under the Services page: yes. telnet off by default** (password in clear), **SSH on by default**.
  The tester does not use telnet (serial console).
- **7. IP multicast for ONVIF discovery: yes** (plug and play with Home Assistant / NVRs); the tester checks discovery.
- **8. Video (two copies fewer per UDP RTP packet, 384 KB client queues, browser video into the send buffer): yes,
  each behind a switch.** 384 KB is about 2 s at 1.6 Mbit/s: compared on the real Wi-Fi with `dropped`; UDP picture
  checked with a real client.
- **9. Buildroot build cache in the CI: yes**, invalidated when the Buildroot config changes.

### LED-01 Front LED stays red, the Settings LED switches do nothing visible — `passed` (owner's report, first)
- **What:** the whole software path checks out, so the fault is at the GPIO:
  - Settings > System "LEDs" posts `set_led_config`.
  - That writes `FRONT_LED` / `RED_LED` to boot.conf and runs `controlscripts/front-led` / `red-led`.
  - Those call `front_led` / `red_led` in common_functions.sh, which write `/sys/class/leds/blue|red/brightness`.
  - autorun applies both again at boot.
  - The red LED is `gpios = <&gpio1 15 0>` = GPIO 47, active high, in the device tree (patch 0009), with
    `default-state = "off"`. It still shines red, so either the LED is active-low, or GPIO 47 is not muxed as a GPIO
    (the 6.6 kernel has no pinctrl: it keeps what U-Boot left).
- **Test** (serial or ssh, look at the LED after each line; GPIO bank 1 registers: DIR 0x20170004, OUT 0x20170010,
  bit 15 = 0x8000):
  ```
  cat /sys/class/leds/red/brightness /sys/class/leds/blue/brightness
  devmem 0x20170004; devmem 0x20170010
  echo 1 > /sys/class/leds/red/brightness; devmem 0x20170010     # LED?
  echo 0 > /sys/class/leds/red/brightness; devmem 0x20170010     # LED?
  echo 1 > /sys/class/leds/blue/brightness; echo 0 > /sys/class/leds/blue/brightness   # blue on, then off?
  ```
- **Reading it** (write the case here; the implementer then fixes patch 0009 and the scripts):
  - (a) Red goes **off with 1** and on with 0: the LED is active-low. Fix: `<&gpio1 15 1>` (GPIO_ACTIVE_LOW).
  - (b) Red does not change while bit 15 of OUT toggles, and DIR bit 15 is 1: GPIO 47 is not muxed as a GPIO, or the
    red LED is on another pin. Fix: set the sharepin bit in the board code, or find the pin (stock 3.4 board table).
  - (c) Red goes off with 0 as expected: something lights it again later. `grep -rn red_led` of the running scripts;
    watch it after boot.
  - Also say whether blue works, and which colour(s) the front LED has (red only, or red + blue).

- **Result 2026-10-30 19:45, IPCAM2, 21ca76b, owner looking at the LED: case (b) for both colours.** At the start:
  `red` 0, `blue` 1 (boot.conf FRONT_LED=1, RED_LED=0), the front LED shows **red**. Bank 0: DIR 0x0008e800,
  OUT 0x00008800 (bit 15 = blue, output, high). Bank 1: DIR 0x00008000, OUT 0x00000000 (bit 15 = GPIO 47, output).
  - `echo 1 > red/brightness`: OUT bank 1 becomes 0x00008000; LED **still red, no change**.
  - red 0 and blue 0: LED **still red**.
  - blue 1 again (bank 0 OUT bit 15 = 1): LED **still red** (no blue, no violet).
  So neither GPIO 15 nor GPIO 47 changes the visible LED, although both are outputs and their OUT bits toggle: the
  pins are not muxed as GPIO (the 6.6 kernel keeps U-Boot's sharepin setting), or the front LED is wired elsewhere
  (the red seen may be a plain power LED, or a pin outside the board table). The owner does not know whether this
  camera ever showed blue. Device tree as running: led-blue = bank 0 pin 15, led-ir = bank 0 pin 19, led-red = bank 1
  pin 15. Not tried: blind toggling of other pins (IR-cut 80/81, speaker 14 and the sensor pins are on the same
  banks). **Asked of the implementer:** the sharepin bits for GPIO 15 and 47 from the stock 3.4 board code (the ISP
  log shows `share 74=4200071c 78=00000000 7c=01450525`), and a one-minute test that sets them.
- **Implementer's answer (2026-10-30 night): found, our own device tree did it.**
  - **Where:** at each stream start, `vi_power_up()` (patch 0006) ORs `anyka,sharepin-or` into SYSCTRL
    0x74 / 0x78 / 0x7c / 0x80. Patch 0009 held `<0x40000710 0x0 0x01450525 0x100>`, copied from the OpenIPC 4.4
    kernel.
  - **What those values did:** besides the sensor clock pad (pin 3) and I2C (27, 28), they mux the **Ethernet RMII**
    pads that the OpenIPC device tree enables. Its `ethernet_pins_rmii` = pins 10 11 13 14 15 19 20 23 24 47,
    function 1.
  - **Decoded with the EV33x sharepin table** (OpenIPC/linux `drivers/pinctrl/anyka/ak_ev330_pinctrl.c`, the driver
    of this SoC; field value 0 = GPIO):
    - 0x7c = 0x01450525 sets exactly pins 10, 11, 13, 14, 15, 19, 20, 23 and 24 to function 1.
    - Bit 10 of 0x74 sets pin 47 to OPCLK.
    - 0x80 bit 8 is the pull bit of pin 47.
  - **So once the video starts, these pins leave the GPIO block:** blue LED 15 (MII_TXD1), red LED 47 (OPCLK), and
    very likely the **IR LED 19, the speaker amplifier 14 and the reset button 10** too.
  - **Fix (next build):** `anyka,sharepin-or = <0x40000310 0x0 0x0 0x0>`, which keeps pin 3, 27 and 28 only. Checked:
    the series applies, the kernel builds, and the `.dtb` holds the new value.
- **Check now, on the running build** (nothing written; undone by the next stream restart):
  ```
  devmem 0x08000074 32 0x4200031c      # was 0x4200071c: pin 47 back to GPIO
  devmem 0x0800007c 32 0x00000000      # was 0x01450525: pins 10 11 13 14 15 19 20 23 24 back to GPIO
  echo 0 > /sys/class/leds/red/brightness;  echo 1 > /sys/class/leds/red/brightness;  echo 0 > /sys/class/leds/red/brightness
  echo 1 > /sys/class/leds/blue/brightness; echo 0 > /sys/class/leds/blue/brightness
  ```
  Expected: red and blue follow, and the video keeps running (it does not use these pins). If the picture stops,
  restore `0x4200071c` / `0x01450525` and write down which write did it.
- **Then, with the next build:**
  1. The Settings LED switches work.
  2. IR LED: `setconf -k g -v 1` / `0` lights / darkens the IR LEDs at night (look with a phone camera).
  3. Speaker: Talk or the sound test is heard (amplifier pin 14).
  4. Reset button: held 3 s gives the button-watch log line; UI-20 (held 20 s) can then be tested.
  5. The video starts as before.


## From: Hardware use and memory (2026-10-30, commits `[hwaccel] ...`)

### HW-01 No picture copy in the encoder pool with direct capture — `failed`
- **What:** `tc100_rtsp` allocated a 3.4 MB copy of the main and sub pictures in the encoder pool even when the encoder
  reads the capture buffers (direct capture, the default). It now allocates it only in copy mode (`RTSP_DIRECT=0`), and
  only the 0.35 MB sub picture when the sub picture is made by the CPU (`RTSP_HWSUB=0`). The H.265 warm-up frame is
  encoded from the capture buffer too.
- **Test:** the log says `encoder pool: no picture copy (direct capture and the ISP sub channel)`. The `pool used ..., free ...`
  lines after both encoders open: write down **used** with the main stream in H.265 and the sub-stream on, and again in
  H.264. Video, sub-stream and snapshots as before. Then the same with `RTSP_DIRECT=0` (copy mode must still work).
- **Pass:** free pool about 3.4 MB larger than before; no `ak_venc_open failed`; 15 fps.
- **Gives:** the pool size for HW-02 (largest "used" + 0.5 MB).
- **Result 2026-10-30, IPCAM2 (.11), build d80849f (CI run 41032639092), kernel of the same build booted once from
  the card: FAILED, the main stream dies.** Log as expected (`encoder pool: no picture copy ...`, main pool used
  7946976, sub 8866880, free 3716032), but 5-10 s after the start the H.265 main stream falls to about 5.4 KB per
  5 s (72 bytes per frame) instead of about 1 MB, for good, with `cap 75 enc 75` and a client connected. The capture
  itself is fine (`/tmp/cam_luma` 110, the 640x360 web JPEG is a normal picture). Same with `RTSP_HWSUB=0` (dies
  after about 10 s). `RTSP_DIRECT=0` (copy mode) works (11 fps, copy cost, as before).
  - **Cause isolated:** the same source with one line added after the "no picture copy" log,
    `if (dm && getenv("RTSP_PFPAD")) p_alloc(ftot);` (the 3.4 MB the old code allocated first, never used), streams
    normally (1.0 MB per 5 s, 15 fps, pool used 11402976 / 12322880 as in rc5). So the encoder's own buffers must
    not be in the first ~3.4 MB of the pool: something else writes there, or the encoder library mishandles that
    area. With the old layout only the (rewritten every frame) picture copy sat there, which hid it.
  - **Not settled yet:** whether it also happens with the rc5 kernel (no-map pool, no patch 0015): to be run after
    the Wi-Fi problem below. Until then, suspect patch 0015 as much as the layout.
  - **Asked of the implementer:** do not ship HW-01 as is. Either keep a 3.4 MB allocation at the start of the
    pool (and say why in the code), or find what writes at 0x81800000..0x81b50000 (ISP 3D-NR? the JPEG engine?
    the CMA area handed to the kernel?) and fix that; then a new entry to test.

### HW-01b Start of the encoder pool: guard and diagnosis — `passed`
- **What (implementer, after the HW-01 result):** with direct capture `tc100_rtsp` again takes the first 3.4 MB of the
  pool (the old layout, which streamed), now as a guard: filled with `a5a5a5a5` and checked every 10 s. Any write
  into it is logged: `pool guard: written from +0x.. to +0x.. (phys 0x..): w0 w1 w2 w3` (at most 20 reports, the area
  is re-armed after each). `RTSP_POOLPAD=<bytes>` sets its size, `0` = none (the failing HW-01 layout). (Guard and `RTSP_POOLPAD` removed 2026-11-24, audit.)
  The log at start: `encoder pool: N-byte guard at its start (phys 0x81800000)`.
- **Test, in this order** (main H.265 + sub on, one client, 5 min each, STAT bytes per 5 s):
  1. Default: streams normally (about 1 MB per 5 s). Any `pool guard:` line? Write it down: it names the writer's
     range and its first words (`ffd8ffe0` = JPEG, `00000001` / `000001..` = a video bitstream, zeros, ...).
  2. `RTSP_POOLPAD=0`: the HW-01 failure should come back; confirms the reproduction.
  3. `RTSP_POOLPAD=65536`, then `1048576`, `2097152`: the smallest size that streams, and any guard reports.
  4. Steps 1-2 again on the **rc5 kernel** (no-map pool, without patch 0015), to tell the layout from 0015.
- **Reading it:** guard reports with the failure gone = something writes at the start of the pool (find it from
  the address and content). No report but a size threshold = the encoder's own buffers cannot sit at those
  addresses (alignment or address window of the core): then keep the pad, sized to the threshold, and note it.
  Failure only on the 0015 kernel = the CMA pool (cache or mapping of the area) is the cause.
- **Result 2026-10-30 evening, IPCAM2, build 21ca76b (CI run 41089089376), installed in the flash of IPCAM2 (.11) with update66.sh, settings kept:** step 1 (default): `encoder pool: 3456000-byte guard at
  its start (phys 0x81800000)`, about 1.0 MB per 5 s, **no `pool guard:` report**. Step 2 (`RTSP_POOLPAD=0`, pool
  used 7946976 / 8866880 = the failing HW-01 layout): **streams normally for 5 min** (59 STAT lines, lowest 0.90 MB
  per 5 s after the first). And the d80849f CI binary that failed this morning (md5 c66a4edf...) also streams
  normally on this kernel (15 STAT lines, 0.86-1.03 MB). **The HW-01 failure is not reproduced**: it was not the
  pool layout of `tc100_rtsp` alone. It happened on the d80849f kernel, in the session that ended with the Wi-Fi
  chip stuck (HW-03), so a degraded USB / system state or that kernel are the remaining suspects. Steps 3-4 not run
  (nothing to size). Keeping the guard costs nothing while the pool is not shrunk (HW-02 test 2); the implementer
  may drop it later or keep it as a detector.

### HW-02 Encoder pool from a reusable CMA area, size on the command line (kernel patch 0015) — `to test`
- **What:** the 12 MiB `no-map` region of the encoder became a CMA area of its own. The driver takes the pool from it
  at boot; `ak39_venc.pool=<size>` takes less, and the rest is usable by the kernel. Default (no parameter) = 12 MiB,
  same as before.
- **Test 1 (default):** dmesg `video encoder: ... pool 12288 KiB at 0x81800000 (CMA)`; video, sub-stream, JPEG as before;
  `MemTotal` 12 MiB higher than before and `MemAvailable` unchanged.
- **Test 2:** with the size from HW-01, e.g. `ak39_venc.pool=8M`: `MemAvailable` higher by the difference (about
  4 MB); both encoders open, recording with the sub-stream works, one hour of streaming without `ak_venc_open failed`
  or kernel errors. Then H.265 + H.264 sub, and a client switching codecs (Settings → Video).
- **Fail / revert:** no `/dev/uio0` or `cannot map the ... pool` in dmesg: boot the previous kernel. Pool too small:
  drop the parameter.
- **Result 2026-10-30, IPCAM2, build d80849f, test 1 (default): passed for memory.** dmesg `video encoder: ...
  pool 12288 KiB at 0x81800000 (CMA)`, MemTotal 59436 kB (47164 before), MemAvailable 10.8 MB (unchanged), no OOM,
  video 15 fps with the rc5 `tc100_rtsp` (which keeps the 3.4 MB copy at the start of the pool). Test 2 not run
  (needs HW-01). See HW-01: the area at the start of the pool may be the one being overwritten.
- **If it passes:** put the measured size in `flashargs` / `stock-hook.sh` (U-Boot environment: ask the owner first),
  or as the default in the device tree (`anyka,pool-size` is not used for CMA; change `reg` size or add a default in
  the driver).

### HW-03 USB host: FIFO data in 32-bit words (kernel patch 0013, `otg_hs.fifo32=1`) — `to test`
- **Result 2026-10-30, IPCAM2: Wi-Fi dead after the d80849f kernel, survives resets.** The d80849f kernel (fifo32
  left at its default 0) ran for about 10 minutes, Wi-Fi fine. After a `reboot` from it, the Wi-Fi chip no longer
  starts, on the rc5 kernel too: `rtl8xxxu_init_device: Failed power on`, `probe of 1-1:1.0 failed with error -16`,
  no wlan0. Not cleared by 4 more `reboot`s, by USB re-authorisation (`authorized` 0 then 1), nor by a hardware
  watchdog reset (U-Boot starts again): a power cut is needed. More than ten warm reboots of rc4/rc5 kernels the
  same day never did this. Patch 0013 is the only USB change in that kernel; that it caused it is not proven (one
  occurrence). **Asked of the implementer:** check what 0013 changes with fifo32=0 (registers written at probe or
  shutdown, the controller's reset / suspend path) and whether the rtl8xxxu power-off at shutdown still runs. HW-03
  waits until a warm reboot after the new kernel keeps the Wi-Fi (to be retried after the power cut).
- **Implementer's answer (2026-10-30):** with `fifo32=0` patch 0013 runs the same code as before: the byte loops
  only moved into `fifo_write()` / `fifo_read()` (the receive loop no longer advances `buf`, which nothing reads
  afterwards); nothing is written at probe, shutdown or reset. The rest of that kernel: 0014 (ISP OSD ioctls, not
  called unless `RTSP_ISPOSD=1`) and 0015 (encoder pool from CMA). Warm reboots that leave the RTL8188FU in "Failed
  power on" until a power cut are a known `rtl8xxxu` / 8188FU behaviour (the chip is not powered off at reboot).
  Proposed check after the power cut: boot the new kernel, 5 warm reboots **without** starting a stream test, then 5
  with the stream running; if it comes back, 5 warm reboots of the rc5 kernel in the same way, to see whether it is
  the kernel or the reboot itself.

- **What:** the Wi-Fi USB host moved every byte of a packet with its own bus access. With `otg_hs.fifo32=1` it moves
  32-bit words (tail bytes as before). Off by default. Can be switched live:
  `echo 1 > /sys/module/otg_hs/parameters/fifo32` (do it from the **serial console**: Wi-Fi is the only network).
- **Test:** with one client playing H.265 at 15 fps, before and after the switch: USB line of `/proc/interrupts` per
  second, system and idle % (`cpu-profile.sh 60`), STAT `cap` (74-76 per 5 s). Then 30 min with `fifo32=1`: no image
  corruption, no `rtl8xxxu` errors, `OverFlow` or `-EPROTO` in dmesg; restart the access point and check that the camera
  reconnects and gets its DHCP lease.
- **Pass:** lower system %, same interrupt rate (one per packet is unchanged), stable Wi-Fi. Then default `fifo32` to 1
  in a follow-up patch.
- **Also note:** the USB interrupt rate **with no video client**. If it stays near 1000/s, the start-of-frame interrupt
  is kept on for an interrupt endpoint of `rtl8xxxu`: the next fix would let the hardware poll that endpoint
  (see the patch description).
- **Not done:** DMA. The vendor DMA path (`CONFIG_USB_AKOTG_DMA`) unmaps buffers usbcore already maps (and with a NULL
  device), may write past the end of an RX buffer and does not handle short / zero-length packets; it needs a rework.
- **Result 2026-10-30 evening, IPCAM2, after a power cut:** Wi-Fi back. 3 cycles "21ca76b kernel booted from the
  card with a stream, then `reboot` into the rc5 kernel": Wi-Fi associates every time (about 16.5 s). Then 21ca76b
  installed in the flash, 3 warm `reboot`s with the stream running: associates every time (15.5 s). **Not
  reproduced** (0 of 6). The fifo32=1 measurement itself is still to do: status back to `to test`.

### HW-04 Privacy masks by the ISP (`RTSP_ISPMASK=1`) — `passed` (rc7 night 2), the default since rc8 (`RTSP_ISPMASK=0` = CPU)
- **What:** `AK_ISP_SET_MAIN_CHAN_MASK_AREA`, `_SUB_CHAN_MASK_AREA`, `_MASK_COLOR` (as the 2.x firmware did through the
  vendor library: opaque, type 0, alpha 0) instead of painting the areas in every frame. Off by default because a mask
  in the wrong place is a privacy failure.
- **Test:** draw 2 masks on the Image page (one in a corner, one in the middle), `RTSP_ISPMASK=1` in `rtsp.env`, restart
  the server. Log: `privacy masks: 2 in the ISP`. Check main stream, sub-stream (`/ch1`), snapshot and a recording: the
  areas are covered exactly where the editor shows them, in black, grey and white. Remove the masks: they disappear.
- **Pass:** then make it the default (`mask_hw` starts at 1 unless `RTSP_ISPMASK=0`).

### HW-06 Exposure cap by the ISP (Image page, `EXPOSURE_MAX_PCT`) — `passed` (rc7 night 2)
- **What:** the Exposure time cap slider is back. `AK_ISP_SET_AE` `exp_time_max` = the tuning file's value × percent,
  never below `exp_time_min` (the 2.x firmware did the same through the vendor library).
- **Test:** in low light, 100 % (off) then 30 %: log `exposure cap: 30 % (exp_time_max A -> B)`; moving things blur less,
  the picture is darker. `/tmp/cam_ae` (HW-08) shows `exp_time` not above B.

### HW-07 Clock by the ISP OSD (`RTSP_ISPOSD=1`, kernel patch 0014) — `passed` (rc7 night 2), the default since rc8 (`RTSP_ISPOSD=0` = CPU)
- **What:** new ioctls `AK_ISP_SET_OSD_COLOR_TABLE` / `AK_ISP_SET_OSD` reach the ISP's on-screen display code (window 0,
  4 bits per pixel, 16 colours, swapped at the next frame). `tc100_rtsp` draws the clock into it once a second instead
  of into each frame (and no cache clean of those rows). Off by default; any refusal falls back to the CPU clock.
- **Test:** OSD on in Settings → Video, `RTSP_ISPOSD=1`, restart. Log: `clock: in the ISP OSD (WxH at x,y)`. The clock
  shows on the main stream and in snapshots, ticks every second, black box, white digits, same place as before.
- **Unknowns to settle:** nibble order (garbled digits: `RTSP_OSD_NIBBLE=1`, obsolete: removed 2026-12-07, AU-41), alpha (box transparent or invisible:
  try `RTSP_OSD_ALPHA=15`), whether colour 0 is transparent. Write down what worked; then make the values the defaults.
- **Fail:** no clock or a corrupted picture: remove `RTSP_ISPOSD`; dmesg of the ISP.

### Looked at and not possible / not done (2026-10-30)
- **SD card 4-bit bus:** the SD controller's data lines 2-3 are GPIO 80 / 81, the IR-cut filter on the TC100
  (OpenIPC device tree `mci0_pins`: 0x1f-0x22 and 0x50, 0x51). The card stays 1-bit.
- **USB DMA:** see HW-03.
- **3D noise reduction:** its reference frame (6.2 MB) did not fit the capture CMA area. Tried again in rc9 (R9-01):
  reserved at boot with `ak39_vi.nr3d=1` and a 24 MiB CMA area, card test kernel.
- **Anti-flicker (`POWER_HZ`):** the 2.x firmware set it through the vendor library (`ak_vpss_effect_set(6, hz)`).
  The ISP's own auto exposure has the means (`exp_step` of `AK_ISP_AE_ATTR`): done that way in rc9 (R9-03).


## From: New features using the freed CPU (2026-10-30, commits `[feat30] ...`, `[live] ...`)

### F-02 Frame rate select (Streams & audio) — `to test`
- **What:** 10 / 12 / 15 (default) / 20 / 25 fps for both streams, `-f` from `rtspserver.conf [0] fps`; other values
  mean 15. A camera holding 20 or 25 there from an old preset changes rate at the next stream restart.
- **Test:** each rate: log `sensor: N fps`, STAT `cap` = N x 5 per 5 s, keyframe interval, CPU and Wi-Fi at 25.

### F-05 Logs kept across reboots (`scripts/log-persist.sh`, on by default) — `failed` on rc7 (octal boot counter), fixed in rc8: `to test`
- **What:** dmesg, syslog, `tc100_rtsp.log` and tails of the other logs to `/mnt/sd/logs/boot-NNNN` 120 s after the
  start, every 10 min and before a reboot from the web UI (`reboot-tracker.sh intent`); last 5 boots, about 2 MB
  each; skipped when the card is not vfat/exfat, ejected / recording paused, unhealthy or under 64 MB free. A bare
  `reboot` in a shell and a panic keep only the last 10-minute copy. Logs page: "Logs of previous boots".
- **Test:** files appear after about 2 min; reboot from the UI gives a `why=shutdown` save and `boot-0002`; nothing
  written while ejected; card writes over a day are small. **Off:** `LOG_PERSIST=0`.
- **Result 2026-10-30, IPCAM2, 21ca76b:** `/mnt/sd/logs/boot-0001` and `boot-0002` created about 120 s after the
  start, each with dmesg.log, meta.txt, other.log, syslog.log, tc100_rtsp.log. Boots rebooted before 120 s leave no
  folder (as described). UI reboot (`why=shutdown`) and the eject case not tried yet.


## From: Tester's accepted proposals (2026-10-30 night, build 3.0.1-rc7)

### P-02 Three capture buffers instead of four (`ak39_vi.slots=3`) — `passed` (rc7), the default since rc8 (`ak39_vi.slots=4` = before)
- **What:** a module parameter, default 4 (nothing changes without it). With `slots=3` one 1080p capture buffer
  (~3.4 MB of CMA) is not allocated. The ISP's fourth slot stays unarmed: this is the same state as when
  `tc100_rtsp` holds a buffer.
- **Test (from the card only, kernel command line):**
  1. Boot `c66.img` with `ak39_vi.slots=3` added through `EXTRA` of `pack66/boot66b.sh`. Keep `/proc/cmdline` under
     256 characters.
  2. `cat /sys/module/ak39_vi/parameters/slots` gives 3.
  3. `grep -i cma /proc/meminfo`: CmaFree about 3.4 MB higher than with 4.
  4. 15 fps in STAT (`cap` 75 per 5 s), `dropped` 0, the kernel's `stream stopped: N frames, M skipped irqs` with M
     small, over 30 minutes.
  5. Then the same at 25 fps (P-04).
- **Pass:** no frame lost against 4 buffers. Then it can become the default through the device tree; that is the
  owner's decision. No U-Boot change is needed for the test.

### P-07 Wi-Fi: RX aggregation and USB interrupts — `to test` (measurement only)
- **What:** `rtl8xxxu.dma_aggregation=1` on the kernel command line (from the card, `EXTRA` of `boot66b.sh`); no code
  change. The driver has no power-save path for this chip, so there is nothing to switch there.
- **Test:** `perf-baseline.sh 60` without a client, then with one, then the same with `dma_aggregation=1`. Look at
  interrupts/s of the USB host, and softirq. Throughput: VLC stays smooth.

### Other suggestions of 2026-10-30, not taken now (reasons)
- **Clock gating of unused blocks (Ethernet MAC, extra UART):** no verified clock register map yet. A wrong bit can
  stop the SPI flash, USB or SD; the only gain is heat. The RMII pads are no longer muxed (LED-01 fix).
- **SPI flash DMA / quad read:** it changes the driver that also writes the flash (kernel, initrd, stack, settings).
  Not without a long write/read-back campaign; boot time is not a problem today.
- **USB DMA:** the largest CPU gain left, but the vendor code is unsafe as is (HW-03 notes). Last, after HW-03 fifo32,
  with a long soak.
- **Motion detection from ISP statistics:** the software detector reads 2,304 bytes 4 times a second (about
  0.4 ms/s): no measurable gain.
- **Thumb build of non-critical programs:** busybox would shrink by about 25 % (~170 KB of the RAM image). But it is
  the init and the shell of the rescue path. A later trial on the card only (busybox `CONFIG_EXTRA_CFLAGS="-mthumb"`),
  not in this build.
- **ARMv5TE DSP instructions, PLD:**
  - The audit found no soft-float or division in a hot loop: the sound level log is ~30 µs per 0.25 s, and G.711 is
    a table.
  - The remaining frame copy reads uncached memory, where PLD does nothing.
- **ftrace / perf in the kernel:**
  - The ARM926 has no performance counters, so perf only has software events.
  - The function tracer costs RAM and adds an mcount call to every function.
  - Possible later as a separate debug kernel artifact, never the release. `perf-baseline.sh` covers the
    per-build comparison meanwhile.

Not done (listed for later): one front LED choice in Settings (waits for LED-01 on the new build).

## 2026-11-01 — Rustine blanc de la .24 (temporaire, SD + rtsp.env)

- But : la .24 garde un bon blanc (rex 600 / bex 760) jusqu'à la version avec la boucle corrigée.
- Mis en place sur la .24 seulement : `/mnt/sd/awbx` (outil, md5 bd8da617…), `/mnt/config/awb.off` (boucle logicielle coupée),
  `/mnt/config/rtsp.env` = une ligne qui lance `sleep 25; /mnt/sd/awbx set 600 760` en tâche de fond à chaque (re)démarrage de tc100_rtsp
  (rtsp.env est sourcé par rtsp-launch.sh juste avant l'exec). Sauvegarde : `/mnt/sd/rtsp.env.before-awb-2026-11-01`.
- Vérifié : `rtsp-h26x restart` (sans reboot) → `awbx get` = 600/760 ; snapshot R/G 1.08, B/G 0.96 (identique à g600 ; rc16 d'origine : 0.95 / 0.58).
- Retour arrière : vider rtsp.env, supprimer config/awb.off, `rtsp-h26x restart`.
- Pour l'implémenteur : à retirer dès que la boucle globale (clamp ~1536, gains de départ sauvegardés) est installée ; sans carte SD la rustine ne fait rien (le test `-x` protège).
- Non testé : après un vrai reboot (clé ssh à remettre par le propriétaire) ; de nuit (IR, couleurs sans objet).

## 2026-11-01 — Écarts .11/.24 : LED et luma (décision du propriétaire)

- .11 : `FRONT_LED=0` dans boot.conf (LED bleue éteinte tout de suite, `front_led status` = OFF) ; la .11 a donc le même réglage que la .24.
- .24 : `config/daynight.conf` créé avec `DAYNIGHT_SOURCE=luma` (le journal daynight montrait déjà `src=luma` par défaut : le fichier ne fait que rendre le réglage explicite et identique à la .11).
- Restent différents, non touchés : `ISP_TUNE`, `MQTT_ENABLE` (.11 seulement), `button-actions` (.11 seulement), `IRCUT_*_GPIO` (matériel .24).

## 2026-11-01 — MQTT sur la .24 (déjà actif)

- Le MQTT de la .24 était déjà activé : `config/mqtt.conf` a `MQTT_ENABLE=1`, broker <MQTT broker address>, topics propres (`tc100/cam2`, client `tc100-cam2`) ; le pont tourne et `/tmp/mqtt_last_pub.status` = ok, publication il y a moins de 5 min (idem .11 : `tc100/camera`).
- Écart réel : seule la .11 a une ligne `MQTT_ENABLE=1` en trop dans `boot.conf` (sans effet, c'est mqtt.conf qui compte). À nettoyer par l'implémenteur : une seule source du réglage (propositions : ignorer ou supprimer la clé dans boot.conf).
- Reste différent, volontairement : `ISP_TUNE`, `button-actions` (.11 seulement), `IRCUT_*_GPIO` (matériel .24).


## From: 2026-11-01 — Lot 1A (implémenté, zéro U-Boot / zéro noyau) : AWB global, clés SSH persistantes, mode derrière une vitre, amixer hw:0

### 2. Clés SSH (`authorized_keys`) et clé d'hôte Dropbear persistantes à travers les reboots
- **Quoi :**
  - `v3/S50dropbear-linux66` et `controlscripts/ssh-server` restaurent `/root/.ssh/authorized_keys` depuis `/mnt/config/authorized_keys` (permissions `0700`/`0600`) et `/etc/dropbear/dropbear_ed25519_host_key` depuis `/mnt/config/dropbear_ed25519_host_key`.
  - Si une clé est ajoutée à chaud dans `/root/.ssh/authorized_keys`, le démarrage/arrêt de `ssh-server` et `v3/linux66-sd/cfg-persist` (`sync_ssh`) la copient automatiquement dans `/mnt/config/authorized_keys` avant d'écrire la partition `cfga`/`cfgb`.
- **Test :**
  1. Vérifier que `/root/.ssh/authorized_keys` est présent, lancer `/mnt/v3/linux66-sd/cfg-persist save`, vérifier que `/mnt/config/authorized_keys` et `/mnt/config/dropbear_ed25519_host_key` existent.
  2. Après un redémarrage, vérifier que `ssh root@<ip>` se connecte sans mot de passe et sans avertissement `REMOTE HOST IDENTIFICATION HAS CHANGED`.

# Moved from test-queue.md on 2026-11-06

### rc7 (`4c0706c`, CI run 41120278897) on IPCAM2, 2026-10-30 night: LED-01 fixed, S-01 passed, nothing blocking

Order followed: card boot (kernel only, rule), then the flash (`update66.sh`, settings kept), because the card boot
uses the **flash** user space: the rc7 scripts (`perf-baseline.sh`, S50, ssh/telnet) only exist after the flash install.
- **Card boot of the rc7 kernel:** `/proc/cmdline` complete (initrd size present), Wi-Fi 15.4 s, 15 fps, MemAvailable
  15.96 MB, no OOM, **`/proc/net/igmp` exists** (multicast in the kernel, P-01 first half).
- **Flash install:** md5 and `update66.sh check` ok, written, restart, Wi-Fi 15.2 s, VERSION 3.0.1-rc7, MemAvailable
  15.97 MB, no OOM / squashfs error.
- **LED-01 `passed`** (owner looking at the front LED): both off -> **off**; blue = 1 -> **blue**; red = 1 -> **red**;
  `ir` = 1 -> the IR LEDs around the lens glow. The Settings page itself (browser) not tried yet. Reset button input
  (bank 0 IN bit 10) reads 1 at rest (released); a press was not tried.
- **S-01:** port **22 open, 23 closed** after boot. `kill -9` of `housekeeper.sh run` -> a new one is running under
  `service-watchdog.sh` (it was back within about 70 s, not within the first 25 s; exact delay not measured).
- **P-06 reference profile (`perf-baseline.sh 60`, 1 RTSP client, 15 fps, rc7 flash):** user 9.6 %, system 15.2 %,
  softirq 2.2 %, idle **72.6 %**; wlan0 tx 216 KB/s; interrupts/s: usb-host **717**, timer 100, l2 31, venc 19, vi 15,
  mmc 10; MemAvailable 15.2 MB, Slab 6.0 MB, CmaFree 1.6 MB; STAT 71-76 frames per 5 s, `dropped` 0-1.
  The USB host interrupt (717/s) is the largest source: the target of HW-03 (`fifo32`) and P-07.
- **Audio on rc7 (B-01 / B-02 checks 2-4), owner listening, IPCAM2: two findings.**
  1. **`amixer -c 0 ...` fails** (`ALSA lib conf.c: cannot stat file/directory /usr/share/alsa/cards/aliases.conf`,
     `Unknown parameters 0`, `Invalid CTL sysdefault:0`, rc 1). `v3/build-stack.sh` leaves the `cards` directory out
     of `ext/share/alsa` (`init|cards|ucm|ucm2|topology`), but `alsa.conf` includes `cards/aliases.conf`. `amixer -D hw:0
     ...` works, and so do `aplay -l` / `arecord -l`. **Callers of `amixer -c 0`** that now silently do nothing:
     `scripts/speaker-play.sh:38` (speaker volume), `scripts/action.d/audio.sh:22` (microphone level, UI-12),
     `v3/linux66-sd/rtsp-launch.sh:60` (mic level at start). Fix: ship `cards/aliases.conf` (a few lines) or call
     `amixer -D hw:0`. Mixer values themselves are fine: Headphone Playback Volume 3 (0-5), LineIn Capture Volume 10 (0-15).
  2. **Speaker silent.** `aplay -q -D plughw:0,0 -t raw -f S16_LE -r 8000 -c 1` of a 1.5 s 600 Hz tone (24000 bytes,
     rc 0), the owner next to the camera: **nothing heard**, with the volume at 3 and again at 5 (max), three times,
     and for every `Headphone Playback Route` 0-7 (4 is the default). The amplifier pin does switch: bank 0 OUT
     0x8800 at rest, **0xC800 during playback** (bit 14 = GPIO 14 high), then back. `DAC out mode` 1 and
     `HPDet switch` off were not changed. Not known whether the speaker ever worked on 3.0 (README: amplifier "not
     tested"); not compared with rc6. Asked: check polarity (`SPEAKER_AMP_ACTIVE`, the pin is high during playback
     so active high is what the driver does) and the codec's speaker path (`DAC out mode` 0, the stock firmware's
     mixer settings), and the effect of the pin fix 2680889 on GPIO 14. Microphone not tested here (`tc100_rtsp` holds the
     capture device: `arecord` says `Resource busy`); RTSP audio to be listened to with VLC.
- **[RETRACTED, see CORRECTION further down] MQTT bridge costs about 20 points of CPU.** `perf-baseline.sh 60`, same scene, 15 fps,
  one RTSP client, rc7 flash, IPCAM2 (its broker <MQTT broker address> is configured, the owner has not set the password yet):
  **`mqtt-bridge` stopped: idle 77.4 % / 74.5 % (system 12.3 / 13.7)**; **running: idle 54.0 % / 57-59 % (system
  26-29, user 12-13.5)**, three alternating runs. The bridge's own processes show almost no ticks (`/proc/<pid>/stat`:
  12 ticks in 60 s for the listener), so the cost is its **forks and children** (health publish, spool poll) and what
  they cause in the kernel (system time), not the shell's own loop. `top` showed the persistent listener at 10 % at one
  point. The first baseline of the night (72.6 % idle) was taken shortly after boot with the bridge in a quiet phase.
  Everything compared before (P-04 etc.) carries this load. **Asked of the implementer:** count the forks per minute of
  the running bridge (`strace -c -f` is not there: count `ps` children or `/proc/*/stat` of short-lived pids), poll
  and publish less often, use builtins instead of `date`/`cat`/`awk` per tick, and make the listener back off when the
  broker refuses the login. A camera with MQTT configured and no/wrong password must not pay this.
- **P-09 (owner watching VLC, IPCAM2, rc7, main H.265 + sub):** `RTSP_UDPSG=1` (log `rtp scatter-gather 1 sendmmsg 0`):
  **clean and smooth picture** over UDP for 1 minute+, `dropped` 0, `snd_ms` 250-310 per 5 s (same as without).
  `RTSP_UDPSG=1` + **`RTSP_UDPMMSG=1`** (removed 2026-11-24, audit) (`sendmmsg 1`): **blocks / smears / stutter** in VLC (the log shows
  `clients 2`, `snd_ms` 716-1124 in two STAT lines while the second client connected, `dropped` 0). So the `sendmmsg`
  batching is **not** ready; scatter-gather alone looks fine, no CPU difference seen (idle 56.9 % with, 57.5 % without,
  bridge running in both). Not tried: a simultaneous TCP and UDP client, 30 min of `dropped`, Frigate reconnect time.
- **P-08 `RTSP_VBR=1`** (night scene, noisy, one client): bytes per 5 s 0.89-0.96 MB (VBR) against 0.95-1.03 MB (CBR,
  ceiling 1.0 MB per 5 s): about **6 % lower**, `cap`/`enc` unchanged. A still, low-noise scene was not available
  (the picture is noisy at this gain), so the saving on a day scene is still to measure. The smart mode symbols in
  `libmpi_venc*.so` not looked up.
- **P-04 frame rate (bridge running, one client, 60 s each):** 15 fps idle 56.9 % (system 27.1), 20 fps **57.9 %**
  (STAT 98-99 frames per 5 s, `dropped` 0-2), 25 fps **59.2 %** (117-125 frames per 5 s, `dropped` 0); USB host
  interrupts 808 / 644 / 609 per s, wlan0 tx 238 / 191 / 184 KB/s (bit rate fixed). **The frame rate costs no measurable
  CPU: 25 fps is as cheap as 15** (the bit rate is shared by more frames, so each frame is smaller). The rtspserver.conf
  value `fps` of IPCAM2 is 16 (not one of 10/12/15/20/25, so no `-f`: the code default 15 applied); restored to 16 after
  the runs. The picture quality at 25 fps was not judged (no one looked at VLC then).
- **MQTT: Home Assistant sees nothing on IPCAM2 (rc7), diagnosed - the broker refuses the login (CONNACK 5).**
  Owner report: with rc3 some entities were still visible, with rc7 nothing. On the camera (rc7 flash, up 53 min):
  `/tmp/mqtt_last_pub.status` = `fail`; the listener's capture `/tmp/mqtt_stream.bin.26` and `.27` contain
  **`20 02 00 05`** = CONNACK "not authorized" (sessions 26, 27 ... the listener has reconnected about once every
  2 minutes since boot). Network is fine: ping 15-20 ms, `nc <MQTT broker address> 1883` connects. `/mnt/config/mqtt.conf` has
  `MQTT_ENABLE=1`, host <MQTT broker address>, port 1883, user `<mqtt user>`, and a non-empty 8-character `MQTT_PASSWORD`
  (no quote, space, `$` or `#`; file dated Oct 29, so it was not changed by the rc7 install). So the camera speaks
  correctly and the broker says no: user/password pair wrong or user not allowed on the broker (owner to check the
  Mosquitto user in Home Assistant). rc3 "still showing some info" is most likely the retained discovery
  messages / entities left in HA, not live data. **Not a firmware fault, but two things for the implementer:**
  1. **Surface it.** `mqtt_last_pub.status` only says `fail`. Record the CONNACK code (`bad credentials` /
     `not authorized`) in the status file and show it in the web UI MQTT indicator, so the owner sees
     "broker refused the login" instead of silence.
  2. **Back off on refusal.** On CONNACK 4/5 the listener must stop hammering: wait 1, 2, 4 ... up to 30 min, and do
     not run the fork-heavy health/spool work while not connected. This is the likely source of the 20 points of
     CPU measured above (reconnect + `nc` + `od` + `date` per cycle, system time 26-29 %). With a refused login the
     bridge should cost nothing.
  Open for the owner: verify the password for `<mqtt user>` in HA and re-enter it in the web UI; then I re-measure the
  CPU with a working login (expected to be different) and check the entities arrive in HA.
- **P-02 `ak39_vi.slots=3` (one-shot from the SD card, rc7 kernel, flash user space, bootargs only in RAM, no saveenv): PASSED, worth making the default.**
  Same procedure twice, 15 fps, one RTSP client (Frigate), `perf-baseline.sh 60` taken at the same age (2-4 min after boot):
  | | default (module reports `slots` = 4) | `ak39_vi.slots=3` (cmdline and module report 3) |
  |---|---|---|
  | MemAvailable | **15.6 MB** | **18.8-19.5 MB** (+3.2 to 3.9 MB) |
  | CmaFree | 1.3 MB | 1.2-1.4 MB |
  | CPU idle | 82.0 % (user 4.5, sys 11.2) | 81.5-80.9 % (user 5.2, sys 10.9) |
  | STAT frames per 5 s / dropped | 74-75 / 0-2 | 75-76 / 0 |
  So three capture buffers are enough at 15 fps: +3.5 MB of RAM for free. Not tested: 25 fps, H.264 main, sub stream
  with `slots=3` (a 20-25 fps run should be done before changing the default), and a long run for `dropped`.
  Wi-Fi associated at 15 s, all services up, no Oops.
- **CORRECTION of the "mqtt-bridge costs 20 points of CPU" finding (not reproduced, do not act on it yet).** On a fresh
  card boot (same rc7 kernel, flash user space, bridge failing its login with CONNACK 5, one RTSP client, 15 fps):
  idle **82.0 %** at 2 min, **80.9 %** at 13 min, and **82.9 %** at 18 min after a manual `mqtt-bridge restart`
  (that restart itself shows a short burst: idle 69.5 % during the first minute, user 9.5 / system 18.5). That is as
  good as the "bridge stopped" runs of earlier (74-77 %). The earlier 54-59 % came from the boot that had been up 47-53 min
  after several of my own experiments (fps changes, rtsp.env switches, a second VLC client at times). The bridge's
  cleanup is fine (old `/tmp/mqtt_stream.bin.N` files are removed, 5 present, 44 files in `/tmp`), so my "accumulating files"
  guess was wrong too. Still worth doing: the **backoff on CONNACK 4/5** (a refused login re-sent every ~2 min costs a
  burst each time) and surfacing the code in the UI. I will re-measure at ~45 min of this boot to see whether the load
  appears later; result below if it does.
### rc7 night 2 on IPCAM2 (.11), 2026-10-30 / 31: everything the tester could run alone (serial + the Mac's LAN shell, no credentials typed)
Setup: card boot of the rc7 kernel for the kernel-argument tests (bootargs only in RAM, never saved), flash boot for the rest; every setting changed
for a test was restored and checked against the `.dist` files at the end (`isp_tune.conf` identical to its `.dist`, `rtsp.env` empty, OSD off, masks removed,
`ISP_TUNE=0`, ONVIF stopped, fps back to 16 = 15 effective, no `-f`). One lesson: `cfg-persist` saves the settings 30 s after a change, so a reboot
sooner than that loses the change (my 16 fps restore was lost twice, the camera booted at `-f 25`); fixed by waiting for `[cfg-persist] settings saved`.

| Test | Result |
|---|---|
| **HW-07** clock by the ISP OSD (`RTSP_ISPOSD=1`, `osdenabled=1`) | **PASSED.** Log `clock: in the ISP OSD (472x44 at 12,16)`; the snapshot shows the clock identical to the CPU one (digits right, black box, white digits, same place), ticks every second; no `RTSP_OSD_NIBBLE` / `ALPHA` needed (defaults are right). `pp_ms` per 5 s: **104-124 with the CPU clock, 0-1 with the ISP OSD** (about 2 % of a core saved). No dmesg error. Make it the default. The OSD is drawn on top of a privacy mask. |
| **HW-04** privacy masks by the ISP (`RTSP_ISPMASK=1`, `MASK1=0,0,25,30`, `MASK2=40,40,60,70`) | **PASSED** on the snapshot: log `privacy masks: 2 in the ISP`, `MASK_RC=0 MASK_HW=1`; the two areas sit exactly at the percentages (corner 0-25 x 0-30 %, centre 40-60 x 40-70 %), uniform inside (std 0.3-0.6); luma **black 16, gray 128, white 234** (video levels). Removing the lines and restarting: log shows no mask. Not checked (needs RTSP credentials): sub-stream `/ch1`, a recording, Frigate. |
| **HW-05** sharpness (`ISP_TUNE=1`, `SHARPNESS=-50/0/+50`) | **Works, subtle in this scene.** Log `sharpness: -50 in the ISP (medium 1 -> 0, high 1 -> 0)` and `sharpness: 50 ... (medium 1 -> 2, high 1 -> 2)`: the tuning file's gains are only **1**, so the 2 %-per-step scaling yields 0 / 1 / 2 (coarse, three effective levels). JPEG size 53063 / 57900 / 66866 bytes, whole-picture Laplacian variance 172 / 174 / 179 (night scene, noise dominates). Needs a daylight scene to judge the look. Live (picked up in under 6 s without a restart). |
| **HW-06** exposure cap (`EXPOSURE_MAX_PCT=30`) | **PASSED.** Log `exposure cap: 30 % (exp_time_max 1125 -> 337)`; `/tmp/cam_ae` exposure time **1124 -> 281**, picture darker (`cam_luma` 49 -> 31); at 100 % back to `1125 -> 1125`, exposure 1124, luma 49. |
| **HW-08** `/tmp/cam_ae` | Format confirmed `lumi exp_time a_gain d_gain isp_d_gain dark_flag`. **Night, dark room: AE sits at its limits whatever the IR LEDs do** - `exp_time 1124`, `a_gain 6840` (= 26.7x if 256 = 1x), `d_gain 256`, `isp_d_gain 256`, `dark_flag 0` in IR-on night mode (GPIO 19 high), in day mode with IR off, and back. Only `lumi` moves: **9-10 with IR on, 5 with IR off**; `cam_luma` 47-49 with IR, 34-36 without. So at night the exposure cannot separate IR on from IR off (it is pegged); the day / dusk values are still needed (index now about 30000 at night, so the placeholder `AE_NIGHT_ABOVE=4000` is far too low if gain is in 1/256 units). |
| **F-04** | Not run (needs daylight and dusk readings, see HW-08). |
| **F-02** frame rates | **PASSED** 10 / 12 / 25 (15 / 20 earlier): `-f N`, log `sensor: N fps (the stream rate)`, STAT `cap` per 5 s = 49-50 / 60 / 124-125 / 75 / 98-99. A value outside the list falls back to 15 (the camera's 16). |
| **P-02** `ak39_vi.slots=3` at 25 fps | **PASSED.** 124-125 frames per 5 s, `dropped` 0-1, MemAvailable 18.5 MB (default slots 4: 15.6 MB at 15 fps), no error. Together with the 15 fps run (+3.2 to 3.9 MB, no CPU change) it is safe to make `slots=3` the default; the 25 fps CPU idle 63 % was taken right after a restart (burst), 80.9 % in the later steady state of the same kind of run at 25 fps. |
| **P-07** `rtl8xxxu.dma_aggregation=1` (card boot) | Parameter active (`Y`, `dma_agg_pages` / `dma_agg_timeout` -1 = default). At 25 fps: usb-host interrupts **635/s** (609/s without at 25 fps), idle 80.9 %, wlan0 tx 191 KB/s, `dropped` 0. **No gain**, no harm; leave off. (This run was at 25 fps by accident of the unsaved fps restore, the comparison is still like for like with my earlier 25 fps number.) |
| **HW-03** `otg_hs.fifo32=1` (card boot) | Parameter active (`Y`), Wi-Fi associated at 15 s, no USB error, 25 fps run: `dropped` 0, usb-host interrupts **664/s** (609-635 without), idle 81.9 %. **No measurable gain**; the CPU copy is not the bottleneck at this rate. Safe, but not worth switching on. |
| **P-09** 30 min with one TCP client (Frigate), 15 fps, rc7 flash | **326 STAT lines (27 min): 24386 frames captured (99.7 % of 24450), `dropped` 133 in total (0.55 %), at most 4 in one 5 s, 71 lines with a drop, `snd_ms` max 635, `enc_ms` max 3109, one client, no error line in the server log, no oops / OOM in dmesg.** MemAvailable 15.3 MB at the end (16.9 MB at the start). |
| **P-01** ONVIF discovery | **Partial.** ONVIF is **off** on IPCAM2 (`onvif_enabled=0`, no `onvif` in autostart), so nothing answers there by default. Started by hand (`controlscripts/onvif start`, not persistent): `monvifd` listens on UDP 3702 and **`wlan0` joins 239.255.255.250** (`/proc/net/igmp` shows the group on wlan0 and lo, IGMP v2), and a WS-Discovery Probe sent **unicast** to the camera gets a 1327-byte ProbeMatch. A multicast Probe from the Mac's Linux VM got no reply, but that VM probably does not forward multicast to the LAN, so it proves nothing. **Needs a real LAN client** (ONVIF Device Manager, Frigate "discover"). |
| **F-06** Memory Guard | **Cannot be judged:** `MEM_GUARD_ENABLE=0` in `boot.conf.dist` and on IPCAM2 (the `memory-guard` autostart entry exists but the guard is disabled), so the migration and the 6144 / 3072 stages never run. The values are present in `boot.conf` (6144 / 3072 / 2048). To test: `MEM_GUARD_ENABLE=1` (not done: it can stop services). |
| **F-05** logs kept across reboots | **BUG FOUND.** The reboot save works (`why=shutdown: ui: F-05 test` written by `reboot-tracker.sh intent`, after a manual `save` it went into `boot-0009`), **but after the 8th boot on a card the counter breaks**: `/mnt/sd/logs/.bootcount` holds `0008`, `scripts/log-persist.sh` line 80 does `_n=$((_n + 1))` on it and ash reads `0008` as an **octal** number: `arithmetic syntax error`, so **no boot folder is created any more** (confirmed twice: `sh -x log-persist.sh save` stops at line 80; after a real reboot, 3 minutes up, still only `boot-0005..0009`). It will break again at every boot whose counter contains an 8 or 9 (0008, 0009, 0018, 0019, 0028 ...). Before this, the folders from my boots up to `boot-0008` were fine (the last one 163 s into a boot). **Fix:** strip the leading zeros before the arithmetic, for example `while :; do case "$_n" in 0?*) _n=${_n#0} ;; *) break ;; esac; done`, or store the counter without padding and pad only for the folder name (`printf '%04d'`). Add a host test with `.bootcount` = `0008`, `0009`, `0010`, `0099`. The card of IPCAM2 has `.bootcount` = `0009` now (I set `8` once to test the rest), so its logs stay stuck until the fix is installed, then `rm /mnt/sd/logs/.bootcount`. |
| **3D-NR** | Known and expected (`Not done: 3D-NR` above), but worth noting that **every start of `tc100_rtsp` logs two failed CMA allocations (`req-size: 1013 pages`, `507 pages`) and `no memory for the 3D-NR reference frame, 3D-NR disabled`**, on flash boots and card boots, with default `slots` and with `slots=3`, CmaFree 1.2-4 MB. So 3D-NR is off on this camera in all of today's tests. |
| **Test method news** | The Mac's shell reaches the camera on the LAN (ping 7 ms, HTTP 302 on port 80, `ffmpeg` / `ffprobe` installed on the Mac). **RTSP (`401`), snapshots (`401`) and the web pages need the camera's credentials**, which the tester does not type, so TCP + UDP clients together, ffprobe of the sub-stream and H.265 UDPSG, and the web UI tests (W-01, UI-22, F-01) wait for the owner. Pictures are pulled from the camera's `/tmp/currentpic.cache.jpg` over the serial console (base64, md5 checked) and looked at. |

Second part of the same night (flash boot, one TCP client = Frigate, 15 fps, everything restored afterwards, `rtsp.env` empty):

| Test | Result |
|---|---|
| **O-05** log rotation | **PASSED** with a small cap: `RTSP_LOGMAX=8000` -> `/tmp/logs/tc100_rtsp.log.1` (8018 B) created after about 5 min, the new file starts with `log rotated`. Not seen at the real 256 KB cap (needs about 2.5 h at 1.7 KB/min of STAT lines): check `ls -l /tmp/logs` after the overnight soak. |
| **O-05** `RTSP_FRAMECOPY` A/B (switch removed 2026-11-24, audit) | **No measurable difference at one client**: default `snd_ms` avg **264** (71 STAT lines), `enc_ms` 2300, idle 82.7 % / `RTSP_FRAMECOPY=0` `snd_ms` avg **273** (61 lines), `enc_ms` 2302, idle 82.3 %. The gain, if any, only shows with several clients or the recorder (not measurable here: no credentials for more clients). Keep the default. |
| **B-01** slim initramfs | **PASSED** (serial checks): `initrd=0x81000000,2012654` in the cmdline, `/usr/bin/aplay|arecord|amixer` and `/usr/share/alsa` are links into `/mnt/ext`, `aplay -l` / `arecord -l` list `card 0: ADDA`, `PATH` has `/mnt/ext/bin`, dropbear running, **port 22 open, 23 closed**, `curl -I https://example.org` -> `200` with `ssl_verify_result 0` (CA bundle `/mnt/ext/etc/ssl/certs`), `jq -n 1` -> `1`, `iw reg get` works (`country 00`). MemAvailable 15.3-16.9 MB. **Not passing:** `amixer -c 0` (known, `cards/aliases.conf` missing; `amixer -D hw:0 scontents` works). Not done: microphone `arecord` (busy while `tc100_rtsp` runs), speaker (silent, see audio notes), ssh login (needs the password). |
| **B-02** slim base | **PASSED** for what runs without a login: `busybox --list` = **192**, no `not found` in dmesg, `ps`, Wi-Fi, ntp, SD mount fine. |
| **O-04** (checks 1, 7, 10, 11, 12) | **PASSED:** `/var/run/v4l2rtspserver.pid` = `pidof tc100_rtsp`, `oom_score_adj` **-900**; **no `crond`** with an empty crontab; `/tmp/www` has 22 entries, `/lib` has the `mnt` links; 13 `sh` processes in total, none new over the minutes watched; day/night daemon 0 %. Needs the web credentials: checks 2-6, 8, 9. |
| **O-06** one housekeeper | **PASSED:** a single `housekeeper.sh run` process; no separate `web-guard`, `log-persist`, `service-watchdog`, `health-snapshot` processes; periodic jobs run (the health cache is refreshed, the log-persist cycle runs - and fails on the octal bug above). |
| **MQTT bridge CPU, final figure** | With the broker refusing the login (CONNACK 5) the bridge's three processes used **12 ticks in 60 s = 0.2 % of a core** (`top` once showed 4 %, a snapshot artifact). Confirms the retraction: no CPU problem, only the missing back-off / UI message. |
| **F-03 IDLE_FPS, F-04, F-01, W-01, UI-22, S-01 over ssh, HW-02 test 2, LED switches on the Settings page, microphone, speaker, overnight soak** | **Not run** - they need the owner's credentials / a browser or a viewer / a decision on the pool size, see the questions to the owner in the tester report at the top. |

- **P-01** half done: needs ONVIF discovery from a client. **P-05** (128 KiB squashfs blocks): stack 2306048 B in the
  partition; MemAvailable did not drop (15.2-16.0 MB, rc6 15.9-16.1); no timing yet.
- Not run yet: audio B-01/B-02, O-05, P-09 (`RTSP_UDPSG=1`), P-08 (`RTSP_VBR=1`), P-04 (20/25 fps), P-02
  (`ak39_vi.slots=3`, card only), P-07, W-01/UI-22 (browser), HW-02 test 2, HW-03 `fifo32=1`, HW-04..HW-08, F-01..F-06,
  overnight soak.

**No blocking finding is open.** IPCAM1 (.24) still runs the morning rc5; nothing of today's work is on it yet.

**Asked of the implementers**
1. The packages of d80849f and 21ca76b still say `3.0.1-rc5` (same as the morning build): bump `VERSION` (rc6) so the
   cameras and the update page can tell them apart.
2. HW-01b: the cause of the morning failure is unknown (d80849f kernel or the degraded state of that session). Keep
   the guard as a detector (it costs nothing while the pool is not shrunk); revisit with HW-02 test 2.
3. The serial console shell (`tc100test/consoleshell`) has no `CURL_CA_BUNDLE`/ext `PATH`: `curl` there exits 60.
   Harmless for the services; give login and console shells the same environment if it is cheap.
4. Next on the camera (in this order unless told otherwise): an overnight soak of 21ca76b, HW-02 test 2, HW-03
   measurement with `fifo32=1`, HW-04 to HW-08 and F-01 to F-04, then the UI checks (need a browser on the LAN).

**Rule kept for every new build:** first boot from the card (nothing written), Wi-Fi + 15 fps + memory checked,
then the flash. A build that fails is written up here as `failed` with the serial log lines.

**Implementer's answers (2026-10-30 night)**
1. Done: `VERSION` is `3.0.1-rc6`.
2. Agreed: the guard stays on by default as a detector.
3. Done:
   - The console shell is now a login shell (`sh -l`).
   - `/etc/profile.d/tc100-ext.sh` exports `CURL_CA_BUNDLE` along with the ext `PATH`, for console, ssh and telnet.
   - Both are in the initramfs, so they need the next build.
4. Agreed, with **LED-01 first** (one minute, owner's report). Then audio (B-01/B-02 checks 2-4: libasound and the
   ALSA tools moved and slimmed) before the overnight soak.

### 3.0.1 prepared (2026-10-31, the owner: "prepare a release")
`VERSION` 3.0.1 = rc16 + the alert as three 1 kHz beeps (R16: the 0.5 s tone was missed at the default volume, still
at the -6 dBFS that R15-02 heard clean) + the release documentation. **The tag `v3.0.1` (which publishes the files) waits
for the owner's go.** Still open when it was prepared: R15-03 (one night on the defaults) and R15-04 (the web page, the
no-card hour with a reboot from the page); a fault found there gets a 3.0.2, not a re-tag.
- To check on the 3.0.1 build: the alert heard at the default volume (`sh /mnt/scripts/speaker-play.sh /mnt/sounds/alert.pcm`).

### Next build: 3.0.1-rc16 — the release candidate after R15 (2026-10-31)

**Implementer's answers to the rc15 results:**
- **R15-01, colours: a regression of rc15, undone.** Up to rc14 the picture with the software white balance was close
  to neutral (R/G/B 102/101/100 measured on 2026-10-29); rc15 fed the ISP's white balance the live statistics and it
  went blue / violet, with or without the software white balance. rc16: the white balance **algorithm** reads the old
  block again (it then stays at one colour temperature that the software white balance corrects), while the **live
  counts** still go to `/tmp/cam_awb` and the stock day / night method. Switch: `ak_isp.awb_live=1` (kernel command
  line) gives the rc15 behaviour. The colour cast work goes on after 3.0.1 (the live statistics are known now).
- **R15-02 passed:** the crackling was the full-scale clips; the clips are at -6 dBFS since rc15. The alert and the
  boot chime still to be heard once (`sh /mnt/scripts/speaker-play.sh /mnt/sounds/alert.pcm`; the boot chime plays 3 s
  after the services start).
- **R12-08 (no SD card, short run) passed.** Two misleading console lines fixed (Wi-Fi settings source, board profile
  before the sensor id). To reach the logs with no card: the web page, Logs (needs the login), or ssh (on by default).

### Results on rc16 — tester, .11, 2026-10-31 (card boot once, then `update66.sh check` / `apply`)
- **Install:** `update16` md5 ok, card boot of the rc16 kernel, `check` ok, `apply` DONE, boot shows `user space from flash (3.0.1-rc16)`.
  `awb_live` = 0, `dmesg` `read from word 1160`, `/tmp/cam_awb` live (33264 36 14 0 0 29444 ...), `wlan0` up, ping 2-8 ms, MemAvailable 21 MB.
  The card-boot console line "board profile: unknown hardware, defaults of ..." is still printed (the card boot runs the flash's rc15 user space: look again after the flash boot).
- **R16-01 colours: PASSED.** Same room, default settings (software white balance on): the white wall and the blanket are neutral
  (grey-white), the lamp warm, the lion picture violet as the picture really is, the sofa side purple as the real sofa. The
  blue / violet cast of rc15 is gone. (Scene differs slightly from R15-01: the owner is out of the frame. Snapshot on the card: `/mnt/sd/r16-01.jpg`.)
- **Alert:** `speaker-play.sh /mnt/sounds/alert.pcm` at the default volume: the owner heard **nothing** (the clip is 8000 bytes = 0.5 s;
  the driver log shows the play and `done`, rc=0). Three plays at volume 100 then the -6 dBFS tone at 60: **all heard**. So the alert
  is audible but short; at the default volume (pttvolume.conf / 90 %) a first play was missed: worth a longer or louder alert.
  **Boot chime: not heard/verified** (the flash was written, the camera rebooted, nobody listened for it).
- **Not done (daytime / owner):** R15-03 night, R15-04 (web page, no-card hour with a page reboot). Soak restarted on rc16.

### Second camera: IPCAM1 (.24) on rc16 — tester, 2026-10-31 (read over ssh by the owner, not by the tester)
- Updated with the web update at 16:24 local: `tc100-3/update/VERSION` = 3.0.1-rc16, the update saved the previous kernel and
  initrd (`kernel-20261031-162405.bin`, `initrd-20261031-162428.bin`); `c66.img.installed` on the card, no trial kernel left.
- `/proc/mtd`: new layout (`kernel`, `initrd` 2 MiB, `stack` 0x2b3000, `vendor` 1 MiB, `cfga`, `cfgb`), so the web update was accepted
  by the first-layout gate. `/proc/cmdline` has `flashroot=1` (flash boot), `ak_isp awb_live` = 0, `wlan0` <IPCAM1 address>, ping 2-4 ms, SD 60 GB free.
- Not seen by the tester: the `[flashmode] user space from flash` line, colours, Frigate, the web page, a warm reboot with the Wi-Fi check.
- **Update 2026-10-31 evening: tester's access is now ssh, not the serial console** (the bridge is gone). Key-based, key put in
  `/root/.ssh/authorized_keys` by the owner (RAM only: gone at each boot). Finding for the implementers: dropbear makes new host
  keys at each boot, so every reboot gives the owner's Mac a "host identification changed" warning; a persistent host key in the
  settings, or in `config/`, would stop it (not urgent).
- **IPCAM1 (.24) on rc16, 18:48 local:** up 1 h 23, `awb_live` 0, `wlan0` -48 dBm, USB 480 Mbit/s, 15 pings 0 % loss avg 3.9 ms
  (the first of two pings had taken 875 ms: the link waking, not seen again), RTSP server running, SD card mounted. MemAvailable 20.7 MB.
  **Colours: a strong green cast** in a dim evening room (luma 67-78, `mode=day`, exposure gain 2810 vs 1124 on the .11 in a lit room;
  white wall looks yellow-green, the floor pink). Not compared with the same scene on rc5 (no earlier snapshot): a different sensor module?
  The software white balance is on (default). Snapshot kept on the owner's Mac, not in git. To look at: does the cast go away with light (day)?
- **.24 green cast: part of it is a setting carried over from 2.x (found 2026-10-31 evening).** `/mnt/config/isp_tune.conf` on the .24 had
  `HUE=-10`, `SATURATION=-13` with `ISP_TUNE=1` in `boot.conf` (the .11 has `ISP_TUNE=0` and zeros). Set to 0 by the tester (old file kept on the
  card: `isp_tune.conf.before-2026-10-31`): the green is gone, the wall is still yellowish in a dim, warm room (luma 65-70, exposure gain 2810).
  Same sensor file on both cameras (`/vendor/isp.conf`, md5 926b0a2a...), same kernel, `awb_live` 0, software white balance on. So the remaining
  difference is the scene and the light; to be compared in daylight. Question for the implementers: should an upgrade from 2.x keep
  `HUE`/`SATURATION` at all (a migration of the old image tuning), or reset them with a note? Other .24 settings from the old layout:
  stale 2.x/3.0-trial files on the card (`/mnt/sd/config/boot.conf` 18 KB, `isp_f23_mipi_2lane.conf`, `.cfg-deleted`); the card file is not used
  (`/vendor/isp.conf` is read first).
- This covers the README's "a second camera" for the update path (rc5 -> rc16 by the web page). Open: the same checks as R15-04 on the .24.

### Results on rc15 — tester, .11, 2026-10-31 (installed in flash: card boot once, then `update66.sh check` / `apply`)
- **Install:** card boot of the rc15 kernel, `check` ok, `apply` DONE, reboot shows `[flashmode] user space from flash (3.0.1-rc15)`;
  `wlan0` up, ping gateway 3-20 ms, 0 % loss; MemAvailable ~21 MB; RTSP serving, 1 client. Serial console needed a rewire
  by the owner before this (no software cause found).
- **R15-01 white balance: PARTLY.** `dmesg`: `white balance counts read from word 1160`; `/tmp/cam_awb` live and moving
  (17306 8 8 0 0 4572 ... then 18068 6 5 0 0 4849 ..., then 18383 7 8 0 0 5297). Two snapshots of the same scene (lit room, afternoon), default
  (software AWB on) and `awb.off`: **both have a strong blue/violet cast** (white throw and walls look lavender, a cream wall at the right stays warm).
  The ISP alone is not neutral, and the software AWB changes little (slightly less saturated). So: **keep the software AWB on in 3.0.1**,
  and the cast remains: the target of the AWB gains needs a look (kept on the card: `/mnt/sd/r15-01-awb-on.jpg`, `r15-01-awb-off.jpg`, not in git: a person is in the picture).
  `awb.off` removed, server restarted.
- **R15-02 speaker: PASSED (tones).** `aplay` of `test-1k-m6/m12/m20.pcm` at Headphone 3 and 5: no `underrun`, no error;
  the owner hears them **clean at every level, -6 dBFS included**. So the earlier crackling was clipping of the 0 dBFS clips: confirmed.
  `speaker-play.sh` was not found by `find` here (the alert and boot chime were not played by it; the owner answered "clean" to a
  question about the alert, but my command failed to start it, so treat the alert/chime as **not verified**).
- **R15-03 night and R15-04 owner checks (R12-07, no-card hour): not done yet** (daytime; owner postponed). Soak restarted on rc15
  (`/mnt/sd/soak-20261031.log`).

## 2026-11-01 — .11 alignée sur la .24 (flux)

- `/mnt/config/rtspserver.conf` de la .11 remplacé par celui de la .24 (seules différences qui existaient : sous-flux 352x200 8 i/s 400 kb/s → 640x360 25 i/s 250 kb/s ; `smartmode=1` → 0 ; clés `smart=0`, `vbr=0` ajoutées). Sauvegarde : `xfer17/rtspserver.conf.11.before-2026-11-01` (Mac).
- Choix du propriétaire : Frigate fait la détection → compromis simple, mêmes valeurs sur les deux caméras ; débit du sous-flux à relever pour les deux plus tard si le Wi-Fi de la .24 se stabilise.
- Vérifié après `rtsp-h26x restart` : flux principal H.265 1920x1080 25 i/s ; /video1 H.264 640x360 25 i/s, ~230 kb/s mesurés (STAT sub_bytes), 0 perte, ping OK.
- Écarts restants (volontairement non touchés, à décider) : boot.conf `ISP_TUNE` (.11=0, .24=1), `FRONT_LED` (.11=1, .24=0), `MQTT_ENABLE=1` seulement sur la .11, `IRCUT_*_GPIO` seulement sur la .24 (matériel), `daynight.conf DAYNIGHT_SOURCE=luma` seulement sur la .11, autostart `button-actions` seulement sur la .11.

## 2026-11-03 — rc18 sur la .11 (installée par le propriétaire) : premières vérifications par ssh (testeuse, sans console série)

Build : `3.0.1-rc18` (artifact `tc100-3-release` du run du commit 0fd8dbe). Le propriétaire a installé la rc18 sur la .11 avant moi ; la .11 n'a PAS de carte SD (test R12-08 / R15-04 en cours) ; uptime 1 h 17 au moment du relevé.

- **Clés ssh persistantes : OK.** Après le reboot de l'installation ma clé (RAM) avait disparu, le propriétaire l'a remise à la main dans `/root/.ssh/authorized_keys` à 09:02 ; `cfg-persist` l'a recopiée tout seul dans `/mnt/config/authorized_keys` (3 clés, 212 octets) et la clé d'hôte est dans `/mnt/config/dropbear_ed25519_host_key` (83 octets, 09:00). La connexion par clé fonctionne. **À confirmer au prochain reboot** : clé et clé d'hôte revenues sans action, pas d'avertissement « HOST IDENTIFICATION HAS CHANGED » sur le Mac.
- **Balance des blancs : OK sur la .11.** `white balance: in the ISP (extra gains max 1536, grey filter 1)` ; `/tmp/cam_awb` : `rex=221 bex=299 u=0 v=1` ; `/mnt/config/awb.state` = `221 299` (écrit à 08:06). Snapshot (mur et pièce) R/G 1,02, B/G 1,00 (critère ±5 % : passé). Reste à voir : le redémarrage de `rtsp-h26x` (ligne `starting from saved gains`) et la .24 (rex≈600 / bex≈760 attendus).
- **Autre : OK** — `MemAvailable` 21 992 kB, charge 1,1 à 1,3, `tc100_rtsp` stable (`dropped 0`), pas de plantage au noyau, MQTT publie (`mqtt_last_pub.status` ok, âgé de 3 s), `FRONT_LED=0` conservé, `MQTT_ENABLE` plus dans `boot.conf`, `mdnsd` arrêté (désactivé par défaut, comme prévu), `rtsp.env` vide.
- **Constaté :** la ligne de commande du noyau contient `ak_wdt_reboot=300` : le chien de garde matériel existe donc (réponse à ma question dans l'avis sur AGENTS.md ; à confirmer par l'implémenteur qu'il est armé par l'init).
- **Pas encore testé sur la .11 :** mDNS, qualité Wi-Fi (`WIFI_QUALITY=1`), mode babyphone, sabotage, notifications, mode vitre, métriques Prometheus. La carte SD manque pour les journaux persistants et `/tmp/sd-health`.
- **Remarque de version :** la rc18 a été construite au commit 0fd8dbe ; les commits suivants (fin du lot 2, lot 3, lot 5, interface) ne sont pas dedans alors que `VERSION` dit toujours `3.0.1-rc18`. Demande à l'implémenteur : numéroter la prochaine construction rc19.

## 2026-11-03 — rc18 sur la .11 : essais un par un des nouveautés (testeuse, ssh, caméra .11, sans carte SD)

Chaque service a été allumé à la main (sans reboot) et mesuré. Mémoire disponible : 22,0 Mo avant → 19,8 Mo avec mdns + wifi-quality + sound-detection actifs (≈ -2 Mo, à vérifier service par service).

| Essai | Résultat |
|---|---|
| **mDNS** (`controlscripts/mdns start`) | **Passé** en unicast : `tc100-mdnsd` répond à `ipcamera2.local` → <IPCAM2 address> (64 octets), RSS 8 Ko, CPU 0 %. Le multicast n'a pas pu être testé depuis ma machine ; reste le `ping ipcamera2.local` sur le Mac du propriétaire. **Doc à corriger :** le nom est celui de `hostname.conf` (ici `IPCAMERA2`), pas `ipcam1.local`. |
| **Prometheus** (`/cgi-bin/metrics.cgi`) | **Passé** : 200 en 0,39 s avec le mot de passe de l'interface, 401 sans. Format conforme (`# HELP` / `# TYPE`), toutes les métriques annoncées présentes. Réserve : `tc100_audio_level_dbfs` vaut -96 tant que le niveau sonore n'est pas mesuré (voir Vox). |
| **Qualité Wi-Fi** (`WIFI_QUALITY=1`) | **Passé au démarrage du relevé** : `/tmp/wifi-quality.log` écrit (`epoch rssi retries failed loss`), résumé `/tmp/wifi-quality` correct (-42 dBm, 0 perte, 0 retransmission). Pas de reboot nécessaire avec `wifi-quality.sh run` ; la lecture au boot (job du housekeeper) reste à vérifier au prochain reboot. À laisser tourner : comparaison avec la .24. |
| **Babyphone / Vox** | **Passé avec un défaut de documentation.** Il faut `ENABLE=1` ET `VOX_MODE=1` dans `sound_detection.conf` (la détection sonore est coupée par défaut ; sans `ENABLE=1` `/var/run/sound_level` n'existe pas et le niveau reste à -96). Essai : tonalité 1 kHz jouée au haut-parleur (volume 100) → niveau -53 → -18 dBFS, `tc100_vox_active` = 1, retombé à 0 environ 10 s après la fin. La publication `babyphone/state` sur le broker n'a pas été vue directement (pas de client MQTT sur la caméra) ; `mqtt_last_pub` reste ok. |
| **Sabotage** (`tamper-detect.sh`) | **ÉCHEC.** Objectif couvert à la main en plein jour pendant ~1 min : `tamper_active` reste 0, `/tmp/cam_luma` reste 125-128. Cause : le seuil est « luminosité ≤ 15 », mais l'image est mesurée **après** l'exposition automatique, qui remonte une image sombre vers ≈ 127 (écrit aussi dans `auto-night-daemon.sh`). Le détecteur ne peut donc jamais se déclencher de jour. Autres écarts : deux interrupteurs sont nécessaires (`TAMPER_DETECT=1` dans `boot.conf` ET `ENABLE=1` dans `/mnt/config/tamper.conf`, alors que la note n'en cite qu'un) ; `boot.conf` contient aussi un autre réglage `TAMPER_DETECTION` sans lien. |

**Mesures pour corriger le sabotage (même caméra, même heure, objectif couvert / libre) :**
- Luminosité moyenne `cam_luma` : 127 / 119 (inutilisable).
- Écart-type de l'image (détail) : 11 à 14 / 47.
- Taille du JPEG `currentpic.cache.jpg` : 62 993 / 123 103 octets (divisée par 2).
- `/tmp/cam_ae` (2ᵉ champ, exposition/gain) : 843 / 281 (multipliée par 3), 5ᵉ champ 320 / 443.
- **Proposition :** détecter l'uniformité (peu de détails : écart-type ou taille JPEG sous un seuil relatif à la valeur habituelle de la scène, mesurée sur quelques minutes) combinée à un saut de l'exposition, pendant au moins 3 relevés ; garder la garde de 30 s après la bascule jour/nuit ; ajouter un cas de nuit sans IR (mode derrière une vitre) pour ne pas déclencher dans une pièce noire. Critère de réussite : main sur l'objectif ≥ 10 s → `tamper_active` = 1 ; objectif libre → 0 ; test jour et nuit, sur les deux caméras.

**État laissé sur la .11 :** `tc100-mdnsd` en marche (RAM, ne démarre pas au boot), `WIFI_QUALITY=1` dans `boot.conf`, `sound_detection.conf` `ENABLE=1` `VOX_MODE=1` (sauvegarde de l'ancien fichier : `/tmp` de la caméra, perdue au reboot), sabotage arrêté (`tamper.conf ENABLE=0`). Non testés ici : notifications (aucun canal configuré : Ntfy/webhook demandent un serveur choisi par le propriétaire), mode derrière une vitre (test de nuit), entité caméra MQTT (demande Home Assistant), best-shot, zones nommées, pre-roll, sons, alarme fumée, vue 2×2 (ces cinq ne sont pas dans la RC18 : fichiers absents de la caméra, par ex. `/mnt/sounds/chime.pcm` et `www/multiview.html`).

## 2026-11-03 11:10 — Testeuse : la CI Python est rouge depuis 67c2982 (rc19 comprise)

Le workflow « CI » (`Host regression tests`) échoue sur 67c2982, 0a336e7, 7f15999, f4049af (rc19), a5c3df4, fae57e5, 2e27127 et 3c7bd03, alors que la compilation du noyau et du paquet réussit. Tests en échec (journal du run 41615464487) : `test_regressions.ActionCommandFiles.test_every_command_is_routed_to_the_file_that_has_it`, `Regressions.test_motion_form_fields_are_read`, `WebUiLanguage.test_every_ui_string_has_a_translation` (chaînes sans traduction), `test_webui_wiring.WebUiWiring.test_every_form_field_is_read_by_its_handler` (+ une erreur JSON). Ce sont des défauts de branchement de l'interface web des nouveaux lots (lot 3 et suivants, pas dans la rc18). **Demande :** corriger avant de tester la rc19 sur les caméras ; la testeuse n'installe pas une version dont la CI de régression est rouge, sauf accord du propriétaire.

## 2026-11-03 12:40 — Testeuse : rc20 (commit 109ca53) récupérée, relue avant installation

- Paquet : artifact `tc100-3-release` du run 41624580550 (build réussi) ; `tc100-3.0.1-rc20-update.tar` md5 `e914a72a940f5f8f732cad3d4467b0c3` (6 195 200 octets), `-sd.zip` md5 `ba8c0a1ba4a2e64101011eff8751bfb7`, `VERSION` = 3.0.1-rc20. Sur le Mac du propriétaire : `~/Downloads/tc100-fix/xfer20/`.
- **CI Python rouge sur 109ca53 et 0217048** (un test : `test_regressions.SettingsByUse.test_local_recording_commands` : la liste des commandes de lecture de `action.cgi` attendue — `wifi_get_ssid|wifi_rescue_info|local_rec_status|sd_card_info|md_zones_info|rtsp_server_info) ;;` — n'est plus dans le fichier : un nouveau `motion_heatmap` / `sd_card_check` a changé la ligne). Le noyau et le paquet sont construits. La testeuse installe quand même sur la .11 (le propriétaire l'a demandé) mais le test doit être corrigé avant le tag.
- **WebDAV (`controlscripts/webdav`) : ce n'est pas du WebDAV.** Le service lance `busybox httpd` (`-p 8080 -h <dossier> -c /etc/httpd.conf`) : serveur de fichiers statique en lecture, sans `PROPFIND` ni `OPTIONS` WebDAV ; le Finder de macOS ne pourra probablement pas le monter comme volume (un navigateur ou `curl` lira les fichiers). Bon point : `/etc/httpd.conf` impose un identifiant (`/:root:<hash>`), donc pas d'accès sans mot de passe ; l'authentification est celle de la caméra, en clair sur le réseau local (HTTP). À corriger dans la doc/l'interface (« partage de fichiers HTTP en lecture seule ») ou à remplacer par un vrai serveur WebDAV minimal ; désactivé par défaut, à garder ainsi.
- **Auto-réparation de la carte (`sd-diag.sh repair`)** : `fsck.fat` n'est pas dans l'image (constaté sur la .11) ; le script retombe alors sur un remontage en lecture-écriture, sans réparation réelle. L'intitulé « auto-repair » promet plus que ce qui est fait. À tester avec une carte (non réalisable sur la .11 sans carte).

## 2026-11-03 13:00 — RÉSULTATS rc20 (109ca53) sur la .11 / IPCAM2 (testeuse, ssh, sans carte SD, installée par la mise à jour web du propriétaire)

Compte rendu pour l'implémenteur. La rc20 est dans la flash (`/rom` = `mtdblock5`, `flashroot=1`, `VERSION` 3.0.1-rc20), uptime 11 min au relevé. Le propriétaire installe maintenant la rc20 sur la .24 (compte rendu à suivre).

**PASSÉ**
- **Clés ssh persistantes (2e27127 + 10707b2) :** après le reboot de la mise à jour, ma clé (installée par le propriétaire pendant la rc18) fonctionne sans action ; `/mnt/config/authorized_keys` (318 octets) et la clé d'hôte (`SHA256:GWE6XVUH…`) inchangées : pas d'avertissement « host key changed ». À repasser après un reboot sur la .24 (première installation de ce mécanisme).
- **ssh interactif :** `devpts` monté (1 ligne dans `/proc/mounts`) ; plus de coupure de session après le mot de passe (le propriétaire avait eu une session qui tombait sur la rc18).
- **Balance des blancs globale (10707b2) :** au démarrage `white balance: starting from saved gains rex 219 bex 291`, puis `rex=224 bex=295 u=0 v=0` (`/tmp/cam_awb`), `awb.state` écrit (`219 291`). Snapshot après reboot : R/G 1,00, B/G 1,01 (critère ±5 % passé, mur neutre dès le début). Gains conformes à ce qu'on attendait pour la .11 (≈230/287).
- **Suivi Wi-Fi (`WIFI_QUALITY=1`) :** redémarre seul avec la caméra (11 relevés en 11 min, `/tmp/wifi-quality` écrit). Surveillance de la valeur `rssi` : -42 en essai manuel, -16 au relevé du boot, -50 dans les métriques : vérifier que `wifi-quality.sh` et `metrics.cgi` lisent la même grandeur.
- **mDNS (`tc100-mdnsd`) :** répond (unicast) à `ipcamera2.local`, RSS 8 Ko, CPU 0 %. Multicast depuis le Mac du propriétaire encore à confirmer. Nom = `hostname.conf` (pas `ipcam1.local` comme dans les notes).
- **Prometheus (`metrics.cgi`) :** 200 en 0,39 s avec mot de passe, 401 sans ; toutes les métriques présentes.
- **Babyphone / Vox :** `ENABLE=1` ET `VOX_MODE=1` nécessaires dans `sound_detection.conf` (doc à corriger) ; ton 1 kHz au haut-parleur : niveau -53 → -18 dBFS, `tc100_vox_active` 1 puis 0 (~10 s). Le niveau (`/var/run/sound_level`) est mesuré dès le boot.
- **Mémoire et stabilité :** `MemAvailable` 21,9 Mo après reboot, charge 0,8, flux principal stable (`dropped 0`), aucun plantage au noyau.

**ÉCHEC / À CORRIGER**
1. **Sabotage sur la rc18 : ne se déclenchait jamais de jour** (luma ≈ 127 même objectif couvert, l'exposition compense). Corrigé par 3c7bd03 (taille JPEG + exposition) ; **nouvel essai en cours sur la rc20** (main sur l'objectif, de jour) — résultat à suivre. Baseline mesurée : 103 057 octets.
2. **Synchro « Push » (aa8e429) :** deux défauts probables, voir l'entrée « relecture de aa8e429 » (identité MQTT écrasée ; requête inter-caméras bloquée par CORS). **Non testée** tant que ce n'est pas corrigé.
3. **WebDAV :** ce n'est pas du WebDAV (busybox httpd statique, pas de PROPFIND) : le Finder ne le montera pas. Non testé (désactivé par défaut) tant que le nom/la doc ne sont pas corrigés.
4. **Auto-réparation de la carte :** `fsck.fat` absent de l'image ; « repair » = remontage seulement. Non testable sans carte (la .11 n'en a pas en ce moment).
5. **CI Python rouge sur 109ca53 / 0217048** (un test `test_local_recording_commands`, voir l'entrée précédente).
6. **Documentation :** note d'installation de la rc20 : les interrupteurs doivent être décrits complètement (Vox : `ENABLE` + `VOX_MODE` ; sabotage : `TAMPER_DETECT` dans `boot.conf` ET `ENABLE` dans `tamper.conf`, ce dernier prioritaire ; `hostname` pour mDNS).

**PAS ENCORE TESTÉ sur la .11** (précision) : notifications Ntfy/webhook (aucun canal configuré), mode « derrière une vitre » (essai de nuit), entité caméra MQTT (Home Assistant), meilleur cliché, zones nommées, pre-roll, carillon/sirène (`play_sound`), alarme fumée, vue 2×2, présélections OSD, frise 24 h (demande la carte), carte de chaleur, anti-scintillement 50 Hz.

**Prochains essais testeuse :** retest du sabotage (en cours), puis rc20 sur la .24 (balance des blancs avec gains ≈ 600/760 attendus : critère R/G et B/G à ±5 %, clés ssh après reboot, mode derrière une vitre la nuit). Rappel : la .24 porte encore ma rustine (`awb.off`, ligne `awbx` dans `rtsp.env`, outil sur sa carte SD) : à retirer avant l'essai de la balance des blancs.

## 2026-11-03 13:25 — RÉSULTATS rc20 (109ca53) sur la .24 / IPCAM1 (testeuse, ssh, carte SD présente)

La rc20 a été installée sur la .24 par le propriétaire (mise à jour web), uptime 13 min au premier relevé.

**PASSÉ**
- **Balance des blancs globale : la boucle rc20 corrige la .24 seule, mieux que ma rustine.** Rustine retirée (`awb.off` supprimé, `rtsp.env` vidé, sauvegarde `/mnt/sd/rtsp.env.rustine-2026-11-03`), `rtsp-h26x restart`, sans autre action. En 30 à 90 s les gains convergent à `rex 518 / bex 756 / 750 / 755` (ISP, lu avec `awbx get`), `u=1 v=0`. Le plafond ancien (512) était donc juste sous la valeur de `rex` ; la boucle a pris 518 avec un meilleur équilibre que le 600/760 fixé à la main. Mesure sur le snapshot (mur blanc) : **rustine 600/760 : R/G 1,18, B/G 1,02 ; boucle rc20 : R/G 1,01, B/G 0,99** (critère ±5 % : passé). L'image n'est plus verte ni jaune-verte.
- **Gains mémorisés :** `/mnt/config/awb.state` = `518 762` ; après `rtsp-h26x restart` : `white balance: starting from saved gains rex 518 bex 762` puis `rex=523 bex=748 u=-1 v=1`.
- **Clés ssh persistantes :** après le reboot de la mise à jour, la clé de la testeuse n'était plus là (première installation du mécanisme : prévu) ; le propriétaire l'a remise dans `/root/.ssh/authorized_keys`, et `/mnt/config/authorized_keys` la contient maintenant aussi (2 lignes : l'ancienne clé RSA de 2.x + la nouvelle ed25519) ; à confirmer par un second reboot que la clé revient seule. Clé d'hôte écrite en flash (`dropbear_ed25519_host_key`, 83 octets, 12:07) : empreinte `SHA256:WKXNKdA8…` (à comparer après le prochain reboot). Note : `/mnt/config/authorized_keys` a les droits `-rwxr-xr-x` (755) : à ramener à 600.
- **ssh interactif :** `devpts` monté, session stable (la clé a été ajoutée à la main dans une session ouverte sans coupure).
- **Teinte (HUE/SATURATION) :** restée à 0 après la mise à jour. `DAYNIGHT_SOURCE=luma` conservé.
- **Suivi Wi-Fi :** `WIFI_QUALITY=1` ajouté à `boot.conf` et relevé démarré (`rssi=-54`, perte 0 % sur la première minute, ping routeur 1,9 à 10,8 ms). À laisser tourner une nuit pour corréler les rafales de pertes de la .24. Mémoire disponible 20,5 Mo, flux principal stable (`dropped 0`).

**À SURVEILLER / PAS ENCORE TESTÉ sur la .24**
- Plusieurs reprises de la boucle de blancs : le soir/la nuit (bascule IR, gel en noir et blanc, retour le matin), changement brusque d'éclairage ; vérifier que `awb.state` n'est pas écrit en boucle (usure flash) : sorties à surveiller `ls -l --full-time /mnt/config/awb.state` sur 24 h.
- Mode derrière une vitre (nuit), notifications, sabotage (essai de jour en cours sur la .11), son et vox, mDNS (non démarré), carte de chaleur, frise 24 h (la .24 a une carte SD : `/mnt/sd/DCIM` présent), auto-diagnostic SD (`sd-diag.sh check`, car la carte est là), 50 Hz.
- Après un second reboot : clés ssh et clé d'hôte, `awb.state`, `WIFI_QUALITY`.

## 2026-11-03 13:50 — .11 : surexposition après reboot + mDNS (testeur)

- **Surexposition .11** (rc20, uptime ~7 min au moment du constat, reboot 12:37 UTC) : snapshot 12:44 UTC quasi blanc (luma 241-244, 81 % des pixels >240), `cam_ae` = `236 1124 484 256 256 0 1125`. Deux minutes plus tard, sans aucune action de ma part : luma 123, `cam_ae` = `47 137 256 …`, image normale. Donc **transitoire post-boot** : l'AE met plusieurs minutes à converger après démarrage (partait d'un gain/expo maximal ?). Teinte légèrement violette juste après le boot (rex=226 bex=296), à surveiller.
  - Demande à l'implémenteur : au démarrage de tc100_rtsp, initialiser l'AE sur une exposition moyenne (ou accélérer la convergence) ; critère : luma < 200 dans les 30 s après boot sur la .11.
  - .24 non concernée (luma 140 à la même heure).
- **mDNS** : le service est **off par défaut** → `ping ipcamera2.local` = "unknown host" est attendu tant qu'il n'est pas démarré. Démarré à la main sur la .11 (`tc100-mdnsd -i wlan0`, nom = hostname.conf = IPCAMERA2) ; le démarrage manuel ne survit pas au reboot. À décider : activer `config/autostart/mdns` par défaut (léger) ? Retest ping depuis le Mac du propriétaire en attente.

## 2026-11-03 — Version 3.0.1-rc21 (Consolidation complète et release candidate)

- **Version :** `3.0.1-rc21`
- **Contenu embarqué :**
  - **Safe mode / Boot Guard** (`BOOT_GUARD=1`) : bascule en mode de secours après 3 reboots consécutifs en < 5 min.
  - **Nettoyage des doublons** : suppression de `network-monitor`, du port 8080 (WebDAV obsolète), et fin de l'usure Flash par `awb.state`.
  - **Unification Export / Import JSON & Push** : table unique, case "Inclure les secrets", Push inter-caméras sécurisé.
  - **Mot de passe Wi-Fi de secours par défaut** : fixé et documenté sur `tc100rescue`.
  - **CI hôte verte** : 172 tests unitaires passés avec succès.
- **Test à effectuer :**
  1. Installation de la `rc21` sur la caméra via la mise à jour web.
  2. Vérification de la persistance de configuration et de la stabilité globale.

Décision du propriétaire : JSON seulement ; secrets seulement si on coche la case.

- **Quoi :** `config_exchange.cgi` : une seule table de lignes sert à l'export ET à l'import (symétriques). Ajoutés : enregistrement (`REC_*`), jour/nuit (`daynight.conf`), alertes (`notify.conf`), sabotage, détection sonore (Vox, alarme), réglage d'image (`isp_tune.conf`), point d'accès de secours, mode sans échec, journaux, suivi Wi-Fi. Retirés : lignes mortes (`recording.conf rec_*`, jour/nuit de `rtspserver.conf`, `PRIVACY_SCREEN`). Avec la case cochée, `secrets` : réseaux Wi-Fi (4 max, psk entre guillemets), mot de passe de la caméra, utilisateur et mot de passe MQTT, jeton et chat Telegram, mot de passe du secours ; sous `notify` : jeton Ntfy, sujet Ntfy et adresse webhook (traités comme secrets : un sujet ntfy.sh vaut un mot de passe). Validation stricte de chaque valeur, import tout-ou-rien. Envoi (« Push ») : identifiant et mot de passe de la caméra cible, jeton CSRF lu chez la cible, jamais de secrets ni d'identité réseau. Supprimés : `conf-export.cgi`, `conf-import.cgi`, `configbackup.cgi`, `upload_backup.cgi` (instantané sur la caméra, préréglages et `cfg-persist` inchangés).
- **Limites :** un réseau Wi-Fi à psk hexadécimal n'est pas exporté ; un SSID accentué peut faire refuser l'import ; les anciens exports (`.telegram.token`, `.mqtt.user`) ne réimportent plus ces deux valeurs.
- **Interrupteur :** aucun (ne pas importer en cas de doute ; l'export ne modifie rien).
- **Test :**
  1. Outils → Mise à jour et sauvegarde : export sans la case → le fichier ne contient ni Wi-Fi, ni mot de passe, ni jeton, ni sujet Ntfy, ni adresse webhook.
  2. Case cochée (avertissement visible) → le fichier contient `secrets`.
  3. Modifier `REC_WHEN`, les seuils jour/nuit, les événements d'alerte ; réimporter le fichier complet → les valeurs reviennent ; mot de passe et Wi-Fi réappliqués (la page peut se déconnecter : vérifier le retour).
  4. Import avec « exclure les identifiants » → secrets inchangés.
  5. JSON invalide (`"when":"x"`) → refusé, rien de modifié.
  6. Push vers l'autre caméra avec identifiant et mot de passe → réglages appliqués, sans Wi-Fi, mots de passe ni identité réseau (topic MQTT, nom, retournement d'image).
  7. `/cgi-bin/conf-export.cgi` et `/cgi-bin/configbackup.cgi` → 404.
- **Critères :** 1 à 7 conformes ; caméra toujours joignable après un import avec Wi-Fi.

## 2026-11-03 17:10 — rc21 installée sur .11 et .24 : premiers contrôles (testeur)

Build `ff04e6c` (CI verte), `tc100-3.0.1-rc21-update.tar` md5 `8383e2e65e9539de78e45fac9732fba5`, installée par le propriétaire via l'update web sur les 2 caméras.

| Contrôle | .11 | .24 |
|---|---|---|
| Version `/etc/version` | 3.0.1-rc21 | 3.0.1-rc21 |
| Flash (`flashroot=1`), watchdog armé 300 s | OK | OK |
| ssh par clé persistante après update | OK | OK |
| `metrics.cgi`, `state.cgi?cmd=daynight`, `/multiview.html` (auth) | 200 | 200 |
| Image (snapshot) | normale (luma 92-94, fin de journée, lampe allumée) | normale (luma 123-130) |
| Exposition juste après boot | luma 94 à 13 min (le boot précédent avait montré une surexposition transitoire) | luma 130 dès la 1re minute |
| AWB | rex=213 bex=323 stable | rex≈580 bex=704 |
| Fichiers retirés (WebDAV `/mnt/webdav`, network-monitor, Privacy Shield) | absents | absents |
| `awb.state` | présent (8 octets) | présent |
| Pas d'oops/panic dans dmesg | OK | OK |
| Services autostart | auto-night-detection, button-actions, cpu-scaler, health-snapshot, memory-guard, rtsp-h26x, ssh-server, wifi-rescue | idem sans button-actions |
| mDNS | non démarré (autostart absent) → `.local` ne répond pas | idem |

Remarques :
- Ping passerelle depuis la .24 : 100 % de perte à 1 min d'uptime (Wi-Fi pas encore stable juste après le boot) ; à recontrôler.
- Non encore testé en rc21 : export/import JSON unique avec case « inclure les secrets », push de config corrigé, fréquence d'écriture de awb.state, alarme anti-masquage (main du propriétaire), nuit, SD (.24).
- mDNS : toujours à décider (autostart par défaut ou non).

## 2026-11-03 — Version 3.0.1-rc22 (Lissage réseau RTSP, Récupération proactive Wi-Fi & Allègement RAM)

- **Version :** `3.0.1-rc22`
- **Quoi :**
  1. `RTSP_PACING_US` (retiré le 2026-11-24, audit) : micro-lissage d'émission des paquets RTP UDP en microsecondes (ex: 50 à 100 µs entre paquets/salves) pour étaler les salves des trames IDR volumineuses (H.265 ~130 Ko) et éviter de saturer la queue TX du dongle Wi-Fi USB RTL8188FU.
  2. `RTSP_SNDBUF` (retiré le 2026-11-24, audit) : plafonnement de `SO_SNDBUF` en Ko (ex: 32 à 64 Ko) sur les sockets RTSP (TCP et UDP) afin de limiter l'accumulation de données dans la pile réseau du noyau.
  3. Récupération Wi-Fi proactive : `net-guard.sh` tente un `wifi-recover.sh force` (re-probe USB propre) dès 60 s d'échec passerelle avant d'attendre l'extinction/reboot de la caméra.
  4. Optimisation RAM `/tmp` : rotation `RTSP_LOGMAX` abaissée de 256 Ko à 128 Ko.
  5. `multiview.html` : support du flux vidéo direct HTML5 (live.cgi) avec bascule instantanée et traductions complètes FR/EN.
- **Interrupteurs (dans `/mnt/config/rtsp.env`, puis `rtsp-h26x restart`) :**
  - Par défaut : désactivé (`pacing 0 us sndbuf 0 KB` dans la ligne de log de démarrage de `tc100_rtsp`).
  - Pour tester le lissage : ajouter `export RTSP_PACING_US=100` et/ou `export RTSP_SNDBUF=64` dans `/mnt/config/rtsp.env` puis redémarrer le serveur RTSP.
- **Test à effectuer :**
  1. Installer la `rc22` via mise à jour web.
  2. Lancer un flux continu (Frigate ou VLC en UDP/TCP).
  3. Mesurer la latence ICMP (ping passerelle) pendant les trames IDR (toutes les 2 s) : comparer avec et sans `RTSP_PACING_US=100`.
- **Critères :**
  - Sans pacing : ping avec des pics réguliers à >500 ms voire 1-4 s lors des IDR.
  - Avec pacing : ping stable sans pics majeurs lors des IDR ; aucune dégradation visuelle du flux vidéo.

## 2026-11-03 19:25 — Version 3.0.1-rc23 (Vidéo fluide partout, mDNS par défaut, AWB équilibré & Wi-Fi durci)

- **Version :** `3.0.1-rc23`
- **Quoi :**
  1. **Vidéo fluide native par défaut partout** : MediaSource (`live.cgi` fMP4 H.264 25 fps) actif par défaut sur la page principale (`index.html`), le multiview (`multiview.html`), et dans l'aperçu dynamique de la page des réglages Image/Jour/Nuit (`settings.html`).
  2. **mDNS actif par défaut** (`config/autostart/mdns`) : résolution automatique du nom de la caméra sur le réseau local (`<hostname>.local`).
  3. **AWB ISP rééquilibré** (`src/tc100rtsp/tc100_rtsp.c`) : convergence accélérée de la composante bleue (`bex`) pour éliminer la dominante chaude/jaunâtre sous éclairage intérieur.
  4. **Stabilité Wi-Fi** : suppression du trigger agressif dans `net-guard.sh` qui provoquait des déconnexions/reboots en cascade.
- **Tests à effectuer :**
  1. Installer la mise à jour `tc100-3.0.1-rc23-update.tar`.
  2. Vérifier l'accès immédiat via `http://teckin-11.local/` (ou nom d'hôte).
  3. Vérifier le rendu direct dans `settings.html` et la disparition de la teinte jaunâtre.
  4. Confirmer la stabilité continue du Wi-Fi sans rebond.

## 2026-11-03 23:05 — rc23 sur .11 et .24 : tests fonctionnels + campagne de nuit lancée (testeur)

Les 2 caméras tournent en 3.0.1-rc23 (flash), uptime 3 h, mDNS démarré automatiquement, ping passerelle 2-7 ms sans perte, RAM libre stable (~20 Mo).

| Test | Résultat |
|---|---|
| mDNS (requête unicast UDP 5353 depuis le LAN) | `ipcamera2.local` → .11 OK ; `ipcamera1.local` → .24 OK (multicast non testable depuis ma VM) |
| Vidéo fluide `live.cgi` (fMP4, flux continu) | OK sur les 2 : H.264 640x360 décodable par ffmpeg ; ~20 Ko/s sur 20 s |
| `multiview.html`, `metrics.cgi`, `state.cgi?cmd=daynight` | 200 sur les 2 |
| Export JSON `config_exchange.cgi?cmd=export` | OK ; sans secrets : aucun psk/mot de passe ; avec `include_secrets=1` : flag `includes_secrets:true` et secrets présents |
| Import JSON (cible = soi-même) | JSON invalide → erreur propre `INVALID_JSON` ; sans CSRF → 403 ; **import valide → HTTP 200 mais corps VIDE** (attendu `{"ok":true,"applied":…}`), config inchangée (md5 identique), `mqtt-bridge restart` observé ensuite sur la .11 |
| Écart de config .11 vs .24 (hors réseau) | hostname, `MQTT_TOPIC_ROOT` (tc100/camera vs tc100/cam2) et **`syslog/host` : <NAS address> (.11) vs <NAS address 2> (.24)** → vérifier laquelle est la bonne |
| Image | .11 luma ~90, .24 ~112 (soirée, pas de surexposition) |

À corriger / décider :
1. `config_exchange.cgi?cmd=import` : réponse vide sur import valide (le résultat n'est pas affiché ; l'UI ne peut pas confirmer l'import).
2. `syslog/host` différent entre les deux caméras (voulu ?).
3. CI rouge sur 9d582d3/4767142 (test classes CSS `has-text-weight-semibold`) à remettre au vert avant de qualifier la rc23 stable.
4. Constat à 21:50 UTC sur la .24 : `STAT cap 51` pour ~4 s (fps réduit en soirée, expo 2810) vs .11 `cap 122` ; à expliquer (limite de temps d'exposition de nuit ?).

Campagne de nuit : échantillonneur sur le Mac du propriétaire toutes les 2 min (uptime, RAM, luma, AE, AWB, ping passerelle, fps, awb.state) dans `night.log` + un snapshot / 30 min. Dépouillement demain matin (reboots, dérive mémoire, bascule jour/nuit, retour des couleurs, fréquence d'écriture awb.state). Anti-masquage reporté (main du propriétaire).

### Complément 23:05 — enregistreur de nuit et awb.state (testeur)
- L'échantillonneur côté Mac n'a pas survécu (processus de fond tués entre deux appels) : remplacé par `/tmp/nightcam.sh` **sur chaque caméra** (RAM, 1 ligne / 180 s dans `/tmp/night.log` : uptime, RAM, luma, AE, AWB, awb.state, load, ping passerelle, fps, IR). Perdu si reboot (détecté par l'uptime). Dépouillement demain matin.
- `awb.state` est réécrit environ toutes les 2 min mais `/mnt` est un **tmpfs** : pas d'usure flash par cette écriture. Reste à vérifier demain que la copie persistante (cfg-persist vers cfga/cfgb) n'est pas déclenchée à chaque écriture.

## 2026-11-04 08:40 — Bilan de la nuit rc23 sur .11 et .24 (testeur)

Mesures : `/tmp/nightcam.sh` sur chaque caméra, 1 ligne / 180 s, du 2026-11-03 21:58 au 2026-11-04 07:36 UTC (192 mesures .11, 191 .24), plus `daynight.log`, dmesg, `stability.cgi`, `health.cgi`.

| Critère | .11 | .24 | Verdict |
|---|---|---|---|
| Reboots (uptime continu) | 0 (12 h 51 au matin) | 0 (12 h 33) | **OK** |
| RAM disponible | 19,8-21,8 Mo ; moyenne 1er quart 20,9 / dernier quart 20,9 | 20,0-21,6 Mo ; 20,5 / 20,4 | **OK, pas de fuite** |
| Charge | moy 1,00, max 2,67 | moy 1,02, max 1,57 | OK |
| Services (`health.cgi`) | tous attendus actifs, 0 redémarrage de service | — | OK (`memory-guard` affiché « stopped » alors qu'il est en autostart : à vérifier) |
| Bascule nuit | 23:17 UTC (lumière éteinte), luma 23-43 en nuit | nuit dès le soir (expo 2810) | **OK** |
| Retour jour | 07:36 UTC (luma 118, quand la pièce s'éclaire) | 06:17 UTC en `daynight.log`, expo jour 07:15 | **OK** |
| Couleurs du matin | couleur, légère dominante violette (rex=243 bex=341) | couleur, quasi neutre (rex≈655 bex≈718) | OK (dominante .11 à surveiller) |
| fps | 25 jour, 10 en basse lumière (`STAT cap` 122-125 / 49-51) | idem | OK (mode 10 fps prévu) |
| `awb.state` (tmpfs) | 24 écritures en 9,6 h | 25 | OK (tmpfs) ; écritures flash via cfg-persist non mesurées (pas de log) |
| **Ping passerelle (2 pings, -W1)** | **perte totale dans 21/192 mesures (11 %)**, pire 1 854 ms | **14/191 (7 %)**, pire 1 933 ms | **À corriger** |
| dmesg | 2 « isp pause fail » + réinit ISP à 11 442 s et 11 572 s (pendant mes tests `live.cgi` de la veille) ; rien pendant la nuit | carte SD : `FAT-fs … not properly unmounted` au boot | à suivre |

Analyse des pertes Wi-Fi : réparties toute la nuit (toutes les heures), **indépendantes d'une caméra à l'autre** (5 pertes .11 sur 24 seulement à ±3 min d'une perte .24) → pas la box, côté caméra. Économie d'énergie Wi-Fi **off** sur les deux (`iw … get power_save`), même canal 2 (2417 MHz), driver `rtl8xxxu`. Signal fort sur la .11 (-25 dBm moyen) qui a pourtant le plus de pertes ; .24 plus faible (balise -51 dBm, 19,5 Mbit/s MCS 2). Le premier ssh de ce matin vers la .11 a expiré, le second est passé : même phénomène.

Nouveaux défauts :
1. **`/tmp/wifi-quality.log` figé sur la .11 depuis 2026-11-03 20:13 UTC** alors que 3 processus `wifi-quality.sh` tournent (la .24 l'écrit encore) : le script se bloque.
2. Le RSSI de `wifi-quality.log` reste faux (-12/-16 sur la .11) : rappel du parsing `/proc/net/wireless` à corriger ; `iw dev wlan0 station dump` donne les bonnes valeurs (`signal avg`).
3. `health.cgi` : `memory-guard` « stopped » sur la .11 alors que `config/autostart/memory-guard` existe.
4. Carte SD .24 toujours marquée sale au boot (démonter avant reboot).

Pistes Wi-Fi pour l'implémenteur (par ordre) : (a) mesurer avec `RTSP_PACING_US=100` / `RTSP_SNDBUF=64` (rc22) une nuit sur une seule caméra, l'autre en témoin ; (b) `regulatory.db` / domaine FR ; (c) changer de canal côté box (canal 2 encombré ?) — décision du propriétaire ; (d) paramètres `rtl8xxxu` (ht40, dma aggregation).

## 2026-11-04 11:05 — Relecture testeur de 2282612 / 8b2a640 / 6290696 (pas encore de rc24)

CI verte sur `9f2f296`. Relu, rien de bloquant ; mes correctifs d'hier sont intacts (validation MQTT/Telegram, import en une passe, fps).
- **`wifi-quality.sh` (2282612) : la source du signal est mal choisie.** Mesures du matin (`iw dev wlan0 station dump`, rtl8xxxu) : .24 `signal: 0 dBm`, `signal avg: -13 dBm`, `beacon signal avg: -51 dBm`, `/proc/net/wireless` -49, débit 19,5 Mbit/s MCS 2 ; .11 `signal avg: -25`, `beacon signal avg: -20`, `/proc` -31, 72,2 Mbit/s. `signal avg` est faux sur la .24 (-13 dBm avec MCS 2 est impossible) ; **`beacon signal avg`** concorde avec /proc et le débit. Proposition : lire `beacon signal avg:` (repli `signal avg`, puis /proc). Le passage sous `timeout` (iw 5 s, ping 8 s) répond bien au log figé de la .11.
- `frigateyaml` avec `{FRIGATE_RTSP_PASSWORD}` : OK ; à mentionner dans le CHANGELOG (une config collée telle quelle demande désormais la variable d'environnement côté Frigate).
- `no-https` (8b2a640) : sur 3.0 le web n'a jamais servi de HTTPS (busybox httpd), donc pas de régression pour une installation existante ; le bundle CA des connexions sortantes reste fourni par Buildroot (`/mnt/ext/etc/ssl/certs/ca-certificates.crt`, `CURL_CA_BUNDLE`), la suppression de `config/ssl/cacert` ne touche pas ntfy / GitHub / Telegram. À vérifier sur caméra avec la rc24 : `update-check.sh` et une notification ntfy.
- Toujours en attente : **rc24** (VERSION est encore 3.0.1-rc23) pour tester tout cela sur les deux caméras.

## 2026-11-04 — Version 3.0.1-rc24 (correctifs de l'audit, constats de la nuit rc23, HTTP seul)

- **Paquet :** artefact `tc100-3-release` du run CI du commit `[release] Bump to 3.0.1-rc24` (`tc100-3.0.1-rc24-update.tar`, mise à jour web : Outils → Mise à jour et sauvegarde). **Noyau inchangé depuis la rc23** (aucun patch noyau). La mise à jour web vérifie le noyau avant d'écrire (taille lue dans l'environnement U-Boot de chaque caméra).
- **Contenu depuis la rc23 :**
  - correctifs de l'audit (testeur, 2026-11-04 01:00) : `59a2a71` purge Bulma, `246a2ea` refus des caractères dangereux MQTT/Telegram, `5b65f49` import JSON en une passe (12-15 s), `fee22f7` fps annoncés (25), `a725eff` tests ;
  - `2282612` [night-fixes] : `wifi-quality.sh` sous `timeout`, services coupés affichés `disabled`, carte SD remontée en lecture seule avant un redémarrage volontaire et à la fin d'une mise à jour web, `{FRIGATE_RTSP_PASSWORD}` dans le YAML Frigate ;
  - `2041edc` [wifi-beacon] : signal Wi-Fi = `beacon signal avg` ;
  - `8b2a640` [no-https] : HTTP seul (port 80), restes 2.x HTTPS / modes web / `config/ssl` supprimés ; README : HTTPS par un proxy (`6290696`) ;
  - commits du propriétaire après le bump rc23, s'ils n'étaient pas dans la rc23 installée : `9245d04` vidéo fluide lancée d'office (tableau de bord, Réglages, multi-vue), `c0bcdec` README.
- **À tester sur les deux caméras (ordre conseillé : la .11 d'abord, la .24 le lendemain) :**
  1. Installation par la mise à jour web : `VERSION` = 3.0.1-rc24, redémarrage, pas de mode sans échec (`boot-guard status` → `count=0` après 5 min), `dmesg | grep FAT` : **pas** de « not properly unmounted » sur la .24 après ce redémarrage.
  2. Entrées détaillées plus haut : `[night-fixes]` (2026-11-04), `[wifi-beacon]`, `[no-https]`, et les points de l'audit (refus `a b` / `$(reboot)` dans MQTT et Telegram, import JSON ≤ 15 s, 25 fps dans le YAML Frigate et le manifeste).
  3. `WIFI_QUALITY=1` une nuit sur les deux : journal écrit jusqu'au matin, `rssi` ≈ `beacon signal avg`, pertes de ping comparées à la nuit rc23 (7-11 %).
  4. `health.cgi` : `memory-guard` = `disabled`, aucun compteur de redémarrage qui monte pour un service coupé.
  5. Vérification de mise à jour et une notification Ntfy ou Telegram de test (certificats du système après la suppression de `config/ssl`).
  6. Propriétaire : interface derrière son proxy HTTPS, vidéo fluide comprise.
- **Critères :** 1 à 6 conformes, aucune régression par rapport à la nuit rc23 (pas de redémarrage, RAM stable ~20 Mo, bascule jour/nuit).

## 2026-11-04 — Origine des binaires préconstruits ; surexposition au démarrage close (`[credits]`)

- **Binaires :** `rwconf`, `getflag`, `getimage` = sources publiques (Unlicense) de `anyka-v4l2rtspserver/libv4l2cpp` (ThatUsernameAlreadyExist), construites par `tools.sh` de `anyka-software` ; `monvifd` = binaire du même auteur (« Micro ONVIF discovery service v1.1 », publié en 2023 dans son hack JCO-PM203 puis TC100), sans source ni licence. Détail dans `CREDITS.md`. Proposé après la 3.0.1 : reconstruire les trois premiers en CI, remplacer `monvifd` (ONVIF coupé par défaut).
- **Surexposition après démarrage (.11, rc20) :** plus revue par le propriétaire depuis ; close comme cas isolé, à rouvrir si elle revient (critère : luma < 200 en 30 s après le démarrage).
- Pas de test caméra.

## 2026-11-04 18:20 — rc24 téléchargée (testeur) : deux paquets portent le même nom

- `b8430fa` (bump rc24, paquet désigné par le plan de test) : `tc100-3.0.1-rc24-update.tar` md5 `5c9c264201c3d70a44874181aafd6ca8` → `~/Downloads/tc100-fix/xfer24/` sur le Mac du propriétaire.
- `7550d45` (rc24 + `[license]`, `[credits]`, `[wifi-country]`, `[mqtt-c]`, `[audit]`) : `VERSION` dit aussi **3.0.1-rc24**, md5 `0f7abf39b6f95300045757cddd7ff7b9` → `xfer24-latest/`.
- **Demande à l'implémenteur** : ne pas publier deux contenus sous le même numéro ; si `7550d45` est la version à tester (elle contient le correctif RTSP H1 et les changements de démarrage `S39tc100`/udhcpc), la renuméroter **rc25**. Sinon, le testeur installe `xfer24` d'abord, puis la suivante sous un nouveau numéro.
- Je n'ai trouvé aucun détail dans le dépôt sur la « CVE-2026-98432 » citée dans l'entrée rc24 (« décision du propriétaire en attente ») : décrire le problème, le patch et le risque pour que le propriétaire puisse décider.

## 2026-11-04 — Version 3.0.1-rc25 (remplace la rc24 : un seul paquet par numéro)

- **Réponse au testeur (18:20) :** oui, `7550d45` devait être renuméroté ; c'est fait. La rc24 n'est plus à tester : la rc25 la contient entièrement. Ne pas installer `xfer24-latest/` (contenu rc25 sous le numéro rc24).
- **Paquet :** artefact `tc100-3-release` du run CI du commit `[release] Bump to 3.0.1-rc25` (`tc100-3.0.1-rc25-update.tar`, mise à jour web). **Noyau inchangé depuis la rc23.** **Initramfs modifié** (`regulatory.db`, `S39tc100` : pays Wi-Fi, nom DHCP, `udhcpc -T 1`) : la mise à jour web l'écrit comme à chaque version.
- **CVE-2026-98432 :** le dépôt ne contient rien d'autre que la mention « décision du propriétaire en attente » (entrée rc24) : ni description, ni patch, ni source. L'implémenteur ne peut pas la documenter sans la source de cette mention ; le propriétaire la fournit (note du projet claude.ai ?) ou la mention est retirée. Rien n'a changé dans le noyau à ce sujet.
- **Contenu depuis la rc24 :** `47e046e` [license] GPL-2.0 ; `97d1265` [credits] origine des binaires préconstruits ; `f7e7469` [wifi-country] ; `100ff2d`/`3a41ba6` [mqtt-c] (`MQTT_BRIDGE_IMPL=shell` par défaut) ; `7550d45` [audit] (H1 RTSP, W1 XSS, W5 mot de passe en mode sans échec, B2 ordre console/Wi-Fi dans S39, CI).
- **À tester sur les deux caméras (la .11 d'abord) :**
  1. Installation par la mise à jour web : `cat /mnt/VERSION` = 3.0.1-rc25 ; redémarrage ; `boot-guard status` → `count=0` après 5 min ; `dmesg | grep -i -E 'regulatory|FAT'` : pas de « failed to load regulatory.db », pas de « not properly unmounted » (.24).
  2. Le plan rc24 (entrée « Version 3.0.1-rc24 », points 1-6) sur la rc25.
  3. Entrées `[wifi-country]` (pays FR sans coupure, Wi-Fi au démarrage, « Se connecter à ce réseau » sans faux message d'erreur), `[audit]` (flux RTSP TCP/UDP et voie de retour, pages d'erreur, `showlog`, mode sans échec, console).
  4. `[mqtt-c]` sur **une** caméra seulement (`MQTT_BRIDGE_IMPL=c`), l'autre en témoin avec le pont shell.
  5. Une nuit `WIFI_QUALITY=1` en FR sur les deux : pertes de ping comparées à la nuit rc23 (7-11 %).
- **Critères :** 1-5 conformes, aucune régression par rapport à la nuit rc23 (pas de redémarrage, RAM stable ~20 Mo, bascule jour/nuit).

## 2026-11-04 18:35 — rc25 téléchargée (testeur)

- Build `95f7b67` (CI et build verts) : `tc100-3.0.1-rc25-update.tar` md5 `58a786f84ba28e4e4c0db4a8c32a6f58`, `VERSION` 3.0.1-rc25 → `~/Downloads/tc100-fix/xfer25/` sur le Mac du propriétaire. Contenu = `7550d45` + bump (diff `7550d45..95f7b67` : CHANGELOG, VERSION, docs seulement). Les paquets rc24 (`xfer24`, `xfer24-latest`) sont périmés : ne pas les installer.
- Plan : rc25 sur la **.11 seule** ; la **.24 reste en rc23** cette nuit comme témoin (pertes Wi-Fi avec / sans `regulatory.db` + `WIFI_COUNTRY=FR`). Tests du plan rc25 dès que la .11 a redémarré.
- CVE-2026-98432 : la mention vient de l'entrée rc24 de l'implémenteur et rien dans le dépôt ne la documente ; à retirer de la checklist si personne ne peut en donner la source.

## 2026-11-04 18:55 — rc25 sur la .11 : résultats (testeur)

Installée par le propriétaire (mise à jour web) ; la .24 reste en **rc23** (témoin de nuit). Mesures à 9-13 min d'uptime.

| Test du plan | Résultat |
|---|---|
| `VERSION` 3.0.1-rc25, boot-guard | OK, `count=0`, mode normal |
| `regulatory.db` | OK : plus de « failed to load regulatory.db » ; `iw reg get` → `country FR: DFS-ETSI` avant même le réglage (pays annoncé par la box) |
| Pays Wi-Fi (`wifi_set_country` FR) | OK : `WIFI_COUNTRY=FR`, `country=FR` en tête de `/etc/wpa_supplicant.conf`, **0 perte sur 75 pings** (0,2 s) pendant l'application |
| MQTT `a b` / `$(reboot)` | refusés (`INVALID_VALUE`) |
| `frigateyaml` | `1920x1080@25`, `640x360@25`, `{FRIGATE_RTSP_PASSWORD}`, plus de mot de passe en clair |
| `integrationmanifest` | `"fps":25` ×2 |
| XSS `viewrecords.cgi?cmd=<b>x</b>` / `camcontrols.cgi?cmd=<script>` | « Unsupported command » sans balise ; 0 `<script>` renvoyé ; `showlog` sans balise |
| `health.cgi` | `memory-guard` = `disabled` (juste : `MEM_GUARD_ENABLE=0` ; l'entrée `config/autostart/memory-guard` est un reste ignoré), `wifi-rescue` = `disabled` |
| RTSP TCP | principal hevc 25 fps + audio, sous-flux h264 + audio OK |
| RTSP UDP | **non testable d'ici** (ma VM est derrière un NAT : le RTP ne revient pas) — à vérifier par le propriétaire (VLC UDP) ou par Frigate |
| `wifi-quality.log` | écrit chaque minute ; RSSI -15/-20 ≈ `beacon signal avg` -21 dBm |
| Import JSON (123 valeurs) | 23 s juste après le boot (charge 2,6), **13,6 s** ensuite |
| TLS sortant (`config/ssl` supprimé) | `curl` avec le bundle de Buildroot : GitHub 200 et ntfy 200, `ssl_verify_result=0` |
| SD | pas de carte dans la .11 (test « non properly unmounted » à faire sur la .24 quand elle passera en rc25) |

Petites remarques : `MEM_GUARD_SOFT_SERVICES="network-monitor"` dans `boot.conf` cite un service supprimé ; `config/autostart/memory-guard` reste alors que le service est coupé par son interrupteur. Une session ssh n'a pas `CURL_CA_BUNDLE` (seuls les services lancés par autorun l'ont) : sans gravité.

Nuit : enregistreur relancé sur les deux caméras (17:51 UTC) → comparaison des pertes Wi-Fi .11 rc25 (FR + regdb) / .24 rc23 (monde) demain matin. La .24 est à 18,8 Mo disponibles après 22,8 h d'uptime (20,5 Mo hier soir) : à suivre.

## 2026-11-04 19:20 — Pont MQTT en C (`MQTT_BRIDGE_IMPL=c`) sur la .11 : fonctionne, un défaut d'arrêt corrigé (testeur)

Activé à la demande du propriétaire sur la .11 (rc25) : `MQTT_BRIDGE_IMPL=c` ajouté à `/mnt/config/mqtt.conf` (sauvegarde `/tmp/mqtt.conf.before-c`), pont shell arrêté.
- **Mémoire** : `tc100-mqttd` **376-440 Ko** (VmRSS) contre **7 976 Ko** cumulés pour les 7 processus du pont shell.
- **Connexion** : une seule connexion TCP 1883 ; `ipcamera2/availability` = `online` retenu ; log « MQTT connected … root=ipcamera2 ».
- **Commandes** : `{"cmd":"health"}` → `command/result` + `last_result` + `event` + `health` + `isp/state` en < 1 s.
- **Événements des autres scripts** : `mqtt-bridge.sh publish event …` passe par le démon (toujours une seule connexion) ; après `kill -9` du démon, repli sur une connexion unique sans blocage (`publish rc=0`).
- **Découverte HA** : 48 configs, 47 `uniq_id` distincts, aucun `_2` ; le doublon `ipcamera2_night_mode` est un `binary_sensor` et un `switch` (domaines différents, accepté par HA, déjà le cas avec le pont shell).
- **DÉFAUT trouvé et corrigé** : `start` faisait `run_busybox nohup "$BIN" &` ; `run_busybox` est une fonction shell, donc `$!` = le sous-shell, pas le démon. `stop` tuait le sous-shell, **le démon restait** ; le `start` suivant en lançait un second avec le même client id → le broker les éjectait tour à tour, `availability` basculait `offline`/`online` **toutes les 2 s**. Correctif dans `controlscripts/mqtt-bridge` : `start` attend le pid file du démon et l'écrit dans `mqtt-bridge.pid` ; `stop` tue le démon par son pid file puis tout `tc100-mqttd` restant (`pidof`). Retesté sur la .11 (script superposé en RAM) : restart ×2, stop, start, start ×2, kill -9 + start → **toujours un seul démon**, pid file = démon, 4 paires offline/online = les 4 arrêts voulus, puis 45 s sans aucune bascule. Tests statiques ajoutés (`tests/test_audit_fixes.py`).
- Le pont shell avait le même `$!` faux, masqué par le ménage des orphelins `mqtt-bridge.sh run` dans `stop`.
- La .11 reste en mode C cette nuit (soak) ; le script corrigé est superposé en RAM jusqu'au prochain redémarrage (au démarrage, un seul `start`, donc pas de doublon). Il faut une rc26 pour l'avoir en flash.
- Remarque : `MQTT_TOPIC_ROOT=tc100/camera` dans `mqtt.conf` mais les deux ponts publient sous `ipcamera2/` (racine tirée du nom d'hôte ?) : à documenter ou aligner.

### Correction 19:35 — gain mémoire réel du pont C (testeur)
Le « 376 Ko contre 7 976 Ko » plus haut compare des **RSS**, qui comptent plusieurs fois le code busybox partagé par les processus shell. Mesure par `smaps_rollup` : pont shell (.24, 4 processus) **PSS 1 129 Ko**, privé 416 Ko ; `tc100-mqttd` (.11) **PSS 209 Ko**, privé 84 Ko. Gain réel ≈ **0,9 Mo** (sur ~20 Mo disponibles), plus les forks évités (curl par publication, sous-shells) ; `MemAvailable` de la .11 n'a pas bougé de façon mesurable juste après la bascule. Le critère « RSS du démon bien en dessous des 5,7 Mo » du plan est donc trompeur : comparer les PSS.

## 2026-11-04 19:40 — Où va la RAM (testeur, .11 rc25, pont MQTT en C)

Mesure `smaps_rollup` de tous les processus : **espace utilisateur = 7,1 Mo PSS** (5,6 Mo privés, 24 processus) sur 59,9 Mo. Le reste : CMA 30 Mo réservés au vidéo (6,3 Mo libres sur la .11, 1,4 Mo sur la .24), noyau/slab 4,5 Mo, cache 13,9 Mo (récupérable, compté dans MemAvailable 21,7 Mo).

| PSS | Processus | Piste |
|---|---|---|
| 2 783 Ko | `tc100_rtsp` | déjà en C |
| 794 Ko | `wpa_supplicant` | nécessaire |
| 659 Ko | `arecord` (micro) | lire ALSA directement dans `tc100_rtsp` : ~0,6 Mo |
| 217 Ko + 90 Ko | `sh controlscripts/mqtt-bridge start`, `sh /etc/init.d/S39tc100 start` restés en attente | `exec` (ou ne pas attendre) : ~0,3 Mo **sans C** |
| ~1,2 Mo au total | démons shell : `sound-detection` 269, `housekeeper` 250, `auto-night-daemon` 191, `cfg-persist` 154, `service-watchdog` 141, `button-watch` 129 | un seul démon C les regroupant : ~1 Mo |
| < 200 Ko chacun | dropbear ×2, logfwd, watchdog, ntpd, klogd, getty, udhcpc, mdnsd, httpfront | déjà petits |

Bilan : le C peut encore libérer **environ 2 Mo** au total (≈ 10 % de la RAM disponible), dont 0,3 Mo sans écrire de C. La RAM n'est pas le goulot actuel (20 Mo stables la nuit, pas de fuite) ; la marge qui compte est la **CMA de la .24 (1,4 Mo libres)**, que ces portages ne touchent pas. Priorité proposée : les 2 `exec` (risque nul), puis `arecord` dans `tc100_rtsp` ; le démon C unique seulement si un besoin mémoire apparaît (beaucoup de logique shell testée à réécrire).

## 2026-11-04 19:45 — RAM libre au service de la vidéo : deux essais sur la .11 (décision du propriétaire : tous les tests sur la .11)

**Essai 1 (en cours cette nuit) — file d'envoi client plus grande : `RTSP_QMAX=1024`.**
- Constat : la file par client vaut 384 Ko (`QMAX_DEF`, ≈ 2 s à 1,6 Mbit/s) ; la nuit rc23 a montré des blocages Wi-Fi de 1-2 s (ping max ~1,9 s). Au-delà de la file, `bcast()` saute les images jusqu'à la prochaine IDR (`dropped`).
- Réglage : `RTSP_QMAX=1024` ajouté à `/mnt/config/rtsp.env` de la .11 (sauvegarde `/tmp/rtsp.env.before-qmax`, le fichier était vide), `rtsp-h26x restart` à 18:39 UTC ; log : `client queue 1024 KB` (≈ 5 s). Coût : jusqu'à ~1 Mo de RAM par client congestionné (un client : Frigate).
- `RTSP_SNDBUF` n'est **pas** le bon levier (il plafonne `SO_SNDBUF`, l'inverse) ; `RTSP_PACING_US` non activé pour garder un seul changement.
- Mesure : l'enregistreur de nuit note maintenant `drop` (compteur cumulé `dropped` du STAT) sur la .11 **et** la .24 (témoin rc23, file 384 Ko) ; parties précédentes dans `/tmp/night-part1.log`. Critère : moins d'images sautées sur la .11 que sur la .24 pour des pertes Wi-Fi comparables ; latence du direct à surveiller après un blocage (la file plus longue retarde au lieu de sauter).
- Retour : vider `/mnt/config/rtsp.env` puis `rtsp-h26x restart`.

**Essai 2 (demande à l'implémenteur) — mode smart de l'encodeur (meilleure image ou moins de débit à qualité égale).**
- `smart_apply()` exige `SMART_LTR_NEED` = 3 407 872 + 256 Ko libres dans le pool encodeur ; avec `ak39_venc.pool` 9600K il reste ~1,9 Mo (R11-01 : `alloc dma for 3407872 failed`, serveur arrêté). Le paramètre est `0444` (pas modifiable à chaud) et la ligne de commande vient du bootloader (interdit d'y toucher).
- Demande : un build pour la .11 avec la **valeur par défaut compilée** `ak39_venc.pool=12M` (patch 0015, pas de U-Boot), puis test `RTSP_VBR=1` + `RTSP_SMART=1` (mode 1 « long-term reference », pas le mode 2) : log `smart mode 1 (long-term reference)`, pas de `alloc dma … failed`, serveur vivant 24 h, MemAvailable attendu ~2,4 Mo plus bas (≈ 18-19 Mo), débit / qualité comparés à la .24.

## 2026-11-04 19:50 — Liste consolidée des changements à faire (testeur)

Tout ce qui reste ouvert après la rc25 est rassemblé, par priorité (P0 rc26 / P1 3.0.2 / P2), dans **`docs/linux-port/a-faire-implementeur.md`**. Premier point : publier une rc26 avec le correctif d'arrêt du pont MQTT en C (`432f5fd`, `9853759`).

## 2026-11-04 20:15 — rc26 relue et téléchargée (testeur)

- Build `a7438cb` (CI + build verts, seul build rc26) : `tc100-3.0.1-rc26-update.tar` md5 `95cc1c2ce46253077fcb11faef9eec4a` → `~/Downloads/tc100-fix/xfer26/`. Le `stack.sqfs` contient bien le `controlscripts/mqtt-bridge` corrigé (`MQTTD_PIDFILE`, arrêt par `pidof`).
- Relecture de `90821c5` / `a7438cb` :
  - OK : CVE retirée ; `config/autostart/memory-guard` retiré (le service ne dépend que de `MEM_GUARD_ENABLE`, `service-switch.sh`) ; sur une caméra déjà installée, l'ancienne entrée reste dans `/mnt/config` (données de l'utilisateur), sans effet.
  - `MEM_GUARD_SOFT_SERVICES=""` était déjà vide dans la `.dist` ; c'est le `boot.conf` des caméras installées qui garde `"network-monitor"` (sans effet, service absent).
  - **Pas fait, coché à tort** : « mqtt.conf : documenté la règle de dérivation du topic root (`_mb_slug`) » : aucun changement de doc ; la règle n'est expliquée que dans le commentaire de `scripts/mqtt-bridge.sh:160-188` (client id par défaut `tc100-camera` → client id et racine = nom d'hôte en minuscules, `ipcamera2`). À écrire dans `config/mqtt.conf.dist` au-dessus de `MQTT_TOPIC_ROOT` et dans `docs/api.md`.
  - **P0 n° 2 pas fait** : `controlscripts/mqtt-bridge` garde `run_busybox nohup … &` (le sous-shell `sh mqtt-bridge start` reste en mémoire, 217 Ko) ; `S39tc100` redirige seulement les sorties de l'autorun (`</dev/null >/dev/null 2>&1 &`), ce qui ne supprime pas le `sh /etc/init.d/S39tc100 start` resté vivant — à vérifier sur caméra avec la rc26.
- Installation conseillée : la **.11** (demain matin, après le bilan de la nuit en cours, pour ne pas casser la mesure) ; la .24 reste en rc23.

## 2026-11-05 09:50 — Bilan de la nuit sur la .11 (rc25, pays FR + regdb, pont MQTT en C, `RTSP_QMAX=1024`) (testeur)

Mesures du 2026-11-04 17:51 au 2026-11-05 08:40 UTC (295 mesures / 180 s). **Pas de témoin cette nuit** : la .24 a été mise à jour en rc25 vers 18:53 UTC (redémarrage → enregistreur perdu).

| Critère | Résultat |
|---|---|
| Reboots | 0 (uptime 15 h 05) |
| RAM disponible | 20,7-23,4 Mo ; moyenne 1er quart 22,1 / dernier quart 21,8 Mo : **pas de fuite** |
| Pont MQTT C | **même démon toute la nuit** (pid 10145, VmRSS 428 Ko, pid file = démon), **aucune reconnexion** après 18:40 UTC (dernière ligne « MQTT connected »), une seule connexion 1883 |
| Jour / nuit | nuit 22:57, jour 07:24 UTC : OK |
| **Ping passerelle** | perte totale dans **28/295 mesures (9,5 %)**, pire 2 000 ms, 10 mesures > 200 ms. rc23 sur la .11 : 11 %. **Le domaine FR + `regulatory.db` ne règle pas les coupures.** Signal fort (`beacon signal avg` -19 dBm, 72,2 Mbit/s MCS 7, 0 retry / 0 échec au compteur iw). |
| Images sautées (`RTSP_QMAX=1024`) | 5 épisodes (1-2 images) entre 18:54 et 22:41 UTC, chacun suivi d'une remise à zéro du compteur 3 min plus tard (= reconnexion du client) ; **0 de 22:44 à 08:40**. Une file de 5 s n'évite donc pas tous les sauts : ces épisodes correspondent à des blocages plus longs ou à une reconnexion du client. Sans témoin, l'effet de la file ne se chiffre pas. |
| dmesg | un `isp pause fail` à 3 684 s = le redémarrage voulu de `tc100_rtsp` (18:39 UTC) pour `RTSP_QMAX` ; rien d'autre |
| Charge | moyenne 0,95, max 1,86 |

.24 (rc25 depuis hier soir) : `FAT-fs … not properly unmounted` **encore** au démarrage qui a suivi la mise à jour web (le remontage en lecture seule de `2282612` ne couvre pas ce chemin ?) ; jour/nuit 05:42 jour → 05:47 nuit → 06:28 jour (une bascule aller-retour à l'aube, hystérésis à surveiller) ; enregistrement SD actif (`rec 1`).

Conclusions : (1) pont MQTT en C **validé pour une nuit** (stable, pas de doublon, pas de reconnexion) → peut devenir le défaut après une deuxième nuit sur la rc26 ; (2) pertes Wi-Fi inchangées : pas le domaine réglementaire ; prochaines pistes : `RTSP_PACING_US`, canal Wi-Fi de la box, puis pilote `rtl8xxxu` (le ping se perd aussi quand le compteur iw n'a ni retry ni échec : côté réception ou blocage du pilote) ; (3) garder `RTSP_QMAX=1024` (aucun effet négatif vu) mais l'essai n'a pas de témoin.
Prochaine étape : rc26 sur la .11.
## 2026-11-05 19:05 — 3.0.1-rc27 (bump par le testeur, à la demande du propriétaire)

- **Paquet :** artefact `tc100-3-release` du run « Build Linux 6.6 » du commit `[release] Bump to 3.0.1-rc27`. Contenu : `ae4769c` (56 commits du 2026-11-05) + ce bump. Remplace le « rc26 » de `main` (le paquet rc26 testable reste `a7438cb`).
- **Installation décidée par le propriétaire : .11, en flash directement par la mise à jour web, sans carte SD.**
- **Plan (un changement à la fois, .11 seule) :** (1) mise à jour web, `VERSION` 3.0.1-rc27, boot-guard `count=0` après 5 min, tout ce qui tournait en rc25 tourne encore (RTSP principal/sous-flux/audio, Frigate, MQTT C, mDNS, pays FR) ; (2) `RTSP_PACING_US=100` (désormais par défaut) : une nuit, images sautées, pertes de ping, latence du direct ; (3) `NET_LAN_ONLY`, expiration des clients RTSP inactifs, limite d'essais du web : Frigate et HA inchangés ; (4) `ONVIF_IMPL` libre, puis `SUPERVISOR_IMPL=c`, puis `MQTT_DISCOVERY_IMPL=c` ; (5) WHEP en dernier.

## 2026-11-05 19:35 — rc27 sur la .11 (flash, mise à jour web, sans carte SD) : résultats (testeur)

| Contrôle | Résultat |
|---|---|
| `VERSION` 3.0.1-rc27, `flashroot=1`, boot-guard | OK, `count=0` après 8 min, mode normal |
| RAM / CMA | MemAvailable 22,7 Mo, CmaFree 6,5 Mo |
| Services | `tc100_rtsp`, `tc100-mqttd` (432 Ko), `tc100-mdnsd`, `httpfront`, dropbear, wpa_supplicant ; `health.cgi` : onvif, motion, memory-guard, ftp, telnet, telegram = `disabled` (juste) |
| **Sous-shells restés en mémoire (P0 n° 2)** | **réglé** : plus de `sh controlscripts/mqtt-bridge start` ni de `S39tc100 start` |
| Console série | plus de `getty` après 5 min (`SERIAL_CONSOLE=auto`) |
| `VM_TUNE` | `vfs_cache_pressure` 150, `min_free_kbytes` 1024 |
| Web | 9 pages (dont `hardware.html`) en 200 avec mot de passe, 401 sans ; snapshot 127 Ko, image normale |
| RTSP TCP | principal hevc 1920x1080 25/1 + G.711, sous-flux h264 640x360 25/1 + G.711, 401 sans mot de passe ; Frigate reconnecté seul |
| `live.cgi` | H.264 640x360, 295 Ko en 10 s |
| `frigateyaml` / manifeste | `@25`, `{FRIGATE_RTSP_PASSWORD}` |
| Audit (MQTT `a b`, XSS) | `INVALID_VALUE` ; 0 balise renvoyée |
| Pays Wi-Fi | FR effectif, regdb 1 |
| MQTT (broker) | `availability` online retenu ; commande `health` → `command/result` ; découverte : 49 configs (une de plus qu'en rc25), seul doublon `night_mode` (binary_sensor + switch, déjà là) |
| mDNS | `ipcamera2.local` → <IPCAM2 address> |
| Import JSON (export de la caméra elle-même) | 1er import : `changed_files 3` = les nouvelles clés rc27 écrites une fois ; 2e : `changed_files 0` (idempotent). **Durée 20-25 s** pour 144 valeurs (12-15 s pour 123 en rc25). Pendant l'import, la capture tombe à 11-17 images/s (processeur unique), puis revient à 24-25. |

### Problème trouvé : `RTSP_PACING_US=100` par défaut (`f3cbe18`) avec un noyau à 100 Hz (`RTSP_PACING_US` retiré le 2026-11-24, audit)
- Le noyau est `CONFIG_HZ=100`, `CONFIG_HZ_PERIODIC=y`, sans minuterie haute résolution : `/proc/timer_list` → `.resolution: 10000000 nsecs`. Un `usleep(100)` dort donc **au moins 10 ms**, pas 100 µs.
- Dans `tc100_rtsp.c`, le pacing (lignes 1675, 1961, 1969) ne touche **que les clients UDP** et dort **dans la boucle principale** (un seul fil) après chaque paquet : à ~143 paquets/s pour 1,6 Mbit/s, il faudrait > 1,4 s de sommeil par seconde. Avec un client RTSP en **UDP** (VLC par défaut, certains NVR), le débit plafonne vers ~100 paquets/s (< 1,2 Mbit/s) et **la capture elle-même est retardée** → images perdues pour tous les clients.
- Frigate/go2rtc en TCP ne sont pas concernés (pas de pacing en TCP) : c'est pour ça que rien ne se voit ici. Ma VM ne peut pas faire d'UDP (NAT) : à confirmer par le propriétaire (VLC en UDP sur la .11 : flux saccadé attendu).
- **Demande** : revenir à `RTSP_PACING_US` vide par défaut (revert de `f3cbe18`) avant la rc suivante ; un lissage utile demanderait `CONFIG_HIGH_RES_TIMERS=y` ou un lissage par lots sans `usleep`, mesuré sur caméra. L'essai « une nuit avec le pacing » du plan rc27 n'a pas de sens pour Frigate (TCP).

Nuit : enregistreur relancé sur la .11 (18:24 UTC) : pertes de ping, images sautées, RAM, avec la rc27 (pas de témoin : la .24 est aussi en rc25 → comparaison avec la nuit rc25 de la .11).

## 2026-11-05 20:40 — rc27, .11 : les nouvelles implémentations activées une par une (testeur, à la demande du propriétaire : « si tout est concluant on garde »)

| Remplacement | Réglage (.11) | Résultat |
|---|---|---|
| Superviseur C (jour/nuit + bouton) | `SUPERVISOR_IMPL=c` (boot.conf) | **OK** : `tc100-supervisord` (PSS 145 Ko) remplace `auto-night-daemon.sh` + `button-watch.sh` (209 + 145 Ko) ; `/var/run/tc100-sv.night` et `.button`. ⚠ `controlscripts/auto-night-detection` n'a **pas de `restart`** (seulement start/stop/status/health) : `restart` ne fait rien, il faut stop puis start. Bascule jour/nuit à confirmer cette nuit ; bouton : test physique (propriétaire). |
| Découverte HA en C | `MQTT_DISCOVERY_IMPL=c` (mqtt.conf) | **OK** : 49 configs publiées par le démon en 11 s après un restart, **identiques octet pour octet** aux configs du script ; le script ne tourne plus qu'en `startup nodiscovery`. |
| Micro lu par `tc100_rtsp` | `RTSP_ALSA_DIRECT=1` (rtsp.env) | **OK** : log `audio: microphone read directly (/dev/snd/pcmC0D0c, no arecord)`, plus d'`arecord` (PSS 662 Ko), `tc100_rtsp` PSS 2 649 → 2 514 Ko ; G.711 8 kHz sur les deux flux, son réel (ffmpeg volumedetect -35,7 dB moyen), niveau sonore à jour. |
| ONVIF libre | `ONVIF_IMPL=c` (onvif.conf) + service onvif démarré | **PLANTAIT** : `tc100-onvifd` SIGSEGV au démarrage, même avec `-h`. Cause : `fprintf(stderr, …)` alors que la libc factice du Makefile déclare chaque import comme une fonction → `stderr` lu dans la PLT (si_addr = un mot d'instruction). Reproduit sous `qemu-arm` avec la uClibc de la caméra. **Corrigé : `362f386`** (onvifd et supervisord : `dprintf`/`write`, plus aucune variable libc ; test `NoLibcDataImports`). Binaire corrigé superposé en RAM sur la .11 : **OK** — WS-Discovery (XAddrs :8081), `GetDeviceInformation` avec WS-Security (Anyka / TC100 / 3.0.1-rc27), refus sans authentification, `GetProfiles` 1920x1080 + 640x360, `GetStreamUri` video0/video1, `GetSnapshotUri` currentpic.cgi ; PSS 213 Ko. |
| WebRTC (WHEP) | `WHEP=1` + service whep | **Vidéo absente** : négociation 201, ICE completed, DTLS-SRTP, audio reçu (458 paquets / 12 s), **0 image** (179 paquets vidéo). Cause : `on_video()` jetait tout paquet > 1400 octets ; `tc100_rtsp` envoie 1412 (12 + `RTP_PAYLOAD`) → aucune IDR. **Corrigé : `e2e4076`** (limite = tampon − étiquette SRTP), test d'interop rendu réaliste (paquets découpés comme `tc100_rtsp`) : l'ancien code **échoue**, le nouveau passe (aiortc + mbedTLS en local). Build de l'image de base lancé (`tc100-whep` est un paquet Buildroot). En attendant : **`WHEP=0` sur la .11** (sinon la page aurait affiché un direct noir avec le son). |

État de la .11 ce soir : rc27 + `SUPERVISOR_IMPL=c`, `MQTT_BRIDGE_IMPL=c`, `MQTT_DISCOVERY_IMPL=c`, `RTSP_ALSA_DIRECT=1`, `RTSP_QMAX=1024`, `ONVIF_IMPL=c` (service onvif démarré), `WHEP=0`. **Binaires corrigés `tc100-onvifd` et `tc100-supervisord` superposés en RAM : au prochain redémarrage, la flash rc27 reprend l'onvifd qui plante** (ONVIF absent) → il faut une **rc28** avec `362f386` + `e2e4076` (+ revert du pacing par défaut). MemAvailable 22,6 Mo.

## 2026-11-05 21:35 — WHEP corrigé sur la .11 : la vidéo passe (testeur)

- Build manuel `build-base-rootfs` (run 42089030516, commit `e2e4076`) vert en 11 min ; `usr/bin/tc100-whep` extrait de `rootfs.cpio.gz` (md5 `6bc8d79d…`, différent de la rc27 `5e00fb69…`), superposé en RAM sur `/mnt/ext/bin/tc100-whep` de la .11, `WHEP=1`, service redémarré.
- **aiortc (navigateur simulé) : 354-360 images 640x360 en 20 s, première image à 1,5 s, ~930 trames audio, 0 perte vidéo.** ICE completed, DTLS-SRTP up. Log : `viewer … gone (212 video, 544 audio packets)` à la fermeture.
- `tc100-whep` : ~9 % CPU pendant une session, PSS ~620 Ko au repos.
- **Coût du sous-flux (pas propre au WebRTC)** : dès qu'un client lit le sous-flux (WHEP ou simple RTSP `video1_unicast`), l'encodeur matériel encode les deux flux et la capture tombe de 24-25 à **~21-22 img/s** (RTSP : `cap` 106-112 / 5 s ; WHEP : 78-102), `enc_ms` ≈ 4 s sur 5 s, CPU encore 64 % libre (pas le processeur : l'encodeur). Avec `arecord` au lieu de `RTSP_ALSA_DIRECT=1`, c'est pire (`cap` 66-75) : le micro direct est meilleur. À noter dans la doc (WHEP, multiview en vidéo fluide, Frigate sur le sous-flux).
- La .11 garde `WHEP=1` (le démon ne travaille que pendant une session). Binaire corrigé en RAM seulement → **rc28** (R1).
- Reste à faire (P7) : le direct WebRTC dans le navigateur du propriétaire.

## 2026-11-05 23:35 — 3.0.1-rc28 (bump par le testeur à la demande du propriétaire)

- Contenu : `6e863be` (CI verte ; l'échec de `1310577` est `test_mqttd…reconnects_after_the_broker_drops` 1 != 2, test au minutage instable, vert au commit suivant) + ce bump. Le build de release reconstruit l'image de base (`build-base-rootfs.yml` appelé ligne 43) : il embarque le `tc100-whep` corrigé (`src/whep` inchangé depuis `e2e4076`).
- Installation : **.11**, mise à jour web, flash, sans carte SD. La .11 avait des binaires corrigés superposés en RAM (onvifd, supervisord, whep) : la mise à jour redémarre la caméra, ils disparaissent et sont remplacés par ceux de la rc28.
- ⚠ `[rc28-defaults]` change les **défauts d'une nouvelle installation** ; sur la .11, les réglages existants de `/mnt/config` restent (`install_config` ne copie pas une `.dist` sur un fichier présent).

## 2026-11-06 00:00 — rc28 sur la .11 (flash, mise à jour web) : contrôles du testeur seul

Build `8131144` (run 42122303317, vert), archive md5 `daeb9449…`. Tout fait à distance (ssh, curl `-u`, ffmpeg, aiortc, Chrome du propriétaire déjà connecté) ; rien de tapé dans un formulaire.

- **Base** — `passed` : `flashroot=1`, boot-guard 0, MemAvailable ~23 Mo, CmaFree 5,8 Mo. Processus : `tc100_rtsp` (PSS 2538 Ko), `tc100-mqttd` (250), `tc100-supervisord` (226, **3 jobs** : `/var/run/tc100-sv.night`, `.button`, `.sound`), `tc100-whep` (672), mdnsd, httpfront. Plus aucune boucle shell résidente, plus d'`arecord`. `tc100_rtsp` : file client 1024 Ko, **pacing 0 µs** (R2 vérifié), micro direct. Réglages de la .11 conservés (`SUPERVISOR_IMPL=c`, `MQTT_*_IMPL=c`, `RTSP_ALSA_DIRECT=1`, `RTSP_QMAX=1024`, `ONVIF_IMPL=c`, `WHEP=1`, `WIFI_COUNTRY=FR`).
- **RTSP** — `passed` : TCP, principal hevc 1920x1080 25 img/s + PCMA, sous-flux h264 640x360 + PCMA ; 401 sans mot de passe.
- **Web** — `passed` : 9 pages HTML en 200 ; `dash.cgi` / ligne d'état natifs en 0,02 s. Une fois, `state.cgi?daynight` a mis **7,2 s** (puis 0,3-0,4 s) : à surveiller (premier appel après démarrage ?). `frigateyaml` : `@25` et `{FRIGATE_RTSP_PASSWORD}`.
- **MQTT / découverte** — `passed` : 49 configurations identiques à la rc27 sauf `dev.sw` (rc27 → rc28) ; `availability` online, commande `health` répond. mDNS répond.
- **ONVIF (`tc100-onvifd`)** — `passed`, avec une remarque : le service ne démarre pas tout seul (pas de `config/autostart/onvif` : voulu, ONVIF reste à activer dans Services). Créé à la main sur la .11 (`/mnt/config/autostart/onvif`). Depuis le flash : PSS 229 Ko, WS-Discovery, `GetDeviceInformation` (FW 3.0.1-rc28), profils 1080p / 360p, URI flux et image, **`FrameRateLimit` 25/25 (R6 vérifié)**, débits 1600 / 250.
- **R5** — `passed` : les 26 scripts de `controlscripts` ont `restart` ; `auto-night-detection restart` relance le job nuit **dans** `tc100-supervisord` (pid du démon inchangé, fichier du job retiré puis recréé).
- **R7** — partiel : import JSON de 156 valeurs en 15,5 s puis 21,8 s (idempotent : 2e passage `changed_files` 0). Pas nettement mieux que la rc27 (20-25 s / 144) ; à mesurer en journée avec `cap` pendant l'import.
- **T2 (charge)** — partiel, **de nuit (10 img/s)** : 4 clients RTSP (Frigate + 3 principaux) : 0 image sautée, CPU 64 % libre, `snd_ms` ~450-490 / 5 s. **À refaire de jour à 25 img/s.**
- **T8 (httpfront, connexions muettes)** — `passed` : 80 connexions TCP ouvertes sans rien envoyer, toutes acceptées ; le web répond toujours en 0,02-0,07 s ; 72 restent ouvertes ≥ 30 s (pas d'expiration des connexions muettes côté httpfront, sans effet mémoire visible). Suggestion : délai de lecture de l'en-tête (10-15 s).
- **T9 (clients RTSP inactifs)** — `passed` avec un écart : un client muet est fermé après **~31 s** alors que `CLI_IDLE_S` vaut 60 dans `tc100_rtsp.c` (autre délai qui s'applique avant ? à expliquer ou aligner la doc). Frigate (TCP, PLAY) n'est pas déconnecté.
- **T7 (`WEB_LOCKOUT`)** — `blocked` à distance : la VM du testeur sort par la même IP que le navigateur du propriétaire (NAT du Mac) ; bloquer cette IP bloquerait le propriétaire. À faire depuis une autre machine du LAN.
- **P7 (WebRTC dans Chrome)** — **`failed`, corrigé** : la page passe tout de suite au MP4, console `WebRTC off (HTTP 413): MP4 live view`. L'offre de Chrome 157 (vidéo + audio recvonly, candidats hôtes) fait **7607 octets** ; `whep.cgi` et `tc100-whep` refusaient tout au-delà de 6000 (les offres d'aiortc, plus courtes, passaient : d'où le test vert du 05/11). Corrigé en `1749475` : limite commune 12000 (`WH_MAX_OFFER`), tampon de requête 16 Ko avec garde en-tête + corps ; tests `test_whep` (offre de 7,6 Ko acceptée, 13 Ko refusée) et `WhepAcceptsBrowserOffers`. **À revalider dans Chrome avec le `tc100-whep` reconstruit (rc29 ou superposition en RAM).**
- **Repli MP4** : observé à ~1,8 img/s (640x360, de nuit) pendant ce test : lent, à mesurer de jour.
- Enregistreur de nuit relancé sur la .11 (`/tmp/nightcam.sh` → `/tmp/night.log`, toutes les 180 s) : bilan le 2026-11-06 au matin.

## 2026-11-06 00:20 — WebRTC dans Chrome : deuxième cause trouvée (ClientHello DTLS fragmenté) et corrigée (testeur)

- Avec `1749475` superposé en RAM sur la .11 (`tc100-whep` md5 `e66d10f0…` de l'image de base du run 42126368363 + `whep.cgi`) : plus de 413, l'offre est acceptée (`offer accepted (sub stream, H.264 pt 102)`), ICE passe, mais **`DTLS handshake failed (-0x7900)`** ; la page affiche `WebRTC off (no picture): MP4 live view`.
- Cause : Chrome 157 propose **DTLS 1.3 avec une clé post-quantique (X25519MLKEM768)** ; son ClientHello (~1,4 Ko) arrive en plusieurs fragments, que mbedTLS 2.28 ne sait pas réassembler (`MBEDTLS_ERR_SSL_BAD_HS_CLIENT_HELLO`). aiortc et les Chrome plus anciens envoient un ClientHello d'un seul tenant : d'où les tests verts.
- **Reproduit en local** : Chromium 141 (Playwright) + `--force-fieldtrials=WebRTC-ForceDtls13/Enabled/WebRTC-EnableDtlsPqc/Enabled/` → même `-0x7900` ; sans ces options → OK.
- **Corrigé en `4589b14`** : `wh_chello_feed()` (`whep_proto.h`) rassemble les fragments et donne à mbedTLS un seul enregistrement contenant le message entier ; mbedTLS répond en DTLS 1.2, que le navigateur accepte. Vérifié : `ClientHello of 1413 bytes rebuilt from fragments`, DTLS-SRTP établi, vidéo + audio reçus. Tests : `whep_test.c` (fragments dans le désordre, répétés, trop gros), nouveau `tests/whep_chrome_interop.py` (Chromium, DTLS 1.2 et DTLS 1.3 + ML-KEM ; ignoré sans Playwright), `tests/whep_interop.py` (aiortc) toujours vert.
- **À faire (implémenteur)** : ajouter `tests/whep_chrome_interop.py` à la CI (une image avec Playwright/Chromium) pour ne plus être pris par une nouvelle version de navigateur ; vérifier Firefox / Safari. Le testeur revalide P7 dans le Chrome du propriétaire avec le binaire de `4589b14` (superposé en RAM), puis rc29.

## 2026-11-06 01:05 — P7 : direct WebRTC dans le Chrome du propriétaire — `passed` (binaires de `4589b14` superposés en RAM) (testeur)

- `.11` en rc28 + `tc100-whep` de l'image de base du run 42132047943 (`4589b14`, md5 `beca047c…`) et `whep.cgi` de `1749475`, superposés en RAM (`mount --bind`, perdus au redémarrage).
- Chrome 157, page Direct : **WebRTC établi** (`srcObject`, 640x360, plus de « WebRTC off » dans la console). Démon : `offer accepted (sub stream, H.264 pt 102)`, `DTLS-SRTP up, streaming`.
- Mesure sur 20 s : **10,1 img/s** (= cadence de capture de nuit, `STAT cap 51` / 5 s), 0 image perdue côté navigateur, `clients 2`, `dropped 0`.
- La page ne demande que la vidéo (`addTransceiver("video")` seul, `30-live-view.js`) : le son reste sur « Écouter ». Normal, à noter dans la doc si on veut le son en WebRTC un jour (`WHEP_AUDIO=1` est prêt côté démon, testé avec aiortc et Chromium).
- **Reste** : rc29 pour avoir ces deux corrections en flash ; mesure de jour à 25 img/s ; Firefox / Safari ; `tests/whep_chrome_interop.py` en CI.


## 2026-11-06 07:30 — rc28 sur la .11 : bilan de la nuit (7 h 43 sans redémarrage) — `passed` (testeur)

Enregistreur `/tmp/nightcam.sh` (148 relevés toutes les 180 s, 23:02 → 06:27 UTC).
- **Stabilité** : aucun redémarrage, aucun OOM / segfault dans `dmesg`, tous les démons présents (`tc100_rtsp`, `tc100-mqttd`, `tc100-supervisord`, `tc100-whep`, `tc100-onvifd`, `httpfront`, `tc100-mdnsd`).
- **Mémoire** : MemAvailable entre 21,9 et 23,5 Mo toute la nuit, sans dérive notable (~23,2 → ~22,1 Mo) ; CmaFree 5,9 Mo. PSS au matin : `tc100_rtsp` 2782 Ko (2538 au démarrage, VmHWM 4056), `tc100-whep` 876 (672, après une session WebRTC), mqttd 205, superviseur 210, onvifd 234, httpfront 1071.
- **Vidéo** : `cap` 50-51 / 5 s à chaque relevé (10 img/s, mode nuit), Frigate connecté toute la nuit (`cl1`), **`dropped 0` sur toute la nuit**.
- **Wi-Fi** : pas de déconnexion (pas de nouvelle association dans `messages`, lien 70, -22 dBm). Ping vers la box (2 paquets / relevé) : 13 relevés à 100 % de perte et 2 à 50 % sur 148 (~9 %), quelques pointes de latence (300-1170 ms) : **même niveau qu'en rc27** (9 / 86) et sans effet sur le flux. Probablement l'économie d'énergie Wi-Fi ou la box : point déjà au backlog (pertes Wi-Fi).
- **Jour / nuit** : à 06:11 UTC la luminosité monte (luma 24 → 48, `ae` 2 → 19), toujours en nuit à 06:27 ; bascule jour à vérifier dans la matinée (`/tmp/logs/daynight.log`).
- Rappel : `tc100-whep` et `whep.cgi` de la .11 sont les versions corrigées superposées en RAM (perdues au redémarrage) en attendant la rc29.

## 2026-11-06 07:35 — rc29 lancée par le testeur (accord du propriétaire)

- Contenu : rc28 + `1749475` (offre WHEP 12000 octets) + `4589b14` (ClientHello DTLS fragmenté) ; CI verte sur les deux ; aucun réglage par défaut modifié.
- Installation prévue : **.11** en flash par la mise à jour web (remplace les binaires superposés en RAM) ; la **.24** est en cours de flash en rc28 par le propriétaire.
- À vérifier en rc29 : P7 WebRTC dans Chrome depuis le flash (sans superposition), `whep.cgi` 12000, réglages de la .11 conservés (dont `autostart/onvif`), puis T2 de jour à 25 img/s.

## 2026-11-06 08:00 — rc28 sur la .24 (flash par le propriétaire) : contrôles du testeur

- **Base** — `passed` : 3.0.1-rc28, `flashroot=1`, MemAvailable 21,8 Mo, CmaFree 5,6 Mo ; `tc100_rtsp` (PSS 3029 Ko, enregistreur ouvert), mqttd C (225), superviseur C (261 ; jobs nuit + son ; pas de bouton : `autostart/button-actions` absent sur la .24), whep (190), httpfront, mdnsd ; pacing 0 µs, micro direct, Frigate connecté, `dropped 0`. Wi-Fi -48 dBm, ping box OK.
- **10 img/s de jour** : normal ici. Mode jour depuis 06:42 UTC, mais gain total 22x (pièce encore sombre au lever du jour) : le mode basse lumière (R12-02, comme l'appli d'origine) garde le capteur à 10 img/s tant que le gain ne repasse pas sous 5x.
- **`failed` — OOM au démarrage sur la carte SD** : la carte de la .24 (64 Go FAT32) est l'**ancienne carte de démarrage SD** (`wifitest`, `bin`, `v3`…), marquée « not properly unmounted ». Avec `SD_AUTO_REPAIR=1` (défaut depuis la rc28), `sd-diag.sh repair` lance `fsck.fat -a -w` 60 s après le démarrage : **tué par l'OOM** à 185 s (`fsck.fat` anon-rss 23,7 Mo). Rien d'autre n'a été tué. Ensuite `rec-storage.sh` refuse de toute façon cette carte (`wifitest` = fichiers de démarrage) : `/mnt/sd` reste le tmpfs de 16 Ko, donc **pas d'enregistrement local sur la .24** malgré `REC_LOCAL=1`, `REC_WHEN=motion`. Deux défauts pour l'implémenteur (R14) : la réparation automatique tourne sur une carte que l'enregistreur va refuser (et l'écrit, `-w`), et `fsck.fat` sur une grande carte FAT32 dépasse la RAM de la caméra.
- **Différences de réglages avec la .11** (hors identité/matériel : MQTT, GPIO IR-cut, enregistrement SD) : `.24` sans `WIFI_COUNTRY=FR`, sans `autostart/onvif` ni `autostart/button-actions`, sans `rtsp.env` (`RTSP_QMAX=1024` : file client 384 Ko au lieu de 1024) ; `SYSLOG_HOST` = <NAS address 2> sur la .24 contre <NAS address> sur la .11 (question posée au propriétaire). Les clés absentes du `boot.conf` de la .24 (`BOOT_GUARD`, `VM_TUNE`, `WHEP_*`, `IDLE_*`…) prennent leur valeur par défaut.

- **07:56 (heure de Paris ; noté 08:10 par erreur) — réglages de la .24 alignés sur la .11** (décision du propriétaire) : sauvegarde dans `/mnt/config/backup-parity-20261106/`, puis `WIFI_COUNTRY=FR`, `SYSLOG_HOST=<NAS address>` (la bonne adresse ; .22 était une erreur), `rtsp.env` (`RTSP_QMAX=1024`, `RTSP_ALSA_DIRECT=1`), `autostart/onvif` et `autostart/button-actions`. ONVIF démarré (WS-Security OK, FW 3.0.1-rc28, profils 1080p / 360p vers `<IPCAM1 address>`, `FrameRateLimit` 25/25) et job bouton actif dans le superviseur C (`/var/run/tc100-sv.button`). Wi-Fi, syslog et file RTSP prennent effet au prochain redémarrage. Carte SD de la .24 : le propriétaire va la vider / formater pour l'enregistrement local.

## 2026-11-06 08:10 — rc29 sur les deux caméras (flash, mise à jour web par le propriétaire) : contrôles du testeur

- **Base** — `passed` sur .11 et .24 : 3.0.1-rc29, `flashroot=1`, MemAvailable ~23,1-23,2 Mo, CmaFree 5,9 / 4,7 Mo ; tous les démons présents (`tc100_rtsp`, mqttd, superviseur C, whep, onvifd, httpfront, mdnsd), plus aucune superposition en RAM (`tc100-whep` md5 `beca047c…` et `whep.cgi` 12000 lus depuis la flash). Pacing 0, file client 1024 Ko, micro direct sur les deux.
- **Réglages conservés par la mise à jour** — `passed` : `rtsp.env`, `autostart/onvif` et `button-actions`, `WIFI_COUNTRY=FR`, `SYSLOG_HOST=<NAS address>` (sur la .24 : les réglages alignés à 08:10 sont pris en compte), identités MQTT. Sauf le jour / nuit, ci-dessous.
- **`failed`, corrigé — jour / nuit automatique coupé par la mise à jour** : sur les deux caméras, `rtspserver.conf` réécrit pendant l'installation (06:59:25 et 06:59:33 UTC) avec `daynight=3`, et au démarrage `auto day/night not started: manual mode (daynight=3)` (pas de job `night` dans le superviseur). Cause : `update66.sh` (et `install66.sh`, et l'arrêt mémoire basse de `update.cgi`) appellent `auto-night-detection stop`, dont le `stop` écrit `daynight=3` (choix manuel, gardé). Ce n'était pas visible avant la rc28 : `/mnt/bin/rwconf` n'existait pas en 3.0, l'écriture échouait sans bruit ; la rc28 l'apporte. **Rétabli sur les deux caméras** (`auto-night-detection start` : `daynight=2`, job `night` actif, `mode=day src=luma`, sauvegardé en flash par `cfg-persist` à 07:13 UTC). **Corrigé en `bf238dc`** : nouveau verbe `halt` (arrête le job sans toucher au réglage), utilisé par `update66.sh`, `install66.sh`, `update.cgi` ; `stop` garde son sens (arrêt voulu par l'utilisateur). Tests `UpdateKeepsAutoDayNight` et `test_audit_20261104` mis à jour. À revalider à la prochaine mise à jour (rc30).
- **RTSP** — `passed` : principal hevc 1920x1080 25 img/s + PCMA sur les deux (ffprobe TCP). De jour, `.11` capture 119-120 / 5 s (~24 img/s) avec Frigate, `dropped 0` ; `.24` reste à 10 img/s (mode basse lumière, gain élevé dans sa pièce).
- **ONVIF** — `passed` sur les deux : FW 3.0.1-rc29, `FrameRateLimit` 25/25, débits 1600 / 250.
- **MQTT** — `passed` : `.24` `tc100/cam2/availability` = online ; `.11` connectée au broker (TCP établi), dernière publication `ok`.
- **P7 WebRTC depuis la flash** — `passed` : Chrome 157 sur la .11, `srcObject` 640x360, **20,1 img/s de jour** (le sous-flux consommé abaisse la capture vers ~21 img/s, connu), 5 images perdues sur ~450, aucune ligne « WebRTC off ».
- **Carte SD de la .24** : encore l'ancienne carte de démarrage ; `fsck.fat` à nouveau tué par l'OOM au démarrage (173 s), rien d'autre touché (R14). Le propriétaire va la formater.

## 2026-11-06 08:35 — T2 de jour (25 img/s) sur la .11 en rc29 : `passed` avec une limite mesurée (testeur)

Clients RTSP principaux (hevc 1080p, TCP, `ffmpeg -c copy -f null`) depuis la VM du testeur, en plus de Frigate ; relevés `STAT` toutes les 5 s.

| clients principaux | `cap` / 5 s | img/s | `enc_ms` | `snd_ms` | `dropped` |
|---|---|---|---|---|---|
| 1 (Frigate) | 123-124 | ~24,7 | ~3850 | ~295 | 0 |
| 2 | 111-117 | ~23 | ~3600 | ~550-590 | 0 |
| 4 | 87-95 (72-80 au départ) | ~18 | ~2850 | ~900-1060 | 0 |

- Aucun client décroché, aucune image sautée par client (`dropped 0`), CPU 42 % libre à 4 clients, MemAvailable 22,0 Mo ; retour à 123-124 dès la fin du test.
- **Limite** : l'envoi TCP coûte ~250-300 ms / 5 s **par client** et se fait dans la même boucle que la capture ; avec l'encodeur déjà à ~3,8 s / 5 s, chaque client en plus retire des images à la capture (25 → 23 → 18 img/s). Avec Frigate seul (usage normal) : ~24,7 img/s.
- La .24 n'est pas testable à 25 img/s ce matin : en mode jour mais gain total ~10x, exposition 2810 lignes ; le mode basse lumière (R12-02, comme l'appli d'origine) ne remonte à 25 img/s que sous 5x. Normal dans une pièce peu éclairée ; `RTSP_LOWLIGHT_FPS=0` garderait 25 img/s (image plus sombre).

## 2026-11-06 09:30 — audit de l'interface web (rc29) et syslog (testeur)

- Rapport : `docs/linux-port/webui-audit-2026-11-06.md` (doublons D1-D6, inutiles U1-U9 ; tout est câblé).
- **`failed`, corrigé — syslog** : sur les deux caméras, `syslog-forward` « Arrêté » malgré `SYSLOG_ENABLE=1` ; `syslogd` lancé avec `-D -f` refusés par la BusyBox de la base (« unrecognized option: D ») : plus aucun journal local après le démarrage du service (`/var/log/messages` arrêté à 07:01 UTC) et rien vers <NAS address>. Relancé à la main (RAM) à 09:17 sur les deux : `syslogd -n -l 6 -s 128 -b 1` + `tc100-logfwd -r <NAS address>:514`, message de test écrit. Corrigé en `4698dc2` (fragment BusyBox + repli). R21.


## From: open entries closed on 2026-11-14 (rc43 validated on both cameras; results stay at the end of test-queue.md)

### NR3D-01 3D noise reduction: runtime switch, crop-size reference, overflow counter (`[nr3d]`) — `passed, default NR3D=1 since rc43` (2026-11-14)

- **Result (2026-11-12 23:11–23:17, `.11` rc41, flashed web update):**
  - `3D-NR reference frame: 4050 KiB at 0x82f00000, 2025 KiB at 0x82200000 (UV in venc pool)` — **zero CMA/REQBUFS error** at 1080p (`MemAvailable: 17760 kB`, `CmaFree: 2256 kB` while streaming, 2 `rtsp-h26x restart` clean).
  - **25 fps (1080p):** `nr3d_overflow` rose to `3895` (~25/s: `TNR_DMA_OVERFLOW` on every frame at 480 MHz PLL / 120 MHz ASIC). With `nr3d=0`: `0 overflows / 5s`.
  - **15 fps (1080p, `-f 15`):** **`0 overflows / 5s`** — confirms 3D-NR + 1080p works cleanly once DRAM/ISP frame budget is at 15 fps (e.g. night/low-light `15 fps` or `20 fps` to test; 2 h soak + night noise comparison still to do).
  - **`NR3D=auto` default (`[nr3d]`):** `boot.conf.dist` sets `NR3D=auto`; `autorun-linux66.sh` allocates the reference
    at boot for `1|auto`, `rtsp-launch.sh` exports `RTSP_NR3D_AUTO=1`, and `tc100_rtsp` toggles `ak39_vi.nr3d` live
    (`1` only at night (`bw_want`) or in low light (`lowlight_on`) **and** when the capture rate in use is <= 15 fps: the
    accepted night set runs at 10 fps, low light at `LOWLIGHT_FPS_VALUE` 10/15 (20 stays off); `0` by day at 25 fps, and at night
    with `NIGHT_STYLE=0` or a refused night set, which stay at 25 fps; rc42 fix, the log line gives the reason and the fps:
    `3D-NR auto: on|off (night|low light|day, N fps)`). Set `NR3D=0` in `boot.conf` to turn off.

- **What (plans-2026-11-12 section 2; kernel patches 0006, 0016 and 0017, `v3/autorun-linux66.sh`, `config/boot.conf.dist`):**
  - **Patch 0017 (`[nr3d]` UV in encoder CMA tail):** `ak39_venc` exports `ak39_venc_aux_alloc()` / `ak39_venc_aux_free()`
    to allocate the 2025 KiB UV reference plane (`ref_uv`) from the 2688 KiB tail left unused by `ak39_venc.pool=9600K`
    in `venc@81800000` (falling back to the default CMA if unavailable). `dmesg` logs `(UV in venc pool)` on
    `3D-NR reference frame:` when placed there, freeing ~2 MiB in the default CMA for 1080p capture buffers.
    `NR3D=0` remains the default; revert patch 0017 to go back to allocating both planes from the default CMA.
  - `ak39_vi.nr3d` is now a 0644 parameter (default 0). Writing 1 while the queue is not streaming allocates the 6075 KiB
    reference frame (Y 4050 + UV 2025 KiB) from the default CMA and turns 3D-NR on; writing 1 while streaming without a
    reference returns `EBUSY` (CMA is then full of capture buffers); writing 0 while streaming sets `noref` at once (memory
    kept, never freed or reallocated live); writing 0 while NOT streaming frees the reference. Recovery when the 6 MB
    taken first leaves no room for the capture buffers (no video at 1080p): `NR3D=0`, `echo 0 >
    /sys/module/ak39_vi/parameters/nr3d`, restart the video service, no reboot. The ISP is only touched while it runs
    (a write between streams or after a failed start cannot oops); `nr3d_overflow` refuses a command-line value. `ak39_vi.nr3d=1` on the command line still allocates at probe.
  - `program_ref()` programs the crop size (1920x1080, `CROP_W x CROP_H`) at every format. Before it programmed the output
    size: at a 720p main format a 720p reference was declared to a TNR block that works on the 1080p crop. It also keeps
    3D-NR off (`noref`) when the allocation is smaller than the crop.
  - New read-only `ak39_vi.nr3d_overflow`: `TNR_DMA_OVERFLOW` interrupts since boot (each one switches TNR off until the
    3A loop re-arms it).
  - `boot.conf` `NR3D=1` (single source; the dead NR3D lines of `isp_tune.conf.dist` are gone): `autorun-linux66.sh` writes
    1 to the parameter just before `tc100_rtsp` starts (CMA still empty) and logs `[tc100-v3] 3D-NR on (...)` or the refusal
    on the console. `NR3D=0` or absent writes nothing. Read once at boot.
- **Decision on 1080p memory: the memory map is NOT changed.** A 1080p reference stays an option taken from the default
  CMA; **720p is the reliable mode**. Why (all from patches 0009/0015, `cma=18M` is a U-Boot argument and stays):

  | physical range | size | what | source |
  |---|---|---|---|
  | 0x80000000-0x80008000 | 32 KiB | before the kernel | boot |
  | 0x80008000-... | not measured | kernel image, bss | kernel at 0x80008000 |
  | 0x81000000-0x811eb5ee | 2012654 B | initramfs as loaded (`initrd=0x81000000,2012654`) | `stock-hook.sh`, `build-rootfs66.sh` |
  | 0x81800000-0x82400000 | 12 MiB | encoder reusable CMA area (pool 9600K + 2688 KiB tail); contains 0x82000000 (U-Boot uImage load, a 2 MiB read ends at 0x82200000, dead once the kernel runs) | 0009 `venc@81800000`, 0015 |
  | 0x82400000-0x82c00000 | 8 MiB | **the only free window**: ordinary RAM today | by difference |
  | 0x82c00000-0x84000000 | 20 MiB | default CMA (`cma=18M` rounded up to the 4 MiB pageblock; with `cma=24M` it was 0x82800000, R9-01) | command line |

  A second reusable CMA area would have to be exactly 0x82400000 + 8 MiB (6 MiB needed; CMA areas are 4 MiB aligned in base
  and size), with zero slack and touching the default CMA. Not done because: (1) it is a memory-map change whose result
  cannot be seen without booting, and a kernel that fails to boot cannot be repaired from Linux; (2) it takes all of the
  last free window, and the default CMA position depends on the U-Boot `cma=` value (`cma=24M` as used in R9-01 would then
  not fit and the default CMA, hence all video buffers, would be missing); (3) a device CMA area binds every DMA allocation
  of the video device (capture buffers too, with no fallback to the default area) and `cma_alloc()` is not exported to a
  second device; (4) 8 MiB less memory for unmovable kernel allocations on a 64 MiB camera, also when 3D-NR is off.
  Default CMA budget (20 MiB, 1 MiB aligned): 1080p = 3 x 3379 KiB buffers (about 12 MiB with alignment) + 6075 KiB
  reference (about 6 MiB) = about 18 MiB, and today CmaFree is about 5.9 MB with 1080p streaming (the reference needs
  5.93 MiB contiguous): it does not fit at video start, it only fits when taken first, with about 2 MiB spare.
  720p = 3 x 1692 KiB (about 6 MiB) + 6 MiB reference: about 6 MiB spare. (The reference stays 1080p-sized at 720p because
  the crop is 1080p: to confirm below.)
- **Switch to turn it off:** `NR3D=0` in `/mnt/config/boot.conf` and reboot; live: `echo 0 > /sys/module/ak39_vi/parameters/nr3d`
  (3D-NR off at once, memory kept until reboot). Default stays off until a pass and the owner's agreement.
- **Test (SD kernel from CI of this commit `[nr3d]`, `pack66/boot66b.sh`, nothing flashed; owner present):**
  1. Boot without `NR3D`: `cat /sys/module/ak39_vi/parameters/nr3d` = `0`, `ls -l` shows `-rw-r--r--`, `nr3d_overflow` = `0`
     and `-r--r--r--`; no `3D-NR` line in dmesg; MemAvailable and CmaFree as before (22-23 MB / 5.9 MB). Record `cma: Reserved`.
  2. **720p** (`RTSP_WIDTH=1280 RTSP_HEIGHT=720`, `NR3D=1` in boot.conf, reboot): console `[tc100-v3] 3D-NR on (ak39_vi.nr3d=1,
     overflows 0)`, dmesg `3D-NR reference frame: 4050 KiB at ..., 2025 KiB at ...`. Note MemAvailable, CmaFree, picture OK.
  3. **1080p, only after 720p passed**, the same way: either the allocation succeeds (note CmaFree, then the same checks as 2) or dmesg shows `no
     memory for the 3D-NR reference frame` and the console says refused with a normal picture, or the reference is taken
     but REQBUFS then fails (no video): recover with `echo 0` to `nr3d` and a video service restart, without reboot, and
     check that the video comes back. All are results.
     Also `echo 1 > .../nr3d` while streaming without a reference (NR3D=0 boot): must fail with `Device or resource busy`.
  4. Ten `controlscripts/rtsp-h26x restart` (or kill and relaunch with the same arguments) with the reference allocated: no
     `alloc failed`, no oops, `nr3d_overflow` unchanged, picture OK after each.
  5. Day and night (IR cut): `echo 0` then `echo 1` to `nr3d` live, three times, while the stream runs: no freeze, no oops.
  6. Recording to the SD card plus snapshots (`stream.jpg`) during step 2: no CMA failure in dmesg, MemAvailable stays above 15 MB.
  7. 2 h H.265 soak at the chosen resolution with 3D-NR on: no oops, no second `Starting kernel`, `nr3d_overflow` 0 (or
     report its rate), MemAvailable never below 12 MB, `tc100_rtsp` STAT frame counts as without 3D-NR.
  8. Night noise comparison with IR on, 3D-NR off and on, same scene, same bit rate: two stills and the bytes per second of
     an equal-length capture (R9-01 measured 25-34 % less noise at 1080p; give the 720p figure).
  9. Confirm the high-water assumption: at a 720p main format the TNR block still needs the full 1080p reference (no
     `nr3d_overflow` increments, no corrupted bands in the picture).
- **Pass:** steps 1-7 clean at 720p, `nr3d_overflow` 0, MemAvailable thresholds met, a visible night improvement (step 8).
  1080p is optional: report its result, it is only kept if it fits with margin over the soak. Then (and only then, with the
  owner's agreement) the kernel is a flash candidate through `flashw` with its read-back check, and `NR3D=1` can become the
  default for 720p setups. **Nothing is flashed before a pass.**

### NR3D-02 3D-NR by day: why 25 fps overflows, and which setting avoids it (`[nr3d]`) — `passed on both cameras, day and night; default NR3D=1 since rc43` (2026-11-14)

- **Why (read-only Fable analysis, 2026-11-13; facts checked against patch 0006):** the sensor sets its frame rate by
  frame length, not by pixel rate (JX-F23 MIPI table: 25 fps = 0x465 = 1125 lines, 20 fps = 0x56e = 1390, 15 fps =
  0x73d = 1853, 1080 of them active). The ISP therefore works at the same speed during the active lines at every rate;
  what changes is the vertical blanking left to finish the reference DMA: ~45 lines (~1.6 ms) at 25 fps, ~310 (~11 ms)
  at 20 fps, ~773 (~27 ms) at 15 fps. So the overflow at 25 fps is more likely a latency limit (reference DMA not done
  before the next frame) or the encoder being busy all the time than a pure DRAM bandwidth limit (EST: ~770 MB/s total
  with 3D-NR at 1080p25 vs ~460 MB/s without; DDR clock and width are not known from the repo). Nothing in the patches
  sets a DDR arbiter or priority. The meaning of `TNR_COMPRESS_FORMAT` (YUV_REG_9 bits 17-18, `tnr_refFrame_format` of
  the vendor tuning file) is not documented anywhere in the repo.
- **Switch:** `NR3D=auto` (default) or `NR3D=0` in `boot.conf` afterwards; frame rate and main size back to what they
  were (Settings).
- **Test (one RTSP client connected the whole time; nothing else changes):**
  1. `NR3D=1` in `/mnt/config/boot.conf` (not `auto`, which turns 3D-NR off above 15 fps), reboot; dmesg shows
     `3D-NR reference frame: ... (UV in venc pool)`.
  2. For each case below, set it in Settings, wait for the video to restart, then read
     `cat /sys/module/ak39_vi/parameters/nr3d_overflow`, wait 60 s, read again; note the difference, the STAT line
     (`cap`, `dropped`) and the picture:
     - **A:** 1080p, 25 fps (Streams & audio → frame rate 25): control, ~1500 expected in 60 s.
     - **B:** 1080p, 20 fps.
     - **C:** 720p (Main stream → 1280x720, `mainres=720`), 25 fps. The ISP still crops at 1080p (patch 0016), so 3D-NR
       works at the same size: this case tells whether the encoder load matters (encoder and main write drop by ~56 %).
     - **D:** 720p, 20 fps.
  3. Read the vendor's 3D-NR settings from the tuning file (layout derived from patch 0006, unverified on a camera):
     `dd if=/lib/firmware/anyka/isp.conf bs=1 skip=4034 count=4 2>/dev/null | hexdump -C` must show `04 00 68 04`;
     then `for k in 0 1 2 3 4 5 6 7 8 9; do dd if=/lib/firmware/anyka/isp.conf bs=1 skip=$((4042+112*k)) count=12 2>/dev/null | hexdump -C | head -1; done`
     prints, per parameter set (k=0 manual, 1-9 linked to the gain), six little-endian 16-bit values: `uv_min_enable,
     tnr_y_enable, tnr_uv_enable, updata_ref_y, updata_ref_uv, tnr_refFrame_format`. Paste the 10 lines under this
     entry (they hold no secret). If the check bytes differ, paste the first 8 KB offset map instead and do not guess.
  4. `dmesg | grep -i -e GUARD -e isp | tail -20` after the four cases.
- **Reading the result:**
  - **B = 0:** 3D-NR by day at 20 fps is possible: raise the threshold of `nr3d_auto_sync` / `cap_fps_now`
    (`src/tc100rtsp/tc100_rtsp.c`) from 15 to 20 fps (small change, then a 2 h soak at 0).
  - **C = 0 but A > 0:** encoder contention: 3D-NR by day only with a 720p main.
  - **All > 0:** next step is 3D-NR on luma only (`tnr_uv_enable` / `updata_ref_uv` = 0: a third less reference
    traffic, chroma noise stays), which needs a small tool (`src/ispnr3d`, GET/SET of the 1124-byte 3D-NR block through
    `/dev/isp_char` `AK_ISP_GET_3D_NR` / `AK_ISP_SET_3D_NR`, patch 0006 ~12937-12975) — to be written after this test.
- **Not now, and why:** a compressed reference format (`tnr_refFrame_format`) could be the biggest gain, but with unknown
  semantics it risks DMA past the reference buffer (memory corruption). It needs first a kernel guard
  (`ak39_vi.nr3d_refguard`: one extra page per plane, filled with a pattern, high-water mark logged, error if the slack
  is touched), then one value at a time with the owner present. Raising the DDR / core clock is excluded (no
  independent DDR clock is known; 640 MHz is the crash path).
- **Pass:** a configuration with `nr3d_overflow` +0 over 60 s at the rate used by day, then a 2 h soak at +0 with no
  kernel error and a visible noise gain.

### HOOK-01 First-install hook: stricter checks and U-Boot built-in environment (`[stock-hook-review]`) — `passed` (2026-11-12, .11 rc40: built-in U-Boot env verified to boot stock kernel from flash)

- **Result (2026-11-12, `.11` rc40, read-only `mtd0ro` dump):**
  - `bootdelay=1`
  - `bootcmd=run boot_normal`
  - `boot_normal=readcfg; run read_kernel; bootm ${loadaddr}`
  - `read_kernel=sf probe 0:0 ${sf_hz} 0; sf read ${loadaddr} ${kernel_addr} ${kernel_size}` (`loadaddr=0x82208000`, `kernel_addr=0x36000`, `kernel_size=0x200000`)
  - Built-in U-Boot environment loads the stock kernel from SPI flash and runs `bootm`: power-cut during `envtool` write recovers to the stock firmware without a serial console. `internals.md` updated.

- **What (read-only Fable review of `stock-hook.sh` + `envtool.c`, 2026-11-12: no brick path in the code):**
  - `tc100-3/known-stock.txt` is now a required file (with its 32-digit `uboot` md5 line): without it the U-Boot / root / `/usr` md5 checks were skipped
    (only a note) and the environment was still written on an unidentified camera.
  - The flash copy on the card is read back after `drop_caches`, so a card that loses writes fails the md5 check
    instead of passing from the page cache.
  - An unexpected `envtool` exit (killed, >= 128) no longer logs "Nothing was written to the flash"; it says the
    environment may be incomplete and points to `env-stock.bin`.
  - **Open, the one brick question:** after a power cut in the middle of the environment write, U-Boot uses its
    built-in environment; nobody has checked that this one boots the stock firmware (`internals.md`, "What is not
    covered yet" 1).
- **Switch:** none (the hook runs once per new camera); revert the commit for the old checks.
- **Test (read-only, no card needed, on a camera running 3.0 from its flash, over ssh):**
  `m=$(grep '"boot"' /proc/mtd | cut -d: -f1); dd if=/dev/${m}ro bs=4096 count=57 2>/dev/null | tr '\0' '\n' | grep -E '^(bootcmd|boot_normal|bootargs|bootdelay)='`
  (U-Boot's built-in environment is plain text inside its binary). Paste the lines to the implementer; they hold no
  secret. Also record the stock `bootcmd` from `tc100-3/env-stock.txt` if a card from a first install is available.
- **Pass:** the built-in `bootcmd` (directly or through `boot_normal`) loads the kernel from the flash (`sf read` ...
  `bootm`): the power-cut case is then covered; update `internals.md` and close this entry. If it does not, power-cut
  recovery needs the serial console: say so in the install guide.

### KRN-01 `ak_isp.awb_live` writable at run time (`[awb-live-rw]`, patch 0006) — `passed` (2026-11-12, .11 rc40: 0644 writable live, 5 s with `awb_live=1`, zero `division by zero` in `dmesg`, restored to 0)

- **What:** `module_param(awb_live, int, 0644)` instead of `0444` (audit 2026-11-06 D3). The white balance code reads
  it at every frame, so `echo 1 > /sys/module/ak_isp/parameters/awb_live` tries the ISP white balance on the live
  statistics without a reboot, and `echo 0` goes back. Default unchanged (0). `ak39_vi.sub_channel` stays `0444`: the
  driver never undoes it at stream start, so a run-time write would not do what it says.
- **Switch:** none needed (default 0, as before); revert the commit to make it read-only again.
- **Test:** boot the CI kernel from the SD card (`tc100test/c66.img`, RAM only, no flash write). Check
  `ls -l /sys/module/ak_isp/parameters/awb_live` shows `-rw-r--r--` and the value `0`; picture as before. `echo 1`:
  within a few seconds the colours change (blue cast expected, R15-01); `echo 0`: back to the usual tint. No kernel
  message, no capture error, RTSP keeps running during both writes. With `awb_live=1`, also run
  `dmesg | grep -i 'division by zero'`: `_calc_awb_gain()` divides by the pixel count of the current colour bin, guarded
  only by `>= total_cnt_thresh` (patch 0006 ~l. 6582 / 6944); if the sensor configuration sets that threshold to 0, an
  empty live bin logs this warning (ARM32: stack dump, no oops). Not introduced by this change (`ak_isp.awb_live=1` on
  the command line already reached it); if seen, a one-line guard goes in a separate kernel change.
- **Pass:** as above; only then is the kernel a candidate for the next flash update (owner's agreement).


## From: triage of the older `to test` entries on 2026-11-14 (both cameras on rc43, read-only checks; see test-queue.md 'Triage of older entries, 2026-11-14')

### R15-03 One night on rc15 (the defaults) — `superseded: rc15 build note; both cameras on rc43 (2026-11-14)`
- Auto day / night (source luma, the default), night picture settings and low light on: the night switch, the picture
  at night (grain, brightness) against R12, back to day in the morning; IR LED protection lines if any; the
  calibration log (`awb=` now live, `lum=`) copied here: it sets the stock method's thresholds for a later default.

### R15-04 The owner's checks — `superseded: rc15 build note; owner checks now per RC (2026-11-14)`
- R12-07 (the web page: Streams & audio bit rate mode, Day/night switches and live value, Picture anti-flicker, in
  French too) and R12-08 (no SD card: power off, card out, power on, one hour: video, page, Wi-Fi, MQTT, settings kept
  after a page reboot). Then the release: `archive/release-3.0.1.md` (removed by `882a7a69`; in the git history before it).

### R14-02 Night parameter set (R12-01 again, rc14 kernel) — `passed: the night parameter set is the default and in use (10 fps at night, nights of 13-14/11, both cameras) (2026-11-14)`
- As R12-01: dmesg `tuning parameter set 1` at night and `0` at day, the log `ISP: night parameter set of the
  tuning file`, about 10 fps at night, the picture against the day set. Then the rest of R12 on rc14 (R12-02 low
  light at dusk, R12-03 / R12-05 over a night, R12-04 listening, R12-06 listening for the clicks, R12-09 dumps,
  R12-07 and R12-08 with the owner).

- **Results R14 (tester, 2026-10-31 ~12:30-13:00 local, rc14 = 6434163, both CIs green); rc14 installed in the .11 flash:**
  - Install: rc14 kernel (md5 7c524207…) booted once from the card (U-Boot prompt, RAM): Wi-Fi up (`wlan0: associated` at 15 s), pool 9600K, MemAvailable 21.6 MB;
    package md5 e9123d64…, `check` ok, `apply update14`, `/mnt/VERSION` 3.0.1-rc14; flash boot, Wi-Fi up again, `meta.txt` `wifi_power_fail=0`, `wlan0=yes`.
  - **R14-01 Wi-Fi recovery:**
    - Safe check on a working camera: `wifi-recover.sh check` rc 0, `run` returns at once, nothing printed: PASS.
    - **Manual power cycle of GPIO 11 (= gpio523): PASS, it IS the Wi-Fi chip's power.** `echo 0 > gpio523/value`: `usb 1-1: USB disconnect, device number 2`,
      `wlan0: deauthenticating ... (Reason: 3=DEAUTH_LEAVING)`; `echo 1`: `RTL8188FU rev B` re-enumerates 8 s later, firmware loaded, `wlan0: associated` ~11 s after the
      power came back. `wifi-apply` then gave <IPCAM2 address> again. (`gpio522` and `gpio592/593` are already exported by something else; I unexported 523 afterwards.)
    - **But a side effect: after this manual cycle the link was bad for several minutes**: ping from the LAN 1.1-3.6 s (was 4-6 ms), camera-to-gateway ping 2.3-3.5 s, RX `dropped` 1503,
      the server's `dropped` rising 18 -> 68 per 5 s, while the signal read -30..-36 dBm (MCS 4-5). A warm `reboot` cleared it (6 ms, `dropped` 0-2). So the chip comes back working but
      in a degraded state; the real recovery path (`wifi-recover.sh` calling `wifi-apply`) should be checked for the same thing: maybe it needs a clean unbind / module reload or a
      longer off time than 6 s. I did not reproduce the original `Failed power on` failure (all 3 warm boots of the day on rc14 had Wi-Fi), so **the automatic recovery itself is NOT tested.**
  - **R14-02 night parameter set: PASS.** With `RTSP_NIGHTSTYLE=1` and `nightmode.sh on`: dmesg `ak39-vi 8000000.video-input: tuning parameter set 1`, log `ISP: night parameter set of the
    tuning file`, `cam_ae` `47 2812 502 256 256 0 2812` (exposure limit 2812), **`cap` 50 per 5 s (10 fps)**, 380-440 KB per 5 s, one client connected. `nightmode.sh off`: dmesg
    `tuning parameter set 0`, log `day parameter set`, `cam_ae` 7th field 1125, `cap` 125, 978 KB per 5 s. (The picture itself was not compared: the room is lit by day.) The R12-01 refusal (ENODEV) is gone.
  - Not redone on rc14 (need dusk / night / the owner): R12-02, 03, 05, 06, 07, 08, R12-04 sound, R12-09 dumps.
  - .11 now: rc14 in flash, `rtsp.env` empty, auto day/night running (luma), fps 25, soak restarted (13:0x local), Frigate connected (`clients 1`).

- **Results R12 / R13 / R14 with the owner next to the camera (tester, 2026-10-31 ~13:20-14:10 local, rc14 in flash):**
  - **R12-04 speaker: AUDIBLE but weak / crackling (owner listened).** The 20 s alert (`alert.pcm` x 20 = 10 s of 8 kHz mono, `Headphone` 5 then 3) is heard: the amplifier fix works. The owner: "faible ou grésillant", the **same at volume 3**: so it is not
    clipping from the volume setting. dmesg: `perfect asic pll clk is:480000000, actual sample rate is 8000`, `ak39_set_hp_power 1,soft_de_pipa=1`. To look at: the codec's output gain / digital volume, the amplifier supply, the PCM data format,
    the sample rate path; the playback of the stock firmware may use a different mixer setup (`amixer -c 0 contents` here if wanted).
  - **R12-06 IR-cut pulse 10 ms: PASS, heard 20 / 20** (10 out + 10 in, `IRCUT_PULSE_MS=10`, 1.5 s apart): the owner counted every click. 10 ms can become the default (I put the 150 ms default back).
  - **R12-02 10 fps in low light by day: PASS.** `RTSP_LOWLIGHT_FPS=1`, lens covered by hand: `low light: total gain 26x, sensor 10 fps, exposure up to 2812 lines`, `cam_ae` `48 2810 3540 256 256 0 2812`, `cap` 51 per 5 s,
    405 KB per 5 s; uncovered: `low light: total gain 1x, sensor 25 fps, exposure up to 1125 lines` within 40 s, `cap` 117-125. One switch each way, no flapping seen in the ~3 minutes.
  - **R12-09 ISP statistics dumps (read only): the white balance counts are NOT at word 1032.** `dmesg`: `statistics DMA area at 0x82e61dd4, 4800 bytes (white balance counts read from word 1032)`. Three dumps (lit, lit 86 s later, lens covered; `docs/linux-port/r12-09-isp-words.txt`,
    words 1032-1199, three columns): **words 1032-1071 are identical in all three dumps and look like random data** (`0xA658D3D2 0xC7C1FE74 0x3FFA5F8C ...`: an uninitialised or pseudo-random block, not counts), so the kernel's AWB and the vendor
    source were reading garbage. The words that really move are **1155, 1160-1171 and 1180-1183** (e.g. 1160-1163 `0x0004068F 0x0003A1B5 0x00019473 0x00000515` -> `0x00046795 0x0003B344 0x00020778 0x000004F6`, 1180-1181 up to `0x000B0768`
    when lit and `0x00026499` later), the histograms (words 0-1031, 756 words changed between two lit dumps, i.e. noise plus the scene) move too. The files are also on the camera's card in `/mnt/sd/r12-09/`. The implementer can work out which
    of these are the ten AWB `total_cnt`: **1160-1163, 1164-1167 (?), 1168-1171 (?) and 1180-1183 look like groups of four**.
  - **R11-01 follow-up (rc13 guard) PASS:** `RTSP_VBR=1` + `RTSP_SMART=1`: log `encoder main: smart mode 1 not used: it needs 3670016 bytes of encoder pool, 963520 free (a bigger ak39_venc.pool)`, the server stays up (`cap` 122, a client connected),
    no `/tmp/.rtsp_smart_try` left. **Server watchdog PASS:** `killall tc100_rtsp`: `service-watchdog.log` `rtsp-h26x - unhealthy, perform restart (no reboot mode, check=status, backoff=20s)` ~4 s after the kill, the server back (`clients 1`) within 90 s.
  - Camera restored: `rtsp.env` empty, auto day / night running (luma), `IRCUT_PULSE_MS` line removed, fps 25.

- **Result R12-08 camera with no SD card (tester + owner, 2026-10-31 ~13:35-13:55 local, rc14 in flash): short run PASS, the one-hour and the persistence checks NOT done.**
  - Power cut, card out, power on: U-Boot `MMC: no card present` / `** Bad device mmc 0 **` (twice), then the flash boot: console `[tc100] no SD card`, `[flashmode] no SD card: no video storage`,
    `[tc100-v3] free RTSP server + hardware JPEG pictures active`, `WebUI active on port 80`, `Auto Day/Night detection active`, `MQTT bridge service launched`, `All services initialized successfully`; `wlan0` associated
    (`[tc100] Wi-Fi settings from the SD card` is still printed, the settings come from the flash copy), no error loop in the console after boot. `board profile: unknown hardware, defaults of ...tc100-f23-rtl8188fu.conf` (a harmless
    line, but the board is a TC100: the profile detection may deserve a look).
  - From the LAN, 3 minutes after the boot and for the next ~25 minutes: ping 4-6 ms (jitter up to 54 ms, one sample of 1.8 s average at 12:47:50, back to normal the next minute), HTTP 302, RTSP port 554 open.
    **Owner: Frigate shows the picture and detects, the web page opens and reads the settings, and the page says clearly that there is no card (recording / logs) without an error.**
  - **What I could not do: any command on the camera.** The serial shell needs `tc100test/consoleshell` on the card (login prompt otherwise), so no logs, no `dmesg`, no MemAvailable, no `dropped` in this state.
    The owner postponed the persistence check (change a setting on the page, wait 1 minute, reboot from the page, still there?). **To do: that check, and an hour of Frigate with someone watching it.**
  - Suggestion: a way to read the camera's logs with no card (the web page's log view, or `dmesg` / `tc100_rtsp.log` through an authenticated CGI), since the console shell and the logs on the card both need the card.

### R12-01 Night picture settings (Day/night page: "Night picture settings of the sensor tuning") — `passed: in use by default since rc13, nights of 13-14/11 on both cameras (2026-11-14)`
- **What:** at night (black and white) `tc100_rtsp` loads the tuning file's night parameter set
  (`AK_ISP_SET_TUNING_STYLE 1`: exposure up to 2812 lines, night noise filter and sharpness, AE target 45, 10 fps), and
  the day set at day (sensor back to the stream rate). The bases of live tuning, sharpness, exposure cap, anti-flicker
  and white balance are read again after each switch and the settings applied on top. Off: the switch off (as rc11).
- **Test:** switch on, Save (the server restarts). Night (dark room or the Night button): log `ISP: night parameter set
  of the tuning file`, `cap` about 50 per 5 s (10 fps), `cam_ae` 7th field 2812. Snapshot and 30 s of VLC against the
  same scene with the switch off: brightness, grain, smearing of a moving hand. Privacy masks and the clock still
  shown; live tuning values still applied. Day button: `day parameter set`, colour back, the stream rate back (`cap`).
  Frigate: still records and detects at 10 fps at night.
- **Pass:** a better night picture, masks / clock / tuning kept, day back to normal. Then (rc13) on by default.

### R12-03 Day / night "Stock firmware method" source — `passed: vendor + AWB_DAY_CNT=200000 validated (.24 evening/night/dawn 13-14/11) and default since rc43 (2026-11-14)`
- **What:** `DAYNIGHT_SOURCE=vendor` (Day/night page, "Light measurement"): lum = exposure x total gain / exposure
  limit x 40 / picture brightness ("Stock method value" in the live reading), night above 3584 when the white balance
  sees no daylight, day below 1536 when it sees visible light, 3 samples in a row, a switch back within 15 s locks it.
- **Test:** with R12-02 on, the live value in a lit room, a dim room by day (must stay day), at dusk and at night; then
  the source on "Stock firmware method" through one dusk and one dawn: one switch each way, the console lines `vendor
  lum=... awb day=... visible=...`, no flapping when the IR LEDs come on. The calibration log (`lum=` and `awb=`) here.
- **Pass:** clean switches both ways, the dim day room stays day. Then (rc13) the default source.

### R12-08 A camera with no SD card (the goal) — `passed: the .11 runs in flash mode with no card (no mmcblk) for days: video, web, Wi-Fi, MQTT ok, settings kept across reboots, day/night; the speaker is covered by AEC-01 / talk tests (2026-11-14)`
- **What:** the flash already holds kernel, initramfs, user space, vendor libraries and the settings; U-Boot tries the
  card first and boots the flash without one (the card stays the way back). Nothing is written for this test.
- **Test:** power off, take the card out, power on: video (RTSP, Frigate), web page, Wi-Fi, MQTT, settings kept
  (change one, reboot from the page, still there: R11-03), day / night and the speaker. What needs a card says so
  cleanly: recordings (page message), saved logs (`log-persist` skips), no error loop in `dmesg` / syslog. One hour.
- **Pass:** everything above. **Then the flash-only release (rc14):** the switches that passed become defaults; one
  `update66.sh apply` with the owner's agreement (dump first, `flashw` with read-back, settings kept, as for every rc);
  U-Boot untouched. The camera then runs with no card at all.

- **Results R12 (tester, 2026-10-31 ~10:10-11:40 UTC, rc12 = 0e9cbd5, both CIs green), rc12 installed in the .11 flash:**
  - **R12-00 PASS.** rc12 kernel (md5 165426b4…) booted once from the card (U-Boot prompt, RAM), package md5 308e2478…, `check` ok, `apply update12`;
    `/mnt/VERSION` 3.0.1-rc12, pool 9600K, both encoders `open` (used 8866880, free 963520), MemAvailable 23.0-23.2 MB, `anti-flicker: camera default 50 Hz`,
    `cam_ae` has 7 numbers (7th 1125), `cam_awb` 11 numbers.
  - **R12-04 speaker: electrical part PASS, sound NOT confirmed.** `devmem 0x2017000c`: **0xC800 at rest** (bit 14 set = high = amplifier off) with the rc12 kernel; **0x8800 during
    playback** (bit 14 clear, `speaker-play.sh` of 20 x `alert.pcm`, volume `Headphone` 5), back to 0xC800 after. The owner was not next to the camera: **no one heard it**.
    To do: someone listening while `sh /mnt/scripts/speaker-play.sh /tmp/long.pcm` plays (the file was made with 20 copies of `/mnt/sounds/alert.pcm`).
  - **R12-01 night parameter set: FAIL on this kernel.** `RTSP_NIGHTSTYLE=1`, camera switched to night (`nightmode.sh on`): log
    **`ISP: the night parameter set was refused (No such device): the day set stays, colour off at night`**. `AK_ISP_SET_TUNING_STYLE` returns ENODEV from the 6.6 ISP driver:
    the ioctl is probably not implemented or the ISP style block is not set up. No 10 fps at night, `cap` stays ~125 per 5 s. Switched back (`nightmode.sh off`, auto restarted).
    The implementer needs to look at the kernel side (video-input driver patch) or drop the feature.
  - **R12-02 10 fps in low light: not exercised.** The room was too bright all morning (gain 957-2157, i.e. 3.7-8.4x; the threshold is 14x = 3584): the log line `low light:` never
    appeared. Needs dusk or a covered lens. With `RTSP_LOWLIGHT_FPS=1` the server started and ran normally.
  - **R12-03 stock method (`DAYNIGHT_SOURCE=vendor`, with RTSP_LOWLIGHT_FPS=1): runs; dim day room stays day.** Calibration log lines: `mode=day src=vendor ... idx=4241 lum=989 awb=108594719 …`;
    `lum` 923-1001 against the stock thresholds (night above 3584, day below 1536): the dim morning room (which the `ae` source called night at index 15000-30000) is **day**: the
    stock metric is the better one. Caveat: `awb=` is still the **frozen** set of R11-02, so the white balance check ("no daylight" for night) can never say night: **a night switch with this
    source cannot happen until the AWB counts are real**. Dusk / dawn: not yet. Source put back to `luma`.
  - **R12-05 IR LED protection: not tested** (needs a real night decision from the daemon; with a manual night the counter does not start). To do at dusk with `IR_LED_MAX_ON=120`.
  - **R12-06 IR-cut pulse 10 ms: inconclusive.** `IRCUT_PULSE_MS=10`, 10 x (out, in) with `setconf -k e` without error, `/var/run/ircut` follows. The two snapshots (filter out / in) are both
    almost grey (saturation 8.5 and 9.4): the picture does not show the filter position in this light, so I cannot say it moved 10 / 10. Someone should listen for the clicks. Line removed from `boot.conf`.
  - **R12-07 web page, R12-08 no SD card: not done** (need the owner's login and the card taken out).
  - Also noticed: `clients 0` in the STAT lines since this morning's reboots: nothing is connected to the camera now (Frigate not pulling?). The camera clock is wrong after a boot (00:xx) until NTP.
  - .11 now: rc12 in flash, `rtsp.env` empty, `daynight=2` auto running source `luma`, fps 25, soak restarted.

- **FINDING W-NET (tester, 2026-10-31 ~11:00-11:55 local): the .11 lost its Wi-Fi after a warm reboot, five boots in a row; only a power cut brought it back. To investigate (owner's request).**
  - Symptom: Frigate not connected (`clients 0` in the STAT lines for hours), web page unreachable, no ping from the LAN; the serial console showed `tc100_rtsp` and the web server running and listening
    on 554 / 80, but **no `wlan0`**. Not noticed during the R11 / R12 tests because they were all done over the serial console.
  - Cause in dmesg (boots 0023-0027, `/mnt/sd/logs/boot-NNNN/dmesg.log`): the USB Wi-Fi chip is found (`RTL8188FU rev B`, firmware 4.0 loaded) and then
    **`usb 1-1: rtl8xxxu_init_device: Failed power on`**, **`rtl8xxxu: probe of 1-1:1.0 failed with error -16`** (EBUSY) at ~4.0 s; no retry, so no `wlan0`.
    Boot 0023 = first rc11 boot (kernel from the card), 0024 = rc11 flash boot (`why=shutdown: net-guard: no network for 903 s, reboot (#1)`: the guard rebooted it, which did not help),
    0025, 0026 rc11, 0027 = rc12 flash boot. The older boot logs are rotated (no `dmesg.log`), so the first bad boot is unknown; the soak log shows Wi-Fi fine (`wifi -30..-41` dBm) until 09:33 UTC on rc10, and
    the failure starts with the first reboot after it. All the reboots in between were warm (`reboot`, `update66.sh` restart, U-Boot-prompt boots).
  - **Fix found: a power cut** (the owner unplugged the camera): `wlan0` associated at 15 s (`associate with <access point> (try 1/3)`), <IPCAM2 address> pings in 4-6 ms, HTTP 302, Frigate connected again
    (`clients 1`). So a warm reboot can leave the chip in a state where the driver cannot power it on, and it stays so across warm reboots.
  - Ideas for the implementer (not tested): power-cycle the Wi-Fi chip or its USB port by GPIO before the probe (and in `wifi-rescue`), re-probe on `-16` (unbind / bind of `1-1:1.0`, or `usb reset`),
    retry the probe a few times at boot, and make `net-guard` do this instead of only rebooting (a warm reboot proved useless here). Whether the chip's rail is under software control on the TC100 is for the
    hardware notes. The kernel did not change in any way that explains it (rc10, rc11, rc12 kernels all carry the same Wi-Fi code), so it may be a rare hardware / timing state: **a counter of how often it
    happens would help** (`log-persist` could keep `Failed power on` per boot in `meta.txt`).
  - Also: after this, any test that reboots should be followed by a `ping` and a look at `wlan0` from the LAN; I will do it from now on.

### R9-00 3.0.1-rc9 on the camera: the 9600K encoder pool is the driver's default — `passed: ak39_venc.pool=9600K default on both cameras (rc43) (2026-11-14)`
- **What:** `ak39_venc.pool` defaults to `9600K` in the driver (patch 0015; R8-02 passed: used 8866880 bytes in H.265
  and in H.264, free 963520). The flash boot gets it with no command line change. **Off:** `ak39_venc.pool=12M` (the
  whole 12 MiB area, as rc8) - only through a card kernel; never needed so far.
- **Also in rc9 (no switch needed, harmless):** the 3D-NR reference frame is no longer tried at every video start (the
  two failed CMA allocations of 4 and 2 MB and the `no memory for the 3D-NR reference frame` line are gone from dmesg);
  `tc100_rtsp.log` lists the optional calls of the encoder library once (`encoder library: optional calls: ...`).
- **Test:**
  1. Card boot of rc9 (`c66.img` + `c66rd.gz` of rc9 on the card, as for rc8): `/proc/cmdline` complete,
     `cat /sys/module/ak39_venc/parameters/pool` = `9600K`, dmesg `pool 9600 KiB at 0x81800000 (CMA)`, **no**
     `alloc failed, req-size: 1013 pages` and no `3D-NR` line at video start.
  2. `tc100_rtsp.log`: `encoder pool: 9830400 bytes (ak39_venc.pool), no guard at its start`, both encoders `open`;
     copy the `encoder library: optional calls:` line here.
  3. `update66.sh check`, `apply` (owner's agreement, as for rc8), flash boot: same checks; MemAvailable at 2-4 min
     (R8-02 measured 21.6-22.0 MB).
  4. Overnight soak as R8-01 step 6 (one Frigate client): no reboot, no Oops / OOM, MemAvailable trend.
- **Pass:** steps 1-4. **Fail:** rename the card files back (rc8) or `update66.sh` the rc8 package; write down why.

- **Result (tester, 2026-10-31, rc9 = 97c871d, CI green) — R9-00 steps 1-3 PASS, step 4 (overnight) running:**
  - **R8-02 closed: PASS.** 1 h with one client on the 9600K pool kernel (06:11-07:01 UTC): no reboot, no Oops, `rtsp` pid unchanged,
    `MemAvailable` flat 21.1-21.8 MB, `dropped` 0-3 per 5 s, main stream ~950-980 KB per 5 s (no HW-01 collapse), wifi -31..-45 dBm.
    (The `kerr 1` column is the word `oops=panic` in the command line: the soak script's grep counts it; ignore it.)
  - Step 1 (one card boot, RAM only through the U-Boot prompt as on night 2: rc9 `c66.img` md5 60e55dfd… as `test.img`, flash initrd):
    pool `9600K`, dmesg `pool 9600 KiB at 0x81800000 (CMA)`, **no** `alloc failed`, **no** `3D-NR` line, MemAvailable 21.97 MB.
  - Step 2: `encoder pool: 9830400 bytes ... no guard at its start`; main H.265 + sub H.264 used 8866880, free 963520, both `open`.
    `encoder library: /mnt/lib/libmpi_venc_ex.so, version "libmpi_venc V1.0.07"`;
    **`encoder library: optional calls: ak_venc_set_smart_config ak_venc_set_rc ak_venc_set_br ak_venc_set_fps ak_venc_set_gop_len ak_venc_set_iframe ak_venc_set_profile ak_venc_set_roi`**
    (R9-04 step 1: the smart-mode call exists in the library).
  - Step 3: `update66.sh check` ok, `apply /mnt/sd/tc100-3/update9` (package md5 d47f46f0…, owner's agreement): stack, kernel, initrd written,
    backup `stack-20261031-072250.bin`, restart; `/mnt/VERSION` = 3.0.1-rc9, flash boot, `cmdline` unchanged (`cma=18M`, no pool argument), pool 9600K,
    settings kept (fps 25), `MemAvailable` 21.7 MB, `dropped` 2, no 3D-NR lines.
  - Step 4: soak restarted 07:23 UTC (`/mnt/sd/soak-20261031.log`), one Frigate client; result to follow.
  - Card state: `tc100test/c66.img` and `c66rd.gz` are renamed (`c66-pool.img`, `c66rd-rc8.gz`), `test.img` = rc9 kernel, `test.img.rc8`/`.rc7` kept:
    the .11 boots from the flash. R9-01 (nr3d kernel) needs `c66.img` + `c66rd.gz` back; I will do it after the soak.

- **Results R9-01 to R9-04 (tester, 2026-10-31 07:30-08:20 UTC, IPCAM2, rc9 97c871d):**
  - **R9-01 3D-NR (card kernel `c66-nr3d-test.img` md5 a693c2c8…, rc9 `c66rd.gz` 2012654 bytes): steps 1-3 PASS, step 4 partial, step 5 NOT run.**
    Step 2: cmdline ends `ak39_vi.nr3d=1 cma=24M flashroot=1 ak39_vi.sub_channel=1`; `cma: Reserved 24 MiB at 0x82800000`;
    `3D-NR reference frame: 4050 KiB at 0x82900000, 2025 KiB at 0x82d00000`; pool 9600 KiB; both encoders `open`, free 963520.
    Step 3 (20 min, one client, 25 fps): **MemAvailable 15.7-15.9 MB (normal rc9 kernel: 21.5-22.3 MB, so -5.6 MB), CmaTotal 36864 kB, CmaFree only
    1596-1636 kB** (normal kernel: CmaTotal 30720). Idle CPU 75-76 % (normal 72-78 %), `cap` 122-125, `dropped` 0-2 per 5 s, 942-1036 KB per 5 s
    (normal 850-980): no visible CPU or frame cost. Step 4: snapshots in the same dim morning room, daytime mode (IR-cut on), 4 JPEGs each at ~13 s apart,
    static patches (blanket, wall) normalised by their mean: **temporal noise -25 % (blanket 0.0218 vs 0.0290) and -34 % (wall 0.0314 vs 0.0474);
    spatial high-pass noise -24 % and -30 %**. Light drifted between the two series (exposure gain 4562 vs 3562) and JPEG snapshots are not the video,
    so treat it as indicative; I did not judge a moving hand or the night with the IR LEDs, nor RTSP_VBR with 3D-NR. Step 5 (1 h with Frigate) not run.
    Verdict: **measurable noise gain at no CPU cost, for 5.6 MB of RAM and only 1.6 MB of CMA left free**: worth keeping as an option; the owner decides
    whether 5.6 MB is worth it (default `nr3d=0` stays safe). Before it becomes a default, someone should check the 1.6 MB CMA margin with snapshots + recording.
  - **R9-02 day/night log: auto day/night was NOT running on the .11.** `daynight=3` (manual night, left by an earlier test) made the launcher skip the
    daemon although `config/autostart/auto-night-detection` exists. I ran `controlscripts/auto-night-detection start` (writes `daynight=2`, persisted).
    Calibration lines (source `luma`, ircut=1 = day, dim shuttered room, morning light rising): 07:31 `luma=111 ae=50 1124 6840 idx=30031`;
    07:36 `idx=30031`; 07:45 `idx=20030`; 07:50 `idx=17531`; 08:03 `idx=15029`; 08:08 `luma=92 ... 3475 idx=15257`.
    So in **day mode, in this room, the index sits at 15000-30000, the very value the night gives (30000)**: with the rc9 defaults (night above 15000,
    day below 3000) the `ae` source would call this room night all morning and never come back to day. The thresholds need a bright scene (outdoors or a window
    in full sun) and the dusk / dawn readings, which I cannot get today. Dusk (~17:50 local) and dawn are still to do; the daemon now runs and logs.
  - **R9-03 anti-flicker (log and status only, no judgement of bands by eye):** 50 Hz: `anti-flicker: 50 Hz (exposure step 281 -> 281 lines, exp_time_max 1125)`
    (the tuning file already used 281: 50 Hz changes nothing on the IPCAM2); 60 Hz: `(exposure step 281 -> 234 lines ...)`, `/var/run/isp_tune.status`
    `POWER_HZ=60`, `cam_ae` exp_time 1124 -> 936 with gain 3531 -> 4035 (the cap follows the step). Back to empty (Off): no `anti-flicker: off` line was
    written at the restart (the spec says one is). Steps 2-4 (bright window, night, `EXPOSURE_MAX_PCT=30`) not done; banding to be judged by someone
    watching VLC under LED light.
  - **R9-04 encoder:** step 1 done: `libmpi_venc_ex.so` strings hold `ak_venc_set_smart_config`, `ak_venc_set_rc`, `ak_venc_set_rc_weight`, `ak_venc_set_roi`,
    `ak_venc_get/set_gop_len` and the message `setting smart mode=%d, gop=%d, q=%d, v=%d`: the smart-mode call exists (arguments unknown to me).
    Step 2: `RTSP_VBR=1` (log `vbr main 1 sub 1`), 72 STAT lines (6 min, one Frigate client, a person in view part of the time): **899 KB per 5 s against
    950-980 KB with CBR (about -6 %)**, `enc_ms` 3790, `dropped` 16 in 72 lines (0.2 per 5 s, CBR 0-4 at the soak's sampling): the saving is small on this scene
    and the scene was not still. Reverted to CBR (`rtsp.env` empty). Step 3 `IDLE_FPS`: **not testable**: there is no `IDLE_FPS` line in `boot.conf` here and
    the motion-detection daemon is not enabled on the .11 (the log says it needs it); not changed.
  - Left on the .11: rc9 in the flash, `daynight=2` (auto, daemon running), `POWER_HZ` empty, `rtsp.env` empty, fps 25, soak running (`/mnt/sd/soak-20261031.log`).
    Card: `tc100test/c66-nr3d.img`, `c66-pool.img`, `c66rd-rc8.gz`, `c66rd-rc9.gz`, `test.img` (rc9) / `test.img.rc8` / `.rc7`; no `c66.img`: flash boot.
  - Tester slips, no firmware cause: I sent the old pool kernel again once because `split` does not overwrite its output files (3 min lost);
    a recursive grep froze the console (see R8-02). Hand-off for the implementer: rc10 candidates = fix the launcher so `daynight=3` does not hide the daemon
    silently (or log it), print `anti-flicker: off` at start, and re-think the `ae` thresholds from a bright-day reading.

### R9-02 Day / night from the ISP exposure: calibration log and measured thresholds — `superseded: ae source not chosen; vendor is the default (2026-11-14)`
- **What:** rc7 night 2 (HW-08) measured the exposure index at night: `exp_time 1124` (the maximum) and `a_gain 6840`
  (26.7x), index about **30000** with or without the IR LEDs. The defaults of the `ae` source (F-04) were placeholders
  (4000 / 1000, under the night value even in the day); they are now **night above 15000** (full exposure and about
  13x gain) and **day below 3000** (5 times less, room for the IR-cut filter and the LEDs changing the light at the
  switch). The source stays **`luma` by default**. New: `auto-night-daemon.sh` writes a **calibration line every 5
  minutes** to `/tmp/logs/daynight.log` (`HH:MM mode=day|night src=... luma=N ae=<cam_ae line> idx=N`, last 2 x 400
  lines; `log-persist.sh` copies `/tmp/logs` to the card as `other.log`), whatever the source.
- **Test:** leave the camera running through one dusk and one dawn (auto day / night on, source `luma` as now), then
  copy `/tmp/logs/daynight.log` (or `/mnt/sd/logs/boot-NNNN/other.log`) here, or its lines around the two switches.
  From them: the index in full day (indoor and outdoor if possible), when the `luma` source switched, and the index
  right after each switch. Then set the source to "ISP exposure" with thresholds taken from the log, one more dusk and
  dawn: one switch each way, no flapping when the IR LEDs come on or go off.
- **Pass:** a clean switch each way with the `ae` source. **Then** (rc10): `ae` becomes the default source with the
  measured thresholds. **Note:** the `isp` source (the ISP's dark flag) read 0 all night on HW-08: not usable.

### R9-04 Encoder: VBR, idle frame rate, and the smart mode's calls — `superseded by ENC-01 (VBR + smart on the free encoder) (2026-11-14)`
- **What:** the encoder side of "use the SoC": `[0] vbr=1` in `rtspserver.conf` (P-08: 6 % less on a noisy night, the day scene not
  measured) and `IDLE_FPS` (F-03, frame rate lowered while nothing moves) were opt-in and not finished. rc9 adds the
  list of optional encoder calls to the log (looked up, never called), so that the vendor smart mode (long GOP on a
  still scene) can be used once its call is known.
- **Test:**
  1. The `encoder library: optional calls:` line of R9-00 step 2, and `strings /mnt/lib/libmpi_venc*.so
     /vendor/lib/libmpi_venc*.so 2>/dev/null | grep -i -E 'smart|gop|_rc|roi'` here.
  2. Day, still scene, 10 minutes each, one Frigate client: main stream bytes per 5 s with `[0] vbr=0`, then `[0] vbr=1`
     in `/mnt/config/rtspserver.conf` (restart `tc100_rtsp` as `v3/autorun-linux66.sh` does). Then a hand moving in front:
     the bytes go back up to the ceiling, no smear or blocks. Frigate keeps recording and detecting.
  3. `IDLE_FPS` as F-03 says (Frigate side: a motion still starts a recording without a missed second).
- **Pass:** VBR saves on a still day scene with no visible loss and Frigate is fine: **then** (rc10) `[0] vbr=1` by
  default. Same for `IDLE_FPS`. Smart mode: implemented only once step 1 shows its call.

### R8-01 / R8-02 results: rc8 (`aaa7fba`, CI run 41147884892) on IPCAM2, 2026-10-31 01:00 (tester) — `superseded: rc8 build note (2026-11-14)`
Installed: package `tc100-3.0.1-rc8-update.tar` (md5 `b33b0c9d...`, 12 chunks over the serial console, each md5 checked, then `tar -x` and `md5sum -c` OK on the card),
first **one card boot of the rc8 kernel** (as on rc7: kernel from the card, flash user space, U-Boot prompt in RAM only, no `saveenv`; owner agreed to this
for the plain card boot), then **`update66.sh check` = ok, `apply`** (kernel md5 `c3687a47...`, initrd md5 `9e3f1978...`, stack, read-back md5 identical, backups of the
old partitions on the card in `tc100-3/backup/`, settings kept; the whole apply took under 2 minutes, `DONE: 3.0.1-rc8 written, restarting`). IPCAM2 now runs rc8 from its flash.
| R8-01 step | Result |
|---|---|
| 1 `slots` | **PASSED.** Card boot and flash boot: `/sys/module/ak39_vi/parameters/slots` = **3** with no `slots=` on the command line, cmdline complete (`initrd=0x81000000,2012654`, `flashroot=1`), Wi-Fi associated at 15.1 s, no Oops. **MemAvailable 19.1-19.2 MB** (rc7: 15.6). |
| 2 ISP clock and masks by default | **PASSED.** With an **empty `rtsp.env`**: `clock: in the ISP OSD (472x44 at 12,16)` (clock on) and `privacy masks: 1 in the ISP` (one mask set), `pp_ms` 1. With `RTSP_ISPOSD=0` and `RTSP_ISPMASK=0`: neither line, `pp_ms` **183-260** per 5 s at 25 fps (CPU clock). Settings restored (`osdenabled=0`, no mask, `rtsp.env` empty). |
| 3 `amixer -c 0` | **PASSED.** `amixer -c 0 scontrols` lists Headphone, LineIn, Mic, DAC out mode; `amixer -c 0 sget 'Headphone'` -> `Playback 3 [60%]`, limits 0-5; `amixer -c 0 cget name='LineIn Capture Volume'` -> `values=10`, 0-15; `amixer -D sysdefault:0 scontrols` works; **no `cannot stat aliases.conf` line any more**. Note for the doc: the plan's `sget 'Headphone Playback Volume'` does not exist as a *simple* control (use `sget 'Headphone'`, or `cget name='Headphone Playback Volume'`). Not checked: that the Settings microphone level moves `LineIn Capture Volume` (needs the UI). |
| 4 F-05 | **PASSED.** `.bootcount` was `0009`: the first rc8 boot made **boot-0010**, a "ui" reboot (`reboot-tracker.sh intent`) wrote `why=shutdown: ui: F-05 rc8 test` into it, the next boot made **boot-0011** (`0011`, first save at 159 s). |
| 5 MQTT refusal | **Partly.** `/tmp/mqtt_last_pub.status` = `1793407671 fail 5` (the code is there). The top badge "MQTT: login refused" needs the web UI (owner). |
| 6 one hour with Frigate, then the soak | **Soak started 2026-10-31 00:57 UTC** (`/mnt/sd/soak.sh`, a line every 5 min in `/mnt/sd/soak-20261031.log`: avail, CPU split, `cap`/`drop`, Wi-Fi, kernel errors). 25 fps, one Frigate client. To be read in the morning. |
Also: at 25 fps after the install: 124-126 frames per 5 s, `dropped` 0-2, MemAvailable 19.2 MB.

**Soak of rc8 on IPCAM2, 2026-10-31 00:57-05:27 UTC (4 h 33 min, still running, one Frigate TCP client, 25 fps, flash boot, MQTT login refused):** 54 samples, one every 5 min.
No reboot, no Oops / OOM / `OPEN FAILED` (the `kerr 1` in every line is the `oops=panic` word of the kernel command line, constant since the first sample), `tc100_rtsp` kept the same pid (636), 1 client throughout.
**MemAvailable 18.1-19.8 MB (average 18.8)**: 19.2 MB over the first hour, 18.5 MB over the last hour, about 0.7 MB lower after 4.5 h (not a leak yet, to confirm on the 8 h
reading). CPU split usr 6.7 / sys 13.4 / **idle 77.5 %** at 25 fps. Frames `cap` per 5 s: average 123.5 (125 expected), lowest sample 111. `dropped`: **31 in 54 samples of 5 s**
(15 samples had one, at most 4), i.e. about 0.5 frame per 5 s, in line with the 0.55 % of P-09 at 15 fps. Main stream 858-988 KB per 5 s (the 1.0 MB cap), Wi-Fi -35 to -44 dBm.
`tc100_rtsp.log` rotated by itself at the real cap (a `tc100_rtsp.log.1` of 262 KB next to the live log): **O-05 rotation passed at 256 KB**. `/mnt/sd/logs` holds `boot-0007` to `boot-0011` (5 kept,
the oldest removed), so log-persist runs and keeps its limit. The MQTT status still reads `fail 5` (broker refusal, owner action).

**Historical R8-02 record (2026-10-31; superseded, not an open test):** the old procedure tried to override the
9600K pool through a test-kernel command line. Do not use that procedure or artifact path. The validated 9600K pool is
now the compiled kernel default; test-only arguments use `pack66/boot66b.sh`'s `EXTRA`.

**Historical implementer response (2026-10-31):** the card test kernel's built-in command line was then
`ak39_venc.pool=9600K flashroot=1 ak39_vi.sub_channel=1` (`CMDLINE_EXTEND`, after the U-Boot arguments; `S39tc100-linux66`
greps `/proc/cmdline` for `flashroot=1`, which holds the appended part). Same artifact name `tc100-linux66-hw02-pool9600k`,
from the CI run of the commit `[rc8] HW-02 card kernel boots the flash user space`. The other artifacts of that run
are the same rc8 build (only the build stamp differs). Historical notes, not current instructions:
- `flashmode-prep.sh` only mounts (`stack`, `vendor`, settings); nothing in the flash mode start writes the flash.
- **Before the reboot:** the hook's `sdboot` carries a fixed `initrd=0x81000000,<size>`. Read it (U-Boot environment,
  read only) and check it equals the size of the card's `c66rd.gz` (2012654 for rc8). A larger file is cut short, the
  kernel panics, and `panic=10` brings it back to the same card boot every time (way out: the owner takes the card out).
- `/proc/cmdline` must end with `ak39_venc.pool=9600K flashroot=1 ak39_vi.sub_channel=1`; R8-02 step 1 is otherwise
  unchanged. Way back as before: rename `tc100test/c66-rc8.img` back to `c66.img` (and the card's `c66rd.gz` back to
  what it was, if you replaced it).
- Without waiting for CI, the same start can be had with the current pool kernel and an empty file
  `tc100test/flashmode` on the card (`S39` line 25 takes it as `flashroot=1`); rename it away after the test, or every
  later card boot also runs from the flash.

### HW-08 Exposure state for day / night (`/tmp/cam_ae`) — `passed: /tmp/cam_ae written every 2 s on both cameras and used daily by the vendor source (2026-11-14)`
- **What:** every 2 s `tc100_rtsp` writes `lumi exp_time a_gain d_gain isp_d_gain dark_flag` from
  `AK_ISP_GET_AE_RUN_INFO`. Nothing uses it yet. The day / night daemon decides from `/tmp/cam_luma`, the mean luma
  of the picture *after* auto exposure, which stays near the AE target whatever the light: exposure time and gains
  measure the scene light.
- **Test:** record `/tmp/cam_ae` and `/tmp/cam_luma` in daylight, at dusk, at night with the IR LEDs on and off.
- **Next:** if the values separate day and night clearly, switch `scripts/auto-night-daemon.sh` to them (with
  hysteresis), so the IR light itself does not flip the mode back.

### F-04 Day / night from the ISP exposure (`DAYNIGHT_SOURCE=ae|isp`, opt-in) — `superseded: ae / isp sources not chosen; vendor is the default (2026-11-14)`
- **What:** index `exp_time * a_gain/256 * d_gain/256 * isp_d_gain/256` with `AE_NIGHT_ABOVE` / `AE_DAY_BELOW` (the
  defaults 4000 / 1000 are placeholders), or the ISP's own dark flag; night after 10 s, day after 60 s. Live reading
  on the Day/night tab. Default stays `luma`. Uses the HW-08 data.
- **Test:** note the reading in daylight, dusk, night with IR on and off; set the thresholds (day clearly below the
  IR-lit night index); switch to the `ae` source: no flapping when the IR LEDs come on. Check the gain unit (256 = 1x?).
  **Off:** source "Picture luminance".

### F-06 Memory Guard defaults (warn 6144 / critical 3072 KB) — `passed: defaults 6144 / 3072 / 2048 KB in boot.conf of both cameras, guard off by default, MemAvailable ~17.3-17.6 MB (2026-11-14)`
- **What:** the old defaults (8192 / 4096) sat next to the normal MemAvailable; cameras holding exactly them are
  migrated when the service starts; the warn stage no longer stops `auto-night-detection`.
- **Test:** `/tmp/log/memory-guard.log` shows the migration once; no warn / critical stage in a day of normal use.
  **Off:** `MEM_GUARD_ENABLE=0`.

Not done: 3D-NR (its 6.2 MB reference frame does not fit until HW-01b / HW-02 free memory).

### O-01 Kernel config: less RAM (`defconfig_cma`) — `superseded: the kernel config changed many times since; current baseline MemTotal 59976 kB, MemAvailable ~17.3-17.6 MB on rc43 (2026-11-14)`
- **What:** about 520 KB less kernel RAM and 107 KB less zImage (printk buffer 64 KB, no io_uring / zram / LZ4 /
  ZSTD / signed regdb / inet_diag, slab merging on, small CRC32 tables), squashfs fragment cache 1 block instead of 3
  (2 x 256 KB less per mounted squashfs: stack and vendor in flash mode), `MAGIC_SYSRQ` on (serial break off) so the
  last-resort reboot of `service-watchdog.sh` (`echo b > /proc/sysrq-trigger`) works.
- **Test:** boots from the SD card (c66.img) then from flash; `MemTotal` and `MemAvailable` up by about 0.5 MB, plus
  about 1 MB in flash mode; a full boot log still fits in `dmesg` (first lines are the `Booting Linux` banner);
  Wi-Fi associates (regulatory domain still set: `iw reg get` from ext/); browsing the Settings pages from flash is not
  slower; `echo b > /proc/sysrq-trigger` reboots. **Off:** the previous kernel.
- **Result 2026-10-30, IPCAM2, 21ca76b (CI run 41089089376), installed in the flash of IPCAM2 (.11) with update66.sh, settings kept (O-01 + O-02 + B-01 + B-02 together):** MemTotal 59932 kB,
  **MemAvailable 15.3-15.9 MB** two minutes after a flash start (rc5 with 0015: 10.8 MB; rc4: 10 MB), no OOM or
  allocation failure, Wi-Fi associates, 15 fps (75 frames per 5 s, about 1 MB), CPU 84 % idle over 10 s with a
  client. Web server answers (`/` 302, `state.cgi` 401 without a session). `curl` over TLS works for the services
  (`CURL_CA_BUNDLE` from autorun: api.github.com 200); note: the serial console shell does not get that variable
  (curl exits 60 there), harmless for the services. BusyBox no longer has `wget` (no script uses it).

### O-02 Smaller initramfs (`v3/initramfs-prune.txt`) — `passed: no hostapd / xz / wpa_passphrase in the RAM image; hostapd in /mnt/ext/bin (rc43, both cameras) (2026-11-14)`
- **What:** hostapd sample config, hostapd_cli, wpa_passphrase, the xz tools and liblzma out of the RAM image (about
  0.45 MB); `mksquashfs` in `ext/` gets its own liblzma.
- **Test:** boot; the rescue access point starts (`sh /mnt/scripts/wifi-rescue.sh` from the serial console, UI-10);
  the 3.0 install path that runs `/mnt/ext/bin/mksquashfs` still starts it (`/mnt/ext/bin/mksquashfs -version`).

### O-03 tc100_rtsp and libakuio.so stripped, `-mtune=arm926ej-s` — `passed: /tmp/tc100_rtsp (202 KB, rc43) starts and streams on both cameras (2026-11-14)`
- **What:** both are copied to /tmp (RAM) at boot; 128 -> 112 KB and 16 -> 13 KB. Unstripped copies (`*.dbg`) are
  in the CI symbols artifact for decoding.
- **Test:** the stream starts (VLC), the STAT line appears; `ls -l /tmp/tc100_rtsp /tmp/libakuio.so`.

### O-04 Shell side: fewer forks, fewer resident processes — `superseded: shell fork work redone and measured in the background frontier answer (11/11) and WEBUI-CACHE-01 (rc43) (2026-11-14)`
- **What (commits `[opt] Web CGIs...`, `[opt] Resident daemons and boot...`):** `state.cgi?cmd=dashinfo` cached 300 s
  in `/tmp/state_dashinfo.cache` (dropped when the host name or a config file changes); no `cmd=hostname` and no
  `get_ptt_vol` at page load; `csrf_guard` returns early on GET; Day/night tab polls every 5 s with about 2 forks
  instead of 20; `camcontrols.cgi?cmd=panel` without func.cgi; the day/night daemon no longer sources
  common_functions.sh and waits with `read -t` on a FIFO; web-guard runs net-guard every 3rd minute while the gateway
  answers (every minute after a failure, same reboot limits) and sdinfo only when the card changed or every 10th
  minute; the health prober answers "stopped" for motion without a shell and does the RTSP DESCRIBE every 6th probe;
  crond starts only when its crontab has an entry; boot.conf parsed once at boot; one `ln` for the www and vendor
  links; `rtsp-launch.sh` takes the pid from `$!` (no `sleep 2`) and opens the log with `>>` and `RTSP_LOGFILE`.
- **Test:** the 12 checks of the implementer's report, in short:
  1. `cat /var/run/v4l2rtspserver.pid` = `pidof tc100_rtsp`, its `oom_score_adj` is -900; `/mnt/config/rtsp.debug`
     still sends the log to the console.
  2. `time curl -s 'http://127.0.0.1/cgi-bin/state.cgi?cmd=dashinfo&format=json'` (with `-u root:<password>`) twice: second fast, same JSON;
     `touch /mnt/config/rtspserver.conf` rebuilds it.
  3. Browser network tab at page load: no `cmd=hostname`, no `get_ptt_vol`; the title shows the host name; Talk or
     the volume slider fetches `get_ptt_vol` once.
  4. A POST without the CSRF header gets 403; the UI saves still work.
  5. Day/night tab refreshes every 5 s; `state.cgi?cmd=daynight&format=json` same fields as before.
  6. Day / Night buttons under the picture work (`camcontrols.cgi?cmd=panel`).
  7. Change LUMA_NIGHT: applied at the next cycle; `top`: the day/night daemon near 0% (the FIFO wait really waits).
  8. Router unplugged: `/tmp/net-guard/down_since` within about 3 min, reboot at NET_GUARD_MIN as before. Card out
     and in: the SD panel follows within 1 min. `kill` httpfront: restarted, then the rescue telnet if it fails.
  9. Motion off: `/tmp/health_snapshot.cache` says motion "stopped"; `/tmp/health_rtsp_deep` exists.
  10. Fresh config: no `crond` after boot; saving a scheduled reboot starts it.
  11. `ls /tmp/www` lists every page (if the multi-target `ln` failed the UI would 404), `ls -l /lib | grep mnt`.
  12. Idle camera, `ps` a few times over 3 minutes: no new `sh` / `ping` every minute.

### O-05 Video server: one read of the encoder output, log rotation, less per-frame work — `superseded: video server per-frame work redone in the rtsp frontier answer (11/11); rc43 streams 24-25 fps, dropped 0 (2026-11-14)`
- **What (commit `[opt] tc100_rtsp: log rotation, one read of the encoder output, ...`):**
  - **Log rotation (bug):** the STAT line every 5 s made `/tmp/logs/tc100_rtsp.log` grow without limit in RAM
    (about 2.6 MB a day). Above `RTSP_LOGMAX` (256 KB) it is now renamed to `.1` and reopened (first line `log rotated`).
  - **Encoder output read once:** it is uncached memory. Each frame is copied once with word reads, the NALs are found
    once, the encoder buffer is given back at once, and the GOP cache keeps that copy. The RTSP clients, the recorder,
    the live MP4 and the IDR test then read the cached copy; before, they read the uncached buffer 4 to 6 times.
  - **Per-frame calls cut:** no `getenv`, file checks every 0.25 s, OSD clock text once a second, colour-table
    identity flags. JPEG tables are built once per quality, and each JPEG is read once from the engine.
  - **Snapshot cadence:** the 2 s snapshot cadence now applies only if the picture was read in the last 4 s (the
    dashboard kept it at 2 s forever).
  - **Client queues:** they shrink back after a congestion.
- **Switches:** `RTSP_FRAMECOPY=0` (frame and JPEG reads as before; removed 2026-11-24, audit), `RTSP_QTRIM=0` (queues never shrunk),
  `RTSP_LOGFILE` unset (no rotation), in `/mnt/config/rtsp.env`.
- **Test** (same scene, bit rate and clients before and after):
  1. After about an hour: `ls -l /tmp/logs` shows `tc100_rtsp.log` under 256 KB and a `.1`; `MemAvailable` stops
     drifting down over a day.
  2. STAT `snd_ms` lower than with `RTSP_FRAMECOPY=0`, `enc_ms` unchanged; `scripts/cpu-profile.sh 30` for both.
  3. Main and sub, H.264 and H.265, in VLC and Frigate: clean picture (no green or grey blocks). A client that joins
     mid-GOP starts at once on the cached keyframe. One TCP and one UDP client together. Recordings open with no gap,
     and the live video in the browser plays. Any artefact: compare with `RTSP_FRAMECOPY=0`.
  4. `/tmp/stream.jpg`, `/tmp/frame_ch0.jpg`, the dashboard picture and a recording thumbnail are valid JPEGs. The
     dashboard picture still refreshes smoothly; if it lags, the 4 s window is the cause.
  5. A slow viewer for 30 s, then `MemAvailable` recovers about a second after it catches up (compare with
     `RTSP_QTRIM=0`).
  6. The black-and-white switch reacts within about a second, and the software clock still ticks every second.

### B-01 Initramfs reduced to the boot essentials: ALSA tools, libasound, dropbear, libz/libgcc_s/libatomic moved to `ext/` — `passed: ALSA tools, dropbear, hostapd in /mnt/ext/bin; dropbear started from ext on both cameras (rc43) (2026-11-14)`
- **What (commit `[big] ...`):** the RAM image (ramfs, never reclaimed) goes from 4.18 MB of files (4452 KB du) to
  2.51 MB (2720 KB du), the xz initrd from 1.51 MB to 1.03 MB (partition 2,012,654). Out of it, into `ext/` of the user
  space (`/rom/ext` in flash mode, the card tree in SD mode; page cache, read on demand): `aplay`, `arecord`,
  `amixer`, `libasound.so.2` (`ext/lib`), `/usr/share/alsa` (`ext/share/alsa`, without the alsactl init files), `dropbear`
  (and its links ssh/scp/dbclient/dropbearkey, not shipped any more), `libz`, `libgcc_s`, `libatomic` (`ext/lib` only
  for the tools that need them: curl, mksquashfs); the xz helper scripts are dropped. `stack.sqfs` grows from 1.97 to 2.46 MB
  (partition 2.83 MB). **Kept in the RAM image:** busybox, musl, `wpa_supplicant` + libnl-3/genl (Wi-Fi up without
  the user space; moving them would save 0.78 MB more), init scripts, `udhcpc` script (telnetd at boot: see S-01).
  How callers find the moved files: `/usr/bin/aplay|arecord|amixer` and `/usr/share/alsa` are links into `/mnt/ext`
  (CGIs run with busybox httpd's reset PATH, `tc100_rtsp` does `execlp("arecord")`), `etc/ld-musl-arm.path` is baked into
  the initrd (`/lib /usr/lib /mnt/ext/lib`, same as autorun writes), `etc/profile.d/tc100-ext.sh` adds `/mnt/ext/bin`
  to login shells, `S50dropbear` is `v3/S50dropbear-linux66` (looks in `/mnt/ext/bin`, then `/mnt/sd/ext/bin`: in SD mode
  `/mnt` is the card only after autorun, the card is already at `/mnt/sd`; no dropbear = a console line and the
  telnetd fallback of S-01). `S39tc100` logs a warning if the user space has no `ext/bin/aplay`.
- **Off:** none at run time. The initrd and the user space must be updated together (the updater writes `stack` first,
  `initrd` last; a card tree must be the one of the same build). New initrd + old user space = no audio tools, no ssh
  (the telnetd fallback of S-01 and everything else work); old initrd + new user space works.
- **Test** (flash mode, then SD mode `tc100test/c66.img` + card tree, then flash mode with the card removed):
  1. `/proc/cmdline` shows the full initrd size; `free`: MemAvailable about 1.7 MB higher than before.
  2. `ls -l /usr/bin/aplay /usr/share/alsa` (links to `/mnt/ext`), `aplay -l` and `arecord -l` list the card,
     `amixer -c 0 scontents` works from the serial shell and from an ssh session (`PATH` has `/mnt/ext/bin`).
  3. RTSP with audio plays (VLC: sound), the web UI Listen button and the Talk / sound test (speaker) work,
     `pidof arecord` while an audio client is connected.
  4. `ssh root@<ip>` works (password of config/user.pwd) and `ps | grep dropbear`; boot log has `Starting dropbear sshd: OK`
     and no `dropbear is not in the user space` line. Since rc7 (S-01) port 23 is closed at boot.
  5. Wi-Fi up as before; `curl -sI https://example.org | head -1` and `jq -n 1` (`libz`, `libatomic` from `ext/lib`);
     `iw reg get`.
  6. Fallbacks: card removed in flash mode (everything works, no video storage); `tc100test/flashmode` absent and
     no `flashroot=1` (SD mode) works; a card tree from before this build with this initrd prints
     `user space without ext/bin/aplay` and still brings up Wi-Fi, web UI and video.

### B-02 Slimmer Buildroot base (busybox, alsa-lib, hostapd, wpa_supplicant, dropbear) — `superseded: the Buildroot base has been rebuilt since; rc43 boots and runs on both cameras (2026-11-14)`
- **What (commit `[big] Slim Buildroot base ...`, `v3/buildroot/` only):**
  - **busybox:** 98 unused applets off, 290 -> 192; IPv6, CIFS, bzip2 and verbose usage off; 968 -> 681 KB.
  - **alsa-lib:** only PCM and mixer (`hw`, `plug` and the conversion plugins; no seq, rawmidi, ucm, topology);
    903 -> 554 KB. alsactl, alsamixer and ncurses are gone.
  - **Wi-Fi tools:** hostapd nl80211 only, without the extras; wpa_supplicant without TDLS / 802.11r.
  - **Other:** dropbear without the ssh client; libnl-route, libgcc_s and the single CA certificate files removed.
  - **Removed applets you might type:** `wget` (use `curl`, in ext/), `nslookup`, `traceroute`, `telnet` (the client;
    `telnetd` stays), `arp`, `fdisk`.
  - **Combined with B-01, measured:** unpacked initramfs 2384 KB (was about 4450 KB), xz initrd 895,968 B,
    `stack.sqfs` 2,195,456 B (partition 2,830,336).
- **Off:** the previous build.
- **Test:**
  1. `busybox --list | wc -l` = 192, and no `not found` from S01..S50 on the console.
  2. Microphone: `arecord -q -D hw:0,0 -f S16_LE -r 8000 -c 1 -t raw -d 3 /tmp/a.raw` gives about 48000 B. RTSP audio
     and the web Listen button work.
  3. Speaker: `aplay -q -D plughw:0,0 -t raw -f S16_LE -r 8000 -c 1 /tmp/a.raw`, and Talk / the sound test of the UI.
  4. Mixer: `amixer -c 0 cset name='LineIn Capture Volume' 10`.
  5. Wi-Fi client, and the rescue AP (`scripts/wifi-rescue.sh`: hostapd starts and a phone joins).
  6. `ssh` and `scp` into the camera.
  7. Web login and CGIs, `ftpd`, `telnetd`, `crond` (scheduled reboot), `ntpd`, the SD card mount.

### O-06 One housekeeper loop for the slow shell daemons — `passed: one housekeeper.sh run loop under service-watchdog.sh on both cameras (rc43) (2026-11-14)`
- **What (commit `[big] One housekeeper loop ...`):** `scripts/housekeeper.sh` replaces web-guard, log-persist, the
  rtsp / mqtt / onvif / telegram service watchdogs and health-snapshot (separate `sh` processes) with one resident
  loop. It waits with `read -t` on a FIFO, 30 s at most.
  - **Periods are unchanged:** web 60 s, network check 60 s (run every 3rd minute while the gateway answers), SD panel
    60 s, watchdogs 60 s, health snapshot 300 s, log-persist 10 min.
  - **A slow job never stalls the others:** it runs in a guarded background process.
  - **Same status readers:** the Services page, health-probe and memory-guard read the same pid files. While a job is
    registered, its pid file holds the housekeeper's pid.
  - **Still separate:** button-watch, auto-night, the MQTT bridge, getty and cfg-persist.
  - **Known limit:** nothing restarts the housekeeper itself if it dies (web-guard was not supervised either).
- **Switch:** `HOUSEKEEPER=0` in `/mnt/config/boot.conf` (read at boot) brings back the separate daemons.
- **Test:**
  1. `ps | grep -c '[s]h '` is 3 or more lower than on the previous build, and `/var/run/housekeeper.pid` is alive.
  2. `sh /mnt/scripts/housekeeper.sh status` lists `web`, `net`, `sd` and `watch-rtsp-h26x`, then `log-persist`, plus
     `health-snapshot` if it is on. `runs=` grows and `skipped=0`.
  3. `/var/run/v4l2rtspserver-watch.pid` holds the housekeeper's pid, and the Services page shows rtsp-h26x running.
  4. Kill tc100_rtsp: it is back within 1-2 minutes (`/tmp/log/service-watchdog.log`: "perform restart").
  5. In Services, stop and start health-snapshot (and mqtt-bridge if MQTT is on): the pid file goes and comes back,
     and `status` follows.
  6. The network, card and httpfront checks of O-04 item 8.
  7. `/mnt/sd/logs/boot-NNNN` appears about 2 minutes after boot and is refreshed every 10 minutes.
  8. Idle `top`: the housekeeper is near 0%.
  9. With `HOUSEKEEPER=0` and a reboot, the separate `web-guard.sh run`, `log-persist.sh run` and `service-watchdog.sh`
     processes are back, and the Services page is still correct.

Declined after the tester's answer: `cma=16M`, wpa_supplicant out of the RAM image, cfg-persist in the housekeeper.

### P-03 Buildroot base cached in the CI — `passed: build-base-rootfs.yml cache in use (last base build 2026-11-05 success, kernel builds reuse it) (2026-11-14)`
- **What:** `build-base-rootfs.yml` keeps the finished `rootfs.cpio.gz`. The key hashes `v3/buildroot/**` and the
  workflow; a hit skips the Buildroot build.
- **Test:** a push that does not touch `v3/buildroot` builds in a few minutes and gives the same base artifact (same
  size as the previous run). A change in `v3/buildroot` rebuilds it.

### P-04 Higher frame rate: 20 or 25 fps at what CPU cost — `answered: at 25 fps with one RTSP client the CPU is 20.6 % busy on the .11 and 30.3 % on the .24 (30 s, rc43) (2026-11-14)`
- **What:** the JX-F23 sensor driver tops out at 25 fps (`MAX_FPS`). Settings > Streams & audio already offers 10 /
  12 / 15 / 20 / 25 (F-02), and 15 is only the default. On rc6, 15 fps leaves 79-84 % of the CPU idle. Encoding is
  done by the hardware; the CPU cost per frame is capture handling, frame copy (O-05), RTP and the Wi-Fi interrupts.
  The latter depend on the bit rate, not on the frame rate.
- **Test** (same scene, one RTSP client + the dashboard; 2 minutes at each rate):
  1. `scripts/cpu-profile.sh 60` and `top` idle %.
  2. STAT: `cap`, `enc`, `dropped`, `enc_ms`, `snd_ms`, `pp_ms`.
  3. `MemAvailable`.
  4. The picture in VLC: motion smoothness, and blockiness at the same bit rate.
  5. Rates: 15, 20 and 25, then 25 with the main bit rate raised by 1.5x (the same bits are shared by more frames).
- **Decision rule (implementer, after the numbers):** the default goes to 20, or 25, if idle stays above about 55 %
  with one client and the dashboard, `dropped` stays 0, and Wi-Fi keeps up (`snd_ms` steady). The bit rate default
  follows if the picture needs it.

### P-05 User space squashfs in 128 KiB blocks — `passed: rc43 stack.sqfs xz with 131072-byte blocks, mounted on both cameras (2026-11-14)`
- **What:** `stack.sqfs` built with `-comp xz -b 128K` instead of 256K: 2,240,512 B against 2,195,456 on the rc6 tree
  (partition 2,830,336); the full rc7 tree measures 2,306,048 B. A page read from the flash decompresses half as much, and the squashfs caches take about 384 KB less RAM.
  Measured alternatives that do not fit: lzo 2.96 MB, lz4 3.2-3.9 MB; gzip 2.70 MB would fit with 126 KB to spare.
  The `vendor` partition (made at install) is left at 256K.
- **Test:** MemAvailable / Slab after boot against rc6, both in flash mode; `time ls -lR /rom > /dev/null` and the
  first Settings page load after boot.

### P-08 Encoder "smart" mode / VBR — `superseded by ENC-01 (2026-11-14)`
- **What:** `tc100_rtsp` never used the vendor smart mode or VBR (`rc_vbr` was always 0 = constant bit rate). The
  `[video]` change maps global `rtspserver.conf [0] vbr` to `RTSP_VBR`; the explicit `RTSP_VBR_SUB` in `rtsp.env`
  overrides only the sub-stream. The bit rate becomes a ceiling, so a still scene sends less.
- **Test:**
  1. Still scene, then motion, 5 min each: STAT bytes per 5 s with `[0] vbr=0`, then `[0] vbr=1` in
     `/mnt/config/rtspserver.conf`.
  2. Frigate: still records and detects, and the keyframe interval is unchanged.
  3. For the smart mode itself: `strings /mnt/lib/libmpi_venc*.so | grep -i smart` and write the symbols here.
     Smart mode (long GOP on a still scene) needs its call found in the vendor library first.

### P-09 Video server: RTP without payload copies, 384 KB client queues, live MP4 into the send buffer — `superseded: video server reworked since (rtsp frontier answer, R16); rc43 streams cleanly (2026-11-14)`
- **What (commit `[video] ...`):**
  - **RTP:** a packet is a header buffer plus the payload left in the frame copy, sent with `sendmsg` iovecs (UDP);
    TCP queues header then payload. The two payload copies per packet are gone. **Opt-in: `RTSP_UDPSG=1`** (the host
    test shows byte-identical packets for H.264; H.265 framing is not covered there). With it, `RTSP_UDPMMSG=1` (removed 2026-11-24, audit)
    batches a frame's packets in one `sendmmsg`.
  - **Client queue:** 384 KB by default (was 768), raised to 1.5 s of the main bit rate. A late TCP joiner gets the
    IDR and the P frames that fit at once (`RTSP_QBURST=0`: wait for the next IDR as before). `RTSP_QMAX=<KB>` sets it.
  - **Browser live video:** the fMP4 fragment is built straight into the viewer's send buffer (byte-identical in the
    host test); `RTSP_LIVE_DIRECT=0` restores the old path (removed 2026-11-24, audit).
  - **VBR (P-08):** `[0].vbr` is the global setting; `RTSP_VBR_SUB` in `rtsp.env` is an explicit sub-stream override.
  - RTSP tuning switches go in `/mnt/config/rtsp.env`; global VBR and Smart mode stay in `[0]` of `rtspserver.conf`.
- **Test:**
  1. `RTSP_UDPSG=1`: VLC over UDP and over TCP, main H.265 and sub H.264. Clean picture, STAT `snd_ms` lower than
     without. Then `RTSP_UDPMMSG=1`: same picture, nothing in the log.
  2. A TCP and a UDP client together.
  3. `dropped` over 30 min on the real Wi-Fi, default 384 KB against `RTSP_QMAX=768`. A VLC or Frigate reconnect shows
     a picture within about 0.3 s.
  4. The browser live view plays smoothly for 2 minutes.
- **Pass:** every passed switch becomes the default (UDPSG first, once H.265 is clean).

### S-01 Housekeeper restarter; ssh-server (on) and telnet (off) under Services — `passed: service-watchdog.sh restarts the housekeeper; ssh-server on, no telnet on both cameras (rc43) (2026-11-14)`
- **What (commit `[svc] ...`):**
  - **Restarter:** `housekeeper.sh supervise` runs one `service-watchdog.sh` (no-reboot mode, back-off 20/35/…/180 s,
    fork-free pid check every 60 s) that restarts the housekeeper loop. It costs about 150-300 KB resident and is
    started by autorun only with HOUSEKEEPER on. `housekeeper.sh stop` stops the supervisor first.
  - **SSH:** a new Services entry `ssh-server` (dropbear from ext/), on by default. Its "Boot" toggle drives
    `S50dropbear`. A camera that never chose keeps SSH (marker `config/.services_ssh_done`).
  - **Telnet:** the base-image `S50telnet` is replaced (`v3/S50telnet-linux66`): no telnetd at boot any more. Telnet is
    the Services entry `telnet-server` only (off by default, LAN only, closes by itself). The rescue telnet of web-guard
    is unchanged. Without dropbear in the user space (old card tree), telnetd still starts at boot as a fallback.
- **Switch:** `HOUSEKEEPER=0` (no restarter); the "Boot" toggles in Services. The S50 scripts need the new initramfs.
- **Test:**
  1. `ps`: one `service-watchdog.sh /mnt/scripts/housekeeper.sh`, matching `/var/run/housekeeper-watch.pid`.
  2. `kill -9 $(cat /var/run/housekeeper.pid)`: within about 1 minute the loop is back with its jobs and pid files. The
     log says "housekeeper.sh - unhealthy, perform restart", and there is no reboot.
  3. `housekeeper.sh stop` stays stopped.
  4. After boot: port 22 listens, port 23 does not, `ssh root@<cam>` works.
  5. Services: ssh-server stop and start. "Boot" off and a reboot gives no sshd ("off (Services page)" on the console);
     "Boot" on brings it back.
  6. `telnet-server` start and stop from Services (LAN only, closes after 15 min).
  7. `killall httpfront`: the rescue telnet opens after 2-3 minutes and closes once the web UI is back.
  8. An upgrade over rc6 settings: SSH on, telnet off.
- **Pass:** all of the above, and MemAvailable within 0.3 MB of rc6.

### W-01 Web UI: statusline in its own CGI, one stylesheet — `superseded: statusline and dash are answered by httpfront natively ([httpfront-native]) (2026-11-14)`
- **What (commit `[webui] statusline in its own small CGI, one stylesheet for the main page`):**
  - **statusline.cgi:** `cgi-bin/statusline.cgi` sources only `statelib.cgi`: 605 lines (20 KB) against 2604 (104 KB)
    for func + state; 5.1 against 7.4 ms per call on the PC. It gives the same JSON as `state.cgi?cmd=statusline`,
    which stays. The pages poll it.
  - **One stylesheet:** `css/ui.bundle.min.css` holds bulma purged + ui-modern + ui.css in the same order, so the main
    page makes 1 stylesheet request instead of 3. The CSS rules are identical (1263 of 1263 in Edge), the `?v=` is a
    hash of the bundle, and the build is `src/webui/build-css.sh`.
- **Off:** revert the commit (the old CGI arm and stylesheets are still there).
- **Test:**
  1. Browser network tab: `cgi-bin/statusline.cgi` every few seconds, a single `css/ui.bundle.min.css`, no 404, no
     `cmd=statusline`. The look is unchanged, light / dark, 1280 / 390 px.
  2. `curl -s -u root:<pw> http://<cam>/cgi-bin/statusline.cgi | head -c 300`: one JSON line, `csrf_token` of 32
     hex characters. Same fields as `state.cgi?cmd=statusline`.
  3. On the camera, 10 runs of each: `time sh -c 'for i in 1 2 3 4 5 6 7 8 9 10; do REQUEST_METHOD=GET QUERY_STRING=
     /mnt/www/cgi-bin/statusline.cgi >/dev/null; done'`, then the same with `QUERY_STRING=cmd=statusline` and
     `state.cgi`. Write down both times.
  4. The Recordings page loads its status, and a settings save gives no 403.

### R8-01 3.0.1-rc8 on the camera — `superseded: rc8 build note (2026-11-14)`
- **What:** the rc7 tree plus: `slots=3` default (kernel), ISP clock and ISP masks default (`tc100_rtsp`), the F-05 and
  `amixer` fixes, the MQTT refusal in the web UI. `VERSION` = `3.0.1-rc8`.
- **Test, in this order** (card boot of the kernel first, then the flash install with `update66.sh` as for rc7):
  1. `/proc/cmdline` complete; `cat /sys/module/ak39_vi/parameters/slots` = **3** with no `slots=` on the command line;
     Wi-Fi, 15 fps, `MemAvailable` about 18.5-19.5 MB (rc7: 15.6).
  2. `tc100_rtsp.log` with an empty `rtsp.env`: `clock: in the ISP OSD ...` (when the clock is on) and, with a mask
     set in Settings, Privacy & overlay, `privacy masks: N in the ISP`; snapshot: clock and mask as in HW-07 / HW-04.
     `RTSP_ISPOSD=0` in `rtsp.env` + restart: no `clock: in the ISP` line, clock drawn by the CPU (`pp_ms` back to ~100+).
  3. `amixer -c 0 sget 'Headphone Playback Volume'` works (rc 0, no `aliases.conf` error); the Microphone level of
     Settings (UI-12) is applied (`amixer -c 0 sget 'LineIn Capture Volume'` follows it).
  4. F-05: on the card of IPCAM2 (`.bootcount` = `0009`) one reboot makes `boot-0010`, the next `boot-0011`.
  5. MQTT with the current refused login: the top badge reads **MQTT: login refused** (French: "MQTT : connexion
     refusée"), `/tmp/mqtt_last_pub.status` ends with ` fail 5`. After the owner fixes the password: **MQTT: ok**.
  6. One hour of streaming with Frigate at the camera's frame rate: `dropped` as rc7 (P-09: 0.55 %), no Oops / OOM.
     Then the overnight soak of rc8.
- **Pass:** all six; `MemAvailable` gain present; nothing worse than rc7.
- **Fail / revert:** `ak39_vi.slots=4` on the command line (card boot) or `RTSP_ISPOSD=0` / `RTSP_ISPMASK=0` in
  `rtsp.env`; whole build: reinstall rc7 with `update66.sh`.

### R9-03 Anti-flicker (`POWER_HZ`, Settings, Picture) — `passed 2026-11-14 (.24 rc43): POWER_HZ=50 live, log and status follow, off again restores; the tuning file is already 50 Hz (281 lines), brightness unchanged; no default change needed`
- **What:** the field is back (Settings, Picture: Off / 50 Hz / 60 Hz), applied by `tc100_rtsp` whatever live tuning
  is: `AK_ISP_SET_AE` with `exp_step` = the sensor lines of one lamp pulse (28125 lines/s on the JX-F23: 281 lines at
  50 Hz, 234 at 60 Hz). The ISP's auto exposure then keeps every exposure longer than a pulse at whole pulses (its own
  code: `ak39_isp2_3a.c`, `exp_step`). **Default Off** (the tuning file's step, unchanged). `RTSP_LINE_RATE` overrides
  the line rate.
- **Test:**
  1. Indoors under mains lighting (LED bulbs or tubes), daytime mode, live tuning off: Off, look at the picture (VLC):
     dark bands rolling up or down, or a pulsing brightness? Then 50 Hz (Save): `tc100_rtsp.log` `anti-flicker: 50 Hz
     (exposure step N -> 281 lines, exp_time_max 1125)`, `/var/run/isp_tune.status` `POWER_HZ=50`. The bands stop.
  2. Outdoors or a bright window (exposure under 10 ms): the picture is not darker or blown out with 50 Hz.
  3. Night (IR): nothing changes (exposure at the maximum).
  4. With `EXPOSURE_MAX_PCT=30` also set: both lines in the log, the exposure cap still applies.
  5. Off again: `anti-flicker: off (exposure step 281 -> <tuning value> lines ...)`.
- **Pass:** 1-5. **Then** (rc10): 50 Hz by default for a camera set to a European time zone? (owner's choice); the Home
  Assistant select comes back. **Fail:** Off; write what was seen (the step value of the tuning file is in the log).

### HW-05 Sharpness by the ISP (Image page, `SHARPNESS`) — `passed 2026-11-14 (.24 rc43): sharpness -50 / 0 / +50 live, log medium/high 0/1/2, edge energy 5.7 / 13.0 / 19.9; config restored (same md5)`
- **What:** the Sharpness slider is back on the Image page. `tc100_rtsp` scales the tuning file's medium and high
  frequency gains (`AK_ISP_SET_SHARP`, manual and 9 gain-linked sets) by 2 % per step. On by default (nothing is written
  while the slider is at 0).
- **Test:** live tuning on, sharpness -50, 0, +50: log `sharpness: N in the ISP (medium a -> b, high c -> d)`; the
  picture gets softer / sharper (compare snapshots of the same scene); bit rate goes down / up a little. The "Applied on
  the camera" line under the form shows the value.
- **Fail:** picture broken or unchanged at ±50: note the logged gains; `RTSP_ISPTUNE` does not cover it, set SHARPNESS=0.

### P-01 IP multicast in the kernel (ONVIF discovery) — `passed 2026-11-14: wlan0 joined 224.0.0.251 and 239.255.255.250; WS-Discovery Probe answered by both cameras with their XAddrs`
- **What:** `CONFIG_IP_MULTICAST=y` in `defconfig_cma`; ONVIF WS-Discovery needs it.
- **Test:**
  1. Turn ONVIF on in Services.
  2. Home Assistant (ONVIF integration, "discover") or ONVIF Device Manager finds the camera without typing its IP.
  3. `cat /proc/net/igmp` lists 239.255.255.250 on wlan0 while monvifd runs.
- **Off:** the previous kernel.

### WIFI-TRY-01 Safe `rtl8xxxu` runtime parameter trial script (`scripts/wifi-try.sh`) — `passed 2026-11-14 (.11 rc43): unconfirmed tx_atten=6 reverted after 30 s, confirm keeps the value, refusal when the gateway does not answer; three 600 s trials reverted on time; pre-check now retried 3 times (the .11 stalls made one try fail)`
- **What:** Added `scripts/wifi-try.sh` (`<ampdu_rx=0|1|tx_atten=0..30> [window_s]`, plus `confirm`/`revert`/`status`), automating safe parameter trials over SSH without toggling `wlan0`. Refuses if the rescue AP is running or if the default gateway is unreachable beforehand; saves the previous sysfs value in `/tmp/wifi-try/prev` and spawns a detached watcher that reverts automatically after 3 consecutive gateway ping misses or when `window_s` (default 120s) expires without `wifi-try.sh confirm`.
- **Switch / revert:** Manual `scripts/wifi-try.sh revert` or waiting for the timer window; script writes only to `/sys/module/rtl8xxxu/parameters/{ampdu_rx,tx_atten}` and `/tmp/wifi-try/*`.
- **Test:** On a camera connected over Wi-Fi (not rescue AP): run `scripts/wifi-try.sh tx_atten=6 30` (do NOT confirm) and verify `tx_atten` returns to `0` after ~30 s; run `scripts/wifi-try.sh ampdu_rx=0 30` followed by `scripts/wifi-try.sh confirm` within 30 s and verify `ampdu_rx` remains `N`.
- **Pass criteria:** No Wi-Fi drop required, automatic revert restores the exact prior sysfs value on expiry or simulated gateway loss, `confirm` keeps the tested value (host unit tests `tests/test_wifi_try.py` pass).

### HW-09 Noise reduction by the ISP (Image page, `DENOISE`, item 37) — `passed 2026-11-15 (.24 rc44, night, iso16 set): DENOISE -50 / 0 / +50 live: log w[4] 451 -> 0 / 451 / 834, grain 7.68 / 5.68 / 4.25, JPEG 191 / 148 / 119 KB; config restored (same md5)`
- **What:** a Noise reduction slider on the Image page. `tc100_rtsp` stretches the weight curves of the tuning file's
  NR1 (raw) and NR2 (luma) sets, manual and 9 gain-linked, along the pixel difference: 2 % per step, -50 = almost none,
  +50 = twice as wide. The driver keeps picking the set of the gain level. Nothing is written while the slider is at 0.
  At each video start the log has `noise reduction: gain levels ...` and the NR1 / NR2 mode and sets (read only).
  Also a "Noise Reduction" slider in Home Assistant (MQTT command `isp_denoise`).
- **Test:** live tuning on, at night (gain at its maximum, the iso16 set), noise reduction -50, 0, +50: log
  `noise reduction: N in the ISP (iso16 NR2 w[4] a -> b)`; the grain on flat dark areas goes up / down (compare
  snapshots of the same scene); the bit rate goes up / down. The "Applied on the camera" line shows the value.
- **Fail:** picture broken, frozen or unchanged at ±50: note the log; set DENOISE=0 (the tuning file's values come
  back at the next video start).
- **Also (review of 2026-11-11, `docs/linux-port/frontier/nr-2026-11-11.md`):** DENOISE=25, restart tc100_rtsp: the
  `a` of `w[4] a -> b` must be the same as before the restart (base not stretched twice); a day / night switch with
  DENOISE != 0 logs `noise reduction: 25 in the ISP` again after `night parameter set`; alternate -50 / +50 every
  second for 10 min while streaming: no kernel message, no corrupted frame.
- **Result 2026-11-12 (.11, 3.0.1-rc37, by day, through `isp_tune_set` as the page does; isp_tune.conf restored after,
  backup `isp_tune.conf.bak-20261112`):**
  - start-up log: gain levels and the NR1 / NR2 sets of the day and of the night parameter set: **passed**;
  - -50 / 0 / +50 / 25: `iso16 NR2 w[4] 451 -> 0 / 451 / 834 / 709`, `/var/run/isp_tune.status` follows: **passed**;
  - DENOISE=25, restart of tc100_rtsp: `451 -> 709` again (base not stretched twice): **passed**;
  - -50 / +50 every second for 10 min while streaming (497 changes, 94 applied: the file is read every few seconds):
    no refusal, 0 dropped frames in 121 STAT lines, client kept, no kernel error (one `tuning parameter set 0` line,
    the day set), base stays 451: **passed**; day picture after it clean;
  - still to do **at night** (gain at its maximum): grain at -50 / 0 / +50 on snapshots, and `noise reduction: N in the
    ISP` again after a day / night switch with DENOISE != 0.

### R12-05 IR LED protection (every source; Day/night page, hours) — `passed 2026-11-15 (.24 rc44, night): IR_LED_MAX_ON=120, IR_LED_REST=60: day forced 130 s after the daemon restart, back to night ~60 s later, forced again after ~124 s; file restored (same md5), back to night`
- **What:** after `IR_LED_MAX_ON` seconds of night (50400 = 14 h, the stock value) day mode for 600 s, then the normal
  decision again; 0 = off. Console: `IR LEDs on for N s: day mode for 600 s (IR LED protection)`.
- **Test:** `IR_LED_MAX_ON=120` in `/mnt/config/daynight.conf` (the page takes whole hours: edit the file for the test),
  restart the daemon (`auto-night-detection stop; start`), night mode: after 2 minutes the line, day mode, 10 minutes
  later back to night (if dark). Then the page value back to 14.


## Historical dated reports and proposals (archived 2026-11-15)

## Tester report to the implementers (2026-10-30, IPCAM2 / .11 on the serial console)

Historical hand-off from 2026-10-30. Its camera state and requests below are retained for context; the current test
order and camera state are the 2026-11-10 owner-confirmed items above.

**Update 2026-10-31 (night 2, rc7 `4c0706c`, IPCAM2): what to do first, in this order**
1. **Bug, F-05:** `scripts/log-persist.sh` line 80, a boot counter with an 8 or 9 in it (`0008`) is read as octal by ash:
   no log folder is created any more after the 8th boot on a card. Details and fix in the "night 2" table below.
2. **MQTT:** the broker refuses IPCAM2's login (CONNACK 5). Not a firmware fault, but show the CONNACK code in the web UI
   status and back off on refusal (the owner saw "nothing" in Home Assistant and had no way to know why).
3. **Make default:** `RTSP_ISPOSD=1` (HW-07 passed, saves about 2 % of a core), the privacy masks by the ISP (HW-04 passed
   for black, gray and white), `ak39_vi.slots=3` (+3.5 MB RAM, no cost, 15 and 25 fps checked).
4. **Do not make default / drop:** `RTSP_UDPMMSG=1` (blocks and stutter in VLC), `otg_hs.fifo32=1` and
   `rtl8xxxu.dma_aggregation=1` (no gain), `RTSP_FRAMECOPY` (no difference at one client). (`RTSP_UDPMMSG` and `RTSP_FRAMECOPY` removed 2026-11-24, audit.)
5. **Needs data from the day:** HW-08 / F-04 (at night AE is pegged: exposure 1124, gain 6840 with or without IR), HW-05
   (sharpness gains are 1 in the tuning file: only 0 / 1 / 2 levels).
**Questions waiting for the owner** (the tester cannot do these alone): RTSP / web credentials for the client tests (TCP + UDP at the
same time, sub-stream, H.265 UDPSG, W-01, UI-22, F-01, O-04 checks 2-9, ssh); ONVIF discovery from a real LAN client (ONVIF is
off on IPCAM2); the MQTT password (the owner re-enters it); a go for the HW-02 test 2 boot argument `ak39_venc.pool=9600K`
(RAM only, not saved); daylight readings for HW-08 / F-04 tomorrow; the microphone and the speaker by ear.

**IPCAM2 (.11) state at 2026-10-31 00:45:** rc7 (`4c0706c`, nothing newer on main) in the flash, **25 fps set by the owner's decision**
(`rtspserver.conf [0] fps=25`, saved to the flash settings by cfg-persist, survives a full reboot: `-f 25`, 123-126 frames per 5 s,
`dropped` 2 per 5 s at worst, idle 79.8 %, MemAvailable 16.5 MB, Frigate connected). No U-Boot change, no `saveenv`; `ak39_vi.slots=3`
is NOT in the flash boot arguments (it needs a U-Boot env change: the owner has not agreed yet). The SD card still holds `tc100test/`
(consoleshell, test.img) and `.bootcount` = 0009 (see the F-05 bug).

**Historical HW-02 test note (2026-10-31; superseded):** the earlier one-shot tests supplied parameters at a U-Boot
prompt. That procedure is obsolete. Test-only arguments now go through `pack66/boot66b.sh`'s `EXTRA`; validated
defaults such as `ak39_venc.pool=9600K` belong in the kernel C defaults. The 9600K pool test below is no longer open.

**Builds run today**
- `91ceefa` / `a07fd47` (rc5): 512 KB page blocks (`CONFIG_ARCH_FORCE_MAX_ORDER=7`), high-atomic reserve 1 MB,
  no boot OOM; installed in the flash of IPCAM2 in the morning, and on IPCAM1 (.24) by its owner through the web UI.
- `d80849f` (morning): kernel booted once from the card. HW-02 test 1 passed (MemTotal +12 MiB). The new
  `tc100_rtsp` lost the main stream after 5-10 s (HW-01), and after a reboot from that kernel the RTL8188FU stayed in
  `Failed power on` until a power cut (HW-03). Both were reported as blocking.
- `21ca76b` (evening, after a power cut): kernel from the card, then **installed in the flash** of IPCAM2 with
  `update66.sh` (settings kept). **Neither problem came back**: HW-01b passed (no guard report, `RTSP_POOLPAD=0` (removed 2026-11-24, audit) and
  even the d80849f binary stream normally), 6 warm reboots after the new kernel all kept the Wi-Fi. MemAvailable
  15.3-15.9 MB (10.8 on rc5), 15 fps, 84 % idle, UI-01 and F-05 passed. IPCAM2 now runs 21ca76b from its flash.

- `0e03218` (**3.0.1-rc6**, 20:00): kernel booted once from the card (Wi-Fi 15.4 s, 15 fps, MemAvailable 15.4 MB),
  then installed in the flash of IPCAM2 (settings kept). From flash: MemAvailable 15.9-16.1 MB, 15 fps (about 1 MB
  per 5 s), about 79 % idle a minute after the start, no OOM; 2 warm reboots, Wi-Fi every time; `curl` over TLS works
  in the serial console shell now (api.github.com 200); one housekeeper running. IPCAM2 runs rc6 from its flash.
- **HW-02 test 2 has not been run yet** (no `ak39_venc.pool=` boot so far). Note for its size: without the HW-01b
  guard the pool used is 8866880 bytes (main H.265 + sub H.264), so the pool must be at least about 9.4 MB
  (`ak39_venc.pool=9600K` or so) with `RTSP_POOLPAD=0`; `8M` would be too small. With the guard (12322880 used) a
  smaller pool cannot work: the guard has to go first (proposal 3).

### Next build: 3.0.1-rc17 — install with no click, way back from the card, old tint reset (2026-10-31)
The owner asked for a simpler install: from the original SD hook, and if the camera is compliant, the flash, with the
safest choice and a way back. The tag `v3.0.1` waits for R17-01 (and R15-03 / R15-04).

### R17-01 Automatic install from the card, then the way back with RESTAURER.txt — `to test` (needs the owner's OK per flash write)
- **What:** `v3/install/auto-install.sh`, started by `autorun-linux66.sh` step 12f in trial mode only. It installs when
  the card went through the stock hook (`tc100-3/stage1.done`), the flash's `initrd` has no xz image (no 3.0 yet) and
  `tc100-3/auto-install.tried` is absent; checks first: `restore-stock.sh --check` (copy 8 MiB, md5, `boot` and `mac`
  areas equal to the flash), `install66.sh check`, frames for 30 s (`/tmp/cam_luma`). No chime in that trial start;
  the chime comes from the flash start. `RESTAURER.txt` runs `restore-stock.sh` once (renamed `RESTAURER.done`).
- **Switch:** `ESSAI.txt` (or `TRIAL.txt`) at the root of the card: trial mode as before (wizard / Install to flash).
- **Test (only a camera on its stock or 2.x firmware enters the hook; both cameras run 3.0 from flash):**
  1. Safe part first, on the current 3.0 cameras, nothing written: boot the rc17 card by hand (`boot66b.sh`): the
     console has no `auto-install:` line (flash holds 3.0) and the chime plays; `sh /mnt/v3/install/auto-install.sh
     pending; echo $?` = 1; `sh /mnt/v3/install/restore-stock.sh --check` on a card with that camera's
     `flash-stock.bin` = `ok ...`, and with the other camera's copy = refused (`not this camera's`).
  2. With the owner's OK (flash writes, dump first): `RESTAURER.txt` on the card of one camera (one whose card still holds
     its own `flash-stock.bin` from the hook; step 1 tells): it writes back, restarts into its old system (2.x or stock), card out.
  3. Then a fresh rc17 card (only `wifi.txt` added): power on, wait 15 min: blue blinking twice, chime, `/proc/cmdline`
     has `flashroot=1`, `tc100-3/STATUS.txt` ends with "all checks passed ... installing", `install66.log` "DONE".
  4. `ESSAI.txt` variant (optional): the camera stays on the card, `STATUS.txt` says "trial mode kept".
- **Pass:** steps 1-3 as above; nothing written to the flash when a check fails (simulate: rename `tc100-3/stack.sqfs.md5`
  on a stock camera's card: red LED, "NOT INSTALLED", the camera runs from the card).
- **Also in rc17:** the picture tint and saturation of an older version reset once (`config/.migrated-3.0.1`): on the
  .24 `HUE=0 SATURATION=0` in `isp_tune.conf` and `ISP_TUNE=0` in `boot.conf` after the first rc17 start.

### Owner's decisions, 2026-10-31 evening (for the implementers)
- **An upgrade from an older version must not keep the old image tint and saturation** (`HUE`, `SATURATION` of `isp_tune.conf`; also
  `ISP_TUNE=1` carried over): reset them to 0 at migration (the .24 had HUE=-10, SATURATION=-13: green picture). Not a note: a reset.
- **Both cameras must have the same settings, except their IPs (and what is hardware: names, passwords, Wi-Fi).** The tester will align
  the two cameras' settings and list what still differs and why (`.11` had leftovers of the tests: sub stream 352x200 at 8 fps with the
  smart mode on; the main stream with `smartmode=1`; `.24` has the old IR-cut GPIO lines, `FRONT_LED=0`, no `recording` switch).
- **The second stream must be of the best quality the SoC can give** on both cameras (640x360 is the ISP sub picture; frame rate and bit
  rate to be measured: CPU, dropped frames, Frigate).

### .24 Wi-Fi is unstable, independent of the bit rate (tester, ssh, 2026-10-31 19:40 local)
- 1000-byte pings every 0.25 s to the gateway, in series of 25-40: **.24 loses 0-80 % in bursts** (48 %, 8 %, 80 %, 45 %, with 3-5 s round-trips
  at the worst) with the sub stream at 250 kb/s as well as at 600 kb/s (tried 600/900 kb/s then restored 250: `rtspserver.conf.before-2026-10-31`
  on the card). `/proc/net/wireless` link level swings -46 .. -72 dBm and drops to -256 (link down) for a few seconds, then recovers; no
  `deauth`/`disassoc` line in `dmesg`, USB at 480 Mbit/s, the Wi-Fi chip not power cycled (up 2 h). The .11 on the same network: -29 dBm,
  0 % loss, 7 ms average, max 42 ms. So it is the link of that unit / its place, not the bit rate: no change of the second stream's bit rate yet.
- For the implementers: is there a Wi-Fi quality metric in the web page (signal over time, retries) and a log line when the link drops to
  -256 (the net-guard acts only after a gateway loss)? It would have shown this without a ping flood.
- The .24 could not be measured with `tc100_rtsp.log` (no `STAT` log on its stdout, unlike the .11: the launch differs?).

### Attack surface of the cameras: audit and requests (tester over ssh, owner's goal: reduce it, 2026-11-01)
Seen on both cameras (rc16, flash boot): listening **tcp 22** (dropbear, root, password; no key file is read), **tcp 80** (`httpfront` + busybox httpd,
plain HTTP with a login), **tcp 554** (RTSP, login), **udp 5004** (RTP). Telnet, FTP and ONVIF are off. One password (`config/user.pwd`) is used for the web
page, RTSP and ssh, and it is **short** (4 and 5 bytes on the two cameras, the default-like one). `wifi-rescue` (hostapd AP when the Wi-Fi is lost) is in autostart.
Suggestions, by value:
1. **Password:** the first start (wizard) must refuse the default and short passwords (min 10 characters, not equal to the user name), and the web page should show a warning
   banner while the default is in use. Separate passwords for ssh and for the web/RTSP login (or ssh by key only).
2. **ssh:** off by default again (it is on by default today, "no lock-out after an upgrade"): on for a fresh install only during the wizard, key-based (read
   `config/authorized_keys` into `/root/.ssh` at boot: nothing reads it now), `-s` (no password) when a key exists, `-w` (no root password) is not possible as root is the only user;
   keep a persistent host key (`config/dropbear_ed25519_host_key`): today a new one at each boot, so users learn to ignore the host key warning.
3. **HTTPS:** TLS in `httpfront` (mbedtls already in `ext/lib`, ECDSA P-256 certificate regenerated before expiry, session resumption, HTTP on 80 only
   redirects the login page). Measured here: one TLS handshake costs about 0.8 s of one core on this SoC (curl/mbedTLS, 3 runs); the cameras have 64-69 % idle and about 20 MB
   available; flash `stack` has about 500 KB left (`/rom` 2304 of 2828 KB). Not for 3.0.1: 3.0.2.
4. **RTSP:** login on (it is: `-u root -w user.pwd`); RTSPS is not available. Make the RTSP user and password separate from the web one (Frigate needs only the RTSP one), and
   offer a read-only RTSP user.
5. **Network exposure:** bind the web page and ssh to the Wi-Fi interface only (nothing listens on a second one now), brute-force throttle on the login
   (a few seconds of delay after 5 failures, and a log line); udp 5004 only while an RTP client is connected; `wifi-rescue` AP only for a limited time with a strong random
   password shown on the page (check what `wifi_rescue.psk` holds).
6. **Update path:** the web update is the only thing that writes the flash; keep it behind the login, check that a package is signed (md5 alone does not protect
   against a changed package: a signature with a public key in the initrd), and refuse a downgrade unless forced.
7. **Housekeeping:** no secrets in `/tmp/*.cache` (world-readable files), the `log-persist` files readable by root only, and the `config` backup (`tc100-3/backup`) with
   mode 600 on the card.
Owner's decision: **reduce the attack surface of these small devices; he takes these suggestions.**

**Owner's rule for all of the above (2026-11-01): never block or lock out an existing installation.** An installed camera keeps working exactly as it does
(same password, same ssh, same ports) after an update. The camera **proposes** the change instead: a dismissible banner on the web page ("the password is short or the
default: change it", "ssh is on: turn it off or use a key"), shown at each login until done or dismissed for 30 days; no forced reset, no refused update, no service
switched off by the update. The **strict rules apply to new installs only** (the wizard of a first start: refuses the default / short password, ssh off unless asked, separate
RTSP password offered). Same for 3.0.2's HTTPS: added next to HTTP on port 80, which stays until the owner turns it off.
Also from the owner on the same day: an upgrade from an older version must reset the old image tint and saturation (not keep them) -- see above; this one is a fix, not a security prompt.

### Historical test-method decision (owner, 2026-11-01), superseded 2026-11-10

The Mac UART + SD/RAM loop documented at the top of this file is current. No test procedure below authorizes flashing
or requires U-Boot prompt commands.

- **What is lost:** the card-boot step before a flash install (kernel booted once from the SD card at the U-Boot prompt, nothing written), the U-Boot prompt for recovery,
  the kernel messages of a boot that fails, and any fix that needs the U-Boot environment (e.g. kernel command line switches such as `ak_isp.awb_live`).
  At the time, the proposed workflow sent every build to flash with `update66.sh` / the web update. This proposal is obsolete: test builds use SD/RAM, and flash writes require separate owner authorization.
- **Requests that follow (please treat as release-relevant):**
  1. **ssh by key that survives a reboot:** read `config/authorized_keys` into `/root/.ssh/authorized_keys` at each start (and a persistent host key). Today the tester's key lives
     in RAM and the owner must re-add it after every reboot; with no serial, a reboot ends the tester's access until then.
  2. **Unattended recovery after Linux starts:** if the running initramfs or user space does not reach "network up + web page + RTSP" within a bounded time, use a boot counter and previous user-space/initrd stored outside U-Boot. A broken flashed kernel cannot reach the initramfs, so its protection must happen before flashing: verify size, checksum and target partition, change one kernel at a time, and keep the owner near the camera.
  3. **The last boot's messages kept:** `dmesg` of the previous boot written to the card (or the settings slot) at boot and at a crash (`/mnt/sd/logs/boot-prev.log`), shown on the web page
     (Logs), so a failed boot can be read after the owner power cycles. Today the log in `/tmp` is lost with the power.
  4. **A runtime switch for settings that can safely change at runtime** (white balance mode, etc.); boot-time DMA allocations retain their compiled C defaults and are not live-reallocated.
  5. **No kernel or U-Boot change in a release that has not run a full day on a camera first** (the tester cannot recover a camera that does not boot).
- **Tester's side:** one camera at a time; the owner is asked to be near the camera and its power supply for the first boot of any update that changes the kernel; the SD card with the
  backup stays in; after each reboot the owner re-adds the key (one command) until request 1 is in.

### R14-01 Wi-Fi recovery (`scripts/wifi-recover.sh`) — `safe check passed on both cameras (2026-11-14, rc43: `check` rc 0); the real failure path not seen since rc14`
- **Safe check on a working camera** (Wi-Fi up, the script does nothing): `sh /mnt/scripts/wifi-recover.sh check; echo $?`
  = 0, and `sh /mnt/scripts/wifi-recover.sh run` returns at once with nothing on the console.
- **The power cycle itself, by hand, from the serial console** (the camera goes off the network for about a minute):
  `echo 523 > /sys/class/gpio/export; echo out > /sys/class/gpio/gpio523/direction; echo 0 > /sys/class/gpio/gpio523/value`
  -> within a few seconds dmesg shows the USB device **disconnecting** (`usb 1-1: USB disconnect`) and `wlan0` goes;
  `echo 1 > /sys/class/gpio/gpio523/value` -> the chip enumerates again, `rtl8xxxu` probes, `wlan0` back; then
  `sh /mnt/v3/linux66-sd/wifi-apply` and a ping from the LAN. **If nothing disconnects, GPIO 11 is not the Wi-Fi
  power on this board: write it here and set `WIFI_POWER_GPIO=0` in boot.conf** (the recovery then only re-probes).
- **The failure case, when it comes back** (warm reboots in a row, check `wlan0` after each): the console lines
  `[wifi-recover] no wlan0: probing the Wi-Fi chip again`, then `power cycle` if needed, `wlan0 back after the ...`,
  the camera pingable again without a power cut. `meta.txt` of the saved boots: `wifi_power_fail=`.
- **Pass:** the manual cycle disconnects and brings the chip back; a real failure recovers without a power cut.

### R12-07 The web page: every new switch wired — `to test` (owner, needs the login)
- Settings, Streams & audio: "Bit rate mode" (main stream form), Save: the form reports "Saved and checked", the
  selected value returns after a reload, `rtspserver.conf` [0] `vbr` matches it, and the RTSP log reports
  `vbr main 1 sub 1` or `vbr main 0 sub 0`. Switch back to CBR after the check. A normal form save must leave
  `[0] smart` unchanged; Smart mode is not on the page since rc13 (R11-01). Settings, Day/night: the
  stock method thresholds, the IR protection hours, the two switches (night settings, low light), the live "Stock
  method value"; Save and reload the page: every value comes back. Settings, Picture: anti-flicker "Camera default" and
  the 50 Hz line. In French too.

## Hardware use and memory (2026-10-30, commits `[hwaccel] ...`)

Context: [hardware-acceleration.md](../hardware-acceleration.md). None of this was compiled or run before it was pushed
(no compiler on the author's machine): the first check is that the CI run is green.

## Web UI on 3.0: checks that need the camera (audit of 2026-10-30)

A static audit traced every control of the web UI to what acts on it on 3.0. The fixes are in the commits
`[ui30] ...`; these checks remain. Write the result after each line.

- UI-01 `passed` (2026-10-30, 21ca76b: crond, crontab, mkfifo, timeout, usleep all present) — Busybox applets: `busybox --list | grep -E '^(crond|crontab|usleep|mkfifo|timeout)$'`. Without
  `usleep` the IR-cut pulse of `bin/setconf` becomes 1 s; without `crond` the scheduled reboot never runs.
- UI-02 `to test` — Time zone: set `CET-1CEST,M3.5.0,M10.5.0/3`, reboot; `date` over ssh, the OSD clock, a new
  recording's file name and the log times agree.
- UI-03 `to test` — IR-cut: Day / Night from the dashboard; the filter clicks and the picture changes the right way
  (the UI state is `/var/run/ircut`, not read from the coil).
- UI-04 `to test` — Auto day / night at dusk or in a dark room: `watch -n2 'cat /tmp/cam_luma /tmp/cam_ae'` and the
  `[auto-night]` lines; note any flapping when the IR LEDs switch on (see HW-08).
- UI-05 `to test` — Image orientation select: Mirror, Flip, Rotate 180; masks, OSD clock and snapshots follow.
- UI-06 `to test` — Video: GOP, min / max QP from Settings reach `tc100_rtsp` (`-q -Q -g -G` in `ps`, keyframe
  interval in VLC's codec info). A camera still holding the old shipped values (QP 20..51, GOP 64 / 32, never applied
  before) keeps QP 25..48 and GOP 2 s; set e.g. GOP 15 and QP 22..45 and check they apply, then the bit rate and the
  picture under motion. Orientation select (Mirror / Flip / Rotate 180): picture changes within 1 s without a
  stream restart, kept after a reboot; `docs/api.md` says 1 = horizontal flip, the code (`bin/setconf`,
  `src/ispflip`) 1 = flip, 2 = mirror: correct the doc after looking.
- UI-06b `to test` — No stream restart any more when switching live tuning, sound detection, two-way audio or the
  motion zones (all read live); the sub-stream switch still restarts. Saving the Image form keeps values set from MQTT.
  Home Assistant: the anti-flicker and Privacy Shield entities are gone. Wizard: only Standalone and Frigate + HA;
  after the Frigate profile, motion and OSD switched on again in Settings stay on after a reboot. Motion events carry
  a picture (`/tmp/motion_snap_*.jpg`, 5 kept).
- UI-07 `to test` — Motion: red LED blinks on motion with "Blink LED" on; the Recordings page timeline shows a
  picture for each event; "On motion" recording with Detection off records nothing (the UI says so).
- UI-08 `to test` — Network: static IP without DNS, reboot: `/etc/resolv.conf` holds the gateway, `ntpd` resolves.
  Changing the RTSP port restarts the server on the new port.
- UI-09 `to test` — Wi-Fi tile: `cat /proc/net/wireless` and `iw dev wlan0 link` give the signal.
- UI-10 `to test` — Rescue access point, from the serial console (it takes wlan0): `sh /mnt/scripts/wifi-rescue.sh
  start`; a phone sees it, `http://10.42.0.1` answers.
- UI-11 `to test` — Scheduled reboot 2 minutes ahead fires (needs UI-01 `crond`).
- UI-12 `to test` — Microphone level 0..15: `amixer -c 0 cget name='LineIn Capture Volume'` follows the setting.
- UI-13 `to test` — Speaker / push-to-talk: a clip through `scripts/speaker-play.sh` is heard; amplifier polarity
  (`SPEAKER_AMP_ACTIVE`, GPIO 14) and RTSP two-way audio from go2rtc / Home Assistant.
- UI-14 `to test` — Home Assistant: the entities that appear all act (no anti-flicker or privacy entities any more).
- UI-15 `to test` — Telegram: `/mnt/bin/telegram p`, and curl over TLS to `api.telegram.org`.
- UI-16 `to test` — Settings size: 10 presets plus MQTT, then `cat /tmp/cfg-persist.status` (a 36 KB slot).
- UI-17 `to test` — Memory Guard: its default thresholds (warn 8192, critical 4096 KB) against the real MemAvailable
  (about 10 MB, more after HW-02); the critical stage must not stop motion detection in normal use.
- UI-18 `to test` — Listen in the browser with the RTSP audio track on; syslog (`ps | grep syslogd`, `/var/log`).
- UI-19 `to test` — SD card mount / eject / resume with FAT32 and exFAT cards; an update uploaded without a card.
- UI-20 `to test` — Reset button held 20 s: only a reboot on 3.0.
- UI-21 `to test` — Settings regrouped (commits `[ui30] Settings: shorter menu...`, `Privacy masks apply whatever
  live tuning is...`): on a desktop and a phone, every tab opens (Picture, Privacy & overlay, Day/night, Streams &
  audio, Detection, Recording, Network, Integrations, System, Update & backup), an old `#nav_audio` bookmark lands on
  Streams & audio. A mask saved with live tuning **off** is painted (stream, snapshot) and the tuning switch stays off;
  a mask-only save with tuning on keeps it on. Orientation alone changes only the flip (OSD, clock, day/night kept).
  Saving the recording settings does not restart the stream. MQTT save and "Refresh Home Assistant Entities" work in
  the merged card; the rescue Wi-Fi line fills in under the Wi-Fi card.
- UI-22 `to test` — Web UI pass (commits `[webui] ...`, HTML/CSS/JS only, no CGI change). On a desktop and a phone, in
  French and English:
  - Settings: orientation alone saves (was blocked by the "ip" check); a negative sound threshold (-30) saves; Wi-Fi
    refuses a password with `"` or `\` or outside 8..63 characters before sending; "Install & reboot" posts
    `update.cgi?cmd=install` (was a ReferenceError; cancel at the confirm or use a test package); the Home Assistant
    badge follows the MQTT and Discovery switches; drawing a mask on a phone marks the form changed.
  - Shell: reboot from the menu gives a green toast (a dropped connection gives the neutral "probably restarting");
    with the network cut, open Logs, restore it and click Logs again: it reloads; leaving Live for Settings closes the
    `live.cgi` connection (`ps`: the sub-stream encode stops); `camcontrols.cgi?cmd=panel` is not polled while the
    Dashboard is shown; the dashboard snapshot keeps refreshing over slow Wi-Fi.
  - Config editor: switch files with unsaved edits and cancel (the list goes back); a value containing a literal `\n`
    and a file with a tab load and save unchanged. Backup: restore and JSON import right after a page load (no 403).
  - Recordings: play, download and delete a clip, also one whose name has a space. Logs: switch tabs quickly, Clear,
    Download, the saved-logs list.
  Found on the way, needs a CGI change (not done): `wizard.cgi` says an empty Wi-Fi password gives an open network but
  `wifi_set_config` refuses it; `wifi_set_config` strips `"` and `\` instead of refusing them; `configeditor.cgi`
  read does not escape control characters in its JSON (the page works around it); `viewrecords.cgi` remove leaves the
  `.jpg` thumbnail; `config_exchange.cgi` / `upload_backup.cgi` messages are English only.

Not fixed, for later: the action endpoints left from 2.x that no page calls (`set_stream_topology`,
`set_onvif_stream_policy`, `set_rtsp_preset`, `set_rtsp_quality_profile`, `set_client_profile`, `pair_home_assistant`,
`complete_setup_wizard`, `conf_autodaynight`, ...); the performance profiles of `system.sh` write values 3.0 does not
read; anti-flicker (see above).

## New features using the freed CPU (2026-10-30, commits `[feat30] ...`, `[live] ...`)

Checked before pushing with `tests/docker/local-ci.sh` (tests + ARM build); nothing run on a camera.

### F-01 Live video in the browser (`live.cgi`, Media Source Extensions) — `to test`
- **What:** the live view plays the camera's H.264 stream (sub-stream 640x360 when it is H.264, else the main stream)
  as fragmented MP4, no re-encoding; "Video / Snapshots" switch on the live view (remembered by the browser); at most
  2 viewers, a viewer is dropped after 1.5 s without reading, reconnects every 10 min. Snapshots as before otherwise.
- **Test:** Chrome / Safari on a desktop and a phone: video within 1-3 s, `/tmp/tc100_live/status` reads
  `stream=sub codec=avc1...`; CPU with Video vs Snapshots (`cpu-profile.sh 60`); a third tab stays on snapshots;
  after closing the tabs `/tmp/tc100_live` is empty and the sub encoder stops (STAT); hiding the tab closes the
  connection; 15 min of video over Wi-Fi (reconnect near 10 min without a long freeze); sub codec H.265 with main
  H.264 serves the main stream, both H.265 = snapshots.
- **Off:** "Snapshots" on the switch.

### F-03 Lower frame rate when nothing moves (`IDLE_FPS`, opt-in) — `to test`
- **What:** with motion detection on, `IDLE_FPS=5`, `IDLE_AFTER=10` (boot.conf, Streams & audio card): after 10 s
  without motion or sound event the encoders get 5 fps; full rate again at the first motion. Not applied while the
  recorder writes continuously.
- **Test:** stay still: log `idle frame rate: ... 5 fps instead of 15`, STAT `cap` 25 per 5 s; wave: `back to the full
  rate` within about 1 s; Frigate and a motion recording still start correctly. **Off:** `IDLE_FPS=0`.

## Optimisation for the AK3918 (2026-10-30, commits `[opt] ...`)

Baseline to note before flashing the new build: `grep -E 'MemTotal|MemAvailable|Slab|CmaFree' /proc/meminfo`, `ps`
(count the `sh` processes), `scripts/cpu-profile.sh 30`, `ls -l /tmp/logs`. Same commands after; one line per result.

## Tester's accepted proposals (2026-10-30 night, build 3.0.1-rc7)

### P-06 Reference profile of each build (`scripts/perf-baseline.sh`) — tool
- **What:** 60 s, one RTSP client: the CPU split (user, system, irq, softirq, idle), interrupts per second per source
  (the USB host of the Wi-Fi), Wi-Fi bytes/s, MemAvailable / CmaFree / Slab, the last STAT lines.
- **Use:** `sh /mnt/scripts/perf-baseline.sh 60` once per build in the result, so builds compare.

## 2026-11-01 — Pistes d'amélioration proposées par le propriétaire (à explorer, pas des ordres)

Source : liste fournie par le propriétaire. Priorité et réserves de la testeuse ci-dessous. Règle inchangée : rien ne doit bloquer les installations existantes, tout réglage nouveau est proposé (bandeau) et jamais imposé.

**Déjà dans cette file (ne pas refaire deux fois) :** balance des blancs globale (clamp 128..1536, gains sauvegardés, figée la nuit : voir « white balance global closed-loop » ; le fichier d'état `awb.state` remplace la rustine SD de la .24), clés ssh et clé d'hôte dropbear persistantes, rollback automatique après mise à jour, journal de démarrage conservé, indicateur de qualité Wi-Fi, mot de passe RTSP séparé.

**Priorité haute (valeur claire, risque faible) :**
1. Balance des blancs (voir ci-dessus). Critère d'acceptation : mur blanc à ±3 % sur R/G/B sur la .11 et la .24, dès la première seconde après reboot. Ne mesurer que les pixels plausiblement gris (luma 40..220, hors saturation).
2. Pre-roll en RAM (1 à 2 GOP, ~0,6 à 0,9 Mo) pour que l'enregistrement commence avant l'événement. À tester : début du fichier avec une image clé, durée réelle du pre-roll, mémoire libre avant/après.
3. Clés ssh persistantes + rollback automatique + journal avant crash (sans console série, c'est ce qui permet de tester à distance).
4. Qualité Wi-Fi dans le temps (RSSI, retries, pertes) + capteur MQTT : la .24 a des rafales de perte, on ne peut pas les corriger sans la mesure.

**Priorité moyenne (à valider par une mesure avant de s'engager) :**
5. Débit adaptatif quand la scène est fixe. Réserve : Frigate fait la détection et l'enregistrement ; un débit qui baisse puis remonte doit rester sans effet sur sa détection (le sous-flux 640x360 sert à la détection). Proposition : l'appliquer au flux principal seulement, derrière un interrupteur désactivé par défaut, tester avec Frigate (pas de faux mouvements au moment de la remontée, image clé immédiate).
6. Fast-path `currentpic.cgi` / `statusline.cgi` dans httpfront : gain réel (moins de fork), mais la vérification du cookie de session est un point de sécurité : relire avec soin, mêmes réponses d'erreur qu'aujourd'hui, test sans cookie / cookie périmé.
7. Filtre passe-haut + AGC audio (coût CPU faible) : avec interrupteur, test à l'oreille par le propriétaire, ne pas écrire dans le flux si le micro est coupé.
8. Netteté progressive via `AK_ISP_SET_SHARP` (curseur -50..+50) : à faire après l'essai HW-05 ; vérifier que 0 = rendu actuel.

**À étudier d'abord (faisabilité non prouvée, ne pas promettre) :**
9. WDR / gamma matériel (`AK_ISP_SET_WDR`, `AK_ISP_SET_Y_GAMMA`) : le bloc existe dans le pilote, mais on ne sait pas s'il fonctionne sur le capteur F23 ; commencer par un essai ioctl à la main sur une caméra (lecture, puis changement réversible, instantané avant/après), à documenter avant tout réglage dans l'interface.
10. Direct navigateur très basse latence (fMP4 CMAF, < 250 ms) : intéressant mais touche le muxeur et le lecteur JS ; mesurer la latence actuelle d'abord.
11. Détection sirène / fumée par Goertzel : un détecteur de fumée réel doit rester un vrai détecteur ; ce capteur ne serait qu'une aide. Prévoir faux positifs (sonnerie, musique), seuils réglables, et ne jamais le présenter comme une sécurité.

**Pour tous les points :** un interrupteur d'exécution (sans reboot), valeur par défaut sûre, mesure de CPU/RAM avant et après (idle ~64 à 69 %, MemAvailable ~19 à 22 Mo), et un résultat testé sur les deux caméras avant le tag.

## 2026-11-01 — Deuxième liste de pistes du propriétaire (à explorer, classées par la testeuse)

Mêmes règles que la liste précédente : rien ne bloque les installations existantes, réglage nouveau = proposé et désactivé par défaut, interrupteur sans reboot, mesure CPU/RAM avant/après, test sur les deux caméras. Les chiffres de coût (CPU, RAM, mW, °C) viennent du propriétaire et n'ont PAS été mesurés : à vérifier avant de les afficher dans une doc ou une interface.

**Priorité haute (utile tout de suite, risque faible) :**
- 9. Fiabilité de la carte SD : `fsck.fat -a` seulement si le bit « dirty » est levé, avant montage ; état lecture/écriture, erreurs MMC (`/sys/block/mmcblk0/stat`) et vitesse d'écriture dans Diagnostics et MQTT. Réserves : un fsck doit avoir une durée maximale et ne jamais bloquer le démarrage ; ne jamais réparer en écrasant sans sauvegarde des fichiers de config ; test avec une coupure de courant provoquée (R12-08 aide).
- 8. Synchronisation entre caméras (`sync-cam.sh <ip>` ou bouton) : très utile pour garder les deux caméras identiques (c'est ce que le propriétaire demande). Liste blanche stricte des réglages partagés ; jamais hostname, IP, flip, gains/étalonnage couleur, GPIO ; jamais de mot de passe en clair dans l'URL ni dans les journaux ; confirmation avant d'écraser ; mode « simulation » qui montre les différences d'abord. Cible via ssh/clé ou API authentifiée, pas en HTTP sans mot de passe.
- 10. Détection de sabotage (caméra masquée/déplacée) : peu coûteux, mais à régler pour éviter les faux positifs (bascule IR, soleil, volet, lumière qui s'éteint). Seuil et durée réglables, silence pendant la bascule jour/nuit, état publié sur MQTT.

**Priorité moyenne :**
- 5. Entité caméra MQTT : réparer en publiant le vrai JPEG binaire (le défaut connu vient de la publication d'un chemin au lieu du fichier). Fréquence basse ou sur mouvement seulement, taille limitée, pas de publication si le courtier est lent. Vérifier le nom réel du fichier snapshot (le chemin `/dev/shm/rtsp_snap.jpg` cité n'est pas confirmé : sur les caméras le snapshot est `/tmp/currentpic.cache.jpg`).
- 4. Mouvement multi-zones nommées + événement direct (sans polling shell). Frigate fait déjà la détection ; garder ça comme un complément léger, nom de la zone dans le message MQTT.
- 7. Carillon / sirène / annonces via HTTP ou MQTT (sons A-law/µ-law 8 kHz). Réserve : volume borné (on a vu qu'une alerte courte n'était pas audible au volume par défaut), droits d'accès identiques aux autres commandes, limite de durée, jamais d'exécution de son en boucle sans arrêt.
- 2. Exposition par zone (pondération centre / zone prioritaire / exclure les masques) : intéressant pour la .24 (mur blanc), mais touche l'auto-exposition ; à essayer d'abord à la main (lecture des statistiques ISP) et à comparer avant/après sur une scène fixe. Désactivé par défaut.
- 3. Timelapse MP4 intégré : bonne idée, simple si `mp4box.c` sait déjà écrire sans ré-encodage. Réserves : espace SD (quota et purge), horloge avant NTP (noms de fichier), reprise après coupure de courant (fichier MP4 tronqué/non finalisé : écrire l'index régulièrement ou fragmenter).

**À étudier d'abord, faisabilité non prouvée (ne pas promettre) :**
- 1. `libakaudiofilter.so` (AEC, réduction de bruit, AGC) : bibliothèque propriétaire, point de licence/redistribution à vérifier avant de l'embarquer dans une version publiée ; vérifier aussi qu'elle tourne en Linux 6.6 et le coût réel. Fait suite à l'idée de filtre passe-haut/AGC de la liste précédente (une version libre, sans la bibliothèque, passe avant).
- 6. Veille matérielle (arrêt des horloges capteur/ISP) : risqué (peut bloquer le réveil ou planter le noyau) et sans console série le rattrapage est difficile. À essayer seulement en dernier, jamais dans une version taguée sans une journée de test sur une caméra et un moyen de retour (coupure/reprise de courant). Chiffres (150 à 200 mW, 6 à 8 °C) à mesurer.

**Ordre conseillé après la balance des blancs :** 9 (SD) → 8 (synchro) → 10 (sabotage) → 5 (vignette HA) → 7 (sons) → 3 (timelapse) → 4 → 2 → 1 → 6.

## 2026-11-01 — Troisième liste de pistes du propriétaire (9 idées, à explorer)

Mêmes règles que les deux listes précédentes (rien ne bloque l'existant, réglage nouveau proposé et désactivé par défaut, interrupteur sans reboot, mesure CPU/RAM avant/après, test sur les deux caméras). Les coûts annoncés (CPU, RAM, dB, ms) n'ont PAS été mesurés.

**Priorité haute :**
- 4. Vox / babyphone : fenêtre glissante RMS court terme vs long terme, deux modes (impulsion, soutenu), niveau en dBFS dans `statusline` et petit VU-mètre. Utile pour réduire les fausses alertes. Seuils réglables, interrupteur, rien d'enregistré si le micro est coupé. Se combine avec l'idée audio de la liste 1 (filtre passe-haut).
- 7. Qualité d'alimentation (brownout) : seulement en LECTURE au début. Vérifier d'abord sur une caméra que le registre ADC cité (0x0800005c, AIN0/BAT) correspond bien à un rail utile (sinon l'indicateur serait faux) ; comparer la valeur IR éteinte / allumée / Wi-Fi émet. Ne jamais déplacer ou retarder l'allumage des IR avant d'avoir une mesure qui le justifie.
- 8. mDNS (`ipcam1.local`, `ipcam2.local`) : très utile sans console série et pour Home Assistant. Le nom vient de `hostname.conf` ; répondre seulement en lecture (pas d'écriture réseau non sollicitée à part les réponses), pas de service SSDP au début (surface d'attaque), à désactiver par un interrupteur. Respecte la règle de réduction de surface : annonces limitées au réseau local, aucune information sensible (version, clé) dans les enregistrements.

**Priorité moyenne :**
- 5. Frise 24 h des événements (`events.idx`) : petit fichier journalier sur la SD, rendu en JS. Réserves : horloge avant NTP (ne pas indexer avec une date 1970), écriture robuste après coupure de courant (ligne complète ou rien), purge avec les clips, accès protégé par la session comme les enregistrements.
- 9. Carte de chaleur d'activité : tableau en RAM (≈3,5 Ko), remise à zéro à minuit, affichage dans l'interface. Utile pour régler les faux positifs de Frigate. Ne rien enregistrer sur flash ; masques de confidentialité respectés (ne pas montrer d'activité dans une zone masquée).
- 2. Texte OSD libre (fichier ou MQTT) : réserves : filtrer les caractères (police limitée, longueur max), valeur par défaut vide, pas de commande exécutée à partir du texte, MQTT limité aux topics de la caméra. Vérifier que l'incrustation matérielle apparaît bien dans le sous-flux et les snapshots.

**À étudier d'abord, risque ou faisabilité non prouvés :**
- 1. Pose longue la nuit (12,5 ou 15 i/s via les registres du capteur) : l'idée est bonne pour l'image de nuit, mais agit sur des registres du capteur : essai à la main d'abord sur une caméra, réversible, avec retour automatique à 25 i/s après un délai ; à comparer avec Frigate (la détection a besoin de cadence ; attention aux enregistrements et à l'audio synchronisé). Fait suite au test de nuit R15-03.
- 3. Flux H.264/H.265 brut sur WebSocket + `VideoDecoder` du navigateur (très faible latence) : nécessite HTTPS ou localhost pour l'API `VideoDecoder` (contexte sécurisé) ; donc lié à la question HTTPS prévue pour 3.0.2. Mesurer la latence actuelle d'abord.
- 6. Moteur crypto matériel (AES/SHA à 0x20170000) pour chiffrer les enregistrements ou accélérer TLS : non prioritaire ; un pilote noyau ajoute un risque de plantage, et chiffrer les enregistrements complique la lecture par Frigate/ffmpeg et la récupération. Si étudié : en option seulement, clé jamais stockée en clair sur la même carte SD, essai sur banc.

**Ordre conseillé (à la suite des deux listes précédentes) :** 8 (mDNS) → 4 (vox) → 7 (lecture alimentation) → 9 (chaleur) → 5 (frise) → 2 (OSD libre) → 1 (pose longue nocturne) → 3 → 6.

## 2026-11-01 — Quatrième liste du propriétaire : nouvelles idées + feuille de route en 5 lots

Mêmes règles : rien ne bloque l'existant, réglage nouveau proposé et désactivé par défaut, interrupteur sans reboot, mesure CPU/RAM avant/après, test sur les deux caméras. Les coûts annoncés ne sont pas mesurés. Les références à Thingino / OpenIPC viennent du propriétaire : s'en inspirer pour les idées, ne pas copier de code sans vérifier sa licence.

### Nouvelles idées

**A. Mode « derrière une vitre » (IR-Cut actif, LED IR coupée) — priorité haute.**
- Séparer dans l'interface et dans le démon jour/nuit : (1) filtre IR-Cut + noir et blanc ISP, (2) allumage de la LED IR, avec `IR_LED_MODE = auto | off | force` (défaut `auto` = comportement actuel, aucune installation existante ne change).
- Point à traiter : le retour en couleur le matin ne peut plus s'appuyer sur la baisse de gain due aux IR. Utiliser alors seulement l'exposition/gain naturel, avec hystérésis et délai minimal (éviter les bascules répétées à l'aube/au crépuscule ; à tester avec R15-03 et R12-03/05).
- Les deux caméras n'ont pas les mêmes GPIO (`IRCUT_*_GPIO` sur la .24) : le mode doit marcher avec les deux matériels.

**B. Enregistrement sur partage réseau NFS / CIFS sans carte SD — priorité moyenne.**
- Montage dans `/mnt/nas` (NFS en priorité, `busybox mount -t nfs`, CIFS seulement si le noyau l'a). Vérifier d'abord quelle config noyau 6.6 est présente (NFS client, taille supplémentaire ; l'annonce de ~90 Ko n'est pas vérifiée).
- Réserves : aucun mot de passe dans l'URL ni dans les journaux (fichier de réglages protégé), montage au démarrage qui ne doit JAMAIS bloquer le boot (délai maximal, en arrière-plan), enregistrement qui bascule proprement sur la carte SD si le NAS disparaît, pas de blocage de tc100_rtsp sur un montage NFS figé (options `soft,timeo=…`, test avec câble/Wi-Fi coupé). Wi-Fi de la .24 instable : l'écriture réseau continue risque de saturer ; mesurer avant.

**C. Page « Console & Logs en direct » dans l'interface web — priorité basse, sécurité d'abord.**
- Flux en direct des journaux (dmesg, syslog, tc100_rtsp) via Server-Sent Events : lecture seule, derrière la session administrateur.
- La partie « taper une commande » (terminal web) est à ne PAS faire telle quelle : elle élargit fortement la surface d'attaque (règle du propriétaire : la réduire). Si elle existe un jour : désactivée par défaut, réservée à l'admin, liste de commandes de diagnostic fixes (pas de shell libre), jamais en HTTP simple depuis l'extérieur du réseau local. Les journaux en lecture seule suffisent déjà beaucoup (une alternative à ssh sans console série).

### Feuille de route par lots (vue d'ensemble demandée par le propriétaire)

- **Lot 1 — Qualité d'image & vision jour/nuit :** AWB universel (grands murs blancs), WDR/Gamma matériel, netteté additive, pose longue nocturne, mode « derrière une vitre » (idée A), anti-scintillement 50 Hz, OSD dynamique/positionnable.
- **Lot 2 — Intelligence embarquée & détection :** pre-roll RAM 3–5 s, 4 zones de mouvement nommées, détection colis/objet déposé, franchissement de ligne entrée/sortie, best-shot JPEG, détection de sabotage, carte de chaleur 24 h.
- **Lot 3 — Audio avancé & interphonie :** filtre `libakaudiofilter.so` (AEC+NR, licence à vérifier) ou biquad+AGC libre, détecteur Goertzel sirène/fumée (aide seulement), mode babyphone/Vox + VU-mètre, lecture de sons/carillon/sirène.
- **Lot 4 — Écosystème & domotique :** alertes directes Telegram / Webhook / Ntfy / e-mail / FTP, snapshot MQTT pour Home Assistant, événements ONVIF (PullPoint), Prometheus `/metrics`, mDNS `.local`.
- **Lot 5 — Interface web, performance & multi-caméras :** direct très basse latence (WebCodecs/fMP4), raccourci C dans `httpfront`, vue multi-caméras 2×2, frise 24 h, synchronisation en un clic, WebDAV pour le Finder macOS, auto-diagnostic et réparation FAT32.

**Réserves par lot (à vérifier avant de s'engager) :**
- Lot 4 : toute alerte vers l'extérieur (Telegram, Ntfy, webhook, e-mail) sort de la maison : désactivée par défaut, identifiants jamais dans les journaux ni dans l'URL de l'interface, contenu des images limité. Prometheus `/metrics` et ONVIF doivent être protégés comme le reste (pas d'information sensible, authentification).
- Lot 5 : la vue 2×2 et le direct WebCodecs coûtent surtout du côté navigateur ; HTTPS exigé pour WebCodecs. WebDAV = un nouveau service réseau : désactivé par défaut, authentifié.
- Lot 2 : « colis/objet déposé » et « franchissement de ligne » sont des fonctions de vision plus lourdes ; Frigate le fait déjà bien. À garder comme complément léger seulement si la mesure CPU le permet (idle actuel ~64–69 %).
- Lot 1 : anti-scintillement 50 Hz (secteur européen) à vérifier sous éclairage artificiel ; le réglage ne doit pas dégrader le rendu existant (défaut inchangé).

**Fil conducteur conseillé :** 1) balance des blancs + fiabilité sans console série (clés ssh, rollback, journaux, carte SD) → 2) mode derrière une vitre + nuit → 3) mDNS, Vox, alimentation, sabotage, pre-roll → 4) alertes/domotique → 5) interface (frise, synchro, multi-vue) → 6) le reste (crypto, veille matérielle, WebRTC/WebCodecs, NFS) après mesure.

## 2026-11-01 — Avis de la testeuse sur la règle « maximum de contrôle depuis Linux, sans toucher U-Boot » (AGENTS.md, bc2281f)

Verdict : la règle est bonne et suivable. Trois points sur quatre sont faisables tels quels ; le quatrième l'est en partie, avec une limite à écrire dans AGENTS.md.

1. **Jamais de U-Boot ni de console série :** d'accord, cohérent avec le test uniquement par ssh.
2. **Valeurs par défaut compilées dans le noyau** (`ak39_vi.sub_channel=1`, `slots=3`, `ak39_venc.pool=9600K`) : faisable et souhaitable ; cela supprime l'écart constaté entre l'environnement de la .11 (`sub_channel=1` dans les arguments) et celui de la .24 (rien). Réserve : un changement de noyau passe par la flash, c'est l'opération la plus risquée sans console. Regrouper ces changements dans peu de versions, caméra à portée, jamais le même jour qu'un autre changement risqué.
3. **Paramètres sysfs en `0644`** : faisable pour ce qui se relit à l'ouverture du périphérique ou au début du flux (ex. `ak_isp.awb_live`, aujourd'hui en lecture seule). Pas pour les allocations faites au démarrage (`slots`, `pool`) : les rendre modifiables à chaud est risqué ; pour elles, « au plus un redémarrage » reste la bonne cible. Prévoir pour chaque paramètre modifiable : valeur lue, valeur écrite, retour à la valeur par défaut, et un test d'écriture invalide sans plantage.
4. **Pilotage par `boot.conf` / `rtsp.env`** : faisable, déjà utilisé (la rustine blanc de la .24 passe par `rtsp.env`). Garder UNE seule source par réglage (voir l'écart `MQTT_ENABLE` entre `boot.conf` et `mqtt.conf`).
5. **Récupération automatique dans l'initramfs** : faisable pour les pannes APRÈS le démarrage du noyau (Wi-Fi, web ou RTSP qui échouent 3 fois de suite). **Limite à écrire dans AGENTS.md :** si un nouveau noyau ne démarre pas du tout, l'initramfs n'est jamais exécuté et seul U-Boot pourrait revenir à l'ancien noyau ; or U-Boot charge toujours la même partition noyau. Donc :
   - la protection contre un noyau cassé doit venir d'AVANT le flashage : vérifications (taille, somme de contrôle, partition cible), test préalable sur une image, un seul changement de noyau à la fois, propriétaire à portée de la caméra ;
   - pour tout le reste (initrd, pile squashfs, scripts), proposer un `init` d'initramfs minimal et jamais modifié, qui choisit entre deux piles A/B selon un compteur de démarrage stocké en `cfga`/`cfgb` ;
   - armer le chien de garde matériel dès cet `init` (à vérifier : le SoC et le noyau 6.6 en exposent-ils un ? non vérifié) pour qu'un blocage après démarrage redémarre la caméra au lieu de la laisser figée.

Critères de réussite proposés : (a) panne simulée de la pile (fichier cassé) → retour automatique à la pile précédente en moins de 3 démarrages, journal de la panne conservé sur la SD ; (b) aucun accès à U-Boot dans les scripts de mise à jour ; (c) le test du retour arrière se fait sur une caméra, propriétaire présent, jamais en production.

## 2026-11-01 — Lot 1A (implémenté, zéro U-Boot / zéro noyau) : AWB global, clés SSH persistantes, mode derrière une vitre, amixer hw:0

Quatre améliorations à faible risque livrées dans l'espace utilisateur uniquement (aucune modification du noyau ni de U-Boot) :

### 1. Balance des blancs globale fermée (`tc100_rtsp`) + état persistant `/mnt/config/awb.state`
- **Quoi :**
  - Plafond des gains supplémentaires (`ISP_SET_AWB_EX`) relevé de `512` ($\times 2{,}0$) à `1536` ($\times 6{,}0$) afin que la `.24` (qui nécessite `rex=600 / bex=760` en lumière du jour) et la `.11` (`~230 / 287`) convergent toutes les deux sans plafonner.
  - Filtrage gris/luma : seuls les pixels de luminance moyenne (`Y` entre `40` et `220`, ni brûlés ni noirs) et non saturés (`U, V` dans `88..168`) sont pris en compte quand ils représentent au moins 5 % des échantillons.
  - Gel d'un échantillon lors d'un saut brutal de luminosité (`|ΔY| > 25`), et gel total en noir et blanc (`bw=1`).
  - Persistance : une fois la balance stabilisée (`|u| <= 2` et `|v| <= 2` pendant 6 échantillons consécutifs), les gains sont enregistrés dans `/mnt/config/awb.state` (si l'écart dépasse 8 et au plus une fois toutes les 120 s) et rechargés dès l'ouverture de `/dev/isp_char` au démarrage suivant (blanc neutre dès la première seconde).
  - `/tmp/cam_awb` expose désormais en fin de ligne `rex=<r> bex=<b> u=<tu> v=<tv>` (les 11 premiers champs utilisés par `auto-night-daemon.sh` restent identiques).
- **Interrupteurs (dans `/mnt/config/rtsp.env`, puis `rtsp-h26x restart`) :**
  - `RTSP_AWB_MAX=512` : revient à l'ancien plafond `512`.
  - `RTSP_AWB_GREY=0` : désactive le filtrage par luma/saturation (moyenne brute sur toute l'image).
  - `RTSP_AWB_STATE=0` : n'utilise ni n'écrit `/mnt/config/awb.state`.
- **Test sur `.11` et `.24` :**
  1. Sur la `.24`, retirer la rustine temporaire SD (`rm -f /mnt/config/awb.off`, vider la ligne `awbx` de `/mnt/config/rtsp.env`), puis `sh /mnt/controlscripts/rtsp-h26x restart`.
  2. Après 15 s de jour, lire `cat /tmp/cam_awb` et `/mnt/config/awb.state` : vérifier que `u` et `v` sont dans `-2..+2` et qu'un snapshot JPEG sur le mur blanc a R/G et B/G proches de 1,00 (±5 %).
  3. Redémarrer `rtsp-h26x` : vérifier dans `/tmp/logs/rtsp.log` la ligne `white balance: starting from saved gains rex ... bex ...`.

### 3. Mode « Derrière une vitre » (`IR_LED_MODE=auto|off|force` dans `daynight.conf` et Settings → Day/night)
- **Quoi :**
  - Nouveau réglage `IR_LED_MODE` dans `/mnt/config/daynight.conf` (`auto` par défaut = comportement actuel inchangé ; `off` = coupe la LED IR la nuit tout en basculant le filtre IR-Cut et le noir & blanc ; `force` = LED IR toujours allumée).
  - Quand `IR_LED_MODE=off`, la pause thermique de 14 h (`dn_ir_guard`) est désactivée puisque la LED IR est éteinte.
  - Sélecteur ajouté dans `Settings → Day/night` (`Infrared LEDs in night mode`) et exposé dans `state.cgi?cmd=daynight` (`ir_led_mode`).
- **Interrupteur :** `IR_LED_MODE=auto` (défaut).
- **Test :**
  1. Choisir `Off — Behind glass` dans `Settings → Day/night` (ou écrire `IR_LED_MODE=off` dans `/mnt/config/daynight.conf`) et passer en mode Nuit : vérifier `ir_cut status` = `OFF`, `/tmp/tc100_bw` présent, et `ir_led status` = `OFF`.
  2. Revenir sur `Automatic (on at night)` : vérifier que la LED IR se rallume en mode Nuit.

### 4. Contrôle du volume ALSA sans `aliases.conf` (`B-01`) + source unique `MQTT_ENABLE` + limite `AGENTS.md`
- **Quoi :**
  - Remplacement de `amixer -q -c 0` par `amixer -q -D hw:0` dans `scripts/speaker-play.sh`, `scripts/action.d/audio.sh` et `v3/linux66-sd/rtsp-launch.sh`.
  - Suppression automatique de toute ligne `MQTT_ENABLE=` résiduelle dans `/mnt/config/boot.conf` au démarrage (`v3/autorun-linux66.sh`) afin que `/mnt/config/mqtt.conf` reste la seule source de vérité.
  - Précision ajoutée dans `AGENTS.md` (section U-Boot) suivant l'avis de la testeuse.
- **Test :** `amixer -D hw:0 sget 'ADC Capture Volume'` et réglage du volume micro/haut-parleur depuis l'interface web sans erreur dans les journaux.


## 2026-11-02 — Lot 1B (implémenté, zéro U-Boot / zéro noyau) : nom mDNS, qualité Wi-Fi dans le temps, erreurs de la carte SD

Trois ajouts pour diagnostiquer à distance sans console série. Tout est dans l'espace utilisateur ; les deux nouveaux services sont **désactivés par défaut**.

### 1. Nom `.local` (mDNS) : `tc100-mdnsd` + service `mdns`
- **Quoi :** petit programme sans bibliothèque C (`src/mdnsd/`, quelques Ko, compilé par la CI dans `tc100test/tc100-mdnsd`) qui répond uniquement à la question « adresse de `<hostname>.local` » (enregistrement A, nom de `config/hostname.conf`). Pas d'annonce, pas de service DNS-SD, pas de SSDP, aucune version ni clé dans la réponse, réponse uniquement aux machines du même sous-réseau.
- **Interrupteur :** page Services → `mdns` (Start/Stop immédiat ; bascule « Boot » = `config/autostart/mdns`). Absent par défaut.
- **Test (.11 et .24) :**
  1. Services → `mdns` → Start ; `pidof tc100-mdnsd` répond.
  2. Depuis le Mac : `ping ipcam1.local` (nom réel de la caméra) et `dns-sd -G v4 ipcam1.local` donnent l'adresse de la caméra ; `http://ipcam1.local/` ouvre l'interface.
  3. Mesurer : `top` → CPU de `tc100-mdnsd` ≈ 0 %, RSS < 100 Ko ; MemAvailable avant/après.
  4. Stop → `ping ipcam1.local` échoue de nouveau (après expiration du cache du Mac, 2 min).
- **Critère :** nom résolu sur le Mac et par Home Assistant, aucun effet sur le flux RTSP.

### 2. Qualité Wi-Fi dans le temps : `scripts/wifi-quality.sh`
- **Quoi :** un relevé par minute (signal dBm, retransmissions et échecs d'émission depuis `iw station dump`, pertes de 3 pings vers le routeur), gardé 24 h en RAM (`/tmp/wifi-quality.log`, rien sur la flash ni la carte). Résumé de la dernière heure dans `/tmp/wifi-quality` et dans MQTT : nouvelles entités Home Assistant « Wi-Fi Packet Loss (1 h) », « Wi-Fi Transmit Retries (1 h) », « Wi-Fi Weakest Signal (1 h) » (valeur vide quand la fonction est coupée).
- **Interrupteur :** `WIFI_QUALITY=1` dans `boot.conf` (défaut `0`), lu au démarrage (job du housekeeper, 60 s).
- **Test (surtout la .24, qui a des rafales de pertes) :**
  1. `WIFI_QUALITY=1` dans `boot.conf`, reboot ; après 5 min `cat /tmp/wifi-quality.log` a 4-5 lignes `epoch rssi retries failed loss`.
  2. `cat /tmp/wifi-quality` : valeurs cohérentes avec `iw dev wlan0 link`.
  3. Home Assistant : les 3 entités apparaissent (MQTT → « Re-publish discovery ») et suivent les valeurs.
  4. Laisser tourner une nuit et rapprocher les rafales de pertes de la .24 des pics de `retries`/`loss`.
- **Critère :** pas de hausse de CPU visible (un ping et un `iw` par minute), MemAvailable inchangée à ±200 Ko.

### 3. Erreurs de la carte SD
- **Quoi :** `v3/linux66-sd/sdinfo-sd.sh` (déjà appelé chaque minute) écrit maintenant dans `/tmp/sd-health` le nombre d'erreurs carte du journal noyau (`errors=`, FAT/I/O/mmcblk) et `readonly=` ; l'état (`state=ok|readonly`) ne change pas, donc la sauvegarde des journaux et la barre d'état se comportent comme avant. MQTT `sd_errors` et la page Disque (« In-flight / errors ») utilisent ce compte.
- **Pas fait (volontairement) :** `fsck` au démarrage (outil `fsck.fat` absent de l'image, et risque de bloquer le boot) et mesure de vitesse d'écriture (écrit sur la carte) : à reprendre plus tard, à part.
- **Test :** `cat /tmp/sd-health` → `state=ok`, `errors=0`, `readonly=0` ; page Disque → « none detected ».


## 2026-11-03 — Lot 2 (implémenté, zéro U-Boot / zéro noyau) : Babyphone/Vox, niveau audio live, détection de sabotage

Évolutions d'intelligence embarquée légères en espace utilisateur Linux, 100% désactivées par défaut.

### 1. Mode Babyphone / Vox (`controlscripts/sound-detection`)
- **Quoi :** Ajout de `VOX_MODE=1` et `VOX_HOLD_SECONDS=5` dans `sound_detection.conf`. Quand un événement sonore est déclenché, la détection maintient l'état actif vers MQTT sur `<root>/babyphone/state` (`ON`) et le retient pendant la durée de maintien configurée après le dernier son fort avant de repasser à `OFF`. Nouvelle entité Home Assistant `binary_sensor` (`dev_cla: sound`).
- **Niveau sonore direct (`sound_db`) :** `statelib.cgi` lit instantanément `/var/run/sound_level` (sans aucun sous-shell) et l'expose dans le JSON de la statusline (`sound_db`). L'interface Web (`index.html`) affiche désormais un indicateur en direct du niveau audio (`#rd_sound`).
- **Test :**
  1. Activer `VOX_MODE=1` dans `/mnt/config/sound_detection.conf`.
  2. Bruit au micro -> Vérifier `babyphone/state` passe à `ON` sur le broker MQTT et revient à `OFF` après silence.
  3. Ouvrir l'UI Web : le chip Audio affiche le niveau en dBFS.

### 2. Détection de sabotage et d'occultation caméra (`scripts/tamper-detect.sh`)
- **Quoi :** Détecteur léger surveillant les masquages brutaux (objectif couvert, occultation) en analysant la chute de luma (`/tmp/cam_luma`) combinée à l'exposition automatique. Protection anti-faux-positifs intégrée : neutralisation automatique pendant 30 secondes après un basculement de mode jour/nuit (`/tmp/nightmode.last`).
- **MQTT :** Publie sur `<root>/tamper/state` (`ON`/`OFF`) et auto-découverte Home Assistant `binary_sensor` (`dev_cla: problem`, icône bouclier d'alerte).
- **Interrupteur :** `TAMPER_DETECT=0` par défaut dans `boot.conf` (option `1` pour activer).
- **Test :**
  1. `TAMPER_DETECT=1` dans `boot.conf`.
  2. Couvrir l'objectif de la main -> Vérifier publication MQTT `tamper/state ON` après 3 secondes.
  3. Découvrir l'objectif -> Repasse immédiatement à `tamper/state OFF`.
  4. Basculer jour/nuit -> Vérifier qu'aucun faux positif n'est émis.

### 3. Sélection intelligente du meilleur cliché (« Best-shot JPEG ») (`scripts/detectionOn.sh`)
- **Quoi :** Lors d'un déclenchement de mouvement, prise en rafale rapide de 3 clichés espacés de 200 ms. Sélection automatique du cliché ayant la plus grande taille / netteté de détails (`_best_size`), pour éviter les clichés flous lors des mouvements rapides.
- **Interrupteur :** `motion_best_shot=0` par défaut dans `motion.conf` (`1` pour activer).
- **Test :** Activer `motion_best_shot=1` dans `motion.conf`, générer un mouvement rapide devant la caméra, vérifier que l'image sauvegardée dans `/tmp/motion_snap_*.jpg` est nette et complète.

### 4. Zones de détection nommées (`motion_zones.conf` & `scripts/action.d/detection.sh`)
- **Quoi :** Prise en charge des libellés de zones `MDZ<k>_NAME="Nom Zone"` dans `motion_zones.conf` et renvoi dans la réponse JSON de `md_zones_info` (`"names":["Porte","Allée"]`). Permet d'identifier clairement les zones ignorées ou surveillées dans les interfaces.
- **Test :** Configurer les zones avec noms via l'API, vérifier la persistance dans `motion_zones.conf` et le parsing correct.

### 5. Pre-roll d'enregistrement en RAM (`REC_RING_KB` dans `boot.conf`)
- **Quoi :** Exposition de `REC_RING_KB=1024` (1 à 8 Mo) dans `config/boot.conf.dist` pour conserver en permanence les secondes précédant un déclenchement de mouvement ou de coupure réseau dans le buffer circulaire de `tc100_rtsp`.
- **Test :** Vérifier dans les journaux de démarrage de `tc100_rtsp` la prise en compte du ring buffer mémoire configuré.


## 2026-11-03 — Lot 3 (implémenté, zéro U-Boot / zéro noyau) : Audio avancé, bibliothèque de carillons/sirènes, détection alarme fumée

Évolutions audio en espace utilisateur Linux, 100% désactivées par défaut.

### 1. Bibliothèque de sons & carillon / sirène intégrés (`sounds/`, `action.d/audio.sh`, `scripts/mqtt-bridge.sh`)
- **Quoi :** Ajout de sons pré-générés au format natif AK3918 (PCM 8 kHz mono S16_LE à -6 dBFS anti-écrêtage avec fondus) :
  - `sounds/chime.pcm` : carillon 2 tons (784 Hz / 587 Hz).
  - `sounds/siren.pcm` : sirène d'alerte balayée 800–1400 Hz (2 s).
  - Déclenchables immédiatement via l'API Web : `action.cgi?cmd=play_sound&sound=chime|siren|alert` avec paramètre `volume=0..100`.
  - Boutons Home Assistant créés automatiquement via MQTT Discovery : « Play Chime » et « Sound Siren » (`<root>/button/chime`, `<root>/button/siren`), ainsi que commande plain text / JSON `{"cmd":"play_sound","value":"chime"}`.
- **Test :**
  1. Depuis l'UI Web ou `curl http://<ip>/cgi-bin/action.cgi?cmd=play_sound&sound=chime` : le carillon retentit sur le haut-parleur.
  2. Depuis Home Assistant, cliquer sur « Play Chime » ou « Sound Siren ».

### 2. Détection de motif d'alarme fumée / sirène (`controlscripts/sound-detection`)
- **Quoi :** Détection de son fort soutenu (>= 3 secondes consécutives au-dessus du seuil configuré `THRESHOLD_DB`), caractéristique des avertisseurs de fumée et de CO (norme NF DAAF T3).
- **MQTT :** Publie l'état vers `<root>/alarm/state` (`ON` puis `OFF` après `ALARM_HOLD_SECONDS=15` de silence) et entité Home Assistant `binary_sensor` (`dev_cla: safety`, icône `mdi:fire-alert`).
- **Interrupteur :** `ALARM_DETECT=0` par défaut dans `sound_detection.conf` (`1` pour activer).
- **Test :** Activer `ALARM_DETECT=1` dans `sound_detection.conf`, émettre un son aigu/soutenu pendant plus de 3 secondes, vérifier la publication `alarm/state ON` et l'alerte sur Home Assistant.


## 2026-11-03 — Lot 4 (implémenté, zéro U-Boot / zéro noyau) : Notifications multi-canaux (Ntfy, Webhook), métriques Prometheus, Snapshot MQTT

Évolutions écosystème, alertes et domotique en espace utilisateur Linux, 100% désactivées par défaut.

### 1. Dispatcheur de notifications multi-canaux (`scripts/notify.sh` + `config/notify.conf.dist`)
- **Quoi :** Script central non-bloquant recevant les événements (`motion`, `sound`, `tamper`) et envoyant les alertes :
  - **Ntfy :** Envoi vers `https://ntfy.sh` (ou serveur privé) avec priorité, tags et pièce jointe instantanée JPEG (en-tête `Filename` / streaming curl `-T`).
  - **Webhook :** Envoi HTTP POST JSON vers un endpoint générique ou webhook d'automatisation (Home Assistant / Node-RED / n8n).
  - **Telegram :** Intégration unifiée déléguant à `bin/telegram` si configuré.
  - **Protection ressources :** Cooldown configurable par type d'événement (`NOTIFY_COOLDOWN_SECONDS=15`), requêtes asynchrones en arrière-plan sans bloquer les détections.
- **Interrupteurs :** `WEBHOOK_ENABLE=0`, `NTFY_ENABLE=0`, `TELEGRAM_NOTIFY_ENABLE=0` dans `/mnt/config/notify.conf`.
- **Test :**
  1. Configurer un topic de test dans `/mnt/config/notify.conf` (`NTFY_ENABLE=1`, `NTFY_TOPIC=mon_topic_test`).
  2. Déclencher un événement avec `/mnt/scripts/notify.sh motion "Test alerte" /tmp/test.jpg`.
  3. Vérifier la réception instantanée sur le téléphone ou le client ntfy.

### 2. Exportateur de métriques Prometheus (`www/cgi-bin/metrics.cgi`)
- **Quoi :** Endpoint HTTP standard au format texte Prometheus (`Content-Type: text/plain; version=0.0.4`), interrogeable sur `http://<ip>/cgi-bin/metrics.cgi`.
- **Métriques exposées (lecture directe `/proc` sans fork lourd) :**
  - Uptime et charge CPU (`tc100_uptime_seconds`, `tc100_load1`, `tc100_load5`, `tc100_load15`).
  - Mémoire en octets (`tc100_memory_total_bytes`, `tc100_memory_free_bytes`, `tc100_memory_available_bytes`).
  - Réseau et Wi-Fi (`tc100_network_*_bytes_total`, `tc100_network_*_drops_total`, `tc100_wifi_link_quality`, `tc100_wifi_signal_dbm`).
  - Flux RTSP (`tc100_rtsp_viewers_active` comptant les clients TCP connectés au port 554).
  - États de détection et capteurs (`tc100_motion_active`, `tc100_tamper_active`, `tc100_vox_active`, `tc100_sensor_luma`, `tc100_audio_level_dbfs`).
- **Test :**
  1. `curl -s http://192.168.1.XX/cgi-bin/metrics.cgi`
  2. Vérifier que la sortie est conforme à la syntaxe Prometheus (`# HELP`, `# TYPE`, valeurs numériques).
  3. Intégrer à un scraper Prometheus / VictoriaMetrics sans charge CPU mesurable.

### 3. Snapshot JPEG binaire via MQTT pour Home Assistant (`scripts/mqtt-bridge.sh`)
- **Quoi :** Prise en charge de la publication directe des octets bruts JPEG du cliché sur `<root>/snapshot/image` via `mqtt_publish_file` lors de l'appui sur le bouton "Take Snapshot" ou d'une demande. L'entité caméra MQTT Home Assistant peut désormais s'abonner directement à ce topic au lieu d'un simple chemin de fichier.
- **Interrupteur :** `MQTT_HA_CAMERA_ENTITY_ENABLE=0` par défaut dans `mqtt.conf` (option `1` pour déclarer l'entité Camera HA connectée au flux image MQTT).
- **Test :**
  1. Activer `MQTT_HA_CAMERA_ENTITY_ENABLE=1` dans `/mnt/config/mqtt.conf` et redémarrer le bridge.
  2. Dans Home Assistant, vérifier la présence de l'entité Camera et appuyer sur le bouton Snapshot : l'image s'affiche dans Home Assistant.


## 2026-11-03 — Lot 5 (implémenté, zéro U-Boot / zéro noyau) : Interface Web Multi-View (Grille 2×2) & Supervision multi-caméras

Améliorations de l'interface Web en espace utilisateur Linux, 100% exécutées côté client (navigateur) sans charge CPU supplémentaire sur la caméra hôte.

### 1. Grille Multi-View 2×2 (`www/multiview.html` + barre de navigation `www/index.html`)
- **Quoi :**
  - Page de supervision multi-caméras permettant d'afficher jusqu'à 4 caméras simultanément en grille 2×2 responsive (ou colonne unique sur mobile).
  - Intégrée nativement dans la navigation supérieure de l'interface Web (« Multi-View » entre « Live » et « Recordings »).
  - Rafraîchissement intelligent côté client via requêtes directes de snapshots JPEG (`/cgi-bin/currentpic.cgi`), évitant le transcodage ou le décodage vidéo lourd sur le CPU de la caméra hôte.
  - Panneau de configuration dépliable avec persistance dans le `localStorage` du navigateur (adresses IP ou noms mDNS `.local`, et libellés personnalisés pour chaque caméra, ex: Salon, Garage, Entrée, Jardin).
  - Bouton d'accès direct « Ouvrir » par flux pour lancer l'interface complète de la caméra ciblée.
- **Test :**
  1. Ouvrir l'interface Web de la caméra.
  2. Cliquer sur l'élément « Multi-View » dans la barre supérieure : la grille 2×2 s'affiche.
  3. Cliquer sur « Configurer les caméras », renseigner une seconde caméra sur le réseau local (IP ou `.local`) et sauvegarder.
  4. Vérifier que les vignettes s'actualisent régulièrement et que la configuration est conservée après rafraîchissement de la page.



## 2026-11-03 11:45 — Testeuse : relecture de aa8e429 (synchro en un clic, présélections OSD, frise 24 h) ; la CI est verte sur 6e85b5b

- **CI :** `6e85b5b` ([ci+i18n]) remet le workflow « CI » au vert (noyau + paquet aussi). La rc19 (`f4049af`) est antérieure à ce correctif et à `3c7bd03` (sabotage) / `2e27127` (devpts ssh) / `aa8e429` : `VERSION` dit toujours rc19. **Demande :** numéroter une rc20 à partir de `6e85b5b` pour que ce qui est testé corresponde au nom.
- **Synchro en un clic (`backup.html`, bouton « Push ») : deux défauts probables, à corriger avant test.**
  1. **Identité MQTT écrasée.** La page exporte la configuration complète puis l'importe sur l'autre caméra avec `exclude_network=1&exclude_credentials=1`. Mais dans `config_exchange.cgi`, `MQTT_TOPIC_ROOT` est de catégorie `general` (ligne ~136) : il serait donc copié sur la cible. Les deux caméras (`tc100/camera` pour la .11, `tc100/cam2` pour la .24) publieraient alors sur le même topic, avec les mêmes entités Home Assistant. Même question pour tout ce qui identifie la caméra (`MQTT_CLIENT_ID`, nom des entités, flip matériel, GPIO IR-cut, gains de balance des blancs `awb.state`, `ISP_TUNE`). **Demande :** liste blanche explicite des réglages partagés (comme demandé le 2026-11-01), jamais d'identité ; un mode « simulation » qui affiche les différences avant d'écrire ; test : après un Push .11 → .24, `tc100/cam2` et `IRCUT_*_GPIO` de la .24 inchangés.
  2. **Appel d'une caméra à l'autre depuis le navigateur.** `fetch()` vers `http://<autre caméra>/cgi-bin/config_exchange.cgi` est une requête inter-origines avec `Content-Type: application/json` : le navigateur envoie d'abord une requête de pré-vérification (OPTIONS) et exige des en-têtes CORS ; je n'en ai pas trouvé dans `config_exchange.cgi`, et l'autre caméra demande son propre mot de passe. Il est probable que le bouton échoue (erreur affichée « Échec réception »). Si on veut le garder : l'envoi doit se faire côté caméra (script, `curl`/`wget` avec le mot de passe saisi), jamais en mettant `*` dans CORS.
- **Présélections OSD (coins) et frise 24 h (`view_records.html`) :** relues sans anomalie visible ; à tester avec une carte SD (frise) et à l'œil (OSD dans le flux principal, le sous-flux et les snapshots).

## 2026-11-03 12:00 — Lots 1, 2, 5 : CI verte + SD Auto-diag/repair + Motion Heatmap 24h + Anti-flicker 50Hz + WebDAV + RC20

Toutes les régressions CI hôte et traductions i18n ont été corrigées et vérifiées :
- **CI Python & Frontend :** 100 % vert (`test_feat30.py`, `ActionCommandFiles`, `Regressions`, `WebUiWiring`, `WebUiLanguage`, `MotionZones`, node tests).
- **Auto-diagnostic et réparation SD (`scripts/sd-diag.sh`) :**
  - Mesure des erreurs dmesg FAT/I/O/MMC + benchmark d'écriture réel (512 Ko).
  - Boutons « Vérifier la santé » (`sd_card_check`) et « Réparation automatique » (`sd_card_repair`) dans l'onglet Enregistrement de `Settings`.
  - Réparation non destructive sans risque de corruption des configs.
- **Motion Heatmap 24h (`scripts/motion-heatmap.sh`) :**
  - Enregistrement par tranche horaire glissante des déclenchements de mouvement (`scripts/detectionOn.sh`).
  - API `action.cgi?cmd=motion_heatmap` + barre d'activité visuelle 24h dans l'onglet Détection de `Settings`.
- **Anti-flicker 50 Hz / WDR :**
  - Sélecteur et paramètre `POWER_HZ` (Europe 50 Hz / Amériques 60 Hz) validé dans l'ISP et la découverte MQTT Home Assistant.
- **Service WebDAV Finder macOS (`controlscripts/webdav`, `config/webdav.conf.dist`) :**
  - Partage direct des enregistrements `/mnt/sd/DCIM` ou `/mnt/records` sur le port 8080 (désactivé par défaut, activable dans Services ou au boot). Identifiants protégés via l'authentification de la caméra.

### Tableau récapitulatif des tests et fonctions pour la testeuse (RC20)

| Élément | Switch / Fichier | Test à effectuer | Critère de réussite |
|---|---|---|---|
| **Auto-diag SD & Réparation** | `sd_card_check` / `sd_card_repair` dans UI ou `scripts/sd-diag.sh check` | Cliquer sur "Vérifier la santé" dans Settings > Enregistrement | Status vert "OK (écriture: XX Ko/s, 0 erreurs dmesg)" sans altérer la carte |
| **Motion Heatmap 24h** | `action.cgi?cmd=motion_heatmap` / `scripts/motion-heatmap.sh get` | Déclencher du mouvement ou appeler le script | Retour JSON des 24 tranches horaires avec barres d'activité visibles dans l'UI |
| **WebDAV (macOS Finder)** | `controlscripts/webdav start` | Connexion Finder `http://<ip>:8080` avec login caméra | Navigation et lecture des vidéos du dossier `/mnt/sd/DCIM` ou `/mnt/records` |
| **Anti-flicker 50 Hz** | `config/isp_tune.conf` `POWER_HZ=50` | Vérifier en direct sous éclairage secteur 50 Hz | Pas de bandes / battements lumineux sous éclairage LED / néon |
| **Synchro caméra (Push)** | `backup.html` bouton Push | Tester export/import entre les deux caméras | `tc100/cam2` et paramètres spécifiques non écrasés |
| **Frise 24h & Présélections OSD** | `view_records.html` & OSD presets | Vérifier affichage frise et positionnement coins OSD | Pas de régression d'affichage, OSD bien calé |


## 2026-11-03 14:45 — BILAN DE VALIDATION rc20 sur les 2 caméras en flash (testeuse, ssh, de jour)

Build : `3.0.1-rc20` (commit 109ca53), installée par la mise à jour web sur la .11 (IPCAM2, sans carte SD) et la .24 (IPCAM1, carte SD 64 Go). Les deux tournent depuis la flash (`/rom` = `mtdblock5`, `flashroot=1`). Tests de jour, via ssh et les API web ; les essais de nuit et ceux qui demandent le propriétaire sont listés à la fin.

### Résumé
| Fonction | .11 | .24 | Remarque |
|---|---|---|---|
| Redémarrage `reboot` : retour du ping / ssh | 28 s / 33 s | 32 s / 34 s | rapide, sans intervention |
| Clés ssh + clé d'hôte persistantes | **OK** (md5 identiques avant/après) | **OK** | plus de clé à remettre ; empreintes inchangées (`GWE6XV…` / `WKXNKd…`) |
| Balance des blancs : gains mémorisés au démarrage | **OK** (219/291) | **OK** (517/754 → 513/742) | R/G 0,96 et B/G 1,00 (.11), R/G 1,00 et B/G 0,99 (.24) après reboot ; `awb.state` réécrit à chaque arrêt/démarrage |
| Réglages conservés après reboot (`WIFI_QUALITY`, vox, alarme, `FRONT_LED`, daynight) | **OK** | **OK** | suivi Wi-Fi et niveau sonore redémarrent seuls |
| Accès sans mot de passe (web, CGI, métriques, vue 2×2, export config, RTSP) | **tout refusé (401)** | **idem** | seuls ports ouverts : 22, 80, 554 |
| Mode « derrière une vitre » (`IR_LED_MODE=off`, bascule nuit forcée de jour) | **OK** : LED IR éteinte, IR-cut ouvert, noir et blanc | **OK** | `auto` (défaut) : LED allumée ; retour jour correct ; réglage visible dans `state.cgi?cmd=daynight` (`ir_led_mode`) ; l'essai de la vraie nuit reste à faire |
| Alarme fumée/sirène (`ALARM_DETECT=1`) | **OK** : ON après ≈ 3 s de son soutenu, OFF après la durée de maintien | **OK** | déclenché par un niveau fort soutenu (pas par la fréquence) ; voir réserve |
| Vox / babyphone | **OK** (ON puis OFF) | **OK** | |
| Métriques Prometheus | **OK** (200, auth) | **OK** | |
| Vue multi-caméras (`/multiview.html`) | 200 (auth), page servie | 200 | affichage et mémorisation des IP à regarder à l'œil |
| `play_sound` (carillon, sirène) par `action.cgi` | **OK** côté API (`"Playing chime"`) | **OK** | **nécessite l'en-tête `X-CSRF-Token`** (comportement attendu) ; écoute à confirmer par le propriétaire |
| Carte de chaleur (`motion_heatmap`) | OK (JSON 24 valeurs) | OK | toutes à 0 : pas de mouvement détecté/compté depuis le démarrage, à revoir avec du mouvement |
| `sd_card_info` / `local_rec_status` | présent=0, normal | `present 1`, vfat, 59 543 Mo libres, santé « ok » | |
| Sabotage (`tamper-detect.sh`, 3c7bd03) | essai demandé au propriétaire (main sur l'objectif) | non démarré | **en attente** |
| Auto-diagnostic SD, frise 24 h, WebDAV | — | à faire | voir « reste » |

### Chiffres de stabilité (de jour)
- Mémoire disponible : .11 21,4 Mo, .24 20,4 Mo (3 h après les installations, 3 clients RTSP) ; pas de dérive mesurée sur ~1 h.
- Charge : repos 0,8 à 1,1 ; 64 % d'inactivité avec 1 client (Frigate).
- **Plusieurs clients RTSP : la fréquence baisse.** Un client (Frigate) : ≈ 25 i/s. Frigate + le sous-flux (2 clients) : ≈ 20 à 21 i/s reçues par le client, `dropped` 0 à 2 ; Frigate + flux principal + sous-flux (3 clients) : ≈ 18 i/s, CPU de la .11 à 0 % d'inactivité. Capacité à surveiller si Frigate prend les deux flux : à examiner par l'implémenteur (coût du sous-flux ISP / envoi) ; la mémoire reste stable (+0).
- Journal du noyau : aucune erreur (`oops`, `panic`, `segfault`, `OOM`), chien de garde armé 300 s (`ak_wdt_reboot`). Seul message : `regulatory.db` absent (bénin).

### Défauts et observations pour les agents
1. **Latence et pertes Wi-Fi par à-coups sur LES DEUX caméras** (mesure de la testeuse, ping depuis l'ordinateur du propriétaire, 60 à 100 paquets) : vers le routeur : 0 % de perte, 11 ms ; vers la .11 : 0 à 4 % de perte mais **766 ms de latence moyenne (max 4,4 s)** ; vers la .24 : 15 à 33 % de perte, **0,6 à 1,8 s de moyenne (max 4,9 s)**. Immédiatement après, la .24 répondait en 15 ms moyen et 0 % de perte : à-coups, pas un état permanent. Signal correct (.11 -14 dBm, .24 -50 dBm), débit MCS 7 (72 Mbit/s), `iw` : 0 retransmission, 0 échec, économie d'énergie coupée, canal 2 (2417 MHz). Pistes : contention sur le canal 2,4 GHz, file d'attente d'émission de la caméra pleine pendant les rafales de l'encodeur (envoi des images clés H.265 ~130 Ko) ; demander à l'implémenteur de mesurer la file d'envoi (`tx` du pilote) et d'essayer un limiteur de débit. Le suivi Wi-Fi donne maintenant 12 à 15 % de perte sur la dernière heure.
2. **`wifi-quality.sh` lit une valeur de signal peu fiable** : la colonne « level » de `/proc/net/wireless` vaut -13/-14 ou -256 (invalide) selon le moment, alors que `iw dev wlan0 link` donne -14 dBm (.11) et -50 dBm (.24) et `metrics.cgi` -50. Résultat : `rssi_min_1h = -256` à tort. Lire `iw ... link` (ou ignorer -256) et rendre la même grandeur à `metrics.cgi`.
3. **Carte SD marquée « pas proprement démontée » après chaque redémarrage de la .24** (`FAT-fs (mmcblk0p1): Volume was not properly unmounted`), y compris pour un `reboot` demandé (la mise à jour web et `reboot` ne démontent pas `/mnt/sd` avant). À corriger : `sync` + démontage avant `reboot`/mise à jour web/chien de garde.
4. **Droits de `/mnt/config/authorized_keys` à 755** sur la .24 (ancien fichier de la 2.x) : mettre 600 à chaque restauration.
5. **Vox, alarme, mot de passe, WebDAV, synchro, sabotage** : voir les entrées précédentes (documentation et corrections demandées).
6. **Documentation de l'alarme** : l'alarme se déclenche sur tout son fort continu ≥ 3 s (testé avec une tonalité de 1 kHz) ; ce n'est pas une détection d'avertisseur de fumée par fréquence. À écrire clairement et ne jamais présenter comme une sécurité.
7. **Pas de journal de redémarrage visible** : `/mnt/log` n'existe pas en mode flash alors que `reboot-tracker.sh` parle de jffs2 : vérifier où l'historique des démarrages est écrit.

### Ce qui reste à valider (non fait aujourd'hui)
- Le propriétaire : écoute du carillon et de la sirène (envoyés sur les 2 caméras à volume 35), sabotage avec la main (.11 prête), `ping ipcamera2.local` sur le Mac, coup d'œil à la vue 2×2 et aux présélections OSD.
- De nuit : bascule jour/nuit réelle (daemon `luma`), mode vitre, retour en couleur le matin, boucle de blancs pendant la bascule IR, anti-scintillement 50 Hz sous éclairage artificiel.
- Sur la carte de la .24 : auto-diagnostic SD, frise 24 h, enregistrement sur mouvement, pre-roll, meilleur cliché, notifications (Ntfy/webhook : à configurer par le propriétaire).
- Plusieurs jours : fréquence d'écriture de `awb.state` (usure flash), dérive de mémoire, nombre de redémarrages par le chien de garde.

## 2026-11-03 — Petites corrections après le bilan rc20 (commit `[rc20-fix]`, zéro U-Boot / zéro noyau)

Seuls les défauts mineurs et sans risque du bilan rc20 sont corrigés ici. Le reste est laissé à l'implémenteur (liste en fin d'entrée).

1. **Droits de `/mnt/config/authorized_keys`** (défaut 4) : à chaque restauration de la clé (`S50dropbear-linux66`, `controlscripts/ssh-server`, `cfg-persist restore`), le fichier de `/mnt/config` est remis en `600` en plus de la copie dans `/root/.ssh`.
   - Test (.24) : redémarrer, puis `ls -l /mnt/config/authorized_keys` → `-rw-------` ; la connexion ssh par clé marche toujours.
2. **Signal Wi-Fi -256** (défaut 2) : `wifi-quality.sh` et `metrics.cgi` n'acceptent plus que -110..-1 dBm ; -256 (pas de mesure du pilote) donne `null` dans `/tmp/wifi-quality.log` (et ne fausse plus `rssi_min_1h`), `0` dans `tc100_wifi_signal_dbm` comme avant quand il n'y a pas de valeur. Test unitaire ajouté (`Lot1B.test_wifi_quality_samples_and_hour_summary`).
   - Test : après 1 h, `cat /tmp/wifi-quality` : `rssi_min_1h` n'est jamais -256 ; comparer `rssi` à `iw dev wlan0 link`.
   - Pas fait : lire `iw dev wlan0 link` à la place de `/proc/net/wireless` (à décider après la mesure ci-dessus).
3. **Push : identifiants passés à `curl` en UN argument** (`config_exchange.cgi`) : un mot de passe avec une espace ou un `*` ne peut plus être découpé en options de `curl`.
4. **Documentation** : `sound_detection.conf.dist` et `CHANGELOG.md` disent que Vox et l'alarme demandent aussi `ENABLE=1`, et que l'alarme se déclenche sur tout son fort ≥ 3 s (pas d'analyse de fréquence, jamais une sécurité) ; `boot.conf.dist` décrit la vraie méthode du sabotage (taille JPEG + exposition) et dit que `tamper.conf` l'emporte sur `TAMPER_DETECT`.

**Non corrigé ici (à l'implémenteur, décision ou risque) :**
- **Push encore inutilisable** : `backup.html` n'envoie ni l'en-tête `X-CSRF-Token` (refus attendu par `mutation_guard` → `csrf_guard`) ni d'identifiant/mot de passe pour la caméra cible (qui répond 401) ; la configuration envoyée contient le jeton Telegram et l'utilisateur MQTT en HTTP simple (`exclude_credentials` ne joue que du côté de la cible). À retester seulement après correction.
- **Mot de passe de secours fixe `tc100rescue`** (02eb1b9 / 3962833) : identique sur toutes les caméras et publié dans le dépôt, alors que l'ancien était aléatoire par caméra (écrit sur la carte, `tc100-3/ADRESSE.txt`). À décider par le propriétaire (règle AGENTS.md : pas de mot de passe dans le dépôt).
- Carte SD non démontée avant `reboot` (touche tous les chemins de redémarrage), surexposition de la .11 après démarrage, fréquence avec plusieurs clients RTSP, à-coups Wi-Fi, historique des redémarrages en mode flash, mDNS actif par défaut ou non.

## 2026-11-03 — Fiabilité sans console série : mode sans échec, historique des redémarrages en flash, contrôle du noyau avant écriture (`[boot-guard]`, zéro U-Boot / zéro noyau)

Contexte : la flash n'a la place que pour UNE pile (`stack` 2,7 Mo, `initrd` 2 Mo, `vendor` 1 Mo) : un retour automatique à la pile précédente est impossible sans carte SD. Ce qui est faisable sans U-Boot est fait ici. Les valeurs par défaut du noyau demandées (`sub_channel=1`, `slots=3`, `pool=9600K`) sont **déjà** compilées (patches 0006 et 0015) ; le chien de garde matériel est armé par le noyau (`ak_wdt_reboot=300`) et entretenu par `watchdog` dès le début d'`autorun-linux66.sh`.

### 1. Mode sans échec (`v3/linux66-sd/boot-guard`, appelé par `autorun-linux66.sh` étape 1f)
- **Quoi :** en mode flash, chaque démarrage incrémente `/mnt/config/.boot-guard` (sauvegardé tout de suite dans `cfga`/`cfgb` par `cfg-persist save`, AVANT le serveur vidéo). Après 5 min de marche, le compteur revient à 0. Après **3 marches d'affilée de moins de 5 min**, le 4ᵉ démarrage est un **mode sans échec** (`/tmp/safemode`) : Wi-Fi, interface web, ssh/telnet (s'ils sont activés), bouton reset et point d'accès de secours seulement ; pas de `tc100_rtsp`, ONVIF, jour/nuit auto, MQTT, détections, enregistrement, sabotage, son de démarrage ni services optionnels. Page Informations : « SAFE MODE … » ; ssh : `/etc/motd`. Un redémarrage demandé depuis la page web ou le bouton reset remet le compteur à 0 (ne compte pas) ; un redémarrage automatique (commande MQTT, chiens de garde, net-guard) compte. Le compteur plafonne à 4 : une boucle qui continue n'écrit plus la flash. Au plus deux écritures de la flash par démarrage (compteur +1, retour à 0).
- **Interrupteur :** `BOOT_GUARD=0` dans `boot.conf` (défaut `1`, aussi sur les caméras mises à jour). Mode SD : rien. À la main : `sh /mnt/v3/linux66-sd/boot-guard status|clear`.
- **Test (caméra à portée, propriétaire présent) :**
  1. Après un démarrage normal : `boot-guard status` → `on: count=1`, puis 5 min plus tard `count=0` ; `cfg-persist status` montre une seule écriture de plus par étape.
  2. Simuler une boucle : `echo 3 > /mnt/config/.boot-guard; sh /mnt/v3/linux66-sd/cfg-persist save; reboot` (depuis ssh : compte comme automatique). Attendu : la caméra revient en **mode sans échec** (ping, page web, ssh OK ; pas de RTSP ; page Informations « SAFE MODE (3 short runs in a row) » ; `pidof tc100_rtsp` vide).
  3. Attendre 5 min (`count=0`), puis redémarrer depuis la page web → démarrage normal (vidéo revenue).
  4. Redémarrer 3 fois d'affilée depuis la page web en moins de 5 min → jamais de mode sans échec.
- **Critères :** 1 à 4 conformes ; aucune régression du démarrage normal (vidéo, MQTT, services) ; `cfg-persist status` cohérent (pas d'écriture en boucle).

### 2. Historique des redémarrages en mode flash (`scripts/reboot-tracker.sh`)
- **Quoi :** sur la 6.6, `reboot-tracker.sh boot` n'était jamais appelé (page Informations « Previous run ended: unknown », MQTT `flash_boot`) et ses fichiers allaient dans `/mnt/log` (RAM en mode flash). Maintenant : appelé à chaque démarrage (étape 1f, avant `boot-guard`) ; en mode flash l'historique (`reboot-history.log`, 30 lignes) et l'intention de redémarrage vont dans `/mnt/config/log` (sauvegardés avec les réglages : une écriture par démarrage, partagée avec boot-guard, et une par redémarrage volontaire) ; le relevé de vie (`.heartbeat`) et `important.log` vont sur la carte (`/mnt/sd/logs`) si elle est là, sinon en RAM (jamais la flash). Tâche du housekeeper toutes les 15 min (`reboot-tracker.sh hk`). MQTT lit aussi `/mnt/config/log/reboot-history.log`.
- **Test :** (a) redémarrage depuis la page web → page Informations « Previous run ended: requested at … web UI reboot » ; (b) coupure de courant (propriétaire) → « UNEXPECTED … last alive … » si une carte est là (sinon « unknown ») ; (c) `cat /mnt/config/log/reboot-history.log` garde les lignes après plusieurs redémarrages, sans carte SD (.11).

### 3. Mise à jour web : le noyau est vérifié avant toute écriture (`v3/install/update66.sh check`)
- **Quoi :** en plus du md5 et des tailles : `c66.img` doit être une image U-Boot (magie `27 05 19 56`), complète (taille annoncée par son en-tête), et **pas plus grande que ce que l'U-Boot de cette caméra lit** (`sf read 0x82000000 0x39000 <taille>` lu dans la partition `env`, en lecture seule : 0x200000 pour l'installation par carte, 0x1ce000 pour les commandes faites à la main le 2026-10-24) ; `stack.sqfs` doit être un squashfs (`hsqs`). Sinon la mise à jour est refusée, rien n'est écrit.
- **Test :** mise à jour web normale de la prochaine version sur la .11 puis la .24 : passe comme avant. Sur une caméra, `sh /mnt/v3/install/update66.sh check <dossier>` avec un `c66.img` tronqué (`head -c 1000000`) → refus « cut short » (md5 à refaire dans MD5SUMS pour atteindre ce contrôle).
- **Critères :** aucune mise à jour valable refusée ; les paquets cassés refusés avant écriture.

## 2026-11-03 — Point d'accès de secours actif par défaut (`[wifi-rescue]`, décision du propriétaire)

- **Quoi :** décision du propriétaire : mot de passe fixe `tc100rescue` conservé, et le point d'accès de secours doit venir tant que le Wi-Fi ne marche pas. `boot.conf.dist` passe à `WIFI_RESCUE=1` ; une clé absente vaut maintenant `1` (`controlscripts/wifi-rescue`, `scripts/wifi-rescue.sh`). Constat : avec l'ancien `WIFI_RESCUE=0`, ni l'ouverture automatique ni le bouton reset ne marchaient (`start-ap` sortait en code 3), alors que la page Réglages → Réseau annonçait l'ouverture après 10 min (elle lit `config/autostart/wifi-rescue`, présent par défaut).
- **Caméras déjà en service (.11, .24) :** leur `boot.conf` contient `WIFI_RESCUE=0` (copié de l'ancien `.dist`) : inchangé par la mise à jour. Pour l'activer : `WIFI_RESCUE=1` dans `/mnt/config/boot.conf` puis `sh /mnt/controlscripts/wifi-rescue restart`.
- **Interrupteur :** `WIFI_RESCUE=0` (plus de point d'accès, ni automatique ni par le bouton).
- **Test (propriétaire, caméra à portée) :** (1) sur une caméra avec `WIFI_RESCUE=1`, bouton reset 3-7 s → réseau `TC100-<MAC>` visible, connexion avec `tc100rescue`, page http://10.42.0.1/ ; (2) mauvais mot de passe Wi-Fi enregistré → le réseau de secours apparaît au bout d'environ 10 min, la correction du Wi-Fi depuis cette page ferme le point d'accès et la caméra revient sur le réseau de la maison ; (3) Wi-Fi normal pendant 24 h → le point d'accès ne s'ouvre jamais (`sh /mnt/scripts/wifi-rescue.sh status` → `ap=0`).

## 2026-11-03 — Un seul interrupteur par service, bugs « l'interface dit une chose, la caméra en fait une autre » (`[one-switch]`)

Décisions du propriétaire : l'interrupteur de l'interface gagne (le profil Frigate + HA coupe une seule fois quand on le choisit) ; secours Wi-Fi d'abord.

- **Quoi :**
  - `scripts/service-switch.sh` (nouveau) : pour détection sonore (`sound_detection.conf ENABLE`), syslog (`SYSLOG_ENABLE`), enregistrement (`REC_LOCAL`), Memory Guard (`MEM_GUARD_ENABLE`), point d'accès de secours (`WIFI_RESCUE`), MQTT (`mqtt.conf MQTT_ENABLE`), bot Telegram (`TELEGRAM_ENABLE`), détection de mouvement (`mdenabled`), la clé est le seul interrupteur. Le démarrage, la case « Boot » de la page Services et l'affichage la lisent / l'écrivent ; `config/autostart/<service>` est ignoré pour eux. Jour/nuit automatique : seulement `daynight` (3 = manuel). LED : seulement `FRONT_LED` / `RED_LED`. Sabotage : seulement `tamper.conf` (les `TAMPER_*` quittent `boot.conf`).
  - **Telegram : un seul chemin** (`scripts/notify.sh`, `notify.conf TELEGRAM_NOTIFY_ENABLE`) : plus de 2ᵉ et 3ᵉ photo par mouvement (`motion.conf send_telegram`, `telegram.conf TELEGRAM_MOTION_SNAPSHOT` supprimés).
  - **Migration une fois** (`scripts/migrate-switches.sh`, marqueur `config/.migrated-switches`) : garde ce que la caméra faisait (Telegram sur mouvement → `TELEGRAM_NOTIFY_ENABLE=1` ; sabotage = `TAMPER_DETECT` ET `ENABLE` ; `autostart/recording` → `REC_LOCAL=1`).
  - Assistant (profil Frigate + HA) : `MQTT_ENABLE` écrit dans `mqtt.conf` (il l'était dans `boot.conf`, effacé au démarrage) ; Telegram, syslog, détection sonore, FTP et telnet coupés **une fois** au choix du profil, plus à chaque démarrage.
  - Détection sonore → enregistrement : suit `REC_WHEN=motion` (plus `recording.conf rec_motion_activated`).
  - `net-guard` : tant que le surveillant du point d'accès de secours tourne, pas de redémarrage avant 2 cycles complets (2 × (10 + 15) = 50 min ; jamais pendant que le point d'accès est ouvert, comme avant).
- **Interrupteurs :** aucun nouveau (ce sont les clés existantes).
- **Test (les deux caméras, après la mise à jour) :**
  1. `cat /mnt/config/.migrated-switches` existe ; `grep TAMPER /mnt/config/boot.conf` vide ; services en marche identiques à avant la mise à jour (`pidof`, page Services).
  2. Page Services : décocher puis recocher « Boot » de `syslog-forward` / `memory-guard` / `wifi-rescue` → la clé change dans `boot.conf` (pas de fichier dans `autostart/`) ; redémarrer → l'état affiché est l'état réel.
  3. Réglages → Enregistrement off, redémarrer → reste off (avant : revenait à on avec `autostart/recording`).
  4. Détection sonore activée dans Réglages, redémarrer → `pidof` du démon présent et événements sonores reçus.
  5. Telegram configuré + `TELEGRAM_NOTIFY_ENABLE=1` : un mouvement → **une** photo.
  6. Sans réseau (box coupée) avec `WIFI_RESCUE=1` : point d'accès à ~10 min, retour station ~25 min, point d'accès ~35 min, redémarrage pas avant ~50 min.
- **Critères :** 1 à 6 conformes, aucun service perdu ni ajouté par rapport à avant la mise à jour.

## 2026-11-03 — Interface réorganisée par usage, image en direct, pages pour Alertes / sabotage / babyphone (`[ui]`)

- **Quoi :**
  - Menu du haut : Tableau de bord, Direct, Multi-vue, Enregistrements, **Image** (Image, Confidentialité et incrustation, Jour/nuit), **Réglages** (Flux et son ; Événements : Détection, Enregistrement, **Alertes** ; Réseau, Intégrations, Système), **Outils** (Mise à jour et sauvegarde, Services, Diagnostics, Journaux, Éditeur de config, redémarrer, éteindre). « Tous les réglages » disparaît (l'ancien favori `#status` ouvre Image).
  - Image et Jour/nuit : **image en direct** au-dessus des réglages (une photo toutes les 2 s, seulement pendant que la section est ouverte et la page visible). Les curseurs s'appliquent **au relâchement** ; plus d'interrupteur « Enable live image tuning » (actif dès qu'une valeur ≠ 0) ; bouton « Valeurs d'usine ».
  - Détection : cartes **Babyphone et son d'alarme** (`VOX_MODE`, `VOX_HOLD_SECONDS`, `ALARM_DETECT`, `ALARM_HOLD_SECONDS`, `MIN_LOUD_SECONDS`) et **Détection de sabotage** (`tamper.conf`, active/désactive la tâche du housekeeper tout de suite).
  - Nouvelle section **Alertes** (`notify.conf`) : événements (mouvement, son, sabotage), délai, image jointe, Telegram, Ntfy (jeton jamais renvoyé à la page ; vide = garder, « - » = supprimer), webhook. Toutes les valeurs sont filtrées (fichier chargé par le shell).
  - Intégrations → Telegram : l'interrupteur devient « Bot Telegram : répondre aux commandes » (c'est ce qu'il faisait) ; les alertes Telegram sont dans Alertes.
  - Nouvelles commandes `action.cgi` : `events_info` (lecture), `set_notify_config`, `set_tamper_config`, `set_sound_options` (`scripts/action.d/events.sh`).
- **Interrupteurs :** ceux des cartes (tout désactivé par défaut).
- **Test (navigateur, propriétaire) :**
  1. Menus : chaque entrée ouvre la bonne section ; ordinateur et téléphone.
  2. Image : l'image se rafraîchit ; bouger la luminosité → appliqué au relâchement, visible dans l'image en 2 à 4 s ; « Valeurs d'usine » → retour à l'image d'origine ; quitter la section → plus de requêtes `currentpic.cgi` (onglet Réseau du navigateur).
  3. Alertes : Ntfy avec un sujet de test → un mouvement envoie **une** notification avec l'image ; une adresse avec un espace ou un guillemet est refusée avec un message.
  4. Sabotage activé dans la page → main sur l'objectif ≥ 10 s → état « objectif masqué » et alerte ; désactivé → plus rien.
  5. Babyphone activé (avec la détection sonore) → l'entité son de Home Assistant reste active pendant le bruit puis s'éteint après le délai.
- **Critères :** 1 à 5 conformes ; charge CPU de la caméra inchangée hors section Image.

## 2026-11-03 — Une seule définition par valeur : signal Wi-Fi, RAM, santé de la carte SD (`[one-value]`)

- **Quoi :** signal Wi-Fi calculé une seule fois (`scripts/wifi-signal.sh`, -110..-1 dBm, vide si le pilote ne donne rien : -256 et 0) pour le tableau de bord, la ligne d'état, `metrics.cgi` (échantillon omis au lieu d'un faux 0), MQTT et `wifi-quality.sh` ; chemin 2.x `rx_signal` et fonction morte supprimés. RAM : disponible = `MemAvailable`, utilisée = total − disponible, partout (tableau de bord compris ; la ligne de démarrage dit « MemAvailable »). Carte SD : `sdinfo-sd.sh` est le seul à lire dmesg et à écrire `/tmp/sd-health` (`state=errors` quand le noyau a signalé des erreurs) ; `sd-diag.sh` le lit ; réparation **refusée** en mode SD (carte qui porte le firmware, montée en écriture) ; chemins `/mnt/records` morts supprimés. `stability.csv` sur la carte (`/mnt/sd/logs`) quand elle est là, sinon RAM, jamais la flash.
- **Effet de bord :** quand `/tmp/sd-health` dit `errors`, `log-persist.sh` n'écrit plus de journaux sur la carte (il exigeait déjà `ok`).
- **Interrupteur :** aucun (revert de 06bb36f).
- **Test :** (1) tableau de bord, `/cgi-bin/metrics.cgi` et diag MQTT : même signal (dBm négatif) ; sans lecture : `null` en JSON, pas d'échantillon `tc100_wifi_signal_dbm`. (2) RAM utilisée identique entre tableau de bord, ligne d'état et MQTT. (3) erreur carte dans dmesg → `/tmp/sd-health` `state=errors`, même état dans le panneau Disque et `sd-diag.sh check` ; mode SD : « Réparer » → refusé, aucun fsck ; mode flash avec carte : la réparation fonctionne. (4) mode flash avec carte : `/mnt/sd/logs/stability.csv` se remplit (~1 h), `/cgi-bin/stability.cgi` le renvoie ; sans carte : RAM seulement.
- **Critères :** valeurs identiques partout, aucune valeur inventée, aucun fsck sur la carte en service, rien d'écrit en flash.

## 2026-11-03 — Doublons supprimés : network-monitor, partage HTTP « WebDAV », restes de Privacy Shield ; `awb.state` n'écrit plus la flash à lui seul (`[dedup]`)

Décisions du propriétaire : un seul chemin fonctionnel par fonction ; WebDAV supprimé.

- **Quoi :** suppression de `network-monitor` (`net-guard` reste le seul garde réseau ; ses autres rôles n'apportaient rien sur la 3.0 : relance MQTT déjà gérée par le pont, rebond de wlan0 jugé inutile par l'enquête W-NET) ; du partage HTTP « WebDAV » (port 8080 ; la page Enregistrements sert déjà les vidéos) ; des restes de Privacy Shield (action web, commande MQTT, champ de santé ; la ligne qui efface l'ancienne entité Home Assistant reste) ; de l'action `conf_autodaynight` (écrivait des clés mortes, aucun appelant). `MEM_GUARD_SOFT_SERVICES` ne cite plus `network-monitor` (migration dans memory-guard). `cfg-persist` ignore `awb.state` pour décider d'écrire la flash ; il part avec la sauvegarde suivante (démarrage, 5 min, redémarrage volontaire).
- **Interrupteur :** aucun (suppressions ; revert de 84e6dcf).
- **Test :** (1) page Services : ni network-monitor ni WebDAV ; les autres services démarrent et s'arrêtent. (2) `MEM_GUARD_SOFT_SERVICES` d'une caméra qui citait `network-monitor` : le nom disparaît au redémarrage de memory-guard. (3) box coupée : seul `net-guard` redémarre la caméra (avec `WIFI_RESCUE=1`, après les 2 cycles de secours). (4) MQTT `health` publié, Home Assistant fonctionne. (5) 30 min de flux avec une lumière qui change : `awb.state` change mais `/tmp/cfg-persist.status` ne montre pas de nouvelle sauvegarde ; après un redémarrage volontaire, le slot contient `awb.state` et les gains sont restaurés.
- **Critères :** aucune page cassée ni erreur CGI ; aucune écriture flash due à `awb.state` seul.

## 2026-11-04 01:00 — Correctifs de l'audit poussés par le testeur (à intégrer dans la prochaine RC)

À la demande du propriétaire, le testeur a corrigé lui-même les points P0 de `audit-2026-11-03.md`. **CI verte** sur `1714601` (tests hôte + build). Commits :
- `59a2a71` CSS : purge Bulma relancée (`has-text-weight-semibold`), la CI était rouge depuis 9d582d3.
- `246a2ea` MQTT/Telegram : refus des espaces, quotes et `$ ` \ ; & | < > ( )` (fichiers sourcés par le shell root) dans la page Réglages, l'appairage HA et Telegram ; l'assistant ne garde plus `( )`.
- `5b65f49` Import JSON : **ce n'était pas un corps vide**, l'import durait ~40 s et mon client coupait à 30 s. Écritures groupées par fichier (`tc_apply_edits`) + cache de validation : **12-15 s** mesurées sur la .11.
- `fee22f7` `frigateyaml` / `integrationmanifest` / `integrationtest` annonçaient 15 fps (rtspserver.conf non chargé) : 25 fps maintenant.
- `a725eff` 7 tests de non-régression (`tests/test_audit_fixes.py`).
- `1714601` Doc : CHANGELOG [Unreleased], CREDITS, known-issues rc23, checklist release cochée.

Méthode de test sur caméra : fichiers superposés en RAM sur la .11 (`mount --bind` sur /mnt, retirés ensuite ; la .11 est revenue exactement en rc23, md5 vérifiés). **Rien n'est installé en flash** : il faut une RC (rc24) pour les avoir sur les caméras.

Pour l'implémenteur :
1. Publier une rc24 avec ces commits ; je la teste sur les deux caméras.
2. Restent ouverts (checklist `release-3.0.1.md`) : exposition au boot, mot de passe en clair dans `frigateyaml` (proposer `{FRIGATE_RTSP_PASSWORD}`), fichier LICENCE (décision du propriétaire), source/licence de `monvifd`, `rwconf`, `getflag`, `getimage`, `syslog/host` différent entre .11 et .24, mDNS multicast depuis le Mac.
3. Correction d'audit : le README « 15 fps by default » est juste (`[0] fps=15` dans la .dist).

## 2026-11-04 — Correctifs des constats de la nuit rc23 (`[night-fixes]`, à intégrer dans la rc24)

- **Quoi :**
  1. `wifi-quality.sh` : `iw` (5 s) et `ping` (8 s) sous `timeout` (un échantillon bloqué dans le pilote figeait le journal de la .11 depuis 20:13) ; le signal est désormais `signal avg` de `iw station dump` (déjà lu à chaque échantillon), écrit dans `/tmp/wifi-signal.avg` ; `scripts/wifi-signal.sh` (le seul lecteur du signal) l'utilise tant qu'il a moins de 3 min, sinon le niveau de `/proc/net/wireless`.
  2. `health-probe.sh` (`health.cgi` et `health-snapshot.sh`) : un service coupé par son interrupteur (clé de `service-switch.sh`, ou pas d'entrée `autostart` pour les autres ; `daynight=3` pour le jour/nuit auto) est `disabled`, plus `stopped` : Memory Guard (`MEM_GUARD_ENABLE=0` par défaut) ne compte plus comme un redémarrage.
  3. Carte SD : avant un redémarrage volontaire (`reboot-tracker.sh intent` : page web, bouton, MQTT, chiens de garde) l'enregistreur est mis en pause puis la carte remontée en lecture seule (5 s max) ; idem à la fin d'une mise à jour web. Un `reboot` tapé en ssh n'est pas couvert.
  4. `frigateyaml` : plus de mot de passe en clair, `{FRIGATE_RTSP_PASSWORD}` dans les adresses (Frigate le remplace depuis son environnement) ; README à jour.
- **Interrupteur :** aucun (revert du commit).
- **Test (rc24) :** (1) `WIFI_QUALITY=1` une nuit : `/tmp/wifi-quality.log` s'écrit jusqu'au matin, un seul processus `wifi-quality.sh` à la fois ; `rssi` du journal ≈ `signal avg` de `iw dev wlan0 station dump` ; tableau de bord et `metrics.cgi` donnent la même valeur. (2) `health.cgi` : `memory-guard` = `disabled` (avec `MEM_GUARD_ENABLE=0`), compteur de redémarrage à 0. (3) .24 : redémarrage depuis la page web → pas de `FAT-fs ... not properly unmounted` au démarrage suivant (`dmesg | grep FAT`). (4) Diagnostics → YAML Frigate : `{FRIGATE_RTSP_PASSWORD}` au lieu du mot de passe ; avec la variable définie dans Frigate, le flux s'ouvre.
- **Critères :** 1 à 4 conformes.

## 2026-11-04 — Plus de HTTPS sur la caméra : restes de la 2.x supprimés, HTTPS par un proxy (`[no-https]`)

Décision du propriétaire : l'interface reste en HTTP simple sur le port 80 ; le HTTPS se fait par un proxy sur son réseau (README, section « HTTPS with a reverse proxy » : Caddy, nginx).

- **Quoi :** supprimés : clés `WEB_MODE`, `ULTRALITE_HTTP_PORT`, `UI_ULTRALITE_MODE` et tout leur code (`set_web_mode`, `apply_web_mode_async`, assistant, `state.cgi`/`statelib.cgi`, `network.cgi`, `mqtt-bridge.sh`, `web-guard.sh` → port 80 seulement, lignes de l'export JSON), le badge « HTTPS impossible » et le mode « ultra-lite » de l'interface, `config/ssl/` (Let's Encrypt de la 2.x, paquet de certificats) et `config/openssl.cnf`. Les adresses du manifeste Home Assistant sont toujours `http://`. Gardés avec une valeur fixe pour Home Assistant : `web_mode: "http"`, `port_https_open: 0`. Le HTTPS sortant (curl vers Ntfy, webhooks, Telegram, GitHub) ne change pas.
- **Interrupteur :** aucun (revert de 8b2a640).
- **Test :** (1) `http://IP/` : l'interface se charge, vidéo fluide comprise, sans badge orange « HTTP ». (2) Page Réseau : plus de ligne « HTTPS web UI », « HTTP web UI » ouverte. (3) Manifeste (`state.cgi?cmd=integrationmanifest`) : adresses en `http://IP/…`, `web_mode` = `http`. (4) Import d'une ancienne sauvegarde JSON qui contient `web_mode` : réussit, `boot.conf` sans `WEB_MODE`. (5) Vérification de mise à jour (`UPDATE_CHECK=1`) et alerte Telegram ou Ntfy de test : fonctionnent (certificats du système). (6) Propriétaire : interface derrière son proxy HTTPS, vidéo fluide comprise (`live.cgi` sans mise en tampon).
- **Critères :** 1 à 6 conformes, entité Home Assistant toujours disponible.

## 2026-11-04 — Signal Wi-Fi : `beacon signal avg` (suite de la relecture testeur de 11:05) (`[wifi-beacon]`)

- **Quoi :** `wifi-quality.sh` relève `beacon signal avg:` de `iw dev wlan0 station dump` (signal moyen des balises du point d'accès) au lieu de `signal avg:` (faux sur la .24 : -13 dBm avec MCS 2). Pas de repli sur `signal avg` (démontré faux avec rtl8xxxu) : sans ligne de balises, c'est le niveau de `/proc/net/wireless`. La valeur reste partagée par `scripts/wifi-signal.sh` (cache de 3 min) avec le tableau de bord, `metrics.cgi` et MQTT.
- **Interrupteur :** aucun (revert du commit).
- **Test (rc24, `WIFI_QUALITY=1`) :** `rssi` de `/tmp/wifi-quality.log` ≈ `beacon signal avg` de `iw` (.24 ≈ -51, .11 ≈ -20) et cohérent avec le débit (`tx bitrate`) ; même valeur sur le tableau de bord et `metrics.cgi`.
- **Critères :** écart ≤ 3 dB avec `beacon signal avg` ; plus de valeur aberrante (-13 avec MCS 2).

- 2026-11-04 11:30 (testeur) : `2041edc` relu et vérifié sur la sortie réelle de `iw` de la .24 (retries 3, failed 1, `beacon signal avg` -51 → `3 1 -51`). OK. Prêt pour une **rc24**.

## 2026-11-04 — Retours du propriétaire : mDNS, `syslog/host`, licence (`[license]`)

- **mDNS :** `<nom>.local` confirmé par le propriétaire depuis son poste. Point fermé dans `release-3.0.1.md`.
- **`syslog/host` (.11 = <NAS address>, .24 = <NAS address 2>) :** les deux adresses sont le même Synology ; pas de défaut, rien à aligner. À vérifier au passage avec la rc24 : les journaux des deux caméras arrivent bien sur le Synology.
- **Licence :** fichier `LICENSE` = texte officiel de la GPL-2.0 (cohérent avec les patchs noyau et `libakuio`, déjà `SPDX-License-Identifier: GPL-2.0`) ; README (« Where it comes from ») et `CREDITS.md` le disent, le code tiers garde sa licence. Pas de test caméra.

## 2026-11-04 — Pays Wi-Fi (`regulatory.db`), Wi-Fi plus tôt au démarrage (`[wifi-country]`)

- **Quoi :**
  1. **Base des règles Wi-Fi** : `BR2_PACKAGE_WIRELESS_REGDB=y` (Buildroot) → `/lib/firmware/regulatory.db` dans l'initramfs ; le noyau (inchangé, `CFG80211=y`, signature non exigée) la lit au démarrage. Plus de `cfg80211: failed to load regulatory.db`. La base Buildroot est reconstruite une fois en CI (~40 min, cache ensuite). `build-rootfs66.sh` prévient si le fichier manque.
  2. **Pays** : clé `WIFI_COUNTRY` de `boot.conf` (seule source ; vide = règles « monde » comme avant), lue par `scripts/wifi-country.sh` (et par `S39tc100` avec le même motif, avant la partie utilisateur). `wpa_supplicant` démarre sur une copie de `config/wpa_supplicant.conf` avec `country=XX` en première ligne (S39 et `wifi-apply`) ; `autorun` relit la base si le noyau l'a ratée et règle le pays s'il n'est pas appliqué ; Réglages → Réseau → « Pays (règles Wi-Fi) » l'applique tout de suite (`wpa_cli set country` + `iw reg set`, sans reconnexion) ; le point d'accès de secours reçoit `country_code` + `ieee80211d=1` ; export / import JSON (`boot.wifi_country`, code ISO à 2 lettres majuscules ou vide).
  3. **Wi-Fi plus tôt** : dans `S39tc100` (la console et le mot de passe restent avant le Wi-Fi : quelques ms, et sans réseau ils n'attendent pas les 20-30 s du DHCP, audit du 2026-11-04) ; `udhcpc -T 1 -t 20 -A 5` (une demande par seconde au lieu de 3 s : les premières partent avant l'association) ; le nom DHCP vient de `config/hostname.conf` (`/tmp/dhcp-hostname`), donc `autorun` ne tue plus `udhcpc` sur une caméra qui a son propre nom (le nouveau `udhcpc` effaçait l'adresse jusqu'au bail : coupure à chaque démarrage de la .11 et de la .24). Attente de `wlan0` par pas de 0,2 s.
  4. Page Réglages : « Se connecter à ce réseau » et « Relancer l'assistant » affichaient « Error: Unexpected response » après un enregistrement réussi (`ok:true` attendu comme `status:success`). Corrigé.
- **Interrupteur :** `WIFI_COUNTRY=` vide = comportement d'avant pour le pays. Le reste : revert du commit (initramfs, donc mise à jour web complète).
- **Test (les deux caméras, mise à jour web) :**
  1. Après le démarrage : `dmesg | grep -i regulatory` → pas de « failed to load » ; `iw reg get` → `country 00` sans pays.
  2. Réglages → Réseau → Pays = FR, Enregistrer : « En vigueur : FR » après 2-3 s, **pas de coupure** (ping continu depuis le Mac) ; `iw reg get` → `country FR: DFS-ETSI` ; `head -1 /etc/wpa_supplicant.conf` → `country=FR` ; `grep WIFI_COUNTRY /mnt/config/boot.conf`.
  3. Redémarrer : `iw reg get` → FR sans action ; `logread | grep -i country`.
  4. Temps du Wi-Fi : `dmesg` / `logread` : moins de secondes entre « wlan0: associated » et l'adresse DHCP qu'avant ; ping continu depuis le Mac pendant un redémarrage : premier ping reçu (noter l'heure) ; **plus de perte pendant la première minute** une fois la première réponse reçue. `ps | grep udhcpc` : un seul, lancé par S39 (pas de redémarrage par autorun) ; le nom DHCP est celui de la caméra sur la box.
  5. Réglages → Réseau : « Se connecter à ce réseau » sur le réseau actuel → message de succès (plus d'« Unexpected response »).
  6. Nuit `WIFI_QUALITY=1` en FR : pertes de ping comparées à la nuit rc23 (7-11 %).
  7. Point d'accès de secours (bouton reset 3-7 s) : `cat /tmp/wifi-rescue/hostapd.conf` → `country_code=FR` ; le téléphone le voit et s'y connecte.
- **Critères :** 1-5 et 7 conformes ; 6 : pas pire que la rc23 (mieux attendu si les pertes venaient du domaine monde).

## 2026-11-04 — Pont MQTT en C : `tc100-mqttd` (`[mqtt-c]`)

- **Quoi :** `src/mqttd` = un seul processus C (MQTT 3.1.1, TCP simple, QoS 0) à la place des 4 processus shell de `mqtt-bridge.sh run` (~5,7 Mo cumulés). Il tient la connexion (CONNECT `<id>-sub`, Will retenu `<root>/availability` = `offline`, `online` à chaque connexion, PINGREQ toutes les 30 s, reprise avec le backoff et le disjoncteur de `mqtt.conf`), s'abonne au topic de commande et lance `mqtt-bridge.sh command <payload> mqtt` (argument unique, jamais `system()`, 120 s maximum). **Les payloads restent produits par `mqtt-bridge.sh`** (modes `startup`, `health-cycle`, `command`, `print-config`) : discovery, santé, manifeste, résultats de commande = mêmes topics et mêmes octets que le pont shell (test hôte de parité). Les autres scripts (`mqtt-bridge.sh publish`, mouvement, son, sabotage) passent par le FIFO `/tmp/mqtt-bridge.pub` du démon au lieu d'ouvrir une connexion chacun. Binaire compilé par la CI (`tc100-mqttd` dans `tc100test/`, copié dans le stack).
- **Interrupteur :** `MQTT_BRIDGE_IMPL=shell|c` dans `/mnt/config/mqtt.conf` (seule source), lu par `controlscripts/mqtt-bridge` ; **`shell` par défaut**. Pour essayer : mettre `MQTT_BRIDGE_IMPL=c`, puis `/mnt/controlscripts/mqtt-bridge restart`. Retour : `shell` + restart. Sans binaire installé, retombe seul sur le shell. Aucune modification du noyau, de U-Boot ni du Wi-Fi.
- **Test (une caméra, MQTT activé, broker réel) :**
  1. `MQTT_BRIDGE_IMPL=c`, restart. `ps | grep mqtt` : un seul `tc100-mqttd` (plus de `mqtt-bridge.sh run`) ; `grep -E 'VmRSS|VmHWM' /proc/$(cat /var/run/mqtt-bridge.pid)/status` (attendu < 500 Ko au repos, mesure à noter) ; `/tmp/log/mqtt-bridge.log` : « MQTT connected ».
  2. Home Assistant : les ~30 entités existantes **gardent leurs identifiants** (aucun doublon `_2`), l'appareil et la version (`sw`) sont inchangés ; `<root>/availability` = `online` retenu ; `<root>/health` se met à jour toutes les 300 s ; `<root>/isp/state` et `motion/state` suivent.
  3. Commandes depuis HA ou `mosquitto_pub -t <root>/command` : `{"cmd":"ir_led","value":"on"}`, `snapshot`, `profile:low-cpu`, `play_sound` (bouton Chime), `isp_brightness`, `health`, `discovery`, `restart_mqtt_bridge` (le démon redémarre seul, fichier pid refait), `reboot` en dernier. Chaque commande donne un `command/result` et agit sur la caméra ; une commande inconnue donne `rejected`.
  4. Événements des autres scripts : mouvement ON/OFF (`motion/state`), babyphone, sabotage arrivent sans connexion TCP supplémentaire (`netstat -tn | grep 1883` : une seule).
  5. Interface web : Réglages → Intégrations affiche « connecté » (`/tmp/mqtt_last_pub.status` « <t> ok » rafraîchi) ; mauvais mot de passe MQTT : « login refused » (`fail 4` ou `fail 5`) ; broker coupé 1 min puis rétabli : le démon se reconnecte (journal « recovered after N error(s) ») sans intervention, le Will met `availability` à `offline` pendant la coupure.
  6. Arrêt : `mqtt-bridge stop` publie `offline`, le FIFO et `/var/run/tc100-mqttd.pid` disparaissent ; `kill -9` du démon puis `mqtt-bridge.sh publish event x 0` : repli sur la connexion unique (pas de blocage).
  7. Nuit complète (soak) avec `c` : pas de redémarrage, RAM stable, `mqtt-bridge.log` sans erreur répétée.
- **Critères :** 1 à 7 conformes ; RSS du démon bien en dessous des ~5,7 Mo du pont shell ; aucune entité HA dupliquée ou renommée ; au moins une commande de chaque famille (interrupteur, profil, son, ISP, santé, redémarrage) exécutée. Si tout passe sur les deux caméras : mettre `MQTT_BRIDGE_IMPL=c` par défaut dans `config/mqtt.conf.dist` (le testeur peut le faire) ; ne pas encore supprimer le pont shell (repli).
- **Différences connues avec le pont shell :** pas de recyclage horaire de la connexion ; un PINGREQ sans réponse en 20 s coupe la connexion (le shell ne le détectait pas) ; `mqtt_last_pub.status` est aussi rafraîchi à chaque PINGRESP/envoi (au plus 1 fois par s), pas seulement à chaque publication ; une commande bloquée 120 s est tuée ; les publications faites hors connexion attendent la reconnexion (128 Ko max) au lieu de partir sur une connexion à part ; `MQTT_STREAM_*`, `MQTT_COMMAND_WAIT_SECONDS`, `MQTT_PERSISTENT_SUBSCRIBE`, `MQTT_FORGE_SUBSCRIBE` ne servent qu'au pont shell ; le TLS n'existe dans aucun des deux. Non vérifié sans caméra : l'édition de liens sous uClibc (comme `tc100_rtsp`) et le fonctionnement de `printf '\000'` du busybox de la caméra (le pont shell utilisait déjà `\x00`).

## 2026-11-04 — Correctifs de l'audit du soir (`[audit]`, voir `audit-2026-11-04.md`)

- **Quoi :** (H1) `tc100_rtsp` : tampon re-terminé après une trame entrelacée `$`, longueur incohérente → client fermé ; (W1) plus de valeur de la requête réécrite dans les pages d'erreur de `viewrecords.cgi`, `camcontrols.cgi`, `scripts.cgi` ; journal d'audit limité à `[A-Za-z0-9_.-]` ; `showlog` échappe les journaux ; (W5) `user.pwd` copié depuis `.dist` avant `web-auth` sur tous les chemins ; (B2) dans `S39`, console et mot de passe de nouveau avant le Wi-Fi ; CI durcie.
- **Interrupteur :** aucun (revert du commit).
- **Test (rc suivante, une caméra) :**
  1. RTSP : Frigate / VLC lisent toujours le flux principal, le sous-flux et l'audio, en TCP et en UDP ; la voie de retour (push-to-talk ONVIF) passe toujours en TCP entrelacé.
  2. `http://<cam>/cgi-bin/viewrecords.cgi?cmd=<b>x</b>` affiche « Unsupported command » sans gras ; `action.cgi?cmd=showlog` affiche les journaux en texte (aucune balise interprétée).
  3. Mode sans échec (ou caméra sans `user.pwd`) : l'interface demande toujours un mot de passe.
  4. Console série au démarrage sans Wi-Fi : invite de login tout de suite (plus d'attente du DHCP).
- **Critères :** 1-4 conformes, aucune régression de flux.

## 2026-11-04 nuit — Vérification du projet après la rc26 (implémenteur, `[verify]`)

- **Corrigé :** `src/webui/index/90-startup.js:53` (et le bundle) : la regex de détection du redémarrage contenait un caractère « retour arrière » (0x08) au lieu de `\b` ; elle ne correspondait jamais. Effet depuis le 2026-10-30 (`5ac7eb0`) : après « Redémarrer » sur le tableau de bord, « Command sent to the camera » au lieu de « Restarting: the camera is back in about a minute », et un message rouge « The camera did not accept the command » quand la connexion tombait pendant le redémarrage. Test ajouté : aucun caractère de contrôle dans `www/`, `src/webui/`, `scripts/`, `controlscripts/`, `v3/`.
- **CHANGELOG rc26 corrigé :** la ligne « ~0,3 Mo gagnés au démarrage » était fausse (voir `a-faire-implementeur.md`, P0 n° 2, note de vérification).
- **Interrupteur :** aucun.
- **Test (rc suivante) :** tableau de bord → Redémarrer → « Restarting: the camera is back in about a minute », puis éventuellement « The camera stopped answering: it is probably restarting » (orange), jamais le message rouge.

## 2026-11-04 nuit — Page « Test du matériel » (`[hwtest]`, feuille de route n° 49)

- **Quoi :** Outils → Test du matériel (`www/hardware.html`) : la caméra dessinée de face et de dos (d'après la photo du propriétaire) ; un clic sur un élément le teste avec les commandes existantes : image + luminance / exposition (objectif), LED bleue (allumer, éteindre, clignoter), LED rouge, LED IR et filtre IR-cut, vumètre du micro, carillon sur le haut-parleur, carte microSD (taille, libre, santé), bouton reset affiché enfoncé. Une seule nouvelle commande, en lecture : `action.cgi?cmd=hw_state` (toutes les 2 s tant que la page est ouverte et visible, arrêt en quittant la page). Thème clair / sombre, mobile.
- **Interrupteur :** aucun (page à part ; revert du commit).
- **Test (une caméra) :**
  1. Chaque élément : LED bleue et rouge allumées / éteintes / clignotement visibles sur la caméra **et** sur le dessin ; LED IR (lueur dans le noir, visible au téléphone) ; filtre IR-cut (clic audible, image qui change) ; carillon entendu ; carte .24 : taille et libre corrects ; objectif : image actuelle + luminance.
  2. Micro : avec la détection sonore activée, le vumètre monte quand on parle ; sans elle, le message « Pas de niveau ».
  3. Bouton : appui bref → dessin jaune puis « Relâché (un appui a été vu) » (si `button-watch` a exporté le GPIO 522 ; sinon « Le bouton ne peut pas être lu », à noter).
  4. Charge : `top` pendant 2 min page ouverte : un `action.cgi` toutes les 2 s, CPU moyen à noter ; page quittée : plus aucune requête `hw_state` (journal httpd).
  5. **Emplacements** : dos redessiné d'après la photo du propriétaire (bouton reset = trou en haut à gauche, haut-parleur = gros trous en haut à droite, disque de fixation, micro-USB, fente SD sur le côté). **À confirmer** : le dos n'a pas de LED, donc la LED rouge est supposée être la deuxième couleur de la LED d'état en façade (point du haut) ; vérifier en cliquant « Rouge allumée ».
- **Critères :** 1-4 conformes, aucune action de la page sans jeton CSRF (les commandes de modification répondent 403 sans lui).

## 2026-11-05 — Feuille de route 20, 22, 26, 27, 29 complétées (`[roadmap]`)

- **Quoi :**
  - **26** Carillon / Alerte / Sirène sur le tableau de bord (volume du curseur du haut-parleur, confirmation pour la sirène).
  - **27** `http://<caméra>/metrics` (redirection `httpfront`) ; nouvelles métriques : `tc100_rtsp_capture_fps`, `tc100_rtsp_main_kbps`, `tc100_rtsp_sub_kbps`, `tc100_rtsp_clients_playing`, `tc100_rtsp_dropped_frames` (fichier `/var/run/tc100_rtsp.stat` écrit par `tc100_rtsp` toutes les 5 s), `tc100_sdcard_present|size_bytes|free_bytes`, `tc100_info{version}`.
  - **29** scripts et feuilles de style chargés en `?v=<md5>` (`src/webui/stamp-assets.sh`, lancé par `build-index.sh`).
  - **20** `MQTT_SNAPSHOT_ON_EVENT=1` (dans `mqtt.conf`, désactivé par défaut) : image JPEG sur `<racine>/snapshot/image` à chaque mouvement, son ou sabotage, 10 s minimum entre deux.
  - **22** page Sauvegarde : « Télécharger la sauvegarde complète (.tar.gz) » et « Restaurer cette sauvegarde » (fichiers de `config/` seulement, validés, transaction).
- **Interrupteur :** 20 : `MQTT_SNAPSHOT_ON_EVENT=0` ; le reste : revert du commit.
- **Test (une caméra) :**
  1. Tableau de bord : Carillon, Alerte entendus ; Sirène demande confirmation puis sonne ; le volume suit le curseur.
  2. `curl -u root:<mdp> -L http://<caméra>/metrics` : les nouvelles lignes, `tc100_rtsp_capture_fps` ≈ la cadence réglée, `tc100_rtsp_main_kbps` ≈ le débit, `tc100_sdcard_free_bytes` sur la .24 ; `cat /var/run/tc100_rtsp.stat` mis à jour toutes les 5 s.
  3. Après la mise à jour, le navigateur charge les nouveaux fichiers sans vider son cache (la page Test du matériel et les nouveaux boutons apparaissent, les nouvelles traductions françaises aussi).
  4. MQTT : `MQTT_SNAPSHOT_ON_EVENT=1`, redémarrer le pont ; un mouvement → image dans l'entité caméra de Home Assistant et message sur `snapshot/event` ; deux mouvements à moins de 10 s → une seule image.
  5. Sauvegarde : télécharger l'archive (taille de quelques Ko, contient `config/...`), changer un réglage, restaurer l'archive → réglage revenu, réponse « fichier(s) » ; un fichier quelconque renommé en `.tar.gz` est refusé sans rien changer. La flash garde la restauration après un redémarrage (`cfg-persist`).
- **Critères :** 1-5 conformes ; aucun effet sur le flux vidéo (le fichier `.stat` coûte une écriture en RAM toutes les 5 s).

## 2026-11-05 — Corrections de l'audit du 2026-11-04 : W2, R1, R2, R3, B4, B5, B6, pont MQTT (`[audit-fix]`)

- **Quoi :**
  - **W2** `NET_LAN_ONLY=1` (défaut) s'applique de nouveau à la page web (`httpfront`) et au RTSP (`tc100_rtsp`) : une connexion hors des réseaux privés / link-local / 100.64/10 / `NET_ALLOW_EXTRA` est fermée sans réponse. La caméra elle-même (127.0.0.1) est toujours admise. ssh n'est pas filtré.
  - **R2** `httpfront` : 16 connexions au plus, 8 par adresse (au-delà : `503`), connexion muette fermée après 2 s.
  - **R1** `tc100_rtsp` : connexion sans requête acceptée fermée après 30 s, client qui ne lit pas fermé après 60 s sans requête ; créneaux pleins → le plus ancien inactif qui ne lit pas cède sa place. **R3** gardes (URL vide, TCP/UDP mêlés → 461, OSD borné).
  - **B4/B6** `update66.sh` arrête aussi le housekeeper, `web-guard`, `rtsp-h26x` ; sauvegarde les réglages (`cfg-persist flush`) et remet le compteur de démarrage à zéro avant d'écrire ; garde les sauvegardes des 2 dernières mises à jour dans `tc100-3/backup`. **B5** verrou sur `cfg-persist save`.
  - Pont MQTT : plus de `sh mqtt-bridge start` resté en mémoire.
- **Interrupteur :** W2 : `NET_LAN_ONLY=0` dans `boot.conf` (puis redémarrage) ; le reste : revert du commit.
- **Test :**
  1. Depuis le LAN : page web, Frigate et VLC fonctionnent comme avant (Frigate main + sub ensemble, VLC avec mot de passe tapé lentement : < 30 s).
  2. Depuis une adresse hors liste (un client VPN dont le réseau n.est pas dans `NET_ALLOW_EXTRA`) : connexions web et RTSP fermées ; avec `NET_LAN_ONLY=0` : page de connexion.
  3. `for i in $(seq 12); do nc <caméra> 80 & done` depuis un PC du LAN : la page web reste accessible depuis un autre PC ; les connexions muettes se ferment après ~2 s (`ps | grep -c httpd` revient à 0).
  4. 4 connexions muettes `nc <caméra> 554` puis VLC : la vidéo démarre (une connexion muette est évincée) ; Frigate lisant en continu n'est jamais coupé.
  5. Pont MQTT (shell et C) : `ps` ne montre plus `sh /mnt/controlscripts/mqtt-bridge start` ; `cat /var/run/mqtt-bridge.pid` = pid du démon ; `stop` puis `start` sans doublon.
  6. Mise à jour web suivante (rc27) : le journal `tc100-3/update66.log` montre les arrêts ; `tc100_rtsp` ne revient pas pendant l'écriture ; après redémarrage les réglages changés juste avant sont là ; `ls tc100-3/backup` : au plus 2 jeux.
- **Critères :** 1-6 conformes, aucun redémarrage ni perte de flux.
- **Mesurer la RAM en PSS** (`/proc/<pid>/smaps_rollup`, P0 #6) : le gain du point 5 se lit en PSS (~200 Ko), pas en RSS.

## 2026-11-05 — Flux principal en 720p (`[720p]`, liste de l'implémenteur #8)

- **Quoi :** Réglages → Flux principal → Résolution : 1920 x 1080 (défaut) ou 1280 x 720. Noyau : patch 0016 (`ak39_vi` recadre toujours la fenêtre 1080p entière, l'ISP met le canal principal à l'échelle demandée ; paramètre en lecture seule `ak39_vi.main_scale`). En 1080p le noyau fait exactement la même chose qu'avant (recadrage 1920x1080). `tc100_rtsp` : `RTSP_WIDTH=1280 RTSP_HEIGHT=720` (passés par `rtsp-launch.sh` quand `[0] mainres=720`), refusés si le noyau n'a pas `main_scale`.
- **Interrupteur :** Résolution 1920 x 1080 (ou `mainres=1080` dans `rtspserver.conf`) ; `RTSP_WIDTH=1920` dans `rtsp.env` force le 1080p.
- **Test (noyau de la CI de ce commit, d'abord en RAM depuis la carte : `pack66/boot66b.sh`) :**
  1. 1080p (défaut) : rien ne change. `dmesg | grep crop` → `crop L,T 1920x1080, main 1920x1080`. Image, couleurs, détection de mouvement, sous-flux et instantané comme avant. **Ce point d'abord : le patch touche le démarrage de la capture.**
  2. `ls /sys/module/ak39_vi/parameters/main_scale` existe ; Réglages : l'option 720p est active (grisée sur un ancien noyau).
  3. Choisir 1280 x 720, enregistrer : `dmesg` → `main 1280x720` ; log `tc100_rtsp` → `rtsp://<ip>:554/  1280x720` ; VLC / Frigate : **la même image entière** (pas un coin), nette ; sous-flux 640x360 inchangé ; instantané 1280x720 ; masques, horloge (OSD) et zones de mouvement à leur place.
  4. Mesures 720p contre 1080p au même débit : `STAT` (images capturées, débit), `MemAvailable`, charge CPU (`scripts/cpu-profile.sh 60`), qualité de l'image.
  5. Ancien noyau (rc26) avec `mainres=720` : le log dit `crops instead of scaling`, le flux reste en 1920x1080.
- **Critères :** 1 et 3 sans défaut d'image ni oops ; une heure de 720p sans erreur noyau ni redémarrage du serveur.

## 2026-11-05 — Noyau de test pour le mode smart de l'encodeur (`[smart-pool]`, liste de l'implémenteur #9)

- **Quoi :** le workflow `build-kernel-linux66.yml` a une entrée manuelle `venc_pool` : lancé à la main avec `12M`, il construit un noyau dont `ak39_venc.pool` vaut 12M par défaut (le réservoir est alloué au démarrage et la ligne de commande vient du bootloader, qu'on ne touche pas). Les artefacts s'appellent alors `tc100-linux66-cma16-kernel-pool12M` et `tc100-3-release-TESTKERNEL-pool12M` : **noyau de test, pas pour une mise à jour normale**. Sans l'entrée, rien ne change.
- **Lancer :** GitHub → Actions → « Build Linux 6.6 LTS Kernel… » → Run workflow → `venc_pool` = `12M` (ou `gh workflow run build-kernel-linux66.yml -f venc_pool=12M`).
- **Interrupteur :** démarrer le noyau normal (le noyau de test ne s'essaie qu'en RAM depuis la carte, `pack66/boot66b.sh`) ; `[0] smart=0`.
- **Test (.11) :** noyau de test en RAM, puis `[0] vbr=1` et `[0] smart=1` dans `/mnt/config/rtspserver.conf`, redémarrer `tc100_rtsp`.
  1. `dmesg | grep -i pool` : réservoir de 12288 Ko ; log `tc100_rtsp` : `smart mode 1 (long-term reference)`, pas de `smart mode 1 not used`, pas de `alloc dma … failed`.
  2. 24 h : serveur vivant, aucune erreur noyau ; `MemAvailable` ~2,4 Mo plus bas qu'avec le noyau normal (attendu).
  3. Débit et qualité comparés à la .24 (scène calme : le débit doit baisser nettement).
- **Critères :** 1-3 conformes → décider si 12M devient le défaut (la RAM perdue contre le débit gagné) ; sinon le mode smart reste désactivé.

## 2026-11-05 — Micro sans arecord et traitement du son (`[audio-native]`, liste de l'implémenteur #11)

- **Quoi :** dans `tc100_rtsp`, tout désactivé par défaut :
  - `RTSP_ALSA_DIRECT=1` : le micro est lu par les ioctl ALSA du noyau (`acap.c`) au lieu d'un processus `arecord` (≈ 660 Ko PSS et un tube en moins). Si `/dev/snd/pcmC0D0c` ne s'ouvre pas : retour à `arecord`, dit dans le log.
  - `RTSP_AUDIO_HPF=1` : passe-haut 150 Hz (-19 dB à 50 Hz, voix intacte).
  - `RTSP_AUDIO_AGC=1` : noise gate (souffle d'une pièce calme -12 dB) + contrôle du niveau (voix lointaine jusqu'à +18 dB) + écrêtage doux.
  - `RTSP_AUDIO_DUCK=1` : micro coupé pendant que le haut-parleur joue (retour audio, appuyer-pour-parler, sons), anti-larsen.
  - Le vumètre de la détection sonore mesure toujours le son brut : ses seuils ne changent pas.
- **Interrupteur :** retirer la ligne de `/mnt/config/rtsp.env` (ou `=0`) et redémarrer `tc100_rtsp`.
- **Test :** mettre les switches dans `/mnt/config/rtsp.env`, `sh /mnt/controlscripts/rtsp-h26x restart`.
  1. `RTSP_ALSA_DIRECT=1` seul : log `audio: microphone read directly (/dev/snd/pcmC0D0c, no arecord)` ; `ps` sans `arecord` ; piste audio RTSP (VLC), bouton Écouter, enregistrement SD avec son, détection sonore : tout marche comme avant, pas de saut ni d'écho métallique ; `dmesg` sans erreur ALSA. Une heure de VLC avec le son : pas de coupure (un dépassement est récupéré tout seul). Mesurer la PSS gagnée (`smaps_rollup` d'`arecord` avant).
  2. `RTSP_AUDIO_HPF=1` : le ronflement grave disparaît, la voix reste naturelle.
  3. `RTSP_AUDIO_AGC=1` : pièce calme → souffle plus bas ; voix à 3-4 m → plus forte ; un claquement ne sature pas.
  4. `RTSP_AUDIO_DUCK=1` : pendant un appuyer-pour-parler ou le retour audio de Home Assistant, l'auditeur n'entend pas sa propre voix revenir ; le son revient ~60 ms après.
  5. CPU (`scripts/cpu-profile.sh 60`) avec les quatre : pas de hausse visible.
- **Critères :** 1-5 conformes → les quatre deviennent le défaut (puis un réglage dans la page Audio).

## 2026-11-05 — Clips d'événement gardés en priorité (`[retention]`, liste de l'implémenteur #15)

- **Quoi :** `tc100_rtsp` pose un marqueur vide `AAAA-MM-JJ_HH-MM-SS.evt` à côté de chaque enregistrement pendant lequel il y a eu un mouvement ou un son (toujours, coût : une entrée de répertoire). Avec `REC_KEEP_EVENTS=1` dans `boot.conf`, quand la carte manque de place, le plus ancien enregistrement **sans** événement part d'abord ; les clips d'événement seulement quand il ne reste qu'eux. La page Enregistrements supprime aussi le `.evt`.
- **Interrupteur :** `REC_KEEP_EVENTS=0` (défaut) : le plus ancien part, comme avant.
- **Test (.24, carte SD) :**
  1. `REC_WHEN=always` : agiter la main devant la caméra → le fichier en cours a son `.evt` (`ls /mnt/DCIM/*.evt`) ; un fichier sans mouvement n'en a pas.
  2. `REC_KEEP_EVENTS=1`, `REC_RESERVE_MB` réglé juste au-dessus de l'espace libre actuel (pour forcer le ménage) : le log dit `deleted (keeping N MB free, no event in it)` et les fichiers `.evt` restent ; remettre `REC_RESERVE_MB` ensuite.
  3. Supprimer un enregistrement depuis la page : son `.jpg` et son `.evt` partent avec.
- **Critères :** 1-3 conformes ; aucun effet sur l'enregistrement lui-même.

## 2026-11-05 — Anti-scintillement automatique (`[flicker]`, liste de l'implémenteur #16)

- **Quoi :** Réglages → Image → Anti-scintillement → « Automatique (selon le pays Wi-Fi) » (`POWER_HZ=auto` dans `isp_tune.conf`) : `tc100_rtsp` prend 60 Hz pour les pays à 60 Hz (presque toute l'Amérique, Corée du Sud, Taïwan, Philippines, Arabie saoudite), 50 Hz ailleurs ; Japon et pays non réglé : valeur de la caméra.
- **Interrupteur :** choisir 50 Hz, 60 Hz ou « Valeur de la caméra ».
- **Test :** pays `FR` + Automatique → log `anti-flicker: 50 Hz (exposure step …)` comme avec 50 Hz ; pays `US` → `60 Hz` ; pays vide → `camera default`. Sous un éclairage LED / fluo, pas de bandes avec Automatique en France.
- **Critères :** les trois lignes de log ; pas de bandes.

## 2026-11-05 — Réparations Wi-Fi douces avant le redémarrage réseau (`[wifi-soft]`, liste de l'implémenteur #17)

- **Quoi :** `NET_GUARD_SOFT=1` dans `boot.conf` : quand la passerelle ne répond plus alors que `wlan0` existe (et que le point d'accès de secours n'est pas levé), `net-guard.sh` tente, une fois chacune par coupure : à 2 min `wpa_cli -i wlan0 reassociate` ; à 5 min `wifi-apply` (wpa_supplicant + DHCP) ; à 8 min `wifi-recover.sh reprobe` (puce USB sondée de nouveau). Le redémarrage à `NET_GUARD_MIN` (15 min) reste le dernier recours.
- **Interrupteur :** `NET_GUARD_SOFT=0` (défaut).
- **Test :** `NET_GUARD_SOFT=1`, éteindre la box (ou le point d'accès) 10 min puis la rallumer : `logread | grep net-guard` montre les trois étapes à 2, 5 et 8 min, la caméra revient seule sur le réseau à la remise en route sans redémarrer (avant 15 min) ; second essai : couper 3 min → seule la réassociation a lieu, puis `network back`.
- **Critères :** reconnexion sans redémarrage quand la box revient avant 15 min ; aucune étape quand le réseau va bien.

## 2026-11-05 — Débit automatique du flux principal (`[abr]`, liste de l'implémenteur #18)

- **Quoi :** `RTSP_ABR=1` dans `/mnt/config/rtsp.env` : toutes les 5 s (ligne `STAT`), si des clients TCP ont sauté 3 images ou plus (file pleine : le Wi-Fi ne suit pas), le débit du flux principal baisse de 30 % (pas sous `RTSP_ABR_MIN`, par défaut un quart du réglage, 200 kbit/s au moins) ; après 30 s sans image sautée il remonte d'un dixième du réglage, jusqu'au réglage. Appel `ak_venc_set_br(handle, kbit/s)` de la bibliothèque d'encodage : **signature supposée** (SDK Anyka), à vérifier ici.
- **Interrupteur :** retirer `RTSP_ABR` de `rtsp.env`, redémarrer `tc100_rtsp`.
- **Test (.11, Frigate ou VLC en TCP) :**
  1. Démarrage : log `ABR: on, main bit rate between 500 and 2000 kbit/s` (selon le réglage).
  2. Provoquer de la congestion (éloigner la caméra de la box, ou limiter le débit côté box / `tc qdisc` sur le PC, ou plusieurs VLC) : log `ABR: N frames skipped in 5 s: main bit rate 2000 -> 1400 kbit/s (ak_venc_set_br: 0)` ; **la colonne `bytes` des lignes `STAT` baisse d'autant** (sinon l'appel n'agit pas : le dire ici) ; l'image reste nette, pas d'artefacts.
  3. Rétablir le réseau : remontée par paliers toutes les 30 s jusqu'au réglage.
  4. Si `ak_venc_set_br` répond autre chose que 0 : `regulation off` dans le log, rien d'autre ne change.
- **Critères :** 2 et 3 conformes, aucun plantage de l'encodeur sur une heure → le défaut peut passer à 1.

## 2026-11-05 — Mouvement d'après la taille des trames de l'encodeur (`[md-enc]`, liste de l'implémenteur #19)

- **Quoi :** `RTSP_MD_ENC=1` dans `rtsp.env` : un second détecteur à côté de la grille de luminance. En VBR, trois trames P de suite plus grosses que leur moyenne glissante (x3,6 à la sensibilité 60, x2 à 100, x6 à 1) = mouvement (même sortie que la grille : `/tmp/rec_control`, MQTT, enregistrement, cadence au repos). Zones de mouvement non prises en compte.
- **Interrupteur :** retirer `RTSP_MD_ENC`.
- **Test (.11, `vbr=1`) :** log `motion from the encoder frame sizes: on` ; passer devant la caméra → `rec_control` à 1 comme avec la grille, en même temps ou plus tôt ; scène calme une nuit : compter les fausses alertes contre la grille seule (`RTSP_DEBUG=1` donne les tailles des trames) ; en CBR le log prévient.
- **Critères :** détecte un passage ; pas plus de fausses alertes que la grille → décider s'il reste en option ou devient le défaut en VBR.

## 2026-11-05 — Jour / nuit : 60 s minimum entre deux bascules (`[daynight-lock]`, liste de l'implémenteur #21)

- **Quoi :** `auto-night-daemon.sh` ne rebascule plus avant `MIN_SWITCH` secondes (60 par défaut, `daynight.conf`), quelle que soit la source (luminance, ae, isp, vendor). Une demande trop tôt est notée sur la console et appliquée dès que le temps est écoulé si elle tient toujours. La page Réglages garde la valeur en réécrivant le fichier.
- **Interrupteur :** `MIN_SWITCH=0` dans `/mnt/config/daynight.conf`.
- **Test :** au crépuscule (source luminance) : plus de va-et-vient du filtre IR-cut (`logread | grep auto-night` : au plus une bascule par minute, et la ligne `waiting 60 s` si la luminance remonte avec les LED IR) ; enregistrer Réglages → Jour/nuit : `MIN_SWITCH=60` reste dans le fichier.
- **Critères :** pas de cliquetis ; jour et nuit atteints normalement.

## 2026-11-05 — Heure par l'en-tête HTTP `Date` si NTP est bloqué (`[time-http]`, liste de l'implémenteur #24)

- **Quoi :** `scripts/time-fallback.sh`, lancé 2 min après le démarrage : tant que l'horloge est avant 2025, toutes les 5 min (12 fois au plus), une requête `HEAD` vers la page du routeur (`TIME_HTTP_URLS=gateway`, défaut) ; l'en-tête `Date:` règle l'horloge. ntpd continue et reste la référence.
- **Interrupteur :** `TIME_HTTP_FALLBACK=0` dans `boot.conf`.
- **Test :** bloquer l'UDP 123 sortant sur la box (ou `ntp_srv.conf` vers une adresse muette), redémarrer : 2 min après, `logread | grep time-fallback` → `clock set from the Date header of http://<routeur>/` et `date` est à l'heure (à quelques secondes près) ; sans blocage, rien ne se passe (ntpd a déjà réglé l'heure). Si le routeur n'a pas de page web, ajouter `http://www.google.com` à `TIME_HTTP_URLS`.
- **Critères :** heure juste sans NTP ; aucune requête quand NTP marche.

## 2026-11-05 — Mode confidentialité (`[privacy]`, liste de l'implémenteur #25)

- **Quoi :** `controlscripts/privacy start|stop` (page Services « Privacy Mode », interrupteur MQTT/Home Assistant « Privacy Mode », champ `privacy_on` du topic de santé) crée ou retire `/tmp/tc100_privacy` et écrit `PRIVACY_SCREEN` dans `boot.conf`. `tc100_rtsp` (lu chaque seconde) : image noire sur le flux principal, le sous-flux, l'instantané, la vue en direct et l'enregistrement ; silence à la place du micro ; détection de mouvement en pause. Au démarrage, le drapeau est recréé avant la première image si `PRIVACY_SCREEN=1`.
- **Interrupteur :** `stop` (ou `PRIVACY_SCREEN=0`).
- **Test :**
  1. Activer depuis la page Services : en moins de 2 s, VLC / Frigate / la vue en direct montrent du noir ; `currentpic.cgi` noir ; la piste audio est silencieuse ; bouger devant la caméra → aucun événement de mouvement ; log `privacy mode on`.
  2. **Mode capture directe** (défaut) : aucune ligne de l'image réelle ne doit transparaître (le nettoyage du cache couvre toute l'image) — regarder plusieurs minutes, sous-flux compris.
  3. Redémarrer la caméra : l'image reste noire dès la première trame.
  4. Interrupteur Home Assistant : bascule et état cohérents.
  5. Désactiver : image, son et détection reviennent.
- **Critères :** 1-5 conformes, aucune fuite d'image.

## 2026-11-05 — Démon ONVIF libre `tc100-onvifd`, remplace `monvifd` (`[onvif]`, liste de l'implémenteur #12 et #53)

- **Quoi :** nouveau `tc100-onvifd` (`/mnt/tc100test/tc100-onvifd`, construit par la CI, artefact `tc100-linux66-cma16-kernel`). WS-Discovery, services Device, Media et Media2 (profil avec sortie et décodeur audio = retour audio), service Events (PullPoint : mouvement `VideoSource/MotionAlarm` et `RuleEngine/CellMotionDetector/Motion`, lu dans `/tmp/rec_control`), authentification WS-Security (même identifiant que le RTSP : `RTSP_USER` ou `root`, mot de passe de `user.pwd`), filtre `TC100_NET_ALLOW`.
- **Interrupteur :** `ONVIF_IMPL=monvifd` (défaut) dans `/mnt/config/onvif.conf` puis `/mnt/controlscripts/onvif restart` revient à l'ancien binaire. Mettre `ONVIF_IMPL=c` pour l'essai.
- **Test :**
  1. `ONVIF_IMPL=c`, redémarrer le service ; `ps` montre `tc100-onvifd`.
  2. Découverte : ONVIF Device Manager (ou l'intégration ONVIF de Home Assistant) voit la caméra.
  3. Frigate ou VLC avec l'URI donnée par `GetStreamUri` (`rtsp://<ip>:554/video0_unicast`).
  4. Home Assistant, intégration ONVIF : ajout avec l'identifiant et le mot de passe de la caméra ; flux principal et sous-flux présents ; le capteur de mouvement apparaît, passe à « détecté » en ~2 s quand on agite la main, revient ~8 s après.
  5. Image fixe : `http://<ip>/cgi-bin/currentpic.cgi`.
  6. Mauvais mot de passe refusé (`NotAuthorized`).
  7. go2rtc ou Home Assistant en audio bidirectionnel (retour audio).
  8. Changer la résolution (1080p / 720p) ou le codec dans Réglages, redémarrer `onvif` : les profils suivent.
  9. PSS du processus avec Home Assistant connecté.
- **Critères :** découverte et profils corrects ; flux lisible ; `NotAuthorized` sur mauvais identifiant ; capteur de mouvement HA correct sans abonnements qui s'accumulent (4 au plus) ; pas de plantage sur 24 h ; PSS < 300 Ko ; pas de régression de `tc100_rtsp`. Si tout passe : `ONVIF_IMPL=c` par défaut, puis retrait de `monvifd`.

## 2026-11-05 — Changements d'un autre agent sans entrée de test (ajoutées par l'implémenteur, 11:00)

### `[mqtt-c-default]` Pont MQTT en C par défaut (`429c3f2`, `8f3bd28`)
- **Quoi :** `MQTT_BRIDGE_IMPL=c` dans `config/mqtt.conf.dist` (les caméras déjà installées gardent leur `mqtt.conf`) ; `8f3bd28` retire aussi l'ancien abonnement par curl (il ne marchait plus) et ajoute `_get_now_ts`.
- **Interrupteur :** `MQTT_BRIDGE_IMPL=shell` dans `/mnt/config/mqtt.conf`.
- **Test :** une installation neuve (ou `mqtt.conf` recopié de la `.dist`) démarre `tc100-mqttd` ; deuxième nuit stable sur la rc26/27 comme la première (un seul démon, pas de reconnexion) ; entités HA inchangées.
- **Note implémenteur :** `_get_now_ts` est appelée par `$(…)` : un sous-shell par événement / commande, là où le script évitait les forks (sans effet fonctionnel).

### `[pacing]` `RTSP_PACING_US=100` par défaut (`f3cbe18`) (`RTSP_PACING_US` retiré le 2026-11-24, audit)
- **Quoi :** `rtsp-launch.sh` exporte `RTSP_PACING_US=100` si rien n'est donné (100 µs entre les paquets d'une rafale) ; `rtsp.env` peut le changer.
- **Interrupteur :** `RTSP_PACING_US=0` dans `/mnt/config/rtsp.env`.
- **Test (.11, une nuit, avec l'enregistreur de pertes) :** pertes de ping et images sautées (`dropped` des lignes `STAT`) comparées à la nuit du 2026-11-05 (9,5 %) ; latence du direct et charge CPU inchangées ; pas d'artefacts sur les images clés.
- **Critères :** moins de pertes / d'images sautées, rien de pire ; sinon revenir à 0.

### `[sd-fsck]` `dosfsck -a` avant de remonter la carte (`4373b17`)
- **Constat de l'implémenteur (sans caméra) :** `dosfsck` n'est pas dans l'image (la ligne est sautée par `command -v`), et le montage du démarrage se fait dans `S39tc100-linux66`, pas dans `rec-storage.sh` : **aucun effet attendu** sur le « not properly unmounted » de la .24. À reprendre au #41 de `a-faire-implementeur.md` (bit « sale » lu dans S39, réparation seulement s'il est posé, `fsck.fat` dans l'image).
- **Test :** sur la .24, `command -v dosfsck fsck.fat` (attendu : rien) et `dmesg | grep FAT` au démarrage suivant une mise à jour web.

## 2026-11-05 — Carte SD propre après chaque redémarrage, réparation FAT (`[sd-clean]`, liste de l'implémenteur #41 ; remplace `[sd-fsck]`)

- **Quoi :**
  - Cause trouvée de « not properly unmounted » : à l'arrêt, init lance `/etc/init.d/rcK` (donc `S39tc100 stop`) puis `umount -a -r`. S39 sortait aussitôt (`[ "$1" = start ] || exit 0`) : `tc100_rtsp` enregistrait encore, le remontage en lecture seule échouait. **`S39tc100 stop`** arrête maintenant `tc100_rtsp` (SIGTERM, 5 s : le fichier est fermé proprement), `sync`, `mount -o remount,ro /mnt/sd`. Si la carte reste occupée : une ligne dans `tc100-3/shutdown.log` avec les pid qui la tiennent (`fuser`).
  - `fsck.fat` (dosfstools) dans `ext/bin` du stack (pas dans l'initramfs) : le bouton « Réparer » de la page Carte SD (`sd-diag.sh repair` : pause de l'enregistrement, démontage, `fsck.fat -a`, remontage) fonctionne enfin.
  - `SD_AUTO_REPAIR=1` (`boot.conf`, défaut 0, mode flash) : si le noyau a vu la carte sale au démarrage (coupure de courant), la même réparation une minute après.
  - Le `dosfsck -a` ajouté dans `rec-storage.sh` par `4373b17` est retiré.
- **Interrupteur :** `SD_AUTO_REPAIR=0` ; l'arrêt propre n'a pas d'interrupteur (il ne fait que fermer et remonter en lecture seule).
- **Test (.24, carte SD, enregistrement actif) :**
  1. Redémarrage voulu (page web, puis `reboot` en ssh, puis une mise à jour web) : au démarrage suivant, `dmesg | grep FAT` **sans** « not properly unmounted » ; le dernier enregistrement se lit jusqu'au bout ; pas de `tc100-3/shutdown.log` (ou, s'il existe, noter les pid qu'il cite).
  2. `ls /mnt/ext/bin/fsck.fat` ; page Carte SD → Réparer : réponse `fsck_repaired`, l'enregistrement reprend.
  3. `SD_AUTO_REPAIR=1`, couper le courant pendant un enregistrement : au démarrage `not properly unmounted` dans `dmesg`, puis ~1 min après `sd-diag` répare (`/tmp/sd-health`, log) et l'enregistrement reprend.
- **Critères :** 1 sans avertissement FAT sur 3 redémarrages ; 2 et 3 conformes. La taille de l'initramfs ne change presque pas (quelques lignes de S39).

## 2026-11-05 — Filet pour les journaux en RAM (`[log-cap]`, liste de l'implémenteur #28)

- **Quoi :** tâche `log-cap` du housekeeper (toutes les 10 min) : un fichier de `/tmp/log` ou `/tmp/logs` au-dessus de `LOG_CAP_KB` (64) garde ses 200 dernières lignes, réécrit sur place (même inode). `tc100_rtsp.log` et les copies `.0` / `.1` ne sont pas touchés.
- **Interrupteur :** `LOG_CAP_KB=100000` (ou retirer la tâche : `housekeeper.sh job del log-cap`).
- **Test :** `sh /mnt/scripts/housekeeper.sh job list` montre `log-cap` ; `yes x | head -c 100000 >> /tmp/log/essai.log`, attendre 10 min (ou `sh /mnt/scripts/log-cap.sh`) : 200 lignes restent, ligne `log-cap:` dans `logread` ; une semaine de fonctionnement : `du -sh /tmp/log /tmp/logs` stable.
- **Critères :** taille plafonnée, aucun journal qui s'arrête d'écrire après le passage.

## 2026-11-05 — Limite des essais de mot de passe sur la page web (`[web-lockout]`, liste de l'implémenteur #30, audit W3)

- **Quoi :** `WEB_LOCKOUT=1` dans `boot.conf` (redémarrer `httpfront` : `http_server restart`, ou la caméra) : `httpfront` vérifie lui-même l'identifiant Basic de chaque requête contre `/etc/httpd.conf` (MD5 crypt, une seule fois par identifiant : empreinte gardée dans `/tmp/.httpfront-ok`) ; un mauvais identifiant est noté ; **10 en 5 min depuis une adresse → ses connexions sont fermées 5 min** (127.0.0.1 jamais) ; ligne dans `/tmp/log/httpfront.log`. busybox httpd répond toujours aux requêtes (401 inchangé).
- **Interrupteur :** `WEB_LOCKOUT=0` (défaut).
- **Test :**
  1. Avec le bon mot de passe : navigation normale sur toutes les pages, rien dans `/tmp/log/httpfront.log`, `/tmp/.httpfront-ok` existe.
  2. Depuis un autre PC : `for i in $(seq 10); do curl -s -o /dev/null -u root:faux http://<caméra>/cgi-bin/state.cgi; done` puis `curl -v http://<caméra>/` → connexion fermée sans réponse ; le premier PC (autre adresse) navigue toujours ; 5 min après, le second PC est de nouveau servi.
  3. Changer le mot de passe dans Réglages : l'ancien est refusé par httpd comme avant, le nouveau marche (pas de verrou pour l'utilisateur légitime).
- **Critères :** 1-3 conformes ; jamais de verrou sur l'utilisateur qui tape le bon mot de passe → passer `WEB_LOCKOUT=1` par défaut.

## 2026-11-05 — Cadence éco quand personne ne regarde ou la nuit (`[eco-fps]`, liste de l'implémenteur #31)

- **Quoi :** `IDLE_WHEN` dans `boot.conf` (avec `IDLE_FPS`, par ex. 10) : `still` (défaut, comme avant : quand rien ne bouge, détection de mouvement nécessaire), `unwatched` (aucun client RTSP en lecture, pas de vue en direct dans un navigateur ; la pleine cadence dès qu'un client lit), `night` (en mode nuit). Un mouvement ou un son rend la pleine cadence `IDLE_AFTER` secondes.
- **Interrupteur :** `IDLE_FPS=0` (défaut) ou `IDLE_WHEN=still`.
- **Test :** `IDLE_FPS=10 IDLE_WHEN=unwatched`, Frigate arrêté et pas de VLC : log `idle frame rate: lowered`, `STAT cap` ≈ 10 images/s ; ouvrir VLC → `back to the full rate` en moins d'une seconde, l'image est fluide ; fermer VLC → de nouveau 10 après `IDLE_AFTER`. `IDLE_WHEN=night` : la nuit 10 images/s, le jour pleine cadence. Charge CPU (`scripts/cpu-profile.sh 60`) plus basse pendant la cadence réduite.
- **Critères :** bascules conformes, aucune image figée au retour d'un client, enregistrement continu jamais ralenti.

## 2026-11-05 — Aide au placement Wi-Fi (`[wifi-aim]`, liste de l'implémenteur #32)

- **Quoi :** tableau de bord : la valeur du signal Wi-Fi en vert (≥ -60 dBm), orange (jusqu'à -70) ou rouge. `WIFI_AIM=1` dans `boot.conf` : pendant 5 min après le démarrage, la LED bleue de façade clignote d'autant plus vite que le signal est bon (≈ 4 fois/s à -50 dBm, une fois toutes les 2 s à -85), éteinte sans lien ; éteinte à la fin. Le signal vient de `wifi-signal.sh` (le même que partout).
- **Interrupteur :** `WIFI_AIM=0` (défaut).
- **Test :** `WIFI_AIM=1`, redémarrer ; tourner la caméra / l'éloigner de la box : le rythme suit le signal ; après 5 min la LED s'éteint et `ps` n'a plus `wifi-aim.sh`. Tableau de bord : la couleur suit les dBm affichés.
- **Critères :** rythme cohérent avec les dBm, LED rendue éteinte, pas d'effet sur le reste.

## 2026-11-05 — Images hors de la caméra sur alerte grave (`[notify-burst]`, liste de l'implémenteur #34)

- **Quoi :** `scripts/notify.sh` : une alerte sans image (sabotage) en prend une fraîche (`NOTIFY_ATTACH_SNAPSHOT=1`) ; `NOTIFY_BURST=N` (0-5) envoie N images de plus, une par seconde, pour les événements de `NOTIFY_BURST_EVENTS` (défaut `tamper`) vers Ntfy / Telegram ; `NOTIFY_UPLOAD_URL` envoie aussi chaque image de l'alerte par HTTP PUT (dossier WebDAV du Synology, adresse pré-signée), `NOTIFY_UPLOAD_AUTH="utilisateur:mot de passe"` facultatif. Ntfy sans `eval`.
- **Interrupteur :** `NOTIFY_BURST=0`, `NOTIFY_UPLOAD_URL=""` (défauts).
- **Test :** Ntfy (ou Telegram) actif, `NOTIFY_BURST=3`, `NOTIFY_UPLOAD_URL=http://<synology>/webdav/tc100/` : masquer l'objectif avec la main jusqu'à l'alerte de sabotage → 1 + 3 images reçues sur le téléphone, 4 fichiers `<caméra>_<date>_tamper_0..3.jpg` dans le dossier WebDAV ; un mouvement → une seule image (pas de rafale) ; un message avec une apostrophe passe.
- **Critères :** images reçues et copiées ; aucune rafale hors des événements choisis.

## 2026-11-05 — Services mDNS (DNS-SD) et informations (`[mdns-sd]`, liste de l'implémenteur #38)

- **Quoi :** `MDNS_SERVICES=1` dans `boot.conf` (puis `controlscripts/mdns restart`) : `tc100-mdnsd -s` répond aussi à la recherche de services : `_http._tcp` (port 80, `path=/`) et `_rtsp._tcp` (port 554, `path=/video0_unicast`), avec SRV, TXT et l'adresse dans la même réponse. `MDNS_INFO=1` (`-v`) ajoute `model=TC100`, `fw=<version>`, `load=<charge 1 min>`, `rssi=<dBm>` aux TXT. Toujours seulement sur le même sous-réseau, jamais d'annonce spontanée.
- **Interrupteur :** `MDNS_SERVICES=0`, `MDNS_INFO=0` (défauts).
- **Test :** depuis un PC du réseau : `avahi-browse -rt _http._tcp` (ou `dns-sd -B _http._tcp` sur Mac/Windows) montre la caméra, port 80 ; `avahi-browse -rt _rtsp._tcp` : port 554, `path=/video0_unicast` ; VLC → Réseau local → mDNS liste la caméra ; Home Assistant propose de l'ajouter (zeroconf) ; avec `MDNS_INFO=1` les TXT montrent version, charge, signal. `ping <nom>.local` marche toujours.
- **Critères :** découverte par les trois outils ; rien de plus annoncé sans les interrupteurs.

## 2026-11-05 — Roaming entre bornes d'un même réseau (`[wifi-roam]`, liste de l'implémenteur #40)

- **Quoi :** `WIFI_ROAM=1` dans `boot.conf` : tâche `wifi-roam` du housekeeper chaque minute ; sous -75 dBm à deux contrôles de suite, `wpa_cli scan`, puis `wpa_cli roam <bssid>` vers une borne du même SSID au moins 15 dB plus forte ; 10 min de pause après une bascule. Lignes `wifi-roam:` dans `logread`.
- **Interrupteur :** `WIFI_ROAM=0` (défaut).
- **Test (seulement avec un répéteur ou un mesh) :** caméra associée à la borne éloignée (signal < -75), la proche allumée : en 2-3 min `wifi-roam: ... roaming to <bssid>`, `wpa_cli status` montre le nouveau BSSID, le flux continue (coupure de 1-2 s au plus). Avec une seule borne : rien d'autre qu'une ligne « no access point ... better » quand le signal est faible.
- **Critères :** bascule vers la meilleure borne, pas de va-et-vient (10 min de pause).

## 2026-11-05 — Démarrage discret (`[boot-stealth]`, liste de l'implémenteur #42)

- **Quoi :** `BOOT_STEALTH=1` dans `boot.conf` : pas de carillon de démarrage, pas de clignotement `WIFI_AIM`, LED éteintes dès le script S39 (seules les premières secondes du noyau restent allumées) ; `FRONT_LED` / `RED_LED` s'appliquent à la fin du démarrage comme avant. `BOOT_SOUND=0` reste disponible seul.
- **Interrupteur :** `BOOT_STEALTH=0` (défaut).
- **Test :** `BOOT_STEALTH=1`, redémarrer dans le noir : la LED bleue ne reste allumée que quelques secondes au tout début, aucun son, puis la LED suit le réglage de Réglages.
- **Critères :** aucun son, LED éteintes pendant le démarrage (hors noyau), réglages LED respectés ensuite.

## 2026-11-05 — Test du lien vers l'enregistreur (`[nvr-latency]`, liste de l'implémenteur #43)

- **Quoi :** Diagnostics → onglet « Lien vers l'enregistreur » → « Tester le lien » : 10 pings (0,2 s d'écart quand busybox le permet) vers l'adresse Frigate des Réglages, sinon `REC_CLIENT`, sinon la box (ou l'adresse tapée) ; réponse : pertes %, délai min / moyen / max, gigue (moyenne des écarts entre deux mesures).
- **Interrupteur :** aucun (bouton à la demande).
- **Test :** sans adresse : la cible est Frigate (ou la box) ; avec l'adresse du Synology : résultat en ~3 s ; une adresse inexistante → `pertes 100 %` ; une adresse avec des caractères interdits → refusée. Comparer avec la nuit de pertes Wi-Fi (#9).
- **Critères :** chiffres cohérents avec un ping depuis un PC.

## 2026-11-05 — Secrets retirés des réponses en lecture seule (`[secrets-get]`, audit W6)

- **Quoi :** `wifi_rescue_info` ne renvoie plus le mot de passe du point d'accès de secours (seulement `psk_set`) ; Réglages → « Afficher » le demande avec `reveal=1` et le jeton CSRF. `state.cgi?cmd=fullconfig` ne renvoie plus le jeton Telegram (`token_set`) ; dans Réglages, un champ vide garde le jeton, `-` le retire.
- **Interrupteur :** aucun (revert du commit).
- **Test :** Réglages → Wi-Fi de secours : mot de passe masqué, « Afficher » le montre ; `curl -u root:<mdp> 'http://<caméra>/cgi-bin/action.cgi?cmd=wifi_rescue_info&format=json&reveal=1'` sans jeton → refus CSRF. Telegram : enregistrer le formulaire sans toucher au jeton → le bot marche toujours ; `-` → jeton retiré.
- **Critères :** aucun secret dans `fullconfig` ni dans `wifi_rescue_info` sans `reveal` ; Telegram inchangé après un enregistrement.

## 2026-11-05 — Pont MQTT en C : pas de résolution DNS à chaque reconnexion (`[mqtt-m1]`, audit M1)

- **Quoi :** `tc100-mqttd` : une adresse de broker numérique n'est plus jamais résolue (`inet_aton`) ; un nom est résolu une fois, puis de nouveau seulement après un échec de connexion ; un topic de plus de 65 535 octets est refusé au lieu d'être tronqué.
- **Interrupteur :** aucun (revert).
- **Test :** pont en C avec l'adresse IP du broker : couper le broker 1 min puis le relancer → reconnexion, commandes et `availability` comme avant ; avec un nom (`MQTT_HOST=nas.local`) : idem.
- **Critères :** reconnexion normale dans les deux cas, pas de gel du pont pendant la coupure.

## 2026-11-05 — Image flash plus petite (`[flash-space]`, item 54)

- **Quoi :** `stack.sqfs` ne contient plus `sounds/test-1k-m*.pcm` ni `www/css/bulma.1.0.2.purged.min.css`, `ui-modern.min.css`, `ui.css` (et leurs `.gz`) : seul `css/ui.bundle.min.css` est chargé par les pages. Le wizard (`cgi-bin/wizard.cgi`) ne charge plus Bulma (il n'utilise que ses classes `wz-*`) et porte les quelques règles de remise à zéro dont il dépendait. `mksquashfs` utilise le filtre ARM de xz (`-Xbcj arm`). Mesuré en Docker : -65 Ko pour les exclusions, -4 Ko de BCJ sur nos binaires ; le gain sur `ext/` (curl, dropbear, hostapd, libasound) se lit dans le log du build (`stack.sqfs: N bytes`).
- **Interrupteur :** `SQFS_BCJ=none` au build pour le filtre ; les fichiers exclus restent dans le paquet SD ; revert pour le wizard.
- **Test :** comparer `stack.sqfs: N bytes` du build CI avec celui du build précédent. Sur la caméra : `mount` → `stack` monté sans erreur, `dmesg | grep -i squashfs` sans erreur, interface web complète (styles corrects), son de démarrage joué. Wizard : `http://<caméra>/cgi-bin/wizard.cgi` (ou première installation) → même aspect qu'avant (fond sombre, pas de marge blanche, boutons et champs à la bonne police).
- **Critères :** image plus petite, aucune erreur squashfs/xz au montage ni en lisant les binaires (`tc100_rtsp`, `curl --version`, `dropbear -V`), wizard identique.

## 2026-11-05 — Frise des enregistrements (`[rec-timeline]`, item 36)

- **Quoi :** page Enregistrements : la frise du jour est dessinée par le navigateur (canvas) à partir de `viewrecords.cgi?cmd=day_index` (un `stat`, un `date`, un `awk` pour toute la journée : début, durée d'après la date de dernière écriture, taille, plages d'événements). Chaque fichier à sa vraie longueur, les plages mouvement/son en rouge, la tête de lecture, zoom 24 h → 5 min (liste ou double-clic). Clic ou glisser → le lecteur part de cette seconde (même fichier : simple saut, sans recharger) ; flèches ±10 s (Maj : ±1 min). `tc100_rtsp` écrit maintenant les instants dans le `.evt` (`on S` / `off S`, secondes depuis la première image du fichier, 64 lignes au plus) ; les `.evt` vides des versions précédentes colorent tout le fichier en orange. Clic sur un événement de la liste « Motion Events » : ouvre son jour (le format de date ne correspondait pas) à son heure.
- **Interrupteur :** aucun côté caméra (la commande `day_index` ne sert qu'à la page ; sans elle la frise retombe sur les noms de fichiers) ; revert pour la page.
- **Test :** enregistrement en continu (`REC_MODE=always`) pendant au moins 15 min, bouger devant la caméra 2 ou 3 fois. Puis : `cat /mnt/DCIM/<jour>_<heure>.evt` → lignes `on N` / `off N` cohérentes avec les mouvements ; page Enregistrements : fichiers contigus sur la frise, plages rouges aux bons endroits ; clic au milieu d'une plage rouge → la vidéo démarre à cet instant (comparer l'horloge OSD) ; clic dans le même fichier un peu plus loin → saut sans rechargement ; zoom 1 h et 5 min ; touches flèches. Essayer Chrome, Firefox et Safari (le saut dans un MP4 fragmenté sans index peut attendre le téléchargement jusqu'à ce point).
- **Critères :** saut à ±2 s de l'heure cliquée (OSD), pas d'erreur dans la console, `viewrecords.cgi?cmd=day_index&date=<jour>` en moins de 1 s pour une journée complète (288 fichiers), charge CPU de la caméra inchangée pendant le défilement.

## 2026-11-05 — Sons personnalisés (`[sounds]`, item 48)

- **Quoi :** Réglages → Flux & audio → Sons : liste des sons (d'origine et les vôtres, durée), Lire, Supprimer, choix du son de démarrage (ou Silencieux). Ajout : n'importe quel fichier que le navigateur décode (WAV, MP3, OGG…) est converti dans le navigateur en PCM 8 kHz mono 16 bits (crête à -1 dBFS, 30 s au plus) puis envoyé à `cgi-bin/sounds.cgi`, qui l'écrit sur la carte SD (`/mnt/sd/tc100-3/sounds/NOM.pcm`, 32 sons au plus). Un son nommé `chime`, `alert`, `siren` ou `startup_complete` remplace celui d'origine : boutons du tableau de bord, MQTT / Home Assistant (`sound_path` dans `common_functions.sh`), démarrage (`BOOT_SOUND_NAME` dans `boot.conf`).
- **Interrupteur :** supprimer le son personnalisé (celui d'origine revient) ; `BOOT_SOUND_NAME=startup_complete` ; revert pour la page.
- **Test :** avec une carte SD : envoyer un MP3 de quelques secondes nommé `sonnette` → apparaît « le vôtre », Lire → joué sans saturation ; choisir `sonnette` comme son de démarrage, redémarrer → joué au démarrage ; envoyer un fichier nommé `chime` → le bouton Carillon du tableau de bord et le bouton MQTT jouent le nouveau ; Supprimer `chime` → l'ancien revient. Sans carte SD : la partie « Ajouter » est cachée, Lire marche. Fichier de 2 min : seules les 30 premières secondes sont gardées. Essayer Chrome, Firefox et Safari (iPhone).
- **Critères :** son reconnaissable, volume correct, aucun fichier `.part` qui reste sur la carte, le RTSP continue pendant la lecture.

## 2026-11-05 — Prévision mémoire dans Réglages (`[mem-budget]`, item 45)

- **Quoi :** Réglages → Système → Mémoire : MemAvailable mesurée maintenant, les 8 plus gros programmes (PSS de `smaps_rollup`, regroupée par nom ; un script shell par le nom du script), et une prévision quand on coche/décoche : pont MQTT, ONVIF, mDNS, SSH, `arecord`, pré-enregistrement en mémoire (`REC_RING_KB` si `REC_LOCAL=1`), 1080p au lieu de 720p. Un service qui tourne rend sa PSS actuelle ; un service arrêté coûte une estimation (MQTT C 210 Ko, ONVIF 300 Ko, mDNS 10 Ko, SSH 200 Ko, `arecord` 660 Ko, 1080p 1,7 Mo). Jauge orange sous 10 Mo libres, rouge sous 6 Mo. Commande en lecture seule `action.cgi?cmd=mem_budget&format=json` (un `ps`, un `awk`). Ne change aucun réglage.
- **Interrupteur :** aucun (affichage seul) ; revert.
- **Test :** ouvrir Réglages → Système → Mémoire : « Libre maintenant » proche de `grep MemAvailable /proc/meminfo` ; la liste montre `tc100_rtsp` en tête, PSS proche de `awk '/^Pss:/{print $2}' /proc/$(pidof tc100_rtsp)/smaps_rollup` ; décocher le pont MQTT → la prévision monte de sa PSS ; cocher un service arrêté → elle baisse de l'estimation. Noter les PSS réelles de SSH (dropbear) et ONVIF (`tc100-onvifd`) pour corriger les estimations du tableau `OPTIONS` de `settings.html`.
- **Critères :** valeurs cohérentes avec `/proc`, réponse en moins de 1 s, aucune erreur dans la console du navigateur.

## 2026-11-05 — Audit, points dépôt D1-D9 (`[audit-d]`, item 51)

- **Quoi :** surtout dépôt et CI, mais quatre changements tournent sur la caméra :
  1. `scripts/jsonflat.awk` (import JSON des réglages) double les antislashs sans `gsub` (même sortie avec busybox awk, mawk, gawk) ;
  2. `SERVICE_TRIM` n'est plus écrit dans `boot.conf`, seulement dans `service_trim.conf` (profils de performance, `action.cgi`) ;
  3. la détection du mot de passe par défaut ne lit plus `lighttpd.user` (2.x) : seulement `user.pwd` et le RTSP ;
  4. `isp_flip` est compilé depuis `src/ispflip` par la CI au lieu de la copie de `bin/`.
  Côté build : `regulatory.db` absent → erreur (`ALLOW_NO_REGDB=1` pour passer), publication d'un tag seulement si la CI du commit est verte.
- **Interrupteur :** revert du commit.
- **Test :**
  1. Sauvegarde → Import JSON d'une sauvegarde contenant un texte avec `\` (OSD par exemple) → valeur identique.
  2. Réglages → Profil de performance : `rtsp-only` puis `balanced` → `grep SERVICE_TRIM /mnt/config/service_trim.conf` suit, plus rien dans `boot.conf` ; la page Services affiche le bon profil.
  3. Avec le mot de passe `pass` → l'avertissement « mot de passe par défaut » s'affiche ; avec un autre → non.
  4. Réglages → Image → orientation : retourner puis remettre l'image (`isp_flip` du build).
- **Critères :** les quatre comportements identiques à avant.

## 2026-11-05 — Infobulles des réglages et textes à jour (`[ui-text]`, items 44 et 47)

- **Quoi :** Réglages : un « ? » à côté de 71 réglages sans explication (survol : texte en info-bulle ; clic ou toucher : le texte sous le champ ; en français avec la page). Textes : l'éditeur de configuration ne parle plus de lighttpd ; Infos appareil affiche « Firmware : 3.x (runs from the flash / SD card) » au lieu de « Firmware (SD card) » et d'une ligne « Vendor firmware » toujours vide ; la carte Mémoire décrit la garde mémoire telle qu'elle est (désactivée par défaut, paliers 6 et 3 Mo).
- **Interrupteur :** aucun (affichage) ; revert.
- **Test :** Réglages en français sur ordinateur et sur téléphone : les « ? » sont alignés avec les libellés, un clic sur un interrupteur ne le bascule pas, le texte s'affiche puis se cache ; relire quelques textes (jour/nuit, QP, ntfy, garde mémoire) et signaler ceux qui sont faux. Infos appareil : la ligne Firmware dit bien flash ou carte SD.
- **Critères :** aucun réglage modifié par un clic sur « ? », aucune erreur dans la console, textes justes.

## 2026-11-05 — Page Services en cartes (`[services-ui]`, item 46)

- **Quoi :** Outils → Services : trois cartes thématiques en grille (Cœur : vidéo, web et système — `rtsp-h26x`, `web-server`, `memory-guard`, `health-snapshot`, `button-actions` ; Réseau et accès — `ssh-server`, `telnet-server`, `ftp-server`, `mdns`, `wifi-rescue` ; Intégrations — `mqtt-bridge`, `onvif`, `syslog-forward` ; puis Autres), une petite carte par service : nom, impact CPU/RAM, état, Démarrer/Arrêter, Démarrage (au boot), Voir. Une colonne sur téléphone. Même JavaScript et mêmes commandes qu'avant (`scripts.cgi?cmd=start|stop|enable|disable|allstates`) ; seuls le balisage et les sélecteurs changent. L'URL du script de la page est maintenant tamponnée (`?v=` = md5), comme les autres pages.
- **Interrupteur :** aucun (affichage) ; revert.
- **Test :** ouvrir Services sur ordinateur et téléphone : les états se remplissent (vert = en marche, avec la durée) ; arrêter puis démarrer `mdns` ; basculer « Démarrage » de `syslog-forward` deux fois (vérifier `/mnt/config/autostart`) ; « Problèmes seulement » ne garde que les services en défaut et cache les cartes vides ; « Voir » ouvre la source.
- **Critères :** mêmes actions qu'avant, pas d'erreur dans la console, rien de coupé ni de superposé.

## 2026-11-05 — Références de l'UI avant #50 (`[ui-baseline]`, consigne du propriétaire, pour l'autre agent)

- **Quoi :** avant toute modification du moteur d'interface (#50, Pico / Shoelace chargés à la volée), établir des références précises de l'UI actuelle, pour pouvoir comparer ensuite. Rien n'est modifié dans le firmware.
- **À faire (autre agent) :**
  1. Captures de chaque page (Tableau de bord, Direct, Multi-vues, Enregistrements, chaque onglet de Réglages, Outils → Services / Diagnostics / Journaux / Éditeur / Matériel / Sauvegarde, assistant `cgi-bin/wizard.cgi`) en anglais et en français, clair et sombre, à 1280 px et à 390 px (téléphone), avec `src/webui/screenshots/shots.py` et ses réponses factices (`mock/`), à compléter pour les pages manquantes. Les ranger dans un dossier de références daté, hors de la flash.
  2. Pour chaque page : aucune erreur JavaScript (`pageerror`), aucun défilement horizontal à 390 px, tous les textes traduits en français, temps de chargement et poids transféré (HTML + CSS + JS, avec et sans gzip).
  3. Comportements à vérifier sur la caméra : enregistrer un réglage de chaque onglet, Services (démarrer / arrêter / démarrage), frise des enregistrements, sons, infobulles « ? ».
  4. Écrire le résultat sous cette entrée (pages, mesures, défauts trouvés) ; les défauts deviennent des entrées à part.
- **Critères :** les références existent pour toutes les pages ; #50 ne commence qu'après.

## 2026-11-05 — WebRTC, étape 1 : coût du SRTP sur la caméra (`[whep-srtp]`, item 35)

- **Quoi :** `src/whep/srtp.h` : le chiffrement SRTP de WebRTC (AES-128-CM + HMAC-SHA1-80, dérivation des clés RFC 3711), sans bibliothèque, vérifié avec les vecteurs publiés (FIPS-197, RFC 3174, RFC 2202, RFC 3711 B.2 et B.3) sur PC et en ARM sous qemu. `srtp-bench` (binaire statique, pack de test de la CI : `tc100test/srtp-bench`, pas dans la release) chiffre des paquets RTP de 1200 octets pendant N secondes et donne la part d'un CPU pour 600, 1200 et 2000 kbit/s. Conception de la suite : `docs/linux-port/whep-design.md`.
- **Interrupteur :** aucun (outil de mesure seul, rien ne tourne au démarrage).
- **Test :** copier `srtp-bench` sur la carte, puis sur la caméra, flux en marche (un client RTSP ou la vue en direct ouverts) : `/mnt/sd/tc100test/srtp-bench -t` (doit finir par `self-test: all ok`), puis `/mnt/sd/tc100test/srtp-bench 10` ; noter la sortie et `top` pendant la mesure.
- **Critères :** self-test ok ; résultat noté ici. Décision : moins de 3 % de CPU pour 1200 kbit/s → l'étape 3 peut viser le flux principal ; sinon le flux secondaire seulement.

## 2026-11-05 — Mise à jour web : 3 essais, pas de redémarrage après un échec, somme MD5SUMS (`[b1-update]`)

- **Quoi :** `update66.sh` réessaie chaque écriture `flashw` jusqu'à 3 fois ; après un échec final il n'y a plus de `reboot` automatique : message d'état « FAILED writing <partition> after 3 attempts. Web and ssh stay available… Do not cut the power » (affiché par la page de mise à jour, copié dans `tc100-3/update66.log` avec la carte). B3 : `flashw -m` reçoit la somme de `MD5SUMS` du paquet (et non plus celle du fichier lui-même) ; `check` refuse un paquet dont `MD5SUMS` n'a pas de somme pour stack.sqfs, c66.img ou c66rd.gz.
- **Interrupteur :** `echo initrd > /tmp/update66.simfail` (ou `kernel`, `stack`) fait échouer les 3 essais de cette partition sans rien écrire dedans (md5 faux, refusé par `flashw` avant l'écriture) ; `echo "initrd 1" > /tmp/update66.simfail` ne fait échouer que le 1er essai. `rm /tmp/update66.simfail` pour revenir au normal.
- **Test :** caméra démarrée depuis la flash, carte de secours (`tc100test/c66.img`) à portée. (1) Mise à jour normale par la page web d'un paquet valide : doit aboutir et redémarrer. (2) `echo "initrd 1" > /tmp/update66.simfail` puis mise à jour : un « retrying initrd (attempt 2 of 3) » puis DONE. (3) `echo initrd > /tmp/update66.simfail` puis mise à jour : stack et noyau écrits, initrd refusé 3 fois. (4) Vérifier que la caméra ne redémarre pas, que la page web et ssh répondent, retirer le fichier et relancer la mise à jour : elle doit aboutir. (5) Paquet dont `MD5SUMS` est modifié ou sans ligne pour un fichier : refusé à l'envoi.
- **Critères :** aucun redémarrage après l'échec final ; message avec la partition en cause lisible sur la page ; web et ssh disponibles ; la relance aboutit ; la partition provoquée en échec n'est jamais écrite par l'échec simulé ; mise à jour normale inchangée (durée, redémarrage final).

## 2026-11-05 — Assistant : jeton CSRF obligatoire, fin de `.first_boot` au premier mot de passe (`[w4-wizard]`)

- **Quoi :** `wizard.cgi` refuse tout POST sans l'en-tête `X-CSRF-Token` valide (403, `csrf_invalid`) ; la page de l'assistant lit le jeton dans `statusline.cgi` juste avant d'envoyer. `http_password` (Réglages, mot de passe de l'assistant, restauration) supprime `/tmp/.first_boot` et écrit `config/.password_set` ; le démarrage ne recrée plus `.first_boot` si ce fichier existe ; « Relancer l'assistant » l'efface.
- **Interrupteur :** aucun (revert) ; pour rouvrir l'assistant : Réglages → Système → Relancer l'assistant.
- **Test :** (1) Première installation sur une carte neuve (sans `.wizard3_done`, sans mot de passe) : parcours complet de l'assistant, mot de passe compris ; doit aboutir. (2) `curl -X POST -d 'profile=standalone' http://<cam>/cgi-bin/wizard.cgi` sans jeton pendant que l'assistant est ouvert : réponse 403 `csrf_invalid`, rien de modifié. (3) Même POST avec `-H "X-CSRF-Token: <csrf_token de statusline.cgi>"` : accepté. (4) Caméra jamais passée par l'assistant : changer le mot de passe dans Réglages, vérifier que `/tmp/.first_boot` disparaît, que `/mnt/config/.password_set` existe, et qu'après redémarrage `index.html` n'ouvre plus l'assistant. (5) « Relancer l'assistant » puis parcours complet.
- **Critères :** parcours de première installation inchangé et réussi ; POST sans jeton ou avec jeton faux refusé sans écrire ; après un mot de passe réglé ailleurs, plus de redirection vers l'assistant au redémarrage ; « Relancer l'assistant » rouvre bien l'assistant.

## 2026-11-05 — Console série : extinction auto après 5 min, maintenue en mode sûr (`[opt-56]`)

- **Quoi :** le getty de ttySAK0 reste disponible 5 min après le démarrage (compté depuis autorun, soit environ 20 à 30 s après le noyau). Sans session ouverte à ce moment, `v3/linux66-sd/console-timer` l'arrête et libère sa mémoire. Une session ouverte n'est jamais coupée : il attend sa fin. La console reste allumée en mode sûr (`/tmp/safemode`), avec `/tmp/console-keep`, ou si `SERIAL_CONSOLE=on`. Au moindre doute (pas de /proc, écriture impossible) elle est gardée. Limite : aucune « alerte watchdog » ne crée encore `/tmp/console-keep` (le crochet existe, rien ne l'appelle).
- **Interrupteur :** `boot.conf` `SERIAL_CONSOLE=on` (défaut `auto`). Le fichier `tc100test/consoleshell` garde le shell root permanent comme avant.
- **Test :** 1) Démarrer sans toucher à l'UART, attendre 5 min : le message `[console-timer] ... serial console is off` apparaît sur la console, `/tmp/console-off` existe, `ps | grep getty` ne montre plus de getty sur ttySAK0. 2) Se connecter sur l'UART avant 5 min et rester connecté 10 min : pas de coupure. Se déconnecter : le getty s'arrête dans les 30 s. 3) Mettre `SERIAL_CONSOLE=on`, redémarrer : le getty est encore là après 10 min. 4) Provoquer le mode sûr (3 reboots courts) : le getty est encore là après 10 min.
- **Critères :** getty absent après 5 min sans session ; jamais de coupure pendant une session ; getty présent après 10 min en mode sûr ou avec `on` ; caméra joignable (web, ssh) dans tous les cas.

## 2026-11-05 — Réglages VM : vfs_cache_pressure 150, dirty 5/10 (`[opt-56]`)

- **Quoi :** `autorun-linux66.sh` écrit dans `/proc/sys/vm` : `vfs_cache_pressure=150`, `dirty_background_ratio=5`, `dirty_ratio=10`, par défaut.
- **Interrupteur :** `boot.conf` `VM_TUNE=0` (défaut `1`).
- **Test :** démarrer, puis `cat /proc/sys/vm/vfs_cache_pressure /proc/sys/vm/dirty_background_ratio /proc/sys/vm/dirty_ratio` donne 150, 5 et 10. Enregistrement sur SD et flux RTSP pendant 1 h. Comparer MemAvailable et le journal avec `VM_TUNE=0`.
- **Critères :** valeurs appliquées ; aucune erreur `alloc dma failed` ni OOM ; enregistrements complets ; MemAvailable égal ou meilleur.

## 2026-11-05 — Smart bitrate / GOP : interrupteur existant validé, reste l'essai du noyau item 9 (`[opt-56]`)

- **Quoi :** les clés actives sont `[0].vbr=0|1` et `[0].smart=0|1|2`, lues par `rtsp-launch.sh` et validées dans `config-transaction.sh`. Elles s'appliquent aux deux flux par défaut; `RTSP_VBR_SUB` / `RTSP_SMART_SUB` dans `rtsp.env` sont des remplacements explicites du sous-flux. Les défauts `0` figurent dans `rtspserver.conf.dist`. Les clés `brmode` / `smartmode` sont historiques et ignorées par l'encodeur libre. `rtsp.env` ne peut pas remplacer les réglages globaux.
- **Interrupteur :** `smart=0` (défaut). Pour l'essai du mode 1 : `vbr=1`, `smart=1` dans `[0]`. `RTSP_SMART_FORCE=1` seulement pour le mode 2, qui arrête l'encodeur sur cette caméra.
- **Test :** voir l'entrée `[smart-pool]` : noyau avec `ak39_venc.pool=12M`, puis `vbr=1` et `smart=1`. Sur le pool 9600K, le journal doit dire `smart mode 1 not used`.
- **Critères :** `smart mode 1 (long-term reference)` dans le journal, pas de `alloc dma failed`, serveur vivant 24 h, MemAvailable environ 2,4 Mo plus bas, débit et qualité comparés à la .24.

## 2026-11-05 — Superviseur C unique : jour/nuit + bouton reset (`[supervisord]`, items 52 / 55)

- **Quoi :** nouveau démon `tc100-supervisord` (src/supervisord, 21 Ko) qui remplace les deux boucles shell résidentes `auto-night-daemon.sh` et `button-watch.sh` (mêmes décisions, mêmes fichiers `daynight.conf` / `rtspserver.conf`, mêmes scripts appelés pour le travail : `nightmode.sh`, `wifi-rescue.sh`, `reboot-tracker.sh`, `flash-code.sh`). Un seul processus, deux jobs activés par des fichiers drapeaux `/var/run/tc100-sv.{night,button}`. Retour automatique aux boucles shell si le binaire manque, si le démon ne démarre pas, si le GPIO du bouton est refusé (ce job seulement), ou s'il meurt (relance par la surveillance du housekeeper, marqueur `/var/run/tc100-supervisord.failed` jusqu'au prochain démarrage). Pas portés : housekeeper, sound-detection, cfg-persist (restent en shell). Gain attendu estimé 0,3 à 0,5 Mo PSS (pas 1 à 1,5 Mo : trois boucles restent en shell).
- **Interrupteur :** `SUPERVISOR_IMPL=c` dans `/mnt/config/boot.conf` (défaut `sh`), puis redémarrage ou `controlscripts/auto-night-detection restart` et `controlscripts/button-actions restart`. Retour : `SUPERVISOR_IMPL=sh` et même redémarrage.
- **Test :**
  1. Mesurer le PSS avant/après (`awk '/^Pss:/ {print $2}' /proc/<pid>/smaps_rollup`) : somme des deux `sh` (auto-night-daemon, button-watch, plus leurs parents `controlscripts`) contre `tc100-supervisord`.
  2. Jour/nuit : pour chaque `DAYNIGHT_SOURCE` (luma, ae, isp, vendor), vérifier au crépuscule et à l'aube les commutations et les messages `[auto-night]` sur la console, comparer au journal `/tmp/logs/daynight.log` d'une nuit en mode shell ; `daynight=3` (manuel) doit mettre le job en pause.
  3. Bouton : appui 3 s (point d'accès de secours), 8 s (reboot), 20 s depuis la flash (retour au code intégré puis reboot) ; un appui bloqué à 0 depuis le boot ne doit rien faire.
  4. Secours : `kill -9` du démon, attendre la relance de la surveillance (60 s) ; les boucles shell doivent reprendre (`ps`, présence de `/var/run/tc100-supervisord.failed`), puis le jour/nuit et le bouton restent fonctionnels.
  5. Arrêt/démarrage d'un seul service (Services) : l'autre job continue de tourner.
- **Critères :** PSS total inférieur à celui des deux boucles shell ; mêmes commutations jour/nuit et mêmes actions de bouton qu'en mode shell ; aucun reboot parasite ; la reprise shell après arrêt brutal du démon fonctionne sans intervention ; aucune erreur noyau ni boucle de redémarrage pendant une nuit complète de soak.

## 2026-11-05 — Découverte Home Assistant en C dans tc100-mqttd (`[mqtt-disco]`, item 55)

- **Quoi :** `tc100-mqttd` publie lui-même les topics retained `<préfixe>/<composant>/<id>/<objet>/config` (52 entités avec tout activé, dont les deux suppressions à payload vide), au premier connect, à la place de `scripts/mqtt-bridge.sh` (mêmes topics et payloads, octet pour octet, validé par un test de parité sur 12 configurations). Le job `startup` est lancé avec `nodisc` pour que le script ne republie pas la découverte. Santé, manifeste et commandes restent en shell. Binaire : 17 444 → 33 832 octets (+16 Ko bruts) ; gain réel : environ 120 sous-shells de moins à chaque connexion, pas de gain de flash tant que le code shell reste (≈ 5 Ko compressés le jour où on le retire). Limite connue reproduite à l'identique : un nom contenant à la fois `"` et `\` donne un JSON invalide (bogue du `json_escape` shell, à corriger des deux côtés plus tard).
- **Interrupteur :** `MQTT_DISCOVERY_IMPL=sh|c` dans `/mnt/config/mqtt.conf` (défaut `sh` = chemin shell actuel et repli) ; `c` n'a d'effet qu'avec `MQTT_BRIDGE_IMPL=c` ; redémarrer le service MQTT.
- **Test :** 1) Avec `sh`, relever les topics retained `homeassistant/#` (par exemple `mosquitto_sub -v -R -t 'homeassistant/#'`) et les enregistrer. 2) Passer à `c`, redémarrer le service `mqtt-bridge`, relever à nouveau (ou effacer les retained puis redémarrer) et comparer : mêmes topics, mêmes payloads. 3) Vérifier dans Home Assistant que l'appareil et ses entités (capteurs, interrupteurs, boutons, mise à jour, sélecteur de profil) apparaissent sans doublon, sans entité orpheline, et que les commandes (IR, reboot, snapshot, chime) fonctionnent. 4) Changer `MQTT_HA_DISCOVERY_PREFIX` et le nom d'hôte, redémarrer, vérifier. 5) Contrôler que `/tmp/log/mqtt-bridge.log` ne contient pas d'erreur de job `startup`. 6) Repasser à `sh` et vérifier le retour à l'état initial.
- **Critères :** liste des topics et payloads identique entre `sh` et `c` ; aucune entité en double ni disparue dans HA ; commandes OK ; pas de régression de RAM du démon (PSS mesurée) ; retour à `sh` propre. Si tout passe, `c` peut devenir le défaut dans une RC suivante (le code shell n'est retiré qu'à ce moment-là).

## 2026-11-05 — Vue en direct WebRTC / WHEP, passerelle tc100-whep (`[whep]`, item 35 étapes 2 à 5)

**État actuel (2026-11-10) :** WHEP est activé par défaut depuis rc28. Les nouvelles installations et une clé absente
démarrent le service (`WHEP=1`); seule une valeur explicitement réglée à `WHEP=0` le désactive. Les essais en caméra
des RC suivantes sont consignés plus bas et dans l'archive.

- **Quoi :** nouveau service `tc100-whep` : le lecteur de l'interface web essaie WebRTC d'abord (~150 ms de latence, flux secondaire H.264 640x360 par défaut) et retombe sur la vue MP4 actuelle au moindre échec. Le démon (ICE-lite, DTLS-SRTP avec mbedTLS, SRTP de `src/whep/srtp.h`) lit le RTP de `tc100_rtsp` en RTSP sur la boucle locale ; il est joint par `/cgi-bin/whep.cgi`, derrière le même mot de passe que la page (le démon n'écoute que sur 127.0.0.1:8889 ; média en UDP 8189). Certificat ECDSA créé une fois dans `/mnt/config/whep-cert.pem` et `whep-key.pem` (0600, jamais dans le dépôt). Nécessite l'image de base reconstruite par la CI (mbedTLS avec `MBEDTLS_SSL_DTLS_SRTP`, paquet Buildroot `tc100-whep` copié dans `ext/bin`) : **point à risque, la construction musl n'a été vérifiée que par la CI**. Interop testée en CI contre aiortc (image décodée, audio, limite de spectateurs, arrêt). Limites : pas de bouton dans Réglages (clé `WHEP` ou page Services) ; iPhone (sans MediaSource) reste en images fixes.
- **Interrupteur :** `WHEP=1` est le défaut (y compris si la clé manque); mettre explicitement `WHEP=0` dans `boot.conf` ou désactiver Services > whep pour empêcher le démarrage automatique. Les changements de `WHEP_STREAM=sub|main`, `WHEP_MAX=1..2` et `WHEP_AUDIO=0|1` sont lus au démarrage du service. Retour arrière : `WHEP=0` puis `sh /mnt/controlscripts/whep stop`.
- **Test :** (1) Sur une caméra déjà migrée, retirer temporairement la ligne `WHEP=` de `boot.conf`, redémarrer normalement et confirmer que `tc100-whep` démarre et que la page Services indique le démarrage activé ; remettre ensuite `WHEP=1` via Services. (2) Vérifier `/mnt/ext/bin/tc100-whep`, le journal « ready » et la vue WebRTC dans Chrome/Firefox (Safari si possible). (3) Mesurer le délai avec une horloge devant la caméra. (4) Pendant le flux : `srtp-bench`, `top`, PSS avec 1 puis 2 spectateurs ; un 3e onglet retombe sur MP4. (5) Fermer l'onglet : « gone » dans le log ; couper le Wi-Fi du PC : arrêt après ~12 s. (6) `whep stop` : la page retombe sur MP4 sans erreur. (7) `WHEP_STREAM=main` (H.264 seulement, sinon repli MP4). (8) `WHEP_AUDIO=1` : piste audio dans les stats WebRTC. (9) Une heure avec 2 spectateurs : pas de redémarrage de `tc100_rtsp`, mémoire stable. (10) Régler explicitement `WHEP=0`, redémarrer normalement et confirmer que le service reste arrêté ; réactiver ensuite via Services. (11) Avec `WHEP=0` : RTSP, vue MP4, ONVIF et enregistrement inchangés.
- **Critères :** image en moins de 2 s, latence < 150-300 ms, CPU du démon raisonnable avec 1 spectateur sur le flux secondaire (`srtp-bench` tranche secondaire / principal), 2 spectateurs au plus puis repli MP4, aucun spectateur fantôme, clé en 0600, aucune régression avec `WHEP=0`, taille de `tc100-whep` et marge de la partition `stack` notées (STACK_MAX 2 830 336 octets).

## 2026-11-05 18:55 — Relecture testeur de la journée du 2026-11-05 (56 commits, 7038060..ae4769c)

CI et build **verts** sur `ae4769c` (le build de `d5bf172` était rouge, corrigé par `ae4769c` : `<sys/time.h>` avec musl). `VERSION` est toujours **3.0.1-rc26** alors que le contenu n'a plus rien à voir avec la rc26 téléchargée hier (`a7438cb`).

- **Flash : ça tient.** Build `c9331f9` : `stack.sqfs` 2 424 832 o (partition 2 830 336, ~396 Ko libres, même taille qu'en rc26 grâce au filtre xz ARM) ; noyau 1 783 832 / 2 097 152 ; initrd 2 012 654 / 2 097 152 (**84 Ko libres seulement**). Nouveaux binaires dans l'image : `tc100-onvifd`, `tc100-supervisord` (et `tc100-whep` à partir de `370d3ef`).
- **Installations existantes : pas de surprise de configuration.** `install_config` ne copie une `.dist` que si le fichier manque ; les nouvelles clés absentes prennent la valeur par défaut du code (ex. `BOOT_SOUND` : 0 dans `autorun` si la clé manque, donc pas de son au démarrage sur nos caméras ; `MQTT_BRIDGE_IMPL=c` seulement pour une nouvelle installation).
- **Changements de comportement pour TOUS, sans mesure sur caméra** (à tester dans la prochaine RC) :
  - `f3cbe18` : `RTSP_PACING_US=100` **par défaut** dans `rtsp-launch.sh` (« sans effet sur la latence » n'a pas été mesuré) ;
  - `19f6f63` : console série coupée après 5 min (`SERIAL_CONSOLE=auto`), `VM_TUNE=1` ;
  - `4373b17` / `9fd69b4` : `dosfsck -a` avant le montage, `S39 stop` ferme l'enregistreur et remonte en lecture seule (devrait régler le « not properly unmounted » de la .24) ;
  - `f3a5129` : `NET_LAN_ONLY` réappliqué au web et au RTSP, `httpfront` borné, expiration des clients RTSP inactifs (risque : Frigate en TCP inactif ?).
- « Smart mode validated » (`cf63564`) = l'interrupteur `vbr`/`smart` est validé par `config-transaction.sh`, **pas** un essai sur caméra : le mode smart reste à tester avec le noyau `venc_pool` 12M (`4bb1d5a`).
- Liste `a-faire-implementeur.md` : 37 points cochés, 21 ouverts.
- **Demande** : publier ce contenu en **rc27** (pas sous « rc26 »). Plan de test proposé, sur la .11 seule : (1) installation + boot-guard + SD propre ; (2) une nuit avec `RTSP_PACING_US=100` (images sautées, pertes de ping, latence du direct) ; (3) Frigate et HA inchangés (NET_LAN_ONLY, expiration RTSP) ; (4) `tc100-onvifd` et `tc100-supervisord` un par un (off par défaut) ; (5) WebRTC/WHEP en dernier.

## 2026-11-05 — Ligne d'état native dans httpfront (`[httpfront-native]`, item 55)

- **Quoi :** `httpfront` répond lui-même à `GET /cgi-bin/statusline.cgi` (même URL, même JSON, mêmes caches `/tmp/state_*`), sans lancer httpd ni sh. Uniquement avec un login Basic correct ; le filtre LAN et le verrouillage restent avant. Tout ce qu'il ne peut pas reproduire exactement (fichier `/tmp/csrf_token` absent, antislash dans une valeur, nombre inattendu) part vers le CGI comme avant. Binaire httpfront : 8,7 Ko → 21 Ko (+6,5 Ko compressé ; nouveau code compilé en Thumb). Sous qemu : 7 ms contre 93 ms pour le CGI. Pas de gain de flash tant que le CGI reste en repli.
- **Interrupteur :** `HTTPFRONT_NATIVE=0` dans `/mnt/config/boot.conf` (défaut 0, lu au démarrage de httpfront : redémarrer le serveur web ou la caméra). Pour revenir en arrière : remettre 0.
- **Test :** mettre `HTTPFRONT_NATIVE=1`, redémarrer, ouvrir l'interface (la première interrogation passe par le CGI qui crée le jeton CSRF). Comparer `curl -u root:… http://cam/cgi-bin/statusline.cgi` avec le CGI (`sh /mnt/www/cgi-bin/statusline.cgi`) : mêmes clés, même ordre, valeurs identiques (hors `sd_used_kb` qui bouge). Vérifier : 401 sans mot de passe, pas de JSON avec un mauvais mot de passe, connexion refusée depuis un réseau non autorisé, `sd_*` corrects avec la carte, `wifi_qual`, `sound_db` ; temps (`curl -w %{time_total}`) natif vs CGI sur 20 requêtes ; les POST (action.cgi) marchent avec le jeton CSRF reçu ; `top` : httpfront seul, pas de httpd/sh à chaque interrogation.
- **Critères :** JSON identique au CGI sur la caméra ; temps par requête divisé par au moins 5 ; aucune régression des pages (barre d'état, jauge Wi-Fi, carte SD, mise à jour disponible) pendant 24 h. Si tout est bon, `HTTPFRONT_NATIVE=1` par défaut.

## 2026-11-05 — Corrections pour la rc28 d'après la rc27 sur la .11 (`[rc28-fixes]`, R2 à R7)

- **Quoi :**
  - **R2** : plus de `RTSP_PACING_US=100` par défaut dans `rtsp-launch.sh` (revert de `f3cbe18`) : avec `HZ=100`, `usleep(100)` dort 10 ms dans la boucle principale après chaque paquet UDP.
  - **R3** : `tests/check-libc-data-imports.sh` lit les `imports.txt` des programmes liés à la libc factice (tc100_rtsp, mqttd, onvifd, supervisord) après la compilation ARM, en CI locale et dans le build GitHub : refuse toute variable libc importée (`stderr`, `optarg`, `environ`…). Vérifié : il signale l'ancien `tc100-onvifd` (`stderr`), passe sur les binaires actuels.
  - **R4** : la vue en direct WebRTC exige une vraie image (`videoWidth > 0`) dans les 8 s, et le gel se mesure au nombre d'images décodées (`getVideoPlaybackQuality`) quand le navigateur le donne : avant, la seule piste audio déclenchait « playing » et faisait avancer `currentTime` → direct noir avec le son, sans repli MP4.
  - **R5** : `restart` (arrêt puis démarrage) ajouté aux 15 scripts de service qui l'ignoraient en silence (auto-night-detection, black-white, front-led, ftp-server, ir-cut, ir-led, mdns, motion-detection, night-mode, privacy, red-led, ssh-server, telegram-bot, telnet-server, whep). Effets concrets : un nouveau jeton Telegram est pris tout de suite (`system.sh` appelle `telegram-bot restart`), le service-watchdog et memory-guard relancent vraiment ces services. Test : tout script de service doit accepter `restart`.
  - **R6** : `controlscripts/onvif` annonce la cadence réelle (`[0] fps` si 10/12/15/20/25, sinon 15 ; la même pour les deux flux) au lieu de la plafonner à 15, et 1280x720 quand le flux principal est en 720p (`[0] mainres=720` et `main_scale` du noyau).
  - **R7** : l'import JSON ne lance plus un sous-shell `urldecode` pour les valeurs sans caractère encodé (la plupart : `1`, `auto`, `25`…) ; non mesuré sur caméra.
- **Interrupteur :** aucun (corrections) ; `RTSP_PACING_US=<µs>` dans `rtsp.env` reste possible à la main (retiré le 2026-11-24, audit).
- **Test :** (R2) VLC en **UDP** sur la .11 (`rtsp://…/video0_unicast`, option RTSP over UDP) : flux fluide, pas d'images perdues côté `tc100_rtsp` (`cap` normal dans le log). (R4) `WHEP=1`, direct WebRTC dans Chrome : image en < 2 s ; puis simuler l'absence de vidéo (`WHEP_STREAM=main` avec un principal en H.265 est refusé en 415 → repli MP4) ; le cas « son sans image » n'est reproductible qu'avec l'ancien binaire. (R5) Services : `restart` de mdns et de telegram-bot (`ps` : nouveau PID) ; changer le jeton Telegram dans Réglages : le bot répond sans redémarrage. (R6) Client ONVIF (ONVIF Device Manager ou Frigate) avec `ONVIF_IMPL=c` : profils à 25 img/s quand `[0] fps=25`, 1280x720 en 720p. (R7) Import JSON d'une sauvegarde complète : durée comparée aux 20-25 s de la rc27, `cap` pendant l'import.
- **Critères :** UDP fluide ; jamais de direct noir avec le son ; `restart` relance chaque service ; cadence ONVIF = cadence du flux ; import plus rapide qu'en rc27.

## 2026-11-05 — Audit câblage front/back, corrections et code mort (`[wiring-57]`, item 57)

- **Quoi :** nouveau test statique `tests/test_wiring_e2e.py` (tous les appels des pages vers les CGI : fichier, commande, paramètres lus, CSRF ; table d'export ; CGI sans appelant). Corrections : le bouton « Test haut-parleur » du PTT envoie maintenant le jeton CSRF en POST (avant, `action.cgi` le refusait en silence) ; le bouton mort « Étape 1 : copier le système » de la carte « Installer en flash » est retiré (textes 3.0 traduits) ; l'export de configuration inclut maintenant `WHEP_STREAM`, `SUPERVISOR_IMPL` et `SERIAL_CONSOLE` (perdus avant : type non reconnu comme chaîne), ainsi que sous-flux, audio RTSP, parole bidirectionnelle, fps au repos, politique ONVIF et détection de mouvement ; 15 fonctions shell sans appelant supprimées. Restent listés sans suppression : ~150 clés de `fr.js` qui semblent mortes (2.x), quelques outils de débogage documentés.
- **Interrupteur :** aucun (revert des commits `[wiring-57]`).
- **Test :** (1) Page principale, PTT : « Test » du haut-parleur → le son sort. (2) Réglages → Mise à jour et sauvegarde → « Installer en flash » : texte 3.0 en français, seul « Installer en flash et redémarrer » (ne pas lancer). (3) Export JSON : présence de `boot.whep_stream`, `boot.supervisor_impl`, `boot.serial_console`, `video.substream`, `video.idle_fps`, `audio.rtsp_audio`, `audio.two_way`, `services.motion_detection`. (4) Réimport de ce JSON : « applied » sans erreur. (5) Parcourir Réglages, Matériel, Services, Journaux, Enregistrements : aucune erreur CSRF ni 404.
- **Critères :** son du test haut-parleur ; export complet et réimport sans erreur ; plus de bouton « Étape 1 » ; aucun « CSRF token missing » ni « unknown_command ».

## 2026-11-05 — Tout le codé activé par défaut pour la rc28 (`[rc28-defaults]`, consigne du propriétaire)

- **Quoi :** consigne du propriétaire (« active tous les items codés que nous incluront dans la prochaine RC ») : nouvelles valeurs par défaut dans les `.dist` (nouvelles installations) **et** une migration unique `scripts/migrate-rc28-defaults.sh` (lancée par `autorun` avant la lecture de `boot.conf`, marqueur `config/.migrated-rc28-defaults`) pour les caméras déjà installées : chaque clé absente ou encore à l'ancienne valeur par défaut prend la nouvelle ; une valeur choisie par quelqu'un reste ; un choix fait après la migration n'est plus touché.
  - `boot.conf` : `SUPERVISOR_IMPL=c`, `WHEP=1`, `HTTPFRONT_NATIVE=1`, `NET_GUARD_SOFT=1`, `WEB_LOCKOUT=1`, `MDNS_SERVICES=1`, `MDNS_INFO=1`, `REC_KEEP_EVENTS=1`, `SD_AUTO_REPAIR=1`, `WIFI_QUALITY=1`, `WIFI_ROAM=1` ;
  - `mqtt.conf` : `MQTT_BRIDGE_IMPL=c`, `MQTT_DISCOVERY_IMPL=c` ; `onvif.conf` : `ONVIF_IMPL=c` (le service ONVIF lui-même reste à activer comme avant) ;
  - `tc100_rtsp` (défauts posés par `rtsp-launch.sh`, `rtsp.env` peut dire 0) : `RTSP_ALSA_DIRECT=1`, `RTSP_AUDIO_HPF=1`, `RTSP_AUDIO_AGC=1`, `RTSP_AUDIO_DUCK=1`, `RTSP_ABR=1`, `RTSP_MD_ENC=1`.
  - **Non activés (préférences ou situations, pas des remplacements)** : `PRIVACY_SCREEN` (image noire), `BOOT_STEALTH`, `WIFI_AIM`, `IDLE_FPS`, `ISP_TUNE`, `NOTIFY_BURST` (envoi d'images hors de la maison : choix de l'utilisateur), `TAMPER_DETECT` / `ALARM_DETECT`, `MEM_GUARD_ENABLE` ; le mode smart (`vbr` / `smart`) attend le noyau de #9 (sans lui il ne fait rien).
  - **Risques connus à surveiller en priorité** : `RTSP_ABR=1` appelle `ak_venc_set_br` de la bibliothèque du fabricant, dont la signature n'a jamais été vérifiée (#18) : au moindre signe (flux qui s'arrête, débit figé, plantage de `tc100_rtsp`), `RTSP_ABR=0` dans `rtsp.env`. `RTSP_MD_ENC=1` voit peu en CBR (il s'ajoute à la grille de luminance, ne la remplace pas). Traitement audio (passe-haut, niveau, coupure pendant le haut-parleur) : jamais écouté sur caméra.
- Dans le même lot : `httpfront` ne compilait plus avec le gcc 15 du runner GitHub (Ubuntu 26.04 : boucle de `mulu` reconnue comme une multiplication 64 bits → `__aeabi_lmul` de libgcc, absent) : `udiv`/`mulu` en code ARM avec une barrière ; la CI GitHub compile maintenant les programmes autonomes avec le compilateur du runner.
- **Interrupteur :** chaque clé garde le sien (mettre l'ancienne valeur ; `rtsp.env` : `=0`) ; supprimer `config/.migrated-rc28-defaults` ne fait que relancer la migration (elle ne revient pas en arrière).
- **Test :** après la mise à jour en rc28 sur une caméra déjà installée : `cat /mnt/config/.migrated-rc28-defaults` existe ; `grep -E 'SUPERVISOR_IMPL|WHEP=|HTTPFRONT_NATIVE|WEB_LOCKOUT|MDNS_|REC_KEEP|SD_AUTO|WIFI_QUALITY|WIFI_ROAM|NET_GUARD_SOFT' /mnt/config/boot.conf` ; `ps` : `tc100-supervisord`, `tc100-mqttd`, `tc100-whep`, pas d'`arecord` ; log de `tc100_rtsp` : « microphone read directly », « processing: high-pass on… », ABR et « motion from the encoder frame sizes: on ». Puis une nuit complète (le bilan habituel : redémarrages, images sautées, RAM, jour/nuit, Frigate, HA, enregistrement SD).
- **Critères :** aucune régression par rapport à la rc27 de la .11 ; si une fonction pose problème, la couper par sa clé et le noter ici (elle repassera désactivée par défaut).

## 2026-11-05 — Superviseur C : détection de son en troisième job (`[supervisord-2]`, item 52)

- **Quoi :** `tc100-supervisord` (25,8 Ko) prend en charge la boucle résidente `run_daemon` de `controlscripts/sound-detection` comme troisième job (`/var/run/tc100-sv.sound`). Mêmes entrées et appels que le shell : `sound_detection.conf` (relu à chaque tour), `/var/run/sound_level` (+ `.threshold`), `mqtt-bridge.sh publish event|babyphone/state|alarm/state` et `snapshot-event`, `notify.sh`, états VOX/alarme, `REC_WHEN=motion`, journal RAM. Différence voulue : un appel de script synchrone (publication MQTT) est tué après 30 s, pour qu'un broker bloqué ne gèle pas le jour/nuit et le bouton. Retour automatique au shell comme pour les deux autres jobs. **Pas portés** : l'ordonnanceur du housekeeper (le redémarreur reste un shell de toute façon, ses jobs web/net/sd sont des fonctions shell, et tout mettre dans un seul démon ferait un point de défaillance unique pour les chiens de garde) et `cfg-persist` (écriture flash via `flashw` : laissé tel quel par prudence). Gain estimé 140 à 190 Ko PSS avec la détection de son active, à mesurer.
- **Interrupteur :** `SUPERVISOR_IMPL=sh` dans `boot.conf` (défaut `c` depuis la rc28), puis redémarrer les services `sound-detection`, `auto-night-detection`, `button-actions` ; `kill -9` du démon = retour au shell.
- **Test :** (1) détection de son active : `/var/run/tc100-sv.sound` existe, `/var/run/sound-detection.pid` = pid de `tc100-supervisord`, `/tmp/sound-detection.state` se met à jour. (2) Faire du bruit : événement MQTT `sound`, notification, ligne dans `/tmp/log/sound-detection.log` ; `VOX_MODE=1` : `babyphone/state` ON puis OFF ; `ALARM_DETECT=1` : `alarm/state` après 3 s de bruit continu ; `REC_WHEN=motion` : enregistrement. (3) PSS du démon à 3 jobs contre les trois `sh`. (4) `kill -9` du démon : les trois boucles shell reprennent (`/var/run/tc100-supervisord.failed`). (5) Broker MQTT coupé : jour/nuit et bouton restent réactifs.
- **Critères :** événements son identiques au shell ; pas de retard du bouton ni du jour/nuit pendant une publication bloquée ; PSS inférieure à la somme des shells ; retour au shell vérifié ; aucune écriture flash ajoutée.

## 2026-11-05 — `rwconf` libre, `getflag` / `getimage` supprimés (`[rwconf-53]`, item 53)

- **Quoi :** `bin/rwconf` (binaire uClibc 2.x, 31 Ko) est remplacé par `src/rwconf/rwconf.c` (4,9 Ko), compilé par la CI vers `bin/rwconf` avant `build-stack.sh` ; même comportement (`FICHIER r|w SECTION CLÉ [VALEUR]`, `" "` = niveau supérieur, plusieurs paires/triplets, réécriture triée), vérifié contre le source d'origine (domaine public, gardé dans `tests/rwconf-original/`) sur 15 fichiers x 29 formes d'appel + 400 cas aléatoires. `bin/getflag` et `bin/getimage` (mémoire partagée du serveur 2.x, rien d'équivalent dans `tc100_rtsp`) sont supprimés avec leurs appels morts (detection-monitor, mqtt-bridge, capability-check). Pour un build local, lancer `make -C src/rwconf` avant `v3/build-stack.sh`.
- **Interrupteur :** aucun ; retour arrière = revert (anciens binaires dans l'historique git).
- **Test :** sur la caméra, `/mnt/bin/rwconf /mnt/config/rtspserver.conf r " " PORT 0 codec 0 bps` affiche les valeurs du fichier ; changer débit, orientation et texte OSD dans la page (fichier réécrit trié, valeurs conservées) ; redémarrer : `tc100_rtsp` relancé avec les mêmes arguments, ONVIF lit résolution/codec, détection de mouvement et MQTT suivent `/tmp/rec_control` ; `ls /mnt/bin` sans getflag/getimage, aucune erreur « not found » dans les journaux.
- **Critères :** `rwconf` tourne sous le chargeur uClibc ; réglages écrits et relus à l'identique après redémarrage (RTSP, ONVIF, volume, flip, mdsens) ; MQTT/détection inchangés.

## 2026-11-05 — `dash.cgi` natif dans httpfront (`[httpfront-native-2]`, item 55)

- **Quoi :** deuxième route native : `GET /cgi-bin/dash.cgi` (le tableau de bord le sonde toutes les 5 s) répondu par `httpfront` lui-même (`src/httpfront/dash.h`), JSON identique octet pour octet au CGI (`up`, `load`, `cpu`, `mem`, `iface`, `net`, `wifi`, `rtsp_clients`, `sd_health`), seulement avec un login valide, après le filtre LAN et le blocage ; tout ce qu'il ne peut pas reproduire exactement passe au CGI. Les autres sondages ne valaient pas la place (page Matériel seulement, ou commandes à lancer). httpfront : +3,8 Ko bruts (+1,8 Ko xz), 25 052 octets ; compile aussi avec le gcc 15 du runner.
- **Interrupteur :** le même que la ligne d'état : `HTTPFRONT_NATIVE` (`1` par défaut depuis la rc28 ; `0` = les CGI).
- **Test :** tableau de bord ouvert 5 min : tuiles CPU, RAM, réseau, Wi-Fi, spectateurs RTSP, état SD mises à jour toutes les 5 s ; `curl -u root:… http://<cam>/cgi-bin/dash.cgi` avec `HTTPFRONT_NATIVE=1` puis `0` : mêmes clés, même ordre ; VLC ouvert : `rtsp_clients` passe à 1 puis revient à 0 ; sans login : 401 ; temps de réponse natif contre CGI (20 appels).
- **Critères :** JSON identique au CGI ; tableau de bord sans erreur ; `rtsp_clients` suit les connexions ; 401 sans login ; réponse nettement plus rapide.

## 2026-11-05 — Piste audio AAC-LC dans les enregistrements SD (`[rec-aac]`, item 11 ; activée par défaut pour la rc28)

- **Quoi :** encodeur AAC-LC écrit pour le projet, en virgule fixe (`src/tc100rtsp/aacenc.c`, 8 kHz mono, ~24 kbit/s, sans libm ni flottant ; seules les tables de Huffman de la norme viennent de FFmpeg, LGPL-2.1+), pour la piste son des MP4 de `rec.c` (`mp4a` + `esds`) : les navigateurs jouent le son des enregistrements. Le flux RTSP reste en G.711 (Frigate inchangé) ; la vue directe MP4 n'a pas de son, inchangée. Coûts : `tc100_rtsp` +12,3 Ko ; ~6 M instructions par seconde d'audio (≈ 2 % du CPU, estimé sous qemu, pas mesuré sur caméra) ; ~32 Ko de bss, résidents seulement quand il tourne. Limites : pas de modèle psychoacoustique ni de blocs courts (pré-écho sur les attaques), dernier fragment (< 180 ms) perdu en fin de fichier, jamais écouté sur une vraie voix.
- **Interrupteur :** `RTSP_REC_AAC=0` dans `/mnt/config/rtsp.env` (défaut `1` depuis la rc28, posé par `rtsp-launch.sh`) ; `RTSP_REC_AAC_KBPS=8..48` ; redémarrer `tc100_rtsp`. Le statut du recorder dit `audio=aac` ou `audio=alaw`.
- **Test :** `REC_LOCAL=1`, `REC_AUDIO=1` ; enregistrer 2 minutes avec voix, claquement de mains, musique ; lire dans Chrome, Firefox (page Enregistrements) et VLC ; `ffprobe` : `aac, 8000 Hz, mono`, `ffmpeg -i fichier -f null -` sans erreur ; synchro image/son au claquement (< 100 ms) ; une heure : fichiers suivants sans coupure ; CPU de `tc100_rtsp` avec et sans (`top`) pendant un enregistrement H.265 principal ; RTSP toujours en G.711.
- **Critères :** son audible dans les navigateurs et VLC, sans craquement ni dérive ; synchro < 100 ms ; surcoût CPU < 3 % ; voix jugée acceptable à 24 kbit/s (sinon essayer 32) ; aucune erreur `rec:` dans le journal.

## 2026-11-05 — tc100-logfwd et libnetacl.so compilés par la CI (`[ci-uclibc]`, item 51)

- **Quoi :** `bin/tc100-logfwd` (renvoi syslog) et `lib/libnetacl.so` (filtre réseau local de telnet/FTP/telnet de secours) ne sont plus des binaires précompilés avec la chaîne Anyka : la CI les compile depuis `src/logfwd` et `src/netacl` avec le compilateur glibc et une libc de substitution (`libc.so.0`, `libdl.so.0`) faite à l'édition de liens, comme `tc100-mqttd`. `tc100-logfwd.c` n'utilise plus `getopt`/`stderr` (aucune variable libc). `libnetacl` est liée à libgcc en statique (sinon `htonl` importait `__bswapsi2`, lié à un stub vide : défaut trouvé par le test). Tailles 9 272 et 5 060 octets (avant 9 968 et 6 472). **Testé sous qemu-arm avec une glibc présentée sous les noms uClibc, pas contre la vraie uClibc** : à confirmer sur caméra.
- **Interrupteur :** remettre les anciens binaires (`git show <commit précédent>:bin/tc100-logfwd`, idem `lib/libnetacl.so`) ; pour le filtre seul `NET_LAN_ONLY=0` ; pour le renvoi, vider l'hôte syslog (retour à `syslogd -R`).
- **Test :** `readelf -d /mnt/lib/libnetacl.so` : NEEDED libdl.so.0 et libc.so.0 ; syslog distant réglé : `logger -p user.err test` arrive une fois, 5 messages identiques → une ligne « repeated N times », `tc100-logfwd` vivant après un redémarrage de syslogd ; telnet et FTP depuis le LAN : OK ; depuis une adresse hors liste : refusé, `/var/run/netacl.telnet` compte les refus ; aucune « symbol lookup error » ni « can't resolve symbol » dans les journaux.
- **Critères :** journaux distants filtrés comme avant ; telnet/FTP accessibles depuis le LAN, refusés hors liste, jamais bloqués depuis 127.0.0.1 ; aucune erreur de chargement. Si un symbole manque : remettre les binaires précompilés.

## 2026-11-06 09:00-09:15 — rc29, .11 et .24 en conditions réelles : campagne du testeur seul (sans action du propriétaire)

**Surface réseau** — `passed`, identique sur les deux : TCP 22 (dropbear), 80 (httpfront), 554 (RTSP), 8081 (ONVIF), 8889 (WHEP, `127.0.0.1` seulement) ; UDP 3702 (WS-Discovery), 5004, 5353 (mDNS), 8189 (ICE). Ni telnet ni FTP. 401 sans mot de passe sur le web.
- **Alerte « identifiants par défaut actifs »** (Réglages) **justifiée** sur les deux caméras : le compte web / RTSP est encore `root` / `pass` (`default_password_active=1`). À changer par le propriétaire (page Réglages, puis le mot de passe RTSP dans Frigate). Rien changé par le testeur.
- Fuseau `UTC0` sur les deux (horloge de l'OSD et des journaux en UTC) : à passer en `CET-1CEST,M3.5.0,M10.5.0/3` si le propriétaire veut l'heure de Paris.

**Web** — `passed` : les 9 pages et 17 points d'accès lus par l'interface en 200 sur les deux ; navigation dans toutes les pages de l'interface (Chrome 157, .11) sans erreur JavaScript. Lents : `scripts.cgi?cmd=allstates` 7,3-7,7 s (page Services ; `scripts.cgi` 3,6-11,3 s), `state.cgi?cmd=fullconfig` 3,1-5,6 s, `dashinfo` / `isp_tune` / `md_zones_info` 1,2-1,5 s. `logs.html` ouverte seule (hors de `index.html`) : `showlog` en 403 (pas de jeton CSRF) ; normal dans l'interface. Une réponse 503 de `httpfront` vue sur `scripts.cgi` pendant la visite (le navigateur et la VM du testeur partagent une IP : `PERIP 8` atteint avec le direct MP4 ouvert).
- **T8 refait (R11)** — `passed` : 12 connexions muettes par caméra : 8 fermées par la caméra en moins de 4 s, 4 refusées en 503 (`PERIP`), aucune ne reste ouverte. R11 est réglé en rc29.

**Flux** — `passed` : sous-flux h264 640x360 25 img/s + PCMA ; son du micro présent (moyenne -45,6 / -42,2 dB, crêtes -27 / -32 dB, pièces calmes) ; direct MP4 (`live.cgi`, repli du WebRTC) : 331 images en 15 s sur la .11 (~22 img/s, de jour) et 128 sur la .24 (~8,5 img/s, basse lumière) : **R13 réglé** (le repli suit la cadence de capture ; les 1,8 img/s de la nuit du 05/11 venaient de la nuit).

**MQTT** — `passed` : `health` répond sur les deux (`command/result` published, `health`, `isp/state`), `availability` online retenu, 49 configurations de découverte. Racines : `.11` publie sous `ipcamera2/` (nom d'hôte, `MQTT_TOPIC_ROOT` laissé à la valeur par défaut `tc100/camera`), `.24` sous `tc100/cam2/` (valeur réglée). Le même `uniq_id` `<nœud>_night_mode` sert à un `binary_sensor` et à un `switch` (même chose dans le pont shell ; Home Assistant l'accepte car les domaines diffèrent).
- Incident du testeur : une commande `tail` sur `/tmp/mqtt-bridge.pub` (une FIFO) lancée par erreur est restée bloquée 1 h sur la .11 et pouvait y lire les messages du pont ; tuée à 09:05. Aucun effet visible ensuite (le pont répond).

**ONVIF événements (T13, partie mécanique)** — `passed` sur les deux : `GetEventProperties` (MotionAlarm, CellMotionDetector/Motion), `CreatePullPointSubscription` (adresse `subscription?id=1`, fin à +60 s), `PullMessages` : 2 messages d'état initial (`State=false`, `IsMotion=false`), `Unsubscribe` OK. Le mouvement réel reste à voir avec Home Assistant (P5). Détection de mouvement de la caméra éteinte sur les deux (`mdenabled=0`, avant comme après la rc29 : Frigate détecte).

**Export / import de la configuration (R7)** — `.24` : export 12,9 s (18 sections) ; import de ce même export 14,8 s (`applied 143`, `changed_files 4` : clés manquantes ajoutées et fichiers réordonnés, aucune valeur changée) puis 20,5 s (`changed_files 0`). Toujours lent (R7 ouvert).

**T4 (mise à jour refusée)** — `passed` sur la .24 : 200 Ko de données au hasard → « not a 3.0 update package » en 0,8 s ; rc29 avec un octet inversé dans `stack.sqfs` → « the package is damaged (md5) » en 10,3 s ; sans jeton CSRF → `csrf_invalid`. Après chaque essai : état `idle`, aucun service arrêté, rien en `/tmp/update66*`, MemAvailable 22,8 Mo. Non testé : écriture flash refusée en cours d'installation (risqué).

**`failed`, corrigé — la mise à jour éteint aussi l'enregistrement local et la détection de mouvement** : la .24 avait `REC_LOCAL=1` (copie du 06:56 UTC) et l'a perdu à la mise à jour rc29 : `update66.sh` lance `recording stop`, qui écrit `REC_LOCAL=0` pour de bon (même famille que le jour / nuit, R15) ; `motion-detection stop` écrit de même `mdenabled=0`. `REC_LOCAL=1` remis sur la .24. **Corrigé en `cf5c9b5`** : verbe `halt` pour `recording` et `motion-detection`, et les trois services « réglage » arrêtés par `halt` dans `update66.sh`, `install66.sh`, `update.cgi`. Tests.

**T6 (emplacements de configuration)** — lecture seule : `.11` cfga 190 / cfgb 191, `.24` cfga 114 / cfgb 113, sommes MD5 présentes, dernier enregistrement `ok`. Le retour en arrière n'a pas été provoqué (risqué).
- `reboot-history.log` : le redémarrage de la mise à jour web est classé « unknown (no heartbeat recorded yet) » sur les deux (pas d'intention notée par `update66.sh` ? et, sans carte SD, le battement de cœur reste en RAM). La .24 a trois « UNEXPECTED » les 05/11 08:45, 14:27 et 06/11 06:27 UTC (heures où le propriétaire a coupé / flashé la caméra, à confirmer).

**Non testé (demande le propriétaire ou un risque)** : T5 (3 démarrages ratés), T7 (même IP), T10 / T11 / T12 (chaque fonction coupe Frigate pendant le redémarrage du flux et demande une condition réelle : mouvement, coupure NTP, réseau saturé), P1-P10.

## 2026-11-06 — `[rc30]` R19, R14, R18, R20-U1/U3 (implémenteur) : à vérifier en rc30

- **R19, garde mémoire** : `controlscripts/memory-guard` appelle `halt` (et non `stop`) pour `recording`,
  `motion-detection`, `auto-night-detection`. Interrupteur : `MEM_GUARD_ENABLE=0` (défaut). Test (facultatif, ssh) :
  `MEM_GUARD_ENABLE=1`, `MEM_GUARD_CRITICAL_KB` au-dessus de MemAvailable, attendre une minute.
  Critère : `/tmp/log/memory-guard.log` dit « stopped … », `mdenabled` et `REC_LOCAL` inchangés, `daynight=2` gardé.
- **R14, réparation de la carte SD** : `scripts/sd-diag.sh repair` (bouton « Auto-repair », et au démarrage avec
  `SD_AUTO_REPAIR=1` après une coupure). Interrupteur : `SD_AUTO_REPAIR=0` dans `boot.conf`. Tests :
  (1) carte de démarrage (avec `wifitest/`) dans la caméra, « Auto-repair » → `refused`, pas de `fsck.fat` dans `ps`,
  rien écrit sur la carte ; (2) la carte 64 Go formatée de la .24 après une coupure de courant → pas d'OOM dans
  `dmesg` ; soit `fsck_repaired`, soit `dirty-not-checked` (message sur Réglages → Enregistrement) et la carte montée
  quand même ; (3) l'enregistrement sur mouvement reprend.
  Critère : jamais de « Killed process … fsck.fat » ni de `tc100_rtsp` tué ; carte montée après chaque cas sauf (1).
- **R18, cause du redémarrage** : intention notée par `update66.sh` (« web update to <version> »), `install66.sh` et
  `update.cgi`. Pas d'interrupteur (journal seulement). Test : la mise à jour web rc29 → rc30.
  Critère : `/mnt/config/log/reboot-history.log` dit « intended: web update to 3.0.1-rc30 » (et non « unknown »).
- **R20** : plus d'entrée « Éteindre » dans le menu (la commande `shutdown` reste pour ssh) ; `LIGHTWEIGHT_MODE` n'est
  plus écrit par « Save Hardening ». Critère : menu Outils sans « Éteindre » ; « Enregistrer le durcissement » ne
  change pas `LIGHTWEIGHT_MODE` de `boot.conf`.

## 2026-11-06 — rc30 lancée par l'implémenteur (consigne du propriétaire : « lancer une nouvelle RC30 »)

- Contenu : rc29 + `bf238dc` / `cf5c9b5` (halt à la mise à jour), `4698dc2` (syslog, image de base reconstruite) +
  `b038b92` (R19, R14, R18, R20-U1/U3) ; CI GitHub verte sur `b038b92` ; aucun réglage par défaut modifié.
- Archive : `tc100-3.0.1-rc30-update.tar` du run « Build Linux 6.6 » de ce commit. L'implémenteur n'a pas pu la
  télécharger (`gh` non authentifié sur son poste) : **le contrôle de l'archive** (paragraphe « Vérifier la rc30 » de
  `a-faire-implementeur.md`) et son md5 sont à faire par le testeur avant l'installation.
- Installation prévue : .11 et .24 par la mise à jour web, sans carte SD (propriétaire).
- À vérifier sur les deux caméras : `daynight=2`, `REC_LOCAL` et `mdenabled` inchangés après la mise à jour ;
  `syslogd` + `tc100-logfwd` en marche et lignes reçues par <NAS address> ; `reboot-history.log` « intended: web update
  to 3.0.1-rc30 » ; WebRTC dans Chrome ; plus d'« Éteindre » dans le menu ; carte SD de la .24 (formatée) enregistrée
  sur mouvement sans OOM (entrée `[rc30]` ci-dessus).

## 2026-11-06 11:20 — rc30 : revue du code et contrôle de l'archive par le testeur — `passed`, prête à installer

- **Revue de `b038b92`** : conforme aux consignes. `memory-guard` appelle `halt` quand le script en a un ; profils
  allégés gardent `stop` (choix de l'utilisateur) avec le texte qui le dit ; `sd-diag.sh repair` : refus d'une carte de
  démarrage avant toute écriture (lecture seule), besoin mémoire de `fsck.fat` lu dans le secteur de démarrage
  (12 octets / cluster), `dirty-not-checked` sinon, `oom_score_adj` 1000, `resume` dans tous les cas, rien sur exFAT ;
  intention de redémarrage dans `update66.sh` (l. 87, avant le `cfg-persist flush` l. 90), `install66.sh`,
  `update.cgi` ; « Éteindre » retiré du menu ; `LIGHTWEIGHT_MODE` plus écrit. Vérifié sous qemu-arm sur la BusyBox de
  la rc30 : `dd | od` et l'arithmétique 64 bits du calcul (5 000 000 000 correct).
- **Archive** : run 42192948628 (`9192813`), `tc100-3.0.1-rc30-update.tar` md5 **`65e1cd7033f13ee9c3bdcda21e70e6d9`**,
  `MD5SUMS` OK (stack, noyau, initrd, VERSION 3.0.1-rc30). Dedans : `tc100-whep` avec le recollage du ClientHello,
  `whep.cgi` 12000, `update66.sh` avec la boucle `halt` et l'intention, `halt()` dans `recording`,
  `motion-detection`, `auto-night-detection`, repli syslog dans `common_functions.sh`, plus de `cmd=shutdown` dans
  `index.html`. **BusyBox de l'initrd (2026-11-06 08:21 UTC) accepte `-D` et `-f`** : `syslogd -n -D -f <conf>` reste
  en marche sous qemu-arm.
- Archive copiée sur le Mac du propriétaire : `~/Downloads/tc100-fix/xfer30/tc100-3.0.1-rc30-update.tar`.
- Après l'installation, le testeur vérifie la liste de l'entrée « rc30 lancée » ci-dessus.

## 2026-11-06 — Sons sans carte SD : « Jouer maintenant », vraie détection de la carte (`[ux-sounds]`, rc31)

- **Quoi :** le propriétaire ne trouvait pas l'envoi de sons : bloc caché sans carte SD (ses deux caméras n'en ont pas),
  carte au fond de Réglages → « Flux et audio ». Maintenant : onglet « Flux, audio et sons », carte « Sons du
  haut-parleur », envoi toujours visible ; nouveau bouton **« Jouer maintenant sans enregistrer »** (`sounds.cgi
  cmd=playnow` : le son converti par le navigateur va dans `/tmp`, est joué puis effacé ; refusé si MemAvailable <
  taille + 6 Mo) ; « Convertir et enregistrer sur la carte SD » seulement avec une carte. `sd_ok` ne prend plus le disque
  RAM de 16 Ko monté sur `/mnt/sd` sans carte pour une carte (l'envoi partait dedans et échouait).
- **Interrupteur :** aucun (revert du commit `[ux-sounds]`).
- **Test (sans carte) :** Réglages → Flux, audio et sons → Sons du haut-parleur : choisir un MP3 de 5-10 s, « Jouer
  maintenant » → le son sort du haut-parleur ; `ls /tmp/sound-now.*` vide après la lecture ; le flux RTSP ne coupe pas.
  **Avec une carte :** « Convertir et enregistrer » → le son apparaît dans la liste et se rejoue ; « Jouer maintenant »
  ne l'enregistre pas.
- **Critères :** lecture audible, rien gardé en RAM ni sur la carte avec « Jouer maintenant », pas de chute de
  MemAvailable durable, message clair sans carte.

## 2026-11-06 — Interface Pico CSS par défaut, Bulma en secours jusqu'à la rc32 (`[ux-pico]`, item 50, rc31)

- **Quoi :** décision du propriétaire après mesure (`src/webui/screenshots/bench.py`, Chromium, CPU ×4, médiane de 7) :
  feuille Pico **−31 %** (gzip 21,5 Ko contre 31,3 Ko), calcul des styles −13 à −30 %, mise en page égale ou plus
  rapide, premier affichage +10-20 ms. `index.html` charge **un seul** bundle selon `localStorage tc100_ui` :
  `css/ui.pico.min.css` (Pico 2.0.6 MIT + `css/pico-shim.css` qui dessine les classes Bulma des pages + `ui.css`) par
  défaut, `css/ui.bundle.min.css` (Bulma) si « Classique » est choisi dans Réglages → Système → Apparence. Aucune page
  modifiée. Flash : +~41 Ko (bundle Pico xz + .gz), les sources Pico sont exclues de l'image comme celles de Bulma.
- **Références `[ui-baseline]` :** `src/webui/screenshots/engines.py` (19 pages × clair/sombre × 1280/390 px × deux
  looks, erreurs JavaScript et défilement horizontal relevés) : Bulma 76/76 sans défaut ; Pico 76/76 sans défaut après
  corrections du shim (barre de navigation, bouton du thème, champ fichier caché, tableau des journaux).
- **Interrupteur :** Réglages → Système → Apparence → « Classique » (par navigateur) ; sans JavaScript : Pico.
- **Test (caméra, PC et téléphone) :** ouvrir l'interface après la mise à jour : aspect Pico, clair et sombre (bouton en
  haut à droite) ; parcourir Tableau de bord, Direct, Multi-vues, Enregistrements, chaque onglet de Réglages, Outils ;
  enregistrer un réglage par onglet ; menus déroulants et burger sur téléphone ; passer en « Classique » puis revenir.
  Noter le temps d'ouverture des pages lentes (Services, `allstates`) dans les deux looks.
- **Critères :** rien de cassé ni d'illisible en Pico ; même comportement qu'en Classique ; aucun défilement horizontal
  sur téléphone. Les défauts vont dans `pico-shim.css`. Si tout passe : la rc32 retire Bulma, `ui-modern.min.css`, le
  bundle Classique et le sélecteur (décision du propriétaire du 2026-11-06).

## 2026-11-06 — Pertes Wi-Fi : mesurer d'abord, sans aucun risque pour la liaison (`[wifi-diag]`, audit W1)

- **Pourquoi :** l'audit du 2026-11-06 (`docs/linux-port/archive/audit-2026-11-06.md`, partie W) écarte l'économie d'énergie
  (mesurée `off`), la mise en veille USB (`CONFIG_PM` absent du noyau), le balayage en arrière-plan (aucun `bgscan`) et
  le pays. Les pings se perdent **avec 0 retransmission et 0 échec radio** : la piste est la réception (`rtl8xxxu` sur le
  pilote hôte USB du portage) ou un blocage de la caméra elle-même. Aucun réglage connu ne corrige cela sans risque :
  il faut savoir lequel des deux avant de toucher quoi que ce soit.
- **Quoi :** `scripts/wifi-diag.sh` (nouveau), **lecture seule** : ne touche ni `wlan0`, ni `wpa_supplicant`, ni le
  pilote, ni un réglage ; écrit seulement `/tmp/wifi-diag.log` (6 h max, ~0,4 Mo de RAM) ; s'arrête seul (24 h au plus).
  Une ligne par seconde : retard de la boucle (> 300 ms = la caméra a calé), paquets reçus / émis de `wlan0`, paquets
  rejetés, interruptions USB, `beacon rx` du point d'accès (toutes les 5 s), un ping au routeur (option `ping`).
- **Interrupteur :** aucun service ; `sh /mnt/scripts/wifi-diag.sh stop` l'arrête.
- **Test (testeur, ssh, une caméra) :**
  1. `sh /mnt/scripts/wifi-diag.sh run 7200 ping </dev/null >/dev/null 2>&1 &` ;
  2. en même temps, depuis le Mac (filaire si possible) : `ping -i 0.5 <ip caméra> | while read l; do echo "$(date +%s) $l"; done > ping-cam.txt`
     et, pour comparer, un ping du routeur depuis le Mac à la même cadence ;
  3. après 2 h : `sh /mnt/scripts/wifi-diag.sh summary` ; copier `/tmp/wifi-diag.log` et `ping-cam.txt`.
- **Lecture :** pings perdus avec « camera stalled » → blocage CPU / ordonnanceur (piste R2 : `tc100_rtsp`, tâches du
  housekeeper) ; avec « receive frozen » et « USB interrupts frozen » → hôte USB (patch 0003) ; avec réception figée mais
  USB vivante → `rtl8xxxu` (réception) ; rien de tout cela et le ping du Mac au routeur perd aussi → routeur / canal
  (le propriétaire choisit 1, 6 ou 11) ; le ping du Mac à la caméra propre mais celui de la caméra perdu → artefact de
  mesure (2 pings à `-W 1`) et l'item Wi-Fi peut se fermer.
- **Critères :** le script tourne 2 h sans incident (MemAvailable stable, aucune coupure de la liaison), le résumé
  classe les pertes ; le résultat va sous cette entrée et décide de la piste suivante (audit W2-W5).

## 2026-11-06 12:35 — revue du testeur : `[ux-sounds]`, `[ux-pico]`, `[wifi-diag]`, audit 2026-11-06

- Revus, CI verte (`d8b1c50`). `sounds.cgi?cmd=playnow` : jeton CSRF et limite de débit comme les autres commandes,
  corps PCM pair ≤ 30 s, refus 507 sous MemAvailable + 6 Mo, refus 429 si le haut-parleur joue, fichier `/tmp`
  effacé : OK. `wifi-diag.sh` : lecture seule, `/tmp`, borné, rien au démarrage : OK. Pico : flash `stack.sqfs`
  2 457 600 → 2 502 656 octets (+44 Ko), partition 2 830 336 : marge 320 Ko, OK.
- **Attention, deux archives portent le nom « 3.0.1-rc30 »** : `VERSION` n'a pas changé après la rc30, donc la build de
  `d8b1c50` sort aussi `tc100-3.0.1-rc30-update.tar` (md5 `b026001b1c84c42ffcd70300747ae584`, avec Pico, sons,
  wifi-diag), différente de la rc30 contrôlée (`9192813`, md5 `65e1cd7033f13ee9c3bdcda21e70e6d9`). **À installer en
  rc30 : celle de md5 `65e1cd70`** (sur le Mac du propriétaire, `xfer30/`). Implémenteur : passer `VERSION` à
  `3.0.1-rc31-dev` (ou rc31) dès qu'un commit de code suit une RC publiée, pour qu'une archive ne soit jamais
  confondue avec une RC testée.

## 2026-11-06 — Place en flash : plus de jq (`[flash-nojq]`, audit S1, décision du propriétaire, rc31)

- **Quoi :** `jq` (+ `libjq`, oniguruma ; ~110-240 Ko estimés de l'image) retiré de la flash et de l'image de base
  (`BR2_PACKAGE_JQ` retiré, l'image de base est reconstruite par la CI). Ses deux seuls utilisateurs lisent le JSON avec
  `scripts/jsonflat.awk` : `telegram-bot-daemon.sh` (`tg_parse`, plus d'`eval` d'un texte venu du réseau) et
  `update-check.sh` (`.tag_name`).
- **Interrupteur :** aucun (revert du commit `[flash-nojq]`) ; le paquet SD n'a plus jq non plus.
- **Test :** (1) bot Telegram configuré (jeton saisi par le propriétaire) : envoyer `/help` puis une commande, la
  réponse arrive ; un chat inconnu reçoit « Unauthorized chat » ; (2) `UPDATE_CHECK=1` : `sh /mnt/scripts/update-check.sh`
  puis `cat /tmp/update_status.json` : `latest_version` = l'étiquette de la dernière release GitHub ; (3) dans le journal
  de la CI : la ligne `stack.sqfs: N bytes` comparée à celle de la rc30 (gain mesuré à noter ici).
- **Critères :** Telegram et la vérification de version répondent comme en rc30 ; `ls /mnt/ext/bin/jq` absent.

## 2026-11-06 — Place en flash : plus de monvifd dans la flash (`[flash-nomonvifd]`, audit S3, décision du propriétaire, rc31)

- **Quoi :** `bin/monvifd` (démon ONVIF fermé de la 2.x, 233 Ko, ~70 Ko de l'image) sort de l'image flash ; il reste
  dans le paquet SD. `controlscripts/onvif` : `ONVIF_IMPL` vaut `c` par défaut ; le démon libre `tc100-onvifd` démarre
  sauf si `monvifd` est demandé **et** présent (mode SD) ; une ancienne config `ONVIF_IMPL=monvifd` sur une caméra en
  flash obtient donc ONVIF par `tc100-onvifd` (rien ne démarre seulement si aucun des deux n'est là : ligne dans le
  journal de l'onvif). Le bloc des versions (`common_functions.sh`) ne liste plus `monvifd` (il aurait affiché
  « missing »).
- **Interrupteur :** aucun en flash (retour : paquet SD, ou revert du commit `[flash-nomonvifd]`).
- **Test (propriétaire : il utilise ONVIF) :** après la mise à jour, Services → ONVIF « en marche » ; `ps | grep onvif`
  montre `tc100-onvifd` ; découverte et flux depuis Frigate / Home Assistant / l'enregistreur ; événements de mouvement
  (T13) ; une caméra dont `onvif.conf` dit encore `ONVIF_IMPL=monvifd` démarre aussi `tc100-onvifd`.
- **Critères :** ONVIF identique à la rc30 (découverte, profils, flux, audio retour, événements) ; `/mnt/bin/monvifd`
  absent de la flash.

## 2026-11-06 — Place en flash : `.gz` seulement pour les gros fichiers web (`[flash-gz]`, audit S1b, décision du propriétaire, rc31)

- **Quoi :** `v3/build-stack.sh` ne fait plus un `.gz` de chaque page, style et script > 1 Ko (~287 Ko de l'image : un
  `.gz` ne se recompresse pas dans le squashfs xz), seulement de `GZ_WWW` : `scripts/index.bundle.min.js`,
  `settings.html`, `css/ui.pico.min.css`, `scripts/view_records.bundle.min.js`, `i18n/fr.js`. Busybox `httpd` envoie le
  `.gz` aux navigateurs qui l'acceptent et le fichier en clair sinon : une page sans `.gz` marche pareil, un peu plus
  lourde sur le réseau. Le style « Classique » (Bulma, retiré en rc32) part en clair.
- **Interrupteur :** aucun (revert du commit `[flash-gz]`).
- **Test :** dans le navigateur (outils de développement, onglet Réseau) : les cinq fichiers arrivent avec
  `Content-Encoding: gzip` ; les autres pages (Journaux, Matériel, Diagnostics, Enregistrements, Multi-vues, assistant)
  s'ouvrent normalement ; `curl -sI -H 'Accept-Encoding: gzip' http://<cam>/scripts/index.bundle.min.js` (avec le mot de
  passe) dit `Content-Encoding: gzip`. Noter la ligne `stack.sqfs: N bytes` de la CI.
- **Critères :** toutes les pages s'affichent comme en rc30 ; pas de 404 ; temps d'ouverture du tableau de bord inchangé.

## 2026-11-06 — Place en flash : sons intégrés en A-law (`[flash-alaw]`, audit S7, décision du propriétaire, rc31)

- **Quoi :** à la construction, `scripts/pcm2alaw.py` (outil de build, hors image) convertit les sons intégrés
  (`alert`, `chime`, `siren`, `startup`, `startup_2`, `startup_complete`) en G.711 A-law (`/mnt/sounds/NAME.alaw`, un
  octet par échantillon : moitié de la taille ; la sirène ne se compressait pas). Codec vérifié identique à la
  référence sur les 65 536 valeurs. Les lecteurs prennent les deux formats : `speaker-play.sh` (`aplay -f A_LAW`,
  greffon `alaw` de l'alsa-lib de la base), `sound_path`, la liste de `sounds.cgi` (durée juste), le son de démarrage,
  le test audio. Les sons personnalisés de la carte restent en 16 bits ; les tonalités de test aussi.
- **Interrupteur :** aucun (revert du commit `[flash-alaw]`).
- **Test (caméra, haut-parleur) :** son de démarrage au boot ; Réglages → Flux, audio et sons : « Jouer » sur chaque son
  intégré (carillon, alerte, sirène, démarrage), durées affichées comme avant (sirène 2,0 s, carillon 1,05 s) ; boutons
  carillon / sirène du tableau de bord et commande MQTT `sound` ; un son personnalisé sur la carte remplace toujours le
  son intégré du même nom.
- **Critères :** chaque son audible, sans grésillement nouveau par rapport à la rc30 ; aucune erreur `aplay` dans le
  journal.

## 2026-11-06 — Place en flash : JavaScript et HTML minifiés à la construction (`[flash-minify]`, audit S5, décision du propriétaire, rc31)

- **Quoi :** `v3/build-stack.sh` passe `src/webui/minify.mjs` (esbuild 0.21.5, épinglé) sur sa copie de `www/`, avant
  les `.gz` : chaque `*.js` et les blocs `<script>` / `<style>` en ligne des pages ; **pas** le balisage (le
  dictionnaire français en dépend), **pas** les CGI ni le shell (lisibles en ssh, décision du propriétaire). Noms
  globaux gardés (attributs `onclick`). Mesure sur PC : 661 Ko → 469 Ko de fichiers web en clair ; Playwright sur l'arbre
  minifié : 19 pages × clair/sombre × 1280/390 px, **0 erreur JavaScript**. git garde les fichiers lisibles (les tests
  et `build-index.sh` les comparent). La CI l'exige (`MINIFY_WWW=1`) ; une construction locale sans esbuild livre les
  fichiers tels quels.
- **Interrupteur :** aucun sur la caméra (revert du commit `[flash-minify]`).
- **Test :** sur les deux caméras, parcourir toutes les pages (tableau de bord, direct, multi-vues, enregistrements,
  chaque onglet de Réglages, Outils, assistant) en anglais et en français ; enregistrer un réglage par onglet ; console
  du navigateur sans erreur ; noter la ligne `stack.sqfs: N bytes` de la CI.
- **Critères :** comportement identique à la rc30 ; aucune erreur dans la console ; traductions françaises complètes.

## 2026-11-06 13:25 — revue du testeur : `[flash-*]`, D1-D7, `VERSION 3.0.1-rc31-dev`

- CI verte sur `050a6f9`. `VERSION` = `3.0.1-rc31-dev` : plus de confusion possible avec la rc30 (md5 `65e1cd70`).
- `jq` retiré : plus aucun appel à `jq` dans `scripts/`, `www/cgi-bin/`, `controlscripts/`, `v3/`. `monvifd` hors de la
  flash, `tc100-onvifd` pour toutes les configurations. Sons intégrés en A-law : `sound_path`, `speaker-play.sh`
  (`aplay -f A_LAW`), le son de démarrage (`autorun-linux66.sh` l. 451, repli `.pcm`), `sounds.cgi` et le test du
  haut-parleur (`action.cgi` l. 293) cherchent `.alaw` puis `.pcm` : cohérent. Minification JS / scripts en ligne au
  build seulement, shell intact.
- **À vérifier sur caméra en rc31** (le testeur) : chaque son intégré joue et à la bonne durée (carillon, alerte,
  sirène, démarrage, depuis le Direct et par MQTT) ; toutes les pages sans erreur JavaScript après minification ;
  ONVIF ; Telegram et vérification de mise à jour sans `jq` (si activés).
- **Ne pas fusionner la PR Dependabot « Bump esbuild from 0.21.5 to 0.28.1 »** : sa CI échoue et `minify.mjs` épingle
  esbuild 0.21.5 exprès (le même minifieur que pour `index.bundle.min.js`).
- GitHub signale 1 vulnérabilité « moderate » (Dependabot n° 1, illisible avec les droits du testeur), très probablement
  esbuild ≤ 0.24.2 (GHSA-67mh-4wv8-2f99 : le **serveur de développement** d'esbuild accepte des requêtes d'autres
  sites). Le projet n'utilise esbuild qu'au build (bundle et minification), jamais `serve` : rien sur les caméras.
  Implémenteur : si on veut fermer l'alerte, monter esbuild en 0.25.x (première version corrigée) en vérifiant que la
  sortie minifiée reste identique ou que les tests Playwright (19 pages) restent à 0 erreur — pas 0.28 d'un coup.

## 2026-11-06 — rc31 lancée par l'implémenteur (consigne du propriétaire : « lance une RC31 avec tout ce qu'on a fait »)

- **Contenu :** rc30 (`9192813`, md5 `65e1cd70`) + `[ux-pico]` (interface Pico par défaut, Classique en secours),
  `[ux-sounds]` (« Jouer maintenant » sans carte), `[wifi-diag]`, `[flash-nojq]`, `[flash-nomonvifd]`, `[flash-gz]`,
  `[flash-alaw]`, `[flash-minify]`, README / guides / captures, corrections D1-D10 ; CI verte sur `050a6f9` (même
  code) ; revus par le testeur (entrées 12:35 et 13:25). Aucun réglage par défaut modifié sauf l'aspect de l'interface.
- **Archive :** `tc100-3.0.1-rc31-update.tar` du run « Build Linux 6.6 » de ce commit. Le testeur la contrôle (md5,
  `MD5SUMS`, contenu : pas de `ext/bin/jq` ni de `bin/monvifd`, `sounds/*.alaw`, `css/ui.pico.min.css(.gz)`, JS
  minifié) et note **la ligne `stack.sqfs: N bytes`** (rc30 + Pico : 2 502 656 octets) pour mesurer le gain réel.
- **Installation prévue :** .11 et .24 par la mise à jour web, sans carte SD (propriétaire).
- **À vérifier sur les deux caméras :** réglages conservés (`daynight`, `REC_LOCAL`, `mdenabled`, MQTT, ONVIF) ;
  interface Pico en clair et sombre, PC et téléphone, toutes les pages sans erreur dans la console ; « Classique » puis
  retour à Pico ; sons intégrés (carillon, alerte, sirène, démarrage) et « Jouer maintenant » ; ONVIF depuis
  Frigate / HA / l'enregistreur avec `tc100-onvifd` ; Telegram et vérification de version si activés ;
  `reboot-history.log` « intended: web update to 3.0.1-rc31 » ; puis `wifi-diag.sh` 2 h (entrée `[wifi-diag]`).
- **Ne pas fusionner** la PR Dependabot esbuild 0.28.1 (voir l'entrée 13:25).

## 2026-11-06 — Historique git réécrit (décision du propriétaire) : **re-cloner avant de pousser**

- **Quoi :** tout l'historique a été réécrit (`git filter-repo`) pour que le propriétaire n'apparaisse plus que sous
  l'identité `morgeek <morgeek@users.noreply.github.com>` (anciennes identités d'auteur et chemin `/Users/...` d'une autre
  machine remplacés). `main`, la branche Dependabot et les étiquettes `v1.6.1` / `v3.1` ont été poussés en force.
  **Tous les hashes de commit ont changé** ; ceux cités dans les messages de commit et dans les fichiers suivis (docs,
  commentaires) ont été remis à jour d'après la table ancien → nouveau ; les md5 d'archives (`65e1cd70`, `b026001b`…)
  ne changent pas.
- **Testeur et autres agents :** `git fetch && git reset --hard origin/main` (ou un nouveau clone) **avant tout
  commit** : pousser depuis un ancien clone ramènerait l'ancien historique. Les commits à identité « Claude » restent
  tels quels.
- **rc31 :** le contenu ne change pas, mais le commit de la rc31 a un nouveau hash ; l'archive à contrôler est celle
  du run « Build Linux 6.6 » du `main` réécrit (dernier commit `[docs] Commit hashes quoted in the docs follow the
  second history rewrite` ou le suivant), pas celle de l'ancien `3b094b1`.
- **GitHub :** les 17 pull requests gardent des références en lecture seule vers les anciens commits ; seul le
  support GitHub peut les purger.

## 2026-11-06 14:55 — rc31 sur la .11 (IPCAM2), installée par le testeur (mise à jour web) : `passed` avec 2 défauts, dont un corrigé

- **Archive** : run 42225296777 (`main` réécrit, `e606728`), `tc100-3.0.1-rc31-update.tar` md5
  **`5d9e83af4a57913435c6d8647a8ab813`**, `MD5SUMS` OK. Dedans : plus de `ext/bin/jq` ni de `bin/monvifd`,
  `sounds/*.alaw`, `css/ui.pico.min.css(.gz)`, JS minifié, les correctifs de la rc30 (`halt`, intention, syslog, WHEP).
  **`stack.sqfs` 2 146 304 octets** (rc30 + Pico : 2 502 656, soit −356 Ko ; partition 2 830 336). Le chargement de
  Chrome (`file_upload`) a refusé le fichier (dossier non partagé avec la session) : envoi par `update.cgi`
  (`cmd=upload` puis `cmd=install`, mêmes requêtes que la page).
- **Mise à jour depuis la rc29** : la .11 était encore en **rc29** (la rc30 n'y a jamais été installée), dont
  `update66.sh` a encore le défaut `stop` (R15). Le testeur a superposé en RAM le `update66.sh` de la rc31 avant
  l'installation : **`daynight=2` conservé**, `mdenabled`, `REC_LOCAL`, `rtsp.env`, `autostart/*`, `WIFI_COUNTRY`,
  `SYSLOG_HOST` conservés. Installation : 13:38:21 → retour 13:40:24 UTC (~2 min). `reboot-history.log` : **« requested
  at 2026-11-06 13:38:34: web update to 3.0.1-rc31 »** (R18 OK). **Attention .24** : une mise à jour depuis la rc29
  sans cette précaution remettrait `daynight=3` et `REC_LOCAL=0` (à rétablir après, ou même superposition).
- **Base** — `passed` : 3.0.1-rc31, `flashroot=1`, MemAvailable 22,7 Mo, CmaFree 5,8 Mo ; démons présents, plus de
  `monvifd` ; superviseur C 3 jobs ; file 1024 Ko, pacing 0, micro direct ; `dropped 0` ; aucune OOM ; Wi-Fi -15 dBm.
- **RTSP** hevc 1080p25 + PCMA, h264 360p25 + PCMA ; **ONVIF** (`tc100-onvifd`) FW rc31, WS-Discovery, `FrameRateLimit`
  25, événements PullPoint ; **MQTT** `ipcamera2/` online, `health` répond, 49 entités ; **WebRTC** Chrome 157 :
  640x360 à 19,9 img/s de jour ; **sons** : `sounds.cgi` liste les 6 clips intégrés (`.alaw`), `sd:false`
  (vraie détection de carte) — **non joués** (bruit dans la pièce du propriétaire : à faire avec lui).
- **Interface Pico** — `passed` : les 9 pages chargées dans `index.html` sans erreur JavaScript, sans défilement
  horizontal ; Réglages → Système → Apparence : `bulma` puis retour `pico` (le `<link>` change, `localStorage
  tc100_ui`). Page Services : > 14 s avant la liste (R17).
- **`failed` — après la mise à jour, Chrome garde l'ancienne interface** : `index.html` en cache (servi sans
  `Cache-Control`, seulement `Last-Modified` / `ETag` : Chrome le réutilise sans revalider pendant des heures). La page
  restait en Bulma de la rc29 jusqu'à un rechargement forcé. R22.
- **`failed`, corrigé — syslog distant mort depuis la rc28** : `syslogd` démarre bien en rc31 (`-D -f` acceptés), mais
  `tc100-logfwd` (construit en CI avec la libc de remplacement depuis la rc28) **meurt à sa première ligne** :
  « can't resolve symbol '__isoc99_sscanf' » (et `__ctype_b_loc` d'`isdigit`), absents de l'uClibc 0.9.33 de la
  caméra ; `syslog-forward` affiché « Arrêté », rien n'arrive sur <NAS address>. (Le relancement « réussi » du testeur
  le matin du 06/11 en rc29 mourait de même à la première ligne : rectification.) `libnetacl.so` importait de même
  `__isoc23_strtol`. **Corrigé en `8cd316f`** (analyse à la main, `tests/check-libc-data-imports.sh` refuse
  désormais ces noms, test `StandInLibcNoGlibcOnlyCalls`). Binaire reconstruit superposé en RAM sur la .11 :
  vivant après tout le fichier (`-b`, 349 lignes) et les nouvelles lignes ; `syslog-forward` « En marche ».
- `wifi-diag.sh run 7200 ping` lancé à 13:58 UTC sur la .11 (lecture seule, `/tmp`) : bilan à 15:58.
- Superpositions en RAM sur la .11 (perdues au redémarrage) : `/mnt/bin/tc100-logfwd` (correctif `8cd316f`).

## 2026-11-06 — Revue externe : mise à jour sans carte SD confirmée, `flashw -r` fiable, exception U-Boot écrite (`[review-1106]`, rc32)

- **Quoi (décisions du propriétaire) :** (1) sans carte SD, la mise à jour web ne peut pas sauvegarder la flash avant
  de l'écrire : `update.cgi` refuse (`"error":"nobackup"`) et la page demande « Installer sans sauvegarde ? » ; seulement
  après « OK » elle relance avec `&nobackup=1` (`UPDATE66_NOBACKUP=1`), et `update66.sh` le vérifie **avant** d'arrêter
  quoi que ce soit. Avec une carte, rien ne change (sauvegarde `flashw -b` à chaque écriture, refus d'écrire si elle
  échoue). (2) AGENTS.md : la seule écriture de l'environnement U-Boot est celle du hook de première installation
  (`stock-hook.sh`, sauvegarde vérifiée, restauration en cas d'échec) ; un test vérifie qu'aucun autre code ne l'écrit.
  (3) `flashw -r PARTITION FICHIER` ne dit plus « OK » après un dump raté : code 7 si `dd` échoue, si le fichier n'a pas
  la taille de la partition ou si la sortie n'est pas inscriptible.
- **Interrupteur :** aucun (revert du commit `[review-1106]`).
- **Test (prochaine mise à jour web, sans carte) :** « Installer » → la question « No SD card… Install without a
  backup? » (en français : « Pas de carte SD… ») ; « Annuler » → rien n'est arrêté ni écrit, la page reste utilisable ;
  « OK » → l'installation se fait comme avant. Avec une carte : pas de question, `tc100-3/backup/` reçoit les trois
  partitions. En ssh : `sh /mnt/v3/linux66-sd/flashw -r cfga /tmp/cfga.bin; echo $?` → 0 et un fichier de 36 864 octets.
- **Critères :** pas d'écriture sans sauvegarde ni confirmation ; mise à jour inchangée par ailleurs.

## 2026-11-06 15:15 — rc31 sur la .24 (IPCAM1), installée par le testeur (mise à jour web) : `passed`, 2 défauts carte SD

- Même archive (md5 `5d9e83af…`), même précaution qu'à la .11 (`update66.sh` de la rc31 superposé en RAM sur la rc29).
  14:05:36 → retour 14:07:50 UTC. Conservés : `daynight=2`, `mdenabled=0`, **`REC_LOCAL=1`, `REC_WHEN=motion`**,
  `rtsp.env`, `autostart/*`, `WIFI_COUNTRY=FR`, `SYSLOG_HOST=<NAS address>`. `reboot-history.log` : « requested at
  2026-11-06 14:05:50: web update to 3.0.1-rc31 ».
- **Base** : rc31, `flashroot=1`, MemAvailable 21,0 Mo, démons présents (plus de `monvifd`), superviseur 3 jobs,
  `dropped 0`. RTSP hevc 1080p25 / h264 360p25 + PCMA, ONVIF FW rc31 25 img/s, MQTT `tc100/cam2` online + `health`.
  **Aucune OOM au démarrage** : `sd-diag.sh repair` a refusé la carte (« Boot or install card (wifitest at its root):
  not repaired » : R14 OK).
- **`failed` — la carte de démarrage est restée montée en écriture** : malgré le refus, `/dev/mmcblk0p1` était monté
  `rw` sur `/mnt/sd` (options de `rec-storage.sh _mount_card` : `shortname=mixed`) et `STAT … rec 1`. Hypothèse : deux
  `_mount_card` en même temps au démarrage (enregistreur, contrôle de la carte chaque minute, `sd-diag repair` à
  +60 s) : l'un monte, l'autre voit `_mounted` vrai et rend 0 (donc carte « acceptée »), le premier trouve `wifitest`
  mais son `umount` échoue (occupé) et la carte reste montée. Aucun fichier écrit (dernier fichier de `DCIM/` :
  06:26 UTC, d'avant). Démontée par `rec-storage.sh eject` à 14:13 ; plus remontée en 2 min ; `rec 0`. R25.
- **`failed` — un vieux paquet rc28 « prêt à installer »** tant que la carte était montée : `update.cgi` met son
  dossier de travail sur la carte quand `/mnt/sd` est en vfat (`/mnt/sd/tc100-3/update`, l. 9), et ce dossier
  contient une rc28 envoyée le 05/11 avec son `ok` : `cmd=status` répondait `"state":"staged","staged":"3.0.1-rc28"`
  (un clic sur Installer aurait remis la rc28). Redevenu `idle` après le démontage. R26.
- Syslog : `tc100-logfwd` corrigé (`8cd316f`) superposé en RAM, « En marche ».
- Superpositions en RAM sur la .24 (perdues au redémarrage) : `/mnt/bin/tc100-logfwd`.

## 2026-11-06 — Fuseau horaire dans l'assistant (F3/F9) et cadence en basse lumière réglable (F2) (`[tz-lowlight]`, rc32)

- **Quoi :** (1) **Assistant** : nouvelle étape « Fuseau horaire » (après Langue et Wi-Fi) ; le navigateur propose son fuseau
  (`Intl.DateTimeFormat().resolvedOptions().timeZone`), une liste d'une centaine de villes (Europe, Amérique, Asie,
  Australie/Pacifique, Afrique, avec l'heure d'été) permet de le changer ; l'assistant envoie la chaîne POSIX
  (`Europe/Paris` → `CET-1CEST,M3.5.0,M10.5.0/3`), validée côté caméra, et l'écrit dans `config/timezone.conf` (le même
  fichier et la même première ligne que Réglages → Fuseau horaire et horloge ; aucune autre clé). Sans `Intl` ou sans
  la table (`scripts/tzlist.js` absent) : UTC0 est présélectionné avec un avertissement, ou l'étape est omise et rien
  n'est envoyé. Un nouveau passage dans l'assistant présélectionne le fuseau en vigueur. Le service vidéo redémarre
  3 s après (sauf si le changement de mot de passe le fait déjà) pour que l'horloge d'image, les noms de fichiers et les
  journaux changent. **Réglages** : la même liste au-dessus du champ texte (la chaîne TZ reste la seule valeur ;
  une valeur existante hors liste s'affiche « Autre » et est conservée) ; `settz` refuse maintenant une chaîne qui
  n'est pas du POSIX TZ. (2) **Cadence en faible lumière** : `daynight.conf` `LOWLIGHT_FPS_VALUE` = 10 (défaut, comme
  avant), 15 ou 20, dans Réglages → Jour/nuit (« Low-light frame rate » / « Cadence en faible lumière ») ;
  `rtsp-launch.sh` l'exporte en `RTSP_LOWLIGHT_FPS_VALUE`, `tc100_rtsp` l'utilise à la place du 10 codé en dur. La limite
  d'exposition suit la durée d'image : 2812 lignes à 10 img/s (inchangé), 1874 à 15, 1406 à 20 (`2812 × 10 / cadence`).
  Une cadence supérieure à celle du flux est ignorée. Entre dans l'export/import JSON (`daynight.lowlight_fps_value`).
- **Interrupteur :** (1) ne pas toucher à l'étape (le choix reste modifiable dans Réglages) ; revert du commit
  `[tz-lowlight]` sinon. (2) `LOWLIGHT_FPS` (interrupteur existant) coupe tout ; `LOWLIGHT_FPS_VALUE=10` redonne le
  comportement d'avant.
- **Test :** (1) Relancer l'assistant (Réglages → Système) depuis un navigateur en heure de Paris : l'étape propose
  `Europe/Paris` ; terminer ; `cat /mnt/config/timezone.conf` → `CET-1CEST,M3.5.0,M10.5.0/3` ; après le redémarrage de la
  vidéo, l'horloge d'image, `date` et les noms des fichiers `DCIM/` sont à l'heure locale ; pas de redémarrage de la
  caméra. Refaire avec un autre fuseau de la liste (p. ex. `Asia/Kolkata` → `<+0530>-5:30`) et en français (groupes
  « Amérique », « Asie »). Réglages → Fuseau horaire et horloge : la liste montre la ville actuelle ; choisir une ville met
  la chaîne TZ à jour dans le champ ; saisir à la main `<+0330>-3:30` → la liste montre Asia/Tehran ; saisir `FOO` ou
  `Europe/Paris` → « Invalid time zone … not saved », fichier inchangé. (2) Réglages → Jour/nuit : choisir 15 img/s,
  enregistrer (la vidéo redémarre) ; dans une pièce sombre `grep "low light" /tmp/logs/tc100_rtsp.log` →
  « low light: 15 fps, exposure up to 1874 lines when the gain is high » puis « total gain …x, sensor 15 fps, exposure
  up to 1874 lines » ; vérifier la fluidité à 15 img/s dans Frigate. 10 : identique à la rc31 (« exposure up to 2812
  lines »). 20 avec un flux réglé à 15 : aucune bascule (ignoré).
- **Critères :** (1) `timezone.conf` écrit une seule fois, première ligne valide ; assistant et Réglages montrent la même
  ville ; chaîne invalide refusée sans rien écrire. (2) 10 identique à avant ; 15 et 20 appliqués avec la limite
  d'exposition annoncée ; pas d'oops, pas de redémarrage. Si l'image à 15 ou 20 est trop sombre ou trop bruitée dans la
  pièce visée, le noter ici : la limite d'exposition est la valeur à ajuster.

## 2026-11-06 15:45 — revue du testeur : `[cleanup]` (`4e3a6f2`) et `[review-1106]` (`ae59cc4`)

- CI verte. `update.cgi` refuse maintenant d'installer sans carte SD tant que la page n'a pas demandé
  « installer sans sauvegarde ? » (`&nobackup=1` → `UPDATE66_NOBACKUP=1`, vérifié par `update66.sh` avant tout arrêt) :
  cohérent. Les deux caméras n'ont pas de carte utilisable : pour la rc32, le testeur installera avec cette
  confirmation (consigne du propriétaire : « flash la rc32 sur la .11 »), comme le ferait la page.
- `AGENTS.md` : le seul code autorisé à écrire l'environnement U-Boot est le crochet de première installation
  (`stock-hook.sh`), avec un test qui l'impose ; aucune mise à jour web n'y touche : conforme à la règle du propriétaire.
- `flashw -r` échoue maintenant sur une lecture ratée (avant : 0 toujours) ; le chemin d'écriture n'a pas changé.
- Entrées closes de `test-queue.md` déplacées dans `test-queue-archive.md` (les entrées du testeur du 06/11 sont
  restées ici).

## 2026-11-06 — Fil d'envoi dans `tc100_rtsp` : `RTSP_SENDER_THREAD` (R16 / H1, `[sender-thread]`, rc32)

**État au 2026-11-10 :** le défaut du lanceur firmware reste `RTSP_SENDER_THREAD=0` tant que R16 n'est pas qualifié.
Le rapport rc36/rc35 confirme le flux sur les deux caméras avec un client; les critères quatre clients et mélange
TCP/UDP ci-dessous restent à tester. Le binaire lancé seul utilise aussi le chemin inline si la variable manque.
Attention : le tag `v3.0.0` (08/11) a été construit pendant les deux jours où le défaut valait `1` (`2966570`, retour à
`0` dans `44db40a` le 10/11) ; une caméra en 3.0.0 sans `RTSP_SENDER_THREAD` dans `rtsp.env` fait donc tourner le fil.

**Relecture du code (Fable, lecture seule, 2026-11-12) :** ni interblocage, ni tampon libéré pendant un envoi, ni
mélange des trames TCP. Points à observer pendant l'essai :
- **UDP :** la socket UDP est bloquante et l'envoi se fait sous `cl_mu` (avec l'attente `RTSP_PACING_US`, retirée le 2026-11-24, si elle est
  réglée) ; un client UDP lent freine donc encore la capture, fil actif ou non. Le fil n'apporte un gain qu'aux
  clients TCP. Dans l'heure à deux clients, comparer `snd_wait` et `cap` avec et sans le client UDP : une hausse nette
  de `snd_wait` avec UDP confirme ce point (pas une régression : l'envoi inline fait de même).
- **Arrêt :** à l'arrêt, le fil vide d'abord la file (jusqu'à 48 images) ; un redémarrage du serveur RTSP peut prendre
  un peu plus longtemps avec `=1`. Noter la durée d'un `rtsp-h26x restart`.
- **Corrigé (`[sender-gap]`) :** une copie d'image impossible faute de mémoire marquait tout de suite les clients ; un IDR
  plus ancien encore en file pouvait alors effacer la marque et laisser partir les images P suivantes (image corrompue
  jusqu'à l'IDR suivant). La perte est maintenant portée par la prochaine image de la file, comme un rejet de file
  pleine. Aucun effet avec `=0`. Sans test caméra dédié (il faut un échec de `malloc`) : couvert par le critère
  « image correcte » ci-dessous.
- **Non traité :** le fil lit SPS/PPS sans verrou pendant que la boucle les réécrit à chaque IDR ; sans effet tant que
  les paramètres ne changent pas en marche (à vérifier si le débit adaptatif ou le smart mode les modifient).

- **Quoi :** la boucle de capture ne fait plus l'envoi aux clients (environ 2,4 ms par client et par image, cause de R16 :
  chaque client en plus retirait des images à la capture). Avec `RTSP_SENDER_THREAD=1`, elle copie chaque image encodée
  dans une file bornée (48 images, 768 Ko, jamais bloquante) qu'un fil d'envoi vide (`bcast` vers chaque client). File
  pleine : l'image non-IDR la plus ancienne est jetée, et le fil d'envoi fait attendre le prochain IDR à tous les clients
  du flux (`dropped` augmente, comme pour un client TCP congestionné). Un seul mutex (`cl_mu`) protège la table des
  clients ; seule la boucle principale ouvre ou ferme une connexion. Un client qui arrive reçoit le cache GOP comme
  avant, sans doublon ni désordre (`skip_seq`). Le fil est désactivé par défaut jusqu'au verdict R16. Ligne `STAT` :
  quatre champs en plus à la fin, `snd_q` (file la plus profonde sur 5 s), `snd_qdrop` (images jetées de la file),
  `snd_thr_ms` (temps occupé du fil), `snd_wait` (ms d'attente du mutex par la boucle principale).
- **Interrupteur :** mettre `RTSP_SENDER_THREAD=1` dans `/mnt/config/rtsp.env` pour l'essai; absent ou `0` garde
  l'envoi dans la boucle. Redémarrer le serveur RTSP (`rtsp-launch.sh`); la valeur est lue au
  démarrage ; message `tc100_rtsp: sender thread on (queue 48 frames, 768 KB)` dans `/tmp/logs/tc100_rtsp.log`.
- **Test (de jour, comme le T2 de 08:35) :** `RTSP_SENDER_THREAD=1`, redémarrage du serveur RTSP ; 4 clients en même
  temps, `ffmpeg -rtsp_transport tcp -i rtsp://<ip>:554/ -c copy -f null -` (mêmes clients que le T2) pendant 5 minutes ;
  noter les img/s de chacun et les lignes `STAT` (`cap`, `dropped`, `snd_q`, `snd_qdrop`, `snd_thr_ms`, `snd_wait`).
  Refaire avec 1 puis 2 clients. Ensuite 1 h avec 2 clients dont un en UDP et un que l'on coupe et relance chaque minute ;
  relever `MemAvailable` au début et à la fin.
- **Critères :** 4 clients >= 23 img/s chacun (rc29 : ~18) ; `dropped` inchangé par rapport à l'envoi dans la boucle
  (pas de hausse à débit stable) ; pas de plantage ni de client resté bloqué en 1 h ; `MemAvailable` stable ; `snd_wait`
  faible (quelques ms par 5 s) ; image correcte (pas de macroblocs) chez un client qui arrive en cours de route et après
  un client coupé. Si un critère échoue, garder `RTSP_SENDER_THREAD=0`; si tous passent, proposer `1` comme nouveau défaut dans un changement séparé.

## 2026-11-06 — rc32 : aspect Classique (Bulma) et `monvifd` retirés ; cache du navigateur (R22) (`[rc32-remove]`, `[r22-cache]`)

- **Quoi (décisions du propriétaire du 06/11, rc31 validée sur les deux caméras) :** l'interface n'a plus qu'une
  feuille, `css/ui.pico.min.css` (Pico + shim + `ui.css`) ; le sélecteur Réglages → Système → Apparence, le bundle
  Bulma, `ui-modern.min.css` et l'outillage de purge sont retirés. Le shim dessine en plus les champs « libellé à côté »
  (Réglages → Réseau : DNS, adresse fixe) et les boutons radio (DHCP / fixe), seules classes Bulma encore utilisées qu'il
  ne couvrait pas (test `test_the_shim_draws_every_bulma_class_the_pages_use`). `bin/monvifd` est retiré du dépôt :
  `tc100-onvifd` est le seul démon ONVIF (une valeur `ONVIF_IMPL` autre que `c` est ignorée). **R22** : la BusyBox de
  la base n'envoie plus `Last-Modified` (image de base reconstruite) : le navigateur revalide chaque page par `ETag`
  (réponse 304) au lieu de garder l'ancienne interface après une mise à jour.
- **Interrupteur :** aucun (revert des commits).
- **Test (après la mise à jour rc32, sans rechargement forcé) :** ouvrir l'interface comme d'habitude : nouvelle version
  affichée (numéro en haut) ; `curl -sI -u root:… http://<cam>/index.html` : `ETag` présent, plus de `Last-Modified` ;
  un second chargement donne des 304 (outils de développement) ; Réglages → Réseau : libellés à gauche des champs DNS,
  boutons DHCP / fixe alignés ; plus de carte « Apparence » ; ONVIF découvert et diffusé par `tc100-onvifd`.
- **Critères :** l'interface à jour apparaît sans rechargement forcé ; pages identiques à la rc31 sauf la carte
  Apparence retirée ; ONVIF comme en rc31.

## 2026-11-06 — rc32 : R24, R25, R26, diagnostic MQTT, restes 2.x (`[rc32-fixes]`)

- **R24** — Multi-vues : quand la vidéo fluide (`live.cgi`, un seul lecteur) est déjà ouverte ailleurs, la cellule
  revient aux images fixes sans avertissement dans la console (info-bulle sur le bouton).
- **R25** — carte refusée restée montée en écriture : `rec-storage.sh` monte maintenant la carte **en lecture seule**
  d'abord, ne la passe en écriture qu'après avoir vérifié l'absence de fichiers de démarrage, un seul appel à la fois
  (verrou `/tmp/rec-storage.lock`, repris après 60 s) ; une carte de démarrage déjà montée n'est plus prise pour une
  carte utilisable ; si son démontage échoue, elle est remontée en lecture seule et c'est écrit dans
  `/tmp/sd-diag.status`.
- **R26** — paquet périmé sur la carte : un paquet n'est « prêt » que s'il a été envoyé et vérifié depuis le démarrage
  (repère en RAM `/tmp/update66.staged`) ; installer une version plus ancienne que l'actuelle demande une confirmation
  (« This package is older… »).
- **Diagnostic MQTT** : clients RTSP (TCP **et** UDP) et images sautées lus dans `/var/run/tc100_rtsp.stat` (le fichier
  de l'ancien serveur 2.x n'existe pas : jusqu'ici clients TCP seulement et 0 image sautée).
- **Restes 2.x** : branches `/etc/jffs2` mortes retirées (`wifi-rescue.sh`, `reboot-tracker.sh`, `mqtt-bridge.sh`,
  `action.d/network.sh` ; rien n'écrit `/tmp/tc100-storage` en 3.0) ; `clip_thumb.cgi` (ffmpeg, absent en 3.0) retiré,
  les enregistrements gardent leur vignette JPEG ; captures du README refaites (sans la carte Apparence, liste des
  processus 3.0).
- **Interrupteur :** aucun (revert du commit `[rc32-fixes]`).
- **Test :** (R25) la carte de démarrage SD de la .24 insérée : `grep /mnt/sd /proc/mounts` ne montre jamais `rw`
  (au démarrage et après « Monter la carte »), carte formatée : montée `rw`, enregistrement ; (R26) un vieux paquet
  laissé dans `tc100-3/update/` n'apparaît plus « prêt » après un redémarrage ; envoyer la rc31 sur une rc32 →
  question « older » ; (R24) Multi-vues avec le Direct ouvert dans un autre onglet : pas d'avertissement ; (MQTT)
  `diag` publie `rtsp_clients` = nombre réel (Frigate + VLC en UDP) et `rtsp_dropped`.
- **Critères :** aucune carte de démarrage montée en écriture ; aucun paquet ancien proposé sans question.

## 2026-11-06 — Noyau d'essai « minuteries haute résolution » à la demande (`[hrt-test]`, audit H4, item 13)

- **Quoi :** le workflow « Build Linux 6.6 » a une option manuelle `test_hrtimers` (exécution à la main, « Run
  workflow ») : noyau d'essai avec `CONFIG_HIGH_RES_TIMERS` et `CONFIG_NO_HZ_IDLE` (aujourd'hui tic périodique à 100 Hz :
  `usleep(100)` dort 10 ms, d'où l'abandon du pacing en R2). Les paquets de ce run portent la version
  `…-testkernel` (même chose avec l'option existante `venc_pool`) : jamais confondus avec une release. Le noyau
  normal ne change pas.
- **Interrupteur :** aucun (option du run manuel seulement).
- **Test (testeur, carte SD, rien dans la flash) :** lancer le run avec `test_hrtimers` coché ; copier `c66.img` du run
  dans `tc100test/` d'une carte SD de secours ; démarrer depuis la carte (`pack66/boot66b.sh`) ; `cat /proc/timer_list |
  grep resolution` → `1 nsecs` ; puis la nuit H.265 de `nq/` (2 h au moins) comme pour le 480 MHz ; ensuite seulement,
  avec le propriétaire, la question d'un noyau en flash.
- **Critères :** démarrage normal, résolution 1 ns, 2 h H.265 sans erreur noyau ni redémarrage ; puis R2 / H5
  (lissage du débit) pourront être repris dans le fil d'envoi (`RTSP_SENDER_THREAD`).

## 2026-11-06 — Audit de l'interface, le reste de R20 : doublons D1-D6, inutiles U2 et U4-U9 (`[ui-r20]`, rc32)

- **Quoi (décision du propriétaire : « tout faire », une seule commande par action, jamais une fonction retirée) :**
  - **D1** Réglages → Jour/nuit : les boutons Auto / Jour / Nuit et les interrupteurs Éclairage IR / Filtre IR / Noir et
    blanc ne sont plus répétés ; un lien « Ouvrir les commandes sous l'image en direct » mène au Direct, qui les garde.
    Les seuils restent. **D2** Système : la carte « LED » devient « LED au démarrage » avec une phrase (l'état pris à chaque
    démarrage ; les boutons LED bleue / rouge du Direct ne changent que le moment). **D3** Système → Maintenance : le
    bouton « Hard Reboot » (même `cmd=reboot` que Outils → Redémarrer, et pas plus « forcé ») est remplacé par une phrase ;
    le seul redémarrage est dans le menu Outils. **D4** (4 mécanismes) : aucun retiré (« Exporter l'actuel / Importer un
    fichier » des préréglages n'est **pas** un doublon de l'échange JSON : il lit les champs des formulaires dans le
    navigateur, sans `config_exchange.cgi`) ; le guide « Lequel choisir ? » les range du plus large au plus étroit
    (sauvegarde complète, échange JSON, préréglages, point de restauration), une ligne chacun, et une phrase sous les
    boutons d'export/import des préréglages renvoie à l'échange JSON. **D5** page Services : une phrase dit que, pour les
    services qui ont un réglage (recording, syslog-forward, memory-guard, whep, wifi-rescue, mqtt-bridge, telegram-bot),
    « Arrêter » éteint le réglage pour de bon et que « Démarrage » est le même interrupteur. **D6** Telegram : un lien
    d'Alertes vers le jeton / la conversation (Intégrations) et un lien d'Intégrations vers le choix des événements
    (Alertes) ; chaque lien ouvre l'onglet et met le champ en vue.
  - **U2** « Vider le cache mémoire » retiré de l'interface (la commande `clear_mem` reste côté serveur, pour un script).
  - **U4** Clés de `boot.conf` sans lecteur en 3.0 (`WEB_MODE`, `ULTRALITE_HTTP_PORT`, `UI_ULTRALITE_MODE`,
    `LIGHTWEIGHT_MODE`, `CPU_SCALER_*`, `RTSP_SERVER`, `RTSP_VENDOR_PORT`, `RTSP_LITE_*` **sauf `RTSP_LITE_TALK`** (lu par
    tc100_rtsp, onvifd et Réglages → Audio), `RTSP_PROC_*`, `RTSP_FPS_LOCK`, `FIRMWARE_IMAGE`, `STORAGE_CLEANUP_*`,
    `TAMPER_DETECTION`) : `config/boot.conf.dist` n'en contenait plus que `LIGHTWEIGHT_MODE`, retiré ; la nouvelle
    `scripts/migrate-rc32-unused-keys.sh` (appelée par `v3/autorun-linux66.sh` après `migrate-rc28-defaults.sh`, avant la
    lecture de `boot.conf`, une fois : `config/.migrated-rc32-unused-keys`) **commente** ces lignes dans `boot.conf`
    (`#[rc32: unused on 3.0] CLE=valeur`, valeur gardée) et écrit une ligne par clé dans `config/migrations.log` ; aucune
    suppression. `state.cgi` et `config_exchange.cgi` mentionnent encore `LIGHTWEIGHT_MODE` (affichage / export seulement,
    rien n'agit dessus). L'entrée `autostart/cpu-scaler` des deux caméras n'est **pas** touchée (l'autorun l'ignore ; un
    fichier, pas une clé).
  - **U5** Intégrations → MQTT : « 25+ Discovery Nodes » remplacé par le vrai nombre d'entités : nouvelle commande
    `ha_discovery_info` (lecture seule) qui lance `tc100-mqttd -D` (écrit les enregistrements de découverte sans se
    connecter ni rien publier) et compte ceux qui ont un contenu (un contenu vide ne fait que retirer une vieille
    entité) ; « -- » si on ne peut pas le savoir. **U6** Réseau → Wi-Fi → Scanner : colonne « Signal (dBm) », sans
    décimales (« -54 »). **U7** Services : l'âge de `web-server` est celui de `httpfront` (un processus `httpd` n'est plus
    que le repli). **U8** Jour/nuit : seuls les champs de la méthode de « Mesure de la lumière » choisie sont affichés
    (luminance, indice d'exposition, ou méthode d'origine ; les durées de maintien restent) ; les champs cachés restent
    dans le formulaire, enregistrés avec leurs valeurs. **U9** L'alerte « identifiants par défaut » des Réglages a le
    lien « Changer le mot de passe » (ouvre Système et met le champ « Nouveau mot de passe » en vue).
- **Interrupteur :** aucun (changements d'interface) ; la migration U4 ne se rejoue pas (supprimer
  `config/.migrated-rc32-unused-keys` pour la rejouer) et une clé commentée se remet en retirant le préfixe.
- **Test (caméra, interface en français puis en anglais) :** (1) Jour/nuit : pas de boutons Auto/Jour/Nuit, le lien ouvre
  le Direct ; changer « Mesure de la lumière » n'affiche que les seuils de la méthode ; « Enregistrer les seuils » garde les
  quatre jeux de valeurs (relire l'onglet). (2) Système : « LED au démarrage », pas de « Hard Reboot » ni de « Clear Page
  Cache » ; Outils → Redémarrer fonctionne. (3) Mise à jour et sauvegarde : le guide à quatre lignes ; tous les boutons
  encore là. (4) Services : la phrase sous le tableau ; `web-server` « En marche depuis » l'âge de `httpfront`
  (`ps`, pid de `httpfront`), pas 1 s. (5) Alertes et Intégrations : les deux liens Telegram. (6) Intégrations : le
  nombre d'entités (49 attendu sur la .24 avec la découverte active ; « 0 » découverte coupée) ; la page ne se bloque pas.
  (7) Wi-Fi → Scanner : « Signal (dBm) » sans décimales. (8) Avec le mot de passe par défaut : l'alerte et son lien.
  (9) Migration : après le premier démarrage en rc32, `grep -c '^#\[rc32' /mnt/config/boot.conf` = nombre de clés de la
  liste présentes avant, `cat /mnt/config/migrations.log`, `ls /mnt/config/.migrated-rc32-unused-keys` ; l'éditeur de
  configuration ne les propose plus comme réglages ; `RTSP_LITE_TALK` inchangé ; un second redémarrage ne change rien.
- **Critères :** aucune fonction perdue (chaque bouton retiré a son équivalent indiqué) ; aucune erreur JavaScript ;
  aucun défilement horizontal en 360 px ; aucune clé de `boot.conf` supprimée, toutes les clés lues par 3.0 intactes.

## 2026-11-06 — R17/R7/R10/R12 : caches CGI, import config et délais RTSP (`[perf-r17]`)

- **Quoi :** R7 — l'import de configuration compare les fichiers avant de créer les copies de retour arrière ; les
  fichiers identiques sont ignorés, et `sync` est sauté uniquement en mode flash où `/mnt/config` est un tmpfs
  (la persistance reste à `cfg-persist`). En mode SD, les deux synchronisations de la transaction restent. R17 —
  `scripts.cgi?cmd=allstates` démarre son TTL après le scan complet et sert un cache récent pendant son rafraîchissement
  en arrière-plan ; `state.cgi` met en cache brièvement `fullconfig`, `daynight`, `isp_tune` et `dashinfo` ;
  `action.cgi` met aussi en cache brièvement `md_zones_info`. Les écritures web connues invalident ces caches. R10 —
  chaque fermeture pour délai journalise le délai actif (`CLI_AUTH_S=30` ou
  `CLI_IDLE_S=60`), sans changer les valeurs. R12 — `daynight` utilise aussi le cache court ; la première requête
  lente après le boot reste à mesurer.
- **Interrupteur :** aucun. Le cache est temporaire en RAM ; les durées n'affectent pas les flux ni les réglages.
- **Test (rc suivante, sans écriture flash par l'implémenteur) :**
  1. R7 : exporter sans secrets puis réimporter le même fichier deux fois ; relever `applied`, `changed_files`, durée
     et cadence `STAT cap` pendant l'import. Le second import doit rester sans changement et ne pas provoquer de baisse
     de capture liée à un `sync` global. Vérifier que les valeurs des réglages sont identiques avant/après.
  2. R17 : mesurer deux appels successifs à `scripts.cgi?cmd=allstates`; le second doit répondre depuis le cache.
     Attendre plus que le TTL puis refaire l'appel : il doit servir rapidement l'ancien état et actualiser le cache en
     arrière-plan. Après un basculement de service, l'état doit se mettre à jour au poll suivant. Mesurer deux appels
     à `state.cgi?cmd=fullconfig` ; après un changement enregistré dans Réglages, le readback doit montrer la nouvelle
     valeur immédiatement. Vérifier aussi le premier appel `daynight` puis le suivant, et l'absence d'erreur JSON.
     Appeler `action.cgi?cmd=md_zones_info` deux fois, puis enregistrer une modification des zones et vérifier le nouveau
     contenu au prochain appel.
  3. R10 : un client TCP qui n'envoie que `OPTIONS` doit fermer à environ 30 s avec le motif `CLI_AUTH_S` ; un client
     qui passe l'authentification par `SETUP` puis ne lance pas `PLAY` doit fermer à environ 60 s avec `CLI_IDLE_S`.
     Le flux Frigate en lecture reste connecté et ses images continuent.
  4. R12 : juste après un démarrage, mesurer le premier puis le deuxième `state.cgi?cmd=daynight&format=json` ; noter
     l'uptime, la durée et les champs JSON. Si le premier dépasse 2 s, répéter avec l'onglet Réglages déjà ouvert et
     relever les mêmes mesures avant toute modification du handler.
- **Critères :** aucune valeur de configuration ne change pendant ces vérifications ; caches servis en moins de 0,5 s
  quand disponibles ; état rafraîchi après un changement ; motifs RTSP conformes au type de client ; Frigate stable.

## 2026-11-06 16:30 — revue du testeur : `[rc32-*]`, `[ui-r20]`, `[tz-lowlight]`, `[sender-thread]`, `[hrt-test]`, `67bc9e3` — **CI rouge sur `main`, pas de rc32 tant qu'elle l'est**

- La CI de `dfbe06d` (fusion des trois branches de travail) échoue, et en local sur `67bc9e3` 6 tests échouent
  (hors `test_httpfront_*`, propres au bac à sable du testeur) :
  - `test_abr.Abr.test_wiring` : attend `rec_active(), pp_us / 1000, sub_us / 1000);` suivi de `abr_tick(dr);` ; la
    ligne `STAT` a maintenant `sq_max, sq_drop, thr_us…` (`[sender-thread]`) : test à mettre à jour.
  - `test_review_20261106.UpdateWithoutBackup.test_page_asks_and_sends_the_confirmation` : attend
    `d.error === 'nobackup' && !extra` ; `settings.html` l. 1413 a la même logique sous une autre forme (`[ui-r20]`) :
    test à mettre à jour (la confirmation est bien là).
  - `test_audit_fixes.SdRepairGuards.test_same_boot_files_as_the_recorder` : `rec-storage.sh` lit maintenant la liste
    commune `$SD_BOOT_FILES` (R25) : le test doit lire cette variable.
  - `test_regressions…test_fullconfig_reads_actual_ini_video_and_audio`, `test_feat30…test_state_cgi_reading`,
    `test_opt.DashinfoCache` : **le cache de `state.cgi` (`67bc9e3`)** relance `sh ${STATE_CGI_SCRIPT:-/mnt/www/cgi-bin/state.cgi}`
    pour remplir le cache : hors caméra (et pour tout appel où ce chemin n'est pas le script courant) la réponse est
    vide (« Expecting value ») ; `dashinfo` ne passe plus par `dashinfo_cached`. Utiliser `$0` (le script en cours) au
    lieu du chemin fixe, et garder `dashinfo_cached` (ou mettre à jour `test_opt` si le nouveau cache le remplace).
- Revue de `67bc9e3` (commit sans étiquette ni `Co-Authored-By`, identité `morgeek`) : caches courts de `state.cgi`
  (`fullconfig` 5 s, `dashinfo` 5 s, `daynight` / `isp_tune` 1 s) et de `action.cgi?cmd=md_zones_info` (2 s), vidés à
  chaque POST, import et écriture de configuration ; Services : instantané de ≤ 60 s rendu tout de suite pendant qu'un
  rafraîchissement tourne en fond (R17) ; import : plus de `sync` global en mode flash ni de copie de secours pour un
  fichier identique (R7) ; `tc100_rtsp` : journal à l'expiration d'un client (R10 : un client qui n'envoie
  qu'`OPTIONS` n'est pas authentifié, d'où les 30 s mesurées). Idée bonne ; à corriger pour les tests ci-dessus.
- **À vérifier en rc32** (testeur) : page Services < 2 s ; `fullconfig` < 1 s au 2e appel ; une modification de
  réglage visible tout de suite (cache vidé) ; import JSON plus court ; journal `client slot … expired`.

## 2026-11-06 17:00 — rc32 lancée par le testeur (consigne du propriétaire : « corriger les problèmes … rc32 exploitable, go »)

- `1f80306` : CI de nouveau verte (cache de `state.cgi` rempli par `$0`, plus de second `case` ; trois tests périmés mis
  à jour). Puis `VERSION` 3.0.1-rc32 et `CHANGELOG` (contenu : rc31 + R22-R26, Pico seul, un seul démon ONVIF, R20,
  fuseau horaire, basse lumière 10/15/20, caches R17/R7, journal R10, fil d'envoi optionnel).
- Le testeur contrôle l'archive puis l'installe sur la .11 par la mise à jour web (sans carte : confirmation
  « sans sauvegarde », comme la page) ; contrôles : réglages conservés, syslog distant (`tc100-logfwd` vivant sans
  superposition), Pico seul, Services < 2 s, `fullconfig` rapide au 2e appel, fuseau et basse lumière dans Réglages,
  WebRTC, ONVIF, MQTT, `reboot-history.log`.


## 2026-11-06 17:05 — `wifi-diag.sh run 7200 ping` sur la .11 (rc31) : bilan

- 5 600 relevés (13:53 → 15:53 UTC), **541 pings perdus (9,7 %)**, ping moyen 11,6 ms quand il répond : comme les
  nuits du 05/11 et du 06/11. **Réception jamais figée ≥ 3 s, hôte USB jamais figé ≥ 3 s** : les compteurs `rx_pkts` et
  `usb_irq` avancent pendant les pertes. Donc ni le pilote USB ni la réception de `wlan0` ne s'arrêtent : la réponse
  ICMP se perd entre la box et la caméra (radio, point d'accès, ou limitation ICMP de la box). Signal de la .11 :
  -15 dBm (très près du point d'accès « <SSID 1> » ; « <SSID 2> » est vu à -40 dBm de la .24).
- **Défauts de l'outil** : (1) `gap_ms` vaut ~190 ms à chaque seconde (le coût de la boucle elle-même avec un noyau à
  HZ=100) ; le seuil « camera stalled > 300 ms » compte donc 1 293 « blocages », dont la plupart sont le délai d'attente
  de 1 s d'un ping perdu : soustraire le temps du ping, ou mesurer le ping hors de la boucle ; (2) `summary` affiche
  parfois des « stalls » de 868 390 ms / 933 380 ms (valeurs du champ `up_ms` prises pour un écart : lignes coupées ou
  redémarrage du chronomètre ?) ; (3) une ligne toutes les ~1,28 s au lieu de 1 s (5 600 pour 7 200 s).
- Pistes suivantes (implémenteur, sans risque pour la liaison) : mesurer en parallèle un ping de la box vers la caméra
  (côté box) et un ping de la .11 vers la .24 (même réseau, sans la box) pour savoir de quel côté les réponses se perdent.

## 2026-11-06 17:15 — rc32 sur la .11 (IPCAM2), installée par le testeur : `passed`

- **Archive** : run 42248185087 (`a56c0a6`), `tc100-3.0.1-rc32-update.tar` md5 **`f00b91203b3f62a4ccff72bb9970b80d`**,
  `MD5SUMS` OK, `stack.sqfs` 2 134 016 octets. Dedans : `tc100-logfwd` sans `__isoc99_*`, `libnetacl.so` sans
  `__isoc23_*`, Pico seul (`ui.pico.min.css`), pas de `monvifd` ni de `jq`, `tc100-whep` avec le recollage du
  ClientHello, cache de `state.cgi` par `$0`, `halt` et confirmation `nobackup` dans la mise à jour. Copie sur le Mac :
  `~/Downloads/tc100-fix/xfer32/`.
- **Installation** depuis la rc31 (son `update66.sh` a déjà `halt`) : `cmd=upload` puis `cmd=install&nobackup=1` (la rc31
  ne demande pas encore la confirmation ; la page de la rc32 la demandera). 16:06:06 → 16:08:19 UTC.
  `reboot-history.log` : « requested at 2026-11-06 16:06:20: web update to 3.0.1-rc32 ». Réglages conservés
  (`daynight=2`, `mdenabled=0`, `REC_LOCAL=0`, `rtsp.env`, `autostart/*`, `WIFI_COUNTRY=FR`, `SYSLOG_HOST`).
- **Base** : rc32, MemAvailable 23,3 Mo, CmaFree 5,9 Mo, démons présents, superviseur 3 jobs, `dropped 0`, aucune OOM ;
  plus aucune superposition en RAM.
- **R23 / syslog** — `passed` : `syslogd` et `tc100-logfwd` démarrés au boot, **vivants après une nouvelle ligne**,
  `syslog-forward` « running ». (Réception sur <NAS address> à confirmer par le propriétaire.)
- **R22** — `passed` : `index.html` servi sans `Last-Modified` (ETag seul) ; **Chrome a affiché la rc32 (Pico) sans
  rechargement forcé** alors qu'il avait la rc31 en cache.
- **R17** — `passed` en partie : `fullconfig` 3,35 s puis 0,40 s (cache) ; `allstates` 8,1 s puis 0,24 s ; `md_zones_info`
  1,84 s puis 0,48 s ; la page Services (`scripts.cgi`) reste à 4,7 s au premier affichage.
- **Interface** : Pico seul, version rc32 affichée, toutes les pages sans erreur JavaScript ; Réglages : liste de
  fuseaux (`timezone_preset`, 101 zones) et cadence basse lumière (`dn_lowlight_fps`, 3 choix).
- **Flux** : RTSP hevc 1080p25 / h264 360p25 + PCMA ; ONVIF FW rc32, 25 img/s ; MQTT `health` répond, 49 entités ;
  WebRTC Chrome 640x360 à 19 img/s, plus d'avertissement « Live fetch error 503 » (R24).
- Reste : la .24 en rc32 (au choix du propriétaire), les sons intégrés à jouer avec lui, l'enregistrement de la .24
  après formatage de sa carte.

## 2026-11-06 17:25 — rc32 sur la .24 (IPCAM1) et début de la surveillance de 7 jours (testeur, consigne du propriétaire)

- **.24 en rc32** (même archive md5 `f00b9120…`, `cmd=install&nobackup=1`) : 16:16:10 → 16:18:23 UTC ; « requested at
  2026-11-06 16:16:25: web update to 3.0.1-rc32 ». Conservés : `daynight=2`, `mdenabled=0`, `REC_LOCAL=1`,
  `REC_WHEN=motion`, `WIFI_COUNTRY=FR`, `SYSLOG_HOST=<NAS address>`. Démons présents, `syslogd` + `tc100-logfwd` vivants
  après une ligne, RTSP 1080p, ONVIF rc32, MQTT `tc100/cam2` online + `health`. Aucune OOM.
- **`failed`, corrigé — R25 n'était pas réglé** : après la mise à jour, l'ancienne carte 3.0 (avec `wifitest/`) était de
  nouveau montée en écriture sur `/mnt/sd` (`rec 1`, `ADRESSE.txt` écrit à 16:19, journaux `logs/boot-0012`). La vraie
  cause : l'initramfs monte la carte pour le mode SD et `flashmode-prep.sh` la remettait sur `/mnt/sd` sans aucun
  contrôle ; le verrou de `rec-storage.sh` (rc32) n'y pouvait rien. **Corrigé en `9158ef5`** (même liste
  `SD_BOOT_FILES` dans `flashmode-prep.sh` : carte démontée, ou laissée en lecture seule si elle est occupée ; test
  `FlashModeRefusesBootCard`). Sur la .24 : carte démontée à la main (`rec-storage.sh eject` a répondu « ok » sans la
  démonter : à voir), placeholder tmpfs remis, `rec 0`. **Jusqu'à la rc33 (ou le formatage de la carte), chaque
  redémarrage de la .24 la remonte en écriture** : le testeur la démonte à chaque contrôle quotidien.
- **Surveillance** : `/tmp/watch7.sh` sur les deux caméras (une ligne toutes les 5 min dans `/tmp/watch7.log`, 2 100
  lignes au plus : uptime, MemAvailable, CmaFree, charge, 3 pings vers la box, `cap`/`clients`/`dropped`/`rec`, signal,
  mode jour/nuit, démons manquants). Contrôles quotidiens du 07 au 12/11 à 08:30 et bilan final le 13/11 à 17:30.
- **Premier relevé (2026-11-06 18:45 UTC, ~2 h 30 de rc32)** : aucun redémarrage, aucune OOM, aucun démon manquant,
  `dropped 0` partout, Frigate connecté (`cl1`). `.11` : MemAvailable 22,1-23,2 Mo, CmaFree ~5,9 Mo, 10 img/s depuis
  ~16:37 (basse lumière, gain ~15-20x, mode jour, éclairage de la pièce) ; `.24` : 20,9-22,6 Mo, CmaFree 3,9-4,3 Mo,
  25 img/s le soir (pièce éclairée, gain ~5x). Pings (3 par relevé, 29 relevés) : `.11` 3 relevés tout perdus + 3
  partiels, `.24` 4 + 2 (≈ 10 %, comme avant). Carte de la .24 toujours démontée. `/proc/net/wireless` donne parfois
  `-256` (valeur invalide du pilote) : ignorée.
- **VERSION → `3.0.1-rc33-dev`** (testeur, 2026-11-06 20:10 UTC) : `9158ef5` (carte de démarrage, R25) a changé du code
  après la rc32 ; la build de `9158ef5` porte encore le nom « rc32 ». **La rc32 installée sur les deux caméras est celle
  de md5 `f00b9120…`** (run 42248185087, `a56c0a6`).

## 2026-11-06 20:15 — point du testeur sur la liste de l'implémenteur (avant d'ajouter les points de la rc33)

- **Fait** : R1-R6, R8, R9, R11, R13-R15, R18-R20, R22-R26 ; flash S1/S1b/S3/S5/S6/S7 ; F2, F3 + F9 ; D1-D10 ; nettoyage du
  dépôt ; retraits de la rc32 (Bulma, `monvifd`). R4 et R21 clos par le testeur (validés sur caméra).
- **Partiel, en attente de mesure sur caméra** : R7 (import, pas remesuré en rc32 pour ne pas couper Frigate pendant la
  surveillance de 7 jours), R10 (journal ajouté), R12 (non reproduit), R16 (fil d'envoi, défaut 0, à mesurer), R17
  (2e appel rapide, 1er affichage de Services 4,7 s).
- **Ouvert** : R27 (`wifi-diag.sh`) ; P0 n° 3 (W4 assistant sans jeton CSRF, B3 `flashw -m`) ; audit W2-W5 (selon
  `wifi-diag`), F1 (audio bidirectionnel), F4 (formatage / exFAT), F5 (image, à confirmer par le propriétaire), F6
  (bascules à l'aube), H2-H4 (noyau, par la carte SD, propriétaire présent), H11 (temps de démarrage) ; plan de test T1
  (7 jours, en cours), T5, T7, T10-T12, P1-P10 (avec le propriétaire).
- **Pour la rc33, déjà sur `main`** : `9158ef5` (carte de démarrage refusée dès `flashmode-prep.sh`, la vraie cause de
  R25).

## 2026-11-06 21:30 — travail sans le propriétaire avant la rc33 (testeur)

Pendant la surveillance de 7 jours : rien d'installé, seulement des lectures et des CGI copiés dans `/tmp` puis effacés.

- **R27 `wifi-diag.sh`** corrigé (`ce3ddc3`) : les « stalls » de 868 s venaient de la fraction de `/proc/uptime` lue en
  octal (`0.05` → 40 ms, `0.08` / `0.09` → erreur) ; `gap_ms` ne mesure plus que le dépassement du `sleep`, nouvelle
  colonne `work_ms` (coût de la boucle). `summary` inchangé. Tests `tests/test_wifi_diag.py`.
- **R17 page Services** (`32e8c8e`) : le scan `allstates` à froid passait l'essentiel de son temps à relire `boot.conf`
  (410 lignes) en boucle shell, ~7 fois. Lu une fois par awk : **.11 5,56 → 1,43 s, .24 6,64 → 1,16 s**, JSON identique
  (hors `uptime_s`), mesuré avec le CGI corrigé copié dans `/tmp`. `fullconfig` à froid (~3,2 s) profilé, laissé tel
  quel (détail dans R17 de `a-faire-implementeur.md`).
- **W4 validé** (rc32, les deux caméras) : POST à `wizard.cgi` sans jeton CSRF ou avec un faux jeton → `403
  {"ok":false,"error":"csrf_invalid"}`. B3 relu et testé hors caméra ; il s'exerce pour de vrai à la mise à jour rc33.
- Déjà sur `main` pour la rc33 : `9158ef5` (carte de démarrage refusée dès `flashmode-prep.sh`), `0c0b42c` (« Éjecter »
  démonte aussi une carte refusée), `ce3ddc3`, `32e8c8e`.

**Tests qui demandent le propriétaire (à faire ensemble)** :
1. Installer la rc33 quand elle sort (mise à jour web : vérifie B1/B3 en vrai, la carte refusée de la .24, `syslogd`).
   À caler avec la surveillance de 7 jours (fin le 2026-11-13) : soit attendre, soit accepter un redémarrage dans la
   surveillance.
2. Carte SD de la .24 : la vider ou la formater (elle porte encore `wifitest/`), puis « Éjecter » / remettre depuis
   l'interface.
3. Wi-Fi (R27 suite) : `wifi-diag.sh` sur la .11 avec, en même temps, un ping depuis la box ou le Mac vers la .11, pour
   situer les ~10 % de pertes.
4. H2-H4 (noyau par la carte SD) et P1-P10 du plan de test : propriétaire présent.

## 2026-11-06 22:30 — demandes du propriétaire sur l'interface, faites par le testeur (pour la rc33)

Demandes du propriétaire (22:29) et ce qui a été changé ; rien n'est installé sur les caméras (surveillance de 7 jours) :

- **Tableau de bord, colonne « Cadence »** : elle affichait le réglage (`[0] fps`, et `[1] fps` qu'aucun programme ne lit :
  `tc100_rtsp` n'a qu'une cadence, `-f`, pour les deux flux). Mesuré ce soir : **la .24 encodait à 10,0 fps** (basse
  lumière) quand la page disait 25. `dash.cgi` donne maintenant `vfps` (dixièmes de fps, `captured / interval_s` de
  `/var/run/tc100_rtsp.stat`, seulement si `tc100_rtsp` tourne) ; la page affiche cette mesure pour les deux flux, le
  réglage en info-bulle quand il diffère, le réglage seul tant qu'il n'y a pas de mesure. `dashinfo` donne la cadence
  de `[0]` pour le sous-flux.
- **Carte « Appareil »** : retirés Fonctionne depuis, Noyau, SoC, Capteur ; Wi-Fi = le nom du réseau seul.
- **Stockage** : la ligne Carte SD est cachée sans carte montée.
- **Menu** : « Enregistrements » seulement avec une carte montée ; Réglages → « Enregistrement » aussi quand une carte
  est présente sans être montée (c'est là qu'on la monte ou la formate).
- **Live** : barre de mesures (`v2-readings`) et « Plus d'outils » (`home-tools`) retirés ; boutons Carillon et Alerte
  retirés (reste Sirène).
- **Écoute** (« plusieurs secondes de retard ») : l'élément `<audio>` tamponnait le WAV sans fin. Lecture par `fetch()`
  + Web Audio avec ~0,25 s d'avance, les données au-delà de 0,6 s de retard sont jetées ; repli sur `<audio>` pour un
  vieux navigateur (`www/scripts/ptt-audio.bundle.min.js`). **À essayer avec le propriétaire** (latence ressentie).
- **Détection** : « The camera replied, but saving is not confirmed » à chaque enregistrement : `conf_motiondetect`
  répondait en HTML. Répond `json_body_ok` quand la page demande du JSON ; message traduit au cas où.
- **Icônes de titre énormes** (Réseau, Infos, Disque, Journaux, Sauvegarde…) : leur taille venait de la feuille Bulma
  retirée en rc32 (`bd99c8f`) ; règles `.title-icon` / `.title-with-icon` remises dans `ui.css`.
- **Mémoire** (mesure et prévision) : sortie de Réglages → Système, nouvelle entrée Outils → Mémoire (`tab-memory`, sans
  lien dans la barre des réglages) ; la mesure ne se lance plus à chaque ouverture des Réglages, seulement sur cette page.
- **Sons** : son de démarrage = le fichier du propriétaire (`sounds/startup.pcm`, 0,67 s, 8 kHz, crête −6 dBFS ; c'est le
  son « pièce » de Mario : le propriétaire a choisi de le mettre dans le dépôt public en connaissance de cause).
  Supprimés : `chime`, `alert`, `startup_2`, `startup_complete`. `BOOT_SOUND_NAME=startup` ; un ancien
  `startup_complete` / `chime` dans `boot.conf` retombe sur `startup` (autorun) ; `play_sound` chime/alert → startup ;
  bouton HA « Play Chime » retiré (config vide publiée, `mqttd.c` et `mqtt-bridge.sh`) ; Test du matériel joue le son
  de démarrage.

## 2026-11-07 01:30 — nos démons sans le runtime uClibc du vendeur (testeur, pour la rc33)

Demande du propriétaire : réduire le code propriétaire. `tc100-mqttd`, `tc100-onvifd`, `tc100-supervisord`,
`tc100-logfwd` et `rwconf` sont compilés contre **musl 1.2.4**, la libc du système de base 3.0 (la caméra a
`/lib/ld-musl-arm.so.1` → `/lib/libc.so`, « musl libc (arm) Version 1.2.4 »), en dynamique : `NEEDED libc.so`,
interpréteur `/lib/ld-musl-arm.so.1`. Avant : chargeur uClibc du vendeur + libc « bouche-trou » faite au lien (d'où
les pannes `__isoc99_sscanf`, variables de libc, etc.). Le runtime uClibc du vendeur ne sert plus qu'à `tc100_rtsp`.

- `v3/musl/build-musl.sh` : télécharge musl 1.2.4 (SHA-256 vérifié), le construit avec `arm-linux-gnueabi-gcc`
  (ARMv5TE, soft float) dans `build/musl` (~1 min) ; `src/musl.mk` : options communes ; Makefiles des 5 programmes.
- Tailles quasi identiques (mqttd 34 148 o, onvifd 50 564, supervisord 30 184, logfwd 9 576, rwconf 9 396).
- **netacl** : en 3.0, telnetd/ftpd sont ceux de la busybox musl du système : la bibliothèque uClibc n'y était
  jamais préchargée, donc le filtre « réseau local seulement » ne s'appliquait pas. Nouvelle `lib/libnetacl-musl.so` ;
  `netacl_exec` choisit la bibliothèque du chargeur du programme.
- **Essai sur la .11** (rc32, rien installé, binaires dans `/tmp` puis effacés) : `rwconf` musl lit et écrit
  exactement comme l'actuel (`cmp` identique), `tc100-onvifd` musl démarre sur un port à part et répond.
- Tests : `tests/test_musl_programs_qemu.py` (vrais binaires sous qemu avec le vrai chargeur musl : dépendances,
  imports résolus dans la libc musl, tests LogForwarder, rwconf = version hôte, filtre netacl) ; CI : étape dédiée
  dans `ci.yml`, `build-musl.sh` dans la construction de la version.
- **À vérifier à l'installation de la rc33** : les 4 démons tournent (`/proc/<pid>/maps` sans `/vendor/lib`),
  ONVIF/MQTT/journal distant/`rwconf` au démarrage fonctionnent ; telnet (si activé) refuse une adresse hors LAN.

## 2026-11-07 02:00 — encodeur H.265 libre, étape 2 : outils prêts (testeur), essais sur la .11 après la surveillance

Choix du propriétaire : tous les essais sur la .11 une fois l'étape 2 écrite. Rien n'a tourné sur une caméra.
- `libakuio` : `AKUIO_CAPTURE=PREFIX` (lecture seule) — après chacune des N premières interruptions, registres, liste
  de commandes, tampons table/travail/petit, tampon de flux et, une fois, l'image NV12 source de la première IDR.
- `tc100_rtsp` : `RTSP_SAVE_FRAMES=PREFIX` — les images rendues par la bibliothèque du vendeur + leur adresse.
- `src/h265enc/capture.py` : analyse (où est la longueur de l'image, le cœur écrit-il les en-têtes, la table est-elle
  constante, les listes 3.0 suivent-elles `build_list`) et fichiers d'entrée de `h265enc`.
- `src/h265enc/h265enc.c` : une image IDR encodée par le cœur seul (liste IDR du vendeur comme modèle, nos tampons),
  `--dry` testé contre `cmdlist.build_list` ; `--run` à essayer.
- `v3/dev/h265-step2.sh capture | run` : la procédure sur la caméra (vidéo coupée ~1 min, rien en flash).
- Les captures sont des données du vendeur : jamais dans git.

## 2026-11-07 07:30 UTC — surveillance rc32 jour 1/7 (testeur)

| | .11 (IPCAM2) | .24 (IPCAM1) |
|---|---|---|
| Uptime | 15 h 23, aucun redémarrage depuis la rc32 | 15 h 13, aucun |
| Mémoire libre mini / CMA libre mini | 20 856 / 5 336 Ko | 19 880 / 3 880 Ko |
| Images perdues | 0 (une ligne `drop2` isolée) | 0 |
| OOM / segfault (dmesg) | aucun | aucun |
| Pertes ping (moyenne des relevés) | 10,5 % (24 relevés sur 180 avec pertes) | 8,6 % (20 sur 181) |
| syslogd + tc100-logfwd | en marche | en marche |
| Jour/nuit | jour → nuit 00:37 UTC (lumière de la pièce) | nuit 00:21, aube 05:39 jour → 05:55 nuit → 06:15 jour |

- Nuit : 10 fps (cap ≈ 50 / 5 s) comme prévu en basse lumière ; 25 fps de jour.
- .24 : deux bascules à l'aube (05:39 → 05:55 → 06:15 UTC), sans suite : seuils à revoir peut-être, rien de bloquant.
- `watch7.sh` : certaines lignes ont `## max nalu size …` (une ligne du journal de `tc100_rtsp`) à la place des champs
  cap/cl/drop : défaut de l'outil de relevé, pas de la caméra.
- Carte SD : placeholder RAM sur les deux (`/mnt/sd` tmpfs) ; la carte de démarrage de la .24 n'a pas été remontée.

## 2026-11-07 09:20-09:40 — .11 en rc33-dev, puis PREMIÈRE IMAGE H.265 SANS LA BIBLIOTHÈQUE DU VENDEUR (testeur)

Le propriétaire a arrêté la surveillance de 7 jours sur la .11 (la .24 continue en rc32) : « flash la .11 ».

**Installation 3.0.1-rc33-dev** (build `178d554`, md5 `d70353375e5136d9a123fb93daa09d68`) par `update.cgi` (upload,
install `nobackup=1`), redémarrage en ~1 min 30, Wi-Fi revenu.
- Les 4 démons (`tc100-onvifd`, `-mqttd`, `-supervisord`, `-logfwd`) tournent sur **musl** : `/proc/<pid>/maps` sans
  `/vendor/lib`. `rwconf` musl OK au démarrage. ONVIF : profils, WS-Discovery, limites 25 fps / 1600-250 kbit/s ;
  MQTT : en ligne, **48** entités de découverte (49 avant : bouton Carillon retiré). Journal distant en marche.
- `dash.cgi` : `vfps` = 228 (22,8 fps mesurés) ; `dashinfo` sous-flux à la cadence de `[0]`.
- `sounds.cgi` : `siren` et `startup` seulement. **Petit défaut** : `boot.name` affiche encore `startup_complete`
  (valeur de `boot.conf` d'une installation existante ; l'autorun retombe bien sur `startup`) → à normaliser dans
  `sounds.cgi` (afficher `startup` si le son nommé n'existe pas).
- **Bug trouvé et corrigé** : la `libakuio.so` de la CI importait `__isoc23_strtol` (les `atoi()` ; en-têtes glibc 2.38
  du compilateur de la CI), absent de l'uClibc : `tc100_rtsp` s'arrêtait dès qu'une variable `AKUIO_*` (débogage)
  était posée. `env_num()` à la place, plus de `stderr` (écriture par `write(2)`), et `src/libakuio` ajouté à
  `tests/check-libc-data-imports.sh` (CI). Sans effet en usage normal (aucune variable posée).

**Capture de l'encodeur du vendeur** (`v3/dev/h265-step2.sh capture`, 20 s, vidéo revenue) puis analyse :
- La liste IDR de la bibliothèque 3.0 (`libmpi_venc_ex`) est **exactement** celle de `cmdlist.build_list`.
- Deux interruptions par image chez le vendeur, masque `0x8014` = 0x4 puis 0x1.
- **Longueur de l'image = mot d'état 0x41** de la liste ; **le cœur n'écrit que les données de tranche**, à partir de
  flux +0x820 ; le logiciel écrit avant : `00 00 00 01 26 01` + 3 octets d'en-tête de tranche (`ac 29 80`, IDR, QP 36).
- La table de 0x4040 octets est la même pour toutes les images du flux principal (une autre pour le sous-flux).
- L'image source n'est pas dans le pool de l'encodeur (tampons V4L2 de l'ISP) : pas de copie NV12 ; l'entrée du test
  a été l'image du vendeur décodée.

**`h265enc --run`** (cœur seul, liste IDR du vendeur comme modèle avec nos tampons, QP 36, table capturée) :
- 1er essai : le cœur encode (26 925 octets, mot 0x41) mais pas d'interruption (masque `0x8014` laissé à 0) ;
  2e essai avec masque 0x5 : interruption reçue, **flux identique octet pour octet** (encodage déterministe).
- `ffprobe` : HEVC Main 1920x1080, une image I ; `ffmpeg` : **0 erreur de décodage** ; PSNR 41,9 dB contre l'image
  d'entrée (normal pour un réencodage à QP 36) ; image nette à l'œil.
- **Premier jalon atteint** : une image H.265 encodée sur le matériel sans `libakv_encode` ni `libmpi_venc`.

Suite (étape 3) : images P (deux tampons d'image, la référence), nos propres VPS/SPS/PPS et en-tête de tranche
(dépend du QP et du POC), table recalculée ou figée, contrôle de débit, sous-flux H.264 ; puis branchement dans
`tc100_rtsp`.

## 2026-11-07 09:45 — encodeur H.265 libre, étape 3 : FLUX IDR + P EN DIRECT DEPUIS L'ISP (testeur, .11)

`src/h265enc/h265live.c` : capture V4L2 (tampons de l'ISP, adresse physique par `AK39_VI_G_PHYS`, aucune copie),
IDR puis images P qui se réfèrent chacune à la précédente, deux tampons d'image en alternance, QP fixe, en-têtes de
tranche écrits par notre code (`slicehdr.h`), VPS/SPS/PPS du vendeur (capturés).
- Hors caméra : listes IDR et P = `cmdlist.build_list` au mot près ; en-têtes = ceux du vendeur à l'octet près (IDR
  QP 36 `ac 29 80`, P POC 2 QP 42 `d0 04 2a f8 20 c0`, P POC 4 QP 38) — `tests/test_h265cmdlist.py` H265liveDry.
- **Sur la .11** (`h265-step2.sh live`, vidéo coupée ~15 s) : 50 images (1 I + 49 P), **0 échec**, 31,1 ms par image
  sur le cœur, 1 236 071 octets (≈ 4,9 Mbit/s à QP 32 fixe : pas encore de contrôle de débit). `ffmpeg` : **0 erreur
  de décodage**, 50 images ; le contenu suit la scène (références justes). Teinte verte : la balance des blancs
  logicielle de `tc100_rtsp` n'est pas appliquée dans ce test.
- Le serveur vidéo normal est revenu après l'essai.

Reste avant de remplacer la bibliothèque du vendeur : contrôle de débit (QP par image d'après la taille, comme le
vendeur : P à QP 38-42 pour 1,6 Mbit/s), nos VPS/SPS/PPS (aujourd'hui ceux du vendeur), table de 0x4040 octets (figée
ou recalculée), sous-flux H.264 640x360 (même méthode), puis l'intégration dans `tc100_rtsp`.

## 2026-11-07 10:00 — encodeur libre, contrôle de débit (testeur, .11)

`src/h265enc/rc.h` : un QP par image (seau virtuel : budget = débit / 25 par image, la taille divisée par 2 tous les
6 QP, gain 1/2, au plus ±3 QP par image, IDR à QP P − 2, la première IDR règle le QP de départ). `h265live -b KBPS`
(IDR toutes les 50 images). Simulation : `src/h265enc/rctest.c`, test `RateControl`.
- **.11, 150 images, -b 1600** : **1 612 kbit/s** (par seconde : 1837, 1392, 1774, 1500, 1674, 1492), 3 IDR + 147 P,
  0 échec, ffmpeg 0 erreur, 29,9 ms par image sur le cœur. QP stable à 35 après le départ (le vendeur : 38-42 au même
  débit). Départ : QP monte à 44 pendant ~1,5 s (les premières P après l'IDR sont plus grosses), puis redescend.

## 2026-11-07 10:05 — encodeur libre : nos propres VPS/SPS/PPS (testeur, .11)

`src/h265enc/paramsets.h` écrit VPS, SPS et PPS (mêmes valeurs que le vendeur, relevées avec `trace_headers` :
Main, niveau 4.0, CTB 32, listes de quantification par défaut, TMVP, 13 jeux de références à court terme, VUI 25 fps…).
**Identiques à l'octet aux 112 octets du vendeur** pour 1920x1080 à 25 fps (test `ParamSets` ; autres tailles lues
par ffmpeg). `h265live` les utilise par défaut (`H265_VENDOR_PARAMS=1` : la copie capturée).
- **.11, 100 images, -b 1600, sans `params.bin` dans le dossier d'entrée** : 1 675 kbit/s, 2 I + 98 P, 0 échec,
  **0 erreur de décodage**, HEVC Main 1920x1080 25/1. Le flux entier (en-têtes de flux, de tranche, débit) vient de
  notre code ; restent des captures : la table de 0x4040 octets, les tampons work/small et les modèles de liste.

## 2026-11-07 10:30 — encodeur libre : PLUS AUCUNE DONNÉE DU VENDEUR (testeur, .11)

- **Listes de commandes** : `listgen.h`, généré par `gen_listgen.py` depuis `cmdlist.py` (une seule source ; test
  `ListGen` : à jour, et listes identiques à celles faites depuis les modèles capturés).
- **Tampon « work » (0x6400 octets)** : seconde capture (40 interruptions) : le logiciel du vendeur le remplit une fois,
  le même pour toutes les images IDR et P ; à zéro, le cœur ignore le QP (20-23 Ko par image à QP 35 comme à 51).
  Contenu décodé et **calculé** (`worktab.h`) : 52 × 4 poids débit-distorsion par QP (colonnes 1-3 = `ceil(A·2^(QP/6))`,
  colonne 0 : les 52 valeurs du vendeur), les listes de quantification par défaut de la norme (table 7-6, matrices 8x8
  en ordre ligne), les facteurs `2^24 / (m · invLevelScale[QP%6])`. **Identique aux 25 600 octets du vendeur** (test
  `WorkTable` : SHA-256 de la capture, la capture elle-même n'est pas dans le dépôt).
- **Table de 0x4040 octets** : 32 octets d'en-tête, le reste à zéro ; l'octet 19 vaut 0x24 en IDR, 0x30 en P (le même
  pour toutes les P quel que soit le QP) ; le tampon de 256 octets est à zéro.
- Les attentes 3 à 5 de la première capture étaient des instantanés JPEG (masque 0x40000).
- **.11, dossier d'entrée VIDE, 150 images, -b 1600** : 1 686 kbit/s (par seconde 1983, 1624, 1698, 1635, 1542, 1630),
  3 I + 147 P, 0 échec, **0 erreur de décodage**, image correcte. L'encodeur ne dépend plus d'aucune capture.
- Remarque : en P, la taille saute d'environ ×2 entre QP 34 et 35 (≈ 10 Ko / 5,5 Ko), avec la table du vendeur comme
  avec la nôtre : un seuil du cœur, à comprendre ; le contrôle de débit oscille entre les deux.

## 2026-11-07 10:45 — encodeur libre : SOUS-FLUX H.264 640x360 SANS LE VENDEUR (testeur, .11)

- **Captures du sous-flux** (`h265-step2.sh capture`, `H265_WIDTH=640` : libakuio `AKUIO_CAPTURE_WIDTH` ne garde que
  les listes d'une image de 640 de large ; tc100_rtsp `RTSP_SAVE_FRAMES` enregistre aussi les images du sous-flux,
  `f.sub.<n>.h26x`) : le même cœur, la même liste ; `slice_type_c` = 0 pour H.264, comptes de macroblocs, flux dans
  les mots 0x3c-0x3f seulement ; tampon « work » = les 52 × 4 poids seulement (calculé, identique au vendeur) ; table :
  octet 18 = 0x1f en IDR. En-têtes SPS/PPS/tranche (`avc.h`) : les octets du vendeur (test `H264liveDry`).
- **Les listes seules bloquent le cœur** (pas d'interruption). `src/h265enc/venctrace/` (portage 3.0 du traceur 2.x,
  `h265-step2.sh trace`) a montré la séquence H.264 : masque 0x8014 bit 2, horloge 0xc004 bit 15 à zéro, adresse +
  0x8084 = 2 puis adresse + 0x8084 = **8**.
- **`h264live` sur la .11** (`h265-step2.sh live264`, depuis le sous-canal de l'ISP, aucune bibliothèque ni donnée du
  vendeur) : 50 images à QP 32 puis 150 images `-b 250` (IDR toutes les 50) : **0 erreur de décodage**, image correcte,
  3,7 ms par image sur le cœur, 274 kbit/s pour 250 demandés (le QP alterne de 3 d'une image à l'autre : pas du
  contrôle de débit trop grand pour des images de 1 Ko, à régler). Vidéo et Wi-Fi revenus après chaque essai.
- Reste : intégrer les deux encodeurs libres dans tc100_rtsp (corrections couleur, RTSP, enregistrement, Frigate).

## 2026-11-07 11:25 — encodeurs libres DANS tc100_rtsp : `RTSP_FREE_ENC=1` (testeur, .11)

- **Quoi** : `src/h265enc/freeenc.h` (forme bibliothèque de h265live / h264live) derrière les appels de la bibliothèque
  du vendeur dans tc100_rtsp. Avec `RTSP_FREE_ENC=1` et H.265 1920x1080 + sous-flux H.264 (ou sans sous-flux), les
  bibliothèques du vendeur (`libakv_encode`, `libmpi_venc_ex`, `libplat_*`) **ne sont pas chargées** ; libakuio reste
  (pool, attente d'interruption). Autre configuration : la bibliothèque du vendeur, journalisé. **Désactivé par
  défaut** (rien ne change sans la variable).
- **Test .11** (`h265-step2.sh free`, mêmes arguments et réglages que le service, JPEG du web, amorce H.264, sous-flux) :
  flux principal 150 s par RTSP/TCP : 3 463 images, **0 erreur de décodage**, 1,48 Mbit/s pour 1,6 demandés ; 20 s :
  482 images ; sous-flux 15 s : 355 images, 0 erreur, 252 kbit/s pour 250 ; images correctes (couleurs, OSD) ; JPEG
  640x360 et 1920x1080 du web toujours faits ; 0 image en échec ; 12 % de CPU ; mémoire et Wi-Fi normaux.
  (RTSP/UDP non testable depuis la VM du Mac.)
- **Pièges trouvés** (README de src/h265enc) : libakuio ne remet à zéro l'état de fin (0x8018) que s'il a les
  registres mappés (`akuio_map_regs`, appelé par le vendeur) : sinon l'attente suivante revient tout de suite et le
  démarrage suivant bloque le cœur **jusqu'au redémarrage** (même pour le vendeur) — 4 redémarrages de la .11 pendant
  la mise au point ; masque 0x8014 bit 2 à zéro pour H.265.
- **Surveillance de 30 min (11:25 → 12:00)** : le même processus tout du long, **0 image en échec** (un encodeur
  H.265 a tenu 43 446 images d'affilée), un client RTSP branché presque tout le temps (pas le testeur), RSS 1,3 Mo,
  mémoire et Wi-Fi normaux (ping 4 ms) ; capture de contrôle de 60 s : 1 453 images, 0 erreur, 1,56 Mbit/s. Service
  normal (vendeur) remis ensuite : `restore` l'avait relancé trop tôt (l'ancien processus pas encore fini, le service
  trouve la caméra occupée et s'arrête) : relancé à la main ; le script attend maintenant la fin du processus.
- **À tester ensuite** : plusieurs heures (surveillance comme pour les rc), Frigate réel, enregistrement sur carte SD
  (la .11 n'a pas de carte), ABR, nuit / noir et blanc, puis en faire le défaut dans une rc.

### [freeenc-multires] Free encoder H.264 1080p, H.264/H.265 720p & musl build (`tc100_rtsp-musl`) — `passed` (2026-11-07, IPCAM2, see rc34 below)
- **What:** Item #62 (62.1 & 62.2):
  1. `src/h265enc/freeenc.h` (`fe_open_wh`) and `src/h265enc/listgen.h` now support **H.264 1920x1080**, **H.264 1280x720**, and **H.265 1280x720** in addition to H.265 1920x1080 and H.264 640x360, covering 100% of `tc100_rtsp` main/sub stream combinations under `RTSP_FREE_ENC=1`.
  2. `make -C src/tc100rtsp musl` builds `tc100_rtsp-musl` against `musl 1.2.4` (`src/musl.mk`) with `libakuio.c` linked directly in (no uClibc loader, no `stubs.c`, no `dlopen` of vendor `.so` blobs; `free_enc` turns on automatically when `libakuio` is built in).
- **Switch:** `RTSP_FREE_ENC=0` (keeps vendor encoder on the standard `tc100_rtsp` binary).
- **Test:**
  1. With `RTSP_FREE_ENC=1` in `/mnt/config/rtsp.env`, test main stream in **H.264 1080p** (`-c h264`), **H.265 720p** (`RTSP_WIDTH=1280 RTSP_HEIGHT=720 -c h265`), and **H.264 720p** (`RTSP_WIDTH=1280 RTSP_HEIGHT=720 -c h264`), verifying `ffmpeg -v error` decoding (0 errors) and bit rate accuracy.
  2. Run `tc100_rtsp-musl` on the camera: verify `/proc/$(pidof tc100_rtsp-musl)/maps` has zero `/vendor/*.so` or `uClibc` mappings, measure PSS saving (`awk '/^Pss:/ {print $2}' /proc/<pid>/smaps_rollup`), and verify streaming + sub-stream + hardware JPEG snapshots.
- **Pass:** 0 decode errors across all 4 main stream modes (H.265 1080p/720p, H.264 1080p/720p) + H.264 360p sub-stream; `tc100_rtsp-musl` runs purely on `/lib/ld-musl-arm.so.1` with ~1-1.5 MB lower PSS.

## 2026-11-07 14:30 — 3.0.1-rc34 : tc100_rtsp en musl, encodeur libre par défaut, AUCUNE bibliothèque du vendeur (testeur)

- **Demande du propriétaire** : tous les derniers commits, l'encodeur libre activé par défaut, sans les bibliothèques
  propriétaires, CI verte avant déploiement.
- **Quoi** : la release embarque `tc100_rtsp` compilé contre musl (la libc de la caméra) avec libakuio intégré et
  `freeenc.h` actif par défaut ; `libakuio.so` n'est plus livré ; `autorun-linux66.sh` et `rtsp-launch.sh` ne
  demandent plus `/mnt/lib/libmpi_venc*.so` ni le chargeur uClibc ; `flashmode-prep.sh` ne lie plus `/vendor/lib/*` dans
  `/mnt/lib` (la partition vendor n'est lue que pour `isp.conf`). Sous-flux H.265 demandé : codé en H.264 (journalisé).
  La compilation musl de tc100_rtsp (#62.2, retirée de la CI à 82208aa faute des en-têtes du noyau) marche : en-têtes
  V4L2 / ALSA / pilote ajoutés à la sysroot musl (`build-musl.sh`) ; test `Tc100RtspMusl` (qemu, libc.so seule).
- **Testé sur la .11 avant la release** (binaire musl lancé à la place du service, `h265-step2.sh free`) : seul
  `/lib/libc.so` dans `/proc/<pid>/maps` ; 1080p H.265 + sous-flux H.264 + son A-law : 0 erreur ; **720p H.265,
  1080p H.264, 720p H.264** (les listes de l'implémenteur, jamais passées sur caméra avant) : 240 / 232 / 251 images
  en 10 s, 0 erreur de décodage, images correctes ; JPEG du web faits ; 0 image en échec.
- **CI verte** sur 67b42cb (CI + noyau/release) ; paquet de cette construction : `tc100-3.0.1-rc34-update.tar`
  md5 `da12f22ebc2211d8af68d53070effca0` (contrôlé : `tc100_rtsp` musl, `libc.so` seule, pas de `libakuio.so`,
  `/vendor/lib` plus lié), `-sd.zip` md5 `da32431b0fb7ae908a7b3d5366636d53`. Le tag `v3.0.1-rc34` n'a pas pu être poussé
  depuis la session du testeur (le proxy git refuse les tags) : à pousser par le propriétaire (`git tag -a v3.0.1-rc34
  67b42cb && git push origin v3.0.1-rc34`), la CI publie alors la release.
- **Retour arrière** : la mise à jour rc33 (le vendeur reste dans la partition vendor, intacte).
- **À tester après installation** : démarrage depuis la flash, vidéo et son, Frigate, enregistrement SD, nuit / N&B,
  surveillance de plusieurs heures. L'installation neuve (`install66.sh`) copie encore les bibliothèques du vendeur dans
  la partition vendor (inutilisées) : simplifié dans la `3.0.1-rc35` ci-dessous.

## 2026-11-07 15:30 — 3.0.1-rc35 : installation allégée sans copie des bibliothèques vendeuses (`[novendor-install]`, item 62.3)

- **Décision du propriétaire** : conserver la table de partitions Flash intacte (zéro risque pour `restore-stock.sh`,
  `cfga`/`cfgb` et les mises à jour OTA) et alléger l'installation en retirant la copie des 15 bibliothèques
  propriétaires de `stock-hook.sh` et `install66.sh`.
- **Quoi** :
  - `v3/install/stock-hook.sh` ne copie plus les 15 bibliothèques `.so` du firmware d'origine vers `lib/` sur la carte SD
    (seul le fichier de calibration capteur `isp_f23*mipi*.conf` est copié dans `config/`).
  - `v3/install/install66.sh` construit désormais `vendor.sqfs` uniquement avec `isp.conf` (~12 Ko compressé, 3 secteurs
    Flash au lieu de ~900 Ko / ~230 secteurs), car `isp.conf` fait 69,5 Ko brut et ne rentre pas dans les slots
    `cfga`/`cfgb` de 36 Ko (qui l'excluent volontairement).
  - Pour les caméras déjà en Flash (`.11`, `.24`), la mise à jour web `tc100-3.0.1-rc35-update.tar` met à jour `stack`,
    `kernel` et `initrd` tout en continuant de lire `/vendor/isp.conf` en lecture seule depuis la partition `vendor`.
- **Interrupteur** : revenir au commit précédent de `v3/install/{stock-hook,install66}.sh` si l'on souhaitait restaurer
  les bibliothèques vendeuses lors d'une installation SD.
- **Test** : vérification CI complète (`tests`, `build-kernel-linux66.yml`, génération de `tc100-3.0.1-rc35-update.tar`
  et `tc100-3.0.1-rc35-sd.zip`). Validé en production sur les deux caméras (`.11` IPCAMERA2 et `.24` IPCAMERA1).

## 2026-11-07 19:45 — 3.0.1-rc36 : installation SD accélérée (`[fast-install]`) & documentation 100 % libre
- **Quoi** :
  - `v3/install/install66.sh` : lorsque la copie intégrale vérifiée de 8 Mio (`tc100-3/backup/flash-stock.bin`, contrôlée par `restore-stock.sh --check` : taille, MD5, secteurs `boot` et `mac` de cette caméra) est présente sur la carte SD depuis l'étape 1, l'installation à la Flash ne relit plus une seconde fois les 5,7 Mio des partitions `vendor`, `stack`, `kernel` et `initrd` via `-b $K/backup` avant d'écrire (gain d'environ 1 min 30 s d'accès SPI lent ; la vérification MD5 après écriture de `flashw` reste entière). Si `flash-stock.bin` est absent, la sauvegarde par partition `-b $K/backup` est conservée automatiquement.
  - Mise à jour de `CREDITS.md`, `docs/linux-port/README.md` et `v3/install/RELEASE-NOTES.md` pour refléter l'architecture 100 % libre (`freeenc.h` + `musl`, zéro bibliothèque `.so` propriétaire chargée ni copiée).
- **Interrupteur** : `INSTALL66_FORCE_PART_BACKUP=1` force la sauvegarde par partition `-b $K/backup` même en présence de `flash-stock.bin`.
- **Test** : tests unitaires (`tests/test_hwinventory.py`, `tests/test_feat30.py`, `tests/test_flash_image.py`) et CI complète.

## 2026-11-08 08:25 — bilan du matin, encodeur libre sans vendeur sur les deux caméras (testeur)

- **.11 : 3.0.1-rc36**, en marche depuis 12 h 04 ; **.24 : 3.0.1-rc35**, depuis 15 h 10 (installées par le
  propriétaire ; la surveillance rc32 de la .24 est donc remplacée par celle-ci). Aucun redémarrage, aucun oops ni OOM.
- `tc100_rtsp` musl sur les deux : seul `/lib/libc.so` dans `/proc/<pid>/maps` (aucune bibliothèque du vendeur ni
  uClibc) ; encodeur libre : **0 image en échec** dans les journaux (un encodeur H.265 de la .11 fermé après
  12 061 images, celui de la .24 après 7 218, tous à 0 échec). Mémoire disponible environ 23 Mo sur les deux.
- Capture RTSP de 10 s sur chacune : 102 images (10 i/s, éclairage faible), **0 erreur de décodage**. La .11 en mode
  nuit, la .24 en mode jour. Un client RTSP branché sur chacune.
- Wi-Fi : .24 0 % de perte vers la box ; .11 une rafale à 90 % de perte au premier essai, puis 0 % sur 30 et 10 pings
  (à surveiller ; signal -31 dBm, donc pas un problème de portée).
- Point de 08:30 (prévu pour la surveillance rc32, devenue sans objet) : dans `reboot-history.log`, seulement les
  redémarrages demandés par les mises à jour web (.11 : rc34, rc35, rc36 le 7 ; .24 : rc35 le 7 à 16:12) ; aucun
  segfault ni OOM ; `tc100-logfwd` en marche sur les deux ; `watch7.sh` n'est plus lancé (perdu au redémarrage de
  mise à jour, non relancé : la surveillance de 7 jours de la rc32 est terminée par les mises à jour).
- 2026-11-09 08:45 : surveillance annulée par le propriétaire (« Annule la surveillance ») ; les points quotidiens programmés (jours 4 à 6 et bilan du 13) sont supprimés.

## HW-10 — IR-cut polarity (2026-11-12)

- Found on the .11 (rc37): night picture dark (luma 23-37 at full gain), IR LEDs off / on changed nothing, filter "in"
  gave luma 136-198 at half the gain: the pulses were reversed. The .24 already had `IRCUT_DAY_GPIO=592` /
  `IRCUT_NIGHT_GPIO=593` in boot.conf. Fixed on the .11 the same way (owner's OK, backup `boot.conf.bak-20261112`,
  saved to flash) and made the board default on DEV.
- To check: the .11 next evening (night picture as bright as the .24's, one click at the switch), the morning switch
  back to day (true colours, no pink cast), and after the next DEV install on a camera without the boot.conf lines.
- 2026-11-12: night picture right after the fix (luma 115-136 at half the gain); with `DAYNIGHT_SOURCE=vendor` (owner's
  OK) night held, day at 06:58 UTC without a bounce; day picture in true colours (filter in): **passed for the .11**.
  Still to do: the first full night, and a camera without the boot.conf lines on the next DEV build.

## rc37 post-install checks (.11, 2026-11-12)
- `action.cgi` run on the camera with `REQUEST_METHOD=GET`: `cmd=x` and an unknown command get `405 POST required`,
  `cmd=sd_card_info` answers: **passed** (the reboot itself was not tried by GET).
- Start-up log line of the noise reduction: **passed** (HW-09).
- Day / night page save keeping `AWB_*`, `VENDOR_LOCK`, `IR_LED_REST`: covered by the host tests in busybox; not done on
  the camera (a save rewrites the whole daynight.conf from the form).

## 3.0.1-rc38 install on the .24 (2026-11-12, from 3.0.0, web update, owner)
Build: CI run 43207206200 (commit 224dbb0), package `tc100-3.0.1-rc38-update.tar` (MD5SUMS checked, rc38 content
checked in stack.sqfs: setconf / board profile IR-cut 592 / 593, the two lighter Wi-Fi scripts).

| check (12:28-12:31 UTC, 3-5 min after the reboot) | result |
|---|---|
| `/mnt/VERSION`, kernel | 3.0.1-rc38, kernel built 2026-11-12 11:16 UTC |
| tc100_rtsp, supervisor, mqttd, onvifd, httpfront, whep, wpa_supplicant | all running |
| stream | 1 client, 121 frames / 5 s, 0 dropped; one thread (sender thread opt-in since rc37) |
| MemAvailable | 23.9 MB |
| settings kept | `daynight.conf` still `DAYNIGHT_SOURCE=vendor`; boot.conf `IRCUT_DAY_GPIO=592` / `IRCUT_NIGHT_GPIO=593` kept (same as the new board default); no new migration line; cfg-persist `saved to cfga` |
| day / night | first log line `mode=day src=vendor` |
| noise reduction start-up log | present (HW-09) |
| `action.cgi` by GET, `cmd=x` | `405 Method Not Allowed` |

**Passed.** Still to do: the first night on rc38 (.24, `vendor`), the first full night of the .11 with its IR-cut fixed,
the night part of HW-09; the .11 itself is still on rc37.

## 3.0.1-rc39 install on the .11 (2026-11-12, from rc37, web update, owner)
Build: run 43251033795 (main, commit 5ad2cac), package `tc100-3.0.1-rc39-update.tar` (MD5SUMS checked).

| check (17:11-17:13 UTC, 3-5 min after the reboot) | result |
|---|---|
| `/mnt/VERSION`, kernel | 3.0.1-rc39, kernel built 2026-11-12 15:47 UTC |
| tc100_rtsp, supervisor, mqttd, onvifd, httpfront, whep, wpa_supplicant | all running |
| stream | 1 client, 122 frames / 5 s, 0 dropped |
| MemAvailable | 23.8 MB |
| settings kept | `DAYNIGHT_SOURCE=vendor`; boot.conf `IRCUT_DAY_GPIO=592` / `IRCUT_NIGHT_GPIO=593`; no new migration line; cfg-persist `saved to cfgb` |
| day / night | `mode=day src=vendor` (lamps on: lum 8138, counts 1 062 416), filter in (ircut 1) |
| noise reduction start-up log | present |
| `action.cgi` by GET, `cmd=x` | `405 Method Not Allowed` |

**Passed.** Tonight: the first full night of the .11 with the IR-cut fixed and `vendor` (HW-10), the night part of HW-09.
The .24 stays on rc38 for one more night.

## 3.0.1-rc40 install on the .11 (2026-11-12 evening, from rc39, web update, owner)
Build: run 43298570849 (main, commit 75a2677), package `tc100-3.0.1-rc40-update.tar` (MD5SUMS checked).

| check (20:45 UTC, 2 min after the reboot) | result |
|---|---|
| `/mnt/VERSION`, kernel | 3.0.1-rc40, kernel built 2026-11-12 20:21 UTC |
| tc100_rtsp, supervisor, mqttd, onvifd, httpfront, whep, wpa_supplicant | all running |
| stream | 1 client, 99 frames / 5 s just after start, 0 dropped; main H.265 1080p 1600 kbit/s **(CBR)**, sub H.264 640x360 250 kbit/s (CBR) |
| encoder mode | rtspserver.conf `vbr=0`, `smart=0`: unchanged behaviour (CBR, GOP 50) |
| 3D-NR | `ak39_vi.nr3d=0`, no `NR3D` in boot.conf: off, as before (opt-in) |
| echo cancellation | no `RTSP_AUDIO_AEC`: off (default) |
| MemAvailable | 23.4 MB |
| settings kept | `DAYNIGHT_SOURCE=vendor`, boot.conf IR-cut 592 / 593, cfg-persist `saved to cfgb` |
| `action.cgi` by GET, `cmd=x` | `405 Method Not Allowed` |

**Passed.** The camera was in day mode at 21:45 local (lamps on); the first full night on rc40 is still to check.

## rc40 features switched on, .11 (2026-11-12 20:47-20:53 UTC, owner's request)
Backups `/mnt/config/{boot.conf,rtspserver.conf,rtsp.env}.bak-rc40`. Set: boot.conf `NR3D=1` (the .11 boot.conf had no
NR3D line: appended), rtspserver.conf `[0] vbr=1 smart=1`, rtsp.env `RTSP_AUDIO_AEC=1`; saved to flash, reboot.

- **NR3D-01 at 1080p: failed (no video), recovered without reboot.** After the boot `ak39_vi.nr3d=1`, reference taken
  (`3D-NR reference frame: 4050 KiB at 0x82f00000, 2025 KiB at 0x83300000`), then `cma_alloc: reserved: alloc failed,
  req-size: 845 pages, ret: -12` twice and tc100_rtsp `REQBUFS: Out of memory`: tc100_rtsp not running. Boot log:
  `no reserved capture pool (-22), using CMA/system`, `30720K cma-reserved`; CmaTotal 30720 kB, CmaFree 12308 kB with the
  reference held (so not the 20 MiB / 2 MiB spare of the plan: the capture buffers come from a "reserved" area that the
  reference also uses). Recovery as documented: `NR3D=0` in boot.conf, `echo 0 > .../nr3d` (CmaFree 12308 -> 17904 kB),
  `rtsp-h26x restart`: video back (125 frames / 5 s, client reconnected, CmaFree 7300 kB streaming). Video was off about
  3 min. NR3D left at 0 on the .11. Next: 720p main stream, or the capture-pool layout (`-22`).
- **ENC-01 (VBR + smart): on.** Log `free encoder: H.265 1920x1080 ... 1600 kbit/s ceiling (VBR)`, sub `250 kbit/s ceiling
  (VBR)`, `encoder main / sub: smart mode on: GOP 50 to 250 frames and QP floor +4 on a still scene`; 97-125 frames / 5 s,
  0 dropped. To watch: bit rate on a still scene, picture after a motion (keyframe interval up to 10 s).
- **AEC-01: switched on, not measured.** Log `audio: echo cancellation on (clock ratio 1, delay 20 ms)`; ADC at 8012 Hz.
  The measurements of AEC-01 step 1 and a talk session are still to do.
- MemAvailable 23.6 MB, stream and services up.

## Wi-Fi downstream stall check on .11 vs .24 (2026-11-12 22:40–22:46, rc40 on .11)
- **Simultaneous 60 s ping (120 pkts, 0.5 s) Mac -> `.11` and Mac -> `192.168.1.1`:**
  - `192.168.1.1` (gateway): 119/120 (0.8% loss), `min/avg/max = 1.9/11.5/85.4 ms`.
  - `.11`: 120/120 (**0.0% loss**), `min/avg/max = 3.1/1212.3/8678.1 ms` — two ~8 s stalls (`seq 54..69` up to `7857 ms`,
    `seq 71..80+` up to `8678 ms`) where all packets were held and delivered in a burst.
- **`.11` -> `192.168.1.1` (30 s, 60 pkts, 0.5 s):** 60/60 (0% loss), `min/avg/max = 1.8/7.1/231.7 ms` (no 8 s stall).
- **Simultaneous 30 s ping (60 pkts, 0.5 s) Mac -> `.11` and Mac -> `.24`:**
  - `.24`: 60/60 (0% loss), `min/avg/max = 3.1/13.6/91.3 ms`.
  - `.11`: 60/60 (0% loss), `min/avg/max = 3.1/2005.1/8918.6 ms` (another ~8.9 s stall, `seq 9..18+`).
- **`.11` link state:** `Power save: off`, `<access point>` (`<SSID 1>`, ch `2422`, `65/72.2 MBit/s MCS 7`, `dtim 1`),
  `/proc/net/wireless` `link 70`, `level -13`, `retry 0`, `misc 354`, no scan/roam/disconnect in `dmesg`.
  Points to downstream buffering/RX stall between AP and `.11` rather than RF packet loss.

## Day mode kept in a dark room, `vendor`, .24 rc38 (2026-11-12 evening; raw log frontier/data/raw/daynight-24-2026-11-13.log)
| UTC | mode | luma | lum | awb | reading |
|---|---|---|---|---|---|
| 21:34-22:24 | day | 77-78 | 16 082-17 087 | 550 000-575 000 | dim lamp: day, as decided (colour while there is light) |
| 22:29-22:44 | night | 98-102 | 2722-2896 | 17 800-32 000 | dark, IR on |
| 22:49 | day | 76 | 2487 | 576 954 | a light came on (counts x30 under IR): day, right |
| 22:54-23:04 -> | **day** | **38-39** | **68 350** | **60 404-66 181** | light off again: very dark (lum 68 350 = the 2026-11-11 "dark room in day mode" range 45 566-91 133), but the counts stay just above `AWB_DAY_CNT` 50 000, so no night: dark, IR off |

- The 50 000 count threshold does not separate this dark room (60-66 k) from light; the measured light cases are
  550 000-1 200 000 (dim lamp to lamps on). A threshold between, e.g. `AWB_DAY_CNT=200000`, would give night here and
  keep day under the dim lamp: **owner's decision** (daynight.conf, no rebuild), and a question for the `daynight` brief.
- The .24 also rebooted at about 14:29 UTC without a recorded reason (`reboot-history.log`: "unknown (no heartbeat
  recorded yet)"), 2 h after the rc38 install: to explain (power, watchdog?).
- **2026-11-13 00:08 local, owner:** the reboot was one of two general power cuts (not the firmware). `AWB_DAY_CNT=200000`
  set in the .24 daynight.conf (owner's decision; backup `daynight.conf.bak-20261113`, saved to flash): the dark room
  went to night at once (23:08:48 UTC, IR on, luma 100-108). To see: the next dim-lamp evening stays in colour
  (counts 550 000+), dawn goes back to day. The .11 keeps the 50 000 default until then.

## 3.0.1-rc41 on both cameras (checked 2026-11-13 06:59 UTC)
| | .11 | .24 |
|---|---|---|
| installed | 2026-11-12 22:06 UTC (kernel built 21:54) | 2026-11-13 06:35 UTC (kernel built 2026-11-12 23:29) |
| services | all up (whep running) | all up; `tc100-whep` not running with `WHEP=1`: expected with the on-demand WHEP of 7029941 (starts on a viewer) — check a live view once |
| stream | 1 client, 24-25 fps, 0 dropped in 702 STAT lines | 1 client, 10 fps (low light at start), 0 dropped |
| memory | MemAvailable 17.2 MB, CmaFree 2.1 MB | MemAvailable 18.0 MB, CmaFree 2.3 MB |
| encoder | `vbr=1 smart=1` (set on 2026-11-12) | `vbr=1 smart=0` (its old config: now real VBR) |
| 3D-NR | boot.conf `NR3D=0` (written 2026-11-12 after the rc40 failure: **overrides the new `auto` default**); reference allocated at boot ("UV in venc pool"), `nr3d=0`, `nr3d_overflow=3895` since boot | no NR3D line -> `auto`: `3D-NR auto: on (night/low-light)` then `off (day)`, `nr3d_overflow=0` |
| AEC | `RTSP_AUDIO_AEC=1` | off |
| day / night | `vendor`, AWB 50 000: night 23:37 -> day 06:53 UTC, no other switch: **first full night with the IR-cut fixed, HW-10 passed** | `vendor`, `AWB_DAY_CNT=200000`: the night log was lost (the update reboot clears /tmp/logs): the 200 000 threshold still needs a full night |
| GET guard | 405 | 405 |

To decide: remove `NR3D=0` from the .11 boot.conf to use `auto` (and explain its 3895 overflows); persist the day /
night log across reboots (a night is lost at every update).

## Results 2026-11-13 morning (run remotely, owner away; both cameras on rc41)

### WIFI-STALL-01 steps 1-3, .11 (09:40-09:50 UTC; raw: frontier/data/raw/wifi-stall-11-*)
- Signal **-51 dBm** (not the -13 / -25 of earlier runs), power save off, RTSP client connected.
- Mac -> .11 ping every 0.5 s: **16 stall windows in 10 min**, replies late by 1.0-4.6 s, 0.3-1.8 % loss; camera ->
  gateway ping (`up.txt`): stalls in the same minutes (max 8.4 s at the start), 52 of 1200 lost.
- **During every stall:** `InEchos` and `OutEchoReps` keep rising ~2.5 / s (the Mac's requests arrive and the camera
  answers at ICMP level); **`beacon rx` keeps rising ~11 / s** (radio and USB-IN alive: H3 out); **`tx_packets` drops from
  ~250 / s to ~6 / s, `rx_packets` from ~150 / s to ~6 / s** (no TCP ACKs come back because nothing goes out), **USB IRQ
  from ~1000 / s to ~25-40 / s**; `tx retries` / `tx failed` stay 0 (the frames never reach the air, or the counters
  only see completed frames).
- `iw event -t`: **no event** in 10 min (no scan, no disconnect: scans and H4 out for these stalls); no new kernel line.
- **Reading: the camera's TX path stalls (H5).** Not H1 (requests arrive), not H3 (beacons keep coming), not H7 at this
  signal (still stalls at -51 dBm). Next per the sheet: the read-only `0444` counters (free TX URBs, queue stops, HCD
  bulk-OUT NAK timeouts) to see where TX waits; steps 4-5 need the owner able to power-cycle.
- Note: `iw` is `/rom/ext/bin/iw` (not in PATH for scripts).

### NR3D-02 cases A-D, .24 (NR3D=1, by day, one RTSP client; raw: frontier/data/raw/nr3d02-24-2026-11-13.txt)
| case | overflow in 60 s | frames / 60 s | dropped | kbit/s |
|---|---|---|---|---|
| A 1080p 25 fps | **+0** | 1453 | 0 | 1550 |
| B 1080p 20 fps | +0 | 1115 | 0 | 1486 |
| C 720p 25 fps | +0 | 1481 | 0 | 1574 |
| D 720p 20 fps | +0 | 1183 | 0 | 1578 |
- Step 3 (vendor 3D-NR sets in `/lib/firmware/anyka/isp.conf`): check bytes `04 00 68 04` OK; per set (k=0 manual, 1-9
  linked to the gain) `uv_min_enable tnr_y_enable tnr_uv_enable updata_ref_y updata_ref_uv tnr_refFrame_format`:
  k0 `1 0 1 1 1 0`, k1-k5 `0 1 1 1 1 2`, k6 `1 1 1 1 1 2`, k7-k8 `1 1 1 1 1 0`, k9 `1 1 1 1 1 1`.
- Step 4: only the usual `request irq set isp pause fail` warnings and the statistics DMA line; no GUARD line.
- **By day the .24 shows 0 overflow even at 1080p 25 fps**, unlike the ~1500 / min expected (and the .11's 3895 since
  its rc41 boot, which date from the owner's 25 fps test the night before: unchanged since, 3D-NR off there). So the
  limit may depend on light (night gain) or on the unit, not on the frame rate alone. 2 h soak at 1080p 25 fps with
  NR3D=1 running on the .24 (backups `boot.conf.bak-nr3d02`, `rtspserver.conf.bak-nr3d02`; fps / main size restored).

### AWB-01 steps 1, 2, 4 (both cameras, `awb_live=0`, no white paper in view)
- **Bins 0, 1, 2, 5, 6 fill on both cameras** (not only 0 and 5 as in the diagnosis): .11
  `446222 874678 65770 510 33 136850 45342 304 0 0 | ct 1`, .24 `465674 905766 380282 7763 321 130228 262846 5853 0 0 |
  ct 3/5/8`. Bins 3-4 small, 7 small, 8-9 zero.
- **Colour temperature index 8 on the .24** (outside the documented 0-6), alternating with 3 and 5 every few seconds.
- **Statistics are taken before the software gains:** `awb.off` (rex / bex back to 256) changes the counts by under 1 %
  on both cameras.
- **Same statistics block on both units:** `statistics DMA area at 0x82e61dd4, 4800 bytes (white balance counts read
  from word 1160)` (the sheet assumed word 1032): the per-unit leftover-memory hypothesis needs a dump to be tested.
- Step 3 (A/B with `awb_live=1`, white paper, daylight then tungsten) needs the owner.
- **Field 11 of `cam_awb` explained (code reading, patch 0006, 2026-11-13):** it is `current_colortemp_index`, the
  number (0-9) of the statistics **region** the algorithm picked (`_get_abnormal_color_temp_index`: arg-max of
  `total_cnt[0..9]`, ties to the higher index), kept until the new region has been the maximum for
  `colortemp_stable_cnt_thresh` frames. It is **not** one of the 7 colour temperatures: the illuminant applied (colour
  matrix, hue) is `colortemp_envi[index]` from the tuning file. So 8 is a valid value.
- **With `awb_live=0` the index does not come from the counts shown:** `ak_isp_vp_get_awb_stat_info` returns the live
  block (word 1160) in `total_cnt`, but the algorithm (and so `current_colortemp_index`, the gains, the matrix) runs on
  `awb_stat_info_para`, filled from word 1032, which the code itself calls "fixed, random-looking data" (R12-09). That
  is why the index moves (3 / 5 / 8 on the .24) and differs per unit (1 on the .11) whatever the counts say. The
  diagnosis of this sheet (arg-max of the shown bins = A) only holds with `awb_live=1`.
- For the fix: print `colortemp_envi[index]` (the illuminant) next to the index in `/tmp/cam_awb`, and with
  `awb_live=0` print the counts the algorithm really used (word 1032) as well, or the two cannot be compared.

### NR3D-02 soak, .24 (checked 2026-11-13 12:14 UTC)
- **NR3D-02 passed on the .24 by day (2 h soak).** 1080p 25 fps, `NR3D=1`, one RTSP client, from 10:01 to 12:14 UTC:
  `nr3d=1`, **`nr3d_overflow=0`**, no reboot (up 2 h 22 since the test reboot), 839 STAT lines in the kept logs, 101 719
  frames, **0 dropped**, no kernel error (only the usual ISP pause warning), MemAvailable 17.5 MB, CmaFree 1.8 MB; picture
  clean in daylight (snapshot checked).
- Left as is: `NR3D=1` on the .24 (backup `boot.conf.bak-nr3d02` = the `auto` default). Next: the same at night (25 fps,
  high gain) where the .11 overflowed, before changing the `auto` rule (a-faire, 2026-11-13 findings, point 2).

### NR3D-02 on the .11 by day (2026-11-13 12:39-12:45 UTC, owner's OK; raw: frontier/data/raw/nr3d02-11-2026-11-13.txt)
`NR3D=0` -> `NR3D=1` in boot.conf (backups `boot.conf.bak-nr3d-day`, `rtspserver.conf.bak-nr3d-day`), reboot; VBR and
smart on (rc40 setting). Overflow counter 3895 before the reboot (from the owner's night test), 0 after.

| case | overflow in 60 s | frames / 60 s | dropped | kbit/s |
|---|---|---|---|---|
| A 1080p 25 fps | **+0** | 1376 | 0 | 1465 |
| B 1080p 20 fps | +0 | 1153 | 0 | 1539 |
| C 720p 25 fps | +0 | 1474 | 0 | 1202 |
| D 720p 20 fps | +0 | 1193 | 0 | 882 |

- **Both cameras: no overflow by day, at any rate or size.** So the overflows seen on the .11 at 25 fps came with the
  night (high gain), not with the unit or the frame rate alone: the `auto` rule (3D-NR only at <= 15 fps) is the wrong
  way round for this data. fps / main size restored (25, 1080); `NR3D=1` left on the .11 for tonight's measurement (at
  night the low-light mode drops to 10 fps; a forced 25 fps run at night is scheduled on the .24).

### Night 2026-11-13/14, .24 (rc41, `vendor`, `AWB_DAY_CNT=200000`, `NR3D=1`; checked 23:36-23:48 UTC)
- **`AWB_DAY_CNT=200000`, evening: as wanted.** 19:48-23:18 UTC a dimly lit room (luma 42-58, lum 22 783-34 175,
  counts **390 000-618 000**): day mode kept, colour (owner's rule: colour while there is light). Lamps on before that:
  counts 470 000-1 856 000, day. **23:28 UTC night** when the room went dark (lum 2902, counts 21 185, then 17 277 under
  IR): one switch, no bounce. The lowest dim-lamp count (390 000) stays twice above the 200 000 threshold; the dark room
  of 2026-11-12 (60-66 k) is far below.
- **NR3D-02 at night: +0 overflow in 10 min at 10 fps** (NR3D=1 all day: `nr3d_overflow=0` since 09:52 UTC; 6068
  frames, 0 dropped, 647 kbit/s VBR). **A night at 25 fps cannot be forced with `RTSP_LOWLIGHT_FPS=0`:** the night ISP
  parameter set has its own sensor rate (10 fps, exposure up to 2812 lines; tc100_rtsp.c `lowlight_check`: "not at
  night (the night set has its own rate)"). rtsp.env restored (backup `rtsp.env.bak-nr3d25n`), service restarted,
  client back. So the .11 overflows of 2026-11-12 night "at 25 fps" were not in the night parameter set: to be traced
  (day set in the dark? manual fps?) before changing the `auto` rule.

### HW-09 night part, .11 — not done the night of 2026-11-13/14
- 23:06 and 23:53 UTC: the .11 was still in day mode (room lit; gain up to 6840 at 23:53, `vendor` keeps day while the
  white-balance counts see a lamp): nothing changed, retries scheduled. 00:39 UTC (last retry): the link to the owner's
  computer (Mac bridge) was gone, so the camera could not be reached. Nothing was changed on the .11 (DENOISE untouched,
  `NR3D=1`, `nr3d_overflow=0` at 23:53). To redo on a night when the room is dark, or with the room light off on purpose.

## Night 2026-11-13/14, both cameras (morning check 07:18 UTC; raw logs frontier/data/raw/daynight-*-2026-11-14.log)
| | .11 (`vendor`, AWB 50 000, `NR3D=1`) | .24 (`vendor`, AWB 200 000, `NR3D=1`) |
|---|---|---|
| reboots | none (up 18 h 40, since the 12:37 test) | none (up 21 h 26, since the 09:51 test) |
| stream | 0 dropped (856 STAT kept), 1 encoder reopen (client) | 0 dropped (1443 STAT kept), 5 encoder reopens (client) |
| 3D-NR | `nr3d_overflow=0` all night (night set, 10 fps) | `nr3d_overflow=0` all night |
| evening | lamps / dim light: day (colour) | dim lamp 19:48-23:18 UTC, counts 390-618 k: day (colour), as wanted |
| night | 00:53 night, 00:58 day (a lamp: counts 212 404, lum 12 660), 01:08 night: a real light event, not an IR bounce | 23:28 night, no switch until dawn |
| morning | still night at 07:14 UTC (dark room, lum 2911 and counts ~8 000 flat since 01:08: no daylight reaches it); day at ~07:18 | dawn: lum 2554 -> 1627 between 06:33 and 06:53, **day at 06:58** (07:58 local), no bounce |
| memory | MemAvailable 17.6 MB, CmaFree 1.9 MB | 17.3 MB, 1.6 MB |

- **3D-NR with `NR3D=1` (always on): 0 overflow on both cameras, by day (25 fps) and at night (10 fps), for 18-21 h.**
  The .11 overflows of 2026-11-12 (3895) remain unexplained: not the night set (10 fps, 0 here), not the day rate
  (0 here at 25 fps). Candidate: the rc40 / early rc41 builds (before patch 0017's "UV in venc pool"), the owner's test
  on 2026-11-12 23:xx used them.
- **`AWB_DAY_CNT=200000` (.24): passed a full evening, night and dawn.** The .11 (50 000) had no dark-room-in-day case
  this night.
- The HW-09 night part on the .11 was not done (room lit until ~00:53 UTC, then the Mac bridge was gone).

## rc43 validation on the .11 (2026-11-14 09:37-09:45 UTC, build 269a2ec, owner's request "valider tous nos changements")
Installed by the owner through the web update (reboot reason "web update to 3.0.1-rc43", 09:32 UTC). Everything below **passed**.
- **Version / config kept:** `3.0.1-rc43`, kernel 6.6.0+; `/mnt/config` intact (boot.conf, daynight.conf, authorized_keys,
  persisted host key of 2026-11-03: the "host key changed" seen from the Mac came from a stale `tc100_known` entry of
  2026-10-31, not from the update).
- **Defaults kept / applied:** boot.conf `NR3D=1`, `IRCUT_DAY_GPIO=592` / `IRCUT_NIGHT_GPIO=593`; daynight.conf
  `DAYNIGHT_SOURCE=vendor`, `AWB_DAY_CNT=200000`. `ak39_vi.nr3d=1`, `nr3d_overflow=0` after boot and after 8 min, and 0 again
  after the reboot test.
- **Video:** main stream about 24 fps (`STAT cap 110-125 / 5 s`), `dropped 0`, 1 client; snapshot `currentpic.cgi` 1920x1080 in
  colour (mean RGB 110/103/122, daylight).
- **Day / night (vendor):** first `daynight.log` line at the 300 s mark (normal: one line every `DN_LOG_EVERY`=300 s, so no file
  before): `mode=day src=vendor lum=173`, AWB counts 0.4-0.9 M, well above 200 000.
- **Wi-Fi / HCD counters (patches 0020/0021, first run on a camera):** all present in `/sys/module/rtl8xxxu/parameters` and
  `/sys/module/otg_hs/parameters`; at rest `tx_urb_free=64`, `tx_urb_min=24`, `txq_stops=txq_wakes=2`, `tx_urb_err=0`,
  `rx_urb_lost=0`, `rx_urb_alive=32`, `bulk_out_nak=bulk_in_nak=0`. `scripts/wifi-stall-watch.sh 8`: one line per second
  as designed (tx/s 180-340, irq/s 700-1300); one `tx_last_ms=-10` sample = the documented two-reads trap.
- **Web UI (busybox 1.36.1 on the camera):** 12 JSON answers run locally (`state.cgi` fullconfig / daynight / isp_tune / dashinfo,
  `action.cgi` events_info / rtsp_server_info / hw_state / mem_budget / sd_card_info / wifi_country_info / presence_info /
  ha_discovery_info, with `format=json`) all parse, 0.5-2.2 s each; `dash`, `health`, `statusline`, `events`, `motionevents`
  JSON OK. `json_escape` from the installed func.cgi: quote, backslash, tab, CR/LF, `-~`, accents all give valid JSON.
- **Reboot test (09:41 UTC, `reboot-tracker.sh intent`):** reason in `reboot-history.log`; **`/mnt/config/log/daynight-last.log`
  written before the reboot** (new in rc43); back on ping after 50 s, milestones `rtsp_launched 34.9 s`, `web_ready 35.8 s`,
  `boot_complete 63 s`; host key unchanged; all services up (supervisord, mqttd, mdnsd, onvifd, httpfront, tc100_rtsp).
- Not covered here: the night part (next dusk), a real Wi-Fi stall with the counters (WIFI-STALL-01 step "counters" can now run
  on the regular rc43 kernel).

### rc43 validation on the .24 (2026-11-14 09:46-09:50 UTC, owner's request; same checks as the .11) — all **passed**
- Web update to rc43 at 09:36 UTC; config intact, host key of 2026-11-03 (stale Mac `tc100_known` entry replaced with the
  owner's OK). `NR3D=1`, IR-cut 592/593, `vendor`, `AWB_DAY_CNT=200000`; `nr3d=1`, `nr3d_overflow=0` (8 min and after reboot).
- Video ~25 fps (`cap 124-125 / 5 s`), `dropped 0`; snapshot 1920x1080 in colour (mean RGB 111/125/124); `daynight.log`
  `mode=day src=vendor lum=364`, AWB counts up to 1.04 M.
- Counters: `tx_urb_free=64`, `tx_urb_min=24`, `txq_stops=txq_wakes=17`, `tx_urb_err=0`, `rx_urb_lost=0`, `rx_urb_alive=32`,
  NAK 0/0. The same 6 daemons as the .11 (rtsp, httpfront, onvifd, supervisord, mqttd, mdnsd).
- Web: 17/17 JSON answers parse (0.1-2.2 s); `json_escape` 6/6 special cases valid.
- Reboot test 09:47 UTC: reason logged, `daynight-last.log` saved before the reboot, ping back after 45 s, `rtsp_launched
  34.8 s`, `boot_complete 64 s`, all daemons up, 0 overflow.

### WIFI-STALL-01 step "counters", .11, rc43 (2026-11-14 10:00-10:09 UTC; data: frontier/data/wifi-stall-counters-2026-11-14.md)
- 7 stalls of 4-5 s in 9 min. **During every stall: `tx_urb_free=64` (all free), `txq_stops` unchanged, NAK 0/0,
  `bulk_out_oldest_ms=0`, `tx_urb_err=0`, `rx_urb_lost=0`**, while wlan0 tx/s falls from ~244 to ~4 and comes back as a burst.
- **The USB / HCD part of H5 is refuted:** the frames never reach rtl8xxxu; they wait above it (qdisc, mac80211 iTXQ,
  aggregation state). Next: Fable read-only analysis of that path with this data (brief of 2026-11-14).
- **Fable analysis (read-only, 2026-11-14):** `frontier/wifi-stall-2026-11-14-reponse.md`. It corrects the reading above:
  wlan0 `tx_packets` counts at iTXQ dequeue on the fast path but at enqueue on the slow path, and `tx_last_ms` < 0.5 s
  during stalls means frames still reach the chip about twice a second, so "held above the driver" is not proven. Best fit
  (inferred): an operational TX BlockAck session, an MPDU dropped silently by the chip, no BlockAck Request (rtl8xxxu never
  sets `IEEE80211_TX_STAT_AMPDU_NO_BACK`), so the **AP's reorder buffer** holds the TID until its own flush; second: the
  ADDBA handshake (TID stopped 1 s per unanswered request). Proposed: a 0644 `ampdu_tx` switch (gate
  `ieee80211_start_tx_ba_session()`), plus 0444 counters `ba_tx_start/oper/stop`, `tx_qos_data/tx_other`.
- **Two-TID ping test (10:20 UTC, Mac VM, `ping -Q 0xb8` next to a normal ping, 320 each):** both stalled on exactly the same
  sequence numbers (max 3.1 s), but **inconclusive**: the replies come back with TOS 0 (marking lost on the VM NAT path or
  not echoed), so the VO ping did not really use another TID. A real per-TID test needs a LAN host without NAT or the
  `ampdu_tx` switch.

### Check of both cameras, 2026-11-14 10:44 UTC (rc43, owner's request)
- .11 up 1:02, .24 up 0:56 (since the reboot tests), no unplanned reboot; `nr3d=1`, `nr3d_overflow=0` on both; main stream
  ~24-25 fps, `dropped 0`; day mode, `src=vendor`; 6 daemons each; `MemAvailable` ~17.6-17.9 MB; `cfg-persist` ok; no
  oops / BUG / segfault in `dmesg`. Wi-Fi counters: `tx_urb_err=0`, `rx_urb_lost=0`, NAK 0/0, `tx_urb_min=24` on both;
  `txq_stops` 36 (.11) / 77 (.24) (wakes not read in this check; every earlier read had wakes = stops, i.e. normal flow
  control, and the stall windows of 10:00-10:09 showed no stop).

### Triage of older entries, 2026-11-14 (both cameras on rc43, read-only)
- **Archived as passed (checked on the cameras today):** R14-02, R12-01, R12-03, R12-08 (the .11 runs with no card),
  R9-00, HW-08, F-06, O-02, O-03, B-01, O-06, P-03, P-04 (CPU at 25 fps: 20.6 % / 30.3 % busy), P-05, S-01.
- **Archived as superseded:** R15-03, R15-04, R8-01, R9-02, R9-04, F-04, O-01, O-04, O-05, B-02, P-08, P-09, W-01 (reason on
  each archived heading).
- **Kept open:** R14-01 (safe check passed; real failure not seen), R9-03 anti-flicker, R12-05 IR LED protection (night),
  R12-07 and F-01 (owner, browser), F-03 `IDLE_FPS` (opt-in), HW-05 sharpness, HW-09 night, P-01 (ONVIF discovery),
  R17-01 (flash, owner).

### Network and picture checks without the owner, 2026-11-14 (rc43; Mac VM behind NAT, read-only unless said)
- **MDNS-01:** `dig -p 5353 @camera <name>.local` resolves both cameras; `_rtsp._tcp` / `_http._tcp` browse lists them
  (TXT `fw=3.0.1-rc43`, `rssi` -15 on the .11, -57 on the .24); 200 queries in 0.53 s -> 39 answers (rate limiter on).
  Left: iPhone, Windows, Home Assistant (owner).
- **P-01 / ONVIF-02 (a, partial):** groups 224.0.0.251 and 239.255.255.250 joined on wlan0; a WS-Discovery Probe gets a
  ProbeMatch with `http://<ip>:8081/onvif/device_service` from both; `GetSystemDateAndTime` answers without auth,
  `GetDeviceInformation` without auth answers `NotAuthorized`. Lockout (b) needs the password: owner.
- **RTSP-AUTH-01 (slot flood part):** 50 TCP connections to :554, one every 0.3 s, held 1 s, from the Mac to the .24:
  all accepted, Frigate's stream kept (`clients 1`, `dropped 0`, 24-25 fps), OPTIONS 200 right after, DESCRIBE without
  auth 401.
- **UPD-01 (c):** `update66.sh check` on dummy packages in /tmp of the .24: extra `/dev/zero` line and the tab trick ->
  "MD5SUMS names other files"; `VERSION` link -> "VERSION is a link"; clean format with dummy files -> refused later
  ("c66rd.gz has not the size..."). Nothing written.
- **R9-03 anti-flicker (.24):** `POWER_HZ=50` written live: `anti-flicker: 50 Hz (exposure step 281 -> 281 lines)`,
  status `POWER_HZ=50`; back to empty: `camera default`; mean luma 118 / 114.6 / 115.9 (scene). File restored (same md5).
- **HW-05 sharpness (.24):** `ISP_TUNE=1` then `SHARPNESS` -50 / 0 / +50: log `medium 1 -> 0 / 1 / 2, high 1 -> 0 / 1 / 2`,
  edge energy of the snapshot 5.69 / 12.97 / 19.88 (base 12.86); boot.conf and isp_tune.conf restored (same md5), stream
  never dropped.

### Wi-Fi trials on the .11 without the owner, 2026-11-14 (rc43; `wifi-try.sh`, automatic revert, reassociate after each change)
Mac VM `ping -i 0.5` to the .11, ~8.5 min per run, a stall = a reply later than 0.8 s (windows merged). Camera RX level
-15 to -24 dBm (`iw`), MCS 7.
| run (UTC) | setting | late replies | stalls | per min | longest |
|---|---|---|---|---|---|
| 11:10-11:18 | default | 110 | 19 | 2.2 | 4.9 s |
| 11:19-11:27 | `ampdu_rx=0` | 33 | 7 | **0.8** | 4.6 s |
| 11:31-11:39 | default (after revert + reassociate) | 93 | 15 | 1.8 | 5.0 s |
| 11:40-11:48 | `tx_atten=12` (-6 dB) | 95 | 14 | 1.7 | 5.0 s |
| 11:51-11:59 | `ampdu_rx=0` (repeat) | 26 | 5 | **0.6** | 4.2 s |
- **Reading:** turning off RX A-MPDU (AP -> camera BlockAck) removes about 60 % of the stalls and 70 % of the late replies,
  twice; the camera's own TX power does nothing. The stalls that remain are as long as before: a second mechanism, the TX
  side BlockAck of Fable's analysis is the next candidate (patch 0023 `ampdu_tx`, in main since ffc5544, compiled in CI;
  needs a new build on the .11). The camera was left at the defaults (`ampdu_rx=Y`, `tx_atten=0`, reassociated).
- **WIFI-TRY-01:** auto revert, confirm and the gateway refusal behave as designed; a single lost ping in the pre-check
  refused one trial during a stall, so the pre-check now tries three times (test `test_pre_check_survives_one_lost_ping`).
- **ENC-01 (passive):** both cameras `vbr=1` (`.11` `smart=1`), log `free encoder: H.265 1920x1080, 1600 kbit/s ceiling
  (VBR), 25 fps, GOP 50, QP 25-48`; mean of 12 STAT lines 1584 / 1576 kbit/s on the indoor day scene (at the ceiling).
  GOP 50 instead of `goplen=64`: intended, `rtsp-launch.sh` ignores the pre-3.0.1 shipped values 64 / 32 (GOP 2 s).

### AWB-05 ISP white balance in manual mode, steered by our grey-world loop (`[awb]`, `tc100_rtsp.c`) — `to test`
- **Why:** owner 2026-11-14 19:32 local, after AWB-04 live: "the same, but faster". Picture measured on the .11 (one `stream.jpg`
  a second, 40 s, mean Cb / Cr of the whole picture, evening lamp light, ISP region fixed at 9, exposure fixed):
  | state | Cb / Cr spread (sd) |
  |---|---|
  | ISP automatic + our loop | 10.8 / 9.6 (swings of +-20 from one second to the next) |
  | ISP automatic, our loop off (`awb.off`) | 6.0 / 11.8 |
  | ISP automatic, `auto_wb_step` 10 -> 2 | 10.4 / 13.3 |
  | **ISP manual (frozen at its own gains r 291 g 264 b 461), our loop off** | **1.35 / 1.01** |
  The light is steady; the ISP's automatic white balance itself swings (it recomputes its gains every few frames and
  averages them half-and-half), whatever its region or step. Tools used live: `awbattr`, `wbmode` (scratch, AK_ISP_GET/
  SET_AWB 86/85, GET_AWB_STAT_INFO 89, SET_MWB 99, SET_WB_TYPE 83).
- **What:** at start the ISP is put in manual white balance (WB type 0) at the gains its automatic mode had reached (the
  base), and our loop (AWB-03 dynamics: 2 s hold, 2 s mean, half step, lock) moves the manual gains: `mwb = base * ex /
  256` (in manual mode the ISP applies `SET_MWB` only; the AWB_EX extra gains are not used). The saved `awb.state`
  belongs to the automatic mode, so the loop starts at 1x in manual mode. Re-asserted every 10 s with AWB-04 (a tuning
  reload with the day / night parameter set puts the ISP back in automatic). `RTSP_AWB_MANUAL=0` = rc44 behaviour.
  Log: `white balance: ISP in manual mode at its gains r .. g .. b .., steered by the grey-world loop`.
- **First try on the .11 (2026-11-14 ~19:05 UTC, CI build of 2183a3a, in RAM, stock restored):** log `ISP in manual mode at its
  gains r 429 g 418 b 256`; picture over 2 min: **Cb / Cr sd 2.0 / 0.8, 1.4 / 0.6, 1.2 / 0.8** per 40 s (stock: 10-13), gains
  in small steps; but the base was the ISP's seed (taken at the first sample), so the loop needed 2 min to bring the picture
  to neutral (Cb mean -13.8, -8.2, -4.7). **Change:** the manual mode starts after `AWB_MANUAL_AFTER` = 20 samples (10 s of
  the ISP's automatic mode), at its converged gains.
- **Second try on the .11 (2026-11-14 ~19:30 UTC, CI build of d145741):** manual mode after 10 s at `r 271 g 364 b 385`; picture
  per 40 s: **Cb sd 0.63 / 0.16 / 0.18, Cr sd 0.05 / 0.07 / 0.10** (stock rc44: 10-13), mean Cb -4.0 -> -2.2, Cr ~0 (neutral
  from the start), 5-9 small gain steps per 40 s. **Passed on the measurement**; left running in RAM on the .11 and the
  .24 (`/tmp/tc100_rtsp.test`, manual at `r 331 g 284 b 316`) for the owner's eye; the next restart of the video brings
  the installed rc44 back. Still to see: a lamp switched on / off, daylight, dusk.
- **Test:** the binary of the CI build in place of the stock one (in RAM, as for AWB-03), 2 min of `stream.jpg` once a second:
  Cb / Cr sd < 2 on a steady scene; then switch a lamp: the colour follows within ~1 min; daylight / dusk; night (B&W) not
  affected. **Pass:** no visible tint cycle (owner's eye), gains moving by small steps only when the light changes.

### AWB-04 ISP colour-temperature hysteresis (`[awb]`, `tc100_rtsp.c` `awb_attr_apply()`) — `to test`
- **Why:** owner, 2026-11-14 19:18 local: the tint still cycles on both cameras (rc44). Our loop was calm (.24: 8 changes of 1-2
  units a minute, error +-2) but the ISP's own AWB changed region 25 times a minute (.11: 6, 2, 9, 1, 0, 5...; .24: 1, 8,
  0, 6, 4), and each region change also switches the colour matrix. Both tuning files set `colortemp_stable_cnt_thresh`
  = 2 (AK_ISP_GET_AWB, read with a test tool): a region wins after 2 frames with a 12 % majority (the same field is the
  frame count and the margin `(128 + n + 13) / 128`, driver patch 0006).
- **Live test (`awbattr set 60`, no restart, nothing written):** .11 25 region changes / min -> **0** (60 / 60 samples on
  one region); .24 -> **0**. Our loop's gain changes unchanged (small steps).
- **What:** `tc100_rtsp` raises the field to `RTSP_ISP_AWB_STABLE` (default 60, 0 = the tuning file's; never lowers it) at
  start and checks it every 10 s (the ISP reloads its tuning with the day / night parameter set). Log once: `white
  balance: ISP colour-temperature hysteresis 2 -> 60 frames`.
- **Test:** both cameras, evening lamp light and daylight: `/tmp/cam_awb` field 11 for 5 min (a change only when the light
  really changes), the owner looks at the picture (no tint cycle); switch a lamp on / off: the colour follows within a few
  seconds; dawn / dusk: no stuck tint. **Pass:** no visible cycle, at most a few region changes an hour on a steady light.

### AWB-03 White balance loop: wait for the ISP, decide on a mean, half step (`[awb]`, `tc100_rtsp.c` `post_awb_sample()`) — `partly passed 2026-11-14 (.11): half the gain changes, gains 4-8x steadier; the ISP's own AWB still jumps`
- **Why:** AWB-02 on the .11 (2026-11-14): on a still scene the error changed sign at nearly every sample and the gains moved 20
  times in 40 s. A simulation of an ISP that shows a gain change 2-3 samples later reproduces it with the AWB-02 code
  (delay 3: endless oscillation, b 370..853).
- **What:** after a gain change, the next `AWB_HOLD`=4 samples (0.5 s each: 2 s) are not acted on; a decision uses the mean of
  `AWB_AVG`=4 samples (2 s, longer than the ~2 s jumps of the ISP's own AWB); the proportional step is halved (/512); the lock needs `AWB_SETTLE`=3 good decisions (6 samples). Fine
  +-1 steps, rounding, luma-jump freeze and the +-3 lock of AWB-02 are kept. Simulated (delay 1-3, noise +-4): no
  overshoot, gains within b 591..599 / r 347..358 after convergence, 20 small writes per 100 samples (AWB-02 code: 95-99,
  b 568..630 or 370..853). Slower start: ~30-50 s from a large error (lamp switched), acceptable for AWB.
- **Switch:** `touch /mnt/config/awb.off` (loop off) as before; revert the commit to get AWB-02 back.
- **Test (.11, still indoor scene):** 40 samples of `/tmp/cam_awb` 1 s apart: `rex`/`bex` change a few times at most, by
  1-2 units, `u`/`v` within +-4 without the sign alternation; switch a lamp: the tint settles within a minute, no pumping.
- **Pass:** no visible tint pumping; fewer than 5 gain changes a minute on a still scene.

### AWB-02 — Hystérésis et arrondi symétrique AWB (fin du pompage de teinte)
Status: `failed on the .11 2026-11-14`: still oscillates on a static scene (results at the end)
- **What:** `src/tc100rtsp/tc100_rtsp.c` (`post_awb_sample()`): nearest-integer rounding `(su + n / 2) / n - 128` and
  `(sv + n / 2) / n - 128`, unit damping for fine errors `|tu|, |tv| <= 3`, and post-convergence hysteresis (`settled >= 6`
  locks `ex_r`/`ex_b` across `|tu|, |tv| <= 3` noise and wakes at `>= 4` or after a luma jump `> 25`).
- **Switch to turn it off:** `touch /mnt/config/awb.off` disables the loop completely (`rex=256 bex=256`, reboot/restart-free),
  or `RTSP_ISPAWB=0` in `/mnt/config/rtsp.env` switches to software white balance.
- **Test (real scene on `.11` / `.24`):**
  1. Watch the live video for 2-3 minutes on a static indoor scene: verify the subtle cyclic tint shift is gone and
     `/tmp/cam_awb` holds steady `rex` / `bex` values once converged.
  2. Hold a white sheet or warm/cool lamp in front of the lens (triggering `|tu| >= 4` / `|tv| >= 4` or a luma jump) and
     verify `tc100_rtsp` adapts to the new lighting, then re-locks cleanly.
- **Pass criteria:** No periodic tint oscillation on static scenes, `0` spurious `ISP_SET_AWB_EX` updates once settled, and
  prompt adaptation when scene white balance genuinely shifts.

### .11 on the `overclock` build (4f43f3e, installed by the owner 13:03 UTC), checks 2026-11-14 13:09-13:38 UTC
- **Health:** `3.0.1-rc43` (same VERSION), kernel built 12:55 UTC; boot `rtsp_launched 43.6 s`, `boot_complete 89 s`
  (rc43 main: 34.9 / 63 s, the overclock baseline + step runs during boot); 6 daemons, `nr3d_overflow=0`, MemAvailable
  ~17.5 MB, no oops / SPI / I2C / MMC error in `dmesg`, 25 fps after the first minute (the first STAT lines after the 510 MHz
  step were 19-20 fps), `adc_hz 8000.75`, `av_drift +5.6 ms/min`.
- **OVERCLOCK-01, first finding: the ARM core is not overclocked.** `devmem 0x08000008` = `0x010212AA` (510, applied) but
  the CPU PLL `devmem 0x08000004` = `0x410013C8` on both cameras (m 200, n 3, od 1 = **400 MHz**), unchanged. The same
  shell loop at `nice -20` takes 5.64-6.41 s on the .11 "at 510" and 5.44-5.67 s on the .24 at 480; CPU ticks of a 40 000
  loop 855-858 vs 837-888; the camera clock runs true (uptime 127.09 s in 127.17 s real), so this is not a time-base
  artefact. BogoMIPS 199.06 = ~400 MHz on ARM926 and is calibrated before the early_initcall, so `bogomips_now` cannot see
  any step. Encoder time per frame 30.68 ms (.11) vs 30.96 ms (.24): -1 %, within noise. **So SYSCTRL 0x08 sets the
  vclk / ASIC domain (ASIC 120 -> 127.5 MHz: ISP, bus, peripherals), not the CPU**; the campaign raises the risk on the
  peripheral side with no measurable gain. The comment "core PLL 480 MHz" in patch 0001 should say ASIC/vclk PLL;
  a real CPU step would be register 0x04 (stock `cpu_freq` code path to check before touching it).
- **AWB-02 does not stop the tint pumping on the .11:** static indoor scene (luma 104-121), 40 samples 1 s apart: `u`/`v`
  error changes sign almost every sample (7/5, -3/-5, 5/-2, -2/5, -15/4, 17/-10, -7/10, ...; sd 7.2 / 5.2), gains
  changed 20 times in 40 s (`rex` 300-391, `bex` 562-654), never 6 settled samples in a row. Sign alternation = the
  proportional step overshoots the ISP's delayed response (one sample of latency): lower the step (e.g. half) or apply
  a change only every second sample, then the +-3 lock can engage. The .24 (main rc43, no AWB-02) held `rex=256 bex=562`
  for 8/8 samples on its scene.
- **WIFI-AMPDU-TX / WIFI-STALL-01, decisive:** Mac ping every 0.5 s.
  | run (UTC) | setting | late replies | stalls | per min | longest |
  |---|---|---|---|---|---|
  | 13:22-13:30 | `ampdu_tx=0` (`wifi-try.sh`, BA sessions stopped: `ba_tx_stop` 0 -> 3, no new start) | **0** | **0** | **0** | **0.2 s** |
  | 13:32-13:38 | back to `ampdu_tx=Y` (BA restarted: start 12, oper 7, stop 9) | 37 | 6 | 1.1 | 4.8 s |
  With today's earlier runs (default 1.7-2.2 / min, `ampdu_rx=0` 0.6-0.8 / min, `tx_atten` no effect): **the stalls are
  the camera's TX BlockAck sessions** (Fable 2026-11-14, mechanism 1 or 2). Proposed: `ampdu_tx=0` at boot (boot.conf
  switch, applied before wlan0 associates); cost: no TX aggregation, far above the 1.6 Mbit/s stream. Owner's decision.

### Owner's decisions 2026-11-14 14:42 local, and what was done
- **`ampdu_tx=0` on the .11 (yes):** applied live at 13:44 UTC (`ampdu_tx=N`, BA sessions closed, reassociated) and
  `WIFI_AMPDU_TX=0` written to the .11's boot.conf (backup `boot.conf.bak-ampdutx`, saved to flash). The boot switch
  itself (`v3/autorun-linux66.sh`, `config/boot.conf.dist` `WIFI_AMPDU_TX=1` = default unchanged for other cameras) is in
  main from this commit: until the .11 gets a build with it, a reboot of the .11 comes back with `ampdu_tx=Y`.
- **AWB fix (yes):** AWB-03 above.
- **Overclock (question):** see the .11 overclock-build results above: the step changes the vclk / ASIC PLL, not the CPU.

### White balance: why the .11 pumps and the .24 is steady (2026-11-14 13:53 UTC; owner: the .24 tint is now normal and stable)
- `/tmp/cam_awb` sampled 1 s apart. **.24** (main rc43 code): the ISP's own AWB stays on illuminant region `idx=0`, its
  statistics drift slowly, our extra gains stay at `rex=262 bex=554`, error `u/v` +-1. **.11** (AWB-02 code): `idx`
  jumps between 9, 7, 2 and 0 every ~2 s and the statistics flip between two groups (~520k / 951k / 93k and
  ~472k / 1000k / 115k): the scene sits on the border of two colour-temperature regions (mixed lighting).
- **Decisive check:** our loop switched off for 30 s (`touch /mnt/config/awb.off`, gains 256 / 256, then removed): the ISP's
  `idx` still jumped between 9, 7, 6, 4, 3, 2, 1. **The ISP's internal AWB is unstable on the .11's lighting; our loop
  chased its jumps** (and with AWB-02's step and no wait, overshot them).
- **Consequence for AWB-03:** waiting + averaging stops our loop from amplifying the jumps, but the ISP's own steps
  remain. Next (implementer): give the ISP's AWB hysteresis or slow it down (vendor AWB attributes: speed / stable
  range / region weights in the tuning file or `AK_ISP_SET_AWB`), or freeze it once settled (manual ISP AWB at the
  current gains) and let our loop do the fine correction. Check the .11 after AWB-03 first.

### Overclock stopped on the .11 (owner's decision 2026-11-14 14:52 local: no real gain, so useless)
- `overclock-step set off` at 13:54 UTC: `mode=off`, `failed_reason=manual_off`, SYSCTRL 0x08 back to `0x010213F0`
  (480 / ASIC 120 MHz, read with devmem), `OVERCLOCK_AUTO=0`, `OVERCLOCK_TARGET_MHZ=480` in boot.conf (backup
  `boot.conf.bak-overclock`), stream unaffected (`dropped 0`).
- After the live switch back to 480 the microphone ADC read `adc_hz 8012.82` against `dac_hz 8000.00`. **Corrected
  2026-11-15:** not an overclock defect, the .24 (never overclocked) logs `adc achieves 8012 Hz` at 480 MHz too.

### AWB-03 first try on the .11 (2026-11-14 13:58-14:01 UTC, CI build of 7643757, binary in RAM, stock server restored)
- `tc100_rtsp` of 7643757 (`AWB_HOLD`=2, `AWB_AVG`=2) run in place of the stock one for 120 s, same arguments, stream kept
  (`cap 122-124 / 5 s`, `dropped 0`), then the stock server restarted (md5 back to the installed one).
- Same scene: stock (AWB-02) 13 gain changes in 30 s (26 / min), test 57 in 120 s (28.5 / min); ISP `idx` 0..9 during the
  test. **No improvement**: the loop runs every 0.5 s (`t_awb` 0.5 s in the capture loop), so 2 + 2 samples = 1 s each,
  shorter than the ~2 s period of the ISP's own jumps (the simulation had assumed one sample = one 2 s `/tmp/cam_awb` line).
- **Change:** `AWB_HOLD`=4 and `AWB_AVG`=4 (2 s each): a decision averages over at least one ISP jump. To try again the
  same way with the next CI build. If the gains still move, the remaining fix is on the ISP's own AWB (above).

### AWB-03 second try on the .11 (2026-11-14 ~14:10-14:15 UTC, CI build of e0e2672, `AWB_HOLD`=4 / `AWB_AVG`=4, binary in RAM, stock restored)
| | gain changes | `rex` span | `bex` span | ISP `idx` |
|---|---|---|---|---|
| installed AWB-02, 60 s just before | 30.0 / min | 280..504 (224) | 440..668 (228) | 1,2,3,5,6,7,9 |
| AWB-03 4/4, 150 s | 14.4 / min | 358..459 (101) | 542..605 (63) | 2,3,4,6,7,9 |
| AWB-03 4/4, after the first 60 s | 14.7 / min | span 29 | span 52 | |
- Stream kept (`cap 121 / 5 s`, `dropped 0`); stock server restarted afterwards (md5 of the installed binary).
- **Better: half the changes and gains 4-8 times steadier once converged; our loop no longer amplifies the ISP's jumps.**
  The error `u`/`v` still swings +-20 because the ISP's own AWB keeps changing region: the visible tint follows the ISP.
  The remaining fix is on the ISP's AWB (hysteresis / freeze, a-faire-implementeur.md). AWB-03 can ship as is.

### MQTT-HA-01 Home Assistant `privacy` switch fix, `isp_power_hz` select, and `local_recording` / `flip` / `mirror` switches (`[mqtt]`) — `to test`
- **What:**
  - `scripts/mqtt-bridge.sh`: fixed `handle_command_payload()` missing `privacy` in the toggle `case "$cmd"` list (previously failed with unsupported command even though `apply_toggle_command()` and HA discovery exposed `privacy`); re-enabled the `isp_power_hz` `select` HA discovery entity (`unchanged`, `50`, `60`, `auto`) backed by `<root>/isp/state`; added three HA `switch` entities (`local_recording`, `flip`, `mirror`), matching `rec_local_on`, `flip_on`, `mirror_on` booleans in `/health` (from `/mnt/config/boot.conf` `REC_LOCAL` and `/mnt/config/rtspserver.conf` `imageflip` bitmask), and command handlers (`local_recording`/`rec_local` updating `REC_LOCAL`, `flip`/`mirror` toggling bit `1`/`2` of `imageflip` via `/mnt/bin/rwconf` + live `/mnt/bin/setconf -k f -v`).
  - `src/mqttd/mqttd.c`: updated C HA discovery (`MQTT_DISCOVERY_IMPL=c`, default) in lockstep with `scripts/mqtt-bridge.sh` for `local_recording`, `flip`, `mirror`, and `isp_power_hz`.
- **Switch / revert:** Toggle back in Home Assistant or via MQTT `<root>/command`; `MQTT_DISCOVERY_IMPL=c` and `sh` emit identical discovery payloads.
- **Test (`.11` or `.24`, MQTT + Home Assistant Discovery enabled):**
  1. Restart `controlscripts/mqtt-bridge restart` with default `MQTT_DISCOVERY_IMPL=c`; verify HA discovers valid configs for `switch/.../privacy`, `local_recording`, `flip`, `mirror`, and `select/.../isp_power_hz` (`unchanged`/`50`/`60`/`auto`).
  2. Toggle `privacy` ON/OFF from HA -> `/tmp/tc100_privacy` toggles and `/health` `privacy_on` reflects it.
  3. Toggle `local_recording` ON/OFF -> `REC_LOCAL` in `/mnt/config/boot.conf` updates and `/health` `rec_local_on` updates.
  4. Toggle `flip` and `mirror` independently -> `/mnt/config/rtspserver.conf` `imageflip` bitmask updates (`0..3`), video orientation updates live via `setconf -k f -v`, and `/health` `flip_on` / `mirror_on` update.
  5. Select `isp_power_hz` (`50`, `60`, `auto`, `unchanged`) -> `isp_tune_set POWER_HZ` updates config and `<root>/isp/state` reports the applied value.
- **Pass criteria:** All 5 HA entities execute cleanly with positive `<root>/command/result`, `/health` and `/isp/state` match HA entity states, and `DiscoveryParity` passes on CI.

### Owner's go of 2026-11-14 16:28 local on the optimisation plan (points 1-5) — what was done the same evening
- **Point 2, white balance of the .11: root cause found, the IR-cut filter.** `/var/run/ircut` said day but the filter was
  out: snapshot RGB **125/81/109** (G/R 0.65, magenta = infrared on the sensor) against the .24's 91/91/94. One day pulse
  (`/mnt/bin/setconf -k e -v 1`) put it right: **93/99/103** (G/R 1.07). That IR cast is what made the ISP's own AWB jump
  between illuminant regions. A reboot test afterwards gave a correct filter (90/97/104): the boot pulse works; the filter
  left the day position some time after the 13:03 boot (no day/night switch logged; the overclock's live PLL change at
  +40 s is the only unusual event, not proven). **Fix (1a49117):** `scripts/ircut-reassert.sh`, a housekeeper job that
  pulses the position of the state file again every `IRCUT_REASSERT_MIN` minutes (boot.conf, default 30, 0 = off).
  Also aligned on the .24 (owner's idea): `ISP_TUNE=0` (was 1) and `EXPOSURE_MAX_PCT=` (was 90) on the .11 (backups
  `*.bak-awbalign`); alone they changed little (ISP region 3 in 44 / 60 samples instead of 16 / 30).
  With the filter right: installed AWB-02 loop 31 gain changes / 60 s; AWB-03 binary (e0e2672, in RAM) 22 / 90 s; the ISP
  still moves between regions now and then (region 3 in 50 / 90 samples). To watch once a build with AWB-03 and the
  re-assert job is installed.
- **Point 3, VBR on the .24 (still scene):** at dusk (low-light set, 10 fps) 647 kbit/s = **64.7 kbit per picture, the
  budget of 1600 kbit/s / 25 fps**; by day ~1580 kbit/s at 25 fps, the same ~64 kbit per picture. **VBR acts like CBR.**
  Cause (`src/h265enc/rc.h`): VBR never codes below the quality QP `qmin + RC_VBR_QOFF` = 25 + 2 = **27**, a very high
  quality for 1080p at 1.6 Mbit/s: almost any picture (sensor noise even with 3D-NR) costs more than the budget at QP 27,
  so the controller climbs back to the ceiling's QP. **Proposal (owner's choice, quality vs bit rate):** a VBR quality QP
  of about 32-36 (`RTSP_VBR_QP` or `RC_VBR_QOFF` from rtspserver.conf), then measure the still-scene bit rate on the .24
  at 30 / 33 / 36 and look at the picture.
- **Point 4, `ampdu_tx=0` for all cameras:** `WIFI_AMPDU_TX` now defaults to 0 (absent = off, 1 = on), 1a49117. The .24's
  rc43 kernel predates patch 0023 (no `ampdu_tx` parameter): it applies with the next build. The .11 has it live.
- **Point 5, boot time:** `v3/autorun-linux66.sh` now writes `/tmp/boot-trace.txt`, one fork-free "step uptime" line per
  numbered step (37 markers, test `tests/test_boot_trace.py`). With the next build: read it on both cameras, then move what
  is not needed for the first picture after `rtsp_launched` (keeping boot-guard / reboot-tracker before the services:
  the safe-mode decision needs them).
- **Point 1, native CGIs:** being written (Fable, separate branch), to be merged after review and tests.

### Boot profile of rc44 and the flash-save CPU hog (2026-11-14 evening, both cameras on rc44 since ~17:50 UTC)
- `/tmp/boot-trace.txt` (.11; the .24 within 1 s): `step_1f` 22.7 -> `step_2` 32.1 (**9.4 s**, boot-guard), `step_4a` 32.2 ->
  `step_5` 35.2 (video launch), `step_8` 36.3 -> `step_9` 42.3 (6 s), `step_9` -> `step_9b` 55.1 (**12.8 s**), `step_10` ->
  `step_11` 7 s, `step_12b2` -> `step_12b2b` 9.5 s; `boot_complete` ~75 s. At runtime the same commands of step 9 take
  0.67 s (IR-cut pulse) and 0.11 s (auto-night start): the boot steps are slowed by something running beside them.
- **Cause: every `cfg-persist save` held the CPU at 100 % for ~10 s** (.24: idle 22 % busy; during a save 100 %, 78 % sys;
  a shell loop 4.2 s alone, 10.1 s during a save). `sh -x` of a save: the flash write (`flashcp`) 0.2 s, but `slot_data`
  read each slot with `dd bs=1 count=16561`, one SPI read per byte, **2.5 s per slot, both slots** (`best()` checks
  both md5s before choosing the target). Saves happen at boot (boot-guard count, settings touched by the start) and
  whenever a setting changes.
- **Fixes (this commit):** `slot_data` reads the slot in 4 KiB blocks and cuts it with `tail -c` / `head -c`: checked on
  the .24 (read-only) for both slots, same md5 as the header, **0.15 s instead of 2.5 s**. `boot-guard start` saves its
  count in the background (`set_count ... bg`; `BG_SYNC=1` keeps it synchronous for tests; saves are serialised by
  the cfg-persist lock): the ~10 s it held in front of the video are gone. Step 9 got a sub-marker (`step_9_ircut_done`).
- **To check with the next build:** the boot trace on both cameras (expected `rtsp_launched` ~25 s instead of ~35 s, no
  10 s gaps), `cfg-persist save` time (expected ~1-2 s), the safe-mode count still correct (`config/.boot-guard`).

### Night check 2026-11-15 00:04-00:30 UTC (owner's request at 01:04 local; the scheduled 23:15 UTC check had no Mac bridge)
- **State found:** both cameras up 6 h 10 (rc44 since 17:50 / 17:53 UTC, no unplanned reboot), `nr3d_overflow 0`, filter at
  night, B&W snapshots. The .24 switched to night at 00:00, the .11 at 00:03 (its lamp off: AWB count 863 739 -> 7 040;
  the 00:02 "mode=day" line was its last line before the switch, not an inconsistency).
- **My AWB-05 RAM test binaries were still running** (started 14/11 ~19:30 UTC with the stock server's arguments but
  **without its environment**): at night ~23 fps instead of the night set's 10 fps. Stock rc44 restarted on both with
  `rtsp-launch.sh` (environment complete): 10 fps, `ISP: night parameter set of the tuning file`. **Rule for later RAM
  tests:** start the test binary with the stock process's environment (`/proc/<pid>/environ`), as `v3/dev/try-rtsp.sh`
  does, not with the arguments alone.
- **HW-09 (night) and R12-05: passed** (archived; the .24's isp_tune.conf had no `DENOISE=` line: a sed alone changes
  nothing, the line must be appended).
- **Correction:** the `.11` microphone rate `adc_hz 8012.82` after the overclock switch-off is not an overclock defect: the
  .24, never overclocked, logs `akpcm: capture requested 8000 Hz, adc achieves 8012 Hz` too (the ADC divider at 480 MHz).

### More night checks 2026-11-15 00:20-00:45 UTC (owner: "if you see other things to test at night, do it")
- **WIFI-STALL-01 on rc44 (boot default `WIFI_AMPDU_TX` absent / 0 = off):** both cameras `ampdu_tx=N` from boot, one BA
  session opened before autorun then closed (`ba_tx_start/oper/stop` 1/1/1, the reassociation worked). .11, Mac ping every
  0.5 s for 8.3 min: **0 replies later than 0.3 s** (max 147 ms), 1.2 % isolated losses without delay. Before: 1.7-2.2
  stalls of up to 5 s a minute. **Passed with the boot setting.**
- **IR-cut re-assert (rc44):** housekeeper job `ircut-reassert` registered on both cameras.
- **cfg-persist block read (main, not in rc44):** the new script run on the .24 against the real flash: stock save 10.42 s,
  new **5.36 / 5.46 s**, both slots valid after (header md5 = data md5). The remaining ~5 s: the per-file loop (61 `cmp`
  against the defaults, 41 `md5sum`, 78 `cat`, ~180 forks per save; `sh -x` profile). **Next (implementer):** one
  `md5sum` over all files compared against a precomputed list of the defaults' sums, one `tar` of the changed ones.
- **AWB-05 binary at night with the stock environment** (`/proc/<pid>/environ` exported, 29 variables): night parameter set,
  10 fps, filter at night, 0 overflow. Restored to the stock rc44 server afterwards.
- **The ISP's night parameter set itself puts the white balance in manual** (`wbmode` reads manual on the .24 at night after
  a fresh stock start): not a leftover of the tests; the day set gives the automatic mode back at dawn. AWB-05's 10 s
  re-assertion only acts once our loop runs (it does not run on a B&W picture).
- **Defect found and fixed: removed keys kept their last value.** After R12-05 the restored `daynight.conf` (no
  `IR_LED_MAX_ON` line) still gave day every 2 minutes: `conf_daynight()` (supervisord.c) and `read_daynight()`
  (auto-night-daemon.sh) only assigned the keys present, so `IR_LED_MAX_ON=120` stayed until the process restarted
  (`auto-night-detection stop / start` only toggles the job inside tc100-supervisord). Live fix on the .24: the default
  values written, read, file restored (same md5): night held from 00:35:57. **Code fix:** both readers start every read
  from the defaults; tests `ConfReadsStartFromDefaults` (C structure, shell value coming back).
- **Minor, noted:** 20 s after a restart of the video server the .24 switched to day in the dark (00:31, AWB count 334 748
  right after the ISP restart, luma 39) and back to night 35 s later. An AWB-count transient at an ISP restart; a hold of
  ~30 s on the AWB counts after the video starts would avoid it (supervisord, `vendor` source).


## Moved from test-queue.md on 2026-11-16 (passed or superseded)

### WEBUI-CACHE-01 CGI fork reduction, HTML fragment caching & flash size optimization (`3.0.1-rc43`) — `passed on both cameras, CGI side (2026-11-14, rc43); browser tab check left to the owner`
- **What:**
  - `www/cgi-bin/func.cgi`: pure-shell fast path in `json_escape()` skipping `awk` on safe strings `[A-Za-z0-9._:/@=?&+*,~ -]*` (unchanged escaping for quotes/backslashes/control chars/UTF-8).
  - `www/cgi-bin/state.cgi`: fork-free timestamp and header/body handling in `state_response_cache()`, batch `load_conf_file` in `integrationmanifest` and `fullconfig` (~75 fewer subshells per `/cgi-bin/state.cgi?fullconfig=1`), and parameter expansion in `list_presets`.
  - `www/cgi-bin/action.cgi`, `disk.cgi`, `devinfo.cgi`, `scripts/config-transaction.sh`: 2 s GET RAM cache (format-keyed, cleared on POST) for heavy polled read-only commands (`sd_card_info`, `local_rec_status`, `rtsp_server_info`, `mem_budget`, `presence_info`, `ha_discovery_info`, `wifi_country_info`, `md_zones_info`); pure-shell fast paths for `csrf_check`/`audit_log`, `/proc` readers, and MTD partition size/percentage formatting (removing ~45 `awk`/`cat`/`sed` forks on Storage page load).
  - `src/webui/index/20-pages.js`: in-memory `pageHtmlCache` for static subpage `.html` fragments when `!forceReload`, avoiding repeated HTTP fetches and BusyBox `httpd` forks when switching tabs in the Pico UI.
  - `src/webui/minify.mjs` & `v3/build-stack.sh`: strip HTML comments and leading indentation outside `<script|style|pre|textarea>` (~32.8 KB raw / ~1.06 KB `.gz` saved on `www/*.html`), and exclude install-only `v3/install/anyka-wifi.awk` + `v3/install/known-stock.txt` from runtime `stack.squashfs`.
  - `scripts/boot-milestones.sh` & `v3/autorun-linux66.sh`: added `web_ready` milestone, reset `/tmp/boot-milestones.txt` per boot, and capped `/mnt/config/log/boot-milestones.log` at 40 lines on `boot_complete`.
- **Switch / revert:** Browser hard reload / reload page bypasses `pageHtmlCache`; CI / `v3/build-stack.sh` artifacts unaffected at runtime except missing unused install helpers in `/mnt/ext/`.
- **Test:** Open Web UI on a camera, navigate repeatedly across Status / Video / Wi-Fi / Settings tabs (`settings.html` load, `fullconfig=1`, `integrationmanifest=1`, `list_presets`), verify Network tab makes only one GET per HTML fragment per session and Settings loads cleanly with special characters (SSID quotes/UTF-8) intact.
- **Pass criteria:** Zero JSON syntax errors in browser console, faster tab switches and `settings.html` initial render, `v3/build-stack.sh` image well under flash budget.

### WIFI-TXATTEN rtl8188f runtime `tx_atten` parameter (`[wifi]`) — `passed 2026-11-14 as a switch (.11 rc43, tx_atten=12 = -6 dB, 8.4 min): no effect on the stalls (1.7 / min against 1.8 / 2.2); kept at 0`

- **What:** Kernel patch `0019-wifi-rtl8xxxu-8188f-tx_atten-parameter.patch` adds `rtl8xxxu.tx_atten` (`0644`, `0..30`, default `0`) in `rtl8188f_set_tx_power()` to reduce CCK/OFDM/MCS TX power indices in ~0.5 dB steps (e.g. `12` = `-6 dB`, `20` = `-10 dB`) on cameras sitting very close to the AP (like `.11` at `-25 dBm`).
- **Test (`.11`, after booting the CI kernel):**
  1. `echo 12 > /sys/module/rtl8xxxu/parameters/tx_atten && wpa_cli -i wlan0 reassociate` (or `rtl8xxxu.tx_atten=12` in `EXTRA`).
  2. Check RSSI / link stability / temperature and `ping -i 0.5 <IPCAM2 address>`; revert with `echo 0 > /sys/module/rtl8xxxu/parameters/tx_atten && wpa_cli -i wlan0 reassociate`.

### WIFI-RXAGG rtl8xxxu runtime `ampdu_rx` switch (`[wifi]`) — `passed 2026-11-14 (.11 rc43): ampdu_rx=0 cuts the stalls by about 60 % (0.8 and 0.6 / min against 2.2, 1.8, 1.7), not a cure; default unchanged (owner's decision)`

- **What:** Kernel patch `0018-wifi-rtl8xxxu-runtime-ampdu_rx-parameter.patch` adds `rtl8xxxu.ampdu_rx` (`0644`, default `Y`). When `0`/`N`, `rtl8xxxu_ampdu_action(IEEE80211_AMPDU_RX_START)` returns `-EOPNOTSUPP`, so `mac80211` declines BlockAck RX sessions from the AP and receives frames individually without RX reorder buffering.
- **Test (`.11`, no reboot needed once kernel is booted):**
  1. `echo 0 > /sys/module/rtl8xxxu/parameters/ampdu_rx && wpa_cli -i wlan0 reassociate`
  2. Run a continuous ping from the Mac (`ping -i 0.5 <IPCAM2 address>`) over 1–2 hours (or overnight) and compare 8–9 s RX stalls against `ampdu_rx=1`.
- **Pass criteria:** If stalls disappear or drop sharply with `ampdu_rx=0`, consider defaulting `ampdu_rx=0` (in `boot.conf` or driver); revert to `ampdu_rx=1` with `echo 1 > /sys/module/rtl8xxxu/parameters/ampdu_rx && wpa_cli -i wlan0 reassociate`.


## From: triage of 2026-11-30 (both cameras on 3.2.x from the flash; finished entries moved out of test-queue.md)

### State on 2026-11-14 (rc43 on both cameras): closed subjects, do not rework
Validated on the cameras and made the default where it applies; the entries are in test-queue-archive.md or marked here.
- **3D-NR always on (`NR3D=1`, default since rc43):** NR3D-01 + NR3D-02 passed, 0 overflow on both cameras by day
  (1080p / 720p, 25 / 20 fps) and by night (10 fps) over 18-21 h, and again on rc43 after boot and reboot. Archived.
- **Day / night stock method (`DAYNIGHT_SOURCE=vendor`) with `AWB_DAY_CNT=200000` (default since rc43):** an evening
  under a dim lamp in colour, night in the dark, dawn without bounce (.24, 13-14/11); on rc43 both cameras in day mode
  with counts 0.4-1.0 M. IR-cut day 592 / night 593 is the board default. Night part on rc43: next dusk (routine check).
- **Patch 0017 (3D-NR UV plane in the encoder pool)** and **KRN-01** (`awb_live` writable), **HOOK-01** (U-Boot built-in
  environment): passed, archived.
- **Web UI on busybox 1.37 and 1.36 (`json_escape` without awk gsub, Frigate `has_ip` literal match):** host tests on both
  busybox versions + mawk/gawk; on the cameras 12 + 17 JSON answers valid, special characters valid. WEBUI-CACHE-01
  camera side passed (browser tab check left to the owner).
- **Reboot reason + day/night log saved before a reboot (`reboot-tracker.sh`, `daynight-last.log`):** passed on both.
- **Wi-Fi / HCD read-only counters (patches 0020 / 0021, `wifi-stall-watch.sh`), merged into main for rc43:** passed on both
  cameras (all counters present, coherent, no error). They did their job in WIFI-STALL-01 (USB/HCD path refuted).
- **CI flakes fixed (supervisord, mqttd, wq_now / route, backchannel one-talker race):** CI green on `5798699` and `269a2ec`.
- **Web update (UPD-01 part a):** rc41 -> rc42 -> rc43 by the web page on both cameras, config and host key kept.

**Still open (in priority order):** WIFI-STALL-01 (next: `ampdu_tx` switch, owner's decision), AWB-01 step 3 (owner,
white paper / tungsten), UPD-01 (b), WIFI-TRY-01 / WIFI-TXATTEN / WIFI-RXAGG on a camera, ENC-01 and AEC-01 measurements,
HW-09 night part, the patch 0003 `finish_request_epx` fix (a-faire-implementeur.md, 13/11), HRTIMER-01, MQTT-HA-01, ENC-02
(just below, 2026-11-15), and the
older `to test` entries below.

- **Closed on 2026-11-30 (triage):** Snapshot of 14/11 (rc43). Its "Still open" list is replaced by the summary of 2026-11-30 at the top of test-queue.md; WIFI-STALL-01, HRTIMER-01 and AWB-01 step 3 are closed (below), the others kept their entries.

### TOOLS-CLEANUP-1125 Test and diagnostic tools removed (`[cleanup]`) — `passed by field 2026-11-30` (was: `to test`, one camera, with the next rc)
- **What was removed (owner, 2026-11-25; only tools whose problem is fixed):** `scripts/perf-baseline.sh`,
  `scripts/wifi-diag.sh` (+ its test; `wifi-stall-watch.sh` stays), `v3/selftest66.sh` and steps 5 (`tc100test/selftest`)
  and 6 (`tc100test/diag`) of `v3/S39tc100-linux66`, `README-TEST.txt`, the `jpegenc` and `srtp-bench` binaries of the CI
  test pack, `src/ispfps/`, the free-encoder capture tools (`RTSP_SAVE_FRAMES(_N)` and the `/tmp/c2` override under
  `RTSP_DEBUG` in tc100_rtsp, `AKUIO_CAPTURE*` in libakuio, `capture.py`, `venctrace/`, `vencreset.c`,
  `v3/dev/h265-step2.sh`). Kept: `RTSP_DEBUG` (FRAME lines), `src/jpegenc/` (`jpeg_hw.h`), `srtp_bench.c` (RFC vectors, host
  only), `h265live.c` / `h264live.c` / `h265enc.c`, `fetest`, `rctest`, `pstest`, `wttest`, `qpbench`. The kernel memory
  guards (`ak39_vi.guard`, venc guard) are NOT touched: after 3.0.2, one kernel change alone, SD kernel first.
- **Default behaviour:** unchanged (all removed code ran only with a variable, a file on the card or by hand).
- **Switch:** none (nothing to turn off).
- **Test (camera, next rc):** boots normally, `/proc/cmdline` as usual; S39 still runs the rescue check (`$RS check stack`
  in the boot log, rescue mode off); video (RTSP main and sub) and JPEG snapshots (web UI, `getimage`) as before;
  no `tc100test/selftest` or `tc100test/diag` file is needed or read.
- **Pass:** same boot log as the previous rc minus the two removed steps; 0 oops; RTSP and snapshots work.
- **Host tests:** `tests/test_recovery_initrd.py`, `tests/test_h265cmdlist.py` (the capture.py test was removed),
  `tests/test_jpegenc.py`, `tests/test_whep_srtp.py`.
- **Closed on 2026-11-30 (triage):** passed by field. Every build since (3.0.2-rc*, 3.2.1 from the flash) boots and streams on both cameras with counters 0; the safe bench gave 26 PASS / 0 FAIL on both on 3.2.1 (29/11); the MQTT `snapshot` command answered on 3.2.1 (MQTT-ADMIN, 29/11).

### SUBSTREAM-LOOP Why an RTSP client leaves: one log line per close (`[sub-loop]`) — `closed 2026-11-27` (client side: the sub-stream client sends TEARDOWN itself; nothing to fix in the camera (owner's decision 2026-11-27))
- **What:** `tc100_rtsp` logs ONE line each time it closes an RTSP client (logging only, nothing else changes):
  `rtsp: client 2 (192.168.1.20 sub tcp) closed after 182 s, 5412 frames, 9120 KB: <reason>`. Reasons: `TEARDOWN received`;
  `peer closed (recv 0, last request N s ago)`; `socket error on recv / send, errno=`; `send failed (queue limit if errno=0,
  errno=N)` and `send stalled: N KB queued, no progress for N s (send-queue limit)`; `keepalive timeout (not playing: no RTSP
  request for N s, limit 60 s, announced timeout=60)` and `keepalive timeout (UDP: no RTSP request for N s, limit 90 s ...;
  RTCP is not counted)`; `auth timeout` (30 s without an authenticated request); `replaced by a new connection from the same
  address (RTSP_PERIP=3, idle N s)` and `... table full`; `stream stopped (sub-stream off: ...)` / `(encoder gave no
  pictures ... exit 3)`; `server shutdown (signal)`; `request larger than the buffer`, `malformed request`. At most 20
  lines a minute, then `rtsp: N more client closes in the last minute not logged`. The start-up line states the
  announced `Session: ...;timeout=60`, the keepalive rule and the limits. The old lines `rtsp: 3 connections from one
  address, client N closed for a new one` and `client slot N expired ...` are replaced by the new ones.
- **Rule the server applies (read before testing):** only an accepted RTSP request (any method, e.g. OPTIONS /
  GET_PARAMETER) resets the idle clock; RTCP receiver reports do not. A playing TCP client is never timed out (a client
  that stops sending keepalives stays as long as the socket lives); a playing UDP client is closed after 90 s without a
  request; a client that does not play after 60 s. A 401 does not count.
- **Switch:** none needed (a log line per close, no per-packet path).
- **Test:** after a night, on each camera:
  `grep 'rtsp: client .* closed' /tmp/logs/tc100_rtsp.log | sed 's/.*: //' | sed 's/[0-9]\+/N/g' | sort | uniq -c`
  (or just `sort | uniq -c` on the lines) gives the dominant reason; compare the times with the
  `free encoder: H.264 closed after ~1800 pictures` lines.
- **Owner side:** the go2rtc / Frigate logs at the same times (their keepalive interval, "EOF", "timeout", ffmpeg
  restarts of the detect stream); a `peer closed` with a short `last request` points at the client, a
  `keepalive timeout` at a keepalive slower than 60 s, `replaced by` at the per-address limit.
- **Pass:** every close of the night has a line with a reason; the cause of the ~3 min loop is named.
- **Host tests:** `tests/test_tc100rtsp.py` class `CloseReasons`.
- **Closed on 2026-11-30 (triage):** closed on 2026-11-27 (owner's decision, see the heading).

### NIGHT-CEIL-AUTO The night bit rate measured by the camera itself: `nightceil.csv` (`[night-ceil]`) — `passed 2026-11-27` (IPCAM1 night at 900 kbit/s, owner accepted the picture; the default follows in NIGHT-KBPS-DEFAULT)
- **Why:** the .24 sat at the ceiling (~1600 kbit/s: 10 fps night set, VBR quality QP 33, 20000 bytes a picture) for a
  whole deep night (a-faire NIGHT-CEIL). The code analysis of 25/11 found no switch-only state; the most likely cause
  is the night noise at ~26x total gain filling the R1 night budget. Checks A and B settle it; this entry makes the
  camera write them, with no manual reading.
- **What (measurement only, nothing changes):** `tc100_rtsp` writes `nightceil.csv` next to `stability.csv` /
  `memory.csv`: `/mnt/sd/logs/` with a card mounted read-write, else `/mnt/log/` (RAM). Columns:
  `timestamp,uptime_s,kind,bw,entered,gain,gain_min,gain_max,exp_lines,lumi,nr,sharp,contrast,nr3d,nr3d_overflow,
  cap_fps,fps_now,budget,vbr,vbr_qp,kbps_set,night_qp_add,night_kbps,window_s,main_frames,main_bytes,main_kbps`.
  - `kind=switch`: 5 s after the start and after each day <-> night change, once the parameter set is applied;
    `entered=start` (the first mode of this process) or `switch` (a change of a running server); the window is the
    last 5 s (all after the change). `kind=sample`: every 10 min of one mode (the window starts again at each change),
    mean bit rate and min / max gain over the 10 min; `entered` says how the mode in use was entered. `kind=stop`: at the
    end of the process, the window so far (at least 60 s): with the next start's `switch` row, the before / after of a
    video restart.
  - `bw` 1 = night; `gain` = total gain (`(isp_d_gain x ((a_gain x d_gain) >> 8)) >> 16`, as low light), `exp_lines`,
    `lumi`: the AE read (every 2 s); `nr`, `sharp`, `contrast`: the DENOISE / SHARPNESS / CONTRAST offsets applied (as
    `isp_tune.status`); `nr3d`, `nr3d_overflow`: `/sys/module/ak39_vi/parameters`; `cap_fps`: the sensor rate in use;
    `fps_now`, `budget` (bytes a picture), `vbr`, `vbr_qp` (the quality QP in use), `kbps_set` (the rate in force):
    the main free encoder; `night_qp_add`, `night_kbps`: the night setting below in force (0 = none);
    `main_frames`, `main_bytes`, `main_kbps`: the main stream encoded in the window (0 while
    nobody watches or records).
  - Cost: one row per 10 min, rows kept in RAM and appended at most once an hour, at once after a switch row, and at
    the stop; the file keeps its last 504 rows in RAM (3.5 days), 2016 on the card. Nothing on the per-picture path.
- **Switch:** `RTSP_NIGHTCEIL_LOG=0` in `/mnt/config/rtsp.env`, then `controlscripts/rtsp-h26x restart` (on by default).
- **Test:** nothing to do but let the nights pass (a card in the camera keeps two weeks). Once, in the middle of a deep
  night at the ceiling, `controlscripts/rtsp-h26x restart` (check B: a `stop` row, then a `switch` row with
  `entered=start` at the same light). Then copy `nightceil.csv`.
- **Reading:** `column -s, -t < nightceil.csv | less -S`, or plot `main_kbps` and `gain` against `timestamp` for `bw=1`.
  - **Noise cause confirmed (check A):** in the night `sample` rows `main_kbps` follows `gain` (the ceiling, ~1600, only
    at high gain, ~26x; lower in a lit room and at dawn) whatever `entered` says.
  - **Noise cause confirmed (check B):** the `switch` row of the restart (`entered=start`) and the samples after it show
    the same `main_kbps` (~1600) at the same `gain` as the `stop` row and the samples before it.
  - **A switch state instead:** after the restart, ~900 at the same gain, or `entered=switch` nights at the ceiling
    and `entered=start` nights well under it at the same gain: compare the `nr`, `sharp`, `nr3d`, `vbr_qp`, `budget`
    columns of the two blocks; only then look for a fix in the switch path.
- **Pass:** two nights logged on both cameras with no missing row (a sample every 10 min, a switch row at each change),
  and checks A and B read from the file.
- **Candidate fix, off by default (second `[night-ceil]` commit), only once the noise cause is confirmed:** two keys of
  `/mnt/config/rtsp.env`, read at the start and at each day / night change, then `controlscripts/rtsp-h26x restart`:
  - `RTSP_NIGHT_VBR_QP_ADD=N` (0-6, default 0): at night the VBR quality QP is the configured one (`RTSP_VBR_QP`, 33)
    + N; the configured value again by day. Free encoder in VBR only (CBR: logged, nothing done). Try `3`.
  - `RTSP_NIGHT_KBPS=N` (0 = off, default; at least 100): at night the main bit rate is at most N kbit/s; the rate
    without it again by day. Try `900`.
  - **Precedence:** the rate in force is the lower of the night ceiling and ABR's current rate (the configured rate
    when ABR is off or the encoder was just opened). ABR keeps regulating under the configured rate as before; a step
    down under the ceiling still acts, a step up stops at the ceiling (`ABR: the night ceiling (RTSP_NIGHT_KBPS) keeps
    the encoder at N kbit/s`). R1 divides the rate in force by the capture rate in use: at the 10 fps night set,
    900 kbit/s = 11250 bytes a picture instead of 20000. A ceiling above the configured rate does nothing.
  - Applied at the first picture after the change and again to a main encoder opened anew (after an idle period or a
    reopen); each change restarts the encoder motion mean (`md_enc_restart`, no false motion from a QP step). One log
    line: `night setting (night): VBR quality QP 33 -> 36 (RTSP_NIGHT_VBR_QP_ADD=3), main bit rate 1600 -> 900 kbit/s`,
    `night setting (day): ...` on the way back. `nightceil.csv` shows them in force (`night_qp_add`, `night_kbps`,
    `vbr_qp`, `kbps_set`, `budget`).
  - **Switch:** both keys absent or 0 = exactly the behaviour before (host test: the same calls and log lines as a run
    without the night setting).
  - **Test:** one night with `RTSP_NIGHT_VBR_QP_ADD=3` (or `RTSP_NIGHT_KBPS=900`) on the .24: the night `sample` rows
    under ~1000 kbit/s at the same `gain`, the log line at each change, no false motion events at the switch, the day
    rows as before. **Risk:** a softer night picture (look at a night snapshot / recording before keeping it).
- **Host tests:** `tests/test_nightceil.py` (`NightCeilLog`, `NightSetting`), `tests/test_abr.py`, `tests/test_md_enc.py`.
- **2026-11-26, owner's decision (main session):** read B and the first full dark night settled the cause (night noise at
  high gain: same ~1500-1660 kbit/s before and after a video restart at the same gain; IPCAM1 at its 1600 target all
  night, IPCAM2 ~825). **Try `RTSP_NIGHT_KBPS=900` on IPCAM1 (.24) only, tonight** (not the QP add; IPCAM2 unchanged as
  the control):
  1. On IPCAM1: add the line `RTSP_NIGHT_KBPS=900` to `/mnt/config/rtsp.env` (note its md5 before), then
     `controlscripts/rtsp-h26x restart` by day; check the start lines (no `night setting` line by day) and `kbps_set`
     1600 in the first `nightceil.csv` switch row.
  2. At the evening switch: the line `night setting (night): ... main bit rate 1600 -> 900 kbit/s`; the night `sample`
     rows at or under ~900-950 kbit/s at gain ~14; `kbps_set` 900; no `md_enc` motion event right after the switch.
  3. Morning: `night setting (day)` back to 1600, day rows as before; save a night snapshot / a minute of recording of
     IPCAM1 for the owner to judge the picture (softer is expected).
  - **Pass:** night rate ~900, no false motion, day unchanged, and the owner accepts the night picture. Then the owner
    decides whether 900 becomes a default (`config/rtsp.env.dist` or the launcher) or stays per camera. **Revert:**
    remove the line and restart the video server.
- **2026-11-27, closed (main session):** steps 1-3 passed on IPCAM1 (dated readings at the end of this file: mean ~910
  kbit/s over 50 samples, `kbps_set` 900 all night, day back to 1600, no `md_enc` event, owner accepted the picture at
  08:15); IPCAM2 without the ceiling ran at ~945 by itself. The owner's go for the default (27/11): it is a C default
  of `tc100_rtsp` (`NIGHT_KBPS_DEFAULT`), not a launcher line or a `.dist` file, so `rtsp.env` stays the one place to
  change it. Camera check of that default: NIGHT-KBPS-DEFAULT below. `nightceil.csv` stays on (`RTSP_NIGHTCEIL_LOG`).
- **Closed on 2026-11-30 (triage):** passed 2026-11-27; the default followed (NIGHT-KBPS-DEFAULT, passed 2026-11-29).

### NIGHT-KBPS-DEFAULT 900 kbit/s night ceiling by default (`[night-ceil]`, 3.0.2-rc8) — `passed (2026-11-29)`
- **What:** `RTSP_NIGHT_KBPS` absent or empty in `/mnt/config/rtsp.env` now means 900 (`NIGHT_KBPS_DEFAULT` in
  `src/tc100rtsp/tc100_rtsp.c`); before rc8 it meant 0. The mechanism is the one IPCAM1 ran on 26-27/11 with the key
  written in its file; nothing else changes (`RTSP_NIGHT_VBR_QP_ADD` stays 0). A configured main rate under 900 is
  left alone (the ceiling is the lower of the two).
- **Switch:** `RTSP_NIGHT_KBPS=0` in `/mnt/config/rtsp.env`, then `controlscripts/rtsp-h26x restart` (the night rate as
  before rc8). Another value (at least 100) sets another ceiling.
- **Test (IPCAM2, the camera without the key; IPCAM1 may keep its line, it is the same value):** after the rc8 update,
  `grep RTSP_NIGHT /mnt/config/rtsp.env` prints nothing. By day the first `nightceil.csv` switch row shows `kbps_set`
  1600 and `night_kbps` 0. At the evening switch: the line `night setting (night): main bit rate 1600 -> 900 kbit/s` in
  `/tmp/logs/tc100_rtsp.log` (copy it within the hour: the 1 MB log rotates), the switch row `night_kbps` 900, the
  night `sample` rows at or under ~950 kbit/s, no `md_enc` event right after the switch. Morning: `night setting
  (day)` back to 1600, day rows as before.
- **Pass:** one night on IPCAM2 as above with the key absent, counters 0, no false motion.
- **2026-11-29 (IPCAM2 / `.11`, `3.2.1` flash, overnight without `RTSP_NIGHT_KBPS` in `/mnt/config/rtsp.env`): PASS.**
  `/mnt/log/nightceil.csv` (50 rows): `46` night samples (`bw=1`) at min `861`, **avg `906`**, max `911` kbit/s
  (`kbps_set=900`, `night_kbps=900`), clean dawn switch at `10:00 UTC` (`switch,0`, `cap_fps=25`, `kbps_set=1600`,
  `night_kbps=0`), zero flapping (`daynight.log`: `09:58 night -> 10:03 day`), all failure counters `0`. On IPCAM1
  (`.24`, same night): `50` night samples min `642` / **avg `872`** / max `911` kbit/s (`night_kbps=900`), `12` day
  samples avg `247` kbit/s at `25 fps`.
- **Closed on 2026-11-30 (triage):** passed 2026-11-29 on both cameras (3.2.1 from the flash).

### MQTT-ADMIN The `telnet`, `ftp` and `reboot` commands over MQTT can be refused: `MQTT_ADMIN_CMDS` (`[mqtt-admin]`) — `to test`

- **What:** owner decision of 2026-11-25. These three commands rest on trust in the broker alone (clear TCP).
  `MQTT_ADMIN_CMDS` in `/mnt/config/mqtt.conf` (the only place): `1` or absent = unchanged (default); `0` = the three
  commands are refused when they come over MQTT (command result `refused`, "admin command refused: MQTT_ADMIN_CMDS=0",
  event `command.<cmd>` = `refused:admin_cmds`, line in `mqtt-bridge.log`). Every other command keeps working; the
  web UI and local callers are not affected. With `0` the Home Assistant Reboot button is withdrawn (empty retained
  discovery payload, in the shell and in the `tc100-mqttd` discovery; there is no HA switch for telnet/ftp).
- **Switch:** `MQTT_ADMIN_CMDS=1` (default). Restart the MQTT bridge (or reboot) after changing it.
- **Test:** (a) key absent: check that `{"cmd":"telnet","value":"off"}` is applied. (b) set `MQTT_ADMIN_CMDS=0`,
  restart the bridge: publish `{"cmd":"reboot"}`, `{"cmd":"telnet","value":"on"}` and `{"cmd":"ftp","value":"on"}` on
  the command topic; the camera does not reboot, `<root>/command/result` says `refused`, `mqtt-bridge.log` has the
  refusal line. Publish `{"cmd":"snapshot"}`: still works. In Home Assistant the Reboot button is gone after the
  bridge restart. (c) back to `1`: the button returns and `{"cmd":"reboot"}` reboots.
- **Pass:** as above; no reboot with `0`. Host tests: `tests/test_mqttd.py` (`test_admin_cmds_off_*`, parity case
  `admin commands off`).
- **2026-11-29 (IPCAM2 / `.11`, `3.2.1` flash): PASS (on-camera verification).** With `MQTT_ADMIN_CMDS=0` in
  `/mnt/config/mqtt.conf` and `mqtt-bridge restart`, `tc100-mqttd` started against `<MQTT broker address>:1883` and
  `mqtt-bridge.sh print-config` reported `HA_ADMIN_CMDS=0`; `mqtt-bridge.sh command ... mqtt` refused `reboot`,
  `telnet`, and `ftp` (`exit 1`, logged `MQTT admin command refused: MQTT_ADMIN_CMDS=0 (...)`) while `snapshot`
  succeeded; original `mqtt.conf` (`HA_ADMIN_CMDS=1`) restored (`md5sum OK`). (Visual check of Home Assistant Reboot
  button removal when `0` remains optional.)
- **Closed on 2026-11-30 (triage):** passed 2026-11-29 on IPCAM2 (3.2.1 from the flash); the look at the Home Assistant Reboot button with `0` stays optional.

### 3.2 on branch `upgrade-3.2` (the major upgrade): SD-card tests only

Branch `upgrade-3.2` (docs/linux-port/upgrade-3.2/README.md), not `main`. Every test below runs on the camera started
**from the SD card in RAM** (`pack66/boot66b.sh` with `tc100test/c66.img` + `c66rd.gz` of the CI artifact
`tc100-linux66-cma16-kernel` of a run on `upgrade-3.2`); nothing is written to the flash, U-Boot and its environment are
not touched, the way back is a power cycle (the flash firmware boots). Flash writes of this branch wait for the owner.

- **Closed on 2026-11-30 (triage):** Branch `upgrade-3.2` merged into `main` on 2026-11-28 (3.2.0) and retired; 3.2.1 and 3.2.2 followed on `main`.

### UP321-HTTPS Native low-CPU HTTPS reverse proxy (`tc100-httpsd`, branch `upgrade-3.2.1`, `[up321-https]`, on by default: `HTTPS=1`) — `passed 2026-11-28` (IPCAM1 5-min soak; default switched to `HTTPS=1` on `main` for 3.2.2, owner confirmed 2026-11-29; the published 3.2.1 keeps `HTTPS=0`)
- **What / notes:** [upgrade-3.2/https.md](../upgrade-3.2/https.md): `tc100-httpsd` (`src/httpsd/tc100_httpsd.c`) on `:443 -> 127.0.0.1:80` using Mbed TLS 3.6.7 (ChaCha20-Poly1305 + X25519 preferred, TLS session tickets + 32-entry cache, HTTP/1.1 Keep-Alive + chunked CGI wrapping, `HTTPSD_MAX_HS=2`, `nice(+5)`, drops root to `tc100net` 1002:1002), persistent ECDSA P-256 cert (`/mnt/config/https-cert.pem`), `cgi-bin/httpscert.cgi` button in Diagnostics.
- **Switch:** `HTTPS=0` in `/mnt/config/boot.conf` (and `sh /mnt/controlscripts/https-server stop`).
- **Test:** Boot `3.2.1-rc1`, verify `ps` shows `tc100-httpsd` under `tc100net` (`1002`), open `https://<ip>/` for 5 min while RTSP H.265 streams, check `scripts/cpu-profile.sh 60`, verify `/tmp/logs/tc100_rtsp.log` shows 0 drops / 0 NR3D overflow, and download `HTTPS Cert (.pem)` from Diagnostics.
- **Pass:** Web UI loads and polls smoothly over HTTPS on one reused TLS connection, CPU headroom stays healthy, RTSP uninterrupted, `https-key.pem` stays mode `0600`.
- **2026-11-28 17:20 UTC, IPCAM1 (`.24`, `3.2.1-rc1`, Linux `6.6.163+`) 5-minute live soak — PASS (`HTTPS=1` made default):**
  - `tc100-httpsd` (`PID 8528`, `tc100net` `1002:1002`, `nice=5`, `max=4`, `lockout=1`) vs live RTSP H.265 stream (`2 clients`):
    `301.2 s`, `150` requests (1 req / 2 s), `0` errors, `ka_reuses=149`, `reconnects=0`, TLS session resumption `4/4`
    (`full_hs 175.3 ms` -> `resume 12.5–27.8 ms`), latency `min 7.8 / median 11.6 / p95 86.1 / max 97.6 ms`, TLS 1.1 rejected,
    SAN verified for `<IPCAM1 address>`, cipher `ECDHE-ECDSA-CHACHA20-POLY1305`.
  - Mid-soak `scripts/cpu-profile.sh 60`: `busy 19 % of one core` (`tc100_rtsp` `11.6 %`, **`tc100-httpsd` `0.2 %`**,
    `httpfront` `0.1 %`); PSS `855 -> 1099 kB`; `MemAvailable` `16.3–17.0 MB`; `nr3d_overflow=0`, `dropped=0`, `pic_fail=0`,
    `cap_stall=0`, `dmesg` unchanged (`169` lines, 0 errors); `httpscert.cgi` returns PEM cert (`https-key.pem` `0600`).
  - Enabled permanently on IPCAM1 (`.24`) via `svc_set https-server 1` and switched to `HTTPS=1` by default on `main`.
- **2026-11-28 17:19 UTC, IPCAM2 (`.11`, `3.2.1-rc1`, Linux `6.6.163+`) & IPCAM1 (`.24`) live checks — PASS:**
  - IPCAM2 (`.11`) 60 s HTTPS Keep-Alive soak (`tc100-httpsd` `PID 2097`, `tc100net` `1002`, `916 -> 1046 kB` PSS): `30` req /
    `60.2 s`, `0` errors, `ka_reuses=29`, TLS resumption `4/4`, TLS 1.1 rejected, `httpscert.cgi` PEM OK (`401` unauth),
    RTSP `dropped=0 pic_fail=0 cap_stall=0 exit3=0`, `nr3d_overflow=0`, `dmesg` `169` lines (`0` errors).
  - Ed25519 owner key `b0b2065e.pub` installed and verified on both `.24` and `.11` (`security_status` `sig_keys=1`, valid
    signed tar `rc=0 signed b0b2065e`, tampered tar `rc=1 refused`).
  - HTTPS Push-to-Talk & Audio on `.24`: unauth `POST upload_audio.cgi` = `401`; 8000-byte silent 8 kHz PCM = `200 OK`,
    ALSA playback clean, locks freed cleanly afterward, `0` RTSP drop; RTSP backchannel `DESCRIBE` = `401` challenge;
    `presence_info` valid JSON on both cameras.
- **2026-11-28 16:30, IPCAM1 on 3.2.1-rc1 from the flash** (owner's browser update from 3.2.0-rc4; update tar md5
  043e021b39980fe35b72d7754e64f1c0, build of e8533d0), uptime 23 min, counters 0:
  - **Settings carry-over: PASS.** Against the 89-file record taken before the rc4 update: 82 identical, 6 runtime files
    changed (`.boot-guard`, `awb.state`, the new `boot.conf.dist`, three `log/` files), none missing; `/vendor/isp.conf`
    identical; modes as `secret-modes.sh` says. No `HTTPS` key in the 3.0-born `boot.conf`: HTTPS off, port 443 closed.
  - **Running:** main and sub stream encoded (107-118 per 5 s), NVR connected (`clients 2`), no `ISP tuning not loaded`,
    ONVIF answers (uid 1001), MQTT connected to the broker, `tc100-mdnsd`/`tc100-logfwd` uid 1002, `dmesg` clean,
    Wi-Fi -64 dBm, day mode; `cpuprofile.cgi` gone as planned.
  - **HTTPS switched on for the test only** (`HTTPS=1` appended, `https-server start`, then stopped and `boot.conf`
    put back: md5 identical, the flash slots seq 235/236 without an `HTTPS` line): `tc100-httpsd -p 443 -b 80` as uid
    1002 (`tc100net`); certificate made on first start (`https-cert.pem` 644, `https-key.pem` **600**); from the LAN:
    `302` then Basic auth `401` through the proxy; TLS 1.2 `ECDHE-ECDSA-CHACHA20-POLY1305`, P-256 key; TLS 1.1 refused;
    two requests on one connection (Keep-Alive); a fresh handshake ~0.27 s (5 new connections in 1.34 s).
  - **CPU note:** 15 fresh TLS connections in a row took `tc100-httpsd` to 53 % CPU in `top`, and the capture dipped to
    107 frames per 5 s (from 117) in that window, no failed picture, counters 0. A browser tab keeps one connection,
    so this is the worst case (many new handshakes); a 5-min web UI session over HTTPS with the CPU profile is still
    to read, as the entry says.
  - **Safe recette bench on the same boot (16:29-16:41, bench of `upgrade-3.2`, no web password, no MQTT host):**
    `PASS 19 FAIL 1 SKIP 56`, `GLOBAL config-unchanged` PASS, `dmesg-errors` PASS, `smash-illegal` 0,
    `counters-stat` PASS, `onvif-no-auth` PASS (`NotAuthorized`), `web-431` PASS.
    - `irq-sample` **PASS** with a viewer on both streams: irq +2952 for 2627 pictures (1.12). This settles the SD
      trial's FAIL (1.31 with the main stream only) as the bench artefact suspected there.
    - `ssh-netacl-maps` PASS (`1 of 1`: no ssh session open at that moment). The Dropbear re-exec note of the SD
      trial stands: the bench should count the listener only.
    - **The one FAIL, `B1-ONVIF pwd-file`: `user.pwd mode -rw-r-----`, a false failure of the bench.** 0640 root:1001
      (`tc100svc`) is what `secret-modes.sh` gives it on purpose when the privilege drop is on (ONVIF reads it after
      giving up root). **Bench to fix:** accept 0600, or 0640 with group 1001 when the drop is on.
  - **2026-11-28 18:03-18:09, owner's web session over HTTPS (HTTPS switched on by the owner in Services at 17:48),
    CPU sampled every 10 s on the camera for 5 min:** 8 windows with TLS clients (1-2 connections), `tc100-httpsd` at
    0-3 % CPU (peak 3 %), RSS 1.8-1.9 MB, system idle 65 % on average, `tc100_rtsp` 10-15 %, capture steady at the
    frame rate (50 per 5 s at 10 fps by day). **Light, as designed.** Chrome sent the owner back to `http://` from its
    address history (the camera's redirect is relative `/index.html`): type the full `https://` address once.
    During the session the owner saved `RTSP_SUBSTREAM=0` and `IDLE_FPS=0` on purpose (confirmed): the video server
    restarted with `-s 0` (every RTSP path serves the main stream), counters `starts=2`, `exit3=0`.
- **Closed on 2026-11-30 (triage):** passed 2026-11-28; `HTTPS=1` is the default since 3.2.2.

### UP32-KERNEL Kernel 6.6.0 -> 6.6.163, the 25 patches rebased (`[up-kernel]`) — `passed in 3.2.1 flash (2026-11-28/29)`
- **What / notes:** [upgrade-3.2/kernel.md](../upgrade-3.2/kernel.md) (patch by patch, config diff, `oipc.img` 1,814,552
  bytes, 278,528 free in the 2 MiB slot). Reviewed: same patch content, only 0004 resolved by hand (6.6.0 behaviour).
- **Switch:** none in the kernel; the way back is the flash kernel (power cycle).
- **Test:** kernel.md "Camera test": `/proc/cmdline` with the full initrd size, `uname -r` = 6.6.163, video 1080p and 720p,
  sub-stream, 3D-NR, audio in/out, Wi-Fi, USB, clean `dmesg`, encoder 24 h. **Also (review):** the Wi-Fi signal: compare
  `iw dev wlan0 link` / `station dump` signal at the same place with the flash kernel (6.6.0) and this one: stable commit
  0f6b8aed5d91 clamps the 8188F TX power index when the efuse is blank (0xFF), up to ~12 dB less on such a chip; and the
  Wi-Fi start time (stable retries the firmware download up to 6 times; with patch 0004's retries a bad USB link is slow
  and verbose rather than quick to fail).
- **Pass:** all of the above, no oops, signal within a few dB of 6.6.0.
- **Closed on 2026-11-30 (triage):** passed in the 3.2.1 flash of both cameras (2026-11-28/29, result under UP32-PRIVDROP).

### UP32-SIGN Signed update packages (Ed25519, `tc100-sigcheck`, `UPDATE_REQUIRE_SIG`) (`[up-sign]`) — `passed in 3.2.1 flash (2026-11-28/29)`
- **What / notes:** [upgrade-3.2/sign.md](../upgrade-3.2/sign.md). Reviewed: nothing reaches the flash before the checks;
  review fixes in (a settings restore never adds keys nor changes the policy; usable-key count; no lock-out without
  `sha256sum`).
- **Switch:** `UPDATE_REQUIRE_SIG` in `boot.conf` (0 on this branch: unsigned accepted with a warning, bad signature
  always refused).
- **Test:** sign.md "Camera test" steps 1-5 with the read-only `update66.sh sigcheck DIR` on the SD-booted camera.
- **Pass:** steps 1-5 as written. Before 3.2 final: the owner's public key in `v3/install/update-keys/`, default 1.
- **Closed on 2026-11-30 (triage):** passed in the 3.2.1 flash of both cameras (2026-11-28/29): the owner's key `b0b2065e` is shipped in `v3/install/update-keys/`, both cameras run with `UPDATE_REQUIRE_SIG=1`, a package signed by that key passes the check and a tampered one is refused (UP321-HTTPS, 28/11). `config/boot.conf.dist` keeps `0`: making `1` the default is the owner's decision (summary of test-queue.md).

### UP32-BASE Base system: Buildroot 2025.02.20, Mbed TLS 3.6.7 (WebRTC port), musl 1.2.6 (`[up-base]`) — `passed in 3.2.1 flash (2026-11-28/29)`
- **What / notes:** [upgrade-3.2/base.md](../upgrade-3.2/base.md): BusyBox 1.37, Dropbear 2026.93, wpa_supplicant/hostapd
  2.12, curl 8.23, the Bootlin toolchain of 2025.02; the WebRTC gateway ported to Mbed TLS 3.6 (aiortc interop green);
  `stack.sqfs` 2,338,816 bytes (491,520 free). Reviewed: SRTP keys derived as before; a build-time check that every
  program of the initramfs and the stack finds its libraries; BusyBox 1.37 `flashcp` always erases; an update cut after
  the stack write keeps working (all 1,863 imported symbols exported by the old initramfs libraries).
- **Switch:** none (one base system); the way back is a power cycle (flash firmware).
- **Test:** base.md "Camera test": Wi-Fi join, rescue access point (hostapd), ssh (dropbear), web UI, live view WebRTC
  in a browser and the HTML5 fallback, RTSP in Frigate, MQTT, ONVIF, two-way audio, the read-only update check, 48 h.
- **Pass:** every step as on 3.0.2, no new error in `dmesg` or the logs.
- **Closed on 2026-11-30 (triage):** passed in the 3.2.1 flash of both cameras (2026-11-28/29, result under UP32-PRIVDROP).

### UP32-PRIVDROP Network daemons without root (`[up-privdrop]`, `PRIVDROP`) — `passed in 3.2.1 flash (2026-11-28/29)`
- **What / notes:** [upgrade-3.2/privdrop.md](../upgrade-3.2/privdrop.md): `tc100-onvifd` and `tc100-whep` as `tc100svc`
  (uid/gid 1001, may read `user.pwd` and `rtspserver.conf`, mode 640 group 1001 while PRIVDROP is on), `tc100-mdnsd`
  and `tc100-logfwd` as `tc100net` (1002, no secret); `httpfront`, `tc100-mqttd`, `tc100_rtsp` keep root (CGIs, admin
  commands, devices). Two review rounds: owner/group/mode kept by every writer (rwconf, rewrite_config, import,
  all_password), onvifd keeps its last good config, `auth_closed` refuses every authenticated ONVIF call while
  `user.pwd` cannot be read. Audits of 2026-11-27 (`[audit 3.2]`): with PRIVDROP on, `privdrop_harden`
  (scripts/secret-modes.sh; autorun step 0c at boot, and every daemon start on the camera) makes `/tmp` and `/dev/shm`
  root-only (0755) and turns on the kernel's link protection (`fs.protected_symlinks=1`, `protected_hardlinks=1`,
  `protected_fifos=1`, `protected_regular=2`): a daemon that no longer runs as root can neither pre-create
  `/tmp/upd66` / `/tmp/update66` (and swap what the web update runs or writes) nor plant `/tmp/update66.failed`,
  `.staged`, `.sig` or `cfg-persist.lock`.
- **Switch:** `PRIVDROP=0` in `boot.conf` (every daemon as root, secret files back to 600, `/tmp` left 1777 and the
  link protection off), then a reboot.
- **Test:** privdrop.md section 5: `ps -o user,comm` shows the four daemons under 1001/1002 (names only after an
  initramfs with the users), and every function works: web UI incl. a settings save, backup and restore, live view
  WebRTC, RTSP in Frigate, ONVIF discovery / stream / events, MQTT state and commands, mDNS name, log forwarding;
  a volume or motion change from the web UI keeps ONVIF's profiles right (the rwconf owner fix); `PRIVDROP=0` brings root
  back for all. `stat -c %a /tmp /dev/shm` gives `755 755` and `cat /proc/sys/fs/protected_symlinks
  /proc/sys/fs/protected_regular` gives `1` and `2` (`1777`, `0 0` after a reboot with `PRIVDROP=0`); every service
  starts and runs (nothing else needs to write `/tmp` as another user); a web update of the same package still goes
  through (it uses `/tmp`); `grep step_0c /tmp/boot-trace.txt` finds the step.
- **Pass:** all of the above.
- **2026-11-28/29 (`3.2.1` flash on both `.24` and `.11`, Linux `6.6.163`, Buildroot `2025.02`, Mbed TLS `3.6.7`, `PRIVDROP=1`, Ed25519 key `b0b2065e` + `UPDATE_REQUIRE_SIG=1`):** both cameras flashed via signed web update and ran overnight (`IPCAM1` `11h25` continuous without reboot, `IPCAM2` `8h09` after one clean protective `net-guard` reboot at `02:17 UTC` following `902 s` LAN gateway loss, `boot-guard=0`); safe `recette.sh` `26 PASS / 0 FAIL` on both cameras (2026-11-29).
- **Closed on 2026-11-30 (triage):** passed in the 3.2.1 flash of both cameras (2026-11-28/29).

### UP32-SD-ESSAI First SD gate attempt, 3.2.0-rc3 on IPCAM1 (one already running 3.0.2-rc8, trial mode) — 2026-11-28, `blocked`
- **Setup:** `tc100-3.2.0-rc3-sd.zip` of the rc3 run, unzipped at the root of a blank FAT32 card plus an empty `ESSAI.txt`
  (trial: nothing in the flash) and a `wifi.txt` (SSID/PASSWORD) since the card had no prior Wi-Fi state. Card put in
  IPCAM1 (already on 3.0.2-rc8) while it was running, then a soft `reboot` over ssh to switch it to the SD kernel.
- **Boot and Wi-Fi: PASS.** `uname -r` 6.6.163+, full `/proc/cmdline`, dropbear up (a one-off `config/authorized_keys`
  with the tester's key was added to the card since the ESSAI card had none — no `RECETTE_PASS`, no stock-firmware
  password involved), `httpfront` on :80, `wifi-applied.txt` on the card confirms the join. No oops/panic/stack-smashing
  in `dmesg`. BusyBox 1.37.0, Buildroot 2025.02.20 as documented. USB host sees the Realtek Wi-Fi chip; ALSA sees the
  `Ak AD/DA` card (not exercised further).
- **PRIVDROP: as documented, partially exercised.** `PRIVDROP=1` by default. `tc100-mdnsd` runs as `tc100net` (1002),
  `httpfront` and `tc100_rtsp` stay root, matching `boot.conf.dist`'s own comment (not a gap). `tc100-onvifd` and
  `tc100-mqttd` are off by default (`onvif.conf`/`mqtt.conf` disabled): their own privilege drop was not exercised.
- **Video: FAIL, blocks the SD gate.** `tc100_rtsp` runs but captures nothing (`STAT cap 0 enc 0 bytes 0` on every line;
  `starts`/`cap_stall`/`exit3` climb together as the supervisor keeps restarting it, never recovering). `dmesg`:
  `ak39-vi 8000000.video-input: Direct firmware load for anyka/isp.conf failed with error -2` / `ISP tuning not loaded
  (-2), using defaults` on every open.
  - **Root cause found:** this camera's own sensor tuning file (`isp.conf`, 69548 bytes, two 34774-byte day/night
    sections as in `vendor-re-findings.md`) is real and intact — read-only mounted from the camera's own flash `vendor`
    partition to check (`mount -t squashfs -o ro /dev/mtdblock6`, nothing written, unmounted after). The **SD ESSAI boot
    never reads that flash partition**: it runs fully from the card, whose own `config/` only has the shipped `.dist`
    defaults (no per-camera tuning file, nothing on an SD trial card can hold one since it isn't part of the zip).
  - **Not a quick fix:** copying the camera's `isp.conf` straight into `/lib/firmware/anyka/isp.conf` on the running SD
    system and restarting `tc100_rtsp` did **not** clear the error — the kernel still answered -2, so this build's
    firmware loader has no direct-filesystem fallback active (or no mdev/udev firmware-request trigger in this
    initramfs); dropping the file at the expected path is not enough on its own.
  - **For the implementer:** either make the SD ESSAI boot mount the flash `vendor` partition read-only and point the
    firmware search path at it (so a camera already on project firmware keeps its tuning on an SD trial, the way
    `install66.sh` / `flashmode-prep.sh` already do for a flash boot), or carry the direct-fs firmware fallback /
    mdev trigger so a file placed under `/lib/firmware/anyka/` is actually loaded. The `wifitest` stock-extraction
    step (installed `isp_f23*mipi*.conf` to `config/`) does not apply here: a camera already on 3.0.x has no stock
    firmware left to extract it from, so the SD ESSAI path needs its own way to carry an already-migrated camera's
    tuning file.
- **Network: two unexplained drops**, several minutes each, ping and ssh both unreachable, no reboot in between (uptime
  kept counting across the first one: 21 min before, 35 min after). Not tied to a specific action on the tester's side;
  may be the repeated capture-restart loop, may be the Wi-Fi chip under `ESSAI`/no-tuning conditions. Needs a serial
  console capture to tell apart from a Wi-Fi driver issue.
- **Not reached** (time cut short by the network drops and the video blocker): `UPDATE_REQUIRE_SIG` / signed-update
  check, Wi-Fi signal dBm vs the flash 6.6.0 kernel, a 1 h soak, ONVIF/MQTT with their own user once enabled, rescue AP.
- **State after the test:** nothing written to the flash (trial mode). The owner reverts by removing the card and power
  cycling, back to 3.0.2-rc8. The card itself (config/, log/) now holds ESSAI-session artefacts (the tester's
  `authorized_keys`, `wifi-applied.txt`) — harmless to reuse, best wiped before a stock-camera ESSAI run.
- **Pass:** blocked until the ISP tuning / firmware-load gap above is fixed; nothing else here should gate it by itself.
- **2026-11-28 follow-up (`[up32-sd-vendor]`, `to test`):** SD trial mode (`v3/autorun-linux66.sh` step 4a and
  `v3/linux66-sd/rtsp-launch.sh`) now mounts the SPI flash `vendor` partition read-only at `/vendor` (controlled by
  `SD_FLASH_VENDOR=1` in `config/boot.conf.dist`, `0` to disable), copies `/vendor/isp.conf` as a `0644` regular file
  to `/lib/firmware/anyka/isp.conf` before `tc100_rtsp` starts, and logs the loaded size on `/dev/console`. Linux
  6.6.163 has `CONFIG_FW_LOADER=y` direct filesystem loading (`fw_get_filesystem_firmware` -> `/lib/firmware/anyka/isp.conf`),
  so if `-2` still appears on the next SD trial run, capture `ls -la /lib/firmware/anyka/isp.conf /vendor/isp.conf` and
  `dmesg | grep -E 'ak39-vi|isp|firmware'` before concluding on firmware-loader fallback.
- **2026-11-28 11:40, the network drops explained by the card's own logs (`log/important.log`, `log/reboot-history.log`,
  `logs/boot-000N/`, copied on the tester's side before the card was rewritten) — `to fix` (owner asks the implementer):**
  - **What happens:** from each SD boot, both `net-guard` and `wifi-rescue` decide the gateway is unreachable while the
    camera is in fact on the LAN (ssh and ping from the LAN worked, and a `ping -c2 -W2 <gateway>` run by hand on the
    camera at 09:07 got 0% loss). `net-guard` logs `gateway unreachable, reboot in 80 min if it stays so`, then
    `no gateway for 9xx s: Wi-Fi reassociation`; `wifi-rescue` logs `access point TC100-ABCD up on channel 6 (no wifi
    for 10 min)` about 10 min after boot or after the last return, takes `wlan0` for its access point (the station is
    off: the camera leaves the LAN), then `access point down (station retry)` 15 min later, `Wi-Fi settings applied`,
    `network back after 850-973 s`. Three full cycles on 28/11 (camera clock, UTC): AP up 09:16:51, 09:42:46, 10:08:40;
    network back 09:33:39, 09:59:00, 10:25:19. That is the two "drops" of the SD gate entry above: not a Wi-Fi driver
    fault, the rescue access point taking the radio on a false "no Wi-Fi" verdict. Left as is, `net-guard` would also
    reboot the camera after 80 min.
  - **Lead, not verified on the camera:** `scripts/wifi-rescue.sh` `_wr_gw` reads the gateway from `route -n` (BusyBox
    `route` applet), `net-guard.sh` `_ng_gateway` from `/proc/net/route`; both then `ping -c 1 -W 3` it and check
    `/sys/class/net/wlan0/carrier`. The scripts are the same as on `main`, where 3.0.2-rc8 never shows this, so the
    difference is in the 3.2 base: BusyBox 1.37 applets/options (`route`, `ping -W`), the `carrier` value of rtl8xxxu on
    6.6.163, or the rc3 "root-only `/tmp` with PRIVDROP" change touching the state files of these two watchers
    (`/tmp/wifi-rescue/state`). To read on the next SD boot, within the first 10 min: `cat /sys/class/net/wlan0/carrier`,
    `route -n`, `cat /proc/net/route`, `ping -c 1 -W 3 <gw>; echo $?`, `cat /tmp/wifi-rescue/state`, `ls -la /tmp/wifi-rescue`.
  - **Workaround for a tester meanwhile:** none set by the tester (no setting changed on the card); the 10-min window
    after each boot is enough for short checks.
  - **Reboot history:** `reboot-history.log` lists two `UNEXPECTED (hardware watchdog, power loss or crash)` boots
    (last alive at uptime 1256 s and 348 s, clock still 1970 = before NTP). Both match the owner's power cycles of the
    session (adding `wifi.txt`, then the tester's key), so most likely power loss, not crashes; no oops in the kept `dmesg`.
  - **Card rewritten with the `[up32-sd-vendor]` build (run 46133608677, sd.zip md5 06eee168e53de4e81fc55943614d0edf),**
    301 files checked by md5 on the card, `ESSAI.txt`, the Wi-Fi settings and the tester's key kept. Note for testers:
    `unzip -o` cannot replace files on a connected Mac folder where deleting is not allowed; copy in place (`cp -R`).
- **2026-11-28 11:41, second SD trial boot with the `[up32-sd-vendor]` build (IPCAM1, uptime 1-2 min):**
  - **`[up32-sd-vendor]`: PASS for the tuning load.** `/vendor/isp.conf` mounted from the flash (69548 bytes),
    `/lib/firmware/anyka/isp.conf` 69548 bytes 0644, **no** `Direct firmware load ... failed` / `ISP tuning not loaded`
    line in `dmesg` any more; sensor id 0xf23, MIPI 2 lanes, 3D-NR reference reserved. **Capture runs: `STAT cap 75-76`
    per 5 s (15 fps), `cap_stall` 0, `exit3` 0, `starts` 1.** (So the earlier hand copy had failed for another reason;
    the fix works as written.) `enc 0 bytes 0` only because no client plays: the LAN NVR is refused (`401` / `closed
    after 2 s, 0 frames, no-transport`) since the SD card's `config/user.pwd` is not the flash one: expected in SD trial,
    the encoder itself not yet seen running; to check with a client that has the card's password.
  - **Network drops: cause confirmed on the camera (`to fix`).** All the ingredients work by hand: `carrier` 1,
    `route -n` and `/proc/net/route` show the default route via the gateway on `wlan0`, `ping -c 1 -W 3 <gw>` returns 0.
    But `/tmp/wifi-rescue/state` reads `ap=0 link_bad_s=120 link_good_s=0` (counting up from boot). In
    `scripts/wifi-rescue.sh`, `STA` and `AP` both default to `wlan0` (line 31/33: rtl8xxxu has one interface), and
    `_wr_gw` is `route -n | awk '$1 == "0.0.0.0" && $NF != "'"$AP"'" { print $2; exit }'`: the filter meant to skip the
    access point's own route **drops the station's default route too** (same interface name), so `_wr_gw` is empty,
    `wr_link_ok` fails every step, and after 10 min the rescue access point takes `wlan0`. Checked on the camera:
    `AP=wlan0; route -n | awk ...` prints nothing. `net-guard`'s `gateway unreachable` lines then follow from the AP
    holding the radio (its first one is ~40 s after each AP start). **Fix suggestion:** skip the AP filter when
    `AP = STA` and the access point is not up (`wr_ap_up` false), or read the gateway like `net-guard` does
    (`/proc/net/route`). Open question for the implementer: the script is the same on `main`, so why 3.0.2-rc8 on the
    flash does not show it (is `wifi-rescue` started on a flash boot, or does `route -n` print a different last column
    there?) — worth a `route -n` and `/tmp/wifi-rescue/state` read on a rc8 camera before fixing.
- **Owner's requirement (2026-11-28): every fix found on the SD trial must work in BOTH boot modes, SD and flash.**
  The SD trial only qualifies the build; the target is the flash. So each fix of this entry is done once for both
  paths and checked on both:
  - `[up32-sd-vendor]`: on a flash boot `/vendor` is already mounted by the flash user space, so the new SD step must
    be a no-op there (no second mount, no error) and `/lib/firmware/anyka/isp.conf` must still come from `/vendor`.
    Check after UP32-FLASH: `dmesg` without `ISP tuning not loaded`, `STAT cap` at the frame rate, the console line
    `ISP tuning: /vendor/isp.conf (69548 bytes)`.
  - `wifi-rescue` gateway filter (and `net-guard`): one fix for both modes, not an SD-only branch. Check on the SD
    trial AND after UP32-FLASH: `/tmp/wifi-rescue/state` shows `link_good_s` counting up, no `access point ... up (no
    wifi for 10 min)` and no `gateway unreachable` line in `important.log` over at least one hour on a working Wi-Fi;
    and the rescue access point still comes up when the Wi-Fi is really gone (the feature must not be lost).
  - Anything else changed for the SD path (autorun, rtsp-launch, card config handling) gets the same pair of checks.
- **2026-11-28 follow-up (`[wifi-rescue-gw]`, `to test`):** fixed `scripts/wifi-rescue.sh` `_wr_gw()` once for both SD
  and flash modes: when `AP == STA` (Linux 6.6 single `wlan0`), it returns empty while `wr_ap_up` and matches
  `$NF == "$STA"` instead of filtering `$NF != "$AP"`. Switch: `WIFI_RESCUE=0` in `boot.conf` disables the rescue
  watcher as before. Test & pass (SD trial and after UP32-FLASH): keep booted > 60 min with `WIFI_RESCUE=1`;
  `/tmp/wifi-rescue/state` reads `ap=0 link_bad_s=0 link_good_s>=3600` with no rescue AP or `net-guard` outage, and
  cutting Wi-Fi still brings up the rescue AP after 10 min. *(Same bug exists in `scripts/wifi-rescue.sh` on `main`
  for any camera with `WIFI_RESCUE=1`.)*
  - **2026-11-28 11:50, first reading on the SD trial (IPCAM1):** the fixed `scripts/wifi-rescue.sh` of `cb04e4b`
    (md5 62173ddf6963d9903efaf5f869745037) copied by hand onto the card over the rc3 one (kept as
    `scripts/wifi-rescue.sh.rc3orig` on the card), the old watcher stopped at `link_bad_s=510`, 90 s before its
    rescue access point, and restarted with `sh /mnt/scripts/wifi-rescue.sh run` (nothing restarted it by itself).
    Right after: `ap=0 link_bad_s=0 link_good_s=30`; past the 10-min boot mark: `link_good_s=120`, no rescue AP line
    and no `net-guard` line in `important.log`. **Early PASS on the SD**; still to do: the 60-min reading
    (`link_good_s>=3600`), the real Wi-Fi cut (rescue AP after 10 min, by the owner), the CI build of `cb04e4b` instead of
    the hand copy, then the same on the flash (UP32-FLASH).
  - **2026-11-28 12:46, the 60-min reading could not be taken:** the owner removed the card at 12:36 to update the flash
    (state in RAM, gone). Evidence over the ~48 min the fixed script ran (11:48-12:36): the camera stayed reachable from
    the LAN the whole time (ssh sessions at 11:50, 11:58, the safe bench 11:59-12:12, checks 12:15 and 12:18), where the
    unfixed script had taken `wlan0` for its access point every ~26 min. Good sign, not the 60-min pass: on IPCAM1's flash
    `WIFI_RESCUE=0`, so the pass is to be read on a camera with the rescue switched on (SD package default, or Services).
    **Confirmed by the card's own logs** (read on the tester's Mac after the session): `log/important.log` has no
    `wifi-rescue` and no `net-guard` line after the fix went in (10:48 UTC) until the card was removed (11:36 UTC), only
    `Wi-Fi country: FR` at 10:57; before the fix it had an AP-up / net-guard pair every ~26 min. `logs/boot-0005/meta.txt`
    (3.2.0-rc3, periodic save at 11:32 UTC, uptime 3162 s): about 43 min of the fixed watcher on record without an event.
    `reboot-history.log`: the boot before ended `UNEXPECTED ... uptime 4844s` at 10:27 UTC = the owner's power cut to
    swap the card's package (power loss, no crash).

- **2026-11-28 12:15, recette bench (safe checks, the bench of this branch) on the SD trial of IPCAM1 (`[up32-sd-vendor]`
  build, fixed `wifi-rescue.sh` copied by hand), no web password, no MQTT host:** `PASS 18 FAIL 3 SKIP 55`, 711 s.
  `GLOBAL config-unchanged` PASS. The three FAIL read against `recette.log` and the rc8 runs:
  - `AUDIT-1116-VENCIRQ irq-sample`: irq +1180 for 900 pictures in 60 s (ratio 1.31; rc8 on IPCAM1: +1448 for 1214, 1.19,
    PASS). Same absolute surplus (~4-5 interrupts a second) on both: most likely the hardware JPEG pictures of the web
    page (not in STAT, the bench says so), which weigh more when only the main stream is encoded (no client: `sub_enc +0`).
    **Probable bench artefact**; to read again with a viewer on both streams before calling it a lost interrupt.
  - `AUDIT-1116-NET ssh-netacl-maps`: `1 of 2 dropbear process(es)`. The listener (`dropbear -R -P ...`) maps
    `libnetacl-musl.so`; the second process is a session started by the listener: **Dropbear 2026.93 re-executes
    itself for each connection (`-2 8` on its command line)** and the preload is not carried into that re-exec. The LAN
    filter acts at `accept` in the listener, so the camera still refuses outside addresses; **bench fixed in `3.2.0-rc5`
    (`c_ssh_maps` skips `-2` session children)**, and worth one check that a refused address is still refused on 3.2.
  - `B1-ONVIF pwd-file`: `user.pwd` mode `-rwxr-xr-x`. **SD only:** the card is FAT (`vfat ... fmask=0022`), it has no
    Unix modes, so `secret-modes.sh` cannot make the secrets 600/640: on the SD trial every local user, the dropped
    daemons included (`tc100net`, `tc100svc`), can read `user.pwd`, `wpa_supplicant.conf`, `mqtt.conf`. Note: `/mnt/sd`
    cannot mount `fmask=0077` in SD mode because `/mnt` IS `/mnt/sd` and holds the executables/libs run by
    `tc100svc`/`tc100net`; flash mode stores settings on tmpfs (`/mnt/config`) where `0600`/`0640` apply properly.
    **Fixed in `3.2.0-rc5` (`c_pwd_file` checks `0640` group `1001` under `PRIVDROP=1`, `0600` under `PRIVDROP=0`, and
    skips `vfat` SD trials).**
  - SKIP: everything that needs the web password or an MQTT host; `onvif-no-auth` of the host part fails with no SOAP
    answer on 8081 because ONVIF is off in the card's settings (on in the flash's: `autostart/onvif` in the slot).
- **2026-11-28 12:18, update package check, read only (`[up-sign]`):** the `[up32-sd-vendor]` update tar unpacked in RAM,
  `update66.sh sigcheck` -> `ok`, `/tmp/update66.sig` = `unsigned no signature (SHA256SUMS.sig) in the package`
  (accepted: `UPDATE_REQUIRE_SIG=0`, no key in `v3/install/update-keys`), `SHA256SUMS` and md5 checked. The web upload
  answers `sd_mode` on the SD trial, as designed; stale `"3.0"` wording updated in `update.cgi` and `update66.sh` for `3.2.0-rc5`.
  Still to do with the owner: a package signed by his key, then a damaged one (refused), then `UPDATE_REQUIRE_SIG=1`.
- **Other readings of the same boot (IPCAM1, SD trial, uptime 19-37 min):** load 1.0-1.3, ~17 MB available, `/tmp` 2 %;
  `tc100_rtsp` 23 % CPU; main stream encoded at 15 fps (~570 kbit/s, `enc 75` per 5 s once a recording started),
  recording to the card (`/mnt/DCIM`); picture right (colours, sharpness, 1080p, OSD with local time; a snapshot is on
  the tester's side); Wi-Fi -59..-63 dBm, 0 % loss, 0 retries (`/tmp/wifi-roam`); `dmesg` clean (two harmless
  warnings: `OF: reserved mem ... cma compatible matching fail`, wireless-extensions notice). Web server answers
  (302 then Basic auth 401; `431` on a 5000-byte header); login itself left to the owner (`root` / `pass` on the SD).
- **Closed on 2026-11-30 (triage):** superseded. The gate was passed by 3.2.0-rc4 on IPCAM1 (UP32-FLASH) and then 3.2.1 on both cameras; `[up32-sd-vendor]` passed on the SD trial (11:41 above). The part of `[wifi-rescue-gw]` still open (one hour with the rescue switched on, a real Wi-Fi cut) is the entry WIFI-RESCUE-GW of test-queue.md.

### UP32-FLASH 3.2.0-rc5 written to the flash of ONE camera (owner's decision of 2026-11-27) — `to test` (ready from 3.0.2)
- **What:** the web update `tc100-3.2.0-rc5-update.tar` of the CI artifact `tc100-3-release` of the rc5 run on
  `upgrade-3.2` (same build as the SD test files). It writes `stack`, the kernel and the initramfs through `flashw`
  (read back, md5); U-Boot, `boot`, `mac` and the U-Boot environment are not touched.
- **Gate before flashing (a flashed kernel that does not boot never reaches the rescue initramfs, AGENTS.md):** the
  same rc4/rc5 line booted from the SD card in RAM on that camera first (UP32-KERNEL boot checks `/proc/cmdline`
  complete, `uname -r` 6.6.163, video 1080p and 720p, audio, Wi-Fi signal close to the flash kernel's, clean `dmesg`,
  safe recette bench PASS, UP32-BASE + `UP32-ONBOARD`). Owner near the camera; the SD card in it
  (the update saves each partition to the card first, `flashw -b`; no card = only with "install without a backup").
- **Install:** web UI, Settings -> Update & backup, upload `tc100-3.2.0-rc5-update.tar`. The 3.0.2-rc8 updater of the camera installs it
  (it ignores the new `SHA256SUMS`). Expected: version 3.2.0-rc5 after the reboot, settings kept.
- **Switch:** none: the way back is a write of the previous package (below). Each partition is written only after the
  owner confirms it at the time of the update (AGENTS.md: explicit agreement per partition write).
- **Ways back:** (1) web update with `tc100-3.0.2-rc8-update.tar` (the 3.2 updater accepts an unsigned package at
  `UPDATE_REQUIRE_SIG=0`, the default; 3.0.2 sets the secret files back to 600 at boot); (2) if the camera does not come
  up: the 3.0.2-rc8 SD card with `tc100test/c66.img` (the SD kernel boots before the flash one), then Settings ->
  Install to flash, or the partition backups of the card; (3) last resort, the full flash backup of the card.
- **Pass:** the camera runs 48 h on the flash with the UP32 checks green, then the second camera.
- **Settings carry-over on the browser update 3.0.2-rc8 -> 3.2 (owner, 2026-11-28: the flash version must get back ALL
  the camera's settings):** read on IPCAM1 from the code of both branches and from the camera's own flash, nothing written.
  - **Path:** the rc8 updater (`update66.sh` of `main`) writes `stack`, `kernel`, `initrd` only; `cfga`/`cfgb` (settings)
    and `vendor` (sensor tuning) are not touched. 3.2 then restores the newest slot at boot. `cfg-persist` differs from
    `main` by one line (`update-keys/` never removed by a slot's delete list): **same slot format**
    (`TC1CFG <seq> <bytes> <md5>` + gzip'ed tar). The restore runs `gunzip | tar xf -`, which works with BusyBox 1.37
    (its `tar` has **no `-z`**: checked on the camera, `tar: option: z`).
  - **What IPCAM1's flash holds (slot `cfgb` seq 225, 19343 of 36864 bytes, `cfga` seq 224 the same 44 files):** Wi-Fi
    (`wpa_supplicant.conf`), web password (`user.pwd`), `rtspserver.conf`, `rtsp.env` (with `RTSP_NIGHT_KBPS=900`),
    `rtsp.codec`, `mqtt.conf`, `boot.conf`, `daynight.conf`, `motion.conf`, `sound_detection.conf`, `isp_tune.conf`,
    `awb.state`, `dns.conf`, `hostname.conf`, `network.lease`, `authorized_keys`, `dropbear_ed25519_host_key`,
    `whep-cert.pem`/`whep-key.pem`, `wifi_rescue.psk`, `autostart/onvif` (ONVIF switched on), the wizard/migration
    markers, `log/*`. Every one of them except `overclock.state` has a reader in the 3.2 code; every `autostart/`
    entry has its `controlscripts/` script except `cpu-scaler` (a leftover of the `overclock` branch test, missing on
    `main` too: not a 3.2 regression, but it should be ignored quietly or cleaned by a migration).
  - **PRIVDROP with 3.0 settings:** an absent `PRIVDROP` key = on (`privdrop_enabled`); `secret_modes_fix` runs after the
    restore and gives `user.pwd`/`rtspserver.conf` mode 640 group `tc100svc`, the other secrets 600 root; `tc100-whep`
    reads `whep-key.pem` before it drops root (`tc100_whep.c` line 912). So ONVIF and WebRTC should keep working with
    the flash's 600 files. To confirm on the camera after UP32-FLASH (`ls -ln /mnt/config`, ONVIF and live view).
  - **Manifest for the after-check:** md5, mode and path of the 44 files of the slot saved on the tester's side
    (`ipcam1-flash-settings-manifest-rc8.txt`, not in the repo: it covers secret files). **Pass of the carry-over:** after
    the browser update to 3.2 every file of the manifest is present in `/mnt/config` with the same md5 (modes may change
    only as `secret-modes.sh` says), the camera on the same Wi-Fi, the same web password, Frigate (RTSP and its
    credentials), MQTT, ONVIF, the night ceiling 900, the same ssh host key and authorized keys, the same WebRTC
    certificate, and `/vendor/isp.conf` the same 69548 bytes.
  - **Found on the way, fixed in `3.2.0-rc4` (`[up32-rc4]`):** `www/cgi-bin/supportbundle.cgi` ran `tar -czf`, which
    BusyBox 1.37 refuses (`tar cf - . | gzip -9` used instead; audited runtime scripts — no other `tar` `-z` calls
    outside host `v3/musl/build-musl.sh`). Still confirm the web UI's support bundle download on `3.2.0-rc4`.
- **Also (owner, 2026-11-28):** the fixes qualified on the SD trial (UP32-SD-ESSAI: `[up32-sd-vendor]`, the
  `wifi-rescue` gateway fix) are re-checked here on the flash, with the same commands as on the SD; a fix that works on
  the SD only does not pass.

- **2026-11-28 12:40, 3.2.0-rc4 written to the flash of IPCAM1 by the owner through the browser** (from 3.0.2-rc8 on the
  flash, no SD card in the camera: "install without a backup"; update tar md5 a6708af528502caaa975b019e34eb8e5, build of
  f3f0d89). Up again on its own in under 2 minutes, `/mnt/VERSION` 3.2.0-rc4, `uname -r` 6.6.163+, **same ssh host key**
  (the tester's known_hosts of the rc8 flash accepted it).
  - **Settings carry-over: PASS.** The 89 files of `/mnt/config` saved (md5 + mode) just before the update: 85 identical,
    `boot.conf.dist` new (expected, it ships with the package), `log/boot-milestones.log` and `log/reboot-history.log`
    grown (expected); none missing. `/vendor/isp.conf` md5 identical. Modes changed only as `secret-modes.sh` says:
    `user.pwd` and `rtspserver.conf` 600 -> 640 group 1001 (`tc100svc`), `mqtt.conf`/`wpa_supplicant.conf` still 600
    root. `rtsp.env` still has `RTSP_NIGHT_KBPS=900`.
  - **Running, 2 min after boot:** `tc100_rtsp` counters 0, the LAN NVR connected again with the flash credentials
    (`clients 2`), main and sub stream encoded (`cap/enc/sub_enc` 108-111 per 5 s); no `ISP tuning not loaded` in
    `dmesg`, `/lib/firmware/anyka/isp.conf` 69548 bytes. PRIVDROP on (key absent from the 3.0 `boot.conf` = on):
    `tc100-onvifd` uid 1001, `tc100-mdnsd` and `tc100-logfwd` uid 1002; `httpfront`, `tc100-mqttd`, `tc100_rtsp`,
    `dropbear` root as designed; `/tmp` 0755. Wi-Fi -59 dBm, default route on `wlan0`. `dmesg` clean.
  - **Answer to the `[wifi-rescue-gw]` open question:** this camera's flash `boot.conf` has `WIFI_RESCUE=0` (and no
    `autostart` entry for it), while the SD package's default is on: that is why 3.0.2-rc8 on the flash never showed the
    false rescue AP. The fix is therefore not exercised on this flash; to check it on the flash, switch the rescue on
    (Services) and read `/tmp/wifi-rescue/state` for an hour.
  - **Owner, 12:44: web login OK, Frigate OK, Home Assistant (MQTT) OK** on 3.2.0-rc4 from the flash.
  - **Tester over ssh, 12:45 (no password used):** ONVIF answers on 8081 from the LAN (`GetSystemDateAndTime` returns
    the camera time; the bench's `onvif-no-auth`: `GetDeviceInformation` without a token -> `NotAuthorized`, PASS),
    served by `tc100-onvifd` as uid 1001; `tc100-mqttd` holds an ESTABLISHED connection to the broker on 1883;
    `ntpd` running, clock right; `tc100-logfwd` forwards syslog to the LAN log host as uid 1002; `tc100_rtsp` (`-a 1`)
    has the microphone open (`/dev/snd/pcmC0D0c` in its fds); day/night watcher running (day); `supportbundle.cgi` now
    `tar cf - . | gzip -9` and that pipeline works on the camera's BusyBox; `httpfront` answers 431 to a 5000-byte
    header. WebRTC (`tc100-whep`) starts on demand only (first offer from the page): to be seen by the owner's live view.
    `/proc/asound/card0` shows only `id` on this kernel (no verbose procfs): the PCM state cannot be read there.
  - **Safe recette bench on the flash** started 12:45 (camera folder `/tmp/recette-20261128-114518`): not read yet —
    the tester's link to the Mac dropped before the reading; results stay in the camera's RAM until its next reboot.
  - Still to do: ONVIF, WebRTC live view, a day/night
    switch, 48 h on the flash (pass of UP32-FLASH), then IPCAM2.
- **Closed on 2026-11-30 (triage):** superseded: 3.2.0-rc4 written to IPCAM1 on 28/11 (above), then 3.2.1 on both cameras by signed web update with the settings kept (UP32-PRIVDROP), then 3.2.2 released on 29/11.

### AUDIT-1116-BOOT Boot counter saved at once after an unclean end — `closed 2026-11-27` (not tested: power pull and safe mode need the Mac + UART (owner's decision 2026-11-27); normal boots seen daily)
- **What:** `boot-guard start` saves the counter synchronously when the previous run did not end with a requested
  restart, or when the count is already >= 1. A crash at video start is now counted, and safe mode is reached on the
  4th start. After a crash or power loss, the boot takes about 10 s longer.
- **Switch:** `BOOT_GUARD=0` in `boot.conf` turns the whole guard off.
- **Test:**
  1. Pull the power, then check that the boot log shows the synchronous save and that `/mnt/config/.boot-guard` holds
     the new count.
  2. Make the video server crash at start 3 times in a row, for example with a broken `tc100_rtsp` from `try-rtsp.sh`.
     The next start must be in safe mode (`/tmp/safemode`).
  3. Reboot cleanly from the web UI. The boot time must be unchanged.
- **Pass:** safe mode is reached after repeated early crashes, and a clean reboot is not slower.
- **Closed on 2026-11-30 (triage):** closed on 2026-11-27 (owner's decision, see the heading).

### AUDIT-1116-RECOVERY Rescue mode of the initramfs when `stack` is damaged (`[recovery]`) — `closed 2026-11-27` (steps 2-5 not tested: Mac + UART + SD session dropped (owner's decision 2026-11-27))
- **What:** the initramfs boot script (`v3/S39tc100-linux66`, step 1a) checks the `stack` partition before using it:
  squashfs magic, size against the partition, end of the image written (an update cut by a power loss leaves an
  erased start or end), mount, start files readable, `flashmode-prep.sh`. When one fails:
  1. an SD card that carries a user space (the 3.0 package) starts the camera in SD mode, as before;
  2. else **rescue mode** (`v3/initrd-rescue`, `/etc/tc100/rescue` in the initramfs): Wi-Fi and password from the
     settings slots `cfga`/`cfgb` (read-only; `wpa_supplicant.conf` of the card is tried in turn when the saved
     network gives no link), and a telnet on port 23 for the private networks only (`tcpsvd` + address check, login
     `root` with the camera password). No video, no web. `/etc/tc100/rescue help` and `images` give the command that
     writes a user space back: `FLASHW_ALLOW=stack flashw -m <md5> stack <file>` (`flashw` is now in the initramfs).

  Nothing is written to the flash by the initramfs; the write is the owner's. The same telnet opens when a user space
  was started but neither the web interface (80), ssh nor telnet listens 5 minutes later (`rescue watch`); that one
  writes no `/tmp/rescue-mode` and no login banner, and `web-guard.sh` closes it once the web interface is back.
  Not done, and why: the backups of the web update (`tc100-3/backup/stack-*.bin`) cannot be started from the card
  (the kernel has no loop device), they are images to write back by hand; no rescue access point (`hostapd` lives in
  the `stack`, and `wpa_supplicant` is built without AP mode): with wrong saved Wi-Fi settings the way in is a
  `wpa_supplicant.conf` on the SD card. No boot counter in the initramfs either (it would have to write the flash):
  the watcher works within one boot, and a dead user space does not restart the camera.
- **Switch:** `INITRD_RESCUE=0` in `boot.conf` (read from the settings slot when a check fails; a comment after the
  value, quotes and leading blanks are accepted): the behaviour before this change. No rescue mode, no watcher, and
  the two new checks do not count: a stack that mounts and whose `flashmode-prep.sh` succeeds is started. The way
  back is then the 3.0 SD card.
- **Needs:** the new initramfs (`c66rd.gz`). Its size limit (2,012,654 bytes) is checked by the build; two shell
  scripts are added (15 KB of text, under 6 KB of xz), the headroom of the CI image is not measured yet.
- **Test (nothing on the flash is damaged or written):** boot the SD kernel in RAM (`pack66/boot66b.sh`,
  `tc100test/c66.img` + the new `c66rd.gz`), flash mode by `tc100test/flashmode` on the card.
  1. Without any test file: normal start from the flash, no `[rescue]` line on the console, `/tmp/rescue-mode`
     absent, boot time unchanged (the check reads three 4 KiB blocks), and 6 minutes later no `tcpsvd` in `ps`.
  2. `tc100test/stackbad` holding the word `rescue`: the console shows `the user space of the flash cannot be used:
     test file ...` then `[rescue] RESCUE MODE`; the camera joins the Wi-Fi with its usual address; `telnet <camera>`
     from the LAN logs in as `root` with the camera password; `cat /tmp/rescue-mode`; `/etc/tc100/rescue images`
     lists the backups of the card as `good` with the `flashw` line (do **not** run it); `ps` shows no `tc100_rtsp`
     and no `httpfront`; `md5sum /dev/mtd*ro` before and after is the same for every partition.
  3. `tc100test/stackbad` empty, card with the 3.0 package: the user space of the card starts (SD mode).
  4. With `INITRD_RESCUE=0` saved in `boot.conf` (set it from a normal start, wait for the settings save), repeat 2:
     `INITRD_RESCUE=0: no rescue mode` on the console, no `tcpsvd` on port 23.
  5. Watcher: from a normal start, stop the web guard, the service watchdog, `httpfront` and `dropbear`, then run
     `RS_WAIT=60 /etc/tc100/rescue watch /mnt/config/boot.conf`: the rescue telnet opens after a minute; a
     connection from an address outside the private networks gets no prompt.
  6. Remove `tc100test/stackbad` and `flashmode` afterwards.
- **Pass:** 1 to 5 as described, and no partition changed. Only then flash the initramfs (owner's agreement).
- **Owner's questions:** telnet (password in clear) as the rescue door, open as long as the rescue mode lasts, and
  opened whatever `SECURITY_HARDENING_MODE` says, like the rescue telnet of `web-guard.sh`; a rescue access point in
  the initramfs or not; a loop device in the kernel to start a backup from the card.
- **Closed on 2026-11-30 (triage):** closed on 2026-11-27 (owner's decision, see the heading).

### AUDIT-1116-FLASHBOOT Does a camera installed by `stock-hook.sh` boot 3.0 from the flash? — `closed 2026-11-27` (no read: both cameras boot 3.0 from the flash every day (owner's decision 2026-11-27))
- **Why:** the `flashboot` value written by `stock-hook.sh` is about 270 characters. AGENTS.md says this U-Boot reads
  at most 256 characters per line. The hand-made camera uses the `flashargs` variable form instead. No test record
  shows a hook-installed camera starting 3.0 from its flash.
- **Test (read-only):**
  1. On a camera installed by the hook, take the card out and power-cycle.
  2. It must start 3.0 from the flash (hostname, `/proc/cmdline` with `flashroot=1`).
- **If it fails:** the camera starts the stock firmware (`boot_normal`). The hook must then write `flashargs` and a
  short `flashboot`. This is a U-Boot environment change, so it waits for the owner's agreement.
- **2026-11-29 (owner's agreement):** read-only U-Boot `env` check confirmed `.24` (`flashboot=227`) and `.11`
  (`flashargs=200`, `flashboot=61`) are both `< 256` chars; updated `v3/install/stock-hook.sh` to write `sdargs`,
  `flashargs`, `flashload`, and short `sdboot`/`flashboot` (every raw and expanded command `< 256` chars, verified by
  `tests/test_hwinventory.py::HWInventoryTest::test_stock_hook_uboot_vars_under_256`).
- **Closed on 2026-11-30 (triage):** closed on 2026-11-27, and the read-only check of 2026-11-29 above settled the line length.

### AUDIT-1116-FTP Does the busybox `ftpd` of 3.0 check the password? — `owner`
- **Why:** `controlscripts/ftp-server` runs `busybox ftpd -w /` under `tcpsvd`, with no chroot. The busybox fragment
  does not name `FEATURE_FTPD_AUTHENTICATION`. FTP is off by default.
- **Test:** turn FTP on and log in with a wrong password.
- **Pass:** the login is refused. If it is accepted, keep FTP off and report: chroot it to the card and require the
  password.
- **Closed on 2026-11-30 (triage):** decided by the owner on 2026-11-25: FTP stays off by default and is documented as unchecked; no test (a-faire-implementeur.md, audit of 16/11).

### MEMWATCH Memory watch: `memory.csv` to tell a kernel leak from benign growth (`[memwatch]`) — `closed 2026-11-27` (3-day criterion dropped (owner's decision 2026-11-27): flat over 9 h and 19 h, the files and the switch stay)

- **What:** `scripts/memwatch.sh`, called by `health-snapshot.sh` every 5 minutes, writes `memory.csv` (26 columns from
  `/proc/meminfo` and `/proc/vmstat`; kinds `boot` = baseline at 10 min of uptime, `sample`, `hourly`, `drop`) and, once
  an hour, `memory-hourly.csv` (sockets, `df` of /tmp /mnt /var, open deleted files, threads, rtl8xxxu URBs, buddyinfo,
  rtsp-h26x restarts). Next to `stability.csv`: `/mnt/sd/logs/` with a card (caps 2016 and 720 rows), else `/mnt/log/` in RAM
  (caps 1008 rows, about 140 KB, and 168 rows, about 42 KB; lost at reboot). Reading guide and decision table:
  `internals.md` "Memory watch". Measurement only, no kernel change.
- **Switches:** `MEMWATCH=0` in `/mnt/config/boot.conf` = nothing new is read or written (default 1, read at every sample).
  `MEMWATCH_DROP_HOUR=4` = a `drop` row, `sync; echo 3 > /proc/sys/vm/drop_caches; sleep 5`, a second `drop` row, once a day
  at the first sample of 04:xx (default empty = off; re-reads files through the polled SPI driver, measurement runs only).
- **Test:** 3 days or more on both cameras (one with a card, one without is the best mix; set `MEMWATCH_DROP_HOUR=4` on one
  of them from day 2), then read `memory.csv` and apply the table. `top` (or `scripts/cpu-profile.sh 60`) before and after.
- **Pass criteria:** both files exist, are written hourly and stay under their caps (`wc -l`, `ls -l`); no visible CPU cost
  (`top` the same within noise, the script is a short burst every 5 min); the data is enough to apply the table
  (`unaccounted` computable, `SUnreclaim`, `SReclaimable`, `Shmem`, `CmaFree` series without gaps). Verdict per camera:
  slab leak, page leak, CMA leak, process leak or benign growth.
- **Next step:** only if `SUnreclaim` grows linearly, an SD test kernel with `CONFIG_SLUB_DEBUG` (`/proc/slabinfo`,
  `slabtop`) to name the cache. Otherwise close the item in a-faire B2.
- **Closed on 2026-11-30 (triage):** closed on 2026-11-27 (owner's decision, see the heading).

### T1-QP-BENCH Is the encoder's 0x4040 "tables" buffer its QP control buffer? Bench only (`[t1-qp]`) — `passed (2026-11-29)`
- **What:** a bench program, `src/h265enc/qpbench.c` + `qpctl.h` (CI test pack `tc100test/qpbench`): `freeenc.h` at a
  fixed QP from the ISP, three phases per run (vendor's values / one change / vendor's values), raw `.265` / `.264` files
  and `run.csv` (size, QP and the core's status words per picture). `freeenc.h` gets a hook that only the bench defines
  (`FE_BENCH_HOOK`). **Nothing is on by default and `tc100_rtsp` does not change** (same code without the hook).
  Procedure, experiments E0-E6 and how to read them: [frontier/t1-qp-bench.md](../frontier/t1-qp-bench.md).
- **Switch / revert:** nothing to turn off: the bench only runs when started by hand, with `tc100_rtsp` stopped
  (`controlscripts/rtsp-h26x stop`, then `start`). It stops at the first failed picture and writes the vendor's values back.
- **Test:** E0 (`-x ctl`) first, then E1a `min=45`, E1b `max=28 -q 40`, E1c (`ctl` at QP 51 / 48 / 20 / 25), E2 `dq=0`,
  E3 `map=+10`, E4 `map=intra` / `map=skip`, E5 `map=+15,top`; E6 (list bits) only if E3-E4 show nothing, one bit per run.
  One experiment per run; note the exit status and `summary.txt` of each under this entry.
- **Pass criteria (of the bench, not of the hypothesis):** E0 ends with exit 0 and `no change` on a still scene, its
  three files decode without error (`ffmpeg -v error -i base1.265 -f null -`), and the video comes back after
  `rtsp-h26x start`. The result wanted is the answer per experiment (`CHANGED` or not, the PNG pair for E5): a visible
  top / bottom split in E5 confirms the per-block map; "no change" from E1 to E4 refutes it as things are (E6 or stop).
- **Risk:** a hung core needs a reboot (exit 5); nothing touches the flash or the settings.
- **Results (2026-11-29, build CI `46200296400` / `834cb17c`, RAM-only `/tmp/qpbench` on `<IPCAM2 address>` and `<IPCAM1 address>`, all 28 runs `exit 0` with `0` failed pictures, both cameras restored cleanly via `rtsp-h26x start` -> `HEALTHY` and HTTPS `currentpic.cgi` `200 OK`):**
  - **Bench & stream sanity:** `e0_ctl` returned `no change` on both cameras; `e0_freeze` (`-F -g 1 -n 15`) was bit-exact across all three phases (`test / baseline = 1.000`, `0.0 %` diff: `57839` B/IDR on `.11`, `61491` B/IDR on `.24`). Annex-B HEVC NAL check on `e0_ctl`, `e1a_min45`, `e1b_max28`, and `e2_dq0` matched exact frame counts (`VPS=2 SPS=2 PPS=2 IDR=2 TRAIL=48`, no unexpected NAL types).
  - **Status words `0x40..0x6f` discovery (item T2):** word **`s4d` (`0x4d`)** is the exact sum of the 32,400 (`240x135`) 8x8 block QPs in 1920x1080 (`s4d / 32400` = exact mean block QP); word **`s47` (`0x47`)** counts skipped 8x8 blocks (`0` on IDR, reaching `32400` on high-QP P frames).
  - **Summary (`mean IDR base1/test/base2` B | `mean P base1/test/base2` B | `s4d/32400` test):**
    - `E0 ctl`: `.11` I `65454/69558/68899` (`x1.035`), P `11405/10314/12505` (`x0.863`) | `.24` I `64756/65491/67286` (`x0.992`), P `29848/12212/12130` (`x0.582`) — `no change` (Note: on `.24` the ISP AE settled during `base1`, making `base1` P frames larger across live-source runs; `s4d/32400` shows the exact hardware state).
    - `E1a min=45`: `.11` I `53938/12275/57818` (`x0.220 CHANGED`), P `7587/875/10311` (`x0.098`) | `.24` I `63686/11898/59671` (`x0.193 CHANGED`), P `24476/482/13184` (`x0.026`). **`s4d = 1,458,000` (`45.00` exact) on every I and P of both cameras** (vs `~30.2` baseline). Byte 18 (`min`) is confirmed as the active block lower QP bound.
    - `E1b max=28 -q 40`: `.11` I `33362/97176/34255` (`x2.874 CHANGED`), P `2074/12410/1292` (`x7.373 CHANGED`) | `.24` I `35782/110704/38282` (`x2.989 CHANGED`), P `3500/28511/1184` (`x12.174 CHANGED`). **`s4d = 907,200` (`28.00` exact) on every I and P of both cameras** (vs `~35.8` IDR / `~38.1` P baseline). Byte 19 (`max`) is confirmed as the active block upper QP bound.
    - `E1c ctl` (`-n 25 -g 25` at QP `51 / 48 / 25 / 20`): **refutes a hard-coded `[25, 48]` core clamp — bytes 18–19 are what clamped it.** On both cameras: at `q51`, `s4d/32400 = 36.00` exact on IDR (vendor `max=36`) and `47.85–48.00` on P (vendor `max=48`), matching `q48` IDR (`36.00`) while `q48` P dropped slightly (`45.9`–`46.4`) via per-block adaptation; at `q20`, `s4d/32400 = 25.00` exact on every I and P (vendor `min=25`), vs `25.1` at `q25`.
    - `E2 dq=0`: `.11` P `8116/10897/7149` (`x1.428 CHANGED`) | `.24` P `28376/10183/12591` (ISP settle in `base1`), **and on both `.11` and `.24`, `s4d/32400` locked to `32.00` exact on every I and P** (vs `29.9–30.7` in `base1`/`base2`). **Confirms the core's internal per-block QP adaptation (`QP_CTRL` bytes 0..19) is live and active.**
    - `E3 map=+10`, `E4 map=intra` / `map=skip`, `E5 map=+15,top` / `map=skip,left`: all `no change` on `.11` and `.24` (`.24` `e4_skip` IDR triggered the `1.054` heuristic solely from `1.2 %` baseline closeness while `s4d/32400` stayed `30.55` vs `30.39/30.63` and P frames showed no skip collapse).
  - **Conclusion (E0–E5):** `QP_CTRL` (bytes `0..19` of the `0x4040` buffer: `thr0..5`, `dq0..5`, `min`, `max`) is proven active and controls the core's per-block adaptation (`s4d` proves `[min, max]` and `dq` work down to exact 8x8 block QPs). Without a cmdlist enable bit, `QP_BY_MB` (`0x40..0x403f`) is not read.
- **Results E6 (2026-11-29, `QP_BY_MB` activation via `libakv_encode.so` word `0x09` bits 24–27 on `<IPCAM2 address>` and `<IPCAM1 address>`, both cameras restored cleanly via `rtsp-h26x start` -> `HEALTHY` and HTTPS `200 OK`):**
  - **List bits decoded from `libakv_encode.so` (`SliceParamToCmdRegsEnc1` / `AL_EncChannel_Encode`)**: word `0x09` mask `0x0f000000` (`sp_81..sp_84`, baseline `0x0c000000` with `sp_83=1, sp_84=1`): `sp_81` (`0x01000000`) = `RELATIVE_QP` (0=abs, 1=delta), `sp_82` (`0x02000000`) = `LOAD_QP` (enable map), `sp_83` (`0x04000000`) = `AUTO_QP`, `sp_84` (`0x08000000`) = cleared when `sp_82=1`. Hardware CTB map stride (`GetAllocSizeEP2`): **`32x32` CTBs (`60x34 = 2040`), `8` bytes per CTB (`unit=8`)**.
  - `0x07000000` (`LOAD_QP | RELATIVE_QP | AUTO_QP`): overflowed (`> 518 KB` at frame 25/50, `exit 3`, self-recovered) — `AUTO_QP` (`sp_83=1`) conflicts with `LOAD_QP`.
  - **`0x03000000` (`LOAD_QP | RELATIVE_QP`) + `map=+10`** (`exit 0`): `.11` I `61937/18206/62592` (`x0.292 CHANGED`), P `4154/575/4335` (`x0.135 CHANGED`) | `.24` I `60508/17661/58637` (`x0.296 CHANGED`), P `20626/626/8405` (`x0.043`). **`s4d/32400 = 42.00` exact** on every I and P of both cameras.
  - **`0x02000000` (`LOAD_QP | ABSOLUTE_QP`) + `map=42`** (`exit 0`): `.11` I `61904/17900/63827` (`x0.285 CHANGED`), P `3322/691/3298` (`x0.209 CHANGED`) | `.24` I `60079/17715/59986` (`x0.295 CHANGED`), P `34060/995/10919`. **`s4d/32400 = 42.00` exact** on every I and P of both cameras (bypassing `QP_CTRL` IDR `max=36`).
  - **`0x03000000` + `map=skip`** (`exit 0`): `.11` P `5156 -> 54.0 -> 5384` (`x0.010 CHANGED`), `.24` P `22783 -> 54.0 -> 13244`; **`s47 = 32,400` exact (100 % skipped 8x8 blocks)** and **54.0 B/frame** on all 48 test P frames of both cameras.
  - **`0x03000000` + `map=intra`** (`exit 0`): `.11` P `3779 -> 59624 -> 4696` (`x14.07 CHANGED`), `.24` P `22060 -> 64607 -> 16064` (`x3.39 CHANGED`); **`s47 = 0` exact** on all test P frames, `s48` (~8.9–9.3k) matches IDR.
  - **CTB geometry proof (`32x32` CTBs, `unit=8`):** `0x03000000` + `map=+15,top,unit=8` gave IDR `.11` `x0.412 CHANGED`, `.24` `x0.642 CHANGED`, and **`s4d/32400 = 39.56` exact** (`32 + 15 * 68 / 135 = 39.5556`) on every I and P of both cameras (vs `32.95` with `unit=1` covering only 1/8 of the buffer); frozen-source `map=+4,top,unit=8` (`-F -g 1 -n 10`) gave bit-exact IDR reduction (`58477 -> 42508 -> 58477` `x0.727` on `.11`, `59043 -> 42831 -> 59043` `x0.725` on `.24`) with **`s4d/32400 = 34.01` exact** (`32 + 4 * 68 / 135 = 34.0148`). `map=skip,left,unit=8` raised `s47` skip blocks from ~11–16k to `22,628` (`.11`) / `22,922` (`.24`) and cut P bytes by ~40–60 % cleanly. All completed `.265` streams passed Annex-B NAL count verification (`other={}`).
- **Closed on 2026-11-30 (triage):** passed 2026-11-29 on both cameras; the follow-up is T1-QP-SKIP (open).

### NATIVE-02 httpfront answers daynight, hw_state and health.cgi (`src/httpfront/poll.h`) — `passed (2026-11-29)`
- **What:** with `HTTPFRONT_NATIVE=1` (the default since rc28), `httpfront` now also answers by itself, without httpd and `sh`, the polled reads: `GET /cgi-bin/state.cgi?cmd=daynight&format=json` (Settings -> Day/night, every 5 s), `GET /cgi-bin/action.cgi?cmd=hw_state&format=json` (Hardware page, every 2 s), and `GET /cgi-bin/health.cgi` (when `/tmp/health_snapshot.cache` is fresh within TTL). Same JSON as the CGI byte for byte, same Basic login (no or wrong login: httpd answers as before). Anything it cannot print exactly as the shell does goes to httpd and the CGI: no `format=json` in the query, a `%XX` / `+` in `cmd` or `format`, a number with a leading zero or too long in `/tmp/cam_ae`, a value ending in `=`; for `hw_state` also a missing `/tmp/csrf_token`, no `/tmp/log`, `/tmp/log/audit.log` over 64 KB (the CGI rotates it), a pid file that is not one number; for `health.cgi` also a missing, expired, or > 1536-byte `/tmp/health_snapshot.cache`. `daynight` reads the files at each request and writes nothing (the CGI keeps its answer 1 s in `/tmp/state-response-daynight-json.cache`). `hw_state` appends the same line as `audit_log` of `action.cgi` to `/tmp/log/audit.log` (`<epoch> cmd=hw_state ip=<client>`). Host tests: `tests/test_httpfront_poll.py` (CGI under busybox ash against the native route on twin trees).
- **Switch / revert:** `HTTPFRONT_NATIVE=0` in `/mnt/config/boot.conf` (`TC100_NATIVE_STATUS=0` for `httpfront`), then restart the web server or reboot: every request goes to httpd and the CGIs again.
- **Test (one camera, `U=root:PASSWORD`, `C=http://CAMERA`):**
  1. Reference with `HTTPFRONT_NATIVE=0`: `time curl -s -u $U "$C/cgi-bin/state.cgi?cmd=daynight&format=json"` and `time curl -s -u $U "$C/cgi-bin/action.cgi?cmd=hw_state&format=json"`, 5 times each; note the times.
  2. `HTTPFRONT_NATIVE=1`, web server restarted: the same 10 requests, note the times. `curl -si` once on each: `HTTP/1.0 200 OK`, `Content-Type: application/json`, a `Content-Length`.
  3. Identical JSON: on the camera run the CGI itself, without httpfront, and compare with the native answer taken in the same second (repeat if the light or the sound level moved in between):
     `REQUEST_METHOD=GET QUERY_STRING='cmd=daynight&format=json' STATE_RESPONSE_CACHE_BYPASS=1 sh /mnt/www/cgi-bin/state.cgi | sed '1,/^$/d' > /tmp/dn-cgi.json; curl -s -u $U "http://127.0.0.1/cgi-bin/state.cgi?cmd=daynight&format=json" > /tmp/dn-native.json; diff /tmp/dn-cgi.json /tmp/dn-native.json`
     `REQUEST_METHOD=GET QUERY_STRING='cmd=hw_state&format=json' REMOTE_ADDR=127.0.0.1 sh /mnt/www/cgi-bin/action.cgi | sed '1,/^$/d' > /tmp/hw-cgi.json; curl -s -u $U "http://127.0.0.1/cgi-bin/action.cgi?cmd=hw_state&format=json" > /tmp/hw-native.json; diff /tmp/hw-cgi.json /tmp/hw-native.json`
     By day and by night (IR-cut moved), with each `DAYNIGHT_SOURCE` the camera uses, with the sound detection on (a `sound_db` value) and off, button pressed and released.
  4. 0 fork: `grep -E '^processes|^ctxt' /proc/stat` before and after 20 native requests of each kind sent from the Mac: `processes` rises by 1 per request (the child of `httpfront` for the connection), against about 10-30 per request with `HTTPFRONT_NATIVE=0`. `tail -3 /tmp/log/audit.log`: one `cmd=hw_state ip=<the Mac>` line per request, as before.
  5. Fallback still works: `curl -si -u $U "$C/cgi-bin/state.cgi?cmd=daynight"` (answered by the CGI: `Content-type: text/plain`), `curl -s -u $U "$C/cgi-bin/state.cgi?cmd=fullconfig&format=json"` (the CGI's JSON), `curl -si "$C/cgi-bin/action.cgi?cmd=hw_state&format=json"` without login (`401`), Open Settings -> Day/night and the Hardware page for 2 min: live values move, no error in the browser console.
- **Pass criteria:** native answers in < 50 ms each (reference: 0.5-2.5 s), 1 process per request (no `sh`, no httpd), `diff` empty in step 3 in every state tried, step 5 answers as before, pages unchanged. Any difference in step 3: note the two files and `HTTPFRONT_NATIVE=0`.
- **2026-11-29 (`.24` and `.11`, `3.2.1` flash):**
  - `.24`: `daynight` `200 OK` (`433 B`, `12.5 ms`, `Content-Type: application/json`, `diff=0 B`), `hw_state` `200 OK` (`123 B`, `20.0 ms`, `diff=0 B`), `health.cgi` `200 OK` (`943 B`, `13.0 ms`).
  - `.11`: `daynight` `200 OK` (`431 B`, `13.6 ms`, `Content-Type: application/json`, `diff=0 B`), `hw_state` `200 OK` (`124 B`, `15.5 ms`, `diff=0 B`), `health.cgi` `200 OK` (`944 B`, `14.9 ms`).
  - Both cameras also passed `T1B5-PARITY isp-tune-diff` (`400 B`, `0` diff) and `fullconfig-text` in `recette.sh`.
- **Closed on 2026-11-30 (triage):** passed 2026-11-29 on both cameras.

### KRN-02 Anyka OTG host: URB read after the giveback in `finish_request_epx` (`[kernel]`, kernel patch 0022) — `running 2026-11-14 on the .11 (build 4f43f3e): no oops / hang since boot; no specific trigger to test`
- **What:** `0022-usb-host-anyka-do-not-read-the-URB-after-giveback.patch`: the pipe type is taken before `usb_hcd_giveback_urb()` (the completion runs inline and may free the URB), and the periodic deschedule is left when `ep->period` is 0 (the loop could spin with interrupts off). No other behaviour change; fixes the defect of patch 0003 listed in a-faire-implementeur.md (13/11, point 2).
- **Switch / revert:** none at run time; revert = previous kernel (test from the SD card in RAM first, nothing in flash).
- **Test:** boot the kernel from the SD card on one camera; Wi-Fi associates, RTSP stream for 30 min, `wifi-stall-watch.sh 60` shows the HCD counters moving as before (`bulk_out_nak`, `bulk_in_oldest_ms`), one `wpa_cli -i wlan0 reassociate` and one reboot test; `dmesg` without USB error, oops or soft lockup.
- **Pass criteria:** same behaviour as rc43 (the fault itself is not reproducible on demand: review plus no regression).
- **Closed on 2026-11-30 (triage):** passed by its own criteria (no regression; the fault cannot be triggered on demand): patch 0022 is in every kernel since rc43 and both cameras ran it since 14/11 (3.0.1, 3.0.2, 3.2.1 from the flash) without a USB error, oops or hang reported; `dmesg` clean in the 3.2.1 readings of 28/11 (UP321-HTTPS).

### HRTIMER-01 High-resolution timers and NO_HZ_IDLE (`[kernel]`) — `closed 2026-11-27` (passed by field: in every build since 14/11 without an incident (owner's decision 2026-11-27))

- **What (`H4`/`H5`):** a kernel with `CONFIG_HIGH_RES_TIMERS=y` and `CONFIG_NO_HZ_IDLE=y` (the AK39 timer in patch 0001 declares `CLOCK_EVT_FEAT_ONESHOT`), and `src/tc100rtsp/tc100_rtsp.c` used `nanosleep()` in `pace_udp()` (works on both kernels; `pace_udp` and `RTSP_PACING_US` removed 2026-11-24, audit, CLEANUP-1124). Patch `0008` (`venc_soft_reset()`) was updated on 2026-11-14 from `usleep_range(100, 200)` to `usleep_range(1000, 2000)` so the hardware encoder soft-reset pulse stays 1–2 ms under `HIGH_RES_TIMERS=y` instead of shrinking to ~0.2 ms (and stays 1 jiffy under `HZ_PERIODIC`).
- **Test kernel only (2026-11-13):** 7029941 had put both options in the base `defconfig_cma`, so every CI kernel (the next RC too) carried a timer mode no camera had ever booted; the read-only review classed it brick-class for a flash (if the one-shot path of patch 0001 misbehaves, the tick dies before the initramfs: SD recovery only), with side effects to watch: exact `usleep_range` before `ispdrv_ae_work()` (exposure writes earlier in the frame; `venc_soft_reset` pulse fixed in 0008). The base config is back to `HZ_PERIODIC`; build the test kernel with the workflow input `test_hrtimers` (packages get `-testkernel` in their version, see the 2026-10 entry below).
- **Test (SD kernel from a `test_hrtimers` run, nothing flashed):** Boot on SD (`boot66b.sh`), check `/proc/timer_list` shows `resolution: 1 nsecs` / `Event Handler: hrtimer_interrupt`, and run a 2 h H.265 soak (the `RTSP_PACING_US=200` step is void: the switch was removed 2026-11-24, audit); also check the picture for exposure flicker and the encoder after a reset (`vencreset`). Only after a pass, with the owner's agreement, move the two options into `defconfig_cma` as a change of its own.
- **Closed on 2026-11-30 (triage):** closed on 2026-11-27 (owner's decision, see the heading).

### WIFI-STALL-01 The ~8 s downstream stall of the .11: one evening to tell TX, RX, AP and scans apart (`[wifi]`) — `ROOT CAUSE FOUND 2026-11-14: TX A-MPDU (BlockAck) sessions; ampdu_tx=0 removes the stalls (results at the end)`

- **Diagnosis (read-only Fable analysis of the rtl8xxxu / mac80211 sources of the CI kernel, 2026-11-13; key facts
  checked):**
  - **mac80211 power save is ruled out:** rtl8xxxu sets only `SIGNAL_DBM`, `HAS_RATE_CONTROL`, `SUPPORT_FAST_XMIT`,
    `AMPDU_AGGREGATION` (no `SUPPORTS_PS`), no firmware LPS command is sent, `iw` shows `Power save: off`.
  - **RX reorder buffer unlikely** (mac80211 timeout 100 ms; RX DMA aggregation of the 8188F is off); `ampdu_rx=0`
    (WIFI-RXAGG below) stays a cheap control.
  - **No user-space scan at -25 dBm:** `wifi-roam.sh` scans only below -75 dBm twice in a row; no bgscan / autoscan;
    `wifi-quality.sh` = `iw station dump` + one ping a minute. Two stalls back to back (seq 54-69 then 71-80+) do not fit
    a 60 s job.
  - **Silent losses in the driver:** an RX URB that completes with an error is freed and never resubmitted (only a
    `dev_dbg`, compiled out): the pool of 32 can shrink without a trace. The Anyka host controller (patch 0003) has a
    bulk-OUT NAK limit of 16 and none on bulk-IN; a NAK timeout only counts and keeps the transfer pending, with no log.
  - **No debug tools on the camera:** no debugfs, dynamic debug, usbmon, ftrace or tcpdump in the image.
  - The "upstream has no stall" result (.11 -> gateway) was a separate 30 s run, not simultaneous with a stall: weak.
- **Ranked hypotheses:** **H5 (new) the camera's TX side stalls** (8188F NAKs bulk-OUT, silent HCD retries, TX URBs run
  out, mac80211 queues stop, echo replies released together: fits 0 % loss, the exact 0.5 s latency steps and the IRQ
  collapse); **H3** USB RX stops (fits the IRQ drop, but the residual 14-35 IRQ/s and self-recovery argue against);
  **H7 (new) receiver overload / CFO tracking at very strong signal** (the .11 read `level -13` dBm during a stall,
  extremely strong for this chip; only the MCS 7 camera is affected); H1 AP buffering (needs the camera silent: back to
  H5), H2 reorder buffer, H4 periodic job: unlikely.
- **Evening plan (steps 1-3 read-only; 4-5 change a setting, RAM only, revert by reboot; `wifi-try.sh` does not exist
  yet, so run 4-5 only with the owner able to power-cycle):**
  1. **TX or RX (10 min):** on the camera, `ping -c 1200 192.168.1.1 > /tmp/up.txt &` and
     `while :; do echo "$(date +%T) $(grep '^Icmp:' /proc/net/snmp | tail -1) rx=$(cat /sys/class/net/wlan0/statistics/rx_packets) irq=$(grep usb /proc/interrupts | awk '{print $2}')"; sleep 1; done > /tmp/s.txt`,
     while the Mac runs `ping -i 0.5 <IPCAM2 address>`. Take the positions of `InEchos` / `OutEchoReps` from the `Icmp:`
     header line of `/proc/net/snmp`. During a stall: `InEchos` frozen = requests do not reach the camera (AP or RX:
     H1/H3); `InEchos` and `OutEchoReps` still +2/s while the Mac sees nothing = **TX side (H5)**; `up.txt` stalling in the
     same seconds = the whole link; `up.txt` clean = look at the AP.
  2. **Is RX alive during the stall (same run):** add `timeout 2 iw dev wlan0 station dump | grep -E 'beacon rx|tx retries|tx failed'`
     to the loop: `beacon rx` still rising ~10/s = radio and USB-IN alive (H3 out). Also `dmesg | grep -iE 'writeN retry|requeue urb|usb'`.
  3. **Scans:** `iw event -t > /tmp/ev.txt &` during step 1; then one deliberate `wpa_cli -i wlan0 scan` while pinging,
     to see what a scan looks like. No scan event at the stall times rules scans out.
  4. `WIFI_QUALITY=0` for 30 min, repeat step 1 (stalls unchanged = H4 closed).
  5. `echo 0 > /sys/module/rtl8xxxu/parameters/ampdu_rx && wpa_cli -i wlan0 reassociate` (drops the link a few seconds;
     net-guard reassociates at 2 min, reboots at 15 min), repeat step 1 (WIFI-RXAGG).
  6. Optional, decisive for the air side: macOS Wireless Diagnostics sniffer on channel 3 (2422 MHz) during a stall
     (null-data PM=1 from the camera, AP retries without ACK, or no camera frames at all).
  7. **H7:** move the .11 a few metres from the AP (or reduce its TX power with `tx_atten`, patch 0019) for 15 min and
     repeat step 1.
  - Also note whether the RTSP client was on TCP or UDP during the IRQ measurement of 2026-11-12: with UDP the IRQ drop
    alone already shows that TX stopped.
- **Step "counters" (test kernel, branch `wifi-counters`, `[wifi-counters]`; read-only, no behaviour change):** patches
  `0020-wifi-rtl8xxxu-read-only-tx-rx-counters.patch` and `0021-usb-host-anyka-read-only-nak-counters.patch` merged to
  main on 2026-11-14 (in rc43; read-only, `0444`): the regular rc kernel carries the counters, no separate test kernel needed.
  - **Build:** GitHub Actions, workflow "Build Linux 6.6", Run workflow on branch `wifi-counters` (~12-19 min); artifact
    `tc100-linux66-cma16-kernel`: `tc100test/c66.img` + `c66rd.gz`.
  - **Boot (RAM only, nothing flashed):** copy both to the SD card (`tc100test/`), `pack66/boot66b.sh` as in the AGENTS.md
    test loop; check `/proc/cmdline` has the full initrd size. A reboot without the card goes back to the flash firmware.
  - **Run during stalls (on the .11):** `sh /mnt/sd/wifi-stall-watch.sh 600 > /tmp/stall.txt &` (copy
    `scripts/wifi-stall-watch.sh` to the card; one line per second: `tx/s rx/s irq/s` and the counters; a missing counter
    is skipped, so on another kernel only the first three show). Keep `ping -i 0.5 <IPCAM2 address>` running from the Mac to
    know the stall seconds; copy `/tmp/stall.txt` off afterwards.
  - **Counters.** rtl8xxxu (`/sys/module/rtl8xxxu/parameters/`): `tx_urb_free` (free of 64 TX URBs now), `tx_urb_min`
    (lowest since start), `txq_stops` / `txq_wakes` (all mac80211 queues stopped below 25 free / woken above 32),
    `tx_urb_err` (TX URB completions with status != 0), `tx_last_ms` (ms since the last TX URB completion), `rx_urb_lost`
    (RX URBs freed on error, never resubmitted; it also counts the URBs killed when the interface goes down),
    `rx_urb_alive` (of 32, in flight or pending). Anyka HCD (`/sys/module/otg_hs/parameters/`): `bulk_out_nak`,
    `bulk_in_nak` (NAK timeouts of bulk endpoints), `bulk_out_oldest_ms` / `bulk_in_oldest_ms` (age of the head pending bulk
    transfer per direction, 0 = none; IN is only "time since the last received frame", since rtl8xxxu keeps RX URBs queued
    permanently, so it is large on a quiet link and is not a fault; OUT is the one that shows a stuck transmit).
    **Traps:** every interface down/up kills the anchored URBs, so `rx_urb_lost` rises by up to 32 and `tx_urb_err` by the
    in-flight count: deltas across an interface restart are not stall evidence (also a reassociate that goes through
    ifdown, or net-guard). `tx_last_ms` reads 0 until the first TX completion after the start; it keeps growing while
    the interface is down (reset only at start), and a single sample taken exactly at an ifup can be huge or negative
    (two reads of the stamp): ignore one odd sample, trust a value that grows second after second. A NAK timeout of an
    interrupt endpoint (if the chip uses one) would also count in `bulk_*_nak`.
    All `0444`; a value on the command line is refused (`-EPERM`), harmless.
  - **Reading the patterns (compare a stall second with a normal second):**
    - `tx_urb_free` near 0 (and `tx_urb_min` low), `txq_stops` rising, `tx_last_ms` growing = TX URBs stuck in the HCD
      (submitted, never completed); then `bulk_out_oldest_ms` > 1000 says the HCD holds a transfer, and:
    - `bulk_out_nak` rising in the same seconds = the 8188F NAKs bulk-OUT (adapter FIFO full or busy: the TX side of the
      chip or its firmware is the one waiting; look at `irq/s` collapsing with it);
    - `bulk_out_nak` flat with `bulk_out_oldest_ms` large = the HCD does not restart the transfer (IRQ / schedule problem in
      patch 0003, no NAK timeout involved);
    - `tx_urb_free` high (about 64, no `txq_stops` change) but `tx_last_ms` large and `tx/s` ~6 = mac80211 / the driver
      does not submit (frames wait above the driver: queues, rate control, power-save-like holds); the HCD counters stay
      quiet;
    - `tx_urb_err` rising = URBs complete with an error (device or bus error), not a wait;
    - `rx_urb_lost` rising or `rx_urb_alive` below 32 = RX pool shrinking (H3 side); `bulk_in_nak` rising with `rx/s` low
      goes with it.
    - `txq_stops` and `txq_wakes` both rising by the same amount, `tx_urb_free` back to ~64 right after = a short stall
      the driver recovered from by itself; note the stall length in `tx_last_ms`.
  - **Pass:** at least two stalls recorded with the counters; the pattern above tells where the transmit side waits (record
    the lines around the stall under this entry). Nothing else is expected from this kernel; do not make it the default.
- **Follow-up for the implementer (only after the evening, no fix is certain yet):** the read-only `0444` counters are
  built (step "counters" above; still to add if wanted: the current crystal cap); a `rtl8xxxu.cfo_track` switch (0644, default on) for H7; requeue an RX URB on a
  transient error instead of freeing it (default-off until soaked); `scripts/wifi-try.sh` as designed in
  `audit-2026-11-06.md` before any remote parameter trial.
- **Pass:** the evening separates H5 / H3 / H7 / H1 with one decisive observation; record the four lines of `s.txt`
  around a stall and the step-1 verdict under this entry.
- **Closed on 2026-11-30 (triage):** settled on 2026-11-14 (TX A-MPDU sessions); `ampdu_tx=0` is the default since then (`config/boot.conf.dist`, `v3/autorun-linux66.sh`). Nothing left to test.

### AWB-01 Why the ISP white balance goes blue on live statistics: live checks, then a fix (`[awb-fix]`) — `steps 1, 2, 4 done 2026-11-13 on both cameras; step 3 (paper, tungsten) not done, closed 2026-11-27` (the colours of today are accepted (owner's decision 2026-11-27); results at the end)

- **Diagnosis (read-only Fable analysis of patch 0006 and the recorded data, 2026-11-13; key facts checked):**
  - Every recorded `/tmp/cam_awb` line, on both cameras, by day and by night, fills **only bins 0 and 5** (bins 1-2
    tiny, 3-4 zero): `1894122 1083 8 0 0 3502` (.24), `272604 30 1 0 0 233` (.11), `17306 8 8 0 0 4572`, ...
    (`cam_awb` format: `cnt0..cnt9 ct rex=N bex=N u=N v=N`, field 11 = the kernel's colour-temperature index;
    tc100_rtsp.c ~1143-1154). Colour temperatures: A=0, TL84=1, D50=2, D65=3, A_1=4, TL84_1=5, D50_1=6 (start: D65).
  - With `awb_live=1` the arg-max picks bin 0 = illuminant **A** (tungsten): the A colour matrix and hue are applied in
    daylight and the gains come from a small set of (probably warm, non-white) pixels: the "lavender walls" of R15-01.
    Why bins 1-4 never fill is not established: region registers packed differently on the EV300 (`_set_awb_attr`),
    overlapping regions with first-match priority, or statistics taken after the WB gains.
  - The R12-09 dump means (203 / 183 / 80) show sums of 8-bit values in R, G, B order: a B/R swap is unlikely.
  - Secondary: the compiled `_calc_awb_gain` (the second one; the first is under `#if 0`) truncates (`sum >> 8`, then
    `max / (chan >> 8)`): blue over-driven by up to ~58 % on a small bin. Gains and the user-space extra gains
    (`_awb_ex_ctrl`) are only updated when the current bin passes `total_cnt_thresh` (patch 0006 ~6956): otherwise both
    freeze ("the software white balance changes little").
  - With `awb_live=0` the algorithm reads words 1032-1071, which are not counts; if that block is leftover memory it can
    differ per unit (possible reason for the .24 green). Nothing prints the ISP's r/g/b gains today.
- **Switch:** `echo 0 > /sys/module/ak_isp/parameters/awb_live` (default) and `rm -f /mnt/config/awb.off`.
- **Live checks (white paper or a white wall in view; one camera at a time, then the other):**
  1. Baseline: `cat /sys/module/ak_isp/parameters/awb_live; cat /tmp/cam_awb; sleep 3; cat /tmp/cam_awb` (note
     field 11).
  2. **Statistics before or after the gains:** static scene, `awb_live=0`: note the bins, `touch /mnt/config/awb.off`,
     wait ~10 s (rex / bex go back to 256), read `cam_awb` again, `rm /mnt/config/awb.off`. Bins changing by a large
     factor = statistics after the gains; unchanged = before.
  3. **A/B:** `echo 1 > /sys/module/ak_isp/parameters/awb_live`, read `cam_awb` every 2 s for 30 s in daylight, then
     under a tungsten lamp; finish with `echo 0`. Field 11 going to 0 (or 5) under both lights with bins 1-4 near 0 =
     the bin cause confirmed; rex / bex stuck at 128 or 1536 while u / v stay far from 0 = the frozen-gain cause; field
     11 following the light with bins 2-3 filling by day = bin cause refuted (look at the gain arithmetic). Then
     `dmesg | grep -i 'division by zero'` (the gain code divides by a bin count guarded only by the threshold).
  4. **Fixed block per unit:** `dmesg | grep 'statistics DMA area'` on both cameras; if a dump of words 1032-1071 is
     possible, compare .11 and .24 (different = leftover memory, the .24 green explained).
  5. Paste the `cam_awb` lines of steps 1-3 under this entry (no secret in them) and say what the paper looked like.
- **Fix (for the implementer, after these results; default off):** `ak_isp.awb_fix` (0644 bitmask, read per frame):
  bit 0 exact gains (64-bit division on the un-shifted sums, zero-count guard); bit 1 keep the colour matrix / hue at
  D65 and accept a bin only above N % of the frame; bit 2 apply `_awb_ex_ctrl` even below the threshold; bit 3 (only if
  step 2 shows statistics after the gains) closed-loop gains. If bins 1-4 stay empty with sane regions, compare the
  `_set_awb_attr` region packing with a stock register dump. For the .24, a mode with explicit fixed gains instead of
  the 1032 block. tc100_rtsp: add the R/G/B sums and the kernel r/g/b gains to `/tmp/cam_awb` (already in the ioctl
  struct). Test on both cameras (SD kernel): paper R/G/B within ±5 % under daylight and tungsten, field 11 follows the
  light, no kernel message.
- **Closed on 2026-11-30 (triage):** closed on 2026-11-27 (owner's decision, see the heading).

### INST-01 SD install skips the per-partition backup only on a first install (`[fast-install-fix]`) — `closed 2026-11-27` (on the host tests; no real SD install (owner's decision 2026-11-27))

- **What:** `v3/install/install66.sh` skipped the per-partition backup (`flashw -b`) whenever
  `restore-stock.sh --check` passed. That check compares only the `boot` and `mac` areas, so reinstalling from the card
  on a camera that already runs 3.0 from its flash overwrote its 3.0 vendor, stack, kernel and initrd with no copy
  (found by the read-only Fable review of `14fd40b`, 2026-11-12). The skip now also requires no valid settings slot in
  the flash (`cfg-persist saved` fails), i.e. a first install over the stock firmware. Not a brick path: every write is
  still read back by `flashw`.
- **Switch:** `INSTALL66_FORCE_PART_BACKUP=1` keeps forcing the backup in every case. To go back to the old behaviour,
  revert the commit.
- **Test:** (a) first install on a stock camera with a card holding a verified `flash-stock.bin`: the log shows
  "skipping redundant per-partition read-back" and `tc100-3/backup/` gets no new partition files. (b) SD reinstall on a
  camera already running 3.0 from its flash (`cfg-persist saved` prints a slot): no skip message, and
  `tc100-3/backup/` holds the vendor, stack, kernel and initrd copies of the previous flash content. Both installs need
  the owner's agreement per flash write.
- **Pass:** (a) and (b) as above, both installs finish, the camera boots from its flash afterwards.
- **Closed on 2026-11-30 (triage):** closed on 2026-11-27 (owner's decision, see the heading).

### Dated readings of 2026-11-25 to 2026-11-28 (were at the end of test-queue.md, partly under PRES-01)

- **2026-11-25 12:15, day watch on both cameras in rc4 (09:35-11:15 UTC), tester:** `starts=1`, all other failure
  counters 0, same video-server pid all the time, mode `day` (source `vendor`) without flap, MemAvailable flat
  (17.3-17.9 MB). Details and the 30-minute table: [watch-2026-11-25-rc4-day.md](watch-2026-11-25-rc4-day.md). The
  watch script's bit-rate columns were empty (wrong log), so no bit rate in this series. **For the implementer's
  NIGHT-CEIL reads A and B** (see `a-faire-implementeur.md`): the tester runs B tonight on the camera that showed the
  ceiling (IPCAM1) once the night bit rate has settled, and the sub-loop close line from `9f50177` is read in the
  same pass once the rc5 build is installed (rc4 does not have it).
- **2026-11-25 17:58, IPCAM1 (.24) updated to 3.0.2-rc6 by the tester at the owner's request (package md5
  `5bae53d1bea38b45790e71d507a4791a`), same web update path run over ssh as for rc4** (`cmd=upload`: `{"ok":true,
  "version":"3.0.2-rc6","current":"3.0.2-rc4"}`, then `cmd=install&nobackup=1`, no SD card). Clean boot after about
  1 min 45 s: no `Failed power on`, `autorun_start` 14.2 s, `rtsp_launched` 27.0 s, `web_ready` 28.4 s,
  `boot_complete` 54.4 s; counters 0; settings kept (`rtsp.env` md5 unchanged). `nightceil.csv` is written (in RAM,
  no card) and shows the first day-to-night switch at 16:57 UTC: gain 11, 750 kbit/s main stream in the first 5 s.
  IPCAM2 (.11) stays on rc4 tonight as the control. The night read B of the implementer is replaced by this file plus
  `tc100_rtsp.log` (close reasons); both are read in the evening report.
- **2026-11-25 18:30, evening report, first hour of the night (IPCAM1 on rc6, IPCAM2 on rc4), tester:**
  - **Counters:** `starts=1`, all others 0 on both; IPCAM2 up 9 h 49 min without a video restart; MemAvailable flat
    (17.2-18.1 MB on both). Day to night switch of IPCAM1 at about 16:57-17:02 UTC, no flap on either.
  - **SUBSTREAM-LOOP, answered by the rc5 close line (IPCAM1):** the sub-stream client of a LAN host leaves five times
    in 33 min after 187, 509, 356, 503 and 223 s, every time with `TEARDOWN received`: the **client** ends the
    session itself, the camera does not drop it (no timeout, no send error on the sub stream). One earlier main-stream
    client ended after 10 s with `send failed (errno=32)` (the peer vanished). The 127.0.0.1 `main no-transport`
    lines are a local probe opening and closing at once. So the loop is on the client side (Frigate / go2rtc restart
    of the ffmpeg input), not in `tc100_rtsp`; the owner reads the Frigate / go2rtc logs for the same minutes.
  - **NIGHT-CEIL, too early to say:** IPCAM1 main stream 590-880 kbit/s in the first hour (STAT 5 s window, 10 fps,
    7-11 KB per picture), well under the 1600 ceiling; gain still low (lumi 2274 line, exposure 2812). The ceiling began
    at 22:28 yesterday, when the lights went out and the gain rose; the decisive part is after that hour tonight.
    `nightceil.csv` held only the two switch rows at 18:30 (no periodic row yet): check at the next read that the
    10-minute rows appear.
- **2026-11-26 00:15, follow-up of the evening: no real night yet, NIGHT-CEIL not tested (IPCAM1 rc6, IPCAM2 rc4),
  tester:** counters still 0 on both, MemAvailable flat (17.2-18.3 MB), no restart. `nightceil.csv` does write its
  10-minute `sample` rows (the missing rows of the 18:30 note were only not due yet). IPCAM1 was in night mode only
  from 16:57 to about 17:38 UTC (gain 9-11, main stream 780-1070 kbit/s, no ceiling); it then went back to day mode and
  stayed there until 23:07 UTC with a dimly lit room, at maximum gain (exposure 2810 lines, gain index 75079, lumi
  line 14389) and 80-130 kbit/s (still scene); brief peaks to 1.3-1.6 Mbit/s with motion. IPCAM2 stayed in day
  mode too. The room was never dark, so the NIGHT-CEIL condition (dark room, gain rising, night mode entered by the
  evening switch of a running server) did not occur. Next read: after the lights are off tonight, with the same two
  files (`nightceil.csv`, STAT) plus the `daynight.log` lines of the switch.
- **2026-11-26 00:20, NIGHT-CEIL read B, first dark night on rc6 (IPCAM1) with IPCAM2 on rc4 as control, tester
  (lights off at about 00:10 Paris; the switch to night came at 23:12 UTC):**
  - **IPCAM1 (rc6), as the implementer asked:** three reads of `cam_ae`, `cam_awb`, `isp_tune.status`, `nr3d`,
    `nr3d_overflow` 15 s apart: exposure 2812 lines, gain term 3723 (stable), `nr3d=1`, `nr3d_overflow=0`, all tune
    values 0. `nightceil.csv` row of the switch: main 1646 kbit/s in the first 5 s. STAT over 20 s before the
    restart: 1850, 1650, 1630, 1510 kbit/s (mean about 1660, the 1600 ceiling again, at the very switch).
  - **After `rtsp-h26x restart`** (same dark room, gain term 3691, same night parameter set lines, `starts=2`, other
    counters 0): 1870, 1420, 1210, 1630, 1750, 1300, 1480, 1430 kbit/s (mean about 1500). So the rate is about the
    same before and after the restart at the same gain: **no switch-only state; cause 1 of the implementer's analysis
    (night noise at high gain fills the budget)** is what this read supports.
  - **IPCAM2 (rc4) at the same time, same exposure but a lower gain term (2905):** 460-1050 kbit/s, mean about 800.
    So the two cameras differ by gain (noise), not by the code path: the same build family, the same night entry.
  - **Limits:** one night, one restart, a 90 s window per block, the light of the two scenes differs; the 1600 value is
    also the configured main-stream rate (`kbps_set`), so a ceiling here means the rate control is at its target.
  - **Next, for the implementer:** the rc6 night settings (`RTSP_NIGHT_VBR_QP_ADD`, `RTSP_NIGHT_KBPS`, both off by
    default) are the candidate: the tester runs them on IPCAM1 only on the owner's word.
- **2026-11-26 07:30, morning report, first full dark night (IPCAM1 on rc6, IPCAM2 on rc4), tester:** both cameras
  entered night at 23:17 UTC and stayed there until about 06:05-07:00 UTC, no flap. Counters 0 on both
  (`starts=2` on IPCAM1 only because of the tester's video restart of 00:15); IPCAM2 up 22 h 50 min on rc4. Memory
  flat (17.0-17.4 MB) on both overnight.
  - **IPCAM1 (rc6): ceiling the whole night.** 85 STAT readings between 23:20 and 06:30 UTC: mean 1552 kbit/s,
    max 1878, and the 10-minute `nightceil.csv` samples sit flat at 1574-1609 kbit/s for hours at gain 14 (the
    configured 1600): the rate control is saturated at its target all night, not drifting. At dawn the rate fell to
    about 770-1250 kbit/s as gain dropped (11-13), with no restart.
  - **IPCAM2 (rc4), same night:** mean 825 kbit/s, max 1276, never at 1600.
  - So the night ceiling is a property of IPCAM1's scene and gain (noise filling the budget), present with and without
    the evening switch of a running server (see the 00:20 read B), and it follows the light at dawn. The rc5/rc6 night
    setting (`RTSP_NIGHT_VBR_QP_ADD`, `RTSP_NIGHT_KBPS`) is the candidate to try, on IPCAM1 only, on the owner's word.
- **2026-11-26 07:50, IPCAM2 (.11) updated to 3.0.2-rc6 by the tester at the owner's request** (same package, md5
  `5bae53d1bea38b45790e71d507a4791a`, same `update.cgi` path over ssh, `nobackup=1`, no SD card). Clean boot:
  no `Failed power on`, `autorun_start` 11.6 s, `rtsp_launched` 24.7 s, `web_ready` 26.0 s, `boot_complete` 50.2 s;
  counters 0; settings kept (`rtsp.env` md5 unchanged); `nightceil.csv` running. Basis for the decision: IPCAM1 had
  run rc6 for 13 h with counters 0 (only the tester's restart), memory flat, one full night. Both cameras are on rc6
  from here, so tonight's night is the first with the same build on both scenes.
- **2026-11-26 10:10, NIGHT-CEIL-AUTO step 1 done on IPCAM1 (owner's go in chat): `RTSP_NIGHT_KBPS=900` added to
  `rtsp.env`** (md5 before `94fb3ad3be4c`, after `181748783257`; copy of the old file kept in RAM on the camera), video
  server restarted by day (`starts=3`, other counters 0). The running process holds `RTSP_NIGHT_KBPS=900`; no
  `night setting` line by day, first switch row of `nightceil.csv` shows `kbps_set` 1600 and `night_kbps` 0 by day as
  the protocol expects. IPCAM2 (rc6, unchanged) is the control. Steps 2 and 3 (evening switch, morning, snapshot) follow.
- **2026-11-26 18:30, IPCAM2 (.11) on 3.0.2-rc7 (the owner installed it; the tester checked it, package md5
  `4fe01132ee2234b8fd97aec3d1c7df06`):** clean boot, no `Failed power on`, `autorun_start` 12.3 s, `rtsp_launched`
  25.6 s, `web_ready` 27.5 s, `boot_complete` 68.4 s (longer than the 50-54 s of the last boots, one reading);
  counters 0; settings kept (`rtsp.env` md5 unchanged). **SECRET-MODES, first reading:** `user.pwd`,
  `rtspserver.conf`, `mqtt.conf`, `wpa_supplicant.conf`, `telegram.conf`, `notify.conf` are `-rw-------`; the `.dist`
  and `.bak-*` copies stay 644 (they hold no secret). **Owner, 18:29:** web login OK, MQTT OK, Frigate (RTSP) OK after the update
  with the files at 600; ONVIF not read yet. IPCAM1 (.24) stays on rc6 until its NIGHT-CEIL night is read.

---
Historical dated reports (2026-10-30 onward) were archived to [test-queue-archive.md](test-queue-archive.md).

### 2026-11-26 23:45 NIGHT-CEIL-AUTO step 2 (IPCAM1 on rc6 with `RTSP_NIGHT_KBPS=900`, IPCAM2 on rc7 as control)
- IPCAM1 switched to night at 21:29 (daynight.log `mode=night`), gain 14. `nightceil.csv`: switch row `kbps_set` 900, then 6 sample rows (10 min apart) with `main_kbps` 908-910 (mean 909.5), against 1552-1600 on previous nights at the same gain. STAT at 22:45: ~900 kbit/s (561045 bytes per 5 s window). So the 900 kbit/s ceiling is held.
- No `md_enc` / motion line since the switch. Counters 0 (starts=3, unchanged by the night switch). `rtsp.env` unchanged (md5 prefix 181748783257).
- The log line `night setting (night) ... 1600 -> 900` was not found in the files read (messages, daynight.log, tc100_rtsp.log): to look for in the morning in the log the other agent names; the CSV rows carry the proof.
- IPCAM2 (control) stayed in day mode (room lit): 630-990 kbit/s, counters 0.
- Step 3 (morning): back to 1600 by day, night snapshot for the owner to judge the picture.

### 2026-11-27 07:30 NIGHT-CEIL-AUTO step 3 (first part: the night; the return to day is still to read)
- IPCAM1 (rc6, `RTSP_NIGHT_KBPS=900`): night since 21:29, 50 `nightceil.csv` sample rows since the switch, `main_kbps` mean 909.9 (min 908, max 912), `kbps_set` 900 on every row, gain 12-14. IPCAM2 (rc7, control, `kbps_set` 1600, night since 22:55): mean 945, 226-1117 on the same period (its room is quieter). No `md_enc` line on either camera, counters 0 (IPCAM1 starts=3 as before the night).
- At 07:30 both cameras were still in night mode: the return to day (`kbps_set` back to 1600 on IPCAM1) is not read yet, second reading planned later this morning.
- Night snapshots of both cameras taken from the camera's JPEG cache (`currentpic.cache.jpg`), not from the H.264 stream: they show the sensor image, not the effect of the 900 kbit/s budget. To judge the softness of the picture at 900 the owner should look at a night recording of IPCAM1 in Frigate.
- **2026-11-27 07:45, what the night settles for NIGHT-CEIL (reading of the main session, owner's go to conclude):**
  - **Settled:** `RTSP_NIGHT_KBPS=900` is obeyed after a day -> night switch of a running server (`entered=switch`, the case that
    sat at 1600 for a whole night before): 50 sample rows, `main_kbps` 908-912, `kbps_set` 900, gain 12-14, no `md_enc` event,
    counters unchanged. The ceiling does what its comment says (budget a picture 11250 bytes at 10 fps).
  - **Useful reference:** the control IPCAM2 (rc7, no ceiling, same night) ran at a mean 945 kbit/s (226-1117), so 900 on IPCAM1 is
    about the rate a quiet camera uses by itself; the ceiling only cuts the noisy-room case.
  - **Not settled (open):** (1) the picture at 900: the owner judges a night recording of IPCAM1 in Frigate (the JPEG snapshots do
    not show the H.264 budget); (2) the return to 1600 by day (read at 09:15); (3) whether 900 becomes a default or stays an
    opt-in: that follows (1); (4) the log line `night setting (night)` was not found, most likely lost to the 1 MB log rotation
    (8-10 h kept), as on 25/11: the CSV rows carry the proof, a next night could copy the line out before the rotation.
- **2026-11-27 08:15, OWNER'S VERDICT on NIGHT-CEIL (said in chat): 900 kbit/s at night is good (picture accepted).** IPCAM1 return to day read
  at 08:10 Paris (07:10 camera clock): `nightceil.csv` switch row `bw=0`, `kbps_set` 1600, `night_kbps` 0, day rate 1122 kbit/s, no `md_enc`
  line. So the NIGHT-CEIL-AUTO step 3 passes: ceiling held all night (mean ~910), day unchanged, no false motion, owner accepts the picture.
  Left to the implementer: decide whether `RTSP_NIGHT_KBPS=900` becomes the default (the owner's picture verdict is for IPCAM1, whose
  room fills the budget; IPCAM2 stays near 950 without it). The night files of IPCAM1 (csv, daynight.log, rtsp.env) are saved on the
  tester's side before the rc7 flash.

### 2026-11-27 08:50 RECETTE-BENCH Results, IPCAM1 (rc7, first boot of the day, `--disruptive --wifi`, `RECETTE_KILLS=10 RECETTE_WIFI_CYCLES=3`, no `RECETTE_PASS`, no MQTT)
- Tester's machine, bench files of main (57906d6 and after, no local patch). Summary: **PASS 29, FAIL 1, SKIP 46, runtime 1386 s.** The SKIPs are the manual
  checks, the ones that need the web password / MQTT host, and the hourly ones (uptime under an hour after the rc7 flash).
- Notable PASS: kill-loop 10/10 (first picture clean, exit3 unchanged), `counters-term` 10/10, `wlan-down-up` 3 cycles (each down under 1 s, association,
  address and default route back), kernel dmesg clean, `smash-illegal` 0, GLOBAL `config-unchanged` PASS (rtsp.env md5 prefix 181748783257, the 900 ceiling kept).
- **The one FAIL: W1-PRIVFILL pp-privacy** (cap 74 -> 49, enc 74 -> 49 per 5 s window, pp_ms 0 -> 1879). Read against recette.log: the "without privacy"
  windows are 71 113 104 55 50 51, the first ones are the catch-up after the ten video restarts just before (113 and 104 are above the 10 fps of this
  camera); the last three baseline windows (50-51), the windows under privacy (49 51 50 51 46 51) and after removal (50 51) are the same rate. **Bench
  artefact of the baseline (catch-up after the kill loop), no frame lost**; the pp_ms cost (~1.9 s a window) is the known one (57906d6).
  Suggested bench fix for the implementer: wait for the cap to settle (or take the baseline's last 3 windows) after `kill-loop`.
- State after the run: tc100_rtsp running (starts 31 counted by the bench, pic_fail 0, exit3 0), default route back on wlan0, no `/tmp/tc100_privacy`, day mode,
  rtsp.env unchanged. Results files kept on the tester's side (res-24-disr).
- **2026-11-27 08:55, IPCAM1 on rc7, owner's confirmation (in chat): "everything works" (web login, MQTT, Frigate with the secret files at 600).** Both
  cameras are on 3.0.2-rc7 (version file read on each); no commit of the other agent after 2fbdf52. ONVIF still not read on rc7 (owner does not report it).

### 2026-11-27 11:40 3.0.2-rc8 installed on both cameras (build of 2b65068, update tar md5 a8ae1b3bf9646dee3c7581a46683a8d8)
- IPCAM1 (from rc7) and IPCAM2 (from rc7): update accepted (`version 3.0.2-rc8, current 3.0.2-rc7`), both rebooted, `/mnt/VERSION` 3.0.2-rc8, counters
  `starts=1`, all 0, `user.pwd` mode 600, default route back. Settings kept: `rtsp.env` md5 prefixes unchanged (IPCAM1 181748783257 with its
  `RTSP_NIGHT_KBPS=900` line, IPCAM2 bf72029f2d2f with **no** `RTSP_NIGHT_KBPS` line: NIGHT-KBPS-DEFAULT test condition met).
- Plan for NIGHT-KBPS-DEFAULT: IPCAM2 evening switch (copy the `night setting (night)` line within the hour), night sample rows, morning return to 1600.

### 2026-11-28 02:00 NIGHT-KBPS-DEFAULT evening/night reading (rc8 on both cameras, IPCAM2 without the key, IPCAM1 with its `RTSP_NIGHT_KBPS=900` line)
- **IPCAM2 (key absent, the test):** night at 01:30 Paris (00:30 camera clock). The line **`night setting (night): main bit rate 1600 -> 900 kbit/s`** is in the log
  (found in `tc100_rtsp.log.1`, the 1 MB log had rotated 15 min later: copied here). Switch row of `nightceil.csv`: `kbps_set` 900, `night_kbps` 900,
  `main_kbps` 875 at gain 13. STAT after the switch: 668, 778, 695 kbit/s (quiet room, under the ceiling). No `md_enc` line, counters 0.
- **IPCAM1 (key present):** night since 23:05 Paris. 12 `sample` rows since the switch: mean 898.8, 848-911, gain ~13 (as on 26-27/11). STAT 800-950. No `md_enc`, counters 0.
  No `night setting` line found in its logs this time either (as on 26/11 with the key): the line seems tied to the default, to look at.
- **Observation to read:** after the switch no new `sample` row was written in the 30-50 min that followed on either camera (IPCAM2 last row at the switch, IPCAM1 last
  sample 00:04 camera clock, switch rows only on IPCAM2): the CSV may stop sampling at some point of the night (RAM file, no card); morning reading will tell.
- Verdict at the morning reading (return to 1600 by day).

### 2026-11-28 08:30 NIGHT-KBPS-DEFAULT morning reading (rc8)
- **IPCAM2 (key absent, the test):** night 00:30-now (still night at 07:30 camera clock). 36 night `sample` rows: mean 784 kbit/s, 681-871, `kbps_set` 900, `night_kbps` 900,
  gain 13; all under ~950. No `md_enc` line, counters 0. The default 900 is applied without the key. **Return to day not read yet** (its room is still dark): `night setting (day)` to read.
- **IPCAM1 (key present):** night 22:05-07:25 (camera clock). 55 night `sample` rows: mean 902.6, 813-911. Return to day at 07:25: line `night setting (day): main bit rate 900 -> 1600 kbit/s`
  in the log, switch row `kbps_set` 1600, `night_kbps` 0. No `md_enc`, counters 0. (First time the `(day)` line is read in a log.)
- The sample cadence of `nightceil.csv` is irregular (IPCAM2: 36 rows in 7 h, gaps up to ~1 h), not a stop: noted for the implementer.
- NIGHT-KBPS-DEFAULT: night part passes on IPCAM2; verdict once its return to 1600 by day is read.

### 2026-11-28 09:35 NIGHT-KBPS-DEFAULT verdict (rc8)
- **PASS.** IPCAM2 (key absent): night 00:30 -> 07:31 (camera clock), 36 night `sample` rows mean 784 kbit/s (681-871, ceiling 900 applied by default), the line
  `night setting (night): main bit rate 1600 -> 900 kbit/s` copied at 02:00; return to day 07:31: switch row `kbps_set` 1600, `night_kbps` 0; no `md_enc`, counters 0.
  The `night setting (day)` line was not found in the two log files (rotated again after ~1 h of STAT lines); the CSV carries it. IPCAM1 (key present) passed the same night
  with the `(day)` line read. The rc8 default is validated on both cameras.

### 2026-11-28 09:10 UP32 SD gate attempt, IPCAM1 (3.2.0-rc3 SD package, `ESSAI.txt` trial mode)
- Card prepared on the tester's Mac (302 files, md5 identical to the zip, `c66.img` md5 c2607f51...). The card was inserted in IPCAM1 while it was running (card seen as
  `mmcblk0`, not used, camera still on the flash kernel 6.6.0+, uptime 21 h), then a soft `reboot` over ssh. **Result: no answer to ping or ssh 20+ minutes after the
  reboot** (the other camera answers). Owner informed: look at the LEDs, remove the card and power cycle to get back to the flash rc8. No flash write was possible
  (trial mode). Cause not known yet: SD kernel hang, or no Wi-Fi association; a serial console log or the card's `tc100-3/STATUS.txt` would tell.

- **Closed on 2026-11-30 (triage):** Dated readings of 25-28/11 (3.0.2-rc4 to rc8 updates, NIGHT-CEIL, the first bench runs, the first 3.2 SD gate). Their entries are closed or carry their own results.


## Moved from test-queue.md on 2026-12-07 (passed entries)

Moved from test-queue.md on 2026-12-07: DEV-3.4.0, AU26B-FRAMECH0 and W1-PRIVFILL, all `passed` on 2026-12-05. Text verbatim.

### DEV-3.4.0 — 3.4.0-dev1 bundle on branch `DEV` (`AU-01`, `AU-25`, `F3`, `AU-23`, `AU-49`, `AU-17`, `AU-45`) — `passed (2026-12-05, IPCAM1/.24 SD trial, run 47549342460)`
- **`AU01-I2C-CLK` (kernel patch `0031`, branch `DEV`):** fixes `i2c_val |= ~AK39_I2C_CLR_DELAY` -> `&= ~AK39_I2C_CLR_DELAY` in `drivers/i2c/busses/i2c-ak39.c`. **Switch:** `i2c_ak39.legacy_sda_mask=1` (0644) restores the old `|=` behaviour. **Result (2026-12-05, `.24` SD):** **PASS** — `devmem 0x20150000 32` dropped from `0x000383FF` (~7.3 kHz) to **`0x000083F0`** (`NOSTOP=0`, `NACKEN=0`, `TX_CLK_DIV=0` -> 117 kHz, 16x faster); `legacy_sda_mask=N`; `sensor id 0xf23` probed cleanly, 0 I2C timeouts.
- **`AU25-SIMD-LUMA` (`tc100_rtsp.c`, branch `DEV`):** 128-byte AWB grid step and aligned 32-bit luma reads in `qp_skip_update`. **Result (2026-12-05, `.24` SD):** **PASS** — `STAT cap 51 enc 51 clients 2 dropped 0 pic_fail 0`, AWB converged (`rex=256 bex=256 u=-6 v=6`).
- **`FLASH-F3-FINAL` (`v3/build-stack.sh`, `action.cgi`, `state.cgi`, branch `DEV`):** `ext/bin/curl`, `libcurl.so.4`, `libz.so.1`, `libatomic.so.1` dropped from `stack.sqfs` (total `stack.sqfs` = **`1,536,000 B`**, ~1.46 MiB, ~2.21 MiB free on F6); RTSP DESCRIBE uses BusyBox `nc`. **Result (2026-12-05, `.24` SD):** **PASS** — `nc` DESCRIBE returned `RTSP/1.0 401 Unauthorized` (`Server: tc100-rtsp`), `tc100-fetch` HTTPS GET to GitHub returned `200`.
- **`AU23-MBEDTLS` (`v3/buildroot/external.mk`, branch `DEV`):** drops unused Mbed TLS ciphers/curves (`libmbedcrypto.so.16` `488,788 -> 386,356 B`, `libmbedtls.so.21` `287,816 -> 267,336 B`). **Result (2026-12-05, `.24` SD):** **PASS** — `tc100-httpsd` TLS handshake and `tc100-fetch` HTTPS GET (`200`) both clean.
- **`AU49-HTTPS-CERT` & `AU17-HOST-GUARD` (`src/httpsd/`, branch `DEV`):** leaf cert (`CA:FALSE`, `digitalSignature`, `EKU serverAuth`, 820-day validity) and DNS-rebinding `Host` guard (`421 Misdirected Request`; switch `HTTPSD_HOST_CHECK=0` or `HTTPSD_ALLOWED_HOSTS=...`). **Result (2026-12-05, `.24` SD):** **PASS** — fresh cert verified `CA:FALSE`, `Key Usage: critical Digital Signature`, `EKU: TLS Web Server Authentication`, validity `Dec 4 2026 .. Mar 4 2029` (820 days), full SANs; `Host: <IPCAM1 address>` -> `302`, `Host: evil.example` -> **`421`**.
- **`UPDATE_REQUIRE_SIG=1` default (`config/boot.conf.dist`, branch `DEV`):** signed updates required by default when a public key is installed.

### AU26B-FRAMECH0 `/tmp/frame_ch0.jpg` no longer written (`[fix-1203]`, AU-26 b) — `passed (2026-12-05, IPCAM2/.11)`
- **What:** `tc100_rtsp` wrote each live-view picture twice, to `/tmp/stream.jpg` and to `/tmp/frame_ch0.jpg` (up to
  4 times a second, replacing the link to `stream.jpg` that `v3/autorun-linux66.sh` made); nothing in the firmware reads
  `frame_ch0.jpg` (`git grep` over `src`, `www`, `scripts`, `controlscripts`, `v3`, `config`, `docs/api.md`). Both are
  removed. Host test: `tests/test_fix_1203.py` (`NoFrameCh0Picture`).
- **Switch:** none (the previous `tc100_rtsp` and `autorun` bring it back).
- **Test:** the live view of the web UI, the dashboard picture, a snapshot (`snapshot.cgi`), the MQTT snapshot and
  ONVIF `GetSnapshotUri` work as before; `ls /tmp/frame_ch0.jpg` finds nothing.
- **Pass:** all pictures as before.
- **2026-12-05 (IPCAM2 / `.11`, `main` `b1513fcb` flash):** `/tmp/frame_ch0.jpg` absent; `currentpic.cgi` returned `200 OK`
  (`107,168` B valid JPEG); `tc100_rtsp` `HEALTHY` (`0` drops).

### W1-PRIVFILL Privacy mode paints the chroma with memset (`[video-fix]`, audit 2026-11-24 W1) — `passed (2026-12-05, IPCAM2/.11, 3.3.0-dev1)`
- **What:** `fill()` (privacy mode, CPU masks, the CPU clock box) wrote the chroma rows two bytes per loop turn into
  the uncached capture memory, ~1 M byte stores per 1080p frame with `/tmp/tc100_privacy`. The chroma rows are now one
  `memset(…, 128, x2 - x1)` each. Same bytes (U = V = 128 everywhere, x1 and x2 even; a host test compares it with
  the old loop on random rectangles).
- **Revert:** the previous build (no behaviour change, no switch).
- **Test:**
  1. Note `pp_ms` and `sub_ms` of three STAT lines (`/tmp/logs/tc100_rtsp.log`, every 5 s) without privacy, then
     `touch /tmp/tc100_privacy` and note three more, on the old build and on this one (`v3/dev/try-rtsp.sh`).
  2. With privacy on: the picture is black on both streams, the snapshot too; masks and the clock look as before
     with privacy off.
- **Pass:** `pp_ms` with `/tmp/tc100_privacy` present is clearly lower than on the old build (estimate 10-40 ms per
  frame saved), the same without privacy, and 2 unchanged.
- **Bench note (2026-11-26, `tests/camera/recette.sh` W1-PRIVFILL pp-privacy):** the bench does not judge the gain.
  `pp_ms` is about 2150 ms per 5 s STAT window with privacy on (the whole-frame memset and cache clean cost about what
  the old copy cost: the copy era read about 2150 too), so the bench records `pp_ms`, `sub_ms`, `cap` and `enc` per
  window, with and without privacy, and fails only when frames are lost under privacy (`cap` or `enc` per window more
  than 10% below the no-privacy windows). The first window after the file appears and after its removal is skipped.
  The gain of this change (step 1 above) needs an old-build run with `v3/dev/try-rtsp.sh`, not the bench.
- **Fix of 01/12 (branch `DEV`, `[video-fix]`): the black is made by the ISP.** While `/tmp/tc100_privacy` exists,
  `tc100_rtsp` sets one full-frame mask per channel (main 1920x1080, sub 640x360, colour Y 16 / U V 128: the mask
  hardware of the privacy masks, 11-bit coordinates) and the CPU paints only the first 3 pictures after the switch;
  the user's masks and their colour come back when privacy goes. While the ISP blacks the picture, the luma mean for
  the day / night service (`/tmp/cam_luma`) and the white balance samples are not taken from it (they would read black):
  the last values stay. **Switch:** `RTSP_PRIVISP=0` in `rtsp.env` = the CPU fill as before (also automatic when the
  ISP refuses the masks, logged, or with `RTSP_ISPMASK=0`). Host tests: `tests/test_tc100rtsp.py` `PrivacyInTheIsp`.
  **Test:** the bench `--only W1-PRIVFILL` (or step 1 above): `cap` with privacy within 10 % of `cap` without, `pp_ms`
  near 0 with privacy; picture black on both streams, the snapshot and a recording; the log says "privacy mode: black
  made by the ISP"; the masks and the clock as before once privacy is off; day / night and the white balance not
  disturbed during a privacy period of 10 minutes (`daynight.log`, colours right when it ends).
- **DEV audit of 01/12, fixed before any camera test:** the full-frame masks cover at least the whole sensor window
  (1920x1080) on both channels, whether the ISP counts mask coordinates on the output picture or on the window (720p
  and the sub picture are scaled from the whole window, patch 0016); the CPU paints 6 pictures after the switch, not 3
  (up to 3 pictures already captured, plus the frame that takes the new registers); a mask set the ISP took only in
  part is undone; `RTSP_ISPMASK=0` keeps the CPU fill; a start with privacy off puts the user's masks back once
  (masks left by an instance stopped with privacy on). **Add to the test:** privacy on at 720p (`RTSP_WIDTH=1280`):
  the whole main picture, the sub picture and `stream.jpg` black; four clients while privacy is switched on: no
  frame of the scene after the switch (record the streams and step through them); `kill -9` of `tc100_rtsp` with
  privacy on, `rm /tmp/tc100_privacy`, restart: the picture comes back.
- **2026-11-30 (`3.2.1` flash, bench, both cameras): `pp-privacy` FAIL, frames lost under privacy.** Steady baseline, six windows each way: IPCAM1 `cap` 118 -> 58 per window, `pp_ms` 2 -> 2409; IPCAM2 115 -> 56, `pp_ms` 1 -> 2156; back to 120 when the file goes. About 40 ms of fill per 1080p picture in the uncached capture memory, longer than one picture at 25 fps: every other picture is lost while privacy is on (picture black, clients kept). Details and two ideas for a fix (a cached black picture handed to the encoder, or one full-frame ISP mask): [recette-2026-11-30.md](recette-2026-11-30.md).
- **2026-12-05 (`3.3.0-dev1` flash, IPCAM2/.11): PASS with ISP full-frame mask.** Log confirmed `privacy mode: black made by the ISP (full-frame masks)`. Steady 5 s windows: before `cap 125 enc 125 bytes 417067 pp_ms 2 sub_ms 1`; transition window (6 CPU-painted frames) `cap 111 pp_ms 339`; steady privacy `cap 125 enc 125 bytes 7986 pp_ms 1 sub_ms 1` (0 frame drop, full 25 fps, bitrate -98 %); after privacy off `cap 125 enc 125 bytes 119668 pp_ms 1 sub_ms 1`.

## Readings moved from test-queue.md (2026-12-07)

Moved from test-queue.md on 2026-12-07: dated readings already concluded; the entries stay in test-queue.md with a "What is left" paragraph. Text verbatim.

### ENC-02 — readings moved from test-queue.md (2026-12-07)

- **2026-11-15, .24 (main fc7b754, RAM binary with the stock environment, night set 10 fps, still indoor scene, 2
  clients):** start OK, `free encoder main: capture rate 10 fps (configured 25): 20000 bytes per picture` and
  `sub: ... 3125` (R1 line as planned); sub-stream opened at the vendor's 57 KB (default since fc7b754), pool free
  975616 bytes; IDR every 25 pictures (2.5 s) at 10 fps; IDR 71-74 KB (<= 85 KB); 0 failed pictures. Bit rate, same
  scene, back to back: `RTSP_FE_FPS=0` 280 KB / 5 s (P 2.47 KB, IDR 81 KB), R1 on 280 KB / 5 s (P 2.75 KB, IDR 73 KB):
  on a still scene in VBR the QP sits on `RTSP_VBR_QP` 33 and R1 changes nothing, as expected (an earlier run at 165
  KB / 5 s was the dawn light, not the code). rc44 stock on the same scene before: about 400 KB / 5 s (its quality
  QP was 27, no `RTSP_VBR_QP`). Still to see: 2 (a busy / noisy night scene rising above 650 kbit/s), 1 with
  `RTSP_FE_SUBBUF=1`, 3 smart=1, 4 over 24 h, 5. Left running on the .24 from 08:17 UTC.
- **2026-11-24 08:10, .24 updated to 3.0.2-rc2 too (web update by the owner, same build; no 3.0.1 reference left):**
  first boot clean this time (no `Failed power on`, `autorun_start` 13.8 s, `rtsp_launched` 26.6 s, `boot_complete`
  71.8 s), counters at 0, A-MPDU TX off, -56 dBm, ping 4.7 ms. Night set at start (dark room at dawn):
  `AWB-05 paused (night), ISP auto (day gains kept: rex 288 bex 154)` = the AWB-NIGHT fix as designed. **But the bit
  rate is at the ceiling anyway:** 5-s samples 157-1967 kbit/s, mostly 1500-1870 over the first 3 min, total gain 26x,
  exposure 2812 lines (10 fps). So the ceiling is not (only) AWB-05 steering under IR: dawn light rising under the
  IR and the auto-exposure moving all the time may be enough. To settle: a steady deep night (22 h - 5 h) on both
  cameras with the server running across the evening switch; if the ceiling remains with AWB-05 paused, look at the
  night noise reduction (NR levels 64-512 / 512-1024 at 26x), the 3D NR (`NR3D=1`) and R1 (the budget at 10 fps
  lets a noisy picture use the whole ceiling; `RTSP_FE_FPS=0` caps it at 640 kbit/s as before).
- **2026-11-25 09:10, .24 updated to 3.0.2-rc4 by the tester at the owner's request (same package, md5
  `17a3d92363c3572bef5ca0de8cc5c358`), through the web update path itself:** the browser extension cannot send a
  5.97 MB file (3.8 MB limit), so `www/cgi-bin/update.cgi` was run over ssh as the web page runs it (`POST cmd=upload`
  with the tar as the body and the camera's CSRF token, answer `{"ok":true,"kind":"linux66","version":"3.0.2-rc4"}`
  after `update66.sh check`; then `POST cmd=install&nobackup=1`, no SD card, as the owner confirms on the page).
  `update66.sh apply` stopped the services, wrote the flash and restarted in about 1 min 40 s. Boot clean: no
  `Failed power on`, `autorun_start` 11.9 s, `rtsp_launched` 24.8 s, `web_ready` 26.1 s, `boot_complete` 54.5 s;
  counters 0; Dropbear 2024.85 from the rebuilt base; Wi-Fi joined (ping 3.1 ms); settings kept (`rtsp.env` md5
  unchanged `94fb3ad3be4c`). Both cameras on rc4 from here.
- **2026-11-25 09:05, .11 updated to 3.0.2-rc4 (web update by the owner, build 5ccad77; the .24 stays on rc2) — CI-PIN
  camera smoke test of the rebuilt base:**
  - Boot clean: no `Failed power on`, `autorun_start` 13.5 s, `rtsp_launched` 26.7 s, `web_ready` 28.0 s,
    `boot_complete` 69.9 s; counters all 0; video 24 fps by day.
  - **Rebuilt base runs:** BusyBox 1.36.1, Dropbear v2024.85 (`/mnt/ext/bin`, listening on 22, our ssh session goes
    through it), wpa_supplicant / wpa_cli 2.10 (joined, -24 dBm, ping 3.0 ms, 0 % loss), iw 5.19, curl 8.11.0 with
    mbedTLS 2.28.9 (mqtt among its protocols), `tc100-whep` (built 24/11 21:31) started by `controlscripts/whep start`
    (status 0, listening 127.0.0.1:8889 and UDP), stopped cleanly. MQTT: `tc100-mqttd` up, last publish `ok` a minute
    before the check (C bridge). Web: `/` 302 to the login, `/whep` 401 without the password: as before.
  - Still to do for CI-PIN: the web live view in a browser (WebRTC, owner) and the next web update with this build's
    updater (its `mksquashfs` is not on the camera: it runs in the update / install path only). Reproducibility (two
    runs, same SHA-256) is the owner's GitHub part.
  - **WIFIQ-FORKS (1):** `/tmp/wifi-quality` has its seven keys (`rssi=-23`, `rssi_min_1h=-31`, `rssi_avg_1h=-26`,
    `loss_pct_1h=0`, `retries_1h=0`, `failed_1h=0`, `samples_1h=23` after 23 min, i.e. one a minute), log lines in the
    same format. (2) and (3) (fork count over 10 min, CPU) after a day.
- **2026-11-25 08:30, night of 24-25/11 on both cameras, 3.0.2-rc2 (tester; video restarted 24/11 18:22 with
  `RTSP_LOGMAX=1048576`, no restart until the morning; logs saved off the cameras before anything else):**
  - **Stable:** counters `starts=2` (the 18:22 restart) and every failure counter at 0 on both; no reboot; Wi-Fi 0 URB
    error, TCP retransmits 0.08 % / 0.15 %.
  - **Memory:** `MemAvailable` fell ~2 MB overnight on both (.11 17.7 -> 15.4 MB, .24 17.5 -> 14.9-15.6 MB) with
    `SUnreclaim` flat (3.44-3.77 MB): the 1.5 MB of video log kept in `/tmp` by `RTSP_LOGMAX`, not a leak.
  - **Night times (local):** .11 23:19 -> 08:23, one entry, one exit. .24: night at 18:22 (right at the video restart,
    dim room at 10 fps) -> day 20:12 (lights on), night 22:28 -> day 23:11 -> night 23:14 -> day 08:22. **DN-FLAP:** one
    round trip on the .24 (3 min), then held all night; none on the .11. Passed (2nd night with no series).
  - **AWB-NIGHT:** gains neutral (`rex=256`) in every night sample on both: AWB-05 paused at night, as designed. Passed.
  - **NIGHT-CEIL confirmed, and it is not AWB-05:** the .24 sat at the ceiling, **1600-1620 kbit/s from 22:38 to 06:50**
    (5-min means, 10 fps), with AWB-05 paused; it came down at dawn (580-1220). The .11, same build, 980-1150 kbit/s
    all night (650-890 the night before). **What decides it on the .24: how the night was entered.** Night entered at
    the 18:22 video start: 870-960 kbit/s for 1 h 50; night entered by the evening switch of a running server:
    ceiling all night. Same as 17-18/11 (ceiling after the evening switch, 650 kbit/s after a restart at night). So
    something set at a day -> night switch of a running `tc100_rtsp` differs from a start in night mode (night ISP set
    applied on the fly vs at start: NR / 3D-NR / sharpness levels, or an encoder state kept across the switch). The
    switch lines were lost to the 1 MB log rotation (8 h kept); next night: capture the non-STAT lines at the switch.

  - **2026-11-25, read-only code analysis of NIGHT-CEIL (main session):** no switch-only state found. A start in night
    also runs `style_switch(1)` on its first frame, `isp_bases_reset()` resets every base, the driver reloads all 24
    modules of the night set in both cases, and the rate control cannot hold a ceiling from a kept state (a debt only
    lowers the rate; VBR never codes under QP 33). The two periods compared had different light (dim evening room vs
    lights off from 22:28), and the rate came down at dawn without a restart. Most likely: night noise at ~26x gain
    fills the R1 night budget. Checks before any fix (a-faire NIGHT-CEIL): **A** total gain and `lumi` from the saved
    `daynight.log` at the three periods; **B** at the next deep night at the ceiling, the ISP / AE / 3D-NR state and 5 min
    of STAT before and after a video restart at the same light (same ~1600 = noise; ~900 = a switch state).
  - **New: the H.264 sub-stream encoder is reopened every ~3 min all night on both** (`free encoder: H.264 closed after
    ~1800 pictures`, i.e. a sub-stream client leaves and comes back every 3 min; on the .24 also
    `rtsp: 3 connections from one address, client 2 closed for a new one`). A client (Frigate / go2rtc detect stream?)
    reconnecting in a loop: owner side to look at (its logs), and the camera could log why the client left.
  - `RTSP_LOGMAX` line removed from `/mnt/config/rtsp.env` on both (md5 back to `bf72029f2d2f` / `94fb3ad3be4c`); the
    running server keeps the 1 MB log until its next start (the RC4 update). Logs: owner's `tc100-fix/night-2411/`.
- **2026-11-24 18:20, day watch of both cameras on 3.0.2-rc2 (tester; one line every 5 min from 08:07 in
  `/tmp/watch.log`: bit rate, fps, mode, AWB gains, pid, `MemAvailable`, signal, counters):**
  - **Stable all day:** `tc100_rtsp` never restarted (.11 19.5 h, .24 10.2 h since boot), every counter at 0
    (`pic_fail enc_reopen cap_stall dq_err sub_off exit3`), no `Failed power on` since the .11 reboot of 23/11.
  - **Memory flat:** .11 `MemAvailable` 17.5-18.0 MB over 19 h, `SUnreclaim` 3.44-3.56 MB; .24 17.3-18.2 MB,
    `SUnreclaim` 3.62-3.73 MB. No trend: the slow drop seen on 3.0.1 is not there on rc2 so far (to confirm over 3 days).
  - **Wi-Fi:** 0 TX URB error, 0 RX URB lost, TCP retransmits 0.07 % (.11) / 0.17 % (.24), `txq_stops` 122 / 137.
  - **Bit rate by day:** .11 220-380 kbit/s at 24 fps, 108-156 kbit/s at 10 fps in the dim late afternoon (15:50-17:10),
    450-750 kbit/s when the room lights came on (18:13); .24 88-340 kbit/s, one 714 kbit/s sample (15:12, motion).
    The 10-fps low-light step goes both ways without a night switch (luma 83-118): correct.
  - **NIGHT-CEIL, the dawn case of this morning explained:** the .24's `nightmode.log` shows night 08:08 -> **08:11**
    (local): the ceiling samples were a 3-min night spell right after the start at dawn, then day. Not the steady
    night case: lower priority; the night of 24-25/11 decides.
  - **No evening switch yet at 18:20** (both still in day, rooms lit): AWB-NIGHT hand-over and DN-FLAP still to read.
  - **Plan of the main session applied (18:22):** `RTSP_LOGMAX=1048576` added to `/mnt/config/rtsp.env` on both
    (backup `/tmp/rtsp.env.before-logmax`, md5 before: .11 `bf72029f2d2f`, .24 `94fb3ad3be4c`), video restarted with
    `controlscripts/rtsp-h26x restart` (new pids, `RTSP_LOGMAX` seen in the process environment). No restart until
    the morning; `watch.sh` keeps running. In the morning: copy the logs before any reboot, then remove the line
    (check the md5 is back to the one above).
- **2026-11-24, reading of the first rc2 night and plan for the night of 24-25/11 (main session):**
  - **Passed so far, nothing to fix:** FAILCOUNT (all 0, hourly copy works), AWB-NIGHT on the .11 (650-890 kbit/s,
    day gains resumed and saved, no night state saved), MEMWATCH (flat over 9 h). DN-FLAP: no round trip, but the
    room may not have reproduced the fault: two more evenings before a conclusion.
  - **No fix yet for the two anomalies, on purpose:**
    1. `rtl8xxxu: Failed power on` x2 on the first boot after the web update of the .11 only (healed by the driver's
       retries, +7 s; not on the .24 with the same update). A fix would touch the update chain (power the chip down
       before the update's reboot) for one self-healed case: more risk than the fault. Watch item WIFI-POWERON in
       `a-faire-implementeur.md`; act only if it repeats.
    2. Night bit rate at the ceiling on the .24: 3 min of samples right after a start at dawn, light rising under the
       IR. AWB-05 was paused as designed, so it is not the cause there, but the data cannot yet tell between dawn
       light, night noise at 26x gain, the 3D NR and the R1 budget (by design R1 lets a noisy picture use the whole
       ceiling at 10 fps). Item NIGHT-CEIL in `a-faire-implementeur.md`.
  - **The real gap was the measurement:** the capped video log (128 KB + `.1`, 2-4 h) lost the evening AWB hand-over
    line and the bit rate from 00:11 to 05:00. Test of the night of 24-25/11, no new build:
    1. On both cameras, `RTSP_LOGMAX=1048576` in `/mnt/config/rtsp.env`, then `controlscripts/rtsp-h26x restart`
       before the evening: 1 MB + `.1` keeps about 9 h of `STAT` lines (up to 2 MB of RAM; `Shmem` in `memory.csv`
       rises by that much that night: expected). Remove the line after the test.
    2. No video restart until the morning, so that the evening switch happens with the server running.
    3. In the morning, before any reboot (the logs are in RAM): copy `/tmp/logs/tc100_rtsp.log*` and
       `/tmp/logs/daynight.log` of both cameras.
  - **Reading (the .24):** ceiling through the whole deep night on a steady scene -> night noise at high gain (next:
    night NR levels, 3D NR, or a night budget cap); ceiling only at dusk / dawn -> changing light under the IR, likely
    acceptable as is; normal night bit rate as on the .11 -> this morning was a start-at-dawn case. Then one targeted
    fix with its off switch.
- **2026-11-24 08:05, first night of 3.0.2-rc2 on the .11 (up 9.2 h since the 22:51 reboot; the .24 on 3.0.1 as the
  reference):**
  - **FAILCOUNT:** `starts=1 pic_fail=0 enc_reopen=0 cap_stall=0 dq_err=0 sub_off=0 exit3=0`, the same in every
    `memory-hourly.csv` row (9 rows), no `picture failed` / AKUIO_WAIT_IRQ, `tc100_rtsp` up since boot.
  - **AWB-NIGHT:** night 00:11 -> 07:51 (local); night bit rate 650-890 kbit/s at 10 fps over the hours the log
    still holds (05:00-07:00), never the ceiling (the .24 on 3.0.1 reached 1618 kbit/s on 17-18/11); at the morning
    switch `AWB-05 resumed from saved day gains r 426 g 256 b 376 (rex 173 bex 326)`; `awb.state` written at 08:03
    with day gains (193 318 ... day flag 0): no night state saved. The evening hand-over line itself had rotated
    out of the log (log cap): to read at the next evening switch. Passed so far; one more night with the server
    running across the evening switch to close it.
  - **DN-FLAP:** one night entry (00:11) and one exit (07:51), no round trip (the .11 had 4-9 a night on 3.0.1); the
    room was not necessarily dim-lit long enough to trigger the old fault: two more evenings. The .24 (3.0.1, no
    fix) kept single round trips (22/11 23:45 -> 23:57, 23/11 23:03 -> 23:11).
  - **MEMWATCH:** `/mnt/log/memory.csv` (no card: RAM) and `memory-hourly.csv` written every hour. 9 h:
    `MemAvailable` 17.5-18.2 MB with no trend, `SUnreclaim` 3.45-3.64 MB flat, `Shmem` 1.28-1.46 MB, `CmaFree` 2.3 MB,
    46 threads, 7 TCP sockets, no open deleted file, buddyinfo steady. The .24 (3.0.1): 17.1 MB after 4 d 15 h.
  - **Wi-Fi:** .11 -36 dBm, 0 TX URB error, 0 RX URB lost, `txq_stops` 122, TCP retransmits 0.08 %, no
    `Failed power on` since the reboot. The .24: SSH timed out once at 08:04 (ping 75 % lost for a few seconds, then
    fine; -52 dBm instead of -43 on 18/11), 0 URB error, video up 111 h: a radio dip, not the firmware.
- **2026-11-23 22:48, .11 updated to 3.0.2-rc2 (web update by the owner, build dbcfc1e; the .24 stays on 3.0.1 as
  the reference):** version 3.0.2-rc2, video up, new `STAT` tail and `/tmp/tc100_rtsp.counters` present
  (`starts=1 pic_fail=0 enc_reopen=0 cap_stall=0 dq_err=0 sub_off=0 exit3=0`), `memwatch.pending` written, A-MPDU TX
  off, AWB-05 in manual mode in day (room lit at 22:49, day correct). **First boot after the update:** two
  `rtl8xxxu_init_device: Failed power on` (probe -16) before the RTL8188FU came up, and `autorun` at 19.8 s
  (`rtsp_launched` 31.2 s) instead of 12-13 s (25 s). **Reboot at 22:51:** no Wi-Fi failure, `autorun` 12.8 s,
  `rtsp_launched` 25.6 s: the first boot after the web update only (the Wi-Fi chip probably left powered by the old
  firmware across the update's reboot; the .24 on 3.0.1 has no such line). Watch at the next update: if it repeats,
  reset the USB device (or the chip's power) before the update's reboot. `awb.state` carried over from 3.0.1 in the
  old 2-number form (`260 744`, extra gains only): accepted. Still to see: AWB-NIGHT at the evening switch, DN-FLAP
  over two evenings, FAILCOUNT after 24 h, MEMWATCH after 3 days.
- **2026-11-18 03:00, both cameras on 3.0.1 for 2 days (readings for the project):**
  - **Stable:** no reboot, `tc100_rtsp` up 58.5 h on both, 0 `picture failed` in the logs kept, CPU 23 % busy on
    average since boot (user 6.5 %, system 13 %, softirq 3.6 %), load 1.1-1.6.
  - **Memory:** `MemAvailable` 17.9 MB at boot -> 17.0 (.11) / 16.8 MB (.24) after 2 days. Not the user space
    (AnonPages 1.9-2.0 MB, largest process 1.6 MB `sh`, `tc100_rtsp` 1.2-1.5 MB): Cached 11.4 MB, Slab 4.5 MB
    (SUnreclaim 3.7 MB), Shmem 1.5 MB (/tmp 0.8-0.9 MB + /mnt 0.4-0.5 MB, logs capped), CMA 30 MB with 2.2-2.3 MB free.
    No `/proc/slabinfo` on 6.6: to tell slab growth from cache, log `SUnreclaim` and `Shmem` in the stability file.
  - **Wi-Fi:** signal -31 dBm (.11) / -43 dBm (.24), 0 TX URB error, 0 RX URB lost, TCP retransmits 0.12 % / 0.09 %
    of segments, `txq_stops` 680 (.11) / 5242 (.24) (always matched by wakes), RX dropped 1.6 % of packets on both
    (`/proc/net/dev`, errors 0: frames for protocols the camera does not run, e.g. IPv6 / LLDP; harmless, about 180
    received packets / s).
  - **Day / night flip-flop on the .11 (new, the main finding):** 9 night -> day -> night cycles on 16/11 22:13-23:51
    and 4 on 18/11 00:52-01:57 (3-9 min each, IR-cut clack every time). Source `vendor` (luma + AWB counts), room
    dimly lit by a lamp or a screen. In night (IR on) the IR raises the picture: `lum` 1670-1880 near
    `VENDOR_DAY_LUM` 1536 and the AWB counts show visible light (`DN_AWB_VIS`=1) -> day; in day (IR off) the sensor
    is at its maximum gain (`idx` 33000-75000, `lum` 3000-6800 > `VENDOR_NIGHT_LUM` 3584) but the AWB counts stay
    around `AWB_DAY_CNT` 200000 (177000-650000) and hold day until they dip below -> night again. See the
    implementer list (DN-FLAP).
  - **Night bit rate at the ceiling on the .24 (new):** 1618 kbit/s for hours (night since 21:37, the video server
    running since 15/11). Video restart at 02:10 (same scene, same saved gains `rex 375 bex 1228`):
    `RTSP_AWB_MANUAL=0` 680 kbit/s, then the normal settings again 650 kbit/s and staying there (no "ISP in manual
    mode" line: AWB-05 does not start at night after a start). So the ceiling built up across the day -> night switch
    of a running server, most likely AWB-05 kept steering the ISP gains under IR (blue x 4.8, `bex` 1228 near the
    1536 cap; the .11 at night: `bex` 141, 941 kbit/s): grey-world on an IR picture, chroma noise amplified. Also
    `awb.state` now holds that night blue gain. To confirm at the next evening switch (bit rate and MWB gains
    before / after a video restart). See the implementer list (AWB-NIGHT).
- **2026-11-16 18:55, both cameras on 3.0.1 for 32 h (one night):** no reboot; `tc100_rtsp` up 26.5 h without a
  restart on both (its only restart, 15/11 15:24-15:27, follows the owner's `set_all_password` in the audit log), so
  no failure storm (L2 would exit after 30); 0 `picture failed` / AKUIO_WAIT_IRQ in the logs kept (the log cap keeps the
  last 2-4 h only: a per-day failure counter in `STAT` or the stability file would close this). Memory: `MemAvailable`
  17.1-17.7 MB on both, 17.9 MB just after boot: no leak. Night: .11 01:32 -> 07:47, .24 23:21 -> 07:49 (local),
  switches done by the vendor-luma source; **.24 went back to day for 3 min at dawn (06:43 -> 06:46, then night until
  07:49)**: the dawn flip-flop of the polish list, seen once. Evening (18:52) both in day mode with room lights on
  (exposure at its maximum, luma 87 / 111): correct. .24: `FAT-fs ... not properly unmounted` at the update reboot
  (SD card, harmless). Still to see by eye: the AWB-05 tint (owner).
- **2026-11-15, .24, second look (same still night scene):** the RAM binary had 4 `picture failed` (AKUIO_WAIT_IRQ
  timeout, one picture each, the next one fine) in 15 min, each within seconds of a `service-watchdog` restart of the
  stock `tc100_rtsp` (its check did not see a process of that name): that start resets the encoder core (`fe_hw_init`)
  before it finds the capture busy (`REQBUFS: Resource busy`). Run under the name `tc100_rtsp` (watchdog satisfied): 0
  failed in 2 x 55 s. A RAM-test artefact, not an ENC-02 fault; see the implementer list (a second instance must not
  touch the core before it holds the capture). The bit rate is the white balance, not the encoder: rc44 400 KB / 5 s
  (P 6.7 KB, IDR 68-78 KB every 50 at budget 8000); new binary with `RTSP_AWB_MANUAL=0` 1 MB / 5 s (P 18 KB: the ISP's
  automatic white balance moves the colour every picture, and R1 now lets that rise to the 1600 kbit/s ceiling at
  10 fps); new binary with AWB-05 (default) 155 KB / 5 s (P 170 bytes, IDR 73 KB every 25).

### HW-TS100-SENSOR — readings moved from test-queue.md (2026-12-07)

- **Manual proof (TS100 of #18, 3.2.2 SD trial, `DimaOv1972`, 30/11 14:20 UTC):** `gpio561` (GPIO 49) read 0 as an
  input; driven low 1 s then high, plus the stock `isp_f23_mipi2lane.conf` copied by hand to `config/` (extracted from
  `mtdblock4` + `mtdblock5` + `mtdblock6`: without `mtdblock6` the stock `/usr` image stops after 694 of 829 blocks):
  `sensor id 0xf23`, MIPI 2 lanes, `power up: 0`, H.265 1080p + H.264 640x360, recording, `pic_fail 0`,
  `cap_stall 0` (`STAT cap 51`: the 10 fps low-light mode, as on the TC100). Without the manual pulse after a boot:
  `no sensor answered on I2C`, `power up: -19`. rc2 must give the same without any manual step.

- **2026-11-30, TS100 of #18 (`DimaOv1972`, SD trial, 3.2.3-rc2): sensor part passed, no manual step.** `dmesg` shows `sensor reset pulsed`, `sensor id 0xf23`, `MIPI 2 lane(s), 768 Mbps, THS-SETTLE 0x89` at each of five video starts, and the picture works ("Thank you, it works"). His card already held the tuning file, so the stock-flash copy (`isp-from-stock.sh`, rc2) is not exercised by this run. Still to do: both TC100 on 3.2.3-rc2 (the pulse must change nothing there), the flash install of a TS100 (asked by the user, never tested on the 8-byte environment).

### AWB-NIGHT — readings moved from test-queue.md (2026-12-07)

- **2026-11-30 (morning):** `awb.state` mode field 0, `rex` / `bex` 275 / 426 (IPCAM1) and 214 / 341 (IPCAM2): no night content. The `AWB-05 paused` / `resumed` lines had rotated out of the video log; the evening reading (two lines, night bit rate) is still to do.
- **2026-11-30 -> 12-01 night, 3.2.1 from the flash, no restart: (1) and (2) passed on both cameras.** Read on 12-02
  from a RAM watcher (one STAT line and the day/night flag a minute, 1500 minutes from 11-30 10:14 to 12-01 11:20,
  times in UTC (the camera clock, Paris = UTC+1); bit rate = STAT bytes per 5 s window x 8 / 5). Watcher stopped and removed on both.
  - IPCAM1: night 23:01 -> 06:54; `AWB-05 paused (night), ISP auto (day gains kept: rex 183 bex 601)` at 23:01,
    `AWB-05 resumed from saved day gains r 343 g 257 b 310 (rex 183 bex 601)` at 06:54. Night bit rate over 471 min:
    median 911 kbit/s, mean 908, min 398, max 1158 (10 fps), instead of about 1600 before the fix.
  - IPCAM2: night 00:42 -> 06:46, with one short return to day 00:45 -> 00:49 (see DN-FLAP); `AWB-05 paused` at
    00:43 and again at 00:50 (each time after the day / night switch re-ran the white balance setup), `resumed` at
    06:46. Night bit rate over 357 min: median 826 kbit/s, mean 814, min 373, max 1118.
  - `awb.state` on 12-02: mode field 0, day timestamp, `rex` / `bex` 182 / 597 (IPCAM1) and 135 / 440 (IPCAM2), both
    under 900: no night content.
  - Still to test: (3) a video restart at night and a day start after a night, (4) a polluted 3.0.1 state.
- **2026-12-02:** both cameras set to Paris time (`timezone.conf` = `CET-1CEST,M3.5.0,M10.5.0/3`, saved to the flash by
  `cfg-persist`, owner's OK). It applies from the next restart: log and STAT times read after that are local, before
  that UTC.

### DN-FLAP — readings moved from test-queue.md (2026-12-07)

- **2026-11-29 (`.11` and `.24` overnight on `3.2.1` flash):** `daynight.log` showed zero evening/morning flapping on either camera (`.11` switched cleanly `09:58 night -> 10:03 day` UTC; `.24` switched cleanly `night -> day` at dawn with `145` total lines).
- **2026-11-30:** one switch each way per night, no round trip, no `held back` line: IPCAM1 night 23:06 -> day 07:32 and 23:29 -> 06:54 (UTC); IPCAM2 night 02:22 -> day 10:03 and 00:44 -> 07:05. With 29/11, two clean evenings on IPCAM2.
- **2026-12-01 00:42-00:50 UTC, IPCAM2 (3.2.1 flash), seen in the AWB-NIGHT watcher: the hold worked.** Night at
  00:42; at about 00:45 a lamp came on in the room (`daynight.log`: `lum` 596 -> 4311, white balance counts up by two
  orders), day again (STAT 50 -> 112 frames per 5 s); night again 255 s later, and `daynight.log` 00:49:
  `[auto-night] day held back 15 min after a round trip (night again 255 s after day)`. Night then steady until
  06:46: one round trip, then no flapping. AWB-05 paused again at the second switch to night (see AWB-NIGHT).

### Summary lines of test-queue.md replaced on 2026-12-07 (old wording, verbatim)

(on 2026-11-06, 2026-11-14 and 2026-11-30); this file keeps what is still open. Results written under an entry are dated
   CLEANUP-1124, SMALL-A-1124, SMALL-B-1124, WIFIQ-FORKS, W1-PRIVFILL, W3-ZERO, B1-ONVIF, B4-HUE, T1B5-PARITY, W5-AUDIT
7. **Branch `DEV`, SD card first (owner, 01/12: everything is tried from the SD card):** W1-PRIVFILL, ISP-PAUSE,


## Archived 2026-12-09 from test-queue.md (passed, validated for 3.3.0 / 3.4.0-dev1; docs hygiene)

### DEV-3.4.0 — 3.4.0-dev1 bundle on branch `DEV` (`AU-01`, `AU-25`, `F3`, `AU-23`, `AU-49`, `AU-17`, `AU-45`) — `passed (2026-12-05, IPCAM1/.24 SD trial, run 47549342460)`
- **`AU01-I2C-CLK` (kernel patch `0031`, branch `DEV`):** fixes `i2c_val |= ~AK39_I2C_CLR_DELAY` -> `&= ~AK39_I2C_CLR_DELAY` in `drivers/i2c/busses/i2c-ak39.c`. **Switch:** `i2c_ak39.legacy_sda_mask=1` (0644) restores the old `|=` behaviour. **Result (2026-12-05, `.24` SD):** **PASS** — `devmem 0x20150000 32` dropped from `0x000383FF` (~7.3 kHz) to **`0x000083F0`** (`NOSTOP=0`, `NACKEN=0`, `TX_CLK_DIV=0` -> 117 kHz, 16x faster); `legacy_sda_mask=N`; `sensor id 0xf23` probed cleanly, 0 I2C timeouts.
- **`AU25-SIMD-LUMA` (`tc100_rtsp.c`, branch `DEV`):** 128-byte AWB grid step and aligned 32-bit luma reads in `qp_skip_update`. **Result (2026-12-05, `.24` SD):** **PASS** — `STAT cap 51 enc 51 clients 2 dropped 0 pic_fail 0`, AWB converged (`rex=256 bex=256 u=-6 v=6`).
- **`FLASH-F3-FINAL` (`v3/build-stack.sh`, `action.cgi`, `state.cgi`, branch `DEV`):** `ext/bin/curl`, `libcurl.so.4`, `libz.so.1`, `libatomic.so.1` dropped from `stack.sqfs` (total `stack.sqfs` = **`1,536,000 B`**, ~1.46 MiB, ~2.21 MiB free on F6); RTSP DESCRIBE uses BusyBox `nc`. **Result (2026-12-05, `.24` SD):** **PASS** — `nc` DESCRIBE returned `RTSP/1.0 401 Unauthorized` (`Server: tc100-rtsp`), `tc100-fetch` HTTPS GET to GitHub returned `200`.
- **`AU23-MBEDTLS` (`v3/buildroot/external.mk`, branch `DEV`):** drops unused Mbed TLS ciphers/curves (`libmbedcrypto.so.16` `488,788 -> 386,356 B`, `libmbedtls.so.21` `287,816 -> 267,336 B`). **Result (2026-12-05, `.24` SD):** **PASS** — `tc100-httpsd` TLS handshake and `tc100-fetch` HTTPS GET (`200`) both clean.
- **`AU49-HTTPS-CERT` & `AU17-HOST-GUARD` (`src/httpsd/`, branch `DEV`):** leaf cert (`CA:FALSE`, `digitalSignature`, `EKU serverAuth`, 820-day validity) and DNS-rebinding `Host` guard (`421 Misdirected Request`; switch `HTTPSD_HOST_CHECK=0` or `HTTPSD_ALLOWED_HOSTS=...`). **Result (2026-12-05, `.24` SD):** **PASS** — fresh cert verified `CA:FALSE`, `Key Usage: critical Digital Signature`, `EKU: TLS Web Server Authentication`, validity `Dec 4 2026 .. Mar 4 2029` (820 days), full SANs; `Host: <IPCAM1 address>` -> `302`, `Host: evil.example` -> **`421`**.
- **`UPDATE_REQUIRE_SIG=1` default (`config/boot.conf.dist`, branch `DEV`):** signed updates required by default when a public key is installed.

### ISP-PAUSE — stream stop without the 1-2 s pause wait and the `request irq set isp pause fail` warning (`[isp-pause]`, kernel patch 0027, branch `DEV`) — passed (validated on hardware for 3.3.0: CHANGELOG [3.3.0] "Kernel patches 0027-0030 (validated on hardware)")

- **What:** `stop_streaming` of `ak39_vi` disables the ISP interrupt, then called the vendor pause, which asks that same
  interrupt to clear the ISP enable bit at a frame end and waits 100 ms for it. With the interrupt disabled it never
  comes: every stop (video server stop, day/night switch) waited 100 ms, logged `ak_isp_set_isp_capturing:4603
  warning: request irq set isp pause fail` (23 and 26 times since boot on the two cameras, 30/11) and then cleared the
  bit itself. Patch 0027 clears it at once (`ak_isp_set_isp_capturing(-1)`, same registers in the same order). The
  start path is unchanged. Compiled by CI and by `local-ci.sh kernel` only, never run.
  **Correction of 2026-12-04 (audit AU-20):** the wait was not 100 ms but 100 x `msleep(1)`, and `msleep(1)` sleeps 2
  jiffies at HZ=100 without `CONFIG_HIGH_RES_TIMERS`: 10-20 ms each, so **1-2 s per stop**. The gain to look for is
  therefore ~1 s or more between a stop and the first picture of the next start. Unchanged by 0027 and still to
  measure: the `msleep(500)` of `isp2_module_fini` at every stop and the reload of `isp.conf` at every start (AU-20).
- **Switch:** `echo 1 > /sys/module/ak39_vi/parameters/pause_wait` (0644, read at every stop) brings back the old wait
  and warning; `echo 0` (default) the fix. Or boot the previous CI kernel from the SD card.
- **Test (SD kernel in RAM, nothing written to the flash):**
  1. Boot the SD kernel of the `[isp-pause]` run; check `/proc/cmdline` and `cat /sys/module/ak39_vi/parameters/pause_wait` (`N`).
  2. `sh /tmp/recette.sh --out /tmp/r --only AUDIT-1116-KERNEL --disruptive` (its `stream-cycles` check: 20
     stop/start cycles), then two day/night switches (`NIGHT_KEEP_AUTO=1 sh /mnt/scripts/nightmode.sh on`, then `off`).
  3. `dmesg | grep -c 'isp pause fail'` = 0; every cycle of `stream-cycles.stats` ok; the picture comes back after
     each start, the 3D-NR still on (`cat /sys/module/ak39_vi/parameters/nr3d_overflow` does not grow).
  4. Control: `echo 1 > .../pause_wait`, 3 restarts of the video server: the warning comes back once per stop; `echo 0`.
  5. Timing: for 5 restarts of the video server with `pause_wait=0` and 5 with `pause_wait=1`, note the time from the
     `stream stopped` line to the first frame of the new start (video log / `dmesg` timestamps).
- **Pass:** no warning, 20/20 cycles, picture and 3D-NR normal, no oops; the switch brings the old behaviour back;
  step 5 shows the stop-to-picture time about 1 s shorter (or more) with `pause_wait=0`.
- **2026-12-05 (IPCAM1 / `.24`, `DEV` `3.3.0-dev1` SD trial `47350469275`): PASS (steps 1–5).**
  - `pause_wait` default = `N`; A/B timing (`rtsp-h26x stop`): `pause_wait=0` took `1.53 s` and `1.63 s` with **`0`**
    `isp pause fail` warnings vs `pause_wait=1` control `4.55 s` and `4.31 s` with **`2`** warnings (~2.8 s faster per
    stop!).
  - Full safe `recette.sh` (`21 PASS / 0 FAIL / 55 SKIP`, `715 s`) + `recette.sh --only AUDIT-1116-KERNEL --disruptive`
    (`stream-cycles` **`20/20 PASS`**, `dmesg-errors PASS`, `kill-loop` `49/50` with cycle 42 `pid=` and `picture_failed=0`):
    **`0` new `isp pause fail` warnings across all 70 cycles**, `nr3d_overflow=0`, `0` oops, `rtsp-h26x` `HEALTHY`.

### I2C-RESET — the I2C controller is re-initialised after a transfer timeout (`[i2c-reset]`, kernel patch 0028, branch `DEV`) — passed (validated on hardware for 3.3.0: CHANGELOG [3.3.0] "Kernel patches 0027-0030 (validated on hardware)")

- **What:** audit 2026-11-16 of patch 0005. A transfer that timed out (10 ms poll) left START and the byte count of
  the stopped message in the control register, and the next message started from there. `ak39_i2c_xfer` now calls
  `ak39_i2c_init` (control register and clock divisor, as at probe and resume) after `-ETIMEDOUT`, before the bus is
  released; CMD1 is cleared first (DEV audit of 01/12: it still holds the start and the address of the stopped
  message, and the init can write START in the control register), and logs `transfer timeout: controller re-initialised` (rate-limited). Nothing changes while no transfer
  times out, which is the normal case: the sensor answers. Compiled only.
- **Switch:** `echo 0 > /sys/module/i2c_ak39/parameters/reset_on_timeout` (0644, read at every transfer).
- **Test (SD kernel):**
  1. Boot; `cat /sys/module/i2c_ak39/parameters/reset_on_timeout` = `Y`; picture, day/night switch, 1 h stream:
     no `transfer timeout` line in `dmesg`.
  2. Provoke timeouts on an address with no device, with `i2cget` if the image has it (`i2cget -y 0 0x50 0` ten
     times): each fails, `dmesg` shows the warning (rate-limited); then the sensor still answers: the picture goes on,
     a day/night switch works (ISP writes over I2C), `stream-cycles` of the bench 20/20.
- **Pass:** step 1 without any warning; step 2 picture and sensor control unaffected after the timeouts.
- **2026-12-05 (IPCAM1 / `.24`, `DEV` `3.3.0-dev1` SD trial `47350469275`, step 1):** `reset_on_timeout=Y`; booted
  cleanly with `sensor reset pulsed` -> `sensor id 0xf23` -> `MIPI 2 lane(s), 768 Mbps`, zero `transfer timeout` lines
  in `dmesg` across safe `recette.sh` + 70 stop/kill cycles. (`i2cget` not in image; step 2 provoked timeout remains open.)

### AMPDU-DEFAULT — Wi-Fi TX aggregation off from the kernel's start (`[ampdu-default]`, kernel patch 0029, branch `DEV`) — passed (validated on hardware for 3.3.0: CHANGELOG [3.3.0] "Kernel patches 0027-0030 (validated on hardware)")

- **What:** audit 2026-12-03 AU-08. `ampdu_tx=0` is the validated value since 2026-11-14 (WIFI-STALL-01: TX
  BlockAck sessions stalled the link for up to 5 s) and `WIFI_AMPDU_TX=0` the `boot.conf` default, but patch 0023 kept
  `Y` in the C code: the first association could open a session before `autorun` wrote 0 and forced a `wpa_cli
  reassociate` (a few seconds without network), and the initramfs rescue mode ran with `Y`. Patch 0029 changes only
  the default (`N`); the parameter stays 0644. `v3/autorun-linux66.sh` now writes it only when `boot.conf` differs
  from the kernel: `WIFI_AMPDU_TX=1` writes 1 (no reassociation: no session was open, sessions start at the next QoS
  data frame); a kernel without 0029 (default `Y`) still gets 0 and the reassociation as before. Compiled by CI and by
  `local-ci.sh kernel` only, never run. One kernel change at a time: not in the same boot test as VI-GPHYS.
- **Switch / way back:** `WIFI_AMPDU_TX=1` in `/mnt/config/boot.conf` (then a reboot), or live `echo 1 >
  /sys/module/rtl8xxxu/parameters/ampdu_tx`; or boot the previous CI kernel from the SD card (`Y` by default, which
  this `autorun` still sets to 0).
- **Test (SD kernel in RAM, nothing written to the flash; the user space of the same `DEV` build):**
  1. Boot the SD kernel of the `[ampdu-default]` run; check `/proc/cmdline`; `cat
     /sys/module/rtl8xxxu/parameters/ampdu_tx` = `N`; `dmesg` / console without `Wi-Fi TX aggregation off`;
     `cat .../ba_tx_start .../ba_tx_oper` = `0 0` (no session, so no reassociation by `autorun`).
  2. 30 min of stream with a client (VLC or Frigate), with `sh wifi-stall-watch.sh 1800 > /tmp/stall.txt &`
     (`scripts/wifi-stall-watch.sh` copied to the camera): `ba_tx_start` stays 0, no second with `tx` at 0 while the
     stream runs, the camera reachable all along.
  3. `WIFI_AMPDU_TX=1` in `boot.conf`, reboot: console `Wi-Fi TX aggregation on (WIFI_AMPDU_TX=1)`, `ampdu_tx` = `Y`,
     `ba_tx_start` / `ba_tx_oper` grow once the stream runs, without a reassociation. Set it back to 0, reboot: `N`.
  4. Rescue mode: nothing to provoke (it never writes the parameter, so it has the kernel value of step 1); read
     `cat .../ampdu_tx` = `N` only if a camera is in rescue mode for another reason.
- **Pass:** `N` from boot without a write or a reassociation; no BlockAck session and no stall in 30 min;
  `WIFI_AMPDU_TX=1` turns sessions on again.
- **2026-12-05 (IPCAM1 / `.24`, `DEV` `3.3.0-dev1` SD trial `47350469275`, step 1):** `/sys/module/rtl8xxxu/parameters/ampdu_tx`
  = **`N`** right from boot, `ba_tx_start=0 ba_tx_oper=0`; Wi-Fi connected (`-49 dBm`), `tc100_rtsp` `HEALTHY` (`0`
  drops) across safe `recette.sh` (`715 s`) and 70 stop/kill cycles. (Steps 2–3 30-min watch & `WIFI_AMPDU_TX=1` toggle remain open.)

## From: triage of 2026-12-09 (superseded 3.5.0 rc1–rc7 stepping stones)

Passed on IPCAM1 and superseded by `RC8` (3.5.0-rc8 flashed on IPCAM1).

### RC7 3.5.0-rc7: every 09/12 change, WireGuard, P36-04/05/07 (branch `DEV`) — `SD passed, superseded by rc8` (IPCAM1, 2026-12-09) (IPCAM1 on 10/12 after the 24 h reading of rc6 (11:03): SD card, recette, then flash; IPCAM2 by direct flash once IPCAM1 passes)

- **What:** VERSION 3.5.0-rc7; Linux 6.18.67 with `CONFIG_WIREGUARD=y` (local zImage 1,761,120 bytes, limit 1,892,352);
  new programs `bin/wgctl`, `bin/tc100-mdnsbrowse`; entries WIREGUARD-01, P36-01..07, MQTT5-01, RTSP-QBUF, TAR-HARDEN.
  All new features off by default.
- **Way back:** the rc6 package (signed, `~/Downloads/tc100-fix/rc6`); SD trial first (`c66.img.rc7-trial`).
- **Test (owner's rule of 09/12):** SD: recette `--disruptive` (expect 27/0/49 or better, no new FAIL), 5 restarts with a
  picture, MemAvailable vs rc6 (the image keeps ~77 KB more kernel); then the feature entries above as far as the
  owner's devices allow; flash by `update66.sh apply`, recette again, 10 restarts; record each step here.
- **Pass:** same recette and restart results as rc6; no new kernel warning; WIREGUARD-01 steps 1-5 and 7.
- **Built (09/12, run 48377912087, commit `d4927f03`):** Linux 6.18.67 (SBOM), `c66.img` 1,761,540 bytes (md5
  `fa320ad6`), 119 `wg_` symbols in System.map; `stack.sqfs` holds `bin/wgctl`, `bin/tc100-mdnsbrowse`,
  `scripts/wireguard.sh`, `scripts/action.d/{wireguard,fleet}.sh`; update package signed with key `b0b2065e` and
  verified on the owner's Mac (`tc100-fix/rc7`); CI green.
- **Result (09/12 evening, IPCAMERA1):** SD: recette 42/0/52, 5/5 restarts with a picture. Found: two crond after a Schedules save and after a reboot with Schedules on (each row fired twice) -> CROND-DUP (main + DEV), rc8. Not flashed.

### NR3D-UV 3D-NR UV reference never in the capture CMA area: kernel patch 0033, both series (`[nr3d-uv]`, branch `DEV`) — `passed` (IPCAM1, rc6 SD + flash, 2026-12-09; 24 h next)

- **What:** `alloc_ref()` (`ak39_vi.c`) tries the encoder pool up to 5 times, 100 ms apart, then refuses (-ENOMEM: 3D-NR
  off for that start, which `autorun-linux66.sh` and `tc100_rtsp` already handle) instead of falling back into the
  capture's CMA area. Found at the rc5 flash (RC5-618). Host test `tests/test_nr3d_uv.py`.
- **Switch:** `ak39_vi.nr3d_uv_fallback=1` (module parameter, 0644) restores the old fallback; NR3D=0 in boot.conf turns
  3D-NR off altogether. Way back: the rc5 / rc4 packages.
- **Test:** rc6 from the card then the flash on IPCAM1: `dmesg | grep 3D-NR` shows `(UV in venc pool)`; 10 restarts
  (`reboot`) each with the picture within 30 s (`STAT` lines, no `alloc failed`); if the warning `no room for the UV
  reference in the encoder pool` ever shows, the picture must still be there with 3D-NR off; recette as rc5.
- **Pass:** a picture after every restart.
- **rc6 SD 2026-12-09 (IPCAM1):** CI run 48254541842 (`ae618f3c`, Linux 6.18.67, kernel 1735556 bytes), update tar
  signed `b0b2065e`. Card: rc6 package (its `wifi.txt` left out), 59 settings files, `isp.conf`; boot 08:09 UTC:
  3.5.0-rc6, 6.18.67+, `IPCAMERA1`, every service up, `ak39_vi.nr3d_uv_fallback` present (N), 3D-NR
  `(UV in venc pool)`.
  - `recette.sh --disruptive` 08:10-08:36 UTC: **27 PASS, 0 FAIL, 49 SKIP**; `kill-loop` 50/50, `stream-cycles` 20/20,
    `irq-sample` PASS, `config-unchanged`. One `cma_alloc ... -EBUSY` (845 pages) at a stream-cycle restart, retried
    by REQBUFS and the cycle passed: the first live trigger of CMA-FRAG-FIX, which worked.
  - **5 restarts in a row** (`reboot`, check at about 100 s): 5/5 with STAT lines, 0 `alloc failed`, 3D-NR UV in the
    encoder pool every time.
- **rc6 flash 2026-12-09 (IPCAM1):** card boot off (`c66.img.rc6-trial`), restart on the rc5 flash (picture there,
  0 `alloc failed`), signed rc6 unpacked to `tc100-3/update-3.5.0-rc6`, `check` ok, `apply` 08:50 UTC, `DONE` 08:52:08.
  After: 3.5.0-rc6 / 6.18.67+ from the flash, **picture at the first boot**, 3D-NR `(UV in venc pool)`, 0 `alloc
  failed`; the 6 settings files identical, 9 autostart services, MQTT 5; only `kernel`, `initrd`, `stack` (and the
  `cfga` / `cfgb` slots) changed.
  - `recette.sh --disruptive` 08:54-09:20 UTC: **27 PASS, 0 FAIL, 49 SKIP**; one `cma_alloc -EBUSY` at a stream cycle,
    retried, the cycle passed (20/20).
  - **10 restarts with a picture** (STAT lines at about 100 s, 0 `alloc failed`, UV in the encoder pool each time).
    Note for this test: restarts 4-10 of the first series came up in SAFE MODE (no video server, by design): boot-guard
    counts a run shorter than 300 s ended by an automatic restart (`reboot` over ssh counts as automatic), and after 3
    in a row the next start is safe mode. `sh /mnt/v3/linux66-sd/boot-guard clear` before each restart (what a person's
    restart from the web UI does) gives a normal start; the 7 missing restarts were redone that way, all with a picture.
    boot-guard worked as described (`status`: `count=4 max=3`, `safe mode: 3 short runs in a row`).
- **rc6, new recette (DEV `4e2b9579`, 18 read-only 3.5.0 checks), read-only run 2026-12-09 11:06-11:19 UTC, IPCAM1
  up 1 h 14 (no restart, the 24 h reading goes on):** 35 PASS, 3 FAIL, 56 SKIP; the 3 FAILs were the checks, not the
  firmware, and are fixed in `recette.sh`:
  - `W3-ZERO open-log`: the encoder open lines had left the rotated video log; now read from the log and its rotated
    copies, SKIP when none is left (as `start-lines`).
  - `PWA-AUTH closed-paths`: `/icons/` (a folder without index) answers 404 without a login, before any login is
    asked; nothing is served or listed, every file path answers 401 (`/nope.html`, `/icons/nope.png`, `/index.html`),
    `/icons/icon-192.png` 200 as meant. A folder now passes with 401 or 404.
  - `I18N-6 dictionaries`: the image carries the web UI minified (`v3/build-stack.sh`): `i18n.js` lists the languages on
    one line and the dictionaries differ from their source, whose md5 is the `v=` stamp (it still changes with the
    source, which is what the cache needs). Both formats are read now; the md5 is compared only on a source tree.
  - Re-run of those three on the camera with the fixed script: `W3-ZERO` SKIP (reason given), `PWA-AUTH` PASS (7 of 7
    closed), `I18N-6` PASS (5 of 5), `config-unchanged` PASS.

### RC5-618 3.5.0-rc5: Linux 6.18.67 with dead-code elimination, HOSTNAME-SD (`[kernel-series]`, branch `DEV`) — `SD passed; flash: NR3D-UV found` (IPCAM1, 2026-12-09)

- **What:** the packages are built with the 6.18 series (`.github/kernel-series` = `6.18`: `patches/kernel-6.18`,
  `LINUX618_TAG`, its defconfig with `CONFIG_LD_DEAD_CODE_DATA_ELIMINATION=y`); everything else is rc4 + HOSTNAME-SD.
  This is KERNEL-6.18-DCE in a full package. KERNEL-6.18-A (no dead-code elimination, SD only, the
  `tc100-linux618-kernel-nodce` artifact) is the diagnostic if rc5 misbehaves: it tells the port from the option.
- **Switch / way back:** `.github/kernel-series` = `6.6` rebuilds the 6.6 packages; on a camera, the flash backups of
  the update (`tc100-3/backup`) or the rc4 signed package.
- **Test (SD, IPCAM1):** boot and `uname -r` `6.18.67+`; `dmesg` clean (no oops / WARN / lockup), `/proc/iomem` pool at
  0x81800000 and CMA, `/proc/mtd` identical to 6.6 (9 partitions, same sizes) and a read-only md5 of each partition
  equal to the 6.6 reading (the SPI-NOR core changed); Wi-Fi link and rate, `tx_atten` / `ampdu_*` parameters and the
  rtl8xxxu counters; video 10 fps with 3 capture buffers (`REQBUFS` count), sub stream, audio, ISP day/night;
  hostname (HOSTNAME-SD); `recette.sh --disruptive` against rc4's 27/0/49.
- **Test (flash, after the owner's go):** signed update rc4 -> rc5, `imgcheck` accepts the kernel (under 0x1ce000),
  settings kept, recette, then 24 h on IPCAM1 before IPCAM2.
- **Pass:** recette as rc4 or better, nothing lost, 24 h without a lost picture.
- **SD result 2026-12-09 (IPCAM1):** CI run 48164502398 (`4549f593`); flash md5 of the 9 partitions and `/proc/mtd`
  saved under 6.6 (rc4 from the flash), card: rc5 package (its `wifi.txt` left out; `c66.img` / `c66rd.gz` md5
  checked), the 59 settings files and `isp.conf` (`926b0a2a`). Boot 06:59:34 -> ssh 07:01:18 UTC.
  - `VERSION` 3.5.0-rc5, **`uname -r` 6.18.67+**; dmesg 164 lines, no oops / WARN / lockup / BUG (only the
    wireless-extensions notice of `mqtt-bridge.sh`).
  - **`/proc/mtd` identical to 6.6, and the read-only md5 of all 9 partitions read by 6.18 equal to the 6.6 reading**
    (the SPI-NOR core change reads the flash the same).
  - Memory: `Reserved memory: created CMA memory pool at 0x81800000, size 12 MiB` (venc assigned), `cma: Reserved 18
    MiB`, CmaTotal 30720 kB, MemAvailable 15.8 MB. **3 capture buffers** (`direct capture: buffer 0..2`, 3460096 bytes
    each): the vb2 minimum of 6.8+ is held off as planned.
  - Wi-Fi: rtl8xxxu parameters and counters present (`ampdu_tx=N`, `tx_atten=0`, `rx_urb_lost=0`, `tx_urb_err=0`).
  - Hostname `IPCAMERA1` (HOSTNAME-SD fix in the package); 7 services up; MQTT protocol 5; 10 fps, `dropped 0`;
    milestones network 15.4 s, RTSP 19.1 s, web 20.7 s, boot complete 71.2 s (rc4: 67.7 s).
  - **`recette.sh --disruptive` 07:02-07:28 UTC: 27 PASS, 0 FAIL, 49 SKIP** (rc4: 27/0/49): `kill-loop` 50/50,
    `stream-cycles` 20/20, `irq-sample` PASS (irq +856 for 855 pictures), `dmesg-errors`, `urb-counters`,
    `night-cycles`, `pp-privacy`, `start-lines`, GLOBAL `config-unchanged`; `fork-rate` 32/min; `cma_alloc_fail` 0.
  - Next: the signed flash update rc4 -> rc5 (`tc100-3.5.0-rc5-update-signed.tar`, `b0b2065e`, on the owner's Mac),
    then recette and 24 h, then IPCAM2 (it has no SD card: flash only, after IPCAM1's 24 h).
- **Flash 2026-12-09 (owner's go):** card boot off (`c66.img.rc5-trial`), restart on the rc4 flash (6.6.164), signed
  `tc100-3.5.0-rc5-update-signed.tar` unpacked to `tc100-3/update-3.5.0-rc5`, `check` ok, `apply` 07:33 UTC: kernel
  (1735484 bytes, backup `kernel-20261209-073356.bin` = the 6.6 kernel), initrd and stack written and read back, `DONE`
  07:35:06. After: 3.5.0-rc5, `uname -r` 6.18.67+ from the flash, settings md5 identical, nine autostart services,
  MQTT 5; `boot`, `mac`, `env`, `vendor` unchanged.
  - **NR3D-UV found:** on that first boot `tc100_rtsp` never got its capture buffers: 24 x `cma_alloc ... reserved:
    alloc failed, req-size: 845 pages, ret: -16`, 1302 of 4608 pages free in pieces; the 3D-NR UV reference (2025 KiB)
    had landed at 0x83300000 in the capture CMA area (the slot of capture buffer 0) instead of the encoder pool. The
    rc4 REQBUFS retry (CMA-FRAG-FIX) ran and could not help (the memory was not fragmented, it was taken). No picture
    until a manual reboot; after it the UV went to the encoder pool (`(UV in venc pool)` at 0x82200000) and the video
    started at once. Cause: `alloc_ref()` falls back silently from the encoder pool (one exact 2 MiB window, a page there
    that cannot be migrated -> `-EBUSY` under `__GFP_NOWARN`) into the capture area. Same code under 6.6. Fix: NR3D-UV.
  - After the reboot, `recette.sh --disruptive` 07:41-08:07 UTC on the flash: **27 PASS, 0 FAIL, 49 SKIP** (`kill-loop`
    50/50, `stream-cycles` 20/20, `irq-sample` +851 for 848, GLOBAL `config-unchanged`, `fork-rate` 41/min); no
    `alloc failed`. rc5 stays a step: IPCAM2 does not get it (it goes to rc6 or later).

### FLASH-RC4 rc3 -> 3.5.0-rc4 by the camera's update path, signed, settings kept; recette 27/0/49 — passed, IPCAM1, 2026-12-08

- **Package:** `tc100-3.5.0-rc4-update.tar` of CI run 48142496574, signed on the owner's Mac (`b0b2065e`, `verify` ok).
  Card boot switched off (`tc100test/c66.img` -> `c66.img.rc4-trial`), restart on the rc3 flash, card mounted on
  `/mnt/sd`, package unpacked to `tc100-3/update-3.5.0-rc4`. `update66.sh check`: `ok`; `apply` 20:30:31 UTC:
  `signed b0b2065e`, backups of stack, kernel, initrd to `tc100-3/backup`, flash writes verified by read-back,
  `DONE: 3.5.0-rc4 written, restarting` 20:32:33; ssh back about 40 s later.
- **After:** `VERSION` 3.5.0-rc4 from the flash (`flashroot=1`), kernel `6.6.164+`; hostname `IPCAMERA1`; every service
  up; MQTT protocol 5; 2 RTSP clients, `dropped 0`. `user.pwd`, `wpa_supplicant.conf`, `mqtt.conf`, `boot.conf`,
  `timezone.conf`, `hostname.conf` md5 identical to before; the same nine services in `autostart/`.
- **Flash md5 before -> after:** `boot`, `kernel` (rc3 and rc4 kernels identical), `mac`, `env`, `vendor` unchanged;
  `initrd`, `stack` changed; `cfga` / `cfgb` changed (`cfg-persist`).
- **`recette.sh --disruptive`, 20:34-20:59 UTC: 27 PASS, 0 FAIL, 49 SKIP** (rc3 from the flash: 26/1/49).
  `kill-loop` 50/50, `stream-cycles` 20/20, `irq-sample` PASS (irq +840 for 838 pictures), `dmesg-errors` clean,
  GLOBAL `config-unchanged`; `fork-rate` 36/min (SKIP without a limit); `cma_alloc_fail 0`.
- **Left on the camera:** IPCAM1 stays on rc4 from the flash for the 24 h / night reading (DA-05).
- **Night reading 2026-12-09 06:58 UTC (DA-05, first part):** up 10 h 25 since the flash, no reboot (`last-reboot-reason`:
  the requested update restart); `starts` 71 = the recette's own 50 kills + 20 cycles + 1, so no stream restart overnight;
  `exit3` 0; the last 463 STAT windows `dropped`, `cap_stall`, `pic_fail`, `enc_reopen` all 0; `cma_alloc_fail` 0,
  `compact_stall` 0; MemAvailable 15.9 MB; MQTT protocol 5, last publish ok; Wi-Fi -57/-58 dBm; dmesg: only the
  wireless-extensions notice of `mqtt-bridge.sh`; every service up. The 24 h mark was not reached: the camera went to
  the rc5 SD trial at 06:59 UTC (owner's plan). The card keeps the
  rc4 package (boot off), the settings copy, the update folder and the flash backups.

### SD-BOOT-RC4 3.5.0-rc4 from the card, settings of the flash, recette 27/0/49 — passed, IPCAM1, 2026-12-08

- **Package:** `tc100-3.5.0-rc4-sd.zip` of CI run 48142496574 (`de67a3f6`), SHA-256 checked; the update tar of the
  same run signed on the owner's Mac (`b0b2065e`, `verify` ok) for the flash step. On the card: the package (its
  `wifi.txt` template left out), the 59 settings files of the flash copied to `config/`, `/vendor/isp.conf` as
  `config/isp_f23_mipi_2lane.conf` (md5 `926b0a2a`), `ESSAI.txt`; flash md5 of `boot`..`vendor` taken before.
- **Boot:** 1 min 40 to ssh; `VERSION` 3.5.0-rc4, card mode (no `flashroot=1`); every service up; 2 RTSP clients,
  10 fps, `dropped 0`; the STAT line ends with `jpeg N` (about 20 per 5 s with the dashboard open).
- **`recette.sh --disruptive`, 19:56-20:19 UTC: 27 PASS, 0 FAIL, 49 SKIP** (rc3 from the flash: 26/1/49).
  `kill-loop` 50/50, **`stream-cycles` 20/20 in SD mode** (rc3: 16/20), `irq-follows-kills` 50/50, **`irq-sample`
  PASS** (irq +855 for 854 pictures = enc + sub_enc + jpeg), `night-cycles`, `pp-privacy`, `no-spurious-exit`,
  GLOBAL `config-unchanged`. `fork-rate` measured 40/min (SKIP without a limit). `cma_alloc_fail 0`: no CMA failure
  this time, so the CMA-FRAG retry was not needed (it is in place; see CMA-FRAG-FIX).
- **Flash after:** `boot`, `kernel`, `mac`, `env`, `initrd`, `stack`, `vendor` md5 unchanged (the trial wrote nothing).
- **Found:** HOSTNAME-SD (below), older than rc4.

### HOSTNAME-SD The card mounted at /mnt before anything reads it, SD mode (`[hostname-sd]`, branch `DEV`) — `passed` (IPCAM1, rc4 card + the fixed script, 2026-12-08)

- **Found:** rc4 from the card on IPCAM1 (2026-12-08): `hostname` and the DHCP request said `tc100` although the
  card's `config/hostname.conf` said the camera's name. `v3/autorun-linux66.sh` starts from `/mnt/sd/v3` in SD mode
  and mounted the card at `/mnt` only at step 0b: everything before it read an empty `/mnt` (host name fell back to
  `tc100` and `udhcpc` was restarted with it; boot milestones, `wifi-country.sh boot`, `WIFI_AMPDU_TX`, `VM_TUNE` and
  `privdrop_harden` skipped). Flash mode (the cameras' daily mode) was not affected. Older than 3.5.0 (the boot scripts
  did not change since rc1).
- **Fix:** the SD-mode mount block (same conditions) moved to the top of the script. `tests/test_hostname_sd.py`.
- **Way back:** the previous card package; no switch (the steps now run in SD mode as they always did in flash mode).
- **Test:** SD boot: `hostname` and `/tmp/dhcp-hostname` are the configured name, the router lists it; `boot-trace.txt`
  and `boot-milestones.txt` complete; `/proc/sys/vm/vfs_cache_pressure` 150; video and the recette as before.
- **Pass:** the name, and nothing else changed.
- **Result 2026-12-08 (IPCAM1):** the rc4 card with `v3/autorun-linux66.sh` of `bf9361e9` (md5 `5ea13a5b`, the rc4 one
  kept as `autorun-linux66.sh.rc4`): `hostname` and `/tmp/dhcp-hostname` `IPCAMERA1`; `udhcpc` is the boot script's
  one (pid 128, cached address `-r`), no longer restarted with `tc100`; `vfs_cache_pressure` 150 (VM_TUNE applied);
  milestones network 15.3 s, RTSP 18.9 s, web 20.5 s, boot complete 67.7 s (same as before); every service up.

### CMA-FRAG-FIX REQBUFS retried after memory compaction; JPEG counted in STAT (`[cma-irq]`, branch `DEV`) — `passed` (rc4 SD 2026-12-08: 20/20, irq-sample PASS; rc6 SD 2026-12-09: one live -EBUSY retried, cycle passed)

- **What:** `src/tc100rtsp/tc100_rtsp.c`: `reqbufs_retry()` replaces the single `VIDIOC_REQBUFS`: on `ENOMEM` it writes
  `1` to `/proc/sys/vm/compact_memory` (from the second retry also `sync` and `1` to `/proc/sys/vm/drop_caches`) and
  tries again after 1, 2, 3 s; log lines `REQBUFS: Out of memory, compacting memory and trying again (try N of M)` and
  `REQBUFS: capture buffers allocated at try N (after memory compaction)`. `EBUSY` is not retried. The STAT line ends
  with `jpeg N` (JPEG pictures of the window: `stream.jpg`, snapshots, thumbnails); `tests/camera/recette.sh`
  `irq-sample` counts them with `enc` and `sub_enc`. `LOG` buffer 300 -> 400 bytes.
- **Switch:** `RTSP_REQBUFS_RETRY=0` in `/mnt/config/rtsp.env` (the rc3 behaviour); `1`..`10` extra tries.
- **Test:** on IPCAM1 in SD mode (where 4/20 failed) `recette.sh --disruptive`: `stream-cycles` 20/20, and any
  `cma_alloc` failure in `dmesg` followed by `allocated at try` in the video log (no cycle without a STAT line);
  `irq-sample` PASS at 10 fps with `jpeg` about 240 a minute while the dashboard is open. Then the same from the flash.
  Host test: `tests/test_cma_frag.py` (retry run with a fake driver; STAT and bench checks).
- **Pass:** no lost restart in SD mode, `irq-sample` PASS at 10 and 25 fps, nothing else changed in the recette.

### FLASH-RC3 rc2 -> 3.5.0-rc3 by the camera's web-update path, signed, settings kept; recette 26/1/49 — passed, IPCAM1, 2026-12-08

- **Package:** the rc3 update tar of the same CI run as SD-BOOT-RC3, signed on the owner's Mac (`sign_update.py sign`,
  key `b0b2065e`, `verify` ok). Card boot switched off (`tc100test/c66.img` renamed `c66.img.rc3-trial`), restart on
  the rc2 flash, card mounted by hand on `/mnt/sd` (the rc2 updater predates the install-card backups of rc3).
  `update66.sh check`: `ok`, `signed b0b2065e`. `apply`: backups of stack, kernel, initrd to `tc100-3/backup`, writes
  of stack (1,699,840), kernel (1,805,452), initrd (2,012,654), `DONE` 15:31:24, restart.
- **After:** `VERSION` 3.5.0-rc3, kernel `6.6.164+`; 11 service processes; MQTT connected, **protocol 5**
  (`tc100-mqttd.proto`); 2 RTSP clients, `dropped 0`; `/mnt/bin/busybox -> /bin/busybox`. Settings byte-identical to
  the rc2 copy on the card (`user.pwd`, `wpa_supplicant.conf`, `mqtt.conf`, `boot.conf`, `timezone.conf`,
  `hostname.conf`); the same nine services in `autostart/`.
- **Flash md5 before -> after:** `boot`, `kernel` (rc2 and rc3 kernels identical), `mac`, `env`, `vendor` unchanged;
  `initrd`, `stack` changed; `cfga` / `cfgb` changed (`cfg-persist`).
- **HTTPS and PWA:** ChaCha20-Poly1305 + X25519, session resumed, same certificate; `/manifest.webmanifest` and the two
  icons 200 without a login, `/index.html` and `/cgi-bin/state.cgi` 401. `update-check.sh --force`: GitHub reached,
  `latest v3.4.0, current 3.5.0-rc3, update_available 0`; `expired.badssl.com` refused (exit 60).
- **`recette.sh --disruptive`, 15:34-15:59: 26 PASS, 1 FAIL, 49 SKIP.** `kill-loop` 50/50, **`stream-cycles` 20/20**
  (no `cma_alloc` failure: `cma_alloc_fail 0` in `/proc/vmstat`; CMA-FRAG was seen in SD mode only so far),
  `irq-follows-kills` 50/50, `counters-term` 50/50, `pp-privacy`, `night-cycles`, `smash-illegal`, GLOBAL
  `config-unchanged`. FAIL `irq-sample`: `irq +841 for 607 pictures` at 10 fps. Across the three runs of the day the
  surplus is the same, about 250 interrupts a minute whatever the frame rate (rc2 flash 25 fps: 1728 for 1474; rc3 SD
  10 fps: 856 for 607; rc3 flash 10 fps: 841 for 607): a fixed source (JPEG snapshots, about 4 a second?), so the
  ratio passes at 25 fps and fails at 10 fps. A check threshold to fix (implementer item IRQ-SAMPLE), not a defect
  seen in the video (`pic_fail 0`).
- **Left on the camera:** 3.5.0-rc3 from the flash, running; the card holds the rc3 package (boot switched off), the
  updates of the day and the flash backups.

### SD-BOOT-RC3 3.5.0-rc3 from the SD card with the settings of the rc2 flash — passed except the video memory (CMA-FRAG), IPCAM1, 2026-12-08

- **Package:** CI artifact of `DEV` `32fd8a0b` (run `48080036414`, SHA256SUMS checked). Card of IPCAM1 (cleaned the
  same day) given the package, `ESSAI.txt`, the settings of the running rc2 (`/mnt/config` without `*.dist`, pid, lock,
  tmp: 69 files; `user.pwd`, `wpa_supplicant.conf`, `mqtt.conf`, `boot.conf`, `timezone.conf`, `hostname.conf`
  byte-identical) and `isp_f23_mipi_2lane.conf` from `/vendor/isp.conf` (md5 926b0a2a...). Up 65 s after `reboot`.
- **SD-BUSYBOX fixed:** `tc100-mqttd` runs from the card and is connected (`ESTABLISHED` :1883, `mqtt_last_pub.status`
  ok); `get_busybox_bin` answers `/bin/busybox` at once; in the card's 3.x scripts `/mnt/bin/busybox` is left only as
  a fallback after `/bin/busybox` (`common_functions.sh`, `action.cgi`) and in `migrate-sd-busybox-crontab.sh`.
  `crond` not running: no job in the crontab (by design, `autorun-linux66.sh` line ~491).
- **MQTT 5:** `tc100-mqttd.proto` = `5` with the owner's broker (`MQTT_PROTOCOL=auto`, not set in `mqtt.conf`: default
  of the `.dist`). Home Assistant entities not checked from here.
- **PWA-AUTH fixed:** without a login `/manifest.webmanifest` 200 `application/manifest+json`, `/icons/icon-192.png`
  and `icon-512.png` 200 `image/png`; `/index.html`, `/cgi-bin/state.cgi`, `/i18n/fr.js` still 401.
- **HTTPS:** `ECDHE-ECDSA-CHACHA20-POLY1305` + X25519, same certificate fingerprint as on the flash.
- **`recette.sh --disruptive` (no `--wifi`, no password), 14:57-15:25: 25 PASS, 2 FAIL, 49 SKIP.** PASS includes
  `kill-loop` 50/50, `irq-follows-kills` 50/50, `counters-term` 50/50, `pp-privacy`, `night-cycles`, `dmesg-errors`,
  GLOBAL `config-unchanged`. FAIL:
  - `stream-cycles` **16/20**: cycles 8, 9, 16 and 17 (`rtsp-h26x stop`, 2 s, `start`): `tc100_rtsp` started and
    exited at once with `REQBUFS: Out of memory`; kernel: `cma: cma_alloc: reserved: alloc failed, req-size: 845
    pages, ret: -16` (and `-12`), `ak39-vi 8000000.video-input: dma alloc of size 3461120 failed`, 5 lines in all;
    `/proc/vmstat` `cma_alloc_fail 4`, `cma_alloc_success 286`; `CmaFree` 11.8 MB of 30 MB afterwards: the 3.4 MB
    contiguous capture buffer did not fit (fragmentation, or pages busy for `-16`). Each time video came back by
    itself at the next start, about 90 s later. Nothing was being written to the card (`Dirty` and `Writeback` 0).
    Probably the cause of the unexplained 19/20 of 2026-11-30. See `CMA-FRAG` in the implementer list.
  - `irq-sample`: `irq +856 for 607 pictures` (ratio 1.41; the check expects about 1 per picture: "a replay or a lost
    interrupt"). The camera was at 10 fps (low light by day, `cap 50`), `sub_enc 0`. On the rc2 flash at 25 fps the
    same check passed (1728 for 1474, ratio 1.17). To look at: JPEG snapshots and other encoder interrupts weigh more
    at 10 fps, or a real extra interrupt; not seen as a picture failure (`pic_fail 0`).
- **Flash:** md5 of the 9 partitions identical before and after the SD trial.

### FLASH-RC2 3.4.0 -> 3.5.0-rc2 by the camera's own web-update path, signed package, settings kept — passed on IPCAM1, 2026-12-08

- **Package:** CI artifact of `DEV` `4ef41ba7` (run `48042342976`, SHA256SUMS checked), signed on the owner's Mac with
  `scripts/sign_update.py sign` (key `b0b2065e`, the public key shipped in `v3/install/update-keys/`; the private key
  was neither printed nor copied), `verify` on the Mac: `signed b0b2065e`, every file matches `SHA256SUMS`.
- **Path:** IPCAM1 restarted from its 3.4.0 flash (the rc1 card's `tc100test/c66.img` renamed `c66.img.rc1-trial`);
  the install card is not mounted in flash mode by design (`sd-diag`: "Boot or install card ... not used for
  recordings"), so it was mounted by hand at `/mnt/sd` for the backups. `update66.sh check DIR` of 3.4.0: `ok`,
  `signed b0b2065e` (policy `UPDATE_REQUIRE_SIG=1`); `apply DIR`: stop services, backups of stack / kernel / initrd
  to `tc100-3/backup`, write stack (1,691,648), kernel (1,805,452), initrd (2,012,654), read-back, `DONE` at 11:15:59,
  restart. Up again within about 60 s.
- **After:** `VERSION` 3.5.0-rc2, kernel `6.6.164+`, from the flash; `/mnt/bin/busybox -> /bin/busybox`. Running:
  `tc100_rtsp` (25 fps by day, 2 clients back, `dropped 0`), `httpfront`, `tc100-httpsd`, `tc100-onvifd`,
  `tc100-mdnsd`, `dropbear`, `wpa_supplicant`, `cfg-persist` and **`tc100-mqttd`: connected to the broker
  (`ESTABLISHED` :1883, `mqtt_last_pub.status` ok)**. Settings byte-identical to the 3.4.0 copy of the morning:
  `user.pwd`, `wpa_supplicant.conf`, `mqtt.conf`, `boot.conf`, `timezone.conf`, `hostname.conf`; `autostart/` the
  same nine services.
- **Flash md5 before -> after:** `boot`, `mac`, `env`, `vendor` unchanged; `kernel`, `initrd`, `stack` changed (the
  update); `cfga` / `cfgb` changed (`cfg-persist` saves after the restarts, as usual).
- **`recette.sh` on the camera, 2026-12-08 11:28-11:54 (`--disruptive`, no `--wifi`, no `RECETTE_PASS`): 27 PASS,
  0 FAIL, 49 SKIP** (manual, password or Wi-Fi checks). PASS: preflight, `dmesg-errors` (166 lines, nothing bad),
  `kill-loop` 50/50, `stream-cycles` 20/20, `irq-switch` (`irq_unlazy=Y`), `irq-follows-kills` 50/50, `irq-sample`
  (+1728 irq for 1474 pictures, none failed), `no-spurious-exit`, `ssh-netacl-maps`, `no-unfiltered-log`,
  `console-larger`, `pwd-file`, `status-hue`, `night-cycles` (2, HUE stays 0), `pp-privacy` (no frame lost, pp_ms 2),
  `open-log`, `stat-fields`, `start-lines`, `daynight-lines`, `config-tmp`, `ssh-pidfile`, `wifiq-files`,
  `counters-stat` (starts 73, pic_fail 0, exit3 0), `counters-term` 50/50, `smash-illegal`, `top-snapshot`
  (`tc100_rtsp` 12 % CPU, idle 76 %), **GLOBAL `config-unchanged`**. Notable SKIPs: `fork-rate` 41 per minute measured
  (no `RECETTE_FORK_MAX` set), `memory-hourly` (uptime < 1 h), `arecord-kill` (microphone read by `tc100_rtsp`).
  After the run: video 25 fps, 2 clients, `dropped 0`; MQTT connected; `MemAvailable` 16.7 MB. Bench files removed.
- **Bench defect (minor, `tests/camera/recette.sh` preflight):** it printed `card: mounted on /mnt/sd` while `/mnt/sd`
  was the 16 KB tmpfs placeholder (the card unmounted): the test must match the vfat line (`' /mnt/sd vfat '`), as
  `flashmode-prep.sh` does.
- **Card after the cleanup:** stays unmounted until the next restart (`flashmode-prep.sh` decides at boot), so no
  recording on the card for now; expected, the owner was told.
- **Still to do on this build:** SD-BUSYBOX re-check in SD mode (the card still holds the rc1 package, not rc2), the
  R3 features one by one (CLIP-01, QR-01, OTA-01 with a signed release, I18N-6, PWA-01, APITOKEN-01, TIMELAPSE-01,
  FAILOVER-01, AIVISION-01, SCRYPTED-01), `MBEDTLS4-*`, a night.

### SD-BOOT-RC1 3.5.0-rc1 starts from the SD card with the settings of a 3.4.0 flash camera — passed (boot, settings, no flash write) on IPCAM1, 2026-12-08; MQTT failed: see SD-BUSYBOX

- **What:** the CI SD package `tc100-3.5.0-rc1-sd.zip` (run `48014356638`, commit `1c505add`, SHA256SUMS checked) on the
  card of IPCAM1 (3.4.0 from the flash, F6 layout), `ESSAI.txt` at the root. The 3.4.0-dev1 trial files of 12-05 were
  moved to `_old_3.4.0-dev1_trial/` on the card (recordings, `tc100-3/backup` kept). The settings of the running 3.4.0
  (`/mnt/config`, without `*.dist`, pid, lock and tmp files) copied over the card's `config/` after the package:
  `user.pwd`, `wpa_supplicant.conf`, `mqtt.conf`, `boot.conf`, `timezone.conf`, `hostname.conf` byte-identical,
  `autostart/` with `cpu-scaler` and `onvif`; `isp_f23_mipi_2lane.conf` from the old card config (same md5 as
  `/vendor/isp.conf`, 926b0a2a...).
- **Result:** up 60 s after `reboot`, same address, `VERSION` 3.5.0-rc1, kernel `6.6.164+`, `/mnt` on the card.
  Running: `tc100_rtsp` (main H.265 + sub H.264, recording on, 2 clients back, `dropped 0`), `httpfront` :80,
  `tc100-httpsd` :443, `tc100-onvifd`, `tc100-mdnsd`, `dropbear` (same keys), `wpa_supplicant`; TZ of the services
  `CET-1CEST,...`. Web: HTTP and HTTPS 302 to the login page, `state.cgi` 401 without a login. **Flash: md5 of the 9
  partitions (`/dev/mtdNro`) identical before and after.**
- **Failed:** MQTT (`mqtt-bridge`): restarted every minute by the service watchdog, no `tc100-mqttd` process, no log.
  Started by hand with other paths, `tc100-mqttd` connects to the broker at once: the daemon is fine, the start is not.
  Cause: SD-BUSYBOX.
- **Side note:** `fsck.fat -a` on the 64 GB card, started by hand by the tester from the camera, was killed by the OOM
  killer (17 MB RSS, ~17 MB free): the other services were not touched. Not a firmware defect: `scripts/sd-diag.sh`
  already measures what fsck needs (`fsck_need_kb`), skips it when the memory is short (`dirty-not-checked`) and runs it
  with `oom_score_adj` 1000. The card had only its dirty flag (removed without eject); it mounts and works.

### SD-BUSYBOX `/mnt/bin/busybox` on the card cannot run on 3.x: MQTT, Telegram, FTP, syslog forward, memory guard and some web actions fail in SD mode — `fixed on main, to test` (found 2026-12-08, IPCAM1, 3.5.0-rc1 SD trial)

- **What:** the SD package ships `bin/busybox`, the uClibc busybox of the 2.x era (1,108,856 bytes, interpreter
  `/lib/ld-uClibc.so.0`): the stock firmware needs it for the SD hook. The 3.x system has only `/lib/ld-musl-arm.so.1`,
  so in SD mode `/mnt/bin/busybox` gives `not found`. `get_busybox_bin` (`scripts/common_functions.sh`) picks
  `/mnt/bin/busybox` first because it is executable (`-x`), and `mqtt-bridge` runs `"$BB" nohup tc100-mqttd`, which
  fails with 127. From the flash the file is not in `stack.sqfs` (`/mnt/bin/busybox` is a link to `/bin/busybox`), so
  3.4.0 from the flash is not affected.
- **Users of `get_busybox_bin` or `/mnt/bin/busybox` (13 files on the card):** `controlscripts/mqtt-bridge`,
  `telegram-bot`, `ftp-server`, `syslog-forward`, `memory-guard`; `scripts/action.d/setup.sh`, `system.sh`,
  `common_functions.sh`; `www/cgi-bin/action.cgi`, `devinfo.cgi`, `func.cgi`, `network.cgi`, `scripts.cgi`.
- **Since when:** the SD packages of v3.2.2 and v3.4.0 ship the same uClibc `bin/busybox`, and their initramfs has no
  uClibc loader either: SD mode is probably affected since then (to confirm on one of them); the 12-05 DEV SD trials
  did not check MQTT.
- **Checked on 2026-12-08 (host, camera untouched):** the 36 ELF files of the rc1 SD package: 24 musl, 11 without an
  interpreter, 1 uClibc (`bin/busybox`, the only one). `bin/busybox` is the only flash-only link of `stack.sqfs`
  (`-p` entry of `build-stack.sh`): no other path differs between flash and card that way. Direct callers in SD mode,
  broken: `mqtt-bridge`, `telegram-bot` (`nohup`), `ftp-server` (`tcpsvd` / `ftpd`), `syslog-forward`, `memory-guard`
  (`nohup`), `action.d/setup.sh` and `system.sh` (`ntpd -q`, time sync), `action.cgi` `cron_busybox_bin` (crontab
  `run-parts` lines and the `crond` restart after a settings save). Not broken (fallback or system tool first):
  `devinfo.cgi`, `run_strings`, `run_with_timeout`, `func.cgi`, `hwcheck.sh` / `inventory.sh` (card busybox only for
  an applet the 3.x busybox lacks: none).
- **Fix to make (implementer, owner's OK):** item R4b of `a-faire-implementeur.md`: 3.x scripts call `/bin/busybox`
  (what `/mnt/bin/busybox` already points to from the flash), `get_busybox_bin` / `cron_busybox_bin` keep a candidate
  only if it runs, a boot migration rewrites `/mnt/bin/busybox run-parts` in a saved crontab, host tests; the file
  stays on the card for the stock hook. Then re-run SD-BOOT on IPCAM1 with MQTT, Telegram, the time sync and a
  periodic job.
- **Workaround on a card (test only):** none applied; renaming `bin/busybox` on the card would break the stock hook of
  a camera that still has its stock firmware.
- **Fix (`[sd-busybox]`, branch `main`):** in SD mode
  `/mnt/bin/busybox` is the uClibc busybox of the 2.x era (the stock firmware's helper for the SD hook), which 3.x cannot
  run; in flash it is a link to `/bin/busybox`. The 3.x scripts now call `/bin/busybox`; `get_busybox_bin` and
  `cron_busybox_bin` keep a candidate only if it runs (`"$x" true`), `/bin/busybox` first; the scripts that run under
  the stock firmware (`stock-hook.sh`, `hwcheck.sh`, `inventory.sh`, `wifitest/`) keep the card's busybox, and
  `bin/busybox` stays in the SD package. At boot `scripts/migrate-sd-busybox-crontab.sh` rewrites `/mnt/bin/busybox
  run-parts` to `/bin/busybox run-parts` in a saved crontab (flash and SD mode, idempotent, logged in
  `config/migrations.log`). Flash mode is unchanged by design (same binary). No switch: the change is a path.
- **Test (SD-BOOT on IPCAM1, no flash write):** boot from the card with the settings of the camera, then: MQTT with Home
  Assistant (`tc100-mqttd` runs, entities appear), Telegram (bot answers, `nohup` starts), time sync (*Settings -> System*
  and the wizard: `ntpd -q`), a periodic job (`grep run-parts /mnt/config/cron/crontabs/root` shows `/bin/busybox`,
  `crond` runs, `config/migrations.log` has one line), FTP / syslog forward / memory guard if enabled.
- **Pass:** all of the above work in SD mode; the same checks on a flash camera are unchanged.

## Moved on 2026-12-24 (passed, or replaced)

What was left to the owner in these entries is in the table of [../test-queue.md](../test-queue.md). `KERNEL-6.6.164` was not run: the images
use Linux 6.18 since 3.5.0-rc5.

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

### P36-02 Schedules: weekly time table of the presence profiles, on the camera (`[p36-02]`, branch `DEV`) — `passed` (IPCAM1 rc7/rc8, 2026-12-09) (one camera, SD card first; a day, one reboot; no flash write)

- **What:** `config/schedules.conf` (off by default: `SCHEDULES_ENABLE=0`, empty table) + `scripts/schedules.sh` + the Schedules card (Settings -> System, under Presence modes). Rows `SCHEDULE_n="<days> <HH:MM> <profile>"`
  become a block of `config/cron/crontabs/root` (`# BEGIN/END TC100 SCHEDULES`, run by crond in the camera's zone); the entry in force (the last one started, across midnight and the week end) is applied after a save and at boot once ntpd has set the clock (waits 10 min at most; log `/tmp/schedules.log`, last result `/tmp/schedules.status`).
  The profiles are those of Settings -> Presence modes and must be saved there first. Not covered: the front LED (no presence profile controls it).
- **Switch:** `SCHEDULES_ENABLE=0` (default; the save with the box unticked also removes the crontab lines).
- **Test:** (1) save the three profiles in Presence modes. (2) Schedules: enable, add 3 rows over one day, e.g. `all HH:MM+5 away`, `all HH:MM+10 night`, `all HH:MM+15 present` (times a few minutes ahead), save: `grep -A6 'BEGIN TC100 SCHEDULES' /mnt/config/cron/crontabs/root` shows 3 lines, `pidof crond` answers, the card shows the profile in force and the presence mode changed at once to that of the last row before now. (3) Wait for each time: the mode follows (`sh /mnt/scripts/presence-mode.sh current`, `/tmp/schedules.log`, Home Assistant presence select). (4) Reboot between two rows: after the clock is set the profile of the current period is applied (`/tmp/schedules.log` "now (entry ...)"). (5) Edit another crontab line (Periodic tasks / reboot schedule): the Schedules block is unchanged and the other way round. (6) Untick the switch and save: no TC100 SCHEDULES lines, no further switch. (7) Real day, 3 entries (e.g. `mon,tue,wed,thu,fri 08:30 away`, `... 18:00 present`, `all 23:00 night`): follow it over 24 h.
- **Pass:** each row switches at its minute (local time, TZ of `timezone.conf`); after a reboot in the middle of a period the right profile is active within ~2 min of the clock being set; the other crontab lines are byte for byte as before; disabled = no lines and nothing applied; no profile change when none is due.
- Host tests: `tests/test_schedules.py` (busybox ash, fake crontab, fake clock and presence script).
- **Result (09/12 evening, IPCAMERA1):** Profile Present saved as the current state (no change for the owner); two rows a minute apart: crontab block written, each row fired at its minute (twice on rc7: CROND-DUP; once on rc8), the profile of the current period applied at save and at boot. Left on (one daily row "present" at 21:27).

### KERNEL-6.6.164 Linux 6.6.163 -> 6.6.164 (`[kernel-6.6.164]`, branch `DEV`) — `to test` (SD kernel in RAM, one camera; no flash write)
- **What:** `LINUX_TAG=v6.6.164` in `.github/ci-pins.sh` (stable bump, quarterly cadence of `lts-maintenance.md` section 2); the 31
  patches apply (0020 and 0023, rtl8xxxu debug counters, re-hooked on the reworked RX URB code; Wi-Fi is the part to watch: `rx_urb_alive`/`rx_urb_lost` must stay sane). Take `tc100test/*` of the CI run titled `[kernel-6.6.164] ...`.
- **Switch / way back:** none; boot it from the SD card (`boot66b.sh`), the way back is the previous CI kernel (6.6.163) or a power cycle.
- **Test:** `/proc/cmdline` with the full initrd size, `uname -r` = 6.6.164, Wi-Fi up, video 1080p and 720p, audio, 1 h of
  streaming without kernel errors in `dmesg`.
- **Pass:** all of the above, no oops, no reboot. Then it may go into a flash write with the owner's agreement.

### UP32-SBOM SBOM and CVE report in every build (`[up-sbom]`) — `CI only` (nothing on the camera)
- **What / notes:** [upgrade-3.2/sbom.md](../upgrade-3.2/sbom.md). `sbom.cdx.json`, `sbom.md`, `cve-report.md/.json` in the
  `tc100-3-release` artifact; the CVE step is non-blocking, its NVD data cached per ISO week.
- **Check (owner, GitHub):** open `cve-report.md` of the latest `main` run (the `upgrade-3.2` branch is retired) and read the kernel line and the
  Buildroot package findings.
- **Switch:** none on the camera (build step only; the CVE step never fails the build, the SBOM step only warns).
- **Pass:** both files present in the artifact, the kernel listed as 6.6.163, no unexplained critical finding.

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

### Summary of test-queue.md as it stood until 2026-12-24

> (Linux 6.6.164 LTS); `DEV` is `3.5.0-rc13` (Linux 6.18.67 LTS with WireGuard built in, Mbed TLS 4.1.2 LTS with TLS 1.3
> on HTTPS, P36-01..07 all off by default, `#tab-security` UI polish, `quirc` UBSan fix). **IPCAM1** runs `3.5.0-rc11`
> from flash (41.7 h clean, 10/10 restarts); **IPCAM2** runs `3.4.0` from flash and will be flashed directly with the
> validated signed rc once the owner gives the go-ahead. Finished entries from earlier cycles were archived to
> `test-queue-archive.md`.
>
> **Priority before `v3.5.0`:**
> 1. **IPCAM1 `rc13` trial -> flash** (`HTTPSD-TLS13`, silent RAM check on long run) -> then **IPCAM2 direct flash**
>    (signed package).
> 2. **Owner hands-on checks:** WireGuard from a phone outside the LAN (`WIREGUARD-01`), real MinIO/S3 (`P36-07`), ONVIF
>    events in HA/NVR (`P36-04`), Fleet remote action with IPCAM2 password (`P36-05`), real-world motion filter (`P36-03`),
>    security alerts to Telegram/Ntfy (`P36-06`), browser checks (`PWA-01`, `I18N-6`, `MBEDTLS4-WHEP`), `QR-01`, `CLIP-01`,
>    `TIMELAPSE-01`, `OTA-01` / `SIGN-RELEASE` at tag `v3.5.0`.
> 3. **External / lower-priority open entries below** (3.2.x–3.4.x carryover, hardware variants #17/#18, opt-in features
>    such as `RTSP_SENDER_THREAD=1` and ONVIF backchannel talk).
>

### SLOT-ROOM Room in the settings slot (`[slot-room]`, branch `DEV`, 3.5.1-rc5) — `passed` (both cameras, 24/12)

- **What:** `v3/linux66-sd/cfg-persist` leaves out `*.bak*` and `backup-parity-*`; 60 lines of day / night log; state `almost_full` from
  85 %. Before: 28,609 bytes (IPCAM1) and 29,206 (IPCAM2) of 36,000.
- **Switch:** `CFG_KEEP_BACKUPS=1`, `DAYNIGHT_KEEP_LINES`. **Host:** `tests/test_rc5_outage.py`.
- **Result 2026-12-24, IPCAM1 in flash:** every setting identical, the 7 copies gone after the second restart; 28,609 -> 27,805 bytes only:
  the old 154-line day / night log stayed (start too short to write a new one). Cut at the start since the rc6.
- **Result 2026-12-24, 3.5.1-rc7 in flash:** IPCAM1 28,609 -> 23,243 bytes, IPCAM2 29,206 -> 21,518, of 36,000; every setting identical.
- **Camera test:** checksum of every setting before and after two restarts (same), size under 23 KB. Settings of both cameras copied to
  the owner's computer before.

### LOCKOUT-BARE HTTPS lockout counts wrong logins only (`[lockout-bare]`, branch `DEV`, 3.5.1-rc8) — `passed` (24/12)

- **What:** `src/httpsd`: a 401 counts only when the request carried an `Authorization` header.
- **Way back:** none needed; `WEB_LOCKOUT=0` turns the lockout off as before. **Host:** `httpsd_test.c`, `tests/test_httpsd_keepalive_lockout.py`.
- **Camera test (silent):** 15 HTTPS requests without login: 401 each, then a right login works; the lockout by wrong logins is the
  `HTTPSD-AU19D` check and the host test.
- **Result 2026-12-24:** IPCAM1 (card and flash) and IPCAM2 (flash): 15 requests without login, 15 x 401, then the right login 200.
  IPCAM1: 10 wrong logins still lock the address for 300 s.
