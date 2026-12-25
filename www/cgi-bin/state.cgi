#!/bin/sh

# A very light-weight interface just for responsive ui to get states

. /mnt/www/cgi-bin/func.cgi
. /mnt/www/cgi-bin/statelib.cgi

# A few read-only settings calls assemble JSON through many shell lookups.
# Keep their complete CGI response in RAM for a short time; writes invalidate
# fullconfig from action.cgi, configeditor.cgi, config_exchange.cgi and the
# Services toggles. A private bypass flag prevents the cache fill from looping.
state_response_cache() {
  _src_file="$1"; _src_ttl="$2"
  _read_now_ts
  _src_now="$now_ts"
  [ "$_src_now" -gt 0 ] || _src_now="$(date +%s 2>/dev/null)"
  case "$_src_now" in ''|*[!0-9]*) _src_now=0 ;; esac
  if [ -r "$_src_file" ] && [ "$_src_now" -gt 0 ]; then
    {
      IFS= read -r _src_header
      case "$_src_header" in
        ts=*)
          _src_ts="${_src_header#ts=}"
          case "$_src_ts" in ''|*[!0-9]*) _src_ts=0 ;; esac
          if [ "$_src_ts" -gt 0 ] && [ "$_src_ts" -le "$_src_now" ] && [ $((_src_now - _src_ts)) -le "$_src_ttl" ]; then
            while IFS= read -r _src_line || [ -n "$_src_line" ]; do
              printf '%s\n' "$_src_line"
            done
            return 0
          fi ;;
      esac
    } < "$_src_file"
  fi

  _src_tmp="/tmp/state-response.$$.tmp"
  _src_cache_tmp="${_src_file}.tmp.$$"
  # the script running now ($0), not a fixed /mnt/www path: the same file wherever it is started from (tests, SD tree)
  STATE_RESPONSE_CACHE_BYPASS=1 sh "${STATE_CGI_SCRIPT:-$0}" > "$_src_tmp" 2>/dev/null
  _src_l1=""
  [ -s "$_src_tmp" ] && IFS= read -r _src_l1 < "$_src_tmp" 2>/dev/null
  case "$_src_l1" in
    Content-type:*)
      _read_now_ts
      _src_now="$now_ts"
      [ "$_src_now" -gt 0 ] || _src_now="$(date +%s 2>/dev/null)"
      case "$_src_now" in ''|*[!0-9]*) _src_now=0 ;; esac
      if [ "$_src_now" -gt 0 ] && {
        printf 'ts=%s\n' "$_src_now"
        cat "$_src_tmp"
      } > "$_src_cache_tmp"; then
        mv -f "$_src_cache_tmp" "$_src_file" 2>/dev/null || true
      fi ;;
  esac
  cat "$_src_tmp" 2>/dev/null
  rm -f "$_src_tmp" "$_src_cache_tmp"
}

if [ "${REQUEST_METHOD:-GET}" = GET ] && [ "${STATE_RESPONSE_CACHE_BYPASS:-0}" != 1 ]; then
  _state_cache_format=plain
  wants_json_response && _state_cache_format=json
  # an if, not a case: the arms of the main case below stay the only case arms of these commands (tests and readers
  # find each arm by its label)
  _src_ttl=
  if [ "$F_cmd" = fullconfig ]; then _src_ttl=5
  elif [ "$F_cmd" = daynight ] || [ "$F_cmd" = isp_tune ]; then _src_ttl=1
  fi
  # dashinfo: already answered from its own cache (dashinfo_cached, DASHINFO_CACHE_TTL_SECONDS)
  if [ -n "$_src_ttl" ]; then
    state_response_cache "/tmp/state-response-${F_cmd}-${_state_cache_format}.cache" "$_src_ttl"; exit 0
  fi
fi

# Set content type based on requested format
if wants_json_response; then
  echo "Content-type: application/json"
else
  echo "Content-type: text/plain"
