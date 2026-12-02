# 数字人编排与验收

## 素材与调研

1. **从用户手里的资料开始。** 产品介绍可用官网、官方文档、发布帖、演示页或品牌 brief。课程和内部项目可用讲义、操作说明或用户的项目资料。截图、录屏、数据、案例、Logo 及人物参考图按实际需要收集。先读已有链接和附件，判断还缺什么。只有产品名时，能识别产品就自行找官方资料；同名产品无法区分时询问具体产品。
2. **核实能讲什么。** 读用户给的原始资料，再按需要查官方文档、发布日志、帮助中心和可公开验证的演示。对于版本、价格、能力和使用条件，核对对应页面、日期及适用范围。需要真实效果时优先用用户的实测或可复现的操作；写明官方说明、实测结果或推断各自能支持的说法。
3. **从“站桩念稿”升级为“剧情化编排”。** 不要整条片子让一个人固定机位读完。优先按「开场痛点/冲突（`chapter` 或 `push-in`）→ 质疑/对手戏或痛点现场（多角色 `@Audio` / `compare` 对比卡 / `beats` 反转冲屏）→ 真实演示高光（`voiceover` 看录屏配音 + `cards[].video` 局部 `focus` / 空镜 B-roll）→ 数据结论与收尾（`metrics` 大字卡 + 缓拉收镜）」组织叙事节奏。
4. **落成可拍稿。** 每个镜头记清口播台词、说话人/声纹标签、运镜与转场、屏幕内容（步骤/对比/数据/录屏/空镜）、音频来源与预计时长。先确认每条事实准确再开拍。

## 主持人、声音与声景策略

- **主持人形象与空镜**：主讲人统一用一张清晰单人场景图；多角色对手戏为每个角色各定一张不同视角/机位的场景图；剧情切出或概念场景可直接用 `zzai.py scene` 文生电影感空镜图放进 `segments[].image` 做 Ken Burns B-roll。真人和声音素材须具备相应授权。
- **双引擎选声与多角戏**：
  - 常规快速试稿、逐字严控 → `zzai.py tts`（`doubao-seed-tts-2.0`，支持 `--section-id` 连贯、`--disable-markdown-filter` 防误读、`--dialect` Vivi 方言）。
  - 零样本克隆真人声、2–6 人情景对手戏、≤6 分钟连贯情绪长口播 → `zzai.py seed-audio`（传入 2–30 秒清晰参考音频，用 `@Audio1..6` 指定角色与情绪表演）。
  - 真实产品录屏或无声剧情画面 → 优先用 `zzai.py voiceover` 直接看画面生成动作卡点的克隆解说 + 拟音 + BGM，比手工对时间码更自然。
  - 环境底噪与空间氛围 → 用 `zzai.py seed-audio --image host-studio.png` 看图生声，让工作室/展厅声学贴合画面。
- **多轨声景闭环（Seed Audio 1.5）**：
  - 在 `timeline.json` 填好各段 `script`、转场、`chapter`/`beats`/卡片后，用 `compose.py --export-cues private/cues.txt` 导出可直接运行的 Seed Audio 1.5 提示词；
  - 用 `zzai.py seed-audio --prompt-file private/cues.txt` 生成全场景声景，再走 `zzai.py separate` 只拆需要的 2–3 轨控费；
  - 在 `timeline.json` 写 `"stems": "stems/stems.json"`，自动完成 BGM 闪避、SFX 卡点与主总线 `-1.5 dBTP` 真峰值限幅防爆音。
- **多语种出海双路线**：
  - PiP 小窗或录屏段：直接用 `zzai.py dub --target-language <lang>`（`keep_audio: true`）配合 `callouts` 与双语 `subtitles` 快速交付；
  - 全屏特写口播段：为避免中英口型不符，取 `dub --audio-out clip-en.wav` 拿到的跨语种保声纹干声回灌 H3 重新驱动目标语种嘴型。

## 处理人物轨、动效与字幕

- **按自然停顿带台词切段**：长音频先 `separate` 提取纯人声，跑一次 `transcribe --format verbose_json`，再用 `zzai.py split-audio --audio vocals.wav --transcript vocals.json` 切出 3–15 秒片段（自动重平衡末尾过短碎段，并把每段台词写入 `chunks.json` 供 H3 直接使用）。
- **视觉节奏不单调**：
  - 讲核心钩子或情绪升温时给 `segment` 加 `camera: "push-in"` 或 `"punch-in"`；
  - 换角色或进演示章节时加 `transition: "whip"` / `"flash"` + `chapter` 章节卡；
  - 反转或关键结论处加 `beats` 强调词冲屏 + `compare` 对比卡 / `metrics` 大字数据卡，每 5–10 秒至少有一次视觉焦点变化。
- **零漂移字幕与安全区**：多段口播优先把每段 `.srt` 挂到对应 `segments[].subtitles`，`compose.py` 自动按 `start + audio_offset` 偏移合并，不随 H3 取整秒而漂移；每行控制在 18–24 汉字以内，模板已内置 9:16 竖屏安全区与 `>= 28px` 可读字号。

## 验收与返修

1. **工程预检**：运行 `npx hyperframes check edit --json`，确认 lint / layout / runtime / contrast / craft / audio 零报错，并检查竖屏安全区与字号无告警。
2. **单段口型自动对齐与画质**：MiniMax H3 会按整数 `--seconds` 拉长语速，直接把 H3 静音并铺更短的外部配音会导致结尾嘴慢半拍。**每段 H3 出片后务必先跑一次 `align_picture.py --audio` 自动做 DTW 声能包络对齐**（零依赖，自动去头静音、平滑重定时并优先用尾段自然呼吸帧补齐时长）：
   ```bash
   python3 <skill-dir>/scripts/align_picture.py H3原片.mp4 --audio 原配音.mp3 人物对齐.mp4 --hold-to 7.4 --save-anchors private/anchors.json
   ```
   也兼容手动锚点模式 `align_picture.py H3原片.mp4 anchors.json 人物对齐.mp4`（`anchors.json` 形如 `{"anchors":[[0,0],[2.35,2.70],[4.4,4.95]],"hold_to":5.2}`），脚本自动读取源帧率（也可用 `--fps` 指定）。对齐后核对无烧字幕、无脸漂移、无尾字截断。
3. **成片视觉抽帧与完整解码**：
   - 渲染后用 `ffprobe` 检查分辨率、帧率、音视频轨道；
   - 执行 `ffmpeg -v error -i <成片.mp4> -f null -` 确认零解码错误；
   - 抽查章节卡、运镜、转场、角色铭牌、PiP 缩放、数据/对比/录屏卡、冲屏 `beats`、字幕与收尾关键帧，确认无遮脸、无溢出、无错位；
   - 检查成片响度（`ffmpeg -i <成片.mp4> -af volumedetect -f null -`）并逐句核听人声清晰度、BGM 闪避与转场音效卡点是否自然。
