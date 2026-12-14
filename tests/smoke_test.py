"""실행 중인 앱(소스 또는 Windows exe)을 처음부터 끝까지 한 번 돌려보는 점검.

    python tests/smoke_test.py --url http://127.0.0.1:8756 --ffmpeg ffmpeg --speech speech.wav
    python tests/smoke_test.py ... --fake-transcript --data-root <앱 데이터 폴더>

1. 화면 상태(/api/state)에서 ffmpeg·음성 인식·초안 엔진·초안 폴더 점검이 모두 통과하는지
2. 말소리 + 긴 무음이 섞인 한글 이름의 테스트 영상을 만들어 업로드(/api/upload)
3. 편집(/api/run)을 돌려 끝날 때까지 기다림(/api/job)
4. 만들어진 CapCut 초안 폴더의 draft_content.json 을 열어 영상 조각·자막이 들었는지,
   무음이 실제로 잘렸는지 확인
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path


def api(base: str, path: str, data=None, *, headers=None, raw: bytes | None = None, timeout=60):
    body = raw if raw is not None else (json.dumps(data).encode() if data is not None else None)
    req = urllib.request.Request(base + path, data=body, method="POST" if body is not None else "GET")
    req.add_header("Content-Type", "application/json")
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    with urllib.request.urlopen(req, timeout=timeout) as res:
        return json.loads(res.read().decode("utf-8"))


def wait_up(base: str, seconds: int = 120) -> dict:
    deadline = time.time() + seconds
    last = None
    while time.time() < deadline:
        try:
            return api(base, "/api/state")
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(1)
    raise SystemExit(f"FAIL 서버가 {seconds}초 안에 뜨지 않음: {last}")


def make_video(ffmpeg: str, speech: Path | None, out: Path) -> None:
    """말소리(또는 톤) 2.5초 → 무음 3초 → 말소리 → 무음 3초 로 된 세로 영상."""
    if speech is None:
        src = ["-f", "lavfi", "-i", "sine=frequency=440:duration=2.5"]
    else:
        src = ["-i", str(speech)]
    flt = (
        "[1:a]aresample=16000,aformat=channel_layouts=mono,asplit=2[s1][s2];"
        "anullsrc=r=16000:cl=mono,atrim=duration=3[z1];"
        "anullsrc=r=16000:cl=mono,atrim=duration=3[z2];"
        "[s1][z1][s2][z2]concat=n=4:v=0:a=1[a]"
    )
    cmd = [ffmpeg, "-y", "-v", "error",
           "-f", "lavfi", "-i", "color=c=0x3355aa:s=720x1280:r=30",
           *src, "-filter_complex", flt, "-map", "0:v", "-map", "[a]",
           "-shortest", "-c:v", "mpeg4", "-q:v", "5", "-c:a", "aac", str(out)]
    subprocess.run(cmd, check=True)


def fake_transcript(path: Path) -> None:
    words1 = [("hello", 0.1, 0.6), ("this", 0.7, 1.0), ("is", 1.05, 1.2), ("a", 1.25, 1.3), ("test", 1.35, 2.2)]
    words2 = [(w, s + 5.5, e + 5.5) for w, s, e in words1]
    utts = []
    for i, ws in enumerate((words1, words2)):
        utts.append({
            "index": i, "start": ws[0][1], "end": ws[-1][2],
            "text": " ".join(w for w, _, _ in ws),
            "words": [{"start": s, "end": e, "text": w} for w, s, e in ws],
        })
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(utts, ensure_ascii=False), encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8756")
    ap.add_argument("--ffmpeg", default="ffmpeg")
    ap.add_argument("--speech", type=Path, help="말소리 wav (없으면 톤)")
    ap.add_argument("--model", default="tiny")
    ap.add_argument("--language", default="en")
    ap.add_argument("--fake-transcript", action="store_true", help="음성 인식을 건너뛰고 가짜 전사를 넣음")
    ap.add_argument("--data-root", type=Path, help="--fake-transcript 일 때 앱 데이터 폴더")
    ap.add_argument("--timeout", type=int, default=1500)
    args = ap.parse_args()
    base = args.url.rstrip("/")

    state = wait_up(base)
    print("platform:", state.get("platform"))
    for c in state["checks"]:
        print(f"  check {c['key']:9} {'OK ' if c['ok'] else 'NO '} {c.get('value') or c.get('hint') or ''}")
    bad = [c["key"] for c in state["checks"] if not c["ok"]]
    if bad:
        raise SystemExit(f"FAIL 상태 점검 실패: {bad}")

    html = urllib.request.urlopen(base + "/", timeout=30).read().decode("utf-8")
    assert "<html" in html.lower(), "화면(ui.html)을 못 읽음"
    print("  ui.html OK", len(html), "bytes")
    fonts = api(base, "/api/fonts")["fonts"]
    print("  fonts:", len(fonts))

    api(base, "/api/settings", {"transcribe": {"model": args.model, "language": args.language}})

    with tempfile.TemporaryDirectory() as tmp:
        video = Path(tmp) / "테스트 영상.mp4"
        make_video(args.ffmpeg, args.speech, video)
        print("  test video:", video.stat().st_size, "bytes")
        up = api(base, "/api/upload", raw=video.read_bytes(),
                 headers={"X-Filename": urllib.request.quote(video.name),
                          "Content-Type": "application/octet-stream"}, timeout=300)
    path = up["path"]
    print("  uploaded ->", path)

    if args.fake_transcript:
        if not args.data_root:
            raise SystemExit("--fake-transcript 에는 --data-root 가 필요합니다")
        fake_transcript(args.data_root / "work" / Path(path).stem / "transcript.json")

    jid = api(base, "/api/run", {"path": path})["id"]
    t0, last = time.time(), ""
    while True:
        job = api(base, f"/api/job?id={jid}")
        line = f"{job['current']} {json.dumps(job['stages'].get(job['current'], {}), ensure_ascii=False)}"
        if line != last:
            print(f"  [{time.time() - t0:5.0f}s] {line}")
            last = line
        if job["done"]:
            break
        if time.time() - t0 > args.timeout:
            raise SystemExit("FAIL 시간 초과")
        time.sleep(2)

    for l in job["logs"]:
        print("    log:", l)
    if job["error"]:
        raise SystemExit(f"FAIL 편집 오류: {job['error']}")

    r = job["result"]
    print(f"  result: {r['duration']:.1f}s → {r['kept']:.1f}s, clips={r['clips']}, cues={len(r['cues'])}")
    print("  style:", r["style_note"])
    draft = Path(r["draft_dir"])
    content = json.loads((draft / "draft_content.json").read_text(encoding="utf-8"))
    meta = json.loads((draft / "draft_meta_info.json").read_text(encoding="utf-8"))
    tracks = content.get("tracks", [])
    vids = sum(len(t.get("segments", [])) for t in tracks if t.get("type") == "video")
    texts = sum(len(t.get("segments", [])) for t in tracks if t.get("type") == "text")
    print(f"  draft: {draft}")
    print(f"  draft: video segments={vids}, text segments={texts}, os={content.get('platform', {}).get('os')}")
    print(f"  meta : draft_fold_path={meta.get('draft_fold_path')}")
    mats = [v.get("path") for v in content.get("materials", {}).get("videos", [])]
    print(f"  media: {mats}")

    problems = []
    if vids < 1:
        problems.append("영상 조각 없음")
    if r["removed"] < 3.0:
        problems.append(f"무음이 덜 잘림 (잘린 길이 {r['removed']:.1f}s)")
    if args.speech or args.fake_transcript:
        if texts < 1:
            problems.append("자막 없음")
    for m in mats:
        if not m or not Path(m).is_file():
            problems.append(f"초안이 가리키는 영상 파일이 없음: {m}")
    if problems:
        raise SystemExit("FAIL " + " / ".join(problems))

    try:
        api(base, "/api/quit", {})
    except Exception:  # noqa: BLE001
        pass
    print("PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
