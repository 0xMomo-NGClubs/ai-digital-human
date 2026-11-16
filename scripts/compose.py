#!/usr/bin/env python3
"""Create an editable HyperFrames project with a continuously visible presenter."""
import argparse
from html import escape
import json
import math
from pathlib import Path
import re
import shutil
import subprocess

PIP_RATIOS = {"9:16": 9 / 16, "4:5": 4 / 5, "1:1": 1, "16:9": 16 / 9, "circle": 1}


def crop_pose(width, height, aspect, focus, x, y, target_height, radius=24, zoom=1):
    crop_width = min(width, height * aspect) / zoom
    crop_height = min(height, width / aspect) / zoom
    left = max(0, min(width - crop_width, focus[0] * width - crop_width / 2))
    top = max(0, min(height - crop_height, focus[1] * height - crop_height / 2))
    scale = target_height / crop_height
    right = width - x - crop_width * scale
    bottom = height - y - target_height
    return {
        "media": {"x": x - left * scale, "y": y - top * scale, "scale": scale},
        "mask": {f"--crop-{edge}": f"{value:.4f}px" for edge, value in
                 zip(("top", "right", "bottom", "left", "radius"), (y, right, bottom, x, radius))},
    }


def presenter_layout(width, height, options):
    portrait = height > width
    ratio = options.get("ratio", "9:16")
    side = options.get("side", "left")
    focus = options.get("focus", [0.5, 0.42])
    zoom = options.get("zoom", 1.15 if ratio == "circle" else 1)
    if not isinstance(ratio, str) or ratio not in PIP_RATIOS or side not in ("left", "right"):
        raise ValueError("presenter_pip.ratio 可用 9:16、4:5、1:1、16:9、circle，side 可用 left 或 right。")
    if not isinstance(focus, list) or len(focus) != 2 or not all(
        isinstance(value, (float, int)) and 0 <= value <= 1 for value in focus
    ):
        raise ValueError("presenter_pip.focus 须为两个 0 到 1 的取景坐标。")
    if not isinstance(zoom, (float, int)) or not 1 <= zoom <= 2:
        raise ValueError("presenter_pip.zoom 须在 1–2 之间。")

    aspect = PIP_RATIOS[ratio]
    if portrait:
        box_height = min(height * 0.52, width * 0.84 / aspect)
        box_width = box_height * aspect
        x, y = (width - box_width) / 2, 36
        panel_left, panel_right = 0.08 * width, 0.08 * width
    else:
        max_height = height * (0.49 if ratio == "circle" else 0.67)
        box_height = min(max_height, width * 0.47 / aspect)
        box_width = box_height * aspect
        margin = 56
        x = margin if side == "left" else width - margin - box_width
        y = (height - box_height) / 2
        panel_left, panel_right = (x + box_width + 90, 96) if side == "left" else (96, width - x + 90)
    radius = box_height / 2 if ratio == "circle" else 24
    return crop_pose(width, height, aspect, focus, x, y, box_height, radius, zoom), panel_left, panel_right


def duration(path, stream=None):
    selection = ["-select_streams", stream] if stream else []
    entries = "stream=codec_type,duration:format=duration" if stream else "format=duration"
    result = subprocess.check_output(
        ["ffprobe", "-v", "error", *selection, "-show_entries", entries, "-of", "json", str(path)], text=True
    )
    metadata = json.loads(result)
    if stream:
        tracks = metadata.get("streams")
        if not tracks:
            raise ValueError(f"找不到媒体轨道：{path.name}")
        return float(tracks[0].get("duration") or metadata["format"]["duration"])
    return float(metadata["format"]["duration"])


def copy_media(src, root, kind, index):
    target = root / "assets" / f"{kind}-{index:03d}{src.suffix.lower()}"
    shutil.copyfile(src, target)
    return target.relative_to(root).as_posix()


