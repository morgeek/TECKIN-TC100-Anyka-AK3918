#!/bin/sh
# (Re)start the free RTSP server tc100_rtsp with the settings of config/rtspserver.conf (what the web UI writes:
# codec, bit rate, port, microphone gain). Used by the boot script and by controlscripts/rtsp-h26x
# (Services page, "Apply" buttons).
TB=/mnt/tc100test; CONF=/mnt/config/rtspserver.conf; PWD_FILE=/mnt/config/user.pwd
[ -f $TB/tc100_rtsp ] || exit 1
# stop: SIGTERM first, so that the recorder closes its file (index, duration); SIGKILL after 5 s
stop_rtsp() { killall tc100_rtsp 2>/dev/null || return 0; i=0; while pidof tc100_rtsp >/dev/null && [ $i -lt 10 ]; do sleep 0.5; i=$((i+1)); done; killall -9 tc100_rtsp 2>/dev/null; return 0; }
cmp -s $TB/tc100_rtsp /tmp/tc100_rtsp 2>/dev/null || { stop_rtsp; cp $TB/tc100_rtsp /tmp/tc100_rtsp && chmod +x /tmp/tc100_rtsp; }
# sensor tuning (the camera's own isp.conf): without it the ISP runs untuned (colour cast, which the software white
# balance then has to correct on every frame). Checked before every start, not only at boot; in flash mode the copy
# the install hook made may only be on the card (/mnt/sd/config).
if [ ! -s /lib/firmware/anyka/isp.conf ]; then
  if [ ! -s /vendor/isp.conf ]; then
    # the vendor partition, or the old place of the image on a camera of the F6 layout not moved yet (vendor-mount)
    _vm=$(sh /mnt/v3/linux66-sd/vendor-mount /vendor 2>/dev/null) &&
      echo "rtsp-launch: mounted the flash vendor image read-only at /vendor ($_vm)" > /dev/console
  fi
  mkdir -p /lib/firmware/anyka
  ISPN=$(sed -n 's/^ISP_CONF=//p' /tmp/board.conf 2>/dev/null | head -n 1)
  # (the order the boot script used when it made this choice too, before AU-44: the card's copy before the files of
  # the firmware folder)
  _isp_src=
  for f in /vendor/isp.conf ${ISPN:+/mnt/config/$ISPN /mnt/sd/config/$ISPN} /mnt/config/isp_f23_mipi_2lane.conf \
      /mnt/sd/config/isp_f23_mipi_2lane.conf $TB/isp_f23_mipi_2lane.conf $TB/isp_f23_mipi2lane.conf /mnt/config/isp.conf; do
    [ -s "$f" ] && { cp "$f" /lib/firmware/anyka/isp.conf && chmod 644 /lib/firmware/anyka/isp.conf 2>/dev/null; _isp_src=$f; break; }
  done
  [ -s /lib/firmware/anyka/isp.conf ] &&
    echo "rtsp-launch: ISP tuning: $_isp_src ($(wc -c < /lib/firmware/anyka/isp.conf 2>/dev/null) bytes) -> /lib/firmware/anyka/isp.conf" > /dev/console
  # issue #18 (TS100 trial): no copy anywhere, but the stock firmware is still in the flash: take the camera's own file
  # from its stock /usr (read only), and keep it on the card for the next starts and for the flash install
  # (tried once per boot: on a camera without the stock firmware the scan of the flash takes some seconds). Never in
  # flash mode (/tmp/flashmode): the stock /usr is overwritten there, and the scan copied ~5.7 MiB to RAM for nothing (AU-27)
  if [ ! -s /lib/firmware/anyka/isp.conf ] && [ ! -f /tmp/flashmode ] && [ -f /mnt/v3/install/isp-from-stock.sh ] && [ ! -e /tmp/isp-from-stock.tried ] &&
     : > /tmp/isp-from-stock.tried && sh /mnt/v3/install/isp-from-stock.sh /lib/firmware/anyka/isp.conf > /dev/console 2>&1; then
    chmod 644 /lib/firmware/anyka/isp.conf 2>/dev/null
    if grep -q " /mnt/sd vfat " /proc/mounts 2>/dev/null; then
      mkdir -p /mnt/sd/config 2>/dev/null
      [ -s "/mnt/sd/config/${ISPN:-isp_f23_mipi_2lane.conf}" ] ||
        cp /lib/firmware/anyka/isp.conf "/mnt/sd/config/${ISPN:-isp_f23_mipi_2lane.conf}" 2>/dev/null
    fi
  fi
  # the file also carries the sensor's register init list: without it the sensor is found but never started
  [ -s /lib/firmware/anyka/isp.conf ] || echo "rtsp-launch: no sensor tuning file (isp.conf): the sensor cannot be started, no picture (put the camera's isp_f23_mipi_2lane.conf in config/ on the card)" > /dev/console
