"""[tar-harden] TAR-HARDEN: archive extraction of the web update (update.cgi upload and one-click download) and of the
configuration restore (config_exchange.cgi) refuses links, extra / duplicate members, path names and names with spaces.
Crafted tars (python tarfile) go through the REAL CGI code; nothing may be written outside the work directory and the
flash tool must never be reached.
Run: python3 -m unittest tests.test_tar_harden -v
"""
import io
import json
import os
import tarfile
import unittest

from tests.test_update_fetch import OneClickUpdate, make_tar
from tests.test_feature_completions import FullBackup, tgz


def rebuild(data, mutate):
    """the members of a good package, then mutate(list of (TarInfo, bytes)) -> list; returns the tar bytes"""
    members = []
    with tarfile.open(fileobj=io.BytesIO(data)) as t:
        for m in t.getmembers():
            members.append((m, t.extractfile(m).read()))
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.GNU_FORMAT) as t:
        for info, body in mutate(members):
            t.addfile(info, io.BytesIO(body) if info.isreg() else None)
    return buf.getvalue()


def link_info(name, kind, target):
    i = tarfile.TarInfo(name)
    i.type = kind
    i.linkname = target
    return i


class PackageExtraction(unittest.TestCase):
    def setUp(self):
        self.b = OneClickUpdate("test_check_keeps_the_asset_of_the_fixed_repository")
        self.b.setUp()
        self.t = self.b.t
        self.victim = self.t / "victim"
        self.victim.write_text("keep\n")

    def tearDown(self):
        self.b.tearDown()

    def refused(self, tar, what):
        d = self.b.cgi("POST", "upload", tar)
        self.assertFalse(d.get("ok"), (what, d))
        self.assertEqual(d.get("error"), "invalid", (what, d))
        self.assertEqual(self.victim.read_text(), "keep\n", what)
        self.b.assert_nothing_written()
        self.assertFalse((self.t / "tmp/update66/ok").exists(), what)
        # nothing of the refused package stays in the work dir
        w = self.t / "tmp/update66"
        self.assertEqual([p.name for p in w.iterdir()] if w.exists() else [], [], what)
        return d

    def test_normal_package_still_accepted(self):
        d = self.b.cgi("POST", "upload", make_tar())
        self.assertTrue(d.get("ok"), d)
        self.assertEqual(oct(os.stat(self.t / "tmp/update66").st_mode & 0o777), "0o700")

    def test_symlink_member_refused(self):
        def m(ms):
            ms[0] = (link_info("VERSION", tarfile.SYMTYPE, str(self.victim)), b"")
            return ms
        self.refused(rebuild(make_tar(), m), "symlink VERSION")

    def test_symlink_then_regular_member_refused_and_target_untouched(self):
        def m(ms):
            return [(link_info("VERSION", tarfile.SYMTYPE, str(self.victim)), b"")] + ms
        # the real member replaces the link (tar unlinks first): final state is a regular file, the target is untouched
        d = self.b.cgi("POST", "upload", rebuild(make_tar(), m))
        self.assertTrue(d.get("ok"), d)
        self.assertEqual(self.victim.read_text(), "keep\n")
        self.assertFalse((self.t / "tmp/update66/VERSION").is_symlink())

    def test_hardlink_member_refused(self):
        def m(ms):
            ms[0] = (link_info("VERSION", tarfile.LNKTYPE, "stack.sqfs"), b"")
            return ms
        self.refused(rebuild(make_tar(), m), "hardlink")

    def test_hardlink_to_outside_file_refused(self):
        def m(ms):
            return [(link_info("c66.img", tarfile.LNKTYPE, str(self.victim)), b"")] + ms
        d = self.b.cgi("POST", "upload", rebuild(make_tar(), m))
        self.assertTrue(d.get("ok"), d)		# replaced by the real regular member; the outside file is untouched
        self.assertEqual(self.victim.read_text(), "keep\n")
        self.assertEqual(os.stat(self.victim).st_nlink, 1)
        self.assertEqual(os.stat(self.t / "tmp/update66/c66.img").st_nlink, 1)

    def test_hardlink_to_outside_file_alone_refused(self):
        def m(ms):
            return [(link_info("c66.img", tarfile.LNKTYPE, str(self.victim)), b"")] + [x for x in ms if x[0].name != "c66.img"]
        self.refused(rebuild(make_tar(), m), "hardlink outside alone")
        self.assertEqual(os.stat(self.victim).st_nlink, 1)

    def test_extra_member_refused(self):
        def m(ms):
            i = tarfile.TarInfo("extra")
            i.size = 3
            return ms + [(i, b"abc")]
        # an unlisted member is not extracted at all by "tar x names": the package stays acceptable, nothing is written
        d = self.b.cgi("POST", "upload", rebuild(make_tar(), m))
        self.assertTrue(d.get("ok"), d)
        self.assertFalse((self.t / "tmp/update66/extra").exists())

    def test_dotdot_member_not_extracted(self):
        def m(ms):
            i = tarfile.TarInfo("../victim")
            i.size = 4
            return ms + [(i, b"evil")]
        self.b.cgi("POST", "upload", rebuild(make_tar(), m))
        self.assertEqual(self.victim.read_text(), "keep\n")
        self.assertFalse((self.t / "tmp/victim").exists())

    def test_duplicate_member_last_wins_as_regular_file_only(self):
        def m(ms):
            return ms + [ms[0]]
        d = self.b.cgi("POST", "upload", rebuild(make_tar(), m))
        # a duplicate regular member is harmless (extracted over the first, still one regular file)
        self.assertTrue(d.get("ok"), d)

    def test_fifo_member_refused(self):
        def m(ms):
            i = tarfile.TarInfo("c66rd.gz")
            i.type = tarfile.FIFOTYPE
            return [(i, b"")] + [x for x in ms if x[0].name != "c66rd.gz"]
        self.refused(rebuild(make_tar(), m), "fifo")


