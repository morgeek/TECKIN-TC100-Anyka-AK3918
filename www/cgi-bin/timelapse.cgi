#!/bin/sh
# Timelapse pictures on the SD card (scripts/timelapse.sh): the Recordings page player lists them from here.
#   cmd=list_days                       {"state":"...","days":[{"date":"YYYY-MM-DD","n":N},...]} newest first
#   cmd=list&date=YYYY-MM-DD            {"date":"...","files":["HHMMSS",...]} oldest first
#   cmd=img&date=YYYY-MM-DD&t=HHMMSS    the picture (JPEG)
#   cmd=delete_day&date=YYYY-MM-DD      removes the day (POST with the CSRF token, rate limited)
# Names are checked against the exact patterns before any path is built: nothing else reaches the file system.
# The player itself reads the pictures through /timelapse/ (a link made at boot, like /DCIM/): no shell per picture.

. /mnt/www/cgi-bin/func.cgi

TL_ROOT="${TL_ROOT:-/mnt/sd/timelapse}"

_d="${F_date##*/}"
case "$_d" in [0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]) ;; *) _d= ;; esac
_t="${F_t##*/}"
case "$_t" in [0-9][0-9][0-9][0-9][0-9][0-9]) ;; *) _t= ;; esac

if [ "$F_cmd" = img ]; then
  if [ -n "$_d" ] && [ -n "$_t" ] && [ -s "$TL_ROOT/$_d/$_t.jpg" ]; then
    printf 'Content-type: image/jpeg\r\nCache-Control: max-age=3600\r\n\r\n'
    exec cat "$TL_ROOT/$_d/$_t.jpg"
  fi
  printf 'Status: 404 Not Found\r\nContent-type: text/plain\r\n\r\nno such picture\n'
  exit 0
fi

case "$F_cmd" in
  delete_day) rate_limit_check 10 60; mutation_guard ;;
esac

printf 'Content-type: application/json\r\nCache-Control: no-store\r\n\r\n'

case "$F_cmd" in
  list_days)
    _st=; [ -r /tmp/timelapse.status ] && read -r _st _ < /tmp/timelapse.status
    case "$_st" in idle|ok|no_time|no_card|no_picture|disk_full|write_error) ;; *) _st=off ;; esac
    printf '{"state":"%s","days":[' "$_st"
    _sep=
    for _dd in $(ls -1r "$TL_ROOT" 2>/dev/null); do
      case "$_dd" in [0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]) ;; *) continue ;; esac
      [ -d "$TL_ROOT/$_dd" ] || continue
      _n=$(ls -1 "$TL_ROOT/$_dd" 2>/dev/null | wc -l)
      printf '%s{"date":"%s","n":%s}' "$_sep" "$_dd" "$((_n + 0))"
      _sep=,
    done
    echo ']}'
  ;;
  list)
    if [ -n "$_d" ] && [ -d "$TL_ROOT/$_d" ]; then
      printf '{"date":"%s","files":' "$_d"
      ls -1 "$TL_ROOT/$_d" 2>/dev/null | awk 'BEGIN { printf "[" }
        /^[0-9][0-9][0-9][0-9][0-9][0-9]\.jpg$/ { printf "%s\"%s\"", (n++ ? "," : ""), substr($0, 1, 6) }
        END { print "]}" }'
    else
      echo '{"date":"","files":[]}'
    fi
  ;;
  delete_day)
    if [ -n "$_d" ] && [ -d "$TL_ROOT/$_d" ]; then
      rm -rf "${TL_ROOT:?}/$_d" && echo '{"ok":true}' || echo '{"ok":false,"error":"delete failed"}'
    else
      echo '{"ok":false,"error":"invalid date"}'
    fi
  ;;
  *)
    echo '{"ok":false,"error":"unsupported command"}'
  ;;
esac
