# Signature database sources

The initial `sigdb/` directory is a byte-for-byte copy of
[Kiln at da2caaa76268b794560056dbbabc5dbadfbd1fdf](https://github.com/frostdev-ops/kiln/tree/da2caaa76268b794560056dbbabc5dbadfbd1fdf/sigdb).
Its Git tree ID is `a9e620039aef664f7546e88b16852cbae2f98ac6`. To check that
snapshot, run `git rev-parse HEAD:sigdb` at the import commit. Later database
edits will change the tree ID.

The original records, evidence, and accompanying READMEs retain their authors'
terminology. Paths to code and test reports refer to the original projects.
See [Kiln's upstream credits](https://github.com/frostdev-ops/kiln/blob/da2caaa76268b794560056dbbabc5dbadfbd1fdf/CREDITS.md)
for individual contributors and the history of each reference.

## Notices for the imported data

| Source | Contribution | MIT notice |
| --- | --- | --- |
| Kiln contributors | Database, build records, ports and supporting notes | [Kiln](licenses/Kiln-LICENSE.txt) |
| bonsaibauer and ShroudForge | [Engine profiles and their origins](sigdb/engine/README.md) | [ShroudForge](licenses/ShroudForge-LICENSE.txt) |
| bonsaibauer and ShroudForge | [Anchor names, offsets, values and search rules](sigdb/shroudforge/README.md) from ShroudForge 1.9.0 at [1ecdb80e](https://github.com/bonsaibauer/shroudforge/tree/1ecdb80e7106a1cfe0c29bcc4f3e62a6a7b219a4): 202 anchors added and 69 listed as not added, each cited to ShroudForge's file and lines | [ShroudForge](licenses/ShroudForge-LICENSE.txt) |
| matenm and EMF contributors | Engine maps and [EMF 0.3.3 signatures](sigdb/evidence/emf-0.3.3-signatures.json) | [EMF](licenses/EMF-LICENSE.txt) |
| Cacaida | Shrouded Engine Tweaks [rule targets](sigdb/symbols/server.d/set.json) | [Shrouded Engine Tweaks](licenses/ShroudedEngineTweaks-LICENSE.txt) |
| GreeneyeDS (Greeneye0) | UI, map, rendering and world reference findings | [Quick Deposit and Find](licenses/Greeneye-QuickDeposit-Find-LICENSE.txt), [Game HUD](licenses/GreeneyeGameHud-LICENSE.txt), [The Worst Map Mod](licenses/WorstMap-LICENSE.txt), [Town Portals](licenses/TownPortals-LICENSE.txt) |
| Aleksander Wojtal | [Building Tools 0.35.2](https://github.com/AleksanderWojtal-CC/Enshrouded-BuildingTools/tree/v0.35.2) [compatibility data](sigdb/foreign/building-tools.json) | [Building Tools](licenses/BuildingTools-LICENSE.txt) |

These notices apply to the imported material. Include the relevant notices
when redistributing it.