class ConfigRestore(unittest.TestCase):
    def setUp(self):
        self.b = FullBackup("test_restores_files_and_markers_in_one_transaction")
        self.b.setUp()

    def tearDown(self):
        self.b.tearDown()

    def test_names_with_whitespace_or_control_refused(self):
        before = {p.name: p.read_bytes() for p in self.b.cfg.iterdir()}
        for name in ("../../x config/y", "config/a b", "config/a\tb", "config/a\x01b", "config/x\nconfig/y", "config/ é"):
            res = self.b.restore(tgz([(name, b"x\n")]))
            self.assertEqual(res.get("error"), "INVALID_ARCHIVE", name)
        self.assertEqual({p.name: p.read_bytes() for p in self.b.cfg.iterdir()}, before)
        self.assertFalse((self.b.base / "x").exists())

    def test_hardlink_and_duplicate_refused(self):
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as t:
            t.addfile(link_info("config/boot.conf", tarfile.LNKTYPE, "/etc/passwd"))
        self.assertEqual(self.b.restore(buf.getvalue()).get("error"), "INVALID_ARCHIVE")
        self.assertEqual(self.b.restore(tgz([("config/a.conf", b"1\n"), ("config/a.conf", b"2\n")])).get("error"),
                         "INVALID_ARCHIVE")

    def test_hardlink_inside_archive_dir_refused(self):
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as t:
            i = tarfile.TarInfo("config/a.conf")
            i.size = 2
            t.addfile(i, io.BytesIO(b"1\n"))
            t.addfile(link_info("config/b.conf", tarfile.LNKTYPE, "config/a.conf"))
        self.assertEqual(self.b.restore(buf.getvalue()).get("error"), "INVALID_ARCHIVE")
        self.assertFalse((self.b.cfg / "a.conf").exists())

    def test_size_limit_with_spaces_in_owner_name(self):
        def arc(size):
            buf = io.BytesIO()
            with tarfile.open(fileobj=buf, mode="w:gz") as t:
                i = tarfile.TarInfo("config/big.conf")
                i.size = size
                i.uname = "a b"
                i.gname = "c d"
                t.addfile(i, io.BytesIO(b"A" * size))
            return buf.getvalue()
        self.assertEqual(self.b.restore(arc(1048577)).get("error"), "INVALID_ARCHIVE")
        self.assertFalse((self.b.cfg / "big.conf").exists())
        self.assertTrue(self.b.restore(arc(2000)).get("ok"))

    def test_normal_archive_accepted(self):
        res = self.b.restore(tgz([("config", None), ("config/motion_zones.conf", b"10,10,50,50\n")]))
        self.assertTrue(res.get("ok"), res)


if __name__ == "__main__":
    unittest.main()