fi
# value of a key of daynight.conf (last line wins). Defined before its first use (NIGHT_720P below): a call before the
# definition fails in ash and the test is always false (AU-05: NIGHT_720P=1 never gave 720p at night).
dnc() { sed -n "s/^$1=//p" /mnt/config/daynight.conf 2>/dev/null | tail -n 1; }
# Frame rate (Settings -> Streams & audio, rtspserver.conf [0] fps): one rate for both streams (they share the capture
# loop). Only 10, 12, 15, 20 and 25 are passed as -f; anything else (the 16 of older config files, an empty value)
# leaves tc100_rtsp at its default of 15.
fps_opt() { case "$1" in 10|12|15|20|25) echo "-f $1" ;; esac; }
CODEC=h265; KBPS=${RTSP_KBPS:-1500}; PORT=554; SUBCODEC=h264; SUBKBPS=400; ENCOPT=
# codec in rtspserver.conf (Video page): 0 = H.264, 2 = H.265 (1, written by older 6.6 boot scripts, = H.264)
if [ -f $CONF ]; then
  set -- $(LD_LIBRARY_PATH=/mnt/lib /mnt/bin/rwconf $CONF r 0 codec 0 bps " " PORT 2>/dev/null)
  case "$1" in 0|1) CODEC=h264 ;; esac
  case "$2" in ''|*[!0-9]*) ;; *) KBPS=$2 ;; esac
  case "$3" in ''|*[!0-9]*) ;; *) PORT=$3 ;; esac
  # main picture size (Settings -> Main stream, [0] mainres): 720 = 1280x720, anything else the default 1920x1080
  # ([0] width / height are not read: older pages wrote 1280x720 there). tc100_rtsp itself keeps 1080p on a kernel that
  # would crop instead of scaling (no ak39_vi.main_scale). If NIGHT_720P=1 in daynight.conf, night mode forces 720p.
  RES0=$(LD_LIBRARY_PATH=/mnt/lib /mnt/bin/rwconf $CONF r 0 mainres 2>/dev/null)
  if [ "$RES0" = 720 ] || { [ "$(dnc NIGHT_720P)" = 1 ] && [ -f /tmp/tc100_bw ]; }; then
    export RTSP_WIDTH=1280 RTSP_HEIGHT=720
  fi
  set -- $(LD_LIBRARY_PATH=/mnt/lib /mnt/bin/rwconf $CONF r 1 codec 1 bps 2>/dev/null)
  [ "$1" = 2 ] && SUBCODEC=h265
  case "$2" in ''|*[!0-9]*) ;; *) SUBKBPS=$2 ;; esac
  # Video page, advanced encoding: QP range (main stream values, both streams) and keyframe interval per stream.
  # Only valid values are passed (QP 10..51 with min <= max, GOP 1..300 frames); otherwise tc100_rtsp keeps its defaults.
  set -- $(LD_LIBRARY_PATH=/mnt/lib /mnt/bin/rwconf $CONF r 0 minqp 0 maxqp 0 goplen 1 goplen 2>/dev/null)
  [ $# -eq 4 ] || set -- "" "" "" ""	# a missing key would shift the values
  # The values shipped before 3.0.1 (QP 20..51, GOP 64 / 32) were never applied: a camera still holding them keeps
  # the tested behaviour (QP 25..48, GOP 2 s) until someone sets other values on the Video page.
  [ "$1 $2" = "20 51" ] && set -- "" "" "$3" "$4"
  [ "$3" = 64 ] && [ "$4" = 32 ] && set -- "$1" "$2" "" ""
  case "$1$2" in *[!0-9]*|'') ;; *) [ "$1" -ge 10 ] && [ "$2" -le 51 ] && [ "$1" -le "$2" ] && ENCOPT="-q $1 -Q $2" ;; esac
  ENCOPT="$ENCOPT $(fps_opt "$(LD_LIBRARY_PATH=/mnt/lib /mnt/bin/rwconf $CONF r 0 fps 2>/dev/null)")"
  case "$3" in ''|*[!0-9]*) ;; *) [ "$3" -ge 1 ] && [ "$3" -le 300 ] && ENCOPT="$ENCOPT -g $3" ;; esac
  case "$4" in ''|*[!0-9]*) ;; *) [ "$4" -ge 1 ] && [ "$4" -le 300 ] && ENCOPT="$ENCOPT -G $4" ;; esac
