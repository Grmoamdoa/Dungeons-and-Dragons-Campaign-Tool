<div align="center">

# D&D Campaign Presenter

**An offline, dual-screen tabletop presentation and tactical encounter runner for in-person D&D sessions.**

Sequence scene artwork, ambient music, and battle encounters on a single timeline—then project a spoiler-free Player View to a TV or second monitor while running combat, fog of war, and live overrides from your DM screen.

[Download v1.3.4](https://github.com/Grmoamdoa/Dungeons-and-Dragons-Campaign-Tool/releases/latest) · [How It Works](#play-by-play-how-a-session-runs) · [What's New in v1.3](#whats-new-in-v13) · [Install](#install-packaged-app) · [Run From Source](#run-from-source)

<br>

![Campaign Workbench](docs/screenshots/01-campaign-workbench.png)

</div>

---

## Why D&D Campaign Presenter?

Most virtual tabletops are built for remote browsers, subscriptions, and server accounts. **D&D Campaign Presenter** is built for **in-person tables** with a laptop and a TV, projector, or table display:

- **Cinematic pacing meets tactical combat** — Choreograph scene art and soundtracks on a multitrack timeline, drop encounter markers where fights break out, and return smoothly to storytelling when combat ends.
- **Strict DM / Player isolation** — Your players see only the scene, map, visible tokens, fog, terrain, and turn indicator. DM grids, coordinates, hidden tokens, battle logs, and controls never leak onto the Player View.
- **100% local & portable** — No accounts, no servers, no internet required at the table. Everything (maps, tokens, audio, profiles, and in-progress combat state) saves into a single portable `.dcp` campaign file.
- **Rules when you want them, freedom when you don't** — Track initiative, footprints, difficult terrain, concentration, reactions, and opportunity attacks—or flip the **Full Manual** lever to override any or all rules on the fly.

---

## What's New in v1.3

v1.3 is a ground-up visual and ergonomic redesign across every primary workspace and dialog:

| Area | Highlights |
| :--- | :--- |
| **Tabletop Folio Theme** | Custom stitched green leather shells, forest felt trays, oiled walnut frames, pressed parchment ledgers, worn brass/enamel controls, and bundled fantasy serif typography (`IM FELL English SC`, `Spectral`, and `Wyrmcrest`). |
| **Workbench & Audio Waveforms** | Panoramic scene artwork inside timeline clips, **real cached audio waveforms**, ruler zoom, and Asset Bin **search, sort, session favorites, and per-tab layout modes** (`Large Cards`, `Gallery`, `Compact List`). |
| **Tactile Hardware Controls** | Rotary **Battle Music volume dial** (circular drag, scroll, click-to-mute), animated **Full Manual lever** with lamp indicators, faceted **ruby d20 ability modifier dice**, and custom scrollbars. |
| **Docked Live Battle** | Dedicated **Live Battle** workspace with a DM-only map toolbar, split parchment **Initiative Order & Battle Log** sidebar (`Expand` / `Restore` / `Latest`), floating token action palette, and live **Player View** mirror. |
| **Two-Column DM Session Controls** | Live non-destructive timeline overrides, per-clip **Revert Clip**, visual **Draw Skip** ranges, **Movement Count Rule**, **Fog & Terrain**, and the **Encounter Tokens** ledger in one cohesive control folio. |
| **Open-Book Token Profiles** | Two-page deckled-parchment compendium with a felt **Profile Index**, 2-column **Combat Stats**, live footprint/fit preview, and an immediate **Persistent Current HP** bar & reset. |
| **Accessibility & Safety** | Persisted **View → Reduced Decoration** mode for simpler flat surfaces without textures/animations, plus safe campaign loading that validates files before replacing an open session. |

---

## Play-by-Play: How a Session Runs

### 1. Build Your Campaign in the Workbench

Import your scene images, soundtracks, and character/monster tokens into the **Asset Bin**. Filter by name, sort by date/name/size, star favorites (`F`), and switch between **Gallery**, **Large Cards**, and **Compact List** per category (`View → Asset Bin Layout`).

Drag scenes onto the **Image** track, drag music or ambience onto the **Audio** track (with real waveforms drawn right inside the clip), and click **Insert Encounter...** to drop a **Battle** marker wherever combat should begin. Select any clip to fine-tune its start time and duration in the **Clip Inspector**, or preview scenes in the walnut **Scene Preview** frame.

![Campaign Workbench](docs/screenshots/01-campaign-workbench.png)

---

### 2. Prepare Tactical Maps in Encounter Setup

Double-click any Battle marker on the timeline to open **Encounter Setup**. Choose a battle map, align the square grid (`Size`, `Offset X`, `Offset Y`), and add multiple linked **Stages** for multi-floor dungeons or phase transitions.

Drag tokens directly from **Available Tokens** onto the grid (multi-square and rectangular footprints are enforced automatically), paint **Fog of War** (`Hide Token` or `Hide All`) and **Difficult Terrain**, and pick **Battle Music** with the rotary volume dial and loop toggle.

![Encounter Setup](docs/screenshots/02-encounter-setup.png)

---

### 3. Project to Players & Run Live Battle

Click **Start Presentation** to open the fullscreen, output-only **Player View** on your second monitor (or primary screen for single-monitor prep). Press **Play** to run through your scenes and music. When the playhead hits an Encounter marker, the app automatically switches into **Live Battle**.

On the DM screen, you get:
- **Top HUD** — Switch stages, track the active round/combatant, and advance turns (`N`), end combat, or exit back to the timeline (`Esc`).
- **DM-Only Map Toolbar** — Toggle grid lines and coordinates, fit the view, and paint or clear fog and difficult terrain live.
- **Docked Initiative Order & Battle Log** — Track HP bars, conditions, and turn order on top, with a formatted, timestamped Battle Log below. Drag the brass divider to resize or click **Expand** / **Restore**.
- **Full Manual & Player View Mirror** — Flip the **Full Manual** lever (or toggle individual rule groups) at any time, and watch an exact live miniature of what players see while controlling `Follow Stage`, `Follow Camera`, `Follow Zoom`, and `Preserve Aspect`.
- **Quick Token Actions & Combat Flows** — Click a token for quick visibility, reserve, stage transfer, or profile actions, or right-click for **Single Target Attack**, **AOE Attack** (with footprint-aware target selection), **Move Token**, **Conditions** (including `Invisible`), **Concentration**, **Death Saves**, and encounter **Notes**.

![Live Battle Workspace](docs/screenshots/03-live-battle.png)

---

### 4. Improvise Live with DM Session Controls

Players never follow the script—open **DM Session Controls** (`DM Panel` or `View → Open DM Control Panel`) to adapt on the fly without corrupting your saved campaign:

- **Non-destructive timeline overrides** — Drag clips in **Select / Move** mode, nudge timing (`−1 s` / `+1 s`, `← Before Prev`, `After Next →`), hide clips, adjust audio/battle music volume, or **Revert Clip** back to its authored values.
- **Session-only skip ranges** — Switch to **Draw Skip** to drag across sections you want to bypass tonight, or click **Skip 5 s** from the playhead.
- **Live combat utilities** — Flip **Full Manual**, paint **Fog & Terrain**, switch the **Movement Count Rule** (`5e Simple Diagonals`, `Orthogonal`, `DMG Alternating`), and batch-manage **Encounter Tokens** or open **Manage Initiative...** (with team buckets and mid-combat token generation).
- **Safe session wrap-up** — When you end the presentation session, choose whether to **Apply Clip Changes to Campaign** or **Discard Overrides** cleanly.

![DM Session Controls](docs/screenshots/04-dm-session-controls.png)

---

### 5. Track Reusable Stats in Token Profiles

Open **Edit → Manage Token Profiles** (or click **Edit Profile...** from Encounter Setup, Live Battle, or DM Session Controls) to browse your **Token Profiles** compendium.

Each token asset stores reusable base stats (`Max HP`, `Armor Class`, `Speed`, `Initiative Bonus`, `DEX Tie-break`, `Hit Dice`, and faceted ruby d20 **Ability Modifiers**), custom **Token Appearance** (`Width × Height` footprints up to `10 × 10` squares and `Stretch` / `Contain` visual fit with live preview), and **Persistent Current HP** / death saves that carry across encounters—with an immediate **Reset Current HP to Max** button when your party takes a long rest.

![Token Profiles Compendium](docs/screenshots/05-token-profiles.png)

---

## Core Capabilities at a Glance

| Category | Features |
| :--- | :--- |
| **Timeline & Audio** | Multitrack Image, Audio, and Battle timeline · Panoramic image thumbnails · Cached `.wav`/`.mp3`/`.ogg`/`.flac` audio waveforms · Drag-to-move, right-edge resize, ruler zoom, Next Scene stepping · Non-destructive session overrides & skip ranges |
| **Tactical Combat** | Multi-stage battle maps · Square & rectangular token footprints + rotation · Fog of War (`Hide Token` / `Hide All`) & Difficult Terrain (+5 ft cost) · Initiative Manager with 0–8 team buckets & live token generator · Single-target & AOE action resolution · Conditions (`Invisible` auto-hides from players), concentration saves & durations, reactions, opportunity attacks, death saves · **Full Manual** master lever & 5 per-rule overrides |
| **Portability & UX** | Self-contained `.dcp` campaign archives (assets, timeline, profiles, and in-progress combat state) · Dual-monitor Player View isolation · Computer-wide custom hotkeys (`Edit → Hotkey Settings...`) · Built-in **User Manual** & **Feedback Notes** report builder · **View → Reduced Decoration** mode · In-app self-updater with SHA-256 verification |

---

## Install Packaged App

Packaged installers are the recommended way to run **D&D Campaign Presenter**.

Download the latest installer from [GitHub Releases](https://github.com/Grmoamdoa/Dungeons-and-Dragons-Campaign-Tool/releases/latest):
- **macOS Apple Silicon (arm64):** `DND-Campaign-Presenter-1.3.4-macOS.dmg`
- **Windows x64** *(also compatible with Windows Arm64)*: `DND-Campaign-Presenter-1.3.4-Windows-x64-Setup.exe`

> **Unsigned build note:** Releases are currently unsigned, so macOS Gatekeeper and Windows SmartScreen may show a warning on first launch. This is expected until code signing/notarization is added.

### macOS

1. Open the downloaded `.dmg`.
2. Drag `D&D Campaign Presenter.app` into `Applications`.
3. Open the app from `Applications`.
4. If Gatekeeper blocks first launch, open it via Finder (right-click → **Open**) and confirm in the system prompt.

### Windows

1. Run `DND-Campaign-Presenter-1.3.4-Windows-x64-Setup.exe`.
2. Complete the installer steps.
3. Launch the app from the Start Menu or desktop shortcut.
4. If SmartScreen warns on first launch, choose **More info → Run anyway** if you trust the download source.

### In-App Updates

Packaged builds automatically check GitHub Releases for newer versions on startup (at most once every 24 hours) and can be checked anytime from **Help → Check for Updates...**.

- Clicking **Download & Install** downloads the new release package, verifies its SHA-256 checksum, replaces the installed app, and restarts automatically.
- User `.dcp` campaign files and saved preferences live outside the app installation and are preserved across updates.

---

## Run From Source

Only needed for development or if you prefer not to use the packaged installers.

Working on the interface? Start with the [UI design and implementation guide](CONTRIBUTING.md) for screen references, reusable controls, a runnable example and visual checks.

### Prerequisites

- **Python `3.13.x`** (recommended, installs `pygame`) or **Python `3.14.x`** (installs `pygame-ce` automatically via `requirements.txt`).
- On Windows, check **Add python.exe to PATH** during installation.

### Quick Start

#### macOS / Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
python main.py
```

#### Windows PowerShell

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
python main.py
```

*(If PowerShell blocks script activation, run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` once in the same window.)*

#### Windows Command Prompt (CMD)

```bat
py -m venv .venv
.venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt
python main.py
```

<details>
<summary><strong>Re-opening later, running tests, and troubleshooting</strong></summary>

### Next Time You Run From Source

- **macOS / Linux:** `source .venv/bin/activate && python main.py`
- **Windows PowerShell:** `.venv\Scripts\Activate.ps1; python main.py`
- **Windows CMD:** `.venv\Scripts\activate.bat && python main.py`

### Running the Automated Test Suite

```bash
QT_QPA_PLATFORM=offscreen python3 -m unittest discover -s tests -v
```

### Common Setup Issues

- **`python` / `py` not found:** Close and reopen your terminal after installing Python; on Windows, re-run the Python installer and enable **Add python.exe to PATH**.
- **`No module named PyQt6` or `pygame`:** Make sure the virtual environment is active (`(.venv)` in your prompt) and rerun `pip install -r requirements.txt`.
- **Audio device warning:** The app continues safely in no-audio mode if no audio output device is available.

</details>

---

## Known-Good Baseline & Packaging

- **Python:** `3.13.2` / `3.14.x` · **PyQt6:** `6.9.0` · **pygame:** `2.6.1` (`3.13.x`) / **pygame-ce:** `2.5+` (`3.14.x`)
- Packaged releases are frozen from `main.py` with `PyInstaller` (`.app`/`.dmg` on macOS Apple Silicon, Inno Setup `.exe` on Windows x64). See [packaging/BUILDING.md](packaging/BUILDING.md) and [packaging/RELEASE_CHECKLIST.md](packaging/RELEASE_CHECKLIST.md) for maintainer instructions.
