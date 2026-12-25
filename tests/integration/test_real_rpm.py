"""Real rpmbuild, rpmsign, createrepo_c and dnf. Run as root in docker/test.Dockerfile."""
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from rpmremote import check, config, inspect, keys, lock, monitor, rpmtool, site
from rpmremote.util import GateError
from tests.support import ROOT, make_root

PASS = "correct horse battery"
HAVE = all(shutil.which(t) for t in ("rpmbuild", "rpmsign", "createrepo_c", "dnf"))
if os.environ.get("REQUIRE_RPM") and not HAVE:
    raise RuntimeError("rpm tooling is required but missing")

SPEC = """
Name: demo
Version: %{ver}
Release: 1
Summary: test package
License: MIT
BuildArch: noarch
AutoReq: no
%if %{risky}
Obsoletes: something-else < 5
%endif
%description
test
%install
mkdir -p %{buildroot}/usr/bin %{buildroot}/usr/share/demo
echo '#!/bin/sh' > %{buildroot}/usr/bin/demo
echo data > "%{buildroot}/usr/share/demo/file with space"
%if %{risky}
%post
echo changed
%endif
%files
%if %{risky}
%attr(4755,root,root) %caps(cap_net_raw=p) /usr/bin/demo
%else
%attr(0755,root,root) /usr/bin/demo
%endif
/usr/share/demo
"""


@unittest.skipUnless(HAVE, "rpm tooling not installed")
class RealRpm(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.dir = Path(cls.tmp.name)
        (cls.dir / "demo.spec").write_text(SPEC)
        cls.v1 = cls.build_rpm("1.0", 0)
        cls.v1_1 = cls.build_rpm("1.1", 0)
        cls.v2 = cls.build_rpm("2.0", 1)
        env = dict(os.environ, KEY_PASSPHRASE=PASS)
        for name in ("mine", "other"):
            script = f'source "{ROOT}/scripts/keys.sh"; make_keys "{cls.dir / name}" "{name} key"'
            subprocess.run(["bash", "-euo", "pipefail", "-c", script], check=True, env=env,
                           capture_output=True)
        cls.public = cls.dir / "mine" / "repo.asc"
        cls.fpr = keys.inspect_key(cls.public)[0]
        cls.secret = (cls.dir / "mine" / "ci-subkey.asc").read_text()

    @classmethod
    def build_rpm(cls, ver, risky):
        top = cls.dir / f"build-{ver}"
        subprocess.run(["rpmbuild", "-bb", "--define", f"_topdir {top}", "--define", f"ver {ver}",
                        "--define", f"risky {risky}", cls.dir / "demo.spec"],
                       check=True, capture_output=True)
        return next((top / "RPMS").rglob("*.rpm"))

    def signed(self, source):
        target = self.dir / f"signed-{source.name}"
        shutil.copy(source, target)
        with keys.SigningHome(self.secret, PASS) as signer:
            rpmtool.sign(target, self.fpr, signer.env)
        return target

    def test_header_and_inspection_gates(self):
        self.assertEqual(rpmtool.header(self.v1)["name"], "demo")
        old = inspect.snapshot(rpmtool.raw_inspection(self.v1), "1.0")
        same = inspect.snapshot(rpmtool.raw_inspection(self.v1_1), "1.1")
        self.assertEqual(inspect.diff(old, same), [])
        new = inspect.snapshot(rpmtool.raw_inspection(self.v2), "2.0")
        report = "\n".join(inspect.diff(old, new))
        for expected in ("install scripts", "4755 /usr/bin/demo", "cap_net_raw", "something-else"):
            self.assertIn(expected, report)

    def test_signatures(self):
        good = self.signed(self.v1)
        rpmtool.verify_signature(good, self.public)
        with self.assertRaises(GateError):
            rpmtool.verify_signature(good, self.dir / "other" / "repo.asc")
        with self.assertRaises(GateError):
            rpmtool.verify_signature(self.v1, self.public)  # unsigned
        bad = self.dir / "tampered.rpm"
        data = bytearray(good.read_bytes())
        data[-20] ^= 1
        bad.write_bytes(data)
        with self.assertRaises(GateError):
            rpmtool.verify_signature(bad, self.public)

    def test_end_to_end_with_dnf(self):
        """Accept 1.0, install it, accept 1.1, upgrade to it, then refuse tampered metadata."""
        root = make_root(self.dir, [], self.fpr)
        shutil.copy(self.public, root / "keys" / "repo.asc")
        toml = (ROOT / "packages" / "proton-pass.toml").read_text()
        for a, b in (('name = "proton-pass"', 'name = "demo"'), ('"x86_64"', '"noarch"'),
                     ("enabled = false", "enabled = true")):
            toml = toml.replace(a, b)
        (root / "packages" / "demo.toml").write_text(toml)
        pkg = config.load_packages(root)[0]
        offered = {"1.0": self.v1}

        def download(url, dest, hosts, limit=None):
            if url.endswith(".json"):
                Path(dest).write_text(json.dumps({"Releases": [{
                    "CategoryName": "Stable", "Version": v, "ReleaseDate": "2026-01-01",
                    "RolloutPercentage": 1, "File": [{
                        "Url": f"https://proton.me/demo-{v}.rpm",
                        "Sha512CheckSum": hashlib.sha512(p.read_bytes()).hexdigest()}]}
                    for v, p in offered.items()]}))
            else:
                version = url.rsplit("-", 1)[1].removesuffix(".rpm")
                Path(dest).write_bytes(offered[version].read_bytes())

        def publish():
            result = check.check_package(root, pkg, self.dir / "chk", downloader=download)
            lock.append(root, "demo", result["entry"])
            built = site.build(root, self.dir / "work", downloader=download,
                               signer_factory=lambda: keys.SigningHome(self.secret, PASS))
            shutil.copytree(self.dir / "work" / "new", self.dir / "work" / "releases",
                            dirs_exist_ok=True)
            return built

        out = publish()
        repo_dir = out / "rpm" / "x86_64"
        reposdir = self.dir / "repos.d"
        reposdir.mkdir()
        (reposdir / "it.repo").write_text(
            f"[it]\nname=it\nbaseurl=file://{repo_dir}\nenabled=1\ngpgcheck=1\nrepo_gpgcheck=1\n"
            f"gpgkey=file://{out}/keys/repo.asc\nskip_if_unavailable=0\n")
        dnf = ["dnf", "-y", "--refresh", f"--setopt=reposdir={reposdir}",
               f"--setopt=cachedir={self.dir}/cache"]
        self.addCleanup(subprocess.run, ["rpm", "-e", "--nodeps", "demo"], capture_output=True)

        def installed():
            return subprocess.run(["rpm", "-q", "--qf", "%{VERSION}", "demo"],
                                  capture_output=True, text=True).stdout

        subprocess.run([*dnf, "install", "demo"], check=True)
        self.assertEqual(installed(), "1.0")

        offered["1.1"] = self.v1_1
        publish()
        subprocess.run([*dnf, "upgrade", "demo"], check=True)
        self.assertEqual(installed(), "1.1")

        base = "https://me.github.io/r"
        live = monitor.live_versions(root, {"base_url": base, "arch": "x86_64"}, lambda u, d, h, limit:
                                     shutil.copy(out / u.removeprefix(base + "/"), d))
        self.assertEqual(live, {"demo": "1.1"})

        with open(repo_dir / "repodata" / "repomd.xml", "a") as fh:
            fh.write("<!-- tampered -->")
        self.assertNotEqual(subprocess.run([*dnf, "makecache"], capture_output=True).returncode, 0)
