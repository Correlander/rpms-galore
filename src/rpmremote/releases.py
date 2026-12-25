"""GitHub Releases as the durable store. Runs on the runner, never sees the signing key."""
import json
import os
import shutil
from pathlib import Path

from . import config, lock
from .util import GateError, run


def tag_for(repo_cfg, hdr):
    tag = "{name}-{version}-{release}.{arch}".format(**hdr)
    # Git tags cannot contain ~ or ^.
    tag = tag.replace("~", "_t_").replace("^", "_c_")
    if repo_cfg["signing_epoch"] > 1:
        tag += f"-e{repo_cfg['signing_epoch']}"
    return tag


def wanted(root):
    """[(package config, lock entry, tag)] that the site should contain."""
    repo = config.load_repo(root)
    out = []
    for pkg in config.load_packages(root):
        entries = lock.load(root, pkg["name"])
        for e in lock.retained(entries, set(pkg.get("blocked_versions", [])), repo["retain"]):
            out.append((pkg, e, tag_for(repo, e["header"])))
    return out


def existing(gh=run):
    out = gh(["gh", "release", "list", "--limit", "1000", "--json", "tagName,isDraft"])
    return {r["tagName"]: r["isDraft"] for r in json.loads(out)}


def fetch(root, work, gh=run):
    have = existing(gh)
    for _, _, tag in wanted(root):
        if tag not in have:
            continue
        dest = Path(work) / "releases" / tag
        dest.mkdir(parents=True, exist_ok=True)
        try:
            gh(["gh", "release", "download", tag, "--dir", str(dest), "--clobber"])
        except GateError:
            if not have[tag]:
                raise
        complete = (dest / "manifest.json").exists() and len(list(dest.glob("*.rpm"))) == 1
        if not complete:
            if not have[tag]:
                raise GateError(f"published release {tag} is incomplete; investigate")
            # A draft was never served to anyone, so it is safe to rebuild.
            gh(["gh", "release", "delete", tag, "--yes"])
            shutil.rmtree(dest)


def upload(work, gh=run):
    new = Path(work) / "new"
    for folder in sorted(new.iterdir()) if new.exists() else []:
        files = sorted(str(p) for p in folder.iterdir())
        gh(["gh", "release", "create", folder.name, *files, "--draft",
            "--title", folder.name, "--notes", "Managed by rpm-remote. Do not edit.",
            "--target", os.environ.get("GITHUB_SHA", "main")])


def finalize(root, gh=run):
    have = existing(gh)
    for _, _, tag in wanted(root):
        if have.get(tag):
            gh(["gh", "release", "edit", tag, "--draft=false"])
