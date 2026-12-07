# Kernel LTS port: Linux 6.6 -> 6.12 or 6.18 (roadmap 3.5.0, item R4), study

**Owner's decisions: taken on 2026-12-07** (section 7 questions; answers in `../a-faire-implementeur.md` R4: 6.18, 0x1ce000
kept, dead-code elimination as its own change, start now on `DEV`). Phase 1 (port, CI job) is in `patches/kernel-6.18/`
(its README) and the test-queue entries `KERNEL-6.18-A` / `KERNEL-6.18-DCE`.

Study of 2026-12-07 on branch `r4-study` (from `DEV` `d9e0a69f`). Nothing here changes code: it is the evidence and the
plan for item R4 of [../a-faire-implementeur.md](../a-faire-implementeur.md) ("Feuille de route 3.5.0") and milestone 4
of [../lts-maintenance.md](../lts-maintenance.md) section 3. The previous kernel move (6.6.0 -> 6.6.163) is in
[../upgrade-3.2/kernel.md](../upgrade-3.2/kernel.md). Nothing was written to a camera, to U-Boot or to the flash.

How the figures were made: in a fresh scratch Docker volume (not `tc100-linux66`), the kernel.org tarballs of
`v6.6.163`, `v6.12.121` and `v6.18.67`, the 31 patches applied with `patch -p1 -F3`, `defconfig_cma` +
`make olddefconfig`, `make zImage dtbs` with the Debian bookworm cross compiler (GCC 12.2), then the uImage built like
CI (`zImage` + DTB, `mkimage`). On 6.12 and 6.18 the build first failed; the smallest mechanical fixes listed in
section 3 were applied by `sed` in the scratch tree only, to measure the size. They are not a port: no boot, no review.

## 1. Upstream (checked 2026-12-07)

| Item | Finding | Evidence |
|---|---|---|
| Latest tags | **`v6.12.121`** and **`v6.18.67`** (both 2026-12-06); `v6.6.164` is out (we pin `v6.6.163`); mainline `7.4-rc6`, stable `7.3.8` | `git ls-remote --tags https://git.kernel.org/pub/scm/linux/kernel/git/stable/linux.git`; `https://www.kernel.org/releases.json` |
| Projected EOL | **6.12: Dec 2028. 6.18: Dec 2028.** 6.6: Dec 2027, 6.1: Dec 2027; 5.10 and 5.15 are marked EOL | `https://www.kernel.org/category/releases.html` (longterm table) |
| Consequence | 6.12 buys **no** longer support than 6.18: both end the same month. 6.18 is one year newer (released 2025-11-30 vs 2024-11-17) | same page |
| Toolchain | minimum GCC 5.1 / binutils 2.25 in 6.6 and 6.12; **GCC 8.1 / binutils 2.30 in 6.18**. CI uses GCC 13.3 (Ubuntu 24.04), local CI GCC 12.2: both fine | `Documentation/process/changes.rst` of each tarball |
| ARMv5 / ARM926 | still supported in 6.18: `ARCH_MULTI_V5` multiplatform, `CPU_ARM926T` selected by 11 upstream platforms (aspeed, at91, davinci, imx, lpc32xx, mxs, nomadik, npcm, omap1, versatile, vt8500); no deprecation text for ARMv5, ARM926 or `OABI_COMPAT` in `arch/arm/Kconfig` or `arch/arm/mm/Kconfig` (the only "deprecated" entries are `DEPRECATED_PARAM_STRUCT` and SWP on ARMv6). We build AEABI without `OABI_COMPAT` and a DT-only machine, so the past removals (board files, non-DT machines) do not touch us | `grep` in the 6.18.67 tree |

## 2. Where the 0x1ce000 limit comes from, and which cameras it binds

