# Linux 6.6 series for the TECKIN TC100 (AK3918EV300)

32 patches on top of the stable tag `v6.6.164` (`.github/ci-pins.sh`; written against `v6.6` and rebased, see
`docs/linux-port/upgrade-3.2/kernel.md`), one per subsystem or feature, numbered `0001` to `0033`: `0013` is a gap
(see below), the numbers are not shifted so that the names used in the docs and tests stay valid:

    git clone --depth 1 -b v6.6.164 https://git.kernel.org/pub/scm/linux/kernel/git/stable/linux.git
    cd linux && git am ../patches/kernel-6.6/series/*.patch   # or: git apply

The series is the only source of the kernel changes (CI applies it with `git am`).
Configuration: `../defconfig_cma` (copy to `.config`, then `make olddefconfig`).
The RTL8188FU firmware is embedded: put `rtlwifi/rtl8188fufw.bin` from linux-firmware (tag 20241017) in `firmware/` of the
kernel tree first (CI and `scripts/build-kernel-docker.sh` download it and check its SHA-256, kept in `.github/ci-pins.sh`).

Whitespace warnings from `git apply` come from the vendor-derived drivers and are harmless.

`0005` drives the I2C controller in poll mode only: the vendor interrupt mode (`AK39_I2C_INTERRUPT_MODE`, which never
built) and the `free_irq` calls on the never-requested IRQ were removed on 2026-12-07 (AU-42, `[kernel-clean]`), with the
unused `regs` member of `struct ak39_venc` (`0008`); the later patches of both files only had their line numbers moved.

The memory guards of the stray-DMA hunt were removed on 2026-12-07 (AU-42, `[kernel-guards]`, owner's decision of
2026-11-25): `ak39_vi.guard` from `0006` and the encoder pool guard zones (`ak39_venc.guard`) from `0008`, as if they had
never been written; the later patches of both drivers only had their line numbers and context moved.

`0013` (USB host: optional 32-bit FIFO access, `otg_hs.fifo32`, off by default) was dropped on 2026-12-07 (AU-42,
`[kernel-0013]`): no gain measured in rc7 (HW-03, `docs/linux-port/archive/test-queue-archive.md`), decided "not the default".
The USB host source is the one before `0013` again (the byte loops of `out_packet()` and `done()`); `0021`, `0022` and
`0024` only had their line numbers and context moved. Do not reuse the number `0013`: new patches take the next free
number at the end.

How these clean-ups are made: the series is applied with `git am` in the kernel tree of the Docker volume `tc100-linux66`
(`tests/docker/local-ci.sh kernel`), the commits are edited there (`git rebase`), and only the patches whose
`git format-patch -N` text changed are written back, each keeping its file name and first `From <hash>` line.
