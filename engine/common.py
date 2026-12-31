"""Settings, package files, and the GitHub Releases that store every package."""
import hashlib
import json
import os
import re
import subprocess
import tomllib
from pathlib import Path

FORMATS = ("rpm", "deb")
RECORD = "release.json"  # stored in every package release; says what is in it and where it came from


class Problem(Exception):
    """Something is wrong with one package. Its message is shown to the owner."""


def run(*args, **kwargs):
    done = subprocess.run([str(a) for a in args], capture_output=True, text=True, **kwargs)
    if done.returncode:
        raise Problem(f"{args[0]} failed: {(done.stderr or done.stdout).strip()[-1500:]}")
    return done.stdout


def file_hash(path, kind="sha256"):
    with open(path, "rb") as fh:
        return hashlib.file_digest(fh, kind).hexdigest()


def version_key(version):
    """Sort key: 1.10 is newer than 1.9."""
    return [(1, int(p), "") if p.isdigit() else (0, 0, p)
            for p in re.findall(r"\d+|[a-z]+", version.lower())]


def real_name(package, fmt):
    """What dnf or apt calls it: the file name in packages/, unless [rpm] or [deb] sets another."""
    return package.get(fmt, {}).get("name", package["name"])


class Settings:
    """Read from the repository's Actions variables. Everything has a default."""

    def __init__(self, env=os.environ):
        def switch(name):
            value = (env.get(name) or "true").strip().lower()
            if value not in ("true", "false"):
                raise SystemExit(f"{name} must be true or false, not {value!r}")
            return value == "true"

        def number(name, default, least):
            value = (env.get(name) or str(default)).strip()
            if not value.isdigit() or int(value) < least:
                raise SystemExit(f"{name} must be a whole number, {least} or more")
            return int(value)

        self.formats = [f for f, on in (("rpm", switch("PUBLISH_RPM")),
                                        ("deb", switch("PUBLISH_APT"))) if on]
        if not self.formats:
            raise SystemExit("PUBLISH_RPM and PUBLISH_APT are both off, so there is nothing to do")
        self.wait_days = 0 if env.get("SKIP_WAIT") == "true" else number("WAIT_DAYS", 3, 0)
        self.keep = number("KEEP_VERSIONS", 3, 1)


def load_packages(folder):
    """Every .toml file in a folder."""
    found = {}
    for path in sorted(Path(folder).glob("*.toml")):
        if not re.fullmatch(r"[a-z0-9][a-z0-9.+-]*", path.stem):
            raise SystemExit(f"{path}: use lower-case letters, digits, dots and dashes")
        try:
            data = tomllib.loads(path.read_text())
        except tomllib.TOMLDecodeError as exc:
            raise SystemExit(f"{path}: {exc}") from exc
        unknown = set(data) - {"source", "legacy", *FORMATS}
        if unknown or "source" not in data:
            raise SystemExit(f"{path}: needs [source]. "
                             f"Not understood: {sorted(unknown)}")
        for fmt in FORMATS:
            extra = set(data.get(fmt, {})) - {"match", "name", *(["signed_by"] if fmt == "rpm" else [])}
            if extra:
                raise SystemExit(f"{path}: [{fmt}] has unknown settings {sorted(extra)}")
        found[path.stem] = dict(data, name=path.stem, folder=path.parent)
    for fmt in FORMATS:
        names = [real_name(p, fmt) for p in found.values()]
        twice = sorted({n for n in names if names.count(n) > 1})
        if twice:
            raise SystemExit(f"two files in {folder} claim the same {fmt}: {twice}")
    return list(found.values())


class GitHub:
    """Package storage: one release per package version. Uses the gh command."""

    def __init__(self, repo):
        self.repo = repo
        self.url = f"https://github.com/{repo}/releases/download"

    def releases(self):
        pages = json.loads(run("gh", "api", "--paginate", "--slurp",
                               f"repos/{self.repo}/releases?per_page=100"))
        return {r["tag_name"]: {"pending": r["prerelease"],
                                "assets": {a["name"] for a in r["assets"]}}
                for page in pages for r in page if not r["draft"]}

    def download(self, tag, name, folder):
        Path(folder).mkdir(parents=True, exist_ok=True)
        run("gh", "release", "download", tag, "-R", self.repo, "-p", name, "-D", folder, "--clobber")
        return Path(folder) / name

    def upload(self, tag, files, title, notes):
        # gh creates a draft, attaches every file, then publishes it.
        run("gh", "release", "create", tag, "-R", self.repo, "--prerelease",
            "--title", title, "--notes", notes, *files)

    def markdown(self, text):
        page = run("gh", "api", "markdown", "-f", "mode=markdown", "-f", f"text={text}")
        return page.replace('id="user-content-', 'id="')  # so that links to a section work


def published(store, releases, package, signer=None):
    """Only the signer can authorize a record for inclusion in a new index."""
    name = package["name"]
    out = []
    for tag, info in releases.items():
        if not tag.startswith(name + "-") or RECORD not in info["assets"]:
            continue
        if not re.fullmatch(r"[A-Za-z0-9._+~-]+", tag):
            raise Problem(f"unexpected release tag: {tag!r}")
        folder = Path("work/records") / tag
        path = store.download(tag, RECORD, folder)
        record = json.loads(path.read_text())
        if record["name"] != name:
            continue
        if signer:
            if RECORD + ".asc" in info["assets"]:
                signer.verify(path, store.download(tag, RECORD + ".asc", folder))
            elif package.get("legacy", {}).get(tag) != file_hash(path):
                raise Problem(f"{tag}: missing trusted signature or legacy digest")
        if record.get("tag", f"{name}-{record['version']}") != tag:
            raise Problem(f"{tag}: wrong release record")
        if record["version"] not in package["source"].get("exclude", []):
            out.append(dict(record, tag=tag))
    return sorted(out, key=lambda r: version_key(r["version"]), reverse=True)


def output(**values):
    """Pass values to later workflow steps."""
    for key, value in values.items():
        print(f"{key}={value}")
        if os.environ.get("GITHUB_OUTPUT"):
            with open(os.environ["GITHUB_OUTPUT"], "a") as fh:
                fh.write(f"{key}={value}\n")
