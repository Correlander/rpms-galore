import json
import unittest
from datetime import datetime, timezone

from rpmremote import config, feed
from rpmremote.util import GateError
from tests.support import fixture, package

NOW = datetime(2026, 12, 24, tzinfo=timezone.utc)


class FeedTests(unittest.TestCase):
    def parsed(self, name):
        return feed.parse(fixture(name), package(name))

    def test_latest_stable(self):
        for name, version in (("proton-pass", "1.46.0"), ("proton-mail", "1.17.0")):
            self.assertEqual(feed.select(self.parsed(name), package(name), NOW)["version"], version)

    def test_duplicate_version_in_beta_is_filtered(self):
        versions = [r["version"] for r in self.parsed("proton-pass")]
        self.assertEqual(versions.count("1.34.2"), 1)

    def test_selects_by_suffix_despite_vendor_typo(self):
        self.assertIn("1.8.0", [r["version"] for r in self.parsed("proton-mail")])

    def test_cooldown_and_skip(self):
        pkg = package("proton-pass")
        soon = datetime(2026, 12, 17, tzinfo=timezone.utc)
        self.assertEqual(feed.select(self.parsed("proton-pass"), pkg, soon)["version"], "1.45.0")
        self.assertEqual(feed.select(self.parsed("proton-pass"), pkg, soon, True)["version"],
                         "1.46.0")

    def test_partial_rollout_min_version_and_blocklist(self):
        pkg = package("proton-mail", blocked_versions=["1.17.0", "1.16.1"])
        # 1.16.0 is at 50% and 1.8.0 predates signing.
        self.assertIsNone(feed.select(self.parsed("proton-mail"), pkg, NOW))

    def test_changed_hash_is_incident(self):
        with self.assertRaisesRegex(GateError, "INCIDENT"):
            feed.check_against_lock(self.parsed("proton-pass"),
                                    [{"version": "1.46.0", "sha512": "0" * 128}])

    def test_hostile_feeds(self):
        pkg = package("proton-pass")
        good = json.loads(fixture("proton-pass"))
        for where, field, value in (
                ("file", "Url", "http://proton.me/a.rpm"),
                ("file", "Url", "https://evil.test/a.rpm"),
                ("file", "Url", "https://proton.me@evil.test/a.rpm"),
                ("file", "Url", "https://proton.me:x/a.rpm"),
                ("file", "Sha512CheckSum", "abc"),
                ("release", "Version", "1.0; rm -rf /"),
                ("release", "Version", "1.0\n"),
                ("release", "ReleaseDate", "soon")):
            bad = json.loads(json.dumps(good))
            target = bad["Releases"][0]
            (target["File"][1] if where == "file" else target)[field] = value
            with self.assertRaises(GateError, msg=value):
                feed.parse(json.dumps(bad), pkg)
        for raw in (b"not json", b"{}", b'{"Releases": []}', b'{"Releases": [1]}'):
            with self.assertRaises(GateError):
                feed.parse(raw, pkg)


class ConfigTests(unittest.TestCase):
    def test_unknown_key_rejected(self):
        with self.assertRaisesRegex(GateError, "unknown keys"):
            config.validate_package(package("proton-pass", cooldwn_days=1))

    def test_vendor_signed_needs_key(self):
        cfg = package("proton-mail")
        del cfg["vendor_key"]
        with self.assertRaises(GateError):
            config.validate_package(cfg)

    def test_vendor_key_cannot_escape(self):
        with self.assertRaises(GateError):
            config.validate_package(package("proton-mail", vendor_key="keys/vendor/../repo.asc"))
