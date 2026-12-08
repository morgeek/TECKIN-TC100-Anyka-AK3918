"""PWA: manifest, icons, page links, build-stack shipping, media type."""
import json, os, re, struct, subprocess, sys, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(p):
    with open(os.path.join(ROOT, p), encoding="utf-8") as f:
        return f.read()


class PwaTest(unittest.TestCase):
    def setUp(self):
        self.m = json.loads(read("www/manifest.webmanifest"))

    def test_manifest_fields(self):
        m = self.m
        for k in ("name", "short_name", "start_url", "scope", "display", "icons", "theme_color", "background_color"):
            self.assertIn(k, m)
        self.assertEqual(m["display"], "standalone")
        self.assertFalse(m["start_url"].startswith("/"))
        self.assertFalse(m["scope"].startswith("/"))

    def test_icons(self):
        sizes = set()
        for ic in self.m["icons"]:
            with open(os.path.join(ROOT, "www", ic["src"]), "rb") as f:
                d = f.read(24)
            self.assertEqual(d[:8], b"\x89PNG\r\n\x1a\n")
            w, h = struct.unpack(">II", d[16:24])
            self.assertEqual("%dx%d" % (w, h), ic["sizes"])
            self.assertEqual(ic["type"], "image/png")
            sizes.add(w)
        self.assertLessEqual({192, 512}, sizes)

    def test_icons_up_to_date(self):
        r = subprocess.run([sys.executable, os.path.join(ROOT, "src/webui/make-icons.py"), "--check"], capture_output=True)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_index_links(self):
        h = read("www/index.html")
        self.assertIn('<link rel="manifest" href="manifest.webmanifest" crossorigin="use-credentials">', h)
        self.assertRegex(h, r'<link rel="apple-touch-icon" href="icons/icon-192\.png">')
        self.assertIn('<meta name="theme-color" content="%s">' % self.m["theme_color"], h)

    def test_no_service_worker(self):
        self.assertNotIn("serviceWorker", read("www/index.html"))

    def test_build_stack_ships_www(self):
        self.assertRegex(read("v3/build-stack.sh"), r"cp -r www ")

    def test_media_type(self):
        self.assertIn(".webmanifest:application/manifest+json", read("v3/linux66-sd/web-auth"))


if __name__ == "__main__":
    unittest.main()
