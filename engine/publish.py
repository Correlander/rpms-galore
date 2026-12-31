"""Step 3: sign the new packages, store them, and build the signed indexes. Never runs a package.

Leaves the website (with the RPM index) in work/site and the APT index in work/apt.
"""
import html
import json
import os
import re
import shutil
from pathlib import Path
from string import Template

from .common import (RECORD, GitHub, Problem, Settings, file_hash, load_packages, output,
                     published, real_name, version_key)
from .formats import Signer, apt_index, rpm_index

ROOT = Path(__file__).resolve().parents[1]
NO_KEY = "::error::This copy is not set up yet: the GPG_SIGNING_KEY secret is missing. See docs/setup.md."


def store_new(store, items, pool, signer):
    """Sign and upload new files. Returns their records by tag."""
    records = {}
    for item in items:
        tag, folder = item["tag"], pool / item["tag"]
        record = dict(item, files={})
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
        signature = folder / (RECORD + ".asc")
        signer.sign_file("--detach-sign", note, signature)
        notes = f"Copied from the vendor:\n{sources}"
        if item.get("source"):
            url = item["source"]
            notes += f"\n\n[Corresponding source]({url}) · [GPL-3.0]({url.replace('/tree/', '/blob/')}/LICENSE)"
        store.upload(tag, [*uploads, note, signature], f"{item['name']} {item['version']}", notes)
        signature.unlink()
        note.unlink()
        records[tag] = record
    return records


def fill_pool(store, releases, packages, settings, fresh, pool, signer):
    """Put the newest versions of every package in pool/. Returns package names per format."""
    names = {fmt: [] for fmt in settings.formats}
    expected = {fmt: [] for fmt in settings.formats}
    for package in packages:
        records = {r["tag"]: r for r in published(store, releases, package, signer)}
        records.update({t: r for t, r in fresh.items() if r["name"] == package["name"]})
        newest = sorted(records.items(), key=lambda kv: version_key(kv[1]["version"]), reverse=True)
        for fmt in settings.formats:
            # Counted per format: a version has only one of them if the other did not install.
            have = [(tag, r["files"][fmt]) for tag, r in newest if fmt in r["files"]][:settings.keep]
            for tag, entry in have:
                path = pool / tag / entry["asset"]
                if not path.exists():
                    store.download(tag, entry["asset"], path.parent)
                if file_hash(path) != entry["sha256"]:
                    raise Problem(f"{tag}/{entry['asset']} was altered after it was published")
            if have:
                names[fmt].append(real_name(package, fmt))
                expected[fmt].append(have[0][1]["sha256"])
    return names, expected


def install_page(site, repo_id, site_url, download_url, names, signer):
    """Write the files that add the repository to a computer. Returns the page that explains them."""
    (site / "keys").mkdir(parents=True, exist_ok=True)
    key = signer.public.read_text()
    (site / "keys/repo.asc").write_text(key)
    page = (f"<h1>{repo_id}</h1><p>Unofficial. Not affiliated with the vendors of these apps.</p>"
            "<p>Before installing, compare this fingerprint with the signing key on your own computer.</p>"
            f"<p>Key fingerprint: <code>{signer.fingerprint}</code></p>")
    if names.get("rpm"):
        (site / f"{repo_id}.repo").write_text(
            f"[{repo_id}]\nname={repo_id}\nbaseurl={site_url}/rpm/x86_64/\nenabled=1\n"
            f"gpgcheck=1\nrepo_gpgcheck=1\ngpgkey={site_url}/keys/repo.asc\nmetadata_expire=6h\n")
        page += ("<h2>Fedora, Nobara and other dnf systems</h2><pre>"
                 f"sudo curl -fsSLo /etc/yum.repos.d/{repo_id}.repo {site_url}/{repo_id}.repo\n"
                 f"sudo dnf install {html.escape(' '.join(names['rpm']))}</pre>"
                 "<p>dnf asks you to accept the key. Compare it with the fingerprint above.</p>")
    if names.get("deb"):
        inline = "\n".join(f" {line or '.'}" for line in key.strip().splitlines())
        (site / f"{repo_id}.sources").write_text(
            f"Types: deb\nURIs: {download_url}/\nSuites: apt/\nArchitectures: amd64\n"
            f"Signed-By:\n{inline}\n")
        page += ("<h2>Debian, Ubuntu and other apt systems</h2><pre>"
                 f"sudo curl -fsSLo /etc/apt/sources.list.d/{repo_id}.sources {site_url}/{repo_id}.sources\n"
                 f"sudo apt update\nsudo apt install {html.escape(' '.join(names['deb']))}</pre>")
    if not any(names.values()):
        return page + "<p>No apps are currently published.</p>"
    return page + "<p>After this, the apps update with the rest of your system.</p>"


