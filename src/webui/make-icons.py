#!/usr/bin/env python3
"""Draw the PWA icons www/icons/icon-192.png and icon-512.png (flat camera glyph, pure Python: zlib + struct).

    python3 src/webui/make-icons.py [--check]

Full-bleed square on the dark panel colour of the UI with the glyph inside the central 60 % (the safe zone of a
maskable icon), so the same files serve as "any" and "maskable". Deterministic output; --check compares with the
files in www/.
"""
import os, struct, sys, zlib

BG = (0x1f, 0x22, 0x2a)      # --v3-nav (dark)
BODY = (0xe4, 0xe6, 0xeb)    # --v2-ink (dark)
LENS = (0x2d, 0xd4, 0xbf)    # --v3-s1 (dark)
RING = (0x1f, 0x22, 0x2a)


def rrect(x, y, x0, y0, x1, y1, r):
    cx = min(max(x, x0 + r), x1 - r)
    cy = min(max(y, y0 + r), y1 - r)
    return (x - cx) ** 2 + (y - cy) ** 2 <= r * r


def shade(x, y):
    """colour at (x, y) in the unit square"""
    # camera body 0.22..0.78 x 0.34..0.68, viewfinder bump on top
    if (x - 0.5) ** 2 + (y - 0.51) ** 2 <= 0.115 ** 2:
        return LENS
    if (x - 0.5) ** 2 + (y - 0.51) ** 2 <= 0.155 ** 2:
        return RING
    if rrect(x, y, 0.22, 0.34, 0.78, 0.68, 0.05) or rrect(x, y, 0.36, 0.28, 0.54, 0.40, 0.03):
        return BODY
    return BG


def png(n):
    ss = 3
    rows = []
    for j in range(n):
        row = bytearray([0])
        for i in range(n):
            acc = [0, 0, 0]
            for b in range(ss):
                for a in range(ss):
                    c = shade((i + (a + .5) / ss) / n, (j + (b + .5) / ss) / n)
                    for k in range(3):
                        acc[k] += c[k]
            row += bytes(v // (ss * ss) for v in acc)
        rows.append(bytes(row))

    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", n, n, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"".join(rows), 9)) + chunk(b"IEND", b""))


def main():
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "www", "icons")
    check = "--check" in sys.argv
    os.makedirs(out, exist_ok=True)
    bad = 0
    for n in (192, 512):
        p = os.path.join(out, "icon-%d.png" % n)
        d = png(n)
        if check:
            if not os.path.exists(p) or open(p, "rb").read() != d:
                print("stale: " + p, file=sys.stderr); bad = 1
        else:
            open(p, "wb").write(d)
    return bad


sys.exit(main())
