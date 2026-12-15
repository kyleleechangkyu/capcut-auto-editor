"""로컬 앱 서버.

브라우저 화면 하나와 그 화면이 쓰는 API를 제공합니다.
바깥으로 열리지 않고 이 컴퓨터(127.0.0.1)에서만 접속됩니다.
"""

from __future__ import annotations

import json
import mimetypes
import shutil
import socket
import subprocess
import sys
import threading
import time
import traceback
import unicodedata
import urllib.parse
import uuid
import webbrowser
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional

APP_DIR = Path(__file__).resolve().parent
ROOT = APP_DIR.parent
sys.path.insert(0, str(ROOT))

from agent import config as config_mod  # noqa: E402
from agent import paths  # noqa: E402

APP_DIR = paths.RESOURCE_ROOT / "app"  # exe로 묶였을 때도 ui.html 을 찾도록
from agent.defaults import PRESETS  # noqa: E402

VIDEO_EXT = {".mp4", ".mov", ".m4v", ".avi", ".mkv", ".webm"}

# CapCut(App 샌드박스)이 실제로 읽을 수 있는 폰트는 이 폴더 안의 것뿐입니다 —
# 다른 위치의 폰트를 경로로 지정하면 media_dir과 같은 이유로 "액세스할 수
# 없음" 오류가 납니다. CapCut 자체가 여기 내려받아둔 폰트가 수천 개라
# 사실상 폰트 선택기로 쓰기 충분합니다.
_FONTS_DIR = Path.home() / "Library" / "Containers" / "com.lemon.lvoverseas" / "Data" / "Library" / "Fonts"
_FONT_EXT = {".otf", ".ttf", ".ttc"}


def _font_dirs() -> List[Path]:
    if sys.platform == "darwin":
        return [_FONTS_DIR]
    if sys.platform == "win32":
        # Windows의 CapCut은 샌드박스가 없어 시스템·사용자 폰트를 경로로 그대로 읽습니다
        import os
        windir = Path(os.environ.get("WINDIR") or r"C:\Windows")
        local = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        return [windir / "Fonts", local / "Microsoft" / "Windows" / "Fonts"]
    return []


def _list_fonts() -> List[Dict[str, str]]:
    out = []
    for d in _font_dirs():
        if d.is_dir():
            out.extend(_fonts_in(d))
    seen, uniq = set(), []
    for f in sorted(out, key=lambda f: f["name"]):
        if f["path"] not in seen:
            seen.add(f["path"])
            uniq.append(f)
    return uniq


def _fonts_in(folder: Path) -> List[Dict[str, str]]:
    out = []
    for p in folder.iterdir():
        if p.is_file() and p.suffix.lower() in _FONT_EXT:
            # macOS 파일시스템은 한글 파일명을 NFD(자모 분해형)로 돌려주는데
            # 사람이 타이핑하는 건 보통 NFC(완성형)라, 정규화 없이 두면 폰트
            # 검색창에 이름을 쳐도 안 걸린다. 화면에 보여주고 검색할 이름만
            # NFC로 바꾸고, 실제 파일을 여는 경로(path)는 원래 형태 그대로 둔다.
            out.append({"name": unicodedata.normalize("NFC", p.stem), "path": str(p)})
    out.sort(key=lambda f: f["name"])
    return out



# ---------------------------------------------------------------- 작업 관리

@dataclass
class Job:
    id: str
    source: Path
    stages: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    current: str = ""
    logs: List[str] = field(default_factory=list)
    done: bool = False
    error: str = ""
    result: Optional[Dict[str, Any]] = None
    started: float = field(default_factory=time.time)

    def snapshot(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "name": self.source.name,
            "current": self.current,
            "stages": self.stages,
            "logs": self.logs[-40:],
            "done": self.done,
            "error": self.error,
            "result": self.result,
            "elapsed": time.time() - self.started,
        }


JOBS: Dict[str, Job] = {}
JOBS_LOCK = threading.Lock()

# 화면이 마지막으로 살아 있다고 알려 온 시각. Windows 앱은 Edge 창으로 화면을 띄우므로,
# 창이 닫혔는지는 이 신호(/api/ping)가 끊긴 것으로 압니다 (desktop/launcher.py).
LAST_PING = 0.0


def busy() -> bool:
    """편집 작업이 돌고 있으면 True (그동안은 앱을 끄지 않음)."""
    with JOBS_LOCK:
        return any(not j.done for j in JOBS.values())


