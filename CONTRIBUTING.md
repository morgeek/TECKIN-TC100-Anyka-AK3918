# Contributing & Testing Hardware Variants

Thank you for helping improve and extend this firmware!

- **`main`** is the released line (`v3.4.0` for the TECKIN TC100 `tc100-f23-rtl8188fu`; the TECKIN TS100 runs in trial mode from the card) and takes fixes for installed cameras. **`DEV`** prepares the next release (`3.5.0`, roadmap in [docs/linux-port/lts-maintenance.md](docs/linux-port/lts-maintenance.md)); `main` is merged into `DEV`, never the other way except for a release. Read-only/guarded onboarding for other Anyka `AK3918EV300` variants: [docs/hardware-variants.md](docs/hardware-variants.md).

- **Translations of the web UI** (fr, es, de, pt-BR, zh-CN, or a new language): see [docs/translating.md](docs/translating.md).

---

## 1. Reporting bugs or sharing hardware inventories

- **Camera of the TC100 family (TC100, TS100, same board):** run the SD trial and send its compatibility report with the **Hardware compatibility report** form ([docs/compatibility.md](docs/compatibility.md)).
- **Unsupported / unrecognised camera:** copy `tc100-<version>-inventory.zip` (read-only) to a FAT32 microSD card, power on until the blue LED stays solid, and open a **Hardware inventory** issue with `tc100-inventory.txt`.
- **Bugs on a supported camera:** include your firmware version, `tc100-3/STATUS.txt` (if installing from SD), or the anonymised **Support Bundle** from *Diagnostics*.
- **Privacy rule:** never post passwords, Wi-Fi credentials, MQTT/RTSP tokens, or `tc100-3/backup/flash-stock.bin` (which contains vendor files and device-specific data).

---

## 2. Serial console (UART) & safe RAM-only testing

For developers bringing up a new U-Boot revision or camera variant, **serial UART access is strongly recommended** before touching any flash partition or U-Boot environment variable:

- **Voltage level:** **3.3 V TTL only** — **never** connect 5 V RS-232/TTL!
- **Baud rate:** `115200 8N1`, no flow control.
- **Pads on the TC100 PCB (`YZ01-V1.0.0`):** TX / RX / GND test pads are next to the IR-cut connector (always confirm GND with a multimeter on another board).
- **Safe RAM-only boot from U-Boot (touches zero bytes of flash):**
  Copy `tc100test/c66.img` and `tc100test/c66rd.gz` to the root of a FAT32 SD card, interrupt U-Boot over serial, and load them into RAM:
  ```text
  fatload mmc 0 0x82000000 tc100test/c66.img
  fatload mmc 0 0x81000000 tc100test/c66rd.gz
  setenv bootargs initrd=0x81000000,<SIZE_IN_BYTES> console=ttySAK0,115200n8 mem=64M panic=10 initcall_blacklist=gpio_keys_init oops=panic cma=18M root=/dev/ram0 rdinit=/init ak39_vi.sub_channel=1
  bootm 0x82000000
  ```
  On some Anyka U-Boot revisions (such as Issue #17's Jul 2020 build), replace `fatload mmc 0 ...` with:
  ```text
  mmc dev 0; mmc rescan
  fatload mmc 0:1 0x82000000 tc100test/c66.img
  fatload mmc 0:1 0x81000000 tc100test/c66rd.gz
  ```
  (Replace `<SIZE_IN_BYTES>` with the exact byte size of `tc100test/c66rd.gz`, and keep `bootargs` under 256 characters — U-Boot truncates longer lines.)

---

## 3. Rules for Pull Requests

- **No brick risk:** never write `boot` (U-Boot) or `mac`. Any flash-writing helper must validate target partitions, image headers/checksums, and read back what it wrote.
- **Target `main`** for Pull Requests (new board profiles `v3/board/*.conf`, `envtool`/`stock-hook.sh` U-Boot compatibility changes, or driver patches — keeping untested variants safely gated behind board-profile checks until hardware-verified).
- **Verify locally before pushing:**
  ```sh
  sh tests/docker/local-ci.sh tests
  python3 -m unittest tests.test_hwinventory tests.test_flash_budget -v
  ```
  The suite needs a POSIX userland (sh, busybox, gcc): run it through Docker. On Windows, `python -m unittest discover -s tests` runs only the pure-Python subset and skips the rest with "POSIX tools needed" (`tests/_platform.py`).
- **Documentation & tests:** keep [docs/hardware-variants.md](docs/hardware-variants.md) and unit tests (`tests/test_*.py`) in sync with any board profile or installer change.
