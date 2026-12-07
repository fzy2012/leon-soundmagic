# 第三方来源

| 来源 | 许可 | 用在哪里 |
| --- | --- | --- |
| [Shouzhuo03/Shouzhuo-SFX-skill](https://github.com/Shouzhuo03/Shouzhuo-SFX-skill)（commit ef09345） | MIT，见 `third_party/LICENSE-Shouzhuo-SFX` | `scripts/render_sfx.py`、`scripts/synth/` 四个合成器原样收录；`references/synth-actions.md`、`references/motion-extraction.md` 原样收录 |
| [bmz404/ReelCue](https://github.com/bmz404/ReelCue)（commit 690ad31） | MIT，见 `third_party/LICENSE-ReelCue` | 未收录代码。工作流（分析→cue 表→分轨→人声闪避→响度与真峰值→成片复核）、「声音波峰对齐动作」和输出目录不覆盖的做法参考了它的说明，混音和检查脚本为重写 |

本项目不包含任何音效库录音或配乐文件。Sonniss GDC Bundle 需用户自行从官方获取，并遵守其许可（可商用、免署名、禁止再分发音效本身、禁止用于 AI 训练）。
