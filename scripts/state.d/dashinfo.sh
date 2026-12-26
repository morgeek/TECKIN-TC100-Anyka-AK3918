# shellcheck shell=sh
# state.cgi handler: dashinfo (sourced by www/cgi-bin/state.cgi)

# Dashboard cards: ~150 forks when built from scratch (df, wpa_cli|awk, per-partition reads, json_escape), and the page
# asks every minute. The finished JSON is kept in /tmp (line 1 = uptime seconds when built, line 2 = hostname, line 3 =
# the JSON) for DASHINFO_CACHE_TTL_SECONDS, and dropped at once when a file it is made of is newer than the cache
# (stream settings, host name, Wi-Fi, firmware version) or when the host name changed (read from /proc, no fork).
DASHINFO_CACHE_FILE="/tmp/state_dashinfo.cache"
DASHINFO_CACHE_TTL_SECONDS=300

dashinfo_compute() {
    load_conf_file /mnt/config/rtspserver.conf
    read_rtsp_stream_summary
    detect_primary_ip
    get_sd_usage
    _di_host=""; read -r _di_host < /proc/sys/kernel/hostname 2>/dev/null
    _di_kern=""; read -r _di_kern < /proc/sys/kernel/osrelease 2>/dev/null
    _di_mac=""; read -r _di_mac 2>/dev/null < /sys/class/net/wlan0/address
    _di_ver=""; read -r _di_ver < /mnt/VERSION 2>/dev/null
    # Flash and card usage. In flash mode the card (if any) is on /mnt/sd.
    _di_sdmp=/mnt; [ "${storage_json:-sd}" = flash ] && _di_sdmp=/mnt/sd
    _di_jt=0; _di_ju=0; _di_st=0; _di_su=0
    while read -r _fs _t _u _a _p _mp _rest; do
      case "$_t$_u" in ''|*[!0-9]*) continue ;; esac
      case "$_mp" in
        /etc/jffs2) _di_jt=$_t; _di_ju=$_u ;;
        "$_di_sdmp")
          if [ "$_mp" = "/mnt/sd" ] && [ "$_fs" = "tmpfs" ]; then continue; fi
          _di_st=$_t; _di_su=$_u ;;
      esac
    done <<EOF_DF
