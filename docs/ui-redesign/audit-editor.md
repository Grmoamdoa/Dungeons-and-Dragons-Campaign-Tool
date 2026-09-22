# Editor UI audit

Scope: `ui/main_window.py`, `ui/asset_bin.py`, `ui/timeline_editor.py`, `ui/encounter_setup_dialog.py`, `ui/player_view_window.py`, and `ui/grid_controls_dialog.py`. Line numbers below refer to the audited source as it exists on 2026-09-22. This is an observed-behavior inventory followed by redesign implications; it does not change application code.

## Main window and presentation shell

### Observed

- `MainWindow` starts at 1200x850, restores saved geometry, and owns the project, timeline, asset bin, battle map, player window, DM panel, and presentation-session flags (`main_window.py:71-174`). The central widget is a `QStackedWidget` with presentation index 0 and battle-map index 1 (`main_window.py:588-683`).
- Presentation view is one vertical stack: a large dark preview label, a playback row, a clip/encounter edit row, the asset bin, and the timeline (`main_window.py:592-680`). Preview starts with “Click an image clip on the timeline to preview”; image rendering is aspect-preserving in the label.
- Playback row exposes Play, Stop, Next Scene, Delete Selected Clip, and DM Panel (`main_window.py:608-628`). The insert encounter button and Start/Duration text fields occupy a second row; the time fields are hidden until a clip is selected (`main_window.py:631-657`, `main_window.py:2128-2133`). Time formats are `M:SS.hh` and `S.hh`.
- Menus are File (new/load/save/save-as/import/exit), Edit (token profiles, insert encounter, delete clip, hotkeys), View (presentation session, DM panel, initiative, Full Manual, player battle sync options), and Help (manual, feedback) (`main_window.py:411-577`). Almost every action is registered in a customizable hotkey system; reserved shortcut collisions are rejected (`main_window.py:265-399`).
- Presentation session opens a separate `PlayerViewWindow`, moves it to the preferred second screen when available, fullscreens it, and changes the menu label to End Presentation Session (`main_window.py:743-830`). Editing controls and clip deletion are disabled while that session is active (`main_window.py:2128-2133`, `main_window.py:2330-2340`).
- Player projection has independent toggles for following DM stage, camera, and zoom, plus preserve-aspect (`main_window.py:513-567`, `main_window.py:1618-1708`). Defaults are follow stage/camera on, follow zoom off, preserve aspect on (`main_window.py:145-154`). Player battle snapshots are debounced at 33ms and also polled every 120ms (`main_window.py:125-140`).
- Battle entry switches the stacked view to the battle map. Returning to presentation can resume timeline playback, and ending a session offers to overwrite authored campaign values with clip-level DM changes (`main_window.py:2467-2520`, `main_window.py:2971-3003`, `main_window.py:1540-1554`).
- Moving selected battle tokens to another stage opens a small modal stage list and an optional “Set to Reserve after moving” checkbox (`main_window.py:1452-1511`). Token player visibility is changed by a separate DM signal carrying token IDs and a visibility string (`main_window.py:1452-1475`).

### Redesign implications

The shell currently mixes authoring, playback, live DM controls, and projection routing in one vertical page. A redesign should make the mode boundary explicit: authoring workspace, live encounter workspace, and player-output status should be discoverable without relying on the stacked-widget transition or menu-only toggles. Preserve the existing concepts of authored state versus temporary DM runtime state, and surface the pending “apply DM changes” decision at the transition where it matters.

## Asset bin

### Observed

- `AssetBinWidget` is a vertical widget with an Import Assets button and a three-tab `QTabWidget` (`asset_bin.py:96-135`). Images and tokens use icon grids (100px and 64px icons); audio uses list mode. Each list item stores the full filesystem path in `UserRole` and exposes it as a tooltip (`asset_bin.py:114-131`, `asset_bin.py:311-345`).
- Items are draggable through a custom `asset_path` MIME type (`asset_bin.py:39-93`). Timeline image/audio tracks accept those drops (`timeline_editor.py:287-317`, `timeline_editor.py:1289-1307`).
- Import accepts all supported, token, image, audio, or all-file filters. Type detection prioritizes `(token)` naming, then the selected filter, then file extension; duplicates and unsupported files are silently counted as skipped in a printed summary (`asset_bin.py:241-270`, `asset_bin.py:273-309`).
- Right-click on selected items offers Delete Asset(s). Deletion requires confirmation and removes paths from the current project bin, emits `assetPathsDeleted`, and explicitly warns that existing timeline or encounter references are not rewritten (`asset_bin.py:149-238`).
- Save/load is a shallow category-to-path dictionary. Loading clears the visible bin first, then re-adds paths based on extension/convention (`asset_bin.py:349-377`).