fi
echo "Pragma: no-cache"
echo "Cache-Control: max-age=0, no-store, no-cache"
echo ""

_format_iso8601_utc() {
  _ts="$1"
  _sec_in_day=$((_ts % 86400))
  _days=$((_ts / 86400))
  _hr=$((_sec_in_day / 3600))
  _min=$(((_sec_in_day % 3600) / 60))
  _sec=$((_sec_in_day % 60))
  _q=$((_days / 36524))
  _r=$((_days % 36524))
  _y=$((1970 + _q * 100))
  _q=$((_r / 1461))
  _r=$((_r % 1461))
  _y=$((_y + _q * 4))
  if [ "$_q" -lt 25 ]; then
    _q=$((_r / 365))
    [ "$_q" -gt 3 ] && _q=3
    _r=$((_r - _q * 365))
    _y=$((_y + _q))
  else
    _r=$((_r - 1461))
    _y=$((_y + 4))
  fi
  if [ $(((_y % 4 == 0 && _y % 100 != 0) || _y % 400 == 0)) -eq 1 ]; then
    _month_days="31 29 31 30 31 30 31 31 30 31 30 31"
  else
    _month_days="31 28 31 30 31 30 31 31 30 31 30 31"
  fi
  _m=0
  for _days_in_m in $_month_days; do
    _m=$((_m + 1))
    if [ "$_r" -lt "$_days_in_m" ]; then
      break
    fi
    _r=$((_r - _days_in_m))
  done
  _d=$((_r + 1))
  printf '%04d-%02d-%02dT%02d:%02d:%02dZ' "$_y" "$_m" "$_d" "$_hr" "$_min" "$_sec"
}

# Load configs into shell variables in one pass per file to save IO/forks.
load_conf_file() {
  _lcf_path="$1"
  [ -f "$_lcf_path" ] || return 1
  _lcf_section=""
  while IFS='=' read -r _lcf_k _lcf_v || [ -n "$_lcf_k" ]; do
    case "$_lcf_k" in
      '['*']')
        _lcf_section="${_lcf_k#?}"
        _lcf_section="${_lcf_section%?}"
        case "$_lcf_section" in ''|*[!A-Za-z0-9_]*) _lcf_section="!" ;; esac
        continue ;;
      ''|'#'*|';'*|*[!A-Za-z0-9_]*) continue ;;
    esac
    [ "$_lcf_section" != "!" ] || continue
    if [ -n "$_lcf_section" ]; then
      _lcf_key="${_lcf_section}_${_lcf_k}"
    else
      _lcf_key="$_lcf_k"
    fi
    # Values remain data. Only validated keys/section names enter the eval syntax.
    eval "C_${_lcf_key}=\"\$_lcf_v\""
  done < "$_lcf_path"
}