| Fact | Evidence |
|---|---|
| The SD install writes `flashload=sf read 0x82000000 0x39000 0x200000` (the whole 2 MiB kernel partition) and `flashboot=run flashload; setenv bootargs ${flashargs}; bootm 0x82000000`, through `envtool`, once, from the stock firmware (the sanctioned exception of AGENTS.md) | `v3/install/stock-hook.sh:207-214`; `tests/test_flash_addresses.py:31` |
| The SD trial boot (`sdload=...fatload mmc 0 0x82000000 tc100test/c66.img`) loads the whole file: **no length limit from the card** | `v3/install/stock-hook.sh:209` |
| 0x1ce000 (1,892,352) is the length of the `flashload` typed **by hand** on the owner's two cameras on 2026-10-24, before the one-click install existed. The exact string is not in the repository; history says "`flashload` reads 0x1ce000 bytes of the kernel" | `docs/linux-port/history.md:286-293`; `docs/linux-port/flash-budget.md:60` |
| No project code may rewrite those environments (AGENTS.md: only `stock-hook.sh`, which runs only on stock firmware). So the two cameras keep 0x1ce000 until the owner changes them himself | AGENTS.md "Maximum control from Linux" |
| Camera-side guard: `kernel_load_max()` reads the **smallest** `sf read 0x82000000 0x39000 SIZE` of the `env` partition (read-only) and `kernel_img_check()` refuses a larger `c66.img` before anything is erased, in the web update and the SD install | `v3/install/imgcheck.sh:10-23`, `:34-43`; callers `update66.sh:166`, `install66.sh:60` |
| CI guard: an **error** above 1,892,352 bytes (kernel workflow, local CI, `tests/ci-steps.sh kernel-size`). `flash-budget.md` line 60 still says "warns": stale since the 3.2 audit | `.github/workflows/build-kernel-linux66.yml:241-243`; `tests/docker/local-ci.sh:169-175`; `tests/ci-steps.sh:26-31` |
| Hard limit for every camera: the 2 MiB partition (2,097,152 bytes, `scripts/flash_budget.py`, `KERNEL_MAX` of `v3/build-release.sh`) | `docs/linux-port/flash-budget.md` table |
| RAM: the uImage is loaded at 0x82000000 (up to 0x82200000 for 2 MiB) and decompresses to 0x80008000; the initrd sits at 0x81000000-0x811ec000. A 2 MiB kernel overlaps nothing at load time | `stock-hook.sh:209-213` |

**Answer to (a):** the 0x1ce000 limit binds only the owner's two hand-installed cameras. Every camera installed by the
SD package reads 0x200000. Any kernel tested from the SD card has no limit. The limit holds for as long as those two
environments stay as they are; the update path already refuses an oversized kernel on them.

## 3. The 31 patches on 6.12.121 and 6.18.67

Apply results: on both targets **every patch except the rtl8xxxu ones applies** (fuzz or offsets only in 0001, 0002,
0003, 0005, 0007, 0008, 0010). The rtl8xxxu ones fail because upstream renamed the files (`rtl8xxxu_core.c` ->
`core.c`, `rtl8xxxu_8188f.c` -> `8188f.c`, commit `028fa281712d`, 2024-05, in 6.10). With the paths rewritten,
0004, 0018, 0019 and 0029 apply; **0020 (10 of 12 hunks) and 0023 (5 hunks) fail**, and one 0020 hunk landed at the
wrong place under fuzz: the port must use `git am -3` in a git tree and a review, not `patch`.

Build errors, then the fix used for the measurement (identical on both targets unless marked 6.18):

