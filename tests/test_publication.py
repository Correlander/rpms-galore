"""Offline checks for the GitHub operations which the package tests simulate."""
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from engine import promote, sources
from engine.common import GitHub, Problem, file_hash, published
from tests.support import FolderStore


class Publication(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(tmp.name)

    def test_all_files_attached_before_publication(self):
        with patch("engine.common.run") as run:
            GitHub("a/b").upload("demo-1", ["a.rpm", "release.json", "release.json.asc"], "demo", "notes")
        run.assert_called_once()
        self.assertEqual(run.call_args.args[:3], ("gh", "release", "create"))
        self.assertEqual(run.call_args.args[-3:], ("a.rpm", "release.json", "release.json.asc"))

    def test_legacy_record_requires_independent_digest(self):
        folder = Path("releases/demo-1")
        folder.mkdir(parents=True)
        store = FolderStore(folder.parent, "")
        record = folder / "release.json"
        record.write_text('{"name":"demo","version":"1"}')
        package = {"name": "demo", "source": {}, "legacy": {"demo-1": file_hash(record)}}
        self.assertEqual(published(store, store.releases(), package, object())[0]["tag"], "demo-1")
        package["source"]["exclude"] = ["1"]
        self.assertEqual(published(store, store.releases(), package, object()), [])
        record.write_text(record.read_text() + " ")
        with self.assertRaisesRegex(Problem, "legacy digest"):
            published(store, store.releases(), package, object())

    def test_source_must_match_the_version(self):
        package = {"source": {"source_tag": "a/b/v{version}", "source_manifest": "package.json"}}
        with patch.object(sources, "fetch", side_effect=[b'{"sha":"123"}',
                                                      b'{"version":"2","license":"GPL-3.0"}']):
            with self.assertRaisesRegex(Problem, "source version"):
                sources.source_code(package, "1")

    def test_interrupted_apt_publish_can_restore_all_three_files(self):
        live = Path("live")
        live.mkdir()
        new = Path("site/apt")
        new.mkdir(parents=True)
        for name in promote.FILES:
            (live / name).write_text("old")
            (new / name).write_text("new")

        def gh(*args):
            if args[2] == "download":
                shutil.copytree(live, promote.BACKUP)
            else:
                for path in args[5:]:
                    if path == new / "InRelease":
                        raise Problem("interrupted")
                    shutil.copy(path, live)

        releases = {"apt": {"assets": set(promote.FILES)}}
        with patch.dict(os.environ, GH_REPO="a/b"), patch.object(GitHub, "releases", return_value=releases), \
                patch.object(promote, "run", gh), patch.object(promote, "fetch",
                    side_effect=lambda u: (live / Path(u).name).read_bytes()):
            with self.assertRaisesRegex(Problem, "interrupted"):
                promote.promote("https://example.org/apt")
            self.assertTrue(promote.READY.exists())
            self.assertEqual((live / "Packages").read_text(), "new")
            promote.replace(promote.BACKUP, "https://example.org/apt")
            self.assertTrue(all((live / f).read_text() == "old" for f in promote.FILES))
