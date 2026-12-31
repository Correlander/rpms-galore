"""Where new versions come from.

Every source answers the same question: what is the newest version, and where are its files?

    {"version": "1.2.3", "date": "2026-12-01",
     "rpm": {"url": "https://...", "sha512": "..."},
     "deb": {"url": "https://...", "sha512": "..."}}

A vendor may offer only one format, and may publish sha256 instead of sha512.
To support a new kind of vendor, add a function here and list it in SOURCES.
"""
import json
import os
import re
import subprocess
import urllib.request
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from fnmatch import fnmatch
from pathlib import Path
from urllib.parse import urlsplit

from .common import FORMATS, Problem, version_key

MAX_FILE = 2 * 1024**3  # GitHub's limit for one release file
SETTINGS = {
    "json": ({"url", "version", "files", "file_url"},
             {"list", "only", "date", "file_sha512", "file_sha256", "source_tag", "source_manifest"}),
    "github": ({"repo"}, set()),
    "link": (set(), set(FORMATS)),
    "script": ({"run"}, set()),
}


class HttpsOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.startswith("https://"):
            raise Problem(f"redirected to an insecure address: {newurl}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url, dest=None, headers=None):
    """Download over https. Returns the bytes, or saves them to dest."""
    if not url.startswith("https://"):
        raise Problem(f"not an https address: {url}")
    request = urllib.request.Request(url, headers={"User-Agent": "package-repository", **(headers or {})})
    try:
        with urllib.request.build_opener(HttpsOnly).open(request, timeout=60) as reply:
            if dest is None:
                return reply.read(20 * 1024**2)
            size = 0
            with open(dest, "wb") as out:
                while block := reply.read(1024**2):
                    size += len(block)
                    if size > MAX_FILE:
                        raise Problem(f"file is over 2 GB: {url}")
                    out.write(block)
    except OSError as exc:
        raise Problem(f"could not download {url}: {exc}") from exc


def follow(url):
    """Where a download link leads, and when that file was last changed."""
    if not url.startswith("https://"):
        raise Problem(f"not an https address: {url}")
    request = urllib.request.Request(url, headers={"User-Agent": "package-repository"})
    try:
        with urllib.request.build_opener(HttpsOnly).open(request, timeout=60) as reply:
            changed = reply.headers.get("Last-Modified")
            return reply.geturl(), parsedate_to_datetime(changed).isoformat() if changed else None
    except OSError as exc:
        raise Problem(f"could not open {url}: {exc}") from exc


def pick(package, files):
    """Choose one file per format from [(url, checksums)], by file name."""
    chosen = {}
    for fmt in FORMATS:
        pattern = package.get(fmt, {}).get("match", f"*.{fmt}")
        hits = [(u, c) for u, c in files if fnmatch(u.split("?")[0].rsplit("/", 1)[-1], pattern)]
        if len(hits) > 1:  # only matters if this turns out to be the version we want
            chosen[fmt] = {"unclear": f"{len(hits)} files match {pattern}; set match under [{fmt}]"}
        elif hits:
            chosen[fmt] = {"url": hits[0][0], **hits[0][1]}
    return chosen


def json_source(package):
    src = package["source"]
    data = json.loads(fetch(src["url"]))
    versions = data[src["list"]] if "list" in src else data
    for item in versions if isinstance(versions, list) else [versions]:
        if any(item.get(k) != v for k, v in src.get("only", {}).items()):
            continue
        files = [(f[src["file_url"]], {h: f[src[f"file_{h}"]] for h in ("sha512", "sha256")
                                       if f"file_{h}" in src}) for f in item[src["files"]]]
        yield {"version": item[src["version"]], "date": item[src["date"]] if "date" in src else None,
               **pick(package, files)}


def github_data(path):
    token = os.environ.get("GH_TOKEN")
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return json.loads(fetch(f"https://api.github.com/repos/{path}", headers=headers))


def github_source(package):
    repo = package["source"]["repo"]
    releases = github_data(f"{repo}/releases?per_page=20")
    for rel in releases:
        if rel["draft"] or rel["prerelease"]:
            continue
        files = []
        for asset in rel["assets"]:
            kind, _, value = (asset.get("digest") or "").partition(":")
            files.append((asset["browser_download_url"], {kind: value} if kind == "sha256" else {}))
        yield {"version": re.sub(r"^\D+", "", rel["tag_name"]), "date": rel["published_at"],
               **pick(package, files)}


def link_source(package):
    """A fixed "latest version" link. The version is read from the address it leads to."""
    answers = {}
    for fmt in FORMATS:
        if fmt in package["source"]:
            url, date = follow(package["source"][fmt])
            versions = re.findall(r"\d+(?:\.\d+)+", urlsplit(url).path)
            if not versions:
                raise Problem(f"no version number in {url}; use a script source instead")
            answer = answers.setdefault(versions[-1], {"version": versions[-1], "date": date})
            answer[fmt] = {"url": url}
    yield from answers.values()


def script_source(package):
    """Runs packages/<file> with no secrets. It prints the answer as JSON."""
    path = (package["folder"] / package["source"]["run"]).resolve()
    if package["folder"].resolve() not in path.parents:
        raise Problem("the script must be inside packages/")
    done = subprocess.run(["bash", path], capture_output=True, text=True, timeout=300,
                          env={"PATH": os.environ["PATH"], "HOME": "/tmp"})
    if done.returncode:
        raise Problem(f"{path.name} failed: {done.stderr.strip()[-1500:]}")
    yield json.loads(done.stdout)


SOURCES = {"json": json_source, "github": github_source, "link": link_source, "script": script_source}


def old_enough(date, wait_days, now):
    if not date:
        return True
    when = datetime.fromisoformat(date.replace("Z", "+00:00"))
    when = when if when.tzinfo else when.replace(tzinfo=timezone.utc)
    return now - when >= timedelta(days=wait_days)


def checksum(entry, may_be_missing=False):
    """(kind, value) of the strongest checksum the vendor gave us. (None, None) only if allowed."""
    for kind, length in (("sha512", 128), ("sha256", 64)):
        value = str(entry.get(kind) or "").lower()
        if re.fullmatch(rf"[0-9a-f]{{{length}}}", value):
            return kind, value
    if may_be_missing and not any(entry.get(kind) for kind in ("sha512", "sha256")):
        return None, None
    raise Problem(f"the vendor gives no usable checksum for {entry.get('url')}. If it never does, you can "
                  "accept that with allow_no_checksum = true under [source]")


def newest(package, settings, now=None):
    """The newest version that offers an enabled format and has waited long enough, or None."""
    src = package["source"]
    kind = src.get("type")
    if kind not in SOURCES:
        raise Problem(f"[source] type must be one of {', '.join(SOURCES)}")
    needed, optional = SETTINGS[kind]
    excluded = src.get("exclude", [])
    if not isinstance(excluded, list) or not all(isinstance(v, str) for v in excluded):
        raise Problem("exclude must be a list of version strings")
    given = set(src) - {"type", "allow_no_checksum", "exclude"}
    if needed - given or given - needed - optional:
        raise Problem(f"[source] is missing {sorted(needed - given)}, "
                      f"does not understand {sorted(given - needed - optional)}")
    now = now or datetime.now(timezone.utc)
    try:
        answers = list(SOURCES[kind](package))
        matching = [a for a in answers if any(f in a for f in settings.formats)]
        if not matching:
            raise Problem("no matching versions or files. Check match and the vendor feed")
        eligible = [a for a in matching if a["version"] not in excluded]
        if not eligible:
            return None
        ready = [a for a in eligible if old_enough(a.get("date"), settings.wait_days, now)]
        for answer in ready:
            if not re.fullmatch(r"[0-9][A-Za-z0-9._+~-]{0,60}", answer["version"]):
                raise Problem(f"unusual version number: {answer['version']!r}")
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise Problem(f"the vendor's data does not look as expected: {exc!r}") from exc
    best = max(ready, key=lambda a: version_key(a["version"]), default=None)
    for fmt in settings.formats:
        if best and "unclear" in best.get(fmt, {}):
            raise Problem(f"{best['version']}: {best[fmt]['unclear']}")
    return best


def key_file(package):
    return Path(package["folder"]) / f"{package['name']}.asc"


def source_code(package, version):
    """Resolve a versioned GitHub source tag and check its desktop package metadata."""
    src = package["source"]
    if "source_tag" not in src and "source_manifest" not in src:
        return ""
    if not src.get("source_tag") or not src.get("source_manifest"):
        raise Problem("set both source_tag and source_manifest")
    try:
        owner, repo, tag = src["source_tag"].replace("{version}", version).split("/", 2)
        base = f"{owner}/{repo}"
        ref = github_data(f"{base}/commits/{tag}")
        sha = ref["sha"]
        url = f"https://raw.githubusercontent.com/{base}/{sha}/"
        manifest = json.loads(fetch(url + src["source_manifest"]))
        if manifest["version"] != version or manifest["license"] != "GPL-3.0":
            raise Problem("source version or license changed. Check redistribution terms")
        if b"GNU GENERAL PUBLIC LICENSE" not in fetch(url + "LICENSE"):
            raise Problem("source license not found")
    except (KeyError, TypeError, ValueError) as exc:
        raise Problem(f"cannot confirm corresponding source for {version}") from exc
    return f"https://github.com/{base}/tree/{sha}"
