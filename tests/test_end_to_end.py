"""A made-up app, real rpm/deb/gpg tools, and real dnf and apt in containers.

GitHub Releases is replaced by a local folder served over http.
"""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from engine import find, publish, sources
from engine.common import Problem, Settings, file_hash, load_packages
from engine.try_new import try_new
from tests.support import FolderStore, serve, test_signer

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ("rpmbuild", "rpmsign", "createrepo_c", "dpkg-deb", "apt-ftparchive", "docker", "gpg")

SPEC = """Name: %{app}
Version: %{ver}
Release: 1
Summary: demo
License: MIT
BuildArch: noarch
%{?needs:Requires: %{needs}}
%description
demo
%install
mkdir -p %{buildroot}/usr/share/%{app}
echo %{ver} > %{buildroot}/usr/share/%{app}/version
%post
echo hello
%files
/usr/share/%{app}
"""


def sh(*args, **kwargs):
    subprocess.run([str(a) for a in args], check=True, **kwargs)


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

        self.store = FolderStore(self.dir / "releases", serve(self.dir / "releases"))
        self.signer = test_signer(self.dir / "gnupg", "pw")  # older setups have a passphrase
        self.addCleanup(self.signer.close)

        def fetch(url, dest=None, headers=None):
            shutil.copy(self.dir / "vendor" / url.rsplit("/", 1)[-1], dest)
        patch = mock.patch.object(sources, "fetch", fetch)
        patch.start()
        self.addCleanup(patch.stop)

    def vendor_releases(self, version, app="demo", name=None, rpm_needs=None, deb_needs=None):
        """name: what the package calls itself. needs: something it requires, to make it fail to install."""
        name = name or app
        (self.dir / "demo.spec").write_text(SPEC)
        needs = ("--define", f"needs {rpm_needs}") if rpm_needs else ()
        sh("rpmbuild", "-bb", "--define", f"_topdir {self.dir}/rb", "--define", f"ver {version}",
           "--define", f"app {name}", *needs, self.dir / "demo.spec", capture_output=True)
        rpm = self.dir / f"vendor/{app}-{version}.rpm"
        shutil.copy(next((self.dir / "rb/RPMS").rglob(f"{name}-{version}-*.rpm")), rpm)
        tree = self.dir / f"deb-{app}-{version}"
        (tree / "DEBIAN").mkdir(parents=True, exist_ok=True)
        (tree / "DEBIAN/control").write_text(
            f"Package: {name}\nVersion: {version}\nArchitecture: all\nMaintainer: t <t@example.com>\n"
            + (f"Depends: {deb_needs}\n" if deb_needs else "") + "Description: t\n")
        deb = self.dir / f"vendor/{app}-{version}.deb"
        sh("dpkg-deb", "--root-owner-group", "-b", tree, deb, capture_output=True)
        self.answer(version, rpm, deb, app)

    def answer(self, version, rpm, deb, app="demo"):
        files = {p.suffix[1:]: {"url": f"https://vendor.example/{p.name}", "sha512": file_hash(p, "sha512")}
                 for p in (rpm, deb)}
        toml = self.dir / f"packages/{app}.toml"
        if not toml.exists():
            toml.write_text(f'[source]\ntype = "script"\nrun = "{app}.sh"\n')
        toml.with_suffix(".sh").write_text(
            "cat <<'END'\n" + json.dumps({"version": version, **files}) + "\nEND\n")

    def find(self, **env):
        """Returns (summary, apps with a problem, something is new, something is unfinished)."""
        settings = Settings(env)
        return find.run(settings, self.store, load_packages(self.dir / "packages"))

    def update(self, left_out=(), **env):
        summary, errors, *wanted = self.find(**env)
        self.assertEqual((errors, any(wanted)), ([], True), summary)
        settings = Settings(env)
        names, tags = publish.build(settings, self.store, load_packages(self.dir / "packages"),
                                    self.signer, "my-packages", "https://me.github.io/my-packages/", left_out)
        if names.get("deb"):
            shutil.copytree("work/apt", self.dir / "releases/apt-next", dirs_exist_ok=True)
        return names, tags

    def check(self, fmt, *names):
        done = subprocess.run(["bash", ROOT / "engine/check_site.sh", fmt, "work/site", *names],
                              capture_output=True, text=True)
        return done.returncode, done.stdout + done.stderr

    def test_new_version_switches_and_checks(self):
        # RPM only, then APT is switched on: a second immutable release adds the deb.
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
        self.assertEqual(self.find()[2:], (False, True))
        self.store.pending.clear()
        self.assertEqual(self.find()[2:], (False, False))

        # An update that the vendor signed, read by real package managers with signature checks on.
        self.vendor_releases("1.10")
        vendor = test_signer(self.dir / "vendor-key")
        self.addCleanup(vendor.close)
        rpm_1_10, deb_1_10 = self.dir / "vendor/demo-1.10.rpm", self.dir / "vendor/demo-1.10.deb"
        vendor.sign_rpm(rpm_1_10)
        self.answer("1.10", rpm_1_10, deb_1_10)
        self.update()
        for fmt in ("rpm", "deb"):
            code, log = self.check(fmt, "demo")
            self.assertEqual(code, 0, log)
            self.assertIn("1.10", log)

        # Existing clients can upgrade from the retained version with signature checks enabled.
        docker = ["docker", "run", "--rm", "--network", "host", "-v", f"{self.dir}/work/site:/site:ro"]
        sh(*docker, "fedora:latest", "bash", "-euc", """
            sed -e "s|^baseurl=.*|baseurl=file:///site/rpm/x86_64/|" \
                -e "s|^gpgkey=.*|gpgkey=file:///site/keys/repo.asc|" /site/*.repo >/etc/yum.repos.d/demo.repo
            dnf -y --repo=my-packages install demo-1.0-1
            dnf -y --repo=my-packages upgrade demo
            test "$(rpm -q --qf '%{VERSION}' demo)" = 1.10
        """)
        sh(*docker, "debian:stable", "bash", "-euc", """
            sed "s|^Suites:.*|Suites: apt-next/|" /site/*.sources >/etc/apt/sources.list.d/demo.sources
            repo() { apt-get -o Dir::Etc::sourcelist=/etc/apt/sources.list.d/demo.sources -o Dir::Etc::sourceparts=- "$@"; }
            repo update
            repo -y install demo=1.0
            repo -y --only-upgrade install demo
            dpkg -s demo | grep -Fx "Version: 1.10"
        """)

        # Every guide became a page, and links between them still work.
        for guide in (ROOT / "docs").glob("*.md"):
            page = Path(f"work/site/{guide.stem}.html").read_text()
            self.assertNotIn("](../", page)
            for link in publish.re.findall(r"\]\(([a-z-]+\.\w+)", page):
                self.assertTrue(Path("work/site", link).exists(), link)

        # Tampered indexes are refused.
        with open("work/site/rpm/x86_64/repodata/repomd.xml", "a") as fh:
            fh.write("<!-- x -->")
        listing = self.dir / "releases/apt-next/InRelease"
        listing.write_text(listing.read_text().replace("Label: my", "Label: xy"))
        for fmt in ("rpm", "deb"):
            self.assertNotEqual(self.check(fmt, "demo")[0], 0, fmt)

        # So is a stored package that somebody altered.
        rpm.write_bytes(rpm.read_bytes() + b"x")
        with self.assertRaisesRegex(Problem, "altered"):
            publish.fill_pool(self.store, self.store.releases(), load_packages("packages"),
                              Settings({}), {}, Path("work/pool2"), self.signer)

    def test_empty_indexes_and_record_signatures(self):
        self.vendor_releases("1.0")
        names, _ = self.update(PUBLISH_RPM="false")
        self.assertEqual(names, {"deb": ["demo"]})
        self.assertFalse(Path("work/site/my-packages.repo").exists())
        self.assertEqual(self.check("rpm")[0], 0)
        code, log = self.check("deb", "demo")
        self.assertEqual(code, 0, log)
        self.store.pending.clear()
        self.update()
        self.store.pending.clear()
        note = self.dir / "releases/demo-1.0/release.json"
        note.write_text(note.read_text() + " ")
        self.find()
        with self.assertRaisesRegex(Problem, "gpgv"):
            publish.build(Settings({}), self.store, load_packages("packages"), self.signer,
                          "my-packages", "https://example.org")

        Path("packages/demo.toml").unlink()
        self.find()
        names, _ = publish.build(Settings({}), self.store, [], self.signer, "my-packages", "https://example.org")
        self.assertEqual(names, {"rpm": [], "deb": []})
        self.assertEqual(Path("work/apt/Packages").read_bytes(), b"")
        self.assertTrue(Path("work/apt/InRelease").is_file())
        self.assertTrue(Path("work/site/rpm/x86_64/repodata/repomd.xml.asc").is_file())

    def test_only_what_does_not_install_is_left_out(self):
        for app in ("demo", "other"):
            self.vendor_releases("1.0", app)
        self.update()
        self.store.pending.clear()

        # Both have an update, but one RPM cannot be installed.
        self.vendor_releases("1.1", "demo")
        self.vendor_releases("1.1", "other", rpm_needs="no-such-thing")
        self.find()
        installed, left_out = try_new()
        self.assertEqual((installed, left_out), (3, ["other-1.1:rpm"]))
        names, tags = self.update(left_out, KEEP_VERSIONS="1")
        self.assertEqual(names, {"rpm": ["demo", "other"], "deb": ["demo", "other"]})
        self.assertEqual(tags, ["demo-1.1", "other-1.1"])
        code, log = self.check("rpm", "demo", "other")  # the last good version is still there
        self.assertEqual(code, 0, log)
        self.assertIn("demo-1.1-1", log)
        self.assertIn("other-1.0-1", log)
        code, log = self.check("deb", "demo", "other")
        self.assertEqual(code, 0, log)
        self.assertIn("other_1.1", log)

        # The next run tries it again. An app with nothing that installs is not stored at all.
        self.store.pending.clear()
        self.assertIn("new: 1.1 (rpm)", self.find()[0])
        self.vendor_releases("1.2", "other", rpm_needs="no-such-thing", deb_needs="no-such-thing")
        self.find()
        self.assertEqual(try_new(), (0, ["other-1.2:rpm", "other-1.2:deb"]))
        self.assertEqual(self.update(["other-1.2:rpm", "other-1.2:deb"]), (names, []))
        self.assertFalse((self.dir / "releases/other-1.2").exists())

    def test_problems_are_caught(self):
        self.vendor_releases("1.0")
        self.update()
        self.store.pending.clear()
        # The vendor swaps the file of a version we already have.
        rpm, deb = self.dir / "vendor/demo-1.0.rpm", self.dir / "vendor/demo-1.0.deb"
        shutil.copy(deb, rpm)
        self.answer("1.0", rpm, deb)
        summary, *rest = self.find()
        self.assertIn("ALERT", summary)
        self.assertEqual(rest, [["demo"], False, False])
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
