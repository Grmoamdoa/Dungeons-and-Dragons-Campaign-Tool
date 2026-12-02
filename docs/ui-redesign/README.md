# Artistic UI direction — D&D Campaign Presenter

Research and concept package · 2026-09-22 · application baseline 1.2.4

Open [the visual gallery](index.html) to browse six selected concepts, the BGII reference collection, and captures of the existing UI. Each image opens at full size. These are visual proposals; the application has not been reskinned.

## Deliverables

- [BGII reference study](reference-study.md), with locally saved images, source links, and transferable design principles.
- [Editor and presentation audit](audit-editor.md): main menus, assets, timeline, encounter setup, stages, grid, and player projection.
- [Live controls and dialog audit](audit-live-and-dialogs.md): DM panel, battle map/context menus, initiative, rule overrides, profiles, resolution, AOE, generated tokens, skins, notes, hotkeys, feedback, and help.
- [Current UI captures](current-ui/README.md) and the [capture harness](capture_current_ui.py). These render actual Qt widgets using isolated settings and sample data. They are not screenshots of the user's campaign or a full manual interaction test. Native OS chrome and font rendering can differ from offscreen captures.
- [Generation prompts](concepts/prompts.json) and [revision prompts](concepts/revision-prompts.json). All concept images were made with the built-in imagegen tool; no API/CLI fallback was used.

## Recommended visual direction

Use the feeling of a well-made campaign folio: warm carved framing, worn bronze edges, dark working surfaces, parchment for reading and structured forms, and painted portrait art. Give each major workflow a recognizable composition while keeping its common controls consistent.

The concepts deliberately explore an ornate end of the spectrum. For the shipped UI, reduce the frame/header height and decorative density at smaller window sizes. Keep visual richness in panel borders, section dividers, selected-state frames, and a small number of original icons. Keep text, data grids, the map, and timeline labels quiet.

The strongest starting pair is **01 Campaign workbench** and **03 Live DM command**. They express the program's existing preparation → presentation → encounter workflow. **04 Token dossier** provides the book-like treatment for profiles, while **06 Menus and controls** establishes reusable widgets.

## Concept-to-function mapping

| Concept | Existing functionality carried forward | Proposed layout change |
| --- | --- | --- |
| 01 Campaign workbench | Import and drag assets; image/audio/battle lanes; preview; play/stop/next; clip start/duration; insert/delete encounter/clip; DM panel | Move assets left, preview center, clip properties right. Maps category, thumbnail metadata, and descriptive copy are exploratory additions. |
| 02 Encounter setup | Map selection; stage-specific maps/tokens/grid/fog/terrain; zoom/Fit; token placement; music volume/loop; OK/Cancel | Persistent stage tabs, token/map trays, sectioned inspector. Final v2 corrects the tray to whole maps. |
| 03 Live DM command | Map and movement overlays; multi-select token controls; hidden/visible and active/reserve; stage movement; initiative; five manual overrides; clip overrides; player sync | Integrate currently separate map and DM tool window. Add a DM-side player-output preview. Final v2 fixes manual-control labels and mutually exclusive paint states. |
| 04 Token dossier | Profile selection/edit/delete; HP, AC, speed, initiative and DEX modifiers; footprint/fit; hit dice; six ability modifiers; persistent HP reset | Combine manager and editor into an illustrated two-page view. Preserve the distinction between base stats and persistent current HP. |
| 05 Initiative and resolution | Team buckets and reserve state; editable initiative; generate token; Apply/Close; attack/effect, outcome, damage/healing, conditions/duration, notes | Pair related dialogs stylistically; improve editable-column emphasis and resolution hierarchy. |
| 06 Menus and controls | File menu; manual rules; configurable hotkeys and validation; encounter-only notes | Shared material, focus, selection, disabled, error and status styles. |

Other surfaces use the same kit: AOE selection uses the initiative table treatment with explicit target checks and reorder controls; generated-token values use the profile form; skin choice uses the portrait grid; the manual and feedback report use restrained parchment with ordinary selectable text. Grid controls use a compact inspector popover. Native file dialogs retain their familiar platform behavior.

## Functional constraints for implementation

