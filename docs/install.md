# Installation guide

For camera owners, no programming needed. Français : [install.fr.md](install.fr.md). Back to the [README](../README.md).
Known problems: [known-issues.md](known-issues.md). Technical details of the install:
[linux-port/install-3.0.md](linux-port/install-3.0.md).

Each step says **what to do**, **what you should see**, and **what to do if not**.

Contents: [1. What you need](#1-what-you-need) · [2. Download and prepare the card](#2-download-and-prepare-the-card) ·
[3. First start (trial mode)](#3-first-start-trial-mode-only-the-boot-settings-are-changed-after-a-backup) ·
[4. Setup wizard and password](#4-setup-wizard-and-password) · [5. Check that it works](#5-check-that-it-works) ·
[6. Install into the camera, update later](#6-install-into-the-camera-update-later) ·
[7. The way back](#7-the-way-back-to-the-original-firmware) · [8. Troubleshooting](#8-troubleshooting) ·
[9. Where to ask for help](#9-where-to-ask-for-help)

---

## 1. What you need

- **Step 0 (recommended if unsure of your camera variant):** run `tc100-<version>-inventory.zip` first (about 2 minutes,
  100 % read-only: writes `tc100-inventory.txt` to the card without modifying the camera) and open a *Hardware inventory*
  issue if it is not yet supported.
- A **TECKIN TC100** (TECKIN Click) camera. The tested cameras (TC100, and the TECKIN TS100 in trial mode) are listed in
  [compatibility.md](compatibility.md) ([hardware variants](hardware-variants.md) for the board details). The card checks the camera first and writes nothing to a camera it does not
  recognise.
- A **microSD card of 32 GB or less**, formatted **FAT32**. Cards larger than 32 GB usually come as exFAT: format them
  FAT32 first (Rufus or `guiformat` on Windows, Disk Utility with "MS-DOS (FAT)" on macOS).
- A **computer** with a card reader, to copy files. Nothing to install on it.
- The camera on its power supply, within reach of your Wi-Fi. Know your Wi-Fi name and password.
- About 20 minutes the first time.
- Optional but wise: a **second microSD card** for recordings later (see step 6).

## 2. Download and prepare the card

1. **Download** `tc100-<version>-sd.zip` from the
   [releases page](https://github.com/morgeek/TECKIN-TC100-Anyka-AK3918/releases) (`MD5SUMS.txt` and `SHA256SUMS.txt`
   list the checksums). The release also holds `tc100-<version>-update.tar` (the signed package, for later updates from the web page; ignore
   `-update-unsigned.tar`, the same build before signing) and
   `tc100-<version>-inventory.zip` (only reads what your camera is made of).
2. **Format the card FAT32** (see step 1).
3. **Unzip the package into the root of the card.** On Windows, "Extract all" proposes a folder name: remove it.
4. **Set up Wi-Fi (if needed):** `wifi.txt` is already shipped at the root of the card. Fill in `SSID=` and `PASSWORD=`
   if the camera has never joined your Wi-Fi or to switch networks (left untouched with empty values, it is ignored).
   A camera that already knows your Wi-Fi (TECKIN app, or a previous version) keeps its network (in SD trial mode on a
   camera already running 3.x, the card falls back read-only to the flash Wi-Fi when `wifi.txt` is left empty).
5. **Trial mode (recommended for the first time):** rename `ESSAI.txt.example` to `ESSAI.txt` (or create an empty file
   named `TRIAL.txt`) at the root of the card. **Always safely eject the card** before removing it from your computer.

**What you should see:** the card shows directly the folders `wifitest`, `tc100test`, `tc100-3`, `www`... along with
`wifi.txt`, `ESSAI.txt.example`, and `00-LISEZ-MOI-READ-ME.txt` (the same steps in French and English).

**If not:** if you see one folder (for example `tc100-...-sd`) holding them, move its content up to the root of the card.
Not sure the camera is supported? Use `tc100-<version>-inventory.zip` instead (same steps; it only writes
`tc100-inventory.txt` to the card) and send that file with a *Hardware inventory* issue.

## 3. First start (trial mode: only the boot settings are changed, after a backup)

1. With the camera **switched off**, put the card in, then power it on.
2. **Leave it plugged in. Do not unplug it during the first two minutes.**

**What you should see:**
- **Blue LED blinking** for about 2 minutes: the camera saves a copy of its whole memory to the card
  (`tc100-3/backup/flash-stock.bin`: this is your way back), then restarts on the new firmware **from the card**.
- About a minute later, a **short chime**. In trial mode the firmware runs from the card only (and writes a privacy-safe
  hardware summary to `tc100-3/tc100-trial-report.txt` on the card after ~35 s, useful when testing a new camera
  revision; from 3.2.3, a compatibility report `tc100-3/compat-report.txt` follows about two minutes after the start,
  see [compatibility.md](compatibility.md)). The firmware itself is not written to the camera's memory: take the card out and restart, and the camera starts its previous firmware.
  (At the very start, one small entry is added once to the camera's boot settings so that it looks at the card first; the
  bootloader itself is never written.)
- Trial mode (`ESSAI.txt` / `TRIAL.txt`) is also more permissive for safe testing on unlisted U-Boot or 8 MiB flash chips
  while blocking automatic flash writes (`tc100-3/FORCE-TRIAL`).
- Without the `ESSAI.txt` file the camera goes on by itself to install into its flash (step 6): blue LED blinking again for
  about 10 minutes, then a chime. Do not unplug it.

**If not:**
- *Nothing happens, no blue LED:* the files are not at the root of the card, or the card is not FAT32. Redo step 2.
- *Red LED on:* the camera stopped; either nothing was changed, or it runs the new firmware from the card with its flash not written. Read `tc100-3/STATUS.txt` on the card from a computer.
  "Not a TC100 variant the firmware knows" means the camera was left untouched: send `tc100-inventory.txt` in a
  *Hardware inventory* issue.

## 4. Setup wizard and password

1. Open **https://tc100/** (HTTPS is enabled by default since 3.2.2: accept the browser's self-signed certificate warning
   once, or use plain `http://tc100/`). If that does not work, use the camera's address from your router's device list;
   it is also written in `tc100-3/ADRESSE.txt` on the card. **To get rid of that warning** for good, import a certificate
   of your own (from a local certificate authority or Let's Encrypt) in *Settings -> Update & backup -> HTTPS
   certificate*: choose the PEM certificate chain (server certificate first, at most 5 certificates) and its PEM private
   key (RSA 2048-4096 or EC P-256 / P-384, no passphrase, 32 KB at most). The camera checks the pair before it changes
   anything (the key must match the certificate, which must not be expired and must allow a TLS server), keeps the key in
   its settings only (readable by the system only, never shown again), and restarts the HTTPS server; the card shows the
   subject, issuer, validity and SHA-256 fingerprint, and warns 30 days before the expiry. *Revert to the camera's own
   certificate* undoes it. Until you import one, nothing changes. The certificate must name the address you type in the
   browser (`tc100`, the camera's IP or its DNS name), and it is not renewed by the camera: import the new one before the
   old one expires (an expired one is replaced by the camera's own).
2. Sign in as user `root`. The **default password is public and is given in the first file of the zip**
   (`00-LISEZ-MOI-READ-ME.txt`) and in the release notes (in SD trial mode on a camera already running 3.x, the
   card uses this default password until changed, not the flash password).
3. The **setup wizard** starts. Its steps:
   - **Language and Wi-Fi**: keep the current Wi-Fi or give another network.
   - **Integration profile**: *Standalone*, or *Frigate + Home Assistant* (recommended if you use them).
   - **Camera password**: **choose your own password** (one password for the web page, RTSP, FTP and ssh; at least 4
     characters, no spaces or quotes). Leaving it empty or keeping `pass` is refused by the wizard guard.
   - **Frigate and Home Assistant** (only with that profile): MQTT broker address, port, optional user and password,
     optional Frigate address.
   - **Recording on the SD card**: when Frigate stops receiving the video (recommended), always, or off.
   - **Run without the SD card** (only when running from the card): *Install into the camera now* or *Not now*.
   - **Summary**, then **Apply and start**.
4. Write your new password in a password manager. Never put it in a public post or an issue.

**What you should see:** "Configuration applied", then the page reloads and asks you to sign in with the new password.

**If not:** a red message under the password means it is too short or contains a forbidden character. If you chose the
Wi-Fi step wrongly and lose the camera, see the Wi-Fi item in [troubleshooting](#8-troubleshooting). You can restart the
wizard later (*Restart setup wizard* in Settings).

> While the default password is active, the dashboard shows a red **"Security: default password"** banner. It goes away
> when you change the password in Settings → System → Password.

## 5. Check that it works

- **Web page:** the Dashboard shows the live picture (in trial mode the first picture may take a moment). The *Live view*
  page and *Multi-View* show it too.
- **RTSP:** open this address in VLC (Media → Open Network Stream), with user `root` and your password:
  - main stream: `rtsp://CAMERA-IP:554/video0_unicast`
  - sub-stream: `rtsp://CAMERA-IP:554/video1_unicast`
- **Frigate:** Live view → More tools → Diagnostics gives a configuration to paste. It never holds the camera password:
  set the `FRIGATE_RTSP_PASSWORD` variable in Frigate's environment. Give every camera its own name (Settings → Network →
  Hostname).
- **Home Assistant:** with the MQTT profile, the camera appears by itself through MQTT discovery (MQTT 5 or 3.1.1,
  chosen by itself: any current broker works, including the Home Assistant Mosquitto add-on).
- **ONVIF (UniFi Protect, Synology, Blue Iris, go2rtc...):** turn ONVIF on in *Settings → Services*, then add the
  camera using `CAMERA-IP`, ONVIF port `8081`, user `root` and your password (verified with UniFi Protect).

**If not:** no picture in VLC: check the address, the password, and that the camera and the computer are on the same
network. A slow page for a few seconds is normal on this single-core camera. More in [troubleshooting](#8-troubleshooting).

## 6. Install into the camera, update later

**Why install?** In trial mode the firmware runs from the card, so it stops if the card is removed and **web updates are
not possible**. Installing writes it into the camera's own memory: the camera then runs without the card (the card is
only for recordings) and updates from the web page.

**What is written, and what never is.** Written: the kernel, the free system, this camera's small sensor tuning file
(`isp.conf`, about 68 KB, taken from your camera; no proprietary vendor libraries are copied or needed), and the settings area. **Never written:** the bootloader (U-Boot), the radio
data (`mac`). Each part is saved to the card first and read back after writing.

**How to install:**
- Without `ESSAI.txt`, the card installs by itself after the checks (step 3). Nothing to click.
- In trial mode, choose *Install into the camera now* in the wizard, or later go to **Settings → Update & backup → Install
  to flash (run without the SD card)** and press **Install to flash and restart**. It takes about 6 to 10 minutes. **Do
  not unplug the camera.**

**What you should see:** a chime, then the web page again. The card is no longer needed to start the camera.

**If not:** red LED and `tc100-3/STATUS.txt` giving the reason: nothing was changed in the flash, the camera runs from the
card and the web page can retry. An install that is interrupted (power cut) leaves the flash unable to start: keep the
card, it starts the camera again and *Install to flash* writes everything again.

**Recordings after the install.** A card that still holds the install files (`wifitest`, `uImage`...) is **refused for
recording** (it would make the stock firmware boot from it). Keep the install card as your way back, and use a second
card for recordings (FAT32 or exFAT). Insert it with the camera switched off: a card inserted while it runs is not
detected.

**Updating later (no SD card needed):**
1. Download `tc100-<version>-update.tar` (not `-update-unsigned.tar`) from the [releases page](https://github.com/morgeek/TECKIN-TC100-Anyka-AK3918/releases)
   (`SHA256SUMS.txt` and `MD5SUMS.txt` list the package checksums).
2. Open **Settings → Update & backup → Firmware update**, press **Choose...**, pick the file, then **Upload & check**
   (the page shows the package signature status: *Signed*, *Unsigned: accepted (warning)*, or *Refused*).
3. When the check passes, press **Install & reboot**. Wait for the camera to restart (several minutes). Do not unplug it.

Your settings are kept. Take a **Full backup** (same page) before big changes.

**If it refuses:** "Running from the SD card (trial)": install into the flash first. "Not enough free memory": put a FAT32
card in the camera and upload again. An update interrupted midway needs the card, as above.

## 7. The way back to the original firmware

Keep the card and its `tc100-3/backup/flash-stock.bin` (never share it: it is a copy of your camera's memory).

1. Power off, take the card, put it in a computer.
2. Rename `tc100test/c66.img.installed` to `c66.img`.
3. Create an empty file `RESTAURER.txt` (or `RESTORE.txt`) at the root of the card.
4. Card in the camera, power on. The blue LED blinks about 10 minutes while the camera writes its original firmware back,
   then it restarts into it. **Do not unplug it.**
5. Take the card out.

If you only tried the firmware in trial mode, just take the card out and restart. The restore refuses a copy that does not
match your camera, and the bootloader is never touched. **This restore has not been run on a camera yet:** keep your own
copy of `flash-stock.bin` on a computer as well.

## 8. Troubleshooting

| Problem | What to do |
|---|---|
| **Camera not found on the network** | Wait 15 minutes the first time. Try `https://tc100/` (accept the self-signed certificate warning once) or `http://tc100/`, then the address from your router's device list or `tc100-3/ADRESSE.txt` on the card. Browsers or networks that do not resolve names: use the IP address. |
| **Wi-Fi does not connect** | Check `wifi.txt` (two lines, exact spelling; an invalid file is renamed `wifi-invalid.txt` with the reason). After 10 minutes without Wi-Fi, or with the reset button held 3 to 7 seconds, the camera opens its own **rescue Wi-Fi** `TC100-<MAC>` (its default password is in `00-LISEZ-MOI-READ-ME.txt`). Join it and open `http://10.42.0.1/` to enter your network. Settings → Network also has a country setting for Wi-Fi rules. |
| **Set the Wi-Fi with a QR code (3.5)** | On a phone, open the Wi-Fi settings and *Share* the network: it shows a QR code. Hold the reset button 3 to 7 seconds (the camera beeps once: it listens for 60 seconds, and the rescue Wi-Fi opens too), then show the QR code to the lens at 20 to 40 cm, screen brightness up, in a lit room, filling the phone screen. Two beeps: code read, the camera joins the network; a low beep: refused or no connection within 60 seconds, the previous settings are back. A new camera with no Wi-Fi configured also listens 60 seconds at each start (and again after 5 and 30 minutes). Only WPA/WPA2 networks with a password (open and WPA3-only networks are refused; 2.4 GHz only). Delete the QR screenshot afterwards: it is the password. `QR_WIFI=0` in `boot.conf` turns it off. |
| **Nothing happens at the first start, no blue LED** | Files not at the root of the card, or card not FAT32. |
| **Red LED on** | Read `tc100-3/STATUS.txt` on the card. Details in steps 3 and 6. |
| **Card refused for recording** | The card carries boot files (`wifitest`, `uImage`, `root.sqsh4`...). Use another card for recordings, or a card without them. |
| **Red banner "Security: default password"** | Change the password: Settings → System → Password. |
| **Slow first start or slow pages** | The first start takes 15 minutes in all with the install. In normal use, some pages take a few seconds on this single-core camera. In the first minute after a boot the network may not answer yet. |
| **Safe mode** | After 3 runs in a row that ended within 5 minutes (crash, watchdog), the next start only brings up Wi-Fi, the web page, ssh and the reset button; no video or MQTT. The Information page says "SAFE MODE". Use the web page to update or fix the cause, then restart once the camera has run 5 minutes. Restarts from the web page or the reset button do not count. |
| **Camera does not come back after an update** | Start it with the install card (without `ESSAI.txt` if you want to reinstall) and use *Install to flash*. |
| **Something else** | See [known-issues.md](known-issues.md), then ask (next section). |

## 9. Where to ask for help

- Read [known-issues.md](known-issues.md) and the [README](../README.md).
- Open an issue at <https://github.com/morgeek/TECKIN-TC100-Anyka-AK3918/issues/new/choose>. Say what you did, what
  you saw, the firmware version (Information page) and, if you can, the end of `tc100-3/STATUS.txt`.
- **Never post** your password, your Wi-Fi password, MQTT or RTSP credentials, or `tc100-3/backup/flash-stock.bin`.
