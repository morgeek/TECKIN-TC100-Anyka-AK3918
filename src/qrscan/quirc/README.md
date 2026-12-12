# quirc (vendored, one local patch)

QR-code recognition library by Daniel Beer, ISC licence (`LICENSE`, kept as is). Used by `tc100-qrscan`
(`src/qrscan/`, roadmap 3.5.0 R3, Wi-Fi provisioning by QR code, `docs/linux-port/upgrade-3.5/qr-wifi.md`).

- Upstream: https://github.com/dlbeer/quirc
- Pinned commit: `f2e4271ae43a15d9263704e07bc86cba5697d74d` (2026-10-28, "Merge pull request #158 from
  94xhn/fix/resize-int-overflow", after the decoder hardening of #159)
- Only the library is vendored: `lib/*.c`, `lib/*.h` and `LICENSE` of that commit, byte for byte (`git show
  <commit>:lib/<file>`). The upstream `demo/`, `tests/` and Makefile are not taken.
- Two local patches, kept as files in `../quirc-patches/` so a new upstream commit is re-vendored the same way
  (`git show <commit>:lib/identify.c > identify.c` then apply patches in order):
  - `0001-perspective-map-finite.patch` makes `perspective_map()` turn a NaN or out-of-range coordinate into -1
    (off the image) instead of converting it to int, which is undefined in C. Found by `tests/fuzz/fuzz_quirc.c`
    (audit DA-08, 2026-12-08).
  - `0002-fitness-all-version-bounds.patch` computes `info = &quirc_version_db[version]` only after the
    `version < 0 || version > QUIRC_MAX_VERSION` bounds check in `fitness_all()`. Found by `quirc_image` libFuzzer
    + UBSan (2026-12-12, `index -1 out of bounds`).
  Upstream `identify.c` SHA-256 before the patches:
  `adf6675f19dccbab1b247af8c873ca5c4a9ad6fcd6e7085a1f1f41f5509c5822`. Every other file is byte for byte upstream.
- Built with `-DQUIRC_FLOAT_TYPE=float` (the ARM926 has no FPU: single-precision soft-float calls are cheaper) and
  `-DQUIRC_MAX_REGIONS=65534` (with the default 254 a textured scene with sensor noise exhausts the region table on
  false finder candidates and no code is found). Cost while a frame is decoded: the region table in `struct quirc`
  (65534 x 16 B = 1 MB) and 16-bit labels (460 KB); `tc100-qrscan` peaks at about 2.2 MB during a window, 0 otherwise.
  Assertions are kept.

SHA-256 of the files as built (checked by `tests/test_qrscan.py`; `identify.c` with the local patch; an update changes
the commit above and this table together):

| File | SHA-256 |
|---|---|
| `LICENSE` | `a70ef3ea032998eead2e2c7573a170a809eae08e3ca134611f707eda5932c8a9` |
| `decode.c` | `d4468c55ecd0d2f905a6813513708005e6d609ef0a3d32a17673313c7552a7c1` |
| `identify.c` | `25b326f63044529f0c125a56756c8adde503ac8547cfabf2a3c138ca55baa3bd` |
| `quirc.c` | `08bc9d3ff87c1a031b85b2f52f0847e54e92df3dd53f7bc19a2c515116a8ce7b` |
| `quirc.h` | `49660ea710add2d6f304a1323f53190f5a2bf34db4dd160d633db0c3f22bfba5` |
| `quirc_internal.h` | `75bfd30b544fc94f63fbc36ac968db528b861586dac9dc6d0250886935082272` |
| `version_db.c` | `6764aa2f245085080e1e5cefd9dcd59b9727718a0d4606956e0502a57f5dff30` |
