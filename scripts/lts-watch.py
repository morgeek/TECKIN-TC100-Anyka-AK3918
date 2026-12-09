#!/usr/bin/env python3
"""lts-watch.py  the version check of .github/workflows/lts-watch.yml (monthly, read-only).

For every pin of .github/ci-pins.sh that the 3.5.0 stack uses, finds the latest release of the SAME series upstream
(`git ls-remote --tags`, no download) and decides whether an issue is needed:

  Linux 6.18.y  LINUX618_TAG        the kernel of the images when .github/kernel-series says 6.18 (else "way back")
  Linux 6.6.y   LINUX_TAG           the kernel of the images when kernel-series says 6.6, else the way back (still built)
  Buildroot     BUILDROOT_TAG       2025.02.x
  Mbed TLS 4.1  MBEDTLS4_VERSION    4.1.x, the image
  Mbed TLS 3.6  MBEDTLS_VERSION     3.6.x, host tests only (excluded from the SBOM)

Usage: lts-watch.py [--root DIR] [--out DIR] [--cve-file FILE] [--fake-tags DIR]
Writes OUT/body.md (the issue text) and prints `alert=0|1` (for $GITHUB_OUTPUT). Never writes to the repository and
always exits 0 (a network problem leaves "unknown" in the table and raises no alert for that pin).
--fake-tags DIR: for tests, reads DIR/<key>.txt (one tag per line, as `git ls-remote` would give) instead of the network.
"""
import argparse
import os
import re
import subprocess
import sys

KERNEL_LAG_ALERT = 5      # patch releases behind that raise an alert

# key, label, pin variable, repository, ref glob, tag regex (group 1 = version), tag prefix of the pin, EOL, note
COMPONENTS = [
    ('linux618', 'Linux 6.18 LTS', 'LINUX618_TAG', 'https://github.com/gregkh/linux.git', 'refs/tags/v6.18.*',
     r'^v(6\.18\.[0-9]+)$', 'v', 'Dec 2028 (check kernel.org/category/releases)', 'kernel'),
    ('linux66', 'Linux 6.6 LTS', 'LINUX_TAG', 'https://github.com/gregkh/linux.git', 'refs/tags/v6.6.*',
     r'^v(6\.6\.[0-9]+)$', 'v', 'Dec 2027', 'kernel'),
    ('buildroot', 'Buildroot 2025.02 LTS', 'BUILDROOT_TAG', 'https://gitlab.com/buildroot.org/buildroot.git',
     'refs/tags/2025.02.*', r'^(2025\.02\.[0-9]+)$', '', '2028.02 release', 'any'),
    ('mbedtls4', 'Mbed TLS 4.1 LTS (the image)', 'MBEDTLS4_VERSION', 'https://github.com/Mbed-TLS/mbedtls.git',
     'refs/tags/mbedtls-4.1.*', r'^mbedtls-(4\.1\.[0-9]+)$', '', 'Mar 2029', 'any'),
    ('mbedtls36', 'Mbed TLS 3.6 LTS (host tests only)', 'MBEDTLS_VERSION', 'https://github.com/Mbed-TLS/mbedtls.git',
     'refs/tags/mbedtls-3.6.*', r'^mbedtls-(3\.6\.[0-9]+)$', '', 'Mar 2027', 'any'),
]


def read(path):
    with open(path, encoding='utf-8', errors='replace', newline='') as f:
        return f.read()


def parse_pins(path):
    """KEY=value lines of ci-pins.sh (no shell is run); $NAME references to earlier keys are expanded"""
    pins = {}
    for line in read(path).splitlines():
        m = re.match(r'^([A-Z][A-Z0-9_]*)=(.*)$', line)
        if not m:
            continue
        v = m.group(2).strip().strip('"').strip("'")
        v = re.sub(r'\$\{?([A-Z][A-Z0-9_]*)\}?', lambda k: pins.get(k.group(1), ''), v)
        pins[m.group(1)] = v
    return pins


def kernel_series(root):
    try:
        s = read(os.path.join(root, '.github', 'kernel-series')).splitlines()[0].strip()
    except (OSError, IndexError):
        s = '6.6'
    return s if s in ('6.18', '6.6') else '6.6'


def vkey(v):
    return [int(x) for x in re.findall(r'[0-9]+', v)]


