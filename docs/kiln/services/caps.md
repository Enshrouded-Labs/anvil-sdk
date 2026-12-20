# Reading a Kiln capability

Start with the [dependency description](../../../sigdb/capabilities/README.md).
The `sides` field tells you where a capability can apply. The inputs identify
other capabilities or data it needs. The evidence paths point to Kiln's
source at the [import revision](../../../CREDITS.md).

For example, the `items.fuel` row in
[`items.json`](../../../sigdb/capabilities/items.json) applies to both sides
and depends on the `items.transaction` feature. The shorter example in the
directory README illustrates the format. Use the JSON row for the current
dependencies and the running loader for availability.

Kiln describes the runtime states and reasons in its
[capability guide](https://github.com/frostdev-ops/kiln/blob/da2caaa76268b794560056dbbabc5dbadfbd1fdf/docs/kiln/services/caps.md).
