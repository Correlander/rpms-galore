"""Take real apps all the way from the vendor to dnf and apt, without publishing anything.

usage: python3 -m tests.trial packages examples
Uses a throwaway key, and a local folder instead of GitHub Releases.
"""
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from engine import find, publish
from engine.common import Settings, load_packages
from tests.support import FolderStore, serve, test_signer


def main(folders):
    settings = Settings({"SKIP_WAIT": "true"})
    packages = [p for folder in folders for p in load_packages(folder, settings)]
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        releases = Path(tmp) / "releases"
        releases.mkdir()
        store = FolderStore(releases, serve(releases))
        signer = test_signer(Path(tmp) / "gnupg")
        summary, errors, _ = find.run(settings, store, packages)
        report = ["## Checked", summary]
        failed = list(errors)
        good = [p for p in packages if p["name"] not in errors]
        if good:
            names, _ = publish.build(settings, store, good, signer, "trial", "https://example.invalid")
            if names.get("deb"):
                shutil.copytree("work/apt", releases / "apt-next")
            report += ["", "## Installed", "", "| Format | Package | Result |", "| --- | --- | --- |"]
            jobs = [(fmt, name) for fmt in names for name in names[fmt]]

            def install(job):
                return subprocess.run(["bash", "engine/try_install.sh", job[0], "work/site", job[1]],
                                      capture_output=True, text=True)

            with ThreadPoolExecutor(3) as pool:
                for (fmt, name), done in zip(jobs, pool.map(install, jobs)):
                    report.append(f"| {fmt} | {name} | {'FAILED' if done.returncode else 'installed'} |")
                    if done.returncode:
                        failed.append(f"{name} ({fmt})")
                        print(f"::group::{name} {fmt}\n{done.stdout[-6000:]}{done.stderr[-3000:]}\n::endgroup::")
                        why = (done.stderr.strip().splitlines()[-12:] + ["--"]
                               + done.stdout.strip().splitlines()[-12:])
                        print(f"::error::{name} ({fmt}) did not install:%0A" + "%0A".join(why))
        signer.close()
    print("\n".join(report))
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as fh:
            fh.write("\n".join(report) + "\n")
    for line in report[1].splitlines():
        if line.startswith("| ") and "| ---" not in line:
            print(f"::notice::{line}")
    if failed:
        print(f"::error::Problem with: {', '.join(failed)}")
        sys.exit(1)
    print("::notice::Installed: " + ", ".join(f"{name} ({fmt})" for fmt, name in jobs))


if __name__ == "__main__":
    main(sys.argv[1:] or ["packages"])
