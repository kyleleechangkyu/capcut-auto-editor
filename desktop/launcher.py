"""데스크탑 앱 진입점 (맥 .app / Windows exe).

로컬 서버(app/server.py)를 뒤에서 띄우고, 그 화면을 브라우저 대신 앱 자체 창(pywebview)에
보여줍니다. 창을 닫으면 앱이 끝납니다.

Windows 는 pywebview 대신 Windows 에 늘 들어 있는 Edge 를 '앱 창' 모드(--app)로 띄웁니다.
pywebview 의 Windows 창은 .NET(pythonnet) DLL 을 읽어야 하는데, 인터넷에서 받은 zip 을 풀면
그 DLL 에 차단 표시가 붙어 앱이 아예 안 켜지는 일이 있었고, 묶음 크기도 커지기 때문입니다.
Edge 창을 닫으면 화면의 신호(/api/ping)가 끊기고, 그걸 보고 앱이 스스로 꺼집니다.

CAPCUT_AUTOEDITOR_HEADLESS=1 이면 창 없이 서버만 돌립니다(자동 테스트용).
"""

from __future__ import annotations

import multiprocessing
import os
import sys
import shutil
import subprocess
import threading
import time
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

import webbrowser  # noqa: E402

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


# ---------------------------------------------------------------- Windows: Edge 앱 창

PING_TIMEOUT = 45      # 화면 신호가 이만큼(초) 끊기면 창을 닫은 것으로 보고 끔
FIRST_PING_WAIT = 180  # 처음 화면이 뜨기까지 기다리는 시간(초)


def _edge_exe() -> str | None:
    for env in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        base = os.environ.get(env)
        if base:
            p = Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe"
            if p.is_file():
                return str(p)
    return shutil.which("msedge")


def _win_work_area() -> tuple[int, int, int, int] | None:
    """작업 표시줄을 뺀 화면 영역 (left, top, width, height)."""
    try:
        import ctypes
        from ctypes import wintypes

        rect = wintypes.RECT()
        if ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0):  # SPI_GETWORKAREA
            return rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top
    except Exception:  # noqa: BLE001
        pass
    return None


def _run_windows(url: str) -> None:
    want_w, want_h = 1280, 860
    area = _win_work_area()
    if area:
        ax, ay, aw, ah = area
        w = max(900, min(want_w, aw - 40))
        h = max(600, min(want_h, ah - 40))
        x, y = ax + max(0, (aw - w) // 2), ay + max(0, (ah - h) // 2)
    else:
        w, h, x, y = want_w, 820, 80, 40

    edge = _edge_exe()
    if edge:
        profile = paths.DATA_ROOT / "edge-profile"  # 이 앱 전용 (평소 쓰는 Edge 와 섞이지 않게)
        args = [
            edge, f"--app={url}", f"--user-data-dir={profile}",
            f"--window-size={w},{h}", f"--window-position={x},{y}",
            "--no-first-run", "--no-default-browser-check",
            "--disable-background-timer-throttling", "--disable-renderer-backgrounding",
            "--disable-features=Translate",
        ]
        try:
            # 앱과 따로 사는 프로세스로: 앱의 로그 파일·콘솔 핸들을 물려받지 않게
            # (앱을 띄운 쪽이 작업 묶음(job)으로 감싸고 있으면 거기서도 떼어 냄. 안 되면 그냥 띄움)
            flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            kw = dict(close_fds=True, stdin=subprocess.DEVNULL,
                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                subprocess.Popen(args, creationflags=flags | 0x01000000, **kw)  # CREATE_BREAKAWAY_FROM_JOB
            except OSError:
                subprocess.Popen(args, creationflags=flags, **kw)
            print(f"Edge 앱 창으로 엽니다 ({w}x{h})", flush=True)
        except OSError as e:
            print(f"Edge 를 열지 못해 기본 브라우저로 엽니다: {e}", flush=True)
            webbrowser.open(url)
    else:
        print("Edge 가 없어 기본 브라우저로 엽니다", flush=True)
        webbrowser.open(url)

    start = time.time()
    while True:
        time.sleep(2)
        if server.busy():
            continue
        last = server.LAST_PING
        now = time.time()
        if last == 0:
            if now - start > FIRST_PING_WAIT:
                print("화면이 열리지 않아 끕니다", flush=True)
                return
        elif now - last > PING_TIMEOUT:
            print("앱 창이 닫혀 끕니다", flush=True)
            return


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

    if paths.IS_WIN:
        _run_windows(url)
        httpd.shutdown()
        print("종료했습니다.", flush=True)
        return 0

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