fi
RTSP_VBR_CONFIG=0; RTSP_SMART_CONFIG=0
# Active global encoder settings: rtspserver.conf [0] vbr (0/1) and smart (0/1/2), both default 0 and both streams;
# Smart is used only with VBR enabled.
# The legacy brmode / smartmode fields are ignored. rtsp.env cannot override these global settings; its explicit
# RTSP_VBR_SUB / RTSP_SMART_SUB variables can override only the sub-stream. Night and low-light settings follow.
if [ -f $CONF ]; then
  set -- $(LD_LIBRARY_PATH=/mnt/lib /mnt/bin/rwconf $CONF r 0 vbr 0 smart 2>/dev/null)
  [ $# -eq 2 ] || set -- "" ""
  case "$1" in 1) RTSP_VBR_CONFIG=1 ;; esac
  case "$2" in 1|2) RTSP_SMART_CONFIG=$2 ;; esac
fi
# the night parameter set (rc15: R14-02 passed, the stock firmware always uses it) and 10 fps in low light by day
# (rc15: R12-02 passed, the stock firmware does it) are on in tc100_rtsp itself unless their variable is 0 (AU-09: the
# default lives in the C); daynight.conf NIGHT_STYLE=0 / LOWLIGHT_FPS=0 turn them off here
if [ "$(dnc NIGHT_STYLE)" = 0 ]; then export RTSP_NIGHTSTYLE=0; fi
if [ "$(dnc LOWLIGHT_FPS)" = 0 ]; then export RTSP_LOWLIGHT_FPS=0; fi
# ... at 10 fps unless daynight.conf LOWLIGHT_FPS_VALUE says 15 or 20 (tc100_rtsp scales the exposure limit with it; [tz-lowlight])
case "$(dnc LOWLIGHT_FPS_VALUE)" in 15|20) export RTSP_LOWLIGHT_FPS_VALUE=$(dnc LOWLIGHT_FPS_VALUE) ;; esac
# boot.conf: RTSP_SUBSTREAM (640x360 second stream on /video1, /ch1, /sub; 0 = off) and RTSP_AUDIO (G.711 track).
# The recording (REC_*), the sound level (sound_detection.conf) and the motion zones are read by tc100_rtsp itself.
bc() { sed -n "s/^$1=\"\{0,1\}\([^\"]*\)\"\{0,1\}\$/\1/p" /mnt/config/boot.conf 2>/dev/null | tail -n 1; }
SUB=$(bc RTSP_SUBSTREAM); case "$SUB" in 0|no|off|false) SUB=0 ;; *) SUB=1 ;; esac
AUD=${RTSP_AUDIO:-$(bc RTSP_AUDIO)}; case "$AUD" in 0|no|off|false) AUD=0 ;; *) AUD=1 ;; esac
NR3D_CFG=$(bc NR3D); case "${NR3D_CFG:-1}" in auto) export RTSP_NR3D_AUTO=1 ;; esac   # absent = 1 (always on)
# recordings: /mnt/DCIM (the card; in flash mode a link to /mnt/sd/DCIM), what the Recordings page lists
REC_DIR=/mnt/DCIM
# microphone gain (Audio page, 0-15, passed as it is) -> codec "LineIn Capture Volume" (0-15)
V=$(LD_LIBRARY_PATH=/mnt/lib /mnt/bin/rwconf $CONF r " " volume 2>/dev/null)
case "$V" in ''|*[!0-9]*) ;; *) amixer -D hw:0 cset name="LineIn Capture Volume" "$V" >/dev/null 2>&1 ;; esac
stop_rtsp
w=0; while netstat -tan 2>/dev/null | grep -q ":$PORT .*LISTEN" && [ $w -lt 8 ]; do sleep 1; w=$((w+1)); done
# time zone for the clock overlay (first non-comment line of config/timezone.conf, POSIX TZ string)
TZV=$(grep -v '^#' /mnt/config/timezone.conf 2>/dev/null | grep -v '^$' | head -n 1); [ -n "$TZV" ] && export TZ="$TZV"
RTSP_LOG=/tmp/logs/tc100_rtsp.log; mkdir -p /tmp/logs
[ -f /mnt/config/rtsp.debug ] && RTSP_LOG=/dev/console
# the log in /tmp is capped by the server itself (RTSP_LOGFILE: above RTSP_LOGMAX, default 128 KB, it is renamed to .1 and
# reopened): the file is emptied once here and opened for appending
if [ "$RTSP_LOG" != /dev/console ]; then
  export RTSP_LOGFILE="$RTSP_LOG"
  [ -z "$RTSP_LOGMAX" ] && export RTSP_LOGMAX=131072
  : > "$RTSP_LOG"