def website(site, repo_id, store, install):
    """The install page, plus a page for every guide in docs/."""
    github = store.url.removesuffix("/releases/download")
    pages = {"index.html": ("Install", install)}
    for guide in sorted((ROOT / "docs").glob("*.md"), key=lambda g: (g.stem != "setup", g.stem)):
        text = guide.read_text()
        title = text.splitlines()[0].removeprefix("# ")
        text = text.replace("](../", f"]({github}/blob/main/")           # links to files in the repository
        text = re.sub(r"\]\(([a-z-]+)\.md([)#])", r"](\1.html\2", text)  # links between guides
        pages[f"{guide.stem}.html"] = (title, store.markdown(text))
    menu = "".join(f'<a href="{page}">{html.escape(title)}</a>' for page, (title, _) in pages.items())
    menu += f'<a href="{github}">GitHub</a>'
    template = Template((ROOT / "engine/page.html").read_text())
    for page, (title, body) in pages.items():
        (site / page).write_text(template.substitute(title=f"{html.escape(title)} - {repo_id}",
                                                     menu=menu, body=body))


def build(settings, store, packages, signer, repo_id, site_url, left_out=()):
    """left_out: new files that did not install, like demo-1.0:rpm."""
    pool, site, apt = Path("work/pool"), Path("work/site"), Path("work/apt")
    for folder in (pool, site, apt):
        shutil.rmtree(folder, ignore_errors=True)
    pool.mkdir(parents=True)
    site.mkdir()
    releases = store.releases()
    items = json.loads(Path("work/new/plan.json").read_text())
    for item in items:
        item["files"] = {f: e for f, e in item["files"].items() if f"{item['tag']}:{f}" not in left_out}
    fresh = store_new(store, [i for i in items if i["files"]], pool, signer)
    names, expected = fill_pool(store, releases, packages, settings, fresh, pool, signer)
    for fmt, hashes in expected.items():
        (site / f"{fmt}.sha256").write_text("".join(h + "\n" for h in sorted(hashes)))
    # Keep installed clients working when the last app or a whole format is removed.
    if "rpm" in names or any(any(a.endswith(".rpm") for a in r["assets"]) for r in releases.values()):
        rpm_index(pool, site / "rpm/x86_64", store.url, signer)
    if "deb" in names or "apt" in releases:
        apt_index(pool, apt, repo_id, signer)
    website(site, repo_id, store,
            install_page(site, repo_id, site_url.rstrip("/"), store.url, names, signer))
    shutil.rmtree(pool)
    waiting = {t for t, r in releases.items() if r["pending"] and RECORD in r["assets"]} | set(fresh)
    return names, sorted(waiting)


def main():
    if not os.environ.get("GPG_SIGNING_KEY"):
        raise SystemExit(NO_KEY)
    settings = Settings()
    repo = os.environ["GITHUB_REPOSITORY"]
    signer = Signer(os.environ.pop("GPG_SIGNING_KEY"), os.environ.pop("GPG_PASSPHRASE", ""))
    try:
        names, waiting = build(settings, GitHub(repo), load_packages("packages"), signer,
                               repo.split("/")[1], os.environ["SITE_URL"],
                               os.environ.get("LEFT_OUT", "").split())
    except Problem as exc:
        raise SystemExit(f"PROBLEM: {exc}") from exc
    finally:
        signer.close()
    output(apt=str(Path("work/apt/InRelease").exists()).lower(),
           rpm=" ".join(names.get("rpm", [])), deb=" ".join(names.get("deb", [])),
           tags=" ".join(waiting))


if __name__ == "__main__":
    main()
