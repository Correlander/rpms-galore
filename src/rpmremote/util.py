"""Shared helpers. Standard library only."""
import hashlib
import json
import re
import subprocess
from pathlib import Path

SAFE_TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+~^-]*")


class GateError(Exception):
    """A hard failure. It can never be overridden by approval."""


def safe_token(value, what):
    if not isinstance(value, str) or not SAFE_TOKEN.fullmatch(value) or len(value) > 200:
        raise GateError(f"unsafe {what}: {value!r}")
    return value


def digest(path, algorithm="sha256"):
    h = hashlib.new(algorithm)
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def run(args, **kwargs):
    """Run a command without a shell; raise GateError with its output on failure."""
    proc = subprocess.run([str(a) for a in args], capture_output=True, text=True, **kwargs)
    if proc.returncode != 0:
        raise GateError(f"{args[0]} failed: {(proc.stderr or proc.stdout).strip()[-2000:]}")
    return proc.stdout


def read_json(path, default):
    path = Path(path)
    return json.loads(path.read_text()) if path.exists() else default


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
