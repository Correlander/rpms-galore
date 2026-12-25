"""Strict configuration loading. Unknown keys are errors, so typos cannot disable checks."""
import re
import tomllib
from pathlib import Path
from urllib.parse import urlsplit

from .util import GateError, safe_token

REPO_KEYS = {"id", "name", "base_url", "key_fingerprint", "retain", "arch",
             "max_site_mb", "signing_epoch"}
PACKAGE_REQUIRED = {"name", "enabled", "arch", "trust", "cooldown_days", "auto_publish", "source"}
PACKAGE_OPTIONAL = {"vendor_key", "vendor_fingerprint", "min_version", "blocked_versions"}
SOURCE_REQUIRED = {"type", "url", "allowed_hosts", "releases", "version", "date", "channel",
                   "channel_value", "files", "url_field", "sha512_field", "url_suffix"}
SOURCE_OPTIONAL = {"rollout", "min_rollout"}
FINGERPRINT = re.compile(r"[0-9A-F]{40}|[0-9A-F]{64}")


def _check_keys(data, required, optional, where):
    unknown = set(data) - required - optional
    missing = required - set(data)
    if unknown:
        raise GateError(f"{where}: unknown keys {sorted(unknown)}")
    if missing:
        raise GateError(f"{where}: missing keys {sorted(missing)}")


def load_toml(path):
    with open(path, "rb") as fh:
        try:
            return tomllib.load(fh)
        except tomllib.TOMLDecodeError as exc:
            raise GateError(f"{path}: {exc}") from exc


def load_repo(root):
    cfg = load_toml(Path(root) / "config" / "repo.toml")
    _check_keys(cfg, REPO_KEYS, set(), "config/repo.toml")
    safe_token(cfg["id"], "repo id")
    if not re.fullmatch(r"[A-Za-z0-9 ._-]{1,80}", cfg["name"]):
        raise GateError("name may only use letters, digits, spaces, dots, dashes, underscores")
    for key in ("retain", "max_site_mb", "signing_epoch"):
        if type(cfg[key]) is not int or cfg[key] < 1:
            raise GateError(f"{key} must be a positive integer")
    if cfg["base_url"] and not cfg["base_url"].startswith("https://"):
        raise GateError("base_url must use https")
    return cfg


def validate_package(cfg, where="package"):
    _check_keys(cfg, PACKAGE_REQUIRED, PACKAGE_OPTIONAL, where)
    src = cfg["source"]
    _check_keys(src, SOURCE_REQUIRED, SOURCE_OPTIONAL, f"{where} [source]")
    safe_token(cfg["name"], "package name")
    if cfg["trust"] not in ("vendor-signed", "resign"):
        raise GateError(f"{where}: trust must be vendor-signed or resign")
    has_key = "vendor_key" in cfg and "vendor_fingerprint" in cfg
    if cfg["trust"] == "vendor-signed" and not has_key:
        raise GateError(f"{where}: vendor-signed needs vendor_key and vendor_fingerprint")
    if cfg["trust"] == "resign" and ("vendor_key" in cfg or "vendor_fingerprint" in cfg):
        raise GateError(f"{where}: resign packages must not declare a vendor key")
    if has_key:
        if not FINGERPRINT.fullmatch(cfg["vendor_fingerprint"]):
            raise GateError(f"{where}: vendor_fingerprint must be a full upper-case fingerprint")
        key = Path(cfg["vendor_key"])
        if key.is_absolute() or ".." in key.parts or key.parts[:2] != ("keys", "vendor"):
            raise GateError(f"{where}: vendor_key must live under keys/vendor/")
    for flag in ("enabled", "auto_publish"):
        if not isinstance(cfg[flag], bool):
            raise GateError(f"{where}: {flag} must be true or false")
    if type(cfg["cooldown_days"]) is not int or cfg["cooldown_days"] < 0:
        raise GateError(f"{where}: cooldown_days must be 0 or more")
    if not isinstance(cfg.get("blocked_versions", []), list):
        raise GateError(f"{where}: blocked_versions must be a list")
    if src["type"] != "json":
        raise GateError(f"{where}: only source type 'json' is supported")
    if not isinstance(src["allowed_hosts"], list):
        raise GateError(f"{where}: allowed_hosts must be a list")
    parts = urlsplit(src["url"])
    if parts.scheme != "https" or parts.hostname not in src["allowed_hosts"]:
        raise GateError(f"{where}: source url must be https on an allowed host")
    if not src["url_suffix"].endswith(".rpm"):
        raise GateError(f"{where}: url_suffix must end in .rpm")
    if ("rollout" in src) != ("min_rollout" in src):
        raise GateError(f"{where}: rollout and min_rollout go together")
    return cfg


def load_packages(root, include_disabled=False):
    out = []
    for path in sorted((Path(root) / "packages").glob("*.toml")):
        cfg = validate_package(load_toml(path), path.name)
        if cfg["name"] != path.stem:
            raise GateError(f"{path.name}: file name must match the package name")
        if cfg["enabled"] or include_disabled:
            out.append(cfg)
    return out
