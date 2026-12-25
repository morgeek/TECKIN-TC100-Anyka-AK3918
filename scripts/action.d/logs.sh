# shellcheck shell=sh
# action.cgi commands: Logs.
# Sourced by www/cgi-bin/action.cgi after its checks (rate limit, CSRF,
# audit log) and helpers; F_* are the request fields. Only the file of the
# requested command is read, so a request parses this file, not all of them.

  # the video server log (tc100_rtsp)
  _vlog=/tmp/logs/tc100_rtsp.log

LOG_SUMMARY_TAIL_LINES=40
LOG_DMESG_TAIL_LINES=200
LOG_VIDEO_TAIL_LINES=256

# Only log files: on Linux 6.6 /var/log is a link to /tmp, which also holds the running programs (tc100_rtsp,
# libakuio.so), the CSRF token, password caches and markers such as /tmp/flashmode. Showing them leaked secrets
# into the page, and "Clear" emptied them, which broke the camera until the next restart.
is_log_file() {
  case "${1##*/}" in
    messages|messages.[0-9]*|*.log|*.log.[0-9]*|*.csv) [ -f "$1" ] ;;
    *) return 1 ;;
  esac
}

emit_log_tail_dir() {
  log_dir="$1"
  heading="$2"
  tail_lines="$3"
  found=0

  for log_file in "$log_dir"/*; do
    is_log_file "$log_file" || continue
    if [ "$found" -eq 0 ]; then
      echo "$heading<br/>"
      found=1
    fi
    echo "--- $(basename "$log_file") ---<br/>"
    tail -n "$tail_lines" "$log_file" 2>/dev/null | sed 's/&/\&amp;/g; s/</\&lt;/g; s/>/\&gt;/g' || true
    echo "<br/>"
  done

  if [ "$found" -eq 0 ]; then
    echo "$heading<br/>No log files found.<br/>"
  fi
}

clear_log_dir_files() {
  log_dir="$1"
  cleared=0

  for log_file in "$log_dir"/*; do
    is_log_file "$log_file" || continue
    : > "$log_file" 2>/dev/null || true
    cleared=$((cleared + 1))
  done

  echo "$cleared"
}

  case "$F_cmd" in
    showlog)
      if wants_json_response; then
        json_body_err "FORMAT_NOT_SUPPORTED" "showlog command does not support JSON format"
      else
        echo "<pre>"
        case "${F_logname}" in
          "" | 1)
            emit_log_tail_dir "/var/log" "Summary of /var/log (tail -n ${LOG_SUMMARY_TAIL_LINES})" "$LOG_SUMMARY_TAIL_LINES"
            emit_log_tail_dir "/mnt/log" "=== /mnt/log (tail -n ${LOG_SUMMARY_TAIL_LINES}) ===" "$LOG_SUMMARY_TAIL_LINES"
            emit_log_tail_dir "/tmp/logs" "=== /tmp/logs (tail -n ${LOG_SUMMARY_TAIL_LINES}) ===" "$LOG_SUMMARY_TAIL_LINES"
            emit_log_tail_dir "/tmp/log" "=== /tmp/log (tail -n ${LOG_SUMMARY_TAIL_LINES}) ===" "$LOG_SUMMARY_TAIL_LINES"
            ;;

          2)
            echo "Content of dmesg (tail -n ${LOG_DMESG_TAIL_LINES})<br/>"
            # escaped as emit_log_tail_dir does: a log line is text, never HTML of the page (audit 2026-12-03)
            /bin/dmesg 2>/dev/null | tail -n "$LOG_DMESG_TAIL_LINES" | sed 's/&/\&amp;/g; s/</\&lt;/g; s/>/\&gt;/g'
            ;;

          3)
            echo "Content of ${_vlog##*/} (tail -n ${LOG_VIDEO_TAIL_LINES})<br/>"
            if [ -f $_vlog ]; then
              tail -n "$LOG_VIDEO_TAIL_LINES" $_vlog | sed 's/&/\&amp;/g; s/</\&lt;/g; s/>/\&gt;/g'
            else
              echo "Log file not found: $_vlog"
            fi
            ;;

        esac
        echo "</pre>"
      fi
    ;;
    clearlog)
      if wants_json_response; then
        json_body_err "FORMAT_NOT_SUPPORTED" "clearlog command does not support JSON format"
      else
        echo "<pre>"
        case "${F_logname}" in
          "" | 1)
            cleared_var="$(clear_log_dir_files /var/log)"
            cleared_mnt="$(clear_log_dir_files /mnt/log)"
            echo "Summary logs cleared<br/>"
            echo "/var/log files cleared: $cleared_var<br/>"
            echo "/mnt/log files cleared: $cleared_mnt<br/>"
            ;;
          2)
            echo "Content of dmesg cleared<br/>"
            /bin/dmesg -c > /dev/null
            ;;
          3)
            echo "Content of ${_vlog##*/} cleared<br/>"
            : > $_vlog 2>/dev/null || true
            ;;
        esac
        echo "</pre>"
      fi
    ;;
  esac
