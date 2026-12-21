# Changelog

This file follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). The changes below are not assigned a release version yet.

## [Unreleased]

### Added

- Imported Kiln's signature database into `sigdb/`, retaining its source attribution and license notices. ([PR #1](https://github.com/Enshrouded-Labs/anvil-sdk/pull/1))
- Added offline signature database checks and documentation for executable identities, build records and engine profiles. ([PR #1](https://github.com/Enshrouded-Labs/anvil-sdk/pull/1))
- Added a ShroudForge profile exporter with pinned schema and catalog validation, a manifest, preserved historical profiles and a reproducible ZIP artifact. ([PR #2](https://github.com/Enshrouded-Labs/anvil-sdk/pull/2))
- Added Kiln review pack generation and comparison through both Kiln and ShroudForge native readers. The output includes receipts, hashes, registry map evidence and recorded historical omissions. ([PR #3](https://github.com/Enshrouded-Labs/anvil-sdk/pull/3))
- Added the **Loader compatibility** GitHub Actions workflow for pull requests and pushes to `main`. Successful runs on `main` upload `kiln-import.zip` and `shroudforge-profiles.zip` as workflow artifacts; the workflow does not publish to either loader or a player update feed.
- Added an SVG overview below the README's Start here section, showing the merged loader integrations and the current compatibility workflow.
- Added ShroudForge's remaining anchors as `sigdb/shroudforge/`: 204 anchors with their per-build results, and 87 recorded as not added with the reason for each. The offline checks and the Loader compatibility workflow now cover them. ([PR #5](https://github.com/Enshrouded-Labs/anvil-sdk/pull/5))
- Added the active GitHub ruleset [Require pull requests for main](https://github.com/Enshrouded-Labs/anvil-sdk/rules/30053315). It requires pull requests, blocks force pushes and deletion of `main`, and has no bypass actors. It requires zero approving reviews and allows merge, squash and rebase methods. No named status check is required by the ruleset. GitHub-hosted state checked on 2026-12-20; it is not stored in this repository's Git history.
- Added the initial project README and credits for Kiln and ShroudForge (2026-12-19).

### Changed

- Reworked the README to introduce the signature database and link to the data, review and export guides.
- Merged the stacked changes into `main` in dependency order: PR #1, then #2, then #3 (2026-12-20).
