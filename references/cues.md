# cue 表字段（cues.json）

所有时间都是**成片里的绝对秒数**。相对路径以 `cues.json` 所在目录为准；音效库文件写成 `sonniss:<库内相对路径>`，由 `sfx_library.py` 解析到实际挂载位置。

```json
{
  "video": "target.mp4",
  "out_dir": "out-v1",
  "voice": { "keep": true, "speech": [{"start": 0.4, "end": 6.2}], "gain_db": 0, "level": true },
  "music": {
    "file": "lyria.m4a",
    "segments": [
      { "src_start": 0.0, "src_end": 15.8, "at_sec": 0.0 },
      { "src_start": 30.0, "at_sec": 15.833 }
    ],
    "fade_in": 0.4, "fade_out": 1.5, "xfade": 0.06, "end_at_sec": 30.0, "gain_db": 0
  },
  "synth": {
    "seed": 42,
    "profile": { "whoosh": { "weight": 60 } },
    "actions": [
      { "action": "match_cut", "at_sec": 5.4, "duration_sec": 0.55, "direction": "ltr", "label": "切镜" },
      { "action": "soft_click", "at_sec": 8.567, "label": "卡片落位" },
      { "action": "select", "peak_at_sec": 23.567, "label": "关键定格" }
    ]
  },
  "library": [
    { "file": "sonniss:Pack/File.wav", "src_start": 12.30, "src_end": 13.10,
      "at_sec": 19.933, "align": "peak", "gain_db": -2, "pan": 0.2,
      "fade_in": 0.003, "fade_out": 0.03, "label": "段落转场" }
  ],
  "mix": { "lufs": -14, "ceiling_dbtp": -1, "duck_db": -8 }
}
```

## voice：原片声音

| 字段 | 默认 | 说明 |
| --- | --- | --- |
| `keep` | `true` | 保留原片第一条音轨。只有确认原片无用声音、或用户明确同意丢弃时才设 `false` |
| `file` | 无 | 外部配音文件（例如火山引擎合成的配音），和原片声音叠在同一条人声轨 |
| `at_sec` | `0` | 外部配音从成片第几秒开始 |
| `speech` | `"auto"` | 人声区间，用于压低音乐。`"auto"` 按音量判断：有外部配音时只看配音，比较准；只有原片声音时背景有声音就不可靠；优先用字幕/转录时间戳写成 `[{start,end}]`。无人声写 `[]` |
| `level` | `true` | 有人声时先把原声拉到 `mix.voice_lufs` |
| `gain_db` | `0` | 整轨微调 |

## music：配乐

| 字段 | 说明 |
| --- | --- |
| `file` | 配乐文件（m4a/mp3/wav 均可），通常是 Lyria 导出的曲子 |
| `segments` | 重剪：每段从源曲 `src_start`–`src_end`（省略到结尾）取出，放到成片 `at_sec`。段间自动做 `xfade` 秒交叉淡化。不写就整首从 0 秒放入 |
| `fade_in` / `fade_out` | 首次入场淡入、在 `end_at_sec`（默认片尾）前淡出，秒 |
| `end_at_sec` | 音乐收住的位置，之后全静音 |
| `gain_db` | 在自动电平之后再微调 |

音乐先按有无人声自动拉到 `music_lufs_with_speech` / `music_lufs_no_speech`，再叠加人声处的压低。

## synth：内置合成器

`actions` 直接沿用合成器的动作格式：`click` `soft_click` `press` `release` `double_click` `typing` `key` `backspace` `enter` `whoosh` `swipe` `match_cut` `reverse_in` `select` `hover` `toggle_on` `toggle_off` `drag_select`。时长、缓动、`peak_at_sec`、`velocity_curve`、声像、音色 `profile` 见 [synth-actions](synth-actions.md)。合成器时间表的总时长由脚本按成片时长自动填写，不用写。

## library：实录音效

| 字段 | 默认 | 说明 |
| --- | --- | --- |
| `file` | 必填 | `sonniss:...` 或任何本地音频路径 |
| `src_start` / `src_end` | 0 / 文件尾 | 从长录音里截哪一段，用 `sfx_library.py takes` 找 |
| `at_sec` | 必填 | 对齐的画面时间 |
| `align` | `"peak"` | `peak`：片段最响处落在 `at_sec`；`start`：片段开头落在 `at_sec`（下坠、起势、氛围铺底） |
| `gain_db` / `pan` | 0 / 0 | 单条音量、声像（-1..1） |
| `fade_in` / `fade_out` | 0.003 / 0.03 | 截取边缘的淡入淡出，防爆音 |

## mix：混音参数

| 字段 | 默认 | 说明 |
| --- | --- | --- |
| `lufs` | -14 | 整体响度目标 |
| `ceiling_dbtp` | -1 | 真峰值上限；超出时用 4 倍过采样限幅 |
| `voice_lufs` | -16 | 人声预电平 |
| `music_lufs_with_speech` / `music_lufs_no_speech` | -27 / -16 | 音乐预电平 |
| `duck_db` / `fx_duck_db` | -8 / 0 | 说话时音乐、音效再压低多少 |
| `duck_attack` / `duck_release` | 0.18 / 0.45 | 压低前后的过渡秒数 |
| `synth_gain_db` / `library_gain_db` | 0 / -4 | 两类音效的总线电平 |
