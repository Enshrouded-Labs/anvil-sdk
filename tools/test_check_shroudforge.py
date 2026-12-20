"""Offline tests of the sigdb/shroudforge/ checks. No executable or loader checkout is needed."""

from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.dont_write_bytecode = True  # importing the tools under test must leave no __pycache__ in the checkout
from check_sigdb import ROOT, load, read_tree
from check_shroudforge import AREA, check_area, compose, digest


SIDES = ("client", "server")


def database():
    return {Path(path): load(data, path) for path, data in read_tree(ROOT).items()}


def profile_builds(docs, side):
    """(Steam build, SHA-256) of every executable with an engine profile on the side."""
    out = []
    for path, doc in docs.items():
        if path.parts[:2] == ("engine", side):
            out.append((int(path.stem), doc["image"]["sha256"]))
    return sorted(out)


class Fixture:
    """A synthetic area: one constant captured from a pattern, with results for every supported build."""

    def __init__(self):
        self.docs = {p: d for p, d in database().items() if p.parts[0] != AREA}
        for side in SIDES:
            self.docs[Path(AREA, "symbols", f"{side}.json")] = {"format": 1, "side": side, "symbols": {},
                                                                "constants": {}, "features": {}}
        self.docs[Path(AREA, "symbols", "server.d", "test.json")] = {
            "format": 1, "side": "server",
            "symbols": {"@sf/test.Site": {"find": [{"pattern": "8B 41 {sf/test.value:d8} C3"}]},
                        "sf/test.Function": {"find": [{"pattern": "48 8D 05 {sf/test.data:rel32} C3"}]}},
            "constants": {"sf/test.value": {"min_votes": 1}}, "features": {}}
        self.anchors = {"format": 1, "anchors": {}, "not_added": {}}
        for side in SIDES:
            builds = [b for b, _ in profile_builds(self.docs, side)]
            self.anchors["anchors"][f"sf:{side}:code.test.value"] = {
                "kind": "layout", "what": "A test field", "sf": "test.cpp:1", "sf_builds": [1] + builds,
                "names": ["sf/test.value"], "expect": {"sf/test.value": {"value": "0x10"}},
                "expect_from": "sf-source"}
            self.anchors["anchors"][f"sf:{side}:code.test.data"] = {
                "kind": "witness", "what": "Test bytes", "sf": "test.cpp:2", "sf_builds": builds,
                "names": ["sf/test.data"], "witness": {"sf/test.data": "00 01"}}
        self.docs[Path(AREA, "anchors", "test.json")] = self.anchors
        self.results()

    def results(self):
        for path in [p for p in self.docs if p.parts[:2] == (AREA, "results")]:
            del self.docs[path]
        for side in SIDES:
            composed = compose(self.docs, side)
            for build, sha in profile_builds(self.docs, side):
                self.docs[Path(AREA, "results", side, f"{sha}.json")] = {
                    "format": 1, "side": side, "sha256": sha, "steam_build": build,
                    "resolver": "test", "definitions": digest(composed),
                    "symbols": {"sf/test.Function": "0x1000", "sf/test.data": "0x2000"},
                    "constants": {"sf/test.value": "0x10"}, "probes": ["@sf/test.Site"], "features": {},
                    "unresolved": {}, "witnesses": {"sf/test.data": "00 01"}}

    def result(self, side="client"):
        return next(d for p, d in self.docs.items() if p.parts[:3] == (AREA, "results", side))


