# Slim hostapd / wpa_supplicant (2026-10-30 audit).  Buildroot's own lists (package/*/*.mk) are extended here.
# The camera uses WPA2-PSK (client: wifi-txt.sh, key_mgmt WPA-PSK or NONE; rescue AP: wifi-rescue.sh, wpa=2, CCMP),
# so no Hotspot 2.0 / Interworking, 802.11ax / 802.11be, pre-authentication, ERP, fast BSS transition or TDLS (the radio is
# an 802.11n 1T1R RTL8188FU). 2025.02 (wpa_supplicant / hostapd 2.12) turned 802.11be on in hostapd and 802.11ax, 802.11be
# and IPv6 on in wpa_supplicant (+330 KB together): switched off again (the kernel has no IPv6).
HOSTAPD_CONFIG_DISABLE += CONFIG_INTERWORKING CONFIG_HS20 CONFIG_IEEE80211AX CONFIG_IEEE80211BE CONFIG_RSN_PREAUTH CONFIG_ERP CONFIG_IEEE80211R
WPA_SUPPLICANT_CONFIG_DISABLE += CONFIG_TDLS CONFIG_IEEE80211R CONFIG_IEEE80211AX CONFIG_IEEE80211BE CONFIG_IPV6
# hostapd.mk enables HS20/AX/BE/INTERWORKING/11R again for every build with a Wi-Fi driver (and appends them to .config
# when the DISABLE sed has commented them out): take them out of the enable list too.
HOSTAPD_CONFIG_ENABLE := $(filter-out CONFIG_HS20 CONFIG_IEEE80211AX CONFIG_IEEE80211BE CONFIG_INTERWORKING CONFIG_IEEE80211R,$(HOSTAPD_CONFIG_ENABLE))
# Item F2: the rescue access point runs on wpa_supplicant (BR2_PACKAGE_WPA_SUPPLICANT_AP_SUPPORT, CONFIG_AP).
# Buildroot turns Wi-Fi Direct (CONFIG_P2P) on with it: not used by the camera, more code and more radio surface.
WPA_SUPPLICANT_CONFIG_ENABLE := $(filter-out CONFIG_P2P,$(WPA_SUPPLICANT_CONFIG_ENABLE))
WPA_SUPPLICANT_CONFIG_DISABLE += CONFIG_P2P

# Mbed TLS: since roadmap 3.5.0 R2 the image uses package/mbedtls4 (Mbed TLS 4.1 LTS + TF-PSA-Crypto), which carries
# the slim configuration of AU-23 and the check of what tc100-httpsd, tc100-whep and tc100-fetch need (DTLS-SRTP
# included); Buildroot's mbedtls package (3.6) is no longer selected.
include $(sort $(wildcard $(BR2_EXTERNAL_TC100_PATH)/package/*/*.mk))
