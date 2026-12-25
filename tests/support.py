"""Stand-ins for GitHub Releases and for your signing key."""
import functools
import shutil
import subprocess
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from engine.formats import Signer


class FolderStore:
    """GitHub Releases, but in a local folder."""

    def __init__(self, folder, url):
        self.folder, self.url, self.pending = Path(folder), url, set()

    def releases(self):
        return {d.name: {"pending": d.name in self.pending, "assets": {f.name for f in d.iterdir()}}
                for d in self.folder.iterdir()}

    def download(self, tag, name, folder):
        Path(folder).mkdir(parents=True, exist_ok=True)
        return Path(shutil.copy(self.folder / tag / name, folder))

    def upload(self, tag, files, title, notes, exists):
        (self.folder / tag).mkdir(exist_ok=True)
        if not exists:
            self.pending.add(tag)
        for f in files:
            shutil.copy(f, self.folder / tag)

    def markdown(self, text):
        return text


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def serve(folder):
    """Serve a folder over http until the program ends. Returns its address."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=folder))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{server.server_port}"


def test_signer(home, passphrase=""):
    """A throwaway key, made and exported the way the README says."""
    home.mkdir(mode=0o700)
    gpg = ["gpg", "--homedir", str(home), "--batch", "--pinentry-mode", "loopback", "--passphrase", passphrase]
    subprocess.run([*gpg, "--quick-gen-key", "test", "rsa4096", "sign", "never"], check=True, capture_output=True)
    secret = subprocess.run([*gpg, "--armor", "--export-secret-keys", "test"],
                            check=True, capture_output=True, text=True).stdout
    subprocess.run(["gpgconf", "--homedir", str(home), "--kill", "all"], check=False)
    return Signer(secret, passphrase)
