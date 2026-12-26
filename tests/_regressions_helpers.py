"""Shared helpers for tests/test_regressions*.py (not a test module itself)."""
from pathlib import Path
import hashlib
import importlib.util
import io
import json
import os
import re
import shlex
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import unittest


ROOT = Path(__file__).resolve().parents[1]


MQTT = 'scripts/mqtt-bridge.sh'


def state_text(path):
    """A CGI/script's text including its split module parts (statelib/state.d, mqtt.d)."""
    t = (ROOT / path).read_text(encoding="utf-8")
    if path.endswith('cgi-bin/state.cgi'):
        t += '\n' + (ROOT / 'www/cgi-bin/statelib.cgi').read_text(encoding="utf-8")
        for f in sorted((ROOT / 'scripts/state.d').glob('*.sh')):
            t += '\n' + f.read_text(encoding="utf-8")
    elif path == MQTT:
        for f in sorted((ROOT / 'scripts/mqtt.d').glob('*.sh')):
            t += '\n' + f.read_text(encoding="utf-8")
    return t


def function(path, name):
    match = re.search(r'^' + re.escape(name) + r'\(\)\s*\{.*?^}',
                      state_text(path), re.M | re.S)
    if not match:
        raise AssertionError((path, name))
    return match.group(0)


def action_cgi_text():
    """action.cgi and its command/helper files (scripts/action.d, action-stream.sh, action-cron.sh), as one text."""
    parts = [(ROOT / 'www/cgi-bin/action.cgi').read_text(encoding="utf-8")]
    for h in ('scripts/action-stream.sh', 'scripts/action-cron.sh'):
        p = ROOT / h
        if p.exists():
            parts.append(p.read_text(encoding="utf-8"))
    parts += [f.read_text(encoding="utf-8") for f in sorted((ROOT / 'scripts/action.d').glob('*.sh'))]
    return '\n'.join(parts)


def action_arm(name):
    """The text of one action.cgi command arm, up to the next arm."""
    for f in sorted((ROOT / 'scripts/action.d').glob('*.sh')):
        lines = f.read_text(encoding="utf-8").split('\n')
        heads = [i for i, l in enumerate(lines) if re.match(r'^ {4,5}[^ #()][^()]*\)\s*$', l)]
        for k, i in enumerate(heads):
            if name in lines[i].strip()[:-1].split('|'):
                end = heads[k + 1] if k + 1 < len(heads) else len(lines)
                return '\n'.join(lines[i:end])
    raise AssertionError(name)


def run(code, data=None, env=None, timeout=8):
    return subprocess.run(['/bin/bash', '-c', code], input=data,
                          capture_output=True, timeout=timeout, env=env)


def varint(n):
    result = bytearray()
    while True:
        d, n = n % 128, n // 128
        result.append(d | (128 if n else 0))
        if not n:
            return bytes(result)


def publish(payload, topic=b'camera/command'):
    body = len(topic).to_bytes(2, 'big') + topic + payload
    return b'\x30' + varint(len(body)) + body


def packets(data):
    result = []
    while data:
        header, data = data[0], data[1:]
        length, mult = 0, 1
        while True:
            d, data = data[0], data[1:]
            length += (d & 127) * mult
            mult *= 128
            if not d & 128:
                break
        if len(data) < length:
            raise AssertionError('truncated packet')
        result.append((header, data[:length]))
        data = data[length:]
    return result

