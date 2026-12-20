# Review Kiln packs and compare both loaders

A change to Anvil should reach both loaders through the same pull request.
Open the **Loader compatibility** run and read the summary for the commit
under review. It gives both loader revisions, the exact executable hashes,
the comparison for each shared build and any omissions.

Start with [client 27410447](../../sigdb/engine/client/27410447.json) and
[dedicated server 27410843](../../sigdb/engine/server/27410843.json).
These are two executables from game revision `1326332`. Follow either
profile's `image.sha256` to its [build record](../../sigdb/builds/README.md).
The same hash and side must appear in the report, the Kiln pack and
the [ShroudForge catalog](../shroudforge.md).

## What the check proves

1. The [Kiln exporter](../../tools/export_kiln.py) calls the
   [0.2.0-dev.33.18 pack builder](https://github.com/frostdev-ops/kiln/blob/502a33d88f8c7d693251302165dad6606bb2253d/tools/packs/buildpack.py)
   and its validator. Each pack targets one verified executable and that
   exact Kiln version. Changed definitions use Kiln's overlay format. A
   registry map comes only from the pinned release for that exact executable.
   A new executable without a map gets no registry proof.
2. The [Rust adapter](../../tools/consumers/kiln.rs) asks Kiln to parse the
   candidate index, select by role, full hash and loader version, and validate
   the ZIP. It compares the resulting build record and profile with Anvil
   byte for byte. It also tries a wrong role, an older loader and a truncated pack.
3. The [C++ adapter](../../tools/consumers/shroudforge.cpp) passes the same
   image identity to ShroudForge's selector. It requires exactly one installed
   match with the expected ID and rejects a wrong role or KFC format.
   The [comparison](../../tools/verify_consumers.py) checks every shared
   profile. Only the descriptive `provenance.limitations` text can differ.
4. A separate test adds a synthetic client to a temporary database and
   runs both exporters and both readers again. That client never enters
   the review archives.

At the initial pins, six shared profiles match byte for byte and five
differ only in notes. ShroudForge retains eleven more profiles. Client
`26404966` and server `26404334` have historical Anvil records without
engine profiles. They stay in the source history and appear as omissions
in the Kiln receipt. Any other unpaired build fails the check.

A passing run establishes offline compatibility. Only the loaders can
test behavior in a running game. Review the record's holds, qualifications
and service evidence before deciding what to enable. The
[evidence checks](../../tools/kiln_evidence.py) preserve historical results
and require a new explanation for a higher evidence level. A reviewer
still needs to verify the observation behind that explanation.

## Inspect the outputs

Successful pushes to `main` make both ZIPs available on the
[workflow run](../../.github/workflows/shroudforge-profiles.yml).
Compare their SHA-256 values with the job log before review.

- **kiln-import.zip** contains `receipt.json`, notices, one ZIP per executable
  and the corresponding `.entry.json` files. The receipt ties each entry,
  pack, record, profile and available registry map to its checksum. Check
  `anvilRevision`, `sigdbSha256`, `kilnRevision` and `omittedBuilds` first.
- **shroudforge-profiles.zip** contains the complete source catalog, notices
  and its own [manifest](../shroudforge.md#how-the-mapping-works).

The outer Kiln archive is for review. It deliberately includes the engine
profiles already supplied by the base release so the readers can compare
them. Kiln retains an installed profile for that executable. Its normal
[release process](build-packs.md) can omit identical data. The workflow
never writes a loader repository, publishes to a player feed or installs
a pack.

## Reproduce the comparison

Use a clean Anvil commit on Linux with Bash, Git, tar, Python 3.11 or newer,
`jsonschema` 4.x with Draft 2020-12 support, current stable Rust and Cargo,
a C++20 compiler and the nlohmann JSON headers. Ubuntu's packages are
`python3-jsonschema` and `nlohmann-json3-dev`. Cargo may need to fetch
locked dependencies on the first run.

Prepare the [ShroudForge checkout](../shroudforge.md#reproduce-a-run),
then run these commands from Anvil's root.

```sh
git -C ../shroudforge-input sparse-checkout add modules/game-runtime/native/loaded-resources
git clone -c core.autocrlf=false --filter=blob:none --no-checkout \
  https://github.com/frostdev-ops/kiln.git ../kiln-input
git -C ../kiln-input sparse-checkout set \
  crates launcher/src-tauri launcher/src/data managed/services/Kiln.Visuals/Data \
  runner/kilnctl native/core/gates schema tools/vscode/scripts tools/sigport \
  tools/packs sigdb regmap agent/skills/kiln-modding/references
git -C ../kiln-input checkout --detach 502a33d88f8c7d693251302165dad6606bb2253d
bash tools/check_loaders.sh ../kiln-input ../shroudforge-input ../loader-output
```

The command writes `loader-report.md` and both ZIPs after all checks pass.
The Kiln pack IDs include the Anvil revision, source digest and commit
time. Rebuild from the same commit to reproduce the same bytes.

When updating Kiln, review the pack builder, signature definitions, registry
maps, validator and native reader together. Update the workflow checkout,
the exporter's version and input digests, and the Rust adapter's version
cases in the same PR. Each tree digest covers sorted repository-relative
JSON paths in UTF-8, a zero byte after each path and the corresponding raw
32-byte SHA-256. Review changes to the two historical omissions explicitly.