class ShroudForgeTests(unittest.TestCase):
    def setUp(self):
        self.fixture = Fixture()

    def fails(self, pattern):
        with self.assertRaisesRegex(ValueError, pattern):
            check_area(self.fixture.docs)

    def test_repository_passes(self):
        check_area(database())

    def test_fixture_passes(self):
        self.assertEqual(check_area(self.fixture.docs), {"added": 4, "partial": 0, "not_added": 0})

    def test_kiln_definitions_stay_selected_by_their_exporter(self):
        from export_kiln import GROUPS
        self.assertNotIn(AREA, GROUPS)

    def test_names_need_the_prefix(self):
        definition = self.fixture.docs[Path(AREA, "symbols", "server.d", "test.json")]
        definition["constants"]["test.other"] = {"min_votes": 1}
        self.fails("expected an sf/ name")

    def fixed_value(self):
        """A fixed 0 pinned by a probe of its own that captures nothing, named by an anchor on both sides."""
        definition = self.fixture.docs[Path(AREA, "symbols", "server.d", "test.json")]
        definition["symbols"]["@sf/test.Zero"] = {"find": [{"pattern": "8B 01 C3"}]}
        definition["constants"]["sf/test.zero"] = {"value": 0, "comment": "pinned by @sf/test.Zero: mov eax,[rcx]"}
        for side in SIDES:
            builds = [b for b, _ in profile_builds(self.fixture.docs, side)]
            self.fixture.anchors["anchors"][f"sf:{side}:code.test.zero"] = {
                "kind": "layout", "what": "A field at +0", "sf": "test.cpp:4", "sf_builds": builds,
                "names": ["sf/test.zero"], "expect": {"sf/test.zero": {"value": "0x0"}},
                "expect_from": "sf-source"}
        self.fixture.results()
        for path, result in self.fixture.docs.items():
            if path.parts[:2] == (AREA, "results"):
                result["constants"]["sf/test.zero"] = "0x0"
                result["probes"] = sorted(result["probes"] + ["@sf/test.Zero"])
        return definition

    def test_fixed_values_are_pinned(self):
        definition = self.fixed_value()
        check_area(self.fixture.docs)
        definition["constants"]["sf/test.zero"]["comment"] = "From the source"
        self.fails("needs a comment 'pinned by")

    def test_fixed_value_needs_its_probe_to_resolve(self):
        # The resolver reports a fixed value as resolved even when its probe matches nothing. The anchor does not
        # list the probe, so only the pin itself can refuse the entry.
        self.fixed_value()
        result = self.fixture.result("server")
        result["probes"].remove("@sf/test.Zero")
        result["unresolved"]["@sf/test.Zero"] = "0 matches"
        self.fails(r"sf/test.zero is fixed by @sf/test.Zero, which does not resolve on server \d+: 0 matches")

    def test_fixed_value_belongs_to_an_anchor(self):
        self.fixed_value()
        for side in SIDES:
            del self.fixture.anchors["anchors"][f"sf:{side}:code.test.zero"]
        self.fails("has a fixed value but is no anchor's name")

    def test_fields_not_compared(self):
        anchor = self.fixture.anchors["anchors"]["sf:client:code.test.value"]
        anchor["not_compared"] = {}
        self.fails("not_compared must map each field")
        anchor["not_compared"] = {"size 16": " "}
        self.fails("not_compared must map each field")
        anchor["not_compared"] = {"size 16": "No instruction holds it."}
        self.fixture.anchors["not_added"]["sf:client:code.test.other"] = "No instruction holds it."
        self.assertEqual(check_area(self.fixture.docs), {"added": 4, "partial": 1, "not_added": 1})

    def test_kiln_cannot_use_the_prefix(self):
        self.fixture.docs[Path("symbols", "server.json")]["constants"]["sf/clash"] = {"value": 1}
        self.fails("uses ShroudForge's sf/ prefix")

    def test_helper_names_carry_their_area(self):
        definition = self.fixture.docs[Path(AREA, "symbols", "server.d", "test.json")]
        definition["symbols"]["@sf/other.Site"] = definition["symbols"].pop("@sf/test.Site")
        self.fails("must start with sf/test.")

    def test_name_defined_twice(self):
        self.fixture.docs[Path(AREA, "symbols", "server.d", "twin.json")] = {
            "format": 1, "side": "server", "constants": {"sf/test.value": {"min_votes": 1}}}
        self.fails("defined twice")

    def test_client_overlay_rules(self):
        self.fixture.docs[Path(AREA, "symbols", "client.d", "test.json")] = {
            "format": 1, "side": "client", "extends": "server.d/other.json"}
        self.fails("expected a client overlay of server.d/test.json")

    def test_stale_results(self):
        definition = self.fixture.docs[Path(AREA, "symbols", "server.d", "test.json")]
        definition["symbols"]["@sf/test.Site"]["find"][0]["pattern"] = "8B 42 {sf/test.value:d8} C3"
        self.fails("made from other definitions")

    def test_comment_needs_no_new_results(self):
        definition = self.fixture.docs[Path(AREA, "symbols", "server.d", "test.json")]
        definition["constants"]["sf/test.value"]["comment"] = "Explained"
        check_area(self.fixture.docs)

    def test_results_list_every_name(self):
        del self.fixture.result()["constants"]["sf/test.value"]
        self.fails("constants disagree with definitions")

    def test_results_identity(self):
        self.fixture.result()["steam_build"] += 1
        self.fails("Steam build disagrees")

    def test_value_must_reproduce_shroudforge(self):
        self.fixture.result("server")["constants"]["sf/test.value"] = "0x18"
        self.fails("ShroudForge has 0x10")

    def test_unresolved_entry_is_not_added(self):
        result = self.fixture.result()
        del result["constants"]["sf/test.value"]
        result["unresolved"]["sf/test.value"] = "0 captures, need 1"
        self.fails("does not resolve")

    def test_per_build_values(self):
        anchor = self.fixture.anchors["anchors"]["sf:client:code.test.value"]
        builds = [b for b, _ in profile_builds(self.fixture.docs, "client")]
        anchor["expect"] = {"sf/test.value": {"builds": {str(b): "0x10" for b in builds[1:]}}}
        anchor["expect_from"] = "sf-rule"
        self.fails(f"no ShroudForge value for sf/test.value on client {builds[0]}")

    def test_every_supported_build_has_results(self):
        result = self.fixture.result("server")
        del self.fixture.docs[Path(AREA, "results", "server", f"{result['sha256']}.json")]
        self.fails(f"no results for server {result['steam_build']}")

    def test_witness_bytes(self):
        self.fixture.result()["witnesses"]["sf/test.data"] = "00 02"
        self.fails("expected 00 01")

    def test_type_anchor(self):
        anchors = self.fixture.anchors["anchors"]
        builds = [b for b, _ in profile_builds(self.fixture.docs, "client")]
        anchors["sf:client:code.test.type"] = {
            "kind": "data", "what": "A type", "sf": "test.cpp:3", "sf_builds": builds,
            "type": {"qualifiedName": "keen::ecs::CurrentTransform", "size": "0x38"}}
        check_area(self.fixture.docs)
        anchors["sf:client:code.test.type"]["type"]["size"] = "0x40"
        self.fails("has size 56")
        anchors["sf:client:code.test.type"]["type"] = {"qualifiedName": "keen::NotAType"}
        self.fails("not in the client .* type catalog")

    def test_anchor_listed_once(self):
        self.fixture.anchors["not_added"]["sf:client:code.test.value"] = "Twice"
        self.fails("invalid or repeated anchor")

    def test_not_added_needs_a_reason(self):
        self.fixture.anchors["not_added"]["sf:client:code.test.other"] = " "
        self.fails("needs a reason")

    def test_patterns_use_the_resolvers_grammar(self):
        # The resolver's parser skips text it does not know, so a malformed byte would silently leave the pattern.
        definition = self.fixture.docs[Path(AREA, "symbols", "server.d", "test.json")]
        site = definition["symbols"]["@sf/test.Site"]["find"][0]
        for pattern in ("8B 41 {sf/test.value:d8} C3 4G", "8B 41 {sf/test.value:d8} C3C", "8B 41 {sf/test.value:d9} C3"):
            site["pattern"] = pattern
            self.fixture.results()
            self.fails("invalid pattern")
        site["pattern"] = "8B 41 {sf/test.value:d8} C3"
        definition["constants"]["sf/test.value"] = {"min_vote": 2}
        self.fixture.results()
        self.fails("unexpected field")

    def test_results_list_only_declared_names(self):
        self.fixture.result()["unresolved"]["sf/test.other"] = "no match"
        self.fails("unresolved lists a name the definitions do not declare")

    def test_results_keep_fixed_values(self):
        # A fixed value is copied by the resolver, so results that disagree with it were not made from these
        # definitions, whatever their digest says.
        definition = self.fixed_value()
        definition["constants"]["sf/test.zero"]["value"] = 8
        for path, result in self.fixture.docs.items():
            if path.parts[:2] == (AREA, "results"):
                result["definitions"] = digest(compose(self.fixture.docs, path.parts[2]))
        self.fails("sf/test.zero is fixed at 0x8, the results have 0x0")

    def test_anchors_cite_shroudforge_lines(self):
        self.fixture.anchors["anchors"]["sf:client:code.test.value"]["sf"] = "ShroudForge's source"
        self.fails("sf must cite")

    def test_every_anchor_is_compared(self):
        del self.fixture.anchors["anchors"]["sf:client:code.test.value"]["expect"]
        self.fails("nothing compares the entry")


if __name__ == "__main__":
    unittest.main()
