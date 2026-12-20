"""Produce offline Kiln review packs using the pinned release's builder and validator."""

import argparse
from contextlib import redirect_stdout
from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO, StringIO
import json
from pathlib import Path
import re
import runpy
import sys
from tempfile import NamedTemporaryFile, TemporaryDirectory
from types import SimpleNamespace
from zipfile import ZipFile, ZipInfo

from check_sigdb import ROOT, TARGETS, check_file, comparable, load, read_tree, require
from kiln_evidence import check_evidence


VERSION = "0.2.0-dev.33.18"
REVISION = "502a33d88f8c7d693251302165dad6606bb2253d"
PINS = {
    "sigdb": "cc4443df84e0cdb8210d8af8a0b0dc6aa22c32337991866bf87fab935f9fab7a",
    "regmap": "500455acf58f27c6ad697cbbe07ecae3c5bcc3dfc31cb19d28cbc6baad13196b",
    "tools/packs/buildpack.py": "a755d5dcdbf0abfac17e0ff4fd79b4f4aa79866a2fb93992d032b57e6da55fd2",
    "tools/sigport/sides.py": "17093eab0951ced663b647b28d6eaa41b9b3456e8dac07a55891d87bf641963a",
}
HISTORICAL = {("client", 26404966), ("server", 26404334)}
GROUPS = ("builds", "engine", "types", "typealias", "programs", "symbols")
NOTICES = ("BuildingTools", "EMF", "Greeneye-QuickDeposit-Find", "GreeneyeGameHud", "Kiln",
           "ShroudForge", "ShroudedEngineTweaks", "TownPortals", "WorstMap")


def digest(files):
    result = sha256()
    for path, data in sorted(files.items()):
        result.update(path.encode() + b"\0" + sha256(data).digest())
    return result.hexdigest()


def pinned_tree(checkout, group):
    data = {f"{group}/{name}": raw for name, raw in read_tree(checkout / group).items()}
    require(digest(data) == PINS[group], f"expected Kiln {REVISION} {group}")
    return data


def load_builder(checkout):
    # Only checked bytes reach the interpreter. Keep the checkout itself off sys.path.
    with TemporaryDirectory() as tmp:
        for path in ("tools/packs/buildpack.py", "tools/sigport/sides.py"):
            data = (checkout / path).read_bytes()
            require(sha256(data).hexdigest() == PINS[path], f"expected Kiln {REVISION} {path}")
            target = Path(tmp, path)
            target.parent.mkdir(parents=True)
            target.write_bytes(data)
        saved = sys.path[:]
        previous = sys.modules.pop("sides", None)
        try:
            return SimpleNamespace(**runpy.run_path(str(Path(tmp, "tools/packs/buildpack.py"))))
        finally:
            sys.path[:] = saved
            sys.modules.pop("sides", None)
            if previous is not None:
                sys.modules["sides"] = previous


class PackTree:
    """The three methods used by buildpack.build, over a fixed snapshot of approved inputs."""

    def __init__(self, builder, files, revision):
        self.files = files
        self.revision = revision
        self.defs = {}
        with TemporaryDirectory() as tmp:
            for path, raw in files.items():
                if path.startswith("sigdb/symbols/"):
                    target = Path(tmp, path)
                    target.parent.mkdir(exist_ok=True, parents=True)
                    target.write_bytes(raw)
            for side in TARGETS:
                output = StringIO()
                try:
                    with redirect_stdout(output):
                        self.defs[side] = builder.merged(Path(tmp, "sigdb/symbols", f"{side}.json"))
                except (KeyError, TypeError, AttributeError) as error:
                    raise ValueError(f"{side}: malformed symbol definitions: {error}") from error
                # sides.merged reports duplicate names on stdout and keeps going.
                require(not output.getvalue(), output.getvalue().strip())

    def commit(self):
        return self.revision

    def definitions(self, side):
        return self.defs[side]

    def read(self, path):
        return self.files.get(path)