| Group (patches) | Upstream change that breaks it | Fix | 6.12 | 6.18 |
|---|---|---|---|---|
| Machine, IRQ, timer, UART (0001) | serial core TX buffer is a kfifo since 6.10: `port->state->xmit`, `uart_circ_empty()`, `uart_circ_chars_pending()` are gone. 6.18: `from_timer()` -> `timer_container_of()`, `del_timer_sync()` -> `timer_delete_sync()` (old names removed after 6.12) | `ak39_start_tx()` on `uart_fifo_get()` + `kfifo_len(&port->state->port.xmit_fifo)` (5 lines); timer renames | 0.5 d | 0.75 d |
| L2 + SD/MMC (0002) | 6.18: `del_timer[_sync]`, `.remove_new` removed (the transition alias of the void `.remove`, still in 6.12). The MMC core gains SD UHS-II (`sd_uhs2_*`, about +8 KB) whatever the host. Card-detect uses legacy GPIO numbers: still there in 6.18 behind the new `GPIOLIB_LEGACY` (default y) | renames | 0.25 d | 0.5 d |
| USB host (0003, 0021, 0022, 0024) | `<asm/unaligned.h>` moved to `<linux/unaligned.h>` (6.12). 6.18: `.remove_new`. `hc_driver` / `usb_hcd_*` calls compile unchanged | include, rename. Runtime: our URB give-back fixes (0022, 0024) are races: the soak decides | 0.25 d | 0.5 d |
| rtl8xxxu (0004, 0018-0020, 0023, 0029) | file rename; multi-interface support (about 20 commits of 2024-01-10) moved the code that 0020/0023 hook (`rtl8xxxu_tx()`, `rtl8xxxu_ampdu_action()`, RX completion); `tx_aggr_started` is unchanged, so the logic carries over | rebase by hand (size measured without 0020/0023/0029: counters and the default flip, estimated +1-2 KB) | 1 d | 1 d |
| GPIO, watchdog, I2C (0005, 0028, 0031) | `strlcpy()` removed (6.8); `I2C_CLASS_SPD` removed; 6.18: `.remove_new`. `.master_xfer` still accepted (alias of `.xfer`). `gpio-mmio` only gets a compatible string | `strscpy()`, drop the class bit | 0.25 d | 0.25 d |
| ISP / VI (0006, 0011, 0012, 0014, 0016, 0017, 0026, 0027, 0030, 0032) | videobuf2 (6.8): `q->num_buffers` -> `vb2_get_num_buffers()`, `q->bufs[]` is now sized by `max_num_buffers` (use `vb2_get_buffer()`), **`min_buffers_needed` -> `min_queued_buffers`, and REQBUFS now allocates at least `min_queued_buffers + 1`** (`videobuf2-core.c:926`, `:2643-2644` of 6.12.121): with `min_queued_buffers = vi_slots()` = 3 the driver would get 4 capture buffers (about 3 MiB more of CMA at 1080p). `asm/unaligned.h`; 6.18: `.remove_new`. About 60 new `-Wmissing-prototypes` warnings in the vendor code (on by default since 6.8; warnings only) | renames; the buffer-count semantics need a design choice and a camera check of the CMA use | 1.5 d | 1.5 d |
| Audio (0007) | not ASoC: a plain ALSA driver (`snd_card_new`, `snd_pcm_lib_*`), so the ASoC component API changes do not apply. 6.18: timers, `.remove_new`. Three `of_get_named_gpio()` (legacy, `GPIOLIB_LEGACY`) | renames | 0.25 d | 0.5 d |
| Encoder (0008, 0015, 0025; 0017 part) | compiles unchanged on 6.12; 6.18: `.remove_new`. The reserved-memory code was reworked upstream (`fdt_scan_reserved_mem` appears in the 6.18 size diff): the pool at 0x81800000 and CMA at 0x82c00000 must be checked at boot | rename | 0.25 d | 0.5 d |
| Device tree (0009, hunks of 0010, 0015, 0026) | applies; DTB 4,820 bytes on all three | none | 0 | 0 |
| SPI (0010) | applies, compiles (polled PIO controller, not spi-mem). The SPI-NOR/MTD core underneath changed: `/proc/mtd` and a read-only dump must match before any `flashw` | none | 0.25 d | 0.25 d |
| Outside the series | 29 files outside `docs/` name `patches/kernel-6.6` (CI pins, kernel workflow, AGENTS.md, CHANGELOG, CREDITS, the series README, `local-ci.sh`, `build-kernel-docker.sh`, `flash_budget.py`, `sbom.py`, 18 tests, `v3/dev/vi_gphys_probe.c`) plus 12 docs | new `patches/kernel-6.<n>/`, paths, workflow names | 1 d | 1 d |

Totals (desk work, port + build + review, no camera time): **about 5.5 days for 6.12, 7 days for 6.18**. 6.18 =
everything 6.12 needs, plus the `.remove_new` and timer renames (7 drivers).

