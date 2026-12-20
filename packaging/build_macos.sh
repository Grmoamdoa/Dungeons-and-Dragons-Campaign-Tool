#!/usr/bin/env bash

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
DEFAULT_VERSION="$(tr -d '\r\n' < "${PROJECT_ROOT}/VERSION" 2>/dev/null || echo "1.3.3")"
VERSION="${1:-${DEFAULT_VERSION}}"
APP_NAME="DND Campaign Presenter"
APP_BUNDLE_NAME="${APP_NAME}.app"
OUTPUT_ROOT="${PROJECT_ROOT}/packaging/output"
STAGING_DIR="${OUTPUT_ROOT}/macos-dmg"
DMG_NAME="DND-Campaign-Presenter-${VERSION}-macOS.dmg"
DMG_PATH="${OUTPUT_ROOT}/${DMG_NAME}"
ZIP_NAME="DND-Campaign-Presenter-${VERSION}-macOS.zip"
ZIP_PATH="${OUTPUT_ROOT}/${ZIP_NAME}"
VENV_DIR="${PROJECT_ROOT}/.venv-packaging"

if [[ "$(uname -s)" != "Darwin" ]]; then
    echo "This script must be run on macOS." >&2
    exit 1
fi

if ! command -v python3 >/dev/null 2>&1; then
    echo "python3 is required to build the macOS package." >&2
    exit 1
fi

echo "Preparing packaging virtual environment..."
python3 -m venv "${VENV_DIR}"
source "${VENV_DIR}/bin/activate"

python -m pip install --upgrade pip
python -m pip install -r "${PROJECT_ROOT}/requirements.txt" -r "${PROJECT_ROOT}/packaging/requirements-build.txt"

python - <<'PY'
from PyQt6.QtCore import PYQT_VERSION_STR, qVersion

qt_ver = qVersion()
parsed = tuple(int(part) for part in qt_ver.split(".")[:3])
print(f"Packaging with PyQt6 {PYQT_VERSION_STR} / Qt {qt_ver}")
if parsed < (6, 9, 1):
    raise SystemExit(f"Refusing to package with Qt {qt_ver}; Qt >= 6.9.1 is required on macOS.")
PY

echo "Cleaning previous packaging outputs..."
rm -rf "${PROJECT_ROOT}/build" "${PROJECT_ROOT}/dist" "${STAGING_DIR}" "${DMG_PATH}" "${ZIP_PATH}"
mkdir -p "${OUTPUT_ROOT}"

echo "Building frozen macOS app with PyInstaller..."
export APP_VERSION="${VERSION}"
python -m PyInstaller --clean --noconfirm "${PROJECT_ROOT}/packaging/pyinstaller/dnd_campaign_presenter.spec"

APP_BUNDLE_PATH="${PROJECT_ROOT}/dist/${APP_BUNDLE_NAME}"
if [[ ! -d "${APP_BUNDLE_PATH}" ]]; then
    echo "Expected app bundle not found: ${APP_BUNDLE_PATH}" >&2
    exit 1
fi

python - "${APP_BUNDLE_PATH}" <<'PY'
import re
import subprocess
import sys
from pathlib import Path

bundle = Path(sys.argv[1])
qtcores = [p for p in bundle.rglob("QtCore") if p.is_file() and not p.is_symlink()]
if not qtcores:
    raise SystemExit(f"Could not locate bundled QtCore Mach-O binary under {bundle}")

for qtcore in qtcores:
    out = subprocess.check_output(["otool", "-L", str(qtcore)], text=True)
    match = re.search(r"QtCore[^\n]*current version\s+(\d+\.\d+\.\d+)", out)
    if not match:
        raise SystemExit(f"Could not read QtCore current version from {qtcore}:\n{out}")
    ver = match.group(1)
    parsed = tuple(int(part) for part in ver.split("."))
    print(f"Verified frozen macOS QtCore ({qtcore.relative_to(bundle)}): {ver}")
    if parsed < (6, 9, 1):
        raise SystemExit(f"Frozen macOS bundle contains Qt {ver}; Qt >= 6.9.1 is required.")
PY

echo "Creating DMG staging directory..."
mkdir -p "${STAGING_DIR}"
cp -R "${APP_BUNDLE_PATH}" "${STAGING_DIR}/${APP_BUNDLE_NAME}"
ln -s /Applications "${STAGING_DIR}/Applications"

echo "Creating DMG artifact..."
hdiutil create \
    -volname "${APP_NAME}" \
    -srcfolder "${STAGING_DIR}" \
    -ov \
    -format UDZO \
    "${DMG_PATH}"

rm -rf "${STAGING_DIR}"

echo "Creating macOS self-update ZIP artifact..."
ditto -c -k --sequesterRsrc --keepParent "${APP_BUNDLE_PATH}" "${ZIP_PATH}"

echo "macOS packages created:"
echo "  ${DMG_PATH}"
echo "  ${ZIP_PATH}"
shasum -a 256 "${DMG_PATH}" "${ZIP_PATH}"
