"""Publish the tested APT files and restore the previous set if the switch fails."""
import os
import sys
import time
from pathlib import Path

from .common import GitHub, Problem, run
from .sources import fetch

FILES = ("Packages", "Packages.gz", "InRelease")
BACKUP = Path("work/previous")
READY = Path("work/restore-apt")


def verify(url, folder, files, attempts=6):
    """Allow time for public download caches to catch up."""
    for attempt in range(attempts):
        try:
            for name in files:
                if fetch(f"{url}/{name}") != (folder / name).read_bytes():
                    raise Problem(f"public {name} does not yet match the tested copy")
            return
        except Problem:
            if attempt + 1 == attempts:
                raise
            time.sleep(5)


def replace(folder, url):
    # Publish the signed description only after both package lists are in place.
    run("gh", "release", "upload", "apt", "--clobber", folder / "Packages", folder / "Packages.gz")
    run("gh", "release", "upload", "apt", "--clobber", folder / "InRelease")
    verify(url, folder, FILES)


def promote(url):
    current = Path("site/apt")
    if not current.exists():
        return
    release = GitHub(os.environ["GH_REPO"]).releases().get("apt")
    if not release:
        run("gh", "release", "create", "apt", "--prerelease", "--title", "APT index",
            "--notes", "Read by apt. Do not delete.", *(current / f for f in FILES))
        verify(url, current, FILES)
        return
    if set(FILES) <= release["assets"]:
        run("gh", "release", "download", "apt", "--dir", BACKUP)
        READY.touch()
    replace(current, url)


if __name__ == "__main__":
    action, base = sys.argv[1:]
    if action == "publish":
        promote(base)
    elif action == "restore" and READY.exists():
        replace(BACKUP, base)
    elif action == "pages":
        files = ["keys/repo.asc"]
        if Path("site/rpm").exists():
            files += ["rpm/x86_64/repodata/repomd.xml", "rpm/x86_64/repodata/repomd.xml.asc"]
        verify(base.rstrip("/"), Path("site"), files, attempts=24)
