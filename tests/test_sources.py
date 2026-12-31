import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from engine import sources
from engine.common import Problem, Settings, load_packages, version_key

NOW = datetime(2026, 12, 24, tzinfo=timezone.utc)
PROTON = {"type": "json", "url": "https://v.example/version.json", "list": "Releases",
          "only": {"CategoryName": "Stable", "RolloutPercentage": 1}, "version": "Version",
          "date": "ReleaseDate", "files": "File", "file_url": "Url", "file_sha512": "Sha512CheckSum"}


def proton(version, date, channel="Stable", rollout=1, formats=("deb", "rpm"), **changes):
    files = [{"Url": f"https://proton.me/x/{version}/app.{f}", "Sha512CheckSum": "ab" * 64} for f in formats]
    return {"CategoryName": channel, "Version": version, "ReleaseDate": date,
            "RolloutPercentage": rollout, "File": files, **changes}


def ask(releases, **env):
    settings = Settings(env)
    package = {"name": "demo", "folder": Path("."), "source": PROTON}
    with mock.patch.object(sources, "fetch", return_value=json.dumps({"Releases": releases}).encode()):
        return sources.newest(package, settings, NOW)


class JsonSource(unittest.TestCase):
    def test_picks_newest_finished_stable_release(self):
        answer = ask([proton("1.9.0", "2026-11-01"), proton("1.10.0", "2026-12-01T10:00:00Z"),
                      proton("1.11.0", "2026-12-02", rollout=0.2), proton("2.0.0", "2026-12-02", "Beta"),
                      proton("1.12.0", "2026-12-23")])
        self.assertEqual(answer["version"], "1.10.0")
        self.assertTrue(answer["rpm"]["url"].endswith(".rpm") and answer["deb"]["url"].endswith(".deb"))

    def test_waiting_period(self):
        fresh = [proton("1.0.0", "2026-12-23")]
        self.assertIsNone(ask(fresh))
        self.assertEqual(ask(fresh, WAIT_DAYS="0")["version"], "1.0.0")
        self.assertEqual(ask(fresh, SKIP_WAIT="true")["version"], "1.0.0")

    def test_skips_versions_without_an_enabled_format(self):
        both = [proton("1.0.0", "2026-12-01"), proton("1.1.0", "2026-12-02", formats=["deb"])]
        self.assertEqual(ask(both, PUBLISH_APT="false")["version"], "1.0.0")
        self.assertEqual(ask(both)["version"], "1.1.0")

    def test_no_matching_files_fails_even_with_zero_wait(self):
        with self.assertRaisesRegex(Problem, "no matching"):
            ask([proton("1.0", "2026-12-01", formats=("dmg",))], SKIP_WAIT="true")

    def test_withdrawal_prevents_rediscovery(self):
        with mock.patch.dict(PROTON, exclude=["2.0"]):
            denied = proton("2.0", "2026-11-01")
            self.assertIsNone(ask([denied]))
            self.assertEqual(ask([denied, proton("1.0", "2026-10-01")])["version"], "1.0")

    def test_an_untidy_old_release_does_not_matter(self):
        old = proton("1.0.0", "2026-11-01", formats=["rpm", "rpm"])
        self.assertEqual(ask([old, proton("1.1.0", "2026-12-01")])["version"], "1.1.0")

    def test_bad_data_is_a_problem(self):
        for bad in ([], ["text"], [{"CategoryName": "Stable", "RolloutPercentage": 1}],
                    [proton("1.0; rm -rf /", "2026-12-01")], [proton("../1", "2026-12-01")],
                    [proton("1.0", "someday")], [proton("1.0", "2026-12-01", formats=["rpm", "rpm"])]):
            with self.assertRaises(Problem, msg=bad):
                ask(bad)


