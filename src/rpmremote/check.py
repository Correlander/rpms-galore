"""Find new releases, verify and inspect them. Holds no secrets and writes no lock files."""
from datetime import datetime, timezone
from pathlib import Path

from . import config, feed, fetch, inspect, keys, lock, rpmtool
from .rpmver import evr_key
from .util import GateError, digest, read_json, write_json

EXPIRY_WARNING_DAYS = 60


def fetch_feed(pkg, outdir, downloader=fetch.download):
    Path(outdir).mkdir(parents=True, exist_ok=True)
    dest = Path(outdir) / f"{pkg['name']}.json"
    downloader(pkg["source"]["url"], dest, pkg["source"]["allowed_hosts"], limit=fetch.MAX_FEED)
    return dest.read_bytes()


def obtain(pkg, url, sha512, outdir, downloader=fetch.download, tool=rpmtool):
    """Download a package and check hash and header identity. Returns (path, header)."""
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    tmp = outdir / f"{pkg['name']}.download"
    downloader(url, tmp, pkg["source"]["allowed_hosts"])
    if digest(tmp, "sha512") != sha512:
        raise GateError(f"SHA-512 mismatch for {url}")
    hdr = tool.header(tmp)
    if hdr["name"] != pkg["name"] or hdr["arch"] != pkg["arch"]:
        raise GateError(f"header is {hdr['name']}.{hdr['arch']}, "
                        f"expected {pkg['name']}.{pkg['arch']}")
    final = outdir / tool.filename(hdr)
    tmp.replace(final)
    return final, hdr


def check_package(root, pkg, outdir, skip_cooldown=False, now=None,
                  downloader=fetch.download, tool=rpmtool, key_tool=keys):
    now = now or datetime.now(timezone.utc)
    name = pkg["name"]
    if pkg["trust"] == "vendor-signed":
        key_tool.verify_pinned(Path(root) / pkg["vendor_key"], pkg["vendor_fingerprint"])
    releases = feed.parse(fetch_feed(pkg, outdir, downloader), pkg)
    accepted = lock.load(root, name)
    feed.check_against_lock(releases, accepted)
    chosen = feed.select(releases, pkg, now, skip_cooldown)
    if chosen is None:
        return {"package": name, "status": "waiting"}
    if any(e["version"] == chosen["version"] for e in accepted):
        return {"package": name, "status": "current", "version": chosen["version"]}

    path, hdr = obtain(pkg, chosen["url"], chosen["sha512"], Path(outdir) / "files",
                       downloader, tool)
    if hdr["version"] != chosen["version"]:
        raise GateError(f"header version {hdr['version']} differs from feed {chosen['version']}")
    if pkg["trust"] == "vendor-signed":
        tool.verify_signature(path, Path(root) / pkg["vendor_key"])
    previous = lock.latest(accepted)
    if previous:
        new_evr = (hdr["epoch"], hdr["version"], hdr["release"])
        if evr_key(new_evr) <= evr_key(lock.evr(previous)):
            return {"package": name, "status": "current", "version": previous["version"],
                    "note": f"feed offers older {chosen['version']}; ignored"}

    snap = inspect.snapshot(tool.raw_inspection(path), hdr["version"])
    findings = inspect.diff(previous["inspection"] if previous else None, snap)
    entry = {"version": chosen["version"], "header": hdr, "url": chosen["url"],
             "sha512": chosen["sha512"], "release_date": chosen["date"],
             "accepted_at": now.replace(microsecond=0).isoformat(), "inspection": snap}
    result = {"package": name, "status": "candidate", "version": chosen["version"],
              "auto": pkg["auto_publish"] and not findings, "findings": findings,
              "entry": entry, "file": path.name}
    if previous is None:
        result["summary"] = inspect.summarise(snap)
    return result


def run_check(root, outdir, skip_cooldown=False, only=None):
    repo = config.load_repo(root)
    packages = config.load_packages(root)
    if only:
        packages = [p for p in packages if p["name"] == only]
        if not packages:
            raise GateError(f"no enabled package called {only}")
    Path(outdir).mkdir(parents=True, exist_ok=True)
    report = {"results": [], "warnings": []}
    for pkg in packages:
        try:
            result = check_package(root, pkg, outdir, skip_cooldown)
        except GateError as exc:
            result = {"package": pkg["name"], "status": "error", "error": str(exc)}
        report["results"].append(result)
    public = Path(root) / "keys" / "repo.asc"
    if public.exists():
        keys.verify_pinned(public, repo["key_fingerprint"])
        days = keys.days_until_expiry(public)
        if days is not None and days < EXPIRY_WARNING_DAYS:
            report["warnings"].append(f"signing subkey expires in {days} days; "
                                      "run scripts/rotate_subkey.sh")
    write_json(Path(outdir) / "report.json", report)
    return report


def merge_install_results(outdir):
    """Turn failed install tests (one filename per line) into hard errors."""
    outdir = Path(outdir)
    report = read_json(outdir / "report.json", None)
    failed_file = outdir / "install_failed.txt"
    if report is None or not failed_file.exists():
        raise GateError("check or install test did not finish")
    failed = set(failed_file.read_text().split())
    for i, r in enumerate(report["results"]):
        if r.get("file") in failed:
            report["results"][i] = {"package": r["package"], "status": "error",
                                    "error": f"test install of {r['file']} failed"}
    write_json(outdir / "report.json", report)
    return report
