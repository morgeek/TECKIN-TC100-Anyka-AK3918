# `[r3-study]`: video-clip notifications, SD failover, one-click signed OTA (roadmap 3.5.0, item R3), study

Study of 2026-12-07 on branch `r3-study` (from `DEV`). Nothing here changes code: it is the evidence and the plan for three
sub-items of R3 in [../a-faire-implementeur.md](../a-faire-implementeur.md) ("Feuille de route 3.5.0", lines 31-34) and
milestone 2 of [../lts-maintenance.md](../lts-maintenance.md) section 3. None of them touches the kernel, U-Boot or the flash
layout. Line numbers are those of `DEV` at the start of the study.

**Short answers**

| Item | State | Effort | Do |
|---|---|---|---|
| (a) clips in notifications | nothing sends a video today; every part needed exists (GOP cache, MP4 muxer, notify channels) | 4-5 days + camera round | build, sub stream (H.264 640x360) by default |
| (b) SD failover | **essentially done** (`REC_WHEN=offline`, default); "sync" is the only missing piece, and only for a NAS/WebDAV | 0.5 day for the status entity, 1.5 days for an optional upload | close the item as done; offer the small remainder |
| (c) one-click OTA | check exists, install path exists, download does not; the TLS and redirect parts already work | 3 days + camera round | build after R2 step 4, signature check unchanged |

Recommended order: **(b) remainder, then (c), then (a)**. Reason in section 5.

## 1. (a) Rich video clips (3-5 s MP4 to Telegram / ntfy / Home Assistant)

### 1.1 What exists

| Piece | Where | What it gives |
|---|---|---|
| Frame queue = pre-roll | `src/tc100rtsp/rec.c:86-257` (`q_push`, `q_trim`, `rec_frame` `:189`), size `REC_RING_KB` (default 1024, 128-8192: `tc100_rtsp.c:3698`, `rec.c:951`) | copies of the frames of **one** stream (`REC_STREAM`, `rec_sub`, `tc100_rtsp.c:3704`), trimmed by whole GOPs, **only while the recorder mode is not `off`** (`rec_active()`, `rec.c:181`) |
| MP4 writer | `rec.c:482-700` (moov with avcC/hvcC, one `moof`+`mdat` per second, `FRAG_US` `:73`, `FRAG_MAX_BYTES` 384 KB `:75`), `src/tc100rtsp/mp4box.c`; AAC-LC audio track (`aacenc.c`) | fragmented MP4 that stays valid when cut: the same bytes the Recordings page plays |
| Live MP4 | `src/tc100rtsp/livemp4.c:1-379` | an init segment + `moof` per frame into a FIFO; same muxer, no decoding. Proves the muxer works from the SPS/PPS of the first keyframe seen |
| GOP cache | `tc100_rtsp.c:87-89` (`CACHE_MAX` 1536 KB, `CACHE_MAX_SUB` 384 KB, `CACHE_FRAMES` 128), `cache_add` `:2007` | the last IDR and the frames after it, per stream, **always on** (a late RTSP joiner starts on it) |
| GOP / rate defaults | `tc100_rtsp.c:4462`: `-b 2000` kbit/s, `-f 15`, sub `-B 400` kbit/s; `pa->gop = fps * 2` (`:4757`, `-g` overrides); smart mode (`RTSP_SMART`, long GOP on a still scene, `freeenc.h:235`) is opt-in and needs VBR | an IDR every **2 s** by default: a clip can start at most 2 s before the event, never earlier, unless the ring holds more |
| Notify channels | `scripts/notify.sh`: ntfy (`-T` file, `:117-131`), Telegram through `bin/telegram p` (`sendPhoto`, **`-F`**), webhook multipart built by hand (`:156-173`), `NOTIFY_UPLOAD_URL` PUT (`:150-155`), cooldown (`:75-85`), burst of stills (`:187-205`) | all pictures; `telegram` has `sendFile` (`sendDocument`) but `notify.sh` never calls it |
| Events | `scripts/motion-event.sh:110-132` already writes a `clip_path` field (empty) into the event log and the MQTT JSON | the slot for a clip exists; HA can take a `clip` URL attribute |
| MQTT image | `mqtt-bridge.sh` `snapshot-event` (JPEG bytes on `snapshot/image`) | HA camera entity shows pictures; MQTT is not meant for a video of 1 MB (retained message, broker limits) |

