# 豆包 Seed Audio 1.5 实战指南（ZZAI 接入）

ZZAI 已完整上线豆包 Seed Audio 1.5 的 4 个异步模型（及参数一致的海外 `dola-` 版本，通过 `--edition dola` 切换）。结合 `compose.py` 的运镜、转场、空镜 B-roll、角色铭牌与剧情动效卡片，可以把传统“单人站桩念稿”升级为**有角色互动、有情绪起伏、有声画卡点的剧情化口播**。

## 四个模型与定位

| 子命令 | 模型 ID | 接口 | 适用场景 |
| --- | --- | --- | --- |
| `seed-audio` | `doubao-seed-audio-1.5` | `POST /v1/audio/generations` | 一次生成最长 6 分钟全场景音频（人声/音效/BGM）、零样本克隆真人声（最多 6 路 `@Audio1..6`）、多角色对手戏、**看图生声（`--image`）** |
| `voiceover` | `doubao-seed-audio-1.5-video-voice-over` | `POST /v1/audio/generations` | **看无声录屏/剧情视频画面**生成动作节奏对齐的克隆解说 + 拟音 + BGM（超像素/超 50MB 时自动压 720p 代理） |
| `separate` | `doubao-seed-audio-1.5-separation` | `POST /v1/audio/generations` | 把混合音频拆成最多 6 条独立音轨并输出 `stems.json`（>50MB WAV 自动转高码率 MP3 上传；**按源时长 × 音轨数计费**） |
| `dub` | `doubao-seed-audio-1.5-video-dubbing` | `POST /v1/video/generations` | 中/英视频一键翻配 30 种语言，保留原声纹、情绪与背景音（支持 `--audio-out` 自动按后缀转码保存） |

## 四大高阶玩法（从“念稿”升级到“声画剧场”）

### 玩法 1：单人情绪剧场 + 反转卡点（`seed-audio` + 运镜 + `beats` + 章节/对比卡）
1. 在 `timeline.json` 为每段写好 `script`、`camera`（`push-in` 缓推、`punch-in` 反转急推、`breathe` 呼吸感）、`transition`（`whip`/`flash`/`fade-black`），并编排 `chapter` 章节卡、`metrics` 大字数据卡、`compare` 对比卡和 `beats` 强调词冲屏。
2. 用 `compose.py timeline.json edit --export-cues private/cues.txt` 直接生成**可运行的 Seed Audio 1.5 剧本提示词**（含每段台词 + 转场/卡片/冲屏卡点 SFX）。
3. 直接用 `--prompt-file private/cues.txt` 调用 `seed-audio`（配 `--audio ref-host.mp3` 克隆本人声纹），再走 `separate` 只拆 3 轨（人声 / BGM / SFX 控费），在 `timeline.json` 写 `"stems": "stems/stems.json"` 一键接入自动闪避混音。

### 玩法 2：2–6 人对手戏 / 情景问答（多路 `@Audio1..6` + `speaker` 角色铭牌）
- 用 `seed-audio` 同时传入 2–6 条 2–30 秒参考声（例如主持人 `@Audio1` + 挑剔用户 `@Audio2`），一次生成带自然抢话、笑声、停顿和情绪反差的完整对手戏。
- 用 `separate` 按角色拆出各自人声轨（如 `Separate speaker 1 voice, speaker 2 voice, and background music`），配合 `transcribe --format verbose_json` + `split-audio --transcript` 切段并自动带出每段明文台词，分别配不同人物场景图喂给 H3。
- 在 `timeline.json` 中交替拼接双方镜头，配置 `speaker` / `role` 角色铭牌与 `transition: "whip"` 快速切镜，告别“一个人从头背到尾”。

### 玩法 3：看画配音真实演示 & 剧情空镜 B-roll（`voiceover` + `--image` 看图生声）
- **无声产品录屏 / 剧情画面配音**：直接把无声操作录屏或剧情片段交给 `zzai.py voiceover --video demo.mp4 --audio ref-host.mp3 --prompt-file vo-script.txt`，模型看懂点击、滚动和镜头切换，一次吐出节奏贴合的克隆解说 + UI 拟音 + BGM；再 `separate` 出干声、SFX、BGM，既精准又省去反复对时间码。
- **看图生声（`--image`）**：没有视频素材时，可把场景参考图（如 `host-studio.png` 或产品现场图）直接传给 `zzai.py seed-audio --image host-studio.png`，生成与画面空间声学一致的环境底噪与开场氛围音（注意 `--image` 与 `--audio` 二选一，不能混传）。
- **空镜 B-roll 穿插**：在 `timeline.json` 的 `segments[]` 中直接放 `{"image": "story-shot.png", "duration": 4.2, "camera": "pan-left", "audio": "clip-03.mp3"}`，在讲述关键场景或痛点故事时切出全屏电影感空镜，打破持续盯脸的视觉疲劳。

