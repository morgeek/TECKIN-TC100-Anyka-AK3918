################################################################################
# tc100-fetch: small curl-compatible HTTP/HTTPS client, built from src/fetch against Mbed TLS 4.1 (package/mbedtls4).
# Installed in /usr/bin of the base image; v3/build-stack.sh moves it to the user space (ext/bin) like tc100-httpsd.
################################################################################
TC100_FETCH_VERSION = 1
TC100_FETCH_SITE = $(BR2_EXTERNAL_TC100_PATH)/../../src/fetch
TC100_FETCH_SITE_METHOD = local
TC100_FETCH_DEPENDENCIES = mbedtls4
TC100_FETCH_LICENSE = GPL-2.0

define TC100_FETCH_BUILD_CMDS
	$(TARGET_CC) $(TARGET_CFLAGS) -Os -Wall -Wextra -ffunction-sections -fdata-sections -I$(BR2_EXTERNAL_TC100_PATH)/../../src/common $(TARGET_LDFLAGS) \
		-Wl,--gc-sections -o $(@D)/tc100-fetch $(@D)/tc100_fetch.c -lmbedtls -lmbedx509 -ltfpsacrypto
endef

define TC100_FETCH_INSTALL_TARGET_CMDS
	$(INSTALL) -D -m 0755 $(@D)/tc100-fetch $(TARGET_DIR)/usr/bin/tc100-fetch
endef

$(eval $(generic-package))