### 1.2 Producing a 3-5 s MP4 without re-encoding

The camera already encodes both streams all the time (H.264 sub 640x360 by default; main H.264 or H.265). A clip is a cut of
frames that are already encoded:

- **Pre-roll** comes from the GOP cache of the stream (the last IDR and its P frames: 0 to 2 s at the default GOP) or from the
  recorder ring when a recording mode is on. The cache needs no setting and no extra RAM; a longer pre-roll needs a bigger
  GOP (no) or a ring (`REC_RING_KB`, the recorder must then be on, which also writes the card: not wanted for clips alone).
- **Post-roll** is live: keep copying frames of the stream for `CLIP_SECONDS` minus the pre-roll (3 s by default).
- A clip always starts at an IDR (the muxer already waits for one: `W.waiting_key`, `rec.c:769`). `want_idr()`
  (`tc100_rtsp.c:1915`) makes the encoder code one when the event fires, so the clip starts at the event minus the cache.
- Audio is optional: the sub-stream clip carries the AAC track the recorder already produces when `REC_AUDIO=1` is wanted
  (Telegram and ntfy play AAC-LC in MP4); first version video only.

Size (default rates, 4 s): sub 400 kbit/s = **0.2 MB**; main 2000 kbit/s = **1.0 MB** (an IDR is several times a P frame, so
count 1.3 MB); main at 1080p H.265 would be smaller but **Telegram and most phones do not play H.265 inline**. So the clip
comes from the **H.264 sub stream by default** (`CLIP_STREAM=sub`); `main` is opt-in and only when the main stream is H.264.
If the sub stream is off (`-s 0`) or H.265 (`-C`), the clip falls back to the still picture, with a log line.

### 1.3 Where it is written

A clip is small: write it to **RAM** (`/tmp/clips/`), never to the card for notification purposes (a card is optional, and
the point is to survive a camera torn down, as for item 34 of the implementer list). Budget (`MemAvailable` about 17 MB while one
client streams, `internals.md:298`): one sub clip 0.2 MB, the multipart body for Telegram doubles it (the shell builds the body
in a file because `tc100-fetch` has no `-F`, as `notify.sh:156-173` does for the webhook): **about 0.5 MB peak**. A main-stream
clip peaks at about 3 MB; the feature must refuse it when `MemAvailable` is below 8 MB and keep only the last clip
(`/tmp/clips/last.mp4`, replaced, deleted after the send). Never queue more than one send: the cooldown (15 s) and a lock file
do that.

CPU: a copy of frames into a buffer (the recorder ring does the same today, `rec_frame`), a muxer run of a few ms, then the
upload. TLS at 480 MHz with AES-GCM in software: the handshake dominates (about a second), 0.2-1.3 MB is under 2 s. The upload
runs in a background process of `notify.sh` as the pictures do; the capture loop is not touched.

### 1.4 How it is sent

