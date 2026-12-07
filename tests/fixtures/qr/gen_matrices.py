"""[qrwifi-3.5] Writes the QR module matrices of tests/fixtures/qr/*.txt (one line per row, 1 = dark module, no quiet zone).

Not run by the tests: it needs the Python `qrcode` package (pip install qrcode==8.0), which the test images do not have.
It was run once in a throw-away container (python:3.12-slim) and its output committed; tests/test_qrscan.py renders the
matrices into 640x360 grey frames (scale, rotation, perspective, noise, gradient) and decodes them with tc100-qrscan.
Made-up networks only: never a real SSID or password here.
"""
import os
import sys

import qrcode

HERE = os.path.dirname(os.path.abspath(__file__))
PAYLOADS = {
    'wpa': 'WIFI:T:WPA;S:qr-test-net;P:not-a-real-secret-123;;',
    'escapes': 'WIFI:S:qr\\;test\\,net;T:WPA2;P:semi\\;colon-123;H:true;;',
    'long': 'WIFI:T:WPA;S:qr-test-net-with-a-32-byte-name!;P:made-up-test-passphrase-0123456789-abcdefghijklmnopqrstuvwxyz-0;;',
    'open': 'WIFI:T:nopass;S:qr-open-net;;',
    'sae': 'WIFI:T:SAE;S:qr-test-net;P:not-a-real-secret-123;;',
    'url': 'https://example.com/qr-test',
}


def main(out=HERE):
    for name, payload in sorted(PAYLOADS.items()):
        q = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, border=0)
        q.add_data(payload.encode('utf-8'), optimize=0)
        q.make(fit=True)
        rows = [''.join('1' if m else '0' for m in r) for r in q.get_matrix()]
        with open(os.path.join(out, name + '.txt'), 'w', encoding='ascii', newline='\n') as f:
            f.write('\n'.join(rows) + '\n')
        print(name, 'version', q.version, len(rows), 'modules')


if __name__ == '__main__':
    main(*sys.argv[1:])
