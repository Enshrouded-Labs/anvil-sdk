"""Check the ShroudForge signatures in sigdb/shroudforge/ offline, without a game or a loader.

The area keeps ShroudForge's anchors apart from Kiln's definitions:

  shroudforge/symbols/<side>.json, <side>.d/<area>.json   definitions in the symbol format of sigdb/symbols/
  shroudforge/results/<side>/<sha256>.json                what those definitions resolve to on one executable
  shroudforge/anchors/<area>.json                         ShroudForge's anchors, their names, ShroudForge's own
                                                          values and the anchors left out with a reason

Every name starts with "sf/" ("@sf/" for a probe). The results come from tools/resolve_shroudforge.py. This
check compares them with the definitions and with ShroudForge's values, and needs no executable.
"""

from hashlib import sha256
import json
import re
from pathlib import Path

from check_sigdb import TARGETS, require


AREA = "shroudforge"
SECTIONS = ("symbols", "constants", "features")
FILE_KEYS = {"format", "side", "comment", "extends", "remove"} | set(SECTIONS)
HOLE = re.compile(r"\{([^}:]+):(d8|d16|d32|s32|rel32)\}")
NAME = re.compile(r"@?sf/[A-Za-z0-9_./-]+")
HEX = re.compile(r"0x[0-9a-f]+")
BYTES = re.compile(r"[0-9A-F]{2}( [0-9A-F]{2})*")
KINDS = ("code", "data", "layout", "witness")
SOURCES = ("sf-source", "sf-profile", "sf-rule")
ANCHOR_KEYS = {"kind", "what", "sf", "sf_builds", "names", "expect", "expect_from", "witness", "type", "not_compared",
               "comment"}
PIN = re.compile(r"pinned by (@sf/\S+?):")
# A pattern token besides a typed hole. Kiln's resolver skips text its parser does not know, so a typo would silently
# drop out of the pattern instead of failing.
TOKEN = re.compile(r"[0-9A-Fa-f]{2}|\?\?")
ENTRY_KEYS = {"symbols": {"find", "comment"}, "constants": {"min_votes", "value", "comment"},
              "features": {"symbols", "constants", "comment"}}
STRATEGY_KEYS = {"pattern", "scope", "offset", "comment"}
CITE = re.compile(r"[\w./-]+:\d+(-\d+)?(,\d+(-\d+)?)*( \([^()]+\))?")
RESULT_KEYS = {"format", "side", "sha256", "steam_build", "resolver", "definitions", "symbols", "constants",
               "probes", "features", "unresolved", "witnesses"}


def holes(doc):
    """Every (name, kind) a pattern in a definition file captures."""
    for entry in doc.get("symbols", {}).values():
        for strategy in entry.get("find", []) if isinstance(entry, dict) else []:
            pattern = strategy.get("pattern", "") if isinstance(strategy, dict) else ""
            yield from HOLE.findall(pattern)


def overlay(base, over):
    """The client composition of tools/sigport/sides.py: replace or add by name, then apply remove."""
    out = {section: dict(base.get(section, {})) for section in SECTIONS}
    for section in SECTIONS:
        out[section].update(over.get(section, {}))
        for name in over.get("remove", {}).get(section, []):
            out[section].pop(name, None)
    return out


def compose(docs, side):
    """<side>.json plus the side's composed .d files as one doc, like Kiln's sides.merged. Names given twice fail."""
    root = Path(AREA, "symbols")
    base = docs.get(root / f"{side}.json")
    require(isinstance(base, dict), f"missing {AREA}/symbols/{side}.json")
    parts = {}
    for path, doc in docs.items():
        if len(path.parts) == 4 and path.parts[:3] == (AREA, "symbols", f"{side}.d"):
            parts[path.name] = doc
    if side == "client":
        for path, doc in docs.items():
            if len(path.parts) == 4 and path.parts[:3] == (AREA, "symbols", "server.d") and path.name not in parts:
                parts[path.name] = doc
    merged = {section: dict(base.get(section, {})) for section in SECTIONS}
    for name in sorted(parts):
        part = parts[name]
        if "extends" in part:
            part = overlay(docs[root / part["extends"]], part)
        for section in SECTIONS:
            for key, value in part.get(section, {}).items():
                require(key not in merged[section], f"{AREA} {side}: {section[:-1]} {key} is defined twice")
                merged[section][key] = value
    return merged


