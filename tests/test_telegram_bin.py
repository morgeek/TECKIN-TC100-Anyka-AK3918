"""bin/telegram uses only options that tc100-fetch handles itself (no -F, no --data-urlencode): since 3.4.0 the real
curl is no longer in the flash, and those options made every Telegram message, picture and file fail on a camera
without a card. The message is JSON, the picture and the file a multipart body sent with --data-binary @file."""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BB = shutil.which('busybox')

# a fake curl: records its arguments (one per line) and the body of --data-binary @file / -d
FAKE_CURL = r'''#!/bin/sh
out="$CAP"
: > "$out.args"
prev=
for a in "$@"; do
  printf '%s\n' "$a" >> "$out.args"
  case "$prev" in
    --data-binary) cp "${a#@}" "$out.body" ;;
    -d) printf '%s' "$a" > "$out.body" ;;
  esac
  prev=$a
done
echo '{"ok":true}'
'''


@unittest.skipUnless(BB, 'busybox needed')
class TelegramBin(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        (self.d / 'curl').write_text(FAKE_CURL, newline='\n')
        os.chmod(self.d / 'curl', 0o755)
        (self.d / 'telegram.conf').write_text('apiToken=123:abc\nuserChatId=-1001234\n', newline='\n')
        (self.d / 'tmp').mkdir()
        self.cap = self.d / 'cap'

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def run_tg(self, *args):
        env = dict(os.environ, TELEGRAM_CURL=str(self.d / 'curl'), TELEGRAM_CONF=str(self.d / 'telegram.conf'),
                   TELEGRAM_TMPD=str(self.d / 'tmp'), CAP=str(self.cap))
        r = subprocess.run([BB, 'ash', str(ROOT / 'bin/telegram')] + list(args), env=env,
                           capture_output=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        return (self.cap.with_suffix('.args').read_text(encoding='utf-8').splitlines(),
                self.cap.with_suffix('.body').read_bytes())

    def assert_fetch_options_only(self, args):
        for bad in ('-F', '--form', '--form-string', '--data-urlencode'):
            self.assertNotIn(bad, args)

    def test_message_is_json_with_escapes(self):
        args, body = self.run_tg('m', 'Café "salon"', 'a\\nb', 'back\\slash')
        self.assert_fetch_options_only(args)
        self.assertIn('Content-Type: application/json', args)
        self.assertEqual(args[-1], 'https://api.telegram.org/bot123:abc/sendMessage')
        msg = json.loads(body.decode('utf-8'))
        self.assertEqual(msg['chat_id'], '-1001234')
        self.assertEqual(msg['text'], 'Café "salon" a\nb back\\slash')

    def test_photo_is_multipart_with_intact_bytes(self):
        jpeg = b'\xff\xd8\xff\xe0' + bytes(range(256)) + b'\r\n--x\r\n\x00\xff\xd9'
        pic = self.d / 'shot.jpg'
        pic.write_bytes(jpeg)
        args, body = self.run_tg('p', str(pic))
        self.assert_fetch_options_only(args)
        self.assertIn('--data-binary', args)
        ct = [a for a in args if a.startswith('Content-Type: multipart/form-data; boundary=')]
        self.assertEqual(len(ct), 1)
        b = ct[0].split('boundary=', 1)[1].encode()
        self.assertTrue(body.startswith(b'--' + b + b'\r\n'))
        self.assertTrue(body.endswith(b'\r\n--' + b + b'--\r\n'))
        self.assertIn(b'name="chat_id"\r\n\r\n-1001234\r\n', body)
        self.assertIn(b'name="caption"\r\n\r\n', body)
        self.assertIn(b'name="photo"; filename="shot.jpg"\r\nContent-Type: image/jpeg\r\n\r\n' + jpeg + b'\r\n--' + b, body)
        self.assertEqual(args[-1], 'https://api.telegram.org/bot123:abc/sendPhoto')
        self.assertEqual(list((self.d / 'tmp').glob('.telegram-*')), [])

    def test_file_is_multipart_document(self):
        f = self.d / 'support.tar.gz'
        f.write_bytes(b'\x1f\x8b\x08\x00data\x00')
        args, body = self.run_tg('f', str(f))
        self.assert_fetch_options_only(args)
        self.assertIn(b'name="document"; filename="support.tar.gz"\r\nContent-Type: application/octet-stream\r\n\r\n'
                      b'\x1f\x8b\x08\x00data\x00\r\n', body)
        self.assertEqual(args[-1], 'https://api.telegram.org/bot123:abc/sendDocument')
        self.assertEqual(list((self.d / 'tmp').glob('.telegram-*')), [])


class NoCurlOnlyOptions(unittest.TestCase):
    def test_no_option_that_needs_the_real_curl(self):
        s = (ROOT / 'bin/telegram').read_text(encoding='utf-8')
        code = '\n'.join(l for l in s.splitlines() if not l.lstrip().startswith('#'))
        for bad in (' -F ', '--form', '--data-urlencode', '-d @'):
            self.assertNotIn(bad, code)


if __name__ == '__main__':
    unittest.main()