# Batch-load multiple config files in a single awk pass (for fullconfig).
# Preserves load_conf_file semantics and skips recording/telegram when
# INTEGRATION_PROFILE=frigate_ha. Falls back to load_conf_file if awk is missing.
load_conf_files() {
  _lcfs_list=""
  for _lcfs_f in "$@"; do
    [ -f "$_lcfs_f" ] && _lcfs_list="$_lcfs_list $_lcfs_f"
  done
  [ -n "$_lcfs_list" ] || return 0
  if command -v awk >/dev/null 2>&1; then
    _lcfs_out="$(awk -v fskip="${LOAD_CONF_FRIGATE_SKIP:-0}" '
      FNR == 1 {
        sec = ""
        skip = (fskip == 1 && (FILENAME ~ /\/(recording|telegram)\.conf$/) && vals["INTEGRATION_PROFILE"] == "frigate_ha")
      }
      skip { next }
      {
        eq = index($0, "=")
        if (eq == 0) {
          if ($0 ~ /^\[.*\]$/) {
            s = substr($0, 2, length($0) - 2)
            sec = (s ~ /^[A-Za-z0-9_]+$/) ? s : "!"
          }
          next
        }
        k = substr($0, 1, eq - 1)
        if (k !~ /^[A-Za-z0-9_]+$/ || sec == "!") next
        v = substr($0, eq + 1)
        fk = (sec != "" ? sec "_" k : k)
        vals[fk] = v
      }
      END {
        q = sprintf("%c", 39)
        rep = q "\\" q q
        for (fk in vals) {
          v = vals[fk]
          gsub(q, rep, v)
          printf "C_%s=%s%s%s\n", fk, q, v, q
        }
      }
    ' $_lcfs_list 2>/dev/null)" && { eval "$_lcfs_out"; return 0; }
  fi
  for _lcfs_f in $_lcfs_list; do
    if [ "$_lcfs_f" = "/mnt/config/recording.conf" ] || [ "$_lcfs_f" = "/mnt/config/telegram.conf" ]; then
      [ "${C_INTEGRATION_PROFILE:-default}" = "frigate_ha" ] && continue
    fi
    load_conf_file "$_lcfs_f" || true
  done
}

# Read one-line configuration files such as hostname/timezone/NTP without
# treating their value as a key=value assignment.
read_single_config() {
  _rsc_file="$1"; _rsc_default="$2"; _rsc_value=""
  if [ -r "$_rsc_file" ]; then
    while IFS= read -r _rsc_line || [ -n "$_rsc_line" ]; do
      case "$_rsc_line" in ''|'#'*) continue ;; esac
      _rsc_value="$_rsc_line"
      break
    done < "$_rsc_file"
  fi
  [ -n "$_rsc_value" ] || _rsc_value="$_rsc_default"
  printf '%s\n' "$_rsc_value"
}

# Helper to get the loaded value or default
get_cfg() {
  eval "_gc_val=\"\$C_$1\""
  if [ -z "$_gc_val" ]; then
    echo "$2"
  else
    echo "$_gc_val"
  fi
}

detect_primary_ip() {
  primary_ip=""
  if [ -r /tmp/camera_ip.txt ]; then
    read -r primary_ip < /tmp/camera_ip.txt
  fi
  if [ -z "$primary_ip" ]; then
    primary_ip="$(ifconfig 2>/dev/null | awk '
      /inet addr:[0-9]/ {
        split($2, a, ":")
        if (a[2] !~ /^127\./) {
          print a[2]
          exit
        }
      }
      /inet [0-9]/ {
        if ($2 !~ /^127\./) {
          print $2
          exit
        }
      }
    ')"
  fi
  [ -n "$primary_ip" ] || primary_ip="CAMERA-IP"
}

truthy_flag() {
  case "$1" in
    1|true|on|yes|enabled)
      echo "1"
      ;;
    *)
      echo "0"
      ;;
  esac
}

# Standalone go2rtc.yaml and the Scrypted (HomeKit Secure Video) sheet of Diagnostics. Plain text, no password: go2rtc
# reads ${CAMERA_RTSP_PASSWORD} from its environment; Scrypted has no such substitution, so its sheet says PASSWORD.
# Inputs (set by the caller): sy_slug sy_host sy_user sy_redact sy_sub primary_ip rtsp_port sy_talk sy_onvif sy_onvif_port
# width0 height0 fps0 codec0_name width1 height1 fps1 codec1_name.

# The camera serves its web UI over plain HTTP on port 80 only (HTTPS is the
# job of a reverse proxy on the owner's network).

sanitize_int() {
  raw="$1"
  fallback="$2"
  case "$raw" in
    ''|*[!0-9]*)
      echo "$fallback"
      ;;
    *)
      echo "$raw"
      ;;
  esac
}

codec_name() {
  case "$1" in
    2)
      echo "H265"
      ;;
    0)
      echo "H264"
      ;;
    *)
      echo "unknown"
      ;;
  esac
}

