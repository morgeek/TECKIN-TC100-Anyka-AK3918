Free firmware for the **TECKIN TC100** camera: Linux 6.6, RTSP H.264 / H.265 for Frigate or any NVR, MQTT / Home
Assistant, local web interface, no cloud. Read **"Is it safe?"** in the
[README](https://github.com/morgeek/TECKIN-TC100-Anyka-AK3918#is-it-safe) first.

## What is new in 3.4.0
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

## What is new in 3.3.0
3.3.0 unifies the `3.2.3` reliability/security fixes and the `DEV` flash, kernel, and userspace upgrades into one
release. **Updating from 3.2.x keeps all the settings** and works directly from the web UI (`STACK_MAX` stays at
`2.70 MiB` in this release so every existing `3.2.x` camera upgrades cleanly).

- **More flash room (layout F6 + ~475 KB smaller `stack.sqfs`):**
  - Fresh SD installs (`install66.sh`) use the F6 flash layout (`stack` 3.57 MiB, `vendor` 128 KiB at `0x7ce000`).
    Cameras updated via the web UI keep mounting `/vendor` transparently from its previous slot until their next web
    update moves it automatically with full read-back verification.
  - `stack.sqfs` drops `hostapd` (~245 KB, replaced by `wpa_supplicant` AP mode) and `alsa-utils` + `libasound`
    (~230 KB, replaced by `tc100-pcm`), leaving nearly 1 MiB of free margin even on the pre-F6 partition. Both stay in
    the SD card package as fallbacks (`WIFI_RESCUE_HOSTAPD=1`, `PCM_ALSA_UTILS=1`).
- **Faster, cleaner video & kernel (Linux 6.6.163, patches `0027`–`0030`):**
  - **Privacy mode in the ISP (`W1-PRIVFILL`):** full-frame ISP black mask keeps full 25 fps with ~0 ms CPU fill
    (instead of halving the frame rate).
  - **Faster stream restarts (`ISP-PAUSE`):** removes the 1–2 s pause wait and `request irq set isp pause fail`
    warnings.
  - **Driver hardening:** automatic I2C controller reset on timeout (`I2C-RESET`), Wi-Fi TX A-MPDU off by default in
    the kernel (`AMPDU-DEFAULT`), and `AK39_VI_G_PHYS` non-MMAP guard (`VI-GPHYS`).
- **Security & reliability (`AU-02`–`AU-18`):**
  - `tc100-httpsd` slow-header/body timeouts, monotonic lockout without eviction, real client IP forwarding
    (`X-Forwarded-For`), and lower resident RAM per slot.
  - Per-file configuration locking (`cfg-lock.sh`), atomic flash-write locking across `update66.sh`/`install66.sh`/
    `restore-stock.sh`, pre-backup of all target partitions (`stack`, `kernel`, `initrd`) before erasing the first
    (`flashw -B`), single `RTSP_USER` source, and `NIGHT_720P` / alarm-tone / MQTT-off fixes.
- **TECKIN TS100 & compatibility diagnostics:** automatic sensor reset, read-only `isp-from-stock` extraction on SD
  trials, and fixed ARM MMIO probing in `gpio-check.sh`.

## What is new in 3.2.3-rc2 (test build)
A test build for the **TECKIN TS100** (issue #18), which has the same board as the TC100, and for the TC100 itself.
**Updating keeps all the settings.** On the TS100 of issue #18 the picture works from the SD card once the sensor is
reset and its tuning file is present; this build does both by itself, with no manual step.

- **rc2:** the sensor tuning file is now really found in the original firmware: rc1 read too little of the flash and
  could not open it.

- **Sensor reset:** the camera now resets the image sensor before using it, as the original firmware does. The TS100
  needs it (without it: no sensor, no picture); on the TC100 nothing changes.
- **Sensor tuning taken from the original firmware:** when the card has no copy of the camera's sensor tuning file, the
  trial from the card now takes it from the original firmware still in the flash (read only) and keeps it on the card.
  Without that file the sensor sends no picture.

## What is new in 3.2.2
3.2.2 follows 3.2.1 (2026-11-28). **Updating keeps all the settings.**

- **HTTPS on by default** (`https://<camera>/`, port 443; the browser warns once about the self-signed certificate,
  which you can download from *Diagnostics*). Plain HTTP on port 80 stays available, and *Services → HTTPS* (or
  `HTTPS=0` in `boot.conf`) turns HTTPS off. A camera whose settings already say `HTTPS=0` or `HTTPS=1` keeps its
  choice after the update; a camera born on 3.0 (no such line) gets HTTPS on.
- **More cameras accepted for a trial from the SD card** (issues #17 and #18): other common 8 MiB flash chips, and the
  U-Boot environment format used by some other Anyka AK3918EV300 cameras. Those cameras run from the card only: the system
  stays as it was, only the boot settings are changed (saved to the card first) so that the camera starts from the
  card, and without the card it starts its own firmware. The card now writes a detailed report, `tc100-3/tc100-trial-report.txt`, to send
  with an issue.
- **Optional night encoder map** (`RTSP_QP_SKIP` in `rtsp.env`, off by default): spends fewer bits on the parts of the
  picture that do not move. `1` = at night only, `2` = day and night.
- Fixes: some web pages could answer `502` over HTTPS; the U-Boot commands written on a first install from the stock
  firmware are now each short enough for U-Boot's 256-character limit.

Tested on both test cameras (2026-11-29): the full acceptance bench, HTTPS, MQTT, two-way audio over HTTPS, and the
night encoder map. Not tested yet on the hardware of issues #17 / #18 themselves.

## Coming from 3.0.x: what 3.2.1 brought
3.2.1 is a major upgrade over 3.0.1 (the last 3.0 release). It gathers the 3.0.2, 3.2.0 and 3.2.1 test builds.
**Updating from 3.0.x keeps all the settings** (Wi-Fi, password, video, MQTT, ONVIF, night settings, ssh keys):
checked file by file on a test camera updated from 3.0.2-rc8 to 3.2.0-rc4, then to 3.2.1-rc1.

**System**
- **Linux 6.6.163** (three years of stable kernel fixes) and an up-to-date base system: BusyBox 1.37, Dropbear
  (ssh), wpa_supplicant / hostapd, curl, and Mbed TLS 3.6 LTS for the WebRTC live view.
- **Signed updates:** a package can carry a signature that the camera checks before writing anything
  (`UPDATE_REQUIRE_SIG` in `boot.conf`; unsigned packages are accepted with a warning by default).
- **Less root:** ONVIF and WebRTC run as `tc100svc`, mDNS and log forwarding as `tc100net` (`PRIVDROP=0` turns it off).
  Files holding a password, a token or the Wi-Fi key are readable by root only (or by `tc100svc` for the camera
  password).
- **Built-in HTTPS proxy** (`tc100-httpsd`, TLS 1.2+, ChaCha20-Poly1305, one connection per tab, about 0.2 % CPU and
  1 MB of memory) in front of the web server, with a certificate made on the camera.

**Video**
- **Night bit rate capped at 900 kbit/s** by default: in a dark room the sensor noise used to fill the 1600 kbit/s
  all night; the night picture is a little softer (accepted after two nights). `RTSP_NIGHT_KBPS=0` in `rtsp.env`
  removes the ceiling.
- Night white balance back to the ISP's automatic mode, no more day / night flip-flop in a dim room, white balance
  that starts from its saved gains after a restart.

**Reliability and security**
- Initramfs rescue mode when the user space cannot start; USB host and encoder interrupt fixes in the kernel.
- Web login lockout fixed, ONVIF no longer accepts an old password after a change, ONVIF anti-replay, atomic
  settings writes, `MQTT_ADMIN_CMDS=0` to refuse reboot / telnet / ftp sent over MQTT.
- Wi-Fi rescue: no false "no Wi-Fi" verdict any more when the access point and the station share `wlan0` (the
  rescue access point no longer takes the camera off the network every 25 minutes when it is switched on).
- Lighter Wi-Fi quality job, privacy mode and polling; the support bundle works with the new BusyBox.

**SD card**
- Plug and play: the card carries a `wifi.txt` template and an `ESSAI.txt.example`; a trial from the card (`ESSAI.txt`)
  on a camera already on 3.x reuses its Wi-Fi and its sensor tuning from the flash (read only) and keeps the same
  ssh host key across reboots. On a trial card the web login is `root` / `pass`.

**Known limits:** the 128 KB sub-stream buffer and the echo cancellation (`RTSP_AUDIO_AEC=1`) stay off; on the SD
trial the card's FAT file system cannot protect the secret files (they are protected once installed in the flash).
Still being measured: 48 h runs on the flash and the second test camera.

Full details, version by version: [CHANGELOG.md](https://github.com/morgeek/TECKIN-TC100-Anyka-AK3918/blob/main/CHANGELOG.md).

## Update a camera already on 3.0.x or 3.2.x
Settings → Update & backup → Firmware update with `tc100-<version>-update.tar` (about 2 minutes, the camera restarts by
itself), or *Check for update* then *Download and verify* on 3.5.0 and later. `tc100-<version>-update.tar` is the package
signed by the project's key; `tc100-<version>-update-unsigned.tar` is the same build before the signature, do not use it
(a camera that requires signatures refuses it). Until the signed file is attached below, the cameras do not offer this
release. With an SD card in the camera each partition is saved to the card first; without a card the page asks you
to confirm "install without a backup". The way back is the same page with an older update file.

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
