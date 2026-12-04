#!/bin/sh
# cfg-lock.sh: one lock per settings file (AU-18, CFGLOCK-1204). Sourced by common_functions.sh (rewrite_config), the
# wizard (set_conf) and the configuration editor; src/rwconf takes the same lock in C. Every read-modify-write of a
# /mnt/config file goes through it, so two writers at the same moment (the web page and MQTT) no longer lose a change.
#
#   cfg_lock FILE     wait up to CFG_LOCK_WAIT (5) seconds for /tmp/cfglock.<basename of FILE>; 0 = held, 1 = busy
#   cfg_unlock FILE   release it (only when this process holds it)
#   cfg_unlock_all    release every lock this shell holds (for an EXIT / TERM trap)
#
# The lock is an atomic mkdir; the holder writes its pid to <lock>/pid and the uptime in seconds to <lock>/ts. A lock is
# taken over when its pid is gone (a writer killed in the middle), when it is older than CFG_LOCK_MAX_S (20) seconds (a
# hung writer: a rewrite holds it for milliseconds, the sync runs after the release), or when it still has no pid at
# the end of the wait (a writer killed between the mkdir and the pid write). After the wait the write is refused, never
# done without the lock: the caller reports the error (a refused write is visible and can be retried, a lost one is
# silent), and the bounded wait plus the takeover rules mean nothing can hang on a lock. Never hold it across a long
# operation (a service restart): take it, rewrite, release. /tmp is a RAM disk: no lock survives a restart.

CFG_LOCK_DIR="${CFG_LOCK_DIR:-/tmp}"
_CFG_LOCKS_HELD=""

# pid of this process, also inside a subshell ($$ stays the parent's there): the read builtin runs in the shell itself
_cfg_lock_self()
{
  CFG_LOCK_PID=; read -r CFG_LOCK_PID _cl_r 2>/dev/null < /proc/self/stat
  case "$CFG_LOCK_PID" in ''|*[!0-9]*) CFG_LOCK_PID=$$ ;; esac
}

_cfg_lock_uptime()
{
  _cl_u=; read -r _cl_u _cl_r 2>/dev/null < "${CFG_LOCK_UPTIME:-/proc/uptime}"
  _cl_u=${_cl_u%.*}
  case "$_cl_u" in ''|*[!0-9]*) _cl_u=0 ;; esac
}

# 0 when the lock $1 may be taken over; $2 = 1 once the wait is over (a lock without pid counts as live until then)
_cfg_lock_stale()
{
  _cs_p=; read -r _cs_p 2>/dev/null < "$1/pid"
  case "$_cs_p" in ''|*[!0-9]*) [ "$2" = 1 ]; return ;; esac
  [ -d "/proc/$_cs_p" ] || return 0
  _cs_t=; read -r _cs_t 2>/dev/null < "$1/ts"
  case "$_cs_t" in ''|*[!0-9]*) return 1 ;; esac
  _cfg_lock_uptime
  [ $((_cl_u - _cs_t)) -gt "${CFG_LOCK_MAX_S:-20}" ]
}

cfg_lock()
{
  _cl_l="$CFG_LOCK_DIR/cfglock.${1##*/}"
  _cfg_lock_self
  _cl_w="${CFG_LOCK_WAIT:-5}"; case "$_cl_w" in ''|*[!0-9]*) _cl_w=5 ;; esac
  _cl_n=0; _cl_max=$((_cl_w * 5))		# steps of 0.2 s
  until mkdir "$_cl_l" 2>/dev/null; do
    [ -d "$CFG_LOCK_DIR" ] || return 1
    _cl_end=0; [ "$_cl_n" -ge "$_cl_max" ] && _cl_end=1
    if [ -d "$_cl_l" ] && _cfg_lock_stale "$_cl_l" "$_cl_end"; then
      # move it aside first (one rename wins) and check that it is still the lock judged stale
      _cl_sp=$_cs_p; _cl_s="$_cl_l.stale.$CFG_LOCK_PID"
      if mv "$_cl_l" "$_cl_s" 2>/dev/null; then
        _cs_p=; read -r _cs_p 2>/dev/null < "$_cl_s/pid"
        if [ "$_cs_p" = "$_cl_sp" ]; then
          echo "cfg_lock: stale lock of ${1##*/} taken over (pid ${_cl_sp:-none})" >&2
          rm -rf "$_cl_s"
        else
          mv "$_cl_s" "$_cl_l" 2>/dev/null || rm -rf "$_cl_s"	# a fresh lock: put it back
        fi
        continue
      fi
      # not moved (another writer took it first, or no right to): wait like for a live lock
    fi
    if [ "$_cl_end" = 1 ]; then
      echo "cfg_lock: ${1##*/} is being written by another process, nothing written" >&2
      return 1
    fi
    _cl_n=$((_cl_n + 1))
    sleep 0.2 2>/dev/null || sleep 1
  done
  _cfg_lock_uptime
  echo "$CFG_LOCK_PID" > "$_cl_l/pid"; echo "$_cl_u" > "$_cl_l/ts"
  _CFG_LOCKS_HELD="$_CFG_LOCKS_HELD $_cl_l"
  return 0
}

# release the lock directory $1 when this process holds it
_cfg_unlock_dir()
{
  _cu_p=; read -r _cu_p 2>/dev/null < "$1/pid"
  [ "$_cu_p" = "$CFG_LOCK_PID" ] && rm -rf "$1"
  _cu_keep=
  for _cu_d in $_CFG_LOCKS_HELD; do [ "$_cu_d" = "$1" ] || _cu_keep="$_cu_keep $_cu_d"; done
  _CFG_LOCKS_HELD=$_cu_keep
  return 0
}

cfg_unlock()
{
  _cfg_lock_self
  _cfg_unlock_dir "$CFG_LOCK_DIR/cfglock.${1##*/}"
}

cfg_unlock_all()
{
  _cfg_lock_self
  for _ca_d in $_CFG_LOCKS_HELD; do _cfg_unlock_dir "$_ca_d"; done
  return 0
}
