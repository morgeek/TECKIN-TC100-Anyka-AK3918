# `[qr-study]`: zero-UI Wi-Fi provisioning by QR code (`quirc`), roadmap 3.5.0, item R3, study

Study of 2026-12-07 on branch `qr-study` (from `DEV`). Nothing here changes code. It is the evidence and the plan for
"Zero-UI Wi-Fi provisioning via QR code" in milestone 2 of [../lts-maintenance.md](../lts-maintenance.md) section 3 (line 68).
It touches neither the kernel, U-Boot nor the flash layout. Line numbers are those of `DEV` at the start of the study.
Upstream facts marked *(memory)* were not checked online.

**Implementation (2026-12-07, branch `qrwifi-3.5` from `DEV`, `[qrwifi-3.5]`):** done as planned below (option B, button option A, boot window on an unconfigured camera, open and WPA3-only refused, notification); test-queue `QR-01`. Differences: quirc is built with `QUIRC_MAX_REGIONS=65534` (with 254 a noisy textured scene exhausts the region table; the price is RAM: `tc100-qrscan` peaks at about 2.2 MB per frame instead of the 0.8 MB of section 5, during a window only), the decoder reads the frame on standard input and writes the wifi.txt on standard output (root opens the files: the `tc100net` user needs no file access), `QR_ALLOW_OPEN` was not added (open networks refused, owner's decision).

**Short answers**

| Question | Answer |
|---|---|
| Where do the luma frames come from | `tc100_rtsp` already holds the 640x360 NV12 sub picture; it writes its luma plane (230 400 bytes) to `/tmp/qr-luma.y` about once a second **only while a flag file exists**. A separate process `tc100-qrscan` (quirc) reads it. No JPEG decoding, no extra capture, no cost when idle |
| CPU | quirc is linear in pixels; about 50 ms for a VGA frame on a modern x86 core (upstream README); estimate **0.5-1.0 s per frame** on the ARM926 (no FPU, 480 MHz), to be measured. 1 frame/s is enough; at nice 19 the encoders are not disturbed |
| Gate | already two states in the code: first boot (`/tmp/.first_boot`) and Wi-Fi down (`wifi-rescue.sh` link check). A press of **3-7 s already opens the rescue AP**: the QR window rides on that same press (no free gesture left) |
| Apply | `wifi-txt.sh apply` + `wifi-apply` exist and keep the old network as a priority-1 fallback; what is missing is a **confirm / rollback timer** (the existing one, `wifi-try.sh`, is for driver parameters only) |
| Security | acceptable only because it needs physical access (a view of the lens) and is closed 60 s after the window opens; it must never run in normal operation |
| Cost | flash about 20-30 KB (quirc is ISC, about 2 500 lines of C), RAM about 0.7 MB for 60 s then 0, effort **4-5 days + one camera round** |

Recommendation: **build it, as a separate process, with the window opened by the existing 3 s press and by an unconfigured
boot.** Owner decisions in section 8.

## 1. Where the frames come from

### 1.1 What `tc100_rtsp` has

- The V4L2 buffer is one NV12 picture; the sub picture (SW 640 x SH 360, `tc100_rtsp.c:76`) is stored after the main one and is
  made by the ISP sub channel (`hwsub`, `post_sub`, `:5240-5247`) or by the CPU (`sub_scale`). Its first `640*360` bytes are the
  luma plane, 230 400 bytes.
- The sub picture is only made on a frame that needs it: `sub_made = S[1].active || d_str || thumb_due` (`:5226-5227`). With
  the sub stream off and nobody reading `stream.jpg` it is not made at all. A QR window must add a term `d_qr` here.
- Three existing hooks show the pattern to follow: the flag-file checks four times a second (`:5207-5216`, `access()` on
  `/tmp/snapshot_request`, `/tmp/tc100_bw`), the `/tmp/dump_sub` request that writes the sub picture to `/tmp/sub.nv12`
  (`:5363`), and `jpeg_run` (`:5365`) that makes `/tmp/stream.jpg`.
- The overlay is painted on the sub picture before the encoders read it (`post_overlay(sp, SW, SH, 0)`, `:5249`: clock, masks).
  A clock over a QR is a risk (it hides modules): the dump for the decoder must be taken **before** `post_overlay` and
  before `priv_black`, from `sp` as `post_sub` left it. (The privacy mask: the QR window is a deliberate act, so the
  unmasked picture is wanted; the dump is never kept after the window.)

### 1.2 Options

| Option | CPU | RAM | Risk | Verdict |
|---|---|---|---|---|
| A. Decode `/tmp/stream.jpg` | JPEG decode of 640x360 (no hardware decoder in the encoder driver, software baseline decode about 100-200 ms) on top of quirc; also quality 40 and the overlay hurt the decode | decoder + RGB/luma buffers | adds a JPEG decoder (about 15-30 KB) | no |
| B. Raw luma file from `tc100_rtsp` (flag file) + separate `tc100-qrscan` | one 230 KB `memcpy` per second in the capture loop | 230 KB tmpfs + 230 KB decoder image + quirc work arrays | a crash of the decoder never touches streaming | **recommended** |
| C. quirc linked into `tc100_rtsp` behind a switch | same decode, in the capture thread | same, but resident in the streamer | quirc is fuzzed but takes untrusted pixels; a bug would stop the video; also a 0.5-1 s decode would stall the capture loop unless threaded | no |
| D. Shared memory (`/dev/shm`, mmap) instead of a file | none | same | needs a sync protocol (seq number) for nothing | file with write-then-rename, as `wfile` does |

Option B detail: `tc100_rtsp` writes `/tmp/qr-luma.y.new` then renames it (so the reader never sees half a picture; same
idea as `wfile("/tmp/stream.jpg", ...)`, `:5369`), at most once per second, only while `/tmp/qr_scan` exists. `tc100-qrscan`
reads the file, decodes, deletes it, waits for the next. The flag file is created by the gate (section 2) and removed at the
end of the window; `tc100_rtsp` stops dumping at the next 0.25 s check. The dump (230 KB) is about 0.2 ms of memcpy and one
tmpfs write: negligible. The 3D-NR/CMA budget of `AGENTS.md` is not touched (tmpfs is ordinary RAM; `MemAvailable` about 17 MB
while one client streams, `internals.md:298`).

If the sub stream is off or the ISP sub channel is disabled (`ak39_vi.sub_channel=0`), `hwsub` is false and `sub_scale` makes
the picture from the main one on the CPU: costly (but only for the 60 s). Same path, no new code.

### 1.3 CPU of quirc on the ARM926, and the frame rate

quirc's pipeline (design, from the upstream README *(memory)* and its source): 1) adaptive threshold into a `uint8` pixel
array, one pass; 2) connected-component labelling of dark/light regions (flood fill with a stack), 3) finder-pattern search
(1:1:3:1:1 ratios on region pairs), 4) per-code perspective fit (a few `float` operations per code, not per pixel), 5) grid
sampling and Reed-Solomon decode (GF(256) tables), only for the codes found. Steps 1-2 are linear in the pixel count and are
the whole cost on a frame **without** a QR; steps 3-5 cost tens of ms and only run when finder patterns are present.

