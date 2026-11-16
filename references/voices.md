# 豆包语音合成 2.0 预设音色

[内置音色目录](doubao-voices.json) 收录 35 个火山豆包语音合成 2.0 预设，并给出角色与口播用途建议。官方音色 ID 填入 ZZAI 的 `metadata.speaker`，通过脚本的 `tts --speaker` 传入。目录的语言列表示优先选用的语言。多语种、方言和访问情况以所用接口及实际试听结果为准。[火山引擎完整音色表及试听](https://docs.volcengine.com/docs/doubao-voice/tone-list-3?lang=zh) · [ZZAI 接口文档](https://www.zzai.app/docs/)

## 先按用户描述缩小范围

| 用户想要的声音 | 优先试听 |
| --- | --- |
| 普通话、自然女主持 | Vivi 2.0、小何 2.0 |
| 清澈年轻女声、少播音腔 | 清新女声 2.0、邻家女孩 2.0、Vivi 2.0 |
| 知性、沉静、有讲师感的女声 | 知性女声 2.0、文静毛毛 2.0 |
| 自然男主持、课程搭档 | 云舟 2.0、小天 2.0 |
| 年轻男声、校园或少年感 | 清爽男大 2.0、开朗学长 2.0、少年梓辛 2.0 |
| 成熟男声、知识讲解或故事旁白 | 渊博小叔 2.0、磁性解说男声 2.0、擎苍 2.0 |
| 俏皮偏幼态的女配角与粗犷男配角 | 萌丫头 2.0 搭配霸气青叔 2.0；卡通效果可试听樱桃丸子 2.0 |
| 童声或长辈角色 | 天才童声 2.0、婆婆 2.0 |
| 美式英文主持 | Dacey、Stokie 或 Tim |
| 日语／西语主持 | 日语 Hana、Ken；西语 Romina、Mariano |

这些搭配是选角建议，2–3 个候选通常足够。台词、速度、停顿、情绪和录音格式相同，便于比较音色。用户已有选定音色时直接沿用。根据用户给定的年龄感、语言、声线和表演需求选角，外观只能作为用户明确提出的搭配条件。听感反差主要靠不同 `speaker`，同一角色的情绪变化用指令、标点和语速来调整。

## 查询和使用

```bash
SKILL="$HOME/.codex/skills/zzai-digital-human"
python3 "$SKILL/scripts/zzai.py" voices --gender female --language zh --query 年轻
python3 "$SKILL/scripts/zzai.py" voices --gender male --query 剧情角色 --json
python3 "$SKILL/scripts/zzai.py" voices --language en
```

查询可离线使用。将结果中的 `speaker` 复制到 [配音命令](zzai.md#单段示例)，再按具体台词设 `--language`。角色表保存角色名、`speaker`、实际语种、语速和表演指令。多语言项目想保留同一角色声线时，先用所选音色试听目标语种；若需要不同音色，明确记录其与角色、语种的对应关系。

Vivi 2.0 的普通话已用于 ZZAI 实测样片。少年梓辛 2.0 是 ZZAI 文档中的请求示例。其余音色 ID 来自火山官方表，在当前 ZZAI 账户的可用性需在首次使用时试一条短句。若返回音色不可用，报出具体音色与接口结果，按用户的角色需求列出相近的候选。
