# Guildhall Folio — full-body and mixed token art

The user clarified that token assets may be full-body figures rather than coin/portrait images. The design must support both equally, including a mixed roster. Concept 13 uses the supplied goblin to demonstrate a figure on parchment beside framed portraits.

[Concept 13, revised](concepts/13-guildhall-folio-full-body-v4.png) · [Original concept](concepts/13-guildhall-folio-full-body.png) · [Original built-in imagegen prompt](concepts/guildhall-folio-full-body-prompt.txt) · [Sidebar revision prompt](concepts/guildhall-folio-sidebar-revision-prompt.txt) · [Unchanged source token](inputs/goblin-token.png)

Generated with built-in imagegen using concept 12 as the UI style reference and the supplied goblin as the artwork reference. The generated goblin is a concept rendering, not a pixel-identical compositing of the original asset. A real UI must display the user's original artwork unchanged. No application code was modified.

## Sidebar refinement

The user requested better centering of the Token Profiles gold plate and a placement for the leaf ornament that does not displace the controls. Revision v2 centers the plate on the roster column, moves Edit Profile / Delete Profile directly beneath the last card, and reshapes the leaves into a compact horizontal flourish below the action row. Generated with built-in imagegen from concept 13; the original remains available. This revision establishes a design rule: place related controls with their content, then fit decoration into remaining space. At smaller sizes or with a longer roster, ornament should shrink or disappear before it pushes controls away.

## Design rules

1. **The surrounding UI supplies the shared style.** Walnut structure, green cloth, ivory paper, typography, and control states unify the screen. The asset keeps its own silhouette and visual style.
2. **Use one flexible image region.** Preserve transparency and aspect ratio for full figures, round tokens, rectangular portraits, and wide creature art. Do not apply a mandatory circular mask or add a coin base. Any optional decorative frame belongs outside the complete artwork and must not conceal it.
3. **Make the dossier illustration generous.** A full figure can occupy a taller area of the folio, while a portrait uses a smaller illustration area. Keep every ear, wing, weapon, foot, and irregular base visible. Adapt the illustration layout without changing available editing controls or gameplay meaning.
4. **Keep roster rows consistent.** Align names, stats, and state badges independently of each image's shape. Scale art into a bounded thumbnail region and put selection/focus on the card or region. Do not turn selection into a forced ring around a figure.
5. **Separate display size from tactical footprint.** A tall PNG does not imply a tall creature footprint. Retain the user's Width/Height choices and show their gameplay bounds explicitly. Use Contain when preserving proportions is desired; retain the existing Stretch option. Do not automatically change a 1×1 footprint to 1×2 just to enlarge the art.
6. **Respect source bounds and padding.** The map preview should reflect actual fit behavior. A future optional display-only treatment of transparent margins may improve small thumbnails, but must not silently crop the original, discard visible pixels, or change map placement/collision. An independent portrait/focal crop would be a separate feature, not assumed by this concept.
7. **Support varied contrast.** Keep thumbnail paper mostly untextured and consider a subtle neutral backing for exceptionally light art. Status text stays separate from artwork. Test transparent edge quality on both light paper and dark cloth.

Apply these rules to the asset bin, profile manager/editor, encounter token trays, DM roster, initiative entries, and any token previews. The map continues to use the user's artwork and existing footprint/fit model.

## Source and current behavior

The unchanged input was copied from `~/Downloads/Goblin (token).png` to `inputs/goblin-token.png` so the reference remains with the design package. It is a 1664×2496 RGBA PNG with true transparency. The nonzero-alpha bounds are `(197, 432, 1500, 2422)` in Pillow's exclusive-right/bottom convention; the source includes substantial transparent padding, especially above the figure. That padding is not a black backdrop and should not be destructively removed.

The current Asset Bin and Profile Manager already preserve aspect ratio in 64×64 and 48×48 thumbnails respectively. Both scale the full source canvas, so this portrait-shaped, padded image looks smaller than a square coin at the same icon size. The proposed larger thumbnail regions and full-page illustration improve presentation but require actual layout work later.

The current map's Contain mode scales the source canvas proportionally inside the configured footprint; Stretch scales to the footprint without preserving aspect ratio. Transparent source padding remains part of that canvas. Footprint geometry also affects movement, collision, fog, selection, and overlays. Those mechanics must remain independent of aesthetic illustration sizing.

## Concept limitations and next steps

The goblin's profile numbers are illustrative. Imagegen reproduced the supplied art as a close visual reference; it should not become a replacement token asset. The small preview grid in concept 13 has inconsistent subdivisions relative to its 1×1 label: a real preview must use the actual map renderer and accurately indicate one occupied cell, including the source padding. Other profile save/reset/delete caveats in [the combined style notes](guildhall-folio-style.md) still apply.

Next: review the visual treatment and carry these artwork rules into subsequent requested concepts. Implementation remains deferred. During later implementation verify round, portrait, tall, wide, padded, and transparent assets in both display thumbnails and tactical previews.

### Vertical plate spacing — revision v3

The user noted that v2 centered the plate horizontally but left too little space above it. V3 moves the plaque down slightly to balance the green-cloth gaps between the upper rail, plaque, and first card. The rest of the layout remains the same composition. [Previous v2](concepts/13-guildhall-folio-full-body-v2.png) and the [exact built-in imagegen correction prompt](concepts/guildhall-folio-plate-vertical-prompt.txt) are retained. Use equal top and bottom spacing as an explicit layout rule in future implementation.

### D20 modifier fields — revision v4

At the user's suggestion, v4 replaces the six ability modifier rectangles with ivory D20 forms, readable signed values, labels above each die, and separate stepper arrows. The numeric values and save semantics remain the same. The generated layout gives these controls more height and compacts Token Appearance below; verify space and hit areas before implementation. [Previous v3](concepts/13-guildhall-folio-full-body-v3.png) and the [exact built-in imagegen prompt](concepts/guildhall-folio-d20-modifiers-prompt.txt) are retained.