| Channel | Method | Limit (checked from the services' documentation; re-check at the camera test) | Note |
|---|---|---|---|
| Telegram | Bot API `sendVideo` (multipart, `video`, `supports_streaming=true`, `width`, `height`, `duration`) or `sendDocument` | 50 MB upload through the cloud Bot API; H.264/AAC MP4 plays inline | `bin/telegram` uses `-F`: **it hands over to the real curl** (`tc100_fetch.c:10`), which R2 step 4 of [mbedtls4.md](mbedtls4.md) removes. Pictures and clips must both be sent with a body built by the shell (the webhook code is the model) or `tc100-fetch` gets a minimal `-F file=@path` |
| ntfy | `PUT` the file to `<server>/<topic>` with `Filename: clip.mp4`, `X-Message`, `Title` (`-T`, already how the picture goes) | ntfy.sh: attachment up to 15 MB, a daily per-visitor volume cap, kept 3 h (self-hosted: configurable); the Android/iOS app previews video | works with `tc100-fetch -T` today, no new option |
| Home Assistant | (1) the webhook multipart gets a `clip` part (`WEBHOOK_ATTACH_CLIP=1`), as `WEBHOOK_ATTACH_IMAGE` does for the picture; (2) the `clip` field of the event JSON gets a URL to `snapshot.cgi`-style `clip.cgi` (token, LAN only) | HA pulls the file when it needs it; no push of a video over MQTT | the HA blueprint `docs/ha/tc100-ai-vision.yaml` can use the URL for a notification with a video |
| WebDAV | `NOTIFY_UPLOAD_URL` PUT, `<host>_<date>_<event>.mp4` | the server's | the roadmap line "WebDAV: clips in addition to photos" is this case, same code |

The picture still goes first, immediately (it is what the owner reads on the lock screen); the clip is a **second message**
about 4-5 s later (the clip must finish). `NOTIFY_CLIP_EVENTS="motion"` (not `tamper`, which needs the picture at once; sound
events as an option) and the existing cooldown apply, plus its own minimum interval (`NOTIFY_CLIP_MIN_S`, 60), because a clip
is 5-10 times the traffic of a picture on a Wi-Fi link of this class.

### 1.5 Design and steps

1. `tc100_rtsp`: a `clip` module next to `livemp4.c`, reusing `mp4box.c`. Request through a control file like `/tmp/rec_control`
   (`/tmp/clip_request` = event name and seconds); it collects the GOP cache of the chosen stream, then the live frames, then
   writes `/tmp/clips/<n>.mp4` atomically (temp name, rename) and `/tmp/clips/<n>.done`. No heap beyond the clip size, a hard
   cap `CLIP_MAX_KB` (2048), one clip at a time. Switch: `CLIP_ENABLE=0|1` in `notify.conf` (single source: `notify.conf`
   for the notification, `rtsp.env` untouched); the module is idle (no RAM, no CPU) when off.
2. `notify.sh`: after the existing sends, when `NOTIFY_CLIP=1` and the event is in `NOTIFY_CLIP_EVENTS`, ask for a clip, wait for the
   `.done` mark (at most `CLIP_SECONDS + 3` s, in the background), then `_ntfy_clip`, `_telegram_clip`, `_upload clip`,
   webhook part; delete the file. A failed clip request never delays or blocks the picture.
3. `bin/telegram`: a `v` command (video) with a shell-built multipart body; move `p` and `f` to the same helper so that nothing
   depends on `curl -F` (needed by R2 anyway).
4. Settings -> Notifications: a switch "Send a short video with the alert", seconds (3-5), stream, channels; `config-transaction.sh`
   validation, `parameter-catalog.json` entry, six-language strings.
5. `motion-event.sh`: fill `clip_path` when a clip exists.

Tests (host): the muxer on a GOP cache built by `test_rec.c`-style fixtures (starts at an IDR, `ffprobe` or a Python box
parser finds the right duration and sample count, valid when cut); a Python test of `notify.sh` with a fake `curl` (`NOTIFY_CURL`)
checking the `Filename`, the multipart framing, the cooldown and the no-block rule (as `tests/test_notify_burst.py`); a
`tc100_rtsp` host test with `TC100_RTP_TEST` frames (the test hook at `tc100_rtsp.c:4391`). Camera entry `CLIP-01` in
`test-queue.md`: motion in front of the camera, clip arrives on Telegram, ntfy and HA, plays on a phone; 20 clips in a row:
`MemAvailable` back to its start value, no RTSP drop, `tc100_rtsp` CPU not above the usual; Wi-Fi cut during the send: the picture
and the next alert still work.

Effort: 4-5 days (C module 2 days, shell and Telegram 1 day, UI and strings 1 day, tests 1 day) plus one camera round.
Risks: RAM on a camera running 2 RTSP clients and the recorder (mitigated by the 8 MB guard and the 2 MB cap); a clip of a stream
that changes SPS mid-clip (the live MP4 module already ends on an SPS change, `livemp4.c`); the extra Telegram/ntfy traffic
(rate limit above); H.265 main stream cannot be sent usefully.

## 2. (b) SD failover ("blackbox")

### 2.1 What exists: the item is essentially done

`REC_WHEN=offline` is the **default** recording mode (`tc100_rtsp.c:3689-3693`; `boot.conf` `REC_LOCAL=1`; `scripts/action.d/storage.sh:14-19`
sets it from the web UI):

- **Detection** (`tc100_rtsp.c:3721-3737`, `rec_watched()`): a client of the RTSP server that is playing, not on 127.0.0.1, with the
  peer address equal to `REC_CLIENT` (else the host of `FRIGATE_URL` in `frigate_live.conf`, else any client), **and whose data flows**:
  for a TCP client a send queue that has not moved for 3 s (`now - c->qprog >= 3`) counts as gone. This is what covers "Wi-Fi dropped"
  and "NVR crashed": a client lost on the network stays ESTABLISHED for minutes and is still treated as away after 3 s of no progress.
  `rec.c:867` starts recording `REC_OFFLINE_SEC` (5) after the stream stopped flowing, and the file begins with the frames still
  in the ring (pre-roll, `rec.c:19-20`); it ends `REC_POSTROLL_SEC` (30) after the recorder is back.
  (`CHANGELOG.md:1892` describes a `/proc/net/tcp` check; that is the 2.x wording. The 6.6 code watches its own client table, which
  also sees UDP clients; `scripts/common_functions.sh:529` and `web-guard.sh` use `/proc/net/tcp` only for "is a port listening".)
- **Storage**: fragmented MP4 on the card, one file per `REC_SEGMENT_SEC` (300), JPEG thumbnail, `.evt` markers, oldest deleted to keep
  `REC_RESERVE_MB` free (`rec.c:28-31`, `:40-45`), `REC_KEEP_EVENTS=1`. Files survive a power cut up to the last second.
- **Standby cost**: nothing is processed or written while the recorder is present; the ring (1 MB) is trimmed by GOPs and released after 60 s of
  mode `off` (`q_idle_release`, `rec.c:200-229`).
- **Review**: the Recordings page (`viewrecords.cgi`) lists, plays and downloads the files; a cut-off Wi-Fi leaves no gap in the card
  recording.

What does **not** exist: (1) a trigger other than "the RTSP consumer is not receiving": with no recorder configured and no client at all
(no `REC_CLIENT`, no Frigate URL), the camera records whenever nobody watches: correct for a blackbox, but the user may not expect it;
(2) any indication outside the web page that a failover recording is running (the status file `/var/run/tc100rec`, `rec.c:33-35`, is not
published to MQTT/HA); (3) any transfer of what was recorded.

### 2.2 What "sync when connectivity returns" can mean

- **Frigate / the NVR cannot ingest the segments.** To my knowledge (not tested; check before promising anything) Frigate has no
  supported way to put an external MP4 into its recordings timeline: its own `recordings` tree is written by its ffmpeg segmenter and
  indexed in its database. The honest answer is "the gap in Frigate stays; the footage is on the camera's card, with the same timestamps".
  Do not build a Frigate importer.
- **A NAS or WebDAV folder** can take them: `tc100-fetch -T file URL` already streams a file without loading it (no heap in the client).
  A sync = for each finished `.mp4` (and its `.evt`) not yet marked, `PUT` to `NOTIFY_UPLOAD_URL/<host>/<name>`, then write a marker
  (`<name>.sent` on the card, 0 bytes; the `tc100-3/` tree already holds state). Only after the recorder is back (the writer state
  `standby` for `REC_SYNC_AFTER_S`), at low priority (`nice`), one file at a time, never while an RTSP client streams unless
  `REC_SYNC_WHILE_STREAMING=1`. Size is the practical limit: a 300 s main segment is about 75 MB; at a real 5-10 Mbit/s on this
  Wi-Fi that is 1-2 min of upload competing with the stream. So: by default only **event files** (`.evt`), optionally `REC_STREAM=sub`
  (about 15 MB per segment), and a cap of the bytes sent per hour.
- **Home Assistant media**: HA's media source is a local folder or a Samba/WebDAV share; the same WebDAV upload feeds it. No HA-specific code.
- **Pull instead of push**: the owner's NAS can `rclone`/`wget` the `DCIM` folder over the existing web UI download; that needs no firmware change
  and should be documented as the zero-risk option.

### 2.3 Verdict and the small remainder

Report the roadmap line as **done**; test status is that of the existing recording entries in `test-queue.md`. Worth doing, in this order:

1. **A failover entity** (0.5 day): publish `rec_state` (`standby|waiting|recording|full|no-card`) and the failover count/last start/last end
   to MQTT (`update/state`-style topic, HA discovery `binary_sensor` "Recording locally (recorder away)"), and put the same state in the
   Recordings page header. This is the visible half of "blackbox": the owner learns that the NVR was down. Test: stop Frigate, the
   sensor turns on after about 8 s (3 s + `REC_OFFLINE_SEC`), off `REC_POSTROLL_SEC` after it is back.
2. **A Wi-Fi-loss trigger independent of the consumer** (0.5 day, optional): a `REC_WHEN=offline` camera whose consumer is HTTP/ONVIF/WHEP
   rather than RTSP never sees a "client". Counting any playing client of live.mp4/WHEP as "watched" would be wrong (the browser is not the NVR).
   Keep as is; document that `REC_CLIENT` must be the NVR address.
3. **Sync to WebDAV** (1.5 days + camera round, as an option, off by default): section 2.2. Settings -> Recording: "Upload recordings made while the recorder was away".
   Tests: a Python test with a fake `curl` for the marker logic, partial upload (marker only on HTTP 2xx), card removed during upload, one file at a time;
   camera: 3 failovers of 2 min, files on the NAS with the same bytes (`sha256`), stream of a client not disturbed.

Risks: uploads compete with the stream and the Wi-Fi (rate cap, nice, off while streaming); the card is the only copy until the upload is
marked (never delete a file because it was sent: retention stays the free-space rule). Owner decision: whether the upload (a second use of
`NOTIFY_UPLOAD_URL`, same credentials field `NOTIFY_UPLOAD_AUTH`) is wanted at all, and event-files-only versus all.

## 3. (c) One-click signed OTA from the web UI

### 3.1 What exists

| Part | Where | State |
|---|---|---|
| Release check | `scripts/update-check.sh:1-78`; started once at boot after 120 s when `UPDATE_CHECK=1` (`v3/autorun-linux66.sh:588-590`); GitHub API `releases/latest`, 24 h cache `/tmp/update_status.json`, only `tag_name` read (`:56`) | `curl -s --connect-timeout 5 --max-time 15 --cacert`: every option is implemented by `tc100-fetch`. It does not read the assets, so it has no download URL. Its version compare (`ver_to_int`, `:15-17`) breaks on `-rc` suffixes (`3.4.0-rc1`: `printf %03d` of `0-rc1` gives 0); `update.cgi:41-47` `ver_older` is the correct one |
| Web update | `www/cgi-bin/update.cgi:1-202`: `upload` (raw POST of `tc100-<ver>-update.tar`, at most 12 MiB `MAX_BYTES`, unpacked **as it arrives** with `tar xf - VERSION stack.sqfs c66.img c66rd.gz MD5SUMS SHA256SUMS SHA256SUMS.sig`, then `update66.sh check`), `install`, `discard`, `status`; CSRF header on every POST (`:23-29`); older-version confirm (`:158-164`); "no SD card" confirm (`:169-172`) | the whole apply side exists and is reviewed |
| Signature | `v3/install/update66.sh:66-120` (`verify_sig`), `pkg_auth` `:124-143`: Ed25519 over `SHA256SUMS` (`src/sigcheck`, Monocypher), key `v3/install/update-keys/b0b2065e.pub` + `/mnt/config/update-keys`; `UPDATE_REQUIRE_SIG=1` is the `boot.conf.dist:400` default; a bad signature is always refused; SHA256 of every file, then md5 for `flashw`; sizes, link, kernel/initrd image checks, F6 layout checks (`check`, `:144-182`) | nothing written before `check` returns `ok` |
| Apply | `update66.sh apply`: services stopped, backups of each partition to the card (`flashw -b`), no card = only with the owner's "install without a backup" (`:192-195`), `flashw` read-back, 3 attempts per partition, `/tmp/update66.failed` lock, restart | unchanged by this item |
| RAM without a card | `update.cgi:96-123`: the package is held in `/tmp/update66`; when `MemAvailable` is below `n/1024 + 3072` KB the video, recording, motion, MQTT, ONVIF services are stopped, with a restart after refusal, discard, or 15 min idle (`restart_stopped`, `idle_watch`) | **reusable as is**: an OTA download is the same stream of bytes into the same function, only the source is the camera instead of the browser |
| TLS client | `src/fetch/tc100_fetch.c`: HTTPS with chain and host name checked, SNI, `-L` (`:1010`), `--max-redirs` (cap 20, default 10, `:53-55`), `-o -` = **stdout** (`:573-580`), `-o FILE`, `-w %{http_code}`, `-f`; fixed buffers only | see 3.2 |

### 3.2 The two questions on the download

**Cross-host redirects: yes, followed.** After each hop `resolve()` (`:918-960`) builds the new URL from the `Location` header (absolute `https://`
goes to another host), a new TLS connection is made, SNI and the host name check use the **new** host, and `Authorization`/`Cookie` are dropped when
host, port or scheme changed (`g_strip`, `:492`, `:1201`; no secret is sent to the CDN). `Location` buffer is `URL_MAX` 4096 bytes (`:1151`):
GitHub's signed asset URL is about 0.6-1 KB; an overflow is detected (`g_loc_overflow`) rather than silently cut. `https` to `http` downgrade is not
asked for by GitHub; the OTA code must pass an HTTPS-only check (see 3.3) rather than rely on the client. **Test it for real** on the camera with
the real release URL; `tests/test_fetch.py` has no cross-host case with a long `Location` (add one, 1.5 KB).

**CA bundle: it covers both hosts.** Checked 2026-12-07 with `openssl s_client` against GitHub:

| Host | Chain ends at | Kept by `v3/trim-ca-bundle.sh` `KEEP_RE` (`:23`) |
|---|---|---|
| `api.github.com`, `github.com` | Sectigo Public Server Authentication Root E46, cross-signed by **USERTrust ECC Certification Authority** | `Sectigo`, `USERTrust` |
| `release-assets.githubusercontent.com`, `objects.githubusercontent.com` (the redirect target of a release download) | Let's Encrypt `YR1`, `Root YR`, ISRG Root X1 | `ISRG Root`, `Let.?s Encrypt` |

The bundle is trimmed with a safety net (fewer than 15 matches keeps the full bundle, `:58`). GitHub changes CA now and then (the
release CDN was DigiCert before): the camera test must repeat the `s_client` check against the bundle shipped in that build
(`openssl verify -CAfile`), and the failure text of `tc100-fetch` (curl exit 60) must be shown as "the certificate of github.com was
not accepted; update by SD card" rather than a bare error. The camera also needs a **correct clock** for certificate dates
(`time-fallback.sh` exists; the OTA button should refuse with "set the time first" when the year is before the build year).

### 3.3 Design

**Button** in Settings -> Update & backup next to the upload field: "Check now" (runs `update-check.sh --force`, shows current and latest version,
the release notes link, the asset size) and, when newer, "Download and verify". Install stays the **existing** second button
with its existing confirmations (older, no card, nothing about the new package that the upload path would not also ask).

**Server side**: `update.cgi` gets two POST commands, `fetch` and `fetchstatus`, in the same file so the staging state, locks and the
cleanup functions are shared:

1. `update-check.sh` stores the asset URL and size next to `tag_name` (`.assets[].browser_download_url` for the name
   `tc100-<tag>-update.tar`; `jsonflat.awk` already flattens the answer). The URL is never taken from the browser: `fetch` reads
   `/tmp/update_status.json`, and refuses a URL that does not start with `https://github.com/morgeek/TECKIN-TC100-Anyka-AK3918/releases/download/`.
2. `busy_or_failed`, flash-mode and size checks as for `upload` (`:94-100`); free-space/RAM logic reused: the work folder is `/mnt/sd/tc100-3/update` with a card,
   else `/tmp/update66` after the same service stop. Memory need = `size + 3072` KB (the tar is **not** held: below).
3. Download in the background, **streamed into the unpack**, as the upload does: `tc100-fetch -s -S -f -L --max-redirs 5 --max-time 300 -o - URL | ( cd $WORK && tar xf - ... )`.
   No second copy of the 6 MB in RAM, no temp tar. `busybox sh` has no `pipefail`: the fetch exit code and `-w %{http_code}` go to a status file (`/tmp/update66.fetch`),
   and a `Content-Length` shorter than the file expected by `MAX_BYTES` (12 MiB) is cut by `head -c` as the upload does.
4. Then **exactly** the upload tail: the same `t` size test, `sh $U check "$WORK"` (signature -> SHA256SUMS -> md5 -> partition sizes -> image checks), then
   `: > $WORK/ok`, the staged mark, `idle_watch`. A package that fails any check is dropped with `fail_upload` (which restarts the stopped services).
5. Version policy: the staged `VERSION` must be **newer** than the running one (or equal with `&reinstall=1`); the existing `older` confirmation covers a downgrade.
   The version in the package (signed content: `SHA256SUMS` lists `VERSION`) wins over the tag in the API answer; a tag/package mismatch is refused (a stale or
   swapped asset).
6. No new trust: `UPDATE_REQUIRE_SIG=1` and the key list are unchanged; a camera with `UPDATE_REQUIRE_SIG=0` or no key is **refused by `fetch`** (not only warned): an unsigned
   download over the internet is not acceptable even if a manual upload is. Pinned host, TLS verified, signature verified: three independent checks.
7. Failure handling: network error, 404, TLS error, truncated body, bad signature, low memory: each a distinct message (`fetchstatus` JSON `state`, `error`, `message`),
   nothing written to the flash, services restarted when they had been stopped, the staged state cleared. A power cut during download loses RAM only; on a card, the
   work folder is not "staged" after a restart (`STAGED_MARK` in `/tmp`, `update.cgi:60-62`).
8. No inbound port, no automatic download: the fetch happens only on the POST from the logged-in UI with the CSRF token; `UPDATE_CHECK` stays the only background traffic
   (one request a day). Policy for an unattended install is out of scope: **the button never installs**; the owner still confirms the install on the page.
9. MQTT/HA: the existing `update_install` command (`mqtt-bridge.sh:1182`) must not trigger `fetch`; keep the HA "Firmware" entity read-only for the download.

**Tests**

- `tests/test_update_fetch.py` (host, `update.cgi` driven as a CGI as `test_update_*` does): a local TLS or plain HTTP server standing in for GitHub through a test hook for the
  base URL (`UPDATE_FETCH_BASE`, honoured only under `UPDATE66_TEST=1`); signed package ok -> staged; unsigned with `UPDATE_REQUIRE_SIG=1` refused; bad signature
  refused; truncated tar; wrong asset name; tag older; URL outside the pinned prefix; a 302 to a second server (cross host, 1.5 KB `Location`); no card + low memory path;
  nothing written to the partitions (the `flashw` stub is never called); services restarted after refusal.
- `tests/test_fetch.py`: cross-host redirect with a long `Location`, `-o -` into a pipe.
- `tests/test_update_sig.py` stays as it is (the signature code is not touched).
- Camera entry `OTA-01` (branch `DEV`, **SD-card boot first**, then a flash camera with a card, then without): check shows the right latest; fetch of a real signed
  pre-release; staged version shown with the key id; install through the usual path on the owner's agreement (the usual partition-write rule applies: the button never
  removes it); a deliberately tampered copy (one byte) refused; Wi-Fi cut at 50 %: clean failure and services back; the CA check of 3.2 repeated.

