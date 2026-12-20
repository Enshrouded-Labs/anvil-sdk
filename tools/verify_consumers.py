"""Read the two generated archives with the pinned loaders' own implementations."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from check_sigdb import ROOT, comparable, load, read_tree, require
from export_kiln import REVISION as KILN, VERSION, digest
from export_shroudforge import CATALOG, REVISION as SHROUDFORGE


def checked(archive, path, checksum):
    data = archive.read(path)
    require(sha256(data).hexdigest() == checksum, f"{path}: artifact hash mismatch")
    return data


def check_members(archive, prefix, expected):
    names = archive.namelist()
    require(len(names) == len(set(names)), "duplicate archive member")
    require({name for name in names if name.startswith(prefix)} == expected,
            f"{prefix}: archive and manifest disagree")


def read_kiln(archive, reader, root=ROOT):
    receipt = load(archive.read("receipt.json"), "receipt.json")
    require(receipt["format"] == 1 and receipt["kilnRevision"] == KILN and
            receipt["kilnVersion"] == VERSION, "unexpected Kiln release")
    files = {"sigdb/" + name: raw for name, raw in read_tree(root).items()}
    require(receipt["sigdbSha256"] == digest(files), "Kiln receipt refers to different inputs")
    packs = receipt["packs"]
    check_members(archive, "packs/", {row[key] for row in packs for key in ("entryPath", "path")})
    entries = []
    with TemporaryDirectory() as tmp:
        stage = Path(tmp)
        for i, row in enumerate(packs):
            item = checked(archive, row["entryPath"], row["entrySha256"])
            entry = load(item, row["entryPath"])
            require(row["path"] == "packs/" + entry["file"] and row["sha256"] == entry["sha256"] and
                    entry["builds"] == [{"side": row["side"], "sha256": row["imageSha256"],
                                         "steam_build": row["steamBuild"]}],
                    f"{row['path']}: receipt disagrees with index")
            for key in ("record", "profile"):
                data = files[row[key + "Path"]]
                require(sha256(data).hexdigest() == row[key + "Sha256"], f"{key} hash mismatch")
            entries.append(entry)
            # Use generated names for staging. No path from a ZIP is written to disk.
            (stage / f"{i}.zip").write_bytes(checked(archive, row["path"], row["sha256"]))
        (stage / "index.json").write_text(json.dumps({"format": 1, "packs": entries}), encoding="utf-8")
        data = subprocess.check_output([reader, stage], cwd=root.parent)
    rows = load(data, "Kiln reader")
    require(len(rows) == len(packs), "Kiln skipped a pack")
    for source, actual in zip(packs, rows):
        require((source["side"], source["steamBuild"], source["imageSha256"]) ==
                (actual["side"], actual["build"], actual["profile"]["image"]["sha256"]),
                f"{source['path']}: receipt disagrees with Kiln")
    return rows, receipt


def read_shroudforge(archive):
    manifest = load(archive.read("manifest.json"), "manifest.json")
    require(manifest["format"] == 1 and manifest["shroudforgeRevision"] == SHROUDFORGE,
            "unexpected ShroudForge catalog")
    profiles = {}
    for row in manifest["profiles"]:
        name = row["path"]
        require(name not in profiles, f"{name}: duplicate ShroudForge profile")
        profile = load(checked(archive, name, row["sha256"]), name)
        require(profile["image"]["sha256"] == row["imageSha256"], f"{name}: image hash mismatch")
        profiles[name] = profile
    check_members(archive, CATALOG.as_posix() + "/", set(profiles))
    return profiles, manifest


def compare(rows, profiles, expected):
    matched = set()
    require(expected, "no shared builds")
    for row in rows:
        path = f"{row['side']}/{row['build']}.json"
        name = (CATALOG / path).as_posix()
        require(path in expected and path not in matched, f"{path}: unexpected or repeated build")
        require(name in profiles, f"{path}: missing ShroudForge profile")
        require(comparable(row["profile"]) == comparable(profiles[name]),
                f"{path}: consumers disagree on layout or evidence")
        matched.add(path)
    require(matched == expected, f"missing shared profiles: {sorted(expected - matched)}")


def report(receipt, manifest):
    omitted = sorted(f"{r['side']}/{r['steamBuild']}.json" for r in receipt["omittedBuilds"])
    require(omitted == manifest["upstreamOnlyBuildRecords"], "loaders disagree on omitted records")
    statuses = {r["path"]: r["status"] for r in manifest["profiles"]}
    lines = ["## Loader compatibility", "", f"Anvil `{receipt['anvilRevision']}`  ",
             f"Kiln `{KILN}`  ", f"ShroudForge `{SHROUDFORGE}`", "",
             "Both native readers selected these builds offline. Runtime behavior remains untested.", "",
             "| Side | Steam build | Executable SHA-256 | ShroudForge comparison |",
             "| --- | --- | --- | --- |"]
    for row in sorted(receipt["packs"], key=lambda r: (r["side"], r["steamBuild"])):
        side, build = row["side"], row["steamBuild"]
        status = statuses[(CATALOG / side / f"{build}.json").as_posix()]
        lines.append(f"| {side} | {build} | `{row['imageSha256']}` | {status} |")
    historical = sum(s == "historical" for s in statuses.values())
    lines.extend(["", f"ShroudForge retains {historical} historical profiles outside the shared set."])
    if omitted:
        lines.append("Kiln omitted build records with no Anvil engine profile — " +
                     ", ".join(f"`{path}`" for path in omitted) + ".")
    return "\n".join(lines) + "\n"


def verify(kiln_zip, shroudforge_zip, kiln_reader, shroudforge_reader, root=ROOT):
    with ZipFile(kiln_zip) as archive:
        rows, receipt = read_kiln(archive, kiln_reader.resolve(), root)
    with ZipFile(shroudforge_zip) as archive:
        profiles, manifest = read_shroudforge(archive)
    compare(rows, profiles, set(read_tree(root / "engine")))
    # Drive ShroudForge with the executable identities returned by Kiln.
    data = json.dumps({"kiln": rows, "catalog": list(profiles.values())}, allow_nan=False)
    subprocess.run([shroudforge_reader.resolve()], input=data, text=True, check=True)
    return report(receipt, manifest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kiln_zip", type=Path)
    parser.add_argument("shroudforge_zip", type=Path)
    parser.add_argument("kiln_reader", type=Path)
    parser.add_argument("shroudforge_reader", type=Path)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    summary = verify(args.kiln_zip, args.shroudforge_zip, args.kiln_reader, args.shroudforge_reader)
    if args.report:
        args.report.write_text(summary, encoding="utf-8")


if __name__ == "__main__":
    main()
