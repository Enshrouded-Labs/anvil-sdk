"""Check the signature database offline without loading a game or a loader."""

import json
import re
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1] / "sigdb"
TARGETS = {"client": "enshrouded.exe", "server": "enshrouded_server.exe"}
# The first server record and type catalog predate explicit identity fields.
LEGACY_SERVER = "c5c9fe50c6398d2adedd98923c2d04bf9d9b4af64c1447ac167cdf8f874ff84f"


def unique_keys(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"duplicate key {key!r}")
        obj[key] = value
    return obj


def reject_constant(value):
    raise ValueError(f"invalid JSON number {value}")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def load(data, path):
    try:
        return json.loads(data.decode("utf-8"), object_pairs_hook=unique_keys,
                          parse_constant=reject_constant)
    except ValueError as error:
        raise ValueError(f"{path}: {error}") from error


def read_tree(directory):
    require(directory.is_dir() and not directory.is_symlink(), f"missing or linked {directory}")
    files = {}
    for path in sorted(directory.rglob("*")):
        require(not path.is_symlink(), f"linked input {path}")
        if path.suffix.lower() == ".json":
            require(path.is_file() and path.suffix == ".json", f"invalid JSON path {path}")
            files[path.relative_to(directory).as_posix()] = path.read_bytes()
    return files


def comparable(profile):
    # Provenance also contains authorization flags. Only the descriptive notes may differ.
    provenance = profile.get("provenance", {}).copy()
    provenance.pop("limitations", None)
    return json.dumps({**profile, "provenance": provenance}, sort_keys=True, allow_nan=False)


def check_file(path, doc, files):
    group = path.parts[0]
    if group in ("evidence", "foreign", "capabilities"):
        return  # Historical evidence and loader-specific records get JSON checks only.
    if group == "shroudforge":
        return  # Checked as a whole by check_shroudforge.check_area.
    require(isinstance(doc, dict), "expected a JSON object")
    if group == "symbols":
        side = doc.get("side")
        require(isinstance(side, str) and side in TARGETS, "invalid symbol side")
        base = Path(group, f"{side}.json")
        service = Path(group, f"{side}.d", path.name)
        require(path in (base, service), "path disagrees with symbol side")
        if "extends" in doc:
            parent = Path("server.d", path.name)
            require(side == "client" and path == service and doc["extends"] == parent.as_posix(),
                    f"expected a client overlay of {parent}")
            require(Path(group, parent) in files, f"missing base {parent}")
        return

    require(group in ("builds", "engine", "types", "typealias", "programs", "mods"),
            f"unrecognized directory {group}")
    require(len(path.parts) == 3 and path.parts[1] in TARGETS, "expected a side directory")
    side = path.parts[1]
    digest = path.stem
    if group == "engine":
        image = doc.get("image")
        require(isinstance(image, dict), "missing image object")
        digest = image.get("sha256")
        require(doc.get("target") == TARGETS[side], "target disagrees with side")
        require(doc.get("id") == f"enshrouded-{side}-{path.stem}", "profile ID disagrees with path")
    require(isinstance(digest, str) and re.fullmatch("[0-9a-f]{64}", digest), "invalid SHA-256")
    record = files.get(Path("builds", side, f"{digest}.json"))
    require(isinstance(record, dict), f"missing {side} build record for {digest}")
    legacy = side == "server" and digest == LEGACY_SERVER

    if group == "engine":
        require(str(record.get("steam_build")) == path.stem, "Steam build disagrees with profile")
    elif group == "builds":
        require(doc.get("sha256") == digest, "sha256 disagrees with filename")
        require(doc.get("side", side if legacy else None) == side, "build side disagrees with path")
    else:
        require(doc.get("side") == side, "catalog side disagrees with path")
        if not (legacy and group == "types" and "exe_sha256" not in doc):
            require(doc.get("exe_sha256") == digest, "exe_sha256 disagrees with filename")


def main():
    try:
        files = {Path(path): load(data, path) for path, data in read_tree(ROOT).items()}
    except (ValueError, OSError) as error:
        sys.exit(str(error))

    for side in TARGETS:
        if Path("symbols", f"{side}.json") not in files:
            sys.exit(f"missing symbols/{side}.json")
        if not any(path.parts[:2] == ("builds", side) for path in files):
            sys.exit(f"missing {side} build records")
    for path, doc in files.items():
        try:
            check_file(path, doc, files)
        except ValueError as error:
            sys.exit(f"{path}: {error}")

    sys.dont_write_bytecode = True  # importing the area's check must leave no __pycache__ in the checkout
    from check_shroudforge import check_area
    try:
        anchors = check_area(files)
    except ValueError as error:
        sys.exit(str(error))

    builds = sum(path.parts[0] == "builds" for path in files)
    profiles = sum(path.parts[0] == "engine" for path in files)
    print(f"Checked {len(files)} JSON files, {builds} build records, {profiles} engine profiles, "
          f"{anchors['added']} ShroudForge anchors added ({anchors['partial']} with fields not compared), "
          f"{anchors['not_added']} not added.")


if __name__ == "__main__":
    main()
