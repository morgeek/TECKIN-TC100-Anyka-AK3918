# shellcheck shell=sh
# action.cgi commands for scheduled off-site config backup (scripts/config-backup.sh). The signed snapshot link
# (scripts/share-snap.sh) has no command any more: nothing serves the link to a visitor yet (rc10 review).
# Sourced by www/cgi-bin/action.cgi after its checks and helpers; F_* are the request fields.

  case "$F_cmd" in

    backup_info)
      _bk_c=/mnt/config/backup.conf
      _bk_en="$(normalize_bool "$(read_kv_config_value "$_bk_c" BACKUP_ENABLE 0)")"
      _bk_url="$(read_kv_config_value "$_bk_c" BACKUP_URL "")"
      _bk_auth="$(read_kv_config_value "$_bk_c" BACKUP_AUTH "")"
      _bk_sig="$(read_kv_config_value "$_bk_c" BACKUP_SIGV4 "")"
      _bk_sec="$(normalize_bool "$(read_kv_config_value "$_bk_c" BACKUP_INCLUDE_SECRETS 0)")"
      case "$_bk_url" in http://?*|https://?*) ;; *) _bk_url="" ;; esac
      case "$_bk_url" in *[!A-Za-z0-9._~:/?\&=%+@#,-]*) _bk_url="" ;; esac
      case "$_bk_sig" in ''|*[!A-Za-z0-9:._-]*) _bk_sig="" ;; esac
      _bk_as=0; [ -n "$_bk_auth" ] && _bk_as=1
      _bk_st="$(sh /mnt/scripts/config-backup.sh status 2>/dev/null || echo never)"
      _bk_st="$(json_escape "$_bk_st")"
      printf '{"ok":true,"backup":{"enable":%s,"url":"%s","auth_set":%s,"sigv4":"%s","include_secrets":%s,"status":"%s"}}\n' \
        "$_bk_en" "$_bk_url" "$_bk_as" "$_bk_sig" "$_bk_sec" "$_bk_st"
    ;;

    backup_save)
      _bk_c=/mnt/config/backup.conf
      _bk_en="$(normalize_bool "${F_backup_enable:-0}")"
      _bk_url="${F_backup_url:-}"; _bk_url="${_bk_url%/}"
      _bk_auth="${F_backup_auth:-}"
      _bk_sig="${F_backup_sigv4:-}"
      _bk_sec="$(normalize_bool "${F_backup_include_secrets:-0}")"
      _bk_bad=""
      case "$_bk_url" in ''|http://?*|https://?*) ;; *) _bk_bad="The backup address must start with http:// or https://." ;; esac
      case "$_bk_url" in *[!A-Za-z0-9._~:/?\&=%+@#,-]*) _bk_bad="The backup address holds characters that are not allowed." ;; esac
      [ "${#_bk_url}" -le 200 ] || _bk_bad="The backup address is too long (200 characters at most)."
      case "$_bk_auth" in *[\\$\`\;\&\|\<\>\"\']*) _bk_bad="The backup login holds characters that are not allowed." ;; esac
      [ "${#_bk_auth}" -le 250 ] || _bk_bad="The backup login is too long (250 characters at most)."
      case "$_bk_sig" in
        '') ;;
        *:*:*:*)
          case "$_bk_sig" in *[!A-Za-z0-9:._-]*) _bk_bad="The S3 SigV4 setting holds characters that are not allowed." ;; esac
          [ "${#_bk_sig}" -le 64 ] || _bk_bad="The S3 SigV4 setting is too long." ;;
        *) _bk_bad="The S3 SigV4 setting must look like aws:amz:REGION:s3." ;;
      esac
      if [ -n "$_bk_bad" ]; then
        json_body_err "INVALID_VALUE" "$_bk_bad"
      else
        install_config "$_bk_c"
        [ -f "$_bk_c" ] || { umask 077; : > "$_bk_c"; }
        chmod 600 "$_bk_c" 2>/dev/null || true
        rewrite_config "$_bk_c" BACKUP_ENABLE "$_bk_en"
        rewrite_config "$_bk_c" BACKUP_URL "\"$_bk_url\""
        if [ "$_bk_auth" = "-" ]; then rewrite_config "$_bk_c" BACKUP_AUTH '""'
        elif [ -n "$_bk_auth" ]; then rewrite_config "$_bk_c" BACKUP_AUTH "\"$_bk_auth\""; fi
        rewrite_config "$_bk_c" BACKUP_SIGV4 "\"$_bk_sig\""
        rewrite_config "$_bk_c" BACKUP_INCLUDE_SECRETS "$_bk_sec"
        chmod 600 "$_bk_c" 2>/dev/null || true
        sh /mnt/scripts/config-backup.sh job >/dev/null 2>&1
        json_body_ok "Backup settings saved."
      fi
    ;;

    backup_run)
      sh /mnt/scripts/config-backup.sh run >/dev/null 2>&1
      case $? in
        0) json_body_ok "Backup uploaded." ;;
        3) json_body_err "BACKUP_OFF" "The backup is off or has no address: turn it on, enter the address and save first." ;;
        *) json_body_err "BACKUP_FAILED" "Backup failed (check URL, login, and network)." ;;
      esac
    ;;


  esac
