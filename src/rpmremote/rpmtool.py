"""Thin wrappers around the real rpm tools (run inside the Fedora tools container)."""
import tempfile

from .util import GateError, run, safe_token


def _query(path, *args):
    return run(["rpm", "-qp", "--nosignature", *args, path])


def header(path):
    out = _query(path, "--qf", "%{NAME}\n%{EPOCHNUM}\n%{VERSION}\n%{RELEASE}\n%{ARCH}\n")
    name, epoch, version, release, arch = out.strip().split("\n")
    for value in (name, version, release, arch):
        safe_token(value, "header field")
    return {"name": name, "epoch": epoch, "version": version, "release": release, "arch": arch}


def filename(hdr):
    return "{name}-{version}-{release}.{arch}.rpm".format(**hdr)


def _lines(text):
    return [line for line in text.split("\n") if line.strip()]


def raw_inspection(path):
    def deps(tag):
        return _lines(_query(path, "--qf", f"%|{tag}NAME?{{[%{{{tag}NAME}} "
                             f"%{{{tag}FLAGS:depflags}} %{{{tag}VERSION}}\\n]}}:{{}}|"))

    return {
        "scripts": _query(path, "--scripts", "--triggers", "--filetriggers"),
        "files": [line.split("\t", 1) for line in _lines(_query(
            path, "--qf", "%|FILENAMES?{[%{FILEMODES:octal}\t%{FILENAMES}\n]}:{}|"))],
        "caps": [line.split("\t", 1) for line in _lines(_query(
            path, "--qf", "%|FILECAPS?{[%{FILENAMES}\t%{FILECAPS}\n]}:{}|"))],
        "provides": _lines(_query(path, "--qf", "[%{PROVIDENAME}\n]")),
        "obsoletes": deps("OBSOLETE"),
        "conflicts": deps("CONFLICT"),
    }


def verify_signature(path, public_key):
    """Require a good signature from this key and no other, using an isolated keyring."""
    with tempfile.TemporaryDirectory() as db:
        keyring = ["--define", f"_dbpath {db}", "--define", f"_keyringpath {db}/keyring"]
        run(["rpmkeys", *keyring, "--import", public_key])
        out = run(["rpmkeys", *keyring, "-Kv", path])
    # The first line is the file name. rpm 4 prints "Signature", rpm 6 "signature".
    lines = [line.strip() for line in out.splitlines()[1:] if "signature" in line.lower()]
    if not lines or not all(line.endswith(": OK") for line in lines):
        raise GateError(f"signature missing or untrusted: {out.strip()}")


def sign(path, fingerprint, env):
    run(["rpmsign", "--define", f"_gpg_name {fingerprint}",
         "--define", f"_openpgp_sign_id {fingerprint}", "--addsign", path], env=env)
