"""앱이 쓰는 폴더와 외부 프로그램 위치를 한곳에서 정합니다.

- 소스로 실행할 때(맥의 .command, 개발): 저장소 폴더가 곧 앱 폴더이자 데이터 폴더.
- Windows exe(PyInstaller)로 실행할 때: 프로그램 파일(화면·자산·ffmpeg)은 exe에
  묶여 있고(sys._MEIPASS), 설정·작업 결과처럼 쓰는 파일은
  %LOCALAPPDATA%\\CapCut자동편집기 에 둡니다(exe 폴더는 쓰기 금지일 수 있음).
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path
from typing import Optional

FROZEN = bool(getattr(sys, "frozen", False))
IS_WIN = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"

# 읽기 전용 리소스(app/ui.html, agent/assets/…, bin/ffmpeg.exe)
if FROZEN:
    RESOURCE_ROOT = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
else:
    RESOURCE_ROOT = Path(__file__).resolve().parent.parent


def _data_root() -> Path:
    if not FROZEN:
        return RESOURCE_ROOT
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    p = Path(base) / "CapCut자동편집기"
    p.mkdir(parents=True, exist_ok=True)
    return p


# 쓰는 파일(settings.json, work/, media/, style_profile.json, KoreanAnalyzer-master/)
DATA_ROOT = _data_root()


def tool(name: str) -> Optional[str]:
    """ffmpeg / ffprobe 실행 파일 경로. exe에 같이 묶인 것을 먼저, 없으면 PATH에서."""
    exe = name + (".exe" if IS_WIN else "")
    for d in (RESOURCE_ROOT / "bin", Path(sys.executable).parent / "bin"):
        cand = d / exe
        if cand.is_file():
            return str(cand)
    return shutil.which(name)


def install_hint(name: str = "ffmpeg") -> str:
    if IS_WIN:
        return f"{name} 가 프로그램에 들어 있지 않습니다. 배포된 zip을 다시 풀어 주세요."
    return f"터미널에서  brew install {name}"
