"""Build an offline ShroudForge catalog from Anvil and a pinned upstream checkout."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from tempfile import NamedTemporaryFile
from zipfile import ZipFile, ZipInfo

from check_sigdb import ROOT, check_file, reject_constant, require, unique_keys

try:
    from jsonschema import Draft202012Validator
except ImportError:
    sys.exit("Install jsonschema 4 with Draft 2020-12 support. See docs/shroudforge.md.")


REVISION = "1ecdb80e7106a1cfe0c29bcc4f3e62a6a7b219a4"
CATALOG = Path("modules/game-runtime/profiles/enshrouded")
SCHEMA = Path("dev/profiles/schemas/profile.schema.json")
SCHEMA_SHA256 = "7ea0c9feb00279be979c8989a60f90fbcee74ea2a40c60068cddee1ad30322e1"
CATALOG_SHA256 = "ed7cae3ac6a6ec18d23069f6823c027a6da9a61a7207c7ebe4b48a1e7e955925"
# These two records predate Kiln's engine catalog. They have exact upstream profiles.
HISTORICAL = {"client/26404966.json", "server/26404334.json"}
# Missing both halves of a previously shared pair must not silently turn it into
# a ShroudForge-only entry. Revisit this list when advancing the catalog pin.
SHARED = {
    "client/26430625.json", "client/27054636.json", "client/27063612.json",
    "client/27093864.json", "client/27234833.json", "client/27410447.json",
    "server/26430253.json", "server/27054986.json", "server/27094742.json",
    "server/27235125.json", "server/27410843.json",
}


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


def upstream(checkout):
    schema = (checkout / SCHEMA).read_bytes()
    require(sha256(schema).hexdigest() == SCHEMA_SHA256, f"expected ShroudForge schema at {REVISION}")
    profiles = read_tree(checkout / CATALOG)
    fingerprint = sha256()
    for filename, data in sorted(profiles.items()):
        fingerprint.update(filename.encode() + b"\0" + sha256(data).digest())
    require(fingerprint.hexdigest() == CATALOG_SHA256, f"expected ShroudForge catalog at {REVISION}")
    return profiles, Draft202012Validator(load(schema, SCHEMA))


def check_profile(name, profile, validator):
    error = next(validator.iter_errors(profile), None)
    if error:
        field = ".".join(map(str, error.absolute_path))
        raise ValueError(f"{name}: schema error at {field}: {error.message[:240]}")
    require(profile["schemaVersion"] == 2 and profile["kfcFormat"] == 4,
            f"{name}: expected a version 2 KFC4 profile")
    provenance = profile.get("provenance", {})
    require(provenance.get("status") == "read-validated"
            and provenance.get("resourceReadValidated") is True
            and profile.get("allowStructuralRevalidation", False) is False,
            f"{name}: expected an exact-image read profile")
    for key in ("timestamp", "size"):
        value = profile["image"][key]
        require(type(value) is int and 0 < value <= 0xffffffff, f"{name}: invalid image.{key}")


def comparable(profile):
    # Provenance also contains authorization flags. Only the descriptive notes may differ.
    provenance = profile.get("provenance", {}).copy()
    provenance.pop("limitations", None)
    return json.dumps({**profile, "provenance": provenance}, sort_keys=True, allow_nan=False)


def assemble(sigdb, checkout):
    baseline, validator = upstream(checkout)
    incoming = read_tree(sigdb / "engine")
    builds = read_tree(sigdb / "builds")
    missing_shared = SHARED - incoming.keys()
    require(not missing_shared, f"missing shared profiles: {sorted(missing_shared)}")
    records = {Path("builds", path): load(data, path) for path, data in builds.items()}
    by_name = {}
    for path, record in records.items():
        check_file(path, record, records)
        build = record.get("steam_build")
        require(type(build) is int and build > 0, f"{path}: invalid Steam build")
        name = f"{path.parts[1]}/{build}.json"
        require(name not in by_name, f"{name}: ambiguous build records")
        by_name[name] = record

    # Each incoming profile must map to a single, explicitly verified executable.
    catalog = baseline.copy()
    status = {name: "historical" for name in baseline}
    for name, raw in incoming.items():
        require(re.fullmatch(r"(client|server)/[1-9][0-9]*\.json", name), f"invalid profile path {name}")
        profile = load(raw, name)
        check_file(Path("engine", name), profile, records)
        record = by_name[name]
        require(record.get("verified") is True, f"{name}: unverified build record")
        check_profile(name, profile, validator)
        if name in baseline:
            previous = load(baseline[name], name)
            require(comparable(previous) == comparable(profile), f"{name}: historical profile conflict")
            status[name] = ("identical" if raw == baseline[name] else
                            "format-only" if previous == profile else "notes-only")
        else:
            catalog[name] = raw
            status[name] = "added"

    missing = sorted(by_name.keys() - incoming.keys())
    for name in missing:
        require(name in HISTORICAL and name in baseline and
                load(baseline[name], name)["image"]["sha256"] == by_name[name]["sha256"],
                f"{name}: build record has no matching engine profile")

    entries = []
    seen = set()
    for name, data in sorted(catalog.items()):
        digest = load(data, name)["image"]["sha256"]
        require(digest not in seen, f"{name}: duplicate executable identity {digest}")
        seen.add(digest)
        entry = {"path": (CATALOG / name).as_posix(), "status": status[name],
                 "imageSha256": digest, "sha256": sha256(data).hexdigest()}
        if name in incoming:
            entry["inputSha256"] = sha256(incoming[name]).hexdigest()
        entries.append(entry)

    manifest = {"format": 1, "shroudforgeRevision": REVISION, "profiles": entries,
                "upstreamOnlyBuildRecords": missing}
    files = {(CATALOG / name).as_posix(): data for name, data in catalog.items()}
    files["manifest.json"] = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode()
    for name in ("Kiln", "ShroudForge"):
        notice = f"licenses/{name}-LICENSE.txt"
        files[notice] = (ROOT.parent / notice).read_bytes()
    return files, Counter(status.values())


def export(sigdb, checkout, output):
    files, counts = assemble(sigdb, checkout)
    require(output.suffix == ".zip", "output must be a .zip file")
    output.parent.mkdir(parents=True, exist_ok=True)
    # ZIP_STORED and fixed metadata keep the artifact independent of clock, OS and zlib.
    temp = NamedTemporaryFile(dir=output.parent, delete=False)
    try:
        with temp, ZipFile(temp, "w") as archive:
            for path, data in sorted(files.items()):
                entry = ZipInfo(path, (1980, 1, 1, 0, 0, 0))
                entry.create_system = 3
                entry.external_attr = 0o100644 << 16
                archive.writestr(entry, data)
        Path(temp.name).replace(output)
    finally:
        Path(temp.name).unlink(missing_ok=True)
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("shroudforge", type=Path, help=f"checkout of bonsaibauer/shroudforge at {REVISION}")
    parser.add_argument("output", type=Path, help="destination ZIP file")
    args = parser.parse_args()
    try:
        counts = export(ROOT, args.shroudforge, args.output)
    except (ValueError, OSError) as error:
        sys.exit(str(error))
    print(f"{args.output}: " + ", ".join(f"{n} {key}" for key, n in sorted(counts.items())))
    print(f"SHA-256 {sha256(args.output.read_bytes()).hexdigest()}")
