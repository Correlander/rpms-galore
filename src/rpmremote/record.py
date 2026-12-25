"""Act on a check report: commit clean updates, open PRs for review, raise issues."""
import os

from . import lock
from .util import GateError, run, safe_token

ISSUE_TITLE = "rpm-remote: check needs attention"
FENCE = "~~~~"


def _git(root, *args):
    return run(["git", "-C", root, *args])


def _block(text, limit=20000):
    return f"{FENCE}text\n{text[:limit].replace(FENCE, '~~ ~~')}\n{FENCE}"


def _commit(root, name, entry):
    if not lock.append(root, name, entry):
        return False
    _git(root, "add", f"lock/{name}.json")
    _git(root, "commit", "-m", f"lock: accept {name} {entry['version']}")
    return True


def open_review(root, result, gh=run):
    name, entry = result["package"], result["entry"]
    safe_token(name, "name")
    # Git branch names cannot contain ~ or ^.
    version = safe_token(entry["version"], "version").replace("~", "_t_").replace("^", "_c_")
    branch = f"update/{name}-{version}"
    if _git(root, "ls-remote", "--heads", "origin", branch).strip():
        return False
    _git(root, "checkout", "-B", branch, "origin/main")
    try:
        if not _commit(root, name, entry):
            return False
        _git(root, "push", "origin", branch)
        body = [f"`{name}` **{entry['version']}** passed hash and identity checks.",
                "Merging this PR publishes it. To reject it, add the version to "
                "`blocked_versions` and close the PR.", "", f"Source: {entry['url']}",
                f"SHA-512: `{entry['sha512']}`", "", "## Needs your review"]
        body += [_block(f) for f in result["findings"]] or ["Auto-publish is off."]
        if "summary" in result:
            body += ["## Package contents summary", _block(result["summary"])]
        try:
            gh(["gh", "pr", "create", "--base", "main", "--head", branch,
                "--title", f"Review {name} {entry['version']}", "--body",
                "\n".join(body)[:60000]])
        except GateError:
            # Without this, the leftover branch would hide the update from later runs.
            _git(root, "push", "origin", "--delete", branch)
            raise
    finally:
        _git(root, "checkout", "-f", "main")
    return True


def update_issue(problems, gh=run):
    found = gh(["gh", "issue", "list", "--state", "open", "--search",
                f'"{ISSUE_TITLE}" in:title', "--json", "number", "--jq", ".[0].number // empty"])
    number = found.strip()
    if not problems:
        if number:
            gh(["gh", "issue", "close", number, "--comment", "The latest check succeeded."])
        return
    body = "\n\n".join(_block(p, 5000) for p in problems)
    if number:
        gh(["gh", "issue", "comment", number, "--body", body])
    else:
        gh(["gh", "issue", "create", "--title", ISSUE_TITLE, "--body", body])


def record(root, report, gh=run, full_run=True):
    """Returns True if anything was committed to main (so publish should run)."""
    problems = list(report.get("warnings", []))
    problems += [f"{r['package']}: {r['error']}" for r in report["results"]
                 if r["status"] == "error"]
    candidates = [r for r in report["results"] if r["status"] == "candidate"]
    for r in (c for c in candidates if not c["auto"]):
        try:
            open_review(root, r, gh)
        except GateError as exc:
            problems.append(f"{r['package']}: could not open a review PR: {exc}")
    committed = False
    for r in (c for c in candidates if c["auto"]):
        committed = _commit(root, r["package"], r["entry"]) or committed
    if committed:
        _git(root, "pull", "--rebase", "origin", "main")
        _git(root, "push", "origin", "HEAD:main")
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with open(output, "a") as fh:
            fh.write(f"committed={'true' if committed else 'false'}\n")
    if problems or full_run:
        update_issue(problems, gh)
    return committed