def latest(tags, regex):
    """the highest version among the tags that match regex (group 1), or '' when none"""
    best = ''
    for t in tags:
        m = re.match(regex, t)
        if m and (not best or vkey(m.group(1)) > vkey(best)):
            best = m.group(1)
    return best


def ls_remote(url, ref):
    try:
        out = subprocess.run(['git', 'ls-remote', '--tags', '--refs', url, ref], capture_output=True, text=True,
                             timeout=120, check=False).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    return [l.split('/')[-1].strip() for l in out.splitlines() if '/' in l]


def fetch_tags(comp, fake_dir):
    if fake_dir:
        try:
            return [l.strip() for l in read(os.path.join(fake_dir, comp[0] + '.txt')).splitlines() if l.strip()]
        except OSError:
            return []
    return ls_remote(comp[3], comp[4])


def lag(cur, lat):
    """patch releases behind (same series), 0 when unknown"""
    try:
        return max(0, vkey(lat)[-1] - vkey(cur)[-1])
    except IndexError:
        return 0


def check(root, fake_dir=None, cve_text=''):
    """returns (alert, rows, reasons); rows = (label, pin, latest, eol)"""
    pins = parse_pins(os.path.join(root, '.github', 'ci-pins.sh'))
    ser = kernel_series(root)
    rows, reasons = [], []
    for comp in COMPONENTS:
        key, label, var, _url, _ref, regex, pre, eol, kind = comp
        pin_raw = pins.get(var, '')
        if not pin_raw:
            continue
        pin = pin_raw[1:] if pre and pin_raw.startswith(pre) else pin_raw
        lat = latest(fetch_tags(comp, fake_dir), regex)
        if kind == 'kernel':
            role = 'images' if (key == 'linux618') == (ser == '6.18') else 'way back'
            label = '%s (%s)' % (label, role)
        rows.append((label, pin_raw, (pre + lat) if lat else '', eol))
        if not lat:
            continue
        if kind == 'kernel':
            n = lag(pin, lat)
            if n >= KERNEL_LAG_ALERT:
                reasons.append('**%s behind by %d releases:** `%s` -> `%s`' % (label, n, pin_raw, pre + lat))
        elif lat != pin:
            extra = {'mbedtls4': ' (bump ci-pins.sh and package/mbedtls4 together; TLS/crypto: prioritize review)'}
            reasons.append('**%s update available:** `%s` -> `%s`%s' % (label, pin_raw, lat, extra.get(key, '')))
    if re.search(r'[1-9][0-9]* Buildroot CVE', cve_text):
        reasons.append('**Buildroot CVE(s) reported:** see summary below')
    return bool(reasons), rows, reasons, ser


def body(rows, reasons, ser, cve_text):
    t = ['Automated monthly LTS & CVE check (see `docs/linux-port/lts-maintenance.md` and `.github/ci-pins.sh`).', '',
         'Kernel series of the images (`.github/kernel-series`): `%s`.' % ser, '',
         '| Component | Pinned (`.github/ci-pins.sh`) | Latest upstream (same series) | EOL |', '|---|---|---|---|']
    for label, pin, lat, eol in rows:
        t.append('| %s | `%s` | `%s` | %s |' % (label, pin, lat or 'unknown', eol))
    t += ['', '### Action items']
    t += ['- ' + r for r in reasons] or ['None - all pins are within policy thresholds.']
    t += ['', '### `cve-report.sh` summary', '```', cve_text.strip() or 'no output', '```', '',
          '_Maintenance cadence: quarterly pin bump on `DEV` (or within 48 h for critical TLS/network CVEs). The 3.5.0 '
          'stack is Linux 6.18 (6.6 as the way back), Mbed TLS 4.1 and Buildroot 2025.02._', '']
    return '\n'.join(t)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default=os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
    ap.add_argument('--out', default='.')
    ap.add_argument('--cve-file', default='')
    ap.add_argument('--fake-tags', default='')
    a = ap.parse_args(argv)
    cve_text = ''
    if a.cve_file:
        try:
            cve_text = read(a.cve_file)
        except OSError:
            pass
    alert, rows, reasons, ser = check(a.root, a.fake_tags or None, cve_text)
    os.makedirs(a.out, exist_ok=True)
    with open(os.path.join(a.out, 'body.md'), 'w', encoding='utf-8', newline='\n') as f:
        f.write(body(rows, reasons, ser, cve_text))
    print('alert=%d' % (1 if alert else 0))
    return 0


if __name__ == '__main__':
    sys.exit(main())
