"""lock/<package>.json: the append-only record of accepted versions."""
from pathlib import Path

from .rpmver import evr_key
from .util import GateError, read_json, write_json


def path(root, name):
    return Path(root) / "lock" / f"{name}.json"


def load(root, name):
    return read_json(path(root, name), [])


def evr(entry):
    return (entry["header"]["epoch"], entry["header"]["version"], entry["header"]["release"])


def latest(entries):
    return max(entries, key=lambda e: evr_key(evr(e))) if entries else None


def retained(entries, blocked, count):
    ok = [e for e in entries if e["version"] not in blocked]
    return sorted(ok, key=lambda e: evr_key(evr(e)), reverse=True)[:count]


def append(root, name, entry):
    entries = load(root, name)
    for existing in entries:
        if existing["version"] == entry["version"]:
            if existing["sha512"] != entry["sha512"]:
                raise GateError(f"refusing to rewrite lock entry {name} {entry['version']}")
            return False
    write_json(path(root, name), entries + [entry])
    return True
