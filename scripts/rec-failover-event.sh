#!/bin/sh
# rec-failover-event.sh on|off: called by tc100_rtsp (rec.c, cfg.fo_hook) when the local recorder starts or stops recording
# because the recorder (Frigate / the NVR) no longer receives the stream (REC_WHEN=offline). Publishes the retained
# MQTT topics behind the Home Assistant entities "Recording failover" (<root>/rec_failover/state ON|OFF) and
# "Recording failover last change" (<root>/rec_failover/last, UTC ISO 8601). Does nothing when MQTT is off
# (mqtt-bridge.sh publish checks it). Returns at once: the publish runs in the background.
case "$1" in on) _s=ON ;; off) _s=OFF ;; *) exit 2 ;; esac
_b="${TC100_MQTT_BRIDGE:-/mnt/scripts/mqtt-bridge.sh}"
[ -f "$_b" ] || exit 0
{
  sh "$_b" publish rec_failover/state "$_s" 1
  sh "$_b" publish rec_failover/last "$(date -u +%Y-%m-%dT%H:%M:%S+00:00)" 1
} >/dev/null 2>&1 &
exit 0
