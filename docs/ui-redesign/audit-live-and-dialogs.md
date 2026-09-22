# UI redesign audit: live controls and dialogs

This audit records the current PyQt6 UI behavior in the live control panel, battle map, and supporting dialogs. Line references point to the current source and are intended as anchors for a visual redesign. The first section is observed behavior; the final section contains redesign concepts and should not be read as existing functionality.

## Observed implementation

### DM live control panel (`ui/dm_control_panel.py`)

- `DMControlPanelDialog` is a non-modal tool window titled “DM Live Control Panel”, opened at 840×640 with persisted geometry (`dm_control_panel`) (lines 393–400). It uses a dark custom palette/theme after construction (704 onward).
- The top of the window is a custom `MiniTimelinePreview` (minimum height 150) and a hover-time label. The body is a horizontal split: a clip list on the left (stretch factor 2) and a scrollable control column on the right (factor 3, minimum width 420) (421–464).
- The timeline paints three rows—Image, Audio, Battle—with colored clip blocks, hidden clips greyed out, skip ranges amber, a red playhead, and a hover cursor/time label. In “Move Clips” mode, clicking selects and dragging moves a clip; in “Draw Skip Range” mode, click-drag draws a range (class begins at 47; interaction mode and mouse handlers around 82–291).
- “Clip Controls” offers Hide Clip, Move −1s, Move +1s, Place Before Prev, and Place After Next (468–486). “Timing / Volume” exposes editable start and duration text fields, a 0–100 horizontal volume slider, percentage label, and a “Replay battle music when finished” checkbox (488–508). Time edits are applied on `editingFinished` (666–669).
- “Skip Ranges (Session Only)” has mutually exclusive Move Clips/Draw Skip Range buttons, start/end inputs, Add Range, Add From Playhead (+5s), Remove Selected Range, and a list of ranges (510–548). Skip ranges are session overrides and have their own creation signal.
- “Session Controls” contains Play and End Encounter, followed by “Grid Settings”. Grid settings include Add Fog, Fog Type (Hide Token or All), Choose Color, and Add Difficult Terrain (550–592). Fog/terrain changes are emitted immediately through panel signals.
- “Manual Controls” exposes a Full Manual checkbox plus five individual toggles from `MANUAL_CONTROL_FEATURES`: initiative requirements, turn enforcement, movement rules, action restrictions, and combat automations. Descriptions are tooltips; state is synchronized from the map (594–612, 902–965).
- “Encounter Token Controls” contains a multi-selection list, location label, movement count rule combo (5e simple, orthogonal, DMG alternating), Manage Initiative, Set Reserve/Set Active, Move to Stage, Edit Profile, and Set Hidden/Set Visible (614–642). Selection changes update enabled states and selected location (1613–1630).
- Bottom actions are Reset Session Overrides and Apply Clip Changes to Campaign (644–652). The latter emits a request; the panel itself does not persist campaign data.
- Panel signals separate UI intent from map ownership: play/pause, end encounter, initiative manager, token participation/visibility, stage movement, movement rule, fog/terrain, manual controls, and campaign clip application are emitted (376–391). Close saves geometry (700–702).
- The panel maintains runtime state separately from clip snapshots, selected clip, playhead, battle-token selection, fog color, and manual-control state (401–418). A refresh can therefore overwrite displayed controls from map state; controls are not an independent source of truth.

### Initiative manager (`ui/initiative_manager_dialog.py`)

- `InitiativeManagerDialog` is a non-modal tool window titled “Initiative Manager”, 860×640, with persisted geometry (86–107). A yellow focus hint sits above the content and tells the DM to enter rolls in the highlighted right column.
- The “Team Assignments” group contains a status label and a vertical scroll area capped at 280 px high (minimum 170). Team buckets are generated dynamically, each with a colored header, count, optional Set Reserve/Set Active button, and a small drag-and-drop list (119–145; 425–489). An Unassigned bucket is always present when teams exist.
- The main table has Token, Status, HP, and Initiative Roll (Edit) columns. Rows are single-select, editable, alternating-color rows; only the initiative column uses a special delegate with integer validation −100…100, yellow background, and a bold header/tool tip (147–180).
- Bottom controls are Generate New Token…, Set Teams…, Full Manual (checkable), Manual Controls…, Refresh, Apply, and Close (181–207). Generate prompts for 1–50 “New Combatant” tokens (747–759).
- Refresh pulls a snapshot from the battle map, recreates table rows and team buckets, and clears the local dirty flag (218–306). Editing a roll or dragging a bucket marks the dialog dirty (317–320, 565–587).
- Closing while dirty auto-applies team assignments and initiative values; a failed validation keeps the dialog open (308–315). Apply validates duplicate/missing team entries and integer/range errors, then calls `apply_team_assignments` and `apply_initiative_values(start_if_ready=True)` (696–745).
- Initiative is required for eligible living tokens unless manual initiative control is enabled; missing values produce a warning and a refresh. Successful initiative changes show an information box; team-only changes are intentionally silent (713–744).
- Full Manual changes the battle-map mode immediately and changes the button label/style and focus hint (322–347). Manual Controls opens one non-modal `ManualControlsDialog`, synchronized through map signals (349–374).

