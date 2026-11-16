# ZZAI 数字人 Skill

为任意项目制作有固定形象和声音的数字人。教程可以用全屏主持人开讲，展示界面或步骤时把主持人缩到侧边，演示讲完再回全屏。产品发布、课程、知识解说和竖屏单人口播可以沿用同一条制作链。

## 安装

将 `zzai-digital-human/` 放入 Agent 的 Skills 目录。在 Codex 中可以放入 `~/.codex/skills/`，随后在新对话调用 `$zzai-digital-human`。脚本需要 Python 3.11+，合成需 FFmpeg/ffprobe、Node.js 22+ 和 HyperFrames。已有项目的录屏、配乐和图表可以直接纳入时间线。

首次安装到 Codex 可用 Git 克隆。

```bash
mkdir -p "$HOME/.codex/skills"
git clone https://github.com/0xMomo-NGClubs/zzai-digital-human.git "$HOME/.codex/skills/zzai-digital-human"
```

如果还没有 API Key，可以通过维护者的 **[ZZAI 推广注册链接](https://www.zzai.app/?s=xhFC)** 注册，然后在 ZZAI 控制台创建 Key。把它配置到启动 Agent 的环境变量 `ZHENZHEN_API_KEY`。使用本机私密环境管理工具，或按下面的方式在当前 macOS/Linux shell 安静输入，再从同一个 shell 启动 Agent。已在环境配置时直接运行检查。

```bash
printf 'ZZAI API Key: '
IFS= read -rs ZHENZHEN_API_KEY
printf '\n'
export ZHENZHEN_API_KEY
python3 ~/.codex/skills/zzai-digital-human/scripts/zzai.py doctor
```

## 用法

> 用 $zzai-digital-human 给这个产品做一条 60 秒介绍。我附了官网链接和一段操作录屏。先查资料、找出值得讲的功能，给我口播稿和镜头表。

> 用 $zzai-digital-human 把这份课程讲义做成竖屏数字人口播。字幕克制，关键结论出现时配一张信息卡。

可以先给一个产品链接、一份项目资料或一个明确的主题。截图、演示录屏和人物参考图有就一起提供。Skill 会先看已有材料，只补问影响交付的信息，比如给谁看、想讲什么、发布平台或画幅。

**制作顺序**

读链接和素材 → 搜索、核实与分析 → 口播稿和镜头表 → 确定场景、选音色和配音 → 一段人物小样 → 分段生成 → 动效合成与验收。

[素材与调研](references/production.md#素材与调研) 包含资料核对与镜头准备方法，[接口与命令](references/zzai.md) 包含配音、人物、恢复任务和 HyperFrames 命令。

| 环节 | 工具 |
| --- | --- |
| 配音 | ZZAI `doubao-seed-tts-2.0` |
| 场景参考图 | 已有的带场景人像，或 ZZAI `zhenzhen-image-g-v2.6-lowprice` |
| 人物 | ZZAI `minimax-h3-comfyui-max` |
| 合成 | HyperFrames，独立人物、音频与演示轨 |

## 选场景

可以直接说「主持人在暖木书房里，做平视半身口播」，也可以给一张房间参考图。若手头只有白底人像，Skill 可先做一张带环境的角色图，再用它分段拍口播。同一场景复用同一参考图，换场景可以按章节安排。[书房、工作室等场景示例与命令](references/scenes.md)

## 人物小窗

同一条 16:9 成片可在全屏口播、9:16 竖窗和圆形近景之间切换。可给整个项目设默认样式，也可给单张演示卡片指定比例、位置和取景中心。[小窗配置](references/zzai.md#人物小窗取景)

## 选配音

内置 35 个火山豆包语音合成 2.0 预设，可按男女声、语种和角色关键词筛选。查看 [音色与选角指南](references/voices.md)，或在终端列出候选。查音色无需 API Key。

```bash
python3 ~/.codex/skills/zzai-digital-human/scripts/zzai.py voices --gender female --language zh --query 年轻
```

调用扣费以 ZZAI 控制台为准。H3 Max 接收音频参考，具体片段以口型检查为准。[ZZAI 接口文档](https://www.zzai.app/docs/)

版式参考了 Style D 教程里的全屏讲述、持续出镜与侧边演示，并为这条 ZZAI 链路独立实现模板。[数字人口播参考项目](https://github.com/andyhuo520/digital-human-koubo)

## 许可证

本仓库的原创代码、模板和说明采用 [MIT 许可证](LICENSE)。第三方工具、服务和素材各自适用其条款。[第三方来源与许可](THIRD_PARTY_NOTICES.md)
