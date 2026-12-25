# shellcheck shell=sh
# action.cgi commands: Microphone, speaker, push-to-talk, sound detection.
# Sourced by www/cgi-bin/action.cgi after its checks (rate limit, CSRF,
# audit log) and helpers; F_* are the request fields. Only the file of the
# requested command is read, so a request parses this file, not all of them.

PTT_VOLUME_FILE="/mnt/config/pttvolume.conf"
PTT_LAST_PCM_FILE="/tmp/ptt-last.pcm"
# ALSA playback through scripts/speaker-play.sh FILE VOLUME(0-100)
PTT_SPEAKER_PLAY="/mnt/scripts/speaker-play.sh"
ptt_ready() { [ -r "$PTT_SPEAKER_PLAY" ] && command -v aplay >/dev/null 2>&1; }

ptt_backend_status() {
  if ptt_ready; then
    if wants_json_response; then
      json_body_ok "OK"
    else
      echo "OK"
    fi
  else
    if wants_json_response; then
      json_body_err "PTT_BIN_MISSING" "PTT_BIN_MISSING"
    else
      echo "PTT_BIN_MISSING"
    fi
  fi
}

read_ptt_volume() {
  ptt_vol_val="$(head -n1 "$PTT_VOLUME_FILE" 2>/dev/null | tr -d '[:space:]')"
  volume="$(sanitize_int_range "$ptt_vol_val" 0 100 90)"
  if wants_json_response; then
    json_body_ok "$volume"
  else
    echo "$volume"
  fi
}

resolve_audio_test_source() {
  for candidate in /mnt/config/audio-test.wav /mnt/config/ptt-test.wav "$PTT_LAST_PCM_FILE" /mnt/sounds/startup.alaw /mnt/sounds/startup.pcm sounds/startup.pcm; do
    [ -r "$candidate" ] || continue
    echo "$candidate"
    return 0
  done

  latest_candidate=""
  for candidate in /tmp/pttaudio_*.pcm /tmp/pttaudio_*.wav; do
    [ -r "$candidate" ] || continue
    latest_candidate="$candidate"
  done

  if [ -n "$latest_candidate" ]; then
    echo "$latest_candidate"
    return 0
  fi

  return 1
}

play_audio_test_source() {
  audio_source="$1"
  audio_volume="$(sanitize_int_range "$2" 0 100 90)"

  if [ -z "$audio_source" ] || [ ! -r "$audio_source" ]; then
    if wants_json_response; then
      json_body_err "AUDIO_TEST_FAILED" "no readable source file. Upload audio first (PTT) or provide a valid path."
    else
      echo "Audio test failed: no readable source file. Upload audio first (PTT) or provide a valid path."
    fi
    return 1
  fi

  if ! ptt_ready; then
    if wants_json_response; then
      json_body_err "AUDIO_TEST_FAILED" "the speaker player (aplay) is missing on the camera."
    else
      echo "Audio test failed: the speaker player (aplay) is missing on the camera."
    fi
    return 1
  fi
  case "$audio_source" in
      *.pcm|*.wav)
      ( sh "$PTT_SPEAKER_PLAY" "$audio_source" "$audio_volume" ) </dev/null >/dev/null 2>&1 &
      if wants_json_response; then
        json_body_ok "Playing $audio_source at volume $audio_volume"
      else
        echo "Play $audio_source at volume $audio_volume"
      fi
      return 0
      ;;
      *)
      if wants_json_response; then
        json_body_err "AUDIO_TEST_FAILED" "unsupported source format: $audio_source"
      else
        echo "Audio test failed: unsupported source format: $audio_source"
      fi
      return 1
      ;;
  esac
}

  case "$F_cmd" in

    conf_audioin)
      # the stream audio is fixed (G.711 A-law, 8 kHz): only the microphone level is a setting
      volume=$(sanitize_int_range "${F_audioinVol}" 0 15 10)
      if ! /mnt/bin/rwconf /mnt/config/rtspserver.conf w " " volume "$volume"; then
        if wants_json_response; then
          json_body_err "CONFIG_WRITE_FAILED" "Settings could not be written. Check the SD card."
        else
          echo "Settings write failed; no restart scheduled.<br/>"
        fi
        exit 0
      fi

      # the level applies at once
      amixer -q -D hw:0 cset name='LineIn Capture Volume' "$volume" >/dev/null 2>&1
      if wants_json_response; then
        json_body_ok "Audio settings updated."
      else
        echo "Audio settings updated.<br/>"
      fi
    ;;

    set_sound_detection)
      enable=$(normalize_bool "${F_sound_det_enable}")
      threshold=$(sound_threshold_db "${F_sound_det_threshold}" -24)
      interval=$(sanitize_int_range "${F_sound_det_interval}" 1 300 2)
      apply_sound_detection "$enable" "$threshold" "$interval"
      if wants_json_response; then
        json_body_ok "Sound detection settings updated."
      else
        echo "Sound detection settings updated.<br/>"
      fi
    ;;

    audio_test)
      F_audioSource=$(printf '%b' "${F_audioSource//%/\\x}")
      F_audiotestVol=$(sanitize_int_range "${F_audiotestVol}" 0 100 90)
      if [ -z "$F_audioSource" ]; then
        F_audioSource="$(resolve_audio_test_source || true)"
      fi
      play_audio_test_source "$F_audioSource" "$F_audiotestVol"
    ;;

    play_sound)
      # siren, startup or any clip of Settings -> Sounds (a custom one of that name first: sound_path); chime and alert
      # were removed on 2026-11-06: a caller that still asks for them gets the startup sound
      _snd_name="$(printf '%s' "${F_sound:-startup}" | tr -cd 'a-zA-Z0-9_-')"
      case "$_snd_name" in chime|alert) sound_path "$_snd_name" >/dev/null || _snd_name=startup ;; esac
      _snd_file="$(sound_path "$_snd_name")" || _snd_file=""
      _snd_vol=$(sanitize_int_range "${F_volume:-90}" 0 100 90)
      if [ -n "$_snd_file" ] && [ -x /mnt/scripts/speaker-play.sh ]; then
        /mnt/scripts/speaker-play.sh "$_snd_file" "$_snd_vol" >/dev/null 2>&1 &
        if wants_json_response; then
          json_body_ok "Playing ${_snd_name}"
        else
          echo "Playing ${_snd_name}<br/>"
        fi
      else
        if wants_json_response; then
          json_body_err "SOUND_NOT_FOUND" "Sound clip ${_snd_name} not found."
        else
          echo "Sound clip ${_snd_name} not found.<br/>"
        fi
      fi
    ;;


    get_ptt_vol)
        read_ptt_volume
    ;;

    get_ptt_status)
        ptt_backend_status
    ;;

    conf_ptt)
        safe_ptt_vol="$(sanitize_int_range "$F_audiooutVol" 0 100 90)"
        echo "$safe_ptt_vol" > "$PTT_VOLUME_FILE"
        if wants_json_response; then
          json_body_ok "Push-to-talk volume set to $safe_ptt_vol"
        else
          echo "Push-to-talk volume set to $safe_ptt_vol"
        fi
    ;;
  esac