Effort: 3 days (script and CGI 1 day, Settings UI + six languages 0.5 day, tests 1 day, docs and release-process note 0.5 day) plus the camera round.
Release process change: the release must attach `tc100-<tag>-update.tar` with its `SHA256SUMS.sig` inside (already the case: `v3/build-release.sh:77`) and the tag name must
equal the package `VERSION`.

Risks: the one new outbound surface of the firmware that moves 6 MB onto a RAM-tight camera (mitigated by streaming, the service-stop logic that exists, and the 12 MiB cap);
GitHub changing the CDN or CA (section 3.2; the failure is clean and the manual upload remains); a stale `update_status.json` (24 h cache: `fetch` runs `--force` first);
**R2 dependency**: `/mnt/bin/curl` becomes `tc100-fetch` only (R2 step 4); this item uses only options `tc100-fetch` implements and can be built before or after R2.
Owner decisions: (1) pinning the repository URL in firmware (a fork or a renamed repository then needs an SD update); (2) whether a camera **without** a signing key or with
`UPDATE_REQUIRE_SIG=0` may use the button (recommended: no); (3) whether a no-card download may stop the services (the existing upload already does, with the same idle restart);
(4) a "pre-release" channel (default: stable `releases/latest` only, which the API already excludes pre-releases from).

