"""Parse a vendor JSON feed and choose a release."""
import json
import re
from datetime import datetime, timedelta, timezone

from .fetch import check_url
from .rpmver import vercmp, version_key
from .util import GateError, safe_token

SHA512 = re.compile(r"[0-9a-f]{128}")


def _date(value):
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, ValueError) as exc:
        raise GateError(f"bad release date: {value!r}") from exc
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def parse(raw, pkg):
    """Return releases in the configured channel. Any schema surprise is fatal."""
    src = pkg["source"]
    try:
        releases = json.loads(raw)[src["releases"]]
        out = []
        for item in releases:
            if item[src["channel"]] != src["channel_value"]:
                continue
            # Select by URL suffix only. Vendor labels are unreliable.
            files = [f for f in item[src["files"]] if f[src["url_field"]].endswith(src["url_suffix"])]
            if not files:
                continue
            if len(files) != 1:
                raise GateError(f"several files match {src['url_suffix']} in one release")
            url = files[0][src["url_field"]]
            sha = files[0][src["sha512_field"]].lower()
            version = safe_token(item[src["version"]], "version")
            if not SHA512.fullmatch(sha):
                raise GateError(f"bad SHA-512 for {version}")
            check_url(url, src["allowed_hosts"])
            rollout = float(item[src["rollout"]]) if "rollout" in src else 1.0
            out.append({"version": version, "url": url, "sha512": sha,
                        "date": item[src["date"]], "when": _date(item[src["date"]]),
                        "rollout": rollout})
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise GateError(f"feed does not match the expected schema: {exc!r}") from exc
    if not out:
        raise GateError("feed has no releases in the configured channel")
    seen = {}
    for rel in out:
        if seen.setdefault(rel["version"], rel["sha512"]) != rel["sha512"]:
            raise GateError(f"feed lists {rel['version']} twice with different hashes")
    return out


def check_against_lock(releases, locked):
    """A version we accepted before must never change its hash."""
    accepted = {e["version"]: e["sha512"] for e in locked}
    for rel in releases:
        if rel["version"] in accepted and accepted[rel["version"]] != rel["sha512"]:
            raise GateError(f"INCIDENT: vendor changed the file for released version {rel['version']}")


def select(releases, pkg, now=None, skip_cooldown=False):
    """Highest eligible release, or None if everything new is still waiting."""
    now = now or datetime.now(timezone.utc)
    min_rollout = pkg["source"].get("min_rollout", 1.0)
    wait = timedelta(days=0 if skip_cooldown else pkg["cooldown_days"])
    blocked = set(pkg.get("blocked_versions", []))
    ok = [r for r in releases
          if r["rollout"] >= min_rollout
          and r["version"] not in blocked
          and now - r["when"] >= wait
          and ("min_version" not in pkg or vercmp(r["version"], pkg["min_version"]) >= 0)]
    return max(ok, key=lambda r: version_key(r["version"])) if ok else None
