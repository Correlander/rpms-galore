"""Build the static repository. Runs in the tools container with the signing key."""
import html
import os
import shutil
from pathlib import Path

from . import config, fetch, keys, lock, releases, rpmtool
from .check import obtain
from .util import GateError, digest, read_json, run, write_json


def _public_key_for(root, pkg):
    return Path(root) / (pkg["vendor_key"] if pkg["trust"] == "vendor-signed" else "keys/repo.asc")


def _reuse(root, pkg, entry, folder, tool):
    manifest = read_json(folder / "manifest.json", None)
    rpms = list(folder.glob("*.rpm"))
    if not manifest or len(rpms) != 1:
        raise GateError(f"release {folder.name} is incomplete")
    if manifest["vendor_sha512"] != entry["sha512"]:
        raise GateError(f"release {folder.name} does not match the lock file")
    if digest(rpms[0]) != manifest["sha256"]:
        raise GateError(f"release {folder.name} has been altered")
    if pkg["trust"] == "vendor-signed" and digest(rpms[0], "sha512") != entry["sha512"]:
        raise GateError(f"release {folder.name} is not the vendor's file")
    if tool.header(rpms[0]) != entry["header"]:
        raise GateError(f"release {folder.name} holds a different package")
    tool.verify_signature(rpms[0], _public_key_for(root, pkg))
    # Take the name from the lock: GitHub may rewrite characters in asset names.
    return rpms[0], tool.filename(entry["header"])


def _create(root, pkg, entry, folder, repo, signer, tool, downloader):
    path, hdr = obtain(pkg, entry["url"], entry["sha512"], folder, downloader, tool)
    if hdr != entry["header"]:
        raise GateError(f"header of {path.name} differs from the lock file")
    if pkg["trust"] == "resign":
        tool.sign(path, repo["key_fingerprint"], signer.env)
    tool.verify_signature(path, _public_key_for(root, pkg))
    write_json(folder / "manifest.json", {
        "filename": path.name, "vendor_sha512": entry["sha512"], "sha256": digest(path),
        "trust": pkg["trust"], "source": entry["url"],
        "run": os.environ.get("GITHUB_RUN_ID", "local")})
    return path, path.name


def repo_file(repo, packages):
    base = repo["base_url"].rstrip("/")
    urls = [f"{base}/keys/repo.asc"]
    urls += sorted({f"{base}/{p['vendor_key']}" for p in packages if p["trust"] == "vendor-signed"})
    return (f"[{repo['id']}]\nname={repo['name']}\nbaseurl={base}/rpm/{repo['arch']}/\n"
            "enabled=1\ngpgcheck=1\nrepo_gpgcheck=1\n"
            "gpgkey=" + "\n       ".join(urls) + "\nmetadata_expire=6h\n")


def index_html(repo, packages):
    esc = html.escape
    base = repo["base_url"].rstrip("/")
    repo_name = f"{repo['id']}.repo"
    keys_rows = [("This repository", repo["key_fingerprint"])]
    keys_rows += [(f"{p['name']} (vendor)", p["vendor_fingerprint"])
                  for p in packages if p["trust"] == "vendor-signed"]
    rows = "".join(f"<li>{esc(n)}: <code>{esc(f)}</code></li>" for n, f in keys_rows)
    names = " ".join(p["name"] for p in packages)
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(repo['name'])}</title>
<style>:root{{color-scheme:light dark}}body{{font:1rem/1.6 system-ui,sans-serif;max-width:44rem;margin:2rem auto;padding:0 1rem}}
pre{{overflow-x:auto;padding:.75rem;border:1px solid}}code{{overflow-wrap:anywhere}}</style></head><body>
<h1>{esc(repo['name'])}</h1>
<p>Unofficial repository. Not affiliated with or endorsed by any software vendor.</p>
<h2>1. Check fingerprints</h2>
<p>Compare these with the project README on GitHub before accepting any key.</p><ul>{rows}</ul>
<h2>2. Add the repository</h2>
<pre>curl -fLO {esc(base)}/{esc(repo_name)}
less {esc(repo_name)}
sudo install -m 0644 {esc(repo_name)} /etc/yum.repos.d/</pre>
<h2>3. Install</h2>
<pre>sudo dnf install {esc(names)}</pre>
<p>Imported keys are trusted by your whole RPM database, not only for this repository.</p>
</body></html>
"""


def build(root, work, tool=rpmtool, downloader=fetch.download, signer_factory=None, runner=run):
    root, work = Path(root), Path(work)
    repo = config.load_repo(root)
    packages = config.load_packages(root)
    site = work / "site"
    shutil.rmtree(site, ignore_errors=True)
    shutil.rmtree(work / "new", ignore_errors=True)
    # Only advertise packages that have something to install.
    available = {pkg["name"] for pkg, _, _ in releases.wanted(root)}
    packages = [p for p in packages if p["name"] in available]
    if not packages:
        return None  # Never deploy an empty repository by accident.
    if not repo["base_url"] or not repo["key_fingerprint"]:
        raise GateError("run setup.sh first: base_url and key_fingerprint are empty")
    keys.verify_pinned(root / "keys" / "repo.asc", repo["key_fingerprint"])
    for p in packages:
        if p["trust"] == "vendor-signed":
            keys.verify_pinned(root / p["vendor_key"], p["vendor_fingerprint"])

    rpm_dir = site / "rpm" / repo["arch"]
    rpm_dir.mkdir(parents=True)
    signer_factory = signer_factory or (lambda: keys.SigningHome(
        os.environ.get("GPG_SIGNING_KEY"), os.environ.get("GPG_PASSPHRASE")))
    with signer_factory() as signer:
        for pkg, entry, tag in releases.wanted(root):
            old = work / "releases" / tag
            if old.exists():
                path, name = _reuse(root, pkg, entry, old, tool)
            else:
                path, name = _create(root, pkg, entry, work / "new" / tag, repo,
                                     signer, tool, downloader)
            shutil.copy(path, rpm_dir / name)
        runner(["createrepo_c", "--general-compress-type=gz", str(rpm_dir)])
        signer.detach_sign(rpm_dir / "repodata" / "repomd.xml", repo["key_fingerprint"])

    (site / "keys" / "vendor").mkdir(parents=True)
    shutil.copy(root / "keys" / "repo.asc", site / "keys" / "repo.asc")
    for p in packages:
        if p["trust"] == "vendor-signed":
            shutil.copy(root / p["vendor_key"], site / p["vendor_key"])
    (site / f"{repo['id']}.repo").write_text(repo_file(repo, packages))
    (site / "index.html").write_text(index_html(repo, packages))
    size = sum(p.stat().st_size for p in site.rglob("*") if p.is_file())
    if size > repo["max_site_mb"] * 1_000_000:
        raise GateError(f"site is {size // 1_000_000} MB, over the {repo['max_site_mb']} MB "
                        "limit; lower 'retain' in config/repo.toml")
    return site
