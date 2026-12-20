"""Offline tests using a pinned Kiln checkout and temporary Anvil data."""

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from export_kiln import (ROOT, REVISION, VERSION, PackTree, checked_inputs, export, load_builder,
                         pinned_tree, read_tree)
from kiln_evidence import check_evidence, service_evidence


COMMIT = "1" * 40
EPOCH = 1800000000
PROFILE = "sigdb/engine/client/27410447.json"


def encoded(doc):
    return json.dumps(doc).encode()


def add_build_fixture(db, kiln):
    """One temporary Anvil edit for the pack tests and both native readers."""
    shutil.copytree(ROOT, db)
    image = "a" * 64
    profile = json.loads((kiln / PROFILE).read_bytes())
    source = profile["image"]["sha256"]
    record = json.loads((kiln / f"sigdb/builds/client/{source}.json").read_bytes())
    record.update(sha256=image, steam_build=99999999, note="Synthetic offline fixture")
    record.pop("qualified")
    (db / f"builds/client/{image}.json").write_bytes(encoded(record))
    profile["id"] = "enshrouded-client-99999999"
    profile["image"]["sha256"] = image
    (db / "engine/client/99999999.json").write_bytes(encoded(profile))
    addition = db / "symbols/client.d/review-test.json"
    addition.write_bytes(encoded({"format": 1, "side": "client", "constants": {"review/test": {"value": 1}}}))
    return record, profile


class KilnTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = pinned_tree(KILN, "sigdb")
        cls.builder = load_builder(KILN)
        cls.baseline = PackTree(cls.builder, cls.base, REVISION)
        cls.files = {f"sigdb/{name}": raw for name, raw in read_tree(ROOT).items()}
        cls.image = json.loads(cls.base[PROFILE])["image"]["sha256"]
        cls.record = f"sigdb/builds/client/{cls.image}.json"
        cls.original = json.loads(cls.base[cls.record])

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.output = self.work / "kiln-import.zip"

    def evidence(self, record):
        check_evidence(self.builder, self.record, record, self.original, self.baseline, "client", set())

    def test_catalog_round_trip(self):
        checksum = export(ROOT, KILN, self.output, COMMIT, EPOCH)
        self.assertEqual(checksum, export(ROOT, KILN, self.work / "second.zip", COMMIT, EPOCH))
        with ZipFile(self.output) as archive:
            receipt = json.loads(archive.read("receipt.json"))
            self.assertEqual(receipt["anvilRevision"], COMMIT)
            self.assertEqual(receipt["kilnRevision"], REVISION)
            self.assertEqual(receipt["kilnVersion"], VERSION)
            self.assertIn("licenses/Kiln-LICENSE.txt", archive.namelist())
            self.assertIn("licenses/ShroudForge-LICENSE.txt", archive.namelist())
            self.assertEqual({r["profilePath"] for r in receipt["packs"]},
                             {p for p in self.files if p.startswith("sigdb/engine/")})
            self.assertEqual({r["recordPath"] for r in receipt["omittedBuilds"] + receipt["packs"]},
                             {p for p in self.files if p.startswith("sigdb/builds/")})
            seen = set()
            for row in receipt["packs"]:
                data = archive.read(row["path"])
                entry = archive.read(row["entryPath"])
                self.assertEqual(sha256(data).hexdigest(), row["sha256"])
                self.assertEqual(sha256(entry).hexdigest(), row["entrySha256"])
                self.assertNotIn(row["path"], seen)
                seen.add(row["path"])
                self.assertEqual(self.builder.validate(data, json.loads(entry), VERSION), [])
                members = self.builder.read_zip(data)
                manifest = json.loads(members["kiln-pack.json"])
                self.assertEqual(manifest["source"], {"tree": COMMIT, "base": REVISION})
                self.assertEqual(manifest["kiln"], {"min": VERSION, "max": VERSION})
                self.assertEqual(len(manifest["builds"]), 1)
                for key in ("profile", "record"):
                    path = row[key + "Path"]
                    self.assertEqual(members[path], self.files[path])
                    self.assertEqual(row[key + "Sha256"], sha256(self.files[path]).hexdigest())
                if row["baseAlreadyHasProfile"]:
                    self.assertEqual(row["enginePolicy"], "keep installed copy")
                    path = row["regmapPath"]
                    self.assertEqual(members[path], (KILN / path).read_bytes())
                    self.assertEqual(sha256(members[path]).hexdigest(), row["regmapSha256"])
                self.assertFalse(any(path.startswith(("licenses/", "sigdb/symbols/", "sigdb/mods/"))
                                     for path in members))

    def test_new_build_and_overlay(self):
        db = self.work / "sigdb"
        record, profile = add_build_fixture(db, KILN)
        image = record["sha256"]
        export(db, KILN, self.output, COMMIT, EPOCH)
        with ZipFile(self.output) as archive:
            rows = json.loads(archive.read("receipt.json"))["packs"]
            row = next(r for r in rows if r["imageSha256"] == image)
            self.assertFalse(row["baseAlreadyHasProfile"])
            self.assertIsNone(row["regmapPath"])
            self.assertIsNone(row["regmapSha256"])
            self.assertFalse(row["parts"]["regmap"])
            members = self.builder.read_zip(archive.read(row["path"]))
            self.assertEqual(json.loads(members[row["profilePath"]]), profile)
            overlay = json.loads(members["sigdb/overlay/client.json"])
            self.assertEqual(overlay["constants"]["review/test"], {"value": 1})
        record["note"] = "Updated explanation at the same second"
        (db / f"builds/client/{image}.json").write_bytes(encoded(record))
        export(db, KILN, self.output, COMMIT, EPOCH)
        with ZipFile(self.output) as archive:
            rows = json.loads(archive.read("receipt.json"))["packs"]
            other = next(r for r in rows if r["imageSha256"] == image)
            self.assertNotEqual(other["path"], row["path"])

    def test_invalid_identity_and_old_profile(self):
        profile = json.loads(self.files[PROFILE])
        for key, value, error in (("target", "enshrouded_server.exe", "target disagrees"),
                                  ("id", "beta_invalid", "profile ID"),
                                  ("schemaVersion", 2.0, "invalid schemaVersion"),
                                  ("image", {**profile["image"], "size": 12345}, "historical profile conflict")):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, error):
                checked_inputs({**self.files, PROFILE: encoded({**profile, key: value})}, self.base)
        for key, value in (("steam_build", "27410447"), ("svn", True)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                checked_inputs({**self.files, self.record: encoded({**self.original, key: value})}, self.base)

    def test_missing_duplicate_and_ambiguous(self):
        for path in (PROFILE, self.record):
            incomplete = self.files.copy()
            incomplete.pop(path)
            with self.assertRaisesRegex(ValueError, "missing"):
                checked_inputs(incomplete, self.base)
        with self.assertRaisesRegex(ValueError, "duplicate key"):
            checked_inputs({**self.files, PROFILE: b'{"id":"a","id":"b"}'}, self.base)
        path = f"sigdb/builds/client/{'d' * 64}.json"
        with self.assertRaisesRegex(ValueError, "ambiguous identity"):
            checked_inputs({**self.files, path: encoded({**self.original, "sha256": "d" * 64})}, self.base)

    def test_evidence_and_identity_cannot_disappear(self):
        for field, value in (("services", {}), ("qualified", {}), ("verified", 1), ("record", 2.0),
                              ("pdb", "enshrouded_server.pdb"), ("codeview", "A" * 32 + "-55"),
                              ("note", " "), ("declared", {}), ("holds", None), ("qualified", [True])):
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.evidence({**self.original, field: value})
        for field, value in (("evidence", []), ("date", "not a date"), ("level", "lab"),
                              ("symbols", {}), ("constants", None)):
            record = deepcopy(self.original)
            record["services"]["core"][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.evidence(record)
        record = deepcopy(self.original)
        record["symbols"]["SimStep"] = "0x1"
        with self.assertRaisesRegex(ValueError, "changed measured"):
            self.evidence(record)

    def test_holds_and_qualifications(self):
        feature = next(iter(self.baseline.definitions("client")["features"]))
        valid = {"level": "static", "date": "2026-12-19", "evidence": "Fixture observation"}
        record = deepcopy(self.original)
        record["qualified"]["test.feature"] = valid
        record["holds"] = [{"feature": feature, "reason": "Review in progress"}]
        record["note"] = "Clarification of earlier notes"
        record["services"]["core"].update(level="lab", evidence="Synthetic lab run")
        self.evidence(record)
        for field, value in (("date", "2026-02-30"), ("evidence", 1), ("with", []), ("with", [1]),
                             ("level", None), ("side", "server")):
            bad = {**valid, field: value}
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.evidence({**record, "qualified": {**record["qualified"], "test.feature": bad}})
        for hold in (None, {}, {"feature": feature}, {"feature": "unknown", "reason": "typo"},
                     {"capability": feature, "reason": "wrong kind"}, {"feature": feature, "reason": []}):
            with self.subTest(hold=hold), self.assertRaises(ValueError):
                self.evidence({**record, "holds": [hold]})

    def test_unclaimed_or_dropped_results(self):
        for section in ("symbols", "features", "constants"):
            for action in ("add", "drop"):
                record = deepcopy(self.original)
                if action == "add":
                    record[section]["unknown"] = True if section == "features" else "0x1"
                else:
                    record[section].pop(next(iter(record[section])))
                with self.subTest(section=section, action=action), self.assertRaises(ValueError):
                    self.evidence(record)
        record = deepcopy(self.original)
        probe = next(key for key in record["services"]["core"]["symbols"] if key.startswith("@"))
        record["symbols"][probe] = "0x1"
        with self.assertRaisesRegex(ValueError, "probe"):
            self.evidence(record)

    def test_unresolved_names(self):
        path = next(p for p in self.base if p.startswith("sigdb/builds/client/5d9ef2f1"))
        old = json.loads(self.base[path])
        for section in ("symbols", "features", "constants"):
            record = deepcopy(old)
            key = next(key for svc in record["services"].values()
                       for key, level in svc[section].items() if level == "unresolved")
            record[section][key] = True if section == "features" else "0x1"
            with self.subTest(section=section), self.assertRaisesRegex(ValueError, "unresolved"):
                service_evidence(path, record, old)
        record = deepcopy(self.original)
        record["services"]["core"]["unresolved"] = {"SimStep": "contradictory"}
        with self.assertRaisesRegex(ValueError, "unclaimed"):
            self.evidence(record)

    def test_drift_never_replaces_previous_output(self):
        checkout = self.work / "kiln"
        for name in ("sigdb", "regmap"):
            shutil.copytree(KILN / name, checkout / name)
        self.output.write_bytes(b"previous result")
        for name, pattern in (("regmap", "client/*.json"), ("sigdb", "engine/client/*.json")):
            path = next((checkout / name).glob(pattern))
            original = path.read_bytes()
            path.write_bytes(original + b" ")
            with self.assertRaisesRegex(ValueError, "expected Kiln"):
                export(ROOT, checkout, self.output, COMMIT, EPOCH)
            self.assertEqual(self.output.read_bytes(), b"previous result")
            path.write_bytes(original)
        script = checkout / "tools/packs/buildpack.py"
        script.parent.mkdir(parents=True)
        script.write_text("raise AssertionError('unverified code ran')")
        with self.assertRaisesRegex(ValueError, "expected Kiln"):
            load_builder(checkout)

    def test_bad_metadata(self):
        for commit, epoch in (("main", EPOCH), (COMMIT, True), (COMMIT, -1)):
            with self.assertRaises(ValueError):
                export(ROOT, KILN, self.output, commit, epoch)
            self.assertFalse(self.output.exists())


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(f"usage: {sys.argv[0]} KILN_CHECKOUT")
    KILN = Path(sys.argv.pop())
    unittest.main(verbosity=2)