$(df -k 2>/dev/null)
EOF_DF
    # Linux 6.6 flash mode uses cfga/cfgb (36 KB each) instead of /etc/jffs2
    if [ "$_di_jt" -eq 0 ] && [ -f /tmp/flashmode ]; then
      for _dm in /sys/class/mtd/mtd[0-9]*; do
        case "$_dm" in *ro) continue ;; esac
        _nm=""; read -r _nm < "$_dm/name" 2>/dev/null
        [ "$_nm" = "cfga" ] || continue
        _csz=""; read -r _csz < "$_dm/size" 2>/dev/null
        case "$_csz" in [0-9]*) _di_jt=$(( _csz / 1024 )) ;; esac
        _chdr="$(dd if=/dev/${_dm##*/}ro bs=1 count=64 2>/dev/null | tr '\000\377' '  ')"
        _clen="$(printf '%s' "$_chdr" | awk '$1=="TC1CFG"{print int(($3+64+1023)/1024); exit}')"
        case "$_clen" in [0-9]*) _di_ju="$_clen" ;; esac
        break
      done
    fi
    # Detailed SPI flash breakdown for the Dashboard Storage card (in KB)
    _di_flash_json="null"
    if [ -d /sys/class/mtd/mtd0 ]; then
      _fp_list=""
      _ftot_kb=0
      _fused_kb=0
      for _dm in /sys/class/mtd/mtd[0-9]*; do
        case "$_dm" in *ro) continue ;; esac
        [ -r "$_dm/size" ] || continue
        _m="${_dm##*/}"
        _nm=""; read -r _nm < "$_dm/name" 2>/dev/null
        _sz=""; read -r _sz < "$_dm/size" 2>/dev/null
        case "$_sz" in ''|*[!0-9]*) continue ;; esac
        _used="$_sz"
        case "$_nm" in
          kernel)
            _khex="$(dd if=/dev/${_m}ro bs=1 skip=12 count=4 2>/dev/null | od -An -tx1 | tr -d ' \n')"
            case "$_khex" in [0-9a-fA-F][0-9a-fA-F]*) _ksz=$(( 0x$_khex + 64 )); [ "$_ksz" -gt 64 ] && [ "$_ksz" -le "$_sz" ] && _used="$_ksz" ;; esac
            ;;
          initrd)
            _icmd="$(sed -n 's/.*initrd=0x[0-9a-fA-F]*,\([0-9][0-9]*\).*/\1/p' /proc/cmdline 2>/dev/null)"
            case "$_icmd" in [0-9]*) [ "$_icmd" -gt 0 ] && [ "$_icmd" -le "$_sz" ] && _used="$_icmd" ;; esac
            ;;
          stack)
            _shex="$(dd if=/dev/${_m}ro bs=1 skip=40 count=4 2>/dev/null | od -An -tx1 | awk '{print $4$3$2$1}')"
            case "$_shex" in [0-9a-fA-F][0-9a-fA-F]*) _ssz=$(( (0x$_shex + 4095) / 4096 * 4096 )); [ "$_ssz" -gt 0 ] && [ "$_ssz" -le "$_sz" ] && _used="$_ssz" ;; esac
            ;;
          cfga|cfgb)
            _chdr="$(dd if=/dev/${_m}ro bs=1 count=64 2>/dev/null | tr '\000\377' '  ')"
            _clen="$(printf '%s' "$_chdr" | awk '$1=="TC1CFG"{print $3+64; exit}')"
            case "$_clen" in [0-9]*) [ "$_clen" -gt 0 ] && [ "$_clen" -le "$_sz" ] && _used="$_clen" ;; *) _used=0 ;; esac
            ;;
        esac
        _sz_kb=$(( _sz / 1024 ))
        _us_kb=$(( (_used + 512) / 1024 ))
        [ "$_us_kb" -gt "$_sz_kb" ] && _us_kb="$_sz_kb"
        _ftot_kb=$(( _ftot_kb + _sz_kb ))
        _fused_kb=$(( _fused_kb + _us_kb ))
        json_esc_to _nm_j "$_nm"
        _item="{\"name\":\"$_nm_j\",\"size_kb\":$_sz_kb,\"used_kb\":$_us_kb}"
        _fp_list="${_fp_list:+${_fp_list},}${_item}"
      done
      _di_flash_json="$(printf '{"total_kb":%d,"used_kb":%d,"parts":[%s]}' "$_ftot_kb" "$_fused_kb" "$_fp_list")"
    fi
    _di_ssid=""
    if command -v wpa_cli >/dev/null 2>&1; then
      _di_ssid="$(wpa_cli -i wlan0 status 2>/dev/null | awk -F= '$1 == "ssid" { print $2; exit }')"
    fi
    [ -z "$_di_ssid" ] && [ -r /etc/wpa_supplicant.conf ] && _di_ssid="$(sed -n 's/^[[:space:]]*ssid="\([^"]*\)".*/\1/p' /etc/wpa_supplicant.conf 2>/dev/null | head -n 1)"
    # the sub stream's rate: tc100_rtsp has one rate for both streams (-f, from [0] fps); [1] fps, written by the presets,
    # is not used, so it is not shown
    json_esc_to _j_host "$_di_host"; json_esc_to _j_ip "$primary_ip"; json_esc_to _j_mac "$_di_mac"
    json_esc_to _j_kern "$_di_kern"; json_esc_to _j_ver "$_di_ver"; json_esc_to _j_ssid "$_di_ssid"
    printf '{"hostname":"%s","ip":"%s","mac":"%s","kernel":"%s","firmware":"%s","storage":"%s","soc":"Anyka AK3918EV300","sensor":"SOI JXF23","wifi_chip":"Realtek RTL8188FU","ssid":"%s","rtsp_port":%s,"main":{"codec":"%s","width":%s,"height":%s,"fps":%s,"kbps":%s},"sub":{"codec":"%s","width":%s,"height":%s,"fps":%s,"kbps":%s},"jffs":[%s,%s],"sd":[%s,%s],"flash":%s}\n' \
      "$_j_host" "$_j_ip" "$_j_mac" "$_j_kern" "$_j_ver" "${storage_json:-sd}" "$_j_ssid" "$rtsp_port" \
      "$codec0_name" "$width0" "$height0" "$fps0" "$bps0" "$codec1_name" "$width1" "$height1" "$fps0" "$bps1" \
      "$_di_jt" "$_di_ju" "$_di_st" "$_di_su" "$_di_flash_json"
}

dashinfo_cached() {
  _dc_up=0; read -r _dc_up _ < /proc/uptime 2>/dev/null; _dc_up="${_dc_up%.*}"
  case "$_dc_up" in ''|*[!0-9]*) _dc_up=0 ;; esac
  _dc_host=""; read -r _dc_host < /proc/sys/kernel/hostname 2>/dev/null
  if [ -f "$DASHINFO_CACHE_FILE" ]; then
    _dc_ts=""; _dc_chost=""; _dc_json=""
    { read -r _dc_ts; read -r _dc_chost; read -r _dc_json; } < "$DASHINFO_CACHE_FILE"
    case "$_dc_ts" in ''|*[!0-9]*) _dc_ts="" ;; esac
    if [ -n "$_dc_ts" ] && [ -n "$_dc_json" ] && [ "$_dc_chost" = "$_dc_host" ] &&
       [ "$_dc_up" -ge "$_dc_ts" ] && [ $((_dc_up - _dc_ts)) -lt "$DASHINFO_CACHE_TTL_SECONDS" ]; then
      _dc_stale=0
      for _dc_f in /mnt/config/rtspserver.conf /mnt/config/hostname.conf /mnt/config/boot.conf /etc/wpa_supplicant.conf \
          /mnt/VERSION /tmp/flashmode /tmp/tc100-storage /tmp/camera_ip.txt; do
        [ "$_dc_f" -nt "$DASHINFO_CACHE_FILE" ] && { _dc_stale=1; break; }
      done
      if [ "$_dc_stale" = 0 ]; then
        printf '%s\n' "$_dc_json"
        return 0
      fi
    fi
  fi
  _dc_json="$(dashinfo_compute)"
  printf '%s\n' "$_dc_json"
  case "$_dc_json" in
    '{"hostname":'*)
      { printf '%s\n%s\n%s\n' "$_dc_up" "$_dc_host" "$_dc_json" > "$DASHINFO_CACHE_FILE.$$" &&
        mv "$DASHINFO_CACHE_FILE.$$" "$DASHINFO_CACHE_FILE"; } 2>/dev/null || rm -f "$DASHINFO_CACHE_FILE.$$" 2>/dev/null ;;
  esac
}

# What changes rarely, for the dashboard cards (read once a minute); answered from dashinfo_cached.
dashinfo_cached