def declared(doc):
    """(symbols incl. probes, constants, features) a composed doc declares, captured names included."""
    symbols, constants = set(doc["symbols"]), set(doc["constants"])
    for name, kind in holes(doc):
        (symbols if kind == "rel32" else constants).add(name)
    return symbols, constants, set(doc["features"])


def strip(value):
    if isinstance(value, dict):
        return {k: strip(v) for k, v in value.items() if k != "comment"}
    if isinstance(value, list):
        return [strip(v) for v in value]
    return value


def digest(doc):
    """SHA-256 of a composed doc without its comments: a results file must have been made from these definitions."""
    text = json.dumps(strip({s: doc[s] for s in SECTIONS}), sort_keys=True, separators=(",", ":"))
    return sha256(text.encode()).hexdigest()


def check_definition(path, doc, docs):
    require(path.parts[1] == "symbols", "unexpected path")
    require(doc.get("format") == 1 and doc.keys() <= FILE_KEYS, "expected a format 1 definition file")
    side = doc.get("side")
    require(side in TARGETS, "invalid symbol side")
    base = Path(AREA, "symbols", f"{side}.json")
    require(path == base or (len(path.parts) == 4 and path.parts[2] == f"{side}.d"),
            "path disagrees with symbol side")
    if "extends" in doc:
        parent = f"server.d/{path.name}"
        require(side == "client" and path != base and doc["extends"] == parent,
                f"expected a client overlay of {parent}")
        require(Path(AREA, "symbols", parent) in docs, f"missing base {parent}")
    for section in SECTIONS:
        entries = doc.get(section, {})
        require(isinstance(entries, dict), f"invalid {section}")
        for name, entry in entries.items():
            require(NAME.fullmatch(name) and isinstance(entry, dict), f"{section} {name!r}: expected an sf/ name")
            require(not name.startswith("@") or section == "symbols", f"{name}: only symbols can be probes")
            require(entry.keys() <= ENTRY_KEYS[section], f"{section} {name}: unexpected field")
    for name, entry in doc.get("symbols", {}).items():
        find = entry.get("find")
        require(isinstance(find, list) and find, f"{name}: expected find strategies")
        for strategy in find:
            require(isinstance(strategy, dict) and strategy.keys() <= STRATEGY_KEYS, f"{name}: unexpected field")
            tokens = strategy.get("pattern").split() if isinstance(strategy.get("pattern"), str) else []
            require(tokens and all(TOKEN.fullmatch(t) or HOLE.fullmatch(t) for t in tokens),
                    f"{name}: invalid pattern: expected bytes, ?? and typed holes separated by spaces")
            scope = strategy.get("scope", {"symbol": "", "size": 1})
            require(isinstance(scope, dict) and scope.keys() == {"symbol", "size"} and isinstance(scope["symbol"], str)
                    and type(scope["size"]) is int and scope["size"] > 0, f"{name}: invalid scope")
            require(type(strategy.get("offset", 0)) is int, f"{name}: invalid offset")
    for name, _ in holes(doc):
        require(NAME.fullmatch(name) and not name.startswith("@"), f"hole {name!r}: expected an sf/ name")
    for name, entry in doc.get("constants", {}).items():
        votes = entry.get("min_votes", 1)
        require(type(votes) is int and votes > 0, f"{name}: invalid min_votes")
        # A fixed value is only for a value no displacement or immediate holds. A probe of the same file pins it.
        if "value" in entry:
            pin = PIN.match(entry.get("comment", ""))
            require(type(entry["value"]) is int and pin and pin.group(1) in doc.get("symbols", {}),
                    f"{name}: a fixed value needs a comment 'pinned by @sf/<probe of this file>: ...'")


