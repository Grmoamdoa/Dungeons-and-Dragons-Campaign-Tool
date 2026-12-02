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

## Market benchmark (2026-08-31)

- [x] Audit the current application against active free, paid, hosted, self-hosted, offline, and 3D VTT products.
- [x] Confirm the current product position: a local, presentation-first D&D encounter runner rather than a full networked VTT.
- [x] Identify Foundry VTT as the broadest overall platform, Fantasy Grounds as the strongest free rules-automation platform, and Arkenforge / Encounter+ as the closest in-person and offline comparators.
- [x] Record the detailed findings in `VTT_MARKET_COMPARISON.md`.

## Product direction after 1.2.4

Decide which product direction to pursue before broadening the feature set:

1. **Recommended: deepen the in-person cinematic niche.** Add walls, line of sight and dynamic lighting; rulers and area templates; animated maps; layered soundscapes / soundboard controls; and stronger external-display or touch workflows. Preserve the authored timeline plus encounter-resume flow as the primary differentiator.
2. **Alternative: become a full networked VTT.** This first requires a server and player-client architecture, authentication / permissions, synchronized dice and chat, player character sheets, campaign journals / handouts, and an extension or content-import strategy. This is a substantially larger product and maintenance commitment.

Before sharing `.dcp` files as a public interchange format, remove original absolute asset paths from package manifests and review archive extraction against untrusted packages. Add automated tests around save/load, encounter-state migration, and combat-state transitions.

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

Managed worktree: `~/.codex/worktrees/ui-redesign/D&D_Campaign_Tool`.

## Local AI campaign notebook discussion (2026-11-03)

Status: technical design started in a separate prototype repository. No feature implementation in this application, model selection, or integration approved.

- [x] Record the proposed direction: a small local model with a notes/chat interface and narrowly scoped tools to save, organize, and retrieve campaign details from a local database.
- [x] Inspect the existing PyQt token-notes dialog and portable `.dcp` packaging as integration points.
- [x] Confirm use during both preparation and live play, with larger structured notes and quick scratch notes entered in the same text box.
- [x] Confirm a single Send action in the shared text box; the assistant interprets whether the message records information, asks a question, or does both.
- [x] Agree on visible save/update outcomes, reversible changes, preserving incoming messages, and brief clarification for ambiguous changes; questions alone do not become campaign facts.
- [x] Set a fast, efficient experience on systems with 8 GB total RAM as the target (revised from 4 GB). Prioritize response speed and efficient resource use; actual memory use and latency must be measured with the campaign app running. CPU-only operation is a proposed baseline, not yet explicitly confirmed.
- [x] Confirm an optional model download and preservation of original sources.
- [x] Confirm autonomous organization and record maintenance: distinguish conflicting claims from corrections and changes over time, preserve source/history, and choose appropriate record updates. Ambiguous cases retain the previously agreed clarification path; reliability must be tested rather than assumed.
- [x] Accept initial record types: people, places, factions, quests, items, and sessions, with aliases and flexible fields.
- [x] Defer broader app-context access (tokens, encounters, timeline) as useful but lower priority.
- [x] Require quick live-play capture and an interface users can put in the background while processing continues, then return to the pending/completed answer without losing work.
- [x] Accept evaluation of accurate recall, correct updates, source references, and usable speed as the initial acceptance criteria; numerical performance thresholds remain to be defined.
- [x] Outline a proposed first-version tool inventory for discussion: search/read notes, create/revise notes, organize/link records, inspect history, archive notes, and undo a specific change. Exact schemas and scope remain unapproved.
- [x] Confirm a combined information model: dedicated campaign entity records (such as people, places, and quests), plus keyword/database search across underlying notes. The assistant must be able to inspect search results and follow up with additional searches/reads for recall, rather than relying only on record summaries.
- [x] Require a standalone project/repository for design and prototyping; preserve this application's code, dependencies, packaging, and live campaigns until a separate integration decision.
- [x] Create `~/Downloads/D&D_Campaign_Notebook_Prototype` with its own verified local Git repository, technical design draft, 24-case evaluation plan, and ongoing project plan. No application code, dependencies, or models were added here.
- [x] Complete the separate prototype's first manual storage/search slice with supervised GPT-6.1 Sol Very High subagents: 40 tests passed and storage-only measurements recorded in its `docs/VALIDATION.md`. No code was ported here; AI and 8 GB feasibility remain unproven.
- [x] Complete the separate prototype's explicit record/assertion/event slice: aliases, source-linked corrections/disputes/relationships, historical note links, and revision snapshots. All 81 tests and the records demo pass. These are manual operations; automatic model interpretation remains pending, and no code was ported here.
- [x] Complete the separate prototype's bounded tool gateway: 15 schemas, source/provenance retrieval, revision-pinned reads, host-controlled writes, and response-byte limits. All 121 tests pass; the demo stays within 2,048 bytes per response. This is not model/8 GB validation, and no code was ported here.
- [x] Draft campaign-scoped notes, source-linked answers, reversible edits, and prototype persistence in the separate project's technical design; manual notes/search remain independent of the model. Main-app portability integration remains deferred.
- [ ] Evaluate small local models against representative capture, retrieval, ambiguity, and correction examples before selecting a runtime/model or committing to performance targets.

Next: Astra accepted the standalone pre-model package in `~/Downloads/D&D_Campaign_Notebook_Prototype` on 2026-11-03. Sol and Terra completed storage/records/tools, background jobs/recovery, undo, a manual/scripted UI, snapshots, evaluation artifacts and measurement preparation; the current integrated suite has 192 passing tests. All review findings are resolved. Sol's assignment is complete; Astra owns the later model/runtime and evaluation stage. See the prototype's `PLAN.md`, `docs/READINESS.md` and `docs/ASTRA_REVIEWS.md`. Actual 8 GB/model feasibility remains unproven. Porting back requires reviewed evidence and a separate integration decision. No feature code or dependencies have been ported into this application.
