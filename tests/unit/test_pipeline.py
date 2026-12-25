"""Check, record, build, releases and monitor, with real gpg and git and a fake rpm."""
import gzip
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from rpmremote import check, keys, lock, monitor, record, releases, site
from rpmremote.util import GateError, write_json
from tests.support import ROOT, FakeTool, downloader_for, fake_feed, make_root, package

PASS = "correct horse battery"


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], check=True,
                          capture_output=True, text=True).stdout


def check_pass(root, out, versions, tool):
    feed = fake_feed("proton-pass", versions)
    return check.check_package(root, package("proton-pass"), out,
                               downloader=downloader_for(feed, "proton-pass"), tool=tool)


class CheckAndRecord(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = make_root(self.tmp.name, ["proton-pass"])
        self.out = Path(self.tmp.name) / "work"
        self.tool = FakeTool()

    def test_first_then_update_then_changed_script(self):
        first = check_pass(self.root, self.out, ["1.0"], self.tool)
        self.assertEqual((first["status"], first["auto"]), ("candidate", False))
        lock.append(self.root, "proton-pass", first["entry"])
        self.assertEqual(check_pass(self.root, self.out, ["1.0"], self.tool)["status"], "current")
        second = check_pass(self.root, self.out, ["1.0", "1.1"], self.tool)
        self.assertEqual(second["findings"], [])
        self.assertFalse(second["auto"])  # Pass has auto_publish off
        self.tool.scripts = "postinstall scriptlet:\nrm -rf /\n"
        self.assertTrue(check_pass(self.root, self.out, ["1.0", "1.2"], self.tool)["findings"])

    def test_downgrade_is_ignored(self):
        lock.append(self.root, "proton-pass",
                    check_pass(self.root, self.out, ["2.0"], self.tool)["entry"])
        self.assertEqual(check_pass(self.root, self.out, ["1.0"], self.tool)["status"], "current")

    def test_hash_mismatch(self):
        feed = fake_feed("proton-pass", ["1.0"])
        download = downloader_for(feed, "proton-pass")

        def corrupt(url, dest, hosts, limit=None):
            download(url, dest, hosts)
            if url.endswith(".rpm"):
                Path(dest).write_bytes(b"tampered")

        with self.assertRaisesRegex(GateError, "mismatch"):
            check.check_package(self.root, package("proton-pass"), self.out,
                                downloader=corrupt, tool=self.tool)

    def test_install_results(self):
        write_json(self.out / "report.json", {"warnings": [], "results": [
            {"package": "p", "status": "candidate", "file": "p.rpm"}]})
        with self.assertRaises(GateError):       # the install test never finished
            check.merge_install_results(self.out)
        (self.out / "install_failed.txt").write_text("p.rpm\n")
        self.assertEqual(check.merge_install_results(self.out)["results"][0]["status"], "error")

    def test_record_commits_clean_and_reviews_the_rest(self):
        origin = Path(self.tmp.name) / "origin.git"
        subprocess.run(["git", "init", "--bare", "-b", "main", origin], check=True,
                       capture_output=True)
        git(self.root, "init", "-b", "main")
        for args in (("config", "user.name", "t"), ("config", "user.email", "t@t"),
                     ("config", "commit.gpgsign", "false"), ("add", "-A"),
                     ("commit", "-m", "init"), ("remote", "add", "origin", str(origin)),
                     ("push", "origin", "main")):
            git(self.root, *args)
        entry = check_pass(self.root, self.out, ["1.0"], self.tool)["entry"]
        calls = []
        fail_pr = [True]

        def gh(args):
            calls.append(args[1:3])
            if args[1:3] == ["pr", "create"] and fail_pr[0]:
                raise GateError("gh failed")
            return ""

        base = {"package": "proton-pass", "status": "candidate", "version": "1.0",
                "entry": entry, "findings": ["first"]}
        report = {"warnings": [], "results": [dict(base, auto=False)]}

        def heads():
            return git(self.root, "ls-remote", "--heads", "origin")

        # A failed PR is reported and leaves no branch behind, so the next run retries.
        record.record(self.root, report, gh)
        self.assertIn(["issue", "create"], calls)
        self.assertNotIn("update/", heads())

        fail_pr[0] = False
        self.assertFalse(record.record(self.root, report, gh))
        self.assertEqual(lock.load(self.root, "proton-pass"), [])  # main untouched
        self.assertIn("update/proton-pass-1.0", heads())

        report["results"] = [dict(base, auto=True, findings=[])]
        self.assertTrue(record.record(self.root, report, gh))
        self.assertIn("lock: accept", git(self.root, "log", "origin/main", "--oneline"))


@unittest.skipUnless(shutil.which("gpg"), "gpg required")
class BuildSite(unittest.TestCase):
    """Uses the same key script as setup.sh, then signs real repomd metadata."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.keydir = Path(cls.tmp.name) / "keys"
        script = f'source "{ROOT}/scripts/keys.sh"; make_keys "{cls.keydir}" "Test key"'
        subprocess.run(["bash", "-euo", "pipefail", "-c", script], check=True,
                       capture_output=True, env=dict(os.environ, KEY_PASSPHRASE=PASS))

    @classmethod
    def tearDownClass(cls):
        subprocess.run(["gpgconf", "--homedir", cls.keydir / "gnupg", "--kill", "all"])
        cls.tmp.cleanup()

    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        fpr, _ = keys.inspect_key(self.keydir / "repo.asc")
        self.root = make_root(self.t.name, ["proton-pass"], fpr)
        shutil.copy(self.keydir / "repo.asc", self.root / "keys")
        self.work = Path(self.t.name) / "work"
        self.tool = FakeTool()
        for v in ["1.0", "1.1", "1.2", "1.3"]:
            r = check_pass(self.root, self.work / "chk", [v], self.tool)
            lock.append(self.root, "proton-pass", r["entry"])

    def createrepo(self, args):
        """Minimal createrepo_c stand-in."""
        repo = Path(args[-1])
        (repo / "repodata").mkdir()
        pkgs = "".join(
            f'<package><name>proton-pass</name><version ver="{p.name.split("-")[2]}"/></package>'
            for p in repo.glob("*.rpm"))
        primary = gzip.compress(
            f'<metadata xmlns="http://linux.duke.edu/metadata/common">{pkgs}</metadata>'.encode())
        (repo / "repodata" / "primary.xml.gz").write_bytes(primary)
        (repo / "repodata" / "repomd.xml").write_text(
            '<repomd xmlns="http://linux.duke.edu/metadata/repo"><data type="primary">'
            f'<checksum>{hashlib.sha256(primary).hexdigest()}</checksum>'
            '<location href="repodata/primary.xml.gz"/></data></repomd>')

    def build(self):
        secret = (self.keydir / "ci-subkey.asc").read_text()
        return site.build(self.root, self.work, tool=self.tool, runner=self.createrepo,
                          downloader=downloader_for(b"", "proton-pass"),
                          signer_factory=lambda: keys.SigningHome(secret, PASS))

    def test_build_signs_retains_and_reuses(self):
        out = self.build()
        rpms = sorted(p.name for p in (out / "rpm" / "x86_64").glob("*.rpm"))
        self.assertEqual([r.split("-")[2] for r in rpms], ["1.1", "1.2", "1.3"])
        repodata = out / "rpm" / "x86_64" / "repodata"
        keys.verify_detached(out / "keys" / "repo.asc", repodata / "repomd.xml",
                             repodata / "repomd.xml.asc")
        self.assertIn("repo_gpgcheck=1", (out / "my-remote.repo").read_text())

        # Second run: the release store is used and nothing is signed twice.
        shutil.copytree(self.work / "new", self.work / "releases")
        self.tool.signed.clear()
        self.build()
        self.assertEqual(self.tool.signed, [])

        # An altered release asset is refused.
        victim = next((self.work / "releases").glob("*/*.rpm"))
        victim.write_bytes(victim.read_bytes() + b"x")
        with self.assertRaisesRegex(GateError, "altered"):
            self.build()

    def test_monitor_and_tampered_metadata(self):
        out = self.build()
        feed = fake_feed("proton-pass", ["1.3"])
        base = "https://me.github.io/r"

        def download(url, dest, hosts, limit=None):
            if url.startswith(base):
                shutil.copy(out / url.removeprefix(base + "/"), dest)
            else:
                Path(dest).write_bytes(feed)

        repo = {"base_url": base, "arch": "x86_64"}
        live = monitor.live_versions(self.root, repo, download)
        self.assertEqual(live, {"proton-pass": "1.3"})
        self.assertEqual(monitor.stale(self.root, live, 7, download), [])
        self.assertTrue(monitor.stale(self.root, {"proton-pass": "1.2"}, 7, download))
        with open(out / "rpm" / "x86_64" / "repodata" / "repomd.xml", "a") as fh:
            fh.write("<!-- x -->")
        with self.assertRaises(GateError):
            monitor.live_versions(self.root, repo, download)

    def test_wrong_fingerprint_refused(self):
        with self.assertRaisesRegex(GateError, "does not match"):
            keys.verify_pinned(self.root / "keys" / "repo.asc", "A" * 40)
        days = keys.days_until_expiry(self.root / "keys" / "repo.asc")
        self.assertTrue(700 < days <= 731, days)

    def test_release_store(self):
        calls = []
        first = releases.wanted(self.root)[0][2]

        def gh(args):
            calls.append(args[2:])
            if args[2] == "list":
                return json.dumps([{"tagName": first, "isDraft": True}])
            return ""

        releases.fetch(self.root, self.work, gh)      # incomplete draft is removed
        self.assertIn(["delete", first, "--yes"], calls)
        releases.finalize(self.root, gh)
        self.assertIn(["edit", first, "--draft=false"], calls)


class NothingToPublish(unittest.TestCase):
    def test_empty_lock_never_builds(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(tmp, ["proton-pass"])
            self.assertIsNone(site.build(root, Path(tmp) / "work"))