# cfg_int VAR KEY DEFAULT: get_cfg + sanitize_int into a variable, without the two subshells (read_rtsp_stream_summary
# calls it 33 times, each camera page poll). Same result: an empty or non-numeric value gives the default.
cfg_int() {
  eval "_ci_val=\"\$C_$2\""
  case "$_ci_val" in ''|*[!0-9]*) _ci_val="$3" ;; esac
  eval "$1=\"\$_ci_val\""
}

# codec_name without a subshell: codec_name_to VAR CODE
codec_name_to() {
  case "$2" in 2) eval "$1=H265" ;; 0) eval "$1=H264" ;; *) eval "$1=unknown" ;; esac
}

read_rtsp_stream_summary() {
    # Main Stream [0]. format / smartmode and Smart tuning values are legacy metadata kept in the state API for older
    # clients; the active free RTSP encoder reads global vbr / smart from [0] instead (both streams unless overridden).
    cfg_int codec0 0_codec 2
    cfg_int width0 0_width 1920
    cfg_int height0 0_height 1080
    cfg_int mainres0 0_mainres 1080
    cfg_int fps0 0_fps 16
    cfg_int bps0 0_bps 1000
    cfg_int profile0 0_profile 3
    cfg_int goplen0 0_goplen 50
    cfg_int brmode0 0_brmode 1
    cfg_int minqp0 0_minqp 20
    cfg_int maxqp0 0_maxqp 51
    cfg_int smartmode0 0_smartmode 1
    cfg_int vbr0 0_vbr 0; cfg_int smart0 0_smart 0
    qp_skip0=1
    if [ -r /mnt/config/rtsp.env ]; then
      while IFS= read -r _qpl || [ -n "$_qpl" ]; do
        case "$_qpl" in
          RTSP_QP_SKIP=*)
            _qpv="${_qpl#RTSP_QP_SKIP=}"
            _qpv="${_qpv#\"}" ; _qpv="${_qpv%\"}"
            _qpv="${_qpv#\'}" ; _qpv="${_qpv%\'}"
            case "$_qpv" in 0|1|2) qp_skip0="$_qpv" ;; esac
            ;;
        esac
      done < /mnt/config/rtsp.env
    fi
    cfg_int smartgoplen0 0_smartgoplen 0
    cfg_int smartquality0 0_smartquality 100
    cfg_int smartstatic0 0_smartstatic 500
    cfg_int maxkbps0 0_maxkbps 1500
    cfg_int targetkbps0 0_targetkbps 1200

    # Sub Stream [1]
    cfg_int codec1 1_codec 0
    cfg_int width1 1_width 640
    cfg_int height1 1_height 360
    cfg_int fps1 1_fps 8
    cfg_int bps1 1_bps 250
    cfg_int profile1 1_profile 0
    cfg_int goplen1 1_goplen 32
    cfg_int brmode1 1_brmode 1
    cfg_int minqp1 1_minqp 20
    cfg_int maxqp1 1_maxqp 51
    cfg_int smartmode1 1_smartmode 1
    cfg_int smartgoplen1 1_smartgoplen 0
    cfg_int smartquality1 1_smartquality 50
    cfg_int smartstatic1 1_smartstatic 150
    cfg_int maxkbps1 1_maxkbps 450
    cfg_int targetkbps1 1_targetkbps 400

    # tc100_rtsp encodes 640x360 and 1920x1080, or 1280x720 when [0] mainres is 720 and the kernel scales the main
    # channel (ak39_vi.main_scale, patch 0016): report what the streams really are (dashboard, Frigate YAML, HA
    # manifest). [0] width / height are not trusted: compatibility profiles wrote 1280x720 there. The frame rate is one setting for both
    # streams, [0] fps: 10, 12, 15, 20 or 25 (Settings -> Streams & audio; rtsp-launch.sh passes it as -f), else 15.
    # The caller must have run load_conf_file /mnt/config/rtspserver.conf (frigateyaml, integrationtest and
    # integrationmanifest did not, and reported 15 fps and the defaults while the camera ran at 25).
    main_720=false; [ -e "${TC100_VI_SCALE_PARAM:-/sys/module/ak39_vi/parameters/main_scale}" ] && main_720=true
    if [ "$main_720" = true ] && [ "$mainres0" = 720 ]; then width0=1280; height0=720
    else width0=1920; height0=1080; fi
    width1=640; height1=360
    case "$fps0" in 10|12|15|20|25) ;; *) fps0=15 ;; esac
    fps1=$fps0

    codec_name_to codec0_name "$codec0"
    codec_name_to codec1_name "$codec1"

    cfg_int rtsp_port PORT 554
}

