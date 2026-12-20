"""Check Kiln's format-2 records without upgrading or inventing runtime evidence."""

from datetime import date
import re

from check_sigdb import TARGETS, require


RANK = {"unresolved": 0, "static": 1, "lab": 2, "seen": 3}
SECTIONS = ("symbols", "constants", "features")


def text(value):
    return isinstance(value, str) and value.strip()


def proof(context, claim, before):
    require(isinstance(claim, dict), f"{context}: missing proof")
    level = claim.get("level")
    require(isinstance(level, str) and RANK.get(level, 0) > 0, f"{context}: invalid level")
    require(text(claim.get("evidence")), f"{context}: missing evidence")
    stamp = claim.get("date")
    try:
        require(isinstance(stamp, str) and date.fromisoformat(stamp).isoformat() == stamp, "date")
    except ValueError:
        raise ValueError(f"{context}: invalid evidence date") from None
    if before:
        require(RANK[level] >= RANK[before["level"]], f"{context}: degraded level")
        require(stamp >= before["date"], f"{context}: older evidence")
        if level != before["level"]:
            require(claim["evidence"].strip() != before["evidence"].strip(),
                    f"{context}: higher level without new evidence")


def service_evidence(path, rec, base):
    services = rec.get("services")
    earlier = base.get("services", {})
    require(isinstance(services, dict) and services, f"{path}: missing services")
    require(earlier.keys() <= services.keys(), f"{path}: removed historical service")
    require(isinstance(rec.get("declared"), dict), f"{path}: missing declared counts")
    seen = {key: set() for key in SECTIONS}
    for section in SECTIONS:
        require(isinstance(rec.get(section), dict), f"{path}: missing {section} results")
    for name, claim in services.items():
        context = f"{path}: service {name}"
        before = earlier.get(name, {})
        proof(context, claim, before)
        unresolved = claim.get("unresolved", {})
        require(isinstance(unresolved, dict), f"{context}: invalid unresolved map")
        unresolved_names = set()
        for section in SECTIONS:
            levels = claim.get(section)
            old = before.get(section, {})
            require(isinstance(levels, dict), f"{context}: missing {section}")
            require(old.keys() <= levels.keys(), f"{context}: removed historical {section}")
            require(seen[section].isdisjoint(levels), f"{context}: duplicate {section}")
            seen[section].update(levels)
            for key, level in levels.items():
                label = f"{context} {section}/{key}"
                require(isinstance(level, str) and level in RANK, f"{label}: invalid level")
                rank = RANK[level]
                require(rank <= RANK[claim["level"]], f"{label}: exceeds service level")
                if key in old:
                    require(rank >= RANK[old[key]], f"{label}: degraded level")
                    if rank > RANK[old[key]]:
                        require(claim["evidence"].strip() != before["evidence"].strip(),
                                f"{label}: higher level without new evidence")
                if level == "unresolved":
                    unresolved_names.add(key)
                    require(text(unresolved.get(key)), f"{label}: missing reason")
                    if section == "features":
                        require(rec[section].get(key) is False, f"{label}: unresolved feature must be false")
                    else:
                        require(key not in rec[section], f"{label}: unresolved name has a value")
                elif section == "symbols" and key.startswith("@"):
                    require(key not in rec[section], f"{label}: probe has a top-level value")
                else:
                    value = rec[section].get(key)
                    valid = value is True if section == "features" else (
                        isinstance(value, str) and re.fullmatch("-?0x[0-9a-fA-F]+", value))
                    require(valid, f"{label}: missing resolved value")
                    if key in old and old[key] != "unresolved":
                        require(value == base[section][key], f"{label}: changed measured result")
        require(unresolved.keys() == unresolved_names, f"{context}: unclaimed unresolved reason")
    for section in SECTIONS:
        require(rec[section].keys() <= seen[section], f"{path}: {section} without service evidence")
        count = rec["declared"].get(section)
        # Several old records counted names before later additions to their service maps.
        # Allow their original counts only while the same names are still present.
        unchanged = (base and count == base["declared"][section] and
                     len(seen[section]) == sum(len(item[section]) for item in earlier.values()))
        require(type(count) is int and (count == len(seen[section]) or unchanged),
                f"{path}: inconsistent {section} count")


def check_evidence(builder, path, rec, base, tree, side, capabilities):
    base = base or {}
    problems = builder.record_problems(rec, side, rec["sha256"])
    require(not problems, f"{path}: {', '.join(problems)}")
    require(rec["verified"] is True and type(rec["record"]) is int, f"{path}: expected verified record 2")
    require(text(rec.get("note")), f"{path}: missing build evidence")
    require(isinstance(rec.get("codeview"), str) and re.fullmatch("[a-fA-F0-9]{32}-[0-9]+", rec["codeview"]),
            f"{path}: invalid codeview")
    require(rec.get("pdb") == TARGETS[side][:-4] + ".pdb", f"{path}: pdb disagrees with side")
    for key in ("codeview", "svn", "pdb", "steam_build"):
        require(not base or rec.get(key) == base.get(key), f"{path}: changed historical {key}")
    service_evidence(path, rec, base)
    previous = base.get("qualified", {})
    qualified = rec.get("qualified", {})
    require(previous.keys() <= qualified.keys(), f"{path}: removed historical qualification")
    for name, value in qualified.items():
        context = f"{path}: qualified {name}"
        old = previous.get(name)
        proof(context, value, old)
        require(value.keys() <= {"level", "date", "evidence", "with"}, f"{context}: unexpected field")
        if "with" in value:
            require(value["with"] and value["with"] == sorted(set(value["with"])), f"{context}: invalid with")
        if old:
            require(set(old.get("with", [])) <= set(value.get("with", [])), f"{context}: removed qualification")
            if value.get("with") != old.get("with"):
                require(value["evidence"].strip() != old["evidence"].strip(), f"{context}: missing new evidence")

    definitions = tree.definitions(side)
    features = set(definitions["features"])
    features.update(f"sig/{name}" for name in definitions.get("sigs", {}))
    features.update(f"sig/{name}" for name, sym in definitions["symbols"].items()
                    if isinstance(sym, dict) and "sig" in sym)
    for hold in base.get("holds", []):
        require(hold in rec.get("holds", []), f"{path}: removed historical hold")
    for hold in rec.get("holds", []):
        require(hold.keys() <= {"feature", "capability", "reason"}, f"{path}: unexpected hold field")
        if "feature" in hold:
            require(hold["feature"] in features, f"{path}: unknown held feature {hold['feature']}")
        else:
            name = hold["capability"]
            require(name not in features and (side, name) in capabilities, f"{path}: unknown held capability {name}")
