# Internals and reference (moved from the README)

Technical and reference material that used to live in the top-level [README](../../README.md): the full feature list,
the safety checks in detail, network and password defaults, HTTPS with a reverse proxy, the screenshot gallery, the
hardware and flash layout, how it works, where it comes from and the repository structure. To install, read the
[installation guide](../install.md) first; for the state of the port, [README.md](README.md) in this folder.

Contents: [Full feature list](#full-feature-list) - [How the SD install works, and what protects you](#how-the-sd-install-works-and-what-protects-you) -
[Recording on the SD card](#recording-on-the-sd-card) - [Wi-Fi, passwords, safety](#wi-fi-passwords-safety) -
[HTTPS with a reverse proxy](#https-with-a-reverse-proxy) - [Screenshots](#screenshots) - [The hardware, and OpenIPC](#the-hardware-and-openipc) -
[How it works](#how-it-works) - [Memory watch](#memory-watch) - [Where it comes from](#where-it-comes-from) - [Repository structure](#repository-structure)

---


## Full feature list

**Video**
- Two RTSP streams: main 1080p or 720p H.265 or H.264 (10 to 25 fps, 15 by default; constant or variable bit rate), and a
  640x360 H.264 sub-stream for detection made by the image processor's own scaler (`rtsp://CAMERA-IP:554/video0_unicast` and
  `video1_unicast`), over TCP or UDP, with the microphone as a direct ALSA G.711 track (no CPU overhead), all encoded directly
  on the hardware ASIC by the free encoder (`src/h265enc/freeenc.h`). The sub-stream can be turned off when no
  recorder uses it.
- **WebRTC / WHEP ultra-low-latency streaming**: native browser streaming (< 150 ms delay) via dedicated C daemon (`tc100-whep`) with hardware-accelerated SRTP encryption (AES-128-CM / HMAC-SHA1).
- **Smooth HTML5 live video**: native low-latency H.264 fMP4 / MediaSource video streaming in the browser
  (`/cgi-bin/live.cgi`) across the Dashboard, the Multi-View grid, and the Image settings preview.
- **Multi-View 2×2 grid viewer**: monitor up to 4 cameras simultaneously in the browser (`multiview.html`) with smooth
  video or snapshot modes, client-side configuration, and custom camera labels.
- **Full ONVIF Profile T support (`tc100-onvifd`)**: free, open-source C daemon replacing legacy proprietary blobs (WS-Discovery, Device & Media2 services, PullPoint motion events, Two-Way Audio Backchannel, port 8081).
- **Zero-configuration mDNS discovery**: camera broadcasts `<hostname>.local` on your local network out of the box.
- **Privacy masks** and the on-screen clock drawn by the image processor, live image tuning (brightness, contrast,
  saturation, hue, sharpness, exposure cap) with no stream restart, tuned auto white balance (AWB) eliminating indoor yellow tint,
  and anti-flicker (50 / 60 Hz).
- **Day and night** with the IR LEDs and the IR filter: at night the sensor tuning's own night settings (longer
  exposure, night noise filter), by day 10 fps in low light for a brighter picture, IR LED protection after 14 hours.
- Still JPEG at `cgi-bin/currentpic.cgi`, made by the hardware JPEG engine, so Home Assistant polling costs nothing.

**Home Assistant, Frigate, NVRs**
- High-performance C MQTT daemon (`tc100-mqttd`) with instantaneous Home Assistant autodiscovery: 49 entities (Wi-Fi signal, memory, light level, sound level, night mode,
  SD card, RTSP clients, LEDs, profile…), zero-fork discovery, commands from Home Assistant, availability, play chime / siren actions,
  live broker connection diagnostics, and an *Unexpected Restart* sensor after an unrequested reboot.
- Built-in sound library with doorbell chime and siren alarm audio clips (`chime.pcm`, `siren.pcm`) playable from Home Assistant
  or the web interface.
- A Frigate configuration ready to paste (Live view → More tools → Diagnostics, or `state.cgi?cmd=frigateyaml`).
- Any RTSP / ONVIF NVR works: Blue Iris, Synology Surveillance Station, iSpy, go2rtc…
- **3.5.0-dev (not released)**: Diagnostics also shows a ready-to-paste standalone `go2rtc.yaml` and a Scrypted / HomeKit
  sheet (RTSP / ONVIF Camera values, Rebroadcast + HomeKit steps), with copy buttons (`state.cgi?cmd=go2rtcyaml` / `cmd=scryptedcfg`;
  no password in either).

**Recording**
- MP4 files on the SD card with universal **AAC-LC audio** (native fixed-point C encoder), playable instantly in all HTML5 web browsers without transcode.
- Copied directly from the hardware video stream (no re-encoding), each with a thumbnail.
- Off until you turn it on (the wizard asks); then by default only **while Frigate does not receive the video**, with
  a few seconds before and after; "always" and "on motion" too. A file cut by a power loss plays up to its last second.
- Clean unmount protection on shutdown (`S39tc100 stop`) and automatic filesystem check preventing "dirty card" corruption.

**Audio**
- The microphone in the RTSP stream and in the recordings, listening live from the browser, a sound level in dBFS with
  detection, and browser push-to-talk through the camera's speaker (implemented; camera qualification remains open in
  test-queue UI-13).
- **Two-way audio from Home Assistant, Frigate or go2rtc**: the RTSP server implements the ONVIF backchannel their
  microphone button uses to send audio to the camera speaker (camera password required; Settings → Video → Two-way
  audio). End-to-end camera qualification remains open in test-queue P4.

**Detection**
- The camera's own motion detection (MQTT event, picture on motion), with **motion zones**. Off by default: Frigate
  does the detection.
- **3.5.0-dev (not released): local AI vision.** With `motion_best_shot=1` the MQTT event picture (`MQTT_SNAPSHOT_ON_EVENT=1`)
  is the best shot of the motion; the Home Assistant blueprint `docs/ha/tc100-ai-vision.yaml` ([guide](../ha/README.md))
  sends it to a vision model you choose (LLM Vision; Ollama recommended) and notifies with the description and the picture.
  The webhook can carry the picture too (`WEBHOOK_ATTACH_IMAGE=1` in `notify.conf`, default 0). Nothing leaves your network unless you point it elsewhere.
- **3.5.0-dev (not released): timelapse** (service `timelapse`, off by default, **SD card only**: never the flash or RAM). Copies the
  live picture every N seconds inside a time window and days of the week to `/mnt/sd/timelapse/YYYY-MM-DD/`; oldest days are deleted
  above a day or size limit. The Recordings page plays a day sped up in the browser (5 / 10 / 25 fps, no video file made).
  Settings: Settings → Detection (`config/timelapse.conf`).

**Running it**
- From the **flash memory**, with or without an SD card (the card holds recordings and saved logs); or from the SD
  card (trial mode).
- **Recovers by itself:** the Wi-Fi chip when it fails to start after a reboot (probe, power cycle, one clean
  restart), the video server when it stops, the network (a guard restarts the camera after a long outage); settings
  changed just before a reboot are kept.
- Setup wizard, light / dark theme, phone layout. Interface in French and English; **3.5.0-dev (not released)**: six languages
  (English, French, Spanish, German, Brazilian Portuguese, Simplified Chinese) with a language selector (index page and
  wizard); the first visit follows the browser's language list, the choice is kept in the browser, and only the chosen
  dictionary (`www/i18n/<code>.js`) is loaded. The new translations are machine-made: native review welcome.
- **3.5.0-dev (not released)**: the web interface is an **installable web app** (PWA: manifest and icons, no service worker,
  so no stale UI after an update).
- Firmware updates from the web page, written to the flash and read back.
- Wi-Fi from a `wifi.txt` file on the card, from the web page, or from a rescue access point when the Wi-Fi is lost;
  the current network is always kept as a fallback.
- One password for the web interface, RTSP, SSH, FTP and telnet (Settings → System).
- Backups and presets of the settings, export to another camera.
- Diagnostics: memory, processes, events, service health, reboot history with the cause.

**Privacy**
- **3.5.0-dev (not released): Mbed TLS 4.1.2** (TF-PSA-Crypto, supported until March 2029) from our own Buildroot package
  `v3/buildroot/package/mbedtls4` replaces Mbed TLS 3.6 for `tc100-httpsd`, `tc100-whep` and `tc100-fetch`; **curl is removed**
  and `tc100-fetch` is the only HTTP(S) client (`/mnt/bin/curl` runs it and refuses what it does not implement with exit code 2).
  Details: [upgrade-3.5/mbedtls4.md](upgrade-3.5/mbedtls4.md).
- No cloud. The only outgoing connection by default is the clock (NTP: `ntp_srv.conf`, `ENABLE_NTP=0` in `boot.conf`
  turns it off); the GitHub release check (`UPDATE_CHECK=1`) is off by default. Web login,
  CSRF protection and only the local network may connect by default (web page, RTSP, telnet, FTP; not ssh).

**What it does not do**: a VPN (HTTPS is on by default since 3.2.2 with `tc100-httpsd`; a
[reverse proxy](#https-with-a-reverse-proxy) in front still works), arbitrary custom resolutions beyond 1080p/720p main and
640x360 sub, and the vendor library's variable GOP: `smart=2` runs as `smart=1` (the free smart mode, which needs `vbr=1`
and keeps GOP up to 250 frames on a still scene; `RTSP_FE_SMART_GOP`, `RTSP_FE_SMART_QP`). Not yet qualified on camera: push-to-talk and two-way audio through the speaker (speaker playback itself
works since 3.0.1), the stock day / night method as a source (the picture luminance is the default). What is known
not to be perfect yet: [known issues](../known-issues.md).

---

## How the SD install works, and what protects you

The short version for users is in the [installation guide](../install.md).


Nothing to install on your computer, no cable, no need to open the camera. The same steps in French are in
`00-LISEZ-MOI-READ-ME.txt`, the first file of the zip.

**You need** a TECKIN TC100, a **microSD card of 32 GB or
less**, and a computer to copy files to the card.

**Is my camera supported?** Only one hardware variant is known so far (JX-F23 sensor, RTL8188FU Wi-Fi, 8 MiB
XM25QH64A flash: [hardware variants](../hardware-variants.md)). The card checks the camera first and **writes
nothing to a camera it does not recognise** (red LED, the reason in `tc100-3/STATUS.txt`). Not sure? Try
`tc100-<version>-inventory.zip` first: same steps, it only writes `tc100-inventory.txt` to the card. Send that file
in a [Hardware inventory issue](https://github.com/morgeek/TECKIN-TC100-Anyka-AK3918/issues/new/choose).

1. **Download** `tc100-<version>-sd.zip` from the
   [releases](https://github.com/morgeek/TECKIN-TC100-Anyka-AK3918/releases).
2. **Copy everything in the zip to the root of the card.** The card must show the folders `wifitest`, `tc100test`,
   `tc100-3`, `www`... directly, not inside another folder.
   - The card must be **FAT32**. Cards over 32 GB come as exFAT and do not work as they are: format them FAT32
     first (Rufus or `guiformat` on Windows, Disk Utility → "MS-DOS (FAT)" on macOS).
   - Camera never set up on Wi-Fi? Add a file `wifi.txt` at the root of the card, with two lines:
     `SSID=your network` and `PASSWORD=its password`. A camera already on your Wi-Fi keeps its network.
3. **Camera off, card in, power on, and leave it plugged in for 15 minutes.** Nothing else to do:
   - **blue LED blinking** (about 2 minutes): the camera saves a copy of its whole memory to the card (the way back),
     then restarts on the new firmware from the card;
   - **blue LED blinking again** (about 10 minutes): the camera has passed every check (the copy of its memory, the
     hardware, a picture from the sensor) and installs the firmware into its flash, then restarts from it;
   - **a short chime**: the new firmware runs from the camera's flash; the card now only holds recordings;
   - **red LED on**: it stopped, the reason is in `tc100-3/STATUS.txt` on the card. Before the copy is made, nothing
     is changed; after it, the camera runs the new firmware from the card and nothing is written to its flash.
4. **Open http://tc100/** in a browser (or the camera address shown by your router, also written to
   `tc100-3/ADRESSE.txt` on the card). User `root`, password `pass`.
   The setup wizard asks for a new password.

Keep the card, and never share `tc100-3/backup/flash-stock.bin` (the copy of your camera's memory, made before
anything else is written): it is the way back.

**Try it first without installing?** Put an empty file `ESSAI.txt` (or `TRIAL.txt`) at the root of the card before
step 3. The new firmware then runs **from the card** only: take the card out and restart, and the camera starts its
previous firmware. To install later: Settings → Update & backup → *Install to flash* (or the last step of the wizard).

Later versions: Settings → Update & backup → *Firmware update*, with `tc100-<version>-update.tar`.

**Something went wrong?**

| What you see | What to do |
|---|---|
| Nothing happens, no blue LED | The files are not at the root of the card, or the card is not FAT32. |
| Red LED on | Read `tc100-3/STATUS.txt` on a computer. "Not a TC100 variant the firmware knows": nothing was changed; send `tc100-inventory.txt` from the card in a Hardware inventory issue. "NOT INSTALLED": the camera runs the new firmware from the card, its flash was not written; the web page can retry. |
| No page after 15 minutes | Wrong Wi-Fi (the install itself needs none). After 10 minutes without Wi-Fi (or at once with the reset button held 3-7 s) the camera opens its rescue Wi-Fi (`TC100-<MAC>`, default password: `tc100rescue`). Connect your phone or laptop to it and open http://10.42.0.1/ to configure your network. |
| You want the old firmware back | On the card: rename `tc100test/c66.img.installed` to `c66.img` and add an empty file `RESTAURER.txt` (or `RESTORE.txt`) at the root. Power on: the camera writes back the copy of its memory saved on the card (about 10 minutes, blue LED blinking) and restarts into its previous firmware. Then take the card out. |

What the card does step by step, the U-Boot commands and the flash layout:
[install-3.0.md](install-3.0.md).

### Is it safe? (full text)

Tested on **two cameras of the same hardware variant** (October 2026): the SD card install from the stock firmware,
about a dozen release candidates written to the flash by the update (kernel, user space, initramfs, each read
back), the web update on a second camera, runs without the SD card, soaks of several hours with Frigate. Still not covered:
other hardware variants, a power cut during the one U-Boot environment write, and `restore-stock.sh` on a real
camera. The automatic install from the card (no click, 3.0.1-rc17) and the way back with `RESTAURER.txt` are new and
being tested ([test queue](test-queue.md), R17-01). Use it only if you can live with opening the
camera to reach its serial console in the worst case below.

What protects you:
- The camera is identified before anything is written: a read-only inventory (sensor, Wi-Fi chip, flash, U-Boot)
  must match a known board profile, and U-Boot and the stock partitions must match the md5 of the tested camera.
  The flash install checks again on Linux 6.6, with the sensor id and the flash chip id.
- U-Boot and `mac` are never written; the whole flash is saved to the card, read twice and compared, before
  anything is written.
- Only the 4 KiB U-Boot environment is written before the install. The stock start (`boot_normal`) stays in it as
  the fallback: no card, no `tc100test/c66.img`, or a 3.0 start command that fails, and U-Boot starts the system the
  camera had before.
- The flash is written only after the copy of the original is checked again from the card (its md5, and its U-Boot
  and `mac` areas equal this camera's), the hardware is identified on Linux 6.6 and the sensor gives a picture. A
  flash that already holds 3.0 is never written by the card (that is the web update's job).
- The install writes `initrd` last, saves each partition first and reads each one back; until the end, the card
  still starts the camera, also after a power cut.
- With `ESSAI.txt` on the card nothing else is written to the flash: take the card out and the camera is as before.
- A web update checks the new kernel before writing anything: a U-Boot image, complete, and not larger than what
  this camera's U-Boot reads from the flash (read from its environment, which is never written). A kernel that does
  not start cannot be put right from Linux, so this check comes first.
- **Safe mode** (`BOOT_GUARD=1`, on by default, camera running from its flash): after 3 runs in a row that ended
  within 5 minutes (crash, watchdog, automatic reboot), the next start brings up only the Wi-Fi, the web interface,
  ssh and the reset button: no video, MQTT or optional services. The camera stays reachable to update or fix it
  without a serial console. Information page: "SAFE MODE"; once it has run 5 minutes, a restart is a normal one.
  Reboots from the web page or the reset button do not count. Why the camera restarted is kept in the flash
  settings (`/mnt/config/log/reboot-history.log`, Information page "Previous run ended").
- **Rescue mode of the initramfs** (`INITRD_RESCUE=1`, on by default, `v3/initrd-rescue`): the flash holds one user
  space and no copy of the previous one. Before using the `stack` partition the initramfs checks it (squashfs magic,
  size, end of the image written, mount, start files). When it cannot be used, an SD card that carries a user space
  starts the camera; without one the camera joins the saved Wi-Fi (settings slots, read-only) and opens a telnet on
  port 23 for the private networks only (login `root`, the camera password). `/etc/tc100/rescue help` there gives
  the command that writes a user space back (`FLASHW_ALLOW=stack flashw -m <md5> stack <file>`, from the backup of
  the last web update on the card or an image sent with `nc`). The initramfs itself never writes the flash. The same
  telnet opens when a started user space offers neither web, ssh nor telnet after 5 minutes.
- Any doubt in the checks: nothing is written, the red LED says so and `tc100-3/STATUS.txt` says why.

- **A power cut during the environment write** (a fraction of a second): `envtool` puts the original back when the
  write fails, and if power is lost in the middle, U-Boot falls back to its built-in environment. Verified on `.11`
  (`2026-11-12`, read-only dump of `mtd0ro`): `bootcmd=run boot_normal` → `boot_normal=readcfg; run read_kernel; bootm ${loadaddr}`
  with `read_kernel=sf probe 0:0 ${sf_hz} 0; sf read ${loadaddr} ${kernel_addr} ${kernel_size}` (`loadaddr=0x82208000`,
  `kernel_addr=0x36000`, `kernel_size=0x200000`), so U-Boot still boots the stock firmware without a serial console.
  Still avoid unplugging the camera during the first two minutes.

What is not covered yet:
1. **Cameras that differ from the author's** are refused (nothing written), but only one variant is known yet: other
   TC100 batches need their inventory first ([hardware variants](../hardware-variants.md)).
3. **An interrupted web update** leaves the flash system unable to start: keep the 3.0 SD card; it starts the
   camera and "Install to flash" writes everything again.

Other limits: settings are kept in flash, the user space is read-only (updated as a whole); a card inserted while
the camera runs is not detected (power it off and on); the default password `pass` is public until you change it.

### Updates

Settings → **Update & backup** → *Firmware update*: upload `tc100-<version>-update.tar` from the
[releases](https://github.com/morgeek/TECKIN-TC100-Anyka-AK3918/releases). The camera checks the package, writes the
kernel, the user space and the initramfs (last) to its flash, reads each one back, then restarts. Settings are kept.
An interrupted update leaves the flash system unable to start: keep the 3.0 SD card, it starts the camera and
"Install to flash" writes everything again.

---


## Home Assistant and Frigate (details)

1. Wizard (or Settings → Integrations): profile **Frigate + Home Assistant**, MQTT broker address and login.
2. **Give each camera its own name** (Settings → Network → Hostname). It names the Home Assistant device and the MQTT
   topics (`CAMERA1` → `camera1/…`). Two cameras with the same name merge into one device.
3. Home Assistant finds the camera through MQTT discovery. The device page shows the firmware version.
4. Frigate: Live view → More tools → Diagnostics gives a configuration to paste (go2rtc restream;
   `state.cgi?cmd=frigateyaml&redact=1` without the user name either). The camera password is never in it: the stream
   addresses carry `{FRIGATE_RTSP_PASSWORD}`, set that variable to the camera password in Frigate's environment
   (docker `-e` / compose `environment:`, or the Frigate add-on options). Streams:
   - main (recording): `rtsp://root:PASSWORD@CAMERA-IP:554/video0_unicast`
   - sub (detection): `rtsp://root:PASSWORD@CAMERA-IP:554/video1_unicast`
    - The go2rtc configuration path for two-way audio is documented at [docs/two-way-audio.md](../two-way-audio.md).
      The RTSP backchannel is implemented; end-to-end operation on Linux 6.6 remains open in test-queue P4 / UI-13.
5. Still image in Home Assistant: a *Generic Camera* with `http://CAMERA-IP/cgi-bin/currentpic.cgi`, basic auth.

Home Assistant can drive the camera (LEDs, day / night, profile, snapshot, motion) by publishing on
`<topic>/command`. Results come back on `<topic>/command/result`. More: [docs/api.md](../api.md).

**MQTT 3.1.1 and 5, auto by default.** The camera's MQTT bridge (`tc100-mqttd`) connects with MQTT 5 and falls back
to 3.1.1 by itself when the broker speaks only 3.1.1 (`MQTT_PROTOCOL=auto` in `mqtt.conf`; `5` or `3.1.1` force one;
the version in use is in the MQTT log: `MQTT connected ... protocol=5`). Mosquitto 2, the Home Assistant Mosquitto
add-on, EMQX, HiveMQ and NanoMQ accept both, so nothing needs to change on the broker; a broker set up for MQTT 5
only works too. Checked with `tests/docker/mqtt5-brokers.sh` (Mosquitto 2 with both versions, Mosquitto 1.4 = 3.1.1
only, NanoMQ): availability, discovery and a command round trip, seen by MQTT 5 and 3.1.1 clients alike.
When the broker refuses the login, Settings -> Integrations shows its code: **4** (3.1.1) or **134** (MQTT 5) = bad
user name or password, **5** or **135** = not authorized (Mosquitto answers a wrong password with 5 / 135 too: check
both the login and the broker's access rules). Other MQTT 5 codes (e.g. 133 client identifier not valid, 138 banned,
159 connection rate exceeded) are shown as they are; the MQTT log gives the reason. A retained message on the command
topic is never run at a reconnection (MQTT 5 asks the broker not to replay it; with 3.1.1 the camera ignores it and
logs how to clear it). The shell bridge (`MQTT_BRIDGE_IMPL=shell`) stays 3.1.1.

---


## Recording on the SD card

Settings → **Recording**:

- **When**: *only while Frigate does not receive the video* (default), *always*, or *on motion*. Frigate is
  recognised by the address entered in Settings → Integrations → Frigate live view (or `REC_CLIENT` in `boot.conf`).
- **Stream**: main (best quality) or sub. The microphone is recorded too (`REC_AUDIO=0` in `boot.conf` turns it off).
- Files: `DCIM/YYYY-MM-DD_HH-MM-SS.mp4` with a `.jpg` thumbnail, 5 minutes each by default, listed in Recordings.
  The oldest are deleted to keep 256 MB free.
- In "offline" mode: recording starts 5 s after the stream stops reaching Frigate. The file begins with the last
  seconds still held in memory, and recording continues 30 s after Frigate is back.

---

## Wi-Fi, passwords, safety

- **Wi-Fi**: `wifi.txt` on the card (`SSID=`, `PASSWORD=`), the wizard, or Settings → Network. In every case the new
  network comes first and the previous ones stay as fallbacks, so a typo does not take the camera off the network.
  An invalid `wifi.txt` becomes `wifi-invalid.txt` with the reason.
- **Country**: Settings → Network → "Country (Wi-Fi rules)" (`WIFI_COUNTRY` in `boot.conf`, e.g. `FR`) gives the
  radio the channels and the transmit power the law of that country allows. Without a country the camera keeps the
  world rules, the most restrictive. Changed at once, without reconnecting.
- **Rescue access point** (on by default, `WIFI_RESCUE=1` in `boot.conf`): only while the Wi-Fi does not work.
  After 10 minutes without Wi-Fi (or holding the reset button 3-7 s) the camera opens its
  own Wi-Fi network named `TC100-<MAC>` with the default fixed password **`tc100rescue`** (also configurable in
  Settings → Network or `boot.conf` `WIFI_RESCUE_PSK`). Join it and open http://10.42.0.1/ to set up your Wi-Fi.
- **Password**: `root` / `pass` on a new installation. The wizard asks for a new
  one; a banner says so until it is changed (Settings → System → Password).
- **HTTPS enabled by default (since 3.2.1)**: the web interface has a login; plain HTTP on port 80 remains available
  without TLS, while `tc100-httpsd` serves HTTPS on port 443 by default (`HTTPS=1`, self-signed certificate; switch off in
  Services or `HTTPS=0`; see [upgrade-3.2/https.md](upgrade-3.2/https.md)), or a reverse proxy can stand in front of it:
  [HTTPS with a reverse proxy](#https-with-a-reverse-proxy). Use it on your own network only and never forward ports
  80, 443, 554, 22 or 21 from the internet (use a VPN to reach the camera from outside).
- **Off by default**: every service that opens something to the network or sends data out is off on a new
  installation (ONVIF, telnet, FTP, MQTT, Ntfy/webhook/Telegram notifications, the
  update check). An updated camera keeps what was switched on before. Exception: the rescue access point and mDNS
  (`<hostname>.local`) are on by default, ensuring the camera remains discoverable and accessible even without prior static IP knowledge.
  The rescue access point only opens while the Wi-Fi does not work, and its default password `tc100rescue` is public: change it in Settings → Network.
- **Remote shell**: SSH (dropbear, same `root` password) is on by default; switch it in Services (`ssh-server`).
  Telnet sends the password in clear: it is **off** by default (Services, `telnet-server`; the "Boot" toggle starts it
  at boot, LAN only, it stops by itself after `REMOTE_SHELL_TIMEOUT_MIN`). An upgraded camera keeps SSH on.
- **Rescue telnet**: when the web interface does not answer, the web server is restarted once; if that does not
  help, a telnet opens on port 23, and closes again once the web interface has been back for two minutes.
- **Offline by design**: the camera makes no outgoing connection except to your MQTT broker, NTP server and syslog
  server, if set.
- **Way back**: a card with `tc100test/c66.img` always starts first; with `RESTAURER.txt` at its root it writes back
  the flash saved before 3.0 (`v3/install/restore-stock.sh`, also usable over ssh). The vendor U-Boot is never written.

---

## HTTPS with a reverse proxy

The camera serves its web interface in plain HTTP on port 80 only. TLS on it would cost seconds of its 400 MHz CPU (core PLL 480 MHz)
per connection, part of its free memory (about 17 MB `MemAvailable` while one client streams, 2026-11-14, see
[known-issues](../known-issues.md)), and give a self-signed certificate that browsers warn about.
HTTPS is done better by a reverse proxy on your network (a NAS, the Home Assistant machine, a Raspberry Pi): it
holds a real certificate and forwards to the camera in HTTP over your LAN.

What the proxy must do:
- forward to `http://CAMERA-IP:80/` and pass the `Authorization` header (the camera's login; proxies do by default);
- **not buffer** the live video: `cgi-bin/live.cgi` is a long fragmented MP4 response (smooth video in the Live view,
  the Image settings and the multi-view), so turn buffering off and allow a long read timeout;
- stay on your network or behind a VPN: the camera's software is not hardened for the internet, HTTPS or not.

Caddy (`tls internal` gives a certificate from Caddy's own authority for a name that only exists at home: install
Caddy's root certificate once on your phones and computers; with a public domain name, remove that line and Caddy
gets a Let's Encrypt certificate):
```
camera.home.lan {
    tls internal
    reverse_proxy 192.168.1.50:80 {
        flush_interval -1
    }
}
```

nginx (also what Nginx Proxy Manager writes; add the two `proxy_*` lines under "Advanced"):
```
server {
    listen 443 ssl;
    server_name camera.home.lan;
    ssl_certificate     /etc/ssl/camera.crt;
    ssl_certificate_key /etc/ssl/camera.key;
    location / {
        proxy_pass http://192.168.1.50:80;
        proxy_buffering off;
        proxy_read_timeout 1h;
    }
}
```

RTSP (port 554, Frigate, VLC) and the camera's own HTTP address keep working as before; the proxy only adds an HTTPS
entrance. HTTPS protects the password between your devices and the proxy; between the proxy and the camera it is
still HTTP, and the camera cannot refuse port 80 to other devices (it has no packet filter, and a home router does not
filter between two devices of the same network). Keep the proxy and the camera on a network you trust (a separate
camera VLAN or Wi-Fi if your router has one) and use the HTTPS address everywhere else.

---


## Screenshots

| | |
|---|---|
| ![Dashboard, dark](../screenshots/dashboard-dark.png) Dashboard, dark theme | ![Dashboard, light](../screenshots/dashboard.png) Dashboard, light theme |
| ![Live view](../screenshots/live-view-dark.png) Live view, dark theme | ![Live, light](../screenshots/live-view.png) Live view, light theme |
| ![Settings, image](../screenshots/settings-image.png) Settings → Image: live tuning | ![Recording](../screenshots/settings-recording.png) Settings → Recording |
| ![Integrations](../screenshots/settings-integrations.png) Settings → Integrations: MQTT and Home Assistant | ![Update](../screenshots/settings-update.png) Update & backup |
| ![Install to flash](../screenshots/settings-install-to-flash.png) Install to flash, from the SD card | ![System](../screenshots/settings-system.png) Settings → System |
| ![Services](../screenshots/tools-services.png) Tools → Services | ![Diagnostics](../screenshots/tools-diagnostics.png) Tools → Diagnostics |
| ![Logs](../screenshots/tools-logs.png) Tools → Logs | ![Search](../screenshots/settings-search.png) Settings search |
| ![Config editor](../screenshots/tools-configeditor.png) Tools → Config editor | ![Dark, French](../screenshots/settings-dark-fr.png) Settings in French |
| ![Phone](../screenshots/dashboard-mobile.png) Dashboard on a phone | ![Phone settings](../screenshots/settings-mobile.png) Settings on a phone |

<sub>Anonymized screenshots generated against the mock server (`192.0.2.x`, test pattern). Interactive preview: [docs/index.html](../index.html).</sub>
Remake them with `python3 src/webui/screenshots/shots.py docs/screenshots` (Playwright, canned answers, no camera needed).


---


## The hardware, and OpenIPC

| | |
|---|---|
| SoC | Anyka **AK3918EV300** (ARM926EJ-S, 64 MB of RAM; `MemTotal` 59436 kB on 6.6 with the encoder pool inside, IPCAM2 2026-10-30; `MemAvailable` while streaming: see [known-issues](../known-issues.md)) |
| Image sensor | Silicon Optronics **JX-F23** (1080p, MIPI) |
| Wi-Fi | Realtek **RTL8188FU** (USB; mainline `rtl8xxxu` on 3.0) |
| Flash | 8 MB SPI NOR, 4 KB erase blocks |
| Board marking | **WVC3310S2_V5.0** |
| Vendor software | U-Boot, Linux 3.4.35, uClibc 0.9.33.2, TECKIN firmware V1.1.41 |

### Flash layout of 3.0 (8 MiB, 4 KiB sectors)

| Partition | Offset | Size | Content |
|---|---|---|---|
| `boot` | 0x0 | 228 KiB | vendor U-Boot, never written |
| `kernel` | 0x39000 | 2 MiB | Linux 6.18 / 6.6 uImage (about 1.9 MiB) |
| `mac` | 0x239000 | 4 KiB | radio data, never written |
| `env` | 0x23a000 | 4 KiB | U-Boot environment: the 3.x start commands are added once, from the stock firmware; read-only for Linux 6.18 / 6.6 |
| `initrd` | 0x23b000 | 2 MiB | xz initramfs, padded to 2,012,654 bytes |
| `stack` | 0x43b000 | 3.57 MiB (F6; 2.7 MiB before) | squashfs (xz) of the free user space |
| `vendor` | 0x7ce000 | 128 KiB (F6; 1 MiB at 0x6ee000 before) | squashfs of this camera's sensor tuning (`isp.conf`, ~12 KB; zero vendor libraries since 3.0.1-rc35) |
| `cfga`, `cfgb` | 0x7ee000, 0x7f7000 | 36 KiB each | settings slots |

`initrd` + `stack` + `vendor` are exactly the stock partitions A, B and C.

**[OpenIPC](https://openipc.org)** is the reference open firmware for IP cameras. This project is not OpenIPC, but it
uses and contributes to its work:

- The camera was identified with OpenIPC's [ipctool](https://github.com/OpenIPC/ipctool). The board was unknown to
  OpenIPC's database, and the report is public:
  [OpenIPC camera report r-rxh32hs4](https://openipc.org/cameras/report/?id=r-rxh32hs4) (hardware, boot log, flash
  map, boot chain, U-Boot SD recovery, Wi-Fi interfaces, vendor media API).
- The flash design follows OpenIPC's approach: a small read-only system, settings in their own partition, and
  nothing that needs the cloud.
- Anyone porting OpenIPC to the AK3918EV300 can reuse the Linux 6.6 patch series
  ([patches/kernel-6.6/series](../../patches/kernel-6.6/series/README.md)), the encoder driver and `src/libakuio`.

Notes, hardware facts, status and how to build: [README.md](README.md).


---


## How it works

- **Kernel**: Linux 6.18 LTS (default since `3.5.0`, `patches/kernel-6.18/series/`, `v6.18.67` with WireGuard and DCE) and matching Linux 6.6 LTS series (`patches/kernel-6.6/series/`, `v6.6.164`), pinned in `.github/ci-pins.sh`: CPU, interrupts, timer, console, SD card, USB host,
  Wi-Fi (mainline `rtl8xxxu`, access point included), GPIO, I2C, watchdog, audio, **video** (V4L2 driver for the
  JX-F23 sensor and the ISP), the hardware video encoder (`ak39_venc`) and a SPI NOR driver that can write. CI builds
  it on every push.
- **Video**: H.265 (1080p / 720p), H.264 (1080p / 720p / 640x360) and JPEG are 100% free code (`src/h265enc/freeenc.h`,
  `src/jpegenc`, `src/libakuio`) driving the hardware encoder directly without any proprietary vendor library.
  **`tc100_rtsp`** (`src/tc100rtsp`, compiled against `musl` libc) is the single video process (~720 KB RAM): RTSP
  server, web pictures, image tuning, privacy masks, OSD, motion with zones, direct ALSA audio and the MP4 recorder.
- **User space**: our Buildroot base (`musl`, busybox) in an xz initramfs, the 100% free user space in a squashfs
  (`v3/build-stack.sh`), the web interface (Pico CSS) served by busybox httpd behind `httpfront`. Only the sensor's
  register table (`isp.conf`, ~12 KB) is kept in the `vendor` partition; zero vendor `.so` libraries or uClibc
  binaries are copied or loaded.
- **Boot**: U-Boot starts the SD card's `tc100test/c66.img` when there is one, otherwise the flash system
  (`flashboot`), otherwise the stock firmware. `v3/autorun-linux66.sh` starts the services.
- **Settings** live in two alternating flash slots (`cfga` / `cfgb`, `cfg-persist`), so a power cut during a save
  keeps the previous settings.
- **MQTT**: `tc100-mqttd` (`src/mqttd`, `MQTT_BRIDGE_IMPL=c` and `MQTT_DISCOVERY_IMPL=c` by default) handles the
  persistent MQTT connection and publishes all 49 Home Assistant discovery entities in a single C burst; `scripts/mqtt-bridge.sh`
  remains available as a fallback.
- Platform notes and bugs fixed during the bring-up: [docs/known-issues.md](../known-issues.md). HTTP API:
  [docs/api.md](../api.md).

---


## Memory watch

`scripts/memwatch.sh` (called by `health-snapshot.sh` at every stability sample, every 5 minutes; `MEMWATCH=1` in
`boot.conf`, `0` = nothing is written) logs enough memory data to tell a kernel leak from benign growth. It measures
only; nothing is changed or freed (except the optional daily drop_caches below).

- **Where:** next to `stability.csv`: `/mnt/sd/logs/` when a card is mounted read-write, else `/mnt/log/` (RAM in flash
  mode, never the flash; lost at reboot). Rows wait in `/tmp/log/memwatch.pending` and are written once an hour and at the
  stop of the health snapshot (a power cut loses at most the last hour).
- **`memory.csv`:** one row per sample, 26 columns, about 140 bytes: `timestamp,uptime_s,kind,MemTotal,MemFree,
  MemAvailable,Active_file,Inactive_file,Active_anon,Inactive_anon,Unevictable,Shmem,SReclaimable,SUnreclaim,
  KernelStack,PageTables,Percpu,VmallocUsed,CmaFree,AnonPages` (KB, from `/proc/meminfo`), then `nr_free_pages,
  nr_free_cma,compact_stall,compact_fail,cma_alloc_success,cma_alloc_fail` (from `/proc/vmstat`; a field the kernel does
  not have is empty). `kind` is `boot` (the first sample after 10 minutes of uptime: the baseline), `sample`, `hourly`,
  or `drop` (see below). Cap: 1008 rows in RAM (3.5 days, about 140 KB), 2016 rows on the card (7 days, about 280 KB);
  `MEMWATCH_MAX_ROWS` overrides.
- **`memory-hourly.csv`:** one row per hour, about 250 bytes: `tcp_inuse,tcp_orphan,tcp_tw,tcp_mem` (`/proc/net/sockstat`),
  `tmp_used_kb,mnt_used_kb,var_used_kb` (`df -k`), `open_deleted` (open files whose name was deleted),
  `threads` (all kernel scheduling entities, the total of `/proc/loadavg`), `rx_urb_alive,tx_urb_free` (the
  `/sys/module/rtl8xxxu/parameters/` counters of patch 0020; empty if the driver is not loaded), `rtsp_restarts` (the
  restart count of `rtsp-h26x` counted by the health snapshot; `tc100_rtsp` has no cheap connect counter, so connects
  are not logged), `buddyinfo` (`/proc/buddyinfo` as `Zone:n0/n1/...`, free blocks per order). Cap: 168 rows in RAM
  (7 days, about 42 KB), 720 on the card. The last seven columns are the **failure totals of `tc100_rtsp`** since boot
  (below); they are empty when `/tmp/tc100_rtsp.counters` does not exist, and an older file keeps its rows (the header on
  top is replaced by the current one, the old rows have fewer columns).
- **Failure totals of the video server (`[failcount]`):** the video log is capped (2-4 h), so it cannot say "0 pictures
  failed over 24 h". `tc100_rtsp` counts, since boot, `starts` (process starts: a restart adds 1), `pic_fail` (every
  encoder call that gave no picture, main and sub stream), `enc_reopen` (encoder closed and opened again after 5 failures
  in a row), `cap_stall` (exits after `RTSP_CAPTURE_STALL_S` without a frame), `dq_err` (`VIDIOC_DQBUF` errors other than
  EAGAIN / EINTR), `sub_off` (sub stream switched off after an open or frame failure) and `exit3` (every exit with
  status 3, the watchdog starts it again). They are the last seven fields of the 5-second `STAT` line (the totals, not
  the last interval; the earlier fields did not move) and the one line `/tmp/tc100_rtsp.counters`
  (`starts=2 pic_fail=0 ...`, RAM, rewritten by temp + rename only when a STAT tick finds a change, and at exit; read
  again at start, so the totals survive a restart of the process and are lost at reboot: the uptime is the window).
  `memory-hourly.csv` copies them every hour, so a multi-day run is read from `/mnt/sd/logs` (`MEMWATCH=0` stops that
  copy, not the file). `stability.csv` keeps its five columns. `RTSP_COUNTERS=<file>` moves the file (tests).
- **Daily drop_caches pair:** `MEMWATCH_DROP_HOUR=4` in `boot.conf` (empty = off, the default): at the first sample of
  04:xx the script writes a `drop` row, runs `sync; echo 3 > /proc/sys/vm/drop_caches; sleep 5` and writes a second
  `drop` row (before, then after). It re-reads files through the polled SPI driver (a CPU burst), so it is for a
  measurement run only.
- **Cost:** a `while read` over `/proc/meminfo` and `/proc/vmstat` per sample and the one `sh` that runs the script; an
  hour adds one `df`, one `ls | grep` and one write.

**Reading it.** `unaccounted = MemTotal - (MemFree + Active_file + Active_anon + Inactive_file + Inactive_anon +
Unevictable + SReclaimable + SUnreclaim + KernelStack + PageTables + Percpu + VmallocUsed)`. Plot each column against
`uptime_s`, ignoring the first hour (warm-up) and the rows around a video restart (`CmaFree` moves with it).

| Observation | Meaning |
|---|---|
| Shmem rises, then flattens | logs (benign) |
| SReclaimable rises, reset by drop_caches | dentries (benign) |
| SUnreclaim rises linearly | slab leak |
| "unaccounted" rises with CmaFree flat | page leak |
| CmaFree falls without a video restart | CMA leak |
| KernelStack or PageTables rise | process leak |

If `SUnreclaim` is the one that grows, the next step is an SD test kernel with `CONFIG_SLUB_DEBUG` (`/proc/slabinfo`).
Test status: `docs/linux-port/test-queue.md` MEMWATCH.

**Night bit rate (`nightceil.csv`, NIGHT-CEIL, 2026-11-25):** `tc100_rtsp` writes, in the same directory, one row 5 s
after its start and after each day / night change (`kind=switch`, `entered=start|switch`), one every 10 min of one mode
(`kind=sample`: mean main bit rate, min / max total gain) and one at its stop (`kind=stop`), with the total gain, AE
luma and exposure, the NR / sharpness / contrast offsets, 3D-NR and its overflow count, the capture rate and the main
encoder's budget, VBR QP and rate in force. Rows wait in RAM (appended hourly, at once after a switch, and at stop); cap
504 rows in RAM, 2016 on the card. `RTSP_NIGHTCEIL_LOG=0` in `rtsp.env` turns it off. Columns and reading:
`test-queue.md` NIGHT-CEIL-AUTO. The night setting beside it: `RTSP_NIGHT_KBPS` (night ceiling, **900 kbit/s by default
since 3.0.2-rc8**, 0 = off; the rate in force is the lower of it and ABR's) and `RTSP_NIGHT_VBR_QP_ADD` (night VBR
quality QP + N, off by default), same entry and NIGHT-KBPS-DEFAULT.

---


## Where it comes from

Licence: the code of this project is under the GNU General Public License version 2 ([LICENSE](../../LICENSE)), like the
Linux kernel and the vendor GPL sources it derives from. Third-party code keeps its own licence. Full list of projects
and licences: [CREDITS.md](../../CREDITS.md).

- **The original hack.** This project began in February 2026 as a copy of
  [TECKIN-TC100-Anyka-AK3918-camera-hacks](https://github.com/ThatUsernameAlreadyExist/TECKIN-TC100-Anyka-AK3918-camera-hacks)
  by **ThatUsernameAlreadyExist**: an SD card that takes over the camera through the vendor's factory test hook
  (`wifitest/`), without changing the firmware, and gives it RTSP, a web interface, FTP and telnet instead of the
  cloud app. The 3.0 install still enters through that hook, and a few of its tools (`bin/`) are still used.
  Thanks to its author, and to the earlier Anyka camera hacks it built on.
- **OpenIPC.** [OpenIPC](https://openipc.org) is the model for where this project went: the flash design and the
  layout of the web interface ([OpenIPC web interface](https://openipc.org/web-interface)).
- **Evolution & milestones**: Early iterations (1.x / 2.x on vendor kernel 3.4) established initial Home Assistant /
  Frigate integrations and web UI tooling before the complete transition to the modern, mainline Linux 6.6 LTS architecture
  (3.x). Full development history is documented in [CHANGELOG.md](../../CHANGELOG.md).

---


## Repository structure

```
VERSION             Firmware version
patches/kernel-6.6/ Linux 6.6 patch series (series/), kernel config
v3/                 3.0 system: boot script (autorun-linux66.sh), initramfs and user space builders, Buildroot base
  install/          SD card install hook, flash install and update, way back to the stock firmware
  linux66-sd/       Glue between the web interface and the free stack, flash writer (flashw), settings slots
  dev/              Bench helpers for a test camera (try-rtsp.sh, aec-measure.sh, aec-probe.py, vi_gphys_probe.c: VI-GPHYS kernel check, in the CI test pack only), not called by the boot or the web UI
  buildroot/package/mbedtls4/  3.5.0-dev: Mbed TLS 4.1.2 package (replaces Buildroot's 3.6)
src/tc100rtsp/      tc100_rtsp: RTSP server, recorder, pictures, motion, sound level, two-way audio, live MP4
src/libakuio/       Free replacement for the vendor encoder-memory library
src/jpegenc/        Hardware JPEG encoder
src/h265enc/        Free hardware H.265 / H.264 encoder (freeenc.h, listgen.h, worktab.h) built into tc100_rtsp
src/common/         Headers shared by the musl programs (priv_drop.h, tc100_tls.h: the Mbed TLS PSA wrapper)
src/fetch/          tc100-fetch: the only HTTP(S) client (also installed as /mnt/bin/curl since 3.5.0-dev)
src/httpsd/         tc100-httpsd: HTTPS on port 443
src/httpfront/      Front for busybox httpd (redirects /, one connection per request, local-network filter)
src/ispflip/        isp_flip: picture flip / mirror through the ISP (called by bin/setconf)
src/logfwd/         tc100-logfwd: filtered, rate-limited forwarding of the local log to a remote syslog
src/mdnsd/          tc100-mdnsd: answers <hostname>.local (mDNS), optional DNS-SD records
src/mqttd/          tc100-mqttd: the MQTT connection and HA discovery in C (default, MQTT_BRIDGE_IMPL=c)
src/netacl/         libnetacl: local-network-only filter for musl programs (busybox telnetd / ftpd)
src/onvifd/         tc100-onvifd: free ONVIF daemon (discovery, Device / Media / Media2, backchannel)
src/qrscan/         tc100-qrscan: QR-code decoder of the Wi-Fi provisioning by QR code (quirc vendored in quirc/, scripts/qr-wifi.sh)
src/rwconf/         rwconf: reads and writes keys of the INI-like config files (free replacement of the 2.x binary; built in CI)
src/supervisord/    tc100-supervisord: day/night, reset button and sound detection loops in one process (SUPERVISOR_IMPL=c)
src/musl.mk         Build flags of the musl programs (HARDEN=1 default: stack protector, full RELRO; HARDEN=0 without)
src/ssp-freestanding.h  Stack canary of the freestanding programs (httpfront, tc100-mdnsd, isp_flip), from AT_RANDOM
src/webui/          Web UI sources: index/ (main script, built by src/webui/build-index.sh), i18n check, CSS and minify build, screenshots
src/whep/           tc100-whep: WebRTC (WHEP) gateway behind whep.cgi
www/                Web interface (Pico CSS); www/cgi-bin/ are shell CGIs
  i18n/             UI dictionaries, one per language (fr, es, de, pt, zh; English is in the page); language list in www/scripts/i18n.js
  manifest.webmanifest, icons/  PWA manifest and icons (generated by src/webui/make-icons.py)
scripts/            Daemons and tools (wifi-txt.sh, wifi-rescue.sh, mqtt-bridge.sh, timelapse.sh…)
  action.d/         The web commands of www/cgi-bin/action.cgi, one file per group
controlscripts/     Services, started and stopped from the web page
config/             Templates (*.dist) and the services started at boot (config/autostart/)
bin/                busybox (SD hook), isp_flip, tc100-logfwd, setconf, telegram;
                    rwconf is built in CI from src/rwconf
lib/                libnetacl-musl.so (local-build copy); origins: CREDITS.md
sounds/             Audio clips
tests/              python3 -m unittest discover -s tests; node --test tests/*.test.js
  fuzz/             Fuzz targets (httpfront, httpsd, mdns, mqttd, onvif, rtsp, whep) with seeds, dictionaries and run.sh
docs/               API, known issues, screenshots; docs/linux-port: the Linux 6.6 port, install, status
  ha/               Home Assistant: AI vision blueprint (tc100-ai-vision.yaml) and its guide
  linux-port/upgrade-3.5/  Notes of the 3.5.0 roadmap (mbedtls4.md, r3-clips-failover-ota.md)
```

Live configuration with secrets (`config/mqtt.conf`, `config/user.pwd`, `wpa_supplicant.conf`) is never in git; only
the `*.dist` templates are.

### Scripts index

One line per script, from its header comment (the full list is `ls scripts controlscripts`).

Daemons and services (`scripts/`):
- `supervisor.sh`: day/night, reset button and sound detection loops (sourced by `controlscripts/auto-night-detection`, `button-actions`, `sound-detection`; `SUPERVISOR_IMPL=c` runs them in `tc100-supervisord`).
- `service-watchdog.sh`: one check of one service per call (the body of the former loop).
- `service-switch.sh`: one switch per service (sourced, no fork): the settings key that turns the service on.
- `presence-mode.sh`: presence profiles, explicit presets over the existing settings.
- `detection-monitor.sh`: polls the motion state every 3 s (tc100_rtsp holds `/tmp/rec_control` for 8 s after motion).
- `detectionOn.sh` / `detectionOff.sh`: user hooks run when motion starts / stops (source the custom motion configuration, persist the event).
- `tamper-detect.sh`: lightweight camera tampering and occlusion detector (lens covered, sprayed, sudden total occlusion).
- `telegram-bot-daemon.sh`: Telegram bot (long polling; JSON answers read with `jsonflat.awk`).
- `event-logger.sh`: JSON event logging framework (sourced: `log_event <level> <category> <message>`).
- `update-check.sh`: secure HTTPS check for new releases on GitHub (only with `UPDATE_CHECK=1`).
- `update_timezone.sh`: sourced; sets and exports `TZ` from `/mnt/config/timezone.conf`.
- `capability-check.sh`: boot-time probe of the shell tools the firmware depends on (behaviour, not presence).
- `boot-milestones.sh`: records startup timings from `/proc/uptime` (`boot-milestones.sh <name> [details]`).

Wi-Fi and network:
- `wifi-signal.sh`: the one reader of the Wi-Fi signal (sourced: `wifi_signal_read` sets `WIFI_DBM`).
- `wifi-aim.sh`: aims the camera without a screen (blue front LED, for `WIFI_AIM_SECONDS` after boot, `WIFI_AIM=1`).

Controlscripts (`controlscripts/`, started and stopped from the web Services page; each has `start`, `stop`, `status`, `restart`):
- `front-led`: the front LED (`FRONT_LED` in `boot.conf`).
- `red-led`: the red LED (`RED_LED` in `boot.conf`).
- `ir-led`: the infrared LEDs.
- `ir-cut`: the IR-cut filter (`ir_cut on` / `off`).
- `black-white`: black and white (night) picture; also switches the automatic night mode off.
- `timelapse`: 3.5.0-dev, SD card timelapse (`scripts/timelapse.sh`, `config/timelapse.conf`).
- `button-actions`: reset button, held 3 to 7 s = Wi-Fi access point for rescue, 8 s = reboot, 20 s = back to the built-in code and reboot.
