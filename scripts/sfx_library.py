#!/usr/bin/env python3
"""Search a local recorded-SFX library (Sonniss GDC bundle or any folder of WAVs).

The library is optional. Without it, use the built-in synth engines instead.

  python3 sfx_library.py search 纸 翻页 --limit 15
  python3 sfx_library.py search whoosh impact --pack "Cinematic Sound Design"
  python3 sfx_library.py takes "sonniss:Pack/File.wav" [--threshold -40]
  python3 sfx_library.py preview "sonniss:Pack/File.wav" 12.30 13.10 --out take.wav
  python3 sfx_library.py index      # rebuild the cached file list

Library root: --root, else $LEON_SFX_LIBRARY, else "sfx_library" in the skill's
config.json, else "sfx_library" in ~/.config/leon-soundmagic/config.json. Paths
written as "sonniss:<relative path>" are resolved against that root, so cue
sheets do not hard-code a mount point.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audio_io as aio  # noqa: E402

SKILL_DIR = Path(__file__).resolve().parent.parent
USER_CONFIG = Path.home() / ".config" / "leon-soundmagic" / "config.json"
AUDIO_EXT = {".wav", ".flac", ".aif", ".aiff", ".mp3", ".ogg", ".m4a"}

# Chinese search words → English terms used in library file names (UCS style).
ZH = {
    "点击": ["click", "button", "tap"], "按钮": ["button", "click"], "界面": ["ui", "interface", "menu"],
    "提示": ["notification", "alert", "chime", "ui"], "确认": ["confirm", "accept", "positive"],
    "错误": ["error", "negative", "deny", "fail"], "叮": ["ding", "chime", "bell"],
    "转场": ["transition", "whoosh", "swish"], "嗖": ["whoosh", "swish", "swoosh"],
    "飞过": ["whoosh", "pass", "by", "fly"], "冲击": ["impact", "hit", "boom"],
    "撞击": ["impact", "hit", "crash"], "重击": ["impact", "heavy", "hit", "slam"],
    "低音": ["bass", "sub", "drop", "boom"], "下坠": ["drop", "downer", "fall"],
    "上升": ["riser", "rise", "build"], "蓄力": ["riser", "charge", "build"],
    "爆炸": ["explosion", "blast", "boom"], "故障": ["glitch", "malfunction", "digital"],
    "科技": ["tech", "sci", "fi", "digital", "computer"], "数据": ["data", "digital", "computer"],
    "纸": ["paper"], "翻页": ["page", "turn", "paper", "book"], "书": ["book", "page"],
    "打字": ["typing", "keyboard", "typewriter"], "键盘": ["keyboard", "typing"],
    "打字机": ["typewriter"], "鼠标": ["mouse", "click"], "相机": ["camera", "shutter"],
    "快门": ["shutter", "camera"], "钟": ["clock", "tick"], "滴答": ["tick", "clock"],
    "电话": ["telephone", "phone", "ring"], "门": ["door"], "脚步": ["footstep", "steps", "walk"],
    "人群": ["crowd", "walla"], "掌声": ["applause", "clap"], "欢呼": ["cheer", "crowd"],
    "笑": ["laugh"], "心跳": ["heartbeat", "heart"], "呼吸": ["breath", "breathing"],
    "雨": ["rain"], "风": ["wind"], "雷": ["thunder"], "水": ["water"], "火": ["fire"],
    "冰": ["ice"], "玻璃": ["glass"], "金属": ["metal"], "木头": ["wood"], "石头": ["stone", "rock"],
    "布": ["cloth", "fabric"], "汽车": ["car", "vehicle"], "引擎": ["engine"], "火车": ["train"],
    "摩托": ["motorcycle"], "城市": ["city", "urban", "street"], "环境": ["ambience", "ambience", "room tone"],
    "氛围": ["ambience", "drone", "atmosphere"], "恐怖": ["horror", "scary", "haunt", "sinister"],
    "魔法": ["magic", "spell"], "卡通": ["cartoon"], "可爱": ["cartoon", "cute"],
    "硬币": ["coin"], "钱": ["coin", "cash", "money", "register"], "收银": ["cash", "register"],
    "开关": ["switch", "toggle"], "锁": ["lock"], "拉链": ["zipper"], "倒水": ["pour", "water"],
    "音乐盒": ["music box"], "收音机": ["radio"], "警笛": ["siren", "police"], "狗": ["dog"],
}


def config() -> dict:
    merged: dict = {}
    for path in (USER_CONFIG, SKILL_DIR / "config.json"):  # skill-local wins
        if path.exists():
            merged.update(json.loads(path.read_text()))
    return merged


def library_root(cli_root: str | None = None) -> Path:
    root = cli_root or aio.env_path("LEON_SFX_LIBRARY") or config().get("sfx_library")
    if not root:
        raise SystemExit("No SFX library configured. Set LEON_SFX_LIBRARY or add \"sfx_library\" to "
                         f"{USER_CONFIG}. Without a library, use the synth engines and local files.")
    return Path(root)


def resolve(path: str, root: Path | None = None) -> Path:
    if path.startswith("sonniss:"):
        base = root or library_root()
        if not base.exists():
            raise SystemExit(f"SFX library not mounted at {base}. Mount the drive or fix the configured path.")
        return base / path[len("sonniss:"):]
    return Path(path).expanduser()


def index_path() -> Path:
    cache = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "leon-soundmagic"
    cache.mkdir(parents=True, exist_ok=True)
    return cache / "sfx_index.json"


def build_index(root: Path) -> list[str]:
    if not root.exists():
        raise SystemExit(f"SFX library not found at {root}. Mount the drive or fix the configured path.")
    files = sorted(
        str(p.relative_to(root)) for p in root.rglob("*")
        if p.suffix.lower() in AUDIO_EXT and not p.name.startswith("._"))
    index_path().write_text(json.dumps({"root": str(root), "files": files}, ensure_ascii=False))
    return files


def load_index(root: Path) -> list[str]:
    path = index_path()
    if path.exists():
        data = json.loads(path.read_text())
        if data.get("root") == str(root):
            return data["files"]
    return build_index(root)


def terms(words: list[str]) -> list[list[str]]:
    """Each query word becomes a group of alternatives; a file must match every group."""
    groups = []
    for w in words:
        w = w.strip().lower()
        if not w:
            continue
        groups.append(ZH.get(w, [w]))
    return groups


def score(rel: str, groups: list[list[str]]) -> int:
    hay = re.sub(r"[_\-./,()]+", " ", rel.lower())
    total = 0
    for alts in groups:
        best = 0
        for t in alts:
            if re.search(rf"\b{re.escape(t)}", hay):
                best = max(best, 3 if re.search(rf"\b{re.escape(t)}\b", hay) else 2)
            elif t in hay:
                best = max(best, 1)
        if best == 0:
            return 0
        total += best
    return total


def cmd_search(args) -> None:
    root = library_root(args.root)
    files = load_index(root)
    groups = terms(args.words)
    hits = []
    for rel in files:
        if args.pack and args.pack.lower() not in rel.split("/")[0].lower():
            continue
        s = score(rel, groups)
        if s:
            hits.append((s, rel))
    hits.sort(key=lambda x: (-x[0], x[1]))
    out = []
    for s, rel in hits[: args.limit]:
        entry = {"path": f"sonniss:{rel}", "pack": rel.split("/")[0], "score": s}
        if args.info:
            try:
                entry["duration"] = round(float(aio.probe(root / rel)["format"]["duration"]), 2)
            except Exception:  # noqa: BLE001 - info is best effort
                pass
        out.append(entry)
    print(json.dumps({"query": args.words, "expanded": groups, "matches": len(hits), "results": out},
                     ensure_ascii=False, indent=2))


def cmd_takes(args) -> None:
    path = resolve(args.file, library_root(args.root))
    buf = aio.decode(path, duration=args.max_sec)
    regions = aio.nonsilent(buf, threshold_db=args.threshold, min_gap=args.gap, min_len=0.02)
    print(json.dumps({"file": args.file, "decoded_sec": round(len(buf) / aio.SR, 2), "takes": regions},
                     ensure_ascii=False, indent=2))


def cmd_preview(args) -> None:
    path = resolve(args.file, library_root(args.root))
    buf = aio.decode(path, start=args.start, duration=args.end - args.start)
    aio.write_wav(args.out, aio.fade(buf, 0.003, 0.02))
    print(json.dumps({"out": args.out, "sec": round(len(buf) / aio.SR, 3),
                      "peak_offset_sec": round(aio.peak_offset(buf), 3)}))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", help="library root (overrides env/config)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("search")
    s.add_argument("words", nargs="+")
    s.add_argument("--pack", help="limit to packs whose name contains this text")
    s.add_argument("--limit", type=int, default=20)
    s.add_argument("--info", action="store_true", help="add file durations (slower over a network share)")
    s.set_defaults(fn=cmd_search)
    t = sub.add_parser("takes", help="list separate sounds inside a long multi-take recording")
    t.add_argument("file")
    t.add_argument("--threshold", type=float, default=-40.0, help="dB below the loudest take")
    t.add_argument("--gap", type=float, default=0.25, help="merge takes closer than this (s)")
    t.add_argument("--max-sec", type=float, default=600.0, help="decode at most this many seconds")
    t.set_defaults(fn=cmd_takes)
    p = sub.add_parser("preview", help="export one take to a WAV for listening or earshot")
    p.add_argument("file")
    p.add_argument("start", type=float)
    p.add_argument("end", type=float)
    p.add_argument("--out", required=True)
    p.set_defaults(fn=cmd_preview)
    i = sub.add_parser("index", help="rebuild the cached file list")
    i.set_defaults(fn=lambda a: print(f"{len(build_index(library_root(a.root)))} files indexed"))
    args = ap.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
