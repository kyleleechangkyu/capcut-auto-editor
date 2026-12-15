# -*- mode: python ; coding: utf-8 -*-
# Windows 데스크탑 앱(exe 폴더) 빌드 설정. 맥은 desktop/mac.spec.
#   pip install -r desktop/requirements-windows.txt
#   pyinstaller desktop/windows.spec --noconfirm
#
# 맥과 다른 점
#  - 앱 창은 Windows 에 늘 있는 Edge 의 앱 창 모드로 띄웁니다 (desktop/launcher.py).
#    pywebview·pythonnet(.NET) 을 넣지 않으므로, 인터넷에서 받은 zip 의 DLL 차단 때문에
#    앱이 안 켜지던 문제가 없고 크기도 줄어듭니다.
#  - ffmpeg.exe·ffprobe.exe 를 넣지 않습니다. 영상 정보 읽기·소리 꺼내기·무음 찾기는
#    음성 인식 엔진에 이미 딸려 오는 PyAV 로 합니다 (agent/audio.py). 그만큼 작아집니다.
from pathlib import Path
from PyInstaller.utils.hooks import collect_all, collect_submodules

ROOT = Path(SPECPATH).parent
ICON = str(ROOT / "desktop" / "icon.png")  # PyInstaller 가 Pillow 로 .ico 로 바꿔 씀

datas = [
    (str(ROOT / "app" / "ui.html"), "app"),
    (str(ROOT / "agent" / "assets"), "agent/assets"),
]
binaries = []  # ffmpeg 실행 파일은 넣지 않음: 음성 인식 엔진에 딸린 PyAV 가 대신 처리 (agent/audio.py)

hiddenimports = collect_submodules("agent") + ["app.server"]
for pkg in ["faster_whisper", "ctranslate2", "pycapcut", "onnxruntime", "tokenizers",
            "av", "pymediainfo", "huggingface_hub", "imageio", "uiautomation"]:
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
    excludes=["webview", "pythonnet", "clr", "clr_loader", "tkinter", "matplotlib", "IPython",
              "pytest", "PyQt5", "PyQt6", "PySide2", "PySide6", "gi",
              "onnxruntime.transformers", "onnxruntime.quantization", "onnxruntime.tools"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="CapCutAutoEditor",
    console=False,  # 콘솔 창 없이. 로그는 %LOCALAPPDATA%\CapCut자동편집기\app.log
    icon=ICON,
)
coll = COLLECT(exe, a.binaries, a.datas, name="CapCutAutoEditor")
