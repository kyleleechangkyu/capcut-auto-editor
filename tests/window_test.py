"""앱을 창 모드로 켜서 죽지 않고 화면 서버가 응답하는지, 한 번만 시작하는지 확인 (CI 용).

    python -u tests/window_test.py --exe <앱 실행 파일> --data <데이터 폴더>

Windows 에서는 앱이 띄운 Edge 앱 창도 끝에 정리합니다.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
import urllib.request
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--data", required=True)
    ap.add_argument("--seconds", type=int, default=25)
    a = ap.parse_args()
    data = Path(a.data)
    (data / "last_url.txt").unlink(missing_ok=True)
    log = data / "app.log"
    before = log.read_text(encoding="utf-8", errors="replace").splitlines() if log.exists() else []

    p = subprocess.Popen([a.exe], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print(f"started pid={p.pid}", flush=True)
    ok = False
    for i in range(a.seconds):
        time.sleep(1)
        if p.poll() is not None:
            print(f"t={i} 앱이 꺼짐 (code {p.returncode})", flush=True)
            break
        url_file = data / "last_url.txt"
        if url_file.exists() and not ok:
            url = url_file.read_text(encoding="utf-8").strip()
            try:
                with urllib.request.urlopen(url + "api/state", timeout=5) as r:
                    ok = r.status == 200
            except Exception as e:  # noqa: BLE001
                print(f"t={i} 서버 응답 없음: {e}", flush=True)
        print(f"t={i} alive={p.poll() is None} server={ok}", flush=True)
    alive = p.poll() is None

    if alive:
        p.kill()
        try:
            p.wait(timeout=10)
        except subprocess.TimeoutExpired:
            pass
    if sys.platform == "win32":
        for name in ("msedge.exe", "identity_helper.exe"):
            subprocess.run(["taskkill", "/F", "/T", "/IM", name], capture_output=True)

    after = log.read_text(encoding="utf-8", errors="replace").splitlines() if log.exists() else []
    new = after[len(before):]
    print("---- app.log (이번 실행) ----", flush=True)
    for line in new[-40:]:
        print(line, flush=True)
    starts = sum("자동편집기 시작" in line for line in new)
    print(f"alive={alive} server={ok} starts={starts}", flush=True)
    if not (alive and ok):
        print("FAIL: 앱 창 모드가 유지되지 않음", flush=True)
        return 1
    if starts != 1:
        print(f"FAIL: 앱이 {starts} 번 시작됨 (한 번이어야 함)", flush=True)
        return 1
    print("PASS", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
