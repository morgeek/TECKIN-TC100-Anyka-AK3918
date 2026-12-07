"""Windows guard for the test suite (AU-48).

Most tests drive a POSIX shell, busybox, gcc, QEMU or squashfs tools: the shell
scripts of the firmware are the thing under test. On Windows those tools are
missing or, worse, Git Bash `sh` receives Windows drive paths, strips the backslashes
and drops junk files named `C:Users...` in the current folder. On os.name == 'nt'
this module therefore turns every attempt to start such a program into ONE
clear skip, so only the pure-Python tests (documents, JSON, parsing) run.
It does nothing elsewhere: the Linux runs and CI are unchanged.

Installed by importing it (tests/test_000_platform_guard.py does, and sorts first).
"""
import os
import subprocess
import unittest

MESSAGE = 'POSIX tools needed: run sh tests/docker/local-ci.sh tests'

# Programs that only make sense with a POSIX userland (no .exe suffix, lower case).
POSIX_PROGRAMS = {
    'sh', 'ash', 'bash', 'dash', 'busybox', 'gcc', 'cc', 'make', 'cmake', 'ld', 'ar', 'strip',
    'mksquashfs', 'unsquashfs', 'mkfs.ext4', 'cpio', 'gzip', 'xz', 'lzma', 'openssl',
    'true', 'false', 'sleep', 'kill', 'nc', 'env', 'chmod', 'cat', 'ls', 'rm', 'cp', 'mv',
    'awk', 'sed', 'grep', 'tar', 'timeout', 'setsid',
}


def is_posix_program(arg0):
    if not isinstance(arg0, (str, bytes, os.PathLike)):
        return False
    name = os.fsdecode(arg0).replace(chr(92), '/').rsplit('/', 1)[-1].lower()
    if name.endswith('.exe'):
        name = name[:-4]
    return name in POSIX_PROGRAMS or name.endswith('.sh') or name.startswith('qemu')


def _skip(*_a, **_kw):
    raise unittest.SkipTest(MESSAGE)


def _install_file_defaults():
    """The tests write and read UTF-8 text with LF endings; Windows would use cp1252 and CRLF."""
    import builtins
    import pathlib
    real_open = builtins.open
    real_write = pathlib.Path.write_text

    def utf8_open(file, mode='r', buffering=-1, encoding=None, *a, **kw):
        if encoding is None and 'b' not in mode:
            encoding = 'utf-8'
        return real_open(file, mode, buffering, encoding, *a, **kw)

    def utf8_write(self, data, encoding=None, errors=None, newline=None):
        return real_write(self, data, encoding or 'utf-8', errors, newline if newline is not None else chr(10))

    builtins.open = utf8_open
    pathlib.Path.write_text = utf8_write


def _install_posix_only_calls():
    if not hasattr(os, 'mkfifo'):
        os.mkfifo = _skip
    real_symlink = os.symlink

    def symlink(*a, **kw):
        try:
            return real_symlink(*a, **kw)
        except OSError as exc:       # WinError 1314: no privilege to create symlinks
            if getattr(exc, 'winerror', None) == 1314:
                raise unittest.SkipTest(MESSAGE) from exc
            raise

    os.symlink = symlink


def install():
    if os.name != 'nt' or getattr(subprocess.Popen, '_tc100_guard', False):
        return
    _install_file_defaults()
    _install_posix_only_calls()
    real_init = subprocess.Popen.__init__

    def guarded_init(self, args, *a, **kw):
        argv = args if isinstance(args, (list, tuple)) else None
        first = argv[0] if argv else args
        if not kw.get('shell') and is_posix_program(first):
            raise unittest.SkipTest(MESSAGE)
        try:
            real_init(self, args, *a, **kw)
        except OSError as exc:      # WinError 2 / 193: program missing or not a Windows executable
            if getattr(exc, 'winerror', None) in (2, 193):
                raise unittest.SkipTest(MESSAGE) from exc
            raise

    guarded_init._tc100_guard = True
    subprocess.Popen.__init__ = guarded_init
    subprocess.Popen._tc100_guard = True