def checked_inputs(files, pinned):
    docs = {Path(path).relative_to("sigdb"): load(raw, path) for path, raw in files.items()
            if path.split("/")[1] in GROUPS}
    for path, doc in docs.items():
        try:
            check_file(path, doc, docs)
        except ValueError as error:
            raise ValueError(f"{path}: {error}") from error
    for path in pinned:
        if path.split("/")[1] in GROUPS and not path.startswith("sigdb/symbols/"):
            require(path in files, f"missing historical input {path}")
    for side in TARGETS:
        require(Path("symbols", f"{side}.json") in docs, f"missing {side} definitions")

    images, names = set(), set()
    rows, omitted = [], []
    for path, rec in sorted(docs.items()):
        if path.parts[0] != "builds":
            continue
        side = path.parts[1]
        steam = rec.get("steam_build")
        require(type(steam) is int and 0 < steam < 10**12, f"{path}: invalid Steam build")
        require("svn" not in rec or type(rec["svn"]) is int and rec["svn"] > 0, f"{path}: invalid game revision")
        require(path.stem not in images and (side, steam) not in names, f"{path}: ambiguous identity")
        names.add((side, steam))
        images.add(path.stem)
        record = f"sigdb/{path.as_posix()}"
        profile = f"sigdb/engine/{side}/{steam}.json"
        row = {"side": side, "steamBuild": steam, "imageSha256": path.stem,
               "recordPath": record, "recordSha256": sha256(files[record]).hexdigest()}
        if (side, steam) in HISTORICAL and profile not in files:
            require(pinned.get(record) == files[record], f"{record}: changed unpaired historical input")
            omitted.append({**row, "reason": "no Anvil engine profile"})
            continue
        require(profile in files, f"{record}: missing engine profile {profile}")
        engine = docs[Path(profile).relative_to("sigdb")]
        for key in ("ownerLayout", "resourceLayout"):
            require(isinstance(engine.get(key), dict) and engine[key], f"{profile}: missing {key}")
        for key, expected in (("schemaVersion", 2), ("kfcFormat", 4)):
            require(type(engine.get(key)) is int and engine[key] == expected, f"{profile}: invalid {key}")
        proof = engine.get("provenance")
        require(isinstance(proof, dict) and proof.get("status") == "read-validated"
                and proof.get("resourceReadValidated") is True and engine.get("allowStructuralRevalidation", False) is False,
                f"{profile}: expected exact-image read validation")
        for key in ("timestamp", "size"):
            number = engine["image"].get(key)
            require(type(number) is int and 0 < number <= 0xffffffff, f"{profile}: invalid {key}")
        if profile in pinned:
            old = load(pinned[profile], profile)
            require(comparable(old) == comparable(engine),
                    f"{profile}: historical profile conflict")
        rows.append({**row, "profilePath": profile, "profileSha256": sha256(files[profile]).hexdigest(),
                     "baseAlreadyHasProfile": profile in pinned,
                     "enginePolicy": "keep installed copy" if profile in pinned else "only if absent"})
    return rows, omitted, docs


def stored(files):
    """Stored entries are accepted by Kiln and independent of the host's zlib."""
    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive:
        for name, data in sorted(files.items()):
            info = ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, data)
    return buffer.getvalue()


