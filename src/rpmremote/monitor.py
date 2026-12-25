"""Outside-in health check: is the live repository signed, and is it keeping up?"""
import gzip
import tempfile
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

from . import config, feed, fetch, keys
from .check import fetch_feed
from .rpmver import vercmp, version_key
from .util import GateError, digest

NS = {"r": "http://linux.duke.edu/metadata/repo", "c": "http://linux.duke.edu/metadata/common"}


def fetch_repomd(root, repo, tmp, downloader=fetch.download):
    base = f"{repo['base_url'].rstrip('/')}/rpm/{repo['arch']}"
    hosts = [urlsplit(base).hostname]
    repomd, sig = Path(tmp) / "repomd.xml", Path(tmp) / "repomd.xml.asc"
    downloader(f"{base}/repodata/repomd.xml", repomd, hosts, limit=fetch.MAX_FEED)
    downloader(f"{base}/repodata/repomd.xml.asc", sig, hosts, limit=fetch.MAX_FEED)
    keys.verify_detached(Path(root) / "keys" / "repo.asc", repomd, sig)
    return base, hosts, repomd


def live_versions(root, repo, downloader=fetch.download):
    with tempfile.TemporaryDirectory() as tmp:
        base, hosts, repomd = fetch_repomd(root, repo, tmp, downloader)
        data = ET.parse(repomd).getroot().find("r:data[@type='primary']", NS)
        href = data.find("r:location", NS).get("href")
        primary = Path(tmp) / "primary.xml.gz"
        downloader(f"{base}/{href}", primary, hosts, limit=50 * 1024 * 1024)
        if digest(primary) != data.find("r:checksum", NS).text:
            raise GateError("primary metadata does not match signed repomd.xml")
        with gzip.open(primary) as fh:
            tree = ET.parse(fh).getroot()
    out = {}
    for p in tree.findall("c:package", NS):
        name = p.find("c:name", NS).text
        out.setdefault(name, []).append(p.find("c:version", NS).get("ver"))
    return {n: max(v, key=version_key) for n, v in out.items()}


def stale(root, live, grace_days, downloader=fetch.download):
    problems = []
    then = datetime.now(timezone.utc) - timedelta(days=grace_days)
    for pkg in config.load_packages(root):
        with tempfile.TemporaryDirectory() as tmp:
            releases = feed.parse(fetch_feed(pkg, tmp, downloader), pkg)
        expected = feed.select(releases, pkg, then)
        if expected is None:
            continue
        have = live.get(pkg["name"])
        if have is None or vercmp(have, expected["version"]) < 0:
            problems.append(f"{pkg['name']}: live {have}, vendor has {expected['version']}")
    return problems


def verify_live(root, site, attempts=30, delay=30):
    """After deploy: wait for the CDN to serve exactly the metadata we built."""
    repo = config.load_repo(root)
    built = digest(Path(site) / "rpm" / repo["arch"] / "repodata" / "repomd.xml")
    error = "live metadata still differs from the build"
    for attempt in range(attempts):
        try:
            with tempfile.TemporaryDirectory() as tmp:
                if digest(fetch_repomd(root, repo, tmp)[2]) == built:
                    return
        except GateError as exc:
            error = str(exc)
        if attempt < attempts - 1:
            time.sleep(delay)
    raise GateError(error)
