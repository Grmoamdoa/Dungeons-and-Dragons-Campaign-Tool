# Main timeline editor — focused concept

2026-09-22. Concept review only; the user explicitly deferred implementation.

## Preferred aesthetic — Guildhall Campaign Board

The user selected concept 10 as the strongest direction because of its physical material look. Preserve walnut framing, woven green cloth, ivory paper, dark iron fittings and restrained wax/painted accents. Focus future refinement on tactile depth and coherent material roles. This records an aesthetic preference, not a request to implement the application yet.

## Earlier direction: original tabletop fantasy

The user clarified that BGII was an example of artistic interface design, not an interface to copy. The revised concept uses a DM campaign folio: warm parchment, oxblood leather, forest-green controls, map marginalia and original dragon/dice motifs. It was generated fresh without a BGII or prior-concept image reference.

![Campaign-folio main editor](concepts/08-timeline-editor-campaign-folio.png)

[Exact prompt for concept 08](concepts/timeline-editor-folio-prompt.txt). Tool: built-in imagegen. This remains an unapproved visual proposal. Incidental marginal words and drawn audio icons are decorative, not new navigation or waveform functionality.

## Two additional alternatives

### 09 Arcane Observatory

![Arcane Observatory](concepts/09-timeline-editor-arcane-observatory.png)

Midnight blue panels, fine celestial engraving, silver edges and restrained teal selection. Keeps the asset library left, preview center and inspector right. A quiet, mystical direction suited to a dark session environment. The generated type label appears field-like; it would remain read-only. Destructive and disabled button states would need clearer differentiation in an implementation.

### 10 Guildhall Campaign Board — preferred

![Guildhall Campaign Board](concepts/10-timeline-editor-guildhall-board.png)

Walnut frames, green woven surfaces, ivory cards and woodcut heraldry. Moves the preview left, with the asset library and clip inspector beside it. The open Edit menu demonstrates the warmer control treatment. This composition is a proposal rather than current application behavior.

Both retain the same underlying assets, transport controls, clip timing, and Image/Audio/Battle tracks. Sample time/clip geometry is illustrative, not a pixel-accurate timeline specification. Both were generated fresh with the built-in imagegen tool; [exact prompts](concepts/timeline-editor-alternatives-prompts.json) are saved. Concept 10 is the preferred aesthetic; concept 09 is retained for comparison. Neither has been implemented.

## Earlier bronze-framed study

![Main timeline editor with File menu open](concepts/07-timeline-editor-focused.png)

## Design

- Thin carved bronze framing and restrained corner ornament preserve the classic CRPG character.
- The File menu uses a dark inset surface with a gold selected row. File, Edit, View, and Help retain their existing roles.
- Left: asset library with the actual Images, Audio, and Tokens tabs, plus Import Assets.
- Center: scene preview and Play, Stop, Next Scene transport controls.
- Right: parchment clip panel with Start and Duration text fields, selected filename, and Insert Encounter / Delete Selected Clip / DM Panel actions.
- Bottom: Image, Audio, and Battle tracks with a brass playhead and a narrow encounter marker.

## What is proposed

The current vertical editor would become three adjacent working panels above the timeline. A Start Presentation button would expose the existing View-menu action. The filename/thumbnail inspector and visible time readout are presentation changes, not new campaign fields. Native macOS menu behavior and native shortcut legends should be retained when this is implemented.

The screenshot shows a sample populated state. Clip positions, time alignment, marker placement, scrollbars, button enablement, hover/focus states, and window resizing still require an interactive layout specification. It is not a pixel-accurate timeline test. Existing image preview scaling, fixed-width battle markers, selection, drag/resize, shortcuts, and presentation-session restrictions must remain intact.

## Saved artifacts

- Earlier bronze study: `concepts/07-timeline-editor-focused.png`.
- Preferred aesthetic: `concepts/10-timeline-editor-guildhall-board.png`.
- [Exact prompt](concepts/timeline-editor-focused-prompt.txt).
- Tool: built-in imagegen, editing concept 01 as a visual reference. No CLI/API fallback.
- Earlier concept 01 is preserved for comparison.

Next: refine material and control treatments around the preferred Guildhall concept when requested. Implementation remains deferred.
