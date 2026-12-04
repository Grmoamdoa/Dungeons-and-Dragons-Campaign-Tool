# -*- mode: python ; coding: utf-8 -*-

from pathlib import Path
import os
import sys

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs


spec_dir = Path(SPECPATH).resolve()
project_root = spec_dir.parent.parent
app_name = "DND Campaign Presenter"

version_file = project_root / "VERSION"
default_version = (
    version_file.read_text(encoding="utf-8").strip().splitlines()[0].strip()
    if version_file.is_file()
    else "1.2.5"
)
app_version = (os.environ.get("APP_VERSION") or "").strip() or default_version

# Stage the effective release version so the frozen app always reports the
# exact version passed to the packaging script.
staged_version_dir = project_root / "build" / "generated_meta"
staged_version_dir.mkdir(parents=True, exist_ok=True)
staged_version_file = staged_version_dir / "VERSION"
staged_version_file.write_text(f"{app_version}\n", encoding="utf-8")

pygame_binaries = collect_dynamic_libs("pygame")
certifi_datas = collect_data_files("certifi")

analysis = Analysis(
    [str(project_root / "main.py")],
    pathex=[str(project_root)],
    binaries=pygame_binaries,
    datas=[
        (str(project_root / "resources"), "resources"),
        (str(staged_version_file), "."),
        *certifi_datas,
    ],
    hiddenimports=["PyQt6.sip"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "tkinter",
        "test",
        "tests",
        "unittest",
        "matplotlib",
    ],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(analysis.pure)

exe = EXE(
    pyz,
    analysis.scripts,
    [],
    exclude_binaries=True,
    name=app_name,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
)

coll = COLLECT(
    exe,
    analysis.binaries,
    analysis.datas,
    strip=False,
    upx=False,
    name=app_name,
)

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name=f"{app_name}.app",
        bundle_identifier="com.dndcampaigntool.presenter",
        info_plist={
            "CFBundleName": app_name,
            "CFBundleDisplayName": app_name,
            "CFBundleShortVersionString": app_version,
            "CFBundleVersion": app_version,
            "NSHighResolutionCapable": True,
        },
    )
