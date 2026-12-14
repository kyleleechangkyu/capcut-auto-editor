# -*- mode: python ; coding: utf-8 -*-
# Windows용 실행 파일(onedir) 빌드 설정.
#   pyinstaller windows/capcut_auto_editor.spec --noconfirm
# 빌드 전에 bin/ffmpeg.exe, bin/ffprobe.exe 를 저장소 루트의 bin/ 에 넣어 둡니다
# (GitHub Actions 의 windows-build.yml 이 자동으로 받아 둡니다).
from pathlib import Path
from PyInstaller.utils.hooks import collect_all, collect_submodules

ROOT = Path(SPECPATH).parent

datas = [
    (str(ROOT / "app" / "ui.html"), "app"),
    (str(ROOT / "agent" / "assets"), "agent/assets"),
]
binaries = []
if (ROOT / "bin").is_dir():
    for exe in ("ffmpeg.exe", "ffprobe.exe"):
        if (ROOT / "bin" / exe).is_file():
            binaries.append((str(ROOT / "bin" / exe), "bin"))
    for lic in (ROOT / "bin").glob("*.txt"):
        datas.append((str(lic), "bin"))

hiddenimports = collect_submodules("agent")
for pkg in ("faster_whisper", "ctranslate2", "pycapcut", "onnxruntime", "tokenizers",
            "av", "pymediainfo", "uiautomation", "huggingface_hub", "imageio"):
    try:
        d, b, h = collect_all(pkg)
    except Exception:
        continue
    datas += d
    binaries += b
    hiddenimports += h

a = Analysis(
    [str(ROOT / "app" / "server.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "matplotlib", "IPython", "pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="CapCutAutoEditor",
    console=True,  # 맥의 터미널 창처럼 진행 상황·주소를 보여주는 창. 닫으면 앱이 꺼집니다.
    icon=None,
)
coll = COLLECT(exe, a.binaries, a.datas, name="CapCutAutoEditor")
