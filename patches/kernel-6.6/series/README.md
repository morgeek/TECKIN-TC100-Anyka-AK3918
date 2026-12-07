# Linux 6.6 series for the TECKIN TC100 (AK3918EV300)

32 patches on top of the stable tag `v6.6.163` (`.github/ci-pins.sh`; written against `v6.6` and rebased, see
`docs/linux-port/upgrade-3.2/kernel.md`), one per subsystem or feature:

    git clone --depth 1 -b v6.6.163 https://git.kernel.org/pub/scm/linux/kernel/git/stable/linux.git
    cd linux && git am ../patches/kernel-6.6/series/*.patch   # or: git apply

The series is the only source of the kernel changes (CI applies it with `git am`).
Configuration: `../defconfig_cma` (copy to `.config`, then `make olddefconfig`).
The RTL8188FU firmware is embedded: put `rtlwifi/rtl8188fufw.bin` from linux-firmware (tag 20241017) in `firmware/` of the
kernel tree first (CI and `scripts/build-kernel-docker.sh` download it and check its SHA-256, kept in `.github/ci-pins.sh`).

Whitespace warnings from `git apply` come from the vendor-derived drivers and are harmless.

`0005` drives the I2C controller in poll mode only: the vendor interrupt mode (`AK39_I2C_INTERRUPT_MODE`, which never
built) and the `free_irq` calls on the never-requested IRQ were removed on 2026-12-07 (AU-42, `[kernel-clean]`), with the
unused `regs` member of `struct ak39_venc` (`0008`); the later patches of both files only had their line numbers moved.
