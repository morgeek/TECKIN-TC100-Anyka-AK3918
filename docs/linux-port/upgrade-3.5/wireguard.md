# WireGuard in the Linux 6.18 kernel: study (no product change)

> **Implemented for rc7 (2026-12-09; owner's decisions of 2026-12-09: built in, `wgctl`, the camera dials its peer).**
> What shipped differs from section 4 in three points: keys come from `wgctl genkey` (X25519 of Monocypher, the library
> of `src/sigcheck`), not `wg`; peer 1 is the server the camera dials (endpoint + keep-alive 25) and "Add a phone" fills
> peers 2-8 with a `.conf` shown once as text (no QR code yet); the address `.1` of the tunnel subnet is left for the
> server. No route beyond the tunnel subnet is added. Test-queue entry `WIREGUARD-01`.

Study of 2026-12-09 on branch `wg-study` (from `DEV` `58a68351`). **Owner's decision of 2026-12-09:** "WireGuard dans le
noyau 6.18 : à évaluer après l'essai de 24 h (module, outil `wg`, page de réglage simple, éteint par défaut, sur `DEV`,
carte SD d'abord)", and for now "l'étude seulement". Nothing here changes code, a build, a config or a camera: the sizes
come from a scratch copy of the tree inside a Docker container. Context: the 6.18 port and the 0x1ce000 limit are in
[kernel-lts.md](kernel-lts.md) sections 2 and 4; the flash partitions in [../flash-budget.md](../flash-budget.md).

## Verdict

| Option | Fits? | Why |
|---|---|---|
| **WireGuard built in (`=y`)** | **Fits**, +25,096 bytes | uImage 1,779,596; margin to 0x1ce000 goes from 137,852 to **112,756** |
| WireGuard as a module (`=m`) | **Does not fit** under 0x1ce000 | the image has no module support today; `CONFIG_MODULES=y` alone costs +230,400 bytes (uImage 1,986,596 with WireGuard): 94,244 over 0x1ce000, 110,556 under 2 MiB |
| User space `wg` (wireguard-tools) | Fits | 21,456 bytes xz alone (about 1.4 % of the free `stack` room) |

Recommendation: **built in, off by default, nothing loaded or started until `WG_ENABLE=1`**. It costs five times less
than the roadmap's "about 70 KB" and costs no flash move. Nothing has to move: the module route is the only one that
would force a move (lifting the 0x1ce000 ceiling of the two hand-installed cameras to 2 MiB), and it gains nothing.

## 1. Kernel size (measured)

Method: the pinned `v6.18.67` tree of the `tc100-linux618` volume copied inside a container (`debian:bookworm`, GCC
12.2, `arm-linux-gnueabi-`), reset to `LINUX618_COMMIT`, the 33 patches of `patches/kernel-6.18/series/` applied,
`patches/kernel-6.18/defconfig` (dead-code elimination ON, as committed) + `olddefconfig` + the lines listed below,
`make zImage dtbs`, then `zImage` + DTB and `mkimage` like `tests/docker/local-ci.sh kernel618`. Committed files and the
volume were not changed (the volume was mounted read-only).

| Build | zImage | uImage | vs base | Margin to 0x1ce000 (1,892,352) | Margin to 2 MiB | vmlinux text + data |
|---|---|---|---|---|---|---|
| Base (`DEV` today, `MODULES` off) | 1,749,616 | **1,754,500** | | 137,852 | 342,652 | 4,075,336 + 836,140 |
| `CONFIG_WIREGUARD=y` | 1,774,712 | **1,779,596** | +25,096 | **112,756** | 317,556 | 4,149,584 + 838,740 |
| `CONFIG_MODULES=y` only | 1,980,016 | **1,984,900** | +230,400 | **-92,548 (over)** | 112,252 | 4,735,970 + 891,324 |
| `CONFIG_MODULES=y` + `WIREGUARD=m` | 1,981,712 | **1,986,596** | +232,096 | **-94,244 (over)** | 110,556 | 4,738,291 + 891,324 |

What `WIREGUARD=y` pulls in (`olddefconfig` result, nothing else was edited): `NET_UDP_TUNNEL=y`, `NET_IP_TUNNEL=y`,
`CRYPTO_LIB_CHACHA20POLY1305`, `CRYPTO_LIB_CHACHA` (+ the ARM scalar assembly `chacha-scalar-core.S`),
`CRYPTO_LIB_POLY1305` (+ `poly1305-armv4`), `CRYPTO_LIB_CURVE25519` (generic C: the ARM assembly is NEON only, ARMv7),
`CRYPTO_LIB_BLAKE2S_ARCH` (already y). No netfilter, IPv6 or `TUN` is needed (`CONFIG_IPV6` and `NETFILTER` stay off;
WireGuard then carries IPv4 only inside and outside, which is what the camera uses). `lib/crypto/*` objects use no
`crypto_alg` registration for WireGuard, so the existing `CRYPTO_*` options stay as they are.

Modules: `CONFIG_MODULES=y` brings back about 230 KB although dead-code elimination stays on (exported symbols and the
module loader keep code that is otherwise unreferenced; I did not break the 230 KB down further, it is the measured
figure). The seven modules (`wireguard`, `ip_tunnel`, `udp_tunnel`, `libchacha`, `libchacha20poly1305`, `libpoly1305`,
`libcurve25519`), stripped with `--strip-debug`: **155,276 bytes, 53,364 after `xz -9`, file by file** (`wireguard.ko` 70,656 /
25,280). Those would sit in `stack` (see section 3). So the module route costs 232 KB of kernel plus 53 KB of `stack`, against 25 KB for the
built-in code, and breaks the kernel limit. Without `MODULE_UNLOAD` and without `MODVERSIONS` (the
defconfig's choice; kept in the measurement) a module could only be loaded once per boot, which suits a switch that is
off by default.

## 2. RAM and CPU (estimated from the code, no camera run)

| Item | Estimate | Basis |
|---|---|---|
| Kernel image in RAM | **+76.8 KB** (text + data 4,149,584 + 838,740 vs 4,075,336 + 836,140; bss -192) | `size vmlinux`, section 1; paid always, WireGuard on or off, because it is built in |
| Interface `wg0` up, no peer | about **30-35 KB** | `wg_device_init()`: `ptr_ring` of `MAX_QUEUED_INCOMING_HANDSHAKES` = 4096 pointers (16 KB, 4 bytes each), two crypt rings of `MAX_QUEUED_PACKETS` = 1024 (4 KB each, one CPU), 3 workqueues, the `net_device` and the allowed-IP tables |
| One peer | about **10-12 KB** | per-peer `tx`/`rx` rings 1024 pointers (8 KB), `wg_peer` + handshake + keypairs about 2 KB, allowed-IP nodes 64 bytes each; sk_buffs in flight come from the normal network memory |
| Total when on | **about 45 KB**, plus 77 KB for the image | against about 17 MB `MemAvailable` while one client streams (README, known-issues) |

CPU: ChaCha20-Poly1305 here is the portable path (ARMv5 has no NEON): ARM scalar ChaCha about 15-18 cycles per byte,
Poly1305-armv4 about 6-8, so about 20-25 cycles/byte for seal or open (my estimate from the instruction mix, not a benchmark). At the
core PLL of 480 MHz (the CPU clock was not re-checked), **about 20 MB/s (160 Mbit/s) of pure crypto**; with the copy, the 16 KB D-cache misses and the USB Wi-Fi path
(RTL8188FU, 1T1R, far below that) the tunnel will not be CPU bound. A main stream of 4 Mbit/s plus a sub stream of 1
Mbit/s costs about **1-2 % of one core** for the crypto. A handshake is 3 Curve25519 operations on the generic C code,
roughly 1-3 million cycles each (estimate): **under 30 ms**, every 2 minutes at most per peer, nothing with a keep-alive of 25 s.
None of this was measured on the SoC (no camera run): test 4 of the plan measures `iperf3` and `top`.

## 3. User space

`ip link add wg0 type wireguard` is not possible with the image's busybox (`v3/buildroot/board/tc100/busybox.fragment`
keeps `FEATURE_IP_ADDRESS/LINK/ROUTE`; no `wireguard` link type in that applet, and no generic netlink). Options, measured where possible:

| Option | Size in `stack.sqfs` | Notes |
|---|---|---|
| **wireguard-tools `wg`** (`ba8556c`, 2026-11-10), cross built `-Os -ffunction-sections --gc-sections`, glibc dynamic | **52,004 bytes stripped, 21,456 after `xz -9` alone** (text 47,184, data 1,840, bss 6,772) | what Buildroot's `BR2_PACKAGE_WIREGUARD_TOOLS` builds (a musl build was not measured, expect about the same); `wg` embeds its own netlink code (no libmnl) and does `genkey`/`pubkey`/`set`/`show`/`setconf` |
| `wg` + busybox `ip` | same | **not enough**: `wg` never creates the link (`wg-quick` does, with `ip link add`), and busybox `ip link add` has no `wireguard` type (read from the busybox applet, not run on the camera) |
| `wg` + iproute2 | `ip` about 600 KB, 150 KB xz | too much for one command; rejected |
| **Tiny C helper** (`src/wgctl`): RTM_NEWLINK with `IFLA_INFO_KIND` "wireguard", then `WG_CMD_SET_DEVICE` over generic netlink, plus `genkey`/`pubkey` (Curve25519 from Mbed TLS 4.1 `libtfpsacrypto` already in the image, or the 100 lines of `curve25519.c` of wireguard-tools) | estimated 8-12 KB, not built | replaces `wg` and `ip`, reads the single config file, no shell parsing of keys; more work and a new binary to keep |

Budget: `stack.sqfs` is **1,482,752** bytes against the `stack` partition **3,747,840** (`STACK_MAX` of `v3/build-stack.sh`
2,830,336 in the repository, see flash-budget.md for the F6 figures): `wg` takes 1.6 % of the free room of `STACK_MAX`
(1,347,584), the seven modules 4.0 %. Plenty either way. The kernel is the tight part, not `stack`.
Recommended: a small `wgctl` helper that creates the link (and can generate keys); `wg` stays optional for `show` and
debugging (21 KB). Decision for the owner: accept `wgctl` (about 300 lines of C, to be written) or ship iproute2's `ip`
(about 150 KB xz). I recommend `wgctl`.

## 4. Proposed design (off by default)

- **Single source:** `/mnt/config/wireguard.conf` (copy of `config/wireguard.conf.dist`, 0600, in `cfga` like the other
  `.conf`), keys `WG_ENABLE=0`, `WG_ADDRESS=10.99.0.2/24`, `WG_LISTEN_PORT=51820`, `WG_PRIVATE_KEY`, and one block per
  peer (`WG_PEER1_PUBKEY`, `WG_PEER1_ALLOWED=10.99.0.3/32`, `WG_PEER1_ENDPOINT=` empty when the phone dials in,
  `WG_PEER1_KEEPALIVE=25`). No key is duplicated in `boot.conf`; `autorun-linux66.sh` only runs the `wireguard` control
  script, like the other services (`controlscripts/*`).
- **Service script** `controlscripts/wireguard` (start / stop / status), listed in Services, **off** and not started at
  boot until the owner switches it on and ticks Boot; `wgctl` creates `wg0`, loads the keys and peers from the file and sets `WG_ADDRESS`. No route to the whole `AllowedIPs` of the phone is added beyond its own /32.
- **Settings page:** "Settings > Network > VPN (WireGuard)": switch, listen port, the camera public key, one "Add a phone"
  button. Keys are **generated on the camera** (`wg genkey`, `wg pubkey`); the camera private key is written 0600 and
  **never returned by any API** (the page shows only the public key). "Add a phone" generates the peer key pair on the
  camera, builds the phone's `.conf` (its private key, the camera public key, the endpoint `HOST:51820`, the allowed
  address) and returns it **once** to the browser as a text and a QR code drawn client-side (a small JS QR encoder in the
  bundle; the repository's `src/qrscan` only decodes); the phone private key is not stored after that, only its public
  key. CSRF and password rules are those of the other settings.
- **Firewall and `netacl`:** the kernel has **no netfilter**, so no packet filter exists, and none is added. Isolation
  comes from the cryptokey routing (a peer can only send from its `AllowedIPs`) and from `src/netacl`, which closes
  `accept()` of connections from outside `TC100_NET_ALLOW`. `netacl_allow_list` must add the `wg0` subnet when
  `WG_ENABLE=1` (derived from `WG_ADDRESS`, never typed again in `NET_ALLOW_EXTRA`), otherwise the VPN client is refused
  by the web page, telnet and FTP. `netacl` only checks IPv4 `accept()` of the programs that load it (telnetd, ftpd,
  httpfront, httpsd, tc100_rtsp, onvifd, whep): dropbear (ssh) is **not** covered, as today.
- **Services reachable through `wg0`:** all those that bind 0.0.0.0 (web 80/443, RTSP 554, ONVIF, WHEP, ssh 22, FTP and telnet
  when enabled), with their own passwords. The tunnel does not open any new port on the LAN except **UDP 51820**, which
  stays silent to packets that are not from a known peer. Forward that port on the router only when the phone dials in;
  with `WG_PEER1_ENDPOINT` set and a keep-alive, the camera dials out and no port forward is needed.
- **Boot safety:** with `WG_ENABLE=0` (default) no code runs; a wrong key or subnet only leaves `wg0` down; the existing
  boot guard and rescue shell do not depend on it; the unit starts after the Wi-Fi and is never in the initramfs.

## 5. Risks

| Risk | Size | Mitigation |
|---|---|---|
| Kernel margin 137,852 -> 112,756 | -18 %; fine for the two hand-installed cameras | the `kernel-size` gate (0x1ce000) stays; a later kernel growth of 112 KB is the new budget |
| Dead-code elimination is not yet validated by the 24 h soak | the whole premise | WireGuard waits for that result (decision of 2026-12-09); WireGuard changes nothing in DCE |
| Module route | breaks 0x1ce000 by 94 KB | not recommended; lifting the ceiling needs the owner to edit the U-Boot variable of his two cameras himself, never project code |
| `wg genkey` needs a seeded RNG | `getrandom()` blocks until the CRNG is initialised; the board has no hardware RNG known to the kernel | test after a cold boot; fall back to waiting for `/proc/sys/kernel/random/entropy_avail` or refuse to generate a key before that |
| Clock: WireGuard rejects handshakes with a time stamp older than the last one, and the camera has no RTC | a wrong boot time (1970) before NTP | `WG` start after NTP sync; the TAI64N counter only has to increase |
| RAM during streaming | about 45 KB + 77 KB | negligible against 17 MB; checked in test 2 |
| Wi-Fi MTU | 1420 inside the tunnel on a 1500 link | `wg0` MTU 1380 default, RTSP/TCP unaffected, RTP/UDP 1316-byte packets fit |
| Attack surface | a UDP listener in the kernel | silent to unknown peers (no reply without a valid MAC1); upstream-reviewed code, 6.18 LTS fixes arrive by the normal stable bump |
| Owner's rule | keys never in the repository or chat | the keys are generated on the camera and the repository only ships `wireguard.conf.dist` with empty keys |

## 6. Test plan (SD card first, IPCAM1, branch `DEV`)

1. **Build**: `[wireguard]` change in `patches/kernel-6.18/defconfig` only (`CONFIG_WIREGUARD=y`, nothing else), CI
   `kernel618` green and uImage = 1,779,596 +/- 100 bytes (gate unchanged); test-queue entry `WIREGUARD-01` with the
   switch "boot without the new `c66.img`" and `WG_ENABLE=0` as the way back.
2. **SD boot, WireGuard off:** `/proc/cmdline`, MemAvailable before and after (expect -77 KB), 1 h RTSP, identical
   frame counters to `KERNEL-6.18-DCE`; `ls /sys/module/wireguard` exists, `/proc/net/dev` has no `wg0`.
3. **WireGuard on, LAN:** `wg genkey` after a cold boot (RNG), bring `wg0` up with one peer on the owner's phone over
   the camera's Wi-Fi; `wg show` handshake under 1 s, `ping`, the web page, RTSP main and sub through the tunnel;
   `netacl` accepts the tunnel subnet (web, telnet) and still refuses a foreign address.
4. **Measure:** `iperf3` through the tunnel (expect Wi-Fi bound), `top` CPU while streaming 1080p H.265 through the tunnel
   for 1 h (expect +1-2 %), MemAvailable with 1 peer (expect -45 KB), `slabtop` for the rings.
5. **Remote case:** the phone on mobile data with the router forwarding UDP 51820; then camera-dials-out mode.
6. **Soak:** the overnight queue `nq/` with `WG_ENABLE=1` and a keep-alive of 25 s: no kernel error, no reboot, no wedge.
7. Only then, with the owner's agreement for each partition, a flash write of the kernel; `imgcheck.sh` already refuses
   an image above what a camera reads.

## 7. Questions for the owner

1. Accept **built in** (`=y`, +25 KB, 112,756 bytes of margin kept) and drop the module idea.
2. Accept the helper `wgctl` (small C, own netlink) or ship iproute2's `ip` next to `wg`.
3. Camera as the dialing peer (`PersistentKeepalive`, no port forward) first, or a listening port first.