1. **Preserve state scope.** Clip changes and skip ranges can be session-only. Applying clip changes to the campaign is a separate action; do not imply it also commits all combat state. Token notes belong to an encounter; base profiles are shared. Manual rule changes take effect immediately and persist with encounter state.
2. **Separate participation and visibility.** Reserve does not mean hidden. Invisible status, explicit player visibility, and fog can affect projection differently. Keep text badges and relevant tooltips; do not use only color.
3. **Keep player output clean.** DM selection, hidden tokens, private notes, rule controls, and coordinate labels must not leak to the player view. Test stage, camera, zoom, aspect, fog, and movement previews separately.
4. **Keep established interaction details.** Assets drag to the appropriate timeline lane; clips move and resize; battle markers remain fixed-width. Setup tokens currently remove on click. Fog and difficult-terrain painting are exclusive. Switching stages must preserve each stage's settings.
5. **Preserve dialog semantics.** Initiative can apply pending changes when closing. Manual controls apply immediately. Most resolution/notes/hotkey forms commit on acceptance. Profile HP reset can mutate persistent HP before the editor is accepted; ordinary Cancel does not undo that reset. Make these distinctions visible.
6. **Retain fast actions.** Main menus, context menus, and keyboard shortcuts remain available. The map's Start/End Combat, Next Turn, End Encounter, conditions, death saves, and action workflows must remain reachable even though the concept sheets cannot show every menu at once.

## What the images do not specify

The source audits are the authority for current functionality. Raster concepts explore material, hierarchy, and composition, not exact implementation or a complete interaction contract.

- Any aphorisms, slogans, decorative copy, sample campaign/character names, invented metadata, or extra navigation in the generated images are illustrative and should be removed or reviewed before implementation.
- Concept 01 adds a Maps asset category; the current bin has Images, Audio, and Tokens. The current lanes are named Image, Audio, and Battle. Concept labels can be standardized later.
- Concept 02's music preview button is an exploratory affordance; the current setup offers selection, removal, volume, and loop. Fog Color does not recolor difficult terrain. All maps shown are generated sample art.
- Concept 03 compresses the session timeline to two rows and omits the existing expandable battle log, skip-range editor, movement-count selector, and Preserve Aspect control. A real implementation must retain all of them via labeled tabs/expanders. Its player preview and docked layout are new UI work. The example sync settings are not the app's defaults.
- Concept 04's New Profile affordance, alternate top navigation, and card arrangement are proposals. There is no full RPG inventory, character class/level sheet, or spell preparation system in this program. Hit Dice remains validated text, not necessarily the numeric spinner pictured.
- Concept 05's status cells illustrate participation; the current table also reports life status. Preserve both. The action-name field is free text, not an equipment catalogue. Conditions shown are a subset; keep the complete list and sequential AOE flow.
- Concept 06 uses illustrative Windows-style key legends. Read shortcuts from QKeySequence for the running platform, including macOS Command equivalents. The notes scope badge is informational, not a switch to a nonexistent campaign-note mode. Validation examples are specimen states, not suggested default conflicts.

## Visual tokens and practical limits

| Role | Starting value | Use |
| --- | --- | --- |
| Ink surface | `#171817` | Map surround, timeline, primary working chrome |
| Umber | `#30271f` | Raised frame/background |
| Bronze | `#907044` | Borders and fine relief; not small body text |
| Pale gold | `#d6b879` | Headings, focus outline, selected edges |
| Parchment | `#e7d7ae` | Forms and reading surfaces |
| Dark ink | `#25231f` | Text on parchment |
| Sage | `#8fb79a` | Selection/positive accents with labels |
| Muted crimson | `#c27a6d` | Destructive/error accents with labels |

Use a readable body font at roughly 14–16 logical pixels, 18–24 for section headings, tabular digits for time/stats, and 32–36px minimum ordinary controls. Reserve decorative serif lettering for headings. Text contrast and focus contrast must be measured on final assets; these concepts are not a contrast certification. Target 1200×850 first, check smaller windows and 125–200% display scale, and allow sidebars to collapse or scroll without hiding final actions. Use subtle/optional texture under long reading areas.

## Implementation sequence after direction selection

1. Build one shared PyQt theme and original border/icon assets. Centralize colors, spacing, fonts, form states, menus, tooltips, and dialogs; account for the current popup event filter and local stylesheets.
2. Restyle the current widgets first, maintaining behavior. Validate tables, popups, focus, high-DPI sizing, and error dialogs.
3. Reorganize the main editor and encounter setup, then the live DM workspace. Treat docking, player preview, new categories, and changed click semantics as explicit UI features.
4. Apply the profile/initiative/action/dialog compositions. Preserve all state scopes and existing menu/keyboard paths.
5. Verify the full session path: import → arrange → setup stages → save/load `.dcp` → present → run encounter → change fog/visibility/reserve → end/resume → apply/reset clip overrides. Compare DM and player screenshots with hidden tokens and invisible conditions.

This research/concept phase is complete when the gallery, source inventory, references, and six reviewed concepts are present. Choosing a direction and implementing it are the next phase; no implementation is implied by these images.