## 4. Cross-cutting findings

- **`curl -F` is not available after R2 step 4.** `bin/telegram` `sendPhoto`/`sendFile` use `-F`, which `tc100-fetch` hands to the real curl (`tc100_fetch.c:10`);
  `curl-wrapper.sh` runs that only if `/mnt/ext/bin/curl` exists, and the flash image dropped curl in F3 (it stays on the SD tree). Today a flash-only camera should
  be checked for whether Telegram pictures work at all (camera test, not done in this study); after R2 they cannot. The shell-built multipart helper (as `notify.sh:156-173`)
  is the fix and is needed by (a) as well: do it once, as the first step of (a) or of R2 step 4.
- **Shared multipart helper**: one `scripts/multipart.sh` function (`mp_field`, `mp_file`, body to a file under `/tmp`) used by the webhook, Telegram p/v/f and the HA clip part.
- **RAM is the budget** of (a) and (c): both stage a file in `/tmp` on a camera with about 17 MB available while streaming. They must never run at the same time
  (the OTA stops the services anyway; the clip module checks `/tmp/update66.stopped` and `/tmp/update66.running`).
- **Settings single source**: clip settings in `notify.conf`, failover/sync settings in `boot.conf` (`REC_*`), OTA has no new setting except the optional channel; `UPDATE_CHECK`
  and `UPDATE_REQUIRE_SIG` stay in `boot.conf`.

