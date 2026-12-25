"""ONVIF WS-BaseNotification Push (Subscribe / Notify / Renew / Unsubscribe + SSRF guard)."""

import http.server
import os
import pathlib
import re
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
CC = shutil.which("cc") or shutil.which("gcc")


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _soap_post(url: str, body: str):
    env = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope"'
        ' xmlns:wsa="http://www.w3.org/2005/08/addressing"'
        ' xmlns:wsnt="http://docs.oasis-open.org/wsn/b-2">'
        "<s:Header><wsa:MessageID>urn:uuid:push-test-1</wsa:MessageID></s:Header>"
        f"<s:Body>{body}</s:Body></s:Envelope>"
    ).encode("utf-8")
    req = urllib.request.Request(
        url, data=env, headers={"Content-Type": "application/soap+xml; charset=utf-8"}, method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, r.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8")


class OnvifPushTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not CC:
            raise unittest.SkipTest("no C compiler")
        cls._tmp = tempfile.TemporaryDirectory()
        cls.td = pathlib.Path(cls._tmp.name)
        cls.bin = cls.td / "tc100-onvifd"
        subprocess.run(
            [CC, "-O2", "-Wall", "-Wextra", "-Werror", "-std=gnu11", "-o", str(cls.bin),
             *(str(p) for p in sorted((ROOT / "src/onvifd").glob("*.c")))],
            check=True,
        )

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, "_tmp"):
            cls._tmp.cleanup()

    def test_subscribe_notify_renew_unsubscribe_and_ssrf_guard(self):
        received = []
        ev_flag = threading.Event()

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                ln = int(self.headers.get("Content-Length", "0"))
                data = self.rfile.read(ln).decode("utf-8", errors="replace")
                received.append((self.path, data))
                ev_flag.set()
                self.send_response(200)
                self.end_headers()

            def log_message(self, *args):
                pass

        srv = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        consumer_port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()

        onvif_port = _free_port()
        disc_port = _free_port()
        conf_dir = self.td / "conf"
        conf_dir.mkdir(exist_ok=True)
        motion_file = self.td / "rec_control"
        motion_file.write_text("0\n", encoding="utf-8")
        ver_file = self.td / "VERSION"
        ver_file.write_text("3.5.0-rc9\n", encoding="utf-8")
        mac_file = self.td / "mac"
        mac_file.write_text("aa:bb:cc:dd:ee:ff\n", encoding="utf-8")

        env = os.environ.copy()
        env.update(
            {
                "ONVIFD_CONF_DIR": str(conf_dir),
                "ONVIFD_MOTION_FILE": str(motion_file),
                "ONVIFD_VERSION_FILE": str(ver_file),
                "ONVIFD_MAC_FILE": str(mac_file),
                "ONVIFD_IP": "127.0.0.1",
                "TC100_ONVIF_PUSH_LOOPBACK": "1",          # [rc10] loopback consumers only in tests
                "ONVIFD_DISCOVERY_PORT": str(disc_port),
            }
        )
        proc = subprocess.Popen(
            [str(self.bin), "-p", str(onvif_port)],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        try:
            # Wait for onvifd to listen
            base = f"http://127.0.0.1:{onvif_port}/onvif/event_service"
            for _ in range(40):
                try:
                    st, _ = _soap_post(base, "<tev:GetServiceCapabilities xmlns:tev='http://www.onvif.org/ver10/events/wsdl'/>")
                    if st == 200:
                        break
                except Exception:
                    time.sleep(0.05)

            # 1. SSRF guard: refuse public IP and hostname
            for bad_url in ("http://8.8.8.8:80/hook", "https://127.0.0.1:80/hook", "http://example.com/hook"):
                st, body = _soap_post(
                    base,
                    f"<wsnt:Subscribe><wsnt:ConsumerReference><wsa:Address>{bad_url}</wsa:Address></wsnt:ConsumerReference>"
                    "<wsnt:InitialTerminationTime>PT60S</wsnt:InitialTerminationTime></wsnt:Subscribe>",
                )
                self.assertGreaterEqual(st, 400, f"expected fault for {bad_url}, got {st}: {body}")
                self.assertIn("InvalidArgs", body)

            # 2. Valid Subscribe on loopback consumer
            st, body = _soap_post(
                base,
                f"<wsnt:Subscribe><wsnt:ConsumerReference><wsa:Address>http://127.0.0.1:{consumer_port}/nvr/hook</wsa:Address></wsnt:ConsumerReference>"
                "<wsnt:InitialTerminationTime>PT60S</wsnt:InitialTerminationTime></wsnt:Subscribe>",
            )
            self.assertEqual(st, 200, body)
            self.assertIn("SubscribeResponse", body)
            self.assertIn("NotificationProducer/SubscribeResponse", body)
            m = re.search(r"<wsa:Address>(http://[^<]+)</wsa:Address>", body)
            self.assertIsNotNone(m, body)
            sub_url = m.group(1)

            # 3. Initialized push arrives
            self.assertTrue(ev_flag.wait(timeout=3.0), "did not receive Initialized Notify")
            self.assertEqual(received[0][0], "/nvr/hook")
            self.assertIn('PropertyOperation="Initialized"', received[0][1])
            self.assertIn('Name="IsMotion" Value="false"', received[0][1])

            # 4. Trigger motion -> Changed (true) push arrives
            ev_flag.clear()
            motion_file.write_text("1\n", encoding="utf-8")
            self.assertTrue(ev_flag.wait(timeout=3.0), "did not receive Changed Notify")
            self.assertIn('PropertyOperation="Changed"', received[-1][1])
            self.assertIn('Name="IsMotion" Value="true"', received[-1][1])

            # 5. Renew and Unsubscribe
            st, body = _soap_post(sub_url, "<wsnt:Renew><wsnt:TerminationTime>PT120S</wsnt:TerminationTime></wsnt:Renew>")
            self.assertEqual(st, 200, body)
            self.assertIn("RenewResponse", body)

            st, body = _soap_post(sub_url, "<wsnt:Unsubscribe/>")
            self.assertEqual(st, 200, body)
            self.assertIn("UnsubscribeResponse", body)
        finally:
            proc.terminate()
            proc.wait(timeout=5)
            srv.shutdown()
            srv.server_close()




class OnvifPushLoopbackRefused(OnvifPushTests):
    """[rc10] on the camera (no TC100_ONVIF_PUSH_LOOPBACK) a Subscribe to 127.x is refused: onvifd must not POST to the
    camera's own local services"""

    def test_subscribe_notify_renew_unsubscribe_and_ssrf_guard(self):
        pass                                                      # the full flow runs once, in OnvifPushTests

    def test_loopback_consumer_refused_without_the_test_switch(self):
        onvif_port, disc_port = _free_port(), _free_port()
        conf_dir = self.td / "conf2"
        conf_dir.mkdir(exist_ok=True)
        (self.td / "rc2").write_text("0\n", encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if k != "TC100_ONVIF_PUSH_LOOPBACK"}
        env.update({"ONVIFD_CONF_DIR": str(conf_dir), "ONVIFD_MOTION_FILE": str(self.td / "rc2"), "ONVIFD_IP": "127.0.0.1",
                    "ONVIFD_DISCOVERY_PORT": str(disc_port)})
        proc = subprocess.Popen([str(self.bin), "-p", str(onvif_port)], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            base = f"http://127.0.0.1:{onvif_port}/onvif/event_service"
            for _ in range(40):
                try:
                    if _soap_post(base, "<tev:GetServiceCapabilities xmlns:tev='http://www.onvif.org/ver10/events/wsdl'/>")[0] == 200:
                        break
                except Exception:
                    time.sleep(0.05)
            for url in ("http://127.0.0.1:80/cgi-bin/action.cgi", "http://127.0.0.1:554/", "http://192.168.77.24:9000/hook"):
                st, body = _soap_post(base, f"<wsnt:Subscribe><wsnt:ConsumerReference><wsa:Address>{url}</wsa:Address>"
                                            "</wsnt:ConsumerReference></wsnt:Subscribe>")
                if url.startswith("http://127."):
                    self.assertGreaterEqual(st, 400, (url, body))
                else:
                    self.assertEqual(st, 200, (url, body))            # a LAN consumer is still accepted
        finally:
            proc.kill()
            proc.wait()

    def test_own_lan_address_refused(self):
        """[rc10-predeploy] the camera's own LAN / WireGuard address is refused like 127.x (getifaddrs in onvifd)"""
        own = _own_private_ipv4()
        if not own:
            self.skipTest("no private IPv4 address on this host")
        onvif_port, disc_port = _free_port(), _free_port()
        conf_dir = self.td / "conf3"
        conf_dir.mkdir(exist_ok=True)
        (self.td / "rc3").write_text("0\n", encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if k != "TC100_ONVIF_PUSH_LOOPBACK"}
        env.update({"ONVIFD_CONF_DIR": str(conf_dir), "ONVIFD_MOTION_FILE": str(self.td / "rc3"), "ONVIFD_IP": "127.0.0.1",
                    "ONVIFD_DISCOVERY_PORT": str(disc_port)})
        proc = subprocess.Popen([str(self.bin), "-p", str(onvif_port)], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            base = f"http://127.0.0.1:{onvif_port}/onvif/event_service"
            for _ in range(40):
                try:
                    if _soap_post(base, "<tev:GetServiceCapabilities xmlns:tev='http://www.onvif.org/ver10/events/wsdl'/>")[0] == 200:
                        break
                except Exception:
                    time.sleep(0.05)
            st, body = _soap_post(base, f"<wsnt:Subscribe><wsnt:ConsumerReference><wsa:Address>http://{own}:80/cgi-bin/action.cgi"
                                        "</wsa:Address></wsnt:ConsumerReference></wsnt:Subscribe>")
            self.assertGreaterEqual(st, 400, (own, body))
        finally:
            proc.kill()
            proc.wait()


def _own_private_ipv4():
    try:
        out = subprocess.run(["ip", "-o", "-4", "addr", "show"], capture_output=True, text=True, timeout=5).stdout
    except Exception:
        return None
    for line in out.splitlines():
        parts = line.split()
        if "inet" not in parts:
            continue
        a = parts[parts.index("inet") + 1].split("/")[0]
        o = [int(x) for x in a.split(".")]
        if o[0] == 10 or (o[0] == 172 and 16 <= o[1] <= 31) or (o[0] == 192 and o[1] == 168) or (o[0] == 169 and o[1] == 254):
            return a
    return None

if __name__ == "__main__":
    unittest.main()
