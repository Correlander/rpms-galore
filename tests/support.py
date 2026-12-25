"""Fakes so the pipeline can be tested without rpm installed."""
import hashlib
import json
import shutil
from pathlib import Path

from rpmremote import config

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"

# A pristine config, so the tests still pass after setup.sh has edited config/repo.toml.
REPO_TOML = """id = "my-remote"
name = "My RPM remote"
base_url = "https://me.github.io/r"
key_fingerprint = "{fpr}"
arch = "x86_64"
retain = 3
max_site_mb = 900
signing_epoch = 1
"""


def package(name, **changes):
    cfg = config.load_toml(ROOT / "packages" / f"{name}.toml")
    cfg.update({"enabled": True, "blocked_versions": [], "cooldown_days": 3,
                "auto_publish": name == "proton-mail"})
    cfg.update(changes)
    return cfg


def fixture(name):
    return (FIXTURES / f"{name}.json").read_bytes()


def payload(name, version):
    return f"{name} {version}".encode()


def fake_feed(name, versions):
    """A feed whose hashes match payload()."""
    return json.dumps({"Releases": [{
        "CategoryName": "Stable", "Version": v, "ReleaseDate": "2026-01-01T00:00:00Z",
        "RolloutPercentage": 1,
        "File": [{"Url": f"https://proton.me/{name}-{v}.rpm",
                  "Sha512CheckSum": hashlib.sha512(payload(name, v)).hexdigest()}]}
        for v in versions]}).encode()


def downloader_for(feed_bytes, name):
    def download(url, dest, hosts, limit=None):
        if url.endswith(".json"):
            data = feed_bytes
        else:
            data = payload(name, url.rsplit("-", 1)[1].removesuffix(".rpm"))
        Path(dest).write_bytes(data)
        return dest
    return download


class FakeTool:
    """Stands in for rpmtool. A 'package' is the bytes b'<name> <version>'."""

    def __init__(self):
        self.scripts = "postinstall scriptlet:\necho hi\n"
        self.signed = []

    def header(self, path):
        name, version = Path(path).read_bytes().decode().split("\n")[0].split()
        return {"name": name, "epoch": "0", "version": version, "release": "1", "arch": "x86_64"}

    def filename(self, h):
        return f"{h['name']}-{h['version']}-{h['release']}.{h['arch']}.rpm"

    def raw_inspection(self, path):
        return {"scripts": self.scripts, "files": [["100755", "/usr/bin/demo"]], "caps": [],
                "provides": ["demo"], "obsoletes": [], "conflicts": []}

    def verify_signature(self, path, key):
        pass

    def sign(self, path, fingerprint, env):
        with open(path, "ab") as fh:
            fh.write(b"\nsigned")
        self.signed.append(Path(path).name)


def make_root(tmp, names, fpr=""):
    root = Path(tmp) / "repo"
    for d in ("config", "packages", "lock", "keys/vendor"):
        (root / d).mkdir(parents=True, exist_ok=True)
    (root / "config" / "repo.toml").write_text(REPO_TOML.format(fpr=fpr))
    for n in names:
        text = (ROOT / "packages" / f"{n}.toml").read_text()
        (root / "packages" / f"{n}.toml").write_text(
            text.replace("enabled = false", "enabled = true"))
    shutil.copy(ROOT / ".gitignore", root)
    return root
