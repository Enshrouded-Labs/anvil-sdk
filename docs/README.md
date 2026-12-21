# Reading the signature database

Start with the executable you want to support. A **signature** helps a loader
find a named piece of game code. A **build record** says what Kiln found for
one executable. An **engine profile** describes how that executable lays out
the data a loader needs. A game update can change any of these independently.

## Follow one game update

Game revision `1326332` has two different Steam builds. Open a profile below,
find `image.sha256`, then follow the build-record link in the same row. The
filename and the record's `sha256` both match that entire hash.

| Side | Steam build and engine profile | Build record by executable SHA-256 |
| --- | --- | --- |
| Client (`enshrouded.exe`) | [27410447](../sigdb/engine/client/27410447.json) | [189a2b13…add8478](../sigdb/builds/client/189a2b130a91ebcd87a5735c48e54ec6f6e29f8c91db6d49c3fece672add8478.json) |
| Dedicated server (`enshrouded_server.exe`) | [27410843](../sigdb/engine/server/27410843.json) | [8fbc801b…814a427](../sigdb/builds/server/8fbc801bcbe6645cf0a37f8f98a7d9352e475506bb7118640f55e9037814a427.json) |

Use the side and full SHA-256 for selection. A Steam build number is a helpful
label. If the identity is missing or ambiguous, leave the affected operation
unavailable. Never substitute a nearby build or the other side.

Each of these two profile files also matches its counterpart in
[ShroudForge at 1ecdb80e7106](https://github.com/bonsaibauer/shroudforge/tree/1ecdb80e7106a1cfe0c29bcc4f3e62a6a7b219a4/modules/game-runtime/profiles/enshrouded)
byte for byte at import. That makes them useful first examples for comparing
two readers. Matching files alone tell us nothing about a live game session.

## Find the right data

| Under [`sigdb/`](../sigdb/) | Look here for |
| --- | --- |
| [`symbols/`](../sigdb/symbols/) | Named definitions, constants and feature requirements. [How Kiln combines client and server definitions](kiln/sigport.md). |
| [`builds/`](../sigdb/builds/README.md) | Per-executable results, holds and evidence levels. [How Kiln ships updates](kiln/build-packs.md). |
| [`engine/`](../sigdb/engine/README.md) | ShroudForge-format layouts, image identity, origin and validation history. |
| [`shroudforge/`](../sigdb/shroudforge/README.md) | ShroudForge's other anchors: 204 added as `sf/` definitions, with results for each executable and ShroudForge's own values, and 87 not added, with reasons. |
| [`types/`](../sigdb/types/), [`typealias/`](../sigdb/typealias/), [`programs/`](../sigdb/programs/) | Types, aliases and ECS program catalogs for specific executables. |
| [`capabilities/`](../sigdb/capabilities/README.md) | Kiln's dependency descriptions. [How to interpret them](kiln/services/caps.md). |
| [`mods/`](../sigdb/mods/), [`foreign/`](../sigdb/foreign/), [`evidence/`](../sigdb/evidence/) | Mod-specific definitions, compatibility references and historical measurements. |

Some older records have fewer companions. For example, server build `26404334`
predates the explicit `side` in build records and `exe_sha256` in type files.
Its directory and filename preserve that information. Read the original
notes before drawing conclusions from an absent field.

## Review a change

Run the offline check from the repository root with Python 3.9 or later.
It uses only the standard library and needs no game installation.

```sh
python3 tools/check_sigdb.py
```

The check parses every JSON file, rejects duplicate keys, follows symbol
overlays and compares profile and catalog identities with their build records.
It also compares the [ShroudForge signatures](../sigdb/shroudforge/README.md)
with their results and with ShroudForge's own values, and counts the anchors
that compare only part of what ShroudForge defines.
Individual loaders still need to verify the reported behavior on the target
build. A Kiln `verified` flag records Kiln's results only.

For a pull request, include the following details so another maintainer can
repeat your work.

1. Identify the side, Steam build and full executable SHA-256. Preserve the
   prior build's records when adding a new one.
2. Link the source and credit its authors. Separate changes to layout or
   symbol values from changes to provenance notes.
3. List what you checked offline, which loader and version you ran, and what
   remains untested. Name any conflicting results or features still on hold.

Share data and reproducible observations. Keep game executables, dumps and
personal paths out of new submissions.

See [source and notices](../CREDITS.md) for the exact import revision.

Use the [profile export guide](shroudforge.md) to check ShroudForge's
catalog and schema. To generate both archives and run the native readers,
follow the [Kiln import and comparison guide](kiln/import.md).