## 5. Recommended order and owner decisions

| Order | Item | Why this place | Owner decision needed first |
|---|---|---|---|
| 1 | (b) remainder: failover entity (0.5 day); mark the roadmap line done | cheapest, closes a line, nothing risky | none (sync: yes/no, event files only) |
| 2 | multipart helper + Telegram without `-F` (0.5-1 day) | needed by R2 step 4 and by (a); fixes a latent break | none |
| 3 | (c) one-click OTA (3 days) | the highest value for installed cameras (a signed update without a PC), reuses the reviewed apply path, little new code | the four decisions of 3.3 |
| 4 | (a) clips (4-5 days) | the largest new code in `tc100_rtsp` (a memory-critical C module): after the helper exists and with the RAM figures of a camera round in hand | sub stream only vs. main opt-in; which channels; the minimum interval |
| 5 | (b) sync to WebDAV (1.5 days) | optional; waits for the WebDAV clip upload of (a) so that one upload helper serves both | whether it is wanted |

Total about 10-12 working days plus camera rounds (`CLIP-01`, `OTA-01`, `FAILOVER-01`); everything on `DEV`, SD first. Nothing here needs a kernel change, a
flash-layout change or a U-Boot action; the only flash write anywhere is the existing `update66.sh apply`, still behind the owner's per-write agreement.