### Manual controls (`ui/manual_controls_dialog.py`)

- This is a non-modal tool window titled “Manual Controls”, 520×390, with persisted geometry and the readable light dialog theme (53–71).
- The layout is a wrapped introduction, a blue status label, a “Manual rule controls” group containing five checkboxes, and a Close button (73–109).
- Toggling a checkbox immediately calls the supplied callback. Full Manual disables the individual checkboxes while preserving their displayed selections; the status text says either that all rules are manual or gives the active count (113–162).
- The dialog owns no encounter state. Callers must call `set_controls_state` when the map changes elsewhere (45–51, 113–129).

### Action resolution (`ui/action_resolution_dialog.py`)

- `ActionResolutionDialog` is a readable-themed dialog with minimum width 460; it has no explicit modal flag but is used with `exec()` from the map (97–102, map call sites around 6435–6760).
- Vertical content: actor/target/action context label; optional sequence-context label; Specific Action Name field; Resolution Mode radio group (Attack/Effect); Outcome group (Miss, Hit, Critical Hit, No Effect / Target Saved, Effect Applied); Damage & Healing group with 0–999 spinboxes; Apply Conditions checklist; optional condition-duration group; DM Notes text edit; OK/Cancel (104–203).
- Conditions are a fixed-height 150 px checkable list built from predefined conditions. Checking entries dynamically rebuilds duration rows with rounds, an anchor choice, and phase controls (165–182, 244–344).
- Attack/effect mode controls which outcome radios are visible; hit/critical/effect-applied outcomes enable damage/healing inputs. In `log_only` mode (custom or Ready Action), resolution, outcome, damage, and conditions are hidden and the dialog becomes a simple action description form (205–242, 353–384).
- Context text is generated from actor/target/action category; legacy categories are normalized to Single Target Attack or effect mode (57–95, 205–218). OK/Cancel return the collected result; no incremental state is written while editing.

### AOE hit selection (`ui/aoe_hit_selection_dialog.py`)

- “Select AOE Hits” has a minimum size 700×420 and readable light theme (39–44). It displays an actor/origin context line explaining that checked targets and row order control resolution.
- The central read-only, single-row-select table has Hit?, Token, Status, AC, HP, and Dist columns, alternating rows, hidden vertical header, and content-sized columns (53–62).
- Move Up and Move Down buttons reorder rows; OK/Cancel commit or discard. Candidate checks are read in current row order as token IDs (64–145). No range or eligibility changes occur in this dialog; candidates are supplied by the battle map.

### Token profile editor (`ui/token_profile_editor_dialog.py`)

- `TokenProfileEditorDialog` is modal, titled “Edit Profile – <token name>”, minimum width 350, and can use the source image as its window icon (42–68). Invalid profile input schedules rejection on the next event loop tick (43–51).
- The form is grouped under “Base Combat Stats”: Name; Max HP (1–9999); a read-only Current HP label; Armor Class (0–50); Speed (0–300, 5-ft step); rectangular footprint width/height; Visual Fit; Initiative Bonus; DEX Bonus (tie-break); Hit Dice; and a reset-current-HP button. A second “Base Ability Modifiers” group contains STR/DEX/CON/INT/WIS/CHA modifiers (190–299).
- Current HP is deliberately shown as persistent state rather than a direct editor field; a reset button sets current HP to max (205–208, reset handler around 334–359). Max HP changes update the displayed/current constraint.
- Accept writes directly into the shared `token_profiles` dictionary after validation, including name, base stats, footprint, visual fit, initiative/DEX bonuses, hit dice, ability modifiers, and current-HP/status normalization. The reset action can also mutate persistent current HP before final acceptance after a Yes/Cancel confirmation (341–356). Cancel leaves ordinary edits unchanged; the profile manager and battle map invoke this dialog modally (accept around 359; map 7297–7321).
- Profile initialization is defensive and mutates missing/default keys in the shared profile: max/current HP, status, initiative, footprint, visual mode, hit dice, ability modifiers, and death saves (70–188). Status is normalized among alive, unconscious, stable, and dead, with HP/death-save-derived repairs.

### Profile manager (`ui/profile_manager_dialog.py`)

