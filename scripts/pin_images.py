#!/usr/bin/env python3
"""Pin every container FROM line to the registry's current digest."""
import hashlib
import re
import sys
import urllib.request
from pathlib import Path

LINE = re.compile(r"^FROM registry\.fedoraproject\.org/fedora:(\d+)(@sha256:[0-9a-f]{64})?$", re.M)
ACCEPT = ("application/vnd.oci.image.index.v1+json, "
          "application/vnd.docker.distribution.manifest.list.v2+json, "
          "application/vnd.oci.image.manifest.v1+json, "
          "application/vnd.docker.distribution.manifest.v2+json")


def digest_for(tag):
    """An image digest is the SHA-256 of its manifest, so compute it ourselves."""
    req = urllib.request.Request(
        f"https://registry.fedoraproject.org/v2/fedora/manifests/{tag}",
        headers={"Accept": ACCEPT})
    with urllib.request.urlopen(req, timeout=30) as resp:
        body = resp.read(4 * 1024 * 1024)
    if b'"schemaVersion"' not in body.replace(b" ", b""):
        sys.exit(f"registry did not return a manifest for fedora:{tag}")
    return "sha256:" + hashlib.sha256(body).hexdigest()


def main():
    cache = {}

    def pin(m):
        tag = m.group(1)
        if tag not in cache:
            cache[tag] = digest_for(tag)
        return f"FROM registry.fedoraproject.org/fedora:{tag}@{cache[tag]}"

    for path in sorted(Path("docker").glob("*.Dockerfile")):
        path.write_text(LINE.sub(pin, path.read_text()))
        print("pinned", path)


if __name__ == "__main__":
    main()