_LAST_SWEEP = 0.0


def _sweep_media(*, force: bool = False) -> None:
    """CapCut에서 지운 프로젝트의 영상을 미디어 보관함에서 정리한다.

    작업이 돌고 있을 땐 건너뛴다(처리 중인 영상은 아직 어느 초안에도 안 적혀 있음).
    화면을 열 때마다 불리므로 1분에 한 번만 실제로 훑는다.
    """
    global _LAST_SWEEP
    now = time.time()
    if not force and now - _LAST_SWEEP < 60:
        return
    with JOBS_LOCK:
        if any(not j.done for j in JOBS.values()):
            return
    _LAST_SWEEP = now
    try:
        from agent import pipeline

        removed = pipeline.sweep_media_dir(config_mod.load())
        if removed:
            print(f"  쓰이지 않는 영상 {len(removed)}개 정리: {', '.join(removed)}", flush=True)
    except Exception:
        traceback.print_exc()


def _run_job(job: Job) -> None:
    from agent import pipeline

    def on_stage(key: str, note: str, ratio: float) -> None:
        job.current = key
        st = job.stages.setdefault(key, {})
        st["state"] = "done" if ratio >= 1.0 else "running"
        st["ratio"] = ratio
        if note:
            st["note"] = note
        # 앞 단계들은 모두 끝난 것으로 표시
        for k, _label in pipeline.STAGES:
            if k == key:
                break
            job.stages.setdefault(k, {})["state"] = "done"

    def on_log(msg: str) -> None:
        job.logs.append(msg)

    try:
        cfg = config_mod.load()
        result = pipeline.process(
            job.source, cfg,
            progress=pipeline.Progress(on_stage=on_stage, on_log=on_log),
        )
        job.result = _result_payload(result)
        for k, _l in pipeline.STAGES:
            job.stages.setdefault(k, {})["state"] = "done"
    except Exception as exc:  # noqa: BLE001
        job.error = str(exc)
        job.logs.append(traceback.format_exc().splitlines()[-1])
    finally:
        job.done = True


def _result_payload(r) -> Dict[str, Any]:
    from agent.detect import REASON_LABEL

    total = r.plan.duration or 1.0
    timeline = []
    cursor = 0.0
    for k in r.plan.keeps:
        if k.start - cursor > 1e-6:
            timeline.append({"kind": "cut", "start": cursor, "end": k.start, "reason": "gap"})
        timeline.append({"kind": "keep", "start": k.start, "end": k.end})
        cursor = k.end
    if total - cursor > 1e-6:
        timeline.append({"kind": "cut", "start": cursor, "end": total, "reason": "gap"})

    # 컷 조각에 사유 붙이기
    for seg in timeline:
        if seg["kind"] != "cut":
            continue
        best, best_ov = None, 0.0
        for c in r.plan.cuts:
            ov = min(seg["end"], c.end) - max(seg["start"], c.start)
            if ov > best_ov:
                best, best_ov = c, ov
        seg["reason"] = best.reason if best else "tail"
        seg["label"] = REASON_LABEL.get(seg["reason"], "정리")
        seg["detail"] = best.detail if best else ""

    summary = [
        {"reason": k, "label": REASON_LABEL.get(k, k), "count": v[0], "duration": v[1]}
        for k, v in sorted(r.plan.summary_by_reason().items(), key=lambda kv: -kv[1][1])
    ]

    return {
        "learned": r.learned,
        "keywords": [{"start": k.start, "text": k.text, "tier": k.tier} for k in r.keywords],
        "sfx_count": r.sfx_count,
        "draft_name": r.draft_name,
        "draft_dir": str(r.draft_dir),
        "style_note": r.style_note,
        "duration": r.plan.duration,
        "kept": r.plan.kept_duration,
        "removed": r.plan.removed_duration,
        "clips": len(r.plan.keeps),
        "timeline": timeline,
        "summary": summary,
        "cues": [{"start": c.start, "end": c.end, "text": c.text} for c in r.cues],
        "cuts": [
            {"start": c.start, "end": c.end, "reason": c.reason,
             "label": REASON_LABEL.get(c.reason, c.reason), "detail": c.detail}
            for c in r.plan.cuts
        ],
        "report": str(r.report_md),
        "srt": str(r.srt) if r.srt else "",
        "source": str(r.source),
        "elapsed": r.elapsed,
    }