rtl8xxxu upstream since 6.6 (`api.github.com/repos/torvalds/linux/commits?path=drivers/net/wireless/realtek/rtl8xxxu`):
**none of our patches is made obsolete.** Upstream has no EP0 64-byte block or write retry (0004 is about our host),
no `ampdu_rx` / `ampdu_tx` / `tx_atten` parameter and no counters. Worth knowing:
`d0b4b8ef083c` "8188f: Limit TX power index" (6.11; defaults when the efuse is blank, not in 6.6.163; complements
`tx_atten`), `1cd165adf314` concurrent mode for 8188f (2024-01), `d76a1abcf577` RX skb size with aggregation off
(already in 6.6.163, `rtl8xxxu_core.c:6593`), and the 2026 RX URB fixes (`6c080026ecc1` use-after-free on stop,
`9f7edf4e8584`, `4c58fb8944a2`, `2f77c6669410`, mainline 7.x) that stable trees take by their `Fixes:` tags.

## 4. Size

uImage = what goes into the kernel partition (`oipc.img`). `defconfig_cma` + `olddefconfig`, no other change unless
stated:

| Build | zImage | uImage | vs 6.6 | Margin to 0x1ce000 | Margin to 2 MiB |
|---|---|---|---|---|---|
| 6.6.163 (CI on `DEV`: 1,817,276 with GCC 13.3) | 1,812,440 | **1,817,324** | | 75,028 | 279,828 |
| 6.12.121 | 1,855,656 | **1,860,540** | +43,216 | 31,812 | 236,612 |
| 6.18.67 | 1,946,904 | **1,951,788** | +134,464 | **-59,436 (over)** | 145,364 |
| 6.12.121 + `LD_DEAD_CODE_DATA_ELIMINATION` | 1,667,384 | **1,672,268** | -145,056 | 220,084 | 424,884 |
| 6.18.67 + `LD_DEAD_CODE_DATA_ELIMINATION` | 1,748,728 | **1,753,612** | -63,712 | 138,740 | 343,540 |
| 6.18.67 + that + `DEBUG_BUGVERBOSE` off | 1,737,352 | **1,742,236** | -75,088 | 150,116 | 354,916 |

`vmlinux` text / data: 6.6 4,234,008 / 863,216; 6.12 4,388,420 / 873,404 (+3.6 % text); 6.18 4,620,212 / 902,444
(+9.1 %); 6.12 with dead-code elimination 3,873,004 / 808,020. `scripts/bloat-o-meter` 6.6 -> 6.18: +368 KB of
functions, +22 KB of data. Where it grew (text + data of the objects linked in, 6.6 / 6.12 / 6.18, bytes): `kernel`
637,636 / 662,840 / 751,895 (scheduler, timekeeping, pidfd, coredump); `mm` 336,285 / 363,860 / 391,653; `fs` 574,497
/ 600,472 / 626,793; `net/mac80211` 371,855 / 393,562 / 414,865 and `net/wireless` 245,077 / 252,066 / 267,344
(Wi-Fi 7 / MLO code we never use); `drivers/mmc` 106,157 / 107,961 / 115,922 (UHS-II); `block` 137,669 / 146,063 /
152,060; `arch/arm` 73,942 / 73,873 / 87,672 (the SHA-256 library now uses the ARM assembly, NEON variant included,
`CRYPTO_LIB_SHA256_ARCH`). `lib` is not comparable between versions (objects moved between `lib.a` and `vmlinux.a`).

**Dead-code elimination** (`CONFIG_LD_DEAD_CODE_DATA_ELIMINATION`, behind `EXPERT`, which we have): ARM gained
`HAVE_LD_DEAD_CODE_DATA_ELIMINATION` between 6.6 and 6.12 (the symbol appears in the 6.12 `olddefconfig`), so 6.6
cannot use it. It removes about 190 KB of compressed kernel on both targets. Sanity check on 6.18: same 267 initcalls,
same `__param` (0x820) and `.builtin_fw` sections, same 13 OF match tables; about 5,000 unreferenced symbols are gone
(30 of them in our drivers). It is new on ARM, so it is a change of its own, tried from the SD card.

Other trims, not measured (each needs a user-space check first): `CFG80211_WEXT`, `INPUT`, `COREDUMP`, `SYSVIPC`,
`AIO`. `CPU_MITIGATIONS` stayed y after `scripts/config -d`. WireGuard (about 70 KB of kernel,
roadmap) fits only with dead-code elimination on 6.18, or with the 2 MiB limit.

Limits of these figures: GCC 12.2, not CI's 13.3 (48 bytes apart on 6.6); 0020, 0023 and 0029 left out; mechanical
fixes only; new options at their `olddefconfig` defaults.