### Redesign implications

The bin has strong drag-and-drop semantics but weak asset discoverability (no search/filter, no usage indicator, no visible missing-file state beyond item disappearance on load). A redesign should retain category separation and path-backed references while making import result, duplicate/unsupported handling, and “used by” relationships visible before deletion.

## Timeline editor

### Observed layout and gestures

- The timeline has a ruler, three fixed tracks labeled Image, Audio, and Battle, a horizontal scrollbar, and a red playhead (`timeline_editor.py:504-550`, `timeline_editor.py:1269-1287`). Track labels consume a fixed left column. Zoom is controlled by dragging on the ruler; the anchor time stays under the cursor while zooming (`timeline_editor.py:1172-1249`).
- Image and audio clips are movable; their right edge resizes duration. Battle markers are fixed-width and are not resizable (`timeline_editor.py:71-169`, `timeline_editor.py:208-284`). Drag release writes start/duration and then snapping considers timeline start, playhead (when stopped), and other clip edges (`timeline_editor.py:258-280`, `timeline_editor.py:1592-1622`).
- Single click on the timeline sets the playhead and previews the active image; clicking a clip selects it. Double-clicking a battle clip opens encounter setup; double-clicking image/audio selects it (`timeline_editor.py:151-160`, `timeline_editor.py:1136-1170`).
- Clip styling communicates type: blue image, green audio, red battle. Selected clips get a blue border. Runtime-hidden clips remain in place but are drawn at 35% opacity (`timeline_editor.py:95-149`).
- Timeline state includes play/pause/resume/stop, Next Scene, continuous-play mode, current time, active audio, activated clips, zoom, scroll, and selected clip (`timeline_editor.py:461-502`, `timeline_editor.py:1309-1432`). Playback skips enabled ranges and resets to zero at the timeline end (`timeline_editor.py:767-778`, `timeline_editor.py:1491-1519`).

### Runtime hide/reserve and temporary overrides

- DM runtime state is separate from authored clip data: `clip_overrides`, `skip_ranges`, and `meta` (`timeline_editor.py:498-502`, `timeline_editor.py:579-640`). Overrides can hide a clip, change start/duration, change audio volume, or change battle music volume/loop (`timeline_editor.py:584-610`).
- Effective visibility is authored `enabled` AND not runtime `hidden`; effective timing and volume resolve runtime overrides first (`timeline_editor.py:642-710`). Hidden clips are excluded from playback and timeline-end calculation while their widgets remain visually present at reduced opacity (`timeline_editor.py:712-736`, `timeline_editor.py:1624-1631`).
- Runtime state can be reset or applied back into authored timeline data. Applying reports changed clip count and clears runtime overrides (`timeline_editor.py:792-922`).
- Battle “reserve” is not a timeline clip state: it belongs to token combat participation in encounter/map data. The main window’s stage-move dialog can optionally set moved tokens to reserve (`main_window.py:1496-1511`); encounter normalization accepts only active/reserve values (`encounter_setup_dialog.py:1291-1320`).

### Redesign implications

The current visual language makes runtime-hidden clips look disabled but offers no inline reason, scope, or reset affordance. A redesign should distinguish authored disabled, DM-hidden, skipped, and reserve token states while preserving the temporary-versus-authored boundary. Consider exposing runtime override badges and a compact runtime change list adjacent to playback controls.

## Encounter setup dialog and map preview

### Observed layout

