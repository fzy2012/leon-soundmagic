# 实录音效库

## 有没有都能用

- **有 Sonniss GDC（推荐）**：质感更真，覆盖纸张、相机、低音下坠、冲击、界面、科幻、环境、人群等合成器做不出来的声音。
- **没有**：合成器覆盖界面和动效类动作；真实世界的声音用其他有许可的本地录音（自己录的、Freesound CC0 单条下载等），`file` 写本地路径即可，流程不变。

## earshot 自带音效（可选，不占磁盘）

装了 earshot MCP 时可用，不用下载：

- `sfx_list` 列出可用的声音类型和参数。
- `sfx_render` 出一条：给时长、峰值落点（apex）、音高，返回 wav 路径和实测起点、峰值。
- `kit_render` 一次出整片：写一个 kit.json 列出每个 cue，返回所有 wav 和 `kit.lock.json`（每条的 onset / peak / end），用实测峰值填 cue 的对齐时间。
- 生成的 wav 当本地文件写进 `library` cue 的 `file`。和 Sonniss 实录比，它更干净、可调，但质感偏合成；需要真实世界的声音时仍用实录。用前看 earshot 的说明确认许可。

## 库的位置

按顺序取第一个有值的：`--root` 参数 → 环境变量 `LEON_SFX_LIBRARY` → 技能目录下 `config.json` → 用户配置 `~/.config/leon-soundmagic/config.json`，键名都是 `"sfx_library"`，格式见 `config.example.json`。

推荐写在用户配置里：技能目录随更新覆盖，用户配置不受影响。库放在网络盘上时，掉线了先重新挂载再跑。都没配就只用合成器和本地文件。

## 获取 Sonniss

官方每年 GDC 前后免费发放，下载页 gdc.sonniss.com，历年存档在 sonniss.com/gameaudiogdc。官方服务器拒绝脚本请求，要在浏览器里点下载；2026 版共 5 个分包约 7.5 GB，解压后放到上面的库位置。

## 找声音

```bash
python3 scripts/sfx_library.py search 低音 下坠          # 中文词自动扩展成英文文件名用词
python3 scripts/sfx_library.py search whoosh --pack "Cinematic Sound Design"
python3 scripts/sfx_library.py search 纸 翻页 --info       # 带时长，网络盘上较慢
python3 scripts/sfx_library.py takes "sonniss:<路径>"      # 长录音里每一条的起止和峰值
python3 scripts/sfx_library.py preview "sonniss:<路径>" 12.3 13.1 --out take.wav
python3 scripts/sfx_library.py index                       # 库变了重建索引
```

- 多个词是「且」：每个词都要命中。中文词表在 `sfx_library.py` 的 `ZH`，不够用直接写英文词。
- 一个 wav 常常是同一类声音的多次录音，用 `takes` 挑一段，`src_start`/`src_end` 写进 cue。
- 挑选时导出 `preview`，用 earshot `describe` 或亲耳听确认是不是要的声音，再决定。文件名只是线索。

## 许可（Sonniss GDC Bundle 许可 v2.0）

- 免版税、可商用、不需署名，可用于不限数量的作品，成片可正常发布和售卖。
- 不能把音效本身（原样或改过）再分发、出售或打包给他人；团队内部为作品共享可以。
- 禁止用于训练或增强 AI 模型。
- 选用的包名和文件名记进作品 DELIVERY。
