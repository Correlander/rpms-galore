"""Command line entry point: python3 -m rpmremote <command>."""
import argparse
import json
import os
import sys
from pathlib import Path

from . import check, config, monitor, record, releases, site
from .util import GateError


def emit(key, value):
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with open(output, "a") as fh:
            fh.write(f"{key}={value}\n")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="rpmremote")
    ap.add_argument("--root", default=".")
    ap.add_argument("--work", default="work")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("--skip-cooldown", action="store_true")
    c.add_argument("--package", default="")
    r = sub.add_parser("record")
    r.add_argument("--report", required=True)
    r.add_argument("--partial", action="store_true")
    r = sub.add_parser("report-problem")
    r.add_argument("message")
    m = sub.add_parser("monitor")
    m.add_argument("--grace-days", type=int, default=7)
    for name in ("validate", "merge-install-results", "fetch-releases", "build",
                 "upload-releases", "finalize-releases", "verify-live"):
        sub.add_parser(name)
    a = ap.parse_args(argv)
    try:
        if a.cmd == "validate":
            config.load_repo(a.root)
            config.load_packages(a.root, include_disabled=True)
            print("configuration OK")
        elif a.cmd == "check":
            report = check.run_check(a.root, a.work, a.skip_cooldown, a.package or None)
            for res in report["results"]:
                print(res["package"], res["status"], res.get("version", ""), res.get("error", ""))
        elif a.cmd == "merge-install-results":
            check.merge_install_results(a.work)
        elif a.cmd == "record":
            report = json.loads(Path(a.report).read_text())
            record.record(a.root, report, full_run=not a.partial)
            return 1 if any(x["status"] == "error" for x in report["results"]) else 0
        elif a.cmd == "report-problem":
            record.update_issue([a.message])
        elif a.cmd == "fetch-releases":
            releases.fetch(a.root, a.work)
        elif a.cmd == "build":
            built = site.build(a.root, a.work)
            emit("built", "true" if built else "false")
            print("site built" if built else "nothing accepted yet, so nothing to publish")
        elif a.cmd == "upload-releases":
            releases.upload(a.work)
        elif a.cmd == "finalize-releases":
            releases.finalize(a.root)
        elif a.cmd == "verify-live":
            monitor.verify_live(a.root, Path(a.work) / "site")
        elif a.cmd == "monitor":
            repo = config.load_repo(a.root)
            problems = monitor.stale(a.root, monitor.live_versions(a.root, repo), a.grace_days)
            for p in problems:
                print("STALE", p, file=sys.stderr)
            return 1 if problems else 0
    except GateError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
