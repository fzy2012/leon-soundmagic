#!/usr/bin/env python3
"""Build the soundtrack for one video from a cue sheet and mux it into the MP4.

  python3 build.py cues.json [--force]

Buses (each optional):
  voice   – the target video's own audio (dialogue, ambience), kept by default
  synth   – built-in synthesized UI/motion effects (click, type, select, whoosh)
  library – recorded one-shots cut from a local library (e.g. Sonniss), peak-aligned
  music   – an external track (e.g. Lyria), placed whole or re-cut into segments

The mix ducks music (and lightly the effects) under speech, normalizes the
full mix to the target loudness and keeps true peak under the ceiling. See
references/cues.md for every field.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import audio_io as aio  # noqa: E402
import sfx_library  # noqa: E402

SR = aio.SR

MIX_DEFAULTS = {
    "lufs": -14.0,            # full-mix integrated loudness target
    "ceiling_dbtp": -1.0,     # true-peak ceiling (project rule: below -1 dBTP)
    "voice_lufs": -16.0,      # level speech before mixing (only when speech exists)
    "music_lufs_with_speech": -27.0,
    "music_lufs_no_speech": -16.0,
    "duck_db": -8.0,          # extra music reduction while someone speaks
    "fx_duck_db": 0.0,        # effects reduction while someone speaks (0 = keep effects audible)
    "duck_attack": 0.18,      # ramp before speech starts (s)
    "duck_release": 0.45,     # ramp after speech ends (s)
    "synth_gain_db": 0.0,
    "library_gain_db": -4.0,
}


def rel(base: Path, value: str) -> str:
    if value.startswith("sonniss:"):
        return value
    p = Path(value).expanduser()
    return str(p if p.is_absolute() else (base / p).resolve())


def load_source(path: str, start: float | None = None, duration: float | None = None) -> np.ndarray:
    return aio.decode(sfx_library.resolve(path), start=start, duration=duration)


def duck_envelope(frames: int, regions: list[dict], depth_db: float, attack: float, release: float) -> np.ndarray:
    """Per-sample gain: 1.0 outside speech, depth inside, linear ramps at the edges."""
    g_db = np.zeros(frames, dtype=np.float32)
    if not regions or depth_db == 0:
        return np.ones((frames, 1), dtype=np.float32)
    t = np.arange(frames, dtype=np.float32) / SR
    for r in regions:
        a, b = float(r["start"]), float(r["end"])
        shape = np.zeros(frames, dtype=np.float32)
        shape[(t >= a) & (t <= b)] = 1.0
        if attack > 0:
            m = (t >= a - attack) & (t < a)
            shape[m] = np.maximum(shape[m], (t[m] - (a - attack)) / attack)
        if release > 0:
            m = (t > b) & (t <= b + release)
            shape[m] = np.maximum(shape[m], 1 - (t[m] - b) / release)
        g_db = np.minimum(g_db, shape * depth_db)
    return (10 ** (g_db / 20)).astype(np.float32)[:, None]


def level_to(buf: np.ndarray, target_lufs: float) -> tuple[np.ndarray, dict]:
    if not np.any(buf):
        return buf, {"lufs": None}
    m = aio.loudness(buf)
    if not np.isfinite(m["lufs"]):
        return buf, m
    gain = target_lufs - m["lufs"]
    return buf * aio.db(gain), {**m, "applied_gain_db": round(gain, 2)}


def render_synth(spec: dict, duration: float, out_dir: Path) -> tuple[np.ndarray, dict]:
    timeline = {"duration_sec": round(duration, 6), "seed": spec.get("seed", 42), "actions": spec["actions"]}
    if spec.get("profile"):
        timeline["profile"] = spec["profile"]
    tl_path = out_dir / "synth.actions.json"
    wav = out_dir / "synth.raw.wav"
    tl_path.write_text(json.dumps(timeline, ensure_ascii=False, indent=2))
    proc = subprocess.run([sys.executable, str(HERE / "render_sfx.py"), str(tl_path), "--out", str(wav)],
                          capture_output=True, text=True)
    if proc.returncode:
        raise SystemExit(f"synth render failed:\n{proc.stdout}\n{proc.stderr}")
    cues_path = wav.with_suffix(".cues.json")
    cues = json.loads(cues_path.read_text()) if cues_path.exists() else {}
    buf = aio.decode(wav)
    wav.unlink()
    return buf, {"log": proc.stdout.strip(), "warnings": cues.get("warnings", []),
                 "engine_summary": cues.get("engine_summary"), "cue_sheet": cues_path.name}


def render_library(items: list[dict], base: Path, frames: int) -> tuple[np.ndarray, list[dict]]:
    bus = np.zeros((frames, 2), dtype=np.float32)
    log = []
    for i, it in enumerate(items):
        src = rel(base, it["file"])
        s0 = float(it.get("src_start", 0.0))
        s1 = it.get("src_end")
        clip = load_source(src, start=s0, duration=None if s1 is None else float(s1) - s0)
        if not len(clip):
            raise SystemExit(f"library[{i}] decoded no audio: {src} {s0}-{s1}")
        clip = aio.fade(clip, float(it.get("fade_in", 0.003)), float(it.get("fade_out", 0.03)))
        clip = aio.pan(clip, float(it.get("pan", 0.0)))
        align = it.get("align", "peak")
        offset = aio.peak_offset(clip) if align == "peak" else 0.0
        at = float(it["at_sec"])
        start = at - offset
        aio.place(bus, clip, start, aio.db(float(it.get("gain_db", 0.0))))
        log.append({"i": i, "label": it.get("label"), "file": it["file"], "src": [s0, s1],
                    "at_sec": at, "align": align, "start_sec": round(start, 3),
                    "peak_offset_sec": round(offset, 3), "len_sec": round(len(clip) / SR, 3),
                    "gain_db": it.get("gain_db", 0.0)})
    return bus, log


def render_music(spec: dict, base: Path, frames: int, duration: float) -> tuple[np.ndarray, dict]:
    src = rel(base, spec["file"])
    full = load_source(src)
    bus = np.zeros((frames, 2), dtype=np.float32)
    xf = float(spec.get("xfade", 0.06))
    segments = spec.get("segments") or [{"src_start": float(spec.get("src_start", 0.0)),
                                         "at_sec": float(spec.get("at_sec", 0.0))}]
    placed = []
    for seg in segments:
        a = int(round(float(seg.get("src_start", 0.0)) * SR))
        end = seg.get("src_end")
        b = len(full) if end is None else int(round(float(end) * SR))
        clip = full[a:b]
        at = float(seg.get("at_sec", 0.0))
        room = frames - int(round(at * SR))
        clip = clip[:max(0, room)]
        if len(segments) > 1:
            clip = aio.fade(clip, xf if placed else 0.0, xf)
        aio.place(bus, clip, at, aio.db(float(seg.get("gain_db", 0.0))))
        placed.append({"src_start": a / SR, "src_end": round((a + len(clip)) / SR, 3), "at_sec": at})
    # Global bookends: fade in from the first entry, fade out at the video end.
    first = int(round(min(p["at_sec"] for p in placed) * SR))
    fi = int(float(spec.get("fade_in", 0.0)) * SR)
    if fi:
        bus[first:first + fi] *= np.linspace(0, 1, min(fi, frames - first), dtype=np.float32)[:, None]
    fo = int(float(spec.get("fade_out", 1.5)) * SR)
    end_at = int(round(float(spec.get("end_at_sec", duration)) * SR))
    end_at = min(end_at, frames)
    if fo:
        a = max(0, end_at - fo)
        bus[a:end_at] *= np.linspace(1, 0, end_at - a, dtype=np.float32)[:, None]
    bus[end_at:] = 0
    return bus, {"file": spec["file"], "segments": placed, "source_sec": round(len(full) / SR, 3),
                 "fade_out_sec": fo / SR, "end_at_sec": end_at / SR}


def mux(video: str, wav: Path, out: Path) -> None:
    aio.run([aio.need("ffmpeg"), "-v", "error", "-y", "-i", video, "-i", str(wav),
             "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-b:a", "256k",
             "-movflags", "+faststart", str(out)])


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cues", help="cue sheet JSON")
    ap.add_argument("--force", action="store_true", help="replace an existing output directory")
    ap.add_argument("--no-video", action="store_true", help="write audio only, skip the MP4")
    args = ap.parse_args()

    cues_path = Path(args.cues).resolve()
    base = cues_path.parent
    spec = json.loads(cues_path.read_text())
    video = rel(base, spec["video"])
    out_dir = Path(rel(base, spec.get("out_dir", "out")))
    # Check every source before touching the output directory.
    sources = [it["file"] for it in spec.get("library", [])]
    if spec.get("music"):
        sources.append(spec["music"]["file"])
    missing = [s for s in sources if not sfx_library.resolve(rel(base, s)).exists()]
    if missing:
        raise SystemExit("missing source files:\n  " + "\n  ".join(missing))
    if out_dir.exists():
        if not args.force:
            raise SystemExit(f"{out_dir} exists; pass --force or choose a new out_dir (keeps earlier versions safe)")
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)

    mix = {**MIX_DEFAULTS, **spec.get("mix", {})}
    info = aio.video_info(video)
    duration = info["duration"]
    frames = round(duration * SR)
    warnings: list[str] = []
    report: dict = {"video": video, "video_info": info, "frames": frames, "mix": mix}

    # Voice bus: the target's own sound.
    voice_spec = spec.get("voice", {})
    voice = np.zeros((frames, 2), dtype=np.float32)
    speech: list[dict] = []
    keep = info["audio_streams"] and voice_spec.get("keep", True)
    original = aio.fit(aio.decode(video), frames) if keep else np.zeros((frames, 2), dtype=np.float32)
    if info["audio_streams"] and not keep:
        warnings.append("voice.keep=false: the video's original audio was discarded")
    # Optional external voiceover (e.g. Volcano Engine TTS), placed at voice.at_sec.
    voiceover = np.zeros((frames, 2), dtype=np.float32)
    if voice_spec.get("file"):
        vo = load_source(rel(base, voice_spec["file"]))
        aio.place(voiceover, vo, float(voice_spec.get("at_sec", 0.0)))
        report["voiceover"] = {"file": voice_spec["file"], "at_sec": voice_spec.get("at_sec", 0.0),
                               "len_sec": round(len(vo) / SR, 3)}
        if (float(voice_spec.get("at_sec", 0.0)) * SR + len(vo)) > frames:
            warnings.append("voiceover runs past the end of the video and was cut")
        if keep and np.any(original):
            warnings.append("both the original audio and a voiceover are kept; set voice.keep=false "
                            "if the original sound should not play under the voiceover")
    if np.any(original) or np.any(voiceover):
        sp = voice_spec.get("speech", "auto")
        if sp == "auto":
            # Detect on the voiceover alone when there is one: it is clean speech.
            src = voiceover if np.any(voiceover) else original
            speech = aio.nonsilent(src, threshold_db=-35.0, min_gap=0.35, min_len=0.15)
            if speech and not np.any(voiceover):
                warnings.append("speech regions were detected automatically from audio activity; "
                                "confirm them, or pass voice.speech explicitly")
        else:
            speech = list(sp)
        voice = original + voiceover
        if speech and voice_spec.get("level", True):
            voice, m = level_to(voice, float(mix["voice_lufs"]))
            report["voice_level"] = m
        voice *= aio.db(float(voice_spec.get("gain_db", 0.0)))
    report["speech"] = speech

    # Synth bus.
    synth = np.zeros((frames, 2), dtype=np.float32)
    if spec.get("synth", {}).get("actions"):
        synth, report["synth"] = render_synth(spec["synth"], duration, out_dir)
        synth = aio.fit(synth, frames) * aio.db(float(mix["synth_gain_db"]))
        warnings += [f"synth: {w}" for w in report["synth"]["warnings"]]

    # Library bus.
    library = np.zeros((frames, 2), dtype=np.float32)
    if spec.get("library"):
        library, report["library"] = render_library(spec["library"], base, frames)
        library *= aio.db(float(mix["library_gain_db"]))

    # Music bus.
    music = np.zeros((frames, 2), dtype=np.float32)
    if spec.get("music"):
        music, report["music"] = render_music(spec["music"], base, frames, duration)
        target = mix["music_lufs_with_speech"] if speech else mix["music_lufs_no_speech"]
        music, m = level_to(music, float(target))
        report["music"]["level"] = m
        music *= aio.db(float(spec["music"].get("gain_db", 0.0)))

    # Ducking under speech.
    duck_m = duck_envelope(frames, speech, float(mix["duck_db"]), float(mix["duck_attack"]), float(mix["duck_release"]))
    duck_f = duck_envelope(frames, speech, float(mix["fx_duck_db"]), float(mix["duck_attack"]), float(mix["duck_release"]))
    music *= duck_m
    fx = (synth + library) * duck_f

    full = voice + music + fx
    pre = aio.loudness(full)
    gain = float(mix["lufs"]) - pre["lufs"] if np.isfinite(pre["lufs"]) else 0.0
    stems = {"voice": voice, "music": music, "fx": fx}
    full *= aio.db(gain)
    for k in stems:
        stems[k] = stems[k] * aio.db(gain)
    mid = aio.loudness(full)
    limited = False
    if mid["true_peak_dbtp"] > float(mix["ceiling_dbtp"]):
        full = aio.true_peak_limit(full, float(mix["ceiling_dbtp"]))
        limited = True
    post = aio.loudness(full)
    report["loudness"] = {"before": pre, "gain_db": round(gain, 2), "after_gain": mid,
                          "limiter_used": limited, "final": post}
    if post["true_peak_dbtp"] > float(mix["ceiling_dbtp"]):
        warnings.append(f"true peak {post['true_peak_dbtp']} dBTP is above the ceiling")
    if abs(post["lufs"] - float(mix["lufs"])) > 1.0:
        warnings.append(f"final loudness {post['lufs']} LUFS is more than 1 LU from target")

    aio.write_wav(out_dir / "full.wav", full)
    for k, v in stems.items():
        if np.any(v):
            aio.write_wav(out_dir / f"{k}.wav", v)

    if not args.no_video:
        mp4 = out_dir / "full.mp4"
        mux(video, out_dir / "full.wav", mp4)
        enc = aio.loudness_file(mp4)
        oinfo = aio.video_info(mp4)
        report["encoded"] = {"file": mp4.name, **enc, "video_duration": oinfo["duration"],
                             "fps": oinfo["fps"]}
        if enc["true_peak_dbtp"] > float(mix["ceiling_dbtp"]):
            warnings.append(f"encoded AAC true peak {enc['true_peak_dbtp']} dBTP exceeds ceiling; "
                            "lower mix.ceiling_dbtp by 0.5 and rebuild")
        if abs(oinfo["duration"] - duration) > 1.5 / max(info["fps"], 1):
            warnings.append(f"output duration {oinfo['duration']} differs from input {duration}")
        dec = subprocess.run([aio.need("ffmpeg"), "-v", "error", "-i", str(mp4), "-f", "null", "-"],
                             capture_output=True, text=True)
        report["encoded"]["decode_errors"] = dec.stderr.strip()[:2000]
        if dec.stderr.strip():
            warnings.append("full decode reported errors; see encoded.decode_errors")

    report["warnings"] = warnings
    report["listening_review"] = "pending: watch and listen to full.mp4 before calling it done"
    (out_dir / "qc.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str))
    shutil.copy(cues_path, out_dir / "cues.used.json")

    fin = report["loudness"]["final"]
    enc = report.get("encoded", {})
    print(f"{out_dir}")
    print(f"  mix {fin['lufs']:.1f} LUFS / {fin['true_peak_dbtp']:.1f} dBTP"
          + (f" · encoded {enc['lufs']:.1f} LUFS / {enc['true_peak_dbtp']:.1f} dBTP" if enc else "")
          + f" · speech regions {len(speech)} · limiter {'on' if limited else 'off'}")
    for w in warnings:
        print(f"  [warn] {w}")


if __name__ == "__main__":
    main()