- `EncounterSetupDialog` is a minimum 800x600 modal. The top-level layout is a two-column split: a large preview on the left and a vertically scrollable settings panel on the right (`encounter_setup_dialog.py:1348-1430`, `encounter_setup_dialog.py:1510-1514`).
- Preview group title says “Drop Tokens Here, Click Placed Token to Remove.” It contains zoom minus/plus/Fit controls, a percentage label, and an interactive `MapPreviewLabel` (`encounter_setup_dialog.py:1391-1410`). Preview supports token placement/removal, grid rendering, fog painting, difficult-terrain painting, zoom/pan, and footprint collision checks (`encounter_setup_dialog.py:356-1218`).
- Right panel sections are Map Image, Battle Map Assets, optional Multi-Map Setup, Grid Settings, Available Tokens, and Battle Music (`encounter_setup_dialog.py:1426-1509`). Map can be browsed, dropped into the map field, or selected from image assets. Tokens can be browsed/dragged and right-clicked to edit profiles. Music can be selected from project audio assets, removed, volume-adjusted 0–100%, and looped.
- Stage setup is toggled by a checkable “Setup Tiers/Stages” button. Stage count is 1–`MAX_MAP_TIERS`; each row has editable name, drop field, Import Map, and Select (`encounter_setup_dialog.py:1437-1457`, `encounter_setup_dialog.py:1620-1648`). Switching stages saves the current preview into the old stage and loads the selected stage; reducing count truncates stages and adjusts the active ID (`encounter_setup_dialog.py:1664-1697`).
- Grid settings are per active tier: Show Grid, size 10–500px, offsets −500…500px. Fog and difficult terrain are mutually exclusive painting tools; enabling one unchecks the other (`encounter_setup_dialog.py:1460-1477`, `encounter_setup_dialog.py:1965-1985`). Fog offers hide-token versus hide-all mode and a color picker. Tool checkboxes reset to off when initial settings are loaded, while persisted fog/terrain squares are restored (`encounter_setup_dialog.py:1999-2026`).
- Token placement rejects overlapping footprints, stores grid coordinates, footprint dimensions, visual fit mode, and active/reserve combat participation. Clicking a placed token removes it (`encounter_setup_dialog.py:1854-1884`).
- `get_settings()` writes both legacy primary-tier fields and the full `map_tiers` array, including map, grid, tokens, fog, and difficult terrain (`encounter_setup_dialog.py:2029-2067`).

### Redesign implications

The modal is information-dense and forces map, stage, grid, visibility, token, and music decisions into one scroll column. Keep the left preview as the authoritative direct-manipulation surface, but group tools around the canvas and make active-stage context persistent. Stage switching currently depends on save/load side effects; a redesign should make unsaved stage edits and the active stage unmistakable. Fog mode and token visibility should be named in player-facing terms because “hide token” and “hide all” have materially different privacy outcomes.

## Player view and projection/privacy

### Observed

- `PlayerViewWindow` is a black, borderless-content `QWidget` with one centered label and no controls (`player_view_window.py:12-31`). It is fullscreened and placed by `MainWindow`, rather than choosing its own screen (`main_window.py:799-808`).
- It can show a path or pixmap, clear to “Waiting for presentation…”/“No active scene”/“Unable to load scene,” and re-scales the stored pixmap with `KeepAspectRatio` on resize (`player_view_window.py:33-75`). Status text replaces the image.
- In battle mode, the player window receives a rendered snapshot from the battle map. Stage, camera, zoom, and aspect behavior are controlled by MainWindow toggles; player refresh is timer/debounce driven (`main_window.py:1618-1684`).

### Redesign implications

Projection is intentionally quiet for players, but the DM currently has no single compact privacy/status surface. A redesign should show the DM which stage, camera, zoom, fog mode, and token visibility are currently being sent to players, while keeping player output free of editor chrome. Preserve the “no active scene” fallback and aspect-ratio choice as explicit states.

## Standalone grid controls dialog

### Observed

- `GridControlsDialog` is a 220px-minimum-width tool window that stays on top (`grid_controls_dialog.py:10-22`). It contains Show Grid, Size (10–500px), Offset X, and Offset Y (−500…500px), all in a compact form (`grid_controls_dialog.py:25-64`).
- Changes emit dedicated signals immediately: visibility, size, X offset, and Y offset (`grid_controls_dialog.py:67-71`). `set_initial_values()` blocks signals during synchronization (`grid_controls_dialog.py:73-90`). Closing hides the dialog and ignores the close event so the instance can be reused (`grid_controls_dialog.py:92-95`).

### Redesign implications

This duplicates the encounter editor’s grid controls. Decide whether the redesign has one shared grid tool model with contextual presentation, or intentionally keeps a lightweight live-map popover. If both remain, their ranges and labels should stay synchronized and the user should be able to tell whether a change is temporary live adjustment or authored encounter data.

## Cross-cutting design notes

- The data model already distinguishes authored encounter settings, authored timeline clips, and temporary DM runtime overrides. The redesign should expose those scopes in the UI rather than flattening them.
- “Stage,” “tier,” and “map tier” are the same concept in current UI text and data. Standardize on one user-facing term.
- Drag/drop is central across assets, maps, tokens, and timeline clips. Any redesign should preserve keyboard and pointer alternatives for the same actions.
- Existing confirmation and safety language is strongest around asset deletion and applying DM changes. Retain those decision points and add equivalent clarity where stage reduction, token removal, or fog edits can discard work.