def kiln_names(docs):
    for path, doc in docs.items():
        if path.parts[0] == "symbols" and isinstance(doc, dict):
            for section in SECTIONS:
                for name in doc.get(section, {}):
                    yield path, name
            for name, _ in holes(doc):
                yield path, name


def check_results(path, doc, docs, sides):
    require(len(path.parts) == 4 and path.parts[2] in TARGETS and path.suffix == ".json", "unexpected path")
    side, sha = path.parts[2], path.stem
    record = docs.get(Path("builds", side, f"{sha}.json"))
    require(isinstance(record, dict), f"missing {side} build record for {sha}")
    require(doc.keys() == RESULT_KEYS and doc["format"] == 1, "expected a format 1 results file")
    require(doc["side"] == side and doc["sha256"] == sha, "identity disagrees with path")
    require(doc["steam_build"] == record.get("steam_build"), "Steam build disagrees with build record")
    composed, names = sides[side]
    require(doc["definitions"] == digest(composed),
            "made from other definitions: run tools/resolve_shroudforge.py again")
    symbols, constants, features = names
    unresolved = doc["unresolved"]
    require(isinstance(unresolved, dict) and all(isinstance(v, str) and v for v in unresolved.values()),
            "invalid unresolved map")
    require(set(unresolved) <= symbols | constants, "unresolved lists a name the definitions do not declare")
    probes = doc["probes"]
    require(isinstance(probes, list) and probes == sorted(set(probes)), "invalid probes")
    for section in ("symbols", "constants"):
        require(isinstance(doc[section], dict) and all(isinstance(v, str) and HEX.fullmatch(v)
                                                       for v in doc[section].values()), f"invalid {section}")
    require(isinstance(doc["features"], dict) and set(doc["features"]) == features
            and all(type(v) is bool for v in doc["features"].values()), "features disagree with definitions")
    listed = [*doc["symbols"], *probes, *doc["constants"], *unresolved]
    require(len(listed) == len(set(listed)), "a name is listed twice")
    require(set(doc["symbols"]) | set(probes) | (set(unresolved) & symbols) == symbols,
            "symbols disagree with definitions")
    require(all(name.startswith("@") for name in probes) and not any(n.startswith("@") for n in doc["symbols"]),
            "probes and symbols are mixed up")
    require(set(doc["constants"]) | (set(unresolved) & constants) == constants,
            "constants disagree with definitions")
    # The resolver reports a fixed value as it is defined, so a results file that differs was made from other
    # definitions, whatever its digest says.
    for name, entry in composed["constants"].items():
        if "value" in entry and name in doc["constants"]:
            require(doc["constants"][name] == f"{entry['value']:#x}",
                    f"{name} is fixed at {entry['value']:#x}, the results have {doc['constants'][name]}")
    require(isinstance(doc["witnesses"], dict) and all(isinstance(v, str) and BYTES.fullmatch(v)
                                                       for v in doc["witnesses"].values()), "invalid witnesses")


def profiles(docs, side):
    """Steam builds of the side with an engine profile: the executables this database supports."""
    return {int(p.stem) for p in docs if p.parts[:2] == ("engine", side) and p.stem.isdigit()}


def type_entry(docs, side, sha, name):
    catalog = docs.get(Path("types", side, f"{sha}.json"))
    if not isinstance(catalog, dict):
        return None
    found = [t for t in catalog.get("types", []) if isinstance(t, dict) and t.get("qualifiedName") == name]
    return found[0] if len(found) == 1 else None


