#!/usr/bin/env python3
"""Owner's tool: Ed25519 signing of the TC100 update packages (docs/linux-port/upgrade-3.2/sign.md).

  sign_update.py keygen PREFIX            make PREFIX.key (PRIVATE, keep it off the repository) and PREFIX.pub
  sign_update.py sign KEY PACKAGE.tar [-o OUT.tar] [--force]
                                          check SHA256SUMS against the files of a CI-built package, sign it, write
                                          PACKAGE.tar with SHA256SUMS.sig added (default: PACKAGE-signed.tar)
  sign_update.py verify PACKAGE.tar PUB_OR_DIR...
                                          what the camera will do: signature, then every file against SHA256SUMS
  sign_update.py release TAG [--key FILE_OR_DIR] [--repo OWNER/NAME] [--force]
                                          (scripts/sign-release.sh TAG) sign a GitHub release the CI published: download
                                          tc100-<version>-update-unsigned.tar and SHA256SUMS.txt with gh, check the sum,
                                          sign, verify with v3/install/update-keys/, upload it as tc100-<version>-update.tar
                                          and update SHA256SUMS.txt / MD5SUMS.txt of the release (R4c)

The signature tool is src/sigcheck (C, Monocypher), compiled here with the host C compiler (cc, gcc or clang).
The private key never leaves the machine that runs `keygen`; the CI signs nothing.
"""
import argparse
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src' / 'sigcheck'
NAMES = ('VERSION', 'stack.sqfs', 'c66.img', 'c66rd.gz', 'MD5SUMS')
SUMS, SIG = 'SHA256SUMS', 'SHA256SUMS.sig'
REPO = 'morgeek/TECKIN-TC100-Anyka-AK3918'
REPO_KEYS = ROOT / 'v3' / 'install' / 'update-keys'
KEY_DIRS = ('~/.tc100-keys', '~/tc100-keys')	# private keys: never in the repository (sign.md, step 1)


def build_tool(workdir):
    cc = shutil.which('cc') or shutil.which('gcc') or shutil.which('clang')
    if not cc:
        sys.exit('no C compiler (cc, gcc or clang) found: install one to build the signing tool')
    exe = Path(workdir) / ('tc100-sigcheck-host' + ('.exe' if os.name == 'nt' else ''))
    srcs = [str(SRC / n) for n in ('sigcheck.c', 'monocypher.c', 'monocypher-ed25519.c')]
    subprocess.run([cc, '-O2', '-std=gnu11', '-DSIGCHECK_HOST', '-o', str(exe)] + srcs, check=True)
    return str(exe)


def read_package(path):
    """{name: (TarInfo, bytes)} in archive order; plain files only, no path tricks."""
    out = {}
    try:
        with tarfile.open(path, 'r:') as t:
            for m in t.getmembers():
                if not m.isreg() or '/' in m.name or m.name in ('', '.', '..'):
                    sys.exit('%s: unexpected member %r (plain files only)' % (path, m.name))
                out[m.name] = (m, t.extractfile(m).read())
    except (tarfile.TarError, OSError) as e:
        sys.exit('%s: not a readable tar file (%s)' % (path, e))
    return out


def check_sums(pkg):
    """SHA256SUMS names exactly NAMES, each once, with the right sum; returns the problems."""
    if SUMS not in pkg:
        return ['%s is missing from the package' % SUMS]
    seen, bad = {}, []
    for line in pkg[SUMS][1].decode('ascii', 'replace').splitlines():
        if not line.strip():
            continue
        parts = line.split('  ', 1)
        if len(parts) != 2 or len(parts[0]) != 64:
            bad.append('malformed line %r' % line)
            continue
        seen[parts[1]] = seen.get(parts[1], 0) + 1
        if parts[1] not in NAMES or parts[1] not in pkg:
            bad.append('%s is not a file of the package' % parts[1])
        elif hashlib.sha256(pkg[parts[1]][1]).hexdigest() != parts[0].lower():
            bad.append('%s does not match its sum' % parts[1])
    for n in NAMES:
        if seen.get(n) != 1:
            bad.append('%s is not listed exactly once' % n)
    return bad


def cmd_keygen(a):
    with tempfile.TemporaryDirectory() as w:
        tool = build_tool(w)
        r = subprocess.run([tool, 'keygen', a.prefix], capture_output=True, text=True)
        if r.returncode:
            sys.exit(r.stderr.strip() or 'keygen failed')
    kid = r.stdout.strip()
    print('key id %s\n  private: %s.key  (KEEP IT PRIVATE: never in the repository, in a chat or in a cloud folder; make a backup)\n'
          '  public : %s.pub  (copy it to v3/install/update-keys/%s.pub and commit it)' % (kid, a.prefix, a.prefix, kid))