# ---------------------------------------------------------------- 상태 점검

def _checks(cfg) -> List[Dict[str, Any]]:
    out = []

    from agent import audio as audio_mod

    ff = audio_mod.available()
    out.append({
        "key": "ffmpeg", "label": "ffmpeg", "ok": bool(ff),
        "hint": "" if ff else paths.install_hint(),
    })

    try:
        import faster_whisper  # noqa: F401
        ok = True
    except ImportError:
        ok = False
    out.append({
        "key": "whisper", "label": "음성 인식 엔진", "ok": ok,
        "hint": "" if ok else "설치가 덜 끝났습니다. 실행 파일을 다시 더블클릭해 주세요.",
    })

    try:
        import pycapcut  # noqa: F401
        ok = True
    except ImportError:
        ok = False
    out.append({
        "key": "pycapcut", "label": "CapCut 초안 엔진", "ok": ok,
        "hint": "" if ok else "설치가 덜 끝났습니다. 실행 파일을 다시 더블클릭해 주세요.",
    })

    drafts = cfg.get("capcut_drafts") or ""
    ok = bool(drafts and Path(drafts).is_dir())
    out.append({
        "key": "drafts", "label": "CapCut 초안 폴더", "ok": ok,
        "value": drafts,
        "hint": "" if ok else (
            "CapCut을 한 번 실행해 프로젝트를 하나 만든 뒤 새로고침해 주세요. "
            "초안 위치를 바꿨다면 '세부 설정 > CapCut 초안 폴더'에 그 경로를 넣어 주세요."
        ),
    })
    return out


def _style_summary() -> Dict[str, Any]:
    from agent import style_profile

    return style_profile.summarize(style_profile.load_profile())


def _analyze_style(cfg, references: List[str]) -> Dict[str, Any]:
    """레퍼런스(mp4 경로)와 같은 이름의 CapCut 프로젝트를 읽어 편집 패턴 프로필을 만든다."""
    import unicodedata

    from agent import draft as draft_mod
    from agent import style_profile

    drafts = cfg.get("capcut_drafts") or ""
    if not drafts or not Path(drafts).is_dir():
        return {"ok": False, "message": "CapCut 초안 폴더를 찾지 못했습니다."}
    drafts_dir = Path(drafts)
    found, skipped = style_profile.resolve_references(references, drafts_dir)
    if not found:
        return {"ok": False, "message": "레퍼런스와 같은 이름의 CapCut 프로젝트를 하나도 찾지 못했습니다.",
                "skipped": skipped}
    presets = []
    for item in draft_mod.list_text_presets(drafts_dir):
        try:
            presets.append(draft_mod.load_text_preset(Path(item["path"])))
        except (OSError, ValueError):
            continue
    auto = [d for d in drafts_dir.iterdir()
            if d.is_dir() and "_auto_" in unicodedata.normalize("NFC", d.name)]
    profile = style_profile.learn(found, presets, cut_dirs=auto or found)
    style_profile.save_profile(profile)
    return {"ok": True, "skipped": skipped, "profile": style_profile.summarize(profile)}


def _list_text_presets(cfg) -> List[Dict[str, str]]:
    from agent import draft as draft_mod

    drafts = cfg.get("capcut_drafts") or ""
    if not drafts or not Path(drafts).is_dir():
        return []
    return draft_mod.list_text_presets(Path(drafts))


# ---------------------------------------------------------------- 맥 연동

_WIN_PICK_PS = r"""
Add-Type -AssemblyName System.Windows.Forms
$owner = New-Object System.Windows.Forms.Form -Property @{TopMost=$true; ShowInTaskbar=$false}
$d = New-Object System.Windows.Forms.OpenFileDialog
$d.Title = '편집할 영상을 고르세요'
$d.Filter = '영상|*.mp4;*.mov;*.m4v;*.avi;*.mkv;*.webm|모든 파일|*.*'
if ($d.ShowDialog($owner) -eq [System.Windows.Forms.DialogResult]::OK) {
  [Console]::OutputEncoding = [System.Text.Encoding]::UTF8
  [Console]::Out.Write($d.FileName)
}
"""


def _win_pick_file() -> Optional[str]:
    """Windows 기본 파일 선택창 (영상을 업로드·복사하지 않고 경로만 받음)."""
    import base64

    enc = base64.b64encode(_WIN_PICK_PS.encode("utf-16-le")).decode("ascii")
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-STA", "-ExecutionPolicy", "Bypass", "-EncodedCommand", enc],
            capture_output=True, timeout=600, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    path = (res.stdout or b"").decode("utf-8", errors="replace").strip().lstrip("\ufeff")
    return path or None


