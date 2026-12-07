# `[mbedtls4]`: Mbed TLS 3.6 LTS -> 4.x (roadmap 3.5.0, item R2), study

**Owner's decisions (2026-12-07):** target **Mbed TLS 4.1.x LTS** (supported until March 2029); **curl, libcurl and
`FETCH_CURL` are removed in 3.5.0** (one Mbed TLS in the image: our own `mbedtls4` package); no 3.6.8 bump on `main`
in the meantime (wait for R2); everything on `DEV` (the dual-version step does not go to `main` early). WHEP key
derivation (coordinator's choice): keep our own PRF, rewritten on PSA HMAC (same bytes, least browser risk); the 4.x
keying-material exporter can replace it later in a separate change.

Study of 2026-12-07 on branch `mbedtls4-study` (from `DEV` `5daa69e3`). Nothing here changes code: it is the evidence
and the plan for item R2 of [../a-faire-implementeur.md](../a-faire-implementeur.md) ("Feuille de route 3.5.0") and
milestone 3 of [../lts-maintenance.md](../lts-maintenance.md) section 3. The previous move (2.28 -> 3.6) is in
[../upgrade-3.2/base.md](../upgrade-3.2/base.md). Nothing in R2 touches the kernel, U-Boot or the flash layout; the
way back is a web update with a 3.4.x package or the 3.0 SD card.

## 1. Upstream (checked 2026-12-07)

| Item | Finding | Evidence |
|---|---|---|
| Releases | 4.0.0 (2025-10-15), 4.1.0 (2026-03-31), 4.1.1 (2026-07-07), **4.1.2** (2026-11-16), 4.2.0 (2026-07-07), **4.3.0** (2026-11-16) | `git ls-remote --tags https://github.com/Mbed-TLS/mbedtls.git`; `ChangeLog` of the 4.3.0 and 4.1.2 tags |
| LTS | supported LTS branches: `mbedtls-3.6` (to **March 2027**) and **`mbedtls-4.1`** (released March 2026, to **March 2029**); new LTS every 18 months, 3 years each | `BRANCHES.md` lines 11-30 of the 4.3.0 tarball |
| 3.6 line | **3.6.8 was released on 2026-11-16 with security fixes** (TLS 1.2 resumption with a TLS 1.3 ticket, TLS 1.3 transform leak); we ship 3.6.7. Buildroot `2025.02.20` and Buildroot `master` both still have 3.6.7 | `ChangeLog` of `mbedtls-3.6.8`; `package/mbedtls/mbedtls.mk:7` at `2025.02.20` and at `master` |
| TF-PSA-Crypto | the crypto was split into its own repository (`Mbed-TLS/TF-PSA-Crypto`, tags `v1.0.0` .. `v1.3.0`); Mbed TLS takes it as a submodule, and the **release tarball `mbedtls-4.x.y.tar.bz2` carries it** in `tf-psa-crypto/` (one download, one hash). 4.3.0 = TF-PSA-Crypto 1.3.0 | `git ls-remote` of both repositories; `docs/4.0-migration-guide.md` "Repository split"; the 4.3.0 tarball (SHA-256 `1c87cba0...381d18`) |
| Build system | **CMake only** (GNU Make and the Visual Studio files are gone). `whep-musl.sh` / `whep-interop.sh` use `make lib` today and must move to CMake | migration guide "CMake as the only build system" (lines 16-24) |
| Libraries | `libmbedtls`, `libmbedx509`, **`libtfpsacrypto`** (SONAME `libtfpsacrypto.so.2` in 4.3.0). `libmbedcrypto.{a,so.*}` is still installed as a byte copy under the historical name, so `-lmbedcrypto` still links (curl's configure relies on it), and `mbedcrypto.pc` says `-ltfpsacrypto`. `libmbedx509` links `libtfpsacrypto` | `library/CMakeLists.txt:198-225`, `:266-300`; `pkgconfig/mbedcrypto.pc.in:10`; the PoC install tree (section 4) |
| Configuration | crypto and platform options moved to **`tf-psa-crypto/include/psa/crypto_config.h`** (mandatory; mechanisms are `PSA_WANT_*`, `MBEDTLS_PSA_CRYPTO_CONFIG` is always on); `include/mbedtls/mbedtls_config.h` keeps only TLS and X.509 options. `scripts/config.py` edits the right file by itself. `check_config.h` is gone | migration guide "Configuration file split" (lines 96-114, 219-250) |
| Crypto API | **PSA is the only crypto API.** Removed headers include `aes.h`, `bignum.h`, `cipher.h`, `ctr_drbg.h`, `entropy.h`, `ecp.h`, `ecdsa.h`, `ecdh.h`, `gcm.h`, `chachapoly.h`, `sha*.h`, `hkdf.h`, `hmac_drbg.h`, `rsa.h`. `md.h` stays for hashes only (`mbedtls_md_hmac*` are now private), `pk.h` stays reduced (parse/write keys, sign/verify) | TF-PSA-Crypto `docs/1.0-migration-guide.md` "No direct access to specific algorithms" (lines 260-315), "Reduced md.h" (831-840), "PK module" (842-927) |
| RNG | no application RNG any more: no entropy / CTR_DRBG contexts, every `f_rng, p_rng` pair is removed (`mbedtls_pk_parse_key[file]`, `mbedtls_x509write_crt_pem/der`, `mbedtls_ssl_cookie_setup`, `mbedtls_ssl_ticket_setup`), `mbedtls_ssl_conf_rng()` is removed; `psa_crypto_init()` is required before any crypto, key or certificate parse; random bytes come from `psa_generate_random()`. The built-in entropy source (getrandom / `/dev/urandom`) is on by default (`MBEDTLS_PSA_BUILTIN_GET_ENTROPY`) | 4.0 guide "No random generator instantiation", "Function prototype changes" (lines 274-281, 526-614); TF-PSA guide "Random number generation configuration" (659-830) |
| PK | `mbedtls_pk_setup()`, `mbedtls_pk_ec()`, `mbedtls_pk_info_from_type()`, `mbedtls_pk_type_t` removed: a key pair is generated with `psa_generate_key()` and handed to PK with `mbedtls_pk_copy_from_psa()` or `mbedtls_pk_wrap_psa()` (ex `mbedtls_pk_setup_opaque`) | TF-PSA guide lines 849-892 |
| TLS 1.2 | **kept** (TLS 1.2 and 1.3 both on by default, `mbedtls_config.h:640`, `:655`); `USE_PSA_CRYPTO` is now always on, so the TLS 1.2 handshake runs on PSA. Removed from (D)TLS 1.2: RSA key exchange (no forward secrecy), DHE-RSA, DHE-PSK, RSA-PSK, static ECDH; curves of 224 bits or less; DES/3DES and PKCS#12; `mbedtls_ssl_conf_min/max_version()`, `..._curves()`, `..._sig_hashes()`, `..._dh_param_*()`; `MBEDTLS_SSL_DTLS_CONNECTION_ID_COMPAT` | 4.0 guide lines 252-260, 373-524; TF-PSA guide 456-462 |
| DTLS-SRTP | **kept** (`MBEDTLS_SSL_DTLS_SRTP`, still off by default, `mbedtls_config.h:533`); `mbedtls_ssl_get_dtls_srtp_negotiation_result()`, `mbedtls_ssl_set_export_keys_cb()`, `MBEDTLS_SSL_KEY_EXPORT_TLS12_MASTER_SECRET`, `mbedtls_ssl_conf_dtls_cookies()` are present; the field `chosen_dtls_srtp_profile` is still `MBEDTLS_PRIVATE`. New since 4.0: **`mbedtls_ssl_export_keying_material()`** (RFC 5705 exporter, on by default `MBEDTLS_SSL_KEYING_MATERIAL_EXPORT`) | `include/mbedtls/ssl.h:1126`, `:1275`, `:2770`, `:3035`, `:4453`, `:5827`; `ChangeLog` 4.0.0 entry (line 457) |
| X.509 write | **kept** (`MBEDTLS_X509_CRT_WRITE_C`, `PEM_WRITE_C`, `PK_WRITE_C` present); `set_serial()` removed (we already use `set_serial_raw`), the writers lose the RNG pair. `MBEDTLS_OID_C` and the OID lookup functions are gone (`oid.h` keeps the OID string macros) | 4.0 guide lines 358-362, 534-573, 616-622 |
| Private access | defining `MBEDTLS_ALLOW_PRIVATE_ACCESS` also turns on `MBEDTLS_DECLARE_PRIVATE_IDENTIFIERS`, which re-declares removed functions such as `mbedtls_md_hmac()`; upstream says do not rely on it | `tf-psa-crypto/drivers/builtin/include/mbedtls/private_access.h:30-49`; 4.0 guide 286-318 |

## 2. Mbed TLS consumers in the image

Our three programs are the only consumers on the camera. `src/sigcheck` uses Monocypher 4.0.2
(`sigcheck.c:3`, `:30-31`), not Mbed TLS. The fuzz harnesses do not link Mbed TLS (`tests/test_fuzz_setup.py:59`
asserts it). In Buildroot `2025.02.20`: `wpa_supplicant` 2.12 and `hostapd` 2.12 use `CONFIG_TLS=internal` when
OpenSSL is absent (`wpa_supplicant.mk:158-161`, `hostapd.mk:30-33`), dropbear has its own libtomcrypt; **curl 8.23.0**
is the only other one (`libcurl.mk:74-78`, `BR2_PACKAGE_LIBCURL_MBEDTLS` is the only TLS choice our defconfig
allows). curl is already out of `stack.sqfs` since `3.4.0-dev1` (F3 PASS; `v3/build-stack.sh:203-205`, `:221`);
it is only the SD-card fallback of `FETCH_CURL=1` (`config/boot.conf.dist:383-389`, `v3/autorun-linux66.sh:193-195`).

API use, counted with `grep -o '\b\(mbedtls\|psa\)_[a-z0-9_]*'` (distinct names / occurrences):

| Program | Lines | SSL/TLS | X.509 parse | X.509 write | PK | RNG (entropy, CTR_DRBG) | Hash / MAC | PSA |
|---|---|---|---|---|---|---|---|---|
| `src/httpsd/tc100_httpsd.c` (TLS 1.2 server, tickets, cache, self-signed P-256) | 1065 | 41 names (incl. ticket 6, cache 7) | 5 | 13 | 9 | 9 (`ctr_drbg_random` x7) | 0 | 1 (`psa_crypto_init`) |
| `src/whep/tc100_whep.c` (DTLS-SRTP server, fingerprint) | 949 | 26 | 5 | 11 | 9 | 7 (`ctr_drbg_random` x6) | 4 (`mbedtls_md`, `md_hmac` x3, `md_info_*`) | 2 |
| `src/fetch/tc100_fetch.c` (TLS client, CA bundle) | 1229 | 19 | 3 | 0 | 0 | 7 | 0 | 1 |

What each group becomes:

| 3.6 call (our use) | 4.x | Where |
|---|---|---|
| `mbedtls_entropy_*`, `mbedtls_ctr_drbg_seed/free`, `mbedtls_ssl_conf_rng()` | deleted; `psa_crypto_init()` once at start (already there, guarded by `MBEDTLS_PSA_CRYPTO_C`, which 4.x still defines) | httpsd `:104-105`, `:331`, `:948-950`, `:1062-1063`; whep `:95-96`, `:677`, `:888-889`; fetch `:239-240`, `:271-283` |
| `mbedtls_ctr_drbg_random()` for our own bytes (cert serial, ICE ufrag/pwd, `rnd()`) | `psa_generate_random()` | httpsd `:255`; whep `:133` |
| `mbedtls_pk_parse_key[file](..., f_rng, p_rng)` | same call without the RNG pair | httpsd `:233`, `:308`; whep `:171`, `:198-199` |
| `mbedtls_pk_setup(MBEDTLS_PK_ECKEY)` + `mbedtls_ecp_gen_key(SECP256R1, mbedtls_pk_ec(k), ...)` | `psa_generate_key()` (`PSA_KEY_TYPE_ECC_KEY_PAIR(PSA_ECC_FAMILY_SECP_R1)`, 256 bits, usage sign + export, `PSA_ALG_ECDSA_ANY` / deterministic) then `mbedtls_pk_copy_from_psa()` and `psa_destroy_key()`; the PEM writers are unchanged | httpsd `:249-250`; whep `:176-177` |
| `mbedtls_x509write_crt_pem(..., f_rng, p_rng)` | without the RNG pair | httpsd `:297`; whep `:191` |
| `mbedtls_ssl_ticket_setup(&t, f_rng, p_rng, MBEDTLS_CIPHER_AES_128_GCM, 86400)` | `mbedtls_ssl_ticket_setup(&t, PSA_ALG_GCM, PSA_KEY_TYPE_AES, 128, 86400)` | httpsd `:342-343` |
| `mbedtls_md_hmac()` (the TLS 1.2 PRF for the SRTP keys) | compiles today only because of `MBEDTLS_ALLOW_PRIVATE_ACCESS` (`whep:36`); replace the whole master-secret export + `prf256()` by **`mbedtls_ssl_export_keying_material(ssl, km, 60, "EXTRACTOR-dtls_srtp", 19, NULL, 0, 0)`** (RFC 5764 section 4.2), or by `psa_mac_compute(PSA_ALG_HMAC(PSA_ALG_SHA_256))` if the exporter is not wanted | whep `:252-280`, `:521`, `:686` |
| `info.MBEDTLS_PRIVATE(chosen_dtls_srtp_profile)` with `MBEDTLS_ALLOW_PRIVATE_ACCESS` | still a private field in 4.3 with no accessor; drop the global define (it re-opens every removed function) and keep the one field read through `MBEDTLS_PRIVATE()` (expands to `private_chosen_dtls_srtp_profile`), or rely on offering a single profile | whep `:35-36`, `:515` |
| `mbedtls_md(SHA-256)` (certificate fingerprint) | unchanged (hash part of `md.h` stays public) or `psa_hash_compute()` | whep `:209` |
| `mbedtls_ssl_conf_min_version()` (2.28 branch) | removed; the `#if MBEDTLS_VERSION_NUMBER >= 0x03000000` branch already uses `..._min_tls_version()` | fetch `:278-282` |
| `#if defined(MBEDTLS_CHACHAPOLY_C)`, `defined(MBEDTLS_ECP_DP_CURVE25519_ENABLED)` | **silent trap**: these legacy symbols no longer exist, so ChaCha20-Poly1305 and X25519 would be dropped without an error; test `PSA_WANT_ALG_CHACHA20_POLY1305` and `PSA_WANT_ECC_MONTGOMERY_255` (both on by default, `crypto_config.h:54`, `:95`) | httpsd `:121`, `:128`, `:333`; `tests/test_httpsd.py:150` |
| Everything else (`ssl_setup/handshake/read/write/close_notify`, `conf_ciphersuites/groups/own_cert/authmode/ca_chain`, session cache, tickets write/parse, DTLS timer/MTU/cookies/SRTP profiles, `x509_crt_parse[_file]`, `x509write_crt_set_*`, `pk_write_key_pem`, `ssl_set_hostname`, `get_verify_result`, `get_peer_cert`) | unchanged | |

**curl 8.23.0 builds against Mbed TLS 4** in its sources: `lib/vtls/mbedtls.c` guards the DRBG/entropy code with
`MBEDTLS_VERSION_NUMBER < 0x04000000` and uses `psa_generate_random()` / `psa_hash_compute()` (lines 47-101, 669,
719, 867-893, 1530-1658 of the `libcurl-8.23.0` build tree in the `tc100-br-up` volume); `m4/curl-mbedtls.m4` links
`-lmbedtls -lmbedx509 -lmbedcrypto`, which 4.x still provides. Not built in this study. But Buildroot's `libcurl`
depends on Buildroot's own `mbedtls` package (3.6.7), so curl only follows if that package itself moves to 4.x.

## 3. Build integration

Buildroot has no Mbed TLS 4 package (`2025.02.20` and `master`: 3.6.7, no `package/tf-psa-crypto`), and an external
package cannot reuse the name `mbedtls`. Options:

| Option | What | For | Against |
|---|---|---|---|
| **A (recommended)** | our package `v3/buildroot/package/mbedtls4` (pkg-cmake, the release tarball with `tf-psa-crypto/`, a `.hash`, `ENABLE_PROGRAMS=OFF`, `ENABLE_TESTING=OFF`, shared libraries), the slim configuration as a configure hook; the three `tc100-*` packages depend on it; **`BR2_PACKAGE_MBEDTLS` and `BR2_PACKAGE_LIBCURL*` removed** from `tc100_defconfig` (and the `FETCH_CURL=1` fallback with them) | one Mbed TLS in the image, same layout as today (`/usr/lib`, `-lmbedtls -lmbedx509 -ltfpsacrypto`), `build-stack.sh` follows the `NEEDED` entries as now | needs the owner's word to drop curl; we maintain a 40-line recipe and its hash bumps (lts-watch) |
| B | option A, but keep Buildroot's `mbedtls` 3.6 for curl (SD only) until March 2027, installing 4.x under its own prefix (`$(STAGING_DIR)/usr/lib/mbedtls4`, `include/mbedtls4`) | curl fallback kept | two copies of the same headers and unversioned `.so` names in staging and target; easy to link the wrong one; 3.6 is out of support in March 2027 anyway |
| C | static Mbed TLS 4 linked into each of the three programs (like `whep-musl.sh` builds it) | no shared-library change | three copies of the TLS/X.509/PSA code (`--gc-sections` keeps most of it: handshake, X.509, ECC, AEAD); larger than the shared set for three users |
| D | patch Buildroot's `package/mbedtls` to 4.x (version, hash, the threading hook moves to `crypto_config.h`) | curl comes along unchanged | edits a Buildroot core package; the `MBEDTLS_ENABLE_THREADING` sed of `mbedtls.mk:23-29` silently stops working in 4.x |

Slim configuration translated (4.3.0 names; `MBEDTLS_SLIM_CONFIG` of `v3/buildroot/external.mk:25-38`):
`PSA_WANT_KEY_TYPE_CAMELLIA`, `PSA_WANT_KEY_TYPE_ARIA`, `PSA_WANT_ALG_FFDH` and `PSA_WANT_KEY_TYPE_DH_*`,
`PSA_WANT_DH_RFC7919_*`, `PSA_WANT_ALG_JPAKE`, `PSA_WANT_ECC_BRAINPOOL_P_R1_{256,384,512}`, `PSA_WANT_ECC_SECP_K1_256`,
`MBEDTLS_NIST_KW_C`, `MBEDTLS_PKCS5_C`, `MBEDTLS_KEY_EXCHANGE_PSK_ENABLED`, `MBEDTLS_KEY_EXCHANGE_ECDHE_PSK_ENABLED`,
`MBEDTLS_SSL_DTLS_CONNECTION_ID` unset; DES, PKCS#12, the 192/224-bit curves, DHE-PSK/RSA-PSK/DHE-RSA and
`..._CONNECTION_ID_COMPAT` no longer exist. Further candidates not tried: RSA encryption and RSA key generation
(`PSA_WANT_ALG_RSA_OAEP`, `..._PKCS1V15_CRYPT`, `PSA_WANT_KEY_TYPE_RSA_KEY_PAIR_GENERATE`), SHA-3, CCM, CMAC;
**RSA signature verification must stay** (public CAs for `tc100-fetch`). Two traps for the hook:

- `scripts/config.py unset NAME` **exits 0 for a name that does not exist** (in the PoC, `PSA_WANT_KEY_TYPE_DES` and
  `MBEDTLS_PKCS12_C` passed silently), so a stale list disables nothing: check each name with `config.py get` first.
- `MBEDTLS_CHECK_DTLS_SRTP` (`external.mk:40-49`) greps `mbedtls_config.h` for crypto symbols (`MBEDTLS_ECDSA_C`,
  `MBEDTLS_ECP_DP_*`, `MBEDTLS_CHACHAPOLY_C`) that are gone; it must check the `PSA_WANT_*` names in
  `tf-psa-crypto/include/psa/crypto_config.h` and the TLS names in `mbedtls_config.h`.

**Size, measured** (ARM musl, the Bootlin armv5 toolchain of the `tc100-br-up` volume, `-Os`, CMake `MinSizeRel`,
shared libraries, stripped; `xz -9e` of each file alone as a stand-in for the squashfs share):

| Build | crypto | x509 | tls | Total stripped | Total xz |
|---|---|---|---|---|---|
| 3.6.7 + today's `MBEDTLS_SLIM_CONFIG` + SRTP | 357,784 | 62,632 | 246,952 | 667,368 | 254,112 |
| 4.3.0 + the translation above + SRTP | 325,016 (`libtfpsacrypto.so.1.3.0`) | 79,016 | 243,036 | 647,068 | 249,680 |

So the library set is **about the same size (-20 KB stripped, -4 KB xz)**; the `libmbedcrypto.so.4.3.0` copy is not
counted (same file and SONAME as `libtfpsacrypto`, not `NEEDED` by anything). The programs lose the DRBG/entropy code.
With option A, removing curl/libcurl/libz/libatomic from the base changes nothing in `stack.sqfs` (already out since
`3.4.0-dev1`) and only shrinks the SD tree. `stack.sqfs` was `1,536,000` B in `3.4.0-dev1` against the `2,830,336` B
cap (`v3/build-stack.sh:24`) and the 3.57 MiB F6 partition: no pressure.

## 4. Proof of concept (scratch, not committed)

Mbed TLS 4.3.0 built with CMake in `alpine:3.20` and in `debian:bookworm` (only `python3` and `cmake` needed: the
release tarball carries the generated files), then `gcc -Os -Wall -Wextra -c` of each program against the install
tree (with `-DMBEDTLS_SSL_DTLS_SRTP` set in the configuration):

| Program | As is | With empty stand-ins for the removed `ctr_drbg.h`, `entropy.h`, `ecp.h` |
|---|---|---|
| `tc100_fetch.c` | 1 fatal error (`mbedtls/ctr_drbg.h` missing, `:38`) | **4 errors + 4 implicit declarations** (all RNG: `:239-240`, `:271-283`) |
| `tc100_httpsd.c` | 1 fatal error (`:28`) | **9 errors + 12 warnings** (RNG pairs, `pk_setup`/`ecp_gen_key`, `x509write_crt_pem`, `pk_parse_key[file]`, `ssl_conf_rng`, `ssl_ticket_setup` argument 3) |
| `tc100_whep.c` | 1 fatal error (`:37`) | **9 errors + 9 warnings** (the same groups; `mbedtls_md_hmac` is not reported only because of `MBEDTLS_ALLOW_PRIVATE_ACCESS`) |

Implicit declarations are errors with GCC 14 and fail the link anyway: about 22 distinct call sites in total, all in
the groups of section 2; no TLS or X.509 call outside them breaks. The silent ChaCha20/X25519 loss of httpsd is not a
compiler message at all.

## 5. Plan

Target **Mbed TLS 4.1.x LTS** (4.1.2 today, supported to March 2029), not 4.3 (supported until the next minor). The
API of 4.(x+1) is a superset of 4.x (`BRANCHES.md`), so code ported against 4.1 builds on 4.3; the PoC used 4.3.0 and
step 2 repeats it on 4.1.2. Branch `DEV` (3.5.0), tried from the SD card first.

| # | Commit (prefix `[mbedtls4]`) | Test | Effort |
|---|---|---|---|
| 0 | (`main`, independent of R2) 3.6.7 -> **3.6.8** security bump: `ci-pins.sh` and a version/hash override of Buildroot's `mbedtls` package (Buildroot has not bumped). `lts-watch.yml:46-60` compares against the newest 3.6.x and should already be reporting it | local CI `all`, base build, `HTTPS`/`WHEP` smoke on one camera | 0.5 day |
| 1 | **Dual-API preparation on 3.6** (no library change): `src/common/tls_compat.h` with the RNG argument macro (empty on 4.x; `mbedtls_psa_get_random, MBEDTLS_PSA_RANDOM_STATE` on 3.6, which exist there), `psa_generate_random()` for our own bytes, key generation through `psa_generate_key()` + `mbedtls_pk_copy_from_psa()` (both in 3.6), drop entropy/CTR_DRBG, `#if MBEDTLS_VERSION_MAJOR` only around `ssl_conf_rng` and `ssl_ticket_setup`; httpsd guards on `PSA_WANT_*`; whep without `MBEDTLS_ALLOW_PRIVATE_ACCESS`, PRF via `psa_mac_compute` (3.6 has no exporter); fetch drops the 2.28 branch | host: `test_httpsd.py`, `test_whep.py`, `test_whep_srtp.py`, `whep_test.c`, `test_fetch.py`, fuzz build; Docker: `httpsd_interop.py`, `whep_interop.py` (aiortc), `whep-musl.sh`; camera: the same binaries on the 3.6 base | 1.5 days |
| 2 | **Test tooling builds both lines**: `ci-pins.sh` gets `MBEDTLS4_VERSION`/`SHA256`; `whep-musl.sh`, `whep-interop.sh` move from `make lib` to CMake and run against 3.6 and 4.1; `local-ci.sh` and `ci.yml` stop using the distro `libmbedtls-dev` (Debian bookworm = 2.28) for `test_fetch.py`/`test_httpsd.py` and build the pinned tarball | `local-ci.sh tests` and `whep` green on both versions | 1 day |
| 3 | **`mbedtls4` Buildroot package** (option A): recipe, `.hash`, slim hook with the existence check, the SRTP/PSA check hook; the three packages link `-ltfpsacrypto`; `tc100_defconfig` drops `BR2_PACKAGE_MBEDTLS*` and `BR2_PACKAGE_LIBCURL*`; `external.mk` hooks moved; `tests/test_httpsd.py:147-150`, `tests/test_whep.py:63-71`, `tests/test_sbom.py` (component `mbedtls` 4.1.x plus `tf-psa-crypto`) updated | base image build (~40 min CI), `readelf -d` shows only `libtfpsacrypto.so.2`, `stack.sqfs` size printed by `build-stack.sh` | 1 day |
| 4 | **Remove the curl fallback**: `FETCH_CURL` in `boot.conf.dist`, `autorun-linux66.sh:193-195`, `curl-wrapper.sh`, `build-stack.sh:91`, `:112-113`, `:181-205`, `:221`; `tc100-fetch` stops handing unknown options to curl (it must then fail cleanly) | `test_fetch.py`; grep that no script calls an option `tc100-fetch` lacks | 0.5 day |
| 5 | **4.x only**: drop the 3.6 branches of `tls_compat.h`; whep moves to `mbedtls_ssl_export_keying_material()`; `lts-watch.yml` tracks `mbedtls-4.1.*`; `lts-maintenance.md`, `upgrade-3.2/https.md`, SBOM docs | all of step 1 again on 4.1 | 0.5 day |
| 6 | **Camera entries** in `test-queue.md` (branch `DEV`, SD first): `MBEDTLS4-HTTPS` (Chrome, Firefox, Safari, Home Assistant, `curl` and `openssl s_client` from a PC: ChaCha20 and X25519 negotiated, tickets resume, the existing cert/key kept), `MBEDTLS4-WHEP` (live view in the three browsers, audio, 30 min), `MBEDTLS4-FETCH` (update check, notify, Telegram, time fallback, one bad-certificate case), `MBEDTLS4-RAM` (PSS of httpsd/whep idle and with 4 HTTPS + 2 WHEP clients, handshake time, against the 3.6 figures of `HTTPSD-1204`), overnight soak | owner | 1 camera evening + soak |

Total about 5 to 6 working days plus the camera rounds; it fits before March 2027.

## 6. Risks

- **Browser DTLS-SRTP**: the DTLS 1.2 path (ECDHE-ECDSA, `use_srtp`, HelloVerifyRequest, cookies) is unchanged in
  4.x, but the handshake now runs on PSA for TLS 1.2 too, and the PRF/exporter change touches the SRTP keys: a wrong
  key gives a black video with a "connected" peer. `whep_interop.py` (aiortc) checks decryption on the host; the three
  browsers only on the camera. Whether 4.x offers DTLS 1.3 was not checked; the daemon pins 1.2 behaviour today.
- **TLS 1.2 vs 1.3 clients**: httpsd pins TLS 1.2 (`tc100_httpsd.c:329-330`) with ECDHE-ECDSA AEAD suites only, none
  of which are removed, so old clients see no change. `tc100-fetch` (client, TLS 1.2-1.3) loses servers that offer
  only RSA key exchange or DHE-RSA in TLS 1.2, which no current public service does.
- **Silent loss of ChaCha20/X25519** in httpsd if the `#if` guards are not moved (section 2): a measurable CPU
  regression on the ARM926 (AES-GCM in software), no error. Step 1 and `test_httpsd.py` must catch it.
- **RAM**: PK keeps the private key in the PSA key store and the public key in a fixed buffer
  (TF-PSA guide lines 909-918); PSA operations allocate on the heap. Peak per handshake on the 64 MiB camera with
  `tc100_rtsp` running must be measured (step 6), not assumed.
- **Config drift**: `config.py` accepts unknown names silently, and Buildroot-style `sed` on `mbedtls_config.h` hits
  the wrong file for crypto options; both need explicit checks (step 3).
- **Entropy at boot**: unchanged in principle (built-in getrandom source, as 3.6); `psa_crypto_init()` failure is
  already fatal and logged in all three programs.

## 7. Owner's decisions needed

1. **Which 4.x line**: 4.1.x LTS (to March 2029, recommended) or the newest minor (4.3.x, more features, short support).
2. **curl**: drop `curl`/`libcurl` and the `FETCH_CURL=1` fallback in 3.5.0 (recommended, option A), or keep
   Buildroot's Mbed TLS 3.6 for curl until March 2027 (option B, two Mbed TLS in the base).
3. **3.6.8 now on `main`** (security fixes of 2026-11-16) through our own version override, since Buildroot has not
   bumped yet, or wait for R2.
4. Whether step 1 (dual-API code, still on 3.6) may go to `main` as a hardening change, or stays on `DEV` with the rest.
5. WHEP key derivation: the 4.x exporter (`mbedtls_ssl_export_keying_material`, less code) or keep our own PRF on
   PSA HMAC (same code on 3.6 and 4.x).

## 8. Phase A (steps 2 and 3 of the plan): done on branch `mbedtls4-a`, 2026-12-07

The three programs build against Mbed TLS 3.6.7 (the image, unchanged) and 4.1.2 from one source; the base image is not
switched yet (phase B: the `mbedtls4` Buildroot package; phase C: curl removed, 4.x only). Camera entry: `MBEDTLS4-A`
in [../test-queue.md](../test-queue.md).

| Piece | What |
|---|---|
| `src/common/tc100_tls.h` | the only version guards: `TC_RNG` (the trailing RNG pair of `mbedtls_pk_parse_key[file]` / `mbedtls_x509write_crt_pem`: empty on 4.x, `mbedtls_psa_get_random, MBEDTLS_PSA_RANDOM_STATE` on 3.6), `TC_TICKET_AEAD` (`mbedtls_ssl_ticket_setup`), `tc_tls_conf_rng()` (3.6 only), `tc_tls_random()` (`psa_generate_random`), `tc_tls_gen_p256()` (`psa_generate_key` + `mbedtls_pk_copy_from_psa`, both present in 3.6); `#error` for Mbed TLS < 3.6 and for a library without PSA, TLS 1.2, ECDHE-ECDSA, P-256 ECDSA/ECDH, AES-GCM or SHA-256 (the `PSA_WANT_*` names, which 3.6 derives from its legacy options) |
| `tc100_httpsd.c` | entropy/CTR_DRBG removed (`psa_crypto_init()` seeds the one generator), PSA key generation, `#error` without ChaCha20-Poly1305 or X25519; the cipher-suite and group lists are unconditional (the silent loss of section 2 cannot happen) |
| `tc100_whep.c` | no `MBEDTLS_ALLOW_PRIVATE_ACCESS` (the SRTP profile field is still read through `MBEDTLS_PRIVATE()`), the PRF in `src/whep/whep_prf.h` on `psa_mac_compute(PSA_ALG_HMAC(PSA_ALG_SHA_256))`, the fingerprint with `psa_hash_compute`; `rnd()` aborts if PSA gives no random bytes (it ignored the error before) |
| `tc100_fetch.c` | entropy/CTR_DRBG and the 2.28 branch removed; `#error` without RSA signature verification (public CAs); `MBEDTLS_ERR_SSL_RECEIVED_NEW_SESSION_TICKET` is skipped in the read loop: **4.x reports TLS 1.3 tickets by default** (3.6 discards them), which made every HTTPS read fail with exit 56 on 4.1 before the fix |
| `src/whep/prf_test.c` | the published TLS 1.2 PRF vector (SHA-256, "test label", 100 bytes), an RFC 5764-shaped case (expected bytes from Python's `hmac`), and on 3.6 the former `mbedtls_md_hmac` code on 200 inputs: identical |
| `tests/docker/build-mbedtls.sh` | one Mbed TLS line (3 or 4) from the pinned tarball, CMake, default configuration + `MBEDTLS_SSL_DTLS_SRTP`, static libraries |
| `.github/ci-pins.sh` | `MBEDTLS4_VERSION=4.1.2`, `MBEDTLS4_SHA256` (= the SHA-256 on the GitHub release page), `MBEDTLS4_URL` |
| `tests/docker/whep-interop.sh` | per line: the three programs with `-Werror`, `prf_test`, `whep_interop.py` (aiortc), `httpsd_interop.py`, `tests.test_fetch` with HTTPS (`TC100_MBEDTLS_PREFIX`, `TC100_FETCH_REQUIRE_TLS=1`) |
| `tests/docker/whep-musl.sh` | the three programs under musl (alpine), both lines |
| `tests/test_mbedtls_compat.py` | the guards on stand-in headers (each missing mechanism is an `#error`, < 3.6 refused), no legacy call left, both lines pinned and tested |
| `local-ci.sh`, `ci.yml` | Debian/Ubuntu `libmbedtls-dev` (2.28) no longer installed: the python job runs `test_fetch` over HTTP only, its HTTPS half runs in the `whep` stage / `whep-interop` job on both lines |
| `tc100-fetch.mk` | `-I src/common` for the header (as httpsd and whep) |

Results (local CI, 2026-12-07): `tests` 1917 tests OK (83 skipped), `cross` OK, `whep` OK on both lines (per line:
`prf_test` OK, on 3.6 also equal to the old `mbedtls_md_hmac` code on 200 inputs; `whep_interop.py` 1/1,
`httpsd_interop.py` 8/8, `tests.test_fetch` 59/59 with HTTPS; `whep-musl.sh` OK for the three programs on both lines).
**Open point:** during a period of heavy Docker load, `httpsd_interop.py` failed 4 times out of about 20 runs (both
lines): `ssl.SSLError: [X509] PEM lib` when the test loaded the daemon's freshly generated `https-cert.pem`. The
unchanged 3.4.x daemon passed 10 runs out of 10 at about the same time. The failure did not come back in 18 later runs,
nor in 700 certificate generations checked one by one with `openssl x509` and Python's `ssl`. The cause is not known.
Step 2 of `MBEDTLS4-A` checks newly generated certificates on the camera; phase B must not start before the cause is
found.

The open point above was the certificate serial number: a random serial whose first byte came out as zero was written
as a non-minimal DER INTEGER, which OpenSSL refuses (fixed on `main` and merged into `DEV`: `httpsd_serial_fix` /
`httpsd_serial_minimal` in `src/httpsd/httpsd_http.h`).

## 9. Phases B and C (plan steps 4-6): done on branch `mbedtls4-bc`, 2026-12-07

| Step | Commit subject | What |
|---|---|---|
| 4 | `[mbedtls4] Step 4: Buildroot package mbedtls4 ...` | `v3/buildroot/package/mbedtls4` (cmake-package, the release tarball with TF-PSA-Crypto, SHA-256 = `MBEDTLS4_SHA256` of `ci-pins.sh`, both LICENSE files hashed, shared libraries only, the `libmbedcrypto` byte copy removed from the target). The AU-23 slim list translated (`MBEDTLS4_UNSET`), `MBEDTLS_SSL_DTLS_SRTP` set, and a pre-configure hook that stops the build if a listed name does not exist (`config.py unset` exits 0 on unknown names), if an unset name stays on, or if one of `MBEDTLS4_REQUIRED` (what the three programs need) is off. The three packages depend on `mbedtls4` and link `-ltfpsacrypto`; `BR2_PACKAGE_MBEDTLS` is no longer selected (the `Config.in` of `mbedtls4` refuses both) |
| 5 | `[mbedtls4] Step 5: curl, libcurl and FETCH_CURL removed ...` | `BR2_PACKAGE_LIBCURL*` dropped; `v3/curl-wrapper.sh` runs `tc100-fetch` only; `tc100-fetch` refuses what it does not implement (exit 2, one log line per reason) instead of running curl; `FETCH_CURL` removed from `boot.conf.dist` and autorun (a stale `/tmp/fetch_curl` is deleted). Every shipped `curl` call was checked: all use options `tc100-fetch` implements, except `bin/telegram` (`-F`, `--data-urlencode`: fixed on `main` by `[telegram-fetch]`) and the legacy `mqtt://` stream of `mqtt-bridge.sh` (`MQTT_PERSISTENT_SUBSCRIBE=0` + `MQTT_STREAM_ENABLE=1`), which now falls back to the forged one-shot polling |
| 6 | `[mbedtls4] Step 6: the image on Mbed TLS 4.1 ...` | measured below; `ext/lib/libz.so.1` stays out of `stack.sqfs` (only the squashfs tools, left out, need it now); `lts-watch.yml` watches `mbedtls-4.1.*` (the image) and keeps `3.6.*` (host tests); SBOM text; the 3.6 branch of `tc100_tls.h` is kept for the second line of the host tests (cheap; it goes with `MBEDTLS_VERSION` in March 2027); CHANGELOG, test-queue `MBEDTLS4-HTTPS/-WHEP/-FETCH/-RAM` and the overnight soak |

**Measured** (local Buildroot `2025.02.20` build of the base in Docker, volume `tc100-br-up`, output `br-out-tls4`; then
`v3/build-stack.sh` as the release job, with `tc100_rtsp` and the other CI programs built in the container and the web
files minified):

| | Bytes |
|---|---|
| Base `rootfs.cpio.gz` | 3,310,458 |
| `stack.sqfs` | **1,482,752** (cap `STACK_MAX` 2,830,336: 52 %, 1,347,584 free; F6 partition 3,747,840). The `3.4.0-dev1` image was 1,536,000 B (Mbed TLS 3.6.7 slim, other `DEV` changes since then included) |
| `libtfpsacrypto.so.2` / `libmbedx509.so.9` / `libmbedtls.so.23` (stripped) | 345,268 / 83,016 / 267,516 = 695,800 (`xz -9` each: 141,292 + 29,448 + 101,444 = 272,184) |
| `tc100-whep` / `tc100-httpsd` / `tc100-fetch` | 42,104 / 33,912 / 29,836 (`NEEDED`: `libmbedtls.so.23`, `libmbedx509.so.9`, `libtfpsacrypto.so.2`, `libc.so`) |

`check-needed.sh`: 33 ELF files, 51 `NEEDED` entries, none unresolved. No `curl`, `libcurl`, `libmbedcrypto` or 3.6
library in the target. The configure hook ran (its three loops are in the build log) and passed.