- Upstream figure: "about 50 ms for a VGA frame on a modern x86 core". 640x360 is 75 % of VGA.
- Scaling x86 (3-4 GHz, wide out-of-order core, hardware FPU) to an ARM926EJ-S at 480 MHz (in-order, 5-stage, no FPU: the
  few float operations of step 4 are soft-float calls, about 100 cycles each, a few hundred per code: negligible): a factor of
  **15-25**, i.e. 0.5-1.0 s per frame, memory-bound on the 16-bit data cache of 16 KB (the labelling touches a 230 KB image;
  expect more cache misses than on x86). **This is an estimate**: the real number comes from the first camera round
  (section 6, step 5). A compile with `-O2 -mcpu=arm926ej-s` and a `qemu-arm` run in CI gives instruction counts, not time.
- Rate: a person holding a phone in front of the lens is still for seconds; 1 frame/s over a 60 s window gives 60 tries, and
  even 0.5 frame/s works. The loop is `decode; sleep 1` so that the CPU duty is 50-100 % of one core during the window and 0
  after. The encoders run at the same time (H.264/H.265 at 15 fps use the hardware encoder; the CPU is used by the RTSP
  packetiser and the motion code); `nice -n 19` keeps the decoder behind them. During a first-boot setup nobody is streaming.
- Quality trade-offs that matter more than speed: **the sub picture is 640x360**. A phone QR for a short SSID/password (about
  60-80 bytes, version 3-4, 29-33 modules) shown at full phone-screen width has modules of about 3-5 px at 40 cm: fine. A
  long WPA2 passphrase (63 characters) plus a 32-character SSID gives version 5-6 (37-41 modules): about 2-3 px per module,
  at the limit. The user guide must say "fill the phone screen, brightness up, 20-40 cm". If the first round shows that too
  many real phones fail, the fallback is to dump the **main** luma (1920x1080, the strip already there at `vb[b.index]`)
  downscaled by 2 (960x540: 4x the work, 2-4 s per frame): switchable with `QR_SOURCE=main`. Not planned for the first version.
- Glare, moiré, night: at night the IR LEDs wash out a phone screen (a screen is not an IR reflector but the lens is
  IR-sensitive and the day/night service may switch to B/W); the window should ask `nightmode.sh` nothing and just work with
  what it gets (a note in the user guide: use a lit room).

## 2. The gate

### 2.1 "Unconfigured" and "offline" today