def check_anchor(key, anchor, side, sides, results, docs):
    require(isinstance(anchor, dict) and anchor.keys() <= ANCHOR_KEYS, f"{key}: unexpected field")
    require(anchor.get("kind") in KINDS, f"{key}: invalid kind")
    for field in ("what", "sf"):
        require(isinstance(anchor.get(field), str) and anchor[field].strip(), f"{key}: missing {field}")
    require(all(CITE.fullmatch(part) for part in anchor["sf"].split("; ")),
            f"{key}: sf must cite ShroudForge's file and lines, e.g. path/file.cpp:12-20,31; other/file.h:7")
    builds = anchor.get("sf_builds")
    require(isinstance(builds, list) and builds and all(type(b) is int for b in builds)
            and builds == sorted(set(builds)), f"{key}: invalid sf_builds")
    checked = {build: sha for build, sha in results[side].items() if build in builds}
    missing = sorted(b for b in builds if b in profiles(docs, side) and b not in checked)
    require(not missing, f"{key}: no results for {side} {', '.join(map(str, missing))}")
    require(checked, f"{key}: no results for any build ShroudForge supports it on")
    names = anchor.get("names", [])
    symbols, constants, _ = sides[side][1]
    require(isinstance(names, list) and names == list(dict.fromkeys(names))
            and all(n in symbols | constants for n in names), f"{key}: names are not declared on the {side}")
    expect, witness, typed = anchor.get("expect", {}), anchor.get("witness", {}), anchor.get("type")
    require(expect or witness or typed, f"{key}: nothing compares the entry with ShroudForge's value")
    # Fields ShroudForge defines for the anchor that no name, witness or type entry compares, each with the reason.
    partial = anchor.get("not_compared")
    require(partial is None or (isinstance(partial, dict) and partial and all(
        isinstance(k, str) and k.strip() and isinstance(v, str) and v.strip() for k, v in partial.items())),
        f"{key}: not_compared must map each field not compared to the reason")
    # A fixed value is only as good as the instruction that implies it, so its probe must match wherever the
    # anchor is checked, whether or not the anchor lists the probe.
    composed = sides[side][0]
    pins = {name: PIN.match(composed["constants"][name].get("comment", "")).group(1)
            for name in names if "value" in composed["constants"].get(name, {})}
    require(not expect or anchor.get("expect_from") in SOURCES, f"{key}: invalid expect_from")
    require(isinstance(expect, dict) and set(expect) <= set(names), f"{key}: expect names an undeclared name")
    require(isinstance(witness, dict) and set(witness) <= set(names) - constants
            and all(isinstance(v, str) and BYTES.fullmatch(v) for v in witness.values()),
            f"{key}: invalid witness")
    for build, sha in sorted(checked.items()):
        doc = docs[Path(AREA, "results", side, f"{sha}.json")]
        found = {**doc["symbols"], **doc["constants"], **{p: True for p in doc["probes"]}}
        for name in names:
            require(name in found, f"{key}: {name} does not resolve on {side} {build}: "
                                   f"{doc['unresolved'].get(name, 'not listed')}")
        for name, probe in sorted(pins.items()):
            require(probe in doc["probes"], f"{key}: {name} is fixed by {probe}, which does not resolve on "
                                            f"{side} {build}: {doc['unresolved'].get(probe, 'not listed')}")
        for name, rule in expect.items():
            if "value" in rule:
                require(rule.keys() == {"value"} and HEX.fullmatch(rule["value"]), f"{key}: invalid expect")
                want = rule["value"]
            else:
                per = rule.get("builds")
                require(rule.keys() == {"builds"} and isinstance(per, dict), f"{key}: invalid expect")
                want = per.get(str(build))
                require(isinstance(want, str) and HEX.fullmatch(want),
                        f"{key}: no ShroudForge value for {name} on {side} {build}")
            require(found[name] == want, f"{key}: {name} is {found[name]} on {side} {build}, "
                                         f"ShroudForge has {want}")
        for name, data in witness.items():
            require(doc["witnesses"].get(name) == data, f"{key}: {name} reads "
                                                       f"{doc['witnesses'].get(name)} on {side} {build}, expected {data}")
        if typed is not None:
            require(isinstance(typed, dict) and typed.keys() <= {"qualifiedName", "size"}
                    and isinstance(typed.get("qualifiedName"), str), f"{key}: invalid type")
            entry = type_entry(docs, side, sha, typed["qualifiedName"])
            require(entry is not None, f"{key}: {typed['qualifiedName']} is not in the {side} {build} type catalog")
            if "size" in typed:
                require(entry.get("size") == int(typed["size"], 16),
                        f"{key}: {typed['qualifiedName']} has size {entry.get('size')} on {side} {build}")
    return set(witness), partial is not None


