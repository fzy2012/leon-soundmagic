#!/usr/bin/env python3
"""Analyze a target video: duration, fps, hard cuts and audio activity.

Writes JSON used to plan the cue sheet. Cuts come from ffmpeg scene scores and
are candidates only: confirm each one by looking at the frames.

  python3 analyze_video.py target.mp4 --out video.json [--scene 0.3]
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audio_io as aio  # noqa: E402


def scene_cuts(path: str, threshold: float) -> list[dict]:
    proc = subprocess.run(
        [aio.need("ffmpeg"), "-hide_banner", "-nostats", "-i", path, "-map", "0:v:0",
         "-vf", f"select='gt(scene,{threshold})',metadata=print", "-f", "null", "-"],
        capture_output=True, text=True, check=True)
    cuts, pts = [], None
    for line in proc.stderr.splitlines():
        m = re.search(r"pts_time:([\d.]+)", line)
        if m:
            pts = float(m.group(1))
        m = re.search(r"lavfi\.scene_score=([\d.]+)", line)
        if m and pts is not None:
            cuts.append({"sec": round(pts, 3), "score": round(float(m.group(1)), 3)})
            pts = None
    return cuts


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("video")
    ap.add_argument("--out", required=True)
    ap.add_argument("--scene", type=float, default=0.3, help="scene-change threshold 0..1 (default 0.3)")
    ap.add_argument("--speech-threshold", type=float, default=-35.0,
                    help="activity threshold in dB below the loudest block (default -35)")
    args = ap.parse_args()

    info = aio.video_info(args.video)
    result = {"video": str(Path(args.video).resolve()), **info,
              "frames_48k": round(info["duration"] * aio.SR)}
    result["cuts"] = scene_cuts(args.video, args.scene)
    if info["audio_streams"]:
        audio = aio.decode(args.video)
        level = aio.loudness(audio)
        result["audio"] = {
            **level,
            "activity": aio.nonsilent(audio, threshold_db=args.speech_threshold, min_gap=0.35, min_len=0.15),
            "note": "activity = any sound, not only speech; check by listening or a transcript",
        }
    else:
        result["audio"] = None
    Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print(f"{info['duration']:.3f}s · {info['fps']} fps · {len(result['cuts'])} cut candidates"
          f" · audio streams: {info['audio_streams']} → {args.out}")


if __name__ == "__main__":
    main()
