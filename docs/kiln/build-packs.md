# From a build record to a Kiln update

A [build record](../../sigdb/builds/README.md) describes a single executable.
Kiln can distribute that record alongside a matching profile and changes to
definitions in a versioned build pack. The loader applies its own checks when
selecting those files.

When reviewing an update, check the record's `holds` and `qualified` entries
as well as `verified`. A name can resolve successfully while the feature
that depends on it remains on hold. Older records may omit these fields.

Anvil uses Kiln's own tools to build [review packs and compare the two
loaders](import.md). Kiln maintains the release process, manifest,
version range and packaging described in its
[build pack guide](https://github.com/frostdev-ops/kiln/blob/da2caaa76268b794560056dbbabc5dbadfbd1fdf/docs/kiln/build-packs.md).