def write_signed(tool, key, pkg, out, pubs=None):
    """sign SHA256SUMS of pkg (no SHA256SUMS.sig in it) with key, check the signature against pubs (files or folders;
    default: the .pub next to the key, when there is one), write out; returns the signature line"""
    with tempfile.TemporaryDirectory() as w:
        sums = Path(w) / SUMS
        sums.write_bytes(pkg[SUMS][1])
        r = subprocess.run([tool, 'sign', key, str(sums)], capture_output=True, text=True)
        if r.returncode:
            sys.exit(r.stderr.strip() or 'signing failed')
        sig = r.stdout.encode('ascii')
        if pubs is None:
            pub = Path(key).with_suffix('.pub')
            pubs = [str(pub)] if pub.exists() else []
        if pubs:	# own check before the package leaves this machine
            (Path(w) / SIG).write_bytes(sig)
            v = subprocess.run([tool, 'verify', str(sums), str(Path(w) / SIG)] + pubs, capture_output=True, text=True)
            if v.returncode:
                sys.exit('the new signature does not verify against %s: %s' % (' '.join(pubs), v.stdout.strip()))
    # same members, same order, same times and modes as the CI package, then the signature (reproducible: root-owned)
    with tarfile.open(out, 'w:', format=tarfile.GNU_FORMAT) as t:
        for name, (m, data) in list(pkg.items()) + [(SIG, (None, sig))]:
            ti = tarfile.TarInfo(name)
            ti.size, ti.mode = len(data), (m.mode if m else 0o644)
            ti.mtime = m.mtime if m else max(x[0].mtime for x in pkg.values())
            ti.uid = ti.gid = 0
            ti.uname = ti.gname = ''
            t.addfile(ti, io.BytesIO(data))
    return sig


def cmd_sign(a):
    pkg = read_package(a.package)
    if SIG in pkg and not a.force:
        sys.exit('the package is already signed (--force to sign again)')
    pkg.pop(SIG, None)
    problems = check_sums(pkg)
    if problems:
        sys.exit('not signing, the package is not consistent:\n  ' + '\n  '.join(problems))
    out = a.output or str(Path(a.package).with_name(Path(a.package).stem + '-signed.tar'))
    with tempfile.TemporaryDirectory() as w:
        sig = write_signed(build_tool(w), a.key, pkg, out)
    print('signed package: %s (%s)' % (out, sig.decode().split()[1]))


def cmd_verify(a):
    pkg = read_package(a.package)
    if SIG not in pkg:
        sys.exit('unsigned: no %s in the package' % SIG)
    with tempfile.TemporaryDirectory() as w:
        tool = build_tool(w)
        (Path(w) / SUMS).write_bytes(pkg.get(SUMS, (None, b''))[1])
        (Path(w) / SIG).write_bytes(pkg[SIG][1])
        r = subprocess.run([tool, 'verify', str(Path(w) / SUMS), str(Path(w) / SIG)] + a.keys, capture_output=True, text=True)
    print(r.stdout.strip())
    if r.returncode:
        sys.exit(1)
    bad = check_sums(pkg)
    if bad:
        sys.exit('signature ok but the files do not match:\n  ' + '\n  '.join(bad))
    print('every file matches SHA256SUMS')

# ---- release: one command after the CI published a release (a-faire-implementeur.md R4c, owner's request of 2026-12-08).
# The private key is only passed by its path to the local signing tool: never printed, copied, uploaded or logged.
def gh(args, what):
    try:
        r = subprocess.run(['gh'] + args, capture_output=True, text=True)
    except FileNotFoundError:
        sys.exit('gh (the GitHub CLI) is not installed: brew install gh, then gh auth login')
    if r.returncode and what:
        sys.exit('%s failed: %s' % (what, ((r.stderr or '') + (r.stdout or '')).strip()[-400:]))
    return r


def private_keys(arg):
    """the .key files to try: --key / TC100_SIGN_KEY (a file or a folder), else ~/.tc100-keys/ then ~/tc100-keys/"""
    out = []
    for p in ([arg] if arg else [os.path.expanduser(d) for d in KEY_DIRS]):
        if os.path.isdir(p):
            out += sorted(str(x) for x in Path(p).glob('*.key'))
        elif os.path.isfile(p):
            out.append(p)
    return out


def key_id_of(tool, key, w):
    """the key id of a private key (from a signature of a throw-away file), None when it is not a key"""
    probe = Path(w) / 'probe'
    probe.write_bytes(b'tc100 key id probe\n')
    r = subprocess.run([tool, 'sign', key, str(probe)], capture_output=True, text=True)
    f = r.stdout.split()
    return f[1] if r.returncode == 0 and len(f) == 3 and f[0] == 'tc100-sig1' else None


