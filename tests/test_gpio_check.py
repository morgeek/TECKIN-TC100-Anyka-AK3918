#!/usr/bin/env python3
"""v3/install/gpio-check.sh (issue #18, TS100): which GPIOs a camera of the TC100 family really uses.

The script reads the GPIO and pin-share registers from /dev/mem (here a sparse file standing for the physical address
space from 0x08000000), watches the level registers for the reset button, and steps through the outputs of the TC100
map with the controls the firmware already uses (LED class files, setconf, speaker-play.sh: stand-ins here). It must
never write /dev/mem or the flash, never request a GPIO, and must put every output back as it was.
"""
import os
import re
import struct
import subprocess
import tempfile
import shutil
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'v3/install/gpio-check.sh'
MEMOFF = 0x08000000
GPIO_DIR, GPIO_DAT, SHARE = 0x20170000, 0x20170018, 0x08000074


def bits(*pins):
    v = 0
    for p in pins:
        v |= 1 << (p % 32)
    return v


@unittest.skipIf(os.name == 'nt', 'sparse /dev/mem stand-in and POSIX sh')
class GpioCheck(unittest.TestCase):
    def setUp(self):
        self.t = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.t, True)
        self.mem = self.t / 'mem'
        with open(self.mem, 'wb') as f:
            f.truncate(GPIO_DAT + 12 - MEMOFF)     # sparse: only the written words take space
        # TC100-like state: outputs 14 15 19 (bank 0), 47 (bank 1), 80 81 (bank 2); button 10 high at rest
        self.put(GPIO_DIR, bits(14, 15, 19))
        self.put(GPIO_DIR + 4, bits(47))
        self.put(GPIO_DIR + 8, bits(80, 81))
        self.put(GPIO_DAT, bits(10, 15))
        self.put(GPIO_DAT + 4, 0)
        self.put(GPIO_DAT + 8, bits(80))
        self.put(SHARE, 0x40000310)
        self.sys = self.t / 'sys'
        for name, b in (('blue', 1), ('red', 0), ('ir', 0)):
            d = self.sys / 'class/leds' / name
            d.mkdir(parents=True)
            (d / 'brightness').write_text(f'{b}\n')
            (d / 'trigger').write_text('[none] timer heartbeat\n')
        self.out = self.t / 'report.txt'
        self.log = self.t / 'calls.log'
        self.ircut = self.t / 'ircut'
        self.ircut.write_text('0\n')
        self.stub('setconf', f'echo "setconf $*" >> {self.log}')
        self.stub('play', f'echo "play $*" >> {self.log}')
        self.clip = self.t / 'tone.pcm'
        self.clip.write_bytes(b'\0' * 16)

    def stub(self, name, body):
        p = self.t / name
        p.write_text('#!/bin/sh\n' + body + '\n')
        p.chmod(0o755)

    def put(self, addr, value):
        with open(self.mem, 'r+b') as f:
            f.seek(addr - MEMOFF)
            f.write(struct.pack('<I', value))

    def run_mode(self, mode, **env):
        e = dict(os.environ, GPIO_CHECK_MEM=str(self.mem), GPIO_CHECK_MEMOFF=str(MEMOFF),
                 GPIO_CHECK_SYS=str(self.sys), GPIO_CHECK_OUT=str(self.out), GPIO_CHECK_PAUSE='0',
                 GPIO_CHECK_SETCONF=str(self.t / 'setconf'), GPIO_CHECK_PLAY=str(self.t / 'play'),
                 GPIO_CHECK_IRCUT_STATE=str(self.ircut), GPIO_CHECK_CLIP=str(self.clip), **env)
        return subprocess.run(['sh', str(SCRIPT), mode], env=e, capture_output=True, text=True, timeout=120,
                              stdin=subprocess.DEVNULL)

    def test_read_decodes_the_registers_and_names_the_tc100_pins(self):
        r = self.run_mode('read')
        self.assertEqual(r.returncode, 0, r.stderr)
        o = r.stdout
        self.assertIn('40000310', o)
        self.assertIn('pin 10 (522): in level 1  - reset button', o)
        self.assertIn('pin 15 (527): out level 1  - blue LED', o)
        self.assertIn('pin 14 (526): out level 0  - speaker amplifier', o)
        self.assertIn('pin 47 (559): out level 0  - red LED', o)
        self.assertIn('pin 49 (561): in level 0  - sensor reset', o)
        self.assertIn('pin 80 (592): out level 1  - IR-cut day', o)
        self.assertIn('pin 81 (593): out level 0  - IR-cut night', o)
        self.assertIn('blue: brightness 1 trigger none', o)
        self.assertIn('IR-cut state file: 0', o)
        self.assertNotIn('pin 3 (', o, 'an input outside the TC100 map is not listed')
        self.assertEqual(self.out.read_text(encoding="utf-8"), o, 'the report file holds what the console showed')
        self.assertEqual(self.log.exists(), False, 'read mode drives nothing')

    def test_read_uses_devmem_when_configured(self):
        self.stub('fake_devmem', '''case "$1" in
            134217844|0x08000074) echo 0x4200031C ;;
            538378240|0x20170000) echo 0x0008E800 ;;
            538378264|0x20170018) echo 0xE0004C31 ;;
            *) echo 0x00000000 ;;
        esac''')
        r = self.run_mode('read', GPIO_CHECK_DEVMEM=str(self.t / 'fake_devmem'))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('4200031c', r.stdout)
        self.assertIn('pin 10 (522): in level 1  - reset button', r.stdout)
        self.assertIn('pin 14 (526): out level 1  - speaker amplifier', r.stdout)
        self.assertIn('pin 15 (527): out level 0  - blue LED', r.stdout)
        self.assertIn('pin 19 (531): out level 0  - IR LEDs', r.stdout)

    def test_button_finds_the_pin_that_moves(self):
        # each nap flips pin 5 of bank 0: a TS100 button on another pin than the TC100's 10
        flip = self.t / 'flip.py'
        flip.write_text(
            'import struct,sys\n'
            f'p={str(self.mem)!r}; a={GPIO_DAT - MEMOFF}\n'
            'f=open(p,"r+b"); f.seek(a); v=struct.unpack("<I",f.read(4))[0]; f.seek(a)\n'
            'f.write(struct.pack("<I", v ^ (1 << 5)))\n')
        r = self.run_mode('button', GPIO_CHECK_SECONDS='1', GPIO_CHECK_NAP=f'python3 {flip}')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('pin 5 (517): 10 changes, level at start 0', r.stdout)
        self.assertNotIn('pin 10 (522):', r.stdout.split('== Reset button')[1].split('(TC100')[0])

    def test_button_with_no_press_says_so(self):
        r = self.run_mode('button', GPIO_CHECK_SECONDS='1', GPIO_CHECK_NAP='true')
        self.assertIn('no pin changed', r.stdout)

    def test_outputs_use_the_firmware_controls_and_restore_everything(self):
        r = self.run_mode('outputs')
        self.assertEqual(r.returncode, 0, r.stderr)
        for name, b in (('blue', '1'), ('red', '0'), ('ir', '0')):
            self.assertEqual((self.sys / 'class/leds' / name / 'brightness').read_text(encoding="utf-8").strip(), b, name)
        calls = self.log.read_text(encoding="utf-8").splitlines()
        # IR-cut night -> day -> back to the state file's night, then the speaker
        self.assertEqual(calls[:3], ['setconf -k e -v 0', 'setconf -k e -v 1', 'setconf -k e -v 0'])
        self.assertEqual(calls[3], f'play {self.clip} 80')
        self.assertIn('restored to night', r.stdout)

    def test_outputs_skip_what_is_missing(self):
        shutil.rmtree(self.sys / 'class/leds/ir')
        (self.t / 'setconf').unlink()
        r = self.run_mode('outputs')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('no /sys/class/leds/ir (skipped)', r.stdout)
        self.assertIn('IR-cut filter: no ', r.stdout)

    def test_unknown_mode(self):
        r = self.run_mode('flash')
        self.assertEqual(r.returncode, 2)


