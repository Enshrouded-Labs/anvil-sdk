# How Kiln combines definitions

Kiln loads a base file for the side, [`client.json`](../../sigdb/symbols/client.json)
or [`server.json`](../../sigdb/symbols/server.json), plus a set of service files.
The dedicated server uses `server.d/` directly. The client can host a world,
so it shares many of the server's definitions.

For each filename in the two service directories, Kiln uses the following rules.

| Client file | Client result |
| --- | --- |
| Absent | Inherit the server file. |
| Contains `extends` | Start from the named server file, replace or add entries by name in each section, then apply `remove`. |
| Present without `extends` | Use the client file alone. |

For example, compare the [server](../../sigdb/symbols/server.d/altar-sources.json)
and [client](../../sigdb/symbols/client.d/altar-sources.json) definitions for altar
upgrades. The client inherits the server's `altar/WorkshopCheck` symbol while
supplying its own requirements for `crafting.altar_sources`. Reading only the
client directory would lose that symbol.

## Must-port names

Kiln identifies a subset of names that have a visible effect on players if
they go missing. A missing `fail` name stops its port. A missing `warn` name
requires follow-up even if the port completes. Each loader decides which
dependencies it requires for its own features.

See Kiln's [composition code](https://github.com/frostdev-ops/kiln/blob/da2caaa76268b794560056dbbabc5dbadfbd1fdf/tools/sigport/sides.py)
and [must-port list](https://github.com/frostdev-ops/kiln/blob/da2caaa76268b794560056dbbabc5dbadfbd1fdf/docs/kiln/sigport.md#must-port-names).