def assemble(sigdb, checkout, revision, timestamp):
    require(isinstance(revision, str) and re.fullmatch("[0-9a-f]{40}", revision),
            "expected a full Anvil commit SHA")
    require(type(timestamp) is int and 0 <= timestamp <= 253402300799, "invalid Unix timestamp")
    created = datetime.fromtimestamp(timestamp, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    pinned = pinned_tree(checkout, "sigdb")
    regmap = pinned_tree(checkout, "regmap")
    builder = load_builder(checkout)
    files = {f"sigdb/{name}": raw for name, raw in read_tree(sigdb).items()}
    rows, omitted, docs = checked_inputs(files, pinned)
    # Normal release deltas omit identical profiles. A review pack must carry the
    # profile for both consumers. Keep the release's definitions for real overlays.
    base = PackTree(builder, {p: b for p, b in pinned.items() if p.startswith("sigdb/symbols/")}, REVISION)
    source = PackTree(builder, {**files, **regmap}, revision)
    capabilities = set()
    for path, raw in pinned.items():
        if path.startswith("sigdb/capabilities/"):
            for key, definition in load(raw, path).get("capabilities", {}).items():
                capabilities.update((side, key) for side in definition.get("sides", []))

    result = {}
    fingerprint = digest(files)
    for row in rows:
        side, exe, steam = row["side"], row["imageSha256"], row["steamBuild"]
        record = row["recordPath"]
        rec = docs[Path(record).relative_to("sigdb")]
        old = load(pinned[record], record) if record in pinned else None
        check_evidence(builder, record, rec, old, source, side, capabilities)
        components = [revision, fingerprint, REVISION, VERSION, side, exe, created]
        pack_id = f"anvil-{side}-{steam}-" + sha256(json.dumps(components).encode()).hexdigest()
        try:
            _, data, entry, manifest = builder.build(source, [(side, exe)], VERSION, VERSION, base=base,
                                                      created=created, pack_id=pack_id)
            members = builder.read_zip(data)
            data = stored(members)
            entry.update(size=len(data), sha256=sha256(data).hexdigest())
            problems = builder.validate(data, entry, VERSION)
        except builder.PackError as error:
            raise ValueError(f"{record}: {error}") from error
        require(not problems, f"{record}: {'; '.join(problems)}")
        reg = f"regmap/{side}/{exe}.json"
        for template in builder.PARTS.values():
            member = template.format(side=side, sha=exe, build=steam)
            require(members.get(member) == source.read(member), f"missing or changed {member}")
        pack_path = f"packs/{pack_id}.zip"
        entry_path = f"packs/{pack_id}.entry.json"
        result[pack_path] = data
        result[entry_path] = builder.canonical(entry)
        row.update(path=pack_path, sha256=entry["sha256"], entryPath=entry_path,
                   entrySha256=sha256(result[entry_path]).hexdigest(), parts=manifest["parts"],
                   regmapPath=reg if reg in regmap else None,
                   regmapSha256=sha256(regmap[reg]).hexdigest() if reg in regmap else None)
    receipt = {"format": 1, "anvilRevision": revision, "created": created,
               "kilnRevision": REVISION, "kilnVersion": VERSION, "sigdbSha256": fingerprint,
               "packs": rows, "omittedBuilds": omitted}
    result["receipt.json"] = builder.canonical(receipt)
    for name in NOTICES:
        path = f"licenses/{name}-LICENSE.txt"
        notice = ROOT.parent / path
        require(not notice.is_symlink() and notice.is_file(), f"missing or linked notice {path}")
        result[path] = notice.read_bytes()
    return result


def export(sigdb, checkout, output, revision, timestamp):
    require(output.suffix == ".zip", "output must be a .zip file")
    files = assemble(sigdb, checkout, revision, timestamp)
    data = stored(files)
    output.parent.mkdir(parents=True, exist_ok=True)
    temp = NamedTemporaryFile(dir=output.parent, delete=False)
    try:
        with temp:
            temp.write(data)
        Path(temp.name).replace(output)
    finally:
        Path(temp.name).unlink(missing_ok=True)
    return sha256(data).hexdigest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kiln", type=Path, help=f"Kiln checkout at {REVISION}")
    parser.add_argument("output", type=Path)
    parser.add_argument("--revision", required=True, help="Anvil commit SHA")
    parser.add_argument("--timestamp", required=True, type=int, help="Anvil commit timestamp in Unix seconds")
    args = parser.parse_args()
    try:
        checksum = export(ROOT, args.kiln, args.output, args.revision, args.timestamp)
    except (OSError, ValueError) as error:
        sys.exit(str(error))
    print(f"{args.output}: SHA-256 {checksum}")
