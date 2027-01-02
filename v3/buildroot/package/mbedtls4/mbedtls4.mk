################################################################################
#
# mbedtls4: Mbed TLS 4.1 LTS (supported until March 2029) with TF-PSA-Crypto, the TLS / DTLS / X.509 library of
# tc100-httpsd, tc100-whep and tc100-fetch (roadmap 3.5.0 R2, docs/linux-port/upgrade-3.5/mbedtls4.md). Buildroot
# 2025.02 has only Mbed TLS 3.6 (package/mbedtls), out of support in March 2027; this package replaces it in the image.
# The release tarball carries TF-PSA-Crypto (tf-psa-crypto/); CMake is the only build system of 4.x.
# Version and SHA-256: the same as MBEDTLS4_VERSION / MBEDTLS4_SHA256 of .github/ci-pins.sh (the host tests).
#
################################################################################

MBEDTLS4_VERSION = 4.1.2
MBEDTLS4_SITE = https://github.com/Mbed-TLS/mbedtls/releases/download/mbedtls-$(MBEDTLS4_VERSION)
MBEDTLS4_SOURCE = mbedtls-$(MBEDTLS4_VERSION).tar.bz2
MBEDTLS4_LICENSE = Apache-2.0 or GPL-2.0+
MBEDTLS4_LICENSE_FILES = LICENSE tf-psa-crypto/LICENSE
MBEDTLS4_CPE_ID_VENDOR = trustedfirmware
MBEDTLS4_CPE_ID_PRODUCT = mbed_tls
MBEDTLS4_INSTALL_STAGING = YES
# shared libraries only: three programs use them (one copy of the TLS, X.509 and PSA code in the image)
MBEDTLS4_CONF_OPTS = \
	-DENABLE_TESTING=OFF \
	-DENABLE_PROGRAMS=OFF \
	-DGEN_FILES=OFF \
	-DMBEDTLS_FATAL_WARNINGS=OFF \
	-DUSE_SHARED_MBEDTLS_LIBRARY=ON \
	-DUSE_STATIC_MBEDTLS_LIBRARY=OFF \
	-DCMAKE_BUILD_TYPE=Release \
	-DCMAKE_C_FLAGS_RELEASE="-O2 -DNDEBUG"

# The slim configuration (audit 2026-12-03 AU-23, translated to the 4.x names: PSA_WANT_* in
# tf-psa-crypto/include/psa/crypto_config.h, TLS options in include/mbedtls/mbedtls_config.h; scripts/config.py picks the
# file). Off: Camellia, ARIA, finite-field Diffie-Hellman, EC J-PAKE, the Brainpool and secp256k1 curves, NIST key wrap,
# PKCS#5, the TLS 1.2 PSK key exchanges, DTLS connection IDs. (DES, PKCS#12, the curves of 224 bits or less and the
# DHE-RSA / DHE-PSK / RSA-PSK key exchanges no longer exist in 4.x.) RSA stays: tc100-fetch verifies public CAs, and
# tc100-httpsd serves an imported RSA certificate (P36-01: ECDHE-RSA, RSA key pair import, P-384 keys).
MBEDTLS4_UNSET = \
	PSA_WANT_KEY_TYPE_CAMELLIA PSA_WANT_KEY_TYPE_ARIA \
	PSA_WANT_ALG_FFDH PSA_WANT_KEY_TYPE_DH_PUBLIC_KEY PSA_WANT_KEY_TYPE_DH_KEY_PAIR_BASIC \
	PSA_WANT_KEY_TYPE_DH_KEY_PAIR_IMPORT PSA_WANT_KEY_TYPE_DH_KEY_PAIR_EXPORT PSA_WANT_KEY_TYPE_DH_KEY_PAIR_GENERATE \
	PSA_WANT_DH_RFC7919_2048 PSA_WANT_DH_RFC7919_3072 PSA_WANT_DH_RFC7919_4096 PSA_WANT_DH_RFC7919_6144 \
	PSA_WANT_DH_RFC7919_8192 \
	PSA_WANT_ALG_JPAKE \
	PSA_WANT_ECC_BRAINPOOL_P_R1_256 PSA_WANT_ECC_BRAINPOOL_P_R1_384 PSA_WANT_ECC_BRAINPOOL_P_R1_512 \
	PSA_WANT_ECC_SECP_K1_256 \
	MBEDTLS_NIST_KW_C MBEDTLS_PKCS5_C \
	MBEDTLS_KEY_EXCHANGE_PSK_ENABLED MBEDTLS_KEY_EXCHANGE_ECDHE_PSK_ENABLED \
	MBEDTLS_SSL_DTLS_CONNECTION_ID \
	PSA_WANT_ALG_SHA3_224 PSA_WANT_ALG_SHA3_256 PSA_WANT_ALG_SHA3_384 PSA_WANT_ALG_SHA3_512 \
	PSA_WANT_ALG_RIPEMD160 PSA_WANT_ALG_MD5 \
	PSA_WANT_ALG_CCM PSA_WANT_ALG_CCM_STAR_NO_TAG PSA_WANT_ALG_CMAC \
	PSA_WANT_ALG_CFB PSA_WANT_ALG_OFB \
	PSA_WANT_ALG_PBKDF2_HMAC PSA_WANT_ALG_PBKDF2_AES_CMAC_PRF_128 \
	PSA_WANT_ALG_RSA_OAEP PSA_WANT_ALG_RSA_PKCS1V15_CRYPT \
	PSA_WANT_ECC_SECP_R1_521 PSA_WANT_ECC_MONTGOMERY_448 \
	MBEDTLS_ERROR_C MBEDTLS_DEBUG_C MBEDTLS_VERSION_FEATURES \
	MBEDTLS_SSL_RENEGOTIATION MBEDTLS_SSL_ALPN MBEDTLS_SSL_CONTEXT_SERIALIZATION \
	MBEDTLS_SSL_MAX_FRAGMENT_LENGTH MBEDTLS_SSL_DTLS_CLIENT_PORT_REUSE \
	MBEDTLS_PKCS7_C MBEDTLS_X509_CRL_PARSE_C MBEDTLS_X509_CSR_PARSE_C MBEDTLS_X509_CSR_WRITE_C
