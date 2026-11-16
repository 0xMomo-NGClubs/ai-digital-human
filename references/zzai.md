# ZZAI 接入

所有生成请求发给 `https://api.seedance.nz`，用 `Authorization: Bearer ...` 鉴权。该域名是 ZZAI 文档里的 API 网关。工具读取 `ZHENZHEN_API_KEY`，按原任务查询并立即转存文件。公开价格可能变化，遇到字段或返回状态变化先查 [ZZAI 文档](https://www.zzai.app/docs/)。

- 配音调用 `POST /v1/audio/generations`，`prompt` 是台词。`metadata.speaker` 填豆包语音合成 2.0 音色 ID，可按 [音色与选角指南](voices.md) 选择。`speech_rate` 为整数，`sample_rate` 用字符串。需要提示语气时将一段描述作为 `metadata.context_texts` **字符串**传入。语音指令依赖模型和音色支持，指定 `voice_model` 时 ZZAI 不转发该指令。字幕时间戳看实际返回，可用带时间戳的转写来对齐。
- 图片、音频本地文件用 `POST /v1/files/upload` 的 multipart `file` 上传。链接通常有效 24 小时，进入任务即可，最后留本地原文件。每次跑同一段留下唯一状态文件。
- [制作带环境的口播参考图](scenes.md) 时，`scene` 用 `POST /v1/image/generations` 提交并用 `GET /v1/image/generations/{id}` 查询。将下载的参考图传给 `video --image`。已有场景人像可从这一步直接拍口播。
- H3 走 `POST /v1/video/generations`，`seconds` 是 `"3"` 至 `"15"` 的整数字符串，`images` 是参考图链接列表，音频放 `metadata.audio_urls`。这个模型使用 `<Picture 1>` 等图引用，台词写明文，避免音频标签。它支持 16:9／9:16 与多档分辨率；1088p 是常用横屏高清档。API 支持多图和多段参考音频，本 Skill 的主讲命令聚焦单人物参考图和对应的一段配音。
- 查询访问对应资源的 `GET /v1/{audio|image|video}/generations/{id}`。视频沿用已验证的兼容端点和响应格式。下载失败就继续查已有任务；输出路径已有不同文件时换一个 `--out`。提交阶段异常退出、超时或返回无 ID 时先核对 ZZAI 控制台，再用 `resume` 接回。明确的拒绝或终态失败可按实际原因修正，再用新的状态文件提交。

## 单段示例

在一个独立项目目录里准备 `portrait.png`，将 `SKILL` 改为实际 Skill 路径。下例中的 5 秒是假定值，提交前用 `ffprobe` 量配音时长，并留约 0.2–0.5 秒余量，取整后限制在 3–15 秒。超过 15 秒的意群先拆配音。

```bash
SKILL="$HOME/.codex/skills/zzai-digital-human"
python3 "$SKILL/scripts/zzai.py" doctor
python3 "$SKILL/scripts/zzai.py" tts \
  --text '你好，今天我来讲解怎么完成第一步。' \
  --speaker zh_female_vv_uranus_bigtts --rate -10 --language zh-cn \
  --instruction '年轻成年女性，自然普通话，按语义停顿。' \
  --out clip-01.mp3 --state private/clip-01-tts.json
ffprobe -v error -show_entries format=duration -of csv=p=0 clip-01.mp3
python3 "$SKILL/scripts/zzai.py" video --image portrait.png --audio clip-01.mp3 \
  --seconds 5 --resolution 1088p --ratio 16:9 \
  --prompt '保持 <Picture 1> 的人物和背景。固定正面中景。根据参考音频自然开口，留出闭口收尾，画面干净，无字幕。只说引号中的台词：“你好，今天我来讲解怎么完成第一步。”' \
  --out clip-01.mp4 --state private/clip-01-video.json
```

再次执行相同命令会复用保存在该状态里的任务。也可以用 `python3 "$SKILL/scripts/zzai.py" resume video TASK_ID --out clip-01.mp4 --state private/clip-01-video.json`，配音把 `video` 改成 `audio`。脚本用 `--wait` 控制这一次等待的秒数，超时不影响云端任务。

将台词放在提示词最后，用引号标出，画面要求写在之前。实测 H3 会参考配音生成说话动作，也可能重生成音轨、改变说话速度或念出画面指令。成片使用独立豆包原声时先检查这类偏差。

## 合成

将 `assets/timeline.example.json` 复制到项目根目录，编辑相对于该 JSON 的视频／音频路径、标题、片段与卡片。片段排列顺序就是画面顺序，`audio_offset` 默认 0。仅在确认视频中的口型整体偏移后设置偏移。需要让主持人静候时，在相应片段只放画面，另按声源配置旁白或演示音轨。图片、录屏、表格、字幕可继续添加为单独的 HyperFrames 图层。

卡片可以用 `rows` 放文字步骤，也可以用 `image` 放 PNG、JPEG 或 WebP 截图。截图可配 `"focus": {"at": 0.6, "hold": 2.0, "scale": 1.6, "x": 0.65, "y": 0.5}`。时间相对于卡片起点，`hold` 是开始缩回的时刻，`x/y` 是 0–1 的截图坐标。相邻卡片共享同一个侧边人物位置；中间留出口播区间即可回全屏。

```bash
python3 "$SKILL/scripts/compose.py" timeline.json edit
npx hyperframes@0.8.206 check edit --json
npx hyperframes@0.8.206 render edit -o explainer.mp4 --fps 30
```

模板引用固定版本的 GSAP CDN。需要断网渲染时，将本地 `gsap.min.js` 通过 `compose.py --gsap` 复制进工程。对外分发工程时检查项目素材与运行时库的许可。

### 人物小窗取景

顶层 `ratio` 决定成片画幅。顶层 `presenter_pip` 决定演示时的人物小窗，默认 9:16。小窗支持 `9:16`、`4:5`、`1:1`、`16:9` 和 `circle`。横屏可用 `side` 选 `left` 或 `right`，演示面板用另一侧。竖屏成片的演示区在人物下方。

```json
"presenter_pip": {"ratio": "9:16", "side": "right", "focus": [0.5, 0.42]}
```

在某个 `cards[]` 项里也可放 `"presenter_pip": {"ratio": "circle", "focus": [0.5, 0.37], "zoom": 1.3}`，这张卡片只覆写这些字段。相邻卡片样式不同会在原人物轨上平滑变形，有空档则回到全屏。`focus` 是以全屏取景为基准的归一化坐标，`[0, 0]` 为左上角，`[1, 1]` 为右下角。`zoom` 可在 1–2 之间调整，圆窗默认 1.15，其他默认 1。圆窗适合短点评或人物近景，竖窗适合与宽幅软件界面并排。切换后检查人物发顶、眼睛、嘴部和需要展示的动作是否都在可见范围。
