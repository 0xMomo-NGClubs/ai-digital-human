# ZZAI 接入与命令手册

所有生成请求发给 `https://api.seedance.nz`，用 `Authorization: Bearer ...` 鉴权。脚本读取环境变量 `ZHENZHEN_API_KEY`，所有异步任务均带 SHA-256 指纹幂等锁与状态文件，防重复提交与重复扣费。公开价格和参数以 [ZZAI 文档](https://www.zzai.app/docs/) 为准。

## 接口与子命令总览

- **环境体检 `doctor`**：检查 `ZHENZHEN_API_KEY`、Python、FFmpeg/ffprobe、Node.js 22+、npx 与 HyperFrames（支持 `--json`）。
- **素材上传 `POST /v1/files/upload`**：脚本自动上传图片（JPG/PNG/WEBP）、音频（MP3/WAV/FLAC）、视频（MP4/MOV）及字幕（SRT），单文件 ≤ 50MB，链接有效期 24 小时。`voiceover` 和 `dub` 支持 `--proxy` 自动把大视频或 4K 视频压成合规 720p MP4 再上传。
- **干声配音 `tts`**：`POST /v1/audio/generations`（`doubao-seed-tts-2.0`）。支持 `--speaker`、`--rate`、`--loudness`、`--pitch`、`--format`（`mp3`/`wav`/`pcm`/`ogg_opus`）、`--sample-rate`、`--instruction`、`--language`、`--section-id`（连续段语调连贯）、`--enable-subtitle`、`--no-wait`。
- **Seed Audio 1.5 四件套**：详见 [Seed Audio 1.5 实战指南](seed-audio-1.5.md)：
  - `seed-audio`（`doubao-seed-audio-1.5`，`POST /v1/audio/generations`）：全场景人声/BGM/SFX、≤6 分钟、最多 6 路参考音频或 1 张参考图。
  - `voiceover`（`doubao-seed-audio-1.5-video-voice-over`，`POST /v1/audio/generations`）：按参考视频画面和节奏生成配音与配乐。
  - `separate`（`doubao-seed-audio-1.5-separation`，`POST /v1/audio/generations`）：把混合音频拆成最多 6 条独立音轨并输出 `stems.json`。
  - `dub`（`doubao-seed-audio-1.5-video-dubbing`，`POST /v1/video/generations`）：中/英视频一键翻配 30 种目标语言，返回翻配视频及翻配音轨。
- **自动转写字幕 `transcribe`**：`POST /v1/audio/transcriptions`（`whisper-1`，同步返回）。支持 `verbose_json`、`srt`、`vtt`、`json`、`text`。
- **静音切段 `split-audio`**：本地 FFmpeg 按静音区间把长音频切成 3–15 秒片段与 `chunks.json`，专供 H3 驱动口型。
- **场景参考图 `scene`**：`POST /v1/image/generations`（`zhenzhen-image-g-v2.6-lowprice`）。传 `--portrait` 时编辑保留人物身份，省略 `--portrait` 时直接文生主持人场景图；可附加 `--background`。
- **人物视频 `video`**：`POST /v1/video/generations`（`minimax-h3-comfyui-max`）。`seconds` 为 3–15 整数，使用 `<Picture 1>` 引用参考图，台词写明文（禁止 `<Audio n>` 标签），支持 `--no-wait`。
- **并发等待 `wait` 与断点恢复 `resume`**：
  - 多段任务加 `--no-wait` 批量提交后，用 `python3 "$SKILL/scripts/zzai.py" wait private/clip-*-video.json` 并发轮询下载。
  - 异常中断时用 `zzai.py resume {audio|image|video} TASK_ID --state ... --out ...`（分轨任务用 `--out-dir`）恢复，自动兼容全部模型。

## 端到端示例

```bash
SKILL="/path/to/zzai-digital-human"
python3 "$SKILL/scripts/zzai.py" doctor

# 1) 生成主持人场景图（已有照片可加 --portrait portrait.png）
python3 "$SKILL/scripts/zzai.py" scene --ratio 16:9 --resolution 2k \
  --prompt '一位亲和的年轻科技创作者在现代暖光工作室里正对镜头，平视半身，嘴部清晰无遮挡，柔和窗光与虚焦屏幕背景，无文字无字幕。' \
  --out host-studio.png --state private/host-studio.json

# 2) 配音（或使用 seed-audio + separate + split-audio）
python3 "$SKILL/scripts/zzai.py" tts \
  --text '你好，今天带你看看数字人口播 Skill 的全面升级。' \
  --speaker zh_female_vv_uranus_bigtts --rate 0 --language zh-cn \
  --section-id demo-01 --out clip-01.mp3 --state private/clip-01-tts.json

# 3) 批量并发提交 H3 人物视频
python3 "$SKILL/scripts/zzai.py" video --image host-studio.png --audio clip-01.mp3 \
  --seconds 6 --resolution 1088p --ratio 16:9 --no-wait \
  --prompt '保持 <Picture 1> 的人物、服装、工作室背景和灯光。固定正面中景，根据参考音频自然开口，留出闭口收尾，画面干净无字幕。只说引号中的台词：“你好，今天带你看看数字人口播 Skill 的全面升级。”' \
  --out clip-01.mp4 --state private/clip-01-video.json
python3 "$SKILL/scripts/zzai.py" wait private/clip-*-video.json

# 4) 自动转写字幕
python3 "$SKILL/scripts/zzai.py" transcribe --file clip-01.mp3 --format srt --out clip-01.srt

# 5) 导出 Seed Audio 1.5 Cue 表并合成 HyperFrames 工程
python3 "$SKILL/scripts/compose.py" timeline.json edit --export-cues private/cues.txt
npx hyperframes check edit --json
npx hyperframes render edit -o final.mp4 --fps 30
```

## 合成配置（`timeline.json`）

复制 [assets/timeline.example.json](../assets/timeline.example.json) 修改即可，支持以下特性：

- **`theme`**：自定义 `bg`、`bg_glow`、`panel_bg`、`card_bg`、`accent`、`accent_soft`、`text`、`muted`、`border`。
- **`jump_cut_zoom`**：可选 `1.0`–`1.15`（如 `1.04`），相邻口播段轻微切景别，自然隐藏姿势跳变。
- **`segments[]`**：支持 `video`、`audio`、`duration`、`video_start`、`audio_offset`（支持正/负微调）、`audio_start`、`volume`、`keep_audio: true`（直接播视频自带音轨，例如 Seed Audio 1.5 翻配视频片段）。
- **`cards[]`**：支持 `badge`、`title`、`subtitle`，内容三选一：
  - `rows`: 带 `tag` / `title` / `text` 的渐进显现步骤卡；
  - `image`: 静态截图（支持 `focus: {at, hold, scale, x, y}` 局部放大）；
  - `video`: 真实录屏视频（支持 `media_start`、`has_audio`、`volume`、`focus`）。
- **`callouts[]`**：左上角悬浮状态角标（如 `"LIVE · SEED AUDIO 1.5 VIDEO DUBBING (ZH → EN)"`，支持 `live: true` 指示灯）。
- **`subtitles`**：支持 `.srt` 文件路径、Whisper `verbose_json` 路径或内联数组（支持 `subtext` 双语第二行字幕），自动落位横竖屏底部安全区。
- **`audio_tracks[]`**：多轨混音（BGM、SFX、Seed Audio 1.5 分轨 Stems），支持 `start`、`duration`、`media_start`、`volume`、`fade_in`、`fade_out`、`duck_to`（自动按人声说话区间生成 HyperFrames `data-automation` 闪避包络）。

### 人物小窗取景

顶层 `presenter_pip` 设定默认演示小窗（支持 `9:16`、`4:5`、`1:1`、`16:9`、`circle`，横屏支持 `side: "left"|"right"`），单张卡片内可用 `presenter_pip` 局部覆写；相邻不同样式会在原人物轨上平滑变形，空档则自动回到全屏。
