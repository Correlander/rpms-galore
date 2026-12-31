"""Take real apps all the way from the vendor to dnf and apt, without publishing anything.

usage: python3 -m tests.trial packages examples
Uses a throwaway key, and a local folder instead of GitHub Releases.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from engine import find, publish
from engine.common import Problem, Settings, load_packages
from engine.try_new import try_new
from tests.support import FolderStore, serve, test_signer


def main(folders):
    settings = Settings({"SKIP_WAIT": "true"})
    # A template copy can have the same app under packages/ and examples/.
    by_name = {}
    for folder in folders:
        for package in load_packages(folder):
            by_name.setdefault(package["name"], package)
    packages = list(by_name.values())
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        releases = Path(tmp) / "releases"
        releases.mkdir()
        store = FolderStore(releases, serve(releases))
        summary, errors, *_ = find.run(settings, store, packages)
        planned = {item["name"] for item in json.loads(Path("work/new/plan.json").read_text())}
        errors.extend(f"{p['name']} had no testable files" for p in packages
                      if p["name"] not in planned and p["name"] not in errors and not p["source"].get("exclude"))
        print(summary)
        if os.environ.get("GITHUB_STEP_SUMMARY"):
            with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as fh:
                fh.write(summary + "\n")
        for line in summary.splitlines():
            if line.startswith("| ") and "| ---" not in line:
                print(f"::notice::{line}")
        installed, left_out = try_new()
        broken = []
        if installed:
            signer = test_signer(Path(tmp) / "gnupg")
            names, _ = publish.build(settings, store, packages, signer, "trial", "https://example.invalid",
                                     left_out)
            signer.close()
            if names["deb"]:
                shutil.copytree("work/apt", releases / "apt-next")
            broken = [f"the {fmt} repository" for fmt in names if subprocess.run(
                ["bash", "engine/check_site.sh", fmt, "work/site", *names[fmt]], check=False).returncode]
            print(f"::notice::In the finished repository: {names}")
    failed = errors + left_out + broken
    if failed:
        print(f"::error::Problem with: {', '.join(failed)}")
        sys.exit(1)


if __name__ == "__main__":
    try:
        main(sys.argv[1:] or ["packages"])
    except Problem as exc:
        sys.exit(f"::error::{' '.join(str(exc).split())}")
