# Guildhall Folio — combined visual direction

The user endorsed a style that builds on both Guildhall Campaign Board (10), favored for its physical materials, and Token dossier (04), a favorite from the toolkit study. Concept 12 explores that combination on the token profile screen. The combined direction is endorsed; this particular new composition is a proposal for review.

[Open concept 12](concepts/12-token-dossier-guildhall-folio.png) · [Exact generation prompt](concepts/guildhall-folio-prompt.txt)

Generated with the built-in imagegen tool using concepts 10 and 04 as material and composition references. No CLI/API fallback. Saved in the design worktree; no application source or campaign data changed.

## Shared visual language

| Element | Treatment | Purpose |
| --- | --- | --- |
| Workspace structure | Narrow walnut rails, visible grain, modest black iron fittings | Gives each screen a crafted physical frame without consuming the working area |
| Recessed backgrounds | Deep green woven cloth | Separates panels and supports readable light cards |
| Forms and reading | Warm ivory paper, layered folio edges, dark ink | Keeps dense controls readable while feeling like campaign records |
| Character identity | Complete user artwork on paper: full-body figures, portraits, or existing coin tokens; optional rims outside artwork | Makes tokens easy to recognize without forcing their shape |
| Ornament | Motifs chosen for each screen's purpose, kept at margins or in remaining space | Adds artistry without becoming a repeated toolkit-wide pattern or separating controls from content |
| Controls | Inset ivory fields, raised walnut secondary buttons, forest-green primary buttons | Makes affordances visible through material depth |
| States | Sage selection with an outline and checkmark; oxblood destructive actions with labels/icons | Keeps selection and risk clear beyond color alone |
| Type | Literary serif headings, readable control text and consistent numerals | Adds character while preserving scanning and editing |

The book is appropriate for profiles, notes, and other reading/form surfaces. Timeline and map workspaces should retain their broad working surfaces, using the same wood, cloth, paper, and illustration details rather than forcing every screen into a two-page layout. Shared materials and control states provide continuity; each screen's composition should fit its task.

The user does not want leaves to become a toolkit-wide scheme. The folio's botanical margins can remain specific to the illustrated character book. Other screens should use ornament that fits their content: the [Hotkey Settings revision](concepts/14-hotkey-settings-guildhall-v3.png) explores a small D20 crest and sparse dungeon-map linework. Keep these marks decorative and secondary to controls; do not make any one motif mandatory across every screen.

The [Encounter Setup concept](concepts/15-encounter-setup-guildhall-v4.png) takes a different path: the tactical map itself carries the fantasy character. A decorative compass was removed after user feedback because its gutter consumed map and stage-tab space. The screen uses the same walnut, cloth, paper and iron as the other screens without a folio layout, botanical borders or ornamental margin beside the map.

The user subsequently clarified that tokens also include full-body figures. [Concept 13 and artwork guidelines](token-artwork-guidelines.md) demonstrate a complete goblin silhouette on parchment alongside a mixed roster. Circular crops are not a requirement of this style. Preserve original artwork, transparency, and proportions; keep its presentation dimensions independent of tactical footprint.

Concept 13 v2 follows the user's sidebar feedback: center title plates on their own panel's content column and balance their top/bottom margins (corrected in v3), keep actions adjacent to the content they affect, and reserve remaining space for decoration. The roster's leaf flourish sits below Edit/Delete and may simplify or disappear when space is constrained.

## Profile-screen behavior to retain

- The existing manager and editor are separate modal dialogs. Combining them into a roster and editable folio is a proposed interaction change. Future implementation must define selection changes while edits are pending and preserve a clear close path; the pictured header close button alone does not settle those semantics.
- Keep Edit Profile and Delete Profile, single selection, and double-click to edit. The current manager can sort its table; the illustrated roster needs an equivalent sorting affordance if that composition is adopted. No New Profile action is introduced here.
- Ordinary field edits commit on acceptance and are discarded by Cancel. Save Profile represents the existing OK action; nonempty name and Hit Dice validation still apply. Hit Dice stays a text field.
- Base profiles are shared. Saving updates the shared profile and synchronizes map instances. Deleting requires confirmation and immediately removes live map instances using that asset; no undo is available.
- Persistent Current HP is read-only. Reset requires confirmation, then immediately changes persistent HP, status, and death saves. Cancel does not reverse a confirmed reset. The pictured immediate-effect note should remain, with the confirmation retained.
- Opening the current editor can normalize defaults in an incomplete shared profile. Do not promise that Cancel reverses those existing normalization effects.
- Retain footprint width/height, Stretch/Contain fit, initiative and DEX bonuses, all six ability modifiers, and the distinction between base data and gameplay state. Retain missing-asset diagnostics and an accessible asset path.

## Concept limits and next steps

The portrait artwork and names are examples. Roster HP values are intended as Max HP, matching the current manager; use an explicit Max HP label in refinement to avoid confusion with the separate current-HP readout. The preview grid/token in the generated artwork is illustrative and does not accurately demonstrate the labeled one-cell footprint; correct its geometry in implementation. The selection checkmark is a selection indicator, not a new multiselect or participation control.

The design needs responsive behavior, keyboard focus, hover/pressed/disabled/error states, a longer scrolling roster, and minimum-window/high-DPI checks before implementation. Measure text contrast against final textures and keep scrollable content clear of fixed final actions. Decorative borders can simplify as the window shrinks.

Next: review concept 13's full-body treatment alongside concept 12, then use this shared language and its mixed-artwork rules for future requested screen concepts. Implementation remains deferred.

## D20 ability modifier fields — concept 13 v4

The user proposed dice-shaped fields for the six ability modifiers. [Revision v4](concepts/13-guildhall-folio-full-body-v4.png) uses small ivory D20 forms with restrained brass facet lines, dark signed values, centered ability labels above, and adjacent up/down steppers. [Exact built-in imagegen prompt](concepts/guildhall-folio-d20-modifiers-prompt.txt).

Treat the die as an editable numeric field: preserve direct typing, Tab order, keyboard stepping, existing value limits, validation, accessible ability names, focus indication, and profile save/cancel behavior. Display the modifier itself, including its sign; a D20 silhouette does not limit the field to 1–20. Do not attach random rolling behavior. Facet lines and texture must leave the central value easy to read. Keep generous hit regions around the die and stepper even where the visible artwork is irregular.

The image is a concept proposal; the final editable, focused, disabled, and error appearances remain to be designed. The generated image slightly expands the ability section and compacts Token Appearance, which needs sizing review in implementation. Other numeric fields retain their ordinary treatment.
