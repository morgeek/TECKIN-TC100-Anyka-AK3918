"""WireGuard QR code generator (src/webui/index/94-qrcode.js): round-trip verified with quirc."""

import json
import pathlib
import shutil
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
QR_JS = ROOT / "src" / "webui" / "index" / "94-qrcode.js"
QUIRC_DIR = ROOT / "src" / "qrscan" / "quirc"


def _build_quirc_decoder(tmpdir: pathlib.Path) -> pathlib.Path:
    """Compile a minimal C helper using the repo's vendored quirc to decode a PGM image on stdin."""
    src = tmpdir / "decode_pgm.c"
    src.write_text(
        r"""
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include "quirc.h"

int main(void) {
    char magic[8];
    int w = 0, h = 0, maxv = 0;
    if (scanf("%7s %d %d %d", magic, &w, &h, &maxv) != 4 || magic[0] != 'P' || magic[1] != '5') {
        fprintf(stderr, "bad pgm header\n");
        return 2;
    }
    fgetc(stdin); /* single whitespace after maxv */
    struct quirc *q = quirc_new();
    if (!q || quirc_resize(q, w, h) < 0) return 3;
    uint8_t *buf = quirc_begin(q, NULL, NULL);
    if (fread(buf, 1, (size_t)w * (size_t)h, stdin) != (size_t)w * (size_t)h) {
        quirc_destroy(q);
        return 4;
    }
    quirc_end(q);
    int n = quirc_count(q);
    if (n < 1) {
        fprintf(stderr, "no qr found\n");
        quirc_destroy(q);
        return 5;
    }
    struct quirc_code code;
    struct quirc_data data;
    quirc_extract(q, 0, &code);
    quirc_decode_error_t err = quirc_decode(&code, &data);
    if (err) {
        fprintf(stderr, "decode error: %s\n", quirc_strerror(err));
        quirc_destroy(q);
        return 6;
    }
    fwrite(data.payload, 1, (size_t)data.payload_len, stdout);
    quirc_destroy(q);
    return 0;
}
""",
        encoding="utf-8",
    )
    out = tmpdir / "decode_pgm"
    quirc_srcs = [str(QUIRC_DIR / f) for f in ("quirc.c", "decode.c", "identify.c", "version_db.c")]
    cc = shutil.which("cc") or shutil.which("gcc")
    subprocess.run(
        [cc, "-O2", f"-I{QUIRC_DIR}", str(src), *quirc_srcs, "-lm", "-o", str(out)],
        check=True,
    )
    return out


def _encode_js(payload: str):
    """Run tc100QrMatrix from 94-qrcode.js in node and return the 2D boolean matrix."""
    script = (
        QR_JS.read_text(encoding="utf-8")
        + "\nconst input = fs.readFileSync(0, 'utf8');\n"
        + "const m = tc100QrMatrix(input);\n"
        + "process.stdout.write(JSON.stringify(m));\n"
    )
    wrapper = "const fs = require('fs');\n" + script
    res = subprocess.run(
        ["node", "-e", wrapper],
        input=payload.encode("utf-8"),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
    )
    return json.loads(res.stdout.decode("utf-8"))


def _matrix_to_pgm(matrix, scale=4, quiet=4) -> bytes:
    n = len(matrix)
    side = (n + 2 * quiet) * scale
    header = f"P5\n{side} {side}\n255\n".encode("ascii")
    rows = bytearray()
    white_row = bytes([255]) * side
    for _ in range(quiet * scale):
        rows.extend(white_row)
    for r in range(n):
        line = bytearray([255] * (quiet * scale))
        for c in range(n):
            v = 0 if matrix[r][c] else 255
            line.extend([v] * scale)
        line.extend([255] * (quiet * scale))
        for _ in range(scale):
            rows.extend(line)
    for _ in range(quiet * scale):
        rows.extend(white_row)
    return header + bytes(rows)


class WireGuardQrTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not shutil.which("node") or not (shutil.which("cc") or shutil.which("gcc")):
            raise unittest.SkipTest("node and a C compiler are required")
        cls._tmp = tempfile.TemporaryDirectory()
        cls.decoder = _build_quirc_decoder(pathlib.Path(cls._tmp.name))

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, "_tmp"):
            cls._tmp.cleanup()

    def _roundtrip(self, payload: str):
        matrix = _encode_js(payload)
        self.assertIsNotNone(matrix, f"encoder returned null for length {len(payload)}")
        pgm = _matrix_to_pgm(matrix, scale=4, quiet=4)
        res = subprocess.run(
            [str(self.decoder)],
            input=pgm,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        self.assertEqual(res.returncode, 0, f"quirc failed for len={len(payload)}: {res.stderr.decode()}")
        self.assertEqual(res.stdout.decode("utf-8"), payload)

    def test_wireguard_phone_conf_roundtrip(self):
        conf = (
            "[Interface]\n"
            "PrivateKey = AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=\n"
            "Address = 10.99.0.3/32\n"
            "\n"
            "[Peer]\n"
            "PublicKey = BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB=\n"
            "PresharedKey = CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC=\n"
            "Endpoint = 192.168.77.24:51820\n"
            "AllowedIPs = 10.99.0.0/24\n"
            "PersistentKeepalive = 25\n"
        )
        self._roundtrip(conf)

    def test_versions_1_through_16_roundtrip(self):
        # Exercise small (v1), medium (v5, v7 with version info), WireGuard size (v10-12), and max (v16).
        for length in (10, 40, 120, 200, 260, 340, 450, 560):
            payload = ("WG-TEST-" + "".join(chr(65 + (i % 26)) for i in range(length)))[:length]
            self._roundtrip(payload)

    def test_oversize_returns_null(self):
        self.assertIsNone(_encode_js("x" * 600))

    def test_settings_html_and_bundle_wired(self):
        html = (ROOT / "www" / "settings.html").read_text(encoding="utf-8")
        self.assertIn('id="wg_phone_qr"', html)
        bundle = (ROOT / "www" / "scripts" / "index.bundle.min.js").read_text(encoding="utf-8")
        self.assertIn("tc100QrSvgElement", bundle)


if __name__ == "__main__":
    unittest.main()
