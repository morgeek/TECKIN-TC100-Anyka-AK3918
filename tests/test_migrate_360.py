"""3.6.0 Step 2 (docs/linux-port/plan-3.6.0.md): Lists A (8 fallback switches) and B (19 technical settings) are retired
from config/boot.conf.dist, their defaults are fixed in code, and scripts/migrate-360-unused-keys.sh comments them out
(along with leftover 2.x keys) once per camera into config/migrations.log."""
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts/migrate-360-unused-keys.sh'

LIST_A = (
    'HOUSEKEEPER', 'SUPERVISOR_IMPL', 'HTTPFRONT_NATIVE', 'HTTPS_TLS13',
    'PCM_ALSA_UTILS', 'WIFI_RESCUE_HOSTAPD', 'SD_FLASH_VENDOR', 'SD_FLASH_WIFI',
)
LIST_B = (
    'CHECK_TIMEOUT_SECONDS', 'WATCHDOG_LOG_MAX_BYTES', 'WATCHDOG_LOG_BACKUPS',
    'WATCHDOG_NO_REBOOT_BASE_DELAY_SECONDS', 'WATCHDOG_NO_REBOOT_BACKOFF_STEP_SECONDS',
    'WATCHDOG_NO_REBOOT_MAX_DELAY_SECONDS', 'ONVIF_HEALTHCHECK_TIMEOUT_SECONDS',
    'ONVIF_HEALTHCHECK_RETRIES', 'ONVIF_STARTUP_GRACE_SECONDS', 'ONVIF_RTSP_DEPENDENCY_MODE',
    'ONVIF_WATCHDOG_MODE', 'RTSP_HEALTHCHECK_TIMEOUT_SECONDS', 'CHIP_TEMP_SOURCE_PATH',
    'CHIP_TEMP_RAW_DIVISOR', 'HEALTH_SNAPSHOT_INTERVAL_SECONDS', 'LOG_CAP_KB',
    'MEMWATCH_DROP_HOUR', 'MEM_GUARD_DROP_CACHES', 'VM_TUNE',
)
LEGACY_2X = (
    'LOW_CPU_MAIN_FPS=15', 'LOW_CPU_SUB_FPS=10', 'MOTION_ARM_ENABLE=1',
    'MOTION_SCHEDULE_START=22', 'AUTOSTART_ALLOWLIST=foo', 'RTSP_DAYNIGHT_MODE=1',
    'OVERCLOCK_ENABLE=0', 'NTP_ONE_SHOT=1', 'WIFI_CLIENT=vendor', 'AK_PRINT_LEVEL=0', 'FETCH_CURL=0',
)


class BootConfPrune360(unittest.TestCase):
    def test_dist_has_none_of_the_27_retired_keys(self):
        dist = (ROOT / 'config/boot.conf.dist').read_text(encoding='utf-8')
        for k in LIST_A + LIST_B:
            self.assertNotRegex(dist, r'(?m)^%s=' % k, k)

    def test_script_lf_and_syntax(self):
        raw = SCRIPT.read_bytes()
        self.assertNotIn(b'\r', raw)
        self.assertTrue(raw.startswith(b'#!/bin/sh\n'))
        sh = shutil.which('busybox') and ['busybox', 'sh'] or [shutil.which('sh') or 'sh']
        r = subprocess.run(sh + ['-n', str(SCRIPT)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_wired_in_autorun_before_bootconf_read(self):
        a = (ROOT / 'v3/autorun-linux66.sh').read_text(encoding='utf-8')
        self.assertIn('sh /mnt/scripts/migrate-360-unused-keys.sh </dev/null', a)
        self.assertLess(a.index('migrate-rc32-unused-keys.sh'), a.index('migrate-360-unused-keys.sh'))
        self.assertLess(a.index('migrate-360-unused-keys.sh'), a.index('BC_$_k'))

    def test_comments_out_retired_and_legacy_keys_once(self):
        with tempfile.TemporaryDirectory() as d:
            cfg = Path(d)
            keep = ['WIFI_RESCUE=1', 'MEMWATCH=1', 'HTTPS=1', 'RTSP_SUBSTREAM=1', 'ONVIF_STREAM_POLICY=main-primary']
            lines = keep + [f'{k}=custom' for k in LIST_A + LIST_B] + list(LEGACY_2X)
            (cfg / 'boot.conf').write_text('\n'.join(lines) + '\n', encoding='utf-8')
            env = dict(os.environ, M360_CONF_DIR=str(cfg))
            r = subprocess.run(['sh', str(SCRIPT)], env=env, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertTrue((cfg / '.migrated-360-unused-keys').exists())
            out = (cfg / 'boot.conf').read_text(encoding='utf-8')
            for line in keep:
                self.assertIn('\n' + line + '\n', '\n' + out)
            for k in LIST_A + LIST_B:
                self.assertIn(f'#[3.6.0: unused] {k}=custom\n', out)
            for line in LEGACY_2X:
                self.assertIn(f'#[3.6.0: unused] {line}\n', out)
            log = (cfg / 'migrations.log').read_text(encoding='utf-8')
            self.assertEqual(len(log.splitlines()), len(LIST_A) + len(LIST_B) + len(LEGACY_2X))
            # Second run is a no-op (marker prevents re-running)
            r2 = subprocess.run(['sh', str(SCRIPT)], env=env, capture_output=True, text=True)
            self.assertEqual(r2.returncode, 0, r2.stderr)
            self.assertEqual((cfg / 'boot.conf').read_text(encoding='utf-8'), out)
            self.assertEqual((cfg / 'migrations.log').read_text(encoding='utf-8'), log)


if __name__ == '__main__':
    unittest.main()
