"""OpenPGP key checks and repository metadata signing with gpg."""
import os
import tempfile
import time
from pathlib import Path

from .util import GateError, run


def inspect_key(path):
    """Return (primary_fingerprint, [expiry of each usable signing subkey or None])."""
    with tempfile.TemporaryDirectory() as home:
        out = run(["gpg", "--homedir", home, "--batch", "--with-colons", "--show-keys", path])
    primaries, expiries, last = [], [], None
    for line in out.splitlines():
        f = line.split(":")
        if f[0] in ("pub", "sub"):
            last = f[0]
            if f[0] == "sub" and "s" in f[11] and f[1] not in ("r", "e"):
                expiries.append(int(f[6]) if f[6] else None)
        elif f[0] == "fpr" and last == "pub":
            primaries.append(f[9])
            last = None
    if len(primaries) != 1:
        raise GateError(f"{path}: expected exactly one primary key, found {len(primaries)}")
    return primaries[0], expiries


def verify_pinned(path, fingerprint):
    if not Path(path).exists():
        raise GateError(f"missing key file {path}")
    actual, _ = inspect_key(path)
    if actual != fingerprint:
        raise GateError(f"{path}: fingerprint {actual} does not match pinned {fingerprint}")


def days_until_expiry(path, now=None):
    """Days left on the longest-lived signing subkey; None if it never expires, 0 if none is usable."""
    _, expiries = inspect_key(path)
    if not expiries:
        return 0
    if None in expiries:
        return None
    return int((max(expiries) - (now or time.time())) // 86400)


class SigningHome:
    """A throwaway GNUPGHOME holding only the CI signing subkey."""

    def __init__(self, secret_key, passphrase):
        if not secret_key or not passphrase:
            raise GateError("GPG_SIGNING_KEY and GPG_PASSPHRASE are required")
        self.secret_key, self.passphrase = secret_key, passphrase

    def __enter__(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="gpg", ignore_cleanup_errors=True)
        self.path = Path(self.tmp.name)
        os.chmod(self.path, 0o700)
        secret = self.path / "passphrase"
        secret.touch(mode=0o600)
        secret.write_text(self.passphrase)
        (self.path / "gpg.conf").write_text(
            f"batch\npinentry-mode loopback\npassphrase-file {secret}\n")
        try:
            run(["gpg", "--homedir", self.path, "--import"], input=self.secret_key)
        except GateError:
            self.__exit__()
            raise
        self.env = dict(os.environ, GNUPGHOME=str(self.path))
        return self

    def __exit__(self, *exc):
        try:
            run(["gpgconf", "--homedir", self.path, "--kill", "all"])
        finally:
            self.tmp.cleanup()

    def detach_sign(self, target, fingerprint):
        run(["gpg", "--homedir", self.path, "--yes", "--armor", "--local-user", fingerprint,
             "--output", f"{target}.asc", "--detach-sign", target])


def verify_detached(public_key, data, signature):
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as home:
        run(["gpg", "--homedir", home, "--batch", "--import", public_key])
        try:
            run(["gpg", "--homedir", home, "--batch", "--trust-model", "always",
                 "--verify", signature, data])
        finally:
            run(["gpgconf", "--homedir", home, "--kill", "all"])