# get_live_gateway — default route gateway from /proc/net/route, shell only.
# The dashboard's "Gateway" used to come from a DEFAULT_GATEWAY config key that
# nothing ever writes, so it always showed 0.0.0.0. Prints "n/a" without one.
get_live_gateway() {
  _glg_src="${ROUTE_PROC_FILE:-/proc/net/route}"
  _glg_hex=""
  if [ -r "$_glg_src" ]; then
    while read -r _glg_if _glg_dst _glg_gw _glg_rest; do
      [ "$_glg_dst" = "00000000" ] || continue
      case "$_glg_gw" in [0-9A-Fa-f][0-9A-Fa-f][0-9A-Fa-f][0-9A-Fa-f][0-9A-Fa-f][0-9A-Fa-f][0-9A-Fa-f][0-9A-Fa-f]) ;; *) continue ;; esac
      [ "$_glg_gw" = "00000000" ] && continue
      _glg_hex="$_glg_gw"
      break
    done < "$_glg_src"
  fi
  if [ -z "$_glg_hex" ]; then
    echo "n/a"
    return 0
  fi
  # Little-endian hex: 0101A8C0 -> 192.168.1.1
  _glg_a="${_glg_hex#??????}"
  _glg_b="${_glg_hex#????}"; _glg_b="${_glg_b%??}"
  _glg_c="${_glg_hex#??}"; _glg_c="${_glg_c%????}"
  _glg_d="${_glg_hex%??????}"
  printf '%d.%d.%d.%d\n' "0x$_glg_a" "0x$_glg_b" "0x$_glg_c" "0x$_glg_d"
}

read_reboot_epoch() {
  reboot_epoch=0

  [ "$_SCRIPT_BTIME" -gt 0 ] || _read_script_btime
  if [ "$_SCRIPT_BTIME" -gt 0 ]; then
    reboot_epoch="$_SCRIPT_BTIME"
  fi

  if [ "$reboot_epoch" -le 0 ] && [ -r /proc/uptime ]; then
    read -r uptime_raw _ < /proc/uptime
    uptime_seconds_fallback="${uptime_raw%.*}"
    uptime_seconds_fallback="$(sanitize_int "$uptime_seconds_fallback" 0)"
    _read_now_ts
    if [ "$now_ts" -gt 0 ] && [ "$uptime_seconds_fallback" -gt 0 ]; then
      reboot_epoch=$((now_ts - uptime_seconds_fallback))
    fi
  fi
}

