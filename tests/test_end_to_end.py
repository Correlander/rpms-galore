"""A made-up app, real rpm/deb/gpg tools, and real dnf and apt in containers.

GitHub Releases is replaced by a local folder served over http.
"""
import functools
import json
import os
import shutil
import subprocess
import tempfile
import threading
import unittest
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from engine import find, publish, sources
from engine.common import Problem, Settings, file_hash, load_packages
from engine.formats import Signer

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ("rpmbuild", "rpmsign", "createrepo_c", "dpkg-deb", "apt-ftparchive", "docker", "gpg")

SPEC = """Name: demo
Version: %{ver}
Release: 1
Summary: demo
License: MIT
BuildArch: noarch
%description
demo
%install
mkdir -p %{buildroot}/usr/share/demo
echo %{ver} > %{buildroot}/usr/share/demo/version
%post
echo hello
%files
/usr/share/demo
"""


class FolderStore:
    def __init__(self, folder, url):
        self.folder, self.url, self.pending = Path(folder), url, set()

    def releases(self):
        return {d.name: {"pending": d.name in self.pending, "assets": {f.name for f in d.iterdir()}}
                for d in self.folder.iterdir()}

    def download(self, tag, name, folder):
        Path(folder).mkdir(parents=True, exist_ok=True)
        return Path(shutil.copy(self.folder / tag / name, folder))

    def upload(self, tag, files, title, notes, exists):
        (self.folder / tag).mkdir(exist_ok=True)
        if not exists:
            self.pending.add(tag)
        for f in files:
            shutil.copy(f, self.folder / tag)


def sh(*args, **kwargs):
    subprocess.run([str(a) for a in args], check=True, **kwargs)


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