def pub_ids(tool, keys):
    p = Path(keys)
    ids = set()
    for f in (sorted(p.glob('*.pub')) if p.is_dir() else [p]):
        r = subprocess.run([tool, 'id', str(f)], capture_output=True, text=True)
        if r.returncode == 0:
            ids.add(r.stdout.strip())
    return ids


def verify_pkg(tool, pkg, keys, w):
    """what the camera does: (key id, '') when signed by a key of keys and every file matches, else (None, reason)"""
    if SIG not in pkg:
        return None, 'not signed'
    d = Path(tempfile.mkdtemp(dir=w))
    (d / SUMS).write_bytes(pkg.get(SUMS, (None, b''))[1])
    (d / SIG).write_bytes(pkg[SIG][1])
    r = subprocess.run([tool, 'verify', str(d / SUMS), str(d / SIG), keys], capture_output=True, text=True)
    if r.returncode:
        return None, r.stdout.strip() or 'signature not valid'
    bad = check_sums(pkg)
    return (None, '; '.join(bad)) if bad else (r.stdout.split()[1], '')


def file_sum(path, algo):
    h = hashlib.new(algo)
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def parse_sums(text):
    out = {}
    for line in text.splitlines():
        f = line.split(None, 1)
        if len(f) == 2:
            out[f[1].strip().lstrip('*')] = f[0].lower()
    return out


def set_sum(text, name, digest):
    """text with the line of name set to digest (added at the end when absent), in the md5sum/sha256sum format"""
    lines, done = [], False
    for line in text.splitlines():
        f = line.split(None, 1)
        if len(f) == 2 and f[1].strip().lstrip('*') == name:
            line, done = '%s  %s' % (digest, name), True
        lines.append(line)
    if not done:
        lines.append('%s  %s' % (digest, name))
    return '\n'.join(lines) + '\n'