# off by default, needed by tc100-whep (use_srtp, RFC 5764)
MBEDTLS4_SET = MBEDTLS_SSL_DTLS_SRTP
# What the three programs need: the build stops if one is off after the configuration (another version, a stale list).
# src/common/tc100_tls.h and the programs check the same at their own build (#error).
MBEDTLS4_REQUIRED = \
	MBEDTLS_PSA_CRYPTO_C MBEDTLS_PSA_BUILTIN_GET_ENTROPY MBEDTLS_FS_IO \
	MBEDTLS_SSL_PROTO_TLS1_2 MBEDTLS_SSL_PROTO_TLS1_3 MBEDTLS_KEY_EXCHANGE_ECDHE_ECDSA_ENABLED MBEDTLS_SSL_SERVER_NAME_INDICATION \
	MBEDTLS_SSL_SESSION_TICKETS MBEDTLS_SSL_CACHE_C MBEDTLS_SSL_KEEP_PEER_CERTIFICATE \
	MBEDTLS_SSL_PROTO_DTLS MBEDTLS_SSL_DTLS_HELLO_VERIFY MBEDTLS_SSL_DTLS_SRTP \
	MBEDTLS_X509_CRT_PARSE_C MBEDTLS_X509_CRT_WRITE_C MBEDTLS_PK_WRITE_C MBEDTLS_PEM_PARSE_C MBEDTLS_PEM_WRITE_C \
	PSA_WANT_ECC_SECP_R1_256 PSA_WANT_ECC_MONTGOMERY_255 PSA_WANT_ALG_ECDH PSA_WANT_ALG_ECDSA \
	PSA_WANT_ALG_DETERMINISTIC_ECDSA PSA_WANT_KEY_TYPE_ECC_KEY_PAIR_GENERATE PSA_WANT_KEY_TYPE_ECC_KEY_PAIR_EXPORT \
	PSA_WANT_KEY_TYPE_AES PSA_WANT_ALG_GCM PSA_WANT_KEY_TYPE_CHACHA20 PSA_WANT_ALG_CHACHA20_POLY1305 \
	PSA_WANT_ALG_SHA_256 PSA_WANT_ALG_HMAC PSA_WANT_KEY_TYPE_HMAC \
	PSA_WANT_KEY_TYPE_RSA_PUBLIC_KEY PSA_WANT_ALG_RSA_PKCS1V15_SIGN PSA_WANT_ALG_RSA_PSS \
	MBEDTLS_KEY_EXCHANGE_ECDHE_RSA_ENABLED PSA_WANT_KEY_TYPE_RSA_KEY_PAIR_BASIC PSA_WANT_KEY_TYPE_RSA_KEY_PAIR_IMPORT \
	PSA_WANT_ECC_SECP_R1_384

# config.py exits 0 on "unset" of a name that does not exist: every name of the two lists must first be found as a
# "#define" or "//#define" line in one of the two configuration files, so a stale name stops the build instead of
# disabling nothing. Then the unset names must read as off and the required ones as on.
define MBEDTLS4_CONFIGURE_SLIM
	cd $(@D) && for o in $(MBEDTLS4_UNSET) $(MBEDTLS4_SET); do \
		grep -Eq "^[[:space:]]*(//)?[[:space:]]*#define[[:space:]]+$$o([[:space:]]|$$)" \
			include/mbedtls/mbedtls_config.h tf-psa-crypto/include/psa/crypto_config.h \
			|| { echo "mbedtls4: $$o does not exist in Mbed TLS $(MBEDTLS4_VERSION) (stale name in mbedtls4.mk)"; exit 1; }; \
	done
	cd $(@D) && for o in $(MBEDTLS4_UNSET); do python3 scripts/config.py unset $$o || exit 1; done
	cd $(@D) && for o in $(MBEDTLS4_SET); do python3 scripts/config.py set $$o || exit 1; done
	cd $(@D) && for o in $(MBEDTLS4_UNSET); do \
		if python3 scripts/config.py get $$o >/dev/null; then echo "mbedtls4: $$o is still on"; exit 1; fi; \
	done
	cd $(@D) && for o in $(MBEDTLS4_REQUIRED); do \
		python3 scripts/config.py get $$o >/dev/null \
			|| { echo "mbedtls4: $$o is off (tc100-httpsd, tc100-whep or tc100-fetch needs it)"; exit 1; }; \
	done
endef
MBEDTLS4_PRE_CONFIGURE_HOOKS += MBEDTLS4_CONFIGURE_SLIM

# libmbedcrypto.so* is a byte copy of libtfpsacrypto.so* under the historical name (same SONAME); the programs link
# -ltfpsacrypto, so the copy would only take room in the image
define MBEDTLS4_REMOVE_CRYPTO_COPY
	rm -f $(TARGET_DIR)/usr/lib/libmbedcrypto.so*
endef
MBEDTLS4_POST_INSTALL_TARGET_HOOKS += MBEDTLS4_REMOVE_CRYPTO_COPY

$(eval $(cmake-package))
