"""데스크탑 앱 진입점 (맥 .app / Windows exe).

로컬 서버(app/server.py)를 뒤에서 띄우고, 그 화면을 브라우저 대신 앱 자체 창(pywebview)에
보여줍니다. 창을 닫으면 앱이 끝납니다.

CAPCUT_AUTOEDITOR_HEADLESS=1 이면 창 없이 서버만 돌립니다(자동 테스트용).
"""

from __future__ import annotations

import multiprocessing
import os
import sys
import threading
from pathlib import Path

# 앱으로 묶이면 라이브러리가 띄우는 보조 프로세스(multiprocessing)가 이 파일을 다시 실행합니다.
# 이게 없으면 그때마다 앱이 통째로 하나 더 켜집니다(창이 두 개 뜸). 반드시 맨 위에서.
if __name__ == "__main__":
    multiprocessing.freeze_support()

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent import paths  # noqa: E402

paths.redirect_logs()

from agent import migrate  # noqa: E402

migrate.run()  # korean_break 를 불러오기 전에 (예전 폴더의 형태소 분석기 경로를 알아야 함)

from app import server  # noqa: E402

VIDEO_TYPES = ("영상 파일 (*.mp4;*.mov;*.m4v;*.avi;*.mkv;*.webm)", "모든 파일 (*.*)")


class Api:
    """화면(JS)에서 window.pywebview.api.* 로 부르는 기능."""

    def __init__(self) -> None:
        self.window = None

    def pick_video(self) -> str:
        import webview

        try:
            kind = webview.FileDialog.OPEN
        except AttributeError:  # 예전 pywebview
            kind = webview.OPEN_DIALOG
        res = self.window.create_file_dialog(kind, allow_multiple=False, file_types=VIDEO_TYPES)
        if not res:
            return ""
        return res[0] if isinstance(res, (list, tuple)) else str(res)


def _fit_to_screen(webview):
    """창을 화면 크기에 맞춰 가운데에 엽니다. 화면(ui.html)은 가로 1000px 이상이면 두 칸으로
    바뀌어 세로 약 700px 안에 다 들어가므로, 노트북 화면에서도 켜자마자 스크롤이 생기지 않습니다."""
    want_w, want_h = 1280, 860
    try:
        sc = webview.screens[0]
        sw, sh = int(sc.width), int(sc.height)
    except Exception:  # noqa: BLE001 — 화면 정보를 못 얻으면 기본 크기
        return want_w, 820, None, None
    # 메뉴 막대·Dock(작업 표시줄)·제목 막대 몫을 빼고 맞춤
    w = max(900, min(want_w, sw - 80))
    h = max(600, min(want_h, sh - 110))
    return w, h, max(0, (sw - w) // 2), max(0, (sh - h) // 2 - 10)


def main() -> int:
    httpd, url = server.start_server()
    print(f"CapCut 자동편집기 시작: {url}", flush=True)
    try:  # 자동 테스트가 실제 주소를 알 수 있게
        (paths.DATA_ROOT / "last_url.txt").write_text(url, encoding="utf-8")
    except OSError:
        pass

    if os.environ.get("CAPCUT_AUTOEDITOR_HEADLESS"):
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass
        return 0

    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    import webview

    api = Api()
    width, height, x, y = _fit_to_screen(webview)
    api.window = webview.create_window(
        "CapCut 자동편집기", url, js_api=api,
        width=width, height=height, x=x, y=y, min_size=(900, 600),
        background_color="#090909", text_select=True,
    )
    webview.start()
    httpd.shutdown()
    print("종료했습니다.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
