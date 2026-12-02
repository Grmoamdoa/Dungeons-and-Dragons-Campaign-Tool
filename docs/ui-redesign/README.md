# Artistic UI direction — D&D Campaign Presenter

Research and concept package · 2026-09-22 · application baseline 1.2.4

Open [the visual gallery](index.html) to browse fifteen concepts, the BGII reference collection, and captures of the existing UI. Each image opens at full size. These are visual proposals; the application has not been reskinned.

## Latest concept — Encounter Setup

**[15 Guildhall Encounter Setup, v4](concepts/15-encounter-setup-guildhall-v4.png)** applies the chosen physical materials to a map-first preparation screen. It shows selected stage tabs, grid/fog/terrain controls, whole-map thumbnails, music, and mixed portrait/full-body token art. At the user's request, the compass and its left gutter were removed to give the map and stage tabs more width; Browse Token moved into the Available Tokens header. V4 restores a miniature map in every stage tab. The generated grid and goblin footprint remain illustrative. [Functional mapping, revisions and exact prompts](encounter-setup-guildhall-concept.md) are saved. Implementation remains deferred.

## Latest concept — Hotkey Settings

**[14 Guildhall Hotkey Settings, v3](concepts/14-hotkey-settings-guildhall-v3.png)** focuses on the existing shortcut dialog as a single crafted screen: a parchment command table, clear selected row, inset key recorder, and tactile actions within walnut and woven green structure. The user rejected leaves as a toolkit-wide pattern and asked for a more D&D-like alternative to generic geometry. V3 uses a small engraved D20 crest and sparse dungeon-map/compass marks; the initial and intermediate versions remain saved. It preserves the current four-column list and pending-edit flow. Shortcut glyphs and sample assignments are illustrative. [Functional mapping, revisions and prompts](hotkey-settings-concept.md) are saved. Implementation remains deferred.

## Latest concept — full-body tokens

**[13 Guildhall Folio — full-body tokens, revised](concepts/13-guildhall-folio-full-body-v4.png)** uses the user's goblin as an artwork reference to demonstrate a full figure on the page and a mixed roster of figures, round tokens, and rectangular portraits. The UI's materials provide continuity without forcing a circular mask. Revision v4 adds ivory D20-shaped ability modifier fields with clear signed values and stepper arrows. It retains the centered Token Profiles plate, nearby Edit/Delete controls, and compact leaf flourish from the sidebar refinements. The dice are a visual treatment for numeric editing; existing modifier semantics remain unchanged. [Artwork rules and current rendering behavior](token-artwork-guidelines.md) preserve transparency, source proportions, and the distinction between display size and tactical footprint. The original source image is saved unchanged under `inputs/`; the [initial prompt](concepts/guildhall-folio-full-body-prompt.txt), [sidebar revision prompt](concepts/guildhall-folio-sidebar-revision-prompt.txt), [vertical-centering prompt](concepts/guildhall-folio-plate-vertical-prompt.txt), and [D20 modifier prompt](concepts/guildhall-folio-d20-modifiers-prompt.txt) record the built-in imagegen work.

## Current direction — Guildhall Folio

The user endorsed combining the Guildhall Campaign Board's physical materials with the Token dossier's illustrated character-book treatment. **[12 Guildhall Folio](concepts/12-token-dossier-guildhall-folio.png)** explores this through a new token-profile concept: walnut and iron structure, green woven recesses, paper portrait cards, and a large illustrated parchment folio. [Shared style rules and behavior notes](guildhall-folio-style.md) and the [exact prompt](concepts/guildhall-folio-prompt.txt) are saved. Generated with built-in imagegen using concepts 10 and 04 as references; implementation remains deferred.

## Latest review — main timeline editor

The user prefers **[10 Guildhall Campaign Board](concepts/10-timeline-editor-guildhall-board.png)**, specifically its **physical material look**. This is the selected aesthetic direction for the timeline editor. Implementation remains deferred. [Review notes](timeline-editor-concept.md) and the [exact generation prompts](concepts/timeline-editor-alternatives-prompts.json) are saved. Earlier concepts remain available for comparison.

## Latest concept — DM Live Control Panel

[11 Guildhall DM Live Control Panel](concepts/11-dm-control-panel-guildhall.png) extends the preferred tactile materials to the standalone operator panel. It presents the mini timeline, session clips and skip ranges, clip timing/music, manual overrides, token roster/actions, and fog/terrain tools. [Design notes](dm-control-panel-concept.md) distinguish current behavior from the proposed layout, and the [exact imagegen prompt](concepts/dm-control-panel-guildhall-prompt.txt) is saved. This is a proposal for review; implementation remains deferred.

