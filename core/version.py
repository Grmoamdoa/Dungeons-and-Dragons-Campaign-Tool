"""Single source of truth for application version and release metadata."""

from __future__ import annotations

from pathlib import Path
import sys

APP_NAME = "D&D Campaign Presenter"
APP_BUNDLE_NAME = "DND Campaign Presenter"
DEFAULT_APP_VERSION = "1.2.5"

GITHUB_OWNER = "Grmoamdoa"
GITHUB_REPO = "Dungeons-and-Dragons-Campaign-Tool"
GITHUB_REPO_URL = f"https://github.com/{GITHUB_OWNER}/{GITHUB_REPO}"
GITHUB_RELEASES_URL = f"{GITHUB_REPO_URL}/releases"
UPDATE_MANIFEST_URL = f"{GITHUB_RELEASES_URL}/latest/download/latest.json"
GITHUB_LATEST_RELEASE_API_URL = (
    f"https://api.github.com/repos/{GITHUB_OWNER}/{GITHUB_REPO}/releases/latest"
)


def _candidate_version_files() -> list[Path]:
    candidates: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "VERSION")
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        candidates.append(exe_dir / "VERSION")
        candidates.append(exe_dir / "_internal" / "VERSION")
    candidates.append(Path(__file__).resolve().parent.parent / "VERSION")
    return candidates


def read_app_version() -> str:
    """Read the version string bundled with the app or from the repository root."""
    for path in _candidate_version_files():
        try:
            text = path.read_text(encoding="utf-8").strip()
        except OSError:
            continue
        if text:
            return text.splitlines()[0].strip()
    return DEFAULT_APP_VERSION


APP_VERSION = read_app_version()
