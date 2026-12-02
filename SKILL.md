---
name: zzai-digital-human
description: 用 ZZAI 制作可跨项目复用的专业数字人口播视频。双音频引擎协同：doubao-seed-tts-2.0 快速干声合成 + 豆包 Seed Audio 1.5（6分钟长音频、6路零样本声音克隆、视频看画配音、多轨分轨、30语种视频翻配）+ whisper-1 自动字幕；minimax-h3-comfyui-max 并发生成分段人物视频；HyperFrames 做持续出镜 PiP、录屏/截图/步骤卡、字幕轨、多音轨自动闪避与自定义主题。适用于产品发布、教程、课程、出海翻配与社交平台爆款口播。
---

# ZZAI 数字人口播

## 开始

- 新项目先收集用户已有的产品或主题链接、资料和画面素材，再按 [素材与调研](references/production.md#素材与调研) 核实事实、提炼讲解角度。已提供的信息直接使用；开场只问会影响这一次交付的缺项。产品名足够明确时可自行查官网。内部项目可从用户提供的资料开始。
- 根据任务确定观众、目的、时长和画幅。未指定版式时，教程和产品演示用 16:9，短平台口播按发布场景选择 9:16。现有可用的角色资料直接复用。
- 准备云端生成前运行 `python3 <skill-dir>/scripts/zzai.py doctor` 检查 `ZHENZHEN_API_KEY`、Python、FFmpeg/ffprobe、Node.js 22+ 与 HyperFrames。缺少密钥时把 [ZZAI 推广注册链接](https://www.zzai.app/?s=xhFC) 发给用户，等待期间可先写稿和整理素材。
- 全部云端模型统一从 ZZAI 接入：干声配音用 `doubao-seed-tts-2.0`，全场景声景/零样本克隆/看画配音/分轨/30 语种翻配用 **豆包 Seed Audio 1.5** 家族，自动字幕用 `whisper-1`，场景人像用 `zhenzhen-image-g-v2.6-lowprice`，人物口播用 `minimax-h3-comfyui-max`。接口、并发命令与重试规则见 [ZZAI 接入](references/zzai.md) 和 [Seed Audio 1.5 指南](references/seed-audio-1.5.md)。

## 制作

1. **脚本、分镜和角色。** 先看资料支持哪些卖点、步骤或结论，再写可直接朗读的台词和镜头表。每段记台词、说话人、语言、参考图、口型需求、同屏内容和素材来源。需要先对脚本时先交稿和镜头表，待用户示意开拍再生成；用户已要求直接出片时按定稿继续。
   - **选声音（双引擎）**：常规预设音色从 [火山豆包 2.0 预设](references/voices.md) 筛选（`zzai.py voices` 离线查询）；需要**零样本克隆真人声、多角色自然对话（最多 6 路 `@Audio` 参考）或最长 6 分钟一气呵成的长口播**时，使用 `zzai.py seed-audio`。
2. **定场景参考图。** 已有带场景的主持人照片直接使用；只有白底人像或尚未准备形象时，用 `zzai.py scene` 编辑或直接文生一张带环境的口播参考图（`--portrait` 可省略）。同一地点复用同一张参考图，H3 各段保持人物、机位和灯光一致。详见 [场景选择与生成](references/scenes.md)。
3. **配音、分轨与切段。**
   - 干声短句可用 `zzai.py tts`（支持 `--section-id` 保持连续段语气连贯，支持 `--no-wait` 并发）；长篇或带参考声纹可用 `zzai.py seed-audio` 一次生成，如含背景音先用 `zzai.py separate` 拆出纯净人声轨，再用 `zzai.py split-audio` 按自然停顿切成 3–15 秒片段供 H3 驱动口型。
   - 严禁把混了 BGM/SFX 的音频直接送给 H3 驱动口型。
4. **先验证一段，再并发批次。** H3 提交参考图、纯人声配音和明文台词（1088p 为横屏常用档）。先验一段确认口型节奏、清晰度、角色一致性和无烧字幕，通过后对剩余片段用 `--no-wait` 批量提交，再用 `zzai.py wait private/*.json` 并发等待下载，大幅缩短耗时。局部固定偏移用 `audio_offset`（支持正负偏移），句内节奏偏差用 [align_picture.py](scripts/align_picture.py) 做锚点重定时。
5. **声景增强、多语种翻配与自动字幕（Seed Audio 1.5 + Whisper）。**
   - 用 `compose.py timeline.json edit --export-cues cues.txt` 导出时间轴 Cue 表，调用 `zzai.py seed-audio` 或 `zzai.py voiceover`（加 `--proxy` 自动压 720p）生成卡点 BGM + UI 转场音效，再走 `zzai.py separate` 拆出独立 `bgm`/`sfx` 轨写入 `timeline.json` 的 `audio_tracks`（支持 `duck_to` 自动人声闪避与淡入淡出）。
   - 需要出海或多语种演示时，用 `zzai.py dub --target-language <lang>` 一键翻配（30 语种，保留声纹、情绪与环境音）；翻配片段可在 `timeline.json` 中设 `"keep_audio": true` 直接播出。
   - 用 `zzai.py transcribe --format srt`（或 `verbose_json`）自动生成时间轴字幕，直接挂进 `timeline.json` 的 `subtitles`。
6. **持续出镜合成与验收。** [compose.py](scripts/compose.py) 生成完整 HyperFrames 工程：支持全屏 ↔ 9:16/4:5/1:1/圆形 PiP 平滑变形、文字步骤卡 / 截图聚焦卡 / 真实录屏视频卡、悬浮状态角标（`callouts`）、底部安全区字幕轨、多音轨混音与自定义 `theme`。渲染前跑 `npx hyperframes check edit --json` 确保 0 报错；渲染后用 `ffprobe` + `ffmpeg -v error -i <成片.mp4> -f null -` 完整解码并逐段抽帧与回听质检。项目私有状态留在本机项目目录，对外分享和提交仓库时清理 Key、签名链接与临时素材。

[README](README.md) 提供开箱步骤、完整能力表与示例命令。环境中有 HyperFrames Skill 时遵循其合成合同。