## Latest feedback — Token dossier

The user especially likes **[04 Token dossier](concepts/04-token-dossier.png)** after reviewing the design study and toolkit concepts. Keep it as a preferred reference for character/profile screens alongside the Guildhall material direction. The user has not singled out particular dossier details or approved its exact layout.

Design interpretation for future concepts: carry forward the illustrated open-book composition, prominent portraits, parchment pages, and fine ink ornament. Combine these with the Guildhall's tactile materials where appropriate. This feedback does not request a new image or implementation; both remain deferred until requested.

## Deliverables

- [BGII reference study](reference-study.md), with locally saved images, source links, and transferable design principles.
- [Editor and presentation audit](audit-editor.md): main menus, assets, timeline, encounter setup, stages, grid, and player projection.
- [Live controls and dialog audit](audit-live-and-dialogs.md): DM panel, battle map/context menus, initiative, rule overrides, profiles, resolution, AOE, generated tokens, skins, notes, hotkeys, feedback, and help.
- [Current UI captures](current-ui/README.md) and the [capture harness](capture_current_ui.py). These render actual Qt widgets using isolated settings and sample data. They are not screenshots of the user's campaign or a full manual interaction test. Native OS chrome and font rendering can differ from offscreen captures.
- [Generation prompts](concepts/prompts.json) and [revision prompts](concepts/revision-prompts.json). All concept images were made with the built-in imagegen tool; no API/CLI fallback was used.

## Preferred visual direction — Guildhall materials and illustrated folios

Use original D&D tabletop craftsmanship with materials that look physical: walnut framing, green woven cloth, ivory paper, dark iron fittings, and restrained wax or painted accents. The user's preference is for this tactile identity; it does not imply approval of every pixel, emblem, or layout decision in the generated image.

Combine those materials with the Token dossier's character artwork, paper pages, and inked marginal artwork where appropriate. The book composition suits character details and notes; retain broad usable surfaces for the timeline and map. Botanical margins belong to that folio treatment, not as a recurring motif across the toolkit. Choose ornament for each screen's purpose and keep it secondary to controls. Concept 12 establishes a proposal for how the two references fit together, and concept 13 extends it to full figures and mixed artwork. Portrait coins are one supported format, not a required shape.

| Material | Role in the UI | Detail to preserve |
| --- | --- | --- |
| Walnut | Structural rails and major panel divisions | Visible grain, modest edge wear, shallow relief |
| Woven green cloth | Quiet working surfaces and timeline surrounds | Subtle weave that does not compete with text |
| Ivory paper | Clip properties, menus, labels and selected asset cards | Soft paper texture, strong dark text |
| Dark iron | Frame corners and small structural fittings | Compact fasteners and restrained highlights |
| Wax / painted color | Selected tabs, markers and emphasis | Small, purposeful accents rather than decoration on every control |

The controls should inherit that material identity: raised edges for clickable controls, inset fields, pressed depth, and a clear keyboard focus outline. Avoid reducing the direction to a flat brown-and-green recolor. Preserve readable data, generous hit areas, and enough map/preview/timeline space.

BGII remains an example of artistic UI craftsmanship, not an interface to reproduce. Earlier bronze-framed and folio studies are historical alternatives.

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

## Initial concept palette and practical limits

The palette below belongs to the initial bronze concept studies. Derive a final material palette from Guildhall concept 10 during refinement; the user has selected its material direction, not these exact color values.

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

## Future implementation sequence — deferred

1. Build one shared PyQt theme and original border/icon assets. Centralize colors, spacing, fonts, form states, menus, tooltips, and dialogs; account for the current popup event filter and local stylesheets.
2. Restyle the current widgets first, maintaining behavior. Validate tables, popups, focus, high-DPI sizing, and error dialogs.
3. Reorganize the main editor and encounter setup, then the live DM workspace. Treat docking, player preview, new categories, and changed click semantics as explicit UI features.
4. Apply the profile/initiative/action/dialog compositions. Preserve all state scopes and existing menu/keyboard paths.
5. Verify the full session path: import → arrange → setup stages → save/load `.dcp` → present → run encounter → change fog/visibility/reserve → end/resume → apply/reset clip overrides. Compare DM and player screenshots with hidden tokens and invisible conditions.

The initial research/concept phase is complete. The current direction combines Guildhall materials and the illustrated Token dossier, explored in concept 12. Further refinement and implementation remain future work; no application implementation is implied by these images.
