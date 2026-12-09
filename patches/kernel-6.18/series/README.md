# Linux 6.18 series for the TECKIN TC100 (AK3918EV300), roadmap 3.5.0 R4

The 32 patches of `../../kernel-6.6/series/` (31 ported, plus 0033 written for both on 2026-12-09) ported to the stable tag `LINUX618_TAG` of `.github/ci-pins.sh`
(`v6.18.67`), same numbers and file names (`0013` stays a gap, new patches take the next free number at the end). Study
and plan: `docs/linux-port/upgrade-3.5/kernel-lts.md`; owner's decisions of 2026-12-07 in
`docs/linux-port/a-faire-implementeur.md` (R4). **6.6 stays the shipped kernel**: this series is built by its own CI job
(`.github/workflows/build-kernel-linux618.yml`, artifact `tc100-linux618-kernel`) and by `tests/docker/local-ci.sh
kernel618`, and tried from the SD card only (test-queue `KERNEL-6.18-A`, then `KERNEL-6.18-DCE`).

    git clone --depth 1 -b v6.18.67 https://git.kernel.org/pub/scm/linux/kernel/git/stable/linux.git
    cd linux && git am ../patches/kernel-6.18/series/*.patch
    cp ../patches/kernel-6.18/defconfig .config && make ARCH=arm olddefconfig

The RTL8188FU firmware is embedded as in 6.6 (`firmware/rtlwifi/rtl8188fufw.bin`, tag and SHA-256 in `ci-pins.sh`).

## How the series was made

In a git tree holding both `v6.6.164` (with the 6.6 series applied by `git am`) and `v6.18.67`, each 6.6 commit was
cherry-picked onto 6.18 (merge-ort follows the rtl8xxxu file rename), the build errors were fixed in `fixup!` commits
squashed into the patch that introduced the code (`git rebase --autosquash`), and the series was written back with
`git format-patch -N`, each file keeping its 6.6 name. Every patch with a change carries a "Linux 6.18 port:" paragraph
in its message. Conflicts: only Kconfig/Makefile list entries (0001, 0007, 0008, 0010: the new entry next to the 6.18
neighbours), the `rtl8xxxu_stop()` prototype next to the 0020 counter block, and the context of 0030.

## What changed per patch, against 6.6

| Patch | 6.18 change |
|---|---|
| 0001 machine, IRQ, timer, UART | serial TX buffer is a kfifo since 6.10: `ak39_start_tx()` uses `uart_fifo_get()` (counts `icount.tx` like `uart_xmit_advance()`) and `kfifo_len(&port->state->port.xmit_fifo)` for the wake-up; `from_timer()` -> `timer_container_of()`, `del_timer_sync()` -> `timer_delete_sync()`; Kconfig/Makefile entries re-placed |
| 0002 L2, SD/MMC | `del_timer[_sync]()` -> `timer_delete[_sync]()`; `.remove_new` -> `.remove` |
| 0003 USB host | `<asm/unaligned.h>` -> `<linux/unaligned.h>`; timer renames; `.remove_new` -> `.remove` |
| 0004, 0018, 0019, 0029 rtl8xxxu | path only: `rtl8xxxu_core.c` -> `core.c`, `rtl8xxxu_8188f.c` -> `8188f.c` (upstream `028fa281712d`, 6.10); hunks unchanged |
| 0005 GPIO, watchdog, I2C | `strlcpy()` -> `strscpy()`; `I2C_CLASS_SPD` is gone upstream: the adapter class is `I2C_CLASS_HWMON`; `.remove_new` -> `.remove` |
| 0006 ISP / VI | videobuf2 (6.8): `vb2_get_num_buffers()` / `vb2_get_buffer()` in `AK39_VI_G_PHYS`; buffer count, see below; `<linux/unaligned.h>`; `.remove_new` -> `.remove` |
| 0007 audio | timer renames; `.remove_new` -> `.remove`; Makefile entry re-placed. The three `of_get_named_gpio()` stay (legacy GPIO numbers, `GPIOLIB_LEGACY=y`, owner's decision 5 left for later) |
| 0008 encoder | `.remove_new` -> `.remove`; Kconfig/Makefile entries re-placed |
| 0010 SPI | Kconfig/Makefile entries re-placed |
| 0020 rtl8xxxu counters | rebased by hand: every hunk at the same statement as on 6.6.164 (TX URB free list, `rtl8xxxu_tx_complete()`, RX URB alloc/queue/submit/free, the `rtl8xxxu_rx_complete()` cleanup, `rtl8xxxu_start()`); the RX URB code of 6.18.67 is the one 6.6.164 already had. Counters only |
| 0023 rtl8xxxu `ampdu_tx` + BlockAck counters | applies unchanged: `rtl8xxxu_tx()` and `rtl8xxxu_ampdu_action()` are the same around the hunks |
| 0030 | context only (the lookup above the new check is `vb2_get_buffer()`) |
| 0009, 0011, 0012, 0014-0017, 0021, 0022, 0024-0028, 0031, 0032 | unchanged (offsets only) |
| 0033 3D-NR UV kept out of the capture CMA area (2026-12-09) | written for both series, the same change (`alloc_ref()` is identical) |

### The capture buffer count (videobuf2 since 6.8)

6.6: `q->min_buffers_needed = vi_slots()` (3) was both the minimum REQBUFS allocation and the number of queued buffers
before `start_streaming()`. Since 6.8 the field is `min_queued_buffers` (start threshold only) and `vb2_core_queue_init()`
raises `min_reqbufs_allocation` to at least `min_queued_buffers + 1`. Because `queue_setup()` always answers
`vi_slots()` buffers, keeping 3 there would make REQBUFS ask 4, get 3 and fail with `-ENOMEM` (`allocated_buffers <
min_reqbufs_allocation`); forcing 4 would cost one more 1080p buffer (~3 MiB of CMA). 0006 sets
`min_queued_buffers = vi_slots() - 1` and `min_reqbufs_allocation = vi_slots()`: REQBUFS gives exactly 3 buffers (2 to 4
with `ak39_vi.slots`), the CMA use and the memory map are those of 6.6 (encoder pool 12 MiB at 0x81800000, CMA 20 MiB at
0x82c00000, from the same device tree and command line). `tc100_rtsp` queues every buffer before `VIDIOC_STREAMON`, so
`start_streaming()` still starts with all slots armed. Camera check: `KERNEL-6.18-A` (`MemAvailable`, `/proc/iomem`,
`CmaFree` at 1080p and 720p with `NR3D=1`, the same as 6.6).

## Configuration: `../defconfig`

`../../kernel-6.6/defconfig_cma` + `make olddefconfig` on 6.18.67 (stable under a second `olddefconfig`). Options that
changed meaning or disappeared:

- `BASE_SMALL` is a bool now (6.6 `BASE_SMALL=0` with `BASE_FULL=y`): `# CONFIG_BASE_SMALL is not set`, same meaning.
- Gone, nothing to replace: `USELIB`, `SLAB_DEPRECATED` (SLUB only, as before), `UNIX_SCM` (folded into `UNIX`),
  `SPLIT_PTLOCK_CPUS`, `CMA_DEBUG`, `BPFILTER`, `IP_DCCP`, `I2C_COMPAT`, `EEPROM_LEGACY`, `DEBUG_CREDENTIALS`,
  `PANIC_ON_OOPS_VALUE`, `CRYPTO_MANAGER_DISABLE_TESTS` (now `CRYPTO_SELFTESTS`, off by default: still no self-tests),
  the removed file systems and drivers we had off (`REISERFS_FS`, `SYSV_FS`, `EXT3_FS`, `HOSTAP`, ...).
- CRC and crypto library rework: the `CRC32_SLICEBY*`/`CRC32_SARWATE` choice, `CRC16`, `LIBCRC32C`, `CRYPTO_LIB_SHA1`
  and the per-algorithm ARM glue (`CRYPTO_SHA256_ARM`, ...) are gone; `CRC_OPTIMIZATIONS=y`,
  `CRYPTO_LIB_SHA256_ARCH=y` and `CRYPTO_LIB_BLAKE2S_ARCH=y` are the 6.18 defaults (the ARM assembly is used by the
  library itself). `CRYPTO_ECB` becomes `y` (selected by the 6.18 crypto code).
- New defaults worth knowing: `GPIOLIB_LEGACY=y` and `GPIO_SYSFS_LEGACY=y` (legacy GPIO numbers and
  `/sys/class/gpio/export` keep working), `ARM_PAN=y` (software PAN, `CPU_SW_DOMAIN_PAN` was already on),
  `CPU_MITIGATIONS=y`, `PROC_MEM_ALWAYS_FORCE=y` (the 6.6 behaviour), `USB_DEFAULT_AUTHORIZATION_MODE=1` (all devices
  authorized, as before), `BLK_DEV_WRITE_MOUNTED=y` (as before), `FUTEX_PRIVATE_HASH=y`,
  `HAVE_LD_DEAD_CODE_DATA_ELIMINATION=y` (ARM gained it after 6.6).
- **`LD_DEAD_CODE_DATA_ELIMINATION=y`**, the one option set by hand (its own commit, owner's decision 3 of 2026-12-07,
  test-queue `KERNEL-6.18-DCE`): see "Dead-code elimination" below. The build without it (for `KERNEL-6.18-A`) is the
  same file with the line back to `# ... is not set` (CI: manual run with `no_dce`).
- Everything else that differs is compiler capability symbols (`CC_HAS_*`, `GCC*_NO_*`, `AS_*`) or `ARCH_HAS_*`.

## Size (GCC 12.2, Debian bookworm, `local-ci.sh kernel618`)

| Build | zImage | uImage (zImage + DTB) | Margin to 0x1ce000 (1,892,352) |
|---|---|---|---|
| 6.6.164 (CI, GCC 13.3) | | about 1,817,300 | about +75,000 |
| 6.18.67, this series, without `LD_DEAD_CODE_DATA_ELIMINATION` | 1,947,072 | **1,951,956** | **-59,604 (over)** |
| 6.18.67, this series, `defconfig` (with it) | 1,750,376 | **1,755,260** | **+137,092** |
| the same, `local-ci.sh kernel618` (other build stamp and tree) | 1,748,704 | **1,753,588** | **+138,764** |

Without dead-code elimination the 6.18 kernel does not fit the 0x1ce000 that the two hand-installed cameras read (it fits
the 2 MiB partition, 145,196 bytes under, and the SD trial has no limit). `vmlinux` text / data / bss: 4,621,412 /
902,956 / 119,760 without, 4,075,188 / 836,012 / 113,048 with.

## Dead-code elimination

`CONFIG_LD_DEAD_CODE_DATA_ELIMINATION` builds every function and object in its own section and links with
`--gc-sections`: what nothing references is dropped. The generic linker script (`include/asm-generic/vmlinux.lds.h`)
already wraps in `KEEP()` everything that is reached only through a linker-made table, so no `KEEP()` had to be added.
Checked by comparing `System.map` and `objdump -h vmlinux` with and without it:

- the same 267 initcalls, 230 `__param` entries (module parameters, ours included: `ak39_vi.*`, `ak39_venc.*`,
  `rtl8xxxu.*`, `ak_isp.*`, ...), 249 `__setup` entries, 7 `__of_table_` entries (irqchip, timer, ...), 2 machine
  descriptors, 6 built-in firmware symbols (`rtl8188fufw.bin`), every `of_device_id` table; `__ksymtab` is empty in both
  (no modules);
- 4,676 symbols are gone, 56 of them in our drivers: the `module_exit` functions of built-in drivers and vendor ISP /
  audio helpers that nothing calls. The syscall table is unchanged (only `sys_*` entries ARM does not use are gone);
- one section is gone: `.init.tagtable` (16 bytes, the ATAG parsers of `arch/arm/kernel/atags_parse.c`), used only when
  the kernel gets no device tree. Our kernel always boots with the appended DTB (`ARM_APPENDED_DTB`), and U-Boot's ATAGs
  (command line, initrd) are folded into it by the decompressor (`ARM_ATAG_DTB_COMPAT`), which is outside `vmlinux`; so
  nothing reads that table. `/proc/cmdline` holding the full initrd size is the first check of `KERNEL-6.18-DCE`.

It is new on ARM (the option appeared for ARM between 6.6 and 6.12), hence its own SD boot test.

## Warnings

None of our drivers gets a warning from the port changes. A full build shows 71 warnings in our drivers, against 11 for
the same files on 6.6: 59 `-Wmissing-prototypes` (on by default since 6.8, vendor ISP and audio code) and one
`-Wempty-body` (`usb-hc.c`, the `;//akotghc->stat_lost++;` of 0003, now in the default warnings); the other 11 are the
6.6 ones (frame size, misleading indentation, function casts in the vendor ISP code, an unused label and function).
