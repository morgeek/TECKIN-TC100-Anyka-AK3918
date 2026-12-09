"""PWA-AUTH (test-queue PWA-01): the web app manifest and icons are served without the web login, and only those.

- host (gcc): src/httpfront/openpaths.h open_route(): exactly the request targets of OPEN_PATHS (GET and HEAD), nothing
  broader (no prefix, no query string, no other method, no neighbouring file);
- the list is the manifest and the icons it names, no more;
- httpfront.c runs httpd with the open configuration for a match, after the bearer block and before any login handling;
- web-auth writes /etc/httpd-open.conf with the media types and no login line, with or without a password;
- every page that links the manifest sends the credentials with the request.
"""
from pathlib import Path
import json
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
GCC = shutil.which('gcc')
SH = ['busybox', 'ash'] if shutil.which('busybox') else ['sh']

PROG = r'''
#include <stdio.h>
#include "openpaths.h"
int main(int argc, char **argv)
{
	char line[512];
	while (fgets(line, sizeof line, stdin)) {
		size_t n = strlen(line);
		while (n && (line[n - 1] == '\n')) line[--n] = 0;
		puts(open_route(line) ? "1" : "0");
	}
	return 0;
}
'''

# the paths the manifest and the page name, and no others
EXPECT = ['/manifest.webmanifest', '/icons/icon-192.png', '/icons/icon-512.png']


@unittest.skipUnless(GCC, 'needs gcc')
class OpenRoute(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        Path(cls.tmp, 't.c').write_text('#include <string.h>\n' + PROG)
        subprocess.run([GCC, '-O1', '-Wall', '-Werror', '-I', str(ROOT / 'src/httpfront'), '-o', str(Path(cls.tmp, 't')),
                        str(Path(cls.tmp, 't.c'))], check=True)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def route(self, lines):
        r = subprocess.run([str(Path(self.tmp, 't'))], input='\n'.join(lines) + '\n', capture_output=True, text=True)
        return r.stdout.split()

    def test_exactly_the_open_paths(self):
        ok = []
        for p in EXPECT:
            ok += ['GET %s HTTP/1.1' % p, 'HEAD %s HTTP/1.0' % p]
        self.assertEqual(self.route(ok), ['1'] * len(ok))

    def test_nothing_broader(self):
        bad = ['GET / HTTP/1.1', 'GET /index.html HTTP/1.1', 'GET /icons/ HTTP/1.1', 'GET /icons HTTP/1.1',
               'GET /icons/icon-192.png?x=1 HTTP/1.1', 'GET /manifest.webmanifest?x HTTP/1.1',
               'GET /manifest.webmanifest/ HTTP/1.1', 'GET /manifest.webmanifest.bak HTTP/1.1',
               'GET /icons/icon-192.pngx HTTP/1.1', 'GET /icons/icon-512.png/../../x HTTP/1.1',
               'GET /icons/../index.html HTTP/1.1', 'GET /icons/icon-1024.png HTTP/1.1',
               'GET //manifest.webmanifest HTTP/1.1', 'GET /Manifest.webmanifest HTTP/1.1',
               'GET /cgi-bin/state.cgi HTTP/1.1', 'GET /favicon.ico HTTP/1.1', 'GET /scripts/app.js HTTP/1.1',
               'POST /manifest.webmanifest HTTP/1.1', 'PUT /icons/icon-192.png HTTP/1.1',
               'GET manifest.webmanifest HTTP/1.1', 'get /manifest.webmanifest HTTP/1.1',
               'GET /manifest.webmanifest', 'GET  /manifest.webmanifest HTTP/1.1', '']
        self.assertEqual(self.route(bad), ['0'] * len(bad))


class OpenList(unittest.TestCase):
    def test_list_is_the_manifest_and_its_icons(self):
        h = (ROOT / 'src/httpfront/openpaths.h').read_text(encoding='utf-8')
        m = re.search(r'#define OPEN_PATHS \{([^}]*)\}', h)
        self.assertIsNotNone(m)
        self.assertEqual(re.findall(r'"([^"]*)"', m.group(1)), EXPECT)
        mf = json.loads((ROOT / 'www/manifest.webmanifest').read_text(encoding='utf-8'))
        icons = ['/' + i['src'] for i in mf['icons']]
        self.assertEqual(sorted(EXPECT[1:]), sorted(icons))
        for p in EXPECT:
            self.assertTrue((ROOT / 'www' / p.lstrip('/')).is_file(), p)

    def test_httpfront_uses_it_before_the_login_handling(self):
        c = (ROOT / 'src/httpfront/httpfront.c').read_text(encoding='utf-8')
        self.assertIn('#include "openpaths.h"', c)
        call = 'if (open_route(b) && file_exists(open_conf)) run_httpd(c, home, envp, open_conf);'
        self.assertEqual(c.count(call), 1)
        self.assertGreater(c.index(call), c.index('bt_route(b)'))        # after the bearer block
        self.assertLess(c.index(call), c.index('item 55: the status line'))
        self.assertIn('"/etc/httpd-open.conf"', c)


class WebAuth(unittest.TestCase):
    def run_web_auth(self, *args):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, True)
        s = (ROOT / 'v3/linux66-sd/web-auth').read_text(encoding='utf-8')
        s = s.replace('/etc/httpd-open.conf', str(d / 'open')).replace('/etc/httpd.conf', str(d / 'conf'))
        s = s.replace('/dev/console', '/dev/null').replace('/mnt/config/user.pwd', str(d / 'none'))
        (d / 'web-auth').write_text(s, encoding='utf-8', newline='\n')
        r = subprocess.run(SH + [str(d / 'web-auth')] + list(args), capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return (d / 'conf').read_text(), (d / 'open').read_text()

    def test_password_set(self):
        conf, op = self.run_web_auth('dummy-pass')
        self.assertIn('/:root:', conf)
        self.assertIn('.webmanifest:application/manifest+json', conf)
        self.assertNotIn('/:', op)
        self.assertNotIn('root', op)
        self.assertIn('.webmanifest:application/manifest+json', op)
        self.assertIn('.mp4:video/mp4', op)

    def test_no_password(self):
        conf, op = self.run_web_auth()
        self.assertNotIn('/:root:', conf)
        self.assertIn('.webmanifest:application/manifest+json', op)


class PageLinks(unittest.TestCase):
    def test_manifest_link_sends_credentials(self):
        n = 0
        for f in sorted((ROOT / 'www').glob('*.html')):
            for tag in re.findall(r'<link\b[^>]*rel="manifest"[^>]*>', f.read_text(encoding='utf-8')):
                n += 1
                self.assertIn('crossorigin="use-credentials"', tag, f.name)
        self.assertGreaterEqual(n, 1)


if __name__ == '__main__':
    unittest.main()
