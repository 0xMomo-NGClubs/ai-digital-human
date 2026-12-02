# ZZAI 接入与命令手册

所有生成请求发给 `https://api.seedance.nz`，用 `Authorization: Bearer ...` 鉴权。脚本读取环境变量 `ZHENZHEN_API_KEY`，所有异步任务均带 SHA-256 指纹幂等锁与状态文件（HTTP 4xx 参数/权限拒绝会自动清理未建单的锁文件，网络异常/5xx 保留以便核对与恢复）。公开价格和参数以 [ZZAI 文档](https://www.zzai.app/docs/) 为准。

## 接口与子命令总览

- **环境体检 `doctor`**：检查 `ZHENZHEN_API_KEY`、Python、FFmpeg/ffprobe、Node.js 22+、npx 与 HyperFrames（支持 `--json`）。
- **素材上传 `POST /v1/files/upload`**：脚本自动上传图片、音频、视频及字幕，单文件 ≤ 50MB，链接有效期 24 小时。`voiceover` / `dub` 会自动用 `ffprobe` 检测时长、像素积（含 H3 `1088p` 和 4K）、帧率与体积，不合规时自动压缩动态码率 720p MP4 上传；`separate` 遇到 `>50MB` 长 WAV 自动转高码率 MP3 上传。
- **干声配音 `tts`**：`POST /v1/audio/generations`（`doubao-seed-tts-2.0`）。支持 `--speaker`、`--rate`、`--loudness`、`--pitch`、`--format`、`--sample-rate`、`--instruction`、`--language`、`--dialect`（Vivi 方言）、`--disable-markdown-filter`、`--section-id`、`--enable-subtitle` / `--subtitle-out`（传 `--subtitle-out` 自动开启字幕请求）、`--no-wait`。
- **Seed Audio 1.5 四件套**：详见 [Seed Audio 1.5 实战指南](seed-audio-1.5.md)（均支持 `--prompt-file` 与 `--edition doubao|dola`）：
  - `seed-audio`（`doubao-seed-audio-1.5`）：全场景人声/BGM/SFX、≤6 分钟、最多 6 路参考音频（自动预检单条 2–30s / 总计 ≤180s）或 1 张参考图看图生声（互斥）。
  - `voiceover`（`doubao-seed-audio-1.5-video-voice-over`）：看无声录屏/视频画面生成节奏对齐的配音与声景。
  - `separate`（`doubao-seed-audio-1.5-separation`）：拆出最多 6 条独立音轨并输出 `stems.json`（按源时长 × 音轨数计费）。
  - `dub`（`doubao-seed-audio-1.5-video-dubbing`）：中/英视频翻配 30 语种，支持 `--audio-out`（后缀不同时自动 FFmpeg 转码匹配）与 `--subtitle`。
- **自动转写字幕 `transcribe`**：`POST /v1/audio/transcriptions`（`whisper-1`，同步返回，内置临时错误自动重试）。支持 `verbose_json`、`srt`、`vtt`、`json`、`text`。
- **静音切段 `split-audio`**：本地 FFmpeg 按静音区间切出 3–15 秒片段与 `chunks.json`（自动重平衡末尾过短碎段，支持 `--transcript` 把 Whisper/SRT 台词自动映射到每段供 H3 使用）。
- **场景参考图 `scene`**：`POST /v1/image/generations`（`zhenzhen-image-g-v2.6-lowprice`）。传 `--portrait` 时编辑保留人物，省略时直接文生主持人场景图或剧情空镜图。
- **人物视频 `video`**：`POST /v1/video/generations`（`minimax-h3-comfyui-max`）。`seconds` 为 3–15 整数，使用 `<Picture 1>` 引用参考图，台词写明文，支持 `--no-wait`。
- **并发等待 `wait` 与断点恢复 `resume`**：`--no-wait` 批量提交后用 `wait private/*.json` 并发轮询下载；中断后用 `resume {audio|image|video} TASK_ID` 恢复（补传 `--audio-out` 也会校验并补下缺失音轨）。

## 端到端示例

```bash
SKILL="/path/to/ai-digital-human"
python3 "$SKILL/scripts/zzai.py" doctor

# 1) 生成主持人场景图（或再生成一张空镜剧情图）
python3 "$SKILL/scripts/zzai.py" scene --ratio 16:9 --resolution 2k \
  --prompt '一位亲和的年轻科技创作者在现代暖光工作室里正对镜头，平视半身，嘴部清晰无遮挡，柔和窗光与虚焦屏幕背景，无文字无字幕。' \
  --out host-studio.png --state private/host-studio.json

# 2) 配音（快速干声用 tts；克隆/对手戏/全场景声景用 seed-audio --prompt-file）
python3 "$SKILL/scripts/zzai.py" tts \
  --text '你好，今天带你看看数字人口播如何从静态念稿升级成声画剧场。' \
  --speaker zh_female_vv_uranus_bigtts --rate 0 --language zh-cn \
  --section-id demo-01 --out clip-01.mp3 --state private/clip-01-tts.json

# 3) 批量并发提交 H3 人物视频
python3 "$SKILL/scripts/zzai.py" video --image host-studio.png --audio clip-01.mp3 \
  --seconds 6 --resolution 1088p --ratio 16:9 --no-wait \
  --prompt '保持 <Picture 1> 的人物、服装、工作室背景和灯光。固定正面中景，根据参考音频自然开口，留出闭口收尾，画面干净无字幕。只说引号中的台词：“你好，今天带你看看数字人口播如何从静态念稿升级成声画剧场。”' \
  --out clip-01.mp4 --state private/clip-01-video.json
python3 "$SKILL/scripts/zzai.py" wait private/clip-*-video.json

# 4) 自动转写单段字幕（compose.py 会自动按时间轴偏移合并）
python3 "$SKILL/scripts/zzai.py" transcribe --file clip-01.mp3 --format srt --out clip-01.srt

# 5) 导出可直接喂给 Seed Audio 1.5 的 Cue 剧本，并合成 HyperFrames 工程
python3 "$SKILL/scripts/compose.py" timeline.json edit --export-cues private/cues.txt
npx hyperframes check edit --json
npx hyperframes render edit -o final.mp4 --fps 30
```

## 合成配置（`timeline.json`）

复制 [assets/timeline.example.json](../assets/timeline.example.json) 修改即可，支持以下能力：

- **全局与音频总线**：
  - `theme`：自定义 `bg`、`bg_glow`、`panel_bg`、`card_bg`、`accent`、`accent_soft`、`danger`、`text`、`muted`、`border`。
  - `master_limiter`：主总线 `truepeak` 防爆音限幅（默认 `-1.5` dBTP，设 `false` 关闭）。
  - `music_mood`：写入 `--export-cues` 的默认配乐情绪提示。
  - `jump_cut_zoom`：`1.0`–`1.15`，相邻静态口播段轻微切景别隐藏跳变。
  - `stems`：直接指向 `zzai.py separate` 输出的 `stems.json`（字符串或配置对象），自动把 BGM/环境声挂入带 `duck_to` 自动闪避的音轨，把 SFX 独立铺轨。
- **`segments[]`（口播、对手戏与剧情 B-roll）**：
  - 支持 `video` 或 `image`（静态剧情空镜，配合 `duration` 自动做 Ken Burns 运镜）；
  - `camera`：`static` / `push-in`（缓推）/ `pull-out`（缓拉）/ `punch-in`（反转急推）/ `pan-left` / `pan-right` / `breathe`（呼吸感）；
  - `transition`：`cut` / `whip`（甩镜）/ `flash`（闪白）/ `fade-black`（黑场过渡），并自动导出对应转场音效 Cue；
  - `speaker` + `role`：多角色对手戏时的角色铭牌；
  - `script` + `voice_ref`（如 `@Audio1`）：自动写入 `--export-cues` 生成完整 Seed Audio 1.5 提示词；
  - `subtitles`：单段 `.srt` / `verbose_json`，自动按该段起止与 `audio_offset` 偏移合并，彻底消除多段字幕漂移；
  - `audio`、`video_start`、`audio_offset`（正/负）、`audio_start`、`volume`、`keep_audio: true`。
- **`cards[]`（6 种视觉与剧情动效卡片）**：
  - `type: "chapter"`（全屏章节/幕启幕标题页，带渐变暗幕与光条扫过）；
  - `metrics`（大字核心数据冲击卡，弹性依次弹出）；
  - `compare`（Before / After 双栏对比卡，红/主题色强反差）；
  - `quote`（剧情金句 / 反转台词引用卡）；
  - `rows`（带 `tag`/`title`/`text` 的步骤列表卡）；
  - `image` / `video`（静态截图或真实录屏，支持 `focus: {at, hold, scale, x, y}` 局部放大；录屏自动校验时长并在退场时平滑淡出声音）。
- **`beats[]`（剧情节拍 / 情绪冲屏强调词）**：在反转、痛点或金句处弹出冲击大字（`style: "impact" | "accent" | "subtle"`），并自动向 `cues.txt` 输出对应重音/Riser 音效提示。
- **`callouts[]`**：左上角悬浮状态角标（支持 `live: true` 指示灯）。
- **`subtitles`**：全局字幕或与各段 `segments[].subtitles` 自动合并，支持 `subtext` 双语第二行，横竖屏均适配安全区与 `>= 28px` 手机可读字号。
- **`audio_tracks[]`**：手动多轨混音，支持 `start`、`duration`、`media_start`、`volume`、`fade_in`、`fade_out`、`duck_to`。

### 人物小窗取景

顶层 `presenter_pip` 设定默认演示小窗（`9:16`、`4:5`、`1:1`、`16:9`、`circle`，横屏支持 `side: "left"|"right"`），单张卡片内可局部覆写；`chapter` 章节卡全屏铺开，演示卡之间自动平滑变形或回全屏。
