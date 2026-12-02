# AI 数字人 Skill

把静态“数字人站桩念稿”升级为有固定形象、自然对手戏、电影感运镜、动效视觉卡、多轨声景与零漂移字幕的**剧情化数字人口播视频**。底层接入 **ZZAI** 统一 API 网关，全面集成 **豆包 Seed Audio 1.5** 四件套（6 分钟全场景音频、6 路零样本声纹克隆、看图生声、看画配音、智能分轨与 30 语种翻配）及 HyperFrames 声画合成引擎。

## 安装

将 `ai-digital-human/` 放入 Agent 的 Skills 目录（Codex 为 `~/.codex/skills/`，Antigravity / Claude Code 等放入对应 Skills 目录）。脚本兼容 Python 3.9+（推荐 3.11+），零第三方 Python 依赖；合成需 FFmpeg/ffprobe、Node.js 22+ 和 HyperFrames。

```bash
mkdir -p "$HOME/.codex/skills"
git clone https://github.com/0xMomo-NGClubs/ai-digital-human.git "$HOME/.codex/skills/ai-digital-human"
```

如果还没有 API Key，可通过维护者的 **[ZZAI 推广注册链接](https://www.zzai.app/?s=xhFC)** 注册，然后在 ZZAI 控制台创建 Key，配置到环境变量 `ZHENZHEN_API_KEY` 后运行全面体检：

```bash
export ZHENZHEN_API_KEY="your-key"
python3 "$SKILL/scripts/zzai.py" doctor
```

`doctor` 会一次性检查 `ZHENZHEN_API_KEY`、Python、FFmpeg/ffprobe、Node.js 22+ 与 HyperFrames。

## 能力矩阵

| 环节 | 工具 / 模型 | 核心能力 |
| --- | --- | --- |
| 干声配音 | ZZAI `doubao-seed-tts-2.0` | `--section-id` 连贯、`--disable-markdown-filter`、Vivi `--dialect`、音量/音调/采样率/WAV、并发 `--no-wait` |
| 全场景声景 / 多角克隆 / 看图生声 | ZZAI `doubao-seed-audio-1.5` | 最长 6 分钟、最多 6 路 `@Audio1..6` 零样本克隆与对手戏、`--image` 看图生声、支持 `--prompt-file` 剧本文件 |
| 看画配音 | ZZAI `doubao-seed-audio-1.5-video-voice-over` | 看无声录屏/剧情视频直接生成节奏卡点的克隆解说 + 拟音 + BGM（自动检测 1088p/4K/超体积并动态码率压 720p 代理） |
| 音频分轨 | ZZAI `doubao-seed-audio-1.5-separation` | 混合音频拆为最多 6 条独立 Stem 并输出 `stems.json`（>50MB 长 WAV 自动压缩上传，直连 `compose.py`） |
| 30 语种视频翻配 | ZZAI `doubao-seed-audio-1.5-video-dubbing` | 中/英视频一键翻配 30 语种保留声纹与环境音；`--audio-out` 自动按后缀转码，支持回灌 H3 生成真外语口型 |
| 自动字幕与带词切段 | ZZAI `whisper-1` + `split-audio` | 同步输出 `.srt`/`verbose_json`（带重试）；`split-audio --transcript` 自动重平衡防碎段并把台词写入 `chunks.json` |
| 场景图与剧情空镜 | ZZAI `zhenzhen-image-g-v2.6-lowprice` | 支持图生图换场景，也支持无参考图直接文生主持人图或剧情空镜 B-roll |
| 人物口播 | ZZAI `minimax-h3-comfyui-max` | `--no-wait` 批量提交 + `zzai.py wait` 并发轮询下载 |
| 剧情动效合成与混音 | HyperFrames (`compose.py`) | 动态运镜（`push-in`/`punch-in`/`pan`/`breathe`）、转场（`whip`/`flash`/`fade-black`）、空镜 B-roll、角色铭牌、6 种动效卡片（章节/数据/对比/金句/步骤/录屏聚焦）、冲屏 `beats`、分段零漂移字幕、`stems.json` 直连闪避、主总线 `truepeak` 限幅 |

## 制作顺序

读资料与核实事实 → 剧情化口播稿与镜头表 → 定角色场景图与空镜 → 配音（`tts` / `seed-audio --prompt-file` / `voiceover` 看录屏）→ 分轨 + `transcribe` + `split-audio --transcript` 切段 → 验一段 H3 样片 → `--no-wait` 并发批量出片 → `--export-cues` 生成转场与卡片音效并分轨 →（可选）30 语种翻配或真口型出海 → HyperFrames 合成与全量质检。

- [接口与命令手册](references/zzai.md)
- [Seed Audio 1.5 实战指南](references/seed-audio-1.5.md)
- [数字人编排与验收](references/production.md)
- [场景选择与生成](references/scenes.md)
- [豆包 2.0 音色与选角](references/voices.md)

## 用法示例

> 用 ai-digital-human 给这个项目做一条 60 秒产品发布剧情口播：开场用“主持人 vs 挑剔用户”双人对手戏（Seed Audio 1.5 两路声纹克隆），穿插产品录屏看画配音、大字数据卡和 Before/After 对比卡，配上卡点音效和自动字幕。

> 用 ai-digital-human 把这份课程讲义做成 9:16 竖屏剧场口播，用我附的 10 秒录音做零样本声音复刻，章节切换加转场和冲屏关键词，并出一版带真口型的英文出海版。

## 选配音

内置 35 个火山豆包语音合成 2.0 预设（离线筛选，无需 API Key），也可直接上传 2–30 秒真人音频用 Seed Audio 1.5 零样本克隆：

```bash
python3 "$SKILL/scripts/zzai.py" voices --gender female --language zh --query 年轻
```

调用扣费以 ZZAI 控制台为准。[ZZAI 接口文档](https://www.zzai.app/docs/)

版式灵感参考了 [digital-human-koubo](https://github.com/andyhuo520/digital-human-koubo) 的 Style D 持续出镜教程，并为 ZZAI + Seed Audio 1.5 + HyperFrames 独立实现完整工具链。

## 许可证

本仓库的原创代码、模板和说明采用 [MIT 许可证](LICENSE)。第三方工具、服务和素材各自适用其条款。[第三方来源与许可](THIRD_PARTY_NOTICES.md)