def cmd_release(a):
    tag = a.tag
    if not re.fullmatch(r'v?[0-9][0-9A-Za-z._-]*', tag) or '..' in tag:
        sys.exit('not a release tag: %r (example: v3.5.0)' % tag)
    ver = tag[1:] if tag.startswith('v') else tag
    canon, unsigned = 'tc100-%s-update.tar' % ver, 'tc100-%s-update-unsigned.tar' % ver
    repo, keys = a.repo, os.environ.get('TC100_UPDATE_KEYS') or str(REPO_KEYS)
    st = gh(['auth', 'status', '--active'], None)
    if st.returncode and 'unknown flag' in (st.stderr or '').lower():
        st = gh(['auth', 'status'], None)
    if st.returncode:
        sys.exit('gh is not logged in to GitHub: run "gh auth login" first')
    cands = private_keys(a.key or os.environ.get('TC100_SIGN_KEY'))
    if not cands:
        sys.exit('no private key found: put your .key file in ~/.tc100-keys/ (or give --key or TC100_SIGN_KEY, a file or a folder)')
    with tempfile.TemporaryDirectory() as w:
        tool = build_tool(w)
        want = pub_ids(tool, keys)
        if not want:
            sys.exit('no public key in %s: nothing to verify the signature with' % keys)
        key = kid = None
        seen = []
        for c in cands:
            i = key_id_of(tool, c, w)
            if i in want:
                key, kid = c, i
                break
            if i:
                seen.append(i)
        if not key:
            sys.exit('no private key matching the public keys of the repository (%s); found: %s'
                     % (', '.join(sorted(want)), ', '.join(seen) or 'no usable key'))
        rel = json.loads(gh(['release', 'view', tag, '--repo', repo, '--json', 'assets'],
                            'reading the release %s of %s' % (tag, repo)).stdout or '{}')
        names = {x.get('name') for x in rel.get('assets') or []}
        dl = Path(w) / 'dl'
        dl.mkdir()

        def fetch(name, into=dl):
            gh(['release', 'download', tag, '--repo', repo, '--pattern', name, '--dir', str(into), '--clobber'],
               'downloading %s' % name)
            if not (into / name).is_file():
                sys.exit('downloading %s failed: no file' % name)
            return into / name

        def publish_sums(asset_name, signed_path, digest):
            """SHA256SUMS.txt (and MD5SUMS.txt) of the release list the signed package; True when one was changed"""
            changed = False
            for lst, algo, val in (('SHA256SUMS.txt', 'sha256', digest), ('MD5SUMS.txt', 'md5', None)):
                if lst not in names:
                    continue
                old = fetch(lst).read_text()
                new = set_sum(old, asset_name, val or file_sum(signed_path, algo))
                if new != old:
                    up = Path(w) / 'sums'
                    up.mkdir(exist_ok=True)
                    (up / lst).write_text(new)
                    gh(['release', 'upload', tag, str(up / lst), '--repo', repo, '--clobber'], 'uploading %s' % lst)
                    changed = True
            return changed

        def sign_one(asset_canon, asset_unsigned):
            src = None
            if asset_canon in names:
                cur_signed = fetch(asset_canon)
                try:
                    pkg = read_package(cur_signed)
                    got, why = verify_pkg(tool, pkg, keys, w)
                except SystemExit:	# a damaged canonical asset: replaced from the unsigned one below
                    pkg, got, why = {SIG: None}, None, 'not a valid package'
                if got == kid:	# idempotent: only the checksum lists may still need the signed package (an interrupted run)
                    more = publish_sums(asset_canon, cur_signed, file_sum(cur_signed, 'sha256'))
                    return 'already signed, key %s, ready%s' % (kid, ' (checksum lists updated)' if more else '')
                if got and not a.force:	# a valid signature of another key of the repository (rotation): never replaced silently
                    sys.exit('%s is already signed by key %s, not by key %s: --force signs it again with this key' % (asset_canon, got, kid))
                if asset_unsigned not in names:
                    if SIG in pkg and not a.force:
                        sys.exit('%s is signed but does not verify (%s): --force signs it again with key %s' % (asset_canon, why, kid))
                    src = asset_canon	# a release published before R4c: the CI package under the canonical name
            if src is None:
                if asset_unsigned not in names:
                    sys.exit('the release %s has no %s (has the CI finished publishing it?)' % (tag, asset_unsigned))
                src = asset_unsigned
            path = fetch(src) if src == asset_unsigned else cur_signed
            want_sum = parse_sums(fetch('SHA256SUMS.txt').read_text()).get(src)
            if not want_sum:
                sys.exit('SHA256SUMS.txt of the release has no line for %s: nothing signed' % src)
            if file_sum(path, 'sha256') != want_sum:
                sys.exit('checksum mismatch: the downloaded %s does not match SHA256SUMS.txt of the release: nothing signed' % src)
            pkg = read_package(path)
            pkg.pop(SIG, None)
            problems = check_sums(pkg)
            if problems:
                sys.exit('not signing, the package is not consistent:\n  ' + '\n  '.join(problems))
            pv = pkg['VERSION'][1].decode('ascii', 'replace').strip()
            if pv != ver:
                sys.exit('the package carries version %s, not %s: nothing signed' % (pv, ver))
            out = Path(w) / ('out-' + asset_canon)
            out.mkdir(exist_ok=True)
            signed_path = out / asset_canon
            write_signed(tool, key, pkg, str(signed_path), pubs=[keys])
            got, why = verify_pkg(tool, read_package(str(signed_path)), keys, w)
            if got != kid:
                sys.exit('the signed package does not verify as on the camera (%s): nothing uploaded' % why)
            digest = file_sum(signed_path, 'sha256')
            gh(['release', 'upload', tag, str(signed_path), '--repo', repo, '--clobber'], 'uploading %s' % asset_canon)
            chk = Path(w) / ('chk-' + asset_canon)
            chk.mkdir(exist_ok=True)
            if file_sum(fetch(asset_canon, chk), 'sha256') != digest:
                sys.exit('the uploaded %s is not the signed one: run the command again' % asset_canon)
            names.add(asset_canon)
            publish_sums(asset_canon, signed_path, digest)
            return 'signed, key %s, ready' % kid

        if 'SHA256SUMS.txt' not in names:
            sys.exit('the release %s has no SHA256SUMS.txt: the package cannot be checked before signing' % tag)
        msg = sign_one(canon, unsigned)
        # Also sign the F7 A/B update package when published by CI alongside F6
        f7_canon, f7_unsigned = 'tc100-%s-f7-update.tar' % ver, 'tc100-%s-f7-update-unsigned.tar' % ver
        if f7_unsigned in names or f7_canon in names:
            sign_one(f7_canon, f7_unsigned)
    print(msg)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest='cmd', required=True)
    k = s.add_parser('keygen'); k.add_argument('prefix'); k.set_defaults(f=cmd_keygen)
    g = s.add_parser('sign'); g.add_argument('key'); g.add_argument('package'); g.add_argument('-o', '--output')
    g.add_argument('--force', action='store_true'); g.set_defaults(f=cmd_sign)
    v = s.add_parser('verify'); v.add_argument('package'); v.add_argument('keys', nargs='+'); v.set_defaults(f=cmd_verify)
    r = s.add_parser('release'); r.add_argument('tag'); r.add_argument('--key'); r.add_argument('--repo', default=REPO)
    r.add_argument('--force', action='store_true'); r.set_defaults(f=cmd_release)
    a = p.parse_args()
    a.f(a)


if __name__ == '__main__':
    main()
