# Hardware compatibility

The firmware is made for the **TECKIN TC100** (Anyka AK3918EV300, SOI JX-F23 sensor over MIPI, Realtek RTL8188FU Wi-Fi,
8 MiB SPI NOR flash). Other cameras built on the same board may work too, such as the **TECKIN TS100**. This page lists
the cameras someone has tested, and how to test yours without risk.

## Test your camera

1. Take `tc100-<version>-sd.zip` from the [releases](https://github.com/morgeek/TECKIN-TC100-Anyka-AK3918/releases),
   unzip it to the root of a FAT32 card, add an empty `ESSAI.txt` (trial mode) and fill in `wifi.txt` (at the root of
   the card) with your Wi-Fi.
2. Start the camera with the card. In trial mode the firmware runs from the card: the original firmware stays in the
   flash, and the camera starts it again without the card. Only the U-Boot boot settings are changed, after a backup to
   the card (`tc100-3/backup/env-stock.bin`), so that the camera starts from the card.
3. About two minutes after the start, the card holds `tc100-3/compat-report.txt`: one line per function, measured by the
   camera (board, sensor, sensor tuning, picture, Wi-Fi, microphone, card, U-Boot).
4. Open the camera's web page (`root` / `pass`), **Hardware -> Compatibility check -> Start the guided check**: each step
   tries a part the camera cannot check by itself (blue LED, red LED, infrared LEDs, IR-cut filter, speaker, reset
   button, microphone) and asks what you saw or heard. The report is made again with your answers.
5. Send the report in a GitHub issue [Hardware compatibility report](https://github.com/morgeek/TECKIN-TC100-Anyka-AK3918/issues/new?template=hardware-compat.yml).

Each line of the report is `OK` (works), `CHECK` (to check, by a person or not measured) or `FAIL` (does not work). The
verdict is `compatible`, `compatible, still to check: ...` or `not compatible yet: ...`. The `flash-install` line says
whether the installer knows this camera's U-Boot: a camera whose U-Boot is not known stays on the SD trial until a
flash install has been tested on one like it. The report holds no MAC address, Wi-Fi name, password or IP address.

The report informs; it does not block anything (owner's decision, 2026-11-30): a user may install to the flash
whatever the verdict, so that those who want to try a camera still can. Only an unknown U-Boot keeps the automatic
install off, and `tc100-3/ALLOW-OTHER-STOCK` on the card lifts that too, at the user's own risk.

Made by `v3/install/compat-check.sh` (read only), shown and run again by `cgi-bin/compat.cgi`. A camera with another
sensor, another Wi-Fi chip or another Anyka processor is outside the TC100 family: the report shows it (`board`,
`sensor`, `wifi` or `soc` FAIL), and the firmware has no driver for it.

## Tested cameras

| Camera | Board, U-Boot | Status | Notes |
|---|---|---|---|
| TECKIN TC100 (vendor firmware V1.1.41) | JX-F23, RTL8188FU, XM25QH64A; U-Boot 2013.10.0-AK_V3.0.05, 4-byte environment | **Compatible**, flash install | The two test cameras of the project, since 3.0. |
| TECKIN TC100 (2020 batch, issue #17) | Same board; U-Boot of July 2020 with the Anyka 8-byte environment (`anyka8`) | SD trial ran 6 h 54 min on 3.0.1 (video, audio, Wi-Fi, ONVIF) with a hand-made boot; trial with 3.2.2 or later awaited | The 8-byte environment is read and written since 3.2.2; its U-Boot is not in `known-stock.txt`, so no automatic flash install. |
| TECKIN TS100 (issue #18) | Same board as the TC100 (JX-F23, RTL8188FU, W25Q64, same partitions); U-Boot with the 8-byte environment | **Picture works** in the SD trial, with no manual step since 3.2.3-rc2 (2026-11-30); report awaited | Needs the sensor reset on GPIO 49 (automatic since 3.2.3-rc1) and the stock sensor tuning file (taken from the flash since 3.2.3-rc2). Fixed lens, no status LEDs. LEDs, IR-cut, speaker and button to check. SD trial only. |

Details of each board difference: [hardware-variants.md](hardware-variants.md). A camera is added here from its
compatibility report; "Compatible" needs every line OK and, for the flash install, an install tested on one like it.

## Other cameras: what is fixed for the TC100

Assessed on 2026-11-30. The firmware is one build for the TC100 board; what another camera needs:

| Camera | Outlook | Why |
|---|---|---|
| Same board (TC100 batches, TECKIN TS100) | ready | board profile, hardware check, SD trial, this report and the inventory |
| Same SoC and Wi-Fi, another JX sensor (F22, F28, F35, F37) | possible, untested | the kernel driver has these sensors (4.4 sources); the tuning file comes from the stock firmware (`ISP_STOCK_GLOB`); the RTSP line rate is set for the F23 (`RTSP_LINE_RATE` for another sensor) |
| Other wiring (LEDs, IR, IR-cut, button, sensor reset) | needs a device tree per board | the pins are in the TC100 device tree (kernel patch `0009`); the GPIO keys of `v3/board/*.conf` document them but no code reads them |
| Other flash layout | needs work | five flash addresses are fixed in `v3/install/*.sh` |
| Other Wi-Fi chip (ATBM, SSV) | hard | no Linux driver |
| Other Anyka SoC (AK3918EV200, AK37D) | no | a new kernel port |

The steps planned (A1 to A3) are in [a-faire-implementeur.md](linux-port/a-faire-implementeur.md). A camera that is not a
TC100 clone helps most with its **hardware inventory** (`tc100-<version>-inventory.zip`, read only) in an issue.
