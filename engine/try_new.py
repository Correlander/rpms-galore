"""Step 2: install every new file for real, each in its own clean container. Has no secrets.

A file that does not install is left out: the version you already publish stays, other apps carry on,
and the next run tries again.
"""
import json
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .common import output

SCRIPT = Path(__file__).with_name("try_install.sh")
NEW = Path("work/new")


def try_new():
    """Returns (how many files installed, those that did not, like demo-1.0:rpm)."""
    jobs = [(item["tag"], fmt, entry["asset"]) for item in json.loads((NEW / "plan.json").read_text())
            for fmt, entry in item["files"].items()]

    def install(job):
        tag, fmt, asset = job
        return subprocess.run(["bash", SCRIPT, fmt, NEW / tag, asset], capture_output=True, text=True,
                              errors="replace")

    failed = []
    with ThreadPoolExecutor(3) as pool:
        for (tag, fmt, _), done in zip(jobs, pool.map(install, jobs)):
            label = f"{tag}:{fmt}"
            print(f"::group::{label} {'DID NOT INSTALL' if done.returncode else 'installed'}")
            for line in (done.stdout + done.stderr).splitlines():
                print("|", line)  # the bar stops a package from giving GitHub commands through its output
            print("::endgroup::")
            if done.returncode:
                failed.append(label)
                why = done.stderr.splitlines()[-12:] + ["--"] + done.stdout.splitlines()[-12:]
                print(f"::error::{label} did not install:%0A" + "%0A".join(why))
    return len(jobs) - len(failed), failed


def main():
    installed, failed = try_new()
    publish = installed > 0 or os.environ.get("UNFINISHED") == "true"
    output(publish=str(publish).lower(), failed=" ".join(failed))


if __name__ == "__main__":
    main()
