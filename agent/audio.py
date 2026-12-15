"""ffmpeg / ffprobe 래퍼: 메타데이터, 오디오 추출, 무음 구간 감지.

ffmpeg 실행 파일이 없으면(Windows 앱은 크기를 줄이려 넣지 않음) 음성 인식 엔진이 이미
쓰는 PyAV(av) 로 같은 일을 합니다. 결과 형식은 두 방식이 같습니다.
"""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import List, Tuple

from . import paths
from .paths import install_hint, tool


class FFmpegMissing(RuntimeError):
    pass


def _use_av() -> bool:
    """ffmpeg 실행 파일이 없고 PyAV 는 있으면 True.
    Windows 앱은 ffmpeg 를 넣지 않으므로 늘 PyAV (PC 에 따로 깔린 ffmpeg 버전에 휘둘리지 않게)."""
    if not (paths.FROZEN and paths.IS_WIN) and tool("ffmpeg") and tool("ffprobe"):
        return False
    try:
        import av  # noqa: F401
    except Exception:  # noqa: BLE001
        return False
    return True


def available() -> bool:
    """영상 처리를 할 수 있는지 (ffmpeg 실행 파일 또는 PyAV)."""
    return bool(tool("ffmpeg") and tool("ffprobe")) or _use_av()


def _run(cmd: List[str]) -> subprocess.CompletedProcess:
    exe = tool(cmd[0])
    if not exe:
        raise FFmpegMissing(f"ffmpeg / ffprobe 를 찾을 수 없습니다. {install_hint()}")
    try:
        # 한글 파일명이 섞인 출력도 Windows(cp949)에서 깨지지 않게 UTF-8로 읽습니다
        return subprocess.run(
            [exe, *cmd[1:]], capture_output=True, text=True,
            encoding="utf-8", errors="replace",
        )
    except FileNotFoundError as exc:
        raise FFmpegMissing(f"ffmpeg / ffprobe 를 찾을 수 없습니다. {install_hint()}") from exc


@dataclass
class MediaInfo:
    path: Path
    duration: float
    width: int
    height: int
    fps: float
    has_audio: bool


def probe(path: Path) -> MediaInfo:
    if _use_av():
        return _av_probe(path)
    res = _run([
        "ffprobe", "-v", "error", "-print_format", "json",
        "-show_format", "-show_streams", str(path),
    ])
    if res.returncode != 0:
        raise RuntimeError(
            f"'{path.name}' 을 열지 못했습니다. 파일이 손상됐거나 지원하지 않는 형식입니다."
        )

    data = json.loads(res.stdout)
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)

    if video is None:
        raise RuntimeError(f"'{path.name}' 에는 영상이 들어 있지 않습니다.")

    # 회전 메타데이터가 있으면 가로/세로를 뒤집어 실제 보이는 크기를 씁니다
    width = int(video.get("width", 0))
    height = int(video.get("height", 0))
    rotation = 0
    for sd in video.get("side_data_list", []) or []:
        if "rotation" in sd:
            rotation = abs(int(sd["rotation"])) % 180
    if rotation == 90:
        width, height = height, width

    fps = 30.0
    raw_fps = video.get("avg_frame_rate") or video.get("r_frame_rate") or "30/1"
    try:
        num, den = raw_fps.split("/")
        if float(den) != 0:
            fps = float(num) / float(den)
    except (ValueError, ZeroDivisionError):
        pass

    duration = float(data.get("format", {}).get("duration", 0.0) or 0.0)

    return MediaInfo(
        path=path,
        duration=duration,
        width=width,
        height=height,
        fps=round(fps, 3),
        has_audio=audio is not None,
    )


