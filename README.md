# Leon-soundmagic

给视频配乐、配音效、混音出片的 Agent Skill。读成片或代码动画找出剪点和关键动作，音效按波峰对齐到画面那一帧，配乐接外部曲子（默认 Lyria）并能重剪到剪点上，有人声时自动给人声让位，最后统一响度、控制真峰值，输出成片和分轨。

> **配合 [Sonniss GDC Game Audio Bundle](https://gdc.sonniss.com/) 使用效果更好，不搭配也行。**
> 内置合成器负责点击、打字、选中、转场这类界面和动效声音；装了 Sonniss 之后，纸张、快门、低音下坠、冲击、环境、人群等真实录音也能直接检索、截取、卡点。没装时其余流程完全一样，只是实录音效要换成你自己有许可的本地文件。

## 它把两个项目的长处放在一起

| 来自 | 拿了什么 | 补了什么 |
| --- | --- | --- |
| [Shouzhuo-SFX-skill](https://github.com/Shouzhuo03/Shouzhuo-SFX-skill) | 四个零依赖合成器（Click / Type / Select / Whoosh），从动画代码取时间点和缓动，波峰对齐，`select` 占比预警 | 它只有合成音色、没有配乐和人声处理 → 加了实录音效库、配乐总线、人声闪避和响度控制 |
| [ReelCue](https://github.com/bmz404/ReelCue) | 整套流程：分析画面 → cue 表 → 分轨 → 人声闪避 → 响度与真峰值 → 成片复核，输出目录不覆盖旧版 | 它用采样拼曲子、依赖较多 → 配乐改为接现成曲子（Lyria 等）并支持按剪点重剪；保留它「先分析参考片的风格再配乐」的做法，分析结果写进 Lyria 提示词；只依赖 numpy、scipy、ffmpeg |

## 快速开始

需要 Python 3.9+、numpy、scipy、ffmpeg/ffprobe。

```bash
# 1. 分析目标片：时长、剪点候选、声音活动
python3 scripts/analyze_video.py my-video.mp4 --out video.json

# 2.（可选）在音效库里找声音
python3 scripts/sfx_library.py search 低音 下坠
python3 scripts/sfx_library.py takes "sonniss:<文件路径>"

# 3. 写 cues.json（参考 examples/cues.example.json），然后构建
python3 scripts/build.py cues.json
```

在支持 Skills 的 Agent 里直接说「用 leon-soundmagic 给这条片子配乐和音效」即可，Agent 会按 [SKILL.md](SKILL.md) 走完整流程。

## 输出

| 文件 | 内容 |
| --- | --- |
| `full.mp4` | 成片：视频流直接复制，AAC 256k，faststart |
| `full.wav` | 全混 48 kHz / 24-bit |
| `music.wav` / `fx.wav` / `voice.wav` | 分轨（已含闪避和总增益，相加约等于全混） |
| `qc.json` | 人声区间、每条音效的实际起点和峰值偏移、配乐分段、响度（前/后/编码后）、预警 |
| `synth.actions.json` / `synth.raw.cues.json` | 合成器的输入和时间表 |

默认目标：-14 LUFS，真峰值 ≤ -1 dBTP，编码后再量一次。

## 接 Sonniss

1. 在浏览器打开 gdc.sonniss.com 下载分包（官方不接受脚本下载），解压到一个固定目录。
2. 新建 `~/.config/leon-soundmagic/config.json`（格式同 `config.example.json`），填 `sfx_library` 路径；或设环境变量 `LEON_SFX_LIBRARY`。
3. `python3 scripts/sfx_library.py index` 建索引。cue 表里写 `sonniss:<库内相对路径>`，换机器只改配置。

Sonniss 许可：可商用、免署名；不能再分发音效文件本身；禁止用于 AI 训练。详见 [references/library.md](references/library.md)。

## 文档

- [SKILL.md](SKILL.md)：Agent 工作流
- [references/cues.md](references/cues.md)：cue 表全部字段
- [references/synth-actions.md](references/synth-actions.md)：合成器动作与参数
- [references/motion-extraction.md](references/motion-extraction.md)：从代码动画取时间点
- [references/library.md](references/library.md)：音效库检索和许可
- [references/music-and-mix.md](references/music-and-mix.md)：配乐剪接和混音

## 许可

本项目代码和文档：MIT。收录的 Shouzhuo-SFX 合成器保留其 MIT 许可，来源见 [NOTICE.md](NOTICE.md)。本项目不含任何音效录音或配乐。
