# Release Checklist

Use this checklist for each public packaged release.

## 1. Prepare the Release

- Confirm the GitHub repository (`Grmoamdoa/Dungeons-and-Dragons-Campaign-Tool`) is public and up to date.
- Update the root `VERSION` file to the new release version (for example `1.3.3`) and commit.
- Review open issues that would block packaging or installation.
- Verify `README.md` installation steps still match the packaged release.

## 2. Build Clean Artifacts

### Option A: Automated Tag Release (Recommended)

```bash
git tag v<version>
git push origin main --tags
```

GitHub Actions (`.github/workflows/release.yml`) builds macOS `.dmg` + `.zip` and Windows `-Setup.exe`, generates `latest.json` + `SHA256SUMS.txt`, and publishes the GitHub Release automatically.

### Option B: Manual Local Build

- Build the macOS installers:
  - `./packaging/build_macos.sh <version>`
- Build the Windows installer:
  - `.\packaging\build_windows.ps1 -Version <version>`
- Confirm output file names:
  - `DND-Campaign-Presenter-<version>-macOS.dmg`
  - `DND-Campaign-Presenter-<version>-macOS.zip`
  - `DND-Campaign-Presenter-<version>-Windows-x64-Setup.exe`
- Generate `latest.json` and `SHA256SUMS.txt` with `packaging/generate_update_manifest.py`.
- Confirm the Windows release upload comes from `packaging\output`, not from `dist`.
- Do not upload the standalone `.exe` inside `dist\DND Campaign Presenter`; it depends on nearby PyInstaller files such as `_internal\python313.dll`.

## 3. Smoke Test

- Launch the installed app without using a terminal.
- Confirm the main window opens without import errors.
- Confirm audio startup errors degrade gracefully and do not crash the app.
- Import image, audio, and token assets.
- Save and reload a `.dcp` project.
- Open and close the main dialogs used during a normal session.
- Confirm the packaged app does not require the source repository to remain on disk.

## 4. Generate Checksums

### macOS / Linux

```bash
shasum -a 256 packaging/output/DND-Campaign-Presenter-<version>-macOS.dmg
```

### Windows PowerShell

```powershell
Get-FileHash .\packaging\output\DND-Campaign-Presenter-<version>-Windows-x64-Setup.exe -Algorithm SHA256
```

Record the SHA256 values in the release notes.

## 5. Publish

- If publishing manually, create a GitHub Release tagged `v<version>` and upload:
  - `DND-Campaign-Presenter-<version>-macOS.dmg`
  - `DND-Campaign-Presenter-<version>-macOS.zip`
  - `DND-Campaign-Presenter-<version>-Windows-x64-Setup.exe`
  - `latest.json`
  - `SHA256SUMS.txt`
- Add release notes that mention:
  - supported targets: macOS Apple Silicon and Windows x64
  - unsigned app warning expectations on macOS and Windows
  - SHA256 checksums
- Download each artifact from GitHub once and confirm the uploaded files match local checksums.
- Verify an installed older version sees the update via **Help → Check for Updates...**.

## 1.3.3 Release Status

- Peer-reviewed and verified across offscreen 1x/2x DPI unit suites and live macOS Cocoa QA.
- Enforces Qt 6.9.1+ runtime floor (`PyQt6-Qt6>=6.9.1,<7`) and verifies the bundled macOS `QtCore` version during packaging.
- Verify the published installers, update archive, and checksums, then confirm that v1.3.2 detects v1.3.3 on both platforms.
