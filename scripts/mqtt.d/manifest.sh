# shellcheck shell=sh
# MQTT integration manifest and selftest publishers (lazy-loaded by scripts/mqtt-bridge.sh).

integration_manifest_fingerprint()
{
  current_primary_ip="$(detect_primary_ip_current)"
  current_hostname=""
  read -r current_hostname < /proc/sys/kernel/hostname 2>/dev/null || current_hostname=""

  _imf_out="$({
    printf 'hostname=%s\n' "$current_hostname"
    printf 'primary_ip=%s\n' "$current_primary_ip"
    for cfg_path in /mnt/config/boot.conf /mnt/config/rtspserver.conf /mnt/config/onvif.conf /mnt/config/mqtt.conf; do
      printf '[%s]\n' "$cfg_path"
      [ -r "$cfg_path" ] && cat "$cfg_path"
    done
  } | md5sum 2>/dev/null)"
  printf '%s' "${_imf_out%% *}"
}

run_local_state_cgi_query()
{
  state_query="$1"
  [ -n "$state_query" ] || return 1
  [ -x "$LOCAL_STATE_CGI" ] || return 1

  (
    cd "${LOCAL_STATE_CGI%/*}" || exit 1
    REQUEST_METHOD=GET QUERY_STRING="$state_query" ./state.cgi 2>/dev/null
  ) | awk 'BEGIN{body=0} body{print} /^$/{body=1}'
}

_MANIFEST_LAST_HOST=""

publish_integration_manifest()
{
  publish_mode="${1:-}"
  _pim_host=""
  read -r _pim_host < /proc/sys/kernel/hostname 2>/dev/null || _pim_host=""
  if [ "$publish_mode" != "force" ] && [ -s "$INTEGRATION_MANIFEST_STATE_FILE" ] && [ "$_pim_host" = "${_MANIFEST_LAST_HOST:-}" ]; then
    _pim_changed=0
    for _pim_f in /tmp/camera_ip.txt /mnt/config/boot.conf /mnt/config/rtspserver.conf /mnt/config/onvif.conf /mnt/config/mqtt.conf; do
      if [ -e "$_pim_f" ] && [ "$_pim_f" -nt "$INTEGRATION_MANIFEST_STATE_FILE" ]; then
        _pim_changed=1
        break
      fi
    done
    [ "$_pim_changed" -eq 0 ] && return 0
  fi

  manifest_fp="$(integration_manifest_fingerprint)"
  [ -n "$manifest_fp" ] || return 1

  last_manifest_fp=""
  if [ -r "$INTEGRATION_MANIFEST_STATE_FILE" ]; then
    read -r last_manifest_fp < "$INTEGRATION_MANIFEST_STATE_FILE"
  fi
  if [ "$publish_mode" != "force" ] && [ "$manifest_fp" = "$last_manifest_fp" ]; then
    _MANIFEST_LAST_HOST="$_pim_host"
    printf '%s\n' "$manifest_fp" > "$INTEGRATION_MANIFEST_STATE_FILE" 2>/dev/null || true
    return 0
  fi

  manifest_payload="$(run_local_state_cgi_query 'cmd=integrationmanifest&redact=1')" || return 1
  [ -n "$manifest_payload" ] || return 1
  mqtt_publish_topic_suffix "integration/manifest" "$manifest_payload" 1 >/dev/null 2>&1 || return 1
  _MANIFEST_LAST_HOST="$_pim_host"
  printf '%s\n' "$manifest_fp" > "$INTEGRATION_MANIFEST_STATE_FILE" 2>/dev/null || true
}

publish_integration_selftest()
{
  selftest_payload="$(run_local_state_cgi_query 'cmd=integrationtest')" || return 1
  [ -n "$selftest_payload" ] || return 1
  mqtt_publish_topic_suffix "integration/selftest" "$selftest_payload" 1 >/dev/null 2>&1 || return 1
}
