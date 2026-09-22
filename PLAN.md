# Full Manual Controls

## Current work

- [x] Map the existing Full Manual behavior and hotkey system.
- [x] Add a configurable Full Manual master hotkey and menu action.
- [x] Add live, per-feature manual controls and persist them with encounter state.
- [x] Update rule checks, the Initiative Manager, and the user manual.
- [x] Compile and smoke-test the finished behavior.
- [x] Surface the Full Manual master and individual rule controls directly in the DM Control Panel.
- [x] Prepare the source and packaging defaults for version `1.2.4`.

## Next

Build and smoke-test the `1.2.4` macOS and Windows installer artifacts, then create the `v1.2.4` GitHub release. Future changes should retain the legacy migration that maps a saved `full_manual_mode: true` value to all individual controls.

## Artistic UI research and concepts (2026-09-22)

Scope: record Baldur’s Gate II visual references, audit existing screens and interactions, and produce reviewable concept images. This phase does not implement a theme or change application behavior.

- [x] Identify the current PyQt screen structure and finish a source-based UI audit with control/behavior inventories.
- [x] Inspect and save BGII inventory, spellbook, journal, gameplay, and settings references with source attribution.
- [x] Finish the screen/control inventory and capture 12 current UI screenshots with isolated settings and sample data.
- [x] Generate and visually review six selected concepts for campaign editing, encounter setup, live DM operation, profiles, initiative/actions, and shared menus/controls; revise encounter and DM concepts for functional accuracy.
- [x] Assemble and verify `docs/ui-redesign/index.html` with references, prompts, functional mappings, current screenshots, and implementation priorities.

Research/concept phase complete: open `docs/ui-redesign/index.html` or read `docs/ui-redesign/README.md`. The gallery contains six selected concepts (plus two superseded initial drafts on disk), five reference screens, and 12 current UI captures.

Next: select the visual direction and desired ornament density, then implement the shared PyQt theme before reorganizing individual screens. No application UI behavior or campaign data was changed in this phase. Existing release/build tasks above remain pending.

## UI redesign checkpoint (2026-09-22)

- [x] Create the isolated managed worktree on branch `codex/ui-redesign` from the 1.2.4 application baseline.
- [x] Preserve the complete UI research package: concepts and revisions, reference images and attribution, source audits, current-screen captures, gallery, and generation prompts.

Resume here: open `docs/ui-redesign/index.html`, read `docs/ui-redesign/README.md`, choose the desired ornament density, and start with the shared PyQt theme. The application is still at its existing UI baseline; implementation has not started. The checkpoint is local and has not been pushed.
