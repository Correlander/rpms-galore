"""The parts that differ between RPM and APT: reading a package, signing it, and the index."""
import gzip
import os
import re
import tempfile
from pathlib import Path

from .common import Problem, run


def package_name(fmt, path):
    if fmt == "rpm":
        return run("rpm", "-qp", "--nosignature", "--qf", "%{NAME}", path).strip()
    return run("dpkg-deb", "-f", path, "Package").strip()


def file_name(fmt, path):
    """The standard file name for a package, safe for GitHub Releases."""
    if fmt == "rpm":
        name = run("rpm", "-qp", "--nosignature", "--qf",
                   "%{NAME}-%{VERSION}-%{RELEASE}.%{ARCH}.rpm", path)
    else:
        name = "_".join(run("dpkg-deb", "-f", path, field).strip()
                        for field in ("Package", "Version", "Architecture")) + ".deb"
    return re.sub(r"[^A-Za-z0-9._-]", ".", name)


def architecture(fmt, path):
    if fmt == "rpm":
        return run("rpm", "-qp", "--nosignature", "--qf", "%{ARCH}", path).strip()
    return run("dpkg-deb", "-f", path, "Architecture").strip()


def install_scripts(fmt, path):
    """Commands the package runs as root when installed, for the run summary."""
    if fmt == "rpm":
        return run("rpm", "-qp", "--nosignature", "--scripts", "--triggers", path).strip()
    with tempfile.TemporaryDirectory() as tmp:
        run("dpkg-deb", "-e", path, tmp)
        return "\n".join(f"{p.name}:\n{p.read_text(errors='replace')}" for p in sorted(Path(tmp).iterdir())
                         if p.name in ("preinst", "postinst", "prerm", "postrm")).strip()


def check_rpm_signature(path, public_key):
    """The RPM must be signed by this key and no other."""
    with tempfile.TemporaryDirectory() as db:
        keyring = ("--define", f"_dbpath {db}", "--define", f"_keyringpath {db}/keyring")
        run("rpmkeys", *keyring, "--import", public_key)
        shown = run("rpmkeys", *keyring, "-Kv", path)
    lines = [ln.strip() for ln in shown.splitlines()[1:] if "signature" in ln.lower()]
    if not lines or not all(ln.endswith(": OK") for ln in lines):
        raise Problem(f"signature is missing or wrong: {shown.strip()}")


def fingerprint(public_key):
    with tempfile.TemporaryDirectory() as home:
        shown = run("gpg", "--homedir", home, "--batch", "--with-colons", "--show-keys", public_key)
    primary = re.findall(r"^pub:.*\n(?:fpr:+([0-9A-F]+):)", shown, re.M)
    if len(primary) != 1:
        raise Problem(f"{public_key} must hold exactly one key")
    return primary[0]


class Signer:
    """Your key, held in a private folder that is deleted afterwards."""

    def __init__(self, secret, passphrase=""):
        self.tmp = tempfile.TemporaryDirectory(prefix="gpg", ignore_cleanup_errors=True)
        home = Path(self.tmp.name)
        os.chmod(home, 0o700)
        conf = "batch\npinentry-mode loopback\n"
        if passphrase:
            (home / "pass").touch(mode=0o600)
            (home / "pass").write_text(passphrase)
            conf += f"passphrase-file {home / 'pass'}\n"
        (home / "gpg.conf").write_text(conf)
        self.gpg = ("gpg", "--homedir", home)
        self.env = dict(os.environ, GNUPGHOME=str(home))
        run(*self.gpg, "--import", input=secret)
        self.public = home / "public.asc"
        self.public.write_text(run(*self.gpg, "--armor", "--export"))
        self.fingerprint = fingerprint(self.public)

    def close(self):
        run("gpgconf", "--homedir", self.tmp.name, "--kill", "all")
        self.tmp.cleanup()

    def verify(self, path, signature):
        # Use only the key exported from this repository's signing secret.
        key = self.public.with_suffix(".gpg")
        if not key.exists():
            run(*self.gpg, "--output", key, "--dearmor", self.public)
        run("gpgv", "--keyring", key, signature, path)

    def sign_rpm(self, path):
        """Replaces the vendor's signature, if there is one."""
        run("rpmsign", "--define", f"_gpg_name {self.fingerprint}", "--resign", path, env=self.env)
        check_rpm_signature(path, self.public)

    def sign_file(self, how, source, dest):
        run(*self.gpg, "--yes", "--local-user", self.fingerprint, "--armor",
            "--output", dest, how, source)


def rpm_index(pool, folder, download_url, signer):
    """Index every RPM under pool/<tag>/. The files themselves are fetched from download_url."""
    folder.mkdir(parents=True)
    run("createrepo_c", "--general-compress-type=gz", "--baseurl", download_url, "-o", folder, pool)
    signer.sign_file("--detach-sign", folder / "repodata/repomd.xml", folder / "repodata/repomd.xml.asc")


def apt_index(pool, folder, name, signer):
    """Index every deb under pool/<tag>/. APT resolves the paths against the releases address."""
    folder.mkdir(parents=True)
    listing = run("apt-ftparchive", "packages", ".", cwd=pool)
    listing = re.sub(r"^Filename: \./", "Filename: ", listing, flags=re.M)
    (folder / "Packages").write_text(listing)
    (folder / "Packages.gz").write_bytes(gzip.compress(listing.encode(), mtime=0))
    release = run("apt-ftparchive", "-o", f"APT::FTPArchive::Release::Origin={name}",
                  "-o", f"APT::FTPArchive::Release::Label={name}", "release", folder)
    with tempfile.NamedTemporaryFile("w", suffix="Release") as fh:
        fh.write(release)
        fh.flush()
        signer.sign_file("--clearsign", fh.name, folder / "InRelease")