### 玩法 4：30 语种出海双路线（直出翻配 vs 回灌 H3 真口型）
- **PiP 小窗 / 录屏解说段**：直接对片段跑 `zzai.py dub --target-language en --audio-out clip-en.wav`，在 `timeline.json` 设 `"keep_audio": true`（或把原 1088p 视频配 `--audio-out` 音轨），快速出片。
- **全屏特写口播段（真口型）**：`dub` 只换音轨不改嘴型，全屏特写直接播会出现中英口型不符。此时取 `dub --audio-out clip-en.wav` 拿到的**保留原声纹与情绪的外语干声**（如含背景音先 `separate`），配目标语种字幕再送一次 `zzai.py video`（H3），即可获得**声纹一致 + 真外语口型**的出海成片。

## 自动防护与计费提醒

- **自动合规代理**：`voiceover` 和 `dub` 在上传前会自动用 `ffprobe` 校验时长（4 秒–6 分钟）、像素积（`407,696–2,086,876`）、宽高比（0.4–2.5）与帧率（12–60fps）。H3 默认 `1088p`（`1920×1088 = 2,088,960`）或 4K 视频无需手动记参数，脚本会自动触发 720p 动态码率代理转码并确保 `<50MB`。
- **长音频分轨自动压缩**：5–6 分钟 44.1kHz WAV 约 50–61MB，超过 `/v1/files/upload` 50MB 上限；`separate` 检测到 `>50MB` 时会自动转为高码率 MP3 上传。
- **分轨控费原则**：`separate` 按 **源音频时长 × 返回音轨数** 计费，Prompt 尽量明确只拆真正需要的 2–3 条轨（如 `vocals, background music, and UI sound effects`），避免默认拆满 6 轨造成多余开销。
- **H3 干声铁律**：喂给 `minimax-h3-comfyui-max` 做口型驱动的音频**必须是纯干声**。含 BGM/SFX 的 `seed-audio` / `voiceover` 产物务必先 `separate` 提取纯人声，再 `transcribe` + `split-audio --transcript` 切出 3–15 秒带台词片段送给 H3。

## 常用命令示例

### 1. 用 Cue 剧本文件一次生成全场景声景 / 零样本克隆
```bash
python3 "$SKILL/scripts/zzai.py" seed-audio \
  --audio ref-host.mp3 --audio ref-guest.mp3 \
  --prompt-file private/cues.txt \
  --format wav --sample-rate 44100 \
  --out soundscape.wav --state private/soundscape.json
```

### 2. 看图生声（生成匹配工作室/现场图的环境声与转场氛围）
```bash
python3 "$SKILL/scripts/zzai.py" seed-audio \
  --image host-studio.png \
  --prompt '[0.0s:8.0s] Quiet modern creator studio room tone, subtle warm ambient synth swell, soft keyboard tap at 3.2s.' \
  --format wav --out room-ambience.wav --state private/room-ambience.json
```

### 3. 音频分轨 + 自动带台词切段（打通 6 分钟长音频 → H3）
```bash
# 1) 分轨（明确指定 3 轨控费）
python3 "$SKILL/scripts/zzai.py" separate \
  --audio soundscape.wav \
  --prompt 'Separate into 3 tracks: clean speech vocals, background music, and UI sound effects.' \
  --format wav --out-dir stems --state private/separate.json

# 2) 转写纯净人声轨
python3 "$SKILL/scripts/zzai.py" transcribe \
  --file stems/stem-01-speaker.wav --format verbose_json --out private/vocals.json

# 3) 按自然停顿切为 3.5–13.5 秒片段，并把每段明文台词自动写入 chunks.json
python3 "$SKILL/scripts/zzai.py" split-audio \
  --audio stems/stem-01-speaker.wav --transcript private/vocals.json \
  --out-dir chunks
```

### 4. 看录屏画面配音（Video Voice-Over）
```bash
python3 "$SKILL/scripts/zzai.py" voiceover \
  --video screen-demo.mp4 --audio ref-host.mp3 \
  --prompt-file private/vo-script.txt \
  --format wav --out vo.wav --state private/vo.json
```

### 5. 一键 30 语种视频翻配（支持 30 种目标语言）
```bash
python3 "$SKILL/scripts/zzai.py" dub \
  --video clip-demo.mp4 --target-language en \
  --dialogue-enhancement medium \
  --out clip-demo-en.mp4 --audio-out clip-demo-en.wav \
  --state private/dub-en.json
```
支持语言：`zh`, `en`, `ja`, `ko`, `de`, `fr`, `pt-BR`, `th`, `id`, `vi`, `ms`, `fil`, `it`, `ru`, `nl`, `pl`, `tr`, `sv`, `es-ES`, `es-MX`, `ar`, `pt-PT`, `fi`, `da`, `no`, `cs`, `hu`, `el`, `ro`, `hi`。
