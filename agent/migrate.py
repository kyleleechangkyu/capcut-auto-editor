"""데스크탑 앱(맥 .app)이 처음 켜질 때, 예전 .command 방식 폴더의 설정을 이어받습니다.

- settings.json(화면에서 고른 값), style_profile.json(레퍼런스 패턴 학습 결과)을 복사
- 형태소 분석기(KoreanAnalyzer-master, 190MB)는 복사하지 않고 그 폴더 경로만 적어 두고 씀
  (paths.legacy_root(), korean_break._jar_path())
한 번 시도하면 표시(.migrated)를 남겨 다시 찾지 않습니다. 실패해도 앱은 그냥 새로 시작합니다.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import List, Optional

from .paths import DATA_ROOT, FROZEN, IS_MAC

_MARK = DATA_ROOT / ".migrated"
_FILES = ("settings.json", "style_profile.json")


def _candidates() -> List[Path]:
    """Spotlight 로 'CapCut 자동편집기.command' 가 있는 폴더를 찾습니다."""
    # 'CapCut*.command' 를 FSName 으로 바로 찾으면 맥에 따라 0개가 나옵니다(한글 파일 이름의
    # 유니코드 정규화 차이로 추정, 2026-12-14 실제 맥에서 확인). 여러 질의를 합치고
    # .command 로 끝나는지는 여기서 거릅니다.
    queries = (
        "kMDItemFSName == 'CapCut*'c",
        "kMDItemDisplayName == 'CapCut*.command'c",
    )
    lines: List[str] = []
    for q in queries:
        try:
            res = subprocess.run(["/usr/bin/mdfind", q], capture_output=True, text=True, timeout=20)
            lines += res.stdout.splitlines()
        except (OSError, subprocess.SubprocessError):
            pass
    out: List[Path] = []
    for line in dict.fromkeys(lines):
        if not line.endswith(".command") or "/.Trash/" in line:
            continue
        d = Path(line).parent
        if d not in out and (d / "agent").is_dir() and (d / "app").is_dir():
            out.append(d)
    return out


def _best(cands: List[Path]) -> Optional[Path]:
    def score(d: Path):
        has = sum((d / f).exists() for f in _FILES) + (d / "KoreanAnalyzer-master").is_dir()
        try:
            mtime = max((d / f).stat().st_mtime for f in _FILES if (d / f).exists())
        except ValueError:
            mtime = 0
        return (has, mtime)

    cands = [d for d in cands if score(d)[0] > 0]
    return max(cands, key=score) if cands else None


def run() -> Optional[Path]:
    if not (FROZEN and IS_MAC):
        return None
    try:  # 표시가 비어 있으면(전에 못 찾았으면) 다시 찾아봅니다
        if _MARK.exists() and _MARK.read_text(encoding="utf-8").strip():
            return None
    except OSError:
        return None
    found = None
    try:
        found = _best(_candidates())
        if found:
            for f in _FILES:
                src, dst = found / f, DATA_ROOT / f
                if src.is_file() and not dst.exists():
                    shutil.copy2(src, dst)
            (DATA_ROOT / "legacy_root.txt").write_text(str(found), encoding="utf-8")
            print(f"예전 폴더의 설정을 이어받았습니다: {found}", flush=True)
    except OSError as exc:
        print(f"예전 설정 이어받기 실패(무시): {exc}", flush=True)
    try:
        _MARK.write_text(str(found or ""), encoding="utf-8")
    except OSError:
        pass
    return found
