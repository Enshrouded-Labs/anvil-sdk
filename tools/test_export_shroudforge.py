"""Exercise the real pinned catalog and isolated synthetic builds, offline."""

from hashlib import sha256
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from check_sigdb import ROOT, read_tree
from export_shroudforge import CATALOG, SCHEMA, SHARED, REVISION, assemble, export


def edit(path, **updates):
    data = json.loads(path.read_bytes())
    path.write_bytes(json.dumps({**data, **updates}).encode())


class ExportTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        self.db = self.work / "sigdb"
        for name in ("builds", "engine"):
            shutil.copytree(ROOT / name, self.db / name)
        self.profile = self.db / "engine/client/27410447.json"
        self.output = self.work / "catalog.zip"

    def add_build(self, digest="a" * 64):
        """Make a fixture from a real profile without changing the checked-in files."""
        build = 99999999
        path = self.db / f"engine/client/{build}.json"
        profile = json.loads(self.profile.read_bytes())
        profile["id"] = f"enshrouded-client-{build}"
        profile["image"]["sha256"] = digest
        path.write_bytes(json.dumps(profile).encode())
        record = self.db / f"builds/client/{digest}.json"
        record.write_bytes(json.dumps({"side": "client", "record": 2, "steam_build": build,
                                       "verified": True, "sha256": digest}).encode())
        return path, record

    def test_real_catalog_and_determinism(self):
        export(self.db, UPSTREAM, self.output)
        again = self.work / "second.zip"
        export(self.db, UPSTREAM, again)
        self.assertEqual(self.output.read_bytes(), again.read_bytes())
        historical = read_tree(UPSTREAM / CATALOG)
        with ZipFile(self.output) as archive:
            manifest = json.loads(archive.read("manifest.json"))
            self.assertEqual(manifest["shroudforgeRevision"], REVISION)
            rows = manifest["profiles"]
            self.assertEqual(len(archive.namelist()), len(rows) + 3)
            for name, original in historical.items():
                self.assertEqual(archive.read((CATALOG / name).as_posix()), original)
            for row in rows:
                self.assertEqual(sha256(archive.read(row["path"])).hexdigest(), row["sha256"])
            shared = {(CATALOG / name).as_posix() for name in SHARED}
            matches = {r["path"] for r in rows if r["status"] in
                       ("identical", "format-only", "notes-only")}
            self.assertTrue(shared <= matches)
            for name in ("Kiln", "ShroudForge"):
                notice = f"licenses/{name}-LICENSE.txt"
                self.assertEqual(archive.read(notice), (ROOT.parent / notice).read_bytes())

    def test_provenance_notes_preserve_the_original(self):
        profile = json.loads(self.profile.read_bytes())
        profile["provenance"]["limitations"].append("Test note")
        self.profile.write_bytes(json.dumps(profile).encode())
        files, _ = assemble(self.db, UPSTREAM)
        name = CATALOG / "client" / self.profile.name
        self.assertEqual(files[name.as_posix()], (UPSTREAM / name).read_bytes())
        row = next(r for r in json.loads(files["manifest.json"])["profiles"]
                   if r["path"] == name.as_posix())
        self.assertEqual(row["status"], "notes-only")
        self.assertEqual(row["inputSha256"], sha256(self.profile.read_bytes()).hexdigest())

    def test_additive_export(self):
        path, _ = self.add_build()
        export(self.db, UPSTREAM, self.output)
        with ZipFile(self.output) as archive:
            name = (CATALOG / "client" / path.name).as_posix()
            self.assertEqual(archive.read(name), path.read_bytes())
            rows = json.loads(archive.read("manifest.json"))["profiles"]
            self.assertEqual([r["status"] for r in rows if r["path"] == name], ["added"])

    def test_missing_build_record(self):
        _, record = self.add_build()
        record.unlink()
        with self.assertRaisesRegex(ValueError, "missing client build record"):
            export(self.db, UPSTREAM, self.output)
        self.assertFalse(self.output.exists())

    def test_unpaired_build(self):
        path, _ = self.add_build()
        path.unlink()
        with self.assertRaisesRegex(ValueError, "no matching engine profile"):
            assemble(self.db, UPSTREAM)

    def test_missing_historical_input(self):
        self.profile.unlink()
        with self.assertRaisesRegex(ValueError, "missing shared profiles"):
            assemble(self.db, UPSTREAM)

    def test_wrong_identity_or_schema(self):
        path, _ = self.add_build()
        valid = path.read_bytes()
        for field, value, error in [
            ("target", "enshrouded_server.exe", "target disagrees"),
            ("id", "beta_123", "profile ID disagrees"),
            ("resourceLayout", {}, "schema error"),
            ("schemaVersion", 3, "schema error"),
            ("allowStructuralRevalidation", True, "schema error|exact-image"),
        ]:
            with self.subTest(field=field):
                path.write_bytes(valid)
                edit(path, **{field: value})
                with self.assertRaisesRegex(ValueError, error):
                    assemble(self.db, UPSTREAM)

    def test_unverified_or_ambiguous(self):
        _, record = self.add_build()
        edit(record, verified=1)
        with self.assertRaisesRegex(ValueError, "unverified build"):
            assemble(self.db, UPSTREAM)
        edit(record, verified=True)
        second = record.with_name("b" * 64 + ".json")
        shutil.copy(record, second)
        edit(second, sha256=second.stem)
        with self.assertRaisesRegex(ValueError, "ambiguous build"):
            assemble(self.db, UPSTREAM)

    def test_duplicate_image(self):
        other = json.loads((self.db / "engine/server/27410843.json").read_bytes())
        self.add_build(other["image"]["sha256"])
        with self.assertRaisesRegex(ValueError, "duplicate executable identity"):
            assemble(self.db, UPSTREAM)

    def test_duplicate_keys(self):
        self.profile.write_text('{"id":"old","id":"new"}')
        with self.assertRaisesRegex(ValueError, "duplicate key"):
            assemble(self.db, UPSTREAM)

    def test_conflict_keeps_last_good_archive(self):
        original = self.profile.read_bytes()
        export(self.db, UPSTREAM, self.output)
        good = self.output.read_bytes()
        for section, key, value in [("image", "timestamp", 42),
                                    ("provenance", "ecsReadValidated", False)]:
            with self.subTest(section=section):
                profile = json.loads(original)
                profile[section][key] = value
                self.profile.write_bytes(json.dumps(profile).encode())
                with self.assertRaisesRegex(ValueError, "historical profile conflict|schema error"):
                    export(self.db, UPSTREAM, self.output)
                self.assertEqual(self.output.read_bytes(), good)

    def test_modified_pin(self):
        pinned = self.work / "upstream"
        shutil.copytree(UPSTREAM / CATALOG, pinned / CATALOG)
        (pinned / SCHEMA).parent.mkdir(parents=True)
        shutil.copy(UPSTREAM / SCHEMA, pinned / SCHEMA)
        (pinned / CATALOG / "server/1024233.json").unlink()
        with self.assertRaisesRegex(ValueError, "expected ShroudForge catalog"):
            assemble(self.db, pinned)
        (pinned / SCHEMA).write_text("{}")
        with self.assertRaisesRegex(ValueError, "expected ShroudForge schema"):
            assemble(self.db, pinned)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(f"usage: {sys.argv[0]} SHROUDFORGE_CHECKOUT")
    UPSTREAM = Path(sys.argv.pop())
    unittest.main(verbosity=2)
