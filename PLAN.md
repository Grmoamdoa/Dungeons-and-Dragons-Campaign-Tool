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

Research/concept work is recorded in `docs/ui-redesign/index.html` and `docs/ui-redesign/README.md`. The gallery currently contains 15 selected concepts, five reference screens, and 12 current UI captures; earlier drafts and revisions remain on disk.

Preferred visual direction: Guildhall Folio, combining Guildhall Campaign Board (10), chosen for its physical material look, with the illustrated Token dossier (04). Concept 12 explores the combination. The user clarified that BGII is inspiration for artistic richness, not a UI to copy. Implementation is explicitly deferred until requested. No application UI behavior or campaign data was changed in this phase. Existing release/build tasks above remain pending.

## UI redesign checkpoint (2026-09-22)

- [x] Create the isolated managed worktree on branch `codex/ui-redesign` from the 1.2.4 application baseline.
- [x] Preserve the complete UI research package: concepts and revisions, reference images and attribution, source audits, current-screen captures, gallery, and generation prompts.

Resume here: use Guildhall Campaign Board (10) and Token dossier (04) as the visual references, with their combined direction explored in concept 12 and recorded in `docs/ui-redesign/guildhall-folio-style.md`. The latest user direction is concept review first, implementation later. The application is still at its existing UI baseline; implementation has not started. The checkpoint is local and has not been pushed.

## Main timeline editor concept refinement (2026-09-22)

User direction: produce a focused concept design first; implementation will happen later.

- [x] Review the existing timeline editor and menu actions against concept 01.
- [x] Generate and inspect a refined main-editor concept with a visible File menu and the existing controls.
- [x] Save the concept, prompt, and review notes in `docs/ui-redesign/`; feature it in the gallery.

Next: refine the preferred Guildhall material treatment and control states when requested. Do not start implementing the UI until requested.

### Direction clarification

The user wants an original D&D-esque UI, not a direct BGII copy. Created `docs/ui-redesign/concepts/08-timeline-editor-campaign-folio.png`: parchment work areas, a stitched leather masthead, inked map/dragon/dice details, and forest-green controls. Concept 07 remains an earlier, more BGII-like study. Concept 08 is a proposal for review, not an approved implementation specification. No application code has changed.

### Additional timeline-editor concepts

- [x] Generate and visually inspect 09 Arcane Observatory: midnight blue, silver/celestial details, dark working surfaces.
- [x] Generate and visually inspect 10 Guildhall Campaign Board: walnut frames, green cloth, illustrated ivory cards, and a preview-first layout.
- [x] Save both images and exact prompts and add them to the gallery.

The user prefers concept 10, Guildhall Campaign Board, especially its physical material look. This selects an aesthetic direction; implementation is still deferred and application code remains unchanged.

### Preferred direction — Guildhall Campaign Board

- [x] Record concept 10 as the preferred aesthetic and feature it in the design gallery.
- Preserve the tactile material identity: walnut structure, green woven cloth, ivory paper, dark iron fittings, and restrained wax/painted accents.
- Use subtle texture, edge wear, inset depth, and clear raised/pressed/focused control states. Keep fine text and timeline content easy to read.
- The preference does not settle every layout measurement, decorative emblem, or interaction detail.

Next: refine reusable material/control treatments around concept 10 when requested. Implementation remains deferred.

## Guildhall DM control-panel concept

The user requested the next menu concept: the DM control panel, continuing the preferred physical-material Guildhall aesthetic with an artsy emphasis. This is concept work, not implementation.

- [x] Review the existing standalone DM panel controls and state scopes.
- [x] Generate and visually inspect concept 11, Guildhall DM Live Control Panel, including all existing control groups.
- [x] Save concept 11, its exact imagegen prompt, functional/layout notes, and a gallery entry in the worktree.

Next: review this panel concept with the user; implementation remains deferred.

## Toolkit review — Token dossier preference

- [x] Record the user's positive review of the study/toolkit and particular preference for concept 04, Token dossier.
- [x] Mark the dossier as a user favorite in the worktree gallery and retain it as a character/profile reference alongside the preferred Guildhall material direction.

Next: use both references in future requested concepts. The dossier's book composition, portraits, parchment, and ink ornament are promising details to carry forward; this is a design interpretation, not separate user approval of each detail. No new image or application implementation was requested in this review.

## Combined direction — Guildhall Folio

