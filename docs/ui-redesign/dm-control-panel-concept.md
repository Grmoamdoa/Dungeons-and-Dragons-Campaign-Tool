# Guildhall DM Live Control Panel

Concept 11 · 2026-09-22 · visual review only

![Guildhall DM Live Control Panel](concepts/11-dm-control-panel-guildhall.png)

## Art direction

Continue the user's preferred Guildhall Campaign Board aesthetic. Walnut rails and iron corner fittings establish the structure; green woven cloth backs the timeline and frame; ivory paper cards make dense controls readable. Ochre wooden title plaques, shallow carved detail, original painted token medallions, inset fields and raised buttons carry the artsy, physical-material character.

Concept 10 was supplied to built-in imagegen as the material/component reference. The standalone panel is a new screen composition. The [exact prompt](concepts/dm-control-panel-guildhall-prompt.txt) is preserved; no CLI/API fallback was used.

## Layout and functionality

| Region | Existing controls represented | Proposed presentation |
| --- | --- | --- |
| Header | Play; End Encounter | Persistent session actions and a DM-only scope badge |
| Mini timeline | Image/Audio/Battle clips, playhead, hidden/skip visualization, Move Clips / Draw Skip Range | Woven backing, thumbnail clips, red-wax encounter/playhead accents |
| Session clips | Clip selection | Compact paper cards with image/audio/encounter icons |
| Skip ranges | Start/end, add, add from playhead +5s, remove | Separate card explicitly labeled Session Only |
| Clip controls | Hide, ±1s, place before/after, timing, volume, music replay | One paper inspector with selected clip name and scope badge |
| Manual controls | Full Manual plus five individual rule overrides | Immediate encounter controls; five explicit checkboxes |
| Encounter tokens | Multi-selection, location, reserve/active, hidden/visible, stage movement, profile edit, initiative, movement count rule | Illustrated roster with textual state pairs and a compact action grid |
| Grid tools | Fog painting, Hide Token/All, color, difficult terrain | A separate compact card with exclusive paint modes |
| Footer | Reset Session Overrides; Apply Clip Changes to Campaign | Persistent, visibly distinct reset and commit actions |

The source of current behavior remains [the live-controls audit](audit-live-and-dialogs.md) and `ui/dm_control_panel.py`.

## Behavior to preserve

- Session clip overrides and skip ranges are distinct from encounter/token state. The footer's Apply Clip Changes action commits clip changes, not every combat setting shown in the panel.
- Token participation and player visibility are separate. An active token can be hidden; a reserve token can be visible.
- Individual manual-rule changes apply immediately to the encounter. Full Manual overrides the five groups; checkbox availability and status text must follow the existing logic.
- Add Fog and Add Difficult Terrain are mutually exclusive painting modes. The fog-mode selector must retain both Hide Token and All.
- Existing labels, tooltips, validation, multi-selection semantics, movement-count alternatives, and signal connections remain necessary even where the concept shows one example state.
- The panel stays a private operator window beside the battle map. This concept does not add a map or player-output viewport to the panel.

## Details to refine before implementation

The actual panel starts at 840×640 and scrolls; this is a larger three-column concept. At smaller sizes, use scrollable groups or a responsive arrangement while keeping session actions and save-scope information accessible. Minimum widths, typography, keyboard traversal, all button states, and high-DPI behavior need an interactive specification.

Portrait cards, section badges, the project heading, and compacted labels are proposed presentation changes. The skip inputs are shown as formatted times; the current panel requests numeric seconds, so formatting/parsing must be deliberately specified. The timeline's sample clip names, geometry, and skip shading are illustrative rather than a precision test of the example times. Current control enablement should determine the final live states.

Next: review this panel concept with the user. No application code was changed and implementation remains deferred.