class OtherSources(unittest.TestCase):
    def package(self, folder, source):
        return {"name": "demo", "folder": Path(folder), "source": source,
                "rpm": {"match": "*x86_64.rpm"}}

    def test_github(self):
        def asset(name):
            return {"browser_download_url": f"https://github.com/a/b/{name}", "digest": "sha256:" + "0" * 64}
        reply = json.dumps([{"tag_name": "v1.2.0", "draft": False, "prerelease": False,
                             "published_at": "2026-12-01T00:00:00Z",
                             "assets": [asset("d.aarch64.rpm"), asset("d.x86_64.rpm")]}]).encode()
        with mock.patch.object(sources, "fetch", return_value=reply):
            answer = sources.newest(self.package(".", {"type": "github", "repo": "a/b"}), Settings({}), NOW)
        self.assertEqual((answer["version"], sources.checksum(answer["rpm"])[0]), ("1.2.0", "sha256"))
        self.assertNotIn("deb", answer)

    def test_script_runs_without_secrets(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "demo.sh").write_text(
                'echo "{\\"version\\": \\"3.0\\", \\"rpm\\": {\\"url\\": \\"token=$GH_TOKEN\\"}}"\n')
            with mock.patch.dict("os.environ", GH_TOKEN="secret"):
                answer = sources.newest(self.package(tmp, {"type": "script", "run": "demo.sh"}), Settings({}))
            self.assertEqual(answer["rpm"]["url"], "token=")
            with self.assertRaises(Problem):
                sources.newest(self.package(tmp, {"type": "script", "run": "../demo.sh"}), Settings({}))

    def test_misspelled_setting(self):
        with self.assertRaisesRegex(Problem, "rep0"):
            sources.newest(self.package(".", {"type": "github", "repo": "a/b", "rep0": "x"}), Settings({}))


    def test_link_reads_version_from_final_address(self):
        ends = {"https://v.example/rpm": "https://cdn.example/linux/x64/1.0.177/App.rpm",
                "https://v.example/deb": "https://cdn.example/app_1.0.177_amd64.deb"}
        package = self.package(".", {"type": "link", "rpm": "https://v.example/rpm",
                                     "deb": "https://v.example/deb"})
        with mock.patch.object(sources, "follow", side_effect=lambda u: (ends[u], "2026-12-01T00:00:00+00:00")):
            answer = sources.newest(package, Settings({}), NOW)
        self.assertEqual((answer["version"], "rpm" in answer, "deb" in answer), ("1.0.177", True, True))
        with self.assertRaisesRegex(Problem, "allow_no_checksum"):
            sources.checksum(answer["rpm"])
        self.assertEqual(sources.checksum(answer["rpm"], True), (None, None))
        with self.assertRaises(Problem):  # a broken checksum is never waved through
            sources.checksum({"url": "x", "sha256": "abc"}, True)

    def test_two_files_cannot_claim_one_package(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = '[source]\ntype = "github"\nrepo = "a/b"\n'
            (Path(tmp) / "one.toml").write_text(source)
            (Path(tmp) / "two.toml").write_text(source + '[deb]\nname = "one"\n')
            with self.assertRaisesRegex(SystemExit, "same deb"):
                load_packages(tmp)


class Small(unittest.TestCase):
    def test_no_checksum_or_insecure_address(self):
        with self.assertRaises(Problem):
            sources.checksum({"url": "x", "sha512": "abc"})
        with self.assertRaises(Problem):
            sources.fetch("http://example.com/")

    def test_versions(self):
        self.assertGreater(version_key("1.10"), version_key("1.9"))
        self.assertGreater(version_key("1.0.1"), version_key("1.0"))

    def test_settings(self):
        self.assertEqual(Settings({"PUBLISH_APT": "false"}).formats, ["rpm"])
        for bad in ({"PUBLISH_RPM": "yes"}, {"KEEP_VERSIONS": "0"},
                    {"PUBLISH_RPM": "false", "PUBLISH_APT": "false"}):
            with self.assertRaises(SystemExit):
                Settings(bad)
