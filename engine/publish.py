"""Step 2: sign the new packages, store them, and build the signed indexes. Never runs a package.

Leaves the website (with the RPM index) in work/site and the APT index in work/apt.
"""
import html
import json
import os
import shutil
from pathlib import Path

from .common import (RECORD, GitHub, Problem, Settings, file_hash, load_packages, output,
                     published, real_name, version_key)
from .formats import Signer, apt_index, rpm_index

NO_KEY = "The GPG_SIGNING_KEY secret is not set. The README shows how to make it (step 2)."


def store_new(store, releases, items, pool, signer):
    """Sign and upload new files. Returns their records by tag."""
    records = {}
    for item in items:
        tag, folder = item["tag"], pool / item["tag"]
        record = {"name": item["name"], "version": item["version"], "date": item["date"], "files": {}}
        exists = tag in releases
        if exists and RECORD in releases[tag]["assets"]:
            record = json.loads(store.download(tag, RECORD, Path("work/records") / tag).read_text())
        folder.mkdir(parents=True)
        uploads = []
        for fmt, entry in item["files"].items():
            path = Path(shutil.copy(Path("work/new") / tag / entry["asset"], folder))
            if fmt == "rpm":
                signer.sign_rpm(path)
            record["files"][fmt] = dict(entry, sha256=file_hash(path))
            uploads.append(path)
        note = folder / RECORD
        note.write_text(json.dumps(record, indent=2) + "\n")
        sources = "\n".join(
            f"- {f['vendor']['url']} (" + ("not checked: the vendor gives no checksum"
                                           if "no_vendor_checksum" in f["vendor"]
                                           else "matches the vendor's checksum") + ")"
            for f in record["files"].values())
        store.upload(tag, [*uploads, note], f"{item['name']} {item['version']}",
                     f"Copied from the vendor:\n{sources}", exists)
        note.unlink()
        records[tag] = record
    return records


def fill_pool(store, releases, packages, settings, fresh, pool):
    """Put the newest versions of every package in pool/. Returns package names per format."""
    names = {fmt: [] for fmt in settings.formats}
    for package in packages:
        records = {f"{r['name']}-{r['version']}": r for r in published(store, releases, package["name"])}
        records.update({t: r for t, r in fresh.items() if r["name"] == package["name"]})
        newest = sorted(records.items(), key=lambda kv: version_key(kv[1]["version"]), reverse=True)
        for tag, record in newest[:settings.keep]:
            for fmt in settings.formats:
                entry = record["files"].get(fmt)
                if not entry:
                    continue
                path = pool / tag / entry["asset"]
                if not path.exists():
                    store.download(tag, entry["asset"], path.parent)
                if file_hash(path) != entry["sha256"]:
                    raise Problem(f"{tag}/{entry['asset']} was altered after it was published")
                if real_name(package, fmt) not in names[fmt]:
                    names[fmt].append(real_name(package, fmt))
    return names


def website(site, repo_id, site_url, download_url, names, signer):
    (site / "keys").mkdir(parents=True, exist_ok=True)
    key = signer.public.read_text()
    (site / "keys/repo.asc").write_text(key)
    steps = ""
    if names.get("rpm"):
        (site / f"{repo_id}.repo").write_text(
            f"[{repo_id}]\nname={repo_id}\nbaseurl={site_url}/rpm/x86_64/\nenabled=1\n"
            f"gpgcheck=1\nrepo_gpgcheck=1\ngpgkey={site_url}/keys/repo.asc\nmetadata_expire=6h\n")
        steps += ("<h2>Fedora, Nobara and other dnf systems</h2><pre>"
                  f"sudo curl -fsSLo /etc/yum.repos.d/{repo_id}.repo {site_url}/{repo_id}.repo\n"
                  f"sudo dnf install {html.escape(' '.join(names['rpm']))}</pre>"
                  "<p>dnf asks you to accept the key. Compare it with the fingerprint above.</p>")
    if names.get("deb"):
        inline = "\n".join(f" {line or '.'}" for line in key.strip().splitlines())
        (site / f"{repo_id}.sources").write_text(
            f"Types: deb\nURIs: {download_url}/\nSuites: apt/\nArchitectures: amd64\n"
            f"Signed-By:\n{inline}\n")
        steps += ("<h2>Debian, Ubuntu and other apt systems</h2><pre>"
                  f"sudo curl -fsSLo /etc/apt/sources.list.d/{repo_id}.sources {site_url}/{repo_id}.sources\n"
                  f"sudo apt update\nsudo apt install {html.escape(' '.join(names['deb']))}</pre>")
    (site / "index.html").write_text(f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{repo_id}</title><style>:root{{color-scheme:light dark}}
body{{font:1rem/1.6 system-ui,sans-serif;max-width:46rem;margin:2rem auto;padding:0 1rem}}
pre{{overflow-x:auto;padding:.75rem;border:1px solid}}code{{overflow-wrap:anywhere}}</style></head><body>
<h1>{repo_id}</h1><p>Unofficial. Not affiliated with the vendors of these apps.</p>
<p>Key fingerprint: <code>{signer.fingerprint}</code></p>{steps}
<p>After this, the apps update with the rest of your system.</p></body></html>
""")


def build(settings, store, packages, signer, repo_id, site_url):
    pool, site, apt = Path("work/pool"), Path("work/site"), Path("work/apt")
    for folder in (pool, site, apt):
        shutil.rmtree(folder, ignore_errors=True)
    pool.mkdir(parents=True)
    site.mkdir()
    releases = store.releases()
    items = json.loads(Path("work/new/plan.json").read_text())
    fresh = store_new(store, releases, items, pool, signer)
    names = fill_pool(store, releases, packages, settings, fresh, pool)
    if not any(names.values()):
        raise Problem("there are no packages to publish yet")
    if names.get("rpm"):
        rpm_index(pool, site / "rpm/x86_64", store.url, signer)
    if names.get("deb"):
        apt_index(pool, apt, repo_id, signer)
    website(site, repo_id, site_url.rstrip("/"), store.url, names, signer)
    shutil.rmtree(pool)
    waiting = {t for t, r in releases.items() if r["pending"] and RECORD in r["assets"]} | set(fresh)
    return names, sorted(waiting)


def main():
    if not os.environ.get("GPG_SIGNING_KEY"):
        raise SystemExit(NO_KEY)
    settings = Settings()
    repo = os.environ["GITHUB_REPOSITORY"]
    signer = Signer(os.environ["GPG_SIGNING_KEY"], os.environ.get("GPG_PASSPHRASE", ""))
    try:
        names, waiting = build(settings, GitHub(repo), load_packages("packages", settings), signer,
                               repo.split("/")[1], os.environ["SITE_URL"])
    except Problem as exc:
        raise SystemExit(f"PROBLEM: {exc}") from exc
    finally:
        signer.close()
    output(rpm=" ".join(names.get("rpm", [])), deb=" ".join(names.get("deb", [])),
           tags=" ".join(waiting))


if __name__ == "__main__":
    main()
