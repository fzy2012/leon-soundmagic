---
name: leon-soundmagic
description: 给视频配乐、配音效并混音成片：读成片或动画代码找出剪点和关键动作，用内置合成器（点击、打字、选中、转场）、earshot 自带音效库（装了 earshot 时）和本地实录音效库（推荐 Sonniss GDC，可不装）按波峰对齐配音效，把外部配乐（默认 Lyria，可照参考片的风格写提示词）放进来或重剪到剪点，人声处自动压低音乐，统一响度到 -14 LUFS、真峰值低于 -1 dBTP，输出成片和分轨。用户说「配乐」「配音效」「加音效」「声音包装」「给这条片子做声音」「混音」「卡点」时使用；做 HyperFrames、Remotion、GSAP、Three.js 代码动画片要配声音时也用。
---

# leon-soundmagic：配乐 + 音效 + 混音

一条片子一个工作目录，一份 `cues.json` 记录全部声音决定，`scripts/build.py` 一次出成片。改哪里只改 `cues.json` 再重建，旧版本留着。

先读 [cue 表字段](references/cues.md)。按需再读：[代码动画取时间点](references/motion-extraction.md)、[合成器动作表](references/synth-actions.md)、[音效库用法](references/library.md)、[配乐与混音](references/music-and-mix.md)。

依赖只有 Python 3.9+、numpy、scipy、ffmpeg/ffprobe。

## 工作流

### 1. 定输入和声音方案

- 目标片：成片 MP4，或还在本地预览的代码动画（先导出 MP4 再合成，或只交 WAV + 时间表）。
- 保护原素材：在新目录工作，不改原片，`out_dir` 每次用新名字。
- 先问用户要不要配音（项目规则）；有本人原声就保留，`voice.keep` 不关。
- 要合成配音时，按所在项目的配音规则先生成配音文件（煜哥项目：火山引擎，男声优先用本人复刻音色，见视频工作流 AGENTS「三、声音」），再写进 `voice.file` / `voice.at_sec`；只要配音不要原片声音就设 `voice.keep: false`。
- 配乐来源由项目规则决定，默认 Lyria；音乐只当素材接进来，这个技能不调用任何音乐生成服务。
- 用户给了参考片、想要同样的感觉：先按 [music-and-mix](references/music-and-mix.md)「照参考片的风格」分析参考片，把特征写进 Lyria 提示词，拿回曲子再和参考片对比。

### 2. 找时间点

- 成片：`python3 scripts/analyze_video.py target.mp4 --out video.json`，拿时长、帧率、剪点候选、声音活动区间。剪点和活动区间都只是候选，抽帧看画面、听一遍确认。
- 代码动画：按 [motion-extraction](references/motion-extraction.md) 从源码换算每个动作的绝对秒数、缓动和最快帧，不要凭感觉估。
- 有口播时，人声区间最好来自字幕或转录时间戳，写进 `voice.speech`；`"auto"` 只按音量判断，背景有音乐时会整段都算成说话。

### 3. 写 cue 表

每条声音写清：画面上发生什么（`label`）、对齐哪一帧、用什么声音。选音分三层：

- **合成器（`synth`，默认首选）**：界面和动效类动作。基底用 `whoosh` / `click` / `soft_click` / `type`，占约 70%–85%；`select` 系只做高频点睛，占比不超过 25%–30%，不连续堆 3 个以上。规则和参数见 [synth-actions](references/synth-actions.md)。
- **earshot 音效库（`library`，装了 earshot 时）**：earshot 自带一套程序化音效（`sfx_list` 看有哪些），`sfx_render` 按时长、峰值位置（apex）、音高出一条，整片多条用 `kit_render` 读 kit.json 批量出，并给出每条实测的起点、峰值和结束。生成的 wav 写进 `library` cue 的 `file`，峰值已知时 `align: "peak"`。适合合成器没有的冲击、上扬、下坠、氛围铺底。
- **实录音效库（`library`，可选）**：真实世界的声音和更厚的冲击，例如纸张、相机快门、低音下坠、人群、环境、科幻氛围。用 `sfx_library.py search` 找、`takes` 看长录音里每一段的位置、`preview` 导出试听。默认按波峰对齐（`align: "peak"`）；下坠、起势这类声音头比峰更重要时用 `"start"`。没装音效库时跳过这一层，用合成器、earshot 和其他有许可的本地录音。
- **配乐（`music`）**：整首放入，或用 `segments` 把曲子重剪到剪点上（换段、在关键剪点起新段落）。结尾在 `end_at_sec` 处淡出收住。

只给推进叙事、有明确变化的动作配声音；装饰性小动作、密集列表留白。

### 4. 构建

```bash
python3 scripts/build.py cues.json
```

输出到 `out_dir`：`full.mp4`（视频流直接复制、AAC、faststart）、`full.wav`、`music.wav` / `fx.wav` / `voice.wav` 分轨、`qc.json`、合成器时间表。目录已存在会拒绝，确认要覆盖才加 `--force`。

### 5. 检查

1. 看终端和 `qc.json` 的 `warnings`：合成器配比预警、响度偏离、真峰值超标、时长不一致、解码报错，有就先改。
2. 用 earshot `timeline` 对 `fx.wav` 传入 cue 时间，核对每个声音是否落在点上（目标 40 ms 内）；再对 `full.mp4` 看整体响度曲线和突然掉声。
3. 完整看一遍、听一遍成片。没听过就写「待试听」，不写「通过」。抽帧和测量不算验收。

### 6. 交付

交 `full.mp4`、分轨、`cues.json` 和一句话结论；在作品的 DELIVERY 里写用了哪些音效包和文件、配乐来源、检查结果和还没确认的地方。改版只动受影响的 cue，重建后复查改动附近和整体响度。

## 规矩

- 音效库文件只把用到的片段混进成片，不把原始音效文件拷给别人或放进公开仓库。
- 不拿任何音效库素材训练或微调 AI 模型（Sonniss 许可明确禁止）。
- 公开内容不放网址、二维码；来源和许可写在内部 DELIVERY。
- 配乐商用条款、Lyria 等生成音乐的许可，用前按项目规则核对。