- “Token Profile Management” is a 600×400 minimum, 700×500 default dialog with persisted geometry (66–70, 54–57). It does not apply the readable dialog theme itself.
- A read-only, sortable, alternating-row table shows thumbnail, Name, Max HP, AC, and Speed. Thumbnails are 48×48; missing files show “⚠️ Missing” and a path tooltip (72–90, 110–167).
- Edit Profile…, Delete Profile, and right-aligned Close sit below the table (92–108). Edit is enabled only with a selection and an importable editor; double-click also edits (169–177, 234–242).
- Editing runs the modal profile editor against the shared dictionary, refreshes the row, sets a modified flag, and emits `profileEdited` (243–269). Deletion requires a No-default confirmation and warns that live map instances are removed immediately, other setups may later use defaults, and the action cannot be undone. On confirmation it deletes the shared profile and emits `profileDeleted` (271–311).

### Generated token stats (`ui/generated_token_stats_dialog.py`)

- “Set Generated Token Values” is modal, minimum width 360, and readable-themed (36–49). It is a compact form rather than a grouped multi-panel editor.
- Fields are Name, Max HP, Current HP, Armor Class, Speed, Size width×height, Visual Fit (Stretch/Contain), Initiative (blank means not set), DEX Bonus, Token Skin, and Status (alive/unconscious/stable/dead) (55–146).
- Choose Skin… opens the modal skin picker; the selected skin is displayed by profile name or “Default art”. Choosing the token’s base asset is normalized to no override (187–203).
- Max HP changes clamp Current HP. Accept requires a non-empty name and integer initiative in −100…100, then returns an updates dictionary; this dialog does not directly mutate the map until its caller applies updates (148–164, 205–236).

### Token skin picker (`ui/token_skin_picker_dialog.py`)

- “Assign Token Skin” is modal, 520×420, geometry-persistent, and readable-themed (15–28).
- It shows an explanatory label and a static icon-mode list with 80×80 images, 8 px spacing, profile-derived names, and path tooltips. Existing skin is preselected; otherwise the first valid image is selected (30–63).
- Double-click accepts. OK is disabled when no valid asset exists; the list is disabled and displays a no-assets message in that state. `get_selected_skin_path` returns the selected asset path (65–89).

### Token notes (`ui/token_notes_dialog.py`)

- “Token Notes” is modal, 460×320, geometry-persistent, and readable-themed (9–16).
- It consists of a single expanding plain-text editor with an encounter-only DM-notes placeholder and OK/Cancel buttons (18–31). The caller writes notes only after Accepted and only when text changed (battle map 7107–7125).

### Hotkey settings (`ui/hotkey_settings_dialog.py`)

- “Hotkey Settings” is a 720×520 geometry-persistent dialog. It starts with wrapped explanatory text, then a read-only single-row-select table with Menu, Command, Built-in, and Hotkey columns (24–61).
- A “Selected hotkey” key-sequence editor and Clear Selected button sit beneath the table, followed by OK/Cancel (63–83). Selecting a row loads pending state; editing or clearing updates only a pending dictionary and the table display (119–153).
- OK validates against reserved shortcuts and duplicate custom assignments. Conflicts show a warning and keep the dialog open; valid changes are returned on acceptance (155–179). This is a transactional editor.

### Feedback notes (`ui/feedback_notes_dialog.py`)

- “Feedback Notes” is 760×620 minimum and 920×760 default with persisted geometry (31–41). It does not apply the readable dialog theme explicitly.
- The form has Issue Details: Type (Bug/Error/Usability Issue/Feature Request/Other), Severity (Low/Medium/High/Critical, default Medium), Summary, Workflow/Area, Repro Steps, Expected, Actual, Error/Logs, and optional Reported By (43–104).
- A read-only Generated Feedback Report preview follows and updates on every form field change. Copy Report sends the generated text to the clipboard; Save Report… opens a file picker defaulting to a timestamped text file in the user home directory (106–137, 139–217). Close is the only dialog dismissal control.
- The generated report includes timestamp, application, type, severity, reporter, platform, Python version, and all narrative fields, with “not provided”/“none provided” fallbacks (139–185).

### User manual (`ui/user_manual_dialog.py`)

- “User Manual” is a 700×520 minimum, 900×700 default dialog with geometry persistence (10–16).
- A read-only `QTextBrowser` renders the bundled Markdown manual, starts at the beginning, and does not open external links. A Close button occupies the bottom (18–33).

### Shared dialog theme (`ui/dialog_theme.py`)

- `apply_readable_dialog_theme` sets a light gray dialog background, black text, white editor bases, pale alternating rows, blue selection, dark-on-light buttons, visible group-box/header borders, and consistent controls (8–93).
- The application event filter applies the theme only to dialogs/menus with no own stylesheet. Dialogs with custom stylesheets retain those styles (96–145). `build_question_message_box` creates a Yes/No question box with Yes as default and applies the readable theme (148–162).
- The DM control panel and battle-map context menus deliberately use dark bespoke styling, so the application currently mixes light dialog surfaces with dark combat control surfaces.

