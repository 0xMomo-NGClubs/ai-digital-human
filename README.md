# ZZAI 数字人 Skill

为任意项目制作有固定形象、自然配音、多轨声景与自动字幕的数字人口播视频。支持全屏主持人开讲，展示步骤卡、截图聚焦或真实录屏时平滑缩到侧边 PiP，演示结束再回全屏；全面集成 **ZZAI 豆包 Seed Audio 1.5**，补齐 6 分钟长音频、6 路零样本声纹参考、看画配音、音频分轨与 30 语种视频翻配。

## 安装

将 `zzai-digital-human/` 放入 Agent 的 Skills 目录（Codex 为 `~/.codex/skills/`，Antigravity / Claude Code 等放入对应 Skills 目录）。脚本兼容 Python 3.9+（推荐 3.11+），零第三方 Python 依赖；合成需 FFmpeg/ffprobe、Node.js 22+ 和 HyperFrames。

```bash
mkdir -p "$HOME/.codex/skills"
git clone https://github.com/0xMomo-NGClubs/zzai-digital-human.git "$HOME/.codex/skills/zzai-digital-human"
```

如果还没有 API Key，可通过维护者的 **[ZZAI 推广注册链接](https://www.zzai.app/?s=xhFC)** 注册，然后在 ZZAI 控制台创建 Key，配置到环境变量 `ZHENZHEN_API_KEY` 后运行全面体检：

```bash
export ZHENZHEN_API_KEY="your-key"
python3 "$SKILL/scripts/zzai.py" doctor
```

`doctor` 会一次性检查 `ZHENZHEN_API_KEY`、Python、FFmpeg/ffprobe、Node.js 22+ 与 HyperFrames。

## 能力矩阵

| 环节 | 工具 / 模型 | 新增亮点 |
| --- | --- | --- |
| 干声配音 | ZZAI `doubao-seed-tts-2.0` | 支持 `--section-id` 跨段连贯、音量/音调/采样率/WAV、并发 `--no-wait` |
| 全场景声景 / 零样本克隆 | ZZAI `doubao-seed-audio-1.5` | 单次最长 6 分钟、最多 6 路参考音频（`@Audio1`..`6`）、0.1s 时间戳控制 |
| 看画配音 | ZZAI `doubao-seed-audio-1.5-video-voice-over` | 传入视频画面生成节奏对齐的配音与声景（内置 `--proxy` 自动压 720p） |
| 音频分轨 | ZZAI `doubao-seed-audio-1.5-separation` | 自动把混合音频拆为最多 6 条独立 Stem（人声/BGM/SFX）并输出 `stems.json` |
| 30 语种视频翻配 | ZZAI `doubao-seed-audio-1.5-video-dubbing` | 中/英视频一键翻配 30 种语言，保留原声纹、情绪与背景音 |
| 自动字幕 | ZZAI `whisper-1` (`transcribe`) | 同步输出 `.srt` / `verbose_json` 时间戳，直连合成模板 |
| 场景参考图 | ZZAI `zhenzhen-image-g-v2.6-lowprice` | 支持图生图换场景，也支持无参考图直接文生主持人场景图 |
| 人物口播 | ZZAI `minimax-h3-comfyui-max` | 支持 `--no-wait` 批量提交 + `zzai.py wait` 并发轮询下载 |
| 合成与混音 | HyperFrames (`compose.py`) | 内置字幕轨、录屏视频卡、悬浮角标、多音轨自动闪避、自定义主题、Cue 表导出 |

## 制作顺序

读资料与核实事实 → 口播稿与镜头表 → 定场景图与选声（预设或 Seed Audio 1.5 克隆）→ 配音 / 分轨切段 → 验一段 H3 样片 → `--no-wait` 并发批量出片 → `whisper-1` 出字幕 + Seed Audio 1.5 配卡点 BGM/SFX 并分轨 →（可选）30 语种视频翻配 → HyperFrames 合成与全量质检。

- [接口与命令手册](references/zzai.md)
- [Seed Audio 1.5 实战指南](references/seed-audio-1.5.md)
- [数字人编排与验收](references/production.md)
- [场景选择与生成](references/scenes.md)
- [豆包 2.0 音色与选角](references/voices.md)

## 用法示例

> 用 zzai-digital-human 给这个项目做一条 60 秒产品发布口播，配上 Seed Audio 1.5 的科技感 BGM 与卡片转场音效，自动加字幕，并做一段英文视频翻配实测。

> 用 zzai-digital-human 把这份课程讲义做成 9:16 竖屏口播，用我附的 10 秒录音做零样本声音复刻，关键结论弹出步骤卡。

## 选配音

内置 35 个火山豆包语音合成 2.0 预设（离线筛选，无需 API Key），也可直接上传 2–30 秒真人音频用 Seed Audio 1.5 零样本克隆：

```bash
python3 "$SKILL/scripts/zzai.py" voices --gender female --language zh --query 年轻
```

调用扣费以 ZZAI 控制台为准。[ZZAI 接口文档](https://www.zzai.app/docs/)

版式灵感参考了 [digital-human-koubo](https://github.com/andyhuo520/digital-human-koubo) 的 Style D 持续出镜教程，并为 ZZAI + Seed Audio 1.5 + HyperFrames 独立实现完整工具链。

## 许可证

本仓库的原创代码、模板和说明采用 [MIT 许可证](LICENSE)。第三方工具、服务和素材各自适用其条款。[第三方来源与许可](THIRD_PARTY_NOTICES.md)
