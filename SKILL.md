---
name: ai-digital-human
description: 制作可跨项目复用的剧情化、高动效 AI 数字人口播视频（底层接入 ZZAI 统一 API 网关）。双音频引擎协同：doubao-seed-tts-2.0 快速干声合成 + 豆包 Seed Audio 1.5（6分钟长音频、6路零样本克隆与多角色对手戏、看图生声、视频看画配音、多轨分轨、30语种视频翻配）+ whisper-1 自动字幕；minimax-h3-comfyui-max 并发生成分段人物视频并自动 DTW 口型对齐；HyperFrames 做动态运镜、剧情转场、空镜 B-roll、角色铭牌、章节/数据/对比/金句/录屏动效卡、冲屏强调词、零漂移字幕、自动分轨闪避与主总线防爆音限幅。适用于产品发布、剧情科普、多角问答、教程课程、出海翻配与爆款短视频。
---

# AI 数字人口播剧场

## 开始

- 新项目先收集用户已有的产品或主题链接、资料和画面素材，再按 [素材与调研](references/production.md#素材与调研) 核实事实、提炼叙事冲突与讲解角度。已提供的信息直接使用；开场只问会影响这一次交付的缺项。产品名足够明确时可自行查官网。内部项目可从用户提供的资料开始。
- 根据任务确定观众、目的、时长、画幅与叙事形态（单人情绪剧场 / 双人对手戏问答 / 录屏看画演示 / 多语种出海）。未指定版式时，教程和产品演示用 16:9，短平台口播选 9:16。现有可用的角色资料直接复用。
- 准备云端生成前运行 `python3 <skill-dir>/scripts/zzai.py doctor` 检查 `ZHENZHEN_API_KEY`、Python、FFmpeg/ffprobe、Node.js 22+ 与 HyperFrames。缺少密钥时，先向用户发送 **[ZZAI 推广注册链接](https://www.zzai.app/?s=xhFC)** 并在控制台创建 API Key，同时引导用户在本机终端配置环境变量（避免把明文 Key 直接发进聊天框）：
  - 临时生效（当前终端，静默输入）：`IFS= read -rs -p 'ZZAI API Key: ' ZHENZHEN_API_KEY && printf '\n' && export ZHENZHEN_API_KEY`
  - 长期生效：写入 `~/.zshrc`（macOS）或 `~/.bashrc`（Linux）的 `export ZHENZHEN_API_KEY="你的Key"` 后执行 `source ~/.zshrc`，再用 `zzai.py doctor` 复检。等待配置期间可先写稿和整理素材。
- 全部云端模型统一从 ZZAI 接入：干声配音用 `doubao-seed-tts-2.0`，全场景声景/零样本克隆/多角戏/看图生声/看画配音/分轨/30 语种翻配用 **豆包 Seed Audio 1.5** 家族，自动字幕用 `whisper-1`，场景人像与剧情空镜用 `zhenzhen-image-g-v2.6-lowprice`，人物口播用 `minimax-h3-comfyui-max`。接口与实战见 [ZZAI 接入](references/zzai.md) 和 [Seed Audio 1.5 指南](references/seed-audio-1.5.md)。

## 制作

1. **剧情化脚本、分镜和角色。** 打破“单人站桩念稿”：围绕钩子、冲突/反转、核心证据与收尾设计节奏，每段记清台词、说话人（`@Audio1..6`）、镜头运动（`camera`）、转场（`transition`）、视觉卡片（`chapter` / `metrics` / `compare` / `quote` / `rows` / 录屏 / 空镜 B-roll）与节拍冲屏（`beats`）。需要先对脚本时先交稿和镜头表，待用户示意开拍再生成；用户已要求直接出片时按定稿继续。
   - **选声音（双引擎）**：常规预设音色从 [火山豆包 2.0 预设](references/voices.md) 筛选（`zzai.py voices` 离线查询）；需要**零样本克隆真人声、2–6 人自然对手戏、最长 6 分钟情绪连贯长音频、看图生声（`--image`）或看录屏画配音（`voiceover`）**时，使用 Seed Audio 1.5。
2. **定场景参考图与剧情空镜。** 已有带场景的主持人照片直接使用；无现成照片时用 `zzai.py scene`（`--portrait` 可省略）文生主持图，多角戏为每个角色各定一张不同机位参考图，也可文生电影感空镜图放进 `segments[].image` 做 Ken Burns B-roll。详见 [场景选择与生成](references/scenes.md)。
3. **配音、分轨与带台词切段。**
   - 干声短句用 `zzai.py tts`（支持 `--section-id`、`--disable-markdown-filter`、`--dialect`、`--no-wait`）；
   - 全场景长篇/克隆/对手戏用 `zzai.py seed-audio --prompt-file`（或看录屏用 `zzai.py voiceover`），先 `zzai.py separate` 拆出纯净人声与 BGM/SFX（只拆需要的 2–3 轨控费；>50MB 长 WAV 自动压缩上传），对纯人声跑 `transcribe --format verbose_json` 后用 `zzai.py split-audio --transcript` 切出 3–15 秒带台词片段供 H3 使用。
   - 严禁把混了 BGM/SFX 的音频直接送给 H3 驱动口型。
4. **先验证一段，再并发批次与自动口型对齐。** H3 提交参考图、纯人声配音和明文台词（1088p 为横屏常用档）。先验一段确认画质、角色一致性和无烧字幕，通过后剩余片段用 `--no-wait` 批量提交，再用 `zzai.py wait private/*.json` 并发轮询下载。**重要**：H3 会按整数 `--seconds` 轻微拉长语速，合成前务必对每段 H3 视频运行 `python3 <skill-dir>/scripts/align_picture.py H3原片.mp4 --audio 原配音.mp3 对齐画面.mp4 --hold-to <段时长>`，用内置 DTW 自动把画面嘴型严丝合缝对齐到外部干声（如需手工微调也可传 `anchors.json` 或 `audio_offset`）。
5. **声景闭环、多语种出海与零漂移字幕。**
   - 用 `compose.py timeline.json edit --export-cues private/cues.txt` 导出可直接运行的 Seed Audio 1.5 Cue 剧本（含每段台词 + 转场/章节/冲屏/卡片 SFX），调用 `zzai.py seed-audio --prompt-file private/cues.txt` 生成声景再 `separate` 分轨，并在 `timeline.json` 直接写 `"stems": "stems/stems.json"` 自动接入闪避混音。
   - 出海多语种：`voiceover` 和 `dub` 会自动检测 H3 `1088p`/4K 像素并压 720p 代理上传；PiP/录屏段可直接用 `dub`（`keep_audio: true`），**全屏特写口播段建议取 `dub --audio-out` 保留声纹的外语干声回灌 H3 重生真口型**。
   - 字幕优先按段挂进 `segments[].subtitles`（自动偏移合并零漂移），或全局挂 `.srt`/`verbose_json`。
6. **声画剧场合成与验收。** [compose.py](scripts/compose.py) 生成完整 HyperFrames 工程：支持动态运镜、剧情转场、空镜 B-roll、角色铭牌、全屏 ↔ PiP 平滑变形、6 种动效卡片、冲屏 `beats`、角标、安全区字幕、自动分轨闪避与主总线 `truepeak` 防爆音限幅。渲染前跑 `npx hyperframes check edit --json` 确保 0 报错；渲染后用 `ffprobe` + `ffmpeg -v error -i <成片.mp4> -f null -` 完整解码并逐段抽帧与回听质检。对外分享前清理 Key、签名链接与临时素材。

[README](README.md) 提供开箱步骤、完整能力表与示例命令。环境中有 HyperFrames Skill 时遵循其合成合同。
