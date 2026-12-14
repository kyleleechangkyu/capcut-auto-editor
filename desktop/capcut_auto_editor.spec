# -*- mode: python ; coding: utf-8 -*-
# 데스크탑 앱 빌드 설정 — 맥(.app)과 Windows(exe 폴더) 공용.
#   pip install -r desktop/requirements.txt
#   pyinstaller desktop/capcut_auto_editor.spec --noconfirm
# 빌드 전에 저장소 루트의 bin/ 에 ffmpeg, ffprobe(Windows는 .exe)를 넣어 둡니다
# (GitHub Actions 의 desktop-build.yml 이 자동으로 받아 둡니다).
import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_all, collect_submodules

ROOT = Path(SPECPATH).parent
IS_MAC = sys.platform == "darwin"
APP_NAME = "CapCut 자동편집기"
ICON = str(ROOT / "desktop" / "icon.png")  # PyInstaller 가 Pillow 로 .icns / .ico 로 바꿔 씀

datas = [
    (str(ROOT / "app" / "ui.html"), "app"),
    (str(ROOT / "agent" / "assets"), "agent/assets"),
]
binaries = []
bin_dir = ROOT / "bin"
if bin_dir.is_dir():
    for name in ("ffmpeg", "ffprobe", "ffmpeg.exe", "ffprobe.exe"):
        if (bin_dir / name).is_file():
            binaries.append((str(bin_dir / name), "bin"))
    for lic in bin_dir.glob("*.txt"):
        datas.append((str(lic), "bin"))

hiddenimports = collect_submodules("agent") + ["app.server"]
pkgs = ["faster_whisper", "ctranslate2", "pycapcut", "onnxruntime", "tokenizers",
        "av", "pymediainfo", "huggingface_hub", "imageio", "webview"]
pkgs += ["objc", "Foundation", "AppKit", "WebKit"] if IS_MAC else ["uiautomation", "clr_loader", "pythonnet"]
for pkg in pkgs:
    try:
        d, b, h = collect_all(pkg)
    except Exception:
        continue
    datas += d
    binaries += b
    hiddenimports += h

a = Analysis(
    [str(ROOT / "desktop" / "launcher.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "matplotlib", "IPython", "pytest", "PyQt5", "PyQt6", "PySide2", "PySide6", "gi"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="CapCutAutoEditor",
    console=False,  # 콘솔 창 없이 앱 창만. 로그는 데이터 폴더의 app.log
    argv_emulation=False,
    icon=ICON,
)
coll = COLLECT(exe, a.binaries, a.datas, name="CapCutAutoEditor")

if IS_MAC:
    app = BUNDLE(
        coll,
        name=f"{APP_NAME}.app",
        icon=ICON,
        bundle_identifier="io.github.kyleleechangkyu.capcut-auto-editor",
        info_plist={
            "CFBundleDisplayName": APP_NAME,
            "CFBundleName": APP_NAME,
            "CFBundleShortVersionString": "1.0.0",
            "LSMinimumSystemVersion": "12.0",
            "NSHighResolutionCapable": True,
            "NSDesktopFolderUsageDescription": "데스크탑에 있는 영상을 편집하려면 접근이 필요합니다.",
            "NSDocumentsFolderUsageDescription": "문서 폴더에 있는 영상을 편집하려면 접근이 필요합니다.",
            "NSDownloadsFolderUsageDescription": "다운로드 폴더에 있는 영상을 편집하려면 접근이 필요합니다.",
            "NSRemovableVolumesUsageDescription": "외장 디스크에 있는 영상을 편집하려면 접근이 필요합니다.",
        },
    )
