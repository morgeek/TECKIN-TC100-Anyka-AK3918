import glob, os, re, subprocess, sys, tempfile, unittest
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPT = os.path.join(ROOT, 'scripts', 'flash_budget.py')
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
sys.dont_write_bytecode = True   # no __pycache__ in scripts/ (copied to the camera; test_flash_image reads it)
import flash_budget  # noqa: E402
sys.dont_write_bytecode = False


def run(*args):
    return subprocess.run([sys.executable, '-I', SCRIPT, *args], capture_output=True, text=True)


def text(p):
    with open(os.path.join(ROOT, p), encoding='utf-8') as f:
        return f.read()


class FlashBudget(unittest.TestCase):
    def mk(self, d, name, size):
        p = os.path.join(d, name)
        with open(p, 'wb') as f:
            f.truncate(size)
        return p

    def test_layout_covers_flash(self):
        r = run()
        self.assertEqual(r.returncode, 0)
        self.assertIn('protected', r.stdout)

    def test_fit_and_overflow(self):
        with tempfile.TemporaryDirectory() as d:
            ok = self.mk(d, 'k', 0x200000 - 64)       # exactly fits with the uImage header
            big = self.mk(d, 'k2', 0x200000 - 63)     # one byte too much
            self.assertEqual(run('--kernel', ok).returncode, 0)
            r = run('--kernel', big)
            self.assertEqual(r.returncode, 1)
            self.assertIn('DOES NOT FIT', r.stdout)

    def test_stack_region(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(run('--stack', self.mk(d, 's', 0x393000)).returncode, 0)
            self.assertEqual(run('--stack', self.mk(d, 's2', 0x393001)).returncode, 1)

    def test_f7_layout_groundwork(self):
        """Proposed F7 layout: mtd0..mtd4 unchanged, symmetric stack_a/stack_b, 28 KiB vendor, 64 KiB cfga/cfgb"""
        self.assertTrue(flash_budget.layout_ok(flash_budget.REGIONS_F7))
        self.assertEqual(flash_budget.REGIONS_F7[:5], flash_budget.REGIONS[:5])
        r = {n: (o, s) for n, o, s, _ in flash_budget.REGIONS_F7}
        self.assertEqual(r['stack_a'][1], r['stack_b'][1])
        self.assertEqual(r['stack_a'], (0x43b000, 0x1cf000))
        self.assertEqual(r['cfga'][1], 0x10000)
        self.assertEqual(r['cfgb'][1], 0x10000)
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(run('--layout', 'f7', '--stack', self.mk(d, 's', 0x1cf000)).returncode, 0)
            self.assertEqual(run('--layout', 'f7', '--stack', self.mk(d, 's2', 0x1cf001)).returncode, 1)

    def test_f6_layout(self):
        """F6: stack 0x43b000 + 0x393000, vendor 0x7ce000 + 128 KiB; stack + vendor cover 0x43b000-0x7ee000 as before
        (isp-from-stock.sh and restore-stock.sh rely on it); U-Boot's two regions (kernel, initrd) unchanged"""
        r = {n: (o, s) for n, o, s, _ in flash_budget.REGIONS}
        self.assertEqual(r['stack'], (0x43b000, 0x393000))
        self.assertEqual(r['vendor'], (0x7ce000, 0x20000))
        self.assertEqual(r['stack'][0] + r['stack'][1] + r['vendor'][1], 0x7ee000)
        self.assertEqual(r['kernel'], (0x39000, 0x200000))
        self.assertEqual(r['initrd'], (0x23b000, 0x200000))
        hook = text('v3/install/stock-hook.sh')
        self.assertIn('sf read 0x82000000 0x39000 0x200000', hook)
        self.assertIn('sf read 0x81000000 0x23b000 0x1ec000', hook)

    def test_regions_are_the_device_tree_partitions(self):
        """audit D6: the model is the 3.0 layout of the device tree, not the stock A/B/C split"""
        patch = text(glob.glob(os.path.join(ROOT, 'patches/kernel-6.18/series/0010-spi-*.patch'))[0])
        dt = re.findall(r'label = "([a-z]+)";.*?\n\+\s*reg = <0x([0-9a-f]+) 0x([0-9a-f]+)>;(\n\+\s*read-only;)?', patch)
        self.assertEqual([(n, int(o, 16), int(s, 16), not ro) for n, o, s, ro in dt], flash_budget.REGIONS)

    def test_build_limits_match(self):
        """the size limits of the build scripts are the partitions (and one INITRD_SIZE everywhere, audit D6)"""
        size = {n: s for n, _, s, _ in flash_budget.REGIONS}
        # F6 migration release: the stack image must still fit the old partition (0x2b3000), the new one is larger
        self.assertIn('f6) _layout_max=%d' % 0x2b3000, text('v3/build-stack.sh'))
        self.assertIn('f7) _layout_max=%d' % 0x1cf000, text('v3/build-stack.sh'))
        self.assertLessEqual(0x2b3000, size['stack'])
        self.assertIn('KERNEL_MAX=%d' % size['kernel'], text('v3/build-release.sh'))
        # the install's own check (item CI-PIN) reads the size of the running kernel's vendor partition
        self.assertIn('VENDOR_MAX=$(part_size vendor)', text('v3/install/install66.sh'))
        m = re.search(r'INITRD_SIZE=\$\{INITRD_SIZE:-(\d+)\}', text('v3/build-rootfs66.sh'))
        initrd = int(m.group(1))
        self.assertLessEqual(initrd, size['initrd'])
        # the fixed size that U-Boot loads is written in these places; they must all agree
        self.assertIn('INITRD_SIZE=%d' % initrd, text('v3/build-release.sh'))
        self.assertIn('INITRD_SIZE=%d' % initrd, text('v3/install/stock-hook.sh'))
        self.assertIn('-eq %d ]' % initrd, text('v3/install/imgcheck.sh'))	# shared by update66.sh and install66.sh
        for p in ('v3', 'scripts', 'controlscripts'):
            for f in glob.glob(os.path.join(ROOT, p, '**', '*'), recursive=True):
                if os.path.isfile(f) and not f.endswith(('.gz', '.pyc')):
                    with open(f, encoding='utf-8', errors='replace') as fh:
                        for n in re.findall(r'\b20\d{5}\b', fh.read()):
                            if n.startswith('201') and abs(int(n) - initrd) < 50000:
                                self.assertEqual(int(n), initrd, f)


if __name__ == '__main__':
    unittest.main()
