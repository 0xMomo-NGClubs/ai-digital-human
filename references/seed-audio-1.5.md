# 豆包 Seed Audio 1.5 实战指南（ZZAI 接入）

ZZAI 已完整上线豆包 Seed Audio 1.5 的 4 个异步模型（及参数一致的海外 `dola-` 版本，通过 `--edition dola` 切换）。它们把传统割裂的“配音 + 音效 + 配乐 + 翻配 + 分轨”整合进同一条数字人口播流水线。

## 四个模型与定位

| 子命令 | 模型 ID | 接口 | 适用场景 |
| --- | --- | --- | --- |
| `seed-audio` | `doubao-seed-audio-1.5` | `POST /v1/audio/generations` | 一次生成最长 6 分钟全场景音频（人声/音效/BGM）、零样本克隆真人声（最多 6 路参考音频）、多角色对话 |
| `voiceover` | `doubao-seed-audio-1.5-video-voice-over` | `POST /v1/audio/generations` | 看视频画面和节奏生成对白与配乐音效（输出音频，支持 `--proxy` 自动压缩 ≤50MB） |
| `separate` | `doubao-seed-audio-1.5-separation` | `POST /v1/audio/generations` | 把混合音频拆成最多 6 条独立音轨（人声、BGM、SFX、环境音等），自动下载并输出 `stems.json` |
| `dub` | `doubao-seed-audio-1.5-video-dubbing` | `POST /v1/video/generations` | 把中文或英文视频翻配为 30 种目标语言，保留原说话人音色、情绪与背景音 |

## 选型原则：Seed Audio 1.5 vs 豆包 TTS 2.0

- **纯干声短句、快速试稿、严格逐字不改词**：继续用 `zzai.py tts`（`doubao-seed-tts-2.0`），速度快、字准稳、按字符计费。
- **零样本克隆真人声、多角色对话（≤6 人）、长篇连贯情绪（≤6 分钟）**：用 `zzai.py seed-audio`（传入 1–6 条 2–30 秒清晰人声参考，Prompt 中用 `@Audio1`…`@Audio6` 指定角色）。
- **给口播成片加卡点 BGM 与 UI 转场音效**：先用 `compose.py --export-cues cues.txt` 导出时间轴 Cue 表，再调用 `seed-audio`（建议附带一段明确口播台词或 `@Audio1` 参考声，纯无声纯配乐提示词可能被上游台词校验拒绝）生成全场景声景，接着用 `separate` 拆出 `bgm` 和 `sfx` 独立音轨，写入 `timeline.json` 的 `audio_tracks`（开启 `duck_to` 自动人声闪避）。
- **出海多语种版本**：直接对中文/英文口播成片或单段数字人视频运行 `zzai.py dub --target-language en --audio-out clip-en.wav`（支持 30 种语言代码），无需重排画面。若上传时用了 `--proxy`（输出视频为 720p），合成时可直接把**原 1088p 视频**与 `--audio-out` 拿到的 44.1kHz 翻配音轨配对，既保满血画质又能方便做段落音量配平。

> **关键约束**：喂给 `minimax-h3-comfyui-max` 做口型驱动的音频**必须是纯干声**。如果用 `seed-audio` 一次生成了“人声 + BGM + 音效”，务必先过一次 `zzai.py separate` 提取纯净人声轨，再用 `zzai.py split-audio` 切成 3–15 秒片段送给 H3；最终在 `compose.py` 中再把纯净人声轨与 BGM/SFX 轨合流。

## 常用命令示例

### 1. 时间戳驱动声景生成（BGM + 转场音效 / 或带人声）

```bash
python3 "$SKILL/scripts/zzai.py" seed-audio \
  --prompt '[0.0s:45.0s] Modern warm minimal tech-creator background music, subtle rhythmic pulse. [6.8s:7.3s] Soft crisp UI whoosh chime. [18.5s:19.0s] Subtle glass click sound.' \
  --format wav --sample-rate 44100 \
  --out soundscape.wav --state private/soundscape.json
```

### 2. 零样本声音复刻 / 多角色对话（最多 6 路 `@Audio` 参考）

```bash
python3 "$SKILL/scripts/zzai.py" seed-audio \
  --audio ref-host.mp3 --audio ref-guest.mp3 \
  --prompt 'Quiet podcast studio. Host (@Audio1, warm, energetic): "欢迎回到节目，今天直接看新功能。" Guest (@Audio2, calm, slight chuckle): "最让我惊喜的是自动分轨和三十语种翻配。"' \
  --format wav --out dialogue.wav --state private/dialogue.json
```

- 参考图（`--image`，1 张 ≤10MB）与参考音频（`--audio`，最多 6 条、单条 2–30 秒、≤15MB）**二选一**，不能混传。

### 3. 音频分轨（最多 6 条独立 Stem）

```bash
python3 "$SKILL/scripts/zzai.py" separate \
  --audio soundscape.wav \
  --prompt 'Separate the background music and the UI sound effects into independent tracks.' \
  --format wav --out-dir stems --state private/separate.json
```

完成后会在 `stems/` 下生成 `stems.json` 和每条音轨文件（如 `stem-01-bgm.wav`、`stem-02-sfx.wav`），直接填入 `timeline.json` 的 `audio_tracks[]`。

### 4. 按视频画面配音（Video Voice-Over）

```bash
python3 "$SKILL/scripts/zzai.py" voiceover \
  --video rough-cut.mp4 --proxy \
  --audio ref-host.mp3 \
  --prompt 'Host (@Audio1, clear and engaging): "完整台词写在这里，不要只写风格描述..."' \
  --format wav --out vo.wav --state private/vo.json
```

- `video` 须为 4 秒–6 分钟、480p/720p/1080p（不支持 4K）；加上 `--proxy` 会自动用 FFmpeg 压成合规的 720p `<50MB` 代理视频再上传。

### 5. 一键 30 语种视频翻配（Video Dubbing）

```bash
python3 "$SKILL/scripts/zzai.py" dub \
  --video clip-demo.mp4 --target-language en \
  --dialogue-enhancement medium \
  --out clip-demo-en.mp4 --audio-out clip-demo-en.mp3 \
  --state private/dub-en.json
```

- 源视频须为中文或英文且有清晰人声；此模型不接受 `prompt` 或参考音频。
- 支持全部 30 种目标语言：`zh`, `en`, `ja`, `ko`, `de`, `fr`, `pt-BR`, `th`, `id`, `vi`, `ms`, `fil`, `it`, `ru`, `nl`, `pl`, `tr`, `sv`, `es-ES`, `es-MX`, `ar`, `pt-PT`, `fi`, `da`, `no`, `cs`, `hu`, `el`, `ro`, `hi`。
- 如需把翻配后的片段直接放入成片播放，在 `timeline.json` 的该 `segment` 设置 `"keep_audio": true`（不传外部 `audio`）即可直接播出翻配音轨。