The user endorsed developing a style that builds on both the Guildhall Campaign Board and Token dossier. Explore the combined material and illustration language through a new token-profile concept; application implementation remains deferred.

- [x] Generate and inspect a combined Guildhall Folio concept using concepts 10 and 04 as references.
- [x] Save concept 12, its exact prompt, shared style rules, and functional caveats; update the worktree gallery.

Next: review the combined concept before refining other screens in this style.

## Full-body and mixed-format token artwork

The user supplied `Goblin (token).png` and clarified that tokens can be full-body figures as well as coin/portrait art. Carry both into the Guildhall Folio visual language without forcing a circular crop.

- [x] Check source image transparency and current fit/footprint behavior: true RGBA transparency, substantial source padding, existing aspect-preserving thumbnails and map Contain fit.
- [x] Generate and inspect concept 13, a full-body dossier with a mixed-format roster using the supplied goblin as reference.
- [x] Save the concept, prompt, unchanged input, artwork handling rules, and relevant behavior caveats; update the gallery.

Next: review concept 13 and carry mixed-format artwork support into future requested concepts. Keep artwork dimensions independent of gameplay footprint and preserve original user assets. The generated preview grid is illustrative; real previews must accurately show actual fit and occupied cells. Implementation remains deferred.

## Token roster sidebar refinement

The user requested better centering of the Token Profiles plate and less displacement of the controls by the leaf ornament.

- [x] Generate and inspect concept 13 v2: center the plaque over the roster, place Edit/Delete directly below the cards, and move the leaves into a smaller horizontal flourish below the controls.
- [x] Save the revised image and exact built-in imagegen prompt, retain the original, and update the design notes and gallery.

Next: review the sidebar revision. Carry forward the rule that ornament uses remaining space and yields to related controls at smaller sizes. Implementation remains deferred.

## Token Profiles plate — vertical alignment correction

- [x] Address the user's follow-up: v2 was centered horizontally but lacked top clearance.
- [x] Generate and inspect v3 with the plate lowered slightly for balanced top/bottom green-cloth spacing; retain the existing roster, actions, and leaf placement.
- [x] Save the revised image and exact built-in imagegen prompt, retain earlier versions, and update the gallery/design notes.

Next: review v3. Future implementation must center plaques on both axes within their allocated header space. Implementation remains deferred.

## D20 ability modifier concept

- [x] Apply the user's idea to concept 13 v4: replace six ability modifier rectangles with ivory D20 forms, clear signed numbers, ability labels, and stepper arrows.
- [x] Inspect the generated revision, save it and the exact built-in imagegen prompt, retain earlier versions, and update the gallery/style notes.

Next: review v4. If implemented later, retain normal numeric editing, keyboard/accessibility support, and existing modifier constraints; design focus/error/disabled states and verify the more compact Token Appearance area. Implementation remains deferred.

## Guildhall Hotkey Settings concept

The user requested the hotkey menu as the next focused design concept.

- [x] Audit the existing Hotkey Settings dialog and its save/conflict behavior.
- [x] Generate and inspect concept 14 using the selected Guildhall materials and the existing dialog as references.
- [x] Save the image, exact built-in imagegen prompt, functional notes, and gallery entry.
- [x] Revise the concept after user feedback: remove the leaf scheme, then replace generic geometry with a small D20 crest and sparse dungeon-map/compass ornament in v3; preserve the original and v2.

Next: review concept 14 v3 with the user and refine it in response to feedback. Do not implement the UI until requested. Do not treat leaves or any other ornament as a toolkit-wide requirement.

## Guildhall Encounter Setup concept

The user moved to Encounter Setup as the next focused screen in the design study.

- [x] Review the existing setup dialog, source audit, current capture, and earlier encounter concept.
- [x] Generate and inspect concept 15 in the chosen Guildhall materials, with a map-first layout, stage context, whole-map assets, and mixed token art.
- [x] Revise the goblin's map outline toward a one-cell footprint; retain the original draft.
- [x] Save the concept images, exact built-in imagegen prompts, functional notes, and a gallery entry.
- [x] Apply the user's layout feedback in v3: remove the compass and its gutter, extend map/stage tabs left, move Browse Token into the Available Tokens header and distribute the four token cards.
- [x] Restore the missing Stage 1 tab thumbnail in v4; preserve v2 and v3 and save both exact edit prompts.

Next: review concept 15 v4 with the user and refine it in response to feedback. Implementation remains deferred. The generated map and footprint are illustrative; actual behavior must use the app renderer and configured token dimensions.