def check_area(docs):
    """Cross-file checks of sigdb/shroudforge/. Returns the number of anchors added, of those added with fields not
    compared (partial) and of those not added."""
    counts = {"added": 0, "partial": 0, "not_added": 0}
    area = {path: doc for path, doc in docs.items() if path.parts[0] == AREA}
    if not area:
        return counts
    for path, name in kiln_names(docs):
        require(not name.lstrip("@").startswith("sf/"), f"{path}: {name} uses ShroudForge's sf/ prefix")
    for path, doc in area.items():
        require(isinstance(doc, dict), f"{path}: expected a JSON object")
        require(len(path.parts) >= 3 and path.parts[1] in ("symbols", "results", "anchors"),
                f"{path}: unrecognized directory")
        if path.parts[1] == "symbols":
            try:
                check_definition(path, doc, docs)
            except ValueError as error:
                raise ValueError(f"{path}: {error}") from None
    # A name no anchor lists is a helper of its file (a probe or a function a pattern is scoped to). Its first part
    # is the file's area, so two areas can never define the same helper.
    listed = {name for doc in area.values() if "anchors" in doc
              for anchor in doc["anchors"].values() for name in anchor.get("names", [])}
    for path, doc in area.items():
        if path.parts[1] == "symbols" and len(path.parts) == 4:
            names = [n for section in SECTIONS for n in doc.get(section, {})] + [n for n, _ in holes(doc)]
            for name in names:
                require(name in listed or name.lstrip("@").startswith(f"sf/{path.stem}."),
                        f"{path}: {name} is no anchor's name, so it must start with sf/{path.stem}.")
    sides = {}
    for side in TARGETS:
        composed = compose(docs, side)
        sides[side] = (composed, declared(composed))
        for name, entry in composed["constants"].items():
            require("value" not in entry or name in listed,
                    f"{AREA} {side}: {name} has a fixed value but is no anchor's name")
    results = {side: {} for side in TARGETS}
    for path, doc in sorted(area.items()):
        if path.parts[1] == "results":
            try:
                check_results(path, doc, docs, sides)
            except ValueError as error:
                raise ValueError(f"{path}: {error}") from None
            results[path.parts[2]][doc["steam_build"]] = path.stem
    seen, witnessed = set(), {side: set() for side in TARGETS}
    for path, doc in sorted(area.items()):
        if path.parts[1] != "anchors":
            continue
        require(len(path.parts) == 3 and doc.get("format") == 1, f"{path}: expected a format 1 anchor file")
        require(doc.keys() <= {"format", "comment", "source", "anchors", "not_added"}, f"{path}: unexpected field")
        for key, anchor in doc.get("anchors", {}).items():
            match = re.fullmatch(r"sf:(client|server):\S+", key)
            require(match and key not in seen, f"{path}: invalid or repeated anchor {key}")
            seen.add(key)
            try:
                got, partial = check_anchor(key, anchor, match.group(1), sides, results, docs)
            except ValueError as error:
                raise ValueError(f"{path}: {error}") from None
            witnessed[match.group(1)] |= got
            counts["added"] += 1
            counts["partial"] += partial
        for key, reason in doc.get("not_added", {}).items():
            require(re.fullmatch(r"sf:(client|server):\S+", key) and key not in seen,
                    f"{path}: invalid or repeated anchor {key}")
            require(isinstance(reason, str) and reason.strip(), f"{path}: {key} needs a reason")
            seen.add(key)
            counts["not_added"] += 1
    for side in TARGETS:
        for build, sha in results[side].items():
            got = set(docs[Path(AREA, "results", side, f"{sha}.json")]["witnesses"])
            require(got == witnessed[side], f"{AREA}/results/{side}/{sha}.json: witnesses disagree with anchors")
    return counts