fi
# boot.conf NET_LAN_ONLY: the server closes connections from outside the allowed networks itself (no packet filter)
TC100_NET_ALLOW="$(sh -c '. /mnt/scripts/common_functions.sh; netacl_allow_list' 2>/dev/null)"; export TC100_NET_ALLOW
# RTSP_PACING_US is gone (removed 2026-11-24, audit; tc100_rtsp ignores it in rtsp.env): at HZ=100 without high
# resolution timers the pacing slept at least 10 ms in the main loop after each UDP packet (rc27 tester, R2).
# on by default since 2026-11-05 (owner), the default of tc100_rtsp itself since AU-09 (nothing to export here), each
# turned off by "=0" in /mnt/config/rtsp.env (read below): RTSP_ALSA_DIRECT (the microphone read by tc100_rtsp, no
# arecord), RTSP_AUDIO_HPF / _AGC / _DUCK (high-pass, gate and level, muted while the speaker plays), RTSP_ABR (the
# automatic bit rate), RTSP_MD_ENC (the motion from the encoder frame sizes), RTSP_REC_AAC (AAC sound in the SD recordings)
# RTSP_AUDIO_AEC (single key: /mnt/config/rtsp.env; off by default until measured on the camera, test-queue AEC-01): 1 = two-way
# audio is played by tc100_rtsp itself and the echo of the speaker is removed from the microphone (aec.c). Companions, also
# in rtsp.env: RTSP_AUDIO_AEC_RATIO (speaker clock / microphone clock, "625/624" or ppm), RTSP_AUDIO_AEC_DELAY (ms),
# RTSP_AUDIO_AEC_TAPS (32-512). 0 = aplay and the microphone mute, as before.
export RTSP_AUDIO_AEC="${RTSP_AUDIO_AEC:-0}"
# RTSP_SENDER_THREAD (R16 / H1, single key: /mnt/config/rtsp.env): 1 = a thread of tc100_rtsp sends encoded frames
# to the RTSP clients, separating socket sends from capture. It stays opt-in until the four-client and mixed TCP/UDP
# camera qualification passes; set to 1 in rtsp.env to try it, or 0 to force inline send.
# RTSP_HW_TS (default 1, 0 = legacy post-processing clock_gettime): use the V4L2 monotonic IRQ timestamp right after
# VIDIOC_DQBUF for RTP 90 kHz timestamps; also reports rtp_jit_us / rtp_jit_max_us in /var/run/tc100_rtsp.stat.
# RTSP_DSCP (default 0x88 = AF41 / WMM AC_VI video queue, 0 = off): IP_TOS DSCP marking on RTSP TCP and RTP UDP sockets.
# RTSP_PACE_US (default 0 = off, 1..2000 us): optional UDP FU-A micro-pacing inside the sender thread; requires
# RTSP_SENDER_THREAD=1 and self-disables at startup if the kernel lacks high-resolution timers (probe > 2000 us).
# Read once when tc100_rtsp starts: restart the RTSP server after changing it.
export RTSP_SENDER_THREAD="${RTSP_SENDER_THREAD:-0}"
# RTSP_TALK_NAT (single key: /mnt/config/rtsp.env, read by tc100_rtsp itself, default 0): UDP backchannel (two-way audio)
# RTP is accepted only from the port the client gave in SETUP. 1 = any port of the same client address (a client behind
# a NAT that rewrites the source port). Read once at start: restart the RTSP server after changing it.
# RTSP_PERIP (single key: /mnt/config/rtsp.env, read by tc100_rtsp itself, default 3, clamped 1..4): concurrent RTSP connections
# from one client address (127/8 exempt). A new one over the limit replaces that address's unauthenticated connection, else
# is refused. Lower it (2) against a flooding host; raise it (4) for many players behind one address (NAT).
# RTSP_NIGHTCEIL_LOG (single key: /mnt/config/rtsp.env, read by tc100_rtsp itself, default on, 0 = off): nightceil.csv next
# to stability.csv (NIGHT-CEIL measurement: gain, NR, encoder budget and bit rate at each day / night change and every 10 min).
# RTSP_NIGHT_VBR_QP_ADD (0-6, default 0 = off) and RTSP_NIGHT_KBPS (kbit/s, default 900 since 3.0.2-rc8, 0 = off) (single
# keys: /mnt/config/rtsp.env, read by tc100_rtsp): at night the main stream's VBR quality QP + N and / or a bit rate ceiling
# (the lower of it and ABR's rate); by day as set.
# RTSP_QP_SKIP (1 = night only default, 0 = off, 2 = day+night; /mnt/config/rtsp.env, read once at start):
# enables the free HEVC encoder per-CTB (32x32, 8-byte stride) map for static regions. Companion keys:
# RTSP_QP_SKIP_DELTA (0 = forced skip 0x80 default, 1..15 = relative +QP), RTSP_QP_SKIP_THR (4..60, default 12).
# RTSP_CAPTURE_STALL_S (single key: /mnt/config/rtsp.env, read by tc100_rtsp itself, default 30, 0 = off): seconds without a
# captured frame (or 100 VIDIOC_DQBUF errors in a row) after which the server exits with status 3 and the service watchdog
# starts it again with the same arguments. Read once at start.
( cd /tmp && {
  set -a; [ -f /mnt/config/rtsp.env ] && . /mnt/config/rtsp.env; set +a
  _rtsp_env_global_modes="${RTSP_VBR:-}${RTSP_SMART:-}"
  if [ -n "$_rtsp_env_global_modes" ]; then
    echo "RTSP_VBR / RTSP_SMART in rtsp.env are ignored; set rtspserver.conf [0] vbr / smart instead." >>"$RTSP_LOG"
  fi
  # Keep the canonical global encoder settings authoritative after loading advanced RTSP overrides.
  export RTSP_VBR="$RTSP_VBR_CONFIG" RTSP_SMART="$RTSP_SMART_CONFIG"
}
  exec /tmp/tc100_rtsp -c "$CODEC" -p "$PORT" -b "$KBPS" \
    -u "${RTSP_USER:-root}" -w "$PWD_FILE" -a "$AUD" -s "$SUB" -C "$SUBCODEC" -B "$SUBKBPS" -R "$REC_DIR" \
    -S /var/run/sound_level $ENCOPT >>"$RTSP_LOG" 2>&1 ) &
# the subshell exec's tc100_rtsp: $! is the server's pid (no sleep and pidof needed to find it); pidof stays as a fallback
RPID=$!
[ -d /proc/$RPID ] || { sleep 1; RPID=$(pidof tc100_rtsp 2>/dev/null); RPID=${RPID%% *}; }
[ -n "$RPID" ] && echo -900 > /proc/$RPID/oom_score_adj 2>/dev/null
FLIP=$(LD_LIBRARY_PATH=/mnt/lib /mnt/bin/rwconf $CONF r " " imageflip 2>/dev/null)
/mnt/bin/setconf -k f -v ${FLIP:-0} 2>/dev/null || true
( sleep 3; /mnt/bin/setconf -k f -v ${FLIP:-0} 2>/dev/null ) &
# the vendor scripts (health, MQTT bridge, capability check) use this pid file as "RTSP server is up"
echo "$RPID" > /var/run/v4l2rtspserver.pid
exit 0