def build(plan, root, gsap):
    if root.exists() and any(root.iterdir()):
        raise ValueError("请选择空目录输出 HyperFrames 工程。")
    config = json.loads(plan.read_text(encoding="utf-8"))
    ratio = config.get("ratio", "16:9")
    if ratio not in ("16:9", "9:16") or not config.get("segments"):
        raise ValueError("请指定 16:9 或 9:16，至少提供一段人物视频。")
    portrait = ratio == "9:16"
    width, height = (1080, 1920) if portrait else (1920, 1080)
    pip = config.get("presenter_pip", {})
    if not isinstance(pip, dict):
        raise ValueError("presenter_pip 须为 JSON 对象。")
    default_layout = presenter_layout(width, height, pip)
    seconds = 0.0
    segments = []
    for segment in config["segments"]:
        picture = plan.parent / segment["video"]
        source = plan.parent / segment["audio"] if segment.get("audio") else None
        available = duration(picture, "v:0")
        length = float(segment.get("duration", available))
        if not math.isfinite(length) or length <= 0 or length > available + 0.01:
            raise ValueError(f"片段时长超出视频范围：{picture.name}")
        speech = duration(source, "a:0") if source else 0
        offset = float(segment.get("audio_offset", 0))
        if not math.isfinite(offset) or offset < 0 or (source and speech + offset > length + 0.045):
            raise ValueError(f"配音超出对应镜头：{picture.name}")
        segments.append((picture, source, length, speech, offset))
        seconds += length

    windows = []
    cards = []
    card_images = []
    last_end = 0.0
    previous_dock = None
    configured_cards = config.get("cards", [])
    for index, card in enumerate(configured_cards, 1):
        start, end = float(card["start"]), float(card["end"])
        if not 0 <= last_end <= start < end <= seconds + 0.001 or end - start < 0.6:
            raise ValueError("演示卡片须按顺序排布，各自至少 0.6 秒，并处于视频范围内。")
        override = card.get("presenter_pip", {})
        if not isinstance(override, dict):
            raise ValueError("卡片的 presenter_pip 须为 JSON 对象。")
        dock, panel_left, panel_right = presenter_layout(width, height, pip | override) if override else default_layout
        move_in = dock != previous_dock or start - last_end > 0.001
        previous_dock = dock
        move_out = index == len(configured_cards) or float(configured_cards[index]["start"]) - end > 0.001
        last_end = end
        ident = f"card-{index}"
        fade = min(0.55, (end - start) * 0.32)
        focus = None
        image_src = None
        if card.get("image"):
            picture = plan.parent / card["image"]
            if picture.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp"} or not picture.is_file():
                raise ValueError(f"找不到受支持的截图：{picture.name}")
            card_images.append((index, picture))
            image_src = f"assets/screen-{index:03d}{picture.suffix.lower()}"
            if card.get("focus"):
                focus = {key: float(card["focus"][key]) for key in ("at", "hold", "scale", "x", "y")}
                if not (0 <= focus["at"] < focus["hold"] - 0.3 and focus["hold"] + 0.3 <= end - start
                        and 1 <= focus["scale"] <= 3 and 0 <= focus["x"] <= 1 and 0 <= focus["y"] <= 1):
                    raise ValueError("请检查截图聚焦的相对时刻、倍率及坐标。")
        windows.append(dict(id=ident, start=start, end=end, enter=fade,
                            exit=fade if end < seconds - 0.02 else 0, moveIn=move_in,
                            moveOut=move_out, focus=focus, dock=dock))
        rows = "".join(f'<div class="step"><strong>{escape(row["title"])}</strong>'
                       f'<span>{escape(row["text"])}</span></div>' for row in card.get("rows", []))
        content = (f'<figure class="screen"><img src="{image_src}" alt=""></figure>'
                   if image_src else f'<div class="steps">{rows}</div>')
        cards.append(f'<section id="{ident}" class="clip card-clip" data-start="{start:.6f}" '
                     f'data-duration="{end - start:.6f}" data-track-index="2" data-track-kind="graphics" '
                     f'data-layout-allow-overlap style="--panel-left:{panel_left:.2f}px;'
                     f'--panel-right:{panel_right:.2f}px"><div class="panel">'
                     f'<h1>{escape(card["title"])}</h1>{content}</div></section>')

    (root / "assets").mkdir(parents=True)
    scriptsrc = "https://cdn.jsdelivr.net/npm/gsap@3.14.2/dist/gsap.min.js"
    if gsap:
        scriptsrc = "assets/gsap.min.js"
        shutil.copyfile(gsap, root / scriptsrc)
    videos = []
    audios = []
    cursor = 0.0
    for index, (picture, source, length, speech, offset) in enumerate(segments, 1):
        video_src = escape(copy_media(picture, root, "video", index), quote=True)
        videos.append(f'<video id="avatar-{index}" class="clip avatar" muted playsinline src="{video_src}" '
                      f'data-start="{cursor:.6f}" data-duration="{length:.6f}" data-track-index="0"></video>')
        if source:
            audio_src = escape(copy_media(source, root, "audio", index), quote=True)
            audios.append(f'<audio id="voice-{index}" class="clip" src="{audio_src}" '
                          f'data-start="{cursor + offset:.6f}" data-duration="{min(speech, length - offset):.6f}" '
                          f'data-track-index="1"></audio>')
        cursor += length
    values = {"TITLE": escape(config.get("title", "数字人口播")), "GSAP": scriptsrc,
              "WIDTH": str(width), "HEIGHT": str(height), "DURATION": f"{seconds:.6f}",
              "ORIENTATION": "portrait" if portrait else "landscape",
              "VIDEOS": "\n".join(videos), "AUDIOS": "\n".join(audios), "CARDS": "\n".join(cards),
              "TIMINGS": json.dumps(windows)}
    template = Path(__file__).resolve().parent.parent / "assets" / "index.html"
    html = template.read_text(encoding="utf-8")
    for index, picture in card_images:
        copy_media(picture, root, "screen", index)
    html = re.sub(r"@@([A-Z0-9_]+)@@", lambda match: values[match[1]], html)
    (root / "index.html").write_text(html, encoding="utf-8")
    print(root / "index.html")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--gsap", type=Path, help="Use a local gsap.min.js for offline rendering")
    args = parser.parse_args()
    try:
        build(args.plan, args.output, args.gsap)
    except (ValueError, KeyError, OSError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"{error}\n")
