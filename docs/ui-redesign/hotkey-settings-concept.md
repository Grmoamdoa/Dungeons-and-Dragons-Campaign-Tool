# Guildhall Hotkey Settings — concept 14

[Open the current revision, v3](concepts/14-hotkey-settings-guildhall-v3.png) · [Initial concept](concepts/14-hotkey-settings-guildhall.png) · [Current dialog capture](current-ui/09-hotkey-settings.png)

The user requested a focused Hotkey Settings concept as the next Guildhall Folio screen. This image studies the existing modal dialog alone, with walnut and iron structure, a woven green header, a clean parchment table, an inset shortcut recorder, and raised actions. It was generated with built-in imagegen using the current dialog and concepts 10 and 12 as references, then revised in two targeted edits. No application UI or behavior changed.

## Ornament revisions

The original concept used leaf sprays. The user clarified that leaves should not become a recurring visual scheme across the whole toolkit. [V2](concepts/14-hotkey-settings-guildhall-v2.png) removed them in favor of simple geometry, but that treatment felt too generic for D&D. The current [v3](concepts/14-hotkey-settings-guildhall-v3.png) keeps the non-botanical direction and uses a modest engraved D20 crest in the header plus sparse dungeon-map/compass marks at the parchment margins. These are decorative, not a dice-rolling feature, navigation control, or universal motif for every screen. The table and controls remain the focus.

[Initial prompt](concepts/hotkey-settings-guildhall-prompt.txt) · [No-leaves edit prompt](concepts/hotkey-settings-no-leaves-prompt.txt) · [D&D ornament edit prompt](concepts/hotkey-settings-dnd-ornament-prompt.txt)

## Functional mapping

- Keep the four columns **Menu**, **Command**, **Built-in**, and **Hotkey** in a scrollable, single-row-select, read-only table. The visible rows are examples; the actual dialog contains the complete registered command list.
- Selecting a row loads that action's optional custom shortcut into the recorder. Capturing or clearing a shortcut changes pending dialog state and the table display. The standard built-in shortcut remains available.
- **Clear Selected** clears only the selected custom shortcut. **Save Hotkeys** in the concept represents the current **OK** action: validate reserved and duplicate shortcuts, then accept and persist on success. **Cancel** discards ordinary pending changes. A conflict shows a warning and leaves the dialog open.
- The concept's focus outline marks the recorder as ready for key input. Retain keyboard navigation and a clear selection/focus distinction.

## Visual details to review

The pictured shortcut symbols and sample custom assignments are illustrative; the running platform's `QKeySequence` determines displayed standard shortcuts and formatting. The recorder's keycap treatment should not obscure a multi-key sequence. The small instruction line, close button, and **Save Hotkeys** wording are presentation proposals, not behavior changes. Design a conflict state and test long command names, scrolling, reduced sizes, and high DPI before implementation.

Next: review v3 with the user, then refine the specific visual details they choose. Implementation remains deferred.