@unittest.skipUnless(os.environ.get("CI") or all(map(shutil.which, TOOLS)), "needs Linux packaging tools")
class EndToEnd(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.dir)
        for name in ("vendor", "releases", "packages"):
            (self.dir / name).mkdir()
        (self.dir / "packages/demo.toml").write_text('[source]\ntype = "script"\nrun = "demo.sh"\n')

        server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=self.dir / "releases"))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        self.store = FolderStore(self.dir / "releases", f"http://127.0.0.1:{server.server_port}")

        # The same command the README gives, plus a passphrase variant like older setups have.
        home = self.dir / "gnupg"
        home.mkdir(mode=0o700)
        sh("gpg", "--homedir", home, "--batch", "--pinentry-mode", "loopback", "--passphrase", "pw",
           "--quick-gen-key", "test", "rsa4096", "sign", "never", capture_output=True)
        secret = subprocess.run(["gpg", "--homedir", home, "--batch", "--pinentry-mode", "loopback",
                                 "--passphrase", "pw", "--armor", "--export-secret-keys"],
                                check=True, capture_output=True, text=True).stdout
        self.addCleanup(subprocess.run, ["gpgconf", "--homedir", str(home), "--kill", "all"])
        self.signer = Signer(secret, "pw")
        self.addCleanup(self.signer.close)

        def fetch(url, dest=None, headers=None):
            shutil.copy(self.dir / "vendor" / url.rsplit("/", 1)[-1], dest)
        patch = mock.patch.object(sources, "fetch", fetch)
        patch.start()
        self.addCleanup(patch.stop)

    def vendor_releases(self, version, name="demo"):
        (self.dir / "demo.spec").write_text(SPEC.replace("Name: demo", f"Name: {name}"))
        sh("rpmbuild", "-bb", "--define", f"_topdir {self.dir}/rb", "--define", f"ver {version}",
           self.dir / "demo.spec", capture_output=True)
        rpm = self.dir / f"vendor/demo-{version}.rpm"
        shutil.copy(next((self.dir / "rb/RPMS").rglob(f"{name}-{version}-*.rpm")), rpm)
        tree = self.dir / f"deb-{version}"
        (tree / "DEBIAN").mkdir(parents=True, exist_ok=True)
        (tree / "DEBIAN/control").write_text(
            f"Package: {name}\nVersion: {version}\nArchitecture: all\nMaintainer: t <t@example.com>\nDescription: t\n")
        deb = self.dir / f"vendor/demo-{version}.deb"
        sh("dpkg-deb", "--root-owner-group", "-b", tree, deb, capture_output=True)
        self.answer(version, rpm, deb)

    def answer(self, version, rpm, deb):
        files = {p.suffix[1:]: {"url": f"https://vendor.example/{p.name}", "sha512": file_hash(p, "sha512")}
                 for p in (rpm, deb)}
        (self.dir / "packages/demo.sh").write_text(
            "cat <<'END'\n" + json.dumps({"version": version, **files}) + "\nEND\n")

    def find(self, **env):
        settings = Settings(env)
        return find.run(settings, self.store, load_packages(self.dir / "packages", settings))

    def update(self, **env):
        summary, errors, wanted = self.find(**env)
        self.assertEqual((errors, wanted), ([], True), summary)
        settings = Settings(env)
        names, tags = publish.build(settings, self.store, load_packages(self.dir / "packages", settings),
                                    self.signer, "my-packages", "https://me.github.io/my-packages/")
        if names.get("deb"):
            shutil.copytree("work/apt", self.dir / "releases/apt-next", dirs_exist_ok=True)
        return names, tags

    def install(self, fmt):
        done = subprocess.run(["bash", ROOT / "engine/try_install.sh", fmt, "work/site", "demo"],
                              capture_output=True, text=True)
        return done.returncode, done.stdout + done.stderr

    def test_new_version_switches_and_installs(self):
        # RPM only, then APT is switched on: the same release gains the deb.
        self.vendor_releases("1.0")
        names, tags = self.update(PUBLISH_APT="false")
        self.assertEqual((names, tags), ({"rpm": ["demo"]}, ["demo-1.0"]))
        self.assertFalse(Path("work/site/my-packages.sources").exists())
        rpm = next((self.dir / "releases/demo-1.0").glob("*.rpm"))
        before = file_hash(rpm)
        names, _ = self.update()
        self.assertEqual(names, {"rpm": ["demo"], "deb": ["demo"]})
        self.assertEqual(file_hash(rpm), before)  # a published file is never touched again

        # Not live until promoted, then nothing is left to do.
        self.assertTrue(self.find()[2])
        self.store.pending.clear()
        self.assertFalse(self.find()[2])

        # An update, installed by real package managers with signature checks on.
        self.vendor_releases("1.10")
        self.update()
        for fmt in ("rpm", "deb"):
            code, log = self.install(fmt)
            self.assertEqual(code, 0, log)
            self.assertIn("1.10", log)

        # Tampered indexes are refused.
        with open("work/site/rpm/x86_64/repodata/repomd.xml", "a") as fh:
            fh.write("<!-- x -->")
        listing = self.dir / "releases/apt-next/InRelease"
        listing.write_text(listing.read_text().replace("Label: my", "Label: xy"))
        for fmt in ("rpm", "deb"):
            self.assertNotEqual(self.install(fmt)[0], 0, fmt)

        # So is a stored package that somebody altered.
        rpm.write_bytes(rpm.read_bytes() + b"x")
        with self.assertRaisesRegex(Problem, "altered"):
            publish.fill_pool(self.store, self.store.releases(), load_packages("packages", Settings({})),
                              Settings({}), {}, Path("work/pool2"))

    def test_problems_are_caught(self):
        self.vendor_releases("1.0")
        self.update()
        self.store.pending.clear()
        # The vendor swaps the file of a version we already have.
        rpm, deb = self.dir / "vendor/demo-1.0.rpm", self.dir / "vendor/demo-1.0.deb"
        shutil.copy(deb, rpm)
        self.answer("1.0", rpm, deb)
        summary, errors, wanted = self.find()
        self.assertIn("ALERT", summary)
        self.assertEqual((errors, wanted), (["demo"], False))
        # The download does not match the checksum.
        self.vendor_releases("1.1")
        (self.dir / "vendor/demo-1.1.rpm").write_bytes(b"junk")
        self.assertIn("does not match", self.find()[0])
        # The package is really something else.
        self.vendor_releases("1.2", name="sudo")
        self.assertIn("really called 'sudo'", self.find()[0])
        self.assertEqual([p.name for p in Path("work/new").iterdir()], ["plan.json"])
        # A vendor signature is required but missing.
        self.vendor_releases("1.3")
        with open("packages/demo.toml", "a") as fh:
            fh.write(f'\n[rpm]\nsigned_by = "{self.signer.fingerprint}"\n')
        shutil.copy(self.signer.public, "packages/demo.asc")
        self.assertIn("signature is missing", self.find()[0])
