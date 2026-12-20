# Building UI for D&D Campaign Presenter

This guide describes the shipped PyQt6 interface as of v1.3.4. Start here when adding a feature or reviewing a screen. All examples and references work from a checkout. The [session walkthrough](README.md#play-by-play-how-a-session-runs) explains the workflow. The native widgets define current behavior.

## Before writing code

1. **Who sees this?** DM tools belong in an editor or DM window. [Player View](ui/player_view_window.py) is a separate output. Keep its `_audience_view` boundary intact. Never install the DM stylesheet, fonts or controls globally. Check what a player can see with hidden tokens, fog and private notes.
2. **What changes, and when?** Distinguish campaign data, shared profile values, encounter state, temporary session overrides and local preferences. State the scope near the action if it could surprise someone. Keep immediate effects visible even in read-only forms. Cancel should leave staged edits untouched in the model.
3. **Where would a DM look for it?** Put a frequent operation by the thing it affects. Keep rare configuration in an owned dialog or menu. Start with the nearest example below. Run `python3 tests/theme_showcase.py` to try controls before building a new one.

| Reference screen | Implementation to open | Pattern to borrow |
| --- | --- | --- |
| [Workbench](docs/screenshots/01-campaign-workbench.png) | [MainWindow](ui/main_window.py), [Asset Bin](ui/asset_bin.py), [timeline](ui/timeline_editor.py) | Separate browsing, playback and selected-clip edits. The scene at the playhead can differ from the selection. |
| [Encounter Setup](docs/screenshots/02-encounter-setup.png) | [EncounterSetupDialog](ui/encounter_setup_dialog.py) | Let the map grow. Keep equipment trays and settings grouped by task. |
| [Live Battle](docs/screenshots/03-live-battle.png) | [LiveBattleWorkspace](ui/dm_control_panel.py), [battle map](ui/battle_map_widget.py) | Keep the active turn distinct from selection. Preserve the map area and the player mirror. |
| [DM Session Controls](docs/screenshots/04-dm-session-controls.png) | [DMControlPanelDialog](ui/dm_control_panel.py) | Group live controls around the selected clip. Make applying edits to the campaign explicit. |
| [Token Profiles](docs/screenshots/05-token-profiles.png) | [binder](ui/profile_manager_dialog.py), [editor](ui/token_profile_editor_dialog.py) | Share one editor between standalone and embedded views. Show shared scope and immediate HP changes. |

## Compose the screen

The interface should feel like a tabletop kit. Change materials when the task changes. Within one task, try spacing, a heading or a thin rule first. Keep the strongest texture and wear at edges, leaving a quiet area under text. Let user artwork be the focal point.

| Purpose | Starting component from [widgets.py](ui/theme/widgets.py) |
| --- | --- |
| Workspace identity | `LeatherFrame(green=True)` for a major banner. Use the brown default for secondary dialog shells. Reserve the [campaign lettering](ui/theme/campaign_title.py) and dice for prominent titles. |
| Artwork, map, instrument surround | `WalnutFrame(oiled=True)`. Use one continuous bezel with even clearance around controls. Keep stitching and corner hardware clear. |
| Browsing or choosing pieces | `ForestBaizeTray(lined=True)` for a recessed green tray. Allow room for transparent, tall and wide custom art. |
| Reading, editing, logs | `ParchmentCard` for a titled form, `LedgerSheet` for a plain sheet, `ParchmentNoteEdit` for writing. Reserve `OpenBookSpread` for paired pages. |
| Precision tools | Keep tracks dark and subdued. Reuse the timeline colors, waveform and playhead from [tokens.py](ui/theme/tokens.py) and [timeline_editor.py](ui/timeline_editor.py). Keep gem highlights on controls. |
| Structural details | Use brass for edges, dividers and fittings. A pen-and-ink illustration can fill spare paper below actions. Remove decoration first when space is tight. |

Use `ui_font()` for body text, `ui_font(tabular=True)` for changing numbers, `heading_font()` for hierarchy and `display_font()` for short display headings. Use the shared font loaders so bundled faces work in frozen builds. Keep filenames and user text plain, elide long labels with a full tooltip and test accented names. Start with `PANEL_PADDING` and `CONTROL_GAP` from the tokens module. Give flexible space to the content. Put fields and Browse buttons in separate layout cells so they cannot paint over each other.

### Choose controls by consequence

- Use `EnamelButton` with `variant="primary"` (emerald) for the main commitment, `"secondary"` (bronze) for ordinary actions and Cancel, `"accent"` (gold) for emphasis such as Next Turn, and `"destructive"` (ruby) for destructive or ending actions. Pair color with an explicit verb. Give destructive confirmations a safe default.
- Use `BrassCheckBox` for independent options, `SegmentedToggleGroup` for a few exclusive modes and `BrassToggleSwitch` for compact switches. Reserve `ManualLever` for prominent Full Manual controls. Use a standard spin box for counts and `D20ModifierSpinBox` for ability modifiers.
- Use [VolumeDial](ui/theme/volume_dial.py) where its 100 × 100 footprint fits. Reuse its help for circular drag, wheel and click-to-mute. Follow the encounter help button for hidden gestures. Leave consequences and errors visible without hovering.
- For a simple prompt use `build_themed_message_box` or `build_themed_input_dialog` (integer). Parent menus and dialogs to their owner. Use Qt actions, button roles, focus traversal and accessible names so keyboard users can reach the same operations.

## A small working example

The [theme API](ui/theme/__init__.py) is opt-in. Create the application first. Apply the theme once the DM root has its children, before showing it. Choose `"dark"` for dark roots, `"light"` for light roots and `"mixed"` for light sections inside a dark root. Mixed mode uses the child container's `surface="light"` property, supplied by the parchment components.

Run this snippet from the repository root with the [development dependencies](README.md#run-from-source). It edits a temporary encounter note. In the app, reuse the existing application and pass the owning window as parent. See [TokenNotesDialog](ui/token_notes_dialog.py) for the production version and [window geometry](ui/window_geometry.py) for remembered dialog sizes.

```python
from PyQt6.QtWidgets import QApplication, QDialog, QDialogButtonBox, QVBoxLayout
from ui.theme import (EnamelButton, LeatherFrame, ParchmentCard,
                      ParchmentNoteEdit, ScopeBadge, apply_v13_theme)
from ui.theme.tokens import CONTROL_GAP, PANEL_PADDING


def edit_note(text, parent=None):
    dialog = QDialog(parent)
    dialog.setWindowTitle("Encounter Note")
    outer = QVBoxLayout(dialog)
    outer.setContentsMargins(0, 0, 0, 0)
    shell = LeatherFrame(dialog)
    outer.addWidget(shell)
    layout = QVBoxLayout(shell)
    layout.setContentsMargins(*([PANEL_PADDING] * 4))
    layout.setSpacing(CONTROL_GAP)
    scope = ScopeBadge("This Encounter Only", kind="encounter")
    card = ParchmentCard("Note", shell, header_widget=scope, ruled=True)
    layout.addWidget(card, 1)
    editor = ParchmentNoteEdit()
    editor.setAccessibleName("Encounter note")
    editor.setPlainText(text)
    card.content_layout.addWidget(editor)

    buttons = QDialogButtonBox(shell)
    save = EnamelButton("Save Note", variant="primary", icon_name="save")
    buttons.addButton(save, QDialogButtonBox.ButtonRole.AcceptRole)
    buttons.addButton(EnamelButton("Cancel"), QDialogButtonBox.ButtonRole.RejectRole)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    apply_v13_theme(dialog, "mixed")
    dialog.resize(480, 340)
    if dialog.exec() == QDialog.DialogCode.Accepted:
        return editor.toPlainText()
    return text


if __name__ == "__main__":
    app = QApplication([])
    print(edit_note("The sentry recognizes the party."))
```

## When an existing widget falls short

For example, a new encounter counter can start as a labeled `QSpinBox` in an existing card. Set its range, units and accessible name. If several screens need identical behavior, extract a shared control. If it needs a custom face, retain the spin box's editing, focus and range semantics and paint only what changes.

1. **Find the right layer.** Put reusable colors, spacing and type in [tokens.py](ui/theme/tokens.py), stock Qt selectors and glyph handling in [stylesheet.py](ui/theme/stylesheet.py), shared composition in [widgets.py](ui/theme/widgets.py) or a dedicated theme module. Keep domain rules and persistence with the owning feature. Export common components through [ui.theme](ui/theme/__init__.py).
2. **Preserve native input.** A fully painted stock control that supplies its own glyphs can set `self.setProperty("_custom_painted_control", True)` before theming, as the D20 spin box does. This skips automatic glyph handling. For scrollbars, keep painting and hit testing aligned through [scrollbar.py](ui/theme/scrollbar.py) and `ThemeGlyphStyle`. Check hover, keyboard focus, pressed, checked, disabled and cancelled interactions.
3. **Make art reproducible.** Prefer existing [icons](ui/theme/icons.py), authored SVG or deterministic Qt painting. For a new baked texture or pose sheet, include its generator, seed where applicable, tool version and regeneration command. Keep runtime assets in [resources/theme](resources/theme), loaded via `resource_dir()` or `workbench_surface()`. The [PyInstaller spec](packaging/pyinstaller/dnd_campaign_presenter.spec) bundles resources. Keep dynamic labels live. Ship no generative-image output or private sample artwork.
4. **Support different displays.** Follow [textures.py](ui/theme/textures.py). Lay out in logical pixels, render at `devicePixelRatioF()`, set the image DPR and repaint on DPR changes. Bound caches, key by inputs that affect pixels and clear them on application teardown. Avoid decoding media or doing expensive work on every repaint.
5. **Provide a simpler rendering.** Check `reduced_decoration(self)` during painting. Keep geometry, state, focus and hit areas usable when textures or motion are reduced or an asset fails to load. Aim for 4.5:1 text and 3:1 focus/indicator contrast against the rendered background. Use `AMBER_LABEL_FILL` under override text. The darkest pressed amber falls short for text.

## Verify the change

Run from the repository root. The gallery captures components. Also inspect the affected screen in the application.

```sh
(
set -e
export QT_QPA_PLATFORM=offscreen SDL_AUDIODRIVER=dummy
for scale in 1 2; do
    export QT_SCALE_FACTOR="$scale"
    python3 tests/theme_showcase.py --capture "build/ui-review/${scale}x"
    python3 -m unittest discover -s tests -p 'test_theme.py'
    python3 -m unittest discover -s tests -p 'test_player_view_isolation.py'
done
)
```

- Add a regression test beside the closest [screen tests](tests). Use synthetic content and temporary settings. Run the [full suite](README.md#running-the-automated-test-suite) for shared changes.
- Check the smallest supported window and a large one, long text, empty and populated states, keyboard-only operation, and **View → Reduced Decoration** while the screen is open. Check popups on both dark and light surfaces.
- If presentation behavior changes, inspect both outputs and exercise monitor switching on real hardware. Offscreen tests cannot verify monitor placement.
- When introducing a pattern, update this guide with the reason, source example and test. Add a gallery example for reusable widgets. Report which screens, scales and states were checked and what still needs hardware verification.