def _pick_file() -> Optional[str]:
    if sys.platform == "win32":
        return _win_pick_file()
    return _mac_pick_file()


def _mac_pick_file() -> Optional[str]:
    """맥 기본 파일 선택창을 띄웁니다 (영상을 복사하지 않아도 됨)."""
    if sys.platform != "darwin":
        return None
    script = (
        'set f to choose file with prompt "편집할 영상을 고르세요" '
        'of type {"mp4","mov","m4v","avi","mkv","public.movie"}\n'
        'POSIX path of f'
    )
    try:
        res = subprocess.run(
            ["osascript", "-e", script], capture_output=True, text=True, timeout=300
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    path = (res.stdout or "").strip()
    return path or None


def _reveal(path: str) -> None:
    p = Path(path)
    if not p.exists():
        return
    if sys.platform == "darwin":
        subprocess.run(["open", "-R", str(p)], check=False)
    elif sys.platform == "win32":
        subprocess.run(["explorer", "/select,", str(p)], check=False)


def _open_capcut() -> None:
    if sys.platform == "darwin":
        subprocess.run(["open", "-a", "CapCut"], check=False)
    elif sys.platform == "win32":
        import os

        local = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        for exe in (local / "CapCut" / "Apps" / "CapCut.exe",
                    Path(os.environ.get("ProgramFiles") or r"C:\Program Files") / "CapCut" / "CapCut.exe"):
            if exe.is_file():
                subprocess.Popen([str(exe)], close_fds=True)
                return


# ---------------------------------------------------------------- HTTP

class Handler(BaseHTTPRequestHandler):
    server_version = "CapCutAgent"

    def log_message(self, *args):  # 콘솔을 조용하게
        pass

    # -- 응답 도우미 --
    def _json(self, payload: Any, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _file(self, path: Path) -> None:
        if not path.exists():
            self._json({"error": "not found"}, 404)
            return
        data = path.read_bytes()
        ctype = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype == "application/javascript":
            ctype += "; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _body(self) -> bytes:
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n) if n else b""

    def _json_body(self) -> Dict[str, Any]:
        try:
            return json.loads(self._body() or b"{}")
        except ValueError:
            return {}

    # -- 라우팅 --
    def do_GET(self) -> None:  # noqa: N802
        url = urllib.parse.urlparse(self.path)
        route, qs = url.path, urllib.parse.parse_qs(url.query)

        if route in ("/", "/index.html"):
            self._file(APP_DIR / "ui.html")
            return

        if route == "/api/ping":
            global LAST_PING
            LAST_PING = time.time()
            self._json({"ok": True})
            return

        if route == "/api/state":
            _sweep_media()
            cfg = config_mod.load()
            self._json({
                "checks": _checks(cfg),
                "drafts_dir": cfg.get("capcut_drafts") or "",
                "drafts_dir_setting": config_mod.user_setting("capcut_drafts") or "",
                "text_presets": _list_text_presets(cfg),
                "text_preset_path": cfg.get("text_preset_path") or "",
                "presets": cfg.get("presets"),
                "preset_options": {k: list(v.keys()) for k, v in PRESETS.items()},
                "subtitle": cfg.get_path("subtitle", {}),
                "style_learning": cfg.get_path("style_learning", {}),
                "style_profile": _style_summary(),
                "transcribe_prompt": cfg.get_path("transcribe.initial_prompt", ""),
                "platform": sys.platform,
                "stages": [{"key": k, "label": l} for k, l in _stages()],
            })
            return

        if route == "/api/fonts":
            self._json({"fonts": _list_fonts()})
            return

        if route == "/api/job":
            jid = (qs.get("id") or [""])[0]
            with JOBS_LOCK:
                job = JOBS.get(jid)
            if not job:
                # 키 이름을 따로 둡니다. job.snapshot() 에도 error 필드가 있어서
                # 같은 이름을 쓰면 '작업 실패'와 '작업 없음'이 구분되지 않습니다.
                self._json({"not_found": True, "error": "no such job"}, 404)
                return
            self._json(job.snapshot())
            return

        self._json({"error": "not found"}, 404)

    def do_POST(self) -> None:  # noqa: N802
        route = urllib.parse.urlparse(self.path).path

        if route == "/api/pick":
            path = _pick_file()
            self._json({"path": path or ""})
            return

        if route == "/api/upload":
            name = urllib.parse.unquote(self.headers.get("X-Filename") or "video.mp4")
            name = Path(name).name or "video.mp4"
            cfg = config_mod.load()
            dest = cfg.media_dir / name
            if dest.exists():
                dest = cfg.media_dir / f"{Path(name).stem}-{int(time.time())}{Path(name).suffix}"
            total = int(self.headers.get("Content-Length") or 0)
            written = 0
            with open(dest, "wb") as fh:
                while written < total:
                    chunk = self.rfile.read(min(1 << 20, total - written))
                    if not chunk:
                        break
                    fh.write(chunk)
                    written += len(chunk)
            self._json({"path": str(dest)})
            return

        if route == "/api/run":
            data = self._json_body()
            src = Path(data.get("path", "")).expanduser()
            if not src.exists():
                self._json({"error": f"파일을 찾을 수 없습니다: {src}"}, 400)
                return
            if src.suffix.lower() not in VIDEO_EXT:
                self._json({"error": f"지원하지 않는 형식입니다: {src.suffix}"}, 400)
                return
            job = Job(id=uuid.uuid4().hex[:12], source=src.resolve())
            with JOBS_LOCK:
                JOBS[job.id] = job
            threading.Thread(target=_run_job, args=(job,), daemon=True).start()
            self._json({"id": job.id})
            return

        if route == "/api/style/analyze":
            body = self._json_body()
            cfg = config_mod.load()
            refs = body.get("references")
            if refs is None:
                refs = cfg.get_path("style_learning.references", []) or []
            refs = [str(r).strip() for r in refs if str(r).strip()]
            config_mod.save_user_settings({"style_learning": {"references": refs}})
            try:
                self._json(_analyze_style(cfg, refs))
            except Exception as exc:  # noqa: BLE001
                traceback.print_exc()
                self._json({"ok": False, "message": f"분석 중 오류: {exc}"})
            return

        if route == "/api/settings":
            patch = self._json_body()
            config_mod.save_user_settings(patch)
            self._json({"ok": True})
            return

        if route == "/api/reveal":
            _reveal(self._json_body().get("path", ""))
            self._json({"ok": True})
            return

        if route == "/api/open-capcut":
            _open_capcut()
            self._json({"ok": True})
            return

        if route == "/api/quit":
            self._json({"ok": True})
            threading.Thread(target=lambda: (time.sleep(0.4), self.server.shutdown()), daemon=True).start()
            return

        self._json({"error": "not found"}, 404)


def _stages():
    from agent.pipeline import STAGES
    return STAGES


def _free_port(preferred: int = 8756) -> int:
    for port in range(preferred, preferred + 30):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            # 서버 자신(allow_reuse_address)과 같은 조건으로 확인 — 방금 끈 앱의 포트도 다시 씀
            if sys.platform != "win32":
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    return 0


class _LocalServer(ThreadingHTTPServer):
    """127.0.0.1 전용 서버. 기본 server_bind() 는 socket.getfqdn() 으로 이 컴퓨터 이름을
    역조회하는데, 맥에서 네트워크 상태에 따라 수십 초씩 멈춥니다(앱이 안 켜지는 것처럼 보임)."""

    daemon_threads = True

    def server_bind(self) -> None:
        import socketserver

        socketserver.TCPServer.server_bind(self)
        self.server_name = "127.0.0.1"
        self.server_port = self.server_address[1]


def start_server():
    """서버를 만들어 (httpd, url) 을 돌려줍니다. serve_forever() 는 부르는 쪽에서."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")  # Windows 콘솔(cp949)에서 특수문자로 죽지 않게
        except (AttributeError, ValueError):
            pass
    _sweep_media(force=True)
    port = _free_port()
    httpd = _LocalServer(("127.0.0.1", port), Handler)
    return httpd, f"http://127.0.0.1:{port}/"


def main() -> int:
    httpd, url = start_server()

    print("─" * 46)
    print("  CapCut 자동 편집기가 열렸습니다")
    print(f"  {url}")
    print("  이 창은 닫지 마세요. 종료하려면 Ctrl+C")
    print("─" * 46)

    import os
    if not os.environ.get("CAPCUT_AUTOEDITOR_NO_BROWSER"):
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    print("\n종료했습니다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
