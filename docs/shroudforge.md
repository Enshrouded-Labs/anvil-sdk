# Export ShroudForge profiles

The [Loader compatibility workflow](../.github/workflows/shroudforge-profiles.yml)
builds and tests a catalog on every pull request and
[compares both native readers](kiln/import.md). After a push to `main`, the
successful run publishes **shroudforge-profiles.zip** as a GitHub Actions
artifact. It has read-only repository access. It never pushes to ShroudForge
or updates a game installation.

## Use the artifact

1. Open the successful **Loader compatibility** run for the desired `main`
   commit. Download the ZIP and compare its SHA-256 with the build log.
2. Extract it into an empty directory. Open `manifest.json` to see the pinned
   ShroudForge revision, profile paths, source and output hashes, and how each
   profile was selected.
3. Compare `modules/game-runtime/profiles/enshrouded/` with the same path in
   ShroudForge. Only `added` files are new candidates for its source catalog.
   Keep any newer upstream records and review differences before packaging.
   Distribute the [license notices](../CREDITS.md) with the data.

The archive mirrors ShroudForge's source paths. Its packaging process places
the catalog under `runtime/profiles/enshrouded/`. The manifest and license
notices stay outside the scanned profile directory.

## How the mapping works

Anvil's [engine profiles](../sigdb/engine/) already use ShroudForge's layout.
The exporter joins each profile to the [build record](../sigdb/builds/) for
its side and full `image.sha256`. It checks the Steam build, executable name,
profile ID, image metadata and `verified` flag, then validates the profile
against the pinned [upstream schema](https://github.com/bonsaibauer/shroudforge/blob/1ecdb80e7106a1cfe0c29bcc4f3e62a6a7b219a4/dev/profiles/schemas/profile.schema.json).

For example, `sigdb/engine/client/27410447.json` maps to
`modules/game-runtime/profiles/enshrouded/client/27410447.json`. New profiles
must use schema version 2, KFC4 and exact-image read validation. The
[native selector](https://github.com/bonsaibauer/shroudforge/blob/1ecdb80e7106a1cfe0c29bcc4f3e62a6a7b219a4/modules/game-runtime/native/loaded-resources/select_resource_profile.cpp)
still checks the process, timestamp, image size and full hash at runtime.
Kiln symbol definitions alone cannot supply a missing layout or prove a
runtime capability.

| Manifest status | Bytes written |
| --- | --- |
| `added` | A new validated Anvil profile, unchanged. |
| `identical` | Both inputs agree byte for byte. |
| `notes-only` | ShroudForge's original file. Only `provenance.limitations` differs. |
| `format-only` | ShroudForge's original file. The decoded data agrees. |
| `historical` | An existing ShroudForge profile with no Anvil engine file. |

The initial catalog has 22 profiles. Six match Anvil exactly, five have
different notes, and eleven come from ShroudForge alone. Two older version 1
server profiles (`25988414` and `26083076`) predate the current schema's owner
layout rules. All historical bytes are pinned and preserved.

Client `26404966` and server `26404334` have Anvil build records but no Anvil
engine profiles. Their exact upstream counterparts stay in the catalog and
the manifest lists both under `upstreamOnlyBuildRecords`. Any other unpaired
record, missing shared profile, ambiguous identity, changed validation flag
or conflicting historical layout stops the export. A failed run leaves an
existing local ZIP untouched.

## Reproduce a run

Use Python 3.9 or newer with `jsonschema` 4.x supporting Draft 2020-12. The
workflow uses Ubuntu's `python3-jsonschema` package. If needed, install
`jsonschema` in a virtual environment. Use checkouts with original line endings.

```sh
git clone -c core.autocrlf=false --filter=blob:none --no-checkout \
  https://github.com/bonsaibauer/shroudforge.git ../shroudforge-input
git -C ../shroudforge-input sparse-checkout set \
  modules/game-runtime/profiles/enshrouded dev/profiles/schemas
git -C ../shroudforge-input checkout --detach 1ecdb80e7106a1cfe0c29bcc4f3e62a6a7b219a4
```

From the Anvil repository root, the following commands run offline.

```sh
python3 tools/check_sigdb.py
python3 tools/test_export_shroudforge.py ../shroudforge-input
python3 tools/export_shroudforge.py ../shroudforge-input ../shroudforge-profiles.zip
```

The ZIP has sorted entries, fixed metadata and no compression. Identical
inputs produce identical bytes. The [exporter](../tools/export_shroudforge.py)
checks the schema and catalog digests before using either one. To advance
the pin, review the upstream changes, update the workflow revision and
exporter constants together, and rerun the tests. The catalog digest is
SHA-256 over sorted relative paths (UTF-8 with forward slashes), each followed
by a zero byte and the raw 32-byte SHA-256 of that file.
