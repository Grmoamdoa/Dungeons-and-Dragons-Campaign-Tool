# Current UI capture set

These PNGs are screenshots of the existing PyQt6 widgets, captured offscreen on 2026-09-22 for UI research. They are evidence of the current implementation, not redesign mockups.

The harness is [capture_current_ui.py](../capture_current_ui.py). Run it from the project root with:

```sh
QT_QPA_PLATFORM=offscreen SDL_AUDIODRIVER=dummy .venv-packaging/bin/python docs/ui-redesign/capture_current_ui.py
```

The harness redirects user-scope `QSettings` to a temporary directory and never opens or saves a `.dcp` campaign package. It initializes pygame with the dummy SDL audio driver and uses `install_readable_popup_theme` as the application does. It copies the existing read-only `resources/all_fog_texture.png` into a temporary directory to provide three distinct token paths and a map placeholder; the encounter/map data and profile values are synthetic in-memory examples. No native file dialogs are invoked.

Screenshots show the widgets at the captured viewport. Tall panels such as DM Live Control Panel may contain additional controls below the visible area; the capture does not claim to show their full scrollable contents.

| File | Existing state captured |
| --- | --- |
| `01-main-window.png` | Main presentation window, empty project state |
| `02-main-window-menu-visible.png` | Standalone capture of the existing File menu opened from MainWindow |
| `03-encounter-setup.png` | Encounter Setup with synthetic Courtyard Ambush data, token paths, and fog-texture map placeholder |
| `04-dm-control-panel.png` | DM Live Control Panel with clip list, battle tokens, manual controls, and skip range |
| `05-initiative-manager.png` | Initiative Manager populated from a synthetic loaded encounter using the temporary fog-texture map placeholder |
| `06-profile-manager.png` | Token Profile Management with one synthetic profile |
| `07-token-profile-editor.png` | Profile editor for the existing read-only texture asset |
| `08-manual-controls.png` | Manual Controls with representative rule groups enabled |
| `09-hotkey-settings.png` | Hotkey Settings populated from MainWindow's registered hotkey entries and reserved shortcuts |
| `10-action-resolution.png` | Single Target Attack resolution for synthetic tokens |
| `11-token-notes.png` | Token Notes with synthetic encounter-only note text |
| `12-user-manual.png` | Existing in-app User Manual |
