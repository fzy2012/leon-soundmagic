"""Audio helpers shared by leon-soundmagic scripts.

Only numpy, scipy and the ffmpeg/ffprobe binaries are required. Every
buffer is float32 stereo at 48 kHz with shape (frames, 2).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import numpy as np

SR = 48_000


def need(binary: str) -> str:
    path = shutil.which(binary)
    if not path:
        raise SystemExit(f"{binary} not found on PATH")
    return path


def run(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, check=True, capture_output=True, **kw)


def probe(path: str | Path) -> dict:
    out = run([need("ffprobe"), "-v", "error", "-show_format", "-show_streams",
               "-of", "json", str(path)]).stdout
    return json.loads(out)


def video_info(path: str | Path) -> dict:
    """Duration of the first video stream (falls back to container), fps, audio presence."""
    data = probe(path)
    video = next((s for s in data["streams"] if s["codec_type"] == "video"), None)
    audio = [s for s in data["streams"] if s["codec_type"] == "audio"]
    if video is None:
        raise SystemExit(f"no video stream in {path}")
    duration = float(video.get("duration") or data["format"]["duration"])
    num, den = (video.get("avg_frame_rate") or video.get("r_frame_rate") or "0/1").split("/")
    fps = float(num) / float(den) if float(den) else 0.0
    return {
        "duration": duration,
        "fps": round(fps, 3),
        "width": video.get("width"),
        "height": video.get("height"),
        "audio_streams": len(audio),
    }


def decode(path: str | Path, start: float | None = None, duration: float | None = None,
           stream: str = "a:0") -> np.ndarray:
    """Decode any audio/video file to float32 stereo 48 kHz."""
    cmd = [need("ffmpeg"), "-v", "error"]
    if start is not None and start > 0:
        cmd += ["-ss", f"{start:.6f}"]
    cmd += ["-i", str(path)]
    if duration is not None:
        cmd += ["-t", f"{duration:.6f}"]
    cmd += ["-map", f"0:{stream}", "-vn", "-ac", "2", "-ar", str(SR), "-f", "f32le", "-"]
    raw = run(cmd).stdout
    return np.frombuffer(raw, dtype="<f4").reshape(-1, 2).copy()


def fit(buf: np.ndarray, frames: int) -> np.ndarray:
    if len(buf) >= frames:
        return buf[:frames]
    return np.vstack([buf, np.zeros((frames - len(buf), 2), dtype=np.float32)])


def write_wav(path: str | Path, buf: np.ndarray, bits: int = 24) -> None:
    """Write via ffmpeg so 24-bit PCM is available without extra Python packages."""
    codec = {16: "pcm_s16le", 24: "pcm_s24le", 32: "pcm_f32le"}[bits]
    cmd = [need("ffmpeg"), "-v", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "2",
           "-i", "-", "-c:a", codec, str(path)]
    subprocess.run(cmd, input=np.ascontiguousarray(buf, dtype="<f4").tobytes(), check=True)


def loudness(buf: np.ndarray) -> dict:
    """Integrated loudness (LUFS) and true peak (dBTP) via ffmpeg loudnorm analysis."""
    with tempfile.TemporaryDirectory() as tmp:
        wav = Path(tmp) / "m.wav"
        write_wav(wav, buf, bits=32)
        return loudness_file(wav)


def loudness_file(path: str | Path) -> dict:
    proc = subprocess.run(
        [need("ffmpeg"), "-hide_banner", "-nostats", "-i", str(path), "-map", "0:a:0",
         "-af", "loudnorm=I=-14:TP=-1:LRA=11:print_format=json", "-f", "null", "-"],
        capture_output=True, text=True, check=True)
    match = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", proc.stderr, re.S)
    if not match:
        raise RuntimeError("could not read loudnorm measurement")
    data = json.loads(match.group(0))
    def num(key):
        try:
            return float(data[key])
        except (KeyError, ValueError):
            return float("-inf")
    return {"lufs": num("input_i"), "true_peak_dbtp": num("input_tp"), "lra": num("input_lra")}


def db(x: float) -> float:
    return 10 ** (x / 20)


def true_peak_limit(buf: np.ndarray, ceiling_dbtp: float) -> np.ndarray:
    """Oversampled brickwall limiting with ffmpeg alimiter (4x), back to 48 kHz."""
    limit = db(ceiling_dbtp - 0.3)
    with tempfile.TemporaryDirectory() as tmp:
        src, dst = Path(tmp) / "in.wav", Path(tmp) / "out.wav"
        write_wav(src, buf, bits=32)
        af = (f"aresample={SR * 4},alimiter=limit={limit:.6f}:attack=1:release=60:"
              f"level=0:latency=1,aresample={SR}")
        run([need("ffmpeg"), "-v", "error", "-y", "-i", str(src), "-af", af,
             "-c:a", "pcm_f32le", str(dst)])
        out = decode(dst)
    return fit(out, len(buf))


def nonsilent(buf: np.ndarray, threshold_db: float = -40.0, min_gap: float = 0.25,
              min_len: float = 0.03, hop: float = 0.005, relative: bool = True) -> list[dict]:
    """Regions whose short-term level exceeds threshold (relative to the loudest block)."""
    mono = np.abs(buf).max(axis=1) if buf.ndim == 2 else np.abs(buf)
    h = max(1, int(hop * SR))
    n = len(mono) // h
    if n == 0:
        return []
    env = mono[: n * h].reshape(n, h).max(axis=1)
    env_db = 20 * np.log10(np.maximum(env, 1e-9))
    ref = env_db.max() if relative else 0.0
    active = env_db > ref + threshold_db
    regions, start = [], None
    for i, on in enumerate(active):
        if on and start is None:
            start = i
        elif not on and start is not None:
            regions.append([start, i])
            start = None
    if start is not None:
        regions.append([start, n])
    merged = []
    gap = int(min_gap / hop)
    for r in regions:
        if merged and r[0] - merged[-1][1] <= gap:
            merged[-1][1] = r[1]
        else:
            merged.append(r)
    out = []
    for a, b in merged:
        if (b - a) * hop < min_len:
            continue
        seg = env[a:b]
        k = int(seg.argmax())
        out.append({
            "start": round(a * hop, 3),
            "end": round(b * hop, 3),
            "peak_sec": round((a + k) * hop, 3),
            "peak_db": round(float(20 * np.log10(max(seg[k], 1e-9))), 1),
        })
    return out


def peak_offset(buf: np.ndarray, smooth_ms: float = 4.0) -> float:
    """Seconds from the start of buf to its perceived peak (max of a short RMS envelope)."""
    mono = np.abs(buf).mean(axis=1) if buf.ndim == 2 else np.abs(buf)
    w = max(1, int(smooth_ms * 0.001 * SR))
    env = np.convolve(mono ** 2, np.ones(w) / w, mode="same")
    return float(env.argmax()) / SR


def fade(buf: np.ndarray, fade_in: float, fade_out: float) -> np.ndarray:
    out = buf.copy()
    n = len(out)
    fi = min(n, int(fade_in * SR))
    fo = min(n, int(fade_out * SR))
    if fi > 0:
        out[:fi] *= np.linspace(0, 1, fi, dtype=np.float32)[:, None]
    if fo > 0:
        out[n - fo:] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None]
    return out


def pan(buf: np.ndarray, position: float) -> np.ndarray:
    """Constant-power pan for a stereo buffer, position in -1..1."""
    if not position:
        return buf
    p = max(-1.0, min(1.0, position))
    angle = (p + 1) * np.pi / 4
    mono = buf.mean(axis=1)
    return np.stack([mono * np.cos(angle), mono * np.sin(angle)], axis=1).astype(np.float32) * np.sqrt(2)


def place(bus: np.ndarray, clip: np.ndarray, at_sec: float, gain: float = 1.0) -> None:
    start = int(round(at_sec * SR))
    a, b = max(0, start), min(len(bus), start + len(clip))
    if b <= a:
        return
    bus[a:b] += clip[a - start:b - start] * gain


def env_path(name: str) -> str | None:
    value = os.environ.get(name)
    return value or None