## 5. Recommendation: 6.18

1. **Same end of life.** kernel.org gives Dec 2028 to both; picking 6.12 saves 1.5 days of porting and gives nothing
   back in support time. 6.18 carries one more year of upstream fixes (mac80211, rtl8xxxu, USB, MMC), and the next
   port after 2028 starts from a newer base.
2. **Size is solvable.** 6.18 is 59 KB over 0x1ce000 as configured today, but with dead-code elimination it is
   1,753,612 bytes, smaller than today's 6.6 kernel, with 138 KB of margin (room for WireGuard).
3. **Fallback.** If dead-code elimination misbehaves on the camera and the owner keeps 0x1ce000, 6.12 without it
   fits (31.8 KB margin, less than half of today's). The port work is shared: 6.12 fixes are a subset of 6.18's.

Risks that are the same for both targets: the vb2 buffer-count change (section 3, ISP / VI), the rebase of 0020/0023,
USB host timing (our URB fixes), reserved memory at 0x81800000, the SPI-NOR core under `flashw`.

## 6. Plan (on `DEV`, one change at a time, SD card first)

1. Port in a fresh scratch volume with a git tree of `v6.18.y` (`git am -3`), into `patches/kernel-6.18/series/`,
   same numbers and names (tests and docs use them; `0013` stays a gap). `patches/kernel-6.6/` stays as it is: `main`
   and the 3.4.x line keep building 6.6 until the switch. One commit per patch group, prefix `[kernel-6.18]`.
2. Decide the vb2 buffer count (keep 3 buffers: `min_queued_buffers = vi_slots() - 1`, or keep the start threshold
   and accept 4) and check `MemAvailable` and CMA use at 1080p and 720p, with `NR3D=1`.
3. A second CI kernel job builds 6.18 next to 6.6 (artifact with its own name); gates unchanged (2 MiB, 0x1ce000).
4. Test 1, SD card, one camera, without dead-code elimination (the card has no length limit): `/proc/cmdline` holds the
   full initrd size; `/proc/iomem` pool at 0x81800000 and CMA 20 MiB at 0x82c00000; SYSCTRL 0x08 = 0x010213f0 (480
   MHz); `/proc/mtd` the same table as 6.6 and a read-only dump of each partition identical; I2C at 117 kHz and the
   sensor; both streams, audio, day / night, ONVIF, WebRTC; Wi-Fi with `ampdu_tx=0`, `tx_atten`, the counters; USB
   NAK counters; one hour of RTSP.
5. Test 2, the same with dead-code elimination (the only change). Then the 24 h soak (`nq/`) on **both** cameras from
   the SD card: zero frame loss, no kernel error, no reboot, no wedge.
6. Only then, with the owner's agreement for each camera, the web update writes the kernel (`imgcheck.sh` refuses it
   if larger than what that camera reads). The way back: the 3.4.x package, or the SD card.
7. Test-queue entry in the same commit as step 3 (what, switch = the previous `c66.img` on the card, tests above, pass
   criteria = step 5).

## 7. Decisions for the owner

1. **The 0x1ce000 ceiling:** keep it as a rule for every kernel (recommended: with dead-code elimination both targets
   fit), or lift it to 2 MiB. Lifting it means changing `flashload` on your two hand-installed cameras yourself
   (no project code may write the U-Boot environment); CI would then gate at 2 MiB only, and `imgcheck.sh` keeps
   protecting any camera that still reads less.
2. **6.12 or 6.18** (recommended: 6.18, section 5).
3. **Dead-code elimination** (`LD_DEAD_CODE_DATA_ELIMINATION`): accept it as a separate, SD-tested change (needed for
   6.18 under 0x1ce000).
4. **When:** start now on `DEV` (the 6.18 tree is at `.67`), or wait for Q2 / Q3 2027 as in `lts-maintenance.md`.
   Meanwhile, bump `main` / `DEV` to `v6.6.164`?
5. **Legacy GPIO numbers** (SD card detect in 0002, three audio GPIOs in 0007): convert to GPIO descriptors in the port,
   or later (`GPIOLIB_LEGACY` is still on by default in 6.18).
6. **WireGuard:** in the same release (after the soak, as its own change) or later.