### Battle map (`ui/battle_map_widget.py`)

- `BattleMapWidget` is a strong-focus, drag-and-drop widget with a dark `#101010` background, zoom level, pan offset, grid visibility/labels, map tiers/stage selector, fog and difficult-terrain editing state, token list, combat/turn state, movement/action target modes, and animation timers (320–449).
- The stage selector is an overlaid combo box, hidden until needed. The map paints tokens, footprints, grid, fog, difficult terrain, movement highlights, active-turn indicators, condition rings/abbreviations, player visibility, and other combat overlays through the custom paint path. Constants define a 4-condition visible ring cap and an overflow indicator (top-level constants around 70–180; render methods around 4792 onward).
- A resizable battle-log overlay appears only when log history is non-empty. It is a translucent black frame at the lower-left, with monospace read-only text and a small resize handle; width/height are clamped to the widget bounds (1612–1715).
- Right-clicking a token opens a dark context menu. The menu begins with disabled status/location/condition/player-visibility information, then Actions (single-target attack, AOE attack, ready action/reaction, custom log action), Move Token, optional Rotate Token, Player Visibility, Set Status, Combat Participation, optional Death Saves, Manage Conditions, Notes, and Remove Token (5460–5651).
- Right-clicking the background offers Start Combat, End Combat, Next Turn (N), End Encounter (Esc), Fit View, and Show Grid Coordinates. Actions are enabled/disabled from current combat/token state (5653–5679).
- Rule enforcement is stateful and centralized in the map. Without manual overrides, only alive/non-incapacitated tokens act, movement is limited by speed and turn ownership, initiative may be required, and reaction/opportunity-attack restrictions apply. Manual controls bypass specific gates independently (6435–6462, 7323–7344).
- Start Combat blocks while another selection/animation is active, requires tokens, and normally requires initiative for eligible living tokens. If every eligible token is missing initiative it offers to open the setup workflow; initiative manual mode starts combat without that requirement (5826–5885).
- Action resolution, AOE hit selection, notes, skin assignment, profile editing, and generated-token placement are modal or explicit selection workflows launched from the map. Accepted changes update token runtime data, emit `tokenDataModified`, refresh rendering, and often update the shared persistent profile (6435 onward; notes/skin/profile handlers 7107–7321).
- Status changes have persistent consequences: Alive clears death saves and may restore HP to 1; Unconscious/Stable set HP to 0 and clear saves; Dead sets HP to 0 and death saves to 0/3. Concentration can end, initiative can rebuild, combat can auto-end, and profile persistence is updated (6948–7065).

## Redesign concepts (proposals)

These are design directions inferred from the implementation above, not requested behavior changes:

- Treat the battle map as the primary “stage” surface and make the DM panel a dockable command rail with three explicit modes: timeline/session, encounter rules, and selected-token inspector. This would make the current scroll-heavy panel easier to scan while preserving its signals.
- Replace the current dense right-click menu with a compact token inspector that keeps status, HP/death saves, visibility, participation, conditions, and action permissions visible. Retain the context menu as a fast path for experienced DMs.
- Give manual controls a persistent “automation state” indicator near combat status. The existing Full Manual and five independent overrides are high-impact permission switches and should remain visually distinct, with one-click explanation of which gates are bypassed.
- In Initiative Manager, keep the highlighted editable column but add a visible “ready to start” summary, missing-roll count, and team participation summary above Apply. Preserve the current auto-apply-on-close behavior or make it explicit in the footer.
- Reframe profile editing into “base profile” versus “live encounter state” tabs or sections. Current HP, status, and death saves are persistent state with gameplay effects, while AC/speed/footprint are base stats; the source already treats them differently.
- Use image-first cards or a larger grid for skin/profile selection, but preserve asset-path tooltips and missing-file states because those are the current recovery affordances.
- For Action Resolution and AOE selection, show a compact resolution summary that updates as outcome, damage, conditions, and target order change. Keep the existing validation and transactional OK/Cancel semantics.
- Standardize surfaces and emphasis tokens across the light dialogs, dark DM panel, dark map, and dark menus. The redesign should retain contrast for yellow initiative fields, amber manual mode, red combat-danger states, and hidden-player visibility.
- Make save scope explicit in every mutable workflow: immediate encounter change, session-only override, campaign/profile persistence, or copy/export. The current code already has these scopes but communicates them unevenly through labels and behavior.
- Preserve geometry persistence for recurring tool windows and keep the battle log resizable/overlaid; these are established workflow affordances used by the current implementation.
