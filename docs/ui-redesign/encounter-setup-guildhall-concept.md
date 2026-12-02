# Guildhall Encounter Setup — concept 15

[Open the current revision, v4](concepts/15-encounter-setup-guildhall-v4.png) · [Original draft](concepts/15-encounter-setup-guildhall.png) · [Current UI capture](current-ui/03-encounter-setup.png) · [Initial prompt](concepts/encounter-setup-guildhall-prompt.txt)

The user requested Encounter Setup as the next focused design concept. This screen uses the chosen Guildhall physical materials around a map-first preparation workspace. The full-body goblin appears alongside portrait tokens and whole-map thumbnails. The battle map itself provides the D&D atmosphere without making leaves or another ornament a toolkit-wide pattern. All revisions were made with built-in imagegen; no application source or campaign data changed.

## User-directed revisions

- [V2](concepts/15-encounter-setup-guildhall-v2.png) brought the goblin's selected map outline closer to a one-cell footprint. [Exact prompt](concepts/encounter-setup-footprint-revision-prompt.txt).
- The user observed that the compass and its left gutter consumed useful map and stage-tab width, and that Browse Token was awkward beside the last thumbnail. [V3](concepts/15-encounter-setup-guildhall-v3.png) removes the compass and gutter, widens the map/tabs to the tray's left edge, moves Browse Token to the Available Tokens header, and spaces four token cards across the row. [Exact prompt](concepts/encounter-setup-space-and-browse-prompt.txt).
- V3 inadvertently lost the first stage's miniature map image. [V4](concepts/15-encounter-setup-guildhall-v4.png) restores it so all three tabs carry comparable previews. [Exact prompt](concepts/encounter-setup-stage-thumbnail-prompt.txt).

## Functional mapping

- The large preview remains the direct-manipulation surface. Preserve zoom out/in/Fit, token drag placement, click-to-remove, grid, fog and difficult-terrain painting, panning/zooming, and collision checks.
- Stage tabs are a proposed presentation of the current tier/stage selection. Each stage retains its own map, tokens, grid settings, fog, and difficult terrain. Stage setup still needs editable names, per-stage map import/select, count changes, and a clear active-stage indication. Reducing the count currently truncates stages.
- The map tray contains complete battle maps, not individual props. Map browsing, dropping, and double-click selection remain available. The token tray needs drag and Browse Token, plus right-click profile editing; a keyboard alternative is needed during implementation.
- Grid size and offsets apply to the active stage. **Add Fog** and **Difficult Terrain** are mutually exclusive paint tools. Fog Type retains **Hide Token** and **Hide All** choices; fog color applies only to fog.
- Battle Music retains select, remove, audio-asset selection, volume and loop. The concept does not show the full music asset list; the final layout must keep that list reachable.
- **Save Encounter** is proposed wording for the existing **OK** acceptance. Keep Cancel and the existing encounter-setting commit behavior.

## Concept limitations and next steps

The map, character art, music title and values are illustrative. The generated goblin is not the user's exact token asset. V2 tightened the map goblin's red outline toward a one-cell square, but generated grid lines and token bounds are still illustrative; use the actual renderer and configured Width/Height/Contain or Stretch behavior in implementation. A full-body image must not silently change the tactical footprint or be forced into a circular mask.

Before implementation, verify the right inspector and fixed actions at smaller sizes and high DPI, all stage setup rows and music assets in scrollable space, clear tool focus/disabled states, and full-body, round, wide, transparent and padded token art. The user is reviewing visual concepts first; implementation remains deferred.

Next: review concept 15 v4 with the user and refine in response to feedback.