if [ -n "$F_cmd" ]; then
  case "$F_cmd" in
  hostname)
    if [ -r /proc/sys/kernel/hostname ]; then
      cat /proc/sys/kernel/hostname
    else
      hostname
    fi
    ;;

  lumawb)
    load_lum_awb
    echo "$lum_value"
    echo "$awb_value"
    ;;

  sysusage)
    load_or_compute_usage_metrics
    echo "CPU: $cpu% RAM: $mem_used/$mem_total kB"
    ;;

  statusline)
    # Kept for old pages and scripts; the UI polls cgi-bin/statusline.cgi (same JSON).
    statusline_json
    ;;

  isp_tune)
    # Live image tuning: configured values, ISP_TUNE flag and what the
    # tc100_rtsp reports as applied (/var/run/isp_tune.status).
    . /mnt/scripts/isp-tune.sh
    isp_tune_json
    ;;

  perfprofile)
    get_perf_profile
    ;;

  get_events)
    # Source event logger
    . /mnt/scripts/event-logger.sh

    since_param="${F_since:-0}"
    limit_param="${F_limit:-50}"

    # Validate parameters
    since_param="$(sanitize_int "$since_param" 0)"
    limit_param="$(sanitize_int "$limit_param" 50)"
    if [ "$limit_param" -gt 200 ]; then
      limit_param=200
    fi

    get_events_since "$since_param" "$limit_param"
    ;;

  list_presets)
    presets_dir="/mnt/config/presets"
    mkdir -p "$presets_dir"

    if wants_json_response; then
      printf '{"presets":['
      first=1
      for preset_file in "$presets_dir"/*.json; do
        [ -f "$preset_file" ] || continue
        if [ "$first" = "1" ]; then
          first=0
        else
          printf ','
        fi
        preset_name="${preset_file##*/}"
        preset_name="${preset_name%.json}"
        printf '{"name":"'
        json_escape "$preset_name"
        printf '"}'
      done
      printf ']}'
    else
      for _pf in "$presets_dir"/*.json; do
        [ -f "$_pf" ] || continue
        _pf="${_pf##*/}"
        printf '%s\n' "${_pf%.json}"
      done
    fi
    ;;

  load_preset)
    preset_name="${F_name:-}"
    presets_dir="/mnt/config/presets"

    if [ -z "$preset_name" ]; then
      if wants_json_response; then
        json_error "INVALID_PRESET" "Preset name required"
      else
        echo "ERROR: Preset name required"
      fi
    # SECURITY: validate the name before building a path, exactly like
    # save_preset/delete_preset do. Without this, name=../../../tmp/update_status
    # reads /mnt/config/presets/../../../tmp/update_status.json — an arbitrary
    # file read outside the presets directory. Fork-free case idiom (busybox-safe,
    # no grep -E) — rejects empty and anything with a char outside [A-Za-z0-9_-],
    # which blocks '/' and '.'.
    else
      case "$preset_name" in
        ''|*[!A-Za-z0-9_-]*)
          if wants_json_response; then
            json_error "INVALID_NAME" "Invalid preset name"
          else
            echo "ERROR: Invalid preset name"
          fi
          preset_name="" ;;
      esac
    fi
    if [ -n "$preset_name" ]; then
      preset_file="$presets_dir/$preset_name.json"
      if [ -f "$preset_file" ]; then
        if wants_json_response; then
          printf '{"preset":'
          cat "$preset_file"
          printf '}'
        else
          cat "$preset_file"
        fi
      else
        if wants_json_response; then
          json_error "PRESET_NOT_FOUND" "Preset '$preset_name' not found"
        else
          echo "ERROR: Preset '$preset_name' not found"
        fi
      fi
    fi
    ;;

  daynight)
    . /mnt/scripts/state.d/daynight.sh
    ;;

  dashinfo)
    . /mnt/scripts/state.d/dashinfo.sh
    ;;

  integrationtest)
    . /mnt/scripts/state.d/integrationtest.sh
    ;;

  integrationmanifest)
    . /mnt/scripts/state.d/integrationmanifest.sh
    ;;

  healthsnapshot)
    . /mnt/scripts/state.d/healthsnapshot.sh
    ;;

  fullconfig)
    . /mnt/scripts/state.d/fullconfig.sh
    ;;

  frigateyaml|go2rtcyaml|scryptedcfg)
    . /mnt/scripts/state.d/streams-cfg.sh
    ;;

  *)
    echo "Unsupported command '$F_cmd'"
    ;;
  esac
  fi

exit 0