def extract_wav(src: Path, dst: Path, sample_rate: int = 16000) -> Path:
    """전사용 16kHz 모노 wav를 뽑습니다."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    if _use_av():
        return _av_extract_wav(src, dst, sample_rate)
    res = _run([
        "ffmpeg", "-y", "-v", "error", "-i", str(src),
        "-vn", "-ac", "1", "-ar", str(sample_rate), "-c:a", "pcm_s16le",
        str(dst),
    ])
    if res.returncode != 0:
        raise RuntimeError(
            f"'{src.name}' 에서 소리를 꺼내지 못했습니다. 다른 형식으로 내보낸 뒤 다시 시도해 주세요."
        )
    return dst


_SIL_START = re.compile(r"silence_start:\s*(-?[\d.]+)")
_SIL_END = re.compile(r"silence_end:\s*(-?[\d.]+)")


def detect_silence(
    wav: Path, threshold_db: float = -34.0, min_duration: float = 0.3
) -> List[Tuple[float, float]]:
    """ffmpeg silencedetect 로 (시작, 끝) 무음 구간 목록을 얻습니다.

    detect.find_nonspeech_cuts() 의 보완용입니다: whisper의 단어 타임스탬프는
    실제로 조용한 구간도 이전/다음 단어에 넉넉하게 걸쳐 보고하는 경우가 있어
    (그 결과, 진짜 침묵인데도 "말이 이어지는 중"으로 판단됨), 단어 인식만으로는
    못 잡는 침묵이 남는다. dB 기준으로 한 번 더 훑어 그 틈을 메운다.
    """
    if _use_av():
        return _np_detect_silence(wav, threshold_db, min_duration)
    res = _run([
        "ffmpeg", "-v", "info", "-i", str(wav),
        "-af", f"silencedetect=noise={threshold_db}dB:d={min_duration}",
        "-f", "null", "-",
    ])
    # silencedetect 결과는 stderr로 나옵니다
    log = res.stderr or ""

    spans: List[Tuple[float, float]] = []
    pending: float | None = None
    for line in log.splitlines():
        m = _SIL_START.search(line)
        if m:
            pending = max(0.0, float(m.group(1)))
            continue
        m = _SIL_END.search(line)
        if m and pending is not None:
            end = float(m.group(1))
            if end > pending:
                spans.append((pending, end))
            pending = None

    if pending is not None:  # 파일 끝까지 무음인 경우
        total = duration_of(wav)
        if total > pending:
            spans.append((pending, total))

    return spans


def duration_of(path: Path) -> float:
    """영상/오디오 무관하게 길이(초)만 읽습니다."""
    if _use_av():
        return _av_duration(path)
    res = _run([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=nw=1:nk=1", str(path),
    ])
    try:
        return float(res.stdout.strip())
    except (TypeError, ValueError):
        return 0.0


# ---------------------------------------------------------------- PyAV 방식

def _open_av(path: Path):
    import av

    try:
        return av.open(str(path))
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(
            f"'{path.name}' 을 열지 못했습니다. 파일이 손상됐거나 지원하지 않는 형식입니다."
        ) from exc


def _av_probe(path: Path) -> MediaInfo:
    with _open_av(path) as c:
        video = next(iter(c.streams.video), None)
        if video is None:
            raise RuntimeError(f"'{path.name}' 에는 영상이 들어 있지 않습니다.")
        has_audio = bool(c.streams.audio)
        cc = video.codec_context
        width, height = int(cc.width or 0), int(cc.height or 0)

        rotation = 0
        try:  # 회전 메타데이터: 예전 방식 태그, 또는 첫 프레임의 회전 값
            rotation = abs(int(float(video.metadata.get("rotate", 0)))) % 180
        except (TypeError, ValueError):
            pass
        if not rotation:
            try:
                frame = next(c.decode(video=0))
                rotation = abs(int(getattr(frame, "rotation", 0) or 0)) % 180
                if not width:
                    width, height = frame.width, frame.height
            except Exception:  # noqa: BLE001
                pass
        if rotation == 90:
            width, height = height, width

        fps = 30.0
        rate = video.average_rate or video.guessed_rate or video.base_rate
        if rate:
            try:
                fps = float(rate) or 30.0
            except (TypeError, ZeroDivisionError):
                pass

        if c.duration:
            duration = float(c.duration) / 1_000_000  # av.time_base
        elif video.duration and video.time_base:
            duration = float(video.duration * video.time_base)
        else:
            duration = 0.0

    return MediaInfo(path=path, duration=duration, width=width, height=height,
                     fps=round(fps, 3), has_audio=has_audio)


def _av_extract_wav(src: Path, dst: Path, sample_rate: int) -> Path:
    import wave

    import av
    import numpy as np

    try:
        with _open_av(src) as c:
            if not c.streams.audio:
                raise RuntimeError("no audio")
            stream = c.streams.audio[0]
            resampler = av.AudioResampler(format="s16", layout="mono", rate=sample_rate)
            with wave.open(str(dst), "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(sample_rate)

                def write(frames):
                    for f in frames or []:
                        w.writeframes(np.ascontiguousarray(f.to_ndarray().reshape(-1), dtype="<i2").tobytes())

                for frame in c.decode(stream):
                    write(resampler.resample(frame))
                write(resampler.resample(None))  # 남은 샘플 비우기
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(
            f"'{src.name}' 에서 소리를 꺼내지 못했습니다. 다른 형식으로 내보낸 뒤 다시 시도해 주세요."
        ) from exc
    return dst


def _read_pcm16(wav: Path):
    import wave

    import numpy as np

    with wave.open(str(wav), "rb") as w:
        sr, ch = w.getframerate(), w.getnchannels()
        data = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2")
    if ch > 1:
        data = data.reshape(-1, ch)
    else:
        data = data.reshape(-1, 1)
    return data, sr


def _np_detect_silence(wav: Path, threshold_db: float, min_duration: float) -> List[Tuple[float, float]]:
    """ffmpeg silencedetect 와 같은 기준: 모든 채널의 샘플 크기가 문턱보다 작은 구간이
    min_duration 이상 이어지면 무음."""
    import numpy as np

    data, sr = _read_pcm16(wav)
    if not len(data):
        return []
    thr = (10 ** (threshold_db / 20.0)) * 32768.0
    silent = np.all(np.abs(data.astype(np.int32)) < thr, axis=1).astype(np.int8)
    edges = np.diff(np.concatenate(([0], silent, [0])))
    starts = np.flatnonzero(edges == 1)
    ends = np.flatnonzero(edges == -1)
    need = int(round(min_duration * sr))
    return [(round(float(s) / sr, 6), round(float(e) / sr, 6)) for s, e in zip(starts, ends) if e - s >= need]


def _av_duration(path: Path) -> float:
    if path.suffix.lower() == ".wav":
        try:
            data, sr = _read_pcm16(path)
            return len(data) / float(sr)
        except Exception:  # noqa: BLE001
            pass
    try:
        with _open_av(path) as c:
            return float(c.duration) / 1_000_000 if c.duration else 0.0
    except RuntimeError:
        return 0.0
