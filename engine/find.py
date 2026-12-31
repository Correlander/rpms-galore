"""Step 1: look for new versions, download them and check them. Has no access to your key.

Leaves the new files in work/new/<name>-<version>/ and a summary in work/new/plan.json.
"""
import json
import os
import shutil
import sys
from pathlib import Path

from . import formats, sources
from .common import (GitHub, Problem, Settings, file_hash, load_packages, output, published,
                     real_name, version_key)

NEW = Path("work/new")
ARCHITECTURES = {"rpm": ("x86_64", "noarch"), "deb": ("amd64", "all")}


def check(package, fmt, path):
    """The file must be the package it claims to be, so one plug-in cannot replace another package."""
    name = formats.package_name(fmt, path)
    if name != real_name(package, fmt):
        raise Problem(f"the {fmt} is really called {name!r}. If that is right, rename the file to "
                      f"{name}.toml, or set name = \"{name}\" under [{fmt}]")
    if formats.architecture(fmt, path) not in ARCHITECTURES[fmt]:
        raise Problem(f"the {fmt} is not for 64-bit Intel/AMD computers")
    if fmt == "rpm" and "signed_by" in package.get("rpm", {}):
        key = sources.key_file(package)
        if not key.exists():
            raise Problem(f"signed_by is set, but {key} is missing")
        if formats.fingerprint(key) != package["rpm"]["signed_by"]:
            raise Problem(f"{key} is not the key named in signed_by")
        formats.check_rpm_signature(path, key)


def look(package, settings, store, releases):
    """Returns (what happened, new item or None, needs publishing)."""
    latest = sources.newest(package, settings)
    if latest is None:
        return "no eligible version after exclusions and waiting period", None, False
    name, version = package["name"], latest["version"]
    history = published(store, releases, package)
    if history and version_key(version) < version_key(history[0]["version"]):
        return f"{history[0]['version']} is newer than the vendor's {version}; nothing to do", None, False
    same = [r for r in history if r["version"] == version]
    existing = {fmt: entry for r in same for fmt, entry in r["files"].items()}
    tag = f"{name}-{version}"
    item = {"name": name, "version": version, "date": latest.get("date"), "tag": tag, "files": {}}
    unchecked = package["source"].get("allow_no_checksum") is True
    for fmt in settings.formats:
        if fmt not in latest:
            continue
        kind, expected = sources.checksum(latest[fmt], unchecked)
        have = existing.get(fmt)
        if have:
            if kind and have["vendor"].get(kind, expected) != expected:
                raise Problem(f"ALERT: the vendor changed the {fmt} of {version} after releasing it. "
                              "The copy you already publish is untouched.")
            continue
        folder = NEW / tag
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"download.{fmt}"
        sources.fetch(latest[fmt]["url"], path)
        if kind and file_hash(path, kind) != expected:
            raise Problem(f"the downloaded {fmt} does not match the vendor's checksum")
        check(package, fmt, path)
        path = path.rename(folder / formats.file_name(fmt, path))
        proof = {kind: expected} if kind else {"no_vendor_checksum": True}
        item["files"][fmt] = {"asset": path.name, "vendor": {"url": latest[fmt]["url"], **proof},
                              "scripts": formats.install_scripts(fmt, path)}
    if item["files"]:
        if tag in releases:
            # A missing format may pass tomorrow. Never edit a published release.
            tag += "--" + "-".join(item["files"])
            if tag in releases:
                raise Problem(f"release already exists: {tag}")
            (NEW / item["tag"]).rename(NEW / tag)
            item["tag"] = tag
        item["source"] = sources.source_code(package, version)
        weak = any("no_vendor_checksum" in f["vendor"] for f in item["files"].values())
        undated = settings.wait_days and not latest.get("date")
        return (f"new: {version} ({', '.join(item['files'])})"
                + (", no release date so no waiting period" if undated else "")
                + (", NOT CHECKED: the vendor gives no checksum" if weak else "")), item, True
    return f"up to date: {version}", None, any(releases[r["tag"]]["pending"] for r in same)


def run(settings, store, packages):
    shutil.rmtree(NEW, ignore_errors=True)
    NEW.mkdir(parents=True)
    releases = store.releases()
    items, errors, unfinished = [], [], False  # unfinished: stored by an earlier run, but not live yet
    lines = ["| Package | Result |", "| --- | --- |"]
    for package in packages:
        try:
            result, item, wanted = look(package, settings, store, releases)
            if item:
                items.append(item)
            elif wanted:
                unfinished = True
        except Problem as exc:
            result = "PROBLEM: " + " ".join(str(exc).split())
            errors.append(package["name"])
        lines.append(f"| {package['name']} | {result.replace('|', '/')} |")
    for item in items:
        for fmt, entry in item["files"].items():
            scripts = entry.pop("scripts") or "(none)"
            lines += ["", f"<details><summary>{item['tag']} {fmt}: commands it runs as root when "
                      "installed</summary>", "", "````text", scripts, "````", "</details>"]
    keep = {i["tag"] for i in items}
    for folder in NEW.iterdir():
        if folder.name not in keep:
            shutil.rmtree(folder)  # half-checked files of a package that had a problem
    (NEW / "plan.json").write_text(json.dumps(items, indent=2))
    return "\n".join(lines), errors, bool(items), unfinished


def main():
    settings = Settings()
    summary, errors, new, unfinished = run(settings, GitHub(os.environ["GITHUB_REPOSITORY"]),
                                           load_packages("packages"))
    print(summary)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as fh:
            fh.write(summary + "\n")
    unfinished = unfinished or os.environ.get("RETRY_DEPLOY") == "true"
    output(publish=str(new or unfinished).lower(), unfinished=str(unfinished).lower(),
           errors=" ".join(errors))
    if "--strict" in sys.argv and errors:
        sys.exit(1)


if __name__ == "__main__":
    main()