class Safety(unittest.TestCase):
    def code(self):
        s = SCRIPT.read_text(encoding='utf-8')
        return '\n'.join(l for l in s.splitlines() if not l.lstrip().startswith('#'))

    def test_never_writes_memory_flash_or_gpio_requests(self):
        c = self.code()
        for bad in ('of=', 'flashw', 'flashcp', 'flash_erase', '/dev/mtd', 'mtd_debug',
                    '/sys/class/gpio/export', 'gpio/unexport', '/direction', 'envtool', 'fw_setenv'):
            self.assertNotIn(bad, c)
        self.assertIn('dd if="$MEM"', c)
        # devmem is allowed only in 2-argument read-only form ("$DEVMEM" "$1" 32), never with a 3rd write value
        self.assertEqual(re.findall(r'"\$DEVMEM"\s+[^\]\n|;)]+', c), ['"$DEVMEM" "$1" 32 2>/dev/null '])

    def test_only_writes_the_report_and_the_led_files(self):
        # arithmetic shifts ($(( x >> i ))) and the "->" of the step messages are not redirections
        c = re.sub(r'\$\(\((?:[^()]|\((?:[^()]|\([^()]*\))*\))*\)\)', '', self.code()).replace('->', '')
        targets = set(re.findall(r'(?<![<>&0-9])>>?\s*("?[^\s;)|]+"?)', c))
        self.assertEqual(targets - {'"$OUT"', '"$f"', '/dev/null', '&2'}, set(), targets)
        # "$f" is only ever an LED brightness file
        self.assertEqual(re.findall(r'\bf=([^\s;]+)', self.code()), ['$SYS/class/leds/$1/brightness'])

    def test_only_setconf_key_e(self):
        self.assertEqual(sorted(set(re.findall(r'"\$SETCONF" -k (\w)', self.code()))), ['e'])

    def test_shipped_with_the_install_scripts(self):
        self.assertIn('cp -r v3/install "$T/v3/"', (ROOT / 'v3/build-stack.sh').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
