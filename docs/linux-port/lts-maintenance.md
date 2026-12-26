# LTS Maintenance Policy & 2027 Roadmap (`3.6.x`)

This document defines the long-term maintenance cadence for the TC100 Linux `6.18` LTS firmware (`3.6.x` line).
All upstream component versions and checksums live in one file: [`.github/ci-pins.sh`](../../.github/ci-pins.sh).

## 1. Current Stack (`3.6.0-rc1`, December 2026)

| Component | Current pin | Notes |
|---|---|---|
| **Linux kernel** | `v6.18.67` LTS | Sole supported kernel (`patches/kernel-6.18/`); Linux 6.6 retired at tag `archive/kernel-6.6` (`REF-06`) |
| **Buildroot** | `2025.02.20` LTS | 3-year LTS; routine `2025.02.x` bumps until `2027.02.1` LTS (spring 2027) |
| **Mbed TLS** | `4.1.2` LTS | Image TLS 1.2/1.3 & PSA Crypto (`v3/buildroot/package/mbedtls4`); `3.6.7` kept for host interop tests |
| **musl** | `1.2.6` | Camera userspace libc (`v3/musl/build-musl.sh`, cached in `build-firmware.yml` and `build-userspace.yml`) |
| **esbuild** | `0.25.12` | Pinned in `src/webui/package-lock.json` (`npm ci`) |

## 2. Automated Monthly Watch (Read-Only)

Workflow: [`.github/workflows/lts-watch.yml`](../../.github/workflows/lts-watch.yml) (runs on the 1st of every month
at 06:15 UTC, or manually via `workflow_dispatch`).

- Never modifies repository files or opens automated PRs.
- Generates a CycloneDX SBOM (`scripts/sbom.py`), runs `scripts/cve-report.sh`, and queries (`scripts/lts-watch.py`)
  upstream LTS tags (`Linux 6.18.y`, `Buildroot 2025.02.x`, `Mbed TLS 4.1.x`, and `3.6.x` host tests).
- Creates or updates a single GitHub issue (`Monthly LTS & CVE watch`) **only** when:
  - a new `Mbed TLS 4.1.x`, `Mbed TLS 3.6.x`, or `Buildroot 2025.02.x` point release is available,
  - `Linux 6.18.y` is at least 5 stable releases behind its pin, or
  - `cve-report.sh` flags at least 1 Buildroot CVE.

## 3. Update Cadence

- **Routine bump (every 3 months):**
  1. Update `LINUX618_TAG`/`LINUX618_COMMIT`, `BUILDROOT_TAG`/`BUILDROOT_COMMIT`, or
     `MBEDTLS4_VERSION`/`MBEDTLS4_SHA256` in `.github/ci-pins.sh` on `DEV`.
  2. Verify all kernel patches in `patches/kernel-6.18/series/` apply cleanly (`git apply --stat`) and run
     `sh tests/docker/local-ci.sh all`.
  3. Boot and verify on `IPCAM1` (SD card first when kernel changes) with `v3/dev/smoke-check.sh --full`, then merge
     `DEV` -> `main` and cut a `v3.6.x` release.
- **Urgent security bump (within 48 h):**
  - Any critical/high CVE affecting `Mbed TLS` (`tc100-httpsd`, `tc100-whep`, `tc100-fetch`), `Dropbear`,
    `wpa_supplicant`, or the Linux network stack bypasses the quarterly window.

## 4. Horizon 2027

- **Buildroot `2027.02` LTS:** Per Buildroot's policy (`docs/manual/release-engineering.adoc`), since `2025.02` only
  the first release of an odd year is LTS for three years (`2025.02`, `2027.02`, `2029.02`). Stay on `2025.02.x`
  until `2027.02.1` is released (spring 2027), then migrate on `DEV`.
- **Linux `6.18.y` LTS:** Follow stable point releases via `lts-watch.yml`; keep `uImage` under the `mtd1` budget
  (`1,892,352` bytes) and `stack.sqfs` well under `mtd5` (`3,747,840` bytes; currently ~`1.83 MiB`).
- **Mbed TLS `4.1.x` LTS:** Supported upstream to March 2029; continue routine point-release bumps.
- **CI maintenance:** Dependabot updates GitHub Actions SHA pins monthly (`.github/dependabot.yml`).
  Optional future improvement: a pre-built GHCR `tc100-ci` image to skip repeated `apt-get install` on CI shards.
