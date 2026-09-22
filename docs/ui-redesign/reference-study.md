# Baldur's Gate II visual reference study

Inspected 2026-09-22. Primary direction: the original Shadows of Amn-era brown, sculptural interface. Search results mixed the original game, Enhanced Edition, the first game, and UI mods; those were not treated as interchangeable references.

## Saved references

The local screenshots are research references, not assets for shipping in the application. Exact page/image URLs are recorded in [sources.json](references/sources.json).

| Reference | Source and saved image | Visual observation |
| --- | --- | --- |
| Original inventory | [WSGF retail BGII report](https://www.wsgf.org/dr/baldurs-gate-ii-shadows-amn) · [local image](references/bg2-inventory.jpg) | Sculptural warm-brown surround, inset wells, strong grouped regions, vertical icon rail, selected portrait. |
| Mage book | [Contemporary BGII review, page 2](https://caltrops.com/review0009p2.php) · [local image](references/bg2-spellbook.jpg) | Physical open-book metaphor, paired parchment pages, stable surrounding rails. |
| Journal | [BGII review, page 1](https://caltrops.com/review0009.php) · [local crop](references/bg2-journal-full.jpg) | Large shaped tabs, ink text, rich framing around a relatively quiet reading surface. |
| Gameplay | [BGII review, page 1](https://caltrops.com/review0009.php) · [local crop](references/bg2-gameplay.jpg) | Scene-first composition, portrait rail at the edge, compact log and bottom action icons. |
| Gameplay settings | [Series beginner guide](https://www.saber-scorpion.com/gaming/rpg_bg_beginners.php) · [local image](references/bg2-settings.jpg) | Gem sliders, round toggles, inset panels and a dedicated explanatory text area. Exact edition is not independently verified. |

An alternate journal crop from [AmstradHero's article](https://amstradherocreations.blogspot.com/2010/02/lost-art-of-keeping-journal.html) is also saved as `references/bg2-journal.jpg`; it duplicates the visual content of the journal reference and adds no separate design conclusion.

## Transferable principles — our design interpretation

**Make the frame functional.** Use relief and material boundaries to explain groups. Stable edges should help the DM recognize navigation, canvas, selection, and actions at a glance.

**Give different tasks different surfaces.** A tactical map wants a dark perimeter. Profiles and notes benefit from parchment. Neither needs the same texture intensity as the outer frame.

**Make selection feel physical.** An inset well, raised edge, or small gemstone provides tactile feedback. Pair it with a focus outline and explicit text/icon state so it remains understandable without color.

**Let character art carry identity.** Portrait rails and thumbnails can make repeated token work faster to scan. Names, HP, participation, and visibility still need textual labels.

**Place atmosphere at the perimeter.** Original games devoted substantial space to decorative framing. Our desktop tool should retain the craft while using smaller borders and more room for maps, tables and timeline editing.

**Use a book where the task resembles reading.** Profile forms, token notes, the manual, and feedback/report reading can share restrained folio treatments. Live movement and timeline work should remain direct manipulation surfaces.

## Differences to preserve

This program is a local campaign presenter and encounter runner. Its signature object is an authored timeline with encounters that pause/resume presentation. BGII's party inventory, spell memorization, game-specific symbols, and game artwork do not map directly to this tool. The concept art therefore invents an original visual vocabulary while retaining the existing program's controls and documenting any suggested additions.

For production, create original scalable frames/icons and licensed or original fonts. Keep source screenshots in this research folder; do not import them into runtime resources.
