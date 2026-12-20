"""Offline regression cases for the comparison of the two loader outputs."""

from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

import export_kiln
import export_shroudforge
from test_export_kiln import COMMIT, EPOCH, add_build_fixture
from verify_consumers import CATALOG, SHROUDFORGE, compare, read_shroudforge, report, verify


PATH = "client/27410447.json"
NAME = (CATALOG / PATH).as_posix()
IMAGE = {"sha256": "a" * 64}
PROOF = {"resourceReadValidated": True, "limitations": ["Original note"]}
PROFILE = {"image": IMAGE, "provenance": PROOF}
ROW = {"side": "client", "build": 27410447, "profile": PROFILE}


class ComparisonTests(unittest.TestCase):
    def test_one_new_build_reaches_both_readers(self):
        with TemporaryDirectory() as tmp:
            db = Path(tmp, "sigdb")
            record, _ = add_build_fixture(db, KILN_INPUT)
            packs, catalog = Path(tmp, "packs.zip"), Path(tmp, "profiles.zip")
            export_kiln.export(db, KILN_INPUT, packs, COMMIT, EPOCH)
            export_shroudforge.export(db, SF_INPUT, catalog)
            summary = verify(packs, catalog, KILN_READER, SF_READER, db)
            self.assertIn(f"| client | 99999999 | `{record['sha256']}` | added |", summary)

    def test_only_descriptive_notes_may_differ(self):
        profile = {**PROFILE, "provenance": {**PROOF, "limitations": ["More detail"]}}
        compare([ROW], {NAME: profile}, {PATH})
        for change in ({"image": {"sha256": "b" * 64}},
                       {"provenance": {**PROOF, "resourceReadValidated": 1}},
                       {"allowStructuralRevalidation": True}):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "disagree"):
                compare([ROW], {NAME: {**profile, **change}}, {PATH})

    def test_missing_duplicate_or_wrong_side_stops_comparison(self):
        cases = [([], {NAME: PROFILE}), ([ROW], {}), ([ROW, ROW], {NAME: PROFILE}),
                 ([{**ROW, "side": "server"}], {NAME: PROFILE})]
        for rows, catalog in cases:
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                compare(rows, catalog, {PATH})

    def test_catalog_inventory_and_hashes(self):
        raw = json.dumps(PROFILE).encode()
        entry = {"path": NAME, "sha256": sha256(raw).hexdigest(), "imageSha256": IMAGE["sha256"]}
        for rows, error in (([], "archive and manifest"), ([entry, entry], "duplicate"),
                            ([{**entry, "sha256": "0" * 64}], "artifact hash"),
                            ([{**entry, "imageSha256": "0" * 64}], "image hash")):
            with self.subTest(error=error), ZipFile(BytesIO(), "w") as archive:
                archive.writestr(NAME, raw)
                archive.writestr("manifest.json", json.dumps({
                    "format": 1, "shroudforgeRevision": SHROUDFORGE, "profiles": rows}))
                with self.assertRaisesRegex(ValueError, error):
                    read_shroudforge(archive)

    def test_report_separates_notes_and_omissions(self):
        receipt = {"anvilRevision": "a" * 40,
                   "packs": [{"side": "client", "steamBuild": 27410447, "imageSha256": IMAGE["sha256"]}],
                   "omittedBuilds": [{"side": "server", "steamBuild": 26404334}]}
        manifest = {"profiles": [{"path": NAME, "status": "notes-only"}],
                    "upstreamOnlyBuildRecords": ["server/26404334.json"]}
        summary = report(receipt, manifest)
        self.assertIn("notes-only", summary)
        self.assertIn("server/26404334.json", summary)
        with self.assertRaisesRegex(ValueError, "omitted"):
            report(receipt, {**manifest, "upstreamOnlyBuildRecords": []})


if __name__ == "__main__":
    if len(sys.argv) != 5:
        sys.exit(f"usage: {sys.argv[0]} KILN SHROUDFORGE KILN_READER SHROUDFORGE_READER")
    KILN_INPUT, SF_INPUT, KILN_READER, SF_READER = map(Path, sys.argv[1:])
    del sys.argv[1:]
    unittest.main(verbosity=2)