| State | Where it is known | Use |
|---|---|---|
| First start, no password set | `v3/autorun-linux66.sh:154-156`: `/tmp/.first_boot` unless `/mnt/config/.wizard3_done` or `/mnt/config/.password_set`; read by `www/cgi-bin/wizard.cgi:12,135` | "unconfigured": the wizard is shown. **Not** the same as "no Wi-Fi": a camera upgraded from an older install has Wi-Fi but no wizard flag until the wizard has run |
| No Wi-Fi configuration | `/mnt/config/wpa_supplicant.conf` missing or with no `ssid=` (`wifi-apply:9` exits 1 on that) | "no network known": the real condition for QR provisioning |
| Wi-Fi down | `wifi-rescue.sh wr_link_ok` (`:107-112`): carrier and gateway ping; the watcher (`wr_run`, `:283`) counts bad seconds and opens the AP after `WIFI_RESCUE_AFTER_MIN` (10 min), `since` in `/tmp/wifi-rescue/since` | "offline for some time" |
| Rescue AP up | `wifi-rescue.sh status` prints `ap=1` (`:322-326`); `/tmp/wifi-rescue/hostapd.pid`, `manual_until` | the AP holds `wlan0` on this kernel (one interface, `:12-14`) |

Gate rule proposed (all conditions are evaluated by `tc100-qrscan`'s launcher, `scripts/qr-wifi.sh`, once, at start):

1. **Boot window**: at boot, after the network step, **if no `ssid=` exists in `/mnt/config/wpa_supplicant.conf` (and none in
   `anyka_cfg.ini`/`wifi.txt` was applied)** open a 60 s window right away (repeat once after 5 min and 30 min: a
   camera someone unboxes and powers on when the phone is not at hand). Beep pattern on start so that the user knows
   it is listening. **Never** at a boot where a network is configured, even if it is unreachable that day (the router is
   down: the camera must not become a QR listener).
2. **Button window**: the deliberate press, section 2.2, 60 s.
3. Never while `/tmp/update66.running` exists (same guard as the button, `button-watch.sh:46-54`), never in safe mode
   (`SAFE=1` of `v3/autorun-linux66.sh:611`).
4. Master switch `QR_WIFI=1` in `boot.conf` (default **1**: with the gate above, the window is closed in normal operation;
   `0` removes both windows; the helper binary is not started, the loader never even runs). Single source: `boot.conf`
   only (AGENTS.md rule 3).

"Offline for 10 minutes" (the rescue AP's own trigger) is **not** a QR trigger: a router outage must not open a listener.
The QR path only opens on a camera with no network configured, or on a person's action.

### 2.2 The reset button today, and the conflict

`scripts/button-watch.sh:5-12` and `src/supervisord/supervisord.c:871-904` (`SUPERVISOR_IMPL=c`, default path; the shell
loop is the fallback; both must be kept identical) act **on release**: 3-7 s opens the rescue AP
(`wifi-rescue.sh start-ap "reset button"`), 8-19 s reboots, 20 s or more restores/reboots. `B_RESCUE` is 3 s
(`button-watch.sh:34`, `RESCUE_SECONDS`). Pressing at boot is U-Boot's SD recovery, unrelated. There is **no free duration**:
0-3 s is "nothing" (an accidental touch), and 3-7 / 8-19 / 20+ are taken. So the roadmap's "3 s press opens a 60 s QR window"
**conflicts** with "3 s press opens the rescue AP", unless they are made one gesture.

Options:

| Option | Behaviour | Comment |
|---|---|---|
| **A (recommended)**: same press, both | `start-ap` is unchanged; `wifi-rescue.sh start-ap` additionally calls `qr-wifi.sh open 60`. The AP and the scan window open together; the user chooses: join the AP and use the web page, or show a QR | no new gesture to learn; the AP gets the ring of the LED/beep that the QR needs anyway; the QR path replaces the AP when it succeeds (`wifi-apply` already stops the AP, `:13-19`) |
| B: double press (two 1 s presses within 2 s) | a gesture that the poll loop (1 sample/s) cannot see: the supervisord job samples once a second | would need a faster poll (100 ms, a new CPU cost for every camera all the time) |
| C: window at 1-2 s | accidental touches | no |

Under A, `wifi-rescue.sh` is the only place that changes in the button path: `button-watch.sh` and `supervisord.c` stay as
they are (the supervisord test mode `-r` and `tests/test_supervisord.py` do not move). This is the least risky change.
Under A the QR window **also** needs `WIFI_RESCUE=1` for the button route (the existing rule: "the button only works with the
feature on", `wifi-rescue.sh:316-317`); `QR_WIFI=1` is separate for the boot route. Say so in the Settings text.

Rescue AP running at the same time as a scan: harmless for the camera (the AP only needs `wlan0`, the scan needs the sensor),
the person is in front of the camera. After a success `wifi-apply` ends the AP.

### 2.3 Feedback that exists

- **Speaker**: `scripts/speaker-play.sh FILE [VOLUME]` plays raw 8 kHz mono S16 PCM (`:2-9`); sounds in `sounds/`
  (`startup.pcm`, `siren.pcm`, `test-1k-*.pcm`, listing above); the boot sound is started from `v3/autorun-linux66.sh:611`;
  `scripts/generate_sounds.py` makes them. New: three tiny PCM files (about 1-3 KB each, 0.2-0.4 s at 8 kHz: "listening"
  one beep, "code read" two beeps, "failed" a low long beep), generated by the same script. Lock file `LOCK=/tmp/speaker-play.lock`
  serialises plays. **Cost: about 6 KB of flash** (maybe stored as A-law like `pcm2alaw.py`, 3 KB).
- **LED**: `led on|off NODE` in `scripts/common_functions.sh:290-311` writes `/sys/class/leds/NODE/brightness`; the node names
  of the camera are in the existing callers (`scripts/*.sh`); blinking is done by a loop in shell. The LED is a visible
  second channel for a person standing at arm's length behind the phone (the speaker may be muted): fast blink = listening,
  3 s steady = read, 3 blinks = failed. Check the node name in the first camera round (the `led` helper falls back to the
  name without `_led`).
- No existing "beep" helper separate from `speaker-play.sh`: use it with `&` as `mqtt-bridge.sh:2296` does.

## 3. Applying the credentials safely

### 3.1 The existing apply path

`scripts/action.d/network.sh:320-364` (`wifi_set_config`, web UI):

1. refuses `"` and `\` in SSID or password (`:332-335`: "refused, not stripped");
2. SSID 1-32 and PSK at least 8 characters (`:336-342`, cut to 32 / 63 characters);
3. writes `SSID=` / `PASSWORD=` into a private temp `wifi.txt` (umask 077) and calls `wifi-txt.sh apply` (`:347-357`), which
   writes the new network as `priority=2` and keeps **one** older block per SSID as `priority=1` (`wifi-txt.sh:56-105`), so a
   typo does not take the camera off its old network; the temp is `rm -rf`ed;
4. runs `v3/linux66-sd/wifi-apply 2` detached (`:358-359`): copy of the settings with the country line, stop the rescue AP
   (`wifi-apply:13-19`), `wpa_cli reconfigure` or restart of `wpa_supplicant`, sleep 8, new DHCP lease (`net-apply`).

The same `wifi-txt.sh apply` is what the boot uses for a `wifi.txt` on the SD card. **The QR path must reuse
`wifi-txt.sh apply` and `wifi-apply`, not a second writer.**

### 3.2 The WIFI: grammar

The de-facto standard (ZXing "Wi-Fi Network config", used by the iOS and Android camera/QR sharing):

    WIFI:T:<WPA|WPA2|WPA3|WEP|nopass>;S:<ssid>;P:<password>;H:<true|false>;;

with `\` as the escape for `\`, `;`, `,`, `:` and `"` in the field values. Also seen: `T:WPA2-EAP`
(with `E:`/`I:` fields: not supported), no `T`, no `P` for open networks, fields in any order, an SSID that is all hex
digits written between double quotes (`S:"1234"`) so that it is not read as hex, `H:` missing. Some Android versions also emit
`R:` (public key) in newer Easy Connect variants: ignored.

Parser requirements (in C inside `tc100-qrscan`, **not** in shell: a shell parser of a hostile string is a command-injection
trap):

- Must start with `WIFI:` (case-insensitive prefix); total payload at most 200 bytes; otherwise rejected.
- Split on unescaped `;`; a field is `K:value`; unescape `\x` for any `x`; a trailing lone `\` rejects the code.
- Keep only `T`, `S`, `P`, `H`; ignore the others; reject if `S` is missing or empty, or longer than 32 bytes after unescape.
- Quoted SSID (`S:"..."`): strip the quotes.
- The output to the shell is **not a command line**: the decoder writes a mode-0600 file in `/tmp/qr-scan/wifi.txt` in the
  format `wifi-txt.sh` reads (`SSID=...` / `PASSWORD=...`, then `HIDDEN=1` if needed) and exits with a status; no value is
  ever put in an argv, an environment variable, or `logger`.
- **Characters**: a double quote or backslash in the (unescaped) SSID or password is **refused**, with the same message as
  the web page (`wifi-txt.sh` and `wpa_supplicant.conf` cannot hold them: the existing limitation, `network.sh:332-335`; relaxing it
  needs a hex SSID/`psk` writer: noted as a follow-up, not in the first version). A newline or a NUL in a field is refused.
  Non-ASCII UTF-8 is accepted as bytes (the SSID is bytes in 802.11; wpa_supplicant takes a quoted UTF-8 string; the length
  check is in bytes).

Type handling:

| `T:` | Handling |
|---|---|
| `WPA`, `WPA2` | PSK, password 8-63 characters, written as `key_mgmt=WPA-PSK` (what `wifi-txt.sh` does) |
| `WPA3` (SAE) | **not supported by the first version**: `wifi-txt.sh` writes `key_mgmt=WPA-PSK` only. A WPA3-only network cannot be joined; a WPA2/3 mixed (transition) network accepts WPA-PSK. Whether the camera's `wpa_supplicant` has SAE is untested (see `docs/known-issues.md`; to check on the camera: `wpa_supplicant -v` and `wpa_cli`'s capabilities). Rejected with the "failed" beep and a line "WPA3 not supported", not silently downgraded. Phones label a transition network `WPA2`, so most homes work |
| `WEP`, `WEP-TKIP` | refused (the 8188FU/`rtl8xxxu` WEP path is not tested and WEP is not worth a code path) |
| `nopass` or empty `P` | **refused by default**: an open network lets anyone on the street observe the camera; allowed only with `QR_ALLOW_OPEN=1` (default 0). `wifi-txt.sh` supports `key_mgmt=NONE` already |
| `H:true` | hidden SSID: `wifi-txt.sh` already writes `scan_ssid=1` for every network (`:60`), so nothing changes; the flag is parsed and ignored |
| 5 GHz-only network | the rtl8188fu is 2.4 GHz only: the join fails at the timeout and the rollback runs. The user guide says so |

### 3.3 Validate, then try, then keep or roll back

The existing apply has **no rollback**: `wifi-txt.sh` keeps the old network as priority 1, so wpa_supplicant falls back to it
on its own; but if there is **no** old network (the unconfigured camera, the main use of the QR), a wrong password leaves
the camera with a dead entry, and the rescue AP only opens after 10 minutes (`WIFI_RESCUE_AFTER_MIN`). `wifi-try.sh` is only
for module parameters (`:1-9`) and cannot be reused, but its design (state dir, timer, `confirm`/`revert`, gateway ping,
`:21-90`) is the model.

Proposed sequence (`scripts/qr-wifi.sh apply`, run by the decoder on success, detached):

1. **Backup**: copy `/mnt/config/wpa_supplicant.conf` to `/tmp/qr-scan/prev.conf` (mode 0600) and note whether it existed.
2. **Apply** through `wifi-txt.sh apply` into `/mnt/config/wpa_supplicant.conf` (the QR network has `priority=2`; any old
   network stays at 1: a wrong password for the new network leaves the old one working), then `wifi-apply 2`.
   `wifi-apply` ends the rescue AP.
3. **Wait up to `QR_WIFI_TRY_S` (default 60 s)** for `wr_link_ok` (association + gateway ping + a DHCP lease): poll every 3 s.
4. **Success**: two beeps, steady LED 3 s, `logger` line `QR Wi-Fi applied, SSID "<ssid>"` (the SSID is not a secret; **the
   password is never logged**), delete `/tmp/qr-scan`, close the window, remove `/tmp/qr_scan`.
5. **Failure** (no link at the timeout): restore `prev.conf` over `/mnt/config/wpa_supplicant.conf` (or remove the QR block if
   there was no previous file, and **keep the file absent**, so that the boot window of 2.1 can open again), run
   `wifi-apply 0`, long low beep, LED 3 blinks, log `QR Wi-Fi failed (no link in 60 s), previous settings restored`. Then the
   window continues to its original 60 s end if time is left, so that a second attempt after fixing the password is
   possible without another press.
6. The write goes through the existing settings writer path of `AGENTS.md` ("Wi-Fi config writes", `cfg-lock.sh`; the files
   under `/mnt/config` are persisted to `cfga`/`cfgb` by the existing mechanism; the writer takes the config lock):
   `wifi-txt.sh apply` already is that path as called from `network.sh`; use it **exactly** as `network.sh` does and do not
   add a flash write of its own. A power cut during the 60 s keeps the QR network (priority 2) and the old one (1): safe.

Everything is shell around `wifi-txt.sh` and `wifi-apply`, except the decoder; the rollback script is the new code
(about 80 lines).

### 3.4 Never logging the password

- The decoder prints only `ok`/`fail:<reason>` and the SSID; the payload string is `memset` after use; no `fprintf(stderr, payload)`.
- No `set -x`; the temp directory `/tmp/qr-scan` is mode 0700, files 0600, `rm -rf` on every exit path (`trap`), and it is on
  tmpfs (nothing written to flash except the final `wpa_supplicant.conf`, mode 0600 as today, `wifi-txt.sh:106`).
- The luma file contains the picture of the QR (the password in pixels): `/tmp/qr-luma.y` is mode 0600, deleted after each
  decode and at the window's end; `tc100_rtsp` never keeps it; the `dump_sub` file `/tmp/sub.nv12` is unrelated and is not
  written by this path.
- The luma is **not** sent to the stream or to `stream.jpg` differently from today: the sub picture is the same one
  that the live view already shows, so nothing new leaks there; but `stream.jpg` would show the QR to a viewer who is
  watching: another reason for a short window and for the audio/LED feedback (the person knows it is on).
- A screenshot of the QR is the password: the user guide must say "delete the QR image afterwards" (a phone-side matter).

## 4. Security

Threat: someone shows a QR to the lens and makes the camera join **their** network (so as to intercept the video, or to cut
the owner's Wi-Fi), or to probe the decoder with a hostile code.

- **When it is open**: (a) an unconfigured camera (no `ssid=` anywhere), for 60 s at boot, repeated twice; (b) after the reset
  button is held 3-7 s, for 60 s. In (a) the camera has no owner network and no password set yet: whoever is first to
  configure it owns it, the same as the first-boot wizard (`wizard.cgi`) today, which is open on the LAN to anyone who
  reaches it. In (b) the attacker must be next to the camera and press its button: **physical access, which already allows
  the 20 s press to reboot/restore, the SD recovery and the 8 s reboot, and reaching the rescue AP whose password is the
  fixed, documented `tc100rescue` (`wifi-rescue.sh:26,75`, owner's decision 2026-11-03)**. The QR window is no weaker than the
  rescue AP the same press opens. **Acceptable.**
- An attacker with a view of the lens through a window cannot press the button; in case (a) they could, but only on a
  camera that is unconfigured and has been powered up in front of the window: the same attacker could connect to its rescue
  AP after 10 minutes. The boot windows are therefore limited to 3 repeats and not repeated forever.
- **A network joined by QR does not change the camera's password or its settings**: it only gives it a route to the
  Internet/LAN; the web password (`.password_set`, `http_password`) is unchanged, so an attacker's network still cannot
  log in. Under (a) the first-boot wizard remains the place where the password is chosen; the guide should tell the owner to
  complete it right after the camera has joined. Under (b), the owner pressing the button has a Wi-Fi configured: the new
  network has priority 2 and the old one stays as a fallback; the attacker's network wins (priority) until the owner fixes it.
  To mitigate: when a network with a **different** SSID replaces a working one, add a MQTT/notify event
  (`notify.sh`/`event-logger.sh`: "Wi-Fi changed by QR code") so the owner is told on the old network if it is still up.
- **Why never in normal operation**: a camera that watches a QR all day lets anyone who can reach the lens (a window, a
  screen shown in a video call that the camera sees, a poster) re-route it, with no button; it also burns a CPU core.
  Hence: no window unless one of the two events of 2.1; no persistent listening; the `tc100_rtsp` dump is off unless the
  flag file exists; the flag file is created only by `qr-wifi.sh` and removed on exit and at boot (`/tmp` is RAM).
- **Hostile code robustness**: quirc is built for untrusted images (fuzzed upstream: OSS-Fuzz *(memory)*; it has had a few
  fixed overflows in its history, e.g. in the data-stream decode) and the payload we use is capped at 200 bytes. The decoder
  runs as a separate process, as the `PRIVDROP` user if the `nobody` set-up of 3.2.x allows reading `/tmp/qr-luma.y` (it
  needs write access to `/tmp/qr-scan` only; the apply step, which writes config, runs from the root helper script, not from
  the decoder): a decoder bug then gives no write to the settings. A host libFuzzer harness (as `[fuzz-fetch]` did for
  `tc100-fetch`) on `payload -> wifi.txt` is in the plan (step 3).
- No credentials in the repo: tests use a made-up SSID and password (`qr-test-net`, `not-a-real-secret-123`).

## 5. Flash and RAM cost

| Item | Cost | Basis |
|---|---|---|
| quirc library (`lib/quirc.c`, `decode.c`, `identify.c`, `version_db.c`; about 2 500 lines of C) | **about 15-20 KB** of ARM code at `-Os`, `version_db.c` (the 40 QR versions' tables) being the largest data part | *(memory; to measure: `size` of the four objects)*. The roadmap's "20-25 KB in `stack.sqfs`" is for the whole binary after squashfs compression, which is plausible |
| `tc100-qrscan` (our glue: read luma, call quirc, parser, write `wifi.txt`) | about 3-5 KB | static, musl, like the other free programs |
| `scripts/qr-wifi.sh` + 3 PCM beeps | about 3 KB + 3-6 KB | shell (compresses well) + sounds |
| Total | **about 25-35 KB** in `stack.sqfs` | within the roadmap figure; the flash budget (`scripts/flash_budget.py`, F2-F4 image savings) must show it, as every entry in the repo |
| RAM, idle | **0** | no process, no flag file, `tc100_rtsp` checks `access("/tmp/qr_scan")` which it already does for other flags every 0.25 s (about 1 extra `access()` per 0.25 s) |
| RAM, window | quirc image 230 KB + `pixels`/region arrays (`quirc_pixel_t`, 8-bit in the default build; the region table is up to 254 regions) about 0.2 MB + 230 KB luma tmpfs + the process itself about 0.3 MB: **about 0.8 MB for at most 60 s** | against `MemAvailable` about 17 MB with a client streaming |

quirc upstream *(from the repository page read for this study)*: repository `github.com/dlbeer/quirc` (Daniel Beer), license
**ISC** ("ISC-licensed, with almost no restrictions regarding use and/or modification"), 183 commits on `master`, no release
tags on the page; the packaged "1.2" (2023) *(memory)* and the repository head must be compared at implementation time and
**pinned by commit hash and SHA-256** in the build (as `.github/ci-pins.sh` pins the kernel and Buildroot pins its
packages). README: about 50 ms for a VGA frame on a modern x86 core and "one byte per image pixel, plus a few kB per
decoder object". The ISC license goes in the notices file and the SBOM (`scripts/sbom.py`, `docs/` licence list), like the
other third-party code. The upstream README's `demo/` and `tests/` are not built.

Alternatives considered: `zbar` (LGPL, C, 10x larger, needs a video layer), ZXing-cpp (C++, large), a hand-written decoder
(no), `quirc` rewritten as `freeqr` (no: ISC code is already free and small).

## 6. Design and steps

```
tc100_rtsp (unchanged otherwise)
   |  flag /tmp/qr_scan present -> once a second, before post_overlay: write the 640x360 luma to /tmp/qr-luma.y (rename)
   v
tc100-qrscan  (new, static musl, quirc + 200-line glue, started by qr-wifi.sh, nice 19, PRIVDROP user)
   |  decode -> parse WIFI: -> /tmp/qr-scan/wifi.txt (0600), exit 0 / 3 (not a WIFI code) / 4 (refused: WPA3, open, WEP, chars)
   v
scripts/qr-wifi.sh   (new)   open [secs] | close | apply | status
   |  gate (2.1), flag file, beeps and LED, apply with rollback (3.3), timer, close
   v
wifi-txt.sh apply + v3/linux66-sd/wifi-apply   (existing)
```

Steps:

1. **`src/qrscan/` + vendored quirc (pinned)**: `Makefile` target, CI built like `src/mdnsd`; link static musl. Glue:
   `qrscan_loop()` (read luma, `quirc_begin/end`, loop codes, `quirc_decode`, `wifi_parse(payload, &out)`),
   `wifi_parse()` in its own file with no quirc dependency (so the host tests and the fuzzer link it alone). 1.5 days.
2. **`tc100_rtsp` dump**: `d_qr` term in `sub_made` (`:5226`), the `access("/tmp/qr_scan")` in the 0.25 s check (`:5207-5216`), the
   luma write (`wfile`-style, mode 0600, once a second) just after `post_sub` and before `post_overlay` (`:5240-5249`), under
   `#ifndef` of nothing: a small change in the capture loop, so it goes to the heavy implementer and a **reviewer** (the
   capture loop is "concurrent or memory-critical streaming code"). 0.5 day.
3. **Parser tests** (host, in `tests/`): table of `WIFI:` strings (escapes, quoted SSID, hidden, order of fields, missing `P`,
   WPA3, WEP, over-long fields, a lone trailing `\`, embedded `\n`, 10 000-byte input) + a libFuzzer harness `payload -> parse`
   run for a few minutes in local CI (the `[fuzz-fetch]` pattern). 0.5 day.
4. **Decoder tests with recorded frames**: generate QR images on the build host with `qrencode` (or the Python `qrcode` module
   already used? check `tests/requirements`) for a **made-up** SSID/password (several versions 2-6, several error-correction levels, one with
   an escaped `;`), render them into 640x360 grey images at module sizes 2, 3, 4, 6 px with a perspective warp, noise and a
   gradient (a simple Python/PIL script, the images are committed as small PGM/PNG fixtures: 230 KB each is too much, so
   commit the generator and 5-6 PNG fixtures of about 3-10 KB); a host test runs `tc100-qrscan -f file.pgm` and checks the
   output file. Real frames from the camera (step 6) added as fixtures after the owner's agreement (the frame will show a
   test network only). 0.5 day.
5. **`scripts/qr-wifi.sh` + sounds + LED + boot hook + `boot.conf.dist` keys + rescue hook** (`wifi-rescue.sh start-ap` calls
   `qr-wifi.sh open`; `v3/autorun-linux66.sh` calls it after the network step when there is no network): the apply and rollback
   state machine with the timer. Shell tests in the style of `tests/test_wifi_rescue_f2.py` / `tests/test_wifi_try.py`: with
   `WR_*`/`QR_*` environment hooks for the paths, a fake `wr_link_ok`, check the rollback restores the previous file
   byte for byte, that the password never appears in the log, in `ps`-visible argv, or on `logger`. 1 day.
6. **Camera round** (test-queue entry, section 7): measures the real per-frame time, tests phones. 0.5-1 day.
7. **Docs**: `docs/linux-port/test-queue.md`, a short user guide section (EN/FR as the other guides), `docs/known-issues.md`
   lines (5 GHz, WPA3, glare), SBOM/licence, `flash_budget`. 0.5 day.

**Total about 4.5-5 days** plus the camera round; no kernel, U-Boot, partition or update-path change. Branch `DEV`.

## 7. Test-queue entry (draft)

- **What**: QR Wi-Fi provisioning. Branch `DEV`, SD card first (nothing written to flash by this change itself; the package goes into `stack.sqfs`
  at the next owner-approved partition write).
- **Switch off**: `QR_WIFI=0` in `/mnt/config/boot.conf` (no window at boot); the button route also needs `WIFI_RESCUE=1`
  (`0` = no rescue AP and no QR on the button).
- **Tests** (owner near the camera, phone with a **test** network or the owner's guest network; the password is typed by the owner and never put in chat):
  1. Unconfigured boot (move `/mnt/config/wpa_supplicant.conf` aside): the "listening" beep, LED blink; show an iPhone QR
     and an Android QR: beeps, link, `ip addr` on `wlan0`, the SSID in `logread` and **no password** (`grep` the whole log
     and `ps` for the secret).
  2. Same with a wrong password: failure beeps, the previous file back **byte for byte**, rescue AP and web wizard still reachable.
  3. Press held 3-7 s with a working Wi-Fi: AP up **and** QR window up; show a QR of the working network and of another
     network; the AP ends on success; with the window ending without a QR, nothing changes.
  4. Normal boot with Wi-Fi configured: `ls /tmp/qr_scan /tmp/qr-luma.y` absent, `pidof tc100-qrscan` empty, `tc100_rtsp`
     CPU as before (idle test), `MemAvailable` unchanged.
  5. During a window: RTSP + 1080p H.265 at 15 fps keeps its frame rate; measure the per-frame decode time (`time`), CPU
     of `tc100_rtsp` with and without the window, over 60 s; note module size in px at which phones fail.
  6. WPA3-only, WEP, open, hidden SSID, SSID with `;`, a 63-character password: the refusals and the accepts of section 3.2.
- **Pass**: the QR network joined in under 60 s in at least 9 of 10 tries with phones in a lit room at 20-40 cm; rollback
  restores the previous settings in all failure cases; no secret in any log; streaming not slower than 1 frame in 100 during a window;
  no process or file when idle; the button's 8 s reboot and 20 s restore still work (no regression of `button-watch`).

## 8. Risks and owner decisions

| Risk | Mitigation |
|---|---|
| 640x360 is too little for a long password code | module size guide (section 1.3); `QR_SOURCE=main` fallback; measure in step 6 |
| Decode 1 s per frame feels slow | 60 tries per window; LED feedback; first frame may decode within 1 s of presentation |
| The rtsp capture loop change breaks streaming | tiny, flag-guarded, reviewed (`reviewer`), tested with the window on and off |
| Hostile QR crashes the decoder | separate process, PRIVDROP user, 200-byte cap, fuzzed parser; quirc fuzzed upstream |
| Rollback fails and leaves the camera off the network | the old network stays at priority 1; the rescue AP opens after 10 min as today; the boot window re-opens when no `ssid=` remains |
| The QR path reaches a camera that already has an owner | gate 2.1: not at a boot with a configured network; only by the button |
| Rescue AP and QR on one press confuse a user | one sentence in the guide: "hold 3 s, the camera beeps, show the QR or join `TC100-xxxx`" |
| Password in a screenshot or in `stream.jpg` seen by a viewer | short window, feedback on, guide text |
| A WPA3-only router | refused with a clear log line; transition mode works |

Owner decisions needed:

1. **Build it?** (recommended yes; 4.5-5 days; milestone 2 of the roadmap.)
2. **One gesture for the AP and the QR window** (option A, recommended) or a distinct one (needs a faster poll).
3. **Boot window default**: on for an unconfigured camera (`QR_WIFI=1`, recommended) or only by the button.
4. **Open networks** (`nopass`): refused by default (recommended), `QR_ALLOW_OPEN` off.
5. **WPA3/SAE** in the first version: no (recommended), after a check that the camera's `wpa_supplicant` has SAE.
6. **Quote/backslash in passwords**: keep the web page's rule (refuse) for now, or fund a hex-`psk` writer for all three paths.
7. **Notification when a QR replaces a working network**: yes (recommended, event + MQTT/ntfy if configured).
8. **Real frames as test fixtures**: allowed only with a throw-away network, owner's agreement.
