"""Hardened HTTPS downloads: host allowlist on every hop, size caps, timeouts."""
import http.client
import urllib.request
from urllib.parse import urlsplit

from .util import GateError

MAX_FEED = 5 * 1024 * 1024
MAX_PACKAGE = 600 * 1024 * 1024
MAX_REDIRECTS = 3


def check_url(url, allowed_hosts):
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise GateError(f"malformed URL: {url!r}") from exc
    if parts.scheme != "https":
        raise GateError(f"refusing non-https URL: {url}")
    if parts.hostname not in allowed_hosts or parts.username or port not in (None, 443):
        raise GateError(f"refusing URL outside allowlist: {url}")


class AllowlistRedirect(urllib.request.HTTPRedirectHandler):
    max_redirections = MAX_REDIRECTS

    def __init__(self, allowed_hosts):
        self.allowed_hosts = allowed_hosts

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url(newurl, self.allowed_hosts)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download(url, dest, allowed_hosts, limit=MAX_PACKAGE, opener=None, timeout=60):
    check_url(url, allowed_hosts)
    opener = opener or urllib.request.build_opener(AllowlistRedirect(allowed_hosts))
    request = urllib.request.Request(url, headers={"User-Agent": "rpm-remote-template"})
    total = 0
    try:
        with opener.open(request, timeout=timeout) as resp, open(dest, "wb") as out:
            for block in iter(lambda: resp.read(1 << 20), b""):
                total += len(block)
                if total > limit:
                    raise GateError(f"download exceeds {limit} bytes: {url}")
                out.write(block)
    except (OSError, http.client.HTTPException) as exc:
        raise GateError(f"download failed for {url}: {exc}") from exc
    if total == 0:
        raise GateError(f"empty download: {url}")
    return dest
