# Hardware variants and board profiles

The 3.0 firmware only writes to the flash of a camera it recognises. Cameras sold as TECKIN TC100 may differ from
the one it was developed on (sensor, Wi-Fi chip, flash chip, U-Boot), so each one is checked against the **board
profiles** in `v3/board/*.conf` before anything is written.

## Known variants

| Profile | Sensor | Wi-Fi (USB id) | Flash | U-Boot | Status |
|---|---|---|---|---|---|
| `tc100-f23-rtl8188fu` | SOI JX-F23, MIPI 2 lanes (id 0xf23) | Realtek RTL8188FU (0bda:f179) | Standard 8 MiB / 4 KiB SPI NOR (`xm25qh64a`, `w25q64*`, `gd25q64*`, `mx25l6405d`, `en25qh64`, `zb25vq64`) | 2013.10.0-AK_V3.0.05 | author's two cameras (`xm25qh64a`, V1.1.41) validated; standard 8 MiB chips supported by Linux 6.6 `spi-nor` |

Your camera is not in the table, or you do not know? Send its inventory (below): it changes nothing in the camera.

### Community-reported variants (work in progress on `main`)

| Source | Hardware summary | U-Boot MD5 | Status |
|---|---|---|---|
| [Issue #17](https://github.com/morgeek/TECKIN-TC100-Anyka-AK3918/issues/17) (`alancharman`, Amazon UK Dec 2020) | TC100 (`2AQNX-TC100`): JX-F23 (`0xf23`), RTL8188FU, XM25QH64A 8 MiB | `7e8c99f0a2c07ea05ce572c54227d51e` (`AK_V3.0.05`, Jul 02 2020; 8-byte `ff ff ff ff` + CRC-32 `ENV` header; `mmc dev 0; mmc rescan; fatload mmc 0:1`) | SD trial verified 6h54+ on 3.0.1 (video, audio, Wi-Fi, UniFi Protect ONVIF). `envtool` `anyka8` + `sdload` `mmc` init landed in 3.2.2 (`eed3095b`); pending SD trial confirmation before adding to `known-stock.txt` |
| [Issue #18](https://github.com/morgeek/TECKIN-TC100-Anyka-AK3918/issues/18) (`DimaOv1972`) | TS100 (`CLOUD39EV3_AK3918EV300_MNBD`): JX-F23 (`0xf23`), `8188fu` / RTL8188FU (`0bda:f179`), Winbond `w25q64` (JEDEC `0x00ef4017`) 8 MiB, LEDs `blue_led`/`red_led`/`system_state_led` | `5dbe5c256780ffefbf41c71e77df47a7` (`AK_V3.0.05`, Jan 08 2021; `env_format=anyka8`; `stock_rootfs_md5=9a0dbea87266981ecf5c725314548a86`, `stock_usr_md5=e2258ef1381a6bbacc6f6307de7afa52`; `mmc dev`, `mmc rescan`, `fatload`, `mmcinfo`; `boot_normal`/`read_kernel` and partition table as on TC100; stock `V1.2.15`) | **Picture working from the SD trial (3.2.2, 2026-11-30)**: the `anyka8` environment is handled and the card boots Linux 6.6 with the stock firmware left in the flash (only the boot settings changed, after a backup); board check `tc100-f23-rtl8188fu`; Wi-Fi `0bda:f179` works under 6.6; fixed lens, no PTZ, no LEDs to drive on this unit. The video needed two manual steps (sensor reset on GPIO 49, stock sensor tuning file copied to the card, sections below), then gave H.265 1080p + H.264 640x360 and recording with no capture error. 3.2.3-rc2 does both steps by itself: confirmed by the owner of the issue on 2026-11-30 (sensor reset pulsed, `sensor id 0xf23`, MIPI, picture; his card already held the tuning file). Not installed to flash; no `ts100` profile and nothing in `known-stock.txt` until rc2 passes |

## FCC filings (photos of the inside)

The TC100 has two FCC IDs. The photos are public on the FCC site and its mirrors (fccid.io, fcc.report); they are
not copied into this repository.

| FCC ID | Date | Applicant | Content |
|---|---|---|---|
| [2AQNX-TC100](https://fccid.io/2AQNX-TC100) | 2020-07-30 (original grant) | ShenZhen Longtour Photology Co., Ltd (test lab Shenzhen Toby Technology, report TB-FCC174100) | internal photos (document 4832870), external photos (4832866), label (4832871), test setup (4832876), radio test report (4832874), user manual (4832848) |
| [2AWNK-TC100](https://fccid.io/2AWNK-TC100) | 2021-03-24 (change of FCC ID) | Shenzhen Apeman Innovations Technology Co., Ltd | same product, models TC100 to TC500; external photos (5173677), label (5173679), user manual (5173682); no internal photos found |

What the internal photos show (sample of the FCC test, board printed **YZ01-V1.0.0 2020-5-15**; the README also
gives YZ01-V1.0.0 for our cameras, next to the marking WVC3310S2_V5.0: to confirm on an opened camera):
- **Wi-Fi:** soldered B-Link module **BL-M8188FU** (RTL8188FU, matches `WIFI_USB=0bda:f179`), chip antenna
  "UANT 20B00008B" at the board edge.
- **Serial console:** TX / RX / GND pads next to the IRCUT connector.
- **Main board:** SoC under a small heatsink, microSD slot, connectors for the speaker (SPK) and the microphone (MIC),
  one push button, IR-cut connector.
- **LED ring PC420-R06-V2.0** (around the lens): 6 IR LEDs, one white LED (LED7), a **photoresistor (CDS)**, 5-pin
  connector R+ / 5V / R- / IR / GND. The white LED and the CDS are not in the board profile: if the CDS reaches an ADC
  or GPIO of the SoC on our cameras, it could be a day / night source next to the picture luminance and the AWB
  counts (to look for on an opened camera and in the stock firmware: `/sys/class/leds`, the vendor's GPIO / ADC use).

## The inventory

`v3/install/inventory.sh` reads, without writing anything:

| What | Stock firmware (Linux 3.4) | 3.x (Linux 6.18 / 6.6) |
|---|---|---|
| Sensor | the sensor module loaded (`sensor_f22+f23+f28+f35+f37_mipi`), the tuning files | the id the kernel matched (`sensor id 0xf23` in its log) |
| Wi-Fi | USB vendor:product, driver | same |
| Flash | size and erase size from the partition table | same, plus JEDEC id and part name (`/sys/bus/spi/devices/spi0.0/spi-nor`) |
| U-Boot | version string, `uboot_cmds` (`fatload`/`bootm`...), md5 of its 228 KiB, `env_format` + `env_hdr8_hex`, `bootcmd` | version and md5 with `?full=1` only (the 6.6 flash reads slowly) |
| Other | RAM, `mem=`, partition table, md5 of the stock root and `/usr`, LEDs (brightness/trigger), GPIO chips, I2C devices, ISP tuning files, audio/video devices, U-Boot environment | same |

The report holds no MAC address (the `mac` partition is never read) and no Wi-Fi setting; in the U-Boot environment,
`ethaddr`, IP addresses, serial numbers and keys are replaced by `<hidden>`.

How to get it:
- **Vendor firmware or 2.x**: `tc100-<version>-inventory.zip` from the releases, unzipped to the root of a FAT32
  card. The card's `wifitest/wifi_test.sh` (the same hook as the full package, stopped by the file `INVENTORY-ONLY`)
  writes `tc100-inventory.txt` to the card, then the blue LED stays on. Nothing else happens.
- **3.0**: `http://<camera>/cgi-bin/inventory.cgi` (`?full=1` adds the U-Boot md5, about 15 s).

Then open a GitHub issue with the **Hardware inventory** template.

### The Anyka 8-byte U-Boot environment (`anyka8`)

Both cameras above run an Anyka U-Boot fork (`2013.10.0-AK_V3.0.05`, Jul 2020 and Jan 2021) whose environment does
not start with the usual 4-byte CRC:

| Bytes | Content |
|---|---|
| 0-3 | `ff ff ff ff` |
| 4-7 | CRC of bytes 8..4095, **little-endian** |
| 8.. | `NAME=VALUE\0` strings, a final `\0`, zero fill |

The CRC is **CRC-32/BZIP2**: polynomial `0x04C11DB7`, init `0xFFFFFFFF`, not reflected (in or out), xorout
`0xFFFFFFFF` (check value of `123456789`: `0xFC891918`). Found on the TS100 dump of #18 (stored `e087eb9e` = computed;
the dump is not in the repository), and confirmed independently on the 2020 U-Boot of #17 (2026-11-29, from its original
4096-byte stock environment: header `ff ff ff ff 0e ca 7b f5`, computed `0xF57BCA0E`). That environment was never
corrupt: the earlier "invalid CRC" only meant that the 4-byte reflected-CRC `envtool` did not know this format. Synthetic vectors: 4088 bytes of `00` -> `0x61F16D25` (stored `25 6d f1 61`), 4088
bytes of `ff` -> `0xA0379BAC` (stored `ac 9b 37 a0`). `inventory.sh` reports it as `env_format=anyka8`; `envtool`
reads both formats and always writes back the one it found (`show` prints `format std4` or `format anyka8`;
`tests/test_envtool.py`). With `anyka8`, `stock-hook.sh` loads the card with `mmc dev 0; mmc rescan; fatload mmc 0:1`,
as these forks need (found on the camera of #17); the 4-byte U-Boot of the tested TC100s keeps `fatload mmc 0`.
Neither U-Boot md5 is in `known-stock.txt`: they boot in SD trial mode only (`ESSAI.txt`, `FORCE-TRIAL`), never with
an automatic flash write, until a flash install has been tested on one of them.

- **Known minor `inventory.sh` issue (follow-up):** `v3/install/inventory.sh` (line 98) checks for the literal token
  `cmp.b` in U-Boot strings, which misses builds that only expose the base command `cmp` (reported as
  `uboot_cmds=fatload mmc sf bootm` in Issue #18 Comment #3; SD trial mode only requires `fatload` + `bootm`).
- **Privacy reminder (Issue #18 Comment #4):** `DimaOv1972` attached a public SPI dump (`anyka_spi_full.rar.txt`). No
  camera dump or credential is stored in this repository; ask the user to delete that attachment and rotate their Wi-Fi
  password.


`v3/install/hwcheck.sh INVENTORY` prints `board=<profile>` (exit 0) or `unknown: <what differs>` (exit 1):

- **sensor**: `SENSOR_ID` when the kernel logged an id, else the stock module `STOCK_SENSOR_MODULE`;
- **Wi-Fi**: `WIFI_USB` (`STOCK_WIFI_DRIVER` fallback applies only on stock 3.4 kernels when `wifi_usb=unknown` and never under Linux 6.6 or `HWCHECK_FLASH_ID=1`);
- **flash**: `FLASH_SIZE`, and `FLASH_JEDEC` or `FLASH_NAME` when the kernel reports them. With
  `HWCHECK_FLASH_ID=1` (the flash install) a chip the kernel did not identify is refused too.

Where they run:

| Step | What is written | Checks before writing |
|---|---|---|
| SD card hook on the stock firmware (`v3/install/stock-hook.sh`) | the 4 KiB U-Boot environment, once | board profile (`SENSOR_ID`/module, Wi-Fi, 8 MiB / 4 KiB flash); md5 of U-Boot in `known-stock.txt` (stock `rootfs`/`/usr` diffs are logged only, since no vendor `.so` library is used). With `ESSAI.txt`/`TRIAL.txt`, an unlisted 8 MiB flash chip (`HWCHECK_TRIAL=1`) or unlisted U-Boot with `fatload`+`bootm` can still try from SD and creates `tc100-3/FORCE-TRIAL` so auto-flash stays disabled |
| Install to flash (`v3/install/install66.sh`) | kernel, initrd, stack, vendor | board profile with the sensor id of the 6.6 kernel (`0xf23`), Wi-Fi USB ID (`0bda:f179`), and an identified 8 MiB / 4 KiB SPI NOR chip (`HWCHECK_FLASH_ID=1`) |

When booted in SD trial mode, `v3/autorun-linux66.sh` writes a privacy-safe Linux 6.6 diagnostic summary to `tc100-3/tc100-trial-report.txt` on the card (Linux 6.6 inventory, `hwcheck` results, kernel `dmesg`, RTSP status, and Wi-Fi signal).

The U-Boot md5 can be overridden by an expert (`tc100-3/ALLOW-OTHER-STOCK` on the card); strict flash chip verification (`HWCHECK_FLASH_ID=1`) is always required before writing to SPI flash.

## At each start of 3.0

`v3/autorun-linux66.sh` runs `inventory.sh --quick` into `/tmp/inventory.txt`, then `hwcheck.sh`, and links the
matching profile to `/tmp/board.conf` (name in `/tmp/board`). An unknown camera gets the first profile, and the flash
install refuses it. Today the profile gives:

- `ISP_CONF`, `ISP_STOCK_GLOB`: the sensor tuning file (copied from the camera by the hook, loaded at start);
- `IRCUT_DAY_GPIO`, `IRCUT_NIGHT_GPIO`, `IRCUT_PULSE_MS`: the IR-cut coil (`bin/setconf`; `boot.conf` still wins);
- `LED_*`, `WIFI_DRIVER`: recorded for the variants to come.

## Adding a variant

1. An inventory of the camera (issue), ideally with the stock flash dump kept by the owner (never published).
2. A kernel that drives it: a sensor of the F22/F23/F28/F35/F37 family is already in the 6.6 driver; another sensor,
   Wi-Fi chip or flash chip needs a driver first.
3. A new `v3/board/<name>.conf` with its identity and settings, and the md5 of its U-Boot and stock partitions in
   `v3/install/known-stock.txt`.
4. A first run with the serial console connected.

### Sensor reset GPIO 49 (issue #18, TS100: "no sensor answered on I2C")

The stock 3.4 kernels of the TC100 (August build) and of the TS100 of #18 (November build) declare the same sensor
link for `aksensor` (I2C 0x40): reset on **GPIO 49**, active low, and no power-down pin (`-1`); the stock camera modules
(`akcamera.ko`, `sensor_f23_mipi.ko`, the one module for JX-F22/F23/F28/F35/F37 over MIPI) are byte-identical on both,
and the stock driver pulses the reset before the probe. The 6.6 driver calls the power-on with no pins (`-1, -1`) and
never drives GPIO 49. On the TC100s that is enough: GPIO 49 (`gpio561` under 6.6, base 512) is an input that reads 1,
so the sensor is out of reset by itself (IPCAM2, 2026-11-30). On the TS100 of #18 the sensor does not answer on I2C,
which is what a reset held low gives. To check on that camera: drive `gpio561` low, then high, then restart the video
server. Since 3.2.3-rc1 (kernel patch `0026`) the kernel drives it itself before the probe (low 10 ms, high, 20 ms), as the
stock firmware does, from `reset-gpios = <&gpio1 17 1>` of the video input, on every board (the TC100 gets the same
pulse as under its stock firmware); `ak39_vi.sensor_reset=0` turns it off. `I2C 117 kHz` and `0-0040 dummy` in the TS100 log are normal: the TC100s print them too.

**Confirmed on 2026-11-30 by the owner of #18:** `gpio561` was an input reading 0; driven low for 1 s, then high, and
after a restart of the video server the kernel found `sensor id 0xf23` and set up MIPI (2 lanes, 768 Mbps, THS-SETTLE
`0x89`). The next blocker on that camera was the missing sensor tuning file (below), solved the same day.

### TS100 of issue #18: picture from the SD trial (2026-11-30)

The owner of #18 got a working picture on his TS100 with the 3.2.2 SD package, the stock firmware left in the flash:

1. the stock `isp_f23_mipi2lane.conf` taken out of the stock `/usr` in the flash (`mtdblock4` + `mtdblock5` +
   `mtdblock6`, unpacked on a computer) and put on the card as `config/isp_f23_mipi_2lane.conf`; at boot the console
   says `ISP tuning: /mnt/config/isp_f23_mipi_2lane.conf (69548 bytes) -> /lib/firmware/anyka/isp.conf`;
2. after each boot, `gpio561` driven low for 1 s then high, and `sh /mnt/controlscripts/rtsp-h26x restart`.

Result: `sensor id 0xf23`, MIPI 2 lanes, `power up: 0`; RTSP main stream H.265 1920x1080 and sub stream H.264
640x360, recording to `/mnt/DCIM`; `STAT` with `pic_fail 0`, `cap_stall 0`, `dq_err 0`, `exit3 0` (`cap 51` per 5 s
window: the 10 fps low-light mode, as on the TC100). Without step 2 the sensor still does not answer after a boot.

**3.2.3-rc2** does both steps by itself on every board: the kernel pulses GPIO 49 before each sensor probe (patch
`0026`), and `isp-from-stock.sh` copies the tuning file from the stock firmware when the card has none. Confirmed on
that TS100 on 2026-11-30 for the sensor (no manual step; its card already held the tuning file, so the stock-flash copy
was not exercised). Still to do before a `ts100` profile and any flash install: both TC100s on 3.2.3-rc2, the TS100's
LEDs / IR-cut / speaker / button, and a first flash install (test-queue `HW-TS100-SENSOR`, `HW-TS100-GPIO`).

### The sensor tuning file is required, not optional (issue #18)

`isp.conf` (`/lib/firmware/anyka/isp.conf`, copied from the camera's own `isp_f23_mipi2lane.conf`) holds the sensor's
register init list as well as the colour tuning: the 6.6 driver writes that list from it. Without it the JX-F23 is
found but never initialised: no MIPI frames (`ak39-vi` interrupt count 0, `cap 0`, `cap_stall`, exit 3 after 30 s) and
`Div ERROR 000!` from the sensor driver (the auto-exposure asks for a zero gain). The TS100 of #18 carries the same file
as the TC100s (`/usr/local/isp_f23_mipi2lane.conf` in its stock `/usr`, md5 `926b0a2ab209074a9c8f1c6f44c74946`,
69548 bytes, the md5 of `/vendor/isp.conf` on IPCAM2). Under 6.6 the stock `/usr` squashfs of these 8 MiB cameras
starts at flash offset `0x438000`, 509 blocks of 4 KiB into `mtd4` (`initrd`, which starts at `0x23b000`), runs
through `mtd5` (`stack`) and ends in `mtd6` (`vendor`): 829 blocks (3395584 bytes on the TS100 of #18), up to
`0x775000`, while `stack` ends at `0x6ee000`. By hand it is copied out with
`cat /dev/mtdblock4 /dev/mtdblock5 /dev/mtdblock6 | dd bs=4096 skip=509 count=829` and unpacked on a computer
(`DimaOv1972` found on 30/11 that without `mtdblock6` the image stops after 694 blocks). Since 3.2.3-rc2
`v3/install/isp-from-stock.sh` does it on the camera (loop device, the three partitions), from `rtsp-launch.sh` and
`install66.sh`, when no tuning file is found; the script of 3.2.3-rc1 read only `mtd4` + `mtd5` and could not mount
the truncated image. A camera that was never installed to flash has no `vendor` squashfs
(`mtd6` holds stock data there): that is expected.
